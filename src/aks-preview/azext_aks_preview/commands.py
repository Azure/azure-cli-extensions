# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

from azure.cli.core.commands import CliCommandType

from azext_aks_preview._client_factory import (
    cf_agent_pools,
    cf_upgrade_insights,
    cf_managed_namespaces,
    cf_maintenance_configurations,
    cf_maintenance_windows,
    cf_managed_clusters,
    cf_mc_snapshots,
    cf_nodepool_snapshots,
    cf_machines,
    cf_operations,
    cf_load_balancers,
    cf_identity_bindings,
    cf_jwt_authenticators,
    cf_vm_skus,
    cf_prepared_image_specifications,
    cf_alert_configurations,
)

from azext_aks_preview._format import (
    aks_addon_list_available_table_format,
    aks_addon_list_table_format,
    aks_namespace_list_table_format,
    aks_addon_show_table_format,
    aks_agentpool_list_table_format,
    aks_agentpool_show_table_format,
    aks_agentpool_rollback_versions_table_format,
    aks_machine_list_table_format,
    aks_machine_show_table_format,
    aks_operation_show_table_format,
    aks_operation_list_table_format,
    aks_list_nodepool_snapshot_table_format,
    aks_list_snapshot_table_format,
    aks_list_table_format,
    aks_pod_identities_table_format,
    aks_pod_identity_exceptions_table_format,
    aks_show_nodepool_snapshot_table_format,
    aks_show_snapshot_table_format,
    aks_show_table_format,
    aks_upgrades_table_format,
    aks_versions_table_format,
    aks_mesh_revisions_table_format,
    aks_mesh_upgrades_table_format,
    aks_extension_list_table_format,
    aks_extension_show_table_format,
    aks_extension_types_list_table_format,
    aks_extension_type_show_table_format,
    aks_extension_type_versions_list_table_format,
    aks_extension_type_version_show_table_format,
    aks_jwtauthenticator_list_table_format,
    aks_jwtauthenticator_show_table_format,
    aks_list_vm_skus_table_format,
    aks_alert_config_list_table_format,
    aks_alert_config_show_table_format,
)

from azext_aks_preview.upgrade_insights import aks_upgrade_insights_table_format

from knack.log import get_logger

logger = get_logger(__name__)


def transform_mc_objects_with_custom_cas(result):
    # convert custom_ca_trust_certificates in bytes/bytearray format encoded in utf-8 to string
    if not result:
        return result
    from azure.cli.core.commands import AzCliCommandInvoker
    from azure.cli.core.util import todict
    from azure.core.paging import ItemPaged

    paged_types = (ItemPaged,)
    try:
        from msrest.paging import Paged
        paged_types = (ItemPaged, Paged)
    except ImportError:
        pass

    def _decode_custom_cas(custom_cas):
        decoded_custom_cas = []
        for custom_ca in custom_cas:
            if isinstance(custom_ca, str):
                decoded_custom_cas.append(custom_ca)
                continue
            try:
                decoded_custom_ca = custom_ca.decode("utf-8")
            except Exception:  # pylint: disable=broad-except
                logger.warning("failed to decode customCaTrustCertificates")
                decoded_custom_ca = None
            decoded_custom_cas.append(decoded_custom_ca)
        return decoded_custom_cas

    def _patch_mc_item(item):
        if isinstance(item, dict):
            security_profile = item.get("securityProfile")
            if isinstance(security_profile, dict):
                custom_cas = security_profile.get("customCaTrustCertificates")
                if custom_cas:
                    security_profile["customCaTrustCertificates"] = _decode_custom_cas(custom_cas)
            return item

        security_profile = getattr(item, "security_profile", None)
        if not security_profile:
            return item

        custom_cas = getattr(security_profile, "custom_ca_trust_certificates", None)
        if not custom_cas:
            return item

        # Assigning decoded str back to a TypeSpec base64 bytes field causes a second
        # base64 decode during CLI todict() serialization; convert to dict first instead.
        if getattr(item, "_is_model", False) or getattr(security_profile, "_is_model", False):
            item_dict = todict(item, AzCliCommandInvoker.remove_additional_prop_layer)
            sp_dict = item_dict.get("securityProfile")
            if isinstance(sp_dict, dict) and sp_dict.get("customCaTrustCertificates"):
                sp_dict["customCaTrustCertificates"] = _decode_custom_cas(
                    sp_dict["customCaTrustCertificates"]
                )
            return item_dict

        security_profile.custom_ca_trust_certificates = _decode_custom_cas(custom_cas)
        return item

    singular = False
    if isinstance(result, paged_types):
        result = list(result)

    if not isinstance(result, list):
        singular = True
        result = [result]

    transformed = [_patch_mc_item(r) for r in result]
    return transformed[0] if singular else transformed


# pylint: disable=too-many-statements
def load_command_table(self, _):
    managed_clusters_sdk = CliCommandType(
        operations_tmpl="azext_aks_preview.vendored_sdks.azure_mgmt_preview_aks."
        "operations._operations#ManagedClustersOperations.{}",
        operation_group="managed_clusters",
        client_factory=cf_managed_clusters,
    )

    agent_pools_sdk = CliCommandType(
        operations_tmpl="azext_aks_preview.vendored_sdks.azure_mgmt_preview_aks."
        "operations._operations#AgentPoolsOperations.{}",
        client_factory=cf_managed_clusters,
    )

    managed_namespaces_sdk = CliCommandType(
        operations_tmpl="azext_aks_preview.vendored_sdks.azure_mgmt_preview_aks."
        "operations._operations#ManagedNamespacesOperations.{}",
        client_factory=cf_managed_namespaces,
    )

    machines_sdk = CliCommandType(
        operations_tmpl="azext_aks_preview.vendored_sdks.azure_mgmt_preview_aks."
        "operations._operations#MachinesOperations.{}",
        client_factory=cf_managed_clusters,
    )

    operations_sdk = CliCommandType(
        operations_tmpl="azext_aks_preview.vendored_sdks.azure_mgmt_preview_aks."
        "operations._operations#OperationStatusResultOperations.{}",
        client_factory=cf_operations,
    )

    maintenance_configuration_sdk = CliCommandType(
        operations_tmpl="azext_aks_preview.vendored_sdks.azure_mgmt_preview_aks."
        "operations._operations#MaintenanceConfigurationsOperations.{}",
        client_factory=cf_maintenance_configurations,
    )

    maintenance_window_sdk = CliCommandType(
        operations_tmpl="azext_aks_preview.vendored_sdks.azure_mgmt_preview_aks."
        "operations._operations#MaintenanceWindowsOperations.{}",
        client_factory=cf_maintenance_windows,
    )

    nodepool_snapshot_sdk = CliCommandType(
        operations_tmpl="azext_aks_preview.vendored_sdks.azure_mgmt_preview_aks."
        "operations._operations#SnapshotsOperations.{}",
        client_factory=cf_nodepool_snapshots,
    )

    mc_snapshot_sdk = CliCommandType(
        operations_tmpl="azext_aks_preview.vendored_sdks.azure_mgmt_preview_aks."
        "operations._operations#ManagedClusterSnapshotsOperations.{}",
        client_factory=cf_mc_snapshots,
    )

    jwt_authenticators_sdk = CliCommandType(
        operations_tmpl="azext_aks_preview.vendored_sdks.azure_mgmt_preview_aks."
        "operations._operations#JWTAuthenticatorsOperations.{}",
        client_factory=cf_jwt_authenticators,
    )

    vm_skus_sdk = CliCommandType(
        operations_tmpl="azext_aks_preview.vendored_sdks.azure_mgmt_preview_aks."
        "operations._operations#VmSkusOperations.{}",
        client_factory=cf_vm_skus,
    )

    prepared_image_specifications_sdk = CliCommandType(
        operations_tmpl="azext_aks_preview.vendored_sdks.azure_mgmt_preview_aks_pis."
        "operations._operations#PreparedImageSpecificationsOperations.{}",
        client_factory=cf_prepared_image_specifications,
    )

    alert_configurations_sdk = CliCommandType(
        operations_tmpl="azext_aks_preview.vendored_sdks.azure_mgmt_preview_aks."
        "operations._operations#AlertConfigurationsOperations.{}",
        client_factory=cf_alert_configurations,
    )

    # AKS managed cluster commands
    with self.command_group(
        "aks",
        managed_clusters_sdk,
        client_factory=cf_managed_clusters,
        transform=transform_mc_objects_with_custom_cas,
    ) as g:
        g.custom_command("browse", "aks_browse")
        g.custom_command("create", "aks_create", supports_no_wait=True)
        g.custom_command("update", "aks_update", supports_no_wait=True)
        g.command(
            "get-upgrades",
            "get_upgrade_profile",
            table_transformer=aks_upgrades_table_format,
        )
        g.custom_command("upgrade", "aks_upgrade", supports_no_wait=True)
        g.custom_command("scale", "aks_scale", supports_no_wait=True)
        g.custom_command("delete", "aks_delete", supports_no_wait=True, confirmation=True)
        g.custom_show_command(
            "show", "aks_show", table_transformer=aks_show_table_format
        )
        g.custom_command("list", "aks_list", table_transformer=aks_list_table_format)
        g.custom_command("enable-addons", "aks_enable_addons", supports_no_wait=True)
        g.custom_command("disable-addons", "aks_disable_addons", supports_no_wait=True)
        g.custom_command("get-credentials", "aks_get_credentials")
        g.custom_command(
            "rotate-certs",
            "aks_rotate_certs",
            supports_no_wait=True,
            confirmation="Kubernetes will be unavailable during certificate rotation process.\n"
            + "Are you sure you want to perform this operation?",
        )
        g.custom_command("stop", "aks_stop", supports_no_wait=True)
        g.command("start", "begin_start", supports_no_wait=True)
        g.wait_command("wait")
        g.custom_command(
            "get-versions",
            "aks_get_versions",
            table_transformer=aks_versions_table_format,
        )
        # aks-preview only
        g.custom_command("kollect", "aks_kollect")
        g.custom_command("kanalyze", "aks_kanalyze")
        g.custom_command(
            "operation-abort", "aks_operation_abort", supports_no_wait=True
        )

    # AKS maintenance configuration commands
    with self.command_group(
        "aks maintenanceconfiguration",
        maintenance_configuration_sdk,
        client_factory=cf_maintenance_configurations,
    ) as g:
        g.custom_command("list", "aks_maintenanceconfiguration_list")
        g.custom_show_command("show", "aks_maintenanceconfiguration_show")
        g.custom_command("add", "aks_maintenanceconfiguration_add")
        g.custom_command("update", "aks_maintenanceconfiguration_update")
        g.custom_command("delete", "aks_maintenanceconfiguration_delete")

    # AKS maintenance window commands (peer ARM resource, preview API only).
    # Requires the Microsoft.ContainerService/AKSSharedMaintenanceWindowPreview
    # feature to be registered on the subscription; the RP enforces this and
    # surfaces 403 if it isn't.
    with self.command_group(
        "aks maintenancewindow",
        maintenance_window_sdk,
        client_factory=cf_maintenance_windows,
    ) as g:
        g.custom_command("list", "aks_maintenancewindow_list")
        g.custom_show_command("show", "aks_maintenancewindow_show")
        g.custom_command("create", "aks_maintenancewindow_create", supports_no_wait=True)
        g.custom_command("update", "aks_maintenancewindow_update", supports_no_wait=True)
        g.custom_command("delete", "aks_maintenancewindow_delete", supports_no_wait=True, confirmation=True)
        g.wait_command("wait")

    # AKS loadbalancer commands
    with self.command_group(
        "aks loadbalancer",
        client_factory=cf_load_balancers,
    ) as g:
        g.custom_command("list", "aks_loadbalancer_list")
        g.custom_show_command("show", "aks_loadbalancer_show")
        g.custom_command("add", "aks_loadbalancer_add")
        g.custom_command("update", "aks_loadbalancer_update")
        g.custom_command("delete", "aks_loadbalancer_delete")
        g.custom_command("rebalance-nodes", "aks_loadbalancer_rebalance_nodes")

    # AKS addon commands
    with self.command_group(
        "aks addon", managed_clusters_sdk, client_factory=cf_managed_clusters
    ) as g:
        g.custom_command(
            "list-available",
            "aks_addon_list_available",
            table_transformer=aks_addon_list_available_table_format,
        )
        g.custom_command(
            "list", "aks_addon_list", table_transformer=aks_addon_list_table_format
        )
        g.custom_show_command(
            "show", "aks_addon_show", table_transformer=aks_addon_show_table_format
        )
        g.custom_command("enable", "aks_addon_enable", supports_no_wait=True)
        g.custom_command("disable", "aks_addon_disable", supports_no_wait=True)
        g.custom_command("update", "aks_addon_update", supports_no_wait=True)

    # AKS managed namespace commands
    with self.command_group(
        "aks namespace",
        managed_namespaces_sdk,
        client_factory=cf_managed_namespaces,
    ) as g:
        g.custom_command("add", "aks_namespace_add", supports_no_wait=True)
        g.custom_command("update", "aks_namespace_update", supports_no_wait=True)
        g.custom_show_command("show", "aks_namespace_show")
        g.custom_command("list", "aks_namespace_list", table_transformer=aks_namespace_list_table_format)
        g.custom_command("delete", "aks_namespace_delete", supports_no_wait=True)
        g.custom_command("get-credentials", "aks_namespace_get_credentials")

    insights_custom = CliCommandType(operations_tmpl="azext_aks_preview.upgrade_insights#{}")
    with self.command_group(
        "aks upgrade-insights", custom_command_type=insights_custom,
        client_factory=cf_upgrade_insights, is_preview=True,
    ) as g:
        g.custom_command("create", "aks_upgrade_insights_create",
                         table_transformer=aks_upgrade_insights_table_format)
        g.custom_show_command("show", "aks_upgrade_insights_show",
                              table_transformer=aks_upgrade_insights_table_format)
        g.custom_command("list", "aks_upgrade_insights_list",
                         table_transformer=aks_upgrade_insights_table_format)

    with self.command_group(
        "aks nodepool upgrade-insights", custom_command_type=insights_custom,
        client_factory=cf_upgrade_insights, is_preview=True,
    ) as g:
        g.custom_command("create", "aks_nodepool_upgrade_insights_create",
                         table_transformer=aks_upgrade_insights_table_format)
        g.custom_show_command("show", "aks_nodepool_upgrade_insights_show",
                              table_transformer=aks_upgrade_insights_table_format)

    # AKS agent pool commands
    with self.command_group(
        "aks nodepool", agent_pools_sdk, client_factory=cf_agent_pools
    ) as g:
        g.custom_command(
            "list",
            "aks_agentpool_list",
            table_transformer=aks_agentpool_list_table_format,
        )
        g.custom_show_command(
            "show",
            "aks_agentpool_show",
            table_transformer=aks_agentpool_show_table_format,
        )
        g.custom_command("add", "aks_agentpool_add", supports_no_wait=True)
        g.custom_command("scale", "aks_agentpool_scale", supports_no_wait=True)
        g.custom_command("upgrade", "aks_agentpool_upgrade", supports_no_wait=True)
        g.custom_command("update", "aks_agentpool_update", supports_no_wait=True)
        g.custom_command("delete", "aks_agentpool_delete", supports_no_wait=True)
        g.custom_command("get-upgrades", "aks_agentpool_get_upgrade_profile")
        g.custom_command(
            "get-bootstrap-data",
            "aks_agentpool_get_bootstrap_data",
            sensitive_info=g.sensitive(
                sensitive_keys=["bootstrapToken", "caCertData"]
            ),
        )
        g.custom_command(
            "get-rollback-versions",
            "aks_agentpool_get_rollback_versions",
            table_transformer=aks_agentpool_rollback_versions_table_format
        )
        g.custom_command("rollback", "aks_agentpool_rollback", supports_no_wait=True)
        g.custom_command("stop", "aks_agentpool_stop", supports_no_wait=True)
        g.custom_command("start", "aks_agentpool_start", supports_no_wait=True)
        g.custom_command(
            "operation-abort", "aks_agentpool_operation_abort", supports_no_wait=True
        )
        g.custom_command(
            "delete-machines", "aks_agentpool_delete_machines", supports_no_wait=True
        )

    # AKS nodepool manual-scale command
    with self.command_group(
        "aks nodepool manual-scale", managed_clusters_sdk, client_factory=cf_agent_pools
    ) as g:
        g.custom_command("add", "aks_agentpool_manual_scale_add", supports_no_wait=True)
        g.custom_command("update", "aks_agentpool_manual_scale_update", supports_no_wait=True)
        g.custom_command("delete", "aks_agentpool_manual_scale_delete", supports_no_wait=True)

    # AKS nodepool auto-scale command
    with self.command_group(
        "aks nodepool auto-scale", managed_clusters_sdk, client_factory=cf_agent_pools
    ) as g:
        g.custom_command("add", "aks_agentpool_auto_scale_add", supports_no_wait=True)
        g.custom_command("update", "aks_agentpool_auto_scale_update", supports_no_wait=True)
        g.custom_command("delete", "aks_agentpool_auto_scale_delete", supports_no_wait=True)

    with self.command_group(
        "aks machine", machines_sdk, client_factory=cf_machines
    ) as g:
        g.custom_command(
            "list", "aks_machine_list", table_transformer=aks_machine_list_table_format
        )
        g.custom_show_command(
            "show", "aks_machine_show", table_transformer=aks_machine_show_table_format
        )
        g.custom_command("add", "aks_machine_add", supports_no_wait=True)
        g.custom_command("update", "aks_machine_update", supports_no_wait=True)

    with self.command_group(
        "aks operation", operations_sdk, client_factory=cf_operations
    ) as g:
        g.custom_show_command(
            "show", "aks_operation_show", table_transformer=aks_operation_show_table_format
        )
        g.custom_command(
            "show-latest", "aks_operation_show_latest", table_transformer=aks_operation_show_table_format
        )
        g.custom_command(
            "list", "aks_operation_list", table_transformer=aks_operation_list_table_format
        )

    # AKS draft commands
    with self.command_group(
        "aks draft", managed_clusters_sdk, client_factory=cf_managed_clusters
    ) as g:
        g.custom_command("create", "aks_draft_create")
        g.custom_command("setup-gh", "aks_draft_setup_gh")
        g.custom_command("generate-workflow", "aks_draft_generate_workflow")
        g.custom_command("up", "aks_draft_up")
        g.custom_command("update", "aks_draft_update")

    # AKS pod identity commands
    with self.command_group(
        "aks pod-identity", managed_clusters_sdk, client_factory=cf_managed_clusters
    ) as g:
        g.custom_command("add", "aks_pod_identity_add")
        g.custom_command("delete", "aks_pod_identity_delete")
        g.custom_command(
            "list",
            "aks_pod_identity_list",
            table_transformer=aks_pod_identities_table_format,
        )

    # AKS pod identity exception commands
    with self.command_group(
        "aks pod-identity exception",
        managed_clusters_sdk,
        client_factory=cf_managed_clusters,
    ) as g:
        g.custom_command("add", "aks_pod_identity_exception_add")
        g.custom_command("delete", "aks_pod_identity_exception_delete")
        g.custom_command("update", "aks_pod_identity_exception_update")
        g.custom_command(
            "list",
            "aks_pod_identity_exception_list",
            table_transformer=aks_pod_identity_exceptions_table_format,
        )

    # AKS egress commands
    with self.command_group(
        "aks egress-endpoints", managed_clusters_sdk, client_factory=cf_managed_clusters
    ) as g:
        g.custom_command("list", "aks_egress_endpoints_list")

    # AKS nodepool snapshot commands
    with self.command_group(
        "aks nodepool snapshot",
        nodepool_snapshot_sdk,
        client_factory=cf_nodepool_snapshots,
    ) as g:
        g.custom_command(
            "list",
            "aks_nodepool_snapshot_list",
            table_transformer=aks_list_nodepool_snapshot_table_format,
        )
        g.custom_show_command(
            "show",
            "aks_nodepool_snapshot_show",
            table_transformer=aks_show_nodepool_snapshot_table_format,
        )
        g.custom_command(
            "create", "aks_nodepool_snapshot_create", supports_no_wait=True
        )
        g.custom_command("update", "aks_nodepool_snapshot_update")
        g.custom_command(
            "delete", "aks_nodepool_snapshot_delete", supports_no_wait=True
        )

    # AKS mc snapshot commands
    with self.command_group(
        "aks snapshot", mc_snapshot_sdk, client_factory=cf_mc_snapshots
    ) as g:
        g.custom_command(
            "list",
            "aks_snapshot_list",
            table_transformer=aks_list_snapshot_table_format,
        )
        g.custom_show_command(
            "show",
            "aks_snapshot_show",
            table_transformer=aks_show_snapshot_table_format,
        )
        g.custom_command("create", "aks_snapshot_create", supports_no_wait=True)
        g.custom_command("delete", "aks_snapshot_delete", supports_no_wait=True)

    # AKS mesh commands
    with self.command_group(
        "aks mesh", managed_clusters_sdk, client_factory=cf_managed_clusters
    ) as g:
        g.custom_command("enable", "aks_mesh_enable", supports_no_wait=True)
        g.custom_command(
            "disable",
            "aks_mesh_disable",
            supports_no_wait=True,
            confirmation="Existing Azure Service Mesh Profile values will be reset.\n"
            + "Are you sure you want to perform this operation?"
        )
        g.custom_command(
            "enable-ingress-gateway",
            "aks_mesh_enable_ingress_gateway",
            supports_no_wait=True,
        )
        g.custom_command(
            "enable-egress-gateway",
            "aks_mesh_enable_egress_gateway",
            supports_no_wait=True,
        )
        g.custom_command(
            "disable-ingress-gateway",
            "aks_mesh_disable_ingress_gateway",
            supports_no_wait=True,
            confirmation=True,
        )
        g.custom_command(
            "disable-egress-gateway",
            "aks_mesh_disable_egress_gateway",
            supports_no_wait=True,
            confirmation=True,
        )
        g.custom_command(
            "get-revisions",
            "aks_mesh_get_revisions",
            table_transformer=aks_mesh_revisions_table_format,
        )
        g.custom_command(
            "get-upgrades",
            "aks_mesh_get_upgrades",
            table_transformer=aks_mesh_upgrades_table_format,
        )
        g.custom_command(
            "enable-istio-cni",
            "aks_mesh_enable_istio_cni",
            supports_no_wait=True,
        )
        g.custom_command(
            "disable-istio-cni",
            "aks_mesh_disable_istio_cni",
            supports_no_wait=True,
        )

    # AKS mesh upgrade commands
    with self.command_group(
        "aks mesh upgrade", managed_clusters_sdk, client_factory=cf_managed_clusters
    ) as g:
        g.custom_command("start", "aks_mesh_upgrade_start", supports_no_wait=True)
        g.custom_command("complete", "aks_mesh_upgrade_complete", supports_no_wait=True)
        g.custom_command("rollback", "aks_mesh_upgrade_rollback", supports_no_wait=True)

    # AKS applicationloadbalancer (Application Gateway for Containers) commands
    with self.command_group(
        "aks applicationloadbalancer", managed_clusters_sdk, client_factory=cf_managed_clusters
    ) as g:
        g.custom_command("enable", "aks_applicationloadbalancer_enable")
        g.custom_command("disable", "aks_applicationloadbalancer_disable", confirmation=True)
        g.custom_command("update", "aks_applicationloadbalancer_update")

    # AKS approuting commands
    with self.command_group(
        "aks approuting", managed_clusters_sdk, client_factory=cf_managed_clusters
    ) as g:
        g.custom_command("enable", "aks_approuting_enable")
        g.custom_command("disable", "aks_approuting_disable", confirmation=True)
        g.custom_command("update", "aks_approuting_update")

    # AKS approuting dns-zone commands
    with self.command_group(
        "aks approuting zone", managed_clusters_sdk, client_factory=cf_managed_clusters
    ) as g:
        g.custom_command("add", "aks_approuting_zone_add")
        g.custom_command("delete", "aks_approuting_zone_delete", confirmation=True)
        g.custom_command("update", "aks_approuting_zone_update")
        g.custom_command("list", "aks_approuting_zone_list")

    # AKS approuting default-domain commands
    with self.command_group(
        "aks approuting defaultdomain", managed_clusters_sdk, client_factory=cf_managed_clusters
    ) as g:
        g.custom_show_command("show", "aks_approuting_default_domain_show")

    # AKS approuting gateway istio commands
    with self.command_group(
        "aks approuting gateway istio", managed_clusters_sdk, client_factory=cf_managed_clusters
    ) as g:
        g.custom_command("enable", "aks_approuting_gateway_istio_enable")
        g.custom_command("disable", "aks_approuting_gateway_istio_disable", confirmation=True)

    # AKS check-network command
    with self.command_group(
        "aks check-network", managed_clusters_sdk, client_factory=cf_managed_clusters
    ) as g:
        g.custom_command("outbound", "aks_check_network_outbound")

    with self.command_group(
        "aks extension", managed_clusters_sdk, client_factory=cf_managed_clusters
    ) as g:
        g.custom_command('create', 'create_k8s_extension', supports_no_wait=True)
        g.custom_command('delete', 'delete_k8s_extension', supports_no_wait=True)
        g.custom_command(
            'list',
            'list_k8s_extension',
            table_transformer=aks_extension_list_table_format
        )
        g.custom_show_command(
            'show',
            'show_k8s_extension',
            table_transformer=aks_extension_show_table_format
        )
        g.custom_command('update', 'update_k8s_extension', supports_no_wait=True)

    with self.command_group(
        "aks extension type", managed_clusters_sdk, client_factory=cf_managed_clusters
    ) as g:
        g.custom_show_command(
            'show',
            'show_k8s_extension_type',
            table_transformer=aks_extension_type_show_table_format
        )
        g.custom_command(
            'list',
            'list_k8s_extension_types',
            table_transformer=aks_extension_types_list_table_format
        )

    with self.command_group(
        "aks extension type version", managed_clusters_sdk, client_factory=cf_managed_clusters
    ) as g:
        g.custom_show_command(
            'show',
            'show_k8s_extension_type_version',
            table_transformer=aks_extension_type_version_show_table_format
        )
        g.custom_command(
            'list',
            'list_k8s_extension_type_versions',
            table_transformer=aks_extension_type_versions_list_table_format
        )

# AKS identity binding commands
    with self.command_group(
        "aks identity-binding", managed_clusters_sdk, client_factory=cf_identity_bindings
    ) as g:
        g.custom_command("create", "aks_identity_binding_create")
        g.custom_command("update", "aks_identity_binding_update")
        g.custom_command("delete", "aks_identity_binding_delete")
        g.custom_show_command("show", "aks_identity_binding_show")
        g.custom_command("list", "aks_identity_binding_list")

    # AKS bastion
    with self.command_group(
        "aks bastion", managed_clusters_sdk, client_factory=cf_managed_clusters
    ) as g:
        g.custom_command("enable", "aks_bastion_enable", supports_no_wait=True)
        g.custom_command("disable", "aks_bastion_disable", supports_no_wait=True)
        g.custom_command("update", "aks_bastion_update", supports_no_wait=True)
        g.custom_command("tunnel", "aks_bastion_tunnel")

    # AKS jwt authenticator commands
    with self.command_group(
        "aks jwtauthenticator", jwt_authenticators_sdk, client_factory=cf_jwt_authenticators,
    ) as g:
        g.custom_command(
            "add",
            "aks_jwtauthenticator_add",
            supports_no_wait=True
        )
        g.custom_command(
            "update",
            "aks_jwtauthenticator_update",
            supports_no_wait=True
        )
        g.custom_command(
            "delete",
            "aks_jwtauthenticator_delete",
            supports_no_wait=True, confirmation=True
        )
        g.custom_command(
            "list",
            "aks_jwtauthenticator_list",
            table_transformer=aks_jwtauthenticator_list_table_format
        )
        g.custom_show_command(
            "show",
            "aks_jwtauthenticator_show",
            table_transformer=aks_jwtauthenticator_show_table_format
        )

    # AKS alert configuration commands
    with self.command_group(
        "aks alert-config", alert_configurations_sdk, client_factory=cf_alert_configurations,
    ) as g:
        g.custom_command(
            "add",
            "aks_alert_config_add",
            supports_no_wait=True
        )
        g.custom_command(
            "update",
            "aks_alert_config_update",
            supports_no_wait=True
        )
        g.custom_command(
            "delete",
            "aks_alert_config_delete",
            supports_no_wait=True, confirmation=True
        )
        g.custom_command(
            "list",
            "aks_alert_config_list",
            table_transformer=aks_alert_config_list_table_format
        )
        g.custom_show_command(
            "show",
            "aks_alert_config_show",
            table_transformer=aks_alert_config_show_table_format
        )

    # AKS list-vm-skus command
    with self.command_group(
        "aks", vm_skus_sdk, client_factory=cf_vm_skus
    ) as g:
        g.custom_command(
            "list-vm-skus",
            "aks_list_vm_skus",
            table_transformer=aks_list_vm_skus_table_format,
        )

    # AKS safeguards commands - override generated commands with custom classes
    with self.command_group('aks safeguards'):
        from .aks_safeguards_custom import AKSSafeguardsShowCustom as Show
        from .aks_safeguards_custom import AKSSafeguardsCreateCustom as Create
        from .aks_safeguards_custom import AKSSafeguardsUpdateCustom as Update
        from .aks_safeguards_custom import AKSSafeguardsDeleteCustom as Delete
        from .aks_safeguards_custom import AKSSafeguardsListCustom as List
        from .aks_safeguards_custom import AKSSafeguardsWaitCustom as Wait

        self.command_table["aks safeguards show"] = Show(loader=self)
        self.command_table["aks safeguards create"] = Create(loader=self)
        self.command_table["aks safeguards update"] = Update(loader=self)
        self.command_table["aks safeguards delete"] = Delete(loader=self)
        self.command_table["aks safeguards list"] = List(loader=self)
        self.command_table["aks safeguards wait"] = Wait(loader=self)

    with self.command_group("aks prepared-image-specification", prepared_image_specifications_sdk,
                            client_factory=cf_prepared_image_specifications) as g:
        g.custom_command(
            "create",
            "aks_prepared_image_specification_create",
            supports_no_wait=True,
        )
        g.custom_command(
            "update",
            "aks_prepared_image_specification_update",
        )
        g.custom_command(
            "delete",
            "aks_prepared_image_specification_delete",
            supports_no_wait=True,
            confirmation=True,
        )
        g.custom_command(
            "list",
            "aks_prepared_image_specification_list",
        )
        g.custom_show_command(
            "show",
            "aks_prepared_image_specification_show",
        )

    with self.command_group("aks prepared-image-specification version", prepared_image_specifications_sdk,
                            client_factory=cf_prepared_image_specifications) as g:
        g.custom_command(
            "delete",
            "aks_prepared_image_specification_version_delete",
            supports_no_wait=True,
            confirmation=True,
        )
        g.custom_command(
            "list",
            "aks_prepared_image_specification_version_list",
        )
        g.custom_show_command(
            "show",
            "aks_prepared_image_specification_version_show",
        )
