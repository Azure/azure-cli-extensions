# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Hand-authored CLI overlay for the generated AI Gateway AAZ commands.

Each registered class is a thin subclass of a generated command that adds
CLI-only behavior such as fixed gateway SKU handling, list filtering, PATCH
semantics, secret redaction, and command-specific table output. This file is
the sanctioned override layer and is not regenerated. Keep multi-resource
workflow orchestration in _onboarding.py, not here.

The `aigateway model policy` commands are the other reason this file exists
despite Swagger generation: policies are an inline `properties.policies[]`
array on the model resource, not a standalone ARM child resource. There is
no `AIGatewayPolicy_Get`/`_CreateOrUpdate`/`_Delete` operation for aaz-dev to
generate commands from, so the group, its five commands, and the ETag-safe
GET, merge or remove, PATCH orchestration are all hand-authored here. See
docs/source-code.md for the full rationale.

This file is also where the public command surface is converged with the
product CLI without touching Swagger. `az aigateway api-key regenerate
--key-type` maps one argument onto the two generated rotation operations, and
`az aigateway mcp authorize` publishes the generated OAuth login-link
operation under its product name. The command names aaz-dev derives from the
contract stay reachable as hidden, deprecated aliases that redirect to the
preferred command, so scripts written against them keep working.
"""

import json
import sys
import time
from copy import deepcopy
from functools import partial
from importlib import metadata
from pathlib import Path

from knack.log import get_logger

from azure.cli.core.aaz import (
    AAZBoolArg,
    AAZCommand,
    AAZCommandGroup,
    AAZDictArg,
    AAZFreeFormDictArg,
    AAZFloatArg,
    AAZHttpOperation,
    AAZIntArg,
    AAZListArg,
    AAZListArgFormat,
    AAZObjectArg,
    AAZPaginationTokenArgFormat,
    AAZResourceGroupNameArg,
    AAZStrArg,
    AAZStrArgFormat,
    AAZUndefined,
    AAZUuidArg,
    AAZWaitCommand,
    has_value,
    register_command,
    register_command_group,
)
from azure.cli.core.aaz.exceptions import AAZInvalidArgValueError
from azure.cli.core.azclierror import (
    AzureResponseError,
    CLIError,
    InvalidArgumentValueError,
    ResourceNotFoundError,
)
from azure.core.exceptions import ResourceExistsError
from azure.cli.core.util import send_raw_request, user_confirmation

from ._model_alias import (
    ALIAS_NAME_PATTERN,
    ROUTING_NAME_PATTERN,
    reject_legacy_family as reject_legacy_alias_family,
)
from ._helpers import (
    AI_GATEWAY_SKU,
    display_url,
    filter_ai_gateways,
    redact_secrets,
)
from ._onboarding import (
    LEGACY_SERVICE_API_VERSION,
    FoundryOnboarding,
    OnboardingError,
    model_create_difference,
    parse_piped_foundry_accounts,
)
from ._policies import (  # noqa: F401
    POLICY_TYPE_LABELS,
    apply_policy_updates,
    # content_safety_policy as _content_safety_policy,
    ip_filter_policy,
    merge_policy_array,
    merge_policies as _merge_first_class_policies,
    missing_policy_types,
    policy_updates,
    remove_policies as _remove_first_class_policies,
    removed_policy_types,
    request_rate_limit_policy,
    replace_policy_array,
    token_limit_policy,
    validate_token_limit_count,
)
from ._wire import mcp_recipient_changed, protect_mcp_auth, serialize_model_provider_body
from .aaz.latest.aigateway.api_key import (
    Create as _GeneratedApiKeyCreate,
    List as _GeneratedApiKeyList,
)
from .aaz.latest.aigateway.api_key import Show as _GeneratedApiKeyShow
from .aaz.latest.aigateway.api_key import (
    ListSecret as _GeneratedApiKeyListSecrets,
)
from .aaz.latest.aigateway.api_key import (
    RegeneratePrimaryKey as _GeneratedApiKeyRegeneratePrimaryKey,
)
from .aaz.latest.aigateway.api_key import (
    RegenerateSecondaryKey as _GeneratedApiKeyRegenerateSecondaryKey,
)
from .aaz.latest.aigateway import Create as _GeneratedCreate
from .aaz.latest.aigateway import List as _GeneratedList
from .aaz.latest.aigateway import Show as _GeneratedShow
from .aaz.latest.aigateway import Update as _GeneratedUpdate
from .aaz.latest.aigateway import Wait as _GeneratedWait
from .aaz.latest.aigateway.identity import Assign as _GeneratedIdentityAssign
from .aaz.latest.aigateway.identity import Remove as _GeneratedIdentityRemove
from .aaz.latest.aigateway.identity import Show as _GeneratedIdentityShow
from .aaz.latest.aigateway.identity import Wait as _GeneratedIdentityWait
from .aaz.latest.aigateway.mcp import Create as _GeneratedMcpCreate
from .aaz.latest.aigateway.mcp import List as _GeneratedMcpList
from .aaz.latest.aigateway.mcp import Show as _GeneratedMcpShow
from .aaz.latest.aigateway.mcp import Update as _GeneratedMcpUpdate
from .aaz.latest.aigateway.mcp._list_secret import (
    ListSecret as _GeneratedMcpListSecrets,
)
from .aaz.latest.aigateway.mcp.oauth import (
    GetLoginLink as _GeneratedMcpOAuthGetLoginLink,
)
from .aaz.latest.aigateway.model import Create as _GeneratedModelCreate
from .aaz.latest.aigateway.model import List as _GeneratedModelList
from .aaz.latest.aigateway.model import Show as _GeneratedModelShow
from .aaz.latest.aigateway.model import Update as _GeneratedModelUpdate
from .aaz.latest.aigateway.model._list_by_provider import (
    List as _GeneratedModelListByProvider,
)
from .aaz.latest.aigateway.model.provider import (
    Create as _GeneratedProviderCreate,
)
from .aaz.latest.aigateway.model.provider import (
    Delete as _GeneratedProviderDelete,
)
from .aaz.latest.aigateway.model.provider import (
    List as _GeneratedProviderList,
)
from .aaz.latest.aigateway.model.provider import (
    Show as _GeneratedProviderShow,
)
from .aaz.latest.aigateway.model.provider import (
    Update as _GeneratedProviderUpdate,
)
from .aaz.latest.aigateway.network.private_endpoint_connection import (
    Create as _GeneratedPrivateEndpointConnectionCreate,
)
from .aaz.latest.aigateway.network.private_endpoint_connection import (
    Delete as _GeneratedPrivateEndpointConnectionDelete,
)
from .aaz.latest.aigateway.network.private_endpoint_connection import (
    List as _GeneratedPrivateEndpointConnectionList,
)
from .aaz.latest.aigateway.network.private_endpoint_connection import (
    Show as _GeneratedPrivateEndpointConnectionShow,
)

logger = get_logger(__name__)
DEFAULT_WORKSPACE_NAME = "default"
# _ENABLE_CONTENT_SAFETY_CLI = False  # Content safety policy CLI commented out pending upstream API alignment


def version_info(cmd=None):
    """Return the installed extension and supported service API versions."""
    from ._rp import API_VERSION, LEGACY_API_VERSION, resolve_api_version

    try:
        package_root = Path(__file__).resolve().parent.parent
        distributions = [
            item for item in metadata.distributions(path=[str(package_root)])
            if item.metadata.get("Name", "").lower() == "aigateway"
        ]
        if len(distributions) > 1:
            raise CLIError(
                "Multiple aigateway distributions are installed beside the loaded "
                "extension. Reinstall the extension into a clean directory."
            )
        extension_version = (
            distributions[0].version if distributions
            else metadata.version("aigateway")
        )
    except metadata.PackageNotFoundError as ex:
        raise CLIError(
            "Unable to determine the installed aigateway extension version: "
            "Python package metadata for 'aigateway' is unavailable. "
            "Reinstall the extension from a valid wheel."
        ) from ex
    active = resolve_api_version(getattr(cmd, "cli_ctx", None))
    return {
        "extensionName": "aigateway",
        "extensionVersion": extension_version,
        "apiVersion": active,
        "defaultApiVersion": API_VERSION,
        "apiVersions": {
            "aigateways": active,
            "service": LEGACY_API_VERSION,
        },
    }


def _nested_value(value, path):
    for part in path.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def _resource_id_segment(resource_id, resource_type):
    if not isinstance(resource_id, str):
        return None
    parts = [part for part in resource_id.split("/") if part]
    resource_type = resource_type.casefold()
    candidates = (
        {"service", "aigateways"}
        if resource_type in {"service", "aigateways"}
        else {resource_type}
    )
    for index, part in enumerate(parts[:-1]):
        if part.casefold() in candidates:
            return parts[index + 1]
    return None


def _table_value(item, selector):
    if selector == "counterKey" and isinstance(item.get("counterKey"), list):
        return ", ".join(str(key) for key in item["counterKey"])
    if selector == "@gateway-url":
        url = _nested_value(item, "properties.gatewayUrl")
        hostname = _nested_value(item, "properties.frontend.defaultHostname")
        return url or (f"https://{hostname}" if hostname else None)
    if selector.startswith("@segment:"):
        return _resource_id_segment(
            item.get("id") if isinstance(item, dict) else None,
            selector.removeprefix("@segment:"),
        )
    if selector.startswith("@count:"):
        value = _nested_value(item, selector.removeprefix("@count:"))
        return len(value) if isinstance(value, (dict, list)) else 0
    if selector.startswith("@first:"):
        collection_path, _, field = selector.removeprefix("@first:").rpartition(".")
        values = _nested_value(item, collection_path)
        first = values[0] if isinstance(values, list) and values else None
        return first.get(field) if isinstance(first, dict) else None
    if selector == "@provider-kind":
        return (
            _nested_value(item, "properties.modelProviderType")
            or _nested_value(item, "properties.kind")
        )
    if selector == "@alias-model-name":
        return (
            _nested_value(item, "properties.aliasName")
            or _nested_value(item, "properties.modelName")
        )
    if selector == "@mcp-failure-mode":
        direct = _nested_value(item, "properties.failureMode")
        if direct:
            return direct
        endpoints = _nested_value(item, "properties.endpoints")
        if isinstance(endpoints, list) and endpoints and isinstance(endpoints[0], dict):
            return endpoints[0].get("mode") or endpoints[0].get("failureMode")
        return None
    if selector == "@network-subnet":
        return (
            _nested_value(item, "backend.subnet.id")
            or _nested_value(item, "virtualNetworkConfiguration.subnetResourceId")
        )
    if selector == "@network-type":
        legacy = _nested_value(item, "virtualNetworkType")
        if legacy:
            return legacy
        return "External" if _nested_value(item, "backend.subnet.id") else "None"
    if selector == "@source-auth":
        cred_type = _nested_value(item, "credentials.type")
        if cred_type:
            return cred_type
        auth = item.get("authentication") if isinstance(item, dict) else None
        if isinstance(auth, dict):
            for auth_key in ("oauth2", "managedIdentity", "headers"):
                if auth_key in auth:
                    return "header" if auth_key == "headers" else auth_key
        return (
            "none"
            if isinstance(item, dict) and ("mcp" in item or "openApi" in item)
            else None
        )
    if selector == "@source-endpoint":
        return display_url(
            _nested_value(item, "mcp.endpoint.url")
            or _nested_value(item, "mcp.url")
            or _nested_value(item, "openApi.specSource.url")
        )
    return _nested_value(item, selector)


def _project_table(result, columns):
    is_list = isinstance(result, list)
    values = result if is_list else [result]
    projected = [
        {
            heading: _table_value(item, selector)
            for heading, selector in columns
        }
        for item in values
        if isinstance(item, dict)
    ]
    return projected if is_list else (projected[0] if projected else {})


def _project_model_alias_table(result):
    values = result if isinstance(result, list) else [result]
    rows = []
    for item in values:
        if not isinstance(item, dict):
            continue
        base = {
            "Name": _table_value(item, "name"),
            "Gateway": _table_value(item, "@segment:aigateways"),
            "ModelName": _table_value(item, "@alias-model-name"),
        }
        backends = _nested_value(item, "properties.backendModels")
        targets = (
            [target for target in backends if isinstance(target, dict)]
            if isinstance(backends, list)
            else []
        )
        if not targets:
            rows.append({
                **base,
                "Target": None,
                "Priority": "-",
                "Weight": "-",
            })
            continue
        for target in targets:
            rows.append({
                **base,
                "Target": target.get("resourceId"),
                "Priority": (
                    target["priority"]
                    if target.get("priority") is not None
                    else "-"
                ),
                "Weight": (
                    target["weight"]
                    if target.get("weight") is not None
                    else "-"
                ),
            })
    return rows


# Stable, contract-backed fields only. JSON/YAML output continues to return the
# complete command result; these projections are used only by `--output table`.
TABLE_COLUMN_PROJECTIONS = {
    "aigateway list": (
        ("Name", "name"),
        ("ResourceGroup", "@segment:resourceGroups"),
        ("Location", "location"),
        ("State", "properties.provisioningState"),
        ("SKU", "sku.name"),
        ("GatewayUrl", "@gateway-url"),
        ("PublicAccess", "properties.publicNetworkAccess"),
    ),
    "aigateway show": (
        ("Name", "name"),
        ("ResourceGroup", "@segment:resourceGroups"),
        ("Location", "location"),
        ("State", "properties.provisioningState"),
        ("SKU", "sku.name"),
        ("GatewayUrl", "@gateway-url"),
        ("PublicAccess", "properties.publicNetworkAccess"),
    ),
    "aigateway api-key list": (
        ("Name", "name"),
        ("Gateway", "@segment:service"),
        ("DisplayName", "properties.displayName"),
        ("State", "properties.state"),
        ("Expires", "properties.expirationDate"),
    ),
    "aigateway api-key show": (
        ("Name", "name"),
        ("Gateway", "@segment:service"),
        ("DisplayName", "properties.displayName"),
        ("State", "properties.state"),
        ("Expires", "properties.expirationDate"),
    ),
    "aigateway identity show": (
        ("Type", "type"),
        ("PrincipalId", "principalId"),
        ("TenantId", "tenantId"),
        ("UserAssigned", "@count:userAssignedIdentities"),
    ),
    "aigateway model-provider list": (
        ("Name", "name"),
        ("Gateway", "@segment:service"),
        ("ModelProviderType", "@provider-kind"),
        ("DisplayName", "properties.displayName"),
        ("State", "properties.provisioningState"),
    ),
    "aigateway model-provider show": (
        ("Name", "name"),
        ("Gateway", "@segment:service"),
        ("ModelProviderType", "@provider-kind"),
        ("DisplayName", "properties.displayName"),
        ("State", "properties.provisioningState"),
    ),
    "aigateway model list": (
        ("Name", "name"),
        ("Gateway", "@segment:service"),
        ("Provider", "@segment:modelProviders"),
        ("Kind", "properties.providerKind"),
        ("Model", "properties.deployment.modelName"),
        ("Version", "properties.deployment.modelVersion"),
        ("State", "properties.provisioningState"),
    ),
    "aigateway model show": (
        ("Name", "name"),
        ("Gateway", "@segment:service"),
        ("Provider", "@segment:modelProviders"),
        ("Kind", "properties.providerKind"),
        ("Model", "properties.deployment.modelName"),
        ("Version", "properties.deployment.modelVersion"),
        ("State", "properties.provisioningState"),
    ),
    "aigateway model-alias list": (
        ("Name", "name"),
        ("Gateway", "@segment:aigateways"),
        ("ModelName", "@alias-model-name"),
        ("Target", "target.resourceId"),
        ("Priority", "target.priority"),
        ("Weight", "target.weight"),
    ),
    "aigateway model-alias show": (
        ("Name", "name"),
        ("Gateway", "@segment:aigateways"),
        ("ModelName", "@alias-model-name"),
        ("Target", "target.resourceId"),
        ("Priority", "target.priority"),
        ("Weight", "target.weight"),
    ),
    "aigateway model policy list": (
        ("Type", "type"),
        ("Count", "count"),
        ("Period", "period"),
        ("CounterKey", "counterKey"),
        # ("Hate", "hateSeverity"),
        # ("SelfHarm", "selfHarmSeverity"),
        # ("Sexual", "sexualSeverity"),
        # ("Violence", "violenceSeverity"),
    ),
    "aigateway policy list": (
        ("Type", "type"),
        ("Count", "count"),
        ("Period", "period"),
        ("CounterKey", "counterKey"),
    ),
    "aigateway mcp list": (
        ("Name", "name"),
        ("Gateway", "@segment:service"),
        ("DisplayName", "properties.displayName"),
        ("FailureMode", "@mcp-failure-mode"),
        ("Sources", "@count:properties.endpoints"),
        ("State", "properties.state"),
        ("Endpoint", "properties.mcpEndpointUrl"),
    ),
    "aigateway mcp show": (
        ("Name", "name"),
        ("Gateway", "@segment:service"),
        ("DisplayName", "properties.displayName"),
        ("FailureMode", "@mcp-failure-mode"),
        ("Sources", "@count:properties.endpoints"),
        ("State", "properties.state"),
        ("Endpoint", "properties.mcpEndpointUrl"),
    ),
    "aigateway mcp source list": (
        ("Namespace", "namespace"),
        ("Kind", "kind"),
        ("Required", "required"),
        ("Authentication", "@source-auth"),
        ("Endpoint", "@source-endpoint"),
    ),
    "aigateway network show": (
        ("PublicAccess", "publicNetworkAccess"),
        ("VNetType", "@network-type"),
        ("Subnet", "@network-subnet"),
        ("State", "provisioningState"),
    ),
    "aigateway network private-endpoint-connection list": (
        ("Name", "name"),
        ("Gateway", "@segment:service"),
        ("Status", "properties.privateLinkServiceConnectionState.status"),
        (
            "Description",
            "properties.privateLinkServiceConnectionState.description",
        ),
        ("State", "properties.provisioningState"),
        ("PrivateEndpoint", "properties.privateEndpoint.id"),
    ),
    "aigateway network private-endpoint-connection show": (
        ("Name", "name"),
        ("Gateway", "@segment:service"),
        ("Status", "properties.privateLinkServiceConnectionState.status"),
        (
            "Description",
            "properties.privateLinkServiceConnectionState.description",
        ),
        ("State", "properties.provisioningState"),
        ("PrivateEndpoint", "properties.privateEndpoint.id"),
    ),
    "aigateway network private-link-resource list": (
        ("Name", "name"),
        ("GroupId", "properties.groupId"),
        ("RequiredMembers", "properties.requiredMembers"),
        ("RequiredZoneNames", "properties.requiredZoneNames"),
    ),
}
TABLE_COLUMN_PROJECTIONS["aigateway model get"] = TABLE_COLUMN_PROJECTIONS["aigateway model show"]
TABLE_COLUMN_NAMES = {
    name: tuple(heading for heading, _ in columns)
    for name, columns in TABLE_COLUMN_PROJECTIONS.items()
}
TABLE_TRANSFORMERS = {
    name: partial(_project_table, columns=columns)
    for name, columns in TABLE_COLUMN_PROJECTIONS.items()
}
for _alias_command in ("create", "list", "set", "show", "update"):
    _alias_name = f"aigateway model-alias {_alias_command}"
    if _alias_name not in TABLE_COLUMN_PROJECTIONS:
        TABLE_COLUMN_PROJECTIONS[_alias_name] = TABLE_COLUMN_PROJECTIONS[
            "aigateway model-alias list"
        ]
        TABLE_COLUMN_NAMES[_alias_name] = TABLE_COLUMN_NAMES[
            "aigateway model-alias list"
        ]
    TABLE_TRANSFORMERS[_alias_name] = _project_model_alias_table


class _PaginationTokenArgFormat(AAZPaginationTokenArgFormat):  # pylint: disable=too-few-public-methods
    """Fail non-ASCII `--next-token` values as an argument error.

    `base64.b64decode` raises a bare `ValueError` (chained from
    `UnicodeEncodeError`) for a `str` carrying non-ASCII characters, and the
    base format only catches `binascii.Error`, so the error escapes the CLI
    as an unhandled traceback. An equally invalid ASCII token reports
    `InvalidArgumentValue`; screening the encoding first makes both fail the
    same way.
    """

    def __call__(self, ctx, value):
        data = value._data  # pylint: disable=protected-access
        is_patch = value._is_patch  # pylint: disable=protected-access
        if isinstance(data, str) and not is_patch:
            try:
                data.encode("ascii")
            except UnicodeEncodeError as error:
                raise AAZInvalidArgValueError(
                    "Invalid Base64 string."
                ) from error
        return super().__call__(ctx, value)


class _PaginationTokenMixin:  # pylint: disable=too-few-public-methods
    """Validate `--next-token` encoding on a paginated command.

    Pagination arguments come from `AAZCommand`, so every generated
    `AZ_SUPPORT_PAGINATION` command shares the same defect. Each of them
    mixes this in, which keeps the fix in one place;
    `tests/test_pagination_token.py` asserts no paginated command is left
    without it.
    """

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        schema = super()._build_arguments_schema(*args, **kwargs)
        token = schema.pagination_token
        if not isinstance(
            token._fmt,  # pylint: disable=protected-access
            _PaginationTokenArgFormat,
        ):
            token._fmt = (  # pylint: disable=protected-access
                _PaginationTokenArgFormat()
            )
        return schema


class _GatewayIdListMixin:  # pylint: disable=too-few-public-methods
    """Expose an exact new-family gateway root without adding list --ids."""

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        schema = super()._build_arguments_schema(*args, **kwargs)
        return _add_gateway_id_selector(schema)


def _add_gateway_id_selector(schema):
    if not hasattr(schema, "gateway_id"):
        schema.gateway_id = AAZStrArg(
            options=["--gateway-id"],
            help=(
                "Full Microsoft.ApiManagement/aigateways gateway ARM ID. "
                "Cannot be combined with --resource-group or --gateway-name."
            ),
        )
    if hasattr(schema, "gateway_name"):
        schema.gateway_name._required = False  # pylint: disable=protected-access
    if hasattr(schema, "resource_group"):
        schema.resource_group._required = False  # pylint: disable=protected-access
    if not hasattr(schema, "target_from_ids"):
        schema.target_from_ids = AAZBoolArg(registered=False)
    return schema


def _add_create_ids(schema):
    if not hasattr(schema, "gateway_resource_id"):
        schema.gateway_resource_id = AAZStrArg(registered=False)
    if not hasattr(schema, "ids"):
        schema.ids = AAZListArg(
            options=["--ids"],
            help="One exact target child ARM ID. Cannot be combined with name or scope arguments.",
        )
        schema.ids.Element = AAZStrArg()
    if hasattr(schema, "gateway_name"):
        schema.gateway_name._required = False  # pylint: disable=protected-access
    if hasattr(schema, "resource_group"):
        schema.resource_group._required = False  # pylint: disable=protected-access
    return schema


def _gateway_patch_body(instance, fields):
    body = {}
    for name in fields:
        value = getattr(instance, name, AAZUndefined)
        if value == AAZUndefined:
            continue
        value = AAZHttpOperation.serialize_content(value)
        if value is None:
            continue
        body[name] = value
    return body


class _AIGatewayPatchOperation(AAZHttpOperation):  # pylint: disable=abstract-method
    PATCH_FIELDS = ()

    @property
    def method(self):
        return "PATCH"

    @property
    def content(self):
        return self.serialize_content(
            _gateway_patch_body(
                self.ctx.vars.instance,
                self.PATCH_FIELDS,
            )
        )


class _IdentityPatchOperation(_AIGatewayPatchOperation):  # pylint: disable=abstract-method
    PATCH_FIELDS = ("identity",)


def _identity_type(has_system_assigned, has_user_assigned):
    if has_system_assigned and has_user_assigned:
        return "SystemAssigned, UserAssigned"
    if has_system_assigned:
        return "SystemAssigned"
    if has_user_assigned:
        return "UserAssigned"
    return "None"


def _identity_configuration(has_system_assigned, user_assigned_identities):
    configuration = {
        "type": _identity_type(
            has_system_assigned,
            bool(user_assigned_identities),
        )
    }
    if user_assigned_identities:
        configuration["userAssignedIdentities"] = user_assigned_identities
    return configuration


def _has_system_assigned(identity):
    return "SystemAssigned" in {
        part.strip()
        for part in identity.get("type", "").split(",")
    }


def _identity_is_unassigned(identity):
    if not identity:
        return True
    if identity.get("userAssignedIdentities"):
        return False
    identity_types = {
        part.strip().lower()
        for part in (identity.get("type") or "").split(",")
        if part.strip()
    }
    return not identity_types or identity_types == {"none"}


def _no_identity_error(gateway_name, resource_group):
    error = ResourceNotFoundError(
        f"No identity is assigned to gateway '{gateway_name}' in resource "
        f"group '{resource_group}'."
    )
    error.set_recommendation(
        "A new gateway has no identity until one is assigned. Assign one "
        f"with: az aigateway identity assign -g {resource_group} "
        f"-n {gateway_name} --system-assigned true"
    )
    return error


def _assign_identities(identity, system_assigned, user_assigned):
    identity = identity or {}
    user_identities = dict(
        identity.get("userAssignedIdentities") or {}
    )
    existing_ids = {
        existing_id.lower()
        for existing_id in user_identities
    }
    for resource_id in user_assigned:
        if resource_id.lower() not in existing_ids:
            user_identities[resource_id] = {}
            existing_ids.add(resource_id.lower())

    has_system = _has_system_assigned(identity) or system_assigned
    return _identity_configuration(has_system, user_identities)


def _remove_identities(identity, system_assigned, user_assigned):
    identity = identity or {}
    user_identities = dict(
        identity.get("userAssignedIdentities") or {}
    )
    removed_ids = {
        resource_id.lower()
        for resource_id in user_assigned
    }
    user_identities = {
        resource_id: details
        for resource_id, details in user_identities.items()
        if resource_id.lower() not in removed_ids
    }

    has_system = _has_system_assigned(identity) and not system_assigned
    return _identity_configuration(has_system, user_identities)


def _arg_value(value):
    if value == AAZUndefined:
        return None
    ops = getattr(value, "_ops", None)
    if isinstance(ops, list):
        return ops[-1][1] if ops else None
    try:
        serialized = AAZHttpOperation.serialize_content(value)
    except Exception:  # pylint: disable=broad-exception-caught
        if hasattr(value, "_data"):
            data = getattr(value, "_data")
            return None if data == AAZUndefined else data
        raise
    if serialized is value and hasattr(value, "_data"):
        data = getattr(value, "_data")
        return None if data == AAZUndefined else data
    return serialized


def _reject_empty_foundry_resource_id(raw_value):
    values = [raw_value] if isinstance(raw_value, str) else []
    values.extend(
        op_data
        for _, op_data in getattr(raw_value, "_ops", ()) or ()
        if isinstance(op_data, str)
    )
    if any(not value.strip() for value in values):
        raise InvalidArgumentValueError("--foundry-resource-id cannot be empty.")


def _arg_enabled(value):
    value = _arg_value(value)
    if isinstance(value, str):
        return value.lower() in {"1", "true"}
    return bool(value)


def _arm_request(cli_ctx, method, resource_id, api_version, body, missing_ok):
    if resource_id.startswith("http://") or resource_id.startswith("https://"):
        # An ARM nextLink is already a complete, absolute request URL.
        url = resource_id
    else:
        separator = "&" if "?" in resource_id else "?"
        resource_manager = cli_ctx.cloud.endpoints.resource_manager.rstrip("/")
        url = (
            f"{resource_manager}{resource_id}{separator}"
            f"api-version={api_version}"
        )
    try:
        response = send_raw_request(
            cli_ctx,
            method,
            url,
            headers=["Content-Type=application/json"],
            body=json.dumps(body) if body is not None else None,
        )
    except Exception as ex:  # Azure CLI normalizes HTTP errors by command.
        status_code = getattr(getattr(ex, "response", None), "status_code", None)
        if missing_ok and status_code == 404:
            return None
        raise
    if not response.content:
        return {}
    return response.json()


def _onboarding_gateway_id(command):
    return getattr(command, "_resolved_gateway_id", None) or (
        f"/subscriptions/{command.ctx.subscription_id}"
        f"/resourceGroups/{_arg_value(command.ctx.args.resource_group)}"
        "/providers/Microsoft.ApiManagement/service/"
        f"{_arg_value(command.ctx.args.gateway_name)}"
    )


def _foundry_onboarding(command):
    from ._rp import gateway_id, onboarding_request, resolve_api_version

    root = _onboarding_gateway_id(command)
    is_new = gateway_id(root)[1]
    if is_new:
        request = partial(onboarding_request, command, root)
        api_version = resolve_api_version(command.cli_ctx)
    else:
        request = partial(_arm_request, command.cli_ctx)
        api_version = LEGACY_SERVICE_API_VERSION
    return FoundryOnboarding(
        request=request, sleep=time.sleep,
        arm_origin=command.cli_ctx.cloud.endpoints.resource_manager,
        api_version=api_version,
    )


_API_KEY_FIELDS = {
    "header_name": ("headerName", None),
    "value": ("value", None),
}
_MANAGED_IDENTITY_FIELDS = {
    "client_id": ("clientId", None),
    "resource": ("resource", None),
}
_AUTHENTICATION_FIELDS = {
    "api_key": ("apiKey", _API_KEY_FIELDS),
    "kind": ("kind", None),
    "managed_identity": ("managedIdentity", _MANAGED_IDENTITY_FIELDS),
}
_PROVIDER_CONFIG_FIELDS = {
    "authentication": ("authentication", _AUTHENTICATION_FIELDS),
    "endpoint": ("endpoint", None),
    "resource_ids": ("resourceIds", None),
}
_MODEL_DEPLOYMENT_FIELDS = {
    "model_name": ("modelName", None),
    "model_version": ("modelVersion", None),
    "resource_id": ("resourceId", None),
}
_ENTRA_ON_BEHALF_OF_FIELDS = {
    "federated_client_application": ("federatedClientApplication", None),
    "federatedClientApplication": ("federatedClientApplication", None),
}
_TOKEN_EXCHANGE_FIELDS = {
    "entra_on_behalf_of": ("entraOnBehalfOf", _ENTRA_ON_BEHALF_OF_FIELDS),
    "entraOnBehalfOf": ("entraOnBehalfOf", _ENTRA_ON_BEHALF_OF_FIELDS),
    "type": ("type", None),
}
_OAUTH2_FIELDS = {
    "authorization_endpoint": ("authorizationEndpoint", None),
    "authorizationEndpoint": ("authorizationEndpoint", None),
    "authorization_url": ("authorizationUrl", None),
    "client_id": ("clientId", None),
    "client_secret": ("clientSecret", None),
    "grant_type": ("grantType", None),
    "scopes": ("scopes", None),
    "token_endpoint": ("tokenEndpoint", None),
    "tokenEndpoint": ("tokenEndpoint", None),
    "token_exchange": ("tokenExchange", _TOKEN_EXCHANGE_FIELDS),
    "tokenExchange": ("tokenExchange", _TOKEN_EXCHANGE_FIELDS),
    "token_url": ("tokenUrl", None),
}
_MCP_CREDENTIAL_FIELDS = {
    "headers": ("headers", None),
    "managed_identity": ("managedIdentity", _MANAGED_IDENTITY_FIELDS),
    "oauth2": ("oauth2", _OAUTH2_FIELDS),
    "type": ("type", None),
}
_MCP_FIELDS = {
    "endpoint": ("endpoint", None),
    "transport": ("transport", None),
    "url": ("url", None),
}
_OPENAPI_SPEC_SOURCE_FIELDS = {
    "content_base64": ("contentBase64", None),
    "type": ("type", None),
    "url": ("url", None),
}
_OPENAPI_FIELDS = {
    "spec_source": ("specSource", _OPENAPI_SPEC_SOURCE_FIELDS),
}
_MCP_ENDPOINT_FIELDS = {
    "authentication": ("authentication", None),
    "backend_authentication": ("backendAuthentication", None),
    "credentials": ("credentials", _MCP_CREDENTIAL_FIELDS),
    "failure_mode": ("failureMode", None),
    "failureMode": ("failureMode", None),
    "id": ("id", None),
    "kind": ("kind", None),
    "mcp": ("mcp", _MCP_FIELDS),
    "mode": ("mode", None),
    "namespace": ("namespace", None),
    "open_api": ("openApi", _OPENAPI_FIELDS),
    "required": ("required", None),
    "tools": ("tools", None),
}


def _wire_object(value, fields):
    if isinstance(value, list):
        return [_wire_object(item, fields) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        wire_name, child_fields = fields.get(key, (key, None))
        result[wire_name] = (
            _wire_object(item, child_fields)
            if child_fields is not None
            else item
        )
    return result


def _argument_data(value):
    if hasattr(value, "to_serialized_data"):
        return value.to_serialized_data()
    return value


def _strip_resource_id_parts(schema):
    for field in schema._fields.values():  # pylint: disable=protected-access
        field._id_part = None  # pylint: disable=protected-access
    return schema


def _replace_argument(schema, name, argument):
    schema._fields.pop(name)  # pylint: disable=protected-access
    for alias, field_name in list(
        schema._fields_alias_map.items()  # pylint: disable=protected-access
    ):
        if field_name == name:
            schema._fields_alias_map.pop(alias)  # pylint: disable=protected-access
    setattr(schema, name, argument)


def _properties_patch(args, fields):
    properties = {}
    for field in fields:
        argument_name, wire_name, *transform = field
        value = _argument_data(getattr(args, argument_name, AAZUndefined))
        if value == AAZUndefined:
            continue
        properties[wire_name] = (
            _wire_object(value, transform[0])
            if transform
            else value
        )
    return {"properties": properties}


def _model_create_supplied_fields(args, body=None):
    fields = {"deployment"}
    properties = (
        body.get("properties")
        if isinstance(body, dict)
        and isinstance(body.get("properties"), dict)
        else {}
    )
    for argument_name, wire_name in (
        ("description", "description"),
        ("display_name", "displayName"),
        ("endpoints", "endpoints"),
        ("policies", "policies"),
        ("supported_endpoints", "supportedEndpoints"),
    ):
        if _argument_data(
            getattr(args, argument_name, AAZUndefined)
        ) != AAZUndefined:
            fields.add(wire_name)
    if _argument_data(
        getattr(args, "api_format", AAZUndefined)
    ) != AAZUndefined:
        fields.add(
            "apiFormat"
            if "apiFormat" in properties
            else "supportedEndpoints"
        )
    return fields


def _endpoint_index(endpoints):
    by_id = {}
    by_namespace = {}
    if not isinstance(endpoints, list):
        return by_id, by_namespace
    for endpoint in endpoints:
        if not isinstance(endpoint, dict):
            continue
        endpoint_id = endpoint.get("id")
        namespace = endpoint.get("namespace")
        if endpoint_id:
            by_id[endpoint_id] = endpoint
        if namespace:
            by_namespace[namespace] = endpoint
    return by_id, by_namespace


def _matching_endpoint(endpoint, by_id, by_namespace):
    if not isinstance(endpoint, dict):
        return None
    endpoint_id = endpoint.get("id")
    if endpoint_id and endpoint_id in by_id:
        return by_id[endpoint_id]
    match = by_namespace.get(endpoint.get("namespace"))
    if endpoint_id and match and match.get("id") not in (None, endpoint_id):
        return None
    return match


def _preserve_endpoint_secrets(endpoints, secret_fragments, current_endpoints=None):
    """Fill omitted secret leaves without changing the desired endpoint set."""
    if not isinstance(endpoints, list):
        return deepcopy(endpoints)
    by_id, by_namespace = _endpoint_index(secret_fragments)
    current_by_id, current_by_namespace = _endpoint_index(current_endpoints)
    merged = deepcopy(endpoints)
    for supplied, endpoint in zip(endpoints, merged):
        original = _matching_endpoint(endpoint, current_by_id, current_by_namespace)
        if not isinstance(endpoint, dict) or (current_endpoints is not None and original is None):
            continue
        secret = _matching_endpoint(original or endpoint, by_id, by_namespace) or {}

        secret_credentials = secret.get("credentials")
        if (
            "credentials" not in endpoint
            and isinstance(secret_credentials, dict)
            and isinstance(secret_credentials.get("type"), str)
        ):
            endpoint["credentials"] = deepcopy(secret_credentials)
        elif (
            isinstance(endpoint.get("credentials"), dict)
            and isinstance(secret_credentials, dict)
        ):
            credentials = endpoint["credentials"]
            credential_type = credentials.get("type")
            if (
                credential_type == "header"
                and "headers" not in credentials
                and "headers" in secret_credentials
            ):
                credentials["headers"] = deepcopy(
                    secret_credentials["headers"]
                )
            elif credential_type == "oauth2":
                oauth2 = credentials.get("oauth2")
                secret_oauth2 = secret_credentials.get("oauth2")
                if (
                    isinstance(oauth2, dict)
                    and isinstance(secret_oauth2, dict)
                    and "clientSecret" not in oauth2
                    and "clientSecret" in secret_oauth2
                ):
                    oauth2["clientSecret"] = deepcopy(
                        secret_oauth2["clientSecret"]
                    )
        secret_open_api = secret.get("openApi")
        secret_source = (
            secret_open_api.get("specSource")
            if isinstance(secret_open_api, dict)
            else None
        )
        if (
            "openApi" not in endpoint
            and isinstance(secret_source, dict)
            and isinstance(secret_source.get("type"), str)
        ):
            endpoint["openApi"] = deepcopy(secret_open_api)
        open_api = endpoint.get("openApi")
        source = open_api.get("specSource") if isinstance(open_api, dict) else None
        if (
            isinstance(source, dict)
            and isinstance(secret_source, dict)
            and source.get("type") == "inline"
            and "contentBase64" not in source
            and "contentBase64" in secret_source
        ):
            source["contentBase64"] = deepcopy(
                secret_source["contentBase64"]
            )
        if original is not None and "credentials" in endpoint:
            saved = original
            if isinstance(secret_source, dict):
                current_open_api = original.get("openApi")
                current_open_api = current_open_api if isinstance(current_open_api, dict) else {}
                current_source = current_open_api.get("specSource")
                current_source = current_source if isinstance(current_source, dict) else {}
                saved = {
                    **original, "openApi": {
                        **current_open_api, "specSource": {**current_source, **secret_source},
                    },
                }
            try:
                endpoint["credentials"] = protect_mcp_auth(
                    saved.get("credentials") or secret_credentials,
                    endpoint["credentials"],
                    supplied.get("credentials"),
                    backend_changed=mcp_recipient_changed(saved, endpoint),
                )
            except ValueError as ex:
                raise InvalidArgumentValueError(str(ex)) from ex
    return merged


# First-class model policies. Every mutation treats tokenLimit and
# contentSafety as one managed policy per type: --token-limit and
# --content-safety replace the first occurrence of that type in place,
# drop duplicate entries of the same type, and leave every other policy
# (including unknown types) untouched. Advanced duplicate policies of a
# managed type still need raw --policies on `model update`.
_TOKEN_LIMIT_POLICY_TYPE = "tokenLimit"
# _CONTENT_SAFETY_POLICY_TYPE = "contentSafety"
_TOKEN_LIMIT_PERIODS = {value: value for value in ("minute", "hour", "day")}
_COST_LIMIT_PERIODS = {
    value: value for value in ("hour", "day", "week", "month", "year")
}
_TOKEN_LIMIT_COUNTER_KEYS = {
    value: value
    for value in ("Identity", "IPAddress", "identity", "ipAddress")
}
# _CONTENT_SAFETY_SEVERITIES = {
#     value: value for value in ("Low", "Medium", "High", "None")
# }


def _validate_token_limit_count(count):
    try:
        return validate_token_limit_count(count)
    except ValueError as ex:
        raise InvalidArgumentValueError(str(ex)) from ex


def _token_limit_policy(count, period="minute", counter_key="Identity"):
    try:
        return token_limit_policy(count, period, counter_key)
    except ValueError as ex:
        raise InvalidArgumentValueError(str(ex)) from ex


def _add_token_limit_policy_arguments(
    schema,
    required,
    counter_key_alias=False,
):
    schema.token_limit = AAZIntArg(
        options=["--token-limit"],
        arg_group="Token limit",
        required=required,
        help="Positive token count allowed per period and counter key.",
    )
    schema.token_period = AAZStrArg(
        options=["--token-period"],
        arg_group="Token limit",
        enum=_TOKEN_LIMIT_PERIODS,
        help="Token limit accounting period.",
    )
    schema.token_counter_key = AAZListArg(
        options=(
            ["--token-counter-key", "--counter-key"]
            if counter_key_alias
            else ["--token-counter-key"]
        ),
        arg_group="Token limit",
        help="One or more token limit counter dimensions.",
    )
    schema.token_counter_key.Element = AAZStrArg(enum=_TOKEN_LIMIT_COUNTER_KEYS)
    if required:
        schema.token_period._default = "minute"  # pylint: disable=protected-access
        schema.token_counter_key._default = ["Identity"]  # pylint: disable=protected-access
    return schema


# def _add_content_safety_policy_arguments(schema, required):
#     schema.content_safety = AAZStrArg(
#         options=["--content-safety"],
#         arg_group="Content safety",
#         required=required,
#         enum=_CONTENT_SAFETY_SEVERITIES,
#         help=(
#             "Default severity applied to the hate, self-harm, sexual, and "
#             "violence categories."
#         ),
#     )
#     schema.hate_severity = AAZStrArg(
#         options=["--hate-severity"],
#         arg_group="Content safety",
#         enum=_CONTENT_SAFETY_SEVERITIES,
#         help="Hate category override. Requires --content-safety.",
#     )
#     schema.self_harm_severity = AAZStrArg(
#         options=["--self-harm-severity"],
#         arg_group="Content safety",
#         enum=_CONTENT_SAFETY_SEVERITIES,
#         help="Self-harm category override. Requires --content-safety.",
#     )
#     schema.sexual_severity = AAZStrArg(
#         options=["--sexual-severity"],
#         arg_group="Content safety",
#         enum=_CONTENT_SAFETY_SEVERITIES,
#         help="Sexual category override. Requires --content-safety.",
#     )
#     schema.violence_severity = AAZStrArg(
#         options=["--violence-severity"],
#         arg_group="Content safety",
#         enum=_CONTENT_SAFETY_SEVERITIES,
#         help="Violence category override. Requires --content-safety.",
#     )
#     return schema


def _add_cost_limit_policy_arguments(schema, prefix=""):
    schema.cost_limit = AAZFloatArg(
        options=["--cost-limit" if prefix else "--amount"],
        arg_group="Cost limit",
        help="Non-negative cost amount allowed per period.",
    )
    schema.cost_period = AAZStrArg(
        options=["--cost-period" if prefix else "--period"],
        arg_group="Cost limit",
        enum=_COST_LIMIT_PERIODS,
        help="Cost limit accounting period.",
    )
    schema.cost_counter_key = AAZListArg(
        options=["--cost-counter-key" if prefix else "--counter-key"],
        arg_group="Cost limit",
        help="One or more cost limit counter dimensions.",
    )
    schema.cost_counter_key.Element = AAZStrArg(enum=_TOKEN_LIMIT_COUNTER_KEYS)
    schema.cost_id = AAZStrArg(
        options=["--cost-id" if prefix else "--id"],
        arg_group="Cost limit",
        help="Cost policy identifier.",
    )
    schema.cost_overrides = AAZListArg(
        options=["--cost-overrides" if prefix else "--overrides"],
        arg_group="Cost limit",
        help="Cost overrides as JSON objects.",
    )
    schema.cost_overrides.Element = AAZFreeFormDictArg()
    return schema


def _add_rate_limit_policy_arguments(schema):
    schema.rate_limit = AAZIntArg(
        options=["--calls-per-period", "--rate-limit", "--count"],
        arg_group="Request rate limit",
        help="Maximum number of requests in the selected period.",
    )
    schema.rate_period = AAZStrArg(
        options=["--rate-period"],
        arg_group="Request rate limit",
        enum={value: value for value in ("second", "minute", "hour", "day")},
        help="Request rate accounting period; converted to seconds for ARM.",
    )
    schema.period_seconds = AAZIntArg(
        options=["--period-seconds"],
        arg_group="Request rate limit",
        help="Request rate accounting period in seconds.",
    )
    schema.rate_counter_key = AAZListArg(
        options=["--rate-counter-key"],
        arg_group="Request rate limit",
        help="One or more request rate counter dimensions.",
    )
    schema.rate_counter_key.Element = AAZStrArg(enum=_TOKEN_LIMIT_COUNTER_KEYS)
    return schema


def _add_ip_filter_policy_arguments(schema, required=False):
    schema.ip_filter_mode = AAZStrArg(
        options=["--ip-filter-mode", "--ip-filter-action", "--action"],
        arg_group="IP filter",
        required=required,
        enum={
            "allow": "allow",
            "deny": "deny",
            "Allow": "Allow",
            "Deny": "Deny",
        },
        help="Whether to allow or deny the supplied IP addresses.",
    )
    schema.ip_addresses = AAZListArg(
        options=["--ip-addresses", "--cidr-ranges", "--allowed-ips"],
        arg_group="IP filter",
        required=required,
        help="One or more IP addresses or CIDR ranges.",
    )
    schema.ip_addresses.Element = AAZStrArg()
    return schema


def _token_limit_update_from_args(args):
    return _policy_updates_from_args(args, True, False).get(_TOKEN_LIMIT_POLICY_TYPE)


def _require_policy_etag(value):
    etag = _arg_value(value)
    if not etag:
        raise AzureResponseError(
            "The model response did not include an ETag, so the policy "
            "update was not sent.",
            recommendation="Retry the command after confirming the model exists.",
        )
    return etag


# def _content_safety_update_from_args(args):
#     return _policy_updates_from_args(args, False, True).get(_CONTENT_SAFETY_POLICY_TYPE)


def _policy_updates_from_args(
    args, include_token_limit, _include_reserved=False, include_cost_limit=False,
):
    values = {
        name: _arg_value(getattr(args, name, AAZUndefined))
        for name in (
            "token_limit", "token_period", "token_counter_key",
            # "content_safety", "hate_severity", "self_harm_severity",
            # "sexual_severity", "violence_severity",
            "cost_limit", "cost_amount", "cost_period", "cost_counter_key",
            "cost_id", "cost_overrides",
        )
    }
    try:
        return policy_updates(
            values, include_token_limit, _include_reserved, include_cost_limit,
        )
    except ValueError as ex:
        raise InvalidArgumentValueError(str(ex)) from ex


def _workspace_rate_filter_updates(args):
    updates = {}
    count = _arg_value(getattr(args, "rate_limit", AAZUndefined))
    period = _arg_value(getattr(args, "rate_period", AAZUndefined))
    period_seconds = _arg_value(getattr(args, "period_seconds", AAZUndefined))
    counter_key = _arg_value(getattr(args, "rate_counter_key", AAZUndefined))
    if any(
        value is not None
        for value in (count, period, period_seconds, counter_key)
    ):
        try:
            updates["requestRateLimit"] = request_rate_limit_policy(
                count, period, counter_key, "workspace", period_seconds,
            )
        except ValueError as ex:
            raise InvalidArgumentValueError(str(ex)) from ex
    mode = _arg_value(getattr(args, "ip_filter_mode", AAZUndefined))
    addresses = _arg_value(getattr(args, "cidr_ranges", AAZUndefined))
    if addresses is None:
        addresses = _arg_value(getattr(args, "ip_addresses", AAZUndefined))
    if mode is not None or addresses is not None:
        try:
            updates["ipFilter"] = ip_filter_policy(mode, addresses)
        except ValueError as ex:
            raise InvalidArgumentValueError(str(ex)) from ex
    return updates


def _removed_policy_types_from_args(args):
    return removed_policy_types({
        name: _arg_enabled(getattr(args, name, AAZUndefined))
        for name in (
            "remove_token_limit",
            # "remove_content_safety",
            "remove_cost_limit",
            "remove_rate_limit", "remove_ip_filter",
        )
    })


class _IdentityAssignUpdate(
    _GeneratedIdentityAssign.InstanceUpdateByJson
):
    def __call__(self, *args, **kwargs):
        current = AAZHttpOperation.serialize_content(
            self.ctx.selectors.subresource.get()
        )
        updated = _assign_identities(
            current,
            _arg_enabled(self.ctx.args.mi_system_assigned),
            _arg_value(self.ctx.args.mi_user_assigned) or [],
        )
        self.ctx.selectors.subresource.set(updated)


class _IdentityRemoveUpdate(
    _GeneratedIdentityRemove.InstanceUpdateByJson
):
    def __call__(self, *args, **kwargs):
        current = AAZHttpOperation.serialize_content(
            self.ctx.selectors.subresource.get()
        )
        updated = _remove_identities(
            current,
            _arg_enabled(self.ctx.args.mi_system_assigned),
            _arg_value(self.ctx.args.mi_user_assigned) or [],
        )
        self.ctx.selectors.subresource.set(updated)


@register_command("aigateway version")
class Version(AAZCommand):
    """Show the installed extension and supported service API versions."""

    def _handler(self, command_args):
        super()._handler(command_args)
        return version_info(self)


@register_command("aigateway create")
class Create(_GeneratedCreate):
    """Create an Azure AI Gateway."""

    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        sku = getattr(schema, "sku", None)
        if sku is not None:
            sku._registered = False  # pylint: disable=protected-access
            sku._required = False  # pylint: disable=protected-access
            sku._options = []  # pylint: disable=protected-access
            schema._fields_alias_map.pop("--sku", None)  # pylint: disable=protected-access
        schema.gateway_sku = AAZStrArg(
            options=["--sku"],
            arg_group="Parameters",
            enum={
                "Consumption": "Consumption",
            },
            help=(
                "AI Gateway SKU for new-RP gateways. Omit to let the service "
                "select its default SKU; pass --sku Consumption to "
                "send it in the create request. Legacy service gateways "
                "always use the AIGateway SKU and reject --sku."
            ),
        )
        schema.gateway_name._fmt = AAZStrArgFormat(  # pylint: disable=protected-access
            pattern=(
                r"^[a-zA-Z](?:[a-zA-Z0-9-]{0,48}[a-zA-Z0-9])?$|"
                r"^/subscriptions/[^/?#]+/resourceGroups/[^/?#]+/providers/"
                r"Microsoft\.ApiManagement/(?:service|aigateways)/[a-zA-Z0-9-]+$"
            ),
            max_length=2048,
            min_length=1,
        )
        schema.subnet = AAZStrArg(
            options=["--subnet"],
            arg_group="Networking",
            help=(
                "Full resource ID of an existing delegated subnet to "
                "attach the gateway to when it is created. Supported only "
                "for new-RP gateways. Per the public 2026-09-01-preview API "
                "source, the subnet must be delegated to "
                "Microsoft.App/environments and be in the same region as "
                "the gateway; those requirements are validated by the "
                "Azure AI Gateway service rather than pre-checked by the CLI. "
                "The subnet must already exist; this extension does not "
                "create it, grant access to it, or change public network "
                "access."
            ),
        )
        schema.location._options = ["--location", "-l"]  # pylint: disable=protected-access
        return schema

    def pre_operations(self):
        self.ctx.args.sku = {
            "name": AI_GATEWAY_SKU,
            "capacity": 1,
        }
        return super().pre_operations()


@register_command("aigateway list")
class List(_PaginationTokenMixin, _GeneratedList):
    """List only Azure AI Gateway resources."""

    _args_schema = None

    def _execute_operations(self):
        from urllib.parse import quote, urlsplit
        from ._rp import ChildReadOperation, ResourceGroupGatewayListOperation, generated_route, validate_arm_url

        next_link = _arg_value(self.ctx.next_link)
        if next_link:
            next_link = validate_arm_url(self.cli_ctx, next_link)
            self.ctx.next_link = next_link
        path = urlsplit(next_link).path if next_link else ""
        group = _arg_value(self.ctx.args.resource_group)
        self.ctx.new_rp_group_collection = bool(group and path.lower().endswith("/resources"))
        self.ctx.new_rp_collection = self.ctx.new_rp_group_collection or (
            "/microsoft.apimanagement/aigateways" in path.lower()
        )
        if self.ctx.new_rp_collection:
            expected = f"/subscriptions/{self.ctx.subscription_id}"
            if group:
                expected += "/resourceGroups/" + quote(group, safe="") + "/resources"
            else:
                route_meta, expected = generated_route(
                    "AIGateway_List",
                    {"subscriptionId": self.ctx.subscription_id},
                    cli_ctx=self.cli_ctx,
                )
                self.ctx.new_rp_read_method = route_meta["method"]
                self.ctx.new_rp_read_version = route_meta["api_version"]
            if path.lower() != expected.lower():
                raise AzureResponseError("Gateway discovery continuation is outside the requested scope.")
            self.ctx.new_rp_read_path = expected
            operation = ResourceGroupGatewayListOperation if group else ChildReadOperation
            operation(ctx=self.ctx)()
            return None
        if next_link:
            expected = f"/subscriptions/{self.ctx.subscription_id}"
            if group:
                expected += "/resourceGroups/" + quote(group, safe="")
            expected += "/providers/Microsoft.ApiManagement/service"
            if path.lower() != expected.lower():
                raise AzureResponseError("Gateway discovery continuation is outside the requested scope.")
        if not next_link and _arg_value(self.ctx.args.skip_token) is not None:
            get_logger(__name__).warning(
                "--skip-token retains legacy-only discovery. New-family "
                "server continuation tokens are separate; omit --skip-token "
                "and use --max-items/--next-token to page across both families."
            )
        return super()._execute_operations()

    def _output(self, *args, **kwargs):
        from urllib.parse import quote, urlencode
        from azure.cli.core.profiles import ResourceType, get_api_version
        from ._rp import GatewayRootClient, ROOT_ID, generated_route, validate_arm_url

        top_val = _arg_value(self.ctx.args.top)
        top_limit = int(top_val) if top_val is not None else None
        emitted_so_far = getattr(self.ctx, "top_emitted_count", 0)

        if getattr(self.ctx, "new_rp_collection", False):
            page = self.ctx.new_rp_read_result
            resources, next_link = page.get("value"), page.get("nextLink")
            if not isinstance(resources, list) or (next_link is not None and not isinstance(next_link, str)):
                raise AzureResponseError("Gateway collection requires value[] and an optional nextLink.")
            if next_link:
                validate_arm_url(self.cli_ctx, next_link)
            if top_limit is not None:
                remaining = max(0, top_limit - emitted_so_far)
                resources = resources[:remaining]
                if emitted_so_far + len(resources) >= top_limit:
                    next_link = None
            result = []
            group = _arg_value(self.ctx.args.resource_group)
            for item in resources:
                identifier = item.get("id") if isinstance(item, dict) else None
                match = ROOT_ID.fullmatch(identifier) if isinstance(identifier, str) else None
                if not match or match.group(3).lower() != "aigateways" or match.group(5) or (
                    match.group(1).lower() != self.ctx.subscription_id.lower()
                ) or (group and match.group(2).lower() != group.lower()):
                    raise AzureResponseError("Gateway inventory returned a resource outside the requested scope.")
                if self.ctx.new_rp_group_collection:
                    item = GatewayRootClient(self.cli_ctx, identifier).get()
                result.append(item)
            self.ctx.top_emitted_count = emitted_so_far + len(result)
            return result, next_link
        resources, next_link = super()._output(*args, **kwargs)
        resources = filter_ai_gateways(resources)
        if top_limit is not None:
            remaining = max(0, top_limit - emitted_so_far)
            resources = resources[:remaining]
            if emitted_so_far + len(resources) >= top_limit:
                next_link = None
        self.ctx.top_emitted_count = emitted_so_far + len(resources)
        skip_token_only = _arg_value(self.ctx.args.skip_token) is not None
        if (
            not next_link
            and not skip_token_only
            and (top_limit is None or self.ctx.top_emitted_count < top_limit)
        ):
            origin = self.cli_ctx.cloud.endpoints.resource_manager.rstrip("/")
            group = _arg_value(self.ctx.args.resource_group)
            if group:
                query = urlencode({
                    "api-version": get_api_version(self.cli_ctx, ResourceType.MGMT_RESOURCE_RESOURCES),
                    "$filter": "resourceType eq 'Microsoft.ApiManagement/aigateways'",
                })
                next_link = (
                    f"{origin}/subscriptions/{self.ctx.subscription_id}/resourceGroups/"
                    f"{quote(group, safe='')}/resources?{query}"
                )
            else:
                route_meta, path = generated_route(
                    "AIGateway_List",
                    {"subscriptionId": self.ctx.subscription_id},
                    cli_ctx=self.cli_ctx,
                )
                next_link = origin + path + "?api-version=" + route_meta["api_version"]
        return resources, next_link


@register_command("aigateway update")
class Update(_GeneratedUpdate):
    """Update an Azure AI Gateway's tags or SKU."""

    AZ_SUPPORT_GENERIC_UPDATE = False
    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        schema.tags._required = False  # pylint: disable=protected-access
        for name in (
            "location",
            "publisher_email",
            "publisher_name",
            "sku",
        ):
            argument = getattr(schema, name, None)
            if argument is not None:
                argument._registered = False  # pylint: disable=protected-access
                argument._required = False  # pylint: disable=protected-access
        schema.sku._options = []  # pylint: disable=protected-access
        schema._fields_alias_map.pop("--sku", None)  # pylint: disable=protected-access
        schema.gateway_sku = AAZStrArg(
            options=["--sku"],
            arg_group="Parameters",
            enum={
                "Consumption": "Consumption",
            },
            help="AI Gateway SKU for new-RP gateways.",
        )
        return schema

    def _execute_operations(self):
        self.pre_operations()
        yield self.AIGatewayCreateOrUpdate(ctx=self.ctx)()
        self.post_operations()

    class AIGatewayCreateOrUpdate(
        _GeneratedUpdate.AIGatewayCreateOrUpdate,
    ):
        @property
        def method(self):
            return "PATCH"

        @property
        def content(self):
            tags = _arg_value(self.ctx.args.tags)
            return self.serialize_content({"tags": tags})


@register_command("aigateway identity assign")
class IdentityAssign(_GeneratedIdentityAssign):
    """Assign managed identities through the gateway PATCH operation."""

    InstanceUpdateByJson = _IdentityAssignUpdate

    class AIGatewayCreateOrUpdate(
        _IdentityPatchOperation,
        _GeneratedIdentityAssign.AIGatewayCreateOrUpdate,
    ):
        pass


@register_command("aigateway identity remove")
class IdentityRemove(_GeneratedIdentityRemove):
    """Remove managed identities through the gateway PATCH operation."""

    InstanceUpdateByJson = _IdentityRemoveUpdate

    class AIGatewayCreateOrUpdate(
        _IdentityPatchOperation,
        _GeneratedIdentityRemove.AIGatewayCreateOrUpdate,
    ):
        pass


@register_command("aigateway identity show")
class IdentityShow(_GeneratedIdentityShow):
    """Show the managed identities assigned to an Azure AI Gateway."""

    def _output(self, *args, **kwargs):
        identity = self.ctx.selectors.subresource.get()
        identity_data = (
            AAZHttpOperation.serialize_content(identity)
            if has_value(identity)
            else None
        )
        if _identity_is_unassigned(identity_data):
            raise _no_identity_error(
                _arg_value(self.ctx.args.gateway_name),
                _arg_value(self.ctx.args.resource_group),
            )
        return super()._output(*args, **kwargs)


@register_command("aigateway model create")
class ModelCreate(_GeneratedModelCreate):
    """Onboard an existing Foundry deployment or create a model registration directly."""

    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        schema.model_name._required = False  # pylint: disable=protected-access
        schema.provider_name._required = False  # pylint: disable=protected-access
        schema._fields.pop("deployment")  # pylint: disable=protected-access
        for alias, field_name in list(
            schema._fields_alias_map.items()  # pylint: disable=protected-access
        ):
            if field_name == "deployment":
                schema._fields_alias_map.pop(  # pylint: disable=protected-access
                    alias
                )
        schema.deployment_config = AAZObjectArg(
            options=["--deployment-config"],
            arg_group="Properties",
            help=(
                "Low-level configuration of the deployment that backs this "
                "registration. Use --foundry-resource-id with --deployment "
                "to onboard by deployment name instead."
            ),
        )
        schema.deployment_config.model_name = AAZStrArg(
            options=["model-name"],
            help=(
                "Upstream deployment name (for Foundry or Azure OpenAI) or "
                "model identifier routed by the provider. Defaults to the "
                "deployment segment of resource-id when present, or --name."
            ),
        )
        schema.deployment_config.model_version = AAZStrArg(
            options=["model-version"],
            nullable=True,
            help="Model version reported by the backing deployment.",
        )
        schema.deployment_config.resource_id = AAZStrArg(
            options=["resource-id"],
            help="Resource ID of the backing Foundry deployment.",
        )
        schema.foundry_resource_id = AAZStrArg(
            options=["--foundry-resource-id"],
            arg_group="Foundry onboarding",
            help=(
                "Resource ID of an existing Foundry AI Services or Azure "
                "OpenAI account."
            ),
        )
        schema.deployment = AAZStrArg(
            options=["--deployment"],
            arg_group="Foundry onboarding",
            help="Name of an existing deployment in the Foundry resource.",
        )
        schema.endpoints = AAZListArg(
            options=["--endpoints"],
            singular_options=["--endpoint"],
            arg_group="Properties",
            help="GA API-to-backend path mappings as api/path objects.",
        )
        schema.endpoints.Element = AAZObjectArg()
        schema.endpoints.Element.api = AAZStrArg(
            options=["api"],
            required=True,
            help="Canonical AI Gateway API identifier.",
        )
        schema.endpoints.Element.path = AAZStrArg(
            options=["path"],
            required=True,
            help="Backend-relative path beginning with '/'.",
        )
        return _add_create_ids(schema)

    def _handler(self, command_args):  # pylint: disable=too-many-branches
        raw_foundry_resource_id = (
            command_args.get("foundry_resource_id", AAZUndefined)
            if isinstance(command_args, dict)
            else getattr(command_args, "foundry_resource_id", AAZUndefined)
        )
        _reject_empty_foundry_resource_id(raw_foundry_resource_id)
        foundry_resource_id = _arg_value(raw_foundry_resource_id)
        if foundry_resource_id is not None and not foundry_resource_id.strip():
            raise InvalidArgumentValueError(
                "--foundry-resource-id cannot be empty."
            )
        AAZCommand._handler(self, command_args)
        foundry_resource_id = _arg_value(
            self.ctx.args.foundry_resource_id
        )
        deployment_name = _arg_value(self.ctx.args.deployment)
        policies = _arg_value(
            getattr(self.ctx.args, "policies", AAZUndefined)
        )
        if foundry_resource_id:
            if not deployment_name:
                raise InvalidArgumentValueError(
                    "--deployment is required with --foundry-resource-id."
                )
            if _arg_value(self.ctx.args.deployment_config) is not None:
                raise InvalidArgumentValueError(
                    "--deployment and --deployment-config cannot be used "
                    "together."
                )
            gateway_resource_id = _onboarding_gateway_id(self)
            onboarding = _foundry_onboarding(self)
            supported_endpoints = _argument_data(
                self.ctx.args.supported_endpoints
            )
            if supported_endpoints == AAZUndefined:
                supported_endpoints = None
            endpoints = _argument_data(self.ctx.args.endpoints)
            if endpoints == AAZUndefined:
                endpoints = None
            try:
                return onboarding.register(
                    gateway_resource_id=gateway_resource_id,
                    workspace_name=DEFAULT_WORKSPACE_NAME,
                    foundry_resource_id=foundry_resource_id,
                    deployment_name=deployment_name,
                    model_name=_arg_value(self.ctx.args.model_name),
                    provider_name=_arg_value(self.ctx.args.provider_name),
                    policies=policies,
                    api_format=_arg_value(self.ctx.args.api_format),
                    supported_endpoints=supported_endpoints,
                    endpoints=endpoints,
                    display_name=_arg_value(self.ctx.args.display_name),
                    description=_arg_value(self.ctx.args.description),
                )
            except OnboardingError as ex:
                raise InvalidArgumentValueError(str(ex)) from ex
        if deployment_name:
            raise InvalidArgumentValueError(
                "--deployment requires --foundry-resource-id. Use "
                "--deployment-config for low-level registration."
            )
        if not _arg_value(self.ctx.args.provider_name):
            raise InvalidArgumentValueError(
                "--provider-name is required for low-level registration."
            )
        if not _arg_value(self.ctx.args.model_name):
            raise InvalidArgumentValueError(
                "--name is required for low-level registration."
            )
        if _arg_value(self.ctx.args.deployment_config) is None:
            raise InvalidArgumentValueError(
                "--deployment-config is required for low-level registration."
            )
        if _argument_data(self.ctx.args.endpoints) != AAZUndefined:
            raise InvalidArgumentValueError(
                "--endpoints is supported only with API version 2026-11-01."
            )
        model_resource_id = (
            f"/subscriptions/{self.ctx.subscription_id}"
            f"/resourceGroups/{_arg_value(self.ctx.args.resource_group)}"
            "/providers/Microsoft.ApiManagement/service/"
            f"{_arg_value(self.ctx.args.gateway_name)}"
            f"/workspaces/{DEFAULT_WORKSPACE_NAME}"
            f"/modelProviders/{_arg_value(self.ctx.args.provider_name)}"
            f"/models/{_arg_value(self.ctx.args.model_name)}"
        )
        body = _properties_patch(
            self.ctx.args,
            (
                ("api_format", "apiFormat"),
                (
                    "deployment_config",
                    "deployment",
                    _MODEL_DEPLOYMENT_FIELDS,
                ),
                ("description", "description"),
                ("display_name", "displayName"),
                (
                    "endpoints",
                    "endpoints",
                    {"api": ("api", None), "path": ("path", None)},
                ),
                ("supported_endpoints", "supportedEndpoints"),
            ),
        )
        properties = body["properties"]
        deployment = properties.get("deployment")
        _normalize_model_deployment(
            deployment,
            fallback_model_name=_arg_value(self.ctx.args.model_name),
        )
        if not properties.get("apiFormat"):
            properties["apiFormat"] = (
                _arg_value(self.ctx.args.api_format) or "OpenAIChatCompletions"
            )
        api_format = properties["apiFormat"]
        if "supportedEndpoints" not in properties and "endpoints" not in properties:
            properties["supportedEndpoints"] = _default_supported_endpoints_for_model(
                api_format,
                deployment=deployment,
            )
        if policies is not None:
            body["properties"]["policies"] = policies
        existing = _arm_request(
            self.cli_ctx,
            "GET",
            model_resource_id,
            LEGACY_SERVICE_API_VERSION,
            None,
            True,
        )
        if existing is not None:
            difference = model_create_difference(
                existing,
                body,
                _model_create_supplied_fields(self.ctx.args, body),
            )
            if difference:
                raise ResourceExistsError(
                    f"The model already exists and differs at '{difference}'. "
                    "Use az aigateway model update to change it."
                )
            return existing
        return _arm_request(
            self.cli_ctx,
            "PUT",
            model_resource_id,
            LEGACY_SERVICE_API_VERSION,
            body,
            False,
        )


def _normalize_model_deployment(deployment, fallback_model_name=None):
    """Infer omitted deployment.modelName and reject mismatched CognitiveServices deployment segments."""
    if not isinstance(deployment, dict):
        return deployment
    resource_id = deployment.get("resourceId")
    deployment_segment = (
        resource_id.rsplit("/deployments/", 1)[-1].split("/")[0].strip()
        if isinstance(resource_id, str) and "/deployments/" in resource_id
        else ""
    )
    current_model_name = deployment.get("modelName")
    if not current_model_name:
        inferred = deployment_segment or fallback_model_name
        if inferred:
            deployment["modelName"] = inferred
    elif (
        deployment_segment
        and isinstance(resource_id, str)
        and "microsoft.cognitiveservices/accounts" in resource_id.casefold()
        and str(current_model_name).strip() != deployment_segment
    ):
        raise InvalidArgumentValueError(
            f"deployment.modelName '{current_model_name}' does not match deployment segment "
            f"'{deployment_segment}' in deployment.resourceId '{resource_id}'. "
            f"Set deployment.modelName to '{deployment_segment}' or omit modelName."
        )
    return deployment


def _default_supported_endpoints_for_model(api_format, deployment=None, provider_kind=None):
    """Return default supportedEndpoints based on apiFormat and Foundry/AzureOpenAI backing."""
    resource_id = (
        deployment.get("resourceId")
        if isinstance(deployment, dict)
        else None
    )
    is_foundry_or_aoai = (
        isinstance(resource_id, str)
        and "microsoft.cognitiveservices/accounts" in resource_id.casefold()
    ) or (
        isinstance(provider_kind, str)
        and provider_kind.strip().casefold() in {"foundry", "azureopenai", "aifoundry"}
    )
    if is_foundry_or_aoai:
        endpoint_by_format = {
            "OpenAIChatCompletions": ["/openai/v1/chat/completions"],
            "ResponsesApi": ["/openai/v1/responses"],
            "AnthropicMessages": ["/anthropic/v1/messages"],
        }
    else:
        endpoint_by_format = {
            "OpenAIChatCompletions": ["/v1/chat/completions"],
            "ResponsesApi": ["/v1/responses"],
            "AnthropicMessages": ["/v1/messages"],
        }
    return endpoint_by_format.get(api_format, [])


def _oauth_endpoint_present(oauth, keys):
    for key in keys:
        value = oauth.get(key)
        if isinstance(value, str) and value.strip():
            return True
        if isinstance(value, dict) and isinstance(value.get("url"), str) and value["url"].strip():
            return True
    return False


def _validate_mcp_oauth2(oauth, label="oauth2"):
    """Validate grantType-specific required fields for MCP OAuth 2.0 credentials."""
    if not isinstance(oauth, dict):
        return
    grant_type = oauth.get("grantType") or oauth.get("grant_type")
    if grant_type == "authorizationCode":
        required = (
            ("authorizationUrl", ("authorizationUrl", "authorization_url", "authorizationEndpoint", "authorization_endpoint")),
            ("tokenUrl", ("tokenUrl", "token_url", "tokenEndpoint", "token_endpoint")),
            ("clientId", ("clientId", "client_id")),
        )
    elif grant_type == "clientCredentials":
        required = (
            ("tokenUrl", ("tokenUrl", "token_url", "tokenEndpoint", "token_endpoint")),
            ("clientId", ("clientId", "client_id")),
        )
    elif grant_type == "tokenExchange":
        required = (
            ("tokenExchange", ("tokenExchange", "token_exchange")),
        )
    else:
        required = ()
    missing = [
        wire_key
        for wire_key, candidate_keys in required
        if not (
            any(oauth.get(k) for k in candidate_keys)
            if wire_key in {"clientId", "tokenExchange"}
            else _oauth_endpoint_present(oauth, candidate_keys)
        )
    ]
    if missing:
        raise InvalidArgumentValueError(
            f"{label} with grantType '{grant_type}' requires: {', '.join(missing)}."
        )
    for key in ("tokenExchange", "token_exchange"):
        if isinstance(oauth.get(key), dict):
            oauth[key] = _wire_object(oauth[key], _TOKEN_EXCHANGE_FIELDS)


@register_command("aigateway model update")
class ModelUpdate(_GeneratedModelUpdate):
    """Update a model registration through the model PATCH operation."""

    AZ_SUPPORT_GENERIC_UPDATE = False

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        schema.endpoints = AAZListArg(
            options=["--endpoints"],
            singular_options=["--endpoint"],
            arg_group="Properties",
            help="GA API-to-backend path mappings as api/path objects.",
        )
        schema.endpoints.Element = AAZObjectArg()
        schema.endpoints.Element.api = AAZStrArg(
            options=["api"],
            required=True,
            help="Canonical AI Gateway API identifier.",
        )
        schema.endpoints.Element.path = AAZStrArg(
            options=["path"],
            required=True,
            help="Backend-relative path beginning with '/'.",
        )
        return schema

    def _execute_operations(self):
        if _argument_data(self.ctx.args.endpoints) != AAZUndefined:
            raise InvalidArgumentValueError(
                "--endpoints is supported only with API version 2026-11-01."
            )
        self.pre_operations()
        self.AIGatewayModelCreateOrUpdate(ctx=self.ctx)()
        self.post_operations()

    class AIGatewayModelCreateOrUpdate(
        _GeneratedModelUpdate.AIGatewayModelCreateOrUpdate
    ):
        @property
        def method(self):
            return "PATCH"

        @property
        def content(self):
            body = _properties_patch(
                self.ctx.args,
                (
                    ("api_format", "apiFormat"),
                    (
                        "deployment",
                        "deployment",
                        _MODEL_DEPLOYMENT_FIELDS,
                    ),
                    ("description", "description"),
                    ("display_name", "displayName"),
                    (
                        "endpoints",
                        "endpoints",
                        {"api": ("api", None), "path": ("path", None)},
                    ),
                    ("supported_endpoints", "supportedEndpoints"),
                ),
            )
            _normalize_model_deployment(body["properties"].get("deployment"))
            policies = _arg_value(
                getattr(self.ctx.args, "policies", AAZUndefined)
            )
            if policies is not None:
                body["properties"]["policies"] = policies
            return self.serialize_content(body)


@register_command("aigateway model get")
class ModelGet(_GeneratedModelShow):
    """Show a model registration (alias for model show)."""

    _args_schema = None
    _arguments_schema = None
    _args_schema = None


_MODEL_ALIAS_GATEWAY_NAME = AAZStrArgFormat(
    pattern="^[a-zA-Z](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?$", max_length=50, min_length=1,
)


@register_command_group("aigateway model-alias")
class _ModelAliasCommandGroup(AAZCommandGroup):  # pylint: disable=too-few-public-methods
    """Manage callable model aliases that resolve to AI Gateway models."""


class _ModelAliasCommand(AAZCommand):
    """Shared arguments for alias commands; the request path is in `_rp`."""

    _args_schema = None
    WITH_ALIAS_NAME = True
    WRITABLE = False

    def _handler(self, command_args):
        super()._handler(command_args)
        reject_legacy_alias_family()

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = cls._args_schema = super()._build_arguments_schema(*args, **kwargs)
        schema.gateway_name = AAZStrArg(
            options=["--gateway-name"],
            configured_default="aigateway",
            help="Name of the parent AI Gateway.",
            required=cls.WITH_ALIAS_NAME and cls.__name__ != "ModelAliasCreate",
            id_part="name" if cls.WITH_ALIAS_NAME else None,
            fmt=_MODEL_ALIAS_GATEWAY_NAME,
        )
        schema.resource_group = AAZResourceGroupNameArg(
            required=cls.WITH_ALIAS_NAME and cls.__name__ != "ModelAliasCreate",
        )
        schema.workspace_name = AAZStrArg(
            options=["--workspace-name"],
            registered=False,
            default="default",
            id_part="child_name_1" if cls.WITH_ALIAS_NAME else None,
            help="AI Gateway workspace name.",
        )
        if not cls.WITH_ALIAS_NAME and hasattr(schema, "pagination_token"):
            schema.pagination_token._help = {  # pylint: disable=protected-access
                "short-summary": (
                    "Token from a previous page of results. Requires --max-items."
                ),
            }
        if cls.WITH_ALIAS_NAME:
            schema.alias_name = AAZStrArg(
                options=["-n", "--name"],
                help=(
                    "ARM resource name of the alias. It is immutable and "
                    "separate from the callable --routing-name."
                ),
                required=cls.__name__ != "ModelAliasCreate",
                id_part="child_name_2",
                fmt=AAZStrArgFormat(pattern=ALIAS_NAME_PATTERN, max_length=80, min_length=1),
            )
        if cls.WRITABLE:
            schema.routing_name = AAZStrArg(
                options=["--routing-name"],
                arg_group="Properties",
                help=(
                    "Callable name clients send as the request model value "
                    "(properties.aliasName). On create, the CLI sends the ARM name "
                    "when this is omitted."
                ),
                fmt=AAZStrArgFormat(pattern=ROUTING_NAME_PATTERN, max_length=256),
            )
            schema.backend_models = AAZListArg(
                options=["--backend-models"],
                singular_options=["--backend-model"],
                arg_group="Properties",
                help=(
                    "One to 30 backend model targets under this gateway's default "
                    "workspace. Pass --backend-model resource-id=`<model-arm-id>` "
                    "priority=`<0-100>` weight=`<1-100>` (repeatable), or --backend-models "
                    "as shorthand/JSON. Lower priority handles requests first; weight "
                    "sets relative traffic share within the same priority. Multiple "
                    "targets require integer priority (0-100) and weight (1-100) on "
                    "each target."
                ),
                fmt=AAZListArgFormat(max_length=30, min_length=1),
            )
            schema.backend_models.Element = AAZObjectArg()
            schema.backend_models.Element.resource_id = AAZStrArg(
                options=["resource-id", "resourceId"],
                help=(
                    "Target model as a full ARM resource ID, "
                    "<provider>/models/<model>, or <provider>/<model>."
                ),
                required=True,
                fmt=AAZStrArgFormat(max_length=1024, min_length=1),
            )
            schema.backend_models.Element.selector_model_name = AAZStrArg(
                options=["selector-model-name", "selectorModelName"],
                help="Unversioned model name used by automatic model selection.",
                nullable=True,
            )
            schema.backend_models.Element.when = AAZStrArg(
                options=["when"],
                help="Boolean @cel(...) expression controlling backend eligibility.",
                nullable=True,
            )
            schema.backend_models.Element.priority = AAZIntArg(
                options=["priority"],
                help="Routing priority from 0 through 100; lower values handle requests first.",
            )
            schema.backend_models.Element.weight = AAZIntArg(
                options=["weight"],
                help="Relative routing weight from 1 through 100 within the same priority group.",
            )
            schema.description = AAZStrArg(
                options=["--description"],
                arg_group="Properties",
                help="Description of the alias.",
                nullable=True,
                fmt=AAZStrArgFormat(max_length=1024),
            )
            schema.policies = AAZListArg(
                options=["--policies"],
                arg_group="Properties",
                help="Inline policy objects for this alias, as a JSON array.",
            )
            schema.policies.Element = AAZFreeFormDictArg()
            schema.selection_order = AAZListArg(
                options=["--selection-order"],
                arg_group="Properties",
                help="Ordered selection stages; exactly one priority stage is required.",
            )
            schema.selection_order.Element = AAZStrArg(
                enum={
                    "priority": "priority",
                    "autoModelSelection": "autoModelSelection",
                    "sessionBackendPreference": "sessionBackendPreference",
                }
            )
            schema.session_key = AAZStrArg(
                options=["--session-key"],
                arg_group="Properties",
                help="CEL expression returning the caller session key.",
            )
            schema.auto_model_selection_objective = AAZStrArg(
                options=[
                    "--auto-model-selection-objective",
                    "--selection-objective",
                ],
                arg_group="Properties",
                enum={"Balanced": "Balanced", "Cost": "Cost", "Quality": "Quality"},
                help="Quality and cost objective for automatic model selection.",
            )
            schema.allowed_request_overrides = AAZListArg(
                options=["--allowed-request-overrides", "--request-overrides"],
                arg_group="Properties",
                help="Allowed per-request automatic model selection behavior.",
            )
            schema.allowed_request_overrides.Element = AAZStrArg(
                enum={
                    "model": "model",
                    "objective": "objective",
                    "filterModelsForToolCompatibility": "filterModelsForToolCompatibility",
                }
            )
            schema.failures = AAZListArg(
                options=["--failures"],
                singular_options=["--failure"],
                arg_group="Properties",
                help="Ordered alias failure rules.",
            )
            schema.failures.Element = AAZObjectArg()
            schema.failures.Element.when = AAZStrArg(
                options=["when"],
                required=True,
                help="Boolean @cel(...) expression evaluated for the routing failure.",
            )
            schema.failures.Element.retry_attempts = AAZIntArg(
                options=["retry-attempts", "retryAttempts"],
                help="Additional attempts on the same backend.",
            )
            schema.failures.Element.exclude_for = AAZStrArg(
                options=["exclude-for", "excludeFor"],
                help="ISO 8601 duration or duration-valued CEL exclusion expression.",
            )
            schema.max_retry_attempts = AAZIntArg(
                options=["--max-retry-attempts"],
                arg_group="Properties",
                help="Maximum additional backend attempts after the first request.",
            )
        if cls.__name__ == "ModelAliasCreate":
            _add_create_ids(schema)
        return schema


@register_command("aigateway model-alias list")
class ModelAliasList(_GatewayIdListMixin, _PaginationTokenMixin, _ModelAliasCommand):
    """List callable model aliases."""

    AZ_SUPPORT_PAGINATION = True
    WITH_ALIAS_NAME = False
    _args_schema = None


@register_command("aigateway model-alias show")
class ModelAliasShow(_ModelAliasCommand):
    """Show a callable model alias and its target."""

    _args_schema = None


@register_command("aigateway model-alias create")
class ModelAliasCreate(_ModelAliasCommand):
    """Create a model alias, refusing an existing ARM resource."""

    WRITABLE = True
    _args_schema = None

    def require_alias_name(self):
        if _arg_value(self.ctx.args.alias_name) is None:
            raise InvalidArgumentValueError(
                "Specify --name/-n for the model alias, or pipe JSON from "
                "'az aigateway model list -o json'; no request was sent."
            )

    def _handler(self, command_args):
        AAZCommand._handler(self, command_args)
        self.require_alias_name()
        reject_legacy_alias_family()


@register_command("aigateway model-alias set")
class ModelAliasSet(_ModelAliasCommand):
    """Create or update a model alias."""

    WRITABLE = True
    _args_schema = None


@register_command("aigateway model-alias update")
class ModelAliasUpdate(_ModelAliasCommand):
    """Update a model alias using its current ETag."""

    WRITABLE = True
    _args_schema = None


@register_command("aigateway model-alias delete", confirmation="Are you sure you want to perform this operation?")
class ModelAliasDelete(_ModelAliasCommand):
    """Delete a model alias using its current ETag, retaining its models."""

    _args_schema = None


@register_command_group("aigateway model policy")
class _ModelPolicyCommandGroup(AAZCommandGroup):  # pylint: disable=too-few-public-methods
    """Manage first-class token limit and cost limit policies on a model."""


# Property arguments the generated model Update command exposes that the
# policy commands do not use. They stay hidden so `--help` only shows
# policy-relevant arguments; low-level property edits remain on
# `model update`.
_MODEL_UPDATE_PROPERTY_ARGUMENTS = (
    "api_format",
    "deployment",
    "description",
    "display_name",
    "endpoints",
    "policies",
    "supported_endpoints",
)


class _ModelPolicyWriteCommand(_GeneratedModelUpdate):
    """Shared ETag-safe read, compute, PATCH base for policy mutations.

    Every command in this family performs the same three-step sequence: GET
    the model and read its current ETag, compute a new properties.policies
    value locally from the policies that GET just returned, then PATCH only
    properties.policies with If-Match set to that ETag. This never blind
    replaces unrelated or unknown policies and never races a concurrent
    edit silently; a stale ETag makes the PATCH fail instead of overwriting
    someone else's change.
    """

    # _GeneratedModelUpdate carries AZ_NAME "aigateway model update" from
    # its own @register_command. Reset it here so commands.py never treats
    # this abstract base as a registrable recipe and overwrites the real
    # ModelUpdate registration; only the concrete subclasses below use
    # @register_command with their own name.
    AZ_NAME = None
    AZ_SUPPORT_GENERIC_UPDATE = False
    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        for name in _MODEL_UPDATE_PROPERTY_ARGUMENTS:
            argument = getattr(schema, name, None)
            if argument is not None:
                argument._registered = False  # pylint: disable=protected-access
                argument._required = False  # pylint: disable=protected-access
        return schema

    def policy_updates(self):
        """Return this command's desired change: subclasses implement.

        `set` and the focused setters return a dict of policy type to full
        replacement policy dict for `_merge_first_class_policies`. `remove`
        returns a set of policy types for `_remove_first_class_policies`.
        Subclasses raise InvalidArgumentValueError here, before any ARM
        call happens, when the supplied arguments are insufficient.
        """
        raise NotImplementedError

    def apply_policy_updates(self, current_policies, updates):
        try:
            return apply_policy_updates(current_policies, updates)
        except ValueError as ex:
            raise InvalidArgumentValueError(str(ex)) from ex

    class AIGatewayModelGet(_GeneratedModelUpdate.AIGatewayModelGet):
        def on_200(self, session):
            self.ctx.policy_response_etag = (
                session.http_response.headers.get("ETag")
            )
            super().on_200(session)

    def _execute_operations(self):
        self.pre_operations()
        updates = self.policy_updates()
        self.AIGatewayModelGet(ctx=self.ctx)()
        instance = self.ctx.vars.instance
        body_etag = _arg_value(instance.etag)
        self.ctx.policy_patch_etag = _require_policy_etag(
            body_etag or getattr(self.ctx, "policy_response_etag", None)
        )
        current_policies = _argument_data(instance.properties.policies) or []
        if (
            self.AZ_NAME == "aigateway model policy set-token-limit"
            and any(
                isinstance(policy, dict)
                and policy.get("type") == "tokenLimit"
                for policy in current_policies
            )
        ):
            logger.warning(
                "The existing token limit policy will be updated."
            )
        if isinstance(updates, (set, frozenset)):
            missing = missing_policy_types(current_policies, updates)
            if len(missing) == len(updates):
                for policy_type in missing:
                    label = POLICY_TYPE_LABELS.get(policy_type, policy_type)
                    logger.warning(
                        "No %s policy is configured. No changes were made.",
                        label,
                    )
                self.ctx.policy_patch_policies = list(current_policies)
                self.post_operations()
                return
            for policy_type in missing:
                label = POLICY_TYPE_LABELS.get(policy_type, policy_type)
                logger.warning(
                    "No %s policy is configured.",
                    label,
                )
        self.ctx.policy_patch_policies = self.apply_policy_updates(
            current_policies,
            updates,
        )
        self.AIGatewayModelCreateOrUpdate(ctx=self.ctx)()
        self.post_operations()

    def _output(self, *args, **kwargs):
        return self.ctx.policy_patch_policies

    class AIGatewayModelCreateOrUpdate(
        _GeneratedModelUpdate.AIGatewayModelCreateOrUpdate
    ):
        @property
        def method(self):
            return "PATCH"

        @property
        def header_parameters(self):
            parameters = dict(super().header_parameters)
            etag = _require_policy_etag(self.ctx.policy_patch_etag)
            parameters.update(
                self.serialize_header_param("If-Match", etag)
            )
            return parameters

        @property
        def content(self):
            return self.serialize_content(
                {
                    "properties": {
                        "policies": self.ctx.policy_patch_policies,
                    }
                }
            )


@register_command("aigateway model policy set")
class ModelPolicySet(_ModelPolicyWriteCommand):
    """Configure token limit and cost limit policies in one safe PATCH."""

    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        _add_token_limit_policy_arguments(schema, required=False)
        # _add_content_safety_policy_arguments(schema, required=False)
        _add_cost_limit_policy_arguments(schema, prefix="cost")
        return schema

    def policy_updates(self):
        updates = _policy_updates_from_args(
            self.ctx.args, True, False, True,
        )
        if not updates:
            raise InvalidArgumentValueError(
                "Specify token limit or cost limit settings."
            )
        return updates


@register_command("aigateway model policy set-token-limit")
class ModelPolicySetTokenLimit(_ModelPolicyWriteCommand):
    """Configure the first-class token limit policy on a model."""

    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        _add_token_limit_policy_arguments(
            schema,
            required=False,
            counter_key_alias=True,
        )
        return schema

    def policy_updates(self):
        updates = _policy_updates_from_args(self.ctx.args, True, False)
        if not updates:
            raise InvalidArgumentValueError(
                "Specify --token-limit, --token-period, or --counter-key."
            )
        return updates


@register_command("aigateway model policy set-cost-limit")
class ModelPolicySetCostLimit(_ModelPolicyWriteCommand):
    """Configure or partially update the first-class cost limit policy."""

    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        _add_cost_limit_policy_arguments(schema)
        return schema

    def policy_updates(self):
        updates = _policy_updates_from_args(self.ctx.args, False, False, True)
        if "costLimit" not in updates:
            raise InvalidArgumentValueError(
                "Specify at least one cost limit property."
            )
        return updates


# @register_command("aigateway model policy set-content-safety")
# class ModelPolicySetContentSafety(_ModelPolicyWriteCommand):
#     """Configure the first-class content safety policy on a model."""
#
#     _args_schema = None
#
#     @classmethod
#     def _build_arguments_schema(cls, *args, **kwargs):
#         if cls._args_schema is not None:
#             return cls._args_schema
#         schema = super()._build_arguments_schema(*args, **kwargs)
#         _add_content_safety_policy_arguments(schema, required=True)
#         return schema
#
#     def policy_updates(self):
#         return _policy_updates_from_args(self.ctx.args, False, True)


@register_command("aigateway model policy remove")
class ModelPolicyRemove(_ModelPolicyWriteCommand):
    """Remove first-class token limit or cost limit policies."""

    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        schema.remove_token_limit = AAZBoolArg(
            options=["--remove-token-limit"],
            arg_group="Policy",
            help="Remove the first-class token limit policy.",
        )
        # schema.remove_content_safety = AAZBoolArg(
        #     options=["--remove-content-safety"],
        #     arg_group="Policy",
        #     help="Remove the first-class content safety policy.",
        # )
        schema.remove_cost_limit = AAZBoolArg(
            options=["--remove-cost-limit"],
            arg_group="Policy",
            help="Remove the first-class cost limit policy.",
        )
        return schema

    def policy_updates(self):
        types_to_remove = _removed_policy_types_from_args(self.ctx.args)
        if not types_to_remove:
            raise InvalidArgumentValueError(
                "Specify --remove-token-limit or --remove-cost-limit."
            )
        return types_to_remove

    def apply_policy_updates(self, current_policies, updates):
        return apply_policy_updates(current_policies, updates)


@register_command("aigateway model policy list")
class ModelPolicyList(_GeneratedModelShow):
    """Show the policies configured on a model registration."""

    _args_schema = None
    _arguments_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        return _add_gateway_id_selector(
            _strip_resource_id_parts(
                super()._build_arguments_schema(*args, **kwargs)
            )
        )

    def _output(self, *args, **kwargs):
        instance = self.ctx.vars.instance
        return _argument_data(instance.properties.policies) or []


@register_command_group("aigateway policy")
# pylint: disable=too-few-public-methods
class _WorkspacePolicyCommandGroup(AAZCommandGroup):
    """Manage gateway-wide policies."""


class _WorkspacePolicyArguments:
    WITH_POLICY_ID = False
    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        for name in (*_MODEL_UPDATE_PROPERTY_ARGUMENTS, "provider_name", "model_name"):
            argument = getattr(schema, name, None)
            if argument is not None:
                argument._registered = False  # pylint: disable=protected-access
                argument._required = False  # pylint: disable=protected-access
        for alias, field_name in list(
            schema._fields_alias_map.items()  # pylint: disable=protected-access
        ):
            if field_name in {"provider_name", "model_name"}:
                schema._fields_alias_map.pop(alias)  # pylint: disable=protected-access
        return schema


class _WorkspacePolicyWriteCommand(
    _WorkspacePolicyArguments, _GeneratedModelUpdate,
):
    AZ_NAME = None
    AZ_SUPPORT_GENERIC_UPDATE = False

    def policy_updates(self):
        raise NotImplementedError


@register_command("aigateway policy list")
class GatewayPolicyList(_WorkspacePolicyArguments, _GeneratedModelShow):
    """List gateway-wide baseline policies."""

    _arguments_schema = None
    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        return _add_gateway_id_selector(
            _strip_resource_id_parts(
                super()._build_arguments_schema(*args, **kwargs)
            )
        )


@register_command("aigateway policy set")
class GatewayPolicySet(_WorkspacePolicyWriteCommand):
    """Set one or more gateway-wide baseline policies."""

    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        _add_token_limit_policy_arguments(schema, required=False)
        # _add_content_safety_policy_arguments(schema, required=False)
        _add_cost_limit_policy_arguments(schema, prefix="cost")
        _add_rate_limit_policy_arguments(schema)
        _add_ip_filter_policy_arguments(schema)
        return schema

    def policy_updates(self):
        updates = _policy_updates_from_args(
            self.ctx.args, True, False, True,
        )
        updates.update(_workspace_rate_filter_updates(self.ctx.args))
        if not updates:
            raise InvalidArgumentValueError(
                "Specify at least one gateway policy setting."
            )
        return updates


@register_command("aigateway policy set-token-limit")
class GatewayPolicySetTokenLimit(_WorkspacePolicyWriteCommand):
    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        _add_token_limit_policy_arguments(
            schema,
            required=False,
            counter_key_alias=True,
        )
        return schema

    def policy_updates(self):
        updates = _policy_updates_from_args(self.ctx.args, True, False)
        if not updates:
            raise InvalidArgumentValueError(
                "Specify at least one token limit property."
            )
        return updates


# @register_command("aigateway policy set-content-safety")
# class GatewayPolicySetContentSafety(_WorkspacePolicyWriteCommand):
#     _args_schema = None
#
#     @classmethod
#     def _build_arguments_schema(cls, *args, **kwargs):
#         if cls._args_schema is not None:
#             return cls._args_schema
#         schema = super()._build_arguments_schema(*args, **kwargs)
#         _add_content_safety_policy_arguments(schema, required=True)
#         return schema
#
#     def policy_updates(self):
#         return _policy_updates_from_args(self.ctx.args, False, True)


@register_command("aigateway policy set-cost-limit")
class GatewayPolicySetCostLimit(_WorkspacePolicyWriteCommand):
    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        _add_cost_limit_policy_arguments(schema)
        return schema

    def policy_updates(self):
        updates = _policy_updates_from_args(self.ctx.args, False, False, True)
        if "costLimit" not in updates:
            raise InvalidArgumentValueError(
                "Specify at least one cost limit property."
            )
        return updates


@register_command("aigateway policy set-rate-limit")
class GatewayPolicySetRateLimit(_WorkspacePolicyWriteCommand):
    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        _add_rate_limit_policy_arguments(schema)
        return schema

    def policy_updates(self):
        updates = _workspace_rate_filter_updates(self.ctx.args)
        if "requestRateLimit" not in updates:
            raise InvalidArgumentValueError(
                "Specify at least one request rate limit property."
            )
        return updates


@register_command("aigateway policy set-ip-filter")
class GatewayPolicySetIpFilter(_WorkspacePolicyWriteCommand):
    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        _add_ip_filter_policy_arguments(schema, required=True)
        return schema

    def policy_updates(self):
        return _workspace_rate_filter_updates(self.ctx.args)


@register_command("aigateway policy remove")
class GatewayPolicyRemove(_WorkspacePolicyWriteCommand):
    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        remove_options = [
            ("remove_token_limit", "--remove-token-limit", "Remove the gateway token limit."),
            # ("remove_content_safety", "--remove-content-safety", "Remove gateway content safety."),
            ("remove_cost_limit", "--remove-cost-limit", "Remove the gateway cost limit."),
            (
                "remove_rate_limit",
                "--remove-rate-limit",
                "Remove the gateway request rate limit.",
            ),
            ("remove_ip_filter", "--remove-ip-filter", "Remove the gateway IP filter."),
        ]
        for field, option, help_text in remove_options:
            setattr(
                schema,
                field,
                AAZBoolArg(options=[option], arg_group="Policy", help=help_text),
            )
        return schema

    def policy_updates(self):
        types_to_remove = _removed_policy_types_from_args(self.ctx.args)
        if not types_to_remove:
            raise InvalidArgumentValueError(
                "Specify at least one --remove-* policy option."
            )
        return types_to_remove


class _SecretRedactionMixin:  # pylint: disable=too-few-public-methods
    def _output(self, *args, **kwargs):
        return redact_secrets(super()._output(*args, **kwargs))


class _SecretHttpOperationMixin:  # pylint: disable=too-few-public-methods
    def __call__(self, *args, **kwargs):
        kwargs["logging_enable"] = False
        return super().__call__(*args, **kwargs)


class _McpToolServerGetOperation(
    _SecretHttpOperationMixin,
    _GeneratedMcpUpdate.AIGatewayToolServerGet,
):
    def on_200(self, session):
        self.ctx.mcp_get_response_etag = (
            session.http_response.headers.get("ETag")
        )
        super().on_200(session)


class _McpToolServerListSecretsOperation(
    _SecretHttpOperationMixin,
    _GeneratedMcpListSecrets.AIGatewayToolServerListSecrets,
):
    def on_200(self, session):
        self.ctx.mcp_list_secrets_response_etag = (
            session.http_response.headers.get("ETag")
        )
        self.ctx.mcp_endpoint_secrets = self.deserialize_http_content(session)


def _require_mcp_etag(value):
    etag = _arg_value(value)
    if not etag:
        raise AzureResponseError(
            "The MCP server response did not include an ETag, so the "
            "update was not sent.",
            recommendation=(
                "Retry the command after confirming the MCP server "
                "registration exists."
            ),
        )
    return etag


def _current_mcp_etag(ctx, instance):
    body_etag = _arg_value(instance.etag)
    response_etag = getattr(ctx, "mcp_get_response_etag", None)
    if body_etag and response_etag and body_etag != response_etag:
        raise AzureResponseError(
            "The MCP server GET returned inconsistent ETags, so the update "
            "was not sent.",
            recommendation="Retry the command.",
        )
    return _require_mcp_etag(body_etag or response_etag)


def _require_matching_mcp_secret_etag(ctx, current_etag):
    secret_etag = _require_mcp_etag(
        getattr(ctx, "mcp_list_secrets_response_etag", None)
    )
    if secret_etag != current_etag:
        raise AzureResponseError(
            "The MCP server changed while its secrets were read, so the "
            "update was not sent.",
            recommendation="Retry the command.",
        )


def _mcp_endpoint_secret_fragments(ctx):
    payload = getattr(ctx, "mcp_endpoint_secrets", None)
    if not isinstance(payload, dict):
        return []
    endpoints = payload.get("endpoints")
    return endpoints if isinstance(endpoints, list) else []


def _is_missing_mcp_registration(response):
    if getattr(response, "status_code", None) != 404:
        return False
    try:
        json_reader = getattr(response, "json", None)
        if callable(json_reader):
            payload = json_reader()
        else:
            text_reader = getattr(response, "text")
            payload = json.loads(
                text_reader() if callable(text_reader) else text_reader
            )
    except (AttributeError, TypeError, ValueError):
        return False
    error = (
        payload.get("error", payload)
        if isinstance(payload, dict)
        else None
    )
    return (
        isinstance(error, dict)
        and error.get("code") == "ResourceNotFound"
        and error.get("message") == "ToolServer not found."
    )


@register_command("aigateway api-key create")
class ApiKeyCreate(_GeneratedApiKeyCreate):
    """Create an API key, defaulting its display name to its resource name."""

    _args_schema = None

    class AIGatewayApiKeyCreateOrUpdate(
        _GeneratedApiKeyCreate.AIGatewayApiKeyCreateOrUpdate
    ):
        @property
        def content(self):
            content = super().content
            state = _arg_value(self.ctx.args.state)
            if state is not None:
                content.setdefault("properties", {})["state"] = state
            return content

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        schema.display_name._required = False  # pylint: disable=protected-access
        schema.api_key_name._required = False  # pylint: disable=protected-access
        schema.state = AAZStrArg(
            options=["--state"],
            arg_group="Properties",
            help="Initial state of the API key.",
            enum={"active": "active", "suspended": "suspended"},
        )
        return _add_create_ids(schema)

    def pre_operations(self):
        if not _arg_value(self.ctx.args.display_name):
            self.ctx.args.display_name = _arg_value(self.ctx.args.api_key_name)


@register_command("aigateway api-key update")
class ApiKeyUpdate(_GeneratedApiKeyShow):
    """Update API key metadata, state, expiration, or secret values."""

    _args_schema = None
    _arguments_schema = None
    AZ_SUPPORT_GENERIC_UPDATE = False

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        schema = super()._build_arguments_schema(*args, **kwargs)
        if "state" not in schema._fields:  # pylint: disable=protected-access
            schema.state = AAZStrArg(
                options=["--state"],
                arg_group="Properties",
                enum={"active": "active", "suspended": "suspended"},
                help="API key state.",
            )
        if "display_name" not in schema._fields:  # pylint: disable=protected-access
            schema.display_name = AAZStrArg(
                options=["--display-name"],
                arg_group="Properties",
                help="Human-friendly label for the API key.",
            )
        if "expiration_date" not in schema._fields:  # pylint: disable=protected-access
            schema.expiration_date = AAZStrArg(
                options=["--expiration-date"],
                arg_group="Properties",
                help="Expiration timestamp in ISO 8601 format.",
            )
        if "primary_key" not in schema._fields:  # pylint: disable=protected-access
            schema.primary_key = AAZStrArg(
                options=["--primary-key"],
                arg_group="Secrets",
                help="Replacement primary key. Prefer an environment variable over a literal shell value.",
            )
        if "secondary_key" not in schema._fields:  # pylint: disable=protected-access
            schema.secondary_key = AAZStrArg(
                options=["--secondary-key"],
                arg_group="Secrets",
                help="Replacement secondary key. Prefer an environment variable over a literal shell value.",
            )
        return schema


@register_command_group("aigateway telemetry-exporter")
# pylint: disable=too-few-public-methods
class _TelemetryExporterCommandGroup(AAZCommandGroup):
    """Manage telemetry exporters on the default AI Gateway workspace."""


class _TelemetryExporterCommand(_SecretRedactionMixin, _GeneratedMcpList):
    AZ_NAME = None
    AZ_SUPPORT_PAGINATION = False
    _args_schema = None
    _arguments_schema = None
    PAGINATION_ENABLED = False

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        name = getattr(schema, "tool_server_name", None)
        if name is not None:
            name._registered = False  # pylint: disable=protected-access
            name._required = False  # pylint: disable=protected-access
            for alias, field_name in list(
                schema._fields_alias_map.items()  # pylint: disable=protected-access
            ):
                if field_name == "tool_server_name":
                    schema._fields_alias_map.pop(alias)  # pylint: disable=protected-access
        if not cls.PAGINATION_ENABLED:
            for field in ("pagination_limit", "pagination_token"):
                argument = getattr(schema, field, None)
                if argument is not None:
                    argument._registered = False  # pylint: disable=protected-access
                    schema._fields.pop(  # pylint: disable=protected-access
                        field, None,
                    )
                    for alias, field_name in list(
                        schema._fields_alias_map.items()  # pylint: disable=protected-access
                    ):
                        if field_name == field:
                            schema._fields_alias_map.pop(alias)  # pylint: disable=protected-access
        return schema

    @staticmethod
    def _add_name(schema, required, default=None):
        schema.telemetry_exporter_name = AAZStrArg(
            options=["-n", "--name", "--telemetry-exporter-name"],
            required=required,
            default=default if default is not None else AAZUndefined,
            help="Telemetry exporter resource name.",
            fmt=AAZStrArgFormat(
                pattern="^[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?$",
                max_length=80,
                min_length=1,
            ),
        )

    @staticmethod
    def _add_properties(schema, required_kind):
        schema.kind = AAZStrArg(
            options=["--kind"],
            arg_group="Properties",
            required=required_kind,
            enum={
                "OpenTelemetry": "OpenTelemetry",
                "ApplicationInsights": "ApplicationInsights",
            },
            help="Telemetry exporter kind.",
        )
        for field, option, summary in (
            (
                "application_insights",
                "--application-insights",
                "Application Insights exporter settings as a JSON object.",
            ),
            ("open_telemetry", "--open-telemetry", "OpenTelemetry exporter settings as a JSON object."),
            ("telemetry", "--telemetry", "Telemetry selection settings as a JSON object."),
        ):
            setattr(
                schema,
                field,
                AAZFreeFormDictArg(
                    options=[option],
                    arg_group="Properties",
                    help=summary,
                ),
            )
        schema.payload_capture = AAZBoolArg(
            options=["--payload-capture"],
            arg_group="Properties",
            help="Enable or disable prompt/completion payload capture.",
        )


@register_command("aigateway telemetry-exporter list")
class TelemetryExporterList(_GatewayIdListMixin, _PaginationTokenMixin, _TelemetryExporterCommand):
    """List telemetry exporters without exposing secret values."""

    PAGINATION_ENABLED = True
    AZ_SUPPORT_PAGINATION = True


@register_command("aigateway telemetry-exporter show")
class TelemetryExporterShow(_TelemetryExporterCommand):
    """Show one telemetry exporter."""

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        schema = super()._build_arguments_schema(*args, **kwargs)
        cls._add_name(schema, True)
        return schema


@register_command("aigateway telemetry-exporter create")
class TelemetryExporterCreate(_TelemetryExporterCommand):
    """Create a telemetry exporter, defaulting its name to appinsights."""

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        schema = super()._build_arguments_schema(*args, **kwargs)
        cls._add_name(schema, False)
        cls._add_properties(schema, True)
        return _add_create_ids(schema)


@register_command("aigateway telemetry-exporter update")
class TelemetryExporterUpdate(_TelemetryExporterCommand):
    """Update telemetry exporter settings."""

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        schema = super()._build_arguments_schema(*args, **kwargs)
        cls._add_name(schema, True)
        cls._add_properties(schema, False)
        return schema


@register_command(
    "aigateway telemetry-exporter delete",
    confirmation="Are you sure you want to delete this telemetry exporter?",
)
class TelemetryExporterDelete(_TelemetryExporterCommand):
    """Delete a telemetry exporter."""

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        schema = super()._build_arguments_schema(*args, **kwargs)
        cls._add_name(schema, True)
        return schema


@register_command("aigateway api-key list")
class ApiKeyList(_GatewayIdListMixin, _PaginationTokenMixin, _GeneratedApiKeyList):
    """List API key metadata without returning key values."""

    _args_schema = None


@register_command("aigateway api-key list-secrets")
class ApiKeyListSecrets(_GeneratedApiKeyListSecrets):
    """Return API key values without writing them to HTTP trace logs."""

    def _output(self, *args, **kwargs):
        return self.deserialize_output(
            self.ctx.vars.instance,
            client_flatten=True,
            secret_hidden=False,
        )

    class AIGatewayApiKeyListSecrets(
        _SecretHttpOperationMixin,
        _GeneratedApiKeyListSecrets.AIGatewayApiKeyListSecrets,
    ):
        pass


# The service exposes key rotation as two separate contract operations,
# regeneratePrimaryKey and regenerateSecondaryKey, so aaz-dev generates two
# commands. The product CLI surface is one `regenerate` command selected by
# --key-type, so this maps the argument value onto the generated operation
# rather than adding a Swagger operation or reimplementing the request.
_API_KEY_REGENERATE_OPERATIONS = {
    "primary": (
        _GeneratedApiKeyRegeneratePrimaryKey
        .AIGatewayApiKeyRegeneratePrimaryKey
    ),
    "secondary": (
        _GeneratedApiKeyRegenerateSecondaryKey
        .AIGatewayApiKeyRegenerateSecondaryKey
    ),
}


def _api_key_regenerate_operation(key_type):
    value = _arg_value(key_type)
    operation = _API_KEY_REGENERATE_OPERATIONS.get(
        value.lower() if isinstance(value, str) else value
    )
    if operation is None:
        raise InvalidArgumentValueError(
            "--key-type must be 'primary' or 'secondary'."
        )
    return operation


@register_command("aigateway api-key regenerate")
class ApiKeyRegenerate(_GeneratedApiKeyRegeneratePrimaryKey):
    """Rotate one value of a gateway API key."""

    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        schema.key_type = AAZStrArg(
            options=["--key-type"],
            help=(
                "Key value to regenerate. The other value keeps working, so "
                "rotate one at a time to avoid an outage."
            ),
            required=True,
            enum={"primary": "primary", "secondary": "secondary"},
        )
        return schema

    def _execute_operations(self):
        self.pre_operations()
        operation = _api_key_regenerate_operation(self.ctx.args.key_type)
        operation(ctx=self.ctx)()
        self.post_operations()


@register_command(
    "aigateway api-key regenerate-primary-key",
    hide=True,
    redirect="aigateway api-key regenerate --key-type primary",
)
class ApiKeyRegeneratePrimaryKey(_GeneratedApiKeyRegeneratePrimaryKey):
    """Rotate the primary value of a gateway API key."""


@register_command(
    "aigateway api-key regenerate-secondary-key",
    hide=True,
    redirect="aigateway api-key regenerate --key-type secondary",
)
class ApiKeyRegenerateSecondaryKey(_GeneratedApiKeyRegenerateSecondaryKey):
    """Rotate the secondary value of a gateway API key."""


@register_command("aigateway model-provider create")
class ProviderCreate(_SecretRedactionMixin, _GeneratedProviderCreate):
    """Create a model provider.

    With --foundry-resource-id, creates or updates one Foundry model-provider
    resource and configures the gateway's system-assigned managed identity with
    Cognitive Services OpenAI User at account scope. Pass --import-models to
    also bulk-import every current deployment in that account as a model
    registration. Accepts piped JSON from 'az cognitiveservices account list'
    or 'az cognitiveservices account show', for example:
    'az cognitiveservices account list -g my-rg | az aigateway
    model-provider create -g my-rg --gateway-name my-gateway'.
    Piped input cannot be combined with --name, --kind, or
    --foundry-resource-id.
    """

    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        schema.provider_name._required = False  # pylint: disable=protected-access
        _replace_argument(schema, "kind", AAZStrArg(
            options=["--kind"],
            arg_group="Properties",
            help="Model provider kind.",
            enum={
                "Custom": "Custom",
                "Foundry": "Foundry",
                "GitHub": "GitHub",
                "GitHubCopilot": "GitHubCopilot",
            },
        ))
        _replace_argument(schema, "custom", AAZFreeFormDictArg(
            options=["--custom"],
            arg_group="Properties",
            help=(
                "Custom provider settings. Accepts endpoint as a URL string "
                "or {'url': '...'}."
            ),
        ))
        _replace_argument(schema, "foundry", AAZFreeFormDictArg(
            options=["--foundry"],
            arg_group="Properties",
            help=(
                "Foundry provider settings. Accepts endpoint as a URL string "
                "or {'url': '...'}."
            ),
        ))
        schema.authentication = AAZFreeFormDictArg(
            options=["--authentication"],
            arg_group="Properties",
            help=(
                "GA provider authentication, for example managedIdentity or "
                "headers. Do not combine with nested authentication."
            ),
        )
        schema.foundry_resource_id = AAZStrArg(
            options=["--foundry-resource-id"],
            arg_group="Foundry onboarding",
            help=(
                "Resource ID of an existing Foundry AI Services or Azure "
                "OpenAI account. Creates or updates one Foundry provider and "
                "configures managed identity access. --name overrides the "
                "default account-named provider. Pass --import-models to "
                "also bulk-import every current deployment."
            ),
        )
        schema.import_models = AAZBoolArg(
            options=["--import-models"],
            arg_group="Foundry onboarding",
            help=(
                "Also bulk-import every current deployment in the Foundry "
                "account as a model registration and return the import "
                "summary."
            ),
        )
        return _add_create_ids(schema)

    def _handler(self, command_args):  # pylint: disable=too-many-branches
        raw_foundry_resource_id = (
            command_args.get("foundry_resource_id", AAZUndefined)
            if isinstance(command_args, dict)
            else getattr(command_args, "foundry_resource_id", AAZUndefined)
        )
        _reject_empty_foundry_resource_id(raw_foundry_resource_id)
        foundry_resource_id = _arg_value(raw_foundry_resource_id)
        if (
            foundry_resource_id is not None
            and not str(foundry_resource_id).strip()
        ):
            raise InvalidArgumentValueError(
                "--foundry-resource-id cannot be empty."
            )
        AAZCommand._handler(self, command_args)
        foundry_resource_id = _arg_value(
            self.ctx.args.foundry_resource_id
        )
        if foundry_resource_id is not None and not foundry_resource_id.strip():
            raise InvalidArgumentValueError(
                "--foundry-resource-id cannot be empty."
            )
        provider_name = _arg_value(self.ctx.args.provider_name)
        kind = _arg_value(self.ctx.args.kind)
        import_models = _arg_enabled(self.ctx.args.import_models)
        if isinstance(kind, str) and kind.casefold() in {"github", "githubcopilot"}:
            from ._rp import gateway_id

            if not gateway_id(_onboarding_gateway_id(self))[1]:
                raise InvalidArgumentValueError(
                    "GitHub model providers require Microsoft.ApiManagement/"
                    "aigateways at API version 2026-11-01."
                )
        pipe_candidate = (
            not foundry_resource_id
            and not provider_name
            and not kind
            and not sys.stdin.isatty()
        )
        piped_input = sys.stdin.read() if pipe_candidate else ""
        pipe_mode = bool(piped_input.strip())
        if pipe_mode:
            if (
                _arg_value(self.ctx.args.custom) is not None
                or _arg_value(self.ctx.args.foundry) is not None
                or _arg_value(self.ctx.args.authentication) is not None
                or _arg_value(self.ctx.args.display_name) is not None
                or _arg_value(self.ctx.args.description) is not None
            ):
                raise InvalidArgumentValueError(
                    "Piped account input cannot be combined with --custom, "
                    "--foundry, --authentication, --display-name, or "
                    "--description."
                )
            try:
                payload = json.loads(piped_input)
            except json.JSONDecodeError as ex:
                raise InvalidArgumentValueError(
                    f"Piped input must be valid JSON: {ex.msg}. "
                    "Pass '-o json' to the upstream command "
                    "(for example: az cognitiveservices account list ... -o json | "
                    "az aigateway model-provider create)."
                ) from ex
            try:
                resource_ids = parse_piped_foundry_accounts(payload)
            except OnboardingError as ex:
                raise InvalidArgumentValueError(str(ex)) from ex
            gateway_resource_id = _onboarding_gateway_id(self)
            onboarding = _foundry_onboarding(self)
            results = []
            for resource_id in resource_ids:
                try:
                    if import_models:
                        results.append(
                            onboarding.import_account(
                                gateway_resource_id=gateway_resource_id,
                                workspace_name=DEFAULT_WORKSPACE_NAME,
                                foundry_resource_id=resource_id,
                            )
                        )
                    else:
                        results.append(
                            onboarding.create_provider(
                                gateway_resource_id=gateway_resource_id,
                                workspace_name=DEFAULT_WORKSPACE_NAME,
                                foundry_resource_id=resource_id,
                            )
                        )
                except OnboardingError as ex:
                    raise InvalidArgumentValueError(str(ex)) from ex
            return results
        if foundry_resource_id:
            if (
                _arg_value(self.ctx.args.custom) is not None
                or _arg_value(self.ctx.args.foundry) is not None
                or _arg_value(self.ctx.args.authentication) is not None
            ):
                raise InvalidArgumentValueError(
                    "--foundry-resource-id cannot be combined with "
                    "--custom, --foundry, or --authentication."
                )
            if kind is not None and str(kind).casefold() != "foundry":
                raise InvalidArgumentValueError(
                    "--foundry-resource-id only supports --kind Foundry."
                )
            if import_models and (
                kind is not None
                or _arg_value(self.ctx.args.display_name) is not None
                or _arg_value(self.ctx.args.description) is not None
                or _arg_value(self.ctx.args.authentication) is not None
            ):
                raise InvalidArgumentValueError(
                    "--import-models cannot be combined with --kind, "
                    "--display-name, --description, or --authentication; "
                    "use 'az aigateway model-provider import' or omit "
                    "--import-models."
                )
            gateway_resource_id = _onboarding_gateway_id(self)
            onboarding = _foundry_onboarding(self)
            try:
                if import_models:
                    return onboarding.import_account(
                        gateway_resource_id=gateway_resource_id,
                        workspace_name=DEFAULT_WORKSPACE_NAME,
                        foundry_resource_id=foundry_resource_id,
                        provider_name=provider_name,
                    )
                return onboarding.create_provider(
                    gateway_resource_id=gateway_resource_id,
                    workspace_name=DEFAULT_WORKSPACE_NAME,
                    foundry_resource_id=foundry_resource_id,
                    provider_name=provider_name,
                    display_name=_arg_value(self.ctx.args.display_name),
                    description=_arg_value(self.ctx.args.description),
                )
            except OnboardingError as ex:
                raise InvalidArgumentValueError(str(ex)) from ex
        if import_models:
            raise InvalidArgumentValueError(
                "--import-models requires --foundry-resource-id or piped "
                "account input."
            )
        if not _arg_value(self.ctx.args.provider_name):
            raise InvalidArgumentValueError(
                "--name is required for low-level provider registration."
            )
        if not _arg_value(self.ctx.args.kind):
            raise InvalidArgumentValueError(
                "--kind is required for low-level provider registration."
            )
        self._execute_operations()
        return self._output()

    class AIGatewayModelProviderCreateOrUpdate(
        _SecretHttpOperationMixin,
        _GeneratedProviderCreate.AIGatewayModelProviderCreateOrUpdate,
    ):
        @property
        def content(self):
            try:
                body = serialize_model_provider_body(
                    _properties_patch(
                        self.ctx.args,
                        (
                            ("custom", "custom", _PROVIDER_CONFIG_FIELDS),
                            ("description", "description"),
                            ("display_name", "displayName"),
                            ("foundry", "foundry", _PROVIDER_CONFIG_FIELDS),
                            ("kind", "kind"),
                        ),
                    ),
                    api_version=LEGACY_SERVICE_API_VERSION,
                    is_patch=False,
                )
            except ValueError as ex:
                raise InvalidArgumentValueError(str(ex)) from ex
            return self.serialize_content(body)


@register_command("aigateway model-provider delete")
class ProviderDelete(_GeneratedProviderDelete):
    """Delete a model provider through the public model-provider group."""


@register_command("aigateway model-provider list")
class ProviderList(
    _GatewayIdListMixin,
    _PaginationTokenMixin,
    _SecretRedactionMixin,
    _GeneratedProviderList,
):
    """List model providers without returning secret material."""

    _args_schema = None

    class AIGatewayModelProviderList(
        _SecretHttpOperationMixin,
        _GeneratedProviderList.AIGatewayModelProviderList,
    ):
        pass


@register_command("aigateway model list")
class ModelList(_GatewayIdListMixin, _PaginationTokenMixin, _GeneratedModelList):
    """List models with server-side provider and page-safe kind filtering."""

    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        schema.gateway_name._required = False  # pylint: disable=protected-access
        schema.resource_group._required = False  # pylint: disable=protected-access
        schema.provider_name = AAZStrArg(
            options=["--model-provider", "--provider-name"],
            help=(
                "Only list models belonging to this provider. "
                "--provider-name is an alias for consistency with model "
                "resource commands."
            ),
            fmt=AAZStrArgFormat(
                pattern="^(?!\\.{1,2}$)[a-zA-Z0-9_.()-]+$",
                max_length=80,
                min_length=1,
            ),
        )
        schema.model_type = AAZStrArg(
            options=["--type"],
            help="Only list models with this provider kind.",
            enum={"Foundry": "Foundry", "Custom": "Custom"},
        )
        return schema

    def _execute_operations(self):
        self.pre_operations()
        if _arg_value(self.ctx.args.provider_name):
            self.AIGatewayModelListByProvider(ctx=self.ctx)()
        else:
            self.AIGatewayModelList(ctx=self.ctx)()
        self.post_operations()

    def _output(self, *args, **kwargs):
        result, next_link = super()._output(*args, **kwargs)
        model_type = _arg_value(self.ctx.args.model_type)
        if model_type:
            result = [
                model
                for model in result
                if str(
                    (model.get("properties") or {}).get("providerKind") or ""
                ).casefold()
                == model_type.casefold()
            ]
        return result, next_link

    class AIGatewayModelListByProvider(
        _GeneratedModelListByProvider.AIGatewayModelListByProvider
    ):
        pass


@register_command("aigateway model-provider show")
class ProviderShow(_SecretRedactionMixin, _GeneratedProviderShow):
    """Show a model provider without returning secret material."""

    class AIGatewayModelProviderGet(
        _SecretHttpOperationMixin,
        _GeneratedProviderShow.AIGatewayModelProviderGet,
    ):
        pass


@register_command("aigateway model-provider import")
class ProviderImport(_GeneratedProviderShow):
    """Bulk-import a Foundry account and all of its deployments.

    Creates or reuses one account-named Foundry provider, enables the gateway
    system-assigned managed identity, grants Cognitive Services OpenAI User at
    account scope, and registers every current deployment as a gateway model.
    Accepts piped JSON from 'az cognitiveservices account list' or
    'az cognitiveservices account show', for example:
    'az cognitiveservices account list -g my-rg | az aigateway
    model-provider import -g my-rg --gateway-name my-gateway'.
    """

    _args_schema = None
    _arguments_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        schema.provider_name._required = False  # pylint: disable=protected-access
        schema.foundry_resource_id = AAZStrArg(
            options=["--foundry-resource-id"],
            arg_group="Foundry onboarding",
            help=(
                "Resource ID of an existing Foundry AI Services or Azure "
                "OpenAI account. Bulk-imports every current deployment in "
                "that account as a model registration under one "
                "account-named provider. --name overrides the default "
                "account-named provider."
            ),
        )
        return schema

    def _handler(self, command_args):
        raw_foundry_resource_id = (
            command_args.get("foundry_resource_id", AAZUndefined)
            if isinstance(command_args, dict)
            else getattr(command_args, "foundry_resource_id", AAZUndefined)
        )
        _reject_empty_foundry_resource_id(raw_foundry_resource_id)
        foundry_resource_id = _arg_value(raw_foundry_resource_id)
        if (
            foundry_resource_id is not None
            and not str(foundry_resource_id).strip()
        ):
            raise InvalidArgumentValueError(
                "--foundry-resource-id cannot be empty."
            )
        AAZCommand._handler(self, command_args)
        foundry_resource_id = _arg_value(
            self.ctx.args.foundry_resource_id
        )
        if foundry_resource_id is not None and not foundry_resource_id.strip():
            raise InvalidArgumentValueError(
                "--foundry-resource-id cannot be empty."
            )
        provider_name = _arg_value(self.ctx.args.provider_name)
        pipe_candidate = (
            not foundry_resource_id
            and not provider_name
            and not sys.stdin.isatty()
        )
        piped_input = sys.stdin.read() if pipe_candidate else ""
        pipe_mode = bool(piped_input.strip())
        if pipe_mode:
            try:
                payload = json.loads(piped_input)
            except json.JSONDecodeError as ex:
                raise InvalidArgumentValueError(
                    f"Piped input must be valid JSON: {ex.msg}. "
                    "Pass '-o json' to the upstream command "
                    "(for example: az cognitiveservices account list ... -o json | "
                    "az aigateway model-provider import)."
                ) from ex
            try:
                resource_ids = parse_piped_foundry_accounts(payload)
            except OnboardingError as ex:
                raise InvalidArgumentValueError(str(ex)) from ex
            gateway_resource_id = _onboarding_gateway_id(self)
            onboarding = _foundry_onboarding(self)
            results = []
            for resource_id in resource_ids:
                try:
                    results.append(
                        onboarding.import_account(
                            gateway_resource_id=gateway_resource_id,
                            workspace_name=DEFAULT_WORKSPACE_NAME,
                            foundry_resource_id=resource_id,
                        )
                    )
                except OnboardingError as ex:
                    raise InvalidArgumentValueError(str(ex)) from ex
            return results
        if not foundry_resource_id:
            raise InvalidArgumentValueError(
                "--foundry-resource-id or piped account input is required."
            )
        gateway_resource_id = _onboarding_gateway_id(self)
        onboarding = _foundry_onboarding(self)
        try:
            return onboarding.import_account(
                gateway_resource_id=gateway_resource_id,
                workspace_name=DEFAULT_WORKSPACE_NAME,
                foundry_resource_id=foundry_resource_id,
                provider_name=provider_name,
            )
        except OnboardingError as ex:
            raise InvalidArgumentValueError(str(ex)) from ex


@register_command("aigateway model-provider sync")
class ProviderSync(_GeneratedProviderShow):
    """Reconcile a Foundry provider's models after an explicit preview/confirmation."""

    _args_schema = None
    _arguments_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        schema.create_default_aliases = AAZBoolArg(
            options=["--create-default-aliases"],
            help="Create missing 1:1 aliases for synced models (new-RP gateways only).",
        )
        schema.dry_run = AAZBoolArg(
            options=["--dry-run"],
            help="Show planned model creates/deletes and aliases without changing resources.",
        )
        schema.yes = AAZBoolArg(
            options=["--yes", "-y"],
            help="Confirm model reconciliation, including deletion of stale registrations.",
        )
        return schema

    def _handler(self, command_args):
        from ._rp import gateway_id, onboarding_request, resolve_api_version
        from ._sync import sync_provider

        AAZCommand._handler(self, command_args)
        root = _onboarding_gateway_id(self)
        api_version = (
            resolve_api_version(self.cli_ctx)
            if gateway_id(root)[1]
            else LEGACY_SERVICE_API_VERSION
        )
        try:
            return sync_provider(
                partial(onboarding_request, self, root), root,
                _arg_value(self.ctx.args.provider_name),
                _arg_enabled(self.ctx.args.create_default_aliases),
                _arg_enabled(self.ctx.args.dry_run), _arg_enabled(self.ctx.args.yes),
                user_confirmation,
                api_version=api_version,
            )
        except OnboardingError as ex:
            raise InvalidArgumentValueError(str(ex)) from ex


@register_command("aigateway model-provider update")
class ProviderUpdate(_SecretRedactionMixin, _GeneratedProviderUpdate):
    """Update a model provider through PATCH and redact its output."""

    AZ_SUPPORT_GENERIC_UPDATE = False
    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        schema.kind._registered = False  # pylint: disable=protected-access
        _replace_argument(schema, "custom", AAZFreeFormDictArg(
            options=["--custom"],
            arg_group="Properties",
            help=(
                "Custom provider settings. Accepts endpoint as a URL string "
                "or {'url': '...'}."
            ),
            nullable=True,
        ))
        _replace_argument(schema, "foundry", AAZFreeFormDictArg(
            options=["--foundry"],
            arg_group="Properties",
            help=(
                "Foundry provider settings. Accepts endpoint as a URL string "
                "or {'url': '...'}."
            ),
            nullable=True,
        ))
        schema.authentication = AAZFreeFormDictArg(
            options=["--authentication"],
            arg_group="Properties",
            help=(
                "GA provider authentication. Do not combine with nested "
                "authentication."
            ),
            nullable=True,
        )
        return schema

    def _execute_operations(self):
        self.pre_operations()
        self.AIGatewayModelProviderCreateOrUpdate(ctx=self.ctx)()
        self.post_operations()

    class AIGatewayModelProviderCreateOrUpdate(
        _SecretHttpOperationMixin,
        _GeneratedProviderUpdate.AIGatewayModelProviderCreateOrUpdate
    ):
        @property
        def method(self):
            return "PATCH"

        @property
        def content(self):
            return self.serialize_content(
                _properties_patch(
                    self.ctx.args,
                    (
                        ("custom", "custom", _PROVIDER_CONFIG_FIELDS),
                        ("description", "description"),
                        ("display_name", "displayName"),
                        ("foundry", "foundry", _PROVIDER_CONFIG_FIELDS),
                        ("authentication", "authentication"),
                    ),
                )
            )


@register_command("aigateway mcp create")
class McpCreate(_SecretRedactionMixin, _GeneratedMcpCreate):
    """Create a new MCP server registration without overwriting an existing one."""

    _args_schema = None

    class AIGatewayToolServerGet(
        _SecretHttpOperationMixin,
        _GeneratedMcpShow.AIGatewayToolServerGet,
    ):
        def on_200(self, session):
            del session
            name = _arg_value(self.ctx.args.tool_server_name)
            raise ResourceExistsError(
                f"An MCP registration named '{name}' already exists. Use "
                "'az aigateway mcp update' to change it, or choose another "
                "--name."
            )

        def on_error(self, response):
            if _is_missing_mcp_registration(response):
                return None
            return super().on_error(response)

    class AIGatewayToolServerCreateOrUpdate(
        _SecretHttpOperationMixin,
        _GeneratedMcpCreate.AIGatewayToolServerCreateOrUpdate,
    ):
        @property
        def content(self):
            content = super().content
            for arg_name, wire_name in (
                ("allow_list", "allowList"),
                ("blocked", "blocked"),
                ("versions", "versions"),
            ):
                value = _arg_value(getattr(self.ctx.args, arg_name, AAZUndefined))
                if value is not None:
                    content.setdefault("properties", {})[wire_name] = value
            raw_endpoints = _arg_value(getattr(self.ctx.args, "endpoints", AAZUndefined))
            wire_endpoints = (content.get("properties") or {}).get("endpoints")
            if isinstance(raw_endpoints, list) and isinstance(wire_endpoints, list):
                for raw_ep, wire_ep in zip(raw_endpoints, wire_endpoints):
                    if (
                        isinstance(raw_ep, dict)
                        and isinstance(wire_ep, dict)
                        and raw_ep.get("tools") is not None
                    ):
                        wire_ep["tools"] = raw_ep["tools"]
            return content

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        schema.tool_server_name._required = False  # pylint: disable=protected-access
        schema.if_match._registered = False  # pylint: disable=protected-access
        schema.endpoints._required = False  # pylint: disable=protected-access
        schema.type._enum = {"mcp": "mcp", "openApi": "openApi"}  # pylint: disable=protected-access
        schema.allow_list = AAZListArg(
            options=["--allow-list"],
            arg_group="Properties",
            help="Tool names or glob patterns explicitly allowed on this tool server.",
        )
        schema.allow_list.Element = AAZStrArg()
        schema.blocked = AAZListArg(
            options=["--blocked", "--block-list"],
            arg_group="Properties",
            help="Tool names or glob patterns explicitly blocked on this tool server.",
        )
        schema.blocked.Element = AAZStrArg()
        schema.versions = AAZListArg(
            options=["--versions"],
            arg_group="Properties",
            help="Supported protocol versions exposed by this tool server.",
        )
        schema.versions.Element = AAZStrArg()
        schema.endpoints.Element.id = AAZStrArg(
            options=["id"],
            help="Optional endpoint identifier.",
        )
        schema.endpoints.Element.mode = AAZStrArg(
            options=["mode"],
            enum={"failClosed": "failClosed", "failOpen": "failOpen"},
            help="Failure mode when this source is unavailable.",
        )
        schema.endpoints.Element.failure_mode = AAZStrArg(
            options=["failure-mode", "failureMode"],
            enum={"failClosed": "failClosed", "failOpen": "failOpen"},
            help="Failure mode when this source is unavailable.",
        )
        schema.endpoints.Element.authentication = AAZFreeFormDictArg(
            options=["authentication"],
            help="Authentication configuration for this source.",
        )
        schema.endpoints.Element.mcp.url._required = False  # pylint: disable=protected-access
        schema.endpoints.Element.mcp.endpoint = AAZFreeFormDictArg(
            options=["endpoint"],
            help="MCP endpoint URL wrapper object ({'url': '...'}).",
        )
        schema.endpoints.Element.tools = AAZListArg(
            options=["tools"],
            help="Upstream tool names or glob patterns to expose from this source.",
        )
        schema.endpoints.Element.tools.Element = AAZStrArg()
        _add_mcp_source_argument_schema(schema, require_source=False)
        base_fmt = schema._fmt  # pylint: disable=protected-access

        def _fmt_mcp_create(ctx, value):
            value = base_fmt(ctx, value)
            _normalize_mcp_create_endpoints(value)
            return value

        schema._fmt = _fmt_mcp_create  # pylint: disable=protected-access
        return _add_create_ids(schema)

    def _execute_operations(self):
        # This best-effort existence guard intentionally runs before endpoint
        # preparation so an existing name fails fast before sending a PUT.
        # APIM does not currently enforce If-None-Match on ToolServer PUT, so a
        # concurrent create can still race between this GET and the PUT.
        self.AIGatewayToolServerGet(ctx=self.ctx)()
        self.pre_operations()
        self.AIGatewayToolServerCreateOrUpdate(ctx=self.ctx)()
        self.post_operations()

    def pre_operations(self):
        _normalize_mcp_create_endpoints(self.ctx.args)
        return super().pre_operations()


_MCP_CREATE_SOURCE_ARGS = (
    "url",
    "transport",
    "mcp",
    "open_api",
    "kind",
    "namespace",
    "required",
    "credentials",
    "tools",
)


def _normalize_mcp_create_endpoints(args):
    has_endpoints = _argument_data(args.endpoints) != AAZUndefined
    has_source_args = any(
        _argument_data(getattr(args, name, AAZUndefined)) != AAZUndefined
        for name in _MCP_CREATE_SOURCE_ARGS
    )
    failure_mode = _arg_value(
        getattr(args, "failure_mode", AAZUndefined)
    )
    required = _arg_value(getattr(args, "required", AAZUndefined))
    if has_endpoints and failure_mode is not None:
        raise InvalidArgumentValueError(
            "--failure-mode is supported only with the single-source flags, "
            "not --endpoints."
        )
    required_mode = (
        "failClosed"
        if required is True
        else ("failOpen" if required is False else None)
    )
    if (
        failure_mode is not None
        and required_mode is not None
        and failure_mode != required_mode
    ):
        raise InvalidArgumentValueError(
            "--failure-mode conflicts with --required. Use failClosed with "
            "--required true or failOpen with --required false."
        )
    if has_endpoints and has_source_args:
        raise InvalidArgumentValueError(
            "Specify either --endpoints or single-source flags (--url, --mcp, --open-api), not both."
        )
    if not has_endpoints:
        if not has_source_args:
            raise InvalidArgumentValueError(
                "Missing required field: --endpoints (or --url, --mcp, or --open-api)."
            )
        endpoint = _mcp_source_fields(
            args,
            default_namespace=_arg_value(args.tool_server_name),
        )
        if failure_mode is not None:
            endpoint["mode"] = failure_mode
            endpoint["required"] = failure_mode == "failClosed"
        args.endpoints = [endpoint]
        args.failure_mode = AAZUndefined
        for name in _MCP_CREATE_SOURCE_ARGS:
            setattr(args, name, AAZUndefined)
    elif not _arg_value(args.endpoints):
        raise InvalidArgumentValueError("Specify --endpoints.")
    for endpoint in _arg_value(args.endpoints) or []:
        if isinstance(endpoint, dict):
            if endpoint.get("kind") == "mcp":
                mcp_cfg = endpoint.get("mcp")
                endpoint_obj = mcp_cfg.get("endpoint") if isinstance(mcp_cfg, dict) else None
                has_url = bool(
                    isinstance(mcp_cfg, dict)
                    and (
                        mcp_cfg.get("url")
                        or (isinstance(endpoint_obj, dict) and endpoint_obj.get("url"))
                        or (isinstance(endpoint_obj, str) and endpoint_obj.strip())
                    )
                )
                if not has_url:
                    raise InvalidArgumentValueError(
                        "Missing required field: --endpoints[].mcp.url."
                    )
            credentials = endpoint.get("credentials")
            if isinstance(credentials, dict):
                _validate_mcp_oauth2(
                    credentials.get("oauth2"),
                    label="--endpoints.credentials.oauth2",
                )
            authentication = endpoint.get("authentication")
            if isinstance(authentication, dict):
                _validate_mcp_oauth2(
                    authentication.get("oauth2"),
                    label="--endpoints.authentication.oauth2",
                )


@register_command("aigateway mcp list")
class McpList(
    _GatewayIdListMixin,
    _PaginationTokenMixin,
    _SecretRedactionMixin,
    _GeneratedMcpList,
):
    """List MCP servers without returning secret material."""

    _args_schema = None

    class AIGatewayToolServerList(
        _SecretHttpOperationMixin,
        _GeneratedMcpList.AIGatewayToolServerList,
    ):
        pass


@register_command("aigateway mcp show")
class McpShow(_SecretRedactionMixin, _GeneratedMcpShow):
    """Show an MCP server without returning secret material."""

    class AIGatewayToolServerGet(
        _SecretHttpOperationMixin,
        _GeneratedMcpShow.AIGatewayToolServerGet,
    ):
        pass

    def _output(self, *args, **kwargs):
        result = super()._output(*args, **kwargs)
        properties = result.get("properties") if isinstance(result, dict) else None
        if isinstance(properties, dict):
            policies = properties.get("policies")
            if policies is None:
                properties["policies"] = []
            elif not isinstance(policies, list):
                raise AzureResponseError(
                    "The MCP server policies value is not an array."
                )
        return result


@register_command("aigateway mcp authorize")
class McpAuthorize(_GeneratedMcpOAuthGetLoginLink):
    """Start OAuth authorization for a persisted MCP endpoint."""

    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        schema.endpoint_id._required = False  # pylint: disable=protected-access
        return schema

    class AIGatewayToolServerGetOAuthLoginLinks(
        _SecretHttpOperationMixin,
        _GeneratedMcpOAuthGetLoginLink.AIGatewayToolServerGetOAuthLoginLinks,
    ):
        @property
        def url_parameters(self):
            if _arg_value(self.ctx.args.endpoint_id) is None:
                raise InvalidArgumentValueError(
                    "--endpoint-id is required for legacy Microsoft.ApiManagement/service gateways."
                )
            return super().url_parameters


@register_command_group(
    "aigateway mcp oauth",
    hide=True,
    redirect="aigateway mcp authorize",
)
class _McpOAuthCommandGroup(AAZCommandGroup):  # pylint: disable=too-few-public-methods
    """Deprecated alias group for az aigateway mcp authorize."""


@register_command(
    "aigateway mcp oauth get-login-link",
    hide=True,
    redirect="aigateway mcp authorize",
)
class McpOAuthGetLoginLink(McpAuthorize):
    """Get an OAuth login link without writing it to HTTP trace logs."""


@register_command("aigateway mcp update")
class McpUpdate(_SecretRedactionMixin, _GeneratedMcpUpdate):
    """Update an MCP server through PATCH and redact its output."""

    AZ_SUPPORT_GENERIC_UPDATE = False
    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        schema.if_match._registered = False  # pylint: disable=protected-access
        schema.failure_mode._registered = False  # pylint: disable=protected-access
        schema.access_state = AAZStrArg(
            options=["--access-state"],
            arg_group="Properties",
            help="MCP server access state.",
            enum={"Active": "Active", "Blocked": "Blocked"},
        )
        schema.replace_policies = AAZBoolArg(
            options=["--replace-policies"],
            arg_group="Properties",
            help=(
                "Replace the complete MCP policy array instead of merging "
                "matching type/id policies. Requires --policies."
            ),
        )
        schema.type._enum = {"mcp": "mcp", "openApi": "openApi"}  # pylint: disable=protected-access
        schema.allow_list = AAZListArg(
            options=["--allow-list"],
            arg_group="Properties",
            help=(
                "Tool names or glob patterns explicitly allowed on this tool server. "
                "Pass null (--allow-list null) to clear the allow-list and expose all tools."
            ),
            nullable=True,
        )
        schema.endpoints.Element.backend_authentication = AAZFreeFormDictArg(
            options=["backend-authentication", "backendAuthentication"],
            help="Backend authentication configuration for this source.",
            nullable=True,
        )
        schema.allow_list.Element = AAZStrArg(nullable=True)
        schema.blocked = AAZListArg(
            options=["--blocked", "--block-list"],
            arg_group="Properties",
            help=(
                "Tool names or glob patterns explicitly blocked on this tool server. "
                "Pass '[]' or null to clear the block-list."
            ),
            nullable=True,
        )
        schema.blocked.Element = AAZStrArg(nullable=True)
        schema.versions = AAZListArg(
            options=["--versions"],
            arg_group="Properties",
            help="Supported protocol versions exposed by this tool server.",
        )
        schema.versions.Element = AAZStrArg()
        schema.endpoints.Element.mode = AAZStrArg(
            options=["mode"],
            enum={"failClosed": "failClosed", "failOpen": "failOpen"},
            help="Failure mode when this source is unavailable.",
            nullable=True,
        )
        schema.endpoints.Element.failure_mode = AAZStrArg(
            options=["failure-mode", "failureMode"],
            enum={"failClosed": "failClosed", "failOpen": "failOpen"},
            help="Failure mode when this source is unavailable.",
            nullable=True,
        )
        schema.endpoints.Element.authentication = AAZFreeFormDictArg(
            options=["authentication"],
            help="Authentication configuration for this source.",
            nullable=True,
        )
        schema.endpoints.Element.id = AAZStrArg(
            options=["id"],
            help="Server-assigned ID of an existing source.",
        )
        schema.endpoints.Element.mcp.endpoint = AAZFreeFormDictArg(
            options=["endpoint"],
            help="MCP endpoint URL wrapper object ({'url': '...'}).",
            nullable=True,
        )
        schema.endpoints.Element.tools = AAZListArg(
            options=["tools"],
            help="Upstream tool names or glob patterns to expose from this source.",
            nullable=True,
        )
        schema.endpoints.Element.tools.Element = AAZStrArg(nullable=True)
        return schema

    def _execute_operations(self):
        self.pre_operations()
        self.AIGatewayToolServerGet(ctx=self.ctx)()
        self.ctx.mcp_patch_etag = _current_mcp_etag(
            self.ctx,
            self.ctx.vars.instance,
        )
        endpoints = _argument_data(self.ctx.args.endpoints)
        self.ctx.mcp_patch_endpoints = AAZUndefined
        supplied_policies = _argument_data(self.ctx.args.policies)
        replace_policies = _arg_enabled(
            getattr(
                self.ctx.args,
                "replace_policies",
                AAZUndefined,
            )
        )
        self.ctx.mcp_patch_policies = AAZUndefined
        if replace_policies and supplied_policies == AAZUndefined:
            raise InvalidArgumentValueError(
                "--replace-policies requires --policies."
            )
        if supplied_policies != AAZUndefined:
            current_policies = _argument_data(
                self.ctx.vars.instance.properties.policies
            )
            if current_policies in (AAZUndefined, None):
                current_policies = []
            try:
                self.ctx.mcp_patch_policies = (
                    replace_policy_array(supplied_policies)
                    if replace_policies
                    else merge_policy_array(
                        current_policies,
                        supplied_policies,
                    )
                )
            except ValueError as ex:
                raise InvalidArgumentValueError(str(ex)) from ex
        if endpoints != AAZUndefined:
            endpoints = _wire_object(endpoints, _MCP_ENDPOINT_FIELDS)
            if any(isinstance(item, dict) and "backendAuthentication" in item for item in endpoints or []):
                raise InvalidArgumentValueError("backendAuthentication requires the GA gateway API.")
            self.AIGatewayToolServerListSecrets(ctx=self.ctx)()
            _require_matching_mcp_secret_etag(
                self.ctx,
                self.ctx.mcp_patch_etag,
            )
            self.ctx.mcp_patch_endpoints = _preserve_endpoint_secrets(
                endpoints,
                _mcp_endpoint_secret_fragments(self.ctx),
                _argument_data(self.ctx.vars.instance.properties.endpoints) or [],
            )
            for ep in self.ctx.mcp_patch_endpoints or []:
                if isinstance(ep, dict):
                    creds = ep.get("credentials")
                    if isinstance(creds, dict):
                        _validate_mcp_oauth2(
                            creds.get("oauth2"),
                            label="--endpoints.credentials.oauth2",
                        )
        self.AIGatewayToolServerCreateOrUpdate(ctx=self.ctx)()
        self.post_operations()

    AIGatewayToolServerGet = _McpToolServerGetOperation
    AIGatewayToolServerListSecrets = _McpToolServerListSecretsOperation

    class AIGatewayToolServerCreateOrUpdate(
        _SecretHttpOperationMixin,
        _GeneratedMcpUpdate.AIGatewayToolServerCreateOrUpdate
    ):
        @property
        def method(self):
            return "PATCH"

        @property
        def header_parameters(self):
            parameters = dict(super().header_parameters)
            parameters.update(
                self.serialize_header_param(
                    "If-Match",
                    _require_mcp_etag(self.ctx.mcp_patch_etag),
                )
            )
            return parameters

        @property
        def content(self):
            body = _properties_patch(
                self.ctx.args,
                (
                    ("access_state", "accessState"),
                    ("allow_list", "allowList"),
                    ("blocked", "blocked"),
                    ("description", "description"),
                    ("display_name", "displayName"),
                    ("failure_mode", "failureMode"),
                    ("type", "type"),
                    ("versions", "versions"),
                ),
            )
            mcp_patch_policies = getattr(
                self.ctx,
                "mcp_patch_policies",
                AAZUndefined,
            )
            if mcp_patch_policies != AAZUndefined:
                body["properties"]["policies"] = (
                    mcp_patch_policies
                )
            if self.ctx.mcp_patch_endpoints != AAZUndefined:
                body["properties"]["endpoints"] = (
                    self.ctx.mcp_patch_endpoints
                )
            return self.serialize_content(body)


@register_command_group("aigateway network")
class _NetworkCommandGroup(AAZCommandGroup):  # pylint: disable=too-few-public-methods
    """Configure gateway networking and manage private endpoint connections."""


@register_command_group("aigateway network private-link-resource")
class _PrivateLinkResourceCommandGroup(AAZCommandGroup):  # pylint: disable=too-few-public-methods
    """Inspect private link metadata for an Azure AI Gateway."""


@register_command("aigateway network private-link-resource list")
class PrivateLinkResourceList(_GatewayIdListMixin, _PaginationTokenMixin, AAZCommand):
    """List private link resources and required DNS zones."""

    AZ_SUPPORT_PAGINATION = True
    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = cls._args_schema = super()._build_arguments_schema(*args, **kwargs)
        schema.gateway_name = AAZStrArg(
            options=["--gateway-name"],
            configured_default="aigateway",
            help="Name of the parent AI Gateway.",
        )
        schema.resource_group = AAZResourceGroupNameArg()
        return schema


_NETWORK_PROPERTY_DEFAULTS = {
    "publicNetworkAccess": "Enabled",
    "virtualNetworkType": "None",
}


@register_command("aigateway network show")
class NetworkShow(_GeneratedShow):
    """Show the public network access and outbound VNet integration of an Azure AI Gateway."""

    def _output(self, *args, **kwargs):
        properties = _argument_data(self.ctx.vars.instance.properties) or {}
        return {
            "publicNetworkAccess": properties.get(
                "publicNetworkAccess",
                _NETWORK_PROPERTY_DEFAULTS["publicNetworkAccess"],
            ),
            "virtualNetworkType": properties.get(
                "virtualNetworkType",
                _NETWORK_PROPERTY_DEFAULTS["virtualNetworkType"],
            ),
            "virtualNetworkConfiguration": properties.get(
                "virtualNetworkConfiguration"
            ),
            "provisioningState": properties.get("provisioningState"),
        }


def _network_patch_properties(args):
    """Build the properties.* PATCH body for `aigateway network update`.

    Each of --public-network-access, --subnet, and --disable-vnet-integration
    is independent: only the properties the caller actually asked to change
    are included, so an unrelated existing configuration (including a
    service-managed `virtualNetworkType: Internal`) is never touched.
    --subnet and --disable-vnet-integration are mutually exclusive; at least
    one of the three arguments is required.
    """
    subnet = _arg_value(args.subnet)
    disable_vnet_integration = _arg_enabled(args.disable_vnet_integration)
    if subnet and disable_vnet_integration:
        raise InvalidArgumentValueError(
            "--subnet and --disable-vnet-integration cannot be used together."
        )

    properties = {}
    public_network_access = _arg_value(args.public_network_access)
    if public_network_access is not None:
        properties["publicNetworkAccess"] = public_network_access
    if subnet:
        # Verified against a live service: this SKU's outbound VNet
        # integration requires virtualNetworkType 'External' together with
        # the delegated subnet. Sending 'None' with a subnet is accepted by
        # ARM but silently drops the configuration, so 'External' is always
        # paired with a subnet and 'None' is only ever written to disable.
        properties["virtualNetworkType"] = "External"
        properties["virtualNetworkConfiguration"] = {
            "subnetResourceId": subnet,
        }
    elif disable_vnet_integration:
        properties["virtualNetworkType"] = "None"
        properties["virtualNetworkConfiguration"] = None

    if not properties:
        raise InvalidArgumentValueError(
            "Specify --public-network-access, --subnet, or "
            "--disable-vnet-integration."
        )
    return properties


@register_command("aigateway network update")
class NetworkUpdate(_GeneratedUpdate):
    """Update the public network access and outbound VNet integration of an Azure AI Gateway."""

    AZ_SUPPORT_GENERIC_UPDATE = False
    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        for name in (
            "location",
            "publisher_email",
            "publisher_name",
            "sku",
            "tags",
        ):
            argument = getattr(schema, name, None)
            if argument is not None:
                argument._registered = False  # pylint: disable=protected-access
                argument._required = False  # pylint: disable=protected-access
        schema.public_network_access = AAZStrArg(
            options=["--public-network-access"],
            arg_group="Networking",
            help=(
                "Whether public network access is allowed for the gateway. "
                "If Disabled, private endpoints are the exclusive access "
                "method."
            ),
            enum={"Enabled": "Enabled", "Disabled": "Disabled"},
        )
        schema.subnet = AAZStrArg(
            options=["--subnet"],
            arg_group="Networking",
            help=(
                "Full resource ID of the delegated integration subnet. "
                "Enables outbound VNet integration to reach private "
                "backends. Create the subnet with az network vnet subnet "
                "create; this extension does not create it."
            ),
        )
        schema.disable_vnet_integration = AAZBoolArg(
            options=["--disable-vnet", "--disable-vnet-integration"],
            arg_group="Networking",
            help=(
                "Disable outbound VNet integration and clear the "
                "configured subnet. Cannot be combined with --subnet."
            ),
        )
        return schema

    def _execute_operations(self):
        self.pre_operations()
        yield self.AIGatewayCreateOrUpdate(ctx=self.ctx)()
        self.post_operations()

    class AIGatewayCreateOrUpdate(
        _GeneratedUpdate.AIGatewayCreateOrUpdate,
    ):
        @property
        def method(self):
            return "PATCH"

        @property
        def content(self):
            return self.serialize_content(
                {"properties": _network_patch_properties(self.ctx.args)}
            )


class _PrivateEndpointConnectionSetStatus(
    _GeneratedPrivateEndpointConnectionCreate
):
    """Shared base for approve/reject with the required connection resource ID.

    APIM requires the top-level service-side connection resource ID together
    with privateLinkServiceConnectionState. The CLI derives that ID from the
    normal scope arguments instead of exposing a redundant --id argument. The
    backing Microsoft.Network private endpoint is a separate resource created
    with az network private-endpoint and is never touched here.
    """

    AZ_NAME = None
    _args_schema = None
    _STATUS = None
    _DEFAULT_DESCRIPTION = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        connection_state = getattr(
            schema, "private_link_service_connection_state", None
        )
        if connection_state is not None:
            connection_state._registered = False  # pylint: disable=protected-access
            connection_state._required = False  # pylint: disable=protected-access
        resource_id = getattr(schema, "id", None)
        if resource_id is not None:
            resource_id._registered = False  # pylint: disable=protected-access
            resource_id._required = False  # pylint: disable=protected-access
        if hasattr(schema, "gateway_name"):
            schema.gateway_name._id_part = "name"  # pylint: disable=protected-access
        if hasattr(schema, "connection_name"):
            schema.connection_name._id_part = "child_name_1"  # pylint: disable=protected-access
            schema.connection_name._fmt = AAZStrArgFormat(max_length=2048)  # pylint: disable=protected-access
            schema.connection_name._help = {  # pylint: disable=protected-access
                "short-summary": (
                    "Service connection name, backing private endpoint name, "
                    "or full backing private endpoint ARM ID."
                )
            }
        schema.description = AAZStrArg(
            options=["--description"],
            help="Free-text reason recorded on the connection state.",
        )
        return _add_gateway_id_selector(schema)

    def pre_operations(self):
        description = (
            _arg_value(self.ctx.args.description)
            or self._DEFAULT_DESCRIPTION
        )
        self.ctx.args.private_link_service_connection_state = {
            "status": self._STATUS,
            "description": description,
        }
        self.ctx.args.id = (
            f"/subscriptions/{self.ctx.subscription_id}"
            f"/resourceGroups/{_arg_value(self.ctx.args.resource_group)}"
            "/providers/Microsoft.ApiManagement/service/"
            f"{_arg_value(self.ctx.args.gateway_name)}"
            "/privateEndpointConnections/"
            f"{_arg_value(self.ctx.args.connection_name)}"
        )
        return super().pre_operations()


@register_command("aigateway network private-endpoint-connection list")
class PrivateEndpointConnectionList(
    _GatewayIdListMixin,
    _PaginationTokenMixin,
    _GeneratedPrivateEndpointConnectionList,
):
    """List the private endpoint connections on an Azure AI Gateway."""

    _args_schema = None


@register_command("aigateway network private-endpoint-connection show")
class PrivateEndpointConnectionShow(_GeneratedPrivateEndpointConnectionShow):
    """Show a connection by service name or backing private endpoint."""

    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        schema = super()._build_arguments_schema(*args, **kwargs)
        schema.connection_name._fmt = AAZStrArgFormat(max_length=2048)  # pylint: disable=protected-access
        return _add_gateway_id_selector(schema)


@register_command(
    "aigateway network private-endpoint-connection delete",
    confirmation="Are you sure you want to perform this operation?",
)
class PrivateEndpointConnectionDelete(_GeneratedPrivateEndpointConnectionDelete):
    """Delete a connection by service name or backing private endpoint."""

    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        schema = super()._build_arguments_schema(*args, **kwargs)
        schema.connection_name._fmt = AAZStrArgFormat(max_length=2048)  # pylint: disable=protected-access
        return _add_gateway_id_selector(schema)


@register_command("aigateway network private-endpoint-connection approve")
class PrivateEndpointConnectionApprove(_PrivateEndpointConnectionSetStatus):
    """Approve a private endpoint connection to an Azure AI Gateway."""

    _args_schema = None
    _STATUS = "Approved"
    _DEFAULT_DESCRIPTION = "Approved"


@register_command("aigateway network private-endpoint-connection reject")
class PrivateEndpointConnectionReject(_PrivateEndpointConnectionSetStatus):
    """Reject a private endpoint connection to an Azure AI Gateway."""

    _args_schema = None
    _STATUS = "Rejected"
    _DEFAULT_DESCRIPTION = "Rejected"


class _NewRootWaitMixin:  # pylint: disable=too-few-public-methods
    def __call__(self, command_args):
        from ._rp import wait_for_new_root

        if wait_for_new_root(self, command_args):
            return None
        return super().__call__(command_args)


@register_command("aigateway network wait")
class NetworkWait(_NewRootWaitMixin, _GeneratedWait):
    """Place the CLI in a waiting state until a gateway network condition is met."""

    _args_schema = None


@register_command("aigateway wait")
class Wait(NetworkWait):
    """Wait for a gateway condition without changing its resource family."""

    _args_schema = None


@register_command("aigateway identity wait")
class IdentityWait(_NewRootWaitMixin, _GeneratedIdentityWait):
    """Wait for a gateway identity condition on the selected family."""

    _args_schema = None


@register_command("aigateway network private-endpoint-connection wait")
class PrivateEndpointConnectionWait(
    _NewRootWaitMixin,
    AAZWaitCommand,
    _GeneratedPrivateEndpointConnectionShow,
):
    """Place the CLI in a waiting state until a connection condition is met."""

    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        schema = super()._build_arguments_schema(*args, **kwargs)
        schema.connection_name._fmt = AAZStrArgFormat(max_length=2048)  # pylint: disable=protected-access
        return _add_gateway_id_selector(schema)


# `aigateway mcp source` manages individual entries of the inline
# properties.endpoints array (each entry is one backend MCP, HTTP, or
# OpenAPI source the gateway ToolServer aggregates) without repeating or
# blind-replacing the rest of that array the way `mcp update --endpoints`
# does. Every mutation GETs the tool server, reads its ETag from the GET
# body or response header, computes the new sources value locally, and
# PATCHes only properties.endpoints. AIGatewayToolServer_Update (PATCH)
# now declares If-Match/412 in the focused Swagger, matching
# AIGatewayModel_Update; live enforcement of a stale If-Match on this
# PATCH route is still pending validation. See docs/source-code.md and
# docs/testing.md "Pending live validation".
_MCP_SOURCE_KINDS = {value: value for value in ("http", "mcp", "openApi")}
_MCP_SOURCE_MCP_TRANSPORTS = {
    value: value for value in ("sse", "streamableHttp")
}
_MCP_SOURCE_OPENAPI_SPEC_SOURCE_TYPES = {
    value: value for value in ("inline", "url")
}
_MCP_SOURCE_CREDENTIAL_TYPES = {
    value: value for value in ("header", "managedIdentity", "none", "oauth2")
}
_MCP_SOURCE_OAUTH2_GRANT_TYPES = {
    value: value
    for value in ("authorizationCode", "clientCredentials", "tokenExchange")
}
_MANAGED_IDENTITY_CLIENT_ID_HELP = (
    "Client ID of a user-assigned managed identity. Omit to use the "
    "gateway system-assigned identity."
)


def _add_mcp_source_argument_schema(schema, require_source=True):
    """Attach one backend MCP source's fields to `schema`.

    Mirrors the confirmed source shape from `mcp create`/`mcp update`'s
    single --endpoints list element: kind, namespace, required, mcp,
    open_api, and credentials (header, managedIdentity, oauth2, or none),
    plus --url / --transport shorthand flags for MCP sources.
    Exposing the same fields as named top-level arguments, instead of one
    --endpoints list element, lets `mcp create` and `mcp source add`
    configure one source without writing raw --endpoints JSON.
    """
    schema.kind = AAZStrArg(
        options=["--kind"],
        arg_group="Source",
        required=require_source,
        enum=_MCP_SOURCE_KINDS,
        help="Backend source kind.",
    )
    schema.namespace = AAZStrArg(
        options=["--namespace"],
        arg_group="Source",
        required=require_source,
        fmt=AAZStrArgFormat(min_length=1),
        help=(
            "Unique source identifier. Target it later with "
            "'mcp source remove --namespace'."
        ),
    )
    schema.url = AAZStrArg(
        options=["--url"],
        arg_group="Source",
        help="Absolute URL of the backend MCP server (shorthand for --mcp url=... when kind is mcp).",
    )
    schema.transport = AAZStrArg(
        options=["--transport"],
        arg_group="Source",
        enum=_MCP_SOURCE_MCP_TRANSPORTS,
        help="MCP transport protocol when --url is used. Defaults to streamableHttp.",
    )
    schema.required = AAZBoolArg(
        options=["--required"],
        arg_group="Source",
        help=(
            "Whether the gateway must reach this source to serve tools. "
            "Defaults to false."
        ),
    )
    schema.tools = AAZListArg(
        options=["--tools"],
        arg_group="Source",
        help="Upstream tool names or glob patterns to expose from this source.",
    )
    schema.tools.Element = AAZStrArg()
    schema.mcp = AAZObjectArg(
        options=["--mcp"],
        arg_group="Source",
        help=(
            'MCP endpoint for kind mcp, for example {"url":"...",'
            '"transport":"streamableHttp"}.'
        ),
    )
    mcp = schema.mcp
    mcp.transport = AAZStrArg(
        options=["transport"],
        default="streamableHttp",
        enum=_MCP_SOURCE_MCP_TRANSPORTS,
        help="MCP transport protocol.",
    )
    mcp.url = AAZStrArg(
        options=["url"],
        required=True,
        help="Absolute URL of the backend MCP server.",
    )
    schema.open_api = AAZObjectArg(
        options=["--open-api"],
        arg_group="Source",
        help="OpenAPI endpoint for kind openApi.",
    )
    open_api = schema.open_api
    open_api.spec_source = AAZObjectArg(
        options=["spec-source"],
        required=True,
        help="Source of the OpenAPI specification.",
    )
    spec_source = open_api.spec_source
    spec_source.content_base64 = AAZStrArg(
        options=["content-base64"],
        help="Base64-encoded OpenAPI document. Used when type is inline.",
    )
    spec_source.type = AAZStrArg(
        options=["type"],
        required=True,
        enum=_MCP_SOURCE_OPENAPI_SPEC_SOURCE_TYPES,
        help="How the OpenAPI specification is supplied.",
    )
    spec_source.url = AAZStrArg(
        options=["url"],
        help="Absolute URL of the OpenAPI document. Used when type is url.",
    )
    schema.credentials = AAZObjectArg(
        options=["--credentials"],
        arg_group="Source",
        help=(
            'Source authentication, for example '
            '{"type":"header","headers":{"X-Api-Key":["${API_KEY}"]}}.'
        ),
    )
    credentials = schema.credentials
    credentials.type = AAZStrArg(
        options=["type"],
        required=True,
        enum=_MCP_SOURCE_CREDENTIAL_TYPES,
        help="Authentication type used for this source.",
    )
    credentials.headers = AAZDictArg(
        options=["headers"],
        help=(
            "Static request headers sent to the source. Used when type is "
            "header. Supply secret values from an environment variable."
        ),
    )
    headers = credentials.headers
    headers.Element = AAZListArg()
    headers.Element.Element = AAZStrArg()
    credentials.managed_identity = AAZObjectArg(
        options=["managed-identity"],
        help=(
            "Managed identity settings. Used when type is managedIdentity."
        ),
    )
    managed_identity = credentials.managed_identity
    managed_identity.client_id = AAZUuidArg(
        options=["client-id"],
        help=_MANAGED_IDENTITY_CLIENT_ID_HELP,
    )
    managed_identity.resource = AAZStrArg(
        options=["resource"],
        help="Token audience requested for the managed identity.",
    )
    credentials.oauth2 = AAZObjectArg(
        options=["oauth2"],
        help="OAuth 2.0 settings. Used when type is oauth2.",
    )
    oauth2 = credentials.oauth2
    oauth2.authorization_url = AAZStrArg(
        options=["authorization-url"],
        help="OAuth 2.0 authorization endpoint URL (required when grantType is authorizationCode).",
    )
    oauth2.client_id = AAZStrArg(
        options=["client-id"],
        help="OAuth 2.0 client ID registered with the identity provider.",
    )
    oauth2.client_secret = AAZStrArg(
        options=["client-secret"],
        help=(
            "OAuth 2.0 client secret. Supply it from an environment "
            "variable so the secret stays out of shell history."
        ),
    )
    oauth2.grant_type = AAZStrArg(
        options=["grant-type"],
        required=True,
        enum=_MCP_SOURCE_OAUTH2_GRANT_TYPES,
        help="OAuth 2.0 grant type.",
    )
    oauth2.scopes = AAZListArg(
        options=["scopes"],
        help="OAuth 2.0 scopes requested for this source.",
    )
    oauth2.scopes.Element = AAZStrArg()
    oauth2.token_exchange = AAZFreeFormDictArg(
        options=["token-exchange", "tokenExchange"],
        help="Token exchange configuration (required when grantType is tokenExchange).",
    )
    oauth2.token_url = AAZStrArg(
        options=["token-url"],
        help="OAuth 2.0 token endpoint URL (required for authorizationCode and clientCredentials).",
    )
    return schema


def _mcp_source_fields(args, default_namespace=None):
    """Build one source's argument-shape dict from flat or object source flags."""
    fields = {}
    for name in (
        "kind", "namespace", "required", "tools", "credentials", "mcp", "open_api",
    ):
        value = _arg_value(getattr(args, name, AAZUndefined))
        if value is not None:
            fields[name] = value
    if "namespace" not in fields and default_namespace:
        fields["namespace"] = default_namespace
    url = _arg_value(getattr(args, "url", AAZUndefined))
    transport = _arg_value(getattr(args, "transport", AAZUndefined))
    if url is not None or transport is not None:
        kind = fields.get("kind") or "mcp"
        if kind != "mcp":
            raise InvalidArgumentValueError(
                "--url and --transport are supported only when --kind is mcp."
            )
        fields["kind"] = "mcp"
        mcp = dict(fields.get("mcp")) if isinstance(fields.get("mcp"), dict) else {}
        if url is not None:
            mcp["url"] = url
        if transport is not None:
            mcp["transport"] = transport
        else:
            mcp.setdefault("transport", "streamableHttp")
        if not mcp.get("url"):
            raise InvalidArgumentValueError(
                "Specify --url or --mcp with url for an MCP source."
            )
        fields["mcp"] = mcp
    elif "kind" not in fields:
        fields["kind"] = (
            "openApi"
            if "open_api" in fields and "mcp" not in fields
            else "mcp"
        )
    if "namespace" not in fields:
        raise InvalidArgumentValueError("Specify --namespace for the MCP source.")
    credentials = fields.get("credentials")
    if isinstance(credentials, dict):
        _validate_mcp_oauth2(
            credentials.get("oauth2"),
            label="--credentials.oauth2",
        )
    return fields


def _mcp_source_payload(args, default_namespace=None):
    """Build one source's wire-format dict from `mcp source add` args."""
    return _wire_object(
        _mcp_source_fields(args, default_namespace=default_namespace),
        _MCP_ENDPOINT_FIELDS,
    )


def _require_source_etag(value):
    return _require_mcp_etag(value)


@register_command_group("aigateway mcp source")
class _McpSourceCommandGroup(AAZCommandGroup):  # pylint: disable=too-few-public-methods
    """Manage individual backend MCP sources on an MCP server registration."""


# Property arguments the generated MCP Update command exposes that the
# source commands do not use. They stay hidden so `--help` only shows
# source-relevant arguments; low-level property or bulk --endpoints edits
# remain on `mcp update`.
_MCP_UPDATE_PROPERTY_ARGUMENTS = (
    "description",
    "display_name",
    "endpoints",
    "failure_mode",
    "if_match",
    "policies",
    "type",
)


class _McpSourceWriteCommand(_GeneratedMcpUpdate):
    """Shared secret- and ETag-safe read, compute, PATCH source mutations.

    Every command in this family performs GET, computes the desired source
    array, reads secret fragments with the same ETag, and PATCHes only
    properties.endpoints with If-Match set to that ETag. This preserves order,
    unrelated fields, unknown source kinds, and omitted secrets without
    resurrecting a removed source.

    The focused Swagger's AIGatewayToolServer_Update (PATCH) operation now
    declares an If-Match parameter and a 412 response, matching
    AIGatewayModel_Update and the sibling AIGatewayToolServer_CreateOrUpdate
    (PUT) operation. This class sends If-Match and fails closed with
    AzureResponseError when GET returns no ETag, but a live-canary run has
    not yet confirmed the service rejects a stale If-Match on this specific
    PATCH route; see docs/source-code.md and docs/testing.md "Pending live
    validation".
    """

    # _GeneratedMcpUpdate carries AZ_NAME "aigateway mcp update" from its
    # own @register_command. Reset it here so commands.py never treats
    # this abstract base as a registrable recipe and overwrites the real
    # McpUpdate registration; only the concrete subclasses below use
    # @register_command with their own name.
    AZ_NAME = None
    AZ_SUPPORT_GENERIC_UPDATE = False
    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        for name in _MCP_UPDATE_PROPERTY_ARGUMENTS:
            argument = getattr(schema, name, None)
            if argument is not None:
                argument._registered = False  # pylint: disable=protected-access
                argument._required = False  # pylint: disable=protected-access
        return schema

    def _source_updates(self, current_sources):
        """Return this command's desired new properties.endpoints value.

        Subclasses raise InvalidArgumentValueError here, after GET, once
        current_sources makes the check possible (a duplicate namespace
        for `add`, or a missing/last namespace for `remove`).
        """
        raise NotImplementedError

    AIGatewayToolServerGet = _McpToolServerGetOperation
    AIGatewayToolServerListSecrets = _McpToolServerListSecretsOperation

    def _execute_operations(self):
        self.pre_operations()
        self.AIGatewayToolServerGet(ctx=self.ctx)()
        instance = self.ctx.vars.instance
        self.ctx.source_patch_etag = _current_mcp_etag(
            self.ctx,
            instance,
        )
        current_sources = _argument_data(instance.properties.endpoints) or []
        updated_sources = self._source_updates(current_sources)
        self.AIGatewayToolServerListSecrets(ctx=self.ctx)()
        _require_matching_mcp_secret_etag(
            self.ctx,
            self.ctx.source_patch_etag,
        )
        self.ctx.source_patch_sources = _preserve_endpoint_secrets(
            updated_sources,
            _mcp_endpoint_secret_fragments(self.ctx),
            current_sources,
        )
        self.AIGatewayToolServerCreateOrUpdate(ctx=self.ctx)()
        self.post_operations()

    def _output(self, *args, **kwargs):
        return redact_secrets(self.ctx.source_patch_sources)

    class AIGatewayToolServerCreateOrUpdate(
        _SecretHttpOperationMixin,
        _GeneratedMcpUpdate.AIGatewayToolServerCreateOrUpdate,
    ):
        @property
        def method(self):
            return "PATCH"

        @property
        def header_parameters(self):
            parameters = dict(super().header_parameters)
            etag = _require_source_etag(self.ctx.source_patch_etag)
            parameters.update(
                self.serialize_header_param("If-Match", etag)
            )
            return parameters

        @property
        def content(self):
            return self.serialize_content(
                {
                    "properties": {
                        "endpoints": self.ctx.source_patch_sources,
                    }
                }
            )


@register_command("aigateway mcp source add")
class McpSourceAdd(_McpSourceWriteCommand):
    """Add one backend MCP source to an MCP server registration."""

    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        _add_mcp_source_argument_schema(schema)
        return schema

    def _source_updates(self, current_sources):
        new_source = _mcp_source_payload(self.ctx.args)
        namespace = new_source.get("namespace")
        for existing in current_sources:
            if (
                isinstance(existing, dict)
                and existing.get("namespace") == namespace
            ):
                raise InvalidArgumentValueError(
                    f"A source with namespace '{namespace}' already exists "
                    "on this MCP server registration. Remove it first with "
                    "'az aigateway mcp source remove', or use "
                    "'az aigateway mcp update --endpoints' for bulk changes."
                )
        return list(current_sources) + [new_source]


@register_command("aigateway mcp source remove")
class McpSourceRemove(_McpSourceWriteCommand):
    """Remove one backend MCP source from an MCP server registration."""

    _args_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        if cls._args_schema is not None:
            return cls._args_schema
        schema = super()._build_arguments_schema(*args, **kwargs)
        schema.namespace = AAZStrArg(
            options=["--namespace"],
            arg_group="Source",
            required=True,
            help="Namespace of the source to remove.",
        )
        return schema

    def _source_updates(self, current_sources):
        namespace = _arg_value(self.ctx.args.namespace)
        remaining = [
            source
            for source in current_sources
            if not (
                isinstance(source, dict)
                and source.get("namespace") == namespace
            )
        ]
        if len(remaining) == len(current_sources):
            raise InvalidArgumentValueError(
                f"No source with namespace '{namespace}' was found on "
                "this MCP server registration."
            )
        if not remaining:
            raise InvalidArgumentValueError(
                "Cannot remove the last source. Delete the MCP server "
                "registration instead with 'az aigateway mcp delete' if no "
                "sources are needed."
            )
        return remaining


@register_command("aigateway mcp source list")
class McpSourceList(_GeneratedMcpShow):
    """List the backend MCP sources on an MCP server registration."""

    _args_schema = None
    _arguments_schema = None

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        return _strip_resource_id_parts(
            super()._build_arguments_schema(*args, **kwargs)
        )

    class AIGatewayToolServerGet(
        _SecretHttpOperationMixin,
        _GeneratedMcpShow.AIGatewayToolServerGet,
    ):
        pass

    def _output(self, *args, **kwargs):
        instance = self.ctx.vars.instance
        sources = _argument_data(instance.properties.endpoints) or []
        return redact_secrets(sources)
