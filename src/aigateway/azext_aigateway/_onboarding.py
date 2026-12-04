# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Pure onboarding orchestration for golden-path AI Gateway workflows.

This module exists for multi-resource flows that cannot be expressed as one
Swagger operation, such as Foundry deployment onboarding and bulk account
import. It keeps ARM body construction, idempotency checks, and retry logic
framework-free so it can be unit-tested without azure-cli-core. AAZ argument
schemas, HTTP transport, logging, help text, and single-resource CRUD
passthrough belong in custom.py instead.
"""

import re
import uuid
from copy import deepcopy
from typing import Any, Callable, Mapping, Optional
from urllib.parse import parse_qs, urlencode, urlsplit

from ._policies import new_rp_policies, serialize_policies_for_api  # noqa: F401 # pylint: disable=unused-import
from ._wire import (
    is_november_api,
    serialize_model_body,
    serialize_model_provider_body,
    validate_model_endpoints,
)


AI_GATEWAY_API_VERSION = "2026-11-01"
LEGACY_SERVICE_API_VERSION = "2025-09-01-preview"
FOUNDRY_API_VERSION = "2025-04-01-preview"
ROLE_ASSIGNMENT_API_VERSION = "2022-04-01"
FOUNDRY_USER_ROLE_ID = "53ca6127-db72-4b80-b1b0-d745d6d5456d"
FOUNDRY_TOKEN_RESOURCE = "https://cognitiveservices.azure.com/"
# One AI Gateway Foundry provider represents one Cognitive Services account.
# The provider resource name and display name default to that account's own
# resource name; there is no singleton default provider name anymore.
FOUNDRY_ACCOUNT_KINDS = {"aiservices", "openai"}
SUPPORTED_MODEL_ENDPOINTS = [
    "/openai/v1/chat/completions",
    "/openai/v1/responses",
]
CAPABILITY_ENDPOINTS = (
    ("chatCompletion", "/openai/v1/chat/completions"),
    ("responses", "/openai/v1/responses"),
    ("completion", "/openai/v1/completions"),
    ("embeddings", "/openai/v1/embeddings"),
    ("imageGenerations", "/openai/v1/images/generations"),
)

_ACCOUNT_ID = re.compile(
    r"^/subscriptions/(?P<subscription>[^/]+)"
    r"/resourceGroups/(?P<resource_group>[^/]+)"
    r"/providers/Microsoft\.CognitiveServices/accounts/(?P<account>[^/]+)$",
    re.IGNORECASE,
)
_MODEL_RESOURCE_ID = re.compile(
    r"/modelProviders/(?P<provider>[^/]+)/models/(?P<model>[^/]+)$",
    re.IGNORECASE,
)


class OnboardingError(ValueError):
    pass


def parse_piped_foundry_accounts(payload: Any) -> list[dict[str, str]]:
    """Extract Foundry account resource IDs from piped JSON input.

    `payload` is the parsed JSON from a command such as
    'az cognitiveservices account list', so callers can compose flows like
    'az cognitiveservices account list -g <rg> | az aigateway
    model-provider create'. Only accounts of kind aiservices or openai are kept;
    other Cognitive Services accounts are skipped with no error, since a
    plain account list is expected to contain a mix of kinds.
    """
    if isinstance(payload, dict):
        payload = [payload]
    if not isinstance(payload, list):
        raise OnboardingError(
            "Piped input must be a JSON object or array produced by "
            "'az cognitiveservices account list' or 'az cognitiveservices "
            "account show'."
        )

    resource_ids = []
    seen = set()
    for index, item in enumerate(payload):
        if not isinstance(item, dict):
            raise OnboardingError(
                f"Piped item {index} must be a Cognitive Services account "
                "object."
            )
        kind = str(item.get("kind") or "").strip().casefold()
        if kind not in FOUNDRY_ACCOUNT_KINDS:
            continue
        resource_id = item.get("id")
        if not isinstance(resource_id, str) or not resource_id.strip():
            raise OnboardingError(
                f"Piped account at item {index} has no valid resource ID."
            )
        resource_id = resource_id.strip()
        if resource_id.casefold() in seen:
            continue
        seen.add(resource_id.casefold())
        resource_ids.append(resource_id)

    if not resource_ids:
        raise OnboardingError(
            "Piped input contains no AIServices or OpenAI accounts."
        )
    return resource_ids


def parse_foundry_resource_id(resource_id: str) -> dict[str, str]:
    normalized = (resource_id or "").strip().rstrip("/")
    match = _ACCOUNT_ID.fullmatch(normalized)
    if not match:
        raise OnboardingError(
            "--foundry-resource-id must identify a "
            "Microsoft.CognitiveServices/accounts resource."
        )
    return {
        **match.groupdict(),
        "resource_id": normalized,
    }


def deterministic_role_assignment_name(
    foundry_resource_id: str,
    gateway_resource_id: str,
    principal_id: str,
) -> str:
    seed = "|".join(
        (
            foundry_resource_id.lower(),
            gateway_resource_id.lower(),
            principal_id.lower(),
            FOUNDRY_USER_ROLE_ID,
        )
    )
    return str(uuid.uuid5(uuid.NAMESPACE_URL, seed))


def account_display_name(
    account: Mapping[str, Any],
    foundry: Mapping[str, str],
) -> str:
    """Resolve the Cognitive Services account's own resource name.

    Prefers the authoritative ``name`` on the account GET response and falls
    back to the resource ID segment already parsed by
    parse_foundry_resource_id. Both a Foundry provider's resource name and
    its display name default to this value; there is no singleton default
    provider name.
    """
    return str(account.get("name") or foundry["account"])


def foundry_provider_body(
    foundry_resource_id: str,
    endpoint: str,
    display_name: str,
    description: Optional[str] = None,
    api_version: str = LEGACY_SERVICE_API_VERSION,
) -> dict[str, Any]:
    properties: dict[str, Any] = {
        "kind": "Foundry",
        "displayName": display_name,
        "foundry": {
            "endpoint": endpoint.rstrip("/") + "/",
            "resourceIds": [foundry_resource_id],
            "authentication": {
                "kind": "ManagedIdentity",
                "managedIdentity": {
                    "resource": FOUNDRY_TOKEN_RESOURCE,
                },
            },
        },
    }
    if description is not None:
        properties["description"] = description
    body = {"properties": properties}
    if is_november_api(api_version):
        return serialize_model_provider_body(body, api_version=api_version, is_patch=False)
    return body


def _derive_model_surface(
    model: Mapping[str, Any],
    capabilities: Any,
    api_format: Optional[str] = None,
    supported_endpoints: Optional[list[str]] = None,
) -> tuple[str, list[str]]:
    model_format = str(model.get("format") or "").strip().casefold()
    resolved_api_format = (
        api_format
        if api_format
        else (
            "AnthropicMessages"
            if model_format == "anthropic"
            else "OpenAIChatCompletions"
        )
    )
    if supported_endpoints is not None:
        return resolved_api_format, list(supported_endpoints)
    if api_format is not None:
        explicit_endpoint = {
            "openaichatcompletions": "/openai/v1/chat/completions",
            "responsesapi": "/openai/v1/responses",
            "anthropicmessages": "/anthropic/v1/messages",
        }.get(str(api_format).strip().casefold())
        if explicit_endpoint:
            return resolved_api_format, [explicit_endpoint]
    if (
        model_format == "anthropic"
        or str(resolved_api_format).strip().casefold() == "anthropicmessages"
    ):
        return resolved_api_format, ["/anthropic/v1/messages"]
    if isinstance(capabilities, Mapping) and capabilities:
        derived = [
            endpoint
            for capability, endpoint in CAPABILITY_ENDPOINTS
            if str(capabilities.get(capability, "")).strip().casefold()
            == "true"
        ]
        return resolved_api_format, derived
    return resolved_api_format, []


def foundry_model_body(
    deployment_resource_id: str,
    deployment_name: str,
    deployment: Mapping[str, Any],
    policies: Optional[list[dict[str, Any]]] = None,
    new_rp: bool = False,
    api_format: Optional[str] = None,
    supported_endpoints: Optional[list[str]] = None,
    endpoints: Optional[list[dict[str, str]]] = None,
    api_version: Optional[str] = None,
    display_name: Optional[str] = None,
    description: Optional[str] = None,
) -> dict[str, Any]:
    effective_version = api_version or (
        AI_GATEWAY_API_VERSION if new_rp else LEGACY_SERVICE_API_VERSION
    )
    properties = deployment.get("properties") or {}
    model = properties.get("model") or {}
    deployment_config = {
        "resourceId": deployment_resource_id,
        "modelName": deployment_name,
    }
    if model.get("version"):
        deployment_config["modelVersion"] = model["version"]
    resolved_api_format, resolved_endpoints = _derive_model_surface(
        model,
        properties.get("capabilities"),
        api_format=api_format,
        supported_endpoints=supported_endpoints,
    )
    body_properties: dict[str, Any] = {
        "displayName": (
            display_name
            if display_name is not None
            else (model.get("name") or deployment_name)
        ),
        "apiFormat": resolved_api_format,
        "deployment": deployment_config,
    }
    if description is not None:
        body_properties["description"] = description
    if supported_endpoints is not None or endpoints is None:
        body_properties["supportedEndpoints"] = resolved_endpoints
    if endpoints is not None:
        if not is_november_api(effective_version):
            raise OnboardingError(
                "--endpoints is supported only with API version 2026-11-01."
            )
        try:
            body_properties["endpoints"] = validate_model_endpoints(endpoints)
        except ValueError as ex:
            raise OnboardingError(str(ex)) from ex
    if policies is not None:
        body_properties["policies"] = (
            serialize_policies_for_api(policies, effective_version)
            if new_rp
            else deepcopy(policies)
        )
    body = {"properties": body_properties}
    if new_rp and is_november_api(effective_version):
        return serialize_model_body(body, api_version=effective_version)
    return body


def _is_new_gateway(resource_id):
    return "/providers/microsoft.apimanagement/aigateways/" in resource_id.casefold()


def _contains(current: Any, expected: Any) -> bool:
    """Return True when current already contains the expected structure."""
    if isinstance(expected, Mapping):
        return isinstance(current, Mapping) and all(
            key in current and _contains(current[key], value)
            for key, value in expected.items()
        )
    if isinstance(expected, list):
        return (
            isinstance(current, list)
            and len(current) == len(expected)
            and all(
                _contains(current_item, expected_item)
                for current_item, expected_item in zip(current, expected)
            )
        )
    return current == expected


def _canonical_model_reference(value):
    if not isinstance(value, str):
        return value
    return value.rstrip("/").casefold() if value.startswith("/") else value


def _canonical_model_value(value, path=""):
    if isinstance(value, Mapping):
        result = {}
        for key, item in value.items():
            child_path = f"{path}.{key}" if path else key
            result[key] = _canonical_model_value(item, child_path)
        return result
    if isinstance(value, list):
        return [
            _canonical_model_value(item, f"{path}[{index}]")
            for index, item in enumerate(value)
        ]
    if path.endswith("resourceId"):
        return _canonical_model_reference(value)
    return value


def _first_supplied_difference(current, expected, path=""):
    if isinstance(expected, Mapping):
        if not isinstance(current, Mapping):
            return path
        for key, value in expected.items():
            child_path = f"{path}.{key}" if path else key
            if key not in current:
                if value is None or (key == "policies" and value == []):
                    continue
                return child_path
            difference = _first_supplied_difference(
                current[key],
                value,
                child_path,
            )
            if difference:
                return difference
        return ""
    if isinstance(expected, list):
        if not isinstance(current, list) or len(current) != len(expected):
            return path
        for index, (current_item, expected_item) in enumerate(
            zip(current, expected)
        ):
            difference = _first_supplied_difference(
                current_item,
                expected_item,
                f"{path}[{index}]",
            )
            if difference:
                return difference
        return ""
    return "" if current == expected else path


def model_create_difference(current, desired, supplied_fields):
    """Return the first supplied writable field that differs."""
    current_properties = (
        current.get("properties")
        if isinstance(current, Mapping)
        and isinstance(current.get("properties"), Mapping)
        else {}
    )
    desired_properties = (
        desired.get("properties")
        if isinstance(desired, Mapping)
        and isinstance(desired.get("properties"), Mapping)
        else {}
    )
    expected = {
        field: desired_properties[field]
        for field in supplied_fields
        if field in desired_properties
    }
    return _first_supplied_difference(
        _canonical_model_value(current_properties),
        _canonical_model_value(expected),
        "properties",
    )


def _first_setting_difference(current: Any, expected: Any, path: str = "") -> str:
    if isinstance(expected, Mapping):
        if not isinstance(current, Mapping):
            return path
        for key, value in expected.items():
            if key in {"displayName", "description"}:
                continue
            child_path = f"{path}.{key}" if path else key
            if key not in current:
                return child_path
            difference = _first_setting_difference(current[key], value, child_path)
            if difference:
                return difference
        return ""
    if isinstance(expected, list):
        if not isinstance(current, list) or len(current) != len(expected):
            return path
        for index, (current_item, expected_item) in enumerate(zip(current, expected)):
            difference = _first_setting_difference(
                current_item, expected_item, f"{path}[{index}]",
            )
            if difference:
                return difference
        return ""
    return "" if current == expected else path


def _system_identity(identity: Optional[Mapping[str, Any]]) -> dict[str, Any]:
    identity = identity or {}
    user_assigned = dict(identity.get("userAssignedIdentities") or {})
    configuration = {
        "type": (
            "SystemAssigned, UserAssigned"
            if user_assigned
            else "SystemAssigned"
        )
    }
    if user_assigned:
        configuration["userAssignedIdentities"] = user_assigned
    return configuration


def inventory_continuation_key(path, collection, api_version, arm_origin=None):
    """Canonicalize page identity while rejecting continuations outside the collection."""
    if not isinstance(path, str) or any(ord(char) < 32 or ord(char) == 127 for char in path):
        raise OnboardingError("Inventory returned an invalid continuation.")
    try:
        parts = urlsplit(path)
    except ValueError as ex:
        raise OnboardingError("Inventory returned a malformed continuation URL.") from ex
    collection = urlsplit(collection).path.rstrip("/").casefold()
    query = parse_qs(parts.query, keep_blank_values=True)
    if (
        "\\" in path or parts.fragment
        or parts.path.rstrip("/").casefold() != collection
        or query.get("api-version", [api_version]) != [api_version]
        or (parts.netloc and (
            parts.scheme.casefold() != "https"
            or (arm_origin and parts.netloc.casefold() != urlsplit(arm_origin).netloc.casefold())
        ))
        or (parts.scheme and not parts.netloc)
        or not parts.path.startswith("/")
    ):
        raise OnboardingError("Inventory continuation left its selected ARM origin, collection, or API version.")
    query["api-version"] = [api_version]
    return collection, urlencode(sorted((name, sorted(values)) for name, values in query.items()), doseq=True)


def _list_all(
    request: "Request",
    resource_id: str,
    api_version: str,
    arm_origin: str = "https://management.azure.com",
) -> list[dict[str, Any]]:
    """Require complete pages and keep continuations on the selected ARM collection."""
    items: list[dict[str, Any]] = []
    next_id: Optional[str] = resource_id
    seen = set()
    while next_id:
        key = inventory_continuation_key(next_id, resource_id, api_version, arm_origin)
        if key in seen:
            raise OnboardingError("Inventory returned a repeated continuation.")
        seen.add(key)
        page = request("GET", next_id, api_version, None, False)
        if (
            not isinstance(page, dict) or not isinstance(page.get("value"), list)
            or not all(isinstance(item, dict) for item in page["value"])
        ):
            raise OnboardingError("Inventory requires a complete value[] envelope.")
        items.extend(page["value"])
        next_id = page.get("nextLink")
        if next_id is not None and (not isinstance(next_id, str) or not next_id):
            raise OnboardingError("Inventory returned an invalid continuation.")
    return items


def _validate_resource_name(value, label):
    if not isinstance(value, str) or not re.fullmatch(r"(?!\.{1,2}$)[a-zA-Z0-9_.()-]{1,80}", value):
        raise OnboardingError(f"{label} must be a valid single ARM resource-name segment.")
    return value


def _deployment_name(deployment):
    name = deployment.get("name")
    if name is None:
        resource_id = deployment.get("id")
        name = resource_id.rsplit("/", 1)[-1] if isinstance(resource_id, str) else None
    return _validate_resource_name(name, "Deployment name")


def _model_provider_and_name(model: Mapping[str, Any]) -> tuple[str, str]:
    """Parse the provider and model name out of a listed model resource."""
    match = _MODEL_RESOURCE_ID.search(str(model.get("id") or ""))
    if match:
        return match.group("provider"), match.group("model")
    return "", str(model.get("name") or "")


Request = Callable[
    [str, str, str, Optional[Mapping[str, Any]], bool],
    Optional[dict[str, Any]],
]


class FoundryOnboarding:
    """Compose the Foundry onboarding flow through idempotent ARM calls."""

    def __init__(
        self,
        request: Request,
        sleep: Callable[[float], None],
        identity_attempts: int = 30,
        arm_origin: str = "https://management.azure.com",
        api_version: Optional[str] = None,
    ):
        self.request = request
        self.sleep = sleep
        self.identity_attempts = identity_attempts
        self.arm_origin = arm_origin
        self.api_version = api_version

    def _gateway_api_version(self, resource_id: str) -> str:
        if _is_new_gateway(resource_id):
            return self.api_version or AI_GATEWAY_API_VERSION
        return LEGACY_SERVICE_API_VERSION

    @staticmethod
    def _comparable_provider(
        provider: Optional[dict[str, Any]],
        gw_version: str,
    ) -> Optional[dict[str, Any]]:
        if not isinstance(provider, dict):
            return provider
        props = provider.get("properties")
        if not isinstance(props, dict):
            return provider
        if is_november_api(gw_version) and "modelProviderType" not in props and "kind" in props:
            return serialize_model_provider_body(
                provider,
                api_version=gw_version,
                is_patch=False,
            )
        return provider

    def register(
        self,
        gateway_resource_id: str,
        workspace_name: str,
        foundry_resource_id: str,
        deployment_name: str,
        model_name: Optional[str] = None,
        provider_name: Optional[str] = None,
        policies: Optional[list[dict[str, Any]]] = None,
        api_format: Optional[str] = None,
        supported_endpoints: Optional[list[str]] = None,
        endpoints: Optional[list[dict[str, str]]] = None,
        display_name: Optional[str] = None,
        description: Optional[str] = None,
    ) -> dict[str, Any]:
        if not deployment_name:
            raise OnboardingError("--deployment is required.")
        _validate_resource_name(deployment_name, "Deployment name")
        model_name = model_name or deployment_name
        _validate_resource_name(model_name, "Model name")
        if provider_name is not None:
            _validate_resource_name(provider_name, "Provider name")

        foundry, account, endpoint = self._validate_account(
            foundry_resource_id
        )
        foundry_resource_id = foundry["resource_id"]
        # The provider resource name and display name default to the
        # account's own resource name; --provider-name is an advanced
        # override for callers who already used that name for something
        # else.
        model_display_name = display_name
        provider_display_name = account_display_name(account, foundry)
        provider_name = provider_name or provider_display_name
        _validate_resource_name(provider_name, "Provider name")

        deployment_resource_id = (
            f"{foundry_resource_id}/deployments/{deployment_name}"
        )
        deployment = self._required_get(
            deployment_resource_id,
            FOUNDRY_API_VERSION,
            f"Deployment '{deployment_name}'",
        )
        is_new = _is_new_gateway(gateway_resource_id)
        gw_version = self._gateway_api_version(gateway_resource_id)
        model_body = foundry_model_body(
            deployment_resource_id,
            deployment_name,
            deployment,
            policies=policies,
            new_rp=is_new,
            api_format=api_format,
            supported_endpoints=supported_endpoints,
            endpoints=endpoints,
            api_version=gw_version,
            display_name=model_display_name,
            description=description,
        )
        if (
            "endpoints" not in model_body["properties"]
            and not model_body["properties"].get("supportedEndpoints")
        ):
            raise OnboardingError(
                f"Foundry deployment '{deployment_name}' does not advertise "
                "supported AI Gateway inference endpoints (chatCompletion, "
                "completion, responses, or embeddings). Specify "
                "'--supported-endpoints' explicitly if this deployment is "
                "supported by AI Gateway."
            )
        workspace_id = f"{gateway_resource_id}/workspaces/{workspace_name}"
        model_id = (
            f"{workspace_id}/modelProviders/{provider_name}/models/{model_name}"
        )
        current_model = self.request(
            "GET",
            model_id,
            gw_version,
            None,
            True,
        )
        if current_model:
            supplied_fields = {"deployment"}
            if api_format is not None:
                supplied_fields.add(
                    "apiFormat"
                    if "apiFormat" in model_body["properties"]
                    else "supportedEndpoints"
                )
            if supported_endpoints is not None:
                supplied_fields.add("supportedEndpoints")
            if endpoints is not None:
                supplied_fields.add("endpoints")
            if policies is not None:
                supplied_fields.add("policies")
            if model_display_name is not None:
                supplied_fields.add("displayName")
            if description is not None:
                supplied_fields.add("description")
            difference = model_create_difference(
                current_model,
                model_body,
                supplied_fields,
            )
            if difference:
                raise OnboardingError(
                    f"Model '{model_name}' already exists and differs at "
                    f"'{difference}'. Use model update to change it."
                )

        self._check_provider(
            workspace_id,
            provider_name,
            foundry_resource_id,
            endpoint,
            provider_display_name,
        )
        _gateway, principal_id = self._ensure_gateway_ready(
            gateway_resource_id
        )
        self._ensure_role_assignment(
            foundry_resource_id,
            gateway_resource_id,
            foundry["subscription"],
            principal_id,
        )
        workspace_id = (
            f"{gateway_resource_id}/workspaces/{workspace_name}"
        )
        provider_id, _ = self._ensure_provider(
            workspace_id,
            provider_name,
            foundry_resource_id,
            endpoint,
            provider_display_name,
        )
        if current_model:
            return deepcopy(current_model)

        model_id = f"{provider_id}/models/{model_name}"
        result = self.request(
            "PUT",
            model_id,
            gw_version,
            model_body,
            False,
        )

        parent_type = (
            "Microsoft.ApiManagement/aigateways"
            if is_new
            else "Microsoft.ApiManagement/service"
        )
        resource_type = f"{parent_type}/workspaces/modelProviders/models"
        if not isinstance(result, dict) or not isinstance(result.get("properties"), dict):
            fetched = self.request(
                "GET",
                model_id,
                gw_version,
                None,
                True,
            )
            result = (
                deepcopy(fetched)
                if isinstance(fetched, dict) and isinstance(fetched.get("properties"), dict)
                else deepcopy(model_body)
            )
        else:
            result = deepcopy(result)
        result.setdefault("id", model_id)
        result.setdefault("name", model_name)
        result.setdefault("type", resource_type)
        return result

    def create_provider(
        self,
        gateway_resource_id: str,
        workspace_name: str,
        foundry_resource_id: str,
        provider_name: Optional[str] = None,
        display_name: Optional[str] = None,
        description: Optional[str] = None,
    ) -> dict[str, Any]:
        """Create or update one Foundry model-provider resource and its RBAC."""
        if provider_name is not None:
            _validate_resource_name(provider_name, "Provider name")

        foundry, account, endpoint = self._validate_account(
            foundry_resource_id
        )
        foundry_resource_id = foundry["resource_id"]
        default_display = account_display_name(account, foundry)
        provider_name = provider_name or default_display
        _validate_resource_name(provider_name, "Provider name")

        gw_version = self._gateway_api_version(gateway_resource_id)
        workspace_id = f"{gateway_resource_id}/workspaces/{workspace_name}"
        provider_id = f"{workspace_id}/modelProviders/{provider_name}"
        existing_provider = self.request(
            "GET",
            provider_id,
            gw_version,
            None,
            True,
        )
        existing_properties = (
            existing_provider.get("properties")
            if isinstance(existing_provider, dict)
            and isinstance(existing_provider.get("properties"), dict)
            else {}
        )
        effective_display_name = (
            display_name
            if display_name is not None
            else (existing_properties.get("displayName") or default_display)
        )
        effective_description = (
            description
            if description is not None
            else existing_properties.get("description")
        )
        provider_body = foundry_provider_body(
            foundry_resource_id,
            endpoint,
            effective_display_name,
            description=effective_description,
            api_version=gw_version,
        )
        comparable_existing = self._comparable_provider(
            existing_provider, gw_version
        )
        difference = _first_setting_difference(
            comparable_existing, provider_body
        )
        if existing_provider and difference:
            raise OnboardingError(
                f"Provider '{provider_name}' already has a different Foundry "
                f"setting '{difference}'. Choose another --provider-name."
            )

        _gateway, principal_id = self._ensure_gateway_ready(gateway_resource_id)
        self._ensure_role_assignment(
            foundry_resource_id,
            gateway_resource_id,
            foundry["subscription"],
            principal_id,
        )

        is_new = _is_new_gateway(gateway_resource_id)
        resource_type = (
            "Microsoft.ApiManagement/aigateways/workspaces/modelProviders"
            if is_new
            else "Microsoft.ApiManagement/service/workspaces/modelProviders"
        )
        needs_put = not _contains(comparable_existing, provider_body)
        result = existing_provider
        if needs_put:
            result = self.request(
                "PUT",
                provider_id,
                gw_version,
                provider_body,
                False,
            )
        if not isinstance(result, dict) or not isinstance(
            result.get("properties"), dict
        ):
            fetched = self.request(
                "GET",
                provider_id,
                gw_version,
                None,
                True,
            )
            result = (
                deepcopy(fetched)
                if isinstance(fetched, dict)
                and isinstance(fetched.get("properties"), dict)
                else deepcopy(provider_body)
            )
        else:
            result = deepcopy(result)
        result.setdefault("id", provider_id)
        result.setdefault("name", provider_name)
        result.setdefault("type", resource_type)
        return result

    def import_account(
        self,
        gateway_resource_id: str,
        workspace_name: str,
        foundry_resource_id: str,
        provider_name: Optional[str] = None,
        policies: Optional[list[dict[str, Any]]] = None,
    ) -> dict[str, Any]:
        """Bulk-import every current deployment of one Foundry account.

        This is the primary Foundry onboarding journey: one account becomes
        one account-named provider, its shared managed-identity
        authentication and gateway RBAC are created or reused once, every
        current deployment is discovered, gateway-wide model-name conflicts
        are preflighted before any model is written, and every
        non-conflicting deployment is registered under its deployment name.
        Existing registrations that already point at the same deployment
        are left untouched and reported as unchanged; conflicting names are
        skipped and reported as failed instead of raising, so one bad
        deployment never blocks the rest of the import.
        """
        foundry, account, endpoint = self._validate_account(
            foundry_resource_id
        )
        foundry_resource_id = foundry["resource_id"]
        display_name = account_display_name(account, foundry)
        provider_name = provider_name or display_name

        _validate_resource_name(provider_name, "Provider name")
        workspace_id = (
            f"{gateway_resource_id}/workspaces/{workspace_name}"
        )
        deployments = _list_all(
            self.request,
            f"{foundry_resource_id}/deployments",
            FOUNDRY_API_VERSION,
            self.arm_origin,
        )
        if not deployments:
            raise OnboardingError(
                "The Foundry account has no deployments to import; no provider was created."
            )
        deployment_names = [_deployment_name(deployment) for deployment in deployments]
        # Model names are scoped to a provider. Preflight conflicts only in
        # the provider targeted by this import, before identity, RBAC, or
        # provider mutations.
        gw_version = self._gateway_api_version(gateway_resource_id)
        existing_models = _list_all(
            self.request,
            f"{workspace_id}/models",
            gw_version,
            self.arm_origin,
        )
        existing_by_name: dict[str, tuple[str, Optional[str]]] = {}
        for existing in existing_models:
            existing_provider, existing_model_name = (
                _model_provider_and_name(existing)
            )
            resource_id = (
                (existing.get("properties") or {}).get("deployment") or {}
            ).get("resourceId")
            if existing_provider.lower() == provider_name.lower():
                existing_by_name[existing_model_name.lower()] = (
                    existing_provider,
                    resource_id,
                )

        is_new = _is_new_gateway(gateway_resource_id)
        for deployment, deployment_name in zip(deployments, deployment_names):
            expected_resource_id = (
                f"{foundry_resource_id}/deployments/{deployment_name}"
            )
            desired_body = foundry_model_body(
                expected_resource_id,
                deployment_name,
                deployment,
                policies=policies,
                new_rp=is_new,
                api_version=gw_version,
            )
            if not desired_body["properties"]["supportedEndpoints"]:
                continue
            existing = existing_by_name.get(deployment_name.lower())
            if existing is not None and (
                not existing[1]
                or existing[1].lower() != expected_resource_id.lower()
            ):
                raise OnboardingError(
                    f"Model '{deployment_name}' is already registered under "
                    f"provider '{existing[0]}' with a different deployment. "
                    "Use model create with --name to choose another "
                    "gateway-visible model name."
                )

        self._check_provider(workspace_id, provider_name, foundry_resource_id, endpoint, display_name)
        _gateway, principal_id = self._ensure_gateway_ready(gateway_resource_id)
        role_assignment_id = self._ensure_role_assignment(
            foundry_resource_id, gateway_resource_id, foundry["subscription"], principal_id,
        )
        provider_id, provider_created = self._ensure_provider(
            workspace_id, provider_name, foundry_resource_id, endpoint, display_name,
        )
        results: list[dict[str, Any]] = []
        for deployment, deployment_name in zip(deployments, deployment_names):
            deployment_resource_id = (
                f"{foundry_resource_id}/deployments/{deployment_name}"
            )
            model_body = foundry_model_body(
                deployment_resource_id,
                deployment_name,
                deployment,
                policies=policies,
                new_rp=is_new,
                api_version=gw_version,
            )
            if not model_body["properties"]["supportedEndpoints"]:
                results.append(
                    {
                        "name": deployment_name,
                        "status": "skipped",
                        "deploymentResourceId": deployment_resource_id,
                        "reason": (
                            "Deployment capabilities do not expose a supported "
                            "AI Gateway endpoint."
                        ),
                    }
                )
                continue
            existing = existing_by_name.get(deployment_name.lower())
            if existing is not None:
                existing_provider, existing_resource_id = existing
                same_provider = (
                    existing_provider.lower() == provider_name.lower()
                )
                same_deployment = (
                    bool(existing_resource_id)
                    and existing_resource_id.lower()
                    == deployment_resource_id.lower()
                )
                if same_provider and same_deployment:
                    results.append(
                        {
                            "name": deployment_name,
                            "status": "unchanged",
                            "deploymentResourceId": deployment_resource_id,
                        }
                    )
                else:
                    results.append(
                        {
                            "name": deployment_name,
                            "status": "failed",
                            "deploymentResourceId": deployment_resource_id,
                            "reason": (
                                f"Model '{deployment_name}' is already "
                                f"registered under provider "
                                f"'{existing_provider}' with a different "
                                "deployment. Use model create with "
                                "--name to choose another gateway-visible "
                                "model name."
                            ),
                        }
                    )
                continue

            try:
                self.request(
                    "PUT",
                    f"{provider_id}/models/{deployment_name}",
                    gw_version,
                    model_body,
                    False,
                )
            except Exception as ex:
                # One bad write (a transient ARM error, quota limit, or a
                # race the preflight check could not see) must not abort
                # the rest of the batch; report it per model instead.
                results.append(
                    {
                        "name": deployment_name,
                        "status": "failed",
                        "deploymentResourceId": deployment_resource_id,
                        "reason": str(ex),
                    }
                )
                continue
            results.append(
                {
                    "name": deployment_name,
                    "status": "created",
                    "deploymentResourceId": deployment_resource_id,
                }
            )

        counts = {
            status: sum(1 for item in results if item["status"] == status)
            for status in ("created", "unchanged", "failed", "skipped")
        }
        summary = {
            "created": counts["created"],
            "unchanged": counts["unchanged"],
            "failed": counts["failed"],
            "total": len(results) - counts["skipped"],
            **({"skipped": counts["skipped"]} if counts["skipped"] else {}),
        }
        if summary["failed"] and not summary["created"] and not summary["unchanged"]:
            failed_names = ", ".join(item["name"] for item in results if item["status"] == "failed")
            cleanup_failed = False
            cleanup_skipped = False
            if provider_created:
                for item in results:
                    if item["status"] != "failed":
                        continue
                    try:
                        model = self.request(
                            "GET",
                            f"{provider_id}/models/{item['name']}",
                            gw_version,
                            None,
                            True,
                        )
                    except Exception:
                        cleanup_skipped = True
                        break
                    if model is not None:
                        cleanup_skipped = True
                        break
                if not cleanup_skipped:
                    try:
                        self.request(
                            "DELETE",
                            provider_id,
                            gw_version,
                            None,
                            False,
                        )
                    except Exception:
                        cleanup_failed = True
            raise OnboardingError(
                f"Foundry import failed for all attempted models ({summary['failed']}): {failed_names}. "
                "Check Foundry deployment permissions before retrying."
                + (
                    " The newly created provider was retained because a model write may have succeeded."
                    if cleanup_skipped
                    else ""
                )
                + (
                    " The newly created provider could not be removed."
                    if cleanup_failed
                    else ""
                )
            )
        return {
            "providerName": provider_name,
            "foundryResourceId": foundry_resource_id,
            "identityPrincipalId": principal_id,
            "roleAssignmentId": role_assignment_id,
            "models": results,
            "summary": summary,
        }

    def _validate_account(
        self,
        foundry_resource_id: str,
    ) -> tuple[dict[str, str], dict[str, Any], str]:
        foundry = parse_foundry_resource_id(foundry_resource_id)
        resolved_resource_id = foundry["resource_id"]
        account = self._required_get(
            resolved_resource_id,
            FOUNDRY_API_VERSION,
            "Foundry resource",
        )
        if str(account.get("kind", "")).lower() not in FOUNDRY_ACCOUNT_KINDS:
            raise OnboardingError(
                "The resource must be a Foundry AI Services or Azure OpenAI "
                f"account; found kind '{account.get('kind', '')}'."
            )
        endpoint = (account.get("properties") or {}).get("endpoint")
        if not endpoint:
            raise OnboardingError(
                "The Foundry resource does not expose properties.endpoint."
            )
        return foundry, account, endpoint

    def _ensure_gateway_ready(
        self,
        gateway_resource_id: str,
    ) -> tuple[dict[str, Any], str]:
        gw_version = self._gateway_api_version(gateway_resource_id)
        gateway = self._required_get(
            gateway_resource_id,
            gw_version,
            "AI Gateway",
        )
        if (gateway.get("sku") or {}).get("name") != "AIGateway" and not (
            _is_new_gateway(gateway_resource_id)
            or str(gateway.get("type", "")).casefold() == "microsoft.apimanagement/aigateways"
        ):
            raise OnboardingError(
                f"'{gateway_resource_id}' is not an AI Gateway resource."
            )
        gateway = self._ensure_identity(gateway_resource_id, gateway)
        principal_id = (gateway.get("identity") or {}).get("principalId")
        if not principal_id:
            raise OnboardingError(
                "The gateway system identity did not produce a principal ID."
            )
        return gateway, principal_id

    def _check_provider(
        self,
        workspace_id: str,
        provider_name: str,
        foundry_resource_id: str,
        endpoint: str,
        display_name: str,
        description: Optional[str] = None,
    ):
        gw_version = self._gateway_api_version(workspace_id)
        provider_id = f"{workspace_id}/modelProviders/{provider_name}"
        provider_body = foundry_provider_body(
            foundry_resource_id,
            endpoint,
            display_name,
            description=description,
            api_version=gw_version,
        )
        current_provider = self.request(
            "GET",
            provider_id,
            gw_version,
            None,
            True,
        )
        comparable_current = self._comparable_provider(
            current_provider, gw_version
        )
        difference = _first_setting_difference(
            comparable_current, provider_body
        )
        if current_provider and difference:
            raise OnboardingError(
                f"Provider '{provider_name}' already has a different Foundry "
                f"setting '{difference}'. Choose another --provider-name."
            )
        return provider_id, provider_body, current_provider

    def _ensure_provider(
        self,
        workspace_id,
        provider_name,
        foundry_resource_id,
        endpoint,
        display_name,
        description: Optional[str] = None,
    ) -> tuple[str, bool]:
        gw_version = self._gateway_api_version(workspace_id)
        provider_id, provider_body, current_provider = self._check_provider(
            workspace_id,
            provider_name,
            foundry_resource_id,
            endpoint,
            display_name,
            description=description,
        )
        created = not current_provider
        if created:
            self.request(
                "PUT",
                provider_id,
                gw_version,
                provider_body,
                False,
            )
        return provider_id, created

    def _required_get(
        self,
        resource_id: str,
        api_version: str,
        label: str,
    ) -> dict[str, Any]:
        resource = self.request(
            "GET",
            resource_id,
            api_version,
            None,
            True,
        )
        if not resource:
            raise OnboardingError(
                f"{label} was not found or is not accessible: "
                f"{resource_id}"
            )
        return resource

    def _ensure_identity(
        self,
        gateway_resource_id: str,
        gateway: dict[str, Any],
    ) -> dict[str, Any]:
        gw_version = self._gateway_api_version(gateway_resource_id)
        identity = gateway.get("identity") or {}
        if "SystemAssigned" not in identity.get("type", ""):
            body = {"identity": _system_identity(identity)}
            if _is_new_gateway(gateway_resource_id):
                body["type"] = "Microsoft.ApiManagement/aigateways"
            patched = self.request(
                "PATCH",
                gateway_resource_id,
                gw_version,
                body,
                False,
            )
            if patched:
                gateway = patched

        # ARM can persist the identity before Entra produces principalId.
        for attempt in range(self.identity_attempts):
            identity = gateway.get("identity") or {}
            if identity.get("principalId"):
                return gateway
            if attempt:
                self.sleep(2)
            refreshed = self.request(
                "GET",
                gateway_resource_id,
                gw_version,
                None,
                False,
            )
            if refreshed:
                gateway = refreshed
        return gateway

    def _ensure_role_assignment(
        self,
        foundry_resource_id: str,
        gateway_resource_id: str,
        foundry_subscription: str,
        principal_id: str,
    ) -> str:
        role_definition_id = (
            f"/subscriptions/{foundry_subscription}"
            "/providers/Microsoft.Authorization/roleDefinitions/"
            f"{FOUNDRY_USER_ROLE_ID}"
        )
        assignments = self.request(
            "GET",
            (
                f"{foundry_resource_id}/providers/"
                "Microsoft.Authorization/roleAssignments"
                "?$filter=atScope()%20and%20assignedTo(%27"
                f"{principal_id}%27)"
            ),
            ROLE_ASSIGNMENT_API_VERSION,
            None,
            False,
        ) or {}
        for assignment in assignments.get("value", []):
            properties = assignment.get("properties") or {}
            if (
                str(properties.get("principalId", "")).lower()
                == principal_id.lower()
                and str(properties.get("roleDefinitionId", "")).lower()
                == role_definition_id.lower()
            ):
                return assignment.get("id")

        # Use a stable name so repeated runs converge on one assignment ID.
        assignment_name = deterministic_role_assignment_name(
            foundry_resource_id,
            gateway_resource_id,
            principal_id,
        )
        assignment_id = (
            f"{foundry_resource_id}/providers/"
            "Microsoft.Authorization/roleAssignments/"
            f"{assignment_name}"
        )
        result = self.request(
            "PUT",
            assignment_id,
            ROLE_ASSIGNMENT_API_VERSION,
            {
                "properties": {
                    "principalId": principal_id,
                    "principalType": "ServicePrincipal",
                    "roleDefinitionId": role_definition_id,
                }
            },
            False,
        ) or {}
        return result.get("id") or assignment_id
