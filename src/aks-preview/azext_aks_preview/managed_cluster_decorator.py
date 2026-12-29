# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

# pylint: disable=too-many-lines
import copy
import datetime
import json
import os
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple, TypeVar, Union

import semver
from azext_aks_preview._consts import (
    CONST_AZURE_KEYVAULT_SECRETS_PROVIDER_ADDON_NAME,
    CONST_KMS_INFRASTRUCTURE_ENCRYPTION_ENABLED,
    CONST_AZURE_SERVICE_MESH_MODE_DISABLED,
    CONST_AZURE_SERVICE_MESH_MODE_ISTIO,
    CONST_AZURE_SERVICE_MESH_UPGRADE_COMMAND_COMPLETE,
    CONST_AZURE_SERVICE_MESH_UPGRADE_COMMAND_ROLLBACK,
    CONST_AZURE_SERVICE_MESH_UPGRADE_COMMAND_START,
    CONST_AZURE_SERVICE_MESH_DEFAULT_EGRESS_NAMESPACE,
    CONST_AZURE_SERVICE_MESH_PROXY_REDIRECTION_CNI_CHAINING,
    CONST_AZURE_SERVICE_MESH_PROXY_REDIRECTION_INIT_CONTAINERS,
    CONST_LOAD_BALANCER_SKU_BASIC,
    CONST_MANAGED_CLUSTER_SKU_NAME_BASE,
    CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC,
    CONST_MANAGED_CLUSTER_SKU_TIER_FREE,
    CONST_MANAGED_CLUSTER_SKU_TIER_PREMIUM,
    CONST_MANAGED_CLUSTER_SKU_TIER_STANDARD,
    CONST_NETWORK_DATAPLANE_CILIUM,
    CONST_NETWORK_PLUGIN_AZURE,
    CONST_NETWORK_PLUGIN_MODE_OVERLAY,
    CONST_NETWORK_POLICY_CILIUM,
    CONST_NODEPOOL_MODE_MANAGEDSYSTEM,
    CONST_PRIVATE_DNS_ZONE_NONE,
    CONST_PRIVATE_DNS_ZONE_SYSTEM,
    CONST_ROTATION_POLL_INTERVAL,
    CONST_SECRET_ROTATION_ENABLED,
    CONST_PRIVATE_DNS_ZONE_CONTRIBUTOR_ROLE,
    CONST_DNS_ZONE_CONTRIBUTOR_ROLE,
    CONST_ARTIFACT_SOURCE_CACHE,
    CONST_OUTBOUND_TYPE_NONE,
    CONST_OUTBOUND_TYPE_BLOCK,
    CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY_V2,
    CONST_IMDS_RESTRICTION_ENABLED,
    CONST_IMDS_RESTRICTION_DISABLED,
    CONST_AVAILABILITY_SET,
    CONST_VIRTUAL_MACHINES,
    CONST_MANAGED_GATEWAY_INSTALLATION_STANDARD,
    CONST_MANAGED_GATEWAY_INSTALLATION_DISABLED,
    CONST_APP_ROUTING_ISTIO_MODE_ENABLED,
    CONST_APP_ROUTING_ISTIO_MODE_DISABLED,
    CONST_ACNS_DATAPATH_ACCELERATION_MODE_BPFVETH,
    CONST_ACNS_DATAPATH_ACCELERATION_MODE_NONE,
    CONST_TRANSIT_ENCRYPTION_TYPE_MTLS,
    CONST_ADVANCED_NETWORKPOLICIES_L7,
    CONST_CONTAINER_NETWORK_LOGS_ENABLED,
    CONST_CONTAINER_NETWORK_LOGS_DISABLED,
    CONST_MONITORING_ENABLE_RETINA_NETWORK_FLAGS,
    CONST_CONTAINER_INSIGHTS_DEFAULT_SYSLOG_PORT,
)
from azext_aks_preview.azurecontainerstorage._consts import (
    CONST_ACSTOR_EXT_INSTALLATION_NAME,
    CONST_ACSTOR_V1_EXT_INSTALLATION_NAME,
    CONST_ACSTOR_VERSION_V1,
    CONST_DISTRIBUTED_ACCELERATOR_EXT_INSTALLATION_NAME,
    CONST_DISTRIBUTED_ACCELERATOR_K8S_EXTENSION_NAME,
)
from azext_aks_preview._helpers import (
    check_is_apiserver_vnet_integration_cluster,
    check_is_azure_cli_core_editable_installed,
    check_is_private_cluster,
    get_cluster_snapshot_by_snapshot_id,
    get_monitoring_addon_key,
    filter_hard_taints,
    read_aks_file,
    reset_agentpool_to_name_and_mode,
)
from azext_aks_preview._loadbalancer import create_load_balancer_profile
from azext_aks_preview._loadbalancer import (
    update_load_balancer_profile as _update_load_balancer_profile,
)
from azext_aks_preview._natgateway import create_nat_gateway_profile
from azext_aks_preview._natgateway import (
    update_nat_gateway_profile as _update_nat_gateway_profile
)
from azext_aks_preview._podidentity import (
    _fill_defaults_for_pod_identity_profile,
    _is_pod_identity_addon_enabled,
    _update_addon_pod_identity,
)
from azext_aks_preview._roleassignments import (
    add_role_assignment,
    add_role_assignment_executor
)
from azext_aks_preview.agentpool_decorator import (
    AKSPreviewAgentPoolAddDecorator,
    AKSPreviewAgentPoolUpdateDecorator,
)
from azext_aks_preview.azurecontainerstorage.acstor_ops import (
    perform_disable_azure_container_storage_v1,
    perform_enable_azure_container_storage_v1,
    perform_azure_container_storage_update,
    perform_enable_distributed_accelerator,
    perform_disable_distributed_accelerator,
)
from azext_aks_preview.azuremanagedlustre._helpers import (
    get_installed_extension as get_installed_azure_managed_lustre_extension,
    get_azure_managed_lustre_extension_client,
    should_install_extension as should_install_azure_managed_lustre_extension,
    validate_no_other_installation as validate_no_other_lustre_installation,
)
from azext_aks_preview.azuremanagedlustre._consts import CONST_AMLFS_TEARDOWN_CONFIRMATION
from azext_aks_preview.azuremanagedlustre._validators import (
    validate_azure_managed_lustre_node_compatibility,
    validate_azure_managed_lustre_params,
)
from azext_aks_preview.azuremanagedlustre.aml_ops import (
    perform_disable_azure_managed_lustre,
    perform_enable_azure_managed_lustre,
)
from azext_aks_preview.azuremonitormetrics.azuremonitorprofile import (
    ensure_azure_monitor_profile_prerequisites,
)
from azext_aks_preview.custom import (
    ensure_container_insights_for_monitoring_preview,
)
from azure.cli.command_modules.acs._client_factory import get_graph_client
from azure.cli.command_modules.acs._consts import (
    CONST_OUTBOUND_TYPE_LOAD_BALANCER,
    CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY,
    CONST_OUTBOUND_TYPE_USER_ASSIGNED_NAT_GATEWAY,
    CONST_OUTBOUND_TYPE_USER_DEFINED_ROUTING,
    CONST_LOAD_BALANCER_SKU_STANDARD,
    DecoratorEarlyExitException,
    DecoratorMode,
)
from azure.cli.command_modules.acs._helpers import (
    check_is_msi_cluster,
    format_parameter_name_to_option_name,
    safe_lower,
)
from azure.cli.command_modules.acs._validators import extract_comma_separated_string
from azure.cli.command_modules.acs.addonconfiguration import (
    sanitize_loganalytics_ws_resource_id,
)
from azure.cli.command_modules.acs.managed_cluster_decorator import (
    AKSManagedClusterContext,
    AKSManagedClusterCreateDecorator,
    AKSManagedClusterModels,
    AKSManagedClusterParamDict,
    AKSManagedClusterUpdateDecorator,
)
from azure.cli.core import AzCommandsLoader
from azure.cli.core.azclierror import (
    ArgumentUsageError,
    InvalidArgumentValueError,
    MutuallyExclusiveArgumentError,
    RequiredArgumentMissingError,
    UnknownError,
)
from azure.cli.core.util import sdk_no_wait
from azure.cli.core.commands import LongRunningOperation
from azure.cli.core.commands import AzCliCommand
from azure.cli.core.profiles import ResourceType
from azure.cli.core.util import get_file_json
from azure.core import MatchConditions
from azure.core.exceptions import AzureError
from azure.mgmt.containerservice.models import KubernetesSupportPlan
from azure.mgmt.core.tools import is_valid_resource_id, parse_resource_id, resource_id
from dateutil.parser import parse
from knack.log import get_logger
from knack.prompting import prompt_y_n
from knack.util import CLIError


logger = get_logger(__name__)

# Maximum size, in characters of the serialized JSON, of the --data-collection-settings payload.
# The settings are embedded in the data collection rule request, which the service rejects with
# "Request Header Fields Too Large" beyond roughly this size.
CONST_DATA_COLLECTION_SETTINGS_MAX_CHARS = 10000


def _get_etag_match_condition(if_match, if_none_match):
    """Convert if_match/if_none_match to etag/match_condition for the new SDK."""
    if if_match is not None:
        return if_match, MatchConditions.IfNotModified
    if if_none_match is not None:
        return if_none_match, MatchConditions.IfMissing
    return None, None


# type variables
ContainerServiceClient = TypeVar("ContainerServiceClient")
ContainerServiceNetworkProfileKubeProxyConfig = TypeVar("ContainerServiceNetworkProfileKubeProxyConfig")
ManagedCluster = TypeVar("ManagedCluster")
ManagedClusterAddonProfile = TypeVar("ManagedClusterAddonProfile")
ManagedClusterHTTPProxyConfig = TypeVar("ManagedClusterHTTPProxyConfig")
ManagedClusterSecurityProfileWorkloadIdentity = TypeVar("ManagedClusterSecurityProfileWorkloadIdentity")
ManagedClusterOIDCIssuerProfile = TypeVar("ManagedClusterOIDCIssuerProfile")
ManagedClusterSnapshot = TypeVar("ManagedClusterSnapshot")
ManagedClusterStorageProfile = TypeVar('ManagedClusterStorageProfile')
ManagedClusterStorageProfileDiskCSIDriver = TypeVar('ManagedClusterStorageProfileDiskCSIDriver')
ManagedClusterStorageProfileFileCSIDriver = TypeVar('ManagedClusterStorageProfileFileCSIDriver')
ManagedClusterStorageProfileBlobCSIDriver = TypeVar('ManagedClusterStorageProfileBlobCSIDriver')
ManagedClusterStorageProfileSnapshotController = TypeVar('ManagedClusterStorageProfileSnapshotController')
ManagedClusterIngressProfileWebAppRouting = TypeVar("ManagedClusterIngressProfileWebAppRouting")
ManagedClusterIngressProfileNginx = TypeVar("ManagedClusterIngressProfileNginx")
ManagedClusterSecurityProfileDefender = TypeVar("ManagedClusterSecurityProfileDefender")
ManagedClusterWorkloadProfileVerticalPodAutoscaler = TypeVar("ManagedClusterWorkloadProfileVerticalPodAutoscaler")
ManagedClusterLoadBalancerProfile = TypeVar("ManagedClusterLoadBalancerProfile")
ServiceMeshProfile = TypeVar("ServiceMeshProfile")
ResourceReference = TypeVar("ResourceReference")


def _get_monitoring_addon_key_from_consts(addon_profiles, addon_consts):
    """Thin wrapper around get_monitoring_addon_key that unpacks addon_consts dict."""
    return get_monitoring_addon_key(
        addon_profiles,
        addon_consts.get("CONST_MONITORING_ADDON_NAME"),
    )


def _get_container_insights_profile(mc):
    """Return the Azure Monitor Profile containerInsights object, or None."""
    azure_monitor_profile = getattr(mc, "azure_monitor_profile", None) if mc is not None else None
    if azure_monitor_profile is None:
        return None
    return getattr(azure_monitor_profile, "container_insights", None)


def _is_container_insights_enabled(mc):
    """Whether Azure Monitor logs are enabled through the AMP containerInsights profile."""
    container_insights = _get_container_insights_profile(mc)
    return bool(container_insights and container_insights.enabled)


def _is_monitoring_enabled_on_mc(mc, addon_consts):
    """Whether Azure Monitor logs are enabled through either the AMP profile or the legacy addon."""
    if _is_container_insights_enabled(mc):
        return True
    addon_profiles = getattr(mc, "addon_profiles", None) if mc is not None else None
    if not addon_profiles:
        return False
    addon_key = _get_monitoring_addon_key_from_consts(addon_profiles, addon_consts)
    return bool(addon_profiles.get(addon_key) and addon_profiles[addon_key].enabled)


def _apply_container_insights_settings(container_insights, syslog_port, disable_prometheus_scraping):
    """Write the optional AMP containerInsights tuning fields, leaving unset ones untouched."""
    if syslog_port is not None:
        container_insights.syslog_port = syslog_port
    if disable_prometheus_scraping is not None:
        container_insights.disable_prometheus_metrics_scraping = disable_prometheus_scraping


def _reset_container_insights_to_defaults(container_insights):
    """Reset the AMP containerInsights settings back to their documented defaults.

    The RP copies a containerInsights field from the request onto the cluster only when the
    field is present (see ``ApplyAzureMonitorProfileContainerInsights``), so leaving a field
    as ``None`` preserves whatever the cluster already has. Disabling therefore has to write
    the defaults explicitly, otherwise a later re-enable silently inherits the old syslog port,
    scraping choice and container network logs setting.

    ``logAnalyticsWorkspaceResourceId`` is deliberately left alone. It is a resource-id typed
    field, and blanking it makes the RP mirror the empty string into
    ``addonProfiles.omsagent.config.logAnalyticsWorkspaceResourceID``; ARM then rejects every
    later write of the cluster with ``LinkedInvalidPropertyId``, which would break unrelated
    ``az aks update`` calls too. The stale id is inert once ``enabled`` is false, and the enable
    path always overwrites it with a freshly resolved workspace, so nothing is inherited.
    """
    container_insights.enabled = False
    container_insights.syslog_port = CONST_CONTAINER_INSIGHTS_DEFAULT_SYSLOG_PORT
    container_insights.disable_prometheus_metrics_scraping = False
    container_insights.container_network_logs = CONST_CONTAINER_NETWORK_LOGS_DISABLED


def _is_service_principal_cluster(mc):
    """Whether the cluster authenticates to Azure with a service principal instead of an identity.

    Managed-identity clusters report ``servicePrincipalProfile.clientId == "msi"``, so any other
    non-empty client id means a real service principal. A missing profile means managed identity.
    """
    service_principal_profile = getattr(mc, "service_principal_profile", None) if mc is not None else None
    if service_principal_profile is None:
        return False
    client_id = getattr(service_principal_profile, "client_id", None)
    if not client_id:
        return False
    return client_id.lower() != "msi"


def _raise_if_service_principal_cluster(mc):
    """Reject --enable-azure-monitor-logs on a service principal cluster.

    The Azure Monitor Profile has no shared-key/``useAADAuth`` concept: the agent authenticates
    to the Log Analytics workspace with the cluster's managed identity. A service principal
    cluster has no such identity, so the onboarding cannot work and is rejected up front.
    """
    if _is_service_principal_cluster(mc):
        raise ArgumentUsageError(
            "'--enable-azure-monitor-logs' cannot be used on clusters with service principal "
            "authentication. Azure Monitor logs onboards through the Azure Monitor Profile, "
            "which requires the cluster to use a managed identity. Update the cluster to use a "
            "managed identity with 'az aks update --enable-managed-identity', then retry."
        )


def _is_container_network_logs_enabled_on_mc(mc, addon_consts):
    """Whether container network logs are on, via the AMP profile or the legacy addon config key."""
    container_insights = _get_container_insights_profile(mc)
    amp_value = str(getattr(container_insights, "container_network_logs", None) or "") \
        if container_insights else ""
    if amp_value:
        return amp_value.lower() == CONST_CONTAINER_NETWORK_LOGS_ENABLED.lower()
    addon_profiles = getattr(mc, "addon_profiles", None) if mc is not None else None
    if not addon_profiles:
        return False
    addon_key = _get_monitoring_addon_key_from_consts(addon_profiles, addon_consts)
    addon_profile = addon_profiles.get(addon_key)
    config = (addon_profile.config or {}) if addon_profile else {}
    return str(config.get(CONST_MONITORING_ENABLE_RETINA_NETWORK_FLAGS, "")).lower() == "true"


def _is_azure_monitor_metrics_enabled(mc):
    """Whether managed Prometheus (Azure Monitor metrics) is enabled on the cluster."""
    return bool(
        mc and
        mc.azure_monitor_profile and
        mc.azure_monitor_profile.metrics and
        mc.azure_monitor_profile.metrics.enabled
    )


def _is_opentelemetry_metrics_enabled(mc):
    """Whether the OpenTelemetry metrics receiver is enabled on the cluster."""
    return bool(
        mc and
        mc.azure_monitor_profile and
        mc.azure_monitor_profile.app_monitoring and
        mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics and
        mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics.enabled
    )


def _is_private_cluster_on_mc(mc):
    """Whether the cluster is private according to its own state.

    The AMPLS provisioning guard needs to know whether the cluster is private, but
    get_enable_private_cluster() only falls back to the ManagedCluster in create mode; in update
    mode it returns the command line flag, which is None unless --enable-private-cluster was
    passed again. Callers combine this with that getter so that 'az aks update
    --ampls-resource-id <id>' works on a cluster that is already private.
    """
    return bool(
        mc and
        mc.api_server_access_profile and
        mc.api_server_access_profile.enable_private_cluster
    )


def _is_opentelemetry_logs_traces_enabled(mc):
    """Whether the OpenTelemetry logs and traces receiver is enabled on the cluster."""
    return bool(
        mc and
        mc.azure_monitor_profile and
        mc.azure_monitor_profile.app_monitoring and
        mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces and
        mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.enabled
    )


def _get_addon_config_value(config, key):
    """Case-insensitive lookup of an addon config value.

    ARM echoes addon config keys back in whatever casing they were written with, and the RP
    reads them case-insensitively (``GetChangedAddonConfigValue``), so match that here.
    """
    if not config or not key:
        return None
    if key in config:
        return config[key]
    lowered = key.lower()
    for existing_key, value in config.items():
        if existing_key.lower() == lowered:
            return value
    return None


def _get_monitoring_addon_profile(cluster, addon_consts):
    """Return the omsagent addon profile object for a cluster, or None."""
    addon_profiles = getattr(cluster, "addon_profiles", None) if cluster is not None else None
    if not addon_profiles:
        return None
    addon_key = _get_monitoring_addon_key_from_consts(addon_profiles, addon_consts)
    return addon_profiles.get(addon_key)


def _is_monitoring_aad_auth(cluster, addon_consts):
    """Whether Azure Monitor logs uses managed identity (AAD) auth on this cluster.

    The AMP containerInsights profile carries no auth information, and the RP mirrors a legacy
    addon into it (``overwriteAzureMonitorProfileWithOMSAgentAddonProfile``), so a cluster
    onboarded with shared-key auth still ends up with a containerInsights profile. The presence
    of that profile is therefore inconclusive, and the omsagent addon config is the only
    authoritative source of the auth mode.

    Mirror the RP's derivation exactly:

    * no omsagent addon at all -> fresh onboarding, which always defaults to AAD auth
    * addon present but disabled -> a re-enable, which the RP also treats as fresh onboarding
    * otherwise -> the addon's ``useAADAuth`` value, where absent or empty means legacy auth
    """
    addon_profile = _get_monitoring_addon_profile(cluster, addon_consts)
    if addon_profile is None or not addon_profile.enabled:
        return True
    msi_auth_key = addon_consts.get("CONST_MONITORING_USING_AAD_MSI_AUTH")
    return str(_get_addon_config_value(addon_profile.config, msi_auth_key) or "").lower() == "true"


def _build_monitoring_addon_shim(cluster, models, addon_consts):
    """Build the object that drives DCR/DCE/DCRA/AMPLS provisioning.

    ``ensure_container_insights_for_monitoring`` reads only ``enabled`` and the workspace id
    out of ``config``. Synthesizing those from the AMP containerInsights profile lets the
    provisioning run without the legacy omsagent addon being present, while the fallback keeps
    clusters onboarded before the AMP switch working unchanged.

    The auth mode is derived separately via :func:`_is_monitoring_aad_auth` rather than assumed
    from the AMP profile, because the RP mirrors legacy shared-key clusters into that profile.
    """
    workspace_key = addon_consts.get("CONST_MONITORING_LOG_ANALYTICS_WORKSPACE_RESOURCE_ID")
    msi_auth_key = addon_consts.get("CONST_MONITORING_USING_AAD_MSI_AUTH")

    container_insights = _get_container_insights_profile(cluster)
    if container_insights and container_insights.enabled and container_insights.log_analytics_workspace_resource_id:
        return models.ManagedClusterAddonProfile(
            enabled=True,
            config={
                workspace_key: container_insights.log_analytics_workspace_resource_id,
                msi_auth_key: "true" if _is_monitoring_aad_auth(cluster, addon_consts) else "false",
            },
        )

    addon_profile = _get_monitoring_addon_profile(cluster, addon_consts)
    if addon_profile is not None:
        return addon_profile
    return None


# pylint: disable=too-few-public-methods
class AKSPreviewManagedClusterModels(AKSManagedClusterModels):
    """Store the models used in aks series of commands.

    The api version of the class corresponding to a model is determined by resource_type.
    """
    def __init__(self, cmd: AzCommandsLoader, resource_type: ResourceType):
        super().__init__(cmd, resource_type)
        # holder for pod identity related models
        self.__pod_identity_models = None
        # holder for nat gateway related models (overridden for V2 support)
        self.__nat_gateway_models = None

    @property
    def nat_gateway_models(self) -> SimpleNamespace:
        """Get nat gateway related models, including V2 sub-models.

        Overridden from base class to add ManagedClusterNATGatewayProfileOutboundIPs
        and ManagedClusterNATGatewayProfileOutboundIpPrefixes for V2 support.

        :return: SimpleNamespace
        """
        if self.__nat_gateway_models is None:
            nat_gateway_models = {}
            nat_gateway_models["ManagedClusterNATGatewayProfile"] = (
                self.ManagedClusterNATGatewayProfile if hasattr(self, "ManagedClusterNATGatewayProfile") else None
            )
            nat_gateway_models["ManagedClusterManagedOutboundIPProfile"] = (
                self.ManagedClusterManagedOutboundIPProfile
                if hasattr(self, "ManagedClusterManagedOutboundIPProfile")
                else None
            )
            nat_gateway_models["ManagedClusterNATGatewayProfileOutboundIPs"] = (
                self.ManagedClusterNATGatewayProfileOutboundIPs
                if hasattr(self, "ManagedClusterNATGatewayProfileOutboundIPs")
                else None
            )
            nat_gateway_models["ManagedClusterNATGatewayProfileOutboundIpPrefixes"] = (
                self.ManagedClusterNATGatewayProfileOutboundIpPrefixes
                if hasattr(self, "ManagedClusterNATGatewayProfileOutboundIpPrefixes")
                else None
            )
            self.__nat_gateway_models = SimpleNamespace(**nat_gateway_models)
        return self.__nat_gateway_models

    @property
    def pod_identity_models(self) -> SimpleNamespace:
        """Get pod identity related models.

        The models are stored in a SimpleNamespace object, could be accessed by the dot operator like
        `pod_identity_models.ManagedClusterPodIdentityProfile`.

        :return: SimpleNamespace
        """
        if self.__pod_identity_models is None:
            pod_identity_models = {}
            pod_identity_models["ManagedClusterPodIdentityProfile"] = (
                self.ManagedClusterPodIdentityProfile  # pylint: disable=no-member
            )
            pod_identity_models["ManagedClusterPodIdentityException"] = (
                self.ManagedClusterPodIdentityException  # pylint: disable=no-member
            )
            self.__pod_identity_models = SimpleNamespace(**pod_identity_models)
        return self.__pod_identity_models


# pylint: disable=too-many-public-methods
class AKSPreviewManagedClusterContext(AKSManagedClusterContext):
    def __init__(
        self,
        cmd: AzCliCommand,
        raw_parameters: AKSManagedClusterParamDict,
        models: AKSPreviewManagedClusterModels,
        decorator_mode: DecoratorMode,
    ):
        super().__init__(cmd, raw_parameters, models, decorator_mode)
        # used to store external functions
        self.__external_functions = None

    @property
    def external_functions(self) -> SimpleNamespace:
        if self.__external_functions is None:
            external_functions = vars(super().external_functions)
            external_functions["get_cluster_snapshot_by_snapshot_id"] = get_cluster_snapshot_by_snapshot_id
            external_functions[
                "ensure_azure_monitor_profile_prerequisites"
            ] = ensure_azure_monitor_profile_prerequisites
            # temp workaround for the breaking change caused by default API version bump of the auth SDK
            external_functions["add_role_assignment"] = add_role_assignment
            external_functions["add_role_assignment_executor"] = add_role_assignment_executor
            # azure container storage functions
            external_functions[
                "perform_enable_azure_container_storage_v1"
            ] = perform_enable_azure_container_storage_v1
            external_functions[
                "perform_disable_azure_container_storage_v1"
            ] = perform_disable_azure_container_storage_v1
            external_functions["perform_azure_container_storage_update"] = perform_azure_container_storage_update
            external_functions[
                "perform_enable_distributed_accelerator"
            ] = perform_enable_distributed_accelerator
            external_functions[
                "perform_disable_distributed_accelerator"
            ] = perform_disable_distributed_accelerator
            external_functions["perform_enable_azure_managed_lustre"] = perform_enable_azure_managed_lustre
            external_functions["perform_disable_azure_managed_lustre"] = perform_disable_azure_managed_lustre
            external_functions["sanitize_loganalytics_ws_resource_id"] = sanitize_loganalytics_ws_resource_id
            # Override base module function with preview version that uses REST API to avoid
            # "Request Header Fields Too Large" errors
            external_functions["ensure_container_insights_for_monitoring"] = (
                ensure_container_insights_for_monitoring_preview
            )
            # AKS backup (delegates to the dataprotection extension)
            from azext_aks_preview.aks_backup import enable_aks_backup
            external_functions["enable_aks_backup"] = enable_aks_backup
            self.__external_functions = SimpleNamespace(**external_functions)
        return self.__external_functions

    def validate_inputs_before_role_assignments(self) -> None:
        """The base profile builders can grant subnet or registry roles before consuming these inputs."""
        self.get_attach_acr()
        self.get_custom_ca_trust_certificates()

    def get_attach_acr(self) -> Optional[str]:
        # Older CLI versions return a bare name and look it up subscription-wide.
        registry = super().get_attach_acr()
        if not registry:
            return registry
        if is_valid_resource_id(registry):
            parsed = parse_resource_id(registry)
            if (not parsed.get("resource_group") or
                    parsed.get("namespace", "").lower() != "microsoft.containerregistry" or
                    parsed.get("type", "").lower() != "registries" or
                    parsed.get("child_type_1")):
                raise InvalidArgumentValueError("Specify a full Azure Container Registry resource ID.")
            return registry
        group = self.get_resource_group_name()
        if not group or not registry.isascii() or not registry.isalnum():
            raise InvalidArgumentValueError(
                "Specify a registry name in the cluster resource group or a full registry resource ID for --attach-acr."
            )
        return resource_id(subscription=self.get_subscription_id(), resource_group=group,
                           namespace="Microsoft.ContainerRegistry", type="registries", name=registry)

    def get_oidc_issuer_profile(self) -> ManagedClusterOIDCIssuerProfile:
        """Obtain the value of oidc_issuer_profile based on the user input.

        On create, --disable-oidc-issuer sends an explicitly disabled profile so that the server side does not
        enable OIDC issuer by default (Kubernetes 1.34+).

        :return: ManagedClusterOIDCIssuerProfile or None
        """
        enable_oidc_issuer = self.raw_param.get("enable_oidc_issuer")
        disable_oidc_issuer = self.raw_param.get("disable_oidc_issuer")
        if enable_oidc_issuer and disable_oidc_issuer:
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-oidc-issuer and --disable-oidc-issuer at the same time."
            )
        if self.decorator_mode == DecoratorMode.CREATE and disable_oidc_issuer:
            if self.raw_param.get("enable_workload_identity"):
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-workload-identity and --disable-oidc-issuer at the same time, "
                    "workload identity requires OIDC issuer."
                )
            return self.models.ManagedClusterOIDCIssuerProfile(enabled=False)
        return super().get_oidc_issuer_profile()

    def get_safeguards_level(self) -> Union[str, None]:
        return self.raw_param.get("safeguards_level")

    def get_safeguards_excluded_namespaces(self) -> Union[str, None]:
        return self.raw_param.get("safeguards_excluded_ns")

    def get_safeguards_version(self) -> Union[str, None]:
        return self.raw_param.get("safeguards_version")

    def __validate_pod_identity_with_kubenet(self, mc, enable_pod_identity, enable_pod_identity_with_kubenet):
        """Helper function to check the validity of serveral pod identity related parameters.

        If network_profile has been set up in `mc`, network_plugin equals to "kubenet" and enable_pod_identity is
        specified but enable_pod_identity_with_kubenet is not, raise a RequiredArgumentMissingError.

        :return: None
        """
        if (
            mc and
            mc.network_profile and
            safe_lower(mc.network_profile.network_plugin) == "kubenet"
        ):
            if enable_pod_identity and not enable_pod_identity_with_kubenet:
                raise RequiredArgumentMissingError(
                    "--enable-pod-identity-with-kubenet is required for enabling pod identity addon "
                    "when using Kubenet network plugin"
                )

    def get_addon_consts(self) -> Dict[str, str]:
        """Helper function to obtain the constants used by addons.

        Note: Inherited and extended in aks-preview to replace and add a few values.

        Note: This is not a parameter of aks commands.

        :return: dict
        """
        from azext_aks_preview._consts import ADDONS, CONST_GITOPS_ADDON_NAME

        addon_consts = super().get_addon_consts()
        addon_consts["ADDONS"] = ADDONS
        addon_consts["CONST_GITOPS_ADDON_NAME"] = CONST_GITOPS_ADDON_NAME
        return addon_consts

    def get_pod_cidrs_and_service_cidrs_and_ip_families(self) -> Tuple[
        Union[List[str], None],
        Union[List[str], None],
        Union[List[str], None],
    ]:
        return self.get_pod_cidrs(), self.get_service_cidrs(), self.get_ip_families()

    def get_pod_cidrs(self) -> Union[List[str], None]:
        """Obtain the CIDR ranges used for pod subnets.

        :return: List[str] or None
        """
        # read the original value passed by the command
        pod_cidrs = self.raw_param.get("pod_cidrs")
        # normalize
        pod_cidrs = extract_comma_separated_string(pod_cidrs, keep_none=True, default_value=[])
        # try to read the property value corresponding to the parameter from the `mc` object
        if self.mc and self.mc.network_profile and self.mc.network_profile.pod_cidrs is not None:
            pod_cidrs = self.mc.network_profile.pod_cidrs

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return pod_cidrs

    def get_service_cidrs(self) -> Union[List[str], None]:
        """Obtain the CIDR ranges for the service subnet.

        :return: List[str] or None
        """
        # read the original value passed by the command
        service_cidrs = self.raw_param.get("service_cidrs")
        # normalize
        service_cidrs = extract_comma_separated_string(service_cidrs, keep_none=True, default_value=[])
        # try to read the property value corresponding to the parameter from the `mc` object
        if self.mc and self.mc.network_profile and self.mc.network_profile.service_cidrs is not None:
            service_cidrs = self.mc.network_profile.service_cidrs

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return service_cidrs

    def get_ip_families(self) -> Union[List[str], None]:
        """Obtain the value of ip_families.

        :return: List[str] or None
        """
        # read the original value passed by the command
        ip_families = self.raw_param.get("ip_families")
        # normalize
        ip_families = extract_comma_separated_string(ip_families, keep_none=True, default_value=[])

        # try to read the property value corresponding to the parameter from the `mc` object
        # when it wasn't provided as param.
        if (
            not ip_families and
            self.mc and
            self.mc.network_profile and
            self.mc.network_profile.ip_families is not None
        ):
            ip_families = self.mc.network_profile.ip_families

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return ip_families

    def get_sku_name(self) -> str:
        # read the original value passed by the command
        skuName = self.raw_param.get("sku")
        if skuName is None:
            if (
                self.mc and
                self.mc.sku and
                getattr(self.mc.sku, 'name', None) is not None
            ):
                skuName = self.mc.sku.name.lower()
            else:
                skuName = CONST_MANAGED_CLUSTER_SKU_NAME_BASE
        return skuName

    def _get_enable_addons(self, enable_validation: bool = False) -> List[str]:
        enable_addons = super()._get_enable_addons()
        sku_name = self.get_sku_name()
        if sku_name == CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC:
            enable_addons.append("monitoring")
        return enable_addons

    def get_enable_msi_auth_for_monitoring(self) -> Union[bool, None]:
        enable_msi_auth_for_monitoring = super().get_enable_msi_auth_for_monitoring()
        sku_name = self.get_sku_name()
        if sku_name == CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC:
            return True

        # Check explicit settings
        disable_msi_auth = self.raw_param.get("disable_msi_auth_for_monitoring")
        enable_msi_auth = self.raw_param.get("enable_msi_auth_for_monitoring")
        enable_azure_monitor_logs = self.raw_param.get("enable_azure_monitor_logs")

        # Process explicit settings and special cases
        if disable_msi_auth:
            result = False
        elif enable_msi_auth:
            result = True
        elif enable_azure_monitor_logs:
            result = True
        elif enable_msi_auth_for_monitoring is False:
            # The base class returns False when service_principal_profile.client_id is not None,
            # but MSI-based clusters set client_id to "msi". Check if the monitoring addon
            # already has useAADAuth=true, which indicates MSI auth is actually in use.
            addon_consts = self.get_addon_consts()
            CONST_MONITORING_USING_AAD_MSI_AUTH = addon_consts.get("CONST_MONITORING_USING_AAD_MSI_AUTH")
            if self.mc and self.mc.addon_profiles:
                monitoring_addon_key = _get_monitoring_addon_key_from_consts(
                    self.mc.addon_profiles, addon_consts)
                monitoring_profile = self.mc.addon_profiles.get(monitoring_addon_key)
                result = bool(
                    monitoring_profile and monitoring_profile.config and
                    str(monitoring_profile.config.get(
                        CONST_MONITORING_USING_AAD_MSI_AUTH, "")).lower() == "true"
                )
            else:
                result = False
        elif enable_msi_auth_for_monitoring is None and not disable_msi_auth and not enable_msi_auth:
            result = True
        else:
            result = enable_msi_auth_for_monitoring
        return result

    def _get_load_balancer_sku(self, enable_validation: bool = False) -> Union[str, None]:
        """Internal function to obtain the value of load_balancer_sku, default value is
        CONST_LOAD_BALANCER_SKU_STANDARD.

        Note: When returning a string, it will always be lowercase.

        This function supports the option of enable_validation. When enabled, it will check if load_balancer_sku equals
        to CONST_LOAD_BALANCER_SKU_BASIC, if so, when api_server_authorized_ip_ranges is assigned or
        enable_private_cluster is specified, raise an InvalidArgumentValueError.

        :return: string or None
        """
        # read the original value passed by the command
        load_balancer_sku = safe_lower(self.raw_param.get("load_balancer_sku"))
        # try to read the property value corresponding to the parameter from the `mc` object
        if (
            load_balancer_sku is None and
            self.mc and
            self.mc.network_profile and
            self.mc.network_profile.load_balancer_sku is not None
        ):
            load_balancer_sku = safe_lower(
                self.mc.network_profile.load_balancer_sku
            )
        if self.decorator_mode == DecoratorMode.CREATE and load_balancer_sku is None:
            # default value
            load_balancer_sku = CONST_LOAD_BALANCER_SKU_STANDARD

        # validation
        if enable_validation:
            if load_balancer_sku == CONST_LOAD_BALANCER_SKU_BASIC:
                if self._get_api_server_authorized_ip_ranges(enable_validation=False):
                    raise InvalidArgumentValueError(
                        "--api-server-authorized-ip-ranges can only be used with standard load balancer"
                    )
                if self._get_enable_private_cluster(enable_validation=False):
                    raise InvalidArgumentValueError(
                        "Please use standard load balancer for private cluster"
                    )

        return load_balancer_sku

    def _get_disable_local_accounts(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of disable_local_accounts.

        This function supports the option of enable_validation. When enabled, if both disable_local_accounts and
        enable_local_accounts are specified, raise a MutuallyExclusiveArgumentError.

        :return: bool
        """
        # read the original value passed by the command
        disable_local_accounts = self.raw_param.get("disable_local_accounts")
        # In create mode, try to read the property value corresponding to the parameter from the `mc` object.
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                hasattr(self.mc, "disable_local_accounts") and      # backward compatibility
                self.mc.disable_local_accounts is not None
            ):
                disable_local_accounts = self.mc.disable_local_accounts
            sku_name = self.get_sku_name()
            if sku_name == CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC:
                disable_local_accounts = True

        # this parameter does not need dynamic completion
        # validation
        if enable_validation:
            if self.decorator_mode == DecoratorMode.UPDATE:
                if disable_local_accounts and self._get_enable_local_accounts(enable_validation=False):
                    raise MutuallyExclusiveArgumentError(
                        "Cannot specify --disable-local-accounts and "
                        "--enable-local-accounts at the same time."
                    )
        return disable_local_accounts

    @staticmethod
    def _raise_missing_vnet_subnet_for_outbound_type(outbound_type: str, sku_name: str) -> None:
        if outbound_type == CONST_OUTBOUND_TYPE_USER_DEFINED_ROUTING:
            subnet_requirement = "a route table with egress rules"
        else:
            subnet_requirement = "a NAT gateway with outbound ips"

        if sku_name == CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC:
            raise RequiredArgumentMissingError(
                "For an Automatic cluster using Managed System Pool BYO VNet, --system-node-subnet-id, "
                "--node-subnet-id and --apiserver-subnet-id must be specified for {outbound_type}. "
                "For other BYO VNet clusters, specify --vnet-subnet-id. The subnet must be "
                "pre-configured with {requirement}".format(
                    outbound_type=outbound_type,
                    requirement=subnet_requirement,
                )
            )
        raise RequiredArgumentMissingError(
            "--vnet-subnet-id must be specified for {outbound_type} and it must "
            "be pre-configured with {requirement}".format(
                outbound_type=outbound_type,
                requirement=subnet_requirement,
            )
        )

    def _get_outbound_type(  # pylint: disable=too-many-branches
        self,
        enable_validation: bool = False,
        read_only: bool = False,
        load_balancer_profile: ManagedClusterLoadBalancerProfile = None,
    ) -> Union[str, None]:
        """Internal function to dynamically obtain the value of outbound_type according to the context.

        Note: Overwritten in aks-preview to support being updated.

        Note: All the external parameters involved in the validation are not verified in their own getters.

        When outbound_type is not assigned, dynamic completion will be triggerd. By default, the value is set to
        CONST_OUTBOUND_TYPE_LOAD_BALANCER.

        This function supports the option of enable_validation. When enabled, if the value of outbound_type is
        CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY, CONST_OUTBOUND_TYPE_USER_ASSIGNED_NAT_GATEWAY or
        CONST_OUTBOUND_TYPE_USER_DEFINED_ROUTING, the following checks will be performed. If load_balancer_sku is set
        to basic, an InvalidArgumentValueError will be raised. If vnet_subnet_id is not assigned,
        a RequiredArgumentMissingError will be raised. If any of load_balancer_managed_outbound_ip_count,
        load_balancer_outbound_ips or load_balancer_outbound_ip_prefixes is assigned, a MutuallyExclusiveArgumentError
        will be raised.
        This function supports the option of read_only. When enabled, it will skip dynamic completion and validation.
        This function supports the option of load_balancer_profile, if provided, when verifying loadbalancer-related
        parameters, the value in load_balancer_profile will be used for validation.

        :return: string or None
        """
        # read the original value passed by the command
        outbound_type = self.raw_param.get("outbound_type")
        # Preserve the existing value when the user did not explicitly provide one.
        read_from_mc = False
        if outbound_type is None:
            if (
                self.mc and
                self.mc.network_profile and
                self.mc.network_profile.outbound_type is not None
            ):
                outbound_type = self.mc.network_profile.outbound_type
                read_from_mc = True

        # skip dynamic completion & validation if option read_only is specified
        if read_only:
            return outbound_type

        # dynamic completion
        if (
            self.decorator_mode == DecoratorMode.CREATE and
            not read_from_mc and
            outbound_type not in [
                CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY,
                CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY_V2,
                CONST_OUTBOUND_TYPE_USER_ASSIGNED_NAT_GATEWAY,
                CONST_OUTBOUND_TYPE_USER_DEFINED_ROUTING,
                CONST_OUTBOUND_TYPE_NONE,
                CONST_OUTBOUND_TYPE_BLOCK,]
        ):
            outbound_type = CONST_OUTBOUND_TYPE_LOAD_BALANCER
            sku_name = self.get_sku_name()
            is_vnet_subnet_id_empty = self.get_vnet_subnet_id() in ["", None]
            # BYO HOBO (hosted-system) scenarios provide a VNet via --system-node-subnet-id /
            # --node-subnet-id instead of --vnet-subnet-id.
            hobo_byo_subnets = self.has_byo_hobo_subnets()
            if (
                sku_name is not None and sku_name == CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC and
                is_vnet_subnet_id_empty
            ):
                # Default outbound for Automatic SKU without a VNet is managedNATGateway.
                # For BYO HOBO, keep the loadBalancer default because managedNATGateway
                # is not supported with custom VNet subnets.
                if not hobo_byo_subnets:
                    outbound_type = CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY

        # validation
        # Note: The parameters involved in the validation are not verified in their own getters.
        # pylint: disable=too-many-nested-blocks
        if enable_validation:
            if outbound_type in [
                CONST_OUTBOUND_TYPE_USER_DEFINED_ROUTING,
                CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY,
                CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY_V2,
                CONST_OUTBOUND_TYPE_USER_ASSIGNED_NAT_GATEWAY,
            ]:
                if safe_lower(self._get_load_balancer_sku(enable_validation=False)) == CONST_LOAD_BALANCER_SKU_BASIC:
                    raise InvalidArgumentValueError(
                        f"{outbound_type} doesn't support basic load balancer sku"
                    )

                if outbound_type in [
                    CONST_OUTBOUND_TYPE_USER_DEFINED_ROUTING,
                    CONST_OUTBOUND_TYPE_USER_ASSIGNED_NAT_GATEWAY,
                ]:
                    # BYO HOBO scenarios satisfy the VNet requirement via
                    # --system-node-subnet-id / --node-subnet-id
                    # instead of --vnet-subnet-id.
                    if (
                        not read_from_mc and
                        self.get_vnet_subnet_id() in ["", None] and
                        not self.has_byo_hobo_subnets_configured()
                    ):
                        if self.decorator_mode == DecoratorMode.UPDATE:
                            raise InvalidArgumentValueError(
                                f"Updating outbound type to {outbound_type} is only supported for "
                                "clusters using a custom (BYO) virtual network. Managed VNet clusters "
                                f"cannot be updated to {outbound_type}. Please refer to "
                                "https://learn.microsoft.com/en-us/azure/aks/egress-outboundtype"
                                "#updating-outboundtype-after-cluster-creation for supported migration paths."
                            )
                        self._raise_missing_vnet_subnet_for_outbound_type(
                            outbound_type,
                            self.get_sku_name(),
                        )
                if outbound_type == CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY:
                    if self.get_vnet_subnet_id() not in ["", None] or self.has_byo_hobo_subnets():
                        raise InvalidArgumentValueError(
                            "--vnet-subnet-id, --system-node-subnet-id and --node-subnet-id "
                            "cannot be specified for managedNATGateway"
                        )

                if (
                    self.decorator_mode == DecoratorMode.CREATE and
                    outbound_type == CONST_OUTBOUND_TYPE_USER_DEFINED_ROUTING
                ):
                    if load_balancer_profile:
                        if (
                            load_balancer_profile.managed_outbound_i_ps or
                            load_balancer_profile.outbound_i_ps or
                            load_balancer_profile.outbound_ip_prefixes
                        ):
                            raise MutuallyExclusiveArgumentError(
                                "userDefinedRouting doesn't support customizing \
                                a standard load balancer with IP addresses"
                            )
                    else:
                        if (
                            self.get_load_balancer_managed_outbound_ip_count() or
                            self.get_load_balancer_outbound_ips() or
                            self.get_load_balancer_outbound_ip_prefixes()
                        ):
                            raise MutuallyExclusiveArgumentError(
                                "userDefinedRouting doesn't support customizing \
                                a standard load balancer with IP addresses"
                            )
            if self.decorator_mode == DecoratorMode.UPDATE and not read_from_mc:
                if outbound_type in [
                    CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY,
                    CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY_V2,
                ]:
                    if self.mc.agent_pool_profiles is not None and len(self.mc.agent_pool_profiles) > 1:
                        multizoned = False
                        for ap in self.mc.agent_pool_profiles:
                            if ap.availability_zones:
                                multizoned = True
                        msg = (
                            "\nWarning: this AKS cluster has multi-zonal nodepools, but NAT Gateway is not "
                            "currently zone redundant. Migrating outbound connectivity to NAT Gateway could lead to "
                            "a reduction in zone redundancy for this cluster. Continue?"
                        )
                        if multizoned and not self.get_yes() and not prompt_y_n(msg, default="n"):
                            raise DecoratorEarlyExitException()
        return outbound_type

    def _get_pod_cidr_and_service_cidr_and_dns_service_ip_and_docker_bridge_address_and_network_policy(
        self, enable_validation: bool = False
    ) -> Tuple[
        Union[str, None],
        Union[str, None],
        Union[str, None],
        Union[str, None],
        Union[str, None],
    ]:
        """Internal function to obtain the value of pod_cidr, service_cidr, dns_service_ip, docker_bridge_address and
        network_policy.

        Note: Overwritten in aks-preview to remove the deprecated property docker_bridge_cidr.

        Note: SDK provides default value "10.244.0.0/16" and performs the following validation
        {'pattern': r'^([0-9]{1,3}\\.){3}[0-9]{1,3}(\\/([0-9]|[1-2][0-9]|3[0-2]))?$'} for pod_cidr.
        Note: SDK provides default value "10.0.0.0/16" and performs the following validation
        {'pattern': r'^([0-9]{1,3}\\.){3}[0-9]{1,3}(\\/([0-9]|[1-2][0-9]|3[0-2]))?$'} for service_cidr.
        Note: SDK provides default value "10.0.0.10" and performs the following validation
        {'pattern': r'^(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)$'}
        for dns_service_ip.
        Note: SDK provides default value "172.17.0.1/16" and performs the following validation
        {'pattern': r'^([0-9]{1,3}\\.){3}[0-9]{1,3}(\\/([0-9]|[1-2][0-9]|3[0-2]))?$'} for docker_bridge_address.

        This function supports the option of enable_validation. When enabled, if pod_cidr is assigned and the value of
        network_plugin is azure, an InvalidArgumentValueError will be raised; otherwise, if any of pod_cidr,
        service_cidr, dns_service_ip, docker_bridge_address or network_policy is assigned, a
        RequiredArgumentMissingError will be raised.

        :return: a tuple of five elements: pod_cidr of string type or None, service_cidr of string type or None,
        dns_service_ip of string type or None, docker_bridge_address of string type or None, network_policy of
        string type or None.
        """
        # get network profile from `mc`
        network_profile = None
        if self.mc:
            network_profile = self.mc.network_profile

        # pod_cidr
        # read the original value passed by the command
        pod_cidr = self.raw_param.get("pod_cidr")
        # try to read the property value corresponding to the parameter from the `mc` object
        # pod_cidr is allowed to be updated so only read from mc object during creates
        if self.decorator_mode == DecoratorMode.CREATE:
            if network_profile and network_profile.pod_cidr is not None:
                pod_cidr = network_profile.pod_cidr

        # service_cidr
        # read the original value passed by the command
        service_cidr = self.raw_param.get("service_cidr")
        # try to read the property value corresponding to the parameter from the `mc` object
        if network_profile and network_profile.service_cidr is not None:
            service_cidr = network_profile.service_cidr

        # dns_service_ip
        # read the original value passed by the command
        dns_service_ip = self.raw_param.get("dns_service_ip")
        # try to read the property value corresponding to the parameter from the `mc` object
        if network_profile and network_profile.dns_service_ip is not None:
            dns_service_ip = network_profile.dns_service_ip

        # network_policy
        # read the original value passed by the command
        network_policy = self.raw_param.get("network_policy")
        # try to read the property value corresponding to the parameter from the `mc` object
        if network_profile and network_profile.network_policy is not None:
            network_policy = network_profile.network_policy

        # these parameters do not need dynamic completion

        # validation
        if enable_validation:
            network_plugin = self._get_network_plugin(enable_validation=False)
            if not network_plugin:
                if (
                    pod_cidr or
                    service_cidr or
                    dns_service_ip or
                    network_policy
                ):
                    raise RequiredArgumentMissingError(
                        "Please explicitly specify the network plugin type"
                    )
        return pod_cidr, service_cidr, dns_service_ip, None, network_policy

    def _get_network_plugin(self, enable_validation: bool = False) -> Union[str, None]:
        """Internal function to obtain the value of network_plugin.

        Note: Overwritten in aks-preview to update the valiation.

        Note: SDK provides default value "kubenet" for network_plugin.

        This function supports the option of enable_validation. When enabled, in case network_plugin is assigned, if
        pod_cidr is assigned, the value of network_plugin is "azure" and network_plugin_mode is not "overlay", an
        InvalidArgumentValueError will be raised; otherwise, if any of pod_cidr, service_cidr, dns_service_ip,
        docker_bridge_address or network_policy is assigned, a RequiredArgumentMissingError will be raised.

        :return: string or None
        """
        # read the original value passed by the command
        network_plugin = self.raw_param.get("network_plugin")
        # try to read the property value corresponding to the parameter from the `mc` object
        # but do not override if it was specified in the raw params since this property can be updated.
        if (
            not network_plugin and
            self.mc and
            self.mc.network_profile and
            self.mc.network_profile.network_plugin is not None
        ):
            network_plugin = self.mc.network_profile.network_plugin

        # this parameter does not need dynamic completion
        # validation
        if enable_validation:
            (
                pod_cidr,
                service_cidr,
                dns_service_ip,
                docker_bridge_address,
                network_policy,
            ) = self._get_pod_cidr_and_service_cidr_and_dns_service_ip_and_docker_bridge_address_and_network_policy(
                enable_validation=False
            )
            if network_plugin:
                if network_plugin == CONST_NETWORK_PLUGIN_AZURE and pod_cidr:
                    if self.get_network_plugin_mode() != CONST_NETWORK_PLUGIN_MODE_OVERLAY:
                        raise InvalidArgumentValueError(
                            "Please specify network plugin mode `overlay` when using pod_cidr or "
                            "use network plugin `kubenet`. For more information about Azure CNI "
                            "Overlay please see https://aka.ms/aksoverlay"
                        )
            else:
                if (
                    pod_cidr or
                    service_cidr or
                    dns_service_ip or
                    docker_bridge_address or
                    network_policy
                ):
                    raise RequiredArgumentMissingError(
                        "Please explicitly specify the network plugin type"
                    )
        return network_plugin

    def get_pod_cidr(self) -> Union[str, None]:
        """Get the value of pod_cidr.

        :return: str or None
        """
        # try to read the property value corresponding to the parameter from the `mc` object
        # only read on CREATE as this property can be updated
        pod_cidr = self.raw_param.get("pod_cidr")

        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                self.mc.network_profile and
                self.mc.network_profile.pod_cidr is not None
            ):
                pod_cidr = self.mc.network_profile.pod_cidr

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return pod_cidr

    def get_network_plugin_mode(self) -> Union[str, None]:
        """Get the value of network_plugin_mode.

        :return: str or None
        """
        # overwrite if provided by user
        network_plugin_mode = self.raw_param.get("network_plugin_mode")

        # try to read the property value corresponding to the parameter from the `mc` object
        # only read on CREATE as this property can be updated
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                self.mc.network_profile and
                self.mc.network_profile.network_plugin_mode is not None
            ):
                network_plugin_mode = self.mc.network_profile.network_plugin_mode

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return network_plugin_mode

    def get_network_policy(self) -> Union[str, None]:
        """Get the value of network_dataplane.

        :return: str or None
        """
        return self.raw_param.get("network_policy")

    def get_network_dataplane(self) -> Union[str, None]:
        """Get the value of network_dataplane.

        :return: str or None
        """
        return self.raw_param.get("network_dataplane")

    def get_enable_cilium_dataplane(self) -> bool:
        """Get the value of enable_cilium_dataplane

        :return: bool
        """
        return bool(self.raw_param.get('enable_cilium_dataplane'))

    def get_acns_enablement(self) -> Tuple[
        Union[bool, None],
        Union[bool, None],
        Union[bool, None],
        Union[bool, None]
    ]:
        """Get the enablement of acns
        :return: Tuple of 4 elements which can be bool or None
        """
        return self.get_acns_enablement_with_perf()

    def get_acns_enablement_with_perf(self) -> Tuple[
        Union[bool, None],
        Union[bool, None],
        Union[bool, None],
        Union[bool, None]
    ]:
        """Get the enablement of acns including the performance suite
        :return: Tuple of 4 elements which can be bool or None
        """
        enable_acns = self.raw_param.get("enable_acns")
        disable_acns = self.raw_param.get("disable_acns")
        if enable_acns is None and disable_acns is None:
            return None, None, None, None
        if enable_acns and disable_acns:
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-acns and "
                "--disable-acns at the same time."
            )
        enable_acns = bool(enable_acns) if enable_acns is not None else False
        disable_acns = bool(disable_acns) if disable_acns is not None else False
        acns = enable_acns or not disable_acns
        acns_observability = self.get_acns_observability()
        acns_datapath_acceleration_mode = self.get_acns_datapath_acceleration_mode()
        acns_perf_enabled = None
        if acns_datapath_acceleration_mode is not None:
            acns_perf_enabled = acns_datapath_acceleration_mode == CONST_ACNS_DATAPATH_ACCELERATION_MODE_BPFVETH
        acns_security = self.get_acns_security()
        if acns and (acns_observability is False and acns_security is False and acns_perf_enabled is not True):
            raise MutuallyExclusiveArgumentError(
                "Cannot disable observability, security, and performance acceleration when enabling ACNS. "
                "Please enable at least one of them or disable ACNS with --disable-acns."
            )
        if not acns and (acns_observability is not None or acns_security is not None
           or acns_datapath_acceleration_mode is not None):
            raise MutuallyExclusiveArgumentError(
                "--disable-acns does not use any additional acns arguments."
            )
        return acns, acns_observability, acns_security, acns_perf_enabled

    def get_acns_observability(self) -> Union[bool, None]:
        """Get the enablement of acns observability

        :return: bool or None"""
        disable_acns_observability = self.raw_param.get("disable_acns_observability")
        if disable_acns_observability is not None:
            return not disable_acns_observability
        return None

    def get_acns_security(self) -> Union[bool, None]:
        """Get the enablement of acns security

        :return: bool or None"""
        disable_acns_security = self.raw_param.get("disable_acns_security")
        if disable_acns_security is not None:
            return not disable_acns_security
        return None

    def get_acns_advanced_networkpolicies(self) -> Union[str, None]:
        """Get the value of acns_advanced_networkpolicies

        :return: str or None
        """
        disable_acns_security = self.raw_param.get("disable_acns_security")
        disable_acns = self.raw_param.get("disable_acns")
        acns_advanced_networkpolicies = self.raw_param.get("acns_advanced_networkpolicies")
        if acns_advanced_networkpolicies is not None:
            if disable_acns_security or disable_acns:
                raise MutuallyExclusiveArgumentError(
                    "--disable-acns-security and --disable-acns cannot be used with acns_advanced_networkpolicies."
                )
        return self.raw_param.get("acns_advanced_networkpolicies")

    def get_acns_datapath_acceleration_mode(self) -> Union[str, None]:
        """Get the value of acns_datapath_acceleration_mode

        :return: str or None
        """
        disable_acns = self.raw_param.get("disable_acns")
        acns_datapath_acceleration_mode = self.raw_param.get("acns_datapath_acceleration_mode")
        if (acns_datapath_acceleration_mode is not None
           and acns_datapath_acceleration_mode != CONST_ACNS_DATAPATH_ACCELERATION_MODE_NONE):
            if disable_acns:
                raise MutuallyExclusiveArgumentError(
                    "--disable-acns cannot be used with --acns-performance-acceleration-mode."
                )
        return acns_datapath_acceleration_mode

    def get_acns_transit_encryption_type(self) -> Union[str, None]:
        """Get the value of acns_transit_encryption_type

        :return: str or None
        """
        disable_acns_security = self.raw_param.get("disable_acns_security")
        disable_acns = self.raw_param.get("disable_acns")
        acns_transit_encryption_type = self.raw_param.get("acns_transit_encryption_type")
        if acns_transit_encryption_type is not None:
            if disable_acns_security or disable_acns:
                raise MutuallyExclusiveArgumentError(
                    "--disable-acns-security and --disable-acns cannot be used with --acns-transit-encryption-type."
                )
            if acns_transit_encryption_type == CONST_TRANSIT_ENCRYPTION_TYPE_MTLS:
                # Check CLI args for L7
                acns_advanced_networkpolicies = self.raw_param.get("acns_advanced_networkpolicies")
                if acns_advanced_networkpolicies == CONST_ADVANCED_NETWORKPOLICIES_L7:
                    raise MutuallyExclusiveArgumentError(
                        "'--acns-transit-encryption-type mTLS' cannot be used with "
                        "'--acns-advanced-networkpolicies L7'. "
                        "Please choose either '--acns-advanced-networkpolicies L7' or "
                        "'--acns-transit-encryption-type mTLS', but not both."
                    )
                # Check CLI args for Istio
                enable_asm = self.raw_param.get("enable_azure_service_mesh", False)
                if enable_asm:
                    raise MutuallyExclusiveArgumentError(
                        "'--acns-transit-encryption-type mTLS' cannot be used with "
                        "'--enable-azure-service-mesh'. "
                        "Please remove '--enable-azure-service-mesh' or choose a different "
                        "transit encryption type."
                    )
                # On update, check existing cluster state
                if self.decorator_mode == DecoratorMode.UPDATE and self.mc:
                    # Check if existing cluster has L7 enabled and user is not changing it
                    if (acns_advanced_networkpolicies is None and
                            self.mc.network_profile and
                            self.mc.network_profile.advanced_networking and
                            self.mc.network_profile.advanced_networking.security and
                            self.mc.network_profile.advanced_networking.security.advanced_network_policies ==
                            CONST_ADVANCED_NETWORKPOLICIES_L7):
                        raise MutuallyExclusiveArgumentError(
                            "'--acns-transit-encryption-type mTLS' cannot be used with L7 advanced network policies. "
                            "The existing cluster already has L7 enabled. Please disable L7 by passing "
                            "'--acns-advanced-networkpolicies None' or choose a different transit encryption type."
                        )
                    # Check if existing cluster has Istio enabled and user is not disabling it
                    disable_asm = self.raw_param.get("disable_azure_service_mesh", False)
                    if (not disable_asm and
                            self.mc.service_mesh_profile and
                            self.mc.service_mesh_profile.mode == CONST_AZURE_SERVICE_MESH_MODE_ISTIO):
                        raise MutuallyExclusiveArgumentError(
                            "'--acns-transit-encryption-type mTLS' cannot be used with Istio service mesh. "
                            "The existing cluster already has Istio enabled. Please disable Istio by passing "
                            "'--disable-azure-service-mesh' or choose a different transit encryption type."
                        )
        return self.raw_param.get("acns_transit_encryption_type")

    # Container network logs is the new name for retina flow logs.
    def get_container_network_logs(self, mc: ManagedCluster) -> Union[bool, None]:
        """Get the enablement of container network logs

        :return: bool or None"""
        enable_cnl = (
            self.raw_param.get("enable_container_network_logs") or
            self.raw_param.get("enable_retina_flow_logs")
        )
        disable_cnl = (
            self.raw_param.get("disable_container_network_logs") or
            self.raw_param.get("disable_retina_flow_logs")
        )
        if enable_cnl is None and disable_cnl is None:
            return None
        if enable_cnl and disable_cnl:
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-container-network-logs and "
                "--disable-container-network-logs at the same time."
            )
        if enable_cnl:
            acns_enabled = (
                self.raw_param.get("enable_acns", False) or
                (mc.network_profile and mc.network_profile.advanced_networking and
                 mc.network_profile.advanced_networking.enabled)
            )
            # Check for monitoring - either being enabled via raw params or already enabled on mc
            enable_addons = self.raw_param.get("enable_addons") or ""
            monitoring_being_enabled = (
                "monitoring" in enable_addons or
                bool(self.raw_param.get("enable_azure_monitor_logs"))
            )
            monitoring_already_enabled = _is_monitoring_enabled_on_mc(mc, self.get_addon_consts())
            monitoring_enabled = monitoring_being_enabled or monitoring_already_enabled
            if not acns_enabled or not monitoring_enabled:
                raise InvalidArgumentValueError(
                    "Container network logs requires '--enable-acns', advanced networking "
                    "to be enabled, and Azure Monitor logs to be enabled."
                )
        enable_cnl = bool(enable_cnl) if enable_cnl is not None else False
        disable_cnl = bool(disable_cnl) if disable_cnl is not None else False
        return enable_cnl or not disable_cnl

    def get_load_balancer_managed_outbound_ip_count(self) -> Union[int, None]:
        """Obtain the value of load_balancer_managed_outbound_ip_count.

        Note: SDK performs the following validation {'maximum': 100, 'minimum': 1}.

        :return: int or None
        """
        # read the original value passed by the command
        return self.raw_param.get("load_balancer_managed_outbound_ip_count")

    def get_load_balancer_managed_outbound_ipv6_count(self) -> Union[int, None]:
        """Obtain the expected count of IPv6 managed outbound IPs.

        Note: SDK provides default value 0 and performs the following validation {'maximum': 100, 'minimum': 0}.

        :return: int or None
        """
        return self.raw_param.get('load_balancer_managed_outbound_ipv6_count')

    def get_load_balancer_outbound_ips(self) -> Union[str, List[ResourceReference], None]:
        """Obtain the value of load_balancer_outbound_ips.

        Note: SDK performs the following validation {'maximum': 16, 'minimum': 1}.

        :return: string, list of ResourceReference, or None
        """
        # read the original value passed by the command
        return self.raw_param.get("load_balancer_outbound_ips")

    def get_nat_gateway_managed_outbound_ipv6_count(self) -> Union[int, None]:
        """Obtain the value of nat_gateway_managed_outbound_ipv6_count.

        Only valid with managedNATGatewayV2 outbound type on dual-stack clusters.

        :return: int or None
        """
        return self.raw_param.get("nat_gateway_managed_outbound_ipv6_count")

    def get_nat_gateway_outbound_ip_ids(self) -> Union[list, None]:
        """Obtain the value of nat_gateway_outbound_ip_ids.

        Only valid with managedNATGatewayV2 outbound type.

        :return: list or None
        """
        return self.raw_param.get("nat_gateway_outbound_ip_ids")

    def get_nat_gateway_outbound_ip_prefix_ids(self) -> Union[list, None]:
        """Obtain the value of nat_gateway_outbound_ip_prefix_ids.

        Only valid with managedNATGatewayV2 outbound type.

        :return: list or None
        """
        return self.raw_param.get("nat_gateway_outbound_ip_prefix_ids")

    def get_nat_gateway_sku(self) -> Union[str, None]:
        """Obtain the value of nat_gateway_sku (--outbound-type-sku).

        The managed NAT gateway SKU (Standard or StandardV2). GA shape: V2 is expressed via
        outboundType=managedNATGateway + natGatewayProfile.sku=StandardV2. Region availability
        and downgrade rules are enforced server-side by the RP.

        :return: str or None
        """
        return self.raw_param.get("nat_gateway_sku")

    def get_load_balancer_outbound_ip_prefixes(self) -> Union[str, List[ResourceReference], None]:
        """Obtain the value of load_balancer_outbound_ip_prefixes.

        :return: string, list of ResourceReference, or None
        """
        # read the original value passed by the command
        return self.raw_param.get("load_balancer_outbound_ip_prefixes")

    def get_load_balancer_backend_pool_type(self) -> str:
        """Obtain the value of load_balancer_backend_pool_type.

        :return: string
        """
        # read the original value passed by the command
        load_balancer_backend_pool_type = self.raw_param.get(
            "load_balancer_backend_pool_type"
        )

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return load_balancer_backend_pool_type

    def get_cluster_service_load_balancer_health_probe_mode(self) -> Union[str, None]:
        """Obtain the value of cluster_service_load_balancer_health_probe_mode.

        :return: string
        """
        # read the original value passed by the command
        cluster_service_health_probe_mode = self.raw_param.get(
            "cluster_service_load_balancer_health_probe_mode"
        )

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return cluster_service_health_probe_mode

    def get_nrg_lockdown_restriction_level(self) -> Union[str, None]:
        """Obtain the value of nrg_lockdown_restriction_level.
        :return: string or None
        """
        # read the original value passed by the command
        nrg_lockdown_restriction_level = self.raw_param.get("nrg_lockdown_restriction_level")

        # In create mode, try to read the property value corresponding to the parameter from the `mc` object.
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                self.mc.node_resource_group_profile and
                self.mc.node_resource_group_profile.restriction_level is not None
            ):
                nrg_lockdown_restriction_level = self.mc.node_resource_group_profile.restriction_level

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return nrg_lockdown_restriction_level

    def get_kube_proxy_config(self) -> Union[Dict, ContainerServiceNetworkProfileKubeProxyConfig, None]:
        """Obtain the value of kube_proxy_config.

        :return: dictionary, ContainerServiceNetworkProfileKubeProxyConfig or None
        """
        # read the original value passed by the command
        kube_proxy_config = None
        kube_proxy_config_file_path = self.raw_param.get("kube_proxy_config")
        # validate user input
        if kube_proxy_config_file_path:
            if not os.path.isfile(kube_proxy_config_file_path):
                raise InvalidArgumentValueError(
                    f"{kube_proxy_config_file_path} is not valid file, or not accessible."
                )
            kube_proxy_config = get_file_json(kube_proxy_config_file_path)
            if not isinstance(kube_proxy_config, dict):
                raise InvalidArgumentValueError(
                    f"Error reading kube-proxy config from {kube_proxy_config_file_path}. "
                    "Please see https://aka.ms/KubeProxyConfig for correct format."
                )

        # try to read the property value corresponding to the parameter from the `mc` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if self.mc and self.mc.network_profile and self.mc.network_profile.kube_proxy_config is not None:
                kube_proxy_config = self.mc.network_profile.kube_proxy_config

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return kube_proxy_config

    def get_node_os_upgrade_channel(self) -> Union[str, None]:
        """Obtain the value of node_os_upgrade_channel.
        :return: string or None
        """
        # read the original value passed by the command
        node_os_upgrade_channel = self.raw_param.get("node_os_upgrade_channel")

        # In create mode, try to read the property value corresponding to the parameter from the `mc` object.
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                self.mc.auto_upgrade_profile and
                self.mc.auto_upgrade_profile.node_os_upgrade_channel is not None
            ):
                node_os_upgrade_channel = self.mc.auto_upgrade_profile.node_os_upgrade_channel

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return node_os_upgrade_channel

    def get_upgrade_override_until(self) -> Union[str, None]:
        """Obtain the value of upgrade_override_until.
        :return: string or None
        """
        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return self.raw_param.get("upgrade_override_until")

    def get_upgrade_gate_enabled(self) -> Union[bool, None]:
        """Obtain the cluster-level upgrade gate setting from --enable-upgrade-gate / --disable-upgrade-gate.

        :return: True if enabling, False if disabling, None if neither flag is specified
        """
        enable_upgrade_gate = self.raw_param.get("enable_upgrade_gate")
        disable_upgrade_gate = self.raw_param.get("disable_upgrade_gate")

        if enable_upgrade_gate and disable_upgrade_gate:
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-upgrade-gate and --disable-upgrade-gate at the same time."
            )
        if enable_upgrade_gate:
            return True
        if disable_upgrade_gate:
            return False
        return None

    def get_if_match(self) -> Union[str, None]:
        """Obtain the value of if_match.
        :return: string or None
        """
        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return self.raw_param.get("if_match")

    def get_if_none_match(self) -> Union[str, None]:
        """Obtain the value of if_none_match.
        :return: string or None
        """
        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return self.raw_param.get("if_none_match")

    def get_force_upgrade(self) -> Union[bool, None]:
        """Obtain the value of force_upgrade.
        :return: bool or None
        """
        # this parameter does not need dynamic completion
        # validation is done with param validator
        enable_force_upgrade = self.raw_param.get("enable_force_upgrade")
        disable_force_upgrade = self.raw_param.get("disable_force_upgrade")

        if enable_force_upgrade is False and disable_force_upgrade is False:
            return None
        if enable_force_upgrade is not None:
            return enable_force_upgrade
        if disable_force_upgrade is not None:
            return not disable_force_upgrade
        return None

    # pylint: disable=unused-argument
    def _get_enable_managed_identity(
        self, enable_validation: bool = False, read_only: bool = False
    ) -> bool:
        """Internal function to obtain the value of enable_managed_identity.

        Note: Inherited and extended in aks-preview to perform additional validation.

        This function supports the option of enable_validation. When enabled, if enable_managed_identity is not
        specified but enable_pod_identity is, raise a RequiredArgumentMissingError.

        :return: bool
        """
        enable_managed_identity = super()._get_enable_managed_identity()

        # validation
        if enable_validation:
            # additional validation in aks-preview
            if self.decorator_mode == DecoratorMode.CREATE:
                if not enable_managed_identity and self._get_enable_pod_identity(enable_validation=False):
                    raise RequiredArgumentMissingError(
                        "--enable-pod-identity can only be specified when --enable-managed-identity is specified"
                    )
            elif self.decorator_mode == DecoratorMode.UPDATE:
                if not check_is_msi_cluster(self.mc) and self._get_enable_pod_identity(enable_validation=False):
                    raise RequiredArgumentMissingError(
                        "--enable-pod-identity can only be specified for cluster enabled managed identity"
                    )
        return enable_managed_identity

    def _get_enable_pod_identity(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of enable_managed_identity.

        This function supports the option of enable_validation. When enabled, if enable_managed_identity is not
        specified but enable_pod_identity is, raise a RequiredArgumentMissingError. Will also call function
        "__validate_pod_identity_with_kubenet" for verification. In update mode, if both
        enable_pod_identity and disable_pod_identity are specified, raise a MutuallyExclusiveArgumentError.

        :return: bool
        """
        # read the original value passed by the command
        enable_pod_identity = self.raw_param.get("enable_pod_identity")
        # In create mode, try to read the property value corresponding to the parameter from the `mc` object.
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                self.mc.pod_identity_profile and
                self.mc.pod_identity_profile.enabled is not None
            ):
                enable_pod_identity = self.mc.pod_identity_profile.enabled

        # this parameter does not need dynamic completion
        # validation
        if enable_validation:
            if self.decorator_mode == DecoratorMode.CREATE:
                if enable_pod_identity and not self._get_enable_managed_identity(enable_validation=False):
                    raise RequiredArgumentMissingError(
                        "--enable-pod-identity can only be specified when --enable-managed-identity is specified"
                    )
                # validate pod identity with kubenet plugin
                self.__validate_pod_identity_with_kubenet(
                    self.mc,
                    enable_pod_identity,
                    self._get_enable_pod_identity_with_kubenet(
                        enable_validation=False
                    ),
                )
            elif self.decorator_mode == DecoratorMode.UPDATE:
                if enable_pod_identity:
                    if not check_is_msi_cluster(self.mc):
                        raise RequiredArgumentMissingError(
                            "--enable-pod-identity can only be specified for cluster enabled managed identity"
                        )
                    if self._get_disable_pod_identity(enable_validation=False):
                        raise MutuallyExclusiveArgumentError(
                            "Cannot specify --enable-pod-identity and "
                            "--disable-pod-identity at the same time."
                        )
        return enable_pod_identity

    def get_enable_pod_identity(self) -> bool:
        """Obtain the value of enable_pod_identity.

        This function will verify the parameter by default. If enable_managed_identity is not specified but
        enable_pod_identity is, raise a RequiredArgumentMissingError. Will also call function
        "__validate_pod_identity_with_kubenet" for verification. In update mode, if both enable_pod_identity and
        disable_pod_identity are specified, raise a MutuallyExclusiveArgumentError.

        :return: bool
        """

        return self._get_enable_pod_identity(enable_validation=True)

    def _get_disable_pod_identity(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of disable_pod_identity.

        This function supports the option of enable_validation. When enabled, in update mode, if both
        enable_pod_identity and disable_pod_identity are specified, raise a MutuallyExclusiveArgumentError.

        :return: bool
        """
        # read the original value passed by the command
        disable_pod_identity = self.raw_param.get("disable_pod_identity")
        # We do not support this option in create mode, therefore we do not read the value from `mc`.

        # this parameter does not need dynamic completion
        # validation
        if enable_validation:
            if self.decorator_mode == DecoratorMode.UPDATE:
                if disable_pod_identity and self._get_enable_pod_identity(enable_validation=False):
                    raise MutuallyExclusiveArgumentError(
                        "Cannot specify --enable-pod-identity and "
                        "--disable-pod-identity at the same time."
                    )
        return disable_pod_identity

    def get_disable_pod_identity(self) -> bool:
        """Obtain the value of disable_pod_identity.

        This function will verify the parameter by default. When enabled, in update mode, if both
        enable_pod_identity and disable_pod_identity are specified, raise a MutuallyExclusiveArgumentError.

        :return: bool
        """

        return self._get_disable_pod_identity(enable_validation=True)

    def _get_enable_pod_identity_with_kubenet(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of enable_pod_identity_with_kubenet.

        This function supports the option of enable_validation. When enabled, will call function
        "__validate_pod_identity_with_kubenet" for verification.

        :return: bool
        """
        # read the original value passed by the command
        enable_pod_identity_with_kubenet = self.raw_param.get(
            "enable_pod_identity_with_kubenet")
        # In create mode, try to read the property value corresponding to the parameter from the `mc` object.
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                self.mc.pod_identity_profile and
                self.mc.pod_identity_profile.allow_network_plugin_kubenet is not None
            ):
                enable_pod_identity_with_kubenet = self.mc.pod_identity_profile.allow_network_plugin_kubenet

        # this parameter does not need dynamic completion
        # validation
        if enable_validation:
            if self.decorator_mode == DecoratorMode.CREATE:
                self.__validate_pod_identity_with_kubenet(
                    self.mc,
                    self._get_enable_pod_identity(enable_validation=False),
                    enable_pod_identity_with_kubenet,
                )
        return enable_pod_identity_with_kubenet

    def get_enable_pod_identity_with_kubenet(self) -> bool:
        """Obtain the value of enable_pod_identity_with_kubenet.

        This function will verify the parameter by default. Will call function "__validate_pod_identity_with_kubenet"
        for verification.

        :return: bool
        """
        return self._get_enable_pod_identity_with_kubenet(enable_validation=True)

    def get_enable_image_integrity(self) -> bool:
        """Obtain the value of enable_image_integrity.

        :return: bool
        """
        # read the original value passed by the command
        enable_image_integrity = self.raw_param.get("enable_image_integrity")

        return enable_image_integrity

    def get_disable_image_integrity(self) -> bool:
        """Obtain the value of disable_image_integrity.

        :return: bool
        """
        # read the original value passed by the command
        disable_image_integrity = self.raw_param.get("disable_image_integrity")

        return disable_image_integrity

    def get_enable_service_account_image_pull(self) -> bool:
        """Obtain the value of enable_service_account_image_pull.

        :return: bool
        """
        # read the original value passed by the command
        enable_service_account_image_pull = self.raw_param.get("enable_service_account_image_pull")

        return enable_service_account_image_pull

    def get_disable_service_account_image_pull(self) -> bool:
        """Obtain the value of disable_service_account_image_pull.

        :return: bool
        """
        # read the original value passed by the command
        disable_service_account_image_pull = self.raw_param.get("disable_service_account_image_pull")

        return disable_service_account_image_pull

    def get_service_account_image_pull_default_managed_identity_id(self):
        """Obtain the value of service_account_image_pull_default_managed_identity_id.

        :return: str or None
        """
        # read the original value passed by the command
        return self.raw_param.get("service_account_image_pull_default_managed_identity_id")

    def get_kms_infrastructure_encryption(self) -> Union[str, None]:
        """Obtain the value of kms_infrastructure_encryption.

        Encryption at rest of Kubernetes resource objects using service-managed keys can only be
        turned on. Starting with API version 2026-07-02-preview, "Enabled" is the only value
        accepted by the service, so an explicit request to disable it raises an
        InvalidArgumentValueError.

        :return: string or None
        """
        # read the original value passed by the command
        kms_infrastructure_encryption = self.raw_param.get("kms_infrastructure_encryption")

        if (
            kms_infrastructure_encryption and
            kms_infrastructure_encryption != CONST_KMS_INFRASTRUCTURE_ENCRYPTION_ENABLED
        ):
            raise InvalidArgumentValueError(
                "--kms-infrastructure-encryption only accepts "
                f"'{CONST_KMS_INFRASTRUCTURE_ENCRYPTION_ENABLED}'. Encryption at rest of Kubernetes "
                "resource objects using service-managed keys cannot be turned off once it has been "
                "turned on."
            )

        # Try to read the property value corresponding to the parameter from the `mc` object.
        if kms_infrastructure_encryption is None and self.mc:
            security_profile = getattr(self.mc, "security_profile", None)
            if security_profile:
                encryption_profile = getattr(
                    security_profile, "kubernetes_resource_object_encryption_profile", None
                )
                if encryption_profile:
                    infrastructure_encryption = getattr(encryption_profile, "infrastructure_encryption", None)
                    if infrastructure_encryption is not None:
                        kms_infrastructure_encryption = infrastructure_encryption

        return kms_infrastructure_encryption

    def _get_enable_azure_keyvault_kms(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of enable_azure_keyvault_kms.

        This function supports the option of enable_validation. When enabled, if azure_keyvault_kms_key_id is empty,
        raise a RequiredArgumentMissingError.

        :return: bool
        """
        # read the original value passed by the command
        enable_azure_keyvault_kms = self.raw_param.get("enable_azure_keyvault_kms")
        # In create mode, try to read the property value corresponding to the parameter from the `mc` object.
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                hasattr(self.mc, "security_profile") and  # backward compatibility
                self.mc.security_profile and
                self.mc.security_profile.azure_key_vault_kms
            ):
                enable_azure_keyvault_kms = self.mc.security_profile.azure_key_vault_kms.enabled

        # this parameter does not need dynamic completion
        # validation
        if enable_validation:
            if bool(enable_azure_keyvault_kms) != bool(self._get_azure_keyvault_kms_key_id(enable_validation=False)):
                raise RequiredArgumentMissingError(
                    'You must set "--enable-azure-keyvault-kms" and "--azure-keyvault-kms-key-id" at the same time.'
                )

        return enable_azure_keyvault_kms

    def get_enable_azure_keyvault_kms(self) -> bool:
        """Obtain the value of enable_azure_keyvault_kms.

        This function will verify the parameter by default. When enabled, if azure_keyvault_kms_key_id is empty,
        raise a RequiredArgumentMissingError.

        :return: bool
        """
        return self._get_enable_azure_keyvault_kms(enable_validation=True)

    def _get_disable_azure_keyvault_kms(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of disable_azure_keyvault_kms.

        This function supports the option of enable_validation. When enabled,
        if both enable_azure_keyvault_kms and disable_azure_keyvault_kms are
        specified, raise a MutuallyExclusiveArgumentError.

        :return: bool
        """
        # Read the original value passed by the command.
        disable_azure_keyvault_kms = self.raw_param.get("disable_azure_keyvault_kms")

        # This option is not supported in create mode, hence we do not read the property value from the `mc` object.
        # This parameter does not need dynamic completion.
        if enable_validation:
            if disable_azure_keyvault_kms and self._get_enable_azure_keyvault_kms(enable_validation=False):
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-azure-keyvault-kms and --disable-azure-keyvault-kms at the same time."
                )

        return disable_azure_keyvault_kms

    def get_disable_azure_keyvault_kms(self) -> bool:
        """Obtain the value of disable_azure_keyvault_kms.

        This function will verify the parameter by default. If both enable_azure_keyvault_kms and
        disable_azure_keyvault_kms are specified, raise a MutuallyExclusiveArgumentError.

        :return: bool
        """
        return self._get_disable_azure_keyvault_kms(enable_validation=True)

    def _get_azure_keyvault_kms_key_id(self, enable_validation: bool = False) -> Union[str, None]:
        """Internal function to obtain the value of azure_keyvault_kms_key_id according to the context.

        This function supports the option of enable_validation. When enabled, it will check if
        azure_keyvault_kms_key_id is assigned but enable_azure_keyvault_kms is not specified,
        if so, raise a RequiredArgumentMissingError. It will also validate the key ID format
        based on PMK (Platform Managed Key) enablement status.

        :return: string or None
        """
        # read the original value passed by the command
        key_id = self.raw_param.get("azure_keyvault_kms_key_id")
        # In create mode, try to read the property value corresponding to the parameter from the `mc` object.
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                hasattr(self.mc, "security_profile") and  # backward compatibility
                self.mc.security_profile and
                self.mc.security_profile.azure_key_vault_kms and
                self.mc.security_profile.azure_key_vault_kms.key_id is not None
            ):
                key_id = self.mc.security_profile.azure_key_vault_kms.key_id

        if enable_validation:
            enable_azure_keyvault_kms = self._get_enable_azure_keyvault_kms(enable_validation=False)
            if key_id and not enable_azure_keyvault_kms:
                raise RequiredArgumentMissingError(
                    '"--azure-keyvault-kms-key-id" requires "--enable-azure-keyvault-kms".')

        return key_id

    def get_azure_keyvault_kms_key_id(self) -> Union[str, None]:
        """Obtain the value of azure_keyvault_kms_key_id.

        This function will verify the parameter by default. When enabled, if enable_azure_keyvault_kms is False,
        raise a RequiredArgumentMissingError.

        :return: string or None
        """
        return self._get_azure_keyvault_kms_key_id(enable_validation=True)

    def _get_azure_keyvault_kms_key_vault_network_access(self, enable_validation: bool = False) -> Union[str, None]:
        """Internal function to obtain the value of azure_keyvault_kms_key_vault_network_access according to the
        context.

        This function supports the option of enable_validation. When enabled, it will check if
        azure_keyvault_kms_key_vault_network_access is assigned but enable_azure_keyvault_kms is not specified, if so,
        raise a RequiredArgumentMissingError.

        :return: string or None
        """
        # read the original value passed by the command
        key_vault_network_access = self.raw_param.get("azure_keyvault_kms_key_vault_network_access")

        # validation
        if enable_validation:
            is_cmk_enabled = self._get_enable_azure_keyvault_kms(enable_validation=False)
            if key_vault_network_access and not is_cmk_enabled:
                raise RequiredArgumentMissingError(
                    '"--azure-keyvault-kms-key-vault-network-access" requires "--enable-azure-keyvault-kms".')

        return key_vault_network_access

    def get_azure_keyvault_kms_key_vault_network_access(self) -> Union[str, None]:
        """Obtain the value of azure_keyvault_kms_key_vault_network_access.

        This function will verify the parameter by default. When enabled, if enable_azure_keyvault_kms is False,
        raise a RequiredArgumentMissingError.

        :return: string or None
        """
        return self._get_azure_keyvault_kms_key_vault_network_access(enable_validation=True)

    def _get_azure_keyvault_kms_key_vault_resource_id(self, enable_validation: bool = False) -> Union[str, None]:
        """Internal function to obtain the value of azure_keyvault_kms_key_vault_resource_id according to the context.

        This function supports the option of enable_validation. When enabled, it will do validation, and raise a
        RequiredArgumentMissingError.

        :return: string or None
        """
        # read the original value passed by the command
        key_vault_resource_id = self.raw_param.get("azure_keyvault_kms_key_vault_resource_id")
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                hasattr(self.mc, "security_profile") and  # backward compatibility
                self.mc.security_profile and
                self.mc.security_profile.azure_key_vault_kms and
                self.mc.security_profile.azure_key_vault_kms.key_vault_resource_id is not None
            ):
                key_vault_resource_id = self.mc.security_profile.azure_key_vault_kms.key_vault_resource_id

        # validation
        if enable_validation:
            is_pmk_enabled = (
                self.get_kms_infrastructure_encryption() == CONST_KMS_INFRASTRUCTURE_ENCRYPTION_ENABLED
            )
            is_cmk_enabled = self._get_enable_azure_keyvault_kms(enable_validation=False)
            if key_vault_resource_id and not is_cmk_enabled:
                raise RequiredArgumentMissingError(
                    '"--azure-keyvault-kms-key-vault-resource-id" requires "--enable-azure-keyvault-kms".'
                )
            if is_pmk_enabled and not key_vault_resource_id:
                raise RequiredArgumentMissingError(
                    "--azure-keyvault-kms-key-vault-resource-id is required when "
                    "--kms-infrastructure-encryption is set to Enabled (PMK)."
                )

        return key_vault_resource_id

    def get_azure_keyvault_kms_key_vault_resource_id(self) -> Union[str, None]:
        """Obtain the value of azure_keyvault_kms_key_vault_resource_id.

        This function will verify the parameter by default. When enabled, if enable_azure_keyvault_kms is False,
        raise a RequiredArgumentMissingError.

        :return: string or None
        """
        return self._get_azure_keyvault_kms_key_vault_resource_id(enable_validation=True)

    def get_cluster_snapshot_id(self) -> Union[str, None]:
        """Obtain the values of cluster_snapshot_id.

        :return: string or None
        """
        # read the original value passed by the command
        snapshot_id = self.raw_param.get("cluster_snapshot_id")
        # try to read the property value corresponding to the parameter from the `mc` object
        if (
            self.mc and
            self.mc.creation_data and
            self.mc.creation_data.source_resource_id is not None
        ):
            snapshot_id = (
                self.mc.creation_data.source_resource_id
            )

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return snapshot_id

    def get_cluster_snapshot(self) -> Union[ManagedClusterSnapshot, None]:
        """Helper function to retrieve the ManagedClusterSnapshot object corresponding to a cluster snapshot id.

        This fuction will store an intermediate "managedclustersnapshot" to avoid sending the same request multiple
        times.

        Function "get_cluster_snapshot_by_snapshot_id" will be called to retrieve the ManagedClusterSnapshot object
        corresponding to a cluster snapshot id, which internally used the managedclustersnapshot client
        (managedclustersnapshots operations belonging to container service client) to send the request.

        :return: ManagedClusterSnapshot or None
        """
        # try to read from intermediates
        snapshot = self.get_intermediate("managedclustersnapshot")
        if snapshot:
            return snapshot

        snapshot_id = self.get_cluster_snapshot_id()
        if snapshot_id:
            snapshot = self.external_functions.get_cluster_snapshot_by_snapshot_id(self.cmd.cli_ctx, snapshot_id)
            self.set_intermediate("managedclustersnapshot", snapshot, overwrite_exists=True)
        return snapshot

    def _get_kubernetes_version(self, read_only: bool = False) -> str:
        """Internal function to dynamically obtain the value of kubernetes_version according to the context.

        Note: Overwritten to take the value from mc snapshot.

        If snapshot_id is specified, dynamic completion will be triggerd, and will try to get the corresponding value
        from the Snapshot. When determining the value of the parameter, obtaining from `mc` takes precedence over user's
        explicit input over cluster snapshot over nodepool snapshot over default vaule.

        :return: string
        """
        # read the original value passed by the command
        raw_value = self.raw_param.get("kubernetes_version")
        # try to read the property value corresponding to the parameter from the `mc` object
        value_obtained_from_mc = None
        if self.mc:
            value_obtained_from_mc = self.mc.kubernetes_version
        # try to retrieve the value from snapshot
        value_obtained_from_snapshot = None
        value_obtained_from_cluster_snapshot = None
        # skip dynamic completion if read_only is specified
        if not read_only:
            snapshot = self.agentpool_context.get_snapshot()
            if snapshot:
                value_obtained_from_snapshot = snapshot.kubernetes_version
        # skip dynamic completion if read_only is specified
        if not read_only:
            snapshot = self.get_cluster_snapshot()
            if snapshot:
                value_obtained_from_cluster_snapshot = snapshot.managed_cluster_properties_read_only.kubernetes_version

        # set default value
        if value_obtained_from_mc is not None:
            kubernetes_version = value_obtained_from_mc
        elif raw_value not in [None, ""]:
            kubernetes_version = raw_value
        elif not read_only and value_obtained_from_cluster_snapshot is not None:
            kubernetes_version = value_obtained_from_cluster_snapshot
        elif not read_only and value_obtained_from_snapshot is not None:
            kubernetes_version = value_obtained_from_snapshot
        else:
            kubernetes_version = raw_value

        # this parameter does not need validation
        return kubernetes_version

    def get_kubernetes_version(self) -> str:
        """Obtain the value of kubernetes_version.

        Note: Overwritten to take the value from mc snapshot.

        :return: string
        """
        return self._get_kubernetes_version(read_only=False)

    def _validate_enable_fips_kubernetes_version(self) -> None:
        kubernetes_version = self._get_kubernetes_version(read_only=True)
        if not kubernetes_version:
            return

        version_parts = str(kubernetes_version).lstrip("v").split(".")
        if len(version_parts) < 2:
            return
        try:
            major = int(version_parts[0])
            minor = int(version_parts[1].split("-")[0])
        except ValueError:
            return
        if (major, minor) < (1, 35):
            raise InvalidArgumentValueError("--enable-fips requires Kubernetes version 1.35 or later.")

    def _get_enable_fips_from_mc(self) -> Optional[bool]:
        if not self.mc:
            return None
        if hasattr(self.mc, "enable_fips") and self.mc.enable_fips is not None:
            return self.mc.enable_fips
        properties = getattr(self.mc, "properties", None)
        if properties is not None:
            return properties.get("enableFIPS")
        return None

    def get_enable_os_disk_full_caching(self) -> bool:
        """Obtain the value of enable_os_disk_full_caching for the default agent pool profile.
        :return: bool
        """
        return self.raw_param.get("enable_os_disk_full_caching")

    def get_enable_fips(self) -> bool:
        """Obtain the value of enable_fips.
        :return: bool
        """
        enable_fips = self.raw_param.get("enable_fips", False)
        if enable_fips and self.get_disable_fips():
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-fips and --disable-fips at the same time."
            )
        if self.decorator_mode == DecoratorMode.CREATE:
            value_obtained_from_mc = self._get_enable_fips_from_mc()
            if value_obtained_from_mc is not None:
                enable_fips = value_obtained_from_mc

        if enable_fips:
            self._validate_enable_fips_kubernetes_version()
        return bool(enable_fips)

    def get_disable_fips(self) -> bool:
        """Obtain the value of disable_fips.
        :return: bool
        """
        disable_fips = self.raw_param.get("disable_fips", False)
        if disable_fips and self.raw_param.get("enable_fips", False):
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-fips and --disable-fips at the same time."
            )
        return bool(disable_fips)

    def _get_enable_node_hardening_from_mc(self) -> Optional[bool]:
        if not self.mc:
            return None
        if hasattr(self.mc, "enable_node_hardening") and self.mc.enable_node_hardening is not None:
            return self.mc.enable_node_hardening
        properties = getattr(self.mc, "properties", None)
        if properties is not None:
            return properties.get("enableNodeHardening")
        return None

    def get_enable_node_hardening(self) -> bool:
        """Obtain the value of enable_node_hardening.
        :return: bool
        """
        enable_node_hardening = self.raw_param.get("enable_node_hardening", False)
        if enable_node_hardening and self.get_disable_node_hardening():
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-node-hardening and --disable-node-hardening at the same time."
            )
        if self.decorator_mode == DecoratorMode.CREATE:
            value_obtained_from_mc = self._get_enable_node_hardening_from_mc()
            if value_obtained_from_mc is not None:
                enable_node_hardening = value_obtained_from_mc
        return bool(enable_node_hardening)

    def get_disable_node_hardening(self) -> bool:
        """Obtain the value of disable_node_hardening.
        :return: bool
        """
        disable_node_hardening = self.raw_param.get("disable_node_hardening", False)
        if disable_node_hardening and self.raw_param.get("enable_node_hardening", False):
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-node-hardening and --disable-node-hardening at the same time."
            )
        return bool(disable_node_hardening)

    def get_disk_driver(self) -> Optional[ManagedClusterStorageProfileDiskCSIDriver]:
        """Obtain the value of storage_profile.disk_csi_driver

        :return: Optional[ManagedClusterStorageProfileDiskCSIDriver]
        """
        enable_disk_driver = self.raw_param.get("enable_disk_driver")
        disable_disk_driver = self.raw_param.get("disable_disk_driver")

        if not enable_disk_driver and not disable_disk_driver:
            return None
        profile = self.models.ManagedClusterStorageProfileDiskCSIDriver()  # pylint: disable=no-member

        if enable_disk_driver and disable_disk_driver:
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-disk-driver and "
                "--disable-disk-driver at the same time."
            )

        if self.decorator_mode == DecoratorMode.CREATE:
            if disable_disk_driver:
                profile.enabled = False
            else:
                profile.enabled = True

        if self.decorator_mode == DecoratorMode.UPDATE:
            if enable_disk_driver:
                profile.enabled = True
            elif disable_disk_driver:
                msg = (
                    "Please make sure there are no existing PVs and PVCs "
                    "that are used by AzureDisk CSI driver before disabling."
                )
                if not self.get_yes() and not prompt_y_n(msg, default="n"):
                    raise DecoratorEarlyExitException()
                profile.enabled = False

        return profile

    def _get_enable_apiserver_vnet_integration(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of enable_apiserver_vnet_integration.

        This function supports the option of enable_validation. When enable_apiserver_vnet_integration is specified,
        For UPDATE: if apiserver-subnet-id is not used, raise an RequiredArgumentMissingError;

        :return: bool
        """
        # read the original value passed by the command
        enable_apiserver_vnet_integration = self.raw_param.get("enable_apiserver_vnet_integration")
        # In create mode, try to read the property value corresponding to the parameter from the `mc` object.
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                self.mc.api_server_access_profile and
                self.mc.api_server_access_profile.enable_vnet_integration is not None
            ):
                enable_apiserver_vnet_integration = self.mc.api_server_access_profile.enable_vnet_integration

        # this parameter does not need dynamic completion
        # validation
        if enable_validation:
            if self.decorator_mode == DecoratorMode.UPDATE:
                is_apiserver_vnet_integration_cluster = check_is_apiserver_vnet_integration_cluster(self.mc)
                if enable_apiserver_vnet_integration and not is_apiserver_vnet_integration_cluster:
                    if self._get_apiserver_subnet_id(enable_validation=False) is None:
                        raise RequiredArgumentMissingError(
                            "--apiserver-subnet-id is required for update with --enable-apiserver-vnet-integration."
                        )

        return enable_apiserver_vnet_integration

    def get_enable_apiserver_vnet_integration(self) -> bool:
        """Obtain the value of enable_apiserver_vnet_integration.

        This function will verify the parameter by default. When enable_apiserver_vnet_integration is specified,
        For UPDATE: if apiserver-subnet-id is not used, raise an RequiredArgumentMissingError

        :return: bool
        """
        return self._get_enable_apiserver_vnet_integration(enable_validation=True)

    def _get_apiserver_subnet_id(self, enable_validation: bool = False) -> Union[str, None]:
        """Internal function to obtain the value of apiserver_subnet_id.

        This function supports the option of enable_validation. When apiserver_subnet_id is specified,
        if enable_apiserver_vnet_integration is not used, raise an RequiredArgumentMissingError;
        For CREATE: if vnet_subnet_id is not used, raise an RequiredArgumentMissingError;

        :return: bool
        """
        # read the original value passed by the command
        apiserver_subnet_id = self.raw_param.get("apiserver_subnet_id")
        # try to read the property value corresponding to the parameter from the `mc` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                self.mc.api_server_access_profile and
                self.mc.api_server_access_profile.subnet_id is not None
            ):
                apiserver_subnet_id = self.mc.api_server_access_profile.subnet_id

        # this parameter does not need dynamic completion
        # validation
        if enable_validation:
            if self.decorator_mode == DecoratorMode.CREATE:
                # Cross-validate the BYO VNet HOBO subnet trio on every CREATE so partial
                # subnet trios are rejected up front rather than silently dropped.
                self.validate_byo_hobo_subnet_trio()
                vnet_subnet_id = self.get_vnet_subnet_id()
                # For BYO VNet HOBO automatic clusters, --system-node-subnet-id and
                # --node-subnet-id replace --vnet-subnet-id.
                if (
                    apiserver_subnet_id and
                    vnet_subnet_id is None and
                    not self.has_byo_hobo_subnets()
                ):
                    raise RequiredArgumentMissingError(
                        '"--apiserver-subnet-id" requires "--vnet-subnet-id".')

            enable_apiserver_vnet_integration = self._get_enable_apiserver_vnet_integration(
                enable_validation=False)
            if (
                apiserver_subnet_id and
                (
                    enable_apiserver_vnet_integration is None or
                    enable_apiserver_vnet_integration is False
                )
                and self.get_sku_name() != CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC
            ):
                raise RequiredArgumentMissingError(
                    '"--apiserver-subnet-id" requires "--enable-apiserver-vnet-integration".')

        return apiserver_subnet_id

    def get_apiserver_subnet_id(self) -> Union[str, None]:
        """Obtain the value of apiserver_subnet_id.

        This function will verify the parameter by default. When apiserver_subnet_id is specified,
        if enable_apiserver_vnet_integration is not specified, raise an RequiredArgumentMissingError;

        :return: bool
        """
        return self._get_apiserver_subnet_id(enable_validation=True)

    def _get_enable_private_cluster(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of enable_private_cluster for update.

        This function supports the option of enable_validation during update. When enable_private_cluster is specified,
        if api_server_authorized_ip_ranges is assigned, raise an MutuallyExclusiveArgumentError;
        When enable_private_cluster is not specified, disable_public_fqdn, enable_public_fqdn or private_dns_zone
        is assigned, raise an InvalidArgumentValueError.

        For UPDATE: if existing cluster is not using apiserver vnet integration, raise an ArgumentUsageError;

        :return: bool
        """
        # read the original value passed by the command
        enable_apiserver_vnet_integration = self.raw_param.get("enable_apiserver_vnet_integration")
        enable_private_cluster = self.raw_param.get("enable_private_cluster")

        # In create mode, try to read the property value corresponding to the parameter from the `mc` object.
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                self.mc.api_server_access_profile and
                self.mc.api_server_access_profile.enable_private_cluster is not None
            ):
                enable_private_cluster = self.mc.api_server_access_profile.enable_private_cluster

        # this parameter does not need dynamic completion
        # validation
        if enable_validation:
            # copy from cli core
            if self.decorator_mode == DecoratorMode.CREATE:
                if enable_private_cluster:
                    if (
                        safe_lower(self._get_load_balancer_sku(enable_validation=False)) ==
                        CONST_LOAD_BALANCER_SKU_BASIC
                    ):
                        raise InvalidArgumentValueError(
                            "Please use standard load balancer for private cluster"
                        )
                    if self._get_api_server_authorized_ip_ranges(enable_validation=False):
                        raise MutuallyExclusiveArgumentError(
                            "--api-server-authorized-ip-ranges is not supported for private cluster"
                        )
                else:
                    if self._get_disable_public_fqdn(enable_validation=False):
                        raise InvalidArgumentValueError(
                            "--disable-public-fqdn should only be used with --enable-private-cluster"
                        )
                    if self._get_private_dns_zone(enable_validation=False):
                        raise InvalidArgumentValueError(
                            "Invalid private dns zone for public cluster. It should always be empty for public cluster"
                        )

            if self.decorator_mode == DecoratorMode.UPDATE:
                # copy logic from cli core
                is_private_cluster = check_is_private_cluster(self.mc)
                is_apiserver_vnet_integration_cluster = check_is_apiserver_vnet_integration_cluster(self.mc)

                if is_private_cluster or enable_private_cluster:
                    if self._get_api_server_authorized_ip_ranges(enable_validation=False):
                        raise MutuallyExclusiveArgumentError(
                            "--api-server-authorized-ip-ranges is not supported for private cluster"
                        )
                else:
                    if self._get_disable_public_fqdn(enable_validation=False):
                        raise InvalidArgumentValueError(
                            "--disable-public-fqdn can only be used for private cluster"
                        )
                    if self._get_enable_public_fqdn(enable_validation=False):
                        raise InvalidArgumentValueError(
                            "--enable-public-fqdn can only be used for private cluster"
                        )
                # new validation added for vnet integration
                if enable_private_cluster and not enable_apiserver_vnet_integration:
                    if not is_apiserver_vnet_integration_cluster:
                        raise ArgumentUsageError(
                            "Enabling private cluster requires enabling apiserver vnet integration"
                            "(--enable-apiserver-vnet-integration)."
                        )

        return enable_private_cluster

    def get_enable_private_cluster(self) -> bool:
        """Obtain the value of enable_private_cluster.

        This function will verify the parameter by default. When enable_private_cluster is specified,
        For UPDATE: if enable-apiserver-vnet-integration is not used and existing cluster is not using
        apiserver vnet integration, raise an ArgumentUsageError

        :return: bool
        """
        return self._get_enable_private_cluster(enable_validation=True)

    def _get_disable_private_cluster(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of disable_private_cluster.

        This function supports the option of enable_validation.
        For UPDATE: if existing cluster is not using apiserver vnet integration, raise an ArgumentUsageError;

        :return: bool
        """
        # read the original value passed by the command
        enable_apiserver_vnet_integration = self.raw_param.get("enable_apiserver_vnet_integration")
        disable_private_cluster = self.raw_param.get("disable_private_cluster")

        # this parameter does not need dynamic completion
        # validation
        if enable_validation:
            if self.decorator_mode == DecoratorMode.UPDATE:
                # logic copied from cli core
                if disable_private_cluster:
                    if self._get_disable_public_fqdn(enable_validation=False):
                        raise InvalidArgumentValueError(
                            "--disable-public-fqdn can only be used for private cluster"
                        )
                    if self._get_enable_public_fqdn(enable_validation=False):
                        raise InvalidArgumentValueError(
                            "--enable-public-fqdn can only be used for private cluster"
                        )
                # new validation added for apiserver vnet integration
                if disable_private_cluster and not enable_apiserver_vnet_integration:
                    if (
                        self.mc.api_server_access_profile is None or
                        self.mc.api_server_access_profile.enable_vnet_integration is not True
                    ):
                        raise ArgumentUsageError(
                            "Disabling private cluster requires enabling apiserver vnet integration"
                            "(--enable-apiserver-vnet-integration)."
                        )

        return disable_private_cluster

    def get_disable_private_cluster(self) -> bool:
        """Obtain the value of disable_private_cluster.

        This function will verify the parameter by default. When disable_private_cluster is specified,
        For UPDATE: if enable-apiserver-vnet-integration is not used and existing cluster is not using
        apiserver vnet integration, raise an ArgumentUsageError

        :return: bool
        """
        return self._get_disable_private_cluster(enable_validation=True)

    def _get_disable_public_fqdn(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of disable_public_fqdn for update.

        This function supports the option of enable_validation. When enabled, if enable_private_cluster is not specified
        and disable_public_fqdn is assigned, raise an InvalidArgumentValueError. If both disable_public_fqdn and
        enable_public_fqdn are assigned, raise a MutuallyExclusiveArgumentError. In update mode, if
        disable_public_fqdn is assigned and private_dns_zone equals to CONST_PRIVATE_DNS_ZONE_NONE, raise an
        InvalidArgumentValueError.
        :return: bool
        """
        # read the original value passed by the command
        disable_public_fqdn = self.raw_param.get("disable_public_fqdn")

        # In create mode, try to read the property value corresponding to the parameter from the `mc` object.
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                self.mc.api_server_access_profile and
                self.mc.api_server_access_profile.enable_private_cluster_public_fqdn is not None
            ):
                disable_public_fqdn = not self.mc.api_server_access_profile.enable_private_cluster_public_fqdn

        # this parameter does not need dynamic completion
        # validation
        if enable_validation:
            if self.decorator_mode == DecoratorMode.CREATE:
                if disable_public_fqdn and not self._get_enable_private_cluster(enable_validation=False):
                    raise InvalidArgumentValueError(
                        "--disable-public-fqdn should only be used with --enable-private-cluster"
                    )
            if self.decorator_mode == DecoratorMode.UPDATE:
                if disable_public_fqdn:
                    if self._get_enable_public_fqdn(enable_validation=False):
                        raise MutuallyExclusiveArgumentError(
                            "Cannot specify '--enable-public-fqdn' and '--disable-public-fqdn' at the same time"
                        )
                    if (
                        safe_lower(self._get_private_dns_zone(enable_validation=False)) ==
                        CONST_PRIVATE_DNS_ZONE_NONE or
                        safe_lower(self.mc.api_server_access_profile.private_dns_zone) ==
                        CONST_PRIVATE_DNS_ZONE_NONE
                    ):
                        raise InvalidArgumentValueError(
                            "--disable-public-fqdn cannot be applied for none mode private dns zone cluster"
                        )

        return disable_public_fqdn

    def get_disable_public_fqdn(self) -> bool:
        """Obtain the value of disable_public_fqdn.
        This function will verify the parameter by default. If enable_private_cluster is not specified and
        disable_public_fqdn is assigned, raise an InvalidArgumentValueError. If both disable_public_fqdn and
        enable_public_fqdn are assigned, raise a MutuallyExclusiveArgumentError. In update mode, if
        disable_public_fqdn is assigned and private_dns_zone equals to CONST_PRIVATE_DNS_ZONE_NONE, raise an
        InvalidArgumentValueError.
        :return: bool
        """
        return self._get_disable_public_fqdn(enable_validation=True)

    def _get_enable_public_fqdn(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of enable_public_fqdn for update.

        This function supports the option of enable_validation. When enabled, if private cluster is not enabled and
        enable_public_fqdn is assigned, raise an InvalidArgumentValueError. If both disable_public_fqdn and
        enable_public_fqdn are assigned, raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        # read the original value passed by the command
        enable_public_fqdn = self.raw_param.get("enable_public_fqdn")

        # this parameter does not need dynamic completion
        # validation
        if enable_validation:
            if self.decorator_mode == DecoratorMode.UPDATE:
                if enable_public_fqdn:
                    if self._get_disable_public_fqdn(enable_validation=False):
                        raise MutuallyExclusiveArgumentError(
                            "Cannot specify '--enable-public-fqdn' and '--disable-public-fqdn' at the same time"
                        )

        return enable_public_fqdn

    def get_enable_public_fqdn(self) -> bool:
        """Obtain the value of enable_public_fqdn.
        This function will verify the parameter by default. If private cluster is not enabled and enable_public_fqdn
        is assigned, raise an InvalidArgumentValueError. If both disable_public_fqdn and enable_private_cluster are
        assigned, raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        return self._get_enable_public_fqdn(enable_validation=True)

    def _get_private_dns_zone(self, enable_validation: bool = False) -> Union[str, None]:
        """Internal function to obtain the value of private_dns_zone.
        This function supports the option of enable_validation. When enabled and private_dns_zone is assigned, if
        enable_private_cluster is not specified raise an InvalidArgumentValueError. It will also check when both
        private_dns_zone and fqdn_subdomain are assigned, if the value of private_dns_zone is
        CONST_PRIVATE_DNS_ZONE_SYSTEM or CONST_PRIVATE_DNS_ZONE_NONE, raise an InvalidArgumentValueError; Otherwise if
        the value of private_dns_zone is not a valid resource ID, raise an InvalidArgumentValueError. In update mode,
        if disable_public_fqdn is assigned and private_dns_zone equals to CONST_PRIVATE_DNS_ZONE_NONE, raise an
        InvalidArgumentValueError.
        :return: string or None
        """
        # read the original value passed by the command
        private_dns_zone = self.raw_param.get("private_dns_zone")
        # In create mode, try to read the property value corresponding to the parameter from the `mc` object.
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                self.mc.api_server_access_profile and
                self.mc.api_server_access_profile.private_dns_zone is not None
            ):
                private_dns_zone = self.mc.api_server_access_profile.private_dns_zone

        # this parameter does not need dynamic completion
        # validation
        if enable_validation:
            if self.decorator_mode == DecoratorMode.CREATE:
                if private_dns_zone:
                    if not self._get_enable_private_cluster(enable_validation=False):
                        raise InvalidArgumentValueError(
                            "Invalid private dns zone for public cluster. It should always be empty for public cluster"
                        )
                    if (
                        private_dns_zone.lower() != CONST_PRIVATE_DNS_ZONE_SYSTEM and
                        private_dns_zone.lower() != CONST_PRIVATE_DNS_ZONE_NONE
                    ):
                        if not is_valid_resource_id(private_dns_zone):
                            raise InvalidArgumentValueError(
                                private_dns_zone + " is not a valid Azure resource ID."
                            )
                    else:
                        if self._get_fqdn_subdomain(enable_validation=False):
                            raise InvalidArgumentValueError(
                                "--fqdn-subdomain should only be used for private cluster with custom private dns zone"
                            )
            elif self.decorator_mode == DecoratorMode.UPDATE:
                if (
                    self.mc and
                    self.mc.api_server_access_profile and
                    self.mc.api_server_access_profile.private_dns_zone == CONST_PRIVATE_DNS_ZONE_NONE
                ):
                    if self._get_disable_public_fqdn(enable_validation=False):
                        raise InvalidArgumentValueError(
                            "--disable-public-fqdn cannot be applied for none mode private dns zone cluster"
                        )
        return private_dns_zone

    def get_private_dns_zone(self) -> Union[str, None]:
        """Obtain the value of private_dns_zone.
        This function will verify the parameter by default. When private_dns_zone is assigned, if enable_private_cluster
        is not specified raise an InvalidArgumentValueError. It will also check when both private_dns_zone and
        fqdn_subdomain are assigned, if the value of private_dns_zone is CONST_PRIVATE_DNS_ZONE_SYSTEM or
        CONST_PRIVATE_DNS_ZONE_NONE, raise an InvalidArgumentValueError; Otherwise if the value of private_dns_zone is
        not a valid resource ID, raise an InvalidArgumentValueError. In update mode, if disable_public_fqdn is assigned
        and private_dns_zone equals to CONST_PRIVATE_DNS_ZONE_NONE, raise an InvalidArgumentValueError.
        :return: string or None
        """
        return self._get_private_dns_zone(enable_validation=True)

    def _get_api_server_authorized_ip_ranges(self, enable_validation: bool = False) -> List[str]:
        """Internal function to obtain the value of api_server_authorized_ip_ranges for update.

        This function supports the option of enable_validation. When enabled and api_server_authorized_ip_ranges is
        assigned, if load_balancer_sku equals to CONST_LOAD_BALANCER_SKU_BASIC, raise an InvalidArgumentValueError;
        if enable_private_cluster is specified, raise a MutuallyExclusiveArgumentError.
        This function will normalize the parameter by default. It will split the string into a list with "," as the
        delimiter.
        :return: empty list or list of strings
        """
        # read the original value passed by the command
        api_server_authorized_ip_ranges = self.raw_param.get(
            "api_server_authorized_ip_ranges"
        )
        # In create mode, try to read the property value corresponding to the parameter from the `mc` object.
        if self.decorator_mode == DecoratorMode.CREATE:
            read_from_mc = False
            if (
                self.mc and
                self.mc.api_server_access_profile and
                self.mc.api_server_access_profile.authorized_ip_ranges is not None
            ):
                api_server_authorized_ip_ranges = (
                    self.mc.api_server_access_profile.authorized_ip_ranges
                )
                read_from_mc = True

            # normalize
            if not read_from_mc:
                api_server_authorized_ip_ranges = [
                    x.strip()
                    for x in (
                        api_server_authorized_ip_ranges.split(",")
                        if api_server_authorized_ip_ranges
                        else []
                    )
                ]
        elif self.decorator_mode == DecoratorMode.UPDATE:
            # normalize, keep None as None
            if api_server_authorized_ip_ranges is not None:
                api_server_authorized_ip_ranges = [
                    x.strip()
                    for x in (
                        api_server_authorized_ip_ranges.split(",")
                        if api_server_authorized_ip_ranges
                        else []
                    )
                ]

        # validation
        if enable_validation:
            if self.decorator_mode == DecoratorMode.CREATE:
                if api_server_authorized_ip_ranges:
                    if (
                        safe_lower(self._get_load_balancer_sku(enable_validation=False)) ==
                        CONST_LOAD_BALANCER_SKU_BASIC
                    ):
                        raise InvalidArgumentValueError(
                            "--api-server-authorized-ip-ranges can only be used with standard load balancer"
                        )
                    if self._get_enable_private_cluster(enable_validation=False):
                        raise MutuallyExclusiveArgumentError(
                            "--api-server-authorized-ip-ranges is not supported for private cluster"
                        )

        return api_server_authorized_ip_ranges

    def get_api_server_authorized_ip_ranges(self) -> List[str]:
        """Obtain the value of api_server_authorized_ip_ranges.
        This function will verify the parameter by default. When api_server_authorized_ip_ranges is assigned, if
        load_balancer_sku equals to CONST_LOAD_BALANCER_SKU_BASIC, raise an InvalidArgumentValueError; if
        enable_private_cluster is specified, raise a MutuallyExclusiveArgumentError.
        This function will normalize the parameter by default. It will split the string into a list with "," as the
        delimiter.
        :return: empty list or list of strings
        """
        return self._get_api_server_authorized_ip_ranges(enable_validation=True)

    def get_dns_zone_resource_ids(self) -> Union[list, None]:
        """Obtain the value of dns_zone_resource_ids.

        :return: list or None
        """
        # read the original value passed by the command
        dns_zone_resource_ids = self.raw_param.get("dns_zone_resource_ids")
        # normalize
        dns_zone_resource_ids = [
            x.strip()
            for x in (
                dns_zone_resource_ids.split(",")
                if dns_zone_resource_ids
                else []
            )
        ]
        # try to read the property value corresponding to the parameter from the `mc` object
        if (
            self.mc and
            self.mc.ingress_profile and
            self.mc.ingress_profile.web_app_routing and
            self.mc.ingress_profile.web_app_routing.dns_zone_resource_ids is not None
        ):
            dns_zone_resource_ids = self.mc.ingress_profile.web_app_routing.dns_zone_resource_ids

        # for backward compatibility, if --dns-zone-resource-ids is not specified,
        # try to read from --dns-zone-resource-id
        dns_zone_resource_id = self.raw_param.get("dns_zone_resource_id")
        if not dns_zone_resource_ids and dns_zone_resource_id:
            dns_zone_resource_ids = [dns_zone_resource_id]

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return dns_zone_resource_ids

    def _get_enable_keda(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of enable_keda.

        This function supports the option of enable_validation. When enabled, if both enable_keda and disable_keda are
        specified, raise a MutuallyExclusiveArgumentError.

        :return: bool
        """
        # Read the original value passed by the command.
        enable_keda = self.raw_param.get("enable_keda")

        # In create mode, try to read the property value corresponding to the parameter from the `mc` object.
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                self.mc.workload_auto_scaler_profile and
                self.mc.workload_auto_scaler_profile.keda
            ):
                enable_keda = self.mc.workload_auto_scaler_profile.keda.enabled

        # This parameter does not need dynamic completion.
        if enable_validation:
            if enable_keda and self._get_disable_keda(enable_validation=False):
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-keda and --disable-keda at the same time."
                )

        return enable_keda

    def get_enable_keda(self) -> bool:
        """Obtain the value of enable_keda.

        This function will verify the parameter by default. If both enable_keda and disable_keda are specified, raise a
        MutuallyExclusiveArgumentError.

        :return: bool
        """
        return self._get_enable_keda(enable_validation=True)

    def _get_disable_keda(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of disable_keda.

        This function supports the option of enable_validation. When enabled, if both enable_keda and disable_keda are
        specified, raise a MutuallyExclusiveArgumentError.

        :return: bool
        """
        # Read the original value passed by the command.
        disable_keda = self.raw_param.get("disable_keda")

        # This option is not supported in create mode, hence we do not read the property value from the `mc` object.
        # This parameter does not need dynamic completion.
        if enable_validation:
            if disable_keda and self._get_enable_keda(enable_validation=False):
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-keda and --disable-keda at the same time."
                )

        return disable_keda

    def get_disable_keda(self) -> bool:
        """Obtain the value of disable_keda.

        This function will verify the parameter by default. If both enable_keda and disable_keda are specified, raise a
        MutuallyExclusiveArgumentError.

        :return: bool
        """
        return self._get_disable_keda(enable_validation=True)

    def get_custom_ca_trust_certificates(self) -> Union[List[bytes], None]:
        """Reuse the checked certificates across preflight, base and preview profile construction."""
        certs = self.get_intermediate("custom_ca_trust_certificates")
        if certs is not None:
            return certs
        custom_ca_certs_file_path = self.raw_param.get("custom_ca_trust_certificates")
        if not custom_ca_certs_file_path:
            return None
        # CAs are supposed to be separated with a new line, we filter out empty strings (e.g. some stray new line).
        # We only allow up to 10 CAs
        file_content = read_aks_file(custom_ca_certs_file_path).split("\n\n")
        certs = [str.encode(x) for x in file_content if len(x) > 1]
        if len(certs) > 10:
            raise InvalidArgumentValueError(
                f"Only up to 10 new-line separated CAs can be passed, got {len(certs)} instead."
            )
        self.set_intermediate("custom_ca_trust_certificates", certs)
        return certs

    def _get_enable_run_command(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of enable_run_command.
        :return: bool
        """
        enable_run_command = self.raw_param.get("enable_run_command")

        # In create mode, try to read the property value corresponding to the parameter from the `mc` object.
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                hasattr(self.mc, "api_server_access_profile") and  # backward compatibility
                self.mc.api_server_access_profile and
                self.mc.api_server_access_profile.disable_run_command is not None
            ):
                enable_run_command = not self.mc.api_server_access_profile.disable_run_command

        # validation
        if enable_validation:
            if enable_run_command and self._get_disable_run_command(enable_validation=False):
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-run-command and --disable-run-command at the same time."
                )

        return enable_run_command

    def get_enable_run_command(self) -> bool:
        """Obtain the value of enable_run_command.
        This function will verify the parameter by default. If both enable_run_command and disable_run_command are
        specified, raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        return self._get_enable_run_command(enable_validation=True)

    def _get_disable_run_command(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of disable_run_command.
        :return: bool
        """
        disable_run_command = self.raw_param.get("disable_run_command")

        # In create mode, try to read the property value corresponding to the parameter from the `mc` object.
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                hasattr(self.mc, "api_server_access_profile") and  # backward compatibility
                self.mc.api_server_access_profile and
                self.mc.api_server_access_profile.disable_run_command is not None
            ):
                disable_run_command = self.mc.api_server_access_profile.disable_run_command

        # validation
        if enable_validation:
            if disable_run_command and self._get_enable_run_command(enable_validation=False):
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-run-command and --disable-run-command at the same time."
                )
        return disable_run_command

    def get_disable_run_command(self) -> bool:
        """Obtain the value of disable_run_command.
        This function will verify the parameter by default. If both enable_run_command and disable_run_command
        are specified, raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        return self._get_disable_run_command(enable_validation=True)

    def _get_enable_azure_monitor_metrics(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of enable_azure_monitor_metrics.
        This function supports the option of enable_validation. When enabled, if both enable_azure_monitor_metrics and
        disable_azure_monitor_metrics are specified, raise a MutuallyExclusiveArgumentError.

        :return: bool
        """
        # Read the original value passed by the command.
        # TODO: should remove get value from enable_azuremonitormetrics once the option is removed
        enable_azure_monitor_metrics = (
            self.raw_param.get("enable_azure_monitor_metrics") or
            self.raw_param.get("enable_azuremonitormetrics")
        )
        # In create mode, try to read the property value corresponding to the parameter from the `mc` object.
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                self.mc.azure_monitor_profile and
                self.mc.azure_monitor_profile.metrics
            ):
                enable_azure_monitor_metrics = self.mc.azure_monitor_profile.metrics.enabled
            skuName = self.get_sku_name()
            if skuName == CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC:
                enable_azure_monitor_metrics = True
        # This parameter does not need dynamic completion.
        if enable_validation:
            if enable_azure_monitor_metrics and self._get_disable_azure_monitor_metrics(False):
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-azuremonitormetrics and --disable-azuremonitormetrics at the same time."
                )
            if enable_azure_monitor_metrics and not check_is_msi_cluster(self.mc):
                raise RequiredArgumentMissingError(
                    "--enable-azuremonitormetrics can only be specified for clusters with managed identity enabled"
                )
        return enable_azure_monitor_metrics

    def get_enable_azure_monitor_metrics(self) -> bool:
        """Obtain the value of enable_azure_monitor_metrics.
        This function will verify the parameter by default. If both enable_azure_monitor_metrics and
        disable_azure_monitor_metrics are specified, raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        return self._get_enable_azure_monitor_metrics(enable_validation=True)

    def _get_disable_azure_monitor_metrics(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of disable_azure_monitor_metrics.
        This function supports the option of enable_validation. When enabled, if both enable_azure_monitor_metrics and
        disable_azure_monitor_metrics are specified, raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        # Read the original value passed by the command.
        # TODO: should remove get value from disable_azuremonitormetrics once the option is removed
        disable_azure_monitor_metrics = (
            self.raw_param.get("disable_azure_monitor_metrics") or
            self.raw_param.get("disable_azuremonitormetrics")
        )
        if disable_azure_monitor_metrics and self._get_enable_azure_monitor_metrics(False):
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-azuremonitormetrics and --disable-azuremonitormetrics at the same time."
            )
        return disable_azure_monitor_metrics

    def get_disable_azure_monitor_metrics(self) -> bool:
        """Obtain the value of disable_azure_monitor_metrics.
        This function will verify the parameter by default. If both enable_azure_monitor_metrics and
        disable_azure_monitor_metrics are specified, raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        return self._get_disable_azure_monitor_metrics(enable_validation=True)

    def validate_control_plane_metrics_params(self) -> None:
        """Validate the --enable/--disable-control-plane-metrics flag combo and
        its interaction with --enable/--disable-azure-monitor-metrics.

        Raises MutuallyExclusiveArgumentError or RequiredArgumentMissingError on
        an invalid combination. Returns nothing — use this when you want to
        surface validation errors without consuming a parameter value.

        Reads raw_param directly so the getters can also delegate here from
        their enable_validation=True path without recursing.
        """
        enable_cp = self.raw_param.get("enable_control_plane_metrics")
        disable_cp = self.raw_param.get("disable_control_plane_metrics")
        # On create, the property may already be set on the incoming mc object.
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                self.mc.azure_monitor_profile and
                self.mc.azure_monitor_profile.metrics and
                self.mc.azure_monitor_profile.metrics.control_plane
            ):
                enable_cp = self.mc.azure_monitor_profile.metrics.control_plane.enabled

        if enable_cp and disable_cp:
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-control-plane-metrics and --disable-control-plane-metrics "
                "at the same time."
            )

        if enable_cp:
            # Reject combining enable-control-plane-metrics with disable-azure-monitor-metrics
            # in the same command — the resulting payload would be inconsistent.
            if self._get_disable_azure_monitor_metrics(False):
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-control-plane-metrics together with "
                    "--disable-azure-monitor-metrics."
                )
            # Must have Azure Monitor metrics enabled (either already or in this command).
            already_enabled = (
                self.mc and
                self.mc.azure_monitor_profile and
                self.mc.azure_monitor_profile.metrics and
                self.mc.azure_monitor_profile.metrics.enabled
            )
            enabling_now = self._get_enable_azure_monitor_metrics(False)
            if not already_enabled and not enabling_now:
                raise RequiredArgumentMissingError(
                    "--enable-control-plane-metrics requires Azure Monitor metrics to be enabled. "
                    "Specify --enable-azure-monitor-metrics or run on a cluster that already has "
                    "Azure Monitor metrics enabled."
                )

    def _get_enable_control_plane_metrics(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of enable_control_plane_metrics.
        When enable_validation is True, the flag combinations are validated via
        validate_control_plane_metrics_params before the value is returned.

        :return: bool
        """
        # Read the original value passed by the command.
        enable_control_plane_metrics = self.raw_param.get("enable_control_plane_metrics")
        # In create mode, try to read the property value corresponding to the parameter from the `mc` object.
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.mc and
                self.mc.azure_monitor_profile and
                self.mc.azure_monitor_profile.metrics and
                self.mc.azure_monitor_profile.metrics.control_plane
            ):
                enable_control_plane_metrics = self.mc.azure_monitor_profile.metrics.control_plane.enabled
        if enable_validation:
            self.validate_control_plane_metrics_params()
        return bool(enable_control_plane_metrics)

    def get_enable_control_plane_metrics(self) -> bool:
        """Obtain the value of enable_control_plane_metrics.
        This function will verify the parameter by default. If both enable_control_plane_metrics and
        disable_control_plane_metrics are specified, raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        return self._get_enable_control_plane_metrics(enable_validation=True)

    def _get_disable_control_plane_metrics(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of disable_control_plane_metrics.
        When enable_validation is True, the flag combinations are validated via
        validate_control_plane_metrics_params before the value is returned.

        :return: bool
        """
        # Read the original value passed by the command.
        disable_control_plane_metrics = self.raw_param.get("disable_control_plane_metrics")
        if enable_validation:
            self.validate_control_plane_metrics_params()
        return bool(disable_control_plane_metrics)

    def get_disable_control_plane_metrics(self) -> bool:
        """Obtain the value of disable_control_plane_metrics.
        This function will verify the parameter by default. If both enable_control_plane_metrics and
        disable_control_plane_metrics are specified, raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        return self._get_disable_control_plane_metrics(enable_validation=True)

    def _get_enable_azure_monitor_app_monitoring(self, enable_validation=True) -> bool:
        """Internal function to obtain the value of enable_azure_monitor_app_monitoring.
        This function supports the option of enable_validation. When enabled, if both
        enable_azure_monitor_app_monitoring and disable_azure_monitor_app_monitoring are specified,
        raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        # Read the original value passed by the command.
        enable_azure_monitor_app_monitoring = self.raw_param.get("enable_azure_monitor_app_monitoring")

        # This parameter does not need dynamic completion.
        if enable_validation:
            if enable_azure_monitor_app_monitoring and self._get_disable_azure_monitor_app_monitoring(False):
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-azure-monitor-app-monitoring and --disable-azure-monitor-app-monitoring "
                    "at the same time."
                )
        return enable_azure_monitor_app_monitoring

    def get_enable_azure_monitor_app_monitoring(self) -> bool:
        """Obtain the value of enable_azure_monitor_app_monitoring.
        If both enable_azure_monitor_app_monitoring and
        disable_azure_monitor_app_monitoring are specified, raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        return self._get_enable_azure_monitor_app_monitoring(enable_validation=True)

    def _get_disable_azure_monitor_app_monitoring(self, enable_validation=True) -> bool:
        """Internal function to obtain the value of disable_azure_monitor_app_monitoring.
        This function supports the option of enable_validation. When enabled, if both
        enable_azure_monitor_app_monitoring and disable_azure_monitor_app_monitoring are specified,
        raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        # Read the original value passed by the command.
        disable_azure_monitor_app_monitoring = self.raw_param.get("disable_azure_monitor_app_monitoring")
        if disable_azure_monitor_app_monitoring and self._get_enable_azure_monitor_app_monitoring(False):
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-azure-monitor-app-monitoring and --disable-azure-monitor-app-monitoring "
                "at the same time."
            )
        return disable_azure_monitor_app_monitoring

    def get_disable_azure_monitor_app_monitoring(self) -> bool:
        """Obtain the value of disable_azure_monitor_app_monitoring.
        If both enable_azure_monitor_app_monitoring and
        disable_azure_monitor_app_monitoring are specified, raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        return self._get_disable_azure_monitor_app_monitoring(enable_validation=True)

    def _get_enable_azure_monitor_logs(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of enable_azure_monitor_logs.
        This function supports the option of enable_validation. When enabled, if both
        enable_azure_monitor_logs and disable_azure_monitor_logs are specified,
        raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        # Read the original value passed by the command.
        enable_azure_monitor_logs = self.raw_param.get("enable_azure_monitor_logs")
        if enable_validation and enable_azure_monitor_logs:
            if self._get_disable_azure_monitor_logs(False):
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-azure-monitor-logs and --disable-azure-monitor-logs at the same time."
                )
            # The Azure Monitor Profile is managed-identity only, so the legacy auth flag is
            # meaningless on this path. On update the parameter defaults to None, so any value is an
            # explicit request. On create it defaults to True, which is indistinguishable from the
            # user passing it; only an explicit False is detectable there, and that is the case that
            # actually conflicts because it asks for shared-key auth.
            enable_msi_auth = self.raw_param.get("enable_msi_auth_for_monitoring")
            explicitly_requested = (
                enable_msi_auth is not None
                if self.decorator_mode == DecoratorMode.UPDATE
                else enable_msi_auth is False
            )
            if explicitly_requested:
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-msi-auth-for-monitoring with --enable-azure-monitor-logs. "
                    "Azure Monitor logs always uses managed identity authentication, so the flag has no "
                    "effect. Remove --enable-msi-auth-for-monitoring, or use '--enable-addons monitoring' "
                    "if you need to control the authentication mode."
                )

        return enable_azure_monitor_logs

    def get_enable_azure_monitor_logs(self) -> bool:
        """Obtain the value of enable_azure_monitor_logs.
        If both enable_azure_monitor_logs and disable_azure_monitor_logs are specified,
        raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        return self._get_enable_azure_monitor_logs(enable_validation=True)

    def _get_disable_azure_monitor_logs(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of disable_azure_monitor_logs.
        This function supports the option of enable_validation. When enabled, if both
        enable_azure_monitor_logs and disable_azure_monitor_logs are specified,
        raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        # Read the original value passed by the command.
        disable_azure_monitor_logs = self.raw_param.get("disable_azure_monitor_logs")
        if enable_validation and disable_azure_monitor_logs and self._get_enable_azure_monitor_logs(False):
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-azure-monitor-logs and --disable-azure-monitor-logs at the same time."
            )
        return disable_azure_monitor_logs

    def get_disable_azure_monitor_logs(self) -> bool:
        """Obtain the value of disable_azure_monitor_logs.
        If both enable_azure_monitor_logs and disable_azure_monitor_logs are specified,
        raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        return self._get_disable_azure_monitor_logs(enable_validation=True)

    def _validate_container_insights_setting(self, flag_name: str) -> None:
        """Validate that an AMP containerInsights setting can be applied by this command.

        These settings live only on the Azure Monitor Profile, so they need the profile to be
        turned on by this command or, on update, to be on already.
        """
        if self._get_disable_azure_monitor_logs(False):
            raise InvalidArgumentValueError(
                f"{flag_name} cannot be specified when --disable-azure-monitor-logs is used."
            )
        if self._get_enable_azure_monitor_logs(False):
            return
        if self.decorator_mode == DecoratorMode.UPDATE:
            if _is_container_insights_enabled(self.mc):
                return
            raise InvalidArgumentValueError(
                f"{flag_name} can only be specified when --enable-azure-monitor-logs is also "
                "specified or Azure Monitor logs is already enabled on the cluster."
            )
        raise InvalidArgumentValueError(
            f"{flag_name} can only be specified when --enable-azure-monitor-logs is also specified."
        )

    def get_syslog_port(self) -> Union[int, None]:
        """Obtain the value of syslog_port.

        Returns None when the flag is omitted, which leaves the server default (28330) in place.
        :return: int or None
        """
        syslog_port = self.raw_param.get("syslog_port")
        if syslog_port is None:
            return None

        if syslog_port < 1 or syslog_port > 65535:
            raise InvalidArgumentValueError(
                "--syslog-port must be a valid TCP port between 1 and 65535."
            )
        self._validate_container_insights_setting("--syslog-port")
        return syslog_port

    def get_data_collection_settings(self) -> Union[str, None]:
        """Obtain the value of data_collection_settings, rejecting an oversized settings file.

        The base implementation returns the *path* the settings were read from. The settings
        themselves are serialized into the data collection rule request, which the service rejects
        with "Request Header Fields Too Large" past roughly this size, so the length that matters
        is that of the parsed contents. Measuring the path instead would never trigger and would
        let an oversized file through to fail the DCR call with that opaque error.

        Raised rather than silently dropped: dropping the settings falls back to the default
        collection settings, which changes what the cluster ingests without telling the caller.

        :return: string or None
        """
        data_collection_settings_file_path = super().get_data_collection_settings()
        if not data_collection_settings_file_path:
            return data_collection_settings_file_path

        serialized_length = len(json.dumps(get_file_json(data_collection_settings_file_path)))
        if serialized_length > CONST_DATA_COLLECTION_SETTINGS_MAX_CHARS:
            raise InvalidArgumentValueError(
                f"--data-collection-settings is too large: {serialized_length} characters once "
                f"serialized, the limit is {CONST_DATA_COLLECTION_SETTINGS_MAX_CHARS}. Reduce "
                "the number of namespaces or streams in the file and retry."
            )
        return data_collection_settings_file_path

    def get_disable_prometheus_metrics_scraping(self) -> Union[bool, None]:
        """Obtain the value to write to containerInsights.disablePrometheusMetricsScraping.

        Returns None when neither flag is given, so the field is left untouched.
        :return: bool or None
        """
        enable_scraping = self.raw_param.get("enable_prometheus_metrics_scraping")
        disable_scraping = self.raw_param.get("disable_prometheus_metrics_scraping")

        if enable_scraping and disable_scraping:
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-prometheus-metrics-scraping and "
                "--disable-prometheus-metrics-scraping at the same time."
            )
        if not enable_scraping and not disable_scraping:
            return None

        self._validate_container_insights_setting(
            "--disable-prometheus-metrics-scraping" if disable_scraping
            else "--enable-prometheus-metrics-scraping"
        )
        return bool(disable_scraping)

    # OpenTelemetry methods
    def _get_enable_opentelemetry_metrics(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of enable_opentelemetry_metrics.
        This function supports the option of enable_validation. When enabled, if both
        enable_opentelemetry_metrics and disable_opentelemetry_metrics are specified,
        raise a MutuallyExclusiveArgumentError.
        For update operations, also validates that Azure Monitor metrics is enabled
        in the cluster's Azure Monitor profile.
        :return: bool
        """
        # Read the original value passed by the command.
        enable_opentelemetry_metrics = self.raw_param.get("enable_opentelemetry_metrics")

        # This parameter does not need dynamic completion.
        if enable_validation:
            if enable_opentelemetry_metrics and self._get_disable_opentelemetry_metrics(
                    enable_validation=False):
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-opentelemetry-metrics and "
                    "--disable-opentelemetry-metrics at the same time."
                )

            # For update operations, validate that Azure Monitor metrics is enabled
            # in the cluster's Azure Monitor profile
            if (enable_opentelemetry_metrics and
                    self.decorator_mode == DecoratorMode.UPDATE and
                    self.mc):
                # Check if Azure Monitor metrics is enabled via command parameters
                azure_monitor_enabled_via_params = (
                    self._get_enable_azure_monitor_metrics(enable_validation=False) or
                    self.raw_param.get("enable_azuremonitormetrics")
                )

                # Check if Azure Monitor metrics is already enabled in the cluster's Azure Monitor profile
                azure_monitor_enabled_in_profile = (
                    self.mc.azure_monitor_profile and
                    self.mc.azure_monitor_profile.metrics and
                    self.mc.azure_monitor_profile.metrics.enabled
                )

                if not azure_monitor_enabled_via_params and not azure_monitor_enabled_in_profile:
                    raise ArgumentUsageError(
                        "OpenTelemetry metrics requires Azure Monitor metrics to be enabled. "
                        "Azure Monitor metrics is not currently enabled in the cluster. "
                        "Please add --enable-azure-monitor-metrics to your command."
                    )
        return enable_opentelemetry_metrics if enable_opentelemetry_metrics is not None else False

    def get_enable_opentelemetry_metrics(self) -> bool:
        """Obtain the value of enable_opentelemetry_metrics.
        This function will verify the parameter by default. If both enable_opentelemetry_metrics and
        disable_opentelemetry_metrics are specified, raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        return self._get_enable_opentelemetry_metrics(enable_validation=True)

    def _get_disable_opentelemetry_metrics(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of disable_opentelemetry_metrics.
        This function supports the option of enable_validation. When enabled, if both enable_opentelemetry_metrics and
        disable_opentelemetry_metrics are specified, raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        # Read the original value passed by the command.
        disable_opentelemetry_metrics = self.raw_param.get("disable_opentelemetry_metrics")

        if enable_validation:
            if disable_opentelemetry_metrics and self._get_enable_opentelemetry_metrics(
                    enable_validation=False):
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-opentelemetry-metrics and "
                    "--disable-opentelemetry-metrics at the same time."
                )
        return disable_opentelemetry_metrics if disable_opentelemetry_metrics is not None else False

    def get_disable_opentelemetry_metrics(self) -> bool:
        """Obtain the value of disable_opentelemetry_metrics.
        This function will verify the parameter by default. If both enable_opentelemetry_metrics and
        disable_opentelemetry_metrics are specified, raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        return self._get_disable_opentelemetry_metrics(enable_validation=True)

    def get_opentelemetry_metrics_port(self) -> Union[int, None]:
        """Obtain the value of opentelemetry_metrics_port.
        :return: int or None
        """
        opentelemetry_metrics_port = self.raw_param.get("opentelemetry_metrics_port")

        # Validate that port is only specified when OpenTelemetry metrics are enabled
        if opentelemetry_metrics_port is not None:
            # Validate that port is not negative
            if opentelemetry_metrics_port < 0:
                raise InvalidArgumentValueError(
                    "--opentelemetry-metrics-port-http must be a non-negative integer."
                )
            # Check if disabling Azure Monitor metrics - port specification is invalid
            if self.get_disable_azure_monitor_metrics():
                raise InvalidArgumentValueError(
                    "--opentelemetry-metrics-port-http cannot be specified when --disable-azure-monitor-metrics is used."
                )
            # Disabling the receiver in the same command clears its ports, so a port supplied
            # alongside it would be accepted and then silently dropped.
            if self.get_disable_opentelemetry_metrics():
                raise InvalidArgumentValueError(
                    "--opentelemetry-metrics-port-http cannot be specified when "
                    "--disable-opentelemetry-metrics is used."
                )

            # For CREATE: --enable-opentelemetry-metrics must be explicitly specified
            if self.decorator_mode == DecoratorMode.CREATE:
                if not self.get_enable_opentelemetry_metrics():
                    raise InvalidArgumentValueError(
                        "--opentelemetry-metrics-port-http can only be specified when "
                        "--enable-opentelemetry-metrics is also specified."
                    )
            # For UPDATE: allow if either explicitly enabling OR already enabled in cluster
            elif self.decorator_mode == DecoratorMode.UPDATE:
                explicitly_enabling = self.get_enable_opentelemetry_metrics()
                already_enabled = (
                    self.mc and
                    self.mc.azure_monitor_profile and
                    self.mc.azure_monitor_profile.app_monitoring and
                    self.mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics and
                    self.mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics.enabled
                )
                if not explicitly_enabling and not already_enabled:
                    raise InvalidArgumentValueError(
                        "--opentelemetry-metrics-port-http can only be specified when "
                        "--enable-opentelemetry-metrics is also specified or "
                        "OpenTelemetry metrics are already enabled."
                    )

        return opentelemetry_metrics_port

    def get_opentelemetry_metrics_port_grpc(self) -> Union[int, None]:
        """Obtain the value of opentelemetry_metrics_port_grpc.
        :return: int or None
        """
        opentelemetry_metrics_port_grpc = self.raw_param.get("opentelemetry_metrics_port_grpc")

        # Validate that port is only specified when OpenTelemetry metrics are enabled
        if opentelemetry_metrics_port_grpc is not None:
            # Validate that port is not negative
            if opentelemetry_metrics_port_grpc < 0:
                raise InvalidArgumentValueError(
                    "--opentelemetry-metrics-port-grpc must be a non-negative integer."
                )
            # Check if disabling Azure Monitor metrics - port specification is invalid
            if self.get_disable_azure_monitor_metrics():
                raise InvalidArgumentValueError(
                    "--opentelemetry-metrics-port-grpc cannot be specified when --disable-azure-monitor-metrics is used."
                )
            # See get_opentelemetry_metrics_port for why a disable in the same command is rejected.
            if self.get_disable_opentelemetry_metrics():
                raise InvalidArgumentValueError(
                    "--opentelemetry-metrics-port-grpc cannot be specified when "
                    "--disable-opentelemetry-metrics is used."
                )

            # For CREATE: --enable-opentelemetry-metrics must be explicitly specified
            if self.decorator_mode == DecoratorMode.CREATE:
                if not self.get_enable_opentelemetry_metrics():
                    raise InvalidArgumentValueError(
                        "--opentelemetry-metrics-port-grpc can only be specified when "
                        "--enable-opentelemetry-metrics is also specified."
                    )
            # For UPDATE: allow if either explicitly enabling OR already enabled in cluster
            elif self.decorator_mode == DecoratorMode.UPDATE:
                explicitly_enabling = self.get_enable_opentelemetry_metrics()
                already_enabled = (
                    self.mc and
                    self.mc.azure_monitor_profile and
                    self.mc.azure_monitor_profile.app_monitoring and
                    self.mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics and
                    self.mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics.enabled
                )
                if not explicitly_enabling and not already_enabled:
                    raise InvalidArgumentValueError(
                        "--opentelemetry-metrics-port-grpc can only be specified when "
                        "--enable-opentelemetry-metrics is also specified or "
                        "OpenTelemetry metrics are already enabled."
                    )

        return opentelemetry_metrics_port_grpc

    def _get_enable_opentelemetry_logs(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of enable_opentelemetry_logs.
        This function supports the option of enable_validation. When enabled, if both enable_opentelemetry_logs and
        disable_opentelemetry_logs are specified, raise a MutuallyExclusiveArgumentError.
        For update operations, also validates that Azure Monitor logs is enabled in the cluster's Azure Monitor profile.
        :return: bool
        """
        # Read the original value passed by the command.
        enable_opentelemetry_logs = self.raw_param.get("enable_opentelemetry_logs")

        # This parameter does not need dynamic completion.
        if enable_validation:
            if enable_opentelemetry_logs and self._get_disable_opentelemetry_logs(
                    enable_validation=False):
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-opentelemetry-logs-traces and "
                    "--disable-opentelemetry-logs-traces at the same time."
                )

            # For update operations, validate that Azure Monitor logs is enabled
            # in the cluster's Azure Monitor profile OR being enabled in this command
            if (enable_opentelemetry_logs and
                    self.decorator_mode == DecoratorMode.UPDATE and
                    self.mc):
                # Check if Azure Monitor logs is being enabled in this command
                enable_azure_monitor_logs_in_command = self.raw_param.get("enable_azure_monitor_logs")

                # Azure Monitor logs may be on through the AMP containerInsights profile or the
                # legacy omsagent addon.
                monitoring_addon_currently_enabled = _is_monitoring_enabled_on_mc(
                    self.mc, self.get_addon_consts()
                )

                # Allow OpenTelemetry logs if monitoring is either:
                # 1. Currently enabled in the cluster (via new API or legacy addon), OR
                # 2. Being enabled in this command
                if not (monitoring_addon_currently_enabled or enable_azure_monitor_logs_in_command):
                    raise ArgumentUsageError(
                        "OpenTelemetry logs requires Azure Monitor logs (monitoring addon) to be enabled. "
                        "Add --enable-azure-monitor-logs to your command."
                    )
        return enable_opentelemetry_logs if enable_opentelemetry_logs is not None else False

    def get_enable_opentelemetry_logs(self) -> bool:
        """Obtain the value of enable_opentelemetry_logs.
        This function will verify the parameter by default. If both enable_opentelemetry_logs and
        disable_opentelemetry_logs are specified, raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        return self._get_enable_opentelemetry_logs(enable_validation=True)

    def _get_disable_opentelemetry_logs(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of disable_opentelemetry_logs.
        This function supports the option of enable_validation. When enabled, if both enable_opentelemetry_logs and
        disable_opentelemetry_logs are specified, raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        # Read the original value passed by the command.
        disable_opentelemetry_logs = self.raw_param.get("disable_opentelemetry_logs")

        if enable_validation:
            if disable_opentelemetry_logs and self._get_enable_opentelemetry_logs(enable_validation=False):
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-opentelemetry-logs-traces and "
                    "--disable-opentelemetry-logs-traces at the same time."
                )
        return disable_opentelemetry_logs if disable_opentelemetry_logs is not None else False

    def get_disable_opentelemetry_logs(self) -> bool:
        """Obtain the value of disable_opentelemetry_logs.
        This function will verify the parameter by default. If both enable_opentelemetry_logs and
        disable_opentelemetry_logs are specified, raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        return self._get_disable_opentelemetry_logs(enable_validation=True)

    def get_opentelemetry_logs_port(self) -> Union[int, None]:
        """Obtain the value of opentelemetry_logs_port.
        :return: int or None
        """
        opentelemetry_logs_port = self.raw_param.get("opentelemetry_logs_port")

        # Validate that port is only specified when OpenTelemetry logs are enabled
        if opentelemetry_logs_port is not None:
            # Validate that port is not negative
            if opentelemetry_logs_port < 0:
                raise InvalidArgumentValueError(
                    "--opentelemetry-logs-traces-port-http must be a non-negative integer."
                )
            # Check if disabling Azure Monitor logs - port specification is invalid
            if self.get_disable_azure_monitor_logs():
                raise InvalidArgumentValueError(
                    "--opentelemetry-logs-traces-port-http cannot be specified when --disable-azure-monitor-logs is used."
                )
            # See get_opentelemetry_metrics_port for why a disable in the same command is rejected.
            if self.get_disable_opentelemetry_logs():
                raise InvalidArgumentValueError(
                    "--opentelemetry-logs-traces-port-http cannot be specified when "
                    "--disable-opentelemetry-logs-traces is used."
                )

            # For CREATE: --enable-opentelemetry-logs-traces must be explicitly specified
            if self.decorator_mode == DecoratorMode.CREATE:
                if not self.get_enable_opentelemetry_logs():
                    raise InvalidArgumentValueError(
                        "--opentelemetry-logs-traces-port-http can only be specified when "
                        "--enable-opentelemetry-logs-traces is also specified."
                    )
            # For UPDATE: allow if either explicitly enabling OR already enabled in cluster
            elif self.decorator_mode == DecoratorMode.UPDATE:
                explicitly_enabling = self.get_enable_opentelemetry_logs()
                already_enabled = (
                    self.mc and
                    self.mc.azure_monitor_profile and
                    self.mc.azure_monitor_profile.app_monitoring and
                    self.mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces and
                    self.mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.enabled
                )
                if not explicitly_enabling and not already_enabled:
                    raise InvalidArgumentValueError(
                        "--opentelemetry-logs-traces-port-http can only be specified when "
                        "--enable-opentelemetry-logs-traces is also specified or "
                        "OpenTelemetry logs are already enabled."
                    )

        return opentelemetry_logs_port

    def get_opentelemetry_logs_traces_port_grpc(self) -> Union[int, None]:
        """Obtain the value of opentelemetry_logs_traces_port_grpc.
        :return: int or None
        """
        opentelemetry_logs_traces_port_grpc = self.raw_param.get("opentelemetry_logs_traces_port_grpc")

        # Validate that port is only specified when OpenTelemetry logs are enabled
        if opentelemetry_logs_traces_port_grpc is not None:
            # Validate that port is not negative
            if opentelemetry_logs_traces_port_grpc < 0:
                raise InvalidArgumentValueError(
                    "--opentelemetry-logs-traces-port-grpc must be a non-negative integer."
                )
            # Check if disabling Azure Monitor logs - port specification is invalid
            if self.get_disable_azure_monitor_logs():
                raise InvalidArgumentValueError(
                    "--opentelemetry-logs-traces-port-grpc cannot be specified when --disable-azure-monitor-logs is used."
                )
            # See get_opentelemetry_metrics_port for why a disable in the same command is rejected.
            if self.get_disable_opentelemetry_logs():
                raise InvalidArgumentValueError(
                    "--opentelemetry-logs-traces-port-grpc cannot be specified when "
                    "--disable-opentelemetry-logs-traces is used."
                )

            # For CREATE: --enable-opentelemetry-logs-traces must be explicitly specified
            if self.decorator_mode == DecoratorMode.CREATE:
                if not self.get_enable_opentelemetry_logs():
                    raise InvalidArgumentValueError(
                        "--opentelemetry-logs-traces-port-grpc can only be specified when "
                        "--enable-opentelemetry-logs-traces is also specified."
                    )
            # For UPDATE: allow if either explicitly enabling OR already enabled in cluster
            elif self.decorator_mode == DecoratorMode.UPDATE:
                explicitly_enabling = self.get_enable_opentelemetry_logs()
                already_enabled = (
                    self.mc and
                    self.mc.azure_monitor_profile and
                    self.mc.azure_monitor_profile.app_monitoring and
                    self.mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces and
                    self.mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.enabled
                )
                if not explicitly_enabling and not already_enabled:
                    raise InvalidArgumentValueError(
                        "--opentelemetry-logs-traces-port-grpc can only be specified when "
                        "--enable-opentelemetry-logs-traces is also specified or "
                        "OpenTelemetry logs are already enabled."
                    )

        return opentelemetry_logs_traces_port_grpc

    def get_enable_high_log_scale_mode(self) -> Union[bool, None]:
        """Obtain the value of enable_high_log_scale_mode.

        This method overrides the base class implementation to automatically enable high log scale mode
        when container network logs are enabled. It validates that:
        1. ACNS (Advanced Container Networking Services) is enabled
        2. Monitoring addon is enabled
        3. User has not explicitly disabled high log scale mode

        :return: bool or None
        """
        # Read the original value passed by the command
        enable_high_log_scale_mode = self.raw_param.get("enable_high_log_scale_mode")

        # Check if container network logs are being enabled
        enable_container_network_logs = (
            self.raw_param.get("enable_container_network_logs") or
            self.raw_param.get("enable_retina_flow_logs")
        )

        # If container network logs are being enabled, auto-enable high log scale mode
        if enable_container_network_logs:
            # If user explicitly set enable_high_log_scale_mode to False, raise an error
            if enable_high_log_scale_mode is False:
                raise MutuallyExclusiveArgumentError(
                    "Cannot explicitly disable --enable-high-log-scale-mode when "
                    "--enable-container-network-logs is specified. Container network logs "
                    "requires high log scale mode to be enabled."
                )

            # Validate that ACNS is enabled (either being enabled now or already enabled in cluster)
            enable_acns = self.raw_param.get("enable_acns")
            acns_already_enabled = (
                self.mc and
                self.mc.network_profile and
                self.mc.network_profile.advanced_networking and
                self.mc.network_profile.advanced_networking.enabled
            )
            if not enable_acns and not acns_already_enabled:
                raise RequiredArgumentMissingError(
                    "Container network logs with high log scale mode requires ACNS to be enabled. "
                    "Please add --enable-acns to your command."
                )

            # Validate that monitoring is enabled (either being enabled now or already in the cluster)
            addon_consts = self.get_addon_consts()

            # Check if monitoring is being enabled in the command
            enable_addons = self.raw_param.get("enable_addons")
            monitoring_being_enabled = enable_addons and "monitoring" in enable_addons

            # Check if enabling Azure Monitor logs
            enable_azure_monitor_logs = self.raw_param.get("enable_azure_monitor_logs")

            # Check if monitoring is already enabled on the cluster, via the AMP profile or the addon
            monitoring_addon_enabled = _is_monitoring_enabled_on_mc(self.mc, addon_consts)

            if not monitoring_being_enabled and not enable_azure_monitor_logs and not monitoring_addon_enabled:
                raise RequiredArgumentMissingError(
                    "Container network logs with high log scale mode requires Azure Monitor logs to be enabled. "
                    "Please add '--enable-addons monitoring' or '--enable-azure-monitor-logs' to your command."
                )

            # Auto-enable high log scale mode
            return True

        # If user explicitly disables HLSM, check if CNL is already enabled on the cluster
        if enable_high_log_scale_mode is False:
            if _is_container_network_logs_enabled_on_mc(self.mc, self.get_addon_consts()):
                raise MutuallyExclusiveArgumentError(
                    "Cannot explicitly disable --enable-high-log-scale-mode while "
                    "container network logs are enabled on the cluster. "
                    "Please disable container network logs first with --disable-container-network-logs."
                )

        # If container network logs are not being enabled, return the original value
        return enable_high_log_scale_mode

    def _get_enable_vpa(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of enable_vpa.
        This function supports the option of enable_vpa. When enabled, if both enable_vpa and enable_vpa are
        specified, raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        # Read the original value passed by the command.
        enable_vpa = self.raw_param.get("enable_vpa")

        # This parameter does not need dynamic completion.
        if enable_validation:
            if enable_vpa and self._get_disable_vpa(enable_validation=False):
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-vpa and --disable-vpa at the same time."
                )

        return enable_vpa

    def get_enable_vpa(self) -> bool:
        """Obtain the value of enable_vpa.

        This function will verify the parameter by default. If both enable_vpa and disable_vpa are specified, raise
        a MutuallyExclusiveArgumentError.

        :return: bool
        """
        return self._get_enable_vpa(enable_validation=True)

    def _get_disable_vpa(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of disable_vpa.

        This function supports the option of enable_vpa. When enabled, if both enable_vpa and disable_vpa are specified,
        raise a MutuallyExclusiveArgumentError.

        :return: bool
        """
        # Read the original value passed by the command.
        disable_vpa = self.raw_param.get("disable_vpa")

        # This option is not supported in create mode, hence we do not read the property value from the `mc` object.
        # This parameter does not need dynamic completion.
        if enable_validation:
            if disable_vpa and self._get_enable_vpa(enable_validation=False):
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-vpa and --disable-vpa at the same time."
                )

        return disable_vpa

    def get_disable_vpa(self) -> bool:
        """Obtain the value of disable_vpa.

        This function will verify the parameter by default. If both enable_vpa and disable_vpa are specified,
        raise a MutuallyExclusiveArgumentError.

        :return: bool
        """
        return self._get_disable_vpa(enable_validation=True)

    def _get_enable_optimized_addon_scaling(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of enable_optimized_addon_scaling.
        This function supports the option of enable_optimized_addon_scaling.
        When enabled, if both enable_optimized_addon_scaling and disable_optimized_addon_scaling are
        specified, raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        # Read the original value passed by the command.
        enable_optimized_addon_scaling = self.raw_param.get("enable_optimized_addon_scaling")

        # This parameter does not need dynamic completion.
        if enable_validation:
            if enable_optimized_addon_scaling and self._get_disable_optimized_addon_scaling(enable_validation=False):
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-optimized-addon-scaling and \
                    --disable-optimized-addon-scaling at the same time."
                )

        return enable_optimized_addon_scaling

    def get_enable_optimized_addon_scaling(self) -> bool:
        """Obtain the value of enable_optimized_addon_scaling.
        This function will verify the parameter by default.
        If both enable_optimized_addon_scaling and disable_optimized_addon_scaling are specified,
        raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        return self._get_enable_optimized_addon_scaling(enable_validation=True)

    def _get_disable_optimized_addon_scaling(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of disable_optimized_addon_scaling.
        This function supports the option of enable_optimized_addon_scaling.
        When enabled, if both enable_optimized_addon_scaling and disable_optimized_addon_scaling are specified,
        raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        # Read the original value passed by the command.
        disable_optimized_addon_scaling = self.raw_param.get("disable_optimized_addon_scaling")

        # This option is not supported in create mode, hence we do not read the property value from the `mc` object.
        # This parameter does not need dynamic completion.
        if enable_validation:
            if disable_optimized_addon_scaling and self._get_enable_optimized_addon_scaling(enable_validation=False):
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-optimized-addon-scaling and \
                    --disable-optimized-addon-scaling at the same time."
                )

        return disable_optimized_addon_scaling

    def get_disable_optimized_addon_scaling(self) -> bool:
        """Obtain the value of disable_optimized_addon_scaling.
        This function will verify the parameter by default.
        If both enable_optimized_addon_scaling and disable_optimized_addon_scaling are specified,
        raise a MutuallyExclusiveArgumentError.
        :return: bool
        """
        return self._get_disable_optimized_addon_scaling(enable_validation=True)

    def get_ssh_key_value_for_update(self) -> Tuple[str, bool]:
        """Obtain the value of ssh_key_value for "az aks update".

        Note: no_ssh_key will not be decorated into the `mc` object.

        If the user provides a string-like input for --ssh-key-value, the validator function
        "validate_ssh_key_for_update" will check whether it is a file path, if so, read its content and return;
        if it is a valid public key, return it. Otherwise, raise error.

        :return: ssh_key_value of string type
        """
        # read the original value passed by the command
        ssh_key_value = self.raw_param.get("ssh_key_value")

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return ssh_key_value

    def get_initial_service_mesh_profile(self) -> ServiceMeshProfile:
        """ Obtain the initial service mesh profile from parameters.
        This function is used only when setting up a new AKS cluster.

        :return: initial service mesh profile
        """

        # returns a service mesh profile only if '--enable-azure-service-mesh' is applied
        enable_asm = self.raw_param.get("enable_azure_service_mesh", False)
        revision = self.raw_param.get("revision", None)
        revisions = None
        if revision is not None:
            revisions = [revision]
        if enable_asm:
            return self.models.ServiceMeshProfile(  # pylint: disable=no-member
                mode=CONST_AZURE_SERVICE_MESH_MODE_ISTIO,
                istio=self.models.IstioServiceMesh(
                    revisions=revisions
                ),  # pylint: disable=no-member
            )

        return None

    def _handle_upgrade_asm(self, new_profile: ServiceMeshProfile) -> Tuple[ServiceMeshProfile, bool]:
        mesh_upgrade_command = self.raw_param.get("mesh_upgrade_command", None)
        supress_confirmation = self.raw_param.get("yes", False)
        updated = False

        # deal with mesh upgrade commands
        if mesh_upgrade_command is not None:
            if new_profile is None or new_profile.mode == CONST_AZURE_SERVICE_MESH_MODE_DISABLED:
                raise ArgumentUsageError(
                    "Istio has not been enabled for this cluster, please refer to https://aka.ms/asm-aks-addon-docs "
                    "for more details on enabling Azure Service Mesh."
                )
            requested_revision = self.raw_param.get("revision", None)
            if mesh_upgrade_command in (
                CONST_AZURE_SERVICE_MESH_UPGRADE_COMMAND_COMPLETE,
                CONST_AZURE_SERVICE_MESH_UPGRADE_COMMAND_ROLLBACK,
            ):
                if len(new_profile.istio.revisions) < 2:
                    raise ArgumentUsageError('Azure Service Mesh upgrade is not in progress.')

                sorted_revisons = self._sort_revisions(new_profile.istio.revisions)
                if mesh_upgrade_command == CONST_AZURE_SERVICE_MESH_UPGRADE_COMMAND_COMPLETE:
                    revision_to_remove = sorted_revisons[0]
                    revision_to_keep = sorted_revisons[-1]
                else:
                    revision_to_remove = sorted_revisons[-1]
                    revision_to_keep = sorted_revisons[0]
                msg = (
                    f"This operation will remove Istio control plane for revision {revision_to_remove}. "
                    f"Please ensure all data plane workloads have been rolled over to revision {revision_to_keep} "
                    "so that they are still part of the mesh.\nAre you sure you want to proceed?"
                )
                if not supress_confirmation and not prompt_y_n(msg, default="n"):
                    raise DecoratorEarlyExitException()
                new_profile.istio.revisions.remove(revision_to_remove)
                updated = True
            elif (
                mesh_upgrade_command == CONST_AZURE_SERVICE_MESH_UPGRADE_COMMAND_START and
                requested_revision is not None
            ):
                if new_profile.istio.revisions is None:
                    new_profile.istio.revisions = []
                new_profile.istio.revisions.append(requested_revision)
                updated = True

        return new_profile, updated

    def _handle_pluginca_asm(self, new_profile: ServiceMeshProfile) -> Tuple[ServiceMeshProfile, bool]:
        updated = False
        enable_asm = self.raw_param.get("enable_azure_service_mesh", False)

        # deal with plugin ca
        key_vault_id = self.raw_param.get("key_vault_id", None)
        ca_cert_object_name = self.raw_param.get("ca_cert_object_name", None)
        ca_key_object_name = self.raw_param.get("ca_key_object_name", None)
        root_cert_object_name = self.raw_param.get("root_cert_object_name", None)
        cert_chain_object_name = self.raw_param.get("cert_chain_object_name", None)

        if any([key_vault_id, ca_cert_object_name, ca_key_object_name, root_cert_object_name, cert_chain_object_name]):
            if key_vault_id is None:
                raise InvalidArgumentValueError(
                    '--key-vault-id is required to use Azure Service Mesh plugin CA feature.'
                )
            if ca_cert_object_name is None:
                raise InvalidArgumentValueError(
                    '--ca-cert-object-name is required to use Azure Service Mesh plugin CA feature.'
                )
            if ca_key_object_name is None:
                raise InvalidArgumentValueError(
                    '--ca-key-object-name is required to use Azure Service Mesh plugin CA feature.'
                )
            if root_cert_object_name is None:
                raise InvalidArgumentValueError(
                    '--root-cert-object-name is required to use Azure Service Mesh plugin CA feature.'
                )
            if cert_chain_object_name is None:
                raise InvalidArgumentValueError(
                    '--cert-chain-object-name is required to use Azure Service Mesh plugin CA feature.'
                )

        if key_vault_id is not None and (
                not is_valid_resource_id(key_vault_id) or "providers/Microsoft.KeyVault/vaults" not in key_vault_id):
            raise InvalidArgumentValueError(
                key_vault_id + " is not a valid Azure Keyvault resource ID."
            )

        if enable_asm and all(
            [
                key_vault_id,
                ca_cert_object_name,
                ca_key_object_name,
                root_cert_object_name,
                cert_chain_object_name,
            ]
        ):
            if new_profile.istio.certificate_authority is None:
                new_profile.istio.certificate_authority = (
                    self.models.IstioCertificateAuthority()  # pylint: disable=no-member
                )
            if new_profile.istio.certificate_authority.plugin is None:
                new_profile.istio.certificate_authority.plugin = (
                    self.models.IstioPluginCertificateAuthority()  # pylint: disable=no-member
                )
            new_profile.mode = CONST_AZURE_SERVICE_MESH_MODE_ISTIO
            new_profile.istio.certificate_authority.plugin.key_vault_id = key_vault_id
            new_profile.istio.certificate_authority.plugin.cert_object_name = ca_cert_object_name
            new_profile.istio.certificate_authority.plugin.key_object_name = ca_key_object_name
            new_profile.istio.certificate_authority.plugin.root_cert_object_name = root_cert_object_name
            new_profile.istio.certificate_authority.plugin.cert_chain_object_name = cert_chain_object_name
            updated = True

        return new_profile, updated

    def _handle_egress_gateways_asm(self, new_profile: ServiceMeshProfile) -> Tuple[ServiceMeshProfile, bool]:
        updated = False
        enable_egress_gateway = self.raw_param.get("enable_egress_gateway", False)
        disable_egress_gateway = self.raw_param.get("disable_egress_gateway", False)
        istio_egressgateway_name = self.raw_param.get("istio_egressgateway_name", None)
        istio_egressgateway_namespace = self.raw_param.get(
            "istio_egressgateway_namespace",
            CONST_AZURE_SERVICE_MESH_DEFAULT_EGRESS_NAMESPACE
        )
        gateway_configuration_name = self.raw_param.get("gateway_configuration_name", None)

        # disallow disable egress gateway on a cluser with no asm enabled
        if disable_egress_gateway:
            if new_profile is None or new_profile.mode == CONST_AZURE_SERVICE_MESH_MODE_DISABLED:
                raise ArgumentUsageError(
                    "Istio has not been enabled for this cluster, please refer to https://aka.ms/asm-aks-addon-docs "
                    "for more details on enabling Azure Service Mesh."
                )

        # deal with egress gateways
        if enable_egress_gateway and disable_egress_gateway:
            raise MutuallyExclusiveArgumentError(
                "Cannot both enable and disable azure service mesh egress gateway at the same time.",
            )

        if enable_egress_gateway or disable_egress_gateway:
            # if a gateway is enabled, enable the mesh
            if enable_egress_gateway:

                new_profile.mode = CONST_AZURE_SERVICE_MESH_MODE_ISTIO
                if new_profile.istio is None:
                    new_profile.istio = self.models.IstioServiceMesh()  # pylint: disable=no-member
                updated = True

                # Gateway configuration name is required for Istio egress gateway enablement
                if not gateway_configuration_name:
                    raise RequiredArgumentMissingError("--gateway-configuration-name is required.")

            if not istio_egressgateway_name:
                raise RequiredArgumentMissingError("--istio-egressgateway-name is required.")

            # ensure necessary fields
            if new_profile.istio.components is None:
                new_profile.istio.components = self.models.IstioComponents()  # pylint: disable=no-member
                updated = True
            if new_profile.istio.components.egress_gateways is None:
                new_profile.istio.components.egress_gateways = []
                updated = True

            # make update if the egress gateway already exists
            egress_gateway_exists = False
            for egress in new_profile.istio.components.egress_gateways:
                if egress.name == istio_egressgateway_name and egress.namespace == istio_egressgateway_namespace:
                    if not egress.enabled and disable_egress_gateway:
                        raise ArgumentUsageError(
                            f'Egress gateway {istio_egressgateway_name} '
                            f'in namespace {istio_egressgateway_namespace} is already disabled.'
                        )
                    if egress.enabled and enable_egress_gateway:
                        if egress.gateway_configuration_name == gateway_configuration_name:
                            raise ArgumentUsageError(
                                f'Egress gateway {istio_egressgateway_name} '
                                f'in namespace {istio_egressgateway_namespace} is already enabled '
                                f'with gateway configuration name {gateway_configuration_name}.'
                            )
                    egress.enabled = enable_egress_gateway
                    # only update gateway configuration name for enabled egress gateways
                    if enable_egress_gateway:
                        egress.gateway_configuration_name = gateway_configuration_name
                    egress_gateway_exists = True
                    updated = True
                    break

            # egress gateway doesn't exist, append
            if not egress_gateway_exists:
                if enable_egress_gateway:
                    new_profile.istio.components.egress_gateways.append(
                        self.models.IstioEgressGateway(  # pylint: disable=no-member
                            enabled=enable_egress_gateway,
                            name=istio_egressgateway_name,
                            namespace=istio_egressgateway_namespace,
                            gateway_configuration_name=gateway_configuration_name,
                        )
                    )
                elif disable_egress_gateway:
                    raise ArgumentUsageError(
                        f'Egress gateway {istio_egressgateway_name} '
                        f'in namespace {istio_egressgateway_namespace} does not exist, cannot disable.'
                    )

                updated = True

        return new_profile, updated

    def _handle_ingress_gateways_asm(self, new_profile: ServiceMeshProfile) -> Tuple[ServiceMeshProfile, bool]:
        updated = False
        enable_ingress_gateway = self.raw_param.get("enable_ingress_gateway", False)
        disable_ingress_gateway = self.raw_param.get("disable_ingress_gateway", False)
        ingress_gateway_type = self.raw_param.get("ingress_gateway_type", None)

        # disallow disable ingress gateway on a cluser with no asm enabled
        if disable_ingress_gateway:
            if new_profile is None or new_profile.mode == CONST_AZURE_SERVICE_MESH_MODE_DISABLED:
                raise ArgumentUsageError(
                    "Istio has not been enabled for this cluster, please refer to https://aka.ms/asm-aks-addon-docs "
                    "for more details on enabling Azure Service Mesh."
                )

        if enable_ingress_gateway and disable_ingress_gateway:
            raise MutuallyExclusiveArgumentError(
                "Cannot both enable and disable azure service mesh ingress gateway at the same time.",
            )

        # deal with ingress gateways
        if enable_ingress_gateway or disable_ingress_gateway:
            # if an ingress gateway is enabled, enable the mesh
            if enable_ingress_gateway:
                new_profile.mode = CONST_AZURE_SERVICE_MESH_MODE_ISTIO
                if new_profile.istio is None:
                    new_profile.istio = self.models.IstioServiceMesh()  # pylint: disable=no-member
                updated = True

            if not ingress_gateway_type:
                raise RequiredArgumentMissingError("--ingress-gateway-type is required.")

            # ensure necessary fields
            if new_profile.istio.components is None:
                new_profile.istio.components = self.models.IstioComponents()  # pylint: disable=no-member
                updated = True
            if new_profile.istio.components.ingress_gateways is None:
                new_profile.istio.components.ingress_gateways = []
                updated = True

            # make update if the ingress gateway already exist
            ingress_gateway_exists = False
            for ingress in new_profile.istio.components.ingress_gateways:
                if ingress.mode == ingress_gateway_type:
                    ingress.enabled = enable_ingress_gateway
                    ingress_gateway_exists = True
                    updated = True
                    break

            # ingress gateway not exist, append
            if not ingress_gateway_exists:
                new_profile.istio.components.ingress_gateways.append(
                    self.models.IstioIngressGateway(  # pylint: disable=no-member
                        mode=ingress_gateway_type,
                        enabled=enable_ingress_gateway,
                    )
                )
                updated = True

        return new_profile, updated

    def _handle_enable_disable_asm(self, new_profile: ServiceMeshProfile) -> Tuple[ServiceMeshProfile, bool]:
        updated = False
        # enable/disable
        enable_asm = self.raw_param.get("enable_azure_service_mesh", False)
        disable_asm = self.raw_param.get("disable_azure_service_mesh", False)
        mesh_upgrade_command = self.raw_param.get("mesh_upgrade_command", None)

        if enable_asm and disable_asm:
            raise MutuallyExclusiveArgumentError(
                "Cannot both enable and disable azure service mesh at the same time.",
            )

        if disable_asm:
            if new_profile is None or new_profile.mode == CONST_AZURE_SERVICE_MESH_MODE_DISABLED:
                raise ArgumentUsageError(
                    "Istio has not been enabled for this cluster, please refer to https://aka.ms/asm-aks-addon-docs "
                    "for more details on enabling Azure Service Mesh."
                )
            new_profile.mode = CONST_AZURE_SERVICE_MESH_MODE_DISABLED
            updated = True
        elif enable_asm:
            if new_profile is not None and new_profile.mode == CONST_AZURE_SERVICE_MESH_MODE_ISTIO:
                raise ArgumentUsageError(
                    "Istio has already been enabled for this cluster, please refer to "
                    "https://aka.ms/asm-aks-upgrade-docs for more details on updating the mesh profile."
                )
            requested_revision = self.raw_param.get("revision", None)
            new_profile.mode = CONST_AZURE_SERVICE_MESH_MODE_ISTIO
            if new_profile.istio is None:
                new_profile.istio = self.models.IstioServiceMesh()  # pylint: disable=no-member
            if mesh_upgrade_command is None and requested_revision is not None:
                new_profile.istio.revisions = [requested_revision]
            updated = True

        return new_profile, updated

    def _handle_istio_cni_asm(self, new_profile: ServiceMeshProfile) -> Tuple[ServiceMeshProfile, bool]:
        """Handle enable/disable Istio CNI proxy redirection mechanism."""
        updated = False
        enable_istio_cni = self.raw_param.get("enable_istio_cni", False)
        disable_istio_cni = self.raw_param.get("disable_istio_cni", False)

        if enable_istio_cni and disable_istio_cni:
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-istio-cni and "
                "--disable-istio-cni at the same time."
            )

        # Check if service mesh is enabled before allowing CNI changes
        if enable_istio_cni or disable_istio_cni:
            if new_profile is None or new_profile.mode == CONST_AZURE_SERVICE_MESH_MODE_DISABLED:
                raise ArgumentUsageError(
                    "Istio has not been enabled for this cluster, please refer to https://aka.ms/asm-aks-addon-docs "
                    "for more details on enabling Azure Service Mesh."
                )

            # Ensure istio profile exists
            if new_profile.istio is None:
                new_profile.istio = self.models.IstioServiceMesh()  # pylint: disable=no-member

            # Ensure components exist
            if new_profile.istio.components is None:
                new_profile.istio.components = self.models.IstioComponents()  # pylint: disable=no-member

            if enable_istio_cni:
                new_profile.istio.components.proxy_redirection_mechanism = \
                    CONST_AZURE_SERVICE_MESH_PROXY_REDIRECTION_CNI_CHAINING
                updated = True
            elif disable_istio_cni:
                new_profile.istio.components.proxy_redirection_mechanism = \
                    CONST_AZURE_SERVICE_MESH_PROXY_REDIRECTION_INIT_CONTAINERS
                updated = True

        return new_profile, updated

    # pylint: disable=too-many-branches,too-many-locals,too-many-statements
    def update_azure_service_mesh_profile(self) -> ServiceMeshProfile:
        """ Update azure service mesh profile.

        This function clone the existing service mesh profile, then apply user supplied changes
        like enable or disable mesh, enable or disable internal or external ingress gateway
        then return the updated service mesh profile.

        It does not overwrite the service mesh profile attribute of the managed cluster.

        :return: updated service mesh profile
        """
        updated = False
        new_profile = (
            self.models.ServiceMeshProfile(mode=CONST_AZURE_SERVICE_MESH_MODE_DISABLED)  # pylint: disable=no-member
            if self.mc.service_mesh_profile is None
            else copy.deepcopy(self.mc.service_mesh_profile)
        )

        new_profile, updated_enable_disable_asm = self._handle_enable_disable_asm(new_profile)
        updated |= updated_enable_disable_asm

        new_profile, updated_ingress_gateways_asm = self._handle_ingress_gateways_asm(new_profile)
        updated |= updated_ingress_gateways_asm

        new_profile, updated_egress_gateways_asm = self._handle_egress_gateways_asm(new_profile)
        updated |= updated_egress_gateways_asm

        new_profile, updated_pluginca_asm = self._handle_pluginca_asm(new_profile)
        updated |= updated_pluginca_asm

        new_profile, updated_upgrade_asm = self._handle_upgrade_asm(new_profile)
        updated |= updated_upgrade_asm

        new_profile, updated_istio_cni = self._handle_istio_cni_asm(new_profile)
        updated |= updated_istio_cni

        if updated:
            return new_profile
        return self.mc.service_mesh_profile

    def _sort_revisions(self, revisions):
        def _convert_revision_to_semver(rev):
            sr = rev.replace("asm-", "")
            sv = sr.replace("-", ".", 1)
            # Add a custom patch version of 0
            sv += ".0"
            return semver.VersionInfo.parse(sv)

        sorted_revisions = sorted(revisions, key=_convert_revision_to_semver)
        return sorted_revisions

    def _get_k8s_support_plan(self) -> KubernetesSupportPlan:
        support_plan = self.raw_param.get("k8s_support_plan")
        return support_plan

    def get_tier(self) -> str:
        """Obtain the value of tier.

        Note: Could be removed after updating the dependency on core cli to 2.47.0.

        :return: str
        """
        tier = self.raw_param.get("tier")
        if not tier:
            return ""

        return tier.lower()

    def get_k8s_support_plan(self) -> Union[str, None]:
        """Obtain the value of kubernetes_support_plan.

        :return: string or None
        """
        # take input
        support_plan = self.raw_param.get("k8s_support_plan")
        if support_plan is None:
            # user didn't update this property, load from existing ManagedCluster
            if self.mc and hasattr(self.mc, "support_plan") and self.mc.support_plan is not None:
                support_plan = self.mc.support_plan

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return support_plan

    def get_nodepool_taints(self) -> Union[List[str], None]:
        """Obtain the value of nodepool_labels.

        :return: dictionary or None
        """
        return self.agentpool_context.get_node_taints()

    def get_nodepool_initialization_taints(self) -> Union[List[str], None]:
        """Obtain the value of nodepool_initialization_taints.

        :return: dictionary or None
        """
        return self.agentpool_context.get_node_initialization_taints()

    def get_keyvault_id(self) -> str:
        """Obtain the value of keyvault_id.

        :return: str
        """
        return self.raw_param.get("keyvault_id")

    def get_enable_kv(self) -> bool:
        """Obtain the value of enable_kv.

        :return: bool
        """
        return self.raw_param.get("enable_kv")

    def get_attach_zones(self) -> bool:
        """Obtain the value of attach_zones.

        :return: bool
        """
        return self.raw_param.get("attach_zones")

    def get_enable_application_load_balancer(self) -> bool:
        """Obtain the value of enable_application_load_balancer.

        :return: bool
        """
        return self.raw_param.get("enable_application_load_balancer")

    def get_disable_application_load_balancer(self) -> bool:
        """Obtain the value of disable_application_load_balancer.

        :return: bool
        """
        return self.raw_param.get("disable_application_load_balancer")

    def get_enable_app_routing(self) -> bool:
        """Obtain the value of enable_app_routing.

        :return: bool
        """
        return self.raw_param.get("enable_app_routing")

    def get_dns_zone_resource_ids_from_input(self) -> Union[List[str], None]:
        """Obtain the value of dns_zone_resource_ids.

        :return: list of str or None
        """
        dns_zone_resource_ids_input = self.raw_param.get("dns_zone_resource_ids")
        dns_zone_resource_ids = []

        if dns_zone_resource_ids_input:
            for dns_zone in dns_zone_resource_ids_input.split(","):
                dns_zone = dns_zone.strip()
                if dns_zone and is_valid_resource_id(dns_zone):
                    dns_zone_resource_ids.append(dns_zone)
                else:
                    raise CLIError(dns_zone, " is not a valid Azure DNS Zone resource ID.")

        return dns_zone_resource_ids

    def get_add_dns_zone(self) -> bool:
        """Obtain the value of add_dns_zone.

        :return: bool
        """
        return self.raw_param.get("add_dns_zone")

    def get_delete_dns_zone(self) -> bool:
        """Obtain the value of delete_dns_zone.

        :return: bool
        """
        return self.raw_param.get("delete_dns_zone")

    def get_update_dns_zone(self) -> bool:
        """Obtain the value of update_dns_zone.

        :return: bool
        """
        return self.raw_param.get("update_dns_zone")

    def get_app_routing_default_nginx_controller(self) -> str:
        """Obtain the value of app_routing_default_nginx_controller.

        :return: str
        """
        return self.raw_param.get("app_routing_default_nginx_controller")

    def get_enable_default_domain(self) -> bool:
        """Obtain the value of enable_default_domain.

        :return: bool
        """
        return self.raw_param.get("enable_default_domain")

    def get_disable_default_domain(self) -> bool:
        """Obtain the value of disable_default_domain.

        :return: bool
        """
        return self.raw_param.get("disable_default_domain")

    def get_nginx(self):
        """Obtain the value of nginx, written to the update decorator context by _aks_approuting_update

        :return: string
        """
        return self.raw_param.get("nginx")

    def get_node_provisioning_mode(self) -> Union[str, None]:
        """Obtain the value of node_provisioning_mode.
        """
        return self.raw_param.get("node_provisioning_mode")

    def get_node_disruption_policy(self) -> Union[str, None]:
        """Obtain the value of node_disruption_policy.
        """
        return self.raw_param.get("node_disruption_policy")

    def get_node_provisioning_default_pools(self) -> Union[str, None]:
        """Obtain the value of node_provisioning_default_pools.
        """
        return self.raw_param.get("node_provisioning_default_pools")

    def get_ai_toolchain_operator(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of enable_ai_toolchain_operator.

        When enabled, if both enable_ai_toolchain_operator and
        disable_ai_toolchain_operator are specified, raise
        a MutuallyExclusiveArgumentError.

        :return: bool
        """
        enable_ai_toolchain_operator = self.raw_param.get("enable_ai_toolchain_operator")
        # This parameter does not need dynamic completion.
        if enable_validation:
            if enable_ai_toolchain_operator and self.get_disable_ai_toolchain_operator():
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-ai-toolchain-operator and "
                    "--disable-ai-toolchain-operator at the same time. "
                )

        return enable_ai_toolchain_operator

    def get_disable_ai_toolchain_operator(self) -> bool:
        """Obtain the value of disable_ai_toolchain_operator.

        :return: bool
        """
        # Note: No need to check for mutually exclusive parameter with enable-ai-toolchain-operator here
        # because it's already checked in get_ai_toolchain_operator
        return self.raw_param.get("disable_ai_toolchain_operator")

    def get_ssh_access(self) -> Union[str, None]:
        """Obtain the value of ssh_access.
        """
        return self.raw_param.get("ssh_access")

    def get_bootstrap_artifact_source(self) -> Union[str, None]:
        """Obtain the value of bootstrap_artifact_source.
        """
        return self.raw_param.get("bootstrap_artifact_source")

    def get_bootstrap_container_registry_resource_id(self) -> Union[str, None]:
        """Obtain the value of bootstrap_container_registry_resource_id.
        """
        return self.raw_param.get("bootstrap_container_registry_resource_id")

    def _get_enable_static_egress_gateway(self, enable_validation: bool = False) -> bool:
        """Internal function to obtain the value of enable_static_egress_gateway.
        When enabled, if both enable_static_egress_gateway and disable_static_egress_gateway are
        specified, raise a MutuallyExclusiveArgumentError.

        :return: bool
        """
        enable_static_egress_gateway = self.raw_param.get("enable_static_egress_gateway")
        # This parameter does not need dynamic completion.
        if enable_validation:
            if enable_static_egress_gateway and self.get_disable_static_egress_gateway():
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-static-egress-gateway and "
                    "--disable-static-egress-gateway at the same time. "
                )

        return enable_static_egress_gateway

    def get_enable_static_egress_gateway(self) -> bool:
        """Obtain the value of enable_static_egress_gateway.

        :return: bool
        """
        return self._get_enable_static_egress_gateway(enable_validation=True)

    def get_disable_static_egress_gateway(self) -> bool:
        """Obtain the value of disable_static_egress_gateway.

        :return: bool
        """
        # Note: No need to check for mutually exclusive parameter with enable-static-egress-gateway here
        # because it's already checked in get_enable_static_egress_gateway
        return self.raw_param.get("disable_static_egress_gateway")

    def get_enable_imds_restriction(self) -> bool:
        """Obtain the value of enable_imds_restriction.

        :return: bool
        """
        enable_imds_restriction = self.raw_param.get("enable_imds_restriction")
        if enable_imds_restriction and self.get_disable_imds_restriction():
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-imds-restriction and --disable-imds-restriction at the same time."
            )
        return enable_imds_restriction

    def get_disable_imds_restriction(self) -> bool:
        """Obtain the value of disable_imds_restriction.

        :return: bool
        """
        return self.raw_param.get("disable_imds_restriction")

    def get_migrate_vmas_to_vms(self) -> bool:
        """Obtain the value of migrate_vmas_to_vms.

        :return: bool
        """
        return self.raw_param.get("migrate_vmas_to_vms")

    def get_disable_http_proxy(self) -> bool:
        """Obtain the value of disable_http_proxy.

        :return: bool
        """
        # read the original value passed by the command
        disable_http_proxy = self.raw_param.get("disable_http_proxy")

        return disable_http_proxy

    def get_enable_http_proxy(self) -> bool:
        """Obtain the value of enable_http_proxy.

        :return: bool
        """
        # read the original value passed by the command
        enable_http_proxy = self.raw_param.get("enable_http_proxy")

        return enable_http_proxy

    def get_enable_upstream_kubescheduler_user_configuration(self) -> bool:
        """Obtain the value of enable_upstream_kubescheduler_user_configuration.

        :return: bool
        """
        return self.raw_param.get("enable_upstream_kubescheduler_user_configuration")

    def get_disable_upstream_kubescheduler_user_configuration(self) -> bool:
        """Obtain the value of disable_upstream_kubescheduler_user_configuration.

        :return: bool
        """
        disable_upstream_kubescheduler_user_configuration = self.raw_param.get(
            "disable_upstream_kubescheduler_user_configuration"
        )
        if (
            disable_upstream_kubescheduler_user_configuration and
            self.get_enable_upstream_kubescheduler_user_configuration()
        ):
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-upstream-kubescheduler-user-configuration and "
                "--disable-upstream-kubescheduler-user-configuration at the same time."
            )
        return disable_upstream_kubescheduler_user_configuration

    def get_enable_gateway_api(self) -> bool:
        """Obtain the value of enable_gateway_api.

        :return: bool
        """
        return self.raw_param.get("enable_gateway_api", False)

    def get_disable_gateway_api(self) -> bool:
        """Obtain the value of disable_gateway_api.

        :return: bool
        """
        return self.raw_param.get("disable_gateway_api", False)

    def get_enable_app_routing_istio(self) -> bool:
        """Obtain the value of enable_app_routing_istio.

        :return: bool
        """
        return self.raw_param.get("enable_app_routing_istio", False)

    def get_disable_app_routing_istio(self) -> bool:
        """Obtain the value of disable_app_routing_istio.

        :return: bool
        """
        return self.raw_param.get("disable_app_routing_istio", False)

    def validate_automatic_create_options(self) -> None:
        """Reject options that require an initial pool before assigning roles or provisioning monitoring."""
        if self.get_vnet_subnet_id():
            raise InvalidArgumentValueError(
                "--vnet-subnet-id is not supported with --sku automatic. For a custom VNet, use "
                "--system-node-subnet-id, --node-subnet-id and --apiserver-subnet-id together."
            )

        if self.raw_param.get("enable_azure_managed_lustre"):
            raise InvalidArgumentValueError(
                "Azure Managed Lustre requires an initial node pool. Create the Automatic cluster "
                "first, add a supported user node pool, then run 'az aks update --enable-azure-managed-lustre'."
            )

        storage = self.raw_param.get("enable_azure_container_storage")
        if storage and self.raw_param.get("container_storage_version") == CONST_ACSTOR_VERSION_V1:
            from azext_aks_preview.azurecontainerstorage._helpers import is_distributed_accelerator_requested

            if not is_distributed_accelerator_requested(storage):
                raise InvalidArgumentValueError(
                    "Azure Container Storage v1 requires an initial node pool. Create the Automatic cluster "
                    "first, add a supported user node pool, then enable storage with 'az aks update'."
                )

        for option in ("enable_fips_image", "enable_encryption_at_host"):
            if self.raw_param.get(option):
                logger.warning("--%s is ignored because --sku automatic does not create an initial node pool.",
                               option.replace("_", "-"))

    def get_enable_hosted_system(self) -> bool:
        """Obtain the value of enable_hosted_system.

        :return: bool
        """
        if self.decorator_mode not in (DecoratorMode.CREATE, DecoratorMode.UPDATE):
            return False
        explicit = bool(self.raw_param.get("enable_hosted_system"))
        # on update the conversion must be requested explicitly; subnets never imply it
        implicit = self.decorator_mode == DecoratorMode.CREATE and all(
            [
                self.raw_param.get("system_node_subnet_id"),
                self.raw_param.get("node_subnet_id"),
                self.raw_param.get("apiserver_subnet_id"),
            ]
        )
        if (explicit or implicit) and self.get_sku_name() != CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC:
            raise RequiredArgumentMissingError(self._hosted_system_sku_error_message())
        return explicit or implicit

    def get_system_node_subnet_id(self) -> Union[str, None]:
        """Obtain the value of system_node_subnet_id.

        Cross-validates the BYO VNet subnet flags for the current decorator mode.

        :return: str or None
        """
        system_node_subnet_id = self.raw_param.get("system_node_subnet_id")
        self.validate_byo_hobo_subnet_trio()
        return system_node_subnet_id

    def get_node_subnet_id(self) -> Union[str, None]:
        """Obtain the value of node_subnet_id.

        :return: str or None
        """
        node_subnet_id = self.raw_param.get("node_subnet_id")
        self.validate_byo_hobo_subnet_trio()
        return node_subnet_id

    def has_byo_hobo_subnets(self) -> bool:
        """Return True when at least one of the BYO HOBO node subnet flags is set.

        The apiserver subnet flag is intentionally excluded here: it is a general
        VNet-integration flag (not HOBO-specific) and including it would mis-classify
        non-HOBO apiserver-vnet-integration clusters as BYO HOBO.
        """
        return bool(
            self.raw_param.get("system_node_subnet_id") or
            self.raw_param.get("node_subnet_id")
        )

    def has_existing_byo_hobo_subnets(self) -> bool:
        """Return True when an update target already has BYO HOBO node subnets."""
        hosted_system_profile = getattr(self.mc, "hosted_system_profile", None) if self.mc else None
        return bool(
            self.decorator_mode == DecoratorMode.UPDATE and
            hosted_system_profile and
            (
                getattr(hosted_system_profile, "system_node_subnet_id", None) or
                getattr(hosted_system_profile, "node_subnet_id", None)
            )
        )

    def has_byo_hobo_subnets_configured(self) -> bool:
        """Return True for BYO HOBO subnets set in this request or already on the cluster."""
        return self.has_byo_hobo_subnets() or self.has_existing_byo_hobo_subnets()

    def _hosted_system_sku_error_message(self) -> str:
        """Build the SKU requirement message for hosted-system flags, per decorator mode."""
        if self.decorator_mode == DecoratorMode.UPDATE:
            return (
                '"--enable-hosted-system" is only supported on clusters with the Automatic SKU.'
            )
        return '"--enable-hosted-system" requires "--sku automatic".'

    def validate_byo_hobo_subnet_trio(self) -> None:
        """Cross-validate the BYO VNet HOBO subnet flags.

        On create, setting either --system-node-subnet-id or --node-subnet-id requires the
        full trio (both of those plus --apiserver-subnet-id), and a complete trio implies
        hosted-system enablement. On update the conversion is requested explicitly with
        --enable-hosted-system, so the subnets only shape the networking it lands on:
        --node-subnet-id requires --system-node-subnet-id and --apiserver-subnet-id stays
        optional. Either way the cluster must use the Automatic SKU.
        """
        system_node_subnet_id = self.raw_param.get("system_node_subnet_id")
        node_subnet_id = self.raw_param.get("node_subnet_id")
        apiserver_subnet_id = self.raw_param.get("apiserver_subnet_id")
        enable_hosted_system = bool(self.raw_param.get("enable_hosted_system"))

        if enable_hosted_system and self.get_sku_name() != CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC:
            raise RequiredArgumentMissingError(self._hosted_system_sku_error_message())

        if self.decorator_mode == DecoratorMode.UPDATE:
            if not self.has_byo_hobo_subnets():
                return
            if node_subnet_id and not system_node_subnet_id:
                raise RequiredArgumentMissingError(
                    '"--node-subnet-id" requires "--system-node-subnet-id".'
                )
            if not enable_hosted_system:
                raise RequiredArgumentMissingError(
                    'Using "--system-node-subnet-id" and "--node-subnet-id" require "--enable-hosted-system".'
                )
            return

        if self.has_byo_hobo_subnets():
            missing = []
            if not system_node_subnet_id:
                missing.append("--system-node-subnet-id")
            if not node_subnet_id:
                missing.append("--node-subnet-id")
            if not apiserver_subnet_id:
                missing.append("--apiserver-subnet-id")
            if missing:
                raise RequiredArgumentMissingError(
                    "BYO VNet for hosted-system clusters requires all of "
                    "--system-node-subnet-id, --node-subnet-id, and "
                    "--apiserver-subnet-id to be provided together. "
                    f"Missing: {', '.join(missing)}."
                )
            if self.get_sku_name() != CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC:
                raise RequiredArgumentMissingError(
                    '"--system-node-subnet-id" and "--node-subnet-id" require "--sku automatic".'
                )

    def get_control_plane_scaling_size(self) -> Union[str, None]:
        """Obtain the value of control_plane_scaling_size.

        :return: str or None
        """
        return self.raw_param.get("control_plane_scaling_size")

    def get_enable_continuous_control_plane_and_addon_monitor(self) -> bool:
        """Obtain the value of enable_continuous_control_plane_and_addon_monitor.

        :return: bool
        """
        return self.raw_param.get("enable_continuous_control_plane_and_addon_monitor")

    def get_enable_on_demand_monitor(self) -> bool:
        """Obtain the value of enable_on_demand_monitor.

        :return: bool
        """
        return self.raw_param.get("enable_on_demand_monitor")

    def get_disable_on_demand_monitor(self) -> bool:
        """Obtain the value of disable_on_demand_monitor.

        :return: bool
        """
        return self.raw_param.get("disable_on_demand_monitor")

    def get_disable_continuous_control_plane_and_addon_monitor(self) -> bool:
        """Obtain the value of disable_continuous_control_plane_and_addon_monitor.

        :return: bool
        """
        return self.raw_param.get("disable_continuous_control_plane_and_addon_monitor")


# pylint: disable=too-many-public-methods
class AKSPreviewManagedClusterCreateDecorator(AKSManagedClusterCreateDecorator):
    def __init__(
        self, cmd: AzCliCommand, client: ContainerServiceClient, raw_parameters: Dict, resource_type: ResourceType
    ):
        self.__raw_parameters = raw_parameters
        super().__init__(cmd, client, raw_parameters, resource_type)

    def init_models(self) -> None:
        """Initialize an AKSPreviewManagedClusterModels object to store the models.

        :return: None
        """
        self.models = AKSPreviewManagedClusterModels(self.cmd, self.resource_type)

    def init_context(self) -> None:
        """Initialize an AKSPreviewManagedClusterContext object to store the context in the process of assemble the
        ManagedCluster object.

        :return: None
        """
        self.context = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(self.__raw_parameters),
            self.models,
            DecoratorMode.CREATE,
        )

    def init_agentpool_decorator_context(self) -> None:
        """Initialize an AKSPreviewAgentPoolAddDecorator object to assemble the AgentPool profile.

        :return: None
        """
        self.agentpool_decorator = AKSPreviewAgentPoolAddDecorator(
            self.cmd, self.client, self.__raw_parameters, self.resource_type, self.agentpool_decorator_mode
        )
        self.agentpool_context = self.agentpool_decorator.context
        self.context.attach_agentpool_context(self.agentpool_context)

    def set_up_agentpool_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up agent pool profiles for the ManagedCluster object.

        Note: Overwritten to call construct_agentpool_profile_preview of AKSPreviewAgentPoolAddDecorator.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        if self.context.get_sku_name() == CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC:
            self.context.validate_automatic_create_options()
            return mc

        agentpool_profile = self.agentpool_decorator.construct_agentpool_profile_preview()
        mc.agent_pool_profiles = [agentpool_profile]
        return mc

    def set_up_linux_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Skip VM SSH configuration for the Automatic SKU.

        Automatic clusters use a fully managed system node pool that rejects any SSH
        key configuration, so we never attach a linux profile for them.
        """
        self._ensure_mc(mc)

        if (self.context.get_sku_name() or "").lower() == CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC:
            return mc

        return super().set_up_linux_profile(mc)

    def set_up_network_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up network profile for the ManagedCluster object.

        Note: Inherited and extended in aks-preview to set ipv6 configs and
        network plugin mode.

        :return: the ManagedCluster object
        """
        mc = super().set_up_network_profile(mc)
        network_profile = mc.network_profile

        # network_plugin is typically defaulted to kubenet. AKS-RP is moving
        # away from specifying this default in the API and making it based
        # on the k8s version being used. The CLI should not be responsible
        # for setting default values and should pass properties as empty
        # unless specified by the user.
        if (
            network_profile.network_plugin is not None and
            self.context.raw_param.get("network_plugin") is None
        ):
            network_profile.network_plugin = None

        # set up pod_cidrs, service_cidrs and ip_families
        (
            pod_cidrs,
            service_cidrs,
            ip_families
        ) = self.context.get_pod_cidrs_and_service_cidrs_and_ip_families()
        network_profile.pod_cidrs = pod_cidrs
        network_profile.service_cidrs = service_cidrs
        network_profile.ip_families = ip_families

        # recreate the load balancer profile if load_balancer_managed_outbound_ipv6_count is not None
        if (
            self.context.get_load_balancer_managed_outbound_ipv6_count() is not None or
            self.context.get_load_balancer_backend_pool_type() is not None or
            self.context.get_cluster_service_load_balancer_health_probe_mode() is not None
        ):
            network_profile.load_balancer_profile = create_load_balancer_profile(
                self.context.get_load_balancer_managed_outbound_ip_count(),
                self.context.get_load_balancer_managed_outbound_ipv6_count(),
                self.context.get_load_balancer_outbound_ips(),
                self.context.get_load_balancer_outbound_ip_prefixes(),
                self.context.get_load_balancer_outbound_ports(),
                self.context.get_load_balancer_idle_timeout(),
                self.context.get_load_balancer_backend_pool_type(),
                self.context.get_cluster_service_load_balancer_health_probe_mode(),
                models=self.models.load_balancer_models,
            )

        if self.context.get_nat_gateway_managed_outbound_ip_count() is not None or \
           self.context.get_nat_gateway_managed_outbound_ipv6_count() is not None or \
           self.context.get_nat_gateway_outbound_ip_ids() is not None or \
           self.context.get_nat_gateway_outbound_ip_prefix_ids() is not None or \
           self.context.get_nat_gateway_sku() is not None:
            network_profile.nat_gateway_profile = create_nat_gateway_profile(
                self.context.get_nat_gateway_managed_outbound_ip_count(),
                self.context.get_nat_gateway_idle_timeout(),
                models=self.models.nat_gateway_models,
                managed_outbound_ipv6_count=self.context.get_nat_gateway_managed_outbound_ipv6_count(),
                outbound_ip_ids=self.context.get_nat_gateway_outbound_ip_ids(),
                outbound_ip_prefix_ids=self.context.get_nat_gateway_outbound_ip_prefix_ids(),
                nat_gateway_sku=self.context.get_nat_gateway_sku(),
            )

        network_profile.network_plugin_mode = self.context.get_network_plugin_mode()

        if self.context.get_enable_cilium_dataplane():
            # --network-dataplane was introduced with API v20230202preview to replace --enable-cilium-dataplane.
            # Keep both for backwards compatibility, but validate that the user sets only one of them.
            if self.context.get_network_dataplane() is not None:
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --enable-cilium-dataplane and "
                    "--network-dataplane at the same time"
                )
            network_profile.network_dataplane = CONST_NETWORK_DATAPLANE_CILIUM
        else:
            network_profile.network_dataplane = self.context.get_network_dataplane()

        acns = None
        (acns_enabled, acns_observability_enabled, acns_security_enabled, _) = self.context.get_acns_enablement()
        acns_advanced_networkpolicies = self.context.get_acns_advanced_networkpolicies()
        acns_transit_encryption_type = self.context.get_acns_transit_encryption_type()
        acns_datapath_acceleration_mode = self.context.get_acns_datapath_acceleration_mode()
        if acns_enabled is not None:
            acns = self.models.AdvancedNetworking(
                enabled=acns_enabled,
            )
            if acns_observability_enabled is not None:
                acns.observability = self.models.AdvancedNetworkingObservability(
                    enabled=acns_observability_enabled,
                )
            if acns_security_enabled is not None:
                acns.security = self.models.AdvancedNetworkingSecurity(
                    enabled=acns_security_enabled,
                )
            if acns_advanced_networkpolicies is not None:
                if acns.security is None:
                    acns.security = self.models.AdvancedNetworkingSecurity(
                        advanced_network_policies=acns_advanced_networkpolicies
                    )
                else:
                    acns.security.advanced_network_policies = acns_advanced_networkpolicies
            if acns_transit_encryption_type is not None:
                if acns.security is None:
                    acns.security = self.models.AdvancedNetworkingSecurity()
                if acns.security.transit_encryption is None:
                    acns.security.transit_encryption = self.models.AdvancedNetworkingSecurityTransitEncryption()
                acns.security.transit_encryption.type = acns_transit_encryption_type
            if acns_datapath_acceleration_mode is not None:
                if acns.performance is None:
                    acns.performance = self.models.AdvancedNetworkingPerformance()
                acns.performance.acceleration_mode = acns_datapath_acceleration_mode

            network_profile.advanced_networking = acns
        return mc

    def set_up_run_command(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up run command for the ManagedCluster object.
        :return: the ManagedCluster object
        """
        if hasattr(super(), 'set_up_run_command'):
            return super().set_up_run_command(mc)

        self._ensure_mc(mc)

        disable_run_command = self.context.get_disable_run_command()
        if disable_run_command:
            if mc.api_server_access_profile is None:
                mc.api_server_access_profile = self.models.ManagedClusterAPIServerAccessProfile(
                    disable_run_command=True
                )
            else:
                mc.api_server_access_profile.disable_run_command = True

        return mc

    def set_up_api_server_access_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up apiserverAccessProfile enableVnetIntegration and subnetId for the ManagedCluster object.

        Note: This is a full override (not calling super()) because the base acs module writes
        `enableVnetIntegration` / `subnetId` via msrest-style `additional_properties`, which the
        vendored 2026-02-02-preview SDK (azure.core Model) does not expose and would raise
        AttributeError. The logic below mirrors the base implementation (authorized IP ranges,
        private cluster, public FQDN, private DNS zone, fqdn subdomain) but writes
        `enable_vnet_integration` and `subnet_id` as typed fields.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        api_server_access_profile = None
        api_server_authorized_ip_ranges = self.context.get_api_server_authorized_ip_ranges()
        enable_private_cluster = self.context.get_enable_private_cluster()
        disable_public_fqdn = self.context.get_disable_public_fqdn()
        private_dns_zone = self.context.get_private_dns_zone()
        if api_server_authorized_ip_ranges or enable_private_cluster:
            # pylint: disable=no-member
            api_server_access_profile = self.models.ManagedClusterAPIServerAccessProfile(
                authorized_ip_ranges=api_server_authorized_ip_ranges,
                enable_private_cluster=True if enable_private_cluster else None,
                enable_private_cluster_public_fqdn=False if disable_public_fqdn else None,
                private_dns_zone=private_dns_zone,
            )
        if self.context.get_enable_apiserver_vnet_integration():
            if api_server_access_profile is None:
                # pylint: disable=no-member
                api_server_access_profile = self.models.ManagedClusterAPIServerAccessProfile()
            api_server_access_profile.enable_vnet_integration = True
        if self.context.get_apiserver_subnet_id():
            if api_server_access_profile is None:
                # pylint: disable=no-member
                api_server_access_profile = self.models.ManagedClusterAPIServerAccessProfile()
            api_server_access_profile.subnet_id = self.context.get_apiserver_subnet_id()
            if self.context.has_byo_hobo_subnets():
                api_server_access_profile.enable_vnet_integration = True
        mc.api_server_access_profile = api_server_access_profile

        mc.fqdn_subdomain = self.context.get_fqdn_subdomain()
        return mc

    def build_gitops_addon_profile(self) -> ManagedClusterAddonProfile:
        """Build gitops addon profile.

        :return: a ManagedClusterAddonProfile object
        """
        gitops_addon_profile = self.models.ManagedClusterAddonProfile(  # pylint: disable=no-member
            enabled=True,
        )
        return gitops_addon_profile

    def set_up_addon_profiles(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up addon profiles for the ManagedCluster object.

        Note: Inherited and extended in aks-preview to set some extra addons.

        :return: the ManagedCluster object
        """
        addon_consts = self.context.get_addon_consts()
        CONST_GITOPS_ADDON_NAME = addon_consts.get("CONST_GITOPS_ADDON_NAME")

        mc = super().set_up_addon_profiles(mc)

        # Handle enable Azure Monitor logs directly
        if self.context.get_enable_azure_monitor_logs():
            self._setup_azure_monitor_logs(mc)

        addon_profiles = mc.addon_profiles
        addons = self.context.get_enable_addons()
        if "gitops" in addons:
            addon_profiles[
                CONST_GITOPS_ADDON_NAME
            ] = self.build_gitops_addon_profile()

        container_network_logs_enabled = self.context.get_container_network_logs(mc)
        if container_network_logs_enabled is not None:
            monitoring_addon_profile = addon_profiles.get(addon_consts.get("CONST_MONITORING_ADDON_NAME"))
            if monitoring_addon_profile:
                config = monitoring_addon_profile.config or {}
                config["enableRetinaNetworkFlags"] = str(container_network_logs_enabled)
                monitoring_addon_profile.config = config

        # Trigger validation for high log scale mode when container network logs are enabled.
        # This ensures proper error messages are raised before cluster creation if the user
        # explicitly disables high log scale mode while enabling container network logs.
        if self.context.raw_param.get("enable_container_network_logs") or \
           self.context.raw_param.get("enable_retina_flow_logs"):
            self.context.get_enable_high_log_scale_mode()

        mc.addon_profiles = addon_profiles
        return mc

    def set_up_pod_identity_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up pod identity profile for the ManagedCluster object.

        This profile depends on network profile.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        pod_identity_profile = None
        enable_pod_identity = self.context.get_enable_pod_identity()
        enable_pod_identity_with_kubenet = self.context.get_enable_pod_identity_with_kubenet()
        if enable_pod_identity:
            # pylint: disable=no-member
            pod_identity_profile = self.models.pod_identity_models.ManagedClusterPodIdentityProfile(
                enabled=True,
                allow_network_plugin_kubenet=enable_pod_identity_with_kubenet,
            )
        mc.pod_identity_profile = pod_identity_profile
        return mc

    def set_up_image_integrity(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up security profile imageIntegrity for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        if self.context.get_enable_image_integrity():
            if mc.security_profile is None:
                mc.security_profile = self.models.ManagedClusterSecurityProfile()  # pylint: disable=no-member
            mc.security_profile.image_integrity = (
                self.models.ManagedClusterSecurityProfileImageIntegrity(  # pylint: disable=no-member
                    enabled=True,
                )
            )

        return mc

    def set_up_enable_fips(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up FIPS mode at the cluster level for the ManagedCluster object."""
        self._ensure_mc(mc)

        if self.context.get_enable_fips():
            mc.enable_fips = True
            if mc.agent_pool_profiles:
                for agentpool in mc.agent_pool_profiles:
                    agentpool.enable_fips = True
        return mc

    def set_up_enable_node_hardening(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up node hardening at the cluster level for the ManagedCluster object."""
        self._ensure_mc(mc)

        if self.context.get_enable_node_hardening():
            mc.enable_node_hardening = True
        return mc

    def set_up_os_disk_full_caching(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up enable_os_disk_full_caching for the default agent pool profile.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        if self.context.get_enable_os_disk_full_caching():
            if mc.agent_pool_profiles:
                mc.agent_pool_profiles[0].enable_os_disk_full_caching = True
        return mc

    def set_up_service_account_image_pull(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up security profile serviceAccountImagePullProfile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        enable_service_account_image_pull = self.context.get_enable_service_account_image_pull()
        default_managed_identity_id = self.context.get_service_account_image_pull_default_managed_identity_id()

        if not enable_service_account_image_pull and default_managed_identity_id is not None:
            raise RequiredArgumentMissingError(
                "--enable-service-account-image-pull is required when "
                "--service-account-image-pull-default-managed-identity-id is specified."
            )

        if enable_service_account_image_pull:
            if mc.security_profile is None:
                mc.security_profile = self.models.ManagedClusterSecurityProfile()  # pylint: disable=no-member
            mc.security_profile.service_account_image_pull_profile = (
                self.models.ServiceAccountImagePullProfile(  # pylint: disable=no-member
                    enabled=True,
                    default_managed_identity_id=default_managed_identity_id,
                )
            )

        return mc

    def set_up_kms_pmk_and_cmk(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up security profile KubernetesResourceObjectEncryptionProfile and AzureKeyVaultKms for
        the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        kms_infrastructure_encryption = self.context.get_kms_infrastructure_encryption()
        if kms_infrastructure_encryption:
            if mc.security_profile is None:
                mc.security_profile = self.models.ManagedClusterSecurityProfile()  # pylint: disable=no-member

            # Set or update the kubernetes resource object encryption profile
            if mc.security_profile.kubernetes_resource_object_encryption_profile is None:
                mc.security_profile.kubernetes_resource_object_encryption_profile = (
                    self.models.KubernetesResourceObjectEncryptionProfile()  # pylint: disable=no-member
                )

            # Set infrastructure encryption
            # pylint: disable=line-too-long
            mc.security_profile.kubernetes_resource_object_encryption_profile.infrastructure_encryption = kms_infrastructure_encryption

        if self.context.get_enable_azure_keyvault_kms():
            key_id = self.context.get_azure_keyvault_kms_key_id()
            if key_id:
                if mc.security_profile is None:
                    mc.security_profile = self.models.ManagedClusterSecurityProfile()
                mc.security_profile.azure_key_vault_kms = self.models.AzureKeyVaultKms(
                    enabled=True,
                    key_id=key_id,
                    key_vault_network_access=self.context.get_azure_keyvault_kms_key_vault_network_access(),
                    key_vault_resource_id=self.context.get_azure_keyvault_kms_key_vault_resource_id(),
                )

        return mc

    def set_up_creationdata_of_cluster_snapshot(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up creationData of cluster snapshot for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        # snapshot creation data
        creation_data = None
        snapshot_id = self.context.get_cluster_snapshot_id()
        if snapshot_id:
            creation_data = self.models.CreationData(  # pylint: disable=no-member
                source_resource_id=snapshot_id
            )
        mc.creation_data = creation_data
        return mc

    def set_up_storage_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up storage profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        mc.storage_profile = self.context.get_storage_profile()

        return mc

    def set_up_ingress_application_load_balancer(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up application load balancer profile in ingress profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        addons = self.context.get_enable_addons()
        if "application-load-balancer" in addons or self.context.get_enable_application_load_balancer():
            if mc.ingress_profile is None:
                mc.ingress_profile = self.models.ManagedClusterIngressProfile()  # pylint: disable=no-member
            mc.ingress_profile.application_load_balancer = (
                self.models.ManagedClusterIngressProfileApplicationLoadBalancer(enabled=True)  # pylint: disable=no-member
            )

        return mc

    def set_up_ingress_web_app_routing(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up web app routing profile in ingress profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        addons = self.context.get_enable_addons()
        if "web_application_routing" in addons or self.context.get_enable_app_routing():
            if mc.ingress_profile is None:
                mc.ingress_profile = self.models.ManagedClusterIngressProfile()  # pylint: disable=no-member
            mc.ingress_profile.web_app_routing = (
                self.models.ManagedClusterIngressProfileWebAppRouting(enabled=True)  # pylint: disable=no-member
            )

            nginx_ingress_controller = self.context.get_app_routing_default_nginx_controller()

            if nginx_ingress_controller:
                mc.ingress_profile.web_app_routing.nginx = (
                    self.models.ManagedClusterIngressProfileNginx(
                        default_ingress_controller_type=nginx_ingress_controller
                    )
                )

            if "web_application_routing" in addons:
                dns_zone_resource_ids = self.context.get_dns_zone_resource_ids()
                mc.ingress_profile.web_app_routing.dns_zone_resource_ids = dns_zone_resource_ids

        if self.context.get_enable_default_domain() or self.context.get_disable_default_domain():
            if mc.ingress_profile is None:
                mc.ingress_profile = self.models.ManagedClusterIngressProfile()  # pylint: disable=no-member
            if mc.ingress_profile.web_app_routing is None:
                mc.ingress_profile.web_app_routing = (
                    self.models.ManagedClusterIngressProfileWebAppRouting(enabled=True)  # pylint: disable=no-member
                )

            enable = True
            if self.context.get_disable_default_domain():
                enable = False
            mc.ingress_profile.web_app_routing.default_domain = (
                self.models.ManagedClusterIngressDefaultDomainProfile(
                    enabled=enable
                )
            )

        return mc

    def set_up_ingress_profile_gateway_api(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up Gateway API configuration in ingress profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        if self.context.get_enable_gateway_api():
            if mc.ingress_profile is None:
                mc.ingress_profile = self.models.ManagedClusterIngressProfile()  # pylint: disable=no-member
            if mc.ingress_profile.gateway_api is None:
                mc.ingress_profile.gateway_api = (
                    self.models.ManagedClusterIngressProfileGatewayConfiguration(  # pylint: disable=no-member
                        installation=CONST_MANAGED_GATEWAY_INSTALLATION_STANDARD
                    )
                )

        return mc

    def set_up_ingress_profile_app_routing_istio(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up App Routing Istio configuration in ingress profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        if self.context.get_enable_app_routing_istio():
            if mc.ingress_profile is None:
                mc.ingress_profile = self.models.ManagedClusterIngressProfile()  # pylint: disable=no-member
            if mc.ingress_profile.web_app_routing is None:
                mc.ingress_profile.web_app_routing = (
                    self.models.ManagedClusterIngressProfileWebAppRouting()  # pylint: disable=no-member
                )
            if mc.ingress_profile.web_app_routing.gateway_api_implementations is None:
                mc.ingress_profile.web_app_routing.gateway_api_implementations = (
                    self.models.ManagedClusterWebAppRoutingGatewayAPIImplementations()  # pylint: disable=no-member
                )
            mc.ingress_profile.web_app_routing.gateway_api_implementations.app_routing_istio = (
                self.models.ManagedClusterAppRoutingIstio(  # pylint: disable=no-member
                    mode=CONST_APP_ROUTING_ISTIO_MODE_ENABLED
                )
            )

        return mc

    def set_up_workload_auto_scaler_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up workload auto-scaler profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        if self.context.get_enable_keda():
            if mc.workload_auto_scaler_profile is None:
                mc.workload_auto_scaler_profile = (
                    self.models.ManagedClusterWorkloadAutoScalerProfile()  # pylint: disable=no-member
                )
            mc.workload_auto_scaler_profile.keda = (
                self.models.ManagedClusterWorkloadAutoScalerProfileKeda(enabled=True)  # pylint: disable=no-member
            )

        return mc

    def set_up_custom_ca_trust_certificates(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up Custom CA Trust Certificates for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        ca_certs = self.context.get_custom_ca_trust_certificates()
        if ca_certs:
            if mc.security_profile is None:
                mc.security_profile = self.models.ManagedClusterSecurityProfile()  # pylint: disable=no-member

            mc.security_profile.custom_ca_trust_certificates = ca_certs

        return mc

    def set_up_vpa(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up workload auto-scaler profile vpa for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        if self.context.get_enable_vpa():
            if mc.workload_auto_scaler_profile is None:
                mc.workload_auto_scaler_profile = (
                    # pylint: disable=no-member
                    self.models.ManagedClusterWorkloadAutoScalerProfile()
                )
            if mc.workload_auto_scaler_profile.vertical_pod_autoscaler is None:
                mc.workload_auto_scaler_profile.vertical_pod_autoscaler = (
                    # pylint: disable=no-member
                    self.models.ManagedClusterWorkloadAutoScalerProfileVerticalPodAutoscaler(
                        enabled=True
                    )
                )
            else:
                mc.workload_auto_scaler_profile.vertical_pod_autoscaler.enabled = True
        return mc

    def set_up_optimized_addon_scaling(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up workload auto-scaler vertical pod autsocaler profile
        for the ManagedCluster object.
        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        if self.context.get_enable_optimized_addon_scaling():
            if mc.workload_auto_scaler_profile is None:
                mc.workload_auto_scaler_profile = self.models.ManagedClusterWorkloadAutoScalerProfile()  # pylint: disable=no-member
            if mc.workload_auto_scaler_profile.vertical_pod_autoscaler is None:
                mc.workload_auto_scaler_profile.vertical_pod_autoscaler = (
                    self.models.ManagedClusterWorkloadAutoScalerProfileVerticalPodAutoscaler()  # pylint: disable=no-member
                )
            # set enabled
            mc.workload_auto_scaler_profile.vertical_pod_autoscaler.enabled = True
            mc.workload_auto_scaler_profile.vertical_pod_autoscaler.addon_autoscaling = "Enabled"

        return mc

    def set_up_kube_proxy_config(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up kube-proxy config for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        if mc.network_profile is None:
            raise UnknownError(
                "Unexpectedly get an empty network profile in the process of updating kube-proxy config."
            )

        mc.network_profile.kube_proxy_config = self.context.get_kube_proxy_config()
        return mc

    def set_up_node_resource_group_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up node resource group profile for the ManagedCluster object.
        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        node_resource_group_profile = None
        nrg_lockdown_restriction_level = self.context.get_nrg_lockdown_restriction_level()
        if nrg_lockdown_restriction_level:
            # pylint: disable=no-member
            node_resource_group_profile = self.models.ManagedClusterNodeResourceGroupProfile(
                restriction_level=nrg_lockdown_restriction_level
            )
        mc.node_resource_group_profile = node_resource_group_profile
        return mc

    def _ensure_azure_monitor_profile(self, mc: ManagedCluster) -> None:
        """Ensure azure monitor profile exists on the managed cluster."""
        if mc.azure_monitor_profile is None:
            mc.azure_monitor_profile = self.models.ManagedClusterAzureMonitorProfile()

    def _ensure_container_insights(self, mc: ManagedCluster):
        """Ensure the AMP containerInsights profile exists and return it."""
        self._ensure_azure_monitor_profile(mc)
        if mc.azure_monitor_profile.container_insights is None:
            mc.azure_monitor_profile.container_insights = (
                self.models.ManagedClusterAzureMonitorProfileContainerInsights()
            )
        return mc.azure_monitor_profile.container_insights

    def _ensure_app_monitoring_profile(self, mc: ManagedCluster) -> None:
        """Ensure app monitoring profile exists on the managed cluster."""
        self._ensure_azure_monitor_profile(mc)
        if mc.azure_monitor_profile.app_monitoring is None:
            mc.azure_monitor_profile.app_monitoring = (
                self.models.ManagedClusterAzureMonitorProfileAppMonitoring()
            )

    def _setup_azure_monitor_metrics(self, mc: ManagedCluster) -> None:
        """Set up Azure Monitor metrics configuration."""
        ksm_metric_labels_allow_list = self.context.raw_param.get("ksm_metric_labels_allow_list", "")
        ksm_metric_annotations_allow_list = self.context.raw_param.get("ksm_metric_annotations_allow_list", "")

        self._ensure_azure_monitor_profile(mc)
        mc.azure_monitor_profile.metrics = (
            self.models.ManagedClusterAzureMonitorProfileMetrics(enabled=True)
        )

        kube_state_metrics = (
            self.models.ManagedClusterAzureMonitorProfileKubeStateMetrics(
                metric_labels_allowlist=str(ksm_metric_labels_allow_list),
                metric_annotations_allow_list=str(ksm_metric_annotations_allow_list)
            ))
        mc.azure_monitor_profile.metrics.kube_state_metrics = kube_state_metrics

        # NOTE: control_plane.enabled is intentionally NOT set here on the create flow.
        # If we set it on this initial PUT, the RP would schedule the control-plane-metrics
        # collection pod (CCP) before the DCRA (Data Collection Rule Association) has been
        # created in postprocessing. The CCP would then crash-loop with "DCRA not found"
        # until the next reconciliation.
        # Instead, we defer the flip to the addon_put step inside
        # link_azure_monitor_profile_artifacts (postprocessing_after_mc_created), which
        # runs *after* DCRA creation. The validator still runs here to surface flag
        # combination errors early.
        self.context.validate_control_plane_metrics_params()

        self.context.set_intermediate("azuremonitormetrics_addon_enabled", True, overwrite_exists=True)

    def _setup_azure_monitor_app_monitoring(self, mc: ManagedCluster) -> None:
        """Set up Azure Monitor app monitoring configuration."""
        self._ensure_azure_monitor_profile(mc)
        mc.azure_monitor_profile.app_monitoring = (
            self.models.ManagedClusterAzureMonitorProfileAppMonitoring()
        )
        mc.azure_monitor_profile.app_monitoring.auto_instrumentation = (
            self.models.ManagedClusterAzureMonitorProfileAppMonitoringAutoInstrumentation(enabled=True)
        )

    def _setup_azure_monitor_logs(self, mc: ManagedCluster) -> None:
        """Set up Azure Monitor logs configuration."""

        # The Azure Monitor Profile is managed-identity only, so a cluster created with a service
        # principal can never authenticate to the workspace. Reject before a default workspace is
        # created on the user's behalf.
        _raise_if_service_principal_cluster(mc)

        # Get or create workspace resource ID
        workspace_resource_id = self.context.raw_param.get("workspace_resource_id")
        if not workspace_resource_id:
            ensure_workspace_func = (
                self.context.external_functions.ensure_default_log_analytics_workspace_for_monitoring)
            workspace_resource_id = ensure_workspace_func(
                self.cmd,
                self.context.get_subscription_id(),
                self.context.get_resource_group_name()
            )

        # Sanitize and configure
        sanitize_func = self.context.external_functions.sanitize_loganalytics_ws_resource_id
        workspace_resource_id = sanitize_func(workspace_resource_id)

        # Write the Azure Monitor Profile rather than the legacy omsagent addon. The AMP path is
        # managed-identity only, so no auth mode is recorded here.
        container_insights = self._ensure_container_insights(mc)
        container_insights.enabled = True
        container_insights.log_analytics_workspace_resource_id = workspace_resource_id

        container_network_logs_enabled = self.context.get_container_network_logs(mc)
        if container_network_logs_enabled is not None:
            container_insights.container_network_logs = (
                CONST_CONTAINER_NETWORK_LOGS_ENABLED
                if container_network_logs_enabled
                else CONST_CONTAINER_NETWORK_LOGS_DISABLED
            )

        _apply_container_insights_settings(
            container_insights,
            self.context.get_syslog_port(),
            self.context.get_disable_prometheus_metrics_scraping(),
        )

        # DCR and DCRA creation is deferred to postprocessing_after_mc_created
        # so that all flags are finalized and the cluster exists.
        self.context.set_intermediate("monitoring_addon_enabled", True, overwrite_exists=True)

    def _setup_opentelemetry_metrics(self, mc: ManagedCluster) -> None:
        """Set up OpenTelemetry metrics configuration."""
        self._ensure_app_monitoring_profile(mc)

        otlp_metrics_config = (
            self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryMetrics(enabled=True))
        metrics_port = self.context.get_opentelemetry_metrics_port()
        if metrics_port is not None:
            otlp_metrics_config.http_port = metrics_port
        metrics_port_grpc = self.context.get_opentelemetry_metrics_port_grpc()
        if metrics_port_grpc is not None:
            otlp_metrics_config.grpc_port = metrics_port_grpc

        mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics = otlp_metrics_config

    def _disable_opentelemetry_metrics(self, mc: ManagedCluster) -> None:
        """Disable OpenTelemetry metrics configuration."""
        self._ensure_app_monitoring_profile(mc)
        if mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics is None:
            mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics = (
                self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryMetrics(enabled=False))
        else:
            mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics.enabled = False
            # Clear the ports when disabling OpenTelemetry metrics
            mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics.http_port = None
            mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics.grpc_port = None

    def _setup_opentelemetry_logs(self, mc: ManagedCluster) -> None:
        """Set up OpenTelemetry logs configuration."""
        self._ensure_app_monitoring_profile(mc)

        otel_logs_cls = self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryLogsAndTraces
        otlp_logs_config = otel_logs_cls(enabled=True)
        logs_port = self.context.get_opentelemetry_logs_port()
        if logs_port is not None:
            otlp_logs_config.http_port = logs_port
        logs_port_grpc = self.context.get_opentelemetry_logs_traces_port_grpc()
        if logs_port_grpc is not None:
            otlp_logs_config.grpc_port = logs_port_grpc

        mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces = otlp_logs_config

    def _disable_opentelemetry_logs(self, mc: ManagedCluster) -> None:
        """Disable OpenTelemetry logs configuration."""
        if (mc.azure_monitor_profile is not None and
                mc.azure_monitor_profile.app_monitoring is not None):
            if mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces is None:
                mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces = (
                    self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryLogsAndTraces(enabled=False)
                )
            else:
                mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.enabled = False
                # Clear the ports when disabling OpenTelemetry logs
                mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.http_port = None
                mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.grpc_port = None

    def set_up_azure_monitor_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up azure monitor profile for the ManagedCluster object.
        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        # Surface control-plane-metrics flag combination errors even when the
        # parent metrics flag was not specified, so users get a clear error
        # instead of a silent ignore when they pass --enable-control-plane-metrics
        # on its own.
        self.context.validate_control_plane_metrics_params()

        if self.context.get_enable_azure_monitor_metrics():
            self._setup_azure_monitor_metrics(mc)

        if self.context.get_enable_azure_monitor_app_monitoring():
            self._setup_azure_monitor_app_monitoring(mc)

        if self.context.get_enable_opentelemetry_metrics():
            self._setup_opentelemetry_metrics(mc)

        if self.context.get_disable_opentelemetry_metrics():
            self._disable_opentelemetry_metrics(mc)

        if self.context.get_enable_opentelemetry_logs():
            self._setup_opentelemetry_logs(mc)

        if self.context.get_disable_opentelemetry_logs():
            self._disable_opentelemetry_logs(mc)

        return mc

    def set_up_azure_managed_lustre(self, mc: ManagedCluster) -> ManagedCluster:
        self._ensure_mc(mc)
        if self.context.raw_param.get("enable_azure_managed_lustre"):
            architectures = validate_azure_managed_lustre_node_compatibility(
                self.cmd, mc, allow_service_selected_size=True,
            )
            self.context.set_intermediate("lustre_vm_sku_architectures", architectures, overwrite_exists=True)
            get_azure_managed_lustre_extension_client(self.cmd)
            self.context.set_intermediate("enable_azure_managed_lustre", True, overwrite_exists=True)
        return mc

    def set_up_azure_container_storage(self, mc: ManagedCluster) -> ManagedCluster:  # pylint: disable=too-many-locals
        """Set up azure container storage for the Managed Cluster object
        :return: ManagedCluster
        """
        self._ensure_mc(mc)

        enable_azure_container_storage_param = self.context.raw_param.get("enable_azure_container_storage")
        if enable_azure_container_storage_param:
            from azext_aks_preview.azurecontainerstorage._helpers import is_distributed_accelerator_requested

            # Distributed accelerator installs the install controller only and does
            # not go through the v1/v2 storage pool logic below.
            if is_distributed_accelerator_requested(enable_azure_container_storage_param):
                from azext_aks_preview.azurecontainerstorage._validators import (
                    validate_enable_distributed_accelerator_params,
                )
                validate_enable_distributed_accelerator_params(
                    enable_azure_container_storage_param,
                    False,
                    self.context.raw_param.get("storage_pool_name"),
                    self.context.raw_param.get("storage_pool_sku"),
                    self.context.raw_param.get("storage_pool_option"),
                    self.context.raw_param.get("storage_pool_size"),
                    self.context.raw_param.get("ephemeral_disk_volume_type"),
                    self.context.raw_param.get("ephemeral_disk_nvme_perf_tier"),
                    self.context.raw_param.get("azure_container_storage_nodepools"),
                    self.context.raw_param.get("container_storage_version"),
                )
                self.context.set_intermediate(
                    "enable_distributed_accelerator",
                    True,
                    overwrite_exists=True,
                )
                return mc

            self.context.set_intermediate(
                "enable_azure_container_storage",
                enable_azure_container_storage_param,
                overwrite_exists=True,
            )
            container_storage_version = self.context.raw_param.get("container_storage_version")

            if container_storage_version is not None and container_storage_version == CONST_ACSTOR_VERSION_V1:
                # read the azure container storage values passed
                pool_type = enable_azure_container_storage_param
                enable_azure_container_storage = pool_type is not None
                ephemeral_disk_volume_type = self.context.raw_param.get("ephemeral_disk_volume_type")
                ephemeral_disk_nvme_perf_tier = self.context.raw_param.get("ephemeral_disk_nvme_perf_tier")
                if (ephemeral_disk_volume_type is not None or ephemeral_disk_nvme_perf_tier is not None) and \
                        not enable_azure_container_storage:
                    params_defined_arr = []
                    if ephemeral_disk_volume_type is not None:
                        params_defined_arr.append('--ephemeral-disk-volume-type')
                    if ephemeral_disk_nvme_perf_tier is not None:
                        params_defined_arr.append('--ephemeral-disk-nvme-perf-tier')

                    params_defined = 'and '.join(params_defined_arr)
                    raise RequiredArgumentMissingError(
                        f'Cannot set {params_defined} without the parameter --enable-azure-container-storage.'
                    )

                if enable_azure_container_storage:
                    pool_name = self.context.raw_param.get("storage_pool_name")
                    pool_option = self.context.raw_param.get("storage_pool_option")
                    pool_sku = self.context.raw_param.get("storage_pool_sku")
                    pool_size = self.context.raw_param.get("storage_pool_size")
                    if not mc.agent_pool_profiles:
                        raise UnknownError(
                            "Encountered an unexpected error while getting the agent pools from the cluster."
                        )
                    agentpool = mc.agent_pool_profiles[0]
                    agentpool_details = {}
                    pool_details = {}
                    pool_details["vm_size"] = agentpool.vm_size
                    pool_details["count"] = agentpool.count
                    pool_details["os_type"] = agentpool.os_type
                    pool_details["mode"] = agentpool.mode
                    pool_details["node_taints"] = agentpool.node_taints
                    pool_details["zoned"] = agentpool.availability_zones is not None
                    agentpool_details[agentpool.name] = pool_details
                    # Marking the only agentpool name as the valid nodepool for
                    # installing Azure Container Storage during `az aks create`
                    nodepool_list = agentpool.name

                    from azext_aks_preview.azurecontainerstorage._validators import (
                        validate_enable_azure_container_storage_v1_params
                    )
                    from azext_aks_preview.azurecontainerstorage._consts import (
                        CONST_ACSTOR_IO_ENGINE_LABEL_KEY,
                        CONST_ACSTOR_IO_ENGINE_LABEL_VAL,
                        CONST_DISK_TYPE_EPHEMERAL_VOLUME_ONLY,
                        CONST_EPHEMERAL_NVME_PERF_TIER_STANDARD,
                    )

                    vm_cache_generated = self.context.get_intermediate(
                        "vm_cache_generated",
                        default_value=False,
                    )

                    if not vm_cache_generated:
                        from azext_aks_preview.azurecontainerstorage._helpers import generate_vm_sku_cache_for_region
                        generate_vm_sku_cache_for_region(self.cmd.cli_ctx, self.context.get_location())
                        self.context.set_intermediate("vm_cache_generated", True, overwrite_exists=True)

                    default_ephemeral_disk_volume_type = CONST_DISK_TYPE_EPHEMERAL_VOLUME_ONLY
                    default_ephemeral_disk_nvme_perf_tier = CONST_EPHEMERAL_NVME_PERF_TIER_STANDARD
                    validate_enable_azure_container_storage_v1_params(
                        pool_type,
                        pool_name,
                        pool_sku,
                        pool_option,
                        pool_size,
                        nodepool_list,
                        agentpool_details,
                        False,
                        False,
                        "",
                        False,
                        False,
                        False,
                        False,
                        ephemeral_disk_volume_type,
                        ephemeral_disk_nvme_perf_tier,
                        default_ephemeral_disk_volume_type,
                        default_ephemeral_disk_nvme_perf_tier,
                    )

                    # Setup Azure Container Storage labels on the nodepool
                    nodepool_labels = agentpool.node_labels
                    if nodepool_labels is None:
                        nodepool_labels = {}
                    nodepool_labels[CONST_ACSTOR_IO_ENGINE_LABEL_KEY] = CONST_ACSTOR_IO_ENGINE_LABEL_VAL
                    agentpool.node_labels = nodepool_labels

                    # set intermediates
                    self.context.set_intermediate(
                        "container_storage_version", container_storage_version, overwrite_exists=True
                    )
                    self.context.set_intermediate(
                        "azure_container_storage_nodepools", nodepool_list, overwrite_exists=True
                    )
                    self.context.set_intermediate(
                        "current_ephemeral_nvme_perf_tier",
                        default_ephemeral_disk_nvme_perf_tier,
                        overwrite_exists=True
                    )
                    self.context.set_intermediate(
                        "existing_ephemeral_disk_volume_type",
                        default_ephemeral_disk_volume_type,
                        overwrite_exists=True
                    )
            else:
                storage_pool_name = self.context.raw_param.get("storage_pool_name")
                pool_sku = self.context.raw_param.get("storage_pool_sku")
                pool_option = self.context.raw_param.get("storage_pool_option")
                pool_size = self.context.raw_param.get("storage_pool_size")

                from azext_aks_preview.azurecontainerstorage._validators import (
                    validate_enable_azure_container_storage_params,
                )
                validate_enable_azure_container_storage_params(
                    enable_azure_container_storage_param,
                    False,
                    False,
                    False,
                    False,
                    "",
                    storage_pool_name,
                    pool_sku,
                    pool_option,
                    pool_size,
                )

        return mc

    def set_up_auto_upgrade_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up auto upgrade profile for the ManagedCluster object.
        :return: the ManagedCluster object
        """
        mc = super().set_up_auto_upgrade_profile(mc)

        node_os_upgrade_channel = self.context.get_node_os_upgrade_channel()
        if node_os_upgrade_channel:
            if mc.auto_upgrade_profile is None:
                mc.auto_upgrade_profile = self.models.ManagedClusterAutoUpgradeProfile()  # pylint: disable=no-member
            mc.auto_upgrade_profile.node_os_upgrade_channel = node_os_upgrade_channel
        return mc

    def set_up_azure_service_mesh_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up azure service mesh for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        profile = self.context.get_initial_service_mesh_profile()
        if profile is not None:
            mc.service_mesh_profile = profile
        return mc

    def set_up_sku(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up sku (uptime sla) for the ManagedCluster object.

        Note: Overwritten in aks-preview to add support for the new option tier. Could be removed after updating
        the dependency on core cli to 2.47.0.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        mc.sku = self.models.ManagedClusterSKU()
        skuName = self.context.get_sku_name()
        tier = self.context.get_tier()
        if skuName == CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC:
            mc.sku.name = "Automatic"
            # passive Kind should always to match sku.name
            mc.kind = "Automatic"

            # default tier for automatic sku is standard
            mc.sku.tier = "Standard"
        else:
            mc.sku.name = "Base"
            # passive Kind should always match sku.name
            mc.kind = "Base"

        if tier == CONST_MANAGED_CLUSTER_SKU_TIER_STANDARD:
            mc.sku.tier = "Standard"
        if tier == CONST_MANAGED_CLUSTER_SKU_TIER_PREMIUM:
            mc.sku.tier = "Premium"
        # backfill the tier to "Free" if it's not set
        if mc.sku.tier is None:
            mc.sku.tier = "Free"
        return mc

    def set_up_k8s_support_plan(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up supportPlan for the ManagedCluster object.
        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        support_plan = self.context.get_k8s_support_plan()
        if support_plan == KubernetesSupportPlan.AKS_LONG_TERM_SUPPORT:
            if mc is None or mc.sku is None or mc.sku.tier.lower() != CONST_MANAGED_CLUSTER_SKU_TIER_PREMIUM.lower():
                raise InvalidArgumentValueError("Long term support is only available for premium tier clusters.")

        mc.support_plan = support_plan
        return mc

    def set_up_node_provisioning_mode(self, mc: ManagedCluster) -> ManagedCluster:
        self._ensure_mc(mc)

        mode = self.context.get_node_provisioning_mode()
        if mode is not None:
            if mc.node_provisioning_profile is None:
                mc.node_provisioning_profile = (
                    self.models.ManagedClusterNodeProvisioningProfile()  # pylint: disable=no-member
                )

            # set mode
            mc.node_provisioning_profile.mode = mode

        return mc

    def set_up_node_provisioning_default_pools(self, mc: ManagedCluster) -> ManagedCluster:
        self._ensure_mc(mc)

        default_pools = self.context.get_node_provisioning_default_pools()
        if default_pools is not None:
            if mc.node_provisioning_profile is None:
                mc.node_provisioning_profile = (
                    self.models.ManagedClusterNodeProvisioningProfile()  # pylint: disable=no-member
                )

            # set default_node_pools
            mc.node_provisioning_profile.default_node_pools = default_pools

        return mc

    def set_up_node_provisioning_profile(self, mc: ManagedCluster) -> ManagedCluster:
        self._ensure_mc(mc)

        mc = self.set_up_node_provisioning_mode(mc)
        mc = self.set_up_node_provisioning_default_pools(mc)

        return mc

    def set_up_node_disruption_policy(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up the nodeDisruptionPolicy field of the managed cluster

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        policy = self.context.get_node_disruption_policy()
        if policy is not None:
            if mc.node_disruption_profile is None:
                mc.node_disruption_profile = (
                    self.models.NodeDisruptionProfile()  # pylint: disable=no-member
                )

            # set policy
            mc.node_disruption_profile.node_disruption_policy = policy

        return mc

    def set_up_ai_toolchain_operator(self, mc: ManagedCluster) -> ManagedCluster:
        self._ensure_mc(mc)

        if self.context.get_ai_toolchain_operator(enable_validation=True):
            if mc.ai_toolchain_operator_profile is None:
                mc.ai_toolchain_operator_profile = self.models.ManagedClusterAIToolchainOperatorProfile()  # pylint: disable=no-member
            # set enabled
            mc.ai_toolchain_operator_profile.enabled = True

        # Default is disabled so no need to worry about that here
        return mc

    def set_up_agentpool_profile_ssh_access(self, mc: ManagedCluster) -> ManagedCluster:
        self._ensure_mc(mc)

        ssh_access = self.context.get_ssh_access()
        if ssh_access is not None:
            for agent_pool_profile in (mc.agent_pool_profiles or []):
                if agent_pool_profile.security_profile is None:
                    agent_pool_profile.security_profile = self.models.AgentPoolSecurityProfile()  # pylint: disable=no-member
                agent_pool_profile.security_profile.ssh_access = ssh_access
        return mc

    def set_up_bootstrap_profile(self, mc: ManagedCluster) -> ManagedCluster:
        self._ensure_mc(mc)

        bootstrap_artifact_source = self.context.get_bootstrap_artifact_source()
        bootstrap_container_registry_resource_id = self.context.get_bootstrap_container_registry_resource_id()
        if bootstrap_artifact_source is not None:
            if bootstrap_artifact_source != CONST_ARTIFACT_SOURCE_CACHE and bootstrap_container_registry_resource_id:
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --bootstrap-container-registry-resource-id when "
                    "--bootstrap-artifact-source is not Cache."
                )
            if mc.bootstrap_profile is None:
                mc.bootstrap_profile = self.models.ManagedClusterBootstrapProfile()  # pylint: disable=no-member
            mc.bootstrap_profile.artifact_source = bootstrap_artifact_source
            mc.bootstrap_profile.container_registry_id = bootstrap_container_registry_resource_id

        return mc

    def set_up_control_plane_scaling_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up the control plane scaling profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        control_plane_scaling_size = self.context.get_control_plane_scaling_size()
        if control_plane_scaling_size is not None:
            mc.control_plane_scaling_profile = (
                self.models.ManagedClusterControlPlaneScalingProfile(  # pylint: disable=no-member
                    scaling_size=control_plane_scaling_size,
                )
            )

        return mc

    def set_up_health_monitor_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up health monitor profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        enable_continuous = self.context.get_enable_continuous_control_plane_and_addon_monitor()
        enable_on_demand = self.context.get_enable_on_demand_monitor()

        if enable_continuous or enable_on_demand:
            if mc.health_monitor_profile is None:
                mc.health_monitor_profile = (
                    self.models.ManagedClusterHealthMonitorProfile()  # pylint: disable=no-member
                )
            if enable_continuous:
                mc.health_monitor_profile.enable_continuous_control_plane_and_addon_monitor = True
            if enable_on_demand:
                mc.health_monitor_profile.enable_on_demand_monitor = True

        return mc

    def set_up_static_egress_gateway(self, mc: ManagedCluster) -> ManagedCluster:
        self._ensure_mc(mc)

        if self.context.get_enable_static_egress_gateway():
            if mc.network_profile is None:
                raise UnknownError(
                    "Unexpectedly get an empty network profile in the process of "
                    "updating enable-static-egress-gateway config."
                )
            if mc.network_profile.static_egress_gateway_profile is None:
                mc.network_profile.static_egress_gateway_profile = (
                    self.models.ManagedClusterStaticEgressGatewayProfile()  # pylint: disable=no-member
                )
            # set enabled
            mc.network_profile.static_egress_gateway_profile.enabled = True

        # Default is disabled so no need to worry about that here
        return mc

    def set_up_imds_restriction(self, mc: ManagedCluster) -> ManagedCluster:
        self._ensure_mc(mc)

        enable_imds_restriction = self.context.get_enable_imds_restriction()
        if enable_imds_restriction:
            mc.network_profile.pod_link_local_access = CONST_IMDS_RESTRICTION_ENABLED
        return mc

    def set_up_upgrade_gate_settings(self, mc: ManagedCluster) -> ManagedCluster:
        """Set up cluster-level upgrade gate settings for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        upgrade_gate_enabled = self.context.get_upgrade_gate_enabled()
        if upgrade_gate_enabled:
            if mc.upgrade_settings is None:
                mc.upgrade_settings = self.models.ClusterUpgradeSettings()  # pylint: disable=no-member
            mc.upgrade_settings.upgrade_gate_settings = (
                self.models.UpgradeGateSettings(enabled=True)  # pylint: disable=no-member
            )

        # Default is disabled so no need to worry about that here
        return mc

    def set_up_upstream_kubescheduler_user_configuration(self, mc: ManagedCluster) -> ManagedCluster:
        self._ensure_mc(mc)

        if self.context.get_enable_upstream_kubescheduler_user_configuration():
            if mc.scheduler_profile is None:
                mc.scheduler_profile = self.models.SchedulerProfile()  # pylint: disable=no-member
            if mc.scheduler_profile.upstream is None:
                mc.scheduler_profile.upstream = self.models.SchedulerInstanceProfile()  # pylint: disable=no-member
            mc.scheduler_profile.upstream.scheduler_config_mode = (
                self.models.SchedulerConfigMode.MANAGED_BY_CRD  # pylint: disable=no-member
            )

        return mc

    def set_up_enable_hosted_components(self, mc: ManagedCluster) -> ManagedCluster:
        self._ensure_mc(mc)

        self.context.validate_byo_hobo_subnet_trio()
        enable_hosted_components = self.context.get_enable_hosted_system()
        if enable_hosted_components:
            if mc.hosted_system_profile is None:
                mc.hosted_system_profile = self.models.ManagedClusterHostedSystemProfile()  # pylint: disable=no-member
            mc.hosted_system_profile.enabled = True

            # BYO VNet: plumb subnet IDs through to the SDK model. All three
            # subnets (system-node / node / apiserver) must share a VNet, but
            # the server enforces that check.
            system_node_subnet_id = self.context.get_system_node_subnet_id()
            node_subnet_id = self.context.get_node_subnet_id()
            if system_node_subnet_id:
                mc.hosted_system_profile.system_node_subnet_id = system_node_subnet_id
            if node_subnet_id:
                mc.hosted_system_profile.node_subnet_id = node_subnet_id

        return mc

    def process_add_role_assignment_for_vnet_subnet(self, mc: ManagedCluster) -> None:
        """Extend base role assignment to also cover BYO VNet HOBO subnets.

        Base behavior: if ``--vnet-subnet-id`` is provided, grant Network Contributor on
        that subnet to the cluster identity (SP or UAMI). BYO HOBO uses three separate
        subnets (``--system-node-subnet-id``, ``--node-subnet-id``,
        ``--apiserver-subnet-id``) instead of ``--vnet-subnet-id``; without this
        override, cluster creation fails with ``ResourceMissingPermissionError`` on the
        BYO subnets.

        Strategy: call super() so the original ``--vnet-subnet-id`` path still works,
        then iterate over any HOBO BYO subnets and run the same role-assignment logic
        for each. Skipping is honored via ``--skip-subnet-role-assignment``.
        """
        # Fail-fast validation BEFORE any role assignment runs, so a malformed BYO HOBO
        # create (e.g. partial subnet trio) cannot leave residual Network Contributor
        # grants on customer subnets. Trio validation is otherwise invoked later through
        # set_up_api_server_access_profile, which executes AFTER this method in the base
        # construct_mc_profile_default flow.
        self.context.validate_byo_hobo_subnet_trio()

        # Preserve base behavior for the --vnet-subnet-id case.
        super().process_add_role_assignment_for_vnet_subnet(mc)

        # Azure CLI 2.86+ handles Managed System Pool BYO subnets in the base
        # decorator. Keep the fallback below only for the extension's minimum
        # supported CLI (2.85), avoiding duplicate role-assignment requests.
        if callable(getattr(AKSManagedClusterCreateDecorator, "_get_byo_hosted_system_subnet_ids", None)):
            return

        # Only extend for BYO VNet HOBO; outside that mode --apiserver-subnet-id keeps its
        # generic apiserver-VNet-integration meaning and must NOT trigger an extra RBAC grant.
        if not self.context.get_enable_hosted_system():
            return

        # By the time we reach here trio validation has already passed, so we have either
        # all three HOBO subnets or none. Defend anyway — skip cleanly when absent.
        hobo_subnets = []
        seen = set()
        for raw_key in (
            "system_node_subnet_id",
            "node_subnet_id",
            "apiserver_subnet_id",
        ):
            subnet_id = self.context.raw_param.get(raw_key)
            if subnet_id and subnet_id not in seen:
                seen.add(subnet_id)
                hobo_subnets.append(subnet_id)

        if not hobo_subnets:
            return

        if self.context.get_skip_subnet_role_assignment():
            return

        service_principal_profile = mc.service_principal_profile
        assign_identity = self.context.get_assign_identity()

        # For system-assigned identity clusters the SP does not exist yet and we can
        # only grant after the cluster is created. Defer via the existing post-create
        # flag AND stash the HOBO subnet list so the post-create handler can iterate it;
        # base behavior only grants on --vnet-subnet-id, which is absent for BYO HOBO.
        if service_principal_profile is None and not assign_identity:
            pending_post_creation_subnets = [
                subnet_id
                for subnet_id in hobo_subnets
                if not self.context.external_functions.subnet_role_assignment_exists(self.cmd, subnet_id)
            ]
            if pending_post_creation_subnets:
                self.context.set_intermediate(
                    "need_post_creation_vnet_permission_granting",
                    True,
                    overwrite_exists=True,
                )
                self.context.set_intermediate(
                    "byo_hosted_system_subnets_pending_grant",
                    pending_post_creation_subnets,
                    overwrite_exists=True,
                )
            return

        for subnet_id in hobo_subnets:
            if self.context.external_functions.subnet_role_assignment_exists(self.cmd, subnet_id):
                continue
            if assign_identity:
                identity_object_id = self.context.get_user_assigned_identity_object_id()
                granted = self.context.external_functions.add_role_assignment(
                    self.cmd,
                    "Network Contributor",
                    identity_object_id,
                    is_service_principal=False,
                    scope=subnet_id,
                )
            else:
                granted = self.context.external_functions.add_role_assignment(
                    self.cmd,
                    "Network Contributor",
                    service_principal_profile.client_id,
                    scope=subnet_id,
                )
            if not granted:
                logger.warning(
                    "Could not create a role assignment for subnet %s. "
                    "Are you an Owner on this subscription?",
                    subnet_id,
                )

    # pylint: disable=unused-argument
    def construct_mc_profile_preview(self, bypass_restore_defaults: bool = False) -> ManagedCluster:
        """The overall controller used to construct the default ManagedCluster profile.

        The completely constructed ManagedCluster object will later be passed as a parameter to the underlying SDK
        (mgmt-containerservice) to send the actual request.

        :return: the ManagedCluster object
        """
        self.context.validate_inputs_before_role_assignments()
        mc = self.construct_mc_profile_default(bypass_restore_defaults=True)

        # set up pod identity profile
        mc = self.set_up_pod_identity_profile(mc)
        # set up workload identity profile
        mc = self.set_up_workload_identity_profile(mc)
        # set up image cleaner
        mc = self.set_up_image_cleaner(mc)
        # set up image integrity
        mc = self.set_up_image_integrity(mc)
        # set up FIPS mode at the cluster level
        mc = self.set_up_enable_fips(mc)
        # set up node hardening at the cluster level
        mc = self.set_up_enable_node_hardening(mc)
        # set up full-cache ephemeral OS disk on the default agent pool profile
        mc = self.set_up_os_disk_full_caching(mc)
        # set up service account image pull
        mc = self.set_up_service_account_image_pull(mc)
        # set up KMS infrastructure encryption
        mc = self.set_up_kms_pmk_and_cmk(mc)
        # set up cluster snapshot
        mc = self.set_up_creationdata_of_cluster_snapshot(mc)
        # set up application load balancer profile
        mc = self.set_up_ingress_application_load_balancer(mc)
        # set up app routing profile
        mc = self.set_up_ingress_web_app_routing(mc)
        # set up gateway api profile
        mc = self.set_up_ingress_profile_gateway_api(mc)
        # set up app routing istio profile
        mc = self.set_up_ingress_profile_app_routing_istio(mc)
        # set up workload auto scaler profile
        mc = self.set_up_workload_auto_scaler_profile(mc)
        # set up vpa
        mc = self.set_up_vpa(mc)
        # set up optimized addon scaling
        mc = self.set_up_optimized_addon_scaling(mc)
        # set up kube-proxy config
        mc = self.set_up_kube_proxy_config(mc)
        # set up custom ca trust certificates
        mc = self.set_up_custom_ca_trust_certificates(mc)
        # set up run command
        mc = self.set_up_run_command(mc)
        # set up node resource group profile
        mc = self.set_up_node_resource_group_profile(mc)
        # set up auto upgrade profile
        mc = self.set_up_auto_upgrade_profile(mc)
        # set up azure service mesh profile
        mc = self.set_up_azure_service_mesh_profile(mc)
        # setup k8s support plan
        mc = self.set_up_k8s_support_plan(mc)
        # set up azure monitor profile
        mc = self.set_up_azure_monitor_profile(mc)
        # set up AI toolchain operator
        mc = self.set_up_ai_toolchain_operator(mc)
        # set up for azure container storage
        mc = self.set_up_azure_container_storage(mc)
        # set up node provisioning profile
        mc = self.set_up_node_provisioning_profile(mc)
        mc = self.set_up_azure_managed_lustre(mc)
        # set up node disruption policy
        mc = self.set_up_node_disruption_policy(mc)
        # set up agentpool profile ssh access
        mc = self.set_up_agentpool_profile_ssh_access(mc)
        # set up bootstrap profile
        mc = self.set_up_bootstrap_profile(mc)
        # set up control plane scaling profile
        mc = self.set_up_control_plane_scaling_profile(mc)
        # set up static egress gateway profile
        mc = self.set_up_static_egress_gateway(mc)
        # set up health monitor profile
        mc = self.set_up_health_monitor_profile(mc)
        # set up imds restriction(a property in network profile)
        mc = self.set_up_imds_restriction(mc)
        # set up upgrade gate settings
        mc = self.set_up_upgrade_gate_settings(mc)
        # set up user-defined scheduler configuration for kube-scheduler upstream
        mc = self.set_up_upstream_kubescheduler_user_configuration(mc)
        # Set up hosted components. Managed System Pool creation already skipped
        # synthesizing the default agent pool in set_up_agentpool_profile.
        mc = self.set_up_enable_hosted_components(mc)

        # validate the azure cli core version
        self.verify_cli_core_version()

        # DO NOT MOVE: keep this at the bottom, restore defaults
        mc = self._restore_defaults_in_mc(mc)
        return mc

    def verify_cli_core_version(self):
        from azure.cli.core import __version__ as core_version
        monitor_options_specified = False
        # in case in a super old version, the options are not available
        try:
            monitor_options_specified = any(
                (
                    self.context.get_ampls_resource_id(),
                    self.context.get_enable_high_log_scale_mode(),
                )
            )
        except Exception as ex:  # pylint: disable=broad-except
            logger.debug("failed to get the value of monitor_options: %s", ex)
            monitor_options_specified = any(
                (
                    self.__raw_parameters.get("ampls_resource_id"),
                    self.__raw_parameters.get("enable_high_log_scale_mode"),
                )
            )
        finally:
            if monitor_options_specified and (
                core_version < "2.63.0" and
                not check_is_azure_cli_core_editable_installed()
            ):
                raise ArgumentUsageError(
                    f"The --ampls-resource-id and --enable-high-log-scale-mode options are only available in Azure CLI "
                    f"version 2.63.0 and later. Your current Azure CLI version is {core_version}. Please upgrade your "
                    "Azure CLI."
                )

    def check_is_postprocessing_required(self, mc: ManagedCluster) -> bool:
        """Helper function to check if postprocessing is required after sending a PUT request to create the cluster.

        :return: bool
        """
        # some addons require post cluster creation role assigment
        monitoring_addon_enabled = self.context.get_intermediate("monitoring_addon_enabled", default_value=False)
        ingress_appgw_addon_enabled = self.context.get_intermediate("ingress_appgw_addon_enabled", default_value=False)
        virtual_node_addon_enabled = self.context.get_intermediate("virtual_node_addon_enabled", default_value=False)
        azuremonitormetrics_addon_enabled = self.context.get_intermediate(
            "azuremonitormetrics_addon_enabled",
            default_value=False
        )
        enable_managed_identity = self.context.get_enable_managed_identity()
        attach_acr = self.context.get_attach_acr()
        need_grant_vnet_permission_to_cluster_identity = self.context.get_intermediate(
            "need_post_creation_vnet_permission_granting", default_value=False
        )
        enable_azure_container_storage = self.context.get_intermediate(
            "enable_azure_container_storage",
            default_value=False
        )
        enable_distributed_accelerator = self.context.get_intermediate(
            "enable_distributed_accelerator",
            default_value=False
        )
        enable_backup = self.context.raw_param.get("enable_backup", False)

        # pylint: disable=too-many-boolean-expressions
        if (
            monitoring_addon_enabled or
            ingress_appgw_addon_enabled or
            virtual_node_addon_enabled or
            azuremonitormetrics_addon_enabled or
            (enable_managed_identity and attach_acr) or
            need_grant_vnet_permission_to_cluster_identity or
            enable_azure_container_storage or
            enable_distributed_accelerator or
            self.context.get_intermediate("enable_azure_managed_lustre", default_value=False) or
            enable_backup
        ):
            return True
        return False

    # pylint: disable=unused-argument
    def immediate_processing_after_request(self, mc: ManagedCluster) -> None:
        """Immediate processing performed when the cluster has not finished creating after a PUT request to the cluster
        has been sent.

        :return: None
        """
        # vnet
        need_grant_vnet_permission_to_cluster_identity = self.context.get_intermediate(
            "need_post_creation_vnet_permission_granting", default_value=False
        )
        if need_grant_vnet_permission_to_cluster_identity:
            # Grant vnet permission to system assigned identity RIGHT AFTER the cluster is put, this operation can
            # reduce latency for the role assignment take effect
            instant_cluster = self.client.get(self.context.get_resource_group_name(), self.context.get_name())
            # Determine the scopes to grant: base behavior uses --vnet-subnet-id only; BYO VNet HOBO
            # uses the three HOBO subnets stashed by process_add_role_assignment_for_vnet_subnet.
            # Iterate a list so both classic and HOBO cases share the same code path.
            scopes = []
            vnet_subnet_id = self.context.get_vnet_subnet_id()
            if vnet_subnet_id:
                scopes.append(vnet_subnet_id)
            hosted_system_subnets = self.context.get_intermediate(
                "byo_hosted_system_subnets_pending_grant", default_value=[]
            )
            for subnet in hosted_system_subnets or []:
                if subnet and subnet not in scopes:
                    scopes.append(subnet)
            for scope in scopes:
                if not self.context.external_functions.add_role_assignment(
                    self.cmd,
                    "Network Contributor",
                    instant_cluster.identity.principal_id,
                    scope=scope,
                    is_service_principal=False,
                ):
                    logger.warning(
                        "Could not create a role assignment for subnet %s. "
                        "Are you an Owner on this subscription?",
                        scope,
                    )

    # pylint: disable=too-many-locals,too-many-branches
    def postprocessing_after_mc_created(self, cluster: ManagedCluster) -> None:
        self._postprocessing_before_lustre(cluster)
        if self.context.get_intermediate("enable_azure_managed_lustre", default_value=False):
            try:
                validate_azure_managed_lustre_node_compatibility(
                    self.cmd, cluster,
                    vm_sku_architectures=self.context.get_intermediate("lustre_vm_sku_architectures"),
                )
                self.context.external_functions.perform_enable_azure_managed_lustre(
                    self.cmd, self.context.get_resource_group_name(), self.context.get_name()
                )
            except (CLIError, AzureError):
                logger.error("The cluster request succeeded, but Azure Managed Lustre enablement failed.")
                raise

    def _postprocessing_before_lustre(self, cluster: ManagedCluster) -> None:
        """Postprocessing performed after the cluster is created.

        :return: None
        """
        # monitoring addon
        monitoring_addon_enabled = self.context.get_intermediate("monitoring_addon_enabled", default_value=False)
        if monitoring_addon_enabled:
            # On create there is no pre-existing addon, so the requested auth mode is authoritative.
            # get_enable_msi_auth_for_monitoring already returns True for --enable-azure-monitor-logs.
            aad_route = self.context.get_enable_msi_auth_for_monitoring()
            if not aad_route:
                # add cluster spn/msi Monitoring Metrics Publisher role assignment to publish metrics to MDM
                # mdm metrics is supported only in azure public cloud, so add the role assignment only in this cloud
                cloud_name = self.cmd.cli_ctx.cloud.name
                if cloud_name.lower() == "azurecloud":
                    cluster_resource_id = resource_id(
                        subscription=self.context.get_subscription_id(),
                        resource_group=self.context.get_resource_group_name(),
                        namespace="Microsoft.ContainerService",
                        type="managedClusters",
                        name=self.context.get_name(),
                    )
                    self.context.external_functions.add_monitoring_role_assignment(
                        cluster, cluster_resource_id, self.cmd
                    )
            elif self._should_create_dcra():
                addon_consts = self.context.get_addon_consts()
                monitoring_profile = _build_monitoring_addon_shim(cluster, self.models, addon_consts)
                if monitoring_profile:
                    self.context.external_functions.ensure_container_insights_for_monitoring(
                        self.cmd,
                        monitoring_profile,
                        self.context.get_subscription_id(),
                        self.context.get_resource_group_name(),
                        self.context.get_name(),
                        self.context.get_location(),
                        remove_monitoring=False,
                        aad_route=self.context.get_enable_msi_auth_for_monitoring(),
                        create_dcr=True,
                        create_dcra=True,
                        enable_syslog=self.context.get_enable_syslog(),
                        data_collection_settings=self.context.get_data_collection_settings(),
                        is_private_cluster=self.context.get_enable_private_cluster(),
                        ampls_resource_id=self.context.get_ampls_resource_id(),
                        enable_high_log_scale_mode=self.context.get_enable_high_log_scale_mode(),
                    )

        # Handle monitoring addon postprocessing (disable case) - same logic as aks_disable_addons
        monitoring_addon_disable_postprocessing_required = self.context.get_intermediate(
            "monitoring_addon_disable_postprocessing_required", default_value=False
        )

        if monitoring_addon_disable_postprocessing_required:
            addon_consts = self.context.get_addon_consts()

            # Get the current cluster state to check config before it was disabled
            current_cluster = self.client.get(self.context.get_resource_group_name(), self.context.get_name())
            monitoring_profile = _build_monitoring_addon_shim(current_cluster, self.models, addon_consts)

            if monitoring_profile:
                try:
                    self.context.external_functions.ensure_container_insights_for_monitoring(
                        self.cmd,
                        monitoring_profile,
                        self.context.get_subscription_id(),
                        self.context.get_resource_group_name(),
                        self.context.get_name(),
                        self.context.get_location(),
                        remove_monitoring=True,
                        aad_route=_is_monitoring_aad_auth(current_cluster, addon_consts),
                        create_dcr=False,
                        create_dcra=True,
                        enable_syslog=False,
                        data_collection_settings=None,
                        ampls_resource_id=None,
                        enable_high_log_scale_mode=False
                    )
                except TypeError:
                    pass

        # ingress appgw addon
        ingress_appgw_addon_enabled = self.context.get_intermediate("ingress_appgw_addon_enabled", default_value=False)
        if ingress_appgw_addon_enabled:
            self.context.external_functions.add_ingress_appgw_addon_role_assignment(cluster, self.cmd)

        # virtual node addon
        virtual_node_addon_enabled = self.context.get_intermediate("virtual_node_addon_enabled", default_value=False)
        if virtual_node_addon_enabled:
            self.context.external_functions.add_virtual_node_role_assignment(
                self.cmd, cluster, self.context.get_vnet_subnet_id()
            )

        # attach acr
        enable_managed_identity = self.context.get_enable_managed_identity()
        attach_acr = self.context.get_attach_acr()
        if enable_managed_identity and attach_acr:
            # Attach ACR to cluster enabled managed identity
            if cluster.identity_profile is None or cluster.identity_profile["kubeletidentity"] is None:
                logger.warning(
                    "Your cluster is successfully created, but we failed to attach "
                    "acr to it, you can manually grant permission to the identity "
                    "named <ClUSTER_NAME>-agentpool in MC_ resource group to give "
                    "it permission to pull from ACR."
                )
            else:
                kubelet_identity_object_id = cluster.identity_profile["kubeletidentity"].object_id
                self.context.external_functions.ensure_aks_acr(
                    self.cmd,
                    assignee=kubelet_identity_object_id,
                    acr_name_or_id=attach_acr,
                    subscription_id=self.context.get_subscription_id(),
                    is_service_principal=False,
                )

        # azure monitor metrics addon (v2)
        azuremonitormetrics_addon_enabled = self.context.get_intermediate(
            "azuremonitormetrics_addon_enabled",
            default_value=False
        )
        if azuremonitormetrics_addon_enabled:
            # Create the DC* objects, AMW, recording rules and grafana link here
            self.context.external_functions.ensure_azure_monitor_profile_prerequisites(
                self.cmd,
                self.context.get_subscription_id(),
                self.context.get_resource_group_name(),
                self.context.get_name(),
                self.context.get_location(),
                self.__raw_parameters,
                self.context.get_disable_azure_monitor_metrics(),
                True
            )

        # enable azure container storage
        enable_azure_container_storage = self.context.get_intermediate("enable_azure_container_storage")
        container_storage_version = self.context.get_intermediate("container_storage_version")

        # enable distributed accelerator (independent of the storage pool flow)
        enable_distributed_accelerator = self.context.get_intermediate(
            "enable_distributed_accelerator"
        )
        if enable_distributed_accelerator:
            self.context.external_functions.perform_enable_distributed_accelerator(
                self.cmd,
                self.context.get_resource_group_name(),
                self.context.get_name(),
                False,
                is_called_from_extension=True,
            )

        if enable_azure_container_storage:
            if container_storage_version is not None and container_storage_version == CONST_ACSTOR_VERSION_V1:
                if cluster.identity_profile is None or cluster.identity_profile["kubeletidentity"] is None:
                    logger.warning(
                        "Unexpected error getting kubelet's identity for the cluster. "
                        "Unable to perform the azure container storage operation."
                    )
                    return

                # Get the node_resource_group from the cluster object since
                # `mc` in `context` still doesn't have the updated node_resource_group.
                if cluster.node_resource_group is None:
                    logger.warning(
                        "Unexpected error getting cluster's node resource group. "
                        "Unable to perform the azure container storage operation."
                    )
                    return

                pool_name = self.context.raw_param.get("storage_pool_name")
                pool_type = self.context.raw_param.get(
                    "enable_azure_container_storage"
                )
                pool_option = self.context.raw_param.get("storage_pool_option")
                pool_sku = self.context.raw_param.get("storage_pool_sku")
                pool_size = self.context.raw_param.get("storage_pool_size")
                ephemeral_disk_volume_type = self.context.raw_param.get("ephemeral_disk_volume_type")
                ephemeral_disk_nvme_perf_tier = self.context.raw_param.get("ephemeral_disk_nvme_perf_tier")
                existing_ephemeral_disk_volume_type = self.context.get_intermediate(
                    "existing_ephemeral_disk_volume_type"
                )
                existing_ephemeral_nvme_perf_tier = self.context.get_intermediate(
                    "current_ephemeral_nvme_perf_tier"
                )
                kubelet_identity_object_id = cluster.identity_profile["kubeletidentity"].object_id
                node_resource_group = cluster.node_resource_group
                agent_pool_vm_sizes = []
                if len(cluster.agent_pool_profiles) > 0:
                    # Cluster creation has only 1 agentpool
                    agentpool_profile = cluster.agent_pool_profiles[0]
                    agent_pool_vm_sizes.append(agentpool_profile.vm_size)

                self.context.external_functions.perform_enable_azure_container_storage_v1(
                    self.cmd,
                    self.context.get_subscription_id(),
                    self.context.get_resource_group_name(),
                    self.context.get_name(),
                    node_resource_group,
                    kubelet_identity_object_id,
                    pool_name,
                    pool_type,
                    pool_size,
                    pool_sku,
                    pool_option,
                    agent_pool_vm_sizes,
                    ephemeral_disk_volume_type,
                    ephemeral_disk_nvme_perf_tier,
                    True,
                    existing_ephemeral_disk_volume_type,
                    existing_ephemeral_nvme_perf_tier,
                    is_called_from_extension=True,
                )
            else:
                self.context.external_functions.perform_azure_container_storage_update(
                    self.cmd,
                    self.context.get_resource_group_name(),
                    self.context.get_name(),
                    enable_azure_container_storage,
                    is_called_from_extension=True,
                )

        # Add role assignments for automatic sku
        if cluster.sku is not None and cluster.sku.name == "Automatic":
            try:
                user = get_graph_client(self.cmd.cli_ctx).signed_in_user_get()
            except Exception as e:  # pylint: disable=broad-except
                logger.warning("Could not get signed in user: %s", str(e))
            else:
                # signed_in_user_get() calls Graph /me, which only succeeds for a delegated
                # (interactive) user; service principal / managed identity logins raise GraphError
                # and are handled by the except branch above. So the assignee here is always a User.
                self.context.external_functions.add_role_assignment_executor(  # type: ignore # pylint: disable=protected-access
                    self.cmd,
                    "Azure Kubernetes Service RBAC Cluster Admin",
                    user["id"],
                    scope=cluster.id,
                    resolve_assignee=False,
                    assignee_principal_type="User",
                )

        # Enable Azure Backup for the AKS cluster (delegates to dataprotection extension)
        if self.context.raw_param.get("enable_backup", False):
            self.context.external_functions.enable_aks_backup(
                self.cmd,
                self.context.get_resource_group_name(),
                self.context.get_name(),
                self.context.raw_param.get("backup_strategy"),
                self.context.raw_param.get("backup_configuration_file"),
                self.context.raw_param.get("yes", False),
            )

    def put_mc(self, mc: ManagedCluster) -> ManagedCluster:
        etag, match_condition = _get_etag_match_condition(
            self.context.get_if_match(), self.context.get_if_none_match()
        )
        if self.check_is_postprocessing_required(mc):
            # send request
            poller = self.client.begin_create_or_update(
                resource_group_name=self.context.get_resource_group_name(),
                resource_name=self.context.get_name(),
                parameters=mc,
                etag=etag,
                match_condition=match_condition,
                headers=self.context.get_aks_custom_headers(),
            )
            self.immediate_processing_after_request(mc)
            # poll until the result is returned
            cluster = LongRunningOperation(self.cmd.cli_ctx)(poller)
            self.postprocessing_after_mc_created(cluster)
        else:
            cluster = sdk_no_wait(
                self.context.get_no_wait(),
                self.client.begin_create_or_update,
                resource_group_name=self.context.get_resource_group_name(),
                resource_name=self.context.get_name(),
                parameters=mc,
                etag=etag,
                match_condition=match_condition,
                headers=self.context.get_aks_custom_headers(),
            )
        return cluster

    def _should_create_dcra(self) -> bool:
        """Return True if any flag that triggers a DCRA/DCR create or update was provided."""
        params = self.context.raw_param
        return (
            params.get("enable_addons") is not None or
            params.get("enable_azure_monitor_logs") is not None or
            self._is_cnl_or_hlsm_changing()
        )

    def _is_cnl_or_hlsm_changing(self) -> bool:
        """Return True if any CNL or High Log Scale Mode enable flag was provided."""
        params = self.context.raw_param
        return (
            params.get("enable_container_network_logs") is not None or
            params.get("enable_retina_flow_logs") is not None or
            params.get("enable_high_log_scale_mode") is not None
        )


class AKSPreviewManagedClusterUpdateDecorator(AKSManagedClusterUpdateDecorator):
    def __init__(
        self, cmd: AzCliCommand, client: ContainerServiceClient, raw_parameters: Dict, resource_type: ResourceType
    ):
        self.__raw_parameters = raw_parameters
        super().__init__(cmd, client, raw_parameters, resource_type)

    def update_managed_system_pools(self, mc: ManagedCluster) -> ManagedCluster:
        """Update ManagedSystem agent pools to only include name, mode, and type fields.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        if mc.agent_pool_profiles is None:
            return mc
        for agentpool in mc.agent_pool_profiles:
            # Check if agentpool is in ManagedSystem mode and handle special case
            if agentpool.mode != CONST_NODEPOOL_MODE_MANAGEDSYSTEM:
                continue
            reset_agentpool_to_name_and_mode(
                agentpool, CONST_NODEPOOL_MODE_MANAGEDSYSTEM
            )
        return mc

    def init_models(self) -> None:
        """Initialize an AKSManagedClusterModels object to store the models.

        :return: None
        """
        self.models = AKSPreviewManagedClusterModels(self.cmd, self.resource_type)

    def init_context(self) -> None:
        """Initialize an AKSManagedClusterContext object to store the context in the process of assemble the
        ManagedCluster object.

        :return: None
        """
        self.context = AKSPreviewManagedClusterContext(
            self.cmd, AKSManagedClusterParamDict(self.__raw_parameters), self.models, DecoratorMode.UPDATE
        )

    def init_agentpool_decorator_context(self) -> None:
        """Initialize an AKSAgentPoolAddDecorator object to assemble the AgentPool profile.

        :return: None
        """
        self.agentpool_decorator = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd, self.client, self.__raw_parameters, self.resource_type, self.agentpool_decorator_mode
        )
        self.agentpool_context = self.agentpool_decorator.context
        self.context.attach_agentpool_context(self.agentpool_context)

    def get_special_parameter_default_value_pairs_list(self) -> List[Tuple[Any, Any]]:
        """Get a list of special parameter value and its corresponding default value pairs.
        :return: list of tuples
        """
        return [
            (self.context.get_cluster_autoscaler_profile(), None),
            (self.context.get_api_server_authorized_ip_ranges(), None),
            (self.context.get_nodepool_labels(), None),
            (self.context.get_nodepool_taints(), None),
            (self.context.get_nodepool_initialization_taints(), None),
            (self.context.raw_param.get("upgrade_settings"), None),
            (self.context.get_load_balancer_managed_outbound_ip_count(), None),
            (self.context.get_load_balancer_managed_outbound_ipv6_count(), None),
            (self.context.get_load_balancer_outbound_ports(), None),
            (self.context.get_nat_gateway_managed_outbound_ip_count(), None),
            (self.context.get_nat_gateway_managed_outbound_ipv6_count(), None),
            (self.context.get_nat_gateway_outbound_ip_ids(), None),
            (self.context.get_nat_gateway_outbound_ip_prefix_ids(), None),
            (self.context.raw_param.get("enable_high_log_scale_mode"), None),
            (self.context.raw_param.get("enable_syslog"), None),
        ]

    def check_raw_parameters(self):
        """Helper function to check whether any parameters are set.

        Note: Overwritten in aks-preview to add special handling for extra default values.

        If the values of all the parameters are the default values, the command execution will be terminated early and
        raise a RequiredArgumentMissingError. Neither the request to fetch or update the ManagedCluster object will be
        sent.

        :return: None
        """
        # exclude some irrelevant or mandatory parameters
        excluded_keys = ("cmd", "client", "resource_group_name", "name")
        # check whether the remaining parameters are set
        # the default "falsy" value will be considered as not set (e.g., None, "", [], {}, 0)
        is_changed = any(v for k, v in self.context.raw_param.items() if k not in excluded_keys)

        # special cases
        # Some parameters support using "falsy" value to update/remove previously set values.
        # In this case, we need to declare the expected value pair in `get_special_parameter_default_value_pairs_list`.`
        is_different_from_special_default = False
        for pair in self.get_special_parameter_default_value_pairs_list():
            if pair[0] != pair[1]:
                is_different_from_special_default = True
                break
        if is_changed or is_different_from_special_default:
            return

        reconcile_prompt = 'no argument specified to update would you like to reconcile to current settings?'
        if prompt_y_n(reconcile_prompt, default="n"):
            return

        option_names = sorted([
            f'"{format_parameter_name_to_option_name(x)}"'
            for x in self.context.raw_param.keys()
            if x not in excluded_keys
        ])
        error_msg = f"Please specify one or more of {' or '.join(option_names)}."
        raise RequiredArgumentMissingError(error_msg)

    def update_agentpool_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Update agentpool profile for the ManagedCluster object.

        Preview override to handle empty agent_pool_profiles gracefully.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        # Managed System Pool clusters manage the system pool server-side. Do not
        # treat a user pool as the CLI-managed default pool during a generic update.
        if mc.hosted_system_profile and mc.hosted_system_profile.enabled:
            return mc

        if not mc.agent_pool_profiles:
            raise UnknownError(
                "Encounter an unexpected error while getting agent pool profiles from the cluster in the process of "
                "updating agentpool profile."
            )

        # Call preview agentpool decorator method instead of default
        agentpool_profile = self.agentpool_decorator.update_agentpool_profile_preview(mc.agent_pool_profiles)
        mc.agent_pool_profiles[0] = agentpool_profile

        # Update nodepool labels for all nodepools
        nodepool_labels = self.context.get_nodepool_labels()
        if nodepool_labels is not None:
            for agent_profile in mc.agent_pool_profiles:
                agent_profile.node_labels = nodepool_labels

        # Update nodepool taints for all nodepools
        nodepool_taints = self.context.get_nodepool_taints()
        if nodepool_taints is not None:
            for agent_profile in mc.agent_pool_profiles:
                agent_profile.node_taints = nodepool_taints
        return mc

    def update_network_profile(self, mc: ManagedCluster) -> ManagedCluster:
        self._ensure_mc(mc)

        ip_families = self.context.get_ip_families()
        if ip_families:
            mc.network_profile.ip_families = ip_families

        self.update_network_plugin_settings(mc)

        loadbalancer_sku = self.context.get_load_balancer_sku()
        if loadbalancer_sku:
            mc.network_profile.load_balancer_sku = loadbalancer_sku
        return mc

    def update_network_plugin_settings(self, mc: ManagedCluster) -> ManagedCluster:
        """Update network plugin settings of network profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        # TODO: replace protected access with public access
        network_plugin = self.context._get_network_plugin()  # pylint: disable=protected-access
        if network_plugin:
            mc.network_profile.network_plugin = network_plugin

        network_plugin_mode = self.context.get_network_plugin_mode()
        if network_plugin_mode:
            mc.network_profile.network_plugin_mode = network_plugin_mode

        network_dataplane = self.context.get_network_dataplane()
        if network_dataplane:
            mc.network_profile.network_dataplane = network_dataplane

        pod_cidr = self.context.get_pod_cidr()
        if pod_cidr:
            mc.network_profile.pod_cidr = pod_cidr

        network_policy = self.context.get_network_policy()
        if network_policy:
            mc.network_profile.network_policy = network_policy
        elif network_dataplane == CONST_NETWORK_DATAPLANE_CILIUM:
            # force network_policy to "cilium" when network_dataplane is "cilium" to pass validation in aks rp
            # this was needed because api version 2023-08-02preview introduced --network-policy=none
            # without forcing network_policy to "cilium" here, when upgrading to cilium without specifying
            # --network-policy, it will be set to none by default and validation in aks rp will fail.
            mc.network_profile.network_policy = CONST_NETWORK_POLICY_CILIUM

        return mc

    def update_acns_in_network_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Update acns of network profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        acns = None
        (acns_enabled, acns_observability_enabled,
            acns_security_enabled, acns_perf_enabled) = self.context.get_acns_enablement()
        acns_advanced_networkpolicies = self.context.get_acns_advanced_networkpolicies()
        acns_transit_encryption_type = self.context.get_acns_transit_encryption_type()
        acns_datapath_acceleration_mode = self.context.get_acns_datapath_acceleration_mode()
        if acns_enabled is not None:
            acns = self.models.AdvancedNetworking(
                enabled=acns_enabled,
            )
            if acns_observability_enabled is not None:
                acns.observability = self.models.AdvancedNetworkingObservability(
                    enabled=acns_observability_enabled,
                )
            if acns_security_enabled is not None:
                acns.security = self.models.AdvancedNetworkingSecurity(
                    enabled=acns_security_enabled,
                )
            if acns_advanced_networkpolicies is not None:
                if acns.security is None:
                    acns.security = self.models.AdvancedNetworkingSecurity(
                        advanced_network_policies=acns_advanced_networkpolicies
                    )
                else:
                    acns.security.advanced_network_policies = acns_advanced_networkpolicies
            if acns_transit_encryption_type is not None:
                if acns.security is None:
                    acns.security = self.models.AdvancedNetworkingSecurity()
                if acns.security.transit_encryption is None:
                    acns.security.transit_encryption = self.models.AdvancedNetworkingSecurityTransitEncryption()
                acns.security.transit_encryption.type = acns_transit_encryption_type
            if acns_perf_enabled is not None:
                acns.performance = self.models.AdvancedNetworkingPerformance(
                    acceleration_mode=acns_datapath_acceleration_mode,
                )
            elif not acns_enabled:
                acns.performance = self.models.AdvancedNetworkingPerformance(
                    acceleration_mode=CONST_ACNS_DATAPATH_ACCELERATION_MODE_NONE,
                )
            elif mc.network_profile.advanced_networking is not None:
                acns.performance = mc.network_profile.advanced_networking.performance
            mc.network_profile.advanced_networking = acns
        return mc

    def update_monitoring_profile_flow_logs(self, mc: ManagedCluster) -> ManagedCluster:
        """Update monitor profile for the ManagedCluster object for flow logs.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        # Do not call super() — the base class HLSM validation does not handle
        # preview-specific flags (--enable-azure-monitor-logs, --enable-addons monitoring).

        # Trigger validation for high log scale mode when container network logs are enabled.
        # This ensures proper error messages are raised before cluster update if the user
        # explicitly disables high log scale mode while enabling container network logs.
        if self.context.raw_param.get("enable_container_network_logs") or \
           self.context.raw_param.get("enable_retina_flow_logs"):
            self.context.get_enable_high_log_scale_mode()

        container_network_logs_enabled = self.context.get_container_network_logs(mc)
        if container_network_logs_enabled is not None:
            # Written on the AMP profile rather than the legacy omsagent config key. This runs in
            # addition to _setup_azure_monitor_logs because either may execute first depending on
            # the order the base class invokes them; both write the same value.
            self._ensure_container_insights(mc).container_network_logs = (
                CONST_CONTAINER_NETWORK_LOGS_ENABLED
                if container_network_logs_enabled
                else CONST_CONTAINER_NETWORK_LOGS_DISABLED
            )

        # When enabling CNL, the DCR must be updated to add the high-scale stream.
        # Set the postprocessing intermediate so that the update path calls ensure_container_insights.
        if self.context.raw_param.get("enable_container_network_logs") or \
           self.context.raw_param.get("enable_retina_flow_logs"):
            self.context.set_intermediate("monitoring_addon_postprocessing_required", True, overwrite_exists=True)

        # When --enable-high-log-scale-mode is passed standalone on the update path, validate that
        # monitoring with MSI auth is already enabled, then trigger the DCR update via postprocessing.
        enable_high_log_scale_mode = self.context.raw_param.get("enable_high_log_scale_mode")
        if enable_high_log_scale_mode is True:
            # Check if monitoring is being enabled in the same command
            enable_azure_monitor_logs = self.context.raw_param.get("enable_azure_monitor_logs")
            enable_addons = self.context.raw_param.get("enable_addons")
            monitoring_being_enabled = (
                enable_azure_monitor_logs or
                (enable_addons and "monitoring" in enable_addons)
            )

            if not monitoring_being_enabled:
                # Only validate existing state when not enabling monitoring simultaneously.
                addon_consts = self.context.get_addon_consts()

                if not _is_monitoring_enabled_on_mc(mc, addon_consts):
                    raise RequiredArgumentMissingError(
                        "--enable-high-log-scale-mode requires Azure Monitor logs to be enabled on the "
                        "cluster. Please enable it first with --enable-azure-monitor-logs or "
                        "--enable-addons monitoring."
                    )

                # High log scale mode needs a DCR, which only exists for managed-identity auth.
                # The auth mode must be read off the omsagent addon: the RP mirrors legacy
                # shared-key clusters into the AMP profile, so an enabled containerInsights
                # profile does not by itself mean the agent authenticates with managed identity.
                if not _is_monitoring_aad_auth(mc, addon_consts):
                    raise RequiredArgumentMissingError(
                        "--enable-high-log-scale-mode requires MSI authentication to be enabled "
                        "for the monitoring addon. Please enable it with --enable-msi-auth-for-monitoring."
                    )

            self.context.set_intermediate("monitoring_addon_postprocessing_required", True, overwrite_exists=True)

        elif enable_high_log_scale_mode is False:
            # Check if CNL is already enabled on the cluster — cannot disable HLSM while CNL is on
            if _is_container_network_logs_enabled_on_mc(mc, self.context.get_addon_consts()):
                raise MutuallyExclusiveArgumentError(
                    "Cannot explicitly disable --enable-high-log-scale-mode while "
                    "container network logs are enabled on the cluster. "
                    "Please disable container network logs first with --disable-container-network-logs."
                )
            self.context.set_intermediate("monitoring_addon_postprocessing_required", True, overwrite_exists=True)

        return mc

    def update_azure_managed_lustre(self, mc: ManagedCluster) -> ManagedCluster:
        self._ensure_mc(mc)
        enable = self.context.raw_param.get("enable_azure_managed_lustre", False)
        disable = self.context.raw_param.get("disable_azure_managed_lustre", False)
        validate_azure_managed_lustre_params(enable, disable)
        if enable or disable:
            if enable:
                validate_no_other_lustre_installation(
                    self.cmd, self.context.get_resource_group_name(), self.context.get_name()
                )
            extension = get_installed_azure_managed_lustre_extension(
                self.cmd, self.context.get_resource_group_name(), self.context.get_name()
            )
            installed = extension is not None
            validate_azure_managed_lustre_params(enable, disable, installed)
            if enable and installed:
                enable = should_install_azure_managed_lustre_extension(extension)
            elif enable:
                requested_mc = copy.deepcopy(mc)
                nodepool_taints = self.context.get_nodepool_taints()
                if nodepool_taints is not None:
                    for pool in requested_mc.agent_pool_profiles or []:
                        pool.node_taints = nodepool_taints
                provisioning_mode = self.context.get_node_provisioning_mode()
                if provisioning_mode is not None:
                    if requested_mc.node_provisioning_profile is None:
                        requested_mc.node_provisioning_profile = self.models.ManagedClusterNodeProvisioningProfile()
                    requested_mc.node_provisioning_profile.mode = provisioning_mode
                validate_azure_managed_lustre_node_compatibility(self.cmd, requested_mc)
            if disable and not self.context.get_yes():
                if not prompt_y_n(CONST_AMLFS_TEARDOWN_CONFIRMATION, default="n"):
                    raise DecoratorEarlyExitException()
            self.context.set_intermediate("enable_azure_managed_lustre", enable, overwrite_exists=True)
            self.context.set_intermediate("disable_azure_managed_lustre", disable, overwrite_exists=True)
        return mc

    def fetch_mc(self) -> ManagedCluster:
        mc = super().fetch_mc()
        # The base controller can change ACR roles and monitoring resources immediately after fetching.
        return self.update_azure_managed_lustre(mc)

    # pylint: disable=too-many-statements,too-many-locals,too-many-branches
    def update_azure_container_storage(self, mc: ManagedCluster) -> ManagedCluster:
        """Update azure container storage for the Managed Cluster object
        :return: ManagedCluster
        """
        self._ensure_mc(mc)

        # check if we are trying to enable container storage v1
        enable_azure_container_storage_param = self.context.raw_param.get("enable_azure_container_storage")
        disable_azure_container_storage_param = self.context.raw_param.get("disable_azure_container_storage")
        container_storage_version = self.context.raw_param.get("container_storage_version")

        if disable_azure_container_storage_param is not None and container_storage_version is not None:
            raise InvalidArgumentValueError(
                'The --container-storage-version parameter is not required when disabling Azure Container Storage.'
                ' Please remove this parameter and try again.'
            )
        # pylint: disable=too-many-nested-blocks
        if enable_azure_container_storage_param is not None or disable_azure_container_storage_param is not None:
            from azext_aks_preview.azurecontainerstorage._helpers import (
                is_distributed_accelerator_requested,
                should_delete_extension,
                get_container_storage_extension_installed,
            )

            # Distributed accelerator is enabled/disabled independently of the storage
            # pool flow. Disable happens explicitly (`distributedAccelerator`) or
            # implicitly on a full teardown (bare `--disable...` or `all`).
            dc_enable_requested = is_distributed_accelerator_requested(enable_azure_container_storage_param)
            dc_disable_requested_explicit = is_distributed_accelerator_requested(disable_azure_container_storage_param)
            disable_all_or_flag = should_delete_extension(disable_azure_container_storage_param)

            if dc_enable_requested or dc_disable_requested_explicit or disable_all_or_flag:
                if enable_azure_container_storage_param is not None and \
                        disable_azure_container_storage_param is not None:
                    raise MutuallyExclusiveArgumentError(
                        'Conflicting flags. Cannot set --enable-azure-container-storage '
                        'and --disable-azure-container-storage together.'
                    )

                try:
                    is_distributed_accelerator_installed, _ = get_container_storage_extension_installed(
                        self.cmd,
                        self.context.get_resource_group_name(),
                        self.context.get_name(),
                        CONST_DISTRIBUTED_ACCELERATOR_EXT_INSTALLATION_NAME,
                        expected_extension_type=CONST_DISTRIBUTED_ACCELERATOR_K8S_EXTENSION_NAME,
                    )
                except Exception as ex:
                    raise UnknownError(
                        f"An error occurred while checking if distributed accelerator "
                        f"is installed on the cluster: {str(ex)}"
                    ) from ex

                storage_pool_name = self.context.raw_param.get("storage_pool_name")
                pool_sku = self.context.raw_param.get("storage_pool_sku")
                pool_option = self.context.raw_param.get("storage_pool_option")
                pool_size = self.context.raw_param.get("storage_pool_size")
                nodepool_list = self.context.raw_param.get("azure_container_storage_nodepools")

                if dc_enable_requested:
                    from azext_aks_preview.azurecontainerstorage._validators import (
                        validate_enable_distributed_accelerator_params,
                    )
                    validate_enable_distributed_accelerator_params(
                        enable_azure_container_storage_param,
                        is_distributed_accelerator_installed,
                        storage_pool_name,
                        pool_sku,
                        pool_option,
                        pool_size,
                        self.context.raw_param.get("ephemeral_disk_volume_type"),
                        self.context.raw_param.get("ephemeral_disk_nvme_perf_tier"),
                        nodepool_list,
                        self.context.raw_param.get("container_storage_version"),
                    )
                    self.context.set_intermediate(
                        "enable_distributed_accelerator", True, overwrite_exists=True
                    )
                elif dc_disable_requested_explicit:
                    from azext_aks_preview.azurecontainerstorage._validators import (
                        validate_disable_distributed_accelerator_params,
                    )
                    validate_disable_distributed_accelerator_params(
                        disable_azure_container_storage_param,
                        is_distributed_accelerator_installed,
                        storage_pool_name,
                        pool_sku,
                        pool_option,
                        pool_size,
                        self.context.raw_param.get("ephemeral_disk_volume_type"),
                        self.context.raw_param.get("ephemeral_disk_nvme_perf_tier"),
                        nodepool_list,
                        self.context.raw_param.get("container_storage_version"),
                    )
                    self.context.set_intermediate(
                        "disable_distributed_accelerator", True, overwrite_exists=True
                    )
                elif disable_all_or_flag and is_distributed_accelerator_installed:
                    # Bare `--disable...` / `all` also tears down distributed accelerator.
                    self.context.set_intermediate(
                        "disable_distributed_accelerator", True, overwrite_exists=True
                    )

                self.context.set_intermediate(
                    "is_distributed_accelerator_installed", is_distributed_accelerator_installed, overwrite_exists=True
                )

                # Explicit distributed accelerator operations do not touch the storage
                # pool flow.
                if dc_enable_requested or dc_disable_requested_explicit:
                    return mc

                # For a bare/all disable, only continue into the storage pool
                # disable flow if a storage extension (v1 or v2) is installed.
                try:
                    is_storage_v1_installed, _ = get_container_storage_extension_installed(
                        self.cmd,
                        self.context.get_resource_group_name(),
                        self.context.get_name(),
                        CONST_ACSTOR_V1_EXT_INSTALLATION_NAME,
                    )
                    is_storage_v2_installed, _ = get_container_storage_extension_installed(
                        self.cmd,
                        self.context.get_resource_group_name(),
                        self.context.get_name(),
                        CONST_ACSTOR_EXT_INSTALLATION_NAME,
                    )
                except Exception as ex:
                    raise UnknownError(
                        f"An error occurred while checking if Azure Container Storage "
                        f"is installed on the cluster: {str(ex)}"
                    ) from ex
                if not (is_storage_v1_installed or is_storage_v2_installed):
                    # Distributed-cache-only cluster: teardown already queued,
                    # nothing more to disable.
                    if is_distributed_accelerator_installed:
                        # This bare/`all` teardown returns before the storage pool
                        # validation runs, so reject any storage pool scoping
                        # parameters that would otherwise be silently ignored.
                        from azext_aks_preview.azurecontainerstorage._validators import (
                            validate_disable_all_distributed_accelerator_params,
                        )
                        validate_disable_all_distributed_accelerator_params(
                            storage_pool_name,
                            pool_sku,
                            pool_option,
                            pool_size,
                            self.context.raw_param.get("ephemeral_disk_volume_type"),
                            self.context.raw_param.get("ephemeral_disk_nvme_perf_tier"),
                            nodepool_list,
                            container_storage_version,
                        )
                        return mc
                    raise InvalidArgumentValueError(
                        'Cannot disable Azure Container Storage as it could not be found on the cluster.'
                    )

            self.context.set_intermediate("container_storage_version", container_storage_version, overwrite_exists=True)

            enable_azure_container_storage_v1 = (
                enable_azure_container_storage_param is not None
                and container_storage_version == CONST_ACSTOR_VERSION_V1
            )

            # Check if we are trying to disable container storage v1
            from azext_aks_preview.azurecontainerstorage._helpers import (
                get_container_storage_extension_installed
            )
            try:
                is_container_storage_v1_extension_installed, _ = get_container_storage_extension_installed(
                    self.cmd,
                    self.context.get_resource_group_name(),
                    self.context.get_name(),
                    CONST_ACSTOR_V1_EXT_INSTALLATION_NAME,
                )
            except Exception as ex:
                raise UnknownError(
                    f"An error occurred while checking the version of Azure Container Storage"
                    f"extension installed on the cluster: {str(ex)}"
                ) from ex

            disable_azure_container_storage_v1 = (
                disable_azure_container_storage_param is not None
                and is_container_storage_v1_extension_installed
            )
            # pylint: disable=too-many-nested-blocks
            if enable_azure_container_storage_v1 or disable_azure_container_storage_v1:

                # read the azure container storage values passed
                enable_pool_type = self.context.raw_param.get("enable_azure_container_storage")
                disable_pool_type = self.context.raw_param.get("disable_azure_container_storage")
                enable_azure_container_storage = enable_pool_type is not None
                disable_azure_container_storage = disable_pool_type is not None
                nodepool_list = self.context.raw_param.get("azure_container_storage_nodepools")
                ephemeral_disk_volume_type = self.context.raw_param.get("ephemeral_disk_volume_type")
                ephemeral_disk_nvme_perf_tier = self.context.raw_param.get("ephemeral_disk_nvme_perf_tier")
                if enable_azure_container_storage and disable_azure_container_storage:
                    raise MutuallyExclusiveArgumentError(
                        'Conflicting flags. Cannot set --enable-azure-container-storage '
                        'and --disable-azure-container-storage together.'
                    )

                if (ephemeral_disk_volume_type is not None or ephemeral_disk_nvme_perf_tier is not None) and \
                        not enable_azure_container_storage:
                    params_defined_arr = []
                    if ephemeral_disk_volume_type is not None:
                        params_defined_arr.append('--ephemeral-disk-volume-type')
                    if ephemeral_disk_nvme_perf_tier is not None:
                        params_defined_arr.append('--ephemeral-disk-nvme-perf-tier')

                    params_defined = 'and '.join(params_defined_arr)
                    raise RequiredArgumentMissingError(
                        f'Cannot set {params_defined} without the parameter --enable-azure-container-storage.'
                    )

                # Require the agent pool profiles for azure container storage
                # operations. Raise exception if not found.
                if not mc.agent_pool_profiles:
                    raise UnknownError(
                        "Encounter an unexpected error while getting agent pool profiles from the cluster "
                        "in the process of updating agentpool profile."
                    )
                storagepool_name = self.context.raw_param.get("storage_pool_name")
                pool_option = self.context.raw_param.get("storage_pool_option")
                pool_sku = self.context.raw_param.get("storage_pool_sku")
                pool_size = self.context.raw_param.get("storage_pool_size")
                agentpool_details = {}
                from azext_aks_preview.azurecontainerstorage._helpers import (
                    get_extension_installed_and_cluster_configs_v1
                )
                try:
                    (
                        is_extension_installed,
                        is_azureDisk_enabled,
                        is_elasticSan_enabled,
                        is_ephemeralDisk_localssd_enabled,
                        is_ephemeralDisk_nvme_enabled,
                        current_core_value,
                        existing_ephemeral_disk_volume_type,
                        existing_perf_tier,
                    ) = get_extension_installed_and_cluster_configs_v1(
                        self.cmd,
                        self.context.get_resource_group_name(),
                        self.context.get_name(),
                        mc.agent_pool_profiles,
                    )
                except UnknownError as e:
                    logger.error("\nError fetching installed extension and cluster config: %s", e)
                    return mc
                except Exception as ex:  # pylint: disable=broad-except
                    logger.error("Exception fetching installed extension and cluster config: %s", ex)
                    return mc

                vm_cache_generated = self.context.get_intermediate(
                    "vm_cache_generated",
                    default_value=False,
                )

                if not vm_cache_generated:
                    from azext_aks_preview.azurecontainerstorage._helpers import generate_vm_sku_cache_for_region
                    generate_vm_sku_cache_for_region(self.cmd.cli_ctx, self.context.get_location())
                    self.context.set_intermediate("vm_cache_generated", True, overwrite_exists=True)

                if enable_azure_container_storage:
                    from azext_aks_preview.azurecontainerstorage._helpers import (
                        get_container_storage_extension_installed
                    )
                    try:
                        is_container_storage_v2_extension_installed, version_v2 = (
                            get_container_storage_extension_installed(
                                self.cmd,
                                self.context.get_resource_group_name(),
                                self.context.get_name(),
                                CONST_ACSTOR_EXT_INSTALLATION_NAME,
                            )
                        )
                    except Exception as ex:
                        raise UnknownError(
                            f"An error occurred while checking if Azure Container Storage"
                            f"extension is installed on the cluster: {str(ex)}"
                        ) from ex

                    from azext_aks_preview.azurecontainerstorage._consts import (
                        CONST_ACSTOR_IO_ENGINE_LABEL_KEY,
                        CONST_ACSTOR_IO_ENGINE_LABEL_VAL
                    )
                    labelled_nodepool_arr = []
                    for agentpool in mc.agent_pool_profiles:
                        pool_details = {}
                        nodepool_name = agentpool.name
                        pool_details["vm_size"] = agentpool.vm_size
                        pool_details["count"] = agentpool.count
                        pool_details["os_type"] = agentpool.os_type
                        pool_details["mode"] = agentpool.mode
                        pool_details["node_taints"] = agentpool.node_taints
                        pool_details["zoned"] = agentpool.availability_zones is not None
                        if agentpool.node_labels is not None:
                            node_labels = agentpool.node_labels
                            if node_labels is not None and \
                                    node_labels.get(CONST_ACSTOR_IO_ENGINE_LABEL_KEY) is not None and \
                                    nodepool_name is not None:
                                labelled_nodepool_arr.append(nodepool_name)
                            pool_details["node_labels"] = node_labels
                        agentpool_details[nodepool_name] = pool_details

                    # Incase of a new installation, if the nodepool list is not defined
                    # then check for all the nodepools which are marked with acstor io-engine
                    # labels and include them for installation. If none of the nodepools are
                    # labelled, either pick nodepool1 as default, or if only
                    # one nodepool exists, choose the only nodepool by default.
                    if not is_extension_installed:
                        if nodepool_list is None:
                            nodepool_list = ""
                            if len(labelled_nodepool_arr) > 0:
                                nodepool_list = ','.join(labelled_nodepool_arr)
                            elif len(agentpool_details) == 1:
                                nodepool_list = ','.join(agentpool_details.keys())

                    from azext_aks_preview.azurecontainerstorage._validators import (
                        validate_enable_azure_container_storage_v1_params
                    )
                    validate_enable_azure_container_storage_v1_params(
                        enable_pool_type,
                        storagepool_name,
                        pool_sku,
                        pool_option,
                        pool_size,
                        nodepool_list,
                        agentpool_details,
                        is_extension_installed,
                        is_container_storage_v2_extension_installed,
                        version_v2,
                        is_azureDisk_enabled,
                        is_elasticSan_enabled,
                        is_ephemeralDisk_localssd_enabled,
                        is_ephemeralDisk_nvme_enabled,
                        ephemeral_disk_volume_type,
                        ephemeral_disk_nvme_perf_tier,
                        existing_ephemeral_disk_volume_type,
                        existing_perf_tier,
                    )

                    if is_ephemeralDisk_nvme_enabled and ephemeral_disk_nvme_perf_tier is not None:
                        # Adding this intermediate and check to ensure that the below
                        # message prompt doesn't appear twice when aks-preview extension
                        # is called from both update_mc_profile_preview and update_mc_profile_default.
                        is_azure_container_storage_perf_tier_op_set = self.context.get_intermediate(
                            "azure_container_storage_perf_tier_op_set",
                            default_value="default",
                        )

                        if is_azure_container_storage_perf_tier_op_set == "default":
                            msg = (
                                "Changing ephemeralDisk NVMe performance tier may result in a temporary "
                                "interruption to the applications using Azure Container Storage. Do you "
                                "want to continue with this operation?"
                            )
                            if not (self.context.get_yes() or prompt_y_n(msg, default="n")):
                                raise DecoratorEarlyExitException()

                        self.context.set_intermediate(
                            "azure_container_storage_perf_tier_op_set",
                            True,
                            overwrite_exists=True
                        )

                    # If the extension is already installed,
                    # we expect that the Azure Container Storage
                    # nodes are already labelled. Use those label
                    # to generate the nodepool_list.
                    if is_extension_installed:
                        nodepool_list = ','.join(labelled_nodepool_arr)
                    else:
                        # Set Azure Container Storage labels on the required nodepools.
                        nodepool_list_arr = nodepool_list.split(',')
                        for agentpool in mc.agent_pool_profiles:
                            labels = agentpool.node_labels
                            if agentpool.name in nodepool_list_arr:
                                if labels is None:
                                    labels = {}
                                labels[CONST_ACSTOR_IO_ENGINE_LABEL_KEY] = CONST_ACSTOR_IO_ENGINE_LABEL_VAL
                            else:
                                # Remove residual Azure Container Storage labels
                                # from any other nodepools where its not intended
                                if labels is not None:
                                    labels.pop(CONST_ACSTOR_IO_ENGINE_LABEL_KEY, None)
                            agentpool.node_labels = labels

                    # set intermediates
                    self.context.set_intermediate(
                        "azure_container_storage_nodepools",
                        nodepool_list,
                        overwrite_exists=True
                    )
                    self.context.set_intermediate("enable_azure_container_storage", True, overwrite_exists=True)

                if disable_azure_container_storage:
                    from azext_aks_preview.azurecontainerstorage._validators import (
                        validate_disable_azure_container_storage_params_v1
                    )
                    validate_disable_azure_container_storage_params_v1(
                        disable_pool_type,
                        storagepool_name,
                        pool_sku,
                        pool_option,
                        pool_size,
                        nodepool_list,
                        is_extension_installed,
                        is_azureDisk_enabled,
                        is_elasticSan_enabled,
                        is_ephemeralDisk_localssd_enabled,
                        is_ephemeralDisk_nvme_enabled,
                        ephemeral_disk_volume_type,
                        ephemeral_disk_nvme_perf_tier,
                    )

                    is_pre_disable_validate_set = self.context.get_intermediate(
                        "pre_disable_validate_azure_container_storage",
                        default_value="default",
                    )

                    # pre_disable_validate_azure_container_storage will be set to
                    # True or False if the updated version az aks cli is being used.
                    # If that is the case, we will skip showing the prompt.
                    if is_pre_disable_validate_set == "default":

                        pre_disable_validate = False

                        msg = (
                            "Disabling Azure Container Storage will forcefully delete all the storage pools in the"
                            " cluster and affect the applications using these storage pools. Forceful deletion of"
                            " storage pools can also lead to leaking of storage resources which are being consumed."
                            " Do you want to validate whether any of the storage pools are being used"
                            " before disabling Azure Container Storage?"
                        )

                        from azext_aks_preview.azurecontainerstorage._consts import (
                            CONST_ACSTOR_ALL,
                        )
                        if disable_pool_type != CONST_ACSTOR_ALL:
                            msg = (
                                f"Disabling Azure Container Storage for storage pool type {disable_pool_type} "
                                "will forcefully delete all the storage pools of the same type and affect the "
                                "applications using these storage pools. Forceful deletion of storage pools can "
                                "also lead to leaking of storage resources which are being consumed. Do you want to "
                                f"validate whether any of the storage pools of type {disable_pool_type} are being used "
                                "before disabling Azure Container Storage?"
                            )
                        if self.context.get_yes() or prompt_y_n(msg, default="y"):
                            pre_disable_validate = True

                        # set intermediate
                        self.context.set_intermediate(
                            "pre_disable_validate_azure_container_storage",
                            pre_disable_validate,
                            overwrite_exists=True
                        )

                    # Set intermediates
                    self.context.set_intermediate("disable_azure_container_storage", True, overwrite_exists=True)
                    self.context.set_intermediate(
                        "container_storage_version",
                        CONST_ACSTOR_VERSION_V1,
                        overwrite_exists=True
                    )

                self.context.set_intermediate("is_extension_installed", is_extension_installed, overwrite_exists=True)
                self.context.set_intermediate("is_azureDisk_enabled", is_azureDisk_enabled, overwrite_exists=True)
                self.context.set_intermediate("is_elasticSan_enabled", is_elasticSan_enabled, overwrite_exists=True)
                self.context.set_intermediate("current_core_value", current_core_value, overwrite_exists=True)
                self.context.set_intermediate(
                    "current_ephemeral_nvme_perf_tier",
                    existing_perf_tier,
                    overwrite_exists=True
                )
                self.context.set_intermediate(
                    "existing_ephemeral_disk_volume_type",
                    existing_ephemeral_disk_volume_type,
                    overwrite_exists=True
                )
                self.context.set_intermediate(
                    "is_ephemeralDisk_nvme_enabled",
                    is_ephemeralDisk_nvme_enabled,
                    overwrite_exists=True
                )
                self.context.set_intermediate(
                    "is_ephemeralDisk_localssd_enabled",
                    is_ephemeralDisk_localssd_enabled,
                    overwrite_exists=True
                )
                self.context.set_intermediate("current_core_value", current_core_value, overwrite_exists=True)
            else:
                storage_pool_name = self.context.raw_param.get("storage_pool_name")
                pool_sku = self.context.raw_param.get("storage_pool_sku")
                pool_option = self.context.raw_param.get("storage_pool_option")
                pool_size = self.context.raw_param.get("storage_pool_size")

                if enable_azure_container_storage_param and disable_azure_container_storage_param:
                    raise MutuallyExclusiveArgumentError(
                        'Conflicting flags. Cannot set --enable-azure-container-storage '
                        'and --disable-azure-container-storage together.'
                    )

                from azext_aks_preview.azurecontainerstorage._helpers import (
                    get_extension_installed_and_cluster_configs
                )
                (
                    is_extension_installed,
                    is_ephemeralDisk_enabled,
                    is_elasticSan_enabled,
                ) = get_extension_installed_and_cluster_configs(
                    self.cmd,
                    self.context.get_resource_group_name(),
                    self.context.get_name(),
                )

                from azext_aks_preview.azurecontainerstorage._helpers import (
                    get_container_storage_extension_installed
                )
                try:
                    is_containerstorage_v1_installed, v1_extension_version = get_container_storage_extension_installed(
                        self.cmd,
                        self.context.get_resource_group_name(),
                        self.context.get_name(),
                        CONST_ACSTOR_V1_EXT_INSTALLATION_NAME,
                    )
                except Exception as ex:
                    raise UnknownError(
                        f"An error occurred while checking if Azure Container Storage "
                        f"extension is installed on the cluster: {str(ex)}"
                    ) from ex

                if enable_azure_container_storage_param:
                    from azext_aks_preview.azurecontainerstorage._validators import (
                        validate_enable_azure_container_storage_params,
                    )
                    validate_enable_azure_container_storage_params(
                        enable_azure_container_storage_param,
                        is_extension_installed,
                        is_ephemeralDisk_enabled,
                        is_elasticSan_enabled,
                        is_containerstorage_v1_installed,
                        v1_extension_version,
                        storage_pool_name,
                        pool_sku,
                        pool_option,
                        pool_size,
                    )

                if disable_azure_container_storage_param:
                    is_pre_disable_validate_set = self.context.get_intermediate(
                        "pre_disable_validate_azure_container_storage",
                        default_value="default",
                    )

                    # pre_disable_validate_azure_container_storage will be set to
                    # True or False if the updated version az aks cli is being used.
                    # If that is the case, we will skip showing the prompt.
                    if is_pre_disable_validate_set == "default":
                        pre_disable_validate = False

                        msg = (
                            "Please make sure there are no existing PVs and PVCs that are provisioned by Azure"
                            " Container Storage before disabling. If Azure Container Storage is disabled with"
                            " remaining PVs and PVCs, any data associated with those PVs and PVCs will not be erased"
                            " and the nodes will be left in an unclean state. The PVs and PVCs can only be cleaned up"
                            " after re-enabling it by running 'az aks update --enable-azure-container-storage'."
                            " Would you like to proceed with the disabling?"
                        )
                        from azext_aks_preview.azurecontainerstorage._helpers import should_delete_extension
                        if not should_delete_extension(disable_azure_container_storage_param):
                            storage_option_display = storage_option_param_str = disable_azure_container_storage_param
                            if isinstance(disable_azure_container_storage_param, list):
                                storage_options = disable_azure_container_storage_param
                                storage_option_param_str = " ".join(storage_options)
                                if len(storage_options) > 2:
                                    storage_options = ["', '".join(storage_options[:-1]), storage_options[-1]]
                                storage_option_display = "' and '".join(storage_options)
                            msg = (
                                "Please make sure there are no existing PVs and PVCs that are provisioned by Azure"
                                f" Container Storage for '{storage_option_display}' before disabling."
                                " If storage options are disabled with remaining PVs and PVCs, any data associated with"
                                " those PVs and PVCs will not be erased and the nodes will be left in an unclean state."
                                " The PVs and PVCs can only be cleaned up after re-enabling it by running"
                                f" 'az aks update --enable-azure-container-storage {storage_option_param_str}'."
                                " Would you like to proceed with the disabling?"
                            )
                        if not self.context.get_yes() and not prompt_y_n(msg, default="n"):
                            pre_disable_validate = True
                            raise DecoratorEarlyExitException()

                        from azext_aks_preview.azurecontainerstorage._validators import (
                            validate_disable_azure_container_storage_params
                        )
                        validate_disable_azure_container_storage_params(
                            disable_azure_container_storage_param,
                            is_extension_installed,
                            is_ephemeralDisk_enabled,
                            is_elasticSan_enabled,
                            storage_pool_name,
                            pool_sku,
                            pool_option,
                            pool_size
                        )

                        self.context.set_intermediate(
                            "pre_disable_validate_azure_container_storage",
                            pre_disable_validate,
                            overwrite_exists=True
                        )

                self.context.set_intermediate(
                    "enable_azure_container_storage",
                    enable_azure_container_storage_param,
                    overwrite_exists=True,
                )
                self.context.set_intermediate(
                    "disable_azure_container_storage",
                    disable_azure_container_storage_param,
                    overwrite_exists=True,
                )
                self.context.set_intermediate("is_extension_installed", is_extension_installed, overwrite_exists=True)

        return mc

    def update_load_balancer_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Update load balancer profile for the ManagedCluster object.

        Note: Overwritten in aks-preview to set dual stack related properties.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        if mc.network_profile is None:
            raise UnknownError(
                "Unexpectedly get an empty network profile in the process of updating load balancer profile."
            )
        # In the internal function "_update_load_balancer_profile", it will check whether the provided parameters
        # have been assigned, and if there are any, the corresponding profile will be modified; otherwise, it will
        # remain unchanged.
        profile = _update_load_balancer_profile(
            managed_outbound_ip_count=self.context.get_load_balancer_managed_outbound_ip_count(),
            managed_outbound_ipv6_count=self.context.get_load_balancer_managed_outbound_ipv6_count(),
            outbound_ips=self.context.get_load_balancer_outbound_ips(),
            outbound_ip_prefixes=self.context.get_load_balancer_outbound_ip_prefixes(),
            outbound_ports=self.context.get_load_balancer_outbound_ports(),
            idle_timeout=self.context.get_load_balancer_idle_timeout(),
            backend_pool_type=self.context.get_load_balancer_backend_pool_type(),
            health_probe_mode=self.context.get_cluster_service_load_balancer_health_probe_mode(),
            profile=mc.network_profile.load_balancer_profile,
            models=self.models.load_balancer_models,
        )
        # read the original value passed by the command
        outbound_type = self.context.raw_param.get("outbound_type")
        # The outbound fields only apply while the load balancer provides egress, so they are dropped
        # when the command switches the cluster to a different outbound type. Inbound settings such as
        # backendPoolType stay valid for every outbound type and must be preserved.
        if profile and outbound_type and outbound_type != CONST_OUTBOUND_TYPE_LOAD_BALANCER:
            profile.managed_outbound_i_ps = None
            profile.outbound_i_ps = None
            profile.outbound_ip_prefixes = None
            profile.allocated_outbound_ports = None
            profile.idle_timeout_in_minutes = None
            if not any([
                profile.backend_pool_type,
                profile.cluster_service_load_balancer_health_probe_mode,
                profile.enable_multiple_standard_load_balancers,
            ]):
                profile = None
        mc.network_profile.load_balancer_profile = profile
        return mc

    def update_nat_gateway_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Update nat gateway profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        if mc.network_profile is None:
            raise UnknownError(
                "Unexpectedly get an empty network profile in the process of updating nat gateway profile."
            )
        outbound_type = self.context.get_outbound_type()
        # The managed NAT gateway SKU and V2 params build a NAT gateway profile, so they are only
        # valid when the cluster's effective outbound type is managedNATGateway. --outbound-type may
        # be omitted on update, so reject here against the resolved type instead of silently
        # dropping them on e.g. a loadBalancer cluster.
        if outbound_type not in [
            CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY,
            CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY_V2,
        ] and (
            self.context.get_nat_gateway_sku() is not None or
            self.context.get_nat_gateway_managed_outbound_ipv6_count() is not None or
            self.context.get_nat_gateway_outbound_ip_ids() is not None or
            self.context.get_nat_gateway_outbound_ip_prefix_ids() is not None
        ):
            raise InvalidArgumentValueError(
                "--outbound-type-sku, --nat-gateway-managed-outbound-ipv6-count, "
                "--nat-gateway-outbound-ips and --nat-gateway-outbound-ip-prefixes are only valid "
                "when the cluster's outbound type is managedNATGateway; set "
                "--outbound-type managedNATGateway to change the outbound type."
            )
        if outbound_type and outbound_type not in [
            CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY,
            CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY_V2,
        ]:
            mc.network_profile.nat_gateway_profile = None
        else:
            mc.network_profile.nat_gateway_profile = _update_nat_gateway_profile(
                self.context.get_nat_gateway_managed_outbound_ip_count(),
                self.context.get_nat_gateway_idle_timeout(),
                mc.network_profile.nat_gateway_profile,
                models=self.models.nat_gateway_models,
                managed_outbound_ipv6_count=self.context.get_nat_gateway_managed_outbound_ipv6_count(),
                outbound_ip_ids=self.context.get_nat_gateway_outbound_ip_ids(),
                outbound_ip_prefix_ids=self.context.get_nat_gateway_outbound_ip_prefix_ids(),
                nat_gateway_sku=self.context.get_nat_gateway_sku(),
            )
        return mc

    def update_outbound_type_in_network_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Update outbound type of network profile for the ManagedCluster object.
        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        outboundType = self.context.get_outbound_type()
        if outboundType:
            mc.network_profile.outbound_type = outboundType
        return mc

    def update_api_server_access_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Update apiServerAccessProfile property for the ManagedCluster object.

        Note: It completely rewrite the update_api_server_access_profile.

        :return: the ManagedCluster object
        """
        #
        self._ensure_mc(mc)

        if mc.api_server_access_profile is None:
            profile_holder = self.models.ManagedClusterAPIServerAccessProfile()  # pylint: disable=no-member
        else:
            profile_holder = mc.api_server_access_profile

        if self.context.get_enable_apiserver_vnet_integration():
            profile_holder.enable_vnet_integration = True
        if self.context.get_apiserver_subnet_id():
            profile_holder.subnet_id = self.context.get_apiserver_subnet_id()

        if self.context.get_enable_private_cluster():
            profile_holder.enable_private_cluster = True
        if self.context.get_disable_private_cluster():
            profile_holder.enable_private_cluster = False

        api_server_authorized_ip_ranges = self.context.get_api_server_authorized_ip_ranges()
        if api_server_authorized_ip_ranges is not None:
            # empty string is valid as it disables ip whitelisting
            profile_holder.authorized_ip_ranges = api_server_authorized_ip_ranges

        if self.context.get_enable_public_fqdn():
            profile_holder.enable_private_cluster_public_fqdn = True
        if self.context.get_disable_public_fqdn():
            profile_holder.enable_private_cluster_public_fqdn = False

        private_dns_zone = self.context.get_private_dns_zone()
        if private_dns_zone is not None:
            mc.api_server_access_profile.private_dns_zone = private_dns_zone

        # keep api_server_access_profile empty if none of its properties are updated
        if (
            profile_holder != mc.api_server_access_profile and
            profile_holder == self.models.ManagedClusterAPIServerAccessProfile()  # pylint: disable=no-member
        ):
            profile_holder = None
        mc.api_server_access_profile = profile_holder

        return mc

    def update_kube_proxy_config(self, mc: ManagedCluster) -> ManagedCluster:
        """Update kube proxy config for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        if mc.network_profile is None:
            raise UnknownError(
                "Unexpectedly get an empty network profile in the process of updating kube-proxy config."
            )

        kube_proxy_config = self.context.get_kube_proxy_config()

        if kube_proxy_config:
            mc.network_profile.kube_proxy_config = kube_proxy_config

        return mc

    def update_pod_identity_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Update pod identity profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        # fill default values for pod labels in pod identity exceptions
        _fill_defaults_for_pod_identity_profile(mc.pod_identity_profile)

        if self.context.get_enable_pod_identity():
            if not _is_pod_identity_addon_enabled(mc):
                # we only rebuild the pod identity profile if it's disabled before
                _update_addon_pod_identity(
                    mc,
                    enable=True,
                    allow_kubenet_consent=self.context.get_enable_pod_identity_with_kubenet(),
                    models=self.models.pod_identity_models
                )

        if self.context.get_disable_pod_identity():
            _update_addon_pod_identity(
                mc, enable=False, models=self.models.pod_identity_models)
        return mc

    def update_k8s_support_plan(self, mc: ManagedCluster) -> ManagedCluster:
        """Update supportPlan for the ManagedCluster object.
        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        support_plan = self.context.get_k8s_support_plan()
        if support_plan == KubernetesSupportPlan.AKS_LONG_TERM_SUPPORT:
            if mc is None or mc.sku is None or mc.sku.tier.lower() != CONST_MANAGED_CLUSTER_SKU_TIER_PREMIUM.lower():
                raise RequiredArgumentMissingError("Long term support is only available for premium tier clusters.")

        mc.support_plan = support_plan
        return mc

    def update_image_integrity(self, mc: ManagedCluster) -> ManagedCluster:
        """Update security profile imageIntegrity for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        enable_image_integrity = self.context.get_enable_image_integrity()
        disable_image_integrity = self.context.get_disable_image_integrity()

        # no image integrity related changes
        if not enable_image_integrity and not disable_image_integrity:
            return mc
        if enable_image_integrity and disable_image_integrity:
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-image-integrity and "
                "--disable-image-integrity at the same time."
            )
        shouldEnable_image_integrity = False
        if enable_image_integrity:
            shouldEnable_image_integrity = True

        if mc.security_profile is None:
            mc.security_profile = self.models.ManagedClusterSecurityProfile()  # pylint: disable=no-member

        image_integrity_profile = mc.security_profile.image_integrity

        if image_integrity_profile is None:
            image_integrity_profile = (
                self.models.ManagedClusterSecurityProfileImageIntegrity()  # pylint: disable=no-member
            )
            mc.security_profile.image_integrity = image_integrity_profile

        image_integrity_profile.enabled = shouldEnable_image_integrity

        return mc

    def update_enable_fips(self, mc: ManagedCluster) -> ManagedCluster:
        """Update FIPS mode at the cluster level for the ManagedCluster object."""
        self._ensure_mc(mc)

        if self.context.get_disable_fips():
            mc.enable_fips = False
            return mc

        if not self.context.get_enable_fips():
            return mc

        non_fips_nodepools = [
            agentpool.name
            for agentpool in (mc.agent_pool_profiles or [])
            if agentpool.enable_fips is not True
        ]
        if non_fips_nodepools:
            raise InvalidArgumentValueError(
                "--enable-fips requires all node pools in the cluster to be FIPS-enabled. "
                "Enable FIPS on these node pools first: {}.".format(", ".join(non_fips_nodepools))
            )

        mc.enable_fips = True
        return mc

    def update_enable_node_hardening(self, mc: ManagedCluster) -> ManagedCluster:
        """Update node hardening at the cluster level for the ManagedCluster object."""
        self._ensure_mc(mc)

        if self.context.get_disable_node_hardening():
            mc.enable_node_hardening = False
            return mc

        if self.context.get_enable_node_hardening():
            mc.enable_node_hardening = True
        return mc

    def update_service_account_image_pull(self, mc: ManagedCluster) -> ManagedCluster:
        """Update security profile serviceAccountImagePullProfile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        enable_service_account_image_pull = self.context.get_enable_service_account_image_pull()
        disable_service_account_image_pull = self.context.get_disable_service_account_image_pull()
        default_managed_identity_id = self.context.get_service_account_image_pull_default_managed_identity_id()

        # no service account image pull related changes
        if (
            not enable_service_account_image_pull
            and not disable_service_account_image_pull
            and default_managed_identity_id is None
        ):
            return mc
        if enable_service_account_image_pull and disable_service_account_image_pull:
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-service-account-image-pull and "
                "--disable-service-account-image-pull at the same time."
            )
        if disable_service_account_image_pull and default_managed_identity_id is not None:
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --disable-service-account-image-pull and "
                "--service-account-image-pull-default-managed-identity-id at the same time."
            )

        if mc.security_profile is None:
            mc.security_profile = self.models.ManagedClusterSecurityProfile()  # pylint: disable=no-member

        profile = mc.security_profile.service_account_image_pull_profile
        if profile is None:
            profile = self.models.ServiceAccountImagePullProfile()  # pylint: disable=no-member
            mc.security_profile.service_account_image_pull_profile = profile

        # If only identity ID is provided without enable/disable, ensure the feature is already enabled
        if (
            default_managed_identity_id is not None
            and not enable_service_account_image_pull
            and not disable_service_account_image_pull
        ):
            if not profile.enabled:
                raise RequiredArgumentMissingError(
                    "--enable-service-account-image-pull is required when setting "
                    "--service-account-image-pull-default-managed-identity-id on a cluster "
                    "that does not have service account image pull enabled."
                )

        if enable_service_account_image_pull:
            profile.enabled = True
        elif disable_service_account_image_pull:
            profile.enabled = False

        if default_managed_identity_id is not None:
            profile.default_managed_identity_id = default_managed_identity_id

        return mc

    def update_kms_pmk_cmk(self, mc: ManagedCluster) -> ManagedCluster:
        """Update security profile KubernetesResourceObjectEncryptionProfile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        kms_infrastructure_encryption = self.context.get_kms_infrastructure_encryption()

        # no infrastructure encryption related changes
        if not kms_infrastructure_encryption or kms_infrastructure_encryption == "Disabled":
            return mc

        if mc.security_profile is None:
            mc.security_profile = self.models.ManagedClusterSecurityProfile()  # pylint: disable=no-member

        # Set or update the kubernetes resource object encryption profile
        if mc.security_profile.kubernetes_resource_object_encryption_profile is None:
            mc.security_profile.kubernetes_resource_object_encryption_profile = (
                self.models.KubernetesResourceObjectEncryptionProfile()  # pylint: disable=no-member
            )

        # Set infrastructure encryption
        # pylint: disable=line-too-long
        mc.security_profile.kubernetes_resource_object_encryption_profile.infrastructure_encryption = kms_infrastructure_encryption

        if self.context.get_enable_azure_keyvault_kms():
            key_id = self.context.get_azure_keyvault_kms_key_id()
            if key_id:
                if mc.security_profile is None:
                    mc.security_profile = self.models.ManagedClusterSecurityProfile()
                mc.security_profile.azure_key_vault_kms = self.models.AzureKeyVaultKms(
                    enabled=True,
                    key_id=key_id,
                    key_vault_network_access=self.context.get_azure_keyvault_kms_key_vault_network_access(),
                    key_vault_resource_id=self.context.get_azure_keyvault_kms_key_vault_resource_id(),
                )

        cmk_disabled_on_existing_cluster = False
        if mc.security_profile is not None and mc.security_profile.azure_key_vault_kms is not None and mc.security_profile.azure_key_vault_kms.enabled is False:
            cmk_disabled_on_existing_cluster = True
        if self.context.get_disable_azure_keyvault_kms() or cmk_disabled_on_existing_cluster:
            if mc.security_profile is None:
                mc.security_profile = self.models.ManagedClusterSecurityProfile()
            # set enabled to False
            mc.security_profile.azure_key_vault_kms.enabled = False

        return mc

    def update_storage_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Update storage profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        mc.storage_profile = self.context.get_storage_profile()

        return mc

    def update_workload_auto_scaler_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Update workload auto-scaler profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        if self.context.get_enable_keda():
            if mc.workload_auto_scaler_profile is None:
                mc.workload_auto_scaler_profile = (
                    self.models.ManagedClusterWorkloadAutoScalerProfile()  # pylint: disable=no-member
                )
            mc.workload_auto_scaler_profile.keda = (
                self.models.ManagedClusterWorkloadAutoScalerProfileKeda(enabled=True)  # pylint: disable=no-member
            )

        if self.context.get_disable_keda():
            if mc.workload_auto_scaler_profile is None:
                mc.workload_auto_scaler_profile = (
                    self.models.ManagedClusterWorkloadAutoScalerProfile()  # pylint: disable=no-member
                )
            mc.workload_auto_scaler_profile.keda = (
                self.models.ManagedClusterWorkloadAutoScalerProfileKeda(enabled=False)  # pylint: disable=no-member
            )

        return mc

    def update_custom_ca_trust_certificates(self, mc: ManagedCluster) -> ManagedCluster:
        """Update Custom CA Trust Certificates for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        ca_certs = self.context.get_custom_ca_trust_certificates()
        if ca_certs:
            if mc.security_profile is None:
                mc.security_profile = self.models.ManagedClusterSecurityProfile()  # pylint: disable=no-member

            mc.security_profile.custom_ca_trust_certificates = ca_certs

        return mc

    def update_run_command(self, mc: ManagedCluster) -> ManagedCluster:
        """Update run command for the ManagedCluster object.
        :return: the ManagedCluster object
        """
        if hasattr(super(), 'update_run_command'):
            return super().update_run_command(mc)

        self._ensure_mc(mc)

        enable_run_command = self.context.get_enable_run_command()
        disable_run_command = self.context.get_disable_run_command()
        if enable_run_command or disable_run_command:
            if mc.api_server_access_profile is None:
                mc.api_server_access_profile = self.models.ManagedClusterAPIServerAccessProfile(
                    disable_run_command=(
                        not enable_run_command
                        if enable_run_command or disable_run_command
                        else None
                    )
                )
            else:
                mc.api_server_access_profile.disable_run_command = (
                    not enable_run_command
                    if enable_run_command or disable_run_command
                    else None
                )

        return mc

    def update_azure_monitor_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Update azure monitor profile for the ManagedCluster object.
        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        # read the original value passed by the command
        ksm_metric_labels_allow_list = self.context.raw_param.get("ksm_metric_labels_allow_list")
        ksm_metric_annotations_allow_list = self.context.raw_param.get("ksm_metric_annotations_allow_list")

        if ksm_metric_labels_allow_list is None:
            ksm_metric_labels_allow_list = ""
        if ksm_metric_annotations_allow_list is None:
            ksm_metric_annotations_allow_list = ""

        if self.context.get_enable_azure_monitor_metrics():
            if mc.azure_monitor_profile is None:
                mc.azure_monitor_profile = self.models.ManagedClusterAzureMonitorProfile()  # pylint: disable=no-member
            mc.azure_monitor_profile.metrics = (
                self.models.ManagedClusterAzureMonitorProfileMetrics(enabled=True)  # pylint: disable=no-member
            )
            mc.azure_monitor_profile.metrics.kube_state_metrics = (
                self.models.ManagedClusterAzureMonitorProfileKubeStateMetrics(  # pylint: disable=no-member
                    metric_labels_allowlist=str(ksm_metric_labels_allow_list),
                    metric_annotations_allow_list=str(ksm_metric_annotations_allow_list)
                )
            )

        # Handle disable Azure Monitor metrics
        if self.context.get_disable_azure_monitor_metrics():
            self._disable_azure_monitor_metrics(mc)

        # Handle enable / disable of control plane metrics independently of the parent metrics flag,
        # so users can toggle control plane metrics on a cluster that already has metrics enabled.
        if self.context.get_enable_control_plane_metrics():
            if mc.azure_monitor_profile is None:
                mc.azure_monitor_profile = self.models.ManagedClusterAzureMonitorProfile()  # pylint: disable=no-member
            if mc.azure_monitor_profile.metrics is None:
                # Should not normally happen — validation requires metrics to be enabled — but guard
                # against partially-populated profiles to avoid AttributeError.
                mc.azure_monitor_profile.metrics = (
                    self.models.ManagedClusterAzureMonitorProfileMetrics(enabled=True)  # pylint: disable=no-member
                )
            mc.azure_monitor_profile.metrics.control_plane = (
                self.models.ManagedClusterAzureMonitorProfileMetricsControlPlane(enabled=True)  # pylint: disable=no-member
            )

        if self.context.get_disable_control_plane_metrics():
            if (
                mc.azure_monitor_profile and
                mc.azure_monitor_profile.metrics
            ):
                mc.azure_monitor_profile.metrics.control_plane = (
                    self.models.ManagedClusterAzureMonitorProfileMetricsControlPlane(enabled=False)  # pylint: disable=no-member
                )

        if self.context.get_enable_azure_monitor_app_monitoring():
            if mc.azure_monitor_profile is None:
                mc.azure_monitor_profile = self.models.ManagedClusterAzureMonitorProfile()

            # Preserve existing app_monitoring configuration if it exists
            if mc.azure_monitor_profile.app_monitoring is None:
                mc.azure_monitor_profile.app_monitoring = (
                    self.models.ManagedClusterAzureMonitorProfileAppMonitoring())

            # Only enable auto instrumentation, preserve OpenTelemetry settings
            mc.azure_monitor_profile.app_monitoring.auto_instrumentation = (
                self.models.ManagedClusterAzureMonitorProfileAppMonitoringAutoInstrumentation(enabled=True)
            )

        # Handle OpenTelemetry metrics updates - these work within the Azure Monitor App Monitoring context
        if self.context.get_enable_opentelemetry_metrics():
            if mc.azure_monitor_profile is None:
                mc.azure_monitor_profile = self.models.ManagedClusterAzureMonitorProfile()
            if mc.azure_monitor_profile.app_monitoring is None:
                mc.azure_monitor_profile.app_monitoring = (
                    self.models.ManagedClusterAzureMonitorProfileAppMonitoring()
                )

            # Configure OpenTelemetry metrics with custom port if provided
            otlp_metrics_config = (
                self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryMetrics(enabled=True)
            )
            if self.context.get_opentelemetry_metrics_port() is not None:
                otlp_metrics_config.http_port = self.context.get_opentelemetry_metrics_port()
            if self.context.get_opentelemetry_metrics_port_grpc() is not None:
                otlp_metrics_config.grpc_port = self.context.get_opentelemetry_metrics_port_grpc()

            mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics = otlp_metrics_config

        # Handle OpenTelemetry logs updates - these work within the Azure Monitor App Monitoring context
        if self.context.get_enable_opentelemetry_logs():
            if mc.azure_monitor_profile is None:
                mc.azure_monitor_profile = self.models.ManagedClusterAzureMonitorProfile()
            if mc.azure_monitor_profile.app_monitoring is None:
                mc.azure_monitor_profile.app_monitoring = (
                    self.models.ManagedClusterAzureMonitorProfileAppMonitoring()
                )

            # Configure OpenTelemetry logs with custom port if provided
            otel_logs_cls = self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryLogsAndTraces
            otlp_logs_config = otel_logs_cls(enabled=True)
            if self.context.get_opentelemetry_logs_port() is not None:
                otlp_logs_config.http_port = self.context.get_opentelemetry_logs_port()
            if self.context.get_opentelemetry_logs_traces_port_grpc() is not None:
                otlp_logs_config.grpc_port = self.context.get_opentelemetry_logs_traces_port_grpc()

            mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces = otlp_logs_config

        if self.context.get_disable_azure_monitor_app_monitoring():
            if mc.azure_monitor_profile is None:
                mc.azure_monitor_profile = self.models.ManagedClusterAzureMonitorProfile()

            # Preserve existing app_monitoring configuration if it exists
            if mc.azure_monitor_profile.app_monitoring is None:
                mc.azure_monitor_profile.app_monitoring = (
                    self.models.ManagedClusterAzureMonitorProfileAppMonitoring())

            # Only disable auto instrumentation, preserve OpenTelemetry settings
            mc.azure_monitor_profile.app_monitoring.auto_instrumentation = (
                self.models.ManagedClusterAzureMonitorProfileAppMonitoringAutoInstrumentation(enabled=False)
            )

        # Handle disable OpenTelemetry metrics updates
        if self.context.get_disable_opentelemetry_metrics():
            if mc.azure_monitor_profile is None:
                mc.azure_monitor_profile = self.models.ManagedClusterAzureMonitorProfile()
            if mc.azure_monitor_profile.app_monitoring is None:
                mc.azure_monitor_profile.app_monitoring = (
                    self.models.ManagedClusterAzureMonitorProfileAppMonitoring()
                )

            # Create or update the metrics config, setting enabled=False and clearing the port
            if mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics is None:
                mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics = (
                    self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryMetrics(enabled=False)
                )
            else:
                mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics.enabled = False
                mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics.http_port = None
                mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics.grpc_port = None

        # Handle disable OpenTelemetry logs updates
        if self.context.get_disable_opentelemetry_logs():
            if mc.azure_monitor_profile is None:
                mc.azure_monitor_profile = self.models.ManagedClusterAzureMonitorProfile()
            if mc.azure_monitor_profile.app_monitoring is None:
                mc.azure_monitor_profile.app_monitoring = (
                    self.models.ManagedClusterAzureMonitorProfileAppMonitoring()
                )

            # Create or update the logs config, setting enabled=False and clearing the port
            if mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces is None:
                mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces = (
                    self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryLogsAndTraces(enabled=False)
                )
            else:
                mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.enabled = False
                mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.http_port = None
                mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.grpc_port = None

        # Handle standalone port updates for OpenTelemetry metrics
        if (self.context.get_opentelemetry_metrics_port() is not None and
                not self.context.get_enable_opentelemetry_metrics() and
                not self.context.get_disable_opentelemetry_metrics()):
            # Only update port if OpenTelemetry metrics is already enabled and we're not changing the enabled state
            if (mc.azure_monitor_profile and
                    mc.azure_monitor_profile.app_monitoring and
                    mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics and
                    mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics.enabled):
                metrics_port = self.context.get_opentelemetry_metrics_port()
                mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics.http_port = metrics_port

        # Handle standalone gRPC port updates for OpenTelemetry metrics
        if (self.context.get_opentelemetry_metrics_port_grpc() is not None and
                not self.context.get_enable_opentelemetry_metrics() and
                not self.context.get_disable_opentelemetry_metrics()):
            if (mc.azure_monitor_profile and
                    mc.azure_monitor_profile.app_monitoring and
                    mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics and
                    mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics.enabled):
                metrics_port_grpc = self.context.get_opentelemetry_metrics_port_grpc()
                mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics.grpc_port = metrics_port_grpc

        # Handle standalone port updates for OpenTelemetry logs
        if (self.context.get_opentelemetry_logs_port() is not None and
                not self.context.get_enable_opentelemetry_logs() and
                not self.context.get_disable_opentelemetry_logs()):
            # Only update port if OpenTelemetry logs is already enabled and we're not changing the enabled state
            if (mc.azure_monitor_profile and
                    mc.azure_monitor_profile.app_monitoring and
                    mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces and
                    mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.enabled):
                logs_port = self.context.get_opentelemetry_logs_port()
                mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.http_port = logs_port

        # Handle standalone gRPC port updates for OpenTelemetry logs
        if (self.context.get_opentelemetry_logs_traces_port_grpc() is not None and
                not self.context.get_enable_opentelemetry_logs() and
                not self.context.get_disable_opentelemetry_logs()):
            if (mc.azure_monitor_profile and
                    mc.azure_monitor_profile.app_monitoring and
                    mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces and
                    mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.enabled):
                logs_port_grpc = self.context.get_opentelemetry_logs_traces_port_grpc()
                mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.grpc_port = logs_port_grpc

        # TODO: should remove get value from enable_azuremonitormetrics once the option is removed
        # TODO: should remove get value from disable_azuremonitormetrics once the option is removed
        azure_monitor_metrics = (self.context.raw_param.get("enable_azuremonitormetrics") or
                                 self.context.get_enable_azure_monitor_metrics() or
                                 self.context.raw_param.get("disable_azuremonitormetrics") or
                                 self.context.get_disable_azure_monitor_metrics())
        opentelemetry_metrics = (self.context.raw_param.get("enable_opentelemetry_metrics") or
                                 self.context.raw_param.get("disable_opentelemetry_metrics") or
                                 self.context.get_opentelemetry_metrics_port() is not None or
                                 self.context.get_opentelemetry_metrics_port_grpc() is not None)
        # NOTE: only Azure Monitor metrics and OpenTelemetry *metrics* may require the Prometheus
        # artifacts (Azure Monitor Workspace, DCE, DCR, DCRA, Grafana link, recording rules) that
        # ensure_azure_monitor_profile_prerequisites creates. OpenTelemetry *logs and traces* ride
        # on the Container Insights pipeline and must NOT trigger Prometheus onboarding, otherwise
        # a command that only sets an OTLP logs/traces port silently provisions an AMW.
        if azure_monitor_metrics or opentelemetry_metrics:
            ensure_azure_monitor_profile_prerequisites(
                self.cmd,
                self.context.get_subscription_id(),
                self.context.get_resource_group_name(),
                self.context.get_name(),
                self.context.get_location(),
                self.__raw_parameters,
                self.context.get_disable_azure_monitor_metrics())

        return mc

    def update_vpa(self, mc: ManagedCluster) -> ManagedCluster:
        """Update workload auto-scaler profile vertical pod auto-scaler for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        if self.context.get_enable_vpa():
            if mc.workload_auto_scaler_profile is None:
                mc.workload_auto_scaler_profile = (
                    self.models.ManagedClusterWorkloadAutoScalerProfile()  # pylint: disable=no-member
                )
            if mc.workload_auto_scaler_profile.vertical_pod_autoscaler is None:
                mc.workload_auto_scaler_profile.vertical_pod_autoscaler = (
                    # pylint: disable=no-member
                    self.models.ManagedClusterWorkloadAutoScalerProfileVerticalPodAutoscaler()
                )

            # set enabled
            mc.workload_auto_scaler_profile.vertical_pod_autoscaler.enabled = True

        if self.context.get_disable_vpa():
            if mc.workload_auto_scaler_profile is None:
                mc.workload_auto_scaler_profile = (
                    self.models.ManagedClusterWorkloadAutoScalerProfile()  # pylint: disable=no-member
                )
            if mc.workload_auto_scaler_profile.vertical_pod_autoscaler is None:
                mc.workload_auto_scaler_profile.vertical_pod_autoscaler = (
                    # pylint: disable=no-member
                    self.models.ManagedClusterWorkloadAutoScalerProfileVerticalPodAutoscaler()
                )

            # set disabled
            mc.workload_auto_scaler_profile.vertical_pod_autoscaler.enabled = False

        return mc

    def update_optimized_addon_scaling(self, mc: ManagedCluster) -> ManagedCluster:
        """Update workload auto-scaler vertical pod auto-scaler profile
        for the ManagedCluster object.
        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        if self.context.get_enable_optimized_addon_scaling():
            if mc.workload_auto_scaler_profile is None:
                mc.workload_auto_scaler_profile = self.models.ManagedClusterWorkloadAutoScalerProfile()  # pylint: disable=no-member
            if mc.workload_auto_scaler_profile.vertical_pod_autoscaler is None:
                mc.workload_auto_scaler_profile.vertical_pod_autoscaler = (
                    self.models.ManagedClusterWorkloadAutoScalerProfileVerticalPodAutoscaler()  # pylint: disable=no-member
                )
            # set enabled
            mc.workload_auto_scaler_profile.vertical_pod_autoscaler.enabled = True
            mc.workload_auto_scaler_profile.vertical_pod_autoscaler.addon_autoscaling = "Enabled"

        if self.context.get_disable_optimized_addon_scaling():
            if mc.workload_auto_scaler_profile is None:
                mc.workload_auto_scaler_profile = self.models.ManagedClusterWorkloadAutoScalerProfile()  # pylint: disable=no-member
            if mc.workload_auto_scaler_profile.vertical_pod_autoscaler is None:
                mc.workload_auto_scaler_profile.vertical_pod_autoscaler = (
                    self.models.ManagedClusterWorkloadAutoScalerProfileVerticalPodAutoscaler()  # pylint: disable=no-member
                )
            # set disabled
            mc.workload_auto_scaler_profile.vertical_pod_autoscaler.addon_autoscaling = "Disabled"

        return mc

    def update_creation_data(self, mc: ManagedCluster) -> ManagedCluster:
        self._ensure_mc(mc)
        snapshot_id = self.context.get_cluster_snapshot_id()
        # snapshot creation data
        creation_data = None
        if snapshot_id:
            snapshot = self.context.get_cluster_snapshot()
            if mc.kubernetes_version != snapshot.managed_cluster_properties_read_only.kubernetes_version:
                raise UnknownError(
                    "Please use az aks upgrade --cluster-snapshot-id to upgrade cluster version"
                )
            creation_data = self.models.CreationData(  # pylint: disable=no-member
                source_resource_id=snapshot_id
            )
            mc.creation_data = creation_data

        return mc

    def update_linux_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Update Linux profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        ssh_key_value = self.context.get_ssh_key_value_for_update()

        if ssh_key_value:
            if mc.linux_profile is None:
                mc.linux_profile = self.models.ContainerServiceLinuxProfile(  # pylint: disable=no-member
                    admin_username="azureuser",
                    ssh=self.models.ContainerServiceSshConfiguration(  # pylint: disable=no-member
                        public_keys=[
                            self.models.ContainerServiceSshPublicKey(  # pylint: disable=no-member
                                key_data=ssh_key_value
                            )
                        ]
                    )
                )
            else:
                mc.linux_profile.ssh = self.models.ContainerServiceSshConfiguration(  # pylint: disable=no-member
                    public_keys=[
                        self.models.ContainerServiceSshPublicKey(  # pylint: disable=no-member
                            key_data=ssh_key_value
                        )
                    ]
                )
        return mc

    def update_node_resource_group_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Update node resource group profile for the ManagedCluster object.
        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        nrg_lockdown_restriction_level = self.context.get_nrg_lockdown_restriction_level()
        if nrg_lockdown_restriction_level is not None:
            if mc.node_resource_group_profile is None:
                mc.node_resource_group_profile = (
                    self.models.ManagedClusterNodeResourceGroupProfile()  # pylint: disable=no-member
                )
            mc.node_resource_group_profile.restriction_level = nrg_lockdown_restriction_level
        return mc

    def update_auto_upgrade_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Update auto upgrade profile for the ManagedCluster object.
        :return: the ManagedCluster object
        """
        mc = super().update_auto_upgrade_profile(mc)

        node_os_upgrade_channel = self.context.get_node_os_upgrade_channel()
        if node_os_upgrade_channel is not None:
            if mc.auto_upgrade_profile is None:
                mc.auto_upgrade_profile = self.models.ManagedClusterAutoUpgradeProfile()  # pylint: disable=no-member
            mc.auto_upgrade_profile.node_os_upgrade_channel = node_os_upgrade_channel
        return mc

    def update_azure_service_mesh_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Update azure service mesh profile for the ManagedCluster object.
        """
        self._ensure_mc(mc)

        mc.service_mesh_profile = self.context.update_azure_service_mesh_profile()
        return mc

    def update_sku(self, mc: ManagedCluster) -> ManagedCluster:
        """Update sku (uptime sla) for the ManagedCluster object.

        Note: Overwritten in aks-preview to add support for the new option tier. Could be removed after updating
        the dependency on core cli to 2.47.0.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        # there are existing MCs with nil sku, that is Base/Free
        if mc.sku is None:
            mc.sku = self.models.ManagedClusterSKU()
        skuName = self.context.get_sku_name()
        tier = self.context.get_tier()
        if skuName == CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC:
            mc.sku.name = "Automatic"
            # passive Kind should always to match sku.name
            mc.kind = "Automatic"
        else:
            mc.sku.name = "Base"
            # passive Kind should always match sku.name
            mc.kind = "Base"

        # Premium without LTS is ok (not vice versa)
        if tier == CONST_MANAGED_CLUSTER_SKU_TIER_PREMIUM:
            mc.sku.tier = "Premium"
        if tier == CONST_MANAGED_CLUSTER_SKU_TIER_STANDARD:
            mc.sku.tier = "Standard"
        if tier == CONST_MANAGED_CLUSTER_SKU_TIER_FREE:
            mc.sku.tier = "Free"
        # backfill the tier to "Free" if it's not set
        if mc.sku.tier is None:
            mc.sku.tier = "Free"
        return mc

    def update_upgrade_settings(self, mc: ManagedCluster) -> ManagedCluster:
        """Update upgrade settings for the ManagedCluster object.
        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        existing_until = None
        if (
            mc.upgrade_settings is not None and
            mc.upgrade_settings.override_settings is not None and
            mc.upgrade_settings.override_settings.until is not None
        ):
            existing_until = mc.upgrade_settings.override_settings.until

        force_upgrade = self.context.get_force_upgrade()
        override_until = self.context.get_upgrade_override_until()

        if force_upgrade is not None or override_until is not None:
            if mc.upgrade_settings is None:
                mc.upgrade_settings = self.models.ClusterUpgradeSettings()  # pylint: disable=no-member
            if mc.upgrade_settings.override_settings is None:
                mc.upgrade_settings.override_settings = (
                    self.models.UpgradeOverrideSettings()  # pylint: disable=no-member
                )
            # sets force_upgrade
            if force_upgrade is not None:
                mc.upgrade_settings.override_settings.force_upgrade = force_upgrade
            # sets until
            if override_until is not None:
                try:
                    mc.upgrade_settings.override_settings.until = parse(override_until)
                except Exception as exc:  # pylint: disable=broad-except
                    raise InvalidArgumentValueError(
                        f"{override_until} is not a valid datatime format."
                    ) from exc
            elif force_upgrade:
                default_extended_until = datetime.datetime.utcnow() + datetime.timedelta(days=3)
                if existing_until is None or existing_until.timestamp() < default_extended_until.timestamp():
                    mc.upgrade_settings.override_settings.until = default_extended_until

        upgrade_gate_enabled = self.context.get_upgrade_gate_enabled()
        if upgrade_gate_enabled is not None:
            if mc.upgrade_settings is None:
                mc.upgrade_settings = self.models.ClusterUpgradeSettings()  # pylint: disable=no-member
            if mc.upgrade_settings.upgrade_gate_settings is None:
                mc.upgrade_settings.upgrade_gate_settings = (
                    self.models.UpgradeGateSettings()  # pylint: disable=no-member
                )
            mc.upgrade_settings.upgrade_gate_settings.enabled = upgrade_gate_enabled

        return mc

    def update_nodepool_initialization_taints_mc(self, mc: ManagedCluster) -> ManagedCluster:
        self._ensure_mc(mc)

        # update nodepool taints for all nodepools
        nodepool_initialization_taints = self.context.get_nodepool_initialization_taints()
        if nodepool_initialization_taints is not None:
            if not mc.agent_pool_profiles:
                raise UnknownError(
                    "Encounter an unexpected error while getting agent pool profiles from the "
                    "cluster in the process of updating agentpool profile."
                )
            for agent_profile in mc.agent_pool_profiles:
                if agent_profile.mode is not None and agent_profile.mode.lower() == "user":
                    agent_profile.node_initialization_taints = nodepool_initialization_taints
                    continue
                # Filter out taints with hard effects (NoSchedule and NoExecute) for system pools
                agent_profile.node_initialization_taints = filter_hard_taints(nodepool_initialization_taints)
        return mc

    def update_node_provisioning_mode(self, mc: ManagedCluster) -> ManagedCluster:
        self._ensure_mc(mc)

        mode = self.context.get_node_provisioning_mode()
        if mode is not None:
            if mc.node_provisioning_profile is None:
                mc.node_provisioning_profile = (
                    self.models.ManagedClusterNodeProvisioningProfile()  # pylint: disable=no-member
                )

            # set mode
            mc.node_provisioning_profile.mode = mode

        return mc

    def update_node_provisioning_default_pools(self, mc: ManagedCluster) -> ManagedCluster:
        self._ensure_mc(mc)

        default_pools = self.context.get_node_provisioning_default_pools()
        if default_pools is not None:
            if mc.node_provisioning_profile is None:
                mc.node_provisioning_profile = (
                    self.models.ManagedClusterNodeProvisioningProfile()  # pylint: disable=no-member
                )

            # set default_node_pools
            mc.node_provisioning_profile.default_node_pools = default_pools

        return mc

    def update_application_load_balancer_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Update application load balancer (Application Gateway for Containers) profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        # get parameters from context
        enable_application_load_balancer = self.context.get_enable_application_load_balancer()
        disable_application_load_balancer = self.context.get_disable_application_load_balancer()

        # Check for mutually exclusive arguments
        if enable_application_load_balancer and disable_application_load_balancer:
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-application-load-balancer and "
                "--disable-application-load-balancer at the same time."
            )

        # update ManagedCluster object with application load balancer settings
        if enable_application_load_balancer or disable_application_load_balancer:
            mc.ingress_profile = (
                mc.ingress_profile or
                self.models.ManagedClusterIngressProfile()  # pylint: disable=no-member
            )
            mc.ingress_profile.application_load_balancer = (
                mc.ingress_profile.application_load_balancer or
                self.models.ManagedClusterIngressProfileApplicationLoadBalancer()  # pylint: disable=no-member
            )
            if enable_application_load_balancer:
                if mc.ingress_profile.application_load_balancer.enabled:
                    raise CLIError(
                        "Application Load Balancer (Application Gateway for Containers) is already enabled.\n"
                    )
                mc.ingress_profile.application_load_balancer.enabled = True
            elif disable_application_load_balancer:
                if mc.ingress_profile.application_load_balancer.enabled is False:
                    raise CLIError(
                        "Application Load Balancer (Application Gateway for Containers) is already disabled.\n"
                    )
                mc.ingress_profile.application_load_balancer.enabled = False

        return mc

    # pylint: disable=too-many-branches
    def update_app_routing_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Update app routing profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        # get parameters from context
        enable_app_routing = self.context.get_enable_app_routing()
        enable_keyvault_secret_provider = self.context.get_enable_kv()
        dns_zone_resource_ids = self.context.get_dns_zone_resource_ids_from_input()
        nginx = self.context.get_nginx()

        # update ManagedCluster object with app routing settings
        mc.ingress_profile = (
            mc.ingress_profile or
            self.models.ManagedClusterIngressProfile()  # pylint: disable=no-member
        )
        mc.ingress_profile.web_app_routing = (
            mc.ingress_profile.web_app_routing or
            self.models.ManagedClusterIngressProfileWebAppRouting()  # pylint: disable=no-member
        )
        if enable_app_routing is not None:
            if mc.ingress_profile.web_app_routing.enabled == enable_app_routing:
                error_message = (
                    "App Routing is already enabled.\n"
                    if enable_app_routing
                    else "App Routing is already disabled.\n"
                )
                raise CLIError(error_message)
            mc.ingress_profile.web_app_routing.enabled = enable_app_routing

        # enable keyvault secret provider addon
        if enable_keyvault_secret_provider:
            self._enable_keyvault_secret_provider_addon(mc)

        # modify DNS zone resource IDs
        if dns_zone_resource_ids:
            self._update_dns_zone_resource_ids(mc, dns_zone_resource_ids)

        # modify default nic config
        if nginx:
            self._update_app_routing_nginx(mc, nginx)

        # modify default domain
        enable_default_domain = self.context.get_enable_default_domain()
        disable_default_domain = self.context.get_disable_default_domain()
        if enable_default_domain or disable_default_domain:
            if mc.ingress_profile.web_app_routing.enabled:
                enable = not disable_default_domain
                mc.ingress_profile.web_app_routing.default_domain = (
                    self.models.ManagedClusterIngressDefaultDomainProfile(
                        enabled=enable
                    )
                )
            else:
                raise CLIError('App Routing must be enabled to modify the default domain.\n')

        return mc

    def _enable_keyvault_secret_provider_addon(self, mc: ManagedCluster) -> None:
        """Helper function to enable keyvault secret provider addon for the ManagedCluster object.

        :return: None
        """
        mc.addon_profiles = mc.addon_profiles or {}
        if not mc.addon_profiles.get(CONST_AZURE_KEYVAULT_SECRETS_PROVIDER_ADDON_NAME):
            mc.addon_profiles[
                CONST_AZURE_KEYVAULT_SECRETS_PROVIDER_ADDON_NAME
            ] = self.models.ManagedClusterAddonProfile(  # pylint: disable=no-member
                enabled=True,
                config={
                    CONST_SECRET_ROTATION_ENABLED: "false",
                    CONST_ROTATION_POLL_INTERVAL: "2m",
                },
            )
        elif not mc.addon_profiles[CONST_AZURE_KEYVAULT_SECRETS_PROVIDER_ADDON_NAME].enabled:
            mc.addon_profiles[CONST_AZURE_KEYVAULT_SECRETS_PROVIDER_ADDON_NAME].enabled = True
            mc.addon_profiles[CONST_AZURE_KEYVAULT_SECRETS_PROVIDER_ADDON_NAME].config = {
                CONST_SECRET_ROTATION_ENABLED: "false",
                CONST_ROTATION_POLL_INTERVAL: "2m",
            }

    def _update_app_routing_nginx(self, mc: ManagedCluster, nginx) -> None:
        """Helper function to set default nginx ingress controller config for app routing

        :return: None
        """
        # web app routing object has been created
        if mc.ingress_profile and mc.ingress_profile.web_app_routing and mc.ingress_profile.web_app_routing.enabled:
            if mc.ingress_profile.web_app_routing.nginx is None:
                mc.ingress_profile.web_app_routing.nginx = self.models.ManagedClusterIngressProfileNginx()
            mc.ingress_profile.web_app_routing.nginx.default_ingress_controller_type = nginx
        else:
            raise CLIError('App Routing must be enabled to modify the default nginx ingress controller.\n')

    # pylint: disable=too-many-nested-blocks
    def _update_dns_zone_resource_ids(self, mc: ManagedCluster, dns_zone_resource_ids) -> None:
        """Helper function to update dns zone resource ids in app routing addon.

        :return: None
        """
        add_dns_zone = self.context.get_add_dns_zone()
        delete_dns_zone = self.context.get_delete_dns_zone()
        update_dns_zone = self.context.get_update_dns_zone()
        attach_zones = self.context.get_attach_zones()

        if mc.ingress_profile and mc.ingress_profile.web_app_routing and mc.ingress_profile.web_app_routing.enabled:
            if add_dns_zone:
                mc.ingress_profile.web_app_routing.dns_zone_resource_ids = (
                    mc.ingress_profile.web_app_routing.dns_zone_resource_ids or []
                )
                for dns_zone_id in dns_zone_resource_ids:
                    if dns_zone_id not in mc.ingress_profile.web_app_routing.dns_zone_resource_ids:
                        mc.ingress_profile.web_app_routing.dns_zone_resource_ids.append(dns_zone_id)
                        if attach_zones:
                            try:
                                is_private_dns_zone = (
                                    parse_resource_id(dns_zone_id).get("type").lower() == "privatednszones"
                                )
                                role = CONST_PRIVATE_DNS_ZONE_CONTRIBUTOR_ROLE if is_private_dns_zone else \
                                    CONST_DNS_ZONE_CONTRIBUTOR_ROLE
                                if not add_role_assignment(
                                    self.cmd,
                                    role,
                                    mc.ingress_profile.web_app_routing.identity.object_id,
                                    False,
                                    scope=dns_zone_id
                                ):
                                    logger.warning(
                                        'Could not create a role assignment for App Routing. '
                                        'Are you an Owner on this subscription?')
                            except Exception as ex:
                                raise CLIError('Error in granting dns zone permissions to managed identity.\n') from ex
            elif delete_dns_zone:
                if mc.ingress_profile.web_app_routing.dns_zone_resource_ids:
                    dns_zone_resource_ids = [
                        x
                        for x in mc.ingress_profile.web_app_routing.dns_zone_resource_ids
                        if x not in dns_zone_resource_ids
                    ]
                    mc.ingress_profile.web_app_routing.dns_zone_resource_ids = dns_zone_resource_ids
                else:
                    raise CLIError('No DNS zone is used by App Routing.\n')
            elif update_dns_zone:
                mc.ingress_profile.web_app_routing.dns_zone_resource_ids = dns_zone_resource_ids
                if attach_zones:
                    try:
                        for dns_zone in dns_zone_resource_ids:
                            is_private_dns_zone = parse_resource_id(dns_zone).get("type").lower() == "privatednszones"
                            role = CONST_PRIVATE_DNS_ZONE_CONTRIBUTOR_ROLE if is_private_dns_zone else \
                                CONST_DNS_ZONE_CONTRIBUTOR_ROLE
                            if not add_role_assignment(
                                self.cmd,
                                role,
                                mc.ingress_profile.web_app_routing.identity.object_id,
                                False,
                                scope=dns_zone,
                            ):
                                logger.warning(
                                    'Could not create a role assignment for App Routing. '
                                    'Are you an Owner on this subscription?')
                    except Exception as ex:
                        raise CLIError('Error in granting dns zone permisions to managed identity.\n') from ex
        else:
            raise CLIError('App Routing must be enabled to modify DNS zone resource IDs.\n')

    def update_ingress_profile_gateway_api(self, mc: ManagedCluster) -> ManagedCluster:
        """Update Gateway API configuration in ingress profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        enable_gateway_api = self.context.get_enable_gateway_api()
        disable_gateway_api = self.context.get_disable_gateway_api()

        # Check for mutually exclusive arguments
        if enable_gateway_api and disable_gateway_api:
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-gateway-api and --disable-gateway-api at the same time."
            )

        if enable_gateway_api or disable_gateway_api:
            if mc.ingress_profile is None:
                mc.ingress_profile = self.models.ManagedClusterIngressProfile()  # pylint: disable=no-member
            if mc.ingress_profile.gateway_api is None:
                mc.ingress_profile.gateway_api = (
                    self.models.ManagedClusterIngressProfileGatewayConfiguration()  # pylint: disable=no-member
                )
            if enable_gateway_api:
                mc.ingress_profile.gateway_api.installation = CONST_MANAGED_GATEWAY_INSTALLATION_STANDARD
            elif disable_gateway_api:
                mc.ingress_profile.gateway_api.installation = CONST_MANAGED_GATEWAY_INSTALLATION_DISABLED

        return mc

    def update_ingress_profile_app_routing_istio(self, mc: ManagedCluster) -> ManagedCluster:
        """Update App Routing Istio configuration in ingress profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        enable_app_routing_istio = self.context.get_enable_app_routing_istio()
        disable_app_routing_istio = self.context.get_disable_app_routing_istio()

        # Check for mutually exclusive arguments
        if enable_app_routing_istio and disable_app_routing_istio:
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-app-routing-istio and --disable-app-routing-istio at the same time."
            )

        if enable_app_routing_istio or disable_app_routing_istio:
            if mc.ingress_profile is None:
                mc.ingress_profile = self.models.ManagedClusterIngressProfile()  # pylint: disable=no-member
            if mc.ingress_profile.web_app_routing is None:
                mc.ingress_profile.web_app_routing = (
                    self.models.ManagedClusterIngressProfileWebAppRouting()  # pylint: disable=no-member
                )
            if mc.ingress_profile.web_app_routing.gateway_api_implementations is None:
                mc.ingress_profile.web_app_routing.gateway_api_implementations = (
                    self.models.ManagedClusterWebAppRoutingGatewayAPIImplementations()  # pylint: disable=no-member
                )
            if enable_app_routing_istio:
                mc.ingress_profile.web_app_routing.gateway_api_implementations.app_routing_istio = (
                    self.models.ManagedClusterAppRoutingIstio(  # pylint: disable=no-member
                        mode=CONST_APP_ROUTING_ISTIO_MODE_ENABLED
                    )
                )
            elif disable_app_routing_istio:
                mc.ingress_profile.web_app_routing.gateway_api_implementations.app_routing_istio = (
                    self.models.ManagedClusterAppRoutingIstio(  # pylint: disable=no-member
                        mode=CONST_APP_ROUTING_ISTIO_MODE_DISABLED
                    )
                )

        return mc

    def update_node_provisioning_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Updates the nodeProvisioningProfile field of the managed cluster

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        mc = self.update_node_provisioning_mode(mc)
        mc = self.update_node_provisioning_default_pools(mc)

        return mc

    def update_node_disruption_policy(self, mc: ManagedCluster) -> ManagedCluster:
        """Updates the nodeDisruptionPolicy field of the managed cluster

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        policy = self.context.get_node_disruption_policy()
        if policy is not None:
            if mc.node_disruption_profile is None:
                mc.node_disruption_profile = (
                    self.models.NodeDisruptionProfile()  # pylint: disable=no-member
                )

            # set policy
            mc.node_disruption_profile.node_disruption_policy = policy

        return mc

    def update_ai_toolchain_operator(self, mc: ManagedCluster) -> ManagedCluster:
        """Updates the aiToolchainOperatorProfile field of the managed cluster

        :return: the ManagedCluster object
        """

        if self.context.get_ai_toolchain_operator(enable_validation=True):
            if mc.ai_toolchain_operator_profile is None:
                mc.ai_toolchain_operator_profile = self.models.ManagedClusterAIToolchainOperatorProfile()  # pylint: disable=no-member
            mc.ai_toolchain_operator_profile.enabled = True

        if self.context.get_disable_ai_toolchain_operator():
            if mc.ai_toolchain_operator_profile is None:
                mc.ai_toolchain_operator_profile = self.models.ManagedClusterAIToolchainOperatorProfile()  # pylint: disable=no-member
            mc.ai_toolchain_operator_profile.enabled = False
        return mc

    def update_bootstrap_profile(self, mc: ManagedCluster) -> ManagedCluster:
        self._ensure_mc(mc)

        bootstrap_artifact_source = self.context.get_bootstrap_artifact_source()
        bootstrap_container_registry_resource_id = self.context.get_bootstrap_container_registry_resource_id()
        if bootstrap_artifact_source is not None:
            if bootstrap_artifact_source != CONST_ARTIFACT_SOURCE_CACHE and bootstrap_container_registry_resource_id:
                raise MutuallyExclusiveArgumentError(
                    "Cannot specify --bootstrap-container-registry-resource-id when "
                    "--bootstrap-artifact-source is not Cache."
                )
            if mc.bootstrap_profile is None:
                mc.bootstrap_profile = self.models.ManagedClusterBootstrapProfile()  # pylint: disable=no-member
            mc.bootstrap_profile.artifact_source = bootstrap_artifact_source
            mc.bootstrap_profile.container_registry_id = bootstrap_container_registry_resource_id

        return mc

    def update_static_egress_gateway(self, mc: ManagedCluster) -> ManagedCluster:
        """Update static egress gateway addon for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        if self.context.get_enable_static_egress_gateway():
            if mc.network_profile is None:
                raise UnknownError(
                    "Unexpectedly get an empty network profile in the process of updating static-egress-gateway config."
                )
            if mc.network_profile.static_egress_gateway_profile is None:
                mc.network_profile.static_egress_gateway_profile = (
                    self.models.ManagedClusterStaticEgressGatewayProfile()  # pylint: disable=no-member
                )
            mc.network_profile.static_egress_gateway_profile.enabled = True

        if self.context.get_disable_static_egress_gateway():
            if mc.network_profile is None:
                raise UnknownError(
                    "Unexpectedly get an empty network profile in the process of updating static-egress-gateway config."
                )
            if mc.network_profile.static_egress_gateway_profile is None:
                mc.network_profile.static_egress_gateway_profile = (
                    self.models.ManagedClusterStaticEgressGatewayProfile()  # pylint: disable=no-member
                )
            mc.network_profile.static_egress_gateway_profile.enabled = False
        return mc

    def update_health_monitor_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Update health monitor profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        enable = self.context.get_enable_continuous_control_plane_and_addon_monitor()
        disable = self.context.get_disable_continuous_control_plane_and_addon_monitor()
        enable_on_demand = self.context.get_enable_on_demand_monitor()
        disable_on_demand = self.context.get_disable_on_demand_monitor()

        if not enable and not disable and not enable_on_demand and not disable_on_demand:
            return mc
        if enable and disable:
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-continuous-control-plane-and-addon-monitor and "
                "--disable-continuous-control-plane-and-addon-monitor at the same time."
            )
        if enable_on_demand and disable_on_demand:
            raise MutuallyExclusiveArgumentError(
                "Cannot specify --enable-on-demand-monitor and "
                "--disable-on-demand-monitor at the same time."
            )

        if mc.health_monitor_profile is None:
            mc.health_monitor_profile = (
                self.models.ManagedClusterHealthMonitorProfile()  # pylint: disable=no-member
            )
        if enable or disable:
            mc.health_monitor_profile.enable_continuous_control_plane_and_addon_monitor = bool(enable)
        if enable_on_demand or disable_on_demand:
            mc.health_monitor_profile.enable_on_demand_monitor = bool(enable_on_demand)

        return mc

    def update_imds_restriction(self, mc: ManagedCluster) -> ManagedCluster:
        """Update imds restriction for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        original_imds_restriction = 'IMDS'  # default value is IMDS
        if mc.network_profile and mc.network_profile.pod_link_local_access:
            original_imds_restriction = mc.network_profile.pod_link_local_access
        target_imds_restriction = ''
        if self.context.get_enable_imds_restriction():
            mc.network_profile.pod_link_local_access = CONST_IMDS_RESTRICTION_ENABLED
            target_imds_restriction = CONST_IMDS_RESTRICTION_ENABLED
        if self.context.get_disable_imds_restriction():
            mc.network_profile.pod_link_local_access = CONST_IMDS_RESTRICTION_DISABLED
            target_imds_restriction = CONST_IMDS_RESTRICTION_DISABLED

        if target_imds_restriction != '' and original_imds_restriction != target_imds_restriction:
            target_behavior = ("enabled" if target_imds_restriction == CONST_IMDS_RESTRICTION_ENABLED else "disabled")
            msg = (
                f"You're going to update cluster imds restriction to '{target_behavior}' "
                "This change will take effect after you upgrade the cluster. Proceed?"
            )
            if not self.context.get_yes() and not prompt_y_n(msg, default="n"):
                raise DecoratorEarlyExitException()
        return mc

    def update_vmas_to_vms(self, mc: ManagedCluster) -> ManagedCluster:
        """Update the agent pool profile type from VMAS to VMS and LB sku to standard

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        if self.context.get_migrate_vmas_to_vms():
            msg = (
                "\nWARNING: This operation will be disruptive to your workload while underway. "
                "Do you wish to continue?"
            )
            if not self.context.get_yes() and not prompt_y_n(msg, default="n"):
                raise DecoratorEarlyExitException()
            # Ensure we have valid vmas AP
            if len(mc.agent_pool_profiles) == 1 and mc.agent_pool_profiles[0].type in (
                CONST_AVAILABILITY_SET,
                CONST_VIRTUAL_MACHINES,
            ):
                mc.agent_pool_profiles[0].type = CONST_VIRTUAL_MACHINES
            else:
                raise CLIError('This is not a valid VMAS cluster, we cannot proceed with the migration.')

            if mc.network_profile.load_balancer_sku == CONST_LOAD_BALANCER_SKU_BASIC:
                mc.network_profile.load_balancer_sku = CONST_LOAD_BALANCER_SKU_STANDARD

            mc.agent_pool_profiles[0].count = None
            mc.agent_pool_profiles[0].vm_size = None

        return mc

    def update_http_proxy_enabled(self, mc: ManagedCluster) -> ManagedCluster:
        """Update http proxy config for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        if self.context.get_disable_http_proxy():
            if mc.http_proxy_config is None:
                mc.http_proxy_config = (
                    self.models.ManagedClusterHTTPProxyConfig()  # pylint: disable=no-member
                )
            mc.http_proxy_config.enabled = False

        if self.context.get_enable_http_proxy():
            if mc.http_proxy_config is None:
                mc.http_proxy_config = (
                    self.models.ManagedClusterHTTPProxyConfig()  # pylint: disable=no-member
                )
            mc.http_proxy_config.enabled = True

        return mc

    def update_upstream_kubescheduler_user_configuration(self, mc: ManagedCluster) -> ManagedCluster:
        """Update user-defined scheduler configuration for kube-scheduler upstream for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        if self.context.get_enable_upstream_kubescheduler_user_configuration():
            if mc.scheduler_profile is None:
                mc.scheduler_profile = self.models.SchedulerProfile()  # pylint: disable=no-member
            if mc.scheduler_profile.upstream is None:
                mc.scheduler_profile.upstream = self.models.SchedulerInstanceProfile()  # pylint: disable=no-member
            mc.scheduler_profile.upstream.scheduler_config_mode = (
                self.models.SchedulerConfigMode.MANAGED_BY_CRD  # pylint: disable=no-member
            )

        if self.context.get_disable_upstream_kubescheduler_user_configuration():
            if mc.scheduler_profile is None:
                mc.scheduler_profile = self.models.SchedulerProfile()  # pylint: disable=no-member
            if mc.scheduler_profile.upstream is None:
                mc.scheduler_profile.upstream = self.models.SchedulerInstanceProfile()  # pylint: disable=no-member
            mc.scheduler_profile.upstream.scheduler_config_mode = (
                self.models.SchedulerConfigMode.DEFAULT  # pylint: disable=no-member
            )

        return mc

    def _ensure_azure_monitor_profile(self, mc: ManagedCluster) -> None:
        """Ensure azure monitor profile exists on the managed cluster."""
        if mc.azure_monitor_profile is None:
            mc.azure_monitor_profile = self.models.ManagedClusterAzureMonitorProfile()

    def _ensure_container_insights(self, mc: ManagedCluster):
        """Ensure the AMP containerInsights profile exists and return it."""
        self._ensure_azure_monitor_profile(mc)
        if mc.azure_monitor_profile.container_insights is None:
            mc.azure_monitor_profile.container_insights = (
                self.models.ManagedClusterAzureMonitorProfileContainerInsights()
            )
        return mc.azure_monitor_profile.container_insights

    def _setup_azure_monitor_logs(self, mc: ManagedCluster) -> None:
        """Set up Azure Monitor logs configuration."""

        # Onboarding runs at most once per command. The update flow reaches this handler twice:
        # the extension drives it from update_addon_profiles, which every supported CLI core
        # calls, and CLI core >= 2.91 also drives it from its own update_azure_monitor_logs
        # callback. Onboarding is not repeatable, so a second pass would see the profile the
        # first one just wrote and fail the command on the "already enabled" guard below, before
        # the cluster is ever sent to ARM. The disable path needs no equivalent because it
        # already returns early once monitoring is off.
        if self.context.get_intermediate("azure_monitor_logs_setup_done", False):
            return

        addon_consts = self.context.get_addon_consts()

        # The Azure Monitor Profile is managed-identity only, so a service principal cluster can
        # never authenticate to the workspace. Reject before a default workspace is created.
        _raise_if_service_principal_cluster(mc)

        # --enable-azure-monitor-logs onboards through the Azure Monitor Profile, which is managed
        # identity only. A cluster already onboarded with legacy (shared key) authentication keeps
        # that authentication mode on the server side, so this flag cannot be honoured as asked.
        # Reject it up front, before a default workspace is created, rather than silently leaving
        # the cluster on legacy auth. This is checked before the "already enabled" guard below so
        # the more actionable migration message wins for a legacy-auth cluster.
        if not _is_monitoring_aad_auth(mc, addon_consts):
            raise ArgumentUsageError(
                "Azure Monitor logs is already enabled on this cluster using legacy "
                "(non-managed-identity) authentication. '--enable-azure-monitor-logs' requires "
                "managed identity authentication. Migrate the cluster to managed identity "
                "authentication first, then retry. See "
                "https://learn.microsoft.com/en-us/azure/azure-monitor/containers/"
                "container-insights-authentication?tabs=cli#migrate-to-managed-identity-authentication"
            )

        # Re-onboarding an already onboarded cluster is rejected, matching the behaviour of
        # 'az aks enable-addons -a monitoring'. Silently re-running would otherwise recreate the
        # default workspace and re-provision DCR/DCRA artifacts for a cluster that is already set
        # up, which hides configuration mistakes such as a mistyped --workspace-resource-id.
        if _is_monitoring_enabled_on_mc(mc, addon_consts):
            raise ArgumentUsageError(
                "Azure Monitor logs is already enabled for this managed cluster.\n"
                "To change the Azure Monitor logs configuration, run "
                "'az aks update --disable-azure-monitor-logs' before enabling it again."
            )

        # Get or create workspace resource ID
        workspace_resource_id = self.context.raw_param.get("workspace_resource_id")
        if not workspace_resource_id:
            ensure_workspace_func = (
                self.context.external_functions.ensure_default_log_analytics_workspace_for_monitoring)
            workspace_resource_id = ensure_workspace_func(
                self.cmd,
                self.context.get_subscription_id(),
                self.context.get_resource_group_name()
            )

        # Sanitize and configure
        sanitize_func = self.context.external_functions.sanitize_loganalytics_ws_resource_id
        workspace_resource_id = sanitize_func(workspace_resource_id)

        # Write the Azure Monitor Profile rather than the legacy omsagent addon. No auth mode is
        # recorded here: the RP derives it, defaulting new onboardings (and re-enables of a
        # disabled addon) to managed identity, while preserving the existing useAADAuth value on a
        # cluster that is already onboarded with legacy shared-key auth.
        container_insights = self._ensure_container_insights(mc)

        # The guards above reject clusters that are already enabled, so reaching here is always a
        # genuine onboarding rather than a reconfigure. Start from the documented defaults so the
        # result does not depend on what a previous onboarding left behind: the RP copies a
        # containerInsights field onto the cluster only when that field is present on the request,
        # so a stale syslog port, scraping choice or container network logs setting would otherwise
        # be inherited silently. Values the user asked for are applied on top of this below and by
        # update_azure_monitor_logs_settings, which runs later in the update flow.
        _reset_container_insights_to_defaults(container_insights)
        container_insights.enabled = True
        container_insights.log_analytics_workspace_resource_id = workspace_resource_id

        # Reaching here means a genuine onboarding: the guards above reject service principal
        # clusters, legacy-auth clusters and clusters that are already enabled. The DCR and the
        # DCRA therefore always have to be provisioned, otherwise the agent is deployed with no
        # data collection rule attached and no logs are ever ingested.

        # Container network logs are applied here as well as in update_monitoring_profile_flow_logs,
        # because that method may run before this one depending on the order the base class invokes
        # them. Both write the same value, so the result is order-independent.
        container_network_logs_enabled = self.context.get_container_network_logs(mc)
        if container_network_logs_enabled is not None:
            container_insights.container_network_logs = (
                CONST_CONTAINER_NETWORK_LOGS_ENABLED
                if container_network_logs_enabled
                else CONST_CONTAINER_NETWORK_LOGS_DISABLED
            )

        # Provisioned once the profile above is fully built, so the DCR reflects the final shape.
        self._provision_azure_monitor_logs_dcr(mc, addon_consts)

        self.context.set_intermediate("monitoring_addon_enabled", True, overwrite_exists=True)
        self.context.set_intermediate("azure_monitor_logs_setup_done", True, overwrite_exists=True)

    def _provision_azure_monitor_logs_dcr(self, mc: ManagedCluster, addon_consts: dict) -> None:
        """Create the DCR and DCRA before the cluster PUT.

        'az aks enable-addons -a monitoring' provisions these artifacts first and only then
        updates the cluster, so by the time the RP rolls out the ama-logs DaemonSet the data
        collection rule is already associated and mdsd downloads it within seconds.

        Deferring the work to postprocessing_after_mc_created inverts that order: the agent
        starts before the DCRA exists, finds no configuration to download, and then backs off
        for several minutes before retrying. The agent ingests nothing for the whole of that
        window and restarts once the configuration finally arrives, because its liveness probe
        treats the newly appeared DCR as a configuration change. Provisioning up front keeps
        the flag's behaviour identical to the addon it replaces.
        """
        monitoring_profile = _build_monitoring_addon_shim(mc, self.models, addon_consts)
        if not (monitoring_profile and monitoring_profile.enabled):
            return

        data_collection_settings = self.context.get_data_collection_settings()

        self.context.external_functions.ensure_container_insights_for_monitoring(
            self.cmd,
            monitoring_profile,
            self.context.get_subscription_id(),
            self.context.get_resource_group_name(),
            self.context.get_name(),
            mc.location or self.context.get_location(),
            remove_monitoring=False,
            # The legacy-auth guard in _setup_azure_monitor_logs has already rejected anything
            # that is not managed identity, so the AAD route is the only reachable one here.
            aad_route=True,
            create_dcr=True,
            create_dcra=True,
            enable_syslog=self.context.get_enable_syslog(),
            data_collection_settings=data_collection_settings,
            is_private_cluster=(
                self.context.get_enable_private_cluster() or _is_private_cluster_on_mc(mc)
            ),
            ampls_resource_id=self.context.get_ampls_resource_id(),
            enable_high_log_scale_mode=self.context.get_enable_high_log_scale_mode(),
        )

    def _disable_azure_monitor_logs(self, mc: ManagedCluster) -> None:
        """Disable Azure Monitor logs configuration."""
        addon_consts = self.context.get_addon_consts()

        # Azure Monitor logs may be on through the AMP profile, or through the legacy addon on
        # clusters onboarded before the AMP switch. Absence of the addon must not short-circuit
        # the disable.
        azure_monitor_logs_enabled = _is_monitoring_enabled_on_mc(mc, addon_consts)

        if not azure_monitor_logs_enabled:
            return

        # OpenTelemetry logs and traces are collected by the Container Insights agent, so disabling
        # Azure Monitor logs necessarily turns them off too. The confirmation is normally taken up
        # front by confirm_monitoring_disables, before any cleanup has run; this call only prompts
        # when the handler is driven directly.
        opentelemetry_logs_enabled = _is_opentelemetry_logs_traces_enabled(mc)
        self._confirm_disable_azure_monitor_logs(mc)

        # Perform DCR/DCRA cleanup BEFORE disabling (same as aks_disable_addons lines 2796-2822).
        # Only MSI-auth clusters have a DCR/DCRA to clean up, so decide from local state first to
        # avoid an ARM round trip when there is nothing to do. The auth mode has to come from the
        # omsagent addon: the RP mirrors legacy shared-key clusters into the AMP profile, so the
        # presence of that profile says nothing about how the agent authenticates.
        msi_auth_enabled = _is_monitoring_aad_auth(mc, addon_consts)

        if msi_auth_enabled:
            # Fetch the current cluster state from Azure (same as aks_disable_addons line 2791) and
            # drive cleanup off whichever profile carries the workspace.
            current_cluster = self.client.get(self.context.get_resource_group_name(), self.context.get_name())
            monitoring_profile = _build_monitoring_addon_shim(current_cluster, self.models, addon_consts)

            if monitoring_profile and monitoring_profile.enabled:
                try:
                    self.context.external_functions.ensure_container_insights_for_monitoring(
                        self.cmd,
                        monitoring_profile,
                        self.context.get_subscription_id(),
                        self.context.get_resource_group_name(),
                        self.context.get_name(),
                        current_cluster.location,
                        remove_monitoring=True,
                        aad_route=_is_monitoring_aad_auth(current_cluster, addon_consts),
                        create_dcr=False,
                        create_dcra=True,
                        enable_syslog=False,
                        data_collection_settings=None,
                        ampls_resource_id=None,
                        enable_high_log_scale_mode=False
                    )
                except TypeError:
                    # Ignore TypeError just like aks_disable_addons does (line 2823)
                    pass

        # Disable through the AMP profile. The RP keeps the legacy addon in sync, so the addon
        # object is intentionally left untouched here. Every containerInsights field is reset to
        # its default so a later --enable-azure-monitor-logs starts from a clean profile instead
        # of silently inheriting the old workspace, syslog port, scraping choice or CNL setting.
        _reset_container_insights_to_defaults(self._ensure_container_insights(mc))

        # Also disable OpenTelemetry logs when disabling Azure Monitor logs
        if opentelemetry_logs_enabled:
            mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.enabled = False
            # Clear the ports when disabling OpenTelemetry logs
            mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.http_port = None
            mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.grpc_port = None

    def _disable_azure_monitor_metrics(self, mc: ManagedCluster) -> None:
        """Disable Azure Monitor metrics configuration."""
        # Check if Azure Monitor metrics are currently enabled
        azure_monitor_metrics_enabled = (
            mc.azure_monitor_profile and
            mc.azure_monitor_profile.metrics and
            mc.azure_monitor_profile.metrics.enabled
        )

        # If Azure Monitor metrics are not enabled, there's nothing to disable
        if not azure_monitor_metrics_enabled:
            return

        # OpenTelemetry metrics are ingested through the managed Prometheus pipeline that Azure
        # Monitor metrics sets up, so disabling the parent necessarily turns them off too. The
        # confirmation is normally taken up front by confirm_monitoring_disables, before any
        # cleanup has run; this call only prompts when the handler is driven directly.
        opentelemetry_metrics_enabled = _is_opentelemetry_metrics_enabled(mc)
        self._confirm_disable_azure_monitor_metrics(mc)

        # Disable Azure Monitor metrics
        if mc.azure_monitor_profile is None:
            mc.azure_monitor_profile = self.models.ManagedClusterAzureMonitorProfile()  # pylint: disable=no-member
        mc.azure_monitor_profile.metrics = (
            self.models.ManagedClusterAzureMonitorProfileMetrics(enabled=False)  # pylint: disable=no-member
        )

        # Also disable OpenTelemetry metrics when disabling Azure Monitor metrics
        if opentelemetry_metrics_enabled:
            mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics.enabled = False
            # Clear the ports when disabling OpenTelemetry metrics
            mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics.http_port = None
            mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics.grpc_port = None

    def _monitoring_disables_confirmed(self) -> bool:
        return self.context.get_intermediate("monitoring_disables_confirmed", default_value=False)

    def _confirm_disable_azure_monitor_logs(self, mc: ManagedCluster) -> None:
        """Take the confirmation for a logs disable that also turns OpenTelemetry logs/traces off.

        Returns without prompting once confirm_monitoring_disables has already collected it, so
        the question is asked exactly once per command no matter which path reaches here.
        """
        if not self.context.get_disable_azure_monitor_logs():
            return
        if not _is_monitoring_enabled_on_mc(mc, self.context.get_addon_consts()):
            return
        if not _is_opentelemetry_logs_traces_enabled(mc):
            return
        if self.context.get_yes() or self._monitoring_disables_confirmed():
            return

        msg = (
            "OpenTelemetry logs and traces are enabled on this cluster and are collected by "
            "Azure Monitor logs. Disabling Azure Monitor logs will also disable OpenTelemetry "
            "logs and traces. Do you want to continue?"
        )
        if not prompt_y_n(msg, default="n"):
            raise DecoratorEarlyExitException()

    def _confirm_disable_azure_monitor_metrics(self, mc: ManagedCluster) -> None:
        """Take the confirmation for a metrics disable that also turns OpenTelemetry metrics off.

        See _confirm_disable_azure_monitor_logs for why this can be a no-op.
        """
        if not self.context.get_disable_azure_monitor_metrics():
            return
        # Mirror the handler's own guards so no question is asked for a disable that would not
        # actually turn anything off.
        if not _is_azure_monitor_metrics_enabled(mc) or not _is_opentelemetry_metrics_enabled(mc):
            return
        if self.context.get_yes() or self._monitoring_disables_confirmed():
            return

        msg = (
            "Disabling Azure Monitor metrics will also disable OpenTelemetry metrics. "
            "Do you want to continue?"
        )
        if not prompt_y_n(msg, default="n"):
            raise DecoratorEarlyExitException()

    def confirm_monitoring_disables(self, mc: ManagedCluster) -> None:
        """Collect every monitoring disable confirmation before any cleanup runs.

        --disable-azure-monitor-logs deletes the data collection rule and association in Azure
        before the cluster PUT happens, and it runs from update_addon_profiles, which the base
        update flow calls well before the metrics profile is touched. Prompting from inside each
        handler therefore means the logs collection resources are already gone by the time the
        metrics question is asked, so declining it aborts the command with Container Insights
        still reporting as enabled on the cluster while its DCR and DCRA no longer exist. Asking
        everything up front keeps the command all or nothing.

        :return: None
        """
        self._ensure_mc(mc)

        self._confirm_disable_azure_monitor_logs(mc)
        self._confirm_disable_azure_monitor_metrics(mc)
        self.context.set_intermediate("monitoring_disables_confirmed", True, overwrite_exists=True)

    def update_addon_profiles(self, mc: ManagedCluster) -> ManagedCluster:
        """Update addon profiles for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        # Take every monitoring disable confirmation before the logs disable below starts deleting
        # collection resources, so a later declined prompt cannot leave the cluster half torn down.
        self.confirm_monitoring_disables(mc)

        # Call the parent class method to handle base addon profile updates
        # (including Azure Keyvault Secrets Provider secret rotation settings)
        mc = super().update_addon_profiles(mc)

        # Handle enable Azure Monitor logs
        if self.context.get_enable_azure_monitor_logs():
            self._setup_azure_monitor_logs(mc)

        # Handle disable Azure Monitor logs
        if self.context.get_disable_azure_monitor_logs():
            self._disable_azure_monitor_logs(mc)

        return mc

    def update_azure_monitor_logs_settings(self, mc: ManagedCluster) -> ManagedCluster:
        """Update the AMP containerInsights tuning settings for the ManagedCluster object.

        These flags are independent of --enable-azure-monitor-logs, so they also apply to a
        cluster where Azure Monitor logs is already enabled. When none of the flags are given
        nothing is touched, which keeps the rest of the monitoring configuration intact.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        # These flags require DCR reprovisioning. Skip it when enabling logs (the DCR is created
        # inline) or disabling logs (the DCR is removed). Read them before the cluster PUT so
        # invalid data collection settings fail before postprocessing.
        enable_syslog = self.context.get_enable_syslog()
        data_collection_settings = self.context.get_data_collection_settings()
        ampls_resource_id = self.context.get_ampls_resource_id()
        if (
            (
                enable_syslog is not None or
                data_collection_settings is not None or
                ampls_resource_id is not None
            ) and
            not self.context.raw_param.get("enable_azure_monitor_logs") and
            not self.context.raw_param.get("disable_azure_monitor_logs")
        ):
            self.context.set_intermediate(
                "monitoring_addon_postprocessing_required", True, overwrite_exists=True
            )

        syslog_port = self.context.get_syslog_port()
        disable_prometheus_scraping = self.context.get_disable_prometheus_metrics_scraping()
        if syslog_port is None and disable_prometheus_scraping is None:
            return mc

        _apply_container_insights_settings(
            self._ensure_container_insights(mc), syslog_port, disable_prometheus_scraping
        )
        return mc

    def update_control_plane_scaling_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Update the control plane scaling profile for the ManagedCluster object.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        control_plane_scaling_size = self.context.get_control_plane_scaling_size()
        if control_plane_scaling_size is not None:
            if mc.control_plane_scaling_profile is None:
                mc.control_plane_scaling_profile = (
                    self.models.ManagedClusterControlPlaneScalingProfile(  # pylint: disable=no-member
                        scaling_size=control_plane_scaling_size,
                    )
                )
            else:
                mc.control_plane_scaling_profile.scaling_size = control_plane_scaling_size

        return mc

    def update_hosted_system_profile(self, mc: ManagedCluster) -> ManagedCluster:
        """Update hostedSystemProfile for the ManagedCluster object.

        Supports converting an existing Automatic cluster to a Managed System Pool (hosted
        system) cluster, optionally with BYO VNet subnets.

        :return: the ManagedCluster object
        """
        self._ensure_mc(mc)

        self.context.validate_byo_hobo_subnet_trio()
        if not self.context.get_enable_hosted_system():
            return mc

        if mc.hosted_system_profile is None:
            mc.hosted_system_profile = self.models.ManagedClusterHostedSystemProfile()  # pylint: disable=no-member
        mc.hosted_system_profile.enabled = True

        # Already validated above, so read the raw values rather than the getters,
        # which would re-run that validation.
        system_node_subnet_id = self.context.raw_param.get("system_node_subnet_id")
        node_subnet_id = self.context.raw_param.get("node_subnet_id")
        if system_node_subnet_id:
            mc.hosted_system_profile.system_node_subnet_id = system_node_subnet_id
        if node_subnet_id:
            mc.hosted_system_profile.node_subnet_id = node_subnet_id

        return mc

    def update_mc_profile_preview(self) -> ManagedCluster:
        """The overall controller used to update the preview ManagedCluster profile.

        The completely updated ManagedCluster object will later be passed as a parameter to the underlying SDK
        (mgmt-containerservice) to send the actual request.

        :return: the ManagedCluster object
        """
        self.context.validate_inputs_before_role_assignments()
        mc = self.update_mc_profile_default()

        # update pod identity profile
        mc = self.update_pod_identity_profile(mc)
        # update workload identity profile
        mc = self.update_workload_identity_profile(mc)
        # update image cleaner
        mc = self.update_image_cleaner(mc)
        # update image integrity
        mc = self.update_image_integrity(mc)
        # update FIPS mode at the cluster level
        mc = self.update_enable_fips(mc)
        # update node hardening at the cluster level
        mc = self.update_enable_node_hardening(mc)
        # update service account image pull
        mc = self.update_service_account_image_pull(mc)
        # update KMS infrastructure encryption
        mc = self.update_kms_pmk_cmk(mc)
        # update workload auto scaler profile
        mc = self.update_workload_auto_scaler_profile(mc)
        # Note: update_addon_profiles is already called by base class (update_mc_profile_default)
        # so we don't call it again here to avoid duplicate processing
        # update azure monitor metrics profile
        mc = self.update_azure_monitor_profile(mc)
        # update azure monitor logs (container insights) settings
        mc = self.update_azure_monitor_logs_settings(mc)
        # update vpa
        mc = self.update_vpa(mc)
        # update optimized addon scaling
        mc = self.update_optimized_addon_scaling(mc)
        # update creation data
        mc = self.update_creation_data(mc)
        # update linux profile
        mc = self.update_linux_profile(mc)
        # update network profile
        mc = self.update_network_profile(mc)
        # update outbound type
        mc = self.update_outbound_type_in_network_profile(mc)
        # update loadbalancer profile
        mc = self.update_load_balancer_profile(mc)
        # update natgateway profile
        mc = self.update_nat_gateway_profile(mc)
        # update kube proxy config
        mc = self.update_kube_proxy_config(mc)
        # update application load balancer profile
        mc = self.update_application_load_balancer_profile(mc)
        # update ingress profile gateway api
        mc = self.update_ingress_profile_gateway_api(mc)
        # update app routing istio profile
        mc = self.update_ingress_profile_app_routing_istio(mc)
        # update custom ca trust certificates
        mc = self.update_custom_ca_trust_certificates(mc)
        # update run command
        mc = self.update_run_command(mc)
        # update node resource group profile
        mc = self.update_node_resource_group_profile(mc)
        # update auto upgrade profile
        mc = self.update_auto_upgrade_profile(mc)
        # update cluster upgrade settings profile
        mc = self.update_upgrade_settings(mc)
        # update nodepool initialization taints
        mc = self.update_nodepool_initialization_taints_mc(mc)
        # update acns in network_profile
        mc = self.update_acns_in_network_profile(mc)
        # update update_monitoring_profile_flow_logs
        # Only call here if the base class doesn't already call it in update_mc_profile_default
        # (CLI >= 2.84.0 added this call to the base class)
        if not hasattr(super(), 'update_monitoring_profile_flow_logs'):
            mc = self.update_monitoring_profile_flow_logs(mc)
        # update kubernetes support plan
        mc = self.update_k8s_support_plan(mc)
        # update AI toolchain operator
        mc = self.update_ai_toolchain_operator(mc)
        # update azure container storage
        mc = self.update_azure_container_storage(mc)
        # update node provisioning profile
        mc = self.update_node_provisioning_profile(mc)
        # update bootstrap profile
        mc = self.update_bootstrap_profile(mc)
        # update static egress gateway
        mc = self.update_static_egress_gateway(mc)
        # update health monitor profile
        mc = self.update_health_monitor_profile(mc)
        # update imds restriction
        mc = self.update_imds_restriction(mc)
        # update VMAS to VMS
        mc = self.update_vmas_to_vms(mc)
        # update http proxy config
        mc = self.update_http_proxy_enabled(mc)
        # update user-defined scheduler configuration for kube-scheduler upstream
        mc = self.update_upstream_kubescheduler_user_configuration(mc)
        # update node disruption policy
        mc = self.update_node_disruption_policy(mc)
        # update control plane scaling profile
        mc = self.update_control_plane_scaling_profile(mc)
        # update hosted system profile (non-HOBO to HOBO conversion)
        mc = self.update_hosted_system_profile(mc)
        # update ManagedSystem pools, must at end
        mc = self.update_managed_system_pools(mc)

        return mc

    def check_is_postprocessing_required(self, mc: ManagedCluster) -> bool:
        """Helper function to check if postprocessing is required after sending a PUT request to create the cluster.

        :return: bool
        """
        postprocessing_required = super().check_is_postprocessing_required(mc)
        if not postprocessing_required:
            enable_azure_container_storage = self.context.get_intermediate(
                "enable_azure_container_storage", default_value=False
            )
            disable_azure_container_storage = self.context.get_intermediate(
                "disable_azure_container_storage", default_value=False
            )
            enable_distributed_accelerator = self.context.get_intermediate(
                "enable_distributed_accelerator", default_value=False
            )
            disable_distributed_accelerator = self.context.get_intermediate(
                "disable_distributed_accelerator", default_value=False
            )
            keyvault_id = self.context.get_keyvault_id()
            enable_azure_keyvault_secrets_provider_addon = self.context.get_enable_kv() or (
                mc.addon_profiles and mc.addon_profiles.get(CONST_AZURE_KEYVAULT_SECRETS_PROVIDER_ADDON_NAME)
                and mc.addon_profiles[CONST_AZURE_KEYVAULT_SECRETS_PROVIDER_ADDON_NAME].enabled)
            monitoring_addon_postprocessing_required = self.context.get_intermediate(
                "monitoring_addon_postprocessing_required", default_value=False
            )
            enable_backup = self.context.raw_param.get("enable_backup", False)
            # Note: monitoring_addon_disable_postprocessing_required is no longer used - cleanup is done upfront
            # pylint: disable=too-many-boolean-expressions
            if (enable_azure_container_storage or disable_azure_container_storage) or \
               (enable_distributed_accelerator or disable_distributed_accelerator) or \
               self.context.get_intermediate("enable_azure_managed_lustre", default_value=False) or \
               self.context.get_intermediate("disable_azure_managed_lustre", default_value=False) or \
               (keyvault_id and enable_azure_keyvault_secrets_provider_addon) or \
               (monitoring_addon_postprocessing_required) or \
               enable_backup:
                return True
        return postprocessing_required

    # pylint: disable=too-many-statements
    # pylint: disable=too-many-locals
    def postprocessing_after_mc_created(self, cluster: ManagedCluster) -> None:
        self._postprocessing_before_lustre(cluster)
        try:
            if self.context.get_intermediate("enable_azure_managed_lustre", default_value=False):
                self.context.external_functions.perform_enable_azure_managed_lustre(
                    self.cmd, self.context.get_resource_group_name(), self.context.get_name()
                )
            if self.context.get_intermediate("disable_azure_managed_lustre", default_value=False):
                self.context.external_functions.perform_disable_azure_managed_lustre(
                    self.cmd, self.context.get_resource_group_name(), self.context.get_name(), yes=True,
                )
        except (CLIError, AzureError):
            logger.error("The cluster request succeeded, but the Azure Managed Lustre operation failed.")
            raise

    def _postprocessing_before_lustre(self, cluster: ManagedCluster) -> None:
        """Postprocessing performed after the cluster is created.

        :return: None
        """
        super().postprocessing_after_mc_created(cluster)

        # Handle monitoring addon postprocessing (enable case)
        monitoring_addon_postprocessing_required = self.context.get_intermediate(
            "monitoring_addon_postprocessing_required", default_value=False
        )
        if monitoring_addon_postprocessing_required:
            addon_consts = self.context.get_addon_consts()

            monitoring_profile = _build_monitoring_addon_shim(cluster, self.models, addon_consts)

            # Only MSI-auth clusters get a DCR. The auth mode is derived from the omsagent addon
            # because the RP mirrors legacy shared-key clusters into the AMP profile, so AMP
            # presence alone cannot distinguish the two.
            msi_auth_enabled = _is_monitoring_aad_auth(cluster, addon_consts)

            if monitoring_profile and monitoring_profile.enabled and msi_auth_enabled:
                # Oversized settings are rejected by the getter rather than dropped here, so that
                # the command fails with an actionable error instead of quietly collecting the
                # default set of data.
                data_collection_settings = self.context.get_data_collection_settings()

                self.context.external_functions.ensure_container_insights_for_monitoring(
                    self.cmd,
                    monitoring_profile,
                    self.context.get_subscription_id(),
                    self.context.get_resource_group_name(),
                    self.context.get_name(),
                    self.context.get_location(),
                    remove_monitoring=False,
                    aad_route=msi_auth_enabled,
                    create_dcr=True,
                    create_dcra=True,
                    enable_syslog=self.context.get_enable_syslog(),
                    data_collection_settings=data_collection_settings,
                    is_private_cluster=(
                        self.context.get_enable_private_cluster() or
                        _is_private_cluster_on_mc(cluster)
                    ),
                    ampls_resource_id=self.context.get_ampls_resource_id(),
                    enable_high_log_scale_mode=self.context.get_enable_high_log_scale_mode(),
                    # This is the reconfigure path: the cluster is already onboarded and only
                    # the settings named on the command line should change. Everything else is
                    # carried over from the existing DCR rather than reset to its default.
                    preserve_existing_dcr_settings=True,
                )

        # Monitoring addon disable cleanup is now done upfront in _disable_azure_monitor_logs (not in postprocessing)
        # This matches the pattern from aks_disable_addons lines 2796-2822 where cleanup happens BEFORE the PUT

        enable_azure_container_storage = self.context.get_intermediate("enable_azure_container_storage")
        disable_azure_container_storage = self.context.get_intermediate("disable_azure_container_storage")
        container_storage_version = self.context.get_intermediate("container_storage_version")

        is_extension_installed = self.context.get_intermediate("is_extension_installed")
        is_azureDisk_enabled = self.context.get_intermediate("is_azureDisk_enabled")
        is_elasticSan_enabled = self.context.get_intermediate("is_elasticSan_enabled")
        is_ephemeralDisk_localssd_enabled = self.context.get_intermediate("is_ephemeralDisk_localssd_enabled")
        is_ephemeralDisk_nvme_enabled = self.context.get_intermediate("is_ephemeralDisk_nvme_enabled")
        current_core_value = self.context.get_intermediate("current_core_value")
        existing_ephemeral_disk_volume_type = self.context.get_intermediate("existing_ephemeral_disk_volume_type")
        existing_ephemeral_nvme_perf_tier = self.context.get_intermediate("current_ephemeral_nvme_perf_tier")
        pool_option = self.context.raw_param.get("storage_pool_option")

        # enable/disable distributed accelerator (independent of the storage pool flow)
        enable_distributed_accelerator = self.context.get_intermediate(
            "enable_distributed_accelerator"
        )
        disable_distributed_accelerator = self.context.get_intermediate(
            "disable_distributed_accelerator"
        )
        is_distributed_accelerator_installed = self.context.get_intermediate("is_distributed_accelerator_installed")
        if enable_distributed_accelerator:
            self.context.external_functions.perform_enable_distributed_accelerator(
                self.cmd,
                self.context.get_resource_group_name(),
                self.context.get_name(),
                is_distributed_accelerator_installed,
                is_called_from_extension=True,
            )
        if disable_distributed_accelerator:
            self.context.external_functions.perform_disable_distributed_accelerator(
                self.cmd,
                self.context.get_resource_group_name(),
                self.context.get_name(),
                is_distributed_accelerator_installed,
                is_called_from_extension=True,
            )

        # enable azure container storage
        if enable_azure_container_storage:
            if container_storage_version is not None and container_storage_version == CONST_ACSTOR_VERSION_V1:
                if cluster.identity_profile is None or cluster.identity_profile["kubeletidentity"] is None:
                    logger.warning(
                        "Unexpected error getting kubelet's identity for the cluster."
                        "Unable to perform azure container storage operation."
                    )
                    return
                pool_name = self.context.raw_param.get("storage_pool_name")
                pool_type = self.context.raw_param.get("enable_azure_container_storage")
                pool_sku = self.context.raw_param.get("storage_pool_sku")
                pool_size = self.context.raw_param.get("storage_pool_size")
                nodepool_list = self.context.get_intermediate("azure_container_storage_nodepools")
                ephemeral_disk_volume_type = self.context.raw_param.get("ephemeral_disk_volume_type")
                ephemeral_disk_nvme_perf_tier = self.context.raw_param.get("ephemeral_disk_nvme_perf_tier")
                kubelet_identity_object_id = cluster.identity_profile["kubeletidentity"].object_id
                acstor_nodepool_skus = []
                for agentpool_profile in cluster.agent_pool_profiles:
                    if agentpool_profile.name in nodepool_list:
                        acstor_nodepool_skus.append(agentpool_profile.vm_size)

                self.context.external_functions.perform_enable_azure_container_storage_v1(
                    self.cmd,
                    self.context.get_subscription_id(),
                    self.context.get_resource_group_name(),
                    self.context.get_name(),
                    self.context.get_node_resource_group(),
                    kubelet_identity_object_id,
                    pool_name,
                    pool_type,
                    pool_size,
                    pool_sku,
                    pool_option,
                    acstor_nodepool_skus,
                    ephemeral_disk_volume_type,
                    ephemeral_disk_nvme_perf_tier,
                    False,
                    existing_ephemeral_disk_volume_type,
                    existing_ephemeral_nvme_perf_tier,
                    is_extension_installed,
                    is_azureDisk_enabled,
                    is_elasticSan_enabled,
                    is_ephemeralDisk_localssd_enabled,
                    is_ephemeralDisk_nvme_enabled,
                    current_core_value,
                    is_called_from_extension=True,
                )
            else:
                self.context.external_functions.perform_azure_container_storage_update(
                    self.cmd,
                    self.context.get_resource_group_name(),
                    self.context.get_name(),
                    enable_azure_container_storage,
                    is_called_from_extension=True,
                )

        # disable azure container storage
        if disable_azure_container_storage:
            if container_storage_version is not None:
                if container_storage_version == CONST_ACSTOR_VERSION_V1:
                    pool_type = self.context.raw_param.get("disable_azure_container_storage")
                    kubelet_identity_object_id = cluster.identity_profile["kubeletidentity"].object_id
                    pre_disable_validate = self.context.get_intermediate("pre_disable_validate_azure_container_storage")
                    self.context.external_functions.perform_disable_azure_container_storage_v1(
                        self.cmd,
                        self.context.get_subscription_id(),
                        self.context.get_resource_group_name(),
                        self.context.get_name(),
                        self.context.get_node_resource_group(),
                        kubelet_identity_object_id,
                        pre_disable_validate,
                        pool_type,
                        pool_option,
                        is_elasticSan_enabled,
                        is_azureDisk_enabled,
                        is_ephemeralDisk_localssd_enabled,
                        is_ephemeralDisk_nvme_enabled,
                        current_core_value,
                        existing_ephemeral_disk_volume_type,
                        existing_ephemeral_nvme_perf_tier,
                        is_called_from_extension=True,
                    )
            else:
                self.context.external_functions.perform_azure_container_storage_update(
                    self.cmd,
                    self.context.get_resource_group_name(),
                    self.context.get_name(),
                    None,
                    is_extension_installed,
                    disable_azure_container_storage,
                    is_called_from_extension=True,
                )

        # attach keyvault to app routing addon
        from azure.cli.command_modules.keyvault.custom import set_policy
        from azext_aks_preview._client_factory import get_keyvault_client
        keyvault_id = self.context.get_keyvault_id()
        enable_azure_keyvault_secrets_provider_addon = (
            self.context.get_enable_kv() or
            (cluster.addon_profiles and
             cluster.addon_profiles.get(CONST_AZURE_KEYVAULT_SECRETS_PROVIDER_ADDON_NAME) and
             cluster.addon_profiles[CONST_AZURE_KEYVAULT_SECRETS_PROVIDER_ADDON_NAME].enabled)
        )
        if keyvault_id:
            if enable_azure_keyvault_secrets_provider_addon:
                if cluster.ingress_profile and \
                   cluster.ingress_profile.web_app_routing and \
                   cluster.ingress_profile.web_app_routing.enabled:
                    if not is_valid_resource_id(keyvault_id):
                        raise InvalidArgumentValueError("Please provide a valid keyvault ID")
                    self.cmd.command_kwargs['operation_group'] = 'vaults'
                    keyvault_params = parse_resource_id(keyvault_id)
                    keyvault_subscription = keyvault_params['subscription']
                    keyvault_name = keyvault_params['name']
                    keyvault_rg = keyvault_params['resource_group']
                    keyvault_client = get_keyvault_client(self.cmd.cli_ctx, subscription_id=keyvault_subscription)
                    keyvault = keyvault_client.get(resource_group_name=keyvault_rg, vault_name=keyvault_name)
                    managed_identity_object_id = cluster.ingress_profile.web_app_routing.identity.object_id
                    is_service_principal = False

                    try:
                        if keyvault.properties.enable_rbac_authorization:
                            if not self.context.external_functions.add_role_assignment(
                                self.cmd,
                                "Key Vault Secrets User",
                                managed_identity_object_id,
                                is_service_principal,
                                scope=keyvault_id,
                            ):
                                logger.warning(
                                    "Could not create a role assignment for App Routing. "
                                    "Are you an Owner on this subscription?"
                                )
                        else:
                            keyvault = set_policy(
                                self.cmd,
                                keyvault_client,
                                keyvault_rg,
                                keyvault_name,
                                object_id=managed_identity_object_id,
                                secret_permissions=["Get"],
                                certificate_permissions=["Get"],
                            )
                    except Exception as ex:
                        raise CLIError('Error in granting keyvault permissions to managed identity.\n') from ex
                else:
                    raise CLIError('App Routing must be enabled to attach keyvault.\n')
            else:
                raise CLIError('Keyvault secrets provider addon must be enabled to attach keyvault.\n')

        # Enable Azure Backup for the AKS cluster (delegates to dataprotection extension)
        if self.context.raw_param.get("enable_backup", False):
            self.context.external_functions.enable_aks_backup(
                self.cmd,
                self.context.get_resource_group_name(),
                self.context.get_name(),
                self.context.raw_param.get("backup_strategy"),
                self.context.raw_param.get("backup_configuration_file"),
                self.context.raw_param.get("yes", False),
            )

    def put_mc(self, mc: ManagedCluster) -> ManagedCluster:
        etag, match_condition = _get_etag_match_condition(
            self.context.get_if_match(), self.context.get_if_none_match()
        )
        if self.check_is_postprocessing_required(mc):
            # send request
            poller = self.client.begin_create_or_update(
                resource_group_name=self.context.get_resource_group_name(),
                resource_name=self.context.get_name(),
                parameters=mc,
                etag=etag,
                match_condition=match_condition,
                headers=self.context.get_aks_custom_headers(),
            )
            self.immediate_processing_after_request(mc)
            # poll until the result is returned
            cluster = LongRunningOperation(self.cmd.cli_ctx)(poller)
            self.postprocessing_after_mc_created(cluster)
        else:
            cluster = sdk_no_wait(
                self.context.get_no_wait(),
                self.client.begin_create_or_update,
                resource_group_name=self.context.get_resource_group_name(),
                resource_name=self.context.get_name(),
                parameters=mc,
                etag=etag,
                match_condition=match_condition,
                headers=self.context.get_aks_custom_headers(),
            )

        return cluster
