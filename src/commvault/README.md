# Azure CLI Commvault Extension #

This extension manages the Commvault Cloud resources of the `Commvault.ContentStore` resource provider
(API version `2026-09-30`): cloud accounts, backup plans, storages, protection groups, protected items and
role mappings.

## Install ##

```bash
az extension add --name commvault
```

## Command groups ##

| Command group | Description |
| --- | --- |
| `az commvault cloud-account` | Create, list, show and delete cloud accounts. |
| `az commvault cloud-account plan` | Manage backup plans. |
| `az commvault cloud-account storage` | Manage storages and their compliance lock. |
| `az commvault cloud-account protection-group` | Manage protection groups, start ad-hoc backups, stop or resume backups and restore virtual machines. |
| `az commvault cloud-account protection-group protected-item` | List protected items, get their restore points and restore them. |
| `az commvault cloud-account role-mapping` | Map Commvault roles to Microsoft Entra users and groups. |
| `az commvault saas` | Activate a Marketplace SaaS resource. |

Run `az commvault -h` or `az commvault cloud-account create -h` for the full list of arguments and examples.

The extension leaves out these operations of the API, because the service doesn't support them yet: updating a cloud
account or its managed identities, linking a SaaS resource to a cloud account, deleting a role mapping, refreshing a
storage, showing a single protected item and counting protected items across subscriptions. Use the Azure portal for
these tasks.

## Sign-in ##

The service calls Commvault on behalf of the signed-in user. Every command except `cloud-account create` acquires a
token for the Commvault application and sends it with its requests, including the requests that poll a long-running
operation. Sign in with a user account (`az login`). With a service principal or managed identity login, the
protection group and protected item commands fail, and the other commands warn and send their requests without the
token. `--debug` output shows the token as `*****`.

## Examples ##

Create a cloud account with a system-assigned identity:

```bash
az commvault cloud-account create --resource-group rg-commvault-demo --name contoso-commvault --location eastus \
    --marketplace "{subscription-id:00000000-0000-0000-0000-000000000001,offer-details:{publisher-id:commvault,offer-id:commvault-cloud-offer,plan-id:commvault-cloud-plan,plan-name:'Commvault Cloud',term-unit:P1M,term-id:commvault-cloud-term}}" \
    --user "{first-name:John,last-name:Smith,email-address:john.smith@contoso.com,upn:john.smith@contoso.com,phone-number:425-555-0100}" \
    --company "{company-name:Contoso}" --system-assigned
```

Create an Air Gap Protect storage:

```bash
az commvault cloud-account storage create --resource-group rg-commvault-demo --cloud-account-name contoso-commvault \
    --name contoso-airgap-storage --location eastus --storage-type Air_Gap_Protect --vendor Azure_Blob_Storage --class COLD
```

Create a protection group of Azure virtual machines and start an ad-hoc backup:

```bash
az commvault cloud-account protection-group create --resource-group rg-commvault-demo --cloud-account-name contoso-commvault \
    --name vm-protection-group --data-source-type AzureVM --plan daily-vm-plan \
    --resources "{match-rules:{match-type:all,rules:[{property:resourceGroup,operator:equals,value:rg-workloads}]}}"

az commvault cloud-account protection-group backup --resource-group rg-commvault-demo --cloud-account-name contoso-commvault \
    --protection-group-name vm-protection-group --vm-list "[{vm-guid:40000000-aaaa-4bbb-8ccc-000000000000}]" \
    --backup-options "{backup-level:FULL,job-description:'Ad-hoc backup',backup-copy-immediately:true,run-snap-shot-backup:true,notify-user-on-job-completion:false}"
```

List the cloud accounts of the current subscription:

```bash
az commvault cloud-account list
```
