# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Readiness fault regressions; guest commands run only in synthetic chroots."""
import ast
from fnmatch import fnmatchcase
from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from azure.cli.core.azclierror import ValidationError
from .test_linux_efi_timeout import copy_tool, prepare_base, write
from .test_nvme_conversion import (
    _linux_boot_success_message, _make_compute_client, _make_vm, _windows_success_message)


def command_client(message):
    client = MagicMock()
    client.virtual_machines.begin_run_command.return_value.result.return_value.value = [
        MagicMock(message=message)]
    return client


class CompletionTests(unittest.TestCase):
    def test_linux_boot_requires_all_runtime_confirmations(self):
        from azext_nvme_conversion._linux_checks import verify_linux_nvme_boot
        ready = _linux_boot_success_message()
        verify_linux_nvme_boot(command_client(ready), 'rg', 'vm')
        for message in ('', 'NVME_LINUX_BOOT_RESULT:READY', ready + '[ERROR] Root disk changed\n',
                        ready + 'NVME_LINUX_BOOT_RESULT:FAILED\n',
                        *(ready.replace(line + '\n', '') for line in ready.splitlines())):
            with self.subTest(message=message), self.assertRaises(ValidationError):
                verify_linux_nvme_boot(command_client(message), 'rg', 'vm')

    def test_guest_failure_diagnostics_survive_validation_errors(self):
        from azext_nvme_conversion._linux_checks import prepare_linux
        from azext_nvme_conversion._windows_checks import prepare_windows
        for platform, invoke in (
                ('Linux', lambda client: prepare_linux(client, 'rg', 'vm', False, False)),
                ('Windows', lambda client: prepare_windows(client, 'rg', 'vm', False))):
            with self.subTest(platform=platform):
                marker = 'NVME_PREPARATION_RESULT' if platform == 'Linux' else 'NVME_WINDOWS_PREPARATION_RESULT'
                client = command_client('[ERROR] Specific guest failure detail\n' + marker + ':FAILED\n')
                with self.assertRaisesRegex(ValidationError, 'Specific guest failure detail'):
                    invoke(client)

    def test_linux_missing_failed_or_wrong_completion_is_not_ready(self):
        from azext_nvme_conversion._linux_checks import prepare_linux
        for message in ('', 'sed: cannot write file', '[INFO] driver found',
                        'NVME_PREPARATION_RESULT:DRYRUN', 'NVME_PREPARATION_RESULT:FAILED',
                        'NVME_PREPARATION_RESULT:READY\nNVME_PREPARATION_RESULT:DRYRUN',
                        'NVME_PREPARATION_RESULT:READY\nNVME_PREPARATION_RESULT:FAILED'):
            for fix in (False, True):
                with self.subTest(message=message, fix=fix), self.assertRaises(ValidationError):
                    prepare_linux(command_client(message), 'rg', 'vm', fix, False)

    def test_linux_empty_output_inventory_is_not_ready(self):
        from azext_nvme_conversion._linux_checks import prepare_linux
        client = command_client('')
        client.virtual_machines.begin_run_command.return_value.result.return_value.value = []
        with self.assertRaises(ValidationError):
            prepare_linux(client, 'rg', 'vm', True, False)

    def test_windows_requires_every_driver_confirmation_and_completion(self):
        from azext_nvme_conversion._windows_checks import prepare_windows
        for fix in (False, True):
            ready = _windows_success_message(fix_os=fix)
            for message in ('', 'Start:OK\nStartOverride:OK', 'Access denied', *(
                    ready.replace(line + '\n', '') for line in ready.splitlines()),
                    ready + 'NVME_WINDOWS_PREPARATION_RESULT:FAILED\n'):
                with self.subTest(message=message, fix=fix), self.assertRaises(ValidationError):
                    prepare_windows(command_client(message), 'rg', 'vm', fix)

    def test_windows_dryrun_requires_complete_preview_confirmations(self):
        from azext_nvme_conversion._windows_checks import prepare_windows
        ready = _windows_success_message(dry_run=True).replace(
            'stornvme:IoTimeoutValue:OK', 'stornvme:IoTimeoutValue:PLANNED')
        for fix in (False, True):
            with self.subTest(fix=fix):
                prepare_windows(command_client(ready), 'rg', 'vm', fix, dry_run=True)
            for message in ('', _windows_success_message(), 'NVME_WINDOWS_PREPARATION_RESULT:DRYRUN',
                            ready + '[ERROR] Access denied\n', ready + 'NVME_WINDOWS_PREPARATION_RESULT:FAILED\n',
                            ready + _windows_success_message(),
                            *(ready.replace(line + '\n', '') for line in ready.splitlines())):
                with self.subTest(fix=fix, message=message), self.assertRaises(ValidationError):
                    prepare_windows(command_client(message), 'rg', 'vm', fix, dry_run=True)

    def test_windows_fix_waits_checks_exit_and_all_controlsets(self):
        from azext_nvme_conversion._windows_checks import prepare_windows
        client = command_client(_windows_success_message(fix_os=True))
        prepare_windows(client, 'rg', 'vm', True)
        script = '\n'.join(client.virtual_machines.begin_run_command.call_args.args[2].script)
        for required in ('-Wait -PassThru', '$process.ExitCode -ne 0',
                         "'stornvme', 'vpci'", '^ControlSet[0-9]+$', '$controlSets.Count -eq 0'):
            self.assertIn(required, script)
        client = command_client(_windows_success_message())
        prepare_windows(client, 'rg', 'vm', False)
        script = '\n'.join(client.virtual_machines.begin_run_command.call_args.args[2].script)
        for mutation in ('Start-Process', 'Set-ItemProperty', 'Remove-Item'):
            self.assertNotIn(mutation, script)


class ConversionSafetyTests(unittest.TestCase):
    def convert(self, client, **kwargs):
        from azext_nvme_conversion.custom import nvme_conversion_convert
        options = dict(vm_size='Standard_E4bds_v5', new_controller_type='NVMe',
                       yes=True, ignore_sku_check=True, ignore_os_check=True)
        options.update(kwargs)
        with patch('azext_nvme_conversion._client_factory.cf_compute', return_value=client):
            return nvme_conversion_convert(MagicMock(), 'rg', 'vm', **options)

    def test_unmanaged_os_disk_is_rejected_before_preflight_or_mutation(self):
        from azext_nvme_conversion.custom import nvme_conversion_check
        client = _make_compute_client(_make_vm())
        client.virtual_machines.get.return_value.storage_profile.os_disk.managed_disk = None
        with self.assertRaisesRegex(ValidationError, 'unmanaged'):
            self.convert(client)
        with patch('azext_nvme_conversion._client_factory.cf_compute', return_value=client):
            report = nvme_conversion_check(MagicMock(), 'rg', 'vm')
        self.assertEqual(report['overallStatus'], 'failed')
        self.assertEqual(report['checks']['vmExists']['status'], 'failed')
        client.virtual_machine_extensions.list.assert_not_called()
        client.resource_skus.list.assert_not_called()
        client.virtual_machines.instance_view.assert_not_called()
        client.virtual_machines.begin_run_command.assert_not_called()
        client.virtual_machines.begin_deallocate.assert_not_called()
        client.disks.begin_update.assert_not_called()
        client.virtual_machines.begin_create_or_update.assert_not_called()
        client.virtual_machines.begin_start.assert_not_called()

    def test_request_or_poller_failure_stops_every_downstream_conversion_step(self):
        from types import SimpleNamespace
        from azure.core.exceptions import AzureError
        stages = ('guest', 'deallocate', 'disk-update', 'vm-update', 'start')
        for index, stage in enumerate(stages):
            for failure in ('request', 'poller'):
                with self.subTest(stage=stage, failure=failure):
                    client = _make_compute_client(_make_vm())
                    client.virtual_machines.instance_view.side_effect = [
                        SimpleNamespace(statuses=[SimpleNamespace(code='PowerState/running')]),
                        SimpleNamespace(statuses=[SimpleNamespace(code='PowerState/deallocated')])]
                    client.virtual_machines.begin_run_command.return_value.result.return_value.value = [
                        SimpleNamespace(message='NVME_PREPARATION_RESULT:READY')]
                    operations = (
                        client.virtual_machines.begin_run_command,
                        client.virtual_machines.begin_deallocate,
                        client.disks.begin_update,
                        client.virtual_machines.begin_create_or_update,
                        client.virtual_machines.begin_start)
                    error = AzureError(f'{stage} {failure} failed')
                    target = operations[index] if failure == 'request' else operations[index].return_value.result
                    target.side_effect = error
                    expected_error = ValidationError if stage == 'start' else AzureError
                    with self.assertRaisesRegex(expected_error, f'{stage} {failure} failed') as raised:
                        self.convert(client, ignore_os_check=False, start_vm=True, sleep_seconds=0)
                    if stage == 'start':
                        self.assertIs(raised.exception.__cause__, error)
                        self.assertIn('not rolled back', str(raised.exception))
                    else:
                        self.assertIs(raised.exception, error)
                    for operation in operations[:index + 1]:
                        operation.assert_called_once()
                    for operation in operations[:index]:
                        operation.return_value.result.assert_called_once()
                    for operation in operations[index + 1:]:
                        operation.assert_not_called()
                    client.virtual_machines.begin_restart.assert_not_called()

    def test_windows_dryrun_previews_guest_without_updates_or_start_even_with_fix(self):
        for fix in (False, True):
            client = _make_compute_client(_make_vm(os_type='Windows'))
            client.virtual_machines.instance_view.return_value.statuses = [
                MagicMock(code='PowerState/running')]
            client.virtual_machines.begin_run_command.return_value.result.return_value.value = [
                MagicMock(message=_windows_success_message(dry_run=True))]
            with self.subTest(fix=fix):
                result = self.convert(
                    client, dry_run=True, fix_os=fix, ignore_sku_check=False,
                    ignore_os_check=False, start_vm=True, no_wait=True)
                self.assertEqual(result['status'], 'dry-run-complete')
            client.virtual_machines.begin_run_command.assert_called_once()
            client.resource_skus.list.assert_called_once()
            client.virtual_machine_extensions.list.assert_called_once()
            client.virtual_machines.begin_deallocate.assert_not_called()
            client.virtual_machines.begin_create_or_update.assert_not_called()
            client.disks.begin_update.assert_not_called()
            client.virtual_machines.begin_start.assert_not_called()
            client.virtual_machines.begin_restart.assert_not_called()

    def test_windows_dryrun_keeps_ade_and_running_guest_gates(self):
        from types import SimpleNamespace
        for blocker in ('ade', 'stopped'):
            client = _make_compute_client(_make_vm(os_type='Windows'))
            if blocker == 'ade':
                client.disks.get.return_value.encryption_settings_collection = SimpleNamespace(enabled=True)
            with self.subTest(blocker=blocker), self.assertRaisesRegex(
                    ValidationError, 'ADE' if blocker == 'ade' else 'must be running'):
                self.convert(client, dry_run=True, ignore_os_check=False)
            client.virtual_machines.begin_run_command.assert_not_called()
            client.virtual_machines.begin_deallocate.assert_not_called()
            client.disks.begin_update.assert_not_called()
            client.virtual_machines.begin_create_or_update.assert_not_called()

    def test_non_deallocated_states_are_stopped_and_verified_before_writes(self):
        for state in ('stopped', 'starting', 'stopping', 'deallocating', None):
            client = _make_compute_client(_make_vm())
            initial = MagicMock(statuses=[] if state is None else [
                MagicMock(code='PowerState/' + state)])
            deallocated = MagicMock(statuses=[MagicMock(code='PowerState/deallocated')])
            client.virtual_machines.instance_view.side_effect = [initial, initial, deallocated]
            order = []
            client.virtual_machines.begin_deallocate.side_effect = lambda *a, **k: (
                order.append('deallocate') or MagicMock())
            client.disks.begin_update.side_effect = lambda *a, **k: (
                order.append('disk-update') or MagicMock())
            with self.subTest(state=state):
                self.assertEqual(self.convert(client)['status'], 'succeeded')
                self.assertEqual(order, ['deallocate', 'disk-update'])
                self.assertEqual(client.virtual_machines.instance_view.call_count, 3)

    def test_failed_deallocation_verification_prevents_all_writes(self):
        client = _make_compute_client(_make_vm())
        client.virtual_machines.instance_view.return_value = MagicMock(
            statuses=[MagicMock(code='PowerState/stopped')])
        with self.assertRaises(ValidationError):
            self.convert(client)
        client.disks.begin_update.assert_not_called()
        client.virtual_machines.begin_create_or_update.assert_not_called()

    def test_confirmed_deallocation_skips_redundant_stop(self):
        client = _make_compute_client(_make_vm())
        self.assertEqual(self.convert(client)['status'], 'succeeded')
        client.virtual_machines.begin_deallocate.assert_not_called()
        self.assertEqual(client.virtual_machines.instance_view.call_count, 2)

    def test_bad_or_unverifiable_resize_targets_never_prepare_either_os(self):
        from types import SimpleNamespace
        from azure.core.exceptions import AzureError
        from azure.cli.core.azclierror import InvalidArgumentValueError
        for os_type in ('Linux', 'Windows'):
            for blocker in ('controller', 'restriction', 'inventory'):
                with self.subTest(os_type=os_type, blocker=blocker):
                    client = _make_compute_client(_make_vm(os_type=os_type))
                    client.virtual_machines.instance_view.return_value.statuses = [
                        SimpleNamespace(code='PowerState/running')]
                    sku = client.resource_skus.list.return_value[0]
                    sku.name = 'Standard_D2s_v6'
                    if blocker == 'controller':
                        sku.capabilities[0].value = 'SCSI'
                    elif blocker == 'restriction':
                        sku.restrictions = [SimpleNamespace(
                            type='Location', reason_code='NotAvailableForSubscription',
                            values=['eastus'], restriction_info=None)]
                    else:
                        client.resource_skus.list.side_effect = AzureError('SKU inventory unavailable')
                    with self.assertRaises((AzureError, InvalidArgumentValueError)):
                        self.convert(client, vm_size=sku.name, ignore_sku_check=False,
                                     ignore_os_check=False, fix_os=True, start_vm=True)
                    client.virtual_machines.begin_run_command.assert_not_called()
                    client.virtual_machines.begin_deallocate.assert_not_called()
                    client.disks.begin_update.assert_not_called()
                    client.virtual_machines.begin_create_or_update.assert_not_called()
                    client.virtual_machines.begin_start.assert_not_called()


@unittest.skipUnless(sys.platform == 'linux' and os.geteuid() == 0, 'Linux root required')
class LinuxPayloadFaultTests(unittest.TestCase):
    sles_layouts = (
        ('sles15-x64', '6.4.0-150600.23.143-default', 'vmlinux', '.gz'),
        ('sles15-arm', '6.4.0-150600.23.143-default', 'vmlinux', '.gz'),
        ('sles16-x64', '6.12.0-160000.40-azure', 'vmlinuz', ''),
        ('sles16-arm', '6.12.0-160000.40-default', 'Image', ''),
    )

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix='nvme-readiness-')
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.base = Path(cls.tmp.name) / 'base'
        prepare_base(cls.base)
        for name in ('mkdir', 'touch', 'mv', 'rm', 'tee', 'find', 'sort'):
            source = shutil.which(name)
            if source is None:
                raise RuntimeError(f'Missing fixture tool: {name}')
            copy_tool(cls.base, Path(source), cls.base / 'bin' / name)
        source = Path(__file__).resolve().parents[2] / '_linux_script.py'
        tree = ast.parse(source.read_text(encoding='utf-8-sig'))
        cls.script = next(ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
                          and any(isinstance(target, ast.Name) and target.id == '_LINUX_SCRIPT'
                                  for target in node.targets))

    def guest(self, distro='ubuntu', listing=None, builtin='', fstab='UUID=root / ext4 defaults 0 1\n'):
        temporary = tempfile.TemporaryDirectory(dir=self.tmp.name)
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name) / 'guest'
        shutil.copytree(self.base, root)
        listing = listing if listing is not None else (
            'kernel/drivers/nvme/host/nvme.ko\nkernel/drivers/pci/host/pci-hyperv.ko\n')
        write(root, 'etc/os-release', f'ID={distro}\nVERSION_ID="9.0"\n')
        write(root, 'etc/default/grub', 'GRUB_CMDLINE_LINUX="nvme_core.io_timeout=240"\n')
        write(root, 'boot/grub2/grub.cfg',
              'linux /vmlinuz root=UUID=root nvme_core.io_timeout=240\n')
        write(root, 'etc/fstab', fstab)
        write(root, 'lib/modules/guest-kernel/modules.builtin', builtin)
        write(root, 'boot/vmlinuz-guest-kernel', 'fixture kernel image\n')
        write(root, 'kernel-image-files', '/boot/vmlinuz-guest-kernel\n')
        image = ('initrd.img-guest-kernel' if distro in ('ubuntu', 'debian') else
                 'initrd-guest-kernel' if distro in ('suse', 'sles') else 'initramfs-guest-kernel.img')
        write(root, 'boot/' + image, listing)
        write(root, 'boot/grub2/grub.cfg',
              f'linux /vmlinuz-guest-kernel root=UUID=root nvme_core.io_timeout=240\ninitrd /{image}\n')
        write(root, 'dev/null', '')
        for name, body in {
            'uname': 'echo guest-kernel\n', 'hostname': 'echo fixture\n',
            'azure-nvme-id': 'exit 0\n',
            'lsinitramfs': 'cat "$1"\n', 'lsinitrd': 'cat "$1"\n',
            'blkid': 'printf "%s\\n" "$*" >> /commands.log\necho correct-uuid\n',
            'update-initramfs': 'echo rebuild >> /commands.log\n'
                                'printf "%s\\n" kernel/drivers/nvme/host/nvme.ko '
                                'kernel/drivers/pci/host/pci-hyperv.ko > /boot/initrd.img-guest-kernel\n',
            'dracut': 'exit 42\n',
            'rpm': 'cat /kernel-image-files\n',
            'dpkg-query': 'case "$1" in\n'
                          '  -W) echo "installed linux-image-fixture" ;;\n'
                          '  -L) cat /kernel-image-files ;;\n'
                          '  *) exit 2 ;;\n'
                          'esac\n',
        }.items():
            write(root, 'bin/' + name, '#!/bin/bash\n' + body)
            (root / 'bin' / name).chmod(0o755)
        write(root, 'run.sh', self.script)
        return root, root / 'boot' / image

    def run_guest(self, root, mode='-fix'):
        return subprocess.run(['/usr/sbin/chroot', str(root), '/bin/bash', '/run.sh', *([mode] if mode else [])],
                              env={'PATH': '/bin'}, text=True, capture_output=True, timeout=30)

    def sles_guest(self, release, prefix, suffix, **kwargs):
        root, image = self.guest(distro='sles', **kwargs)
        (root / 'lib/modules/guest-kernel').rename(root / 'lib/modules' / release)
        (root / 'boot/vmlinuz-guest-kernel').unlink()
        initrd = root / 'boot' / ('initrd-' + release)
        image.rename(initrd)
        kernel = f'/boot/{prefix}-{release}{suffix}'
        if prefix == 'Image':
            write(root, f'lib/modules/{release}/Image', 'ARM kernel fixture\n')
            (root / kernel.lstrip('/')).symlink_to(f'/lib/modules/{release}/Image')
        else:
            write(root, kernel.lstrip('/'), 'kernel fixture\n')
        package_files = kernel + '\n'
        if prefix in ('vmlinuz', 'Image'):
            package_files += f'/boot/vmlinux-{release}.xz\n'
        write(root, 'kernel-image-files', package_files)
        write(root, 'boot/grub2/grub.cfg',
              f'linux {kernel} root=UUID=root nvme_core.io_timeout=240\ninitrd /boot/initrd-{release}\n')
        write(root, 'etc/udev/rules.d/80-azure-disk.rules', '# fixture provider\n')
        return root, initrd

    def assert_failed(self, result):
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('NVME_PREPARATION_RESULT:FAILED', result.stdout)
        self.assertNotIn('NVME_PREPARATION_RESULT:READY', result.stdout)

    def boot_probe(self, source='/dev/mapper/rootvg-rootlv', expected='/dev/mapper/rootvg-rootlv',
                   disks='nvme0n1 disk\nrootvg-rootlv lvm\n', timeout='240',
                   cmdline='root=UUID=root nvme_core.io_timeout=240'):
        from azext_nvme_conversion._linux_checks import _LINUX_NVME_BOOT_SCRIPT
        root, _ = self.guest()
        write(root, 'root-source', source + '\n')
        write(root, 'expected-root-device', expected + '\n')
        write(root, 'root-disks', disks)
        write(root, 'sys/module/nvme_core/parameters/io_timeout', timeout + '\n')
        write(root, 'proc/cmdline', cmdline + '\n')
        write(root, 'bin/findmnt', '#!/bin/bash\n'
              'if [[ "$*" == *SOURCE* ]]; then cat /root-source; else echo 8:1; fi\n')
        write(root, 'bin/lsblk', '#!/bin/bash\n'
              '[ "${*: -1}" = "$(cat /expected-root-device)" ] || exit 42\ncat /root-disks\n')
        (root / 'bin/findmnt').chmod(0o755)
        (root / 'bin/lsblk').chmod(0o755)
        write(root, 'run.sh', _LINUX_NVME_BOOT_SCRIPT)
        return self.run_guest(root, '')

    def test_linux_boot_health_resolves_lvm_btrfs_and_root_device_fallback(self):
        for source, expected in (
                ('/dev/mapper/rootvg-rootlv', '/dev/mapper/rootvg-rootlv'),
                ('/dev/nvme0n1p2[/@/.snapshots/1/snapshot]', '/dev/nvme0n1p2'),
                ('/dev/root', '/dev/block/8:1')):
            with self.subTest(source=source):
                result = self.boot_probe(source=source, expected=expected)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn('NVME_LINUX_BOOT_RESULT:READY', result.stdout)
                self.assertNotIn('NVME_LINUX_BOOT_RESULT:FAILED', result.stdout)

    def test_linux_boot_health_rejects_non_nvme_roots_and_unapplied_or_ambiguous_timeouts(self):
        for options in (
                {'disks': 'sda disk\nrootvg-rootlv lvm\n'},
                {'disks': 'nvme0n1 disk\nsda disk\n'},
                {'disks': 'rootvg-rootlv lvm\n'}, {'timeout': '30'}, {'timeout': ''},
                {'cmdline': 'root=UUID=root'}, {'cmdline': 'nvme_core.io_timeout=2400'},
                {'cmdline': 'nvme_core.io_timeout=240 nvme_core.io_timeout=240'},
                {'cmdline': 'nvme_core.io_timeout=240 nvme_core.io_timeout=30'}):
            with self.subTest(options=options):
                result = self.boot_probe(**options)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn('NVME_LINUX_BOOT_RESULT:FAILED', result.stdout)
                self.assertNotIn('NVME_LINUX_BOOT_RESULT:READY', result.stdout)

    def test_ready_realistic_images_on_supported_layouts(self):
        for distro in ('ubuntu', 'debian', 'sles', 'rhel', 'ol'):
            root, _ = self.guest(distro=distro)
            with self.subTest(distro=distro):
                result = self.run_guest(root)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn('NVME_PREPARATION_RESULT:READY', result.stdout)

    def test_nvme_core_directory_is_not_nvme_pci_builtin(self):
        root, _ = self.guest(builtin='kernel/drivers/nvme/host/nvme-core.ko\n',
                             listing='kernel/drivers/pci/host/pci-hyperv.ko\n')
        self.assert_failed(self.run_guest(root, ''))

    def test_nvme_builtin_does_not_skip_hyperv_pci(self):
        root, _ = self.guest(builtin='kernel/drivers/nvme/host/nvme.ko\n', listing='')
        self.assert_failed(self.run_guest(root, ''))

    def test_no_images_or_no_kernels_is_not_ready(self):
        for remove_kernels in (False, True):
            root, image = self.guest()
            if remove_kernels:
                shutil.rmtree(root / 'lib/modules/guest-kernel')
            else:
                image.unlink()
            with self.subTest(remove_kernels=remove_kernels):
                self.assert_failed(self.run_guest(root))

    def test_inspector_failure_is_not_repaired_or_accepted(self):
        root, _ = self.guest()
        write(root, 'bin/lsinitramfs', '#!/bin/bash\necho inspector-failed >&2; exit 42\n')
        self.assert_failed(self.run_guest(root))
        self.assertFalse((root / 'commands.log').exists())

    def test_rebuild_must_restore_both_drivers(self):
        root, _ = self.guest(listing='')
        write(root, 'bin/update-initramfs', '#!/bin/bash\n'
              'echo kernel/drivers/nvme/host/nvme.ko > /boot/initrd.img-guest-kernel\n')
        self.assert_failed(self.run_guest(root))

    def test_failed_rebuild_is_not_ready(self):
        root, _ = self.guest(listing='')
        write(root, 'bin/update-initramfs', '#!/bin/bash\necho rebuild-error >&2; exit 42\n')
        self.assert_failed(self.run_guest(root))

    def test_sles_real_release_layouts_remain_valid_in_all_modes(self):
        for label, release, prefix, suffix in self.sles_layouts:
            for mode in ('', '-fix', '-dryrun'):
                with self.subTest(layout=label, mode=mode):
                    root, _ = self.sles_guest(release, prefix, suffix)
                    result = self.run_guest(root, mode)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    marker = 'DRYRUN' if mode == '-dryrun' else 'READY'
                    self.assertIn('NVME_PREPARATION_RESULT:' + marker, result.stdout)
                    self.assertEqual(
                        result.stdout.count('Checking NVMe and Hyper-V PCI boot drivers for ' + release + '...'), 1)

    def test_sles_fatal_driver_failures_stop_later_boot_and_mount_repairs(self):
        for label, release, prefix, suffix in self.sles_layouts:
            for failure in ('inspection', 'rebuild'):
                with self.subTest(layout=label, failure=failure):
                    root, image = self.sles_guest(
                        release, prefix, suffix, listing='', fstab='/dev/sdaa1 / ext4 defaults 0 1\n')
                    write(root, 'etc/default/grub', 'GRUB_CMDLINE_LINUX="quiet"\n')
                    config = root / 'boot/grub2/grub.cfg'
                    config.write_text(config.read_text().replace(' nvme_core.io_timeout=240', ''))
                    write(root, 'bin/grub2-mkconfig', '#!/bin/bash\n'
                          'echo forbidden-grub-rebuild >> /commands.log\n'
                          'echo "linux /vmlinuz nvme_core.io_timeout=240" > "$2"\n')
                    (root / 'bin/grub2-mkconfig').chmod(0o755)
                    write(root, 'bin/dracut',
                          '#!/bin/bash\necho dracut-invoked >> /commands.log\n'
                          'echo "dracut[F]: Invalid tmpdir /var/tmp" >&2\nexit 42\n')
                    if failure == 'inspection':
                        write(root, 'bin/lsinitrd', '#!/bin/bash\necho inspector-cause >&2\nexit 41\n')
                    paths = [root / name for name in ('etc/default/grub', 'boot/grub2/grub.cfg', 'etc/fstab')]
                    paths.append(image)
                    before = {path: path.read_bytes() for path in paths}
                    result = self.run_guest(root, '-fix')
                    self.assert_failed(result)
                    self.assertNotIn('NVME_PREPARATION_RESULT:DRYRUN', result.stdout)
                    self.assertEqual({path: path.read_bytes() for path in paths}, before)
                    self.assertFalse((root / 'etc/fstab.bak').exists())
                    commands = (root / 'commands.log').read_text() if (root / 'commands.log').exists() else ''
                    self.assertEqual(commands, 'dracut-invoked\n' if failure == 'rebuild' else '')

    def test_sles_tool_failure_context_reaches_the_python_caller(self):
        from azext_nvme_conversion._linux_checks import prepare_linux
        for tool, code, cause in (
                ('lsinitrd', 41, 'SLES inspector cannot read archive'),
                ('dracut', 42, 'dracut[F]: Invalid tmpdir /var/tmp')):
            with self.subTest(tool=tool):
                root, _ = self.guest(distro='sles', listing='')
                write(root, 'bin/' + tool, f'#!/bin/bash\necho "{cause}" >&2\nexit {code}\n')
                result = self.run_guest(root, '-fix')
                self.assert_failed(result)
                self.assertIn(cause, result.stdout + result.stderr)
                self.assertIn(f'exit {code}', result.stdout + result.stderr)
                with self.assertRaises(ValidationError) as raised:
                    prepare_linux(command_client(result.stdout + result.stderr), 'rg', 'vm', True, False)
                self.assertIn(cause, str(raised.exception))
                self.assertIn(tool, str(raised.exception))
                self.assertIn(f'exit {code}', str(raised.exception))

    def test_readonly_and_preview_collect_failures_without_mutations(self):
        for mode in ('', '-dryrun'):
            with self.subTest(mode=mode):
                root, _ = self.guest(distro='sles')
                write(root, 'bin/lsinitrd', '#!/bin/bash\necho unreadable-SLES-image >&2\nexit 41\n')
                write(root, 'etc/default/grub', 'GRUB_CMDLINE_LINUX="quiet"\n')
                config = root / 'boot/grub2/grub.cfg'
                config.write_text(config.read_text().replace(' nvme_core.io_timeout=240', ''))
                before = {path: path.read_bytes() for path in (root / 'etc').rglob('*') if path.is_file()}
                result = self.run_guest(root, mode)
                self.assert_failed(result)
                self.assertNotIn('NVME_PREPARATION_RESULT:DRYRUN', result.stdout)
                self.assertIn('Checking /etc/fstab', result.stdout)
                self.assertIn('nvme_core.io_timeout', result.stdout)
                self.assertEqual({path: path.read_bytes() for path in (root / 'etc').rglob('*') if path.is_file()}, before)
                self.assertFalse((root / 'commands.log').exists())

    def test_successful_rebuild_explicitly_includes_both_modules(self):
        root, _ = self.guest(listing='')
        result = self.run_guest(root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((root / 'etc/initramfs-tools/modules').read_text(), 'nvme\npci-hyperv\n')

    def test_every_installed_kernel_is_verified(self):
        root, _ = self.guest()
        write(root, 'lib/modules/older-kernel/modules.builtin', '')
        write(root, 'boot/vmlinuz-older-kernel', 'fixture kernel image\n')
        write(root, 'boot/initrd.img-older-kernel', 'kernel/drivers/nvme/host/nvme.ko\n')
        self.assert_failed(self.run_guest(root, ''))

    def test_module_only_directory_preserves_check_fix_and_dryrun(self):
        old = '5.14.0-687.2.1.el9_8.x86_64'
        for mode, marker in (('', 'READY'), ('-fix', 'READY'), ('-dryrun', 'DRYRUN')):
            with self.subTest(mode=mode):
                root, image = self.guest(distro='rhel')
                module = f'lib/modules/{old}/extra/kmod-kvdo/vdo/kvdo.ko'
                write(root, module, 'package-owned module fixture\n')
                before = ((root / 'etc/fstab').read_bytes(), image.read_bytes())
                result = self.run_guest(root, mode)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn('NVME_PREPARATION_RESULT:' + marker, result.stdout)
                self.assertNotIn('Checking NVMe and Hyper-V PCI boot drivers for ' + old, result.stdout)
                self.assertEqual((root / module).read_text(), 'package-owned module fixture\n')
                if mode != '-fix':
                    self.assertEqual(before, ((root / 'etc/fstab').read_bytes(), image.read_bytes()))

    def test_multiple_ready_installed_kernels_pass(self):
        root, _ = self.guest(distro='rhel')
        write(root, 'lib/modules/older-kernel/modules.builtin', '')
        write(root, 'boot/vmlinuz-older-kernel', 'fixture kernel image\n')
        write(root, 'boot/initramfs-older-kernel.img',
              'kernel/drivers/nvme/host/nvme.ko\nkernel/drivers/pci/host/pci-hyperv.ko\n')
        result = self.run_guest(root, '')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for kernel in ('guest-kernel', 'older-kernel'):
            self.assertIn('Required boot drivers verified for ' + kernel + '.', result.stdout)

    def test_missing_package_or_boot_referenced_image_is_not_skipped(self):
        for reference in ('package', 'boot'):
            with self.subTest(reference=reference):
                root, _ = self.guest(distro='rhel')
                write(root, 'lib/modules/older-kernel/modules.builtin', '')
                if reference == 'package':
                    write(root, 'kernel-image-files',
                          '/boot/vmlinuz-guest-kernel\n/lib/modules/older-kernel/vmlinuz\n')
                else:
                    write(root, 'boot/loader/entries/older.conf',
                          'version older-kernel\nlinux /vmlinuz-older-kernel\n')
                result = self.run_guest(root, '')
                self.assert_failed(result)
                self.assertIn('older-kernel', result.stdout + result.stderr)
                self.assertIn('boot', (result.stdout + result.stderr).lower())

    def test_kernel_package_query_failure_prevents_mutation(self):
        for distro, command, body in (
                ('rhel', 'rpm', '#!/bin/bash\necho RPM_QUERY_FAILED >&2\nexit 42\n'),
                ('ubuntu', 'dpkg-query', '#!/bin/bash\n'
                 'if [ "$1" = -W ]; then echo "installed linux-image-fixture"; '
                 'else echo DPKG_QUERY_FAILED >&2; exit 42; fi\n')):
            with self.subTest(distro=distro):
                root, image = self.guest(distro=distro, fstab='/dev/sdaa1 / ext4 defaults 0 1\n')
                before = ((root / 'etc/fstab').read_bytes(), image.read_bytes())
                write(root, 'bin/' + command, body)
                result = self.run_guest(root)
                self.assert_failed(result)
                self.assertIn('[ERROR] Cannot query', result.stderr)
                self.assertEqual(before, ((root / 'etc/fstab').read_bytes(), image.read_bytes()))

    def test_module_only_inventory_is_not_ready(self):
        root, _ = self.guest(distro='rhel')
        (root / 'boot/vmlinuz-guest-kernel').unlink()
        (root / 'boot/grub2/grub.cfg').unlink()
        write(root, 'kernel-image-files', '')
        result = self.run_guest(root, '')
        self.assert_failed(result)
        self.assertIn('No installed or boot-referenced guest kernels found.', result.stderr)

    def test_package_debug_files_and_rescue_aliases_are_not_kernels(self):
        root, _ = self.guest(distro='rhel')
        write(root, 'kernel-image-files', '/boot/vmlinuz-guest-kernel\n'
              '/usr/lib/debug/boot/vmlinux-guest-kernel.debug\n'
              '/usr/src/kernels/headers/vmlinuz-header\n')
        write(root, 'boot/vmlinuz-0-rescue-fixture', 'rescue image alias\n')
        write(root, 'boot/loader/entries/rescue.conf', 'linux /vmlinuz-0-rescue-fixture\n')
        result = self.run_guest(root, '')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('NVME_PREPARATION_RESULT:READY', result.stdout)

    def test_referenced_boot_files_must_exist_even_with_builtin_drivers(self):
        builtin = 'kernel/drivers/nvme/host/nvme.ko\nkernel/drivers/pci/host/pci-hyperv.ko\n'
        for missing in ('kernel', 'initrd', 'kernel-with-alternative'):
            with self.subTest(missing=missing):
                root, image = self.guest(builtin=builtin)
                write(root, 'boot/grub2/grub.cfg',
                      'linux /vmlinuz-guest-kernel root=UUID=root nvme_core.io_timeout=240\n'
                      'initrd /initrd.img-guest-kernel\n')
                if missing == 'initrd':
                    image.unlink()
                else:
                    (root / 'boot/vmlinuz-guest-kernel').unlink()
                    if missing == 'kernel-with-alternative':
                        write(root, 'boot/vmlinux-guest-kernel.xz', 'alternative kernel fixture\n')
                result = self.run_guest(root, '')
                self.assert_failed(result)
                self.assertIn('boot', (result.stdout + result.stderr).lower())

    def test_missing_package_kernel_image_is_not_hidden_by_ready_initrd(self):
        root, _ = self.guest()
        (root / 'boot/vmlinuz-guest-kernel').unlink()
        result = self.run_guest(root, '')
        self.assert_failed(result)
        self.assertIn('guest-kernel', result.stdout + result.stderr)

    def test_compressed_kernel_can_be_the_only_kernel_executable(self):
        root, _ = self.guest(distro='sles')
        (root / 'boot/vmlinuz-guest-kernel').unlink()
        write(root, 'boot/vmlinux-guest-kernel.xz', 'compressed kernel fixture\n')
        write(root, 'kernel-image-files', '/boot/vmlinux-guest-kernel.xz\n')
        write(root, 'boot/grub2/grub.cfg',
              'linux /vmlinux-guest-kernel.xz root=UUID=root nvme_core.io_timeout=240\n'
              'initrd /initrd-guest-kernel\n')
        result = self.run_guest(root, '')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_arm_image_kernel_layout_is_a_usable_boot_executable(self):
        root, _ = self.guest(distro='sles')
        (root / 'boot/vmlinuz-guest-kernel').unlink()
        write(root, 'lib/modules/guest-kernel/Image', 'ARM kernel fixture\n')
        (root / 'boot/Image-guest-kernel').symlink_to('/lib/modules/guest-kernel/Image')
        write(root, 'kernel-image-files', '/lib/modules/guest-kernel/Image\n')
        write(root, 'boot/grub2/grub.cfg',
              'linux /boot/Image-guest-kernel root=UUID=root nvme_core.io_timeout=240\n'
              'initrd /boot/initrd-guest-kernel\n')
        result = self.run_guest(root, '')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_optional_tuned_initrd_is_expanded_without_skipping_real_files(self):
        for value, expected in (('', True), ('/tuned.img', True), ('/missing.img', False),
                                ('/boot/tuned*.img', False)):
            with self.subTest(value=value):
                root, _ = self.guest(distro='rhel')
                write(root, 'boot/grub2/grubenv', '# GRUB Environment Block\ntuned_initrd=' + value + '\n')
                write(root, 'boot/tuned.img', 'optional initrd fixture\n')
                write(root, 'boot/grub2/grub.cfg',
                      'linux /vmlinuz-guest-kernel root=UUID=root nvme_core.io_timeout=240\n'
                      'initrd /initramfs-guest-kernel.img $tuned_initrd\n')
                result = self.run_guest(root, '')
                self.assertEqual(result.returncode == 0, expected, result.stdout + result.stderr)
                if not expected:
                    self.assert_failed(result)

    def test_unset_optional_initrd_cannot_replace_the_required_boot_image(self):
        root, _ = self.guest(distro='rhel')
        write(root, 'boot/grub2/grubenv', '# GRUB Environment Block\ntuned_initrd=\n')
        write(root, 'boot/grub2/grub.cfg',
              'linux /vmlinuz-guest-kernel root=UUID=root nvme_core.io_timeout=240\ninitrd $tuned_initrd\n')
        self.assert_failed(self.run_guest(root, ''))

    def test_compressed_vmlinux_files_do_not_invent_kernel_releases(self):
        for suffix in ('gz', 'xz', 'zst'):
            for mode, marker in (('', 'READY'), ('-fix', 'READY'), ('-dryrun', 'DRYRUN')):
                with self.subTest(suffix=suffix, mode=mode):
                    root, image = self.guest(distro='sles')
                    compressed = f'/boot/vmlinux-guest-kernel.{suffix}'
                    write(root, compressed.lstrip('/'), 'compressed kernel fixture\n')
                    write(root, 'kernel-image-files', f'{compressed}\n/boot/vmlinuz-guest-kernel\n')
                    before = image.read_bytes()
                    result = self.run_guest(root, mode)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertIn('NVME_PREPARATION_RESULT:' + marker, result.stdout)
                    self.assertEqual(result.stdout.count('Checking NVMe and Hyper-V PCI boot drivers for '), 1)
                    self.assertEqual(image.read_bytes(), before)

    def test_compressed_images_still_require_real_modules_and_boot_images(self):
        for missing in ('modules', 'initramfs'):
            with self.subTest(missing=missing):
                root, _ = self.guest(distro='sles')
                write(root, 'boot/vmlinux-older-kernel.xz', 'compressed kernel fixture\n')
                write(root, 'kernel-image-files', '/boot/vmlinuz-guest-kernel\n/boot/vmlinux-older-kernel.xz\n')
                if missing == 'initramfs':
                    write(root, 'lib/modules/older-kernel/modules.builtin', '')
                result = self.run_guest(root, '')
                self.assert_failed(result)
                expected = ('No guest module directory found for kernel older-kernel.' if missing == 'modules'
                            else 'No usable boot image found for kernel older-kernel.')
                self.assertIn(expected, result.stdout + result.stderr)

    def test_multiletter_device_uses_uuid_only_blkid_output(self):
        root, _ = self.guest(fstab='/dev/sdaa1 / ext4 defaults 0 1\n')
        result = self.run_guest(root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((root / 'etc/fstab').read_text(), 'UUID=correct-uuid / ext4 defaults 0 1\n')
        self.assertIn('-s UUID -o value /dev/sdaa1', (root / 'commands.log').read_text())

    def test_real_blkid_label_before_uuid_does_not_change_identity(self):
        root, _ = self.guest(fstab='/dev/sdaa1 / ext4 defaults 0 1\n')
        formatter = shutil.which('mkfs.ext4')
        probe = shutil.which('blkid')
        if formatter is None or probe is None:
            raise RuntimeError('Existing mkfs.ext4 and blkid tools required for the image-file regression')
        image = root / 'dev/sdaa1'
        with image.open('wb') as stream:
            stream.truncate(16 * 1024 * 1024)
        uuid = '12345678-1234-1234-1234-123456789abc'
        subprocess.run([formatter, '-q', '-F', '-L', 'label-first', '-U', uuid, str(image)], check=True)
        output = subprocess.run([probe, str(image)], check=True, text=True, capture_output=True).stdout
        self.assertLess(output.index('LABEL='), output.index('UUID='))
        copy_tool(root, Path(probe), root / 'bin/blkid')
        write(root, 'device-map', '/dev/sdaa1 /dev/sdaa1\n')
        result = self.run_guest(root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((root / 'etc/fstab').read_text(), f'UUID={uuid} / ext4 defaults 0 1\n')

    def test_unresolved_uuid_preserves_original_and_fails(self):
        original = '/dev/sdaa1 / ext4 defaults 0 1\n/dev/sdab1 /data ext4 defaults 0 2\n'
        root, _ = self.guest(fstab=original)
        write(root, 'bin/blkid', '#!/bin/bash\nif [[ "$*" == *sdab1 ]]; then exit 2; fi\necho correct-uuid\n')
        self.assert_failed(self.run_guest(root))
        self.assertEqual((root / 'etc/fstab').read_text(), original)

    def test_ordinary_mutation_error_is_not_ready(self):
        root, _ = self.guest(fstab='/dev/sdaa1 / ext4 defaults 0 1\n')
        write(root, 'bin/mv', '#!/bin/bash\necho mv-failed >&2; exit 42\n')
        result = self.run_guest(root)
        self.assert_failed(result)
        self.assertIn('mv-failed', result.stderr)

    def test_dryrun_reports_repairs_without_creating_changing_or_removing_files(self):
        root, image = self.guest(listing='', fstab='/dev/sdaa1 / ext4 defaults 0 1\n')
        write(root, 'bin/blkid', '#!/bin/bash\necho correct-uuid\n')
        write(root, 'etc/default/grub', 'GRUB_CMDLINE_LINUX="quiet"\n')
        write(root, 'boot/grub2/grub.cfg', 'linux /vmlinuz-guest-kernel root=UUID=root\n'
              'initrd /initrd.img-guest-kernel\n')
        write(root, 'tmp/nvme-conversion-dryrun/existing-report', 'do not remove or change\n')
        # The fixture's /dev/null is a regular file, unlike the real guest device.
        before = {str(path.relative_to(root)): (sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns)
                  for path in root.rglob('*')
                  if path != root / 'dev/null' and not path.is_symlink() and path.is_file()}
        result = self.run_guest(root, '-dryrun')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('NVME_PREPARATION_RESULT:DRYRUN', result.stdout)
        self.assertNotIn('NVME_PREPARATION_RESULT:READY', result.stdout)
        after = {str(path.relative_to(root)): (sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns)
                 for path in root.rglob('*')
                 if path != root / 'dev/null' and not path.is_symlink() and path.is_file()}
        self.assertEqual(set(before), set(after))
        self.assertEqual([name for name in before if before[name] != after[name]], [])
        for repair in ('fallback', 'update-initramfs', 'nvme_core.io_timeout=240', 'UUID=correct-uuid'):
            self.assertIn(repair, result.stdout)

    def test_udev_rule_uses_literal_dollar_and_namespace_attribute(self):
        self.assertNotIn('echo $((', self.script)
        self.assertIn('ATTRS{nsid}=="?*", ATTRS{nsid}!="1", PROGRAM="/bin/sh -ec', self.script)
        self.assertEqual(self.script.count('echo $$((%s{nsid}-2))'), 2)
        for nsid, lun in ((2, '0'), (6, '4')):
            expression = 'echo $$((%s{nsid}-2))'.replace('$$', '$').replace('%s{nsid}', str(nsid))
            result = subprocess.run(['/bin/sh', '-ec', expression], check=True,
                                    text=True, capture_output=True)
            self.assertEqual(result.stdout.strip(), lun)

    def test_os_aliases_follow_namespace_id_not_kernel_name(self):
        rules = [line for line in self.script.splitlines() if 'SYMLINK+="disk/azure/root' in line]
        for kernel, devtype, nsid, expected in (
                ('nvme0n1', 'disk', '9', False),
                ('nvme0n1p2', 'partition', '9', False),
                ('nvme3n7', 'disk', '1', True),
                ('nvme3n7p2', 'partition', '1', True)):
            with self.subTest(kernel=kernel, nsid=nsid):
                attributes = {'KERNEL': kernel, 'ENV{DEVTYPE}': devtype, 'ATTRS{nsid}': nsid}
                matched = any(all(fnmatchcase(attributes[key], pattern) for key, pattern in re.findall(
                    r'(KERNEL|ENV\{DEVTYPE\}|ATTRS\{nsid\})=="([^"]+)"', rule)) for rule in rules)
                self.assertEqual(matched, expected)

    def test_existing_fallback_rule_is_updated_without_mutating_dryrun(self):
        for mode in ('-dryrun', '-fix'):
            with self.subTest(mode=mode):
                root, _ = self.guest()
                (root / 'bin/azure-nvme-id').unlink()
                target = 'etc/udev/rules.d/99-azure-nvme-fallback.rules'
                old = 'KERNEL=="nvme*n1", SYMLINK+="disk/azure/root"\n'
                write(root, target, old)
                result = self.run_guest(root, mode)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                installed = root / target
                if mode == '-dryrun':
                    self.assertEqual(installed.read_text(), old)
                    self.assertIn('Would install fallback', result.stdout)
                    self.assertFalse((root / 'tmp/nvme-conversion-dryrun').exists())
                else:
                    self.assertIn('ATTRS{nsid}=="1", SYMLINK+="disk/azure/root"', installed.read_text())

    def test_stale_fallback_is_checked_and_repaired_with_vm_utils_installed(self):
        for mode in ('', '-fix', '-dryrun'):
            with self.subTest(mode=mode):
                root, _ = self.guest()
                write(root, 'etc/udev/rules.d/80-azure-disk.rules', '# package rules fixture\n')
                target = 'etc/udev/rules.d/99-azure-nvme-fallback.rules'
                old = 'KERNEL=="nvme*n1", SYMLINK+="disk/azure/root"\n'
                write(root, target, old)
                result = self.run_guest(root, mode)
                if not mode:
                    self.assert_failed(result)
                    self.assertEqual((root / target).read_text(), old)
                    continue
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                installed = root / target
                if mode == '-dryrun':
                    self.assertEqual(installed.read_text(), old)
                    self.assertIn('Would install fallback', result.stdout)
                    self.assertFalse((root / 'tmp/nvme-conversion-dryrun').exists())
                else:
                    self.assertIn('ATTRS{nsid}=="1", SYMLINK+="disk/azure/root"', installed.read_text())

    def test_alias_dependent_fstab_requires_a_provider_or_uuid_repair(self):
        for device in ('/dev/disk/azure/root-part1', '/dev/disk/azure/data/by-lun/7',
                       '/dev/disk/azure/data/by-name/volume'):
            with self.subTest(device=device):
                original = device + ' / ext4 defaults 0 1\n'
                root, _ = self.guest(fstab=original)
                (root / 'bin/azure-nvme-id').unlink()
                result = self.run_guest(root, '')
                self.assert_failed(result)
                self.assertEqual((root / 'etc/fstab').read_text(), original)
                result = self.run_guest(root, '-fix')
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                if '/by-name/' in device:
                    self.assertEqual((root / 'etc/fstab').read_text(), 'UUID=correct-uuid / ext4 defaults 0 1\n')

    def test_valid_alias_providers_and_resource_disk_paths_are_preserved(self):
        root, _ = self.guest(fstab='/dev/disk/azure/data/by-lun/7 /data ext4 defaults 0 2\n'
                             '/dev/disk/azure/resource-part1 /mnt/resource ext4 defaults,nofail 0 2\n')
        write(root, 'etc/udev/rules.d/80-azure-disk.rules', '# package rules fixture\n')
        original = (root / 'etc/fstab').read_text()
        result = self.run_guest(root, '')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((root / 'etc/fstab').read_text(), original)

    def test_vm_utils_do_not_imply_legacy_root_alias_support(self):
        root, _ = self.guest(fstab='/dev/disk/azure/root-part1 / ext4 defaults 0 1\n')
        write(root, 'etc/udev/rules.d/80-azure-disk.rules', '# package rules fixture\n')
        self.assert_failed(self.run_guest(root, ''))
        result = self.run_guest(root, '-fix')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((root / 'etc/fstab').read_text(), 'UUID=correct-uuid / ext4 defaults 0 1\n')
        self.assertFalse((root / 'etc/udev/rules.d/99-azure-nvme-fallback.rules').exists())

    def test_fallback_comment_changes_do_not_require_repair(self):
        root, _ = self.guest()
        result = self.run_guest(root, '-fix')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        target = 'etc/udev/rules.d/99-azure-nvme-fallback.rules'
        original = '# additional operator comment\n' + (root / target).read_text() + '\n'
        write(root, target, original)
        result = self.run_guest(root, '')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((root / target).read_text(), original)
