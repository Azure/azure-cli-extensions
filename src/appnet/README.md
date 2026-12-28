# Azure CLI AppNet Extension

Manage Azure Kubernetes Application Networks with the stable Microsoft.AppLink
ARM API `2026-11-01`. Requires Azure CLI 2.75.0 or later.

```bash
az extension add --name appnet
az appnet create --resource-group my-resource-group --appnet-name my-appnet --location westus2
az appnet list --resource-group my-resource-group
az appnet member join --help
```

`appnet` uses stable APIs; the separately released `appnet-preview` extension
uses public-preview APIs. Both intentionally provide the same `az appnet`
commands. When both wheel extensions are installed, preview overrides shared
commands regardless of installation order. Remove preview to restore stable:

```bash
az extension remove --name appnet-preview
```

Development extensions load after wheel extensions and can override them.
There is no automatic stable-API retry when a preview request fails.