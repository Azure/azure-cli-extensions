# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import argparse
import inspect
import json
import os
import sys

from azure.cli.core import AzCommandsLoader
from azure.cli.core.azclierror import InvalidArgumentValueError
from knack.events import EVENT_CLI_POST_EXECUTE

from azext_aigateway._help import helps  # pylint: disable=unused-import

EXTENSION_VERSION = "1.0.0"
EXTENSION_USER_AGENT = f"azext_aigateway/{EXTENSION_VERSION}"

_JSON_OBJECT_OR_LIST_OPTIONS = frozenset({
    "--application-insights",
    "--authentication",
    "--backend-model",
    "--backend-models",
    "--credentials",
    "--custom",
    "--deployment",
    "--deployment-config",
    "--endpoints",
    "--foundry",
    "--github-app",
    "--github-copilot",
    "--headers",
    "--managed-identity",
    "--mcp",
    "--oauth2",
    "--open-api",
    "--open-telemetry",
    "--overrides",
    "--policies",
    "--tags",
})


def _extract_api_version_tokens(tokens):
    """Strip --api-version / --api-version=... from tokens, returning (remaining, value_or_none, saw_flag, missing_value)."""
    remaining = []
    extracted = None
    saw_flag = False
    missing_value = False
    idx = 0
    total = len(tokens)
    while idx < total:
        token = tokens[idx]
        if token == "--":
            remaining.extend(tokens[idx:])
            break
        if token == "--api-version":
            saw_flag = True
            if idx + 1 >= total:
                missing_value = True
                idx += 1
                continue
            extracted = tokens[idx + 1]
            idx += 2
            continue
        if isinstance(token, str) and token.startswith("--api-version="):
            saw_flag = True
            extracted = token.split("=", 1)[1]
            idx += 1
            continue
        remaining.append(token)
        idx += 1
    return remaining, extracted, saw_flag, missing_value


def _find_unexpanded_cli_args():
    """Recover pre-@file-expansion CLI tokens from CLI.invoke frame or sys.argv."""
    frame = inspect.currentframe()
    try:
        cur = frame
        while cur is not None:
            if cur.f_code.co_name == "invoke":
                raw_args = cur.f_locals.get("args")
                if isinstance(raw_args, (list, tuple)):
                    return list(raw_args)
            cur = cur.f_back
    finally:
        del frame
    if len(sys.argv) > 1:
        return list(sys.argv[1:])
    return None


def _is_valid_aaz_shorthand(text):
    try:
        # pylint: disable=import-outside-toplevel,import-error,no-name-in-module
        from azure.cli.core.aaz._shorthand import AAZShortHandSyntaxParser

        AAZShortHandSyntaxParser()(text)
        return True
    except Exception:  # pylint: disable=broad-except
        return False


def _validate_at_file_json_args(raw_tokens):
    """Validate @file JSON inputs before AAZ falls back to shorthand syntax errors."""
    if not raw_tokens:
        return
    first = raw_tokens[0].lower() if isinstance(raw_tokens[0], str) else ""
    if first not in {"aigateway", "aig"}:
        return
    if any(tok in {"-h", "--help"} for tok in raw_tokens):
        return

    prev_option = None
    for token in raw_tokens[1:]:
        if not isinstance(token, str):
            prev_option = None
            continue
        if token == "--":
            break
        opt_name = None
        candidate = None
        if token.startswith("--") and "=" in token:
            opt_name, candidate = token.split("=", 1)
            prev_option = None
        elif token.startswith("-"):
            prev_option = token
            continue
        else:
            opt_name = prev_option
            candidate = token
            prev_option = None

        if not candidate or not candidate.startswith("@") or len(candidate) <= 1:
            continue
        file_ref = candidate[1:]
        expanded_path = os.path.expanduser(file_ref)
        if not os.path.isfile(expanded_path):
            continue
        is_json_ext = file_ref.lower().endswith(".json")
        is_json_opt = opt_name in _JSON_OBJECT_OR_LIST_OPTIONS
        if not is_json_ext and not is_json_opt:
            continue
        try:
            with open(expanded_path, "r", encoding="utf-8-sig") as handle:
                content = handle.read()
        except OSError:
            continue

        stripped = content.lstrip()
        if not is_json_ext and stripped[:1] not in {"{", "["}:
            continue
        try:
            json.loads(content)
        except json.JSONDecodeError as exc:
            if not is_json_ext and _is_valid_aaz_shorthand(content):
                continue
            raise InvalidArgumentValueError(
                f"Invalid JSON in '{file_ref}' (line {exc.lineno}, column {exc.colno}): {exc.msg}"
            ) from exc


def _clear_api_version_override(cli_ctx, **_):
    cli_ctx.data.pop("aigateway_api_version", None)
    cli_ctx.unregister_event(EVENT_CLI_POST_EXECUTE, _clear_api_version_override)


def _pre_parse_aigateway_args(cli_ctx, **kwargs):
    from ._rp import validate_api_version_override

    args = kwargs.get("args")
    if not isinstance(args, list) or not args:
        return
    first = args[0].lower() if isinstance(args[0], str) else ""
    if first not in {"aigateway", "aig"}:
        return

    raw_tokens = _find_unexpanded_cli_args()
    _validate_at_file_json_args(raw_tokens if raw_tokens is not None else args)

    if any(tok in {"-h", "--help"} for tok in args):
        return

    remaining, api_ver, saw_flag, missing_val = _extract_api_version_tokens(args)
    if saw_flag:
        if missing_val:
            raise InvalidArgumentValueError("--api-version requires a non-empty value.")
        validated = validate_api_version_override(api_ver, reject_empty=True)
        data = getattr(cli_ctx, "data", None)
        if isinstance(data, dict):
            data["aigateway_api_version"] = validated
            cli_ctx.register_event(EVENT_CLI_POST_EXECUTE, _clear_api_version_override)
        args[:] = remaining


def _ensure_extension_user_agent(cli_ctx=None):
    current = os.environ.get("AZURE_HTTP_USER_AGENT", "").strip()
    tokens = current.split() if current else []
    if EXTENSION_USER_AGENT not in tokens:
        os.environ["AZURE_HTTP_USER_AGENT"] = (
            f"{current} {EXTENSION_USER_AGENT}".strip()
            if current
            else EXTENSION_USER_AGENT
        )
    data = getattr(cli_ctx, "data", None)
    if isinstance(data, dict) and not data.get("command_extension_name"):
        data.setdefault("command_extension_name", "aigateway")


def _validate_change_reference(value):
    if value == "":
        raise argparse.ArgumentTypeError(
            "--change-reference cannot be empty."
        )
    return value


def _configure_change_reference_validation(_, **kwargs):
    from ._rp import _resolve_subscription

    class _SubscriptionAction(argparse.Action):  # pylint: disable=too-few-public-methods
        def __call__(self, parser, namespace, value, option_string=None):
            cli_ctx = getattr(getattr(namespace, "_cmd", None), "cli_ctx", None)
            namespace._subscription = _resolve_subscription(cli_ctx, value)  # pylint: disable=protected-access

    command_table = kwargs["commands_loader"].command_table
    for command in command_table.values():
        argument = command.arguments.get("_change_reference")
        if argument is not None:
            argument.type.settings["type"] = _validate_change_reference
        sub_arg = command.arguments.get("_subscription")
        if sub_arg is not None:
            sub_arg.type.settings["action"] = _SubscriptionAction


class AIGatewayCommandsLoader(AzCommandsLoader):

    def __init__(self, cli_ctx=None):
        from azure.cli.core.commands import CliCommandType

        custom_command_type = CliCommandType(
            operations_tmpl="azext_aigateway.custom#{}"
        )
        super().__init__(
            cli_ctx=cli_ctx,
            custom_command_type=custom_command_type,
        )
        _ensure_extension_user_agent(self.cli_ctx)
        from knack import events

        # Core adds this global policy argument after the command table is
        # built; register after it to validate the value before its action
        # stores the reference in the CLI context.
        self.cli_ctx.register_event(
            events.EVENT_INVOKER_POST_CMD_TBL_CREATE,
            _configure_change_reference_validation,
        )
        self.cli_ctx.register_event(
            events.EVENT_INVOKER_PRE_PARSE_ARGS,
            _pre_parse_aigateway_args,
        )
        from ._rp import capture_gateway_target

        self.cli_ctx.register_event(
            events.EVENT_INVOKER_POST_PARSE_ARGS,
            capture_gateway_target,
        )

    def load_command_table(self, args):
        from azure.cli.core.aaz import load_aaz_command_table

        from azext_aigateway.commands import load_command_table

        # Callers such as azdev's linter (and `az` in full-load modes) invoke
        # this with args=None to request the complete command table. Keep
        # aaz_args as None in that case so load_aaz_command_table performs
        # full discovery instead of a prefix-scoped load.
        cleaned_args = _extract_api_version_tokens(args)[0] if isinstance(args, list) else args
        aaz_args = (
            ["aigateway", *cleaned_args[1:]]
            if cleaned_args and cleaned_args[0].lower() == "aig"
            else cleaned_args
        )
        if aaz_args and aaz_args[:2] == ["aigateway", "model-provider"]:
            # Public command naming is independent from the generated AAZ
            # package layout, which follows the ARM model/provider hierarchy.
            aaz_args = ["aigateway", "model", "provider", *aaz_args[2:]]
        try:
            from . import aaz
        except ImportError:
            aaz = None
        if aaz:
            load_aaz_command_table(
                loader=self,
                aaz_pkg_name=aaz.__name__,
                args=aaz_args,
            )
        load_command_table(self, args)
        return self.command_table

    def load_arguments(self, command):
        from azext_aigateway._params import load_arguments

        load_arguments(self, command)


COMMAND_LOADER_CLS = AIGatewayCommandsLoader
