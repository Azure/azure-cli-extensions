# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

from azure.cli.testsdk import ResourceGroupPreparer, ScenarioTest

from ..preparers import HorizonDBPreparer
from .constants import INDIASOUTHCENTRAL


class HorizonDBEndpointScenarioTest(ScenarioTest):

    def setUp(self):
        if not self.is_live:
            self.assertFalse(self.in_recording, 'Missing HorizonDB endpoint playback fixture.')
            self.vcr.record_mode = 'none'
        super().setUp()

    @ResourceGroupPreparer(name_prefix='cli_test_horizondb_endpoint_', location=INDIASOUTHCENTRAL)
    @HorizonDBPreparer()
    def test_horizondb_endpoint_mgmt(self):
        cluster = self.kwargs['cluster']
        pool = self.kwargs['pool']
        expected = {
            cluster: ('Cluster', 'ReadWrite', ''),
            pool: ('Pool', 'ReadOnly', f'/pools/{pool}'),
        }
        selector = '-g {rg} --cluster-name {cluster}'
        endpoints = self.cmd('horizondb cluster endpoint list ' + selector).get_output_in_json()
        self.assertCountEqual([endpoint['name'] for endpoint in endpoints], expected)

        for endpoint in endpoints:
            name = endpoint['name']
            with self.subTest(endpoint=name):
                shown = self.cmd(f'horizondb cluster endpoint show {selector} -n {name}').get_output_in_json()
                self.assertEqual(shown['name'], name)
                self.assertEqual(shown['id'].lower(), endpoint['id'].lower())
                self.assertEqual(shown['type'].lower(), 'microsoft.horizondb/clusters/endpoints')

                scope, role, resource_suffix = expected[name]
                properties = shown['properties']
                self.assertEqual(properties['scope'], scope)
                self.assertEqual(properties['role'], role)
                self.assertTrue(properties['fullyQualifiedDomainName'])
                cluster_id, _, endpoint_name = shown['id'].lower().rpartition('/endpoints/')
                self.assertEqual(endpoint_name, name)
                self.assertTrue(cluster_id.endswith(f'/clusters/{cluster}'))
                self.assertEqual(properties['associatedResourceId'].lower(), cluster_id + resource_suffix)
