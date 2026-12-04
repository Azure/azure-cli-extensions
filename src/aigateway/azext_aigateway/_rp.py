# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Source-derived new-root protocol; legacy operations remain generated."""

import json
import os
import re
import time
from copy import deepcopy
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qs, quote, unquote, urlencode, urljoin, urlsplit

from requests.exceptions import ConnectionError as RequestConnectionError, Timeout
from azure.cli.core.azclierror import (
    AzureResponseError,
    HTTPError,
    InvalidArgumentValueError,
    ResourceNotFoundError,
)
from azure.cli.core.util import send_raw_request
from azure.cli.core.aaz import AAZHttpOperation
try:
    from azure.cli.core.commands.validators import DefaultStr as _DefaultStr
except ImportError:  # pragma: no cover
    class _DefaultStr(str):
        pass
from azure.core.exceptions import (
    DecodeError,
    HttpResponseError,
    ResourceExistsError,
    ServiceRequestError,
    ServiceResponseError,
)
from knack.log import get_logger

from ._generated_new_rp_routes import API_VERSION as SOURCE_API_VERSION, OPERATIONS
from ._helpers import redact_secrets
from ._wire import (
    is_november_api,
    mcp_recipient_changed,
    oauth2_merge_base,
    protect_mcp_auth,
    serialize_model_body,
    serialize_model_provider_body,
    serialize_telemetry_exporter_body,
    serialize_tool_server_body,
    validate_model_endpoints,
)

logger = get_logger(__name__)

# Default ARM API version for Microsoft.ApiManagement/aigateways; legacy APIM service stays on 2025-09-01-preview.
API_VERSION = "2026-11-01"
LEGACY_API_VERSION = "2025-09-01-preview"
PREVIOUS_API_VERSION = "2025-09-01-preview"
SUPPORTED_API_VERSIONS = ("2026-11-01", "2025-09-01-preview")
_API_VERSION_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}(?:-[a-zA-Z0-9]+)?$")


def validate_api_version_override(value, reject_empty=False):
    if value is None:
        if reject_empty:
            raise InvalidArgumentValueError("--api-version requires a non-empty value.")
        return None
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        if reject_empty:
            raise InvalidArgumentValueError("--api-version requires a non-empty value.")
        return None
    if not _API_VERSION_PATTERN.fullmatch(text):
        raise InvalidArgumentValueError(
            f"Invalid API version '{text}'. Specify a valid ARM API version such as "
            f"'2026-11-01' or '2025-09-01-preview'."
        )
    return text


def resolve_api_version(cli_ctx=None):
    data = getattr(cli_ctx, "data", None)
    if isinstance(data, dict):
        explicit = validate_api_version_override(data.get("aigateway_api_version"))
        if explicit:
            return explicit
    env_override = validate_api_version_override(os.environ.get("AZURE_AIGATEWAY_API_VERSION"))
    if env_override:
        return env_override
    config = getattr(cli_ctx, "config", None)
    if config is not None and hasattr(config, "get"):
        try:
            configured = config.get("aigateway", "api_version", fallback=None)
        except TypeError:
            try:
                configured = config.get("aigateway", "api_version", None)
            except Exception:  # pylint: disable=broad-except
                configured = None
        except Exception:  # pylint: disable=broad-except
            configured = None
        if isinstance(configured, str):
            validated = validate_api_version_override(configured)
            if validated:
                return validated
    return API_VERSION


RESOURCE_TYPE = "Microsoft.ApiManagement/aigateways"
PORTAL_REVISION = "13304534abe9642013131e91ea34e0b90c68ab49"
ROOT_ID = re.compile(
    r"^/subscriptions/([^/?#]+)/resourceGroups/([^/?#]+)/providers/"
    r"Microsoft\.ApiManagement/(service|aigateways)/([^/?#]+)(/[^?#]*)?$",
    re.IGNORECASE,
)
SUBNET_ID = re.compile(
    r"^/subscriptions/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    r"/resourceGroups/[^/?#\s]+/providers/Microsoft\.Network/virtualNetworks/"
    r"[^/?#\s]+/subnets/[^/?#\s]+$",
    re.IGNORECASE,
)
PRIVATE_ENDPOINT_ID = re.compile(
    r"^/subscriptions/[^/?#]+/resourceGroups/[^/?#]+/providers/"
    r"Microsoft\.Network/privateEndpoints/([^/?#]+)$",
    re.IGNORECASE,
)
SUPPORTED_NEW_COMMANDS = {
    "aigateway create", "aigateway update",
    "aigateway show", "aigateway delete", "aigateway wait",
    "aigateway network show", "aigateway network update", "aigateway network wait",
    "aigateway network private-endpoint-connection wait",
    "aigateway identity assign", "aigateway identity remove",
    "aigateway identity show", "aigateway identity wait",
    "aigateway telemetry-exporter create", "aigateway telemetry-exporter update",
    "aigateway telemetry-exporter delete",
}
CHILD_READS = {
    "aigateway model-provider list", "aigateway model-provider show",
    "aigateway model list", "aigateway model show", "aigateway model get", "aigateway model policy list",
    "aigateway mcp list", "aigateway mcp show", "aigateway mcp source list",
    "aigateway api-key list", "aigateway api-key show",
    "aigateway model-alias list", "aigateway model-alias show",
    "aigateway policy list", "aigateway telemetry-exporter list",
    "aigateway telemetry-exporter show",
    "aigateway network private-endpoint-connection list",
    "aigateway network private-endpoint-connection show",
    "aigateway network private-link-resource list",
}
SUPPORTED_NEW_COMMANDS.update(CHILD_READS)
CHILD_WRITES = {
    "aigateway model-provider sync", "aigateway model-provider import",
    "aigateway model-provider create", "aigateway model-provider update",
    "aigateway model-provider delete", "aigateway model delete",
    "aigateway model create", "aigateway model update",
    "aigateway model policy set", "aigateway model policy set-token-limit",
    "aigateway model policy remove",
    "aigateway model policy set-cost-limit",
    "aigateway policy set", "aigateway policy set-token-limit",
    "aigateway policy set-cost-limit",
    "aigateway policy set-rate-limit", "aigateway policy set-ip-filter",
    "aigateway policy remove",
    "aigateway mcp delete", "aigateway api-key create",
    "aigateway api-key update", "aigateway api-key delete", "aigateway api-key list-secrets",
    "aigateway api-key regenerate", "aigateway api-key regenerate-primary-key",
    "aigateway api-key regenerate-secondary-key",
    "aigateway mcp create", "aigateway mcp update", "aigateway mcp source add",
    "aigateway telemetry-exporter create", "aigateway telemetry-exporter update",
    "aigateway telemetry-exporter delete",
    "aigateway mcp source remove", "aigateway mcp authorize",
    "aigateway mcp oauth get-login-link",
    "aigateway model-alias create", "aigateway model-alias update",
    "aigateway model-alias set", "aigateway model-alias delete",
    "aigateway network private-endpoint-connection approve",
    "aigateway network private-endpoint-connection reject",
    "aigateway network private-endpoint-connection delete",
}
SUPPORTED_NEW_COMMANDS.update(CHILD_WRITES)


def generated_route(operation_id, parameters=None, root_id=None, headers=None, cli_ctx=None, api_version=None):
    operation = OPERATIONS.get(operation_id)
    if not isinstance(operation, dict) or (
        operation.get("method") not in {"GET", "PUT", "PATCH", "POST", "DELETE"}
        or operation.get("api_version") != SOURCE_API_VERSION
        or not isinstance(operation.get("path"), str)
        or not isinstance(operation.get("required_headers"), dict)
    ):
        raise AzureResponseError(f"Missing or invalid generated new-RP operation {operation_id}; no request was sent.")
    path = operation["path"]
    prefix = ""
    if root_id is not None:
        root, new = gateway_id(root_id)
        if not new or root != root_id:
            raise InvalidArgumentValueError("Generated new-RP routes require an exact aigateways root ID.")
        root_operation = OPERATIONS.get("AIGateway_Get")
        root_template = root_operation.get("path") if isinstance(root_operation, dict) else None
        if not isinstance(root_template, str) or not path.startswith(root_template):
            raise AzureResponseError(f"Generated operation {operation_id} does not match the selected root.")
        prefix, path = root_id, path[len(root_template):]
    parameters = parameters or {}

    def substitute(match):
        name = match.group(1)
        value = parameters.get(name)
        if not isinstance(value, str) or not value:
            raise InvalidArgumentValueError(f"Generated operation {operation_id} requires {name}; no request was sent.")
        return quote(value, safe="")

    path = prefix + re.sub(r"\{([^{}]+)\}", substitute, path)
    if not path.startswith("/") or "{" in path or "}" in path or "?" in path or "#" in path:
        raise AzureResponseError(f"Generated operation {operation_id} has an unresolved or invalid path.")
    supplied = {name.casefold(): value for name, value in (headers or {}).items()}
    for name, fixed in operation["required_headers"].items():
        value = supplied.get(name.casefold())
        if not isinstance(value, str) or not value or (fixed is not None and value != fixed):
            raise InvalidArgumentValueError(f"Generated operation {operation_id} requires {name}; no request was sent.")
    effective_version = validate_api_version_override(api_version) or resolve_api_version(cli_ctx)
    return {**operation, "api_version": effective_version}, path


def validate_arm_url(cli_ctx, path):
    origin = cli_ctx.cloud.endpoints.resource_manager.rstrip("/")
    resolved = urljoin(origin + "/", path)
    if urlsplit(resolved).scheme != urlsplit(origin).scheme or (
        urlsplit(resolved).netloc != urlsplit(origin).netloc
    ):
        raise AzureResponseError("ARM polling or continuation URL has an unexpected origin.")
    return resolved


def gateway_id(value):
    match = ROOT_ID.fullmatch(value)
    if not match:
        raise InvalidArgumentValueError(
            "Specify a complete Microsoft.ApiManagement/service or "
            "Microsoft.ApiManagement/aigateways ARM resource ID."
        )
    root = value[:match.start(5)] if match.group(5) else value
    return root, match.group(3).lower() == "aigateways"


def validate_subnet_id(value):
    if not isinstance(value, str) or not SUBNET_ID.fullmatch(value):
        raise InvalidArgumentValueError(
            "--subnet must be a complete Microsoft.Network subnet ARM ID: "
            "/subscriptions/<id>/resourceGroups/<group>/providers/"
            "Microsoft.Network/virtualNetworks/<vnet>/subnets/<subnet>. "
            "No request was sent."
        )
    return value


CREATE_CHILD_PATTERNS = {
    "aigateway model-provider create": (
        r"/workspaces/default/modelProviders/([^/?#]+)",
        ("provider_name",),
    ),
    "aigateway model create": (
        r"/workspaces/default/modelProviders/([^/?#]+)/models/([^/?#]+)",
        ("provider_name", "model_name"),
    ),
    "aigateway model-alias create": (
        r"/workspaces/default/aliases/([^/?#]+)",
        ("alias_name",),
    ),
    "aigateway mcp create": (
        r"/workspaces/default/toolServers/([^/?#]+)",
        ("tool_server_name",),
    ),
    "aigateway api-key create": (
        r"/apiKeys/([^/?#]+)",
        ("api_key_name",),
    ),
    "aigateway telemetry-exporter create": (
        r"/workspaces/default/telemetryExporters/([^/?#]+)",
        ("telemetry_exporter_name",),
    ),
}


def _parse_create_child_id(command, ids):
    if not isinstance(ids, list) or len(ids) != 1:
        raise InvalidArgumentValueError(
            "Create --ids requires exactly one target child ARM ID."
        )
    resource_id = ids[0]
    root, new = gateway_id(resource_id)
    if not new:
        raise InvalidArgumentValueError(
            "Create --ids supports only Microsoft.ApiManagement/aigateways children."
        )
    pattern = CREATE_CHILD_PATTERNS.get(command)
    suffix = resource_id[len(root):]
    match = re.fullmatch(pattern[0], suffix, re.IGNORECASE) if pattern else None
    if match is None:
        raise InvalidArgumentValueError(
            f"--ids does not identify the target child type for '{command}'."
        )
    return root, dict(zip(pattern[1], match.groups()))


def capture_gateway_target(_, command, args):
    if command.startswith("aig "):
        command = "aigateway " + command[len("aig "):]
    if not command.startswith("aigateway "):
        return
    from .custom import _arg_value

    ids = getattr(args, "_ids", None) or _arg_value(getattr(args, "ids", None))
    if not ids:
        return
    if getattr(args, "_ids", None):
        args.target_from_ids = True
    if command.endswith(" create") and getattr(args, "ids", None):
        root, names = _parse_create_child_id(command, ids)
        for field in ("resource_group", "gateway_name", *names):
            value = _arg_value(getattr(args, field, None))
            if value and not getattr(value, "is_default", False):
                raise InvalidArgumentValueError(
                    "--ids cannot be combined with target name or scope arguments."
                )
        args.gateway_resource_id = root
        for field, value in names.items():
            setattr(args, field, value)
        return
    from azure.cli.core.commands.arm import IterateValue

    targets = IterateValue()
    for resource_id in ids:
        root, new = gateway_id(resource_id)
        if new and command not in SUPPORTED_NEW_COMMANDS:
            _unsupported(command)
        if (
            root != resource_id
            and command.startswith("aigateway network private-endpoint-connection ")
            and (
                command.endswith(" list")
                or not re.fullmatch(
                    r"/privateEndpointConnections/[^/?#]+",
                    resource_id[len(root):],
                    re.IGNORECASE,
                )
            )
        ):
            raise InvalidArgumentValueError(
                "Specify a privateEndpointConnections child ARM ID (or gateway root ARM ID) "
                "for this command; no request was sent."
            )
        if (
            new
            and root != resource_id
            and command
            not in (
                CHILD_READS
                | CHILD_WRITES
                | {"aigateway network private-endpoint-connection wait"}
            )
        ):
            raise InvalidArgumentValueError(
                "Use the gateway root ARM ID for this command, not a child ID."
            )
        if new and root != resource_id:
            workspace = re.match(
                r"/workspaces/([^/]+)(?:/|$)", resource_id[len(root):], re.IGNORECASE,
            )
            if workspace and workspace.group(1).casefold() != "default":
                raise InvalidArgumentValueError(
                    "This CLI supports only the default workspace. The selected "
                    "child ID cannot be retargeted to it; no request was sent."
                )
        targets.append(root)
    args.gateway_resource_id = targets


class GatewayRootClient:
    def __init__(self, cli_ctx, resource_id=None, subscription_id=None, api_version=None):
        self.cli_ctx = cli_ctx
        if resource_id is not None:
            self.resource_id, self.is_new = gateway_id(resource_id)
            self.subscription = subscription_id or ROOT_ID.fullmatch(self.resource_id).group(1)
        else:
            self.resource_id = None
            self.is_new = True
            self.subscription = subscription_id
        cloud = getattr(cli_ctx, "cloud", None)
        endpoints = getattr(cloud, "endpoints", None)
        rm_endpoint = getattr(endpoints, "resource_manager", None) or "https://management.azure.com"
        self.origin = rm_endpoint.rstrip("/")
        resolved_version = validate_api_version_override(api_version) or resolve_api_version(cli_ctx)
        self.version = resolved_version if self.is_new else LEGACY_API_VERSION

    def request(self, method, path=None, body=None, headers=None, operation_id=None):
        version = self.version
        if self.is_new and path is None:
            operation, path = generated_route(
                operation_id, root_id=self.resource_id, headers=headers,
                cli_ctx=self.cli_ctx, api_version=self.version,
            )
            if operation["method"] != method:
                raise AzureResponseError("The requested method differs from its generated new-RP operation.")
            version = operation["api_version"]
        url = path or self.resource_id
        url = validate_arm_url(self.cli_ctx, url)
        if not urlsplit(url).query:
            url += f"?api-version={version}"
        try:
            return send_raw_request(
                self.cli_ctx, method, url,
                body=json.dumps(body) if body is not None else None,
                headers=[f"{name}={value}" for name, value in headers.items()] if headers else None,
            )
        except HTTPError as ex:
            if "servicelocked" in str(ex).casefold():
                raise HTTPError(
                    "(ServiceLocked) The AI Gateway is currently locked by another "
                    "in-progress operation. Wait for the current operation to finish "
                    "(for example with `az aigateway wait --updated`) and retry.",
                    ex.response,
                ) from ex
            raise

    def get_with_response(self, path):
        response = self.request("GET", path=path)
        return (response.json() if response.content else {}), response

    def get(self):
        return self.request("GET", operation_id="AIGateway_Get").json()

    def create(self, body, no_wait=False):
        try:
            response = self.request(
                "PUT", body=body, headers={"If-None-Match": "*"},
                operation_id="AIGateway_CreateOrUpdate",
            )
        except (RequestConnectionError, Timeout) as ex:
            raise AzureResponseError(
                "The create response was unavailable; delivery is unconfirmed. "
                "Inspect the exact resource before retrying. No rollback was sent."
            ) from ex
        if response.content:
            initial = response.json()
            self._check_state(
                initial.get("status") or (initial.get("properties") or {}).get("provisioningState"),
                initial.get("error"),
            )
        if no_wait:
            return None
        return self.poll(response=response)

    def delete(self, no_wait=False):
        try:
            response = self.request("DELETE", operation_id="AIGateway_Delete")
        except (RequestConnectionError, Timeout) as ex:
            raise AzureResponseError(
                "The delete response was unavailable; delivery is unconfirmed. "
                "Inspect the exact resource before retrying."
            ) from ex
        if not no_wait and (
            response.status_code == 202
            or response.headers.get("Azure-AsyncOperation")
            or response.headers.get("Operation-Location")
            or response.headers.get("Location")
        ):
            self.poll(response=response, deleted=True)

    def poll(self, response=None, deleted=False, timeout=1800, interval=20):
        deadline = time.monotonic() + timeout
        operation_url = None
        location_only = False
        if response is not None:
            if response.content and not deleted:
                initial = response.json()
                self._check_state(
                    initial.get("status") or (initial.get("properties") or {}).get("provisioningState"),
                    initial.get("error"),
                )
            operation_url = (
                response.headers.get("Azure-AsyncOperation")
                or response.headers.get("Operation-Location")
            )
            location_only = not operation_url and bool(response.headers.get("Location"))
            operation_url = operation_url or response.headers.get("Location")
            if operation_url:
                validate_arm_url(self.cli_ctx, operation_url)
            retry_after = response.headers.get("Retry-After")
            if retry_after:
                try:
                    interval = max(1, int(retry_after))
                except ValueError as ex:
                    raise AzureResponseError("ARM Retry-After must contain seconds.") from ex
        while time.monotonic() <= deadline:
            if operation_url:
                try:
                    operation = self.request("GET", path=operation_url)
                except HTTPError as ex:
                    if ex.response.status_code in {408, 429} or ex.response.status_code >= 500:
                        time.sleep(min(interval, max(0, deadline - time.monotonic())))
                        continue
                    raise
                operation_body = operation.json() if operation.content else {}
                status = operation_body.get("status")
                self._check_state(status, operation_body.get("error"))
                if operation.status_code == 202 or status not in {None, "Active", "Succeeded"}:
                    time.sleep(min(interval, max(0, deadline - time.monotonic())))
                    continue
                if deleted and (
                    status in {"Active", "Succeeded"}
                    or (location_only and not operation.content)
                ):
                    return None
            try:
                resource = self.get()
            except HTTPError as ex:
                if getattr(getattr(ex, "response", None), "status_code", None) == 404:
                    if deleted:
                        return None
                elif ex.response.status_code in {408, 429} or ex.response.status_code >= 500:
                    pass
                else:
                    raise
            else:
                state = resource.get("properties", {}).get("provisioningState")
                if not deleted:
                    self._check_state(state, resource.get("error"))
                    if state in {"Active", "Succeeded"}:
                        return resource
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(interval, remaining))
        raise AzureResponseError(
            "New-RP operation tracking timed out; delivery or completion "
            "remains unconfirmed. Inspect the resource before retrying."
        )

    @staticmethod
    def _check_state(state, error=None):
        if state in {"Failed", "Canceled", "Cancelled"}:
            detail = error.get("message") if isinstance(error, dict) else None
            raise AzureResponseError(
                f"New-RP operation ended in state {state}."
                + (f" {detail}" if isinstance(detail, str) else "")
            )


NewRpClient = GatewayRootClient


def _unsupported(command):
    if command.endswith(" delete"):
        detail = "the new-RP child deletion adapter; source DELETE evidence exists"
    elif command == "aigateway update":
        detail = "tag-only PATCH support and its response/concurrency semantics"
    elif command.startswith("aigateway mcp "):
        detail = (
            "the ToolServer adapter, endpoint-ID secret merging, OAuth "
            "metadata stripping and matching secret/GET ETags; source "
            "supports conditional PATCH and separate PUT replacement"
        )
    elif command.startswith("aigateway model-provider "):
        detail = (
            "the provider adapter and private-preview authentication field "
            "mapping/omission semantics; portal PUT/PATCH/DELETE evidence exists"
        )
    elif command.startswith("aigateway model "):
        detail = (
            "safe callable-name binding in automatic model creation, and creation-time policy acceptance "
            "for the source-established model PUT. No registration-only "
            "success substitutes for a callable model. Explicit model-alias "
            "commands are supported separately"
        )
        if command == "aigateway model update":
            detail = (
                "general model metadata PATCH field support; the observed "
                "PATCH helper sends policies only, without proven If-Match/412 enforcement"
            )
        if command.startswith("aigateway model policy "):
            detail = (
                "If-Match/412 support on the source-established policies-only "
                "PATCH; the observed helper sends no conditional header, so "
                "private-preview concurrency protection cannot yet be retained"
            )
    elif command == "aigateway api-key regenerate-secondary-key":
        detail = (
            "the exact secondary rotation action/body and completion guarantee; "
            "the source mentions its route but executes primary rotation only"
        )
    else:
        detail = "the key adapter, secret envelope and secondary rotation action"
    raise InvalidArgumentValueError(
        f"This new-RP operation is blocked pending {detail}. "
        "No legacy operation was substituted."
    )


class ChildReadOperation(AAZHttpOperation):
    CLIENT_TYPE = "MgmtClient"

    def __call__(self):
        validate_arm_url(self.ctx.cli_ctx, self.ctx.next_link or self.ctx.new_rp_read_path)
        if self.ctx.next_link and getattr(self.ctx, "new_rp_alias_collection", None):
            from ._model_alias import validate_continuation

            validate_continuation(
                self.ctx.cli_ctx, self.ctx.next_link,
                self.ctx.new_rp_alias_collection, self.ctx.new_rp_read_version,
            )
        session = self.client.send_request(
            request=self.make_request(), stream=False, logging_enable=False,
        )
        if session.http_response.status_code != 200:
            return self.on_error(session.http_response)
        result = self.deserialize_http_content(session)
        if not isinstance(result, dict):
            raise AzureResponseError("New-RP child GET did not return a JSON object.")
        self.ctx.new_rp_read_result = result

    @property
    def url(self):
        return self.client.format_url(self.ctx.new_rp_read_path)

    @property
    def method(self):
        return self.ctx.new_rp_read_method

    @property
    def query_parameters(self):
        return {"api-version": self.ctx.new_rp_read_version}

    @property
    def header_parameters(self):
        return {"Accept": "application/json"}

    @property
    def error_format(self):
        return "ODataV4Format"

    def on_error(self, response):
        raw_text = _response_text(response)
        if raw_text:
            try:
                payload = json.loads(raw_text)
            except ValueError:
                payload = None
            err = payload.get("error") if isinstance(payload, dict) else None
            if isinstance(err, dict):
                code = str(err.get("code") or "")
                msg = str(err.get("message") or "")
                if (response.status_code == 404
                        and "/apikeys/" in (self.url or "").casefold()
                        and "subscription not found" in msg.casefold()):
                    raise ResourceNotFoundError(
                        "(ResourceNotFound) API key not found on the selected AI Gateway."
                    )
                if code == "ServiceLocked" and not msg.strip():
                    raise AzureResponseError(
                        "(ServiceLocked) The AI Gateway is currently locked by another "
                        "in-progress operation. Wait for the current operation to finish "
                        "(for example with `az aigateway wait --updated`) and retry."
                    )
        return super().on_error(response)


def _response_text(response):
    text = getattr(response, "text", None)
    if callable(text):
        try:
            return text() or ""
        except Exception:  # pylint: disable=broad-except
            pass
    if isinstance(text, str):
        return text
    body = getattr(response, "body", None)
    if callable(body):
        try:
            raw = body()
            return raw.decode("utf-8", errors="replace") if isinstance(raw, (bytes, bytearray)) else str(raw or "")
        except Exception:  # pylint: disable=broad-except
            pass
    return ""


class ResourceGroupGatewayListOperation(ChildReadOperation):
    @property
    def method(self):
        return "GET"

    @property
    def query_parameters(self):
        from azure.cli.core.profiles import ResourceType, get_api_version

        return {
            "api-version": get_api_version(self.ctx.cli_ctx, ResourceType.MGMT_RESOURCE_RESOURCES),
            "$filter": "resourceType eq 'Microsoft.ApiManagement/aigateways'",
        }


class ChildWriteOperation(ChildReadOperation):  # pylint: disable=too-many-instance-attributes
    def __init__(self, ctx, method, path, body=None, headers=None, missing_ok=False,
                 version=None, request_timeout=None, polling=False):
        super().__init__(ctx=ctx)
        self._method = method
        self._path = path
        self._body = body
        self._headers = headers or {}
        self._missing_ok = missing_ok
        self._version = validate_api_version_override(version) or resolve_api_version(ctx.cli_ctx)
        self._request_timeout = request_timeout
        self._polling = polling

    def __call__(self):
        validate_arm_url(self.ctx.cli_ctx, self._path)
        if self.ctx.next_link:
            raise AzureResponseError("A write cannot use a paging continuation.")
        if self._body is not None:
            if self._method == "GET":
                logger.debug(
                    "Child request: %s %s body=%s",
                    self._method,
                    self.url,
                    json.dumps(redact_secrets(self._body), sort_keys=True),
                )
            else:
                logger.debug(
                    "Child write request: %s %s body=%s",
                    self._method,
                    self.url,
                    json.dumps(redact_secrets(self._body), sort_keys=True),
                )
        else:
            if self._method == "GET":
                logger.debug("Child request: %s %s", self._method, self.url)
            else:
                logger.debug("Child write request: %s %s", self._method, self.url)
        try:
            session = self.client.send_request(
                request=self.make_request(), stream=False, logging_enable=False,
                retry_total=0,
                **({"connection_timeout": self._request_timeout, "read_timeout": self._request_timeout}
                   if self._request_timeout is not None else {}),
                **({"permit_redirects": False} if self._request_timeout is not None else {}),
            )
        except (RequestConnectionError, Timeout, ServiceRequestError, ServiceResponseError) as ex:
            raise AzureResponseError(
                f"The {self._method} response was unavailable; delivery is "
                "unconfirmed. Inspect the exact target before retrying. "
                "No retry or rollback was sent."
            ) from ex
        except DecodeError as ex:
            raise AzureResponseError(
                "The child response could not be decoded; completion is unconfirmed. "
                "Inspect the exact target before retrying. No mutation was retried."
            ) from ex
        response = session.http_response
        if self._method == "GET" and self._missing_ok and response.status_code == 404:
            self.ctx.new_rp_write_result = None
            self.ctx.new_rp_write_response = response
            return
        allowed = {200} if self._method == "GET" and not self._polling else {200, 201, 202, 204}
        if response.status_code not in allowed:
            return self.on_error(response)
        result = self.deserialize_http_content(session) if response.status_code != 204 else None
        if result is not None and not isinstance(result, dict):
            raise AzureResponseError("New-RP operation returned an unexpected JSON envelope.")
        if self._method == "GET" and result is None and not self._polling:
            raise AzureResponseError("New-RP child GET omitted its resource envelope.")
        if self._method != "GET" and result:
            properties = result.get("properties")
            if properties is not None and not isinstance(properties, dict):
                raise AzureResponseError("New-RP operation returned malformed resource properties.")
            state = result.get("status") or (properties or {}).get("provisioningState")
            if state is not None and not isinstance(state, str):
                raise AzureResponseError("New-RP operation returned a malformed state; completion is unconfirmed.")
            GatewayRootClient._check_state(
                state, result.get("error") if response.status_code != 202 else None,
            )
        self.ctx.new_rp_write_result = result
        self.ctx.new_rp_write_response = response

    @property
    def url(self):
        return self.client.format_url(self._path)

    @property
    def method(self):
        return self._method

    @property
    def query_parameters(self):
        return {} if urlsplit(self._path).query else {"api-version": self._version}

    @property
    def content(self):
        return self.serialize_content(self._body) if self._body is not None else None

    @property
    def header_parameters(self):
        return {"Accept": "application/json", "Content-Type": "application/json", **self._headers}


def child_request(command, client, operation_id, body=None, headers=None, missing_ok=False, parameters=None):
    operation, path = generated_route(
        operation_id, {**child_parameters(command), **(parameters or {})},
        root_id=client.resource_id, headers=headers,
        cli_ctx=command.cli_ctx, api_version=client.version,
    )
    method = operation["method"]
    ChildWriteOperation(command.ctx, method, path, body, headers, missing_ok, operation["api_version"])()
    response = command.ctx.new_rp_write_response
    if response.status_code == 202:
        return _poll_child(command.ctx, client, method, path, response, operation["api_version"])
    return command.ctx.new_rp_write_result, response


def onboarding_request(command, root, method, resource_id, version, body, missing_ok):
    client = GatewayRootClient(command.cli_ctx, root)
    if resource_id.casefold().startswith(root.casefold() + "/") or resource_id.casefold() == root.casefold():
        version = client.version
    if "?" in resource_id and "api-version" not in parse_qs(urlsplit(resource_id).query):
        resource_id += f"&api-version={version}"
    ChildWriteOperation(command.ctx, method, resource_id, body, missing_ok=missing_ok, version=version)()
    response = command.ctx.new_rp_write_response
    if response.status_code == 202:
        if resource_id.casefold() == root.casefold():
            return client.poll()
        return _poll_child(command.ctx, client, method, resource_id, response, version)[0]
    return command.ctx.new_rp_write_result


def _child_poll_url(client, target, value, version):
    if not isinstance(value, str) or not value.strip():
        raise AzureResponseError("ARM child polling URL is invalid; completion is unconfirmed.")
    url = validate_arm_url(client.cli_ctx, value)
    parsed = urlsplit(url)
    path = unquote(parsed.path)
    target = unquote(target)
    root = unquote(client.resource_id)
    match = ROOT_ID.fullmatch(root)
    subscription, group = match.group(1), match.group(2)
    operation_path = re.fullmatch(
        rf"/subscriptions/{re.escape(subscription)}"
        rf"(?:/resourceGroups/{re.escape(group)})?/providers/Microsoft\.ApiManagement/"
        r"locations/[^/]+/(?:operationStatuses|operationsStatuses|aiGatewayOperationStatuses"
        r"|operationResults|operations)/[^/]+",
        path, re.IGNORECASE,
    )
    target_operation = re.fullmatch(
        rf"(?:{re.escape(target)}|{re.escape(root)})"
        r"/(?:operationStatuses|operationsStatuses|aiGatewayOperationStatuses|operationResults|operations)/[^/]+",
        path, re.IGNORECASE,
    )
    query = parse_qs(parsed.query, keep_blank_values=True)
    version_keys = [key for key in query if key.casefold() == "api-version"]
    versions = query.get("api-version")
    allowed_query_keys = {"api-version", "apimtype"}
    apim_types = [val for key, vals in query.items() if key.casefold() == "apimtype" for val in vals]
    if (parsed.fragment or "\\" in path or "%" in path
            or any(part in {".", ".."} for part in path.split("/"))
            or not (path.casefold() == target.casefold() or operation_path or target_operation)
            or any(key.casefold() not in allowed_query_keys for key in query)
            or (version_keys and version_keys != ["api-version"])
            or (versions is not None and versions != [version])
            or any(val.casefold() != "aigateway" for val in apim_types)):
        raise AzureResponseError(
            "ARM child polling URL does not match the selected target, operation scope or API version; "
            "completion is unconfirmed. No polling request was sent."
        )
    return url


def _child_poll_delay(response, interval):
    value = next((value for key, value in response.headers.items()
                  if key.casefold() == "retry-after"), None)
    if value is None:
        return interval
    if not isinstance(value, str):
        raise AzureResponseError("ARM child Retry-After is invalid; completion is unconfirmed.")
    try:
        if value.isdigit():
            return max(1, int(value))
        date = parsedate_to_datetime(value)
        if date.tzinfo is None:
            raise ValueError("Missing timezone")
        return max(1, (date - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError, OverflowError) as ex:
        raise AzureResponseError("ARM child Retry-After is invalid; completion is unconfirmed.") from ex


def _poll_child(ctx, client, method, target, response, version, timeout=1800, interval=20):
    headers = {key.casefold(): value for key, value in response.headers.items()}
    async_url = headers.get("azure-asyncoperation") or headers.get("operation-location")
    location = headers.get("location")
    if method not in {"PUT", "PATCH", "DELETE"} or not (async_url or location):
        raise AzureResponseError(
            f"The {method} was accepted but child-operation completion is unconfirmed: "
            "no supported completion mechanism was returned. Inspect the exact child before retrying. "
            "No retry or rollback was sent."
        )
    url = _child_poll_url(client, target, async_url or location, version)
    deadline = time.monotonic() + timeout
    pending = {"Accepted", "InProgress", "Running", "Creating", "Updating", "Deleting"}
    initial = ctx.new_rp_write_result
    if isinstance(initial, dict):
        properties = initial.get("properties")
        if properties is not None and not isinstance(properties, dict):
            raise AzureResponseError("ARM child acceptance has malformed properties; completion is unconfirmed.")
        state = initial.get("status") or (properties or {}).get("provisioningState")
        if state is not None and state not in pending | {"Succeeded", "Active"}:
            raise AzureResponseError("ARM child acceptance has an unknown state; completion is unconfirmed.")
    while time.monotonic() < deadline:
        delay = _child_poll_delay(response, interval)
        remaining = deadline - time.monotonic()
        if delay >= remaining:
            break
        time.sleep(delay)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        ChildWriteOperation(ctx, "GET", url, missing_ok=True, version=version,
                            request_timeout=min(30, remaining), polling=True)()
        result, response = ctx.new_rp_write_result, ctx.new_rp_write_response
        status = result.get("status") if isinstance(result, dict) else None
        if status is not None and not isinstance(status, str):
            raise AzureResponseError("ARM child operation returned a malformed status; completion is unconfirmed.")
        if status in {"Failed", "Canceled", "Cancelled"}:
            # Operation error payloads may echo credentials. Do not print them.
            raise AzureResponseError(f"ARM child operation ended in state {status}; inspect the exact target.")
        if status in pending:
            continue
        if response.status_code == 202 and (status is None or status == "Succeeded") and not async_url:
            continue
        if async_url and status != "Succeeded":
            raise AzureResponseError("ARM child operation omitted a recognized status; completion is unconfirmed.")
        if not async_url and status not in {None, "Succeeded"}:
            raise AzureResponseError("ARM child operation returned an unknown status; completion is unconfirmed.")
        if response.status_code == 202:
            continue
        if method == "DELETE":
            target_missing = (
                response.status_code == 404
                and unquote(urlsplit(url).path).casefold() == unquote(target).casefold()
            )
            if status == "Succeeded" or (not async_url and (response.status_code == 204 or target_missing)):
                return None, response
            raise AzureResponseError("ARM child deletion completion is unconfirmed.")
        if status != "Succeeded" and not async_url:
            if _check_child_readback(result, target):
                return result, response
            continue
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        ChildWriteOperation(ctx, "GET", target, version=version,
                            request_timeout=min(30, remaining))()
        result, response = ctx.new_rp_write_result, ctx.new_rp_write_response
        if _check_child_readback(result, target):
            return result, response
        url, async_url = _child_poll_url(client, target, target, version), None
    raise AzureResponseError(
        "ARM child tracking timed out; completion is unconfirmed. Inspect the exact target before retrying. "
        "No mutation was retried."
    )


def _check_child_readback(result, target):
    if (not isinstance(result, dict) or not isinstance(result.get("id"), str)
            or unquote(result["id"]).casefold() != unquote(target).casefold()
            or not isinstance(result.get("properties"), dict)):
        raise AzureResponseError(
            "ARM child readback does not identify the selected resource; completion is unconfirmed."
        )
    state = result["properties"].get("provisioningState")
    if state is not None and not isinstance(state, str):
        raise AzureResponseError("ARM child readback returned a malformed state; completion is unconfirmed.")
    if state in {"Accepted", "InProgress", "Running", "Creating", "Updating"}:
        return False
    if state not in {None, "Succeeded", "Active"}:
        raise AzureResponseError("ARM child readback is not complete; completion is unconfirmed.")
    return True


def child_parameters(command):
    from .custom import _arg_value

    args = command.ctx.args
    parameters = {
        name: _arg_value(getattr(args, field)) if hasattr(args, field) else None
        for name, field in (
            ("providerName", "provider_name"), ("modelName", "model_name"),
            ("toolServerName", "tool_server_name"), ("apiKeyName", "api_key_name"),
            ("modelAliasName", "alias_name"),
            ("telemetryExporterName", "telemetry_exporter_name"),
            ("connectionName", "connection_name"),
        )
    }
    if (
        command.name == "aigateway telemetry-exporter create"
        and not parameters["telemetryExporterName"]
    ):
        parameters["telemetryExporterName"] = "appinsights"
    workspace_name = _arg_value(getattr(args, "workspace_name", None))
    parameters["workspaceName"] = workspace_name or "default"
    return parameters


def child_operation_id(command, action):
    name = command.name
    if name.startswith("aigateway network private-link-resource "):
        prefix = "AIGatewayPrivateLinkResource"
    elif name.startswith("aigateway network private-endpoint-connection "):
        prefix = "AIGatewayPrivateEndpointConnection"
    elif name.startswith("aigateway api-key "):
        prefix = "AIGatewayApiKey"
    elif name.startswith("aigateway mcp "):
        prefix = "AIGatewayToolServer"
    elif name.startswith("aigateway model-provider "):
        prefix = "AIGatewayModelProvider"
    elif name.startswith("aigateway model-alias "):
        prefix = "AIGatewayModelAlias"
    elif name.startswith("aigateway telemetry-exporter "):
        prefix = "AIGatewayTelemetryExporter"
    elif name.startswith("aigateway policy "):
        prefix = "AIGatewayWorkspace"
    else:
        prefix = "AIGatewayModel"
        if action == "List" and child_parameters(command)["providerName"]:
            action = "ListByProvider"
    if prefix == "AIGatewayTelemetryExporter" and name.endswith(" list"):
        action = "List"
    elif prefix == "AIGatewayWorkspace":
        action = "Get" if name.endswith(" list") else action
    return prefix + "_" + action


def child_path(command, client, collection=False):
    _, path = generated_route(
        child_operation_id(command, "List" if collection else "Get"),
        child_parameters(command), root_id=client.resource_id,
        cli_ctx=command.cli_ctx, api_version=client.version,
    )
    return path


def _header_etag(response):
    headers = getattr(response, "headers", None)
    if not headers:
        return None
    direct = headers.get("ETag") or headers.get("etag")
    if direct:
        return direct
    if hasattr(headers, "items"):
        for key, val in headers.items():
            if str(key).casefold() == "etag" and val:
                return val
    return None


def _optional_etag(payload, response, label):
    body_etag = payload.get("etag") if isinstance(payload, dict) else None
    body_etag_alt = payload.get("eTag") if isinstance(payload, dict) else None
    candidates = [
        value for value in (body_etag, body_etag_alt, _header_etag(response))
        if value
    ]
    if any(value != candidates[0] for value in candidates[1:]):
        raise AzureResponseError(f"The {label} returned inconsistent ETags; no write was sent.")
    return candidates[0] if candidates else None


def _etag(payload, response, label):
    value = _optional_etag(payload, response, label)
    if not isinstance(value, str) or not value:
        raise AzureResponseError(f"The {label} omitted its ETag; no conditional write was sent.")
    return value


def _overlay(base, changes):
    result = deepcopy(base)
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _overlay(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


_MCP_AUTH_FIELDS = ("credentials", "authentication", "backendAuthentication")


def _merge_mcp_endpoint(saved, change):
    base = deepcopy(saved)
    if {"credentials", "authentication"} <= change.keys():
        raise InvalidArgumentValueError("Use either credentials or authentication for a source, not both.")
    mcp = change.get("mcp")
    if isinstance(mcp, dict):
        if {"url", "endpoint"} <= mcp.keys():
            raise InvalidArgumentValueError("Use either mcp.url or mcp.endpoint for a source, not both.")
        if isinstance(base.get("mcp"), dict):
            if "url" in mcp:
                base["mcp"].pop("endpoint", None)
            if "endpoint" in mcp:
                base["mcp"].pop("url", None)

    for field, other in (("credentials", "authentication"), ("authentication", "credentials")):
        if field in change:
            base.pop(other, None)

    for field in _MCP_AUTH_FIELDS:
        supplied = change.get(field)
        previous = base.get(field)
        oauth = supplied.get("oauth2") if isinstance(supplied, dict) else None
        if isinstance(oauth, dict):
            old_oauth = previous.get("oauth2") if isinstance(previous, dict) else None
            try:
                oauth_base = oauth2_merge_base(old_oauth if isinstance(old_oauth, dict) else {}, oauth)
            except ValueError as ex:
                raise InvalidArgumentValueError(str(ex)) from ex
            if isinstance(old_oauth, dict):
                previous["oauth2"] = oauth_base
        if not isinstance(supplied, dict) or not isinstance(previous, dict):
            continue
        discriminators = ("headers", "managedIdentity", "oauth2")
        old_types = {key for key in discriminators if key in previous}
        new_types = {key for key in discriminators if key in supplied}
        if (
            (old_types and new_types and old_types != new_types)
            or any(key in supplied and supplied[key] != previous.get(key) for key in ("type", "kind"))
            or not supplied
        ):
            base.pop(field)

    merged = _overlay(base, change)
    moved = mcp_recipient_changed(saved, merged)
    for field in _MCP_AUTH_FIELDS:
        if field not in merged:
            continue
        previous = saved.get(field)
        if previous is None and field != "backendAuthentication":
            previous = saved.get("authentication" if field == "credentials" else "credentials")
        try:
            merged[field] = protect_mcp_auth(previous, merged[field], change.get(field), backend_changed=moved)
        except ValueError as ex:
            raise InvalidArgumentValueError(str(ex)) from ex
    return merged


def _mcp_endpoints(current, desired, fragments):  # pylint: disable=too-many-branches
    from .custom import _endpoint_index, _matching_endpoint

    if not isinstance(desired, list):
        raise InvalidArgumentValueError("New-family MCP endpoints must be an array; no write was sent.")
    if not isinstance(fragments, list) or not all(isinstance(item, dict) for item in fragments):
        raise AzureResponseError("ToolServer listSecrets contains invalid endpoint fragments; no write was sent.")
    by_id, by_namespace = _endpoint_index(current)
    secrets_by_id, secrets_by_namespace = _endpoint_index(fragments)
    result = []
    for change in desired:
        if not isinstance(change, dict):
            raise InvalidArgumentValueError("Each MCP endpoint must be an object.")
        identifier = change.get("id")
        if not identifier and sum(item.get("namespace") == change.get("namespace") for item in current) > 1:
            raise InvalidArgumentValueError(
                "The endpoint namespace is ambiguous across server IDs; "
                "no source mutation was sent."
            )
        original = _matching_endpoint(change, by_id, by_namespace) or {}
        endpoint = deepcopy(original)
        secret = _matching_endpoint(original, secrets_by_id, secrets_by_namespace) if original else None
        if secret:
            for field in (*_MCP_AUTH_FIELDS, "openApi"):
                if field in secret:
                    endpoint[field] = _overlay(
                        endpoint.get(field) or {}, secret[field],
                    ) if isinstance(secret[field], dict) else deepcopy(secret[field])
        if change is not original:
            endpoint = _merge_mcp_endpoint(endpoint, change)
        for field in _MCP_AUTH_FIELDS:
            authentication = endpoint.get(field)
            if authentication is not None and not isinstance(authentication, dict):
                raise AzureResponseError("The endpoint authentication must be an object; no write was sent.")
            oauth = (authentication or {}).get("oauth2")
            if isinstance(oauth, dict):
                for server_field in ("status", "statusUpdatedUtc", "tokenKind", "tokenExpiresUtc", "refreshToken"):
                    oauth.pop(server_field, None)
                from .custom import _validate_mcp_oauth2
                oauth_check = dict(oauth)
                auth_ep = oauth_check.get("authorizationEndpoint")
                if isinstance(auth_ep, dict) and auth_ep.get("url") and not oauth_check.get("authorizationUrl"):
                    oauth_check["authorizationUrl"] = auth_ep["url"]
                tok_ep = oauth_check.get("tokenEndpoint")
                if isinstance(tok_ep, dict) and tok_ep.get("url") and not oauth_check.get("tokenUrl"):
                    oauth_check["tokenUrl"] = tok_ep["url"]
                _validate_mcp_oauth2(oauth_check, label=f"{field}.oauth2")
        result.append(endpoint)
    return result


def _is_oauth2_mcp_endpoint(item):
    if not isinstance(item, dict):
        return False
    auth = item.get("authentication") or {}
    creds = item.get("credentials") or {}
    return (
        str(auth.get("kind") or "").casefold() == "oauth2"
        or isinstance(auth.get("oauth2"), dict)
        or str(creds.get("kind") or creds.get("type") or "").casefold() == "oauth2"
        or isinstance(creds.get("oauth2"), dict)
    )


def _authorize_mcp_endpoint(command, client, endpoints):
    from .custom import _arg_value

    selector = _arg_value(command.ctx.args.endpoint_id)
    if selector:
        matches = [item for item in endpoints if item.get("id") == selector]
        if not matches:
            matches = [item for item in endpoints if item.get("namespace") == selector]
    elif len(endpoints) == 1:
        matches = endpoints
    else:
        oauth_matches = [item for item in endpoints if _is_oauth2_mcp_endpoint(item)]
        matches = oauth_matches if len(oauth_matches) == 1 else []
    if len(matches) != 1 or not isinstance(matches[0].get("id"), str) or not matches[0]["id"]:
        available = [
            f"{item.get('namespace') or '<unnamed>'} ({item.get('id')})"
            for item in endpoints if isinstance(item, dict) and item.get("id")
        ]
        hint = f" Available endpoints: {', '.join(available)}." if available else ""
        raise InvalidArgumentValueError(
            f"Select one persisted endpoint with a server-generated ID using --endpoint-id.{hint}"
        )
    if any(
        key in matches[0]
        for key in ("credentials", "authentication", "mcp", "openApi", "kind")
    ) and not _is_oauth2_mcp_endpoint(matches[0]):
        raise InvalidArgumentValueError(
            f"Endpoint '{matches[0].get('namespace') or matches[0]['id']}' is not "
            "configured with OAuth 2.0 credentials."
        )
    endpoint_id = matches[0]["id"]
    try:
        result, _ = child_request(
            command, client, "AiGatewayToolServerResources_GetOauth2LoginLinks",
            {"endpointId": endpoint_id},
        )
    except (HttpResponseError, AzureResponseError, ResourceNotFoundError, HTTPError) as ex:
        status = getattr(ex, "status_code", None) or getattr(
            getattr(ex, "response", None), "status_code", None,
        )
        msg = str(ex)
        if status not in {404, 405} and not any(
            token in msg for token in ("404", "405", "NotFound", "MethodNotAllowed")
        ):
            raise
        operation, server_path = generated_route(
            "AIGatewayToolServer_Get", child_parameters(command),
            root_id=client.resource_id, cli_ctx=command.cli_ctx, api_version=client.version,
        )
        legacy_path = f"{server_path}/endpoints/{quote(endpoint_id, safe='')}/oauth2/getLoginLinks"
        try:
            ChildWriteOperation(
                command.ctx, "POST", legacy_path, {}, None, False, operation["api_version"],
            )()
        except (HttpResponseError, AzureResponseError, ResourceNotFoundError, HTTPError):
            raise ex
        result = command.ctx.new_rp_write_result
    if not result or not all(
        isinstance(result.get(field), str) and result[field]
        for field in ("loginLink", "redirectUri")
    ):
        raise AzureResponseError("OAuth login action omitted loginLink or redirectUri.")
    return result


def write_mcp(command, client, path):  # pylint: disable=too-many-branches
    from ._policies import (
        merge_policy_array,
        replace_policy_array,
        serialize_policies_for_api,
    )
    from .custom import (
        _arg_enabled,
        _arg_value,
        _argument_data,
        _properties_patch,
        _wire_object,
        _MCP_ENDPOINT_FIELDS,
    )
    from azure.cli.core.aaz import AAZUndefined

    name = command.name
    november = is_november_api(client.version)
    if name.endswith(" create"):
        if not getattr(command, "_explicit_gateway_target", False):
            client.get()  # Verify the parent before accepting a child 404 or accessing GitHub credentials.
        existing, _ = child_request(command, client, "AIGatewayToolServer_Get", missing_ok=True)
        if existing is not None:
            raise ResourceExistsError("This MCP registration already exists; use mcp update.")
        command.pre_operations()
        body = _properties_patch(command.ctx.args, (
            ("allow_list", "allowList"), ("blocked", "blocked"),
            ("description", "description"), ("display_name", "displayName"),
            ("failure_mode", "failureMode"), ("policies", "policies"),
            ("type", "type"), ("versions", "versions"),
            ("endpoints", "endpoints", _MCP_ENDPOINT_FIELDS),
        ))
        if "policies" in body["properties"]:
            body["properties"]["policies"] = serialize_policies_for_api(
                body["properties"]["policies"], api_version=client.version,
            )
        body["properties"]["endpoints"] = _mcp_endpoints([], body["properties"]["endpoints"], [])
        if november:
            body = serialize_tool_server_body(
                body,
                api_version=client.version,
                is_patch=False,
                default_failure_mode=_arg_value(getattr(command.ctx.args, "failure_mode", AAZUndefined)),
            )
        else:
            for endpoint in body["properties"].get("endpoints") or []:
                if not isinstance(endpoint, dict):
                    continue
                mode = endpoint.pop("mode", None)
                if mode in {"failOpen", "failClosed"}:
                    endpoint["required"] = mode == "failClosed"
        result, _ = child_request(command, client, "AIGatewayToolServer_CreateOrUpdate", body, {"If-None-Match": "*"})
    else:
        command.pre_operations()
        current, response = child_request(command, client, "AIGatewayToolServer_Get")
        endpoints = (current.get("properties") or {}).get("endpoints")
        if not isinstance(endpoints, list) or not all(isinstance(item, dict) for item in endpoints):
            raise AzureResponseError("The ToolServer GET omitted a valid endpoints array.")
        if name.endswith(" authorize") or name.endswith(" get-login-link"):
            return _authorize_mcp_endpoint(command, client, endpoints)
        etag = _etag(current, response, "ToolServer GET")
        supplied_etag = _arg_value(getattr(command.ctx.args, "if_match", AAZUndefined))
        if supplied_etag and supplied_etag != etag:
            raise InvalidArgumentValueError(
                "The supplied --if-match does not match the ToolServer GET; no write was sent."
            )
        if name.startswith("aigateway mcp source "):
            if name.endswith(" remove") and sum(
                endpoint.get("namespace") == _arg_value(command.ctx.args.namespace)
                for endpoint in endpoints
            ) > 1:
                raise InvalidArgumentValueError(
                    "The source namespace is ambiguous across endpoint IDs; "
                    "no secrets were read and no source mutation was sent."
                )
            desired = command._source_updates(endpoints)
            body = {"properties": {}}
        else:
            body = _properties_patch(command.ctx.args, (
                ("access_state", "accessState"),
                ("allow_list", "allowList"), ("blocked", "blocked"),
                ("description", "description"), ("display_name", "displayName"),
                ("failure_mode", "failureMode"), ("policies", "policies"),
                ("type", "type"), ("versions", "versions"),
            ))
            if "policies" in body["properties"]:
                try:
                    replace_policies = _arg_enabled(
                        getattr(
                            command.ctx.args,
                            "replace_policies",
                            AAZUndefined,
                        )
                    )
                    body["properties"]["policies"] = serialize_policies_for_api(
                        (
                            replace_policy_array(
                                body["properties"]["policies"],
                            )
                            if replace_policies
                            else merge_policy_array(
                                (current.get("properties") or {}).get(
                                    "policies"
                                )
                                or [],
                                body["properties"]["policies"],
                            )
                        ),
                        api_version=client.version,
                    )
                except ValueError as ex:
                    raise InvalidArgumentValueError(str(ex)) from ex
            elif _arg_enabled(
                getattr(
                    command.ctx.args,
                    "replace_policies",
                    AAZUndefined,
                )
            ):
                raise InvalidArgumentValueError(
                    "--replace-policies requires --policies."
                )
            desired = _argument_data(command.ctx.args.endpoints)
            if desired != AAZUndefined:
                desired = _wire_object(desired, _MCP_ENDPOINT_FIELDS)
                if not november and any(
                    isinstance(item, dict) and "backendAuthentication" in item for item in desired or []
                ):
                    raise InvalidArgumentValueError("backendAuthentication requires the GA gateway API.")
        if desired != AAZUndefined:
            secrets, secret_response = child_request(command, client, "AIGatewayToolServer_ListSecrets")
            if not isinstance(secrets, dict) or not isinstance(secrets.get("endpoints"), list):
                raise AzureResponseError("ToolServer listSecrets omitted its endpoints array; no write was sent.")
            secret_etag = _optional_etag(secrets, secret_response, "ToolServer listSecrets")
            if secret_etag is not None:
                if secret_etag != etag:
                    raise AzureResponseError("The ToolServer changed while secrets were read; no write was sent.")
            elif november:
                current_after, response_after = child_request(command, client, "AIGatewayToolServer_Get")
                if _etag(current_after, response_after, "MCP server GET") != etag:
                    raise AzureResponseError("The ToolServer changed while secrets were read; no write was sent.")
            else:
                raise AzureResponseError("The ToolServer listSecrets omitted its ETag; no conditional write was sent.")
            body["properties"]["endpoints"] = _mcp_endpoints(endpoints, desired, secrets["endpoints"])
        if november:
            body = serialize_tool_server_body(
                body,
                api_version=client.version,
                is_patch=True,
                default_failure_mode=_arg_value(getattr(command.ctx.args, "failure_mode", AAZUndefined)),
            )
        else:
            for endpoint in body["properties"].get("endpoints") or []:
                if not isinstance(endpoint, dict):
                    continue
                mode = endpoint.pop("mode", None)
                if mode in {"failOpen", "failClosed"}:
                    endpoint["required"] = mode == "failClosed"
        result, _ = child_request(command, client, "AIGatewayToolServer_Update", body, {"If-Match": etag})
        if name.startswith("aigateway mcp source "):
            returned_endpoints = (
                (result.get("properties") or {}).get("endpoints")
                if isinstance(result, dict)
                else None
            )
            expected_endpoints = body["properties"]["endpoints"]
            return redact_secrets(
                returned_endpoints
                if isinstance(returned_endpoints, list) and len(returned_endpoints) == len(expected_endpoints)
                else expected_endpoints
            )
    if not result or not isinstance(result.get("properties"), dict):
        result, _ = child_request(command, client, "AIGatewayToolServer_Get")
    result["id"] = path
    result["properties"].setdefault("policies", [])
    return redact_secrets(result)


def _check_model_create(command, client, body):
    if command.name.endswith(" create"):
        from ._onboarding import model_create_difference
        from .custom import _model_create_supplied_fields

        current, _ = child_request(command, client, "AIGatewayModel_Get", missing_ok=True)
        if current is not None:
            difference = model_create_difference(
                current,
                body,
                _model_create_supplied_fields(command.ctx.args, body),
            )
            if difference:
                raise ResourceExistsError(
                    f"The model already exists and differs at '{difference}'. "
                    "Use az aigateway model update to change it."
                )
            return current
    return None


def _merge_provider_configuration(current, supplied):
    if not isinstance(supplied, dict):
        return deepcopy(supplied)
    merged = deepcopy(current) if isinstance(current, dict) else {}
    for key, value in supplied.items():
        existing = merged.get(key)
        if key == "authentication" and isinstance(existing, dict) and isinstance(value, dict):
            existing_kind = existing.get("kind")
            supplied_kind = value.get("kind", existing_kind)
            if (
                isinstance(existing_kind, str)
                and isinstance(supplied_kind, str)
                and existing_kind.casefold() != supplied_kind.casefold()
            ):
                merged[key] = deepcopy(value)
                continue
        if isinstance(existing, dict) and isinstance(value, dict):
            merged[key] = _merge_provider_configuration(existing, value)
        else:
            merged[key] = deepcopy(value)
    return merged


def _write_provider_body(command, client, args):  # pylint: disable=too-many-branches
    from .custom import _arg_value, _properties_patch, _PROVIDER_CONFIG_FIELDS

    is_create = command.name.endswith(" create")
    if is_create and not _arg_value(args.kind):
        raise InvalidArgumentValueError("--kind is required for direct provider creation.")
    spec = [
        ("custom", "custom", _PROVIDER_CONFIG_FIELDS),
        ("description", "description"),
        ("display_name", "displayName"),
        ("foundry", "foundry", _PROVIDER_CONFIG_FIELDS),
        ("kind", "kind"),
    ]
    if hasattr(args, "authentication"):
        spec.append(("authentication", "authentication"))
    body = _properties_patch(args, tuple(spec))
    props = body.get("properties") or {}
    if is_create:
        kind_val = str(props.get("kind") or "").strip()
        if kind_val.casefold() in {"github", "githubcopilot"} and not is_november_api(
            client.version
        ):
            raise InvalidArgumentValueError(
                "GitHub model providers require API version 2026-11-01."
            )
        if kind_val.casefold() == "foundry":
            foundry_cfg = props.get("foundry")
            if not isinstance(foundry_cfg, dict):
                raise InvalidArgumentValueError("--foundry is required when --kind is Foundry.")
            if not foundry_cfg.get("authentication") and not props.get("authentication"):
                raise InvalidArgumentValueError(
                    "Authentication is required for Foundry provider creation."
                )
        elif kind_val.casefold() == "custom":
            custom_cfg = props.get("custom")
            if not isinstance(custom_cfg, dict):
                raise InvalidArgumentValueError("--custom is required when --kind is Custom.")
            if not custom_cfg.get("authentication") and not props.get("authentication"):
                raise InvalidArgumentValueError(
                    "Authentication is required for Custom provider creation."
                )
    top_level_auth = props.get("authentication") is not None
    nested_auth = [
        props[field]["authentication"]
        for field in ("custom", "foundry")
        if isinstance(props.get(field), dict) and "authentication" in props[field]
    ]
    if (
        not is_create
        and not is_november_api(client.version)
        and (("authentication" in props and not top_level_auth) or any(
            auth is None for auth in nested_auth
        ))
    ):
        raise InvalidArgumentValueError(
            f"API version {client.version} does not support clearing provider "
            "authentication with null. Omit authentication to keep the current settings."
        )
    if top_level_auth and nested_auth:
        raise InvalidArgumentValueError(
            "Specify provider authentication either at the top level or "
            "inside --custom/--foundry, not both."
        )
    explicit_auth = top_level_auth or bool(nested_auth)
    current_properties = None
    if command.name.endswith(" update") and props:
        if (
            "custom" in props
            or "foundry" in props
            or "authentication" in props
        ):
            current, _ = child_request(command, client, "AIGatewayModelProvider_Get")
            current_properties = current.get("properties") or {}
            for field in ("custom", "foundry"):
                if field in props:
                    props[field] = _merge_provider_configuration(
                        current_properties.get(field), props[field],
                    )
                    if top_level_auth and isinstance(props[field], dict):
                        props[field].pop("authentication", None)
                    if not is_november_api(client.version) and isinstance(props[field], dict):
                        ep = props[field].get("endpoint")
                        if isinstance(ep, dict) and isinstance(ep.get("url"), str):
                            props[field]["endpoint"] = ep["url"]
    if is_november_api(client.version):
        try:
            body = serialize_model_provider_body(
                body,
                api_version=client.version,
                is_patch=command.name.endswith(" update"),
                current_properties=current_properties,
            )
        except ValueError as ex:
            raise InvalidArgumentValueError(str(ex)) from ex
        if command.name.endswith(" update") and not explicit_auth:
            body["properties"].pop("authentication", None)
    else:
        try:
            body = serialize_model_provider_body(
                body,
                api_version=client.version,
                is_patch=command.name.endswith(" update"),
                current_properties=current_properties,
            )
        except ValueError as ex:
            raise InvalidArgumentValueError(str(ex)) from ex
    return body


def _list_provider_aliases(command, list_path, api_version):
    from ._model_alias import validate_continuation

    aliases = []
    seen = {
        (list_path.rstrip("/").casefold(), urlencode([("api-version", api_version)])),
    }
    next_path = list_path
    first_page = True
    while next_path:
        ChildWriteOperation(
            command.ctx, "GET", next_path,
            missing_ok=first_page, version=api_version, polling=first_page,
        )()
        listing = command.ctx.new_rp_write_result
        if listing is None and first_page:
            return []
        first_page = False
        page = listing.get("value") if isinstance(listing, dict) else None
        next_link = (
            listing["nextLink"] if isinstance(listing, dict) and "nextLink" in listing
            else (listing.get("@odata.nextLink") if isinstance(listing, dict) else None)
        )
        if not isinstance(page, list) or (
            next_link is not None and (not isinstance(next_link, str) or not next_link.strip())
        ):
            raise AzureResponseError("New-RP collection requires value[] and an optional nextLink.")
        aliases.extend(page)
        if not next_link:
            break
        validate_continuation(command.cli_ctx, next_link, list_path, api_version)
        parts = urlsplit(next_link)
        query = parse_qs(parts.query, keep_blank_values=True)
        raw_query = parts.query
        if raw_query and "api-version" not in query:
            raw_query = f"{raw_query}&api-version={api_version}"
            query["api-version"] = [api_version]
        elif not raw_query:
            raw_query = urlencode([("api-version", api_version)])
            query["api-version"] = [api_version]
        key = (
            parts.path.rstrip("/").casefold(),
            urlencode(sorted((name, sorted(values)) for name, values in query.items()), doseq=True),
        )
        if key in seen:
            raise AzureResponseError(
                "The alias continuation repeated an earlier page; no further request was sent."
            )
        seen.add(key)
        next_path = f"{parts.path}?{raw_query}"
    return aliases


def _resolve_private_endpoint_connection(  # pylint: disable=too-many-branches
    command, client, allow_missing=False,
):
    """Resolve a service connection from its own name or backing endpoint."""
    from .custom import _arg_value
    from ._model_alias import validate_continuation

    selector = _arg_value(command.ctx.args.connection_name)
    if not isinstance(selector, str) or not selector:
        raise InvalidArgumentValueError("--name requires a connection or private endpoint selector.")
    endpoint_match = PRIVATE_ENDPOINT_ID.fullmatch(selector)
    exact_child_id = _arg_value(getattr(command.ctx.args, "target_from_ids", None))
    direct_current = None
    if endpoint_match is None and "/" not in selector:
        current, _ = child_request(
            command,
            client,
            "AIGatewayPrivateEndpointConnection_Get",
            missing_ok=True,
        )
        if current is not None:
            if exact_child_id:
                command.ctx.private_endpoint_connection_resolved = True
                return current
            direct_current = current
        if exact_child_id:
            if allow_missing:
                return None
            raise ResourceNotFoundError(
                "The selected private endpoint connection does not exist."
            )
    operation, collection_path = generated_route(
        "AIGatewayPrivateEndpointConnection_List",
        child_parameters(command),
        root_id=client.resource_id,
        cli_ctx=command.cli_ctx,
        api_version=client.version,
    )
    matches = []
    next_path = collection_path
    seen = set()
    while next_path:
        if next_path in seen:
            raise AzureResponseError(
                "Private endpoint connection continuation repeated an earlier page."
            )
        seen.add(next_path)
        ChildWriteOperation(
            command.ctx,
            "GET",
            next_path,
            version=operation["api_version"],
        )()
        page = command.ctx.new_rp_write_result
        values = page.get("value") if isinstance(page, dict) else None
        next_link = page.get("nextLink") if isinstance(page, dict) else None
        if not isinstance(values, list) or (
            next_link is not None and not isinstance(next_link, str)
        ):
            raise AzureResponseError(
                "Private endpoint connection list requires value[] and an optional nextLink."
            )
        for item in values:
            if not isinstance(item, dict):
                raise AzureResponseError("Private endpoint connection list contains a non-object.")
            resource_id = item.get("id")
            prefix = client.resource_id + "/privateEndpointConnections/"
            if (
                not isinstance(resource_id, str)
                or not resource_id.casefold().startswith(prefix.casefold())
                or "/" in resource_id[len(prefix):]
            ):
                raise AzureResponseError(
                    "Private endpoint connection response is outside the selected gateway."
                )
            private_endpoint_id = (
                (item.get("properties") or {}).get("privateEndpoint") or {}
            ).get("id")
            if endpoint_match is not None:
                matched = (
                    isinstance(private_endpoint_id, str)
                    and private_endpoint_id.casefold() == selector.casefold()
                )
            else:
                matched = (
                    isinstance(private_endpoint_id, str)
                    and private_endpoint_id.rsplit("/", 1)[-1].casefold()
                    == selector.casefold()
                )
            if matched:
                matches.append(item)
        if next_link:
            validate_continuation(
                command.cli_ctx,
                next_link,
                collection_path,
                operation["api_version"],
            )
            parts = urlsplit(next_link)
            next_path = parts.path + (f"?{parts.query}" if parts.query else "")
        else:
            next_path = None
    if direct_current is not None:
        direct_id = direct_current.get("id")
        if any(item.get("id") != direct_id for item in matches):
            raise InvalidArgumentValueError(
                "This name identifies a service connection and a different "
                "backing private endpoint. Use a full service connection ID "
                "or full backing private endpoint ID."
            )
        command.ctx.private_endpoint_connection_resolved = True
        return direct_current
    if not matches:
        if allow_missing:
            return None
        raise ResourceNotFoundError(
            "No private endpoint connection matches the selected backing private endpoint."
        )
    if len(matches) != 1:
        raise InvalidArgumentValueError(
            "Multiple private endpoint connections match this name. "
            "Use the full backing private endpoint ID or service connection ID."
        )
    command.ctx.args.connection_name = matches[0]["id"].rsplit("/", 1)[-1]
    command.ctx.private_endpoint_connection_resolved = True
    return matches[0]


def _cleanup_provider_aliases(command, client):
    from ._model_alias import validate_alias_name

    params = child_parameters(command)
    provider_name = params.get("providerName")
    if not provider_name:
        return
    prefix = f"{client.resource_id}/workspaces/default/modelProviders/{provider_name}/models/".casefold()
    operation, list_path = generated_route(
        "AIGatewayModelAlias_List", params, root_id=client.resource_id,
        cli_ctx=command.cli_ctx, api_version=client.version,
    )
    aliases = _list_provider_aliases(command, list_path, operation["api_version"])
    if not aliases:
        return
    for item in aliases:
        if not isinstance(item, dict):
            continue
        backends = (item.get("properties") or {}).get("backendModels")
        if not isinstance(backends, list):
            continue
        if not any(
            isinstance(entry, dict)
            and isinstance(entry.get("resourceId"), str)
            and entry["resourceId"].casefold().startswith(prefix)
            for entry in backends
        ):
            continue
        alias_name = item.get("name") or (item.get("id") or "").rsplit("/", 1)[-1]
        if not alias_name:
            continue
        validate_alias_name(alias_name)
        current, get_response = child_request(
            command, client, "AIGatewayModelAlias_Get",
            missing_ok=True, parameters={"modelAliasName": alias_name},
        )
        if current is None:
            continue
        etag = _etag(current, get_response, "model alias GET")
        current_backends = (current.get("properties") or {}).get("backendModels") or []
        remaining = [
            entry for entry in current_backends
            if not (
                isinstance(entry, dict)
                and isinstance(entry.get("resourceId"), str)
                and entry["resourceId"].casefold().startswith(prefix)
            )
        ]
        if remaining:
            child_request(
                command, client, "AIGatewayModelAlias_Update",
                {"properties": {"backendModels": remaining}},
                headers={"If-Match": etag},
                parameters={"modelAliasName": alias_name},
            )
        else:
            child_request(
                command, client, "AIGatewayModelAlias_Delete",
                headers={"If-Match": etag},
                parameters={"modelAliasName": alias_name},
            )


def write_child(command, client):  # pylint: disable=too-many-branches
    from .custom import (
        _arg_value,
        _default_supported_endpoints_for_model,
        _normalize_model_deployment,
        _properties_patch,
        _MODEL_DEPLOYMENT_FIELDS,
    )
    from ._policies import (
        POLICY_TYPE_LABELS,
        apply_policy_updates,
        missing_policy_types,
        serialize_policies_for_api,
    )

    name = command.name
    args = command.ctx.args
    if (
        name.startswith("aigateway network private-endpoint-connection ")
        and not name.endswith(" list")
    ):
        _resolve_private_endpoint_connection(command, client)
    if name.startswith("aigateway model-alias "):
        from ._model_alias import write_alias

        return write_alias(command, client)
    if name.startswith("aigateway model policy "):
        updates = command.policy_updates()
        current, response = child_request(command, client, "AIGatewayModel_Get")
        existing_policies = (current.get("properties") or {}).get("policies") or []
        if (
            name == "aigateway model policy set-token-limit"
            and any(
                isinstance(policy, dict)
                and policy.get("type") == "tokenLimit"
                for policy in existing_policies
            )
        ):
            logger.warning(
                "The existing token limit policy will be updated."
            )
        etag = _etag(current, response, "model")
        if isinstance(updates, set):
            missing = missing_policy_types(existing_policies, updates)
            if len(missing) == len(updates):
                for policy_type in missing:
                    logger.warning(
                        "No %s policy is configured. No changes were made.",
                        POLICY_TYPE_LABELS.get(policy_type, policy_type),
                    )
                return redact_secrets(existing_policies)
            for policy_type in missing:
                logger.warning(
                    "No %s policy is configured.",
                    POLICY_TYPE_LABELS.get(policy_type, policy_type),
                )
        try:
            policies = serialize_policies_for_api(
                apply_policy_updates(existing_policies, updates),
                api_version=client.version,
            )
        except ValueError as ex:
            raise InvalidArgumentValueError(str(ex)) from ex
        result, _ = child_request(
            command, client, "AIGatewayModel_Update",
            {"properties": {"policies": policies}}, {"If-Match": etag},
        )
        return redact_secrets((result.get("properties") or {}).get("policies", policies) if result else policies)
    if name.startswith("aigateway policy "):
        updates = command.policy_updates()
        current, response = child_request(command, client, "AIGatewayWorkspace_Get")
        existing_policies = (current.get("properties") or {}).get("policies") or []
        if isinstance(updates, dict):
            for policy_type in ("tokenLimit", "requestRateLimit", "costLimit"):
                policy = updates.get(policy_type)
                if policy is not None:
                    policy["scope"] = "workspace"
        etag = _optional_etag(current, response, "workspace")
        if isinstance(updates, set):
            missing = missing_policy_types(existing_policies, updates)
            if len(missing) == len(updates):
                for policy_type in missing:
                    logger.warning(
                        "No %s policy is configured. No changes were made.",
                        POLICY_TYPE_LABELS.get(policy_type, policy_type),
                    )
                return redact_secrets(existing_policies)
            for policy_type in missing:
                logger.warning(
                    "No %s policy is configured.",
                    POLICY_TYPE_LABELS.get(policy_type, policy_type),
                )
        try:
            policies = serialize_policies_for_api(
                apply_policy_updates(existing_policies, updates),
                api_version=client.version,
            )
        except ValueError as ex:
            raise InvalidArgumentValueError(str(ex)) from ex
        result, _ = child_request(
            command, client, "AIGatewayWorkspace_Update",
            {"properties": {"policies": policies}},
            {"If-Match": etag} if etag else None,
        )
        return redact_secrets(
            (result.get("properties") or {}).get("policies", policies)
            if result
            else policies
        )
    path = child_path(command, client)
    if name.endswith(" delete"):
        if name == "aigateway model-provider delete":
            _cleanup_provider_aliases(command, client)
        if (
            name.startswith("aigateway network private-endpoint-connection ")
            and command.ctx.lro_no_wait
        ):
            ChildWriteOperation(
                command.ctx,
                "DELETE",
                path,
                version=client.version,
            )()
            return None
        child_request(command, client, child_operation_id(command, "Delete"))
        return None
    if name in {
        "aigateway network private-endpoint-connection approve",
        "aigateway network private-endpoint-connection reject",
    }:
        body = {
            "id": path,
            "properties": {
                "privateLinkServiceConnectionState": {
                    "status": command._STATUS,  # pylint: disable=protected-access
                    "description": (
                        _arg_value(args.description)
                        or command._DEFAULT_DESCRIPTION  # pylint: disable=protected-access
                    ),
                }
            },
        }
        if command.ctx.lro_no_wait:
            ChildWriteOperation(
                command.ctx,
                "PUT",
                path,
                body,
                version=client.version,
            )()
            return None
        result, _ = child_request(
            command,
            client,
            "AIGatewayPrivateEndpointConnection_CreateOrUpdate",
            body,
        )
        if not result or not isinstance(result.get("properties"), dict):
            result, _ = child_request(
                command,
                client,
                "AIGatewayPrivateEndpointConnection_Get",
            )
        if not isinstance(result, dict):
            raise AzureResponseError("The child write has no authoritative resource response.")
        result["id"] = path
        return redact_secrets(result)
    if name.startswith("aigateway mcp "):
        return write_mcp(command, client, path)
    if name == "aigateway telemetry-exporter create":
        existing, _ = child_request(
            command, client, "AIGatewayTelemetryExporter_Get", missing_ok=True,
        )
        if existing is not None:
            raise ResourceExistsError(
                "The telemetry exporter already exists; use telemetry-exporter update."
            )
    if name.startswith("aigateway telemetry-exporter ") and not name.endswith(
        (" list", " show", " delete")
    ):
        spec = [
            ("kind", "kind"),
            ("application_insights", "applicationInsights"),
            ("open_telemetry", "openTelemetry"),
            ("payload_capture", "payloadCapture"),
            ("telemetry", "telemetry"),
        ]
        if hasattr(args, "authentication"):
            spec.append(("authentication", "authentication"))
        body = _properties_patch(args, tuple(spec))
        if not body["properties"]:
            raise InvalidArgumentValueError(
                "Specify at least one telemetry exporter property."
            )
        is_patch = name.endswith(" update")
        if is_november_api(client.version):
            body = serialize_telemetry_exporter_body(
                body, api_version=client.version, is_patch=is_patch,
            )
        action = "Update" if is_patch else "CreateOrUpdate"
        result, _ = child_request(
            command, client, "AIGatewayTelemetryExporter_" + action, body,
        )
        if not result or not isinstance(result.get("properties"), dict):
            result, _ = child_request(command, client, "AIGatewayTelemetryExporter_Get")
        if not isinstance(result, dict):
            raise AzureResponseError(
                "The telemetry exporter write has no authoritative resource response."
            )
        result["id"] = path
        return redact_secrets(result)
    if name == "aigateway api-key update":
        body = _properties_patch(args, (
            ("display_name", "displayName"),
            ("state", "state"),
            ("expiration_date", "expirationDate"),
            ("primary_key", "primaryKey"),
            ("secondary_key", "secondaryKey"),
        ))
        if not body["properties"]:
            raise InvalidArgumentValueError(
                "Specify at least one API key property to update."
            )
        result, _ = child_request(command, client, "AIGatewayApiKey_Update", body)
        if not result or not isinstance(result.get("properties"), dict):
            result, _ = child_request(command, client, "AIGatewayApiKey_Get")
        if not isinstance(result, dict):
            raise AzureResponseError(
                "The API key update has no authoritative resource response."
            )
        result["id"] = path
        return redact_secrets(result)
    if name.endswith(" list-secrets"):
        payload, _ = child_request(command, client, "AIGatewayApiKey_ListSecrets", {})
        if not isinstance(payload, dict):
            raise AzureResponseError("API key listSecrets returned no secret envelope.")
        nested = payload.get("properties") or {}
        result = {
            "primaryKey": payload.get("primaryKey") or payload.get("primaryValue")
            or nested.get("primaryKey") or nested.get("primaryValue"),
            "secondaryKey": payload.get("secondaryKey") or payload.get("secondaryValue")
            or nested.get("secondaryKey") or nested.get("secondaryValue"),
        }
        target = payload.get("target")
        if target in {"Primary", "Secondary"} and payload.get("value"):
            result["primaryKey" if target == "Primary" else "secondaryKey"] = payload["value"]
        if not any(isinstance(value, str) and value for value in result.values()):
            raise AzureResponseError("API key listSecrets omitted every supported secret value field.")
        return result
    if name.endswith(" regenerate") or name.endswith(("regenerate-primary-key", "regenerate-secondary-key")):
        key_type = _arg_value(args.key_type) if name.endswith(" regenerate") else (
            "secondary" if name.endswith("regenerate-secondary-key") else "primary"
        )
        if key_type not in {"primary", "secondary"}:
            raise InvalidArgumentValueError("--key-type must be primary or secondary; no rotation was sent.")
        child_request(command, client, "AIGatewayApiKey_Regenerate" + key_type.capitalize() + "Key")
        return None
    if name.startswith("aigateway model-provider "):
        body = _write_provider_body(command, client, args)
    elif name.startswith("aigateway model "):
        creating = name.endswith(" create")
        foundry_resource_id = _arg_value(
            getattr(args, "foundry_resource_id", None)
        )
        if (
            creating
            and foundry_resource_id is not None
            and not foundry_resource_id.strip()
        ):
            raise InvalidArgumentValueError(
                "--foundry-resource-id cannot be empty."
            )
        if creating and _arg_value(args.deployment):
            raise InvalidArgumentValueError(
                "--deployment requires --foundry-resource-id. Use --deployment-config for low-level registration."
            )
        if not _arg_value(args.provider_name) or (creating and not _arg_value(args.model_name)):
            raise InvalidArgumentValueError("--provider-name and --name are required for low-level registration.")
        if creating and _arg_value(args.deployment_config) is None:
            raise InvalidArgumentValueError("--deployment-config is required for low-level registration.")
        body = _properties_patch(args, (
            ("api_format", "apiFormat"),
            ("deployment_config" if creating else "deployment", "deployment", _MODEL_DEPLOYMENT_FIELDS),
            ("description", "description"), ("display_name", "displayName"),
            ("endpoints", "endpoints", {"api": ("api", None), "path": ("path", None)}),
            ("supported_endpoints", "supportedEndpoints"),
        ))
        properties = body["properties"]
        try:
            validate_model_endpoints(properties.get("endpoints"))
        except ValueError as ex:
            raise InvalidArgumentValueError(str(ex)) from ex
        if properties.get("endpoints") is not None and not is_november_api(client.version):
            raise InvalidArgumentValueError(
                "--endpoints is supported only with API version 2026-11-01; no request was sent."
            )
        deployment = _normalize_model_deployment(
            properties.get("deployment"),
            fallback_model_name=_arg_value(args.model_name) if creating else None,
        )
        if creating:
            if not properties.get("apiFormat"):
                properties["apiFormat"] = (
                    _arg_value(args.api_format) or "OpenAIChatCompletions"
                )
            if "supportedEndpoints" not in properties and "endpoints" not in properties:
                properties["supportedEndpoints"] = _default_supported_endpoints_for_model(
                    properties["apiFormat"],
                    deployment=deployment,
                )
        policies = _arg_value(args.policies)
        if policies is not None:
            body["properties"]["policies"] = serialize_policies_for_api(
                policies, api_version=client.version,
            )
        body = serialize_model_body(body, api_version=client.version)
        current_model = _check_model_create(command, client, body)
        if current_model is not None:
            current_model["id"] = path
            return redact_secrets(current_model)
    else:
        body = _properties_patch(args, (("display_name", "displayName"), ("state", "state")))
        if name == "aigateway api-key create":
            body["properties"].setdefault(
                "displayName",
                _arg_value(args.api_key_name),
            )
    action = "Update" if name.endswith(" update") else "CreateOrUpdate"
    result, _ = child_request(command, client, child_operation_id(command, action), body)
    if not result or not isinstance(result.get("properties"), dict):
        result, _ = child_request(command, client, child_operation_id(command, "Get"))
    if not isinstance(result, dict):
        raise AzureResponseError("The child write has no authoritative resource response.")
    if name == "aigateway api-key create":
        requested_display_name = body["properties"].get("displayName")
        properties = result.get("properties")
        if requested_display_name is not None and isinstance(properties, dict):
            display_name = properties.get("displayName")
            if (
                not isinstance(display_name, str)
                or not display_name.strip()
                or display_name.casefold() == "all apis subscription"
            ):
                properties["displayName"] = requested_display_name
    result["id"] = path
    return redact_secrets(result)


def _child_route_pattern(command, client, path, collection):
    name = command.name
    expected_suffix = path[len(client.resource_id):]
    if name == "aigateway model list" and expected_suffix.casefold() == "/workspaces/default/models":
        return r"/workspaces/default/modelproviders/[^/?#]+/models/[^/?#]+"
    if collection:
        return re.escape(expected_suffix) + r"/[^/?#]+"
    params = child_parameters(command)
    if name.startswith("aigateway network private-endpoint-connection "):
        target = f"/privateEndpointConnections/{quote(params['connectionName'] or '', safe='')}"
    elif name.startswith("aigateway network private-link-resource "):
        target = "/privateLinkResources/Gateway"
    elif name.startswith("aigateway model-provider "):
        target = f"/workspaces/default/modelProviders/{quote(params['providerName'] or '', safe='')}"
    elif name.startswith("aigateway model "):
        target = (
            f"/workspaces/default/modelProviders/{quote(params['providerName'] or '', safe='')}"
            f"/models/{quote(params['modelName'] or '', safe='')}"
        )
    elif name.startswith("aigateway telemetry-exporter "):
        target = (
            f"/workspaces/default/telemetryExporters/"
            f"{quote(params['telemetryExporterName'] or '', safe='')}"
        )
    elif name.startswith("aigateway policy "):
        target = "/workspaces/default"
    else:
        target = f"/workspaces/default/toolServers/{quote(params['toolServerName'] or '', safe='')}"
    return re.escape(target)


def read_child(command, client):
    from .custom import _arg_value

    args = command.ctx.args
    for flag in ("top", "skip_token"):
        if hasattr(args, flag) and _arg_value(getattr(args, flag)) is not None:
            raise InvalidArgumentValueError(
                "New-RP child --top/--skip-token service semantics are unconfirmed. "
                "Use --max-items/--next-token. No child GET was sent."
            )
    name = command.name
    if (
        name.startswith("aigateway network private-endpoint-connection ")
        and not name.endswith(" list")
    ):
        _resolve_private_endpoint_connection(command, client)
    if (
        name == "aigateway model-alias list"
        and _arg_value(args.pagination_token) is not None
        and _arg_value(args.pagination_limit) is None
    ):
        raise InvalidArgumentValueError(
            "--next-token resumes a paged listing and requires --max-items; "
            "without it the token would be ignored. No request was sent."
        )
    collection = name.endswith(" list") and name not in {
        "aigateway model policy list", "aigateway policy list", "aigateway mcp source list",
    }
    if (
        name == "aigateway model list"
        and _arg_value(args.provider_name)
    ):
        child_request(
            command,
            client,
            "AIGatewayModelProvider_Get",
        )
    operation, path = generated_route(
        child_operation_id(command, "List" if collection else "Get"),
        child_parameters(command), root_id=client.resource_id,
        cli_ctx=command.cli_ctx, api_version=client.version,
    )
    if operation["method"] != "GET":
        raise AzureResponseError("A child read requires its generated GET operation; no request was sent.")
    command.ctx.new_rp_read_method = operation["method"]
    command.ctx.new_rp_read_version = operation["api_version"]
    command.ctx.new_rp_read_path = path
    is_alias = name.startswith("aigateway model-alias ")
    if is_alias:
        from ._model_alias import selected_alias_path

        alias_scope = selected_alias_path(client.resource_id, None if collection else _arg_value(args.alias_name))
    if collection:
        command.ctx.new_rp_alias_collection = path
    route_pattern = _child_route_pattern(command, client, path, collection)

    def anchor(item):
        if not isinstance(item, dict):
            raise AzureResponseError("New-RP child collection contains a non-object.")
        result = dict(item)
        resource_id = result.get("id")
        if is_alias:
            from ._model_alias import verify_alias_id

            verify_alias_id(resource_id, alias_scope, collection)
            return redact_secrets(result)
        if name.startswith("aigateway api-key "):
            if not isinstance(result.get("name"), str) or not result["name"]:
                raise AzureResponseError("New-RP key metadata omitted its resource name.")
            key_id = client.resource_id + "/apiKeys/" + quote(result["name"], safe="")
            if (resource_id is not None and (
                not isinstance(resource_id, str) or resource_id.casefold() != key_id.casefold()
            )) or (not collection and key_id.casefold() != path.casefold()):
                raise AzureResponseError("New-RP key response is outside the selected gateway.")
            result["id"] = key_id
        else:
            if not isinstance(resource_id, str):
                raise AzureResponseError("New-RP child response omitted its ARM ID.")
            try:
                old_root, _ = gateway_id(resource_id)
            except InvalidArgumentValueError as ex:
                raise AzureResponseError("New-RP child response contains an invalid ARM ID.") from ex
            if tuple(part.casefold() for part in ROOT_ID.fullmatch(old_root).group(1, 2, 4)) != tuple(
                part.casefold() for part in ROOT_ID.fullmatch(client.resource_id).group(1, 2, 4)
            ):
                raise AzureResponseError("New-RP child response is outside the selected gateway.")
            suffix = resource_id[len(old_root):]
            if name.startswith("aigateway model ") and suffix.lower().startswith("/modelproviders/"):
                suffix = "/workspaces/default" + suffix
            if (
                not name.startswith((
                    "aigateway network private-endpoint-connection ",
                    "aigateway network private-link-resource ",
                ))
                and suffix.casefold() != "/workspaces/default"
                and not suffix.lower().startswith("/workspaces/default/")
            ):
                raise AzureResponseError("New-RP child response is outside the default workspace.")
            if not re.fullmatch(route_pattern, suffix, re.IGNORECASE):
                raise AzureResponseError("New-RP child response is outside the requested route.")
            result["id"] = client.resource_id + suffix
        return redact_secrets(result)

    def execute():
        ChildReadOperation(ctx=command.ctx)()

    def output():
        page = command.ctx.new_rp_read_result
        values = page.get("value")
        next_link = page.get("nextLink")
        if not isinstance(values, list) or (next_link is not None and not isinstance(next_link, str)):
            raise AzureResponseError("New-RP collection requires value[] and an optional nextLink.")
        if next_link:
            from ._model_alias import validate_continuation

            validate_continuation(command.cli_ctx, next_link, path, operation["api_version"])
        result = [anchor(item) for item in values]
        if name == "aigateway model list":
            kind = _arg_value(args.model_type)
            if kind:
                result = [
                    item for item in result
                    if str((item.get("properties") or {}).get("providerKind", "")).casefold()
                    == kind.casefold()
                ]
        return result, next_link

    if collection:
        return command.build_paging(execute, output)
    execute()
    result = anchor(command.ctx.new_rp_read_result)
    if name in {
        "aigateway model policy list", "aigateway policy list",
        "aigateway mcp source list",
    }:
        field = (
            "endpoints" if name.startswith("aigateway mcp ")
            else "policies"
        )
        values = (result.get("properties") or {}).get(field, [])
        if not isinstance(values, list):
            raise AzureResponseError(f"New-RP child {field} must be an array.")
        return values
    if name == "aigateway mcp show":
        properties = result.get("properties")
        if isinstance(properties, dict):
            policies = properties.get("policies")
            if policies is None:
                properties["policies"] = []
            elif not isinstance(policies, list):
                raise AzureResponseError(
                    "New-RP child policies must be an array."
                )
    return result


def resolve_target(command, command_args, creating=False):  # pylint: disable=too-many-branches
    from azure.cli.core.aaz import AAZCommand
    from .custom import _arg_value, _reject_empty_foundry_resource_id

    if command.name in {
        "aigateway model create",
        "aigateway model-provider create",
        "aigateway model-provider import",
    }:
        _reject_empty_foundry_resource_id(
            command_args.get("foundry_resource_id")
        )
    create_ids = _arg_value(command_args.get("ids"))
    if command.name.endswith(" create") and create_ids:
        root, names = _parse_create_child_id(command.name, create_ids)
        command_args["gateway_resource_id"] = root
        command_args.update(names)
    selected_gateway_id = _arg_value(command_args.get("gateway_id"))
    if isinstance(selected_gateway_id, str):
        has_child_ids = bool(
            _arg_value(command_args.get("ids"))
            or command_args.get("_ids")
            or _arg_value(command_args.get("target_from_ids"))
        )
        explicit_name = _arg_value(command_args.get("gateway_name"))
        raw_group = command_args.get("resource_group")
        explicit_group = _arg_value(command_args.get("resource_group"))
        if (
            not has_child_ids
            and (
                (explicit_group and not isinstance(raw_group, _DefaultStr))
                or (explicit_name and not isinstance(explicit_name, _DefaultStr))
            )
        ):
            raise InvalidArgumentValueError(
                "--gateway-id cannot be combined with --resource-group or --gateway-name."
            )
        root, new = gateway_id(selected_gateway_id)
        if not new or root != selected_gateway_id:
            raise InvalidArgumentValueError(
                "--gateway-id must be an exact Microsoft.ApiManagement/aigateways root ID."
            )
    AAZCommand._handler(command, command_args)  # pylint: disable=protected-access
    selected_child_root = _arg_value(
        getattr(command.ctx.args, "gateway_resource_id", None)
    ) or _arg_value(command_args.get("gateway_resource_id"))
    child_roots = (
        selected_child_root
        if isinstance(selected_child_root, list)
        else [selected_child_root]
    )
    if selected_gateway_id and any(
        isinstance(child_root, str)
        and child_root.casefold() != selected_gateway_id.casefold()
        for child_root in child_roots
    ):
        raise InvalidArgumentValueError(
            "--gateway-id conflicts with the parent gateway selected by "
            "--ids; no request was sent."
        )
    explicit = (
        selected_gateway_id
        or selected_child_root
    )
    name = _arg_value(command.ctx.args.gateway_name) if not explicit else None
    resource_group = _arg_value(command.ctx.args.resource_group) if not explicit else None
    if not explicit and (not name or not resource_group):
        raise InvalidArgumentValueError(
            "Specify --gateway-name and --resource-group, configure aigateway/group defaults, "
            "or pipe resources with ARM ids; no request was sent."
        )
    if command.name.startswith("aigateway model policy ") and command.name != "aigateway model policy list":
        command.policy_updates()
    if command.name.startswith("aigateway model-alias ") and hasattr(command.ctx.args, "alias_name"):
        if hasattr(command, "require_alias_name"):
            command.require_alias_name()
        alias_name = _arg_value(command.ctx.args.alias_name)
        if alias_name is not None:
            from ._model_alias import validate_alias_name

            validate_alias_name(alias_name)
    if hasattr(command.ctx.args, "endpoint_id"):
        endpoint_id = _arg_value(command.ctx.args.endpoint_id)
        if endpoint_id is not None and (
            not isinstance(endpoint_id, str)
            or not 1 <= len(endpoint_id) <= 128
            or not re.fullmatch(r"^(?!\.{1,2}$)[a-zA-Z0-9_.()-]+$", endpoint_id)
        ):
            raise InvalidArgumentValueError(
                f"Invalid --endpoint-id '{endpoint_id}'."
            )
    if explicit:
        client = GatewayRootClient(command.cli_ctx, explicit)
        command._explicit_gateway_target = True  # pylint: disable=protected-access
        if getattr(command.cli_ctx, "data", None) is not None:
            command.cli_ctx.data["subscription_id"] = client.subscription
        return client
    if creating and name.startswith("/"):
        root, _ = gateway_id(name)
        match = ROOT_ID.fullmatch(root)
        if match.group(2).lower() != resource_group.lower():
            raise InvalidArgumentValueError(
                "The resource group must match the explicit gateway ARM ID."
            )
        command_args["gateway_name"] = match.group(4)
        command_args["subscription"] = match.group(1)
        if getattr(command.cli_ctx, "data", None) is not None:
            command.cli_ctx.data["subscription_id"] = match.group(1)
        return GatewayRootClient(command.cli_ctx, root)
    base = (
        f"/subscriptions/{command.ctx.subscription_id}"
        f"/resourceGroups/{resource_group}/providers/Microsoft.ApiManagement/"
    )
    if creating:
        return GatewayRootClient(command.cli_ctx, base + "aigateways/" + name)
    for family in ("aigateways", "service"):
        client = GatewayRootClient(command.cli_ctx, base + family + "/" + name)
        try:
            client.get()
        except HTTPError as ex:
            if ex.response.status_code != 404:
                raise
        else:
            return client
    raise ResourceNotFoundError("No AI Gateway exists at the specified scope and name.")


def _resolve_subscription(cli_ctx, value):
    if not value:
        return None
    text = str(value)
    target = text.casefold()
    try:
        from azure.cli.core._profile import Profile

        subscriptions = Profile(cli_ctx=cli_ctx).load_cached_subscriptions() or []
    except Exception:  # pylint: disable=broad-except
        return text
    for sub in subscriptions:
        sub_id = sub.get("id")
        if sub_id and sub_id.casefold() == target:
            return sub_id
    name_matches = [
        sub["id"]
        for sub in subscriptions
        if sub.get("id")
        and isinstance(sub.get("name"), str)
        and sub["name"].casefold() == target
    ]
    if len(name_matches) == 1:
        return name_matches[0]
    if len(name_matches) > 1:
        raise InvalidArgumentValueError(
            f"Multiple subscriptions found with name '{text}'. "
            "Specify the subscription ID with --subscription."
        )
    return text


def _configured_subscription(cli_ctx):
    config = getattr(cli_ctx, "config", None)
    if config is None:
        return None
    original = getattr(config, "use_local_config", None)
    try:
        config.use_local_config = True
        return config.get(config.defaults_section_name, "subscription", None)
    except Exception:  # pylint: disable=broad-except
        return None
    finally:
        if original is not None:
            config.use_local_config = original


def _new_network_output(resource):
    properties = (
        resource.get("properties")
        if isinstance(resource, dict)
        and isinstance(resource.get("properties"), dict)
        else {}
    )
    backend = properties.get("backend")
    backend = deepcopy(backend) if isinstance(backend, dict) else {}
    if "subnet" not in backend:
        backend["subnet"] = None
    return {
        "publicNetworkAccess": properties.get("publicNetworkAccess"),
        "backend": backend,
        "provisioningState": properties.get("provisioningState"),
    }


def _ensure_legacy_model_provider(command, client):
    from .custom import _arg_value

    provider_name = _arg_value(command.ctx.args.provider_name)
    path = (
        f"{client.resource_id}/workspaces/default/modelProviders/"
        f"{quote(provider_name, safe='')}"
    )
    try:
        payload, _ = client.get_with_response(path)
    except HTTPError as ex:
        if ex.response.status_code == 404:
            raise ResourceNotFoundError(
                f"Model-provider '{provider_name}' was not found."
            ) from ex
        raise
    if not isinstance(payload, dict):
        raise AzureResponseError(
            "The model-provider lookup returned a malformed response."
        )


def route_command(command, legacy_handler, command_args, piped=False):
    original_name = command.name
    if original_name.startswith("aig "):
        command.name = "aigateway " + original_name[len("aig "):]
    data = getattr(getattr(command, "cli_ctx", None), "data", None)
    had_sub_key = isinstance(data, dict) and "subscription_id" in data
    original_sub = data.get("subscription_id") if isinstance(data, dict) else None
    had_explicit_attr = hasattr(command, "_explicit_subscription")
    previous_explicit = getattr(command, "_explicit_subscription", None)

    raw_arg_sub = (
        command_args.get("subscription")
        if isinstance(command_args, dict)
        else None
    )
    is_default_arg = isinstance(raw_arg_sub, _DefaultStr)
    explicit_arg_sub = None if is_default_arg else raw_arg_sub
    configured_sub = (
        str(raw_arg_sub)
        if is_default_arg
        else _configured_subscription(getattr(command, "cli_ctx", None))
    )
    try:
        if not piped:
            command._explicit_subscription = _resolve_subscription(  # pylint: disable=protected-access
                command.cli_ctx, explicit_arg_sub or original_sub
            )
        return _route_command(
            command,
            legacy_handler,
            command_args,
            piped=piped,
            explicit_arg_sub=explicit_arg_sub,
            original_sub=original_sub,
            configured_sub=configured_sub,
        )
    finally:
        command.name = original_name
        if isinstance(data, dict):
            if had_sub_key:
                data["subscription_id"] = original_sub
            else:
                data.pop("subscription_id", None)
        if had_explicit_attr:
            command._explicit_subscription = previous_explicit  # pylint: disable=protected-access
        elif hasattr(command, "_explicit_subscription"):
            delattr(command, "_explicit_subscription")


def _route_command(  # pylint: disable=too-many-branches,too-many-arguments,too-many-positional-arguments
    command,
    legacy_handler,
    command_args,
    piped=False,
    explicit_arg_sub=None,
    original_sub=None,
    configured_sub=None,
):
    from .custom import (
        _arg_value, _arg_enabled, _argument_data, _assign_identities,
        _remove_identities, _identity_is_unassigned, _no_identity_error,
    )

    name = command.name
    if not piped:
        from ._pipe import route_piped

        handled, result = route_piped(
            command, command_args,
            lambda args: route_command(command, legacy_handler, args, piped=True),
        )
        if handled:
            return result
    effective_sub = _resolve_subscription(
        command.cli_ctx,
        explicit_arg_sub or original_sub or configured_sub,
    )
    if isinstance(command_args, dict):
        if effective_sub:
            command_args["subscription"] = effective_sub
        else:
            command_args.pop("subscription", None)
    data = getattr(getattr(command, "cli_ctx", None), "data", None)
    if isinstance(data, dict) and effective_sub:
        data["subscription_id"] = effective_sub
    if not hasattr(command.get_arguments_schema(), "gateway_name") or (
        name == "aigateway list"
    ):
        return legacy_handler(command_args)
    client = resolve_target(command, command_args, creating=name == "aigateway create")
    command._resolved_gateway_id = client.resource_id  # pylint: disable=protected-access
    subnet = None
    if name == "aigateway create":
        subnet = _arg_value(command.ctx.args.subnet)
        if subnet is not None:
            subnet = validate_subnet_id(subnet.strip())
            if not client.is_new:
                raise InvalidArgumentValueError(
                    "--subnet at creation is supported only for new-RP "
                    "aigateways. No supported legacy create-time subnet "
                    "mapping exists; no request was sent."
                )
    if name.startswith("aigateway model-alias ") and not client.is_new:
        from ._model_alias import reject_legacy_family

        reject_legacy_family()
    if not client.is_new:
        if (
            name == "aigateway model list"
            and _arg_value(command.ctx.args.provider_name)
        ):
            _ensure_legacy_model_provider(command, client)
        if (
            name.startswith("aigateway model-provider ")
            and _arg_value(
                getattr(command.ctx.args, "authentication", None)
            )
            is not None
        ):
            raise InvalidArgumentValueError(
                "--authentication is supported only for new-RP gateways; "
                "use nested preview authentication for legacy gateways."
            )
        if (
            name == "aigateway mcp update"
            and _arg_value(
                getattr(command.ctx.args, "access_state", None)
            )
            is not None
        ):
            raise InvalidArgumentValueError(
                "--access-state is supported only for new-RP gateways; "
                "no legacy request was sent."
            )
        if (
            name == "aigateway api-key update"
            or name.startswith("aigateway telemetry-exporter ")
            or name.startswith("aigateway policy ")
        ):
            raise InvalidArgumentValueError(
                f"{name} is supported only for new-RP gateways; no legacy request was sent."
            )
        if name in {"aigateway mcp create", "aigateway mcp update"} and (
            _arg_value(getattr(command.ctx.args, "versions", None)) is not None
        ):
            raise InvalidArgumentValueError(
                "--versions is supported only for new-RP MCP registrations; "
                "no legacy request was sent."
            )
        if name == "aigateway create" and _arg_value(
            getattr(command.ctx.args, "gateway_sku", None)
        ) is not None:
            raise InvalidArgumentValueError(
                "--sku at creation is supported only for new-RP aigateways; "
                "legacy service gateways always use the AIGateway SKU. "
                "No request was sent."
            )
        if name == "aigateway update" and _arg_value(
            getattr(command.ctx.args, "gateway_sku", None)
        ) is not None:
            raise InvalidArgumentValueError(
                "--sku updates are supported only for new-RP aigateways; no legacy request was sent."
            )
        if name == "aigateway update" and _arg_value(command.ctx.args.tags) is None:
            raise InvalidArgumentValueError(
                "Specify --tags to update a legacy service gateway; no request was sent."
            )
        return legacy_handler(command_args)
    if (
        name == "aigateway mcp update"
        and client.version == "2025-09-01-preview"
        and _arg_value(getattr(command.ctx.args, "access_state", None))
        is not None
    ):
        raise InvalidArgumentValueError(
            "--access-state requires API version 2026-11-01; no request was sent."
        )
    if name not in SUPPORTED_NEW_COMMANDS:
        _unsupported(name)
    if name in {"aigateway model-provider sync", "aigateway model-provider import"}:
        return legacy_handler(command_args)
    if name == "aigateway model-provider create" or (
        name == "aigateway model create" and _arg_value(command.ctx.args.foundry_resource_id)
    ):
        if (
            name == "aigateway model create"
            or _arg_value(command.ctx.args.foundry_resource_id)
            or _arg_enabled(getattr(command.ctx.args, "import_models", None))
            or not (
                _arg_value(command.ctx.args.provider_name) or _arg_value(command.ctx.args.kind)
            )
        ):
            return legacy_handler(command_args)
    if name in CHILD_READS:
        return read_child(command, client)
    if name in CHILD_WRITES:
        return write_child(command, client)
    if name == "aigateway create":
        args = command.ctx.args
        if _arg_value(args.publisher_email) != "noreply@aigateway.azure.com" or (
            _arg_value(args.publisher_name) != "AI Gateway Administrator"
        ):
            raise InvalidArgumentValueError(
                "Publisher fields apply only to legacy service creation. "
                "They cannot be applied to a new-RP gateway; no PUT was sent."
            )
        body = {
            "type": RESOURCE_TYPE,
            "location": _arg_value(args.location),
            "properties": {"publicNetworkAccess": "Enabled"},
        }
        sku = _arg_value(getattr(args, "gateway_sku", None))
        if sku:
            body["sku"] = {"name": sku}
        if subnet is not None:
            body["properties"]["backend"] = {"subnet": {"id": subnet}}
        system_assigned = _arg_enabled(args.mi_system_assigned)
        user_assigned = _arg_value(args.mi_user_assigned) or []
        if system_assigned or user_assigned:
            body["identity"] = _assign_identities({}, system_assigned, user_assigned)
        tags = _argument_data(args.tags)
        if tags:
            body["tags"] = tags
        return client.create(body, no_wait=command.ctx.lro_no_wait)
    if name == "aigateway delete":
        return client.delete(no_wait=command.ctx.lro_no_wait)
    if name == "aigateway network update":
        args = command.ctx.args
        raw_subnet = _arg_value(args.subnet)
        subnet = raw_subnet.strip() if isinstance(raw_subnet, str) else raw_subnet
        if subnet == "":
            raise InvalidArgumentValueError(
                "--subnet cannot be empty. Provide a full subnet resource ID "
                "or use --disable-vnet-integration; no PATCH was sent."
            )
        disable_vnet = _arg_enabled(args.disable_vnet_integration)
        if subnet is not None and disable_vnet:
            raise InvalidArgumentValueError(
                "Specify either --subnet or --disable-vnet-integration, not both."
            )
        if subnet is not None:
            validate_subnet_id(subnet)
        public_network_access = _arg_value(args.public_network_access)
        properties = {}
        if public_network_access is not None:
            properties["publicNetworkAccess"] = public_network_access
        if subnet is not None:
            properties["backend"] = {"subnet": {"id": subnet}}
        elif disable_vnet:
            properties["backend"] = {"subnet": None}
        if not properties:
            raise InvalidArgumentValueError(
                "Specify at least one networking change: "
                "--public-network-access, --subnet, or "
                "--disable-vnet-integration."
            )
        try:
            response = client.request(
                "PATCH",
                body={"type": RESOURCE_TYPE, "properties": properties},
                operation_id="AIGateway_UpdateIdentity",
            )
        except (RequestConnectionError, Timeout) as ex:
            raise AzureResponseError(
                "The network update response was unavailable; delivery is "
                "unconfirmed. Inspect the gateway before retrying."
            ) from ex
        if command.ctx.lro_no_wait:
            return None
        if response.status_code == 202 or any(
            response.headers.get(header)
            for header in ("Azure-AsyncOperation", "Location", "Operation-Location")
        ):
            return _new_network_output(client.poll(response=response))
        result = response.json() if response.content else {}
        resource = (
            result
            if isinstance(result, dict) and isinstance(result.get("properties"), dict)
            else client.get()
        )
        return _new_network_output(resource)
    if name == "aigateway update":
        if any(_arg_value(getattr(command.ctx.args, field)) is not None
               for field in ("location", "publisher_name", "publisher_email")):
            raise InvalidArgumentValueError(
                "Location and publisher fields cannot be changed on a new-RP gateway; no PATCH was sent."
            )
        sku = _arg_value(getattr(command.ctx.args, "gateway_sku", None))
        tags = _argument_data(_arg_value(command.ctx.args.tags))
        if sku is None and tags is None:
            raise InvalidArgumentValueError(
                "Specify --tags or --sku for a new-RP gateway update; no PATCH was sent."
            )
        body = {"type": RESOURCE_TYPE}
        if sku is not None:
            body["sku"] = {"name": sku}
        if tags is not None:
            body["tags"] = tags
        try:
            response = client.request(
                "PATCH", body=body,
                operation_id="AIGateway_UpdateIdentity",
            )
        except (RequestConnectionError, Timeout) as ex:
            raise AzureResponseError(
                "The tags update response was unavailable; delivery is unconfirmed. "
                "Inspect the gateway before retrying."
            ) from ex
        if command.ctx.lro_no_wait:
            return None
        if response.status_code == 202:
            return client.poll(response=response)
        result = response.json() if response.content else {}
        return result if result and ("tags" in result or "sku" in result) else client.get()
    resource = client.get()
    if name.startswith("aigateway identity "):
        identity = resource.get("identity") or {}
        if name == "aigateway identity show":
            if _identity_is_unassigned(identity):
                raise _no_identity_error(
                    _arg_value(command.ctx.args.gateway_name),
                    _arg_value(command.ctx.args.resource_group),
                )
            return identity
        if name in {"aigateway identity assign", "aigateway identity remove"}:
            args = command.ctx.args
            system = _arg_enabled(args.mi_system_assigned)
            users = _arg_value(args.mi_user_assigned) or []
            transform = _assign_identities if name.endswith("assign") else _remove_identities
            desired = transform(identity, system, users)
            body = {"type": desired["type"]}
            if users:
                if name.endswith("assign"):
                    body["userAssignedIdentities"] = {key: {} for key in users}
                elif desired.get("userAssignedIdentities"):
                    existing = identity.get("userAssignedIdentities", {})
                    removals = {key.lower() for key in users}
                    body["userAssignedIdentities"] = {
                        key: None for key in existing if key.lower() in removals
                    }
                else:
                    body["userAssignedIdentities"] = None
            try:
                response = client.request(
                    "PATCH", body={"type": RESOURCE_TYPE, "identity": body},
                    operation_id="AIGateway_UpdateIdentity",
                )
            except (RequestConnectionError, Timeout) as ex:
                raise AzureResponseError(
                    "The identity update response was unavailable; delivery is "
                    "unconfirmed. Inspect the exact resource before retrying."
                ) from ex
            if command.ctx.lro_no_wait:
                return None
            if response.status_code == 202:
                resource = client.poll(response=response)
            else:
                resource = response.json() if response.content else {}
                if not isinstance(resource.get("identity"), dict):
                    resource = client.get()
            if not isinstance(resource.get("identity"), dict):
                raise AzureResponseError(
                    "Identity update was accepted but no authoritative identity "
                    "was returned. Inspect the gateway before retrying."
                )
            return resource["identity"]
    if name == "aigateway network show":
        return _new_network_output(resource)
    return resource


def wait_for_new_root(command, command_args):  # pylint: disable=too-many-branches
    import jmespath

    try:
        client = resolve_target(command, command_args)
    except ResourceNotFoundError:
        if command_args.get("deleted"):
            return True
        raise
    if not client.is_new:
        return False
    conditions = ("created", "updated", "deleted", "exists", "custom")
    if not any(command_args.get(key) for key in conditions):
        raise InvalidArgumentValueError(
            "Specify --created, --updated, --deleted, --exists or --custom."
        )
    timeout = command_args["timeout"]
    interval = command_args["interval"]
    if timeout <= 0 or interval <= 0:
        raise InvalidArgumentValueError("Wait timeout and interval must be positive.")
    deadline = time.monotonic() + timeout
    while time.monotonic() <= deadline:
        if command.name == "aigateway network private-endpoint-connection wait":
            if not getattr(
                command.ctx,
                "private_endpoint_connection_resolved",
                False,
            ):
                resolved = _resolve_private_endpoint_connection(
                    command,
                    client,
                    allow_missing=True,
                )
                if resolved is None:
                    if command_args.get("deleted"):
                        return True
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    time.sleep(min(interval, remaining))
                    continue
            resource, _ = child_request(
                command,
                client,
                "AIGatewayPrivateEndpointConnection_Get",
                missing_ok=True,
            )
            if resource is None:
                if command_args.get("deleted"):
                    return True
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(min(interval, remaining))
                continue
            resource = redact_secrets(resource)
        else:
            try:
                resource = client.get()
            except HTTPError as ex:
                if ex.response.status_code != 404:
                    raise
                if command_args.get("deleted"):
                    return True
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(min(interval, remaining))
                continue
        if command_args.get("exists"):
            return True
        state = resource.get("properties", {}).get("provisioningState")
        if not command_args.get("deleted"):
            client._check_state(state)  # pylint: disable=protected-access
        if (command_args.get("created") or command_args.get("updated")) and (
            state in {"Active", "Succeeded"}
        ):
            return True
        if command_args.get("custom") and jmespath.search(command_args["custom"], resource):
            return True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(interval, remaining))
    raise AzureResponseError("New-RP wait timed out; completion is unconfirmed.")
