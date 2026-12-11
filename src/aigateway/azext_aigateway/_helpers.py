# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

from collections.abc import Iterable, Mapping
from typing import Any, Optional
from urllib.parse import urlsplit, urlunsplit


AI_GATEWAY_SKU = "AIGateway"
REDACTED_VALUE = "***"
SECRET_KEYS = {
    "backendauthentication",
    "clientsecret",
    "contentbase64",
    "speccontent",
    "headers",
    "primarykey",
    "privatekey",
    "secondarykey",
    "primaryvalue",
    "secondaryvalue",
    "accesstoken",
    "refreshtoken",
    "connectionstring",
    "instrumentationkey",
}
_URL_FIELDS = {
    "url", "endpoint", "tokenurl", "tokenendpoint",
    "authorizationurl", "authorizationendpoint",
}


def display_url(value: Any) -> Any:
    if not isinstance(value, str) or not any(marker in value for marker in "@?#"):
        return value
    try:
        parts = urlsplit(value)
    except ValueError:
        return REDACTED_VALUE
    if not parts.netloc and "@" in parts.path:
        return REDACTED_VALUE
    return urlunsplit((parts.scheme, parts.netloc.rsplit("@", 1)[-1], parts.path, "", ""))


def is_ai_gateway(resource: Any) -> bool:
    if not isinstance(resource, Mapping):
        return False
    sku = resource.get("sku")
    return (
        isinstance(sku, Mapping)
        and sku.get("name") == AI_GATEWAY_SKU
    )


def filter_ai_gateways(
    resources: Optional[Iterable[Any]],
) -> list[Mapping]:
    if resources is None:
        return []
    return [
        resource
        for resource in resources
        if is_ai_gateway(resource)
    ]


def redact_secrets(value: Any, parent_key: str = "") -> Any:
    if isinstance(value, Mapping):
        result = {}
        for key, item in value.items():
            key_lower = key.lower().replace("_", "")
            if key_lower == "headers" and isinstance(item, list):
                result[key] = [
                    redact_secrets(entry, "header")
                    if isinstance(entry, Mapping)
                    else REDACTED_VALUE
                    for entry in item
                ]
            elif (
                key_lower in SECRET_KEYS
                or (
                    parent_key.lower().replace("_", "") in {"apikey", "header", "headers"}
                    and key_lower == "value"
                )
            ):
                result[key] = REDACTED_VALUE
            elif key_lower in _URL_FIELDS and isinstance(item, str):
                result[key] = display_url(item)
            else:
                result[key] = redact_secrets(item, key)
        return result
    if isinstance(value, list):
        return [redact_secrets(item, parent_key) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_secrets(item, parent_key) for item in value)
    return value
