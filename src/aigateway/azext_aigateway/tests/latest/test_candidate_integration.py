# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Credential-free checks for the combined TEST READY candidate layer."""

import importlib.util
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

    from azext_aigateway import COMMAND_LOADER_CLS
    from azext_aigateway.custom import (
        McpUpdate,
        Version,
        _preserve_endpoint_secrets,
        version_info,
    )
else:
    get_default_cli = None


@unittest.skipUnless(
    get_default_cli,
    "Run with the Python environment bundled with Azure CLI.",
)
class CandidateIntegrationTests(unittest.TestCase):

    def test_combined_stack_exposes_only_the_aligned_top_level_surface(self):
        loader = COMMAND_LOADER_CLS(cli_ctx=get_default_cli())
        command_table = loader.load_command_table(["aigateway"])

        for command in (
            "aigateway version",
            "aigateway model-provider create",
            "aigateway model list",
            "aigateway api-key regenerate",
            "aigateway mcp authorize",
            "aigateway mcp update",
        ):
            with self.subTest(command=command):
                self.assertIn(command, command_table)

        self.assertIsInstance(command_table["aigateway version"], Version)
        self.assertIsInstance(command_table["aigateway mcp update"], McpUpdate)
        self.assertNotIn("aigateway import", command_table)
        self.assertFalse(
            any(
                name.startswith("aigateway model provider")
                for name in command_table
            )
        )

    def test_version_and_secret_preservation_features_coexist(self):
        with (
            patch("azext_aigateway.custom.metadata.distributions", return_value=[]),
            patch(
                "azext_aigateway.custom.metadata.version",
                return_value="1.2.3",
            ),
        ):
            self.assertEqual("1.2.3", version_info()["extensionVersion"])

        merged = _preserve_endpoint_secrets(
            [
                {
                    "namespace": "oauth",
                    "credentials": {
                        "type": "oauth2",
                        "oauth2": {"clientId": "candidate"},
                    },
                }
            ],
            [
                {
                    "namespace": "oauth",
                    "credentials": {
                        "type": "oauth2",
                        "oauth2": {"clientSecret": "preserved"},
                    },
                }
            ],
        )
        self.assertEqual(
            "preserved",
            merged[0]["credentials"]["oauth2"]["clientSecret"],
        )


if __name__ == "__main__":
    unittest.main()
