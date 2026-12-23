# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------
import os
from uuid import UUID

from azure.cli.testsdk import ScenarioTest, live_only


class OracleDatabaseOracleSubscriptionScenario(ScenarioTest):
    # @live_only()
    def test_oracledatabase_oracle_subscription_commercial(self):
        self._check_list_and_show('AZURE_ORACLE_DATABASE_COMMERCIAL_SUBSCRIPTION_ID')

    # @live_only()
    def test_oracledatabase_oracle_subscription_government(self):
        self._check_list_and_show('AZURE_ORACLE_DATABASE_GOVERNMENT_SUBSCRIPTION_ID')

    def _check_list_and_show(self, subscription_id_env_var):
        subscription_id = os.environ.get(subscription_id_env_var)
        if not subscription_id:
            self.skipTest(
                f'Set {subscription_id_env_var} to an Azure subscription with a persisted Oracle Subscription.'
            )

        subscription_id = str(UUID(subscription_id))
        self.kwargs['subscription_id'] = subscription_id
        resource_id = (
            f'/subscriptions/{subscription_id}/providers/Oracle.Database/oracleSubscriptions/default'
        ).lower()

        shown = self.cmd(
            'az oracle-database oracle-subscription show --subscription {subscription_id} --output json',
        ).get_output_in_json()
        self.assertEqual(shown['id'].lower(), resource_id)
        self.assertEqual(shown['name'].lower(), 'default')

        listed = self.cmd(
            'az oracle-database oracle-subscription list --subscription {subscription_id} --output json',
        ).get_output_in_json()
        matching_subscriptions = [item for item in listed if item['id'].lower() == resource_id]
        self.assertEqual(len(matching_subscriptions), 1, 'Expected one matching Oracle Subscription in list output.')
        self.assertEqual(matching_subscriptions[0]['name'].lower(), 'default')

        # The tenant objects are optional on persisted Oracle Subscriptions.
        for field in ('commercialTenant', 'govTenant'):
            with self.subTest(field=field):
                shown_tenant = shown['properties'].get(field)
                listed_tenant = matching_subscriptions[0]['properties'].get(field)
                self.assertEqual(shown_tenant, listed_tenant)
                if shown_tenant is not None:
                    for key in ('tenantId', 'subscriptionId'):
                        self.assertIn(key, shown_tenant)
                        self.assertRegex(shown_tenant[key], r'(?i)^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$')
