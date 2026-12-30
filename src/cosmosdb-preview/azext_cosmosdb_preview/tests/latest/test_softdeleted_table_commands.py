# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from azure.cli.core import get_default_cli
from knack.util import CLIError

from azext_cosmosdb_preview import COMMAND_LOADER_CLS


class SoftDeletedTableCommandTests(TestCase):
    def setUp(self):
        self.commands = COMMAND_LOADER_CLS(get_default_cli()).load_command_table([])
        self.scope = {'resource_group_name': 'rg', 'location': 'westus', 'account_name': 'acct'}

    def invoke(self, verb, **kwargs):
        cmd = self.commands['cosmosdb table softdeleted-table ' + verb]
        return cmd.handler(dict(self.scope, cmd=cmd, **kwargs))

    @patch('azext_cosmosdb_preview._client_factory.cf_cosmosdb_preview')
    def test_commands_use_the_correct_sdk_operations(self, factory):
        operations = Mock(spec_set=['list', 'get', 'begin_restore', 'begin_purge'])
        factory.return_value = SimpleNamespace(soft_deleted_tables=operations)
        for verb, name in [('list', 'list'), ('show', 'get'), ('recover', 'begin_restore'), ('delete', 'begin_purge')]:
            with self.subTest(verb=verb):
                args = () if verb == 'list' else ('Orders',)
                result = self.invoke(verb, **({'table_name': 'Orders'} if args else {}))
                method = getattr(operations, name)
                method.assert_called_once_with('rg', 'westus', 'acct', *args)
                self.assertIs(result, method.return_value)
        self.assertTrue(self.commands['cosmosdb table softdeleted-table delete'].confirmation)
        self.assertFalse(self.commands['cosmosdb table softdeleted-table recover'].confirmation)

    @patch('azext_cosmosdb_preview._client_factory.cf_cosmosdb_preview')
    def test_unsupported_sdk_reports_a_cli_error(self, factory):
        factory.return_value = SimpleNamespace()
        with self.assertRaisesRegex(CLIError, 'does not support soft-deleted tables'):
            self.invoke('list')
