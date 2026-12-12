# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from azure.cli.testsdk import ScenarioTest


class NvmeConversionCheckTest(ScenarioTest):
    """Scenario tests for nvme-conversion check command."""

    @unittest.skip('Requires live Azure resources')
    def test_nvme_conversion_check(self):
        self.cmd('nvme-conversion check '
                 '--resource-group {rg} '
                 '--vm-name {vm} '
                 '--vm-size Standard_E4bds_v5',
                 checks=[
                     self.check('overallStatus', 'passed'),
                     self.check('vm', '{vm}'),
                 ])


class NvmeConversionConvertTest(ScenarioTest):
    """Scenario tests for nvme-conversion convert command."""

    @unittest.skip('Requires live Azure resources')
    def test_nvme_conversion_convert_scsi_to_nvme(self):
        self.cmd('nvme-conversion convert '
                 '--resource-group {rg} '
                 '--vm-name {vm} '
                 '--vm-size Standard_E4bds_v5 '
                 '--start-vm '
                 '--yes',
                 checks=[
                     self.check('status', 'succeeded'),
                     self.check('controllerType', 'NVMe'),
                 ])


class NvmeConversionUnitTests(unittest.TestCase):
    """Unit tests for internal helper functions."""

    def test_detect_os_type_windows(self):
        from azext_nvme_conversion.custom import _detect_os_type
        vm = MagicMock()
        vm.storage_profile.os_disk.os_type = 'Windows'
        self.assertEqual(_detect_os_type(vm), 'Windows')

    def test_detect_os_type_linux(self):
        from azext_nvme_conversion.custom import _detect_os_type
        vm = MagicMock()
        vm.storage_profile.os_disk.os_type = 'Linux'
        self.assertEqual(_detect_os_type(vm), 'Linux')

    def test_detect_os_type_none_defaults_linux(self):
        from azext_nvme_conversion.custom import _detect_os_type
        vm = MagicMock()
        vm.storage_profile.os_disk.os_type = None
        self.assertEqual(_detect_os_type(vm), 'Linux')

    def test_resolve_controller_scsi_to_nvme_auto(self):
        from azext_nvme_conversion.custom import _resolve_controller_type
        vm = MagicMock()
        vm.storage_profile.disk_controller_type = 'SCSI'
        self.assertEqual(_resolve_controller_type(vm, None), 'NVMe')

    def test_resolve_controller_nvme_to_scsi_auto(self):
        from azext_nvme_conversion.custom import _resolve_controller_type
        vm = MagicMock()
        vm.storage_profile.disk_controller_type = 'NVMe'
        self.assertEqual(_resolve_controller_type(vm, None), 'SCSI')

    def test_resolve_controller_already_on_target_returns_none(self):
        from azext_nvme_conversion.custom import _resolve_controller_type
        vm = MagicMock()
        vm.storage_profile.disk_controller_type = 'NVMe'
        self.assertIsNone(_resolve_controller_type(vm, 'NVMe'))

    def test_resolve_controller_null_treated_as_scsi(self):
        from azext_nvme_conversion.custom import _resolve_controller_type
        vm = MagicMock()
        vm.storage_profile.disk_controller_type = None
        # None is treated as SCSI, auto-toggle should pick NVMe
        self.assertEqual(_resolve_controller_type(vm, None), 'NVMe')

    def test_resolve_controller_null_explicit_scsi_returns_none(self):
        from azext_nvme_conversion.custom import _resolve_controller_type
        vm = MagicMock()
        vm.storage_profile.disk_controller_type = None
        # None is SCSI, requesting SCSI should be no-op
        self.assertIsNone(_resolve_controller_type(vm, 'SCSI'))

    def test_get_current_controller_scsi(self):
        from azext_nvme_conversion.custom import _get_current_controller
        vm = MagicMock()
        vm.storage_profile.disk_controller_type = 'SCSI'
        self.assertEqual(_get_current_controller(vm), 'SCSI')

    def test_get_current_controller_none_is_scsi(self):
        from azext_nvme_conversion.custom import _get_current_controller
        vm = MagicMock()
        vm.storage_profile.disk_controller_type = None
        self.assertEqual(_get_current_controller(vm), 'SCSI')

    def test_check_windows_version_ok(self):
        from azext_nvme_conversion.custom import _check_windows_version
        vm = MagicMock()
        vm.storage_profile.image_reference.publisher = 'MicrosoftWindowsServer'
        vm.storage_profile.image_reference.sku = '2022-datacenter-g2'
        # Should not raise
        _check_windows_version(vm)

    def test_check_windows_version_too_old(self):
        from azext_nvme_conversion.custom import _check_windows_version
        from azure.cli.core.azclierror import ValidationError
        vm = MagicMock()
        vm.storage_profile.image_reference.publisher = 'MicrosoftWindowsServer'
        vm.storage_profile.image_reference.sku = '2016-Datacenter'
        with self.assertRaises(ValidationError):
            _check_windows_version(vm)

    def test_check_vm_generation_v1_blocked(self):
        from azext_nvme_conversion.custom import _check_vm_generation
        from azure.cli.core.azclierror import ValidationError
        compute_client = MagicMock()
        vm = MagicMock()
        vm.storage_profile.os_disk.managed_disk.id = '/subscriptions/sub/resourceGroups/rg/providers/Microsoft.Compute/disks/osdisk'
        vm.storage_profile.os_disk.name = 'osdisk'
        disk = MagicMock()
        disk.hyper_v_generation = 'V1'
        compute_client.disks.get.return_value = disk
        with self.assertRaises(ValidationError):
            _check_vm_generation(compute_client, vm)

    def test_check_vm_generation_v2_passes(self):
        from azext_nvme_conversion.custom import _check_vm_generation
        compute_client = MagicMock()
        vm = MagicMock()
        vm.storage_profile.os_disk.managed_disk.id = '/subscriptions/sub/resourceGroups/rg/providers/Microsoft.Compute/disks/osdisk'
        vm.storage_profile.os_disk.name = 'osdisk'
        disk = MagicMock()
        disk.hyper_v_generation = 'V2'
        compute_client.disks.get.return_value = disk
        # Should not raise
        _check_vm_generation(compute_client, vm)

    def test_check_vm_generation_requires_explicit_v2(self):
        from azext_nvme_conversion.custom import _check_vm_generation
        from azure.cli.core.azclierror import ValidationError
        for generation in (None, '', 'V3'):
            with self.subTest(generation=generation):
                vm = _make_vm()
                client = _make_compute_client(vm, generation=generation)
                with self.assertRaisesRegex(ValidationError, 'Generation 2'):
                    _check_vm_generation(client, vm)

    def test_linux_script_not_empty(self):
        from azext_nvme_conversion._linux_script import get_linux_check_script
        script = get_linux_check_script()
        self.assertIn('#!/bin/bash', script)
        self.assertIn('check_nvme_driver', script)
        self.assertIn('check_nvme_timeout', script)
        self.assertIn('check_fstab', script)

    def test_linux_script_has_azure_vm_utils_check(self):
        from azext_nvme_conversion._linux_script import get_linux_check_script
        script = get_linux_check_script()
        self.assertIn('check_azure_vm_utils', script)
        self.assertIn('azure-nvme-id', script)
        self.assertIn('80-azure-disk.rules', script)


class WindowsChecksUnitTests(unittest.TestCase):
    """Unit tests for Windows OS checks."""

    def test_prepare_windows_check_passes(self):
        from azext_nvme_conversion._windows_checks import prepare_windows
        compute_client = MagicMock()
        output_value = MagicMock()
        output_value.message = _windows_success_message()
        result = MagicMock()
        result.value = [output_value]
        poller = MagicMock()
        poller.result.return_value = result
        compute_client.virtual_machines.begin_run_command.return_value = poller
        # Should not raise
        prepare_windows(compute_client, 'rg', 'vm', fix_os=False)

    def test_prepare_windows_check_fails_start_error(self):
        from azext_nvme_conversion._windows_checks import prepare_windows
        from azure.cli.core.azclierror import ValidationError
        compute_client = MagicMock()
        output_value = MagicMock()
        output_value.message = 'Start:ERROR\nStartOverride:OK\n'
        result = MagicMock()
        result.value = [output_value]
        poller = MagicMock()
        poller.result.return_value = result
        compute_client.virtual_machines.begin_run_command.return_value = poller
        with self.assertRaises(ValidationError):
            prepare_windows(compute_client, 'rg', 'vm', fix_os=False)

    def test_prepare_windows_check_fails_startoverride_error(self):
        from azext_nvme_conversion._windows_checks import prepare_windows
        from azure.cli.core.azclierror import ValidationError
        compute_client = MagicMock()
        output_value = MagicMock()
        output_value.message = 'Start:OK\nStartOverride:ERROR\n'
        result = MagicMock()
        result.value = [output_value]
        poller = MagicMock()
        poller.result.return_value = result
        compute_client.virtual_machines.begin_run_command.return_value = poller
        with self.assertRaises(ValidationError):
            prepare_windows(compute_client, 'rg', 'vm', fix_os=False)

    def test_prepare_windows_fix_calls_run_command(self):
        from azext_nvme_conversion._windows_checks import prepare_windows
        compute_client = MagicMock()
        poller = MagicMock()
        poller.result.return_value.value = [MagicMock(message=_windows_success_message(fix_os=True))]
        compute_client.virtual_machines.begin_run_command.return_value = poller
        prepare_windows(compute_client, 'rg', 'vm', fix_os=True)
        compute_client.virtual_machines.begin_run_command.assert_called_once()
        call_args = compute_client.virtual_machines.begin_run_command.call_args
        self.assertEqual(call_args[0][0], 'rg')
        self.assertEqual(call_args[0][1], 'vm')

    def test_check_windows_version_2012_r2_blocked(self):
        from azext_nvme_conversion._windows_checks import check_windows_version
        from azure.cli.core.azclierror import ValidationError
        vm = MagicMock()
        vm.storage_profile.image_reference.publisher = 'MicrosoftWindowsServer'
        vm.storage_profile.image_reference.sku = '2012-R2-Datacenter'
        with self.assertRaises(ValidationError):
            check_windows_version(vm)

    def test_check_windows_version_no_year_skips(self):
        from azext_nvme_conversion._windows_checks import check_windows_version
        vm = MagicMock()
        vm.storage_profile.image_reference.publisher = 'MicrosoftWindowsServer'
        vm.storage_profile.image_reference.sku = 'datacenter-core-smalldisk'
        # No 4-digit year in SKU — should not raise
        check_windows_version(vm)

    def test_check_windows_version_non_microsoft_publisher_skips(self):
        from azext_nvme_conversion._windows_checks import check_windows_version
        vm = MagicMock()
        vm.storage_profile.image_reference.publisher = 'SomeOtherPublisher'
        # Should not raise — non-Microsoft publishers are not checked
        check_windows_version(vm)


class LinuxChecksUnitTests(unittest.TestCase):
    """Unit tests for Linux OS checks."""

    def test_prepare_linux_check_passes(self):
        from azext_nvme_conversion._linux_checks import prepare_linux
        compute_client = MagicMock()
        output_value = MagicMock()
        output_value.message = '[INFO] NVMe driver found\n[INFO] io_timeout set\nNVME_PREPARATION_RESULT:READY\n'
        result = MagicMock()
        result.value = [output_value]
        poller = MagicMock()
        poller.result.return_value = result
        compute_client.virtual_machines.begin_run_command.return_value = poller
        # Should not raise
        prepare_linux(compute_client, 'rg', 'vm', fix_os=False, dry_run=False)

    def test_prepare_linux_check_fails_with_errors(self):
        from azext_nvme_conversion._linux_checks import prepare_linux
        from azure.cli.core.azclierror import ValidationError
        compute_client = MagicMock()
        output_value = MagicMock()
        output_value.message = '[ERROR] NVMe driver not found in initrd/initramfs.\n'
        result = MagicMock()
        result.value = [output_value]
        poller = MagicMock()
        poller.result.return_value = result
        compute_client.virtual_machines.begin_run_command.return_value = poller
        with self.assertRaises(ValidationError):
            prepare_linux(compute_client, 'rg', 'vm', fix_os=False, dry_run=False)

    def test_prepare_linux_fix_rejects_remaining_errors(self):
        from azext_nvme_conversion._linux_checks import prepare_linux
        from azure.cli.core.azclierror import ValidationError
        compute_client = MagicMock()
        output_value = MagicMock()
        output_value.message = '[ERROR] NVMe driver not found\nNVME_PREPARATION_RESULT:READY\n'
        result = MagicMock()
        result.value = [output_value]
        poller = MagicMock()
        poller.result.return_value = result
        compute_client.virtual_machines.begin_run_command.return_value = poller
        with self.assertRaises(ValidationError):
            prepare_linux(compute_client, 'rg', 'vm', fix_os=True, dry_run=False)

    def test_prepare_linux_dryrun_reports_planned_repairs_but_rejects_errors(self):
        from azext_nvme_conversion._linux_checks import prepare_linux
        compute_client = MagicMock()
        output_value = MagicMock()
        output_value.message = '[DRYRUN] Would replace a deprecated fstab path\nNVME_PREPARATION_RESULT:DRYRUN\n'
        result = MagicMock()
        result.value = [output_value]
        poller = MagicMock()
        poller.result.return_value = result
        compute_client.virtual_machines.begin_run_command.return_value = poller
        prepare_linux(compute_client, 'rg', 'vm', fix_os=False, dry_run=True)
        from azure.cli.core.azclierror import ValidationError
        output_value.message += '[ERROR] Cannot inspect fstab\n'
        with self.assertRaisesRegex(ValidationError, 'Cannot inspect fstab'):
            prepare_linux(compute_client, 'rg', 'vm', fix_os=False, dry_run=True)

    def test_prepare_linux_passes_requested_modes_and_bounded_guest_timeout(self):
        from azext_nvme_conversion._linux_checks import prepare_linux
        for fix, dry_run, arguments in (
                (False, False, []), (True, False, ['-fix']),
                (False, True, ['-dryrun']), (True, True, ['-fix', '-dryrun'])):
            with self.subTest(fix=fix, dry_run=dry_run):
                client = MagicMock()
                poller = client.virtual_machines.begin_run_command.return_value
                marker = 'DRYRUN' if dry_run else 'READY'
                poller.result.return_value.value = [
                    SimpleNamespace(message='NVME_PREPARATION_RESULT:' + marker)]
                prepare_linux(client, 'rg', 'vm', fix_os=fix, dry_run=dry_run)
                run_input = client.virtual_machines.begin_run_command.call_args.args[2]
                expected = [{'name': f'arg{i}', 'value': value} for i, value in enumerate(arguments)]
                self.assertEqual(run_input.parameters, expected or None)
                poller.result.assert_called_once_with(timeout=600)


class ValidatorUnitTests(unittest.TestCase):
    """Unit tests for parameter validators."""

    def test_validate_vm_size_valid(self):
        from azext_nvme_conversion._validators import validate_vm_size
        ns = MagicMock()
        ns.vm_size = 'Standard_E4bds_v5'
        validate_vm_size(ns)

    def test_validate_vm_size_invalid(self):
        from azext_nvme_conversion._validators import validate_vm_size
        from azure.cli.core.azclierror import InvalidArgumentValueError
        ns = MagicMock()
        ns.vm_size = 'InvalidSize'
        with self.assertRaises(InvalidArgumentValueError):
            validate_vm_size(ns)

    def test_validate_vm_size_none_skips(self):
        from azext_nvme_conversion._validators import validate_vm_size
        ns = MagicMock()
        ns.vm_size = None
        validate_vm_size(ns)

    def test_validate_sleep_seconds_valid(self):
        from azext_nvme_conversion._validators import validate_sleep_seconds
        ns = MagicMock()
        ns.sleep_seconds = 15
        validate_sleep_seconds(ns)

    def test_validate_sleep_seconds_negative(self):
        from azext_nvme_conversion._validators import validate_sleep_seconds
        from azure.cli.core.azclierror import InvalidArgumentValueError
        ns = MagicMock()
        ns.sleep_seconds = -1
        with self.assertRaises(InvalidArgumentValueError):
            validate_sleep_seconds(ns)

    def test_validate_sleep_seconds_too_large(self):
        from azext_nvme_conversion._validators import validate_sleep_seconds
        from azure.cli.core.azclierror import InvalidArgumentValueError
        ns = MagicMock()
        ns.sleep_seconds = 9999
        with self.assertRaises(InvalidArgumentValueError):
            validate_sleep_seconds(ns)


# ---------------------------------------------------------------------------
# Helpers for mocked end-to-end tests
# ---------------------------------------------------------------------------

def _windows_success_message(fix_os=False, runtime=False, dry_run=False):
    lines = [
        'stornvme:DriverFile:OK',
        'stornvme:Start:OK', 'stornvme:StartOverride:OK',
        'vpci:Start:OK', 'vpci:StartOverride:OK', 'pci:Start:OK',
        'stornvme:IoTimeoutValue:OK', 'stornvme:BusType:OK',
        'stornvme:StorageSupportedFeatures:OK', 'stornvme:PnpInterface5:OK',
    ]
    if fix_os and not dry_run:
        lines.append('SYSTEM:RegistryFlush:OK')
    if runtime:
        lines.append('OSDisk:BusType:NVMe')
    lines.append('NVME_WINDOWS_PREPARATION_RESULT:' + ('DRYRUN' if dry_run else 'READY'))
    return '\n'.join(lines) + '\n'


def _linux_boot_success_message():
    return ('OSDisk:Controller:NVMe\nnvme_core:io_timeout:240\nKernelCmdline:io_timeout:240\n'
            'NVME_LINUX_BOOT_RESULT:READY\n')


def _make_vm(os_type='Linux', controller='SCSI', size='Standard_E4bds_v5',
             generation='V2', publisher=None, sku=None, zones=None):
    """Create a MagicMock VM with realistic attributes."""
    vm = MagicMock()
    vm.name = 'testvm'
    vm.id = '/subscriptions/sub1/resourceGroups/rg1/providers/Microsoft.Compute/virtualMachines/testvm'
    vm.location = 'eastus'
    vm.hardware_profile.vm_size = size
    vm.storage_profile.os_disk.os_type = os_type
    vm.storage_profile.os_disk.name = 'osdisk1'
    vm.storage_profile.os_disk.managed_disk.id = (
        '/subscriptions/sub1/resourceGroups/rg1/providers/Microsoft.Compute/disks/osdisk1'
    )
    vm.storage_profile.data_disks = []
    vm.storage_profile.os_disk.encryption_settings = None
    vm.storage_profile.disk_controller_type = controller
    vm.storage_profile.image_reference.publisher = publisher or (
        'MicrosoftWindowsServer' if os_type == 'Windows' else 'Canonical'
    )
    vm.storage_profile.image_reference.sku = sku or (
        '2022-datacenter-g2' if os_type == 'Windows' else '22_04-lts-gen2'
    )
    vm.zones = zones
    vm.security_profile = MagicMock()
    return vm


def _make_compute_client(vm, generation='V2', controller_types='SCSI, NVMe'):
    """Create a MagicMock compute client wired up for the given VM."""
    client = MagicMock()
    client.virtual_machines.get.return_value = vm

    # Instance view — running
    instance_view = MagicMock()
    running_status = MagicMock()
    running_status.code = 'PowerState/running'
    instance_view.statuses = [running_status]
    client.virtual_machines.instance_view.return_value = instance_view

    # Disk — generation
    disk = MagicMock()
    disk.hyper_v_generation = generation
    disk.id = vm.storage_profile.os_disk.managed_disk.id
    disk.encryption_settings_collection = None
    client.disks.get.return_value = disk

    client.virtual_machine_extensions.list.return_value = []

    # SKU list
    sku_cap_resource = MagicMock()
    sku_cap_resource.name = 'MaxResourceVolumeMB'
    sku_cap_resource.value = '150528'
    sku = MagicMock()
    sku.name = vm.hardware_profile.vm_size
    sku.resource_type = 'virtualMachines'
    if controller_types is not None:
        sku_cap_controller = MagicMock()
        sku_cap_controller.name = 'DiskControllerTypes'
        sku_cap_controller.value = controller_types
        sku.capabilities = [sku_cap_controller, sku_cap_resource]
    else:
        # Simulate SKUs with no DiskControllerTypes (older SCSI-only SKUs)
        sku.capabilities = [sku_cap_resource]
    sku.location_info = []
    sku.restrictions = []
    client.resource_skus.list.return_value = [sku]

    # Pollers
    for method in ['begin_deallocate', 'begin_start', 'begin_create_or_update', 'begin_run_command']:
        poller = MagicMock()
        poller.result.return_value = MagicMock(status_code='OK', status='Succeeded', value=[])
        getattr(client.virtual_machines, method).return_value = poller

    disk_poller = MagicMock()
    disk_poller.result.return_value = MagicMock()
    client.disks.begin_update.return_value = disk_poller

    # Deallocated status after stop
    dealloc_view = MagicMock()
    dealloc_status = MagicMock()
    dealloc_status.code = 'PowerState/deallocated'
    dealloc_view.statuses = [dealloc_status]
    # By default, return deallocated (works for ignore_os_check=True where
    # instance_view is only called post-stop). Tests that need the pre-check
    # running state should override instance_view.side_effect.
    client.virtual_machines.instance_view.return_value = dealloc_view

    return client


class ResolveVmSizeTests(unittest.TestCase):
    """Tests for _resolve_vm_size logic."""

    def test_explicit_size_returned_as_is(self):
        from azext_nvme_conversion.custom import _resolve_vm_size
        vm = _make_vm()
        client = _make_compute_client(vm)
        result = _resolve_vm_size(client, vm, 'Standard_D4s_v5', 'NVMe', False)
        self.assertEqual(result, 'Standard_D4s_v5')

    def test_none_size_uses_current_when_supported(self):
        from azext_nvme_conversion.custom import _resolve_vm_size
        vm = _make_vm(controller='SCSI', size='Standard_E4bds_v5')
        client = _make_compute_client(vm, controller_types='SCSI, NVMe')
        result = _resolve_vm_size(client, vm, None, 'NVMe', False)
        self.assertEqual(result, 'Standard_E4bds_v5')

    def test_none_size_errors_when_not_supported(self):
        from azext_nvme_conversion.custom import _resolve_vm_size
        from azure.cli.core.azclierror import InvalidArgumentValueError
        vm = _make_vm(controller='SCSI', size='Standard_D2s_v3')
        client = _make_compute_client(vm, controller_types='SCSI')
        with self.assertRaises(InvalidArgumentValueError):
            _resolve_vm_size(client, vm, None, 'NVMe', False)

    def test_none_size_absent_capability_blocks_nvme(self):
        """Missing DiskControllerTypes = SCSI-only → NVMe blocked."""
        from azext_nvme_conversion.custom import _resolve_vm_size
        from azure.cli.core.azclierror import InvalidArgumentValueError
        vm = _make_vm(controller='SCSI', size='Standard_D2s_v5')
        client = _make_compute_client(vm, controller_types=None)
        with self.assertRaises(InvalidArgumentValueError):
            _resolve_vm_size(client, vm, None, 'NVMe', False)

    def test_none_size_absent_capability_allows_scsi(self):
        """Missing DiskControllerTypes = SCSI-only → SCSI OK."""
        from azext_nvme_conversion.custom import _resolve_vm_size
        vm = _make_vm(controller='NVMe', size='Standard_D2s_v5')
        client = _make_compute_client(vm, controller_types=None)
        result = _resolve_vm_size(client, vm, None, 'SCSI', False)
        self.assertEqual(result, 'Standard_D2s_v5')

    def test_none_size_nvme_only_blocks_scsi(self):
        """v6 NVMe-only SKU → SCSI blocked."""
        from azext_nvme_conversion.custom import _resolve_vm_size
        from azure.cli.core.azclierror import InvalidArgumentValueError
        vm = _make_vm(controller='NVMe', size='Standard_D2s_v6')
        client = _make_compute_client(vm, controller_types='NVMe')
        with self.assertRaises(InvalidArgumentValueError):
            _resolve_vm_size(client, vm, None, 'SCSI', False)

    def test_none_size_with_ignore_sku_uses_current(self):
        from azext_nvme_conversion.custom import _resolve_vm_size
        vm = _make_vm(controller='SCSI', size='Standard_D2s_v3')
        client = _make_compute_client(vm)
        result = _resolve_vm_size(client, vm, None, 'NVMe', ignore_sku_check=True)
        self.assertEqual(result, 'Standard_D2s_v3')


class ConvertEndToEndTests(unittest.TestCase):
    """Mocked end-to-end tests for the convert command."""

    @patch('azext_nvme_conversion._client_factory.cf_compute')
    def _run_convert(self, mock_cf, vm=None, client=None, **kwargs):
        """Helper to run nvme_conversion_convert with mocked client."""
        from azext_nvme_conversion.custom import nvme_conversion_convert
        if vm is None:
            vm = _make_vm()
        if client is None:
            client = _make_compute_client(vm)
        mock_cf.return_value = client
        cmd = MagicMock()
        defaults = {
            'resource_group_name': 'rg1',
            'vm_name': 'testvm',
            'vm_size': None,
            'new_controller_type': None,
            'start_vm': False,
            'fix_os': False,
            'dry_run': False,
            'ignore_sku_check': True,
            'ignore_os_check': True,
            'ignore_windows_version_check': True,
            'sleep_seconds': 0,
            'no_wait': False,
            'yes': True,
        }
        defaults.update(kwargs)
        return nvme_conversion_convert(cmd, **defaults), client

    def test_convert_scsi_to_nvme_succeeds(self):
        vm = _make_vm(controller='SCSI')
        result, client = self._run_convert(vm=vm)
        self.assertEqual(result['status'], 'succeeded')
        self.assertEqual(result['controllerType'], 'NVMe')
        # VM mock returns deallocated, so shutdown is skipped
        client.virtual_machines.begin_deallocate.assert_not_called()
        client.disks.begin_update.assert_called_once()
        client.virtual_machines.begin_create_or_update.assert_called_once()

    def test_full_preflight_waits_for_each_update_and_preserves_vm_configuration(self):
        vm = _make_vm()
        vm.storage_profile.os_disk.managed_disk.id = (
            '/subscriptions/sub1/resourceGroups/disk-rg/providers/Microsoft.Compute/disks/osdisk1')
        vm.tags = {'keep': 'existing-tag'}
        identity = vm.identity
        network = vm.network_profile
        client = _make_compute_client(vm)
        original_sku = client.resource_skus.list.return_value[0]
        target_sku = SimpleNamespace(
            name='Standard_D2s_v6', resource_type='virtualMachines',
            capabilities=original_sku.capabilities, location_info=[], restrictions=[])
        client.resource_skus.list.return_value = [original_sku, target_sku]
        client.virtual_machines.instance_view.side_effect = [
            SimpleNamespace(statuses=[SimpleNamespace(code='PowerState/running')]),
            SimpleNamespace(statuses=[SimpleNamespace(code='PowerState/deallocated')]),
            SimpleNamespace(statuses=[SimpleNamespace(code='PowerState/running')],
                            vm_agent=SimpleNamespace(statuses=[SimpleNamespace(display_status='Ready')]))]
        client.virtual_machines.begin_run_command.return_value.result.side_effect = [
            SimpleNamespace(value=[SimpleNamespace(message=message)]) for message in (
                'NVME_PREPARATION_RESULT:READY', 'NVME_PREPARATION_RESULT:READY',
                _linux_boot_success_message())]
        flow = MagicMock()
        for name, operation in (
                ('power', client.virtual_machines.instance_view),
                ('guest', client.virtual_machines.begin_run_command),
                ('stop', client.virtual_machines.begin_deallocate),
                ('disk', client.disks.begin_update),
                ('vm', client.virtual_machines.begin_create_or_update),
                ('start', client.virtual_machines.begin_start)):
            flow.attach_mock(operation, name)

        result, _ = self._run_convert(
            vm=vm, client=client, vm_size=target_sku.name, start_vm=True,
            ignore_sku_check=False, ignore_os_check=False, ignore_windows_version_check=False)

        self.assertEqual(result['status'], 'succeeded')
        self.assertEqual([entry[0] for entry in flow.mock_calls], [
            'power', 'guest', 'guest().result', 'stop', 'stop().result', 'power',
            'disk', 'disk().result', 'vm', 'vm().result', 'start', 'start().result',
            'power', 'guest', 'guest().result', 'guest', 'guest().result'])
        client.resource_skus.list.assert_called_once_with(filter="location eq 'eastus'")
        client.virtual_machine_extensions.list.assert_called_once_with('rg1', 'testvm')
        disk_rg, disk_name, update = client.disks.begin_update.call_args.args
        self.assertEqual((disk_rg, disk_name), ('disk-rg', 'osdisk1'))
        self.assertEqual(update.as_dict(), {
            'supported_capabilities': {'disk_controller_types': 'SCSI, NVMe'}})
        client.virtual_machines.begin_create_or_update.assert_called_once_with('rg1', 'testvm', vm)
        self.assertEqual(vm.hardware_profile.vm_size, target_sku.name)
        self.assertEqual(vm.storage_profile.disk_controller_type, 'NVMe')
        self.assertEqual(vm.tags, {'keep': 'existing-tag'})
        self.assertIs(vm.identity, identity)
        self.assertIs(vm.network_profile, network)

    def test_convert_nvme_to_scsi_succeeds(self):
        vm = _make_vm(controller='NVMe')
        result, client = self._run_convert(vm=vm)
        self.assertEqual(result['status'], 'succeeded')
        self.assertEqual(result['controllerType'], 'SCSI')

    def test_convert_already_on_target_returns_no_change(self):
        vm = _make_vm(controller='NVMe')
        result, _ = self._run_convert(vm=vm, new_controller_type='NVMe')
        self.assertEqual(result['status'], 'no-change')

    def test_convert_with_start_vm(self):
        vm = _make_vm(controller='SCSI')
        result, client = self._run_convert(vm=vm, start_vm=True)
        self.assertEqual(result['vmStarted'], True)
        client.virtual_machines.begin_start.assert_called_once()

    def test_convert_without_start_vm(self):
        vm = _make_vm(controller='SCSI')
        result, client = self._run_convert(vm=vm, start_vm=False)
        self.assertEqual(result['vmStarted'], False)
        client.virtual_machines.begin_start.assert_not_called()

    def test_convert_no_wait_skips_start_wait(self):
        vm = _make_vm(controller='SCSI')
        result, client = self._run_convert(vm=vm, start_vm=True, no_wait=True)
        self.assertEqual(result['status'], 'succeeded')
        # begin_start is called but result() is not called on it
        client.virtual_machines.begin_start.assert_called_once()
        client.virtual_machines.begin_start.return_value.result.assert_not_called()
        client.disks.begin_update.return_value.result.assert_called_once()
        client.virtual_machines.begin_create_or_update.return_value.result.assert_called_once()

    @patch('knack.prompting.prompt_y_n', return_value=False)
    def test_declined_confirmation_prevents_guest_and_resource_changes(self, prompt):
        vm = _make_vm()
        client = _make_compute_client(vm)
        with self.assertRaisesRegex(SystemExit, 'Aborted by user'):
            self._run_convert(vm=vm, client=client, yes=False, start_vm=True)
        prompt.assert_called_once()
        client.virtual_machines.begin_run_command.assert_not_called()
        client.virtual_machines.begin_deallocate.assert_not_called()
        client.disks.begin_update.assert_not_called()
        client.virtual_machines.begin_create_or_update.assert_not_called()
        client.virtual_machines.begin_start.assert_not_called()

    def test_convert_includes_revert_command_for_nvme(self):
        vm = _make_vm(controller='SCSI', size='Standard_E4bds_v5')
        result, _ = self._run_convert(vm=vm)
        self.assertIn('revertCommand', result)
        self.assertIn('--controller-type SCSI', result['revertCommand'])
        self.assertIn('Standard_E4bds_v5', result['revertCommand'])

    def test_convert_scsi_to_nvme_no_revert_for_scsi_target(self):
        vm = _make_vm(controller='NVMe')
        result, _ = self._run_convert(vm=vm, new_controller_type='SCSI')
        self.assertNotIn('revertCommand', result)

    def test_convert_dry_run_stops_before_shutdown(self):
        vm = _make_vm(controller='SCSI')
        client = _make_compute_client(vm)
        client.virtual_machines.instance_view.return_value.statuses = [SimpleNamespace(code='PowerState/running')]
        client.virtual_machines.begin_run_command.return_value.result.return_value.value = [
            SimpleNamespace(message='NVME_PREPARATION_RESULT:DRYRUN')]
        result, client = self._run_convert(vm=vm, client=client, dry_run=True, ignore_os_check=False)
        self.assertEqual(result['status'], 'dry-run-complete')
        client.virtual_machines.begin_deallocate.assert_not_called()
        client.disks.begin_update.assert_not_called()
        client.virtual_machines.begin_create_or_update.assert_not_called()
        client.virtual_machines.begin_start.assert_not_called()
        self.assertEqual(vm.storage_profile.disk_controller_type, 'SCSI')

    def test_nvme_conversion_requires_running_guest_unless_explicitly_skipped(self):
        from azure.cli.core.azclierror import ValidationError
        for os_type in ('Linux', 'Windows'):
            for state in ('stopped', 'deallocated', 'starting', 'stopping', 'deallocating', None):
                with self.subTest(os_type=os_type, state=state):
                    vm = _make_vm(os_type=os_type)
                    client = _make_compute_client(vm)
                    client.virtual_machines.instance_view.return_value.statuses = (
                        [SimpleNamespace(code='PowerState/' + state)] if state else [])
                    with self.assertRaisesRegex(ValidationError, 'must be running'):
                        self._run_convert(vm=vm, client=client, ignore_os_check=False)
                    client.virtual_machines.begin_run_command.assert_not_called()
                    client.virtual_machines.begin_deallocate.assert_not_called()
                    client.disks.begin_update.assert_not_called()
                    client.virtual_machines.begin_create_or_update.assert_not_called()

    def test_return_to_scsi_does_not_require_a_running_guest(self):
        vm = _make_vm(controller='NVMe')
        result, client = self._run_convert(vm=vm, ignore_os_check=False)
        self.assertEqual(result['status'], 'succeeded')
        client.virtual_machines.begin_run_command.assert_not_called()

    def test_convert_gen1_vm_blocked(self):
        from azure.cli.core.azclierror import ValidationError
        vm = _make_vm(controller='SCSI')
        client = _make_compute_client(vm, generation='V1')
        with self.assertRaises(ValidationError):
            self._run_convert(vm=vm, client=client)

    def test_convert_ade_linux_blocked(self):
        from azure.cli.core.azclierror import ValidationError
        vm = _make_vm(os_type='Linux', controller='SCSI')
        client = _make_compute_client(vm)
        # Simulate ADE extension found
        ext = MagicMock()
        ext.publisher = 'Microsoft.Azure.Security'
        ext.type_properties_type = 'AzureDiskEncryptionForLinux'
        client.virtual_machine_extensions.list.return_value = [ext]
        with self.assertRaises(ValidationError):
            self._run_convert(vm=vm, client=client)


class SkuAvailabilityTests(unittest.TestCase):
    def setUp(self):
        self.vm = _make_vm(zones=['1'])
        self.client = _make_compute_client(self.vm)
        self.sku = self.client.resource_skus.list.return_value[0]
        self.sku.name = 'Standard_D2s_v6'
        self.sku.location_info = [SimpleNamespace(location='eastus', zones=['1', '2'])]

    def validate(self, original_size=None):
        from azext_nvme_conversion.custom import _validate_sku
        _validate_sku(self.client, self.vm, self.sku.name, 'NVMe', 'Linux',
                      original_size or self.vm.hardware_profile.vm_size)

    def restriction(self, kind, locations=None, zones=None, reason='NotAvailableForSubscription'):
        return SimpleNamespace(
            type=kind, reason_code=reason, values=locations or ['eastus'],
            restriction_info=SimpleNamespace(locations=locations or ['eastus'], zones=zones or []))

    def test_resizes_reject_applicable_location_and_zone_restrictions(self):
        from azure.cli.core.azclierror import InvalidArgumentValueError
        for kind in ('Location', 'Zone'):
            for reason in ('NotAvailableForSubscription', 'QuotaId'):
                with self.subTest(kind=kind, reason=reason):
                    self.sku.restrictions = [self.restriction(kind, zones=['1'], reason=reason)]
                    with self.assertRaisesRegex(InvalidArgumentValueError, reason):
                        self.validate()

    def test_location_values_apply_when_restriction_info_is_absent(self):
        from azure.cli.core.azclierror import InvalidArgumentValueError
        self.sku.restrictions = [SimpleNamespace(
            type='Location', reason_code='NotAvailableForSubscription',
            values=['EASTUS'], restriction_info=None)]
        with self.assertRaisesRegex(InvalidArgumentValueError, 'NotAvailableForSubscription'):
            self.validate()

    def test_missing_restriction_scope_is_not_assumed_available(self):
        from azure.cli.core.azclierror import InvalidArgumentValueError
        for kind in ('Location', 'Zone'):
            with self.subTest(kind=kind):
                self.sku.restrictions = [SimpleNamespace(
                    type=kind, reason_code='NotAvailableForSubscription',
                    values=[], restriction_info=None)]
                with self.assertRaisesRegex(InvalidArgumentValueError, 'NotAvailableForSubscription'):
                    self.validate()

    def test_other_locations_and_zones_do_not_block_resize(self):
        self.sku.restrictions = [
            self.restriction('Location', locations=['westus']),
            self.restriction('Zone', locations=['westus'], zones=['1']),
            self.restriction('Zone', zones=['2'])]
        self.validate()
        self.vm.zones = None
        self.sku.restrictions = [self.restriction('Zone', zones=['1'])]
        self.validate()

    def test_retaining_current_sku_is_not_a_restricted_resize(self):
        self.sku.restrictions = [self.restriction('Location')]
        self.validate(original_size=self.sku.name)

    def test_zone_support_must_come_from_the_vm_location(self):
        from azure.cli.core.azclierror import InvalidArgumentValueError
        self.sku.location_info = [
            SimpleNamespace(location='eastus', zones=['2']),
            SimpleNamespace(location='westus', zones=['1'])]
        with self.assertRaisesRegex(InvalidArgumentValueError, 'zone'):
            self.validate()

    def test_windows_resource_disk_changes_are_blocked_but_matching_sizes_and_linux_are_allowed(self):
        from azure.cli.core.azclierror import ValidationError
        from azext_nvme_conversion.custom import _validate_sku
        for os_type in ('Windows', 'Linux'):
            for original_has_disk, target_has_disk in ((True, False), (False, True), (True, True), (False, False)):
                with self.subTest(os_type=os_type, original=original_has_disk, target=target_has_disk):
                    original = SimpleNamespace(
                        name=self.vm.hardware_profile.vm_size, resource_type='virtualMachines',
                        capabilities=[SimpleNamespace(
                            name='MaxResourceVolumeMB', value='150528' if original_has_disk else '0')])
                    self.sku.capabilities = [
                        SimpleNamespace(name='DiskControllerTypes', value='SCSI, NVMe'),
                        SimpleNamespace(name='MaxResourceVolumeMB', value='150528' if target_has_disk else '0')]
                    self.client.resource_skus.list.return_value = [original, self.sku]
                    arguments = (self.client, self.vm, self.sku.name, 'NVMe', os_type, original.name)
                    if os_type == 'Windows' and original_has_disk != target_has_disk:
                        with self.assertRaisesRegex(ValidationError, 'Mismatch in resource disk support'):
                            _validate_sku(*arguments)
                    else:
                        _validate_sku(*arguments)

    @patch('azext_nvme_conversion._client_factory.cf_compute')
    def test_restricted_resize_fails_check_and_stops_conversion_before_writes(self, mock_cf):
        from azure.cli.core.azclierror import InvalidArgumentValueError
        from azext_nvme_conversion.custom import nvme_conversion_check, nvme_conversion_convert
        self.sku.restrictions = [self.restriction('Zone', zones=['1'])]
        self.client.virtual_machines.instance_view.return_value.statuses = [
            SimpleNamespace(code='PowerState/running')]
        mock_cf.return_value = self.client
        options = dict(vm_size=self.sku.name, new_controller_type='NVMe', ignore_os_check=True)
        result = nvme_conversion_check(MagicMock(), 'rg1', 'testvm', **options)
        self.assertEqual(result['overallStatus'], 'failed')
        self.assertEqual(result['checks']['skuValidation']['status'], 'failed')
        with self.assertRaisesRegex(InvalidArgumentValueError, 'NotAvailableForSubscription'):
            nvme_conversion_convert(MagicMock(), 'rg1', 'testvm', yes=True, **options)
        self.client.virtual_machines.begin_run_command.assert_not_called()
        self.client.virtual_machines.begin_deallocate.assert_not_called()
        self.client.disks.begin_update.assert_not_called()
        self.client.virtual_machines.begin_create_or_update.assert_not_called()


class AdeEligibilityTests(unittest.TestCase):
    """ADE denial must precede OS preparation, even when other checks are skipped."""

    def setUp(self):
        self.vm = _make_vm()
        self.client = _make_compute_client(self.vm)

    def verify(self):
        from azext_nvme_conversion.custom import _check_ade_eligibility
        return _check_ade_eligibility(self.client, 'rg1', 'testvm', self.vm)

    def test_plaintext_report_includes_complete_inventory(self):
        report = self.verify()
        self.assertEqual(report['sourceVmId'], self.vm.id)
        self.assertEqual(report['osDisk']['adeEnabled'], False)
        self.assertEqual(report['dataDisks'], [])
        self.assertEqual(report['dataDiskCount'], 0)
        self.assertIn('checkedAt', report)

    def test_extension_list_result_wrapper_is_supported(self):
        self.client.virtual_machine_extensions.list.return_value = SimpleNamespace(value=[])
        self.assertEqual(self.verify()['dataDiskCount'], 0)

    def test_missing_extension_inventory_is_refused(self):
        from azure.cli.core.azclierror import ValidationError
        self.client.virtual_machine_extensions.list.return_value = SimpleNamespace(value=None)
        with self.assertRaisesRegex(ValidationError, 'inventory is unknown'):
            self.verify()

    def test_custom_named_linux_and_windows_handlers_are_blocked(self):
        from azure.cli.core.azclierror import ValidationError
        for handler in ('AzureDiskEncryptionForLinux', 'AzureDiskEncryption'):
            with self.subTest(handler=handler):
                self.client.virtual_machine_extensions.list.return_value = [SimpleNamespace(
                    name='custom-name', publisher='Microsoft.Azure.Security',
                    type_properties_type=handler, provisioning_state='Failed')]
                with self.assertRaisesRegex(ValidationError, 'ADE extension'):
                    self.verify()

    def test_api_errors_are_not_absence(self):
        from azure.core.exceptions import HttpResponseError
        from azure.cli.core.azclierror import ValidationError
        self.client.virtual_machine_extensions.list.side_effect = HttpResponseError('Forbidden')
        with self.assertRaisesRegex(ValidationError, 'Cannot verify'):
            self.verify()
        self.client.virtual_machine_extensions.list.side_effect = None
        self.client.disks.get.side_effect = HttpResponseError('Disk lookup failed')
        with self.assertRaisesRegex(ValidationError, 'Cannot verify'):
            self.verify()

    def test_os_ade_is_blocked_without_extension(self):
        from azure.cli.core.azclierror import ValidationError
        self.client.disks.get.return_value.encryption_settings_collection = SimpleNamespace(
            enabled=True, encryption_settings=[])
        with self.assertRaisesRegex(ValidationError, 'ADE is enabled'):
            self.verify()

    def test_vm_profile_ade_is_not_overridden_by_empty_disk_settings(self):
        from azure.cli.core.azclierror import ValidationError
        self.vm.storage_profile.os_disk.encryption_settings = SimpleNamespace(enabled=True)
        with self.assertRaisesRegex(ValidationError, 'ADE is enabled'):
            self.verify()

    def test_data_disk_only_ade_is_blocked(self):
        from azure.cli.core.azclierror import ValidationError
        os_disk = self.client.disks.get.return_value
        disk_id = self.vm.storage_profile.os_disk.managed_disk.id.replace('osdisk1', 'data1')
        self.vm.storage_profile.data_disks = [SimpleNamespace(managed_disk=SimpleNamespace(id=disk_id))]
        self.client.disks.get.side_effect = [
            os_disk, SimpleNamespace(id=disk_id, encryption_settings_collection=SimpleNamespace(
                enabled=True, encryption_settings=[]))]
        with self.assertRaisesRegex(ValidationError, 'ADE is enabled'):
            self.verify()

    def test_unknown_or_residual_settings_are_refused(self):
        from azure.cli.core.azclierror import ValidationError
        for enabled, settings in ((None, []), ('false', []), (False, [object()])):
            with self.subTest(enabled=enabled):
                self.client.disks.get.return_value.encryption_settings_collection = SimpleNamespace(
                    enabled=enabled, encryption_settings=settings)
                with self.assertRaises(ValidationError):
                    self.verify()

    def test_platform_encryption_does_not_mean_ade(self):
        self.vm.security_profile.encryption_at_host = True
        self.client.disks.get.return_value.encryption = SimpleNamespace(
            type='EncryptionAtRestWithCustomerKey', disk_encryption_set_id='/diskEncryptionSets/des')
        self.client.disks.get.return_value.encryption_settings_collection = SimpleNamespace(
            enabled=False, encryption_settings=[])
        self.assertFalse(self.verify()['osDisk']['adeEnabled'])

    def test_missing_inventory_or_disk_identity_is_refused(self):
        from azure.cli.core.azclierror import ValidationError
        self.vm.storage_profile.data_disks = None
        with self.assertRaisesRegex(ValidationError, 'inventory is unknown'):
            self.verify()
        self.vm.storage_profile.data_disks = [SimpleNamespace(managed_disk=None)]
        with self.assertRaisesRegex(ValidationError, 'unmanaged or unidentified'):
            self.verify()

    def test_disk_response_identity_mismatch_is_refused(self):
        from azure.cli.core.azclierror import ValidationError
        self.client.disks.get.return_value.id = '/different/disk'
        with self.assertRaisesRegex(ValidationError, 'identity mismatch'):
            self.verify()

    @patch('azext_nvme_conversion._client_factory.cf_compute')
    def test_check_denial_does_not_run_guest_command(self, mock_cf):
        from azext_nvme_conversion.custom import nvme_conversion_check
        self.client.disks.get.return_value.encryption_settings_collection = SimpleNamespace(enabled=True)
        mock_cf.return_value = self.client
        result = nvme_conversion_check(MagicMock(), 'rg1', 'testvm',
                                       ignore_sku_check=True, ignore_os_check=False)
        self.assertEqual(result['overallStatus'], 'failed')
        self.assertNotIn('nvmeEligibility', result)
        self.client.virtual_machines.begin_run_command.assert_not_called()

    @patch('azext_nvme_conversion._client_factory.cf_compute')
    def test_already_nvme_is_still_checked(self, mock_cf):
        from azext_nvme_conversion.custom import nvme_conversion_check
        self.vm.storage_profile.disk_controller_type = 'NVMe'
        self.client.disks.get.return_value.encryption_settings_collection = SimpleNamespace(enabled=True)
        mock_cf.return_value = self.client
        result = nvme_conversion_check(MagicMock(), 'rg1', 'testvm', new_controller_type='NVMe',
                                       ignore_sku_check=True, ignore_os_check=True)
        self.assertEqual(result['overallStatus'], 'failed')
        self.assertNotIn('nvmeEligibility', result)

    @patch('azext_nvme_conversion._client_factory.cf_compute')
    def test_conversion_denial_precedes_all_writes(self, mock_cf):
        from azure.cli.core.azclierror import ValidationError
        from azext_nvme_conversion.custom import nvme_conversion_convert
        self.client.disks.get.return_value.encryption_settings_collection = SimpleNamespace(enabled=True)
        mock_cf.return_value = self.client
        with self.assertRaises(ValidationError):
            nvme_conversion_convert(MagicMock(), 'rg1', 'testvm', new_controller_type='NVMe',
                                    ignore_sku_check=True, ignore_os_check=True, yes=True)
        self.client.virtual_machines.begin_run_command.assert_not_called()
        self.client.virtual_machines.begin_deallocate.assert_not_called()
        self.client.virtual_machines.begin_create_or_update.assert_not_called()
        self.client.disks.begin_update.assert_not_called()

    @patch('azext_nvme_conversion._client_factory.cf_compute')
    def test_scsi_rollback_does_not_require_nvme_eligibility(self, mock_cf):
        from azext_nvme_conversion.custom import nvme_conversion_convert
        self.vm.storage_profile.disk_controller_type = 'NVMe'
        mock_cf.return_value = self.client
        result = nvme_conversion_convert(MagicMock(), 'rg1', 'testvm', new_controller_type='SCSI',
                                         ignore_sku_check=True, ignore_os_check=True, yes=True)
        self.assertEqual(result['status'], 'succeeded')
        self.client.virtual_machine_extensions.list.assert_not_called()


class CheckEndToEndTests(unittest.TestCase):
    """Mocked end-to-end tests for the check command."""

    @patch('azext_nvme_conversion._client_factory.cf_compute')
    def _run_check(self, mock_cf, vm=None, client=None, **kwargs):
        from azext_nvme_conversion.custom import nvme_conversion_check
        if vm is None:
            vm = _make_vm()
        if client is None:
            client = _make_compute_client(vm)
        mock_cf.return_value = client
        cmd = MagicMock()
        defaults = {
            'resource_group_name': 'rg1',
            'vm_name': 'testvm',
            'vm_size': None,
            'new_controller_type': None,
            'ignore_sku_check': True,
            'ignore_os_check': True,
            'ignore_windows_version_check': True,
        }
        defaults.update(kwargs)
        return nvme_conversion_check(cmd, **defaults)

    def test_check_scsi_vm_passes(self):
        vm = _make_vm(controller='SCSI')
        result = self._run_check(vm=vm)
        self.assertEqual(result['overallStatus'], 'passed')
        self.assertEqual(result['currentControllerType'], 'SCSI')
        self.assertEqual(result['targetControllerType'], 'NVMe')

    def test_uninspected_nvme_guest_fails_readiness(self):
        for os_type in ('Linux', 'Windows'):
            for state in ('stopped', 'deallocated', 'starting', 'stopping', 'deallocating', None):
                with self.subTest(os_type=os_type, state=state):
                    vm = _make_vm(os_type=os_type)
                    client = _make_compute_client(vm)
                    client.virtual_machines.instance_view.return_value.statuses = (
                        [SimpleNamespace(code='PowerState/' + state)] if state else [])
                    result = self._run_check(vm=vm, client=client, ignore_os_check=False)
                    self.assertEqual(result['overallStatus'], 'failed')
                    self.assertEqual(result['checks']['powerState']['status'], 'failed')
                    self.assertNotIn('osReadiness', result['checks'])
                    client.virtual_machines.begin_run_command.assert_not_called()

    def test_scsi_readiness_does_not_require_a_running_guest(self):
        result = self._run_check(vm=_make_vm(controller='NVMe'), ignore_os_check=False)
        self.assertEqual(result['overallStatus'], 'passed')
        self.assertEqual(result['checks']['powerState']['status'], 'info')

    def test_check_already_on_target_returns_info(self):
        vm = _make_vm(controller='NVMe')
        result = self._run_check(vm=vm, new_controller_type='NVMe')
        self.assertEqual(result['overallStatus'], 'passed')
        self.assertEqual(result['checks']['controllerCheck']['status'], 'info')

    def test_existing_linux_nvme_requires_running_guest(self):
        vm = _make_vm(controller='NVMe')
        client = _make_compute_client(vm)
        result = self._run_check(vm=vm, client=client, new_controller_type='NVMe', ignore_os_check=False)
        self.assertEqual(result['overallStatus'], 'failed')
        self.assertEqual(result['checks']['osReadiness']['status'], 'failed')
        client.virtual_machines.instance_view.assert_called_once()
        client.virtual_machines.begin_run_command.assert_not_called()

    def test_existing_linux_nvme_checks_guest_readiness(self):
        for ready in (True, False):
            with self.subTest(ready=ready):
                vm = _make_vm(controller='NVMe')
                client = _make_compute_client(vm)
                client.virtual_machines.instance_view.return_value.statuses = [
                    SimpleNamespace(code='PowerState/running')]
                message = ('NVME_PREPARATION_RESULT:READY' if ready else
                           '[ERROR] Missing boot driver\nNVME_PREPARATION_RESULT:FAILED')
                client.virtual_machines.begin_run_command.return_value.result.side_effect = [
                    SimpleNamespace(value=[SimpleNamespace(message=value)]) for value in (
                        [message, _linux_boot_success_message()] if ready else [message])]
                result = self._run_check(
                    vm=vm, client=client, new_controller_type='NVMe', ignore_os_check=False)
                self.assertEqual(result['overallStatus'], 'passed' if ready else 'failed')
                self.assertEqual(client.virtual_machines.begin_run_command.call_count, 2 if ready else 1)
                client.virtual_machines.begin_deallocate.assert_not_called()
                client.disks.begin_update.assert_not_called()

    def test_check_gen1_fails(self):
        vm = _make_vm(controller='SCSI')
        client = _make_compute_client(vm, generation='V1')
        result = self._run_check(vm=vm, client=client)
        self.assertEqual(result['checks']['generationCheck']['status'], 'failed')
        self.assertEqual(result['overallStatus'], 'failed')

    def test_check_ade_fails(self):
        vm = _make_vm(os_type='Linux', controller='SCSI')
        client = _make_compute_client(vm)
        ext = MagicMock()
        ext.publisher = 'Microsoft.Azure.Security'
        ext.type_properties_type = 'AzureDiskEncryptionForLinux'
        client.virtual_machine_extensions.list.return_value = [ext]
        result = self._run_check(vm=vm, client=client)
        self.assertEqual(result['checks']['adeCheck']['status'], 'failed')

    def test_check_vm_not_found(self):
        from azure.cli.core.azclierror import ResourceNotFoundError
        client = MagicMock()
        client.virtual_machines.get.side_effect = ResourceNotFoundError('Not found')
        result = self._run_check(client=client)
        self.assertEqual(result['overallStatus'], 'failed')
        self.assertEqual(result['checks']['vmExists']['status'], 'failed')

    def test_check_reports_current_size(self):
        vm = _make_vm(controller='SCSI', size='Standard_E8bds_v5')
        result = self._run_check(vm=vm)
        self.assertEqual(result['currentSize'], 'Standard_E8bds_v5')


class LinuxBootFlowTests(unittest.TestCase):
    def ready_view(self):
        return SimpleNamespace(
            statuses=[SimpleNamespace(code='PowerState/running')],
            vm_agent=SimpleNamespace(statuses=[SimpleNamespace(display_status='Ready')]))

    def client(self, controller='SCSI'):
        client = _make_compute_client(_make_vm(controller=controller))
        outputs = ['NVME_PREPARATION_RESULT:READY', _linux_boot_success_message()]
        if controller == 'SCSI':
            client.virtual_machines.instance_view.side_effect = [
                self.ready_view(), SimpleNamespace(statuses=[SimpleNamespace(code='PowerState/deallocated')]),
                self.ready_view()]
            outputs.insert(0, 'NVME_PREPARATION_RESULT:READY')
        else:
            client.virtual_machines.instance_view.return_value = self.ready_view()
        client.virtual_machines.begin_run_command.return_value.result.side_effect = [
            SimpleNamespace(value=[SimpleNamespace(message=message)]) for message in outputs]
        return client

    def convert(self, client, **kwargs):
        from azext_nvme_conversion.custom import nvme_conversion_convert
        options = dict(new_controller_type='NVMe', fix_os=True, start_vm=True, yes=True, sleep_seconds=0)
        options.update(kwargs)
        with patch('azext_nvme_conversion._client_factory.cf_compute', return_value=client):
            return nvme_conversion_convert(MagicMock(), 'rg1', 'testvm', **options)

    def test_linux_start_verifies_guest_health_without_an_extra_restart(self):
        for fix in (False, True):
            with self.subTest(fix=fix):
                client = self.client()
                result = self.convert(client, fix_os=fix)
                self.assertEqual(result['linuxPostBoot'], {'status': 'verified', 'rebooted': False})
                self.assertNotIn('windowsPostBoot', result)
                self.assertEqual(client.virtual_machines.begin_run_command.call_count, 3)
                client.virtual_machines.begin_start.return_value.result.assert_called_once()
                client.virtual_machines.begin_restart.assert_not_called()
                client.disks.begin_update.assert_called_once()
                client.virtual_machines.begin_create_or_update.assert_called_once()

    def test_linux_deferred_no_wait_and_skipped_checks_have_explicit_postboot_status(self):
        for options, status in (
                ({'start_vm': False}, 'pending'), ({'no_wait': True}, 'pending'),
                ({'ignore_os_check': True}, 'skipped')):
            with self.subTest(options=options):
                client = self.client()
                result = self.convert(client, **options)
                self.assertEqual(result['linuxPostBoot']['status'], status)
                if status == 'pending':
                    self.assertIn('--controller-type NVMe --fix-os --start-vm',
                                  result['linuxPostBoot']['completeCommand'])
                self.assertEqual(client.virtual_machines.begin_run_command.call_count,
                                 0 if status == 'skipped' else 1)
                client.virtual_machines.begin_restart.assert_not_called()
                if options.get('no_wait'):
                    client.virtual_machines.begin_start.return_value.result.assert_not_called()

    def test_existing_linux_nvme_completion_repairs_and_verifies_without_reconversion(self):
        client = self.client(controller='NVMe')
        result = self.convert(client)
        self.assertEqual(result['status'], 'succeeded')
        self.assertFalse(result['conversionPerformed'])
        self.assertEqual(result['linuxPostBoot'], {'status': 'verified', 'rebooted': False})
        self.assertEqual(result['previousSize'], result['newSize'])
        self.assertEqual(client.virtual_machines.begin_run_command.call_count, 2)
        client.virtual_machines.begin_deallocate.assert_not_called()
        client.virtual_machines.begin_start.assert_not_called()
        client.virtual_machines.begin_restart.assert_not_called()
        client.virtual_machines.begin_create_or_update.assert_not_called()
        client.disks.begin_update.assert_not_called()
        client.resource_skus.list.assert_not_called()

    @patch('knack.prompting.prompt_y_n')
    def test_existing_linux_nvme_dryrun_previews_without_starting_or_repairing(self, prompt):
        client = self.client(controller='NVMe')
        client.virtual_machines.begin_run_command.return_value.result.side_effect = [
            SimpleNamespace(value=[SimpleNamespace(message='NVME_PREPARATION_RESULT:DRYRUN')])]
        result = self.convert(client, fix_os=False, dry_run=True, no_wait=True, yes=False)
        self.assertEqual(result['status'], 'dry-run-complete')
        client.virtual_machines.begin_run_command.assert_called_once()
        client.virtual_machines.begin_start.assert_not_called()
        client.virtual_machines.begin_restart.assert_not_called()
        client.disks.begin_update.assert_not_called()
        client.virtual_machines.begin_create_or_update.assert_not_called()
        prompt.assert_not_called()

    def test_existing_linux_completion_starts_or_waits_without_an_extra_restart(self):
        for state in ('stopped', 'deallocated', 'starting'):
            with self.subTest(state=state):
                client = self.client(controller='NVMe')
                client.virtual_machines.instance_view.side_effect = [
                    SimpleNamespace(statuses=[SimpleNamespace(code='PowerState/' + state)]), self.ready_view()]
                result = self.convert(client)
                self.assertEqual(result['linuxPostBoot']['status'], 'verified')
                self.assertEqual(client.virtual_machines.begin_start.call_count,
                                 int(state in ('stopped', 'deallocated')))
                client.virtual_machines.begin_restart.assert_not_called()
                client.disks.begin_update.assert_not_called()
                client.virtual_machines.begin_create_or_update.assert_not_called()

    def test_linux_failed_boot_health_is_not_success_after_conversion(self):
        client = self.client()
        client.virtual_machines.begin_run_command.return_value.result.side_effect = [
            SimpleNamespace(value=[SimpleNamespace(message=message)]) for message in (
                'NVME_PREPARATION_RESULT:READY', 'NVME_PREPARATION_RESULT:READY',
                '[ERROR] Root disk is not NVMe\nNVME_LINUX_BOOT_RESULT:FAILED')]
        from azure.cli.core.azclierror import ValidationError
        with self.assertRaisesRegex(ValidationError, 'updated to NVMe.*not rolled back'):
            self.convert(client)
        client.disks.begin_update.assert_called_once()
        client.virtual_machines.begin_create_or_update.assert_called_once()
        client.virtual_machines.begin_restart.assert_not_called()

    def test_existing_linux_repairs_do_not_hide_unapplied_boot_settings(self):
        client = self.client(controller='NVMe')
        client.virtual_machines.begin_run_command.return_value.result.side_effect = [
            SimpleNamespace(value=[SimpleNamespace(message=message)]) for message in (
                'NVME_PREPARATION_RESULT:READY',
                '[ERROR] Runtime timeout is not 240\nNVME_LINUX_BOOT_RESULT:FAILED')]
        from azure.cli.core.azclierror import ValidationError
        with self.assertRaisesRegex(ValidationError, 'completion failed') as raised:
            self.convert(client)
        self.assertIn('Boot-time repairs may require a VM restart', str(raised.exception))
        client.virtual_machines.begin_restart.assert_not_called()
        client.virtual_machines.begin_start.assert_not_called()
        client.disks.begin_update.assert_not_called()
        client.virtual_machines.begin_create_or_update.assert_not_called()


if __name__ == '__main__':
    unittest.main()
