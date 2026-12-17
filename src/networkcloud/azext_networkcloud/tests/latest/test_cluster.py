# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
#
# --------------------------------------------------------------------------------------------
# pylint: disable=too-few-public-methods,unnecessary-pass,unused-argument


"""
Cluster tests scenarios
"""

import os

from azure.cli.testsdk import ResourceGroupPreparer, ScenarioTest
from azure.cli.testsdk.checkers import NoneCheck
from azure.cli.testsdk.scenario_tests import AllowLargeResponse

from .config import CONFIG
from .utils.output_checks import attr
from .utils.request_matchers import match_updated_fields


def cluster_show_checks(test, *, updated_rack=False):
    """Build Cluster show checks using the scenario's rack-definition values."""
    suffix = "Update" if updated_rack else ""
    return [
        test.exists("name"),
        test.exists("id"),
        test.check("analyticsWorkspaceId", attr(test, "analyticsWorkspaceId")),
        test.check("clusterLocation", attr(test, "clusterLocation")),
        test.check("clusterType", attr(test, "clusterType")),
        test.check("clusterVersion", attr(test, "clusterVersion")),
        test.check("networkFabricId", attr(test, "networkFabricId")),
        test.check(
            "aggregatorOrSingleRackDefinition.networkRackId",
            attr(
                test,
                "networkRackIdUpdate" if updated_rack else "networkRackIdResponse",
            ),
        ),
        test.check(
            "aggregatorOrSingleRackDefinition.rackSkuId",
            attr(test, f"rackSkuId{suffix}"),
        ),
        test.check(
            "aggregatorOrSingleRackDefinition.rackSerialNumber",
            attr(test, f"rackSerialNumber{suffix}"),
        ),
        test.check(
            "aggregatorOrSingleRackDefinition.rackLocation",
            attr(test, f"rackLocation{suffix}"),
        ),
        test.check(
            "aggregatorOrSingleRackDefinition.availabilityZone",
            attr(test, f"availabilityZone{suffix}"),
        ),
        test.check(
            "aggregatorOrSingleRackDefinition.storageApplianceConfigurationData[].serialNumber",
            [
                item["serialNumber"]
                for item in attr(test, "storageApplianceConfigurationData")
            ],
        ),
        test.check(
            "aggregatorOrSingleRackDefinition.bareMetalMachineConfigurationData[].serialNumber",
            [
                item["serialNumber"]
                for item in attr(test, "bareMetalMachineConfigurationData")
            ],
        ),
        test.check(
            "computeRackDefinitions", attr(test, "computeRackDefinitionsResponse")
        ),
    ]


def setup_scenario1(test):
    """Env setup_scenario1"""
    pass


def cleanup_scenario1(test):
    """Env cleanup_scenario1"""
    pass


def call_scenario1a(test):
    """# Testcase: scenario1a"""
    setup_scenario1(test)
    step_create_scenario1(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    step_update_aggregatorOrSingleRackDefinition(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    step_show(test, checks=cluster_show_checks(test, updated_rack=True))
    step_list_subscription(test, checks=[])
    step_list_resource_group(test, checks=[])
    step_delete(test, checks=[])
    cleanup_scenario1(test)


def call_scenario1b(test):
    """# Testcase: scenario1b"""
    setup_scenario1(test)
    step_create_scenario2(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    step_update_scenario2(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
            test.check("tags", attr(test, "tagsUpdate")),
            test.check("clusterLocation", attr(test, "clusterLocationUpdate")),
        ],
    )
    cleanup_scenario1(test)


def setup_scenario2(test):
    """Env setup_scenario2"""
    pass


def cleanup_scenario2(test):
    """Env cleanup_scenario2"""
    pass


def call_scenario2(test):
    """# Testcase: scenario2"""
    setup_scenario2(test)
    step_json_create(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    step_update_aggregatorOrSingleRackDefinition_json(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    step_show(test, checks=cluster_show_checks(test))
    step_list_subscription(test, checks=[])
    step_list_resource_group(test, checks=[])
    step_delete(test, checks=[])
    cleanup_scenario2(test)


def setup_scenario3(test):
    """Env setup_scenario3"""
    pass


def cleanup_scenario3(test):
    """Env cleanup_scenario3"""
    pass


def call_scenario3(test):
    """# Testcase: scenario3 separation of cluster creation and update processes with user-assigned identity for compatibility with the new cluster simulator"""
    setup_scenario3(test)
    step_create_with_uai(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    step_update_uai(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    step_show(test, checks=cluster_show_checks(test))
    step_list_subscription(test, checks=[])
    step_list_resource_group(test, checks=[])
    step_delete(test, checks=[])
    cleanup_scenario3(test)


def setup_scenario4(test):
    """Env setup_scenario4"""
    pass


def cleanup_scenario4(test):
    """Env cleanup_scenario4"""
    pass


def call_scenario4a(test):
    """# Testcase: scenario4 split of cluster deploy operation to work with the already created and deployed simulator"""
    setup_scenario4(test)
    step_deploy_sim_scenario1(test, checks=[NoneCheck()])
    cleanup_scenario4(test)


def call_scenario4b(test):
    """# Testcase: scenario4 split of cluster deploy operation to work with the already created and deployed simulator"""
    setup_scenario4(test)
    step_deploy_sim_scenario2(test, checks=[NoneCheck()])
    cleanup_scenario4(test)


def setup_scenario5(test):
    """Env setup_scenario5"""
    pass


def cleanup_scenario5(test):
    """Env cleanup_scenario5"""
    pass


def call_scenario5(test):
    """# Testcase: scenario5 split of cluster update version operation to work with the already created and deployed simulator"""
    setup_scenario5(test)
    step_update_version_sim(test, checks=[NoneCheck()])
    cleanup_scenario5(test)


def setup_scenario6(test):
    """Env setup_scenario6"""
    pass


def cleanup_scenario6(test):
    """Env cleanup_scenario6"""
    pass


def call_scenario6(test):
    """# Testcase: scenario6 split of cluster scan runtime operation to work with the already created and deployed simulator"""
    setup_scenario6(test)
    step_scan_runtime(
        test, checks=[test.check("status", attr(test, "operationStatus"))]
    )
    cleanup_scenario6(test)


def setup_scenario7(test):
    """Env setup_scenario7"""
    pass


def cleanup_scenario7(test):
    """Env cleanup_scenario7"""
    pass


def call_scenario7a(test):
    """# Testcase: scenario7 split of cluster update operation for user assigned identity, runtime protection configuration, secret-archive, strategy to work with the new cluster simulator"""
    setup_scenario7(test)
    step_create_scenario1(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    step_update_scenario1(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
            test.check("tags", attr(test, "tagsUpdate")),
            test.check("clusterLocation", attr(test, "clusterLocationUpdate")),
        ],
    )
    step_update_runtime_protection(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    step_update_secret_archive_settings_scenario1(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    step_update_strategy(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    step_update_uai(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    step_delete(test, checks=[])
    cleanup_scenario7(test)


def call_scenario7b(test):
    """# Testcase: scenario7 split of cluster update operation for user assigned identity, runtime protection configuration, secret-archive, strategy to work with the new cluster simulator"""
    setup_scenario7(test)
    step_update_secret_archive_settings_scenario2(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    step_update_secret_archive_settings_scenario3_open_bao_required_only(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    step_update_secret_archive_settings_scenario3_open_bao_all_params(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    step_update_secret_archive_settings_scenario3_hashicorp_required_only(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    step_update_secret_archive_settings_scenario3_hashicorp_all_params(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    cleanup_scenario7(test)


def call_scenario7c(test):
    """# Testcase: scenario7 split of cluster update operation for user assigned identity, runtime protection configuration, secret-archive, strategy to work with the new cluster simulator"""
    setup_scenario7(test)
    step_update_secret_archive_settings_scenario3_cyberark_required_only(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    step_update_secret_archive_settings_scenario3_cyberark_all_params(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    cleanup_scenario7(test)


def setup_scenario8(test):
    """Env setup_scenario8"""
    pass


def cleanup_scenario8(test):
    """Env cleanup_scenario8"""
    pass


def call_scenario8a(test):
    """# Testcase: scenario8 split of cluster continue update version operation to work with the already created and deployed simulator"""
    setup_scenario7(test)
    step_continue_update_version_sim_scenario1(test, checks=[NoneCheck()])
    cleanup_scenario8(test)


def call_scenario8b(test):
    """# Testcase: scenario8 split of cluster continue update version operation to work with the already created and deployed simulator"""
    setup_scenario7(test)
    step_continue_update_version_sim_scenario2(test, checks=[NoneCheck()])
    cleanup_scenario8(test)


def setup_scenario9(test):
    """Env setup_scenario6"""
    pass


def cleanup_scenario9(test):
    """Env cleanup_scenario9"""
    pass


def call_scenario9a(test):
    """# Testcase: scenario9 split of cluster update operation for vulnerability scanning setting to work with the already created and deployed simulator"""
    setup_scenario9(test)
    step_update_vulnerability_scanning_settings_scenario1(
        test,
        checks=[
            test.check("name", attr(test, "nameClusterUpdate")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    cleanup_scenario9(test)


def call_scenario9b(test):
    """# Testcase: scenario9 split of cluster update operation for vulnerability scanning setting to work with the already created and deployed simulator"""
    setup_scenario9(test)
    step_update_vulnerability_scanning_settings_scenario2(
        test,
        checks=[
            test.check("name", attr(test, "nameClusterUpdate")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    cleanup_scenario9(test)


def setup_scenario10(test):
    """Env setup_scenario10"""
    pass


def cleanup_scenario10(test):
    """Env cleanup_scenario10"""
    pass


def cleanup_scenario11(test):
    """Env cleanup_scenario11"""
    pass


def cleanup_scenario12(test):
    """Env cleanup_scenario12"""
    pass


def setup_scenario13(test):
    """Env setup_scenario13"""
    pass


def cleanup_scenario13(test):
    """Env cleanup_scenario13"""
    pass


def call_scenario13(test):
    """# Testcase: scenario13 cluster update with nullable properties set to null"""
    setup_scenario13(test)
    step_update_nullable_properties(
        test,
        checks=[
            test.check("name", attr(test, "nameClusterUpdate")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    cleanup_scenario13(test)


def call_scenario10(test):
    """# Testcase: scenario10 separation of cluster creation and update processes with user-assigned identity for compatibility with the new cluster simulator"""
    setup_scenario10(test)
    step_create_with_overrides(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    step_update_overrides(
        test,
        checks=[
            test.check("name", attr(test, "name")),
            test.check("provisioningState", attr(test, "provisioningState")),
        ],
    )
    step_show(test, checks=cluster_show_checks(test))
    step_list_subscription(test, checks=[])
    step_list_resource_group(test, checks=[])
    step_delete(test, checks=[])
    cleanup_scenario10(test)


def setup_scenario11(test):
    """Env setup_scenario11"""
    pass


def setup_scenario12(test):
    """Env setup_scenario12"""
    pass


def call_scenario11(test):
    """# Testcase: scenario11 inspect action"""
    setup_scenario11(test)
    step_update_inspect_secnario1(
        test, checks=[test.check("status", attr(test, "operationStatus"))]
    )
    cleanup_scenario11(test)


def call_scenario12(test):
    """# Testcase: scenario12 rotate credential action"""
    setup_scenario12(test)
    step_update_rotate_credential_secnario1(
        test, checks=[test.check("status", attr(test, "operationStatus"))]
    )
    cleanup_scenario12(test)


def step_create_scenario1(test, checks=None):
    """cluster create operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster create --name {name} --resource-group {rg} --extended-location "
        "name={extendedLocation} type={extendedLocationType} --location {location} --kind {kind} "
        "--cluster-location {clusterLocation} "
        "--cluster-sp application-id={applicationId} password={password} principal-id={principalId} "
        "tenant-id={tenantId} --cluster-type {clusterType} --cluster-version {clusterVersion} "
        "--compute-dt type={thresholdType} grouping={thresholdGrouping} value={thresholdValue} "
        "--network-fabric-id {networkFabricId} --managed-resource-group-configuration name={mrgGroupName} location={mrgGroupLocation} "
        "--aggregator-or-single-rack-definition network-rack-id={networkRackId} rack-sku-id={rackSkuId} "
        " rack-serial-number={rackSerialNumber} "
        " rack-location={rackLocation} "
        " availability-zone={availabilityZone} "
        " storage-appliance-configuration-data={storageApplianceConfigurationData} "
        " bare-metal-machine-configuration-data={bareMetalMachineConfigurationData} "
        "--tags {tags} --sa-settings identity-resource-id={miUserAssigned} identity-type={identityType} vault-uri={containerUrl} "
        "--update-strategy strategy-type={strategyType} threshold-type={strategyThresholdType} threshold-value={strategyThresholdValue} max-unavailable={maxUnavailable} wait-time-minutes={waitTimeMinutes}",
        checks=checks,
    )


def step_create_scenario2(test, checks=None):
    """cluster create operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster create --name {name} --resource-group {rg} --extended-location "
        "name={extendedLocation} type={extendedLocationType} --location {location} --kind {kind} "
        "--cluster-location {clusterLocation} "
        "--cluster-sp application-id={applicationId} password={password} principal-id={principalId} "
        "tenant-id={tenantId} --cluster-type {clusterTypeMultiRack} --cluster-version {clusterVersion} "
        "--compute-dt type={thresholdType} grouping={thresholdGrouping} value={thresholdValue} "
        "--network-fabric-id {networkFabricId} --managed-resource-group-configuration name={mrgGroupName} location={mrgGroupLocation} "
        "--aggregator-or-single-rack-definition network-rack-id={networkRackId} rack-sku-id={rackSkuId} "
        " rack-serial-number={rackSerialNumber} "
        " rack-location={rackLocation} "
        " availability-zone={availabilityZone} "
        " storage-appliance-configuration-data={storageApplianceConfigurationData} "
        " bare-metal-machine-configuration-data={bareMetalMachineConfigurationData} "
        "--tags {tags} --sa-settings identity-resource-id={miUserAssigned} identity-type={identityType} vault-uri={containerUrl} "
        "--update-strategy strategy-type={strategyType} threshold-type={strategyThresholdType} threshold-value={strategyThresholdValue} max-unavailable={maxUnavailable} wait-time-minutes={waitTimeMinutes} "
        "--compute-rack-definitions {computeRackDefinitions} ",
        checks=checks,
    )


def step_json_create(test, checks=None):
    """cluster create operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster create --name {name} --resource-group {rg} --extended-location "
        "name={extendedLocation} type={extendedLocationType} --location {location} --kind {kind} "
        "--cluster-location {clusterLocation} --mrg name={mrgGroupName} location={mrgGroupLocation} "
        "--cluster-service-principal application-id={applicationId} password={password} principal-id={principalId} "
        "tenant-id={tenantId} --cluster-type {clusterType} --cluster-version {clusterVersion} "
        "--compute-dt type={thresholdType} grouping={thresholdGrouping} value={thresholdValue} "
        "--network-fabric-id {networkFabricId} --aggregator-or-single-rack-definition {aggregatorOrSingleRackDefinitionDirectory} "
        "--tags {tags} --runtime-protection enforcement-level={enforcementLevel} "
        "--secret-archive-settings identity-resource-id={miUserAssigned} identity-type={identityType} vault-uri={containerUrl}",
        checks=checks,
    )


def step_create_with_uai(test, checks=None):
    """cluster create operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster create --cluster-name {name} --resource-group {rg} --extended-location "
        "name={extendedLocation} type={extendedLocationType} --location {location} --kind {kind} "
        "--ao-settings analytics-workspace-id={analyticsWorkspaceId} "
        "--cluster-location {clusterLocation} --co-settings container-url={containerUrl} "
        " identity-resource-id={uaiResourceId} identity-type={identityType} "
        "--cluster-service-principal application-id={applicationId} password={password} principal-id={principalId} "
        "tenant-id={tenantId} --cluster-type {clusterType} --cluster-version {clusterVersion} "
        "--compute-deployment-threshold type={thresholdType} grouping={thresholdGrouping} value={thresholdValue} "
        "--network-fabric-id {networkFabricId} --aggregator-or-single {aggregatorOrSingleRackDefinitionDirectory} "
        "--tags {tags} --runtime-protection enforcement-level={enforcementLevel} "
        "--mi-user-assigned={miUserAssigned} "
        "--nf-settings associated-identity.identity-type={identityType} "
        "associated-identity.user-assigned-identity-resource-id={miUserAssigned} "
        '--vs-settings container-scan="Enabled" ',
        checks=checks
        + [
            test.check(
                "networkFabricSettings.associatedIdentity",
                {
                    "identityType": attr(test, "identityType"),
                    "userAssignedIdentityResourceId": attr(test, "miUserAssigned"),
                },
            )
        ],
    )


def step_create_with_overrides(test, checks=None):
    """cluster create operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster create --name {name} --resource-group {rg} --extended-location "
        "name={extendedLocation} type={extendedLocationType} --location {location} --kind {kind} "
        "--analytics-output-settings analytics-workspace-id={analyticsWorkspaceId} "
        "--cluster-location {clusterLocation} --command-output-settings container-url={containerUrl} "
        " identity-resource-id={uaiResourceId} identity-type={identityType} overrides={storageOverrides} "
        "--cluster-service-principal application-id={applicationId} password={password} principal-id={principalId} "
        "tenant-id={tenantId} --cluster-type {clusterType} --cluster-version {clusterVersion} "
        "--compute-deployment-threshold type={thresholdType} grouping={thresholdGrouping} value={thresholdValue} "
        "--network-fabric-id {networkFabricId} --aggregator-or-single-rack-definition {aggregatorOrSingleRackDefinitionDirectory} "
        "--tags {tags} "
        "--mi-user-assigned={miUserAssigned} "
        '--vulnerability-scanning-settings container-scan="Enabled" ',
        checks=checks,
    )


# Cluster deploy action takes hours and requires at the moment a real lab or updates to the simulator to support it.
# The current test will execute the deploy command in async mode.
def step_deploy_sim_scenario1(test, checks=None):
    """cluster deploy operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster deploy --no-wait --name {nameDeploy} --resource-group {rgDeploy} --skip-validations-for-machines {skipValidationForMachines}",
        checks=checks,
    )


def step_deploy_sim_scenario2(test, checks=None):
    """cluster deploy operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster deploy --no-wait --cluster-name {nameDeploy} --resource-group {rgDeploy} --skip-val-machines {skipValidationForMachines}",
        checks=checks,
    )


def step_show(test, checks=None):
    """cluster show operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster show --name {name} --resource-group {rg}",
        checks=checks,
    )


def step_delete(test, checks=None):
    """cluster delete operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster delete --name {name} --resource-group {rg} --yes",
        checks=checks,
    )


def step_list_resource_group(test, checks=None):
    """cluster list by resource group operation"""
    if checks is None:
        checks = []
    test.cmd("az networkcloud cluster list --resource-group {rg}", checks=checks)


def step_list_subscription(test, checks=None):
    """cluster list by subscription operation"""
    if checks is None:
        checks = []
    test.cmd("az networkcloud cluster list", checks=checks)


def step_update_scenario1(test, checks=None):
    """cluster update operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster update --name {name} --cluster-location {clusterLocationUpdate}"
        " --tags {tagsUpdate} --resource-group {rg} "
        "--mi-user-assigned {miUserAssigned} "
        "--network-fabric-settings associated-identity.identity-type={identityType} "
        "associated-identity.user-assigned-identity-resource-id={miUserAssigned}",
        checks=checks
        + [
            test.check(
                "networkFabricSettings.associatedIdentity",
                {
                    "identityType": attr(test, "identityType"),
                    "userAssignedIdentityResourceId": attr(test, "miUserAssigned"),
                },
            )
        ],
    )


def step_update_scenario2(test, checks=None):
    """cluster update operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster update --name {name} --cluster-location {clusterLocationUpdate}"
        " --tags {tagsUpdate} --resource-group {rg} "
        "--compute-rack-definitions {computeRackDefinitions} ",
        checks=checks,
    )


# Cluster update-version action will take hours to complete.
# The current test will execute the cluster update-version command in async mode.
def step_update_version_sim(test, checks=None):
    """cluster update-version operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster update-version --cluster-name {nameUpdateVersion} --target-cluster-version {versionUpdateVersion} --resource-group {rgUpdateVersion} --safeguard-mode {safeguardMode} --no-wait",
        checks=checks,
    )


def step_continue_update_version_sim_scenario1(test, checks=None):
    """cluster continue-update-version operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster continue-update-version --name {nameClusterUpdate} --resource-group {rgClusterUpdate} --machine-group-targeting-mode {mgtMode} --safeguard-mode {safeguardMode} --no-wait",
        checks=checks,
    )


def step_continue_update_version_sim_scenario2(test, checks=None):
    """cluster continue-update-version operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster continue-update-version --cluster-name {nameClusterUpdate} --resource-group {rgClusterUpdate} --mode {mgtMode} --safeguard-mode {safeguardMode} --no-wait",
        checks=checks,
    )


def step_update_aggregatorOrSingleRackDefinition(test, checks=None):
    """cluster create operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster update --name {name} --resource-group {rg} "
        "--aggregator-or-single-rack-definition network-rack-id={networkRackIdUpdate}"
        " rack-sku-id={rackSkuIdUpdate}"
        " rack-serial-number={rackSerialNumberUpdate}"
        " rack-location={rackLocationUpdate}"
        " availability-zone={availabilityZoneUpdate}"
        " storage-appliance-configuration-data={storageApplianceConfigurationData}"
        " bare-metal-machine-configuration-data={bareMetalMachineConfigurationData} "
        "--compute-deployment-threshold type={thresholdType} grouping={thresholdGrouping} value={thresholdValue} "
        "--tags {tags} ",
        checks=checks,
    )


def step_update_aggregatorOrSingleRackDefinition_json(test, checks=None):
    """cluster create operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster update --name {name} --resource-group {rg} "
        "--aggregator-or-single-rack-definition {aggregatorOrSingleRackDefinitionDirectory} "
        "--compute-dt type={thresholdType} grouping={thresholdGrouping} value={thresholdValue} "
        "--tags {tags} ",
        checks=checks,
    )


def step_update_runtime_protection(test, checks=None):
    """cluster update for runtime-protection-configuration operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster update --name {name} --resource-group {rg} --runtime-protection enforcement-level={enforcementLevel} "
        "--cluster-sp application-id={applicationId} password={password} principal-id={principalId} tenant-id={tenantId}",
        checks=checks,
    )


def step_update_secret_archive_settings_scenario1(test, checks=None):
    """cluster update secret-archive-settings operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster update --cluster-name {name} --resource-group {rg} "
        "--secret-archive-settings identity-resource-id={miUserAssigned} "
        "identity-type={identityType} "
        "vault-uri={containerUrl} "
        "--cluster-service-principal application-id={applicationId} "
        "password={password} "
        "principal-id={principalId} "
        "tenant-id={tenantId}",
        checks=checks,
    )


def step_update_secret_archive_settings_scenario2(test, checks=None):
    """cluster update secret-archive-settings operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster update --name {name} --resource-group {rg} "
        "--sa-settings identity-resource-id={miUserAssigned} "
        "identity-type={identityType} "
        "vault-uri={containerUrl}",
        checks=checks,
    )


def step_update_secret_archive_settings_scenario3_open_bao_required_only(
    test, checks=None
):
    """cluster update secret-archive-settings operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster update --name {name} --resource-group {rg} "
        "--sa-settings identity-resource-id={miUserAssigned} "
        "identity-type={identityType} "
        "vault-uri={containerUrl} "
        "encryption-public-key='somepublickey' "
        "provider={secretArchiveProviderOpenBao} "
        "authentication-method={secretArchiveAuthenticationMethod}",
        checks=checks,
    )


def step_update_secret_archive_settings_scenario3_open_bao_all_params(
    test, checks=None
):
    """cluster update secret-archive-settings operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster update --name {name} --resource-group {rg} "
        "--sa-settings identity-resource-id={miUserAssigned} "
        "identity-type={identityType} "
        "vault-uri={containerUrl} "
        "encryption-public-key='somepublickey' "
        "provider={secretArchiveProviderOpenBao} "
        "authentication-method={secretArchiveAuthenticationMethod} "
        "authentication-mount-path={secretArchiveAuthenticationMountPath} "
        "application-role-id={secretArchiveApplicationRoleId} "
        "mount-path={secretArchiveOpenBaoMountPath} "
        "key-value-version={secretArchiveKeyValueVersion} "
        "namespace={secretArchiveNamespace} "
        "path-template={secretArchivePathTemplate}",
        checks=checks,
    )


def step_update_secret_archive_settings_scenario3_hashicorp_required_only(
    test, checks=None
):
    """cluster update secret-archive-settings operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster update --name {name} --resource-group {rg} "
        "--sa-settings identity-resource-id={miUserAssigned} "
        "identity-type={identityType} "
        "vault-uri={containerUrl} "
        "encryption-public-key='somepublickey' "
        "provider={secretArchiveProviderHashiCorp} "
        "authentication-method={secretArchiveAuthenticationMethod}",
        checks=checks,
    )


def step_update_secret_archive_settings_scenario3_hashicorp_all_params(
    test, checks=None
):
    """cluster update secret-archive-settings operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster update --name {name} --resource-group {rg} "
        "--sa-settings identity-resource-id={miUserAssigned} "
        "identity-type={identityType} "
        "vault-uri={containerUrl} "
        "encryption-public-key='somepublickey' "
        "provider={secretArchiveProviderHashiCorp} "
        "authentication-method={secretArchiveAuthenticationMethod} "
        "authentication-mount-path={secretArchiveAuthenticationMountPath} "
        "application-role-id={secretArchiveApplicationRoleId} "
        "mount-path={secretArchiveHashiCorpMountPath} "
        "key-value-version={secretArchiveKeyValueVersion} "
        "namespace={secretArchiveNamespace} "
        "path-template={secretArchivePathTemplate}",
        checks=checks,
    )


def step_update_secret_archive_settings_scenario3_cyberark_required_only(
    test, checks=None
):
    """cluster update secret-archive-settings operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster update --name {name} --resource-group {rg} "
        "--sa-settings identity-resource-id={miUserAssigned} "
        "identity-type={identityType} "
        "vault-uri={containerUrl} "
        "encryption-public-key='somepublickey' "
        "provider={secretArchiveProviderCyberArk} "
        "application-id={secretArchiveCyberArkApplicationId} "
        "safe-name={secretArchiveCyberArkSafeName}",
        checks=checks,
    )


def step_update_secret_archive_settings_scenario3_cyberark_all_params(
    test, checks=None
):
    """cluster update secret-archive-settings operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster update --name {name} --resource-group {rg} "
        "--sa-settings identity-resource-id={miUserAssigned} "
        "identity-type={identityType} "
        "vault-uri={containerUrl} "
        "encryption-public-key='somepublickey' "
        "provider={secretArchiveProviderCyberArk} "
        "application-id={secretArchiveCyberArkApplicationId} "
        "safe-name={secretArchiveCyberArkSafeName} "
        "object-name-template={secretArchiveCyberArkObjectNameTemplate} "
        "folder-name={secretArchiveCyberArkFolderName}",
        checks=checks,
    )


def step_update_strategy(test, checks=None):
    """cluster update strategy operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster update --name {name} --resource-group {rg} --update-strategy strategy-type={strategyType} threshold-type={strategyThresholdType} threshold-value={strategyThresholdValue} max-unavailable={maxUnavailable} wait-time-minutes={waitTimeMinutes}",
        checks=checks,
    )


def step_update_uai(test, checks=None):
    """cluster update user assigned identity with analytics and command output settings"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster update --name {name} --resource-group {rg} "
        "--mi-user-assigned={miUserAssigned} --analytics-output-settings analytics-workspace-id={analyticsWorkspaceId} "
        "identity-resource-id={uaiResourceId} identity-type={identityType} "
        "--command-output-settings container-url={containerUrl} identity-resource-id={uaiResourceId} identity-type={identityType}",
        checks=checks,
    )


def step_update_overrides(test, checks=None):
    """cluster update user assigned identity with analytics and command output settings"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster update --name {name} --resource-group {rg} "
        "--mi-user-assigned={miUserAssigned} --ao-settings analytics-workspace-id={analyticsWorkspaceId} "
        "identity-resource-id={uaiResourceId} identity-type={identityType} "
        "--co-settings container-url={containerUrl} identity-resource-id={uaiResourceId} identity-type={identityType} overrides={storageOverrides} "
        "--aggregator-or-single network-rack-id={networkRackId} rack-sku-id={rackSkuId} "
        " rack-serial-number={rackSerialNumber}"
        " rack-location={rackLocation}"
        " availability-zone={availabilityZone}"
        " storage-appliance-configuration-data={storageApplianceConfigurationData}"
        " bare-metal-machine-configuration-data={bareMetalMachineConfigurationData}",
        checks=checks,
    )


def step_scan_runtime(test, checks=None):
    """cluster scan-runtime operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster scan-runtime --name {nameScanActivity} --resource-group {rgScanActivity} --scan-activity {scanActivity} ",
        checks=checks,
    )


def step_update_vulnerability_scanning_settings_scenario1(test, checks=None):
    """cluster update for vulnerability-scanning-settings"""
    if checks is None:
        checks = []
    test.cmd(
        'az networkcloud cluster update --name {nameClusterUpdate} --resource-group {rgClusterUpdate} --vulnerability-scanning-settings container-scan="Enabled"  ',
        checks=checks,
    )


def step_update_vulnerability_scanning_settings_scenario2(test, checks=None):
    """cluster update for vulnerability-scanning-settings"""
    if checks is None:
        checks = []
    test.cmd(
        'az networkcloud cluster update --name {nameClusterUpdate} --resource-group {rgClusterUpdate} --vs-settings container-scan="Enabled"  ',
        checks=checks,
    )


def step_update_inspect_secnario1(test, checks=None):
    """cluster inspect operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster inspect --name {nameClusterUpdate} "
        "--resource-group {rg} "
        "--additional-actions {additionalActions} "
        "--filter-devices {filterDevices}",
        checks=checks,
    )


def step_update_rotate_credential_secnario1(test, checks=None):
    """cluster rotate-credential operation"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster rotate-credential --name {nameClusterUpdate} "
        "--resource-group {rg} --credentials {rotateCredential}",
        checks=checks,
    )


def step_update_nullable_properties(test, checks=None):
    """cluster update with nullable properties set to null"""
    if checks is None:
        checks = []
    test.cmd(
        "az networkcloud cluster update --name {nameClusterUpdate} --resource-group {rgClusterUpdate}"
        " --analytics-output-settings null"
        " --cluster-service-principal null"
        " --command-output-settings null"
        " --compute-deployment-threshold null"
        " --runtime-protection null"
        " --secret-archive-settings null"
        " --update-strategy null"
        " --vulnerability-scanning-settings null",
        checks=checks,
    )


class ClusterScenarioTest(ScenarioTest):
    """Cluster scenario test"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.kwargs.update(
            {
                "kind": CONFIG.get("CLUSTER", "kind"),
                "name": CONFIG.get("CLUSTER", "name"),
                "extendedLocation": CONFIG.get("CLUSTER", "extended_location"),
                "extendedLocationType": CONFIG.get("CLUSTER", "extended_location_type"),
                "rg": CONFIG.get("CLUSTER", "resource_group"),
                "location": CONFIG.get("CLUSTER", "location"),
                "analyticsWorkspaceId": CONFIG.get("CLUSTER", "analytics_workspace_id"),
                "clusterLocation": CONFIG.get("CLUSTER", "cluster_location"),
                "clusterLocationUpdate": CONFIG.get(
                    "CLUSTER", "cluster_location_update"
                ),
                "applicationId": CONFIG.get("CLUSTER", "application_id"),
                "password": CONFIG.get("CLUSTER", "password"),
                "principalId": CONFIG.get("CLUSTER", "principal_id"),
                "tenantId": CONFIG.get("CLUSTER", "tenant_id"),
                "clusterType": CONFIG.get("CLUSTER", "cluster_type"),
                "clusterVersion": CONFIG.get("CLUSTER", "cluster_version"),
                "thresholdType": CONFIG.get("CLUSTER", "threshold_type"),
                "thresholdGrouping": CONFIG.get("CLUSTER", "threshold_grouping"),
                "thresholdValue": CONFIG.get("CLUSTER", "threshold_value"),
                "mgtMode": CONFIG.get("CLUSTER", "machine_group_targeting_mode"),
                "safeguardMode": CONFIG.get("CLUSTER", "safeguard_mode"),
                "networkFabricId": CONFIG.get("CLUSTER", "network_fabric_id"),
                "networkRackId": CONFIG.get("CLUSTER", "network_rack_id"),
                "networkRackIdResponse": CONFIG.get(
                    "CLUSTER", "network_rack_id_response"
                ),
                "rackSkuId": CONFIG.get("CLUSTER", "rack_sku_id"),
                "rackSerialNumber": CONFIG.get("CLUSTER", "rack_serial_number"),
                "rackLocation": CONFIG.get("CLUSTER", "rack_location"),
                "availabilityZone": CONFIG.get("CLUSTER", "availability_zone"),
                "storageApplianceConfigurationData": CONFIG.get(
                    "CLUSTER", "storage_appliance_configuration_data"
                ),
                "bareMetalMachineConfigurationData": CONFIG.get(
                    "CLUSTER", "bare_metal_machine_configuration_data"
                ),
                "aggregatorOrSingleRackDefinitionDirectory": os.environ.get(
                    "AAZ_EXT_DIR", "."
                )
                + CONFIG.get(
                    "CLUSTER", "aggregator_or_single_rack_definition_directory"
                ),
                "tags": CONFIG.get("CLUSTER", "tags"),
                "tagsUpdate": CONFIG.get("CLUSTER", "tags_update"),
                "provisioningState": CONFIG.get("CLUSTER", "provisioning_state"),
                "nameUpdateVersion": CONFIG.get("CLUSTER", "name_update_version"),
                "rgUpdateVersion": CONFIG.get("CLUSTER", "rg_update_version"),
                "versionUpdateVersion": CONFIG.get("CLUSTER", "version_update_version"),
                "networkRackIdUpdate": CONFIG.get("CLUSTER", "network_rack_id_update"),
                "rackSkuIdUpdate": CONFIG.get("CLUSTER", "rack_sku_id_update"),
                "rackSerialNumberUpdate": CONFIG.get(
                    "CLUSTER", "rack_serial_number_update"
                ),
                "rackLocationUpdate": CONFIG.get("CLUSTER", "rack_location_update"),
                "availabilityZoneUpdate": CONFIG.get(
                    "CLUSTER", "availability_zone_update"
                ),
                "nameDelete": CONFIG.get("CLUSTER", "name_delete"),
                "rgDelete": CONFIG.get("CLUSTER", "rg_delete"),
                "nameDeploy": CONFIG.get("CLUSTER", "name_deploy"),
                "rgDeploy": CONFIG.get("CLUSTER", "rg_deploy"),
                "miUserAssigned": CONFIG.get("CLUSTER", "mi_user_assigned"),
                "identityType": CONFIG.get("CLUSTER", "identity_type"),
                "uaiResourceId": CONFIG.get("CLUSTER", "uai_resource_id"),
                "containerUrl": CONFIG.get("CLUSTER", "container_url"),
                "skipValidationForMachines": CONFIG.get(
                    "CLUSTER", "skip_validations_for_machines"
                ),
                "nameClusterUpdate": CONFIG.get("CLUSTER", "name_cluster_update"),
                "rgClusterUpdate": CONFIG.get("CLUSTER", "rg_cluster_update"),
                "enforcementLevel": CONFIG.get("CLUSTER", "enforcement_level_update"),
                "keyVaultId": CONFIG.get("CLUSTER", "key_vault_id_update"),
                "enabled": CONFIG.get("CLUSTER", "enabled_update"),
                "strategyType": CONFIG.get("CLUSTER", "strategy_type_update"),
                "strategyThresholdType": CONFIG.get(
                    "CLUSTER", "strategy_threshold_type_update"
                ),
                "strategyThresholdValue": CONFIG.get(
                    "CLUSTER", "strategy_threshold_value_update"
                ),
                "maxUnavailable": CONFIG.get(
                    "CLUSTER", "strategy_max_unavailable_update"
                ),
                "waitTimeMinutes": CONFIG.get("CLUSTER", "wait_time_minutes_update"),
                "nameScanActivity": CONFIG.get("CLUSTER", "name_scan"),
                "scanActivity": CONFIG.get("CLUSTER", "scan_activity"),
                "rgScanActivity": CONFIG.get("CLUSTER", "rg_scan_activity"),
                "storageOverrides": CONFIG.get("CLUSTER", "storage_overrides"),
                "mrgGroupName": CONFIG.get("CLUSTER", "mrg_name"),
                "mrgGroupLocation": CONFIG.get("CLUSTER", "mrg_location"),
                "computeRackDefinitions": os.environ.get("AAZ_EXT_DIR", ".")
                + CONFIG.get("CLUSTER", "compute_rack_definitions_directory"),
                "computeRackDefinitionsResponse": CONFIG.get(
                    "CLUSTER", "compute_rack_definitions_response"
                ),
                "clusterTypeMultiRack": CONFIG.get("CLUSTER", "cluster_type_multirack"),
                "additionalActions": CONFIG.get("CLUSTER", "inspect_actions"),
                "filterDevices": CONFIG.get("CLUSTER", "filter_devices"),
                "rotateCredential": CONFIG.get("CLUSTER", "rotate_credential"),
                "secretArchiveProviderOpenBao": CONFIG.get(
                    "CLUSTER", "secret_archive_provider_open_bao"
                ),
                "secretArchiveProviderHashiCorp": CONFIG.get(
                    "CLUSTER", "secret_archive_provider_hashi_corp"
                ),
                "secretArchiveProviderCyberArk": CONFIG.get(
                    "CLUSTER", "secret_archive_provider_cyber_ark"
                ),
                "secretArchiveAuthenticationMethod": CONFIG.get(
                    "CLUSTER", "secret_archive_authentication_method"
                ),
                "secretArchiveAuthenticationMountPath": CONFIG.get(
                    "CLUSTER", "secret_archive_authentication_mount_path"
                ),
                "secretArchiveApplicationRoleId": CONFIG.get(
                    "CLUSTER", "secret_archive_application_role_id"
                ),
                "secretArchiveOpenBaoMountPath": CONFIG.get(
                    "CLUSTER", "secret_archive_open_bao_mount_path"
                ),
                "secretArchiveHashiCorpMountPath": CONFIG.get(
                    "CLUSTER", "secret_archive_hashi_corp_mount_path"
                ),
                "secretArchiveKeyValueVersion": CONFIG.get(
                    "CLUSTER", "secret_archive_key_value_version"
                ),
                "secretArchiveNamespace": CONFIG.get(
                    "CLUSTER", "secret_archive_namespace"
                ),
                "secretArchivePathTemplate": CONFIG.get(
                    "CLUSTER", "secret_archive_path_template"
                ),
                "secretArchiveCyberArkApplicationId": CONFIG.get(
                    "CLUSTER", "secret_archive_cyber_ark_application_id"
                ),
                "secretArchiveCyberArkSafeName": CONFIG.get(
                    "CLUSTER", "secret_archive_cyber_ark_safe_name"
                ),
                "secretArchiveCyberArkObjectNameTemplate": CONFIG.get(
                    "CLUSTER", "secret_archive_cyber_ark_object_name_template"
                ),
                "secretArchiveCyberArkFolderName": CONFIG.get(
                    "CLUSTER", "secret_archive_cyber_ark_folder_name"
                ),
                "operationStatus": CONFIG.get("CLUSTER", "operation_status"),
            }
        )
        self.vcr.register_matcher("updated_fields", match_updated_fields)
        self.vcr.match_on = (*self.vcr.match_on, "updated_fields")

    @AllowLargeResponse()
    @ResourceGroupPreparer(
        name_prefix="clitest_rg"[:7],
        key="rg",
        parameter_name="rg",
        random_name_length=24,
    )
    def test_cluster_scenario1a(self):
        """test scenario for Cluster create operations"""
        call_scenario1a(self)

    @AllowLargeResponse()
    @ResourceGroupPreparer(
        name_prefix="clitest_rg"[:7],
        key="rg",
        parameter_name="rg",
        random_name_length=24,
    )
    def test_cluster_scenario1b(self):
        """test scenario for Cluster create operations"""
        call_scenario1b(self)

    @AllowLargeResponse()
    @ResourceGroupPreparer(
        name_prefix="clitest_rg"[:7],
        key="rg",
        parameter_name="rg",
        random_name_length=24,
    )
    def test_cluster_scenario2(self):
        """test scenario for Cluster create operations with json input"""
        call_scenario2(self)

    @AllowLargeResponse()
    @ResourceGroupPreparer(
        name_prefix="clitest_rg"[:7],
        key="rg",
        parameter_name="rg",
        random_name_length=24,
    )
    def test_cluster_scenario3(self):
        """test scenario for Cluster create operation with user assigned identity"""
        call_scenario3(self)

    def test_cluster_scenario4a(self):
        """test scenario for Cluster deploy operation"""
        call_scenario4a(self)

    def test_cluster_scenario4b(self):
        """test scenario for Cluster deploy operation"""
        call_scenario4b(self)

    # scenario5 will use the existing cluster resources created outside of the testing framework because of the API limitations
    def test_cluster_scenario5(self):
        """test scenario for Cluster update version operation"""
        call_scenario5(self)

    def test_cluster_scenario6(self):
        """test scenario for Cluster scan runtime operation"""
        call_scenario6(self)

    @AllowLargeResponse()
    @ResourceGroupPreparer(
        name_prefix="clitest_rg"[:7],
        key="rg",
        parameter_name="rg",
        random_name_length=24,
    )
    def test_cluster_scenario7a(self):
        """test scenario for Cluster update operation for user assigned identity, runtime protection configuration, secret-archive, strategy"""
        call_scenario7a(self)

    def test_cluster_scenario7b(self):
        """test scenario for Cluster update operation for user assigned identity, runtime protection configuration, secret-archive, strategy"""
        call_scenario7b(self)

    def test_cluster_scenario7c(self):
        """test scenario for Cluster update operation for user assigned identity, runtime protection configuration, secret-archive, strategy"""
        call_scenario7c(self)

    def test_cluster_scenario8a(self):
        """test scenario for Cluster continue update version operation"""
        call_scenario8a(self)

    def test_cluster_scenario8b(self):
        """test scenario for Cluster continue update version operation"""
        call_scenario8b(self)

    def test_cluster_scenario9a(self):
        """test scenario for Cluster vulnerablity setting update operation"""
        call_scenario9a(self)

    def test_cluster_scenario9b(self):
        """test scenario for Cluster vulnerablity setting update operation"""
        call_scenario9b(self)

    @AllowLargeResponse()
    @ResourceGroupPreparer(
        name_prefix="clitest_rg"[:7],
        key="rg",
        parameter_name="rg",
        random_name_length=24,
    )
    def test_cluster_scenario10(self):
        """test scenario for Cluster create and update operations with storage overrides"""
        call_scenario10(self)

    def test_cluster_scenario11(self):
        """test scenario for Cluster Inspect"""
        call_scenario11(self)

    def test_cluster_scenario12(self):
        """test scenario for Cluster Rotate Credential"""
        call_scenario12(self)

    def test_cluster_scenario13(self):
        """test scenario for Cluster update with nullable properties set to null"""
        call_scenario13(self)
