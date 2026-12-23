# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import unittest
from unittest.mock import Mock, patch

from azext_aks_preview.__init__ import register_aks_preview_resource_type
from azext_aks_preview._client_factory import CUSTOM_MGMT_AKS_PREVIEW
from azext_aks_preview._consts import CONST_WORKLOAD_RUNTIME_OCI_CONTAINER, CONST_WORKLOAD_RUNTIME_KATA_VM_ISOLATION, CONST_WORKLOAD_RUNTIME_OLD_KATA_VM_ISOLATION, CONST_SSH_ACCESS_LOCALUSER, CONST_VIRTUAL_MACHINES
from azext_aks_preview.agentpool_decorator import (
    AKSPreviewAgentPoolAddDecorator,
    AKSPreviewAgentPoolContext,
    AKSPreviewAgentPoolModels,
    AKSPreviewAgentPoolUpdateDecorator,
)
from azext_aks_preview.tests.latest.utils import get_test_data_file_path
from azure.cli.command_modules.acs._consts import (
    CONST_DEFAULT_NODE_OS_TYPE,
    CONST_DEFAULT_NODE_VM_SIZE,
    CONST_NODEPOOL_MODE_SYSTEM,
    CONST_NODEPOOL_MODE_USER,
    CONST_SCALE_DOWN_MODE_DELETE,
    CONST_VIRTUAL_MACHINE_SCALE_SETS,
    AgentPoolDecoratorMode,
    DecoratorMode,
    CONST_DEFAULT_WINDOWS_NODE_VM_SIZE,
    CONST_DEFAULT_NODE_VM_SIZE,
)
from azext_aks_preview._consts import (
    CONST_DEFAULT_WINDOWS_NODE_VM_SIZE,
    CONST_DEFAULT_VMS_VM_SIZE,
    CONST_DEFAULT_WINDOWS_VMS_VM_SIZE,
    CONST_GPU_DRIVER_INSTALL,
    CONST_MANAGED_CLUSTER_SKU_NAME_BASE,
    CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC,
    CONST_GPU_DRIVER_NONE,
    CONST_GPU_MANAGEMENT_MODE_MANAGED,
    CONST_MANAGED_GPU_DRIVER_MODE_DEVICE_PLUGIN,
    CONST_FLEX_NODES,
    CONST_NODEPOOL_MODE_MANAGEDSYSTEM,
    CONST_NODEPOOL_MODE_MACHINES,
    CONST_OS_SKU_WINDOWS2025,
)
from azure.cli.command_modules.acs.agentpool_decorator import AKSAgentPoolParamDict
from azure.cli.command_modules.acs.tests.latest.mocks import (
    MockCLI,
    MockClient,
    MockCmd,
)
from azure.cli.core.azclierror import (
    ArgumentUsageError,
    CLIInternalError,
    InvalidArgumentValueError,
    MutuallyExclusiveArgumentError,
)
from deepdiff import DeepDiff


class AKSPreviewAgentPoolContextCommonTestCase(unittest.TestCase):
    def _remove_defaults_in_agentpool(self, agentpool):
        self.defaults_in_agentpool = {}
        for attr_name, attr_value in vars(agentpool).items():
            if (
                not attr_name.startswith("_")
                and attr_name != "name"
                and attr_value is not None
            ):
                self.defaults_in_agentpool[attr_name] = attr_value
                setattr(agentpool, attr_name, None)
        return agentpool

    def _restore_defaults_in_agentpool(self, agentpool):
        for key, value in self.defaults_in_agentpool.items():
            if getattr(agentpool, key, None) is None:
                setattr(agentpool, key, value)
        return agentpool

    def create_initialized_agentpool_instance(
        self,
        nodepool_name="nodepool1",
        remove_defaults=True,
        restore_defaults=True,
        **kwargs
    ):
        """Helper function to create a properly initialized agentpool instance.

        :return: the AgentPool object
        """
        if self.agentpool_decorator_mode == AgentPoolDecoratorMode.MANAGED_CLUSTER:
            agentpool = self.models.UnifiedAgentPoolModel(name=nodepool_name)
        else:
            agentpool = self.models.UnifiedAgentPoolModel()
            agentpool.name = nodepool_name

        # remove defaults
        if remove_defaults:
            self._remove_defaults_in_agentpool(agentpool)

        # set properties
        for key, value in kwargs.items():
            setattr(agentpool, key, value)

        # resote defaults
        if restore_defaults:
            self._restore_defaults_in_agentpool(agentpool)
        return agentpool

    def common_get_zones(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"zone": None, "node_zones": "test_node_zones"}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_zones(), None)
        agentpool_1 = self.create_initialized_agentpool_instance(
            availability_zones=["test_mc_zones1", "test_mc_zones2"]
        )
        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(ctx_1.get_zones(), ["test_mc_zones1", "test_mc_zones2"])

        # custom value
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict(
                {"zones": "test_zones", "node_zones": "test_node_zones"}
            ),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_2.get_zones(), "test_zones")

    def common_get_crg_id(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"crg_id": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_crg_id(), None)
        agentpool_1 = self.create_initialized_agentpool_instance(
            capacity_reservation_group_id="test_capacity_reservation_group_id"
        )
        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(ctx_1.get_crg_id(), "test_capacity_reservation_group_id")

    def common_get_message_of_the_day(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"message_of_the_day": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_message_of_the_day(), None)
        agentpool_1 = self.create_initialized_agentpool_instance(
            message_of_the_day="test_message_of_the_day"
        )
        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(ctx_1.get_message_of_the_day(), "test_message_of_the_day")

        # custom
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict(
                {"message_of_the_day": get_test_data_file_path("motd.txt")}
            ),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(
            ctx_2.get_message_of_the_day(),
            "VU5BVVRIT1JJWkVEIEFDQ0VTUyBUTyBUSElTIERFVklDRSBJUyBQUk9ISUJJVEVECgpZb3UgbXVzdCBoYXZlIGV4cGxpY2l0LCBhdXRob3JpemVkIHBlcm1pc3Npb24gdG8gYWNjZXNzIG9yIGNvbmZpZ3VyZSB0aGlzIGRldmljZS4gVW5hdXRob3JpemVkIGF0dGVtcHRzIGFuZCBhY3Rpb25zIHRvIGFjY2VzcyBvciB1c2UgdGhpcyBzeXN0ZW0gbWF5IHJlc3VsdCBpbiBjaXZpbCBhbmQvb3IgY3JpbWluYWwgcGVuYWx0aWVzLiBBbGwgYWN0aXZpdGllcyBwZXJmb3JtZWQgb24gdGhpcyBkZXZpY2UgYXJlIGxvZ2dlZCBhbmQgbW9uaXRvcmVkLgo=",
        )

        # custom
        ctx_3 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"message_of_the_day": "fake-path"}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        with self.assertRaises(InvalidArgumentValueError):
            ctx_3.get_message_of_the_day()

    def common_get_gpu_instance_profile(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"gpu_instance_profile": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_gpu_instance_profile(), None)
        agentpool_1 = self.create_initialized_agentpool_instance(
            gpu_instance_profile="test_gpu_instance_profile"
        )
        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(ctx_1.get_gpu_instance_profile(), "test_gpu_instance_profile")

    def common_get_workload_runtime(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"workload_runtime": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(
            ctx_1.get_workload_runtime(), CONST_WORKLOAD_RUNTIME_OCI_CONTAINER
        )
        agentpool_1 = self.create_initialized_agentpool_instance(
            workload_runtime="test_workload_runtime"
        )
        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(ctx_1.get_workload_runtime(), "test_workload_runtime")

    def common_get_enable_artifact_streaming(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"enable_artifact_streaming": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_enable_artifact_streaming(), None)
        agentpool_1 = self.create_initialized_agentpool_instance(
            artifact_streaming_profile=self.models.AgentPoolArtifactStreamingProfile(
                enabled=True
            )
        )
        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(ctx_1.get_enable_artifact_streaming(), True)

        # default
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"enable_artifact_streaming": None}),
            self.models,
            DecoratorMode.UPDATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_2.get_enable_artifact_streaming(), None)

    def common_get_enable_managed_dranet(self):
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"enable_managed_dranet": False}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_enable_managed_dranet(), False)

        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"enable_managed_dranet": True}),
            self.models,
            DecoratorMode.UPDATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_2.get_enable_managed_dranet(), True)
        agentpool_2 = self.create_initialized_agentpool_instance(
            artifact_streaming_profile=self.models.AgentPoolArtifactStreamingProfile(
                enabled=True
            )
        )
        ctx_2.attach_agentpool(agentpool_2)
        self.assertEqual(ctx_2.get_enable_artifact_streaming(), None)

    def common_get_enable_os_disk_full_caching(self):
        # default: store_true flag not provided -> raw is False
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"enable_os_disk_full_caching": False}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_enable_os_disk_full_caching(), False)
        # CREATE: value on attached agentpool overrides default False
        agentpool_1 = self.create_initialized_agentpool_instance(
            enable_os_disk_full_caching=True
        )
        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(ctx_1.get_enable_os_disk_full_caching(), True)

        # explicit True from raw param, no attached agentpool
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"enable_os_disk_full_caching": True}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_2.get_enable_os_disk_full_caching(), True)

        # priority: raw True is overridden by attached agentpool False in CREATE mode
        ctx_3 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"enable_os_disk_full_caching": True}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        agentpool_3 = self.create_initialized_agentpool_instance(
            enable_os_disk_full_caching=False
        )
        ctx_3.attach_agentpool(agentpool_3)
        self.assertEqual(ctx_3.get_enable_os_disk_full_caching(), False)

        # UPDATE mode gate: attached agentpool MUST NOT override raw_param
        ctx_4 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"enable_os_disk_full_caching": False}),
            self.models,
            DecoratorMode.UPDATE,
            self.agentpool_decorator_mode,
        )
        agentpool_4 = self.create_initialized_agentpool_instance(
            enable_os_disk_full_caching=True
        )
        ctx_4.attach_agentpool(agentpool_4)
        self.assertEqual(ctx_4.get_enable_os_disk_full_caching(), False)

    def common_get_disable_artifact_streaming(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"disable_artifact_streaming": True}),
            self.models,
            DecoratorMode.UPDATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_disable_artifact_streaming(), True)
        agentpool_1 = self.create_initialized_agentpool_instance(
            artifact_streaming_profile=self.models.AgentPoolArtifactStreamingProfile(
                enabled=True
            )
        )
        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(ctx_1.get_disable_artifact_streaming(), True)

    def common_get_enable_managed_gpu(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"enable_managed_gpu": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_enable_managed_gpu(), None)
        agentpool_1 = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                nvidia=self.models.NvidiaGPUProfile(
                    management_mode=CONST_GPU_MANAGEMENT_MODE_MANAGED
                )
            )
        )
        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(ctx_1.get_enable_managed_gpu(), True)

        # default
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"enable_managed_gpu": None}),
            self.models,
            DecoratorMode.UPDATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_2.get_enable_managed_gpu(), None)
        agentpool_2 = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                nvidia=self.models.NvidiaGPUProfile(
                    management_mode=CONST_GPU_MANAGEMENT_MODE_MANAGED
                )
            )
        )
        ctx_2.attach_agentpool(agentpool_2)
        self.assertEqual(ctx_2.get_enable_managed_gpu(), None)

    def common_get_pod_ip_allocation_mode(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"pod_ip_allocation_mode": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_pod_ip_allocation_mode(), None)
        agentpool_1 = self.create_initialized_agentpool_instance(
            pod_ip_allocation_mode="StaticBlock"
        )
        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(ctx_1.get_pod_ip_allocation_mode(), None)

        # default to raw even if agentpool has different value
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"pod_ip_allocation_mode": "DynamicIndividual"}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_2.get_pod_ip_allocation_mode(), "DynamicIndividual")
        agentpool_2 = self.create_initialized_agentpool_instance(
            pod_ip_allocation_mode="StaticBlock"
        )
        ctx_2.attach_agentpool(agentpool_2)
        self.assertEqual(ctx_2.get_pod_ip_allocation_mode(), "StaticBlock")

    def common_get_node_public_ip_prefix_ids(self):
        # default - None
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"node_public_ip_prefix_ids": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_node_public_ip_prefix_ids(), None)

        # comma-separated string
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({
                "node_public_ip_prefix_ids": "/subscriptions/sub1/resourceGroups/rg1/providers/Microsoft.Network/publicIPPrefixes/ipv4-prefix,"
                "/subscriptions/sub1/resourceGroups/rg1/providers/Microsoft.Network/publicIPPrefixes/ipv6-prefix"
            }),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(
            ctx_2.get_node_public_ip_prefix_ids(),
            [
                "/subscriptions/sub1/resourceGroups/rg1/providers/Microsoft.Network/publicIPPrefixes/ipv4-prefix",
                "/subscriptions/sub1/resourceGroups/rg1/providers/Microsoft.Network/publicIPPrefixes/ipv6-prefix",
            ],
        )

        # empty string should raise error
        ctx_3 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"node_public_ip_prefix_ids": ""}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        with self.assertRaises(InvalidArgumentValueError):
            ctx_3.get_node_public_ip_prefix_ids()

    def common_get_skip_gpu_driver_install(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"skip_gpu_driver_install": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_skip_gpu_driver_install(), None)
        agentpool_1 = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                driver=CONST_GPU_DRIVER_NONE
            )
        )
        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(ctx_1.get_skip_gpu_driver_install(), True)

        # default
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"skip_gpu_driver_install": None}),
            self.models,
            DecoratorMode.UPDATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_2.get_skip_gpu_driver_install(), None)
        agentpool_2 = self.create_initialized_agentpool_instance(
            artifact_streaming_profile=self.models.GPUProfile(
                driver=CONST_GPU_DRIVER_INSTALL
            )
        )
        ctx_2.attach_agentpool(agentpool_2)
        self.assertEqual(ctx_2.get_skip_gpu_driver_install(), None)

    def common_get_gpu_driver(self):
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"gpu_driver": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_gpu_driver(), None)
        agentpool = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                driver=CONST_GPU_DRIVER_INSTALL
            )
        )
        ctx_1.attach_agentpool(agentpool)
        self.assertEqual(ctx_1.get_gpu_driver(), CONST_GPU_DRIVER_INSTALL)

        managed_gpu_options = (
            {"enable_managed_gpu": True},
            {"gpu_mig_strategy": "Single"},
            {"gpu_mig_strategy": "Mixed"},
            {"gpu_mig_profiles": ["MIG3g"]},
            {
                "enable_managed_gpu": True,
                "gpu_mig_strategy": "Mixed",
                "gpu_mig_profiles": ["MIG1g", "MIG2g", "MIG2g", "MIG2g"],
            },
        )
        for mode in (DecoratorMode.CREATE, DecoratorMode.UPDATE):
            for options in managed_gpu_options:
                for driver in ("None", "none", "NONE"):
                    with self.subTest(mode=mode, options=options, driver=driver):
                        ctx = AKSPreviewAgentPoolContext(
                            self.cmd,
                            AKSAgentPoolParamDict({"gpu_driver": driver, **options}),
                            self.models,
                            mode,
                            self.agentpool_decorator_mode,
                        )
                        # Earlier decorators may already have selected Install.
                        ctx.attach_agentpool(agentpool)
                        with self.assertRaisesRegex(
                            MutuallyExclusiveArgumentError,
                            "Managed GPU and MIG require AKS driver installation",
                        ):
                            ctx.get_gpu_driver()

                for driver in (None, CONST_GPU_DRIVER_INSTALL):
                    with self.subTest(mode=mode, options=options, driver=driver):
                        ctx = AKSPreviewAgentPoolContext(
                            self.cmd,
                            AKSAgentPoolParamDict({"gpu_driver": driver, **options}),
                            self.models,
                            mode,
                            self.agentpool_decorator_mode,
                        )
                        self.assertEqual(ctx.get_gpu_driver(), driver)

            for options in ({}, {"enable_managed_gpu": False}):
                with self.subTest(mode=mode, options=options):
                    ctx = AKSPreviewAgentPoolContext(
                        self.cmd,
                        AKSAgentPoolParamDict({"gpu_driver": CONST_GPU_DRIVER_NONE, **options}),
                        self.models,
                        mode,
                        self.agentpool_decorator_mode,
                    )
                    self.assertEqual(ctx.get_gpu_driver(), CONST_GPU_DRIVER_NONE)

    def common_get_driver_type(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"driver_type": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_driver_type(), None)
        agentpool_1 = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                driver_type="CUDA"
            )
        )

        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(ctx_1.get_driver_type(), "CUDA")

        # default
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"driver_type": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_2.get_driver_type(), None)
        agentpool_2 = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                driver_type="GRID"
            )
        )
        ctx_2.attach_agentpool(agentpool_2)
        self.assertEqual(ctx_2.get_driver_type(), "GRID")

        # custom
        ctx_0 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"driver_type": "CUDA"}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_0.get_driver_type(), "CUDA")
        agentpool_0 = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                driver_type=None
            )
        )

        ctx_0.attach_agentpool(agentpool_0)
        self.assertEqual(ctx_0.get_driver_type(), "CUDA")

    def common_get_gpu_mig_strategy(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"gpu_mig_strategy": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_gpu_mig_strategy(), None)
        agentpool_1 = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                nvidia=self.models.NvidiaGPUProfile(
                    mig_strategy="Single"
                )
            )
        )

        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(ctx_1.get_gpu_mig_strategy(), "Single")

        # default
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"gpu_mig_strategy": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_2.get_gpu_mig_strategy(), None)
        agentpool_2 = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                nvidia=self.models.NvidiaGPUProfile(
                    mig_strategy="Mixed"
                )
            )
        )
        ctx_2.attach_agentpool(agentpool_2)
        self.assertEqual(ctx_2.get_gpu_mig_strategy(), "Mixed")

        # custom
        ctx_0 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"gpu_mig_strategy": "Single"}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_0.get_gpu_mig_strategy(), "Single")
        agentpool_0 = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                nvidia=self.models.NvidiaGPUProfile(
                    mig_strategy=None
                )
            )
        )

        ctx_0.attach_agentpool(agentpool_0)
        self.assertEqual(ctx_0.get_gpu_mig_strategy(), "Single")

    def common_get_gpu_mig_profiles(self):
        profiles = ["MIG1g", "MIG2g", "MIG2g", "MIG2g"]
        ctx = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"gpu_mig_profiles": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertIsNone(ctx.get_gpu_mig_profiles())

        agentpool = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                nvidia=self.models.NvidiaGPUProfile(mig_profiles=profiles)
            )
        )
        ctx.attach_agentpool(agentpool)
        self.assertEqual(ctx.get_gpu_mig_profiles(), profiles)

        requested_profiles = ["MIG7g", "MIG1g"]
        ctx = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"gpu_mig_profiles": requested_profiles}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx.get_gpu_mig_profiles(), requested_profiles)

    def common_get_os_sku(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"os_sku": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_os_sku(), None)
        agentpool = self.create_initialized_agentpool_instance(os_sku="test_os_sku")
        ctx_1.attach_agentpool(agentpool)
        self.assertEqual(ctx_1.get_os_sku(), "test_os_sku")

        # custom value
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"os_sku": None, "snapshot_id": "test_snapshot_id"}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        mock_snapshot = Mock(os_sku="test_os_sku")
        with patch(
            "azext_aks_preview.agentpool_decorator.get_nodepool_snapshot_by_snapshot_id",
            return_value=mock_snapshot,
        ):
            self.assertEqual(ctx_2.get_os_sku(), "test_os_sku")

        # custom value
        ctx_3 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict(
                {
                    "os_sku": "custom_os_sku",
                    "snapshot_id": "test_snapshot_id",
                }
            ),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        mock_snapshot = Mock(os_sku="test_os_sku")
        with patch(
            "azext_aks_preview.agentpool_decorator.get_nodepool_snapshot_by_snapshot_id",
            return_value=mock_snapshot,
        ):
            self.assertEqual(ctx_3.get_os_sku(), "custom_os_sku")

        # custom value
        ctx_4 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict(
                {
                    "os_sku": "custom_os_sku",
                }
            ),
            self.models,
            DecoratorMode.UPDATE,
            self.agentpool_decorator_mode,
        )
        agentpool_4 = self.create_initialized_agentpool_instance(os_sku="test_os_sku")
        ctx_4.attach_agentpool(agentpool_4)
        self.assertEqual(ctx_4.get_os_sku(), "custom_os_sku")

        # custom value
        ctx_5 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"os_sku": None}),
            self.models,
            DecoratorMode.UPDATE,
            self.agentpool_decorator_mode,
        )
        agentpool_5 = self.create_initialized_agentpool_instance(os_sku="test_os_sku")
        ctx_5.attach_agentpool(agentpool_5)
        self.assertEqual(ctx_5.get_os_sku(), None)

    def common_get_enable_fips_image_windows2025_required(self):
        # Windows2025 requires FIPS-enabled OS image, so it is always enabled on create
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"os_sku": CONST_OS_SKU_WINDOWS2025}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_enable_fips_image(), True)

        # other os_sku values are not forced to enable FIPS
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"os_sku": "Windows2022"}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_2.get_enable_fips_image(), False)

        # explicit --enable-fips-image is respected regardless of os_sku
        ctx_3 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"os_sku": "Ubuntu", "enable_fips_image": True}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_3.get_enable_fips_image(), True)

        # --disable-fips-image cannot be used with Windows2025, since FIPS is required
        ctx_4 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict(
                {
                    "os_sku": CONST_OS_SKU_WINDOWS2025,
                    "disable_fips_image": True,
                }
            ),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        with self.assertRaises(ArgumentUsageError):
            ctx_4.get_enable_fips_image()

        # the Windows2025 requirement only applies in create mode
        ctx_5 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"os_sku": CONST_OS_SKU_WINDOWS2025}),
            self.models,
            DecoratorMode.UPDATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_5.get_enable_fips_image(), False)

    def common_get_enable_secure_boot(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"enable_secure_boot": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_enable_secure_boot(), None)
        agentpool_1 = self.create_initialized_agentpool_instance(
            security_profile=self.models.AgentPoolSecurityProfile(
                enable_secure_boot=True
            )
        )
        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(ctx_1.get_enable_secure_boot(), True)

        # default
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"enable_secure_boot": None}),
            self.models,
            DecoratorMode.UPDATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_2.get_enable_secure_boot(), None)
        agentpool_2 = self.create_initialized_agentpool_instance(
            security_profile=self.models.AgentPoolSecurityProfile(
                enable_secure_boot=True
            )
        )
        ctx_2.attach_agentpool(agentpool_2)
        self.assertEqual(ctx_2.get_enable_secure_boot(), None)

    def common_get_disable_secure_boot(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"disable_secure_boot": True}),
            self.models,
            DecoratorMode.UPDATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_disable_secure_boot(), True)
        agentpool_1 = self.create_initialized_agentpool_instance(
            security_profile=self.models.AgentPoolSecurityProfile(
                enable_secure_boot=True
            )
        )
        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(ctx_1.get_disable_secure_boot(), True)

    def common_get_enable_vtpm(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"enable_vtpm": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_enable_vtpm(), None)
        agentpool_1 = self.create_initialized_agentpool_instance(
            security_profile=self.models.AgentPoolSecurityProfile(
                enable_vtpm=True
            )
        )
        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(ctx_1.get_enable_vtpm(), True)

        # default
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"enable_vtpm": None}),
            self.models,
            DecoratorMode.UPDATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_2.get_enable_vtpm(), None)
        agentpool_2 = self.create_initialized_agentpool_instance(
            security_profile=self.models.AgentPoolSecurityProfile(
                enable_vtpm=True
            )
        )
        ctx_2.attach_agentpool(agentpool_2)
        self.assertEqual(ctx_2.get_enable_vtpm(), None)

    def common_get_disable_vtpm(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"disable_vtpm": True}),
            self.models,
            DecoratorMode.UPDATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_disable_vtpm(), True)
        agentpool_1 = self.create_initialized_agentpool_instance(
            security_profile=self.models.AgentPoolSecurityProfile(
                enable_vtpm=True
            )
        )
        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(ctx_1.get_disable_vtpm(), True)

    def common_get_enable_fips_image(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"enable_fips_image": False}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_enable_fips_image(), False)
        agentpool = self.create_initialized_agentpool_instance(enable_fips=True)
        ctx_1.attach_agentpool(agentpool)
        self.assertEqual(ctx_1.get_enable_fips_image(), True)

        # default
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"enable_fips_image": False}),
            self.models,
            DecoratorMode.UPDATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_2.get_enable_fips_image(), False)
        agentpool_2 = self.create_initialized_agentpool_instance(enable_fips=True)
        ctx_2.attach_agentpool(agentpool_2)
        # Update takes directly from flag value not from agentpool property
        self.assertEqual(ctx_2.get_enable_fips_image(), False)

    def common_get_disable_fips_image(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"disable_fips_image": True}),
            self.models,
            DecoratorMode.UPDATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_disable_fips_image(), True)
        agentpool_1 = self.create_initialized_agentpool_instance(enable_fips=True)
        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(ctx_1.get_disable_fips_image(), True)

    def common_get_enable_kata_image(self):
        # testing new kata naming convention
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({
                "workload_runtime": CONST_WORKLOAD_RUNTIME_KATA_VM_ISOLATION,
            }),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        agentpool_1 = self.create_initialized_agentpool_instance(workload_runtime=CONST_WORKLOAD_RUNTIME_KATA_VM_ISOLATION)
        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(ctx_1.get_workload_runtime(), CONST_WORKLOAD_RUNTIME_KATA_VM_ISOLATION)

        # tesing old kata naming convention
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({
                "workload_runtime": CONST_WORKLOAD_RUNTIME_OLD_KATA_VM_ISOLATION,
            }),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        agentpool_2 = self.create_initialized_agentpool_instance(workload_runtime=CONST_WORKLOAD_RUNTIME_OLD_KATA_VM_ISOLATION)
        ctx_2.attach_agentpool(agentpool_2)
        self.assertEqual(ctx_2.get_workload_runtime(), CONST_WORKLOAD_RUNTIME_OLD_KATA_VM_ISOLATION)

    def common_get_agentpool_windows_profile(self):
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({
                "os_type": "windows",
                "disable_windows_outbound_nat": True,
            }),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        # check all fields under windows_profile
        self.assertEqual(ctx_1.get_disable_windows_outbound_nat(), True)

        # check result when fields had been assigned values
        agentpool_1 = self.create_initialized_agentpool_instance(
            windows_profile=self.models.AgentPoolWindowsProfile(
                disable_outbound_nat=False
            )
        )
        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(
            ctx_1.get_disable_windows_outbound_nat(),
            False,
        )

    def common_get_node_vm_size(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"node_vm_size": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_node_vm_size(), CONST_DEFAULT_NODE_VM_SIZE)
        agentpool = self.create_initialized_agentpool_instance(vm_size="Standard_ABCD_v2")
        ctx_1.attach_agentpool(agentpool)
        self.assertEqual(ctx_1.get_node_vm_size(), "Standard_ABCD_v2")

        # custom value
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"node_vm_size": None, "snapshot_id": "test_snapshot_id"}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        mock_snapshot = Mock(vm_size="test_vm_size")
        with patch(
            "azure.cli.command_modules.acs.agentpool_decorator.get_snapshot_by_snapshot_id",
            return_value=mock_snapshot,
        ):
            self.assertEqual(ctx_2.get_node_vm_size(), "test_vm_size")

        # custom value
        ctx_3 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict(
                {
                    "node_vm_size": "custom_node_vm_size",
                    "snapshot_id": "test_snapshot_id",
                }
            ),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        mock_snapshot = Mock(vm_size="test_vm_size")
        with patch(
            "azure.cli.command_modules.acs.agentpool_decorator.get_snapshot_by_snapshot_id",
            return_value=mock_snapshot,
        ):
            self.assertEqual(ctx_3.get_node_vm_size(), "custom_node_vm_size")

        # custom value
        ctx_4 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict(
                {
                    "node_vm_size": None,
                    "os_type": "WINDOWS",
                }
            ),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        if self.agentpool_decorator_mode == AgentPoolDecoratorMode.MANAGED_CLUSTER:
            # fail on windows os type for ManagedCluster mode (aks create)
            with self.assertRaises(InvalidArgumentValueError):
                ctx_4.get_node_vm_size()
        else:
            self.assertEqual(ctx_4.get_node_vm_size(), CONST_DEFAULT_WINDOWS_NODE_VM_SIZE)

        # if --node-vm-size is not specified, but --sku automatic is explicitly specified
        ctx_5 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"sku": "automatic", "os_type": "Linux"}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_5.get_node_vm_size(), "")

    def common_get_gateway_prefix_size(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"gateway_prefix_size": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_gateway_prefix_size(), None)

        # custom value
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"gateway_prefix_size": 30}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_2.get_gateway_prefix_size(), 30)

    def common_get_vm_sizes(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"vm_sizes": None}),
            self.models,
            DecoratorMode.CREATE,
            AgentPoolDecoratorMode.STANDALONE, # windows node pool can't be system node pool
        )
        agentpool_1 = self.create_initialized_agentpool_instance(os_type="windows")
        ctx_1.attach_agentpool(agentpool_1)
        self.assertEqual(ctx_1.get_vm_sizes(), [CONST_DEFAULT_WINDOWS_VMS_VM_SIZE])

        # default
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"vm_sizes": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        agentpool_2 = self.create_initialized_agentpool_instance(os_type="linux")
        ctx_2.attach_agentpool(agentpool_2)
        self.assertEqual(ctx_2.get_vm_sizes(), [CONST_DEFAULT_VMS_VM_SIZE], DeepDiff(ctx_2.get_vm_sizes(), [CONST_DEFAULT_VMS_VM_SIZE]))

        # custom
        ctx_3 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"vm_sizes": "Standard_D4s_v3,Standard_D8s_v3"}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        agentpool_3 = self.create_initialized_agentpool_instance(os_type="linux")
        ctx_3.attach_agentpool(agentpool_3)
        self.assertEqual(ctx_3.get_vm_sizes(), ["Standard_D4s_v3", "Standard_D8s_v3"])

        # custom
        ctx_4 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"vm_sizes": None, "node_vm_size": "Standard_D4s_v3"}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        agentpool_4 = self.create_initialized_agentpool_instance(os_type="linux")
        ctx_4.attach_agentpool(agentpool_4)
        self.assertEqual(ctx_4.get_vm_sizes(), ["Standard_D4s_v3"])

    def common_get_vm_set_type(self):
        ctx = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict(
                {
                    "vm_set_type": "flexnodes",
                }
            ),
            self.models,
            DecoratorMode.UPDATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx.get_vm_set_type(), CONST_FLEX_NODES)

        with self.assertRaises(InvalidArgumentValueError):
            ctx = AKSPreviewAgentPoolContext(
                self.cmd,
                AKSAgentPoolParamDict({"vm_set_type": "FutureVMSetType"}),
                self.models,
                DecoratorMode.CREATE,
                self.agentpool_decorator_mode,
            )
            ctx.get_vm_set_type()

    def common_get_upgrade_strategy(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"upgrade_strategy": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_upgrade_strategy(), None)

        # custom value from raw params
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"upgrade_strategy": "RollingUpdate"}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_2.get_upgrade_strategy(), "RollingUpdate")

        # value from agentpool object in CREATE mode
        ctx_3 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"upgrade_strategy": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        agentpool_3 = self.create_initialized_agentpool_instance(upgrade_strategy="BlueGreen")
        ctx_3.attach_agentpool(agentpool_3)
        self.assertEqual(ctx_3.get_upgrade_strategy(), "BlueGreen")

    def common_get_drain_batch_size(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"drain_batch_size": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_drain_batch_size(), None)

        # custom value from raw params
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"drain_batch_size": "5"}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_2.get_drain_batch_size(), "5")

        # value from agentpool object in CREATE mode
        ctx_3 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"drain_batch_size": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        agentpool_3 = self.create_initialized_agentpool_instance()
        # Create a mock upgrade_settings_blue_green object
        upgrade_settings_bg = type('MockUpgradeSettingsBlueGreen', (), {})()
        upgrade_settings_bg.drain_batch_size = "3"
        agentpool_3.upgrade_settings_blue_green = upgrade_settings_bg
        ctx_3.attach_agentpool(agentpool_3)
        self.assertEqual(ctx_3.get_drain_batch_size(), "3")

    def common_get_drain_timeout_bg(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"drain_timeout_bg": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_drain_timeout_bg(), None)

        # custom value from raw params
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"drain_timeout_bg": 300}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_2.get_drain_timeout_bg(), 300)

        # value from agentpool object in CREATE mode
        ctx_3 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"drain_timeout_bg": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        agentpool_3 = self.create_initialized_agentpool_instance()
        # Create a mock upgrade_settings_blue_green object
        upgrade_settings_bg = type('MockUpgradeSettingsBlueGreen', (), {})()
        upgrade_settings_bg.drain_timeout_in_minutes = 120
        agentpool_3.upgrade_settings_blue_green = upgrade_settings_bg
        ctx_3.attach_agentpool(agentpool_3)
        self.assertEqual(ctx_3.get_drain_timeout_bg(), 120)

    def common_get_batch_soak_duration(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"batch_soak_duration": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_batch_soak_duration(), None)

        # custom value from raw params
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"batch_soak_duration": 180}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_2.get_batch_soak_duration(), 180)

        # value from agentpool object in CREATE mode
        ctx_3 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"batch_soak_duration": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        agentpool_3 = self.create_initialized_agentpool_instance()
        # Create a mock upgrade_settings_blue_green object
        upgrade_settings_bg = type('MockUpgradeSettingsBlueGreen', (), {})()
        upgrade_settings_bg.batch_soak_duration_in_minutes = 240
        agentpool_3.upgrade_settings_blue_green = upgrade_settings_bg
        ctx_3.attach_agentpool(agentpool_3)
        self.assertEqual(ctx_3.get_batch_soak_duration(), 240)

    def common_get_final_soak_duration(self):
        # default
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"final_soak_duration": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_final_soak_duration(), None)

        # custom value from raw params
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"final_soak_duration": 900}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_2.get_final_soak_duration(), 900)

        # value from agentpool object in CREATE mode
        ctx_3 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"final_soak_duration": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        agentpool_3 = self.create_initialized_agentpool_instance()
        # Create a mock upgrade_settings_blue_green object
        upgrade_settings_bg = type('MockUpgradeSettingsBlueGreen', (), {})()
        upgrade_settings_bg.final_soak_duration_in_minutes = 1200
        agentpool_3.upgrade_settings_blue_green = upgrade_settings_bg
        ctx_3.attach_agentpool(agentpool_3)
        self.assertEqual(ctx_3.get_final_soak_duration(), 1200)

    def common_get_secondary_network_interfaces(self):
        # default - None
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"secondary_network_interfaces": None}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertEqual(ctx_1.get_secondary_network_interfaces(), None)

        # inline JSON
        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({
                "secondary_network_interfaces": '[{"type":"Standard","vnetSubnetId":"/subscriptions/sub1/resourceGroups/rg1/providers/Microsoft.Network/virtualNetworks/vnet1/subnets/subnet1"}]'
            }),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        result = ctx_2.get_secondary_network_interfaces()
        self.assertIsNotNone(result)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].type, "Standard")
        self.assertEqual(result[0].vnet_subnet_id, "/subscriptions/sub1/resourceGroups/rg1/providers/Microsoft.Network/virtualNetworks/vnet1/subnets/subnet1")
        self.assertIsNone(result[0].public_ip_address_configuration)

        # invalid JSON - not a list
        ctx_3 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({
                "secondary_network_interfaces": '{"type":"Standard"}'
            }),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        with self.assertRaises(InvalidArgumentValueError):
            ctx_3.get_secondary_network_interfaces()

        # invalid JSON - array element is not a dict
        ctx_4 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({
                "secondary_network_interfaces": '[null]'
            }),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        with self.assertRaises(InvalidArgumentValueError):
            ctx_4.get_secondary_network_interfaces()

        # @file input
        import tempfile
        import json
        nics_data = [
            {"type": "Dynamic"},
            {
                "type": "Standard",
                "vnetSubnetId": "/subscriptions/sub1/resourceGroups/rg1/providers/Microsoft.Network/virtualNetworks/vnet1/subnets/subnet1",
                "publicIPAddressConfiguration": {
                    "publicIPAddressVersion": "IPv4",
                    "publicIPPrefixID": "/subscriptions/sub1/resourceGroups/rg1/providers/Microsoft.Network/publicIPPrefixes/prefix1",
                },
            },
        ]
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(nics_data, f)
            tmp_path = f.name
        try:
            ctx_5 = AKSPreviewAgentPoolContext(
                self.cmd,
                AKSAgentPoolParamDict({
                    "secondary_network_interfaces": f"@{tmp_path}"
                }),
                self.models,
                DecoratorMode.CREATE,
                self.agentpool_decorator_mode,
            )
            result = ctx_5.get_secondary_network_interfaces()
            self.assertEqual(len(result), 2)
            self.assertEqual(result[0].type, "Dynamic")
            self.assertIsNone(result[0].vnet_subnet_id)
            self.assertEqual(result[1].type, "Standard")
            self.assertEqual(result[1].vnet_subnet_id, "/subscriptions/sub1/resourceGroups/rg1/providers/Microsoft.Network/virtualNetworks/vnet1/subnets/subnet1")
            self.assertEqual(
                result[1].as_dict()["publicIPAddressConfiguration"],
                {
                    "publicIPAddressVersion": "IPv4",
                    "publicIPPrefixID": "/subscriptions/sub1/resourceGroups/rg1/providers/Microsoft.Network/publicIPPrefixes/prefix1",
                },
            )
        finally:
            import os
            os.unlink(tmp_path)

    def common_get_secondary_network_interfaces_with_public_ip_tags(self):
        import json

        ctx = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({
                "secondary_network_interfaces": json.dumps([{
                    "type": "Standard",
                    "vnetSubnetId": "/subscriptions/sub1/resourceGroups/rg1/providers/Microsoft.Network/virtualNetworks/vnet1/subnets/subnet1",
                    "enableAcceleratedNetworking": False,
                    "publicIPAddressConfiguration": {
                        "publicIPAddressVersion": "IPv4",
                        "ipTags": [{
                            "ipTagType": "RoutingPreference",
                            "tag": "Internet",
                        }],
                    },
                }]),
            }),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )

        self.assertEqual(
            ctx.get_secondary_network_interfaces()[0].as_dict(),
            {
                "type": "Standard",
                "vnetSubnetId": "/subscriptions/sub1/resourceGroups/rg1/providers/Microsoft.Network/virtualNetworks/vnet1/subnets/subnet1",
                "enableAcceleratedNetworking": False,
                "publicIPAddressConfiguration": {
                    "publicIPAddressVersion": "IPv4",
                    "ipTags": [{
                        "ipTagType": "RoutingPreference",
                        "tag": "Internet",
                    }],
                },
            },
        )

    def common_get_secondary_network_interfaces_allows_null_public_ip_fields(self):
        ctx = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({
                "secondary_network_interfaces": [{
                    "type": "Standard",
                    "publicIPAddressConfiguration": None,
                }, {
                    "type": "Standard",
                    "publicIPAddressConfiguration": {"ipTags": None},
                }, {
                    "type": "Standard",
                    "publicIPAddressConfiguration": {},
                }],
            }),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )

        result = ctx.get_secondary_network_interfaces()
        self.assertIsNone(result[0].public_ip_address_configuration)
        self.assertEqual(
            result[1].as_dict()["publicIPAddressConfiguration"],
            {"ipTags": None},
        )
        self.assertEqual(
            result[2].as_dict()["publicIPAddressConfiguration"],
            {},
        )

    def common_get_secondary_network_interfaces_rejects_malformed_public_ip_fields(self):
        malformed_values = [
            ({"publicIPAddressConfiguration": []}, "publicIPAddressConfiguration"),
            ({"publicIPAddressConfiguration": {"ipTags": {}}}, "ipTags"),
            ({"publicIPAddressConfiguration": {
                "ipTags": [{"ipTagType": "RoutingPreference", "tag": "Internet"}],
                "publicIPPrefixID": (
                    "/subscriptions/sub/resourceGroups/rg/providers/Microsoft.Network/publicIPPrefixes/prefix"
                ),
            }}, "ipTags and publicIPPrefixID.*index 0"),
            ({"publicIPAddressConfiguration": {"ipTags": ["Internet"]}}, "ipTags"),
        ]

        for nested_fields, expected_error_field in malformed_values:
            with self.subTest(nested_fields=nested_fields):
                ctx = AKSPreviewAgentPoolContext(
                    self.cmd,
                    AKSAgentPoolParamDict({
                        "secondary_network_interfaces": [{
                            "type": "Standard",
                            **nested_fields,
                        }],
                    }),
                    self.models,
                    DecoratorMode.CREATE,
                    self.agentpool_decorator_mode,
                )
                with self.assertRaisesRegex(
                    InvalidArgumentValueError,
                    expected_error_field,
                ):
                    ctx.get_secondary_network_interfaces()


class AKSPreviewAgentPoolContextStandaloneModeTestCase(
    AKSPreviewAgentPoolContextCommonTestCase
):
    def setUp(self):
        # manually register CUSTOM_MGMT_AKS_PREVIEW
        register_aks_preview_resource_type()
        self.cli_ctx = MockCLI()
        self.cmd = MockCmd(self.cli_ctx)
        self.resource_type = CUSTOM_MGMT_AKS_PREVIEW
        self.agentpool_decorator_mode = AgentPoolDecoratorMode.STANDALONE
        self.models = AKSPreviewAgentPoolModels(
            self.cmd, self.resource_type, self.agentpool_decorator_mode
        )

    def test_get_zones(self):
        self.common_get_zones()

    def test_get_crg_id(self):
        self.common_get_crg_id()

    def test_get_message_of_the_day(self):
        self.common_get_message_of_the_day()

    def test_get_gpu_instance_profile(self):
        self.common_get_gpu_instance_profile()

    def test_get_workload_runtime(self):
        self.common_get_workload_runtime()

    def test_get_enable_artifact_streaming(self):
        self.common_get_enable_artifact_streaming()

    def test_get_enable_managed_dranet(self):
        self.common_get_enable_managed_dranet()

    def test_get_upgrade_gate_enabled(self):
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"enable_upgrade_gate": False, "disable_upgrade_gate": False}),
            self.models,
            DecoratorMode.UPDATE,
            self.agentpool_decorator_mode,
        )
        self.assertIsNone(ctx_1.get_upgrade_gate_enabled())

        ctx_2 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"enable_upgrade_gate": True}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertTrue(ctx_2.get_upgrade_gate_enabled())

        ctx_3 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"disable_upgrade_gate": True}),
            self.models,
            DecoratorMode.UPDATE,
            self.agentpool_decorator_mode,
        )
        self.assertFalse(ctx_3.get_upgrade_gate_enabled())

        ctx_4 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"enable_upgrade_gate": True, "disable_upgrade_gate": True}),
            self.models,
            DecoratorMode.UPDATE,
            self.agentpool_decorator_mode,
        )
        with self.assertRaises(MutuallyExclusiveArgumentError):
            ctx_4.get_upgrade_gate_enabled()

    def test_get_enable_os_disk_full_caching(self):
        self.common_get_enable_os_disk_full_caching()

    def test_get_disable_artifact_streaming(self):
        self.common_get_disable_artifact_streaming()

    def test_get_enable_managed_gpu(self):
        self.common_get_enable_managed_gpu()

    def test_get_pod_ip_allocation_mode(self):
        self.common_get_pod_ip_allocation_mode()

    def test_get_node_public_ip_prefix_ids(self):
        self.common_get_node_public_ip_prefix_ids()

    def test_get_os_sku(self):
        self.common_get_os_sku()

    def test_get_enable_fips_image_windows2025_required(self):
        self.common_get_enable_fips_image_windows2025_required()

    def test_get_skip_gpu_driver_install(self):
        self.common_get_skip_gpu_driver_install()

    def test_get_gpu_driver(self):
        self.common_get_gpu_driver()

    def test_get_driver_type(self):
        self.common_get_driver_type()

    def test_get_gpu_mig_strategy(self):
        self.common_get_gpu_mig_strategy()

    def test_get_gpu_mig_profiles(self):
        self.common_get_gpu_mig_profiles()

    def test_get_enable_secure_boot(self):
        self.common_get_enable_secure_boot()

    def test_get_disable_secure_boot(self):
        self.common_get_disable_secure_boot()

    def test_get_enable_vtpm(self):
        self.common_get_enable_vtpm()

    def test_get_disable_vtpm(self):
        self.common_get_disable_vtpm()

    def test_common_get_enable_fips_image(self):
        self.common_get_enable_fips_image()

    def test_common_get_disable_fips_image(self):
        self.common_get_disable_fips_image()

    def test_common_get_enable_kata_image(self):
        self.common_get_enable_kata_image()

    def test_get_agentpool_windows_profile(self):
        self.common_get_agentpool_windows_profile()

    def test_get_gateway_prefix_size(self):
        self.common_get_gateway_prefix_size()

    def test_get_vm_sizes(self):
        self.common_get_vm_sizes()

    def test_get_vm_set_type(self):
        self.common_get_vm_set_type()

    def test_get_upgrade_strategy(self):
        self.common_get_upgrade_strategy()

    def test_get_drain_batch_size(self):
        self.common_get_drain_batch_size()

    def test_get_drain_timeout_bg(self):
        self.common_get_drain_timeout_bg()

    def test_get_batch_soak_duration(self):
        self.common_get_batch_soak_duration()

    def test_get_final_soak_duration(self):
        self.common_get_final_soak_duration()

    def test_get_secondary_network_interfaces(self):
        self.common_get_secondary_network_interfaces()

    def test_get_secondary_network_interfaces_with_public_ip_tags(self):
        self.common_get_secondary_network_interfaces_with_public_ip_tags()

    def test_get_secondary_network_interfaces_allows_null_public_ip_fields(self):
        self.common_get_secondary_network_interfaces_allows_null_public_ip_fields()

    def test_get_secondary_network_interfaces_rejects_malformed_public_ip_fields(self):
        self.common_get_secondary_network_interfaces_rejects_malformed_public_ip_fields()


class AKSPreviewAgentPoolContextManagedClusterModeTestCase(
    AKSPreviewAgentPoolContextCommonTestCase
):
    def setUp(self):
        # manually register CUSTOM_MGMT_AKS_PREVIEW
        register_aks_preview_resource_type()
        self.cli_ctx = MockCLI()
        self.cmd = MockCmd(self.cli_ctx)
        self.resource_type = CUSTOM_MGMT_AKS_PREVIEW
        self.agentpool_decorator_mode = AgentPoolDecoratorMode.MANAGED_CLUSTER
        self.models = AKSPreviewAgentPoolModels(
            self.cmd, self.resource_type, self.agentpool_decorator_mode
        )
        self.client = MockClient()

    def test_get_zones(self):
        self.common_get_zones()

    def test_get_crg_id(self):
        self.common_get_crg_id()

    def test_get_message_of_the_day(self):
        self.common_get_message_of_the_day()

    def test_get_gpu_instance_profile(self):
        self.common_get_gpu_instance_profile()

    def test_get_workload_runtime(self):
        self.common_get_workload_runtime()

    def test_get_enable_artifact_streaming(self):
        self.common_get_enable_artifact_streaming()

    def test_get_enable_managed_dranet(self):
        self.common_get_enable_managed_dranet()

    def test_get_upgrade_gate_enabled(self):
        # in managed cluster mode the flag targets the cluster-level setting, not the agent pool
        ctx_1 = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict({"enable_upgrade_gate": True}),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )
        self.assertIsNone(ctx_1.get_upgrade_gate_enabled())

    def test_get_enable_os_disk_full_caching(self):
        self.common_get_enable_os_disk_full_caching()

    def test_get_enable_managed_gpu(self):
        self.common_get_enable_managed_gpu()

    def test_get_pod_ip_allocation_mode(self):
        self.common_get_pod_ip_allocation_mode()

    def test_get_node_public_ip_prefix_ids(self):
        self.common_get_node_public_ip_prefix_ids()

    def test_get_os_sku(self):
        self.common_get_os_sku()

    def test_get_enable_fips_image_windows2025_required(self):
        self.common_get_enable_fips_image_windows2025_required()

    def test_get_enable_artifact_streaming(self):
        self.common_get_enable_artifact_streaming()

    def test_get_disable_artifact_streaming(self):
        self.common_get_disable_artifact_streaming()

    def test_get_enable_secure_boot(self):
        self.common_get_enable_secure_boot()

    def test_get_disable_secure_boot(self):
        self.common_get_disable_secure_boot()

    def test_get_enable_vtpm(self):
        self.common_get_enable_vtpm()

    def test_common_get_enable_fips_image(self):
        self.common_get_enable_fips_image()

    def test_common_get_enable_kata_image(self):
        self.common_get_enable_kata_image()

    def test_get_agentpool_windows_profile(self):
        self.common_get_agentpool_windows_profile()

    def test_get_gateway_prefix_size(self):
        self.common_get_gateway_prefix_size()

    def test_get_vm_sizes(self):
        self.common_get_vm_sizes()

    def test_get_vm_set_type(self):
        self.common_get_vm_set_type()

    def test_get_upgrade_strategy(self):
        self.common_get_upgrade_strategy()

    def test_get_drain_batch_size(self):
        self.common_get_drain_batch_size()

    def test_get_drain_timeout_bg(self):
        self.common_get_drain_timeout_bg()

    def test_get_batch_soak_duration(self):
        self.common_get_batch_soak_duration()

    def test_get_final_soak_duration(self):
        self.common_get_final_soak_duration()

    def test_construct_agentpool_profile_preview(self):
        import inspect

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

        # prepare a dictionary of default parameters
        raw_param_dict = {
            "resource_group_name": "test_rg_name",
            "name": "test_cluster_name",
            "ssh_key_value": None,
        }
        raw_param_dict.update(optional_params)

        # default value in `aks nodepool add`
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            raw_param_dict,
            self.resource_type,
            self.agentpool_decorator_mode,
        )

        with patch(
            "azure.cli.command_modules.acs.agentpool_decorator.cf_agent_pools",
            return_value=Mock(list=Mock(return_value=[])),
        ):
            dec_agentpool_1 = dec_1.construct_agentpool_profile_preview()

        upgrade_settings_1 = self.models.AgentPoolUpgradeSettings()
        upgrade_settings_blue_green_1 = self.models.AgentPoolBlueGreenUpgradeSettings()
        # CLI will create sshAccess=localuser by default
        ground_truth_security_profile = self.models.AgentPoolSecurityProfile()
        ground_truth_security_profile.ssh_access = CONST_SSH_ACCESS_LOCALUSER
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            nodepool_name="nodepool1",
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
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

        dec_1.context.raw_param.print_usage_statistics()


    def test_set_up_ssh_access_logs_warning_for_automatic(self):
        raw_param_dict = {
            "resource_group_name": "test_rg_name",
            "cluster_name": "test_cluster_name",
            "nodepool_name": "test_nodepool_name",
            "sku": "automatic",
        }

        dec = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            raw_param_dict,
            self.resource_type,
            self.agentpool_decorator_mode,
        )

        # Patch the SKU to be "automatic"
        dec.context.get_ssh_access = Mock(return_value=CONST_SSH_ACCESS_LOCALUSER)
        dec.context.get_sku_name = Mock(return_value=CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC)

        # Construct and attach the agentpool using the correct method
        with patch("azext_aks_preview.agentpool_decorator.cf_agent_pools", return_value=Mock(list=Mock(return_value=[]))):
            agentpool = dec.construct_agentpool_profile_preview()
        self.assertEqual(agentpool.security_profile, None)


    def test_set_up_ssh_access_logs_warning_for_base(self):
        raw_param_dict = {
            "resource_group_name": "test_rg_name",
            "cluster_name": "test_cluster_name",
            "nodepool_name": "test_nodepool_name",
            "sku": "base",
        }

        dec = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            raw_param_dict,
            self.resource_type,
            self.agentpool_decorator_mode,
        )

        # Patch the SKU to be "base"
        dec.context.get_ssh_access = Mock(return_value=CONST_SSH_ACCESS_LOCALUSER)
        dec.context.get_sku_name = Mock(return_value=CONST_MANAGED_CLUSTER_SKU_NAME_BASE)

        # Construct and attach the agentpool
        with patch("azext_aks_preview.agentpool_decorator.cf_agent_pools", return_value=Mock(list=Mock(return_value=[]))):
            agentpool = dec.construct_agentpool_profile_preview()

        # Now run set_up_ssh_access and assert the expected log is emitted
        with self.assertLogs(level='WARNING') as log:
            dec.set_up_ssh_access(agentpool)
        self.assertIn("The new node pool will enable SSH access, recommended to use '--ssh-access disabled'", "\n".join(log.output))


class AKSPreviewAgentPoolAddDecoratorCommonTestCase(unittest.TestCase):
    def _remove_defaults_in_agentpool(self, agentpool):
        self.defaults_in_agentpool = {}
        for attr_name, attr_value in vars(agentpool).items():
            if (
                not attr_name.startswith("_")
                and attr_name != "name"
                and attr_value is not None
            ):
                self.defaults_in_agentpool[attr_name] = attr_value
                setattr(agentpool, attr_name, None)
        return agentpool

    def _restore_defaults_in_agentpool(self, agentpool):
        for key, value in self.defaults_in_agentpool.items():
            if getattr(agentpool, key, None) is None:
                setattr(agentpool, key, value)
        return agentpool

    def create_initialized_agentpool_instance(
        self,
        nodepool_name="nodepool1",
        remove_defaults=True,
        restore_defaults=True,
        **kwargs
    ):
        """Helper function to create a properly initialized agentpool instance.

        :return: the AgentPool object
        """
        if self.agentpool_decorator_mode == AgentPoolDecoratorMode.MANAGED_CLUSTER:
            agentpool = self.models.UnifiedAgentPoolModel(name=nodepool_name)
        else:
            agentpool = self.models.UnifiedAgentPoolModel()
            agentpool.name = nodepool_name

        # remove defaults
        if remove_defaults:
            self._remove_defaults_in_agentpool(agentpool)

        # set properties
        for key, value in kwargs.items():
            setattr(agentpool, key, value)

        # resote defaults
        if restore_defaults:
            self._restore_defaults_in_agentpool(agentpool)
        return agentpool

    def common_set_up_preview_vm_properties(self):
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"crg_id": "test_crg_id"},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.set_up_preview_vm_properties(None)
        agentpool_1 = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.set_up_preview_vm_properties(agentpool_1)
        dec_agentpool_1 = self._restore_defaults_in_agentpool(dec_agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            capacity_reservation_group_id="test_crg_id"
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

    def common_set_up_motd(self):
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"message_of_the_day": get_test_data_file_path("motd.txt")},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.set_up_motd(None)
        agentpool_1 = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.set_up_motd(agentpool_1)
        dec_agentpool_1 = self._restore_defaults_in_agentpool(dec_agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            message_of_the_day="VU5BVVRIT1JJWkVEIEFDQ0VTUyBUTyBUSElTIERFVklDRSBJUyBQUk9ISUJJVEVECgpZb3UgbXVzdCBoYXZlIGV4cGxpY2l0LCBhdXRob3JpemVkIHBlcm1pc3Npb24gdG8gYWNjZXNzIG9yIGNvbmZpZ3VyZSB0aGlzIGRldmljZS4gVW5hdXRob3JpemVkIGF0dGVtcHRzIGFuZCBhY3Rpb25zIHRvIGFjY2VzcyBvciB1c2UgdGhpcyBzeXN0ZW0gbWF5IHJlc3VsdCBpbiBjaXZpbCBhbmQvb3IgY3JpbWluYWwgcGVuYWx0aWVzLiBBbGwgYWN0aXZpdGllcyBwZXJmb3JtZWQgb24gdGhpcyBkZXZpY2UgYXJlIGxvZ2dlZCBhbmQgbW9uaXRvcmVkLgo=",
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

    def common_set_up_gpu_propertes(self):
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {
                "gpu_instance_profile": "test_gpu_instance_profile",
                "workload_runtime": "test_workload_runtime",
            },
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.set_up_gpu_properties(None)
        agentpool_1 = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.set_up_gpu_properties(agentpool_1)
        dec_agentpool_1 = self._restore_defaults_in_agentpool(dec_agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            gpu_instance_profile="test_gpu_instance_profile",
            workload_runtime="test_workload_runtime",
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

    def common_set_up_artifact_streaming(self):
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"enable_artifact_streaming": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.set_up_artifact_streaming(None)
        agentpool_1 = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.set_up_artifact_streaming(agentpool_1)
        dec_agentpool_1 = self._restore_defaults_in_agentpool(dec_agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            artifact_streaming_profile=self.models.AgentPoolArtifactStreamingProfile(
                enabled=True
            )
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

    def common_set_up_os_disk_full_caching(self):
        # default: store_true flag not provided -> raw is False -> field stays unset
        dec_default = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"enable_os_disk_full_caching": False},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        with self.assertRaises(CLIInternalError):
            dec_default.set_up_os_disk_full_caching(None)
        agentpool_default = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_default.context.attach_agentpool(agentpool_default)
        dec_agentpool_default = dec_default.set_up_os_disk_full_caching(agentpool_default)
        dec_agentpool_default = self._restore_defaults_in_agentpool(dec_agentpool_default)
        ground_truth_default = self.create_initialized_agentpool_instance()
        self.assertEqual(dec_agentpool_default, ground_truth_default)

        # explicit True -> field set to True
        dec_true = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"enable_os_disk_full_caching": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_true = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_true.context.attach_agentpool(agentpool_true)
        dec_agentpool_true = dec_true.set_up_os_disk_full_caching(agentpool_true)
        dec_agentpool_true = self._restore_defaults_in_agentpool(dec_agentpool_true)
        ground_truth_true = self.create_initialized_agentpool_instance(
            enable_os_disk_full_caching=True
        )
        self.assertEqual(dec_agentpool_true, ground_truth_true)

    def common_set_up_managed_gpu(self):
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"enable_managed_gpu": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.set_up_managed_gpu(None)
        agentpool_1 = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.set_up_managed_gpu(agentpool_1)
        dec_agentpool_1 = self._restore_defaults_in_agentpool(dec_agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                driver=CONST_GPU_DRIVER_INSTALL,
                nvidia=self.models.NvidiaGPUProfile(
                    management_mode=CONST_GPU_MANAGEMENT_MODE_MANAGED,
                    driver_mode=CONST_MANAGED_GPU_DRIVER_MODE_DEVICE_PLUGIN,
                )
            )
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

        dec_2 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"enable_managed_gpu": True, "managed_gpu_driver_mode": "DRA"},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_2 = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_2.context.attach_agentpool(agentpool_2)
        dec_agentpool_2 = dec_2.set_up_managed_gpu(agentpool_2)
        dec_agentpool_2 = self._restore_defaults_in_agentpool(dec_agentpool_2)
        ground_truth_agentpool_2 = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                driver=CONST_GPU_DRIVER_INSTALL,
                nvidia=self.models.NvidiaGPUProfile(
                    management_mode=CONST_GPU_MANAGEMENT_MODE_MANAGED,
                    driver_mode="DRA",
                )
            )
        )
        self.assertEqual(dec_agentpool_2, ground_truth_agentpool_2)

        dec_3 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"enable_managed_gpu": False, "managed_gpu_driver_mode": "DRA"},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_3 = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_3.context.attach_agentpool(agentpool_3)
        with self.assertRaises(ArgumentUsageError):
            dec_3.set_up_managed_gpu(agentpool_3)

    def common_set_up_skip_gpu_driver_install(self):
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"skip_gpu_driver_install": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.set_up_skip_gpu_driver_install(None)
        agentpool_1 = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.set_up_skip_gpu_driver_install(agentpool_1)
        dec_agentpool_1 = self._restore_defaults_in_agentpool(dec_agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                driver=CONST_GPU_DRIVER_NONE,
            )
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

    def common_set_up_gpu_profile(self):
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"gpu_driver": "Install"},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.set_up_gpu_profile(None)
        agentpool_1 = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.set_up_gpu_profile(agentpool_1)
        dec_agentpool_1 = self._restore_defaults_in_agentpool(dec_agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                driver="Install",
            )
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

    def common_set_up_gpu_mig_profiles(self):
        profiles = ["MIG1g", "MIG2g", "MIG2g", "MIG2g"]
        dec = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {
                "gpu_mig_strategy": "Mixed",
                "gpu_mig_profiles": profiles,
            },
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        with self.assertRaises(CLIInternalError):
            dec.set_up_gpu_mig_profiles(None)

        agentpool = self.create_initialized_agentpool_instance(
            restore_defaults=False,
            gpu_profile=self.models.GPUProfile(
                nvidia=self.models.NvidiaGPUProfile(management_mode="Managed")
            ),
        )
        dec.context.attach_agentpool(agentpool)
        agentpool = dec.set_up_gpu_mig_strategy(agentpool)
        agentpool = dec.set_up_gpu_mig_profiles(agentpool)

        self.assertEqual(agentpool.gpu_profile.driver, CONST_GPU_DRIVER_INSTALL)
        self.assertEqual(agentpool.gpu_profile.nvidia.management_mode, "Managed")
        self.assertEqual(agentpool.gpu_profile.nvidia.mig_strategy, "Mixed")
        self.assertEqual(agentpool.gpu_profile.nvidia.mig_profiles, profiles)
        self.assertEqual(
            agentpool.as_dict()["properties"]["gpuProfile"]["nvidia"]["migProfiles"],
            profiles,
        )

        omitted = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"gpu_mig_profiles": None},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_without_gpu = self.create_initialized_agentpool_instance(restore_defaults=False)
        omitted.context.attach_agentpool(agentpool_without_gpu)
        omitted.set_up_gpu_mig_profiles(agentpool_without_gpu)
        self.assertIsNone(agentpool_without_gpu.gpu_profile)

    def common_set_up_secure_boot(self):
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"enable_secure_boot": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.set_up_secure_boot(None)
        agentpool_1 = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.set_up_secure_boot(agentpool_1)
        dec_agentpool_1 = self._restore_defaults_in_agentpool(dec_agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            security_profile=self.models.AgentPoolSecurityProfile(
                enable_secure_boot=True
            )
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

    def common_set_up_vtpm(self):
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"enable_vtpm": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.set_up_vtpm(None)
        agentpool_1 = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.set_up_vtpm(agentpool_1)
        dec_agentpool_1 = self._restore_defaults_in_agentpool(dec_agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            security_profile=self.models.AgentPoolSecurityProfile(
                enable_vtpm=True
            )
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

    def common_set_up_agentpool_windows_profile(self):
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {
                "os_type": "windows",
                "disable_windows_outbound_nat": True,
            },
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_1 = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.set_up_agentpool_windows_profile(agentpool_1)
        dec_agentpool_1 = self._restore_defaults_in_agentpool(dec_agentpool_1)

        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            windows_profile=self.models.AgentPoolWindowsProfile(
                disable_outbound_nat=True
            )
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

    def common_set_up_agentpool_gateway_profile(self):
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"gateway_prefix_size": 30},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.set_up_agentpool_gateway_profile(None)
        agentpool_1 = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.set_up_agentpool_gateway_profile(agentpool_1)
        dec_agentpool_1 = self._restore_defaults_in_agentpool(dec_agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            gateway_profile=self.models.AgentPoolGatewayProfile(
                public_ip_prefix_size=30
            )
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

    def common_set_up_managed_dranet(self):
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"enable_managed_dranet": False},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_1 = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.set_up_agentpool_network_profile(agentpool_1)
        self.assertIsNone(dec_agentpool_1.network_profile.dranet)

        dec_2 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"enable_managed_dranet": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_2 = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_2.context.attach_agentpool(agentpool_2)
        dec_agentpool_2 = dec_2.set_up_agentpool_network_profile(agentpool_2)
        self.assertEqual(dec_agentpool_2.network_profile.dranet.mode, "Managed")

    def common_construct_agentpool_profile_serializes_secondary_nic_public_ip(self):
        import inspect
        import json

        from azext_aks_preview.custom import aks_agentpool_add

        raw_param_dict = {
            name: parameter.default
            for name, parameter in inspect.signature(aks_agentpool_add).parameters.items()
            if parameter.default is not parameter.empty
        }
        raw_param_dict.update({
            "resource_group_name": "test_rg_name",
            "cluster_name": "test_cluster_name",
            "nodepool_name": "test_nodepool_name",
            "secondary_network_interfaces": json.dumps([{
                "type": "Standard",
                "vnetSubnetId": "/subscriptions/sub1/resourceGroups/rg1/providers/Microsoft.Network/virtualNetworks/vnet1/subnets/subnet1",
                "publicIPAddressConfiguration": {
                    "publicIPAddressVersion": "IPv4",
                    "ipTags": [{
                        "ipTagType": "RoutingPreference",
                        "tag": "Internet",
                    }],
                },
            }]),
        })
        decorator = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            raw_param_dict,
            self.resource_type,
            self.agentpool_decorator_mode,
        )

        with patch(
            "azext_aks_preview.agentpool_decorator.cf_agent_pools",
            return_value=Mock(list=Mock(return_value=[])),
        ):
            payload = decorator.construct_agentpool_profile_preview().as_dict()

        self.assertEqual(
            payload["properties"]["networkProfile"]["secondaryNetworkInterfaces"],
            [{
                "type": "Standard",
                "vnetSubnetId": "/subscriptions/sub1/resourceGroups/rg1/providers/Microsoft.Network/virtualNetworks/vnet1/subnets/subnet1",
                "publicIPAddressConfiguration": {
                    "publicIPAddressVersion": "IPv4",
                    "ipTags": [{
                        "ipTagType": "RoutingPreference",
                        "tag": "Internet",
                    }],
                },
            }],
        )

    def common_set_up_virtual_machines_profile(self):
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"vm_sizes": "Standard_D4s_v3", "node_count": 5},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.set_up_virtual_machines_profile(None)
        agentpool_1 = self.create_initialized_agentpool_instance(type=CONST_VIRTUAL_MACHINES, restore_defaults=False)
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.set_up_virtual_machines_profile(agentpool_1)
        dec_agentpool_1 = self._restore_defaults_in_agentpool(dec_agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            type=CONST_VIRTUAL_MACHINES,
            count=None,
            vm_size=None,
            enable_auto_scaling=False,
            min_count=None,
            max_count=None,
            virtual_machines_profile=self.models.VirtualMachinesProfile(
                scale=self.models.ScaleProfile(
                    manual=[
                        self.models.ManualScaleProfile(
                            size="Standard_D4s_v3",
                            count=5,
                        )
                    ]
                )
            )
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

        dec_2 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"vm_sizes": "Standard_D4s_v3, Standard_D2s_v3", "node-count": 5},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_2 = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_2.context.attach_agentpool(agentpool_2)
        # fail if passing more than 1 vm_sizes
        with self.assertRaises(InvalidArgumentValueError):
            dec_2.set_up_virtual_machines_profile(agentpool_2)

    def common_set_up_managed_system_mode(self):
        """Test the set_up_managed_system_mode method in AKSPreviewAgentPoolAddDecorator"""

        # Test case 1: mode is ManagedSystem - should reset all properties except name and mode
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"mode": CONST_NODEPOOL_MODE_MANAGEDSYSTEM},
            self.resource_type,
            self.agentpool_decorator_mode,
        )

        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.set_up_managed_system_mode(None)

        # Create an agentpool with various properties set
        agentpool_1 = self.create_initialized_agentpool_instance(
            restore_defaults=False,
            count=3,
            vm_size="Standard_D2s_v3",
            os_type="Linux",
            enable_auto_scaling=True,
            min_count=1,
            max_count=5,
        )

        # Store the original name for verification
        original_name = agentpool_1.name

        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.set_up_managed_system_mode(agentpool_1)

        # Verify that mode is set to ManagedSystem
        self.assertEqual(dec_agentpool_1.mode, CONST_NODEPOOL_MODE_MANAGEDSYSTEM)

        # Verify that name is preserved
        self.assertEqual(dec_agentpool_1.name, original_name)

        self.assertIsNone(dec_agentpool_1.count)
        self.assertIsNone(dec_agentpool_1.vm_size)
        self.assertIsNone(dec_agentpool_1.os_type)
        self.assertIsNone(dec_agentpool_1.enable_auto_scaling)
        self.assertIsNone(dec_agentpool_1.min_count)
        self.assertIsNone(dec_agentpool_1.max_count)

        # Test case 2: mode is not ManagedSystem - should return agentpool unchanged
        dec_2 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"mode": CONST_NODEPOOL_MODE_SYSTEM},
            self.resource_type,
            self.agentpool_decorator_mode,
        )

        agentpool_2 = self.create_initialized_agentpool_instance(
            restore_defaults=False,
            count=3,
            vm_size="Standard_D2s_v3",
            mode=CONST_NODEPOOL_MODE_SYSTEM,
        )

        # Store reference to compare
        original_agentpool_2 = agentpool_2

        dec_2.context.attach_agentpool(agentpool_2)
        dec_agentpool_2 = dec_2.set_up_managed_system_mode(agentpool_2)

        # Verify that agentpool is returned unchanged
        self.assertEqual(dec_agentpool_2, original_agentpool_2)

        # Test case 3: mode is None (default) - should return agentpool unchanged
        dec_3 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {},  # No mode specified
            self.resource_type,
            self.agentpool_decorator_mode,
        )

        agentpool_3 = self.create_initialized_agentpool_instance(
            restore_defaults=False,
            count=3,
            vm_size="Standard_D2s_v3",
        )

        original_agentpool_3 = agentpool_3

        dec_3.context.attach_agentpool(agentpool_3)
        dec_agentpool_3 = dec_3.set_up_managed_system_mode(agentpool_3)

        # Verify that agentpool is returned unchanged
        self.assertEqual(dec_agentpool_3, original_agentpool_3)

    def common_set_up_machines_mode(self):
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"mode": CONST_NODEPOOL_MODE_MACHINES},
            self.resource_type,
            self.agentpool_decorator_mode,
        )

        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.set_up_machines_mode(None)

        # Create an agentpool with various properties set
        agentpool_1 = self.create_initialized_agentpool_instance(
            restore_defaults=False,
            count=3,
            vm_size="Standard_D2s_v3",
            os_type="Linux",
            enable_auto_scaling=True,
            min_count=1,
            max_count=5,
        )
        dec_1.context.attach_agentpool(agentpool_1)

        original_name = agentpool_1.name
        dec_agentpool_1 = dec_1.set_up_machines_mode(agentpool_1)
        self.assertEqual(dec_agentpool_1.name, original_name)
        self.assertEqual(dec_agentpool_1.mode, CONST_NODEPOOL_MODE_MACHINES)
        self.assertIsNone(dec_agentpool_1.count)
        self.assertIsNone(dec_agentpool_1.vm_size)
        self.assertIsNone(dec_agentpool_1.os_type)
        self.assertIsNone(dec_agentpool_1.enable_auto_scaling)
        self.assertIsNone(dec_agentpool_1.min_count)
        self.assertIsNone(dec_agentpool_1.max_count)

    def common_construct_agentpool_profile_preview_with_managed_system_mode(self):
        """Test that construct_agentpool_profile_preview properly handles ManagedSystem mode"""

        # Test that when mode is ManagedSystem, only name and mode are preserved,
        # and all other property setup methods are bypassed
        dec = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {
                "nodepool_name": "testnp",
                "mode": CONST_NODEPOOL_MODE_MANAGEDSYSTEM,
                # Add some parameters that would normally set properties
                "node_count": 3,
                "node_vm_size": "Standard_D2s_v3",
                "crg_id": "test_crg_id",
                "enable_artifact_streaming": True,
            },
            self.resource_type,
            self.agentpool_decorator_mode,
        )

        # Construct the agentpool profile with mocked Azure API calls
        with patch(
            "azext_aks_preview.agentpool_decorator.cf_agent_pools",
            return_value=Mock(list=Mock(return_value=[])),
        ):
            agentpool = dec.construct_agentpool_profile_preview()

        # Verify that mode is set to ManagedSystem
        self.assertEqual(agentpool.mode, CONST_NODEPOOL_MODE_MANAGEDSYSTEM)

        # Verify that name is preserved
        self.assertEqual(agentpool.name, "testnp")

        # Verify that all other properties are None (bypassed)
        for attr_name in vars(agentpool):
            if attr_name not in ['name', 'mode'] and not attr_name.startswith('_'):
                attr_value = getattr(agentpool, attr_name)
                self.assertIsNone(attr_value,
                    f"Attribute '{attr_name}' should be None but was '{attr_value}' when mode is ManagedSystem")

    def common_construct_agentpool_profile_preview_with_machines_mode(self):
        """Test that construct_agentpool_profile_preview properly handles Machines mode"""

        # Test that when mode is Machines, only name and mode are preserved,
        # and all other property setup methods are bypassed
        dec = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {
                "nodepool_name": "testnp",
                "mode": CONST_NODEPOOL_MODE_MACHINES,
                # Add some parameters that would normally set properties
                "node_count": 3,
                "node_vm_size": "Standard_D2s_v3",
                "crg_id": "test_crg_id",
                "enable_artifact_streaming": True,
            },
            self.resource_type,
            self.agentpool_decorator_mode,
        )

        # Construct the agentpool profile with mocked Azure API calls
        with patch(
            "azext_aks_preview.agentpool_decorator.cf_agent_pools",
            return_value=Mock(list=Mock(return_value=[])),
        ):
            agentpool = dec.construct_agentpool_profile_preview()

        # Verify that name is preserved
        self.assertEqual(agentpool.name, "testnp")

        # Verify that mode is set to Machines
        self.assertEqual(agentpool.mode, CONST_NODEPOOL_MODE_MACHINES)

        # Verify that all other properties are None (bypassed)
        for attr_name in vars(agentpool):
            if attr_name not in ['name', 'mode'] and not attr_name.startswith('_'):
                attr_value = getattr(agentpool, attr_name)
                self.assertIsNone(attr_value,
                    f"Attribute '{attr_name}' should be None but was '{attr_value}' when mode is Machines")

    def common_set_up_upgrade_strategy(self):
        # Test case 1: No upgrade strategy provided
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.set_up_upgrade_strategy(None)
        
        agentpool_1 = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.set_up_upgrade_strategy(agentpool_1)
        dec_agentpool_1 = self._restore_defaults_in_agentpool(dec_agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance()
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

        # Test case 2: RollingUpdate upgrade strategy provided
        dec_2 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"upgrade_strategy": "RollingUpdate"},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_2 = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_2.context.attach_agentpool(agentpool_2)
        dec_agentpool_2 = dec_2.set_up_upgrade_strategy(agentpool_2)
        dec_agentpool_2 = self._restore_defaults_in_agentpool(dec_agentpool_2)
        ground_truth_agentpool_2 = self.create_initialized_agentpool_instance(
            upgrade_strategy="RollingUpdate"
        )
        self.assertEqual(dec_agentpool_2, ground_truth_agentpool_2)

        # Test case 3: BlueGreen upgrade strategy provided
        dec_3 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"upgrade_strategy": "BlueGreen"},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_3 = self.create_initialized_agentpool_instance(restore_defaults=False)
        dec_3.context.attach_agentpool(agentpool_3)
        dec_agentpool_3 = dec_3.set_up_upgrade_strategy(agentpool_3)
        dec_agentpool_3 = self._restore_defaults_in_agentpool(dec_agentpool_3)
        ground_truth_agentpool_3 = self.create_initialized_agentpool_instance(
            upgrade_strategy="BlueGreen"
        )
        self.assertEqual(dec_agentpool_3, ground_truth_agentpool_3)

    def common_set_up_blue_green_upgrade_settings(self):
        # scenario 1: no blue-green parameters
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_1 = self.create_initialized_agentpool_instance()
        agentpool_1 = self._remove_defaults_in_agentpool(agentpool_1)
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.set_up_blue_green_upgrade_settings(agentpool_1)
        dec_agentpool_1 = self._restore_defaults_in_agentpool(dec_agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            upgrade_settings_blue_green=self.models.AgentPoolBlueGreenUpgradeSettings()
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

        # scenario 2: with all blue-green parameters
        dec_2 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {
                "drain_batch_size": "5",
                "drain_timeout_bg": 15,
                "batch_soak_duration": 30,
                "final_soak_duration": 60,
            },
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_2 = self.create_initialized_agentpool_instance()
        agentpool_2 = self._remove_defaults_in_agentpool(agentpool_2)
        dec_2.context.attach_agentpool(agentpool_2)
        dec_agentpool_2 = dec_2.set_up_blue_green_upgrade_settings(agentpool_2)
        dec_agentpool_2 = self._restore_defaults_in_agentpool(dec_agentpool_2)
        
        ground_truth_blue_green_settings = self.models.AgentPoolBlueGreenUpgradeSettings()
        ground_truth_blue_green_settings.drain_batch_size = "5"
        ground_truth_blue_green_settings.drain_timeout_in_minutes = 15
        ground_truth_blue_green_settings.batch_soak_duration_in_minutes = 30
        ground_truth_blue_green_settings.final_soak_duration_in_minutes = 60
        
        ground_truth_agentpool_2 = self.create_initialized_agentpool_instance(
            upgrade_settings_blue_green=ground_truth_blue_green_settings
        )
        self.assertEqual(dec_agentpool_2, ground_truth_agentpool_2)

        # scenario 3: with partial blue-green parameters
        dec_3 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {
                "drain_timeout_bg": 20,
                "final_soak_duration": 45,
            },
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_3 = self.create_initialized_agentpool_instance()
        agentpool_3 = self._remove_defaults_in_agentpool(agentpool_3)
        dec_3.context.attach_agentpool(agentpool_3)
        dec_agentpool_3 = dec_3.set_up_blue_green_upgrade_settings(agentpool_3)
        dec_agentpool_3 = self._restore_defaults_in_agentpool(dec_agentpool_3)
        
        ground_truth_blue_green_settings_3 = self.models.AgentPoolBlueGreenUpgradeSettings()
        ground_truth_blue_green_settings_3.drain_timeout_in_minutes = 20
        ground_truth_blue_green_settings_3.final_soak_duration_in_minutes = 45
        
        ground_truth_agentpool_3 = self.create_initialized_agentpool_instance(
            upgrade_settings_blue_green=ground_truth_blue_green_settings_3
        )
        self.assertEqual(dec_agentpool_3, ground_truth_agentpool_3)


class AKSPreviewAgentPoolAddDecoratorStandaloneModeTestCase(
    AKSPreviewAgentPoolAddDecoratorCommonTestCase
):
    def setUp(self):
        # manually register CUSTOM_MGMT_AKS_PREVIEW
        register_aks_preview_resource_type()
        self.cli_ctx = MockCLI()
        self.cmd = MockCmd(self.cli_ctx)
        self.resource_type = CUSTOM_MGMT_AKS_PREVIEW
        self.agentpool_decorator_mode = AgentPoolDecoratorMode.STANDALONE
        self.models = AKSPreviewAgentPoolModels(
            self.cmd, self.resource_type, self.agentpool_decorator_mode
        )
        self.client = MockClient()

    def test_set_up_preview_vm_properties(self):
        self.common_set_up_preview_vm_properties()

    def test_set_up_motd(self):
        self.common_set_up_motd()

    def test_set_up_gpu_propertes(self):
        self.common_set_up_gpu_propertes()

    def test_set_up_artifact_streaming(self):
        self.common_set_up_artifact_streaming()

    def test_set_up_os_disk_full_caching(self):
        self.common_set_up_os_disk_full_caching()

    def test_set_up_managed_gpu(self):
        self.common_set_up_managed_gpu()

    def test_set_up_skip_gpu_driver_install(self):
        self.common_set_up_skip_gpu_driver_install()

    def test_set_up_gpu_profile(self):
        self.common_set_up_gpu_profile()

    def test_set_up_gpu_mig_profiles(self):
        self.common_set_up_gpu_mig_profiles()

    def test_set_up_secure_boot(self):
        self.common_set_up_secure_boot()

    def test_set_up_vtpm(self):
        self.common_set_up_vtpm()

    def test_set_up_agentpool_windows_profile(self):
        self.common_set_up_agentpool_windows_profile()

    def test_set_up_agentpool_gateway_profile(self):
        self.common_set_up_agentpool_gateway_profile()

    def test_set_up_managed_dranet(self):
        self.common_set_up_managed_dranet()

    def test_construct_agentpool_profile_serializes_secondary_nic_public_ip(self):
        self.common_construct_agentpool_profile_serializes_secondary_nic_public_ip()

    def test_set_up_virtual_machines_profile(self):
        self.common_set_up_virtual_machines_profile()

    def test_set_up_managed_system_mode(self):
        self.common_set_up_managed_system_mode()

    def test_set_up_machines_mode(self):
        self.common_set_up_machines_mode()

    def test_set_up_upgrade_strategy(self):
        self.common_set_up_upgrade_strategy()

    def test_construct_agentpool_profile_preview(self):
        import inspect

        from azext_aks_preview.custom import aks_agentpool_add

        optional_params = {}
        positional_params = []
        for _, v in inspect.signature(aks_agentpool_add).parameters.items():
            if v.default != v.empty:
                optional_params[v.name] = v.default
            else:
                positional_params.append(v.name)
        ground_truth_positional_params = [
            "cmd",
            "client",
            "resource_group_name",
            "cluster_name",
            "nodepool_name",
        ]
        self.assertEqual(positional_params, ground_truth_positional_params)

        # prepare a dictionary of default parameters
        raw_param_dict = {
            "resource_group_name": "test_rg_name",
            "cluster_name": "test_cluster_name",
            "nodepool_name": "test_nodepool_name",
        }
        raw_param_dict.update(optional_params)

        # default value in `aks nodepool add`
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            raw_param_dict,
            self.resource_type,
            self.agentpool_decorator_mode,
        )

        with patch(
            "azext_aks_preview.agentpool_decorator.cf_agent_pools",
            return_value=Mock(list=Mock(return_value=[])),
        ):
            dec_agentpool_1 = dec_1.construct_agentpool_profile_preview()

        ground_truth_upgrade_settings_1 = self.models.AgentPoolUpgradeSettings()
        ground_truth_upgrade_settings_blue_green_1 = self.models.AgentPoolBlueGreenUpgradeSettings()
        # CLI will create sshAccess=localuser by default
        ground_truth_security_profile = self.models.AgentPoolSecurityProfile()
        ground_truth_security_profile.ssh_access = CONST_SSH_ACCESS_LOCALUSER
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            nodepool_name="test_nodepool_name",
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
            upgrade_settings=ground_truth_upgrade_settings_1,
            upgrade_settings_blue_green=ground_truth_upgrade_settings_blue_green_1,
            type_properties_type=CONST_VIRTUAL_MACHINE_SCALE_SETS,
            enable_encryption_at_host=False,
            enable_ultra_ssd=False,
            enable_fips=False,
            mode=CONST_NODEPOOL_MODE_USER,
            scale_down_mode=CONST_SCALE_DOWN_MODE_DELETE,
            workload_runtime=CONST_WORKLOAD_RUNTIME_OCI_CONTAINER,
            network_profile=self.models.AgentPoolNetworkProfile(),
            security_profile=ground_truth_security_profile,
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

        dec_1.context.raw_param.print_usage_statistics()

    def test_construct_agentpool_profile_preview_with_flexnodes(self):
        import inspect

        from azext_aks_preview.custom import aks_agentpool_add

        raw_param_dict = {
            name: parameter.default
            for name, parameter in inspect.signature(aks_agentpool_add).parameters.items()
            if parameter.default is not parameter.empty
        }
        raw_param_dict.update({
            "resource_group_name": "test_rg_name",
            "cluster_name": "test_cluster_name",
            "nodepool_name": "flexpool",
            "vm_set_type": CONST_FLEX_NODES,
            "kubernetes_version": "1.32",
            "mode": CONST_NODEPOOL_MODE_USER,
            "max_pods": 110,
            "labels": {"app": "flex"},
            "node_taints": "dedicated=flex:NoSchedule",
            "max_unavailable": "30%",
        })
        dec = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            raw_param_dict,
            self.resource_type,
            self.agentpool_decorator_mode,
        )

        with patch(
            "azext_aks_preview.agentpool_decorator.cf_agent_pools",
            return_value=Mock(list=Mock(return_value=[])),
        ):
            agentpool = dec.construct_agentpool_profile_preview()

        self.assertEqual(
            agentpool.as_dict(),
            {
                "name": "flexpool",
                "properties": {
                    "orchestratorVersion": "1.32",
                    "maxPods": 110,
                    "nodeLabels": {"app": "flex"},
                    "nodeTaints": ["dedicated=flex:NoSchedule"],
                    "upgradeSettings": {"maxUnavailable": "30%"},
                    "type": CONST_FLEX_NODES,
                    "mode": CONST_NODEPOOL_MODE_USER,
                },
            },
        )

    def test_construct_flexnodes_omits_unspecified_node_taints(self):
        import inspect

        from azext_aks_preview.custom import aks_agentpool_add

        raw_param_dict = {
            name: parameter.default
            for name, parameter in inspect.signature(aks_agentpool_add).parameters.items()
            if parameter.default is not parameter.empty
        }
        raw_param_dict.update({
            "resource_group_name": "test_rg_name",
            "cluster_name": "test_cluster_name",
            "nodepool_name": "flexpool",
            "vm_set_type": CONST_FLEX_NODES,
        })
        dec = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            raw_param_dict,
            self.resource_type,
            self.agentpool_decorator_mode,
        )

        with patch(
            "azext_aks_preview.agentpool_decorator.cf_agent_pools",
            return_value=Mock(list=Mock(return_value=[])),
        ):
            agentpool = dec.construct_agentpool_profile_preview()

        self.assertNotIn("nodeTaints", agentpool.as_dict()["properties"])

    def test_construct_flexnodes_rejects_empty_node_taints(self):
        raw_param_dict = {
            "resource_group_name": "test_rg_name",
            "cluster_name": "test_cluster_name",
            "nodepool_name": "flexpool",
            "vm_set_type": CONST_FLEX_NODES,
            "node_taints": "",
        }
        dec = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            raw_param_dict,
            self.resource_type,
            self.agentpool_decorator_mode,
        )

        with self.assertRaisesRegex(
            InvalidArgumentValueError,
            "--node-taints must contain at least one taint for FlexNodes pools",
        ):
            dec.construct_agentpool_profile_preview()

    def test_construct_flexnodes_rejects_explicit_unsupported_options(self):
        raw_param_dict = {
            "resource_group_name": "test_rg_name",
            "cluster_name": "test_cluster_name",
            "nodepool_name": "flexpool",
            "vm_set_type": CONST_FLEX_NODES,
            "enable_encryption_at_host": True,
            "max_surge": "50%",
        }
        dec = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            raw_param_dict,
            self.resource_type,
            self.agentpool_decorator_mode,
        )

        with patch(
            "azext_aks_preview._helpers.get_user_supplied_argument_options",
            return_value={
                "enable_encryption_at_host": "--enable-encryption-at-host",
                "max_surge": "--max-surge",
            },
        ), self.assertRaisesRegex(
            InvalidArgumentValueError,
            "--enable-encryption-at-host, --max-surge",
        ):
            dec.construct_agentpool_profile_preview()

    def test_set_up_blue_green_upgrade_settings(self):
        self.common_set_up_blue_green_upgrade_settings()

    def test_set_up_upgrade_gate_settings(self):
        # no flag - no change
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"enable_upgrade_gate": False, "disable_upgrade_gate": False},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_1 = self.create_initialized_agentpool_instance()
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.set_up_upgrade_gate_settings(agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance()
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

        # enable, preserving existing upgrade settings
        dec_2 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"enable_upgrade_gate": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_2 = self.create_initialized_agentpool_instance(
            upgrade_settings=self.models.AgentPoolUpgradeSettings(max_surge="33%")
        )
        dec_2.context.attach_agentpool(agentpool_2)
        dec_agentpool_2 = dec_2.set_up_upgrade_gate_settings(agentpool_2)
        ground_truth_agentpool_2 = self.create_initialized_agentpool_instance(
            upgrade_settings=self.models.AgentPoolUpgradeSettings(
                max_surge="33%",
                upgrade_gate_settings=self.models.UpgradeGateSettings(enabled=True),
            )
        )
        self.assertEqual(dec_agentpool_2, ground_truth_agentpool_2)

        # disable on a pool without upgrade settings
        dec_3 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"disable_upgrade_gate": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_3 = self.create_initialized_agentpool_instance(upgrade_settings=None)
        dec_3.context.attach_agentpool(agentpool_3)
        dec_agentpool_3 = dec_3.set_up_upgrade_gate_settings(agentpool_3)
        self.assertEqual(
            dec_agentpool_3.upgrade_settings.upgrade_gate_settings,
            self.models.UpgradeGateSettings(enabled=False),
        )

    def test_construct_agentpool_profile_preview_with_managed_system_mode(self):
        self.common_construct_agentpool_profile_preview_with_managed_system_mode()

    def test_construct_agentpool_profile_preview_with_machines_mode(self):
        self.common_construct_agentpool_profile_preview_with_machines_mode()


class AKSPreviewAgentPoolAddDecoratorManagedClusterModeTestCase(
    AKSPreviewAgentPoolAddDecoratorCommonTestCase
):
    def setUp(self):
        # manually register CUSTOM_MGMT_AKS_PREVIEW
        register_aks_preview_resource_type()
        self.cli_ctx = MockCLI()
        self.cmd = MockCmd(self.cli_ctx)
        self.resource_type = CUSTOM_MGMT_AKS_PREVIEW
        self.agentpool_decorator_mode = AgentPoolDecoratorMode.MANAGED_CLUSTER
        self.models = AKSPreviewAgentPoolModels(
            self.cmd, self.resource_type, self.agentpool_decorator_mode
        )
        self.client = MockClient()

    def test_set_up_preview_vm_properties(self):
        self.common_set_up_preview_vm_properties()

    def test_set_up_motd(self):
        self.common_set_up_motd()

    def test_set_up_gpu_propertes(self):
        self.common_set_up_gpu_propertes()

    def test_set_up_artifact_streaming(self):
        self.common_set_up_artifact_streaming()

    def test_set_up_os_disk_full_caching(self):
        self.common_set_up_os_disk_full_caching()

    def test_set_up_managed_gpu(self):
        self.common_set_up_managed_gpu()

    def test_set_up_skip_gpu_driver_install(self):
        self.common_set_up_skip_gpu_driver_install()

    def test_set_up_secure_boot(self):
        self.common_set_up_secure_boot()

    def test_set_up_vtpm(self):
        self.common_set_up_vtpm()

    def test_set_up_agentpool_windows_profile(self):
        self.common_set_up_agentpool_windows_profile()

    def test_set_up_agentpool_gateway_profile(self):
        self.common_set_up_agentpool_gateway_profile()

    def test_set_up_managed_dranet(self):
        self.common_set_up_managed_dranet()

    def test_set_up_virtual_machines_profile(self):
        self.common_set_up_virtual_machines_profile()

    def test_set_up_managed_system_mode(self):
        self.common_set_up_managed_system_mode()

    def test_set_up_machines_mode(self):
        self.common_set_up_machines_mode()

    def test_set_up_upgrade_strategy(self):
        self.common_set_up_upgrade_strategy()

    def test_construct_agentpool_profile_preview(self):
        import inspect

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

        # prepare a dictionary of default parameters
        raw_param_dict = {
            "resource_group_name": "test_rg_name",
            "name": "test_cluster_name",
            "ssh_key_value": None,
        }
        raw_param_dict.update(optional_params)

        # default value in `aks nodepool add`
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            raw_param_dict,
            self.resource_type,
            self.agentpool_decorator_mode,
        )

        with patch(
            "azure.cli.command_modules.acs.agentpool_decorator.cf_agent_pools",
            return_value=Mock(list=Mock(return_value=[])),
        ):
            dec_agentpool_1 = dec_1.construct_agentpool_profile_preview()

        upgrade_settings_1 = self.models.AgentPoolUpgradeSettings()
        upgrade_settings_blue_green_1 = self.models.AgentPoolBlueGreenUpgradeSettings()
        # CLI will create sshAccess=localuser by default
        ground_truth_security_profile = self.models.AgentPoolSecurityProfile()
        ground_truth_security_profile.ssh_access = CONST_SSH_ACCESS_LOCALUSER
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            nodepool_name="nodepool1",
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
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

        dec_1.context.raw_param.print_usage_statistics()

    def test_set_up_blue_green_upgrade_settings(self):
        self.common_set_up_blue_green_upgrade_settings()

    def test_set_up_upgrade_gate_settings(self):
        # the cluster-level flag must not be stamped onto the default agent pool
        dec_1 = AKSPreviewAgentPoolAddDecorator(
            self.cmd,
            self.client,
            {"enable_upgrade_gate": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_1 = self.create_initialized_agentpool_instance()
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.set_up_upgrade_gate_settings(agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance()
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)


class AKSPreviewAgentPoolUpdateDecoratorCommonTestCase(unittest.TestCase):
    def _remove_defaults_in_agentpool(self, agentpool):
        self.defaults_in_agentpool = {}
        for attr_name, attr_value in vars(agentpool).items():
            if (
                not attr_name.startswith("_")
                and attr_name != "name"
                and attr_value is not None
            ):
                self.defaults_in_agentpool[attr_name] = attr_value
                setattr(agentpool, attr_name, None)
        return agentpool

    def _restore_defaults_in_agentpool(self, agentpool):
        for key, value in self.defaults_in_agentpool.items():
            if getattr(agentpool, key, None) is None:
                setattr(agentpool, key, value)
        return agentpool

    def create_initialized_agentpool_instance(
        self,
        nodepool_name="nodepool1",
        remove_defaults=True,
        restore_defaults=True,
        **kwargs
    ):
        """Helper function to create a properly initialized agentpool instance.

        :return: the AgentPool object
        """
        if self.agentpool_decorator_mode == AgentPoolDecoratorMode.MANAGED_CLUSTER:
            agentpool = self.models.UnifiedAgentPoolModel(name=nodepool_name)
        else:
            agentpool = self.models.UnifiedAgentPoolModel()
            agentpool.name = nodepool_name

        # remove defaults
        if remove_defaults:
            self._remove_defaults_in_agentpool(agentpool)

        # set properties
        for key, value in kwargs.items():
            setattr(agentpool, key, value)

        # resote defaults
        if restore_defaults:
            self._restore_defaults_in_agentpool(agentpool)
        return agentpool

    def common_update_artifact_streaming(self):
        dec_1 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_artifact_streaming": None},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.update_artifact_streaming(None)
        agentpool_1 = self.create_initialized_agentpool_instance(
            artifact_streaming_profile=self.models.AgentPoolArtifactStreamingProfile(
                enabled=True
            )
        )
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.update_artifact_streaming(agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            artifact_streaming_profile=self.models.AgentPoolArtifactStreamingProfile(
                enabled=True
            )
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

        dec_2 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_artifact_streaming": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_2.update_artifact_streaming(None)
        agentpool_2 = self.create_initialized_agentpool_instance()
        dec_2.context.attach_agentpool(agentpool_2)
        dec_agentpool_2 = dec_2.update_artifact_streaming(agentpool_2)
        ground_truth_agentpool_2 = self.create_initialized_agentpool_instance(
            artifact_streaming_profile=self.models.AgentPoolArtifactStreamingProfile(
                enabled=True
            )
        )
        self.assertEqual(dec_agentpool_2, ground_truth_agentpool_2)
        
        dec_3 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"disable_artifact_streaming": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_3.update_artifact_streaming(None)
        agentpool_3 = self.create_initialized_agentpool_instance(
            artifact_streaming_profile=self.models.AgentPoolArtifactStreamingProfile(
                enabled=True
            )
        )
        dec_3.context.attach_agentpool(agentpool_3)
        dec_agentpool_3 = dec_3.update_artifact_streaming(agentpool_3)
        grond_truth_agentpool_3 = self.create_initialized_agentpool_instance(
            artifact_streaming_profile=self.models.AgentPoolArtifactStreamingProfile(
                enabled=False
            )
        )
        self.assertEqual(dec_agentpool_3, grond_truth_agentpool_3)

        # Should error if both set
        dec_4 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_artifact_streaming": True, "disable_artifact_streaming": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        dec_4.context.attach_agentpool(agentpool_3)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec_4.update_artifact_streaming(agentpool_3)

    def common_update_managed_dranet(self):
        dec_1 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_managed_dranet": False},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_1 = self.create_initialized_agentpool_instance(
            network_profile=self.models.AgentPoolNetworkProfile(
                dranet=self.models.DRANETProfile(mode="Managed")
            )
        )
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.update_network_profile(agentpool_1)
        self.assertEqual(dec_agentpool_1.network_profile.dranet.mode, "Managed")

        dec_2 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_managed_dranet": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_2 = self.create_initialized_agentpool_instance()
        dec_2.context.attach_agentpool(agentpool_2)
        dec_agentpool_2 = dec_2.update_network_profile(agentpool_2)
        self.assertEqual(dec_agentpool_2.network_profile.dranet.mode, "Managed")

    def common_update_node_public_ip_prefix_ids(self):
        v4 = "/subscriptions/1234/resourceGroups/rg/providers/Microsoft.Network/publicIPPrefixes/v4"
        v6 = "/subscriptions/1234/resourceGroups/rg/providers/Microsoft.Network/publicIPPrefixes/v6"

        # migrate a pool created with the legacy singular field: the network profile is created,
        # the plural array is set, and the mutually-exclusive singular field is cleared
        dec_1 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"node_public_ip_prefix_ids": f"{v4},{v6}"},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_1 = self.create_initialized_agentpool_instance(node_public_ip_prefix_id=v4)
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.update_network_profile(agentpool_1)
        self.assertEqual(dec_agentpool_1.network_profile.node_public_ip_prefix_i_ds, [v4, v6])
        self.assertIsNone(dec_agentpool_1.node_public_ip_prefix_id)

        # replace the prefixes on a pool that already carries the plural array
        dec_2 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"node_public_ip_prefix_ids": f"{v4},{v6}"},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_2 = self.create_initialized_agentpool_instance(
            network_profile=self.models.AgentPoolNetworkProfile(
                node_public_ip_prefix_i_ds=[v4]
            )
        )
        dec_2.context.attach_agentpool(agentpool_2)
        dec_agentpool_2 = dec_2.update_network_profile(agentpool_2)
        self.assertEqual(dec_agentpool_2.network_profile.node_public_ip_prefix_i_ds, [v4, v6])

        # no prefixes passed: the network profile is left untouched (not created)
        dec_3 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"node_public_ip_prefix_ids": None},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_3 = self.create_initialized_agentpool_instance()
        dec_3.context.attach_agentpool(agentpool_3)
        dec_agentpool_3 = dec_3.update_network_profile(agentpool_3)
        self.assertIsNone(dec_agentpool_3.network_profile)

    def common_update_managed_gpu(self):
        dec_1 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_managed_gpu": None},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.update_managed_gpu(None)
        agentpool_1 = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                nvidia=self.models.NvidiaGPUProfile(
                    management_mode=CONST_GPU_MANAGEMENT_MODE_MANAGED
                )
            )
        )
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.update_managed_gpu(agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                nvidia=self.models.NvidiaGPUProfile(
                    management_mode=CONST_GPU_MANAGEMENT_MODE_MANAGED
                )
            )
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

        dec_2 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_managed_gpu": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_2.update_managed_gpu(None)
        agentpool_2 = self.create_initialized_agentpool_instance()
        dec_2.context.attach_agentpool(agentpool_2)
        dec_agentpool_2 = dec_2.update_managed_gpu(agentpool_2)
        grond_truth_agentpool_2 = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                driver=CONST_GPU_DRIVER_INSTALL,
                nvidia=self.models.NvidiaGPUProfile(
                    management_mode=CONST_GPU_MANAGEMENT_MODE_MANAGED,
                    driver_mode=CONST_MANAGED_GPU_DRIVER_MODE_DEVICE_PLUGIN,
                )
            )
        )
        self.assertEqual(dec_agentpool_2, grond_truth_agentpool_2)

    def common_update_secure_boot(self):
        dec_1 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_secure_boot": True, "disable_secure_boot": False},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.update_secure_boot(None)

        agentpool_1 = self.create_initialized_agentpool_instance(
            security_profile=self.models.AgentPoolSecurityProfile(
                enable_secure_boot=False
            )
        )
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.update_secure_boot(agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            security_profile=self.models.AgentPoolSecurityProfile(
                enable_secure_boot=True
            )
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

        dec_2 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_secure_boot": False, "disable_secure_boot": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_2.update_secure_boot(None)

        agentpool_2 = self.create_initialized_agentpool_instance(
            security_profile=self.models.AgentPoolSecurityProfile(
                enable_secure_boot=True
            )
        )
        dec_2.context.attach_agentpool(agentpool_2)
        dec_agentpool_2 = dec_2.update_secure_boot(agentpool_2)
        ground_truth_agentpool_2 = self.create_initialized_agentpool_instance(
            security_profile=self.models.AgentPoolSecurityProfile(
                enable_secure_boot=False
            )
        )
        self.assertEqual(dec_agentpool_2, ground_truth_agentpool_2)

        # Should error if both set
        dec_3 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"disable_secure_boot": True, "enable_secure_boot": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        dec_3.context.attach_agentpool(agentpool_2)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec_3.update_secure_boot(agentpool_2)

    def common_update_vtpm(self):
        dec_1 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_vtpm": True, "disable_vtpm": False},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.update_vtpm(None)

        agentpool_1 = self.create_initialized_agentpool_instance(
            security_profile=self.models.AgentPoolSecurityProfile(
                enable_vtpm=False
            )
        )
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.update_vtpm(agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            security_profile=self.models.AgentPoolSecurityProfile(
                enable_vtpm=True
            )
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

        dec_2 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_vtpm": False, "disable_vtpm": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_2.update_vtpm(None)
        agentpool_2 = self.create_initialized_agentpool_instance(
            security_profile=self.models.AgentPoolSecurityProfile(
                enable_vtpm=True
            )
        )
        dec_2.context.attach_agentpool(agentpool_2)
        dec_agentpool_2 = dec_2.update_vtpm(agentpool_2)
        ground_truth_agentpool_2 = self.create_initialized_agentpool_instance(
            security_profile=self.models.AgentPoolSecurityProfile(
                enable_vtpm=False
            )
        )
        self.assertEqual(dec_agentpool_2, ground_truth_agentpool_2)

        # Should error if both set
        dec_3 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"disable_vtpm": True, "enable_vtpm": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        dec_3.context.attach_agentpool(agentpool_2)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec_3.update_vtpm(agentpool_2)

    def common_update_fips_image(self):
        dec_1 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_fips_image": True, "disable_fips_image": False},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.update_fips_image(None)

        agentpool_1 = self.create_initialized_agentpool_instance(enable_fips=False)
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.update_fips_image(agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(enable_fips=True)
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

        dec_2 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_fips_image": False, "disable_fips_image": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_2.update_fips_image(None)

        agentpool_2 = self.create_initialized_agentpool_instance(enable_fips=True)
        dec_2.context.attach_agentpool(agentpool_2)
        dec_agentpool_2 = dec_2.update_fips_image(agentpool_2)
        ground_truth_agentpool_2 = self.create_initialized_agentpool_instance(enable_fips=False)
        self.assertEqual(dec_agentpool_2, ground_truth_agentpool_2)

        # Should error if both set
        dec_3 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_fips_image": True, "disable_fips_image": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        dec_3.context.attach_agentpool(agentpool_2)
        with self.assertRaises(MutuallyExclusiveArgumentError):
            dec_3.update_fips_image(agentpool_2)

    def common_update_vm_size(self):
        # Test case 1: No node_vm_size provided (should not change agentpool)
        dec_1 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"node_vm_size": None},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.update_vm_size(None)

        agentpool_1 = self.create_initialized_agentpool_instance(
            vm_size="Standard_D2s_v3"
        )
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.update_vm_size(agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            vm_size="Standard_D2s_v3"
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

        # Test case 2: node_vm_size provided (should update agentpool)
        dec_2 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"node_vm_size": "Standard_D4s_v3"},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_2 = self.create_initialized_agentpool_instance(
            vm_size="Standard_D2s_v3"
        )
        dec_2.context.attach_agentpool(agentpool_2)
        dec_agentpool_2 = dec_2.update_vm_size(agentpool_2)
        ground_truth_agentpool_2 = self.create_initialized_agentpool_instance(
            vm_size="Standard_D4s_v3"
        )
        self.assertEqual(dec_agentpool_2, ground_truth_agentpool_2)

        # Test case 3: VirtualMachines pool with node_vm_size provided (should be no-op)
        dec_3 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"node_vm_size": "Standard_D4s_v3"},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_3 = self.create_initialized_agentpool_instance(
            vm_size="Standard_D2s_v3"
        )
        # Set pool type to VirtualMachines - use the correct attribute based on decorator mode
        from azure.cli.command_modules.acs._consts import AgentPoolDecoratorMode
        if self.agentpool_decorator_mode == AgentPoolDecoratorMode.MANAGED_CLUSTER:
            agentpool_3.type = CONST_VIRTUAL_MACHINES
        else:
            agentpool_3.type_properties_type = CONST_VIRTUAL_MACHINES
        dec_3.context.attach_agentpool(agentpool_3)
        dec_agentpool_3 = dec_3.update_vm_size(agentpool_3)
        # vm_size should remain unchanged for VMs pools
        self.assertEqual(dec_agentpool_3.vm_size, "Standard_D2s_v3")

    def common_update_zones(self):
        # No zones provided: preserve both the value and list instance from the fetched pool.
        dec_1 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"zones": None},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        with self.assertRaises(CLIInternalError):
            dec_1.update_zones(None)

        existing_zones = ["1", "2"]
        agentpool_1 = self.create_initialized_agentpool_instance(
            availability_zones=existing_zones
        )
        stored_zones = agentpool_1.availability_zones
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.update_zones(agentpool_1)
        self.assertIs(dec_agentpool_1.availability_zones, stored_zones)

        # The automatic-zone token is passed through as a one-element list.
        dec_2 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"zones": ["auto"]},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_2 = self.create_initialized_agentpool_instance(
            availability_zones=None
        )
        dec_2.context.attach_agentpool(agentpool_2)
        dec_agentpool_2 = dec_2.update_zones(agentpool_2)
        self.assertEqual(dec_agentpool_2.availability_zones, ["auto"])

        payload = dec_agentpool_2.as_dict()
        if self.agentpool_decorator_mode == AgentPoolDecoratorMode.STANDALONE:
            payload = payload["properties"]
        self.assertEqual(payload["availabilityZones"], ["auto"])

        # Explicit zone lists compose with a VM-size update on the same payload.
        dec_3 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {
                "zones": ["1", "2", "3"],
                "node_vm_size": "Standard_D4s_v3",
            },
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_3 = self.create_initialized_agentpool_instance(
            availability_zones=None,
            vm_size="Standard_D2s_v3",
        )
        dec_3.context.attach_agentpool(agentpool_3)
        dec_agentpool_3 = dec_3.update_vm_size(agentpool_3)
        dec_agentpool_3 = dec_3.update_zones(dec_agentpool_3)
        self.assertEqual(dec_agentpool_3.availability_zones, ["1", "2", "3"])
        self.assertEqual(dec_agentpool_3.vm_size, "Standard_D4s_v3")

        payload = dec_agentpool_3.as_dict()
        if self.agentpool_decorator_mode == AgentPoolDecoratorMode.STANDALONE:
            payload = payload["properties"]
        self.assertEqual(payload["availabilityZones"], ["1", "2", "3"])
        self.assertEqual(payload["vmSize"], "Standard_D4s_v3")

    def common_update_upgrade_strategy(self):
        # Test case 1: No upgrade strategy provided (should not change agentpool)
        dec_1 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.update_upgrade_strategy(None)
        
        agentpool_1 = self.create_initialized_agentpool_instance(
            upgrade_strategy="RollingUpdate"
        )
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.update_upgrade_strategy(agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            upgrade_strategy="RollingUpdate"
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

        # Test case 2: Update to BlueGreen upgrade strategy
        dec_2 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"upgrade_strategy": "BlueGreen"},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_2 = self.create_initialized_agentpool_instance(
            upgrade_strategy="RollingUpdate"
        )
        dec_2.context.attach_agentpool(agentpool_2)
        dec_agentpool_2 = dec_2.update_upgrade_strategy(agentpool_2)
        ground_truth_agentpool_2 = self.create_initialized_agentpool_instance(
            upgrade_strategy="BlueGreen"
        )
        self.assertEqual(dec_agentpool_2, ground_truth_agentpool_2)

        # Test case 3: Update to RollingUpdate upgrade strategy
        dec_3 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"upgrade_strategy": "RollingUpdate"},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_3 = self.create_initialized_agentpool_instance(
            upgrade_strategy="BlueGreen"
        )
        dec_3.context.attach_agentpool(agentpool_3)
        dec_agentpool_3 = dec_3.update_upgrade_strategy(agentpool_3)
        ground_truth_agentpool_3 = self.create_initialized_agentpool_instance(
            upgrade_strategy="RollingUpdate"
        )
        self.assertEqual(dec_agentpool_3, ground_truth_agentpool_3)

    def common_update_blue_green_upgrade_settings(self):
        # Test case 1: Update with no existing blue-green settings
        dec_1 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {
                "drain_batch_size": "3",
                "drain_timeout_bg": 10,
                "batch_soak_duration": 25,
                "final_soak_duration": 50,
            },
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_1 = self.create_initialized_agentpool_instance()
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.update_blue_green_upgrade_settings(agentpool_1)
        
        expected_blue_green_settings_1 = self.models.AgentPoolBlueGreenUpgradeSettings()
        expected_blue_green_settings_1.drain_batch_size = "3"
        expected_blue_green_settings_1.drain_timeout_in_minutes = 10
        expected_blue_green_settings_1.batch_soak_duration_in_minutes = 25
        expected_blue_green_settings_1.final_soak_duration_in_minutes = 50
        
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            upgrade_settings_blue_green=expected_blue_green_settings_1
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

        # Test case 2: Update with existing blue-green settings (partial update)
        existing_blue_green_settings = self.models.AgentPoolBlueGreenUpgradeSettings()
        existing_blue_green_settings.drain_batch_size = "5"
        existing_blue_green_settings.drain_timeout_in_minutes = 15
        existing_blue_green_settings.batch_soak_duration_in_minutes = 30
        existing_blue_green_settings.final_soak_duration_in_minutes = 60
        
        dec_2 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {
                "drain_timeout_bg": 20,
                "final_soak_duration": 45,
            },
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_2 = self.create_initialized_agentpool_instance(
            upgrade_settings_blue_green=existing_blue_green_settings
        )
        dec_2.context.attach_agentpool(agentpool_2)
        dec_agentpool_2 = dec_2.update_blue_green_upgrade_settings(agentpool_2)
        
        expected_blue_green_settings_2 = self.models.AgentPoolBlueGreenUpgradeSettings()
        expected_blue_green_settings_2.drain_batch_size = "5"  # unchanged
        expected_blue_green_settings_2.drain_timeout_in_minutes = 20  # updated
        expected_blue_green_settings_2.batch_soak_duration_in_minutes = 30  # unchanged
        expected_blue_green_settings_2.final_soak_duration_in_minutes = 45  # updated
        
        ground_truth_agentpool_2 = self.create_initialized_agentpool_instance(
            upgrade_settings_blue_green=expected_blue_green_settings_2
        )
        self.assertEqual(dec_agentpool_2, ground_truth_agentpool_2)

        # Test case 3: No blue-green parameters provided (no change)
        dec_3 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_3 = self.create_initialized_agentpool_instance(
            upgrade_settings_blue_green=existing_blue_green_settings
        )
        dec_3.context.attach_agentpool(agentpool_3)
        dec_agentpool_3 = dec_3.update_blue_green_upgrade_settings(agentpool_3)
        ground_truth_agentpool_3 = self.create_initialized_agentpool_instance(
            upgrade_settings_blue_green=existing_blue_green_settings
        )
        self.assertEqual(dec_agentpool_3, ground_truth_agentpool_3)

    def common_update_localdns_profile(self):
        import tempfile
        import json
        import os
        
        # Test case 1: LocalDNS config provided - verify method is called
        localdns_config = {
            "mode": "Required",
            "kubeDNSOverrides": {
                ".": {
                    "cacheDurationInSeconds": 3600,
                    "protocol": "PreferUDP"
                }
            }
        }
        
        with tempfile.NamedTemporaryFile(mode="w+", delete=False, suffix=".json") as f:
            json.dump(localdns_config, f)
            f.flush()
            config_file_path = f.name

        try:
            dec_1 = AKSPreviewAgentPoolUpdateDecorator(
                self.cmd,
                self.client,
                {"localdns_config": config_file_path},
                self.resource_type,
                self.agentpool_decorator_mode,
            )
            
            agentpool_1 = self.create_initialized_agentpool_instance()
            dec_1.context.attach_agentpool(agentpool_1)
            dec_agentpool_1 = dec_1.update_localdns_profile(agentpool_1)
            
            # Verify that LocalDNS profile was created and assigned
            self.assertIsNotNone(dec_agentpool_1.local_dns_profile)
            self.assertEqual(dec_agentpool_1.local_dns_profile.mode, "Required")
            
        finally:
            os.unlink(config_file_path)

        # Test case 2: No LocalDNS config provided - no change
        dec_2 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        
        agentpool_2 = self.create_initialized_agentpool_instance()
        original_local_dns_profile = agentpool_2.local_dns_profile
        dec_2.context.attach_agentpool(agentpool_2)
        dec_agentpool_2 = dec_2.update_localdns_profile(agentpool_2)
        
        # Verify LocalDNS profile wasn't changed
        self.assertEqual(dec_agentpool_2.local_dns_profile, original_local_dns_profile)

        # Test case 3: LocalDNS config with null values (should throw InvalidArgumentValueError)
        localdns_config_with_nulls = {
            "mode": "Required",
            "kubeDNSOverrides": None,
            "vnetDNSOverrides": {
                ".": {
                    "cacheDurationInSeconds": 1800,
                    "protocol": "ForceTCP"
                }
            }
        }
        
        with tempfile.NamedTemporaryFile(mode="w+", delete=False, suffix=".json") as f:
            json.dump(localdns_config_with_nulls, f)
            f.flush()
            config_file_path = f.name

        try:
            dec_3 = AKSPreviewAgentPoolUpdateDecorator(
                self.cmd,
                self.client,
                {"localdns_config": config_file_path},
                self.resource_type,
                self.agentpool_decorator_mode,
            )
            
            agentpool_3 = self.create_initialized_agentpool_instance()
            dec_3.context.attach_agentpool(agentpool_3)
            
            # Test case 3 should now throw InvalidArgumentValueError when kubeDNSOverrides is None
            with self.assertRaises(InvalidArgumentValueError) as context:
                dec_3.update_localdns_profile(agentpool_3)
            
            # Verify the error message contains expected text about DNS overrides
            self.assertIn("Expected a dictionary for DNS overrides, but got NoneType: None", str(context.exception))
            
        finally:
            os.unlink(config_file_path)

    def common_update_gpu_profile(self):
        dec_1 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"gpu_driver": "None"},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        # fail on passing the wrong agentpool object
        with self.assertRaises(CLIInternalError):
            dec_1.update_gpu_profile(None)
        agentpool_1 = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                driver="Install",
            )
        )
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.update_gpu_profile(agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                driver="None",
            )
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)        

    def common_update_gpu_mig_profiles(self):
        existing_profiles = ["MIG7g"]
        agentpool = self.create_initialized_agentpool_instance(
            gpu_profile=self.models.GPUProfile(
                driver=CONST_GPU_DRIVER_INSTALL,
                nvidia=self.models.NvidiaGPUProfile(
                    management_mode="Managed",
                    mig_strategy="Single",
                    mig_profiles=existing_profiles,
                ),
            )
        )

        omitted = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"gpu_mig_profiles": None},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        with self.assertRaises(CLIInternalError):
            omitted.update_gpu_mig_profiles(None)
        omitted.context.attach_agentpool(agentpool)
        omitted.update_gpu_mig_profiles(agentpool)
        self.assertEqual(agentpool.gpu_profile.nvidia.mig_profiles, existing_profiles)

        profiles = ["MIG1g", "MIG2g", "MIG2g", "MIG2g"]
        requested = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"gpu_mig_profiles": profiles},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        requested.context.attach_agentpool(agentpool)
        requested.update_gpu_mig_profiles(agentpool)
        self.assertEqual(agentpool.gpu_profile.nvidia.mig_profiles, profiles)
        self.assertEqual(agentpool.gpu_profile.nvidia.management_mode, "Managed")
        self.assertEqual(agentpool.gpu_profile.nvidia.mig_strategy, "Single")

        payload = agentpool.as_dict()
        if self.agentpool_decorator_mode == AgentPoolDecoratorMode.STANDALONE:
            payload = payload["properties"]
        self.assertEqual(payload["gpuProfile"]["nvidia"]["migProfiles"], profiles)

    def common_test_process_dns_overrides_helper(self):
        from azext_aks_preview._helpers import process_dns_overrides
        
        # Test the process_dns_overrides utility function functionality
        
        # Test case 1: Valid DNS overrides without nulls
        dns_overrides = {
            ".": {
                "cacheDurationInSeconds": 3600,
                "protocol": "PreferUDP"
            }
        }
        target_dict = {}
        
        def mock_build_override(override_dict):
            return self.models.LocalDNSOverride(
                cache_duration_in_seconds=override_dict.get("cacheDurationInSeconds"),
                protocol=override_dict.get("protocol")
            )
        
        process_dns_overrides(dns_overrides, target_dict, mock_build_override)
        self.assertEqual(len(target_dict), 1)
        self.assertIn(".", target_dict)
        
        # Test case 2: DNS overrides with null values (should handle gracefully)
        dns_overrides_with_nulls = {
            ".": {
                "cacheDurationInSeconds": 1800,
                "protocol": None
            }
        }
        target_dict_2 = {}
        
        process_dns_overrides(dns_overrides_with_nulls, target_dict_2, mock_build_override)
        self.assertEqual(len(target_dict_2), 1)
        
        # Test case 3: None input (should throw InvalidArgumentValueError)
        target_dict_3 = {}
        with self.assertRaises(InvalidArgumentValueError) as context:
            process_dns_overrides(None, target_dict_3, mock_build_override)
        self.assertIn("Expected a dictionary for DNS overrides, but got NoneType: None", str(context.exception))
        
        # Test case 4: Empty input (should handle gracefully)
        target_dict_4 = {}
        process_dns_overrides({}, target_dict_4, mock_build_override)
        self.assertEqual(len(target_dict_4), 0)


class AKSPreviewAgentPoolUpdateDecoratorStandaloneModeTestCase(
    AKSPreviewAgentPoolUpdateDecoratorCommonTestCase
):
    def setUp(self):
        # manually register CUSTOM_MGMT_AKS_PREVIEW
        register_aks_preview_resource_type()
        self.cli_ctx = MockCLI()
        self.cmd = MockCmd(self.cli_ctx)
        self.resource_type = CUSTOM_MGMT_AKS_PREVIEW
        self.agentpool_decorator_mode = AgentPoolDecoratorMode.STANDALONE
        self.models = AKSPreviewAgentPoolModels(
            self.cmd, self.resource_type, self.agentpool_decorator_mode
        )
        self.client = MockClient()

    def test_update_artifact_streaming(self):
        self.common_update_artifact_streaming()

    def test_update_node_public_ip_prefix_ids(self):
        self.common_update_node_public_ip_prefix_ids()

    def test_update_managed_dranet(self):
        self.common_update_managed_dranet()

    def test_update_managed_gpu(self):
        self.common_update_managed_gpu()

    def test_update_secure_boot(self):
        self.common_update_secure_boot()

    def test_update_vtpm(self):
        self.common_update_vtpm()

    def test_update_fips_image(self):
        self.common_update_fips_image()

    def test_update_vm_size(self):
        self.common_update_vm_size()

    def test_update_zones(self):
        self.common_update_zones()

    def test_update_upgrade_strategy(self):
        self.common_update_upgrade_strategy()

    def test_update_blue_green_upgrade_settings(self):
        self.common_update_blue_green_upgrade_settings()

    def test_update_upgrade_gate_settings(self):
        # no flag - existing gate setting is left unchanged
        dec_1 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_upgrade_gate": False, "disable_upgrade_gate": False},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_1 = self.create_initialized_agentpool_instance(
            upgrade_settings=self.models.AgentPoolUpgradeSettings(
                upgrade_gate_settings=self.models.UpgradeGateSettings(enabled=True),
            )
        )
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.update_upgrade_gate_settings(agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            upgrade_settings=self.models.AgentPoolUpgradeSettings(
                upgrade_gate_settings=self.models.UpgradeGateSettings(enabled=True),
            )
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

        # enable on a pool without upgrade settings
        dec_2 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"enable_upgrade_gate": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_2 = self.create_initialized_agentpool_instance()
        dec_2.context.attach_agentpool(agentpool_2)
        dec_agentpool_2 = dec_2.update_upgrade_gate_settings(agentpool_2)
        ground_truth_agentpool_2 = self.create_initialized_agentpool_instance(
            upgrade_settings=self.models.AgentPoolUpgradeSettings(
                upgrade_gate_settings=self.models.UpgradeGateSettings(enabled=True),
            )
        )
        self.assertEqual(dec_agentpool_2, ground_truth_agentpool_2)

        # disable, preserving other upgrade settings
        dec_3 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"disable_upgrade_gate": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_3 = self.create_initialized_agentpool_instance(
            upgrade_settings=self.models.AgentPoolUpgradeSettings(
                max_surge="10%",
                upgrade_gate_settings=self.models.UpgradeGateSettings(enabled=True),
            )
        )
        dec_3.context.attach_agentpool(agentpool_3)
        dec_agentpool_3 = dec_3.update_upgrade_gate_settings(agentpool_3)
        ground_truth_agentpool_3 = self.create_initialized_agentpool_instance(
            upgrade_settings=self.models.AgentPoolUpgradeSettings(
                max_surge="10%",
                upgrade_gate_settings=self.models.UpgradeGateSettings(enabled=False),
            )
        )
        self.assertEqual(dec_agentpool_3, ground_truth_agentpool_3)

    def test_update_localdns_profile(self):
        self.common_update_localdns_profile()

    def test_update_gpu_profile(self):
        self.common_update_gpu_profile()

    def test_update_gpu_mig_profiles(self):
        self.common_update_gpu_mig_profiles()

    def test_process_dns_overrides_helper(self):
        self.common_test_process_dns_overrides_helper()

    def test_update_agentpool_profile_preview(self):
        import inspect

        from azext_aks_preview.custom import aks_agentpool_update

        optional_params = {}
        positional_params = []
        for _, v in inspect.signature(aks_agentpool_update).parameters.items():
            if v.default != v.empty:
                optional_params[v.name] = v.default
            else:
                positional_params.append(v.name)
        ground_truth_positional_params = [
            "cmd",
            "client",
            "resource_group_name",
            "cluster_name",
            "nodepool_name",
        ]
        self.assertEqual(positional_params, ground_truth_positional_params)
        self.assertIn("zones", optional_params)
        self.assertIsNone(optional_params["zones"])

        # prepare a dictionary of default parameters
        raw_param_dict = {
            "resource_group_name": "test_rg_name",
            "cluster_name": "test_cluster_name",
            "nodepool_name": "test_nodepool_name",
        }
        raw_param_dict.update(optional_params)

        # default value in `aks nodepool update`
        dec_1 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            raw_param_dict,
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        self.client.get = Mock(
            return_value=self.create_initialized_agentpool_instance(
                nodepool_name="test_nodepool_name"
            )
        )
        dec_agentpool_1 = dec_1.update_agentpool_profile_preview()
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            nodepool_name="test_nodepool_name",
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

        dec_1.context.raw_param.print_usage_statistics()


class AKSPreviewAgentPoolUpdateDecoratorManagedClusterModeTestCase(
    AKSPreviewAgentPoolUpdateDecoratorCommonTestCase
):
    def setUp(self):
        # manually register CUSTOM_MGMT_AKS_PREVIEW
        register_aks_preview_resource_type()
        self.cli_ctx = MockCLI()
        self.cmd = MockCmd(self.cli_ctx)
        self.resource_type = CUSTOM_MGMT_AKS_PREVIEW
        self.agentpool_decorator_mode = AgentPoolDecoratorMode.MANAGED_CLUSTER
        self.models = AKSPreviewAgentPoolModels(
            self.cmd, self.resource_type, self.agentpool_decorator_mode
        )
        self.client = MockClient()

    def test_update_artifact_streaming(self):
        self.common_update_artifact_streaming()

    def test_update_managed_dranet(self):
        self.common_update_managed_dranet()

    def test_update_managed_gpu(self):
        self.common_update_managed_gpu()

    def test_update_secure_boot(self):
        self.common_update_secure_boot()

    def test_update_vtpm(self):
        self.common_update_vtpm()

    def test_update_fips_image(self):
        self.common_update_fips_image()

    def test_update_vm_size(self):
        self.common_update_vm_size()

    def test_update_zones(self):
        self.common_update_zones()

    def test_update_upgrade_strategy(self):
        self.common_update_upgrade_strategy()

    def test_update_blue_green_upgrade_settings(self):
        self.common_update_blue_green_upgrade_settings()

    def test_update_upgrade_gate_settings(self):
        # the cluster-level flag must not be applied to agent pools in managed cluster mode
        dec_1 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            {"disable_upgrade_gate": True},
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpool_1 = self.create_initialized_agentpool_instance(
            upgrade_settings=self.models.AgentPoolUpgradeSettings(
                upgrade_gate_settings=self.models.UpgradeGateSettings(enabled=True),
            )
        )
        dec_1.context.attach_agentpool(agentpool_1)
        dec_agentpool_1 = dec_1.update_upgrade_gate_settings(agentpool_1)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            upgrade_settings=self.models.AgentPoolUpgradeSettings(
                upgrade_gate_settings=self.models.UpgradeGateSettings(enabled=True),
            )
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

    def test_update_localdns_profile(self):
        self.common_update_localdns_profile()

    def test_process_dns_overrides_helper(self):
        self.common_test_process_dns_overrides_helper()

    def test_update_gpu_profile(self):
        self.common_update_gpu_profile()

    def test_update_gpu_mig_profiles(self):
        self.common_update_gpu_mig_profiles()

    def test_update_agentpool_profile_preview(self):
        import inspect

        from azure.cli.command_modules.acs.custom import aks_update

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
            "name": "test_cluster_name",
        }
        raw_param_dict.update(optional_params)

        # default value in `aks nodepool update`
        dec_1 = AKSPreviewAgentPoolUpdateDecorator(
            self.cmd,
            self.client,
            raw_param_dict,
            self.resource_type,
            self.agentpool_decorator_mode,
        )
        agentpools = [
            self.create_initialized_agentpool_instance(nodepool_name="test_nodepool_1"),
            self.create_initialized_agentpool_instance(nodepool_name="test_nodepool_2"),
        ]
        dec_agentpool_1 = dec_1.update_agentpool_profile_preview(agentpools)
        ground_truth_agentpool_1 = self.create_initialized_agentpool_instance(
            nodepool_name="test_nodepool_1",
        )
        self.assertEqual(dec_agentpool_1, ground_truth_agentpool_1)

        dec_1.context.raw_param.print_usage_statistics()


if __name__ == "__main__":
    unittest.main()
