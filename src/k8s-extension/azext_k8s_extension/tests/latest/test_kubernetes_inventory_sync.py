# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import hashlib
import io
import sys
import tarfile
import unittest
from configparser import ConfigParser
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from azure.cli.core.azclierror import (
    AzureResponseError, CLIInternalError, InvalidArgumentValueError, MutuallyExclusiveArgumentError,
)

from azext_k8s_extension import custom
from azext_k8s_extension.partner_extensions import KubernetesInventorySync

from .MockClasses import MockCommand

EXTENSION_TYPE = "microsoft.kubernetesinventory.sync"
GRAFANA_ID = (
    "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg"
    "/providers/Microsoft.Dashboard/grafana/grafana"
)
GRAFANA_SETTINGS = [{"importGrafana": "true", "grafanaResourceId": GRAFANA_ID, "operator.enabled": "true"}]


class GrafanaCommandTestCase(unittest.TestCase):
    def setUp(self):
        self.cmd = MockCommand()
        self.cmd.cli_ctx.config = ConfigParser()
        self.cmd.cli_ctx.cloud.endpoints.active_directory = "https://login.example.test"

    def _create(self, **kwargs):
        return custom.create_k8s_extension(
            self.cmd, MagicMock(), "rg", "cluster", "inventory", "connectedClusters", EXTENSION_TYPE,
            scope="cluster", configuration_settings=[dict(s) for s in GRAFANA_SETTINGS], **kwargs)

    def _update(self, *, current_version="0.0.7", **kwargs):
        client = MagicMock()
        client.get.return_value = SimpleNamespace(
            extension_type=EXTENSION_TYPE, version="0.0.7", current_version=current_version)
        return custom.update_k8s_extension(
            self.cmd, client, "rg", "cluster", "inventory", "connectedClusters",
            configuration_settings=[dict(s) for s in GRAFANA_SETTINGS], yes=True, **kwargs)


@patch.object(KubernetesInventorySync, "latest_registered_version", return_value="0.0.7")
@patch.object(KubernetesInventorySync, "import_grafana_dashboards")
@patch.object(custom, "sdk_no_wait")
@patch.object(custom, "validate_cc_registration")
@patch.object(custom, "is_dogfood_cluster", return_value=True)
class TestGrafanaImportOrdering(GrafanaCommandTestCase):
    def test_create_rejected_by_common_validation_does_not_import(self, _, __, sdk_no_wait, import_dashboards, ___):
        with self.assertRaises(MutuallyExclusiveArgumentError):
            self._create(version="0.0.7", auto_upgrade_mode="compatible")
        import_dashboards.assert_not_called()
        sdk_no_wait.assert_not_called()

    def test_update_rejected_by_common_validation_does_not_import(self, _, __, sdk_no_wait, import_dashboards, ___):
        with self.assertRaises(MutuallyExclusiveArgumentError):
            self._update(auto_upgrade_minor_version=True, auto_upgrade_mode="patch")
        import_dashboards.assert_not_called()
        sdk_no_wait.assert_not_called()

    def test_valid_create_imports_and_omits_grafana_settings(self, _, __, sdk_no_wait, import_dashboards, ___):
        self._create(version="0.0.7", auto_upgrade_minor_version=False)
        import_dashboards.assert_called_once()
        self.assertEqual((GRAFANA_ID, "0.0.7"), import_dashboards.call_args.args[1:])
        extension = sdk_no_wait.call_args.args[-1]
        self.assertEqual({"operator.enabled": "true"}, extension.configuration_settings)

    def test_valid_update_imports_installed_version(self, _, __, sdk_no_wait, import_dashboards, ___):
        self._update(current_version="0.0.6")
        import_dashboards.assert_called_once()
        self.assertEqual((GRAFANA_ID, "0.0.6"), import_dashboards.call_args.args[1:])
        sdk_no_wait.assert_called_once()

    def test_update_without_installed_version_does_not_import(self, _, __, sdk_no_wait, import_dashboards, ___):
        with self.assertRaisesRegex(InvalidArgumentValueError, "installed chart version is unavailable"):
            self._update(current_version=None)
        import_dashboards.assert_not_called()
        sdk_no_wait.assert_not_called()


class TestGrafanaChartImport(GrafanaCommandTestCase):
    def setUp(self):
        super().setUp()
        self.get = MagicMock()
        self.run = MagicMock()
        self.submit = MagicMock()
        for patcher in (
            patch.object(custom, "sdk_no_wait", self.submit),
            patch.object(custom, "validate_cc_registration"),
            patch.object(custom, "is_dogfood_cluster", return_value=True),
            patch.object(KubernetesInventorySync, "_require_amg_extension"),
            patch.object(KubernetesInventorySync, "_get_grafana_workspace", return_value={"name": "grafana"}),
            patch.object(KubernetesInventorySync.requests, "get", self.get),
            patch.object(KubernetesInventorySync.subprocess, "run", self.run),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _serve_chart(self, files, digest=None):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w:gz") as archive:
            for name, content in files.items():
                member = tarfile.TarInfo(name)
                member.size = len(content)
                archive.addfile(member, io.BytesIO(content))
        blob = data.getvalue()
        digest = digest or "sha256:" + hashlib.sha256(blob).hexdigest()
        manifest = MagicMock()
        manifest.json.return_value = {"layers": [
            {"mediaType": KubernetesInventorySync.CHART_LAYER_MEDIA_TYPE, "digest": digest, "size": len(blob)}
        ]}
        self.get.side_effect = [manifest, MagicMock(content=blob)]
        return digest

    def test_create_imports_only_dashboard_json_from_the_verified_chart(self):
        dashboard = b'{"title":"Cluster"}'
        digest = self._serve_chart({
            "chart/grafana-ui/cluster.json": dashboard,
            "chart/grafana-ui/.hidden.json": b"{}",
            "chart/grafana-ui/nested/extra.json": b"{}",
            "chart/grafana-ui/notes.txt": b"notes",
            "chart/templates/config.json": b"{}",
        })

        def import_dashboard(command, **_):
            path = Path(command[command.index("--definition") + 1])
            self.assertEqual(path.name, "cluster.json")
            self.assertEqual(path.read_bytes(), dashboard)
            self.assertEqual(command[:6], [sys.executable, "-m", "azure.cli", "grafana", "dashboard", "import"])
            for key, expected in (("--name", "grafana"), ("--resource-group", "rg"),
                                  ("--subscription", GRAFANA_ID.split("/")[2]), ("--overwrite", "true")):
                self.assertEqual(command[command.index(key) + 1], expected)
            self.submit.assert_not_called()
            return SimpleNamespace(returncode=0)

        self.run.side_effect = import_dashboard
        self._create(version="0.0.7", auto_upgrade_minor_version=False)
        self.assertTrue(self.get.call_args_list[0].args[0].endswith("/manifests/0.0.7"))
        self.assertTrue(self.get.call_args_list[1].args[0].endswith("/blobs/" + digest))
        self.run.assert_called_once()
        self.submit.assert_called_once()

    def test_bad_digest_stops_before_import_or_extension_create(self):
        self._serve_chart({"chart/grafana-ui/cluster.json": b"{}"}, digest="sha256:" + "0" * 64)
        with self.assertRaisesRegex(CLIInternalError, "digest verification"):
            self._create(version="0.0.7", auto_upgrade_minor_version=False)
        self.run.assert_not_called()
        self.submit.assert_not_called()

    def test_missing_dashboards_stop_before_import_or_extension_update(self):
        self._serve_chart({"chart/templates/config.json": b"{}"})
        with self.assertRaisesRegex(InvalidArgumentValueError, "doesn't contain Grafana dashboards"):
            self._update()
        self.run.assert_not_called()
        self.submit.assert_not_called()

    def test_failed_dashboard_command_stops_extension_update(self):
        self._serve_chart({"chart/grafana-ui/cluster.json": b"{}"})
        self.run.return_value = SimpleNamespace(returncode=1, stderr="import denied")
        with self.assertRaisesRegex(AzureResponseError, "import denied"):
            self._update(current_version="0.0.6")
        self.assertTrue(self.get.call_args_list[0].args[0].endswith("/manifests/0.0.6"))
        self.run.assert_called_once()
        self.submit.assert_not_called()


class TestGrafanaSettings(unittest.TestCase):
    def test_rejects_multiple_case_variants_of_cli_only_settings(self):
        for key, value in (("importGrafana", "false"), ("grafanaResourceId", GRAFANA_ID)):
            with self.subTest(key=key):
                settings = dict(GRAFANA_SETTINGS[0], **{key.upper(): value})
                with self.assertRaisesRegex(InvalidArgumentValueError, f"Specify '{key}' only once"):
                    KubernetesInventorySync.take_grafana_import_settings(settings)


if __name__ == "__main__":
    unittest.main()
