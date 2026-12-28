# --------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for
# license information.
# --------------------------------------------------------------------------
# pylint: disable=too-many-lines

from knack.help_files import helps

helps['dataprotection job list-from-resourcegraph'] = """
    type: command
    short-summary: List backup jobs across subscriptions, resource groups and vaults.
    examples:
      - name: Get backup jobs across all resource groups in current subscription which have been completed
        text: az dataprotection job list-from-resourcegraph --datasource-type AzureDisk --status Completed
      - name: Get backup jobs in a given set of vaults and in a given timerange
        text: az dataprotection job list-from-resourcegraph --datasource-type AzureDisk --vaults MyVault1 MyVault2 --start-time 2020-11-11T01:01:00 --end-time 2020-11-14T01:01:00
"""

helps['dataprotection backup-instance initialize'] = """
    type: command
    short-summary: Initialize JSON request body for configuring backup of a resource.
    examples:
      - name: Initialize backup instance request for Azure Disk
        text: az dataprotection backup-instance initialize --datasource-type AzureDisk -l southeastasia --policy-id {disk_policy_id} --datasource-id {disk_id}
      - name: Initialize backup instance request for an AzureElasticSAN volume group
        text: az dataprotection backup-instance initialize --datasource-type AzureElasticSAN -l southeastasia --policy-id {esan_policy_id} --datasource-id {volume_group_id} --friendly-name myEsanBackupInstance --backup-configuration {backup_configuration}
      - name: Initialize backup instance request for an Azure Database for PostgreSQL Flexible Server with physical backup
        text: az dataprotection backup-instance initialize --datasource-type AzureDatabaseForPostgreSQLFlexibleServer -l centralus --policy-id {pgflex_policy_id} --datasource-id {pgflex_server_id} --backup-configuration backupconfig.json
"""

helps['dataprotection backup-instance update'] = """
    type: command
    short-summary: Update properties associated with a backup instance.
    examples:
      - name: Update backed up containers for a vaulted blob backup instance
        text: az dataprotection backup-instance update --backup-instance-name MyDisk1 --vaulted-blob-container-list {backup_configuration} -g MyResourceGroup --vault-name MyVault
      - name: Update backed up namespaces for an aks backup instance
        text: az dataprotection backup-instance update --backup-instance-name MyAKSCluster1 --aks-backup-configuration {aks_backup_configuration} -g MyResourceGroup --vault-name MyVault
"""

helps['dataprotection backup-instance update-policy'] = """
    type: command
    short-summary: Update backup policy associated with backup instance.
    examples:
      - name: Update backup policy associated with backup instance
        text: az dataprotection backup-instance update-policy --backup-instance-name MyDisk1 --policy-id {policy_id} -g MyResourceGroup --vault-name MyVault
"""

helps['dataprotection backup-instance list-from-resourcegraph'] = """
    type: command
    short-summary: List backup instances across subscriptions, resource groups and vaults.
    examples:
      - name: list backup instances across multiple vaults across multiple resource groups
        text: az dataprotection backup-instance list-from-resourcegraph --resource-groups resourceGroup1 resourceGroup2 --vaults vault1 vault2 --datasource-type AzureBlob
      - name: list backup instances in a vault which are in a protection error state.
        text: az dataprotection backup-instance list-from-resourcegraph --resource-groups resourceGroup --vaults vault --protection-status ProtectionError --datasource-type AzureDisk
"""

helps['dataprotection backup-instance update-msi-permissions'] = """
    type: command
    short-summary: Assign the required permissions needed to successfully enable backup for the datasource.
    examples:
      - name: Assign the required permissions needed to successfully enable backup for the datasource.
        text: az dataprotection backup-instance update-msi-permissions --backup-instance backup_inst.json --resource-group samarth_resource_group --vault-name samarthbackupvault --datasource-type AzureDisk --operation Backup --permissions-scope ResourceGroup
      - name: Assign the required permissions needed to successfully enable restore for the datasource.
        text: az dataprotection backup-instance update-msi-permissions --datasource-type AzureKubernetesService --operation Restore --permissions-scope Resource --resource-group sampleRG --vault-name samplevault --restore-request-object aksrestore.json --snapshot-resource-group-id /subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/sampleRG
      - name: Assign the required permissions needed to successfully enable backup for an AzureElasticSAN datasource.
        text: az dataprotection backup-instance update-msi-permissions --backup-instance esan_backup_inst.json --resource-group sampleRG --vault-name samplevault --datasource-type AzureElasticSAN --operation Backup --permissions-scope Resource
      - name: Assign the required permissions needed to successfully enable restore for an AzureElasticSAN datasource.
        text: az dataprotection backup-instance update-msi-permissions --datasource-type AzureElasticSAN --operation Restore --permissions-scope Resource --resource-group sampleRG --vault-name samplevault --restore-request-object esan_restore_request.json --snapshot-resource-group-id /subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/esanSnapshotRg
"""

helps['dataprotection backup-policy get-default-policy-template'] = """
    type: command
    short-summary: Get default policy template for a given datasource type.
    examples:
      - name: Get default policy template for Azure Disk
        text: az dataprotection backup-policy get-default-policy-template --datasource-type AzureDisk
      - name: Get default policy template for Azure Data Lake Storage
        text: az dataprotection backup-policy get-default-policy-template --datasource-type AzureDataLakeStorage
      - name: Get default policy template for AzureElasticSAN
        text: az dataprotection backup-policy get-default-policy-template --datasource-type AzureElasticSAN
"""

helps['dataprotection backup-policy trigger'] = """
    type: group
    short-summary: Manage backup schedule of a backup policy.
"""

helps['dataprotection backup-policy trigger create-schedule'] = """
    type: command
    short-summary: create backup schedule of a policy.
    examples:
      - name: create weekly backup schedule where backup is taken twice a week.
        text: az dataprotection backup-policy trigger create-schedule --interval-type Weekly --interval-count 1 --schedule-days 2021-05-02T05:30:00 2021-05-03T05:30:00
      - name: create hourly backup schedule where backup frequency is every 4 hours
        text: az dataprotection backup-policy trigger create-schedule --interval-type Hourly --interval-count 6 --schedule-days 2021-05-02T05:30:00
"""

helps['dataprotection backup-policy trigger set'] = """
    type: command
    short-summary: Associate backup schedule to a backup policy.
    examples:
      - name: associate daily backup schedule
        text: az dataprotection backup-policy trigger set --policy policy.json --schedule R/2021-05-02T05:30:00+00:00/P1D
"""

helps['dataprotection backup-policy retention-rule'] = """
    type: group
    short-summary: Create lifecycles and add or remove retention rules in a backup policy.
"""

helps['dataprotection backup-policy retention-rule create-lifecycle'] = """
    type: command
    short-summary: Create lifecycle for Azure Retention rule.
    examples:
      - name: create daily lifecycle
        text: az dataprotection backup-policy retention-rule create-lifecycle --retention-duration-count 12 --retention-duration-type Days --source-datastore OperationalStore
"""

helps['dataprotection backup-policy retention-rule set'] = """
    type: command
    short-summary: Add new retention rule or update existing retention rule.
    examples:
      - name: Add retention rule
        text: az dataprotection backup-policy retention-rule set --lifecycles dailylifecycle.json --name Daily --policy policy.json
      - name: Add AzureBlob OperationalStore default retention rule
        text: az dataprotection backup-policy retention-rule set --lifecycles oplifecycle.json --name Default_OperationalStore --policy policy.json
      - name: Add AzureBlob VaultStore default retention rule
        text: az dataprotection backup-policy retention-rule set --lifecycles vaultlifecycle.json --name Default --policy policy.json
"""

helps['dataprotection backup-policy retention-rule remove'] = """
    type: command
    short-summary: Remove existing retention rule in a backup policy. The Default retention rule is reserved and cannot be removed; on AzureBlob, Default_OperationalStore is removable.
    examples:
      - name: Remove retention rule
        text: az dataprotection backup-policy retention-rule remove --name Daily --policy policy.json
"""

helps['dataprotection backup-policy tag'] = """
    type: group
    short-summary: Create criterias and add or remove tag in policy.
"""

helps['dataprotection backup-policy tag create-absolute-criteria'] = """
    type: command
    short-summary: Create absolute criteria.
    examples:
      - name: create absolute criteria
        text: az dataprotection backup-policy tag create-absolute-criteria --absolute-criteria FirstOfDay
"""

helps['dataprotection backup-policy tag create-generic-criteria'] = """
    type: command
    short-summary: create generic criteria
    examples:
      - name: Create generic criteria
        text: az dataprotection backup-policy tag create-generic-criteria --days-of-week Sunday Monday
"""

helps['dataprotection backup-policy tag set'] = """
    type: command
    short-summary: Add new tag or update existing tag of a backup policy.
    examples:
      - name: Add tag for daily retention in a backup policy.
        text: az dataprotection backup-policy tag set --criteria criteria.json --name Daily --policy policy.json
"""

helps['dataprotection backup-policy tag remove'] = """
    type: command
    short-summary: Remove existing tag from a backup policy.
    examples:
      - name: Remove daily tag.
        text: az dataprotection backup-policy tag remove --name Daily --policy policy.json
"""

helps['dataprotection backup-instance restore initialize-for-data-recovery'] = """
    type: command
    short-summary: Initialize restore request object to recover all backed up data in a backup vault.
    examples:
      - name: initialize restore request for azure disk backup instance
        text: az dataprotection backup-instance restore initialize-for-data-recovery --datasource-type AzureDisk --restore-location centraluseuap --source-datastore OperationalStore --target-resource-id {restore_disk_id} --recovery-point-id b7e6f082-b310-11eb-8f55-9cfce85d4fae
"""

helps['dataprotection backup-instance restore initialize-for-data-recovery-as-files'] = """
    type: command
    short-summary: Initialize restore request object to recover all backed up data as files in a backup vault.
    examples:
      - name: initialize restore request for azure database as files for postgresql server backup instance
        text: az dataprotection backup-instance restore initialize-for-data-recovery-as-files --datasource-type AzureDatabaseForPostgreSQL --restore-location centraluseuap --source-datastore VaultStore --target-blob-container-url {target_blob_container_url} --target-file-name {target_file_name} --recovery-point-id 9a4ab128e2d441d6a575ecd85903bd81
"""

helps['dataprotection backup-instance restore initialize-for-item-recovery'] = """
    type: command
    short-summary: Initialize restore request object to recover specified items of backed up data in a backup vault.
    examples:
      - name: Initialize restore request for azure blob backup instance
        text: az dataprotection backup-instance restore initialize-for-item-recovery --datasource-type AzureBlob --restore-location centraluseuap --source-datastore OperationalStore --backup-instance-id {backup_instance_id}  --point-in-time 2021-05-26T15:00:00 --container-list container1 container2
      - name: Initialize item-level restore request for azure data lake storage with prefix patterns and rename
        text: |
          az dataprotection backup-instance restore initialize-for-item-recovery \\
            --datasource-type AzureDataLakeStorage \\
            --restore-location centraluseuap \\
            --source-datastore VaultStore \\
            --recovery-point-id {recovery_point_id} \\
            --target-resource-id {storage_account_id} \\
            --vaulted-blob-prefix-pattern '{"containers":[{"name":"container1","prefixmatch":["a","b"],"renameto":"container1renamed"},{"name":"container2","renameto":"container2renamed"}]}'
      - name: Initialize item-level restore request for an AzureElasticSAN volume group
        text: az dataprotection backup-instance restore initialize-for-item-recovery --datasource-type AzureElasticSAN --restore-location centraluseuap --source-datastore OperationalStore --recovery-point-id {recovery_point_id} --target-resource-id {target_volume_group_id} --restore-configuration {restore_configuration}
      - name: Initialize item-level restore request for an AzureCosmosDB account
        text: az dataprotection backup-instance restore initialize-for-item-recovery --datasource-type AzureCosmosDB --restore-location {restore_location} --source-datastore VaultStore --recovery-point-id {recovery_point_id} --target-resource-id {target_cosmosdb_account_id} --restore-configuration {restore_configuration} --mi-system-assigned true
"""

helps['dataprotection resource-guard list-protected-operations'] = """
    type: command
    short-summary:  Lists protected operations associated with a ResourceGuard.
    examples:
      - name: List ResourceGuard protected operations
        text: az dataprotection resource-guard list-protected-operations --resource-group "SampleResourceGroup" --resource-guard-name "swaggerExample" --resource-type "Microsoft.RecoveryServices/vaults"
"""

helps['dataprotection backup-instance initialize-backupconfig'] = """
    type: command
    short-summary: Initialize JSON request body for initializing and configuring backup for AzureKubernetesService, AzureElasticSAN, AzureDatabaseForPostgreSQLFlexibleServer or AzureBlobs (for vaulted backups) resources. The generated JSON is meant for use with other CLI commands, and may not work as an input for non-CLI scenarios without modification.
    examples:
      - name: Initialize backup configuration for AzureKubernetesService
        text: az dataprotection backup-instance initialize-backupconfig --datasource-type AzureKubernetesService --label-selectors key=val foo=bar --excluded-namespaces excludeNS1 excludeNS2
      - name: Initialize backup configuration for AzureBlob
        text: az dataprotection backup-instance initialize-backupconfig --datasource-type "AzureBlob" --include-all-containers --storage-account-rg "sampleRG" --storage-account-name "samplestorage"
      - name: Initialize backup configuration for AzureDataLakeStorage
        text: az dataprotection backup-instance initialize-backupconfig --datasource-type "AzureDataLakeStorage" --container-list container1 container2 --storage-account-rg "sampleRG" --storage-account-name "samplestorage"
      - name: Initialize backup configuration for AzureBlob with auto-protection
        text: az dataprotection backup-instance initialize-backupconfig --datasource-type AzureBlob --auto-protection true
      - name: Initialize backup configuration for AzureDataLakeStorage with auto-protection and exclusion prefixes
        text: az dataprotection backup-instance initialize-backupconfig --datasource-type AzureDataLakeStorage --auto-protection true --exclusion-prefixes "logs-" "temp-"
      - name: Initialize backup configuration for AzureElasticSAN
        text: az dataprotection backup-instance initialize-backupconfig --datasource-type AzureElasticSAN --resource-selectors volume001
      - name: Initialize backup configuration for physical backup of an Azure Database for PostgreSQL Flexible Server
        text: az dataprotection backup-instance initialize-backupconfig --datasource-type AzureDatabaseForPostgreSQLFlexibleServer --backup-solution-type PhysicalBackup

"""

helps['dataprotection backup-instance initialize-restoreconfig'] = """
    type: command
    short-summary: Initialize JSON request body for initializing and configuring restore of an AzureKubernetesService, AzureElasticSAN or AzureCosmosDB resource. The generated JSON is meant for use with other CLI commands, and may not work as an input for non-CLI scenarios without modification.
    examples:
      - name: Initialize restore configuration
        text: az dataprotection backup-instance initialize-restoreconfig --datasource-type AzureKubernetesService
      - name: Initialize restore configuration for AzureElasticSAN
        text: az dataprotection backup-instance initialize-restoreconfig --datasource-type AzureElasticSAN --resource-identifiers source-vol1 source-vol2 --resource-name-overrides '{"source-vol1":"restored-vol1","source-vol2":"restored-vol2"}'
      - name: Initialize restore configuration for AzureCosmosDB
        text: az dataprotection backup-instance initialize-restoreconfig --datasource-type AzureCosmosDB --resource-identifiers db1/container1 db2
"""

helps['dataprotection backup-instance validate-for-backup'] = """
    type: command
    short-summary: Validate whether configure backup will be successful or not.
    examples:
      - name: Validate for backup
        text: az dataprotection backup-instance validate-for-backup -g sarath-rg --vault-name sarath-vault --backup-instance backup_instance.json
"""

helps['dataprotection backup-instance validate-for-update'] = """
    type: command
    short-summary: Validate whether update for backup instance will be successful or not.
    examples:
      - name: Validate for modify backup
        text: az dataprotection backup-instance validate-for-update -g testRG -v testVault --backup-instance-name "testdisk-testdisk-00000000-0000-0000-0000-0000000000000" --uami "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/testRG/providers/Microsoft.ManagedIdentity/userAssignedIdentities/testuami"
"""

helps['dataprotection backup-instance restore trigger'] = """
    type: command
    short-summary: Triggers restore for a BackupInstance.
    examples:
      - name: Trigger a restore operation
        text: az dataprotection backup-instance restore trigger -g sample_rg --vault-name sample_backupvault --backup-instance-name sample_biname-fd53a211-3f3e-4c7e-ba45-81050e27c0be  --restore-request-object restorerequestobject.json
      - name: Trigger a cross-region-restore operation
        text: az dataprotection backup-instance restore trigger -g sample_rg --vault-name sample_backupvault --backup-instance-name sample_biname-fd53a211-3f3e-4c7e-ba45-81050e27c0be  --restore-request-object restorerequestobject.json --use-secondary-region
"""

helps['dataprotection backup-instance validate-for-restore'] = """
    type: command
    short-summary: Validates if Restore can be triggered for a DataSource.
    examples:
      - name: Validate for restore
        text: az dataprotection backup-instance validate-for-restore -g sample_rg --vault-name sample_backupvault --backup-instance-name sample_biname-fd53a211-3f3e-4c7e-ba45-81050e27c0be --restore-request-object restorerequestobject.json
      - name: Validate for cross-region-restore
        text: az dataprotection backup-instance validate-for-restore -g sample_rg --vault-name sample_backupvault --backup-instance-name sample_biname-fd53a211-3f3e-4c7e-ba45-81050e27c0be --restore-request-object restorerequestobject.json --use-secondary-region
"""

helps['dataprotection backup-vault list-from-resourcegraph'] = """
    type: command
    short-summary: List backup vaults across subscriptions, resource groups and vaults.
    examples:
      - name: Fetch a specific backup vault
        text: az dataprotection backup-vault list-from-resourcegraph --subscriptions 00000000-0000-0000-0000-000000000000 --resource-groups sample_rg --vaults sample_vault
"""

helps['dataprotection job show'] = """
    type: command
    short-summary: Get a job with id in a backup vault.
    examples:
      - name: Get Job
        text: az dataprotection job show --job-id "00000000-0000-0000-0000-000000000000" --resource-group "BugBash1" --vault-name "BugBashVaultForCCYv11"
"""

helps['dataprotection job list'] = """
    type: command
    short-summary: Returns list of jobs belonging to a backup vault.
    examples:
      - name: Get Jobs
        text: az dataprotection job list --resource-group "BugBash1" --vault-name "BugBashVaultForCCYv11"
"""

helps['dataprotection recovery-point list'] = """
    type: command
    short-summary: Returns a list of Recovery Points for a DataSource in a vault.
    examples:
      - name: List of Recovery Points in a Vault
        text: az dataprotection recovery-point list --backup-instance-name "sample_biname-00000000-0000-0000-0000-000000000000" --resource-group "sample_rg" --vault-name "sample_vault"
"""

helps['dataprotection enable-backup'] = """
    type: group
    short-summary: Enable backup for Azure resources.
"""

helps['dataprotection enable-backup trigger'] = """
    type: command
    short-summary: Enable backup for an AKS cluster by setting up all required resources including backup vault, policy, storage account, extension, and trusted access.
    long-summary: |
        This command orchestrates all the steps required to enable backup for an AKS cluster:
          1. Creates or reuses a backup resource group, storage account, and blob container
          2. Installs the backup extension on the cluster (or reuses an existing one)
          3. Creates or reuses a backup vault and backup policy
          4. Configures trusted access and role assignments
          5. Creates a backup instance

        The --backup-configuration-file parameter accepts a JSON file (@file.json) or inline JSON string with the following optional settings:
          - storageAccountResourceId: ARM ID of an existing storage account to use
          - blobContainerName: Name of an existing blob container (used with storageAccountResourceId)
          - backupResourceGroupId: ARM ID of an existing resource group for backup resources
          - backupVaultId: ARM ID of an existing backup vault (required for Custom strategy)
          - backupPolicyId: ARM ID of an existing backup policy (required for Custom strategy)
          - tags: Dictionary of tags to apply to created resources (e.g., {"Owner": "team", "Env": "prod"})

        Backup strategy presets (--backup-strategy):
          - Week (default): Daily incremental backups with 7-day retention in Operational Store.
          - Month: Daily incremental backups with 30-day retention in Operational Store.
          - DisasterRecovery: Daily incremental backups with 7-day Operational Store + 90-day Vault Store retention. FirstOfDay backups are copied to Vault Store for cross-region restore.
          - Custom: Bring your own vault and policy. Requires backupVaultId and backupPolicyId in --backup-configuration-file.
    examples:
      - name: Enable backup for an AKS cluster with default Week strategy
        text: az dataprotection enable-backup trigger --datasource-type AzureKubernetesService --datasource-id /subscriptions/{sub}/resourceGroups/{rg}/providers/Microsoft.ContainerService/managedClusters/{cluster}
      - name: Enable backup with Month strategy
        text: az dataprotection enable-backup trigger --datasource-type AzureKubernetesService --datasource-id /subscriptions/{sub}/resourceGroups/{rg}/providers/Microsoft.ContainerService/managedClusters/{cluster} --backup-strategy Month
      - name: Enable backup with Custom strategy using existing vault and policy
        text: |
            az dataprotection enable-backup trigger --datasource-type AzureKubernetesService \\
              --datasource-id /subscriptions/{sub}/resourceGroups/{rg}/providers/Microsoft.ContainerService/managedClusters/{cluster} \\
              --backup-strategy Custom \\
              --backup-configuration-file @config.json

            Where config.json contains:
            {
              "backupVaultId": "/subscriptions/{sub}/resourceGroups/{rg}/providers/Microsoft.DataProtection/backupVaults/{vault}",
              "backupPolicyId": "/subscriptions/{sub}/resourceGroups/{rg}/providers/Microsoft.DataProtection/backupVaults/{vault}/backupPolicies/{policy}"
            }
      - name: Enable backup with resource tags for policy compliance
        text: |
            az dataprotection enable-backup trigger --datasource-type AzureKubernetesService \\
              --datasource-id /subscriptions/{sub}/resourceGroups/{rg}/providers/Microsoft.ContainerService/managedClusters/{cluster} \\
              --backup-configuration-file '{"tags": {"Owner": "team", "Environment": "prod", "DeleteBy": "2026-12"}}'
      - name: Enable backup using an existing storage account
        text: |
            az dataprotection enable-backup trigger --datasource-type AzureKubernetesService \\
              --datasource-id /subscriptions/{sub}/resourceGroups/{rg}/providers/Microsoft.ContainerService/managedClusters/{cluster} \\
              --backup-configuration-file @config.json

            Where config.json contains:
            {
              "storageAccountResourceId": "/subscriptions/{sub}/resourceGroups/{rg}/providers/Microsoft.Storage/storageAccounts/{sa}",
              "blobContainerName": "my-backup-container"
            }
"""

helps['dataprotection backup-vault deleted-vault'] = """
    type: group
    short-summary: Manage deleted backup vaults.
"""

helps['dataprotection backup-vault deleted-vault list-deleted-backup-instances'] = """
    type: command
    short-summary: List deleted backup instances for a soft-deleted backup vault
    examples:
      - name: List deleted backup instances for a soft-deleted backup vault
        text: az dataprotection backup-vault deleted-vault list-deleted-backup-instances --deleted-vault-name "<deleted-vault-guid>"
"""

helps['dataprotection backup-vault deleted-vault undelete'] = """
    type: command
    short-summary: Undelete a soft-deleted backup vault
    examples:
      - name: Undelete a soft-deleted backup vault
        text: az dataprotection backup-vault deleted-vault undelete --deleted-vault-name "<deleted-vault-guid>" --resource-group myResourceGroup --vault-name myVault
"""
