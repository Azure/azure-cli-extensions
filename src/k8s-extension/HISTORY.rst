.. :changelog:

Release History
===============
1.10.0
+++++++++++++++++++
* Microsoft.ChaosStudio: optionally require the expected Workspace Connection endpoint before subscriber activation, without overriding the assigned endpoint.
* Microsoft.ChaosStudio: support guarded resume of a completed, disabled bootstrap that matches the original install ID and configuration.
* Microsoft.ChaosStudio: the installer again makes no Kubernetes API request, as in 1.9.4. It uses normal Azure CLI authentication and Azure Resource Manager, and no longer needs AKS user credentials, ``kubelogin`` or a route to the API server. Fresh installs pass ``namespaceLifecycle.createdByInstall=false``; persisted values are kept, and callers can't set it in any letter case. Uninstall still retains namespaces.
* Microsoft.ChaosStudio: guarded installs require the persisted ``experiments.targetNamespaces`` entries to exactly match the request at the bootstrap readback, on resume, before activation and after a synchronous activation completes; ``--no-wait`` still returns after submitting activation, without that final readback. Ordinary reruns still compare only the settings they supply.
* Microsoft.ChaosStudio: guarded create, resume and update share one resume-eligibility check and give one state-specific message, without retry or adoption advice that guarded mode would refuse.
* Microsoft.ChaosStudio: an HTTP 403 on the one-time built-in role assignment stops create or update before any extension write and names ``Microsoft.Authorization/roleAssignments/write``, noting that deny assignments, conditions or policy can also deny it. There's no fallback to the legacy assignment.
* Microsoft.KubernetesInventory.Sync: pass ``importGrafana=true`` and ``grafanaResourceId=<Azure Managed Grafana resource ID>`` in ``configuration-settings`` to import the Grafana dashboards packaged in that version's Helm chart.
* Microsoft.virtualnodes: block deletion while any Pod objects, including completed or terminating Pods, remain assigned to the extension's virtual Nodes.
* Microsoft.virtualnodes: deletion now requires AKS user credentials (``Microsoft.ContainerService/managedClusters/listClusterUserCredential/action``), connectivity to the Kubernetes API, kubelogin for Entra clusters, and Kubernetes authorization to list Nodes, StatefulSets across namespaces, and Pods across namespaces.
* Microsoft.virtualnodes: normalize Helm release names to lowercase during uninstall checks so mixed-case extension names do not bypass the assigned-Pod check.

1.9.5
+++++++++++++++++++
* Microsoft.ChaosStudio: intentionally retain release namespaces and their remaining Kubernetes resources on uninstall. Automatic namespace removal and its fenced/recoverable cleanup contract are deferred, not claimed as clean-namespace or GA cleanup acceptance.
* Microsoft.ChaosStudio: validate and retain immutable legacy-role cleanup IDs before any teardown, and reconcile the built-in assignment after a pending active installation completes successfully.
* Microsoft.ChaosStudio: assign the built-in Chaos Kubernetes Extension Operator role instead of provisioning or validating custom roles. Create and update add a separate built-in assignment; existing owned legacy assignments stay until uninstall to avoid interrupting authorization during migration. Delete removes both owned assignments but never role definitions.
* Microsoft.ChaosStudio: retain namespace creation metadata for compatible charts. Uninstall does not evaluate ownership markers or remove namespaces.
* Microsoft.ChaosStudio: record namespace creation ownership before bootstrap and preserve it on resumed installs. Callers can't override namespaceLifecycle.createdByInstall.
* Microsoft.ChaosStudio: require confirmed raw synchronous extension deletion success even when the CLI progress helper suppresses a failed HTTP 404 poller result. An absent ARM extension does not imply namespace absence or resume Kubernetes cleanup.
* Microsoft.ChaosStudio: the bounded installation namespace check uses AKS user credentials and namespace GET, not the current kube context or admin credentials. Uninstall adds no post-delete credential, inventory, namespace DELETE or finalization operation. Engine-name reclamation and deleting the chaosengines CRD while engines remain aren't implemented.
* Microsoft.ChaosStudio: normalize fetched kubelogin exec users to the signed-in Azure CLI identity, and report namespace-inspection connection failures and timeouts with installation retry guidance rather than treating them as absence.
* Fix extension installation on 32-bit Windows Azure CLI by allowing compatible Kubernetes and Oras dependency versions (``kubernetes>=24.2.0,<36`` and ``oras>=0.2.25,<0.3``) instead of requiring their older exact pins.

1.9.4
+++++++++++++++++++
* Microsoft.ChaosStudio: create the workspace operator role with a per-subscription role ID and name so installs in more than one subscription of a tenant no longer fail with RoleDefinitionWithSameNameExists. Existing roles named 'Chaos Studio Kubernetes Operator' are still reused, and explicit roles may have any name.
* Microsoft.ChaosStudio: detect AKS Deployment Safeguards at Enforce and set chaosDaemon.enabled=false unless the release namespace is excluded, with a warning about which faults are unavailable. Install and update now need Microsoft.ContainerService/deploymentSafeguards/read on the cluster (included in Reader), and the Safeguards check runs before any role definition or assignment is written.

1.9.3
+++++++++++++++++++
* Reject unsupported Fleet extension types before sending extension create, update, or discovery requests.

1.9.2
+++++++++++++++++++
* Microsoft.ChaosStudio: pass --version through to the extension service; default to the latest registered version instead of pinning chart 0.1.6.

1.9.1
+++++++++++++++++++
* Add Fleet support for Kubernetes extension and cluster-scoped extension type commands.

1.9.0
+++++++++++++++++++
* Add Microsoft.ChaosStudio partner customization for AKS workspace connectivity and owned prerequisite lifecycle management.

1.8.1
+++++++++++++++++++
* Add WI validation and new allowed network policy setting for Microsoft.virtualnodes AKS Extension.

1.8.0
+++++++++++++++++++
* Migrate Extensions api-version to 2025-03-01 and bump extension version to 1.8.0.
* Add new partner extension for VirtualNodes.
* Update partner extensions to support autoUpgradeMode option.

1.7.0
+++++++++++++++++++
* Added the `az k8s-extension troubleshoot` command to simplify log collection and diagnostics for extensions.

1.6.7
+++++++++++++++++++
* microsoft.azuremonitor.containers: Extend ContainerInsights Extension for high log scale mode support.

1.6.6
++++++++++++++++++
* microsoft.entraworkloadiam: Remove code that is no longer in use.

1.6.5
++++++++++++++++++
* microsoft.dataprotection.kubernetes: Add support for 'DisableInformerCache' configuration.
* microsoft.azuremonitor.containers.metrics: Simplify logic and enable correct recording rule groups for managed prom extension

1.6.4
++++++++++++++++++
* microsoft.azuremonitor.containers.metrics: Update default region for azure monitor metrics extension in mooncake.
* microsoft.dataprotection.kubernetes: Strip user input, add provision for updating resource requests.

1.6.3
++++++++++++++++++
* Do not attempt to register Microsoft.Monitor and Microsoft.Dashboard resource providers if they are already registered.

1.6.2
++++++++++++++++++
* microsoft.workloadiam: Enhanced security by utilizing protected configuration settings for the join token instead of regular configuration settings.
* microsoft.azuremonitor.containers.metrics: Expanded support to all clouds, excluding air-gapped environments, for microsoft.azuremonitor.containers.metrics in ARC clusters.
* Removed dependency on the msrestazure library.

1.6.1
++++++++++++++++++
* minor fixes to dataprotection aks ext CLI
* Rename WorkloadIAM to EntraWorkloadIAM

1.6.0
++++++++++++++++++
* AAD related changes in dataprotection aks ext CLI
* microsoft.azuremonitor.containers: Make containerlogv2 as default as true and remove region dependency for ARC
* microsoft.workloadiam: Refactor subcommand invocation

1.5.3
++++++++++++++++++
* Add WorkloadIAM extension support and tests.

1.5.2
++++++++++++++++++
* Update help text on configuration-settings and configuration-protected-settings properties.

1.5.1
++++++++++++++++++
* microsoft.kubernetes.azuredefender: Fixed installation bug where LogAnalytics Workspace details were not being fetched correctly.

1.5.0
++++++++++++++++++
* add support for extensionsType api
* Breaking change introduced with API version 2023-05-01 adds validation will begin rejecting calls (PUT and PATCH) that provide a version for the extension and also set autoUpgradeMinorVersion to true
* microsoft.openservicemesh: Update OSM-Arc version check for beta and CI tags

1.4.5
++++++++++++++++++
* fix bugs while dropping 'azure-mgmt-relay'

1.4.4
++++++++++++++++++
* drop 'azure-mgmt-relay' sdk dependency

1.4.3
++++++++++++++++++
* microsoft.azuremonitor.containers: Extend ContainerInsights Extension dataCollectionSettings with streams and containerlogv2 field. Also, add a kind tag in DCR creation for the ContainerInsights extension.
* microsoft.dapr: Use semver instead of packaging
* microsoft.azuremonitor.containers.metrics: update logic to sanitize cluster name for dc* objects
* microsoft.openservicemesh: Fix osm-arc version check for CI tags
* add support to skip provisioning of prerequisites for Azure Monitor K8s extensions

1.4.2
++++++++++++++++++
* microsoft.azuremonitor.containers: ContainerInsights Extension Managed Identity Auth Enabled by default

1.4.1
++++++++++++++++++
* microsoft.azureml.kubernetes: Fix sslSecret parameter in update operation
* microsoft.azuremonitor.containers.metrics : public preview support for managed prometheus in ARC clusters

1.4.0
++++++++++++++++++
* microsoft.dapr: Update version comparison logic to use semver based comparison
* microsoft.azuremonitor.containers: Make ContainerInsights DataCollectionRuleName consistent with portal and other onboarding clients

1.3.9
++++++++++++++++++
* Deprecating  --config-settings alias for --configuration-settings
* Deprecating  --configuration-protected-settings alias for --config-protected-settings
* Deprecating  --configuration-settings-file alias for --config-settings-file
* Deprecating  --configuration-protected-settings-file alias for --config-protected-file

1.3.8
++++++++++++++++++
* Fixes to address the bug with msi auth mode for azuremonitor-containers extension version >= 3.0.0
* microsoft.dapr: disable apply-CRDs hook if auto-upgrade is disabled
* microsoft.azuremonitor.containers: ContainerInsights Extension add dataCollectionSettings to configuration settings
* k8s-extension Adding GA api version 2022-11-01 exposing isSystemExtension and support

1.3.7
++++++++++++++++++
* microsoft.dapr: prompt user for existing dapr installation during extension create

1.3.6
++++++++++++++++++
* Update the api version and add tests for extension type calls
* Fix the TypeError: cf_k8s_extension() takes 1 positional argument but 2 were given while running all az k8s-extension extension-types commands
* microsoft.azuremonitor.containers: Update DCR creation to Clusters resource group instead of workspace
* microsoft.dataprotection.kubernetes: Authoring a new k8s partner extension for the BCDR solution of AKS clusters

1.3.5
++++++++++++++++++
* Use the api-version 2022-04-02-preview in the CLI command az k8s-extension extension-types list

1.3.4
++++++++++++++++++
* Fix to address the error TypeError: cf_k8s_extension() takes 1 positional argument but 2 were given while running command az k8s-extension extension-types list

1.3.3
++++++++++++++++++
* microsoft.azuremonitor.containers: add condition to use different api version for provisioned clusters

1.3.2
++++++++++++++++++
* Create identity for Appliances clusters

1.3.1
++++++++++++++++++
* microsoft.azureml.kubernetes: Always show TSG link for AzureMLKubernetes extension at the head.
* microsoft.azuremonitor.containers: add omsagent rename changes
* microsoft.azuremonitor.containers: fix script to support provisionedClusters

1.3.0
++++++++++++++++++
* Add support for provisionedClusters

1.2.6
++++++++++++++++++
* k8s-extension new sub command group for extension types

1.2.5
++++++++++++++++++
* microsoft.azuremonitor.containers: ContainerInsights Extension Managed Identity Auth Onboarding related bug fixes.
* microsoft.openservicemesh: Fix osm-arc installations for non-connectedClusters
* k8s-extension azuredefender namespace to mdc

1.2.4
++++++++++++++++++
* microsoft.azureml.kubernetes: Do not invoke `create_or_update` for already existed resources.
* microsoft.azuremonitor.containers: ContainerInsights Extension Managed Identity Auth Onboarding updates.

1.2.3
++++++++++++++++++
* Fix warning message returned on PATCH
* microsoft.azureml.kubernetes: remove deprecated warning message.
* microsoft.azureml.kubernetes: Use cluster scale to control clusterPurpose and inferenceRouterHA

1.2.2
++++++++++++++++++
* microsoft.azureml.kubernetes: Disable service bus by default, do not create relay for managed clusters.
* microsoft.azureml.kubernetes: Rename inferenceLoadBalancerHA to inferenceRouterHA and unify related logic.

1.2.1
++++++++++++++++++
* Provide no default values for Patch of Extension
* microsoft.azureml.kubernetes: clusterip

1.2.0
++++++++++++++++++
* microsoft.azureml.kubernetes: Update AzureMLKubernetes install parameters on inferenceRouterServiceType and internalLoadBalancerProvider
* microsoft.openservicemesh: Change extension validation logic osm-arc
* microsoft.azuremonitor.containers: Add Managed Identity Auth support for ContainerInsights Extension
* microsoft.azuremonitor.containers: Bring back containerInsights solution addition in MSI mode

1.1.0
++++++++++++++++++
* Migrate Extensions api-version to 2022-03-01
* microsoft.azureml.kubernetes: Remove inference private review warning message
* microsoft.openservicemesh: Enable System-assigned identity

1.0.4
++++++++++++++++++
* microsoft.azureml.kubernetes: Support SSL secret

1.0.3
++++++++++++++++++
* Remove identity creation for calls to Microsoft.ResourceConnector

1.0.2
++++++++++++++++++
* Update api-version for calls to Microsoft.ResourceConnector to 2021-10-31-preview
* Update api-version for calls to Microsoft.ContainerService to 2021-10-01
* Update api-version for calls to Microsoft.Kubernetes to 2021-10-01
* microsoft.azureml.kubernetes: Add one more prompt for amlarc extension update

1.0.1
++++++++++++++++++
* microsoft.azureml.kubernetes: Retrieve relay and service bus connection string when update the configuration protected settings of the extension.

1.0.0
++++++++++++++++++
* Switch to GA api-version of Extensions (2021-09-01)
* Support Extensions PATCH
* Enable Dapr extension type
* Enable ManagedClusters clusterType

0.7.1
++++++++++++++++++
* Fix DF resource manager endpoint check

0.7.0
++++++++++++++++++
* Enable identity by default for extensions
* Use custom delete confirmation for partners
* microsoft.azureml.kubernetes: Adding a flag for AKS to AMLARC migration and set up corresponding FE helm values
* microsoft.openservicemesh: Remove version requirement and auto upgrade minor version check
* Adds -t as alternative to --cluster-type

0.6.1
++++++++++++++++++
* Remove sending identity for clusters in Dogfood
* Provide fix for getting tested distros for microsoft.openservicemesh
* Add location to model for identity

0.6.0
++++++++++++++++++
* Update extension resource models to Track2

0.5.1
++++++++++++++++++
* Remove pyhelm dependency

0.5.0
++++++++++++++++++
* Add microsoft.openservicemesh customization to check distros
* Delete customization for partners

0.4.3
++++++++++++++++++
* Add SSL support for AzureML

0.4.2
++++++++++++++++++

* Hotfix servicebus namespace creation for Track 2 changes
* Change resource tag from 'amlk8s' to 'Azure Arc-enabled ML' in microsoft.azureml.kubernetes

0.4.1
++++++++++++++++++

* Add compatible logic for the track 2 migration of resource dependence

0.4.0
++++++++++++++++++

* Release customization for microsoft.openservicemesh

0.3.1
++++++++++++++++++

* Add provider registration to check to validations
* Only validate scoring fe settings when inference is enabled in microsoft.azureml.kubernetes

0.3.0
++++++++++++++++++

* Release customization for microsoft.azureml.kubernetes

0.2.1
++++++++++++++++++

* Remove `k8s-extension update` until PATCH is supported
* Improved logging for overwriting extension name with default

0.2.0
++++++++++++++++++

* Refactor for clear separation of extension-type specific customizations
* OpenServiceMesh customization.
* Fix clusterType of Microsoft.ResourceConnector resource
* Update clusterType validation to allow 'appliances'
* Update identity creation to use the appropriate parent resource's type and api-version
* Throw error if cluster type is not one of the 3 supported types
* Rename azuremonitor-containers extension type to microsoft.azuremonitor.containers
* Move CLI errors to non-deprecated error types
* Remove support for update

0.1.3
++++++++++++++++++

* Customization for microsoft.openservicemesh

0.1.2
++++++++++++++++++

* Add support for Arc Appliance cluster type

0.1.1
++++++++++++++++++
* Add support for microsoft-azure-defender extension type

0.1.0
++++++++++++++++++
* Initial release.
