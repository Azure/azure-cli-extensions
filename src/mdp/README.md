# Azure CLI Managed DevOps Pools Extension #
This is an extension to Azure CLI to manage [Managed DevOps Pools resources](https://aka.ms/mdp-docs).

### How to use ###
Install this extension using the below CLI command
``` sh
az extension add --name mdp
```

### Usage ###
See [Managed DevOps Pools](https://learn.microsoft.com/cli/azure/devopsinfrastructure?view=azure-cli-latest)
 
#### devcenter pool ####
Manage resources with Managed DevOps Pools
``` sh
az mdp pool
```

Create a pool. `--devcenter-project-resource-id` is optional.
``` sh
az mdp pool create --name "contoso-pool" --resource-group "rg1" --location "eastus" \
    --maximum-concurrency 3 \
    --agent-profile "Stateless={}" \
    --organization-profile "azure-dev-ops={organizations:[{url:'https://dev.azure.com/contoso',parallelism:2}],permissionProfile:{kind:'CreatorOnly'}}" \
    --fabric-profile "vmss={sku:{name:Standard_D2ads_v5},storageProfile:{osDiskStorageAccountType:Standard},images:[{resourceId:'/Subscriptions/00000000-0000-0000-0000-000000000000/Providers/Microsoft.Compute/Locations/eastus2/Publishers/canonical/ArtifactTypes/VMImage/Offers/0001-com-ubuntu-server-focal/Skus/20_04-lts-gen2/versions/latest',buffer:*}],osProfile:{secretsManagementSettings:{observedCertificates:[],keyExportable:false},logonType:Service}}"
```

### Update ###
Update this extension using the below CLI command
``` sh
az extension update --name mdp
```
### Uninstall ###
Run `az extension list` to see if the extension is installed.

Run `az --version` to see the current verion of the extension. 

To remove the extension use the below CLI command
``` sh
az extension remove --name mdp
```