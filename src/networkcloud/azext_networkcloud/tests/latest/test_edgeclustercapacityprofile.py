# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
#
# --------------------------------------------------------------------------------------------

"""Edge cluster capacity profile CRUD, list, and wait scenarios."""

from azure.cli.testsdk import ScenarioTest

from .config import CONFIG
from .utils.output_checks import attr


def call_scenario1(test):
    """Test capacity profile CRUD, list, and wait operations."""
    resource_id = attr(test, "resourceId")
    resource_checks = [
        test.check("id", resource_id),
        test.check("name", attr(test, "name")),
        test.check("provisioningState", attr(test, "provisioningState")),
        test.check("scope", attr(test, "scope")),
        test.check("scopeReferences", attr(test, "scopeReferences")),
        test.check("location", attr(test, "location")),
        test.check("extendedLocation.name", attr(test, "extendedLocation")),
        test.check("extendedLocation.type", attr(test, "extendedLocationType")),
        test.check("capacityInfo", attr(test, "capacityInfo")),
        test.check("capabilityInfo", attr(test, "capabilityInfo")),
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
    step_list_resource_group(
        test,
        checks=[test.check(f"contains([].id, '{resource_id}')", True)],
    )
    step_delete(test)
    step_wait_deleted(test)


def step_create(test, checks=None):
    """Capacity profile create operation."""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud edgecluster capacityprofile create "
        "--resource-group {resourceGroup} --edge-cluster-name {edgeClusterName} "
        "--name {name} --location {location} "
        "--extended-location name={extendedLocation} type={extendedLocationType} "
        "--scope {scope} --scope-references {scopeReferences} --tags {tags}",
        checks=checks,
    )


def step_update(test, checks=None):
    """Capacity profile update operation."""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud edgecluster capacityprofile update "
        "--resource-group {resourceGroup} --edge-cluster-name {edgeClusterName} "
        "--capacity-profile-name {name} --scope {scope} "
        "--scope-references {scopeReferences} --tags {tagsUpdate}",
        checks=checks,
    )


def step_show(test, checks=None):
    """Capacity profile show operation."""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud edgecluster capacityprofile show "
        "--resource-group {resourceGroup} --edge-cluster-name {edgeClusterName} "
        "--name {name}",
        checks=checks,
    )


def step_list_resource_group(test, checks=None):
    """Capacity profile list by edge cluster operation."""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud edgecluster capacityprofile list "
        "--resource-group {resourceGroup} --edge-cluster-name {edgeClusterName}",
        checks=checks,
    )


def step_delete(test, checks=None):
    """Capacity profile delete operation."""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud edgecluster capacityprofile delete "
        "--resource-group {resourceGroup} --edge-cluster-name {edgeClusterName} "
        "--name {name} --yes",
        checks=checks,
    )


def step_wait_created(test, checks=None):
    """Wait for capacity profile creation."""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud edgecluster capacityprofile wait "
        "--resource-group {resourceGroup} --edge-cluster-name {edgeClusterName} "
        "--name {name} --created --interval 1 --timeout 60",
        checks=checks,
    )


def step_wait_updated(test, checks=None):
    """Wait for capacity profile update."""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud edgecluster capacityprofile wait "
        "--resource-group {resourceGroup} --edge-cluster-name {edgeClusterName} "
        "--name {name} --updated --interval 1 --timeout 60",
        checks=checks,
    )


def step_wait_deleted(test, checks=None):
    """Wait for capacity profile deletion."""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud edgecluster capacityprofile wait "
        "--resource-group {resourceGroup} --edge-cluster-name {edgeClusterName} "
        "--name {name} --deleted --interval 1 --timeout 60",
        checks=checks,
    )


class EdgeClusterCapacityProfileScenarioTest(ScenarioTest):
    """Edge cluster capacity profile scenario test."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.kwargs.update(
            {
                "name": CONFIG.get("EDGE_CLUSTER_CAPACITY_PROFILE", "name"),
                "resourceId": CONFIG.get(
                    "EDGE_CLUSTER_CAPACITY_PROFILE", "resource_id"
                ),
                "scope": CONFIG.get("EDGE_CLUSTER_CAPACITY_PROFILE", "scope"),
                "scopeReferences": CONFIG.get(
                    "EDGE_CLUSTER_CAPACITY_PROFILE", "scope_references"
                ),
                "capacityInfo": CONFIG.get(
                    "EDGE_CLUSTER_CAPACITY_PROFILE", "capacity_info"
                ),
                "capabilityInfo": CONFIG.get(
                    "EDGE_CLUSTER_CAPACITY_PROFILE", "capability_info"
                ),
                "edgeClusterName": CONFIG.get("EDGE_CLUSTER", "name"),
                "resourceGroup": CONFIG.get("EDGE_CLUSTER", "resource_group"),
                "location": CONFIG.get("EDGE_CLUSTER", "location"),
                "extendedLocation": CONFIG.get("EDGE_CLUSTER", "extended_location"),
                "extendedLocationType": CONFIG.get("EDGE_CLUSTER", "type"),
                "tags": CONFIG.get("EDGE_CLUSTER", "tags"),
                "tagsUpdate": CONFIG.get("EDGE_CLUSTER", "tags_update"),
                "provisioningState": CONFIG.get(
                    "EDGE_CLUSTER_CAPACITY_PROFILE", "provisioning_state"
                ),
            }
        )
        self.vcr.match_on = (*self.vcr.match_on, "body")

    def test_edgeclustercapacityprofile_scenario1(self):
        """Test scenario for capacity profile CRUD, list, and wait operations."""
        call_scenario1(self)
        if not self.in_recording:
            self.assertTrue(self.cassette.all_played)
