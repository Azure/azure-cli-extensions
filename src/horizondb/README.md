# Azure CLI HorizonDB Extension

Manage Azure HorizonDB clusters, compute pools, pool firewall rules, parameter
groups, and private endpoint connections.

This extension is in **preview** and requires **Azure CLI 2.75.0 or later**.

## Install and sign in

```powershell
az login
az account set --subscription "<subscription-id>"
az extension add --name horizondb --allow-preview true
```

Use `az horizondb --help` to explore the command groups, or append `--help`
to a command to see its options.

The examples below use placeholder resource names and `eastus2`. Replace these
with your own values and a location where HorizonDB is available to your subscription.

## Create a cluster and a pool

Use `az horizondb create` to create a cluster and its pool in one command:

```powershell
az horizondb create --resource-group example-resource-group --name example-cluster --location eastus2 --version 17 --geo-redundancy Disabled --pool-name example-pool --compute-processor AMD --compute-generation 3 --v-cores 2 --node-count 1 --high-availability-mode Disabled
```

`--pool-name` is optional on `az horizondb create` and defaults to `defaultpool`.
When firewall options are supplied, the rule is created on that same pool.

For omitted or empty creation settings, this command forwards PostgreSQL version
`17`, compute processor `Intel`, compute generation `1`, `2` vCores, `2` nodes,
and high-availability mode `ZoneRedundant`. These are runtime fallbacks for
`az horizondb create` only, not argument-schema defaults or changes to the
standalone cluster and pool commands. Explicit settings are preserved.

For a single-node pool, supply both `--node-count 1` and
`--high-availability-mode Disabled`. `AnyZone` and `ZoneRedundant` require at
least two nodes; invalid combinations are rejected before creating the cluster.

The command waits for each operation in order: cluster, pool, optional Microsoft
Entra authentication, optional Microsoft Entra administrator, optional password
authentication, optional pool firewall rules, and an optional private endpoint.
It returns the created cluster only after all requested operations complete.
It does not support `--no-wait`.
If any operation fails, later operations are not run and already-created resources
are retained.

Progress messages start with `Creating cluster "name"...` before the cluster
creation request is submitted.

Add authentication and firewall options as needed:

```powershell
az horizondb create --resource-group example-resource-group --name example-cluster --location eastus2 --version 17 --pool-name example-pool --compute-processor AMD --compute-generation 3 --v-cores 2 --node-count 1 --high-availability-mode Disabled --microsoft-entra-auth Enabled --object-id 11111111-1111-1111-1111-111111111111 --principal-name database-admins --principal-type Group --password-auth Enabled --administrator-login exampleadmin --admin-password --public-access Enabled --firewall-rule-name client-access --start-ip-address 203.0.113.10 --end-ip-address 203.0.113.10
```

`--microsoft-entra-auth` and `--password-auth` accept `Enabled` or `Disabled`;
omitting them skips the corresponding authentication operation unless the
corresponding administrator arguments are supplied. Always supply `--administrator-login` and
`--admin-password` together. Supplying both implies `--password-auth Enabled`
unless explicitly set. `--password-auth Enabled` requires both credentials;
`--password-auth Disabled` does not allow either credential argument.
Microsoft Entra administrator arguments imply `--microsoft-entra-auth Enabled`
unless explicitly set, and require `--object-id`, `--principal-name`, and
`--principal-type` together. `--microsoft-entra-auth Disabled` does not allow any
Microsoft Entra administrator arguments. `--tenant-id` is optional and defaults
to the subscription's tenant. Microsoft Entra authentication can also be
configured without creating an administrator.

`--firewall-rule-name`, `--start-ip-address`, and `--end-ip-address` are optional
on `az horizondb create`. Omit all three to skip firewall configuration, or supply
all three to create a rule; `--description` optionally describes that rule.
Replace the documentation-only IP addresses above with your client addresses.
The standalone `cluster pool firewall-rule create` command still requires both IP
bounds. Firewall rules do not enable public
access; set `--public-access Enabled` explicitly when needed. Pass
`--admin-password` without a value to enter and confirm the password securely.

To let hosts in an existing virtual network access the cluster privately, supply
`--subnet-id` and `--private-endpoint-name` together. Use the full resource ID
of an existing subnet in the cluster's region. The endpoint is created after
any requested firewall rules and targets the new pool, using the cluster's
resource ID and the pool name as the Private Link group ID.

```powershell
$subnetId = az network vnet subnet show -g example-network-rg --vnet-name example-vnet -n example-subnet --query id -o tsv
az horizondb create -g example-resource-group -n example-cluster --location eastus2 --subnet-id $subnetId --private-endpoint-name example-endpoint
```

The separate `cluster create` command does not automatically create a compute
pool. To manage the steps independently, create the cluster first, then its pool:

```powershell
az group create --name example-resource-group --location eastus2
az horizondb cluster create --resource-group example-resource-group --name example-cluster --location eastus2 --version 17 --geo-redundancy Disabled --public-access Disabled
az horizondb cluster pool create --resource-group example-resource-group --cluster-name example-cluster --name example-pool --compute-processor AMD --compute-generation 3 --v-cores 2 --node-count 1 --high-availability-mode Disabled
```

Cluster creation supports PostgreSQL major versions `17` and `18`. The version
cannot be changed through an in-place cluster update.

Public access is disabled by default. Choose either private connectivity or
explicitly enable public access and configure pool firewall rules as described below.

Cluster create and restore wait for provisioning and return the resulting cluster.
Use `--no-wait` to return after submitting the request instead. To check a cluster
created with `--no-wait`, use `az horizondb cluster show` or
`az horizondb cluster wait --created` with its resource group and name.

Backup retention defaults to 7 days. Set `--backup-retention-days` to a value
from 1 through 35; `--retention-days` remains an alias on create.

Compute and high-availability settings belong to the pool, not the cluster.
A single-node pool requires `--high-availability-mode Disabled`; pools with
multiple nodes require `AnyZone` or `ZoneRedundant`.

For example, scale the pool's vCores:

```powershell
az horizondb cluster pool update --resource-group example-resource-group --cluster-name example-cluster --name example-pool --v-cores 4
```

## Inspect nodes allocated to a pool

`node list` returns the service-managed nodes currently allocated to the pool,
not the pool's configured node count. Use a name from that list to inspect a
node's `properties.role` and `properties.availabilityZone`:

```powershell
az horizondb cluster pool node list --resource-group example-resource-group --cluster-name example-cluster --pool-name example-pool
az horizondb cluster pool node show --resource-group example-resource-group --cluster-name example-cluster --pool-name example-pool --name node-01
```

Both commands accept `--subscription`. For `show`, you can pass the full node
resource ID with `--ids` instead of specifying its names.

## Manage cluster authentication

List the cluster's service-created authentication methods, then inspect the password method:

```powershell
az horizondb cluster authentication list -g example-resource-group --cluster-name example-cluster
az horizondb cluster authentication password show -g example-resource-group --cluster-name example-cluster
```

For initial setup, use `password create` with `--state Enabled` and the administrator login.
Pass `--admin-password` (alias `--administrator-login-password`) **without a value** in a terminal to enter and confirm
the password without echo. An inline password can appear in shell history, process arguments,
or CLI debug logs. Passwords are never returned by these commands.

```powershell
az horizondb cluster authentication password create -g example-resource-group --cluster-name example-cluster --state Enabled --administrator-login exampleadmin --admin-password
az horizondb cluster authentication password update -g example-resource-group --cluster-name example-cluster --admin-password --no-wait
az horizondb cluster authentication password wait -g example-resource-group --cluster-name example-cluster --updated
```

Configuring password authentication requires a compute pool. `password update`
changes only the supplied settings. To disable the method with `--state Disabled`,
first enable Microsoft Entra authentication with a valid tenant. Use `--state Enabled` with a password to
re-enable the method and reset the password. Both create and update accept `--no-wait`.

## Manage parameter groups

List the default parameter groups available in a region, then use a returned
name to inspect the engine-defined parameters for that PostgreSQL version:

```powershell
az horizondb parameter-group default list --location eastus2
az horizondb parameter-group default show --location eastus2 --name default-postgresql-17-provisioned
```

Create a parameter group for the cluster's PostgreSQL version, then associate
it with an existing pool. Pools use the default parameter group when created;
custom parameter groups are assigned through pool update.

```powershell
az horizondb parameter-group create --resource-group example-resource-group --name example-parameters --location eastus2 --version 17 --parameters "[{name:work_mem,value:8192}]"
$parameterGroupId = az horizondb parameter-group show --resource-group example-resource-group --name example-parameters --query id --output tsv
az horizondb cluster pool update --resource-group example-resource-group --cluster-name example-cluster --name example-pool --param-group-id $parameterGroupId --param-group-apply Immediate
```

`--param-group-apply` accepts `Immediate` or `PendingReboot`. Static parameter
changes still require a pool restart, regardless of the apply method.
Use `az horizondb parameter-group connection list` with `--resource-group` and
`--parameter-group-name` to inspect the group's connections.

## Restore a cluster

Restore to a new cluster using the source cluster's resource ID:

```powershell
$sourceClusterId = az horizondb cluster show --resource-group example-resource-group --name example-cluster --query id --output tsv
az horizondb cluster restore --resource-group example-resource-group --name restored-cluster --source-cluster-id $sourceClusterId
```

`--point-in-time-utc` is optional and defaults to five minutes before the current
UTC time. To choose another time, supply a UTC timestamp such as
`YYYY-MM-DDTHH:MM:SSZ` within the source's available backup history.

The restored cluster inherits the source's PostgreSQL version and geo-redundancy.
It also inherits location, tags, network, encryption, identity, and AI Model
Management settings unless an exposed restore option overrides them.

`--version`, `--geo-redundancy`, and backup-retention options are not available
on restore. Backup retention is not copied into the restore request.
Only specify `--location` when the source has geo-redundancy enabled; otherwise,
omit it to use the source location. Restore does not create a pool.

## Fail over a cluster

Trigger failover within the cluster's designated read-write pool:

```powershell
az horizondb cluster failover --resource-group example-resource-group --name example-cluster
```

HorizonDB selects the replacement node using the same eligibility and
node-selection rules as automatic failover. There is no pool, target-node,
availability-zone, or failover-mode option.

The command waits for completion and returns the updated cluster. Add `--no-wait`
to return after the service accepts the request, without waiting or returning a
cluster. Use `az horizondb cluster show` to inspect its state afterward.

The service returns `409 Conflict` if the designated pool is not eligible for
failover or another conflicting operation is in progress.

## Customer-managed encryption keys

On cluster create or restore, supply both `--primary-key-uri` and
`--primary-user-assigned-identity-id` (alias `--primary-user-id`). The key URI
must be versionless, for example `https://example.vault.azure.net/keys/example-key`.
Ensure the identity has the required Key Vault key permissions before using it.

The command enables Azure Key Vault encryption and assigns the selected identity
to the cluster. Restore preserves the source's existing identity assignments and
adds the selected encryption identity. These assignments do not grant Key Vault
permissions.

Creation without either argument uses system-managed encryption; restore without
either argument inherits source encryption. Supplying only one on create or
restore is rejected. Geo-redundant backup is not supported with customer-managed
encryption, so use `--geo-redundancy Disabled` when creating a CMK-encrypted cluster.

For an existing CMK-encrypted cluster, rotate the key with a separate update:

```powershell
az horizondb cluster update --resource-group example-resource-group --name example-cluster --primary-key-uri https://example.vault.azure.net/keys/new-key
```

Only supplied encryption fields are updated. To change the encryption identity,
use `--primary-user-assigned-identity-id`; the identity must already be assigned
to the cluster because update does not add identity assignments. Complete a key
change before submitting an identity change, or vice versa.

## Private connectivity

Discover the cluster's private link resources:

```powershell
az horizondb cluster private-link-resource list --resource-group example-resource-group --cluster-name example-cluster
```

Use the returned group ID when creating the consumer-side endpoint with
`az network private-endpoint create` in your virtual network and subnet.
Then list the cluster's connections and use the returned connection name
(which can differ from the network private endpoint's name):

```powershell
az horizondb cluster private-endpoint-connection list --resource-group example-resource-group --cluster-name example-cluster
az horizondb cluster private-endpoint-connection update --resource-group example-resource-group --cluster-name example-cluster --name example-connection --status Approved --description "Connection approved"
```

Approval requires the cluster to contain at least one pool. To reject a connection,
use the same update command with `--status Rejected`:

```powershell
az horizondb cluster private-endpoint-connection update --resource-group example-resource-group --cluster-name example-cluster --name example-connection --status Rejected --description "Connection rejected"
```

Private endpoint connection show/update output is flattened: query `privateEndpoint.id` and
`privateLinkServiceConnectionState.status`, not `properties.privateEndpoint.id`
or `properties.privateLinkServiceConnectionState.status`.

## Public access and pool firewall rules

For public connectivity, enable cluster public access and add a pool firewall
rule restricted to your client IP. Replace the documentation-only address below
with your actual client IPv4 address:

```powershell
az horizondb cluster update --resource-group example-resource-group --name example-cluster --public-access Enabled
az horizondb cluster pool firewall-rule create --resource-group example-resource-group --cluster-name example-cluster --pool-name example-pool --name client-access --start-ip-address 203.0.113.10 --end-ip-address 203.0.113.10
```

Use `create` for a new rule and supply both ends of the inclusive IPv4 range.
Use `update` to change an existing rule; you can supply just one end of the range
or change the description. Setting both bounds to `0.0.0.0` allows connections
from all Azure resources, not just resources in your subscription.
Neither command changes an individual endpoint. Use `--no-wait` on create, update,
or delete to return after submission; use `firewall-rule wait --created` or
`--deleted` with the same resource group, cluster, pool, and rule name to wait.

## Included Features

### HorizonDB Cluster Management

*Commands:*

- `az horizondb create`: Create a cluster and pool, optionally configuring authentication and pool firewall rules.
- `az horizondb cluster create`: Create a HorizonDB cluster.
- `az horizondb cluster restore`: Restore a HorizonDB cluster from a source cluster.
- `az horizondb cluster delete`: Delete a HorizonDB cluster.
- `az horizondb cluster failover`: Trigger service-selected failover in the designated read-write pool.
- `az horizondb cluster list`: List HorizonDB clusters.
- `az horizondb cluster show`: Show details of a HorizonDB cluster.
- `az horizondb cluster update`: Update a HorizonDB cluster.
- `az horizondb cluster wait`: Wait for a cluster to satisfy a condition.

### HorizonDB Pool Management

*Commands:*

- `az horizondb cluster pool create`: Create a pool in a HorizonDB cluster.
- `az horizondb cluster pool delete`: Delete a pool.
- `az horizondb cluster pool list`: List pools in a cluster.
- `az horizondb cluster pool show`: Show details of a pool.
- `az horizondb cluster pool update`: Update a pool.
- `az horizondb cluster pool wait`: Wait for a pool to satisfy a condition.

### HorizonDB Pool Maintenance

*Commands:*

- `az horizondb cluster pool maintenance-event list`: Show the system-managed maintenance policy for a pool.

Maintenance updates currently use a system-managed maintenance window. This command
returns an informational message without querying maintenance events.

### HorizonDB Pool Firewall Rules

*Commands:*

- `az horizondb cluster pool firewall-rule create`: Create a pool firewall rule.
- `az horizondb cluster pool firewall-rule delete`: Delete a pool firewall rule.
- `az horizondb cluster pool firewall-rule list`: List firewall rules for a pool.
- `az horizondb cluster pool firewall-rule show`: Show details of a pool firewall rule.
- `az horizondb cluster pool firewall-rule update`: Update a pool firewall rule.
- `az horizondb cluster pool firewall-rule wait`: Wait for a firewall rule to satisfy a condition.

### HorizonDB Private Endpoint Connections

*Commands:*

- `az horizondb cluster private-endpoint-connection list`: List private endpoint connections for a cluster.
- `az horizondb cluster private-endpoint-connection show`: Show details of a private endpoint connection.
- `az horizondb cluster private-endpoint-connection update`: Approve, reject, or update an existing connection.
- `az horizondb cluster private-endpoint-connection delete`: Delete a private endpoint connection.
- `az horizondb cluster private-endpoint-connection wait`: Wait for a connection to satisfy a condition.

### HorizonDB Private Link Resources

*Commands:*

- `az horizondb cluster private-link-resource list`: List private link resources for a cluster.
- `az horizondb cluster private-link-resource show`: Show details of a private link resource.

### HorizonDB Parameter Groups

*Commands:*

- `az horizondb parameter-group create`: Create a parameter group.
- `az horizondb parameter-group delete`: Delete a parameter group.
- `az horizondb parameter-group list`: List parameter groups.
- `az horizondb parameter-group show`: Show details of a parameter group.
- `az horizondb parameter-group update`: Update a parameter group.
- `az horizondb parameter-group wait`: Wait for a parameter group to satisfy a condition.
- `az horizondb parameter-group connection list`: List connections associated with a parameter group.
- `az horizondb parameter-group default list`: List default parameter groups in a region.
- `az horizondb parameter-group default show`: Show a default parameter group and its engine-defined parameters.

## Local development

For contributors, run the following from the repository root to use a source
checkout instead of the published extension:

```powershell
.\venv\Scripts\Activate.ps1
python -m pip install azdev
azdev setup -r "$PWD" -e horizondb
az horizondb cluster pool --help
```

`test_horizondb_cluster_failover` creates a cluster with a multi-node pool and
triggers one failover. It checks the two-node `AnyZone` pool and designated
read-write pool before failover, then checks the returned cluster and a subsequent
show. These operations and assertions run in both recording and playback modes;
`--no-wait` is covered separately by mocked HTTP unit tests, not another live failover.

Failover can disconnect clients. Obtain approval for a disposable subscription,
resource group, cluster, region, compute cost, and cleanup scope before recording.
The current test uses `indiasouthcentral`, PostgreSQL 17, Intel generation 1,
2 vCores per node, and two nodes. Confirm regional capacity and actual failover
eligibility with the service; configured HA alone does not establish eligibility.

After local development setup, the standard commands are:

```powershell
azdev test test_horizondb_cluster_failover --discover --series --live
$env:AZURE_TEST_RUN_LIVE = 'false'
azdev test test_horizondb_cluster_failover --series
```

The test SDK writes
`azext_horizondb\tests\latest\recordings\test_horizondb_cluster_failover.yaml`.
Review it using the test SDK's sanitizers and inspect for residual sensitive data
before committing it. If the recording is missing, playback explicitly fails
before resource preparation rather than implicitly starting a live recording.
The recorded failover and its assertions execute in playback without live-only
gates. Never synthesize service responses or bypass the missing-fixture guard.
