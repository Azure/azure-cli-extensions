# Azure NVMe Conversion Extension

Convert Azure Virtual Machines between SCSI and NVMe disk controllers.

For contributor setup and design invariants, see [DEVELOPMENT.md](DEVELOPMENT.md).
For test commands and the dated live-validation matrix, see [TESTING.md](TESTING.md).

The requirements, commands, safety gates and parameters below apply to both
platforms. Jump directly to [Windows guidance](#windows) or
[Linux guidance](#linux) for platform-specific preparation and boot verification.

## Prerequisites and installation

- Azure CLI 2.70.0 or later and access to the selected subscription.
- A Generation 2 VM with a managed OS disk and a target size advertising support
  for the requested controller.
- No ADE on OS or data disks when targeting NVMe; see [ADE exclusion](#ade-exclusion).
- A running VM and functioning guest agent for NVMe OS checks/repairs.
- Permissions for VM/disk/extension/SKU reads and guest RunCommand. Although
  `check` does not intentionally modify guest configuration, RunCommand requires
  more than Reader access. Conversion also needs deallocate/start, VM update and
  OS-disk update permissions.

After publication, install the preview with:

```bash
az extension add --name nvme-conversion --allow-preview true
```

For testing this PR before publication, use the isolated local-wheel workflow in
the development guide.

## Why use this extension?

The built-in `az vm update --disk-controller-type` only sets the controller property on the VM — one step out of eight required for a safe conversion. This extension orchestrates the full lifecycle:

| Step | `az vm update` | `az nvme-conversion convert` |
|---|---|---|
| Pre-flight validation (Gen2, ADE, SKU) | Manual | Automatic |
| OS readiness check & fix | Manual guest preparation | `--fix-os` |
| OS disk `supportedCapabilities` update | Separate `az disk update` | Automatic |
| VM deallocate | Separate `az vm deallocate` | Automatic (skips only if confirmed deallocated) |
| VM resize + controller change | `az vm update` | Combined in one step |
| VM start | Separate `az vm start` | `--start-vm` |
| Rollback instructions | None | Provided in output |
| Dry-run mode | None | `--dry-run` |

## Usage

```bash
# Convert a VM (auto-detects controller type, keeps current size if it supports both)
az nvme-conversion convert --resource-group myRG --vm-name myVM --start-vm

# Convert and change VM size
az nvme-conversion convert --resource-group myRG --vm-name myVM --vm-size Standard_E4bds_v5 --start-vm

# Check VM readiness without making changes
az nvme-conversion check --resource-group myRG --vm-name myVM

# Explicitly convert to SCSI with a different size
az nvme-conversion convert --resource-group myRG --vm-name myVM --controller-type SCSI --vm-size Standard_E4s_v5 --start-vm

# Preview NVMe preparation without applying fixes or converting
az nvme-conversion convert --resource-group myRG --vm-name myVM --controller-type NVMe --dry-run

# Auto-fix OS settings during conversion
az nvme-conversion convert --resource-group myRG --vm-name myVM --fix-os --start-vm --yes
```

## Preparation safety

NVMe conversion and readiness checks require a running VM when OS checks are
enabled, including dry-run. A stopped, deallocated, transitional or unknown
power state fails readiness and blocks conversion before guest commands or
resource writes. Use `--ignore-os-check` only for guests prepared separately;
this explicit opt-out and returning to SCSI remain supported.
An explicit `check --controller-type NVMe` also checks an already-current Linux
or Windows NVMe guest; it does not silently treat an uninspected guest as ready.

When resizing, SKU validation checks applicable subscription location/zone
restrictions, not just advertised zone support. Restricted resizes fail before
OS preparation or deallocation and report the restriction reason. With SKU
checks enabled, unsupported or unverifiable target sizes also stop before guest
repairs. Keeping the current SKU does not require availability for a new allocation.
These are preflight checks, not a reservation: Azure capacity/allocation or
update failures can still occur later, after guest preparation.

Both platforms require explicit, complete RunCommand confirmations. Failed or
incomplete inspections and repairs block conversion, including with `--fix-os`.
Linux repair stops at the first failed check rather than continuing to later
GRUB or fstab changes. Boot-tool failures retain the command, exit status and
diagnostic output. Earlier repairs are not automatically reverted. Read-only
checks and previews can continue collecting failures without applying repairs.
See the platform sections for the specific settings and checks.

Dry-run prints a repair report on both platforms without writing configuration,
temporary preview or staging files. It takes precedence over `--fix-os` and stops before deallocation,
disk/controller updates or startup, even with `--start-vm`/`--no-wait`.
It returns `status: dry-run-complete`, not a readiness or actual NVMe-boot
guarantee. When guest preview runs, the result includes a `report` array of
inspection and proposed-repair lines; table output displays these as plan rows.
The report remains available with `--no-wait`. The platform sections explain
what each preview inspects.

Disk and controller updates require confirmed deallocation. A stopped,
transitional or unknown power state is not treated as deallocated.
Startup and post-boot failures can leave a partial conversion; no automatic
rollback is performed.

## ADE exclusion

NVMe is refused when ADE is present on the OS disk or any attached data disk,
or when the VM extension/disk inventory cannot be verified. The preflight checks
Linux and Windows ADE handler identities, VM disk encryption settings and every
managed disk's ADE metadata. Extension names need not be the default, and API
errors are not treated as "not installed". Unlocking a disk or removing the
extension does not prove that the disks are decrypted.

This gate cannot be bypassed with OS/SKU skip flags or dry-run. A return to SCSI
is not blocked by the NVMe ADE exclusion. SSE, customer-managed server-side keys
and encryption at host are not ADE.

Successful ADE checks include `vmResourceId` and a versioned `nvmeEligibility` object
with source VM identity, UTC check time, OS/data disk IDs and explicit ADE-free
states. Failed/unknown ADE checks return no eligibility object and stop before
guest RunCommand. Consumers must require `overallStatus: passed`, not just a
zero process exit. This is diagnostic control-plane metadata, not signed Azure
attestation or a guarantee of OS readiness.

## Parameters

| Parameter | Description | Required |
|---|---|---|
| `--resource-group -g` | Resource group of the VM | Yes |
| `--vm-name -n` | VM name | Yes |
| `--controller-type` | Target controller type (NVMe or SCSI). Auto-detected if omitted | No |
| `--vm-size` | Target VM size/SKU. If omitted, keeps current size when it supports the target controller | No |
| `--start-vm` | Start VM after conversion | No |
| `--fix-os` | Auto-fix OS settings for NVMe readiness | No |
| `--ignore-sku-check` | Skip SKU validation | No |
| `--ignore-os-check` | Skip OS readiness check | No |
| `--dry-run` | Preview OS preparation without applying fixes or converting | No |
| `--sleep-seconds` | Delay before starting VM (default: 15) | No |
| `--yes -y` | Skip confirmation prompts | No |
| `--no-wait` | Do not wait for VM start to complete | No |

## NVMe startup results and deferred completion

For synchronous NVMe startup with OS checks enabled, the CLI waits for the guest
agent and verifies guest readiness and the actual NVMe boot disk. The result uses
`windowsPostBoot` on Windows and `linuxPostBoot` on Linux, with the same statuses:

- `verified`: the OS-specific boot checks passed.
- `pending`: startup was deferred or `--no-wait` was used.
- `skipped`: OS checks were explicitly disabled.

`--no-wait` skips only waiting for the final start. Preparation, deallocation
and disk/VM updates are still awaited, and the CLI returns the pending result
and completion command rather than discarding JSON output.

`status: succeeded` alone describes the conversion; it is not verified guest
health while post-boot status is pending/skipped. Windows persistence verification
and Linux current-boot verification differ as described in their sections below.

For automated conversion or completion, use the same command on either OS:

```bash
az nvme-conversion convert --resource-group myRG --vm-name myVM --controller-type NVMe --fix-os --start-vm
```

For a pending result, this is also returned as
`windowsPostBoot.completeCommand` or `linuxPostBoot.completeCommand`.
On an already-NVMe VM, it starts the guest if necessary, repairs settings and
verifies boot health. It does **not** deallocate, resize or update disk/controller
properties. The result includes `conversionPerformed: false`.

Completion requires `--fix-os --start-vm`, waits synchronously and prompts for
confirmation unless `--yes` is supplied. Do not combine it with `--no-wait`,
`--ignore-os-check` or a different `--vm-size`. Gen2 and ADE checks still apply.
An in-progress start is waited on without starting twice; unknown or
stopping/deallocating states fail instead of starting blindly.

On a running already-NVMe guest, `--controller-type NVMe --dry-run` previews
repairs without startup or configuration changes. Without `--fix-os` or
`--dry-run`, selecting the current controller remains a no-op.

For read-only verification, use `az nvme-conversion check --controller-type NVMe`
with the VM's resource group and name, and require `overallStatus: passed`.
No manual guest scripts are required.


## Windows

### Readiness and preparation

Windows preparation requires the `stornvme.sys` binary, boot start for
`stornvme`/`vpci`/`pci`, absence of the NVMe/virtual-PCI startup overrides, and
the required NVMe parameters in every ControlSet. PCI `StartOverride` is allowed
and is not removed. Fixes wait for `sc.exe`, check its exit code, write DWORD
values, flush registry state synchronously and verify it again.

The required DWORD parameters are `IoTimeoutValue=240`, `BusType=17`,
`StorageSupportedFeatures=3` and `PnpInterface\5=1` under stornvme's parameters.
The extension manages these values; users do not need to edit the registry.

The Windows-only option `--ignore-windows-version-check` skips the Windows
version check; it does not bypass the common ADE exclusion.

### Dry-run preview

Windows `--dry-run` inspects every ControlSet and prints the required DWORD
and startup-override repairs without registry/service changes, registry flushes
or staging files. Missing parameter keys/values and wrong value types are
reported as planned repairs; missing driver binaries/services, empty ControlSet
inventories and inspection errors still fail.

### Startup and persistence verification

Windows `--start-vm` without `--no-wait` verifies guest-agent readiness and actual
NVMe boot-disk enumeration. With `--fix-os`, it reapplies settings after the first
NVMe boot, performs a controlled restart and verifies persistence. Without
`--fix-os`, post-boot checks are read-only. A failed start or post-boot check
reports that conversion may already have changed the VM.

`windowsPostBoot.rebooted` records whether the controlled persistence restart
was performed. Use the common completion command above after deferred startup;
the CLI handles registry repairs and the restart, not user-run scripts.

## Linux

### Readiness and preparation

Linux preparation verifies the actual NVMe PCI and Hyper-V PCI modules for each
installed kernel, using its distribution-specific boot images. Empty inventories,
failed inspections/rebuilds and remaining errors block conversion, including with
`--fix-os`. Multi-letter SCSI names are supported; UUID queries do not depend on
`blkid` field order. Unresolved legacy fstab entries fail without replacing fstab.

Kernel inventory comes from installed kernel package files and boot-image/GRUB/BLS
references, not every `/lib/modules` directory. Module-only folders such as those
populated by RHEL's `kmod-kvdo` are not additional kernels. Package-query failures
and missing images for genuine installed/boot-referenced kernels remain blocking;
check/fix/dry-run behavior is preserved. Compressed `vmlinux` files normalize their
`.gz`, `.xz` or `.zst` suffix before resolving the kernel release, so SLES package
compression is not mistaken for another kernel. Real missing module directories
or initramfs images still block readiness.
Required static GRUB/BLS kernel and initrd references are checked independently
of whether NVMe/Hyper-V PCI drivers are built in. A missing referenced boot file
cannot be repaired merely by adding drivers. ARM `Image` layouts are supported;
RHEL's optional `tuned_initrd` is resolved from the GRUB environment, and any
referenced nonempty value must identify an existing file.

Persistent Azure aliases in fstab need a known NVMe provider. Legacy root aliases
require current extension-managed fallback rules; supported OS/data aliases may
use azure-vm-utils with its disk rules. Without the appropriate provider, checks
fail and `--fix-os` either installs/repairs the fallback or resolves the current
filesystem to a UUID. Existing valid aliases are preserved. Temporary
`/dev/disk/azure/resource*` paths are not migrated to persistent UUIDs.

### Dry-run preview

Linux `--dry-run` reports proposed initramfs/driver rebuilds, GRUB normalization,
fstab UUID migrations and fallback-rule changes. It does not create preview
directories, backups or temporary files, or delete an earlier staging directory.

### Startup verification

For NVMe conversion, synchronous Linux `--start-vm` waits for a ready guest agent,
rechecks configured OS readiness, resolves the root filesystem through LVM or
Btrfs subvolume paths to physical NVMe disks, and requires runtime
`nvme_core.io_timeout=240` plus exactly one corresponding kernel command-line
argument.

Linux does **not** perform an additional automatic restart, including with
`--fix-os`. `linuxPostBoot.rebooted` is false and `verified` describes the current
boot, not persistence across another reboot. If repairs change boot-time settings
that are not active yet, verification fails instead of claiming success. Restart
with Azure CLI in the appropriate maintenance window, then rerun completion or
the read-only check.

### Linux GRUB and BLS timeout handling

Linux readiness requires exactly one `nvme_core.io_timeout=240` argument in
every effective GRUB kernel entry or BLS entry. Defaults alone, substring
matches such as `2400`, duplicate arguments and a single ready entry do not
prove readiness. BLS inspection uses `grubby --info=ALL` when available;
otherwise every BLS options entry must contain the explicit value.

`--fix-os` removes old timeout arguments from both GRUB command-line variables,
sets the shared kernel arguments to 240, regenerates the selected configuration
and rechecks the effective entries. BLS repair requires `grubby` and replaces
existing timeout arguments across all kernels. Failed or ineffective generation
does not report success. Dry-run only reports the required normalization and
proposed commands.

Fallback udev OS-disk aliases use the namespace ID, not the kernel-name suffix,
so a data namespace named `nvme0n1` cannot take the OS alias. A stale
extension-managed rule fails checks even if azure-vm-utils was installed later.
`--fix-os` refreshes its rules; dry-run reports the replacement without applying it.
Comment-only differences do not require repair. Filename numbering alone does
not give one producer priority over another.

#### RHEL 7 standalone EFI

For RHEL/redhat/CentOS 7 guests with `/etc/grub2-efi.cfg`, Linux readiness checks
the resolved standalone EFI kernel entries rather than accepting a timeout argument
from `/etc/default/grub` or an unrelated generated configuration. `--fix-os`
regenerates the verified standalone target and requires exact timeout 240 on every
kernel entry. Dry-run does not rebuild or modify boot files. Broken links, modern
redirect stubs in this old-layout branch, and failed/ineffective generation are
reported explicitly rather than overwritten or treated as ready. The same exact
timeout verification now applies to other supported release and BIOS layouts.
This GRUB correction does not alter encryption; the separate ADE eligibility
gate described above still applies.
