# --------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for
# license information.
# --------------------------------------------------------------------------
# pylint: disable=line-too-long
"""Non-live tests for PostgreSQL Flexible Server backup configuration (backupSolutionType, API 2026-07-01)."""

import unittest
from unittest.mock import patch

from azure.cli.testsdk import ScenarioTest

SERVER_ID = ('/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/pgflex-rg'
             '/providers/Microsoft.DBforPostgreSQL/flexibleServers/pgflexserver')
POLICY_ID = ('/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/pgflex-rg'
             '/providers/Microsoft.DataProtection/backupVaults/pgflexvault/backupPolicies/pgflexpolicy')
PGFLEX_PARAMS = 'PostgreSqlFlexibleServerBackupDatasourceParameters'


class PGFlexBackupConfigTest(ScenarioTest):

    def test_dataprotection_pgflex_backupconfig_physical(self):
        self.cmd('az dataprotection backup-instance initialize-backupconfig '
                 '--datasource-type AzureDatabaseForPostgreSQLFlexibleServer '
                 '--backup-solution-type PhysicalBackup',
                 checks=[
                     self.check('object_type', PGFLEX_PARAMS),
                     self.check('backup_solution_type', 'PhysicalBackup'),
                 ])

    def test_dataprotection_pgflex_backupconfig_logical(self):
        self.cmd('az dataprotection backup-instance initialize-backupconfig '
                 '--datasource-type AzureDatabaseForPostgreSQLFlexibleServer '
                 '--backup-solution-type LogicalBackup',
                 checks=[
                     self.check('object_type', PGFLEX_PARAMS),
                     self.check('backup_solution_type', 'LogicalBackup'),
                 ])

    def test_dataprotection_pgflex_backupconfig_requires_backup_solution_type(self):
        from azure.cli.core.azclierror import RequiredArgumentMissingError
        with self.assertRaises(RequiredArgumentMissingError):
            self.cmd('az dataprotection backup-instance initialize-backupconfig '
                     '--datasource-type AzureDatabaseForPostgreSQLFlexibleServer')

    def test_dataprotection_pgflex_backupconfig_rejects_foreign_parameters(self):
        from azure.cli.core.azclierror import InvalidArgumentValueError
        with self.assertRaises(InvalidArgumentValueError):
            self.cmd('az dataprotection backup-instance initialize-backupconfig '
                     '--datasource-type AzureDatabaseForPostgreSQLFlexibleServer '
                     '--backup-solution-type PhysicalBackup --resource-selectors vol1')

    def test_dataprotection_backup_solution_type_rejected_for_other_datasources(self):
        from azure.cli.core.azclierror import InvalidArgumentValueError
        with self.assertRaises(InvalidArgumentValueError):
            self.cmd('az dataprotection backup-instance initialize-backupconfig '
                     '--datasource-type AzureElasticSAN --resource-selectors vol1 '
                     '--backup-solution-type PhysicalBackup')

    def test_dataprotection_pgflex_backup_instance_initialize_with_backup_config(self):
        self.kwargs.update({'serverId': SERVER_ID, 'policyId': POLICY_ID})
        backup_config = self.cmd(
            'az dataprotection backup-instance initialize-backupconfig '
            '--datasource-type AzureDatabaseForPostgreSQLFlexibleServer --backup-solution-type PhysicalBackup'
        ).get_output_in_json()
        self.kwargs['backupConfig'] = backup_config

        backup_instance = self.cmd(
            'az dataprotection backup-instance initialize '
            '--datasource-type AzureDatabaseForPostgreSQLFlexibleServer -l centralus '
            '--policy-id "{policyId}" --datasource-id "{serverId}" --backup-configuration "{backupConfig}"'
        ).get_output_in_json()

        properties = backup_instance['properties']
        self.assertEqual(properties['data_source_info']['datasource_type'], 'Microsoft.DBforPostgreSQL/flexibleServers')
        self.assertEqual(properties['data_source_info']['resource_id'], SERVER_ID)
        backup_params = properties['policy_info']['policy_parameters']['backup_datasource_parameters_list']
        self.assertEqual(backup_params, [{'object_type': PGFLEX_PARAMS, 'backup_solution_type': 'PhysicalBackup'}])

    def test_dataprotection_pgflex_backup_instance_initialize_without_backup_config(self):
        self.kwargs.update({'serverId': SERVER_ID, 'policyId': POLICY_ID})
        backup_instance = self.cmd(
            'az dataprotection backup-instance initialize '
            '--datasource-type AzureDatabaseForPostgreSQLFlexibleServer -l centralus '
            '--policy-id "{policyId}" --datasource-id "{serverId}"'
        ).get_output_in_json()

        self.assertIsNone(backup_instance['properties']['policy_info']['policy_parameters'])

    def test_dataprotection_pgflex_create_sends_backup_solution_type(self):
        from azure.cli.core.aaz._command_ctx import AAZCommandCtx
        from azure.core.polling import NoPolling
        from azext_dataprotection.manual.aaz_operations.backup_instance import ValidateAndCreate
        self.kwargs.update({
            'serverId': SERVER_ID,
            'policyId': POLICY_ID,
            'backupConfig': {'object_type': PGFLEX_PARAMS, 'backup_solution_type': 'PhysicalBackup'},
        })
        self.kwargs['backupInstance'] = self.cmd(
            'az dataprotection backup-instance initialize '
            '--datasource-type AzureDatabaseForPostgreSQLFlexibleServer -l centralus '
            '--policy-id "{policyId}" --datasource-id "{serverId}" --backup-configuration "{backupConfig}"'
        ).get_output_in_json()
        requests = []

        def capture_request(operation):
            requests.append((operation.query_parameters, operation.content))
            polling = NoPolling()
            polling.initialize(None, None, lambda _: None)
            return polling

        with patch.object(AAZCommandCtx, 'get_http_client', return_value=None), \
                patch.object(ValidateAndCreate.BackupInstancesValidateForBackup, '__call__', capture_request), \
                patch.object(ValidateAndCreate.BackupInstancesCreateOrUpdate, '__call__', capture_request):
            self.cmd('az dataprotection backup-instance create -g pgflex-rg --vault-name pgflexvault '
                     '--backup-instance "{backupInstance}"')

        self.assertEqual(len(requests), 2)
        for (query, body), field in zip(requests, ('backupInstance', 'properties')):
            self.assertEqual(query['api-version'], '2026-07-01')
            params = body[field]['policyInfo']['policyParameters']['backupDatasourceParametersList']
            self.assertEqual(params, [{'objectType': PGFLEX_PARAMS, 'backupSolutionType': 'PhysicalBackup'}])

    def test_dataprotection_pgflex_backup_instance_initialize_rejects_foreign_backup_config(self):
        from azure.cli.core.azclierror import InvalidArgumentValueError
        self.kwargs.update({
            'serverId': SERVER_ID,
            'policyId': POLICY_ID,
            'backupConfig': "{'object_type': 'GenericBackupDatasourceParameters', 'resource_selectors': ['vol1']}",
        })
        with self.assertRaises(InvalidArgumentValueError):
            self.cmd('az dataprotection backup-instance initialize '
                     '--datasource-type AzureDatabaseForPostgreSQLFlexibleServer -l centralus '
                     '--policy-id "{policyId}" --datasource-id "{serverId}" --backup-configuration "{backupConfig}"')


class PGFlexBackupInstanceSchemaTest(unittest.TestCase):
    """The create/update/validate commands serialize the request through the AAZ response schema, so the
    discriminated PostgreSQL Flexible Server parameters must survive that round trip."""

    def _serialize(self, schema, data):
        from azure.cli.core.aaz._field_value import AAZObject
        return AAZObject(schema, data=schema.process_data(data)).to_serialized_data()

    def test_backup_instance_schemas_keep_backup_solution_type(self):
        from azext_dataprotection.aaz.latest.dataprotection.backup_instance import Create, Show, Update
        backup_instance = {
            'properties': {
                'object_type': 'BackupInstance',
                'policy_info': {
                    'policy_id': POLICY_ID,
                    'policy_parameters': {
                        'backup_datasource_parameters_list': [
                            {'object_type': PGFLEX_PARAMS, 'backup_solution_type': 'PhysicalBackup'}
                        ]
                    }
                }
            }
        }
        schemas = {
            'create': Create.BackupInstancesCreateOrUpdate._build_schema_on_200_201(),
            'update': Update.BackupInstancesCreateOrUpdate._build_schema_on_200_201(),
            'show': Show.BackupInstancesGet._build_schema_on_200(),
        }
        for name, schema in schemas.items():
            with self.subTest(schema=name):
                serialized = self._serialize(schema, backup_instance)
                params = serialized['properties']['policyInfo']['policyParameters']['backupDatasourceParametersList']
                self.assertEqual(params, [{'objectType': PGFLEX_PARAMS, 'backupSolutionType': 'PhysicalBackup'}])


if __name__ == '__main__':
    unittest.main()
