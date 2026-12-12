# Developing nvme-conversion

User behavior, prerequisites and recovery guidance are in [README.md](README.md).
Test commands, live-test procedures and validation scope are in
[TESTING.md](TESTING.md).

## Setup

Use the [Azure CLI development tools](https://github.com/Azure/azure-cli-dev-tools)
and the repository's [contribution guide](../../CONTRIBUTING.rst).
Use a Python version supported by the Azure CLI development environment.

From the repository root:

```bash
python3 -m venv .venv-azdev
source .venv-azdev/bin/activate
python -m pip install azdev
azdev setup -r . -e nvme-conversion
```

Keep the virtual environment active when invoking azdev. The extension declares
`azure-mgmt-compute>=30.0.0`; its client factory uses Azure CLI authentication and
the selected subscription. Do not assume its SDK dependency is the same version
as the SDK bundled with a separately installed CLI.

For a local wheel build, from `src/nvme-conversion`:

```bash
python -B setup.py bdist_wheel
```

To try the wheel without replacing the normal extension installation, set
`AZURE_EXTENSION_DIR` to a new disposable directory before installing and
running it:

```bash
export AZURE_EXTENSION_DIR="$(mktemp -d)"
az extension add --source dist/nvme_conversion-1.0.0b1-py3-none-any.whl --allow-preview true --yes
az extension show --name nvme-conversion
```

Retain that environment variable for subsequent CLI commands. Remove only the
specific disposable directory after testing; do not remove the user's normal
extension directory.

## Implementation

| Module | Responsibility |
|---|---|
| `__init__.py`, `commands.py`, `_params.py`, `_help.py` | Command loading, registration, arguments and help |
| `custom.py` | VM/ADE/SKU validation, orchestration, deallocation, updates and startup |
| `_client_factory.py` | Compute management client using the CLI context |
| `_guest_checks.py` | Shared bounded guest-agent readiness polling |
| `_linux_checks.py`, `_linux_script.py` | Configured Linux readiness, physical NVMe root/current-kernel verification and read-only previews |
| `_windows_checks.py` | Windows version, boot settings, guest-agent waits and runtime verification |
| `_format.py`, `_validators.py` | Table output and argument validation |

Custom commands are used because conversion coordinates multiple resources and
guest operations rather than one CRUD request. The printed eight steps are
phases, not a fixed number of API requests: disk inventory size, guest checks,
polling and Windows post-boot remediation affect the request count.

## Safety contracts

- Require explicit Gen2 metadata and verify ADE absence on every attached disk
  before NVMe preparation. Unknown inventories and API failures must not mean
  "not encrypted".
- Validate target capabilities and applicable subscription restrictions before
  OS preparation or deallocation. Retaining a current SKU is distinct from
  requesting a resize. Metadata preflight does not reserve Azure capacity.
- Run guest checks only on a running VM. Explicit checks of an already-current
  NVMe controller still validate the guest unless OS checks were disabled.
- Verify referenced boot files and a usable kernel executable for each genuine
  guest kernel, including ARM `Image` layouts. Resolve the optional BLS
  `tuned_initrd` from GRUB environment data without evaluating shell expressions;
  an unset optional value does not replace the required primary initrd.
  Normalize compressed `vmlinux` filenames without dropping real
  missing-kernel/module/initramfs failures or counting module-only directories.
- Preserve valid persistent Azure aliases only when their NVMe provider is known.
  Otherwise, fail the check or resolve the existing device to a filesystem UUID
  in repair mode. Do not convert temporary resource-disk aliases to persistent UUIDs.
- Reconcile existing extension-managed fallback rules even when azure-vm-utils
  is installed. Ignore comment-only differences, not unsafe rule changes.
  Rule numbering alone does not establish priority between competing symlink
  owners.
- Treat explicit complete guest confirmations as required, retain guest failure
  details, and never continue to controller writes after preparation fails.
- Abort subsequent guest repair phases after any failed check; do not rebuild
  GRUB or migrate fstab after a failed driver inspection/rebuild. Keep collecting
  failures only in read-only/preview modes. Retain boot-tool exit codes and
  stderr context without implying rollback of repairs already applied.
- Require confirmed deallocation before disk/controller writes. Startup and
  post-boot failures are partial conversions, not automatic rollbacks.
- Complete deferred NVMe preparation through the CLI, not user-run guest
  scripts. On an already-NVMe VM, require explicit --fix-os/--start-vm and
  confirmation; never repeat disk/controller updates or resizing. Windows
  verifies persistence after a controlled restart; Linux only verifies the
  current boot and does not add a restart.
- Keep check read-only and repairs opt-in. Both dry-run paths only print repair
  reports, even when --fix-os is supplied; neither writes temporary/staging files.
  Require complete preview confirmations without accepting them as READY.
- Return preview reports and deferred-start JSON even with --no-wait. Register
  the start-only flag explicitly; framework no-wait support discards results.
  Use the CLI-aware logger for diagnostic output, not unconfigured root logging.

## Upstream attribution

This extension derives from
[Azure-NVMe-Conversion.ps1](https://github.com/Azure/SAP-on-Azure-Scripts-and-Utilities/tree/main/Azure-NVMe-Utils)
in Azure/SAP-on-Azure-Scripts-and-Utilities. The Windows preparation comparison
used its public script version `2026082514`.

The required Windows state includes the `stornvme.sys` binary, DWORD boot-start
settings for `stornvme`/`vpci`/`pci`, removal of blocking stornvme/vpci overrides,
and the NVMe parameter values documented in the README's Windows readiness
section. PCI `StartOverride` is allowed and preserved. Repairs validate SC
completion, flush registry state and require readback; synchronous NVMe startup
also verifies persistence after the opt-in controlled restart.

The original script's raw disk PATCH is implemented with the management SDK,
not copied authentication or hand-built REST requests.

## Release metadata

Keep `setup.py`, `HISTORY.rst` and preview metadata consistent with the repository's
[extension versioning guidelines](https://github.com/Azure/azure-cli/blob/dev/doc/extensions/versioning_guidelines.md).
For this new extension, the initial preview version is `1.0.0b1`.
The publishing pipeline creates the `src/index.json` update after merge;
do not add a manual index update to an extension-source PR.
