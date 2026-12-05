# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Credential-free regression tests for `--next-token` validation.

A non-ASCII `--next-token` used to abort with an unhandled traceback
because `base64.b64decode` raises a bare `ValueError` (chained from
`UnicodeEncodeError`) that the upstream AAZ pagination format does not
catch. These tests prove every paginated command now reports the same
`InvalidArgumentValue` an equally invalid ASCII token reports, that valid
tokens still decode unchanged, and that no paginated command is left
without the shared validation. See docs/testing.md for what this layer
proves versus the live canary.
"""

import base64
import importlib.util
import json
import unittest
from unittest.mock import patch

try:
    AZURE_CLI_AVAILABLE = (
        importlib.util.find_spec("azure.cli.core") is not None
    )
except ModuleNotFoundError:
    AZURE_CLI_AVAILABLE = False

if AZURE_CLI_AVAILABLE:
    from azure.cli.core import get_default_cli
    from azure.cli.core.azclierror import InvalidArgumentValueError

    from azext_aigateway import COMMAND_LOADER_CLS
    from azext_aigateway.custom import _PaginationTokenArgFormat
else:
    get_default_cli = None

# The nine public paginated commands.
# `model list` selects either the workspace or provider-scoped generated
# paging operation, but both share this command's argument schema.
PAGINATED_COMMANDS = (
    "aigateway list",
    "aigateway api-key list",
    "aigateway mcp list",
    "aigateway model list",
    "aigateway model-alias list",
    "aigateway model-provider list",
    "aigateway network private-endpoint-connection list",
    "aigateway network private-link-resource list",
    "aigateway telemetry-exporter list",
)

# Superset of the required arguments across the paginated commands, so a
# single dict can drive all of them without reaching Azure.
COMMAND_ARGS = {
    "subscription": "00000000-0000-0000-0000-000000000000",
    "resource_group": "rg-aigateway",
    "gateway_name": "aigw-contoso",
    "workspace_name": "default",
    "provider_name": "provider-contoso",
    "name": "default",
    "connection_name": "connection-contoso",
    "gateway_resource_id": (
        "/subscriptions/00000000-0000-0000-0000-000000000000"
        "/resourceGroups/rg-aigateway/providers/Microsoft.ApiManagement/service/aigw-contoso"
    ),
}


def _paginated_command_table():
    loader = COMMAND_LOADER_CLS(cli_ctx=get_default_cli())
    command_table = loader.load_command_table(["aigateway"])
    return {
        name: command
        for name, command in command_table.items()
        if name.startswith("aigateway ")
        and getattr(command, "AZ_SUPPORT_PAGINATION", False)
    }


def _handle(command, token):
    return command._handler({**COMMAND_ARGS, "pagination_token": token})


def _handle_ignoring_legacy_alias(name, command, args):
    # COMMAND_ARGS targets a legacy service gateway, which alias commands
    # reject by design after the arguments (and token) have been parsed.
    try:
        if name == "aigateway telemetry-exporter list":
            telemetry_args = dict(args)
            telemetry_args["gateway_resource_id"] = (
                "/subscriptions/sub/resourceGroups/rg-aigateway/"
                "providers/Microsoft.ApiManagement/aigateways/aigw-contoso"
            )
            with patch("azext_aigateway._rp.read_child", return_value=[]):
                command._handler(telemetry_args)
            return
        if name == "aigateway model list":
            with patch(
                "azext_aigateway._rp._ensure_legacy_model_provider"
            ):
                command._handler(args)
            return
        command._handler(args)
    except InvalidArgumentValueError as error:
        if name != "aigateway model-alias list" or "legacy service" not in str(error):
            raise


@unittest.skipUnless(
    AZURE_CLI_AVAILABLE,
    "azure-cli-core is required for command registration tests",
)
class PaginationTokenValidationTests(unittest.TestCase):
    def test_non_ascii_token_reports_an_argument_error(self):
        table = _paginated_command_table()

        for name in PAGINATED_COMMANDS:
            with self.subTest(command=name):
                self.assertIn(name, table)
                with self.assertRaisesRegex(
                    InvalidArgumentValueError,
                    r"--next-token: Invalid Base64 string\.",
                ):
                    _handle(table[name], "源雪")

    def test_non_ascii_token_matches_the_ascii_control_case(self):
        table = _paginated_command_table()

        for name in PAGINATED_COMMANDS:
            with self.subTest(command=name):
                command = table[name]
                with self.assertRaises(InvalidArgumentValueError) as ascii_:
                    _handle(command, "zzz")
                with self.assertRaises(InvalidArgumentValueError) as other:
                    _handle(command, "源雪")
                self.assertEqual(
                    str(other.exception),
                    str(ascii_.exception),
                )

    def test_smart_quoted_and_mixed_tokens_are_rejected_cleanly(self):
        command = _paginated_command_table()["aigateway list"]
        valid = base64.b64encode(
            json.dumps({"next_link": None, "offset": 0}).encode("utf-8")
        ).decode("utf-8")

        for token in ("\u201ceyJhIjogMX0=\u201d", f"{valid}\u00a0", "café"):
            with self.subTest(token=token):
                with self.assertRaisesRegex(
                    InvalidArgumentValueError,
                    r"--next-token: Invalid Base64 string\.",
                ):
                    _handle(command, token)

    def test_model_list_paths_share_argument_validation(self):
        command = _paginated_command_table()["aigateway model list"]
        base_args = {
            name: value
            for name, value in COMMAND_ARGS.items()
            if name != "provider_name"
        }

        for provider_name in (None, "provider-contoso"):
            with self.subTest(provider_name=provider_name):
                args = dict(base_args)
                if provider_name:
                    args["provider_name"] = provider_name
                with self.assertRaisesRegex(
                    InvalidArgumentValueError,
                    r"--next-token: Invalid Base64 string\.",
                ):
                    command._handler(
                        {**args, "pagination_token": "源雪"}
                    )

    def test_valid_token_still_decodes_and_paginates(self):
        token = base64.b64encode(
            json.dumps(
                {"next_link": "https://management.azure.com/next", "offset": 3}
            ).encode("utf-8")
        ).decode("utf-8")

        for name, command in _paginated_command_table().items():
            with self.subTest(command=name):
                _handle_ignoring_legacy_alias(
                    name,
                    command,
                    {**COMMAND_ARGS, "pagination_token": token},
                )
                self.assertEqual(
                    command.ctx.args.pagination_token.to_serialized_data(),
                    '{"next_link": "https://management.azure.com/next", "offset": 3}',
                )

    def test_omitted_token_is_left_alone(self):
        for name, command in _paginated_command_table().items():
            with self.subTest(command=name):
                _handle_ignoring_legacy_alias(name, command, dict(COMMAND_ARGS))

    def test_ascii_tokens_keep_their_specific_validation_errors(self):
        command = _paginated_command_table()["aigateway model list"]
        cases = {
            "eyJhIjogMX0=": "`next_link` or `offset` doesn't exist.",
            "bm90IGpzb24=": "Invalid JSON object.",
            "MQ==": "Decoded object is not a dictionary.",
        }

        for token, message in cases.items():
            with self.subTest(token=token):
                with self.assertRaises(InvalidArgumentValueError) as raised:
                    _handle(command, token)
                self.assertIn(message, str(raised.exception))

    def test_every_paginated_command_validates_its_token(self):
        table = _paginated_command_table()

        self.assertEqual(set(table), set(PAGINATED_COMMANDS))
        for name, command in table.items():
            with self.subTest(command=name):
                schema = command.get_arguments_schema()
                self.assertIsInstance(
                    schema.pagination_token._fmt,
                    _PaginationTokenArgFormat,
                )


if __name__ == "__main__":
    unittest.main()
