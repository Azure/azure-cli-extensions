# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

from time import sleep

from azure.cli.testsdk import NoneCheck, ResourceGroupPreparer, ScenarioTest
from azure.cli.testsdk.scenario_tests import AllowLargeResponse

from .constants import INDIASOUTHCENTRAL, CLUSTER_NAME_PREFIX, CLUSTER_NAME_MAX_LENGTH
from .recording_processors import ArmOperationResultsRecordingProcessor


class HorizonDBMicrosoftEntraScenarioTest(ScenarioTest):

    def __init__(self, method_name):
        processor = ArmOperationResultsRecordingProcessor()
        super().__init__(method_name, recording_processors=[processor], replay_processors=[processor])

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_horizondb_entra_', location=INDIASOUTHCENTRAL)
    def test_horizondb_microsoft_entra_command(self, resource_group):
        self.kwargs.update({
            'rg': resource_group,
            'location': INDIASOUTHCENTRAL,
            'cluster': self.create_random_name(CLUSTER_NAME_PREFIX, CLUSTER_NAME_MAX_LENGTH),
            'pool': self.create_random_name('pool-', 24),
        })
        self.cmd(
            'horizondb cluster create -g {rg} -n {cluster} --location {location} '
            '--version 17 --geo-redundancy Disabled --public-access Disabled',
            checks=[
                self.check('name', '{cluster}'),
                self.check('properties.provisioningState', 'Succeeded'),
            ],
        )
        self.cmd(
            'horizondb cluster pool create -g {rg} --cluster-name {cluster} -n {pool} '
            '--compute-generation 1 --compute-processor Intel --v-cores 2 '
            '--node-count 1 --high-availability-mode Disabled',
            checks=[
                self.check('name', '{pool}'),
                self.check('properties.provisioningState', 'Succeeded'),
            ],
        )

        self.cmd(
            'horizondb cluster authentication microsoft-entra create -g {rg} '
            '--cluster-name {cluster} --state Enabled',
            checks=[
                self.check('properties.state', 'Enabled'),
                self.check('properties.provisioningState', 'Succeeded'),
            ],
        )
        self.cmd(
            'horizondb cluster authentication microsoft-entra show -g {rg} --cluster-name {cluster}',
            checks=self.check('properties.state', 'Enabled'),
        )

        for purpose in ['first', 'second']:
            self.kwargs['identity_name'] = self.create_random_name('identity', 32)
            identity = self.cmd(
                'identity create -g {rg} --name {identity_name} --location {location}',
            ).get_output_in_json()
            self.kwargs.update({
                'object_id': identity['principalId'],
                'tenant_id': identity['tenantId'],
                purpose + '_object_id': identity['principalId'],
            })
            if self.is_live:
                # Allow the managed identity to propagate in Microsoft Entra.
                sleep(300)
            self.cmd(
                'horizondb cluster microsoft-entra-administrator create -g {rg} '
                '--cluster-name {cluster} --object-id {object_id} --principal-name {identity_name} '
                '--principal-type ServicePrincipal --tenant-id {tenant_id}',
                checks=[
                    self.check('properties.objectId', '{object_id}'),
                    self.check('properties.principalName', '{identity_name}'),
                    self.check('properties.principalType', 'ServicePrincipal'),
                    self.check('properties.tenantId', '{tenant_id}'),
                    self.check('properties.provisioningState', 'Succeeded'),
                ],
            )
            self.cmd(
                'horizondb cluster microsoft-entra-administrator show -g {rg} '
                '--cluster-name {cluster} --object-id {object_id}',
                checks=[
                    self.check('properties.objectId', '{object_id}'),
                    self.check('properties.principalName', '{identity_name}'),
                ],
            )

        self.cmd(
            'horizondb cluster microsoft-entra-administrator list -g {rg} --cluster-name {cluster}',
            checks=[
                self.check('length(@)', 2),
                self.check("[?properties.objectId=='{first_object_id}'] | length(@)", 1),
                self.check("[?properties.objectId=='{second_object_id}'] | length(@)", 1),
            ],
        )
        self.cmd(
            'horizondb cluster microsoft-entra-administrator delete -g {rg} '
            '--cluster-name {cluster} --object-id {first_object_id} --yes',
            checks=NoneCheck(),
        )

        self.cmd(
            'horizondb cluster authentication microsoft-entra update -g {rg} '
            '--cluster-name {cluster} --state Disabled',
            checks=[
                self.check('properties.state', 'Disabled'),
                self.check('properties.provisioningState', 'Succeeded'),
            ],
        )
