# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

from knack.help_files import helps


HELP_ENTRIES = {
    "aigateway": """
        type: group
        short-summary: Manage Azure AI Gateway resources.
        examples:
        - name: List all AI gateways in the current subscription.
          text: az aigateway list
        - name: Show one AI gateway.
          text: az aigateway show -g rg-aigateway -n aigw-contoso
    """,
    "aigateway version": """
        type: command
        short-summary: Show the installed extension and supported API versions.
        long-summary: >
          apiVersion reports the primary aigateways API version.
          apiVersions lists the aigateways and legacy service versions.
          This command reads installed package metadata without signing in or
          selecting an Azure resource.
        examples:
        - name: Show version information as JSON.
          text: az aigateway version
        - name: Read only the installed extension version.
          text: az aigateway version --query extensionVersion -o tsv
    """,
    "aigateway create": """
        type: command
        short-summary: Create an Azure AI Gateway.
        long-summary: New-RP gateways omit sku by default so the service selects its default; pass --sku Consumption to specify the live-validated SKU explicitly. Legacy service gateways keep AIGateway capacity 1. --subnet attaches a new-RP gateway to an existing delegated subnet at creation; legacy gateways are rejected. The Microsoft.ApiManagement/aigateways (2026-11-01) API requires the subnet to be delegated to Microsoft.App/environments and to be in the same region as the gateway; those requirements are validated by the Azure AI Gateway service rather than pre-checked by the CLI. The subnet is not created, authorized, or otherwise modified, and public network access is not changed.
        examples:
        - name: Create a gateway with the service default SKU.
          text: az aigateway create -g rg-aigateway -n aigw-contoso --location eastus2
        - name: Create a new-RP gateway attached to an existing delegated subnet.
          text: az aigateway create -g rg-aigateway -n aigw-contoso --location eastus2 --subnet /subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-network/providers/Microsoft.Network/virtualNetworks/vnet-aigateway/subnets/snet-integration
    """,
    "aigateway delete": """
        type: command
        short-summary: Delete an Azure AI Gateway.
        long-summary: Deletes the gateway resource. Microsoft.ApiManagement/aigateways resources are deleted permanently without APIM soft-delete records. Legacy Microsoft.ApiManagement/service gateways retain a recoverable APIM soft-delete record that can be purged with az apim deletedservice purge when permanent deletion is intended. The command prompts for confirmation unless --yes is supplied.
        examples:
        - name: Delete a gateway after confirming interactively.
          text: az aigateway delete -g rg-aigateway -n aigw-contoso
        - name: Delete a gateway without a confirmation prompt.
          text: az aigateway delete -g rg-aigateway -n aigw-contoso --yes
    """,
    "aigateway list": """
        type: command
        short-summary: List Azure AI Gateways.
        examples:
        - name: List all gateways in the current subscription.
          text: az aigateway list
        - name: List gateways in a resource group.
          text: az aigateway list -g rg-aigateway
    """,
    "aigateway show": """
        type: command
        short-summary: Show an Azure AI Gateway.
        examples:
        - name: Show a gateway.
          text: az aigateway show -g rg-aigateway -n aigw-contoso
    """,
    "aigateway update": """
        type: command
        short-summary: Update the tags or SKU of an Azure AI Gateway.
        long-summary: New-RP gateways support --sku Consumption and tags. A supplied tag set replaces the current set; legacy service gateways support --tags only. Table output from show and list includes sku.name when returned by the service.
        examples:
        - name: Set one tag on a gateway.
          text: az aigateway update -g rg-aigateway -n aigw-contoso --tags environment=development
        - name: Change a new-RP gateway to the Consumption SKU.
          text: az aigateway update -g rg-aigateway -n aigw-contoso --sku Consumption
    """,
    "aigateway wait": """
        type: command
        short-summary: Wait for an Azure AI Gateway condition.
        examples:
        - name: Wait until a gateway is created.
          text: az aigateway wait -g rg-aigateway -n aigw-contoso --created
        - name: Wait up to ten minutes until a gateway is deleted.
          text: az aigateway wait -g rg-aigateway -n aigw-contoso --deleted --timeout 600
    """,
    "aigateway api-key": """
        type: group
        short-summary: Manage gateway-wide data-plane API keys.
        long-summary: API key metadata commands never return key values. Use list-secrets explicitly when a data-plane client needs the primary or secondary value.
        examples:
        - name: List API key metadata without returning values.
          text: az aigateway api-key list -g rg-aigateway --gateway-name aigw-contoso
        - name: Retrieve the built-in default key values explicitly.
          text: az aigateway api-key list-secrets -g rg-aigateway --gateway-name aigw-contoso -n master
    """,
    "aigateway api-key create": """
        type: command
        short-summary: Create a gateway-wide data-plane API key.
        long-summary: Defaults --display-name to --name when omitted. Optional --state (active or suspended) sets the initial key state. The service replaces the supplied display name with a generated name in some cases. The create response contains metadata only; run list-secrets explicitly to retrieve generated key values.
        examples:
        - name: Create an API key for a production application.
          text: az aigateway api-key create -g rg-aigateway --gateway-name aigw-contoso -n production-app --display-name "Production application"
        - name: Create an API key in a suspended state.
          text: az aigateway api-key create -g rg-aigateway --gateway-name aigw-contoso -n staging-app --state suspended
    """,
    "aigateway api-key update": """
        type: command
        short-summary: Update gateway-wide API key display name or state.
        long-summary: >-
          On Microsoft.ApiManagement/aigateways (2026-11-01),
          --display-name and --state (active or suspended) are supported;
          --expiration-date, --primary-key, and --secondary-key apply only to
          legacy service gateways. Use az aigateway api-key regenerate
          --key-type primary or --key-type secondary to rotate key secrets. Key values are secret
          material; prefer environment variables over literal shell values.
          Output redacts primaryKey and secondaryKey.
        examples:
        - name: Suspend an API key and update its display name.
          text: az aigateway api-key update -g rg-aigateway --gateway-name aigw-contoso -n production-app --display-name "Production application" --state suspended
    """,
    "aigateway api-key delete": """
        type: command
        short-summary: Delete a gateway-wide data-plane API key.
        examples:
        - name: Delete an application API key.
          text: az aigateway api-key delete -g rg-aigateway --gateway-name aigw-contoso -n production-app
    """,
    "aigateway api-key list": """
        type: command
        short-summary: List API key metadata without returning key values.
        examples:
        - name: List the built-in and application API keys.
          text: az aigateway api-key list -g rg-aigateway --gateway-name aigw-contoso
    """,
    "aigateway api-key show": """
        type: command
        short-summary: Show API key metadata without returning key values.
        examples:
        - name: Show metadata for the built-in default API key.
          text: az aigateway api-key show -g rg-aigateway --gateway-name aigw-contoso -n master
    """,
    "aigateway api-key list-secrets": """
        type: command
        short-summary: Return the primary and secondary data-plane key values.
        long-summary: This command returns secret material. HTTP request and response tracing is disabled for the operation, including when --debug is supplied. Store the result securely and never commit it.
        examples:
        - name: Read the primary value for the built-in default key.
          text: az aigateway api-key list-secrets -g rg-aigateway --gateway-name aigw-contoso -n master --query primaryKey -o tsv
    """,
    "aigateway api-key regenerate": """
        type: command
        short-summary: Regenerate one data-plane value of an API key.
        long-summary: Select the value with --key-type. Rotation invalidates the prior value of that key only, so rotate one value at a time and move clients over before rotating the other. Retrieve the replacement with list-secrets after this command succeeds.
        examples:
        - name: Rotate an application's primary key value.
          text: az aigateway api-key regenerate -g rg-aigateway --gateway-name aigw-contoso -n production-app --key-type primary
        - name: Rotate an application's secondary key value.
          text: az aigateway api-key regenerate -g rg-aigateway --gateway-name aigw-contoso -n production-app --key-type secondary
    """,
    "aigateway api-key regenerate-primary-key": """
        type: command
        short-summary: Deprecated. Use az aigateway api-key regenerate instead.
        long-summary: Superseded by 'az aigateway api-key regenerate --key-type primary', which this command is a hidden alias of. Behavior is unchanged.
        examples:
        - name: Rotate an application's primary key through the deprecated alias.
          text: az aigateway api-key regenerate-primary-key -g rg-aigateway --gateway-name aigw-contoso -n production-app
    """,
    "aigateway api-key regenerate-secondary-key": """
        type: command
        short-summary: Deprecated. Use az aigateway api-key regenerate instead.
        long-summary: Superseded by 'az aigateway api-key regenerate --key-type secondary', which this command is a hidden alias of. Behavior is unchanged.
        examples:
        - name: Rotate an application's secondary key through the deprecated alias.
          text: az aigateway api-key regenerate-secondary-key -g rg-aigateway --gateway-name aigw-contoso -n production-app
    """,
    "aigateway identity": """
        type: group
        short-summary: Manage identities assigned to an Azure AI Gateway.
        examples:
        - name: Show the identities assigned to a gateway.
          text: az aigateway identity show -g rg-aigateway -n aigw-contoso
        - name: Assign a system-assigned managed identity to a gateway.
          text: az aigateway identity assign -g rg-aigateway -n aigw-contoso --system-assigned true
    """,
    "aigateway identity assign": """
        type: command
        short-summary: Assign managed identities to an Azure AI Gateway.
        long-summary: Existing managed identities are preserved when additional identities are assigned.
        examples:
        - name: Assign a system-assigned managed identity.
          text: az aigateway identity assign -g rg-aigateway -n aigw-contoso --system-assigned true
        - name: Assign a user-assigned managed identity.
          text: az aigateway identity assign -g rg-aigateway -n aigw-contoso --user-assigned /subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-identities/providers/Microsoft.ManagedIdentity/userAssignedIdentities/id-aigateway
    """,
    "aigateway identity remove": """
        type: command
        short-summary: Remove managed identities from an Azure AI Gateway.
        long-summary: Removing an identity can break access to downstream services. Identities not selected for removal are preserved.
        examples:
        - name: Remove the system-assigned managed identity.
          text: az aigateway identity remove -g rg-aigateway -n aigw-contoso --system-assigned true
        - name: Remove one user-assigned managed identity.
          text: az aigateway identity remove -g rg-aigateway -n aigw-contoso --user-assigned /subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-identities/providers/Microsoft.ManagedIdentity/userAssignedIdentities/id-aigateway
    """,
    "aigateway identity show": """
        type: command
        short-summary: Show the managed identities assigned to an Azure AI Gateway.
        long-summary: A new gateway has no identity until one is assigned. When no identity is assigned, this command reports a not-found error naming the gateway and exits with the standard not-found exit code.
        examples:
        - name: Show the gateway identities.
          text: az aigateway identity show -g rg-aigateway -n aigw-contoso
    """,
    "aigateway identity wait": """
        type: command
        short-summary: Wait for the parent gateway after an identity operation.
        long-summary: Conditions are evaluated on the parent gateway resource. This command does not wait for a specific identity field or principal ID.
        examples:
        - name: Wait until the parent gateway exists after an identity operation.
          text: az aigateway identity wait -g rg-aigateway -n aigw-contoso --exists
        - name: Wait until the parent gateway update completes.
          text: az aigateway identity wait -g rg-aigateway -n aigw-contoso --updated --timeout 600
    """,
    "aigateway network": """
        type: group
        short-summary: Configure gateway networking and manage private endpoint connections.
        long-summary: Supports public network access, outbound VNet subnet integration, and service-side private endpoint connection management for both new-RP aigateways and legacy service gateways.
        examples:
        - name: Show the current networking configuration.
          text: az aigateway network show -g rg-aigateway -n aigw-contoso
        - name: Enable outbound VNet integration and disable public access.
          text: az aigateway network update -g rg-aigateway -n aigw-contoso --subnet /subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-network/providers/Microsoft.Network/virtualNetworks/vnet-aigateway/subnets/snet-integration --public-network-access Disabled
    """,
    "aigateway network show": """
        type: command
        short-summary: Show the public network access and outbound VNet integration of an Azure AI Gateway.
        long-summary: New-RP gateways return publicNetworkAccess, backend.subnet.id, and provisioningState. Legacy service gateways return virtualNetworkType and virtualNetworkConfiguration.
        examples:
        - name: Show the networking configuration of a gateway.
          text: az aigateway network show -g rg-aigateway -n aigw-contoso
    """,
    "aigateway network update": """
        type: command
        short-summary: Update the public network access and outbound VNet integration of an Azure AI Gateway.
        long-summary: Sends a partial PATCH for new-RP aigateways (updating properties.publicNetworkAccess and properties.backend.subnet) or legacy service gateways (updating publicNetworkAccess, virtualNetworkType, and virtualNetworkConfiguration). Only the properties you supply are changed; an existing configuration you do not mention is left untouched. New-RP output contains only the GA networking settings, not the full gateway. --subnet and --disable-vnet-integration cannot be combined. Create the delegated subnet separately with az network vnet subnet create; this command manages only the gateway service properties and the resulting private endpoint connections, not the backing virtual network or private endpoint resources.
        examples:
        - name: Join the gateway to a delegated subnet to reach private backends.
          text: az aigateway network update -g rg-aigateway -n aigw-contoso --subnet /subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-network/providers/Microsoft.Network/virtualNetworks/vnet-aigateway/subnets/snet-integration
        - name: Disable public network access and drop outbound VNet integration.
          text: az aigateway network update -g rg-aigateway -n aigw-contoso --public-network-access Disabled --disable-vnet-integration true
    """,
    "aigateway network wait": """
        type: command
        short-summary: Wait for the parent gateway after a network configuration operation.
        long-summary: Conditions are evaluated on the parent gateway resource. Use this to poll a network update started with --no-wait.
        examples:
        - name: Wait until a network update completes.
          text: az aigateway network wait -g rg-aigateway -n aigw-contoso --updated --timeout 600
    """,
    "aigateway network private-endpoint-connection": """
        type: group
        short-summary: Manage service-side private endpoint connections on an Azure AI Gateway.
        long-summary: Supports both new-RP aigateways and legacy service gateways. Create the backing private endpoint separately with az network private-endpoint; these commands manage only the resulting gateway-side connection.
        examples:
        - name: List the private endpoint connections on a gateway.
          text: az aigateway network private-endpoint-connection list -g rg-aigateway --gateway-name aigw-contoso
        - name: Approve a pending private endpoint connection.
          text: az aigateway network private-endpoint-connection approve -g rg-aigateway --gateway-name aigw-contoso -n aigw-contoso.abc123
    """,
    "aigateway network private-link-resource": """
        type: group
        short-summary: Inspect private link resources for an Azure AI Gateway.
        examples:
        - name: List the private link group and required DNS zones.
          text: az aigateway network private-link-resource list -g rg-aigateway --gateway-name aigw-contoso
    """,
    "aigateway network private-link-resource list": """
        type: command
        short-summary: List private link resources and required DNS zones.
        examples:
        - name: Read the private link group and required zone names.
          text: az aigateway network private-link-resource list -g rg-aigateway --gateway-name aigw-contoso
    """,
    "aigateway network private-endpoint-connection list": """
        type: command
        short-summary: List the private endpoint connections on an Azure AI Gateway.
        examples:
        - name: List every private endpoint connection on a gateway.
          text: az aigateway network private-endpoint-connection list -g rg-aigateway --gateway-name aigw-contoso
    """,
    "aigateway network private-endpoint-connection show": """
        type: command
        short-summary: Show a private endpoint connection on an Azure AI Gateway.
        long-summary: A service-side connection name takes precedence over a backing private endpoint name. Use a full backing private endpoint ID to select by endpoint without ambiguity.
        examples:
        - name: Show one private endpoint connection.
          text: az aigateway network private-endpoint-connection show -g rg-aigateway --gateway-name aigw-contoso -n private-endpoint-name
    """,
    "aigateway network private-endpoint-connection approve": """
        type: command
        short-summary: Approve a private endpoint connection to an Azure AI Gateway.
        long-summary: Sets only privateLinkServiceConnectionState on the connection sub-resource. The backing Microsoft.Network private endpoint is unaffected.
        examples:
        - name: Approve a pending connection with the default description.
          text: az aigateway network private-endpoint-connection approve -g rg-aigateway --gateway-name aigw-contoso -n aigw-contoso.abc123
        - name: Approve a connection with a recorded reason.
          text: az aigateway network private-endpoint-connection approve -g rg-aigateway --gateway-name aigw-contoso -n aigw-contoso.abc123 --description "Approved for the platform team subnet"
    """,
    "aigateway network private-endpoint-connection reject": """
        type: command
        short-summary: Reject a private endpoint connection to an Azure AI Gateway.
        long-summary: Sets only privateLinkServiceConnectionState on the connection sub-resource. The backing Microsoft.Network private endpoint is unaffected.
        examples:
        - name: Reject a pending connection with the default description.
          text: az aigateway network private-endpoint-connection reject -g rg-aigateway --gateway-name aigw-contoso -n aigw-contoso.abc123
        - name: Reject a connection with a recorded reason.
          text: az aigateway network private-endpoint-connection reject -g rg-aigateway --gateway-name aigw-contoso -n aigw-contoso.abc123 --description "Subnet not authorized"
    """,
    "aigateway network private-endpoint-connection delete": """
        type: command
        short-summary: Delete a private endpoint connection from an Azure AI Gateway.
        long-summary: Removes only the gateway-side connection. The backing Microsoft.Network private endpoint is a separate resource and is not deleted.
        examples:
        - name: Delete a connection after confirming interactively.
          text: az aigateway network private-endpoint-connection delete -g rg-aigateway --gateway-name aigw-contoso -n aigw-contoso.abc123
        - name: Delete a connection without a confirmation prompt.
          text: az aigateway network private-endpoint-connection delete -g rg-aigateway --gateway-name aigw-contoso -n aigw-contoso.abc123 --yes
    """,
    "aigateway network private-endpoint-connection wait": """
        type: command
        short-summary: Wait for a private endpoint connection condition on an Azure AI Gateway.
        long-summary: Conditions are evaluated on the gateway-side connection sub-resource. Use this to poll an approve, reject, or delete started with --no-wait.
        examples:
        - name: Wait until a connection is approved.
          text: az aigateway network private-endpoint-connection wait -g rg-aigateway --gateway-name aigw-contoso -n aigw-contoso.abc123 --updated --timeout 600
        - name: Wait until a connection is deleted.
          text: az aigateway network private-endpoint-connection wait -g rg-aigateway --gateway-name aigw-contoso -n aigw-contoso.abc123 --deleted
    """,
    "aigateway model": """
        type: group
        short-summary: Onboard and manage model registrations in an Azure AI Gateway.
        long-summary: Bulk-import every deployment from a Foundry account with az aigateway model-provider import (or model-provider create --import-models), or onboard one deployment at a time with az aigateway model create. Both derive the same account-named provider by default. Use az aigateway model policy to configure token limit and cost limit policies.
        examples:
        - name: List all model registrations in a gateway.
          text: az aigateway model list -g rg-aigateway --gateway-name aigw-contoso
        - name: Show one model registration.
          text: az aigateway model show -g rg-aigateway --gateway-name aigw-contoso --provider-name provider-contoso -n model-gpt4o
    """,
    "aigateway model list": """
        type: command
        short-summary: List model registrations in an Azure AI Gateway.
        long-summary: With no filter or piped input, lists models across the workspace. --model-provider calls the provider-scoped ARM list operation after verifying that provider exists; --provider-name is an equivalent alias. Piped model-provider JSON selects one or more providers and supplies omitted scope from their ARM IDs. --type filters each server page by provider kind while preserving continuation. Empty lists return [] without a warning.
        examples:
        - name: List all model registrations.
          text: az aigateway model list -g rg-aigateway --gateway-name aigw-contoso
        - name: Return the first 20 Foundry models from one provider.
          text: az aigateway model list -g rg-aigateway --gateway-name aigw-contoso --model-provider provider-contoso --type Foundry --max-items 20
    """,
    "aigateway model create": """
        type: command
        short-summary: Onboard one existing Foundry deployment, or create a model registration directly.
        long-summary: Creates a gateway model registration for an existing deployment; it never creates the underlying deployment. With --foundry-resource-id and --deployment, validates the existing deployment, enables the gateway system identity, grants Foundry User at account scope, and creates or reuses the account-named Foundry provider. Repeated execution is idempotent only when every supplied setting matches; a changed supplied setting fails and directs you to model update. Omitted settings do not change or compare existing values. To bulk-import every deployment in an account instead of one at a time, use az aigateway model-provider import --foundry-resource-id (or model-provider create --foundry-resource-id --import-models). Use --policies only for advanced inline policies. For first-class token limit or cost limit configuration, use az aigateway model policy after creation. For low-level registration, use --provider-name, --name, and --deployment-config (when deployment.modelName is omitted, it defaults from the `/deployments/<name>` segment in deployment.resourceId or --name).
        examples:
        - name: Onboard one existing Foundry deployment.
          text: >-
            az aigateway model create -g rg-aigateway --gateway-name aigw-contoso --foundry-resource-id /subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-ai/providers/Microsoft.CognitiveServices/accounts/contoso-ai --deployment gpt-4o
        - name: Create a model registration directly through an existing provider.
          text: >-
            az aigateway model create -g rg-aigateway --gateway-name aigw-contoso --provider-name provider-contoso -n model-gpt4o --api-format OpenAIChatCompletions --supported-endpoints /openai/v1/chat/completions --deployment-config '{"modelName":"gpt-4o","resourceId":"/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-ai/providers/Microsoft.CognitiveServices/accounts/contoso-ai/deployments/gpt-4o"}'
        - name: Register an embeddings endpoint with the GA endpoint shape.
          text: >-
            az aigateway model create -g rg-aigateway --gateway-name aigw-contoso --provider-name provider-contoso -n embeddings --endpoint api=v1/embeddings path=/openai/v1/embeddings --supported-endpoints openai/v1/embeddings --deployment-config '{"modelName":"embeddings"}'
    """,
    "aigateway model show": """
        type: command
        short-summary: Show a model registration in an Azure AI Gateway.
        long-summary: apiFormat identifies the request API surface supported by the registration; it is distinct from deployment.modelName.
        examples:
        - name: Show a model registration.
          text: az aigateway model show -g rg-aigateway --gateway-name aigw-contoso --provider-name provider-contoso -n model-gpt4o
    """,
    "aigateway model get": """
        type: command
        short-summary: Show a model registration (alias for model show).
        examples:
        - name: Show a model registration.
          text: az aigateway model get -g rg-aigateway --gateway-name aigw-contoso --model-provider provider-contoso -n model-gpt4o
    """,
    "aigateway model delete": """
        type: command
        short-summary: Delete a model registration from an Azure AI Gateway.
        long-summary: Deletes the gateway model registration. Deletion is permanent and can break clients that use this gateway-visible model name. The underlying model deployment is not deleted.
        examples:
        - name: Delete a model registration after confirming interactively.
          text: az aigateway model delete -g rg-aigateway --gateway-name aigw-contoso --provider-name provider-contoso -n model-gpt4o
        - name: Delete a model registration without a confirmation prompt.
          text: az aigateway model delete -g rg-aigateway --gateway-name aigw-contoso --provider-name provider-contoso -n model-gpt4o --yes
    """,
    "aigateway model update": """
        type: command
        short-summary: Update a model registration in an Azure AI Gateway.
        long-summary: This low-level PATCH operation changes only the supplied registration properties. It does not modify the underlying model deployment. Complex JSON arguments such as --deployment and --policies also accept @file.json to load the payload from a file. Use --policies only for advanced inline policies. Use az aigateway model policy set for discoverable, ETag-safe token limit and cost limit configuration.
        examples:
        - name: Update the model display name.
          text: az aigateway model update -g rg-aigateway --gateway-name aigw-contoso --provider-name provider-contoso -n model-gpt4o --display-name "GPT 4o"
        - name: Point a registration to another existing deployment using inline JSON (or @deployment.json).
          text: >-
            az aigateway model update -g rg-aigateway --gateway-name aigw-contoso --provider-name provider-contoso -n model-gpt4o --deployment '{"modelName":"gpt-4o","resourceId":"/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-aigateway/providers/Microsoft.CognitiveServices/accounts/foundry-contoso/deployments/gpt-4o"}'
    """,
    "aigateway model-alias": """
        type: group
        short-summary: Manage callable aliases that resolve to AI Gateway model registrations.
        long-summary: >-
          Aliases exist only on Azure AI Gateway resources (Microsoft.ApiManagement/aigateways); legacy service gateways are rejected without an alias request. The ARM alias --name is immutable and separate from the callable --routing-name (properties.aliasName). Each alias routes across 1 to 30 backend models using integer priority (0-100, lower values handle requests first) and weight (1-100, relative traffic share within the same priority). Target models can be passed as short provider/models/model references (or provider/model) on the same gateway or as full ARM resource IDs. Create refuses an existing ARM alias; use set for an upsert. Update, set-on-existing, and delete use the current ETag and do not retry stale writes. Commands do not discover gateways across subscriptions; set 'az config set defaults.group=`<resource-group>`' to omit repeated -g arguments.
        examples:
        - name: Create an alias that splits traffic 50/50 across two backend models at priority 0, weight 1.
          text: >-
            az aigateway model-alias create -g rg-aigateway --gateway-name aigw-contoso -n chat-production --routing-name contoso/chat --backend-model resource-id=provider-contoso/models/model-mini priority=0 weight=1 --backend-model resource-id=provider-contoso/models/model-sol priority=0 weight=1
        - name: Show one alias and its backend models.
          text: az aigateway model-alias show -g rg-aigateway --gateway-name aigw-contoso -n chat-production
    """,
    "aigateway model-alias create": """
        type: command
        short-summary: Create a callable model alias with priority and weight routing.
        long-summary: Checks the parent and refuses an existing ARM alias; use model-alias update for changes. The service ignores If-None-Match on PUT, so this GET-before-PUT check cannot prevent another client from creating the same ARM name between requests. Avoid concurrent creation of the same ARM alias. The service rejects duplicate callable names across distinct aliases. Pass 1 through 30 gateway-bound targets with repeatable --backend-model resource-id=`<provider>/models/<model>` priority=`<0-100>` weight=`<1-100>` (full model ARM resource IDs are also accepted) or --backend-models JSON; multiple targets require integer priority (0-100, lower handles requests first) and weight (1-100, relative traffic share within the same priority). For explicit targets, omitting --routing-name sends the ARM name as the callable name. With piped model JSON and no --name or --backend-models, creates one alias per model using its callable name and a single backend at priority 0 and weight 100. Piped resource IDs supply omitted scope; conflicting scope or alias-name collisions fail before writes. Batch creation is sequential, not transactional.
        examples:
        - name: Create an alias that splits traffic 50/50 across two backend models (priority 0, weight 1 each).
          text: >-
            az aigateway model-alias create -g rg-aigateway --gateway-name aigw-contoso -n chat-production --routing-name contoso/chat --backend-model resource-id=provider-contoso/models/model-mini priority=0 weight=1 --backend-model resource-id=provider-contoso/models/model-sol priority=0 weight=1
        - name: Create an automatic model selection alias with failover.
          text: >-
            az aigateway model-alias create -g rg-aigateway --gateway-name aigw-contoso -n chat-router --backend-model resource-id=provider-contoso/models/model-mini selector-model-name=gpt-mini priority=0 weight=1 --backend-model resource-id=provider-contoso/models/model-sol selector-model-name=gpt-sol priority=0 weight=1 --selection-order autoModelSelection priority --auto-model-selection-objective Balanced --allowed-request-overrides model objective --failure "when=@cel(response != null && response.status_code == 429)" retry-attempts=1 exclude-for=PT30S --max-retry-attempts 2
        - name: Publish default aliases for every model registered under a provider.
          text: az aigateway model list -g rg-aigateway --gateway-name aigw-contoso --provider-name foundry-prod -o json | az aigateway model-alias create
    """,
    "aigateway model-alias set": """
        type: command
        short-summary: Create or update a callable model alias.
        long-summary: Creates the alias when it is absent and updates only the supplied properties when it exists. Existing aliases use If-Match; create is best-effort because the service does not enforce atomic If-None-Match creation. Backend targets accept `<provider>/models/<model>` or `<provider>/<model>` shorthand. For a matching backend resourceId, the command preserves fields it cannot express, such as when and selectorModelName; ambiguous backend arrays are rejected before PATCH.
        examples:
        - name: Set an alias to target a model.
          text: az aigateway model-alias set -g rg-aigateway --gateway-name aigw-contoso -n chat-production --backend-model resource-id=provider-contoso/models/model-gpt4o
    """,
    "aigateway model-alias list": """
        type: command
        short-summary: List callable model aliases in an Azure AI Gateway.
        long-summary: Piped model JSON filters aliases by matching backend resource IDs case-insensitively and supplies omitted scope. With no piped input, lists every alias in the selected gateway. Piped aggregation cannot use pagination flags; filter or page the upstream command instead.
        examples:
        - name: List aliases.
          text: az aigateway model-alias list -g rg-aigateway --gateway-name aigw-contoso
        - name: Return the first 20 aliases.
          text: az aigateway model-alias list -g rg-aigateway --gateway-name aigw-contoso --max-items 20
    """,
    "aigateway model-alias show": """
        type: command
        short-summary: Show a callable model alias and its current target.
        examples:
        - name: Show an alias.
          text: az aigateway model-alias show -g rg-aigateway --gateway-name aigw-contoso -n chat-production
    """,
    "aigateway model-alias update": """
        type: command
        short-summary: Update a callable model alias and its priority and weight routing.
        long-summary: Reads the alias and its ETag, then sends only supplied properties with If-Match. A stale version fails without retrying or overwriting a concurrent change. Backend targets accept `<provider>/models/<model>` or `<provider>/<model>` shorthand. For a matching backend resourceId, the command preserves fields it cannot express, such as when and selectorModelName; ambiguous backend arrays are rejected before PATCH. Runtime routing may briefly use the previous configuration after a successful update. Lower priority values (0-100) handle requests first; weights (1-100) set relative traffic share within the same priority group. Retargeting does not change or delete model registrations or Foundry deployments.
        examples:
        - name: Rebalance two backend models to a 75/25 weighted split at priority 0.
          text: >-
            az aigateway model-alias update -g rg-aigateway --gateway-name aigw-contoso -n chat-production --backend-model resource-id=provider-contoso/models/model-mini priority=0 weight=75 --backend-model resource-id=provider-contoso/models/model-sol priority=0 weight=25
        - name: Promote the secondary model to priority 0 and move the primary model to fallback priority 1.
          text: >-
            az aigateway model-alias update -g rg-aigateway --gateway-name aigw-contoso -n chat-production --backend-models '[{"resourceId":"/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-aigateway/providers/Microsoft.ApiManagement/aigateways/aigw-contoso/workspaces/default/modelProviders/provider-contoso/models/model-mini","priority":1,"weight":1},{"resourceId":"/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-aigateway/providers/Microsoft.ApiManagement/aigateways/aigw-contoso/workspaces/default/modelProviders/provider-contoso/models/model-sol","priority":0,"weight":1}]'
    """,
    "aigateway model-alias delete": """
        type: command
        short-summary: Delete a callable model alias.
        long-summary: Reads the alias and its ETag, then deletes with If-Match. A stale version fails without retrying. Target model registrations, model providers and Foundry deployments are never deleted.
        examples:
        - name: Delete an alias.
          text: az aigateway model-alias delete -g rg-aigateway --gateway-name aigw-contoso -n chat-production
    """,
    "aigateway model policy": """
        type: group
        short-summary: Manage first-class token limit and cost limit policies on a model.
        long-summary: Policies are inline properties.policies[] on the model, not standalone resources. Every command here reads the model, keeps its ETag, and PATCHes only properties.policies with If-Match so unrelated and unknown policies are always preserved. Token-limit and cost-limit updates preserve omitted fields on existing policies.
        examples:
        - name: Configure a token limit and a monthly cost limit policy together.
          text: az aigateway model policy set -g rg-aigateway --gateway-name aigw-contoso --provider-name provider-contoso -n model-gpt4o --token-limit 10000 --cost-limit 100.50 --cost-period month
        - name: Show the policies configured on a model.
          text: az aigateway model policy list -g rg-aigateway --gateway-name aigw-contoso --provider-name provider-contoso -n model-gpt4o
    """,
    "aigateway model policy set": """
        type: command
        short-summary: Configure token limit and cost limit policies in one safe operation.
        long-summary: Requires at least one token-limit or cost-limit setting. Updates only supplied fields on existing policies, adds a missing policy, removes duplicate managed entries, and leaves other policies untouched. Policy mutations return the updated policies array, not the full model. Use raw --policies on model update for advanced duplicate policies of the same type.
        examples:
        - name: Set a token limit and a monthly cost limit policy together.
          text: az aigateway model policy set -g rg-aigateway --gateway-name aigw-contoso --provider-name provider-contoso -n model-gpt4o --token-limit 10000 --cost-limit 100.50 --cost-period month
        - name: Set an hourly, per-IP-address token limit without changing other policies.
          text: az aigateway model policy set -g rg-aigateway --gateway-name aigw-contoso --provider-name provider-contoso -n model-gpt4o --token-limit 5000 --token-period hour --token-counter-key Identity IPAddress
    """,
    "aigateway model policy set-token-limit": """
        type: command
        short-summary: Configure the first-class token limit policy on a model.
        long-summary: When creating a token-limit policy, defaults to period minute and counter key Identity. For an existing policy, the command warns that the token limit will be updated; only supplied fields change, and omitted period, counterKey, and count are preserved. Returns the updated policies array. Use --counter-key or --token-counter-key and repeat values to use multiple counter dimensions.
        examples:
        - name: Limit a model to 10,000 tokens per minute for each identity.
          text: az aigateway model policy set-token-limit -g rg-aigateway --gateway-name aigw-contoso --provider-name provider-contoso -n model-gpt4o --token-limit 10000
        - name: Limit a model to 5,000 tokens per hour for each client IP address.
          text: az aigateway model policy set-token-limit -g rg-aigateway --gateway-name aigw-contoso --provider-name provider-contoso -n model-gpt4o --token-limit 5000 --token-period hour --counter-key Identity IPAddress
    """,
    "aigateway model policy set-cost-limit": """
        type: command
        short-summary: Configure or partially update the first-class cost limit policy on a model.
        long-summary: Use --amount and --period when creating a policy. Updates to an existing policy preserve omitted fields, including its id and overrides.
        examples:
        - name: Set a monthly cost limit.
          text: az aigateway model policy set-cost-limit -g rg-aigateway --gateway-name aigw-contoso --provider-name provider-contoso -n model-gpt4o --amount 100.50 --period month
    """,
    "aigateway model policy list": """
        type: command
        short-summary: Show the policies configured on a model registration.
        long-summary: Returns only the properties.policies array. It does not expose unrelated model fields.
        examples:
        - name: List the policies configured on a model.
          text: az aigateway model policy list -g rg-aigateway --gateway-name aigw-contoso --provider-name provider-contoso -n model-gpt4o
    """,
    "aigateway model policy remove": """
        type: command
        short-summary: Remove first-class token limit or cost limit policies from a model.
        long-summary: Supply one or more removal flags. Preserves every other policy, including unknown policy types.
        examples:
        - name: Remove both first-class policies from a model.
          text: az aigateway model policy remove -g rg-aigateway --gateway-name aigw-contoso --provider-name provider-contoso -n model-gpt4o --remove-token-limit true --remove-cost-limit true
        - name: Remove only the token limit policy.
          text: az aigateway model policy remove -g rg-aigateway --gateway-name aigw-contoso --provider-name provider-contoso -n model-gpt4o --remove-token-limit true
    """,
    "aigateway policy": """
        type: group
        short-summary: Manage gateway-wide policies.
        long-summary: Gateway policies apply across the gateway. The CLI reads and updates the gateway policy array while preserving unrelated entries; if the service returns an ETag, the CLI sends it with If-Match. The service contract does not guarantee conditional-write support, so concurrent changes may still be overwritten.
        examples:
        - name: Set a gateway-wide token limit.
          text: az aigateway policy set-token-limit -g rg-aigateway --gateway-name aigw-contoso --token-limit 10000
    """,
    "aigateway policy list": """
        type: command
        short-summary: List gateway-wide policies.
        long-summary: Returns only the gateway-wide policy array.
        examples:
        - name: List gateway-wide policies.
          text: az aigateway policy list -g rg-aigateway --gateway-name aigw-contoso
    """,
    "aigateway policy set": """
        type: command
        short-summary: Set one or more gateway-wide policies.
        long-summary: Supply at least one token limit, cost limit, request rate limit, or IP filter setting. Partial updates preserve omitted fields on existing tokenLimit and costLimit policies.
        examples:
        - name: Set a gateway token limit and request rate limit policy.
          text: az aigateway policy set -g rg-aigateway --gateway-name aigw-contoso --token-limit 10000 --rate-limit 100 --rate-period minute
    """,
    "aigateway policy set-token-limit": """
        type: command
        short-summary: Configure or partially update the gateway token limit.
        long-summary: When creating a policy, period defaults to minute and counterKey defaults to Identity. On an existing policy, only supplied fields change.
        examples:
        - name: Set a gateway token limit.
          text: az aigateway policy set-token-limit -g rg-aigateway --gateway-name aigw-contoso --token-limit 10000
    """,
    "aigateway policy set-cost-limit": """
        type: command
        short-summary: Configure or partially update the gateway cost limit.
        examples:
        - name: Set a monthly gateway cost limit.
          text: az aigateway policy set-cost-limit -g rg-aigateway --gateway-name aigw-contoso --amount 100.50 --period month
    """,
    "aigateway policy set-rate-limit": """
        type: command
        short-summary: Configure the gateway request rate limit.
        examples:
        - name: Limit the gateway to 100 requests per minute.
          text: az aigateway policy set-rate-limit -g rg-aigateway --gateway-name aigw-contoso --rate-limit 100 --rate-period minute
    """,
    "aigateway policy set-ip-filter": """
        type: command
        short-summary: Configure the gateway IP filter.
        examples:
        - name: Allow requests from selected IP ranges.
          text: az aigateway policy set-ip-filter -g rg-aigateway --gateway-name aigw-contoso --ip-filter-mode allow --ip-addresses 192.0.2.0/24
    """,
    "aigateway policy remove": """
        type: command
        short-summary: Remove selected gateway-wide policies.
        long-summary: Select one or more --remove-* options. Policies not selected for removal are preserved.
        examples:
        - name: Remove the gateway cost limit.
          text: az aigateway policy remove -g rg-aigateway --gateway-name aigw-contoso --remove-cost-limit true
    """,
    "aigateway model-provider": """
        type: group
        short-summary: Manage model provider registrations in an Azure AI Gateway.
        long-summary: One Foundry provider represents one Cognitive Services account and every model registration sourced from it. Use az aigateway model-provider create --foundry-resource-id to create only the Foundry provider and its RBAC, or az aigateway model-provider import --foundry-resource-id (or create --import-models) to also bulk-import every current deployment under that provider.
        examples:
        - name: List all model provider registrations.
          text: az aigateway model-provider list -g rg-aigateway --gateway-name aigw-contoso
        - name: Show one model provider registration.
          text: az aigateway model-provider show -g rg-aigateway --gateway-name aigw-contoso -n provider-contoso
    """,
    "aigateway model-provider create": """
        type: command
        short-summary: Create a model provider registration.
        long-summary: With --foundry-resource-id, validates the account, enables the gateway system identity, grants Foundry User at account scope, and creates or updates one Foundry provider (defaulting --name and --display-name to the account name), returning the model-provider resource. Pass --import-models to also discover every current deployment and register each one under its deployment name, returning the import summary (--import-models cannot be combined with --kind, --display-name, or --description). Also supports piped JSON from az cognitiveservices account list or show via stdin. For low-level registration, use --name, --kind, and --custom or --foundry. The provider object accepts endpoint as a URL string or as `{\"url\":\"...\"}`. GA authentication uses top-level --authentication; nested preview authentication remains accepted for compatibility. Secret values are redacted from output; supply API keys through an environment variable instead of a literal value in shell history.
        examples:
        - name: Create a Foundry provider with managed identity and RBAC without importing deployments.
          text: az aigateway model-provider create -g rg-aigateway --gateway-name aigw-contoso --foundry-resource-id /subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-ai/providers/Microsoft.CognitiveServices/accounts/contoso-ai
        - name: Create a custom provider using an API key from an environment variable.
          text: >-
            az aigateway model-provider create -g rg-aigateway --gateway-name aigw-contoso -n provider-custom --kind Custom --custom '{"endpoint":{"url":"https://models.contoso.com/"}}' --authentication "{\\\"headers\\\":[{\\\"name\\\":\\\"api-key\\\",\\\"value\\\":\\\"${AI_PROVIDER_API_KEY}\\\"}]}"
    """,
    "aigateway model-provider import": """
        type: command
        short-summary: Bulk-import a Foundry account and all of its deployments.
        long-summary: Validates the Foundry account, enables the gateway system identity, grants Foundry User at account scope, creates or reuses one provider named after the account (or --name), discovers every current deployment, and registers each one under its deployment name. Existing registrations in the target provider are left unchanged when they reference the same deployment; a conflicting registration in that provider is rejected before identity, role, or provider mutations. The same model name under another provider is allowed. Other failures can leave earlier successful model writes in place. Repeated execution is idempotent. Also supports piped JSON from az cognitiveservices account list or show via stdin.
        examples:
        - name: Bulk-import every current deployment from a Foundry account.
          text: az aigateway model-provider import -g rg-aigateway --gateway-name aigw-contoso --foundry-resource-id /subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-ai/providers/Microsoft.CognitiveServices/accounts/contoso-ai
        - name: Bulk-import a Foundry account under an explicit provider name.
          text: az aigateway model-provider import -g rg-aigateway --gateway-name aigw-contoso -n provider-contoso --foundry-resource-id /subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-ai/providers/Microsoft.CognitiveServices/accounts/contoso-ai
    """,
    "aigateway model-provider delete": """
        type: command
        short-summary: Delete a model provider registration.
        long-summary: Deletion is permanent and can break model registrations that reference this provider. The downstream model service is not deleted.
        examples:
        - name: Delete a provider after confirming interactively.
          text: az aigateway model-provider delete -g rg-aigateway --gateway-name aigw-contoso -n provider-contoso
        - name: Delete a provider without a confirmation prompt.
          text: az aigateway model-provider delete -g rg-aigateway --gateway-name aigw-contoso -n provider-contoso --yes
    """,
    "aigateway model-provider list": """
        type: command
        short-summary: List model provider registrations in an Azure AI Gateway.
        long-summary: Secret values are redacted from output.
        examples:
        - name: List all model provider registrations.
          text: az aigateway model-provider list -g rg-aigateway --gateway-name aigw-contoso
        - name: Return the first 20 model provider registrations.
          text: az aigateway model-provider list -g rg-aigateway --gateway-name aigw-contoso --max-items 20
    """,
    "aigateway model-provider show": """
        type: command
        short-summary: Show a model provider registration.
        long-summary: Secret values are redacted from output.
        examples:
        - name: Show a model provider registration.
          text: az aigateway model-provider show -g rg-aigateway --gateway-name aigw-contoso -n provider-contoso
    """,
    "aigateway model-provider sync": """
        type: command
        short-summary: Reconcile a Foundry provider's gateway model registrations.
        long-summary: Discovers all current Foundry deployments, plans missing registrations and stale model deletions, and preserves existing matching models and their policies. Use --dry-run to inspect the plan without changes. Applying requires confirmation or --yes and rechecks discovery before sending sequential writes. --create-default-aliases creates missing 1:1 aliases for synced models on new-RP gateways only. Stale models still targeted by aliases must be retargeted or unbound first. Custom providers require a confirmed upstream discovery contract and are rejected before writes. This is explicit client-side reconciliation, not an atomic server transaction; earlier writes remain if a later operation fails. Foundry deployments, identity, roles, and the provider itself are never deleted or changed.
        examples:
        - name: Preview missing models and stale gateway registrations.
          text: az aigateway model-provider sync -g rg-aigateway --gateway-name aigw-contoso -n provider-contoso --dry-run
        - name: Confirm synchronization and create missing default aliases.
          text: az aigateway model-provider sync -g rg-aigateway --gateway-name aigw-contoso -n provider-contoso --create-default-aliases --yes
    """,
    "aigateway model-provider update": """
        type: command
        short-summary: Update a model provider registration.
        long-summary: Top-level fields are patched independently. The CLI merges supplied --foundry or --custom fields with the current configuration before PATCH. The provider object accepts endpoint as a URL string or as `{\"url\":\"...\"}`. Use top-level --authentication for the GA shape; nested preview authentication remains accepted, but the two forms cannot be combined. Changing authentication kinds requires a complete authentication object. Pass each JSON object as one shell argument, using quoting appropriate for your shell. Secret values, including custom API keys, are redacted from output; supply secret-bearing input through environment variables.
        examples:
        - name: Change the display name of a provider.
          text: az aigateway model-provider update -g rg-aigateway --gateway-name aigw-contoso -n provider-contoso --display-name "Contoso production models"
        - name: Change a Foundry provider endpoint while preserving its managed identity configuration.
          text: >-
            az aigateway model-provider update -g rg-aigateway --gateway-name aigw-contoso -n provider-contoso --foundry '{"endpoint":{"url":"https://contoso-ai-2.openai.azure.com/"},"resourceIds":["/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-ai/providers/Microsoft.CognitiveServices/accounts/contoso-ai-2"]}' --authentication '{"managedIdentity":{"resource":"https://cognitiveservices.azure.com/"}}'
    """,
    "aigateway telemetry-exporter": """
        type: group
        short-summary: Manage telemetry exporters on the default workspace.
        examples:
        - name: List telemetry exporters.
          text: az aigateway telemetry-exporter list -g rg-aigateway --gateway-name aigw-contoso
        - name: Create an Application Insights exporter.
          text: az aigateway telemetry-exporter create -g rg-aigateway --gateway-name aigw-contoso --kind ApplicationInsights --application-insights '{"connectionString":"<connection-string>"}'
    """,
    "aigateway telemetry-exporter list": """
        type: command
        short-summary: List telemetry exporters on the default workspace.
        long-summary: Secret values are redacted from output.
        examples:
        - name: List telemetry exporters.
          text: az aigateway telemetry-exporter list -g rg-aigateway --gateway-name aigw-contoso
    """,
    "aigateway telemetry-exporter create": """
        type: command
        short-summary: Create a telemetry exporter on the default workspace.
        long-summary: Defaults --name to appinsights. Provide the settings object for the selected --kind. Secret values are redacted from output.
        examples:
        - name: Create an Application Insights exporter.
          text: az aigateway telemetry-exporter create -g rg-aigateway --gateway-name aigw-contoso --kind ApplicationInsights --application-insights '{"connectionString":"<connection-string>"}'
        - name: Create an OpenTelemetry traces exporter.
          text: az aigateway telemetry-exporter create -g rg-aigateway --gateway-name aigw-contoso -n otel-default --kind OpenTelemetry --open-telemetry '{"tracesEndpoint":"https://otel.contoso.com/v1/traces"}'
    """,
    "aigateway telemetry-exporter update": """
        type: command
        short-summary: Update a telemetry exporter on the default workspace.
        long-summary: Supply at least one exporter setting. Secret values are redacted from output.
        examples:
        - name: Update the OpenTelemetry traces endpoint.
          text: az aigateway telemetry-exporter update -g rg-aigateway --gateway-name aigw-contoso -n appinsights --kind OpenTelemetry --open-telemetry '{"tracesEndpoint":"https://otel.contoso.com/v1/traces"}'
    """,
    "aigateway telemetry-exporter show": """
        type: command
        short-summary: Show a telemetry exporter on the default workspace.
        long-summary: Secret values are redacted from output.
        examples:
        - name: Show the Application Insights exporter.
          text: az aigateway telemetry-exporter show -g rg-aigateway --gateway-name aigw-contoso -n appinsights
    """,
    "aigateway telemetry-exporter delete": """
        type: command
        short-summary: Delete a telemetry exporter from the default workspace.
        examples:
        - name: Delete a telemetry exporter.
          text: az aigateway telemetry-exporter delete -g rg-aigateway --gateway-name aigw-contoso -n appinsights
    """,
    "aigateway mcp": """
        type: group
        short-summary: Manage MCP server registrations in an Azure AI Gateway.
        examples:
        - name: List all MCP server registrations.
          text: az aigateway mcp list -g rg-aigateway --gateway-name aigw-contoso
        - name: Show one MCP server registration.
          text: az aigateway mcp show -g rg-aigateway --gateway-name aigw-contoso -n mcp-weather
    """,
    "aigateway mcp authorize": """
        type: command
        short-summary: Start OAuth authorization for a persisted MCP endpoint.
        long-summary: Starts the authorization-code flow configured on a persisted MCP endpoint and returns the login link, its redirect URI, and its expiry. When the tool server has a single endpoint or a single OAuth2 endpoint, --endpoint-id is optional and defaults to that endpoint; otherwise pass the endpoint ID or namespace returned by az aigateway mcp show. The login link is secret material, so HTTP request and response tracing is disabled for the operation, including when --debug is supplied.
        examples:
        - name: Get a login link for a single-source OAuth MCP server.
          text: az aigateway mcp authorize -g rg-aigateway --gateway-name aigw-contoso --tool-server-name mcp-crm
        - name: Get a login link for a specific configured OAuth endpoint.
          text: az aigateway mcp authorize -g rg-aigateway --gateway-name aigw-contoso --tool-server-name mcp-crm --endpoint-id 00000000-0000-0000-0000-000000000000
    """,
    "aigateway mcp list": """
        type: command
        short-summary: List MCP server registrations in an Azure AI Gateway.
        long-summary: Secret values are redacted from output.
        examples:
        - name: List all MCP server registrations.
          text: az aigateway mcp list -g rg-aigateway --gateway-name aigw-contoso
        - name: Return the first 20 MCP server registrations.
          text: az aigateway mcp list -g rg-aigateway --gateway-name aigw-contoso --max-items 20
    """,
    "aigateway mcp create": """
        type: command
        short-summary: Create an MCP server registration with one or more endpoints.
        long-summary: Creates a gateway ToolServer registration for an existing MCP endpoint. Register a single MCP backend directly with --url (plus optional --transport, --namespace, --tools, and --credentials) or --open-api, or pass --endpoints (inline JSON or @endpoints.json) to register multiple sources at once. Use --allow-list and --blocked (--block-list) to filter namespace-prefixed tool names or glob patterns (`<namespace>_<toolName>`, for example `learn_*`) at the tool-server level; pass `--allow-list null` on update to clear an allow-list and expose all tools (`"[]"` allows zero tools). When --namespace is omitted for a single source, it defaults to --name. With the single-source flags, --failure-mode failOpen or failClosed sets that endpoint's mode; it is rejected with --endpoints and must agree with --required when both are supplied. Performs a best-effort GET-before-PUT existence check and refuses to replace a registration that already exists; use az aigateway mcp update or az aigateway mcp source for mutations. APIM does not yet enforce atomic If-None-Match creation, so another client can still create the same name between the GET and PUT. Secret values are redacted from output.
        examples:
        - name: Create a public streamable HTTP MCP server registration using first-class flags and tool filtering.
          text: az aigateway mcp create -g rg-aigateway --gateway-name aigw-contoso -n learn --url https://learn.microsoft.com/api/mcp --allow-list "learn_*" --blocked "learn_delete_*"
        - name: Create an MCP server registration with multiple sources from a JSON payload or @endpoints.json.
          text: >-
            az aigateway mcp create -g rg-aigateway --gateway-name aigw-contoso -n mcp-weather --endpoints '[{"kind":"mcp","namespace":"weather","mcp":{"transport":"streamableHttp","url":"https://weather.contoso.com/mcp"}}]'
    """,
    "aigateway mcp show": """
        type: command
        short-summary: Show an MCP server registration.
        long-summary: Secret values are redacted from output.
        examples:
        - name: Show an MCP server registration.
          text: az aigateway mcp show -g rg-aigateway --gateway-name aigw-contoso -n mcp-weather
    """,
    "aigateway mcp delete": """
        type: command
        short-summary: Delete an MCP server registration from an Azure AI Gateway.
        long-summary: Deletes the gateway ToolServer registration. Deletion is permanent and can break gateway clients. The remote MCP server is not deleted.
        examples:
        - name: Delete an MCP server registration after confirming interactively.
          text: az aigateway mcp delete -g rg-aigateway --gateway-name aigw-contoso -n mcp-weather
        - name: Delete an MCP server registration without a confirmation prompt.
          text: az aigateway mcp delete -g rg-aigateway --gateway-name aigw-contoso -n mcp-weather --yes
    """,
    "aigateway mcp update": """
        type: command
        short-summary: Update an MCP server registration.
        long-summary: This PATCH operation changes only the supplied properties, and secret values are redacted from output. Nonempty --policies input replaces matching type/id policies and preserves unrelated policies; pass `[]` to clear all policies. Use --replace-policies with --policies for an intentional full-array replacement, including duplicate policy types. Redacted values copied from CLI output are restored from the current policy when possible and rejected when they cannot be recovered; full replacement rejects redacted placeholders. Use --access-state Active or Blocked to control GA MCP server access. Tool filter patterns in --allow-list and --blocked (--block-list) are evaluated against namespace-prefixed tool names (`<namespace>_<toolName>`, for example `weather_*`); pass `--allow-list null` to clear a previously configured allow-list and expose all tools (`"[]"` allows zero tools), and `--blocked "[]"` (or `null`) to clear blocked tools. The current service rejects failureMode in partial updates, so --failure-mode is not supported. Supplying --endpoints replaces the entire endpoint collection; use az aigateway mcp source add or remove to change one source at a time. Supply secret-bearing input through environment variables.
        examples:
        - name: Change the display name of an MCP server registration.
          text: az aigateway mcp update -g rg-aigateway --gateway-name aigw-contoso -n mcp-weather --display-name "Weather tools"
        - name: Update the allowed and blocked tool patterns on an MCP server registration.
          text: az aigateway mcp update -g rg-aigateway --gateway-name aigw-contoso -n mcp-weather --allow-list "weather_*" --blocked "weather_admin_*"
        - name: Clear the allow-list and block-list on an MCP server registration.
          text: az aigateway mcp update -g rg-aigateway --gateway-name aigw-contoso -n mcp-weather --allow-list null --blocked "[]"
    """,
    "aigateway mcp source": """
        type: group
        short-summary: Manage individual backend MCP sources on an MCP server registration.
        examples:
        - name: List the sources configured on an MCP server registration.
          text: az aigateway mcp source list -g rg-aigateway --gateway-name aigw-contoso --tool-server-name mcp-weather
        - name: Add one source without retyping the rest of the endpoint array.
          text: az aigateway mcp source add -g rg-aigateway --gateway-name aigw-contoso --tool-server-name mcp-weather --namespace forecast --kind mcp --url https://forecast.contoso.com/mcp
    """,
    "aigateway mcp source add": """
        type: command
        short-summary: Add one backend MCP source to an MCP server registration.
        long-summary: GETs the registration, reads its ETag, appends the new source to the existing sources in place, and PATCHes only properties.endpoints with If-Match so a concurrent edit is rejected instead of silently overwritten. Fails if a source with the same --namespace already exists. Secret values are redacted from output.
        examples:
        - name: Add a streamable HTTP MCP source.
          text: az aigateway mcp source add -g rg-aigateway --gateway-name aigw-contoso --tool-server-name mcp-weather --namespace forecast --kind mcp --url https://forecast.contoso.com/mcp
        - name: Add a header-authenticated source.
          text: az aigateway mcp source add -g rg-aigateway --gateway-name aigw-contoso --tool-server-name mcp-weather --namespace crm --kind mcp --url https://crm.contoso.com/mcp --credentials '{"type":"header","headers":{"X-Api-Key":["${AI_PROVIDER_API_KEY}"]}}'
    """,
    "aigateway mcp source list": """
        type: command
        short-summary: List the backend MCP sources on an MCP server registration.
        long-summary: Secret values are redacted from output.
        examples:
        - name: List the sources configured on an MCP server registration.
          text: az aigateway mcp source list -g rg-aigateway --gateway-name aigw-contoso --tool-server-name mcp-weather
    """,
    "aigateway mcp source remove": """
        type: command
        short-summary: Remove one backend MCP source from an MCP server registration.
        long-summary: GETs the registration, reads its ETag, drops only the source with the given --namespace, and PATCHes only properties.endpoints with If-Match so a concurrent edit is rejected instead of silently overwritten. Fails if that namespace is not found or is the only remaining source.
        examples:
        - name: Remove a source by namespace.
          text: az aigateway mcp source remove -g rg-aigateway --gateway-name aigw-contoso --tool-server-name mcp-weather --namespace forecast
    """,
    "aigateway mcp oauth": """
        type: group
        short-summary: Deprecated. Use az aigateway mcp authorize instead.
        long-summary: Superseded by 'az aigateway mcp authorize'. This hidden group is retained so existing scripts keep working.
        examples:
        - name: Get an OAuth login link through the deprecated alias.
          text: az aigateway mcp oauth get-login-link -g rg-aigateway --gateway-name aigw-contoso --tool-server-name mcp-crm --endpoint-id 00000000-0000-0000-0000-000000000000
    """,
    "aigateway mcp oauth get-login-link": """
        type: command
        short-summary: Deprecated. Use az aigateway mcp authorize instead.
        long-summary: Superseded by 'az aigateway mcp authorize', which this command is a hidden alias of. Behavior is unchanged.
        examples:
        - name: Get the login link through the deprecated alias.
          text: az aigateway mcp oauth get-login-link -g rg-aigateway --gateway-name aigw-contoso --tool-server-name mcp-crm --endpoint-id 00000000-0000-0000-0000-000000000000
    """,
}


AIG_HELP_ENTRIES = {
    ("aig" if name == "aigateway" else f"aig {name[len('aigateway '):]}"): (
        text.replace("az aigateway", "az aig")
    )
    for name, text in HELP_ENTRIES.items()
}


def load_help(loader=None):
    """Apply help after generated AAZ registrations have loaded."""
    helps.update(HELP_ENTRIES)
    helps.update(AIG_HELP_ENTRIES)
    if loader is None:
        return

    import yaml

    all_help_entries = {**HELP_ENTRIES, **AIG_HELP_ENTRIES}
    for table in (loader.command_group_table, loader.command_table):
        for name, command in table.items():
            if name in all_help_entries:
                command.help = yaml.safe_load(all_help_entries[name])


load_help()
