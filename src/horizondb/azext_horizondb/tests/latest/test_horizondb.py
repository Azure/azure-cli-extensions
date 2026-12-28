# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import secrets
from unittest.mock import patch

from azure.cli.testsdk import NoneCheck, ResourceGroupPreparer, ScenarioTest
from azure.cli.testsdk.scenario_tests import AllowLargeResponse

from .constants import CLUSTER_NAME_MAX_LENGTH, CLUSTER_NAME_PREFIX, INDIASOUTHCENTRAL
from .recording_processors import ArmOperationResultsRecordingProcessor


class HorizonDBScenarioTest(ScenarioTest):

    def __init__(self, method_name):
        processor = ArmOperationResultsRecordingProcessor()
        super().__init__(method_name, recording_processors=[processor], replay_processors=[processor])

    def setUp(self):
        # Without a cassette the test SDK otherwise records even in playback mode.
        if self.in_recording and not self.is_live:
            self.skipTest('Create cassette missing; record explicitly in a disposable subscription.')
        super().setUp()

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_horizondb_create_', location=INDIASOUTHCENTRAL)
    def test_horizondb_create_command(self, resource_group):
        self.kwargs.update({
            'rg': resource_group,
            'location': INDIASOUTHCENTRAL,
            'cluster': self.create_random_name(CLUSTER_NAME_PREFIX, CLUSTER_NAME_MAX_LENGTH),
            'pool': 'cli-pool',
            'rule': 'example-firewall-rule-01',
            'login': 'scenarioadmin',
        })
        placeholder = 'REDACTED-password-1!'
        secret = 'Aa1!' + secrets.token_hex(24) if self.in_recording else placeholder
        self.name_replacer.register_name_pair(secret, placeholder)
        with patch('azure.cli.core.aaz._prompt.prompt_pass', return_value=secret):
            cluster = self.cmd(
                'horizondb create -g {rg} -n {cluster} --location {location} '
                '--version 17 --pool-name {pool} --compute-processor Intel --compute-generation 1 '
                '--v-cores 2 --node-count 2 --high-availability-mode ZoneRedundant --public-access Enabled '
                '--firewall-rule-name {rule} --start-ip-address 10.0.0.1 --end-ip-address 10.0.0.254 '
                '--administrator-login {login} --admin-password',
                checks=[
                    self.check('name', '{cluster}'),
                    self.check('location', '{location}'),
                    self.check('properties.postgreSqlVersion', '17'),
                    self.check('properties.provisioningState', 'Succeeded'),
                    self.check('properties.network.publicAccess', 'Enabled'),
                ],
            ).get_output_in_json()
        self.kwargs['cluster_id'] = cluster['id']

        self.cmd('horizondb cluster pool show -g {rg} --cluster-name {cluster} -n {pool}', checks=[
            self.check('properties.computeModel.computeProcessor', 'Intel'),
            self.check('properties.computeModel.computeGeneration', 1),
            self.check('properties.computeModel.vCores', 2),
            self.check('properties.nodeCount', 2),
            self.check('properties.highAvailability.mode', 'ZoneRedundant'),
        ])
        self.cmd('horizondb cluster authentication password show -g {rg} --cluster-name {cluster}', checks=[
            self.check('properties.state', 'Enabled'),
            self.check('properties.administratorLogin', '{login}'),
        ])
        self.cmd(
            'horizondb cluster pool firewall-rule show -g {rg} --cluster-name {cluster} '
            '--pool-name {pool} -n {rule}',
            checks=[
                self.check('name', '{rule}'),
                self.check('properties.startIpAddress', '10.0.0.1'),
                self.check('properties.endIpAddress', '10.0.0.254'),
            ],
        )

        self.cmd('horizondb cluster delete -g {rg} -n {cluster} --yes', checks=NoneCheck())
