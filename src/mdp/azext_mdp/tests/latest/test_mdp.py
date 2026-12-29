# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
#
# --------------------------------------------------------------------------------------------

from azure.cli.testsdk import *
from azure.core.exceptions import HttpResponseError
from azure.cli.testsdk.scenario_tests import AllowLargeResponse

import io
import json
import unittest
from unittest import mock

import requests
import urllib3
from azure.cli.core.mock import DummyCli
from azure.cli.testsdk.patches import (
    patch_load_cached_subscriptions,
    patch_long_run_operation_delay,
    patch_main_exception_handler,
    patch_progress_controller,
    patch_retrieve_token_for_user,
)

@record_only()
class MdpScenario(ScenarioTest):

    def __init__(self, *args, **kwargs):
        super(MdpScenario, self).__init__(*args, **kwargs)
        self.kwargs.update(
            {
                "subscriptionId": self.get_subscription_id(),
                "location": "eastus",
            }
        )

    @ResourceGroupPreparer(
        name_prefix="clitest_mdp", key="rg", parameter_name="rg"
    )
    def test_mdp_scenario(self):
        self.kwargs.update(
            {
                "poolName": self.create_random_name(prefix="cli", length=24),
                "poolName2": self.create_random_name(prefix="cli", length=24),
                "identityResourceId": "/subscriptions/a2e95d27-c161-4b61-bda4-11512c14c2c2/resourceGroups/ajaykn/providers/Microsoft.ManagedIdentity/userAssignedIdentities/ajaykn-msi",
                "devcenterProjectResourceId": "/subscriptions/21af6cf1-77ad-42cd-ad19-e193de033071/resourceGroups/ajaykn-wus/providers/Microsoft.DevCenter/projects/ajaykn-p1",
                "azureDevOpsOrgUrl": "https://dev.azure.com/managed-org-demo",
                "imageResourceId": "/Subscriptions/a2e95d27-c161-4b61-bda4-11512c14c2c2/Providers/Microsoft.Compute/Locations/eastus2/Publishers/canonical/ArtifactTypes/VMImage/Offers/0001-com-ubuntu-server-focal/Skus/20_04-lts-gen2/versions/latest"
            }
        )

        # List pools
        self.cmd(
            "az mdp pool list --resource-group \"{rg}\" ",
            checks=[
                self.check("length(@)", 0),
            ],
        )
        
        # Create new pool
        self.cmd(
            "az mdp pool create \
            --name \"{poolName}\" \
            --location \"{location}\" \
            --resource-group \"{rg}\" \
            --maximum-concurrency 3 \
            --identity \"type=userAssigned\" \"user-assigned-identities={{'{identityResourceId}':{{}}}}\" \
            --devcenter-project-resource-id \"{devcenterProjectResourceId}\" \
            --agent-profile \"stateless={{}}\" \
            --organization-profile \"azure-dev-ops={{organizations:[{{url:'{azureDevOpsOrgUrl}',parallelism:2}}],permissionProfile:{{kind:'CreatorOnly'}}}}\" \
            --fabric-profile \"vmss={{sku:{{name:Standard_D2ads_v5}},storageProfile:{{osDiskStorageAccountType:Standard}},images:[{{resourceId:'{imageResourceId}',buffer:*}}],osProfile:{{secretsManagementSettings:{{observedCertificates:[],keyExportable:false}},logonType:Service}}}}\" \
            ",
            checks=[
                self.check("identity.type", "UserAssigned"),
                self.check("name", "{poolName}"),
                self.check("location", "{location}"),
                self.check("resourceGroup", "{rg}"),
                self.check("provisioningState", "Succeeded"),
                self.check("maximumConcurrency", 3)
            ]
        )

        # List pools
        self.cmd(
            "az mdp pool list --resource-group \"{rg}\" ",
            checks=[
                self.check("length(@)", 1),
                self.check("[0].name", "{poolName}")
            ],
        )

        # Show pool
        self.cmd(
            "az mdp pool show \
            --name \"{poolName}\" \
            --resource-group \"{rg}\" \
            ",
            checks=[
                self.check("identity.type", "UserAssigned"),
                self.check("name", "{poolName}"),
                self.check("location", "{location}"),
                self.check("resourceGroup", "{rg}"),
                self.check("provisioningState", "Succeeded"),
                self.check("agentProfile.kind", "Stateless"),
                self.check("maximumConcurrency", 3)
            ]
        )

        # Create or update pool
        self.cmd(
            "az mdp pool create \
            --name \"{poolName}\" \
            --location \"{location}\" \
            --resource-group \"{rg}\" \
            --tags CostCode=123 \
            --maximum-concurrency 1 \
            --identity \"type=userAssigned\" \"user-assigned-identities={{'{identityResourceId}':{{}}}}\" \
            --devcenter-project-resource-id \"{devcenterProjectResourceId}\" \
            --agent-profile \"stateless={{}}\" \
            --organization-profile \"azure-dev-ops={{organizations:[{{url:'{azureDevOpsOrgUrl}',parallelism:2}}],permissionProfile:{{kind:'CreatorOnly'}}}}\" \
            --fabric-profile \"vmss={{sku:{{name:Standard_D2ads_v5}},storageProfile:{{osDiskStorageAccountType:Standard}},images:[{{resourceId:'{imageResourceId}',buffer:*}}],osProfile:{{secretsManagementSettings:{{observedCertificates:[],keyExportable:false}},logonType:Service}}}}\" \
            ",
            checks=[
                self.check("identity.type", "UserAssigned"),
                self.check("name", "{poolName}"),
                self.check("location", "{location}"),
                self.check("resourceGroup", "{rg}"),
                self.check("provisioningState", "Succeeded"),
                self.check("maximumConcurrency", 1),
                self.check("tags.CostCode", "123")
            ]
        )

        # List pools
        self.cmd(
            "az mdp pool list --resource-group \"{rg}\" ",
            checks=[
                self.check("length(@)", 1),
                self.check("[0].name", "{poolName}")
            ],
        )

        # Update the pool
        self.cmd(
            "az mdp pool update \
            --name \"{poolName}\" \
            --resource-group \"{rg}\" \
            --tags CostCode=234 \
            --agent-profile \"{{Stateless:{{}},resourcePredictionsProfile:{{Manual:{{}}}},resourcePredictions:{{timezone:'UTC',daysData:[{{}},{{}},{{}},{{'09:00:00':2,'11:00:00':0}},{{}},{{}},{{}}]}}}}\" \
            ",
            checks=[
                self.check("name", "{poolName}"),
                self.check("resourceGroup", "{rg}"),
                self.check("tags.CostCode", "234"),
                self.check("agentProfile.resourcePredictions.timeZone", "UTC"),
                self.check("length(agentProfile.resourcePredictions.daysData)", 7),
                self.check("length(agentProfile.resourcePredictions.daysData[3])", 2),
            ],
        )

        # Create another pool
        self.cmd(
            "az mdp pool create \
            --name \"{poolName2}\" \
            --location \"{location}\" \
            --resource-group \"{rg}\" \
            --maximum-concurrency 1 \
            --identity \"type=userAssigned\" \"user-assigned-identities={{'{identityResourceId}':{{}}}}\" \
            --devcenter-project-resource-id \"{devcenterProjectResourceId}\" \
            --agent-profile \"stateless={{}}\" \
            --organization-profile \"azure-dev-ops={{organizations:[{{url:'{azureDevOpsOrgUrl}',parallelism:2}}],permissionProfile:{{kind:'CreatorOnly'}}}}\" \
            --fabric-profile \"vmss={{sku:{{name:Standard_D2ads_v5}},storageProfile:{{osDiskStorageAccountType:Standard}},images:[{{resourceId:'{imageResourceId}',buffer:*}}],osProfile:{{secretsManagementSettings:{{observedCertificates:[],keyExportable:false}},logonType:Service}}}}\" \
            ",
            checks=[
                self.check("identity.type", "UserAssigned"),
                self.check("name", "{poolName2}"),
                self.check("location", "{location}"),
                self.check("resourceGroup", "{rg}"),
                self.check("provisioningState", "Succeeded"),
                self.check("maximumConcurrency", 1)
            ]
        )

        # List pools
        self.cmd(
            "az mdp pool list --resource-group \"{rg}\" ",
            checks=[
                self.check("length(@)", 2),
            ],
        )

        # Delete first pool
        self.cmd(
            "az mdp pool delete --yes \
            --name \"{poolName}\" \
            --resource-group \"{rg}\" "
        )

        # List pools
        self.cmd(
            "az mdp pool list --resource-group \"{rg}\" ",
            checks=[
                self.check("length(@)", 1),
                self.check("[0].name", "{poolName2}")
            ],
        )

        # List agents of second pool
        self.cmd(
            "az mdp pool agent list --pool-name \"{poolName2}\" --resource-group \"{rg}\" ",
            checks=[
                self.check("length(@)", 0),
            ],
        )

    @ResourceGroupPreparer(
        name_prefix="clitest_mdp", key="rg", parameter_name="rg"
    )
    def test_mdp_create_error_scenario(self):
        self.kwargs.update(
            {
                "poolName": self.create_random_name(prefix="cli", length=24),
                "identityName": self.create_random_name(prefix="testid_", length=24),
            }
        )

        with self.assertRaises(HttpResponseError) as raises:
            self.cmd(
                "az mdp pool create "
                '--name "{poolName}" '
                '--location "{location}" '
                '--resource-group "{rg}"',
            ).get_output_in_json()

        assert 'Bad Request' in str(raises.exception.reason)
        assert raises.exception.status_code == 400
        assert 'ResourceCreationValidateFailed' in str(raises.exception)

    @AllowLargeResponse(size_kb=9999)
    def test_mdp_sku_scenario(self):
        # List skus
        skus = self.cmd("az mdp sku list --location westus").get_output_in_json()
        assert len(skus) > 0

    @AllowLargeResponse(size_kb=9999)
    def test_mdp_usage_scenario(self):
        # List skus
        usages = self.cmd("az mdp usage list --location westus").get_output_in_json()
        assert len(usages) > 0


POOL_ID = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg1/providers/Microsoft.DevOpsInfrastructure/pools/pool1"
DEVCENTER_PROJECT_ID = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg1/providers/Microsoft.DevCenter/projects/proj1"


def _pool(**properties):
    return {
        "id": POOL_ID,
        "name": "pool1",
        "type": "Microsoft.DevOpsInfrastructure/pools",
        "location": "eastus",
        "properties": {
            "provisioningState": "Succeeded",
            "maximumConcurrency": 1,
            "agentProfile": {"kind": "Stateless"},
            "organizationProfile": {"kind": "AzureDevOps", "organizations": [{"url": "https://dev.azure.com/contoso"}]},
            "fabricProfile": {"kind": "Vmss", "sku": {"name": "Standard_D2ads_v5"}, "images": [{"wellKnownImageName": "ubuntu-22.04"}]},
            **properties,
        },
    }


class MdpPoolRequestTest(unittest.TestCase):
    """Checks the requests az mdp sends, against a fake HTTP transport instead of Azure."""

    def setUp(self):
        patch_main_exception_handler(self)
        patch_load_cached_subscriptions(self)
        patch_retrieve_token_for_user(self)
        patch_long_run_operation_delay(self)
        patch_progress_controller(self)
        self.sent = []

    def _invoke(self, args, responses):
        def fake_request(_session, method, url, **kwargs):
            data = kwargs.get("data")
            self.sent.append((method, url, json.loads(data) if data else None))
            content = json.dumps(responses[method]).encode()
            response = requests.Response()
            response.status_code = 200
            response.reason = "OK"
            response.url = url
            response.headers["Content-Type"] = "application/json"
            response.raw = urllib3.HTTPResponse(body=io.BytesIO(content), status=200, preload_content=False)
            response._content = content
            return response

        with mock.patch.object(requests.Session, "request", autospec=True, side_effect=fake_request):
            DummyCli().invoke(args)

    def test_mdp_pool_create_without_devcenter_project(self):
        self._invoke(
            ["mdp", "pool", "create", "-g", "rg1", "-n", "pool1", "--location", "eastus",
             "--maximum-concurrency", "1",
             "--agent-profile", "stateless={}",
             "--organization-profile", "azure-dev-ops={organizations:[{url:'https://dev.azure.com/contoso'}]}",
             "--fabric-profile", "vmss={sku:{name:Standard_D2ads_v5},images:[{wellKnownImageName:'ubuntu-22.04'}]}"],
            {"PUT": _pool()})

        [(method, url, body)] = self.sent
        self.assertEqual(method, "PUT")
        # devCenterProjectResourceId is optional from api-version 2026-06-02.
        self.assertIn("api-version=2026-06-02", url)
        self.assertEqual(body["properties"]["maximumConcurrency"], 1)
        self.assertNotIn("devCenterProjectResourceId", body["properties"])

    def test_mdp_pool_update_keeps_devcenter_project(self):
        self._invoke(
            ["mdp", "pool", "update", "-g", "rg1", "-n", "pool1", "--maximum-concurrency", "2"],
            {"GET": _pool(devCenterProjectResourceId=DEVCENTER_PROJECT_ID), "PUT": _pool()})

        self.assertEqual([method for method, _, _ in self.sent], ["GET", "PUT"])
        put_properties = self.sent[1][2]["properties"]
        self.assertEqual(put_properties["maximumConcurrency"], 2)
        self.assertEqual(put_properties["devCenterProjectResourceId"], DEVCENTER_PROJECT_ID)
