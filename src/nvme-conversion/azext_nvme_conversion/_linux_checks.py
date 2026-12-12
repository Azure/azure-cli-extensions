# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Linux-specific OS checks and fixes for NVMe conversion.

Steps performed (via embedded bash script sent through RunCommand):
  1. check_azure_vm_utils  — Warn if azure-vm-utils is not installed
  2. check_nvme_driver     — Verify NVMe driver in initrd/initramfs or kernel built-in
  3. check_nvme_timeout    — Verify nvme_core.io_timeout=240 in grub
  4. check_fstab           — Check /etc/fstab for deprecated /dev/sd* and /dev/disk/azure/scsi* entries

Supported distros: Ubuntu, Debian, RHEL, CentOS, Rocky, AlmaLinux, SLES, OL, Azure Linux, Mariner

To add a new Linux check:
  - Add a new function in the bash script (_linux_script.py)
  - Call it from the "Run the checks" section at the bottom of the script
  - If fixing is supported, honor the $fix and $dry_run flags
"""

from azure.cli.core.azclierror import ValidationError
from knack.log import get_logger

logger = get_logger(__name__)

_LINUX_NVME_BOOT_SCRIPT = r"""#!/bin/bash
set -euo pipefail
fail() {
    echo "[ERROR] $1"
    echo "NVME_LINUX_BOOT_RESULT:FAILED"
    exit 1
}
trap 'fail "Linux boot inspection failed at line $LINENO."' ERR
root_device=$(findmnt -rn -o SOURCE /)
root_device="${root_device%%\[*}"
[ -n "$root_device" ] || fail "Cannot identify the root filesystem device."
if ! inventory=$(lsblk -srn -o KNAME,TYPE "$root_device"); then
    root_device="/dev/block/$(findmnt -rn -o MAJ:MIN /)"
    inventory=$(lsblk -srn -o KNAME,TYPE "$root_device") || fail "Cannot inspect root block-device ancestry."
fi
disks=$(awk '$2 == "disk" {print $1}' <<< "$inventory" | sort -u)
[ -n "$disks" ] || fail "No physical root disk was found."
while IFS= read -r disk; do
    case "$disk" in
        nvme[0-9]*n[0-9]*) ;;
        *) fail "Root filesystem uses non-NVMe physical disk: $disk" ;;
    esac
done <<< "$disks"
echo "OSDisk:Controller:NVMe"
runtime_timeout=$(cat /sys/module/nvme_core/parameters/io_timeout)
[ "$runtime_timeout" = 240 ] || fail "Runtime nvme_core.io_timeout is not 240."
echo "nvme_core:io_timeout:240"
awk '{
    count = 0
    for (i = 1; i <= NF; i++) {
        if ($i ~ /^nvme_core[.]io_timeout=/) {
            count++
            if ($i != "nvme_core.io_timeout=240") bad = 1
        }
    }
    exit !(count == 1 && !bad)
}' /proc/cmdline || fail "Current boot requires exactly one nvme_core.io_timeout=240 argument."
echo "KernelCmdline:io_timeout:240"
echo "NVME_LINUX_BOOT_RESULT:READY"
"""


def verify_linux_nvme_boot(compute_client, resource_group_name, vm_name):
    """Verify physical NVMe root disks and the running kernel's timeout settings."""
    from azure.mgmt.compute.models import RunCommandInput

    run_input = RunCommandInput(command_id='RunShellScript', script=[_LINUX_NVME_BOOT_SCRIPT])
    result = compute_client.virtual_machines.begin_run_command(
        resource_group_name, vm_name, run_input).result(timeout=600)
    lines = set()
    for output in (result.value or []):
        for line in (output.message or '').splitlines():
            if line.strip():
                lines.add(line.strip())
                logger.warning('  Boot check: %s', line.strip())
    required = {'OSDisk:Controller:NVMe', 'nvme_core:io_timeout:240', 'KernelCmdline:io_timeout:240',
                'NVME_LINUX_BOOT_RESULT:READY'}
    errors = sorted(line for line in lines if '[ERROR]' in line or (
        line.startswith('NVME_LINUX_BOOT_RESULT:') and line != 'NVME_LINUX_BOOT_RESULT:READY'))
    missing = sorted(required - lines)
    if errors or missing:
        details = errors + (['Missing confirmations: ' + ', '.join(missing)] if missing else [])
        raise ValidationError(
            'Linux current-boot NVMe verification failed. Boot-time repairs may require a VM restart '
            'before taking effect; Linux is not automatically restarted.\n' + '\n'.join(details))


def prepare_linux(compute_client, resource_group_name, vm_name, fix_os, dry_run):
    """Check/fix Linux NVMe readiness via RunCommand with embedded bash script.

    The bash script is sent to the VM and executed remotely. It checks:
    - azure-vm-utils presence (recommended for NVMe symlinks and io_timeout)
    - NVMe driver availability in initrd/initramfs or as kernel built-in
    - nvme_core.io_timeout=240 grub kernel parameter
    - /etc/fstab for deprecated device paths that break on NVMe

    Args:
        fix_os:  If True, the script will attempt to fix issues (rebuild initramfs,
                 update grub, replace fstab entries with UUIDs).
        dry_run: If True, print proposed repairs without writing configuration or staging files.
    """
    from azext_nvme_conversion._linux_script import get_linux_check_script
    from azure.mgmt.compute.models import RunCommandInput

    args = []
    if fix_os:
        args.append('-fix')
    if dry_run:
        args.append('-dryrun')

    script_text = get_linux_check_script()
    # RunCommand parameters become positional args ($1, $2, ...) for the script
    params = [{'name': f'arg{i}', 'value': a} for i, a in enumerate(args)] if args else None
    run_input = RunCommandInput(
        command_id='RunShellScript',
        script=[script_text],
        parameters=params
    )

    logger.warning('Running Linux NVMe readiness check%s...', ' (dry-run)' if dry_run else '')
    result = compute_client.virtual_machines.begin_run_command(
        resource_group_name, vm_name, run_input).result(timeout=600)

    errors = []
    output_lines = []
    confirmations = set()
    for output in (result.value or []):
        message = output.message or ''
        for line in message.split('\n'):
            line = line.strip()
            if line:
                output_lines.append(line)
                confirmations.add(line)
                if '[ERROR]' in line:
                    errors.append(line)
                logger.warning('  OS check: %s', line)

    expected = 'NVME_PREPARATION_RESULT:DRYRUN' if dry_run else 'NVME_PREPARATION_RESULT:READY'
    if expected not in confirmations or any(
            line.startswith('NVME_PREPARATION_RESULT:') and line != expected for line in confirmations):
        details = errors or output_lines[-10:] or ['No guest output was received.']
        raise ValidationError(
            'Linux NVMe preparation did not confirm successful completion. '
            'RunCommand output was empty, incomplete, or the guest checks/repairs failed.\n' +
            '\n'.join(details))
    if errors:
        raise ValidationError(
            'Linux NVMe preparation or preview reported failures:\n' +
            '\n'.join(f'  - {e}' for e in errors) +
            '\nResolve the reported failures before converting the controller.')
    if dry_run:
        return output_lines
    return None
