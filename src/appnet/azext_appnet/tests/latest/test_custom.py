# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import unittest
from types import SimpleNamespace
from unittest import mock

from azure.cli.core.azclierror import ArgumentUsageError, RequiredArgumentMissingError
from azure.core.exceptions import HttpResponseError, ServiceRequestError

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
