# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import json
import unittest
from unittest import mock
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

from azure.cli.core import get_default_cli
from azure.cli.core.commands.client_factory import _prepare_client_kwargs_track2
from azure.cli.core.aaz._client import AAZMgmtClient
from azure.cli.core.aaz._command_ctx import AAZCommandCtx

from azext_appnet.aaz.latest.appnet.member._join import Join
from azext_appnet.aaz.latest.appnet.member._show import Show
from azext_appnet.aaz.latest.appnet.member._update import Update


SUBSCRIPTION = '00000000-0000-0000-0000-000000000000'
CLUSTER_ID = (
    f'/subscriptions/{SUBSCRIPTION}/resourceGroups/rg/'
    'providers/Microsoft.ContainerService/managedClusters/cluster'
)


class MemberModelsTest(unittest.TestCase):
    def make_context(self, command, **arguments):
        context = AAZCommandCtx(
            get_default_cli(), command._build_arguments_schema(),
            dict(subscription=SUBSCRIPTION, resource_group='rg',
                 appnet_name='network', member_name='member', **arguments),
        )
        context._clients['MgmtClient'] = AAZMgmtClient(
            context, credential=mock.Mock(), **_prepare_client_kwargs_track2(context.cli_ctx),
        )
        return context

    def test_show_serializes_stable_api_version(self):
        context = self.make_context(Show)
        operation = Show.AppLinkMembersGet(context)
        request = operation.make_request()
        self.assertEqual(['2026-11-01'], parse_qs(urlparse(request.url).query)['api-version'])
        self.assertEqual('GET', request.method)

    def test_fqdn_response_is_optional_and_deserialized(self):
        for connectivity in ({}, {'controlPlaneFqdn': 'control.example.test'}):
            with self.subTest(connectivity=connectivity):
                context = self.make_context(Show)
                context.set_var('instance', {'properties': {'connectivityProfile': connectivity}},
                                schema_builder=Show.AppLinkMembersGet._build_schema_on_200)
                result = context.vars.instance.to_serialized_data()
                self.assertEqual(connectivity, result['properties']['connectivityProfile'])

    def test_join_never_sends_response_only_fqdn(self):
        context = self.make_context(
            Join, member_location='westus2', member_resource_id=CLUSTER_ID,
            cluster_type='AKS', upgrade_mode='FullyManaged', release_channel='Stable',
        )
        operation = Join.AppLinkMembersCreateOrUpdate(context)
        request = operation.make_request()
        self.assertEqual(['2026-11-01'], parse_qs(urlparse(request.url).query)['api-version'])
        self.assertEqual(CLUSTER_ID, json.loads(request.body)['properties']['metadata']['resourceId'])
        self.assertNotIn('controlPlaneFqdn', request.body)
        self.assertNotIn('control_plane_fqdn', Join._build_arguments_schema()._fields)

    def test_join_tracks_member_resource_subscription(self):
        member_subscription = '11111111-1111-1111-1111-111111111111'
        context = self.make_context(
            Join, member_location='westus2',
            member_resource_id=CLUSTER_ID.replace(SUBSCRIPTION, member_subscription, 1),
        )
        context.format_args()
        self.assertEqual([member_subscription], context.aux_subscriptions)

    def test_update_never_sends_response_only_fqdn(self):
        context = self.make_context(Update, network_name='network')
        operation = Update.AppLinkMembersUpdate(context)
        request = operation.make_request()
        self.assertEqual('PATCH', request.method)
        self.assertEqual(['2026-11-01'], parse_qs(urlparse(request.url).query)['api-version'])
        self.assertNotIn('controlPlaneFqdn', request.body)
        self.assertNotIn('control_plane_fqdn', Update._build_arguments_schema()._fields)

    def test_join_preserves_no_wait_and_polling_policy(self):
        for no_wait in (False, True):
            with self.subTest(no_wait=no_wait):
                context = self.make_context(
                    Join, member_location='westus2', member_resource_id=CLUSTER_ID,
                    cluster_type='AKS', upgrade_mode='FullyManaged', release_channel='Stable',
                    no_wait=no_wait,
                )
                operation = Join.AppLinkMembersCreateOrUpdate(context)
                session = SimpleNamespace(http_response=SimpleNamespace(status_code=201))
                with (
                    mock.patch.object(operation.client, 'send_request', return_value=session),
                    mock.patch.object(operation.client, 'build_lro_polling') as poll,
                ):
                    operation()
                self.assertEqual(no_wait, poll.call_args.args[0])
                self.assertIs(session, poll.call_args.args[1])
                self.assertEqual({'final-state-via': 'azure-async-operation'},
                                 poll.call_args.kwargs['lro_options'])
