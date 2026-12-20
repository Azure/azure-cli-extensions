# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import unittest
from unittest import mock

from azure.cli.core.aaz._command_ctx import AAZCommandCtx

from azext_dataprotection.manual.aaz_operations.backup_vault import Create as BackupVaultCreate


class BackupVaultSoftDeleteUnitTest(unittest.TestCase):
    """Verify soft-delete default, passthrough behavior, and undelete body stripping."""

    @staticmethod
    def _build_create_operation(extra_args=None):
        schema = BackupVaultCreate.get_arguments_schema()
        cmd = BackupVaultCreate.__new__(BackupVaultCreate)
        cmd.cli_ctx = mock.MagicMock()
        cmd_args = {
            "resource_group": "test-rg",
            "vault_name": "test-vault",
            "location": "eastus",
            "storage_setting": [{"datastore_type": "VaultStore", "type": "LocallyRedundant"}],
            "soft_delete_state": schema.soft_delete_state.to_cmd_arg("soft_delete_state").type.settings["default"],
            "retention_duration_in_days": schema.retention_duration_in_days.to_cmd_arg(
                "retention_duration_in_days"
            ).type.settings["default"],
            "cost_management_granularity": schema.cost_management_granularity.to_cmd_arg(
                "cost_management_granularity"
            ).type.settings["default"],
        }
        if extra_args:
            cmd_args.update(extra_args)

        with mock.patch("azure.cli.core.aaz._command_ctx.Profile") as mock_profile:
            mock_profile.return_value = mock.MagicMock()
            cmd.ctx = AAZCommandCtx(cmd.cli_ctx, schema, cmd_args)
        cmd.ctx.get_http_client = mock.MagicMock()
        return cmd

    def test_soft_delete_state_defaults_to_always_on(self):
        cmd = self._build_create_operation()
        cmd.pre_operations()
        body = cmd.BackupVaultsCreateOrUpdate(ctx=cmd.ctx).content
        self.assertEqual(body["properties"]["securitySettings"]["softDeleteSettings"]["state"], "AlwaysOn")

    def test_explicit_soft_delete_state_passes_through_without_override(self):
        for state in ("On", "Off", "AlwaysOn"):
            with self.subTest(state=state):
                cmd = self._build_create_operation({"soft_delete_state": state})
                with mock.patch("azext_dataprotection.manual.aaz_operations.backup_vault.logger") as mock_logger:
                    cmd.pre_operations()
                    mock_logger.warning.assert_called()
                body = cmd.BackupVaultsCreateOrUpdate(ctx=cmd.ctx).content
                self.assertEqual(body["properties"]["securitySettings"]["softDeleteSettings"]["state"], state)

    def test_undelete_sets_header_and_strips_properties(self):
        deleted_vault_id = "11111111-2222-3333-4444-555555555555"
        cmd = self._build_create_operation({
            "storage_setting": [],
            "x_ms_deleted_vault_id": deleted_vault_id,
        })
        cmd.pre_operations()
        op = cmd.BackupVaultsCreateOrUpdate(ctx=cmd.ctx)
        self.assertEqual(op.header_parameters["x-ms-deleted-vault-id"], deleted_vault_id)
        self.assertNotIn("properties", op.content)


if __name__ == "__main__":
    unittest.main()
