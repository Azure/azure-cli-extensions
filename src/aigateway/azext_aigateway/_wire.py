# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Bidirectional wire adapter between CLI canonical payloads and ARM 2026-11-01."""

from copy import deepcopy
from urllib.parse import urlsplit

NOVEMBER_API_VERSION = "2026-11-01"
PREVIOUS_API_VERSION = "2025-09-01-preview"
DEFAULT_FOUNDRY_MI_RESOURCE = "https://cognitiveservices.azure.com/"

_PROVIDER_TYPE_MAP = {
    "foundry": "Foundry",
    "custom": "Custom",
    "github": "GitHub",
    "githubcopilot": "GitHub",
}

_TELEMETRY_EXPORTER_TYPE_MAP = {
    "opentelemetry": "OpenTelemetry",
    "applicationinsights": "ApplicationInsights",
}


def is_november_api(version):
    """Return True unless the caller explicitly selected 2025-09-01-preview."""
    return str(version or "").strip() != PREVIOUS_API_VERSION


def validate_model_endpoints(endpoints):
    """Validate GA API-to-backend model endpoint mappings."""
    if endpoints is None:
        return None
    if not isinstance(endpoints, list):
        raise ValueError("Model endpoints must be a JSON array.")
    for endpoint in endpoints:
        if not isinstance(endpoint, dict):
            raise ValueError("Each model endpoint must be an object.")
        api = endpoint.get("api")
        path = endpoint.get("path")
        if not isinstance(api, str) or not api.strip():
            raise ValueError("Each model endpoint requires a nonempty api value.")
        if not isinstance(path, str) or not path.startswith("/"):
            raise ValueError("Each model endpoint path must begin with '/'.")
    return endpoints


def _unwrap_url(value):
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, dict):
        url = value.get("url")
        return url.strip() if isinstance(url, str) and url.strip() else None
    return None


def _wrap_url(value):
    if isinstance(value, dict):
        if "url" in value:
            return deepcopy(value)
        return deepcopy(value)
    if isinstance(value, str):
        return {"url": value}
    return value


def _provider_endpoint(value):
    endpoint = _unwrap_url(value)
    if endpoint is None and value is not None:
        raise ValueError(
            "Provider endpoint must be a URL string or an object with a non-empty url."
        )
    return endpoint


def serialize_preview_authentication(auth):
    """Convert preview or GA authentication to the preview provider shape."""
    if not isinstance(auth, dict) or not auth:
        return None
    if auth.get("kind") or auth.get("type"):
        return deepcopy(auth)
    managed_identity = auth.get("managedIdentity") or auth.get(
        "managed_identity"
    )
    if isinstance(managed_identity, dict):
        return {
            "kind": "ManagedIdentity",
            "managedIdentity": deepcopy(managed_identity),
        }
    headers = auth.get("headers")
    header_list = _headers_to_list(headers)
    if header_list:
        if len(header_list) != 1:
            raise ValueError(
                "Preview provider authentication supports exactly one API key header."
            )
        header = header_list[0]
        api_key = {"headerName": header["name"]}
        if "value" in header:
            api_key["value"] = header["value"]
        return {"kind": "ApiKey", "apiKey": api_key}
    raise ValueError(
        "Provider authentication must use managedIdentity or headers."
    )


def provider_kind(provider_or_props, canonical=False):
    """Extract provider kind/type from either a provider resource or properties dict."""
    if not isinstance(provider_or_props, dict):
        return None
    props = (
        provider_or_props.get("properties")
        if isinstance(provider_or_props.get("properties"), dict)
        else provider_or_props
    )
    raw = props.get("modelProviderType") or props.get("kind")
    if not isinstance(raw, str) or not raw.strip():
        return None
    cleaned = raw.strip()
    if canonical:
        return _PROVIDER_TYPE_MAP.get(cleaned.casefold(), cleaned)
    return cleaned


def provider_endpoint_url(provider_or_props):
    """Extract parent provider endpoint URL across 2026-11-01 and 2025-09-01-preview shapes."""
    if not isinstance(provider_or_props, dict):
        return None
    props = (
        provider_or_props.get("properties")
        if isinstance(provider_or_props.get("properties"), dict)
        else provider_or_props
    )
    for section in ("foundry", "custom"):
        cfg = props.get(section)
        if isinstance(cfg, dict):
            url = _unwrap_url(cfg.get("endpoint"))
            if url:
                return url
    kind = provider_kind(props, canonical=True)
    if kind == "GitHub":
        return "https://api.githubcopilot.com"
    return None


def _headers_to_list(headers):
    """Convert dict or list headers into 2026-11-01 [{'name': ..., 'value': ...}] form."""
    if isinstance(headers, list):
        out = []
        for item in headers:
            if isinstance(item, dict) and "name" in item:
                entry = {"name": str(item["name"])}
                if "value" in item and item["value"] is not None:
                    entry["value"] = str(item["value"])
                out.append(entry)
        return out
    if isinstance(headers, dict):
        out = []
        for name, raw_val in headers.items():
            if isinstance(raw_val, list):
                values = raw_val or [None]
                for item in values:
                    entry = {"name": str(name)}
                    if item is not None:
                        entry["value"] = str(item)
                    out.append(entry)
            else:
                entry = {"name": str(name)}
                if raw_val is not None:
                    entry["value"] = str(raw_val)
                out.append(entry)
        return out
    return []


def serialize_november_authentication(auth, default_mi_resource=None):  # pylint: disable=too-many-branches
    """Convert CLI/2025 or 2026-11-01 authentication object to 2026-11-01 authentication."""
    if not isinstance(auth, dict) or not auth:
        return None

    kind = str(auth.get("kind") or auth.get("type") or "").strip()
    kind_cf = kind.casefold()
    if kind_cf == "none":
        return None

    # Already-2026-11-01 authentication shapes without kind/type discriminator
    if not kind_cf:
        if isinstance(auth.get("managedIdentity") or auth.get("managed_identity"), dict):
            kind_cf = "managedidentity"
        elif "headers" in auth:
            return {"headers": _headers_to_list(auth.get("headers"))}
        elif isinstance(auth.get("githubApp") or auth.get("github_app"), dict):
            kind_cf = "githubapp"
        elif isinstance(auth.get("oauth2"), dict):
            kind_cf = "oauth2"
        elif isinstance(auth.get("apiKey") or auth.get("api_key"), dict):
            kind_cf = "apikey"
        elif "bearerToken" in auth or "bearer_token" in auth:
            kind_cf = "bearertoken"

    if kind_cf == "managedidentity":
        mi_in = auth.get("managedIdentity") or auth.get("managed_identity") or {}
        if not isinstance(mi_in, dict):
            mi_in = {}
        resource = mi_in.get("resource") or default_mi_resource
        client_id = mi_in.get("clientId") or mi_in.get("client_id")
        mi_out = {}
        if resource:
            mi_out["resource"] = resource
        if client_id:
            mi_out["clientId"] = client_id
        return {"managedIdentity": mi_out}

    if kind_cf in {"apikey", "api_key"}:
        ak = auth.get("apiKey") or auth.get("api_key") or {}
        if isinstance(ak, dict) and ak:
            header_name = ak.get("headerName") or ak.get("header_name") or "api-key"
            entry = {"name": str(header_name)}
            if ak.get("value") is not None:
                entry["value"] = str(ak["value"])
            return {"headers": [entry]}
        if "headers" in auth:
            return {"headers": _headers_to_list(auth.get("headers"))}

    if kind_cf in {"bearertoken", "bearer_token", "bearer"}:
        bt = auth.get("bearerToken") or auth.get("bearer_token")
        if isinstance(bt, str):
            header_name, secret = "Authorization", bt
        elif isinstance(bt, dict):
            header_name = bt.get("headerName") or bt.get("header_name") or "Authorization"
            secret = bt.get("value") if bt.get("value") is not None else bt.get("token")
        else:
            header_name = auth.get("headerName") or auth.get("header_name") or "Authorization"
            secret = auth.get("value") if auth.get("value") is not None else auth.get("token")
        entry = {"name": str(header_name)}
        if secret is not None:
            secret_str = str(secret)
            if (
                str(header_name).casefold() == "authorization"
                and not secret_str.lower().startswith("bearer ")
            ):
                secret_str = " ".join(("Bearer", secret_str))
            entry["value"] = secret_str
        return {"headers": [entry]}

    if kind_cf in {"header", "headers"}:
        return {"headers": _headers_to_list(auth.get("headers"))}

    if kind_cf in {"githubapp", "github_app"}:
        ga = auth.get("githubApp") or auth.get("github_app") or {}
        if not isinstance(ga, dict):
            ga = {}
        ga_out = {}
        for out_key, in_keys in (
            ("appId", ("appId", "app_id")),
            ("installationId", ("installationId", "installation_id")),
            ("privateKey", ("privateKey", "private_key")),
        ):
            for candidate in in_keys:
                if ga.get(candidate) is not None:
                    ga_out[out_key] = ga[candidate]
                    break
        return {"githubApp": ga_out}

    if kind_cf == "oauth2":
        oauth_in = auth.get("oauth2") or {}
        return {"oauth2": serialize_november_oauth2(oauth_in)}

    return deepcopy(auth)


_OAUTH2_ALIASES = {
    "authorizationEndpoint": ("authorization_endpoint", "authorizationUrl", "authorization_url"),
    "tokenEndpoint": ("token_endpoint", "tokenUrl", "token_url"),
    "clientId": ("client_id",),
    "clientSecret": ("client_secret",),
    "grantType": ("grant_type",),
    "tokenExchange": ("token_exchange",),
}


def oauth2_merge_base(previous, supplied):
    """Keep only stored fields that the update does not replace under an alias."""
    base = dict(previous)
    for field, aliases in _OAUTH2_ALIASES.items():
        names = {field, *aliases}
        present = names & supplied.keys()
        if len(present) > 1:
            raise ValueError(f"Use only one spelling for OAuth field {field}.")
        if present:
            for name in names - present:
                base.pop(name, None)
    return base


def serialize_november_oauth2(oauth):
    """Convert CLI/2025 or 2026-11-01 OAuth2 config into 2026-11-01 wire form."""
    if not isinstance(oauth, dict):
        return deepcopy(oauth)
    out = deepcopy(oauth)
    for field, aliases in _OAUTH2_ALIASES.items():
        for alias in aliases:
            if alias in out:
                out.setdefault(field, out.pop(alias))
    for field in ("authorizationEndpoint", "tokenEndpoint"):
        if field in out:
            out[field] = _wrap_url(out[field])
    out.pop("refreshToken", None)
    out.pop("status", None)
    return out


def _http_origin(url):
    if not isinstance(url, str) or "\\" in url or any(ord(char) <= 32 for char in url):
        return None
    try:
        parts = urlsplit(url)
        default_port = {"http": 80, "https": 443}.get(parts.scheme)
        if default_port is not None and parts.hostname:
            return parts.scheme, parts.hostname, parts.port if parts.port is not None else default_port
    except ValueError:
        pass
    return None


def mcp_recipient_changed(current, desired):
    """Compare MCP origins and OpenAPI sources without changing their wire values."""
    if current.get("kind") != desired.get("kind") or current.get("openApi") != desired.get("openApi"):
        return True

    def mcp_url(endpoint):
        config = endpoint.get("mcp") or {}
        return _unwrap_url(config.get("endpoint", config.get("url"))) if isinstance(config, dict) else None

    before, after = mcp_url(current), mcp_url(desired)
    if before == after:
        return False
    origin = _http_origin(before)
    return origin is None or origin != _http_origin(after)


def _oauth_recipient(oauth):
    return _unwrap_url(oauth.get("tokenEndpoint")), oauth.get("clientId")


def _explicit_secret(value):
    return isinstance(value, str) and bool(value.strip()) and value.strip() != "***"


def protect_mcp_auth(previous, final, supplied, *, backend_changed):
    """Return auth safe to write, or reject reuse of credentials at a new recipient."""
    old_auth = serialize_november_authentication(previous)
    new_auth = serialize_november_authentication(final)
    if not old_auth or not new_auth:
        return final

    provided = serialize_november_authentication(supplied) or {}
    old_oauth = old_auth.get("oauth2")
    new_oauth = new_auth.get("oauth2")
    if backend_changed:
        headers = provided.get("headers")
        oauth = provided.get("oauth2")
        if (
            not provided
            or ("headers" in provided and (
                not headers or not all(_explicit_secret(header.get("value")) for header in headers)
            ))
            or (isinstance(oauth, dict) and (
                oauth.get("grantType") != "tokenExchange" or "clientSecret" in oauth
            ) and not _explicit_secret(oauth.get("clientSecret")))
            or not provided.keys() <= {"headers", "oauth2", "managedIdentity"}
        ):
            raise ValueError("The source recipient changed. Supply replacement authentication or remove it.")
        return deepcopy(supplied)

    if (
        isinstance(old_oauth, dict)
        and isinstance(new_oauth, dict)
        and _oauth_recipient(old_oauth) != _oauth_recipient(new_oauth)
        and (old_oauth.get("grantType") != "tokenExchange" or old_oauth.get("clientSecret"))
        and not _explicit_secret((provided.get("oauth2") or {}).get("clientSecret"))
    ):
        raise ValueError("The OAuth token endpoint or client ID changed. Supply a new client secret or remove OAuth.")
    return final


def merge_november_authentication(current_auth, desired_auth):
    """Merge partial 2026-11-01 authentication updates with current authentication."""
    if not isinstance(desired_auth, dict):
        return desired_auth
    if not isinstance(current_auth, dict):
        return deepcopy(desired_auth)
    if "managedIdentity" in desired_auth and isinstance(current_auth.get("managedIdentity"), dict):
        merged_mi = deepcopy(current_auth["managedIdentity"])
        merged_mi.update(desired_auth["managedIdentity"])
        return {"managedIdentity": merged_mi}
    return deepcopy(desired_auth)


def serialize_model_provider_body(  # pylint: disable=too-many-branches
    body, *, api_version, is_patch=False, auth_modified=True, current_properties=None
):
    """Serialize modelProvider PUT or PATCH body for the target API version."""
    if not isinstance(body, dict):
        return body
    november = is_november_api(api_version)
    out = deepcopy(body)
    props = out.get("properties")
    if not isinstance(props, dict):
        return out

    raw_kind = props.pop("kind", None) or props.pop("modelProviderType", None)
    if not raw_kind and isinstance(current_properties, dict):
        raw_kind = current_properties.get("modelProviderType") or current_properties.get("kind")
    if not raw_kind:
        if "foundry" in props:
            raw_kind = "Foundry"
        elif "custom" in props:
            raw_kind = "Custom"
        elif "github" in props or "githubCopilot" in props:
            raw_kind = "GitHub"

    canonical_type = _PROVIDER_TYPE_MAP.get(str(raw_kind).strip().casefold(), raw_kind) if raw_kind else None
    if not is_patch and canonical_type:
        props["modelProviderType"] = canonical_type
    else:
        props.pop("modelProviderType", None)

    extracted_auth = props.pop("authentication", None)
    nested_auth_sources = []
    default_mi = DEFAULT_FOUNDRY_MI_RESOURCE if canonical_type == "Foundry" else None

    for section, section_mi_default in (
        ("foundry", DEFAULT_FOUNDRY_MI_RESOURCE),
        ("custom", None),
        ("githubCopilot", None),
        ("github", None),
    ):
        cfg = props.get(section)
        if isinstance(cfg, dict):
            nested_auth = cfg.pop("authentication", None)
            if nested_auth is not None:
                nested_auth_sources.append((section, nested_auth))
                if section_mi_default:
                    default_mi = section_mi_default
            if "endpoint" in cfg and cfg["endpoint"] is not None:
                endpoint = _provider_endpoint(cfg["endpoint"])
                cfg["endpoint"] = (
                    {"url": endpoint}
                    if november
                    else endpoint
                )
        if section in {"githubCopilot", "github"}:
            if not cfg:
                props.pop(section, None)
            elif section == "githubCopilot":
                props.pop("githubCopilot", None)

    if extracted_auth is not None and nested_auth_sources:
        raise ValueError(
            "Specify provider authentication either at the top level or "
            "inside --custom/--foundry, not both."
        )
    if len(nested_auth_sources) > 1:
        raise ValueError(
            "Specify authentication for only one provider configuration."
        )
    if extracted_auth is None and nested_auth_sources:
        extracted_auth = nested_auth_sources[0][1]

    if not november:
        if canonical_type and not is_patch:
            props["kind"] = canonical_type
        props.pop("modelProviderType", None)
        if extracted_auth is not None:
            target_section = (
                "foundry"
                if canonical_type == "Foundry"
                else ("custom" if canonical_type == "Custom" else None)
            )
            if target_section is None:
                for candidate in ("foundry", "custom"):
                    if isinstance(props.get(candidate), dict):
                        target_section = candidate
                        break
            if target_section is None:
                raise ValueError(
                    "Provider authentication requires --custom or --foundry."
                )
            preview_auth = serialize_preview_authentication(extracted_auth)
            if preview_auth is not None:
                props.setdefault(target_section, {})[
                    "authentication"
                ] = preview_auth
        return out

    if is_patch:
        if auth_modified and extracted_auth is not None:
            serialized_auth = serialize_november_authentication(extracted_auth, default_mi_resource=default_mi)
            if serialized_auth is not None:
                current_auth = (current_properties or {}).get("authentication") if isinstance(current_properties, dict) else None
                if isinstance(current_auth, dict):
                    current_auth = serialize_november_authentication(current_auth, default_mi_resource=default_mi)
                props["authentication"] = merge_november_authentication(current_auth, serialized_auth)
    else:
        if extracted_auth is not None:
            serialized_auth = serialize_november_authentication(extracted_auth, default_mi_resource=default_mi)
            if serialized_auth is not None:
                props["authentication"] = serialized_auth

    return out


def serialize_model_body(body, *, api_version):
    """Serialize model PUT or PATCH body for the target API version."""
    if not is_november_api(api_version) or not isinstance(body, dict):
        return body
    out = deepcopy(body)
    props = out.get("properties")
    if isinstance(props, dict):
        props.pop("apiFormat", None)
    return out


def serialize_tool_endpoint(endpoint, *, default_mode=None):
    """Convert a single toolServer endpoint into 2026-11-01 wire shape."""
    if not isinstance(endpoint, dict):
        return deepcopy(endpoint)
    ep = deepcopy(endpoint)

    required_flag = ep.pop("required", None)
    failure_mode = ep.pop("failureMode", None) or ep.pop("failure_mode", None)
    if "mode" not in ep or not ep["mode"]:
        if failure_mode in {"failClosed", "failOpen"}:
            ep["mode"] = failure_mode
        elif isinstance(required_flag, bool):
            ep["mode"] = "failClosed" if required_flag else "failOpen"
        elif default_mode in {"failClosed", "failOpen"}:
            ep["mode"] = default_mode
        else:
            ep["mode"] = "failOpen"

    if isinstance(ep.get("mcp"), dict):
        mcp_cfg = ep["mcp"]
        url = mcp_cfg.pop("url", None)
        if url is not None and "endpoint" not in mcp_cfg:
            mcp_cfg["endpoint"] = _wrap_url(url)
        elif "endpoint" in mcp_cfg and mcp_cfg["endpoint"] is not None:
            mcp_cfg["endpoint"] = _wrap_url(mcp_cfg["endpoint"])

    if "open_api" in ep and "openApi" not in ep:
        ep["openApi"] = ep.pop("open_api")
    if isinstance(ep.get("openApi"), dict):
        oa = ep["openApi"]
        if "spec_source" in oa and "specSource" not in oa:
            oa["specSource"] = oa.pop("spec_source")

    raw_auth = ep.pop("authentication", None)
    raw_creds = ep.pop("credentials", None)
    auth_source = raw_auth if raw_auth is not None else raw_creds
    if auth_source is not None:
        serialized_auth = serialize_november_authentication(auth_source)
        if serialized_auth:
            ep["authentication"] = serialized_auth

    return ep


def serialize_tool_server_body(body, *, api_version, is_patch=False, default_failure_mode=None):
    """Serialize toolServer PUT or PATCH body for the target API version."""
    if not is_november_api(api_version) or not isinstance(body, dict):
        return body
    out = deepcopy(body)
    props = out.get("properties")
    if not isinstance(props, dict):
        return out

    raw_type = props.pop("toolServerType", None) or props.pop("type", None)
    failure_mode = props.pop("failureMode", None) or default_failure_mode
    if "blocked" in props:
        blocked = props.pop("blocked")
        if "blockList" not in props:
            props["blockList"] = blocked

    endpoints = props.get("endpoints")
    if isinstance(endpoints, list):
        props["endpoints"] = [
            serialize_tool_endpoint(ep, default_mode=failure_mode)
            for ep in endpoints
        ]
        if not raw_type and endpoints and isinstance(endpoints[0], dict):
            ep_kind = endpoints[0].get("kind")
            if ep_kind in {"mcp", "openApi"}:
                raw_type = ep_kind

    if not is_patch:
        props["toolServerType"] = raw_type or "mcp"
    else:
        props.pop("toolServerType", None)

    return out


def merge_november_tool_endpoint_secrets(current_endpoints, desired_endpoints, secret_endpoints):
    """Merge secret fragments from 2026-11-01 ToolServer_ListSecrets into desired endpoints."""
    by_id = {}
    for item in current_endpoints or []:
        if isinstance(item, dict) and item.get("id"):
            by_id[item["id"]] = item
    by_ns = {}
    for item in current_endpoints or []:
        if isinstance(item, dict) and item.get("namespace"):
            by_ns.setdefault(item["namespace"], []).append(item)
    secrets_by_id = {
        item["id"]: item
        for item in (secret_endpoints or [])
        if isinstance(item, dict) and item.get("id")
    }

    merged = []
    for raw_item in desired_endpoints:
        ep = serialize_tool_endpoint(raw_item)
        matched = by_id.get(ep.get("id"))
        if matched is None and ep.get("namespace"):
            ns_matches = by_ns.get(ep["namespace"], [])
            if len(ns_matches) == 1:
                matched = ns_matches[0]
        if matched is not None and "id" not in ep and matched.get("id"):
            ep["id"] = matched["id"]
        secret_frag = secrets_by_id.get(ep.get("id")) if ep.get("id") else None
        if secret_frag is not None:
            ep = _merge_single_endpoint_secret(ep, secret_frag)
        merged.append(ep)
    return merged


def _merge_single_endpoint_secret(endpoint, secret_frag):
    """Preserve unmodified authentication/openApi secrets from listSecrets on 2026-11-01."""
    out = deepcopy(endpoint)
    secret_auth = secret_frag.get("authentication")
    if isinstance(secret_auth, dict):
        if "authentication" not in out:
            pass
        else:
            cur_auth = out["authentication"]
            if "headers" in cur_auth and isinstance(secret_auth.get("headers"), list):
                secret_vals = {
                    h["name"]: h["value"]
                    for h in secret_auth["headers"]
                    if isinstance(h, dict) and "name" in h and "value" in h
                }
                for header in cur_auth.get("headers") or []:
                    if isinstance(header, dict) and "name" in header:
                        if header.get("value") in {None, "***"} and header["name"] in secret_vals:
                            header["value"] = secret_vals[header["name"]]
            elif "oauth2" in cur_auth and isinstance(secret_auth.get("oauth2"), dict):
                secret_oauth = secret_auth["oauth2"]
                cur_oauth = cur_auth["oauth2"]
                if cur_oauth.get("clientSecret") in {None, "***"} and secret_oauth.get("clientSecret"):
                    cur_oauth["clientSecret"] = secret_oauth["clientSecret"]

    secret_oa = secret_frag.get("openApi")
    if isinstance(secret_oa, dict) and isinstance(out.get("openApi"), dict):
        cur_oa = out["openApi"]
        if "specContent" not in cur_oa and "specContent" in secret_oa:
            cur_oa["specContent"] = deepcopy(secret_oa["specContent"])
        cur_src = cur_oa.get("specSource")
        sec_src = secret_oa.get("specSource")
        if isinstance(cur_src, dict) and isinstance(sec_src, dict):
            if cur_src.get("contentBase64") in {None, "***"} and sec_src.get("contentBase64"):
                cur_src["contentBase64"] = sec_src["contentBase64"]
    return out


def serialize_telemetry_exporter_body(body, *, api_version, is_patch=False):
    """Serialize telemetryExporter PUT or PATCH body for the target API version."""
    if not is_november_api(api_version) or not isinstance(body, dict):
        return body
    out = deepcopy(body)
    props = out.get("properties")
    if not isinstance(props, dict):
        return out

    raw_kind = props.pop("telemetryExporterType", None) or props.pop("kind", None)
    if not raw_kind:
        if "openTelemetry" in props and props.get("openTelemetry") is not None:
            raw_kind = "OpenTelemetry"
        elif "applicationInsights" in props and props.get("applicationInsights") is not None:
            raw_kind = "ApplicationInsights"
    canonical_type = (
        _TELEMETRY_EXPORTER_TYPE_MAP.get(str(raw_kind).strip().casefold(), raw_kind)
        if raw_kind
        else None
    )

    if not is_patch:
        if canonical_type:
            props["telemetryExporterType"] = canonical_type
        props.setdefault("payloadCapture", False)
    else:
        props.pop("telemetryExporterType", None)

    extracted_auth = props.pop("authentication", None)

    if canonical_type == "OpenTelemetry" or ("openTelemetry" in props and canonical_type != "ApplicationInsights"):
        props.pop("applicationInsights", None)
        otel = props.get("openTelemetry")
        if isinstance(otel, dict):
            otel_out = deepcopy(otel)
            creds = otel_out.pop("credentials", None) or otel_out.pop("authentication", None)
            if creds is not None and extracted_auth is None:
                extracted_auth = creds
            for ep_key in ("endpoint", "metricsEndpoint", "logsEndpoint", "tracesEndpoint"):
                if ep_key in otel_out and otel_out[ep_key] is not None:
                    otel_out[ep_key] = _wrap_url(otel_out[ep_key])
            props["openTelemetry"] = otel_out
    elif canonical_type == "ApplicationInsights" or "applicationInsights" in props:
        props.pop("openTelemetry", None)
        app_insights = props.get("applicationInsights")
        if isinstance(app_insights, dict):
            ai_out = deepcopy(app_insights)
            creds = ai_out.pop("credentials", None) or ai_out.pop("authentication", None)
            if creds is not None and extracted_auth is None:
                extracted_auth = creds
            props["applicationInsights"] = ai_out

    if extracted_auth is not None:
        serialized_auth = serialize_november_authentication(extracted_auth)
        if serialized_auth:
            props["authentication"] = serialized_auth

    return out
