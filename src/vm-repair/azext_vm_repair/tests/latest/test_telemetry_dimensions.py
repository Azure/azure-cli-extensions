# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import gc
import unittest
from unittest.mock import Mock, patch

from azext_vm_repair import custom, telemetry
from azext_vm_repair.command_helper_class import command_helper, script_data


RESOURCE_DIMENSIONS = {
    'os_family': 'windows',
    'vm_size': 'Standard_D2ds_v6',
    'disk_controller_type': 'NVMe',
    'repair_vm_disk_controller_type': 'SCSI',
    'hyperv_generation': 'V2'
}


class ResourceContextOnlyHelper(command_helper):
    def __del__(self):
        pass


class TelemetryDimensionTests(unittest.TestCase):

    def setUp(self):
        self.logger = Mock()

    def _track_generic(self, **resource_context):
        telemetry._track_command_telemetry(
            self.logger, 'vm repair create', {}, 'SUCCESS', '', '', '', 1.0,
            'subscription', {}, **resource_context)

    @patch.object(telemetry.tc, 'flush')
    @patch.object(telemetry.tc, 'track_event')
    def test_dimensions_present(self, track_event, _):
        self._track_generic(**RESOURCE_DIMENSIONS)

        properties = track_event.call_args.args[1]
        for name, value in RESOURCE_DIMENSIONS.items():
            self.assertEqual(value, properties[name])

    @patch.object(telemetry.tc, 'flush')
    @patch.object(telemetry.tc, 'track_event')
    def test_dimensions_default_none(self, track_event, _):
        self._track_generic()

        properties = track_event.call_args.args[1]
        for name in RESOURCE_DIMENSIONS:
            self.assertIn(name, properties)
            self.assertIsNone(properties[name])

    @patch.object(telemetry.tc, 'flush')
    @patch.object(telemetry.tc, 'track_event')
    def test_all_event_types_include_dimensions(self, track_event, _):
        telemetry._track_run_command_telemetry(
            self.logger, 'vm repair run', {}, 'SUCCESS', '', '', '', 1.0,
            'subscription', {}, 'run-id', 'SUCCESS', '', 0.5,
            **RESOURCE_DIMENSIONS)
        telemetry._track_command_telemetry_repair_and_restore(
            self.logger, 'vm repair repair-and-restore', 'SUCCESS', '', '', '',
            1.0, 'subscription', **RESOURCE_DIMENSIONS)

        self.assertEqual(2, track_event.call_count)
        for call in track_event.call_args_list:
            properties = call.args[1]
            for name, value in RESOURCE_DIMENSIONS.items():
                self.assertEqual(value, properties[name])

    @patch.object(telemetry.tc, 'flush')
    @patch.object(telemetry.tc, 'track_event')
    def test_quality_dimensions_present(self, track_event, _):
        telemetry._track_run_command_telemetry(
            self.logger, 'vm repair run', {}, 'SUCCESS', '', '', '', 1.0,
            'subscription', {}, 'run-id', 'ERROR', 'script failed', 0.5,
            invocation_id='invocation-id', failure_owner='REPAIR_SCRIPT',
            has_diagnostic=True, warning_count=2,
            warning_codes=['FIRST_WARNING', 'SECOND_WARNING'],
            script_source='PREVIEW')

        properties = track_event.call_args.args[1]
        self.assertEqual('invocation-id', properties['invocation_id'])
        self.assertEqual('REPAIR_SCRIPT', properties['failure_owner'])
        self.assertTrue(properties['has_diagnostic'])
        self.assertEqual(2, properties['warning_count'])
        self.assertEqual('["FIRST_WARNING", "SECOND_WARNING"]', properties['warning_codes'])
        self.assertEqual('PREVIEW', properties['script_source'])

    @patch.object(telemetry.tc, 'flush')
    @patch.object(telemetry.tc, 'track_event')
    def test_no_customer_content(self, track_event, _):
        self._track_generic(**RESOURCE_DIMENSIONS)

        properties = track_event.call_args.args[1]
        resource_shape = {name: properties[name] for name in RESOURCE_DIMENSIONS}
        serialized_shape = str(resource_shape)
        self.assertNotIn('customer-vm-name', serialized_shape)
        self.assertNotIn('customer-resource-group', serialized_shape)
        self.assertNotIn('customer-disk-name', serialized_shape)

    def test_set_resource_context_preserves_existing_values(self):
        helper = ResourceContextOnlyHelper.__new__(ResourceContextOnlyHelper)
        helper.os_family = None
        helper.vm_size = None
        helper.disk_controller_type = None
        helper.repair_vm_disk_controller_type = None
        helper.hyperv_generation = None

        helper.set_resource_context(
            os_family='linux', vm_size='Standard_D2ds_v6',
            disk_controller_type='NVMe', hyperv_generation='V2')
        helper.set_resource_context(repair_vm_disk_controller_type='SCSI')

        self.assertEqual('linux', helper.os_family)
        self.assertEqual('Standard_D2ds_v6', helper.vm_size)
        self.assertEqual('NVMe', helper.disk_controller_type)
        self.assertEqual('SCSI', helper.repair_vm_disk_controller_type)
        self.assertEqual('V2', helper.hyperv_generation)

    @patch('azext_vm_repair.command_helper_class.get_subscription_id', return_value='subscription')
    @patch('azext_vm_repair.command_helper_class._track_command_telemetry_repair_and_restore')
    @patch('azext_vm_repair.command_helper_class._track_command_telemetry')
    @patch('azext_vm_repair.command_helper_class._track_run_command_telemetry')
    def test_run_command_emits_once(self, track_run, track_generic, track_repair_and_restore, _):
        helper = command_helper.__new__(command_helper)
        helper.start_time = 0
        helper.logger = self.logger
        helper.cmd = Mock()
        helper.command_name = 'vm repair run'
        helper.command_params = {'run_id': 'linux-alar2'}
        helper.status = 'SUCCESS'
        helper.message = ''
        helper.error_message = ''
        helper.error_stack_trace = ''
        helper.return_dict = {}
        helper.warnings = ['advisory warning']
        helper.warning_codes = ['ADVISORY_WARNING']
        helper.nested_script_failed = False
        helper.nested_script_diagnostic = None
        helper.invocation_id = 'invocation-id'
        helper.is_verbose = True
        helper.script = script_data()
        helper.os_family = 'linux'
        helper.vm_size = 'Standard_D2ds_v6'
        helper.disk_controller_type = 'NVMe'
        helper.repair_vm_disk_controller_type = 'SCSI'
        helper.hyperv_generation = 'V2'

        del helper
        gc.collect()

        track_run.assert_called_once()
        self.assertEqual('invocation-id', track_run.call_args.kwargs['invocation_id'])
        self.assertIsNone(track_run.call_args.kwargs['failure_owner'])
        self.assertFalse(track_run.call_args.kwargs['has_diagnostic'])
        self.assertEqual(1, track_run.call_args.kwargs['warning_count'])
        self.assertEqual(['ADVISORY_WARNING'], track_run.call_args.kwargs['warning_codes'])
        self.assertEqual('DEFAULT', track_run.call_args.kwargs['script_source'])
        track_generic.assert_not_called()
        track_repair_and_restore.assert_not_called()

    @patch('azext_vm_repair.command_helper_class.get_subscription_id', return_value='subscription')
    @patch('azext_vm_repair.command_helper_class._track_run_command_telemetry')
    def test_run_script_failure_is_owned_by_repair_script(self, track_run, _):
        helper = command_helper.__new__(command_helper)
        helper.start_time = 0
        helper.logger = self.logger
        helper.cmd = Mock()
        helper.command_name = 'vm repair run'
        helper.command_params = {'run_id': 'linux-alar2', 'preview': 'preview-url'}
        helper.status = 'SUCCESS'
        helper.message = ''
        helper.error_message = ''
        helper.error_stack_trace = ''
        helper.return_dict = {}
        helper.warnings = []
        helper.warning_codes = []
        helper.nested_script_failed = False
        helper.nested_script_diagnostic = None
        helper.invocation_id = 'invocation-id'
        helper.is_verbose = True
        helper.script = script_data()
        helper.script.run_id = 'linux-alar2'
        helper.script.status = 'ERROR'
        helper.script.output = 'script failed'
        helper.os_family = None
        helper.vm_size = None
        helper.disk_controller_type = None
        helper.repair_vm_disk_controller_type = None
        helper.hyperv_generation = None

        del helper
        gc.collect()

        self.assertEqual('REPAIR_SCRIPT', track_run.call_args.kwargs['failure_owner'])
        self.assertTrue(track_run.call_args.kwargs['has_diagnostic'])
        self.assertEqual('PREVIEW', track_run.call_args.kwargs['script_source'])

    @patch('azext_vm_repair.command_helper_class.get_subscription_id', return_value='subscription')
    @patch('azext_vm_repair.command_helper_class._track_run_command_telemetry')
    def test_run_failure_without_error_entry_uses_log_diagnostic(self, track_run, _):
        for diagnostic, expected in (('mount failed', True), ('', False)):
            with self.subTest(diagnostic=diagnostic):
                helper = command_helper.__new__(command_helper)
                helper.start_time = 0
                helper.logger = self.logger
                helper.cmd = Mock()
                helper.command_name = 'vm repair run'
                helper.command_params = {'run_id': 'linux-alar2'}
                helper.status = 'SUCCESS'
                helper.message = ''
                helper.error_message = ''
                helper.error_stack_trace = ''
                helper.return_dict = {}
                helper.warnings = []
                helper.warning_codes = []
                helper.nested_script_failed = False
                helper.nested_script_diagnostic = None
                helper.invocation_id = 'invocation-id'
                helper.is_verbose = True
                helper.script = script_data()
                helper.script.run_id = 'linux-alar2'
                helper.script.status = 'ERROR'
                helper.script.output = ''
                helper.script.diagnostic = diagnostic
                helper.os_family = None
                helper.vm_size = None
                helper.disk_controller_type = None
                helper.repair_vm_disk_controller_type = None
                helper.hyperv_generation = None

                del helper
                gc.collect()

                self.assertEqual('REPAIR_SCRIPT', track_run.call_args.kwargs['failure_owner'])
                self.assertEqual(expected, track_run.call_args.kwargs['has_diagnostic'])

    @patch('azext_vm_repair.command_helper_class.get_subscription_id', return_value='subscription')
    @patch('azext_vm_repair.command_helper_class._track_command_telemetry_repair_and_restore')
    def test_combined_command_script_failure_is_owned_by_repair_script(self, track_combined, _):
        helper = command_helper.__new__(command_helper)
        helper.start_time = 0
        helper.logger = self.logger
        helper.cmd = Mock()
        helper.command_name = 'vm repair repair-and-restore'
        helper.command_params = {}
        helper.status = 'ERROR'
        helper.message = 'The fstab script returned an error.'
        helper.error_message = 'The fstab script returned an error.'
        helper.error_stack_trace = ''
        helper.return_dict = {}
        helper.warnings = ['advisory warning']
        helper.warning_codes = ['REPAIR_VM_NVME_ONLY']
        helper.invocation_id = 'invocation-id'
        helper.is_verbose = True
        helper.nested_script_failed = False
        helper.nested_script_diagnostic = None
        helper.os_family = None
        helper.vm_size = None
        helper.disk_controller_type = None
        helper.repair_vm_disk_controller_type = None
        helper.hyperv_generation = None

        helper.set_nested_script_failure('script failed')

        del helper
        gc.collect()

        kwargs = track_combined.call_args.kwargs
        self.assertEqual('REPAIR_SCRIPT', kwargs['failure_owner'])
        self.assertTrue(kwargs['has_diagnostic'])
        self.assertEqual(['REPAIR_VM_NVME_ONLY'], kwargs['warning_codes'])

    @patch('azext_vm_repair.command_helper_class.get_subscription_id', return_value='subscription')
    @patch('azext_vm_repair.command_helper_class._track_command_telemetry_repair_and_restore')
    def test_combined_command_without_script_failure_is_owned_by_command(self, track_combined, _):
        helper = command_helper.__new__(command_helper)
        helper.start_time = 0
        helper.logger = self.logger
        helper.cmd = Mock()
        helper.command_name = 'vm repair repair-and-restore'
        helper.command_params = {}
        helper.status = 'ERROR'
        helper.message = 'restore failed'
        helper.error_message = ''
        helper.error_stack_trace = ''
        helper.return_dict = {}
        helper.warnings = []
        helper.warning_codes = []
        helper.invocation_id = 'invocation-id'
        helper.is_verbose = True
        helper.nested_script_failed = False
        helper.nested_script_diagnostic = None
        helper.os_family = None
        helper.vm_size = None
        helper.disk_controller_type = None
        helper.repair_vm_disk_controller_type = None
        helper.hyperv_generation = None

        del helper
        gc.collect()

        self.assertEqual('VM_REPAIR_COMMAND', track_combined.call_args.kwargs['failure_owner'])


    @patch('azext_vm_repair.command_helper_class.get_subscription_id', return_value='subscription')
    @patch('azext_vm_repair.command_helper_class._track_command_telemetry_repair_and_restore')
    def test_combined_command_lookup_failure_has_owner_and_diagnostic(self, track_combined, _):
        helper = command_helper.__new__(command_helper)
        helper.start_time = 0
        helper.logger = self.logger
        helper.cmd = Mock()
        helper.command_name = 'vm repair repair-and-restore'
        helper.command_params = {}
        helper.status = 'ERROR'
        helper.message = "The repair script completed, but the repair VM could not be looked up."
        helper.error_message = 'vm show failed'
        helper.error_stack_trace = 'Traceback'
        helper.return_dict = {}
        helper.warnings = ['create warning']
        helper.warning_codes = ['ADVISORY_WARNING']
        helper.invocation_id = 'invocation-id'
        helper.is_verbose = True
        helper.nested_script_failed = False
        helper.nested_script_diagnostic = None
        helper.os_family = None
        helper.vm_size = None
        helper.disk_controller_type = None
        helper.repair_vm_disk_controller_type = None
        helper.hyperv_generation = None

        del helper
        gc.collect()

        kwargs = track_combined.call_args.kwargs
        self.assertEqual('VM_REPAIR_COMMAND', kwargs['failure_owner'])
        self.assertTrue(kwargs['has_diagnostic'])
        self.assertEqual(1, kwargs['warning_count'])


class SourceResourceContextTests(unittest.TestCase):

    def setUp(self):
        self.command = ResourceContextOnlyHelper.__new__(ResourceContextOnlyHelper)
        self.command.os_family = None
        self.command.vm_size = None
        self.command.disk_controller_type = None
        self.command.repair_vm_disk_controller_type = None
        self.command.hyperv_generation = None

    @staticmethod
    def _vm_without_controller():
        """AAZ VM output without diskControllerType, as returned by older API shapes."""
        return {
            'id': '/subscriptions/s/resourceGroups/rg/providers/Microsoft.Compute/virtualMachines/vm',
            'storageProfile': {'osDisk': {'osType': 'Windows'}},
            'hardwareProfile': {'vmSize': 'Standard_D2ds_v6'}
        }

    @patch('azext_vm_repair.repair_utils._call_az_command', return_value='NVMe\n')
    def test_controller_uses_arm_fallback_when_aaz_output_omits_field(self, call_az):
        custom._set_source_resource_context(self.command, self._vm_without_controller())

        self.assertEqual('NVMe', self.command.disk_controller_type)
        self.assertEqual('Standard_D2ds_v6', self.command.vm_size)
        call_az.assert_called_once()

    @patch('azext_vm_repair.repair_utils._call_az_command', side_effect=Exception('ARM unavailable'))
    def test_controller_fallback_failure_does_not_raise(self, call_az):
        custom._set_source_resource_context(self.command, self._vm_without_controller())

        self.assertIsNone(self.command.disk_controller_type)
        self.assertEqual('windows', self.command.os_family)

    @patch('azext_vm_repair.repair_utils._call_az_command')
    def test_supplied_controller_skips_extra_arm_call(self, call_az):
        custom._set_source_resource_context(
            self.command, self._vm_without_controller(), disk_controller_type='SCSI')

        self.assertEqual('SCSI', self.command.disk_controller_type)
        call_az.assert_not_called()


if __name__ == '__main__':
    unittest.main()
