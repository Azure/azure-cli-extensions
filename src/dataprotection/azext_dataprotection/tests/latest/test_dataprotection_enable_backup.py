# --------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for
# license information.
# --------------------------------------------------------------------------
# pylint: disable=line-too-long
# pylint: disable=missing-function-docstring

"""Unit tests for azext_dataprotection.manual.aks.aks_helper functions."""

import unittest
from unittest.mock import MagicMock, patch
from azure.cli.core.azclierror import InvalidArgumentValueError

# Module under test
from azext_dataprotection.manual.aks.aks_helper import (
    _validate_request,
    _get_cluster_msi_principal_id,
    _get_policy_config_for_strategy,
    _get_backup_instance_payload,
    _generate_backup_resource_group_name,
    _generate_backup_storage_account_name,
    _generate_backup_storage_account_container_name,
    _generate_backup_vault_name,
    _generate_backup_policy_name,
    _generate_trusted_access_role_binding_name,
    _generate_arm_id,
    _check_and_assign_role,
    _setup_storage_account,
    _find_existing_backup_resource_group,
    _find_existing_backup_storage_account,
    _check_existing_backup_instance,
    _wait_for_backup_extension_identity,
    dataprotection_enable_backup_helper as _enable_aks_backup,
    AKS_BACKUP_TAG_KEY,
)

# Shared test constants
SUB_ID = "00000000-0000-0000-0000-000000000001"
CLUSTER_RG = "my-rg"
CLUSTER_NAME = "my-aks"
CLUSTER_ID = (
    f"/subscriptions/{SUB_ID}/resourceGroups/{CLUSTER_RG}"
    f"/providers/Microsoft.ContainerService/managedClusters/{CLUSTER_NAME}"
)
LOCATION = "eastus"


# ---------------------------------------------------------------------------
# _validate_request
# ---------------------------------------------------------------------------
class TestValidateRequest(unittest.TestCase):
    """Tests for _validate_request parameter validation."""

    def test_valid_week_strategy_no_config(self):
        """Basic Week strategy with empty config should pass."""
        _validate_request(CLUSTER_ID, "Week", {})

    def test_custom_strategy_missing_vault_id(self):
        """Custom strategy without backupVaultId should raise."""
        with self.assertRaises(InvalidArgumentValueError):
            _validate_request(CLUSTER_ID, "Custom", {"backupPolicyId": "/sub/rg/pol"})

    def test_custom_strategy_missing_policy_id(self):
        """Custom strategy without backupPolicyId should raise."""
        vault_id = f"/subscriptions/{SUB_ID}/resourceGroups/rg/providers/Microsoft.DataProtection/backupVaults/v"
        with self.assertRaises(InvalidArgumentValueError):
            _validate_request(CLUSTER_ID, "Custom", {"backupVaultId": vault_id})

    def test_cross_subscription_resource_group_rejected(self):
        """backupResourceGroupId in a different subscription should raise."""
        other_sub = "99999999-9999-9999-9999-999999999999"
        rg_id = f"/subscriptions/{other_sub}/resourceGroups/other-rg"
        with self.assertRaises(InvalidArgumentValueError):
            _validate_request(CLUSTER_ID, "Week", {"backupResourceGroupId": rg_id})

    def test_cross_subscription_storage_account_rejected(self):
        """storageAccountResourceId in a different subscription should raise."""
        other_sub = "99999999-9999-9999-9999-999999999999"
        sa_id = (
            f"/subscriptions/{other_sub}/resourceGroups/rg"
            f"/providers/Microsoft.Storage/storageAccounts/sa1"
        )
        with self.assertRaises(InvalidArgumentValueError):
            _validate_request(CLUSTER_ID, "Week", {"storageAccountResourceId": sa_id})

    def test_same_subscription_resources_accepted(self):
        """Resources in the same subscription should pass validation."""
        rg_id = f"/subscriptions/{SUB_ID}/resourceGroups/backup-rg"
        sa_id = f"/subscriptions/{SUB_ID}/resourceGroups/rg/providers/Microsoft.Storage/storageAccounts/sa"
        vault_id = f"/subscriptions/{SUB_ID}/resourceGroups/rg/providers/Microsoft.DataProtection/backupVaults/v"
        _validate_request(CLUSTER_ID, "Custom", {
            "backupResourceGroupId": rg_id,
            "storageAccountResourceId": sa_id,
            "backupVaultId": vault_id,
            "backupPolicyId": vault_id + "/backupPolicies/pol",
        })

    def test_invalid_json_string_raises(self):
        """String config that is invalid JSON should raise."""
        with self.assertRaises(InvalidArgumentValueError):
            _validate_request(CLUSTER_ID, "Week", "not-valid-json")

    def test_none_config_treated_as_empty(self):
        """None configuration_params should be treated as empty dict."""
        _validate_request(CLUSTER_ID, "Week", None)


# ---------------------------------------------------------------------------
# _get_cluster_msi_principal_id
# ---------------------------------------------------------------------------
class TestGetClusterMsiPrincipalId(unittest.TestCase):
    """Tests for _get_cluster_msi_principal_id identity extraction."""

    def _make_cluster(self, principal_id=None, identity_type="SystemAssigned", user_assigned=None):
        cluster = MagicMock()
        cluster.identity.principal_id = principal_id
        cluster.identity.type = identity_type
        cluster.identity.user_assigned_identities = user_assigned
        return cluster

    def test_system_assigned_identity(self):
        cluster = self._make_cluster(principal_id="sami-pid-123")
        result = _get_cluster_msi_principal_id(cluster, "aks1")
        self.assertEqual(result, "sami-pid-123")

    def test_user_assigned_identity_dict(self):
        uami = {"/subscriptions/sub/resourceGroups/rg/providers/Microsoft.ManagedIdentity/userAssignedIdentities/id1": {"principal_id": "uami-pid-456"}}
        cluster = self._make_cluster(principal_id=None, identity_type="UserAssigned", user_assigned=uami)
        result = _get_cluster_msi_principal_id(cluster, "aks1")
        self.assertEqual(result, "uami-pid-456")

    def test_no_identity_raises(self):
        cluster = MagicMock()
        cluster.identity = None
        with self.assertRaises(InvalidArgumentValueError):
            _get_cluster_msi_principal_id(cluster, "aks-no-id")

    def test_identity_without_principal_raises(self):
        cluster = self._make_cluster(principal_id=None, user_assigned=None)
        with self.assertRaises(InvalidArgumentValueError):
            _get_cluster_msi_principal_id(cluster, "aks-no-pid")


# ---------------------------------------------------------------------------
# _get_policy_config_for_strategy
# ---------------------------------------------------------------------------
class TestGetPolicyConfigForStrategy(unittest.TestCase):
    """Tests for _get_policy_config_for_strategy policy generation."""

    def test_week_strategy_retention(self):
        policy = _get_policy_config_for_strategy("Week")
        retention_rules = [r for r in policy["policyRules"] if r["objectType"] == "AzureRetentionRule"]
        self.assertEqual(len(retention_rules), 1)
        self.assertEqual(retention_rules[0]["lifecycles"][0]["deleteAfter"]["duration"], "P7D")

    def test_month_strategy_retention(self):
        policy = _get_policy_config_for_strategy("Month")
        retention_rules = [r for r in policy["policyRules"] if r["objectType"] == "AzureRetentionRule"]
        self.assertEqual(len(retention_rules), 1)
        self.assertEqual(retention_rules[0]["lifecycles"][0]["deleteAfter"]["duration"], "P30D")

    def test_disaster_recovery_has_vault_tier(self):
        policy = _get_policy_config_for_strategy("DisasterRecovery")
        retention_rules = [r for r in policy["policyRules"] if r["objectType"] == "AzureRetentionRule"]
        self.assertEqual(len(retention_rules), 2)
        vault_rule = [r for r in retention_rules if r["name"] == "Vault"]
        self.assertEqual(len(vault_rule), 1)
        self.assertEqual(vault_rule[0]["lifecycles"][0]["deleteAfter"]["duration"], "P90D")

    def test_unknown_strategy_raises(self):
        with self.assertRaises(InvalidArgumentValueError):
            _get_policy_config_for_strategy("InvalidStrategy")

    def test_policy_has_backup_rule(self):
        policy = _get_policy_config_for_strategy("Week")
        backup_rules = [r for r in policy["policyRules"] if r["objectType"] == "AzureBackupRule"]
        self.assertEqual(len(backup_rules), 1)
        self.assertEqual(backup_rules[0]["backupParameters"]["backupType"], "Incremental")


# ---------------------------------------------------------------------------
# _get_backup_instance_payload
# ---------------------------------------------------------------------------
class TestGetBackupInstancePayload(unittest.TestCase):
    """Tests for _get_backup_instance_payload structure."""

    def test_payload_structure(self):
        policy_id = "/subscriptions/sub/resourceGroups/rg/providers/Microsoft.DataProtection/backupVaults/v/backupPolicies/p"
        rg_id = f"/subscriptions/{SUB_ID}/resourceGroups/backup-rg"
        payload = _get_backup_instance_payload("bi-name", CLUSTER_NAME, CLUSTER_ID, LOCATION, policy_id, rg_id)

        props = payload["properties"]
        self.assertEqual(props["object_type"], "BackupInstance")
        self.assertEqual(props["data_source_info"]["resource_id"], CLUSTER_ID)
        self.assertEqual(props["data_source_info"]["resource_location"], LOCATION)
        self.assertEqual(props["policy_info"]["policy_id"], policy_id)
        ds_params = props["policy_info"]["policy_parameters"]["backup_datasource_parameters_list"][0]
        self.assertTrue(ds_params["include_cluster_scope_resources"])
        self.assertTrue(ds_params["snapshot_volumes"])


# ---------------------------------------------------------------------------
# Name generators
# ---------------------------------------------------------------------------
class TestNameGenerators(unittest.TestCase):
    """Tests for _generate_* naming functions."""

    def test_resource_group_name(self):
        self.assertEqual(_generate_backup_resource_group_name("eastus"), "AKSAzureBackup_eastus")

    def test_storage_account_name_constraints(self):
        name = _generate_backup_storage_account_name("East US 2")
        self.assertTrue(name.islower() or name.isdigit())
        self.assertLessEqual(len(name), 24)
        self.assertGreaterEqual(len(name), 3)
        self.assertTrue(name.startswith("aksbkp"))

    def test_storage_account_name_uniqueness(self):
        """Two calls should produce different names (GUID suffix)."""
        a = _generate_backup_storage_account_name("eastus")
        b = _generate_backup_storage_account_name("eastus")
        self.assertNotEqual(a, b)

    def test_container_name_sanitisation(self):
        name = _generate_backup_storage_account_container_name("My_AKS-Cluster!", "MY-RG")
        self.assertTrue(all(c.isalnum() or c == '-' for c in name))
        self.assertLessEqual(len(name), 63)

    def test_vault_name(self):
        self.assertEqual(_generate_backup_vault_name("westus2"), "AKSAzureBackup-westus2")

    def test_policy_name(self):
        self.assertEqual(_generate_backup_policy_name("Week"), "AKSBackupPolicy-Week")

    def test_trusted_access_binding_name_length(self):
        name = _generate_trusted_access_role_binding_name()
        self.assertTrue(name.startswith("tarb-"))
        self.assertLessEqual(len(name), 24)

    def test_arm_id_format(self):
        arm_id = _generate_arm_id(SUB_ID, "rg1", "Microsoft.Compute/virtualMachines", "vm1")
        self.assertIn(SUB_ID, arm_id)
        self.assertIn("rg1", arm_id)
        self.assertIn("vm1", arm_id)


# ---------------------------------------------------------------------------
# _check_and_assign_role
# ---------------------------------------------------------------------------
class TestCheckAndAssignRole(unittest.TestCase):
    """Tests for _check_and_assign_role with mocked role assignment APIs."""

    ROLE_MODULE = "azure.cli.command_modules.role.custom"

    @patch(f"{ROLE_MODULE}.create_role_assignment")
    @patch(f"{ROLE_MODULE}.list_role_assignments", return_value=[{"id": "existing"}])
    def test_existing_role_returns_true(self, mock_list, mock_create):
        cmd = MagicMock()
        result = _check_and_assign_role(cmd, "Reader", assignee_object_id="pid", scope="/scope")
        self.assertTrue(result)
        mock_list.assert_called_once_with(
            cmd, assignee_object_id="pid", role="Reader", scope="/scope", include_inherited=True)
        mock_create.assert_not_called()

    @patch(f"{ROLE_MODULE}.create_role_assignment")
    @patch(f"{ROLE_MODULE}.list_role_assignments", return_value=[])
    def test_creates_role_when_missing(self, mock_list, mock_create):
        cmd = MagicMock()
        result = _check_and_assign_role(cmd, "Reader", assignee_object_id="pid", scope="/scope")
        self.assertTrue(result)
        mock_create.assert_called_once_with(
            cmd,
            role="Reader",
            assignee_object_id="pid",
            assignee_principal_type="ServicePrincipal",
            scope="/scope")

    @patch(f"{ROLE_MODULE}.create_role_assignment", side_effect=Exception("Conflict: already exists"))
    @patch(f"{ROLE_MODULE}.list_role_assignments", return_value=[])
    def test_conflict_treated_as_success(self, mock_list, mock_create):
        cmd = MagicMock()
        result = _check_and_assign_role(cmd, "Reader", assignee_object_id="pid", scope="/scope")
        self.assertTrue(result)

    @patch(f"{ROLE_MODULE}.create_role_assignment", side_effect=Exception("Authorization failed: forbidden"))
    @patch(f"{ROLE_MODULE}.list_role_assignments", return_value=[])
    def test_permission_denied_raises(self, mock_list, mock_create):
        cmd = MagicMock()
        with self.assertRaisesRegex(
                InvalidArgumentValueError,
                "--assignee-object-id.*--assignee-principal-type"):
            _check_and_assign_role(cmd, "Reader", assignee_object_id="pid", scope="/scope")


# ---------------------------------------------------------------------------
# _find_existing_backup_resource_group
# ---------------------------------------------------------------------------
class TestFindExistingBackupResourceGroup(unittest.TestCase):
    """Tests for tag-based resource group discovery."""

    def _make_rg(self, name, tags=None):
        rg = MagicMock()
        rg.name = name
        rg.tags = tags
        return rg

    def test_finds_matching_rg(self):
        rg = self._make_rg("AKSAzureBackup_eastus", {AKS_BACKUP_TAG_KEY: "eastus"})
        client = MagicMock()
        client.resource_groups.list.return_value = [rg]
        result = _find_existing_backup_resource_group(client, "eastus")
        self.assertEqual(result.name, "AKSAzureBackup_eastus")

    def test_returns_none_when_no_match(self):
        rg = self._make_rg("other-rg", {"env": "prod"})
        client = MagicMock()
        client.resource_groups.list.return_value = [rg]
        result = _find_existing_backup_resource_group(client, "eastus")
        self.assertIsNone(result)

    def test_returns_none_on_exception(self):
        client = MagicMock()
        client.resource_groups.list.side_effect = Exception("API error")
        result = _find_existing_backup_resource_group(client, "eastus")
        self.assertIsNone(result)


# ---------------------------------------------------------------------------
# _find_existing_backup_storage_account
# ---------------------------------------------------------------------------
class TestFindExistingBackupStorageAccount(unittest.TestCase):
    """Tests for tag-based storage account discovery."""

    def _make_sa(self, name, location_tag, sa_id=None):
        sa = MagicMock()
        sa.name = name
        sa.tags = {AKS_BACKUP_TAG_KEY: location_tag} if location_tag else {}
        sa.id = sa_id or f"/subscriptions/{SUB_ID}/resourceGroups/rg/providers/Microsoft.Storage/storageAccounts/{name}"
        return sa

    def test_finds_matching_storage_account(self):
        sa = self._make_sa("aksbkpeastus123", "eastus")
        client = MagicMock()
        client.storage_accounts.list.return_value = [sa]
        result_sa, _ = _find_existing_backup_storage_account(client, "eastus")
        self.assertEqual(result_sa.name, "aksbkpeastus123")

    def test_returns_none_when_no_match(self):
        sa = self._make_sa("mysa", "westus")
        client = MagicMock()
        client.storage_accounts.list.return_value = [sa]
        result_sa, _ = _find_existing_backup_storage_account(client, "eastus")
        self.assertIsNone(result_sa)


# ---------------------------------------------------------------------------
# _setup_storage_account
# ---------------------------------------------------------------------------
class TestSetupStorageAccount(unittest.TestCase):
    """Tests for backup storage account setup."""

    @patch("azext_dataprotection.manual.aks.aks_helper._generate_backup_storage_account_name", return_value="aksbkpeastus123")
    @patch("azext_dataprotection.manual.aks.aks_helper.get_mgmt_service_client")
    def test_create_storage_account_uses_sdk_model_payload(self, mock_get_client, _):
        from azure.mgmt.storage.models import StorageAccountCreateParameters

        storage_client = MagicMock()
        storage_client.storage_accounts.list.return_value = []
        created_storage_account = MagicMock()
        created_storage_account.id = (
            f"/subscriptions/{SUB_ID}/resourceGroups/backup-rg"
            "/providers/Microsoft.Storage/storageAccounts/aksbkpeastus123"
        )
        storage_client.storage_accounts.begin_create.return_value.result.return_value = created_storage_account
        mock_get_client.return_value = storage_client

        cmd = MagicMock()
        cmd.cli_ctx = MagicMock()

        result = _setup_storage_account(
            cmd,
            SUB_ID,
            None,
            None,
            "backup-rg",
            "eastus",
            CLUSTER_NAME,
            CLUSTER_RG,
            {"env": "test"},
        )

        self.assertEqual(result[0], created_storage_account)
        _, kwargs = storage_client.storage_accounts.begin_create.call_args
        storage_params = kwargs["parameters"]
        self.assertIsInstance(storage_params, StorageAccountCreateParameters)
        self.assertEqual(storage_params.location, "eastus")
        self.assertEqual(storage_params.kind, "StorageV2")
        self.assertEqual(storage_params.sku.name, "Standard_LRS")
        self.assertFalse(storage_params.allow_blob_public_access)
        self.assertFalse(storage_params.allow_shared_key_access)
        self.assertEqual(storage_params.tags[AKS_BACKUP_TAG_KEY], "eastus")
        self.assertEqual(storage_params.tags["env"], "test")
        storage_client.blob_containers.create.assert_called_once()


# ---------------------------------------------------------------------------
# AKS infrastructure consent
# ---------------------------------------------------------------------------
class TestAksInfrastructureConsent(unittest.TestCase):
    """Tests that AKS resource selection is shown before any mutation."""

    @patch(
        "azext_dataprotection.manual.aks.aks_helper._check_and_assign_role")
    def test_grants_extension_role_before_waiting_for_real_lro(
            self, mock_assign_role):
        from threading import Event

        from azure.core.polling import LROPoller, PollingMethod

        class DelayedSuccessPollingMethod(PollingMethod):
            def __init__(self, result):
                self._result = result
                self._finished = False
                self.release = Event()

            def initialize(
                    self, client, initial_response,
                    deserialization_callback):
                pass

            def run(self):
                if not self.release.wait(timeout=5):
                    raise AssertionError("Role assignment did not release LRO")
                self._finished = True

            def status(self):
                return "Succeeded" if self._finished else "InProgress"

            def finished(self):
                return self._finished

            def resource(self):
                return self._result

            def get_continuation_token(self):
                return None

        creating_without_identity = MagicMock()
        creating_without_identity.aks_assigned_identity = None
        creating_without_identity.provisioning_state = "Creating"
        creating_with_identity = MagicMock()
        creating_with_identity.aks_assigned_identity.principal_id = \
            "extension-principal"
        creating_with_identity.provisioning_state = "Creating"
        succeeded_extension = MagicMock()
        succeeded_extension.aks_assigned_identity.principal_id = \
            "extension-principal"
        succeeded_extension.provisioning_state = "Succeeded"

        polling_method = DelayedSuccessPollingMethod(succeeded_extension)
        extension_poller = LROPoller(
            None,
            succeeded_extension,
            lambda response: response,
            polling_method,
        )
        mock_assign_role.side_effect = (
            lambda *args, **kwargs: polling_method.release.set())
        extensions_client = MagicMock()
        extensions_client.extensions.get.side_effect = [
            creating_without_identity,
            creating_with_identity,
        ]

        try:
            with patch.object(
                    extension_poller, "result",
                    wraps=extension_poller.result) as poller_result:
                result = _wait_for_backup_extension_identity(
                    MagicMock(),
                    extension_poller,
                    extensions_client,
                    CLUSTER_RG,
                    CLUSTER_NAME,
                    "/subscriptions/sub/resourceGroups/backup-rg/providers/"
                    "Microsoft.Storage/storageAccounts/backupsa",
                    retries=2,
                    interval_seconds=0,
                )
        finally:
            polling_method.release.set()

        self.assertIs(result, succeeded_extension)
        self.assertEqual(extensions_client.extensions.get.call_count, 2)
        mock_assign_role.assert_called_once_with(
            unittest.mock.ANY,
            role="Storage Blob Data Contributor",
            assignee_object_id="extension-principal",
            scope=(
                "/subscriptions/sub/resourceGroups/backup-rg/providers/"
                "Microsoft.Storage/storageAccounts/backupsa"),
            identity_name="backup extension identity",
        )
        poller_result.assert_called_once_with()

    @patch(
        "azext_dataprotection.manual.aks.aks_helper.get_mgmt_service_client")
    def test_rejects_storage_account_in_different_location(
            self, mock_get_client):
        from azext_dataprotection.manual.aks import aks_helper

        storage_account = MagicMock()
        storage_account.location = "eastus"
        storage_account.id = (
            f"/subscriptions/{SUB_ID}/resourceGroups/{CLUSTER_RG}/"
            "providers/Microsoft.Storage/storageAccounts/sharedsa")
        storage_client = MagicMock()
        storage_client.storage_accounts.get_properties.return_value = \
            storage_account
        mock_get_client.return_value = storage_client

        with self.assertRaisesRegex(
                InvalidArgumentValueError,
                "same location as the AKS cluster"):
            aks_helper._plan_backup_storage_account(
                MagicMock(),
                SUB_ID,
                "eastus2euap",
                CLUSTER_NAME,
                CLUSTER_RG,
                CLUSTER_RG,
                storage_account.id,
            )

    def test_existing_generated_rg_is_reported_as_reuse(self):
        from azext_dataprotection.manual.aks import aks_helper

        resource_client = MagicMock()
        existing_resource_group = MagicMock(name="existing-resource-group")
        existing_resource_group.name = _generate_backup_resource_group_name(
            LOCATION)
        existing_resource_group.id = (
            f"/subscriptions/{SUB_ID}/resourceGroups/"
            f"{existing_resource_group.name}")
        resource_client.resource_groups.list.return_value = []
        resource_client.resource_groups.get.return_value = \
            existing_resource_group

        plan = aks_helper._plan_backup_resource_group(
            resource_client, SUB_ID, LOCATION)

        self.assertEqual(plan["action"], "reuse")
        self.assertEqual(plan["resource"], existing_resource_group)
        self.assertIn("existing generated", plan["source"])

    def test_declining_plan_prevents_rg_and_storage_setup(self):
        from azext_dataprotection.manual.aks import aks_helper

        resource_client = MagicMock()
        infrastructure_plan = {
            "resource_group": {
                "action": "reuse",
                "source": "tag",
                "name": "shared-backup-rg",
                "id": f"/subscriptions/{SUB_ID}/resourceGroups/shared-backup-rg",
                "resource": MagicMock(),
            },
            "storage_account": {
                "action": "reuse",
                "source": "tag",
                "name": "sharedsa",
                "id": (
                    f"/subscriptions/{SUB_ID}/resourceGroups/shared-backup-rg/"
                    "providers/Microsoft.Storage/storageAccounts/sharedsa"),
                "resource": MagicMock(),
                "resource_group_name": "shared-backup-rg",
                "container_name": "my-aks-my-rg",
            },
            "existing_extension": None,
        }

        plan_mock = MagicMock(return_value=infrastructure_plan)
        prompt_mock = MagicMock(return_value=False)
        setup_rg_mock = MagicMock()
        setup_storage_mock = MagicMock()
        with patch.multiple(
                aks_helper,
                _parse_and_validate_config=MagicMock(return_value=(
                    {}, SUB_ID, CLUSTER_RG, CLUSTER_NAME)),
                get_mgmt_service_client=MagicMock(return_value=resource_client),
                _check_existing_backup_instance=MagicMock(),
                _validate_cluster=MagicMock(return_value=(
                    MagicMock(), LOCATION, "cluster-principal-id")),
                _plan_backup_infrastructure=plan_mock,
                _show_plan_and_confirm=prompt_mock,
                _setup_resource_group=setup_rg_mock,
                _setup_extension_and_storage=setup_storage_mock):
            _enable_aks_backup(MagicMock(), CLUSTER_ID, yes=False)

        plan_mock.assert_called_once()
        prompt_mock.assert_called_once_with(
            SUB_ID,
            CLUSTER_NAME,
            "Week",
            LOCATION,
            infrastructure_plan,
            yes=False,
        )
        setup_rg_mock.assert_not_called()
        setup_storage_mock.assert_not_called()

    @patch(
        "azext_dataprotection.manual.aks.aks_helper._check_and_assign_role")
    def test_confirmed_rg_plan_is_not_discovered_again(self, _mock_role):
        from azext_dataprotection.manual.aks import aks_helper

        resource_group = MagicMock()
        resource_group.id = (
            f"/subscriptions/{SUB_ID}/resourceGroups/shared-backup-rg")
        plan = {
            "action": "reuse",
            "source": "configuration",
            "name": "shared-backup-rg",
            "id": resource_group.id,
            "resource": resource_group,
        }
        resource_client = MagicMock()
        with patch.object(
                aks_helper, "_plan_backup_resource_group") as plan_mock:
            result = aks_helper._setup_resource_group(
                MagicMock(),
                resource_client,
                None,
                LOCATION,
                CLUSTER_NAME,
                "cluster-principal-id",
                None,
                resource_group_plan=plan,
            )

        self.assertIs(result[0], resource_group)
        plan_mock.assert_not_called()
        resource_client.resource_groups.list.assert_not_called()
        resource_client.resource_groups.create_or_update.assert_not_called()

    def test_confirmed_storage_plan_is_not_discovered_again(self):
        storage_account = MagicMock()
        storage_account.id = (
            f"/subscriptions/{SUB_ID}/resourceGroups/shared-backup-rg/"
            "providers/Microsoft.Storage/storageAccounts/sharedsa")
        plan = {
            "action": "reuse",
            "source": "configuration",
            "name": "sharedsa",
            "id": storage_account.id,
            "resource": storage_account,
            "resource_group_name": "shared-backup-rg",
            "container_name": "my-aks-my-rg",
        }
        storage_client = MagicMock()

        with patch(
                "azext_dataprotection.manual.aks.aks_helper."
                "get_mgmt_service_client",
                return_value=storage_client):
            result = _setup_storage_account(
                MagicMock(),
                SUB_ID,
                None,
                None,
                "shared-backup-rg",
                LOCATION,
                CLUSTER_NAME,
                CLUSTER_RG,
                None,
                storage_account_plan=plan,
            )

        self.assertIs(result[0], storage_account)
        storage_client.storage_accounts.list.assert_not_called()
        storage_client.storage_accounts.get_properties.assert_not_called()
        storage_client.storage_accounts.begin_create.assert_not_called()
        storage_client.blob_containers.create.assert_called_once_with(
            "shared-backup-rg",
            "sharedsa",
            "my-aks-my-rg",
            {},
        )

    def test_extension_install_uses_confirmed_storage_account_rg(self):
        from azext_dataprotection.manual.aks import aks_helper

        storage_account = MagicMock()
        storage_account.id = (
            f"/subscriptions/{SUB_ID}/resourceGroups/shared-storage-rg/"
            "providers/Microsoft.Storage/storageAccounts/sharedsa")
        storage_account_plan = {
            "action": "reuse",
            "source": "configuration",
            "name": "sharedsa",
            "id": storage_account.id,
            "resource": storage_account,
            "resource_group_name": "shared-storage-rg",
            "container_name": "my-aks-my-rg",
        }
        infrastructure_plan = {
            "storage_account": storage_account_plan,
            "existing_extension": None,
        }

        with patch.object(
                aks_helper, "_setup_storage_account",
                return_value=(
                    storage_account,
                    "sharedsa",
                    "my-aks-my-rg")), \
                patch.object(aks_helper, "_install_backup_extension") \
                as install_mock:
            result = aks_helper._setup_extension_and_storage(
                MagicMock(),
                SUB_ID,
                CLUSTER_RG,
                CLUSTER_NAME,
                None,
                None,
                "shared-backup-rg",
                LOCATION,
                None,
                yes=True,
                infrastructure_plan=infrastructure_plan,
            )

        self.assertIs(result, storage_account)
        install_mock.assert_called_once_with(
            unittest.mock.ANY,
            SUB_ID,
            CLUSTER_RG,
            CLUSTER_NAME,
            "sharedsa",
            "my-aks-my-rg",
            "shared-storage-rg",
            storage_account,
            yes=True,
        )

    def test_prompt_lists_exact_rg_and_storage_account_selection(self):
        from azext_dataprotection.manual.aks import aks_helper

        resource_group_id = (
            f"/subscriptions/{SUB_ID}/resourceGroups/shared-backup-rg")
        storage_account_id = (
            f"{resource_group_id}/providers/Microsoft.Storage/"
            "storageAccounts/sharedsa")
        infrastructure_plan = {
            "resource_group": {
                "action": "reuse",
                "source": f"tag {AKS_BACKUP_TAG_KEY}={LOCATION}",
                "name": "shared-backup-rg",
                "id": resource_group_id,
            },
            "storage_account": {
                "action": "reuse",
                "source": f"tag {AKS_BACKUP_TAG_KEY}={LOCATION}",
                "name": "sharedsa",
                "id": storage_account_id,
                "resource_group_name": "shared-backup-rg",
                "container_name": "my-aks-my-rg",
            },
            "existing_extension": None,
        }

        with patch.object(aks_helper.logger, "warning") as warning_mock, \
                patch.object(aks_helper, "prompt_y_n", return_value=True) \
                as prompt_mock:
            result = aks_helper._show_plan_and_confirm(
                SUB_ID,
                CLUSTER_NAME,
                "Week",
                LOCATION,
                infrastructure_plan,
                yes=False,
            )

        self.assertTrue(result)
        warning_mock.assert_any_call(
            "  Backup resource group: %s %s",
            "REUSE",
            resource_group_id)
        warning_mock.assert_any_call(
            "  Storage account: %s %s",
            "REUSE",
            storage_account_id)
        warning_mock.assert_any_call(
            "    Blob container: %s", "my-aks-my-rg")
        prompt_mock.assert_called_once_with(
            "Proceed with the selected or planned resource group and storage "
            "account?",
            default='y')

    def test_yes_logs_plan_without_interactive_prompt(self):
        from azext_dataprotection.manual.aks import aks_helper

        infrastructure_plan = {
            "resource_group": {
                "action": "create",
                "source": "generated name",
                "name": "AKSAzureBackup_eastus",
                "id": (
                    f"/subscriptions/{SUB_ID}/resourceGroups/"
                    "AKSAzureBackup_eastus"),
            },
            "storage_account": {
                "action": "create",
                "source": "generated name",
                "name": "aksbkpeastus123456",
                "id": (
                    f"/subscriptions/{SUB_ID}/resourceGroups/"
                    "AKSAzureBackup_eastus/providers/Microsoft.Storage/"
                    "storageAccounts/aksbkpeastus123456"),
                "resource_group_name": "AKSAzureBackup_eastus",
                "container_name": "my-aks-my-rg",
            },
            "existing_extension": None,
        }

        with patch.object(aks_helper, "prompt_y_n") as prompt_mock:
            result = aks_helper._show_plan_and_confirm(
                SUB_ID,
                CLUSTER_NAME,
                "Week",
                LOCATION,
                infrastructure_plan,
                yes=True,
            )

        self.assertTrue(result)
        prompt_mock.assert_not_called()


# ---------------------------------------------------------------------------
# _check_existing_backup_instance
# ---------------------------------------------------------------------------
class TestCheckExistingBackupInstance(unittest.TestCase):
    """Tests for _check_existing_backup_instance extension routing check."""

    def test_no_backup_instance_returns_none(self):
        """Empty list means no existing BI — should return None."""
        client = MagicMock()
        response = MagicMock()
        response.value = []
        response.additional_properties = {"value": []}
        client.resources.get_by_id.return_value = response
        self.assertIsNone(_check_existing_backup_instance(client, CLUSTER_ID, CLUSTER_NAME))

    def test_existing_backup_instance_raises(self):
        """Existing BI should raise InvalidArgumentValueError."""
        client = MagicMock()
        vault_bi_id = (
            f"/subscriptions/{SUB_ID}/resourceGroups/rg"
            f"/providers/Microsoft.DataProtection/backupVaults/vault1"
            f"/backupInstances/bi-12345"
        )
        response = MagicMock()
        response.value = [{"id": vault_bi_id, "name": "bi-12345", "properties": {"currentProtectionState": "ProtectionConfigured"}}]
        client.resources.get_by_id.return_value = response
        with self.assertRaises(InvalidArgumentValueError):
            _check_existing_backup_instance(client, CLUSTER_ID, CLUSTER_NAME)

    def test_404_returns_none(self):
        """404 from ARM means no backup instances — should return None."""
        client = MagicMock()
        client.resources.get_by_id.side_effect = Exception("Resource not found (404)")
        self.assertIsNone(_check_existing_backup_instance(client, CLUSTER_ID, CLUSTER_NAME))


# ---------------------------------------------------------------------------
# _find_existing_backup_vault
# ---------------------------------------------------------------------------
class TestFindExistingBackupVault(unittest.TestCase):
    """Tests for tag-based backup vault discovery, scoped to a resource group."""

    @patch("azext_dataprotection.aaz.latest.dataprotection.backup_vault.List")
    def test_finds_matching_vault_in_subscription(self, mock_list_cls):
        vault = {"name": "aksbkp-eastus", "tags": {AKS_BACKUP_TAG_KEY: "eastus"}}
        mock_list_cls.return_value = MagicMock(return_value=[vault])
        from azext_dataprotection.manual.aks.aks_helper import _find_existing_backup_vault
        result = _find_existing_backup_vault(MagicMock(), SUB_ID, "eastus")
        self.assertEqual(result["name"], "aksbkp-eastus")

    @patch("azext_dataprotection.aaz.latest.dataprotection.backup_vault.List")
    def test_returns_none_when_no_tag_match(self, mock_list_cls):
        vault = {"name": "other-vault", "tags": {"env": "prod"}}
        mock_list_cls.return_value = MagicMock(return_value=[vault])
        from azext_dataprotection.manual.aks.aks_helper import _find_existing_backup_vault
        result = _find_existing_backup_vault(MagicMock(), SUB_ID, "eastus")
        self.assertIsNone(result)

    @patch("azext_dataprotection.aaz.latest.dataprotection.backup_vault.List")
    def test_returns_none_on_exception(self, mock_list_cls):
        mock_list_cls.return_value = MagicMock(side_effect=Exception("API error"))
        from azext_dataprotection.manual.aks.aks_helper import _find_existing_backup_vault
        result = _find_existing_backup_vault(MagicMock(), SUB_ID, "eastus", "my-backup-rg")
        self.assertIsNone(result)

    @patch("azext_dataprotection.aaz.latest.dataprotection.backup_vault.List")
    def test_scopes_list_call_to_explicit_backup_resource_group(self, mock_list_cls):
        """Passing backup_resource_group_name must be forwarded to the AAZ
        List command as ``resource_group`` so discovery never crosses into
        another run's/parallel test's resource group and vault."""
        list_instance = MagicMock(return_value=[])
        mock_list_cls.return_value = list_instance
        from azext_dataprotection.manual.aks.aks_helper import _find_existing_backup_vault
        _find_existing_backup_vault(MagicMock(), SUB_ID, "eastus", "my-backup-rg")
        _, kwargs = list_instance.call_args
        command_args = kwargs.get("command_args") or list_instance.call_args[0][0]
        self.assertEqual(command_args.get("resource_group"), "my-backup-rg")
        self.assertEqual(command_args.get("subscription"), SUB_ID)

    @patch("azext_dataprotection.aaz.latest.dataprotection.backup_vault.List")
    def test_omits_resource_group_when_not_provided(self, mock_list_cls):
        list_instance = MagicMock(return_value=[])
        mock_list_cls.return_value = list_instance
        from azext_dataprotection.manual.aks.aks_helper import _find_existing_backup_vault
        _find_existing_backup_vault(MagicMock(), SUB_ID, "eastus")
        _, kwargs = list_instance.call_args
        command_args = kwargs.get("command_args") or list_instance.call_args[0][0]
        self.assertNotIn("resource_group", command_args)


# ---------------------------------------------------------------------------
# _wait_for_backup_vault_ready
# ---------------------------------------------------------------------------
class TestWaitForBackupVaultReady(unittest.TestCase):
    """Tests for bounded polling of a newly-created vault's provisioning state."""

    @patch("time.sleep", return_value=None)
    @patch("azext_dataprotection.aaz.latest.dataprotection.backup_vault.Show")
    def test_returns_immediately_when_succeeded(self, mock_show_cls, _mock_sleep):
        vault = {"name": "v1", "properties": {"provisioningState": "Succeeded"}}
        mock_show_cls.return_value = MagicMock(return_value=vault)
        from azext_dataprotection.manual.aks.aks_helper import _wait_for_backup_vault_ready
        result = _wait_for_backup_vault_ready(MagicMock(), "v1", "rg", SUB_ID, retries=5, interval_seconds=0)
        self.assertEqual(result["properties"]["provisioningState"], "Succeeded")
        mock_show_cls.return_value.assert_called_once()

    @patch("time.sleep", return_value=None)
    @patch("azext_dataprotection.aaz.latest.dataprotection.backup_vault.Show")
    def test_retries_until_terminal_state(self, mock_show_cls, _mock_sleep):
        show_instance = MagicMock(side_effect=[
            {"name": "v1", "properties": {"provisioningState": "Updating"}},
            {"name": "v1", "properties": {"provisioningState": "Succeeded"}},
        ])
        mock_show_cls.return_value = show_instance
        from azext_dataprotection.manual.aks.aks_helper import _wait_for_backup_vault_ready
        result = _wait_for_backup_vault_ready(MagicMock(), "v1", "rg", SUB_ID, retries=5, interval_seconds=0)
        self.assertEqual(result["properties"]["provisioningState"], "Succeeded")
        self.assertEqual(show_instance.call_count, 2)

    @patch("time.sleep", return_value=None)
    @patch("azext_dataprotection.aaz.latest.dataprotection.backup_vault.Show")
    def test_raises_on_failed_terminal_state(self, mock_show_cls, _mock_sleep):
        mock_show_cls.return_value = MagicMock(
            return_value={"name": "v1", "properties": {"provisioningState": "Failed"}})
        from azext_dataprotection.manual.aks.aks_helper import _wait_for_backup_vault_ready
        with self.assertRaises(InvalidArgumentValueError):
            _wait_for_backup_vault_ready(MagicMock(), "v1", "rg", SUB_ID, retries=3, interval_seconds=0)

    @patch("time.sleep", return_value=None)
    @patch("azext_dataprotection.aaz.latest.dataprotection.backup_vault.Show")
    def test_gives_up_after_bounded_retries(self, mock_show_cls, _mock_sleep):
        mock_show_cls.return_value = MagicMock(
            return_value={"name": "v1", "properties": {"provisioningState": "Updating"}})
        from azext_dataprotection.manual.aks.aks_helper import _wait_for_backup_vault_ready
        result = _wait_for_backup_vault_ready(MagicMock(), "v1", "rg", SUB_ID, retries=3, interval_seconds=0)
        self.assertEqual(result["properties"]["provisioningState"], "Updating")
        self.assertEqual(mock_show_cls.return_value.call_count, 3)


if __name__ == "__main__":
    unittest.main()
