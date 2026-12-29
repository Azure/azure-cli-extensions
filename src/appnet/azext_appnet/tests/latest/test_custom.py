# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import json
import unittest
from types import SimpleNamespace
from unittest import mock

from azure.cli.core import get_default_cli
from azure.cli.core.aaz._client import AAZMgmtClient
from azure.cli.core.aaz._command_ctx import AAZCommandCtx
from azure.cli.core.azclierror import ArgumentUsageError, RequiredArgumentMissingError
from azure.cli.core.commands import ExtensionCommandSource
from azure.cli.core.commands.client_factory import _prepare_client_kwargs_track2
from azure.cli.core.parser import AzCliCommandParser
from azure.core.exceptions import HttpResponseError, ServiceRequestError
from knack.arguments import CLIArgumentType

from azext_appnet import AppnetCommandsLoader
from azext_appnet.custom import MemberJoin
from azext_appnet._format import appnet_list_versions_table_format, appnet_member_list_table_format


CLUSTER_ID = (
    "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg/"
    "providers/Microsoft.ContainerService/managedClusters/cluster"
)


class FakeArg:
    def __init__(self, value):
        self.value = value

    def to_serialized_data(self):
        return self.value


def has_value(value):
    return isinstance(value, FakeArg) and value.value is not None


class AppnetCreateTest(unittest.TestCase):
    def setUp(self):
        self.cli_ctx = get_default_cli()
        loader = AppnetCommandsLoader(cli_ctx=self.cli_ctx)
        self.command = loader.load_command_table(['appnet', 'create'])['appnet create']
        self.command.command_source = ExtensionCommandSource(extension_name='appnet')
        self.command.load_arguments()
        loader.command_table = {'appnet create': self.command}
        self.parser = AzCliCommandParser(cli_ctx=self.cli_ctx)
        self.parser.load_command_table(loader)

    def parse_arguments(self, identity_type=None):
        arguments = ['appnet', 'create', '-g', 'rg', '-n', 'network', '-l', 'westus2']
        if identity_type is not None:
            arguments.extend(['--identity-type', identity_type])
        return vars(self.parser.parse_args(arguments))

    def test_create_serializes_supported_identity_types_and_default(self):
        for value, expected in ((None, 'SystemAssigned'), ('None', 'None'),
                                ('SystemAssigned', 'SystemAssigned')):
            with self.subTest(identity_type=value):
                arguments = self.parse_arguments(value)
                arguments['subscription'] = '00000000-0000-0000-0000-000000000000'
                context = AAZCommandCtx(self.cli_ctx, self.command.get_arguments_schema(), arguments)
                context.format_args()
                context._clients['MgmtClient'] = AAZMgmtClient(
                    context, credential=mock.Mock(), **_prepare_client_kwargs_track2(self.cli_ctx),
                )
                request = self.command.AppLinksCreateOrUpdate(context).make_request()
                self.assertEqual({'type': expected}, json.loads(request.body)['identity'])

    def test_create_rejects_user_assigned_identity_types(self):
        for identity_type in ('UserAssigned', 'SystemAssigned,UserAssigned'):
            with self.subTest(identity_type=identity_type):
                with self.assertRaises(SystemExit) as error:
                    self.parse_arguments(identity_type)
                self.assertEqual(2, error.exception.code)


class MemberJoinTest(unittest.TestCase):
    def setUp(self):
        self.member = object.__new__(MemberJoin)
        self.member.cli_ctx = mock.MagicMock()
        self.member.callbacks = {}
        self.args = SimpleNamespace(
            member_location=FakeArg(None), member_resource_id=FakeArg(CLUSTER_ID),
            upgrade_mode='FullyManaged', release_channel=FakeArg(None), version=FakeArg(None),
        )
        self.member.ctx = SimpleNamespace(args=self.args)
        patcher = mock.patch('azext_appnet.custom.has_value', side_effect=has_value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_location_schema_does_not_inherit_configured_or_resource_group_default(self):
        location = MemberJoin._build_arguments_schema().member_location
        self.assertFalse(location._required)
        self.assertIsNone(location._configured_default)
        self.assertIsNone(getattr(location._fmt, '_resource_group_arg', None))

    @mock.patch('azext_appnet.custom.get_mgmt_service_client')
    def test_detects_cluster_location_using_independent_container_service_api(self, factory):
        factory.return_value.resources.get_by_id.return_value = SimpleNamespace(location='eastus2')
        self.member._resolve_member_location(self.args)
        self.assertEqual('eastus2', self.args.member_location)
        factory.return_value.resources.get_by_id.assert_called_once_with(CLUSTER_ID, '2023-09-01')

    @mock.patch('azext_appnet.custom.get_mgmt_service_client')
    def test_unreadable_cluster_requires_explicit_location(self, factory):
        for error in (HttpResponseError(message='forbidden'), ServiceRequestError(message='offline')):
            with self.subTest(error=type(error)):
                factory.return_value.resources.get_by_id.side_effect = error
                with self.assertRaises(RequiredArgumentMissingError):
                    self.member._resolve_member_location(self.args)
                self.args.member_location = FakeArg('westus2')
                self.member._resolve_member_location(self.args)
                self.assertEqual('westus2', self.args.member_location.to_serialized_data())
                self.args.member_location = FakeArg(None)

    @mock.patch('azext_appnet.custom.logger')
    @mock.patch.object(MemberJoin, '_get_member_cluster_location', return_value='eastus2')
    def test_explicit_location_comparison_is_case_insensitive(self, _read, logger):
        self.args.member_location = FakeArg('EastUS2')
        self.member._resolve_member_location(self.args)
        logger.warning.assert_not_called()
        self.args.member_location = FakeArg('westus2')
        self.member._resolve_member_location(self.args)
        logger.warning.assert_called_once()

    @mock.patch('azext_appnet.custom.get_mgmt_service_client')
    def test_invalid_or_missing_cluster_id_does_not_read_arm(self, factory):
        for value in (None, 'not-a-resource-id'):
            with self.subTest(value=value):
                self.args.member_resource_id = FakeArg(value)
                self.assertIsNone(self.member._get_member_cluster_location(self.args))
        factory.assert_not_called()

    @mock.patch.object(MemberJoin, '_resolve_member_location')
    def test_rejects_incompatible_upgrade_flags_before_location_read(self, resolve):
        for mode, channel, version in (
            ('FullyManaged', None, '1.29.0'),
            ('SelfManaged', 'Stable', None),
        ):
            with self.subTest(mode=mode):
                self.args.upgrade_mode = mode
                self.args.release_channel = FakeArg(channel)
                self.args.version = FakeArg(version)
                with self.assertRaises(ArgumentUsageError):
                    self.member.pre_operations()
        resolve.assert_not_called()


class CommandRegistrationTest(unittest.TestCase):
    def test_list_help_corrects_subscription_example(self):
        loader = AppnetCommandsLoader(cli_ctx=get_default_cli())
        command = loader.load_command_table(['appnet', 'list'])['appnet list']
        examples = [example['name'] for example in command.help['examples']]
        self.assertIn('List Application Networks in a specific subscription', examples)
        self.assertNotIn('List Application Networks in an specific subscription', examples)

    @mock.patch('azure.cli.core.aaz._client.AAZMgmtClient.build_lro_polling')
    @mock.patch('azure.cli.core.aaz._client.AAZMgmtClient.send_request')
    @mock.patch('azure.cli.core.aaz._command_ctx.AAZCommandCtx.get_login_credential')
    @mock.patch('azure.cli.core.aaz._command_ctx.get_resource_group_location', return_value='westus')
    @mock.patch('azext_appnet.custom.get_mgmt_service_client')
    def test_member_join_sends_detected_cluster_location(self, factory, group_location, _credential, send, _poll):
        factory.return_value.resources.get_by_id.return_value = SimpleNamespace(location='eastus2')
        send.return_value = SimpleNamespace(http_response=SimpleNamespace(status_code=201))
        cli_ctx = get_default_cli()
        loader = AppnetCommandsLoader(cli_ctx=cli_ctx)
        name = 'appnet member join'
        command = loader.load_command_table(name.split())[name]
        command.command_source = ExtensionCommandSource(extension_name='appnet')
        command.load_arguments()
        with mock.patch.object(cli_ctx.config, 'get', return_value='westus2'):
            command.update_argument('member_location', CLIArgumentType())
        loader.command_table = {name: command}
        parser = AzCliCommandParser(cli_ctx=cli_ctx)
        parser.load_command_table(loader)
        arguments = vars(parser.parse_args([
            *name.split(), '-g', 'rg', '--appnet-name', 'network', '--member-name', 'member',
            '--member-resource-id', CLUSTER_ID, '--cluster-type', 'AKS',
            '--upgrade-mode', 'FullyManaged', '--release-channel', 'Stable', '--no-wait',
        ]))
        arguments['subscription'] = CLUSTER_ID.split('/')[2]
        command(arguments)

        factory.return_value.resources.get_by_id.assert_called_once_with(CLUSTER_ID, '2023-09-01')
        group_location.assert_not_called()
        send.assert_called_once()
        request = send.call_args.kwargs['request']
        self.assertEqual('PUT', request.method)
        self.assertEqual('eastus2', json.loads(request.body)['location'])


class TableFormatTest(unittest.TestCase):
    def test_member_summary_reads_upgrade_profile_mode(self):
        for mode in ('FullyManaged', 'SelfManaged'):
            with self.subTest(mode=mode):
                row, = appnet_member_list_table_format([{
                    'properties': {'upgradeProfile': {'mode': mode}},
                }])
                self.assertEqual(mode, row['mode'])

    def test_versions_preserves_both_upgrade_modes(self):
        rows = appnet_list_versions_table_format([{'properties': {
            'kubernetesVersion': '1.35',
            'fullyManagedVersions': {'releaseChannels': [
                {'releaseChannel': 'Stable', 'version': '1.29.0'},
            ]},
            'selfManagedVersions': {'versions': [
                {'version': '1.28.0', 'upgrades': ['1.29.0', '1.29.1']},
            ]},
        }}])
        self.assertEqual(['FullyManaged', 'SelfManaged'], [row['mode'] for row in rows])
        self.assertEqual('1.29.0, 1.29.1', rows[1]['availableUpgrades'])

    def test_member_summary_retains_cluster_and_resource_group(self):
        row, = appnet_member_list_table_format([{
            'id': '/subscriptions/sub/resourceGroups/rg/providers/Microsoft.AppLink/appLinks/net',
            'name': 'member',
            'properties': {'metadata': {'resourceId': CLUSTER_ID}},
        }])
        self.assertEqual('cluster', row['clusterName'])
        self.assertEqual('rg', row['resourceGroup'])
        self.assertNotIn('clusterResourceId', row)
