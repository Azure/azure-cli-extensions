# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import contextlib
import importlib.util
import io
import unittest
from unittest.mock import patch

try:
    AZURE_CLI_AVAILABLE = (
        importlib.util.find_spec("azure.cli.core") is not None
    )
except ModuleNotFoundError:
    AZURE_CLI_AVAILABLE = False

try:
    FULL_AZURE_CLI_AVAILABLE = (
        importlib.util.find_spec("azure.cli.command_modules.resource")
        is not None
    )
except ModuleNotFoundError:
    FULL_AZURE_CLI_AVAILABLE = False

if AZURE_CLI_AVAILABLE:
    import yaml

    from azure.cli.core import get_default_cli

    from azext_aigateway import COMMAND_LOADER_CLS
    from azext_aigateway._help import HELP_ENTRIES
else:
    get_default_cli = None
    HELP_ENTRIES = {}


GROUPS = {
    "aigateway",
    "aigateway api-key",
    "aigateway identity",
    "aigateway mcp",
    "aigateway mcp oauth",
    "aigateway mcp source",
    "aigateway model",
    "aigateway model policy",
    "aigateway model-alias",
    "aigateway model-provider",
    "aigateway network",
    "aigateway network private-endpoint-connection",
    "aigateway network private-link-resource",
    "aigateway policy",
    "aigateway telemetry-exporter",
}

COMMANDS = {
    "aigateway create",
    "aigateway api-key create",
    "aigateway api-key delete",
    "aigateway api-key list",
    "aigateway api-key list-secrets",
    "aigateway api-key regenerate",
    "aigateway api-key regenerate-primary-key",
    "aigateway api-key regenerate-secondary-key",
    "aigateway api-key show",
    "aigateway api-key update",
    "aigateway delete",
    "aigateway identity assign",
    "aigateway identity remove",
    "aigateway identity show",
    "aigateway identity wait",
    "aigateway list",
    "aigateway mcp authorize",
    "aigateway mcp create",
    "aigateway mcp delete",
    "aigateway mcp list",
    "aigateway mcp oauth get-login-link",
    "aigateway mcp show",
    "aigateway mcp source add",
    "aigateway mcp source list",
    "aigateway mcp source remove",
    "aigateway mcp update",
    "aigateway model create",
    "aigateway model delete",
    "aigateway model list",
    "aigateway model policy list",
    "aigateway model policy remove",
    "aigateway model policy set",
    "aigateway model policy set-cost-limit",
    "aigateway model policy set-token-limit",
    "aigateway model-alias create",
    "aigateway model-alias delete",
    "aigateway model-alias list",
    "aigateway model-alias show",
    "aigateway model-alias set",
    "aigateway model-alias update",
    "aigateway model-provider create",
    "aigateway model-provider delete",
    "aigateway model-provider import",
    "aigateway model-provider list",
    "aigateway model-provider show",
    "aigateway model-provider sync",
    "aigateway model-provider update",
    "aigateway model show",
    "aigateway model get",
    "aigateway model update",
    "aigateway network private-endpoint-connection approve",
    "aigateway network private-endpoint-connection delete",
    "aigateway network private-endpoint-connection list",
    "aigateway network private-endpoint-connection reject",
    "aigateway network private-endpoint-connection show",
    "aigateway network private-endpoint-connection wait",
    "aigateway network private-link-resource list",
    "aigateway network show",
    "aigateway network update",
    "aigateway network wait",
    "aigateway show",
    "aigateway policy list",
    "aigateway policy remove",
    "aigateway policy set",
    "aigateway policy set-cost-limit",
    "aigateway policy set-ip-filter",
    "aigateway policy set-rate-limit",
    "aigateway policy set-token-limit",
    "aigateway telemetry-exporter create",
    "aigateway telemetry-exporter delete",
    "aigateway telemetry-exporter list",
    "aigateway telemetry-exporter show",
    "aigateway telemetry-exporter update",
    "aigateway update",
    "aigateway version",
    "aigateway wait",
}


@unittest.skipUnless(
    get_default_cli,
    "Run with the Python environment bundled with Azure CLI.",
)
class HelpTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.commands = {}
        cls.groups = {}
        targets = (
            ["aigateway"],
            ["aigateway", "api-key", "show"],
            ["aigateway", "identity", "show"],
            ["aigateway", "model-alias", "show"],
            ["aigateway", "model-provider", "delete"],
            ["aigateway", "mcp", "oauth", "get-login-link"],
            [
                "aigateway",
                "network",
                "private-endpoint-connection",
                "show",
            ],
        )
        for target in targets:
            loader = COMMAND_LOADER_CLS(cli_ctx=get_default_cli())
            cls.commands.update(loader.load_command_table(target))
            cls.groups.update(loader.command_group_table)

    def test_help_covers_every_reachable_group_and_command(self):
        self.assertEqual(GROUPS | COMMANDS, set(HELP_ENTRIES))
        self.assertEqual(
            COMMANDS,
            {
                name
                for name in self.commands
                if name.startswith("aigateway ")
            },
        )
        self.assertEqual(
            GROUPS,
            {
                name
                for name in self.groups
                if name == "aigateway" or name.startswith("aigateway ")
            },
        )

        for name in sorted(GROUPS):
            with self.subTest(surface=name):
                self.assertEqual(
                    yaml.safe_load(HELP_ENTRIES[name]),
                    self.groups[name].help,
                )
        for name in sorted(COMMANDS):
            with self.subTest(surface=name):
                self.assertEqual(
                    yaml.safe_load(HELP_ENTRIES[name]),
                    self.commands[name].help,
                )

    def test_every_surface_has_concise_summary_and_examples(self):
        for name, help_text in sorted(HELP_ENTRIES.items()):
            with self.subTest(surface=name):
                data = yaml.safe_load(help_text)
                expected_type = "group" if name in GROUPS else "command"
                self.assertEqual(expected_type, data["type"])
                self.assertTrue(data["short-summary"].strip())
                self.assertLessEqual(len(data["short-summary"]), 100)
                self.assertGreaterEqual(len(data["examples"]), 1)
                self.assertLessEqual(len(data["examples"]), 3)
                for example in data["examples"]:
                    self.assertTrue(example["name"].strip())
                    text = example["text"]
                    if " | " in text:
                        self.assertTrue(text.startswith("az "))
                        self.assertTrue(
                            any(stage.strip().startswith(f"az {name}") for stage in text.split("|")[1:])
                        )
                    else:
                        self.assertTrue(text.startswith(f"az {name}"))

    def test_help_documents_known_service_limitations_and_output_shapes(self):
        self.assertNotIn("-n default", HELP_ENTRIES["aigateway api-key show"])
        self.assertNotIn("-n default", HELP_ENTRIES["aigateway api-key list-secrets"])
        self.assertIn("-n master", HELP_ENTRIES["aigateway api-key show"])
        self.assertIn("-n master", HELP_ENTRIES["aigateway api-key list-secrets"])
        self.assertIn("service replaces the supplied display name", HELP_ENTRIES["aigateway api-key create"])
        self.assertIn("new-RP aigateways and legacy service gateways", HELP_ENTRIES["aigateway network private-endpoint-connection"])
        self.assertIn("failureMode", HELP_ENTRIES["aigateway mcp update"])
        self.assertIn("policies array", HELP_ENTRIES["aigateway model policy set-token-limit"])

    def test_representative_help_is_task_oriented(self):
        expected_summaries = {
            "aigateway": "Manage Azure AI Gateway resources.",
            "aigateway identity": (
                "Manage identities assigned to an Azure AI Gateway."
            ),
            "aigateway model create": (
                "Onboard one existing Foundry deployment, or create a "
                "model registration directly."
            ),
            "aigateway mcp create": (
                "Create an MCP server registration with one or more endpoints."
            ),
        }
        for name, summary in expected_summaries.items():
            with self.subTest(surface=name):
                data = yaml.safe_load(HELP_ENTRIES[name])
                self.assertEqual(summary, data["short-summary"])
                self.assertIn("az aigateway", data["examples"][0]["text"])

        model_help = yaml.safe_load(
            HELP_ENTRIES["aigateway model create"]
        )
        self.assertIn("low-level", model_help["long-summary"])
        self.assertIn("idempotent", model_help["long-summary"])

        delete_help = yaml.safe_load(HELP_ENTRIES["aigateway delete"])
        self.assertIn("soft-delete", delete_help["long-summary"])
        self.assertIn(
            "az apim deletedservice purge",
            delete_help["long-summary"],
        )
        self.assertIn(
            "--yes",
            delete_help["examples"][1]["text"],
        )

        identity_wait_help = yaml.safe_load(
            HELP_ENTRIES["aigateway identity wait"]
        )
        self.assertIn(
            "parent gateway",
            identity_wait_help["long-summary"],
        )
        self.assertIn(
            "does not wait for a specific identity field",
            identity_wait_help["long-summary"],
        )

    def test_old_register_and_unregister_help_keys_are_removed(self):
        for stale_key in (
            "aigateway model register",
            "aigateway model unregister",
            "aigateway mcp register",
            "aigateway mcp unregister",
        ):
            self.assertNotIn(stale_key, HELP_ENTRIES)

    @unittest.skipUnless(
        FULL_AZURE_CLI_AVAILABLE,
        "Run with the complete Azure CLI distribution.",
    )
    @patch("azure.cli.core.util.show_updates_available")
    def test_every_surface_renders_local_help_without_azure_calls(self, _show_updates):
        for name in sorted(GROUPS | COMMANDS):
            with self.subTest(surface=name):
                stdout = io.StringIO()
                stderr = io.StringIO()
                with contextlib.redirect_stdout(stdout):
                    with contextlib.redirect_stderr(stderr):
                        with self.assertRaises(SystemExit) as raised:
                            get_default_cli().invoke(
                                [*name.split(), "--help"]
                            )
                self.assertEqual(0, raised.exception.code)
                rendered = stdout.getvalue() + stderr.getvalue()
                data = yaml.safe_load(HELP_ENTRIES[name])
                rendered = " ".join(rendered.split())
                self.assertIn(
                    " ".join(data["short-summary"].split()),
                    rendered,
                )
                self.assertIn(
                    " ".join(data["examples"][0]["name"].split()),
                    rendered,
                )

    def test_examples_avoid_unimplemented_and_literal_secrets(self):
        all_help = "\n".join(HELP_ENTRIES.values())

        self.assertNotIn("\u2014", all_help)
        self.assertNotIn('"value":"secret"', all_help)
        self.assertIn("${AI_PROVIDER_API_KEY}", all_help)
