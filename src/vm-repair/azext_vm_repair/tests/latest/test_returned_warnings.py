# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------
import unittest
from unittest import mock

from azext_vm_repair import custom
from azext_vm_repair.command_helper_class import command_helper, script_data
from azext_vm_repair.repair_utils import NVME_ONLY_REPAIR_VM_WARNING, _script_failure_diagnostic


class TestCommandHelper(command_helper):
    """Command helper without progress reporting or telemetry teardown."""

    instances = []

    def __init__(self, logger, cmd, command_name):
        self.logger = logger
        self.command_name = command_name
        self.message = ''
        self.error_message = ''
        self.error_stack_trace = ''
        self.status = ''
        self.return_dict = {}
        self.warnings = []
        self.warning_codes = []
        self.nested_script_failed = False
        self.nested_script_diagnostic = None
        self.script = script_data()
        self.os_family = None
        self.vm_size = None
        self.disk_controller_type = None
        self.repair_vm_disk_controller_type = None
        self.hyperv_generation = None
        TestCommandHelper.instances.append(self)

    def __del__(self):
        pass

    def set_resource_context(self, **kwargs):
        pass


class ReturnedWarningsTest(unittest.TestCase):

    # The NVMe-only repair VM warning reached the operator on stderr but never entered the returned
    # JSON, so an automated caller could not tell that the repair VM it just created is one several
    # repair scripts cannot find a disk on.
    def _helper(self):
        helper = TestCommandHelper(mock.MagicMock(), None, 'vm repair create')
        helper.status = 'SUCCESS'
        helper.message = 'done'
        return helper

    def test_no_warnings_key_when_nothing_was_raised(self):
        helper = self._helper()
        self.assertNotIn('warnings', helper.init_return_dict())

    def test_warnings_are_returned_when_raised(self):
        helper = self._helper()
        helper.warnings.append('The repair VM size only supports NVMe.')
        returned = helper.init_return_dict()
        self.assertEqual(['The repair VM size only supports NVMe.'], returned['warnings'])
        self.assertNotIn('warning_codes', returned)

    def test_returned_warnings_are_a_copy(self):
        helper = self._helper()
        helper.warnings.append('first')
        returned = helper.init_return_dict()['warnings']
        returned.append('second')
        self.assertEqual(['first'], helper.warnings)


@mock.patch('azext_vm_repair.custom.command_helper', TestCommandHelper)
class CreateWarningsTest(unittest.TestCase):

    def test_nvme_warning_is_returned_by_create(self):
        source_vm = {
            'storageProfile': {'osDisk': {'name': 'source-osdisk'}},
            'hardwareProfile': {'vmSize': 'Standard_D2ds_v6'},
            'tags': {},
            'location': 'westus2'
        }
        warning = NVME_ONLY_REPAIR_VM_WARNING
        TestCommandHelper.instances = []

        with mock.patch('azext_vm_repair.custom.get_vm_by_aaz', side_effect=[source_vm, mock.MagicMock()]), \
                mock.patch('azext_vm_repair.custom._is_linux_os_aaz', return_value=False), \
                mock.patch('azext_vm_repair.custom._is_gen2', return_value=True), \
                mock.patch('azext_vm_repair.custom._fetch_source_disk_controller_type', return_value='NVMe'), \
                mock.patch('azext_vm_repair.custom._set_source_resource_context'), \
                mock.patch('azext_vm_repair.custom._uses_managed_disk', return_value=True), \
                mock.patch('azext_vm_repair.custom._fetch_architecture', return_value='x64'), \
                mock.patch('azext_vm_repair.custom._fetch_compatible_windows_os_urn', return_value='image'), \
                mock.patch('azext_vm_repair.custom._fetch_compatible_sku', return_value='Standard_D2ds_v6'), \
                mock.patch('azext_vm_repair.custom._fetch_sku_disk_controller_types', return_value=['NVMe']), \
                mock.patch('azext_vm_repair.custom._select_repair_disk_controller_type', return_value=(None, 'warning', warning)), \
                mock.patch('azext_vm_repair.custom._check_existing_rg', side_effect=RuntimeError('stop after warning')), \
                mock.patch('azext_vm_repair.custom._clean_up_resources'):
            result = custom.create(
                mock.MagicMock(), 'source-vm', 'source-rg',
                repair_username='repair-user', repair_password='repair-password',
                repair_vm_name='repair-vm', copy_disk_name='disk-copy',
                repair_group_name='repair-rg')

        self.assertEqual([warning], result['warnings'])
        self.assertNotIn('warning_codes', result)
        self.assertEqual(['REPAIR_VM_NVME_ONLY'], TestCommandHelper.instances[0].warning_codes)

    def test_yes_deprecation_warning_is_returned_by_create(self):
        TestCommandHelper.instances = []
        with mock.patch('azext_vm_repair.custom.get_vm_by_aaz', side_effect=RuntimeError('stop after warning')), \
                mock.patch('azext_vm_repair.custom._clean_up_resources'):
            result = custom.create(mock.MagicMock(), 'source-vm', 'source-rg', yes=True)

        self.assertEqual(1, len(result['warnings']))
        self.assertIn('--yes parameter is deprecated', result['warnings'][0])
        self.assertEqual(['YES_PARAMETER_DEPRECATED'], TestCommandHelper.instances[0].warning_codes)


@mock.patch('azext_vm_repair.custom.command_helper', TestCommandHelper)
class NestedCommandWarningsTest(unittest.TestCase):

    def _run_nested_command(self, command, run_out=None, restore_out=None, create_warnings=None, **kwargs):
        TestCommandHelper.instances = []
        create_result = {
            'repair_vm_name': 'repair-vm',
            'copied_disk_name': 'disk-copy',
            'repair_resource_group': 'repair-rg',
            'warnings': ['create warning'] if create_warnings is None else create_warnings,
        }
        with mock.patch('azext_vm_repair.custom.get_vm_by_aaz', side_effect=RuntimeError('telemetry unavailable')), \
                mock.patch('azext_vm_repair.custom._check_existing_rg', return_value=False), \
                mock.patch('azext_vm_repair.custom.create', return_value=create_result), \
                mock.patch('azext_vm_repair.custom.run', return_value=run_out or {'script_status': 'SUCCESS'}), \
                mock.patch('azext_vm_repair.custom.restore', return_value=restore_out or {'status': 'SUCCESS'}), \
                mock.patch('azext_vm_repair.custom._clean_up_resources'), \
                mock.patch('azext_vm_repair.custom._call_az_command', return_value='repair-vm-id'):
            return command(mock.MagicMock(), 'source-vm', 'source-rg', **kwargs)

    def test_repair_and_restore_propagates_create_warnings(self):
        result = self._run_nested_command(custom.repair_and_restore)
        self.assertEqual(['create warning'], result['warnings'])

    def test_repair_button_propagates_create_and_deprecation_warnings(self):
        result = self._run_nested_command(custom.repair_button, button_command='fstab', yes=True)
        self.assertEqual(2, len(result['warnings']))
        self.assertIn('create warning', result['warnings'])
        self.assertTrue(any('--yes parameter is deprecated' in warning for warning in result['warnings']))

    def test_warning_codes_follow_warnings_through_nested_commands_without_being_returned(self):
        result = self._run_nested_command(
            custom.repair_button, button_command='fstab', yes=True,
            create_warnings=[NVME_ONLY_REPAIR_VM_WARNING, 'unclassified warning'])

        self.assertNotIn('warning_codes', result)
        self.assertEqual(
            ['YES_PARAMETER_DEPRECATED', 'REPAIR_VM_NVME_ONLY', 'ADVISORY_WARNING'],
            TestCommandHelper.instances[0].warning_codes)
        self.assertEqual(len(TestCommandHelper.instances[0].warnings),
                         len(TestCommandHelper.instances[0].warning_codes))

    def test_script_error_keeps_warnings_and_failure_details(self):
        for command, kwargs in ((custom.repair_and_restore, {}),
                                (custom.repair_button, {'button_command': 'fstab'})):
            with self.subTest(command=command.__name__):
                result = self._run_nested_command(
                    command, run_out={'script_status': 'ERROR', 'output': 'script failed'}, **kwargs)

                self.assertEqual('ERROR', result['status'])
                self.assertIn('script returned an error', result['error_message'])
                self.assertEqual(['create warning'], result['warnings'])

                helper = TestCommandHelper.instances[0]
                self.assertTrue(helper.nested_script_failed)
                self.assertEqual('script failed', helper.nested_script_diagnostic)

    def test_restore_error_keeps_warnings_and_failure_details(self):
        restore_out = {'status': 'ERROR', 'message': 'restore failed', 'error_message': 'detach failed'}
        for command, kwargs in ((custom.repair_and_restore, {}),
                                (custom.repair_button, {'button_command': 'fstab', 'yes': True})):
            with self.subTest(command=command.__name__):
                result = self._run_nested_command(command, restore_out=restore_out, **kwargs)

                self.assertEqual('ERROR', result['status'])
                self.assertEqual('restore failed', result['message'])
                self.assertEqual('detach failed', result['error_message'])
                self.assertIn('create warning', result['warnings'])
                self.assertFalse(TestCommandHelper.instances[0].nested_script_failed)

        # The child's own payload is not mutated.
        self.assertNotIn('warnings', restore_out)

    def test_run_exception_keeps_warnings(self):
        TestCommandHelper.instances = []
        create_result = {'repair_vm_name': 'repair-vm', 'copied_disk_name': 'disk-copy',
                         'repair_resource_group': 'repair-rg', 'warnings': ['create warning']}
        with mock.patch('azext_vm_repair.custom.get_vm_by_aaz', side_effect=RuntimeError('telemetry unavailable')), \
                mock.patch('azext_vm_repair.custom._check_existing_rg', return_value=False), \
                mock.patch('azext_vm_repair.custom.create', return_value=create_result), \
                mock.patch('azext_vm_repair.custom.run', side_effect=RuntimeError('run exploded')), \
                mock.patch('azext_vm_repair.custom._clean_up_resources'):
            result = custom.repair_and_restore(mock.MagicMock(), 'source-vm', 'source-rg')

        self.assertEqual('ERROR', result['status'])
        self.assertEqual(['create warning'], result['warnings'])

    def _run_with_failed_create(self, command, create_out, **kwargs):
        TestCommandHelper.instances = []
        mocks = {}
        with mock.patch('azext_vm_repair.custom.get_vm_by_aaz', side_effect=RuntimeError('telemetry unavailable')), \
                mock.patch('azext_vm_repair.custom._check_existing_rg', return_value=False), \
                mock.patch('azext_vm_repair.custom.create', return_value=create_out), \
                mock.patch('azext_vm_repair.custom.run') as run, \
                mock.patch('azext_vm_repair.custom.restore') as restore, \
                mock.patch('azext_vm_repair.custom._clean_up_resources') as cleanup, \
                mock.patch('azext_vm_repair.custom._call_az_command') as call_az:
            mocks.update(run=run, restore=restore, cleanup=cleanup, call_az=call_az)
            result = command(mock.MagicMock(), 'source-vm', 'source-rg', **kwargs)
        return result, mocks

    def test_create_failure_is_returned_without_key_error(self):
        # A failed create has no repair_vm_name / copied_disk_name / repair_resource_group; reading them raised KeyError.
        create_out = {'status': 'ERROR', 'message': 'Repair create failed. Cleaning up created resources.',
                      'error_message': 'sku not available', 'warnings': [NVME_ONLY_REPAIR_VM_WARNING]}
        for command, kwargs in ((custom.repair_and_restore, {}),
                                (custom.repair_button, {'button_command': 'fstab'})):
            with self.subTest(command=command.__name__):
                result, mocks = self._run_with_failed_create(command, create_out, **kwargs)

                self.assertEqual('ERROR', result['status'])
                self.assertEqual('Repair create failed. Cleaning up created resources.', result['message'])
                self.assertEqual('sku not available', result['error_message'])
                self.assertEqual([NVME_ONLY_REPAIR_VM_WARNING], result['warnings'])
                self.assertNotIn('warning_codes', result)

                # Nothing further runs, and create's own cleanup is not repeated.
                mocks['run'].assert_not_called()
                mocks['restore'].assert_not_called()
                mocks['cleanup'].assert_not_called()
                mocks['call_az'].assert_not_called()

                # Owned by vm-repair, with the warning code kept for telemetry.
                helper = TestCommandHelper.instances[0]
                self.assertEqual('ERROR', helper.status)
                self.assertFalse(helper.nested_script_failed)
                self.assertEqual(['REPAIR_VM_NVME_ONLY'], helper.warning_codes)

    def test_repair_button_create_failure_keeps_its_own_deprecation_warning(self):
        create_out = {'status': 'ERROR', 'message': 'create failed', 'error_message': 'boom'}

        result, _ = self._run_with_failed_create(
            custom.repair_button, create_out, button_command='fstab', yes=True)

        self.assertEqual('ERROR', result['status'])
        self.assertEqual(1, len(result['warnings']))
        self.assertIn('--yes parameter is deprecated', result['warnings'][0])
        self.assertEqual(['YES_PARAMETER_DEPRECATED'], TestCommandHelper.instances[0].warning_codes)

    def test_create_failure_without_details_still_reports_a_message(self):
        result, _ = self._run_with_failed_create(custom.repair_and_restore, {'status': 'ERROR'})

        self.assertEqual('ERROR', result['status'])
        self.assertTrue(result['message'])
        self.assertEqual(result['message'], result['error_message'])
        self.assertNotIn('warnings', result)

    def test_create_failure_does_not_mutate_the_child_payload(self):
        create_out = {'status': 'ERROR', 'message': 'create failed', 'error_message': 'boom'}

        self._run_with_failed_create(custom.repair_button, create_out, button_command='fstab', yes=True)

        self.assertNotIn('warnings', create_out)

    def test_successful_create_continues_to_the_run_step(self):
        # The new status check must not stop a create that did not fail.
        result = self._run_nested_command(custom.repair_and_restore)

        self.assertEqual(['create warning'], result['warnings'])
        self.assertEqual('SUCCESS', TestCommandHelper.instances[0].status)

    def test_repair_vm_lookup_failure_after_a_successful_script_is_returned(self):
        # The script already ran; a failed lookup used to escape as an exception with no parent status.
        for command, kwargs in ((custom.repair_and_restore, {}),
                                (custom.repair_button, {'button_command': 'fstab', 'yes': True})):
            with self.subTest(command=command.__name__):
                TestCommandHelper.instances = []
                create_result = {'repair_vm_name': 'repair-vm', 'copied_disk_name': 'disk-copy',
                                 'repair_resource_group': 'repair-rg', 'warnings': ['create warning']}
                with mock.patch('azext_vm_repair.custom.get_vm_by_aaz', side_effect=RuntimeError('telemetry unavailable')), \
                        mock.patch('azext_vm_repair.custom._check_existing_rg', return_value=False), \
                        mock.patch('azext_vm_repair.custom.create', return_value=create_result), \
                        mock.patch('azext_vm_repair.custom.run', return_value={'script_status': 'SUCCESS'}), \
                        mock.patch('azext_vm_repair.custom.restore') as restore, \
                        mock.patch('azext_vm_repair.custom._clean_up_resources') as cleanup, \
                        mock.patch('azext_vm_repair.custom._call_az_command', side_effect=RuntimeError('vm show failed')):
                    result = command(mock.MagicMock(), 'source-vm', 'source-rg', **kwargs)

                self.assertEqual('ERROR', result['status'])
                self.assertEqual('vm show failed', result['error_message'])
                self.assertIn("repair VM 'repair-vm'", result['message'])
                self.assertIn("'repair-rg'", result['message'])
                self.assertIn('az vm repair restore -n source-vm -g source-rg', result['message'])
                self.assertIn('create warning', result['warnings'])
                self.assertNotIn('warning_codes', result)

                # The repaired disk copy has not been swapped back, so nothing is restored or deleted.
                restore.assert_not_called()
                cleanup.assert_not_called()

                # Owned by vm-repair, with the diagnostics and the warning codes kept for telemetry.
                helper = TestCommandHelper.instances[0]
                self.assertEqual('ERROR', helper.status)
                self.assertFalse(helper.nested_script_failed)
                self.assertEqual('vm show failed', helper.error_message)
                self.assertIn('RuntimeError', helper.error_stack_trace)
                self.assertEqual(len(helper.warnings), len(helper.warning_codes))

    def test_successful_repair_vm_lookup_still_restores(self):
        result = self._run_nested_command(custom.repair_and_restore)

        self.assertEqual('SUCCESS', TestCommandHelper.instances[0].status)
        self.assertEqual(['create warning'], result['warnings'])

    def test_run_command_error_is_handled_without_script_status(self):
        # A failed `run` returns status ERROR and no script_status; reading it used to raise KeyError.
        run_out = {'status': 'ERROR', 'message': 'Repair run failed. Run ID not found.',
                   'error_message': 'no such run id', 'warnings': ['run warning']}
        for command, kwargs in ((custom.repair_and_restore, {}),
                                (custom.repair_button, {'button_command': 'fstab'})):
            with self.subTest(command=command.__name__):
                result = self._run_nested_command(command, run_out=run_out, **kwargs)

                self.assertEqual('ERROR', result['status'])
                self.assertEqual('Repair run failed. Run ID not found.', result['message'])
                self.assertEqual('no such run id', result['error_message'])
                self.assertEqual(['create warning', 'run warning'], result['warnings'])

                # Owned by vm-repair, not by the repair script, and the diagnostics are kept.
                helper = TestCommandHelper.instances[0]
                self.assertEqual('ERROR', helper.status)
                self.assertFalse(helper.nested_script_failed)

    def test_run_command_error_without_details_still_reports_a_message(self):
        result = self._run_nested_command(custom.repair_and_restore, run_out={'status': 'ERROR'})

        self.assertEqual('ERROR', result['status'])
        self.assertTrue(result['message'])
        self.assertEqual(result['message'], result['error_message'])

    def test_run_warnings_are_kept_on_success_with_their_codes(self):
        truncation = custom.LOG_CUTOFF_WARNING.format(vm_string='repair VM')
        result = self._run_nested_command(
            custom.repair_and_restore,
            run_out={'status': 'SUCCESS', 'script_status': 'SUCCESS', 'warnings': [truncation]})

        self.assertEqual(['create warning', truncation], result['warnings'])
        self.assertEqual(['ADVISORY_WARNING', 'RUN_LOG_TRUNCATED'],
                         TestCommandHelper.instances[0].warning_codes)

    def test_script_error_diagnostic_follows_the_run_rule(self):
        # Marker-only logs are not a diagnostic; any other log content is.
        cases = (
            ('markers only', {'output': '', 'logs': '[Log-Start 01/01/2026 00:00:00]\n[STATUS]::ERROR\n[Log-End 01/01/2026 00:00:01]C:\\log.txt'}, False),
            ('error output', {'output': 'script failed', 'logs': ''}, True),
            ('logs without an Error entry', {'output': '', 'logs': '[Log-Start 01/01/2026 00:00:00]\n[Info 01/01/2026 00:00:01] mounting failed\n[STATUS]::ERROR'}, True),
            ('plain output after the log start marker', {'output': '', 'logs': '[Log-Start 01/01/2026 00:00:00]\nmount failed\n[STATUS]::ERROR\n[Log-End 01/01/2026 00:00:01]C:\\log.txt'}, True),
        )
        for command, kwargs in ((custom.repair_and_restore, {}),
                                (custom.repair_button, {'button_command': 'fstab'})):
            for name, fields, expected in cases:
                with self.subTest(command=command.__name__, case=name):
                    self._run_nested_command(command, run_out=dict(script_status='ERROR', **fields), **kwargs)

                    helper = TestCommandHelper.instances[0]
                    self.assertTrue(helper.nested_script_failed)
                    self.assertEqual(expected, bool(helper.nested_script_diagnostic))


class ScriptFailureDiagnosticTest(unittest.TestCase):

    def test_output_is_the_diagnostic_when_present(self):
        self.assertEqual('boom', _script_failure_diagnostic('boom', '[Info 01/01/2026 00:00:00] other'))

    def test_other_log_content_is_used_without_an_error_entry(self):
        diagnostic = _script_failure_diagnostic(
            '', '[Log-Start 01/01/2026 00:00:00]\n[Warning 01/01/2026 00:00:01] disk offline\n[STATUS]::ERROR')

        self.assertEqual('[Warning 01/01/2026 00:00:01] disk offline', diagnostic)

    def test_markers_alone_are_not_a_diagnostic(self):
        self.assertEqual('', _script_failure_diagnostic(
            '  ', '[Log-Start 01/01/2026 00:00:00]\n[STATUS]::ERROR\n[Log-End 01/01/2026 00:00:01]C:\\log.txt'))

    def test_nothing_returned_is_not_a_diagnostic(self):
        self.assertEqual('', _script_failure_diagnostic(None, None))
        self.assertEqual('', _script_failure_diagnostic('', ''))

    def test_plain_output_after_the_log_start_marker_is_kept(self):
        # The parser keeps unstructured output in the same entry as the preceding marker.
        diagnostic = _script_failure_diagnostic(
            '', '[Log-Start 01/01/2026 00:00:00]\nmount failed\n[STATUS]::ERROR\n[Log-End 01/01/2026 00:00:01]C:\\log.txt')

        self.assertEqual('mount failed', diagnostic)

    def test_plain_output_on_the_same_line_as_the_marker_is_kept(self):
        self.assertEqual(
            'inline failure',
            _script_failure_diagnostic('', '[Log-Start 01/01/2026 00:00:00] inline failure\n[STATUS]::ERROR'))

    def test_marker_text_is_stripped_but_all_following_lines_are_kept(self):
        diagnostic = _script_failure_diagnostic(
            '', '[Log-Start 01/01/2026 00:00:00]\nfirst line\nsecond line\n[STATUS]::ERROR')

        self.assertNotIn('Log-Start', diagnostic)
        self.assertNotIn('[STATUS]', diagnostic)
        self.assertEqual('first line\nsecond line', diagnostic)

    def test_text_after_the_status_marker_is_kept(self):
        self.assertEqual(
            'cleanup failed',
            _script_failure_diagnostic('', '[Log-Start 01/01/2026 00:00:00]\n[STATUS]::ERROR cleanup failed'))

    def test_log_path_after_the_log_end_marker_is_not_a_diagnostic(self):
        self.assertEqual('', _script_failure_diagnostic(
            '', '[Log-Start 01/01/2026 00:00:00]\n[STATUS]::ERROR\n[Log-End 01/01/2026 00:00:01]C:\\Users\\Public\\log.txt'))

    def test_plain_output_before_any_marker_is_kept(self):
        self.assertEqual('early failure', _script_failure_diagnostic('', 'early failure\n[STATUS]::ERROR'))

    def test_structured_entries_and_plain_output_are_both_kept(self):
        diagnostic = _script_failure_diagnostic(
            '', '[Log-Start 01/01/2026 00:00:00]\nplain failure\n[Info 01/01/2026 00:00:01] structured failure\n[STATUS]::ERROR')

        self.assertEqual('plain failure\n[Info 01/01/2026 00:00:01] structured failure', diagnostic)


@mock.patch('azext_vm_repair.custom.command_helper', TestCommandHelper)
class RunWarningsTest(unittest.TestCase):

    def _run(self, stdout, run_on_repair=False):
        TestCommandHelper.instances = []
        source_vm = {'storageProfile': {'osDisk': {'osType': 'Windows'}}}
        with mock.patch('azext_vm_repair.custom.get_vm_by_aaz', return_value=source_vm), \
                mock.patch('azext_vm_repair.custom._is_linux_os_aaz', return_value=False), \
                mock.patch('azext_vm_repair.custom._enrich_source_resource_context'), \
                mock.patch('azext_vm_repair.custom._enrich_repair_controller_context'), \
                mock.patch('azext_vm_repair.custom._fetch_run_script_path', return_value='src/windows/script.ps1'), \
                mock.patch('azext_vm_repair.custom._invoke_run_command', return_value=(stdout, '')):
            kwargs = {}
            if run_on_repair:
                kwargs = {'run_on_repair': True, 'repair_vm_id': '/subscriptions/s/resourceGroups/rg/providers/Microsoft.Compute/virtualMachines/vm'}
            return custom.run(mock.MagicMock(), 'source-vm', 'source-rg', run_id='script', **kwargs)

    def test_truncation_advisory_is_counted_returned_and_coded(self):
        result = self._run('[STATUS]::SUCCESS')

        self.assertEqual('SUCCESS', result['status'])
        self.assertEqual(1, len(result['warnings']))
        self.assertIn('Log file is too large', result['warnings'][0])
        self.assertIn('within the VM using', result['warnings'][0])
        self.assertEqual(['RUN_LOG_TRUNCATED'], TestCommandHelper.instances[0].warning_codes)
        self.assertNotIn('warning_codes', result)

    def test_truncation_advisory_names_the_repair_vm(self):
        result = self._run('[STATUS]::SUCCESS', run_on_repair=True)

        self.assertEqual('SUCCESS', result['status'])
        self.assertIn('within the repair VM using', result['warnings'][0])

    def test_no_advisory_when_the_log_start_marker_is_present(self):
        result = self._run('[Log-Start 01/01/2026 00:00:00]\n[STATUS]::SUCCESS')

        self.assertEqual('SUCCESS', result['status'])
        self.assertNotIn('warnings', result)
        self.assertEqual([], TestCommandHelper.instances[0].warning_codes)

    def test_failed_script_without_error_entry_keeps_log_diagnostic(self):
        stdout = '[Log-Start 01/01/2026 00:00:00]\n[Info 01/01/2026 00:00:01] mount failed\n[STATUS]::ERROR'

        result = self._run(stdout)

        script = TestCommandHelper.instances[0].script
        self.assertEqual('ERROR', result['script_status'])
        self.assertEqual('', result['output'])
        self.assertIn('mount failed', script.diagnostic)

    def test_failed_script_with_only_markers_has_no_diagnostic(self):
        self._run('[Log-Start 01/01/2026 00:00:00]\n[STATUS]::ERROR\n[Log-End 01/01/2026 00:00:01]C:\\log.txt')

        self.assertEqual('', TestCommandHelper.instances[0].script.diagnostic)

    def test_failed_script_with_plain_output_after_log_start_has_a_diagnostic(self):
        # A custom script can print plain output right after the start marker, with no Error entry.
        result = self._run('[Log-Start 01/01/2026 00:00:00]\nmount failed\n[STATUS]::ERROR\n[Log-End 01/01/2026 00:00:01]C:\\log.txt')

        self.assertEqual('ERROR', result['script_status'])
        self.assertEqual('', result['output'])
        self.assertEqual('mount failed', TestCommandHelper.instances[0].script.diagnostic)


if __name__ == '__main__':
    unittest.main()
