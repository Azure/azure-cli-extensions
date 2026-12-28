# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Windows readiness and persistence regressions without real registry writes."""
import base64
import json
import os
import shutil
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from azure.cli.core.azclierror import ValidationError
from .test_nvme_conversion import _make_compute_client, _make_vm, _windows_success_message


def ready_view():
    return SimpleNamespace(
        statuses=[SimpleNamespace(code='PowerState/running')],
        vm_agent=SimpleNamespace(statuses=[SimpleNamespace(display_status='Ready')]))


class WindowsBootFlowTests(unittest.TestCase):
    def client(self, fix_os=True):
        client = _make_compute_client(_make_vm(os_type='Windows'))
        client.virtual_machines.instance_view.side_effect = [
            ready_view(), SimpleNamespace(statuses=[SimpleNamespace(code='PowerState/deallocated')]),
            ready_view(), ready_view(),
        ]
        messages = [
            _windows_success_message(fix_os=fix_os),
            _windows_success_message(fix_os=True),
            _windows_success_message(runtime=True),
            _windows_success_message(runtime=True),
        ] if fix_os else [_windows_success_message(), _windows_success_message(runtime=True)]
        client.virtual_machines.begin_run_command.return_value.result.side_effect = [
            SimpleNamespace(value=[SimpleNamespace(message=message)]) for message in messages]
        return client

    def convert(self, client, **kwargs):
        from azext_nvme_conversion.custom import nvme_conversion_convert
        with patch('azext_nvme_conversion._client_factory.cf_compute', return_value=client):
            return nvme_conversion_convert(
                MagicMock(), 'rg', 'vm', vm_size='Standard_D2s_v6', new_controller_type='NVMe',
                ignore_sku_check=True, yes=True, sleep_seconds=0, **kwargs)

    def test_fix_start_repairs_reboots_and_verifies_persistence(self):
        client = self.client()
        result = self.convert(client, fix_os=True, start_vm=True)
        self.assertEqual(result['windowsPostBoot'], {'status': 'verified', 'rebooted': True})
        self.assertEqual(client.virtual_machines.begin_run_command.call_count, 4)
        client.virtual_machines.begin_restart.assert_called_once()

    def test_without_fix_boot_verification_is_readonly(self):
        client = self.client(fix_os=False)
        result = self.convert(client, start_vm=True)
        self.assertEqual(result['windowsPostBoot'], {'status': 'verified', 'rebooted': False})
        client.virtual_machines.begin_restart.assert_not_called()
        for call in client.virtual_machines.begin_run_command.call_args_list:
            text = '\n'.join(call.args[2].script)
            self.assertNotIn('Set-ItemProperty', text)
            self.assertNotIn('Flush-RegistryKey', text)

    def test_post_boot_failure_reports_partial_conversion_without_rollback(self):
        client = self.client(fix_os=False)
        client.virtual_machines.begin_run_command.return_value.result.side_effect = [
            SimpleNamespace(value=[SimpleNamespace(message=_windows_success_message())]),
            SimpleNamespace(value=[SimpleNamespace(message='NVME_WINDOWS_PREPARATION_RESULT:FAILED')]),
        ]
        with self.assertRaisesRegex(ValidationError, 'updated to NVMe.*not rolled back'):
            self.convert(client, start_vm=True)
        client.virtual_machines.begin_create_or_update.assert_called_once()
        client.virtual_machines.begin_start.assert_called_once()
        client.virtual_machines.begin_restart.assert_not_called()
        self.assertEqual(client.disks.begin_update.call_count, 1)

    def test_deferred_and_no_wait_starts_report_pending(self):
        for start, no_wait in ((False, False), (True, True)):
            with self.subTest(start=start, no_wait=no_wait):
                client = self.client()
                result = self.convert(client, fix_os=True, start_vm=start, no_wait=no_wait)
                self.assertEqual(result['windowsPostBoot']['status'], 'pending')
                self.assertIn('--controller-type NVMe', result['windowsPostBoot']['verifyCommand'])
                self.assertIn('--controller-type NVMe --fix-os --start-vm',
                              result['windowsPostBoot']['completeCommand'])
                self.assertNotIn('--no-wait', result['windowsPostBoot']['completeCommand'])
                self.assertEqual(client.virtual_machines.begin_run_command.call_count, 1)
                client.virtual_machines.begin_restart.assert_not_called()

    def test_settings_drift_after_reboot_is_not_success(self):
        client = self.client()
        outputs = [
            _windows_success_message(fix_os=True), _windows_success_message(fix_os=True),
            _windows_success_message(runtime=True), 'NVME_WINDOWS_PREPARATION_RESULT:FAILED',
        ]
        client.virtual_machines.begin_run_command.return_value.result.side_effect = [
            SimpleNamespace(value=[SimpleNamespace(message=message)]) for message in outputs]
        with self.assertRaisesRegex(ValidationError, 'not rolled back'):
            self.convert(client, fix_os=True, start_vm=True)
        client.virtual_machines.begin_restart.assert_called_once()
        self.assertEqual(client.virtual_machines.begin_run_command.call_count, 4)

    def test_disabled_os_checks_do_not_add_post_boot_operations(self):
        client = self.client()
        result = self.convert(client, ignore_os_check=True, start_vm=True)
        self.assertEqual(result['windowsPostBoot']['status'], 'skipped')
        client.virtual_machines.begin_run_command.assert_not_called()
        client.virtual_machines.begin_restart.assert_not_called()

    def test_running_without_agent_readiness_times_out(self):
        from azext_nvme_conversion._guest_checks import wait_guest_ready
        client = MagicMock()
        client.virtual_machines.instance_view.return_value = SimpleNamespace(
            statuses=[SimpleNamespace(code='PowerState/running')], vm_agent=None)
        for os_type in ('Windows', 'Linux'):
            with self.subTest(os_type=os_type):
                with patch('azext_nvme_conversion._guest_checks.time.monotonic', side_effect=[0, 601]):
                    with self.assertRaisesRegex(ValidationError, 'guest-agent-ready'):
                        wait_guest_ready(client, 'rg', 'vm', os_type)

    def test_check_existing_nvme_windows_verifies_without_conversion(self):
        from azext_nvme_conversion.custom import nvme_conversion_check
        client = _make_compute_client(_make_vm(os_type='Windows', controller='NVMe'))
        client.virtual_machines.instance_view.return_value = ready_view()
        client.virtual_machines.begin_run_command.return_value.result.return_value = SimpleNamespace(
            value=[SimpleNamespace(message=_windows_success_message(runtime=True))])
        with patch('azext_nvme_conversion._client_factory.cf_compute', return_value=client):
            result = nvme_conversion_check(
                MagicMock(), 'rg', 'vm', new_controller_type='NVMe', ignore_sku_check=True)
        self.assertEqual(result['checks']['osReadiness']['status'], 'passed')
        client.virtual_machines.begin_deallocate.assert_not_called()
        client.virtual_machines.begin_create_or_update.assert_not_called()
        client.disks.begin_update.assert_not_called()

    def test_existing_nvme_windows_without_boot_is_not_verified(self):
        from azext_nvme_conversion.custom import nvme_conversion_check
        client = _make_compute_client(_make_vm(os_type='Windows', controller='NVMe'))
        with patch('azext_nvme_conversion._client_factory.cf_compute', return_value=client):
            result = nvme_conversion_check(
                MagicMock(), 'rg', 'vm', new_controller_type='NVMe', ignore_sku_check=True)
        self.assertEqual(result['overallStatus'], 'failed')
        client.virtual_machines.begin_run_command.assert_not_called()


class WindowsCompletionTests(unittest.TestCase):
    def client(self):
        client = _make_compute_client(_make_vm(os_type='Windows', controller='NVMe'))
        client.virtual_machines.instance_view.return_value = ready_view()
        client.virtual_machines.begin_run_command.return_value.result.side_effect = [
            SimpleNamespace(value=[SimpleNamespace(message=message)]) for message in (
                _windows_success_message(fix_os=True),
                _windows_success_message(runtime=True),
                _windows_success_message(runtime=True))]
        return client

    def complete(self, client, **kwargs):
        from azext_nvme_conversion.custom import nvme_conversion_convert
        options = dict(new_controller_type='NVMe', fix_os=True, start_vm=True, yes=True, sleep_seconds=0)
        options.update(kwargs)
        with patch('azext_nvme_conversion._client_factory.cf_compute', return_value=client):
            return nvme_conversion_convert(MagicMock(), 'rg', 'testvm', **options)

    def assert_no_reconversion(self, client):
        client.virtual_machines.begin_deallocate.assert_not_called()
        client.disks.begin_update.assert_not_called()
        client.virtual_machines.begin_create_or_update.assert_not_called()
        client.resource_skus.list.assert_not_called()

    def test_completion_repairs_restarts_and_verifies_without_reconverting(self):
        client = self.client()
        flow = MagicMock()
        flow.attach_mock(client.virtual_machines.begin_run_command, 'guest')
        flow.attach_mock(client.virtual_machines.begin_restart, 'restart')
        result = self.complete(client)
        self.assertEqual(result['status'], 'succeeded')
        self.assertFalse(result['conversionPerformed'])
        self.assertEqual(result['windowsPostBoot'], {'status': 'verified', 'rebooted': True})
        self.assertEqual(result['previousSize'], result['newSize'])
        self.assertEqual([entry[0] for entry in flow.mock_calls], [
            'guest', 'guest().result', 'guest', 'guest().result',
            'restart', 'restart().result', 'guest', 'guest().result'])
        client.virtual_machines.begin_restart.return_value.result.assert_called_once()
        client.virtual_machines.begin_start.assert_not_called()
        self.assert_no_reconversion(client)

    def test_completion_starts_stopped_or_deallocated_vm_before_guest_work(self):
        for state in ('stopped', 'deallocated'):
            with self.subTest(state=state):
                client = self.client()
                client.virtual_machines.instance_view.side_effect = [
                    SimpleNamespace(statuses=[SimpleNamespace(code='PowerState/' + state)]),
                    ready_view(), ready_view()]
                flow = MagicMock()
                flow.attach_mock(client.virtual_machines.begin_start, 'start')
                flow.attach_mock(client.virtual_machines.begin_run_command, 'guest')
                result = self.complete(client)
                self.assertEqual(result['windowsPostBoot']['status'], 'verified')
                self.assertEqual([entry[0] for entry in flow.mock_calls[:3]],
                                 ['start', 'start().result', 'guest'])
                self.assert_no_reconversion(client)

    @patch('azext_nvme_conversion._guest_checks.time.sleep')
    def test_completion_waits_for_an_in_progress_start_without_starting_twice(self, sleep):
        client = self.client()
        starting = SimpleNamespace(
            statuses=[SimpleNamespace(code='PowerState/starting')], vm_agent=None)
        client.virtual_machines.instance_view.side_effect = [
            starting, starting, ready_view(), ready_view()]
        result = self.complete(client)
        self.assertEqual(result['windowsPostBoot']['status'], 'verified')
        sleep.assert_called_once_with(15)
        client.virtual_machines.begin_start.assert_not_called()
        client.virtual_machines.begin_restart.assert_called_once()
        self.assert_no_reconversion(client)

    def test_completion_requires_restart_authorization_and_rejects_resize_or_unknown_power(self):
        for options, message in (
                ({'start_vm': False}, '--start-vm'),
                ({'no_wait': True}, '--no-wait'),
                ({'ignore_os_check': True}, '--ignore-os-check'),
                ({'vm_size': 'Standard_D2s_v6'}, 'does not resize'),
                ({'unknown_power': True}, 'power state')):
            with self.subTest(options=options):
                client = self.client()
                if options.get('unknown_power'):
                    client.virtual_machines.instance_view.return_value.statuses = []
                with self.assertRaisesRegex(ValidationError, message):
                    self.complete(client, **{key: value for key, value in options.items()
                                             if key != 'unknown_power'})
                client.virtual_machines.begin_run_command.assert_not_called()
                client.virtual_machines.begin_start.assert_not_called()
                client.virtual_machines.begin_restart.assert_not_called()
                self.assert_no_reconversion(client)

    def test_completion_requires_ade_free_gen2_and_supported_windows(self):
        for blocker in ('ade', 'generation', 'version'):
            with self.subTest(blocker=blocker):
                client = self.client()
                if blocker == 'ade':
                    client.disks.get.return_value.encryption_settings_collection = SimpleNamespace(enabled=True)
                elif blocker == 'generation':
                    client.disks.get.return_value.hyper_v_generation = 'V1'
                else:
                    client.virtual_machines.get.return_value.storage_profile.image_reference.sku = '2016-datacenter'
                with self.assertRaises(ValidationError):
                    self.complete(client)
                client.virtual_machines.begin_run_command.assert_not_called()
                client.virtual_machines.begin_start.assert_not_called()
                client.virtual_machines.begin_restart.assert_not_called()
                self.assert_no_reconversion(client)

    def test_existing_windows_without_fix_remains_no_change(self):
        client = self.client()
        self.assertEqual(self.complete(client, fix_os=False)['status'], 'no-change')
        client.virtual_machines.begin_run_command.assert_not_called()
        client.virtual_machines.begin_start.assert_not_called()
        client.virtual_machines.begin_restart.assert_not_called()
        self.assert_no_reconversion(client)

    @patch('knack.prompting.prompt_y_n', return_value=False)
    def test_declined_completion_never_changes_guest_or_vm(self, prompt):
        client = self.client()
        with self.assertRaisesRegex(SystemExit, 'Aborted by user'):
            self.complete(client, yes=False)
        prompt.assert_called_once()
        client.virtual_machines.begin_run_command.assert_not_called()
        client.virtual_machines.begin_start.assert_not_called()
        client.virtual_machines.begin_restart.assert_not_called()
        self.assert_no_reconversion(client)

    @patch('knack.prompting.prompt_y_n')
    def test_completion_dryrun_only_previews_even_with_start_fix_and_no_wait(self, prompt):
        for fix in (False, True):
            with self.subTest(fix=fix):
                client = self.client()
                client.virtual_machines.begin_run_command.return_value.result.side_effect = [
                    SimpleNamespace(value=[SimpleNamespace(message=_windows_success_message(dry_run=True))])]
                result = self.complete(client, dry_run=True, fix_os=fix, no_wait=True, yes=False)
                self.assertEqual(result['status'], 'dry-run-complete')
                client.virtual_machines.begin_run_command.assert_called_once()
                client.virtual_machines.begin_start.assert_not_called()
                client.virtual_machines.begin_restart.assert_not_called()
                self.assert_no_reconversion(client)
        prompt.assert_not_called()

    def test_completion_failures_never_report_verified_or_attempt_reconversion(self):
        from azure.core.exceptions import AzureError
        for stage in ('start', 'prepare', 'first-verify', 'restart', 'last-verify'):
            with self.subTest(stage=stage):
                client = self.client()
                if stage == 'start':
                    client.virtual_machines.instance_view.return_value.statuses = [
                        SimpleNamespace(code='PowerState/deallocated')]
                    client.virtual_machines.begin_start.return_value.result.side_effect = AzureError('start failed')
                elif stage == 'restart':
                    client.virtual_machines.begin_restart.return_value.result.side_effect = AzureError('restart failed')
                else:
                    messages = [_windows_success_message(fix_os=True),
                                _windows_success_message(runtime=True), _windows_success_message(runtime=True)]
                    messages[{'prepare': 0, 'first-verify': 1, 'last-verify': 2}[stage]] = (
                        'NVME_WINDOWS_PREPARATION_RESULT:FAILED')
                    client.virtual_machines.begin_run_command.return_value.result.side_effect = [
                        SimpleNamespace(value=[SimpleNamespace(message=message)]) for message in messages]
                with self.assertRaisesRegex(ValidationError, 'completion failed'):
                    self.complete(client)
                expected_calls = {'start': 0, 'prepare': 1, 'first-verify': 2, 'restart': 2, 'last-verify': 3}[stage]
                self.assertEqual(client.virtual_machines.begin_run_command.call_count, expected_calls)
                self.assertEqual(client.virtual_machines.begin_restart.call_count,
                                 int(stage in ('restart', 'last-verify')))
                self.assert_no_reconversion(client)


_PWSH = os.environ.get('NVME_TEST_PWSH') or shutil.which('pwsh') or shutil.which('pwsh.exe')

_MOCKS = r"""
$ErrorActionPreference='Stop'
$env:SystemRoot='C:\Windows'
$global:fixture='__FIXTURE__'|ConvertFrom-Json -AsHashtable
$global:reg=$fixture.reg
$global:writes=0
$global:flushes=0
$global:scCalls=0
function Get-ChildItem { [CmdletBinding()]param([string]$Path)
  foreach($n in $fixture.controlSets){[pscustomobject]@{PSChildName=$n;PSPath="$($fixture.registryRoot)\$n"}}
}
function Join-Path { [CmdletBinding()]param([string]$Path,[string]$ChildPath) "$Path\$ChildPath" }
function Test-Path { [CmdletBinding()]param([Alias('LiteralPath')][string]$Path,[string]$PathType)
  if($Path -match 'stornvme[.]sys$'){return $fixture.driver}
  return $reg.ContainsKey($Path)
}
function Get-ItemProperty { [CmdletBinding()]param([string]$Path,[string]$Name)
  if($Path -eq $fixture.failReadPath){throw "Access denied reading $Path"}
  if(-not $reg.ContainsKey($Path)){throw "Missing key: $Path"}
  $values=@{}
  foreach($k in $reg[$Path].Keys){
    $v=$reg[$Path][$k]
    if($v -is [long]){$v=[int]$v}
    $values[$k]=$v
  }
  if($Name -and -not $values.ContainsKey($Name)){throw "Missing property: $Name"}
  [pscustomobject]$values
}
function Get-Item { [CmdletBinding()]param([Alias('LiteralPath')][string]$Path)
  $k=[pscustomobject]@{MockPath=$Path}
  $k|Add-Member ScriptMethod Flush {
    $global:flushes++
    if($global:fixture.flushAllBad -or ($global:fixture.flushRootBad -and $this.MockPath -eq 'HKLM:\SYSTEM')){
      throw 'Simulated registry flush failure'
    }
  }
  $k|Add-Member ScriptMethod Dispose {}
  $k
}
function Set-ItemProperty { [CmdletBinding()]param([string]$Path,[string]$Name,$Value,[string]$Type)
  if($Type -ne 'DWord'){throw 'Expected DWORD writes'}
  $global:writes++
  if(-not $fixture.noopSet){$reg[$Path][$Name]=$Value}
}
function New-Item { [CmdletBinding()]param([string]$Path,[switch]$Force)
  $global:writes++
  if(-not $reg.ContainsKey($Path)){$reg[$Path]=@{}}
}
function Remove-Item { [CmdletBinding()]param([string]$Path,[switch]$Recurse,[switch]$Force)
  $global:writes++
  $reg.Remove($Path)
}
function Start-Process { [CmdletBinding()]param($FilePath,$ArgumentList,[switch]$Wait,[switch]$PassThru)
  $global:scCalls++
  if(-not $Wait -or -not $PassThru){throw 'SC invocation must wait and verify exit'}
  [pscustomobject]@{ExitCode=$fixture.scExit}
}
function Get-Disk { [CmdletBinding()]param()
  if($fixture.ContainsKey('disks')){
    foreach($disk in $fixture.disks){[pscustomobject]$disk}
  } else {
    [pscustomobject]@{IsBoot=$true;BusType=$fixture.bus}
  }
}
"""


@unittest.skipUnless(_PWSH, 'Native PowerShell is required for guest script regressions')
class WindowsGuestScriptTests(unittest.TestCase):
    def fixture(self, **options):
        reg = {}
        control_sets = options.get('controlSets', ['ControlSet001', 'ControlSet002'])
        registry_root = options.get('registryRoot', 'HKLM:\\SYSTEM')
        for cs in control_sets:
            root = f'{registry_root}\\{cs}\\Services\\'
            for driver in ('stornvme', 'vpci', 'pci'):
                reg[root + driver] = {'Start': 0}
            reg[root + 'pci\\StartOverride'] = {'0': 3}
            reg[root + 'stornvme\\Parameters'] = {
                'IoTimeoutValue': 240, 'BusType': 17, 'StorageSupportedFeatures': 3}
            reg[root + 'stornvme\\Parameters\\PnpInterface'] = {'5': 1}
        return {'reg': reg, 'driver': True, 'flushAllBad': False, 'flushRootBad': False,
                'noopSet': False, 'scExit': 0, 'bus': 'NVMe',
                'controlSets': control_sets, 'registryRoot': registry_root, **options}

    def execute(self, fixture, fix=False, runtime=False, dry_run=False):
        from azext_nvme_conversion._windows_checks import _windows_script
        text = _MOCKS.replace('__FIXTURE__', json.dumps(fixture).replace("'", "''"))
        text += '\ntry {\n' + '\n'.join(_windows_script(fix, runtime, dry_run=dry_run))
        text += r"""
} finally {
 [Console]::WriteLine('AUDIT='+(@{reg=$global:reg;writes=$global:writes;flushes=$global:flushes;scCalls=$global:scCalls}|ConvertTo-Json -Compress -Depth 10))
}
"""
        bootstrap = (
            '$s=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd()));'
            '& ([scriptblock]::Create($s))')
        result = subprocess.run([_PWSH, '-NoProfile', '-NonInteractive', '-Command', bootstrap],
                                input=base64.b64encode(text.encode()).decode(),
                                text=True, capture_output=True, timeout=30)
        audits = [line[len('AUDIT='):] for line in result.stdout.splitlines() if line.startswith('AUDIT=')]
        self.assertEqual(len(audits), 1, result.stdout + result.stderr)
        return result, json.loads(audits[0])

    def test_readonly_ready_and_pci_override_remain_valid(self):
        result, audit = self.execute(self.fixture(), runtime=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('OSDisk:BusType:NVMe', result.stdout)
        self.assertEqual((audit['writes'], audit['flushes']), (0, 0))

    def test_dryrun_reports_all_repairs_without_applying_them_even_with_fix(self):
        for fix in (False, True):
            with self.subTest(fix=fix):
                fixture = self.fixture(bus='SCSI', scExit=42, flushAllBad=True)
                first = 'HKLM:\\SYSTEM\\ControlSet001\\Services\\'
                second = 'HKLM:\\SYSTEM\\ControlSet002\\Services\\'
                del fixture['reg'][first + 'stornvme']['Start']
                fixture['reg'][first + 'stornvme\\Parameters']['IoTimeoutValue'] = '240'
                fixture['reg'][first + 'stornvme\\Parameters\\PnpInterface']['5'] = 0
                fixture['reg'][second + 'pci']['Start'] = 3
                for driver in ('stornvme', 'vpci'):
                    fixture['reg'][second + driver + '\\StartOverride'] = {'0': 3}
                del fixture['reg'][second + 'stornvme\\Parameters']
                del fixture['reg'][second + 'stornvme\\Parameters\\PnpInterface']
                result, audit = self.execute(fixture, fix=fix, dry_run=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn('NVME_WINDOWS_PREPARATION_RESULT:DRYRUN', result.stdout)
                self.assertNotIn('NVME_WINDOWS_PREPARATION_RESULT:READY', result.stdout)
                for path, action in (
                        (first + 'stornvme', 'Start=0'),
                        (first + 'stornvme\\Parameters', 'IoTimeoutValue=240'),
                        (first + 'stornvme\\Parameters\\PnpInterface', '5=1'),
                        (second + 'pci', 'Start=0'),
                        (second + 'stornvme\\StartOverride', 'remove'),
                        (second + 'vpci\\StartOverride', 'remove'),
                        *((second + 'stornvme\\Parameters', f'{name}={value}')
                          for name, value in (('IoTimeoutValue', 240), ('BusType', 17),
                                              ('StorageSupportedFeatures', 3)))):
                    self.assertTrue(any(path in line and action in line for line in result.stdout.splitlines()),
                                    f'Missing preview for {path}: {action}\n{result.stdout}')
                self.assertEqual(audit['reg'], fixture['reg'])
                self.assertEqual((audit['writes'], audit['flushes'], audit['scCalls']), (0, 0, 0))

    def test_dryrun_ready_guest_does_not_plan_repairs_or_require_nvme_boot(self):
        fixture = self.fixture(bus='SCSI')
        result, audit = self.execute(fixture, dry_run=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('NVME_WINDOWS_PREPARATION_RESULT:DRYRUN', result.stdout)
        self.assertNotIn('Would ', result.stdout)
        self.assertNotIn('OSDisk:BusType:NVMe', result.stdout)
        self.assertEqual(audit['reg'], fixture['reg'])
        self.assertEqual((audit['writes'], audit['flushes'], audit['scCalls']), (0, 0, 0))

    def test_dryrun_complete_three_controlset_plan_fits_runcommand_output_limit(self):
        fixture = self.fixture(
            controlSets=['ControlSet001', 'ControlSet002', 'ControlSet003'],
            registryRoot='Microsoft.PowerShell.Core\\Registry::HKEY_LOCAL_MACHINE\\SYSTEM')
        for path in list(fixture['reg']):
            if '\\Parameters' in path:
                del fixture['reg'][path]
            elif path.endswith(('stornvme', 'vpci', 'pci')):
                fixture['reg'][path]['Start'] = 3
                if not path.endswith('\\pci'):
                    fixture['reg'][path + '\\StartOverride'] = {'0': 3}
        result, audit = self.execute(fixture, dry_run=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        guest_lines = [line for line in result.stdout.splitlines() if not line.startswith('AUDIT=')]
        guest_output = ('\r\n'.join(guest_lines) + '\r\n').encode('utf-8')
        self.assertLessEqual(len(guest_output), 4096)
        self.assertEqual(sum('[DRYRUN] Would ' in line for line in guest_lines), 27)
        self.assertIn(b'stornvme:DriverFile:OK', guest_output)
        self.assertIn(b'NVME_WINDOWS_PREPARATION_RESULT:DRYRUN', guest_output)
        self.assertEqual(audit['reg'], fixture['reg'])
        self.assertEqual((audit['writes'], audit['flushes'], audit['scCalls']), (0, 0, 0))

    def test_dryrun_rejects_missing_prerequisites_and_unreadable_registry(self):
        for blocker in ('driver', 'controlsets', 'service', 'permissions'):
            with self.subTest(blocker=blocker):
                fixture = self.fixture()
                path = 'HKLM:\\SYSTEM\\ControlSet002\\Services\\pci'
                if blocker == 'driver':
                    fixture['driver'] = False
                elif blocker == 'controlsets':
                    fixture['controlSets'] = []
                elif blocker == 'service':
                    del fixture['reg'][path]
                else:
                    fixture['failReadPath'] = path
                result, audit = self.execute(fixture, fix=True, dry_run=True)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn('NVME_WINDOWS_PREPARATION_RESULT:FAILED', result.stdout)
                self.assertNotIn('NVME_WINDOWS_PREPARATION_RESULT:DRYRUN', result.stdout)
                self.assertNotIn('NVME_WINDOWS_PREPARATION_RESULT:READY', result.stdout)
                self.assertEqual(audit['reg'], fixture['reg'])
                self.assertEqual((audit['writes'], audit['flushes'], audit['scCalls']), (0, 0, 0))

    def test_no_controlsets_refuses_preparation_before_service_or_registry_writes(self):
        for fix in (False, True):
            with self.subTest(fix=fix):
                result, audit = self.execute(self.fixture(controlSets=[]), fix=fix)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn('No Windows ControlSets were found', result.stdout)
                self.assertNotIn('NVME_WINDOWS_PREPARATION_RESULT:READY', result.stdout)
                self.assertEqual((audit['writes'], audit['flushes'], audit['scCalls']), (0, 0, 0))

    def test_runtime_requires_one_nvme_boot_disk_not_a_data_disk(self):
        for disks, succeeds in (
                ([], False),
                ([{'IsBoot': False, 'BusType': 'NVMe'}], False),
                ([{'IsBoot': True, 'BusType': 'NVMe'}, {'IsBoot': True, 'BusType': 'NVMe'}], False),
                ([{'IsBoot': True, 'BusType': 'SCSI'}, {'IsBoot': False, 'BusType': 'NVMe'}], False),
                ([{'IsBoot': True, 'BusType': 17}, {'IsBoot': False, 'BusType': 'SCSI'}], True)):
            with self.subTest(disks=disks):
                result, audit = self.execute(self.fixture(disks=disks), runtime=True)
                self.assertEqual(result.returncode == 0, succeeds, result.stdout + result.stderr)
                self.assertEqual('NVME_WINDOWS_PREPARATION_RESULT:READY' in result.stdout, succeeds)
                self.assertEqual('OSDisk:BusType:NVMe' in result.stdout, succeeds)
                self.assertEqual((audit['writes'], audit['flushes'], audit['scCalls']), (0, 0, 0))

    def test_missing_binary_and_wrong_parameters_are_not_ready(self):
        for scenario in ('driver', 'parameters', 'pci', 'kind', 'runtime'):
            with self.subTest(scenario=scenario):
                fixture = self.fixture()
                root = 'HKLM:\\SYSTEM\\ControlSet002\\Services\\'
                if scenario == 'driver':
                    fixture['driver'] = False
                elif scenario == 'parameters':
                    del fixture['reg'][root + 'stornvme\\Parameters']
                elif scenario == 'pci':
                    fixture['reg'][root + 'pci']['Start'] = 3
                elif scenario == 'kind':
                    fixture['reg'][root + 'stornvme\\Parameters']['IoTimeoutValue'] = '240'
                else:
                    fixture['bus'] = 'SCSI'
                result, audit = self.execute(fixture, runtime=True)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertNotIn('NVME_WINDOWS_PREPARATION_RESULT:READY', result.stdout)
                self.assertEqual((audit['writes'], audit['flushes']), (0, 0))

    def test_fix_sets_all_parameters_flushes_and_preserves_pci_override(self):
        fixture = self.fixture()
        for cs in ('ControlSet001', 'ControlSet002'):
            root = f'HKLM:\\SYSTEM\\{cs}\\Services\\'
            for driver in ('stornvme', 'vpci', 'pci'):
                fixture['reg'][root + driver]['Start'] = 3
            fixture['reg'][root + 'stornvme\\StartOverride'] = {'0': 3}
            fixture['reg'][root + 'vpci\\StartOverride'] = {'0': 3}
            del fixture['reg'][root + 'stornvme\\Parameters']
            del fixture['reg'][root + 'stornvme\\Parameters\\PnpInterface']
        result, audit = self.execute(fixture, fix=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('SYSTEM:RegistryFlush:OK', result.stdout)
        for cs in ('ControlSet001', 'ControlSet002'):
            root = f'HKLM:\\SYSTEM\\{cs}\\Services\\'
            self.assertEqual(audit['reg'][root + 'stornvme\\Parameters']['IoTimeoutValue'], 240)
            self.assertEqual(audit['reg'][root + 'pci']['Start'], 0)
            self.assertEqual(audit['reg'][root + 'pci\\StartOverride']['0'], 3)

    def test_flush_fallback_must_succeed_and_readback_must_match(self):
        for options, succeeds in (
                ({'flushRootBad': True}, True),
                ({'flushAllBad': True}, False),
                ({'noopSet': True}, False),
                ({'scExit': 42}, False)):
            with self.subTest(options=options):
                fixture = self.fixture(**options)
                fixture['reg']['HKLM:\\SYSTEM\\ControlSet002\\Services\\pci']['Start'] = 3
                result, _ = self.execute(fixture, fix=True)
                self.assertEqual(result.returncode == 0, succeeds, result.stdout + result.stderr)
                self.assertEqual('NVME_WINDOWS_PREPARATION_RESULT:READY' in result.stdout, succeeds)
