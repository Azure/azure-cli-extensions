# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import json

from azure.cli.testsdk import ResourceGroupPreparer, ScenarioTest


class VmwareHostScenarioTest(ScenarioTest):
    def setUp(self):
        self.vcr.match_on = ['scheme', 'method', 'path', 'query', 'body']
        super().setUp()

    @ResourceGroupPreparer(name_prefix='cli_test_vmware_host')
    def test_vmware_host_licenses(self):
        self.kwargs.update({
            'privatecloud': 'cloud1',
            'cluster': 'cluster1',
            'host': 'esx03-r52.1111111111111111111.westcentralus.prod.azure.com',
        })
        command = (
            'vmware cluster host update -g {rg} --private-cloud-name {privatecloud} '
            '--cluster-name {cluster} --host-id {host}'
        )
        self.cmd(
            command + ' --licenses "[{{windows-server:{{}}}}]"',
            checks=[self.check('properties.licenses[0].kind', 'WindowsServer')],
        )
        body = json.loads(self.cassette.requests[0].body)
        self.assertEqual(body['properties']['licenses'], [{'kind': 'WindowsServer'}])

        self.cmd(
            command + ' --licenses "[]"',
            checks=[self.check('length(properties.licenses || `[]`)', 0)],
        )
        body = json.loads(self.cassette.requests[1].body)
        self.assertEqual(body['properties']['licenses'], [])

        self.cmd(command)
        body = json.loads(self.cassette.requests[2].body)
        self.assertNotIn('licenses', body.get('properties', {}))
