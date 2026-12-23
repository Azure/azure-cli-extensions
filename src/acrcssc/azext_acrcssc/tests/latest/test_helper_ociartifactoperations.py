# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import tempfile
import unittest
from unittest import mock
from unittest.mock import MagicMock, patch
from azext_acrcssc.helper._ociartifactoperations import _get_acr_credentials, create_oci_artifact_continuous_patch, delete_oci_artifact_continuous_patch
from azure.cli.core.azclierror import AzCLIError
from azure.cli.core.mock import DummyCli

REGISTRY_ID = "/subscriptions/test_subscription/resourceGroups/test_rg/providers/Microsoft.ContainerRegistry/registries/testregistry"
NULL_GUID = "00000000-0000-0000-0000-000000000000"


class TestCreateOciArtifactContinuousPatch(unittest.TestCase):
    @patch('azext_acrcssc.helper._ociartifactoperations._oras_client')
    @patch('azext_acrcssc.helper._ociartifactoperations.NamedTemporaryFile')
    @patch('shutil.copyfileobj')
    @patch('builtins.open')
    def test_create_oci_artifact_continuous_patch(self, mock_open, mock_copyfileobj, mock_NamedTemporaryFile, mock_oras_client):
        # Mock the necessary dependencies
        temp_artifact = MagicMock()
        temp_artifact.name = "mock_temp_file_path"
        mock_NamedTemporaryFile.return_value.__enter__.return_value = temp_artifact
        
        # Configure the open() mock to return a mock file object
        mock_file = MagicMock()
        mock_open.return_value = mock_file
        mock_copyfileobj.return_value = None

        registry = MagicMock()
        registry.login_server = "test@azurecr.io"
        cmd = MagicMock()
        cssc_config_file = temp_artifact.name  # Use the mocked file path
        dryrun = False
        oras_client = MagicMock()
        oras_client.push = MagicMock()
        mock_oras_client.return_value = oras_client

        # Call the function
        with patch('os.path.exists', return_value=True), patch('os.remove', return_value=True):
            create_oci_artifact_continuous_patch(cmd, registry, cssc_config_file, dryrun)

        # Assert that the necessary functions were called with the correct arguments
        mock_oras_client.assert_called_once_with(cmd, registry)
        oras_client.push.assert_called_once_with(target='csscpolicies/patchpolicy:v1', files=[temp_artifact.name])

    @mock.patch('azext_acrcssc.helper._ociartifactoperations._get_acr_credentials')
    @mock.patch('azext_acrcssc.helper._ociartifactoperations.logger')
    @mock.patch('azext_acrcssc.helper._ociartifactoperations.acr_repository_delete')
    def test_delete_oci_artifact_continuous_patch(self, mock_acr_repository_delete, mock_logger, mock_get_acr_credentials):
        # Mock the necessary dependencies
        cmd = self._setup_cmd()
        registry = MagicMock()
        mock_get_acr_credentials.return_value = (NULL_GUID, "test_token")

        # Call the function
        delete_oci_artifact_continuous_patch(cmd, registry)

        # Assert the function calls
        mock_get_acr_credentials.assert_called_once_with(cmd, registry)
        mock_acr_repository_delete.assert_called_once_with(
            cmd=cmd,
            registry_name=registry.name,
            repository="csscpolicies/patchpolicy",
            username=NULL_GUID,
            password="test_token",
            yes=True
        )
        mock_logger.warning.assert_not_called()
        mock_acr_repository_delete.assert_called_once()

    
    @mock.patch('azext_acrcssc.helper._ociartifactoperations._get_acr_credentials')
    @mock.patch('azext_acrcssc.helper._ociartifactoperations.logger')
    @mock.patch('azext_acrcssc.helper._ociartifactoperations.acr_repository_delete')
    def test_delete_oci_artifact_continuous_patch_exception(self, mock_acr_repository_delete, mock_logger, mock_get_acr_credentials):
        # Mock the necessary dependencies
        cmd = self._setup_cmd()
        registry = MagicMock()

        mock_get_acr_credentials.return_value = (NULL_GUID, "test_token")
        mock_acr_repository_delete.side_effect = Exception("Test exception")

        # Run the function and assert the exception
        with (self.assertRaises(Exception)):
            delete_oci_artifact_continuous_patch(cmd, registry)

        # Assert the function calls
        mock_get_acr_credentials.assert_called_once_with(cmd, registry)
        mock_logger.warning.assert_not_called()

    def _setup_cmd(self):
        cmd = mock.MagicMock()
        cmd.cli_ctx = DummyCli()
        return cmd


class TestGetAcrCredentials(unittest.TestCase):
    @patch('subprocess.Popen')
    @patch('azext_acrcssc.helper._ociartifactoperations.get_login_credentials')
    def test_get_acr_credentials_in_process(self, mock_get_login_credentials, mock_popen):
        cmd = MagicMock()
        registry = MagicMock()
        registry.name = "testregistry"
        registry.id = REGISTRY_ID
        mock_get_login_credentials.return_value = ("testregistry.azurecr.io", NULL_GUID, "test_token")

        self.assertEqual((NULL_GUID, "test_token"), _get_acr_credentials(cmd, registry))

        mock_get_login_credentials.assert_called_once_with(cmd=cmd, registry_name="testregistry", resource_group_name="test_rg")
        mock_popen.assert_not_called()

    @patch('azext_acrcssc.helper._ociartifactoperations.get_login_credentials')
    def test_get_acr_credentials_errors(self, mock_get_login_credentials):
        registry = MagicMock()
        registry.id = REGISTRY_ID
        cases = [
            (Exception("Operation returned an invalid status 'Unauthorized'"), None, "AcrPush role"),
            (Exception("Could not connect to the registry login server"), None, "Failed to retrieve ACR token: Could not connect"),
            (None, ("testregistry.azurecr.io", NULL_GUID, ""), "The token is empty"),
        ]
        for side_effect, return_value, expected_message in cases:
            with self.subTest(expected_message=expected_message):
                mock_get_login_credentials.side_effect = side_effect
                mock_get_login_credentials.return_value = return_value
                with self.assertRaises(AzCLIError) as context:
                    _get_acr_credentials(MagicMock(), registry)
                self.assertIn(expected_message, str(context.exception))

    def test_commands_resolve_acr_models(self):
        # get_login_credentials resolves ACR SDK models through the command's resource type
        from azext_acrcssc import AcrcsscCommandsLoader
        from azure.cli.command_modules.acr._constants import get_managed_sku

        loader = AcrcsscCommandsLoader(cli_ctx=DummyCli())
        loader.load_command_table(None)
        cmd = loader.command_table['acr supply-chain workflow create']

        self.assertIn('Premium', get_managed_sku(cmd))
