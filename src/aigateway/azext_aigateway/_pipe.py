# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Validated JSON pipeline composition for provider, model and alias commands."""

import json
import re
import sys

from azure.cli.core.azclierror import InvalidArgumentValueError
from azure.cli.core.aaz import AAZUndefined
try:
    from azure.cli.core.commands.validators import DefaultStr as _DefaultStr
except ImportError:  # pragma: no cover
    class _DefaultStr(str):
        pass

from ._model_alias import default_alias


_RESOURCE = re.compile(
    r"(?P<root>/subscriptions/(?P<subscription>[^/?#\s]+)/resourceGroups/"
    r"(?P<resource_group>[^/?#\s]+)/providers/Microsoft\.ApiManagement/"
    r"(?:service|aigateways)/(?P<gateway_name>[^/?#\s]+))"
    r"/workspaces/default/modelProviders/(?P<provider_name>[^/?#\s]+)"
    r"(?:/models/(?P<model_name>[^/?#\s]+))?",
    re.IGNORECASE,
)


_PIPE_EXAMPLES = {
    "aigateway model list": (
        "az aigateway model-provider list ... -o json | az aigateway model list"
    ),
    "aigateway model-alias list": (
        "az aigateway model list ... -o json | az aigateway model-alias list"
    ),
    "aigateway model-alias create": (
        "az aigateway model list ... -o json | az aigateway model-alias create"
    ),
    "aigateway model-provider import": (
        "az cognitiveservices account list ... -o json | az aigateway model-provider import"
    ),
}


def _records(text, models, command_name=None):
    try:
        value = json.loads(text)
    except ValueError as ex:
        default_example = (
            _PIPE_EXAMPLES["aigateway model-alias create"]
            if models
            else _PIPE_EXAMPLES["aigateway model list"]
        )
        example = _PIPE_EXAMPLES.get(command_name, default_example)
        raise InvalidArgumentValueError(
            "Piped input must be a model/provider JSON object or array. "
            f"Pass '-o json' to the upstream command (for example: {example})."
        ) from ex
    records = value if isinstance(value, list) else [value]
    result = []
    seen = set()
    for record in records:
        resource_id = record.get("id") if isinstance(record, dict) else None
        match = _RESOURCE.fullmatch(resource_id) if isinstance(resource_id, str) else None
        if not match or bool(match["model_name"]) != models:
            raise InvalidArgumentValueError(
                "Each piped object must have a valid default-workspace "
                + ("model" if models else "model-provider") + " ARM id; no request was sent."
            )
        if resource_id.casefold() not in seen:
            result.append((record, match.groupdict()))
            seen.add(resource_id.casefold())
    return result


def _scoped_args(arguments, scope, explicit_subscription=None):
    args = dict(arguments)
    supplied_sub = explicit_subscription or (
        None
        if isinstance(args.get("subscription"), _DefaultStr)
        else args.get("subscription")
    )
    if (
        supplied_sub
        and str(supplied_sub).casefold() != scope["subscription"].casefold()
    ):
        raise InvalidArgumentValueError(
            "Piped resource subscription conflicts with the selected scope; no request was sent."
        )
    for key in ("resource_group", "gateway_name"):
        supplied = args.get(key)
        if isinstance(supplied, _DefaultStr):
            supplied = None
        if supplied and str(supplied).casefold() != scope[key].casefold():
            raise InvalidArgumentValueError(
                f"Piped resource {key} conflicts with the selected scope; no request was sent."
            )
        args[key] = scope[key]
    args["subscription"] = scope["subscription"]
    explicit = args.get("gateway_resource_id")
    if explicit and explicit.casefold() != scope["root"].casefold():
        raise InvalidArgumentValueError("Piped resources conflict with --ids; no request was sent.")
    args["gateway_resource_id"] = scope["root"]
    return args


def route_piped(command, arguments, execute):
    """Return (handled, result), validating the entire input before any mutation."""
    def _unwrap(value):
        if hasattr(value, "_ops"):
            ops = getattr(value, "_ops", None) or ()
            if not ops:
                return None
            if len(ops) == 1 and not ops[0][0]:
                return ops[0][1]
            return [op_data for _, op_data in ops]
        if hasattr(value, "to_serialized_data"):
            return value.to_serialized_data()
        return getattr(value, "value", value)

    arguments = {
        key: _unwrap(value)
        for key, value in arguments.items()
        if value != AAZUndefined
    }
    name = command.name
    if name not in {
        "aigateway model list", "aigateway model-alias list", "aigateway model-alias create",
    }:
        return False, None
    if name == "aigateway model list" and arguments.get("provider_name"):
        return False, None
    if name.endswith(" create") and any(
        arguments.get(key) is not None for key in ("alias_name", "backend_models")
    ):
        return False, None
    if sys.stdin.isatty() or not sys.stdin.readable():
        return False, None
    text = sys.stdin.read()
    if not text.strip():
        return False, None
    records = _records(text, models=name != "aigateway model list", command_name=name)
    if any(arguments.get(key) is not None for key in ("pagination_limit", "pagination_token", "top", "skip_token")):
        raise InvalidArgumentValueError(
            "Piped aggregation cannot use pagination arguments. Filter/page the upstream command instead."
        )
    explicit_subscription = getattr(command, "_explicit_subscription", None)
    operations = []
    names = set()
    for record, scope in records:
        args = _scoped_args(
            arguments, scope, explicit_subscription=explicit_subscription
        )
        if name == "aigateway model list":
            args["provider_name"] = scope["provider_name"]
        elif name.endswith(" create"):
            if "/aigateways/" not in scope["root"].casefold():
                raise InvalidArgumentValueError("Model aliases require a new-RP aigateways resource.")
            if any(arguments.get(key) is not None for key in ("routing_name", "description", "policies")):
                raise InvalidArgumentValueError(
                    "Piped default alias creation cannot combine alias property overrides."
                )
            alias, properties = default_alias(record)
            identity = (scope["root"].casefold(), alias.casefold())
            if identity in names:
                raise InvalidArgumentValueError(
                    "Piped models produce duplicate alias names; select distinct names explicitly. No request was sent."
                )
            names.add(identity)
            args.update(
                alias_name=alias, routing_name=properties["aliasName"],
                backend_models=[{"resource_id": record["id"], "priority": 0, "weight": 100}],
            )
        operations.append(args)
    results = []
    if name == "aigateway model-alias list":
        model_ids = {record["id"].casefold() for record, _ in records}
        roots = set()
        for args in operations:
            root = args["gateway_resource_id"].casefold()
            if root in roots:
                continue
            roots.add(root)
            results.extend(
                alias for alias in execute(args)
                if any(
                    str(backend.get("resourceId", "")).casefold() in model_ids
                    for backend in (alias.get("properties") or {}).get("backendModels", [])
                )
            )
    else:
        for args in operations:
            value = execute(args)
            results.extend(value if name.endswith(" list") else [value])
    return True, results
