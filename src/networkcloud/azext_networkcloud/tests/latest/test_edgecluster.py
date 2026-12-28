# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
#
# --------------------------------------------------------------------------------------------

"""Edge cluster CRUD, list, wait, and action scenarios."""

from azure.cli.testsdk import ScenarioTest

from .config import CONFIG
from .utils.output_checks import attr


def call_scenario1(test):
    """Test edge cluster CRUD, list, and wait operations."""
    resource_id = attr(test, "resourceId")
    resource_checks = [
        test.check("id", resource_id),
        test.check("name", attr(test, "name")),
        test.check("provisioningState", attr(test, "provisioningState")),
        test.check("kind", attr(test, "kind")),
        test.check("location", attr(test, "location")),
        test.check("clusterId", attr(test, "clusterId")),
        test.check("networkFabricId", attr(test, "networkFabricId")),
        test.check("extendedLocation.name", attr(test, "extendedLocation")),
        test.check("extendedLocation.type", attr(test, "extendedLocationType")),
    ]
    step_create(
        test,
        checks=resource_checks + [test.check("tags", attr(test, "tags"))],
    )
    step_wait_created(test)
    step_update(
        test,
        checks=resource_checks + [test.check("tags", attr(test, "tagsUpdate"))],
    )
    step_wait_updated(test)
    step_show(
        test,
        checks=resource_checks + [test.check("tags", attr(test, "tagsUpdate"))],
    )
    list_checks = [test.check(f"contains([].id, '{resource_id}')", True)]
    step_list_resource_group(test, checks=list_checks)
    step_list_subscription(test, checks=list_checks)
    step_delete(test)
    step_wait_deleted(test)


def step_create(test, checks=None):
    """Edge cluster create operation."""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud edgecluster create --resource-group {resourceGroup} "
        "--name {name} --location {location} --kind {kind} "
        "--extended-location name={extendedLocation} type={extendedLocationType} "
        "--cluster-id {clusterId} --network-fabric-id {networkFabricId} "
        "--tags {tags}",
        checks=checks,
    )


def step_update(test, checks=None):
    """Edge cluster update operation."""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud edgecluster update --resource-group {resourceGroup} "
        "--edge-cluster-name {name} --tags {tagsUpdate}",
        checks=checks,
    )


def step_rotate_credential(test, checks=None):
    """Rotate the configured edge cluster credentials."""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud edgecluster rotate-credential "
        "--resource-group {resourceGroup} --name {name} "
        "--credentials {credentials}",
        checks=checks,
    )


def step_scan_runtime(test, checks=None):
    """Run an edge cluster runtime protection scan."""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud edgecluster scan-runtime "
        "--resource-group {resourceGroup} --edge-cluster-name {name} "
        "--scan-activity {scanActivity}",
        checks=checks,
    )


def step_show(test, checks=None):
    """Edge cluster show operation."""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud edgecluster show --resource-group {resourceGroup} "
        "--name {name}",
        checks=checks,
    )


def step_list_resource_group(test, checks=None):
    """Edge cluster list by resource group operation."""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud edgecluster list --resource-group {resourceGroup}",
        checks=checks,
    )


def step_list_subscription(test, checks=None):
    """Edge cluster list by subscription operation."""
    if checks is None:
        checks = []
    test.cmd("az networkcloud edgecluster list", checks=checks)


def step_delete(test, checks=None):
    """Edge cluster delete operation."""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud edgecluster delete --resource-group {resourceGroup} "
        "--name {name} --yes",
        checks=checks,
    )


def step_wait_created(test, checks=None):
    """Wait for edge cluster creation."""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud edgecluster wait --resource-group {resourceGroup} "
        "--name {name} --created --interval 1 --timeout 60",
        checks=checks,
    )


def step_wait_updated(test, checks=None):
    """Wait for edge cluster update."""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud edgecluster wait --resource-group {resourceGroup} "
        "--name {name} --updated --interval 1 --timeout 60",
        checks=checks,
    )


def step_wait_deleted(test, checks=None):
    """Wait for edge cluster deletion."""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud edgecluster wait --resource-group {resourceGroup} "
        "--name {name} --deleted --interval 1 --timeout 60",
        checks=checks,
    )


class EdgeClusterScenarioTest(ScenarioTest):
    """Edge cluster scenario test."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.kwargs.update(
            {
                "name": CONFIG.get("EDGE_CLUSTER", "name"),
                "resourceGroup": CONFIG.get("EDGE_CLUSTER", "resource_group"),
                "resourceId": CONFIG.get("EDGE_CLUSTER", "resource_id"),
                "location": CONFIG.get("EDGE_CLUSTER", "location"),
                "kind": CONFIG.get("EDGE_CLUSTER", "kind"),
                "extendedLocation": CONFIG.get("EDGE_CLUSTER", "extended_location"),
                "extendedLocationType": CONFIG.get("EDGE_CLUSTER", "type"),
                "clusterId": CONFIG.get("EDGE_CLUSTER", "cluster_id"),
                "networkFabricId": CONFIG.get("EDGE_CLUSTER", "network_fabric_id"),
                "tags": CONFIG.get("EDGE_CLUSTER", "tags"),
                "tagsUpdate": CONFIG.get("EDGE_CLUSTER", "tags_update"),
                "provisioningState": CONFIG.get("EDGE_CLUSTER", "provisioning_state"),
                "credentials": CONFIG.get("EDGE_CLUSTER", "credentials"),
                "scanActivity": CONFIG.get("EDGE_CLUSTER", "scan_activity"),
                "operationStatus": CONFIG.get("EDGE_CLUSTER", "operation_status"),
            }
        )
        self.vcr.match_on = (*self.vcr.match_on, "body")

    def test_edgecluster_scenario1(self):
        """Test scenario for edge cluster CRUD, list, and wait operations."""
        call_scenario1(self)
        if not self.in_recording:
            self.assertTrue(self.cassette.all_played)

    def test_edgecluster_actions_scenario1(self):
        """Test credential rotation and runtime scanning on an existing edge cluster."""
        checks = [self.check("status", attr(self, "operationStatus"))]
        step_rotate_credential(self, checks=checks)
        step_scan_runtime(self, checks=checks)
        if not self.in_recording:
            self.assertTrue(self.cassette.all_played)
