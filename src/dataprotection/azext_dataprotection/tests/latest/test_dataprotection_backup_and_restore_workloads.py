# --------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for
# license information.
# --------------------------------------------------------------------------
# pylint: disable=line-too-long
# pylint: disable=unused-import

import time
import unittest
from azure.cli.testsdk import ScenarioTest, live_only
from azure.cli.testsdk.scenario_tests import AllowLargeResponse
from datetime import datetime
from ..utils import track_job_to_completion, wait_for_job_exclusivity_on_datasource


def backup_instance_validate_create(test, reuse_existing=False):
    if reuse_existing:
        backup_instance = test.cmd(
            'az dataprotection backup-instance show -g "{rg}" --vault-name "{vaultName}" '
            '--backup-instance-name "{backupInstanceName}"',
            checks=[test.check('properties.protectionStatus.status', "ProtectionConfigured")]
        ).get_output_in_json()
        test.kwargs.update({
            'backupInstanceId': backup_instance['id']
        })
        return

    # Adding backup-instance delete as the cleanup command, will always run even if test fails.
    test.addCleanup(test.cmd, 'az dataprotection backup-instance delete -g "{rg}" --vault-name "{vaultName}" --backup-instance-name "{backupInstanceName}" --yes --no-wait')

    # Ensure backup-instance deletion from prev run. If instance is already deleted, it will return instantly.
    test.cmd('az dataprotection backup-instance delete -g "{rg}" --vault-name "{vaultName}" --backup-instance-name "{backupInstanceName}" --yes')

    test.cmd('az dataprotection backup-instance validate-for-backup -g "{rg}" --vault-name "{vaultName}" --backup-instance "{backupInstance}"', checks=[
        test.check('objectType', 'OperationJobExtendedInfo')
    ])
    backup_instance = test.cmd('az dataprotection backup-instance create -g "{rg}" --vault-name "{vaultName}" --backup-instance "{backupInstance}"', checks=[
        test.check('properties.provisioningState', "Succeeded")
    ]).get_output_in_json()
    test.kwargs.update({
        'backupInstanceId': backup_instance['id']
    })

    test.cmd('az dataprotection backup-instance list -g "{rg}" --vault-name "{vaultName}"', checks=[
        test.exists("[?name == '{backupInstanceName}']")
    ])
    test.cmd('az dataprotection backup-instance show --ids "{backupInstanceId}"', checks=[
        test.check('name', "{backupInstanceName}")
    ])

    # Waiting for backup-instance configuration to complete. Adjust timeout if this fails for no other reason.
    test.cmd('az dataprotection backup-instance wait -g "{rg}" --vault-name "{vaultName}" --backup-instance-name "{backupInstanceName}" --timeout 120 '
             '--custom "properties.protectionStatus.status==\'ProtectionConfigured\'"')


class BackupAndRestoreScenarioTest(ScenarioTest):

    # Uses a persistent vault and DS
    @AllowLargeResponse()
    @unittest.skip("Resource setup issue with PGFlex Single Server. Scenarios covered in Cross Region Restore tests.")
    def test_dataprotection_backup_and_restore_oss(test):
        test.kwargs.update({
            'location': 'centraluseuap',
            'rg': 'clitest-dpp-rg',
            'vaultName': 'clitest-bkp-vault-donotdelete',
            'restoreLocation': 'centraluseuap',
            'dataSourceType': 'AzureDatabaseForPostgreSQL',
            'sourceDataStore': 'VaultStore',
            'secretStoreType': 'AzureKeyVault',
            'permissionsScope': 'ResourceGroup',
            'operation': 'Backup',
            'ossRg': "oss-clitest-rg",
            'ossServer': 'oss-clitest-server',
            'ossDb': 'postgres',
            'ossDbId': '/subscriptions/38304e13-357e-405e-9e9a-220351dcce8c/resourceGroups/oss-clitest-rg/providers/Microsoft.DBforPostgreSQL/servers/oss-clitest-server/databases/postgres',
            'policyId': '/subscriptions/38304e13-357e-405e-9e9a-220351dcce8c/resourceGroups/clitest-dpp-rg/providers/Microsoft.DataProtection/backupVaults/clitest-bkp-vault-donotdelete/backupPolicies/osspolicy',
            'secretStoreUri': 'https://oss-clitest-keyvault.vault.azure.net/secrets/oss-clitest-secret',
            'keyVaultId': '/subscriptions/38304e13-357e-405e-9e9a-220351dcce8c/resourceGroups/oss-clitest-rg/providers/Microsoft.KeyVault/vaults/oss-clitest-keyvault',
            'policyRuleName': 'BackupWeekly',
            "targetBlobContainerUrl": "https://ossclitestsa.blob.core.windows.net/oss-clitest-blob-container",
        })
        backup_instance_guid = "faec6818-0720-11ec-bd1b-c8f750f92764"
        backup_instance_json = test.cmd('az dataprotection backup-instance initialize --datasource-type "{dataSourceType}" '
                                        '-l "{location}" --policy-id "{policyId}" --datasource-id "{ossDbId}" --secret-store-type "{secretStoreType}" --secret-store-uri "{secretStoreUri}"').get_output_in_json()
        backup_instance_json["backup_instance_name"] = test.kwargs['ossServer'] + "-" + test.kwargs['ossDb'] + "-" + backup_instance_guid
        test.kwargs.update({
            "backupInstance": backup_instance_json,
            "backupInstanceName": backup_instance_json["backup_instance_name"]
        })

        # Uncomment if validate-for-backup fails due to permission error. Only uncomment when running live.
        test.cmd('az dataprotection backup-instance update-msi-permissions '
                 '-g "{rg}" '
                 '--vault-name "{vaultName}" '
                 '--backup-instance "{backupInstance}" '
                 '--datasource-type "{dataSourceType}" '
                 '--permissions-scope "{permissionsScope}" '
                 '--operation "{operation}" '
                 '--keyvault-id "{keyVaultId}" --yes')

        backup_instance_validate_create(test)

        # Uncomment if test runs into parallelization errors
        # wait_for_job_exclusivity_on_datasource(test)

        # Trigger ad-hoc backup and track to completion
        adhoc_backup_response = test.cmd('az dataprotection backup-instance adhoc-backup '
                                         '-n {backupInstanceName} -g {rg} --vault-name {vaultName} --rule-name "{policyRuleName}"').get_output_in_json()
        test.kwargs.update({"jobId": adhoc_backup_response["jobId"]})
        track_job_to_completion(test)

        recovery_point = test.cmd('az dataprotection recovery-point list --backup-instance-name "{backupInstanceName}" -g "{rg}" --vault-name "{vaultName}"', checks=[
            test.greater_than('length([])', 0)
        ]).get_output_in_json()
        test.kwargs.update({
            'recoveryPointId': recovery_point[0]['name']
        })

        timestring = datetime.now().strftime("%d%m%Y_%H%M%S")
        test.kwargs.update({
            "targetOssDbId": test.kwargs["ossDbId"] + "_restore_" + timestring
        })

        restore_request = test.cmd('az dataprotection backup-instance restore initialize-for-data-recovery '
                                   '--datasource-type "{dataSourceType}" --restore-location "{restoreLocation}" --source-datastore "{sourceDataStore}" '
                                   '--recovery-point-id "{recoveryPointId}" --target-resource-id "{targetOssDbId}" '
                                   '--secret-store-type "{secretStoreType}" --secret-store-uri "{secretStoreUri}"').get_output_in_json()
        test.kwargs.update({"restoreRequest": restore_request})

        test.cmd('az dataprotection backup-instance validate-for-restore -g "{rg}" --vault-name "{vaultName}" -n "{backupInstanceName}" --restore-request-object "{restoreRequest}"')

        # Ensure no other jobs running on datasource. Required to avoid operation clashes. Requries dataSourceId kwarg to run.
        wait_for_job_exclusivity_on_datasource(test)

        restore_trigger_json = test.cmd('az dataprotection backup-instance restore trigger -g "{rg}" --vault-name "{vaultName}" '
                                        '-n "{backupInstanceName}" --restore-request-object "{restoreRequest}"').get_output_in_json()
        test.kwargs.update({"jobId": restore_trigger_json["jobId"]})

        test.cmd('az dataprotection job show --ids "{jobId}"', checks=[
            test.exists('properties.extendedInfo.recoveryDestination')
        ])

        track_job_to_completion(test)

        timestring = datetime.now().strftime("%d%m%Y_%H%M%S")
        test.kwargs.update({
            "targetFile": "postgres_restore_" + timestring
        })

        restore_request = test.cmd('az dataprotection backup-instance restore initialize-for-data-recovery-as-files '
                                   '--datasource-type "{dataSourceType}" --restore-location "{restoreLocation}" --source-datastore "{sourceDataStore}" '
                                   '--recovery-point-id "{recoveryPointId}" --target-blob-container-url "{targetBlobContainerUrl}" --target-file-name "{targetFile}"').get_output_in_json()
        test.kwargs.update({"restoreRequest": restore_request})

        test.cmd('az dataprotection backup-instance validate-for-restore -g "{rg}" --vault-name "{vaultName}" -n "{backupInstanceName}" --restore-request-object "{restoreRequest}"')

        # Ensure no other jobs running on datasource. Required to avoid operation clashes. Requries dataSourceId kwarg to run.
        wait_for_job_exclusivity_on_datasource(test)

        restore_trigger_json = test.cmd('az dataprotection backup-instance restore trigger -g "{rg}" --vault-name "{vaultName}" '
                                        '-n "{backupInstanceName}" --restore-request-object "{restoreRequest}"').get_output_in_json()
        test.kwargs.update({"jobId": restore_trigger_json["jobId"]})

        test.cmd('az dataprotection job show --ids "{jobId}"', checks=[
            test.exists('properties.extendedInfo.recoveryDestination')
        ])

        track_job_to_completion(test)

    # Uses a persistent vault and DS
    @unittest.skip("Temporary skip to allow ADLS PR through")
    @AllowLargeResponse()
    def test_dataprotection_backup_and_restore_aks(test):
        test.kwargs.update({
            'location': 'eastus2euap',
            'restoreLocation': 'eastus2euap',
            'rg': 'clitest-dpp-rg',
            'rgId': '/subscriptions/38304e13-357e-405e-9e9a-220351dcce8c/resourceGroups/oss-clitest-rg',
            'vaultName': "clitest-bkp-vault-aks-donotdelete",
            'policyId': '/subscriptions/38304e13-357e-405e-9e9a-220351dcce8c/resourceGroups/clitest-dpp-rg/providers/Microsoft.DataProtection/backupVaults/clitest-bkp-vault-aks-donotdelete/backupPolicies/akspolicy',
            'dataSourceType': 'AzureKubernetesService',
            'sourceDataStore': 'OperationalStore',
            'aksClusterName': 'clitest-cluster1-donotdelete',
            'aksClusterId': '/subscriptions/38304e13-357e-405e-9e9a-220351dcce8c/resourceGroups/oss-clitest-rg/providers/Microsoft.ContainerService/managedClusters/clitest-cluster1-donotdelete',
            'friendlyName': "clitest-friendly-aks",
            'permissionsScope': "ResourceGroup",
            'policyRuleName': 'BackupHourly',
        })
        backup_instance_guid = "faec6818-0720-11ec-bd1b-c8f750f92764"
        backup_config_json = test.cmd('az dataprotection backup-instance initialize-backupconfig --datasource-type AzureKubernetesService', checks=[
            test.check('include_cluster_scope_resources', True),
            test.check('snapshot_volumes', True)
        ]).get_output_in_json()
        test.kwargs.update({
            "backupConfig": backup_config_json
        })
        backup_instance_json = test.cmd('az dataprotection backup-instance initialize '
                                        '--datasource-id "{aksClusterId}" '
                                        '--datasource-location "{location}" '
                                        '--datasource-type "{dataSourceType}" '
                                        '--policy-id "{policyId}" '
                                        '--backup-configuration "{backupConfig}" '
                                        '--friendly-name "{friendlyName}" '
                                        '--snapshot-resource-group-name "{rg}"').get_output_in_json()
        test.kwargs.update({
            "backupInstance": backup_instance_json,
        })
        backup_instance_json["backup_instance_name"] = test.kwargs['aksClusterName'] + "-" + test.kwargs['aksClusterName'] + "-" + backup_instance_guid
        test.kwargs.update({
            "backupInstance": backup_instance_json,
            "backupInstanceName": backup_instance_json["backup_instance_name"]
        })

        # Uncomment if validate-for-backup fails due to permission error. Only uncomment when running live.
        # test.cmd('az dataprotection backup-instance update-msi-permissions '
        #          '-g "{rg}" --vault-name "{vaultName}" '
        #          '--datasource-type "{dataSourceType}" '
        #          '--operation "Backup" '
        #          '--permissions-scope "{permissionsScope}" '
        #          '--backup-instance "{backupInstance}" --yes')

        backup_instance_validate_create(test)

        # Uncomment if test runs into parallelization errors
        # wait_for_job_exclusivity_on_datasource(test)

        # Trigger ad-hoc backup and track to completion
        adhoc_backup_response = test.cmd('az dataprotection backup-instance adhoc-backup '
                                         '-n {backupInstanceName} -g {rg} --vault-name {vaultName} --rule-name "{policyRuleName}"').get_output_in_json()
        test.kwargs.update({"jobId": adhoc_backup_response["jobId"]})
        track_job_to_completion(test)

        recovery_point = test.cmd('az dataprotection recovery-point list --backup-instance-name "{backupInstanceName}" -g "{rg}" --vault-name "{vaultName}"', checks=[
            test.greater_than('length([])', 0)
        ]).get_output_in_json()
        test.kwargs.update({
            'recoveryPointId': recovery_point[0]['name']
        })

        restore_config_json = test.cmd('az dataprotection backup-instance initialize-restoreconfig --datasource-type "{dataSourceType}"', checks=[
            test.check("persistent_volume_restore_mode", "RestoreWithVolumeData"),
            test.check("conflict_policy", "Skip"),
            test.check("include_cluster_scope_resources", True)
        ]).get_output_in_json()
        test.kwargs.update({
            "restoreConfig": restore_config_json
        })

        restore_request = test.cmd('az dataprotection backup-instance restore initialize-for-item-recovery'
                                   ' --datasource-type "{dataSourceType}" '
                                   '--restore-location "{restoreLocation}" '
                                   '--source-datastore "{sourceDataStore}" '
                                   '--recovery-point-id "{recoveryPointId}" '
                                   '--backup-instance-id "{backupInstanceId}" '
                                   '--restore-configuration "{restoreConfig}"').get_output_in_json()
        test.kwargs.update({"restoreRequest": restore_request})

        # Uncomment if validate-for-restore fails due to permission error. Only uncomment when running live.
        # test.cmd('az dataprotection backup-instance update-msi-permissions '
        #          '-g "{rg}" --vault-name "{vaultName}" '
        #          '--datasource-type "{dataSourceType}" '
        #          '--operation "Restore" '
        #          '--permissions-scope "{permissionsScope}" '
        #          '--restore-request-object "{restoreRequest}" '
        #          '--snapshot-resource-group-id "{rgId}" --yes')

        test.cmd('az dataprotection backup-instance validate-for-restore -g "{rg}" --vault-name "{vaultName}" -n "{backupInstanceName}" --restore-request-object "{restoreRequest}"')

        # Ensure no other jobs running on datasource. Required to avoid operation clashes. Requries dataSourceId kwarg to run.
        wait_for_job_exclusivity_on_datasource(test)

        restore_trigger_json = test.cmd('az dataprotection backup-instance restore trigger -g "{rg}" --vault-name "{vaultName}" '
                                        '-n "{backupInstanceName}" --restore-request-object "{restoreRequest}"').get_output_in_json()
        test.kwargs.update({"jobId": restore_trigger_json["jobId"]})

        test.cmd('az dataprotection job show --ids "{jobId}"', checks=[
            test.exists('properties.extendedInfo.recoveryDestination')
        ])

        track_job_to_completion(test)

    # Uses a persistent vault and DS
    @unittest.skip("Temporary skip to allow AKS hotfix through")
    @AllowLargeResponse()
    def test_dataprotection_backup_and_restore_pgflex(test):
        test.kwargs.update({
            'location': 'eastus2euap',
            'rg': 'clitest-dpp-ecy-rg',
            'vaultName': 'clitest-bkp-vault-ecy-donotdelete',
            'restoreLocation': 'eastus2euap',
            'dataSourceType': 'AzureDatabaseForPostgreSQLFlexibleServer',
            'sourceDataStore': 'VaultStore',
            'permissionsScope': 'ResourceGroup',
            'operation': 'Backup',
            'restoreOperation': 'Restore',
            'pgflexName': 'clitest-pgflex-server',
            'pgflexDsId': '/subscriptions/38304e13-357e-405e-9e9a-220351dcce8c/resourceGroups/clitest-dpp-ecy-rg/providers/Microsoft.DBforPostgreSQL/flexibleServers/clitest-pgflex-server-2',
            'policyId': '/subscriptions/38304e13-357e-405e-9e9a-220351dcce8c/resourceGroups/clitest-dpp-ecy-rg/providers/Microsoft.DataProtection/backupVaults/clitest-bkp-vault-ecy-donotdelete/backupPolicies/pgflexpolicy',
            'policyRuleName': 'BackupWeekly',
            'targetBlobContainerUrl': 'https://clitestecysa.blob.core.windows.net/clitestpgflexblob',
            'targetFileName': 'targetpgflex',
            'targetStorageAccount': '/subscriptions/38304e13-357e-405e-9e9a-220351dcce8c/resourceGroups/clitest-dpp-ecy-rg/providers/Microsoft.Storage/storageAccounts/clitestecysa',
        })
        backup_instance_guid = "faec6818-0720-11ec-bd1b-c8f750f92764"
        backup_instance_json = test.cmd('az dataprotection backup-instance initialize --datasource-type "{dataSourceType}" '
                                        '-l "{location}" --policy-id "{policyId}" --datasource-id "{pgflexDsId}"').get_output_in_json()
        backup_instance_json["backup_instance_name"] = test.kwargs['pgflexName'] + "-" + backup_instance_guid
        test.kwargs.update({
            "backupInstance": backup_instance_json,
            "backupInstanceName": backup_instance_json["backup_instance_name"]
        })

        # Uncomment if validate-for-backup fails due to permission error. Only uncomment when running live.
        # test.cmd('az dataprotection backup-instance update-msi-permissions '
        #          '-g "{rg}" '
        #          '--vault-name "{vaultName}" '
        #          '--backup-instance "{backupInstance}" '
        #          '--datasource-type "{dataSourceType}" '
        #          '--permissions-scope "{permissionsScope}" '
        #          '--operation "{operation}" --yes')

        backup_instance_validate_create(test)

        # Ensure no other jobs running on datasource. Required to avoid operation clashes. Requries dataSourceId kwarg to run.
        wait_for_job_exclusivity_on_datasource(test)

        # Trigger ad-hoc backup and track to completion
        adhoc_backup_response = test.cmd('az dataprotection backup-instance adhoc-backup '
                                         '-n {backupInstanceName} -g {rg} --vault-name {vaultName} --rule-name "{policyRuleName}"').get_output_in_json()
        test.kwargs.update({"jobId": adhoc_backup_response["jobId"]})
        track_job_to_completion(test)

        recovery_point = test.cmd('az dataprotection recovery-point list --backup-instance-name "{backupInstanceName}" -g "{rg}" --vault-name "{vaultName}"', checks=[
            test.greater_than('length([])', 0)
        ]).get_output_in_json()
        test.kwargs.update({
            'recoveryPointId': recovery_point[0]['name']
        })

        restore_request = test.cmd('az dataprotection backup-instance restore initialize-for-data-recovery-as-files '
                                   '--datasource-type "{dataSourceType}" --restore-location "{restoreLocation}" --source-datastore "{sourceDataStore}" '
                                   '--recovery-point-id "{recoveryPointId}" --target-blob-container-url "{targetBlobContainerUrl}" '
                                   '--target-file-name "{targetFileName}"').get_output_in_json()
        test.kwargs.update({"restoreRequest": restore_request})

        # Uncomment if validate-for-backup fails due to permission error. Only uncomment when running live.
        # test.cmd('az dataprotection backup-instance update-msi-permissions '
        #          '-g "{rg}" '
        #          '--vault-name "{vaultName}" '
        #          '--restore-request-object "{restoreRequest}" '
        #          '--datasource-type "{dataSourceType}" '
        #          '--permissions-scope "{permissionsScope}" '
        #          '--operation "{restoreOperation}" '
        #          '--target-storage-account-id "{targetStorageAccount}" --yes')

        test.cmd('az dataprotection backup-instance validate-for-restore -g "{rg}" --vault-name "{vaultName}" -n "{backupInstanceName}" --restore-request-object "{restoreRequest}"')

        # # Ensure no other jobs running on datasource. Required to avoid operation clashes. Requries dataSourceId kwarg to run.
        wait_for_job_exclusivity_on_datasource(test)

        restore_trigger_json = test.cmd('az dataprotection backup-instance restore trigger -g "{rg}" --vault-name "{vaultName}" '
                                        '-n "{backupInstanceName}" --restore-request-object "{restoreRequest}"').get_output_in_json()
        test.kwargs.update({"jobId": restore_trigger_json["jobId"]})

        test.cmd('az dataprotection job show --ids "{jobId}"', checks=[
            test.exists('properties.extendedInfo.recoveryDestination')
        ])

        track_job_to_completion(test)

    # Uses a persistent vault, policy and PGFlex server dedicated to this test in clitest-dpp-pgflex-physical-rg.
    # The vault's system-assigned identity has the "PostgreSQL Flexible Server Long Term Retention Backup Role"
    # on the server. Physical backup rejects Burstable servers, so the server uses GeneralPurpose Standard_D2ds_v5.
    @AllowLargeResponse()
    def test_dataprotection_backup_instance_create_pgflex_physical_backup(test):
        test.kwargs.update({
            'subscriptionId': '97cda027-4279-4cde-b4ff-19afa0021d87',
            'location': 'eastus2euap',
            'rg': 'clitest-dpp-pgflex-physical-rg',
            'vaultName': 'clitest-dpp-pgflex-physical-vault',
            'dataSourceType': 'AzureDatabaseForPostgreSQLFlexibleServer',
            'backupSolutionType': 'PhysicalBackup',
            'pgflexName': 'clitest-dpp-pgflex-physical-20261221',
            'pgflexDsId': '/subscriptions/97cda027-4279-4cde-b4ff-19afa0021d87/resourceGroups/clitest-dpp-pgflex-physical-rg/providers/Microsoft.DBforPostgreSQL/flexibleServers/clitest-dpp-pgflex-physical-20261221',
            'policyId': '/subscriptions/97cda027-4279-4cde-b4ff-19afa0021d87/resourceGroups/clitest-dpp-pgflex-physical-rg/providers/Microsoft.DataProtection/backupVaults/clitest-dpp-pgflex-physical-vault/backupPolicies/pgflexphysicalpolicy',
        })
        if test.is_live:
            test.kwargs['originalSubscriptionId'] = test.cmd('az account show --query id -o tsv').output.strip()
            test.addCleanup(lambda: test.cmd('az account set --subscription "{originalSubscriptionId}"'))
            test.cmd('az account set --subscription "{subscriptionId}"')

        backup_config_json = test.cmd('az dataprotection backup-instance initialize-backupconfig --datasource-type "{dataSourceType}" '
                                      '--backup-solution-type "{backupSolutionType}"', checks=[
            test.check('object_type', 'PostgreSqlFlexibleServerBackupDatasourceParameters'),
            test.check('backup_solution_type', '{backupSolutionType}')
        ]).get_output_in_json()
        test.kwargs.update({"backupConfig": backup_config_json})

        backup_instance_guid = "2eb11cce-b9cf-4ed9-a726-d9ce0697ce56"
        backup_instance_json = test.cmd('az dataprotection backup-instance initialize --datasource-type "{dataSourceType}" '
                                        '-l "{location}" --policy-id "{policyId}" --datasource-id "{pgflexDsId}" '
                                        '--backup-configuration "{backupConfig}"', checks=[
            test.check('properties.policy_info.policy_parameters.backup_datasource_parameters_list[0].object_type', 'PostgreSqlFlexibleServerBackupDatasourceParameters'),
            test.check('properties.policy_info.policy_parameters.backup_datasource_parameters_list[0].backup_solution_type', '{backupSolutionType}')
        ]).get_output_in_json()
        backup_instance_json["backup_instance_name"] = test.kwargs['pgflexName'] + "-" + test.kwargs['pgflexName'] + "-" + backup_instance_guid
        test.kwargs.update({
            "backupInstance": backup_instance_json,
            "backupInstanceName": backup_instance_json["backup_instance_name"]
        })

        backup_instance_validate_create(test)

        test.cmd('az dataprotection backup-instance show -g "{rg}" --vault-name "{vaultName}" -n "{backupInstanceName}"', checks=[
            test.check('properties.dataSourceInfo.resourceName', '{pgflexName}'),
            test.check('properties.policyInfo.policyParameters.backupDatasourceParametersList[0].objectType', 'PostgreSqlFlexibleServerBackupDatasourceParameters'),
            test.check('properties.policyInfo.policyParameters.backupDatasourceParametersList[0].backupSolutionType', '{backupSolutionType}'),
            test.check('properties.protectionStatus.status', 'ProtectionConfigured')
        ])

    # Uses persistent vault, policy, source DS and target DS pre-provisioned in cosmosbugbash-vijami-rg.
    # Marked @live_only() because the persistent Cosmos accounts back live data and replaying a recording
    # against a different subscription is impractical for this workload.
    @live_only()
    @AllowLargeResponse()
    def test_dataprotection_backup_and_restore_cosmosdb(test):
        test.kwargs.update({
            # Persistent Cosmos accounts cosmosbugbash-vijami-src3/-tgt2 live in eastus2euap.
            'location': 'eastus2euap',
            'restoreLocation': 'eastus2euap',
            'rg': 'cosmosbugbash-vijami-rg',
            'vaultName': 'CosmosBackupVault',
            'dataSourceType': 'AzureCosmosDB',
            'sourceDataStore': 'VaultStore',
            'permissionsScope': 'ResourceGroup',
            'operation': 'Backup',
            'restoreOperation': 'Restore',
            'cosmosDbName': 'cosmosbugbash-vijami-src3',
            'cosmosDbId': '/subscriptions/38304e13-357e-405e-9e9a-220351dcce8c/resourceGroups/cosmosbugbash-vijami-rg/providers/Microsoft.DocumentDB/databaseAccounts/cosmosbugbash-vijami-src3',
            'targetCosmosDbId': '/subscriptions/38304e13-357e-405e-9e9a-220351dcce8c/resourceGroups/cosmosbugbash-vijami-rg/providers/Microsoft.DocumentDB/databaseAccounts/cosmosbugbash-vijami-tgt2',
            'policyId': '/subscriptions/38304e13-357e-405e-9e9a-220351dcce8c/resourceGroups/cosmosbugbash-vijami-rg/providers/Microsoft.DataProtection/backupVaults/CosmosBackupVault/backupPolicies/CosmosWeeklyPolicy',
            'policyRuleName': 'BackupWeekly',
        })
        backup_instance_guid = "faec6818-0720-11ec-bd1b-c8f750f92764"
        backup_instance_json = test.cmd('az dataprotection backup-instance initialize --datasource-type "{dataSourceType}" '
                                        '-l "{location}" --policy-id "{policyId}" --datasource-id "{cosmosDbId}"').get_output_in_json()
        backup_instance_json["backup_instance_name"] = test.kwargs['cosmosDbName'] + "-" + test.kwargs['cosmosDbName'] + "-" + backup_instance_guid
        test.kwargs.update({
            "backupInstance": backup_instance_json,
            "backupInstanceName": backup_instance_json["backup_instance_name"]
        })

        # Uncomment if validate-for-backup fails due to permission error. Only uncomment when running live.
        # test.cmd('az dataprotection backup-instance update-msi-permissions '
        #          '-g "{rg}" '
        #          '--vault-name "{vaultName}" '
        #          '--backup-instance "{backupInstance}" '
        #          '--datasource-type "{dataSourceType}" '
        #          '--permissions-scope "{permissionsScope}" '
        #          '--operation "{operation}" --yes')

        backup_instance_validate_create(test, reuse_existing=True)

        # Cosmos protection takes ~10-15 minutes to fully configure (well past the 120s used by
        # backup_instance_validate_create's wait). Poll explicitly until status is stably
        # ProtectionConfigured before issuing the adhoc backup.
        deadline = time.time() + 1800  # 30 minutes
        stable_hits = 0
        last_status = None
        while time.time() < deadline:
            bi = test.cmd('az dataprotection backup-instance show -g "{rg}" --vault-name "{vaultName}" '
                          '--backup-instance-name "{backupInstanceName}"').get_output_in_json()
            last_status = bi['properties']['protectionStatus']['status']
            if last_status == 'ProtectionConfigured':
                stable_hits += 1
                if stable_hits >= 2:
                    break
            else:
                stable_hits = 0
            time.sleep(30)
        else:
            raise AssertionError(
                "Cosmos backup-instance did not reach a stable ProtectionConfigured state within 30 minutes "
                f"(last status: {last_status})."
            )

        # Ensure no other jobs running on datasource. Required to avoid operation clashes.
        wait_for_job_exclusivity_on_datasource(test)

        # Trigger ad-hoc backup and track to completion
        adhoc_backup_response = test.cmd('az dataprotection backup-instance adhoc-backup '
                                         '-n {backupInstanceName} -g {rg} --vault-name {vaultName} --rule-name "{policyRuleName}"').get_output_in_json()
        test.kwargs.update({"jobId": adhoc_backup_response["jobId"]})
        track_job_to_completion(test)

        recovery_point = test.cmd('az dataprotection recovery-point list --backup-instance-name "{backupInstanceName}" -g "{rg}" --vault-name "{vaultName}"', checks=[
            test.greater_than('length([])', 0)
        ]).get_output_in_json()
        test.kwargs.update({
            'recoveryPointId': recovery_point[0]['name']
        })

        # Cosmos restore is AlternateLocation to another Cosmos DB account (manifest allowedRestoreTargetTypes=AlternateLocation)
        restore_request = test.cmd('az dataprotection backup-instance restore initialize-for-data-recovery '
                                   '--datasource-type "{dataSourceType}" --restore-location "{restoreLocation}" --source-datastore "{sourceDataStore}" '
                                   '--recovery-point-id "{recoveryPointId}" --target-resource-id "{targetCosmosDbId}"').get_output_in_json()
        test.kwargs.update({"restoreRequest": restore_request})

        # Uncomment if validate-for-restore fails due to permission error. Only uncomment when running live.
        # test.cmd('az dataprotection backup-instance update-msi-permissions '
        #          '-g "{rg}" '
        #          '--vault-name "{vaultName}" '
        #          '--restore-request-object "{restoreRequest}" '
        #          '--datasource-type "{dataSourceType}" '
        #          '--permissions-scope "{permissionsScope}" '
        #          '--operation "{restoreOperation}" --yes')

        test.cmd('az dataprotection backup-instance validate-for-restore -g "{rg}" --vault-name "{vaultName}" -n "{backupInstanceName}" --restore-request-object "{restoreRequest}"')

        # Ensure no other jobs running on datasource. Required to avoid operation clashes.
        wait_for_job_exclusivity_on_datasource(test)

        restore_trigger_json = test.cmd('az dataprotection backup-instance restore trigger -g "{rg}" --vault-name "{vaultName}" '
                                        '-n "{backupInstanceName}" --restore-request-object "{restoreRequest}"').get_output_in_json()
        test.kwargs.update({"jobId": restore_trigger_json["jobId"]})

        test.cmd('az dataprotection job show --ids "{jobId}"', checks=[
            test.exists('properties.extendedInfo.recoveryDestination')
        ])

        track_job_to_completion(test)

    # Uses persistent vault, policy, backup instance and Cosmos DB accounts pre-provisioned in
    # rg-cosmos-ilr-ecy-b4e7e093 (eastus2euap) in the subscription the test runs under:
    #   - source 'cosilrecyb4e7e093src' with databases db1 (col1, col2), db2 (c1, c2) and db3 (control)
    #   - target 'cosilrecyb4e7e093tgt', which must be empty because item-level restore needs an empty account
    #   - backup vault 'cosilrecyb4e7e093-vault' + policy 'CosmosWeeklyPolicy'
    # Marked @live_only() because it drives a real item-level restore against live Cosmos DB accounts.
    @live_only()
    @AllowLargeResponse()
    def test_dataprotection_backup_and_restore_cosmosdb_item_level(test):
        test.kwargs.update({
            'restoreLocation': 'eastus2euap',
            'rg': 'rg-cosmos-ilr-ecy-b4e7e093',
            'vaultName': 'cosilrecyb4e7e093-vault',
            'dataSourceType': 'AzureCosmosDB',
            'sourceDataStore': 'VaultStore',
            'permissionsScope': 'Resource',
            'restoreOperation': 'Restore',
            'policyRuleName': 'BackupWeekly',
            'backupInstanceName': 'cosilrecyb4e7e093src-cosilrecyb4e7e093src-1f881bee-cbe8-11f1-8146-7ced8d285cbf',
            'targetCosmosDbName': 'cosilrecyb4e7e093tgt',
            'targetCosmosDbId': f'/subscriptions/{test.get_subscription_id()}/resourceGroups/rg-cosmos-ilr-ecy-b4e7e093/providers/Microsoft.DocumentDB/databaseAccounts/cosilrecyb4e7e093tgt',
        })

        backup_instance_validate_create(test, reuse_existing=True)

        test.cmd('az cosmosdb sql database list -g "{rg}" -a "{targetCosmosDbName}"', checks=[
            test.check('length(@)', 0)
        ])

        # Ensure no other jobs running on datasource. Required to avoid operation clashes.
        wait_for_job_exclusivity_on_datasource(test)

        adhoc_backup_response = test.cmd('az dataprotection backup-instance adhoc-backup '
                                         '-n "{backupInstanceName}" -g "{rg}" --vault-name "{vaultName}" '
                                         '--rule-name "{policyRuleName}"').get_output_in_json()
        test.kwargs.update({"jobId": adhoc_backup_response["jobId"]})
        track_job_to_completion(test)

        recovery_point = test.cmd('az dataprotection recovery-point list --backup-instance-name '
                                  '"{backupInstanceName}" -g "{rg}" --vault-name "{vaultName}"', checks=[
                                      test.greater_than('length([])', 0)
                                  ]).get_output_in_json()
        test.kwargs.update({'recoveryPointId': recovery_point[0]['name']})

        # Select one container of db1 and all of db2; db1/col2 and db3 must not be restored.
        restore_config = test.cmd('az dataprotection backup-instance initialize-restoreconfig '
                                  '--datasource-type "{dataSourceType}" --resource-identifiers db1/col1 db2').get_output_in_json()
        test.kwargs.update({'restoreConfig': restore_config})

        restore_request = test.cmd('az dataprotection backup-instance restore initialize-for-item-recovery '
                                   '--datasource-type "{dataSourceType}" --restore-location "{restoreLocation}" '
                                   '--source-datastore "{sourceDataStore}" --recovery-point-id "{recoveryPointId}" '
                                   '--target-resource-id "{targetCosmosDbId}" --restore-configuration "{restoreConfig}" '
                                   '--mi-system-assigned true').get_output_in_json()
        test.kwargs.update({"restoreRequest": restore_request})

        # Grant restore permissions (Cosmos DB Operator on the target account).
        test.cmd('az dataprotection backup-instance update-msi-permissions '
                 '-g "{rg}" --vault-name "{vaultName}" --datasource-type "{dataSourceType}" '
                 '--operation "{restoreOperation}" --permissions-scope "{permissionsScope}" '
                 '--restore-request-object "{restoreRequest}" --yes')

        test.cmd('az dataprotection backup-instance validate-for-restore -g "{rg}" --vault-name "{vaultName}" '
                 '-n "{backupInstanceName}" --restore-request-object "{restoreRequest}"')

        # Ensure no other jobs running on datasource. Required to avoid operation clashes.
        wait_for_job_exclusivity_on_datasource(test)

        restore_trigger_json = test.cmd('az dataprotection backup-instance restore trigger -g "{rg}" --vault-name "{vaultName}" '
                                        '-n "{backupInstanceName}" --restore-request-object "{restoreRequest}"').get_output_in_json()
        test.kwargs.update({"jobId": restore_trigger_json["jobId"]})
        track_job_to_completion(test)

        # Empty the target again so the next run can restore into it.
        test.addCleanup(test.cmd, 'az cosmosdb sql database delete -g "{rg}" -a "{targetCosmosDbName}" -n db1 --yes')
        test.addCleanup(test.cmd, 'az cosmosdb sql database delete -g "{rg}" -a "{targetCosmosDbName}" -n db2 --yes')

        test.cmd('az cosmosdb sql database list -g "{rg}" -a "{targetCosmosDbName}"', checks=[
            test.check('sort([].name)', ['db1', 'db2'])
        ])
        test.cmd('az cosmosdb sql container list -g "{rg}" -a "{targetCosmosDbName}" -d db1', checks=[
            test.check('[].name', ['col1'])
        ])
        test.cmd('az cosmosdb sql container list -g "{rg}" -a "{targetCosmosDbName}" -d db2', checks=[
            test.check('sort([].name)', ['c1', 'c2'])
        ])

    # Uses persistent vault, policy, Elastic SAN + volume group + source volume pre-provisioned in
    # esan-bugbash-CLIrg-1 (subscription 97cda027-4279-4cde-b4ff-19afa0021d87). Create these in the SAME
    # subscription, a DIFFERENT resource group, following the Cosmos convention:
    #   - Elastic SAN 'esanbugbashcli1' + volume group 'esanbugbashcli1-vg' + source volume 'srcvol1'
    #   - Backup vault 'TestEsanVault' + policy 'TestEsanPolicy' (from the AzureElasticSAN default policy template)
    # Marked @live_only() because it drives real backup/restore against live Elastic SAN volumes and grants
    # MSI role assignments that cannot be faithfully replayed from a recording.
    @live_only()
    @AllowLargeResponse(size_kb=10240)
    def test_dataprotection_backup_and_restore_esan(test):
        test.kwargs.update({
            'location': 'eastus2euap',
            'restoreLocation': 'eastus2euap',
            'rg': 'esan-bugbash-CLIrg-1',
            'vaultName': 'TestEsanVault',
            'dataSourceType': 'AzureElasticSAN',
            'sourceDataStore': 'OperationalStore',
            'permissionsScope': 'Resource',
            'operation': 'Backup',
            'restoreOperation': 'Restore',
            'policyRuleName': 'BackupDaily',
            'sourceVolume': 'srcvol1',
            'targetVolume': 'restoredvol1',
            'vgId': '/subscriptions/97cda027-4279-4cde-b4ff-19afa0021d87/resourceGroups/esan-bugbash-CLIrg-1/providers/Microsoft.ElasticSan/elasticSans/esanbugbashcli1/volumeGroups/esanbugbashcli1-vg',
            'snapshotRgId': '/subscriptions/97cda027-4279-4cde-b4ff-19afa0021d87/resourceGroups/esan-bugbash-CLIrg-1',
            'policyId': '/subscriptions/97cda027-4279-4cde-b4ff-19afa0021d87/resourceGroups/esan-bugbash-CLIrg-1/providers/Microsoft.DataProtection/backupVaults/TestEsanVault/backupPolicies/TestEsanPolicy',
        })

        # Backup configuration selects exactly one source volume (eSAN enforces single volume per instance).
        backup_config = test.cmd('az dataprotection backup-instance initialize-backupconfig '
                                 '--datasource-type "{dataSourceType}" --resource-selectors "{sourceVolume}"').get_output_in_json()
        test.kwargs.update({'backupConfig': backup_config})

        # datasource-id is the volume group ARM id; initialize resolves data_source_set_info to the parent Elastic SAN.
        backup_instance_json = test.cmd('az dataprotection backup-instance initialize '
                                        '--datasource-type "{dataSourceType}" --datasource-location "{location}" '
                                        '--policy-id "{policyId}" --datasource-id "{vgId}" '
                                        '--friendly-name esan-bi --backup-configuration "{backupConfig}"').get_output_in_json()
        test.kwargs.update({
            'backupInstance': backup_instance_json,
            'backupInstanceName': backup_instance_json['backup_instance_name'],
        })

        # Grant backup permissions to the vault MSI (Elastic SAN Snapshot Exporter + Disk Snapshot Contributor).
        test.cmd('az dataprotection backup-instance update-msi-permissions '
                 '-g "{rg}" --vault-name "{vaultName}" --datasource-type "{dataSourceType}" '
                 '--operation "{operation}" --permissions-scope "{permissionsScope}" '
                 '--backup-instance "{backupInstance}" --yes')

        backup_instance_validate_create(test)

        # eSAN protection can take several minutes; poll until stably ProtectionConfigured before adhoc backup.
        deadline = time.time() + 1800  # 30 minutes
        stable_hits = 0
        last_status = None
        while time.time() < deadline:
            bi = test.cmd('az dataprotection backup-instance show -g "{rg}" --vault-name "{vaultName}" '
                          '--backup-instance-name "{backupInstanceName}"').get_output_in_json()
            last_status = bi['properties']['protectionStatus']['status']
            if last_status == 'ProtectionConfigured':
                stable_hits += 1
                if stable_hits >= 2:
                    break
            else:
                stable_hits = 0
            time.sleep(30)
        else:
            raise AssertionError(
                "eSAN backup-instance did not reach a stable ProtectionConfigured state within 30 minutes "
                f"(last status: {last_status})."
            )

        # Ensure no other jobs running on datasource. Required to avoid operation clashes.
        wait_for_job_exclusivity_on_datasource(test)

        # Trigger ad-hoc backup and track to completion
        adhoc_backup_response = test.cmd('az dataprotection backup-instance adhoc-backup '
                                         '-n "{backupInstanceName}" -g "{rg}" --vault-name "{vaultName}" '
                                         '--rule-name "{policyRuleName}"').get_output_in_json()
        test.kwargs.update({"jobId": adhoc_backup_response["jobId"]})
        track_job_to_completion(test)

        recovery_point = test.cmd('az dataprotection recovery-point list --backup-instance-name '
                                  '"{backupInstanceName}" -g "{rg}" --vault-name "{vaultName}"', checks=[
                                      test.greater_than('length([])', 0)
                                  ]).get_output_in_json()
        test.kwargs.update({'recoveryPointId': recovery_point[0]['name']})

        # Restore renames the source volume to a new target volume in the same volume group (AlternateLocation, item-level).
        test.kwargs.update({'overrides': {test.kwargs['sourceVolume']: test.kwargs['targetVolume']}})
        restore_config = test.cmd('az dataprotection backup-instance initialize-restoreconfig '
                                  '--datasource-type "{dataSourceType}" --resource-identifiers "{sourceVolume}" '
                                  '--resource-name-overrides "{overrides}"').get_output_in_json()
        test.kwargs.update({'restoreConfig': restore_config})

        restore_request = test.cmd('az dataprotection backup-instance restore initialize-for-data-recovery '
                                   '--datasource-type "{dataSourceType}" --restore-location "{restoreLocation}" '
                                   '--source-datastore "{sourceDataStore}" --recovery-point-id "{recoveryPointId}" '
                                   '--target-resource-id "{vgId}" --restore-configuration "{restoreConfig}"').get_output_in_json()
        test.kwargs.update({"restoreRequest": restore_request})

        # Grant restore permissions (Elastic SAN Volume Importer + snapshot RG role). --snapshot-resource-group-id required.
        test.cmd('az dataprotection backup-instance update-msi-permissions '
                 '-g "{rg}" --vault-name "{vaultName}" --datasource-type "{dataSourceType}" '
                 '--operation "{restoreOperation}" --permissions-scope "{permissionsScope}" '
                 '--restore-request-object "{restoreRequest}" --snapshot-resource-group-id "{snapshotRgId}" --yes')

        test.cmd('az dataprotection backup-instance validate-for-restore -g "{rg}" --vault-name "{vaultName}" '
                 '-n "{backupInstanceName}" --restore-request-object "{restoreRequest}"')

        # Ensure no other jobs running on datasource. Required to avoid operation clashes.
        wait_for_job_exclusivity_on_datasource(test)

        restore_trigger_json = test.cmd('az dataprotection backup-instance restore trigger -g "{rg}" --vault-name "{vaultName}" '
                                        '-n "{backupInstanceName}" --restore-request-object "{restoreRequest}"').get_output_in_json()
        test.kwargs.update({"jobId": restore_trigger_json["jobId"]})
        track_job_to_completion(test)

    # Uses a persistent vault and DS
    @unittest.skip("MySQL backup offering has been temporarily paused")
    @AllowLargeResponse()
    def test_dataprotection_backup_and_restore_mysql(test):
        test.kwargs.update({
            'location': 'eastus2euap',
            'rg': 'clitest-dpp-ecy-rg',
            'vaultName': 'clitest-bkp-vault-ecy-donotdelete',
            'restoreLocation': 'eastus2euap',
            'dataSourceType': 'AzureDatabaseForMySQL',
            'sourceDataStore': 'VaultStore',
            'permissionsScope': 'ResourceGroup',
            'operation': 'Backup',
            'restoreOperation': 'Restore',
            'mysqlName': 'clitest-mysql-server',
            'mysqlDsId': '/subscriptions/38304e13-357e-405e-9e9a-220351dcce8c/resourceGroups/clitest-dpp-ecy-rg/providers/Microsoft.DBforMySQL/flexibleServers/clitest-mysql-server',
            'policyId': '/subscriptions/38304e13-357e-405e-9e9a-220351dcce8c/resourceGroups/clitest-dpp-ecy-rg/providers/Microsoft.DataProtection/backupVaults/clitest-bkp-vault-ecy-donotdelete/backupPolicies/mysqlpolicy',
            'policyRuleName': 'BackupWeekly',
            'targetBlobContainerUrl': 'https://clitestecysa.blob.core.windows.net/clitestmysqlblob',
            'targetFileName': 'targetmysql',
            'targetStorageAccount': '/subscriptions/38304e13-357e-405e-9e9a-220351dcce8c/resourceGroups/clitest-dpp-ecy-rg/providers/Microsoft.Storage/storageAccounts/clitestecysa',
        })
        backup_instance_guid = "faec6818-0720-11ec-bd1b-c8f750f92764"
        backup_instance_json = test.cmd('az dataprotection backup-instance initialize --datasource-type "{dataSourceType}" '
                                        '-l "{location}" --policy-id "{policyId}" --datasource-id "{mysqlDsId}"').get_output_in_json()
        backup_instance_json["backup_instance_name"] = test.kwargs['mysqlName'] + "-" + backup_instance_guid
        test.kwargs.update({
            "backupInstance": backup_instance_json,
            "backupInstanceName": backup_instance_json["backup_instance_name"]
        })

        # Uncomment if validate-for-backup fails due to permission error. Only uncomment when running live.
        test.cmd('az dataprotection backup-instance update-msi-permissions '
                 '-g "{rg}" '
                 '--vault-name "{vaultName}" '
                 '--backup-instance "{backupInstance}" '
                 '--datasource-type "{dataSourceType}" '
                 '--permissions-scope "{permissionsScope}" '
                 '--operation "{operation}" --yes')

        backup_instance_validate_create(test)

        # Ensure no other jobs running on datasource. Required to avoid operation clashes. Requries dataSourceId kwarg to run.
        wait_for_job_exclusivity_on_datasource(test)

        # Trigger ad-hoc backup and track to completion
        adhoc_backup_response = test.cmd('az dataprotection backup-instance adhoc-backup '
                                         '-n {backupInstanceName} -g {rg} --vault-name {vaultName} --rule-name "{policyRuleName}"').get_output_in_json()
        test.kwargs.update({"jobId": adhoc_backup_response["jobId"]})
        track_job_to_completion(test)

        recovery_point = test.cmd('az dataprotection recovery-point list --backup-instance-name "{backupInstanceName}" -g "{rg}" --vault-name "{vaultName}"', checks=[
            test.greater_than('length([])', 0)
        ]).get_output_in_json()
        test.kwargs.update({
            'recoveryPointId': recovery_point[0]['name']
        })

        restore_request = test.cmd('az dataprotection backup-instance restore initialize-for-data-recovery-as-files '
                                   '--datasource-type "{dataSourceType}" --restore-location "{restoreLocation}" --source-datastore "{sourceDataStore}" '
                                   '--recovery-point-id "{recoveryPointId}" --target-blob-container-url "{targetBlobContainerUrl}" '
                                   '--target-file-name "{targetFileName}"').get_output_in_json()
        test.kwargs.update({"restoreRequest": restore_request})

        # Uncomment if validate-for-backup fails due to permission error. Only uncomment when running live.
        test.cmd('az dataprotection backup-instance update-msi-permissions '
                 '-g "{rg}" '
                 '--vault-name "{vaultName}" '
                 '--restore-request-object "{restoreRequest}" '
                 '--datasource-type "{dataSourceType}" '
                 '--permissions-scope "{permissionsScope}" '
                 '--operation "{restoreOperation}" '
                 '--target-storage-account-id "{targetStorageAccount}" --yes')

        test.cmd('az dataprotection backup-instance validate-for-restore -g "{rg}" --vault-name "{vaultName}" -n "{backupInstanceName}" --restore-request-object "{restoreRequest}"')

        # # Ensure no other jobs running on datasource. Required to avoid operation clashes. Requries dataSourceId kwarg to run.
        wait_for_job_exclusivity_on_datasource(test)

        restore_trigger_json = test.cmd('az dataprotection backup-instance restore trigger -g "{rg}" --vault-name "{vaultName}" '
                                        '-n "{backupInstanceName}" --restore-request-object "{restoreRequest}"').get_output_in_json()
        test.kwargs.update({"jobId": restore_trigger_json["jobId"]})

        test.cmd('az dataprotection job show --ids "{jobId}"', checks=[
            test.exists('properties.extendedInfo.recoveryDestination')
        ])

        track_job_to_completion(test)
