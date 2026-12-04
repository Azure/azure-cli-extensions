# Azure AI Gateway

Use the `az aigateway` command group to manage Azure AI Gateway resources, model providers, aliases, and policies. The CLI extension is in preview. See the [Azure AI Gateway announcement](https://techcommunity.microsoft.com/blog/IntegrationsonAzureBlog/azure-ai-gateway-is-now-generally-available-ship-faster-stay-in-control/4572644) for service availability by region and feature.

## Install

The extension requires Azure CLI 2.88.0 or later. Once the preview is available in the Azure CLI extension index, install it with:

```azurecli
az extension add --name aigateway --allow-preview true
```

To see the available commands:

```azurecli
az aigateway --help
```
