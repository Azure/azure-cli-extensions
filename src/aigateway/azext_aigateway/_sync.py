# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Explicit, confirmation-gated reconciliation of a Foundry provider's models."""

import re
from copy import deepcopy
from dataclasses import dataclass

from ._model_alias import default_alias, verify_alias_id
from ._onboarding import (
    AI_GATEWAY_API_VERSION, FOUNDRY_API_VERSION, LEGACY_SERVICE_API_VERSION,
    OnboardingError, foundry_model_body, inventory_continuation_key,
    parse_foundry_resource_id,
)


_NAME = r"(?!\.{1,2}(?:/|$))[a-zA-Z0-9_.()-]{1,80}"


@dataclass
class _Plan:
    result: dict
    writes: list
    snapshot: dict


def _list(request, collection, version):
    """Never interpret a missing/malformed/incomplete inventory as authoritative emptiness."""
    items, seen = [], set()
    path = collection
    while path:
        key = inventory_continuation_key(path, collection, version)
        if key in seen:
            raise OnboardingError("Sync discovery returned a repeated continuation; no changes were sent.")
        seen.add(key)
        page = request("GET", path, version, None, False)
        if (
            not isinstance(page, dict) or not isinstance(page.get("value"), list)
            or not all(isinstance(item, dict) for item in page["value"])
        ):
            raise OnboardingError("Sync discovery requires a complete value[] envelope; no changes were sent.")
        items.extend(page["value"])
        path = page.get("nextLink")
        if path is not None and (not isinstance(path, str) or not path):
            raise OnboardingError("Sync discovery returned an invalid continuation; no changes were sent.")
    return items


def _account_id(provider):
    properties = provider.get("properties") or {}
    provider_type = str(
        properties.get("modelProviderType") or properties.get("kind") or ""
    )
    if provider_type.casefold() != "foundry":
        raise OnboardingError(
            "Custom-provider sync requires a confirmed upstream model-discovery contract. "
            "No custom endpoint was contacted and no gateway changes were sent."
        )
    foundry = properties.get("foundry") or {}
    if not isinstance(foundry, dict):
        raise OnboardingError("The provider's Foundry configuration must be an object.")
    resource_ids = foundry.get("resourceIds") or []
    if not isinstance(resource_ids, list):
        raise OnboardingError("The provider's Foundry resourceIds must be an array.")
    candidates = resource_ids + [
        foundry.get("accountResourceId"), foundry.get("resourceId"),
        properties.get("accountResourceId"), properties.get("resourceId"),
    ]
    accounts = {}
    for value in candidates:
        if value is None:
            continue
        if not isinstance(value, str):
            raise OnboardingError("Foundry account resource IDs must be strings.")
        account = parse_foundry_resource_id(value)["resource_id"]
        accounts[account.casefold()] = account
    if len(accounts) != 1:
        raise OnboardingError("Sync requires exactly one authoritative Foundry account resource ID.")
    return next(iter(accounts.values()))


def _models(request, root, collection, gw_version):
    models = {}
    for model in _list(request, collection, gw_version):
        resource_id = model.get("id")
        if not isinstance(resource_id, str) or not resource_id.casefold().startswith(root.casefold() + "/"):
            raise OnboardingError("Sync model inventory contains a resource outside the selected gateway.")
        suffix = resource_id[len(root):]
        if suffix.casefold().startswith("/modelproviders/"):
            suffix = "/workspaces/default" + suffix
        resource_id = root + suffix
        pattern = re.escape(root) + r"/workspaces/default/modelProviders/(" + _NAME + r")/models/(" + _NAME + r")"
        match = re.fullmatch(pattern, resource_id, re.IGNORECASE)
        if not match or (
            "/modelProviders/" in collection
            and not resource_id.casefold().startswith(collection.casefold() + "/")
        ):
            raise OnboardingError("Sync model inventory contains an invalid provider/model ARM ID.")
        key = resource_id.casefold()
        if not isinstance(model.get("properties"), dict):
            raise OnboardingError("Sync model inventory requires model properties.")
        if key in models:
            raise OnboardingError("Sync model inventory contains duplicate IDs; no changes were sent.")
        models[key] = {
            **model,
            "id": resource_id,
            "name": match[2],
            "type": (
                "Microsoft.ApiManagement/aigateways/workspaces/modelProviders/models"
                if "/aigateways/" in root.casefold()
                else model.get("type")
            ),
        }
    return models


def _plan_aliases(request, workspace, synced, deletes, create_aliases, gw_version):
    aliases = _list(request, workspace + "/aliases", gw_version)
    alias_names, routing_names, aliased_models = set(), set(), set()
    for alias in aliases:
        verify_alias_id(alias.get("id"), workspace + "/aliases", collection=True)
        alias_names.add(alias["id"].rsplit("/", 1)[-1].casefold())
        properties = alias.get("properties") or {}
        if not isinstance(properties, dict):
            raise OnboardingError("Sync alias inventory requires alias properties.")
        routing_names.add(str(properties.get("aliasName", "")).casefold())
        backends = properties.get("backendModels")
        if not isinstance(backends, list) or not all(
            isinstance(backend, dict) and isinstance(backend.get("resourceId"), str) for backend in backends
        ):
            raise OnboardingError("Sync cannot safely reconcile an alias with malformed backendModels.")
        aliased_models.update(backend["resourceId"].casefold() for backend in backends)
    if any(path.casefold() in aliased_models for _, path, _ in deletes):
        raise OnboardingError("A stale model is still targeted by an alias. Retarget/remove that alias before syncing.")
    actions, writes = [], []
    if create_aliases:
        for model in sorted(synced, key=lambda item: item["id"].casefold()):
            if model["id"].casefold() in aliased_models:
                continue
            name, properties = default_alias(model)
            if name.casefold() in alias_names or properties["aliasName"].casefold() in routing_names:
                raise OnboardingError(f"Default alias '{name}' conflicts with another alias; no changes were sent.")
            alias_names.add(name.casefold())
            routing_names.add(properties["aliasName"].casefold())
            alias_id = workspace + "/aliases/" + name
            actions.append({"action": "create", "name": name, "resourceId": alias_id,
                            "modelResourceId": model["id"]})
            writes.append(("PUT", alias_id, {"properties": properties}))
    return actions, writes, aliases


def _plan(request, root, provider_name, create_aliases, gw_version):
    new_rp = "/aigateways/" in root.casefold()
    if create_aliases and not new_rp:
        raise OnboardingError("Default model aliases require a new-RP aigateways gateway; no changes were sent.")
    if not re.fullmatch(_NAME, provider_name):
        raise OnboardingError("A valid --name is required for provider sync.")
    workspace = root + "/workspaces/default"
    provider_id = workspace + "/modelProviders/" + provider_name
    provider = request("GET", provider_id, gw_version, None, False)
    if not isinstance(provider, dict) or not isinstance(provider.get("properties"), dict):
        raise OnboardingError("Sync requires an existing model provider resource.")
    account = _account_id(provider)
    deployments = {}
    for deployment in _list(request, account + "/deployments", FOUNDRY_API_VERSION):
        resource_id = deployment.get("id")
        if not isinstance(resource_id, str) or not resource_id.casefold().startswith(account.casefold() + "/deployments/"):
            raise OnboardingError("Foundry discovery returned a deployment outside the selected account.")
        name = resource_id[len(account + "/deployments/"):]
        if not re.fullmatch(_NAME, name) or resource_id.casefold() in deployments:
            raise OnboardingError("Foundry discovery returned invalid or duplicate deployment IDs.")
        deployments[resource_id.casefold()] = (name, deployment)
    models = _models(request, root, provider_id + "/models", gw_version)
    all_models = _models(request, root, workspace + "/models", gw_version)
    if models != {
        key: model for key, model in all_models.items()
        if key.startswith(provider_id.casefold() + "/models/")
    }:
        raise OnboardingError("Provider and workspace model inventories differ. Retry discovery; no changes were sent.")
    snapshot = {"provider": deepcopy(provider), "models": deepcopy(models), "deployments": deepcopy(deployments)}
    by_deployment = {}
    actions, creates, deletes, synced = [], [], [], []
    for model in sorted(models.values(), key=lambda item: item["id"].casefold()):
        deployment = model["properties"].get("deployment")
        if not isinstance(deployment, dict):
            raise OnboardingError("A registered model lacks an authoritative deployment configuration.")
        deployment_id = deployment.get("resourceId")
        if (
            not isinstance(deployment_id, str)
            or not deployment_id.casefold().startswith(account.casefold() + "/deployments/")
            or not re.fullmatch(_NAME, deployment_id[len(account + "/deployments/"):])
        ):
            raise OnboardingError("A registered model lacks an unambiguous deployment in this Foundry account.")
        by_deployment.setdefault(deployment_id.casefold(), []).append(model)
        action = "unchanged" if deployment_id.casefold() in deployments else "delete"
        actions.append({"action": action, "name": model["name"], "resourceId": model["id"],
                        "deploymentResourceId": deployment_id})
        if action == "delete":
            deletes.append(("DELETE", model["id"], None))
        else:
            synced.append(model)
    for deployment_id, (name, deployment) in sorted(deployments.items()):
        if deployment_id in by_deployment:
            continue
        body = foundry_model_body(
            deployment["id"], name, deployment, new_rp=new_rp, api_version=gw_version,
        )
        if not body["properties"].get("supportedEndpoints"):
            continue
        if any(model["name"].casefold() == name.casefold() for model in models.values()):
            raise OnboardingError(f"Model name '{name}' is already registered; no changes were sent.")
        model_id = provider_id + "/models/" + name
        creates.append(("PUT", model_id, body))
        actions.append({"action": "create", "name": name, "resourceId": model_id,
                        "deploymentResourceId": deployment["id"]})
        synced.append({"id": model_id, "name": name})
    alias_actions, alias_writes = [], []
    if new_rp and (create_aliases or deletes):
        alias_actions, alias_writes, aliases = _plan_aliases(
            request, workspace, synced, deletes, create_aliases, gw_version,
        )
        snapshot["aliases"] = deepcopy(sorted(aliases, key=lambda item: item["id"].casefold()))
    return _Plan(
        {"providerName": provider_name, "providerId": provider_id, "foundryResourceId": account,
         "models": actions, "aliases": alias_actions},
        creates + alias_writes + deletes, snapshot,
    )


def sync_provider(
    request, root, provider_name, create_aliases, dry_run, yes, confirm, api_version=None,
):
    """Plan without writes; confirm and revalidate before a sequential reconciliation."""
    gw_version = (
        (api_version or AI_GATEWAY_API_VERSION)
        if "/aigateways/" in root.casefold()
        else LEGACY_SERVICE_API_VERSION
    )
    plan = _plan(request, root, provider_name, create_aliases, gw_version)
    if dry_run:
        return {**plan.result, "dryRun": True}
    confirm(
        f"Synchronizing model provider '{provider_name}' will update gateway models "
        "(including deleting stale models). Continue?", yes=yes,
    )
    if _plan(request, root, provider_name, create_aliases, gw_version) != plan:
        raise OnboardingError("Provider sync state changed during confirmation. Run --dry-run again; no changes were sent.")
    for method, path, body in plan.writes:
        current = request("GET", path, gw_version, None, True)
        if method == "PUT" and current is not None:
            raise OnboardingError(f"A resource appeared at '{path}'; sync stopped without overwriting it.")
        if method == "DELETE":
            expected = plan.snapshot["models"][path.casefold()]
            if not isinstance(current, dict) or current.get("properties") != expected.get("properties"):
                raise OnboardingError(f"Model '{path}' changed; sync stopped before deleting it.")
        request(method, path, gw_version, body, False)
    return {**plan.result, "dryRun": False}
