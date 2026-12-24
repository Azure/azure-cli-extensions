# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from azext_aks_preview.__init__ import register_aks_preview_resource_type
from azext_aks_preview import ContainerServiceCommandsLoader
from azext_aks_preview._client_factory import CUSTOM_MGMT_AKS_PREVIEW
from azext_aks_preview._consts import CONST_FLEX_NODES
from azext_aks_preview._consts import (
    CONST_CONTAINER_INSIGHTS_DEFAULT_SYSLOG_PORT,
    CONST_CONTAINER_NETWORK_LOGS_DISABLED,
)
from azext_aks_preview.agentpool_decorator import AKSPreviewAgentPoolModels
from azext_aks_preview.aks_draft import commands as draft
from azext_aks_preview.managed_cluster_decorator import (
    AKSPreviewManagedClusterContext,
    AKSPreviewManagedClusterModels,
    AKSPreviewManagedClusterUpdateDecorator,
)
from azext_aks_preview.custom import (
    aks_agentpool_get_bootstrap_data,
    aks_agentpool_upgrade,
    aks_create,
    aks_draft_create,
    aks_draft_up,
    aks_get_credentials,
    aks_machine_add,
    aks_machine_update,
    aks_stop,
    aks_scale,
    aks_operation_show,
    aks_operation_show_latest,
    aks_operation_list,
    aks_update,
    aks_upgrade,
    aks_enable_addons,
    aks_list_vm_skus,
    _validate_addons_for_disable,
    _resolve_dcr_settings_from_existing,
    create_data_collection_endpoint,
)
from azext_aks_preview.tests.latest.mocks import MockCLI, MockClient, MockCmd
from azext_aks_preview.tests.latest.utils import get_test_data_file_path, symlink_or_skip
from azure.cli.command_modules.acs._consts import AgentPoolDecoratorMode
from azure.cli.core.azclierror import (
    ClientRequestError,
    InvalidArgumentValueError,
    RequiredArgumentMissingError,
    ValidationError,
)
from azure.core.exceptions import ResourceNotFoundError
from azext_aks_preview.tests.latest.test_vm_skus import _make_sku, _make_restriction
from knack.util import CLIError


class TestDraftBinary(unittest.TestCase):
    def test_linux_aarch64_selects_arm64_download(self):
        with patch.object(draft.platform, "system", return_value="Linux"), \
                patch.object(draft.platform, "machine", return_value="aarch64"):
            self.assertEqual(draft._get_filename(), "draft-linux-arm64")

    def test_unsupported_architecture_reports_platform(self):
        with patch.object(draft.platform, "system", return_value="Linux"), \
                patch.object(draft.platform, "machine", return_value="riscv64"):
            with self.assertRaisesRegex(ValidationError, r"^Draft is not available for linux on riscv64\.$"):
                draft._get_filename()

    def test_declining_download_never_starts_a_process(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(Path, "home", return_value=Path(directory)), \
                patch.dict(os.environ, {"PATH": directory}), patch.object(draft, "prompt_y_n", return_value=False), \
                patch.object(draft.subprocess, "Popen") as spawn, patch.object(draft.requests, "get") as download:
            for filename in ("draft-linux-amd64", "draft-windows-amd64.exe"):
                with self.subTest(filename=filename), patch.object(draft, "_get_filename", return_value=filename):
                    (Path(directory) / filename).touch()
                    with self.assertRaises(ValidationError):
                        draft._binary_pre_check(None)
            spawn.assert_not_called()
            download.assert_not_called()

    def test_verified_download_is_reused_without_a_version_probe(self):
        filename = "draft-linux-amd64"
        data = b"test artifact"
        with tempfile.TemporaryDirectory() as directory, patch.object(Path, "home", return_value=Path(directory)), \
                patch.object(draft, "_get_filename", return_value=filename), \
                patch.dict(draft.CONST_DRAFT_CLI_SHA256, {filename: hashlib.sha256(data).hexdigest()}), \
                patch.object(draft, "prompt_y_n", return_value=True) as consent, \
                patch.object(draft.subprocess, "Popen") as spawn, patch.object(draft.requests, "get") as download:
            download.return_value.content = data
            expected = Path(directory) / ".aksdraft" / filename
            self.assertEqual(draft._binary_pre_check(None), str(expected))
            self.assertEqual(expected.read_bytes(), data)
            self.assertEqual(draft._binary_pre_check(None), str(expected))
            consent.assert_called_once()
            download.assert_called_once()
            spawn.assert_not_called()

    def test_unverified_download_keeps_existing_installation(self):
        filename = "draft-windows-amd64.exe"
        with tempfile.TemporaryDirectory() as directory, patch.object(draft, "_get_filename", return_value=filename), \
                patch.object(draft.requests, "get") as download:
            target = Path(directory) / filename
            target.write_bytes(b"existing")
            download.return_value.content = b"unexpected response"
            with self.assertRaises(ValidationError):
                draft._binary_pre_check(directory)
            self.assertEqual(target.read_bytes(), b"existing")

    def test_yes_downloads_verified_draft_without_prompting_or_forwarding_yes(self):
        filename = "draft-linux-amd64"
        data = b"test artifact"

        def check_at_launch(path, *_):
            self.assertEqual(Path(path).read_bytes(), data)
            return True

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(Path, "home", return_value=Path(directory)),
            patch.dict(os.environ, {"PATH": directory}),
            patch.object(draft, "_get_filename", return_value=filename),
            patch.dict(draft.CONST_DRAFT_CLI_SHA256, {filename: hashlib.sha256(data).hexdigest()}),
            patch.object(draft, "prompt_y_n") as consent,
            patch.object(draft.requests, "get") as download,
            patch.object(draft, "_run", side_effect=check_at_launch) as run,
        ):
            (Path(directory) / filename).write_bytes(data)
            target = Path(directory) / ".aksdraft" / filename
            target.parent.mkdir()
            target.write_bytes(b"stale artifact")
            target.chmod(0o755)
            download.return_value.content = data
            aks_draft_create(yes=True)
            consent.assert_not_called()
            download.assert_called_once()
            run.assert_called_once_with(str(target), "create", ["--destination=."])

    def test_up_yes_still_rejects_unverified_download(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(Path, "home", return_value=Path(directory)),
            patch.object(draft, "_get_filename", return_value="draft-linux-amd64"),
            patch.object(draft, "prompt_y_n") as consent,
            patch.object(draft.requests, "get") as download,
            patch.object(draft, "_run") as run,
        ):
            download.return_value.content = b"unexpected response"
            with self.assertRaisesRegex(ValidationError, "SHA-256"):
                aks_draft_up(yes=True)
            consent.assert_not_called()
            run.assert_not_called()

    def test_download_timeout_preserves_existing_installation(self):
        filename = "draft-windows-amd64.exe"
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(draft, "_get_filename", return_value=filename),
            patch.object(draft.requests, "get", side_effect=draft.requests.Timeout),
        ):
            target = Path(directory) / filename
            target.write_bytes(b"existing")
            with self.assertRaisesRegex(ClientRequestError, "Unable to download Draft. Please retry later."):
                draft._binary_pre_check(directory)
            self.assertEqual(target.read_bytes(), b"existing")


class TestGetCredentialsExecutablePath(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.gettempdir(), "test config", "config")
        self.client = Mock()
        self.client.list_cluster_user_credentials.return_value = SimpleNamespace(
            kubeconfigs=[SimpleNamespace(value=(
                b"users:\n- name: test-user\n  user:\n    exec:\n"
                b"      command: kubelogin\n      args: [get-token, --login, devicecode]\n"
            ))]
        )

    def test_executes_resolved_kubelogin_and_preserves_arguments(self):
        executable = os.path.join(tempfile.gettempdir(), "installed tools", "kubelogin")
        default_path = os.path.join(os.path.expanduser("~"), ".kube", "config")
        for path, environment, selected_path in (
            ("config", "inherited-config", "config"),
            (os.path.join("config dir", "config"), "inherited-config", os.path.join("config dir", "config")),
            (self.path, "inherited-config", self.path),
            (default_path, os.pathsep.join(("env-config", "unused-config")), "env-config"),
        ):
            with (
                self.subTest(path=path),
                patch.dict(os.environ, {"KUBECONFIG": environment}),
                patch("azext_aks_preview.custom.print_or_merge_credentials") as merge,
                patch("azext_aks_preview.custom.which", return_value=executable) as resolve,
                patch("azext_aks_preview.custom.subprocess.run") as run,
            ):
                aks_get_credentials(None, self.client, "rg", "cluster", path=path)
                merge.assert_called_once_with(
                    selected_path, self.client.list_cluster_user_credentials.return_value.kubeconfigs[0].value.decode(),
                    False, None,
                )
                resolve.assert_called_once_with("kubelogin")
                run.assert_called_once_with(
                    [executable, "convert-kubeconfig", "-l", "azurecli",
                     "--kubeconfig", os.path.realpath(selected_path)],
                    check=True,
                )

    def test_stdout_export_does_not_convert_another_kubeconfig(self):
        with (
            patch("sys.stdout", new_callable=io.StringIO) as stdout,
            patch("azext_aks_preview.custom.which") as resolve,
            patch("azext_aks_preview.custom.subprocess.run") as run,
        ):
            aks_get_credentials(None, self.client, "rg", "cluster", path="-")
        expected = self.client.list_cluster_user_credentials.return_value.kubeconfigs[0].value.decode()
        self.assertEqual(stdout.getvalue(), expected + "\n")
        resolve.assert_not_called()
        run.assert_not_called()

    @unittest.skipIf(os.name == "nt", "Requires a POSIX executable script and directory symlinks")
    def test_converts_selected_files_without_changing_inherited_config(self):
        kubeconfig = self.client.list_cluster_user_credentials.return_value.kubeconfigs[0].value.decode()
        with tempfile.TemporaryDirectory() as directory:
            tools = os.path.join(directory, "tools")
            os.mkdir(tools)
            executable = os.path.join(tools, "kubelogin")
            with open(executable, "w", encoding="utf-8") as stream:
                stream.write(
                    "#!{}\n"
                    "import os, sys\n"
                    "from pathlib import Path\n"
                    "path = (sys.argv[sys.argv.index('--kubeconfig') + 1] if '--kubeconfig' in sys.argv\n"
                    "        else os.environ['KUBECONFIG'])\n"
                    "config = Path(path)\n"
                    "config.write_text(config.read_text().replace('devicecode', 'azurecli'))\n".format(sys.executable)
                )
            os.chmod(executable, 0o700)
            os.makedirs(os.path.join(directory, "actual", "nested"))
            os.symlink(os.path.join(directory, "actual", "nested"), os.path.join(directory, "linked"),
                       target_is_directory=True)
            inherited = os.path.join(directory, "inherited-config")
            old_cwd = os.getcwd()
            try:
                os.chdir(directory)
                for selected in ("config", os.path.join("config dir", "config"),
                                 os.path.join("linked", "..", "symlink-config")):
                    with self.subTest(selected=selected):
                        with open(inherited, "w", encoding="utf-8") as stream:
                            stream.write(kubeconfig)
                        with patch.dict(os.environ, {"PATH": tools, "KUBECONFIG": inherited}):
                            aks_get_credentials(None, self.client, "rg", "cluster", path=selected)
                        with open(selected, encoding="utf-8") as stream:
                            self.assertIn("azurecli", stream.read())
                        with open(inherited, encoding="utf-8") as stream:
                            self.assertEqual(stream.read(), kubeconfig)
            finally:
                os.chdir(old_cwd)

    def test_launch_failure_keeps_existing_warning_behavior(self):
        with patch("azext_aks_preview.custom.print_or_merge_credentials"), patch(
            "azext_aks_preview.custom.which", return_value="/installed/kubelogin"
        ), patch("azext_aks_preview.custom.subprocess.run", side_effect=OSError("Cannot execute kubelogin")), patch(
            "azext_aks_preview.custom.logger.warning"
        ) as warning:
            aks_get_credentials(None, self.client, "rg", "cluster", path=self.path)
        self.assertIn("Error running kubelogin", warning.call_args.args[0])

    def test_missing_kubelogin_warns_without_execution(self):
        with patch("azext_aks_preview.custom.print_or_merge_credentials"), patch(
            "azext_aks_preview.custom.which", return_value=None
        ), patch("azext_aks_preview.custom.subprocess.run") as run, patch(
            "azext_aks_preview.custom.logger.warning"
        ) as warning:
            aks_get_credentials(None, self.client, "rg", "cluster", path=self.path)
        run.assert_not_called()
        self.assertIn("Please install kubelogin", warning.call_args.args[0])

    def test_conversion_failure_keeps_existing_warning_behavior(self):
        with patch("azext_aks_preview.custom.print_or_merge_credentials"), patch(
            "azext_aks_preview.custom.which", return_value="/installed/kubelogin"
        ), patch(
            "azext_aks_preview.custom.subprocess.run",
            side_effect=subprocess.CalledProcessError(1, "kubelogin"),
        ), patch("azext_aks_preview.custom.logger.warning") as warning:
            aks_get_credentials(None, self.client, "rg", "cluster", path=self.path)
        self.assertIn("Failed to convert kubeconfig", warning.call_args.args[0])

    def test_other_authentication_does_not_resolve_or_execute_kubelogin(self):
        self.client.list_cluster_user_credentials.return_value.kubeconfigs[0].value = b"users: []"
        with patch("azext_aks_preview.custom.print_or_merge_credentials"), patch(
            "azext_aks_preview.custom.which"
        ) as resolve, patch("azext_aks_preview.custom.subprocess.run") as run:
            aks_get_credentials(None, self.client, "rg", "cluster", path=self.path)
        resolve.assert_not_called()
        run.assert_not_called()


class TestCustomCommand(unittest.TestCase):
    def setUp(self):
        # manually register CUSTOM_MGMT_AKS_PREVIEW
        register_aks_preview_resource_type()
        self.cli_ctx = MockCLI()
        self.cmd = MockCmd(self.cli_ctx)
        self.models = AKSPreviewManagedClusterModels(self.cmd, CUSTOM_MGMT_AKS_PREVIEW)
        self.client = MockClient()

    def test_create_rejects_child_acr_before_subnet_role_assignment(self):
        providers = "/subscriptions/sub/resourceGroups/rg/providers/"
        self.cli_ctx.data["subscription_id"] = "sub"
        client = Mock()
        client.get.return_value = None
        with (
            patch("azure.cli.command_modules.acs.managed_cluster_decorator.subnet_role_assignment_exists",
                  return_value=False),
            patch.object(AKSPreviewManagedClusterContext, "get_user_assigned_identity_object_id", return_value="id"),
            patch("azext_aks_preview.managed_cluster_decorator.add_role_assignment") as grant_subnet,
            patch("azure.cli.command_modules.acs.managed_cluster_decorator.ensure_aks_acr") as grant_acr,
            self.assertRaises(InvalidArgumentValueError),
        ):
            aks_create(
                self.cmd, client, "rg", "cluster", ssh_key_value=None, no_ssh_key=True, location="westus",
                assign_identity=providers + "Microsoft.ManagedIdentity/userAssignedIdentities/identity",
                vnet_subnet_id=providers + "Microsoft.Network/virtualNetworks/vnet/subnets/net",
                attach_acr=providers + "Microsoft.ContainerRegistry/registries/myacr/replications/west",
            )
        grant_subnet.assert_not_called()
        grant_acr.assert_not_called()
        client.begin_create_or_update.assert_not_called()

    def _acr_update_client(self):
        self.cli_ctx.data["subscription_id"] = "sub"
        client = Mock()
        client.get.return_value = self.models.ManagedCluster(
            location="westus",
            agent_pool_profiles=[self.models.ManagedClusterAgentPoolProfile(name="nodepool1")],
            network_profile=self.models.ContainerServiceNetworkProfile(load_balancer_sku="standard"),
            service_principal_profile=self.models.ManagedClusterServicePrincipalProfile(client_id="principal"),
        )
        return client

    def test_update_rejects_linked_ca_before_acr_role_assignment(self):
        client = self._acr_update_client()
        with tempfile.TemporaryDirectory() as directory:
            link = os.path.join(directory, "certs.txt")
            symlink_or_skip(get_test_data_file_path("certs.txt"), link)
            with (
                patch("azure.cli.command_modules.acs.managed_cluster_decorator.ensure_aks_acr") as grant_acr,
                self.assertRaises(InvalidArgumentValueError),
            ):
                aks_update(self.cmd, client, "rg", "cluster", attach_acr="myacr", custom_ca_trust_certificates=link)
        grant_acr.assert_not_called()
        client.begin_create_or_update.assert_not_called()

    def test_update_reuses_checked_ca_after_acr_role_assignment(self):
        client = self._acr_update_client()
        with (
            patch("azext_aks_preview.managed_cluster_decorator.read_aks_file", return_value="first\n\nsecond") as read,
            patch("azure.cli.command_modules.acs.managed_cluster_decorator.ensure_aks_acr") as grant_acr,
            patch.object(AKSPreviewManagedClusterUpdateDecorator, "update_mc") as update,
        ):
            aks_update(self.cmd, client, "rg", "cluster", attach_acr="myacr", custom_ca_trust_certificates="certs.txt")
        read.assert_called_once_with("certs.txt")
        grant_acr.assert_called_once()
        self.assertEqual(update.call_args.args[0].security_profile.custom_ca_trust_certificates, [b"first", b"second"])

    def test_aks_stop(self):
        # public cluster: call begin_stop
        mc_1 = self.models.ManagedCluster(location="test_location")
        self.client.get = Mock(
            return_value=mc_1
        )
        self.client.begin_stop = Mock(
            return_value=None
        )
        self.assertEqual(aks_stop(self.cmd, self.client, "rg", "name"), None)

        # private cluster: call begin_stop
        mc_3 = self.models.ManagedCluster(location="test_location")
        api_server_access_profile = self.models.ManagedClusterAPIServerAccessProfile()
        api_server_access_profile.enable_private_cluster = True
        mc_3.api_server_access_profile = api_server_access_profile
        self.client.get = Mock(
            return_value=mc_3
        )
        self.client.begin_stop = Mock(
            return_value=None
        )
        self.assertEqual(aks_stop(self.cmd, self.client, "rg", "name", False), None)

    def test_aks_scale_with_none_agent_pool_profiles(self):
        """Managed System Pool clusters return a useful error instead of len(None)."""
        mc = self.models.ManagedCluster(location="test_location")
        mc.agent_pool_profiles = None
        mc.pod_identity_profile = None
        self.client.get = Mock(return_value=mc)

        with self.assertRaisesRegex(CLIError, "no scalable node pools"):
            aks_scale(self.cmd, self.client, "rg", "name", 3, "nodepool1")

    def test_aks_operation_list_cluster_scope(self):
        client = Mock()
        client.list = Mock(return_value=["op1"])
        result = aks_operation_list(self.cmd, client, "rg", "name")
        self.assertEqual(result, ["op1"])
        client.list.assert_called_once_with("rg", "name")

    def test_aks_operation_list_agent_pool_scope(self):
        client = Mock()
        client.list_by_agent_pool = Mock(return_value=["op1"])
        result = aks_operation_list(self.cmd, client, "rg", "name", nodepool_name="np1")
        self.assertEqual(result, ["op1"])
        client.list_by_agent_pool.assert_called_once_with(
            "rg", "name", "np1", active_only=False
        )

    def test_aks_operation_list_agent_pool_active(self):
        client = Mock()
        client.list_by_agent_pool = Mock(return_value=["active-op"])
        result = aks_operation_list(
            self.cmd, client, "rg", "name", nodepool_name="np1", active_only=True
        )
        self.assertEqual(result, ["active-op"])
        client.list_by_agent_pool.assert_called_once_with(
            "rg", "name", "np1", active_only=True
        )

    def test_aks_operation_list_cluster_active_filters_locally(self):
        op_running = Mock()
        op_running.status = "ScalingAgentPool: 0/3 nodes completed"
        op_succeeded = Mock()
        op_succeeded.status = "Succeeded"
        op_failed = Mock()
        op_failed.status = "Failed"
        client = Mock()
        client.list = Mock(return_value=[op_running, op_succeeded, op_failed])
        result = aks_operation_list(self.cmd, client, "rg", "name", active_only=True)
        self.assertEqual(result, [op_running])
        client.list.assert_called_once_with("rg", "name")

    def test_aks_operation_show_cluster_scope(self):
        client = Mock()
        client.get = Mock(return_value="op")
        result = aks_operation_show(self.cmd, client, "rg", "name", "", "op-id")
        self.assertEqual(result, "op")
        client.get.assert_called_once_with("rg", "name", "op-id")

    def test_aks_operation_show_agent_pool_scope(self):
        client = Mock()
        client.get_by_agent_pool = Mock(return_value="op")
        result = aks_operation_show(self.cmd, client, "rg", "name", "np1", "op-id")
        self.assertEqual(result, "op")
        client.get_by_agent_pool.assert_called_once_with("rg", "name", "np1", "op-id")

    def test_aks_operation_show_latest_cluster_scope(self):
        client = Mock()
        client.get = Mock(return_value="latest-op")
        result = aks_operation_show_latest(self.cmd, client, "rg", "name", "")
        self.assertEqual(result, "latest-op")
        client.get.assert_called_once_with("rg", "name", "latest")

    def test_aks_operation_show_latest_agent_pool_scope(self):
        client = Mock()
        client.get_by_agent_pool = Mock(return_value="latest-op")
        result = aks_operation_show_latest(self.cmd, client, "rg", "name", "np1")
        self.assertEqual(result, "latest-op")
        client.get_by_agent_pool.assert_called_once_with("rg", "name", "np1", "latest")

    def test_aks_upgrade_node_image_only_skips_machines_mode_pool(self):
        """Machines mode pools must be skipped during --node-image-only to avoid a known client-side error."""
        machines_pool = self.models.ManagedClusterAgentPoolProfile(name="machinespool", mode="Machines", type="VirtualMachines")
        vmss_pool = self.models.ManagedClusterAgentPoolProfile(name="nodepool1", mode="User", type="VirtualMachineScaleSets")
        mc = self.models.ManagedCluster(location="test_location")
        mc.agent_pool_profiles = [machines_pool, vmss_pool]
        mc.pod_identity_profile = None
        mc.kubernetes_version = "1.24.0"
        mc.provisioning_state = "Succeeded"
        mc.max_agent_pools = 10

        self.client.get = Mock(return_value=mc)

        with patch("azext_aks_preview.custom.cf_agent_pools") as mock_cf, \
             patch("azext_aks_preview.custom._upgrade_single_nodepool_image_version") as mock_upgrade:
            mock_agent_pool_client = Mock()
            mock_cf.return_value = mock_agent_pool_client

            aks_upgrade(self.cmd, self.client, "rg", "name", node_image_only=True, yes=True)

            # Only the VMSS pool should be upgraded; the Machines mode pool must be skipped.
            upgraded_pools = [call.args[4] for call in mock_upgrade.call_args_list]
            self.assertNotIn("machinespool", upgraded_pools)
            self.assertIn("nodepool1", upgraded_pools)

    def test_aks_upgrade_node_image_only_skips_flexnodes_pool(self):
        """FlexNodes pools do not support node image-only upgrades."""
        flex_pool = self.models.ManagedClusterAgentPoolProfile(name="flexpool", mode="User", type="FlexNodes")
        vmss_pool = self.models.ManagedClusterAgentPoolProfile(name="nodepool1", mode="User", type="VirtualMachineScaleSets")
        mc = self.models.ManagedCluster(location="test_location")
        mc.agent_pool_profiles = [flex_pool, vmss_pool]
        mc.pod_identity_profile = None
        mc.kubernetes_version = "1.24.0"
        mc.provisioning_state = "Succeeded"
        mc.max_agent_pools = 10

        self.client.get = Mock(return_value=mc)

        with patch("azext_aks_preview.custom.cf_agent_pools") as mock_cf, \
             patch("azext_aks_preview.custom._upgrade_single_nodepool_image_version") as mock_upgrade:
            mock_cf.return_value = Mock()

            aks_upgrade(self.cmd, self.client, "rg", "name", node_image_only=True, yes=True)

            upgraded_pools = [call.args[4] for call in mock_upgrade.call_args_list]
            self.assertNotIn("flexpool", upgraded_pools)
            self.assertIn("nodepool1", upgraded_pools)

    def test_aks_upgrade_kubernetes_version_skips_machines_mode_pool(self):
        """Machines mode pools must be skipped during Kubernetes version upgrade to avoid a known client-side error."""
        machines_pool = self.models.ManagedClusterAgentPoolProfile(name="machinespool", mode="Machines", type="VirtualMachines")
        vmss_pool = self.models.ManagedClusterAgentPoolProfile(name="nodepool1", mode="User", type="VirtualMachineScaleSets")
        mc = self.models.ManagedCluster(location="test_location")
        mc.agent_pool_profiles = [machines_pool, vmss_pool]
        mc.pod_identity_profile = None
        mc.kubernetes_version = "1.24.0"
        mc.provisioning_state = "Succeeded"
        mc.max_agent_pools = 10
        mc.service_principal_profile = None

        self.client.get = Mock(return_value=mc)
        self.client.begin_create_or_update = Mock(return_value=None)

        aks_upgrade(self.cmd, self.client, "rg", "name", kubernetes_version="1.25.0", yes=True)

        # Machines mode pool must not have orchestrator_version set; VMSS pool must be upgraded.
        self.assertIsNone(machines_pool.orchestrator_version)
        self.assertEqual(vmss_pool.orchestrator_version, "1.25.0")

    def test_aks_upgrade_kubernetes_version_updates_flexnodes_pool(self):
        """FlexNodes pools support Kubernetes version upgrades."""
        flex_pool = self.models.ManagedClusterAgentPoolProfile(name="flexpool", mode="User", type="FlexNodes")
        mc = self.models.ManagedCluster(location="test_location")
        mc.agent_pool_profiles = [flex_pool]
        mc.pod_identity_profile = None
        mc.kubernetes_version = "1.24.0"
        mc.provisioning_state = "Succeeded"
        mc.max_agent_pools = 10
        mc.service_principal_profile = None

        self.client.get = Mock(return_value=mc)
        self.client.begin_create_or_update = Mock(return_value=None)

        aks_upgrade(self.cmd, self.client, "rg", "name", kubernetes_version="1.25.0", yes=True)

        self.assertEqual(flex_pool.orchestrator_version, "1.25.0")

    def test_aks_upgrade_with_none_agent_pool_profiles(self):
        """Test aks_upgrade handles None agent_pool_profiles gracefully"""
        mc = self.models.ManagedCluster(location="test_location")
        mc.agent_pool_profiles = None  # Key test scenario
        mc.pod_identity_profile = None
        mc.kubernetes_version = "1.24.0"
        mc.provisioning_state = "Succeeded"
        mc.max_agent_pools = 10

        self.client.get = Mock(return_value=mc)

        # Should not raise NoneType error
        try:
            result = aks_upgrade(
                self.cmd, self.client, "rg", "name",
                kubernetes_version="1.25.0", yes=True
            )
        except Exception as e:
            self.assertNotIn("NoneType", str(type(e)))

    def test_aks_enable_addons_with_none_agent_pool_profiles(self):
        """Test aks_enable_addons handles None agent_pool_profiles gracefully"""
        mc = self.models.ManagedCluster(location="test_location")
        mc.agent_pool_profiles = None  # Key test scenario
        mc.addon_profiles = {}
        mc.service_principal_profile = self.models.ManagedClusterServicePrincipalProfile(
            client_id="msi"
        )
        mc.api_server_access_profile = None

        self.client.get = Mock(return_value=mc)
        self.client.begin_create_or_update = Mock(return_value=mc)

        # Should not raise NoneType error
        try:
            result = aks_enable_addons(
                self.cmd, self.client, "rg", "name", "monitoring",
                workspace_resource_id="/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test"
            )
        except Exception as e:
            self.assertNotIn("NoneType", str(type(e)))

    def test_aks_enable_addons_virtual_node_with_none_agent_pool_profiles(self):
        """Test aks_enable_addons for virtual-node handles None agent_pool_profiles"""
        mc = self.models.ManagedCluster(location="test_location")
        mc.agent_pool_profiles = None  # Key test scenario for virtual node addon
        mc.addon_profiles = {}
        mc.service_principal_profile = self.models.ManagedClusterServicePrincipalProfile(
            client_id="msi"
        )
        mc.api_server_access_profile = None

        self.client.get = Mock(return_value=mc)
        self.client.begin_create_or_update = Mock(return_value=mc)

        # Virtual node addon should handle None agent_pool_profiles gracefully
        try:
            result = aks_enable_addons(
                self.cmd, self.client, "rg", "name", "virtual-node",
                subnet_name="test-subnet"
            )
        except Exception as e:
            self.assertNotIn("NoneType", str(type(e)))


class TestAksAgentPoolGetBootstrapData(unittest.TestCase):
    def setUp(self):
        register_aks_preview_resource_type()
        self.cmd = MockCmd(MockCLI())
        self.models = AKSPreviewAgentPoolModels(
            self.cmd,
            CUSTOM_MGMT_AKS_PREVIEW,
            AgentPoolDecoratorMode.STANDALONE,
        )
        self.client = Mock()

    def test_get_bootstrap_data(self):
        bootstrap_data = self.models.PoolBootstrapData(
            networking=self.models.BootstrapNetworkingConfig(
                dns_service_ip="10.0.0.10"
            ),
            node=self.models.BootstrapNodeConfig(
                kubelet=self.models.BootstrapKubeletConfig(
                    cluster_fqdn="cluster.example.com"
                )
            ),
        )
        self.client.list_bootstrap_data.return_value = bootstrap_data

        result = aks_agentpool_get_bootstrap_data(
            self.cmd,
            self.client,
            "rg",
            "cluster",
            "flexpool",
        )

        self.assertEqual(
            result,
            {
                "networking": {"dnsServiceIP": "10.0.0.10"},
                "node": {"kubelet": {"clusterFQDN": "cluster.example.com"}},
            },
        )
        self.client.get.assert_not_called()
        action_args = self.client.list_bootstrap_data.call_args.args
        self.assertEqual(action_args, ("rg", "cluster", "flexpool"))
        self.assertEqual(
            self.client.list_bootstrap_data.call_args.kwargs,
            {"logging_enable": False},
        )

    def test_get_bootstrap_data_command_is_sensitive(self):
        loader = ContainerServiceCommandsLoader(self.cmd.cli_ctx)
        loader.load_command_table(["aks", "nodepool", "get-bootstrap-data"])

        command = loader.command_table["aks nodepool get-bootstrap-data"]
        command.load_arguments()

        sensitive_info = command.sensitive_info
        self.assertEqual(
            sensitive_info.sensitive_keys,
            ["bootstrapToken", "caCertData"],
        )
        self.assertNotIn("aks_custom_headers", command.arguments)


class TestAksFlexNodePoolUpgrade(unittest.TestCase):
    def setUp(self):
        register_aks_preview_resource_type()
        self.cmd = MockCmd(MockCLI())
        self.models = AKSPreviewAgentPoolModels(
            self.cmd,
            CUSTOM_MGMT_AKS_PREVIEW,
            AgentPoolDecoratorMode.STANDALONE,
        )
        self.client = Mock()
        self.client.get.return_value = self.models.UnifiedAgentPoolModel(
            type_properties_type=CONST_FLEX_NODES,
            orchestrator_version="1.32",
            upgrade_settings=self.models.AgentPoolUpgradeSettings(
                max_unavailable="30%",
            ),
        )

    def test_upgrade_flexnodes_pool_uses_regular_path(self):
        with patch(
            "azext_aks_preview._helpers.get_user_supplied_argument_options",
            return_value={
                "kubernetes_version": "--kubernetes-version",
                "max_unavailable": "--max-unavailable",
                "yes": "--yes",
            },
        ):
            aks_agentpool_upgrade(
                self.cmd,
                self.client,
                "rg",
                "cluster",
                "flexpool",
                kubernetes_version="1.33",
                max_unavailable="50%",
                yes=True,
            )

        agentpool = self.client.begin_create_or_update.call_args.args[3]
        self.assertIs(agentpool, self.client.get.return_value)
        self.assertEqual(agentpool.orchestrator_version, "1.33")
        self.assertEqual(agentpool.upgrade_settings.max_unavailable, "50%")

    def test_node_image_only_rejects_flexnodes_pool(self):
        with self.assertRaisesRegex(
            ClientRequestError,
            "Node image-only upgrade is not supported for FlexNodes pools",
        ):
            aks_agentpool_upgrade(
                self.cmd,
                self.client,
                "rg",
                "cluster",
                "flexpool",
                node_image_only=True,
                yes=True,
            )

        self.client.get.assert_called_once_with("rg", "cluster", "flexpool")
        self.client.begin_upgrade_node_image_version.assert_not_called()
        self.client.begin_create_or_update.assert_not_called()

    def test_upgrade_rejects_unsupported_flexnodes_options(self):
        unsupported_options = {
            "max_surge": "50%",
            "drain_timeout": 30,
            "node_soak_duration": 0,
            "upgrade_strategy": "Rolling",
            "drain_batch_size": "10%",
            "drain_timeout_bg": 30,
            "batch_soak_duration": 15,
            "final_soak_duration": 60,
            "undrainable_node_behavior": "Cordon",
            "max_blocked_nodes": "1",
            "snapshot_id": "/subscriptions/000/resourceGroups/rg/providers/Microsoft.ContainerService/snapshots/test",
        }

        supplied_options = {
            name: "--" + name.replace("_", "-") for name in unsupported_options
        }
        with patch(
            "azext_aks_preview._helpers.get_user_supplied_argument_options",
            return_value=supplied_options,
        ), self.assertRaises(InvalidArgumentValueError) as err:
            aks_agentpool_upgrade(
                self.cmd,
                self.client,
                "rg",
                "cluster",
                "flexpool",
                kubernetes_version="1.33",
                yes=True,
                **unsupported_options,
            )

        for option in unsupported_options:
            self.assertIn("--" + option.replace("_", "-"), str(err.exception))
        self.client.begin_create_or_update.assert_not_called()


class TestAksFlexNodeMachine(unittest.TestCase):
    def setUp(self):
        register_aks_preview_resource_type()
        self.cmd = MockCmd(MockCLI())
        self.models = AKSPreviewAgentPoolModels(
            self.cmd,
            CUSTOM_MGMT_AKS_PREVIEW,
            AgentPoolDecoratorMode.STANDALONE,
        )
        self.client = Mock()
        self.client.get.side_effect = ResourceNotFoundError("not found")
        self.client.begin_create_or_update.return_value = None

    def test_add_flexnode_machine_uses_minimal_payload(self):
        flex_pool = self.models.UnifiedAgentPoolModel(type_properties_type=CONST_FLEX_NODES)
        with patch("azext_aks_preview.custom.cf_agent_pools") as mock_cf, patch(
            "azext_aks_preview._helpers.get_user_supplied_argument_options",
            return_value={
                "kubernetes_version": "--kubernetes-version",
                "labels": "--labels",
                "node_taints": "--node-taints",
                "max_pods": "--max-pods",
            },
        ):
            mock_cf.return_value.get.return_value = flex_pool
            aks_machine_add(
                self.cmd,
                self.client,
                "rg",
                "cluster",
                "flexpool",
                machine_name="flexnode01",
                kubernetes_version="1.35.5",
                labels={"role": "edge"},
                node_taints="dedicated=edge:NoSchedule",
                max_pods=75,
            )

        machine = self.client.begin_create_or_update.call_args.args[4]
        self.assertEqual(
            machine.as_dict(),
            {
                "properties": {
                    "kubernetes": {
                        "nodeLabels": {"role": "edge"},
                        "orchestratorVersion": "1.35.5",
                        "nodeTaints": ["dedicated=edge:NoSchedule"],
                        "maxPods": 75,
                    }
                }
            },
        )

    def test_add_flexnode_machine_requires_machine_name(self):
        flex_pool = self.models.UnifiedAgentPoolModel(type_properties_type=CONST_FLEX_NODES)
        with patch("azext_aks_preview.custom.cf_agent_pools") as mock_cf:
            mock_cf.return_value.get.return_value = flex_pool
            with self.assertRaisesRegex(
                RequiredArgumentMissingError,
                "Please specify --machine-name",
            ):
                aks_machine_add(
                    self.cmd,
                    self.client,
                    "rg",
                    "cluster",
                    "flexpool",
                    kubernetes_version="1.35.5",
                )

        self.client.begin_create_or_update.assert_not_called()

    def test_add_flexnode_machine_rejects_unsupported_options(self):
        flex_pool = self.models.UnifiedAgentPoolModel(type_properties_type=CONST_FLEX_NODES)
        with patch("azext_aks_preview.custom.cf_agent_pools") as mock_cf, patch(
            "azext_aks_preview._helpers.get_user_supplied_argument_options",
            return_value={"vm_size": "--vm-size", "zones": "--zones"},
        ):
            mock_cf.return_value.get.return_value = flex_pool
            with self.assertRaisesRegex(InvalidArgumentValueError, "--vm-size, --zones"):
                aks_machine_add(
                    self.cmd,
                    self.client,
                    "rg",
                    "cluster",
                    "flexpool",
                    machine_name="flexnode01",
                    kubernetes_version="1.35.5",
                    vm_size="Standard_D4s_v3",
                    zones=["1"],
                )

    def test_regular_machine_add_rejects_flexnode_only_options(self):
        regular_pool = self.models.UnifiedAgentPoolModel(type_properties_type="VirtualMachines")
        with patch("azext_aks_preview.custom.cf_agent_pools") as mock_cf, patch(
            "azext_aks_preview.custom.get_user_supplied_argument_options",
            return_value={
                "labels": "--labels",
                "node_taints": "--node-taints",
                "max_pods": "--max-pods",
            },
        ):
            mock_cf.return_value.get.return_value = regular_pool
            with self.assertRaisesRegex(
                InvalidArgumentValueError,
                "--labels, --max-pods, --node-taints",
            ):
                aks_machine_add(
                    self.cmd,
                    self.client,
                    "rg",
                    "cluster",
                    "machinepool",
                    machine_name="machine01",
                    vm_size="Standard_D4s_v3",
                    labels={"role": "edge"},
                    node_taints="dedicated=edge:NoSchedule",
                    max_pods=75,
                )

    def test_update_flexnode_machine_preserves_immutable_fields(self):
        existing = self.models.Machine(
            properties=self.models.MachineProperties(
                kubernetes=self.models.MachineKubernetesProfile(
                    orchestrator_version="1.35.5",
                    max_pods=75,
                    node_labels={"role": "edge"},
                    node_taints=["dedicated=edge:NoSchedule"],
                )
            )
        )
        self.client.get.side_effect = None
        self.client.get.return_value = existing
        with patch(
            "azext_aks_preview._helpers.get_user_supplied_argument_options",
            return_value={
                "labels": "--labels",
                "node_taints": "--node-taints",
                "kubernetes_version": "--kubernetes-version",
            },
        ):
            aks_machine_update(
                self.cmd,
                self.client,
                "rg",
                "cluster",
                "flexpool",
                machine_name="flexnode01",
                labels=["role=updated"],
                node_taints="dedicated=updated:NoSchedule",
                kubernetes_version="1.36.1",
            )

        machine = self.client.begin_create_or_update.call_args.args[4]
        self.assertEqual(machine.properties.kubernetes.orchestrator_version, "1.36.1")
        self.assertEqual(machine.properties.kubernetes.max_pods, 75)
        self.assertEqual(machine.properties.kubernetes.node_labels, {"role": "updated"})
        self.assertEqual(machine.properties.kubernetes.node_taints, ["dedicated=updated:NoSchedule"])

    def test_regular_machine_rejects_kubernetes_version_update(self):
        existing = self.models.Machine(
            properties=self.models.MachineProperties(
                hardware=self.models.MachineHardwareProfile(vm_size="Standard_D4s_v3"),
                kubernetes=self.models.MachineKubernetesProfile(orchestrator_version="1.35.5")
            )
        )
        self.client.get.side_effect = None
        self.client.get.return_value = existing
        with self.assertRaisesRegex(
            InvalidArgumentValueError,
            "only supported for FlexNode machines",
        ):
            aks_machine_update(
                self.cmd,
                self.client,
                "rg",
                "cluster",
                "machinepool",
                machine_name="machine01",
                kubernetes_version="1.36.1",
            )

    def test_machine_update_argument_surface(self):
        loader = ContainerServiceCommandsLoader(self.cmd.cli_ctx)
        loader.load_command_table(["aks", "machine", "update"])
        command = loader.command_table["aks machine update"]
        command.load_arguments()

        self.assertIn("kubernetes_version", command.arguments)
        self.assertIn("labels", command.arguments)
        self.assertIn("node_taints", command.arguments)
        self.assertNotIn("max_pods", command.arguments)

class TestAksListVmSkus(unittest.TestCase):
    """Unit tests for the aks_list_vm_skus command function."""

    def setUp(self):
        self.cmd = Mock()
        self.client = Mock()

    # ------------------------------------------------------------------
    # Basic list behaviour
    # ------------------------------------------------------------------

    def test_returns_all_available_skus_with_no_filters(self):
        skus = [
            _make_sku("Standard_D2s_v3"),
            _make_sku("Standard_D4s_v3"),
            _make_sku("Standard_D8s_v3"),
        ]
        self.client.list.return_value = iter(skus)

        result = aks_list_vm_skus(self.cmd, self.client, "eastus")

        self.client.list.assert_called_once_with("eastus")
        self.assertEqual(result, skus)

    def test_returns_empty_list_when_no_skus_exist(self):
        self.client.list.return_value = iter([])
        result = aks_list_vm_skus(self.cmd, self.client, "eastus")
        self.assertEqual(result, [])

    # ------------------------------------------------------------------
    # show_all / availability filtering
    # ------------------------------------------------------------------

    def test_unavailable_skus_excluded_by_default(self):
        available = _make_sku("Standard_D4s_v3")
        unavailable = _make_sku(
            "Standard_D2s_v3",
            restrictions=[_make_restriction("Location", locations=["eastus"])]
        )
        self.client.list.return_value = iter([available, unavailable])

        result = aks_list_vm_skus(self.cmd, self.client, "eastus")

        self.assertEqual(result, [available])

    def test_show_all_includes_unavailable_skus(self):
        available = _make_sku("Standard_D4s_v3")
        unavailable = _make_sku(
            "Standard_D2s_v3",
            restrictions=[_make_restriction("Location", locations=["eastus"])]
        )
        self.client.list.return_value = iter([available, unavailable])

        result = aks_list_vm_skus(self.cmd, self.client, "eastus", show_all=True)

        self.assertIn(available, result)
        self.assertIn(unavailable, result)
        self.assertEqual(len(result), 2)

    # ------------------------------------------------------------------
    # Size filtering
    # ------------------------------------------------------------------

    def test_size_filter_matches_partial_name(self):
        d4 = _make_sku("Standard_D4s_v3")
        d8 = _make_sku("Standard_D8s_v3")
        e4 = _make_sku("Standard_E4s_v3")
        self.client.list.return_value = iter([d4, d8, e4])

        result = aks_list_vm_skus(self.cmd, self.client, "eastus", size="D4")

        self.assertEqual(result, [d4])

    def test_size_filter_is_case_insensitive(self):
        sku = _make_sku("Standard_D4s_v3")
        self.client.list.return_value = iter([sku])

        result_lower = aks_list_vm_skus(self.cmd, self.client, "eastus", size="d4s")
        self.assertEqual(result_lower, [sku])

        self.client.list.return_value = iter([sku])
        result_upper = aks_list_vm_skus(self.cmd, self.client, "eastus", size="D4S")
        self.assertEqual(result_upper, [sku])

    def test_size_filter_returns_empty_when_no_match(self):
        self.client.list.return_value = iter([_make_sku("Standard_D4s_v3")])
        result = aks_list_vm_skus(self.cmd, self.client, "eastus", size="E96")
        self.assertEqual(result, [])

    def test_size_filter_skips_skus_with_none_name(self):
        sku_no_name = _make_sku(None)
        sku_with_name = _make_sku("Standard_D4s_v3")
        self.client.list.return_value = iter([sku_no_name, sku_with_name])

        result = aks_list_vm_skus(self.cmd, self.client, "eastus", size="D4")

        self.assertNotIn(sku_no_name, result)
        self.assertIn(sku_with_name, result)

    def test_size_filter_matches_multiple_skus(self):
        d4 = _make_sku("Standard_D4s_v3")
        d4_v4 = _make_sku("Standard_D4s_v4")
        e4 = _make_sku("Standard_E4s_v3")
        self.client.list.return_value = iter([d4, d4_v4, e4])

        result = aks_list_vm_skus(self.cmd, self.client, "eastus", size="D4s")

        self.assertIn(d4, result)
        self.assertIn(d4_v4, result)
        self.assertNotIn(e4, result)

    # ------------------------------------------------------------------
    # Zone filtering
    # ------------------------------------------------------------------

    def test_zone_filter_excludes_skus_without_zone_support(self):
        zonal = _make_sku("Standard_D4s_v3", zones=["1", "2", "3"])
        non_zonal = _make_sku("Standard_B2s", zones=None)
        self.client.list.return_value = iter([zonal, non_zonal])

        result = aks_list_vm_skus(self.cmd, self.client, "eastus", zone=True)

        self.assertIn(zonal, result)
        self.assertNotIn(non_zonal, result)

    def test_zone_filter_excludes_skus_with_empty_zones_list(self):
        empty_zones = _make_sku("Standard_B2s", zones=[])
        self.client.list.return_value = iter([empty_zones])

        result = aks_list_vm_skus(self.cmd, self.client, "eastus", zone=True)

        self.assertEqual(result, [])

    def test_zone_filter_excludes_skus_with_no_location_info(self):
        sku = _make_sku("Standard_D4s_v3")
        sku.location_info = None
        self.client.list.return_value = iter([sku])

        result = aks_list_vm_skus(self.cmd, self.client, "eastus", zone=True)

        self.assertEqual(result, [])

    def test_zone_filter_also_excludes_zone_restricted_skus(self):
        # A SKU that has zones but ALL are restricted should be excluded by
        # the availability filter (run before the zone presence filter).
        restriction = _make_restriction("Zone", zones=["1", "2", "3"])
        restricted_zonal = _make_sku("Standard_D4s_v3", zones=["1", "2", "3"],
                                     restrictions=[restriction])
        self.client.list.return_value = iter([restricted_zonal])

        result = aks_list_vm_skus(self.cmd, self.client, "eastus", zone=True)

        self.assertEqual(result, [])

    # ------------------------------------------------------------------
    # Combined filters
    # ------------------------------------------------------------------

    def test_size_and_zone_filters_combined(self):
        d4_zonal = _make_sku("Standard_D4s_v3", zones=["1", "2", "3"])
        d4_non_zonal = _make_sku("Standard_D4as_v4", zones=None)
        e4_zonal = _make_sku("Standard_E4s_v3", zones=["1", "2", "3"])
        self.client.list.return_value = iter([d4_zonal, d4_non_zonal, e4_zonal])

        result = aks_list_vm_skus(self.cmd, self.client, "eastus",
                                  size="D4", zone=True)

        self.assertEqual(result, [d4_zonal])

    def test_size_filter_with_show_all(self):
        available = _make_sku("Standard_D4s_v3")
        unavailable = _make_sku(
            "Standard_D4s_v4",
            restrictions=[_make_restriction("Location", locations=["eastus"])]
        )
        unrelated = _make_sku("Standard_E4s_v3")
        self.client.list.return_value = iter([available, unavailable, unrelated])

        result = aks_list_vm_skus(self.cmd, self.client, "eastus",
                                  size="D4", show_all=True)

        self.assertIn(available, result)
        self.assertIn(unavailable, result)
        self.assertNotIn(unrelated, result)

    def test_all_filters_combined(self):
        match = _make_sku("Standard_D4s_v3", zones=["1", "2", "3"])
        wrong_size = _make_sku("Standard_E4s_v3", zones=["1", "2", "3"])
        no_zone = _make_sku("Standard_D4s_v4", zones=None)
        unavailable = _make_sku(
            "Standard_D4ds_v5",
            zones=["1", "2", "3"],
            restrictions=[_make_restriction("Location", locations=["eastus"])]
        )
        self.client.list.return_value = iter([match, wrong_size, no_zone, unavailable])

        result = aks_list_vm_skus(self.cmd, self.client, "eastus",
                                  size="D4", zone=True, show_all=False)

        self.assertEqual(result, [match])


class TestDcrTableReadinessRetry(unittest.TestCase):
    """
    Unit tests for `_create_or_update_dcr_with_table_readiness_retry`, added to narrowly
    retry the monitoring-addon Data Collection Rule (DCR) PUT when the Log Analytics
    workspace's output table is not yet ready (`InvalidOutputTable`), while preserving the
    original 3-attempt immediate-retry/raise behavior for every other error.
    """

    def setUp(self):
        patcher = patch("azext_aks_preview.custom.time.sleep", return_value=None)
        self.addCleanup(patcher.stop)
        self.mock_sleep = patcher.start()

    def test_succeeds_immediately_with_no_retries(self):
        from azext_aks_preview.custom import (
            _create_or_update_dcr_with_table_readiness_retry,
        )

        resources = Mock()
        resources.begin_create_or_update_by_id.return_value = None

        _create_or_update_dcr_with_table_readiness_retry(
            resources, "dcr-id", "2022-06-01", {"foo": "bar"}
        )

        resources.begin_create_or_update_by_id.assert_called_once_with(
            "dcr-id", "2022-06-01", {"foo": "bar"}
        )
        self.mock_sleep.assert_not_called()

    def test_retries_on_invalid_output_table_then_succeeds(self):
        from azext_aks_preview.custom import (
            _create_or_update_dcr_with_table_readiness_retry,
        )

        resources = Mock()
        resources.begin_create_or_update_by_id.side_effect = [
            CLIError("(BadRequest) InvalidOutputTable: the output table is not ready"),
            CLIError("(BadRequest) InvalidOutputTable: the output table is not ready"),
            None,
        ]

        _create_or_update_dcr_with_table_readiness_retry(
            resources, "dcr-id", "2022-06-01", {"foo": "bar"}
        )

        self.assertEqual(resources.begin_create_or_update_by_id.call_count, 3)
        self.assertEqual(self.mock_sleep.call_count, 2)

    def test_raises_after_exhausting_table_readiness_retries(self):
        from azext_aks_preview.custom import (
            _create_or_update_dcr_with_table_readiness_retry,
            _DCR_TABLE_READINESS_MAX_RETRY_TIMES,
        )

        error = CLIError("(BadRequest) InvalidOutputTable: still not ready")
        resources = Mock()
        resources.begin_create_or_update_by_id.side_effect = error

        with self.assertRaises(CLIError):
            _create_or_update_dcr_with_table_readiness_retry(
                resources, "dcr-id", "2022-06-01", {"foo": "bar"}
            )

        # Once the readiness-specific retry budget (_DCR_TABLE_READINESS_MAX_RETRY_TIMES)
        # is exhausted, a still-failing InvalidOutputTable error falls back to consuming
        # the original 3-attempt bound before finally being raised: total calls ==
        # readiness retries + the original 3-attempt bound.
        self.assertEqual(
            resources.begin_create_or_update_by_id.call_count,
            _DCR_TABLE_READINESS_MAX_RETRY_TIMES + 3,
        )
        self.assertEqual(self.mock_sleep.call_count, _DCR_TABLE_READINESS_MAX_RETRY_TIMES)

    def test_other_errors_use_original_three_attempt_bound_without_sleep(self):
        from azext_aks_preview.custom import (
            _create_or_update_dcr_with_table_readiness_retry,
        )

        error = CLIError("(BadRequest) some unrelated failure")
        resources = Mock()
        resources.begin_create_or_update_by_id.side_effect = error

        with self.assertRaises(CLIError):
            _create_or_update_dcr_with_table_readiness_retry(
                resources, "dcr-id", "2022-06-01", {"foo": "bar"}
            )

        # Original behavior: exactly 3 immediate attempts, no sleeping.
        self.assertEqual(resources.begin_create_or_update_by_id.call_count, 3)
        self.mock_sleep.assert_not_called()

    def test_other_error_after_table_readiness_retry_still_bounded(self):
        """
        A different, non-transient error surfacing after one InvalidOutputTable retry
        should still respect the original 3-attempt bound for *that* error path.
        """
        from azext_aks_preview.custom import (
            _create_or_update_dcr_with_table_readiness_retry,
        )

        resources = Mock()
        resources.begin_create_or_update_by_id.side_effect = [
            CLIError("(BadRequest) InvalidOutputTable: not ready yet"),
            CLIError("(BadRequest) some unrelated failure"),
            CLIError("(BadRequest) some unrelated failure"),
            CLIError("(BadRequest) some unrelated failure"),
        ]

        with self.assertRaisesRegex(CLIError, "unrelated failure"):
            _create_or_update_dcr_with_table_readiness_retry(
                resources, "dcr-id", "2022-06-01", {"foo": "bar"}
            )

        self.assertEqual(resources.begin_create_or_update_by_id.call_count, 4)
        self.assertEqual(self.mock_sleep.call_count, 1)


class TestLegacyMonitoringAuthDeprecation(unittest.TestCase):
    """Warn when the legacy auth flag is used with enable-addons monitoring."""

    def _warn(self, value, addons="monitoring"):
        from azext_aks_preview.addonconfiguration import warn_on_legacy_monitoring_auth

        with patch("azext_aks_preview.addonconfiguration.logger") as mock_logger:
            warn_on_legacy_monitoring_auth(value, addons)
            return mock_logger.warning

    def test_warns_when_opting_into_shared_key_auth(self):
        warning = self._warn(False)
        warning.assert_called_once()
        message = warning.call_args[0][0]
        self.assertIn("managed identity", message.lower())
        self.assertIn("--enable-azure-monitor-logs", message)
        self.assertIn("container-insights-authentication", message)

    def test_silent_when_flag_omitted(self):
        # The CLI default is True, so an omitted flag must not warn.
        self._warn(None).assert_not_called()
        self._warn(True).assert_not_called()

    def test_silent_for_non_monitoring_addons(self):
        self._warn(False, addons="azure-policy").assert_not_called()
        self._warn(False, addons=None).assert_not_called()

    def test_silent_for_addon_names_that_merely_contain_monitoring(self):
        # A substring check would misfire on these, so the list is matched token by token.
        self._warn(False, addons="monitoring-preview").assert_not_called()
        self._warn(False, addons="notmonitoring").assert_not_called()

    def test_tolerates_whitespace_and_casing_in_the_addon_list(self):
        self._warn(False, addons=" azure-policy , Monitoring ").assert_called_once()

    def test_warns_when_monitoring_is_one_of_several_addons(self):
        self._warn(False, addons="azure-policy,monitoring").assert_called_once()

    def test_does_not_change_the_auth_value(self):
        # The warning is advisory only: useAADAuth handling is untouched.
        from azext_aks_preview.addonconfiguration import warn_on_legacy_monitoring_auth

        for value in (True, False, None):
            with patch("azext_aks_preview.addonconfiguration.logger"):
                self.assertIsNone(warn_on_legacy_monitoring_auth(value, "monitoring"))


class TestAddonUpdateLegacyAuthWarning(unittest.TestCase):
    """`aks addon update` must judge the warning on the value the user actually supplied."""

    def _run(self, supplied_value, client_id):
        from azext_aks_preview import custom

        instance = Mock()
        instance.service_principal_profile.client_id = client_id
        instance.addon_profiles = {"omsagent": Mock(enabled=True, config={})}
        client = Mock()
        client.get.return_value = instance

        with patch.object(custom, "warn_on_legacy_monitoring_auth") as warn, patch.object(
            custom, "enable_addons", return_value=instance
        ) as enable:
            custom.aks_addon_update(
                cmd=Mock(),
                client=client,
                resource_group_name="rg",
                name="cluster",
                addon="monitoring",
                enable_msi_auth_for_monitoring=supplied_value,
            )
        return warn, enable

    def test_omitted_flag_is_silent_on_a_service_principal_cluster(self):
        # Service principal clusters cannot use managed identity auth, so the command forces the
        # flag to False. That rewrite must not be mistaken for the user opting into shared keys.
        warn, enable = self._run(None, client_id="a-service-principal")
        warn.assert_called_once_with(None, "monitoring")
        self.assertIs(enable.call_args.kwargs["enable_msi_auth_for_monitoring"], False)

    def test_explicitly_disabling_still_warns(self):
        warn, _ = self._run(False, client_id="a-service-principal")
        warn.assert_called_once_with(False, "monitoring")

    def test_omitted_flag_defaults_to_managed_identity_on_msi_clusters(self):
        warn, enable = self._run(None, client_id="msi")
        warn.assert_called_once_with(None, "monitoring")
        self.assertIs(enable.call_args.kwargs["enable_msi_auth_for_monitoring"], True)


class TestMonitoringArgumentRegistration(unittest.TestCase):
    """Argument registration for the containerInsights controls and the legacy auth warning."""

    def setUp(self):
        register_aks_preview_resource_type()

    def _arguments(self, command_name):
        """Return the argument settings registered for a command scope.

        load_arguments() resolves argument scopes against the command currently being invoked, so
        the loader needs an invocation carrying the command string and an argparse action registry.
        """
        import argparse

        from azure.cli.core.mock import DummyCli

        class _Invocation:
            def __init__(self, command_string):
                self.data = {"command_string": command_string}
                self.parser = argparse.ArgumentParser()

        cli_ctx = DummyCli()
        cli_ctx.invocation = _Invocation(command_name)
        loader = ContainerServiceCommandsLoader(cli_ctx)
        loader.load_command_table(command_name.split())
        loader.command_table[command_name].load_arguments()
        loader.load_arguments(command_name)
        return {
            dest: arg.settings
            for dest, arg in loader.argument_registry.arguments.get(command_name, {}).items()
        }

    def test_legacy_auth_flag_is_deprecated_on_addon_commands(self):
        for command_name in ("aks enable-addons", "aks addon enable", "aks addon update"):
            arguments = self._arguments(command_name)
            deprecate_info = arguments["enable_msi_auth_for_monitoring"].get("deprecate_info")
            self.assertIsNotNone(deprecate_info, command_name)
            message = deprecate_info.message
            self.assertIn("deprecated", message)
            self.assertIn("managed identity", message)
            self.assertIn("--enable-azure-monitor-logs", message)

    def test_legacy_auth_flag_is_not_deprecated_on_create_and_update(self):
        # The deprecation is scoped to the legacy addon commands.
        for command_name in ("aks create", "aks update"):
            arguments = self._arguments(command_name)
            self.assertIsNone(
                arguments["enable_msi_auth_for_monitoring"].get("deprecate_info"), command_name
            )

    def test_deprecation_fires_only_when_the_flag_is_supplied(self):
        # knack invokes a deprecated argument's action only when the option is on the command
        # line, so the default value must never produce a warning.
        import argparse

        arguments = self._arguments("aks enable-addons")
        action_cls = arguments["enable_msi_auth_for_monitoring"].get("action")
        parser = argparse.ArgumentParser()
        parser.add_argument(
            "--enable-msi-auth-for-monitoring",
            dest="enable_msi_auth_for_monitoring",
            action=action_cls,
            default=True,
        )

        namespace = parser.parse_args([])
        self.assertEqual(getattr(namespace, "_argument_deprecations", []), [])
        self.assertTrue(namespace.enable_msi_auth_for_monitoring)

        namespace = parser.parse_args(["--enable-msi-auth-for-monitoring", "false"])
        self.assertEqual(len(getattr(namespace, "_argument_deprecations", [])), 1)
        # The deprecation machinery warns without altering the parsed value.
        self.assertFalse(namespace.enable_msi_auth_for_monitoring)

    def test_container_insights_controls_registered_on_create_and_update(self):
        for command_name in ("aks create", "aks update"):
            arguments = self._arguments(command_name)
            for dest in (
                "syslog_port",
                "enable_prometheus_metrics_scraping",
                "disable_prometheus_metrics_scraping",
            ):
                self.assertIn(dest, arguments, f"{dest} missing from {command_name}")
            self.assertIsNotNone(arguments["syslog_port"].get("validator"), command_name)


class TestDisableAddonsMonitoringCleanup(unittest.TestCase):
    """`az aks disable-addons -a monitoring` must behave like `--disable-azure-monitor-logs`.

    The two commands are the legacy and the first-class view of the same feature, so a cluster
    disabled through either one has to end up in the same state.
    """

    def setUp(self):
        register_aks_preview_resource_type()
        self.cli_ctx = MockCLI()
        self.cmd = MockCmd(self.cli_ctx)

    def _instance(self, otlp_enabled=False, stale=True):
        container_insights = Mock(
            enabled=True,
            syslog_port=51400 if stale else 28330,
            disable_prometheus_metrics_scraping=True if stale else False,
            container_network_logs="Enabled" if stale else "Disabled",
        )
        otlp = Mock(enabled=otlp_enabled, http_port=4318, grpc_port=4317)
        instance = Mock()
        instance.azure_monitor_profile = Mock(
            container_insights=container_insights,
            app_monitoring=Mock(open_telemetry_logs_and_traces=otlp),
        )
        # Both addons are installed: disabling an addon that is not installed is rejected up front.
        instance.addon_profiles = {
            "omsagent": Mock(enabled=True, config={}),
            "azurepolicy": Mock(enabled=True, config={}),
        }
        instance.location = "westus2"
        return instance

    def _run(self, addons, instance, yes=False, answer=True):
        from azext_aks_preview import custom

        client = Mock()
        client.get.return_value = instance
        with patch.object(custom, "get_subscription_id", return_value="sub"), patch.object(
            custom, "_update_addons", side_effect=lambda *a, **k: instance
        ), patch.object(custom, "sdk_no_wait") as put, patch.object(
            custom, "prompt_y_n", return_value=answer
        ) as prompt:
            result = custom.aks_disable_addons(
                cmd=self.cmd,
                client=client,
                resource_group_name="rg",
                name="cluster",
                addons=addons,
                yes=yes,
            )
        return result, put, prompt

    def test_container_insights_settings_are_reset_to_defaults(self):
        # The RP only copies a containerInsights field when it is present on the request, so a
        # stale value left behind here is silently inherited by the next onboarding.
        instance = self._instance()
        _, put, _ = self._run("monitoring", instance)

        ci = instance.azure_monitor_profile.container_insights
        self.assertFalse(ci.enabled)
        self.assertEqual(ci.syslog_port, CONST_CONTAINER_INSIGHTS_DEFAULT_SYSLOG_PORT)
        self.assertFalse(ci.disable_prometheus_metrics_scraping)
        self.assertEqual(ci.container_network_logs, CONST_CONTAINER_NETWORK_LOGS_DISABLED)
        put.assert_called_once()

    def test_comma_separated_addon_list_still_disables_monitoring(self):
        # An exact string compare skips the cleanup for 'monitoring,azure-policy'.
        instance = self._instance()
        self._run("monitoring,azure-policy", instance)
        self.assertFalse(instance.azure_monitor_profile.container_insights.enabled)

    def test_unrelated_addon_leaves_container_insights_alone(self):
        instance = self._instance()
        self._run("azure-policy", instance)
        self.assertTrue(instance.azure_monitor_profile.container_insights.enabled)

    def test_declining_the_opentelemetry_prompt_makes_no_changes(self):
        # Declining must abort before the cluster is written, not after.
        instance = self._instance(otlp_enabled=True)
        result, put, prompt = self._run("monitoring", instance, answer=False)

        self.assertIsNone(result)
        put.assert_not_called()
        prompt.assert_called_once()
        self.assertTrue(instance.azure_monitor_profile.container_insights.enabled)

    def test_accepting_the_prompt_also_turns_opentelemetry_off(self):
        instance = self._instance(otlp_enabled=True)
        _, put, prompt = self._run("monitoring", instance, answer=True)

        prompt.assert_called_once()
        otlp = instance.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces
        self.assertFalse(otlp.enabled)
        self.assertIsNone(otlp.http_port)
        self.assertIsNone(otlp.grpc_port)
        put.assert_called_once()

    def test_yes_skips_the_prompt(self):
        instance = self._instance(otlp_enabled=True)
        _, put, prompt = self._run("monitoring", instance, yes=True)

        prompt.assert_not_called()
        put.assert_called_once()
        self.assertFalse(
            instance.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.enabled
        )

    def test_no_prompt_when_opentelemetry_is_off(self):
        instance = self._instance(otlp_enabled=False)
        _, put, prompt = self._run("monitoring", instance)

        prompt.assert_not_called()
        put.assert_called_once()

    def test_bad_addon_is_rejected_before_any_cleanup_runs(self):
        """The whole point of validating up front is that nothing is deleted on the way to the error.

        Calling the validator directly proves it rejects the addon, but not that aks_disable_addons
        actually calls it, nor that it does so before the destructive DCR association cleanup.
        """
        from azext_aks_preview import custom

        instance = self._instance()
        client = Mock()
        client.get.return_value = instance
        with patch.object(custom, "get_subscription_id", return_value="sub"), patch.object(
            custom, "_update_addons"
        ) as update_addons, patch.object(custom, "sdk_no_wait") as put, patch.object(
            custom, "ensure_container_insights_for_monitoring"
        ) as cleanup:
            with self.assertRaises(CLIError):
                custom.aks_disable_addons(
                    cmd=self.cmd,
                    client=client,
                    resource_group_name="rg",
                    name="cluster",
                    addons="monitoring,bogusaddon",
                    yes=True,
                )

        cleanup.assert_not_called()
        update_addons.assert_not_called()
        put.assert_not_called()
        # The cluster is left exactly as it was found.
        self.assertTrue(instance.azure_monitor_profile.container_insights.enabled)


class TestValidateAddonsForDisable(unittest.TestCase):
    """`aks disable-addons` deletes the DCR association before the cluster PUT, so a bad addon
    name has to be rejected before that cleanup runs rather than after it."""

    def _instance(self, *installed):
        instance = Mock()
        instance.addon_profiles = {key: Mock(enabled=True) for key in installed}
        return instance

    def test_unknown_addon_rejected(self):
        with self.assertRaises(CLIError) as cm:
            _validate_addons_for_disable(self._instance("omsagent"), "bogusaddon")
        self.assertIn("Invalid addon name", str(cm.exception))

    def test_not_installed_addon_rejected(self):
        with self.assertRaises(CLIError) as cm:
            _validate_addons_for_disable(self._instance("azurepolicy"), "monitoring")
        self.assertIn("is not installed", str(cm.exception))

    def test_installed_addon_accepted(self):
        _validate_addons_for_disable(self._instance("omsagent", "azurepolicy"), "monitoring,azure-policy")

    def test_installed_check_is_case_insensitive(self):
        # _update_addons normalizes the casing of the stored key before checking, and the addon
        # key has been seen as 'omsAgent' in the wild.
        _validate_addons_for_disable(self._instance("omsAgent"), "monitoring")

    def test_bad_addon_alongside_a_good_one_is_still_rejected(self):
        # The whole list has to be validated, otherwise the monitoring cleanup runs and only then
        # does _update_addons reject the rest, skipping the PUT.
        with self.assertRaises(CLIError):
            _validate_addons_for_disable(self._instance("omsagent"), "monitoring,bogusaddon")

    def test_kube_dashboard_exempt_from_installed_check(self):
        # _update_addons synthesizes a disabled profile for it instead of failing.
        _validate_addons_for_disable(self._instance("omsagent"), "kube-dashboard")

    def test_virtual_node_uses_the_os_suffixed_key(self):
        _validate_addons_for_disable(self._instance("aciConnectorLinux"), "virtual-node")
        with self.assertRaises(CLIError):
            _validate_addons_for_disable(self._instance("aciConnector"), "virtual-node")

    def test_ingress_profile_addons_are_exempt(self):
        # These two live in the ingress profile, not addon_profiles. _update_addons handles them
        # before it validates anything, so rejecting them here would break disabling them.
        instance = self._instance()
        _validate_addons_for_disable(instance, "web_application_routing")
        _validate_addons_for_disable(instance, "applicationloadbalancer")


class TestResolveDcrSettingsFromExisting(unittest.TestCase):
    """Reconfiguring rebuilds the DCR from scratch, so settings not named on the command line have
    to be read back off the existing DCR or they are silently dropped."""

    @staticmethod
    def _dcr(streams=None, syslog=False, data_collection_settings=None):
        extension = {"extensionName": "ContainerInsights", "streams": streams or []}
        if data_collection_settings is not None:
            extension["extensionSettings"] = {"dataCollectionSettings": data_collection_settings}
        data_sources = {"extensions": [{"extensionName": "Unrelated"}, extension]}
        if syslog:
            data_sources["syslog"] = [{"name": "sysLogsDataSource"}]
        return {"properties": {"dataSources": data_sources}}

    def test_unspecified_settings_are_inherited(self):
        dcr = self._dcr(
            streams=["Microsoft-ContainerLogV2-HighScale"],
            syslog=True,
            data_collection_settings={"interval": "5m"},
        )
        syslog, settings, hlsm = _resolve_dcr_settings_from_existing(dcr, None, None, None)
        self.assertTrue(syslog)
        self.assertTrue(hlsm)
        self.assertEqual(settings, {"interval": "5m"})

    def test_explicit_false_beats_the_existing_dcr(self):
        # An explicitly supplied value always wins, including a falsy one.
        dcr = self._dcr(streams=["Microsoft-ContainerLogV2-HighScale"], syslog=True)
        syslog, _, hlsm = _resolve_dcr_settings_from_existing(dcr, False, None, False)
        self.assertFalse(syslog)
        self.assertFalse(hlsm)

    def test_explicit_data_collection_settings_are_not_overridden(self):
        dcr = self._dcr(data_collection_settings={"interval": "5m"})
        _, settings, _ = _resolve_dcr_settings_from_existing(dcr, None, "{}", None)
        self.assertIsNone(settings)

    def test_absent_dcr_resolves_to_defaults(self):
        for existing in ({}, None, {"properties": {}}):
            with self.subTest(existing=existing):
                syslog, settings, hlsm = _resolve_dcr_settings_from_existing(
                    existing, None, None, None
                )
                self.assertFalse(syslog)
                self.assertFalse(hlsm)
                self.assertIsNone(settings)

    def test_preserving_is_opt_in(self):
        """Every call site that does not ask for preservation must get a fresh onboarding.

        Most call sites omit the flag entirely, so a default of True would silently make them all
        inherit whatever the leftover DCR happens to contain.
        """
        import inspect

        from azext_aks_preview.custom import ensure_container_insights_for_monitoring_preview

        default = inspect.signature(
            ensure_container_insights_for_monitoring_preview
        ).parameters["preserve_existing_dcr_settings"].default
        self.assertIs(default, False)

    def test_high_log_scale_mode_read_from_the_container_insights_extension_only(self):
        # The high scale stream on some other extension must not be mistaken for this one.
        dcr = {
            "properties": {
                "dataSources": {
                    "extensions": [
                        {
                            "extensionName": "Unrelated",
                            "streams": ["Microsoft-ContainerLogV2-HighScale"],
                        },
                        {"extensionName": "ContainerInsights", "streams": ["Microsoft-ContainerLogV2"]},
                    ]
                }
            }
        }
        _, _, hlsm = _resolve_dcr_settings_from_existing(dcr, None, None, None)
        self.assertFalse(hlsm)


class TestCreateDataCollectionEndpointNetworkAccess(unittest.TestCase):
    """The ingestion DCE must not have its network configuration reopened by an unrelated update.

    create_data_collection_endpoint is a create_or_update, and is_ampls is derived purely from
    whether --ampls-resource-id was supplied on the current command. Since that flag is only
    passed on the command that links the scope, every later reconfiguration of an onboarded
    cluster ('az aks update --enable-syslog', for example) arrives with is_ampls False. Without
    the read-back below that would flip an existing private endpoint to publicNetworkAccess
    Enabled, silently exposing it.
    """

    DCE_ID = (
        "/subscriptions/sub-id/resourceGroups/rg"
        "/providers/Microsoft.Insights/dataCollectionEndpoints/MSCI-ingest-eastus-cluster"
    )

    def _run(self, existing_access, is_ampls=False):
        """Drive the real function and return (written body, GET mock)."""
        cmd = Mock()
        cmd.cli_ctx.cloud.endpoints.resource_manager = "https://management.azure.com"

        def fake_send_raw_request(cli_ctx, method, url, **_):
            self.assertEqual(method, "GET")
            self.assertIn("dataCollectionEndpoints", url)
            if existing_access is None:
                raise CLIError("ResourceNotFound: no such DCE")
            resp = Mock()
            resp.text = json.dumps(
                {"properties": {"networkAcls": {"publicNetworkAccess": existing_access}}}
            )
            return resp

        resources = Mock()
        base = "azext_aks_preview.custom."
        with patch(
            base + "send_raw_request", side_effect=fake_send_raw_request
        ) as mock_get, patch(base + "get_resources_client", return_value=resources):
            returned_id = create_data_collection_endpoint(
                cmd, "sub-id", "rg", "eastus", "MSCI-ingest-eastus-cluster", is_ampls
            )

        self.assertEqual(returned_id, self.DCE_ID)
        resources.begin_create_or_update_by_id.assert_called_once()
        body = resources.begin_create_or_update_by_id.call_args[0][2]
        return body, mock_get

    @staticmethod
    def _access(body):
        return body["properties"]["networkAcls"]["publicNetworkAccess"]

    def test_existing_private_endpoint_is_not_reopened(self):
        # the regression: a syslog-only update must leave an AMPLS endpoint private
        body, _ = self._run("Disabled", is_ampls=False)
        self.assertEqual(self._access(body), "Disabled")

    def test_existing_public_endpoint_stays_public(self):
        body, _ = self._run("Enabled", is_ampls=False)
        self.assertEqual(self._access(body), "Enabled")

    def test_missing_endpoint_defaults_to_public(self):
        # first onboarding without AMPLS: nothing to preserve, keep the documented default
        body, _ = self._run(None, is_ampls=False)
        self.assertEqual(self._access(body), "Enabled")

    def test_unrecognised_access_value_is_preserved_verbatim(self):
        body, _ = self._run("SecuredByPerimeter", is_ampls=False)
        self.assertEqual(self._access(body), "SecuredByPerimeter")

    def test_ampls_forces_private_without_reading_the_existing_endpoint(self):
        # an explicit --ampls-resource-id is the one case that may change the configuration
        body, mock_get = self._run("Enabled", is_ampls=True)
        self.assertEqual(self._access(body), "Disabled")
        mock_get.assert_not_called()

    def test_location_and_kind_are_unchanged(self):
        body, _ = self._run("Disabled", is_ampls=False)
        self.assertEqual(body["location"], "eastus")
        self.assertEqual(body["kind"], "Linux")


class TestIngressAppgwAddonRoleAssignment(unittest.TestCase):
    """`ingress-appgw` addon role assignments must use Network Contributor, matching core azure-cli."""

    def test_assigns_network_contributor_for_appgw_subnet_and_vnet(self):
        from azext_aks_preview._consts import (
            CONST_INGRESS_APPGW_ADDON_NAME,
            CONST_INGRESS_APPGW_APPLICATION_GATEWAY_ID,
            CONST_INGRESS_APPGW_SUBNET_CIDR,
            CONST_INGRESS_APPGW_SUBNET_ID,
        )
        from azext_aks_preview.addonconfiguration import (
            add_ingress_appgw_addon_role_assignment,
        )

        sub = "00000000-0000-0000-0000-000000000000"
        appgw_id = (
            f"/subscriptions/{sub}/resourceGroups/appgw-rg"
            "/providers/Microsoft.Network/applicationGateways/my-appgw"
        )
        subnet_id = (
            f"/subscriptions/{sub}/resourceGroups/net-rg"
            "/providers/Microsoft.Network/virtualNetworks/my-vnet/subnets/appgw-subnet"
        )
        node_subnet_id = (
            f"/subscriptions/{sub}/resourceGroups/net-rg"
            "/providers/Microsoft.Network/virtualNetworks/my-vnet/subnets/node-subnet"
        )
        result = SimpleNamespace(
            service_principal_profile=SimpleNamespace(client_id="msi"),
            addon_profiles={
                CONST_INGRESS_APPGW_ADDON_NAME: SimpleNamespace(
                    identity=SimpleNamespace(object_id="11111111-1111-1111-1111-111111111111"),
                    config={
                        CONST_INGRESS_APPGW_APPLICATION_GATEWAY_ID: appgw_id,
                        CONST_INGRESS_APPGW_SUBNET_ID: subnet_id,
                        CONST_INGRESS_APPGW_SUBNET_CIDR: "10.225.0.0/16",
                    },
                )
            },
            agent_pool_profiles=[SimpleNamespace(vnet_subnet_id=node_subnet_id)],
        )
        cmd = Mock()

        with patch(
            "azext_aks_preview.addonconfiguration.add_role_assignment",
            return_value=True,
        ) as mock_assign:
            add_ingress_appgw_addon_role_assignment(result, cmd)

        expected_scopes = [
            f"/subscriptions/{sub}/resourceGroups/appgw-rg",
            subnet_id,
            f"/subscriptions/{sub}/resourceGroups/net-rg/providers/Microsoft.Network/virtualNetworks/my-vnet",
        ]
        self.assertEqual(mock_assign.call_count, 3)
        for call, expected_scope in zip(mock_assign.call_args_list, expected_scopes):
            self.assertEqual(call.args, (cmd, "Network Contributor", "11111111-1111-1111-1111-111111111111", False))
            self.assertEqual(call.kwargs, {"scope": expected_scope})


if __name__ == '__main__':
    unittest.main()
