# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import MagicMock, patch

from azext_aosm.common.artifact import LocalFileACRArtifact


class TestLocalFileACRArtifact(TestCase):
    def test_oci_upload_reuses_resolved_helm_path(self):
        with tempfile.TemporaryDirectory() as chart_directory:
            artifact = LocalFileACRArtifact(
                artifact_name="chart",
                artifact_type="OCIArtifact",
                artifact_version="1.0.0",
                file_path=Path(chart_directory),
            )
            config = MagicMock(
                publisherResourceGroupName="resource-group",
                publisherName="publisher",
                acrArtifactStoreName="store",
                acrManifestName="manifest",
                disablePublicNetworkAccess=False,
            )
            command_context = MagicMock()
            helm_path = str(Path(chart_directory, "trusted", "helm.exe").resolve())
            credentials = {
                "username": "username",
                "acr_token": "password",
                "acr_server_url": "registry.azurecr.io",
            }

            with patch.object(
                LocalFileACRArtifact,
                "_manifest_credentials",
                return_value=credentials,
            ), patch.object(
                LocalFileACRArtifact, "_get_oras_client", return_value=MagicMock()
            ), patch.object(
                LocalFileACRArtifact,
                "_get_acr",
                return_value="registry.azurecr.io",
            ), patch(
                "azext_aosm.common.artifact.resolve_executable",
                side_effect=lambda tool: {
                    "az": "/usr/bin/az",
                    "docker": "/usr/bin/docker",
                    "helm": helm_path,
                }[tool],
            ) as mock_resolve, patch(
                "azext_aosm.common.artifact.call_subprocess_raise_output"
            ) as mock_subprocess:
                artifact.upload(config, command_context)

        self.assertEqual(
            [call.args[0] for call in mock_resolve.call_args_list],
            ["docker", "helm", "az"],
        )
        helm_commands = [
            call.args[0]
            for call in mock_subprocess.call_args_list
            if call.args[0][0] == helm_path
        ]
        self.assertEqual(len(helm_commands), 4)
        self.assertTrue(all(command[0] == helm_path for command in helm_commands))
