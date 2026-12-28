# Azure CLI Sovereign Extension

Preview implementation for the public `Microsoft.Sovereign` API version
`2026-10-31-preview`. The generated command group is
`az sovereign sovereign-view`; it has not been renamed to `az sovereign view`.

## Load the development extension

After configuring a development virtual environment with
[the Azure CLI developer tools](https://github.com/Azure/azure-cli-dev-tools),
run from the root of your `azure-cli-extensions` checkout:

```powershell
azdev extension repo add (Get-Location).Path
azdev extension add sovereign
az sovereign sovereign-view create --help
```

These are local development commands. Sign in separately using your approved
Azure CLI login before running commands against Azure.

`--subscription` also selects that subscription's tenant for built-in policy
and management-group prerequisite requests. It does not change the CLI's active
account, even when that account belongs to a different tenant.

Shorter aliases are available without removing existing options:
`--create-assignments`, `--skip-registration`, `--regulatory-doc` and
`--residency-request` correspond to the existing longer options. Generated
aliases are maintained in AAZ models; custom orchestration aliases stay in
`custom.py`.

## Included examples

There are two ways to create a View with `az sovereign sovereign-view create`:

- **Use existing policy assignments.** Pass their dedicated IDs in `policy-assignment-ids`.
- **Create new policy assignments.** Pass `--create-policy-assignments` to create the missing assignments before creating the View.

Run `az sovereign sovereign-view create --help` for both options, a read-only
preview, and an example with `--no-wait`. All deployment examples use **UK South** (`uksouth`).

Copy the JSON templates from `examples` into your working directory:

| File | Fill in |
|---|---|
| `scope.json` | Replace `<evaluation-subscription-id>` with the approved subscription ID. |
| `initiatives-create.json` | Review the real built-in initiative/version and Audit parameters; allowed locations are `uksouth` only. |
| `initiatives-existing.json` | Replace the subscription ID and dedicated assignment name. Do not use shared assignments. |
| `tags.json` | Tags for the generated update example. |
| `residency-request.json` | Replace all placeholders with explicitly approved disposable remediation resources; do not run against existing workloads. |

Use an existing test resource group in UK South, or explicitly create an
isolated test group there. Replace the deployment subscription, group and view
placeholders in the commands below. A manifest path must be new for every
actual attempt; preserve previous manifests for recovery.

## CREATE wrapper

`custom.SovereignViewCreate` subclasses the unregistered generated Create command.
It preserves the generated request serialization, result and LRO polling.
DELETE uses the generated operation with a custom confirmation.
`remediate` preserves the generated request and poller, and also reads the
remediation ID from the terminal ARM response's `properties` object.

Before the view PUT, the wrapper:

1. Validates local inputs, then calls the regional name-availability API using
   the deployment subscription, location and View name. An unavailable name,
   failed request or invalid response stops before any Azure or manifest writes.
2. Resolves missing scope display names from Azure. Explicit caller labels are preserved.
3. Checks registration of `Microsoft.Sovereign` on the deployment subscription and
   the evaluation subscriptions, and waits up to 300 seconds per subscription
   when registration is needed.
4. Requests registration on selected management groups. ARM management-group
   registration is asynchronous: the message and manifest say
   `RegistrationRequested`, not `Registered`. There is no completion check here,
   matching the versioned Bicep registration helper.
5. Verifies supplied policy-assignment IDs reference the requested initiatives,
   or creates missing assignments only with `--create-policy-assignments`.
6. Calls the generated Sovereign View PUT with the verified assignment IDs.

The name check is `POST /subscriptions/{subscriptionId}/providers/Microsoft.Sovereign/locations/{location}/checkNameAvailability?api-version=2026-10-31-preview`,
with `name` and `type: Microsoft.Sovereign/sovereignViews`. Like the portal,
CREATE uses the regional endpoint, not the global one. This check is mandatory
for both CREATE modes, `--what-if` and `--no-wait`; `--skip-registration` does
not bypass it. It does not reserve the name or replace server-side conflict handling.

An existing-name CREATE/retry is rejected when the service reports it unavailable.
Use `update` for supported changes to an existing View, or `show`/`wait` to inspect
a previous submission. The separate UPDATE command does not run this preflight.

Use `--skip-provider-registration` only when these scopes are already prepared.
Use `--registration-timeout <seconds>` to adjust the subscription registration
deadline. A timeout prevents policy-assignment writes and the view PUT.

### Use existing policy assignment IDs

Save `scope.json`:

```json
{
  "subscriptions": [{"id": "<evaluation-subscription-id>"}],
  "management-groups": []
}
```

The deployed RP currently requires nonempty subscription scope names even though the
generated arguments allow ID-only input. The wrapper fills missing names from
subscription/management-group metadata and shows them in the preview. Supplying
`name` explicitly avoids the metadata lookup.

Save `initiatives-existing.json`. JSON field names follow the AAZ command's
argument names (kebab-case), not the REST request body's camelCase:

```json
[
  {
    "policy-initiative-id": "/providers/Microsoft.Authorization/policySetDefinitions/bebfcba2-e789-4da6-9043-726ef3a00d02",
    "dimension": "DataResidency",
    "policy-version": "1.1.0-preview",
    "policy-assignment-ids": [
      "/subscriptions/<evaluation-subscription-id>/providers/Microsoft.Authorization/policyAssignments/<existing-assignment>"
    ]
  }
]
```

Preview first; this performs reads but makes no Azure or manifest writes:

```powershell
az sovereign sovereign-view create `
  --subscription '<deployment-subscription-id>' `
  --resource-group '<existing-resource-group>' --name '<view-name>' `
  --location uksouth --identity type=SystemAssigned `
  --scope '@scope.json' --policy-initiatives '@initiatives-existing.json' `
  --what-if
```

The preview and any recovery manifest list caller-supplied IDs as `Supplied`.
The CLI does not create or overwrite those assignments. Remove `--what-if` to
create the view. Confirm the deployment location is supported for your subscription.

### Create new policy assignments

Save `initiatives-create.json` using explicit initiative versions and approved
parameter values. Omit `policy-assignment-ids` for initiatives that need new
assignments; existing IDs can still be supplied for other initiatives.

```json
[
  {
    "policy-initiative-id": "/providers/Microsoft.Authorization/policySetDefinitions/bebfcba2-e789-4da6-9043-726ef3a00d02",
    "dimension": "DataResidency",
    "policy-version": "1.1.0-preview",
    "assignment-parameters": {
      "effect": {"value": "Audit"},
      "listOfAllowedLocations": {"value": ["uksouth"]}
    }
  }
]
```

```powershell
az sovereign sovereign-view create `
  --subscription '<deployment-subscription-id>' `
  --resource-group '<existing-resource-group>' --name '<view-name>' `
  --location uksouth --identity type=SystemAssigned `
  --scope '@scope.json' --policy-initiatives '@initiatives-create.json' `
  --create-policy-assignments --what-if
```

After reviewing the plan, replace `--what-if` with
`--manifest-file '.\view-create-manifest.json'`. The parent directory must exist
and the file must be new. The command prompts before policy-assignment writes;
`--yes` explicitly confirms those writes in automation.

For interactive confirmation, leave stdout and stderr visible, or redirect only
stdout while leaving stderr attached to the terminal. The wrapper displays the
prompt on a visible stream, preferring stderr, so redirected resource JSON is
not contaminated. Redirecting both streams without `--yes` now fails before
Azure/manifest writes instead of waiting on a hidden prompt. For deliberate
fully logged automation, review `--what-if`, then pass `--yes` explicitly.
Already verified/reused assignments do not need a new assignment-creation
prompt.

Assignments are created once per initiative and evaluation scope, using
`DoNotEnforce`. The helper reads defaults from the pinned initiative version and
validates required parameters, types and allowed values before writes. It does
not implement a dimension-to-initiative catalog: select initiative IDs and
versions explicitly.

The requested full `policy-version` is used to read/validate the initiative and
is preserved in the Sovereign View request. Azure Policy assignment version
references must track patch updates: `1.1.0-preview` becomes
`definitionVersion: 1.1.*-preview` (`1.1.0` becomes `1.1.*`). This selects the
major/minor version, **not an exact patch pin**. The preview and recovery manifest
show both values. See [Azure Policy assignment versioning](https://learn.microsoft.com/azure/governance/policy/concepts/assignment-structure#policy-definition-id-and-version).

Unknown parameters and effects `Modify`/`DeployIfNotExists` that require a policy
assignment identity are rejected; use a separately prepared assignment instead.
This wrapper grants no Azure RBAC roles, changes no active cloud or account,
and does not delete policy assignments on failure.

### Recovery and progress

**Deletion warning:** the earlier Sweden Central `2026-10-31-preview` run
confirmed that RP DELETE removed an assignment still referenced by another
view. The UK South examples use dedicated assignments; shared-assignment
retention was not re-tested there. Do not reuse shared or externally managed
assignments if they must survive view deletion. The CREATE wrapper does not
change server-side deletion; assignment lifetime needs RP review before release.

Interactive DELETE displays this warning before its confirmation question:
`Deleting this Sovereign View will also delete its associated policy assignments.`
Answer `n` to cancel before any delete request. `--yes` bypasses the standard
confirmation, including this interactive warning; use it only after reviewing
the assignment impact.

- Progress and scope/assignment counters use stderr. Stdout remains the generated
  resource result, or the JSON plan for `--what-if`.
- The manifest records assignment IDs and stage state, but not parameter values.
  Keep it if the command fails: an assignment marked `Creating` may have reached
  ARM even if its verification did not finish.
- Assignment names are deterministic for the view/initiative/scope. To retry,
  first inspect the previous attempt. CREATE proceeds only while the regional
  name check reports available; use the same inputs and a **new manifest filename**
  in that case. After provider registration, the CLI checks reused assignments
  again. If one is missing or its view marker, definition, version, parameters,
  or enforcement mode no longer matches the plan, the CLI stops without
  submitting the View or recreating or overwriting that assignment.
- `--no-wait` still finishes registration and assignment preparation. It returns
  after submitting the view PUT, with manifest state `ViewSubmitted`, not
  `Succeeded`. Use
  `az sovereign sovereign-view wait --subscription <subscription-id> -g <group> -n <view> --created` afterward.
- The wrapper does not change server-side delete semantics or infer ownership
  of arbitrary existing assignments. Use isolated assignments for testing and
  verify ownership before cleanup; do not assume an existing assignment will
  be retained.

## Follow-up command examples

After submitting a View, use `show`/`wait` to inspect it and `update` for
supported changes. Do not retry CREATE against an unavailable name. A new View
gets its own dedicated assignments, not another View's IDs.

To submit without waiting for view provisioning, after reviewing the plan:

```powershell
az sovereign sovereign-view create `
  --subscription '<deployment-subscription-id>' `
  --resource-group '<existing-resource-group>' --name '<view-name>' `
  --location uksouth --identity type=SystemAssigned `
  --scope '@scope.json' --policy-initiatives '@initiatives-create.json' `
  --create-policy-assignments --manifest-file '.\view-submit-manifest.json' `
  --no-wait

az sovereign sovereign-view wait `
  --subscription '<deployment-subscription-id>' `
  --resource-group '<existing-resource-group>' --name '<view-name>' `
  --created --interval 5 --timeout 300

az sovereign sovereign-view show `
  --subscription '<deployment-subscription-id>' `
  --resource-group '<existing-resource-group>' --name '<view-name>'

az sovereign sovereign-view list `
  --subscription '<deployment-subscription-id>' `
  --resource-group '<existing-resource-group>'
```

`--no-wait` still waits for provider/assignment prerequisites; it skips only the
View LRO wait. Its manifest remains `ViewSubmitted`; use the separate wait/GET
results as subsequent completion evidence. The no-wait submission does not
print a final resource JSON result.

To delete **only an isolated test view and its dedicated assignments**, review
the deletion warning above and leave the confirmation prompt enabled:

```powershell
az sovereign sovereign-view delete `
  --subscription '<deployment-subscription-id>' `
  --resource-group '<existing-resource-group>' --name '<view-name>'
```

## Maintaining examples

Wrapper-specific examples live in `SovereignViewCreate`'s `:example:` docstring
in `azext_sovereign\custom.py`. The public AAZ `register_command` decorator turns
them into the `create --help` Examples section; the custom command table still
loads this class. Keep these examples outside `aaz\latest` so regeneration does
not erase the wrapper documentation. They include custom flags that Swagger
examples cannot describe.

For examples of generated, non-custom commands, edit command examples in the
AAZ workspace/model and export the selected commands; do not hand-edit generated
operation files. REST payload examples in Swagger are separate from runnable
CLI orchestration examples. The focused offline suite executes every CREATE
help example against the real CLI parser with mocked ARM requests and the
companion JSON templates.

Generated non-trivial commands also contain AAZ-model help examples for tag
updates, operational status, compliance summary/detail/reasoning, filters,
remediation and result lookup. Use only approved disposable resources in the
remediation request, and supply their actual source region and a target resource group.

## AAZ warning about remediate wait

```text
Failed to support wait command for resource:
Get operation with provisioning state property does not exist: .../remediate
```

This warning is about generating a **standalone wait command**. `/remediate` is a
POST action, not a resource with a GET returning `properties.provisioningState`
at the same URL. It does not prevent generation of `remediate`.

`remediate` waits for ARM to finish and returns the `remediationId`.
It does not expose `--no-wait`: the generated AAZ no-wait path discards the ID.
The separate `sovereign sovereign-view wait` still polls View provisioning,
**not remediation**. Use `remediation-result --remediation-id <id>` to fetch the
generated bundle. Neither command deploys the bundle or moves a resource.

## Offline validation

From the activated SPG virtual environment:

```powershell
$env:PYTHONPATH = (Get-Location).Path
python -m pytest .\azext_sovereign\tests\latest\test_create.py -q
python -m pylint --rcfile '..\..\pylintrc' .\azext_sovereign\custom.py .\azext_sovereign\commands.py
python -m flake8 --config '..\..\.flake8' .\azext_sovereign\custom.py .\azext_sovereign\commands.py .\azext_sovereign\tests\latest\test_create.py
```

Run these commands from `src\sovereign` in your extension checkout.
All ARM requests in the focused tests are mocked. Live execution still needs
an approved test subscription and permissions for provider registration,
policy assignments at the evaluation scopes, and view creation in the resource
group; local tests do not establish service readiness or authorization.

## Live SDK recordings

Four maintained SDK tests have live Korea Central recordings. The Views,
View Data Residency settings, and policy allowed locations all use
`koreacentral`:

- `test_sovereign_recorded_lifecycle`: preview and create with new assignments,
  show, assignment verification, rejection of an unavailable name, create with
  existing assignment IDs, tag update, list, and owned cleanup.
- `test_sovereign_recorded_no_wait`: new dedicated assignment, no-wait submit,
  manifest assertions, wait/show and owned cleanup.
- `test_sovereign_recorded_readonly_data` (`SovereignReadOnlyScenario`):
  operational status, compliance summary/detail, region filters and a specific
  missing-reasoning error. The current capture records first-report readiness
  (`Generating` / `Processing`), not a populated snapshot.
- `test_sovereign_recorded_remediation`: submit a Korea South SQL database for
  Korea Central remediation, poll ARM, and retrieve and validate the generated
  Resource Mover template and parameters. The test does not deploy the template.

These use standard test SDK cassettes under
`azext_sovereign\tests\latest\recordings`. Playback includes the recorded
regional name check, with no preflight stub.
Missing cassettes **skip** rather than implicitly calling Azure. Recording
requires both `--live` and `SOVEREIGN_CLI_ALLOW_LIVE=1`, plus explicit
`SOVEREIGN_CLI_TEST_SUBSCRIPTION_ID` / `SOVEREIGN_CLI_TEST_TENANT_ID` GUIDs.
The test subscription must already be registered for the pinned Sovereign API
in Korea Central; no existing development resource group is reused.

All Azure calls use the selected subscription without changing the active
account. Core scenarios create random, owned resource groups/views with one dedicated
assignment per view; cleanup verifies ownership and removes orphan assignments.
Failure cleanup retains temporary inputs/manifests and reports their path.
Recording processors scrub subscription/tenant and identity data, map assignment
names onto SDK playback names, and redact signed ARM polling paths and query
values consistently in requests, response headers, and bodies. Replay uses
network-forbidding cassette mode and request-body matching.

Run all offline/support tests from this extension directory:

```powershell
python -m pytest .\azext_sovereign\tests\latest -q
```

To re-record the read-only case, point `SOVEREIGN_CLI_READONLY_VIEW_ID` to an
approved Korea Central test View tagged `purpose=SovereignCliRecordingData`
with its own assignment. Use group `rg-sovrec-readonly-<12 hex digits>` and
View `sv-sovrec-readonly-<same 12 hex digits>`. The test never updates or
deletes that fixture. For a populated report capture, wait for `UpToDate`
before recording. Populated Korea Central reports and positive resource
reasoning remain pending.

To re-record remediation, set `SOVEREIGN_CLI_REMEDIATION_DB_ID` to an approved,
empty primary SQL database in `koreasouth` in the same subscription. Use
`rg-sovrec-sql-<suffix>`, `sql-sovrec-<suffix>`, and `db-sovrec-<suffix>` with
the same 12-hex-digit suffix. Tag the database with
`purpose=SovereignCliRemediationSource` and `recordingRun=<suffix>`.
The scenario reads the SQL fixture and cleans up its own Korea Central View
and assignment; the fixture owner removes the source SQL group separately.

Interactive confirmation remains covered by offline prompt tests; automated
recordings explicitly use `--yes` for newly created assignments.