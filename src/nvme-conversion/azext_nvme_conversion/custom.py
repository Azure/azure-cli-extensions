# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Core conversion logic for nvme-conversion extension.

Orchestrates the full SCSI<->NVMe conversion flow:
  1. Validate VM (exists, Gen2, no ADE, power state)
  2. Resolve target controller type and VM size
  3. Validate SKU capabilities
  4. Check/fix OS readiness via RunCommand
  5. Deallocate VM, update disk capabilities, update VM, optionally start
"""

import sys
from datetime import datetime, timezone
from azure.core.exceptions import AzureError
from azure.mgmt.core.tools import parse_resource_id
from azure.cli.core.azclierror import (
    InvalidArgumentValueError,
    ResourceNotFoundError,
    ValidationError,
)
from knack.log import get_logger

logger = get_logger(__name__)


def _status(msg):
    """Print a status message to stderr with immediate flush."""
    print(msg, file=sys.stderr, flush=True)


def nvme_conversion_convert(cmd, resource_group_name, vm_name, vm_size=None,
                            new_controller_type=None,
                            start_vm=False,
                            fix_os=False,
                            dry_run=False,
                            ignore_sku_check=False,
                            ignore_os_check=False,
                            ignore_windows_version_check=False,
                            sleep_seconds=15,
                            no_wait=False,
                            yes=False):
    """Convert a VM's disk controller between SCSI and NVMe."""
    from azext_nvme_conversion._client_factory import cf_compute

    compute_client = cf_compute(cmd.cli_ctx)

    _status(f'[1/8] Validating VM {vm_name}...')

    # Phase 1: Validation
    vm = _validate_vm(compute_client, resource_group_name, vm_name)
    os_type = _detect_os_type(vm)
    original_vm_size = vm.hardware_profile.vm_size

    # Auto-detect target controller type if not specified
    new_controller_type = _resolve_controller_type(vm, new_controller_type)
    if (new_controller_type or _get_current_controller(vm)) == 'NVMe':
        _check_ade_eligibility(compute_client, resource_group_name, vm_name, vm)
    if new_controller_type is None:
        if _get_current_controller(vm) == 'NVMe' and (fix_os or dry_run):
            return _complete_nvme_guest(
                compute_client, resource_group_name, vm, os_type, vm_size, start_vm, no_wait,
                dry_run, ignore_os_check, ignore_windows_version_check, yes)
        return {'status': 'no-change', 'vm': vm_name, 'message': 'VM is already on the desired controller type.'}

    # Resolve SKU list once when SKU-based validation/resolution is enabled.
    vm_skus = _get_vm_skus(compute_client, vm.location) if not ignore_sku_check else None

    # Resolve VM size: use current if not specified and current supports the target controller
    _status('[2/8] Resolving VM size...')
    vm_size = _resolve_vm_size(compute_client, vm, vm_size, new_controller_type,
                               ignore_sku_check, vm_skus=vm_skus)

    _status(f'       Target: {new_controller_type}, Size: {vm_size}')

    # Dynamic confirmation prompt with VM-specific context
    if not yes:
        from knack.prompting import prompt_y_n
        if not prompt_y_n(
                f'This will deallocate VM \'{vm_name}\', change its disk controller to {new_controller_type}, '
                f'and resize to {vm_size}'
                + ('. The VM will be restarted after conversion.' if start_vm else
                   '. The VM will remain deallocated after conversion.')
                + ' Continue?', default='n'):
            raise SystemExit('Aborted by user.')

    _status('[3/8] Checking prerequisites (ADE, generation, power state)...')
    _check_vm_generation(compute_client, vm)

    vm_is_running = _check_vm_power_state(
        compute_client, resource_group_name, vm_name, fix_os,
        require_running=new_controller_type == 'NVMe' and not ignore_os_check)

    if os_type == 'Windows' and not ignore_windows_version_check:
        _check_windows_version(vm)

    # Phase 2: SKU validation
    if not ignore_sku_check:
        _status('[4/8] Validating SKU capabilities (this may take a moment)...')
        _validate_sku(compute_client, vm, vm_size, new_controller_type, os_type,
                      original_vm_size, vm_skus=vm_skus)
    else:
        _status('[4/8] SKU validation skipped.')

    # Phase 3: OS preparation (requires running VM)
    preview_report = None
    if not ignore_os_check and vm_is_running:
        _status('[5/8] Checking OS readiness via RunCommand (60-120s)...')
        preview_report = _prepare_os(compute_client, resource_group_name, vm_name, os_type,
                                     new_controller_type, fix_os, dry_run)
    elif not vm_is_running:
        _status('[5/8] OS readiness check skipped (VM is not running).')
    else:
        _status('[5/8] OS readiness check skipped.')

    # Dry-run stops here
    if dry_run:
        _status('Dry-run complete. No VM changes were made.')
        result = {'status': 'dry-run-complete', 'vm': vm_name}
        if preview_report is not None:
            result['report'] = preview_report
        return result

    # Phase 4: Conversion
    if vm_is_running or _get_vm_power_state(compute_client, resource_group_name, vm_name) != 'PowerState/deallocated':
        _status(f'[6/8] Shutting down VM {vm_name} (1-3 minutes)...')
        _stop_vm(compute_client, resource_group_name, vm_name)
    else:
        _status(f'[6/8] VM {vm_name} is confirmed deallocated. Skipping shutdown.')

    _status('[7/8] Updating OS disk capabilities and VM size...')
    _update_disk_capabilities(compute_client, vm, new_controller_type)
    _update_vm(compute_client, resource_group_name, vm, vm_size, new_controller_type)

    # Phase 5: Start VM
    post_boot = _start_vm_after_conversion(
        compute_client, resource_group_name, vm_name, os_type, new_controller_type,
        start_vm, no_wait, sleep_seconds, fix_os, ignore_os_check)

    result = {
        'status': 'succeeded',
        'vm': vm_name,
        'resourceGroup': resource_group_name,
        'previousSize': original_vm_size,
        'newSize': vm_size,
        'controllerType': new_controller_type,
        'vmStarted': start_vm,
    }
    if post_boot is not None:
        result[f'{os_type.lower()}PostBoot'] = post_boot

    if new_controller_type == 'NVMe':
        result['revertCommand'] = (
            f'az nvme-conversion convert --resource-group {resource_group_name} '
            f'--vm-name {vm_name} --controller-type SCSI '
            f'--vm-size {original_vm_size} --start-vm --yes'
        )
        logger.warning('To revert: %s', result['revertCommand'])

    return result


def nvme_conversion_check(cmd, resource_group_name, vm_name, vm_size=None,
                          new_controller_type=None,
                          ignore_sku_check=False,
                          ignore_os_check=False,
                          ignore_windows_version_check=False):
    """Check VM readiness for NVMe conversion without making changes."""
    from azext_nvme_conversion._client_factory import cf_compute

    compute_client = cf_compute(cmd.cli_ctx)

    _status('[1/7] Checking VM exists...')

    # VM exists
    try:
        vm = _validate_vm(compute_client, resource_group_name, vm_name)
    except (ResourceNotFoundError, ValidationError) as e:
        return {
            'vm': vm_name,
            'resourceGroup': resource_group_name,
            'checks': {'vmExists': {'status': 'failed', 'message': str(e)}},
            'overallStatus': 'failed',
        }

    os_type = _detect_os_type(vm)
    new_controller_type = _resolve_controller_type(vm, new_controller_type)

    # Resolve SKU list once for both _resolve_vm_size and _validate_sku
    vm_skus = None
    if new_controller_type is not None and (not ignore_sku_check or not vm_size):
        try:
            vm_skus = _get_vm_skus(compute_client, vm.location)
        except Exception:  # pylint: disable=broad-exception-caught
            vm_skus = None

    # Resolve VM size for the check
    resolved_vm_size = vm_size
    if new_controller_type is not None:
        try:
            resolved_vm_size = _resolve_vm_size(
                compute_client, vm, vm_size, new_controller_type, ignore_sku_check,
                vm_skus=vm_skus)
        except (InvalidArgumentValueError, ValidationError):
            resolved_vm_size = vm_size or vm.hardware_profile.vm_size

    results = {
        'vm': vm_name,
        'vmResourceId': vm.id,
        'resourceGroup': resource_group_name,
        'currentControllerType': _get_current_controller(vm),
        'targetControllerType': new_controller_type or _get_current_controller(vm),
        'targetVmSize': resolved_vm_size,
        'osType': os_type,
        'currentSize': vm.hardware_profile.vm_size,
        'checks': {'vmExists': {'status': 'passed'}},
    }

    if results['targetControllerType'] == 'NVMe':
        _status('[2/7] Checking ADE on the VM and all attached disks...')
        try:
            results['nvmeEligibility'] = _check_ade_eligibility(
                compute_client, resource_group_name, vm_name, vm)
            results['checks']['adeCheck'] = {'status': 'passed'}
        except ValidationError as e:
            results['checks']['adeCheck'] = {'status': 'failed', 'message': str(e)}
            results['overallStatus'] = 'failed'
            return results
    else:
        results['checks']['adeCheck'] = {
            'status': 'info', 'message': 'ADE exclusion applies to NVMe, not a return to SCSI.'}

    if new_controller_type is None:
        results['checks']['controllerCheck'] = {
            'status': 'info',
            'message': f'VM is already running {_get_current_controller(vm)}. No conversion needed.'
        }
        if _get_current_controller(vm) == 'NVMe' and not ignore_os_check:
            results['checks']['osReadiness'] = _check_existing_nvme(
                compute_client, resource_group_name, vm_name, vm, os_type, ignore_windows_version_check)
        results['overallStatus'] = (
            'failed' if any(value['status'] == 'failed' for value in results['checks'].values()) else 'passed')
        _status(f'       VM is already running {_get_current_controller(vm)}. No conversion needed.')
        return results

    results['checks']['controllerCheck'] = {'status': 'passed'}

    # Generation check
    _status('[3/7] Checking VM generation...')
    try:
        _check_vm_generation(compute_client, vm)
        results['checks']['generationCheck'] = {'status': 'passed'}
    except ValidationError as e:
        results['checks']['generationCheck'] = {'status': 'failed', 'message': str(e)}

    # Power state
    vm_is_running = False
    if not ignore_os_check:
        _status('[4/7] Checking power state...')
        try:
            vm_is_running = _check_vm_power_state(
                compute_client, resource_group_name, vm_name, False,
                require_running=new_controller_type == 'NVMe')
            results['checks']['powerState'] = {
                'status': 'passed' if vm_is_running else 'info',
                'message': '' if vm_is_running else 'VM is not running. OS checks skipped.'
            }
        except ValidationError as e:
            results['checks']['powerState'] = {'status': 'failed', 'message': str(e)}

    # Windows version
    if os_type == 'Windows' and not ignore_windows_version_check:
        _status('[5/7] Checking Windows version...')
        try:
            _check_windows_version(vm)
            results['checks']['windowsVersion'] = {'status': 'passed'}
        except ValidationError as e:
            results['checks']['windowsVersion'] = {'status': 'failed', 'message': str(e)}

    # SKU validation
    if not ignore_sku_check and resolved_vm_size:
        _status('[6/7] Validating SKU capabilities (this may take a moment)...')
        try:
            _validate_sku(compute_client, vm, resolved_vm_size, new_controller_type,
                          os_type, vm.hardware_profile.vm_size, vm_skus=vm_skus)
            results['checks']['skuValidation'] = {'status': 'passed'}
        except (ValidationError, InvalidArgumentValueError) as e:
            results['checks']['skuValidation'] = {'status': 'failed', 'message': str(e)}

    # OS readiness (check only, no fix — requires running VM)
    if not ignore_os_check and vm_is_running:
        _status('[6/7] Checking OS readiness via RunCommand (60-120s)...')
        try:
            _check_os_readiness(compute_client, resource_group_name, vm_name, os_type, new_controller_type)
            results['checks']['osReadiness'] = {'status': 'passed'}
        except ValidationError as e:
            results['checks']['osReadiness'] = {'status': 'failed', 'message': str(e)}

    failed = [k for k, v in results['checks'].items() if v['status'] == 'failed']
    results['overallStatus'] = 'failed' if failed else 'passed'

    _status(f'[7/7] Done. Overall: {results["overallStatus"]}')

    return results


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _complete_nvme_guest(compute_client, resource_group_name, vm, os_type, vm_size, start_vm, no_wait,
                         dry_run, ignore_os_check, ignore_windows_version_check, yes):
    """Finish guest preparation without repeating disk/controller conversion."""
    vm_name = vm.name
    current_size = vm.hardware_profile.vm_size
    if vm_size and vm_size.lower() != current_size.lower():
        raise ValidationError(
            'Post-boot completion does not resize the VM. Omit --vm-size or specify the current size.')
    if ignore_os_check:
        raise ValidationError('--ignore-os-check cannot be used for post-boot completion or its preview.')
    if not dry_run:
        if not start_vm:
            raise ValidationError(
                'Use --start-vm with --fix-os to authorize post-boot completion and guest preparation.')
        if no_wait:
            raise ValidationError('--no-wait cannot verify post-boot completion. Omit --no-wait.')

    _check_vm_generation(compute_client, vm)
    if os_type == 'Windows' and not ignore_windows_version_check:
        _check_windows_version(vm)
    if dry_run:
        _check_vm_power_state(compute_client, resource_group_name, vm_name, False, require_running=True)
        report = _prepare_os(compute_client, resource_group_name, vm_name, os_type, 'NVMe', False, True)
        return {'status': 'dry-run-complete', 'vm': vm_name, 'report': report}

    power_state = _get_vm_power_state(compute_client, resource_group_name, vm_name)
    if power_state not in (
            'PowerState/running', 'PowerState/starting', 'PowerState/stopped', 'PowerState/deallocated'):
        raise ValidationError(
            f'Cannot complete {os_type} preparation with unknown or transitional power state: {power_state}.')
    if not yes:
        from knack.prompting import prompt_y_n
        action = 'restart Windows and verify persistence' if os_type == 'Windows' else 'verify Linux boot health'
        if not prompt_y_n(
                f'VM \'{vm_name}\' already uses NVMe. This will start it if necessary, repair guest settings, '
                f'and {action}. The disk controller and VM size will not change. Continue?',
                default='n'):
            raise SystemExit('Aborted by user.')

    _status(f'Completing {os_type} NVMe post-boot preparation for {vm_name} without reconverting...')
    try:
        if power_state in ('PowerState/stopped', 'PowerState/deallocated'):
            _start_vm(compute_client, resource_group_name, vm_name)
        _verify_after_conversion(compute_client, resource_group_name, vm_name, os_type, True)
    except (AzureError, ValidationError) as e:
        raise ValidationError(
            f'{os_type} NVMe post-boot completion failed. The disk controller and VM size were not changed '
            'by this operation. Guest settings or power state may have changed; inspect boot diagnostics '
            f'before retrying.\n{e}') from e
    return {
        'status': 'succeeded', 'vm': vm_name, 'resourceGroup': resource_group_name,
        'previousSize': current_size, 'newSize': current_size, 'controllerType': 'NVMe', 'vmStarted': True,
        'conversionPerformed': False,
        f'{os_type.lower()}PostBoot': {'status': 'verified', 'rebooted': os_type == 'Windows'},
    }


def _start_vm_after_conversion(compute_client, resource_group_name, vm_name, os_type, new_controller_type,
                               start_vm, no_wait, sleep_seconds, fix_os, ignore_os_check):
    """Start the converted VM and return its OS-specific post-boot verification state."""
    post_boot = None
    nvme = new_controller_type == 'NVMe'
    if nvme:
        if ignore_os_check:
            post_boot = {'status': 'skipped', 'message': 'OS readiness checks were explicitly disabled.'}
        elif not start_vm or no_wait:
            verify_command = (
                f'az nvme-conversion check --resource-group {resource_group_name} '
                f'--vm-name {vm_name} --controller-type NVMe')
            complete_command = (
                f'az nvme-conversion convert --resource-group {resource_group_name} '
                f'--vm-name {vm_name} --controller-type NVMe --fix-os --start-vm')
            action = ('restart Windows and verify persistence and the NVMe boot disk' if os_type == 'Windows'
                      else 'verify the Linux NVMe boot disk and current kernel timeout settings')
            message = (
                f'{os_type} post-boot preparation is pending. Complete it through the CLI to start the VM '
                f'if necessary, repair guest settings and {action}.')
            logger.warning('%s Complete with: %s', message, complete_command)
            post_boot = {
                'status': 'pending', 'message': message,
                'completeCommand': complete_command, 'verifyCommand': verify_command}
    if start_vm:
        if no_wait:
            _status(f'[8/8] Starting VM {vm_name} (--no-wait)...')
            _start_vm_no_wait(compute_client, resource_group_name, vm_name)
        else:
            _status(f'[8/8] Waiting {sleep_seconds}s then starting VM {vm_name}...')
            import time
            time.sleep(sleep_seconds)
            if nvme and not ignore_os_check:
                try:
                    _start_vm(compute_client, resource_group_name, vm_name)
                    _verify_after_conversion(compute_client, resource_group_name, vm_name, os_type, fix_os)
                    post_boot = {'status': 'verified', 'rebooted': os_type == 'Windows' and fix_os}
                except (AzureError, ValidationError) as e:
                    raise ValidationError(
                        f'VM {vm_name} was updated to NVMe, but {os_type} start or post-boot verification failed. '
                        'VM changes were not rolled back. '
                        f'Inspect boot diagnostics before retrying or reverting.\n{e}') from e
            else:
                _start_vm(compute_client, resource_group_name, vm_name)
            _status(f'       VM {vm_name} started.')
    else:
        _status('[8/8] VM not started (use --start-vm to start automatically).')
    return post_boot


def _check_existing_nvme(compute_client, resource_group_name, vm_name, vm, os_type, ignore_windows_version_check):
    """Check an existing NVMe guest without converting or modifying it."""
    try:
        _check_vm_generation(compute_client, vm)
        if os_type == 'Windows' and not ignore_windows_version_check:
            _check_windows_version(vm)
        _check_vm_power_state(compute_client, resource_group_name, vm_name, False, require_running=True)
        if os_type == 'Windows':
            from azext_nvme_conversion._windows_checks import verify_windows_nvme_boot
            verify_windows_nvme_boot(compute_client, resource_group_name, vm_name)
        else:
            _check_os_readiness(compute_client, resource_group_name, vm_name, os_type, 'NVMe')
            from azext_nvme_conversion._linux_checks import verify_linux_nvme_boot
            verify_linux_nvme_boot(compute_client, resource_group_name, vm_name)
        return {'status': 'passed'}
    except ValidationError as e:
        return {'status': 'failed', 'message': str(e)}


def _validate_vm(compute_client, resource_group_name, vm_name):
    """Get VM and raise if not found or unsupported."""
    try:
        vm = compute_client.virtual_machines.get(resource_group_name, vm_name)
    except Exception as e:
        raise ResourceNotFoundError(
            f'VM {vm_name} not found in resource group {resource_group_name}: {e}') from e
    if not vm.storage_profile.os_disk.managed_disk:
        raise ValidationError(
            f'VM {vm_name} uses an unmanaged (page-blob) OS disk. '
            'Convert to a managed disk before running nvme-conversion.')
    return vm


def _get_vm_skus(compute_client, location):
    """Resolve and cache the list of virtualMachines SKUs for a location."""
    skus = list(compute_client.resource_skus.list(filter=f"location eq '{location}'"))
    return [s for s in skus if s.resource_type == 'virtualMachines']


def _detect_os_type(vm):
    """Detect if the VM is running Windows or Linux."""
    if vm.storage_profile.os_disk.os_type and str(vm.storage_profile.os_disk.os_type).lower() == 'windows':
        return 'Windows'
    return 'Linux'


def _assert_no_ade_settings(settings, disk_id):
    """Only absent settings or explicitly disabled, empty ADE settings are eligible."""
    if settings is not None and (
            getattr(settings, 'enabled', None) is not False or
            any(getattr(settings, field, None) for field in (
                'encryption_settings', 'disk_encryption_key', 'key_encryption_key'))):
        raise ValidationError(
            f'ADE is enabled or its state is unknown on attached disk {disk_id}. '
            'NVMe preparation and conversion are refused.')


def _check_ade_eligibility(compute_client, resource_group_name, vm_name, vm):
    """Verify VM-wide ADE absence; API failures and incomplete inventory deny NVMe."""
    vm_id = getattr(vm, 'id', None)
    if not isinstance(vm_id, str) or not vm_id:
        raise ValidationError('Cannot verify ADE eligibility without the source VM resource ID.')
    vm_parts = parse_resource_id(vm_id)
    if vm_parts.get('namespace', '').lower() != 'microsoft.compute' or \
            vm_parts.get('type', '').lower() != 'virtualmachines':
        raise ValidationError('Cannot verify ADE eligibility: invalid source VM resource ID.')
    try:
        extensions = compute_client.virtual_machine_extensions.list(resource_group_name, vm_name)
        if hasattr(extensions, 'value'):
            extensions = extensions.value
        if extensions is None:
            raise ValidationError('Cannot verify ADE eligibility: VM extension inventory is unknown.')
        extensions = list(extensions)
    except AzureError as e:
        raise ValidationError(f'Cannot verify ADE extension inventory for VM {vm_name}: {e}') from e
    except TypeError as e:
        raise ValidationError('Cannot verify ADE eligibility: invalid VM extension inventory.') from e
    for extension in extensions:
        publisher = getattr(extension, 'publisher', None)
        handler = getattr(extension, 'type_properties_type', None)
        if not isinstance(publisher, str) or not isinstance(handler, str) or not publisher or not handler:
            raise ValidationError('Cannot verify ADE eligibility: incomplete VM extension metadata.')
        if publisher.lower() == 'microsoft.azure.security' and handler.lower() in (
                'azurediskencryption', 'azurediskencryptionforlinux'):
            raise ValidationError(
                f'ADE extension {extension.name} is present on VM {vm_name}. NVMe is unsupported '
                'with ADE. Unlocking a disk or removing the extension does not decrypt the disks.')

    data_disks = vm.storage_profile.data_disks
    if not isinstance(data_disks, list):
        raise ValidationError('Cannot verify ADE eligibility: attached data-disk inventory is unknown.')
    disks = [vm.storage_profile.os_disk, *data_disks]
    verified = []
    seen = set()
    for attached in disks:
        managed = getattr(attached, 'managed_disk', None)
        disk_id = getattr(managed, 'id', None)
        if not isinstance(disk_id, str) or not disk_id:
            raise ValidationError('Cannot verify ADE eligibility for an unmanaged or unidentified attached disk.')
        parts = parse_resource_id(disk_id)
        if parts.get('namespace', '').lower() != 'microsoft.compute' or \
                parts.get('type', '').lower() != 'disks' or \
                parts.get('subscription', '').lower() != vm_parts.get('subscription', '').lower() or \
                not parts.get('resource_group') or not parts.get('name'):
            raise ValidationError(f'Cannot verify ADE eligibility: invalid attached disk ID {disk_id}.')
        if disk_id.lower() in seen:
            raise ValidationError('Cannot verify ADE eligibility: duplicate attached disk identity.')
        seen.add(disk_id.lower())
        _assert_no_ade_settings(getattr(attached, 'encryption_settings', None), disk_id)
        try:
            disk = compute_client.disks.get(parts['resource_group'], parts['name'])
        except AzureError as e:
            raise ValidationError(f'Cannot verify ADE on attached disk {disk_id}: {e}') from e
        returned_id = getattr(disk, 'id', None)
        if not isinstance(returned_id, str) or returned_id.lower() != disk_id.lower():
            raise ValidationError(f'Cannot verify ADE eligibility: disk response identity mismatch for {disk_id}.')
        _assert_no_ade_settings(getattr(disk, 'encryption_settings_collection', None), disk_id)
        verified.append({'id': disk_id, 'adeEnabled': False})
    return {
        'schemaVersion': 1,
        'sourceVmId': vm_id,
        'checkedAt': datetime.now(timezone.utc).isoformat(),
        'osDisk': verified[0],
        'dataDisks': verified[1:],
        'dataDiskCount': len(data_disks),
    }


def _check_vm_power_state(compute_client, resource_group_name, vm_name, fix_os, require_running=False):
    """Verify the VM is running (required for OS checks). Returns True if running."""
    power_state = _get_vm_power_state(compute_client, resource_group_name, vm_name)
    if power_state != 'PowerState/running':
        if fix_os or require_running:
            raise ValidationError(
                f'VM {vm_name} is not running (state: {power_state}). '
                'The VM must be running to check or fix OS readiness. '
                'Start the VM before requesting guest checks or repairs.')
        _status(f'       VM is not running (state: {power_state}). OS checks will be skipped.')
        return False
    return True


def _get_vm_power_state(compute_client, resource_group_name, vm_name):
    """Read an explicit power-state code; missing status is unknown, not deallocated."""
    vm_status = compute_client.virtual_machines.instance_view(resource_group_name, vm_name)
    power_state = None
    for status in (vm_status.statuses or []):
        if status.code.startswith('PowerState/'):
            power_state = status.code
            break

    return power_state


def _check_vm_generation(compute_client, vm):
    """Verify the VM is running a Gen2 image."""
    disk_rg = vm.storage_profile.os_disk.managed_disk.id.split('/')[4]
    os_disk = compute_client.disks.get(disk_rg, vm.storage_profile.os_disk.name)
    if os_disk.hyper_v_generation != 'V2':
        raise ValidationError(
            f'VM requires an explicit Generation 2 OS disk; reported generation is '
            f'{os_disk.hyper_v_generation or "unknown"}. '
            'NVMe controllers are only supported on Generation 2 images.')
    logger.info('VM is running a Generation 2 image.')


def _get_current_controller(vm):
    """Return the current controller type label (SCSI or NVMe)."""
    current = vm.storage_profile.disk_controller_type
    if not current or current == 'SCSI':
        return 'SCSI'
    return str(current)


def _resolve_controller_type(vm, requested_type):
    """Resolve the target controller type.

    If requested_type is None, auto-toggle to the opposite.
    If already on the requested (or auto-detected) type, return None to signal no-op.
    """
    current = _get_current_controller(vm)

    if requested_type is None:
        # Auto-toggle
        target = 'NVMe' if current == 'SCSI' else 'SCSI'
    else:
        target = requested_type

    if current == target:
        logger.info('VM is already running %s. No conversion needed.', current)
        return None

    logger.info('Current controller: %s -> Target: %s', current, target)
    return target


def _resolve_vm_size(compute_client, vm, requested_size, new_controller_type,
                     ignore_sku_check, vm_skus=None):
    """Resolve the target VM size.

    If requested_size is provided, return it as-is.
    If not, check whether the current VM size supports the target controller type.
    If it does, reuse the current size. If not, raise an error asking the user to specify --vm-size.
    """
    current_size = vm.hardware_profile.vm_size

    if requested_size:
        return requested_size

    if ignore_sku_check:
        logger.warning('No --vm-size specified and SKU check is skipped. Using current size: %s', current_size)
        return current_size

    # Check if current size supports the target controller
    if vm_skus is None:
        vm_skus = _get_vm_skus(compute_client, vm.location)
    current_sku = next((s for s in vm_skus if s.name == current_size), None)

    if not current_sku:
        raise InvalidArgumentValueError(
            f'Current VM size {current_size} not found in SKU list for location {vm.location}. '
            'Please specify --vm-size explicitly.')

    supported_controllers = None
    for cap in (current_sku.capabilities or []):
        if cap.name == 'DiskControllerTypes':
            supported_controllers = cap.value
            break

    if supported_controllers is None:
        # DiskControllerTypes absent = SCSI-only SKU
        if new_controller_type == 'NVMe':
            raise InvalidArgumentValueError(
                f'Current VM size {current_size} does not support NVMe '
                '(no DiskControllerTypes capability in SKU API — this means SCSI only). '
                'You must specify --vm-size with an NVMe-capable SKU (e.g. Standard_E4bds_v5, Standard_D2s_v6).')
        _status(f'       Current VM size {current_size} is SCSI-only. Keeping same size.')
        return current_size

    if new_controller_type == 'NVMe' and 'NVMe' not in supported_controllers:
        raise InvalidArgumentValueError(
            f'Current VM size {current_size} does not support NVMe. '
            'You must specify --vm-size with an NVMe-capable SKU (e.g. Standard_E4bds_v5).')

    if new_controller_type == 'SCSI' and 'SCSI' not in supported_controllers:
        raise InvalidArgumentValueError(
            f'Current VM size {current_size} does not support SCSI. '
            'You must specify --vm-size with a SCSI-capable SKU.')

    logger.info('Current VM size %s supports %s. Keeping same size.', current_size, new_controller_type)
    return current_size


def _check_windows_version(vm):
    """Check that Windows version is 2019 or higher."""
    from azext_nvme_conversion._windows_checks import check_windows_version
    check_windows_version(vm)


def _validate_sku(compute_client, vm, vm_size, new_controller_type, os_type,
                  original_vm_size, vm_skus=None):
    """Validate target SKU exists, is available in the VM's zone(s), and supports the controller."""
    logger.info('Validating SKU %s...', vm_size)

    if vm_skus is None:
        vm_skus = _get_vm_skus(compute_client, vm.location)
    target_sku = next((s for s in vm_skus if s.name == vm_size), None)

    if not target_sku:
        raise InvalidArgumentValueError(f'VM SKU {vm_size} does not exist. Check your input.')

    if vm_size.lower() != original_vm_size.lower():
        for restriction in (target_sku.restrictions or []):
            info = restriction.restriction_info
            locations = (info.locations if info else None) or restriction.values or []
            if locations and vm.location.lower() not in [location.lower() for location in locations]:
                continue
            zones = (info.zones if info else None) or []
            if restriction.type == 'Location' or (
                    restriction.type == 'Zone' and vm.zones and (
                        not zones or set(vm.zones).intersection(zones))):
                raise InvalidArgumentValueError(
                    f'VM SKU {vm_size} is not available for resizing in {vm.location} '
                    f'(VM zones: {",".join(vm.zones or []) or "none"}): '
                    f'{restriction.type} restriction ({restriction.reason_code}).')

    # Zone availability — must be available in every zone the VM is pinned to
    if vm.zones:
        sku_zones = set()
        for loc_info in (target_sku.location_info or []):
            if (loc_info.location or '').lower() == vm.location.lower():
                sku_zones.update(loc_info.zones or [])
        missing = [z for z in vm.zones if z not in sku_zones]
        if missing:
            raise InvalidArgumentValueError(
                f'VM SKU {vm_size} is not available in zone(s) {",".join(missing)} '
                f'(VM zones: {",".join(vm.zones)}).')
        logger.info('SKU %s is available in zone(s) %s.', vm_size, ','.join(vm.zones))

    # Resource disk compatibility (Windows only)
    if os_type == 'Windows':
        def _has_resource_disk(sku):
            for cap in (sku.capabilities or []):
                if cap.name == 'MaxResourceVolumeMB' and cap.value == '0':
                    return False
            return True

        original_sku = next((s for s in vm_skus if s.name == original_vm_size), None)
        if original_sku:
            orig_has = _has_resource_disk(original_sku)
            new_has = _has_resource_disk(target_sku)
            if orig_has != new_has:
                raise ValidationError(
                    f'Mismatch in resource disk support between original VM size '
                    f'({original_vm_size}) and new VM size ({vm_size}).')

    # Controller support
    supported_controllers = None
    for cap in (target_sku.capabilities or []):
        if cap.name == 'DiskControllerTypes':
            supported_controllers = cap.value
            break

    if supported_controllers is None:
        # DiskControllerTypes absent in SKU API = SCSI-only
        if new_controller_type == 'NVMe':
            raise InvalidArgumentValueError(
                f'VM SKU {vm_size} does not support NVMe '
                '(no DiskControllerTypes capability — SCSI only). '
                'Use an NVMe-capable SKU (e.g. Standard_E4bds_v5, Standard_D2s_v6).')
        _status(f'       SKU {vm_size} is SCSI-only (no DiskControllerTypes). OK for SCSI target.')
    elif new_controller_type == 'NVMe' and 'NVMe' not in supported_controllers:
        raise InvalidArgumentValueError(f'VM SKU {vm_size} does not support NVMe.')
    elif new_controller_type == 'SCSI' and 'SCSI' not in supported_controllers:
        raise InvalidArgumentValueError(f'VM SKU {vm_size} does not support SCSI.')
    else:
        logger.info('SKU %s supports %s.', vm_size, new_controller_type)


def _prepare_os(compute_client, resource_group_name, vm_name, os_type,
                new_controller_type, fix_os, dry_run):
    """Run OS readiness checks and optionally fix issues.

    When fix_os=False and dry_run=False this is a read-only check
    (used by both `convert` and `check` commands).
    """
    if new_controller_type != 'NVMe':
        if fix_os or dry_run:
            logger.info('No OS preparation required for SCSI.')
        return None

    if os_type == 'Windows':
        from azext_nvme_conversion._windows_checks import prepare_windows
        return prepare_windows(compute_client, resource_group_name, vm_name, fix_os, dry_run=dry_run)
    from azext_nvme_conversion._linux_checks import prepare_linux
    return prepare_linux(compute_client, resource_group_name, vm_name, fix_os, dry_run)


def _check_os_readiness(compute_client, resource_group_name, vm_name, os_type, new_controller_type):
    """Check OS readiness without fixing (thin wrapper around _prepare_os)."""
    _prepare_os(compute_client, resource_group_name, vm_name, os_type,
                new_controller_type, fix_os=False, dry_run=False)


def _stop_vm(compute_client, resource_group_name, vm_name):
    """Deallocate the VM."""
    poller = compute_client.virtual_machines.begin_deallocate(resource_group_name, vm_name)
    poller.result()
    logger.info('VM %s deallocated.', vm_name)

    # Verify deallocated
    vm_status = compute_client.virtual_machines.instance_view(resource_group_name, vm_name)
    for status in vm_status.statuses:
        if status.code == 'PowerState/deallocated':
            return
    raise ValidationError(f'VM {vm_name} is not deallocated after stop. Check the VM status.')


def _update_disk_capabilities(compute_client, vm, new_controller_type):
    """Update the OS disk supportedCapabilities to allow the new controller type."""
    from azure.mgmt.compute.models import DiskUpdate, SupportedCapabilities

    disk_rg = vm.storage_profile.os_disk.managed_disk.id.split('/')[4]
    disk_name = vm.storage_profile.os_disk.name

    if new_controller_type == 'NVMe':
        controller_types = 'SCSI, NVMe'
    else:
        controller_types = 'SCSI'

    disk_update = DiskUpdate(
        supported_capabilities=SupportedCapabilities(
            disk_controller_types=controller_types
        )
    )

    poller = compute_client.disks.begin_update(disk_rg, disk_name, disk_update)
    poller.result()
    logger.info('OS disk %s updated with controller types: %s', disk_name, controller_types)


def _update_vm(compute_client, resource_group_name, vm, vm_size, new_controller_type):
    """Update VM size and disk controller type."""
    vm.hardware_profile.vm_size = vm_size
    vm.storage_profile.disk_controller_type = new_controller_type

    poller = compute_client.virtual_machines.begin_create_or_update(resource_group_name, vm.name, vm)
    result = poller.result()
    logger.info('VM %s updated to size %s with controller %s.', vm.name, vm_size, new_controller_type)
    return result


def _start_vm(compute_client, resource_group_name, vm_name):
    """Start the VM."""
    poller = compute_client.virtual_machines.begin_start(resource_group_name, vm_name)
    poller.result()
    logger.info('VM %s started.', vm_name)


def _start_vm_no_wait(compute_client, resource_group_name, vm_name):
    """Start the VM without waiting for completion."""
    compute_client.virtual_machines.begin_start(resource_group_name, vm_name)
    logger.info('VM %s start initiated (not waiting for completion).', vm_name)


def _verify_after_conversion(compute_client, resource_group_name, vm_name, os_type, fix_os):
    from azext_nvme_conversion._guest_checks import wait_guest_ready
    if os_type == 'Windows':
        from azext_nvme_conversion._windows_checks import verify_windows_nvme_boot
        verify_boot = verify_windows_nvme_boot
    else:
        from azext_nvme_conversion._linux_checks import verify_linux_nvme_boot
        verify_boot = verify_linux_nvme_boot

    wait_guest_ready(compute_client, resource_group_name, vm_name, os_type)
    if fix_os or os_type == 'Linux':
        _prepare_os(compute_client, resource_group_name, vm_name, os_type, 'NVMe', fix_os, False)
    verify_boot(compute_client, resource_group_name, vm_name)
    if fix_os and os_type == 'Windows':
        logger.info('Restarting Windows to verify NVMe parameter persistence.')
        compute_client.virtual_machines.begin_restart(resource_group_name, vm_name).result()
        wait_guest_ready(compute_client, resource_group_name, vm_name, os_type)
        verify_boot(compute_client, resource_group_name, vm_name)
