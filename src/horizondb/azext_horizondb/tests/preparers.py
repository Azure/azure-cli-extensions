# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

from azure.cli.testsdk.preparers import NoTrafficRecordingPreparer
from azure.cli.testsdk.scenario_tests import SingleValueReplacer


class HorizonDBPreparer(NoTrafficRecordingPreparer, SingleValueReplacer):
    """Provision a HorizonDB cluster and pool inside a ResourceGroupPreparer."""

    def __init__(self, pool_name='cli-pool'):
        super().__init__('cli-horizondb-', 24)
        self.pool_name = pool_name

    def create_resource(self, name, resource_group_location, **_):
        test = self.test_class_instance
        test.kwargs.update(cluster=name, location=resource_group_location, pool=self.pool_name)
        self.live_only_execute(
            test.cli_ctx,
            ('az horizondb create -g {rg} -n {cluster} --location {location} '
             '--version 17 --pool-name {pool} --compute-processor Intel --compute-generation 1 '
             '--v-cores 2 --node-count 2 --high-availability-mode ZoneRedundant').format(**test.kwargs),
        )

    def remove_resource(self, name, **_):
        test = self.test_class_instance
        self.live_only_execute(test.cli_ctx, f'az horizondb cluster delete -g {test.kwargs["rg"]} -n {name} --yes')
