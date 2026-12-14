# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import json
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from azure.cli.core import get_default_cli
from azure.cli.core.extension import DevExtension
from azure.core import PipelineClient
from azure.core.exceptions import HttpResponseError
from azure.core.pipeline.policies import ContentDecodePolicy
from azext_horizondb import HorizonDBCommandsLoader


class PoolNodeTests(TestCase):

    def setUp(self):
        loader = HorizonDBCommandsLoader(cli_ctx=get_default_cli())
        commands = loader.load_command_table(None)
        self.list_nodes = commands['horizondb cluster pool node list']
        self.show_node = commands['horizondb cluster pool node show']
        self.args = dict(subscription='00000000-0000-0000-0000-000000000001', resource_group='rg',
                         cluster_name='cluster-a', pool_name='pool-b')
        self.path = (f'/subscriptions/{self.args["subscription"]}/resourceGroups/rg/providers/'
                     'Microsoft.HorizonDb/clusters/cluster-a/pools/pool-b/nodes')
        client = PipelineClient(base_url='https://management.azure.com')
        self.addCleanup(client.close)
        http = patch('azure.cli.core.aaz._command_ctx.AAZCommandCtx.get_http_client', return_value=client)
        http.start()
        self.addCleanup(http.stop)
        send = patch.object(client, 'send_request')
        self.send = send.start()
        self.addCleanup(send.stop)

    def node(self, name, role, zone):
        return {'id': self.path + '/' + name, 'name': name, 'type': 'Microsoft.HorizonDb/clusters/pools/nodes',
                'properties': {'role': role, 'availabilityZone': zone}}

    @staticmethod
    def response(body):
        return SimpleNamespace(http_response=SimpleNamespace(status_code=200),
                               context={ContentDecodePolicy.CONTEXT_NAME: body})

    def assert_get(self, call, path):
        request = call.kwargs['request']
        self.assertEqual(request.method, 'GET')
        self.assertIsNone(request.body)
        url = urlsplit(request.url)
        self.assertEqual(url.path, path)
        self.assertEqual(parse_qs(url.query), {'api-version': ['2026-10-01-preview']})

    def test_list_follows_next_link_and_returns_nodes(self):
        nodes = [self.node('n1', 'ReadWrite', '3'), self.node('n2', 'ReadOnly', '1')]
        next_link = 'https://management.azure.com' + self.path + '?api-version=2026-10-01-preview&$skiptoken=second'
        self.send.side_effect = [self.response({'value': nodes[:1], 'nextLink': next_link}),
                                 self.response({'value': nodes[1:]})]
        self.assertEqual(list(self.list_nodes(command_args=self.args)), nodes)
        first, second = self.send.call_args_list
        self.assert_get(first, self.path)
        self.assertEqual(second.kwargs['request'].method, 'GET')
        url = urlsplit(second.kwargs['request'].url)
        self.assertEqual(url.path, self.path)
        self.assertEqual(parse_qs(url.query), {'api-version': ['2026-10-01-preview'], '$skiptoken': ['second']})

    def test_list_empty(self):
        self.send.return_value = self.response({'value': []})
        self.assertEqual(list(self.list_nodes(command_args=self.args)), [])
        self.send.assert_called_once()

    def test_show_named_node(self):
        node = self.node('n1', 'Unassigned', '2')
        self.send.return_value = self.response(node)
        self.assertEqual(self.show_node(command_args=dict(self.args, node_name='n1')), node)
        self.send.assert_called_once()
        self.assert_get(self.send.call_args, node['id'])

    def test_cli_show_by_full_resource_id(self):
        node = self.node('from-id', 'ReadOnly', '1')
        self.send.return_value = self.response(node)
        cli = get_default_cli()
        extension = DevExtension('horizondb', str(Path(__file__).resolve().parents[3]))
        output = StringIO()
        with patch('azure.cli.core.extension.get_extensions', return_value=[extension]):
            code = cli.invoke(['horizondb', 'cluster', 'pool', 'node', 'show', '--ids', node['id'],
                               '--output', 'json'], out_file=output)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue())['id'], node['id'])
        self.send.assert_called_once()
        self.assert_get(self.send.call_args, node['id'])

    def test_service_errors_propagate(self):
        for command, args, status in [(self.show_node, dict(self.args, node_name='missing'), 404),
                                      (self.list_nodes, self.args, 403)]:
            with self.subTest(status=status):
                response = SimpleNamespace(status_code=status, reason='Denied', headers={},
                                           text=lambda: '{"error":{"code":"Denied","message":"Not available"}}')
                self.send.return_value = SimpleNamespace(http_response=response)
                with self.assertRaises(HttpResponseError) as raised:
                    result = command(command_args=args)
                    if command is self.list_nodes:
                        list(result)
                self.assertEqual(raised.exception.status_code, status)
