Microsoft Azure CLI 'k8s-extension' Extension
=============================================

This package is for the 'k8s-extension' extension.
i.e. 'az k8s-extension'

This package includes the 'extension-types' subgroup.
i.e. 'az k8s-extension extension-types'

How to use
----------

Install this extension using the below CLI command:

.. code-block:: bash

    az extension add --name k8s-extension

Included Features
-----------------

Chaos Studio (private preview)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``Microsoft.ChaosStudio`` supports cluster-scoped AKS installations. Pass
``chaos-workspace-id=<workspace-resource-id>`` in ``--configuration-settings`` to
validate AKS Workload Identity, OIDC and Azure RBAC prerequisites and configure
the workspace identity role assignment and workspace connection. The workspace
must have a system-assigned identity or exactly one user-assigned identity.
The extension platform owns the subscriber identity and federation; the CLI
never creates, modifies or deletes them.

The partner installs into namespace ``chaos-infrastructure`` with automatic
upgrades disabled, and leaves the release train to the extension service default
(``stable``) unless ``--release-train`` is passed. ``--version`` is passed through
to the extension service; when it's omitted on create, the CLI asks the service
for the latest version registered for the cluster and release train. The CLI checks cluster/train registration
before workspace or extension writes, and update keeps the installed version
unless ``--version`` is passed. The chart must support the ``subscriber.enabled``
switch and platform Workload Identity. ``chaos-workspace-id`` is required.

One create command installs with the subscriber stopped, waits for completion,
reads ``aksAssignedIdentity.principalId`` and ``tenantId``, and reconciles the workspace
connection. A normal extension update then enables the subscriber with the
connection's returned ``dataPlaneEndpoint``, unchanged. No endpoint, region or
identity override is needed or accepted. ``--no-wait`` still waits for bootstrap;
it skips only the final activation wait.

Rerun the same create command after an interruption. The CLI observes an existing pending operation rather than submitting a changed PUT, resumes a completed bootstrap, and leaves an already active installation unchanged. Failures retain the extension, connection and workspace permissions for diagnosis and retry. Older manually provisioned identity installations aren't automatically migrated. An ordinary rerun compares only the settings it supplies with the persisted values.

Create and update assign the built-in ``Chaos Kubernetes Extension Operator``
role (``681440c1-3630-4424-a530-0305ac721cfd``) to the workspace identity at cluster
scope. They don't read, create or validate custom role definitions, and the
installer no longer needs role-definition write permission.
The built-in grants extension, managed-cluster and Deployment Safeguards reads,
plus ServiceAccount impersonation and pod reads.

Existing installations get a separate deterministic built-in assignment, including
when the same create command is rerun on an active installation. The CLI keeps its
owned legacy assignment until uninstall so migration doesn't remove working
authorization while the new assignment propagates. The old
``chaos-existing-role-definition-id`` setting no longer selects the assigned role;
its persisted value only identifies an older owned assignment for cleanup.
The value is validated before installation or updates and is immutable once
installed; updates cannot add it or replace the original cleanup ID. Invalid
persisted cleanup metadata stops uninstall before the connection or owned role
assignments are deleted. The CLI does not guess the original role; that state
requires owner-led repair from the installation record.
An active create rerun that waits for a pending operation reconciles the built-in
assignment after successful completion too; pending ``--no-wait`` calls and failed
operations do not add an assignment.
Updates retain existing configuration and reconcile prerequisites. Changing the
workspace or release namespace requires deleting and recreating the extension.
Delete removes the matching owned connection before both deterministic owned
workspace role assignments (built-in and legacy); it preserves all role definitions and resources that fail
ownership checks. Platform identity cleanup remains part of extension deletion.

Adding the built-in assignment to an installation created by 1.9.4 or earlier is a one-time migration on its first create rerun or update. It needs ``Microsoft.Authorization/roleAssignments/write`` at cluster scope even when no CLI argument changes. If ARM returns HTTP 403, the command stops before any extension write and keeps the legacy assignment; it doesn't skip the assignment or fall back to the legacy grant. A 403 can also come from a deny assignment, role condition or policy. Have an operator who is allowed that write run the same command; later reruns and updates find the assignment and don't write it again.

Guarded installation
^^^^^^^^^^^^^^^^^^^^

``--chaos-expected-endpoint <https-origin>`` refuses activation unless the Workspace Connection returns exactly that ``dataPlaneEndpoint``; it never overrides the assigned endpoint. ``--chaos-install-id <lowercase-uuidv4>`` requires the expected endpoint and records the ID on the bootstrap. Guarded mode never adopts other resources:

* Only ``--chaos-resume-install`` with the same ID and inputs continues a guarded install, and only from a completed (``Succeeded``), disabled bootstrap with auto-upgrade off, no ``subscriber.serverEndpoint``, and matching extension and install IDs.
* The persisted ``experiments.targetNamespaces`` entries must exactly match the request at the bootstrap readback, on resume, before activation and, when the command waits for activation, after it completes. Added, omitted or changed entries stop the command. With ``--no-wait`` the command returns after submitting activation, without that final readback.
* Create, resume and update give one message for any other state: a failed or canceled operation isn't retried, a pending one isn't waited for or replaced, and an active installation is changed with ``az k8s-extension update``. Inspect the extension with ``az k8s-extension show``; recovering a failed guarded install is an operator decision.

Namespace ownership and retention
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

The CLI doesn't request cluster credentials or call the Kubernetes API. Without that evidence, a fresh install passes ``namespaceLifecycle.createdByInstall=false``, so a compatible chart doesn't record that the install created the release namespace. Existing installations keep their persisted value: ``true`` from 1.9.5 stays ``true`` on reruns, resumes and updates, and an installation without the setting doesn't gain it. Callers can't set it in either settings collection, in any letter case.

A synchronous delete confirms the ARM extension deletion operation and reports
that the release namespace and any remaining Kubernetes resources are retained.
The CLI does not inventory namespace contents, delete namespaces or wait for
namespace finalization during uninstall. ``--no-wait`` and ``--force`` do not
perform namespace cleanup either.

An installation marker proves creation ownership, not that every namespace
writer is stopped. An inventory followed by namespace DELETE cannot preserve a
customer object created between those operations, and namespace resourceVersion
does not protect child objects. This version therefore does not attempt automatic
namespace removal. It adds no admission drain, cleanup checkpoint or broader
cleanup authority.

An initial ARM 404 remains an idempotent result for the absent extension. It is
not evidence that the namespace is absent and does not trigger Kubernetes cleanup.
After confirmed extension removal, the CLI has no Kubernetes mutation or
finalization operation to resume. Automatic namespace removal and its verified
recovery contract remain deferred; this behavior is not full clean-namespace or
GA cleanup acceptance.

Stopped durable ChaosEngines remain in target namespaces as name reservations.
Their ``chaosengines.litmuschaos.io`` CRD therefore remains too. Shared/foreign
resources and unmarked namespaces remain, and role definitions are never deleted.
Engine-name reclamation needs the separate admission/commit drain protocol;
namespace cleanup doesn't implement or bypass it.

Installer network and permission contract
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Installer prerequisites are separate from cluster support. The machine running ``az k8s-extension`` uses normal Azure CLI authentication: a Microsoft Entra ID sign-in and HTTPS access to Microsoft Entra ID and Azure Resource Manager for the signed-in cloud. For ``Microsoft.ChaosStudio`` it makes no Kubernetes API request, so it needs no API server route or DNS, kube context or ``kubelogin``, and it doesn't call ``listClusterUserCredential``.

This removes the client-side Kubernetes requirement added in 1.9.5. It doesn't by itself make a private-cluster installation succeed; the extension platform, chart and cluster egress must still work, which the release acceptance below checks.

The partner's ARM operations are:

* Read the AKS cluster and its Deployment Safeguards configuration (``Microsoft.ContainerService/deploymentSafeguards/read``).
* List the cluster's registered ``Microsoft.ChaosStudio`` extension type versions, then create, read, update and delete the extension.
* Read the Chaos Studio workspace, and read, create and delete its deterministic workspace connection.
* Read, create and delete the deterministic workspace identity role assignment at cluster scope. The write happens on a fresh install and once per legacy migration.

Holding these permissions is necessary, not sufficient. An ARM 403 can also come from a deny assignment, role condition or policy, and the ARM error names the denied operation. Role definitions are never written or deleted. The shared command's ``Microsoft.KubernetesConfiguration`` provider registration check also uses ARM. The partner adds no other network destination, tool, mutation retry or uninstall operation.

The in-cluster extension, not the installer, needs outbound access to the connection's assigned ``dataPlaneEndpoint`` FQDN and the extension platform's required AKS egress. Allow the assigned FQDN rather than a point-in-time IP address or a broad service tag.

Staged installation (pending chart release)
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Use a CLI build containing this partner customization and an existing workspace.
After the compatible chart is published and registered, use the following
configuration, replacing resource placeholders with your own values:

.. code-block:: bash

    az k8s-extension create \
        --resource-group groupName \
        --cluster-name clusterName \
        --cluster-type managedClusters \
        --name chaos-studio \
        --extension-type Microsoft.ChaosStudio \
        --scope cluster \
        --release-namespace chaos-infrastructure \
        --configuration-settings \
            "chaos-workspace-id=/subscriptions/<subscription-id>/resourceGroups/<workspace-group>/providers/Microsoft.Chaos/workspaces/<workspace-name>" \
            "experiments.stressToolsImage=PLACEHOLDER.invalid/never-pulled:0"

The chart requires ``experiments.stressToolsImage``. This inert placeholder was
used only for pod-delete validation, which doesn't pull a stress-tools image.
It isn't usable for CPU or memory faults; those require a supported, pullable
stress-tools image.

Pending live validation
^^^^^^^^^^^^^^^^^^^^^^^

Confirm the built-in role's effective permissions in the target subscription.
Don't count an install against an empty role definition as live authorization
proof. Once the subscription's role readback contains all five permissions, run
this checklist with a locally built wheel:

* Confirm ``az role definition list --name 681440c1-3630-4424-a530-0305ac721cfd``
  returns Actions ``Microsoft.KubernetesConfiguration/extensions/read``,
  ``Microsoft.ContainerService/managedClusters/read`` and
  ``Microsoft.ContainerService/deploymentSafeguards/read``, and DataActions
  ``Microsoft.ContainerService/managedClusters/serviceaccounts/impersonate/action``
  and ``Microsoft.ContainerService/managedClusters/pods/read``.
* Use an enrolled test subscription and a new disposable resource group tagged
  ``purpose=cli-customization-test``. Don't reuse existing groups or DefaultWorkspace.
  Confirm the hidden extension's registration and approved chart/train coordinates.
  Create the AKS cluster with Workload Identity, OIDC and Azure RBAC, and a workspace
  scoped to that group. Build with ``azdev extension build k8s-extension`` and
  install that wheel using ``az extension add --source <wheel>`` in an isolated
  CLI extension directory.
* Run create and verify the active connection, the workspace identity's built-in assignment and persisted ``namespaceLifecycle.createdByInstall=false``. Prove the role's actual authorization using that workspace identity; the installer's successful ARM requests alone don't prove its permissions.
* On an existing legacy-role installation, run create and update without ``Microsoft.Authorization/roleAssignments/write`` and verify each stops with the migration error before any extension write and keeps the legacy assignment. Then have an operator who is allowed that write run them, verify the built-in assignment is added beside the legacy one, and repeat to verify no further assignment write. Keep custom role definitions unchanged.
* Run synchronous uninstall without ``--force`` or ``--no-wait``. Verify ARM
  extension deletion completes and both owned assignments disappear, while the
  release namespace is retained even when empty. Repeat with a customer object
  or retained ChaosEngine and verify the CLI does not modify it or the namespace.
  A pre-existing namespace must survive too. Record wheel version/hash and
  ARM/Kubernetes readbacks; do not record this as automatic namespace-removal proof.
* Delete the disposable resource group and confirm absence.

Required release acceptance: private AKS from outside the virtual network
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Required before release and not yet run for this version. Unit tests use doubles for ARM, the extension service and Kubernetes, so they don't prove a live private cluster. A staged bootstrap or an installer inside the virtual network can't prove outside-network compatibility.

* Install the packaged release wheel with ``az extension add --source <wheel>`` in an isolated extension directory, and record its version and SHA-256.
* Use a disposable, nonproduction private AKS cluster with Workload Identity, OIDC and Azure RBAC, and egress limited to the documented extension requirements and the connection's assigned FQDN.
* Run the installer on a machine with normal Azure CLI sign-in and ARM access but no route or DNS to the API server; confirm that with a failing ``kubectl`` request. Use a separate in-network observer for Kubernetes readbacks.
* Install with ``experiments.targetNamespaces[0]=<workload-namespace>``. Verify that the activity log has no ``listClusterUserCredential`` call and that the extension is ``Succeeded``, enabled with the assigned endpoint and has ``namespaceLifecycle.createdByInstall=false``. Run update and verify settings are preserved without another assignment write.
* Interrupt an install after bootstrap and verify that an identical ordinary rerun activates once. For a guarded install, verify that identical resume activates once and that an added, omitted or changed workload namespace entry is refused without activation.
* Run a fault such as pod-delete and, from the observer, verify its effect, workload recovery to the desired replicas and a terminal successful run.
* Uninstall synchronously from the outside machine. Verify ARM deletion, removal of the owned connection and role assignments, retained role definitions, and preserved release and workload namespaces with their customer objects. Record ARM and observer readbacks, then delete the resource group and confirm absence.

Historical evidence, not validation of staged installation
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

The 2026-10-21 disposable AKS attempt used an earlier automatic namespace-cleanup
implementation with a local wheel and registered ``dev`` chart ``0.1.12``.
Installation reached ``Succeeded`` and the namespace had both creation markers.
Uninstall removed the ARM extension, owned connection and built-in assignment.
That attempt exposed a create-only ``bindings`` discovery gap and returned a
pristine default ServiceAccount without managedFields. Its earlier cleanup
implementation also preserved an unmarked ``durable-broker-learned-keys``
ConfigMap and Kubernetes Events. The inventory/default-classifier implementation
and its regressions were subsequently withdrawn; they are not delivered by this
version. This CLI intentionally retains all namespace contents, including Events.
The attempt was not live proof of clean namespace removal, and its empty built-in
role Actions and DataActions were not live authorization proof.

A chart release alone does not provide the concurrent-writer fence or durable
recovery contract required for automatic namespace removal. The compatible
chart's learned-key owner marker and pre-delete cleanup remain separate from that
deferred capability. The CLI neither special-cases nor erases learned-key state.

Installation and authorized data-plane polling succeeded with an earlier CLI
implementation and dev chart ``0.1.3``, which explicitly provisioned subscriber identity.
A five-minute pod-delete test passed in Litmus and the workload recovered to
2/2 replicas, but the ARM run failed/remained Stopping. This isn't a successful
ARM end-to-end result or proof of live update/delete behavior. The staged
platform-identity flow above has separate unit coverage and the bounded live
attempt described above; this older result isn't evidence for either.

Kubernetes Extensions
~~~~~~~~~~~~~~~~~~~~~

`More information <https://learn.microsoft.com/en-us/azure/azure-arc/kubernetes/extensions>`_

*Examples:*

Create a KubernetesExtension
^^^^^^^^^^^^^^^^^^^^^^^^^^^^

.. code-block:: bash

    az k8s-extension create \
        --resource-group groupName \
        --cluster-name clusterName \
        --cluster-type clusterType \
        --name extensionName \
        --extension-type extensionType \
        --scope scopeType \
        --release-train releaseTrain \
        --version versionNumber \
        --auto-upgrade-minor-version autoUpgrade \
        --configuration-settings exampleSetting=exampleValue \
        --plan-name examplePlanName \
        --plan-publisher examplePublisher \
        --plan-product exampleOfferId

Get a KubernetesExtension
^^^^^^^^^^^^^^^^^^^^^^^^^

.. code-block:: bash

    az k8s-extension show \
        --resource-group groupName \
        --cluster-name clusterName \
        --cluster-type clusterType \
        --name extensionName

Delete a KubernetesExtension
^^^^^^^^^^^^^^^^^^^^^^^^^^^^

.. code-block:: bash

    az k8s-extension delete \
        --resource-group groupName \
        --cluster-name clusterName \
        --cluster-type clusterType \
        --name extensionName

List all KubernetesExtension of a cluster
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

.. code-block:: bash

    az k8s-extension list \
        --resource-group groupName \
        --cluster-name clusterName \
        --cluster-type clusterType

Update an existing KubernetesExtension of a cluster
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

.. code-block:: bash

    az k8s-extension update \
        --resource-group groupName \
        --cluster-name clusterName \
        --cluster-type clusterType \
        --name extensionName \
        --auto-upgrade true/false \
        --version extensionVersion \
        --release-train releaseTrain \
        --configuration-settings settingsKey=settingsValue \
        --configuration-protected-settings protectedSettingsKey=protectedValue \
        --configuration-settings-file configSettingsFile \
        --configuration-protected-settings-file protectedSettingsFile

List available extension types of a cluster
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

.. code-block:: bash

    az k8s-extension extension-types list \
        --resource-group groupName \
        --cluster-name clusterName \
        --cluster-type clusterType

List available extension types by location
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

.. code-block:: bash

    az k8s-extension extension-types list-by-location \
        --location location

Show an extension types of a cluster
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

.. code-block:: bash

    az k8s-extension extension-types show \
        --resource-group groupName \
        --cluster-name clusterName \
        --cluster-type clusterType \
        --name extensionName

List all versions of an extension type by release train
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

.. code-block:: bash

    az k8s-extension extension-types list-versions \
        --location location \
        --name extensionName
