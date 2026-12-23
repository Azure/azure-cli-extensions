# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Verify Azure CLI registration, help, arguments, and delegation without launching a VM."""

import io
import json
import os
import shlex
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import yaml
from knack.util import CLIError
from azure.cli.core import get_default_cli

from azext_enclave import EnclaveCommandsLoader
from azext_enclave import custom
from azext_enclave._help import helps
from ._helpers import create_cli


class EnclaveCommandTest(unittest.TestCase):
    """Exercise the extension loader and public command-handler boundary."""

    def test_command_registration(self):
        """Keep the advertised command set stable while lifecycle implementations evolve."""
        loader = EnclaveCommandsLoader(cli_ctx=get_default_cli())
        command_table = loader.load_command_table([])
        self.assertEqual(set(command_table), {
            'enclave setup', 'enclave create', 'enclave launch', 'enclave destroy', 'enclave get-collateral'
        })

    def test_command_arguments(self):
        """Keep setup approval and lifecycle options scoped to the appropriate commands."""
        expected = {
            'enclave setup': {'yes'},
            'enclave create': {'cmd', 'dependency_bundle', 'application', 'init_script', 'app_cmd_line', 'workspace',
                               'output_file', 'memory_mib', 'signing_key', 'keep_intermediates', 'force', 'yes',
                               'release_policy_file'},
            'enclave launch': {'name_prefix', 'igvm', 'openvmm', 'timeout', 'allow_untested_runtime', 'force', 'yes'},
            'enclave destroy': {'name', 'timeout', 'discard_logs'},
            'enclave get-collateral': {'report_file', 'output_file', 'runtime_data_file', 'force'},
        }
        for command in expected:
            with self.subTest(command=command):
                cli = get_default_cli()
                cli.invocation = SimpleNamespace(data={'command_string': command})
                loader = EnclaveCommandsLoader(cli_ctx=cli)
                table = loader.load_command_table([])
                loader.load_arguments(command)
                table[command].load_arguments()
                self.assertEqual(set(table[command].arguments), expected[command])

    def test_command_help(self):
        """Validate help structure and advertised command examples without pinning prose."""
        for action in ('setup', 'create', 'launch', 'destroy', 'get-collateral'):
            command = 'enclave ' + action
            with self.subTest(command=command):
                help_text = yaml.safe_load(helps[command])
                self.assertEqual(help_text['type'], 'command')
                self.assertTrue(help_text['short-summary'].strip())
                self.assertTrue(help_text['examples'])
                cli = get_default_cli()
                cli.invocation = SimpleNamespace(data={'command_string': command})
                loader = EnclaveCommandsLoader(cli_ctx=cli)
                table = loader.load_command_table([])
                loader.load_arguments(command)
                table[command].load_arguments()
                arguments = table[command].arguments
                known_options = {option for arg in arguments.values() for option in arg.options_list}
                for example in help_text['examples']:
                    with self.subTest(example=example['name']):
                        tokens = shlex.split(example['text'])
                        if tokens[0] == 'sudo':
                            tokens = tokens[1:]
                        self.assertEqual(tokens[:3], ['az', 'enclave', action])
                        options = {token for token in tokens[3:] if token.startswith('-')}
                        self.assertFalse(options - known_options, 'Example uses unregistered options')
                        for name, argument in arguments.items():
                            if name != 'cmd' and argument.options.get('required'):
                                self.assertTrue(options.intersection(argument.options_list),
                                                'Example is missing required option: ' + name)

    def test_setup_delegation(self) -> None:
        """Keep host preparation separate from Python dependency installation."""
        with patch('azext_enclave._setup.setup_host', return_value={'status': 'ready'}) as setup:
            self.assertEqual(custom.setup_enclave(), {'status': 'ready'})
            setup.assert_called_once_with(False)
        with patch('azext_enclave._setup.setup_host', return_value={'status': 'ready'}) as setup:
            self.assertEqual(custom.setup_enclave(yes=True), {'status': 'ready'})
            setup.assert_called_once_with(True)
        with patch('azext_enclave._setup.setup_host', side_effect=OSError('cannot read os-release')):
            with self.assertRaisesRegex(CLIError, 'Unable to set up Enclave host.*cannot read os-release'):
                custom.setup_enclave()

    def test_lifecycle_results_hide_internal_state_without_mutating_it(self) -> None:
        """Return public launch state without changing the saved ownership data."""
        supervisor = {'pid': 123, 'start': '456', 'boot': 'boot-id', 'command': 'command-hash'}
        public = {
            'schema': 1, 'name': 'demo', 'status': 'running', 'igvm': 'demo.igvm',
            'igvm_sha256': 'image-hash',
            'vsock': {'socket': 'vsock.sock'},
            'rpc_socket': 'rpc.sock',
            'logs': {'openvmm': 'openvmm.log', 'supervisor': 'supervisor.log', 'com1': 'com1.log'},
            'instance_file': 'instance.json',
        }
        state = dict(public, directory='instance-directory',
                     openvmm='openvmm', openvmm_sha256='runtime-hash', supervisor=supervisor,
                     expected_logs=['com1.log'])
        original = state.copy()
        with patch('azext_enclave._lifecycle.launch', return_value=state):
            result = custom.launch_enclave('demo.igvm', 'demo')
        self.assertEqual(result, dict(public, supervisor_pid=123))
        self.assertEqual(state, original)
        self.assertIsNot(result, state)
        self.assertEqual(state['supervisor'], supervisor)

    def test_lifecycle_options_through_cli(self):
        """Exercise launch prefixes and explicit log discard through the CLI."""
        name = 'demo-01234567-89ab-4cde-8fab-0123456789ab'
        for prefix_args, prefix in (([], 'enclave'), (['--name-prefix', 'demo'], 'demo')):
            with self.subTest(prefix=prefix), tempfile.TemporaryDirectory() as directory:
                cli, output = create_cli(directory), io.StringIO()
                with patch('azext_enclave._lifecycle.launch', return_value={'name': name}) as launch:
                    code = cli.invoke(
                        ['enclave', 'launch', '--igvm', 'image.igvm', '--output', 'json'] + prefix_args,
                        out_file=output)
                self.assertEqual(code, 0, str(cli.result.error))
                self.assertEqual(json.loads(output.getvalue())['name'], name)
                launch.assert_called_once_with('image.igvm', prefix, 'openvmm', 120, False, False, False)
        with tempfile.TemporaryDirectory() as directory:
            cli, output = create_cli(directory), io.StringIO()
            result = {'name': name, 'status': 'destroyed', 'log_disposition': 'discarded',
                      'archive_path': None, 'removal_outcome': 'removed'}
            with patch('azext_enclave._lifecycle.destroy', return_value=result) as destroy:
                code = cli.invoke(
                    ['enclave', 'destroy', '--name', name, '--discard-logs', '--output', 'json'], out_file=output)
            self.assertEqual(code, 0, str(cli.result.error))
            self.assertEqual(json.loads(output.getvalue()), result)
            destroy.assert_called_once_with(name, 30, True)

    def test_instance_result_without_supervisor(self) -> None:
        """Omit the supervisor PID when no supervisor is recorded."""
        for supervisor in ({}, {'supervisor': None}):
            with self.subTest(supervisor=supervisor):
                state = dict(supervisor, name='demo', status='destroyed')
                self.assertEqual(custom._instance_result(state), {'name': 'demo', 'status': 'destroyed'})

    def test_force_approval_through_cli(self):
        for command, args, target in (
                ('launch', ['--igvm', 'image.igvm'], 'azext_enclave._lifecycle.launch'),
                ('create', ['--application', 'my-app'], 'azext_enclave._image_builder.build_igvm')):
            with self.subTest(command=command), tempfile.TemporaryDirectory() as directory:
                cli = create_cli(directory)
                if command == 'create':
                    args = args + ['--output-file', os.path.join(directory, 'image.igvm')]
                result = ({'name': 'new'} if command == 'launch'
                          else SimpleNamespace(igvm='image.igvm', measurements={'snp': 'AB' * 48}))
                with patch(target, return_value=result) as operation:
                    code = cli.invoke(['enclave', command] + args + ['--force', '-y'], out_file=io.StringIO())
                self.assertEqual(code, 0, str(cli.result.error))
                if command == 'launch':
                    self.assertEqual(operation.call_args.args[-2:], (True, True))
                else:
                    self.assertTrue(operation.call_args.kwargs['force'])
                    self.assertTrue(operation.call_args.kwargs['yes'])

    def test_setup_preserves_cli_errors(self) -> None:
        """Do not obscure explicit host setup failures with a generic wrapper."""
        with patch('azext_enclave._setup.setup_host', side_effect=CLIError('Operation cancelled.')):
            with self.assertRaisesRegex(CLIError, '^Operation cancelled\\.$'):
                custom.setup_enclave()
