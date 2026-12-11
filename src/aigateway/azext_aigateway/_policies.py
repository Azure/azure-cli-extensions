# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Framework-independent policy construction, normalization, and merging."""

from collections.abc import Mapping
from copy import deepcopy
from math import isfinite
import re

from ._helpers import REDACTED_VALUE

POLICY_TYPE_LABELS = {
    "tokenLimit": "token limit",
    "costLimit": "cost limit",
    "requestRateLimit": "rate limit",
    "ipFilter": "IP filter",
    # "contentSafety": "content safety",
}

_POLICY_TYPE_ORDER = (
    "tokenLimit",
    "costLimit",
    "requestRateLimit",
    "ipFilter",
    # "contentSafety",
)

_ISO_SECONDS_RE = re.compile(r"^PT(\d+)S$", re.IGNORECASE)


def _parse_rate_period_seconds(period):
    if isinstance(period, int) and not isinstance(period, bool):
        return period
    if isinstance(period, str):
        mapped = {
            "second": 1,
            "minute": 60,
            "hour": 3600,
            "day": 86400,
        }.get(period.strip().casefold())
        if mapped is not None:
            return mapped
        match = _ISO_SECONDS_RE.match(period.strip())
        if match:
            return int(match.group(1))
    return period


def _normalize_counter_key(value):
    if not isinstance(value, str):
        return value
    return {"identity": "identity", "ipaddress": "ipAddress"}.get(
        value.casefold(), value,
    )


def _normalize_counter_keys(value):
    if isinstance(value, str):
        return [_normalize_counter_key(value)]
    if isinstance(value, list):
        return [_normalize_counter_key(key) for key in value]
    return value


def new_rp_policies(policies):
    """Normalize policy aliases and counters without mutating input."""
    result = deepcopy(policies)
    if isinstance(result, list):
        for policy in result:
            if not isinstance(policy, dict):
                continue
            policy_type = policy.get("type")
            if policy_type == "tokenLimit" and "count" in policy:
                policy.setdefault("counterKey", ["identity"])
            elif policy_type == "costLimit" and "amount" in policy:
                policy.setdefault("id", "default")
                policy.setdefault("counterKey", ["identity"])
            if policy_type == "requestRateLimit":
                if "count" in policy and "callsPerPeriod" not in policy:
                    policy["callsPerPeriod"] = policy.pop("count")
                if "period" in policy and "periodSeconds" not in policy:
                    period = policy.pop("period")
                    policy["periodSeconds"] = _parse_rate_period_seconds(period)
                policy.pop("count", None)
                policy.pop("period", None)
                if "callsPerPeriod" in policy:
                    policy.setdefault("periodSeconds", 60)
                    policy.setdefault("counterKey", ["identity"])
            elif policy_type == "ipFilter":
                if "mode" in policy and "action" not in policy:
                    policy["action"] = policy.pop("mode")
                if "addresses" in policy and "cidrRanges" not in policy:
                    policy["cidrRanges"] = policy.pop("addresses")
                policy.pop("mode", None)
                policy.pop("addresses", None)
            if policy_type in {"tokenLimit", "costLimit", "requestRateLimit"}:
                key = policy.get("counterKey")
                if key is not None:
                    policy["counterKey"] = _normalize_counter_keys(key)
    return result


def validate_token_limit_count(count):
    if isinstance(count, bool) or not isinstance(count, int) or count <= 0:
        raise ValueError("--token-limit must be a positive integer.")
    return count


def token_limit_policy(count, period="minute", counter_key="Identity"):
    count = validate_token_limit_count(count)
    if isinstance(counter_key, list):
        counter_key = [_normalize_counter_key(key) for key in counter_key]
    return {"type": "tokenLimit", "period": period, "count": count, "counterKey": counter_key}


def cost_limit_policy(amount=None, period=None, counter_key=None, policy_id=None, overrides=None):
    policy = {"type": "costLimit"}
    if amount is not None:
        if (
            isinstance(amount, bool)
            or not isinstance(amount, (int, float))
            or not isfinite(amount)
            or amount < 0
        ):
            raise ValueError("--amount must be a non-negative number.")
        policy["amount"] = amount
    if period is not None:
        policy["period"] = period
    if counter_key is not None:
        policy["counterKey"] = _normalize_counter_keys(counter_key)
    if policy_id is not None:
        policy["id"] = policy_id
    if overrides is not None:
        policy["overrides"] = deepcopy(overrides)
    return policy


def request_rate_limit_policy(
    count=None, period=None, counter_key=None, scope=None, period_seconds=None,
):
    if count is not None and (
        isinstance(count, bool) or not isinstance(count, int) or count <= 0
    ):
        raise ValueError("--calls-per-period must be a positive integer.")
    if period_seconds is None and period is not None:
        period_seconds = {
            "second": 1,
            "minute": 60,
            "hour": 3600,
            "day": 86400,
        }.get(period)
        if period_seconds is None:
            raise ValueError(
                "--rate-period must be second, minute, hour, or day."
            )
    if period_seconds is not None and (
        isinstance(period_seconds, bool)
        or not isinstance(period_seconds, int)
        or period_seconds <= 0
    ):
        raise ValueError("--period-seconds must be a positive integer.")
    policy = {"type": "requestRateLimit"}
    if count is not None:
        policy["callsPerPeriod"] = count
    if period_seconds is not None:
        policy["periodSeconds"] = period_seconds
    if counter_key is not None:
        policy["counterKey"] = _normalize_counter_keys(counter_key)
    if scope is not None:
        policy["scope"] = scope
    return policy


def ip_filter_policy(mode, addresses):
    if not isinstance(mode, str) or mode.casefold() not in {"allow", "deny"}:
        raise ValueError("--ip-filter-mode must be allow or deny.")
    if not isinstance(addresses, list) or not addresses or not all(
        isinstance(address, str) and address.strip() for address in addresses
    ):
        raise ValueError("--ip-addresses must contain one or more non-empty addresses.")
    return {
        "type": "ipFilter",
        "action": mode.casefold(),
        "cidrRanges": addresses,
    }


# Content safety policy builder is commented out pending upstream API alignment:
# def content_safety_policy(
#     default_severity, hate_severity=None, self_harm_severity=None,
#     sexual_severity=None, violence_severity=None,
# ):
#     policy = {
#         "type": "contentSafety",
#         "hateSeverity": hate_severity or default_severity,
#         "selfHarmSeverity": self_harm_severity or default_severity,
#         "sexualSeverity": sexual_severity or default_severity,
#         "violenceSeverity": violence_severity or default_severity,
#     }
#     if all(
#         str(policy[key]).casefold() == "none"
#         for key in (
#             "hateSeverity",
#             "selfHarmSeverity",
#             "sexualSeverity",
#             "violenceSeverity",
#         )
#     ):
#         raise ValueError(
#             "At least one severity category must have a severity level other than None."
#         )
#     return policy


def merge_policies(current_policies, updates):
    """Replace managed types in place, remove duplicates, and preserve unrelated policies."""
    pending = dict(updates)
    merged = []
    for policy in current_policies or []:
        policy_type = policy.get("type") if isinstance(policy, dict) else None
        if policy_type in updates:
            if policy_type in pending:
                replacement = deepcopy(pending.pop(policy_type))
                if policy_type in {
                    "tokenLimit", "costLimit", "requestRateLimit",
                }:
                    replacement = {**policy, **replacement}
                    replacement["type"] = policy_type
                merged.append(replacement)
            continue
        merged.append(policy)
    if "tokenLimit" in pending:
        token_limit = pending["tokenLimit"]
        if "count" not in token_limit:
            raise ValueError("--token-limit is required when no tokenLimit policy exists.")
        token_limit = {
            "period": "minute",
            "counterKey": "Identity",
            **token_limit,
        }
        pending["tokenLimit"] = token_limit
    if "costLimit" in pending:
        cost_limit = pending["costLimit"]
        if "amount" not in cost_limit or "period" not in cost_limit:
            raise ValueError(
                "--amount and --period are required when no costLimit "
                "policy exists."
            )
        pending["costLimit"] = {
            "id": "default",
            "counterKey": ["identity"],
            **cost_limit,
        }
    if "requestRateLimit" in pending:
        rate_limit = pending["requestRateLimit"]
        if (
            "callsPerPeriod" not in rate_limit
            or "periodSeconds" not in rate_limit
        ):
            raise ValueError(
                "--calls-per-period and --period-seconds (or --rate-period) "
                "are required when no requestRateLimit policy exists."
            )
        pending["requestRateLimit"] = {
            "counterKey": ["identity"],
            **rate_limit,
        }
    merged.extend(pending.values())
    return merged


def _policy_identity(policy):
    if not isinstance(policy, dict):
        raise ValueError("Each policy must be a JSON object.")
    policy_type = policy.get("type")
    if not isinstance(policy_type, str) or not policy_type:
        raise ValueError("Each policy must include a non-empty type.")
    policy_id = policy.get("id")
    if policy_id is not None and (
        not isinstance(policy_id, str) or not policy_id
    ):
        raise ValueError("Policy id must be a non-empty string when supplied.")
    return policy_type, policy_id


def _canonical_policy_for_merge(policy):
    result = deepcopy(policy)
    if not isinstance(result, dict):
        return result
    policy_type = result.get("type")
    if policy_type == "requestRateLimit":
        if "count" in result:
            result["callsPerPeriod"] = result.pop("count")
        if "period" in result:
            result["periodSeconds"] = _parse_rate_period_seconds(
                result.pop("period")
            )
    elif policy_type == "ipFilter":
        if "mode" in result:
            result["action"] = result.pop("mode")
        if "addresses" in result:
            result["cidrRanges"] = result.pop("addresses")
    if (
        policy_type in {"tokenLimit", "costLimit", "requestRateLimit"}
        and "counterKey" in result
    ):
        result["counterKey"] = _normalize_counter_keys(
            result["counterKey"]
        )
    return result


def _authentication_signature(value):
    if not isinstance(value, dict):
        return None
    kind = value.get("kind") or value.get("type")
    if isinstance(kind, str) and kind:
        return kind.casefold()
    mechanisms = [
        key
        for key in (
            "apiKey",
            "api_key",
            "bearerToken",
            "bearer_token",
            "githubApp",
            "github_app",
            "headers",
            "managedIdentity",
            "managed_identity",
            "oauth2",
        )
        if key in value
    ]
    return mechanisms[0].casefold() if len(mechanisms) == 1 else None


def _merge_header_array(current, desired):
    current_by_name = {}
    for item in current or []:
        if not isinstance(item, dict) or not isinstance(
            item.get("name"),
            str,
        ):
            continue
        key = item["name"].casefold()
        if key in current_by_name:
            raise ValueError(
                "Current policy authentication header names are ambiguous."
            )
        current_by_name[key] = item
    merged = []
    seen = set()
    for item in desired:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            raise ValueError("Policy authentication headers must include a name.")
        name = item["name"]
        if name.casefold() in seen:
            raise ValueError("Policy authentication header names must be unique.")
        seen.add(name.casefold())
        current_item = current_by_name.get(name.casefold())
        merged.append(_merge_policy_value(current_item, item))
    return merged


def _contains_redacted_value(value):
    if isinstance(value, dict):
        return any(_contains_redacted_value(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_redacted_value(item) for item in value)
    return value == REDACTED_VALUE


def _merge_policy_value(current, desired):
    if desired == REDACTED_VALUE:
        if current is None or _contains_redacted_value(current):
            raise ValueError(
                "A redacted policy value could not be recovered from the current policy."
            )
        return deepcopy(current)
    if isinstance(desired, dict):
        if not isinstance(current, dict):
            current = {}
        current_signature = _authentication_signature(current)
        desired_signature = _authentication_signature(desired)
        if (
            desired_signature is not None
            and current_signature is not None
            and desired_signature != current_signature
        ):
            current = {}
        merged = deepcopy(current)
        for key, value in desired.items():
            if (
                key == "headers"
                and isinstance(value, list)
            ):
                current_headers = current.get(key)
                merged[key] = _merge_header_array(
                    current_headers if isinstance(current_headers, list) else [],
                    value,
                )
            else:
                merged[key] = _merge_policy_value(current.get(key), value)
        return merged
    if isinstance(desired, list):
        return [
            _merge_policy_value(None, item)
            for item in desired
        ]
    return deepcopy(desired)


def merge_policy_array(current_policies, requested_policies):
    """Merge requested policy identities while preserving unrelated policies."""
    if not isinstance(requested_policies, list):
        raise ValueError("--policies must be a JSON array.")
    if requested_policies == []:
        return []
    current = [
        _canonical_policy_for_merge(policy)
        for policy in (current_policies or [])
    ]
    for policy in current:
        _policy_identity(policy)

    replacements = {}
    appended = []
    requested_keys = set()
    used_current = set()
    for raw_requested in requested_policies:
        requested = _canonical_policy_for_merge(raw_requested)
        policy_type, policy_id = _policy_identity(requested)
        requested_key = (policy_type, policy_id)
        if requested_key in requested_keys:
            raise ValueError(
                "Requested policies contain a duplicate type/id identity. "
                "Use --replace-policies for an intentional full-array replacement."
            )
        requested_keys.add(requested_key)

        if policy_id is not None:
            matches = [
                index
                for index, policy in enumerate(current)
                if _policy_identity(policy) == requested_key
            ]
        else:
            matches = [
                index
                for index, policy in enumerate(current)
                if _policy_identity(policy)[0] == policy_type
            ]
        if len(matches) > 1:
            raise ValueError(
                f"Current policies contain multiple '{policy_type}' entries; "
                "supply an id or update the full array explicitly."
            )
        if matches:
            index = matches[0]
            if index in used_current:
                raise ValueError(
                    "Requested policies resolve to the same current policy."
                )
            used_current.add(index)
            replacements[index] = _merge_policy_value(
                current[index],
                requested,
            )
        else:
            appended.append(_merge_policy_value(None, requested))

    return [
        replacements.get(index, deepcopy(policy))
        for index, policy in enumerate(current)
    ] + appended


def replace_policy_array(requested_policies):
    """Validate an explicit full-array replacement without secret guessing."""
    if not isinstance(requested_policies, list):
        raise ValueError("--policies must be a JSON array.")
    result = []
    for policy in requested_policies:
        canonical = _canonical_policy_for_merge(policy)
        _policy_identity(canonical)
        result.append(_merge_policy_value(
            None,
            canonical,
        ))
    return result


def remove_policies(current_policies, policy_types):
    policy_types = set(policy_types)
    return [
        policy for policy in (current_policies or [])
        if not (isinstance(policy, dict) and policy.get("type") in policy_types)
    ]


def missing_policy_types(current_policies, policy_types):
    """Return requested policy types (in deterministic order) absent from current_policies."""
    requested = set(policy_types or ())
    present = {
        policy.get("type")
        for policy in (current_policies or [])
        if isinstance(policy, dict) and policy.get("type")
    }
    ordered = [pt for pt in _POLICY_TYPE_ORDER if pt in requested and pt not in present]
    extras = sorted(pt for pt in requested if pt not in present and pt not in _POLICY_TYPE_ORDER)
    return ordered + extras


def serialize_policies_for_api(policies, api_version):
    """Serialize normalized CLI policy objects into the target ARM API version wire shape."""
    normalized = new_rp_policies(policies)
    if str(api_version or "").strip() == "2025-09-01-preview" or not isinstance(normalized, list):
        return normalized
    out = []
    for raw in normalized:
        if not isinstance(raw, dict):
            out.append(deepcopy(raw))
            continue
        policy = deepcopy(raw)
        policy_type = policy.get("type")
        if policy_type == "requestRateLimit":
            calls = policy.pop("callsPerPeriod", None)
            if calls is None:
                calls = policy.get("count")
            seconds = policy.pop("periodSeconds", None)
            if seconds is None and "period" in policy:
                seconds = _parse_rate_period_seconds(policy.get("period"))
            if calls is not None:
                policy["count"] = calls
            if isinstance(seconds, int) and not isinstance(seconds, bool):
                policy["period"] = {
                    60: "minute",
                    3600: "hour",
                    86400: "day",
                }.get(seconds, f"PT{seconds}S")
            elif seconds is not None:
                policy["period"] = seconds
        elif policy_type == "costLimit":
            overrides = policy.get("overrides")
            if isinstance(overrides, list):
                converted_overrides = []
                for item in overrides:
                    if isinstance(item, dict):
                        ov = deepcopy(item)
                        claims = ov.get("claims")
                        if isinstance(claims, dict):
                            ov["claims"] = [
                                {"name": str(k), "value": str(v)}
                                for k, v in claims.items()
                            ]
                        converted_overrides.append(ov)
                    else:
                        converted_overrides.append(deepcopy(item))
                policy["overrides"] = converted_overrides
        out.append(policy)
    return out


def _normalize_rate_limit_for_merge(policies):
    if not isinstance(policies, list):
        return policies
    out = []
    for raw in policies:
        if isinstance(raw, dict) and raw.get("type") == "requestRateLimit":
            policy = deepcopy(raw)
            if "count" in policy and "callsPerPeriod" not in policy:
                policy["callsPerPeriod"] = policy.pop("count")
            if "period" in policy and "periodSeconds" not in policy:
                policy["periodSeconds"] = _parse_rate_period_seconds(policy.pop("period"))
            out.append(policy)
        else:
            out.append(raw)
    return out


def apply_policy_updates(current_policies, updates):
    normalized_current = _normalize_rate_limit_for_merge(current_policies)
    if isinstance(updates, Mapping):
        return merge_policies(normalized_current, updates)
    return remove_policies(normalized_current, updates)


def policy_updates(
    values, include_token_limit, _include_reserved=False, include_cost_limit=False,
):  # pylint: disable=too-many-branches,unused-argument
    """Build desired policies from serialized arguments, without command-class dependencies."""
    updates = {}
    if include_token_limit:
        count, period, key = (
            values.get(name)
            for name in ("token_limit", "token_period", "token_counter_key")
        )
        if count is not None or period is not None or key is not None:
            policy = {"type": "tokenLimit"}
            if count is not None:
                policy["count"] = validate_token_limit_count(count)
            if period is not None:
                policy["period"] = period
            if key is not None:
                policy["counterKey"] = (
                    [_normalize_counter_key(value) for value in key]
                    if isinstance(key, list)
                    else key
                )
            updates["tokenLimit"] = policy
    # Content safety policy updates are commented out pending upstream API alignment:
    # if include_content_safety:
    #     severity = values.get("content_safety")
    #     overrides = [values.get(name) for name in (
    #         "hate_severity", "self_harm_severity", "sexual_severity", "violence_severity",
    #     )]
    #     if severity is None:
    #         if any(value is not None for value in overrides):
    #             raise ValueError(
    #                 "--hate-severity, --self-harm-severity, --sexual-severity, "
    #                 "and --violence-severity require --content-safety."
    #             )
    #     else:
    #         updates["contentSafety"] = content_safety_policy(severity, *overrides)
    if include_cost_limit:
        amount = values.get("cost_limit")
        if amount is None:
            amount = values.get("cost_amount")
        period = values.get("cost_period")
        counter_key = values.get("cost_counter_key")
        policy_id = values.get("cost_id")
        overrides = values.get("cost_overrides")
        if any(value is not None for value in (amount, period, counter_key, policy_id, overrides)):
            try:
                updates["costLimit"] = cost_limit_policy(
                    amount, period, counter_key, policy_id, overrides,
                )
            except ValueError as ex:
                raise ValueError(str(ex)) from ex
    return updates


def removed_policy_types(values):
    return {
        policy_type for argument, policy_type in (
            ("remove_token_limit", "tokenLimit"),
            # ("remove_content_safety", "contentSafety"),
            ("remove_cost_limit", "costLimit"),
            ("remove_rate_limit", "requestRateLimit"),
            ("remove_ip_filter", "ipFilter"),
        ) if values.get(argument)
    }
