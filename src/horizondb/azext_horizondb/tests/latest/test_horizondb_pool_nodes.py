# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import os
import shlex
from pathlib import Path
from unittest.mock import patch

from azure.cli.testsdk import ScenarioTest
from azure.cli.testsdk.scenario_tests.const import MOCKED_SUBSCRIPTION_ID


class HorizonDBPoolNodeScenarioTest(ScenarioTest):

    def setUp(self):
        if not self.is_live:
            self.assertTrue(Path(self.recording_file).is_file(),
                            'Missing node recording; record against an approved nonproduction pool first.')
            self.vcr.record_mode = 'none'
            for method in ('connect', 'connect_ex'):
                guard = patch('socket.socket.' + method, side_effect=AssertionError('Network during playback'))
                guard.start()
                self.addCleanup(guard.stop)
        super().setUp()

    def test_horizondb_pool_node_list_show(self):
        if self.is_live:
            sub, rg, cluster, pool = [os.environ['HORIZONDB_TEST_' + key]
                                      for key in ('SUBSCRIPTION', 'RESOURCE_GROUP', 'CLUSTER', 'POOL')]
        else:
            sub, rg, cluster, pool = MOCKED_SUBSCRIPTION_ID, 'recorded-rg', 'recorded-cluster', 'recorded-pool'
        selectors = ['--subscription', sub, '--resource-group', rg, '--cluster-name', cluster, '--pool-name', pool]
        command = ['horizondb', 'cluster', 'pool', 'node']
        nodes = self.cmd(shlex.join([*command, 'list', *selectors])).get_output_in_json()
        self.assertIsInstance(nodes, list)
        self.assertTrue(nodes, 'The target pool must have an allocated node to validate show.')
        node = nodes[0]
        self.assertTrue(node['name'])
        shown = self.cmd(shlex.join([*command, 'show', *selectors, '--name', node['name']])).get_output_in_json()
        expected_id = (f'/subscriptions/{sub}/resourceGroups/{rg}/providers/Microsoft.HorizonDb/'
                       f'clusters/{cluster}/pools/{pool}/nodes/{node["name"]}')
        self.assertEqual(node['id'].lower(), expected_id.lower())
        self.assertEqual(shown['id'].lower(), node['id'].lower())
        self.assertEqual(shown['name'], node['name'])
        for field in ('role', 'availabilityZone'):
            self.assertIsInstance(node['properties'][field], str)
            self.assertTrue(node['properties'][field])
            self.assertEqual(shown['properties'][field], node['properties'][field])
        if not self.is_live:
            self.assertTrue(self.cassette.all_played)
