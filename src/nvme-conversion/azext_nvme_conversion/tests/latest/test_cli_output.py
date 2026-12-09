# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Verify actual CLI output without credentials, networking or Azure resources."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import io
import json
import logging
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from .test_nvme_conversion import _make_compute_client, _make_vm, _windows_success_message


class CliOutputTests(unittest.TestCase):
    def invoke(self, os_type, dry_run):
        from azure.cli.core import MainCommandsLoader, __version__, _session, get_default_cli
        from azext_nvme_conversion import NvmeConversionCommandsLoader

        class ExtensionOnlyLoader(MainCommandsLoader):
            def load_command_table(self, args):
                loader = NvmeConversionCommandsLoader(self.cli_ctx)
                self.command_table.update(loader.load_command_table(args))
                self.loaders = [loader]
                self.cmd_to_loader_map = {name: [loader] for name in self.command_table}
                return self.command_table

        client = _make_compute_client(_make_vm(os_type=os_type))
        client.virtual_machines.instance_view.side_effect = [
            SimpleNamespace(statuses=[SimpleNamespace(code='PowerState/running')]),
            SimpleNamespace(statuses=[SimpleNamespace(code='PowerState/deallocated')])]
        marker = 'DRYRUN' if dry_run else 'READY'
        message = (_windows_success_message(fix_os=True, dry_run=dry_run) if os_type == 'Windows'
                   else 'NVME_PREPARATION_RESULT:' + marker)
        if dry_run:
            message = '[DRYRUN] Would repair guest settings\n' + message
        client.virtual_machines.begin_run_command.return_value.result.return_value.value = [
            SimpleNamespace(message=message)]
        stdout, stderr = io.StringIO(), io.StringIO()
        loggers = {'': logging.getLogger(), **{
            name: value for name, value in logging.Logger.manager.loggerDict.items()
            if isinstance(value, logging.Logger)}}
        states = {name: (logger.handlers[:], logger.level, logger.disabled, logger.propagate)
                  for name, logger in loggers.items()}
        with tempfile.TemporaryDirectory(prefix='nvme-cli-output-') as directory:
            profile = {
                'id': '00000000-0000-0000-0000-000000000001', 'name': 'Offline fixture',
                'state': 'Enabled', 'tenantId': '00000000-0000-0000-0000-000000000002',
                'isDefault': True, 'environmentName': 'AzureCloud',
                'user': {'name': 'offline@example.invalid', 'type': 'user'}}
            Path(directory, 'azureProfile.json').write_text(
                json.dumps({'subscriptions': [profile]}), encoding='utf-8')
            Path(directory, 'versionCheck.json').write_text(json.dumps({
                'versions': {'core': {'local': __version__}}, 'update_time': ''}), encoding='utf-8')
            try:
                with ExitStack() as stack:
                    stack.enter_context(patch.dict(os.environ, {
                        'AZURE_CORE_COLLECT_TELEMETRY': 'false', 'AZURE_CORE_ONLY_SHOW_ERRORS': 'false'}))
                    stack.enter_context(patch('azure.cli.core._config.GLOBAL_CONFIG_DIR', directory))
                    for name in ('ACCOUNT', 'CONFIG', 'SESSION', 'INDEX', 'EXTENSION_INDEX',
                                 'HELP_INDEX', 'EXTENSION_HELP_INDEX', 'VERSIONS'):
                        stack.enter_context(patch.object(_session, name, type(getattr(_session, name))()))
                    stack.enter_context(patch(
                        'azext_nvme_conversion._client_factory.cf_compute', return_value=client))
                    network = stack.enter_context(patch(
                        'requests.sessions.Session.request', side_effect=AssertionError('Unexpected network request')))
                    connect = stack.enter_context(patch(
                        'socket.socket.connect', side_effect=AssertionError('Unexpected socket connection')))
                    stack.enter_context(redirect_stdout(stdout))
                    stack.enter_context(redirect_stderr(stderr))
                    cli = get_default_cli()
                    cli.commands_loader_cls = ExtensionOnlyLoader
                    arguments = [
                        'nvme-conversion', 'convert', '-g', 'rg1', '-n', 'testvm',
                        '--controller-type', 'NVMe', '--fix-os', '--start-vm', '--no-wait',
                        '--yes', '--output', 'json']
                    if dry_run:
                        arguments.append('--dry-run')
                    code = cli.invoke(arguments, out_file=stdout)
                    invocation_error = cli.result.error
                    network.assert_not_called()
                    connect.assert_not_called()
            finally:
                current = {'': logging.getLogger(), **{
                    name: value for name, value in logging.Logger.manager.loggerDict.items()
                    if isinstance(value, logging.Logger)}}
                for name, logger in current.items():
                    handlers, level, disabled, propagate = states.get(name, ([], logging.NOTSET, False, True))
                    for handler in logger.handlers[:]:
                        if handler not in handlers:
                            logger.removeHandler(handler)
                            handler.close()
                    logger.handlers = handlers
                    logger.setLevel(level)
                    logger.disabled = disabled
                    logger.propagate = propagate
        self.assertEqual(code, 0, stdout.getvalue() + stderr.getvalue() + repr(invocation_error))
        self.assertTrue(stdout.getvalue().strip(), 'CLI discarded the result:\n' + stderr.getvalue())
        return json.loads(stdout.getvalue()), stderr.getvalue(), client

    def test_dryrun_no_wait_keeps_json_and_visible_repair_report(self):
        for os_type in ('Linux', 'Windows'):
            with self.subTest(os_type=os_type):
                result, _, client = self.invoke(os_type, dry_run=True)
                self.assertEqual(result['status'], 'dry-run-complete')
                self.assertIn('[DRYRUN] Would repair guest settings', result['report'])
                from azext_nvme_conversion._format import convert_result_table_format
                rows = convert_result_table_format(result)
                self.assertTrue(any(row['Plan'] == '[DRYRUN] Would repair guest settings' for row in rows))
                client.virtual_machines.begin_deallocate.assert_not_called()
                client.disks.begin_update.assert_not_called()
                client.virtual_machines.begin_create_or_update.assert_not_called()
                client.virtual_machines.begin_start.assert_not_called()

    def test_no_wait_conversion_returns_pending_json_and_only_skips_start_wait(self):
        for os_type in ('Linux', 'Windows'):
            with self.subTest(os_type=os_type):
                result, _, client = self.invoke(os_type, dry_run=False)
                self.assertEqual(result['status'], 'succeeded')
                self.assertEqual(result[f'{os_type.lower()}PostBoot']['status'], 'pending')
                client.disks.begin_update.return_value.result.assert_called_once()
                client.virtual_machines.begin_create_or_update.return_value.result.assert_called_once()
                client.virtual_machines.begin_start.assert_called_once()
                client.virtual_machines.begin_start.return_value.result.assert_not_called()
                client.virtual_machines.begin_restart.assert_not_called()
