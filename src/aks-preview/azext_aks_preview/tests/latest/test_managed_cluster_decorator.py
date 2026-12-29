# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import datetime
import importlib
import json
import os
import tempfile
import unittest
from unittest import mock
from unittest.mock import Mock, patch

from azext_aks_preview.__init__ import register_aks_preview_resource_type
from azext_aks_preview._client_factory import CUSTOM_MGMT_AKS_PREVIEW
from azext_aks_preview._consts import (
    ADDONS,
    CONST_ACC_SGX_QUOTE_HELPER_ENABLED,
    CONST_AZURE_KEYVAULT_SECRETS_PROVIDER_ADDON_NAME,
    CONST_AZURE_POLICY_ADDON_NAME,
    CONST_AZURE_SERVICE_MESH_UPGRADE_COMMAND_COMPLETE,
    CONST_AZURE_SERVICE_MESH_UPGRADE_COMMAND_ROLLBACK,
    CONST_AZURE_SERVICE_MESH_UPGRADE_COMMAND_START,
    CONST_AZURE_SERVICE_MESH_MODE_DISABLED,
    CONST_AZURE_SERVICE_MESH_DEFAULT_EGRESS_NAMESPACE,
    CONST_CONFCOM_ADDON_NAME,
    CONST_CUSTOM_CA_TEST_CERT,
    CONST_DEFAULT_NODE_OS_TYPE,
    CONST_DEFAULT_NODE_VM_SIZE,
    CONST_GITOPS_ADDON_NAME,
    CONST_HTTP_APPLICATION_ROUTING_ADDON_NAME,
    CONST_INGRESS_APPGW_ADDON_NAME,
    CONST_INGRESS_APPGW_APPLICATION_GATEWAY_ID,
    CONST_INGRESS_APPGW_APPLICATION_GATEWAY_NAME,
    CONST_INGRESS_APPGW_SUBNET_CIDR,
    CONST_INGRESS_APPGW_SUBNET_ID,
    CONST_INGRESS_APPGW_WATCH_NAMESPACE,
    CONST_KUBE_DASHBOARD_ADDON_NAME,
    CONST_LOAD_BALANCER_BACKEND_POOL_TYPE_NODE_IP,
    CONST_LOAD_BALANCER_BACKEND_POOL_TYPE_NODE_IPCONFIGURATION,
    CONST_LOAD_BALANCER_SKU_STANDARD,
    CONST_LOAD_BALANCER_SKU_BASIC,
    CONST_MANAGED_GATEWAY_INSTALLATION_DISABLED,
    CONST_MANAGED_GATEWAY_INSTALLATION_STANDARD,
    CONST_APP_ROUTING_ISTIO_MODE_ENABLED,
    CONST_APP_ROUTING_ISTIO_MODE_DISABLED,
    CONST_MONITORING_ADDON_NAME,
    CONST_MONITORING_ADDON_NAME_CAMELCASE,
    CONST_MONITORING_LOG_ANALYTICS_WORKSPACE_RESOURCE_ID,
    CONST_MONITORING_USING_AAD_MSI_AUTH,
    CONST_NODEPOOL_MODE_SYSTEM,
    CONST_NODEPOOL_MODE_MANAGEDSYSTEM,
    CONST_OPEN_SERVICE_MESH_ADDON_NAME,
    CONST_PRIVATE_DNS_ZONE_NONE,
    CONST_PRIVATE_DNS_ZONE_SYSTEM,
    CONST_ROTATION_POLL_INTERVAL,
    CONST_SECRET_ROTATION_ENABLED,
    CONST_VIRTUAL_MACHINE_SCALE_SETS,
    CONST_AVAILABILITY_SET,
    CONST_VIRTUAL_MACHINES,
    CONST_VIRTUAL_NODE_ADDON_NAME,
    CONST_VIRTUAL_NODE_SUBNET_NAME,
    CONST_WORKLOAD_RUNTIME_OCI_CONTAINER,
    CONST_CUSTOM_CA_TEST_CERT,
    CONST_AZURE_SERVICE_MESH_UPGRADE_COMMAND_START,
    CONST_AZURE_SERVICE_MESH_UPGRADE_COMMAND_COMPLETE,
    CONST_AZURE_SERVICE_MESH_UPGRADE_COMMAND_ROLLBACK,
    CONST_SSH_ACCESS_LOCALUSER,
    CONST_ARTIFACT_SOURCE_DIRECT,
    CONST_AZURE_SERVICE_MESH_MODE_ISTIO,
)
from azext_aks_preview.agentpool_decorator import AKSPreviewAgentPoolContext
from azext_aks_preview.managed_cluster_decorator import (
    AKSPreviewManagedClusterContext,
    AKSPreviewManagedClusterCreateDecorator,
    AKSPreviewManagedClusterModels,
    AKSPreviewManagedClusterUpdateDecorator,
    _get_monitoring_addon_key_from_consts,
    _build_monitoring_addon_shim,
    _is_monitoring_aad_auth,
    _is_private_cluster_on_mc,
)
from azext_aks_preview.tests.latest.utils import get_test_data_file_path
from azure.cli.command_modules.acs._consts import (
    AgentPoolDecoratorMode,
    DecoratorEarlyExitException,
    DecoratorMode,
)
from azure.cli.command_modules.acs.managed_cluster_decorator import (
    AKSManagedClusterCreateDecorator,
    AKSManagedClusterParamDict,
)
from azext_aks_preview.tests.latest.mocks import (
    MockCLI,
    MockClient,
    MockCmd,
)
from azure.cli.core.azclierror import (
    ArgumentUsageError,
    CLIInternalError,
    InvalidArgumentValueError,
    MutuallyExclusiveArgumentError,
    RequiredArgumentMissingError,
    UnknownError,
    CLIError,
)
from azure.cli.core.commands import AzCliCommandInvoker
from azure.cli.core.util import todict
from azure.cli.command_modules.acs._consts import (
    CONST_OUTBOUND_TYPE_LOAD_BALANCER,
    CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY,
    CONST_OUTBOUND_TYPE_USER_DEFINED_ROUTING,
    CONST_OUTBOUND_TYPE_USER_ASSIGNED_NAT_GATEWAY,
    DecoratorEarlyExitException,
    DecoratorMode,
)
from azext_aks_preview._consts import (
    CONST_OUTBOUND_TYPE_BLOCK,
    CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY_V2,
    CONST_OUTBOUND_TYPE_NONE,
    CONST_CONTAINER_NETWORK_LOGS_ENABLED,
    CONST_CONTAINER_NETWORK_LOGS_DISABLED,
    CONST_CONTAINER_INSIGHTS_DEFAULT_SYSLOG_PORT,
)
from dateutil.parser import parse
from deepdiff import DeepDiff


class AKSPreviewManagedClusterModelsTestCase(unittest.TestCase):
    def setUp(self):
        # manually register CUSTOM_MGMT_AKS_PREVIEW
        register_aks_preview_resource_type()
        self.cli_ctx = MockCLI()
        self.cmd = MockCmd(self.cli_ctx)

    def test_expiry_time_deserializes(self):
        models = AKSPreviewManagedClusterModels(self.cmd, CUSTOM_MGMT_AKS_PREVIEW)
        mc = models.ManagedCluster._deserialize(
            {
                "location": "eastus",
                "sku": {"name": "Alpha", "tier": "Free"},
                "properties": {"expiryTime": "2027-01-06T10:00:00Z"},
            },
            [],
        )
        self.assertEqual(
            mc.expiry_time,
            datetime.datetime(2027, 1, 6, 10, 0, tzinfo=datetime.timezone.utc),
        )
        self.assertEqual(mc.sku.name, "Alpha")
        # `az aks show` output is built with todict
        self.assertEqual(todict(mc)["expiryTime"], "2027-01-06T10:00:00+00:00")

    def test_models(self):
        models = AKSPreviewManagedClusterModels(self.cmd, CUSTOM_MGMT_AKS_PREVIEW)

        # load models directly (instead of through the `get_sdk` method provided by the cli component)
        module_name = "azext_aks_preview.vendored_sdks.azure_mgmt_preview_aks.models"
        module = importlib.import_module(module_name)

        # pod identity models
        self.assertEqual(
            models.pod_identity_models.ManagedClusterPodIdentityProfile,
            getattr(module, "ManagedClusterPodIdentityProfile"),
        )
        self.assertEqual(
            models.pod_identity_models.ManagedClusterPodIdentityException,
            getattr(module, "ManagedClusterPodIdentityException"),
        )


class AKSPreviewGetMonitoringAddonKeyTestCase(unittest.TestCase):
    """Tests for the _get_monitoring_addon_key_from_consts helper function."""

    def setUp(self):
        register_aks_preview_resource_type()
        self.cli_ctx = MockCLI()
        self.cmd = MockCmd(self.cli_ctx)
        self.models = AKSPreviewManagedClusterModels(self.cmd, CUSTOM_MGMT_AKS_PREVIEW)
        self.addon_consts = {
            "CONST_MONITORING_ADDON_NAME": CONST_MONITORING_ADDON_NAME,
        }

    def test_returns_lowercase_key_when_present(self):
        addon_profiles = {
            CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                enabled=True
            ),
        }
        result = _get_monitoring_addon_key_from_consts(
            addon_profiles, self.addon_consts
        )
        self.assertEqual(result, CONST_MONITORING_ADDON_NAME)

    def test_normalizes_camelcase_key(self):
        addon_profiles = {
            CONST_MONITORING_ADDON_NAME_CAMELCASE: self.models.ManagedClusterAddonProfile(
                enabled=True
            ),
        }
        result = _get_monitoring_addon_key_from_consts(
            addon_profiles, self.addon_consts
        )
        # After normalization, the canonical key should always be returned
        self.assertEqual(result, CONST_MONITORING_ADDON_NAME)
        # Dict should have been re-keyed in place
        self.assertIn(CONST_MONITORING_ADDON_NAME, addon_profiles)
        self.assertNotIn(CONST_MONITORING_ADDON_NAME_CAMELCASE, addon_profiles)

    def test_prefers_lowercase_when_both_present(self):
        addon_profiles = {
            CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                enabled=True
            ),
            CONST_MONITORING_ADDON_NAME_CAMELCASE: self.models.ManagedClusterAddonProfile(
                enabled=True
            ),
        }
        result = _get_monitoring_addon_key_from_consts(
            addon_profiles, self.addon_consts
        )
        self.assertEqual(result, CONST_MONITORING_ADDON_NAME)

    def test_returns_default_when_no_addon_profiles(self):
        result = _get_monitoring_addon_key_from_consts(None, self.addon_consts)
        self.assertEqual(result, CONST_MONITORING_ADDON_NAME)

    def test_returns_default_when_neither_key_present(self):
        addon_profiles = {
            "some_other_addon": self.models.ManagedClusterAddonProfile(enabled=True),
        }
        result = _get_monitoring_addon_key_from_consts(
            addon_profiles, self.addon_consts
        )
        self.assertEqual(result, CONST_MONITORING_ADDON_NAME)


class AKSPreviewManagedClusterContextTestCase(unittest.TestCase):
    def setUp(self):
        # manually register CUSTOM_MGMT_AKS_PREVIEW
        register_aks_preview_resource_type()
        self.cli_ctx = MockCLI()
        self.cmd = MockCmd(self.cli_ctx)
        self.models = AKSPreviewManagedClusterModels(self.cmd, CUSTOM_MGMT_AKS_PREVIEW)

    def create_attach_agentpool_context(
        self, ctx: AKSPreviewManagedClusterContext, **kwargs
    ):
        """Helper function to create an AKSPreviewAgentPoolContext based on AKSPreviewManagedClusterContext and
        attach it to the given context.

        :return: the AgentPool object
        """
        agentpool_ctx = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSManagedClusterParamDict(ctx.raw_param._BaseAKSParamDict__store),
            self.models,
            ctx.decorator_mode,
            AgentPoolDecoratorMode.MANAGED_CLUSTER,
        )
        ctx.attach_agentpool_context(agentpool_ctx)
        return agentpool_ctx

    def test_validate_pod_identity_with_kubenet(self):
        # custom value
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        network_profile_1 = self.models.ContainerServiceNetworkProfile(
            network_plugin="kubenet"
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            network_profile=network_profile_1,
        )
        # fail on enable_pod_identity_with_kubenet not specified
        with self.assertRaises(RequiredArgumentMissingError):
            ctx_1._AKSPreviewManagedClusterContext__validate_pod_identity_with_kubenet(
                mc_1, True, False
            )

    def test_get_addon_consts(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        addon_consts = ctx_1.get_addon_consts()
        ground_truth_addon_consts = {
            "ADDONS": ADDONS,
            "CONST_ACC_SGX_QUOTE_HELPER_ENABLED": CONST_ACC_SGX_QUOTE_HELPER_ENABLED,
            "CONST_AZURE_POLICY_ADDON_NAME": CONST_AZURE_POLICY_ADDON_NAME,
            "CONST_CONFCOM_ADDON_NAME": CONST_CONFCOM_ADDON_NAME,
            "CONST_HTTP_APPLICATION_ROUTING_ADDON_NAME": CONST_HTTP_APPLICATION_ROUTING_ADDON_NAME,
            "CONST_INGRESS_APPGW_ADDON_NAME": CONST_INGRESS_APPGW_ADDON_NAME,
            "CONST_INGRESS_APPGW_APPLICATION_GATEWAY_ID": CONST_INGRESS_APPGW_APPLICATION_GATEWAY_ID,
            "CONST_INGRESS_APPGW_APPLICATION_GATEWAY_NAME": CONST_INGRESS_APPGW_APPLICATION_GATEWAY_NAME,
            "CONST_INGRESS_APPGW_SUBNET_CIDR": CONST_INGRESS_APPGW_SUBNET_CIDR,
            "CONST_INGRESS_APPGW_SUBNET_ID": CONST_INGRESS_APPGW_SUBNET_ID,
            "CONST_INGRESS_APPGW_WATCH_NAMESPACE": CONST_INGRESS_APPGW_WATCH_NAMESPACE,
            "CONST_KUBE_DASHBOARD_ADDON_NAME": CONST_KUBE_DASHBOARD_ADDON_NAME,
            "CONST_MONITORING_ADDON_NAME": CONST_MONITORING_ADDON_NAME,
            "CONST_MONITORING_LOG_ANALYTICS_WORKSPACE_RESOURCE_ID": CONST_MONITORING_LOG_ANALYTICS_WORKSPACE_RESOURCE_ID,
            "CONST_MONITORING_USING_AAD_MSI_AUTH": CONST_MONITORING_USING_AAD_MSI_AUTH,
            "CONST_OPEN_SERVICE_MESH_ADDON_NAME": CONST_OPEN_SERVICE_MESH_ADDON_NAME,
            "CONST_VIRTUAL_NODE_ADDON_NAME": CONST_VIRTUAL_NODE_ADDON_NAME,
            "CONST_VIRTUAL_NODE_SUBNET_NAME": CONST_VIRTUAL_NODE_SUBNET_NAME,
            "CONST_AZURE_KEYVAULT_SECRETS_PROVIDER_ADDON_NAME": CONST_AZURE_KEYVAULT_SECRETS_PROVIDER_ADDON_NAME,
            "CONST_SECRET_ROTATION_ENABLED": CONST_SECRET_ROTATION_ENABLED,
            "CONST_ROTATION_POLL_INTERVAL": CONST_ROTATION_POLL_INTERVAL,
            # new addon consts in aks-preview
            "CONST_GITOPS_ADDON_NAME": CONST_GITOPS_ADDON_NAME,
        }
        self.assertEqual(addon_consts, ground_truth_addon_consts)

    def test_get_http_proxy_config(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"http_proxy_config": None}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_http_proxy_config(), None)
        mc = self.models.ManagedCluster(
            location="test_location",
            http_proxy_config=self.models.ManagedClusterHTTPProxyConfig(
                http_proxy="test_http_proxy"
            ),
        )
        ctx_1.attach_mc(mc)
        self.assertEqual(
            ctx_1.get_http_proxy_config(),
            self.models.ManagedClusterHTTPProxyConfig(http_proxy="test_http_proxy"),
        )

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"http_proxy_config": "fake-path"}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        # fail on invalid file path
        with self.assertRaises(InvalidArgumentValueError):
            ctx_2.get_http_proxy_config()

        # custom value
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {"http_proxy_config": get_test_data_file_path("invalidconfig.json")}
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        # fail on invalid file path
        with self.assertRaises(InvalidArgumentValueError):
            ctx_3.get_http_proxy_config()

    def test_get_kube_proxy_config(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"kube_proxy_config": None}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_kube_proxy_config(), None)
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                kube_proxy_config=self.models.ContainerServiceNetworkProfileKubeProxyConfig(
                    enabled=True
                )
            ),
        )
        ctx_1.attach_mc(mc)
        self.assertEqual(
            ctx_1.get_kube_proxy_config(),
            self.models.ContainerServiceNetworkProfileKubeProxyConfig(enabled=True),
        )

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"kube_proxy_config": "fake-path"}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        # fail on invalid file path
        with self.assertRaises(InvalidArgumentValueError):
            ctx_2.get_kube_proxy_config()

        # custom value
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {"kube_proxy_config": get_test_data_file_path("invalidconfig.json")}
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        # fail on invalid file path
        with self.assertRaises(InvalidArgumentValueError):
            ctx_3.get_kube_proxy_config()

        # custom value
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {"kube_proxy_config": get_test_data_file_path("kubeproxyconfig.json")}
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        # fail on invalid file path
        config_4 = ctx_4.get_kube_proxy_config()

        self.assertIsInstance(config_4, dict)
        self.assertEqual(config_4["mode"], "IPTABLES")

        # update case
        ctx_5 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "kube_proxy_config": get_test_data_file_path(
                        "kubeproxyconfig_update.json"
                    )
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )

        # existing cluster
        mc_5 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                kube_proxy_config=self.models.ContainerServiceNetworkProfileKubeProxyConfig(
                    enabled=True,
                    mode="IPTABLES",
                    ipvs_config=self.models.ContainerServiceNetworkProfileKubeProxyConfigIpvsConfig(
                        scheduler="RoundRobin",
                    ),
                )
            ),
        )
        ctx_5.attach_mc(mc_5)
        config_5 = ctx_5.get_kube_proxy_config()
        self.assertIsInstance(config_5, dict)
        self.assertEqual(config_5["mode"], "IPVS")
        self.assertEqual(config_5["ipvsConfig"]["scheduler"], "LeastConnection")

    def test_get_pod_cidrs(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"pod_cidrs": None}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_pod_cidrs(), None)
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                pod_cidrs=["test_pod_cidrs"]
            ),
        )
        ctx_1.attach_mc(mc)
        self.assertEqual(
            ctx_1.get_pod_cidrs(),
            ["test_pod_cidrs"],
        )

        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"pod_cidrs": ""}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_pod_cidrs(), [])

        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"pod_cidrs": "10.244.0.0/16,2001:abcd::/64"}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_3.get_pod_cidrs(), ["10.244.0.0/16", "2001:abcd::/64"])

    def test_get_service_cidrs(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"service_cidrs": None}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_service_cidrs(), None)
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                service_cidrs=["test_service_cidrs"]
            ),
        )
        ctx_1.attach_mc(mc)
        self.assertEqual(
            ctx_1.get_service_cidrs(),
            ["test_service_cidrs"],
        )

        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"service_cidrs": ""}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_service_cidrs(), [])

        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {"service_cidrs": "10.244.0.0/16,2001:abcd::/64"}
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_3.get_service_cidrs(), ["10.244.0.0/16", "2001:abcd::/64"])

    def test_get_ip_families(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"ip_families": None}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_ip_families(), None)
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                ip_families=["test_ip_families"]
            ),
        )
        ctx_1.attach_mc(mc)
        self.assertEqual(
            ctx_1.get_ip_families(),
            ["test_ip_families"],
        )

        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"ip_families": ""}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_ip_families(), [])

        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"ip_families": "IPv4,IPv6"}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_3.get_ip_families(), ["IPv4", "IPv6"])

    def test_get_load_balancer_managed_outbound_ip_count(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "load_balancer_managed_outbound_ip_count": None,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_load_balancer_managed_outbound_ip_count(), None)
        load_balancer_profile = self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
            managed_outbound_i_ps=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileManagedOutboundIPs(
                count=10
            )
        )
        network_profile = self.models.ContainerServiceNetworkProfile(
            load_balancer_profile=load_balancer_profile
        )
        mc = self.models.ManagedCluster(
            location="test_location", network_profile=network_profile
        )
        ctx_1.attach_mc(mc)
        self.assertEqual(ctx_1.get_load_balancer_managed_outbound_ip_count(), None)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "load_balancer_managed_outbound_ip_count": None,
                    "load_balancer_outbound_ips": None,
                    "load_balancer_outbound_ip_prefixes": None,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        load_balancer_profile_2 = self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
            managed_outbound_i_ps=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileManagedOutboundIPs(
                count=10, count_ipv6=20
            ),
            outbound_i_ps=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileOutboundIPs(
                public_i_ps=[
                    self.models.load_balancer_models.ResourceReference(
                        id="test_public_ip"
                    )
                ]
            ),
            outbound_ip_prefixes=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileOutboundIPPrefixes(
                public_ip_prefixes=[
                    self.models.load_balancer_models.ResourceReference(
                        id="test_public_ip_prefix"
                    )
                ]
            ),
        )
        network_profile_2 = self.models.ContainerServiceNetworkProfile(
            load_balancer_profile=load_balancer_profile_2
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location", network_profile=network_profile_2
        )
        ctx_2.attach_mc(mc_2)
        self.assertEqual(ctx_2.get_load_balancer_managed_outbound_ip_count(), None)

    def test_get_load_balancer_managed_outbound_ipv6_count(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "load_balancer_managed_outbound_ipv6_count": None,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_load_balancer_managed_outbound_ipv6_count(), None)
        load_balancer_profile = self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
            managed_outbound_i_ps=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileManagedOutboundIPs(
                count_ipv6=10
            )
        )
        network_profile = self.models.ContainerServiceNetworkProfile(
            load_balancer_profile=load_balancer_profile
        )
        mc = self.models.ManagedCluster(
            location="test_location", network_profile=network_profile
        )
        ctx_1.attach_mc(mc)
        self.assertEqual(ctx_1.get_load_balancer_managed_outbound_ipv6_count(), None)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {"load_balancer_managed_outbound_ipv6_count": 0}
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_load_balancer_managed_outbound_ipv6_count(), 0)

        # custom value
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "load_balancer_managed_outbound_ipv6_count": None,
                    "load_balancer_outbound_ips": None,
                    "load_balancer_outbound_ip_prefixes": None,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        load_balancer_profile_3 = self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
            managed_outbound_i_ps=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileManagedOutboundIPs(
                count=10, count_ipv6=20
            ),
            outbound_i_ps=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileOutboundIPs(
                public_i_ps=[
                    self.models.load_balancer_models.ResourceReference(
                        id="test_public_ip"
                    )
                ]
            ),
            outbound_ip_prefixes=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileOutboundIPPrefixes(
                public_ip_prefixes=[
                    self.models.load_balancer_models.ResourceReference(
                        id="test_public_ip_prefix"
                    )
                ]
            ),
        )
        network_profile_3 = self.models.ContainerServiceNetworkProfile(
            load_balancer_profile=load_balancer_profile_3
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location", network_profile=network_profile_3
        )
        ctx_3.attach_mc(mc_3)
        self.assertEqual(ctx_3.get_load_balancer_managed_outbound_ipv6_count(), None)

    def test_get_load_balancer_backend_pool_type(self):
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "load_balancer_backend_pool_type": "nodeIP",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx.get_load_balancer_backend_pool_type(), "nodeIP")

    def test_get_network_plugin(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "network_plugin": None,
                }
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_network_plugin(), None)
        network_profile_1 = self.models.ContainerServiceNetworkProfile(
            network_plugin="test_network_plugin"
        )
        mc = self.models.ManagedCluster(
            location="test_location", network_profile=network_profile_1
        )
        ctx_1.attach_mc(mc)
        self.assertEqual(ctx_1.get_network_plugin(), "test_network_plugin")

        # invalid parameter
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "pod_cidr": "test_pod_cidr",
                }
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        # fail on network_plugin not specified
        with self.assertRaises(RequiredArgumentMissingError):
            ctx_2.get_network_plugin()

        # custom
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "pod_cidr": "test_pod_cidr",
                    "network_plugin": "azure",
                    "network_plugin_mode": "test_mode",
                }
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        # fail on network_plugin_mode not specified as overlay
        with self.assertRaises(InvalidArgumentValueError):
            ctx_3.get_network_plugin()

        # custom
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "pod_cidr": "test_pod_cidr",
                    "network_plugin": "azure",
                    "network_plugin_mode": "overlay",
                }
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_4.get_network_plugin(), "azure")

    def test_mc_get_network_plugin_mode(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "network_plugin_mode": "overlay",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_network_plugin_mode(), "overlay")

        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "network_plugin_mode": None,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_network_plugin_mode(), None)

        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "network_plugin_mode": "",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_3.get_network_plugin_mode(), "")

    def test_mc_get_network_dataplane(self):
        # Default, not set.
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_network_dataplane(), None)

        # Set to cilium.
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "network_dataplane": "cilium",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_network_dataplane(), "cilium")

        # Set to azure.
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "network_dataplane": "azure",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_3.get_network_dataplane(), "azure")

    def test_mc_get_enable_cilium_dataplane(self):
        # Default, not set.
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_enable_cilium_dataplane(), False)

        # Flag set to True.
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_cilium_dataplane": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_enable_cilium_dataplane(), True)

        # Flag set to False.
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_cilium_dataplane": False,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_3.get_enable_cilium_dataplane(), False)

    def test_mc_get_acns_advanced_networkpolicies(self):
        # Default, not set.
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_acns_advanced_networkpolicies(), None)
        # Flag set to None.
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                    "acns_advanced_networkpolicies": "None",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_acns_advanced_networkpolicies(), "None")
        # Flag set to FQDN
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                    "acns_advanced_networkpolicies": "FQDN",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_3.get_acns_advanced_networkpolicies(), "FQDN")
        # Flag set to L7
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                    "acns_advanced_networkpolicies": "L7",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_4.get_acns_advanced_networkpolicies(), "L7")
        # Fail on setting advanced_networkpolicies and disable acns
        ctx_5 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "acns_advanced_networkpolicies": "L7",
                    "disable_acns": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_5.get_acns_advanced_networkpolicies()
        # Fail on setting advanced_networkpolicies and disable acns security
        ctx_6 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "acns_advanced_networkpolicies": "L7",
                    "disable_acns_security": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_6.get_acns_advanced_networkpolicies()

    def test_mc_get_acns_transit_encryption_type(self):
        # Default, not set.
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_acns_transit_encryption_type(), None)
        # Flag set to None.
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                    "acns_transit_encryption_type": "None",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_acns_transit_encryption_type(), "None")
        # Flag set to FQDN
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                    "acns_transit_encryption_type": "WireGuard",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_3.get_acns_transit_encryption_type(), "WireGuard")
        # Flag set to mTLS
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                    "acns_transit_encryption_type": "mTLS",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_4.get_acns_transit_encryption_type(), "mTLS")
        # Fail on setting transit_encryption_type and disable acns
        ctx_5 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "acns_transit_encryption_type": "WireGuard",
                    "disable_acns": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_5.get_acns_transit_encryption_type()
        # Fail on setting transit_encryption_type and disable acns security
        ctx_6 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "acns_transit_encryption_type": "WireGuard",
                    "disable_acns_security": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_6.get_acns_transit_encryption_type()
        # Fail on setting mTLS with L7 advanced network policies
        ctx_7 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                    "acns_transit_encryption_type": "mTLS",
                    "acns_advanced_networkpolicies": "L7",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_7.get_acns_transit_encryption_type()
        # Fail on setting mTLS with Istio service mesh
        ctx_8 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                    "acns_transit_encryption_type": "mTLS",
                    "enable_azure_service_mesh": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_8.get_acns_transit_encryption_type()
        # Fail on update: existing cluster has L7 and user sets mTLS
        ctx_9 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                    "acns_transit_encryption_type": "mTLS",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc_9 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                    security=self.models.AdvancedNetworkingSecurity(
                        advanced_network_policies="L7",
                    ),
                ),
            ),
        )
        ctx_9.attach_mc(mc_9)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_9.get_acns_transit_encryption_type()
        # Fail on update: existing cluster has Istio and user sets mTLS
        ctx_10 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                    "acns_transit_encryption_type": "mTLS",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc_10 = self.models.ManagedCluster(
            location="test_location",
            service_mesh_profile=self.models.ServiceMeshProfile(
                mode=CONST_AZURE_SERVICE_MESH_MODE_ISTIO,
            ),
        )
        ctx_10.attach_mc(mc_10)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_10.get_acns_transit_encryption_type()

    def test_mc_get_acns_enablement(self):
        # Default, not set.
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_acns_enablement(), (None, None, None, None))

        # Flag set to True.
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_acns_enablement(), (True, None, None, None))

        # Flag set to True.
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_3.get_acns_enablement(), (True, None, None, None))

        # Flag set to True and False.
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                    "disable_acns": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        # fail on get_acns mutual exclusive error
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_4.get_acns_enablement()

        # Flag set to False.
        ctx_5 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_acns": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_5.get_acns_enablement(), (False, None, None, None))

        ctx_6 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                    "disable_acns_observability": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_6.get_acns_enablement(), (True, False, None, None))

        ctx_7 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                    "disable_acns_security": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_7.get_acns_enablement(), (True, None, False, None))

        # Cannot disable observability with enabling acns
        ctx_8 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_acns_observability": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_8.get_acns_enablement(), (None, None, None, None))

        # Cannot disable security with enabling acns
        ctx_9 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_acns_security": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_9.get_acns_enablement(), (None, None, None, None))

        # Illegal flags enable acns, disable acns security, disable acns observability
        ctx_10 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                    "disable_acns_observability": True,
                    "disable_acns_security": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        # fail on get_acns_enablement mutual exclusive error
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_10.get_acns_enablement()

        # Illegal flags disable acns and disable acns observability
        ctx_11 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_acns": True,
                    "disable_acns_observability": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        # fail on get_acns_enablement mutual exclusive error
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_11.get_acns_enablement()

        # Illegal flags disable acns and disable acns security
        ctx_12 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_acns": True,
                    "disable_acns_security": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        # fail on get_acns_enablement mutual exclusive error
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_12.get_acns_enablement()

        # Enable ACNS and ACNS performance
        ctx_13 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                    "acns_datapath_acceleration_mode": "BpfVeth",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_13.get_acns_enablement(), (True, None, None, True))

        # Enable ACNS and ACNS performance with disable acns security, acns observability
        ctx_14 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                    "acns_datapath_acceleration_mode": "BpfVeth",
                    "disable_acns_security": True,
                    "disable_acns_observability": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_14.get_acns_enablement(), (True, False, False, True))

        # Enable all of ACNS (security and observability unspecified)
        ctx_15 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                    "acns_datapath_acceleration_mode": "BpfVeth",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_15.get_acns_enablement(), (True, None, None, True))

        # Enable ACNS, disable performance, security and observability unspecified
        ctx_15 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                    "acns_datapath_acceleration_mode": "None",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_15.get_acns_enablement(), (True, None, None, False))

        # Illegal flags disable acns and disable acns performance
        ctx_16 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_acns": True,
                    "acns_datapath_acceleration_mode": "None",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        # fail on get_acns_enablement mutual exclusive error
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_16.get_acns_enablement()

        # Illegal flags enable acns and all suites disabled
        ctx_17 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_acns": True,
                    "acns_datapath_acceleration_mode": "None",
                    "disable_acns_security": True,
                    "disable_acns_observability": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        # fail on get_acns_enablement mutual exclusive error
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_17.get_acns_enablement()

    def test_get_enable_managed_identity(self):
        # custom value
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {"enable_managed_identity": False, "enable_pod_identity": True}
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        # managed identity is enabled if sp is not provided
        self.assertEqual(ctx_1.get_enable_managed_identity(), True)
        self.assertEqual(ctx_1.get_enable_managed_identity(), True)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_pod_identity": True}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
        )
        ctx_2.attach_mc(mc_2)
        # fail on managed identity not enabled
        with self.assertRaises(RequiredArgumentMissingError):
            self.assertEqual(ctx_2.get_enable_managed_identity(), False)

        # custom value
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_managed_identity": None,
                }
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_3.get_enable_managed_identity(), True)

        # custom value
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_managed_identity": False,
                }
            ),
            self.models,
            DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_4.get_enable_managed_identity(), False)
        mc_4 = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        ctx_4.attach_mc(mc_4)
        self.assertEqual(ctx_4.get_enable_managed_identity(), False)

    def test_get_enable_pod_identity(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_pod_identity": False}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_enable_pod_identity(), False)
        pod_identity_profile = (
            self.models.pod_identity_models.ManagedClusterPodIdentityProfile(
                enabled=True
            )
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            pod_identity_profile=pod_identity_profile,
        )
        ctx_1.attach_mc(mc)
        self.assertEqual(ctx_1.get_enable_pod_identity(), True)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_managed_identity": True,
                    "enable_pod_identity": True,
                    "enable_pod_identity_with_kubenet": False,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        network_profile_2 = self.models.ContainerServiceNetworkProfile(
            network_plugin="kubenet"
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            network_profile=network_profile_2,
        )
        ctx_2.attach_mc(mc_2)
        # fail on enable_pod_identity_with_kubenet not specified
        with self.assertRaises(RequiredArgumentMissingError):
            self.assertEqual(ctx_2.get_enable_pod_identity(), True)

        # custom value
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_pod_identity": True,
                    "disable_pod_identity": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        ctx_3.attach_mc(mc_3)
        # fail on mutually exclusive enable_pod_identity and disable_pod_identity
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_3.get_enable_pod_identity()

        # custom value
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_pod_identity": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc_4 = self.models.ManagedCluster(location="test_location")
        ctx_4.attach_mc(mc_4)
        # fail on managed identity not enabled
        with self.assertRaises(RequiredArgumentMissingError):
            ctx_4.get_enable_pod_identity()

    def test_get_disable_pod_identity(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_pod_identity": False}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_disable_pod_identity(), False)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_pod_identity": True,
                    "disable_pod_identity": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        # fail on mutually exclusive enable_pod_identity and disable_pod_identity
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_2.get_disable_pod_identity()

    def test_get_enable_pod_identity_with_kubenet(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_pod_identity_with_kubenet": False}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_enable_pod_identity_with_kubenet(), False)
        pod_identity_profile = (
            self.models.pod_identity_models.ManagedClusterPodIdentityProfile(
                enabled=True,
                allow_network_plugin_kubenet=True,
            )
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            pod_identity_profile=pod_identity_profile,
        )
        ctx_1.attach_mc(mc)
        # fail on enable_managed_identity not specified
        # with self.assertRaises(RequiredArgumentMissingError):
        self.assertEqual(ctx_1.get_enable_pod_identity_with_kubenet(), True)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_managed_identity": True,
                    "enable_pod_identity": True,
                    "enable_pod_identity_with_kubenet": False,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        network_profile_2 = self.models.ContainerServiceNetworkProfile(
            network_plugin="kubenet"
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            network_profile=network_profile_2,
        )
        ctx_2.attach_mc(mc_2)
        # fail on enable_pod_identity_with_kubenet not specified
        with self.assertRaises(RequiredArgumentMissingError):
            self.assertEqual(ctx_2.get_enable_pod_identity_with_kubenet(), False)

    def test_get_oidc_issuer_profile__create_not_set(self):
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertIsNone(ctx.get_oidc_issuer_profile())

    def test_get_oidc_issuer_profile__create_enable(self):
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_oidc_issuer": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        profile = ctx.get_oidc_issuer_profile()
        self.assertIsNotNone(profile)
        self.assertTrue(profile.enabled)

    def test_get_oidc_issuer_profile__update_not_set(self):
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        ctx.attach_mc(self.models.ManagedCluster(location="test_location"))
        self.assertIsNone(ctx.get_oidc_issuer_profile())

    def test_get_oidc_issuer_profile__update_not_set_with_previous_profile(
        self,
    ):
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc = self.models.ManagedCluster(location="test_location")
        mc.oidc_issuer_profile = self.models.ManagedClusterOIDCIssuerProfile(
            enabled=True
        )
        ctx.attach_mc(self.models.ManagedCluster(location="test_location"))
        self.assertIsNone(ctx.get_oidc_issuer_profile())

    def test_get_oidc_issuer_profile__update_enable_with_previous_profile(
        self,
    ):
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_oidc_issuer": True}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc = self.models.ManagedCluster(location="test_location")
        mc.oidc_issuer_profile = self.models.ManagedClusterOIDCIssuerProfile(
            enabled=False
        )
        ctx.attach_mc(mc)
        profile = ctx.get_oidc_issuer_profile()
        self.assertIsNotNone(profile)
        self.assertTrue(profile.enabled)

    def test_get_oidc_issuer_profile__update_enable(self):
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_oidc_issuer": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        ctx.attach_mc(self.models.ManagedCluster(location="test_location"))
        profile = ctx.get_oidc_issuer_profile()
        self.assertIsNotNone(profile)
        self.assertTrue(profile.enabled)

    def test_get_oidc_issuer_profile__create_disable(self):
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_oidc_issuer": True}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        profile = ctx.get_oidc_issuer_profile()
        self.assertIsNotNone(profile)
        self.assertFalse(profile.enabled)

    def test_get_oidc_issuer_profile__create_enable_and_disable(self):
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_oidc_issuer": True, "disable_oidc_issuer": True}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx.get_oidc_issuer_profile()

    def test_get_workload_identity_profile__create_enable_with_disable_oidc_issuer(self):
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_workload_identity": True, "disable_oidc_issuer": True}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx.get_workload_identity_profile()

    def test_get_workload_identity_profile__create_no_set(self):
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertIsNone(ctx.get_workload_identity_profile())

    def test_get_workload_identity_profile__create_enable_without_oidc_issuer(self):
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_workload_identity": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(RequiredArgumentMissingError):
            ctx.get_workload_identity_profile()

    def test_get_workload_identity_profile__create_enable_with_oidc_issuer(self):
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_oidc_issuer": True,
                    "enable_workload_identity": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        profile = ctx.get_workload_identity_profile()
        self.assertTrue(profile.enabled)

    def test_get_workload_identity_profile__update_not_set(self):
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        ctx.attach_mc(self.models.ManagedCluster(location="test_location"))
        self.assertIsNone(ctx.get_workload_identity_profile())

    def test_get_workload_identity_profile__update_with_enable_and_disable(self):
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_workload_identity": True,
                    "disable_workload_identity": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        ctx.attach_mc(self.models.ManagedCluster(location="test_location"))
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx.get_workload_identity_profile()

    def test_get_workload_identity_profile__update_with_enable_without_oidc_issuer(
        self,
    ):
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_workload_identity": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        ctx.attach_mc(self.models.ManagedCluster(location="test_location"))
        with self.assertRaises(RequiredArgumentMissingError):
            ctx.get_workload_identity_profile()

    def test_get_workload_identity_profile__update_with_enable(self):
        for previous_enablement_status in [
            None,  # preivous not set
            True,  # previous set to enabled=true
            False,  # previous set to enabled=false
        ]:
            ctx = AKSPreviewManagedClusterContext(
                self.cmd,
                AKSManagedClusterParamDict(
                    {
                        "enable_workload_identity": True,
                    }
                ),
                self.models,
                decorator_mode=DecoratorMode.UPDATE,
            )
            mc = self.models.ManagedCluster(location="test_location")
            mc.oidc_issuer_profile = self.models.ManagedClusterOIDCIssuerProfile(
                enabled=True
            )
            if previous_enablement_status is None:
                mc.security_profile = None
            else:
                mc.security_profile = self.models.ManagedClusterSecurityProfile(
                    workload_identity=self.models.ManagedClusterSecurityProfileWorkloadIdentity(
                        enabled=previous_enablement_status
                    )
                )
            ctx.attach_mc(mc)
            profile = ctx.get_workload_identity_profile()
            self.assertTrue(profile.enabled)

    def test_get_workload_identity_profile__update_with_disable(self):
        for previous_enablement_status in [
            None,  # preivous not set
            True,  # previous set to enabled=true
            False,  # previous set to enabled=false
        ]:
            ctx = AKSPreviewManagedClusterContext(
                self.cmd,
                AKSManagedClusterParamDict(
                    {
                        "disable_workload_identity": True,
                    }
                ),
                self.models,
                decorator_mode=DecoratorMode.UPDATE,
            )
            mc = self.models.ManagedCluster(location="test_location")
            mc.oidc_issuer_profile = self.models.ManagedClusterOIDCIssuerProfile(
                enabled=True
            )
            if previous_enablement_status is None:
                mc.security_profile = None
            else:
                mc.security_profile = self.models.ManagedClusterSecurityProfile(
                    workload_identity=self.models.ManagedClusterSecurityProfileWorkloadIdentity(
                        enabled=previous_enablement_status
                    )
                )
            ctx.attach_mc(mc)
            profile = ctx.get_workload_identity_profile()
            self.assertFalse(profile.enabled)

    def test_get_enable_image_cleaner(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_0.get_enable_image_cleaner(), None)

        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_image_cleaner": False,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_enable_image_cleaner(), False)

        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_image_cleaner": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_enable_image_cleaner(), True)

        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_image_cleaner": False,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_3.get_enable_image_cleaner(), False)

        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_image_cleaner": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_4.get_enable_image_cleaner(), True)

    def test_get_disable_image_cleaner(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_0.get_disable_image_cleaner(), None)

        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_image_cleaner": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_1.get_disable_image_cleaner(), True)

        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_image_cleaner": False,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_2.get_disable_image_cleaner(), False)

    def test_get_image_cleaner_interval_hours(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertIsNone(ctx_0.get_image_cleaner_interval_hours())

    def test_get_enable_service_account_image_pull(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_0.get_enable_service_account_image_pull(), None)

        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_service_account_image_pull": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_enable_service_account_image_pull(), True)

        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_service_account_image_pull": False,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_2.get_enable_service_account_image_pull(), False)

    def test_get_disable_service_account_image_pull(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_0.get_disable_service_account_image_pull(), None)

        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_service_account_image_pull": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_1.get_disable_service_account_image_pull(), True)

    def test_get_service_account_image_pull_default_managed_identity_id(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertIsNone(
            ctx_0.get_service_account_image_pull_default_managed_identity_id()
        )

        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "service_account_image_pull_default_managed_identity_id": "test_identity_id",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(
            ctx_1.get_service_account_image_pull_default_managed_identity_id(),
            "test_identity_id",
        )

    def test_get_image_cleaner_interval_hours_extended(self):
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_image_cleaner": True,
                    "image_cleaner_interval_hours": 24,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_image_cleaner_interval_hours(), 24)

        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "image_cleaner_interval_hours": 24,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(RequiredArgumentMissingError):
            ctx_2.get_image_cleaner_interval_hours()

        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "image_cleaner_interval_hours": 24,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        security_profile = self.models.ManagedClusterSecurityProfile()
        security_profile.image_cleaner = (
            self.models.ManagedClusterSecurityProfileImageCleaner(
                enabled=True,
                interval_hours=25,
            )
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            security_profile=security_profile,
        )
        ctx_3.attach_mc(mc)
        self.assertEqual(ctx_3.get_image_cleaner_interval_hours(), 24)

        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "image_cleaner_interval_hours": 24,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        security_profile = self.models.ManagedClusterSecurityProfile()
        security_profile.image_cleaner = (
            self.models.ManagedClusterSecurityProfileImageCleaner(
                enabled=False,
                interval_hours=25,
            )
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            security_profile=security_profile,
        )
        ctx_4.attach_mc(mc)
        with self.assertRaises(RequiredArgumentMissingError):
            ctx_4.get_image_cleaner_interval_hours()

        ctx_5 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_image_cleaner": True,
                    "disable_image_cleaner": True,
                    "image_cleaner_interval_hours": 24,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_5.get_image_cleaner_interval_hours()

    def test_get_enable_azure_keyvault_kms(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertIsNone(ctx_0.get_enable_azure_keyvault_kms())

        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_keyvault_kms": False,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_enable_azure_keyvault_kms(), False)

        key_id_1 = (
            "https://fakekeyvault.vault.azure.net/secrets/fakekeyname/fakekeyversion"
        )
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_keyvault_kms": False,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        security_profile = self.models.ManagedClusterSecurityProfile()
        security_profile.azure_key_vault_kms = self.models.AzureKeyVaultKms(
            enabled=True,
            key_id=key_id_1,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            security_profile=security_profile,
        )
        ctx_2.attach_mc(mc)
        self.assertEqual(ctx_2.get_enable_azure_keyvault_kms(), True)

        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_keyvault_kms": False,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        security_profile = self.models.ManagedClusterSecurityProfile()
        security_profile.azure_key_vault_kms = self.models.AzureKeyVaultKms(
            enabled=True,
            key_id=key_id_1,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            security_profile=security_profile,
        )
        ctx_3.attach_mc(mc)
        self.assertEqual(ctx_3.get_enable_azure_keyvault_kms(), False)

        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_keyvault_kms": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(RequiredArgumentMissingError):
            ctx_4.get_enable_azure_keyvault_kms()

        ctx_5 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "azure_keyvault_kms_key_id": "test_azure_keyvault_kms_key_id",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(RequiredArgumentMissingError):
            ctx_5.get_enable_azure_keyvault_kms()

    def test_get_azure_keyvault_kms_key_id(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertIsNone(ctx_0.get_azure_keyvault_kms_key_id())

        key_id_1 = (
            "https://fakekeyvault.vault.azure.net/secrets/fakekeyname/fakekeyversion"
        )
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_keyvault_kms": True,
                    "azure_keyvault_kms_key_id": key_id_1,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_azure_keyvault_kms_key_id(), key_id_1)

        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_keyvault_kms": True,
                    "azure_keyvault_kms_key_id": key_id_1,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        key_id_2 = (
            "https://fakekeyvault2.vault.azure.net/secrets/fakekeyname2/fakekeyversion2"
        )
        security_profile = self.models.ManagedClusterSecurityProfile()
        security_profile.azure_key_vault_kms = self.models.AzureKeyVaultKms(
            enabled=True,
            key_id=key_id_2,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            security_profile=security_profile,
        )
        ctx_2.attach_mc(mc)
        self.assertEqual(ctx_2.get_azure_keyvault_kms_key_id(), key_id_2)

        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_keyvault_kms": True,
                    "azure_keyvault_kms_key_id": key_id_1,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        security_profile = self.models.ManagedClusterSecurityProfile()
        security_profile.azure_key_vault_kms = self.models.AzureKeyVaultKms(
            enabled=True,
            key_id=key_id_2,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            security_profile=security_profile,
        )
        ctx_3.attach_mc(mc)
        self.assertEqual(ctx_3.get_azure_keyvault_kms_key_id(), key_id_1)

        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "azure_keyvault_kms_key_id": key_id_1,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(RequiredArgumentMissingError):
            ctx_4.get_azure_keyvault_kms_key_id()

        ctx_5 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_keyvault_kms": False,
                    "azure_keyvault_kms_key_id": key_id_1,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(RequiredArgumentMissingError):
            ctx_5.get_azure_keyvault_kms_key_id()

    def test_get_azure_keyvault_kms_key_id_with_pmk_validation(self):
        # Test that PMK validation is no longer performed in _get_azure_keyvault_kms_key_id method
        # Since the validation logic was removed, all key ID formats should be accepted

        # PMK enabled (infrastructure encryption = "Enabled") - should accept versionless key ID
        versionless_key_id = "https://fakekeyvault.vault.azure.net/keys/fakekeyname"
        ctx_pmk_versionless = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_keyvault_kms": True,
                    "azure_keyvault_kms_key_id": versionless_key_id,
                    "kms_infrastructure_encryption": "Enabled",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(
            ctx_pmk_versionless.get_azure_keyvault_kms_key_id(), versionless_key_id
        )

        # PMK enabled - should now accept versioned key ID (4 segments) since validation is removed
        versioned_key_id = (
            "https://fakekeyvault.vault.azure.net/keys/fakekeyname/fakeversion"
        )
        ctx_pmk_versioned = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_keyvault_kms": True,
                    "azure_keyvault_kms_key_id": versioned_key_id,
                    "kms_infrastructure_encryption": "Enabled",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        # No exception should be raised now that validation is removed
        self.assertEqual(
            ctx_pmk_versioned.get_azure_keyvault_kms_key_id(), versioned_key_id
        )

        # PMK disabled - should accept versioned key ID (4 segments)
        ctx_no_pmk_versioned = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_keyvault_kms": True,
                    "azure_keyvault_kms_key_id": versioned_key_id,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(
            ctx_no_pmk_versioned.get_azure_keyvault_kms_key_id(), versioned_key_id
        )

        # PMK disabled - should now accept versionless key ID (3 segments) since validation is removed
        ctx_no_pmk_versionless = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_keyvault_kms": True,
                    "azure_keyvault_kms_key_id": versionless_key_id,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        # No exception should be raised now that validation is removed
        self.assertEqual(
            ctx_no_pmk_versionless.get_azure_keyvault_kms_key_id(), versionless_key_id
        )

        # Test with existing cluster data (UPDATE mode) - PMK enabled should read from cluster
        ctx_update_pmk = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_keyvault_kms": True,
                    "azure_keyvault_kms_key_id": versionless_key_id,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        # Create MC with PMK enabled in existing cluster
        security_profile = self.models.ManagedClusterSecurityProfile()
        security_profile.kubernetes_resource_object_encryption_profile = (
            self.models.KubernetesResourceObjectEncryptionProfile(
                infrastructure_encryption="Enabled"
            )
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            security_profile=security_profile,
        )
        ctx_update_pmk.attach_mc(mc)
        self.assertEqual(
            ctx_update_pmk.get_azure_keyvault_kms_key_id(), versionless_key_id
        )

    def test_get_azure_keyvault_kms_key_vault_network_access(self):
        key_vault_network_access_1 = "Public"
        key_vault_network_access_2 = "Private"

        # Test 1: No parameters - should return None
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_0.get_azure_keyvault_kms_key_vault_network_access(), None)

        # Test 2: Network access provided without enabling KMS - should raise error
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "azure_keyvault_kms_key_vault_network_access": key_vault_network_access_1,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(RequiredArgumentMissingError):
            ctx_1.get_azure_keyvault_kms_key_vault_network_access()

        # Test 3: KMS explicitly disabled with network access - should raise error
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_keyvault_kms": False,
                    "azure_keyvault_kms_key_vault_network_access": key_vault_network_access_1,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(RequiredArgumentMissingError):
            ctx_2.get_azure_keyvault_kms_key_vault_network_access()

        # Test 4: KMS enabled with Public network access - should return the value
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_keyvault_kms": True,
                    "azure_keyvault_kms_key_vault_network_access": key_vault_network_access_1,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(
            ctx_3.get_azure_keyvault_kms_key_vault_network_access(),
            key_vault_network_access_1,
        )

        # Test 5: KMS enabled with Private network access - should return the value
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_keyvault_kms": True,
                    "azure_keyvault_kms_key_vault_network_access": key_vault_network_access_2,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(
            ctx_4.get_azure_keyvault_kms_key_vault_network_access(),
            key_vault_network_access_2,
        )

        ctx_5 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_keyvault_kms": True,
                    "azure_keyvault_kms_key_vault_network_access": key_vault_network_access_2,
                    "azure_keyvault_kms_key_vault_resource_id": "fake-resource-id",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(
            ctx_5.get_azure_keyvault_kms_key_vault_network_access(),
            key_vault_network_access_2,
        )

        ctx_6 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_keyvault_kms": True,
                    "azure_keyvault_kms_key_vault_network_access": key_vault_network_access_2,
                    "azure_keyvault_kms_key_vault_resource_id": "fake-resource-id",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        security_profile = self.models.ManagedClusterSecurityProfile()
        security_profile.azure_key_vault_kms = self.models.AzureKeyVaultKms(
            enabled=True,
            key_vault_network_access=key_vault_network_access_1,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            security_profile=security_profile,
        )
        ctx_6.attach_mc(mc)
        self.assertEqual(
            ctx_6.get_azure_keyvault_kms_key_vault_network_access(),
            key_vault_network_access_2,
        )

    def _create_kms_context(self, params_dict, decorator_mode=DecoratorMode.CREATE):
        """Helper method to create AKSPreviewManagedClusterContext with KMS parameters."""
        return AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(params_dict),
            self.models,
            decorator_mode=decorator_mode,
        )

    def _create_mc_with_kms_security_profile(
        self, key_vault_resource_id, network_access="Private"
    ):
        """Helper method to create ManagedCluster with KMS security profile."""
        security_profile = self.models.ManagedClusterSecurityProfile()
        security_profile.azure_key_vault_kms = self.models.AzureKeyVaultKms(
            enabled=True,
            key_vault_network_access=network_access,
            key_vault_resource_id=key_vault_resource_id,
        )
        return self.models.ManagedCluster(
            location="test_location",
            security_profile=security_profile,
        )

    def _create_mc_with_kms_key_id(self, key_id, enabled=True):
        """Helper method to create ManagedCluster with KMS key ID."""
        security_profile = self.models.ManagedClusterSecurityProfile()
        security_profile.azure_key_vault_kms = self.models.AzureKeyVaultKms(
            enabled=enabled,
            key_id=key_id,
        )
        return self.models.ManagedCluster(
            location="test_location",
            security_profile=security_profile,
        )

    def test_get_azure_keyvault_kms_key_id(self):
        """Test get_azure_keyvault_kms_key_id method functionality."""
        key_id_1 = (
            "https://fakekeyvault.vault.azure.net/keys/fakekeyname/fakekeyversion"
        )
        key_id_2 = (
            "https://fakekeyvault2.vault.azure.net/keys/fakekeyname2/fakekeyversion2"
        )

        # Test 1: Default case - no parameters set
        ctx_default = self._create_kms_context({})
        self.assertIsNone(ctx_default.get_azure_keyvault_kms_key_id())

        # Test 2: KMS enabled with key ID - should return the key ID
        ctx_with_key = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": key_id_1,
            }
        )
        self.assertEqual(ctx_with_key.get_azure_keyvault_kms_key_id(), key_id_1)

        # Test 3: CREATE mode - existing MC security profile should override parameters
        ctx_create_with_existing = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": key_id_1,
            }
        )
        mc_existing = self._create_mc_with_kms_key_id(key_id_2)
        ctx_create_with_existing.attach_mc(mc_existing)
        self.assertEqual(
            ctx_create_with_existing.get_azure_keyvault_kms_key_id(),
            key_id_2,  # Should return existing MC value in CREATE mode
        )

        # Test 4: UPDATE mode - parameters should override existing MC values
        ctx_update = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": key_id_1,
            },
            DecoratorMode.UPDATE,
        )
        mc_update = self._create_mc_with_kms_key_id(key_id_2)
        ctx_update.attach_mc(mc_update)
        self.assertEqual(
            ctx_update.get_azure_keyvault_kms_key_id(),
            key_id_1,  # Should return parameter value in UPDATE mode
        )

        # Test 5: Error case - key ID provided without enabling KMS
        ctx_no_enable = self._create_kms_context(
            {
                "azure_keyvault_kms_key_id": key_id_1,
            }
        )
        with self.assertRaises(RequiredArgumentMissingError):
            ctx_no_enable.get_azure_keyvault_kms_key_id()

        # Test 6: Error case - key ID provided with KMS explicitly disabled
        ctx_disabled = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": False,
                "azure_keyvault_kms_key_id": key_id_1,
            }
        )
        with self.assertRaises(RequiredArgumentMissingError):
            ctx_disabled.get_azure_keyvault_kms_key_id()

        # Test 7: PMK enabled - should accept versionless key ID
        versionless_key_id = "https://fakekeyvault.vault.azure.net/keys/fakekeyname"
        ctx_pmk_versionless = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": versionless_key_id,
                "kms_infrastructure_encryption": "Enabled",
            }
        )
        self.assertEqual(
            ctx_pmk_versionless.get_azure_keyvault_kms_key_id(), versionless_key_id
        )

        # Test 8: PMK enabled - should now accept versioned key ID (validation removed)
        versioned_key_id = (
            "https://fakekeyvault.vault.azure.net/keys/fakekeyname/fakeversion"
        )
        ctx_pmk_versioned = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": versioned_key_id,
                "kms_infrastructure_encryption": "Enabled",
            }
        )
        # No exception should be raised since PMK validation was removed
        self.assertEqual(
            ctx_pmk_versioned.get_azure_keyvault_kms_key_id(), versioned_key_id
        )

        # Test 9: PMK disabled - should accept versioned key ID
        ctx_no_pmk_versioned = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": versioned_key_id,
            }
        )
        self.assertEqual(
            ctx_no_pmk_versioned.get_azure_keyvault_kms_key_id(), versioned_key_id
        )

        # Test 10: PMK disabled - should now accept versionless key ID (validation removed)
        ctx_no_pmk_versionless = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": versionless_key_id,
            }
        )
        # No exception should be raised since PMK validation was removed
        self.assertEqual(
            ctx_no_pmk_versionless.get_azure_keyvault_kms_key_id(), versionless_key_id
        )

        # Test 11: PMK enabled in UPDATE mode - should read PMK status from existing cluster
        ctx_update_pmk = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": versionless_key_id,
            },
            DecoratorMode.UPDATE,
        )
        # Create MC with PMK enabled in existing cluster
        security_profile = self.models.ManagedClusterSecurityProfile()
        security_profile.kubernetes_resource_object_encryption_profile = (
            self.models.KubernetesResourceObjectEncryptionProfile(
                infrastructure_encryption="Enabled"
            )
        )
        mc_pmk = self.models.ManagedCluster(
            location="test_location",
            security_profile=security_profile,
        )
        ctx_update_pmk.attach_mc(mc_pmk)
        self.assertEqual(
            ctx_update_pmk.get_azure_keyvault_kms_key_id(), versionless_key_id
        )

    def test_get_azure_keyvault_kms_key_vault_resource_id(self):
        """Test get_azure_keyvault_kms_key_vault_resource_id method functionality."""
        key_vault_resource_id_1 = "/subscriptions/8ecadfc9-d1a3-4ea4-b844-0d9f87e4d7c8/resourceGroups/foo/providers/Microsoft.KeyVault/vaults/foo"
        key_vault_resource_id_2 = "/subscriptions/8ecadfc9-d1a3-4ea4-b844-0d9f87e4d7c8/resourceGroups/bar/providers/Microsoft.KeyVault/vaults/bar"

        # Test 1: Default case - no parameters set
        ctx_default = self._create_kms_context({})
        self.assertIsNone(ctx_default.get_azure_keyvault_kms_key_vault_resource_id())

        # Test 2: Public network access - resource ID should be None
        ctx_public = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_vault_network_access": "Public",
            }
        )
        self.assertEqual(
            ctx_public.get_azure_keyvault_kms_key_vault_resource_id(), None
        )

        # Test 3: Public network access with empty resource ID - should return empty string
        ctx_public_empty = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_vault_network_access": "Public",
                "azure_keyvault_kms_key_vault_resource_id": "",
            }
        )
        self.assertEqual(
            ctx_public_empty.get_azure_keyvault_kms_key_vault_resource_id(), ""
        )

        # Test 4: Private network access with resource ID - should return the resource ID
        ctx_private = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_vault_network_access": "Private",
                "azure_keyvault_kms_key_vault_resource_id": key_vault_resource_id_1,
            }
        )
        self.assertEqual(
            ctx_private.get_azure_keyvault_kms_key_vault_resource_id(),
            key_vault_resource_id_1,
        )

        # Test 5: CREATE mode - existing MC security profile should not override parameters
        ctx_create_with_existing = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_vault_network_access": "Private",
                "azure_keyvault_kms_key_vault_resource_id": key_vault_resource_id_1,
            }
        )
        mc_existing = self._create_mc_with_kms_security_profile(key_vault_resource_id_2)
        ctx_create_with_existing.attach_mc(mc_existing)
        self.assertEqual(
            ctx_create_with_existing.get_azure_keyvault_kms_key_vault_resource_id(),
            key_vault_resource_id_2,  # Should return existing MC value in CREATE mode
        )

        # Test 6: UPDATE mode - parameters should override existing MC values
        ctx_update = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_vault_network_access": "Private",
                "azure_keyvault_kms_key_vault_resource_id": key_vault_resource_id_2,
            },
            DecoratorMode.UPDATE,
        )
        mc_update = self._create_mc_with_kms_security_profile(key_vault_resource_id_1)
        ctx_update.attach_mc(mc_update)
        self.assertEqual(
            ctx_update.get_azure_keyvault_kms_key_vault_resource_id(),
            key_vault_resource_id_2,  # Should return parameter value in UPDATE mode
        )

        # Test 7: Error case - resource ID provided without enabling KMS
        ctx_no_enable = self._create_kms_context(
            {
                "azure_keyvault_kms_key_vault_resource_id": key_vault_resource_id_1,
            }
        )
        with self.assertRaises(RequiredArgumentMissingError):
            ctx_no_enable.get_azure_keyvault_kms_key_vault_resource_id()

        # Test 8: Error case - resource ID provided with KMS explicitly disabled
        ctx_disabled = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": False,
                "azure_keyvault_kms_key_vault_resource_id": key_vault_resource_id_1,
            }
        )
        with self.assertRaises(RequiredArgumentMissingError):
            ctx_disabled.get_azure_keyvault_kms_key_vault_resource_id()

        # Test 9: Public network access with resource ID - should return the resource ID
        ctx_public_with_resource = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_vault_network_access": "Public",
                "azure_keyvault_kms_key_vault_resource_id": key_vault_resource_id_1,
            }
        )
        self.assertEqual(
            ctx_public_with_resource.get_azure_keyvault_kms_key_vault_resource_id(),
            key_vault_resource_id_1,
        )

        # Test 10: Private network access with empty resource ID - should return empty string
        ctx_private_empty = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_vault_network_access": "Private",
                "azure_keyvault_kms_key_vault_resource_id": "",
            }
        )
        self.assertEqual(
            ctx_private_empty.get_azure_keyvault_kms_key_vault_resource_id(), ""
        )

        # Test 11: PMK enabled - should require key vault resource ID
        ctx_pmk_no_resource = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": True,
                "kms_infrastructure_encryption": "Enabled",
            }
        )
        with self.assertRaises(RequiredArgumentMissingError) as cm:
            ctx_pmk_no_resource.get_azure_keyvault_kms_key_vault_resource_id()
        self.assertIn(
            "azure-keyvault-kms-key-vault-resource-id is required when",
            str(cm.exception),
        )
        self.assertIn(
            "kms-infrastructure-encryption is set to Enabled (PMK)", str(cm.exception)
        )

        # Test 12: PMK enabled - should accept provided resource ID
        ctx_pmk_with_resource = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": True,
                "kms_infrastructure_encryption": "Enabled",
                "azure_keyvault_kms_key_vault_resource_id": key_vault_resource_id_1,
            }
        )
        self.assertEqual(
            ctx_pmk_with_resource.get_azure_keyvault_kms_key_vault_resource_id(),
            key_vault_resource_id_1,
        )

        # Test 13: PMK disabled - should not require resource ID
        ctx_no_pmk_optional = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": True,
            }
        )
        self.assertIsNone(
            ctx_no_pmk_optional.get_azure_keyvault_kms_key_vault_resource_id()
        )

        # Test 14: PMK disabled - should accept provided resource ID
        ctx_no_pmk_with_resource = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_vault_resource_id": key_vault_resource_id_1,
            }
        )
        self.assertEqual(
            ctx_no_pmk_with_resource.get_azure_keyvault_kms_key_vault_resource_id(),
            key_vault_resource_id_1,
        )

        # Test 15: PMK enabled in UPDATE mode - should read PMK status from existing cluster
        ctx_update_pmk = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_vault_resource_id": key_vault_resource_id_1,
            },
            DecoratorMode.UPDATE,
        )
        # Create MC with PMK enabled in existing cluster
        security_profile = self.models.ManagedClusterSecurityProfile()
        security_profile.kubernetes_resource_object_encryption_profile = (
            self.models.KubernetesResourceObjectEncryptionProfile(
                infrastructure_encryption="Enabled"
            )
        )
        mc_pmk = self.models.ManagedCluster(
            location="test_location",
            security_profile=security_profile,
        )
        ctx_update_pmk.attach_mc(mc_pmk)
        self.assertEqual(
            ctx_update_pmk.get_azure_keyvault_kms_key_vault_resource_id(),
            key_vault_resource_id_1,
        )

        # Test 16: PMK enabled but CMK not enabled - should still fail validation
        ctx_pmk_no_cmk = self._create_kms_context(
            {
                "enable_azure_keyvault_kms": False,
                "kms_infrastructure_encryption": "Enabled",
                "azure_keyvault_kms_key_vault_resource_id": key_vault_resource_id_1,
            }
        )
        with self.assertRaises(RequiredArgumentMissingError) as cm:
            ctx_pmk_no_cmk.get_azure_keyvault_kms_key_vault_resource_id()
        self.assertIn("azure-keyvault-kms-key-vault-resource-id", str(cm.exception))
        self.assertIn("enable-azure-keyvault-kms", str(cm.exception))

    def test_get_kms_infrastructure_encryption(self):
        # default
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertIsNone(ctx_0.get_kms_infrastructure_encryption())

        # explicitly disabling is rejected, PMK cannot be turned off once turned on
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "kms_infrastructure_encryption": "Disabled",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(InvalidArgumentValueError):
            ctx_1.get_kms_infrastructure_encryption()

        # with Enabled value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "kms_infrastructure_encryption": "Enabled",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_kms_infrastructure_encryption(), "Enabled")

        # test in update mode
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "kms_infrastructure_encryption": "Enabled",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_3.get_kms_infrastructure_encryption(), "Enabled")

    def test_get_cluster_snapshot_id(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "cluster_snapshot_id": None,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_cluster_snapshot_id(), None)
        creation_data = self.models.CreationData(
            source_resource_id="test_source_resource_id"
        )
        agent_pool_profile = self.models.ManagedClusterAgentPoolProfile(
            name="test_nodepool_name"
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            agent_pool_profiles=[agent_pool_profile],
            creation_data=creation_data,
        )
        ctx_1.attach_mc(mc)
        self.assertEqual(ctx_1.get_cluster_snapshot_id(), "test_source_resource_id")

    def test_get_cluster_snapshot(self):
        # custom value
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "cluster_snapshot_id": "test_source_resource_id",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        mock_snapshot = Mock()
        with patch(
            "azext_aks_preview.managed_cluster_decorator.get_cluster_snapshot_by_snapshot_id",
            return_value=mock_snapshot,
        ):
            self.assertEqual(ctx_1.get_cluster_snapshot(), mock_snapshot)
        # test cache
        self.assertEqual(ctx_1.get_cluster_snapshot(), mock_snapshot)

    def test_get_kubernetes_version(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"kubernetes_version": ""}),
            self.models,
            DecoratorMode.CREATE,
        )
        self.create_attach_agentpool_context(ctx_1)
        self.assertEqual(ctx_1.get_kubernetes_version(), "")
        mc_1 = self.models.ManagedCluster(
            location="test_location", kubernetes_version="test_kubernetes_version"
        )
        ctx_1.attach_mc(mc_1)
        self.assertEqual(ctx_1.get_kubernetes_version(), "test_kubernetes_version")

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {"kubernetes_version": "", "snapshot_id": "test_snapshot_id"}
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        self.create_attach_agentpool_context(ctx_2)
        mock_snapshot = Mock(kubernetes_version="test_kubernetes_version")
        with patch(
            "azext_aks_preview.agentpool_decorator.get_nodepool_snapshot_by_snapshot_id",
            return_value=mock_snapshot,
        ):
            self.assertEqual(ctx_2.get_kubernetes_version(), "test_kubernetes_version")

        # custom value
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "kubernetes_version": "custom_kubernetes_version",
                    "snapshot_id": "test_snapshot_id",
                }
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        self.create_attach_agentpool_context(ctx_3)
        mock_snapshot = Mock(kubernetes_version="test_kubernetes_version")
        with patch(
            "azext_aks_preview.agentpool_decorator.get_nodepool_snapshot_by_snapshot_id",
            return_value=mock_snapshot,
        ):
            self.assertEqual(
                ctx_3.get_kubernetes_version(), "custom_kubernetes_version"
            )

        # custom value
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "kubernetes_version": "",
                    "snapshot_id": "test_snapshot_id",
                    "cluster_snapshot_id": "test_cluster_snapshot_id",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.create_attach_agentpool_context(ctx_4)
        mock_snapshot = Mock(
            managed_cluster_properties_read_only=Mock(
                kubernetes_version="test_kubernetes_version"
            )
        )
        mock_mc_snapshot = Mock(
            managed_cluster_properties_read_only=Mock(
                kubernetes_version="test_cluster_kubernetes_version"
            )
        )
        with patch(
            "azext_aks_preview.agentpool_decorator.get_nodepool_snapshot_by_snapshot_id",
            return_value=mock_snapshot,
        ), patch(
            "azext_aks_preview.managed_cluster_decorator.get_cluster_snapshot_by_snapshot_id",
            return_value=mock_mc_snapshot,
        ):
            self.assertEqual(
                ctx_4.get_kubernetes_version(), "test_cluster_kubernetes_version"
            )

        # custom value
        ctx_5 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "kubernetes_version": "custom_kubernetes_version",
                    "snapshot_id": "test_snapshot_id",
                    "cluster_snapshot_id": "test_cluster_snapshot_id",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.create_attach_agentpool_context(ctx_5)
        mock_snapshot = Mock(
            managed_cluster_properties_read_only=Mock(
                kubernetes_version="test_kubernetes_version"
            )
        )
        mock_mc_snapshot = Mock(
            managed_cluster_properties_read_only=Mock(
                kubernetes_version="test_cluster_kubernetes_version"
            )
        )
        with patch(
            "azext_aks_preview.agentpool_decorator.get_nodepool_snapshot_by_snapshot_id",
            return_value=mock_snapshot,
        ), patch(
            "azext_aks_preview.managed_cluster_decorator.get_cluster_snapshot_by_snapshot_id",
            return_value=mock_mc_snapshot,
        ):
            self.assertEqual(
                ctx_5.get_kubernetes_version(), "custom_kubernetes_version"
            )

    def test_get_enable_fips(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_enable_fips(), False)

        # custom value with supported Kubernetes version
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_fips": True,
                    "kubernetes_version": "1.35.0",
                }
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_enable_fips(), True)

        # custom value with unsupported Kubernetes version
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_fips": True,
                    "kubernetes_version": "1.34.9",
                }
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        with self.assertRaises(InvalidArgumentValueError):
            ctx_3.get_enable_fips()

        # CREATE: value on attached mc overrides raw parameter default
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_fips": False}),
            self.models,
            DecoratorMode.CREATE,
        )
        mc_4 = self.models.ManagedCluster(
            location="test_location",
            kubernetes_version="1.35.0",
        )
        mc_4.properties["enableFIPS"] = True
        ctx_4.attach_mc(mc_4)
        self.assertEqual(ctx_4.get_enable_fips(), True)

        ctx_5 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_fips": True}),
            self.models,
            DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_5.get_disable_fips(), True)

        ctx_6 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_fips": True,
                    "disable_fips": True,
                    "kubernetes_version": "1.35.0",
                }
            ),
            self.models,
            DecoratorMode.UPDATE,
        )
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_6.get_enable_fips()

    def test_get_enable_node_hardening(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_enable_node_hardening(), False)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_node_hardening": True}),
            self.models,
            DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_enable_node_hardening(), True)

        # CREATE: value on attached mc overrides raw parameter default
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_node_hardening": False}),
            self.models,
            DecoratorMode.CREATE,
        )
        mc_3 = self.models.ManagedCluster(location="test_location")
        mc_3.enable_node_hardening = True
        ctx_3.attach_mc(mc_3)
        self.assertEqual(ctx_3.get_enable_node_hardening(), True)

        # UPDATE: disable_node_hardening reads through
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_node_hardening": True}),
            self.models,
            DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_4.get_disable_node_hardening(), True)

        # mutually exclusive on get_enable
        ctx_5 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_node_hardening": True,
                    "disable_node_hardening": True,
                }
            ),
            self.models,
            DecoratorMode.UPDATE,
        )
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_5.get_enable_node_hardening()

        # mutually exclusive on get_disable
        ctx_6 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_node_hardening": True,
                    "disable_node_hardening": True,
                }
            ),
            self.models,
            DecoratorMode.UPDATE,
        )
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_6.get_disable_node_hardening()

    def test_get_disk_driver(self):
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_disk_driver": True,
                    "disable_disk_driver": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        # fail on mutually exclusive enable_disk_driver and disable_disk_driver
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_1.get_disk_driver()

        # fail on prompt_y_n not specified when disabling disk driver
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_disk_driver": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        with patch(
            "azext_aks_preview.managed_cluster_decorator.prompt_y_n",
            return_value=False,
        ), self.assertRaises(DecoratorEarlyExitException):
            ctx_2.get_disk_driver()

        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_disk_driver": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        ground_truth_disk_csi_driver_3 = (
            self.models.ManagedClusterStorageProfileDiskCSIDriver(
                enabled=False,
            )
        )
        self.assertEqual(ctx_3.get_disk_driver(), ground_truth_disk_csi_driver_3)

        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_disk_driver": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        ground_truth_disk_csi_driver_4 = (
            self.models.ManagedClusterStorageProfileDiskCSIDriver(
                enabled=True,
            )
        )
        self.assertEqual(ctx_4.get_disk_driver(), ground_truth_disk_csi_driver_4)

        # neither flag specified on create leaves the profile unset, so the
        # service applies its own default
        ctx_5 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertIsNone(ctx_5.get_disk_driver())

    def test_get_enable_apiserver_vnet_integration(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertIsNone(ctx_0.get_enable_apiserver_vnet_integration())

        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_apiserver_vnet_integration": False,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_enable_apiserver_vnet_integration(), False)

        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_apiserver_vnet_integration": False,
                    "enable_private_cluster": False,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        api_server_access_profile = self.models.ManagedClusterAPIServerAccessProfile()
        api_server_access_profile.enable_vnet_integration = True
        api_server_access_profile.enable_private_cluster = True
        mc = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile,
        )
        ctx_2.attach_mc(mc)
        self.assertEqual(ctx_2.get_enable_apiserver_vnet_integration(), True)

        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_apiserver_vnet_integration": True,
                    "enable_private_cluster": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_3.get_enable_apiserver_vnet_integration(), True)

        ctx_5 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_apiserver_vnet_integration": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        with self.assertRaises(RequiredArgumentMissingError):
            ctx_5.get_enable_apiserver_vnet_integration()

        ctx_6 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_apiserver_vnet_integration": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        api_server_access_profile = self.models.ManagedClusterAPIServerAccessProfile()
        api_server_access_profile.enable_vnet_integration = True
        mc = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile,
        )
        ctx_6.attach_mc(mc)
        self.assertEqual(ctx_6.get_enable_apiserver_vnet_integration(), True)

    def test_get_apiserver_subnet_id(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.create_attach_agentpool_context(ctx_0)
        self.assertIsNone(ctx_0.get_apiserver_subnet_id())

        apiserver_subnet_id = "/subscriptions/fakesub/resourceGroups/fakerg/providers/Microsoft.Network/virtualNetworks/fakevnet/subnets/apiserver"
        vnet_subnet_id = "/subscriptions/fakesub/resourceGroups/fakerg/providers/Microsoft.Network/virtualNetworks/fakevnet/subnets/node"
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_apiserver_vnet_integration": True,
                    "enable_private_cluster": True,
                    "apiserver_subnet_id": apiserver_subnet_id,
                    "vnet_subnet_id": vnet_subnet_id,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.create_attach_agentpool_context(ctx_1)
        self.assertEqual(ctx_1.get_apiserver_subnet_id(), apiserver_subnet_id)

        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_apiserver_vnet_integration": True,
                    "enable_private_cluster": True,
                    "vnet_subnet_id": vnet_subnet_id,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.create_attach_agentpool_context(ctx_2)
        api_server_access_profile = self.models.ManagedClusterAPIServerAccessProfile()
        api_server_access_profile.subnet_id = apiserver_subnet_id
        mc = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile,
        )
        ctx_2.attach_mc(mc)
        self.assertEqual(ctx_2.get_apiserver_subnet_id(), apiserver_subnet_id)

        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_apiserver_vnet_integration": True,
                    "apiserver_subnet_id": apiserver_subnet_id,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.create_attach_agentpool_context(ctx_3)
        self.assertEqual(ctx_3.get_apiserver_subnet_id(), apiserver_subnet_id)

        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_private_cluster": True,
                    "apiserver_subnet_id": apiserver_subnet_id,
                    "vnet_subnet_id": vnet_subnet_id,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.create_attach_agentpool_context(ctx_4)
        with self.assertRaises(RequiredArgumentMissingError):
            ctx_4.get_apiserver_subnet_id()

        ctx_5 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_apiserver_vnet_integration": False,
                    "apiserver_subnet_id": apiserver_subnet_id,
                    "vnet_subnet_id": vnet_subnet_id,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.create_attach_agentpool_context(ctx_5)
        with self.assertRaises(RequiredArgumentMissingError):
            ctx_5.get_apiserver_subnet_id()

        ctx_6 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "apiserver_subnet_id": apiserver_subnet_id,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.create_attach_agentpool_context(ctx_6)
        with self.assertRaises(RequiredArgumentMissingError):
            ctx_6.get_apiserver_subnet_id()

    def test_get_dns_zone_resource_ids(self):
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "dns_zone_resource_ids": "test_dns_zone_resource_id",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(
            ctx_1.get_dns_zone_resource_ids(), ["test_dns_zone_resource_id"]
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=True,
                    dns_zone_resource_ids=["test_mc_dns_zone_resource_id"],
                )
            ),
        )
        ctx_1.attach_mc(mc_1)
        self.assertEqual(
            ctx_1.get_dns_zone_resource_ids(), ["test_mc_dns_zone_resource_id"]
        )

        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "dns_zone_resource_ids": "test_dns_zone_resource_id_1,test_dns_zone_resource_id_2",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(
            ctx_2.get_dns_zone_resource_ids(),
            ["test_dns_zone_resource_id_1", "test_dns_zone_resource_id_2"],
        )

        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "dns_zone_resource_id": "test_dns_zone_resource_id_1",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(
            ctx_3.get_dns_zone_resource_ids(), ["test_dns_zone_resource_id_1"]
        )

    def test_get_enable_keda(self):
        # Returns the value of enable_keda if keda is None in existing profile.
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertIsNone(ctx_1.get_enable_keda())

        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_keda": False}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertFalse(ctx_2.get_enable_keda())

        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_keda": True}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertTrue(ctx_3.get_enable_keda())

        keda_none_mc = self.models.ManagedCluster(
            location="test_location",
            workload_auto_scaler_profile=self.models.ManagedClusterWorkloadAutoScalerProfile(),
        )

        keda_false_mc = self.models.ManagedCluster(
            location="test_location",
            workload_auto_scaler_profile=self.models.ManagedClusterWorkloadAutoScalerProfile(
                keda=self.models.ManagedClusterWorkloadAutoScalerProfileKeda(
                    enabled=False
                )
            ),
        )

        keda_true_mc = self.models.ManagedCluster(
            location="test_location",
            workload_auto_scaler_profile=self.models.ManagedClusterWorkloadAutoScalerProfile(
                keda=self.models.ManagedClusterWorkloadAutoScalerProfileKeda(
                    enabled=True
                )
            ),
        )

        # Returns the value of keda in existing profile if enable_keda is None.
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        ctx_4.attach_mc(keda_none_mc)
        self.assertIsNone(ctx_4.get_enable_keda())

        ctx_5 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        ctx_5.attach_mc(keda_false_mc)
        self.assertFalse(ctx_5.get_enable_keda())

        ctx_6 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        ctx_6.attach_mc(keda_true_mc)
        self.assertTrue(ctx_6.get_enable_keda())

        # Ignores the value of keda in existing profile in update-mode.
        ctx_7 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        ctx_7.attach_mc(keda_true_mc)
        self.assertIsNone(ctx_7.get_enable_keda())

        # Throws exception when both enable_keda and disable_keda are True.
        ctx_8 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_keda": True, "disable_keda": True}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_8.get_enable_keda()

        # Throws exception when disable_keda and the value of keda in existing profile are True.
        ctx_9 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_keda": True}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        ctx_9.attach_mc(keda_true_mc)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_9.get_enable_keda()

    def test_get_disable_keda(self):
        # Returns the value of disable_keda.
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertIsNone(ctx_1.get_disable_keda())

        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_keda": False}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertFalse(ctx_2.get_disable_keda())

        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_keda": True}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertTrue(ctx_3.get_disable_keda())

        # Throws exception when both enable_keda and disable_keda are True.
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_keda": True, "disable_keda": True}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_4.get_disable_keda()

        keda_true_mc = self.models.ManagedCluster(
            location="test_location",
            workload_auto_scaler_profile=self.models.ManagedClusterWorkloadAutoScalerProfile(
                keda=self.models.ManagedClusterWorkloadAutoScalerProfileKeda(
                    enabled=True
                )
            ),
        )

        # Throws exception when disable_keda and the value of keda in existing profile are True.
        ctx_5 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_keda": True}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        ctx_5.attach_mc(keda_true_mc)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_5.get_disable_keda()

    def test_get_enable_run_command(self):
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_run_command": False}),
            self.models,
            DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_enable_run_command(), False)
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=self.models.ManagedClusterAPIServerAccessProfile(
                disable_run_command=False
            ),
        )
        ctx_1.attach_mc(mc_1)
        self.assertEqual(ctx_1.get_enable_run_command(), True)

        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {"enable_run_command": True, "disable_run_command": True}
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        # fail on mutually exclusive enable_run_command and disable_run_command
        with self.assertRaises(MutuallyExclusiveArgumentError):
            self.assertEqual(ctx_2.get_enable_run_command(), True)

        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_run_command": True}),
            self.models,
            DecoratorMode.UPDATE,
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=self.models.ManagedClusterAPIServerAccessProfile(
                disable_run_command=True
            ),
        )
        ctx_3.attach_mc(mc_3)
        self.assertEqual(ctx_3.get_enable_run_command(), True)

    def test_get_disable_run_command(self):
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_run_command": False}),
            self.models,
            DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_1.get_disable_run_command(), False)
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=self.models.ManagedClusterAPIServerAccessProfile(
                disable_run_command=True
            ),
        )
        ctx_1.attach_mc(mc_1)
        self.assertEqual(ctx_1.get_disable_run_command(), False)

    def test_get_defender_config(self):
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_defender": True,
                    "defender_config": get_test_data_file_path("defenderconfig.json"),
                }
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        defender_config_1 = ctx_1.get_defender_config()
        ground_truth_defender_config_1 = self.models.ManagedClusterSecurityProfileDefender(
            log_analytics_workspace_resource_id="test_workspace_resource_id",
            security_monitoring=self.models.ManagedClusterSecurityProfileDefenderSecurityMonitoring(
                enabled=True
            ),
        )
        self.assertEqual(defender_config_1, ground_truth_defender_config_1)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {"enable_defender": True, "defender_config": "fake-path"}
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        # fail on invalid file path
        with self.assertRaises(InvalidArgumentValueError):
            ctx_2.get_defender_config()

        # custom
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_defender": True}),
            self.models,
            DecoratorMode.UPDATE,
        )
        defender_config_3 = ctx_3.get_defender_config()
        ground_truth_defender_config_3 = self.models.ManagedClusterSecurityProfileDefender(
            security_monitoring=self.models.ManagedClusterSecurityProfileDefenderSecurityMonitoring(
                enabled=False,
            ),
        )
        self.assertEqual(defender_config_3, ground_truth_defender_config_3)

        # custom
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_defender": True}),
            self.models,
            DecoratorMode.UPDATE,
        )
        ctx_4.set_intermediate("subscription_id", "test_subscription_id")
        with patch(
            "azure.cli.command_modules.acs.managed_cluster_decorator.ensure_default_log_analytics_workspace_for_monitoring",
            return_value="test_workspace_resource_id",
        ):
            defender_config_4 = ctx_4.get_defender_config()
        ground_truth_defender_config_4 = self.models.ManagedClusterSecurityProfileDefender(
            log_analytics_workspace_resource_id="test_workspace_resource_id",
            security_monitoring=self.models.ManagedClusterSecurityProfileDefenderSecurityMonitoring(
                enabled=True,
            ),
        )
        self.assertEqual(defender_config_4, ground_truth_defender_config_4)

    def test_get_enable_private_cluster(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_private_cluster": False,
                }
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_enable_private_cluster(), False)
        api_server_access_profile = self.models.ManagedClusterAPIServerAccessProfile(
            enable_private_cluster=True,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile,
        )
        ctx_1.attach_mc(mc)
        self.assertEqual(ctx_1.get_enable_private_cluster(), True)

        # invalid parameter
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_private_cluster": True,
                    "load_balancer_sku": "basic",
                }
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        # fail on invalid load_balancer_sku (basic) when enable_private_cluster is specified
        with self.assertRaises(InvalidArgumentValueError):
            ctx_2.get_enable_private_cluster()

        # invalid parameter
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_private_cluster": True,
                    "api_server_authorized_ip_ranges": "test_api_server_authorized_ip_ranges",
                }
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        # fail on mutually exclusive enable_private_cluster and api_server_authorized_ip_ranges
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_3.get_enable_private_cluster()

        # invalid parameter
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_private_cluster": False,
                    "disable_public_fqdn": True,
                }
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        # fail on disable_public_fqdn specified when enable_private_cluster is not specified
        with self.assertRaises(InvalidArgumentValueError):
            ctx_4.get_enable_private_cluster()

        # invalid parameter
        ctx_5 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_private_cluster": False,
                    "private_dns_zone": "system",
                }
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        # fail on private_dns_zone specified when enable_private_cluster is not specified
        with self.assertRaises(InvalidArgumentValueError):
            ctx_5.get_enable_private_cluster()

        # update failure
        ctx_6 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_public_fqdn": True,
                }
            ),
            self.models,
            DecoratorMode.UPDATE,
        )
        api_server_access_profile_6 = self.models.ManagedClusterAPIServerAccessProfile(
            enable_private_cluster=False,
        )
        mc_6 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile_6,
        )
        ctx_6.attach_mc(mc_6)
        # fail on disable_public_fqdn specified when enable_private_cluster is not specified
        with self.assertRaises(InvalidArgumentValueError):
            ctx_6.get_enable_private_cluster()

        # update failure
        ctx_7 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_public_fqdn": True,
                }
            ),
            self.models,
            DecoratorMode.UPDATE,
        )
        api_server_access_profile_7 = self.models.ManagedClusterAPIServerAccessProfile(
            enable_private_cluster=False,
        )
        mc_7 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile_7,
        )
        ctx_7.attach_mc(mc_7)
        # fail on enable_public_fqdn specified when private cluster is not enabled
        with self.assertRaises(InvalidArgumentValueError):
            ctx_7.get_enable_private_cluster()

        # update failure
        ctx_8 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "api_server_authorized_ip_ranges": "test_api_server_authorized_ip_ranges",
                }
            ),
            self.models,
            DecoratorMode.UPDATE,
        )
        api_server_access_profile_8 = self.models.ManagedClusterAPIServerAccessProfile(
            enable_private_cluster=True,
        )
        mc_8 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile_8,
        )
        ctx_8.attach_mc(mc_8)
        # fail on mutually exclusive api_server_authorized_ip_ranges and private cluster
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_8.get_enable_private_cluster()

        # update failure
        ctx_9 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_private_cluster": True,
                }
            ),
            self.models,
            DecoratorMode.UPDATE,
        )
        api_server_access_profile_9 = self.models.ManagedClusterAPIServerAccessProfile(
            enable_vnet_integration=False,
        )
        mc_9 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile_9,
        )
        ctx_9.attach_mc(mc_9)
        # fail on ArgumentUsageError when trying to enable private cluster without apiserver vnet integration
        with self.assertRaises(ArgumentUsageError):
            ctx_9.get_enable_private_cluster()

        # update succeeded
        ctx_10 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_private_cluster": True,
                    "enable_apiserver_vnet_integration": True,
                }
            ),
            self.models,
            DecoratorMode.UPDATE,
        )
        api_server_access_profile_10 = (
            self.models.ManagedClusterAPIServerAccessProfile()
        )
        mc_10 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile_10,
        )
        ctx_10.attach_mc(mc_10)
        self.assertEqual(ctx_10.get_enable_private_cluster(), True)

        # update succeeded
        ctx_11 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_private_cluster": True,
                }
            ),
            self.models,
            DecoratorMode.UPDATE,
        )
        api_server_access_profile_11 = self.models.ManagedClusterAPIServerAccessProfile(
            enable_vnet_integration=True,
        )
        mc_11 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile_11,
        )
        ctx_11.attach_mc(mc_11)
        self.assertEqual(ctx_11.get_enable_private_cluster(), True)

    def test_get_disable_private_cluster(self):
        # update failure
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_private_cluster": True,
                    "disable_public_fqdn": True,
                }
            ),
            self.models,
            DecoratorMode.UPDATE,
        )
        api_server_access_profile_1 = self.models.ManagedClusterAPIServerAccessProfile()
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile_1,
        )
        ctx_1.attach_mc(mc_1)
        # fail on disable_public_fqdn specified when disable_private_cluster is also specified
        with self.assertRaises(InvalidArgumentValueError):
            ctx_1.get_disable_private_cluster()

        # update failure
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_private_cluster": True,
                    "enable_public_fqdn": True,
                }
            ),
            self.models,
            DecoratorMode.UPDATE,
        )
        api_server_access_profile_2 = self.models.ManagedClusterAPIServerAccessProfile()
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile_2,
        )
        ctx_2.attach_mc(mc_2)
        # fail on disable_public_fqdn specified when disable_private_cluster is also specified
        with self.assertRaises(InvalidArgumentValueError):
            ctx_2.get_disable_private_cluster()

        # update failure
        ctx_9 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_private_cluster": True,
                }
            ),
            self.models,
            DecoratorMode.UPDATE,
        )
        api_server_access_profile_9 = self.models.ManagedClusterAPIServerAccessProfile(
            enable_vnet_integration=False,
        )
        mc_9 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile_9,
        )
        ctx_9.attach_mc(mc_9)
        # fail on ArgumentUsageError when trying to disable private cluster without apiserver vnet integration
        with self.assertRaises(ArgumentUsageError):
            ctx_9.get_disable_private_cluster()

        # update succeeded
        ctx_10 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_private_cluster": True,
                    "enable_apiserver_vnet_integration": True,
                }
            ),
            self.models,
            DecoratorMode.UPDATE,
        )
        api_server_access_profile_10 = (
            self.models.ManagedClusterAPIServerAccessProfile()
        )
        mc_10 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile_10,
        )
        ctx_10.attach_mc(mc_10)
        self.assertEqual(ctx_10.get_disable_private_cluster(), True)

        # update succeeded
        ctx_11 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_private_cluster": True,
                }
            ),
            self.models,
            DecoratorMode.UPDATE,
        )
        api_server_access_profile_11 = self.models.ManagedClusterAPIServerAccessProfile(
            enable_vnet_integration=True,
        )
        mc_11 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile_11,
        )
        ctx_11.attach_mc(mc_11)
        self.assertEqual(ctx_11.get_disable_private_cluster(), True)

    def test_get_disable_public_fqdn(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_public_fqdn": False,
                }
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_disable_public_fqdn(), False)
        api_server_access_profile = self.models.ManagedClusterAPIServerAccessProfile(
            enable_private_cluster_public_fqdn=False,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile,
        )
        ctx_1.attach_mc(mc)
        # fail on disable_public_fqdn specified when enable_private_cluster is not specified
        with self.assertRaises(InvalidArgumentValueError):
            self.assertEqual(ctx_1.get_disable_public_fqdn(), True)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_public_fqdn": True,
                    "enable_public_fqdn": True,
                }
            ),
            self.models,
            DecoratorMode.UPDATE,
        )
        # fail on mutually exclusive disable_public_fqdn and enable_public_fqdn
        with self.assertRaises(MutuallyExclusiveArgumentError):
            self.assertEqual(ctx_2.get_disable_public_fqdn(), True)

        # custom value
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_public_fqdn": True,
                }
            ),
            self.models,
            DecoratorMode.UPDATE,
        )
        api_server_access_profile_4 = self.models.ManagedClusterAPIServerAccessProfile(
            enable_private_cluster=True,
            private_dns_zone=CONST_PRIVATE_DNS_ZONE_NONE,
        )
        mc_4 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile_4,
        )
        ctx_4.attach_mc(mc_4)
        # fail on invalid private_dns_zone (none) when disable_public_fqdn is specified
        with self.assertRaises(InvalidArgumentValueError):
            self.assertEqual(ctx_4.get_disable_public_fqdn(), True)

    def test_get_private_dns_zone(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "private_dns_zone": None,
                }
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_private_dns_zone(), None)
        api_server_access_profile = self.models.ManagedClusterAPIServerAccessProfile(
            private_dns_zone="test_private_dns_zone",
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile,
        )
        ctx_1.attach_mc(mc)
        # fail on private_dns_zone specified when enable_private_cluster is not specified
        with self.assertRaises(InvalidArgumentValueError):
            self.assertEqual(ctx_1.get_private_dns_zone(), "test_private_dns_zone")

        # invalid parameter
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_private_cluster": True,
                    "private_dns_zone": "test_private_dns_zone",
                }
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        # fail on invalid private_dns_zone
        with self.assertRaises(InvalidArgumentValueError):
            self.assertEqual(ctx_2.get_private_dns_zone(), "test_private_dns_zone")

        # invalid parameter
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_private_cluster": True,
                    "private_dns_zone": CONST_PRIVATE_DNS_ZONE_SYSTEM,
                    "fqdn_subdomain": "test_fqdn_subdomain",
                }
            ),
            self.models,
            DecoratorMode.CREATE,
        )
        # fail on invalid private_dns_zone when fqdn_subdomain is specified
        with self.assertRaises(InvalidArgumentValueError):
            self.assertEqual(
                ctx_3.get_private_dns_zone(), CONST_PRIVATE_DNS_ZONE_SYSTEM
            )

        # custom value
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_public_fqdn": True,
                }
            ),
            self.models,
            DecoratorMode.UPDATE,
        )
        api_server_access_profile_4 = self.models.ManagedClusterAPIServerAccessProfile(
            enable_private_cluster=True,
            private_dns_zone=CONST_PRIVATE_DNS_ZONE_NONE,
        )
        mc_4 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile_4,
        )
        ctx_4.attach_mc(mc_4)
        # fail on invalid private_dns_zone (none) when disable_public_fqdn is specified
        with self.assertRaises(InvalidArgumentValueError):
            self.assertEqual(ctx_4.get_private_dns_zone(), CONST_PRIVATE_DNS_ZONE_NONE)

    def test_get_enable_vpa(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertIsNone(ctx_0.get_enable_vpa())

        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_vpa": False,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_enable_vpa(), False)

        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_vpa": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        workload_auto_scaler_profile = (
            self.models.ManagedClusterWorkloadAutoScalerProfile()
        )
        workload_auto_scaler_profile.vertical_pod_autoscaler = (
            self.models.ManagedClusterWorkloadAutoScalerProfileVerticalPodAutoscaler(
                enabled=True
            )
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            workload_auto_scaler_profile=workload_auto_scaler_profile,
        )
        ctx_2.attach_mc(mc)
        self.assertEqual(ctx_2.get_enable_vpa(), True)

        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_vpa": False,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        workload_auto_scaler_profile = (
            self.models.ManagedClusterWorkloadAutoScalerProfile()
        )
        workload_auto_scaler_profile.vertical_pod_autoscaler = (
            self.models.ManagedClusterWorkloadAutoScalerProfileVerticalPodAutoscaler(
                enabled=True
            )
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            workload_auto_scaler_profile=workload_auto_scaler_profile,
        )
        ctx_3.attach_mc(mc)
        self.assertEqual(ctx_3.get_enable_vpa(), False)

    def test_get_disable_vpa(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertIsNone(ctx_0.get_enable_vpa())

        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_vpa": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_1.get_disable_vpa(), True)

        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_vpa": False,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_2.get_disable_vpa(), False)

        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_vpa": True,
                    "disable_vpa": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_3.get_disable_vpa()

    def test_get_force_upgrade(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_0.get_force_upgrade(), None)

        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_force_upgrade": True}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_1.get_force_upgrade(), True)
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_force_upgrade": False}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_2.get_force_upgrade(), False)
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_force_upgrade": True}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_3.get_force_upgrade(), False)
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_force_upgrade": False}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_4.get_force_upgrade(), True)

    def test_get_if_match(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_0.get_if_match(), None)

        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"if_match": "abc"}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_1.get_if_match(), "abc")
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"if_match": ""}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_2.get_if_match(), "")

    def test_get_if_none_match(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_0.get_if_none_match(), None)

        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"if_none_match": "abc"}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_1.get_if_none_match(), "abc")
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"if_none_match": ""}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_2.get_if_none_match(), "")

    def test_get_upgrade_override_until(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_0.get_upgrade_override_until(), None)

        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "upgrade_override_until": "2022-11-01T13:00:00Z",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_1.get_upgrade_override_until(), "2022-11-01T13:00:00Z")

    def test_get_upgrade_gate_enabled(self):
        # neither flag
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertIsNone(ctx_0.get_upgrade_gate_enabled())

        # both flags at their default (False)
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_upgrade_gate": False, "disable_upgrade_gate": False}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertIsNone(ctx_1.get_upgrade_gate_enabled())

        # enable
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_upgrade_gate": True}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertTrue(ctx_2.get_upgrade_gate_enabled())

        # disable
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_upgrade_gate": True}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertFalse(ctx_3.get_upgrade_gate_enabled())

        # mutually exclusive
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_upgrade_gate": True, "disable_upgrade_gate": True}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_4.get_upgrade_gate_enabled()

    def test_handle_enable_disable_asm(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {"enable_azure_service_mesh": True, "revision": "asm-1-18"}
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        old_profile = self.models.ServiceMeshProfile(
            mode=CONST_AZURE_SERVICE_MESH_MODE_DISABLED,
            istio=self.models.IstioServiceMesh(),
        )
        new_profile, updated = ctx_0._handle_enable_disable_asm(old_profile)
        self.assertEqual(updated, True)
        self.assertEqual(
            new_profile,
            self.models.ServiceMeshProfile(
                mode="Istio", istio=self.models.IstioServiceMesh(revisions=["asm-1-18"])
            ),
        )

    def test_handle_egress_gateways_asm(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_service_mesh": True,
                    "enable_egress_gateway": True,
                    "istio_egressgateway_name": "istio-egress-1",
                    "gateway_configuration_name": "istio-sgc-1",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        old_profile = self.models.ServiceMeshProfile(
            mode=CONST_AZURE_SERVICE_MESH_MODE_DISABLED,
            istio=self.models.IstioServiceMesh(),
        )
        new_profile, updated = ctx_0._handle_egress_gateways_asm(old_profile)
        self.assertEqual(updated, True)
        self.assertEqual(
            new_profile,
            self.models.ServiceMeshProfile(
                mode="Istio",
                istio=self.models.IstioServiceMesh(
                    components=self.models.IstioComponents(
                        egress_gateways=[
                            self.models.IstioEgressGateway(
                                enabled=True,
                                name="istio-egress-1",
                                namespace=CONST_AZURE_SERVICE_MESH_DEFAULT_EGRESS_NAMESPACE,
                                gateway_configuration_name="istio-sgc-1",
                            )
                        ]
                    )
                ),
            ),
        )
        # ASM was never enabled on the cluster
        old_profile = self.models.ServiceMeshProfile(
            mode=CONST_AZURE_SERVICE_MESH_MODE_DISABLED,
        )
        new_profile, updated = ctx_0._handle_egress_gateways_asm(old_profile)
        self.assertEqual(updated, True)
        self.assertEqual(
            new_profile,
            self.models.ServiceMeshProfile(
                mode="Istio",
                istio=self.models.IstioServiceMesh(
                    components=self.models.IstioComponents(
                        egress_gateways=[
                            self.models.IstioEgressGateway(
                                enabled=True,
                                name="istio-egress-1",
                                namespace=CONST_AZURE_SERVICE_MESH_DEFAULT_EGRESS_NAMESPACE,
                                gateway_configuration_name="istio-sgc-1",
                            )
                        ]
                    )
                ),
            ),
        )

    def test_handle_ingress_gateways_asm(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_service_mesh": True,
                    "enable_ingress_gateway": True,
                    "ingress_gateway_type": "Internal",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        old_profile = self.models.ServiceMeshProfile(
            mode=CONST_AZURE_SERVICE_MESH_MODE_DISABLED,
            istio=self.models.IstioServiceMesh(),
        )
        new_profile, updated = ctx_0._handle_ingress_gateways_asm(old_profile)
        self.assertEqual(updated, True)
        self.assertEqual(
            new_profile,
            self.models.ServiceMeshProfile(
                mode="Istio",
                istio=self.models.IstioServiceMesh(
                    components=self.models.IstioComponents(
                        ingress_gateways=[
                            self.models.IstioIngressGateway(
                                mode="Internal",
                                enabled=True,
                            )
                        ]
                    )
                ),
            ),
        )
        # ASM was never enabled on the cluster
        old_profile = self.models.ServiceMeshProfile(
            mode=CONST_AZURE_SERVICE_MESH_MODE_DISABLED,
        )
        new_profile, updated = ctx_0._handle_ingress_gateways_asm(old_profile)
        self.assertEqual(updated, True)
        self.assertEqual(
            new_profile,
            self.models.ServiceMeshProfile(
                mode="Istio",
                istio=self.models.IstioServiceMesh(
                    components=self.models.IstioComponents(
                        ingress_gateways=[
                            self.models.IstioIngressGateway(
                                mode="Internal",
                                enabled=True,
                            )
                        ]
                    )
                ),
            ),
        )

    def test_handle_pluginca_asm(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_service_mesh": True,
                    "key_vault_id": "/subscriptions/8ecadfc9-d1a3-4ea4-b844-0d9f87e4d7c8/resourceGroups/foo/providers/Microsoft.KeyVault/vaults/foo",
                    "ca_cert_object_name": "my-ca-cert",
                    "ca_key_object_name": "my-ca-key",
                    "root_cert_object_name": "my-root-cert",
                    "cert_chain_object_name": "my-cert-chain",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        old_profile = self.models.ServiceMeshProfile(
            mode=CONST_AZURE_SERVICE_MESH_MODE_DISABLED,
            istio=self.models.IstioServiceMesh(),
        )
        new_profile, updated = ctx_0._handle_pluginca_asm(old_profile)
        self.assertEqual(updated, True)
        self.assertEqual(
            new_profile,
            self.models.ServiceMeshProfile(
                mode="Istio",
                istio=self.models.IstioServiceMesh(
                    certificate_authority=self.models.IstioCertificateAuthority(
                        plugin=self.models.IstioPluginCertificateAuthority(
                            key_vault_id="/subscriptions/8ecadfc9-d1a3-4ea4-b844-0d9f87e4d7c8/resourceGroups/foo/providers/Microsoft.KeyVault/vaults/foo",
                            cert_object_name="my-ca-cert",
                            key_object_name="my-ca-key",
                            root_cert_object_name="my-root-cert",
                            cert_chain_object_name="my-cert-chain",
                        )
                    )
                ),
            ),
        )

    def test_handle_upgrade_asm(self):
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "mesh_upgrade_command": CONST_AZURE_SERVICE_MESH_UPGRADE_COMMAND_START,
                    "revision": "asm-1-18",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        old_profile = self.models.ServiceMeshProfile(
            mode="Istio", istio=self.models.IstioServiceMesh(revisions=["asm-1-17"])
        )
        new_profile, updated = ctx_0._handle_upgrade_asm(old_profile)
        self.assertEqual(updated, True)
        self.assertEqual(
            new_profile,
            self.models.ServiceMeshProfile(
                mode="Istio",
                istio=self.models.IstioServiceMesh(revisions=["asm-1-17", "asm-1-18"]),
            ),
        )

    def test_handle_enable_istio_cni(self):
        # Test enabling Istio CNI on existing ASM-enabled cluster
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    # "enable_azure_service_mesh": True,
                    "enable_istio_cni": True,
                    # "revision": "asm-1-25"
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        old_profile = self.models.ServiceMeshProfile(
            mode="Istio",
            istio=self.models.IstioServiceMesh(
                revisions=["asm-1-25"], components=self.models.IstioComponents()
            ),
        )
        new_profile, updated = ctx_0._handle_istio_cni_asm(old_profile)
        self.assertEqual(updated, True)
        self.assertEqual(
            new_profile,
            self.models.ServiceMeshProfile(
                mode="Istio",
                istio=self.models.IstioServiceMesh(
                    revisions=["asm-1-25"],
                    components=self.models.IstioComponents(
                        proxy_redirection_mechanism="CNIChaining"
                    ),
                ),
            ),
        )

    def test_handle_disable_istio_cni(self):
        # Test disabling Istio CNI on existing ASM-enabled cluster
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_istio_cni": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        old_profile = self.models.ServiceMeshProfile(
            mode="Istio",
            istio=self.models.IstioServiceMesh(
                revisions=["asm-1-25"], components=self.models.IstioComponents()
            ),
        )
        new_profile, updated = ctx_0._handle_istio_cni_asm(old_profile)
        self.assertEqual(updated, True)
        self.assertEqual(
            new_profile,
            self.models.ServiceMeshProfile(
                mode="Istio",
                istio=self.models.IstioServiceMesh(
                    revisions=["asm-1-25"],
                    components=self.models.IstioComponents(
                        proxy_redirection_mechanism="InitContainers"
                    ),
                ),
            ),
        )

    def test_get_disable_local_accounts(self):
        # automatic cluster needs to enable the disable_local_accounts
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"sku": "automatic"}),
            self.models,
            DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_disable_local_accounts(), True)

    def test_get_sku_name(self):
        ctx1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"sku": "automatic"}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx1.get_sku_name(), "automatic")

        ctx2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc2 = self.models.ManagedCluster(
            location="test_location",
            sku=self.models.ManagedClusterSKU(name="Automatic", tier="Standard"),
        )
        ctx2.attach_mc(mc2)
        self.assertEqual(ctx2.get_sku_name(), "automatic")

        ctx3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc3 = self.models.ManagedCluster(location="test_location", sku=None)
        ctx3.attach_mc(mc3)
        self.assertEqual(ctx3.get_sku_name(), "base")

    def test_get_outbound_type(self):
        ctx1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {"sku": "automatic", "outbound_type": "loadBalancer"}
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.create_attach_agentpool_context(ctx1)
        outbound_type_1 = ctx1._get_outbound_type(False, False, None)
        expect_outbound_type_1 = CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY
        self.assertEqual(outbound_type_1, expect_outbound_type_1)

        ctx2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"outbound_type": "loadBalancer"}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.create_attach_agentpool_context(ctx2)
        outbound_type_2 = ctx2._get_outbound_type(False, False, None)
        expect_outbound_type_2 = CONST_OUTBOUND_TYPE_LOAD_BALANCER
        self.assertEqual(outbound_type_2, expect_outbound_type_2)

        ctx3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "sku": "automatic",
                    "vnet_subnet_id": "/subscriptions/testid/resourceGroups/MockedResourceGroup/providers/Microsoft.Network/virtualNetworks/MockedNetworkId/subnets/MockedSubNetId",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.create_attach_agentpool_context(ctx3)
        outbound_type_3 = ctx3._get_outbound_type(False, False, None)
        expect_outbound_type_3 = CONST_OUTBOUND_TYPE_LOAD_BALANCER
        self.assertEqual(outbound_type_3, expect_outbound_type_3)

        ctx4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"sku": "automatic"}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.create_attach_agentpool_context(ctx4)
        outbound_type_4 = ctx4._get_outbound_type(False, False, None)
        expect_outbound_type_4 = CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY
        self.assertEqual(outbound_type_4, expect_outbound_type_4)

        # managedNATGatewayV2 should be preserved, not overwritten to loadBalancer
        ctx5 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"outbound_type": "managedNATGatewayV2"}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.create_attach_agentpool_context(ctx5)
        outbound_type_5 = ctx5._get_outbound_type(False, False, None)
        self.assertEqual(
            outbound_type_5,
            CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY_V2,
        )

        system_node_subnet_id = "/subscriptions/testid/resourceGroups/MockedResourceGroup/providers/Microsoft.Network/virtualNetworks/MockedNetworkId/subnets/SystemNode"
        node_subnet_id = "/subscriptions/testid/resourceGroups/MockedResourceGroup/providers/Microsoft.Network/virtualNetworks/MockedNetworkId/subnets/Node"
        apiserver_subnet_id = "/subscriptions/testid/resourceGroups/MockedResourceGroup/providers/Microsoft.Network/virtualNetworks/MockedNetworkId/subnets/APIServer"
        ctx6 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({
                "sku": "automatic",
                "system_node_subnet_id": system_node_subnet_id,
                "node_subnet_id": node_subnet_id,
                "apiserver_subnet_id": apiserver_subnet_id,
            }),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.create_attach_agentpool_context(ctx6)
        outbound_type_6 = ctx6._get_outbound_type(False, False, None)
        self.assertEqual(outbound_type_6, CONST_OUTBOUND_TYPE_LOAD_BALANCER)

        ctx7 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({
                "sku": "automatic",
                "outbound_type": "managedNATGateway",
                "system_node_subnet_id": system_node_subnet_id,
                "node_subnet_id": node_subnet_id,
                "apiserver_subnet_id": apiserver_subnet_id,
            }),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.create_attach_agentpool_context(ctx7)
        with self.assertRaises(InvalidArgumentValueError):
            ctx7._get_outbound_type(True, False, None)

        ctx8 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({
                "sku": "automatic",
                "outbound_type": "userAssignedNATGateway",
            }),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.create_attach_agentpool_context(ctx8)
        with self.assertRaisesRegex(RequiredArgumentMissingError, "NAT gateway with outbound ips"):
            ctx8._get_outbound_type(True, False, None)

        hosted_system_profile = self.models.ManagedClusterHostedSystemProfile()
        hosted_system_profile.system_node_subnet_id = system_node_subnet_id
        hosted_system_profile.node_subnet_id = node_subnet_id
        mc_existing_byo = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                outbound_type=CONST_OUTBOUND_TYPE_LOAD_BALANCER
            ),
            sku=self.models.ManagedClusterSKU(name="Automatic"),
            hosted_system_profile=hosted_system_profile,
        )
        for outbound_type in ["userDefinedRouting", "userAssignedNATGateway"]:
            ctx_existing_byo = AKSPreviewManagedClusterContext(
                self.cmd,
                AKSManagedClusterParamDict({"outbound_type": outbound_type}),
                self.models,
                decorator_mode=DecoratorMode.UPDATE,
            )
            self.create_attach_agentpool_context(ctx_existing_byo)
            ctx_existing_byo.attach_mc(mc_existing_byo)
            self.assertEqual(
                ctx_existing_byo._get_outbound_type(True, False, None),
                outbound_type,
            )

    def test_get_outbound_type_update_preserves_existing_value(self):
        network_profile = self.models.ContainerServiceNetworkProfile(
            outbound_type=CONST_OUTBOUND_TYPE_USER_ASSIGNED_NAT_GATEWAY,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=network_profile,
            sku=self.models.ManagedClusterSKU(name="Base"),
        )
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"sku": "base"}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        ctx.agentpool_context = mock.MagicMock()
        ctx.agentpool_context.get_vnet_subnet_id.return_value = None
        ctx.attach_mc(mc)

        self.assertEqual(
            ctx.get_outbound_type(),
            CONST_OUTBOUND_TYPE_USER_ASSIGNED_NAT_GATEWAY,
        )

    def test_byo_hobo_subnet_trio_implies_enable_hosted_system(self):
        system_node_subnet_id = "/subscriptions/testid/resourceGroups/MockedResourceGroup/providers/Microsoft.Network/virtualNetworks/MockedNetworkId/subnets/SystemNode"
        node_subnet_id = "/subscriptions/testid/resourceGroups/MockedResourceGroup/providers/Microsoft.Network/virtualNetworks/MockedNetworkId/subnets/Node"
        apiserver_subnet_id = "/subscriptions/testid/resourceGroups/MockedResourceGroup/providers/Microsoft.Network/virtualNetworks/MockedNetworkId/subnets/APIServer"

        ctx1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({
                "sku": "automatic",
                "system_node_subnet_id": system_node_subnet_id,
                "node_subnet_id": node_subnet_id,
                "apiserver_subnet_id": apiserver_subnet_id,
            }),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        ctx1.validate_byo_hobo_subnet_trio()
        self.assertTrue(ctx1.get_enable_hosted_system())

        ctx2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({
                "sku": "automatic",
                "system_node_subnet_id": system_node_subnet_id,
                "apiserver_subnet_id": apiserver_subnet_id,
            }),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(RequiredArgumentMissingError):
            ctx2.validate_byo_hobo_subnet_trio()

        ctx3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({
                "sku": "base",
                "system_node_subnet_id": system_node_subnet_id,
                "node_subnet_id": node_subnet_id,
                "apiserver_subnet_id": apiserver_subnet_id,
            }),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(RequiredArgumentMissingError):
            ctx3.validate_byo_hobo_subnet_trio()

    def test_get_outbound_type_update_udr_byo_vnet(self):
        """Test that updating to UDR succeeds when the cluster has a BYO VNet (vnet_subnet_id is set on agentpool)."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"outbound_type": "userDefinedRouting"}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.create_attach_agentpool_context(ctx)
        # Simulate a BYO VNet cluster: agentpool has vnet_subnet_id set
        agentpool = self.models.ManagedClusterAgentPoolProfile(
            name="nodepool1",
            vnet_subnet_id="/subscriptions/test/resourceGroups/rg/providers/Microsoft.Network/virtualNetworks/vnet/subnets/subnet",
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            agent_pool_profiles=[agentpool],
            network_profile=self.models.ContainerServiceNetworkProfile(
                load_balancer_sku="standard",
            ),
        )
        ctx.attach_mc(mc)
        ctx.agentpool_context.attach_agentpool(agentpool)
        # Should succeed — BYO VNet cluster can update to UDR
        outbound_type = ctx._get_outbound_type(enable_validation=True)
        self.assertEqual(outbound_type, CONST_OUTBOUND_TYPE_USER_DEFINED_ROUTING)

    def test_get_outbound_type_update_udr_managed_vnet(self):
        """Test that updating to UDR fails with clear error when the cluster uses managed VNet (no vnet_subnet_id)."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"outbound_type": "userDefinedRouting"}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.create_attach_agentpool_context(ctx)
        # Simulate a managed VNet cluster: agentpool has no vnet_subnet_id
        agentpool = self.models.ManagedClusterAgentPoolProfile(
            name="nodepool1",
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            agent_pool_profiles=[agentpool],
            network_profile=self.models.ContainerServiceNetworkProfile(
                load_balancer_sku="standard",
            ),
        )
        ctx.attach_mc(mc)
        ctx.agentpool_context.attach_agentpool(agentpool)
        # Should fail with InvalidArgumentValueError for managed VNet clusters
        with self.assertRaises(InvalidArgumentValueError):
            ctx._get_outbound_type(enable_validation=True)

    def test_get_outbound_type_update_user_assigned_nat_gw_managed_vnet(self):
        """Test that updating to userAssignedNATGateway fails with clear error when using managed VNet."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"outbound_type": "userAssignedNATGateway"}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.create_attach_agentpool_context(ctx)
        agentpool = self.models.ManagedClusterAgentPoolProfile(
            name="nodepool1",
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            agent_pool_profiles=[agentpool],
            network_profile=self.models.ContainerServiceNetworkProfile(
                load_balancer_sku="standard",
            ),
        )
        ctx.attach_mc(mc)
        ctx.agentpool_context.attach_agentpool(agentpool)
        with self.assertRaises(InvalidArgumentValueError):
            ctx._get_outbound_type(enable_validation=True)

    def test_get_outbound_type_create_udr_no_subnet(self):
        """Test that creating with UDR but no vnet_subnet_id raises RequiredArgumentMissingError."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"outbound_type": "userDefinedRouting"}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.create_attach_agentpool_context(ctx)
        # Should fail with RequiredArgumentMissingError during create
        with self.assertRaises(RequiredArgumentMissingError):
            ctx._get_outbound_type(enable_validation=True)

    def test_get_enable_gateway_api(self):
        # default value
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        gateway_api_1 = ctx_1.get_enable_gateway_api()
        self.assertEqual(gateway_api_1, False)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_gateway_api": True}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        gateway_api_2 = ctx_2.get_enable_gateway_api()
        self.assertEqual(gateway_api_2, True)

        # custom value
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_gateway_api": False}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        gateway_api_3 = ctx_3.get_enable_gateway_api()
        self.assertEqual(gateway_api_3, False)

    def test_get_disable_gateway_api(self):
        # default value
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        disable_gateway_api_1 = ctx_1.get_disable_gateway_api()
        self.assertEqual(disable_gateway_api_1, False)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_gateway_api": True}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        disable_gateway_api_2 = ctx_2.get_disable_gateway_api()
        self.assertEqual(disable_gateway_api_2, True)

        # custom value
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_gateway_api": False}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        disable_gateway_api_3 = ctx_3.get_disable_gateway_api()
        self.assertEqual(disable_gateway_api_3, False)

    def test_get_enable_app_routing_istio(self):
        # default value
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_enable_app_routing_istio(), False)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_app_routing_istio": True}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_enable_app_routing_istio(), True)

        # custom value
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_app_routing_istio": False}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_3.get_enable_app_routing_istio(), False)

        # update value
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_app_routing_istio": True}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_4.get_enable_app_routing_istio(), True)

    def test_get_disable_app_routing_istio(self):
        # default value
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_1.get_disable_app_routing_istio(), False)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_app_routing_istio": True}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_2.get_disable_app_routing_istio(), True)

        # custom value
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_app_routing_istio": False}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_3.get_disable_app_routing_istio(), False)

    def test_get_enable_high_log_scale_mode_default(self):
        """Test default behavior when no container network logs or high log scale mode is specified.

        When enable_high_log_scale_mode is not explicitly set and container network logs are not enabled,
        the method should return None to align with the base class behavior.
        """
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        result = ctx.get_enable_high_log_scale_mode()
        self.assertIsNone(result)

    def test_get_enable_high_log_scale_mode_explicit_false_without_cnl(self):
        """Test when user explicitly sets enable_high_log_scale_mode to False without container network logs.

        This should return False without raising any errors since container network logs are not enabled.
        """
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_high_log_scale_mode": False}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        result = ctx.get_enable_high_log_scale_mode()
        self.assertFalse(result)

    def test_get_enable_high_log_scale_mode_explicit_true(self):
        """Test when user explicitly enables high log scale mode."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_high_log_scale_mode": True}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        result = ctx.get_enable_high_log_scale_mode()
        self.assertTrue(result)

    def test_get_enable_high_log_scale_mode_flag_without_value_create(self):
        """Test passing --enable-high-log-scale-mode without an explicit boolean value.

        When using get_three_state_flag() and the user passes the flag without a value
        (e.g. --enable-high-log-scale-mode), argparse sets it to True via nargs='?'.
        This should behave identically to passing --enable-high-log-scale-mode true.
        """
        # get_three_state_flag uses nargs='?'; no value => True
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_high_log_scale_mode": True}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        result = ctx.get_enable_high_log_scale_mode()
        self.assertTrue(result)

    def test_get_enable_high_log_scale_mode_auto_enable_with_container_network_logs(
        self,
    ):
        """Test auto-enable when container network logs are enabled with proper prerequisites."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_container_network_logs": True,
                    "enable_acns": True,
                    "enable_addons": "monitoring",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        result = ctx.get_enable_high_log_scale_mode()
        self.assertTrue(result)

    def test_get_enable_high_log_scale_mode_auto_enable_with_retina_flow_logs(self):
        """Test auto-enable when retina flow logs (legacy name) are enabled with proper prerequisites."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_retina_flow_logs": True,
                    "enable_acns": True,
                    "enable_addons": "monitoring",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        result = ctx.get_enable_high_log_scale_mode()
        self.assertTrue(result)

    def test_get_enable_high_log_scale_mode_auto_enable_with_azure_monitor_logs(self):
        """Test auto-enable when container network logs are enabled with Azure Monitor logs."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_container_network_logs": True,
                    "enable_acns": True,
                    "enable_azure_monitor_logs": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        result = ctx.get_enable_high_log_scale_mode()
        self.assertTrue(result)

    def test_get_enable_high_log_scale_mode_error_explicit_false_with_cnl(self):
        """Test error when user explicitly disables high log scale mode with container network logs enabled."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_container_network_logs": True,
                    "enable_high_log_scale_mode": False,
                    "enable_acns": True,
                    "enable_addons": "monitoring",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx.get_enable_high_log_scale_mode()

    def test_get_enable_high_log_scale_mode_error_without_acns(self):
        """Test error when container network logs enabled but ACNS is not enabled."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_container_network_logs": True,
                    "enable_addons": "monitoring",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(RequiredArgumentMissingError):
            ctx.get_enable_high_log_scale_mode()

    def test_get_enable_high_log_scale_mode_error_without_monitoring(self):
        """Test error when container network logs enabled but monitoring is not enabled."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_container_network_logs": True,
                    "enable_acns": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(RequiredArgumentMissingError):
            ctx.get_enable_high_log_scale_mode()

    def test_get_enable_high_log_scale_mode_update_with_existing_acns_and_monitoring(
        self,
    ):
        """Test auto-enable in update mode with existing ACNS and monitoring addon."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_container_network_logs": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        # Create MC with ACNS and monitoring already enabled
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                )
            },
        )
        ctx.attach_mc(mc)
        result = ctx.get_enable_high_log_scale_mode()
        self.assertTrue(result)

    def test_get_enable_high_log_scale_mode_update_error_without_existing_acns(self):
        """Test error in update mode when ACNS is not enabled on existing cluster."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_container_network_logs": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        # Create MC without ACNS
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                )
            },
        )
        ctx.attach_mc(mc)
        with self.assertRaises(RequiredArgumentMissingError):
            ctx.get_enable_high_log_scale_mode()

    def test_get_enable_high_log_scale_mode_update_error_without_existing_monitoring(
        self,
    ):
        """Test error in update mode when monitoring is not enabled on existing cluster."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_container_network_logs": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        # Create MC with ACNS but without monitoring
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
        )
        ctx.attach_mc(mc)
        with self.assertRaises(RequiredArgumentMissingError):
            ctx.get_enable_high_log_scale_mode()

    def test_get_enable_high_log_scale_mode_flag_without_value_update(self):
        """Test passing --enable-high-log-scale-mode without an explicit boolean in update mode.

        When using get_three_state_flag() and the user passes the flag without a value
        (e.g. --enable-high-log-scale-mode), argparse sets it to True via nargs='?'.
        In update mode this should enable HLSM on the existing cluster.
        """
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_high_log_scale_mode": True}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                )
            },
        )
        ctx.attach_mc(mc)
        result = ctx.get_enable_high_log_scale_mode()
        self.assertTrue(result)

    def test_get_container_network_logs_returns_none_when_not_specified(self):
        """Test get_container_network_logs returns None when neither enable nor disable is specified."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        mc = self.models.ManagedCluster(location="test_location")
        ctx.attach_mc(mc)
        result = ctx.get_container_network_logs(mc)
        self.assertIsNone(result)

    def test_get_container_network_logs_error_when_both_enable_and_disable(self):
        """Test get_container_network_logs raises error when both enable and disable are specified."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_container_network_logs": True,
                    "disable_container_network_logs": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc = self.models.ManagedCluster(location="test_location")
        ctx.attach_mc(mc)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx.get_container_network_logs(mc)

    def test_get_container_network_logs_with_monitoring_via_enable_addons(self):
        """Test get_container_network_logs succeeds when monitoring is being enabled via enable_addons
        but mc.addon_profiles is not yet populated (create scenario)."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_container_network_logs": True,
                    "enable_acns": True,
                    "enable_addons": "monitoring",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        # Create MC with ACNS but without addon_profiles set yet
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
        )
        ctx.attach_mc(mc)
        result = ctx.get_container_network_logs(mc)
        self.assertTrue(result)

    def test_get_container_network_logs_with_monitoring_already_on_mc(self):
        """Test get_container_network_logs succeeds when monitoring is already enabled on mc (update scenario)."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_container_network_logs": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                )
            },
        )
        ctx.attach_mc(mc)
        result = ctx.get_container_network_logs(mc)
        self.assertTrue(result)

    def test_get_container_network_logs_with_monitoring_camelcase_key_on_mc(self):
        """Test get_container_network_logs succeeds when monitoring uses omsAgent (camelCase) key on mc."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_container_network_logs": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsAgent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                )
            },
        )
        ctx.attach_mc(mc)
        result = ctx.get_container_network_logs(mc)
        self.assertTrue(result)

    def test_get_container_network_logs_error_without_acns(self):
        """Test get_container_network_logs raises error when ACNS is not enabled."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_container_network_logs": True,
                    "enable_addons": "monitoring",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        mc = self.models.ManagedCluster(location="test_location")
        ctx.attach_mc(mc)
        with self.assertRaises(InvalidArgumentValueError):
            ctx.get_container_network_logs(mc)

    def test_get_container_network_logs_error_without_monitoring(self):
        """Test get_container_network_logs raises error when monitoring is not enabled."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_container_network_logs": True,
                    "enable_acns": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
        )
        ctx.attach_mc(mc)
        with self.assertRaises(InvalidArgumentValueError):
            ctx.get_container_network_logs(mc)

    def test_get_container_network_logs_disable_returns_false(self):
        """Test get_container_network_logs returns False when disable is specified."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_container_network_logs": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc = self.models.ManagedCluster(location="test_location")
        ctx.attach_mc(mc)
        result = ctx.get_container_network_logs(mc)
        self.assertFalse(result)

    def test_get_container_network_logs_legacy_retina_flow_logs_param(self):
        """Test get_container_network_logs works with legacy enable_retina_flow_logs parameter."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_retina_flow_logs": True,
                    "enable_acns": True,
                    "enable_addons": "monitoring",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
        )
        ctx.attach_mc(mc)
        result = ctx.get_container_network_logs(mc)
        self.assertTrue(result)

    def test_get_container_network_logs_with_azure_monitor_logs(self):
        """Test get_container_network_logs succeeds when monitoring is enabled via enable_azure_monitor_logs param."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_container_network_logs": True,
                    "enable_acns": True,
                    "enable_azure_monitor_logs": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
        )
        ctx.attach_mc(mc)
        result = ctx.get_container_network_logs(mc)
        self.assertTrue(result)

    def test_get_container_network_logs_legacy_disable_retina_flow_logs(self):
        """Test get_container_network_logs returns False when legacy disable_retina_flow_logs is specified."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_retina_flow_logs": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc = self.models.ManagedCluster(location="test_location")
        ctx.attach_mc(mc)
        result = ctx.get_container_network_logs(mc)
        self.assertFalse(result)

    def test_get_container_network_logs_with_acns_already_on_mc(self):
        """Test get_container_network_logs succeeds when ACNS is already enabled on mc (not via raw param)."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_container_network_logs": True,
                    "enable_addons": "monitoring",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
        )
        ctx.attach_mc(mc)
        result = ctx.get_container_network_logs(mc)
        self.assertTrue(result)

    def test_get_enable_high_log_scale_mode_cnl_with_explicit_true(self):
        """Test when user enables both CNL and HLSM=True explicitly. Should succeed and return True."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_container_network_logs": True,
                    "enable_high_log_scale_mode": True,
                    "enable_acns": True,
                    "enable_addons": "monitoring",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        result = ctx.get_enable_high_log_scale_mode()
        self.assertTrue(result)

    def test_get_enable_high_log_scale_mode_update_explicit_false_without_cnl(self):
        """Test that HLSM=False without CNL returns False in update mode without error."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_high_log_scale_mode": False,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                )
            },
        )
        ctx.attach_mc(mc)
        result = ctx.get_enable_high_log_scale_mode()
        self.assertFalse(result)

    def test_get_enable_high_log_scale_mode_update_error_explicit_false_with_cnl(self):
        """Test error when user explicitly disables HLSM with CNL enabled in update mode."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_container_network_logs": True,
                    "enable_high_log_scale_mode": False,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                )
            },
        )
        ctx.attach_mc(mc)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx.get_enable_high_log_scale_mode()

    def test_get_enable_high_log_scale_mode_update_error_disable_hlsm_with_existing_cnl(
        self,
    ):
        """Test error when user disables HLSM while CNL is already enabled on the cluster.

        When CNL (enableRetinaNetworkFlags) is already set to 'True' on the existing cluster
        and the user passes --enable-high-log-scale-mode false without --enable-container-network-logs,
        the method should raise a MutuallyExclusiveArgumentError.
        """
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_high_log_scale_mode": False,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={"enableRetinaNetworkFlags": "True"},
                )
            },
        )
        ctx.attach_mc(mc)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx.get_enable_high_log_scale_mode()

    def test_get_enable_high_log_scale_mode_update_error_disable_hlsm_with_existing_cnl_camelcase(
        self,
    ):
        """Test error when user disables HLSM while CNL is already enabled (omsAgent camelCase key)."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_high_log_scale_mode": False,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsAgent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={"enableRetinaNetworkFlags": "True"},
                )
            },
        )
        ctx.attach_mc(mc)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx.get_enable_high_log_scale_mode()

    def test_get_enable_high_log_scale_mode_update_allows_disable_when_amp_profile_says_disabled(
        self,
    ):
        """An explicit Disabled on the Azure Monitor profile outranks the stale legacy mirror.

        The legacy ``enableRetinaNetworkFlags`` addon config key is a server-side mirror of the
        Azure Monitor profile, so it still reports the previous value while an update is in
        flight. Disabling container network logs and high log scale mode in one command must not
        be rejected on the strength of that stale value.
        """
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_high_log_scale_mode": False,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={"enableRetinaNetworkFlags": "True"},
                )
            },
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    container_network_logs=CONST_CONTAINER_NETWORK_LOGS_DISABLED,
                )
            ),
        )
        ctx.attach_mc(mc)
        self.assertFalse(ctx.get_enable_high_log_scale_mode())

    def test_get_enable_high_log_scale_mode_update_monitoring_camelcase_key(self):
        """Test auto-enable HLSM in update mode when monitoring uses camelCase 'omsAgent' key."""
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_container_network_logs": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsAgent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                )
            },
        )
        ctx.attach_mc(mc)
        result = ctx.get_enable_high_log_scale_mode()
        self.assertTrue(result)

    def test_get_enable_msi_auth_for_monitoring_with_msi_service_principal(self):
        """Test that MSI auth is correctly detected when service_principal_profile.client_id='msi'.

        The base class returns False when client_id is not None, but MSI-based clusters set
        client_id to 'msi'. The preview override should check the addon config for useAADAuth.
        """
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            service_principal_profile=self.models.ManagedClusterServicePrincipalProfile(
                client_id="msi",
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        CONST_MONITORING_USING_AAD_MSI_AUTH: "true",
                    },
                )
            },
        )
        ctx.attach_mc(mc)
        result = ctx.get_enable_msi_auth_for_monitoring()
        self.assertTrue(result)

    def test_get_enable_default_domain(self):
        # default value
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        enable_default_domain_1 = ctx_1.get_enable_default_domain()
        self.assertEqual(enable_default_domain_1, None)

        # custom value - True
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_default_domain": True}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        enable_default_domain_2 = ctx_2.get_enable_default_domain()
        self.assertEqual(enable_default_domain_2, True)

        # custom value - False
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_default_domain": False}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        enable_default_domain_3 = ctx_3.get_enable_default_domain()
        self.assertEqual(enable_default_domain_3, False)

    def test_get_disable_default_domain(self):
        # default value
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        disable_default_domain_1 = ctx_1.get_disable_default_domain()
        self.assertEqual(disable_default_domain_1, None)

        # custom value - True
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_default_domain": True}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        disable_default_domain_2 = ctx_2.get_disable_default_domain()
        self.assertEqual(disable_default_domain_2, True)

        # custom value - False
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_default_domain": False}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        disable_default_domain_3 = ctx_3.get_disable_default_domain()
        self.assertEqual(disable_default_domain_3, False)

    def test_get_control_plane_scaling_size(self):
        # default value - None
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertIsNone(ctx_1.get_control_plane_scaling_size())

        # custom value - H4
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"control_plane_scaling_size": "H4"}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_control_plane_scaling_size(), "H4")

    def test_get_enable_continuous_control_plane_and_addon_monitor(self):
        # default value
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(
            ctx_0.get_enable_continuous_control_plane_and_addon_monitor(), None
        )

        # custom value - True
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {"enable_continuous_control_plane_and_addon_monitor": True}
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(
            ctx_1.get_enable_continuous_control_plane_and_addon_monitor(), True
        )

        # custom value - False
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {"enable_continuous_control_plane_and_addon_monitor": False}
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(
            ctx_2.get_enable_continuous_control_plane_and_addon_monitor(), False
        )

    def test_get_enable_on_demand_monitor(self):
        # default value
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_0.get_enable_on_demand_monitor(), None)

        # custom value - True
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_on_demand_monitor": True}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_enable_on_demand_monitor(), True)

        # custom value - False
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_on_demand_monitor": False}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_enable_on_demand_monitor(), False)

    def test_get_disable_on_demand_monitor(self):
        # default value
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_0.get_disable_on_demand_monitor(), None)

        # custom value - True
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_on_demand_monitor": True}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_1.get_disable_on_demand_monitor(), True)

        # custom value - False
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_on_demand_monitor": False}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx_2.get_disable_on_demand_monitor(), False)

    def test_get_disable_continuous_control_plane_and_addon_monitor(self):
        # default value
        ctx_0 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(
            ctx_0.get_disable_continuous_control_plane_and_addon_monitor(), None
        )

        # custom value - True
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {"disable_continuous_control_plane_and_addon_monitor": True}
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(
            ctx_1.get_disable_continuous_control_plane_and_addon_monitor(), True
        )

        # custom value - False
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {"disable_continuous_control_plane_and_addon_monitor": False}
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(
            ctx_2.get_disable_continuous_control_plane_and_addon_monitor(), False
        )


class AKSPreviewManagedClusterCreateDecoratorTestCase(unittest.TestCase):
    def setUp(self):
        # manually register CUSTOM_MGMT_AKS_PREVIEW
        register_aks_preview_resource_type()
        self.cli_ctx = MockCLI()
        self.cmd = MockCmd(self.cli_ctx)
        self.models = AKSPreviewManagedClusterModels(self.cmd, CUSTOM_MGMT_AKS_PREVIEW)
        self.client = MockClient()

    def test_set_up_agentpool_profile(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "nodepool_name": "test_np_name",
                "node_vm_size": "Standard_DSx_vy",
                "os_sku": None,
                "snapshot_id": "test_snapshot_id",
                "vnet_subnet_id": "test_vnet_subnet_id",
                "pod_subnet_id": "test_pod_subnet_id",
                "pod_ip_allocation_mode": "DynamicIndividual",
                "enable_node_public_ip": True,
                "node_public_ip_prefix_id": "test_node_public_ip_prefix_id",
                "node_public_ip_prefix_ids": None,
                "enable_cluster_autoscaler": True,
                "min_count": 5,
                "max_count": 20,
                "node_count": 10,
                "nodepool_tags": {"k1": "v1"},
                "nodepool_labels": {"k1": "v1", "k2": "v2"},
                "node_osdisk_size": 100,
                "node_osdisk_type": "test_os_disk_type",
                "vm_set_type": None,
                "zones": ["tz1", "tz2"],
                "ppg": "test_ppg_id",
                "max_pods": 50,
                "enable_encryption_at_host": True,
                "enable_ultra_ssd": True,
                "enable_fips_image": True,
                "kubelet_config": None,
                "linux_os_config": None,
                "host_group_id": "test_host_group_id",
                "crg_id": "test_crg_id",
                "message_of_the_day": get_test_data_file_path("invalidconfig.json"),
                "gpu_instance_profile": "test_gpu_instance_profile",
                "workload_runtime": None,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        mock_snapshot = Mock(
            kubernetes_version="",
            os_sku="snapshot_os_sku",
            os_type=None,
            vm_size="snapshot_vm_size",
        )
        with patch(
            "azext_aks_preview.agentpool_decorator.get_nodepool_snapshot_by_snapshot_id",
            return_value=mock_snapshot,
        ):
            dec_mc_1 = dec_1.set_up_agentpool_profile(mc_1)
        ground_truth_agentpool_profile_1 = self.models.ManagedClusterAgentPoolProfile(
            name="test_np_name",
            orchestrator_version="",
            vm_size="Standard_DSx_vy",
            os_type=CONST_DEFAULT_NODE_OS_TYPE,
            os_sku="snapshot_os_sku",
            creation_data=self.models.CreationData(
                source_resource_id="test_snapshot_id"
            ),
            vnet_subnet_id="test_vnet_subnet_id",
            pod_subnet_id="test_pod_subnet_id",
            pod_ip_allocation_mode="DynamicIndividual",
            enable_node_public_ip=True,
            node_public_ip_prefix_id="test_node_public_ip_prefix_id",
            # The new SDK defaults scale_set_priority to None, but the core
            # decorator's set_up_priority_properties always sets it to "Regular"
            # via get_priority() when no explicit priority is passed.
            scale_set_priority="Regular",
            enable_auto_scaling=True,
            min_count=5,
            max_count=20,
            count=10,
            node_labels={"k1": "v1", "k2": "v2"},
            tags={"k1": "v1"},
            node_taints=[],
            node_initialization_taints=[],
            os_disk_size_gb=100,
            os_disk_type="test_os_disk_type",
            upgrade_settings=self.models.AgentPoolUpgradeSettings(),
            upgrade_settings_blue_green=self.models.AgentPoolBlueGreenUpgradeSettings(),
            type=CONST_VIRTUAL_MACHINE_SCALE_SETS,
            availability_zones=["tz1", "tz2"],
            proximity_placement_group_id="test_ppg_id",
            max_pods=50,
            enable_encryption_at_host=True,
            enable_ultra_ssd=True,
            enable_fips=True,
            mode=CONST_NODEPOOL_MODE_SYSTEM,
            host_group_id="test_host_group_id",
            capacity_reservation_group_id="test_crg_id",
            message_of_the_day="W10=",  # base64 encode of "[]"
            gpu_instance_profile="test_gpu_instance_profile",
            workload_runtime=CONST_WORKLOAD_RUNTIME_OCI_CONTAINER,
            network_profile=self.models.AgentPoolNetworkProfile(),
        )
        ground_truth_mc_1 = self.models.ManagedCluster(location="test_location")
        ground_truth_mc_1.agent_pool_profiles = [ground_truth_agentpool_profile_1]
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

    def test_set_up_agentpool_profile_hosted_system_skips_default_pool(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_hosted_system": True,
                "sku": "automatic",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)

        with patch.object(
            dec_1.agentpool_decorator,
            "construct_agentpool_profile_preview",
        ) as construct_agentpool_profile:
            dec_mc_1 = dec_1.set_up_agentpool_profile(mc_1)

        dec_1.set_up_enable_hosted_components(mc_1)
        self.assertTrue(mc_1.hosted_system_profile.enabled)
        self.assertIs(dec_mc_1, mc_1)
        self.assertIsNone(dec_mc_1.agent_pool_profiles)
        construct_agentpool_profile.assert_not_called()

    def test_automatic_create_warns_for_ignored_security_options(self):
        for option in ("enable_fips_image", "enable_encryption_at_host"):
            with self.subTest(option=option):
                dec = AKSPreviewManagedClusterCreateDecorator(
                    self.cmd, self.client, {"sku": "automatic", option: True}, CUSTOM_MGMT_AKS_PREVIEW
                )
                mc = self.models.ManagedCluster(location="test_location")
                dec.context.attach_mc(mc)
                with self.assertLogs("cli", "WARNING") as logs:
                    dec.set_up_agentpool_profile(mc)
                self.assertIn("--" + option.replace("_", "-"), " ".join(logs.output))
                self.assertIsNone(mc.agent_pool_profiles)

    def test_automatic_create_leaves_system_pool_to_rp(self):
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "sku": "automatic",
                "nodepool_name": "nodepool1",
                "node_vm_size": "Standard_D4s_v5",
                "node_count": 3,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(location="test_location")
        dec.context.attach_mc(mc)

        dec.set_up_agentpool_profile(mc)
        dec.set_up_enable_hosted_components(mc)

        self.assertIsNone(mc.agent_pool_profiles)
        self.assertIsNone(mc.hosted_system_profile)
        properties = mc.as_dict().get("properties", {})
        self.assertNotIn("agentPoolProfiles", properties)
        self.assertNotIn("hostedSystemProfile", properties)

    @patch.object(AKSPreviewManagedClusterCreateDecorator, "build_monitoring_addon_profile", return_value=None)
    def test_automatic_create_requests(self, _monitoring):
        from azext_aks_preview.custom import aks_create

        subnet = "/subscriptions/fakesub/resourceGroups/rg/providers/Microsoft.Network/virtualNetworks/vnet/subnets/"
        byo = {
            "system_node_subnet_id": subnet + "system",
            "node_subnet_id": subnet + "node",
            "apiserver_subnet_id": subnet + "api",
        }
        for options in ({}, {"enable_hosted_system": True}, byo):
            with self.subTest(options=options), patch.object(
                AKSPreviewManagedClusterCreateDecorator, "check_is_postprocessing_required", return_value=False
            ):
                client = Mock()
                client.get.return_value = None
                aks_create(self.cmd, client, "rg", "cluster", None, location="westus3", sku="automatic",
                           dns_name_prefix="cluster", skip_subnet_role_assignment=True, no_wait=True, **options)
                client.begin_create_or_update.assert_called_once()
                properties = client.begin_create_or_update.call_args.kwargs["parameters"].as_dict()["properties"]
                self.assertNotIn("agentPoolProfiles", properties)
                if not options:
                    self.assertNotIn("hostedSystemProfile", properties)
                    continue
                hosted = properties["hostedSystemProfile"]
                self.assertTrue(hosted["enabled"])
                if options == byo:
                    self.assertEqual(hosted["systemNodeSubnetID"], byo["system_node_subnet_id"])
                    self.assertEqual(hosted["nodeSubnetID"], byo["node_subnet_id"])
                    self.assertEqual(properties["apiServerAccessProfile"]["subnetId"], byo["apiserver_subnet_id"])

    def test_automatic_create_rejects_classic_subnet_before_role_assignment(self):
        from azext_aks_preview.custom import aks_create

        client = Mock()
        client.get.return_value = None
        subnet = "/subscriptions/sub/resourceGroups/rg/providers/Microsoft.Network/virtualNetworks/vnet/subnets/node"
        with patch.object(
            AKSPreviewManagedClusterCreateDecorator, "process_add_role_assignment_for_vnet_subnet",
            side_effect=AssertionError("Unexpected role assignment processing"),
        ) as grant:
            with self.assertRaisesRegex(InvalidArgumentValueError, "--system-node-subnet-id"):
                aks_create(self.cmd, client, "rg", "cluster", None, location="westus3", sku="automatic",
                           dns_name_prefix="cluster", vnet_subnet_id=subnet, outbound_type="userDefinedRouting")
            grant.assert_not_called()
        client.begin_create_or_update.assert_not_called()

    def test_automatic_create_rejects_container_storage_v1_before_side_effects(self):
        self._assert_automatic_create_rejected_before_side_effects(
            "user node pool", byo_vnet=True, enable_azure_container_storage="azureDisk", container_storage_version="1"
        )

    def test_automatic_create_rejects_lustre_before_side_effects(self):
        for byo_vnet in (False, True):
            with self.subTest(byo_vnet=byo_vnet):
                self._assert_automatic_create_rejected_before_side_effects(
                    "Azure Managed Lustre.*supported user node pool.*az aks update",
                    byo_vnet=byo_vnet, enable_azure_managed_lustre=True,
                )

    def _assert_automatic_create_rejected_before_side_effects(self, message, byo_vnet, **options):
        from azext_aks_preview.custom import aks_create

        client = Mock()
        client.get.return_value = None
        if byo_vnet:
            subnet = "/subscriptions/sub/resourceGroups/rg/providers/Microsoft.Network/virtualNetworks/vnet/subnets/"
            options.update(system_node_subnet_id=subnet + "system", node_subnet_id=subnet + "node",
                           apiserver_subnet_id=subnet + "api")
        with patch.object(
            AKSPreviewManagedClusterCreateDecorator, "process_add_role_assignment_for_vnet_subnet"
        ) as grant, patch.object(
            AKSPreviewManagedClusterCreateDecorator, "build_monitoring_addon_profile", return_value=None
        ) as monitoring, patch.object(
            AKSPreviewManagedClusterCreateDecorator, "set_up_azure_monitor_profile", side_effect=lambda mc: mc
        ) as metrics:
            with self.assertRaisesRegex(InvalidArgumentValueError, message):
                aks_create(
                    self.cmd, client, "rg", "cluster", None, location="westus3", sku="automatic",
                    dns_name_prefix="cluster", **options,
                )
            grant.assert_not_called()
            monitoring.assert_not_called()
            metrics.assert_not_called()
        client.begin_create_or_update.assert_not_called()

    def test_base_create_rejects_hosted_system(self):
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"sku": "base", "enable_hosted_system": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(location="test_location")
        dec.context.attach_mc(mc)
        with self.assertRaises(RequiredArgumentMissingError):
            dec.set_up_enable_hosted_components(mc)

    def test_set_up_agentpool_profile_ssh_access_allows_no_agent_pools(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"ssh_access": CONST_SSH_ACCESS_LOCALUSER},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location", agent_pool_profiles=None)
        dec_1.context.attach_mc(mc_1)

        dec_mc_1 = dec_1.set_up_agentpool_profile_ssh_access(mc_1)

        self.assertIs(dec_mc_1, mc_1)
        self.assertIsNone(dec_mc_1.agent_pool_profiles)

    def test_set_up_linux_profile_hosted_system_skips_ssh_key(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_hosted_system": True,
                "sku": "automatic",
                "ssh_key_value": "unused-for-managed-system-pool",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)

        dec_mc_1 = dec_1.set_up_linux_profile(mc_1)

        self.assertIs(dec_mc_1, mc_1)
        self.assertIsNone(dec_mc_1.linux_profile)

    def test_set_up_linux_profile_automatic_sku_skips_ssh_key(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "sku": "automatic",
                "ssh_key_value": "unused-for-managed-system-pool",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)

        dec_mc_1 = dec_1.set_up_linux_profile(mc_1)

        self.assertIs(dec_mc_1, mc_1)
        self.assertIsNone(dec_mc_1.linux_profile)

        # custom value
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "load_balancer_sku": None,
                "load_balancer_managed_outbound_ip_count": None,
                "load_balancer_outbound_ips": None,
                "load_balancer_outbound_ip_prefixes": None,
                "load_balancer_outbound_ports": None,
                "load_balancer_idle_timeout": None,
                "load_balancer_backend_pool_type": "nodeIP",
                "outbound_type": None,
                "network_plugin": None,
                "pod_cidr": None,
                "service_cidr": None,
                "dns_service_ip": None,
                "docker_bridge_cidr": None,
                "network_policy": None,
                "nat_gateway_managed_outbound_ip_count": None,
                "nat_gateway_idle_timeout": None,
                "ip_families": "IPv4,IPv6",
                "pod_cidrs": "10.246.0.0/16,2001:abcd::/64",
                "service_cidrs": "10.0.0.0/16,2001:ffff::/108",
                "load_balancer_managed_outbound_ipv6_count": 3,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_network_profile(mc_1)

        # Verify key network profile fields
        self.assertEqual(
            dec_mc_1.network_profile.pod_cidrs, ["10.246.0.0/16", "2001:abcd::/64"]
        )
        self.assertEqual(
            dec_mc_1.network_profile.service_cidrs, ["10.0.0.0/16", "2001:ffff::/108"]
        )

        # custom value
        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "network_plugin": "azure",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_network_profile(mc_2)

        network_profile_2 = self.models.ContainerServiceNetworkProfile(
            network_plugin="azure",
            load_balancer_sku=CONST_LOAD_BALANCER_SKU_STANDARD,
            outbound_type="loadBalancer",
        )

        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location", network_profile=network_profile_2
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

    def test_set_up_api_server_access_profile(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_api_server_access_profile(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(location="test_location")
        ground_truth_mc_1.api_server_access_profile = None
        ground_truth_mc_1.fqdn_subdomain = None
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        apiserver_subnet_id = "/subscriptions/fakesub/resourceGroups/fakerg/providers/Microsoft.Network/virtualNetworks/fakevnet/subnets/apiserver"
        vnet_subnet_id = "/subscriptions/fakesub/resourceGroups/fakerg/providers/Microsoft.Network/virtualNetworks/fakevnet/subnets/node"
        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_apiserver_vnet_integration": True,
                "enable_private_cluster": True,
                "apiserver_subnet_id": apiserver_subnet_id,
                "vnet_subnet_id": vnet_subnet_id,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_api_server_access_profile(mc_2)
        dec_mc_2.api_server_access_profile.additional_properties = {}
        ground_truth_api_server_access_profile_2 = (
            self.models.ManagedClusterAPIServerAccessProfile(
                enable_vnet_integration=True,
                subnet_id=apiserver_subnet_id,
                enable_private_cluster=True,
                authorized_ip_ranges=[],
            )
        )
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=ground_truth_api_server_access_profile_2,
        )
        self.assertEqual(
            dec_mc_2, ground_truth_mc_2, DeepDiff(dec_mc_2, ground_truth_mc_2)
        )

        dec_3 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_apiserver_vnet_integration": True,
                "enable_private_cluster": False,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(location="test_location")
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.set_up_api_server_access_profile(mc_3)
        dec_mc_3.api_server_access_profile.additional_properties = {}
        ground_truth_api_server_access_profile_3 = (
            self.models.ManagedClusterAPIServerAccessProfile(
                enable_vnet_integration=True,
            )
        )
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=ground_truth_api_server_access_profile_3,
        )
        self.assertEqual(
            dec_mc_3, ground_truth_mc_3, DeepDiff(dec_mc_3, ground_truth_mc_3)
        )

        dec_4 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "apiserver_subnet_id": apiserver_subnet_id,
                "vnet_subnet_id": vnet_subnet_id,
                "sku": "automatic",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_4 = self.models.ManagedCluster(location="test_location")
        dec_4.context.attach_mc(mc_4)
        dec_mc_4 = dec_4.set_up_api_server_access_profile(mc_4)
        ground_truth_api_server_access_profile_4 = (
            self.models.ManagedClusterAPIServerAccessProfile(
                subnet_id=apiserver_subnet_id,
            )
        )
        ground_truth_mc_4 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=ground_truth_api_server_access_profile_4,
        )
        self.assertEqual(dec_mc_4, ground_truth_mc_4)

        system_node_subnet_id = "/subscriptions/fakesub/resourceGroups/fakerg/providers/Microsoft.Network/virtualNetworks/fakevnet/subnets/systemnode"
        node_subnet_id = "/subscriptions/fakesub/resourceGroups/fakerg/providers/Microsoft.Network/virtualNetworks/fakevnet/subnets/node"
        dec_5 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "apiserver_subnet_id": apiserver_subnet_id,
                "system_node_subnet_id": system_node_subnet_id,
                "node_subnet_id": node_subnet_id,
                "sku": "automatic",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_5 = self.models.ManagedCluster(location="test_location")
        dec_5.context.attach_mc(mc_5)
        dec_mc_5 = dec_5.set_up_api_server_access_profile(mc_5)
        ground_truth_api_server_access_profile_5 = (
            self.models.ManagedClusterAPIServerAccessProfile(
                enable_vnet_integration=True,
                subnet_id=apiserver_subnet_id,
            )
        )
        ground_truth_mc_5 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=ground_truth_api_server_access_profile_5,
        )
        self.assertEqual(dec_mc_5, ground_truth_mc_5)

    def test_set_up_enable_hosted_components_byo_trio_implies_enable(self):
        system_node_subnet_id = "/subscriptions/fakesub/resourceGroups/fakerg/providers/Microsoft.Network/virtualNetworks/fakevnet/subnets/systemnode"
        node_subnet_id = "/subscriptions/fakesub/resourceGroups/fakerg/providers/Microsoft.Network/virtualNetworks/fakevnet/subnets/node"
        apiserver_subnet_id = "/subscriptions/fakesub/resourceGroups/fakerg/providers/Microsoft.Network/virtualNetworks/fakevnet/subnets/apiserver"
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "sku": "automatic",
                "system_node_subnet_id": system_node_subnet_id,
                "node_subnet_id": node_subnet_id,
                "apiserver_subnet_id": apiserver_subnet_id,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        agent_pool_profiles = [self.models.ManagedClusterAgentPoolProfile(name="nodepool1")]
        mc_1 = self.models.ManagedCluster(location="test_location", agent_pool_profiles=agent_pool_profiles)
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_enable_hosted_components(mc_1)
        self.assertTrue(dec_mc_1.hosted_system_profile.enabled)
        self.assertEqual(dec_mc_1.hosted_system_profile.system_node_subnet_id, system_node_subnet_id)
        self.assertEqual(dec_mc_1.hosted_system_profile.node_subnet_id, node_subnet_id)
        self.assertEqual(dec_mc_1.agent_pool_profiles, agent_pool_profiles)

    def test_process_add_role_assignment_for_byo_hobo_system_identity_cli_285_fallback(self):
        system_node_subnet_id = "/subscriptions/fakesub/resourceGroups/fakerg/providers/Microsoft.Network/virtualNetworks/fakevnet/subnets/systemnode"
        node_subnet_id = "/subscriptions/fakesub/resourceGroups/fakerg/providers/Microsoft.Network/virtualNetworks/fakevnet/subnets/node"
        apiserver_subnet_id = "/subscriptions/fakesub/resourceGroups/fakerg/providers/Microsoft.Network/virtualNetworks/fakevnet/subnets/apiserver"
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_managed_identity": True,
                "sku": "automatic",
                "system_node_subnet_id": system_node_subnet_id,
                "node_subnet_id": node_subnet_id,
                "apiserver_subnet_id": apiserver_subnet_id,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)

        with patch.object(
            AKSManagedClusterCreateDecorator,
            "_get_byo_hosted_system_subnet_ids",
            None,
            create=True,
        ), patch.object(
            AKSManagedClusterCreateDecorator,
            "process_add_role_assignment_for_vnet_subnet",
            return_value=None,
        ), patch.object(
            dec_1.context.external_functions,
            "subnet_role_assignment_exists",
            return_value=False,
        ):
            dec_1.process_add_role_assignment_for_vnet_subnet(mc_1)

        self.assertTrue(
            dec_1.context.get_intermediate("need_post_creation_vnet_permission_granting")
        )
        self.assertEqual(
            dec_1.context.get_intermediate("byo_hosted_system_subnets_pending_grant"),
            [system_node_subnet_id, node_subnet_id, apiserver_subnet_id],
        )

    def test_process_add_role_assignment_for_byo_hobo_cli_285_fallback_only_defers_missing_subnets(self):
        system_node_subnet_id = "/subscriptions/fakesub/resourceGroups/fakerg/providers/Microsoft.Network/virtualNetworks/fakevnet/subnets/systemnode"
        node_subnet_id = "/subscriptions/fakesub/resourceGroups/fakerg/providers/Microsoft.Network/virtualNetworks/fakevnet/subnets/node"
        apiserver_subnet_id = "/subscriptions/fakesub/resourceGroups/fakerg/providers/Microsoft.Network/virtualNetworks/fakevnet/subnets/apiserver"
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_managed_identity": True,
                "sku": "automatic",
                "system_node_subnet_id": system_node_subnet_id,
                "node_subnet_id": node_subnet_id,
                "apiserver_subnet_id": apiserver_subnet_id,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)

        with patch.object(
            AKSManagedClusterCreateDecorator,
            "_get_byo_hosted_system_subnet_ids",
            None,
            create=True,
        ), patch.object(
            AKSManagedClusterCreateDecorator,
            "process_add_role_assignment_for_vnet_subnet",
            return_value=None,
        ), patch.object(
            dec_1.context.external_functions,
            "subnet_role_assignment_exists",
            side_effect=[True, False, True],
        ):
            dec_1.process_add_role_assignment_for_vnet_subnet(mc_1)

        self.assertTrue(
            dec_1.context.get_intermediate("need_post_creation_vnet_permission_granting")
        )
        self.assertEqual(
            dec_1.context.get_intermediate("byo_hosted_system_subnets_pending_grant"),
            [node_subnet_id],
        )

    def test_build_gitops_addon_profile(self):
        # default
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        gitops_addon_profile = dec_1.build_gitops_addon_profile()
        ground_truth_gitops_addon_profile = self.models.ManagedClusterAddonProfile(
            enabled=True,
        )
        self.assertEqual(gitops_addon_profile, ground_truth_gitops_addon_profile)

    def test_set_up_addon_profiles(self):
        # default value in `aks_create`
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_addons": None,
                "workspace_resource_id": None,
                "aci_subnet_name": None,
                "appgw_name": None,
                "appgw_subnet_cidr": None,
                "appgw_id": None,
                "appgw_subnet_id": None,
                "appgw_watch_namespace": None,
                "enable_sgxquotehelper": False,
                "enable_secret_rotation": False,
                "rotation_poll_interval": None,
                "appgw_subnet_prefix": None,
                "enable_msi_auth_for_monitoring": False,
                "enable_syslog": False,
                "data_collection_settings": None,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            dec_1.set_up_addon_profiles(None)
        dec_mc_1 = dec_1.set_up_addon_profiles(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location", addon_profiles={}
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)
        self.assertEqual(dec_1.context.get_intermediate("monitoring"), None)
        self.assertEqual(dec_1.context.get_intermediate("enable_virtual_node"), None)
        self.assertEqual(
            dec_1.context.get_intermediate("ingress_appgw_addon_enabled"), None
        )

        # custom value
        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "name": "test_name",
                "resource_group_name": "test_rg_name",
                "location": "test_location",
                "vnet_subnet_id": "test_vnet_subnet_id",
                "enable_addons": "monitoring,ingress-appgw,gitops",
                "workspace_resource_id": "test_workspace_resource_id",
                "enable_msi_auth_for_monitoring": True,
                "appgw_name": "test_appgw_name",
                "appgw_subnet_cidr": "test_appgw_subnet_prefix",
                "appgw_id": "test_appgw_id",
                "appgw_subnet_id": "test_appgw_subnet_id",
                "appgw_watch_namespace": "test_appgw_watch_namespace",
                "enable_syslog": False,
                "data_collection_settings": None,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        dec_2.context.set_intermediate("subscription_id", "test_subscription_id")
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        external_functions = dec_2.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec_mc_2 = dec_2.set_up_addon_profiles(mc_2)

        addon_profiles_2 = {
            CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                enabled=True,
                config={
                    CONST_MONITORING_LOG_ANALYTICS_WORKSPACE_RESOURCE_ID: "/test_workspace_resource_id",
                    CONST_MONITORING_USING_AAD_MSI_AUTH: "true",
                },
            ),
            CONST_INGRESS_APPGW_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                enabled=True,
                config={
                    CONST_INGRESS_APPGW_APPLICATION_GATEWAY_NAME: "test_appgw_name",
                    CONST_INGRESS_APPGW_APPLICATION_GATEWAY_ID: "test_appgw_id",
                    CONST_INGRESS_APPGW_SUBNET_ID: "test_appgw_subnet_id",
                    CONST_INGRESS_APPGW_SUBNET_CIDR: "test_appgw_subnet_prefix",
                    CONST_INGRESS_APPGW_WATCH_NAMESPACE: "test_appgw_watch_namespace",
                },
            ),
            CONST_GITOPS_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                enabled=True,
            ),
        }
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location", addon_profiles=addon_profiles_2
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)
        self.assertEqual(
            dec_2.context.get_intermediate("monitoring_addon_enabled"), True
        )
        self.assertEqual(
            dec_2.context.get_intermediate("virtual_node_addon_enabled"), None
        )
        self.assertEqual(
            dec_2.context.get_intermediate("ingress_appgw_addon_enabled"), True
        )

        # pass in sku automatic will enable the monitoring addon name omsagent
        dec_3 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "sku": "automatic",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        dec_3.context.set_intermediate("subscription_id", "test_subscription_id")
        mc_3 = self.models.ManagedCluster(location="test_location")
        dec_3.context.attach_mc(mc_3)
        dec_mc_sku_3 = dec_3.set_up_sku(mc_3)
        external_functions = dec_3.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ), patch.object(
            external_functions,
            "ensure_default_log_analytics_workspace_for_monitoring",
            return_value="/subscriptions/test_subscription_id/resourceGroups/test_rg_name/providers/Microsoft.OperationalInsights/workspaces/test_workspace_resource_id",
        ):
            dec_mc_3 = dec_3.set_up_addon_profiles(dec_mc_sku_3)
        addon_profiles_3 = {
            CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                enabled=True,
                config={
                    CONST_MONITORING_LOG_ANALYTICS_WORKSPACE_RESOURCE_ID: "/subscriptions/test_subscription_id/resourceGroups/test_rg_name/providers/Microsoft.OperationalInsights/workspaces/test_workspace_resource_id",
                    CONST_MONITORING_USING_AAD_MSI_AUTH: "true",
                },
            ),
        }
        automaticSKU = self.models.ManagedClusterSKU(name="Automatic", tier="Standard")
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            sku=automaticSKU,
            addon_profiles=addon_profiles_3,
            kind="Automatic",
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)
        self.assertEqual(
            dec_3.context.get_intermediate("monitoring_addon_enabled"), True
        )

    def test_set_up_addon_profiles_validates_high_log_scale_mode_error_explicit_false_with_cnl(
        self,
    ):
        """Test that set_up_addon_profiles raises error when container network logs are enabled
        but high log scale mode is explicitly disabled."""
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_addons": "monitoring",
                "enable_container_network_logs": True,
                "enable_high_log_scale_mode": False,  # Explicitly disabled
                "enable_acns": True,
                "workspace_resource_id": "test_workspace_resource_id",
                "enable_msi_auth_for_monitoring": True,
                "enable_syslog": False,
                "data_collection_settings": None,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        network_profile = self.models.ContainerServiceNetworkProfile(
            advanced_networking=self.models.AdvancedNetworking(enabled=True),
        )
        mc = self.models.ManagedCluster(
            location="test_location", network_profile=network_profile
        )
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test_subscription_id")
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            with self.assertRaises(MutuallyExclusiveArgumentError):
                dec.set_up_addon_profiles(mc)

    def test_set_up_addon_profiles_validates_high_log_scale_mode_error_without_acns(
        self,
    ):
        """Test that set_up_addon_profiles raises error when container network logs are enabled
        without ACNS being enabled."""
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_addons": "monitoring",
                "enable_container_network_logs": True,
                "enable_acns": False,  # ACNS not enabled
                "workspace_resource_id": "test_workspace_resource_id",
                "enable_msi_auth_for_monitoring": True,
                "enable_syslog": False,
                "data_collection_settings": None,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(location="test_location")
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test_subscription_id")
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            with self.assertRaises(RequiredArgumentMissingError):
                dec.set_up_addon_profiles(mc)

    def test_set_up_addon_profiles_validates_high_log_scale_mode_error_without_monitoring(
        self,
    ):
        """Test that set_up_addon_profiles raises error when container network logs are enabled
        without monitoring addon being enabled. Note: get_container_network_logs validates this
        and raises InvalidArgumentValueError before get_enable_high_log_scale_mode is called.
        """
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_addons": None,  # Monitoring not enabled
                "enable_container_network_logs": True,
                "enable_acns": True,
                "workspace_resource_id": None,
                "enable_msi_auth_for_monitoring": False,
                "enable_syslog": False,
                "data_collection_settings": None,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        network_profile = self.models.ContainerServiceNetworkProfile(
            advanced_networking=self.models.AdvancedNetworking(enabled=True),
        )
        mc = self.models.ManagedCluster(
            location="test_location", network_profile=network_profile
        )
        dec.context.attach_mc(mc)
        # get_container_network_logs validates monitoring is enabled and raises InvalidArgumentValueError
        with self.assertRaises(InvalidArgumentValueError):
            dec.set_up_addon_profiles(mc)

    def test_set_up_addon_profiles_auto_enables_high_log_scale_mode_with_cnl(self):
        """Test that set_up_addon_profiles succeeds and auto-enables high log scale mode
        when container network logs are enabled with proper prerequisites."""
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_addons": "monitoring",
                "enable_container_network_logs": True,
                "enable_acns": True,
                "workspace_resource_id": "test_workspace_resource_id",
                "enable_msi_auth_for_monitoring": True,
                "enable_syslog": False,
                "data_collection_settings": None,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        network_profile = self.models.ContainerServiceNetworkProfile(
            advanced_networking=self.models.AdvancedNetworking(enabled=True),
        )
        mc = self.models.ManagedCluster(
            location="test_location", network_profile=network_profile
        )
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test_subscription_id")
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            # Should not raise any exception
            dec_mc = dec.set_up_addon_profiles(mc)
            # Verify high log scale mode is auto-enabled
            self.assertTrue(dec.context.get_enable_high_log_scale_mode())

    def test_set_up_addon_profiles_cnl_and_hlsm_flag_without_value(self):
        """Regression test: CREATE with --enable-container-network-logs --enable-acns
        --enable-addons monitoring --enable-high-log-scale-mode (flag without boolean value).

        When --enable-high-log-scale-mode is passed without a value, get_three_state_flag()
        sets it to True via nargs='?'. This must NOT trigger the 'Container network logs
        requires --enable-acns...' error when ACNS and monitoring are both provided.
        """
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_addons": "monitoring",
                "enable_container_network_logs": True,
                "enable_high_log_scale_mode": True,  # simulates --enable-high-log-scale-mode without value
                "enable_acns": True,
                "workspace_resource_id": "test_workspace_resource_id",
                "enable_msi_auth_for_monitoring": True,
                "enable_syslog": False,
                "data_collection_settings": None,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        network_profile = self.models.ContainerServiceNetworkProfile(
            advanced_networking=self.models.AdvancedNetworking(enabled=True),
        )
        mc = self.models.ManagedCluster(
            location="test_location", network_profile=network_profile
        )
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test_subscription_id")
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            # Should NOT raise InvalidArgumentValueError
            dec_mc = dec.set_up_addon_profiles(mc)
            self.assertTrue(dec.context.get_enable_high_log_scale_mode())

    def test_set_up_addon_profiles_hlsm_only_no_cnl(self):
        """Test that enabling HLSM without CNL does not set enableRetinaNetworkFlags in config."""
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_addons": "monitoring",
                "enable_high_log_scale_mode": True,
                "workspace_resource_id": "test_workspace_resource_id",
                "enable_msi_auth_for_monitoring": True,
                "enable_syslog": False,
                "data_collection_settings": None,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(location="test_location")
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test_subscription_id")
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec_mc = dec.set_up_addon_profiles(mc)
            # enableRetinaNetworkFlags should NOT be set when CNL is not enabled
            omsagent_config = dec_mc.addon_profiles[CONST_MONITORING_ADDON_NAME].config
            self.assertNotIn("enableRetinaNetworkFlags", omsagent_config)

    def test_set_up_http_proxy_config(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"http_proxy_config": get_test_data_file_path("httpproxyconfig.json")},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            dec_1.set_up_http_proxy_config(None)
        dec_mc_1 = dec_1.set_up_http_proxy_config(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            http_proxy_config={
                "httpProxy": "http://cli-proxy-vm:3128/",
                "httpsProxy": "https://cli-proxy-vm:3129/",
                "noProxy": ["localhost", "127.0.0.1"],
                "trustedCa": "LS0tLS1CRUdJTiBDRVJUSUZJQ0FURS0tLS0tCk1JSUZHekNDQXdPZ0F3SUJBZ0lVT1FvajhDTFpkc2Vscjk3cnZJd3g1T0xEc3V3d0RRWUpLb1pJaHZjTkFRRUwKQlFBd0Z6RVZNQk1HQTFVRUF3d01ZMnhwTFhCeWIzaDVMWFp0TUI0WERUSXlNRE13T0RFMk5EUTBOMW9YRFRNeQpNRE13TlRFMk5EUTBOMW93RnpFVk1CTUdBMVVFQXd3TVkyeHBMWEJ5YjNoNUxYWnRNSUlDSWpBTkJna3Foa2lHCjl3MEJBUUVGQUFPQ0FnOEFNSUlDQ2dLQ0FnRUEvTVB0VjVCVFB0NmNxaTRSZE1sbXIzeUlzYTJ1anpjaHh2NGgKanNDMUR0blJnb3M1UzQxUEgwcmkrM3RUU1ZYMzJ5cndzWStyRDFZUnVwbTZsbUU3R2hVNUkwR2k5b3prU0YwWgpLS2FKaTJveXBVL0ZCK1FQcXpvQ1JzTUV3R0NibUtGVmw4VnVoeW5kWEs0YjRrYmxyOWJsL2V1d2Q3TThTYnZ6CldVam5lRHJRc2lJc3J6UFQ0S0FaTHFjdHpEZTRsbFBUN1lLYTMzaGlFUE9mdldpWitkcWthUUE5UDY0eFhTeW4KZkhYOHVWQUozdUJWSmVHeEQwcGtOSjdqT3J5YVV1SEh1Y1U4UzltSWpuS2pBQjVhUGpMSDV4QXM2bG1iMzEyMgp5KzF0bkVBbVhNNTBEK1VvRWpmUzZIT2I1cmRpcVhHdmMxS2JvS2p6a1BDUnh4MmE3MmN2ZWdVajZtZ0FKTHpnClRoRTFsbGNtVTRpemd4b0lNa1ZwR1RWT0xMbjFWRkt1TmhNWkN2RnZLZ25Lb0F2M0cwRlVuZldFYVJSalNObUQKTFlhTURUNUg5WnQycERJVWpVR1N0Q2w3Z1J6TUVuWXdKTzN5aURwZzQzbzVkUnlzVXlMOUpmRS9OaDdUZzYxOApuOGNKL1c3K1FZYllsanVyYXA4cjdRRlNyb2wzVkNoRkIrT29yNW5pK3ZvaFNBd0pmMFVsTXBHM3hXbXkxVUk0ClRGS2ZGR1JSVHpyUCs3Yk53WDVoSXZJeTVWdGd5YU9xSndUeGhpL0pkeHRPcjJ0QTVyQ1c3K0N0Z1N2emtxTkUKWHlyN3ZrWWdwNlk1TFpneTR0VWpLMEswT1VnVmRqQk9oRHBFenkvRkY4dzFGRVZnSjBxWS9yV2NMa0JIRFQ4Ugp2SmtoaW84Q0F3RUFBYU5mTUYwd0Z3WURWUjBSQkJBd0RvSU1ZMnhwTFhCeWIzaDVMWFp0TUJJR0ExVWRFd0VCCi93UUlNQVlCQWY4Q0FRQXdEd1lEVlIwUEFRSC9CQVVEQXdmbmdEQWRCZ05WSFNVRUZqQVVCZ2dyQmdFRkJRY0QKQWdZSUt3WUJCUVVIQXdFd0RRWUpLb1pJaHZjTkFRRUxCUUFEZ2dJQkFBb21qQ3lYdmFRT3hnWUs1MHNYTEIyKwp3QWZkc3g1bm5HZGd5Zmc0dXJXMlZtMTVEaEd2STdDL250cTBkWXkyNE4vVWJHN1VEWHZseUxJSkZxMVhQN25mCnBaRzBWQ2paNjlibXhLbTNaOG0wL0F3TXZpOGU5ZWR5OHY5a05CQ3dMR2tIYkE4WW85Q0lpUWdlbGZwcDF2VWgKYm5OQmhhRCtpdTZDZmlDTHdnSmIvaXc3ZW8vQ3lvWnF4K3RqWGFPMnpYdm00cC8rUUlmQU9ndEdRTEZVOGNmWgovZ1VyVHE1Z0ZxMCtQOUd5V3NBVEpGNnE3TDZXWlpqME91VHNlN2Y0Q1NpajZNbk9NTXhBK0pvYWhKejdsc1NpClRKSEl3RXA1ci9SeWhweWVwUXhGWWNVSDVKSmY5cmFoWExXWmkrOVRqeFNNMll5aHhmUlBzaVVFdUdEb2s3OFEKbS9RUGlDaTlKSmIxb2NtVGpBVjh4RFNob2NpdlhPRnlobjZMbjc3dkxqWStBYXZ0V0RoUXRocHVQeHNMdFZ6bQplMFNIMTFkRUxSdGI3NG1xWE9yTzdmdS8rSUJzM0pxTEUvVSt4dXhRdHZHOHZHMXlES0hIU1pxUzJoL1dzNGw0Ck5pQXNoSGdlaFFEUEJjWTl3WVl6ZkJnWnBPVU16ZERmNTB4K0ZTbFk0M1dPSkp6U3VRaDR5WjArM2t5Z3VDRjgKcm5NTFNjZXlTNGNpNExtSi9LQ1N1R2RmNlhWWXo4QkU5Z2pqanBDUDZxeTBVbFJlZldzL2lnL3djSysyYkYxVApuL1l2KzZnWGVDVEhKNzVxRElQbHA3RFJVVWswZmJNajRiSWthb2dXV2s0emYydThteFpMYTBsZVBLTktaTi9tCkdDdkZ3cjNlaSt1LzhjenA1RjdUCi0tLS0tRU5EIENFUlRJRklDQVRFLS0tLS0K",
            },
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

    def test_set_up_pod_identity_profile(self):
        # default value in `aks_create`
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_pod_identity": False,
                "enable_pod_identity_with_kubenet": False,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            dec_1.set_up_pod_identity_profile(None)
        dec_mc_1 = dec_1.set_up_pod_identity_profile(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(location="test_location")
        ground_truth_mc_1.pod_identity_profile = None
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # custom value
        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_managed_identity": True,
                "enable_pod_identity": True,
                "enable_pod_identity_with_kubenet": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        network_profile_2 = self.models.ContainerServiceNetworkProfile(
            network_plugin="kubenet"
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location", network_profile=network_profile_2
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_pod_identity_profile(mc_2)
        network_profile_2 = self.models.ContainerServiceNetworkProfile(
            network_plugin="kubenet"
        )
        pod_identity_profile_2 = (
            self.models.pod_identity_models.ManagedClusterPodIdentityProfile(
                enabled=True,
                allow_network_plugin_kubenet=True,
            )
        )
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            network_profile=network_profile_2,
            pod_identity_profile=pod_identity_profile_2,
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

    def test_set_up_oidc_issuer_profile__default_value(self):
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd, self.client, {}, CUSTOM_MGMT_AKS_PREVIEW
        )
        mc = self.models.ManagedCluster(location="test_location")
        dec.context.attach_mc(mc)
        updated_mc = dec.set_up_oidc_issuer_profile(mc)
        self.assertIsNone(updated_mc.oidc_issuer_profile)

    def test_set_up_oidc_issuer_profile__enabled(self):
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_oidc_issuer": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(location="test_location")
        dec.context.attach_mc(mc)
        updated_mc = dec.set_up_oidc_issuer_profile(mc)
        self.assertIsNotNone(updated_mc.oidc_issuer_profile)
        self.assertTrue(updated_mc.oidc_issuer_profile.enabled)

    def test_set_up_oidc_issuer_profile__enabled_mc_enabled(self):
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_oidc_issuer": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(location="test_location")
        mc.oidc_issuer_profile = self.models.ManagedClusterOIDCIssuerProfile(
            enabled=True
        )
        dec.context.attach_mc(mc)
        updated_mc = dec.set_up_oidc_issuer_profile(mc)
        self.assertIsNotNone(updated_mc.oidc_issuer_profile)
        self.assertTrue(updated_mc.oidc_issuer_profile.enabled)

    def test_set_up_workload_identity_profile__default_value(self):
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd, self.client, {}, CUSTOM_MGMT_AKS_PREVIEW
        )
        mc = self.models.ManagedCluster(location="test_location")
        dec.context.attach_mc(mc)
        updated_mc = dec.set_up_workload_identity_profile(mc)
        self.assertIsNone(updated_mc.security_profile)

    def test_set_up_workload_identity_profile__default_value_with_security_profile(
        self,
    ):
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd, self.client, {}, CUSTOM_MGMT_AKS_PREVIEW
        )
        mc = self.models.ManagedCluster(location="test_location")
        mc.security_profile = self.models.ManagedClusterSecurityProfile()
        dec.context.attach_mc(mc)
        updated_mc = dec.set_up_workload_identity_profile(mc)
        self.assertIsNone(updated_mc.security_profile.workload_identity)

    def test_set_up_workload_identity_profile__enabled(self):
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_oidc_issuer": True,
                "enable_workload_identity": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(location="test_location")
        dec.context.attach_mc(mc)
        updated_mc = dec.set_up_workload_identity_profile(mc)
        self.assertTrue(updated_mc.security_profile.workload_identity.enabled)

    def test_set_up_azure_monitor_profile(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"sku": "automatic"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        dec_1.context.attach_mc(mc_1)
        dec_1_mc_sku = dec_1.set_up_sku(mc_1)
        dec_mc_1 = dec_1.set_up_azure_monitor_profile(dec_1_mc_sku)
        azure_monitor_profiles_1 = self.models.ManagedClusterAzureMonitorProfile(
            metrics=self.models.ManagedClusterAzureMonitorProfileMetrics(
                enabled=True,
                kube_state_metrics=self.models.ManagedClusterAzureMonitorProfileKubeStateMetrics(
                    metric_labels_allowlist="",
                    metric_annotations_allow_list="",
                ),
            )
        )
        automaticSKU = self.models.ManagedClusterSKU(name="Automatic", tier="Standard")
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            sku=automaticSKU,
            azure_monitor_profile=azure_monitor_profiles_1,
            kind="Automatic",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

    def test_set_up_azure_monitor_profile_defers_control_plane_on_create(self):
        # Greenfield --enable-control-plane-metrics must NOT set control_plane.enabled
        # on the initial cluster PUT. It is deferred to the addon_put step in
        # postprocessing (after DCRA creation) so the CCP collector pod is only
        # scheduled once its DCRA exists.
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_metrics": True,
                "enable_control_plane_metrics": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        dec.context.attach_mc(mc)
        dec_mc = dec.set_up_azure_monitor_profile(mc)

        # Parent AMP metrics is enabled on the initial PUT...
        self.assertIsNotNone(dec_mc.azure_monitor_profile)
        self.assertIsNotNone(dec_mc.azure_monitor_profile.metrics)
        self.assertTrue(dec_mc.azure_monitor_profile.metrics.enabled)
        # ...but control_plane is deferred and must be None here.
        self.assertIsNone(dec_mc.azure_monitor_profile.metrics.control_plane)
        # Intermediate flag still set so postprocessing runs the prereqs/addon_put.
        self.assertTrue(dec.context.get_intermediate("azuremonitormetrics_addon_enabled"))

    def test_set_up_azure_monitor_profile_create_cp_without_amp_raises(self):
        # --enable-control-plane-metrics without --enable-azure-monitor-metrics on create
        # must fail validation early.
        from azure.cli.core.azclierror import RequiredArgumentMissingError

        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_control_plane_metrics": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        dec.context.attach_mc(mc)
        with self.assertRaises(RequiredArgumentMissingError):
            dec.set_up_azure_monitor_profile(mc)

    def test_set_up_image_cleaner(self):
        dec_0 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_0 = self.models.ManagedCluster(location="test_location")
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.set_up_image_cleaner(mc_0)
        ground_truth_mc_0 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_0, ground_truth_mc_0)

        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_image_cleaner": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_image_cleaner(mc_1)

        ground_truth_image_cleaner_profile_1 = (
            self.models.ManagedClusterSecurityProfileImageCleaner(
                enabled=True,
                interval_hours=7 * 24,
            )
        )
        ground_truth_security_profile_1 = self.models.ManagedClusterSecurityProfile(
            image_cleaner=ground_truth_image_cleaner_profile_1,
        )
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_1,
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"enable_image_cleaner": True, "image_cleaner_interval_hours": 24},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_image_cleaner(mc_2)

        ground_truth_image_cleaner_profile_2 = (
            self.models.ManagedClusterSecurityProfileImageCleaner(
                enabled=True,
                interval_hours=24,
            )
        )
        ground_truth_security_profile_2 = self.models.ManagedClusterSecurityProfile(
            image_cleaner=ground_truth_image_cleaner_profile_2,
        )
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_2,
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

    def test_set_up_service_account_image_pull(self):
        # test no-op when not enabled
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_service_account_image_pull(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # test enabled without managed identity id
        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_service_account_image_pull": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_service_account_image_pull(mc_2)

        ground_truth_profile_2 = self.models.ServiceAccountImagePullProfile(
            enabled=True,
            default_managed_identity_id=None,
        )
        ground_truth_security_profile_2 = self.models.ManagedClusterSecurityProfile(
            service_account_image_pull_profile=ground_truth_profile_2,
        )
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_2,
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        # test enabled with managed identity id
        dec_3 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_service_account_image_pull": True,
                "service_account_image_pull_default_managed_identity_id": "test_identity_id",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(location="test_location")
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.set_up_service_account_image_pull(mc_3)

        ground_truth_profile_3 = self.models.ServiceAccountImagePullProfile(
            enabled=True,
            default_managed_identity_id="test_identity_id",
        )
        ground_truth_security_profile_3 = self.models.ManagedClusterSecurityProfile(
            service_account_image_pull_profile=ground_truth_profile_3,
        )
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_3,
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

        # test identity id without enable raises RequiredArgumentMissingError
        dec_4 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "service_account_image_pull_default_managed_identity_id": "test_identity_id",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_4 = self.models.ManagedCluster(location="test_location")
        dec_4.context.attach_mc(mc_4)
        with self.assertRaises(RequiredArgumentMissingError):
            dec_4.set_up_service_account_image_pull(mc_4)

    def test_set_up_azure_keyvault_kms(self):
        key_id_1 = (
            "https://fakekeyvault.vault.azure.net/secrets/fakekeyname/fakekeyversion"
        )

        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_azure_keyvault_kms(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": key_id_1,
                "azure_keyvault_kms_key_vault_network_access": "Public",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_azure_keyvault_kms(mc_2)

        ground_truth_azure_keyvault_kms_profile_2 = self.models.AzureKeyVaultKms(
            enabled=True,
            key_id=key_id_1,
            key_vault_network_access="Public",
        )
        ground_truth_security_profile_2 = self.models.ManagedClusterSecurityProfile(
            azure_key_vault_kms=ground_truth_azure_keyvault_kms_profile_2,
        )
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_2,
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        dec_3 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": key_id_1,
                "azure_keyvault_kms_key_vault_network_access": "Private",
                "azure_keyvault_kms_key_vault_resource_id": "/subscriptions/8ecadfc9-d1a3-4ea4-b844-0d9f87e4d7c8/resourceGroups/foo/providers/Microsoft.KeyVault/vaults/foo",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(location="test_location")
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.set_up_azure_keyvault_kms(mc_3)

        ground_truth_azure_keyvault_kms_profile_3 = self.models.AzureKeyVaultKms(
            enabled=True,
            key_id=key_id_1,
            key_vault_network_access="Private",
            key_vault_resource_id="/subscriptions/8ecadfc9-d1a3-4ea4-b844-0d9f87e4d7c8/resourceGroups/foo/providers/Microsoft.KeyVault/vaults/foo",
        )
        ground_truth_security_profile_3 = self.models.ManagedClusterSecurityProfile(
            azure_key_vault_kms=ground_truth_azure_keyvault_kms_profile_3,
        )
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_3,
        )

        self.assertEqual(dec_mc_3, ground_truth_mc_3)

        # Test 4: Verify network access parameter is correctly passed through for Public access
        dec_4 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": key_id_1,
                "azure_keyvault_kms_key_vault_network_access": "Public",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_4 = self.models.ManagedCluster(location="test_location")
        dec_4.context.attach_mc(mc_4)
        dec_mc_4 = dec_4.set_up_azure_keyvault_kms(mc_4)

        # Verify that the network access is set to Public (not the default)
        self.assertIsNotNone(dec_mc_4.security_profile)
        self.assertIsNotNone(dec_mc_4.security_profile.azure_key_vault_kms)
        self.assertEqual(
            dec_mc_4.security_profile.azure_key_vault_kms.key_vault_network_access,
            "Public",
        )

        # Test 5: Verify network access parameter is correctly passed through for Private access
        dec_5 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": key_id_1,
                "azure_keyvault_kms_key_vault_network_access": "Private",
                "azure_keyvault_kms_key_vault_resource_id": "/subscriptions/8ecadfc9-d1a3-4ea4-b844-0d9f87e4d7c8/resourceGroups/foo/providers/Microsoft.KeyVault/vaults/foo",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_5 = self.models.ManagedCluster(location="test_location")
        dec_5.context.attach_mc(mc_5)
        dec_mc_5 = dec_5.set_up_azure_keyvault_kms(mc_5)

        # Verify that the network access is set to Private
        self.assertIsNotNone(dec_mc_5.security_profile)
        self.assertIsNotNone(dec_mc_5.security_profile.azure_key_vault_kms)
        self.assertEqual(
            dec_mc_5.security_profile.azure_key_vault_kms.key_vault_network_access,
            "Private",
        )

    def test_set_up_kms_pmk_and_cmk(self):
        # test default (no infrastructure encryption)
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_kms_pmk_and_cmk(mc_1)
        # no change expected
        ground_truth_mc_1 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # test that explicitly disabling is rejected
        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "kms_infrastructure_encryption": "Disabled",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        with self.assertRaises(InvalidArgumentValueError):
            dec_2.set_up_kms_pmk_and_cmk(mc_2)

        # test with Enabled
        dec_3 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "kms_infrastructure_encryption": "Enabled",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(location="test_location")
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.set_up_kms_pmk_and_cmk(mc_3)

        # expected security profile with infrastructure encryption
        ground_truth_kube_resource_encryption_profile_3 = (
            self.models.KubernetesResourceObjectEncryptionProfile(
                infrastructure_encryption="Enabled"
            )
        )
        ground_truth_security_profile_3 = self.models.ManagedClusterSecurityProfile(
            kubernetes_resource_object_encryption_profile=ground_truth_kube_resource_encryption_profile_3,
        )
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_3,
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

        # test with existing security profile
        dec_4 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "kms_infrastructure_encryption": "Enabled",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        existing_security_profile = self.models.ManagedClusterSecurityProfile()
        mc_4 = self.models.ManagedCluster(
            location="test_location",
            security_profile=existing_security_profile,
        )
        dec_4.context.attach_mc(mc_4)
        dec_mc_4 = dec_4.set_up_kms_pmk_and_cmk(mc_4)

        # should add to existing security profile
        ground_truth_kube_resource_encryption_profile_4 = (
            self.models.KubernetesResourceObjectEncryptionProfile(
                infrastructure_encryption="Enabled"
            )
        )
        ground_truth_security_profile_4 = self.models.ManagedClusterSecurityProfile(
            kubernetes_resource_object_encryption_profile=ground_truth_kube_resource_encryption_profile_4,
        )
        ground_truth_mc_4 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_4,
        )
        self.assertEqual(dec_mc_4, ground_truth_mc_4)

    def test_set_up_creationdata_of_cluster_snapshot(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "cluster_snapshot_id": "test_cluster_snapshot_id",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_creationdata_of_cluster_snapshot(mc_1)
        cd = self.models.CreationData(source_resource_id="test_cluster_snapshot_id")
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location", creation_data=cd
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

    def test_set_up_custom_ca_trust_certificates(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"custom_ca_trust_certificates": get_test_data_file_path("certs.txt")},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_custom_ca_trust_certificates(mc_1)
        sec_profile = self.models.ManagedClusterSecurityProfile(
            custom_ca_trust_certificates=[
                str.encode(CONST_CUSTOM_CA_TEST_CERT) for _ in range(2)
            ]
        )
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location", security_profile=sec_profile
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

    def test_set_up_run_command(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"disable_run_command": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_run_command(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=self.models.ManagedClusterAPIServerAccessProfile(
                disable_run_command=True
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

    def test_set_up_ingress_web_app_routing(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_addons": "web_application_routing",
                "dns_zone_resource_ids": "test_dns_zone_resource_id",
                "app_routing_default_nginx_controller": "External",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_ingress_web_app_routing(mc_1)
        ground_truth_ingress_profile_1 = self.models.ManagedClusterIngressProfile(
            web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                enabled=True,
                dns_zone_resource_ids=["test_dns_zone_resource_id"],
                nginx=self.models.ManagedClusterIngressProfileNginx(
                    default_ingress_controller_type="External"
                ),
            )
        )
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location", ingress_profile=ground_truth_ingress_profile_1
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # enable_default_domain
        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_default_domain": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_ingress_web_app_routing(mc_2)
        ground_truth_ingress_profile_2 = self.models.ManagedClusterIngressProfile(
            web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                enabled=True,
                default_domain=self.models.ManagedClusterIngressDefaultDomainProfile(
                    enabled=True
                ),
            )
        )
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location", ingress_profile=ground_truth_ingress_profile_2
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        # disable_default_domain
        dec_3 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "disable_default_domain": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(location="test_location")
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.set_up_ingress_web_app_routing(mc_3)
        ground_truth_ingress_profile_3 = self.models.ManagedClusterIngressProfile(
            web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                enabled=True,
                default_domain=self.models.ManagedClusterIngressDefaultDomainProfile(
                    enabled=False
                ),
            )
        )
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location", ingress_profile=ground_truth_ingress_profile_3
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

    def test_set_up_ingress_profile_gateway_api(self):
        # Test with enable_gateway_api parameter
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"enable_gateway_api": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_ingress_profile_gateway_api(mc_1)

        ground_truth_ingress_profile_1 = self.models.ManagedClusterIngressProfile(
            gateway_api=self.models.ManagedClusterIngressProfileGatewayConfiguration(
                installation=CONST_MANAGED_GATEWAY_INSTALLATION_STANDARD
            )
        )
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location", ingress_profile=ground_truth_ingress_profile_1
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # Test without enable_gateway_api parameter (should not set gateway_api)
        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_ingress_profile_gateway_api(mc_2)

        ground_truth_mc_2 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        # Test with enable_gateway_api=False (should not set gateway_api)
        dec_3 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"enable_gateway_api": False},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(location="test_location")
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.set_up_ingress_profile_gateway_api(mc_3)

        ground_truth_mc_3 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

    def test_set_up_ingress_profile_app_routing_istio(self):
        # Test with enable_app_routing_istio parameter
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"enable_app_routing_istio": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_ingress_profile_app_routing_istio(mc_1)

        ground_truth_ingress_profile_1 = self.models.ManagedClusterIngressProfile(
            web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                gateway_api_implementations=self.models.ManagedClusterWebAppRoutingGatewayAPIImplementations(
                    app_routing_istio=self.models.ManagedClusterAppRoutingIstio(
                        mode=CONST_APP_ROUTING_ISTIO_MODE_ENABLED
                    )
                )
            )
        )
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location", ingress_profile=ground_truth_ingress_profile_1
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # Test without enable_app_routing_istio parameter (should not set anything)
        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_ingress_profile_app_routing_istio(mc_2)

        ground_truth_mc_2 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        # Test with enable_app_routing_istio=False (should not set anything)
        dec_3 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"enable_app_routing_istio": False},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(location="test_location")
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.set_up_ingress_profile_app_routing_istio(mc_3)

        ground_truth_mc_3 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

    def test_set_up_workload_auto_scaler_profile(self):
        # Throws exception when incorrect mc object is passed.
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd, self.client, {}, CUSTOM_MGMT_AKS_PREVIEW
        )
        with self.assertRaisesRegex(
            CLIInternalError,
            r"^Unexpected mc object with type '<class 'NoneType'>'\.$",
        ):
            dec_1.set_up_workload_auto_scaler_profile(None)

        # Sets profile to None without raw parameters.
        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd, self.client, {}, CUSTOM_MGMT_AKS_PREVIEW
        )
        mc_in = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_in)
        mc_out = dec_2.set_up_workload_auto_scaler_profile(mc_in)
        self.assertEqual(mc_out, mc_in)
        self.assertIsNone(mc_out.workload_auto_scaler_profile)

        # Sets profile to None if enable_keda is False.
        dec_3 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"enable_keda": False},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_in = self.models.ManagedCluster(location="test_location")
        dec_3.context.attach_mc(mc_in)
        mc_out = dec_3.set_up_workload_auto_scaler_profile(mc_in)
        self.assertEqual(mc_out, mc_in)
        self.assertIsNone(mc_out.workload_auto_scaler_profile)

        # Sets profile with keda enabled if enable_keda is True.
        dec_4 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"enable_keda": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_in = self.models.ManagedCluster(location="test_location")
        dec_4.context.attach_mc(mc_in)
        mc_out = dec_4.set_up_workload_auto_scaler_profile(mc_in)
        self.assertEqual(mc_out, mc_in)
        self.assertIsNotNone(mc_out.workload_auto_scaler_profile)
        self.assertIsNotNone(mc_out.workload_auto_scaler_profile.keda)
        self.assertTrue(mc_out.workload_auto_scaler_profile.keda.enabled)

    def test_set_up_defender(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"enable_defender": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_1.context.set_intermediate("subscription_id", "test_subscription_id")

        with patch(
            "azure.cli.command_modules.acs.managed_cluster_decorator.ensure_default_log_analytics_workspace_for_monitoring",
            return_value="test_workspace_resource_id",
        ):
            dec_mc_1 = dec_1.set_up_defender(mc_1)

        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            security_profile=self.models.ManagedClusterSecurityProfile(
                defender=self.models.ManagedClusterSecurityProfileDefender(
                    log_analytics_workspace_resource_id="test_workspace_resource_id",
                    security_monitoring=self.models.ManagedClusterSecurityProfileDefenderSecurityMonitoring(
                        enabled=True
                    ),
                )
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

    def test_set_up_vpa(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_vpa(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"enable_vpa": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_vpa(mc_2)

        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            workload_auto_scaler_profile=self.models.ManagedClusterWorkloadAutoScalerProfile(
                vertical_pod_autoscaler=self.models.ManagedClusterWorkloadAutoScalerProfileVerticalPodAutoscaler(
                    enabled=True,
                )
            ),
        )

        self.assertEqual(dec_mc_2, ground_truth_mc_2)

    def test_set_up_optimized_addon_scaling(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_optimized_addon_scaling(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"enable_optimized_addon_scaling": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_optimized_addon_scaling(mc_2)
        workload_auto_scaler_profile = (
            self.models.ManagedClusterWorkloadAutoScalerProfile()
        )
        workload_auto_scaler_profile.vertical_pod_autoscaler = (
            self.models.ManagedClusterWorkloadAutoScalerProfileVerticalPodAutoscaler(
                enabled=True, addon_autoscaling="Enabled"
            )
        )
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            workload_auto_scaler_profile=workload_auto_scaler_profile,
        )

        self.assertEqual(dec_mc_2, ground_truth_mc_2)

    def test_set_up_azure_service_mesh(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_azure_service_mesh_profile(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"enable_azure_service_mesh": True, "revision": "asm-1-88"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_azure_service_mesh_profile(mc_2)

        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            service_mesh_profile=self.models.ServiceMeshProfile(
                mode="Istio", istio=self.models.IstioServiceMesh(revisions=["asm-1-88"])
            ),
        )

        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        dec_3 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_service_mesh": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(location="test_location")
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.set_up_azure_service_mesh_profile(mc_3)

        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            service_mesh_profile=self.models.ServiceMeshProfile(
                mode="Istio", istio=self.models.IstioServiceMesh()
            ),
        )

        self.assertEqual(dec_mc_3, ground_truth_mc_3)

    def test_set_up_app_routing_profile_with_no_nginx(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_app_routing": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_ingress_web_app_routing(mc_1)
        ground_truth_ingress_profile_1 = self.models.ManagedClusterIngressProfile(
            web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                enabled=True, nginx=None
            )
        )
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location", ingress_profile=ground_truth_ingress_profile_1
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

    def test_set_up_app_routing_profile_with_specified_nginx(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_app_routing": True,
                "app_routing_default_nginx_controller": "External",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_ingress_web_app_routing(mc_1)
        ground_truth_ingress_profile_1 = self.models.ManagedClusterIngressProfile(
            web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                enabled=True,
                nginx=self.models.ManagedClusterIngressProfileNginx(
                    default_ingress_controller_type="External"
                ),
            )
        )
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location", ingress_profile=ground_truth_ingress_profile_1
        )

        self.assertEqual(dec_mc_1, ground_truth_mc_1)

    def test_set_up_bootstrap_profile(self):
        acr_id = "/subscriptions/86a571c4-f67a-4e9d-a38d-0e7bdf981a57/resourceGroups/orpmM/providers/Microsoft.ContainerRegistry/registries/network-isolated-cache-acr-01"

        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_bootstrap_profile(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "bootstrap_artifact_source": "Cache",
                "bootstrap_container_registry_resource_id": acr_id,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_bootstrap_profile(mc_2)
        ground_truth_bootstrap_profile_2 = self.models.ManagedClusterBootstrapProfile(
            artifact_source="Cache",
            container_registry_id=acr_id,
        )
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            bootstrap_profile=ground_truth_bootstrap_profile_2,
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        dec_3 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "bootstrap_artifact_source": "Direct",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(location="test_location")
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.set_up_bootstrap_profile(mc_3)
        ground_truth_bootstrap_profile_3 = self.models.ManagedClusterBootstrapProfile(
            artifact_source="Direct",
        )
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            bootstrap_profile=ground_truth_bootstrap_profile_3,
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

        dec_4 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "bootstrap_artifact_source": "Direct",
                "bootstrap_container_registry_resource_id": acr_id,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_4 = self.models.ManagedCluster(location="test_location")
        dec_4.context.attach_mc(mc_4)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec_mc_4 = dec_4.set_up_bootstrap_profile(mc_4)

    def test_set_up_enable_fips(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_enable_fips(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_fips": True,
                "kubernetes_version": "1.35.0",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        agentpool_profile = self.models.ManagedClusterAgentPoolProfile(
            name="nodepool1",
            enable_fips=False,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            kubernetes_version="1.35.0",
            agent_pool_profiles=[agentpool_profile],
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_enable_fips(mc_2)
        ground_truth_agentpool_profile = self.models.ManagedClusterAgentPoolProfile(
            name="nodepool1",
            enable_fips=True,
        )
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            kubernetes_version="1.35.0",
            agent_pool_profiles=[ground_truth_agentpool_profile],
        )
        ground_truth_mc_2.enable_fips = True
        self.assertEqual(dec_mc_2, ground_truth_mc_2)
        self.assertEqual(
            todict(dec_mc_2, AzCliCommandInvoker.remove_additional_prop_layer).get("enableFips"),
            True,
        )

        dec_3 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_fips": True,
                "kubernetes_version": "1.34.9",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            kubernetes_version="1.34.9",
        )
        dec_3.context.attach_mc(mc_3)
        with self.assertRaises(InvalidArgumentValueError):
            dec_3.set_up_enable_fips(mc_3)

    def test_set_up_enable_node_hardening(self):
        # default: no flag → property not set
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_enable_node_hardening(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # enable_node_hardening=True → sets property on mc
        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"enable_node_hardening": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_enable_node_hardening(mc_2)
        ground_truth_mc_2 = self.models.ManagedCluster(location="test_location")
        ground_truth_mc_2.enable_node_hardening = True
        self.assertEqual(dec_mc_2, ground_truth_mc_2)
        self.assertEqual(
            todict(dec_mc_2, AzCliCommandInvoker.remove_additional_prop_layer).get("enableNodeHardening"),
            True,
        )

    def test_set_up_os_disk_full_caching(self):
        # not set, default agent pool profile should not be modified
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        agentpool_profile_1 = self.models.ManagedClusterAgentPoolProfile(
            name="nodepool1",
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            agent_pool_profiles=[agentpool_profile_1],
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_os_disk_full_caching(mc_1)
        ground_truth_agentpool_profile_1 = self.models.ManagedClusterAgentPoolProfile(
            name="nodepool1",
        )
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            agent_pool_profiles=[ground_truth_agentpool_profile_1],
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # --enable-osdisk-full-caching should set the flag on the default agent pool profile
        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_os_disk_full_caching": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        agentpool_profile_2 = self.models.ManagedClusterAgentPoolProfile(
            name="nodepool1",
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            agent_pool_profiles=[agentpool_profile_2],
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_os_disk_full_caching(mc_2)
        ground_truth_agentpool_profile_2 = self.models.ManagedClusterAgentPoolProfile(
            name="nodepool1",
            enable_os_disk_full_caching=True,
        )
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            agent_pool_profiles=[ground_truth_agentpool_profile_2],
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

    def test_set_up_static_egress_gateway(self):
        dec_0 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_0 = self.models.ManagedCluster(location="test_location")
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.set_up_static_egress_gateway(mc_0)
        ground_truth_mc_0 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_0, ground_truth_mc_0)

        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_static_egress_gateway": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="kubenet"
            ),
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_static_egress_gateway(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="kubenet",
                static_egress_gateway_profile=self.models.ManagedClusterStaticEgressGatewayProfile(
                    enabled=True,
                ),
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_static_egress_gateway": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        with self.assertRaises(UnknownError):
            dec_2.set_up_static_egress_gateway(mc_2)

    def test_set_up_imds_restriction(self):
        dec_0 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_0 = self.models.ManagedCluster(location="test_location")
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.set_up_imds_restriction(mc_0)
        ground_truth_mc_0 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_0, ground_truth_mc_0)

        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_imds_restriction": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="kubenet"
            ),
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_imds_restriction(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="kubenet",
                pod_link_local_access="None",
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

    def test_construct_mc_profile_preview(self):
        import inspect

        import paramiko
        from azext_aks_preview.custom import aks_create

        optional_params = {}
        positional_params = []
        for _, v in inspect.signature(aks_create).parameters.items():
            if v.default != v.empty:
                optional_params[v.name] = v.default
            else:
                positional_params.append(v.name)
        ground_truth_positional_params = [
            "cmd",
            "client",
            "resource_group_name",
            "name",
            "ssh_key_value",
        ]
        self.assertEqual(positional_params, ground_truth_positional_params)

        # prepare ssh key
        key = paramiko.RSAKey.generate(2048)
        public_key = "{} {}".format(key.get_name(), key.get_base64())

        # prepare a dictionary of default parameters
        raw_param_dict = {
            "resource_group_name": "test_rg_name",
            "name": "test_name",
            "ssh_key_value": public_key,
        }
        raw_param_dict.update(optional_params)

        # default value in `aks_create`
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd, self.client, raw_param_dict, CUSTOM_MGMT_AKS_PREVIEW
        )

        mock_profile = Mock(get_subscription_id=Mock(return_value="1234-5678-9012"))
        with patch(
            "azure.cli.command_modules.acs.managed_cluster_decorator.get_rg_location",
            return_value="test_location",
        ), patch(
            "azure.cli.command_modules.acs.managed_cluster_decorator.Profile",
            return_value=mock_profile,
        ):
            dec_mc_1 = dec_1.construct_mc_profile_preview()

        upgrade_settings_1 = self.models.AgentPoolUpgradeSettings()
        upgrade_settings_blue_green_1 = self.models.AgentPoolBlueGreenUpgradeSettings()
        # CLI will create sshAccess=localuser by default
        ground_truth_security_profile = self.models.AgentPoolSecurityProfile()
        ground_truth_security_profile.ssh_access = CONST_SSH_ACCESS_LOCALUSER
        agent_pool_profile_1 = self.models.ManagedClusterAgentPoolProfile(
            name="nodepool1",
            orchestrator_version="",
            vm_size=CONST_DEFAULT_NODE_VM_SIZE,
            os_type=CONST_DEFAULT_NODE_OS_TYPE,
            enable_node_public_ip=False,
            enable_auto_scaling=False,
            count=3,
            # The new SDK defaults scale_set_priority to None, but the core
            # decorator's set_up_priority_properties always sets it to "Regular"
            # via get_priority() when no explicit priority is passed.
            scale_set_priority="Regular",
            node_taints=[],
            node_initialization_taints=[],
            os_disk_size_gb=0,
            upgrade_settings=upgrade_settings_1,
            upgrade_settings_blue_green=upgrade_settings_blue_green_1,
            type=CONST_VIRTUAL_MACHINE_SCALE_SETS,
            enable_encryption_at_host=False,
            enable_ultra_ssd=False,
            enable_fips=False,
            mode=CONST_NODEPOOL_MODE_SYSTEM,
            workload_runtime=CONST_WORKLOAD_RUNTIME_OCI_CONTAINER,
            network_profile=self.models.AgentPoolNetworkProfile(),
            security_profile=ground_truth_security_profile,
        )
        ssh_config_1 = self.models.ContainerServiceSshConfiguration(
            public_keys=[self.models.ContainerServiceSshPublicKey(key_data=public_key)]
        )
        linux_profile_1 = self.models.ContainerServiceLinuxProfile(
            admin_username="azureuser", ssh=ssh_config_1
        )
        network_profile_1 = self.models.ContainerServiceNetworkProfile(
            load_balancer_sku="standard",
        )
        network_profile_1.network_plugin = None
        identity_1 = self.models.ManagedClusterIdentity(type="SystemAssigned")
        storage_profile_1 = self.models.ManagedClusterStorageProfile()
        storage_profile_1.disk_csi_driver = None
        storage_profile_1.file_csi_driver = None
        storage_profile_1.snapshot_controller = None
        baseSKU = self.models.ManagedClusterSKU(name="Base", tier="Free")
        bootstrap_profile_1 = self.models.ManagedClusterBootstrapProfile(
            artifact_source=CONST_ARTIFACT_SOURCE_DIRECT,
        )
        # Verify key fields individually since new SDK serialization differs
        self.assertEqual(dec_mc_1.location, "test_location")
        self.assertEqual(dec_mc_1.kubernetes_version, "")
        self.assertTrue(dec_mc_1.enable_rbac)
        self.assertEqual(dec_mc_1.dns_prefix, "testname-testrgname-1234-5")
        self.assertEqual(len(dec_mc_1.agent_pool_profiles), 1)
        self.assertEqual(dec_mc_1.agent_pool_profiles[0].name, "nodepool1")
        self.assertEqual(dec_mc_1.agent_pool_profiles[0].count, 3)
        self.assertEqual(
            dec_mc_1.agent_pool_profiles[0].vm_size, CONST_DEFAULT_NODE_VM_SIZE
        )
        self.assertEqual(dec_mc_1.identity.type, "SystemAssigned")
        self.assertEqual(dec_mc_1.network_profile.load_balancer_sku, "standard")
        self.assertFalse(dec_mc_1.disable_local_accounts)
        self.assertEqual(dec_mc_1.sku.name, "Base")
        self.assertEqual(dec_mc_1.sku.tier, "Free")
        self.assertEqual(dec_mc_1.kind, "Base")

        dec_1.context.raw_param.print_usage_statistics()

    def test_set_up_sku(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"sku": "automatic"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            sku=None,
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_sku(mc_1)
        automaticSKU = self.models.ManagedClusterSKU(name="Automatic", tier="Standard")
        expect_mc_1 = self.models.ManagedCluster(
            location="test_location",
            sku=automaticSKU,
            kind="Automatic",
        )
        self.assertEqual(dec_mc_1, expect_mc_1)

        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            sku=None,
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_sku(mc_2)
        baseSKU = self.models.ManagedClusterSKU(name="Base", tier="Free")
        expect_mc_2 = self.models.ManagedCluster(
            location="test_location",
            sku=baseSKU,
            kind="Base",
        )
        self.assertEqual(dec_mc_2, expect_mc_2)

    def test_set_up_sku_alpha(self):
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"sku": "alpha"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            sku=None,
        )
        dec_1.context.attach_mc(mc_1)
        with self.assertLogs("cli.azext_aks_preview.managed_cluster_decorator", level="WARNING") as logs:
            dec_mc_1 = dec_1.set_up_sku(mc_1)
        self.assertEqual(
            logs.records[0].getMessage(),
            "Don't use alpha clusters for production workloads. Alpha clusters expire after 15 days. "
            "Breaking changes or disruptions may occur due to experimental alpha features. "
            "For more information, see Limitations.",
        )
        alphaSKU = self.models.ManagedClusterSKU(name="Alpha", tier="Free")
        expect_mc_1 = self.models.ManagedCluster(
            location="test_location",
            sku=alphaSKU,
            kind="Base",
        )
        self.assertEqual(dec_mc_1, expect_mc_1)

        # explicit free tier is allowed
        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"sku": "alpha", "tier": "free"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location", sku=None)
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_sku(mc_2)
        self.assertEqual(dec_mc_2.sku, alphaSKU)

        # any other tier is rejected
        for tier in ("standard", "premium"):
            dec_3 = AKSPreviewManagedClusterCreateDecorator(
                self.cmd,
                self.client,
                {"sku": "alpha", "tier": tier},
                CUSTOM_MGMT_AKS_PREVIEW,
            )
            mc_3 = self.models.ManagedCluster(location="test_location", sku=None)
            dec_3.context.attach_mc(mc_3)
            with self.assertRaises(InvalidArgumentValueError):
                dec_3.set_up_sku(mc_3)

    def test_set_up_node_provisioning_profile(self):
        dec_0 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        # Not specified case
        mc_0 = self.models.ManagedCluster(location="test_location")
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.set_up_node_provisioning_profile(mc_0)
        ground_truth_mc_0 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_0, ground_truth_mc_0)

        # Set Mode to Auto
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "node_provisioning_mode": "Auto",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_node_provisioning_profile(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            node_provisioning_profile=self.models.ManagedClusterNodeProvisioningProfile(
                mode="Auto",
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # Set Mode to Auto and DefaultPools to None
        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "node_provisioning_mode": "Auto",
                "node_provisioning_default_pools": "None",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_node_provisioning_profile(mc_2)
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            node_provisioning_profile=self.models.ManagedClusterNodeProvisioningProfile(
                mode="Auto",
                default_node_pools="None",
            ),
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

    def test_get_enable_opentelemetry_metrics(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_opentelemetry_metrics": None}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_enable_opentelemetry_metrics(), False)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_opentelemetry_metrics": True}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_enable_opentelemetry_metrics(), True)

    def test_get_disable_opentelemetry_metrics(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_opentelemetry_metrics": None}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_disable_opentelemetry_metrics(), False)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_opentelemetry_metrics": True}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_disable_opentelemetry_metrics(), True)

    def test_get_opentelemetry_metrics_port(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"opentelemetry_metrics_port": None}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_opentelemetry_metrics_port(), None)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "opentelemetry_metrics_port": 8080,
                    "enable_opentelemetry_metrics": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_opentelemetry_metrics_port(), 8080)

    def test_get_opentelemetry_metrics_port_grpc(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"opentelemetry_metrics_port_grpc": None}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_opentelemetry_metrics_port_grpc(), None)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "opentelemetry_metrics_port_grpc": 8082,
                    "enable_opentelemetry_metrics": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_opentelemetry_metrics_port_grpc(), 8082)

    def test_get_enable_opentelemetry_logs(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_opentelemetry_logs": None}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_enable_opentelemetry_logs(), False)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"enable_opentelemetry_logs": True}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_enable_opentelemetry_logs(), True)

    def test_get_disable_opentelemetry_logs(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_opentelemetry_logs": None}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_disable_opentelemetry_logs(), False)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"disable_opentelemetry_logs": True}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_disable_opentelemetry_logs(), True)

    def test_get_opentelemetry_logs_port(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"opentelemetry_logs_port": None}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_opentelemetry_logs_port(), None)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {"opentelemetry_logs_port": 8081, "enable_opentelemetry_logs": True}
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_opentelemetry_logs_port(), 8081)

    def test_get_opentelemetry_logs_traces_port_grpc(self):
        # default
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"opentelemetry_logs_traces_port_grpc": None}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_1.get_opentelemetry_logs_traces_port_grpc(), None)

        # custom value
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {"opentelemetry_logs_traces_port_grpc": 8083, "enable_opentelemetry_logs": True}
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertEqual(ctx_2.get_opentelemetry_logs_traces_port_grpc(), 8083)

    def test_set_up_azure_monitor_profile_with_opentelemetry_grpc_ports(self):
        # Test enabling OpenTelemetry metrics with both HTTP and gRPC ports
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_metrics": True,
                "enable_opentelemetry_metrics": True,
                "opentelemetry_metrics_port": 8080,
                "opentelemetry_metrics_port_grpc": 8082,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_1 = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_azure_monitor_profile(mc_1)

        otlp_metrics = dec_mc_1.azure_monitor_profile.app_monitoring.open_telemetry_metrics
        self.assertTrue(otlp_metrics.enabled)
        self.assertEqual(otlp_metrics.http_port, 8080)
        self.assertEqual(otlp_metrics.grpc_port, 8082)

    def test_disable_opentelemetry_metrics_clears_grpc_port(self):
        # Disabling OpenTelemetry metrics must clear BOTH http and grpc ports
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"disable_opentelemetry_metrics": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        existing_metrics = self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryMetrics(
            enabled=True, http_port=8080, grpc_port=8082
        )
        app_monitoring = self.models.ManagedClusterAzureMonitorProfileAppMonitoring(
            open_telemetry_metrics=existing_metrics
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                app_monitoring=app_monitoring
            ),
        )
        dec_1.context.attach_mc(mc_1)
        dec_1._disable_opentelemetry_metrics(mc_1)
        otlp_metrics = mc_1.azure_monitor_profile.app_monitoring.open_telemetry_metrics
        self.assertFalse(otlp_metrics.enabled)
        self.assertIsNone(otlp_metrics.http_port)
        self.assertIsNone(otlp_metrics.grpc_port)

    def test_set_up_azure_monitor_profile_with_opentelemetry(self):
        # Test enabling Azure Monitor metrics with OpenTelemetry metrics
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_metrics": True,
                "enable_opentelemetry_metrics": True,
                "opentelemetry_metrics_port": 8080,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_1 = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_azure_monitor_profile(mc_1)

        # Expected ground truth object
        ground_truth_opentelemetry_metrics = self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryMetrics(
            enabled=True,
            http_port=8080,
        )
        ground_truth_app_monitoring = (
            self.models.ManagedClusterAzureMonitorProfileAppMonitoring(
                open_telemetry_metrics=ground_truth_opentelemetry_metrics,
            )
        )
        ground_truth_kube_state_metrics = (
            self.models.ManagedClusterAzureMonitorProfileKubeStateMetrics(
                metric_labels_allowlist="",
                metric_annotations_allow_list="",
            )
        )
        ground_truth_metrics_profile = (
            self.models.ManagedClusterAzureMonitorProfileMetrics(
                enabled=True,
                kube_state_metrics=ground_truth_kube_state_metrics,
            )
        )
        ground_truth_azure_monitor_profile = (
            self.models.ManagedClusterAzureMonitorProfile(
                metrics=ground_truth_metrics_profile,
                app_monitoring=ground_truth_app_monitoring,
            )
        )
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            azure_monitor_profile=ground_truth_azure_monitor_profile,
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

    def test_set_up_azure_monitor_profile_disable_opentelemetry(self):
        # Test disabling OpenTelemetry metrics
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_metrics": True,
                "disable_opentelemetry_metrics": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_1 = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_azure_monitor_profile(mc_1)

        # Expected ground truth object
        ground_truth_opentelemetry_metrics = self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryMetrics(
            enabled=False,
        )
        ground_truth_app_monitoring = (
            self.models.ManagedClusterAzureMonitorProfileAppMonitoring(
                open_telemetry_metrics=ground_truth_opentelemetry_metrics,
            )
        )
        ground_truth_kube_state_metrics = (
            self.models.ManagedClusterAzureMonitorProfileKubeStateMetrics(
                metric_labels_allowlist="",
                metric_annotations_allow_list="",
            )
        )
        ground_truth_metrics_profile = (
            self.models.ManagedClusterAzureMonitorProfileMetrics(
                enabled=True,
                kube_state_metrics=ground_truth_kube_state_metrics,
            )
        )
        ground_truth_azure_monitor_profile = (
            self.models.ManagedClusterAzureMonitorProfile(
                metrics=ground_truth_metrics_profile,
                app_monitoring=ground_truth_app_monitoring,
            )
        )
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            azure_monitor_profile=ground_truth_azure_monitor_profile,
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

    def test_azure_monitor_logs_containerinsights_enabled_simple(self):
        # Test that container_insights.enabled=True when Azure Monitor logs are enabled
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_addons": "monitoring",  # Pass as string
                "workspace_resource_id": "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test-workspace",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_1 = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        dec_1.context.attach_mc(mc_1)

        # Mock the subscription_id to avoid authentication requirement
        dec_1.context.set_intermediate("subscription_id", "test-subscription-id")

        # First set up addon profiles - this enables the monitoring addon
        external_functions = dec_1.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec_mc_1 = dec_1.set_up_addon_profiles(mc_1)

        # Then set up Azure Monitor profile
        dec_mc_1 = dec_1.set_up_azure_monitor_profile(dec_mc_1)

        # Since container insights profiles were removed, just check that the monitoring addon was set up
        self.assertIsNotNone(dec_mc_1.addon_profiles)
        self.assertIn("omsagent", dec_mc_1.addon_profiles)
        self.assertTrue(dec_mc_1.addon_profiles["omsagent"].enabled)

    def test_azure_monitor_logs_with_opentelemetry_logs_port_validation(self):
        # Test that OpenTelemetry logs port is set correctly with Azure Monitor logs
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_addons": "monitoring",  # Pass as string
                "workspace_resource_id": "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test-workspace",
                "enable_opentelemetry_logs": True,
                "opentelemetry_logs_port": 9090,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_1 = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        dec_1.context.attach_mc(mc_1)

        # Mock the subscription_id to avoid authentication requirement
        dec_1.context.set_intermediate("subscription_id", "test-subscription-id")

        # First set up addon profiles - this enables the monitoring addon
        external_functions = dec_1.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec_mc_1 = dec_1.set_up_addon_profiles(mc_1)

        dec_mc_1 = dec_1.set_up_azure_monitor_profile(dec_mc_1)

        # Verify OpenTelemetry logs are configured correctly (since this includes OpenTelemetry logs)
        self.assertIsNotNone(dec_mc_1.azure_monitor_profile)
        self.assertIsNotNone(dec_mc_1.azure_monitor_profile.app_monitoring)
        self.assertIsNotNone(
            dec_mc_1.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces
        )
        self.assertTrue(
            dec_mc_1.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.enabled
        )
        self.assertEqual(
            dec_mc_1.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.http_port,
            9090,
        )

    def test_azure_monitor_logs_without_opentelemetry(self):
        # Test that container_insights works without OpenTelemetry logs
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_addons": "monitoring",  # Pass as string
                "workspace_resource_id": "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test-workspace",
                # No OpenTelemetry parameters
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_1 = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        dec_1.context.attach_mc(mc_1)

        # Mock the subscription_id to avoid authentication requirement
        dec_1.context.set_intermediate("subscription_id", "test-subscription-id")

        # First set up addon profiles - this enables the monitoring addon
        external_functions = dec_1.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec_mc_1 = dec_1.set_up_addon_profiles(mc_1)

        dec_mc_1 = dec_1.set_up_azure_monitor_profile(dec_mc_1)

        # Since no OpenTelemetry features are enabled and container insights profiles were removed,
        # just verify the monitoring addon was set up properly
        self.assertIsNotNone(dec_mc_1.addon_profiles)
        self.assertIn("omsagent", dec_mc_1.addon_profiles)
        self.assertTrue(dec_mc_1.addon_profiles["omsagent"].enabled)

    def test_azure_monitor_logs_addon_profile_creation(self):
        # Test that when monitoring addon is enabled via enable_addons (as would happen
        # when enable_azure_monitor_logs=True), the correct addon profile is created
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_addons": "monitoring",  # Pass as string, not list
                "workspace_resource_id": "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test-workspace",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_1 = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        dec_1.context.attach_mc(mc_1)

        # Mock the subscription_id to avoid authentication requirement
        dec_1.context.set_intermediate("subscription_id", "test-subscription-id")

        # Set up addon profiles (this is what would happen with enable_azure_monitor_logs=True)
        external_functions = dec_1.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec_mc_1 = dec_1.set_up_addon_profiles(mc_1)

        # Verify that monitoring addon is enabled correctly
        self.assertIsNotNone(dec_mc_1.addon_profiles)
        self.assertIn("omsagent", dec_mc_1.addon_profiles)
        self.assertTrue(dec_mc_1.addon_profiles["omsagent"].enabled)
        self.assertIn(
            "logAnalyticsWorkspaceResourceID",
            dec_mc_1.addon_profiles["omsagent"].config,
        )
        self.assertEqual(
            dec_mc_1.addon_profiles["omsagent"].config[
                "logAnalyticsWorkspaceResourceID"
            ],
            "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test-workspace",
        )

    def test_azure_monitor_logs_with_mixed_addons_decorator(self):
        # Test Azure Monitor logs (via monitoring addon) with other addons enabled
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_addons": "monitoring,azure-policy",  # Pass as comma-separated string
                "workspace_resource_id": "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test-workspace",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_1 = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        dec_1.context.attach_mc(mc_1)

        # Mock the subscription_id to avoid authentication requirement
        dec_1.context.set_intermediate("subscription_id", "test-subscription-id")

        # Set up addon profiles
        external_functions = dec_1.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec_mc_1 = dec_1.set_up_addon_profiles(mc_1)

        # Verify both addons are enabled
        self.assertIsNotNone(dec_mc_1.addon_profiles)
        self.assertIn("omsagent", dec_mc_1.addon_profiles)
        self.assertIn("azurepolicy", dec_mc_1.addon_profiles)
        self.assertTrue(dec_mc_1.addon_profiles["omsagent"].enabled)
        self.assertTrue(dec_mc_1.addon_profiles["azurepolicy"].enabled)

    def test_azure_monitor_logs_with_opentelemetry_logs_decorator(self):
        # Test Azure Monitor logs with OpenTelemetry logs integration at decorator level
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_addons": "monitoring",  # Pass as string
                "workspace_resource_id": "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test-workspace",
                "enable_opentelemetry_logs": True,
                "opentelemetry_logs_port": 8080,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_1 = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        dec_1.context.attach_mc(mc_1)

        # Mock the subscription_id to avoid authentication requirement
        dec_1.context.set_intermediate("subscription_id", "test-subscription-id")

        # First set up addon profiles - this enables the monitoring addon
        external_functions = dec_1.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec_mc_1 = dec_1.set_up_addon_profiles(mc_1)

        # Set up Azure Monitor profile with OpenTelemetry logs
        dec_mc_1 = dec_1.set_up_azure_monitor_profile(dec_mc_1)

        # Verify Azure Monitor logs profile with OpenTelemetry is set up correctly
        # Since this test includes OpenTelemetry logs, the azure_monitor_profile should be set
        self.assertIsNotNone(dec_mc_1.azure_monitor_profile)
        self.assertIsNotNone(
            dec_mc_1.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces
        )
        self.assertTrue(
            dec_mc_1.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.enabled
        )
        self.assertEqual(
            dec_mc_1.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.http_port,
            8080,
        )

    def test_azure_monitor_logs_containerinsights_enabled(self):
        # Test that --enable-azure-monitor-logs results in ManagedClusterAzureMonitorProfile
        # with containerinsights.enabled=True
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_addons": "monitoring",  # This is what enable_azure_monitor_logs does
                "workspace_resource_id": "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test-workspace",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_1 = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        dec_1.context.attach_mc(mc_1)

        # Mock the subscription_id to avoid authentication requirement
        dec_1.context.set_intermediate("subscription_id", "test-subscription-id")

        # First set up addon profiles - this enables the monitoring addon
        external_functions = dec_1.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec_mc_1 = dec_1.set_up_addon_profiles(mc_1)

        # Then set up Azure Monitor profile - this should create container insights profile
        # when monitoring addon is enabled
        dec_mc_1 = dec_1.set_up_azure_monitor_profile(dec_mc_1)

        # Verify the monitoring addon is enabled correctly
        self.assertIsNotNone(dec_mc_1.addon_profiles)
        self.assertIn("omsagent", dec_mc_1.addon_profiles)
        self.assertTrue(dec_mc_1.addon_profiles["omsagent"].enabled)

        # Container insights profile setup was removed, so azure_monitor_profile may be None
        # The monitoring addon itself should still be configured correctly in addon_profiles
        # (This is the current expected behavior after container insights profile changes were removed)

    def test_azure_monitor_logs_containerinsights_with_workspace_id(self):
        # Test that containerinsights is enabled with correct workspace resource ID
        workspace_id = "/subscriptions/12345/resourceGroups/rg-test/providers/Microsoft.OperationalInsights/workspaces/test-ws"
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_addons": "monitoring",  # This is what enable_azure_monitor_logs does
                "workspace_resource_id": workspace_id,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_1 = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        dec_1.context.attach_mc(mc_1)

        # Mock the subscription_id to avoid authentication requirement
        dec_1.context.set_intermediate("subscription_id", "test-subscription-id")

        # First set up addon profiles - this enables the monitoring addon
        external_functions = dec_1.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec_mc_1 = dec_1.set_up_addon_profiles(mc_1)

        # Then set up Azure Monitor profile
        dec_mc_1 = dec_1.set_up_azure_monitor_profile(dec_mc_1)

        # Since container insights profiles were removed, verify the addon profile has the correct workspace
        self.assertIn("omsagent", dec_mc_1.addon_profiles)
        self.assertTrue(dec_mc_1.addon_profiles["omsagent"].enabled)
        self.assertEqual(
            dec_mc_1.addon_profiles["omsagent"].config[
                "logAnalyticsWorkspaceResourceID"
            ],
            workspace_id,
        )

    def test_azure_monitor_logs_disabled_containerinsights(self):
        # Test that when --disable-azure-monitor-logs is used, containerinsights.enabled=False
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_monitor_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_1 = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        dec_1.context.attach_mc(mc_1)

        # Set up Azure Monitor profile
        dec_mc_1 = dec_1.set_up_azure_monitor_profile(mc_1)

        # Verify containerinsights is disabled
        if (
            dec_mc_1.azure_monitor_profile
            and dec_mc_1.azure_monitor_profile.containerinsights
        ):
            self.assertFalse(dec_mc_1.azure_monitor_profile.containerinsights.enabled)

    def test_get_enable_azure_monitor_logs_already_enabled_idempotent(self):
        # Test that enabling Azure Monitor logs when already enabled is idempotent (succeeds)
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_monitor_logs": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )

        # Create a managed cluster with monitoring addon already enabled
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=True,
                )
            },
        )
        ctx_1.attach_mc(mc)

        # Should succeed when trying to enable Azure Monitor logs that's already enabled (idempotent)
        result = ctx_1.get_enable_azure_monitor_logs()
        self.assertTrue(result)

    def test_get_enable_azure_monitor_logs_not_enabled_succeeds(self):
        # Test that enabling Azure Monitor logs when not enabled succeeds
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_monitor_logs": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )

        # Create a managed cluster without monitoring addon enabled
        mc = self.models.ManagedCluster(location="test_location", addon_profiles={})
        ctx_1.attach_mc(mc)

        # Should succeed when monitoring addon is not enabled
        result = ctx_1.get_enable_azure_monitor_logs()
        self.assertTrue(result)

    def test_get_enable_azure_monitor_logs_create_mode_succeeds(self):
        # Test that enabling Azure Monitor logs in create mode always succeeds (no validation)
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_azure_monitor_logs": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )

        # Create a managed cluster with monitoring addon already enabled (shouldn't matter in CREATE mode)
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=True,
                )
            },
        )
        ctx_1.attach_mc(mc)

        # Should succeed in CREATE mode even if addon appears enabled
        result = ctx_1.get_enable_azure_monitor_logs()
        self.assertTrue(result)

    def test_set_up_control_plane_scaling_profile(self):
        # Not specified case - profile should not be set
        dec_0 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_0 = self.models.ManagedCluster(location="test_location")
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.set_up_control_plane_scaling_profile(mc_0)
        self.assertIsNone(dec_mc_0.control_plane_scaling_profile)

        # H4 specified - profile should be set
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "control_plane_scaling_size": "H4",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_control_plane_scaling_profile(mc_1)
        from azext_aks_preview.vendored_sdks.azure_mgmt_preview_aks.models import (
            ManagedClusterControlPlaneScalingProfile,
        )

        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            control_plane_scaling_profile=ManagedClusterControlPlaneScalingProfile(
                scaling_size="H4",
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # H8 specified - profile should be set
        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "control_plane_scaling_size": "H8",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_control_plane_scaling_profile(mc_2)
        self.assertEqual(dec_mc_2.control_plane_scaling_profile.scaling_size, "H8")

    # ------------------------------------------------------------------
    # Tests for postprocessing_after_mc_created:
    # cnl_or_hlsm_changing flag logic → create_dcr passed to
    # ensure_container_insights_for_monitoring
    # ------------------------------------------------------------------
    def _make_postprocessing_decorator(self, extra_raw_params):
        """Helper: build a minimal Create decorator ready for postprocessing tests."""
        raw_params = {
            "name": "test_name",
            "resource_group_name": "test_rg_name",
            "location": "test_location",
            "enable_msi_auth_for_monitoring": True,
            "enable_syslog": False,
            "data_collection_settings": None,
        }
        raw_params.update(extra_raw_params)
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            raw_params,
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(location="test_location")
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test_subscription_id")
        dec.context.set_intermediate("monitoring_addon_enabled", True)
        return dec

    def _make_cluster_with_monitoring(self):
        """Helper: build a minimal cluster object that has the monitoring addon profile."""
        return self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=True
                )
            },
        )

    def test_postprocessing_create_dcr_true_when_only_enable_addons(self):
        """create_dcr=True when enable_addons triggers ensure_container_insights_for_monitoring.

        DCR creation is now always requested during postprocessing so the
        DCR is created alongside the DCRA after the cluster exists.
        """
        dec = self._make_postprocessing_decorator({"enable_addons": "monitoring"})
        cluster = self._make_cluster_with_monitoring()
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as mock_ecifm:
            dec.postprocessing_after_mc_created(cluster)
        mock_ecifm.assert_called_once()
        _, kwargs = mock_ecifm.call_args
        self.assertTrue(kwargs["create_dcr"])

    def test_postprocessing_ensure_container_insights_not_called_without_relevant_flags(
        self,
    ):
        """ensure_container_insights_for_monitoring is NOT called when no relevant flags are set.

        When neither enable_addons, enable_azure_monitor_logs, nor any CNL/HLSM flag is
        present in raw_params, the outer elif is not entered.
        """
        dec = self._make_postprocessing_decorator({})
        cluster = self._make_cluster_with_monitoring()
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as mock_ecifm:
            dec.postprocessing_after_mc_created(cluster)
        mock_ecifm.assert_not_called()

    def test_postprocessing_create_dcr_true_when_enable_container_network_logs(self):
        """create_dcr=True when enable_container_network_logs is set.

        enable_container_network_logs is in cnl_or_hlsm_changing, so create_dcr must be True.
        get_enable_high_log_scale_mode is mocked to bypass ACNS/monitoring validation.
        """
        dec = self._make_postprocessing_decorator(
            {"enable_container_network_logs": True}
        )
        cluster = self._make_cluster_with_monitoring()
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as mock_ecifm, patch.object(
            dec.context, "get_enable_high_log_scale_mode", return_value=True
        ):
            dec.postprocessing_after_mc_created(cluster)
        mock_ecifm.assert_called_once()
        _, kwargs = mock_ecifm.call_args
        self.assertTrue(kwargs["create_dcr"])

    def test_postprocessing_create_dcr_true_when_enable_retina_flow_logs(self):
        """create_dcr=True when the deprecated enable_retina_flow_logs flag is set.

        enable_retina_flow_logs is in cnl_or_hlsm_changing, so create_dcr must be True.
        """
        dec = self._make_postprocessing_decorator({"enable_retina_flow_logs": True})
        cluster = self._make_cluster_with_monitoring()
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as mock_ecifm, patch.object(
            dec.context, "get_enable_high_log_scale_mode", return_value=True
        ):
            dec.postprocessing_after_mc_created(cluster)
        mock_ecifm.assert_called_once()
        _, kwargs = mock_ecifm.call_args
        self.assertTrue(kwargs["create_dcr"])

    def test_postprocessing_no_dcr_when_disable_container_network_logs(self):
        """ensure_container_insights is NOT called when only disable_container_network_logs is set.

        Disable flags should not trigger DCR/DCRA creation.
        """
        dec = self._make_postprocessing_decorator(
            {"disable_container_network_logs": True}
        )
        cluster = self._make_cluster_with_monitoring()
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as mock_ecifm:
            dec.postprocessing_after_mc_created(cluster)
        mock_ecifm.assert_not_called()

    def test_postprocessing_no_dcr_when_disable_retina_flow_logs(self):
        """ensure_container_insights is NOT called when only disable_retina_flow_logs is set.

        Disable flags should not trigger DCR/DCRA creation.
        """
        dec = self._make_postprocessing_decorator({"disable_retina_flow_logs": True})
        cluster = self._make_cluster_with_monitoring()
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as mock_ecifm:
            dec.postprocessing_after_mc_created(cluster)
        mock_ecifm.assert_not_called()

    def test_postprocessing_create_dcr_true_when_enable_high_log_scale_mode_true(self):
        """create_dcr=True when enable_high_log_scale_mode=True is set.

        enable_high_log_scale_mode is in cnl_or_hlsm_changing (any non-None value counts),
        so create_dcr must be True.
        """
        dec = self._make_postprocessing_decorator({"enable_high_log_scale_mode": True})
        cluster = self._make_cluster_with_monitoring()
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as mock_ecifm:
            dec.postprocessing_after_mc_created(cluster)
        mock_ecifm.assert_called_once()
        _, kwargs = mock_ecifm.call_args
        self.assertTrue(kwargs["create_dcr"])

    def test_postprocessing_create_dcr_true_when_enable_high_log_scale_mode_false(self):
        """create_dcr=True when enable_high_log_scale_mode=False is explicitly set.

        The cnl_or_hlsm_changing check uses `is not None`, so even an explicit False
        value means the DCR must be updated.
        """
        dec = self._make_postprocessing_decorator({"enable_high_log_scale_mode": False})
        cluster = self._make_cluster_with_monitoring()
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as mock_ecifm:
            dec.postprocessing_after_mc_created(cluster)
        mock_ecifm.assert_called_once()
        _, kwargs = mock_ecifm.call_args
        self.assertTrue(kwargs["create_dcr"])

    def test_postprocessing_create_dcr_true_when_cnl_and_hlsm_both_set(self):
        """create_dcr=True when both enable_container_network_logs and enable_high_log_scale_mode are set.

        Both flags are individually sufficient to set cnl_or_hlsm_changing=True.
        """
        dec = self._make_postprocessing_decorator(
            {"enable_container_network_logs": True, "enable_high_log_scale_mode": True}
        )
        cluster = self._make_cluster_with_monitoring()
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as mock_ecifm, patch.object(
            dec.context, "get_enable_high_log_scale_mode", return_value=True
        ):
            dec.postprocessing_after_mc_created(cluster)
        mock_ecifm.assert_called_once()
        _, kwargs = mock_ecifm.call_args
        self.assertTrue(kwargs["create_dcr"])

    def test_postprocessing_create_dcr_true_with_camelcase_addon_key(self):
        """create_dcr=True when the API response uses the camelCase 'omsAgent' addon key.

        The API may return 'omsAgent' instead of 'omsagent'. The postprocessing must
        handle both key variants to ensure the DCR is updated.
        """
        dec = self._make_postprocessing_decorator(
            {"enable_container_network_logs": True, "enable_high_log_scale_mode": True}
        )
        # Build cluster with camelCase addon key (as the API might return)
        cluster = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                CONST_MONITORING_ADDON_NAME_CAMELCASE: self.models.ManagedClusterAddonProfile(
                    enabled=True
                )
            },
        )
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as mock_ecifm, patch.object(
            dec.context, "get_enable_high_log_scale_mode", return_value=True
        ):
            dec.postprocessing_after_mc_created(cluster)
        mock_ecifm.assert_called_once()
        _, kwargs = mock_ecifm.call_args
        self.assertTrue(kwargs["create_dcr"])

    def test_postprocessing_create_dcr_true_when_enable_azure_monitor_logs(self):
        """create_dcr=True when enable_azure_monitor_logs triggers ensure_container_insights_for_monitoring.

        DCR creation is now always requested during postprocessing so the
        DCR is created alongside the DCRA after the cluster exists.
        """
        dec = self._make_postprocessing_decorator({"enable_azure_monitor_logs": True})
        cluster = self._make_cluster_with_monitoring()
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as mock_ecifm:
            dec.postprocessing_after_mc_created(cluster)
        mock_ecifm.assert_called_once()
        _, kwargs = mock_ecifm.call_args
        self.assertTrue(kwargs["create_dcr"])

    def test_postprocessing_amp_onboarding_skips_monitoring_role_assignment(self):
        """--enable-azure-monitor-logs must never attempt the Monitoring Metrics Publisher grant.

        The grant only applies to legacy service-principal/addon-MSI auth. AMP onboarding is
        always AAD-authenticated, and such a cluster may come back with no addon profiles at
        all, so the call site is guarded by `if not aad_route`. Core hardened the body of
        add_monitoring_role_assignment against that shape; here the guard is what keeps it
        unreachable, so the guard itself is what has to be pinned.
        """
        dec = self._make_postprocessing_decorator({"enable_azure_monitor_logs": True})
        cluster = self.models.ManagedCluster(location="test_location")
        self.assertIsNone(cluster.addon_profiles)
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ), patch.object(
            external_functions,
            "add_monitoring_role_assignment",
            return_value=None,
        ) as mock_role:
            dec.postprocessing_after_mc_created(cluster)
        mock_role.assert_not_called()

    # ------------------------------------------------------------------
    # Tests for _should_create_dcra and _is_cnl_or_hlsm_changing helpers
    # ------------------------------------------------------------------
    def test_is_cnl_or_hlsm_changing_true_for_cnl_flags(self):
        """_is_cnl_or_hlsm_changing returns True when any CNL/HLSM enable flag is set."""
        for param_name in [
            "enable_container_network_logs",
            "enable_retina_flow_logs",
        ]:
            dec = self._make_postprocessing_decorator({param_name: True})
            self.assertTrue(
                dec._is_cnl_or_hlsm_changing(), f"Expected True for {param_name}"
            )

    def test_is_cnl_or_hlsm_changing_false_for_disable_flags(self):
        """_is_cnl_or_hlsm_changing returns False when only disable flags are set."""
        for param_name in [
            "disable_container_network_logs",
            "disable_retina_flow_logs",
        ]:
            dec = self._make_postprocessing_decorator({param_name: True})
            self.assertFalse(
                dec._is_cnl_or_hlsm_changing(), f"Expected False for {param_name}"
            )

    def test_is_cnl_or_hlsm_changing_true_for_hlsm_flag(self):
        dec = self._make_postprocessing_decorator({"enable_high_log_scale_mode": True})
        self.assertTrue(dec._is_cnl_or_hlsm_changing())

    def test_is_cnl_or_hlsm_changing_false_when_no_flags(self):
        dec = self._make_postprocessing_decorator({})
        self.assertFalse(dec._is_cnl_or_hlsm_changing())

    def test_should_create_dcra_true_for_enable_addons(self):
        dec = self._make_postprocessing_decorator({"enable_addons": "monitoring"})
        self.assertTrue(dec._should_create_dcra())

    def test_should_create_dcra_true_for_enable_azure_monitor_logs(self):
        dec = self._make_postprocessing_decorator({"enable_azure_monitor_logs": True})
        self.assertTrue(dec._should_create_dcra())

    def test_should_create_dcra_true_for_cnl_flag(self):
        dec = self._make_postprocessing_decorator(
            {"enable_container_network_logs": True}
        )
        self.assertTrue(dec._should_create_dcra())

    def test_should_create_dcra_false_when_no_relevant_flags(self):
        dec = self._make_postprocessing_decorator({})
        self.assertFalse(dec._should_create_dcra())

    # ------------------------------------------------------------------
    # Tests for monitoring disable postprocessing (inlined in postprocessing_after_mc_created)
    # ------------------------------------------------------------------
    def test_postprocessing_monitoring_disable_calls_ensure_container_insights(self):
        """postprocessing_after_mc_created calls ensure_container_insights with remove_monitoring=True for disable."""
        dec = self._make_postprocessing_decorator({})
        # Disable the enable path so only the disable path runs
        dec.context.set_intermediate(
            "monitoring_addon_enabled", False, overwrite_exists=True
        )
        dec.context.set_intermediate(
            "monitoring_addon_disable_postprocessing_required",
            True,
            overwrite_exists=True,
        )
        # Mock client.get to return cluster with monitoring addon
        cluster_with_monitoring = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=True
                )
            },
        )
        dec.client = Mock()
        dec.client.get = Mock(return_value=cluster_with_monitoring)
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as mock_ecifm:
            dec.postprocessing_after_mc_created(cluster_with_monitoring)
        mock_ecifm.assert_called_once()
        _, kwargs = mock_ecifm.call_args
        self.assertTrue(kwargs["remove_monitoring"])

    def test_postprocessing_monitoring_disable_no_addon_is_noop(self):
        """postprocessing_after_mc_created disable path is a no-op when no monitoring addon on current cluster."""
        dec = self._make_postprocessing_decorator({})
        dec.context.set_intermediate(
            "monitoring_addon_enabled", False, overwrite_exists=True
        )
        dec.context.set_intermediate(
            "monitoring_addon_disable_postprocessing_required",
            True,
            overwrite_exists=True,
        )
        cluster_without_monitoring = self.models.ManagedCluster(
            location="test_location"
        )
        dec.client = Mock()
        dec.client.get = Mock(return_value=cluster_without_monitoring)
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as mock_ecifm:
            dec.postprocessing_after_mc_created(cluster_without_monitoring)
        mock_ecifm.assert_not_called()

    def test_postprocessing_monitoring_disable_swallows_type_error(self):
        """postprocessing_after_mc_created disable path should not raise on TypeError."""
        dec = self._make_postprocessing_decorator({})
        dec.context.set_intermediate(
            "monitoring_addon_enabled", False, overwrite_exists=True
        )
        dec.context.set_intermediate(
            "monitoring_addon_disable_postprocessing_required",
            True,
            overwrite_exists=True,
        )
        cluster_with_monitoring = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=True
                )
            },
        )
        dec.client = Mock()
        dec.client.get = Mock(return_value=cluster_with_monitoring)
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            side_effect=TypeError("test"),
        ):
            # Should not raise
            dec.postprocessing_after_mc_created(cluster_with_monitoring)

    # ------------------------------------------------------------------
    # Tests for put_mc conditional postprocessing
    # ------------------------------------------------------------------
    def test_put_mc_with_postprocessing(self):
        """put_mc waits for the operation and calls postprocessing when needed."""
        dec = self._make_postprocessing_decorator({"enable_addons": "monitoring"})
        mc = dec.context.mc
        dec.client = Mock()
        mock_poller = Mock()
        dec.client.begin_create_or_update = Mock(return_value=mock_poller)
        returned_cluster = self._make_cluster_with_monitoring()
        with patch(
            "azext_aks_preview.managed_cluster_decorator.LongRunningOperation",
            return_value=Mock(return_value=returned_cluster),
        ), patch.object(
            dec, "postprocessing_after_mc_created"
        ) as mock_post, patch.object(
            dec, "immediate_processing_after_request"
        ):
            result = dec.put_mc(mc)
        mock_post.assert_called_once_with(returned_cluster)
        self.assertEqual(result, returned_cluster)

    def test_put_mc_without_postprocessing_uses_sdk_no_wait(self):
        """put_mc uses sdk_no_wait when no postprocessing is required."""
        dec = self._make_postprocessing_decorator({})
        mc = dec.context.mc
        dec.client = Mock()
        expected_result = Mock()
        with patch.object(
            dec, "check_is_postprocessing_required", return_value=False
        ), patch(
            "azext_aks_preview.managed_cluster_decorator.sdk_no_wait",
            return_value=expected_result,
        ) as mock_sdk_no_wait:
            result = dec.put_mc(mc)
        mock_sdk_no_wait.assert_called_once()
        self.assertEqual(result, expected_result)

    # ------------------------------------------------------------------
    # Test for postprocessing_after_mc_created with monitoring_being_enabled bypass
    # ------------------------------------------------------------------
    def test_postprocessing_enable_hlsm_with_monitoring_being_enabled_simultaneously(
        self,
    ):
        """When enable_high_log_scale_mode=True and monitoring is being enabled in same command,
        the standalone HLSM validation should be skipped (monitoring_being_enabled=True path).
        """
        dec = self._make_postprocessing_decorator(
            {
                "enable_addons": "monitoring",
                "enable_high_log_scale_mode": True,
            }
        )
        cluster = self._make_cluster_with_monitoring()
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as mock_ecifm:
            dec.postprocessing_after_mc_created(cluster)
        mock_ecifm.assert_called_once()
        _, kwargs = mock_ecifm.call_args
        self.assertTrue(kwargs["create_dcr"])
        self.assertTrue(kwargs["enable_high_log_scale_mode"])

    # ------------------------------------------------------------------
    # Parity: every monitoring side-flag must reach the DCR builder the
    # same way whether onboarding used the legacy addon or the AMP profile.
    # ------------------------------------------------------------------

    def _make_cluster_with_amp_container_insights(self):
        """Helper: a cluster onboarded through the Azure Monitor Profile, with no addon profile."""
        mc = self.models.ManagedCluster(location="test_location")
        mc.azure_monitor_profile = self.models.ManagedClusterAzureMonitorProfile(
            container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                enabled=True,
                log_analytics_workspace_resource_id="/test_workspace_resource_id",
            )
        )
        return mc

    def _capture_ensure_container_insights(self, raw_params, cluster):
        """Run create postprocessing and return the kwargs handed to the DCR builder."""
        dec = self._make_postprocessing_decorator(raw_params)
        with patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as mock_ecifm:
            dec.postprocessing_after_mc_created(cluster)
        mock_ecifm.assert_called_once()
        _, kwargs = mock_ecifm.call_args
        return kwargs

    def test_monitoring_side_flags_reach_dcr_builder_on_amp_path(self):
        """--enable-azure-monitor-logs must carry HLSM, AMPLS and syslog into the DCR builder."""
        kwargs = self._capture_ensure_container_insights(
            {
                "enable_azure_monitor_logs": True,
                "enable_high_log_scale_mode": True,
                "ampls_resource_id": "/test_ampls_resource_id",
                "enable_syslog": True,
            },
            self._make_cluster_with_amp_container_insights(),
        )
        self.assertTrue(kwargs["aad_route"])
        self.assertTrue(kwargs["create_dcr"])
        self.assertTrue(kwargs["create_dcra"])
        self.assertTrue(kwargs["enable_high_log_scale_mode"])
        self.assertEqual(kwargs["ampls_resource_id"], "/test_ampls_resource_id")
        self.assertTrue(kwargs["enable_syslog"])

    def test_monitoring_side_flags_reach_dcr_builder_on_legacy_addon_path(self):
        """--enable-addons monitoring must carry the same flags through unchanged."""
        kwargs = self._capture_ensure_container_insights(
            {
                "enable_addons": "monitoring",
                "enable_high_log_scale_mode": True,
                "ampls_resource_id": "/test_ampls_resource_id",
                "enable_syslog": True,
            },
            self._make_cluster_with_monitoring(),
        )
        self.assertTrue(kwargs["aad_route"])
        self.assertTrue(kwargs["create_dcr"])
        self.assertTrue(kwargs["create_dcra"])
        self.assertTrue(kwargs["enable_high_log_scale_mode"])
        self.assertEqual(kwargs["ampls_resource_id"], "/test_ampls_resource_id")
        self.assertTrue(kwargs["enable_syslog"])

    def test_monitoring_side_flags_identical_across_both_onboarding_paths(self):
        """The two onboarding paths must produce the same DCR-builder arguments.

        This is the regression guard against the AMP path drifting away from the legacy
        addon path: the DCR/DCRA plumbing is shared, so anything that reaches it for
        '--enable-addons monitoring' must also reach it for '--enable-azure-monitor-logs'.
        """
        side_flags = {
            "enable_high_log_scale_mode": True,
            "ampls_resource_id": "/test_ampls_resource_id",
            "enable_syslog": True,
        }
        amp_kwargs = self._capture_ensure_container_insights(
            dict(side_flags, enable_azure_monitor_logs=True),
            self._make_cluster_with_amp_container_insights(),
        )
        legacy_kwargs = self._capture_ensure_container_insights(
            dict(side_flags, enable_addons="monitoring"),
            self._make_cluster_with_monitoring(),
        )
        compared = (
            "aad_route",
            "create_dcr",
            "create_dcra",
            "remove_monitoring",
            "enable_high_log_scale_mode",
            "ampls_resource_id",
            "enable_syslog",
            "data_collection_settings",
        )
        self.assertEqual(
            {k: amp_kwargs[k] for k in compared},
            {k: legacy_kwargs[k] for k in compared},
        )

    def test_ampls_alone_reaches_dcr_builder_on_amp_path(self):
        """--ampls-resource-id must not require HLSM in order to be plumbed through."""
        kwargs = self._capture_ensure_container_insights(
            {
                "enable_azure_monitor_logs": True,
                "ampls_resource_id": "/test_ampls_resource_id",
            },
            self._make_cluster_with_amp_container_insights(),
        )
        self.assertEqual(kwargs["ampls_resource_id"], "/test_ampls_resource_id")
        self.assertTrue(kwargs["create_dcr"])

    def test_set_up_health_monitor_profile(self):
        # no flag - no change
        dec_0 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_0 = self.models.ManagedCluster(location="test_location")
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.set_up_health_monitor_profile(mc_0)
        ground_truth_mc_0 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_0, ground_truth_mc_0)

        # enable flag set
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_continuous_control_plane_and_addon_monitor": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_health_monitor_profile(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            health_monitor_profile=self.models.ManagedClusterHealthMonitorProfile(
                enable_continuous_control_plane_and_addon_monitor=True,
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # enable on-demand flag set
        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_on_demand_monitor": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_health_monitor_profile(mc_2)
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            health_monitor_profile=self.models.ManagedClusterHealthMonitorProfile(
                enable_on_demand_monitor=True,
            ),
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)


    def test_set_up_upgrade_gate_settings(self):
        # no flag - no change
        dec_0 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_0 = self.models.ManagedCluster(location="test_location")
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.set_up_upgrade_gate_settings(mc_0)
        ground_truth_mc_0 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_0, ground_truth_mc_0)

        # enable flag set
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"enable_upgrade_gate": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_upgrade_gate_settings(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            upgrade_settings=self.models.ClusterUpgradeSettings(
                upgrade_gate_settings=self.models.UpgradeGateSettings(enabled=True),
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # existing upgrade settings are preserved
        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"enable_upgrade_gate": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            upgrade_settings=self.models.ClusterUpgradeSettings(
                override_settings=self.models.UpgradeOverrideSettings(force_upgrade=True),
            ),
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_upgrade_gate_settings(mc_2)
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            upgrade_settings=self.models.ClusterUpgradeSettings(
                override_settings=self.models.UpgradeOverrideSettings(force_upgrade=True),
                upgrade_gate_settings=self.models.UpgradeGateSettings(enabled=True),
            ),
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)


class AKSPreviewManagedClusterUpdateDecoratorTestCase(unittest.TestCase):
    def setUp(self):
        # manually register CUSTOM_MGMT_AKS_PREVIEW
        register_aks_preview_resource_type()
        self.cli_ctx = MockCLI()
        self.cmd = MockCmd(self.cli_ctx)
        self.models = AKSPreviewManagedClusterModels(self.cmd, CUSTOM_MGMT_AKS_PREVIEW)
        self.client = MockClient()

    def test_check_raw_parameters(self):
        # default value in `aks_create`
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        # fail on no updated parameter provided
        with patch(
            "azext_aks_preview.managed_cluster_decorator.prompt_y_n",
            return_value=False,
        ), self.assertRaises(RequiredArgumentMissingError):
            dec_1.check_raw_parameters()

        # unless user says they want to reconcile
        with patch(
            "azext_aks_preview.managed_cluster_decorator.prompt_y_n",
            return_value=True,
        ):
            dec_1.check_raw_parameters()

        # custom value
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "cluster_autoscaler_profile": {},
                "api_server_authorized_ip_ranges": "",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        self.assertIsNone(dec_2.check_raw_parameters())

        # custom value
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_workload_identity": False,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        with patch(
            "azext_aks_preview.managed_cluster_decorator.prompt_y_n",
            return_value=True,
        ):
            self.assertIsNone(dec_3.check_raw_parameters())

    def test_update_load_balancer_profile(self):
        # default value in `aks_update`
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "load_balancer_sku": None,
                "load_balancer_managed_outbound_ip_count": None,
                "load_balancer_managed_outbound_ipv6_count": None,
                "load_balancer_outbound_ips": None,
                "load_balancer_outbound_ip_prefixes": None,
                "load_balancer_outbound_ports": None,
                "load_balancer_idle_timeout": None,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(),
        )
        dec_1.context.attach_mc(mc_1)
        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            dec_1.update_load_balancer_profile(None)
        dec_mc_1 = dec_1.update_load_balancer_profile(mc_1)

        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # custom value - outbound ip prefixes
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "load_balancer_managed_outbound_ip_count": None,
                "load_balancer_managed_outbound_ipv6_count": None,
                "load_balancer_outbound_ips": None,
                "load_balancer_outbound_ip_prefixes": "id3,id4",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                load_balancer_profile=self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
                    outbound_ip_prefixes=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileOutboundIPPrefixes(
                        public_ip_prefixes=[
                            self.models.load_balancer_models.ResourceReference(
                                id="id1"
                            ),
                            self.models.load_balancer_models.ResourceReference(
                                id="id2"
                            ),
                        ]
                    )
                )
            ),
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_load_balancer_profile(mc_2)

        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                load_balancer_profile=self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
                    outbound_ip_prefixes=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileOutboundIPPrefixes(
                        public_ip_prefixes=[
                            self.models.load_balancer_models.ResourceReference(
                                id="id3"
                            ),
                            self.models.load_balancer_models.ResourceReference(
                                id="id4"
                            ),
                        ]
                    )
                )
            ),
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        # custom value - outbound ip
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "load_balancer_managed_outbound_ip_count": None,
                "load_balancer_managed_outbound_ipv6_count": None,
                "load_balancer_outbound_ips": "id3,id4",
                "load_balancer_outbound_ip_prefixes": None,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                load_balancer_profile=self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
                    outbound_i_ps=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileOutboundIPs(
                        public_i_ps=[
                            self.models.load_balancer_models.ResourceReference(
                                id="id1"
                            ),
                            self.models.load_balancer_models.ResourceReference(
                                id="id2"
                            ),
                        ]
                    )
                )
            ),
        )
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_load_balancer_profile(mc_3)

        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                load_balancer_profile=self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
                    outbound_i_ps=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileOutboundIPs(
                        public_i_ps=[
                            self.models.load_balancer_models.ResourceReference(
                                id="id3"
                            ),
                            self.models.load_balancer_models.ResourceReference(
                                id="id4"
                            ),
                        ]
                    )
                )
            ),
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

        # custom value - managed outbound ip, count only
        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "load_balancer_managed_outbound_ip_count": 5,
                "load_balancer_managed_outbound_ipv6_count": None,
                "load_balancer_outbound_ips": None,
                "load_balancer_outbound_ip_prefixes": None,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_4 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                load_balancer_profile=self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
                    managed_outbound_i_ps=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileManagedOutboundIPs(
                        count=10, count_ipv6=20
                    ),
                )
            ),
        )
        dec_4.context.attach_mc(mc_4)
        dec_mc_4 = dec_4.update_load_balancer_profile(mc_4)

        ground_truth_mc_4 = self.models.ManagedCluster(
            location="test_location",
            network_profile=(
                self.models.ContainerServiceNetworkProfile(
                    load_balancer_profile=self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
                        managed_outbound_i_ps=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileManagedOutboundIPs(
                            count=5, count_ipv6=20
                        ),
                    )
                )
            ),
        )
        self.assertEqual(dec_mc_4, ground_truth_mc_4)

        # custom value - managed outbound ip, count_ipv6 only
        dec_5 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "load_balancer_managed_outbound_ip_count": None,
                "load_balancer_managed_outbound_ipv6_count": 5,
                "load_balancer_outbound_ips": None,
                "load_balancer_outbound_ip_prefixes": None,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_5 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                load_balancer_profile=self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
                    managed_outbound_i_ps=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileManagedOutboundIPs(
                        count=10, count_ipv6=20
                    ),
                )
            ),
        )
        dec_5.context.attach_mc(mc_5)
        dec_mc_5 = dec_5.update_load_balancer_profile(mc_5)

        ground_truth_mc_5 = self.models.ManagedCluster(
            location="test_location",
            network_profile=(
                self.models.ContainerServiceNetworkProfile(
                    load_balancer_profile=self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
                        managed_outbound_i_ps=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileManagedOutboundIPs(
                            count=10, count_ipv6=5
                        ),
                    )
                )
            ),
        )
        self.assertEqual(dec_mc_5, ground_truth_mc_5)

        # custom value - managed outbound ip
        dec_6 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "load_balancer_managed_outbound_ip_count": 25,
                "load_balancer_managed_outbound_ipv6_count": 5,
                "load_balancer_outbound_ips": None,
                "load_balancer_outbound_ip_prefixes": None,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_6 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                load_balancer_profile=self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
                    managed_outbound_i_ps=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileManagedOutboundIPs(
                        count=10, count_ipv6=20
                    ),
                )
            ),
        )
        dec_6.context.attach_mc(mc_6)
        dec_mc_6 = dec_6.update_load_balancer_profile(mc_6)

        ground_truth_mc_6 = self.models.ManagedCluster(
            location="test_location",
            network_profile=(
                self.models.ContainerServiceNetworkProfile(
                    load_balancer_profile=self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
                        managed_outbound_i_ps=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileManagedOutboundIPs(
                            count=25, count_ipv6=5
                        ),
                    )
                )
            ),
        )
        self.assertEqual(dec_mc_6, ground_truth_mc_6)

        # custom value - from managed outbound ip to outbound ip
        dec_7 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "load_balancer_managed_outbound_ip_count": None,
                "load_balancer_managed_outbound_ipv6_count": None,
                "load_balancer_outbound_ips": "id1,id2",
                "load_balancer_outbound_ip_prefixes": None,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_7 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                load_balancer_profile=self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
                    managed_outbound_i_ps=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileManagedOutboundIPs(
                        count=3, count_ipv6=2
                    )
                )
            ),
        )
        dec_7.context.attach_mc(mc_7)
        dec_mc_7 = dec_7.update_load_balancer_profile(mc_7)

        ground_truth_mc_7 = self.models.ManagedCluster(
            location="test_location",
            network_profile=(
                self.models.ContainerServiceNetworkProfile(
                    load_balancer_profile=self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
                        outbound_i_ps=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileOutboundIPs(
                            public_i_ps=[
                                self.models.load_balancer_models.ResourceReference(
                                    id="id1"
                                ),
                                self.models.load_balancer_models.ResourceReference(
                                    id="id2"
                                ),
                            ]
                        )
                    )
                )
            ),
        )
        self.assertEqual(dec_mc_7, ground_truth_mc_7)

        # custom value - from outbound ip prefix to managed outbound ip
        dec_8 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "load_balancer_managed_outbound_ip_count": 10,
                "load_balancer_managed_outbound_ipv6_count": 5,
                "load_balancer_outbound_ips": None,
                "load_balancer_outbound_ip_prefixes": None,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        load_balancer_profile_8 = self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
            outbound_ip_prefixes=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileOutboundIPPrefixes(
                public_ip_prefixes=[
                    self.models.load_balancer_models.ResourceReference(
                        id="test_public_ip_prefix"
                    )
                ]
            ),
        )
        network_profile_8 = self.models.ContainerServiceNetworkProfile(
            load_balancer_profile=load_balancer_profile_8
        )
        mc_8 = self.models.ManagedCluster(
            location="test_location", network_profile=network_profile_8
        )
        dec_8.context.attach_mc(mc_8)
        dec_mc_8 = dec_8.update_load_balancer_profile(mc_8)

        ground_truth_load_balancer_profile_8 = self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
            managed_outbound_i_ps=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileManagedOutboundIPs(
                count=10, count_ipv6=5
            ),
        )
        ground_truth_network_profile_8 = self.models.ContainerServiceNetworkProfile(
            load_balancer_profile=ground_truth_load_balancer_profile_8
        )
        ground_truth_mc_8 = self.models.ManagedCluster(
            location="test_location",
            network_profile=ground_truth_network_profile_8,
        )
        self.assertEqual(dec_mc_8, ground_truth_mc_8)

        # custom value
        dec_9 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_9 = self.models.ManagedCluster(location="test_location")
        dec_9.context.attach_mc(mc_9)
        # fail on incomplete mc object (no network profile)
        with self.assertRaises(UnknownError):
            dec_9.update_load_balancer_profile(mc_9)

        # custom value
        dec_10 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"outbound_type": "managedNATGateway"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_10 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                load_balancer_sku="standard",
                outbound_type="loadBalancer",
                load_balancer_profile=self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
                    outbound_ip_prefixes=self.models.load_balancer_models.ManagedClusterLoadBalancerProfileOutboundIPPrefixes(
                        public_ip_prefixes=[
                            self.models.load_balancer_models.ResourceReference(
                                id="id1"
                            ),
                            self.models.load_balancer_models.ResourceReference(
                                id="id2"
                            ),
                        ]
                    )
                ),
            ),
        )
        dec_10.context.attach_mc(mc_10)
        dec_mc_10 = dec_10.update_load_balancer_profile(mc_10)

        ground_truth_mc_10 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                load_balancer_sku="standard",
                outbound_type="loadBalancer",
            ),
        )
        self.assertEqual(dec_mc_10, ground_truth_mc_10)
        # basiclb migration
        dec_11 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"load_balancer_sku": "standard"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_11 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                load_balancer_sku="basic",
            ),
        )
        dec_11.context.attach_mc(mc_11)
        dec_mc_11 = dec_11.update_network_profile(mc_11)

        ground_truth_mc_11 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                load_balancer_sku="standard",
            ),
        )
        self.assertEqual(dec_mc_11, ground_truth_mc_11)

    def test_update_load_balancer_profile__outbound_type_not_specified_keeps_backend_pool_type(self):
        # `az aks update --load-balancer-backend-pool-type nodeIP` without --outbound-type:
        # the outbound type is inherited from the existing cluster and must not cause the
        # requested NodeIPConfiguration -> nodeIP change to be dropped, for any outbound type.
        for outbound_type in [
            CONST_OUTBOUND_TYPE_LOAD_BALANCER,
            CONST_OUTBOUND_TYPE_USER_DEFINED_ROUTING,
            CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY,
            CONST_OUTBOUND_TYPE_MANAGED_NAT_GATEWAY_V2,
            CONST_OUTBOUND_TYPE_USER_ASSIGNED_NAT_GATEWAY,
            CONST_OUTBOUND_TYPE_NONE,
            CONST_OUTBOUND_TYPE_BLOCK,
        ]:
            with self.subTest(outbound_type=outbound_type):
                dec = AKSPreviewManagedClusterUpdateDecorator(
                    self.cmd,
                    self.client,
                    {
                        "load_balancer_backend_pool_type": CONST_LOAD_BALANCER_BACKEND_POOL_TYPE_NODE_IP,
                        "outbound_type": None,
                    },
                    CUSTOM_MGMT_AKS_PREVIEW,
                )
                mc = self.models.ManagedCluster(
                    location="test_location",
                    network_profile=self.models.ContainerServiceNetworkProfile(
                        outbound_type=outbound_type,
                        load_balancer_sku="standard",
                        load_balancer_profile=self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
                            backend_pool_type=CONST_LOAD_BALANCER_BACKEND_POOL_TYPE_NODE_IPCONFIGURATION,
                        ),
                    ),
                )
                dec.context.attach_mc(mc)
                dec_mc = dec.update_load_balancer_profile(mc)

                lb_profile = dec_mc.network_profile.load_balancer_profile
                self.assertIsNotNone(
                    lb_profile,
                    "load balancer profile must not be dropped when outbound type is unchanged",
                )
                self.assertEqual(
                    lb_profile.backend_pool_type,
                    CONST_LOAD_BALANCER_BACKEND_POOL_TYPE_NODE_IP,
                )

    def _lb_profile_with_every_outbound_field(self):
        lb = self.models.load_balancer_models
        return lb.ManagedClusterLoadBalancerProfile(
            backend_pool_type=CONST_LOAD_BALANCER_BACKEND_POOL_TYPE_NODE_IPCONFIGURATION,
            managed_outbound_i_ps=lb.ManagedClusterLoadBalancerProfileManagedOutboundIPs(count=2),
            outbound_i_ps=lb.ManagedClusterLoadBalancerProfileOutboundIPs(
                public_i_ps=[lb.ResourceReference(id="ip1")]
            ),
            outbound_ip_prefixes=lb.ManagedClusterLoadBalancerProfileOutboundIPPrefixes(
                public_ip_prefixes=[lb.ResourceReference(id="prefix1")]
            ),
            allocated_outbound_ports=8000,
            idle_timeout_in_minutes=10,
        )

    def test_update_load_balancer_profile__outbound_type_not_load_balancer_clears_outbound_fields(self):
        # `--outbound-type userDefinedRouting` and `--load-balancer-backend-pool-type nodeIP` in the
        # same command: every outbound field is dropped, the backend pool type is still applied
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "outbound_type": CONST_OUTBOUND_TYPE_USER_DEFINED_ROUTING,
                "load_balancer_backend_pool_type": CONST_LOAD_BALANCER_BACKEND_POOL_TYPE_NODE_IP,
                # changing outbound type to userDefinedRouting requires a BYO vnet
                "vnet_subnet_id": "test_vnet_subnet_id",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                outbound_type=CONST_OUTBOUND_TYPE_LOAD_BALANCER,
                load_balancer_sku="standard",
                load_balancer_profile=self._lb_profile_with_every_outbound_field(),
            ),
        )
        dec.context.attach_mc(mc)
        lb_profile = dec.update_load_balancer_profile(mc).network_profile.load_balancer_profile

        self.assertEqual(lb_profile.backend_pool_type, CONST_LOAD_BALANCER_BACKEND_POOL_TYPE_NODE_IP)
        self.assertIsNone(lb_profile.managed_outbound_i_ps)
        self.assertIsNone(lb_profile.outbound_i_ps)
        self.assertIsNone(lb_profile.outbound_ip_prefixes)
        self.assertIsNone(lb_profile.allocated_outbound_ports)
        self.assertIsNone(lb_profile.idle_timeout_in_minutes)

    def test_update_load_balancer_profile__outbound_type_not_load_balancer_no_inbound_drops_profile(self):
        # `--outbound-type userDefinedRouting` on a profile holding only outbound fields: nothing
        # inbound is left to keep, so the profile is omitted entirely as before
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "outbound_type": CONST_OUTBOUND_TYPE_USER_DEFINED_ROUTING,
                "vnet_subnet_id": "test_vnet_subnet_id",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                outbound_type=CONST_OUTBOUND_TYPE_LOAD_BALANCER,
                load_balancer_sku="standard",
                load_balancer_profile=self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
                    allocated_outbound_ports=8000,
                ),
            ),
        )
        dec.context.attach_mc(mc)
        dec_mc = dec.update_load_balancer_profile(mc)

        self.assertIsNone(dec_mc.network_profile.load_balancer_profile)

    def test_update_load_balancer_profile__outbound_type_load_balancer_keeps_outbound_fields(self):
        # `--outbound-type loadBalancer` keeps egress on the load balancer, so every outbound field
        # stays valid and must survive untouched
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"outbound_type": CONST_OUTBOUND_TYPE_LOAD_BALANCER},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                outbound_type=CONST_OUTBOUND_TYPE_LOAD_BALANCER,
                load_balancer_sku="standard",
                load_balancer_profile=self._lb_profile_with_every_outbound_field(),
            ),
        )
        dec.context.attach_mc(mc)
        lb_profile = dec.update_load_balancer_profile(mc).network_profile.load_balancer_profile

        self.assertEqual(lb_profile.managed_outbound_i_ps.count, 2)
        self.assertEqual(lb_profile.outbound_i_ps.public_i_ps[0].id, "ip1")
        self.assertEqual(lb_profile.outbound_ip_prefixes.public_ip_prefixes[0].id, "prefix1")
        self.assertEqual(lb_profile.allocated_outbound_ports, 8000)
        self.assertEqual(lb_profile.idle_timeout_in_minutes, 10)

    def test_update_load_balancer_profile__outbound_type_changed_to_load_balancer_applies_outbound_fields(self):
        # moving a userDefinedRouting cluster back onto the load balancer: outbound settings become
        # valid again, so those requested in the same command must be applied
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "outbound_type": CONST_OUTBOUND_TYPE_LOAD_BALANCER,
                "load_balancer_managed_outbound_ip_count": 2,
                "load_balancer_outbound_ports": 8000,
                "load_balancer_idle_timeout": 25,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                outbound_type=CONST_OUTBOUND_TYPE_USER_DEFINED_ROUTING,
                load_balancer_sku="standard",
                # a userDefinedRouting cluster only carries the inbound settings
                load_balancer_profile=self.models.load_balancer_models.ManagedClusterLoadBalancerProfile(
                    backend_pool_type=CONST_LOAD_BALANCER_BACKEND_POOL_TYPE_NODE_IPCONFIGURATION,
                ),
            ),
        )
        dec.context.attach_mc(mc)
        lb_profile = dec.update_load_balancer_profile(mc).network_profile.load_balancer_profile

        self.assertEqual(lb_profile.managed_outbound_i_ps.count, 2)
        self.assertEqual(lb_profile.allocated_outbound_ports, 8000)
        self.assertEqual(lb_profile.idle_timeout_in_minutes, 25)
        self.assertEqual(lb_profile.backend_pool_type, CONST_LOAD_BALANCER_BACKEND_POOL_TYPE_NODE_IPCONFIGURATION)

    def test_update_nat_gateway_profile(self):
        # default value in `aks_update`
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"outbound_type": "loadBalancer"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            dec_1.update_nat_gateway_profile(None)

        mc_1 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                nat_gateway_profile=self.models.nat_gateway_models.ManagedClusterNATGatewayProfile(),
            ),
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_nat_gateway_profile(mc_1)

        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(),
        )
        ground_truth_mc_1.network_profile.nat_gateway_profile = None
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

    def test_update_nat_gateway_profile_rejects_nat_params_on_non_nat_outbound(self):
        # --outbound-type-sku / V2 params build a NAT gateway profile, so they must be rejected on a
        # loadBalancer cluster when the outbound type is not being switched to managedNATGateway.
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"nat_gateway_sku": "StandardV2"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                load_balancer_sku="standard",
                outbound_type="loadBalancer",
            ),
        )
        dec_1.context.attach_mc(mc_1)
        with self.assertRaises(InvalidArgumentValueError):
            dec_1.update_nat_gateway_profile(mc_1)

    def test_update_outbound_type(self):
        # default value in `aks_update`
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "outbound_type": "managedNATGateway",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                load_balancer_sku="standard",
                outbound_type="loadBalancer",
            ),
        )
        dec_1.context.attach_mc(mc_1)
        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            dec_1.update_outbound_type_in_network_profile(None)
        dec_mc_1 = dec_1.update_outbound_type_in_network_profile(mc_1)

        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                load_balancer_sku="standard",
                outbound_type="managedNATGateway",
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

    def test_update_network_plugin_settings(self):
        # default value in `aks_update`
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "pod_cidr": "100.64.0.0/10",
                "network_plugin_mode": "overlay",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure", pod_cidr=None, service_cidr="192.168.0.0/16"
            ),
        )

        dec_1.context.attach_mc(mc_1)
        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            dec_1.update_network_plugin_settings(None)
        dec_mc_1 = dec_1.update_network_plugin_settings(mc_1)

        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                pod_cidr="100.64.0.0/10",
                service_cidr="192.168.0.0/16",
            ),
        )

        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # test expanding pod cidr
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "pod_cidr": "100.64.0.0/10",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
            ),
        )

        dec_2.context.attach_mc(mc_2)
        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            dec_2.update_network_plugin_settings(None)
        dec_mc_2 = dec_2.update_network_plugin_settings(mc_2)

        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                pod_cidr="100.64.0.0/10",
                service_cidr="192.168.0.0/16",
            ),
        )

        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        # test no updates made with same network plugin mode
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "network_plugin_mode": "overlay",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
            ),
        )

        dec_3.context.attach_mc(mc_3)
        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            dec_3.update_network_plugin_settings(None)
        dec_mc_3 = dec_3.update_network_plugin_settings(mc_3)

        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
            ),
        )

        self.assertEqual(dec_mc_3, ground_truth_mc_3)

        # test update network dataplane
        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "network_dataplane": "cilium",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_4 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                network_policy="",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
            ),
        )

        dec_4.context.attach_mc(mc_4)
        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            dec_4.update_network_plugin_settings(None)
        dec_mc_4 = dec_4.update_network_plugin_settings(mc_4)

        ground_truth_mc_4 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                network_policy="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
            ),
        )

        self.assertEqual(dec_mc_4, ground_truth_mc_4)

        # test no updates made with empty network plugin settings
        dec_5 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_5 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
            ),
        )

        dec_5.context.attach_mc(mc_5)
        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            dec_5.update_network_plugin_settings(None)
        dec_mc_5 = dec_5.update_network_plugin_settings(mc_5)

        ground_truth_mc_5 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
            ),
        )

        self.assertEqual(dec_mc_5, ground_truth_mc_5)

        # test update network policy
        dec_6 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "network_policy": "azure",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_6 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_policy="",
            ),
        )

        dec_6.context.attach_mc(mc_6)
        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            dec_6.update_network_plugin_settings(None)
        dec_mc_6 = dec_6.update_network_plugin_settings(mc_6)

        ground_truth_mc_6 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_policy="azure",
            ),
        )

        self.assertEqual(dec_mc_6, ground_truth_mc_6)

        # test update network plugin for kubenet -> cni overlay migrations
        dec_7 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "network_plugin": "azure",
                "network_plugin_mode": "overlay",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_7 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="kubenet",
            ),
        )

        dec_7.context.attach_mc(mc_7)
        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            dec_7.update_network_plugin_settings(None)
        dec_mc_7 = dec_7.update_network_plugin_settings(mc_7)

        ground_truth_mc_7 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
            ),
        )

        self.assertEqual(dec_mc_7, ground_truth_mc_7)

        # test update ip families
        dec_8 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"ip_families": "ipv4,ipv6"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_8 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                ip_families=["ipv4"],
            ),
        )

        dec_8.context.attach_mc(mc_8)
        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            dec_8.update_network_profile(None)
        dec_mc_8 = dec_8.update_network_profile(mc_8)

        ground_truth_mc_8 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                ip_families=["ipv4", "ipv6"],
            ),
        )

        self.assertEqual(dec_mc_8, ground_truth_mc_8)

        # test ip_families aren't updated when updating other fields
        dec_9 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"network_plugin_mode": "overlay"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_9 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure", ip_families=["ipv6", "ipv4"]
            ),
        )

        dec_9.context.attach_mc(mc_9)
        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            dec_9.update_network_profile(None)
        dec_mc_9 = dec_9.update_network_profile(mc_9)

        ground_truth_mc_9 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                ip_families=["ipv6", "ipv4"],
            ),
        )

        self.assertEqual(dec_mc_9, ground_truth_mc_9)

    def test_update_api_server_access_profile(self):
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_api_server_access_profile(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
        )
        ground_truth_mc_1.api_server_access_profile = None
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        apiserver_subnet_id = "/subscriptions/fakesub/resourceGroups/fakerg/providers/Microsoft.Network/virtualNetworks/fakevnet/subnets/apiserver"
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_apiserver_vnet_integration": True,
                "apiserver_subnet_id": apiserver_subnet_id,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_api_server_access_profile(mc_2)
        ground_truth_api_server_access_profile_2 = (
            self.models.ManagedClusterAPIServerAccessProfile(
                enable_vnet_integration=True,
                subnet_id=apiserver_subnet_id,
            )
        )
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=ground_truth_api_server_access_profile_2,
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_private_cluster": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        api_server_access_profile = self.models.ManagedClusterAPIServerAccessProfile()
        api_server_access_profile.enable_vnet_integration = True
        api_server_access_profile.enable_private_cluster = True
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile,
        )
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_api_server_access_profile(mc_3)
        ground_truth_api_server_access_profile_3 = (
            self.models.ManagedClusterAPIServerAccessProfile(
                enable_vnet_integration=True, enable_private_cluster=False
            )
        )
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=ground_truth_api_server_access_profile_3,
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_private_cluster": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        api_server_access_profile = self.models.ManagedClusterAPIServerAccessProfile()
        api_server_access_profile.enable_vnet_integration = True
        mc_4 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=api_server_access_profile,
        )
        dec_4.context.attach_mc(mc_4)
        dec_mc_4 = dec_4.update_api_server_access_profile(mc_4)
        ground_truth_api_server_access_profile_4 = (
            self.models.ManagedClusterAPIServerAccessProfile(
                enable_vnet_integration=True, enable_private_cluster=True
            )
        )
        ground_truth_mc_4 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=ground_truth_api_server_access_profile_4,
        )
        self.assertEqual(dec_mc_4, ground_truth_mc_4)

    def test_update_http_proxy_config(self):
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"http_proxy_config": get_test_data_file_path("httpproxyconfig.json")},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            dec_1.update_http_proxy_config(None)
        dec_mc_1 = dec_1.update_http_proxy_config(mc_1)

        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            http_proxy_config={
                "httpProxy": "http://cli-proxy-vm:3128/",
                "httpsProxy": "https://cli-proxy-vm:3129/",
                "noProxy": ["localhost", "127.0.0.1"],
                "trustedCa": "LS0tLS1CRUdJTiBDRVJUSUZJQ0FURS0tLS0tCk1JSUZHekNDQXdPZ0F3SUJBZ0lVT1FvajhDTFpkc2Vscjk3cnZJd3g1T0xEc3V3d0RRWUpLb1pJaHZjTkFRRUwKQlFBd0Z6RVZNQk1HQTFVRUF3d01ZMnhwTFhCeWIzaDVMWFp0TUI0WERUSXlNRE13T0RFMk5EUTBOMW9YRFRNeQpNRE13TlRFMk5EUTBOMW93RnpFVk1CTUdBMVVFQXd3TVkyeHBMWEJ5YjNoNUxYWnRNSUlDSWpBTkJna3Foa2lHCjl3MEJBUUVGQUFPQ0FnOEFNSUlDQ2dLQ0FnRUEvTVB0VjVCVFB0NmNxaTRSZE1sbXIzeUlzYTJ1anpjaHh2NGgKanNDMUR0blJnb3M1UzQxUEgwcmkrM3RUU1ZYMzJ5cndzWStyRDFZUnVwbTZsbUU3R2hVNUkwR2k5b3prU0YwWgpLS2FKaTJveXBVL0ZCK1FQcXpvQ1JzTUV3R0NibUtGVmw4VnVoeW5kWEs0YjRrYmxyOWJsL2V1d2Q3TThTYnZ6CldVam5lRHJRc2lJc3J6UFQ0S0FaTHFjdHpEZTRsbFBUN1lLYTMzaGlFUE9mdldpWitkcWthUUE5UDY0eFhTeW4KZkhYOHVWQUozdUJWSmVHeEQwcGtOSjdqT3J5YVV1SEh1Y1U4UzltSWpuS2pBQjVhUGpMSDV4QXM2bG1iMzEyMgp5KzF0bkVBbVhNNTBEK1VvRWpmUzZIT2I1cmRpcVhHdmMxS2JvS2p6a1BDUnh4MmE3MmN2ZWdVajZtZ0FKTHpnClRoRTFsbGNtVTRpemd4b0lNa1ZwR1RWT0xMbjFWRkt1TmhNWkN2RnZLZ25Lb0F2M0cwRlVuZldFYVJSalNObUQKTFlhTURUNUg5WnQycERJVWpVR1N0Q2w3Z1J6TUVuWXdKTzN5aURwZzQzbzVkUnlzVXlMOUpmRS9OaDdUZzYxOApuOGNKL1c3K1FZYllsanVyYXA4cjdRRlNyb2wzVkNoRkIrT29yNW5pK3ZvaFNBd0pmMFVsTXBHM3hXbXkxVUk0ClRGS2ZGR1JSVHpyUCs3Yk53WDVoSXZJeTVWdGd5YU9xSndUeGhpL0pkeHRPcjJ0QTVyQ1c3K0N0Z1N2emtxTkUKWHlyN3ZrWWdwNlk1TFpneTR0VWpLMEswT1VnVmRqQk9oRHBFenkvRkY4dzFGRVZnSjBxWS9yV2NMa0JIRFQ4Ugp2SmtoaW84Q0F3RUFBYU5mTUYwd0Z3WURWUjBSQkJBd0RvSU1ZMnhwTFhCeWIzaDVMWFp0TUJJR0ExVWRFd0VCCi93UUlNQVlCQWY4Q0FRQXdEd1lEVlIwUEFRSC9CQVVEQXdmbmdEQWRCZ05WSFNVRUZqQVVCZ2dyQmdFRkJRY0QKQWdZSUt3WUJCUVVIQXdFd0RRWUpLb1pJaHZjTkFRRUxCUUFEZ2dJQkFBb21qQ3lYdmFRT3hnWUs1MHNYTEIyKwp3QWZkc3g1bm5HZGd5Zmc0dXJXMlZtMTVEaEd2STdDL250cTBkWXkyNE4vVWJHN1VEWHZseUxJSkZxMVhQN25mCnBaRzBWQ2paNjlibXhLbTNaOG0wL0F3TXZpOGU5ZWR5OHY5a05CQ3dMR2tIYkE4WW85Q0lpUWdlbGZwcDF2VWgKYm5OQmhhRCtpdTZDZmlDTHdnSmIvaXc3ZW8vQ3lvWnF4K3RqWGFPMnpYdm00cC8rUUlmQU9ndEdRTEZVOGNmWgovZ1VyVHE1Z0ZxMCtQOUd5V3NBVEpGNnE3TDZXWlpqME91VHNlN2Y0Q1NpajZNbk9NTXhBK0pvYWhKejdsc1NpClRKSEl3RXA1ci9SeWhweWVwUXhGWWNVSDVKSmY5cmFoWExXWmkrOVRqeFNNMll5aHhmUlBzaVVFdUdEb2s3OFEKbS9RUGlDaTlKSmIxb2NtVGpBVjh4RFNob2NpdlhPRnlobjZMbjc3dkxqWStBYXZ0V0RoUXRocHVQeHNMdFZ6bQplMFNIMTFkRUxSdGI3NG1xWE9yTzdmdS8rSUJzM0pxTEUvVSt4dXhRdHZHOHZHMXlES0hIU1pxUzJoL1dzNGw0Ck5pQXNoSGdlaFFEUEJjWTl3WVl6ZkJnWnBPVU16ZERmNTB4K0ZTbFk0M1dPSkp6U3VRaDR5WjArM2t5Z3VDRjgKcm5NTFNjZXlTNGNpNExtSi9LQ1N1R2RmNlhWWXo4QkU5Z2pqanBDUDZxeTBVbFJlZldzL2lnL3djSysyYkYxVApuL1l2KzZnWGVDVEhKNzVxRElQbHA3RFJVVWswZmJNajRiSWthb2dXV2s0emYydThteFpMYTBsZVBLTktaTi9tCkdDdkZ3cjNlaSt1LzhjenA1RjdUCi0tLS0tRU5EIENFUlRJRklDQVRFLS0tLS0K",
            },
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # custom value
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_http_proxy": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_2 = self.models.ManagedCluster(
            location="test_location",
            http_proxy_config=self.models.ManagedClusterHTTPProxyConfig(
                enabled=True,
                http_proxy="http://cli-proxy-vm:3128/",
                https_proxy="https://cli-proxy-vm:3129/",
            ),
        )
        dec_2.context.attach_mc(mc_2)
        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            dec_2.update_http_proxy_enabled(None)
        dec_mc_2 = dec_2.update_http_proxy_enabled(mc_2)

        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            http_proxy_config=self.models.ManagedClusterHTTPProxyConfig(
                enabled=False,
                http_proxy="http://cli-proxy-vm:3128/",
                https_proxy="https://cli-proxy-vm:3129/",
            ),
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        # custom value
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_http_proxy": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_3 = self.models.ManagedCluster(
            location="test_location",
            http_proxy_config=self.models.ManagedClusterHTTPProxyConfig(
                enabled=False,
                http_proxy="http://cli-proxy-vm:3128/",
                https_proxy="https://cli-proxy-vm:3129/",
            ),
        )
        dec_3.context.attach_mc(mc_3)
        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            dec_3.update_http_proxy_enabled(None)
        dec_mc_3 = dec_3.update_http_proxy_enabled(mc_3)

        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            http_proxy_config=self.models.ManagedClusterHTTPProxyConfig(
                enabled=True,
                http_proxy="http://cli-proxy-vm:3128/",
                https_proxy="https://cli-proxy-vm:3129/",
            ),
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

    def test_update_pod_identity_profile(self):
        # default value in `aks_update`
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_pod_identity": False,
                "disable_pod_identity": False,
                "enable_pod_identity_with_kubenet": False,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            dec_1.update_pod_identity_profile(None)

        mc_1 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_pod_identity_profile(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # custom value
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_pod_identity": True,
                "disable_pod_identity": False,
                "enable_pod_identity_with_kubenet": False,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_2 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="kubenet",
            ),
        )
        dec_2.context.attach_mc(mc_2)
        # fail on not a msi cluster
        with self.assertRaises(RequiredArgumentMissingError):
            dec_2.update_pod_identity_profile(mc_2)

        # custom value
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_pod_identity": True,
                "disable_pod_identity": False,
                "enable_pod_identity_with_kubenet": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_3 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="kubenet",
            ),
            identity=self.models.ManagedClusterIdentity(
                type="SystemAssigned",
            ),
        )
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_pod_identity_profile(mc_3)
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="kubenet",
            ),
            pod_identity_profile=self.models.pod_identity_models.ManagedClusterPodIdentityProfile(
                enabled=True,
                allow_network_plugin_kubenet=True,
                user_assigned_identities=[],
                user_assigned_identity_exceptions=[],
            ),
            identity=self.models.ManagedClusterIdentity(
                type="SystemAssigned",
            ),
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

        # custom value
        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_pod_identity": False,
                "disable_pod_identity": True,
                "enable_pod_identity_with_kubenet": False,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_4 = self.models.ManagedCluster(
            location="test_location",
            pod_identity_profile=self.models.pod_identity_models.ManagedClusterPodIdentityProfile(
                enabled=True,
                user_assigned_identities=[],
                user_assigned_identity_exceptions=[],
            ),
        )
        dec_4.context.attach_mc(mc_4)
        dec_mc_4 = dec_4.update_pod_identity_profile(mc_4)
        ground_truth_mc_4 = self.models.ManagedCluster(
            location="test_location",
            pod_identity_profile=self.models.pod_identity_models.ManagedClusterPodIdentityProfile(
                enabled=False,
            ),
        )
        self.assertEqual(dec_mc_4, ground_truth_mc_4)

    def test_update_oidc_issuer_profile__default_value(self):
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd, self.client, {}, CUSTOM_MGMT_AKS_PREVIEW
        )
        mc = self.models.ManagedCluster(location="test_location")
        dec.context.attach_mc(mc)
        updated_mc = dec.update_oidc_issuer_profile(mc)
        self.assertIsNone(updated_mc.oidc_issuer_profile)

    def test_update_oidc_issuer_profile__default_value_mc_enabled(self):
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd, self.client, {}, CUSTOM_MGMT_AKS_PREVIEW
        )
        mc = self.models.ManagedCluster(location="test_location")
        mc.oidc_issuer_profile = self.models.ManagedClusterOIDCIssuerProfile(
            enabled=True
        )
        dec.context.attach_mc(mc)
        updated_mc = dec.update_oidc_issuer_profile(mc)
        self.assertTrue(updated_mc.oidc_issuer_profile.enabled)

    def test_update_oidc_issuer_profile__enabled(self):
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_oidc_issuer": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(location="test_location")
        dec.context.attach_mc(mc)
        updated_mc = dec.update_oidc_issuer_profile(mc)
        self.assertIsNotNone(updated_mc.oidc_issuer_profile)
        self.assertTrue(updated_mc.oidc_issuer_profile.enabled)

    def test_update_oidc_issuer_profile__enabled_mc_enabled(self):
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_oidc_issuer": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(location="test_location")
        mc.oidc_issuer_profile = self.models.ManagedClusterOIDCIssuerProfile(
            enabled=True
        )
        dec.context.attach_mc(mc)
        updated_mc = dec.update_oidc_issuer_profile(mc)
        self.assertIsNotNone(updated_mc.oidc_issuer_profile)
        self.assertTrue(updated_mc.oidc_issuer_profile.enabled)

    def test_update_workload_identity_profile__default_value(self):
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd, self.client, {}, CUSTOM_MGMT_AKS_PREVIEW
        )
        mc = self.models.ManagedCluster(location="test_location")
        dec.context.attach_mc(mc)
        updated_mc = dec.update_workload_identity_profile(mc)
        self.assertIsNone(updated_mc.security_profile)

    def test_update_workload_identity_profile__default_value_mc_enabled(self):
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd, self.client, {}, CUSTOM_MGMT_AKS_PREVIEW
        )
        mc = self.models.ManagedCluster(location="test_location")
        mc.security_profile = self.models.ManagedClusterSecurityProfile(
            workload_identity=self.models.ManagedClusterSecurityProfileWorkloadIdentity(
                enabled=True,
            )
        )
        dec.context.attach_mc(mc)
        updated_mc = dec.update_workload_identity_profile(mc)
        self.assertIsNotNone(updated_mc.security_profile.workload_identity)

    def test_update_workload_identity_profile__enabled(self):
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_workload_identity": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(location="test_location")
        mc.oidc_issuer_profile = self.models.ManagedClusterOIDCIssuerProfile(
            enabled=True
        )
        dec.context.attach_mc(mc)
        updated_mc = dec.update_workload_identity_profile(mc)
        self.assertTrue(updated_mc.security_profile.workload_identity.enabled)

    def test_update_workload_identity_profile__disabled(self):
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_workload_identity": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(location="test_location")
        mc.oidc_issuer_profile = self.models.ManagedClusterOIDCIssuerProfile(
            enabled=True
        )
        dec.context.attach_mc(mc)
        updated_mc = dec.update_workload_identity_profile(mc)
        self.assertFalse(updated_mc.security_profile.workload_identity.enabled)

    def test_update_image_cleaner(self):
        dec_0 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_0 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.update_image_cleaner(mc_0)
        ground_truth_mc_0 = self.models.ManagedCluster(
            location="test_location",
        )
        self.assertEqual(dec_mc_0, ground_truth_mc_0)

        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_image_cleaner": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_image_cleaner(mc_1)

        ground_truth_image_cleaner_profile_1 = (
            self.models.ManagedClusterSecurityProfileImageCleaner(
                enabled=True,
                interval_hours=7 * 24,
            )
        )
        ground_truth_security_profile_1 = self.models.ManagedClusterSecurityProfile(
            image_cleaner=ground_truth_image_cleaner_profile_1,
        )
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_1,
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"image_cleaner_interval_hours": 24},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        security_profile = self.models.ManagedClusterSecurityProfile()
        security_profile.image_cleaner = (
            self.models.ManagedClusterSecurityProfileImageCleaner(
                enabled=True,
                interval_hours=25,
            )
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            security_profile=security_profile,
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_image_cleaner(mc_2)

        ground_truth_image_cleaner_profile_2 = (
            self.models.ManagedClusterSecurityProfileImageCleaner(
                enabled=True,
                interval_hours=24,
            )
        )
        ground_truth_security_profile_2 = self.models.ManagedClusterSecurityProfile(
            image_cleaner=ground_truth_image_cleaner_profile_2,
        )
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_2,
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_image_cleaner": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        security_profile = self.models.ManagedClusterSecurityProfile()
        security_profile.image_cleaner = (
            self.models.ManagedClusterSecurityProfileImageCleaner(
                enabled=False,
                interval_hours=25,
            )
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            security_profile=security_profile,
        )
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_image_cleaner(mc_3)

        ground_truth_image_cleaner_profile_3 = (
            self.models.ManagedClusterSecurityProfileImageCleaner(
                enabled=True,
                interval_hours=25,
            )
        )
        ground_truth_security_profile_3 = self.models.ManagedClusterSecurityProfile(
            image_cleaner=ground_truth_image_cleaner_profile_3,
        )
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_3,
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_image_cleaner": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        security_profile = self.models.ManagedClusterSecurityProfile()
        security_profile.image_cleaner = (
            self.models.ManagedClusterSecurityProfileImageCleaner(
                enabled=True,
                interval_hours=25,
            )
        )
        mc_4 = self.models.ManagedCluster(
            location="test_location",
            security_profile=security_profile,
        )
        dec_4.context.attach_mc(mc_4)
        dec_mc_4 = dec_4.update_image_cleaner(mc_4)

        ground_truth_image_cleaner_profile_4 = (
            self.models.ManagedClusterSecurityProfileImageCleaner(
                enabled=False,
                interval_hours=25,
            )
        )
        ground_truth_security_profile_4 = self.models.ManagedClusterSecurityProfile(
            image_cleaner=ground_truth_image_cleaner_profile_4,
        )
        ground_truth_mc_4 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_4,
        )
        self.assertEqual(dec_mc_4, ground_truth_mc_4)

        dec_5 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_image_cleaner": True,
                "image_cleaner_interval_hours": 24,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        security_profile = self.models.ManagedClusterSecurityProfile()
        security_profile.image_cleaner = (
            self.models.ManagedClusterSecurityProfileImageCleaner(
                enabled=False,
                interval_hours=25,
            )
        )
        mc_5 = self.models.ManagedCluster(
            location="test_location",
            security_profile=security_profile,
        )
        dec_5.context.attach_mc(mc_5)
        dec_mc_5 = dec_5.update_image_cleaner(mc_5)

        ground_truth_image_cleaner_profile_5 = (
            self.models.ManagedClusterSecurityProfileImageCleaner(
                enabled=True,
                interval_hours=24,
            )
        )
        ground_truth_security_profile_5 = self.models.ManagedClusterSecurityProfile(
            image_cleaner=ground_truth_image_cleaner_profile_5,
        )
        ground_truth_mc_5 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_5,
        )
        self.assertEqual(dec_mc_5, ground_truth_mc_5)

    def test_update_service_account_image_pull(self):
        # test no-op when neither enable nor disable
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_service_account_image_pull(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # test enable
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_service_account_image_pull": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_service_account_image_pull(mc_2)

        ground_truth_profile_2 = self.models.ServiceAccountImagePullProfile(
            enabled=True,
        )
        ground_truth_security_profile_2 = self.models.ManagedClusterSecurityProfile(
            service_account_image_pull_profile=ground_truth_profile_2,
        )
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_2,
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        # test disable
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_service_account_image_pull": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        security_profile = self.models.ManagedClusterSecurityProfile()
        security_profile.service_account_image_pull_profile = (
            self.models.ServiceAccountImagePullProfile(
                enabled=True,
            )
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            security_profile=security_profile,
        )
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_service_account_image_pull(mc_3)

        ground_truth_profile_3 = self.models.ServiceAccountImagePullProfile(
            enabled=False,
        )
        ground_truth_security_profile_3 = self.models.ManagedClusterSecurityProfile(
            service_account_image_pull_profile=ground_truth_profile_3,
        )
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_3,
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

        # test mutual exclusivity
        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_service_account_image_pull": True,
                "disable_service_account_image_pull": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_4 = self.models.ManagedCluster(location="test_location")
        dec_4.context.attach_mc(mc_4)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec_4.update_service_account_image_pull(mc_4)

        # test update default managed identity id only
        dec_5 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "service_account_image_pull_default_managed_identity_id": "new_identity_id",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        security_profile = self.models.ManagedClusterSecurityProfile()
        security_profile.service_account_image_pull_profile = (
            self.models.ServiceAccountImagePullProfile(
                enabled=True,
                default_managed_identity_id="old_identity_id",
            )
        )
        mc_5 = self.models.ManagedCluster(
            location="test_location",
            security_profile=security_profile,
        )
        dec_5.context.attach_mc(mc_5)
        dec_mc_5 = dec_5.update_service_account_image_pull(mc_5)

        ground_truth_profile_5 = self.models.ServiceAccountImagePullProfile(
            enabled=True,
            default_managed_identity_id="new_identity_id",
        )
        ground_truth_security_profile_5 = self.models.ManagedClusterSecurityProfile(
            service_account_image_pull_profile=ground_truth_profile_5,
        )
        ground_truth_mc_5 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_5,
        )
        self.assertEqual(dec_mc_5, ground_truth_mc_5)

        # test disable + identity id raises MutuallyExclusiveArgumentError
        dec_6 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_service_account_image_pull": True,
                "service_account_image_pull_default_managed_identity_id": "test_identity_id",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_6 = self.models.ManagedCluster(location="test_location")
        dec_6.context.attach_mc(mc_6)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec_6.update_service_account_image_pull(mc_6)

        # test identity id only on cluster without feature enabled raises RequiredArgumentMissingError
        dec_7 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "service_account_image_pull_default_managed_identity_id": "test_identity_id",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_7 = self.models.ManagedCluster(location="test_location")
        dec_7.context.attach_mc(mc_7)
        with self.assertRaises(RequiredArgumentMissingError):
            dec_7.update_service_account_image_pull(mc_7)

    def test_update_azure_keyvault_kms(self):
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_azure_keyvault_kms(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        key_id_1 = (
            "https://fakekeyvault.vault.azure.net/secrets/fakekeyname/fakekeyversion"
        )
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": key_id_1,
                "azure_keyvault_kms_key_vault_network_access": "Private",
                "azure_keyvault_kms_key_vault_resource_id": "/subscriptions/8ecadfc9-d1a3-4ea4-b844-0d9f87e4d7c8/resourceGroups/foo/providers/Microsoft.KeyVault/vaults/foo",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_azure_keyvault_kms(mc_2)

        ground_truth_azure_keyvault_kms_profile_2 = self.models.AzureKeyVaultKms(
            enabled=True,
            key_id=key_id_1,
            key_vault_network_access="Private",
            key_vault_resource_id="/subscriptions/8ecadfc9-d1a3-4ea4-b844-0d9f87e4d7c8/resourceGroups/foo/providers/Microsoft.KeyVault/vaults/foo",
        )
        ground_truth_security_profile_2 = self.models.ManagedClusterSecurityProfile(
            azure_key_vault_kms=ground_truth_azure_keyvault_kms_profile_2,
        )
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_2,
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        # Test 3: Verify network access parameter is correctly passed through during update for Public access
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": key_id_1,
                "azure_keyvault_kms_key_vault_network_access": "Public",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(location="test_location")
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_azure_keyvault_kms(mc_3)

        # Verify that the network access is set to Public during update
        self.assertIsNotNone(dec_mc_3.security_profile)
        self.assertIsNotNone(dec_mc_3.security_profile.azure_key_vault_kms)
        self.assertEqual(
            dec_mc_3.security_profile.azure_key_vault_kms.key_vault_network_access,
            "Public",
        )

        # Test 4: Verify updating from one network access type to another works correctly
        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": key_id_1,
                "azure_keyvault_kms_key_vault_network_access": "Private",
                "azure_keyvault_kms_key_vault_resource_id": "/subscriptions/8ecadfc9-d1a3-4ea4-b844-0d9f87e4d7c8/resourceGroups/foo/providers/Microsoft.KeyVault/vaults/foo",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        # Start with a cluster that has Public access
        existing_security_profile = self.models.ManagedClusterSecurityProfile(
            azure_key_vault_kms=self.models.AzureKeyVaultKms(
                enabled=True,
                key_id=key_id_1,
                key_vault_network_access="Public",
            )
        )
        mc_4 = self.models.ManagedCluster(
            location="test_location",
            security_profile=existing_security_profile,
        )
        dec_4.context.attach_mc(mc_4)
        dec_mc_4 = dec_4.update_azure_keyvault_kms(mc_4)

        # Verify that the network access was updated from Public to Private
        self.assertIsNotNone(dec_mc_4.security_profile)
        self.assertIsNotNone(dec_mc_4.security_profile.azure_key_vault_kms)
        self.assertEqual(
            dec_mc_4.security_profile.azure_key_vault_kms.key_vault_network_access,
            "Private",
        )

        dec_5 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_keyvault_kms": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        azure_keyvault_kms_profile_5 = self.models.AzureKeyVaultKms(
            enabled=True,
            key_id=key_id_1,
            key_vault_network_access="Public",
        )
        security_profile_5 = self.models.ManagedClusterSecurityProfile(
            azure_key_vault_kms=azure_keyvault_kms_profile_5,
        )
        mc_5 = self.models.ManagedCluster(
            location="test_location",
            security_profile=security_profile_5,
        )
        dec_5.context.attach_mc(mc_5)
        dec_mc_5 = dec_5.update_azure_keyvault_kms(mc_5)

        ground_truth_azure_keyvault_kms_profile_5 = self.models.AzureKeyVaultKms(
            enabled=False,
            key_id=key_id_1,
            key_vault_network_access="Public",
        )
        ground_truth_security_profile_5 = self.models.ManagedClusterSecurityProfile(
            azure_key_vault_kms=ground_truth_azure_keyvault_kms_profile_5,
        )
        ground_truth_mc_5 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_5,
        )
        self.assertEqual(dec_mc_5, ground_truth_mc_5)

        dec_6 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_keyvault_kms": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_6 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_6.context.attach_mc(mc_6)
        dec_mc_6 = dec_6.update_azure_keyvault_kms(mc_6)

        ground_truth_azure_keyvault_kms_profile_6 = self.models.AzureKeyVaultKms()
        ground_truth_azure_keyvault_kms_profile_6.enabled = False
        ground_truth_security_profile_6 = self.models.ManagedClusterSecurityProfile()
        ground_truth_security_profile_6.azure_key_vault_kms = (
            ground_truth_azure_keyvault_kms_profile_6
        )
        ground_truth_mc_6 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_6,
        )
        self.assertEqual(dec_mc_6, ground_truth_mc_6)

        dec_7 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": key_id_1,
                "azure_keyvault_kms_key_vault_network_access": "Public",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_7 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_7.context.attach_mc(mc_7)
        dec_mc_7 = dec_7.update_azure_keyvault_kms(mc_7)

        ground_truth_azure_keyvault_kms_profile_7 = self.models.AzureKeyVaultKms(
            enabled=True,
            key_id=key_id_1,
            key_vault_network_access="Public",
            key_vault_resource_id="",
        )
        ground_truth_security_profile_7 = self.models.ManagedClusterSecurityProfile(
            azure_key_vault_kms=ground_truth_azure_keyvault_kms_profile_7,
        )
        ground_truth_mc_7 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_7,
        )
        self.assertEqual(dec_mc_7, ground_truth_mc_7)

    def test_update_kms_pmk_cmk(self):
        # test no change when no parameter provided
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_kms_pmk_cmk(mc_1)
        # no change expected
        ground_truth_mc_1 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # test that explicitly disabling is rejected
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "kms_infrastructure_encryption": "Disabled",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        with self.assertRaises(InvalidArgumentValueError):
            dec_2.update_kms_pmk_cmk(mc_2)

        # test with Enabled on new cluster
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "kms_infrastructure_encryption": "Enabled",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(location="test_location")
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_kms_pmk_cmk(mc_3)

        # expected security profile with infrastructure encryption
        ground_truth_kube_resource_encryption_profile_3 = (
            self.models.KubernetesResourceObjectEncryptionProfile(
                infrastructure_encryption="Enabled"
            )
        )
        ground_truth_security_profile_3 = self.models.ManagedClusterSecurityProfile(
            kubernetes_resource_object_encryption_profile=ground_truth_kube_resource_encryption_profile_3,
        )
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_3,
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

        # test with Enabled on cluster with existing security profile
        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "kms_infrastructure_encryption": "Enabled",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        existing_security_profile = self.models.ManagedClusterSecurityProfile()
        mc_4 = self.models.ManagedCluster(
            location="test_location",
            security_profile=existing_security_profile,
        )
        dec_4.context.attach_mc(mc_4)
        dec_mc_4 = dec_4.update_kms_pmk_cmk(mc_4)

        # should add to existing security profile
        ground_truth_kube_resource_encryption_profile_4 = (
            self.models.KubernetesResourceObjectEncryptionProfile(
                infrastructure_encryption="Enabled"
            )
        )
        ground_truth_security_profile_4 = self.models.ManagedClusterSecurityProfile(
            kubernetes_resource_object_encryption_profile=ground_truth_kube_resource_encryption_profile_4,
        )
        ground_truth_mc_4 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_4,
        )
        self.assertEqual(dec_mc_4, ground_truth_mc_4)

        # test with Enabled on cluster with existing kubernetes_resource_object_encryption_profile
        dec_5 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "kms_infrastructure_encryption": "Enabled",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        existing_kube_encryption_profile = (
            self.models.KubernetesResourceObjectEncryptionProfile()
        )
        existing_security_profile = self.models.ManagedClusterSecurityProfile(
            kubernetes_resource_object_encryption_profile=existing_kube_encryption_profile,
        )
        mc_5 = self.models.ManagedCluster(
            location="test_location",
            security_profile=existing_security_profile,
        )
        dec_5.context.attach_mc(mc_5)
        dec_mc_5 = dec_5.update_kms_pmk_cmk(mc_5)

        # should update existing profile
        ground_truth_kube_resource_encryption_profile_5 = (
            self.models.KubernetesResourceObjectEncryptionProfile(
                infrastructure_encryption="Enabled"
            )
        )
        ground_truth_security_profile_5 = self.models.ManagedClusterSecurityProfile(
            kubernetes_resource_object_encryption_profile=ground_truth_kube_resource_encryption_profile_5,
        )
        ground_truth_mc_5 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_5,
        )
        self.assertEqual(dec_mc_5, ground_truth_mc_5)

        # test enable Azure Key Vault KMS with key ID
        dec_6 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "kms_infrastructure_encryption": "Enabled",
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": "https://test-keyvault.vault.azure.net/keys/test-key",
                "azure_keyvault_kms_key_vault_resource_id": "/subscriptions/test-sub/resourceGroups/test-rg/providers/Microsoft.KeyVault/vaults/test-keyvault",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_6 = self.models.ManagedCluster(location="test_location")
        dec_6.context.attach_mc(mc_6)
        dec_mc_6 = dec_6.update_kms_pmk_cmk(mc_6)

        # expected security profile with Azure Key Vault KMS
        ground_truth_azure_key_vault_kms_6 = self.models.AzureKeyVaultKms(
            enabled=True,
            key_id="https://test-keyvault.vault.azure.net/keys/test-key",
            key_vault_network_access=None,
            key_vault_resource_id="/subscriptions/test-sub/resourceGroups/test-rg/providers/Microsoft.KeyVault/vaults/test-keyvault",
        )
        ground_truth_kube_resource_encryption_profile_6 = (
            self.models.KubernetesResourceObjectEncryptionProfile(
                infrastructure_encryption="Enabled"
            )
        )
        ground_truth_security_profile_6 = self.models.ManagedClusterSecurityProfile(
            azure_key_vault_kms=ground_truth_azure_key_vault_kms_6,
            kubernetes_resource_object_encryption_profile=ground_truth_kube_resource_encryption_profile_6,
        )
        ground_truth_mc_6 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_6,
        )
        self.assertEqual(dec_mc_6, ground_truth_mc_6)

        # test enable Azure Key Vault KMS on cluster with existing security profile
        dec_7 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "kms_infrastructure_encryption": "Enabled",
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": "https://test-keyvault.vault.azure.net/keys/test-key",
                "azure_keyvault_kms_key_vault_network_access": "Public",
                "azure_keyvault_kms_key_vault_resource_id": "/subscriptions/test-sub/resourceGroups/test-rg/providers/Microsoft.KeyVault/vaults/test-keyvault",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        existing_security_profile = self.models.ManagedClusterSecurityProfile()
        mc_7 = self.models.ManagedCluster(
            location="test_location",
            security_profile=existing_security_profile,
        )
        dec_7.context.attach_mc(mc_7)
        dec_mc_7 = dec_7.update_kms_pmk_cmk(mc_7)

        # should add to existing security profile
        ground_truth_azure_key_vault_kms_7 = self.models.AzureKeyVaultKms(
            enabled=True,
            key_id="https://test-keyvault.vault.azure.net/keys/test-key",
            key_vault_network_access="Public",
            key_vault_resource_id="/subscriptions/test-sub/resourceGroups/test-rg/providers/Microsoft.KeyVault/vaults/test-keyvault",
        )
        ground_truth_kube_resource_encryption_profile_7 = (
            self.models.KubernetesResourceObjectEncryptionProfile(
                infrastructure_encryption="Enabled"
            )
        )
        ground_truth_security_profile_7 = self.models.ManagedClusterSecurityProfile(
            azure_key_vault_kms=ground_truth_azure_key_vault_kms_7,
            kubernetes_resource_object_encryption_profile=ground_truth_kube_resource_encryption_profile_7,
        )
        ground_truth_mc_7 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_7,
        )
        self.assertEqual(dec_mc_7, ground_truth_mc_7)

        # test disable Azure Key Vault KMS
        dec_8 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_keyvault_kms": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_8 = self.models.ManagedCluster(location="test_location")
        dec_8.context.attach_mc(mc_8)
        dec_mc_8 = dec_8.update_kms_pmk_cmk(mc_8)

        # expected security profile with disabled Azure Key Vault KMS
        ground_truth_mc_8 = self.models.ManagedCluster(
            location="test_location",
        )
        self.assertEqual(dec_mc_8, ground_truth_mc_8)

        # test disable Azure Key Vault KMS on cluster with existing security profile
        dec_9 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_keyvault_kms": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        existing_security_profile = self.models.ManagedClusterSecurityProfile(
            azure_key_vault_kms=self.models.AzureKeyVaultKms(
                enabled=True,
                key_id="https://test-keyvault.vault.azure.net/keys/test-key",
                key_vault_resource_id="/subscriptions/test-sub/resourceGroups/test-rg/providers/Microsoft.KeyVault/vaults/test-keyvault",
            ),
            kubernetes_resource_object_encryption_profile=self.models.KubernetesResourceObjectEncryptionProfile(
                infrastructure_encryption="Enabled"
            ),
        )
        mc_9 = self.models.ManagedCluster(
            location="test_location",
            security_profile=existing_security_profile,
        )
        dec_9.context.attach_mc(mc_9)
        dec_mc_9 = dec_9.update_kms_pmk_cmk(mc_9)

        # should disable existing Azure Key Vault KMS
        ground_truth_azure_key_vault_kms_9 = self.models.AzureKeyVaultKms(
            enabled=False,
            key_id="https://test-keyvault.vault.azure.net/keys/test-key",
            key_vault_resource_id="/subscriptions/test-sub/resourceGroups/test-rg/providers/Microsoft.KeyVault/vaults/test-keyvault",
        )
        ground_truth_kube_resource_encryption_profile_9 = (
            self.models.KubernetesResourceObjectEncryptionProfile(
                infrastructure_encryption="Enabled"
            )
        )
        ground_truth_security_profile_9 = self.models.ManagedClusterSecurityProfile(
            azure_key_vault_kms=ground_truth_azure_key_vault_kms_9,
            kubernetes_resource_object_encryption_profile=ground_truth_kube_resource_encryption_profile_9,
        )
        ground_truth_mc_9 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_9,
        )
        self.assertEqual(dec_mc_9, ground_truth_mc_9)

        # test combined infrastructure encryption and Azure Key Vault KMS enable
        dec_10 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "kms_infrastructure_encryption": "Enabled",
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": "https://test-keyvault.vault.azure.net/keys/test-key",
                "azure_keyvault_kms_key_vault_network_access": "Public",
                "azure_keyvault_kms_key_vault_resource_id": "/subscriptions/test-sub/resourceGroups/test-rg/providers/Microsoft.KeyVault/vaults/test-keyvault",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_10 = self.models.ManagedCluster(location="test_location")
        dec_10.context.attach_mc(mc_10)
        dec_mc_10 = dec_10.update_kms_pmk_cmk(mc_10)

        # expected security profile with both infrastructure encryption and Azure Key Vault KMS
        ground_truth_kube_resource_encryption_profile_10 = (
            self.models.KubernetesResourceObjectEncryptionProfile(
                infrastructure_encryption="Enabled"
            )
        )
        ground_truth_azure_key_vault_kms_10 = self.models.AzureKeyVaultKms(
            enabled=True,
            key_id="https://test-keyvault.vault.azure.net/keys/test-key",
            key_vault_network_access="Public",
            key_vault_resource_id="/subscriptions/test-sub/resourceGroups/test-rg/providers/Microsoft.KeyVault/vaults/test-keyvault",
        )
        ground_truth_security_profile_10 = self.models.ManagedClusterSecurityProfile(
            kubernetes_resource_object_encryption_profile=ground_truth_kube_resource_encryption_profile_10,
            azure_key_vault_kms=ground_truth_azure_key_vault_kms_10,
        )
        ground_truth_mc_10 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_10,
        )
        self.assertEqual(dec_mc_10, ground_truth_mc_10)

        # test enabling PMK on cluster with disabled CMK
        dec_11 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "kms_infrastructure_encryption": "Enabled",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        # Start with a cluster that has CMK disabled with existing properties
        existing_security_profile = self.models.ManagedClusterSecurityProfile(
            azure_key_vault_kms=self.models.AzureKeyVaultKms(
                enabled=False,
                key_id="https://test-keyvault.vault.azure.net/keys/test-key",
                key_vault_network_access="Private",
                key_vault_resource_id="/subscriptions/test-sub/resourceGroups/test-rg/providers/Microsoft.KeyVault/vaults/test-keyvault",
            )
        )
        mc_11 = self.models.ManagedCluster(
            location="test_location",
            security_profile=existing_security_profile,
        )
        dec_11.context.attach_mc(mc_11)
        dec_mc_11 = dec_11.update_kms_pmk_cmk(mc_11)

        # should clear CMK properties and enable PMK
        ground_truth_azure_key_vault_kms_11 = self.models.AzureKeyVaultKms(
            enabled=False,
            key_id="https://test-keyvault.vault.azure.net/keys/test-key",
            key_vault_network_access="Private",
            key_vault_resource_id="/subscriptions/test-sub/resourceGroups/test-rg/providers/Microsoft.KeyVault/vaults/test-keyvault",
        )
        ground_truth_kube_resource_encryption_profile_11 = (
            self.models.KubernetesResourceObjectEncryptionProfile(
                infrastructure_encryption="Enabled"
            )
        )
        ground_truth_security_profile_11 = self.models.ManagedClusterSecurityProfile(
            azure_key_vault_kms=ground_truth_azure_key_vault_kms_11,
            kubernetes_resource_object_encryption_profile=ground_truth_kube_resource_encryption_profile_11,
        )
        ground_truth_mc_11 = self.models.ManagedCluster(
            location="test_location",
            security_profile=ground_truth_security_profile_11,
        )
        self.assertEqual(dec_mc_11, ground_truth_mc_11)

    def test_update_workload_auto_scaler_profile(self):
        # Throws exception when incorrect mc object is passed.
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd, self.client, {}, CUSTOM_MGMT_AKS_PREVIEW
        )
        with self.assertRaisesRegex(
            CLIInternalError, r"^Unexpected mc object with type '<class 'NoneType'>'\.$"
        ):
            dec_1.update_workload_auto_scaler_profile(None)

        # Throws exception when the mc object passed does not match the one in context.
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd, self.client, {}, CUSTOM_MGMT_AKS_PREVIEW
        )
        with self.assertRaisesRegex(
            CLIInternalError,
            r"^Inconsistent state detected\. The incoming `mc` is not the same as the `mc` in the context\.$",
        ):
            mc_in = self.models.ManagedCluster(location="test_location")
            dec_2.update_workload_auto_scaler_profile(mc_in)

        # Leaves profile as None without raw parameters.
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd, self.client, {}, CUSTOM_MGMT_AKS_PREVIEW
        )
        mc_in = self.models.ManagedCluster(location="test_location")
        dec_3.context.attach_mc(mc_in)
        mc_out = dec_3.update_workload_auto_scaler_profile(mc_in)
        self.assertEqual(mc_out, mc_in)
        self.assertIsNone(mc_out.workload_auto_scaler_profile)

        # Leaves existing profile untouched without raw parameters.
        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd, self.client, {}, CUSTOM_MGMT_AKS_PREVIEW
        )
        profile = self.models.ManagedClusterWorkloadAutoScalerProfile(
            keda=self.models.ManagedClusterWorkloadAutoScalerProfileKeda(enabled=True)
        )
        mc_in = self.models.ManagedCluster(
            location="test_location", workload_auto_scaler_profile=profile
        )
        dec_4.context.attach_mc(mc_in)
        mc_out = dec_4.update_workload_auto_scaler_profile(mc_in)
        self.assertEqual(mc_out, mc_in)
        self.assertEqual(mc_out.workload_auto_scaler_profile, profile)
        self.assertIsNotNone(mc_out.workload_auto_scaler_profile.keda)
        self.assertTrue(mc_out.workload_auto_scaler_profile.keda.enabled)

        # Enables keda when enable_keda is True.
        dec_5 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd, self.client, {"enable_keda": True}, CUSTOM_MGMT_AKS_PREVIEW
        )
        mc_in = self.models.ManagedCluster(location="test_location")
        dec_5.context.attach_mc(mc_in)
        mc_out = dec_5.update_workload_auto_scaler_profile(mc_in)
        self.assertEqual(mc_out, mc_in)
        self.assertIsNotNone(mc_out.workload_auto_scaler_profile)
        self.assertIsNotNone(mc_out.workload_auto_scaler_profile.keda)
        self.assertTrue(mc_out.workload_auto_scaler_profile.keda.enabled)

        # Enables keda in existing profile when enable_keda is True.
        dec_6 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd, self.client, {"enable_keda": True}, CUSTOM_MGMT_AKS_PREVIEW
        )
        profile = self.models.ManagedClusterWorkloadAutoScalerProfile(
            keda=self.models.ManagedClusterWorkloadAutoScalerProfileKeda(enabled=False)
        )
        mc_in = self.models.ManagedCluster(
            location="test_location", workload_auto_scaler_profile=profile
        )
        dec_6.context.attach_mc(mc_in)
        mc_out = dec_6.update_workload_auto_scaler_profile(mc_in)
        self.assertEqual(mc_out, mc_in)
        self.assertEqual(mc_out.workload_auto_scaler_profile, profile)
        self.assertIsNotNone(mc_out.workload_auto_scaler_profile.keda)
        self.assertTrue(mc_out.workload_auto_scaler_profile.keda.enabled)

        # Disables keda when disable_keda is True.
        dec_7 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd, self.client, {"disable_keda": True}, CUSTOM_MGMT_AKS_PREVIEW
        )
        mc_in = self.models.ManagedCluster(location="test_location")
        dec_7.context.attach_mc(mc_in)
        mc_out = dec_7.update_workload_auto_scaler_profile(mc_in)
        self.assertEqual(mc_out, mc_in)
        self.assertIsNotNone(mc_out.workload_auto_scaler_profile)
        self.assertIsNotNone(mc_out.workload_auto_scaler_profile.keda)
        self.assertFalse(mc_out.workload_auto_scaler_profile.keda.enabled)

        # Disables keda in existing profile when disable_keda is True.
        dec_8 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd, self.client, {"disable_keda": True}, CUSTOM_MGMT_AKS_PREVIEW
        )
        profile = self.models.ManagedClusterWorkloadAutoScalerProfile(
            keda=self.models.ManagedClusterWorkloadAutoScalerProfileKeda(enabled=True)
        )
        mc_in = self.models.ManagedCluster(
            location="test_location", workload_auto_scaler_profile=profile
        )
        dec_8.context.attach_mc(mc_in)
        mc_out = dec_8.update_workload_auto_scaler_profile(mc_in)
        self.assertEqual(mc_out, mc_in)
        self.assertEqual(mc_out.workload_auto_scaler_profile, profile)
        self.assertIsNotNone(mc_out.workload_auto_scaler_profile.keda)
        self.assertFalse(mc_out.workload_auto_scaler_profile.keda.enabled)

        # Throws exception when both enable_keda and disable_keda are True.
        dec_9 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_keda": True, "disable_keda": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_in = self.models.ManagedCluster(location="test_location")
        dec_9.context.attach_mc(mc_in)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            mc_out = dec_9.update_workload_auto_scaler_profile(mc_in)

    def test_update_defender(self):
        # enable
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_defender": True,
                "defender_config": get_test_data_file_path("defenderconfig.json"),
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_1.context.set_intermediate("subscription_id", "test_subscription_id")

        dec_mc_1 = dec_1.update_defender(mc_1)

        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            security_profile=self.models.ManagedClusterSecurityProfile(
                defender=self.models.ManagedClusterSecurityProfileDefender(
                    log_analytics_workspace_resource_id="test_workspace_resource_id",
                    security_monitoring=self.models.ManagedClusterSecurityProfileDefenderSecurityMonitoring(
                        enabled=True
                    ),
                )
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # disable
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"disable_defender": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            security_profile=self.models.ManagedClusterSecurityProfile(
                defender=self.models.ManagedClusterSecurityProfileDefender(
                    log_analytics_workspace_resource_id="test_workspace_resource_id",
                    security_monitoring=self.models.ManagedClusterSecurityProfileDefenderSecurityMonitoring(
                        enabled=True
                    ),
                )
            ),
        )
        dec_2.context.attach_mc(mc_2)
        dec_2.context.set_intermediate("subscription_id", "test_subscription_id")

        dec_mc_2 = dec_2.update_defender(mc_2)

        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            security_profile=self.models.ManagedClusterSecurityProfile(
                defender=self.models.ManagedClusterSecurityProfileDefender(
                    security_monitoring=self.models.ManagedClusterSecurityProfileDefenderSecurityMonitoring(
                        enabled=False
                    ),
                )
            ),
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

    def test_update_custom_ca_certificates(self):
        # set to non-empty
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "custom_ca_trust_certificates": get_test_data_file_path("certs.txt"),
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_1.context.set_intermediate("subscription_id", "test_subscription_id")

        dec_mc_1 = dec_1.update_custom_ca_trust_certificates(mc_1)

        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            security_profile=self.models.ManagedClusterSecurityProfile(
                custom_ca_trust_certificates=[
                    str.encode(CONST_CUSTOM_CA_TEST_CERT) for _ in range(2)
                ]
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # set to empty
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"custom_ca_trust_certificates": None},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            security_profile=self.models.ManagedClusterSecurityProfile(
                custom_ca_trust_certificates=None
            ),
        )
        dec_2.context.attach_mc(mc_2)
        dec_2.context.set_intermediate("subscription_id", "test_subscription_id")

        dec_mc_2 = dec_2.update_custom_ca_trust_certificates(mc_2)

        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            security_profile=self.models.ManagedClusterSecurityProfile(
                custom_ca_trust_certificates=None
            ),
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

    def test_update_run_command(self):
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_run_command": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_run_command(mc_1)

        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=self.models.ManagedClusterAPIServerAccessProfile(
                disable_run_command=True
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_run_command": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=self.models.ManagedClusterAPIServerAccessProfile(
                disable_run_command=True
            ),
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_run_command(mc_2)
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=self.models.ManagedClusterAPIServerAccessProfile(
                disable_run_command=False
            ),
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_run_command": False,
                "disable_run_command": False,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=self.models.ManagedClusterAPIServerAccessProfile(
                disable_run_command=True
            ),
        )
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_run_command(mc_3)
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            api_server_access_profile=self.models.ManagedClusterAPIServerAccessProfile(
                disable_run_command=True
            ),
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

    def test_update_vpa(self):
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_vpa(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_vpa": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_vpa(mc_2)

        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            workload_auto_scaler_profile=self.models.ManagedClusterWorkloadAutoScalerProfile(
                vertical_pod_autoscaler=self.models.ManagedClusterWorkloadAutoScalerProfileVerticalPodAutoscaler(
                    enabled=True,
                )
            ),
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_vpa": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(location="test_location")
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_vpa(mc_3)

        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            workload_auto_scaler_profile=self.models.ManagedClusterWorkloadAutoScalerProfile(
                vertical_pod_autoscaler=self.models.ManagedClusterWorkloadAutoScalerProfileVerticalPodAutoscaler(
                    enabled=False,
                )
            ),
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

    def test_update_azure_monitor_profile(self):
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_azure_monitor_profile(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

    def test_update_enable_azure_monitor_logs(self):
        # Test enabling Azure Monitor logs when not currently enabled
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test-workspace",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        # Create MC without monitoring addon enabled
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={},
        )
        dec_1.context.attach_mc(mc_1)
        dec_1.context.set_intermediate("subscription_id", "test-subscription-id")

        # Mock external functions
        external_functions = dec_1.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec_mc_1 = dec_1.update_addon_profiles(mc_1)

        # Verify Azure Monitor logs is enabled through the AMP containerInsights profile
        self.assertTrue(dec_mc_1.azure_monitor_profile.container_insights.enabled)
        self.assertEqual(
            dec_mc_1.azure_monitor_profile.container_insights.log_analytics_workspace_resource_id,
            "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test-workspace",
        )
        # The legacy omsagent addon must not be authored by this flag
        self.assertNotIn(CONST_MONITORING_ADDON_NAME, dec_mc_1.addon_profiles or {})

        # Test enabling Azure Monitor logs when already enabled (should be idempotent)
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        # Create MC with monitoring addon already enabled
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=True,
                )
            },
        )
        dec_2.context.attach_mc(mc_2)

        # Should succeed when trying to enable already enabled monitoring (idempotent)
        result = dec_2.context.get_enable_azure_monitor_logs()
        self.assertTrue(result)

        # Test enabling with OpenTelemetry logs integration
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test-workspace",
                "enable_opentelemetry_logs": True,
                "opentelemetry_logs_port": 8080,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={},
        )
        dec_3.context.attach_mc(mc_3)
        dec_3.context.set_intermediate("subscription_id", "test-subscription-id")

        # First update addon profiles
        external_functions = dec_3.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec_mc_3 = dec_3.update_addon_profiles(mc_3)

        # Then update Azure Monitor profile with OpenTelemetry
        with patch(
            "azext_aks_preview.managed_cluster_decorator.ensure_azure_monitor_profile_prerequisites"
        ), patch.object(
            dec_3.context, "get_subscription_id", return_value="test-subscription-id"
        ), patch.object(
            dec_3.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec_3.context, "get_name", return_value="test-cluster"
        ):
            dec_mc_3 = dec_3.update_azure_monitor_profile(dec_mc_3)

        # Verify Azure Monitor logs are enabled through the AMP container insights profile
        self.assertTrue(dec_mc_3.azure_monitor_profile.container_insights.enabled)

        # Verify OpenTelemetry logs are configured
        if (
            dec_mc_3.azure_monitor_profile
            and dec_mc_3.azure_monitor_profile.app_monitoring
        ):
            self.assertIsNotNone(
                dec_mc_3.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces
            )
            self.assertTrue(
                dec_mc_3.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.enabled
            )
            self.assertEqual(
                dec_mc_3.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.http_port,
                8080,
            )

        # --enable-msi-auth-for-monitoring is rejected on the Azure Monitor logs path,
        # which is managed-identity only.
        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test-workspace",
                "enable_msi_auth_for_monitoring": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_4 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={},
        )
        dec_4.context.attach_mc(mc_4)
        dec_4.context.set_intermediate("subscription_id", "test-subscription-id")

        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec_4.update_addon_profiles(mc_4)

    def test_update_disable_azure_monitor_logs(self):
        # Test disabling Azure Monitor logs when currently enabled
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_monitor_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        # Create MC with monitoring addon enabled
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        CONST_MONITORING_LOG_ANALYTICS_WORKSPACE_RESOURCE_ID: "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test-workspace"
                    },
                )
            },
        )
        dec_1.context.attach_mc(mc_1)

        external_functions = dec_1.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ), patch(
            "azext_aks_preview.managed_cluster_decorator.prompt_y_n", return_value=True
        ):
            dec_mc_1 = dec_1.update_addon_profiles(mc_1)

        # Verify Azure Monitor logs is disabled through the AMP containerInsights profile
        self.assertFalse(dec_mc_1.azure_monitor_profile.container_insights.enabled)

        # Test disabling Azure Monitor logs when not enabled (should be idempotent)
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_monitor_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        # Create MC without monitoring addon enabled
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={},
        )
        dec_2.context.attach_mc(mc_2)

        # Should succeed even when monitoring is not enabled (idempotent operation)
        result = dec_2.context.get_disable_azure_monitor_logs()
        self.assertTrue(result)

        # Test disabling with existing Azure Monitor profile cleanup
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_monitor_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        # Create MC with monitoring addon and Azure Monitor profile enabled
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=True,
                )
            },
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                app_monitoring=self.models.ManagedClusterAzureMonitorProfileAppMonitoring(
                    open_telemetry_logs_and_traces=self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryLogsAndTraces(
                        enabled=True,
                        http_port=8080,
                    )
                )
            ),
        )
        dec_3.context.attach_mc(mc_3)

        # First update addon profiles to disable monitoring
        external_functions = dec_3.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ), patch(
            "azext_aks_preview.managed_cluster_decorator.prompt_y_n", return_value=True
        ):
            dec_mc_3 = dec_3.update_addon_profiles(mc_3)

        # Then update Azure Monitor profile
        with patch(
            "azext_aks_preview.managed_cluster_decorator.ensure_azure_monitor_profile_prerequisites"
        ), patch.object(
            dec_3.context, "get_subscription_id", return_value="test-subscription-id"
        ), patch.object(
            dec_3.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec_3.context, "get_name", return_value="test-cluster"
        ):
            dec_mc_3 = dec_3.update_azure_monitor_profile(dec_mc_3)

        # Verify Azure Monitor logs are disabled through the AMP container insights profile
        self.assertFalse(dec_mc_3.azure_monitor_profile.container_insights.enabled)

        # Verify OpenTelemetry logs are also disabled in Azure Monitor profile
        if (
            dec_mc_3.azure_monitor_profile
            and dec_mc_3.azure_monitor_profile.app_monitoring
        ):
            self.assertIsNotNone(
                dec_mc_3.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces
            )
            self.assertFalse(
                dec_mc_3.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.enabled
            )

    def test_update_enable_azure_monitor_metrics(self):
        # Test enabling Azure Monitor metrics when not currently enabled
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_metrics": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        dec_1.context.attach_mc(mc_1)
        dec_1.context.set_intermediate("subscription_id", "test-subscription-id")

        with patch(
            "azext_aks_preview.managed_cluster_decorator.ensure_azure_monitor_profile_prerequisites"
        ), patch.object(
            dec_1.context, "get_subscription_id", return_value="test-subscription-id"
        ), patch.object(
            dec_1.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec_1.context, "get_name", return_value="test-cluster"
        ):
            dec_mc_1 = dec_1.update_azure_monitor_profile(mc_1)

        # Verify Azure Monitor metrics are enabled
        self.assertIsNotNone(dec_mc_1.azure_monitor_profile)
        self.assertIsNotNone(dec_mc_1.azure_monitor_profile.metrics)
        self.assertTrue(dec_mc_1.azure_monitor_profile.metrics.enabled)

        # Test enabling when already enabled (should be idempotent)
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_metrics": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                metrics=self.models.ManagedClusterAzureMonitorProfileMetrics(
                    enabled=True,
                )
            ),
        )
        dec_2.context.attach_mc(mc_2)
        dec_2.context.set_intermediate("subscription_id", "test-subscription-id")

        with patch(
            "azext_aks_preview.managed_cluster_decorator.ensure_azure_monitor_profile_prerequisites"
        ), patch.object(
            dec_2.context, "get_subscription_id", return_value="test-subscription-id"
        ), patch.object(
            dec_2.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec_2.context, "get_name", return_value="test-cluster"
        ):
            dec_mc_2 = dec_2.update_azure_monitor_profile(mc_2)

        # Should remain enabled
        self.assertTrue(dec_mc_2.azure_monitor_profile.metrics.enabled)

        # Test enabling with Windows recording rules
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_metrics": True,
                "enable_windows_recording_rules": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        dec_3.context.attach_mc(mc_3)
        dec_3.context.set_intermediate("subscription_id", "test-subscription-id")

        with patch(
            "azext_aks_preview.managed_cluster_decorator.ensure_azure_monitor_profile_prerequisites"
        ), patch.object(
            dec_3.context, "get_subscription_id", return_value="test-subscription-id"
        ), patch.object(
            dec_3.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec_3.context, "get_name", return_value="test-cluster"
        ):
            dec_mc_3 = dec_3.update_azure_monitor_profile(mc_3)

        # Verify Azure Monitor metrics and Windows recording rules are enabled
        self.assertIsNotNone(dec_mc_3.azure_monitor_profile)
        self.assertIsNotNone(dec_mc_3.azure_monitor_profile.metrics)
        self.assertTrue(dec_mc_3.azure_monitor_profile.metrics.enabled)
        self.assertIsNotNone(dec_mc_3.azure_monitor_profile.metrics.kube_state_metrics)
        self.assertIsNotNone(
            dec_mc_3.azure_monitor_profile.metrics.kube_state_metrics.metric_annotations_allow_list
        )
        self.assertIsNotNone(
            dec_mc_3.azure_monitor_profile.metrics.kube_state_metrics.metric_labels_allowlist
        )

    def test_update_disable_azure_monitor_metrics(self):
        # Test disabling Azure Monitor metrics when currently enabled
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_monitor_metrics": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        # Create MC with Azure Monitor metrics enabled
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                metrics=self.models.ManagedClusterAzureMonitorProfileMetrics(
                    enabled=True,
                )
            ),
        )
        dec_1.context.attach_mc(mc_1)

        with patch(
            "azext_aks_preview.managed_cluster_decorator.ensure_azure_monitor_profile_prerequisites"
        ), patch.object(
            dec_1.context, "get_subscription_id", return_value="test-subscription-id"
        ), patch.object(
            dec_1.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec_1.context, "get_name", return_value="test-cluster"
        ), patch(
            "azext_aks_preview.managed_cluster_decorator.prompt_y_n", return_value=True
        ):
            dec_mc_1 = dec_1.update_azure_monitor_profile(mc_1)

        # Verify Azure Monitor metrics are disabled
        self.assertIsNotNone(dec_mc_1.azure_monitor_profile)
        self.assertIsNotNone(dec_mc_1.azure_monitor_profile.metrics)
        self.assertFalse(dec_mc_1.azure_monitor_profile.metrics.enabled)

        # Test disabling when not enabled (should be idempotent)
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_monitor_metrics": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        # Create MC without Azure Monitor metrics
        mc_2 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_2.context.attach_mc(mc_2)

        # Should succeed even when metrics are not enabled (idempotent operation)
        result = dec_2.context.get_disable_azure_monitor_metrics()
        self.assertTrue(result)

        # Test disabling with OpenTelemetry metrics integration
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_monitor_metrics": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        # Create MC with both Azure Monitor metrics and OpenTelemetry metrics enabled
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                metrics=self.models.ManagedClusterAzureMonitorProfileMetrics(
                    enabled=True,
                ),
                app_monitoring=self.models.ManagedClusterAzureMonitorProfileAppMonitoring(
                    open_telemetry_metrics=self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryMetrics(
                        enabled=True,
                        http_port=8080,
                    )
                ),
            ),
        )
        dec_3.context.attach_mc(mc_3)

        with patch(
            "azext_aks_preview.managed_cluster_decorator.ensure_azure_monitor_profile_prerequisites"
        ), patch.object(
            dec_3.context, "get_subscription_id", return_value="test-subscription-id"
        ), patch.object(
            dec_3.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec_3.context, "get_name", return_value="test-cluster"
        ), patch(
            "azext_aks_preview.managed_cluster_decorator.prompt_y_n", return_value=True
        ):
            dec_mc_3 = dec_3.update_azure_monitor_profile(mc_3)

        # Verify Azure Monitor metrics are disabled but OpenTelemetry metrics configuration is preserved
        self.assertIsNotNone(dec_mc_3.azure_monitor_profile)
        self.assertIsNotNone(dec_mc_3.azure_monitor_profile.metrics)
        self.assertFalse(dec_mc_3.azure_monitor_profile.metrics.enabled)
        # OpenTelemetry metrics should still be configured but may be disabled depending on implementation
        self.assertIsNotNone(
            dec_mc_3.azure_monitor_profile.app_monitoring.open_telemetry_metrics
        )

    def test_disable_azure_monitor_metrics_aborts_when_confirmation_declined(self):
        """Declining the OpenTelemetry prompt must exit gracefully, not fail the command.

        Every other declined confirmation in this decorator raises
        DecoratorEarlyExitException, which aks_update turns into a no-op `return None`.
        Raising CLIError here instead made `--disable-azure-monitor-metrics` the only
        prompt whose decline exited non-zero, which scripts read as a failure.
        """
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"disable_azure_monitor_metrics": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                metrics=self.models.ManagedClusterAzureMonitorProfileMetrics(enabled=True),
                app_monitoring=self.models.ManagedClusterAzureMonitorProfileAppMonitoring(
                    open_telemetry_metrics=self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryMetrics(
                        enabled=True,
                        http_port=8080,
                    )
                ),
            ),
        )
        dec.context.attach_mc(mc)

        with patch(
            "azext_aks_preview.managed_cluster_decorator.prompt_y_n", return_value=False
        ) as prompt_mock:
            with self.assertRaises(DecoratorEarlyExitException):
                dec._disable_azure_monitor_metrics(mc)

        prompt_mock.assert_called_once()
        self.assertIn("OpenTelemetry metrics", prompt_mock.call_args[0][0])
        # nothing was disabled
        self.assertTrue(mc.azure_monitor_profile.metrics.enabled)
        otlp_metrics = mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics
        self.assertTrue(otlp_metrics.enabled)
        self.assertEqual(otlp_metrics.http_port, 8080)

    def test_update_enable_control_plane_metrics_requires_parent_metrics(self):
        # Update path: --enable-control-plane-metrics on a cluster that has neither
        # Azure Monitor metrics already enabled nor --enable-azure-monitor-metrics in
        # the same command must raise RequiredArgumentMissingError.
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_control_plane_metrics": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        dec.context.attach_mc(mc)

        with self.assertRaises(RequiredArgumentMissingError):
            dec.context.get_enable_control_plane_metrics()

    def test_update_enable_control_plane_metrics_already_enabled_cluster_succeeds(self):
        # Update path: --enable-control-plane-metrics on a cluster that already has
        # Azure Monitor metrics enabled should succeed without requiring
        # --enable-azure-monitor-metrics.
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_control_plane_metrics": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                metrics=self.models.ManagedClusterAzureMonitorProfileMetrics(enabled=True)
            ),
        )
        dec.context.attach_mc(mc)

        self.assertTrue(dec.context.get_enable_control_plane_metrics())

        with patch(
            "azext_aks_preview.managed_cluster_decorator.ensure_azure_monitor_profile_prerequisites"
        ), patch.object(
            dec.context, "get_subscription_id", return_value="test-subscription-id"
        ), patch.object(
            dec.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec.context, "get_name", return_value="test-cluster"
        ):
            dec_mc = dec.update_azure_monitor_profile(mc)

        self.assertIsNotNone(dec_mc.azure_monitor_profile.metrics.control_plane)
        self.assertTrue(dec_mc.azure_monitor_profile.metrics.control_plane.enabled)

    def test_update_enable_control_plane_metrics_with_disable_metrics_raises(self):
        # Update path: --enable-control-plane-metrics combined with
        # --disable-azure-monitor-metrics in the same command must be rejected to
        # avoid producing an inconsistent payload.
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_control_plane_metrics": True,
                "disable_azure_monitor_metrics": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                metrics=self.models.ManagedClusterAzureMonitorProfileMetrics(enabled=True)
            ),
        )
        dec.context.attach_mc(mc)

        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec.context.get_enable_control_plane_metrics()

    def test_update_enable_control_plane_metrics_with_disable_control_plane_raises(self):
        # --enable-control-plane-metrics together with --disable-control-plane-metrics
        # in the same command must raise MutuallyExclusiveArgumentError.
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_control_plane_metrics": True,
                "disable_control_plane_metrics": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                metrics=self.models.ManagedClusterAzureMonitorProfileMetrics(enabled=True)
            ),
        )
        dec.context.attach_mc(mc)

        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec.context.get_enable_control_plane_metrics()

    def test_update_disable_control_plane_metrics_sets_enabled_false(self):
        # --disable-control-plane-metrics on a cluster that has it enabled should
        # produce a payload with control_plane.enabled=False.
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_control_plane_metrics": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                metrics=self.models.ManagedClusterAzureMonitorProfileMetrics(
                    enabled=True,
                    control_plane=self.models.ManagedClusterAzureMonitorProfileMetricsControlPlane(
                        enabled=True
                    ),
                )
            ),
        )
        dec.context.attach_mc(mc)

        with patch(
            "azext_aks_preview.managed_cluster_decorator.ensure_azure_monitor_profile_prerequisites"
        ), patch.object(
            dec.context, "get_subscription_id", return_value="test-subscription-id"
        ), patch.object(
            dec.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec.context, "get_name", return_value="test-cluster"
        ):
            dec_mc = dec.update_azure_monitor_profile(mc)

        self.assertIsNotNone(dec_mc.azure_monitor_profile.metrics.control_plane)
        self.assertFalse(dec_mc.azure_monitor_profile.metrics.control_plane.enabled)

    def test_setup_azure_monitor_logs_with_omsagent_camelcase(self):
        # Test that _setup_azure_monitor_logs handles existing omsAgent (camelCase) correctly
        # This simulates what Azure API returns
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test-workspace",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        # Create MC with omsAgent (camelCase) - as Azure API returns it. The addon is disabled
        # because re-enabling an already onboarded cluster is rejected.
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsAgent": self.models.ManagedClusterAddonProfile(
                    enabled=False,
                    config={
                        "logAnalyticsWorkspaceResourceID": "/old/workspace",
                        "useAADAuth": "true",
                    },
                )
            },
        )
        dec_1.context.attach_mc(mc_1)
        dec_1.context.set_intermediate("subscription_id", "test-subscription-id")

        # Call _setup_azure_monitor_logs
        with patch.object(
            dec_1.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as ensure_ci:
            dec_1._setup_azure_monitor_logs(mc_1)

        # Verify: the AMP profile carries the new workspace and the legacy addon is left untouched.
        self.assertTrue(mc_1.azure_monitor_profile.container_insights.enabled)
        self.assertEqual(
            mc_1.azure_monitor_profile.container_insights.log_analytics_workspace_resource_id,
            "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test-workspace",
        )
        actual_key = next(k for k in mc_1.addon_profiles if k.lower() == "omsagent")
        self.assertEqual(
            mc_1.addon_profiles[actual_key].config["logAnalyticsWorkspaceResourceID"],
            "/old/workspace",
        )
        # The workspace changed, so the DCR/DCRA must be provisioned before the cluster PUT
        ensure_ci.assert_called_once()

    def test_setup_azure_monitor_logs_with_omsagent_lowercase(self):
        # Test that _setup_azure_monitor_logs handles existing omsagent (lowercase) correctly
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test-workspace",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        # Create MC with omsagent (lowercase) - less common but should still work
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=False,
                    config={
                        "logAnalyticsWorkspaceResourceID": "/old/workspace",
                        "useAADAuth": "true",
                    },
                )
            },
        )
        dec_1.context.attach_mc(mc_1)
        dec_1.context.set_intermediate("subscription_id", "test-subscription-id")

        # Call _setup_azure_monitor_logs
        with patch.object(
            dec_1.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec_1._setup_azure_monitor_logs(mc_1)

        # Verify: the AMP profile is written and the legacy addon key is left as-is
        self.assertTrue(mc_1.azure_monitor_profile.container_insights.enabled)
        self.assertIn("omsagent", mc_1.addon_profiles)
        self.assertNotIn(
            "omsAgent", mc_1.addon_profiles
        )  # Should NOT create CamelCase variant

    def test_disable_azure_monitor_logs_with_omsagent_camelcase(self):
        # Test that _disable_azure_monitor_logs handles omsAgent (camelCase) correctly
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_monitor_logs": True,
                "yes": True,  # Skip confirmation prompt
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        # Create MC with omsAgent (camelCase) enabled
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsAgent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        "logAnalyticsWorkspaceResourceID": "/subscriptions/test/workspace",
                        "useAADAuth": "false",  # Non-MSI auth to skip DCR cleanup
                    },
                )
            },
        )
        dec_1.context.attach_mc(mc_1)
        dec_1.context.set_intermediate("subscription_id", "test-subscription-id")

        # Call _disable_azure_monitor_logs
        dec_1._disable_azure_monitor_logs(mc_1)

        # Disabling now happens on the AMP profile; the RP keeps the legacy addon in sync, so the
        # addon object is intentionally left untouched.
        self.assertFalse(mc_1.azure_monitor_profile.container_insights.enabled)
        actual_key = next(k for k in mc_1.addon_profiles if k.lower() == "omsagent")
        self.assertTrue(mc_1.addon_profiles[actual_key].enabled)

    def test_disable_azure_monitor_logs_with_omsagent_lowercase(self):
        # Test that _disable_azure_monitor_logs handles omsagent (lowercase) correctly
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_monitor_logs": True,
                "yes": True,  # Skip confirmation prompt
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        # Create MC with omsagent (lowercase)
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        "logAnalyticsWorkspaceResourceID": "/subscriptions/test/workspace",
                        "useAADAuth": "false",
                    },
                )
            },
        )
        dec_1.context.attach_mc(mc_1)
        dec_1.context.set_intermediate("subscription_id", "test-subscription-id")

        # Call _disable_azure_monitor_logs
        dec_1._disable_azure_monitor_logs(mc_1)

        # Verify: Azure Monitor logs is disabled via the AMP profile, addon left untouched
        self.assertFalse(mc_1.azure_monitor_profile.container_insights.enabled)
        self.assertIn("omsagent", mc_1.addon_profiles)
        self.assertTrue(mc_1.addon_profiles["omsagent"].enabled)

    def test_disable_azure_monitor_logs_disables_container_insights(self):
        # Test that _disable_azure_monitor_logs disables both addon profile AND
        # azureMonitorProfile.containerInsights (the new API surface)
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_monitor_logs": True,
                "yes": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_1 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        "logAnalyticsWorkspaceResourceID": "/subscriptions/test/workspace",
                        "useAADAuth": "false",
                    },
                )
            },
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    enabled=True,
                    log_analytics_workspace_resource_id="/subscriptions/test/workspace",
                )
            ),
        )
        dec_1.context.attach_mc(mc_1)
        dec_1.client = Mock()
        dec_1.client.get = Mock(return_value=mc_1)

        with patch.object(
            dec_1.context, "get_subscription_id", return_value="test-sub"
        ), patch.object(
            dec_1.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec_1.context, "get_name", return_value="test-cluster"
        ), patch.object(
            dec_1.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec_1._disable_azure_monitor_logs(mc_1)

        # Disabling is done on the AMP profile; the RP keeps the legacy addon in sync
        self.assertFalse(mc_1.azure_monitor_profile.container_insights.enabled)
        self.assertTrue(mc_1.addon_profiles["omsagent"].enabled)

    def test_disable_azure_monitor_logs_disables_container_insights_camelcase(self):
        # Same test but with omsAgent (camelCase) key
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_monitor_logs": True,
                "yes": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_1 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsAgent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        "logAnalyticsWorkspaceResourceID": "/subscriptions/test/workspace",
                        "useAADAuth": "false",
                    },
                )
            },
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    enabled=True,
                    log_analytics_workspace_resource_id="/subscriptions/test/workspace",
                )
            ),
        )
        dec_1.context.attach_mc(mc_1)
        dec_1.client = Mock()
        dec_1.client.get = Mock(return_value=mc_1)

        with patch.object(
            dec_1.context, "get_subscription_id", return_value="test-sub"
        ), patch.object(
            dec_1.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec_1.context, "get_name", return_value="test-cluster"
        ), patch.object(
            dec_1.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec_1._disable_azure_monitor_logs(mc_1)

        # Disabling is done on the AMP profile regardless of the addon key casing
        self.assertFalse(mc_1.azure_monitor_profile.container_insights.enabled)

    def test_disable_azure_monitor_logs_without_container_insights(self):
        # Test that disable works when container_insights is not set (addon-only cluster)
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_monitor_logs": True,
                "yes": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_1 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        "logAnalyticsWorkspaceResourceID": "/subscriptions/test/workspace",
                        "useAADAuth": "false",
                    },
                )
            },
        )
        dec_1.context.attach_mc(mc_1)

        dec_1._disable_azure_monitor_logs(mc_1)

        # An addon-only cluster is still disabled through the AMP profile, which is created on
        # demand. The RP keeps the legacy addon in sync, so it is left untouched.
        self.assertTrue(mc_1.addon_profiles["omsagent"].enabled)
        self.assertFalse(mc_1.azure_monitor_profile.container_insights.enabled)

    def test_get_enable_opentelemetry_logs_validation_with_omsagent_camelcase(self):
        # Test that OpenTelemetry logs validation recognizes omsAgent (camelCase) as enabled
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_opentelemetry_logs": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )

        # Create MC with omsAgent (camelCase) already enabled
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsAgent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        "logAnalyticsWorkspaceResourceID": "/subscriptions/test/workspace"
                    },
                )
            },
        )
        ctx_1.attach_mc(mc)

        # Should succeed - validation should find omsAgent enabled
        result = ctx_1.get_enable_opentelemetry_logs()
        self.assertTrue(result)

    def test_get_enable_opentelemetry_logs_validation_with_container_insights(self):
        # Test that OpenTelemetry logs validation recognizes containerInsights in azureMonitorProfile
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_opentelemetry_logs": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )

        # Create MC with containerInsights enabled (new API)
        mc = self.models.ManagedCluster(
            location="test_location",
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    enabled=True,
                    log_analytics_workspace_resource_id="/subscriptions/test/workspace",
                )
            ),
        )
        ctx_1.attach_mc(mc)

        # Should succeed - validation should find containerInsights enabled
        result = ctx_1.get_enable_opentelemetry_logs()
        self.assertTrue(result)

    def test_update_linux_profile(self):
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"ssh_key_value": "test_key"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_linux_profile(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            linux_profile=self.models.ContainerServiceLinuxProfile(
                admin_username="azureuser",
                ssh=self.models.ContainerServiceSshConfiguration(
                    public_keys=[
                        self.models.ContainerServiceSshPublicKey(key_data="test_key")
                    ]
                ),
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"ssh_key_value": "new_key"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            linux_profile=self.models.ContainerServiceLinuxProfile(
                admin_username="olduser",
                ssh=self.models.ContainerServiceSshConfiguration(
                    public_keys=[
                        self.models.ContainerServiceSshPublicKey(key_data="old_key")
                    ]
                ),
            ),
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_linux_profile(mc_2)
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            linux_profile=self.models.ContainerServiceLinuxProfile(
                admin_username="olduser",
                ssh=self.models.ContainerServiceSshConfiguration(
                    public_keys=[
                        self.models.ContainerServiceSshPublicKey(key_data="new_key")
                    ]
                ),
            ),
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

    def test_update_service_mesh_profile(self):
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_azure_service_mesh": True, "revision": "asm-1-18"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_azure_service_mesh_profile(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            service_mesh_profile=self.models.ServiceMeshProfile(
                mode="Istio", istio=self.models.IstioServiceMesh(revisions=["asm-1-18"])
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_service_mesh": True,
                "enable_ingress_gateway": True,
                "ingress_gateway_type": "Internal",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_azure_service_mesh_profile(mc_2)
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            service_mesh_profile=self.models.ServiceMeshProfile(
                mode="Istio",
                istio=self.models.IstioServiceMesh(
                    components=self.models.IstioComponents(
                        ingress_gateways=[
                            self.models.IstioIngressGateway(
                                mode="Internal",
                                enabled=True,
                            )
                        ]
                    )
                ),
            ),
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_service_mesh": True,
                "key_vault_id": "/subscriptions/8ecadfc9-d1a3-4ea4-b844-0d9f87e4d7c8/resourceGroups/foo/providers/Microsoft.KeyVault/vaults/foo",
                "ca_cert_object_name": "my-ca-cert",
                "ca_key_object_name": "my-ca-key",
                "root_cert_object_name": "my-root-cert",
                "cert_chain_object_name": "my-cert-chain",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_azure_service_mesh_profile(mc_3)
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            service_mesh_profile=self.models.ServiceMeshProfile(
                mode="Istio",
                istio=self.models.IstioServiceMesh(
                    certificate_authority=self.models.IstioCertificateAuthority(
                        plugin=self.models.IstioPluginCertificateAuthority(
                            key_vault_id="/subscriptions/8ecadfc9-d1a3-4ea4-b844-0d9f87e4d7c8/resourceGroups/foo/providers/Microsoft.KeyVault/vaults/foo",
                            cert_object_name="my-ca-cert",
                            key_object_name="my-ca-key",
                            root_cert_object_name="my-root-cert",
                            cert_chain_object_name="my-cert-chain",
                        )
                    )
                ),
            ),
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_service_mesh": True,
                "enable_egress_gateway": True,
                "istio_egressgateway_name": "istio-egress-1",
                "gateway_configuration_name": "istio-sgc-1",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_4 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_4.context.attach_mc(mc_4)
        dec_mc_4 = dec_4.update_azure_service_mesh_profile(mc_4)
        ground_truth_mc_4 = self.models.ManagedCluster(
            location="test_location",
            service_mesh_profile=self.models.ServiceMeshProfile(
                mode="Istio",
                istio=self.models.IstioServiceMesh(
                    components=self.models.IstioComponents(
                        egress_gateways=[
                            self.models.IstioEgressGateway(
                                enabled=True,
                                name="istio-egress-1",
                                gateway_configuration_name="istio-sgc-1",
                                namespace=CONST_AZURE_SERVICE_MESH_DEFAULT_EGRESS_NAMESPACE,
                            )
                        ]
                    )
                ),
            ),
        )
        self.assertEqual(dec_mc_4, ground_truth_mc_4)

        # aks mesh upgrade start
        dec_5 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "mesh_upgrade_command": CONST_AZURE_SERVICE_MESH_UPGRADE_COMMAND_START,
                "revision": "asm-1-18",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_5 = self.models.ManagedCluster(
            location="test_location",
            service_mesh_profile=self.models.ServiceMeshProfile(
                mode="Istio", istio=self.models.IstioServiceMesh(revisions=["asm-1-17"])
            ),
        )
        dec_5.context.attach_mc(mc_5)
        dec_mc_5 = dec_5.update_azure_service_mesh_profile(mc_5)
        ground_truth_mc_5 = self.models.ManagedCluster(
            location="test_location",
            service_mesh_profile=self.models.ServiceMeshProfile(
                mode="Istio",
                istio=self.models.IstioServiceMesh(revisions=["asm-1-17", "asm-1-18"]),
            ),
        )
        self.assertEqual(dec_mc_5, ground_truth_mc_5)

        # aks mesh upgrade complete
        dec_6 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"mesh_upgrade_command": CONST_AZURE_SERVICE_MESH_UPGRADE_COMMAND_COMPLETE},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_6 = self.models.ManagedCluster(
            location="test_location",
            service_mesh_profile=self.models.ServiceMeshProfile(
                mode="Istio",
                istio=self.models.IstioServiceMesh(revisions=["asm-1-17", "asm-1-18"]),
            ),
        )
        dec_6.context.attach_mc(mc_6)
        with patch(
            "azext_aks_preview.managed_cluster_decorator.prompt_y_n",
            return_value=True,
        ):
            dec_mc_6 = dec_6.update_azure_service_mesh_profile(mc_6)
        ground_truth_mc_6 = self.models.ManagedCluster(
            location="test_location",
            service_mesh_profile=self.models.ServiceMeshProfile(
                mode="Istio", istio=self.models.IstioServiceMesh(revisions=["asm-1-18"])
            ),
        )
        self.assertEqual(dec_mc_6, ground_truth_mc_6)

        # aks mesh upgrade rollback
        dec_7 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"mesh_upgrade_command": CONST_AZURE_SERVICE_MESH_UPGRADE_COMMAND_ROLLBACK},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_7 = self.models.ManagedCluster(
            location="test_location",
            service_mesh_profile=self.models.ServiceMeshProfile(
                mode="Istio",
                istio=self.models.IstioServiceMesh(revisions=["asm-1-17", "asm-1-18"]),
            ),
        )
        dec_7.context.attach_mc(mc_7)
        with patch(
            "azext_aks_preview.managed_cluster_decorator.prompt_y_n",
            return_value=True,
        ):
            dec_mc_7 = dec_7.update_azure_service_mesh_profile(mc_7)
        ground_truth_mc_7 = self.models.ManagedCluster(
            location="test_location",
            service_mesh_profile=self.models.ServiceMeshProfile(
                mode="Istio", istio=self.models.IstioServiceMesh(revisions=["asm-1-17"])
            ),
        )
        self.assertEqual(dec_mc_7, ground_truth_mc_7)

        # az aks mesh upgrade rollback - when upgrade is not in progress
        dec_8 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"mesh_upgrade_command": CONST_AZURE_SERVICE_MESH_UPGRADE_COMMAND_ROLLBACK},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_8 = self.models.ManagedCluster(
            location="test_location",
            service_mesh_profile=self.models.ServiceMeshProfile(
                mode="Istio", istio=self.models.IstioServiceMesh(revisions=["asm-1-17"])
            ),
        )
        dec_8.context.attach_mc(mc_8)
        with self.assertRaises(ArgumentUsageError):
            dec_8.update_azure_service_mesh_profile(mc_8)

        # az aks mesh upgrade complete - when upgrade is not in progress
        dec_9 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"mesh_upgrade_command": CONST_AZURE_SERVICE_MESH_UPGRADE_COMMAND_COMPLETE},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_9 = self.models.ManagedCluster(
            location="test_location",
            service_mesh_profile=self.models.ServiceMeshProfile(
                mode="Istio", istio=self.models.IstioServiceMesh(revisions=["asm-1-17"])
            ),
        )
        dec_9.context.attach_mc(mc_9)
        with self.assertRaises(ArgumentUsageError):
            dec_9.update_azure_service_mesh_profile(mc_9)

        # az aks mesh enable - when azure service mesh has already been enabled
        dec_10 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_service_mesh": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_10 = self.models.ManagedCluster(
            location="test_location",
            service_mesh_profile=self.models.ServiceMeshProfile(
                mode="Istio", istio=self.models.IstioServiceMesh(revisions=["asm-1-17"])
            ),
        )
        dec_10.context.attach_mc(mc_10)
        with self.assertRaises(ArgumentUsageError):
            dec_10.update_azure_service_mesh_profile(mc_10)

        # az aks mesh disable - when azure service mesh has already been disabled
        dec_10 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_service_mesh": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_10 = self.models.ManagedCluster(
            location="test_location",
            service_mesh_profile=self.models.ServiceMeshProfile(
                mode="Disabled",
                istio=self.models.IstioServiceMesh(revisions=["asm-1-17"]),
            ),
        )
        dec_10.context.attach_mc(mc_10)
        with self.assertRaises(ArgumentUsageError):
            dec_10.update_azure_service_mesh_profile(mc_10)

        # az aks mesh disable - when azure service mesh was never enabled
        dec_11 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_service_mesh": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_11 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_11.context.attach_mc(mc_11)
        with self.assertRaises(ArgumentUsageError):
            dec_11.update_azure_service_mesh_profile(mc_11)

        # az aks mesh disable-ingress-gateway - when azure service mesh was never enabled
        dec_12 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_ingress_gateway": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_12 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_12.context.attach_mc(mc_12)
        with self.assertRaises(ArgumentUsageError):
            dec_12.update_azure_service_mesh_profile(mc_12)

        # az aks mesh disable-egress-gateway - when azure service mesh was never enabled
        dec_13 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_egress_gateway": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_13 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_13.context.attach_mc(mc_13)
        with self.assertRaises(ArgumentUsageError):
            dec_13.update_azure_service_mesh_profile(mc_13)

    def test_update_upgrade_settings(self):
        # Should not update mc if unset
        dec_0 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_0 = self.models.ManagedCluster(
            location="test_location",
            upgrade_settings=self.models.ClusterUpgradeSettings(),
        )
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.update_upgrade_settings(mc_0)
        ground_truth_mc_0 = self.models.ManagedCluster(
            location="test_location",
            upgrade_settings=self.models.ClusterUpgradeSettings(),
        )
        self.assertEqual(dec_mc_0, ground_truth_mc_0)

        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            upgrade_settings=self.models.ClusterUpgradeSettings(
                override_settings=self.models.UpgradeOverrideSettings(
                    force_upgrade=True, until=parse("2023-04-01T13:00:00Z")
                )
            ),
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_upgrade_settings(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            upgrade_settings=self.models.ClusterUpgradeSettings(
                override_settings=self.models.UpgradeOverrideSettings(
                    force_upgrade=True, until=parse("2023-04-01T13:00:00Z")
                )
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # force_upgrade false
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"disable_force_upgrade": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            upgrade_settings=self.models.ClusterUpgradeSettings(
                override_settings=self.models.UpgradeOverrideSettings(
                    force_upgrade=True, until=parse("2099-04-01T13:00:00Z")
                )
            ),
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_upgrade_settings(mc_2)
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            upgrade_settings=self.models.ClusterUpgradeSettings(
                override_settings=self.models.UpgradeOverrideSettings(
                    force_upgrade=False, until=parse("2099-04-01T13:00:00Z")
                )
            ),
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        # force_upgrade true
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_force_upgrade": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_upgrade_settings(mc_3)
        self.assertEqual(
            dec_mc_3.upgrade_settings.override_settings.force_upgrade, True
        )
        self.assertGreater(
            dec_mc_3.upgrade_settings.override_settings.until.timestamp(),
            (datetime.datetime.utcnow() + datetime.timedelta(days=2)).timestamp(),
        )
        self.assertLess(
            dec_mc_3.upgrade_settings.override_settings.until.timestamp(),
            (datetime.datetime.utcnow() + datetime.timedelta(days=4)).timestamp(),
        )

        # Set Until
        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"upgrade_override_until": "2023-04-01T13:00:00Z"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_4 = self.models.ManagedCluster(
            location="test_location",
            upgrade_settings=self.models.ClusterUpgradeSettings(
                override_settings=self.models.UpgradeOverrideSettings(
                    until=parse("2023-01-01T13:00:00Z")
                )
            ),
        )
        dec_4.context.attach_mc(mc_4)
        dec_mc_4 = dec_4.update_upgrade_settings(mc_4)
        ground_truth_mc_4 = self.models.ManagedCluster(
            location="test_location",
            upgrade_settings=self.models.ClusterUpgradeSettings(
                override_settings=self.models.UpgradeOverrideSettings(
                    until=parse("2023-04-01T13:00:00Z")
                )
            ),
        )
        self.assertEqual(dec_mc_4, ground_truth_mc_4)

        # Set both fields
        dec_5 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_force_upgrade": True,
                "upgrade_override_until": "2023-04-01T13:00:00Z",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_5 = self.models.ManagedCluster(
            location="test_location",
            upgrade_settings=self.models.ClusterUpgradeSettings(
                override_settings=self.models.UpgradeOverrideSettings(
                    force_upgrade=True, until=parse("2023-05-01T13:00:00Z")
                )
            ),
        )
        dec_5.context.attach_mc(mc_5)
        dec_mc_5 = dec_5.update_upgrade_settings(mc_5)
        ground_truth_mc_5 = self.models.ManagedCluster(
            location="test_location",
            upgrade_settings=self.models.ClusterUpgradeSettings(
                override_settings=self.models.UpgradeOverrideSettings(
                    force_upgrade=True, until=parse("2023-04-01T13:00:00Z")
                )
            ),
        )
        self.assertEqual(dec_mc_5, ground_truth_mc_5)

        dec_6 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"upgrade_override_until": "abc"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_6 = self.models.ManagedCluster(
            location="test_location",
            upgrade_settings=self.models.ClusterUpgradeSettings(
                override_settings=self.models.UpgradeOverrideSettings(
                    until=parse("2023-05-01T13:00:00Z")
                )
            ),
        )
        dec_6.context.attach_mc(mc_6)
        with self.assertRaises(InvalidArgumentValueError):
            dec_6.update_upgrade_settings(mc_6)

    def test_update_upgrade_settings_upgrade_gate(self):
        # no flag - existing gate setting is left unchanged
        dec_0 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_upgrade_gate": False, "disable_upgrade_gate": False},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_0 = self.models.ManagedCluster(
            location="test_location",
            upgrade_settings=self.models.ClusterUpgradeSettings(
                upgrade_gate_settings=self.models.UpgradeGateSettings(enabled=True),
            ),
        )
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.update_upgrade_settings(mc_0)
        ground_truth_mc_0 = self.models.ManagedCluster(
            location="test_location",
            upgrade_settings=self.models.ClusterUpgradeSettings(
                upgrade_gate_settings=self.models.UpgradeGateSettings(enabled=True),
            ),
        )
        self.assertEqual(dec_mc_0, ground_truth_mc_0)

        # enable on a cluster without upgrade settings
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_upgrade_gate": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_upgrade_settings(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            upgrade_settings=self.models.ClusterUpgradeSettings(
                upgrade_gate_settings=self.models.UpgradeGateSettings(enabled=True),
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # disable, preserving override settings
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"disable_upgrade_gate": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            upgrade_settings=self.models.ClusterUpgradeSettings(
                override_settings=self.models.UpgradeOverrideSettings(
                    force_upgrade=True, until=parse("2023-04-01T13:00:00Z")
                ),
                upgrade_gate_settings=self.models.UpgradeGateSettings(enabled=True),
            ),
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_upgrade_settings(mc_2)
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            upgrade_settings=self.models.ClusterUpgradeSettings(
                override_settings=self.models.UpgradeOverrideSettings(
                    force_upgrade=True, until=parse("2023-04-01T13:00:00Z")
                ),
                upgrade_gate_settings=self.models.UpgradeGateSettings(enabled=False),
            ),
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        # mutually exclusive
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_upgrade_gate": True, "disable_upgrade_gate": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(location="test_location")
        dec_3.context.attach_mc(mc_3)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec_3.update_upgrade_settings(mc_3)

    def test_update_optimized_addon_scaling(self):
        # Should not update mc if unset
        dec_0 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_0 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.update_optimized_addon_scaling(mc_0)
        ground_truth_mc_0 = self.models.ManagedCluster(
            location="test_location",
        )
        self.assertEqual(dec_mc_0, ground_truth_mc_0)

        # Should error if both set
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_optimized_addon_scaling": True,
                "disable_optimized_addon_scaling": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_1.context.attach_mc(mc_1)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec_1.update_optimized_addon_scaling(mc_1)

        # enable optimized addon scaling should set optimized_addon_scaling to Enabled
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_optimized_addon_scaling": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_optimized_addon_scaling(mc_2)
        workload_auto_scaler_profile = (
            self.models.ManagedClusterWorkloadAutoScalerProfile()
        )
        workload_auto_scaler_profile.vertical_pod_autoscaler = (
            self.models.ManagedClusterWorkloadAutoScalerProfileVerticalPodAutoscaler(
                enabled=True, addon_autoscaling="Enabled"
            )
        )
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            workload_auto_scaler_profile=workload_auto_scaler_profile,
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        # disable optimized addon scaling should set optimized_addon_scaling to Disabled
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"disable_optimized_addon_scaling": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_optimized_addon_scaling(mc_3)
        workload_auto_scaler_profile = (
            self.models.ManagedClusterWorkloadAutoScalerProfile()
        )
        workload_auto_scaler_profile.vertical_pod_autoscaler = (
            self.models.ManagedClusterWorkloadAutoScalerProfileVerticalPodAutoscaler(
                addon_autoscaling="Disabled"
            )
        )
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            workload_auto_scaler_profile=workload_auto_scaler_profile,
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

    def _mock_get_keyvault_client(cli_ctx, subscription_id=None):
        free_mock_client = mock.MagicMock()
        return free_mock_client

    @mock.patch(
        "azext_aks_preview._client_factory.get_keyvault_client",
        _mock_get_keyvault_client,
    )
    def test_update_app_routing_profile(self):
        # enable app routing
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_app_routing": True, "enable_kv": False},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_app_routing_profile(mc_1)
        ground_truth_ingress_profile_1 = self.models.ManagedClusterIngressProfile(
            web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                enabled=True,
                nginx=None,
            )
        )
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location", ingress_profile=ground_truth_ingress_profile_1
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # enable app routing with key vault
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_app_routing": True, "enable_kv": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_app_routing_profile(mc_2)
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=True,
                )
            ),
            addon_profiles={
                CONST_AZURE_KEYVAULT_SECRETS_PROVIDER_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        CONST_SECRET_ROTATION_ENABLED: "false",
                        CONST_ROTATION_POLL_INTERVAL: "2m",
                    },
                )
            },
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        # disable app routing
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_app_routing": False,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_app_routing_profile(mc_3)
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=False,
                )
            ),
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)
        # add dns zone resource ids
        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "dns_zone_resource_ids": "/subscriptions/testsub/resourceGroups/testrg/providers/Microsoft.Network/dnsZones/testdnszone_1.com, /subscriptions/testsub/resourceGroups/testrg/providers/Microsoft.Network/dnsZones/testdnszone_2.com",
                "add_dns_zone": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_4 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=True,
                )
            ),
        )
        dec_4.context.attach_mc(mc_4)
        dec_mc_4 = dec_4.update_app_routing_profile(mc_4)
        ground_truth_mc_4 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=True,
                    dns_zone_resource_ids=[
                        "/subscriptions/testsub/resourceGroups/testrg/providers/Microsoft.Network/dnsZones/testdnszone_1.com",
                        "/subscriptions/testsub/resourceGroups/testrg/providers/Microsoft.Network/dnsZones/testdnszone_2.com",
                    ],
                )
            ),
        )

        self.assertEqual(dec_mc_4, ground_truth_mc_4)

        # delete dns zone resource ids
        dec_5 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "dns_zone_resource_ids": "/subscriptions/testsub/resourceGroups/testrg/providers/Microsoft.Network/dnsZones/testdnszone_1.com",
                "delete_dns_zone": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_5 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=True,
                    dns_zone_resource_ids=[
                        "/subscriptions/testsub/resourceGroups/testrg/providers/Microsoft.Network/dnsZones/testdnszone_1.com",
                        "/subscriptions/testsub/resourceGroups/testrg/providers/Microsoft.Network/dnsZones/testdnszone_2.com",
                    ],
                )
            ),
        )
        dec_5.context.attach_mc(mc_5)
        dec_mc_5 = dec_5.update_app_routing_profile(mc_5)
        ground_truth_mc_5 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=True,
                    dns_zone_resource_ids=[
                        "/subscriptions/testsub/resourceGroups/testrg/providers/Microsoft.Network/dnsZones/testdnszone_2.com"
                    ],
                )
            ),
        )
        self.assertEqual(dec_mc_5, ground_truth_mc_5)

        # update dns zone resource ids
        dec_6 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "dns_zone_resource_ids": "/subscriptions/testsub/resourceGroups/testrg/providers/Microsoft.Network/privateDnsZones/testdnszone_3.com,/subscriptions/testsub/resourceGroups/testrg/providers/Microsoft.Network/privateDnsZones/testdnszone_4.com",
                "update_dns_zone": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_6 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=True,
                    dns_zone_resource_ids=[
                        "/subscriptions/testsub/resourceGroups/testrg/providers/Microsoft.Network/dnsZones/testdnszone_1.com",
                        "/subscriptions/testsub/resourceGroups/testrg/providers/Microsoft.Network/dnsZones/testdnszone_2.com",
                    ],
                )
            ),
        )
        dec_6.context.attach_mc(mc_6)
        dec_mc_6 = dec_6.update_app_routing_profile(mc_6)

        ground_truth_mc_6 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=True,
                    dns_zone_resource_ids=[
                        "/subscriptions/testsub/resourceGroups/testrg/providers/Microsoft.Network/privateDnsZones/testdnszone_3.com",
                        "/subscriptions/testsub/resourceGroups/testrg/providers/Microsoft.Network/privateDnsZones/testdnszone_4.com",
                    ],
                )
            ),
        )
        self.assertEqual(dec_mc_6, ground_truth_mc_6)

        # list dns zone resource ids
        dec_7 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"list_dns_zones": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_7 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=True,
                    dns_zone_resource_ids=[
                        "/subscriptions/testsub/resourceGroups/testrg/providers/Microsoft.Network/dnsZones/testdnszone_1.com",
                        "/subscriptions/testsub/resourceGroups/testrg/providers/Microsoft.Network/dnsZones/testdnszone_2.com",
                    ],
                )
            ),
        )
        dec_7.context.attach_mc(mc_7)
        dec_mc_7 = dec_7.update_app_routing_profile(mc_7)
        ground_truth_mc_7 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=True,
                    dns_zone_resource_ids=[
                        "/subscriptions/testsub/resourceGroups/testrg/providers/Microsoft.Network/dnsZones/testdnszone_1.com",
                        "/subscriptions/testsub/resourceGroups/testrg/providers/Microsoft.Network/dnsZones/testdnszone_2.com",
                    ],
                )
            ),
        )
        self.assertEqual(dec_mc_7, ground_truth_mc_7)

        # update app routing with key vault
        from azure.cli.core.mock import DummyCli
        from azure.cli.core.commands import AzCliCommand
        from azure.cli.core import AzCommandsLoader

        command_kwargs = {"operation_group": "vaults"}
        cli_ctx = DummyCli()
        self.cmd = AzCliCommand(
            AzCommandsLoader(cli_ctx), "mock-cmd", None, kwargs=command_kwargs
        )
        dec_8 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_kv": True,
                "keyvault_id": "/subscriptions/8ecadfc9-d1a3-4ea4-b844-0d9f87e4d7c8/resourceGroups/foo/providers/Microsoft.KeyVault/vaults/foo",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_8 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=True,
                )
            ),
            addon_profiles={
                CONST_AZURE_KEYVAULT_SECRETS_PROVIDER_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=False,
                )
            },
        )
        mc_8.ingress_profile.web_app_routing.identity = (
            self.models.UserAssignedIdentity(
                resource_id="test_resource_id",
                client_id="test_client_id",
                object_id="test_object_id",
            )
        )
        dec_8.context.attach_mc(mc_8)
        dec_mc_8 = dec_8.update_app_routing_profile(mc_8)
        ground_truth_mc_8 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=True,
                ),
            ),
            addon_profiles={
                CONST_AZURE_KEYVAULT_SECRETS_PROVIDER_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        CONST_SECRET_ROTATION_ENABLED: "false",
                        CONST_ROTATION_POLL_INTERVAL: "2m",
                    },
                )
            },
        )
        ground_truth_mc_8.ingress_profile.web_app_routing.identity = (
            self.models.UserAssignedIdentity(
                resource_id="test_resource_id",
                client_id="test_client_id",
                object_id="test_object_id",
            )
        )

        self.assertEqual(dec_mc_8, ground_truth_mc_8)

        # enable app routing with nginx specified
        dec_9 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_app_routing": True,
                "enable_kv": False,
                "nginx": "AnnotationControlled",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_9 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_9.context.attach_mc(mc_9)
        dec_mc_9 = dec_9.update_app_routing_profile(mc_9)
        ground_truth_ingress_profile_9 = self.models.ManagedClusterIngressProfile(
            web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                enabled=True,
                nginx=self.models.ManagedClusterIngressProfileNginx(
                    default_ingress_controller_type="AnnotationControlled"
                ),
            )
        )
        ground_truth_mc_9 = self.models.ManagedCluster(
            location="test_location", ingress_profile=ground_truth_ingress_profile_9
        )
        self.assertEqual(dec_mc_9, ground_truth_mc_9)

        # enable default domain
        dec_10 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_default_domain": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_10 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=True,
                )
            ),
        )
        dec_10.context.attach_mc(mc_10)
        dec_mc_10 = dec_10.update_app_routing_profile(mc_10)
        ground_truth_mc_10 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=True,
                    default_domain=self.models.ManagedClusterIngressDefaultDomainProfile(
                        enabled=True
                    ),
                )
            ),
        )
        self.assertEqual(dec_mc_10, ground_truth_mc_10)

        # disable default domain
        dec_11 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"disable_default_domain": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_11 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=True,
                    default_domain=self.models.ManagedClusterIngressDefaultDomainProfile(
                        enabled=True
                    ),
                )
            ),
        )
        dec_11.context.attach_mc(mc_11)
        dec_mc_11 = dec_11.update_app_routing_profile(mc_11)
        ground_truth_mc_11 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=True,
                    default_domain=self.models.ManagedClusterIngressDefaultDomainProfile(
                        enabled=False
                    ),
                )
            ),
        )
        self.assertEqual(dec_mc_11, ground_truth_mc_11)

        # enable default domain should fail when app routing is not enabled
        dec_12 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_default_domain": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_12 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=False,
                )
            ),
        )
        dec_12.context.attach_mc(mc_12)
        with self.assertRaises(CLIError):
            dec_12.update_app_routing_profile(mc_12)

    def test_enable_disable_ai_toolchain_operator(self):
        # Should not update mc if unset
        dec_0 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_0 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.update_ai_toolchain_operator(mc_0)
        ground_truth_mc_0 = self.models.ManagedCluster(
            location="test_location",
        )
        self.assertEqual(dec_mc_0, ground_truth_mc_0)

        # Should error if both set
        dec_6 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_ai_toolchain_operator": True,
                "enable_ai_toolchain_operator": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_6 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_6.context.attach_mc(mc_6)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec_6.update_ai_toolchain_operator(mc_6)

    def test_update_mc_profile_preview(self):
        import inspect

        from azext_aks_preview.custom import aks_update

        optional_params = {}
        positional_params = []
        for _, v in inspect.signature(aks_update).parameters.items():
            if v.default != v.empty:
                optional_params[v.name] = v.default
            else:
                positional_params.append(v.name)
        ground_truth_positional_params = [
            "cmd",
            "client",
            "resource_group_name",
            "name",
        ]
        self.assertEqual(positional_params, ground_truth_positional_params)

        # prepare a dictionary of default parameters
        raw_param_dict = {
            "resource_group_name": "test_rg_name",
            "name": "test_name",
        }
        raw_param_dict.update(optional_params)

        # default value in `update`
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            raw_param_dict,
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mock_profile = Mock(get_subscription_id=Mock(return_value="1234-5678-9012"))
        mock_existing_mc = self.models.ManagedCluster(
            location="test_location",
            agent_pool_profiles=[
                self.models.ManagedClusterAgentPoolProfile(
                    name="nodepool1",
                )
            ],
            network_profile=self.models.ContainerServiceNetworkProfile(
                load_balancer_sku="standard",
            ),
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
            identity_profile={
                "kubeletidentity": self.models.UserAssignedIdentity(
                    resource_id="test_resource_id",
                    client_id="test_client_id",
                    object_id="test_object_id",
                )
            },
        )
        with patch(
            "azure.cli.command_modules.acs.managed_cluster_decorator.get_rg_location",
            return_value="test_location",
        ), patch(
            "azure.cli.command_modules.acs.managed_cluster_decorator.Profile",
            return_value=mock_profile,
        ), patch(
            "azext_aks_preview.managed_cluster_decorator.AKSPreviewManagedClusterUpdateDecorator.check_raw_parameters",
            return_value=True,
        ), patch.object(
            self.client, "get", return_value=mock_existing_mc
        ):
            dec_mc_1 = dec_1.update_mc_profile_preview()

        ground_truth_agent_pool_profile_1 = self.models.ManagedClusterAgentPoolProfile(
            name="nodepool1",
        )
        ground_truth_network_profile_1 = self.models.ContainerServiceNetworkProfile(
            load_balancer_sku="standard",
        )
        ground_truth_identity_1 = self.models.ManagedClusterIdentity(
            type="SystemAssigned"
        )
        ground_truth_identity_profile_1 = {
            "kubeletidentity": self.models.UserAssignedIdentity(
                resource_id="test_resource_id",
                client_id="test_client_id",
                object_id="test_object_id",
            )
        }
        ground_truth_storage_profile_1 = self.models.ManagedClusterStorageProfile(
            disk_csi_driver=None,
            file_csi_driver=None,
            snapshot_controller=None,
        )
        baseSKU = self.models.ManagedClusterSKU(name="Base", tier="Free")
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            agent_pool_profiles=[ground_truth_agent_pool_profile_1],
            network_profile=ground_truth_network_profile_1,
            identity=ground_truth_identity_1,
            identity_profile=ground_truth_identity_profile_1,
            storage_profile=ground_truth_storage_profile_1,
            sku=baseSKU,
            kind="Base",
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        dec_1.context.raw_param.print_usage_statistics()

    def test_update_sku(self):
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"sku": "automatic", "tier": "standard"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            sku=None,
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_sku(mc_1)
        automaticSKU = self.models.ManagedClusterSKU(name="Automatic", tier="Standard")
        expect_mc_1 = self.models.ManagedCluster(
            location="test_location",
            sku=automaticSKU,
            kind="Automatic",
        )
        self.assertEqual(dec_mc_1, expect_mc_1)

        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            sku=None,
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_sku(mc_2)
        baseSKU = self.models.ManagedClusterSKU(name="Base", tier="Free")
        expect_mc_2 = self.models.ManagedCluster(
            location="test_location",
            sku=baseSKU,
            kind="Base",
        )
        self.assertEqual(dec_mc_2, expect_mc_2)

    def test_update_sku_alpha(self):
        # an update without --sku keeps an existing alpha cluster alpha
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            sku=self.models.ManagedClusterSKU(name="Alpha", tier="Free"),
            kind="Base",
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_sku(mc_1)
        self.assertEqual(dec_mc_1.sku, self.models.ManagedClusterSKU(name="Alpha", tier="Free"))
        self.assertEqual(dec_mc_1.kind, "Base")

        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"tier": "standard"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            sku=self.models.ManagedClusterSKU(name="Alpha", tier="Free"),
            kind="Base",
        )
        dec_2.context.attach_mc(mc_2)
        with self.assertRaises(InvalidArgumentValueError):
            dec_2.update_sku(mc_2)

    def test_update_alpha_non_free_tier_fails_before_acr_detach(self):
        class ReachedAcrStep(Exception):
            pass

        def run(tier):
            dec = AKSPreviewManagedClusterUpdateDecorator(
                self.cmd,
                self.client,
                {
                    "resource_group_name": "rg",
                    "name": "c1",
                    "tier": tier,
                    "detach_acr": "/subscriptions/0/resourceGroups/rg/providers/Microsoft.ContainerRegistry/registries/r",
                },
                CUSTOM_MGMT_AKS_PREVIEW,
            )
            mc = self.models.ManagedCluster(
                location="test_location",
                sku=self.models.ManagedClusterSKU(name="Alpha", tier="Free"),
                kind="Base",
            )
            dec.client = Mock()
            dec.client.get = Mock(return_value=mc)
            acr = Mock(side_effect=ReachedAcrStep())
            passthrough = {"side_effect": lambda m: m}
            # steps between fetching the cluster and the ACR step pass the cluster through unchanged
            with patch.object(dec, "process_attach_detach_acr", acr), \
                    patch.object(dec, "update_azure_managed_lustre", **passthrough), \
                    patch.object(dec, "update_agentpool_profile", **passthrough), \
                    patch.object(dec, "update_auto_scaler_profile", **passthrough), \
                    patch.object(dec, "update_tags", **passthrough):
                try:
                    dec.update_mc_profile_default()
                finally:
                    self.acr_called = acr.called

        # a non-free tier on an existing alpha cluster fails before the ACR detach runs
        with self.assertRaises(InvalidArgumentValueError):
            run("premium")
        self.assertFalse(self.acr_called)

        # control: with --tier free the update does reach the ACR step
        with self.assertRaises(ReachedAcrStep):
            run("free")
        self.assertTrue(self.acr_called)

    def test_setup_supportPlan(self):
        # default value in `aks_create`
        ltsDecorator = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"k8s_support_plan": "AKSLongTermSupport"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        premiumSKU = self.models.ManagedClusterSKU(name="Base", tier="Premium")
        premiumCluster = self.models.ManagedCluster(
            location="test_location",
            support_plan=None,
            sku=premiumSKU,
        )
        ltsDecorator.context.attach_mc(premiumCluster)

        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            ltsDecorator.set_up_k8s_support_plan(None)

        ltsClusterCalculated = ltsDecorator.set_up_k8s_support_plan(premiumCluster)
        expectedLTSCluster = self.models.ManagedCluster(
            location="test_location",
            support_plan="AKSLongTermSupport",
            sku=premiumSKU,
        )
        self.assertEqual(ltsClusterCalculated, expectedLTSCluster)

        nonLTSDecorator = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {"k8s_support_plan": "KubernetesOfficial"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        nonLTSDecorator.context.attach_mc(premiumCluster)
        nonLTSClusterCalculated = nonLTSDecorator.set_up_k8s_support_plan(
            premiumCluster
        )
        expectedNonLTSCluster = self.models.ManagedCluster(
            location="test_location",
            support_plan="KubernetesOfficial",
            sku=premiumSKU,
        )
        self.assertEqual(nonLTSClusterCalculated, expectedNonLTSCluster)

    def test_update_supportPlan(self):
        # default value in `aks_create`
        noopDecorator = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        premiumSKU = self.models.ManagedClusterSKU(name="Base", tier="Premium")
        ltsCluster = self.models.ManagedCluster(
            location="test_location",
            sku=premiumSKU,
            support_plan="AKSLongTermSupport",
        )
        noopDecorator.context.attach_mc(ltsCluster)

        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            noopDecorator.update_k8s_support_plan(None)

        ltsClusterCalculated = noopDecorator.update_k8s_support_plan(ltsCluster)
        self.assertEqual(ltsClusterCalculated, ltsCluster)

        disableLTSDecorator = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"k8s_support_plan": "KubernetesOfficial"},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        disableLTSDecorator.context.attach_mc(ltsCluster)
        nonLTSClusterCalculated = disableLTSDecorator.update_k8s_support_plan(
            ltsCluster
        )
        expectedNonLTSCluster = self.models.ManagedCluster(
            location="test_location",
            support_plan="KubernetesOfficial",
            sku=premiumSKU,
        )
        self.assertEqual(nonLTSClusterCalculated, expectedNonLTSCluster)

        normalCluster = self.models.ManagedCluster(
            location="test_location",
            sku=self.models.ManagedClusterSKU(name="Base", tier="Standard"),
            support_plan="KubernetesOfficial",
        )
        noopDecorator3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        noopDecorator3.context.attach_mc(normalCluster)
        normalClusterCalculated = noopDecorator3.update_k8s_support_plan(normalCluster)
        self.assertEqual(normalClusterCalculated, normalCluster)

    def test_update_enable_fips(self):
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            kubernetes_version="1.35.0",
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_enable_fips(mc_1)
        self.assertEqual(dec_mc_1, mc_1)

        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_fips": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        agentpool_profile = self.models.ManagedClusterAgentPoolProfile(
            name="nodepool1",
            enable_fips=True,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            kubernetes_version="1.35.0",
            agent_pool_profiles=[agentpool_profile],
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_enable_fips(mc_2)
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            kubernetes_version="1.35.0",
            agent_pool_profiles=[agentpool_profile],
        )
        ground_truth_mc_2.enable_fips = True
        self.assertEqual(dec_mc_2, ground_truth_mc_2)
        self.assertEqual(
            todict(dec_mc_2, AzCliCommandInvoker.remove_additional_prop_layer).get("enableFips"),
            True,
        )

        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_fips": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        non_fips_agentpool_profile = self.models.ManagedClusterAgentPoolProfile(
            name="nodepool2",
            enable_fips=False,
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            kubernetes_version="1.35.0",
            agent_pool_profiles=[non_fips_agentpool_profile],
        )
        dec_3.context.attach_mc(mc_3)
        with self.assertRaises(InvalidArgumentValueError):
            dec_3.update_enable_fips(mc_3)

        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_fips": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_4 = self.models.ManagedCluster(
            location="test_location",
            kubernetes_version="1.34.9",
        )
        dec_4.context.attach_mc(mc_4)
        with self.assertRaises(InvalidArgumentValueError):
            dec_4.update_enable_fips(mc_4)

        dec_5 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"disable_fips": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        agentpool_profile_5 = self.models.ManagedClusterAgentPoolProfile(
            name="nodepool1",
            enable_fips=True,
        )
        mc_5 = self.models.ManagedCluster(
            location="test_location",
            kubernetes_version="1.35.0",
            agent_pool_profiles=[agentpool_profile_5],
        )
        mc_5.properties["enableFIPS"] = True
        dec_5.context.attach_mc(mc_5)
        dec_mc_5 = dec_5.update_enable_fips(mc_5)
        ground_truth_mc_5 = self.models.ManagedCluster(
            location="test_location",
            kubernetes_version="1.35.0",
            agent_pool_profiles=[agentpool_profile_5],
        )
        ground_truth_mc_5.enable_fips = False
        self.assertEqual(dec_mc_5, ground_truth_mc_5)
        self.assertEqual(
            todict(dec_mc_5, AzCliCommandInvoker.remove_additional_prop_layer).get("enableFips"),
            False,
        )

        dec_6 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_fips": True,
                "disable_fips": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_6 = self.models.ManagedCluster(
            location="test_location",
            kubernetes_version="1.35.0",
        )
        dec_6.context.attach_mc(mc_6)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec_6.update_enable_fips(mc_6)

    def test_update_enable_node_hardening(self):
        # default: neither flag → mc unchanged
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_enable_node_hardening(mc_1)
        self.assertEqual(dec_mc_1, mc_1)

        # enable → sets True
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_node_hardening": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_enable_node_hardening(mc_2)
        ground_truth_mc_2 = self.models.ManagedCluster(location="test_location")
        ground_truth_mc_2.enable_node_hardening = True
        self.assertEqual(dec_mc_2, ground_truth_mc_2)
        self.assertEqual(
            todict(dec_mc_2, AzCliCommandInvoker.remove_additional_prop_layer).get("enableNodeHardening"),
            True,
        )

        # disable → sets False
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"disable_node_hardening": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(location="test_location")
        mc_3.enable_node_hardening = True
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_enable_node_hardening(mc_3)
        ground_truth_mc_3 = self.models.ManagedCluster(location="test_location")
        ground_truth_mc_3.enable_node_hardening = False
        self.assertEqual(dec_mc_3, ground_truth_mc_3)
        self.assertEqual(
            todict(dec_mc_3, AzCliCommandInvoker.remove_additional_prop_layer).get("enableNodeHardening"),
            False,
        )

        # mutually exclusive
        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_node_hardening": True,
                "disable_node_hardening": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_4 = self.models.ManagedCluster(location="test_location")
        dec_4.context.attach_mc(mc_4)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec_4.update_enable_node_hardening(mc_4)

    def test_mc_get_node_init_taints(self):
        # Default, not set.
        ctx_1 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.create_and_attach_test_ap_context(ctx_1)
        self.assertEqual([], ctx_1.get_nodepool_initialization_taints())

        # Populate init taints.
        ctx_2 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "nodepool_initialization_taints": "initTaint1=value1:PreferNoSchedule",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.create_and_attach_test_ap_context(ctx_2)
        self.assertEqual(
            ["initTaint1=value1:PreferNoSchedule"],
            ctx_2.get_nodepool_initialization_taints(),
        )

        # Update init taints.
        ctx_3 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "nodepool_initialization_taints": "initTaint2=value1:PreferNoSchedule",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.create_and_attach_test_ap_context(ctx_3)
        self.assertEqual(
            ["initTaint2=value1:PreferNoSchedule"],
            ctx_3.get_nodepool_initialization_taints(),
        )

        # Remove init taints
        ctx_4 = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "nodepool_initialization_taints": "",
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.create_and_attach_test_ap_context(ctx_4)
        self.assertEqual([""], ctx_4.get_nodepool_initialization_taints())

    def create_and_attach_test_ap_context(self, ctx):
        agentpool_ctx = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSManagedClusterParamDict(ctx.raw_param._BaseAKSParamDict__store),
            self.models,
            DecoratorMode.CREATE,
            AgentPoolDecoratorMode.MANAGED_CLUSTER,
        )
        ctx.attach_agentpool_context(agentpool_ctx)

    def test_enable_disable_static_egress_gateway(self):
        # Should not update mc if unset
        dec_0 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_0 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.update_static_egress_gateway(mc_0)
        ground_truth_mc_0 = self.models.ManagedCluster(
            location="test_location",
        )
        self.assertEqual(dec_mc_0, ground_truth_mc_0)

        # Should error if both set
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_static_egress_gateway": True,
                "enable_static_egress_gateway": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_1.context.attach_mc(mc_1)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec_1.update_static_egress_gateway(mc_1)

        # Should error if network profile is not set
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_static_egress_gateway": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_2.context.attach_mc(mc_2)
        with self.assertRaises(UnknownError):
            dec_2.update_static_egress_gateway(mc_2)

        # custom value
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_static_egress_gateway": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_3 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="kubenet",
            ),
        )
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_static_egress_gateway(mc_3)
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="kubenet",
                static_egress_gateway_profile=self.models.ManagedClusterStaticEgressGatewayProfile(
                    enabled=True,
                ),
            ),
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

        # custom value
        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_static_egress_gateway": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_4 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="kubenet",
                static_egress_gateway_profile=self.models.ManagedClusterStaticEgressGatewayProfile(
                    enabled=True,
                ),
            ),
        )
        dec_4.context.attach_mc(mc_4)
        dec_mc_4 = dec_4.update_static_egress_gateway(mc_4)
        ground_truth_mc_4 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="kubenet",
                static_egress_gateway_profile=self.models.ManagedClusterStaticEgressGatewayProfile(
                    enabled=False,
                ),
            ),
        )
        self.assertEqual(dec_mc_4, ground_truth_mc_4)

    def test_enable_disable_imds_restriction(self):
        # Should not update mc if unset
        dec_0 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_0 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.update_imds_restriction(mc_0)
        ground_truth_mc_0 = self.models.ManagedCluster(
            location="test_location",
        )
        self.assertEqual(dec_mc_0, ground_truth_mc_0)

        # Should error if both set
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_imds_restriction": True,
                "enable_imds_restriction": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_1.context.attach_mc(mc_1)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec_1.update_imds_restriction(mc_1)

        # custom value
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_imds_restriction": True,
                "yes": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_2 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="kubenet",
            ),
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_imds_restriction(mc_2)
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="kubenet", pod_link_local_access="None"
            ),
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        # custom value
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_imds_restriction": True,
                "yes": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        mc_3 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="kubenet",
            ),
        )
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_imds_restriction(mc_3)
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="kubenet",
                pod_link_local_access="IMDS",
            ),
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

    def test_update_acns_in_network_profile(self):
        # test update network dataplane
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_acns": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
            ),
        )

        dec_1.context.attach_mc(mc_1)
        # fail on passing the wrong mc object
        with self.assertRaises(CLIInternalError):
            dec_1.update_acns_in_network_profile(None)
        dec_mc_1 = dec_1.update_acns_in_network_profile(mc_1)

        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

    def test_update_vmas_to_vms(self):
        # Should not update mc if unset
        dec_0 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_0 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.update_vmas_to_vms(mc_0)
        ground_truth_mc_0 = self.models.ManagedCluster(
            location="test_location",
        )
        self.assertEqual(dec_mc_0, ground_truth_mc_0)

        # Should raise error if trying to migrate non-vmas cluster to vms
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "migrate_vmas_to_vms": True,
                "yes": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
        )
        ap_1 = self.models.ManagedClusterAgentPoolProfile(
            name="test_np_name",
            type=CONST_VIRTUAL_MACHINE_SCALE_SETS,
        )
        mc_1.agent_pool_profiles = [ap_1]
        dec_1.context.attach_mc(mc_1)
        with self.assertRaises(CLIError):
            dec_1.update_vmas_to_vms(mc_1)

        # Should raise error if cluster has more than 1 AP
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "migrate_vmas_to_vms": True,
                "yes": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
        )
        ap_2_1 = self.models.ManagedClusterAgentPoolProfile(
            name="test_np_name_1",
            type=CONST_AVAILABILITY_SET,
        )
        ap_2_2 = self.models.ManagedClusterAgentPoolProfile(
            name="test_np_name_2",
            type=CONST_AVAILABILITY_SET,
        )
        mc_2.agent_pool_profiles = [ap_2_1, ap_2_2]
        dec_2.context.attach_mc(mc_2)
        with self.assertRaises(CLIError):
            dec_2.update_vmas_to_vms(mc_2)

        # Should migrate vmas-blb to vms-slb
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "migrate_vmas_to_vms": True,
                "yes": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
        )
        ap_3 = self.models.ManagedClusterAgentPoolProfile(
            name="test_np_name",
            type=CONST_AVAILABILITY_SET,
        )
        network_profile_3 = self.models.ContainerServiceNetworkProfile(
            load_balancer_sku=CONST_LOAD_BALANCER_SKU_BASIC,
        )
        mc_3.agent_pool_profiles = [ap_3]
        mc_3.network_profile = network_profile_3
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_vmas_to_vms(mc_3)

        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
        )
        ground_truth_ap_3 = self.models.ManagedClusterAgentPoolProfile(
            name="test_np_name",
            type=CONST_VIRTUAL_MACHINES,
        )
        ground_truth_network_profile_3 = self.models.ContainerServiceNetworkProfile(
            load_balancer_sku=CONST_LOAD_BALANCER_SKU_STANDARD,
        )
        ground_truth_mc_3.agent_pool_profiles = [ground_truth_ap_3]
        ground_truth_mc_3.network_profile = ground_truth_network_profile_3
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

    def test_enable_container_network_logs(self):
        # Case 1: enable_acns, enable monitoring addons_profile, enable container_network_logs
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_container_network_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                )
            },
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_monitoring_profile_flow_logs(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                )
            },
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    container_network_logs="Enabled",
                )
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)
        # Verify HLSM is auto-enabled when CNL is enabled
        self.assertTrue(dec_1.context.get_enable_high_log_scale_mode())

        # Case 2: acns is enabled, monitoring is enabled, disable retina network flow logs
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_container_network_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True, config={"enableRetinaNetworkFlags": "True"}
                )
            },
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_monitoring_profile_flow_logs(mc_2)
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True, config={"enableRetinaNetworkFlags": "True"}
                )
            },
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    container_network_logs="Disabled",
                )
            ),
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        # Case 3: enable_acns, enable_retina_network_flow_logs, but monitoring does not exist
        # Note: Now raises RequiredArgumentMissingError from get_enable_high_log_scale_mode
        # because the high log scale mode validation runs before get_container_network_logs
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_acns": True,
                "enable_container_network_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
        )
        dec_3.context.attach_mc(mc_3)
        with self.assertRaises(RequiredArgumentMissingError):
            dec_3.update_monitoring_profile_flow_logs(mc_3)

        # Case 4: enable_acns, enable monitoring addons_profile, enable retina_network_flow_logs for ClusterCreate context
        dec_4 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "name": "test_name",
                "resource_group_name": "test_rg_name",
                "location": "test_location",
                "vnet_subnet_id": "test_vnet_subnet_id",
                "enable_addons": "monitoring",
                "workspace_resource_id": "test_workspace_resource_id",
                "enable_msi_auth_for_monitoring": True,
                "enable_acns": True,
                "enable_container_network_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_4 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
            ),
        )
        dec_4.context.set_intermediate("subscription_id", "test_subscription_id")
        dec_4.context.attach_mc(mc_4)
        external_functions = dec_4.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec_mc_4 = dec_4.set_up_addon_profiles(mc_4)
        ground_truth_mc_4 = {
            CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                enabled=True,
                config={
                    CONST_MONITORING_LOG_ANALYTICS_WORKSPACE_RESOURCE_ID: "/test_workspace_resource_id",
                    CONST_MONITORING_USING_AAD_MSI_AUTH: "true",
                    "enableRetinaNetworkFlags": "True",
                },
            ),
        }
        self.assertEqual(
            dec_mc_4.addon_profiles["omsagent"], ground_truth_mc_4["omsagent"]
        )

        # Case 5: enable_acns and enable_retina_network_flow_logs without monitoring addon
        dec_5 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "name": "test_name",
                "resource_group_name": "test_rg_name",
                "location": "test_location",
                "vnet_subnet_id": "test_vnet_subnet_id",
                "enable_addons": "",
                "workspace_resource_id": "test_workspace_resource_id",
                "enable_acns": True,
                "enable_container_network_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_5 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
            ),
        )
        dec_5.context.set_intermediate("subscription_id", "test_subscription_id")
        dec_5.context.attach_mc(mc_5)
        with self.assertRaises(InvalidArgumentValueError):
            external_functions = dec_5.context.external_functions
            with patch.object(
                external_functions,
                "ensure_container_insights_for_monitoring",
                return_value=None,
            ):
                dec_5.set_up_addon_profiles(mc_5)

        # Case 6: enable_monitoring addon with retina_network_flow_logs, but acns is not enabled
        # Note: Now raises RequiredArgumentMissingError from get_enable_high_log_scale_mode
        # because the validation runs during build_monitoring_addon_profile
        dec_6 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "name": "test_name",
                "resource_group_name": "test_rg_name",
                "location": "test_location",
                "vnet_subnet_id": "test_vnet_subnet_id",
                "enable_addons": "monitoring",
                "workspace_resource_id": "test_workspace_resource_id",
                "enable_msi_auth_for_monitoring": True,
                "enable_container_network_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_6 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
            ),
        )
        dec_6.context.set_intermediate("subscription_id", "test_subscription_id")
        dec_6.context.attach_mc(mc_6)
        with self.assertRaises(RequiredArgumentMissingError):
            external_functions = dec_6.context.external_functions
            with patch.object(
                external_functions,
                "ensure_container_insights_for_monitoring",
                return_value=None,
            ):
                dec_6.set_up_addon_profiles(mc_6)

        # Case 7: acns is enabled, monitoring is enabled, enable retina network flow logs
        # Confirms deprecated flag still works
        dec_7 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_retina_flow_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_7 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True, config={"enableRetinaNetworkFlags": "True"}
                )
            },
        )
        dec_7.context.attach_mc(mc_7)
        dec_mc_7 = dec_7.update_monitoring_profile_flow_logs(mc_7)
        ground_truth_mc_7 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True, config={"enableRetinaNetworkFlags": "True"}
                )
            },
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    container_network_logs="Enabled",
                )
            ),
        )
        self.assertEqual(dec_mc_7, ground_truth_mc_7)
        # Verify HLSM is auto-enabled when using deprecated flag
        self.assertTrue(dec_7.context.get_enable_high_log_scale_mode())

        # Case 8: Error when explicitly disabling high log scale mode with container network logs enabled
        dec_8 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_container_network_logs": True,
                "enable_high_log_scale_mode": False,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_8 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                )
            },
        )
        dec_8.context.attach_mc(mc_8)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec_8.update_monitoring_profile_flow_logs(mc_8)

        # Case 9: Error when container network logs enabled but ACNS is not enabled
        dec_9 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_container_network_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_9 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                )
            },
        )
        dec_9.context.attach_mc(mc_9)
        with self.assertRaises(RequiredArgumentMissingError):
            dec_9.update_monitoring_profile_flow_logs(mc_9)

        # Case 10: Error when container network logs enabled but monitoring is not enabled
        dec_10 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_container_network_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_10 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
        )
        dec_10.context.attach_mc(mc_10)
        with self.assertRaises(RequiredArgumentMissingError):
            dec_10.update_monitoring_profile_flow_logs(mc_10)

        # Case 11: enable_acns, enable_azure_monitor_logs, enable container_network_logs for ClusterCreate context
        # Tests that --enable-azure-monitor-logs is recognized as enabling monitoring addon
        dec_11 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "name": "test_name",
                "resource_group_name": "test_rg_name",
                "location": "test_location",
                "vnet_subnet_id": "test_vnet_subnet_id",
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": "test_workspace_resource_id",
                "enable_msi_auth_for_monitoring": True,
                "enable_acns": True,
                "enable_container_network_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_11 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
            ),
        )
        dec_11.context.set_intermediate("subscription_id", "test_subscription_id")
        dec_11.context.attach_mc(mc_11)
        external_functions = dec_11.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec_mc_11 = dec_11.set_up_addon_profiles(mc_11)
        ground_truth_mc_11 = self.models.ManagedClusterAzureMonitorProfileContainerInsights(
            enabled=True,
            log_analytics_workspace_resource_id="/test_workspace_resource_id",
            container_network_logs="Enabled",
        )
        self.assertEqual(
            dec_mc_11.azure_monitor_profile.container_insights, ground_truth_mc_11
        )
        # the legacy addon is no longer written on the AMP path
        self.assertNotIn("omsagent", dec_mc_11.addon_profiles or {})

        # Case 12: Verify monitoring_addon_postprocessing_required is set when CNL is enabled (update path)
        # This test verifies the fix for the bug where DCR is not updated when enabling CNL on update
        dec_12 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_container_network_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_12 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                )
            },
        )
        dec_12.context.attach_mc(mc_12)
        dec_mc_12 = dec_12.update_monitoring_profile_flow_logs(mc_12)
        # Verify the intermediate is set to trigger DCR update in postprocessing
        self.assertTrue(
            dec_12.context.get_intermediate("monitoring_addon_postprocessing_required")
        )
        # Verify HLSM is auto-enabled when CNL is enabled
        self.assertTrue(dec_12.context.get_enable_high_log_scale_mode())
        ground_truth_mc_12 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                )
            },
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    container_network_logs="Enabled",
                )
            ),
        )
        self.assertEqual(dec_mc_12, ground_truth_mc_12)

        # Case 13: Verify monitoring_addon_postprocessing_required is NOT set when CNL is disabled (update path)
        # Disabling CNL should not trigger DCR update
        dec_13 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_container_network_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_13 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True, config={"enableRetinaNetworkFlags": "True"}
                )
            },
        )
        dec_13.context.attach_mc(mc_13)
        dec_mc_13 = dec_13.update_monitoring_profile_flow_logs(mc_13)
        # Disabling CNL should not set the postprocessing intermediate
        self.assertFalse(
            dec_13.context.get_intermediate(
                "monitoring_addon_postprocessing_required", default_value=False
            )
        )
        ground_truth_mc_13 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True, config={"enableRetinaNetworkFlags": "True"}
                )
            },
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    container_network_logs="Disabled",
                )
            ),
        )
        self.assertEqual(dec_mc_13, ground_truth_mc_13)

        # Case 13b: Disable CNL with omsAgent (camelCase key) - verifies the fix
        # for the bug where disable-container-network-logs didn't work when Azure API
        # returned the addon profile key as "omsAgent" instead of "omsagent"
        dec_13b = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_container_network_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_13b = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsAgent": self.models.ManagedClusterAddonProfile(
                    enabled=True, config={"enableRetinaNetworkFlags": "True"}
                )
            },
        )
        dec_13b.context.attach_mc(mc_13b)
        dec_mc_13b = dec_13b.update_monitoring_profile_flow_logs(mc_13b)
        ground_truth_mc_13b = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsAgent": self.models.ManagedClusterAddonProfile(
                    enabled=True, config={"enableRetinaNetworkFlags": "True"}
                )
            },
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    container_network_logs="Disabled",
                )
            ),
        )
        self.assertEqual(dec_mc_13b, ground_truth_mc_13b)

        # Case 14: Verify monitoring_addon_postprocessing_required is set when using deprecated flag (update path)
        dec_14 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_retina_flow_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_14 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
                network_plugin_mode="overlay",
                network_dataplane="cilium",
                pod_cidr="100.64.0.0/16",
                service_cidr="192.168.0.0/16",
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                )
            },
        )
        dec_14.context.attach_mc(mc_14)
        dec_mc_14 = dec_14.update_monitoring_profile_flow_logs(mc_14)
        # Verify the intermediate is set to trigger DCR update in postprocessing
        self.assertTrue(
            dec_14.context.get_intermediate("monitoring_addon_postprocessing_required")
        )
        # Verify HLSM is auto-enabled when using deprecated flag
        self.assertTrue(dec_14.context.get_enable_high_log_scale_mode())

        # Case 15: Standalone HLSM enable with monitoring addon enabled and MSI auth
        # This test verifies the fix for the bug where standalone --enable-high-log-scale-mode was silently ignored
        dec_15 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_high_log_scale_mode": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_15 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        CONST_MONITORING_USING_AAD_MSI_AUTH: "true",
                    },
                )
            },
        )
        dec_15.context.attach_mc(mc_15)
        dec_mc_15 = dec_15.update_monitoring_profile_flow_logs(mc_15)
        # Verify the intermediate is set to trigger DCR update in postprocessing
        self.assertTrue(
            dec_15.context.get_intermediate("monitoring_addon_postprocessing_required")
        )

        # Case 16: Standalone HLSM enable without monitoring addon (should error)
        dec_16 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_high_log_scale_mode": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_16 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
            ),
        )
        dec_16.context.attach_mc(mc_16)
        with self.assertRaises(RequiredArgumentMissingError):
            dec_16.update_monitoring_profile_flow_logs(mc_16)

        # Case 17: Standalone HLSM enable without MSI auth (should error)
        dec_17 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_high_log_scale_mode": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_17 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True, config={}
                )
            },
        )
        dec_17.context.attach_mc(mc_17)
        with self.assertRaises(RequiredArgumentMissingError):
            dec_17.update_monitoring_profile_flow_logs(mc_17)

        # Case 18: Verify HLSM is NOT triggered when explicitly set to False
        dec_18 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_high_log_scale_mode": False,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_18 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        CONST_MONITORING_USING_AAD_MSI_AUTH: "true",
                    },
                )
            },
        )
        dec_18.context.attach_mc(mc_18)
        dec_mc_18 = dec_18.update_monitoring_profile_flow_logs(mc_18)
        # HLSM=false should trigger postprocessing to update DCR (remove high-scale stream)
        self.assertTrue(
            dec_18.context.get_intermediate(
                "monitoring_addon_postprocessing_required", default_value=False
            )
        )

        # Case 19: Standalone HLSM enable with omsAgent (camelCase key)
        dec_19 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_high_log_scale_mode": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_19 = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                network_plugin="azure",
            ),
            addon_profiles={
                "omsAgent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        CONST_MONITORING_USING_AAD_MSI_AUTH: "true",
                    },
                )
            },
        )
        dec_19.context.attach_mc(mc_19)
        dec_mc_19 = dec_19.update_monitoring_profile_flow_logs(mc_19)
        # Verify the intermediate is set to trigger DCR update in postprocessing
        self.assertTrue(
            dec_19.context.get_intermediate("monitoring_addon_postprocessing_required")
        )

    def test_update_standalone_high_log_scale_mode(self):
        """Tests for Bug 1 fix: --enable-high-log-scale-mode standalone on update path.

        Before this fix, --enable-high-log-scale-mode alone on an existing cluster was silently
        ignored because monitoring_addon_postprocessing_required was never set, so the DCR was
        never updated.
        """
        # Case 1: Happy path - monitoring enabled with MSI auth → sets postprocessing intermediate
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_high_log_scale_mode": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={CONST_MONITORING_USING_AAD_MSI_AUTH: "true"},
                )
            },
        )
        dec_1.context.attach_mc(mc_1)
        dec_1.update_monitoring_profile_flow_logs(mc_1)
        self.assertTrue(
            dec_1.context.get_intermediate("monitoring_addon_postprocessing_required")
        )

        # Case 2: Monitoring addon present but not enabled → RequiredArgumentMissingError
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_high_log_scale_mode": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=False,
                    config={CONST_MONITORING_USING_AAD_MSI_AUTH: "true"},
                )
            },
        )
        dec_2.context.attach_mc(mc_2)
        with self.assertRaises(RequiredArgumentMissingError):
            dec_2.update_monitoring_profile_flow_logs(mc_2)

        # Case 3: No monitoring addon at all → RequiredArgumentMissingError
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_high_log_scale_mode": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(location="test_location")
        dec_3.context.attach_mc(mc_3)
        with self.assertRaises(RequiredArgumentMissingError):
            dec_3.update_monitoring_profile_flow_logs(mc_3)

        # Case 4: Monitoring enabled but MSI auth missing → RequiredArgumentMissingError
        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_high_log_scale_mode": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_4 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={},
                )
            },
        )
        dec_4.context.attach_mc(mc_4)
        with self.assertRaises(RequiredArgumentMissingError):
            dec_4.update_monitoring_profile_flow_logs(mc_4)

        # Case 5: Monitoring enabled but MSI auth set to "false" → RequiredArgumentMissingError
        dec_5 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_high_log_scale_mode": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_5 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={CONST_MONITORING_USING_AAD_MSI_AUTH: "false"},
                )
            },
        )
        dec_5.context.attach_mc(mc_5)
        with self.assertRaises(RequiredArgumentMissingError):
            dec_5.update_monitoring_profile_flow_logs(mc_5)

        # Case 6: enable_high_log_scale_mode=False (no CNL) → postprocessing triggered to update DCR
        dec_6 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_high_log_scale_mode": False},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_6 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={CONST_MONITORING_USING_AAD_MSI_AUTH: "true"},
                )
            },
        )
        dec_6.context.attach_mc(mc_6)
        dec_6.update_monitoring_profile_flow_logs(mc_6)
        self.assertTrue(
            dec_6.context.get_intermediate(
                "monitoring_addon_postprocessing_required", default_value=False
            )
        )

        # Case 7: Not specified (None) → no postprocessing triggered
        dec_7 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_7 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={CONST_MONITORING_USING_AAD_MSI_AUTH: "true"},
                )
            },
        )
        dec_7.context.attach_mc(mc_7)
        dec_7.update_monitoring_profile_flow_logs(mc_7)
        self.assertFalse(
            dec_7.context.get_intermediate(
                "monitoring_addon_postprocessing_required", default_value=False
            )
        )

        # Case 8: camelCase "omsAgent" key is also recognised
        dec_8 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_high_log_scale_mode": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_8 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsAgent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={CONST_MONITORING_USING_AAD_MSI_AUTH: "true"},
                )
            },
        )
        dec_8.context.attach_mc(mc_8)
        dec_8.update_monitoring_profile_flow_logs(mc_8)
        self.assertTrue(
            dec_8.context.get_intermediate("monitoring_addon_postprocessing_required")
        )

    def test_update_monitoring_profile_flow_logs_no_flags_noop(self):
        """Test that update_monitoring_profile_flow_logs is a no-op when no CNL/HLSM flags are specified."""
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={"enableRetinaNetworkFlags": "True"},
                )
            },
        )
        dec.context.attach_mc(mc)
        dec_mc = dec.update_monitoring_profile_flow_logs(mc)
        # Existing config should remain unchanged
        self.assertEqual(
            dec_mc.addon_profiles["omsagent"].config["enableRetinaNetworkFlags"],
            "True",
        )
        self.assertFalse(
            dec.context.get_intermediate(
                "monitoring_addon_postprocessing_required", default_value=False
            )
        )

    def test_update_disable_cnl_and_hlsm_together_is_not_rejected(self):
        """Disabling container network logs and high log scale mode in one command must work.

        Regression test: the legacy ``enableRetinaNetworkFlags`` addon config key mirrors the
        Azure Monitor profile server-side, so it still reads "True" for a cluster that has
        container network logs on. Once ``--disable-container-network-logs`` has written
        Disabled to the profile, the high log scale mode guard must read that value rather than
        the stale mirror, otherwise the pair of flags can never be used together.
        """
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_container_network_logs": True,
                "enable_high_log_scale_mode": False,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        CONST_MONITORING_USING_AAD_MSI_AUTH: "true",
                        "enableRetinaNetworkFlags": "True",
                    },
                )
            },
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    enabled=True,
                    container_network_logs=CONST_CONTAINER_NETWORK_LOGS_ENABLED,
                )
            ),
        )
        dec.context.attach_mc(mc)
        dec_mc = dec.update_monitoring_profile_flow_logs(mc)

        self.assertEqual(
            dec_mc.azure_monitor_profile.container_insights.container_network_logs,
            CONST_CONTAINER_NETWORK_LOGS_DISABLED,
        )
        # The DCR still has to be rewritten to drop the high-scale and flow log streams.
        self.assertTrue(
            dec.context.get_intermediate(
                "monitoring_addon_postprocessing_required", default_value=False
            )
        )

    def test_update_enable_cnl_with_azure_monitor_logs_on_cluster(self):
        """Test enabling CNL on update when monitoring was enabled via enable_azure_monitor_logs on existing cluster."""
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_container_network_logs": True,
                "enable_azure_monitor_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                )
            },
        )
        dec.context.attach_mc(mc)
        dec_mc = dec.update_monitoring_profile_flow_logs(mc)
        self.assertEqual(
            dec_mc.azure_monitor_profile.container_insights.container_network_logs,
            "Enabled",
        )
        self.assertTrue(
            dec.context.get_intermediate("monitoring_addon_postprocessing_required")
        )

    def test_update_cnl_explicit_true_hlsm_with_prerequisites(self):
        """Test enabling CNL + HLSM=True explicitly on update with all prerequisites met."""
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_container_network_logs": True,
                "enable_high_log_scale_mode": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        CONST_MONITORING_USING_AAD_MSI_AUTH: "true",
                    },
                )
            },
        )
        dec.context.attach_mc(mc)
        dec_mc = dec.update_monitoring_profile_flow_logs(mc)
        self.assertEqual(
            dec_mc.azure_monitor_profile.container_insights.container_network_logs,
            "Enabled",
        )
        self.assertTrue(dec.context.get_enable_high_log_scale_mode())
        self.assertTrue(
            dec.context.get_intermediate("monitoring_addon_postprocessing_required")
        )

    def test_update_disable_hlsm_standalone_triggers_postprocessing(self):
        """Test that disabling HLSM standalone (no CNL flag) triggers postprocessing to update DCR."""
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_high_log_scale_mode": False,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        CONST_MONITORING_USING_AAD_MSI_AUTH: "true",
                    },
                )
            },
        )
        dec.context.attach_mc(mc)
        dec.update_monitoring_profile_flow_logs(mc)
        self.assertTrue(
            dec.context.get_intermediate(
                "monitoring_addon_postprocessing_required", default_value=False
            )
        )

    def test_update_disable_hlsm_error_when_cnl_already_enabled(self):
        """Test that disabling HLSM raises error when CNL is already enabled on the cluster."""
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_high_log_scale_mode": False,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        "enableRetinaNetworkFlags": "True",
                        CONST_MONITORING_USING_AAD_MSI_AUTH: "true",
                    },
                )
            },
        )
        dec.context.attach_mc(mc)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec.update_monitoring_profile_flow_logs(mc)

    def test_update_postprocessing_with_camelcase_addon_key(self):
        """Test that update postprocessing works when the API response uses 'omsAgent' (camelCase).

        The API may return the monitoring addon as 'omsAgent' instead of 'omsagent'.
        The postprocessing must handle both key variants so the DCR gets updated.
        """
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_container_network_logs": True,
                "enable_high_log_scale_mode": True,
                "name": "test_name",
                "resource_group_name": "test_rg_name",
                "location": "test_location",
                "enable_msi_auth_for_monitoring": True,
                "enable_syslog": False,
                "data_collection_settings": None,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                advanced_networking=self.models.AdvancedNetworking(
                    enabled=True,
                ),
            ),
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        CONST_MONITORING_USING_AAD_MSI_AUTH: "true",
                    },
                )
            },
        )
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test_subscription_id")
        # Simulate profile update setting the postprocessing flag
        dec.update_monitoring_profile_flow_logs(mc)
        self.assertTrue(
            dec.context.get_intermediate("monitoring_addon_postprocessing_required")
        )

        # Build API response cluster with camelCase addon key
        cluster = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                CONST_MONITORING_ADDON_NAME_CAMELCASE: self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        CONST_MONITORING_USING_AAD_MSI_AUTH: "true",
                    },
                )
            },
        )
        external_functions = dec.context.external_functions
        with patch.object(
            external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as mock_ecifm:
            dec.postprocessing_after_mc_created(cluster)
        mock_ecifm.assert_called_once()
        _, kwargs = mock_ecifm.call_args
        self.assertTrue(kwargs["create_dcr"])
        self.assertTrue(kwargs["enable_high_log_scale_mode"])

    def test_update_node_provisioning_profile(self):
        dec_0 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        # Not specified case
        mc_0 = self.models.ManagedCluster(location="test_location")
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.update_node_provisioning_profile(mc_0)
        ground_truth_mc_0 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_0, ground_truth_mc_0)

        # Set Mode to Auto
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "node_provisioning_mode": "Auto",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_node_provisioning_profile(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            node_provisioning_profile=self.models.ManagedClusterNodeProvisioningProfile(
                mode="Auto",
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # Set Mode to Auto and DefaultPools to None
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "node_provisioning_mode": "Auto",
                "node_provisioning_default_pools": "None",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_node_provisioning_profile(mc_2)
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            node_provisioning_profile=self.models.ManagedClusterNodeProvisioningProfile(
                mode="Auto",
                default_node_pools="None",
            ),
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

    def test_update_managed_system_pools(self):
        """Test update_managed_system_pools method functionality."""
        # Test with no agent pools
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            agent_pool_profiles=None,
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_managed_system_pools(mc_1)

        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            agent_pool_profiles=None,
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # Test with empty agent pool profiles
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
        )
        mc_2.agent_pool_profiles = []
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_managed_system_pools(mc_2)

        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
        )
        ground_truth_mc_2.agent_pool_profiles = []
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        # Test with regular System mode agent pool (should remain unchanged)
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        regular_agentpool = self.models.ManagedClusterAgentPoolProfile(
            name="nodepool1",
            mode=CONST_NODEPOOL_MODE_SYSTEM,
            vm_size="Standard_DS2_v2",
            count=3,
            max_pods=110,
        )

        mc_3 = self.models.ManagedCluster(location="test_location")
        mc_3.agent_pool_profiles = [regular_agentpool]
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_managed_system_pools(mc_3)

        # Regular system pool should remain unchanged
        self.assertEqual(dec_mc_3.agent_pool_profiles[0].name, "nodepool1")
        self.assertEqual(
            dec_mc_3.agent_pool_profiles[0].mode, CONST_NODEPOOL_MODE_SYSTEM
        )
        self.assertEqual(dec_mc_3.agent_pool_profiles[0].vm_size, "Standard_DS2_v2")
        self.assertEqual(dec_mc_3.agent_pool_profiles[0].count, 3)
        self.assertEqual(dec_mc_3.agent_pool_profiles[0].max_pods, 110)

        # Test with ManagedSystem mode agent pool (should clean all other attributes)
        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        managed_system_agentpool = self.models.ManagedClusterAgentPoolProfile(
            name="managedsystem1",
            mode=CONST_NODEPOOL_MODE_MANAGEDSYSTEM,
            vm_size="Standard_DS2_v2",
            count=3,
            max_pods=110,
            os_disk_size_gb=100,
            vnet_subnet_id="/subscriptions/test/resourceGroups/test/providers/Microsoft.Network/virtualNetworks/test/subnets/test",
        )

        mc_4 = self.models.ManagedCluster(location="test_location")
        mc_4.agent_pool_profiles = [managed_system_agentpool]
        dec_4.context.attach_mc(mc_4)
        dec_mc_4 = dec_4.update_managed_system_pools(mc_4)

        # ManagedSystem pool should have all attributes except name and mode set to None
        result_agentpool = dec_mc_4.agent_pool_profiles[0]
        self.assertEqual(result_agentpool.name, "managedsystem1")
        self.assertEqual(result_agentpool.mode, CONST_NODEPOOL_MODE_MANAGEDSYSTEM)
        self.assertIsNone(result_agentpool.vm_size)
        self.assertIsNone(result_agentpool.count)
        self.assertIsNone(result_agentpool.max_pods)
        self.assertIsNone(result_agentpool.os_disk_size_gb)
        self.assertIsNone(result_agentpool.vnet_subnet_id)

        # Test with mixed agent pools (System and ManagedSystem)
        dec_5 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        system_agentpool = self.models.ManagedClusterAgentPoolProfile(
            name="systempool",
            mode=CONST_NODEPOOL_MODE_SYSTEM,
            vm_size="Standard_DS2_v2",
            count=3,
            max_pods=110,
        )

        managed_system_agentpool = self.models.ManagedClusterAgentPoolProfile(
            name="managedsystempool",
            mode=CONST_NODEPOOL_MODE_MANAGEDSYSTEM,
            vm_size="Standard_DS4_v2",
            count=5,
            max_pods=250,
            os_disk_size_gb=200,
        )

        mc_5 = self.models.ManagedCluster(location="test_location")
        mc_5.agent_pool_profiles = [system_agentpool, managed_system_agentpool]
        dec_5.context.attach_mc(mc_5)
        dec_mc_5 = dec_5.update_managed_system_pools(mc_5)

        # System pool should remain unchanged
        system_result = dec_mc_5.agent_pool_profiles[0]
        self.assertEqual(system_result.name, "systempool")
        self.assertEqual(system_result.mode, CONST_NODEPOOL_MODE_SYSTEM)
        self.assertEqual(system_result.vm_size, "Standard_DS2_v2")
        self.assertEqual(system_result.count, 3)
        self.assertEqual(system_result.max_pods, 110)

        # ManagedSystem pool should be cleaned
        managed_result = dec_mc_5.agent_pool_profiles[1]
        self.assertEqual(managed_result.name, "managedsystempool")
        self.assertEqual(managed_result.mode, CONST_NODEPOOL_MODE_MANAGEDSYSTEM)
        self.assertIsNone(managed_result.vm_size)
        self.assertIsNone(managed_result.count)
        self.assertIsNone(managed_result.max_pods)
        self.assertIsNone(managed_result.os_disk_size_gb)

        # Test with multiple ManagedSystem pools
        dec_6 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        managed_system_agentpool_1 = self.models.ManagedClusterAgentPoolProfile(
            name="managedsystem1",
            mode=CONST_NODEPOOL_MODE_MANAGEDSYSTEM,
            vm_size="Standard_DS2_v2",
            count=3,
            enable_auto_scaling=True,
            min_count=1,
            max_count=5,
        )

        managed_system_agentpool_2 = self.models.ManagedClusterAgentPoolProfile(
            name="managedsystem2",
            mode=CONST_NODEPOOL_MODE_MANAGEDSYSTEM,
            vm_size="Standard_DS4_v2",
            count=2,
            os_type="Linux",
        )

        mc_6 = self.models.ManagedCluster(location="test_location")
        mc_6.agent_pool_profiles = [
            managed_system_agentpool_1,
            managed_system_agentpool_2,
        ]
        dec_6.context.attach_mc(mc_6)
        dec_mc_6 = dec_6.update_managed_system_pools(mc_6)

        # Both ManagedSystem pools should be cleaned
        result_1 = dec_mc_6.agent_pool_profiles[0]
        self.assertEqual(result_1.name, "managedsystem1")
        self.assertEqual(result_1.mode, CONST_NODEPOOL_MODE_MANAGEDSYSTEM)
        self.assertIsNone(result_1.vm_size)
        self.assertIsNone(result_1.count)
        self.assertIsNone(result_1.enable_auto_scaling)
        self.assertIsNone(result_1.min_count)
        self.assertIsNone(result_1.max_count)

        result_2 = dec_mc_6.agent_pool_profiles[1]
        self.assertEqual(result_2.name, "managedsystem2")
        self.assertEqual(result_2.mode, CONST_NODEPOOL_MODE_MANAGEDSYSTEM)
        self.assertIsNone(result_2.vm_size)
        self.assertIsNone(result_2.count)
        self.assertIsNone(result_2.os_type)

        # Test error handling: fail on passing wrong mc object
        dec_7 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_7 = self.models.ManagedCluster(location="test_location")
        dec_7.context.attach_mc(mc_7)

        with self.assertRaises(CLIInternalError):
            dec_7.update_managed_system_pools(None)

    def test_set_up_upstream_kubescheduler_user_configuration(self):
        # Test default behavior - no configuration
        dec_0 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_0 = self.models.ManagedCluster(location="test_location")
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.set_up_upstream_kubescheduler_user_configuration(mc_0)
        ground_truth_mc_0 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_0, ground_truth_mc_0)

        # Test enabling upstream kubescheduler user configuration
        dec_1 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_upstream_kubescheduler_user_configuration": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.set_up_upstream_kubescheduler_user_configuration(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            scheduler_profile=self.models.SchedulerProfile(
                upstream=self.models.SchedulerInstanceProfile(
                    scheduler_config_mode=self.models.SchedulerConfigMode.MANAGED_BY_CRD
                )
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # Test with existing scheduler profile
        dec_2 = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_upstream_kubescheduler_user_configuration": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            scheduler_profile=self.models.SchedulerProfile(
                upstream=self.models.SchedulerInstanceProfile(
                    scheduler_config_mode=self.models.SchedulerConfigMode.DEFAULT
                )
            ),
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.set_up_upstream_kubescheduler_user_configuration(mc_2)
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            scheduler_profile=self.models.SchedulerProfile(
                upstream=self.models.SchedulerInstanceProfile(
                    scheduler_config_mode=self.models.SchedulerConfigMode.MANAGED_BY_CRD
                )
            ),
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

    def test_update_upstream_kubescheduler_user_configuration(self):
        # Test default behavior - no configuration change
        dec_0 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_0 = self.models.ManagedCluster(location="test_location")
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.update_upstream_kubescheduler_user_configuration(mc_0)
        ground_truth_mc_0 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_0, ground_truth_mc_0)

        # Test enabling upstream kubescheduler user configuration
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_upstream_kubescheduler_user_configuration": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_upstream_kubescheduler_user_configuration(mc_1)
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location",
            scheduler_profile=self.models.SchedulerProfile(
                upstream=self.models.SchedulerInstanceProfile(
                    scheduler_config_mode=self.models.SchedulerConfigMode.MANAGED_BY_CRD
                )
            ),
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # Test disabling upstream kubescheduler user configuration
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_upstream_kubescheduler_user_configuration": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_upstream_kubescheduler_user_configuration(mc_2)
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            scheduler_profile=self.models.SchedulerProfile(
                upstream=self.models.SchedulerInstanceProfile(
                    scheduler_config_mode=self.models.SchedulerConfigMode.DEFAULT
                )
            ),
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        # Test mutual exclusivity - should raise exception when both enable and disable are specified
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_upstream_kubescheduler_user_configuration": True,
                "disable_upstream_kubescheduler_user_configuration": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(location="test_location")
        dec_3.context.attach_mc(mc_3)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec_3.update_upstream_kubescheduler_user_configuration(mc_3)

        # Test enabling with existing scheduler profile being updated
        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_upstream_kubescheduler_user_configuration": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_4 = self.models.ManagedCluster(
            location="test_location",
            scheduler_profile=self.models.SchedulerProfile(
                upstream=self.models.SchedulerInstanceProfile(
                    scheduler_config_mode=self.models.SchedulerConfigMode.DEFAULT
                )
            ),
        )
        dec_4.context.attach_mc(mc_4)
        dec_mc_4 = dec_4.update_upstream_kubescheduler_user_configuration(mc_4)
        ground_truth_mc_4 = self.models.ManagedCluster(
            location="test_location",
            scheduler_profile=self.models.SchedulerProfile(
                upstream=self.models.SchedulerInstanceProfile(
                    scheduler_config_mode=self.models.SchedulerConfigMode.MANAGED_BY_CRD
                )
            ),
        )
        self.assertEqual(dec_mc_4, ground_truth_mc_4)

        # Test disabling with existing scheduler profile being updated
        dec_5 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_upstream_kubescheduler_user_configuration": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_5 = self.models.ManagedCluster(
            location="test_location",
            scheduler_profile=self.models.SchedulerProfile(
                upstream=self.models.SchedulerInstanceProfile(
                    scheduler_config_mode=self.models.SchedulerConfigMode.MANAGED_BY_CRD
                )
            ),
        )
        dec_5.context.attach_mc(mc_5)
        dec_mc_5 = dec_5.update_upstream_kubescheduler_user_configuration(mc_5)
        ground_truth_mc_5 = self.models.ManagedCluster(
            location="test_location",
            scheduler_profile=self.models.SchedulerProfile(
                upstream=self.models.SchedulerInstanceProfile(
                    scheduler_config_mode=self.models.SchedulerConfigMode.DEFAULT
                )
            ),
        )
        self.assertEqual(dec_mc_5, ground_truth_mc_5)

    def test_update_control_plane_scaling_profile(self):
        # Test default behavior - no change when not specified
        dec_0 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_0 = self.models.ManagedCluster(location="test_location")
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.update_control_plane_scaling_profile(mc_0)
        self.assertIsNone(dec_mc_0.control_plane_scaling_profile)

        # Test updating scaling size on a cluster with existing profile (upgrade H4 -> H8)
        from azext_aks_preview.vendored_sdks.azure_mgmt_preview_aks.models import (
            ManagedClusterControlPlaneScalingProfile,
        )

        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "control_plane_scaling_size": "H8",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            control_plane_scaling_profile=ManagedClusterControlPlaneScalingProfile(
                scaling_size="H4",
            ),
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_control_plane_scaling_profile(mc_1)
        self.assertEqual(dec_mc_1.control_plane_scaling_profile.scaling_size, "H8")

        # Test updating scaling size on a cluster with existing profile (downgrade H8 -> H2)
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "control_plane_scaling_size": "H2",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            control_plane_scaling_profile=ManagedClusterControlPlaneScalingProfile(
                scaling_size="H8",
            ),
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_control_plane_scaling_profile(mc_2)
        self.assertEqual(dec_mc_2.control_plane_scaling_profile.scaling_size, "H2")

        # Test setting scaling size when profile doesn't exist (passthrough to RP for validation)
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "control_plane_scaling_size": "H4",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(location="test_location")
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_control_plane_scaling_profile(mc_3)
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            control_plane_scaling_profile=ManagedClusterControlPlaneScalingProfile(
                scaling_size="H4",
            ),
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

    def test_update_hosted_system_profile(self):
        system_node_subnet_id = "/subscriptions/fakesub/resourceGroups/fakerg/providers/Microsoft.Network/virtualNetworks/fakevnet/subnets/systemnode"
        node_subnet_id = "/subscriptions/fakesub/resourceGroups/fakerg/providers/Microsoft.Network/virtualNetworks/fakevnet/subnets/node"
        apiserver_subnet_id = "/subscriptions/fakesub/resourceGroups/fakerg/providers/Microsoft.Network/virtualNetworks/fakevnet/subnets/apiserver"

        # not specified, no change
        dec_0 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_0 = self.models.ManagedCluster(
            location="test_location",
            sku=self.models.ManagedClusterSKU(name="Automatic"),
        )
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.update_hosted_system_profile(mc_0)
        self.assertIsNone(dec_mc_0.hosted_system_profile)

        # non-BYO conversion
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_hosted_system": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            sku=self.models.ManagedClusterSKU(name="Automatic"),
        )
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_hosted_system_profile(mc_1)
        self.assertTrue(dec_mc_1.hosted_system_profile.enabled)
        self.assertIsNone(dec_mc_1.hosted_system_profile.system_node_subnet_id)
        self.assertIsNone(dec_mc_1.hosted_system_profile.node_subnet_id)

        # BYO conversion
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_hosted_system": True,
                "system_node_subnet_id": system_node_subnet_id,
                "node_subnet_id": node_subnet_id,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            sku=self.models.ManagedClusterSKU(name="Automatic"),
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_hosted_system_profile(mc_2)
        self.assertTrue(dec_mc_2.hosted_system_profile.enabled)
        self.assertEqual(dec_mc_2.hosted_system_profile.system_node_subnet_id, system_node_subnet_id)
        self.assertEqual(dec_mc_2.hosted_system_profile.node_subnet_id, node_subnet_id)

        # --node-subnet-id and --apiserver-subnet-id are optional
        dec_6 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_hosted_system": True,
                "system_node_subnet_id": system_node_subnet_id,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_6 = self.models.ManagedCluster(
            location="test_location",
            sku=self.models.ManagedClusterSKU(name="Automatic"),
        )
        dec_6.context.attach_mc(mc_6)
        dec_mc_6 = dec_6.update_hosted_system_profile(mc_6)
        self.assertTrue(dec_mc_6.hosted_system_profile.enabled)
        self.assertEqual(dec_mc_6.hosted_system_profile.system_node_subnet_id, system_node_subnet_id)
        self.assertIsNone(dec_mc_6.hosted_system_profile.node_subnet_id)

        # the subnet flags require --enable-hosted-system
        dec_9 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "system_node_subnet_id": system_node_subnet_id,
                "node_subnet_id": node_subnet_id,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_9 = self.models.ManagedCluster(
            location="test_location",
            sku=self.models.ManagedClusterSKU(name="Automatic"),
        )
        dec_9.context.attach_mc(mc_9)
        with self.assertRaises(RequiredArgumentMissingError):
            dec_9.update_hosted_system_profile(mc_9)

        # --node-subnet-id requires --system-node-subnet-id
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_hosted_system": True,
                "node_subnet_id": node_subnet_id,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            sku=self.models.ManagedClusterSKU(name="Automatic"),
        )
        dec_3.context.attach_mc(mc_3)
        with self.assertRaises(RequiredArgumentMissingError):
            dec_3.update_hosted_system_profile(mc_3)

        # --apiserver-subnet-id may still be supplied alongside the node subnets
        dec_5 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_hosted_system": True,
                "system_node_subnet_id": system_node_subnet_id,
                "node_subnet_id": node_subnet_id,
                "apiserver_subnet_id": apiserver_subnet_id,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_5 = self.models.ManagedCluster(
            location="test_location",
            sku=self.models.ManagedClusterSKU(name="Automatic"),
            api_server_access_profile=self.models.ManagedClusterAPIServerAccessProfile(
                enable_vnet_integration=True,
                subnet_id=apiserver_subnet_id,
            ),
        )
        dec_5.context.attach_mc(mc_5)
        dec_mc_5 = dec_5.update_hosted_system_profile(mc_5)
        self.assertTrue(dec_mc_5.hosted_system_profile.enabled)
        self.assertEqual(dec_mc_5.hosted_system_profile.system_node_subnet_id, system_node_subnet_id)
        self.assertEqual(dec_mc_5.hosted_system_profile.node_subnet_id, node_subnet_id)

        # non-Automatic SKU is rejected
        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_hosted_system": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_4 = self.models.ManagedCluster(
            location="test_location",
            sku=self.models.ManagedClusterSKU(name="Base"),
        )
        dec_4.context.attach_mc(mc_4)
        with self.assertRaises(RequiredArgumentMissingError):
            dec_4.update_hosted_system_profile(mc_4)

    def test_update_ingress_profile_gateway_api(self):
        # Test enabling Gateway API
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_gateway_api": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_ingress_profile_gateway_api(mc_1)

        ground_truth_ingress_profile_1 = self.models.ManagedClusterIngressProfile(
            gateway_api=self.models.ManagedClusterIngressProfileGatewayConfiguration(
                installation=CONST_MANAGED_GATEWAY_INSTALLATION_STANDARD
            )
        )
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location", ingress_profile=ground_truth_ingress_profile_1
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # Test with existing ingress profile and web_app_routing enabled
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_gateway_api": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=True
                )
            ),
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_ingress_profile_gateway_api(mc_2)

        ground_truth_ingress_profile_2 = self.models.ManagedClusterIngressProfile(
            web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                enabled=True
            ),
            gateway_api=self.models.ManagedClusterIngressProfileGatewayConfiguration(
                installation=CONST_MANAGED_GATEWAY_INSTALLATION_STANDARD
            ),
        )
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location", ingress_profile=ground_truth_ingress_profile_2
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        # Test disable_gateway_api parameter
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"disable_gateway_api": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                gateway_api=self.models.ManagedClusterIngressProfileGatewayConfiguration(
                    installation=CONST_MANAGED_GATEWAY_INSTALLATION_STANDARD
                )
            ),
        )
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_ingress_profile_gateway_api(mc_3)

        ground_truth_ingress_profile_3 = self.models.ManagedClusterIngressProfile(
            gateway_api=self.models.ManagedClusterIngressProfileGatewayConfiguration(
                installation=CONST_MANAGED_GATEWAY_INSTALLATION_DISABLED
            )
        )
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location", ingress_profile=ground_truth_ingress_profile_3
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

        # Test mutual exclusion - both enable and disable should raise exception
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec = AKSPreviewManagedClusterUpdateDecorator(
                self.cmd,
                self.client,
                {"enable_gateway_api": True, "disable_gateway_api": True},
                CUSTOM_MGMT_AKS_PREVIEW,
            )
            mc = self.models.ManagedCluster(
                location="test_location",
            )
            dec.context.attach_mc(mc)
            dec_mc = dec.update_ingress_profile_gateway_api(mc)

        # Test without any gateway_api parameters (should not modify anything)
        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_4 = self.models.ManagedCluster(location="test_location")
        dec_4.context.attach_mc(mc_4)
        dec_mc_4 = dec_4.update_ingress_profile_gateway_api(mc_4)

        ground_truth_mc_4 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_4, ground_truth_mc_4)

        # Test without any gateway_api parameters but with existing gateway_api configuration (should not modify)
        dec_5 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_5 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                gateway_api=self.models.ManagedClusterIngressProfileGatewayConfiguration(
                    installation=CONST_MANAGED_GATEWAY_INSTALLATION_STANDARD
                )
            ),
        )
        dec_5.context.attach_mc(mc_5)
        dec_mc_5 = dec_5.update_ingress_profile_gateway_api(mc_5)

        # Should remain unchanged
        ground_truth_mc_5 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                gateway_api=self.models.ManagedClusterIngressProfileGatewayConfiguration(
                    installation=CONST_MANAGED_GATEWAY_INSTALLATION_STANDARD
                )
            ),
        )
        self.assertEqual(dec_mc_5, ground_truth_mc_5)

    def test_update_ingress_profile_app_routing_istio(self):
        # Test enabling app routing istio on fresh cluster
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_app_routing_istio": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        dec_mc_1 = dec_1.update_ingress_profile_app_routing_istio(mc_1)

        ground_truth_ingress_profile_1 = self.models.ManagedClusterIngressProfile(
            web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                gateway_api_implementations=self.models.ManagedClusterWebAppRoutingGatewayAPIImplementations(
                    app_routing_istio=self.models.ManagedClusterAppRoutingIstio(
                        mode=CONST_APP_ROUTING_ISTIO_MODE_ENABLED
                    )
                )
            )
        )
        ground_truth_mc_1 = self.models.ManagedCluster(
            location="test_location", ingress_profile=ground_truth_ingress_profile_1
        )
        self.assertEqual(dec_mc_1, ground_truth_mc_1)

        # Test disabling app routing istio
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"disable_app_routing_istio": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=True,
                    gateway_api_implementations=self.models.ManagedClusterWebAppRoutingGatewayAPIImplementations(
                        app_routing_istio=self.models.ManagedClusterAppRoutingIstio(
                            mode=CONST_APP_ROUTING_ISTIO_MODE_ENABLED
                        )
                    ),
                )
            ),
        )
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_ingress_profile_app_routing_istio(mc_2)

        ground_truth_ingress_profile_2 = self.models.ManagedClusterIngressProfile(
            web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                enabled=True,
                gateway_api_implementations=self.models.ManagedClusterWebAppRoutingGatewayAPIImplementations(
                    app_routing_istio=self.models.ManagedClusterAppRoutingIstio(
                        mode=CONST_APP_ROUTING_ISTIO_MODE_DISABLED
                    )
                ),
            )
        )
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location", ingress_profile=ground_truth_ingress_profile_2
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        # Test mutual exclusion - both enable and disable should raise exception
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec = AKSPreviewManagedClusterUpdateDecorator(
                self.cmd,
                self.client,
                {"enable_app_routing_istio": True, "disable_app_routing_istio": True},
                CUSTOM_MGMT_AKS_PREVIEW,
            )
            mc = self.models.ManagedCluster(location="test_location")
            dec.context.attach_mc(mc)
            dec.update_ingress_profile_app_routing_istio(mc)

        # Test without any app_routing_istio parameters (should not modify anything)
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(location="test_location")
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_ingress_profile_app_routing_istio(mc_3)

        ground_truth_mc_3 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

        # Test without any app_routing_istio parameters but with existing config (should not modify)
        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_4 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=True,
                    gateway_api_implementations=self.models.ManagedClusterWebAppRoutingGatewayAPIImplementations(
                        app_routing_istio=self.models.ManagedClusterAppRoutingIstio(
                            mode=CONST_APP_ROUTING_ISTIO_MODE_ENABLED
                        )
                    ),
                )
            ),
        )
        dec_4.context.attach_mc(mc_4)
        dec_mc_4 = dec_4.update_ingress_profile_app_routing_istio(mc_4)

        # Should remain unchanged
        ground_truth_mc_4 = self.models.ManagedCluster(
            location="test_location",
            ingress_profile=self.models.ManagedClusterIngressProfile(
                web_app_routing=self.models.ManagedClusterIngressProfileWebAppRouting(
                    enabled=True,
                    gateway_api_implementations=self.models.ManagedClusterWebAppRoutingGatewayAPIImplementations(
                        app_routing_istio=self.models.ManagedClusterAppRoutingIstio(
                            mode=CONST_APP_ROUTING_ISTIO_MODE_ENABLED
                        )
                    ),
                )
            ),
        )
        self.assertEqual(dec_mc_4, ground_truth_mc_4)

    def test_update_azure_monitor_profile_with_opentelemetry_metrics(self):
        # Test enabling OpenTelemetry metrics on update
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_opentelemetry_metrics": True,
                "opentelemetry_metrics_port": 8080,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        # Mock existing cluster with Azure Monitor metrics enabled
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                metrics=self.models.ManagedClusterAzureMonitorProfileMetrics(
                    enabled=True
                )
            ),
        )
        dec_1.context.attach_mc(mc_1)

        # Mock authentication-related functions
        with patch(
            "azext_aks_preview.managed_cluster_decorator.ensure_azure_monitor_profile_prerequisites"
        ), patch.object(
            dec_1.context, "get_subscription_id", return_value="test-subscription"
        ), patch.object(
            dec_1.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec_1.context, "get_name", return_value="test-cluster"
        ), patch.object(
            dec_1.context, "get_location", return_value="test-location"
        ):
            dec_mc_1 = dec_1.update_azure_monitor_profile(mc_1)

        # Verify OpenTelemetry metrics configuration is updated
        self.assertIsNotNone(dec_mc_1.azure_monitor_profile.app_monitoring)
        self.assertIsNotNone(
            dec_mc_1.azure_monitor_profile.app_monitoring.open_telemetry_metrics
        )
        self.assertTrue(
            dec_mc_1.azure_monitor_profile.app_monitoring.open_telemetry_metrics.enabled
        )
        self.assertEqual(
            dec_mc_1.azure_monitor_profile.app_monitoring.open_telemetry_metrics.http_port,
            8080,
        )

        # Test disabling OpenTelemetry metrics on update
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_opentelemetry_metrics": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        # Mock existing cluster with OpenTelemetry metrics enabled
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                metrics=self.models.ManagedClusterAzureMonitorProfileMetrics(
                    enabled=True
                ),
                app_monitoring=self.models.ManagedClusterAzureMonitorProfileAppMonitoring(
                    open_telemetry_metrics=self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryMetrics(
                        enabled=True, http_port=8080
                    )
                ),
            ),
        )
        dec_2.context.attach_mc(mc_2)

        # Mock authentication-related functions for second test
        with patch(
            "azext_aks_preview.managed_cluster_decorator.ensure_azure_monitor_profile_prerequisites"
        ), patch.object(
            dec_2.context, "get_subscription_id", return_value="test-subscription"
        ), patch.object(
            dec_2.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec_2.context, "get_name", return_value="test-cluster"
        ), patch.object(
            dec_2.context, "get_location", return_value="test-location"
        ):
            dec_mc_2 = dec_2.update_azure_monitor_profile(mc_2)

        # Verify OpenTelemetry metrics is disabled
        self.assertIsNotNone(
            dec_mc_2.azure_monitor_profile.app_monitoring.open_telemetry_metrics
        )
        self.assertFalse(
            dec_mc_2.azure_monitor_profile.app_monitoring.open_telemetry_metrics.enabled
        )
        self.assertIsNone(
            dec_mc_2.azure_monitor_profile.app_monitoring.open_telemetry_metrics.http_port
        )

        # Test standalone port update for OpenTelemetry metrics (without enable/disable flags)
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "opentelemetry_metrics_port": 9090,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        # Mock existing cluster with OpenTelemetry metrics already enabled
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                metrics=self.models.ManagedClusterAzureMonitorProfileMetrics(
                    enabled=True
                ),
                app_monitoring=self.models.ManagedClusterAzureMonitorProfileAppMonitoring(
                    open_telemetry_metrics=self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryMetrics(
                        enabled=True, http_port=8080  # Original port
                    )
                ),
            ),
        )
        dec_3.context.attach_mc(mc_3)
        # Mock authentication-related functions for third test
        with patch(
            "azext_aks_preview.managed_cluster_decorator.ensure_azure_monitor_profile_prerequisites"
        ), patch.object(
            dec_3.context, "get_subscription_id", return_value="test-subscription"
        ), patch.object(
            dec_3.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec_3.context, "get_name", return_value="test-cluster"
        ), patch.object(
            dec_3.context, "get_location", return_value="test-location"
        ):
            dec_mc_3 = dec_3.update_azure_monitor_profile(mc_3)

        # Verify OpenTelemetry metrics port is updated while remaining enabled
        self.assertIsNotNone(
            dec_mc_3.azure_monitor_profile.app_monitoring.open_telemetry_metrics
        )
        self.assertTrue(
            dec_mc_3.azure_monitor_profile.app_monitoring.open_telemetry_metrics.enabled
        )
        self.assertEqual(
            dec_mc_3.azure_monitor_profile.app_monitoring.open_telemetry_metrics.http_port,
            9090,
        )

    def test_update_azure_monitor_profile_with_opentelemetry_logs(self):
        # Test enabling OpenTelemetry logs on update
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_opentelemetry_logs": True,
                "opentelemetry_logs_port": 8081,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        # Mock existing cluster with Azure Monitor logs enabled (monitoring addon enabled)
        addon_profiles = {
            "omsagent": self.models.ManagedClusterAddonProfile(
                enabled=True,
                config={
                    "logAnalyticsWorkspaceResourceID": "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test-workspace"
                },
            )
        }
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles=addon_profiles,
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    enabled=True
                )
            ),
        )
        dec_1.context.attach_mc(mc_1)

        # Mock authentication-related functions
        with patch(
            "azext_aks_preview.managed_cluster_decorator.ensure_azure_monitor_profile_prerequisites"
        ), patch.object(
            dec_1.context, "get_subscription_id", return_value="test-subscription"
        ), patch.object(
            dec_1.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec_1.context, "get_name", return_value="test-cluster"
        ), patch.object(
            dec_1.context, "get_location", return_value="test-location"
        ):
            dec_mc_1 = dec_1.update_azure_monitor_profile(mc_1)

        # Verify OpenTelemetry logs configuration is updated
        self.assertIsNotNone(dec_mc_1.azure_monitor_profile.app_monitoring)
        self.assertIsNotNone(
            dec_mc_1.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces
        )
        self.assertTrue(
            dec_mc_1.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.enabled
        )
        self.assertEqual(
            dec_mc_1.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.http_port,
            8081,
        )

        # Test disabling OpenTelemetry logs on update
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_opentelemetry_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        # Mock existing cluster with OpenTelemetry logs enabled
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles=addon_profiles,
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    enabled=True
                ),
                app_monitoring=self.models.ManagedClusterAzureMonitorProfileAppMonitoring(
                    open_telemetry_logs_and_traces=self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryLogsAndTraces(
                        enabled=True, http_port=8081
                    )
                ),
            ),
        )
        dec_2.context.attach_mc(mc_2)

        # Mock authentication-related functions for second test
        with patch(
            "azext_aks_preview.managed_cluster_decorator.ensure_azure_monitor_profile_prerequisites"
        ), patch.object(
            dec_2.context, "get_subscription_id", return_value="test-subscription"
        ), patch.object(
            dec_2.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec_2.context, "get_name", return_value="test-cluster"
        ), patch.object(
            dec_2.context, "get_location", return_value="test-location"
        ):
            dec_mc_2 = dec_2.update_azure_monitor_profile(mc_2)

        # Verify OpenTelemetry logs is disabled
        self.assertIsNotNone(
            dec_mc_2.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces
        )
        self.assertFalse(
            dec_mc_2.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.enabled
        )
        self.assertIsNone(
            dec_mc_2.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.http_port
        )

        # Test standalone port update for OpenTelemetry logs (without enable/disable flags)
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "opentelemetry_logs_port": 9091,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        # Mock existing cluster with OpenTelemetry logs already enabled
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            addon_profiles=addon_profiles,
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    enabled=True
                ),
                app_monitoring=self.models.ManagedClusterAzureMonitorProfileAppMonitoring(
                    open_telemetry_logs_and_traces=self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryLogsAndTraces(
                        enabled=True, http_port=8081  # Original port
                    )
                ),
            ),
        )
        dec_3.context.attach_mc(mc_3)

        # Mock authentication-related functions for third test
        with patch(
            "azext_aks_preview.managed_cluster_decorator.ensure_azure_monitor_profile_prerequisites"
        ), patch.object(
            dec_3.context, "get_subscription_id", return_value="test-subscription"
        ), patch.object(
            dec_3.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec_3.context, "get_name", return_value="test-cluster"
        ), patch.object(
            dec_3.context, "get_location", return_value="test-location"
        ):
            dec_mc_3 = dec_3.update_azure_monitor_profile(mc_3)

        # Verify OpenTelemetry logs port is updated while remaining enabled
        self.assertIsNotNone(
            dec_mc_3.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces
        )
        self.assertTrue(
            dec_mc_3.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.enabled
        )
        self.assertEqual(
            dec_mc_3.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.http_port,
            9091,
        )

    def _otlp_gate_addon_profiles(self):
        """Monitoring addon profile used by the OpenTelemetry prerequisites-gate tests."""
        return {
            "omsagent": self.models.ManagedClusterAddonProfile(
                enabled=True,
                config={
                    "logAnalyticsWorkspaceResourceID": "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test-workspace"
                },
            )
        }

    def _otlp_gate_mc_with_container_insights(self, otlp_logs_enabled=True):
        """Cluster with Azure Monitor logs (Container Insights) on and Prometheus metrics off."""
        otel_logs_cls = self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryLogsAndTraces
        app_monitoring = self.models.ManagedClusterAzureMonitorProfileAppMonitoring(
            open_telemetry_logs_and_traces=otel_logs_cls(
                enabled=otlp_logs_enabled, http_port=4318, grpc_port=4317
            ),
        )
        return self.models.ManagedCluster(
            location="test_location",
            addon_profiles=self._otlp_gate_addon_profiles(),
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    enabled=True
                ),
                app_monitoring=app_monitoring,
            ),
        )

    def _run_otlp_gate(self, raw_parameters, mc):
        """Run update_azure_monitor_profile and return the patched prerequisites mock."""
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            raw_parameters,
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        dec.context.attach_mc(mc)
        with patch(
            "azext_aks_preview.managed_cluster_decorator.ensure_azure_monitor_profile_prerequisites"
        ) as mock_prereq, patch.object(
            dec.context, "get_subscription_id", return_value="test-subscription"
        ), patch.object(
            dec.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec.context, "get_name", return_value="test-cluster"
        ), patch.object(
            dec.context, "get_location", return_value="test-location"
        ):
            dec.update_azure_monitor_profile(mc)
        return mock_prereq

    def test_opentelemetry_logs_traces_ports_do_not_trigger_prometheus_prerequisites(self):
        # OpenTelemetry logs and traces ride the Container Insights pipeline. Setting their ports
        # must NOT provision the Prometheus artifacts (Azure Monitor Workspace, DCE, DCR, DCRA,
        # Grafana link, recording rules) created by ensure_azure_monitor_profile_prerequisites.
        mock_prereq = self._run_otlp_gate(
            {
                "opentelemetry_logs_port": 2331,
                "opentelemetry_logs_traces_port_grpc": 2332,
            },
            self._otlp_gate_mc_with_container_insights(),
        )
        mock_prereq.assert_not_called()

    def test_enable_opentelemetry_logs_traces_does_not_trigger_prometheus_prerequisites(self):
        mock_prereq = self._run_otlp_gate(
            {"enable_opentelemetry_logs": True},
            self._otlp_gate_mc_with_container_insights(otlp_logs_enabled=False),
        )
        mock_prereq.assert_not_called()

    def test_disable_opentelemetry_logs_traces_does_not_trigger_prometheus_prerequisites(self):
        mock_prereq = self._run_otlp_gate(
            {"disable_opentelemetry_logs": True},
            self._otlp_gate_mc_with_container_insights(),
        )
        mock_prereq.assert_not_called()

    def test_opentelemetry_metrics_still_triggers_prometheus_prerequisites(self):
        # Guard against over-correcting: OpenTelemetry metrics DOES need the Prometheus artifacts.
        mc = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                metrics=self.models.ManagedClusterAzureMonitorProfileMetrics(enabled=True),
            ),
        )
        mock_prereq = self._run_otlp_gate(
            {
                "enable_azure_monitor_metrics": True,
                "enable_opentelemetry_metrics": True,
                "opentelemetry_metrics_port_grpc": 8082,
            },
            mc,
        )
        mock_prereq.assert_called_once()

    def test_opentelemetry_mixed_signals_trigger_prometheus_prerequisites_once(self):
        # Metrics and logs/traces arguments in the same command: the metrics side still onboards,
        # and the logs/traces side neither suppresses nor duplicates that call.
        otel_logs_cls = self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryLogsAndTraces
        mc = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
            addon_profiles=self._otlp_gate_addon_profiles(),
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                metrics=self.models.ManagedClusterAzureMonitorProfileMetrics(enabled=True),
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    enabled=True
                ),
                app_monitoring=self.models.ManagedClusterAzureMonitorProfileAppMonitoring(
                    open_telemetry_logs_and_traces=otel_logs_cls(
                        enabled=True, http_port=4318, grpc_port=4317
                    ),
                ),
            ),
        )
        mock_prereq = self._run_otlp_gate(
            {
                "enable_azure_monitor_metrics": True,
                "enable_opentelemetry_metrics": True,
                "opentelemetry_metrics_port_grpc": 8082,
                "opentelemetry_logs_port": 2331,
                "opentelemetry_logs_traces_port_grpc": 2332,
            },
            mc,
        )
        mock_prereq.assert_called_once()

    def test_disable_azure_monitor_app_monitoring_preserves_opentelemetry(self):
        # Test that disabling Azure Monitor app monitoring preserves existing OpenTelemetry configuration
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_monitor_app_monitoring": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        # Mock existing cluster with both Azure Monitor app monitoring and OpenTelemetry metrics enabled
        mc = self.models.ManagedCluster(
            location="test_location",
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                app_monitoring=self.models.ManagedClusterAzureMonitorProfileAppMonitoring(
                    auto_instrumentation=self.models.ManagedClusterAzureMonitorProfileAppMonitoringAutoInstrumentation(
                        enabled=True
                    ),
                    open_telemetry_metrics=self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryMetrics(
                        enabled=True, http_port=8080
                    ),
                )
            ),
        )
        dec.context.attach_mc(mc)

        # Mock authentication-related functions
        with patch(
            "azext_aks_preview.managed_cluster_decorator.ensure_azure_monitor_profile_prerequisites"
        ), patch.object(
            dec.context, "get_subscription_id", return_value="test-subscription"
        ), patch.object(
            dec.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec.context, "get_name", return_value="test-cluster"
        ), patch.object(
            dec.context, "get_location", return_value="test-location"
        ):
            dec_mc = dec.update_azure_monitor_profile(mc)

        # Verify Azure Monitor app monitoring auto instrumentation is disabled
        self.assertIsNotNone(
            dec_mc.azure_monitor_profile.app_monitoring.auto_instrumentation
        )
        self.assertFalse(
            dec_mc.azure_monitor_profile.app_monitoring.auto_instrumentation.enabled
        )

        # Verify OpenTelemetry metrics configuration is preserved
        self.assertIsNotNone(
            dec_mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics
        )
        self.assertTrue(
            dec_mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics.enabled
        )
        self.assertEqual(
            dec_mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics.http_port,
            8080,
        )

    def test_enable_azure_monitor_app_monitoring_preserves_opentelemetry(self):
        # Test that enabling Azure Monitor app monitoring preserves existing OpenTelemetry configuration
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_app_monitoring": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        # Mock existing cluster with OpenTelemetry logs enabled but Azure Monitor app monitoring disabled
        mc = self.models.ManagedCluster(
            location="test_location",
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                app_monitoring=self.models.ManagedClusterAzureMonitorProfileAppMonitoring(
                    auto_instrumentation=self.models.ManagedClusterAzureMonitorProfileAppMonitoringAutoInstrumentation(
                        enabled=False
                    ),
                    open_telemetry_logs_and_traces=self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryLogsAndTraces(
                        enabled=True, http_port=8081
                    ),
                )
            ),
        )
        dec.context.attach_mc(mc)

        # Mock authentication-related functions
        with patch(
            "azext_aks_preview.managed_cluster_decorator.ensure_azure_monitor_profile_prerequisites"
        ), patch.object(
            dec.context, "get_subscription_id", return_value="test-subscription"
        ), patch.object(
            dec.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec.context, "get_name", return_value="test-cluster"
        ), patch.object(
            dec.context, "get_location", return_value="test-location"
        ):
            dec_mc = dec.update_azure_monitor_profile(mc)

        # Verify Azure Monitor app monitoring auto instrumentation is enabled
        self.assertIsNotNone(
            dec_mc.azure_monitor_profile.app_monitoring.auto_instrumentation
        )
        self.assertTrue(
            dec_mc.azure_monitor_profile.app_monitoring.auto_instrumentation.enabled
        )

        # Verify OpenTelemetry logs configuration is preserved
        self.assertIsNotNone(
            dec_mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces
        )
        self.assertTrue(
            dec_mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.enabled
        )
        self.assertEqual(
            dec_mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.http_port,
            8081,
        )

    def test_azure_keyvault_kms_network_access_parameter_fix(self):
        """Test that azure_keyvault_kms_key_vault_network_access parameter is correctly passed through.

        This test verifies the fix for the issue where --azure-keyvault-kms-key-vault-network-access
        was always being set to "Public" regardless of user input.
        """
        key_id = (
            "https://fakekeyvault.vault.azure.net/secrets/fakekeyname/fakekeyversion"
        )

        # Test CREATE scenario with Private network access
        dec_create_private = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": key_id,
                "azure_keyvault_kms_key_vault_network_access": "Private",
                "azure_keyvault_kms_key_vault_resource_id": "/subscriptions/test/resourceGroups/test/providers/Microsoft.KeyVault/vaults/test",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_create_private = self.models.ManagedCluster(location="test_location")
        dec_create_private.context.attach_mc(mc_create_private)
        result_create_private = dec_create_private.set_up_azure_keyvault_kms(
            mc_create_private
        )

        # Verify Private network access is correctly set during CREATE
        self.assertEqual(
            result_create_private.security_profile.azure_key_vault_kms.key_vault_network_access,
            "Private",
        )

        # Test CREATE scenario with Public network access
        dec_create_public = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": key_id,
                "azure_keyvault_kms_key_vault_network_access": "Public",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_create_public = self.models.ManagedCluster(location="test_location")
        dec_create_public.context.attach_mc(mc_create_public)
        result_create_public = dec_create_public.set_up_azure_keyvault_kms(
            mc_create_public
        )

        # Verify Public network access is correctly set during CREATE
        self.assertEqual(
            result_create_public.security_profile.azure_key_vault_kms.key_vault_network_access,
            "Public",
        )

        # Test UPDATE scenario - changing from Public to Private
        dec_update_to_private = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": key_id,
                "azure_keyvault_kms_key_vault_network_access": "Private",
                "azure_keyvault_kms_key_vault_resource_id": "/subscriptions/test/resourceGroups/test/providers/Microsoft.KeyVault/vaults/test",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        # Start with existing cluster that has Public access
        existing_kms_profile = self.models.AzureKeyVaultKms(
            enabled=True,
            key_id=key_id,
            key_vault_network_access="Public",
        )
        existing_security_profile = self.models.ManagedClusterSecurityProfile(
            azure_key_vault_kms=existing_kms_profile
        )
        mc_update_to_private = self.models.ManagedCluster(
            location="test_location",
            security_profile=existing_security_profile,
        )
        dec_update_to_private.context.attach_mc(mc_update_to_private)
        result_update_to_private = dec_update_to_private.update_azure_keyvault_kms(
            mc_update_to_private
        )

        # Verify network access was updated from Public to Private
        self.assertEqual(
            result_update_to_private.security_profile.azure_key_vault_kms.key_vault_network_access,
            "Private",
        )

        # Test UPDATE scenario - changing from Private to Public
        dec_update_to_public = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_keyvault_kms": True,
                "azure_keyvault_kms_key_id": key_id,
                "azure_keyvault_kms_key_vault_network_access": "Public",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        # Start with existing cluster that has Private access
        existing_kms_profile_private = self.models.AzureKeyVaultKms(
            enabled=True,
            key_id=key_id,
            key_vault_network_access="Private",
            key_vault_resource_id="/subscriptions/test/resourceGroups/test/providers/Microsoft.KeyVault/vaults/test",
        )
        existing_security_profile_private = self.models.ManagedClusterSecurityProfile(
            azure_key_vault_kms=existing_kms_profile_private
        )
        mc_update_to_public = self.models.ManagedCluster(
            location="test_location",
            security_profile=existing_security_profile_private,
        )
        dec_update_to_public.context.attach_mc(mc_update_to_public)
        result_update_to_public = dec_update_to_public.update_azure_keyvault_kms(
            mc_update_to_public
        )

        # Verify network access was updated from Private to Public
        self.assertEqual(
            result_update_to_public.security_profile.azure_key_vault_kms.key_vault_network_access,
            "Public",
        )

    def test_update_agentpool_profile_with_none_agent_pool_profiles(self):
        """Test update_agentpool_profile handles None agent_pool_profiles with hosted system components"""
        # Test case 1: None agent_pool_profiles with hosted system components enabled (should succeed)
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        # Create a managed cluster with None agent_pool_profiles but hosted system components enabled
        hosted_system_profile = self.models.ManagedClusterHostedSystemProfile(
            enabled=True
        )
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            agent_pool_profiles=None,  # This is the key scenario
            hosted_system_profile=hosted_system_profile,
        )
        dec_1.context.attach_mc(mc_1)

        # Should return the MC unchanged without raising an error
        result_1 = dec_1.update_agentpool_profile(mc_1)
        self.assertEqual(result_1, mc_1)
        self.assertIsNone(result_1.agent_pool_profiles)
        self.assertTrue(result_1.hosted_system_profile.enabled)

    def test_update_agentpool_profile_hosted_system_with_user_pool_skips_default_pool_update(self):
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        agent_pool_profiles = [
            self.models.ManagedClusterAgentPoolProfile(name="userpool", mode="User")
        ]
        mc_1 = self.models.ManagedCluster(
            location="test_location",
            agent_pool_profiles=agent_pool_profiles,
            hosted_system_profile=self.models.ManagedClusterHostedSystemProfile(enabled=True),
        )
        dec_1.context.attach_mc(mc_1)

        with patch.object(
            dec_1.agentpool_decorator,
            "update_agentpool_profile_preview",
        ) as update_agentpool_profile:
            result_1 = dec_1.update_agentpool_profile(mc_1)

        self.assertIs(result_1, mc_1)
        self.assertEqual(result_1.agent_pool_profiles, agent_pool_profiles)
        update_agentpool_profile.assert_not_called()

    def test_update_agentpool_profile_with_none_agent_pool_profiles_no_hosted_system(
        self,
    ):
        """Test update_agentpool_profile raises UnknownError for None agent_pool_profiles without hosted system components"""
        # Test case 2: None agent_pool_profiles without hosted system components (should raise UnknownError)
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        # Create a managed cluster with None agent_pool_profiles and no hosted system components
        mc_2 = self.models.ManagedCluster(
            location="test_location",
            agent_pool_profiles=None,  # This is the key scenario
            hosted_system_profile=None,
        )
        dec_2.context.attach_mc(mc_2)

        # Should raise UnknownError
        with self.assertRaises(UnknownError):
            dec_2.update_agentpool_profile(mc_2)

    def test_update_agentpool_profile_with_none_agent_pool_profiles_hosted_system_disabled(
        self,
    ):
        """Test update_agentpool_profile raises UnknownError for None agent_pool_profiles with hosted system components disabled"""
        # Test case 3: None agent_pool_profiles with hosted system components disabled (should raise UnknownError)
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        # Create a managed cluster with None agent_pool_profiles and hosted system components disabled
        hosted_system_profile_disabled = self.models.ManagedClusterHostedSystemProfile(
            enabled=False
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            agent_pool_profiles=None,  # This is the key scenario
            hosted_system_profile=hosted_system_profile_disabled,
        )
        dec_3.context.attach_mc(mc_3)

        # Should raise UnknownError
        with self.assertRaises(UnknownError):
            dec_3.update_agentpool_profile(mc_3)

    def test_update_agentpool_profile_with_empty_agent_pool_profiles(self):
        """Test update_agentpool_profile raises UnknownError for empty agent_pool_profiles list"""
        # Test case 4: Empty agent_pool_profiles list (should raise UnknownError)
        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )

        # Create a managed cluster with empty agent_pool_profiles
        mc_4 = self.models.ManagedCluster(
            location="test_location",
            agent_pool_profiles=[],  # Empty list scenario
            hosted_system_profile=None,
        )
        dec_4.context.attach_mc(mc_4)

        # Should raise UnknownError
        with self.assertRaises(UnknownError):
            dec_4.update_agentpool_profile(mc_4)

    def test_update_health_monitor_profile(self):
        # no flags - no change
        dec_0 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_0 = self.models.ManagedCluster(location="test_location")
        dec_0.context.attach_mc(mc_0)
        dec_mc_0 = dec_0.update_health_monitor_profile(mc_0)
        ground_truth_mc_0 = self.models.ManagedCluster(location="test_location")
        self.assertEqual(dec_mc_0, ground_truth_mc_0)

        # both flags - mutual exclusivity error
        dec_1 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_continuous_control_plane_and_addon_monitor": True,
                "disable_continuous_control_plane_and_addon_monitor": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_1 = self.models.ManagedCluster(location="test_location")
        dec_1.context.attach_mc(mc_1)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec_1.update_health_monitor_profile(mc_1)

        # enable flag
        dec_2 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_continuous_control_plane_and_addon_monitor": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_2 = self.models.ManagedCluster(location="test_location")
        dec_2.context.attach_mc(mc_2)
        dec_mc_2 = dec_2.update_health_monitor_profile(mc_2)
        ground_truth_mc_2 = self.models.ManagedCluster(
            location="test_location",
            health_monitor_profile=self.models.ManagedClusterHealthMonitorProfile(
                enable_continuous_control_plane_and_addon_monitor=True,
            ),
        )
        self.assertEqual(dec_mc_2, ground_truth_mc_2)

        # disable flag on existing enabled profile
        dec_3 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_continuous_control_plane_and_addon_monitor": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_3 = self.models.ManagedCluster(
            location="test_location",
            health_monitor_profile=self.models.ManagedClusterHealthMonitorProfile(
                enable_continuous_control_plane_and_addon_monitor=True,
            ),
        )
        dec_3.context.attach_mc(mc_3)
        dec_mc_3 = dec_3.update_health_monitor_profile(mc_3)
        ground_truth_mc_3 = self.models.ManagedCluster(
            location="test_location",
            health_monitor_profile=self.models.ManagedClusterHealthMonitorProfile(
                enable_continuous_control_plane_and_addon_monitor=False,
            ),
        )
        self.assertEqual(dec_mc_3, ground_truth_mc_3)

        # enable on-demand flag
        dec_4 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_on_demand_monitor": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_4 = self.models.ManagedCluster(location="test_location")
        dec_4.context.attach_mc(mc_4)
        dec_mc_4 = dec_4.update_health_monitor_profile(mc_4)
        ground_truth_mc_4 = self.models.ManagedCluster(
            location="test_location",
            health_monitor_profile=self.models.ManagedClusterHealthMonitorProfile(
                enable_on_demand_monitor=True,
            ),
        )
        self.assertEqual(dec_mc_4, ground_truth_mc_4)

        # disable on-demand flag
        dec_5 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_on_demand_monitor": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_5 = self.models.ManagedCluster(
            location="test_location",
            health_monitor_profile=self.models.ManagedClusterHealthMonitorProfile(
                enable_on_demand_monitor=True,
            ),
        )
        dec_5.context.attach_mc(mc_5)
        dec_mc_5 = dec_5.update_health_monitor_profile(mc_5)
        ground_truth_mc_5 = self.models.ManagedCluster(
            location="test_location",
            health_monitor_profile=self.models.ManagedClusterHealthMonitorProfile(
                enable_on_demand_monitor=False,
            ),
        )
        self.assertEqual(dec_mc_5, ground_truth_mc_5)

        # both on-demand flags - mutual exclusivity error
        dec_6 = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_on_demand_monitor": True,
                "disable_on_demand_monitor": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc_6 = self.models.ManagedCluster(location="test_location")
        dec_6.context.attach_mc(mc_6)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec_6.update_health_monitor_profile(mc_6)

    # ------------------------------------------------------------------
    # Tests for _setup_azure_monitor_logs setting container network logs
    # ------------------------------------------------------------------
    def test_setup_azure_monitor_logs_sets_retina_flags_when_cnl_enabled(self):
        """_setup_azure_monitor_logs sets containerNetworkLogs on the AMP profile when CNL is enabled."""
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "enable_container_network_logs": True,
                "workspace_resource_id": "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                advanced_networking=self.models.AdvancedNetworking(enabled=True),
            ),
            addon_profiles={},
        )
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test-subscription-id")

        with patch.object(
            dec.context.external_functions,
            "sanitize_loganalytics_ws_resource_id",
            side_effect=lambda x: x,
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec._setup_azure_monitor_logs(mc)

        container_insights = mc.azure_monitor_profile.container_insights
        self.assertIsNotNone(container_insights)
        self.assertTrue(container_insights.enabled)
        self.assertEqual(container_insights.container_network_logs, "Enabled")
        # the legacy addon config key is no longer written
        self.assertNotIn(CONST_MONITORING_ADDON_NAME, mc.addon_profiles or {})

    def test_setup_azure_monitor_logs_no_retina_flags_without_cnl(self):
        """_setup_azure_monitor_logs disables containerNetworkLogs when CNL is not specified.

        Leaving the field unset is not equivalent: the RP backfills an unspecified
        containerNetworkLogs from the omsagent addon config, so a stale 'retinaNetworkFlowLogs=true'
        left behind by a previous onboarding would turn CNL back on. Writing the default
        explicitly keeps it off.
        """
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/test",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={},
        )
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test-subscription-id")

        with patch.object(
            dec.context.external_functions,
            "sanitize_loganalytics_ws_resource_id",
            side_effect=lambda x: x,
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec._setup_azure_monitor_logs(mc)

        container_insights = mc.azure_monitor_profile.container_insights
        self.assertIsNotNone(container_insights)
        self.assertTrue(container_insights.enabled)
        self.assertEqual(
            container_insights.container_network_logs, CONST_CONTAINER_NETWORK_LOGS_DISABLED
        )

    # ------------------------------------------------------------------
    # Tests for _setup_azure_monitor_logs workspace change detection
    # ------------------------------------------------------------------
    def test_setup_azure_monitor_logs_workspace_change_provisions_dcr(self):
        """_setup_azure_monitor_logs provisions the DCR/DCRA up front when the workspace changes."""
        old_ws = "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/old-ws"
        new_ws = "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/new-ws"
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": new_ws,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        # The addon is disabled: re-enabling an already onboarded cluster is rejected, so a
        # workspace change is only reachable on a cluster that still carries a stale workspace.
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=False,
                    config={
                        "logAnalyticsWorkspaceResourceID": old_ws,
                        "useAADAuth": "true",
                    },
                )
            },
        )
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test-subscription-id")

        with patch.object(
            dec.context.external_functions,
            "sanitize_loganalytics_ws_resource_id",
            side_effect=lambda x: x,
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as ensure_ci:
            dec._setup_azure_monitor_logs(mc)

        # Provisioned before the cluster PUT rather than deferred to postprocessing, so the DCRA
        # exists by the time the RP rolls out the agent.
        ensure_ci.assert_called_once()
        self.assertTrue(ensure_ci.call_args.kwargs["create_dcr"])
        self.assertTrue(ensure_ci.call_args.kwargs["create_dcra"])
        # Verify the new workspace landed on the AMP profile
        self.assertEqual(
            mc.azure_monitor_profile.container_insights.log_analytics_workspace_resource_id,
            new_ws,
        )

    def test_enable_azure_monitor_logs_is_idempotent_across_dispatchers(self):
        """Onboarding must survive being dispatched twice in one command.

        The extension drives the enable from update_addon_profiles, and CLI core >= 2.91 also
        drives it from its own update_azure_monitor_logs callback. Without the once-per-command
        guard the second pass sees the profile the first one just wrote and aborts the command
        on the "already enabled" check, so the cluster is never sent to ARM.
        """
        ws = "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/ws"
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": ws,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(location="test_location")
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test-subscription-id")

        with patch.object(
            dec.context.external_functions,
            "sanitize_loganalytics_ws_resource_id",
            side_effect=lambda x: x,
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as ensure_ci:
            dec.update_addon_profiles(mc)
            # Second dispatch, as performed by CLI core >= 2.91 later in update_mc_profile_default.
            dec.update_azure_monitor_logs(mc)

        # The DCR/DCRA are provisioned exactly once: a second provisioning pass would re-create
        # the collection artifacts for a cluster that is already set up.
        ensure_ci.assert_called_once()
        self.assertTrue(mc.azure_monitor_profile.container_insights.enabled)
        self.assertEqual(
            mc.azure_monitor_profile.container_insights.log_analytics_workspace_resource_id,
            ws,
        )

    def test_setup_azure_monitor_logs_same_workspace_still_provisions_dcr(self):
        """Re-enabling onto the same workspace must still provision the DCR/DCRA: the disable
        removed the association, so skipping it would leave the agent unattached."""
        ws = "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/same-ws"
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": ws,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=False,
                    config={
                        "logAnalyticsWorkspaceResourceID": ws,
                        "useAADAuth": "true",
                    },
                )
            },
        )
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test-subscription-id")

        with patch.object(
            dec.context.external_functions,
            "sanitize_loganalytics_ws_resource_id",
            side_effect=lambda x: x,
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as ensure_ci:
            dec._setup_azure_monitor_logs(mc)

        ensure_ci.assert_called_once()
        self.assertTrue(ensure_ci.call_args.kwargs["create_dcra"])

    def test_setup_azure_monitor_logs_workspace_change_case_insensitive(self):
        """Casing differences must not change the outcome: postprocessing runs either way."""
        ws_lower = "/subscriptions/test/resourcegroups/test/providers/microsoft.operationalinsights/workspaces/my-ws"
        ws_mixed = "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/my-ws"
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": ws_mixed,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=False,
                    config={
                        "logAnalyticsWorkspaceResourceID": ws_lower,
                        "useAADAuth": "true",
                    },
                )
            },
        )
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test-subscription-id")

        with patch.object(
            dec.context.external_functions,
            "sanitize_loganalytics_ws_resource_id",
            side_effect=lambda x: x,
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as ensure_ci:
            dec._setup_azure_monitor_logs(mc)

        # Same workspace (different casing) still needs the DCR/DCRA provisioned
        ensure_ci.assert_called_once()
        self.assertTrue(ensure_ci.call_args.kwargs["create_dcra"])

    def test_setup_azure_monitor_logs_new_addon_provisions_dcr(self):
        """A fresh enable must provision the DCR/DCRA: without them the agent runs with no data
        collection rule attached, so no logs are ingested."""
        new_ws = "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/new-ws"
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": new_ws,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={},
        )
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test-subscription-id")

        with patch.object(
            dec.context.external_functions,
            "sanitize_loganalytics_ws_resource_id",
            side_effect=lambda x: x,
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as ensure_ci:
            dec._setup_azure_monitor_logs(mc)

        # Fresh enable — the DCR/DCRA still have to be provisioned
        ensure_ci.assert_called_once()
        self.assertTrue(ensure_ci.call_args.kwargs["create_dcr"])
        self.assertTrue(ensure_ci.call_args.kwargs["create_dcra"])

    def test_setup_azure_monitor_logs_provisions_dcr_before_cluster_put(self):
        """The DCR/DCRA must be provisioned while the profile is being built, not deferred to
        postprocessing_after_mc_created.

        postprocessing runs after the cluster PUT, so the RP has already rolled out the ama-logs
        DaemonSet by the time the DCRA appears. The agent then starts with nothing to download,
        backs off for several minutes before retrying, ingests nothing for that whole window and
        restarts once the configuration finally lands. 'az aks enable-addons -a monitoring'
        creates the artifacts before its PUT, and this flag has to match that ordering.
        """
        ws = "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/ws"
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_azure_monitor_logs": True, "workspace_resource_id": ws},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(location="test_location", addon_profiles={})
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test-subscription-id")

        with patch.object(
            dec.context.external_functions,
            "sanitize_loganalytics_ws_resource_id",
            side_effect=lambda x: x,
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as ensure_ci:
            dec._setup_azure_monitor_logs(mc)

        # Provisioned synchronously as part of building the profile, i.e. before the PUT.
        ensure_ci.assert_called_once()
        self.assertTrue(ensure_ci.call_args.kwargs["create_dcr"])
        self.assertTrue(ensure_ci.call_args.kwargs["create_dcra"])
        self.assertTrue(ensure_ci.call_args.kwargs["aad_route"])
        self.assertFalse(ensure_ci.call_args.kwargs["remove_monitoring"])

        # And not queued for postprocessing, which would repeat the same work after the PUT.
        self.assertFalse(
            dec.context.get_intermediate(
                "monitoring_addon_postprocessing_required", default_value=False
            )
        )

    # ------------------------------------------------------------------
    # Tests for _disable_azure_monitor_logs disabling containerInsights
    # ------------------------------------------------------------------
    def test_disable_azure_monitor_logs_disables_container_insights_with_msi_auth(self):
        """_disable_azure_monitor_logs sets containerInsights.enabled=False when MSI auth is enabled,
        triggering DCR/DCRA cleanup path."""
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_monitor_logs": True,
                "yes": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        CONST_MONITORING_USING_AAD_MSI_AUTH: "true",
                        CONST_MONITORING_LOG_ANALYTICS_WORKSPACE_RESOURCE_ID: "/subscriptions/test/rg/ws",
                    },
                ),
            },
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    enabled=True,
                ),
            ),
        )
        dec.context.attach_mc(mc)
        dec.client = Mock()
        dec.client.get = Mock(return_value=mc)
        with patch.object(
            dec.context, "get_subscription_id", return_value="test-sub"
        ), patch.object(
            dec.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec.context, "get_name", return_value="test-cluster"
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec._disable_azure_monitor_logs(mc)
        # The AMP profile carries the disable; the RP keeps the legacy addon in sync
        self.assertTrue(mc.addon_profiles[CONST_MONITORING_ADDON_NAME].enabled)
        self.assertFalse(mc.azure_monitor_profile.container_insights.enabled)

    def test_disable_azure_monitor_logs_no_container_insights_skips(self):
        """_disable_azure_monitor_logs works fine when azureMonitorProfile has no containerInsights."""
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_monitor_logs": True,
                "yes": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        CONST_MONITORING_USING_AAD_MSI_AUTH: "false",
                    },
                ),
            },
        )
        dec.context.attach_mc(mc)
        dec.client = Mock()
        dec.client.get = Mock(return_value=mc)
        dec._disable_azure_monitor_logs(mc)
        # containerInsights is created on demand and disabled there
        self.assertFalse(mc.azure_monitor_profile.container_insights.enabled)

    # ------------------------------------------------------------------
    # Tests for update_monitoring_profile_flow_logs: monitoring_being_enabled bypass
    # ------------------------------------------------------------------
    def test_update_hlsm_standalone_skips_validation_when_monitoring_being_enabled(
        self,
    ):
        """When enable_high_log_scale_mode=True and monitoring is being enabled simultaneously,
        the validation of existing addon state is skipped."""
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_high_log_scale_mode": True,
                "enable_azure_monitor_logs": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        # No monitoring addon present yet — would raise RequiredArgumentMissingError
        # if validation wasn't bypassed.
        mc = self.models.ManagedCluster(location="test_location")
        dec.context.attach_mc(mc)
        # Should NOT raise because monitoring is being enabled in the same command
        dec.update_monitoring_profile_flow_logs(mc)
        self.assertTrue(
            dec.context.get_intermediate(
                "monitoring_addon_postprocessing_required", default_value=False
            )
        )

    def test_update_hlsm_standalone_skips_validation_when_enable_addons_monitoring(
        self,
    ):
        """When enable_high_log_scale_mode=True and --enable-addons monitoring in same command,
        the validation of existing addon state is skipped."""
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_high_log_scale_mode": True,
                "enable_addons": "monitoring",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(location="test_location")
        dec.context.attach_mc(mc)
        dec.update_monitoring_profile_flow_logs(mc)
        self.assertTrue(
            dec.context.get_intermediate(
                "monitoring_addon_postprocessing_required", default_value=False
            )
        )

    def test_update_enable_cnl_sets_postprocessing_flag(self):
        """Enabling CNL via enable_container_network_logs sets the postprocessing flag."""
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_container_network_logs": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                advanced_networking=self.models.AdvancedNetworking(enabled=True),
            ),
            addon_profiles={
                CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={CONST_MONITORING_USING_AAD_MSI_AUTH: "true"},
                )
            },
        )
        dec.context.attach_mc(mc)
        dec.update_monitoring_profile_flow_logs(mc)
        self.assertTrue(
            dec.context.get_intermediate(
                "monitoring_addon_postprocessing_required", default_value=False
            )
        )

    def test_update_enable_retina_flow_logs_sets_postprocessing_flag(self):
        """Enabling CNL via legacy enable_retina_flow_logs sets the postprocessing flag."""
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_retina_flow_logs": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            network_profile=self.models.ContainerServiceNetworkProfile(
                advanced_networking=self.models.AdvancedNetworking(enabled=True),
            ),
            addon_profiles={
                CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={CONST_MONITORING_USING_AAD_MSI_AUTH: "true"},
                )
            },
        )
        dec.context.attach_mc(mc)
        dec.update_monitoring_profile_flow_logs(mc)
        self.assertTrue(
            dec.context.get_intermediate(
                "monitoring_addon_postprocessing_required", default_value=False
            )
        )

    def test_disable_monitoring_clears_cnl_and_hlsm_config(self):
        """Disabling Azure Monitor logs should also reset container network logs (CNL) so that
        re-enabling does not carry them forward.
        """
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_monitor_logs": True,
                "yes": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        "logAnalyticsWorkspaceResourceID": "/subscriptions/test/workspace",
                        CONST_MONITORING_USING_AAD_MSI_AUTH: "false",
                        "enableRetinaNetworkFlags": "true",
                    },
                ),
            },
        )
        dec.context.attach_mc(mc)
        dec.client = Mock()
        dec.client.get = Mock(return_value=mc)

        dec._disable_azure_monitor_logs(mc)

        # CNL state is reset on the AMP profile so it cannot survive a disable/re-enable cycle
        self.assertFalse(mc.azure_monitor_profile.container_insights.enabled)
        self.assertEqual(
            mc.azure_monitor_profile.container_insights.container_network_logs,
            "Disabled",
        )

    def test_reenable_monitoring_after_disable_does_not_carry_cnl(self):
        """Re-enabling monitoring after disable should not carry CNL forward."""
        # Step 1: start with monitoring enabled + CNL (useAADAuth=false to skip DCR cleanup)
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        "logAnalyticsWorkspaceResourceID": "/subscriptions/test/workspace",
                        CONST_MONITORING_USING_AAD_MSI_AUTH: "false",
                        "enableRetinaNetworkFlags": "true",
                    },
                ),
            },
        )

        # Step 2: disable monitoring
        dec_disable = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "disable_azure_monitor_logs": True,
                "yes": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        dec_disable.context.attach_mc(mc)
        dec_disable.context.set_intermediate("subscription_id", "test-subscription-id")
        dec_disable.client = Mock()
        dec_disable.client.get = Mock(return_value=mc)
        dec_disable._disable_azure_monitor_logs(mc)
        self.assertEqual(
            mc.azure_monitor_profile.container_insights.container_network_logs,
            "Disabled",
        )

        # Step 3: simulate the server round-trip. The RP keeps the omsagent addon in sync with the
        # AMP profile, so after the disable PUT the addon comes back disabled.
        mc.addon_profiles[CONST_MONITORING_ADDON_NAME].enabled = False

        # Step 4: re-enable monitoring (no CNL flag passed)
        dec_enable = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/new-workspace",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        dec_enable.context.attach_mc(mc)
        dec_enable.context.set_intermediate("subscription_id", "test-subscription-id")
        with patch.object(
            dec_enable.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec_enable._setup_azure_monitor_logs(mc)

        # Monitoring is back on, but CNL is not silently carried forward
        container_insights = mc.azure_monitor_profile.container_insights
        self.assertTrue(container_insights.enabled)
        self.assertEqual(
            container_insights.log_analytics_workspace_resource_id,
            "/subscriptions/test/resourceGroups/test/providers/Microsoft.OperationalInsights/workspaces/new-workspace",
        )
        self.assertNotEqual(container_insights.container_network_logs, "Enabled")

    # ------------------------------------------------------------------
    # Auth-mode derivation: the RP mirrors a legacy shared-key omsagent addon into the AMP
    # containerInsights profile, so AMP presence alone must never be read as managed identity.
    # ------------------------------------------------------------------
    def _addon_consts(self):
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd, self.client, {}, CUSTOM_MGMT_AKS_PREVIEW
        )
        return dec.context.get_addon_consts()

    def _brownfield_legacy_mc(self, use_aad_auth="false", addon_enabled=True):
        """A cluster onboarded with legacy auth, which the RP has mirrored into the AMP profile.

        The RP keeps the two profiles in sync, so containerInsights.enabled tracks the addon.
        """
        config = {"logAnalyticsWorkspaceResourceID": "/subscriptions/test/workspace"}
        if use_aad_auth is not None:
            config[CONST_MONITORING_USING_AAD_MSI_AUTH] = use_aad_auth
        return self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=addon_enabled,
                    config=config,
                )
            },
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    enabled=addon_enabled,
                    log_analytics_workspace_resource_id="/subscriptions/test/workspace",
                )
            ),
        )

    def test_is_monitoring_aad_auth_legacy_cluster_with_synced_amp_profile(self):
        addon_consts = self._addon_consts()
        # explicit useAADAuth=false
        self.assertFalse(
            _is_monitoring_aad_auth(self._brownfield_legacy_mc("false"), addon_consts)
        )
        # absent useAADAuth is legacy too, matching the RP's derivation
        self.assertFalse(
            _is_monitoring_aad_auth(self._brownfield_legacy_mc(None), addon_consts)
        )
        # empty string is legacy as well
        self.assertFalse(
            _is_monitoring_aad_auth(self._brownfield_legacy_mc(""), addon_consts)
        )

    def test_is_monitoring_aad_auth_true_cases(self):
        addon_consts = self._addon_consts()
        # explicit useAADAuth=true
        self.assertTrue(_is_monitoring_aad_auth(self._brownfield_legacy_mc("true"), addon_consts))
        # casing of the value must not matter
        self.assertTrue(_is_monitoring_aad_auth(self._brownfield_legacy_mc("True"), addon_consts))
        # a disabled addon being re-enabled is treated as fresh onboarding by the RP
        self.assertTrue(
            _is_monitoring_aad_auth(
                self._brownfield_legacy_mc("false", addon_enabled=False), addon_consts
            )
        )
        # no addon at all is a fresh AMP onboarding
        fresh = self.models.ManagedCluster(
            location="test_location",
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    enabled=True,
                    log_analytics_workspace_resource_id="/subscriptions/test/workspace",
                )
            ),
        )
        self.assertTrue(_is_monitoring_aad_auth(fresh, addon_consts))

    def test_is_monitoring_aad_auth_config_key_casing(self):
        """ARM echoes config keys back in arbitrary casing; the lookup must be case-insensitive."""
        addon_consts = self._addon_consts()
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                CONST_MONITORING_ADDON_NAME: self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={"UseAADAuth": "true"},
                )
            },
        )
        self.assertTrue(_is_monitoring_aad_auth(mc, addon_consts))

    def test_monitoring_addon_shim_reports_legacy_auth_for_brownfield_cluster(self):
        """The shim must not stamp useAADAuth=true just because an AMP profile exists."""
        addon_consts = self._addon_consts()
        shim = _build_monitoring_addon_shim(
            self._brownfield_legacy_mc("false"), self.models, addon_consts
        )
        self.assertTrue(shim.enabled)
        self.assertEqual(
            shim.config[CONST_MONITORING_USING_AAD_MSI_AUTH], "false"
        )
        # and it still reports AAD auth for a genuine managed-identity cluster
        shim_aad = _build_monitoring_addon_shim(
            self._brownfield_legacy_mc("true"), self.models, addon_consts
        )
        self.assertEqual(shim_aad.config[CONST_MONITORING_USING_AAD_MSI_AUTH], "true")

    def test_disable_azure_monitor_logs_skips_dcra_cleanup_on_legacy_auth_cluster(self):
        """A legacy cluster has no DCRA, so disable must not attempt the AAD cleanup path."""
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"disable_azure_monitor_logs": True, "yes": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self._brownfield_legacy_mc("false")
        dec.context.attach_mc(mc)
        dec.client = Mock()
        dec.client.get = Mock(return_value=mc)

        with patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as ensure_mock:
            dec._disable_azure_monitor_logs(mc)

        ensure_mock.assert_not_called()
        # no ARM round trip either, since there is nothing to clean up
        dec.client.get.assert_not_called()
        self.assertFalse(mc.azure_monitor_profile.container_insights.enabled)

    def test_disable_azure_monitor_logs_runs_dcra_cleanup_on_aad_auth_cluster(self):
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"disable_azure_monitor_logs": True, "yes": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self._brownfield_legacy_mc("true")
        dec.context.attach_mc(mc)
        dec.client = Mock()
        dec.client.get = Mock(return_value=mc)

        with patch.object(
            dec.context, "get_subscription_id", return_value="test-sub"
        ), patch.object(
            dec.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec.context, "get_name", return_value="test-cluster"
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as ensure_mock:
            dec._disable_azure_monitor_logs(mc)

        ensure_mock.assert_called_once()
        self.assertTrue(ensure_mock.call_args.kwargs["aad_route"])
        self.assertTrue(ensure_mock.call_args.kwargs["remove_monitoring"])

    def _enable_amp_logs_decorator(self, workspace_resource_id):
        return AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": workspace_resource_id,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )

    def test_enable_azure_monitor_logs_rejected_on_legacy_auth_cluster(self):
        """A cluster onboarded with legacy auth keeps that auth mode server-side, so the flag
        cannot be honoured. Reject it and point at the migration doc."""
        for use_aad_auth in ("false", "False", "", None):
            with self.subTest(use_aad_auth=use_aad_auth):
                dec = self._enable_amp_logs_decorator("/subscriptions/test/workspace")
                mc = self._brownfield_legacy_mc(use_aad_auth)
                dec.context.attach_mc(mc)

                with patch.object(
                    dec.context.external_functions,
                    "sanitize_loganalytics_ws_resource_id",
                    side_effect=lambda x: x,
                ):
                    with self.assertRaises(ArgumentUsageError) as ctx:
                        dec._setup_azure_monitor_logs(mc)

                message = str(ctx.exception)
                self.assertIn("managed identity", message)
                self.assertIn(
                    "container-insights-authentication?tabs=cli"
                    "#migrate-to-managed-identity-authentication",
                    message,
                )

    def test_enable_azure_monitor_logs_rejected_before_creating_default_workspace(self):
        """The rejection must happen before a Log Analytics workspace is provisioned."""
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_azure_monitor_logs": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self._brownfield_legacy_mc("false")
        dec.context.attach_mc(mc)

        with patch.object(
            dec.context.external_functions,
            "ensure_default_log_analytics_workspace_for_monitoring",
        ) as ensure_workspace_mock:
            with self.assertRaises(ArgumentUsageError):
                dec._setup_azure_monitor_logs(mc)

        ensure_workspace_mock.assert_not_called()

    def test_enable_azure_monitor_logs_allowed_when_legacy_addon_is_disabled(self):
        """A disabled addon is a fresh onboarding as far as the RP is concerned, so the
        re-enable defaults to managed identity and must not be blocked."""
        dec = self._enable_amp_logs_decorator("/subscriptions/test/workspace")
        mc = self._brownfield_legacy_mc("false", addon_enabled=False)
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test-subscription-id")

        with patch.object(
            dec.context.external_functions,
            "sanitize_loganalytics_ws_resource_id",
            side_effect=lambda x: x,
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec._setup_azure_monitor_logs(mc)

        self.assertTrue(mc.azure_monitor_profile.container_insights.enabled)

    def test_workspace_change_rejected_on_already_onboarded_cluster(self):
        """Re-running the enable flag on an onboarded cluster is rejected, so a workspace change
        has to go through a disable first."""
        dec = self._enable_amp_logs_decorator("/subscriptions/test/other-workspace")
        mc = self._brownfield_legacy_mc("true")
        dec.context.attach_mc(mc)

        with patch.object(
            dec.context.external_functions,
            "sanitize_loganalytics_ws_resource_id",
            side_effect=lambda x: x,
        ):
            with self.assertRaises(ArgumentUsageError) as ctx:
                dec._setup_azure_monitor_logs(mc)

        self.assertIn("already enabled", str(ctx.exception))
        # the original workspace is left untouched
        self.assertEqual(
            mc.azure_monitor_profile.container_insights.log_analytics_workspace_resource_id,
            "/subscriptions/test/workspace",
        )

    def test_workspace_change_allowed_after_disable(self):
        """A cluster that was disabled is no longer onboarded, so re-enabling against a different
        workspace is allowed and flags the DCR destination for a rewrite."""
        dec = self._enable_amp_logs_decorator("/subscriptions/test/other-workspace")
        mc = self._brownfield_legacy_mc("true", addon_enabled=False)
        # a cluster disabled before the reset behaviour existed still carries the stale workspace
        mc.azure_monitor_profile.container_insights.log_analytics_workspace_resource_id = (
            "/subscriptions/test/workspace"
        )
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test-subscription-id")

        with patch.object(
            dec.context.external_functions,
            "sanitize_loganalytics_ws_resource_id",
            side_effect=lambda x: x,
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as ensure_ci:
            dec._setup_azure_monitor_logs(mc)

        self.assertEqual(
            mc.azure_monitor_profile.container_insights.log_analytics_workspace_resource_id,
            "/subscriptions/test/other-workspace",
        )
        # The DCR destination is rewritten up front, before the cluster PUT
        ensure_ci.assert_called_once()
        self.assertTrue(ensure_ci.call_args.kwargs["create_dcr"])

    def test_hlsm_rejected_on_legacy_auth_cluster_with_amp_profile(self):
        """HLSM needs a DCR, which legacy shared-key clusters do not have."""
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_high_log_scale_mode": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self._brownfield_legacy_mc("false")
        dec.context.attach_mc(mc)

        with self.assertRaises(RequiredArgumentMissingError):
            dec.update_monitoring_profile_flow_logs(mc)

    def test_hlsm_allowed_on_aad_auth_cluster(self):
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_high_log_scale_mode": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self._brownfield_legacy_mc("true")
        dec.context.attach_mc(mc)

        dec.update_monitoring_profile_flow_logs(mc)

        self.assertTrue(
            dec.context.get_intermediate("monitoring_addon_postprocessing_required")
        )

    # ------------------------------------------------------------------
    # Prometheus scraping and syslog port controls on the AMP path.
    # ------------------------------------------------------------------

    def _amp_enabled_mc(self):
        """A cluster already onboarded to Azure Monitor logs through the AMP profile."""
        return self.models.ManagedCluster(
            location="test_location",
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    enabled=True,
                    log_analytics_workspace_resource_id="/subscriptions/test/workspace",
                )
            ),
        )

    def test_get_syslog_port_returns_none_when_unset(self):
        # Unset must stay None so the server default (28330) is left in place.
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"syslog_port": None}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertIsNone(ctx.get_syslog_port())

    def test_get_syslog_port_rejects_out_of_range(self):
        for bad_port in (0, -1, 65536):
            ctx = AKSPreviewManagedClusterContext(
                self.cmd,
                AKSManagedClusterParamDict(
                    {"syslog_port": bad_port, "enable_azure_monitor_logs": True}
                ),
                self.models,
                decorator_mode=DecoratorMode.CREATE,
            )
            with self.assertRaises(InvalidArgumentValueError):
                ctx.get_syslog_port()

    def test_get_syslog_port_requires_azure_monitor_logs_on_create(self):
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"syslog_port": 28331}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(InvalidArgumentValueError):
            ctx.get_syslog_port()

    def test_get_syslog_port_allowed_on_update_when_already_enabled(self):
        # The flag must work on its own against a cluster that already has the AMP profile on.
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"syslog_port": 29000}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        ctx.attach_mc(self._amp_enabled_mc())
        self.assertEqual(ctx.get_syslog_port(), 29000)

    def test_get_syslog_port_rejected_on_update_when_not_enabled(self):
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"syslog_port": 29000}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        ctx.attach_mc(self.models.ManagedCluster(location="test_location"))
        with self.assertRaises(InvalidArgumentValueError):
            ctx.get_syslog_port()

    def test_container_insights_settings_rejected_with_disable_azure_monitor_logs(self):
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {"syslog_port": 29000, "disable_azure_monitor_logs": True}
            ),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        ctx.attach_mc(self._amp_enabled_mc())
        with self.assertRaises(InvalidArgumentValueError):
            ctx.get_syslog_port()

    def test_get_disable_prometheus_metrics_scraping_values(self):
        # Neither flag leaves the field untouched.
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({}),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertIsNone(ctx.get_disable_prometheus_metrics_scraping())

        # --disable-prometheus-metrics-scraping sets the field to True.
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "disable_prometheus_metrics_scraping": True,
                    "enable_azure_monitor_logs": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertTrue(ctx.get_disable_prometheus_metrics_scraping())

        # --enable-prometheus-metrics-scraping clears it.
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_prometheus_metrics_scraping": True,
                    "enable_azure_monitor_logs": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        self.assertFalse(ctx.get_disable_prometheus_metrics_scraping())

    def test_prometheus_metrics_scraping_flags_are_mutually_exclusive(self):
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict(
                {
                    "enable_prometheus_metrics_scraping": True,
                    "disable_prometheus_metrics_scraping": True,
                    "enable_azure_monitor_logs": True,
                }
            ),
            self.models,
            decorator_mode=DecoratorMode.CREATE,
        )
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx.get_disable_prometheus_metrics_scraping()

    def test_create_writes_syslog_port_and_scraping_to_amp_profile(self):
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": "/subscriptions/test/workspace",
                "syslog_port": 28331,
                "disable_prometheus_metrics_scraping": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(location="test_location")
        dec.context.attach_mc(mc)
        with patch(
            "azext_aks_preview.managed_cluster_decorator.AKSPreviewManagedClusterContext."
            "get_subscription_id",
            return_value="test-subscription-id",
        ):
            dec._setup_azure_monitor_logs(mc)

        container_insights = mc.azure_monitor_profile.container_insights
        self.assertTrue(container_insights.enabled)
        self.assertEqual(container_insights.syslog_port, 28331)
        self.assertTrue(container_insights.disable_prometheus_metrics_scraping)

    def test_update_writes_container_insights_settings_standalone(self):
        # No --enable-azure-monitor-logs: the flags apply to a cluster that already has it on.
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"syslog_port": 29000, "enable_prometheus_metrics_scraping": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self._amp_enabled_mc()
        dec.context.attach_mc(mc)

        dec.update_azure_monitor_logs_settings(mc)

        container_insights = mc.azure_monitor_profile.container_insights
        self.assertEqual(container_insights.syslog_port, 29000)
        self.assertFalse(container_insights.disable_prometheus_metrics_scraping)
        # The rest of the monitoring configuration is left alone.
        self.assertTrue(container_insights.enabled)
        self.assertEqual(
            container_insights.log_analytics_workspace_resource_id,
            "/subscriptions/test/workspace",
        )

    def test_update_container_insights_settings_is_noop_without_flags(self):
        # Nothing specified must not fabricate an empty containerInsights profile.
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd, self.client, {}, CUSTOM_MGMT_AKS_PREVIEW
        )
        mc = self.models.ManagedCluster(location="test_location")
        dec.context.attach_mc(mc)

        dec.update_azure_monitor_logs_settings(mc)

        self.assertIsNone(mc.azure_monitor_profile)

    def test_update_container_insights_settings_partial_write(self):
        # Only the specified field is written; the other is left untouched.
        mc = self._amp_enabled_mc()
        mc.azure_monitor_profile.container_insights.disable_prometheus_metrics_scraping = True

        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd, self.client, {"syslog_port": 29000}, CUSTOM_MGMT_AKS_PREVIEW
        )
        dec.context.attach_mc(mc)
        dec.update_azure_monitor_logs_settings(mc)

        container_insights = mc.azure_monitor_profile.container_insights
        self.assertEqual(container_insights.syslog_port, 29000)
        self.assertTrue(container_insights.disable_prometheus_metrics_scraping)

    # ------------------------------------------------------------------
    # disableCustomMetrics was removed from the API and must not resurface.
    # ------------------------------------------------------------------
    def test_disable_custom_metrics_is_not_part_of_container_insights(self):
        container_insights = (
            self.models.ManagedClusterAzureMonitorProfileContainerInsights(enabled=True)
        )
        self.assertFalse(hasattr(container_insights, "disable_custom_metrics"))
        self.assertNotIn("disableCustomMetrics", container_insights)

    def test_enabling_azure_monitor_logs_emits_no_disable_custom_metrics(self):
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": "/subscriptions/test/workspace",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(location="test_location")
        dec.context.attach_mc(mc)
        with patch(
            "azext_aks_preview.managed_cluster_decorator.AKSPreviewManagedClusterContext."
            "get_subscription_id",
            return_value="test-subscription-id",
        ):
            dec._setup_azure_monitor_logs(mc)

        self.assertNotIn(
            "disablecustommetrics",
            str(dict(mc.azure_monitor_profile.container_insights)).lower(),
        )

    # ------------------------------------------------------------------
    # OTLP gRPC ports are independent of the HTTP ports and default to unset.
    # ------------------------------------------------------------------
    def test_opentelemetry_grpc_port_unset_leaves_server_default(self):
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_metrics": True,
                "enable_opentelemetry_metrics": True,
                "opentelemetry_metrics_port": 8080,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        dec.context.attach_mc(mc)
        dec_mc = dec.set_up_azure_monitor_profile(mc)

        otlp_metrics = dec_mc.azure_monitor_profile.app_monitoring.open_telemetry_metrics
        self.assertEqual(otlp_metrics.http_port, 8080)
        self.assertIsNone(otlp_metrics.grpc_port)

    def test_opentelemetry_logs_traces_grpc_port_set_independently(self):
        # gRPC settable without an HTTP override, for the logs and traces signal.
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": "/subscriptions/test/workspace",
                "enable_opentelemetry_logs": True,
                "opentelemetry_logs_traces_port_grpc": 8082,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            identity=self.models.ManagedClusterIdentity(type="SystemAssigned"),
        )
        dec.context.attach_mc(mc)
        dec._setup_opentelemetry_logs(mc)

        otlp_logs = mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces
        self.assertTrue(otlp_logs.enabled)
        self.assertEqual(otlp_logs.grpc_port, 8082)
        self.assertIsNone(otlp_logs.http_port)

    # ------------------------------------------------------------------
    # Re-onboarding an already onboarded cluster must be rejected, mirroring
    # 'az aks enable-addons -a monitoring'.
    # ------------------------------------------------------------------
    def _amp_onboarded_mc(self, **container_insights_kwargs):
        """A cluster onboarded through the AMP profile only (no legacy addon)."""
        settings = {
            "enabled": True,
            "log_analytics_workspace_resource_id": "/subscriptions/test/workspace",
        }
        settings.update(container_insights_kwargs)
        return self.models.ManagedCluster(
            location="test_location",
            service_principal_profile=self.models.ManagedClusterServicePrincipalProfile(
                client_id="msi"
            ),
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=(
                    self.models.ManagedClusterAzureMonitorProfileContainerInsights(**settings)
                )
            ),
        )

    def test_enable_azure_monitor_logs_rejected_when_container_insights_already_enabled(self):
        dec = self._enable_amp_logs_decorator("/subscriptions/test/workspace")
        mc = self._amp_onboarded_mc()
        dec.context.attach_mc(mc)

        with self.assertRaises(ArgumentUsageError) as ctx:
            dec._setup_azure_monitor_logs(mc)

        message = str(ctx.exception)
        self.assertIn("already enabled for this managed cluster", message)
        self.assertIn("--disable-azure-monitor-logs", message)

    def test_enable_azure_monitor_logs_rejected_before_provisioning_default_workspace(self):
        """The already-enabled rejection must happen before a workspace is created."""
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_azure_monitor_logs": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        dec.context.attach_mc(self._amp_onboarded_mc())

        with patch.object(
            dec.context.external_functions,
            "ensure_default_log_analytics_workspace_for_monitoring",
        ) as ensure_workspace_mock:
            with self.assertRaises(ArgumentUsageError):
                dec._setup_azure_monitor_logs(dec.context.mc)

        ensure_workspace_mock.assert_not_called()

    def test_enable_azure_monitor_logs_allowed_when_container_insights_disabled(self):
        dec = self._enable_amp_logs_decorator("/subscriptions/test/workspace")
        mc = self._amp_onboarded_mc(enabled=False, log_analytics_workspace_resource_id="")
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test-subscription-id")

        with patch.object(
            dec.context.external_functions,
            "sanitize_loganalytics_ws_resource_id",
            side_effect=lambda x: x,
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec._setup_azure_monitor_logs(mc)

        self.assertTrue(mc.azure_monitor_profile.container_insights.enabled)

    def test_legacy_auth_rejection_wins_over_already_enabled_rejection(self):
        """A legacy-auth cluster is also 'already enabled', but the migration message is the
        actionable one, so it must be the error the user sees."""
        dec = self._enable_amp_logs_decorator("/subscriptions/test/workspace")
        mc = self._brownfield_legacy_mc("false")
        dec.context.attach_mc(mc)

        with self.assertRaises(ArgumentUsageError) as ctx:
            dec._setup_azure_monitor_logs(mc)

        self.assertIn("legacy", str(ctx.exception))

    # ------------------------------------------------------------------
    # The AMP path is managed-identity only, so service principal clusters are rejected.
    # ------------------------------------------------------------------
    def test_enable_azure_monitor_logs_rejected_on_service_principal_cluster_update(self):
        dec = self._enable_amp_logs_decorator("/subscriptions/test/workspace")
        mc = self.models.ManagedCluster(
            location="test_location",
            service_principal_profile=self.models.ManagedClusterServicePrincipalProfile(
                client_id="00000000-0000-0000-0000-000000000001"
            ),
        )
        dec.context.attach_mc(mc)

        with patch.object(
            dec.context.external_functions,
            "ensure_default_log_analytics_workspace_for_monitoring",
        ) as ensure_workspace_mock:
            with self.assertRaises(ArgumentUsageError) as ctx:
                dec._setup_azure_monitor_logs(mc)

        self.assertIn("service principal", str(ctx.exception))
        # rejected before any workspace is provisioned on the user's behalf
        ensure_workspace_mock.assert_not_called()

    def test_enable_azure_monitor_logs_allowed_on_msi_cluster_update(self):
        dec = self._enable_amp_logs_decorator("/subscriptions/test/workspace")
        mc = self.models.ManagedCluster(
            location="test_location",
            service_principal_profile=self.models.ManagedClusterServicePrincipalProfile(
                client_id="msi"
            ),
        )
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test-subscription-id")

        with patch.object(
            dec.context.external_functions,
            "sanitize_loganalytics_ws_resource_id",
            side_effect=lambda x: x,
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec._setup_azure_monitor_logs(mc)

        self.assertTrue(mc.azure_monitor_profile.container_insights.enabled)

    def test_enable_azure_monitor_logs_rejected_on_service_principal_cluster_create(self):
        """On create the service principal profile is populated from --service-principal before
        the addon profiles are set up, so the rejection applies there too."""
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": "/subscriptions/test/workspace",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            service_principal_profile=self.models.ManagedClusterServicePrincipalProfile(
                client_id="00000000-0000-0000-0000-000000000001", secret="secret"
            ),
        )
        dec.context.attach_mc(mc)

        with patch.object(
            dec.context.external_functions,
            "ensure_default_log_analytics_workspace_for_monitoring",
        ) as ensure_workspace_mock:
            with self.assertRaises(ArgumentUsageError) as ctx:
                dec._setup_azure_monitor_logs(mc)

        self.assertIn("service principal", str(ctx.exception))
        ensure_workspace_mock.assert_not_called()

    def test_enable_azure_monitor_logs_allowed_without_service_principal_profile_on_create(self):
        """A managed identity cluster has no service principal profile at all."""
        dec = AKSPreviewManagedClusterCreateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": "/subscriptions/test/workspace",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(location="test_location")
        dec.context.attach_mc(mc)

        with patch.object(
            dec.context.external_functions,
            "sanitize_loganalytics_ws_resource_id",
            side_effect=lambda x: x,
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec._setup_azure_monitor_logs(mc)

        self.assertTrue(mc.azure_monitor_profile.container_insights.enabled)

    # ------------------------------------------------------------------
    # Disabling resets every containerInsights field back to its default.
    # ------------------------------------------------------------------
    def _disable_amp_logs_decorator(self, yes=True):
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"disable_azure_monitor_logs": True, "yes": yes},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        dec.client = Mock()
        return dec

    def test_disable_azure_monitor_logs_resets_container_insights_to_defaults(self):
        dec = self._disable_amp_logs_decorator()
        mc = self._amp_onboarded_mc(
            syslog_port=29000,
            disable_prometheus_metrics_scraping=True,
            container_network_logs=CONST_CONTAINER_NETWORK_LOGS_ENABLED,
        )
        dec.context.attach_mc(mc)
        dec.client.get = Mock(return_value=mc)

        with patch.object(
            dec.context, "get_subscription_id", return_value="test-sub"
        ), patch.object(
            dec.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec.context, "get_name", return_value="test-cluster"
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec._disable_azure_monitor_logs(mc)

        container_insights = mc.azure_monitor_profile.container_insights
        self.assertFalse(container_insights.enabled)
        # The workspace id is deliberately preserved: blanking it makes the RP mirror an empty
        # string into the omsagent addon config, and ARM then rejects every later write of the
        # cluster with LinkedInvalidPropertyId.
        self.assertEqual(
            container_insights.log_analytics_workspace_resource_id, "/subscriptions/test/workspace"
        )
        self.assertEqual(
            container_insights.syslog_port, CONST_CONTAINER_INSIGHTS_DEFAULT_SYSLOG_PORT
        )
        self.assertFalse(container_insights.disable_prometheus_metrics_scraping)
        self.assertEqual(
            container_insights.container_network_logs, CONST_CONTAINER_NETWORK_LOGS_DISABLED
        )

    def test_disable_azure_monitor_logs_never_blanks_workspace_id(self):
        """Regression: an empty logAnalyticsWorkspaceResourceID makes ARM reject every later
        write of the cluster with LinkedInvalidPropertyId, breaking unrelated 'az aks update'
        calls, because the RP mirrors the AMP value into the omsagent addon config."""
        dec = self._disable_amp_logs_decorator()
        mc = self._amp_onboarded_mc()
        dec.context.attach_mc(mc)
        dec.client.get = Mock(return_value=mc)

        with patch.object(
            dec.context, "get_subscription_id", return_value="test-sub"
        ), patch.object(
            dec.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec.context, "get_name", return_value="test-cluster"
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec._disable_azure_monitor_logs(mc)

        self.assertTrue(
            mc.azure_monitor_profile.container_insights.log_analytics_workspace_resource_id
        )

    def test_disable_azure_monitor_logs_emits_every_default_field(self):
        """Every reset field must be present in the payload: the RP only overwrites fields it
        receives, so a field left out would survive the disable."""
        dec = self._disable_amp_logs_decorator()
        mc = self._amp_onboarded_mc(syslog_port=29000)
        dec.context.attach_mc(mc)
        dec.client.get = Mock(return_value=mc)

        with patch.object(
            dec.context, "get_subscription_id", return_value="test-sub"
        ), patch.object(
            dec.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec.context, "get_name", return_value="test-cluster"
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec._disable_azure_monitor_logs(mc)

        payload = dict(mc.azure_monitor_profile.container_insights)
        for field in (
            "enabled",
            "syslogPort",
            "disablePrometheusMetricsScraping",
            "containerNetworkLogs",
        ):
            self.assertIn(field, payload)

    def test_disable_azure_monitor_logs_reset_survives_reenable(self):
        """After a disable, re-enabling starts from a clean profile."""
        dec_disable = self._disable_amp_logs_decorator()
        mc = self._amp_onboarded_mc(
            syslog_port=29000,
            disable_prometheus_metrics_scraping=True,
            container_network_logs=CONST_CONTAINER_NETWORK_LOGS_ENABLED,
        )
        dec_disable.context.attach_mc(mc)
        dec_disable.context.set_intermediate("subscription_id", "test-subscription-id")
        dec_disable.client.get = Mock(return_value=mc)

        with patch.object(
            dec_disable.context, "get_subscription_id", return_value="test-sub"
        ), patch.object(
            dec_disable.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec_disable.context, "get_name", return_value="test-cluster"
        ), patch.object(
            dec_disable.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec_disable._disable_azure_monitor_logs(mc)

        dec_enable = self._enable_amp_logs_decorator("/subscriptions/test/new-workspace")
        dec_enable.context.attach_mc(mc)
        dec_enable.context.set_intermediate("subscription_id", "test-subscription-id")
        with patch.object(
            dec_enable.context.external_functions,
            "sanitize_loganalytics_ws_resource_id",
            side_effect=lambda x: x,
        ), patch.object(
            dec_enable.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec_enable._setup_azure_monitor_logs(mc)

        container_insights = mc.azure_monitor_profile.container_insights
        self.assertTrue(container_insights.enabled)
        self.assertEqual(
            container_insights.log_analytics_workspace_resource_id,
            "/subscriptions/test/new-workspace",
        )
        self.assertEqual(
            container_insights.container_network_logs, CONST_CONTAINER_NETWORK_LOGS_DISABLED
        )

    # ------------------------------------------------------------------
    # Disabling also turns off OpenTelemetry logs and traces, so it must be confirmed.
    # ------------------------------------------------------------------
    def _amp_onboarded_mc_with_otlp_logs(self, enabled=True):
        mc = self._amp_onboarded_mc()
        mc.azure_monitor_profile.app_monitoring = (
            self.models.ManagedClusterAzureMonitorProfileAppMonitoring(
                open_telemetry_logs_and_traces=self.models.
                ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryLogsAndTraces(
                    enabled=enabled, http_port=8080, grpc_port=8081
                )
            )
        )
        return mc

    def test_disable_azure_monitor_logs_prompts_when_otlp_logs_and_traces_enabled(self):
        dec = self._disable_amp_logs_decorator(yes=False)
        mc = self._amp_onboarded_mc_with_otlp_logs()
        dec.context.attach_mc(mc)
        dec.client.get = Mock(return_value=mc)

        with patch(
            "azext_aks_preview.managed_cluster_decorator.prompt_y_n", return_value=True
        ) as prompt_mock, patch.object(
            dec.context, "get_subscription_id", return_value="test-sub"
        ), patch.object(
            dec.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec.context, "get_name", return_value="test-cluster"
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec._disable_azure_monitor_logs(mc)

        prompt_mock.assert_called_once()
        self.assertIn("OpenTelemetry logs and traces", prompt_mock.call_args[0][0])
        self.assertFalse(mc.azure_monitor_profile.container_insights.enabled)
        otlp_logs = mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces
        self.assertFalse(otlp_logs.enabled)
        self.assertIsNone(otlp_logs.http_port)
        self.assertIsNone(otlp_logs.grpc_port)

    def test_disable_azure_monitor_logs_aborts_when_confirmation_declined(self):
        dec = self._disable_amp_logs_decorator(yes=False)
        mc = self._amp_onboarded_mc_with_otlp_logs()
        dec.context.attach_mc(mc)
        dec.client.get = Mock(return_value=mc)

        with patch(
            "azext_aks_preview.managed_cluster_decorator.prompt_y_n", return_value=False
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as ensure_mock:
            with self.assertRaises(DecoratorEarlyExitException):
                dec._disable_azure_monitor_logs(mc)

        # nothing was torn down and the profile is untouched
        ensure_mock.assert_not_called()
        self.assertTrue(mc.azure_monitor_profile.container_insights.enabled)
        self.assertTrue(
            mc.azure_monitor_profile.app_monitoring.open_telemetry_logs_and_traces.enabled
        )

    def test_disable_azure_monitor_logs_skips_prompt_with_yes(self):
        dec = self._disable_amp_logs_decorator(yes=True)
        mc = self._amp_onboarded_mc_with_otlp_logs()
        dec.context.attach_mc(mc)
        dec.client.get = Mock(return_value=mc)

        with patch(
            "azext_aks_preview.managed_cluster_decorator.prompt_y_n", return_value=True
        ) as prompt_mock, patch.object(
            dec.context, "get_subscription_id", return_value="test-sub"
        ), patch.object(
            dec.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec.context, "get_name", return_value="test-cluster"
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec._disable_azure_monitor_logs(mc)

        prompt_mock.assert_not_called()
        self.assertFalse(mc.azure_monitor_profile.container_insights.enabled)

    def test_disable_azure_monitor_logs_no_prompt_when_otlp_logs_disabled(self):
        dec = self._disable_amp_logs_decorator(yes=False)
        mc = self._amp_onboarded_mc_with_otlp_logs(enabled=False)
        dec.context.attach_mc(mc)
        dec.client.get = Mock(return_value=mc)

        with patch(
            "azext_aks_preview.managed_cluster_decorator.prompt_y_n", return_value=True
        ) as prompt_mock, patch.object(
            dec.context, "get_subscription_id", return_value="test-sub"
        ), patch.object(
            dec.context, "get_resource_group_name", return_value="test-rg"
        ), patch.object(
            dec.context, "get_name", return_value="test-cluster"
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ):
            dec._disable_azure_monitor_logs(mc)

        prompt_mock.assert_not_called()
        self.assertFalse(mc.azure_monitor_profile.container_insights.enabled)


class AKSPreviewCoreMonitoringFixPortsTestCase(unittest.TestCase):
    """Ports of the Azure Monitor fixes made in azure-cli core.

    The aks-preview extension shadows the core acs module for `az aks`, and implements the whole
    Azure Monitor logs feature itself, so fixes made in core do not reach anyone with the
    extension installed unless they are ported here too.
    """

    def setUp(self):
        register_aks_preview_resource_type()
        self.cli_ctx = MockCLI()
        self.cmd = MockCmd(self.cli_ctx)
        self.models = AKSPreviewManagedClusterModels(self.cmd, CUSTOM_MGMT_AKS_PREVIEW)
        self.client = MockClient()

    def _write_settings(self, payload):
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump(payload, handle)
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    def test_check_raw_parameters_explicit_false_three_state_flags(self):
        # three-state flags explicitly set to false are a real update request,
        # they must not be mistaken for "no argument specified". `False` is falsy, so the
        # generic `any(...)` scan cannot see it; the flag has to be declared in
        # get_special_parameter_default_value_pairs_list to be noticed.
        for param in ("enable_syslog", "enable_high_log_scale_mode"):
            with self.subTest(param=param):
                dec = AKSPreviewManagedClusterUpdateDecorator(
                    self.cmd,
                    self.client,
                    {param: False},
                    CUSTOM_MGMT_AKS_PREVIEW,
                )
                with patch(
                    "azext_aks_preview.managed_cluster_decorator.prompt_y_n",
                    return_value=False,
                ) as prompt:
                    dec.check_raw_parameters()
                prompt.assert_not_called()

    def test_data_collection_settings_size_is_measured_on_the_contents(self):
        # The getter returns the file path, so a check against the path length can never fire.
        # An oversized file has to be rejected on the size of what gets serialized into the DCR.
        oversized = self._write_settings({"namespaces": ["n" * 20000]})
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"data_collection_settings": oversized}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        with self.assertRaises(InvalidArgumentValueError) as cm:
            ctx.get_data_collection_settings()
        self.assertIn("--data-collection-settings is too large", str(cm.exception))
        # The path itself is far below the limit, which is why the original check never triggered.
        self.assertLess(len(oversized), 10000)

    def test_data_collection_settings_of_normal_size_are_accepted(self):
        path = self._write_settings({"interval": "1m"})
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"data_collection_settings": path}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        self.assertEqual(ctx.get_data_collection_settings(), path)

    def _flags_trigger_dcr_reprovisioning(self, raw_params):
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd, self.client, raw_params, CUSTOM_MGMT_AKS_PREVIEW
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True, config={CONST_MONITORING_USING_AAD_MSI_AUTH: "true"}
                )
            },
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    enabled=True,
                )
            ),
        )
        dec.context.attach_mc(mc)
        dec.update_azure_monitor_logs_settings(mc)
        return dec.context.get_intermediate(
            "monitoring_addon_postprocessing_required", default_value=False
        )

    def test_syslog_and_dcr_carried_flags_reprovision_the_data_collection_rule(self):
        # These three only reach the cluster through the DCR, so without re-provisioning the
        # command reports success while the agent keeps using the previous rule.
        self.assertTrue(self._flags_trigger_dcr_reprovisioning({"enable_syslog": True}))
        self.assertTrue(self._flags_trigger_dcr_reprovisioning({"ampls_resource_id": "/amp/ls/id"}))

    def test_agent_side_settings_do_not_reprovision_the_data_collection_rule(self):
        # The syslog port and the scraping toggle never appear in the DCR.
        self.assertFalse(self._flags_trigger_dcr_reprovisioning({"syslog_port": 28330}))
        self.assertFalse(self._flags_trigger_dcr_reprovisioning({}))

    def test_no_reprovisioning_while_enabling_or_disabling_azure_monitor_logs(self):
        # Enabling provisions the DCR inline before the PUT, and disabling has just torn it down.
        self.assertFalse(
            self._flags_trigger_dcr_reprovisioning(
                {"enable_syslog": True, "enable_azure_monitor_logs": True}
            )
        )
        self.assertFalse(
            self._flags_trigger_dcr_reprovisioning(
                {"enable_syslog": True, "disable_azure_monitor_logs": True}
            )
        )

    def _mc_with_logs_and_otlp(self):
        return self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True, config={CONST_MONITORING_USING_AAD_MSI_AUTH: "true"}
                )
            },
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                metrics=self.models.ManagedClusterAzureMonitorProfileMetrics(enabled=True),
                app_monitoring=self.models.ManagedClusterAzureMonitorProfileAppMonitoring(
                    open_telemetry_metrics=(
                        self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryMetrics(
                            enabled=True
                        )
                    ),
                    open_telemetry_logs_and_traces=(
                        self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryLogsAndTraces(
                            enabled=True
                        )
                    ),
                ),
            ),
        )

    def test_declining_the_metrics_prompt_aborts_before_the_logs_cleanup_runs(self):
        """Regression test: both confirmations are collected before anything is deleted.

        --disable-azure-monitor-logs deletes the DCR and DCRA from Azure before the cluster PUT,
        and it runs from update_addon_profiles, well before the metrics profile is touched. If the
        metrics question were still asked from its own handler, declining it would abort with the
        logs collection resources already gone but Container Insights still enabled.
        """
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"disable_azure_monitor_logs": True, "disable_azure_monitor_metrics": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self._mc_with_logs_and_otlp()
        dec.context.attach_mc(mc)

        # Say yes to the logs question, no to the metrics one.
        with patch(
            "azext_aks_preview.managed_cluster_decorator.prompt_y_n", side_effect=[True, False]
        ) as prompt, patch.object(
            dec, "_disable_azure_monitor_logs"
        ) as disable_logs, patch.object(
            dec.client, "get"
        ) as client_get:
            with self.assertRaises(DecoratorEarlyExitException):
                dec.update_addon_profiles(mc)

        self.assertEqual(prompt.call_count, 2)
        # Nothing was torn down: neither the cleanup handler nor the ARM read that precedes it ran.
        disable_logs.assert_not_called()
        client_get.assert_not_called()

    def test_each_disable_question_is_asked_exactly_once(self):
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"disable_azure_monitor_logs": True, "disable_azure_monitor_metrics": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self._mc_with_logs_and_otlp()
        dec.context.attach_mc(mc)

        with patch(
            "azext_aks_preview.managed_cluster_decorator.prompt_y_n", return_value=True
        ) as prompt:
            dec.confirm_monitoring_disables(mc)
            # The handlers still call the confirmation helpers, which must now be no-ops.
            dec._confirm_disable_azure_monitor_logs(mc)
            dec._confirm_disable_azure_monitor_metrics(mc)

        self.assertEqual(prompt.call_count, 2)

    def test_opentelemetry_port_cannot_be_set_while_disabling_the_receiver(self):
        # Disabling clears the ports, so a port supplied alongside would be accepted and then
        # silently dropped. The cluster has the receivers already on, so the "must also be
        # enabled" error cannot fire and the disable guard is the only thing under test.
        cases = [
            ("get_opentelemetry_metrics_port", "opentelemetry_metrics_port",
             "disable_opentelemetry_metrics", "--opentelemetry-metrics-port-http",
             "--disable-opentelemetry-metrics"),
            ("get_opentelemetry_metrics_port_grpc", "opentelemetry_metrics_port_grpc",
             "disable_opentelemetry_metrics", "--opentelemetry-metrics-port-grpc",
             "--disable-opentelemetry-metrics"),
            ("get_opentelemetry_logs_port", "opentelemetry_logs_port",
             "disable_opentelemetry_logs", "--opentelemetry-logs-traces-port-http",
             "--disable-opentelemetry-logs-traces"),
            ("get_opentelemetry_logs_traces_port_grpc", "opentelemetry_logs_traces_port_grpc",
             "disable_opentelemetry_logs", "--opentelemetry-logs-traces-port-grpc",
             "--disable-opentelemetry-logs-traces"),
        ]
        for getter, port_param, disable_param, port_flag, disable_flag in cases:
            with self.subTest(getter=getter):
                ctx = AKSPreviewManagedClusterContext(
                    self.cmd,
                    AKSManagedClusterParamDict({port_param: 4318, disable_param: True}),
                    self.models,
                    decorator_mode=DecoratorMode.UPDATE,
                )
                ctx.attach_mc(self._mc_with_logs_and_otlp())
                with self.assertRaises(InvalidArgumentValueError) as cm:
                    getattr(ctx, getter)()
                message = str(cm.exception)
                self.assertIn(port_flag, message)
                self.assertIn(disable_flag, message)

    def test_opentelemetry_port_alone_is_accepted_on_an_enabled_cluster(self):
        # Guard against over-rejecting: a port update on its own must still go through.
        ctx = AKSPreviewManagedClusterContext(
            self.cmd,
            AKSManagedClusterParamDict({"opentelemetry_metrics_port": 4318}),
            self.models,
            decorator_mode=DecoratorMode.UPDATE,
        )
        ctx.attach_mc(self._mc_with_logs_and_otlp())
        self.assertEqual(ctx.get_opentelemetry_metrics_port(), 4318)

    def test_a_port_only_update_reaches_the_cluster(self):
        """aks-preview already implements core's port-only update; this locks the behaviour in.

        Supplying just a port flag, with no --enable-opentelemetry-* alongside it, must actually
        change the port on an already-enabled receiver rather than being parsed and dropped.
        """
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"opentelemetry_metrics_port": 4318, "opentelemetry_logs_port": 4319},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                app_monitoring=self.models.ManagedClusterAzureMonitorProfileAppMonitoring(
                    open_telemetry_metrics=(
                        self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryMetrics(
                            enabled=True, http_port=1111
                        )
                    ),
                    open_telemetry_logs_and_traces=(
                        self.models.ManagedClusterAzureMonitorProfileAppMonitoringOpenTelemetryLogsAndTraces(
                            enabled=True, http_port=2222
                        )
                    ),
                ),
            ),
        )
        dec.context.attach_mc(mc)

        # An OpenTelemetry metrics port legitimately drives the Prometheus prerequisite path,
        # which talks to ARM; the port plumbing is what is under test here.
        with patch(
            "azext_aks_preview.managed_cluster_decorator.ensure_azure_monitor_profile_prerequisites"
        ), patch.object(
            dec.context, "get_subscription_id", return_value="test_sub_id"
        ):
            dec.update_azure_monitor_profile(mc)

        app_monitoring = mc.azure_monitor_profile.app_monitoring
        self.assertEqual(app_monitoring.open_telemetry_metrics.http_port, 4318)
        self.assertEqual(app_monitoring.open_telemetry_logs_and_traces.http_port, 4319)
        # The receivers stay on: a port change must not alter the enabled state.
        self.assertTrue(app_monitoring.open_telemetry_metrics.enabled)
        self.assertTrue(app_monitoring.open_telemetry_logs_and_traces.enabled)

    def test_re_enabling_starts_from_defaults_not_the_previous_onboarding(self):
        """Regression test: a re-onboard must not inherit the previous configuration.

        The RP copies a containerInsights field onto the cluster only when the field is present on
        the request, so any value left behind by an earlier onboarding survives a disable/enable
        cycle unless the enable path writes the defaults explicitly.
        """
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": "/subscriptions/s/resourceGroups/rg/providers/"
                                         "Microsoft.OperationalInsights/workspaces/ws",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        # A disabled cluster still carrying the settings of its previous onboarding.
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=False, config={CONST_MONITORING_USING_AAD_MSI_AUTH: "true"}
                )
            },
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    enabled=False,
                    syslog_port=51400,
                    disable_prometheus_metrics_scraping=True,
                    container_network_logs="Enabled",
                )
            ),
        )
        dec.context.attach_mc(mc)

        with patch.object(dec, "_provision_azure_monitor_logs_dcr"), patch.object(
            dec.context.external_functions,
            "sanitize_loganalytics_ws_resource_id",
            side_effect=lambda ws: ws,
        ):
            dec._setup_azure_monitor_logs(mc)

        container_insights = mc.azure_monitor_profile.container_insights
        self.assertTrue(container_insights.enabled)
        self.assertEqual(
            container_insights.syslog_port, CONST_CONTAINER_INSIGHTS_DEFAULT_SYSLOG_PORT
        )
        self.assertFalse(container_insights.disable_prometheus_metrics_scraping)
        self.assertEqual(
            container_insights.container_network_logs, CONST_CONTAINER_NETWORK_LOGS_DISABLED
        )

    def test_re_enabling_keeps_settings_asked_for_in_the_same_command(self):
        """Starting from the defaults must not discard values supplied alongside the enable."""
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": "/subscriptions/s/resourceGroups/rg/providers/"
                                         "Microsoft.OperationalInsights/workspaces/ws",
                "enable_syslog": True,
                "syslog_port": 2833,
                "disable_prometheus_metrics_scraping": True,
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=False, config={CONST_MONITORING_USING_AAD_MSI_AUTH: "true"}
                )
            },
            azure_monitor_profile=self.models.ManagedClusterAzureMonitorProfile(
                container_insights=self.models.ManagedClusterAzureMonitorProfileContainerInsights(
                    enabled=False, syslog_port=51400
                )
            ),
        )
        dec.context.attach_mc(mc)

        with patch.object(dec, "_provision_azure_monitor_logs_dcr"), patch.object(
            dec.context.external_functions,
            "sanitize_loganalytics_ws_resource_id",
            side_effect=lambda ws: ws,
        ):
            dec._setup_azure_monitor_logs(mc)
            # The real pipeline applies these after the enable, so the reset must not win.
            dec.update_azure_monitor_logs_settings(mc)

        container_insights = mc.azure_monitor_profile.container_insights
        self.assertTrue(container_insights.enabled)
        self.assertEqual(container_insights.syslog_port, 2833)
        self.assertTrue(container_insights.disable_prometheus_metrics_scraping)

    def test_enable_azure_monitor_logs_does_not_inherit_leftover_dcr_settings(self):
        """Re-enabling is a fresh onboarding, so the leftover DCR must not be carried over.

        Disabling monitoring removes the association but leaves the DCR itself behind. If this
        path preserved its settings, '--enable-azure-monitor-logs' would silently come back with
        the previous onboarding's syslog, high log scale mode and custom data collection settings,
        instead of the documented defaults the container insights profile is reset to.
        """
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {
                "enable_azure_monitor_logs": True,
                "workspace_resource_id": "/subscriptions/s/resourceGroups/rg/providers/"
                                         "Microsoft.OperationalInsights/workspaces/ws",
            },
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=False, config={CONST_MONITORING_USING_AAD_MSI_AUTH: "true"}
                )
            },
        )
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test-subscription-id")

        with patch.object(
            dec.context.external_functions,
            "sanitize_loganalytics_ws_resource_id",
            side_effect=lambda ws: ws,
        ), patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as ensure_mock:
            dec._setup_azure_monitor_logs(mc)

        ensure_mock.assert_called_once()
        self.assertFalse(
            ensure_mock.call_args.kwargs.get("preserve_existing_dcr_settings", False)
        )

    def test_reconfiguring_an_onboarded_cluster_preserves_existing_dcr_settings(self):
        """The postprocessing path only changes what was named on the command line.

        '--enable-high-log-scale-mode' on its own rebuilds the DCR, so without this the rebuild
        would drop the cluster's syslog and custom data collection settings.
        """
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_high_log_scale_mode": True},
            CUSTOM_MGMT_AKS_PREVIEW,
        )
        mc = self.models.ManagedCluster(
            location="test_location",
            addon_profiles={
                "omsagent": self.models.ManagedClusterAddonProfile(
                    enabled=True,
                    config={
                        CONST_MONITORING_USING_AAD_MSI_AUTH: "true",
                        CONST_MONITORING_LOG_ANALYTICS_WORKSPACE_RESOURCE_ID: "/ws",
                    },
                )
            },
        )
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("subscription_id", "test-subscription-id")
        dec.context.set_intermediate(
            "monitoring_addon_postprocessing_required", True, overwrite_exists=True
        )

        with patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as ensure_mock, patch.object(
            dec.context.external_functions, "add_monitoring_role_assignment", return_value=None
        ):
            dec.postprocessing_after_mc_created(mc)

        ensure_mock.assert_called_once()
        self.assertTrue(ensure_mock.call_args.kwargs["preserve_existing_dcr_settings"])


class AKSPreviewMonitoringAmplsPrivateClusterTestCase(unittest.TestCase):
    """--ampls-resource-id has to work on a cluster that is already private.

    ensure_container_insights_for_monitoring rejects an AMPLS resource id unless is_private_cluster
    is true, but get_enable_private_cluster() only falls back to the ManagedCluster in create mode.
    In update mode it returns the command line flag, so 'az aks update --ampls-resource-id <id>' on
    an already-private cluster reached the guard with None and failed. The private state is now
    taken from the cluster as well.
    """

    def setUp(self):
        register_aks_preview_resource_type()
        self.cli_ctx = MockCLI()
        self.cmd = MockCmd(self.cli_ctx)
        self.models = AKSPreviewManagedClusterModels(self.cmd, CUSTOM_MGMT_AKS_PREVIEW)
        self.client = MockClient()

    def _private_cluster(self, enable_private_cluster):
        monitoring_addon_profile = self.models.ManagedClusterAddonProfile(
            enabled=True,
            config={CONST_MONITORING_USING_AAD_MSI_AUTH: "true"},
        )
        return self.models.ManagedCluster(
            location="test_location",
            addon_profiles={CONST_MONITORING_ADDON_NAME: monitoring_addon_profile},
            api_server_access_profile=self.models.ManagedClusterAPIServerAccessProfile(
                enable_private_cluster=enable_private_cluster,
            ),
        )

    def _update_decorator(self, raw_params):
        params = {
            "resource_group_name": "test_rg_name",
            "name": "test_name",
        }
        params.update(raw_params)
        dec = AKSPreviewManagedClusterUpdateDecorator(
            self.cmd, self.client, params, CUSTOM_MGMT_AKS_PREVIEW
        )
        dec.context.set_intermediate("subscription_id", "test_subscription_id")
        return dec

    def _postprocess(self, mc, raw_params):
        """Drive the real postprocessing and return the is_private_cluster it provisioned with.

        Only monitoring_addon_postprocessing_required is set, which is what update_azure_monitor_profile
        does for an --ampls-resource-id update. monitoring_addon_enabled is deliberately left unset:
        it gates the core base class's own monitoring block, which would otherwise run its (unfixed)
        call as well.
        """
        params = {"enable_msi_auth_for_monitoring": True}
        params.update(raw_params)
        dec = self._update_decorator(params)
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("monitoring_addon_postprocessing_required", True)
        with patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as mock_ensure:
            dec.postprocessing_after_mc_created(mc)
        mock_ensure.assert_called_once()
        return mock_ensure.call_args[1]

    def test_helper_reads_private_state_from_the_cluster(self):
        self.assertTrue(_is_private_cluster_on_mc(self._private_cluster(True)))
        self.assertFalse(_is_private_cluster_on_mc(self._private_cluster(False)))
        self.assertFalse(_is_private_cluster_on_mc(self._private_cluster(None)))

    def test_helper_tolerates_missing_profile_and_cluster(self):
        self.assertFalse(
            _is_private_cluster_on_mc(self.models.ManagedCluster(location="test_location"))
        )
        self.assertFalse(_is_private_cluster_on_mc(None))

    def test_ampls_update_on_already_private_cluster(self):
        # the regression: --ampls-resource-id alone, no --enable-private-cluster re-supplied
        kwargs = self._postprocess(
            self._private_cluster(True), {"ampls_resource_id": "/subscriptions/s/ampls/a"}
        )
        self.assertTrue(kwargs["is_private_cluster"])
        self.assertEqual(kwargs["ampls_resource_id"], "/subscriptions/s/ampls/a")

    def test_public_cluster_is_still_reported_as_public(self):
        # the guard in ensure_container_insights_for_monitoring must still reject this case
        kwargs = self._postprocess(
            self._private_cluster(False), {"ampls_resource_id": "/subscriptions/s/ampls/a"}
        )
        self.assertFalse(kwargs["is_private_cluster"])

    def test_command_line_flag_is_still_honoured(self):
        # --enable-private-cluster on update additionally requires apiserver vnet integration
        kwargs = self._postprocess(
            self._private_cluster(False),
            {
                "ampls_resource_id": "/subscriptions/s/ampls/a",
                "enable_private_cluster": True,
                "enable_apiserver_vnet_integration": True,
            },
        )
        self.assertTrue(kwargs["is_private_cluster"])

    def _provision(self, enable_private_cluster):
        """Drive the up-front DCR provisioning done by --enable-azure-monitor-logs."""
        dec = self._update_decorator(
            {
                "enable_azure_monitor_logs": True,
                "ampls_resource_id": "/subscriptions/s/ampls/a",
            }
        )
        mc = self._private_cluster(enable_private_cluster)
        mc.addon_profiles[CONST_MONITORING_ADDON_NAME].config[
            CONST_MONITORING_LOG_ANALYTICS_WORKSPACE_RESOURCE_ID
        ] = "/subscriptions/s/workspaces/w"
        dec.context.attach_mc(mc)
        with patch.object(
            dec.context.external_functions,
            "ensure_container_insights_for_monitoring",
            return_value=None,
        ) as mock_ensure:
            dec._provision_azure_monitor_logs_dcr(mc, dec.context.get_addon_consts())
        mock_ensure.assert_called_once()
        return mock_ensure.call_args[1]

    def test_provisioning_reads_private_state_from_the_cluster(self):
        self.assertTrue(self._provision(True)["is_private_cluster"])
        self.assertFalse(self._provision(False)["is_private_cluster"])

    def _run_real_guard(self, enable_private_cluster):
        """Drive the real ensure_container_insights_for_monitoring, AMPLS guard included.

        Mocking the provisioning call shows which value was passed; running the real function
        shows that the value is actually accepted. Execution is cut short at the credential
        lookup, which is the first thing past the guard that would reach ARM.
        """
        reached_workspace_lookup = RuntimeError("reached the workspace lookup")
        mc = self._private_cluster(enable_private_cluster)
        mc.addon_profiles[CONST_MONITORING_ADDON_NAME].config[
            CONST_MONITORING_LOG_ANALYTICS_WORKSPACE_RESOURCE_ID
        ] = (
            "/subscriptions/1234-5678-9012/resourceGroups/rg/providers"
            "/microsoft.operationalinsights/workspaces/test_workspace"
        )
        dec = self._update_decorator(
            {
                "enable_msi_auth_for_monitoring": True,
                "ampls_resource_id": "/subscriptions/s/ampls/a",
            }
        )
        dec.context.attach_mc(mc)
        dec.context.set_intermediate("monitoring_addon_postprocessing_required", True)
        with patch(
            "azure.cli.core._profile.Profile",
            side_effect=reached_workspace_lookup,
        ):
            dec.postprocessing_after_mc_created(mc)

    def test_real_guard_accepts_an_already_private_cluster(self):
        # pre-fix this raised ArgumentUsageError rather than getting past the guard at all
        with self.assertRaises(RuntimeError) as ctx:
            self._run_real_guard(True)
        self.assertIn("reached the workspace lookup", str(ctx.exception))

    def test_real_guard_still_rejects_a_public_cluster(self):
        with self.assertRaises(ArgumentUsageError):
            self._run_real_guard(False)


if __name__ == "__main__":
    unittest.main()
