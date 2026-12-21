# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import unittest
import six
import os
import json
import subprocess
import tempfile
from unittest import mock
from azext_interactive.azclishell.util import parse_quotes
from azext_interactive.azclishell.gather_commands import GatherCommands


def pass_gather(*_):
    pass


# pylint: disable=too-few-public-methods
class MockValues(object):
    def __init__(self):
        self.result = None


@mock.patch.object(GatherCommands, '_gather_from_files', pass_gather)
class QueryInjection(unittest.TestCase):
    """ tests using the query gesture for the interactive mode """
    def __init__(self, *args, **kwargs):
        super(QueryInjection, self).__init__(*args, **kwargs)
        from azext_interactive.azclishell.app import AzInteractiveShell
        from azure.cli.core.mock import DummyCli
        self.stream = six.StringIO()
        self.shell = AzInteractiveShell(DummyCli(), output_custom=self.stream)
        self.shell.cli_execute = self._mock_execute
        self.shell.last = MockValues()

    def _mock_execute(self, cmd):
        self.stream.write(cmd)
        self.stream.write(os.linesep)

    def test_print_last_command(self):
        # tests getting last command result
        args = ['??']
        self.shell.last.result = {'x': 'result'}
        flag = self.shell.handle_jmespath_query(args)
        self.assertTrue(flag)
        self.assertEqual(json.loads(self.stream.getvalue()), {'x': 'result'})

    def test_print_just_query(self):
        # tests flushing just the query
        args = ['??x']
        self.shell.last.result = {'x': 'result'}
        flag = self.shell.handle_jmespath_query(args)
        self.assertTrue(flag)
        self.assertEqual(json.loads(self.stream.getvalue()), 'result')

    def test_print_list_replacement(self):
        # tests that the query replaces the values in the command
        args = '??[].group'
        args = parse_quotes(args)
        self.shell.last.result = [
            {
                'group': 'mygroup',
                'name': 'myname'
            },
            {
                'group': 'mygroup2',
                'name': 'myname2'
            },
            {
                'group': 'mygroup3',
                'name': 'myname3'
            }
        ]
        flag = self.shell.handle_jmespath_query(args)
        self.assertTrue(flag)
        self.assertEqual(json.loads(self.stream.getvalue()), ['mygroup', 'mygroup2', 'mygroup3'])

    def test_usage_error(self):
        # tests case when multiple args but first arg starts with query
        args = '??[].group foo bar'
        args = parse_quotes(args)
        self.shell.last.result = {
            'group': 'mygroup',
            'name': 'myname'
        }
        flag = self.shell.handle_jmespath_query(args)
        self.assertTrue(flag)
        self.assertEqual(self.stream.getvalue().strip(),
                         "Usage Error: " + os.linesep +
                         "1. Use ?? stand-alone to display previous result with optional filtering "
                         "(Ex: ??[jmespath query])" +
                         os.linesep + "OR:" + os.linesep +
                         "2. Use ?? to query the previous result for argument values "
                         "(Ex: group show --name ??[jmespath query])")

    def test_string_replacement(self):
        # tests that the query replaces the values in the command
        args = 'vm show -g "??group" -n "??name"'
        args = parse_quotes(args)
        self.shell.last.result = {
            'group': 'mygroup',
            'name': 'myname'
        }
        flag = self.shell.handle_jmespath_query(args)
        self.assertTrue(flag)
        results = self.stream.getvalue().split(os.linesep)
        self.assertEqual(results[0], '"vm" "show" "-g" "mygroup" "-n" "myname"')

    def test_single_argument_embedded_query(self):
        self.shell.last.result = {'suffix': 'sion'}
        self.assertTrue(self.shell.handle_jmespath_query(['ver??suffix']))
        self.assertEqual(self.stream.getvalue().strip(), '"version"')

    def test_list_replacement(self):
        # tests that the query replaces the values in the command
        args = 'foo update --set blah=??[].group'
        args = parse_quotes(args)
        self.shell.last.result = [
            {
                'group': 'mygroup',
                'name': 'myname'
            },
            {
                'group': 'mygroup2',
                'name': 'myname2'
            },
            {
                'group': 'mygroup3',
                'name': 'myname3'
            }
        ]
        flag = self.shell.handle_jmespath_query(args)
        self.assertTrue(flag)
        results = self.stream.getvalue().strip().split(os.linesep)
        self.assertTrue(len(results) == 1)
        self.assertEqual(results[0], '"foo" "update" "--set" "blah=[\'mygroup\', \'mygroup2\', \'mygroup3\']"')

    def test_quotes(self):
        # tests that it parses correctly with quotes in the command
        self.shell.last.result = {'x': 'result'}
        # pylint: disable=protected-access
        b_flag, c_flag, out, cmd = self.shell._special_cases(
            "this is 'url?what' negative", False)
        self.assertFalse(b_flag)
        self.assertFalse(c_flag)
        self.assertFalse(out)
        self.assertEqual(cmd, "this is 'url?what' negative")

    @mock.patch('azext_interactive.azclishell.app.os.name', 'nt')
    @mock.patch('azext_interactive.azclishell.app.sys')
    def test_windows_pipes_and_redirects_use_hosting_cli(self, python):
        python.executable = r'C:\Program Files\Microsoft SDKs\Azure\CLI2\python.exe'
        python.version_info = (3, 11)
        cases = [
            ('group list -o tsv > "groups output.txt"', '', 'group list -o tsv > "groups output.txt"'),
            ('az vm list | findstr "my vm"', '', 'vm list | findstr "my vm"'),
            ('list -o tsv >> groups.txt', 'group', 'group list -o tsv >> groups.txt'),
            ('list 2> errors.txt', 'group', 'group list 2> errors.txt'),
        ]
        for line, scope, command in cases:
            with self.subTest(line=line):
                self.shell.default_command = scope
                result = self.shell._special_cases(line, False)
                self.assertEqual(
                    result,
                    (False, False, True, '"{}" -P -m azure.cli {}'.format(python.executable, command)))

    @mock.patch('azext_interactive.azclishell.app.os.name', 'nt')
    @mock.patch('azext_interactive.azclishell.app.sys')
    def test_windows_legacy_python_uses_isolated_mode(self, python):
        python.executable = r'C:\Azure CLI\python.exe'
        python.version_info = (3, 10)
        result = self.shell._special_cases('version > version.json', False)
        self.assertEqual(
            result,
            (False, False, True, '"{}" -I -m azure.cli version > version.json'.format(python.executable)))

    @mock.patch('azext_interactive.azclishell.app.os.name', 'posix')
    def test_posix_shell_commands_are_unchanged(self):
        for line in ['group list > groups.txt', 'vm list | grep myvm']:
            with self.subTest(line=line):
                self.assertEqual(self.shell._special_cases(line, False), (False, False, True, 'az ' + line))

    @mock.patch('azext_interactive.azclishell.app.os.name', 'nt')
    def test_internal_and_explicit_outside_commands_are_unchanged(self):
        self.assertEqual(
            self.shell._special_cases('group list -o json', False),
            (False, False, False, 'group list -o json'))
        self.assertEqual(
            self.shell._special_cases('#az version > version.json', False),
            (False, False, True, 'az version > version.json'))

    @unittest.skipUnless(os.name == 'nt', 'Windows shell behavior')
    def test_windows_pipes_and_redirects_work_without_az_on_path(self):
        findstr = os.path.join(os.environ['SystemRoot'], 'System32', 'findstr.exe')
        cases = [
            ('version --output json > "version output.json"', 'version output.json'),
            ('version --output json | "{}" /C:azure-cli > "filtered output.txt"'.format(findstr),
             'filtered output.txt'),
        ]
        with tempfile.TemporaryDirectory() as work_dir:
            env = dict(os.environ, PATH='', AZURE_CORE_COLLECT_TELEMETRY='no',
                       AZURE_CONFIG_DIR=os.path.join(work_dir, 'config'),
                       AZURE_EXTENSION_DIR=os.path.join(work_dir, 'extensions'))
            for line, output_file in cases:
                with self.subTest(line=line):
                    b_flag, c_flag, outside, command = self.shell._special_cases(line, False)
                    self.assertEqual((b_flag, c_flag, outside), (False, False, True))
                    subprocess.run(command, shell=True, cwd=work_dir, env=env, check=True,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
                    with open(os.path.join(work_dir, output_file), encoding='utf-8') as output:
                        result = output.read()
                    if output_file.endswith('.json'):
                        self.assertIn('azure-cli', json.loads(result))
                    else:
                        self.assertIn('"azure-cli"', result)

    def test_errors(self):
        # tests invalid query
        args = 'vm show -g "??[0].group" -n "??[1].name"'
        args = parse_quotes(args)
        self.shell.last.result = [
            {
                'group': 'mygroup',
                'name': 'myname'
            },
            {
                'group': 'mygroup3',
            }
        ]
        flag = self.shell.handle_jmespath_query(args)
        self.assertTrue(flag)
        results = self.stream.getvalue().split(os.linesep)
        self.assertEqual(results[0], '"vm" "show" "-g" "mygroup" "-n" "None"')

    def test_query_result_spaces(self):
        # tests a singleton example
        args = 'vm show -g "??group" -n "??name"'
        args = parse_quotes(args)
        self.shell.last.result = {
            'group': 'mygroup',
            'name': 'my name'
        }
        flag = self.shell.handle_jmespath_query(args)
        self.assertTrue(flag)
        results = self.stream.getvalue().split(os.linesep)
        self.assertEqual(results[0], '"vm" "show" "-g" "mygroup" "-n" "my name"')

    def test_spaces(self):
        # tests quotes with spaces
        args = 'foo update --set "bar=??[?group == \'mygroup\'].name"'
        args = parse_quotes(args)
        self.shell.last.result = [
            {
                'group': 'mygroup',
                'name': 'fred'
            },
            {
                'group': 'mygroup3',
                'name': 'myname3'
            }
        ]

        self.shell.handle_jmespath_query(args)
        results = self.stream.getvalue().split(os.linesep)
        self.assertEqual(results[0], '"foo" "update" "--set" "bar=[\'fred\']"')

    def test_spaces_with_equal(self):
        # tests quotes with spaces
        args = 'foo doo -bar="??[?group == \'myg roup\'].name"'
        args = parse_quotes(args)
        self.shell.last.result = [
            {
                'group': 'myg roup',
                'name': 'fred'
            },
            {
                'group': 'mygroup3',
                'name': 'myname3'
            }
        ]

        self.shell.handle_jmespath_query(args)
        results = self.stream.getvalue().split(os.linesep)
        self.assertEqual(results[0], '"foo" "doo" "-bar=[\'fred\']"')
