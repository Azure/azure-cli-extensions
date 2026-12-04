# Azure AI Gateway

Use the `az aigateway` command group to manage Azure AI Gateway resources, model providers, aliases, and policies. See the [Azure AI Gateway announcement](https://techcommunity.microsoft.com/blog/IntegrationsonAzureBlog/azure-ai-gateway-is-now-generally-available-ship-faster-stay-in-control/4572644) for service availability by region and feature.

## Install

The extension requires Azure CLI 2.88.0 or later. Once available in the Azure CLI extension index, install it with:

```azurecli
az extension add --name aigateway
```

To see the available commands:

```azurecli
az aigateway --help
```

## API compatibility

Standalone AI Gateway resources (`Microsoft.ApiManagement/aigateways`) default to the stable `2026-11-01` API. Compatibility with legacy API Management gateways (`Microsoft.ApiManagement/service`), including the legacy portion of `az aigateway list`, uses `2025-09-01-preview`.

Foundry account and deployment discovery uses the Cognitive Services `2025-04-01-preview` API. This applies when creating a model from a Foundry deployment, creating a provider from a Foundry account, or importing or syncing Foundry deployments. Direct registration that does not discover Foundry resources does not use this API.
