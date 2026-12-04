# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Credential-free tests for `az aigateway version`."""

import importlib.util
from pathlib import Path
import tempfile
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
    from azure.cli.core.azclierror import CLIError

    from azext_aigateway import COMMAND_LOADER_CLS
    from azext_aigateway import custom
    from azext_aigateway._rp import API_VERSION, LEGACY_API_VERSION
    from azext_aigateway.custom import Version, version_info
else:
    get_default_cli = None


@unittest.skipUnless(
    get_default_cli,
    "Run with the Python environment bundled with Azure CLI.",
)
class VersionCommandTests(unittest.TestCase):

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        package_file = str(Path(directory.name) / "azext_aigateway" / "custom.py")
        self.package_file_patch = patch.object(custom, "__file__", package_file)
        self.package_file_patch.start()
        self.addCleanup(self.package_file_patch.stop)

    def test_loaded_wheel_metadata_wins_over_ambient_editable_version(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ambient = root / "site-packages"
            installed = root / "extensions" / "aigateway"
            for location, version in ((ambient, "1.0.0b9"), (installed, "1.0.0b10")):
                info = location / f"aigateway-{version}.dist-info"
                info.mkdir(parents=True)
                (info / "METADATA").write_text(
                    f"Metadata-Version: 2.1\nName: aigateway\nVersion: {version}\n"
                )
            with (
                patch("sys.path", [str(ambient), str(installed)]),
                patch.object(custom, "__file__", str(installed / "azext_aigateway" / "custom.py")),
            ):
                self.assertEqual("1.0.0b9", custom.metadata.version("aigateway"))
                self.assertEqual("1.0.0b10", version_info()["extensionVersion"])

    def test_multiple_adjacent_distributions_fail_regardless_of_discovery_order(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for version in ("1.0.0b9", "1.0.0b10"):
                info = root / f"aigateway-{version}.dist-info"
                info.mkdir()
                (info / "METADATA").write_text(
                    f"Metadata-Version: 2.1\nName: aigateway\nVersion: {version}\n"
                )
            distributions = list(custom.metadata.distributions(path=[str(root)]))
            self.assertEqual(2, len(distributions))
            for items in (distributions, list(reversed(distributions))):
                with (
                    self.subTest(versions=[item.version for item in items]),
                    patch.object(custom.metadata, "distributions", return_value=items),
                    patch.object(custom.metadata, "version") as ambient_version,
                    self.assertRaisesRegex(CLIError, "Multiple aigateway distributions"),
                ):
                    version_info()
                ambient_version.assert_not_called()

    def test_returns_stable_structured_output_and_exact_package_version(self):
        with patch(
            "azext_aigateway.custom.metadata.version",
            return_value="9.8.7",
        ) as package_version:
            result = version_info()

        package_version.assert_called_once_with("aigateway")
        self.assertEqual(
            {
                "extensionName": "aigateway",
                "extensionVersion": "9.8.7",
                "apiVersion": API_VERSION,
                "defaultApiVersion": API_VERSION,
                "apiVersions": {"aigateways": API_VERSION, "service": LEGACY_API_VERSION},
            },
            result,
        )

    def test_reuses_supported_api_version_constant(self):
        with (
            patch("azext_aigateway._rp.API_VERSION", "future-api"),
            patch(
                "azext_aigateway.custom.metadata.version",
                return_value="1.2.3",
            ),
        ):
            result = version_info()
            self.assertEqual("future-api", result["apiVersion"])
            self.assertEqual("future-api", result["defaultApiVersion"])
            self.assertEqual("future-api", result["apiVersions"]["aigateways"])
            self.assertEqual(LEGACY_API_VERSION, result["apiVersions"]["service"])

    def test_respects_flag_config_and_env_api_version_overrides(self):
        with patch("azext_aigateway.custom.metadata.version", return_value="1.0.0b34"):
            with patch.dict("os.environ", {"AZURE_AIGATEWAY_API_VERSION": "2025-09-01-preview"}, clear=False):
                env_result = version_info()
                self.assertEqual("2025-09-01-preview", env_result["apiVersion"])
                self.assertEqual(API_VERSION, env_result["defaultApiVersion"])
                self.assertEqual("2025-09-01-preview", env_result["apiVersions"]["aigateways"])

            cli = get_default_cli()
            cli.data["aigateway_api_version"] = "2025-09-01-preview"
            cmd = type("Cmd", (), {"cli_ctx": cli})()
            flag_result = version_info(cmd)
            self.assertEqual("2025-09-01-preview", flag_result["apiVersion"])
            self.assertEqual(API_VERSION, flag_result["defaultApiVersion"])

    def test_missing_package_metadata_raises_explicit_error(self):
        with (
            patch(
                "azext_aigateway.custom.metadata.version",
                side_effect=custom.metadata.PackageNotFoundError("aigateway"),
            ),
            self.assertRaisesRegex(
                CLIError,
                (
                    "Unable to determine the installed aigateway extension "
                    "version.*package metadata for 'aigateway' is unavailable"
                ),
            ),
        ):
            version_info()

    def test_command_is_registered_and_invokes_without_network_calls(self):
        loader = COMMAND_LOADER_CLS(cli_ctx=get_default_cli())
        table = loader.load_command_table(["aigateway", "version"])

        self.assertIn("aigateway version", table)
        self.assertIsInstance(table["aigateway version"], Version)
        with patch(
            "azext_aigateway.custom.metadata.version",
            return_value="4.5.6",
        ):
            self.assertEqual(
                {
                    "extensionName": "aigateway",
                    "extensionVersion": "4.5.6",
                    "apiVersion": API_VERSION,
                    "defaultApiVersion": API_VERSION,
                    "apiVersions": {"aigateways": API_VERSION, "service": LEGACY_API_VERSION},
                },
                table["aigateway version"]({}),
            )


if __name__ == "__main__":
    unittest.main()
