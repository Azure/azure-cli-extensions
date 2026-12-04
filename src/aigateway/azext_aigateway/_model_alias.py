# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Model-alias commands for the new aigateways resource type."""

import re
from copy import deepcopy

from azure.cli.core.azclierror import AzureResponseError, InvalidArgumentValueError
from azure.core.exceptions import ResourceExistsError
from knack.log import get_logger

ALIAS_NAME_PATTERN = r"^[a-zA-Z0-9_](?:[a-zA-Z0-9_.-]{0,78}[a-zA-Z0-9_])?$"
ROUTING_NAME_PATTERN = r"^\w$|^\w[\w\-./]*\w$"
logger = get_logger(__name__)

_BACKEND_MODEL_FIELDS = {
    "resource_id": ("resourceId", None),
    "selector_model_name": ("selectorModelName", None),
    "when": ("when", None),
    "priority": ("priority", None),
    "weight": ("weight", None),
}
_FAILURE_FIELDS = {
    "when": ("when", None),
    "retry_attempts": ("retryAttempts", None),
    "exclude_for": ("excludeFor", None),
}


def target_pattern(root_id):
    return re.compile(
        re.escape(root_id) + r"/workspaces/default/modelProviders/[^/?#]+/models/[^/?#]+",
        re.IGNORECASE,
    )


def validate_targets(targets, root_id):
    """Validate the current deterministic-routing target pool."""
    if not isinstance(targets, list) or not 1 <= len(targets) <= 30:
        raise InvalidArgumentValueError(
            "--backend-models must be a JSON array with 1 through 30 objects."
        )
    seen = set()
    shorthand_pattern = re.compile(r"^([^/?#]+)/(?:models/)?([^/?#]+)$")
    for target in targets:
        resource_id = target.get("resourceId") if isinstance(target, dict) else None
        if isinstance(resource_id, str) and not resource_id.startswith("/"):
            shorthand_match = shorthand_pattern.fullmatch(resource_id.strip())
            if shorthand_match:
                provider_seg, model_seg = shorthand_match.group(1), shorthand_match.group(2)
                resource_id = (
                    f"{root_id}/workspaces/default/modelProviders/"
                    f"{provider_seg}/models/{model_seg}"
                )
                target["resourceId"] = resource_id
        if not isinstance(resource_id, str) or not target_pattern(root_id).fullmatch(resource_id):
            raise InvalidArgumentValueError(
                "Each alias target must be a model ARM ID under the selected gateway's "
                f"default workspace ({root_id}/workspaces/default/modelProviders/"
                "{provider}/models/{model}) or a <provider>/<model> shorthand. No request was sent."
            )
        if resource_id.casefold() in seen:
            raise InvalidArgumentValueError("Each backend model can appear only once. No request was sent.")
        seen.add(resource_id.casefold())
        if "when" in target:
            when = target.get("when")
            if when is None:
                target.pop("when")
            elif not isinstance(when, str) or not when.strip():
                raise InvalidArgumentValueError(
                    "Each backend when expression must be nonempty."
                )
        if "selectorModelName" in target:
            selector_name = target.get("selectorModelName")
            if selector_name is None:
                target.pop("selectorModelName")
            elif not isinstance(selector_name, str) or not selector_name.strip():
                raise InvalidArgumentValueError(
                    "Each selectorModelName must be nonempty."
                )
        for field, minimum in (("priority", 0), ("weight", 1)):
            value = target.get(field)
            if value is None and len(targets) == 1:
                continue
            if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= 100:
                raise InvalidArgumentValueError(
                    f"Each target's {field} must be a whole number from {minimum} to 100. "
                    "Multi-target routing requires both priority and weight. No request was sent."
                )
    return targets


def merge_backend_models(
    current_backends,
    requested_backends,
    cleared_fields_by_id=None,
):
    """Keep unknown fields on requested backends that still target the same model."""
    if current_backends is None:
        current_backends = []
    if not isinstance(current_backends, list):
        raise InvalidArgumentValueError(
            "The current alias backendModels value is not an array; no update was sent."
        )
    current_by_id = {}
    for backend in current_backends:
        resource_id = backend.get("resourceId") if isinstance(backend, dict) else None
        if not isinstance(resource_id, str) or not resource_id:
            raise InvalidArgumentValueError(
                "The current alias has a backend without resourceId; no update was sent."
            )
        key = resource_id.casefold()
        if key in current_by_id:
            raise InvalidArgumentValueError(
                "The current alias has duplicate backend resourceId values; no update was sent."
            )
        current_by_id[key] = backend

    merged = []
    requested_ids = set()
    for backend in requested_backends:
        resource_id = backend.get("resourceId") if isinstance(backend, dict) else None
        if not isinstance(resource_id, str) or not resource_id:
            raise InvalidArgumentValueError(
                "Each requested alias backend must include resourceId; no update was sent."
            )
        key = resource_id.casefold()
        if key in requested_ids:
            raise InvalidArgumentValueError(
                "Each backend model can appear only once. No update was sent."
            )
        requested_ids.add(key)
        current = current_by_id.get(key)
        merged_backend = (
            {**deepcopy(current), **deepcopy(backend)}
            if current is not None
            else deepcopy(backend)
        )
        for field in (cleared_fields_by_id or {}).get(key, ()):
            merged_backend.pop(field, None)
        merged.append(merged_backend)
    return merged


def alias_properties(  # pylint: disable=too-many-branches
    args,
    root_id,
    creating,
    api_version="2026-11-01",
    current_properties=None,
):
    """Build only the supplied properties, using the confirmed aliasName field."""
    from azure.cli.core.aaz import has_value

    from ._policies import serialize_policies_for_api
    from .custom import _arg_value, _wire_object

    if api_version == "2025-09-01-preview":
        advanced_arguments = (
            "selection_order",
            "session_key",
            "auto_model_selection_objective",
            "allowed_request_overrides",
            "failures",
            "max_retry_attempts",
        )
        if any(has_value(getattr(args, name, None)) for name in advanced_arguments):
            raise InvalidArgumentValueError(
                "GA alias selection, session, automatic model selection, and "
                "failure settings require API version 2026-11-01."
            )
    properties = {}
    if has_value(args.backend_models):
        targets = _wire_object(
            _arg_value(args.backend_models),
            _BACKEND_MODEL_FIELDS,
        )
        if api_version == "2025-09-01-preview" and any(
            isinstance(target, dict)
            and any(field in target for field in ("when", "selectorModelName"))
            for target in targets
        ):
            raise InvalidArgumentValueError(
                "Backend when and selectorModelName require API version 2026-11-01."
            )
        cleared_fields_by_index = {
            index: {
                field
                for field in ("when", "selectorModelName")
                if field in target and target[field] is None
            }
            for index, target in enumerate(targets)
            if isinstance(target, dict)
        }
        requested_backends = validate_targets(targets, root_id)
        cleared_fields_by_id = {
            backend["resourceId"].casefold(): cleared_fields_by_index.get(
                index,
                set(),
            )
            for index, backend in enumerate(requested_backends)
        }
        current_backends = (
            current_properties.get("backendModels")
            if isinstance(current_properties, dict)
            else None
        )
        properties["backendModels"] = (
            requested_backends
            if current_backends is None
            else merge_backend_models(
                current_backends,
                requested_backends,
                cleared_fields_by_id,
            )
        )
    elif creating:
        raise InvalidArgumentValueError("--backend-models is required to create an alias.")
    for argument, wire in (
        ("routing_name", "aliasName"), ("description", "description"),
        ("policies", "policies"), ("selection_order", "selectionOrder"),
        ("max_retry_attempts", "maxRetryAttempts"),
    ):
        value = getattr(args, argument, None)
        if has_value(value):
            properties[wire] = _arg_value(value)
    session_key = getattr(args, "session_key", None)
    if has_value(session_key):
        key = _arg_value(session_key)
        if not isinstance(key, str) or not key.strip():
            raise InvalidArgumentValueError("--session-key must be a nonempty CEL expression.")
        properties["sessionBackendPreference"] = {"key": key}
    objective = getattr(args, "auto_model_selection_objective", None)
    overrides = getattr(args, "allowed_request_overrides", None)
    auto_changes = {}
    if has_value(objective):
        auto_changes["objective"] = _arg_value(objective)
    if has_value(overrides):
        auto_changes["allowedRequestOverrides"] = _arg_value(overrides)
    if auto_changes:
        current_auto = (
            current_properties.get("autoModelSelection")
            if isinstance(current_properties, dict)
            else None
        )
        properties["autoModelSelection"] = {
            **(current_auto if isinstance(current_auto, dict) else {}),
            **auto_changes,
        }
    failures = getattr(args, "failures", None)
    if has_value(failures):
        converted = _wire_object(_arg_value(failures), _FAILURE_FIELDS)
        if not isinstance(converted, list):
            raise InvalidArgumentValueError("--failures must be a JSON array.")
        for failure in converted:
            if not isinstance(failure, dict) or not isinstance(failure.get("when"), str) or not failure["when"].strip():
                raise InvalidArgumentValueError("Each failure rule requires a nonempty when expression.")
            retry_attempts = failure.get("retryAttempts")
            if isinstance(retry_attempts, bool) or (
                retry_attempts is not None
                and (not isinstance(retry_attempts, int) or retry_attempts < 0)
            ):
                raise InvalidArgumentValueError("failure retryAttempts must be a nonnegative integer.")
        properties["failures"] = converted
    max_retries = properties.get("maxRetryAttempts")
    if isinstance(max_retries, bool) or (
        max_retries is not None and (not isinstance(max_retries, int) or max_retries < 0)
    ):
        raise InvalidArgumentValueError("--max-retry-attempts must be a nonnegative integer.")
    selection = properties.get("selectionOrder")
    if selection is not None:
        if len(selection) != len(set(selection)):
            raise InvalidArgumentValueError("--selection-order cannot contain duplicate stages.")
        if selection.count("priority") != 1:
            raise InvalidArgumentValueError("--selection-order requires exactly one priority stage.")
        if creating and "sessionBackendPreference" in selection and "sessionBackendPreference" not in properties:
            raise InvalidArgumentValueError("--session-key is required with sessionBackendPreference.")
        if creating and "autoModelSelection" in selection:
            auto = properties.get("autoModelSelection") or {}
            if not auto.get("objective"):
                raise InvalidArgumentValueError(
                    "--auto-model-selection-objective is required with autoModelSelection."
                )
            if any(not target.get("selectorModelName") for target in properties.get("backendModels", [])):
                raise InvalidArgumentValueError(
                    "Every backend model requires selector-model-name with autoModelSelection."
                )
    if "policies" in properties:
        properties["policies"] = serialize_policies_for_api(
            properties["policies"], api_version,
        )
    if creating and "aliasName" not in properties:
        # Client-side default; the service is not claimed to apply one.
        properties["aliasName"] = _arg_value(args.alias_name)
    if not properties:
        raise InvalidArgumentValueError("Specify at least one alias property to update.")
    return {"properties": properties}


def write_alias(command, client):
    """Create, set, or mutate an alias using the current resource version."""
    from ._rp import _etag, child_path, child_request

    name = command.name
    path = child_path(command, client)
    creating = name.endswith(" create")
    setting = name.endswith(" set")
    deleting = name.endswith(" delete")
    body = (
        None
        if deleting or setting
        else alias_properties(command.ctx.args, client.resource_id, creating, api_version=client.version)
    )
    if creating:
        if not getattr(command, "_explicit_gateway_target", False):
            client.get()
        existing, _ = child_request(command, client, "AIGatewayModelAlias_Get", missing_ok=True)
        if existing is not None:
            raise ResourceExistsError(
                "This model alias already exists; use model-alias set or model-alias update."
            )
        logger.info(
            "The service does not enforce atomic alias creation. Avoid concurrent "
            "creation of this ARM alias name; an alias created after this existence "
            "check could be overwritten."
        )
        operation = "AIGatewayModelAlias_CreateOrUpdate"
        headers = {"If-None-Match": "*"}
    elif setting:
        if not getattr(command, "_explicit_gateway_target", False):
            client.get()
        existing, response = child_request(
            command, client, "AIGatewayModelAlias_Get", missing_ok=True,
        )
        if existing is None:
            body = alias_properties(
                command.ctx.args, client.resource_id, True, api_version=client.version,
            )
            logger.info(
                "The service does not enforce atomic alias creation. Avoid "
                "concurrent creation of this ARM alias name."
            )
            operation = "AIGatewayModelAlias_CreateOrUpdate"
            headers = {"If-None-Match": "*"}
        else:
            body = alias_properties(
                command.ctx.args,
                client.resource_id,
                False,
                api_version=client.version,
                current_properties=existing.get("properties") if isinstance(existing, dict) else None,
            )
            verify_alias_id(
                existing.get("id") if isinstance(existing, dict) else None,
                path,
                collection=False,
            )
            headers = {"If-Match": _etag(existing, response, "model alias")}
            operation = "AIGatewayModelAlias_Update"
    else:
        payload, response = child_request(command, client, "AIGatewayModelAlias_Get")
        verify_alias_id(
            payload.get("id") if isinstance(payload, dict) else None, path, collection=False,
        )
        headers = {"If-Match": _etag(payload, response, "model alias")}
        operation = "AIGatewayModelAlias_Delete" if deleting else "AIGatewayModelAlias_Update"
        if not deleting:
            body = alias_properties(
                command.ctx.args,
                client.resource_id,
                False,
                api_version=client.version,
                current_properties=payload.get("properties") if isinstance(payload, dict) else None,
            )
    result, _ = child_request(command, client, operation, body, headers)
    if deleting:
        return None
    if not isinstance(result, dict) or not result.get("id") or not isinstance(result.get("properties"), dict):
        result, _ = child_request(command, client, "AIGatewayModelAlias_Get")
    if not isinstance(result, dict):
        raise AzureResponseError("The alias write has no authoritative resource response.")
    verify_alias_id(result.get("id"), path, collection=False)
    return result


def validate_continuation(cli_ctx, next_link, collection_path, api_version):
    """Allow a continuation only for the selected alias collection."""
    from urllib.parse import parse_qs, urlsplit

    from ._rp import validate_arm_url

    parts = urlsplit(validate_arm_url(cli_ctx, next_link))
    versions = parse_qs(parts.query).get("api-version", [api_version])
    if (
        parts.path.rstrip("/").casefold() != collection_path.rstrip("/").casefold()
        or parts.fragment or versions != [api_version]
    ):
        raise AzureResponseError(
            "The alias continuation points outside the selected gateway's alias "
            "collection; no further request was sent."
        )
    return next_link


def validate_alias_name(alias_name):
    """Reject alias names that cannot form a single, valid ARM path segment.

    Must run before any network call: a name containing '/', '..', '?', '#',
    whitespace, or exceeding the length bound could otherwise alter the
    requested ARM path once interpolated into the alias URL.
    """
    if not isinstance(alias_name, str) or not re.fullmatch(ALIAS_NAME_PATTERN, alias_name):
        raise InvalidArgumentValueError(
            f"Invalid model alias name '{alias_name}'. It must be 1-80 characters of letters, "
            "digits, '_', '-', or '.', starting and ending with a letter, "
            "digit, or underscore; no request was sent."
        )


def default_alias(model):
    """Build the same explicit 1:1 alias for pipeline and provider-sync callers."""
    model_name = model.get("name") or model["id"].rsplit("/", 1)[-1]
    if (
        not isinstance(model_name, str) or not 1 <= len(model_name) <= 256
        or not re.fullmatch(ROUTING_NAME_PATTERN, model_name)
    ):
        raise InvalidArgumentValueError("The model name is not a valid callable routing name.")
    alias_name = re.sub(r"[^a-zA-Z0-9_.-]", "-", model_name).strip(".-")[:80].rstrip(".-")
    validate_alias_name(alias_name)
    return alias_name, {
        "aliasName": model_name,
        "backendModels": [{"resourceId": model["id"], "priority": 0, "weight": 100}],
    }


def selected_alias_path(root_id, alias_name):
    """The ARM path of the selected alias, or of its collection when no name is given."""
    path = f"{root_id}/workspaces/default/aliases"
    return f"{path}/{alias_name}" if alias_name else path


def verify_alias_id(resource_id, expected_path, collection):
    """Return the real returned ID only if it is the selected alias or a member of its collection."""
    expected = expected_path.rstrip("/")
    scope = expected if collection else expected.rsplit("/", 1)[0]
    member = False
    if isinstance(resource_id, str) and resource_id[:len(scope) + 1].casefold() == (scope + "/").casefold():
        leaf = resource_id[len(scope) + 1:]
        member = re.fullmatch(ALIAS_NAME_PATTERN, leaf) is not None
        if member and not collection:
            member = leaf.casefold() == expected.rsplit("/", 1)[1].casefold()
    if not member:
        raise AzureResponseError(
            "The alias response is not the requested alias of the selected gateway "
            "(different gateway, collection or alias name); it was not returned."
        )
    return resource_id


def reject_legacy_family():
    raise InvalidArgumentValueError(
        "Model aliases are available only on Microsoft.ApiManagement/aigateways "
        "gateways. This gateway uses the legacy service resource type; no alias "
        "request was sent."
    )
