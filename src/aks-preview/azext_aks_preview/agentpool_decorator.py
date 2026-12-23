# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import base64
import os
from azure.cli.core.util import get_file_json
from types import SimpleNamespace
from typing import Dict, TypeVar, Union, List, Tuple

from azure.cli.command_modules.acs._consts import AgentPoolDecoratorMode, DecoratorMode, DecoratorEarlyExitException
from azure.cli.command_modules.acs.agentpool_decorator import (
    AKSAgentPoolAddDecorator,
    AKSAgentPoolContext,
    AKSAgentPoolModels,
    AKSAgentPoolParamDict,
    AKSAgentPoolUpdateDecorator,
)
from azure.cli.core.azclierror import (
    CLIInternalError,
    InvalidArgumentValueError,
    MutuallyExclusiveArgumentError,
    ArgumentUsageError,
)
from azure.cli.core.commands import AzCliCommand
from azure.cli.core.profiles import ResourceType
from azure.cli.core.util import (
    read_file_content,
    sdk_no_wait,
    shell_safe_json_parse,
)
from azure.core import MatchConditions
from knack.log import get_logger
from knack.prompting import prompt_y_n

from azext_aks_preview._client_factory import cf_agent_pools
from azext_aks_preview._consts import (
    CONST_WORKLOAD_RUNTIME_OCI_CONTAINER,
    CONST_VIRTUAL_MACHINE_SCALE_SETS,
    CONST_AVAILABILITY_SET,
    CONST_VIRTUAL_MACHINES,
    CONST_FLEX_NODES,
    CONST_DEFAULT_NODE_VM_SIZE,
    CONST_DEFAULT_WINDOWS_NODE_VM_SIZE,
    CONST_DEFAULT_VMS_VM_SIZE,
    CONST_DEFAULT_WINDOWS_VMS_VM_SIZE,
    CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC,
    CONST_SSH_ACCESS_LOCALUSER,
    CONST_GPU_DRIVER_INSTALL,
    CONST_GPU_DRIVER_NONE,
    CONST_GPU_MANAGEMENT_MODE_MANAGED,
    CONST_GPU_MANAGEMENT_MODE_UNMANAGED,
    CONST_MANAGED_GPU_DRIVER_MODE_DEVICE_PLUGIN,
    CONST_NODEPOOL_MODE_MANAGEDSYSTEM,
    CONST_NODEPOOL_MODE_MACHINES,
    CONST_OS_SKU_WINDOWS2025,
)
from azext_aks_preview._helpers import (
    get_nodepool_snapshot_by_snapshot_id,
    filter_hard_taints,
    process_dns_overrides,
    validate_flexnodes_options,
    reset_agentpool_to_name_and_mode,
)

logger = get_logger(__name__)


def _get_etag_match_condition(if_match, if_none_match):
    """Convert if_match/if_none_match to etag/match_condition for the new SDK."""
    if if_match is not None:
        return if_match, MatchConditions.IfNotModified
    if if_none_match is not None:
        return if_none_match, MatchConditions.IfMissing
    return None, None


# type variables
AgentPool = TypeVar("AgentPool")
AgentPoolsOperations = TypeVar("AgentPoolsOperations")
PortRange = TypeVar("PortRange")
IPTag = TypeVar("IPTag")


# pylint: disable=too-few-public-methods
class AKSPreviewAgentPoolModels(AKSAgentPoolModels):
    """Store the models used in aks agentpool series of commands.

    The api version of the class corresponding to a model is determined by resource_type.
    """


# pylint: disable=too-many-public-methods
class AKSPreviewAgentPoolContext(AKSAgentPoolContext):
    def __init__(
        self,
        cmd: AzCliCommand,
        raw_parameters: AKSAgentPoolParamDict,
        models: AKSAgentPoolModels,
        decorator_mode: DecoratorMode,
        agentpool_decorator_mode: AgentPoolDecoratorMode,
    ):
        super().__init__(cmd, raw_parameters, models, decorator_mode, agentpool_decorator_mode)
        # used to store external functions
        self.__external_functions = None

    @property
    def external_functions(self) -> SimpleNamespace:
        if self.__external_functions is None:
            external_functions = vars(super().external_functions)
            external_functions["cf_agent_pools"] = cf_agent_pools
            external_functions["get_snapshot_by_snapshot_id"] = get_nodepool_snapshot_by_snapshot_id
            self.__external_functions = SimpleNamespace(**external_functions)
        return self.__external_functions

    def get_vm_set_type(self) -> str:
        """Obtain the value of vm_set_type, default value is CONST_VIRTUAL_MACHINE_SCALE_SETS.
        :return: string
        """
        # read the original value passed by the command
        vm_set_type = self.raw_param.get("vm_set_type")
        if vm_set_type is None:
            if self.raw_param.get("vm_sizes") is None:
                vm_set_type = CONST_VIRTUAL_MACHINE_SCALE_SETS
            else:
                vm_set_type = CONST_VIRTUAL_MACHINES
        else:
            if vm_set_type.lower() != CONST_VIRTUAL_MACHINES.lower() and self.raw_param.get("vm_sizes") is not None:
                raise InvalidArgumentValueError(
                    "--vm-sizes can only be used with --vm-set-type VirtualMachines(Preview)"
                )
        # try to read the property value corresponding to the parameter from the `agentpool` object
        if self.agentpool_decorator_mode == AgentPoolDecoratorMode.MANAGED_CLUSTER:
            if self.agentpool and self.agentpool.type is not None:
                vm_set_type = self.agentpool.type
        else:
            if self.agentpool and self.agentpool.type_properties_type is not None:
                vm_set_type = self.agentpool.type_properties_type

        # normalize
        if vm_set_type.lower() == CONST_VIRTUAL_MACHINE_SCALE_SETS.lower():
            vm_set_type = CONST_VIRTUAL_MACHINE_SCALE_SETS
        elif vm_set_type.lower() == CONST_AVAILABILITY_SET.lower():
            vm_set_type = CONST_AVAILABILITY_SET
        elif vm_set_type.lower() == CONST_VIRTUAL_MACHINES.lower():
            vm_set_type = CONST_VIRTUAL_MACHINES
        elif vm_set_type.lower() == CONST_FLEX_NODES.lower():
            vm_set_type = CONST_FLEX_NODES
        else:
            raise InvalidArgumentValueError(
                "--vm-set-type can only be VirtualMachineScaleSets, AvailabilitySet, "
                "VirtualMachines(Preview) or FlexNodes(Preview)"
            )
        # this parameter does not need validation
        return vm_set_type

    def get_node_vm_size(self) -> str:
        """Obtain the value of node_vm_size.

        :return: string
        """
        return self._get_node_vm_size(read_only=False)

    def _get_node_vm_size(self, read_only: bool = False) -> str:
        """Internal function to dynamically obtain the value of node_vm_size according to the context.

        If snapshot_id is specified, dynamic completion will be triggerd, and will try to get the corresponding value
        from the Snapshot. When determining the value of the parameter, obtaining from `agentpool` takes precedence over
        user's explicit input over snapshot over default vaule.

        :return: string
        """
        # read the original value passed by the command
        raw_value = self.raw_param.get("node_vm_size")
        # try to read the property value corresponding to the parameter from the `agentpool` object
        value_obtained_from_agentpool = None
        if self.agentpool:
            value_obtained_from_agentpool = self.agentpool.vm_size
        # try to retrieve the value from snapshot
        value_obtained_from_snapshot = None
        # skip dynamic completion if read_only is specified
        if not read_only:
            snapshot = self.get_snapshot()
            if snapshot:
                value_obtained_from_snapshot = snapshot.vm_size

        # set default value
        if value_obtained_from_agentpool is not None:
            node_vm_size = value_obtained_from_agentpool
        elif raw_value is not None:
            node_vm_size = raw_value
        elif not read_only and value_obtained_from_snapshot is not None:
            node_vm_size = value_obtained_from_snapshot
        else:
            if self.get_os_type().lower() == "windows":
                node_vm_size = CONST_DEFAULT_WINDOWS_NODE_VM_SIZE
            else:
                node_vm_size = CONST_DEFAULT_NODE_VM_SIZE
                sku = self.raw_param.get("sku")
                # if --node-vm-size is not specified, but --sku automatic is explicitly specified
                if sku is not None and sku == "automatic":
                    node_vm_size = ""

        # this parameter does not need validation
        return node_vm_size

    def get_crg_id(self) -> Union[str, None]:
        """Obtain the value of crg_id.

        :return: string or None
        """
        # read the original value passed by the command
        crg_id = self.raw_param.get("crg_id")
        # try to read the property value corresponding to the parameter from the `agentpool` object
        if (
            self.agentpool and
            self.agentpool.capacity_reservation_group_id is not None
        ):
            crg_id = self.agentpool.capacity_reservation_group_id

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return crg_id

    def get_message_of_the_day(self) -> Union[str, None]:
        """Obtain the value of message_of_the_day.

        :return: string or None
        """
        # read the original value passed by the command
        message_of_the_day = None
        message_of_the_day_file_path = self.raw_param.get("message_of_the_day")

        if message_of_the_day_file_path:
            if not os.path.isfile(message_of_the_day_file_path):
                raise InvalidArgumentValueError(
                    f"{message_of_the_day_file_path} is not valid file, or not accessable."
                )
            message_of_the_day = read_file_content(
                message_of_the_day_file_path)
            message_of_the_day = base64.b64encode(
                bytes(message_of_the_day, 'ascii')).decode('ascii')

        # try to read the property value corresponding to the parameter from the `mc` object
        if self.agentpool and self.agentpool.message_of_the_day is not None:
            message_of_the_day = self.agentpool.message_of_the_day

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return message_of_the_day

    def get_workload_runtime(self) -> Union[str, None]:
        """Obtain the value of workload_runtime, default value is CONST_WORKLOAD_RUNTIME_OCI_CONTAINER.

        :return: string or None
        """
        # read the original value passed by the command
        workload_runtime = self.raw_param.get("workload_runtime", CONST_WORKLOAD_RUNTIME_OCI_CONTAINER)
        # try to read the property value corresponding to the parameter from the `mc` object
        if self.agentpool and self.agentpool.workload_runtime is not None:
            workload_runtime = self.agentpool.workload_runtime

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return workload_runtime

    def _get_disable_windows_outbound_nat(self) -> bool:
        """Internal function to obtain the value of disable_windows_outbound_nat.

        :return: bool
        """
        # read the original value passed by the command
        disable_windows_outbound_nat = self.raw_param.get("disable_windows_outbound_nat")
        # In create mode, try to read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                hasattr(self.agentpool, "windows_profile") and
                self.agentpool.windows_profile and
                self.agentpool.windows_profile.disable_outbound_nat is not None
            ):
                disable_windows_outbound_nat = self.agentpool.windows_profile.disable_outbound_nat

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return disable_windows_outbound_nat

    def get_disable_windows_outbound_nat(self) -> bool:
        """Obtain the value of disable_windows_outbound_nat.

        :return: bool
        """
        return self._get_disable_windows_outbound_nat()

    def get_asg_ids(self) -> Union[List[str], None]:
        if self.agentpool_decorator_mode == AgentPoolDecoratorMode.MANAGED_CLUSTER:
            asg_ids = self.raw_param.get('nodepool_asg_ids')
        else:
            asg_ids = self.raw_param.get('asg_ids')

        if asg_ids is None:
            return None
        if asg_ids == '':
            return []

        return asg_ids.split(',')

    def get_allowed_host_ports(self) -> Union[List[PortRange], None]:
        if self.agentpool_decorator_mode == AgentPoolDecoratorMode.MANAGED_CLUSTER:
            ports = self.raw_param.get('nodepool_allowed_host_ports')
        else:
            ports = self.raw_param.get('allowed_host_ports')

        if ports is None:
            return None
        if ports == '':
            return []

        ports = ports.split(',')
        port_ranges = []
        import re
        regex = re.compile(r'^((\d+)|((\d+)-(\d+)))/(tcp|udp)$')
        for port in ports:
            r = regex.findall(port)
            if r[0][1] != '':
                # single port
                port_start, port_end = int(r[0][1]), int(r[0][1])
            else:
                # port range
                port_start, port_end = int(r[0][3]), int(r[0][4])
            port_ranges.append(self.models.PortRange(
                port_start=port_start,
                port_end=port_end,
                protocol=r[0][5].upper(),
            ))
        return port_ranges

    def get_enable_managed_dranet(self) -> bool:
        """Obtain the value of enable_managed_dranet."""
        return self.raw_param.get("enable_managed_dranet")

    def get_ip_tags(self) -> Union[List[IPTag], None]:
        ip_tags = self.raw_param.get("node_public_ip_tags")
        res = []
        if ip_tags:
            for k, v in ip_tags.items():
                res.append(self.models.IPTag(
                    ip_tag_type=k,
                    tag=v,
                ))
        return res

    def get_node_public_ip_prefix_ids(self) -> Union[List[str], None]:
        """Obtain the value of node_public_ip_prefix_ids.

        Parse the comma-separated string into a list of resource IDs.

        :return: list of strings or None
        """
        node_public_ip_prefix_ids = self.raw_param.get("node_public_ip_prefix_ids")
        if node_public_ip_prefix_ids is None:
            return None
        if isinstance(node_public_ip_prefix_ids, str):
            parsed = [x.strip() for x in node_public_ip_prefix_ids.split(",") if x.strip()]
            if not parsed:
                raise InvalidArgumentValueError(
                    "--node-public-ip-prefix-ids must contain at least one public IP prefix resource ID."
                )
            return parsed
        if isinstance(node_public_ip_prefix_ids, list) and not node_public_ip_prefix_ids:
            raise InvalidArgumentValueError(
                "--node-public-ip-prefix-ids must contain at least one public IP prefix resource ID."
            )
        return node_public_ip_prefix_ids

    def get_node_taints(self) -> Union[List[str], None]:
        """Obtain the value of node_taints.

        :return: empty list, list of strings or None
        """
        # read the original value passed by the command
        if self.agentpool_decorator_mode == AgentPoolDecoratorMode.MANAGED_CLUSTER:
            node_taints = self.raw_param.get("nodepool_taints")
        else:
            node_taints = self.raw_param.get("node_taints")
        # normalize, default is an empty list
        if node_taints is not None:
            node_taints = [x.strip() for x in (node_taints.split(",") if node_taints else [])]
        # keep None as None for update mode
        if node_taints is None and self.decorator_mode == DecoratorMode.CREATE:
            node_taints = []

        # In create mode, try to read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if self.agentpool and self.agentpool.node_taints is not None:
                node_taints = self.agentpool.node_taints

        # this parameter does not need validation
        return node_taints

    def get_node_initialization_taints(self) -> Union[List[str], None]:
        """Obtain the value of node_initialization_taints.

        :return: empty list, list of strings or None
        """
        # read the original value passed by the command
        node_init_taints = self.raw_param.get("nodepool_initialization_taints")
        # normalize, default is an empty list
        if node_init_taints is not None:
            node_init_taints = [x.strip() for x in (node_init_taints.split(",") if node_init_taints else [""])]
        # keep None as None for update mode
        if node_init_taints is None and self.decorator_mode == DecoratorMode.CREATE:
            node_init_taints = []

        # In create mode, try to read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if self.agentpool and self.agentpool.node_initialization_taints is not None:
                node_init_taints = self.agentpool.node_initialization_taints

        # this parameter does not need validation
        return node_init_taints

    def get_drain_timeout(self):
        """Obtain the value of drain_timeout.

        :return: int
        """
        # read the original value passed by the command
        drain_timeout = self.raw_param.get("drain_timeout")
        # In create mode, try to read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                self.agentpool.upgrade_settings and
                self.agentpool.upgrade_settings.drain_timeout_in_minutes is not None
            ):
                drain_timeout = self.agentpool.upgrade_settings.drain_timeout_in_minutes

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return drain_timeout

    def get_node_soak_duration(self):
        """Obtain the value of node_soak_duration.

        :return: int
        """
        # read the original value passed by the command
        node_soak_duration = self.raw_param.get("node_soak_duration")
        # In create mode, try to read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                self.agentpool.upgrade_settings and
                self.agentpool.upgrade_settings.node_soak_duration_in_minutes is not None
            ):
                node_soak_duration = self.agentpool.upgrade_settings.node_soak_duration_in_minutes

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return node_soak_duration

    def get_undrainable_node_behavior(self) -> str:
        """Obtain the value of undrainable_node_behavior.

        :return: string
        """
        # read the original value passed by the command
        undrainable_node_behavior = self.raw_param.get("undrainable_node_behavior")
        # In create mode, try to read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                self.agentpool.upgrade_settings and
                self.agentpool.upgrade_settings.undrainable_node_behavior is not None
            ):
                undrainable_node_behavior = self.agentpool.upgrade_settings.undrainable_node_behavior

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return undrainable_node_behavior

    def get_upgrade_strategy(self) -> Union[str, None]:
        """Obtain the value of upgrade_strategy.

        :return: string or None
        """
        # read the original value passed by the command
        upgrade_strategy = self.raw_param.get("upgrade_strategy")
        # In create mode, try to read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                self.agentpool.upgrade_strategy is not None
            ):
                upgrade_strategy = self.agentpool.upgrade_strategy

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return upgrade_strategy

    def get_drain_batch_size(self) -> Union[str, None]:
        """Obtain the value of drain_batch_size.

        :return: string or None
        """
        # read the original value passed by the command
        drain_batch_size = self.raw_param.get("drain_batch_size")
        # In create mode, try to read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                self.agentpool.upgrade_settings_blue_green is not None and
                self.agentpool.upgrade_settings_blue_green.drain_batch_size is not None
            ):
                drain_batch_size = self.agentpool.upgrade_settings_blue_green.drain_batch_size

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return drain_batch_size

    def get_drain_timeout_bg(self) -> Union[int, None]:
        """Obtain the value of drain_timeout_bg.

        :return: int or None
        """
        # read the original value passed by the command
        drain_timeout_bg = self.raw_param.get("drain_timeout_bg")
        # In create mode, try to read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                self.agentpool.upgrade_settings_blue_green is not None and
                self.agentpool.upgrade_settings_blue_green.drain_timeout_in_minutes is not None
            ):
                drain_timeout_bg = self.agentpool.upgrade_settings_blue_green.drain_timeout_in_minutes

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return drain_timeout_bg

    def get_batch_soak_duration(self) -> Union[int, None]:
        """Obtain the value of batch_soak_duration.

        :return: int or None
        """
        # read the original value passed by the command
        batch_soak_duration = self.raw_param.get("batch_soak_duration")
        # In create mode, try to read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                self.agentpool.upgrade_settings_blue_green is not None and
                self.agentpool.upgrade_settings_blue_green.batch_soak_duration_in_minutes is not None
            ):
                batch_soak_duration = self.agentpool.upgrade_settings_blue_green.batch_soak_duration_in_minutes

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return batch_soak_duration

    def get_final_soak_duration(self) -> Union[int, None]:
        """Obtain the value of final_soak_duration.

        :return: int or None
        """
        # read the original value passed by the command
        final_soak_duration = self.raw_param.get("final_soak_duration")
        # In create mode, try to read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                self.agentpool.upgrade_settings_blue_green is not None and
                self.agentpool.upgrade_settings_blue_green.final_soak_duration_in_minutes is not None
            ):
                final_soak_duration = self.agentpool.upgrade_settings_blue_green.final_soak_duration_in_minutes

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return final_soak_duration

    def get_max_unavailable(self) -> str:
        """Obtain the value of max_unavailable.

        :return: string
        """
        # read the original value passed by the command
        max_unavailable = self.raw_param.get("max_unavailable")
        # In create mode, try to read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                self.agentpool.upgrade_settings and
                self.agentpool.upgrade_settings.max_unavailable is not None
            ):
                max_unavailable = self.agentpool.upgrade_settings.max_unavailable

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return max_unavailable

    def get_max_blocked_nodes(self) -> str:
        """Obtain the value of max_blocked_nodes.

        :return: string
        """
        # read the original value passed by the command
        max_blocked_nodes = self.raw_param.get("max_blocked_nodes")
        # In create mode, try to read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                self.agentpool.upgrade_settings and
                self.agentpool.upgrade_settings.max_blocked_nodes is not None
            ):
                max_blocked_nodes = self.agentpool.upgrade_settings.max_blocked_nodes

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return max_blocked_nodes

    def get_upgrade_gate_enabled(self) -> Union[bool, None]:
        """Obtain the agent pool upgrade gate setting from --enable-upgrade-gate / --disable-upgrade-gate.

        Only applies to standalone agent pool commands; in managed cluster mode (e.g. `az aks create`), the flags
        target the cluster-level setting and the server defaults new pools accordingly.

        :return: True if enabling, False if disabling, None if neither flag is specified
        """
        if self.agentpool_decorator_mode != AgentPoolDecoratorMode.STANDALONE:
            return None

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

    def get_enable_artifact_streaming(self) -> bool:
        """Obtain the value of enable_artifact_streaming.
        :return: bool
        """

        # read the original value passed by the command
        enable_artifact_streaming = self.raw_param.get("enable_artifact_streaming")
        # In create mode, try to read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                self.agentpool.artifact_streaming_profile is not None and
                self.agentpool.artifact_streaming_profile.enabled is not None
            ):
                enable_artifact_streaming = self.agentpool.artifact_streaming_profile.enabled

        if enable_artifact_streaming and self.get_disable_artifact_streaming():
            raise MutuallyExclusiveArgumentError(
                'Cannot specify both --enable-artifact-streaming and --disable-artifact-streaming.'
            )
        return enable_artifact_streaming

    def get_enable_os_disk_full_caching(self) -> bool:
        """Obtain the value of enable_os_disk_full_caching.
        :return: bool
        """
        enable_os_disk_full_caching = self.raw_param.get("enable_os_disk_full_caching")
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                self.agentpool.enable_os_disk_full_caching is not None
            ):
                enable_os_disk_full_caching = self.agentpool.enable_os_disk_full_caching
        return enable_os_disk_full_caching

    def get_enable_managed_gpu(self) -> Union[bool, None]:
        """Obtain the value of enable_managed_gpu.
        :return: bool
        """

        # read the original value passed by the command
        enable_managed_gpu = self.raw_param.get("enable_managed_gpu")

        # In create mode, try to read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                self.agentpool.gpu_profile is not None and
                self.agentpool.gpu_profile.nvidia is not None and
                self.agentpool.gpu_profile.nvidia.management_mode is not None
            ):
                enable_managed_gpu = (
                    self.agentpool.gpu_profile.nvidia.management_mode == CONST_GPU_MANAGEMENT_MODE_MANAGED
                )
        return enable_managed_gpu

    def get_managed_gpu_driver_mode(self) -> Union[str, None]:
        """Obtain the value of managed_gpu_driver_mode."""
        managed_gpu_driver_mode = self.raw_param.get("managed_gpu_driver_mode")
        enable_managed_gpu = self.get_enable_managed_gpu()

        if managed_gpu_driver_mode is not None and enable_managed_gpu is not True:
            raise ArgumentUsageError(
                "--managed-gpu-driver-mode requires --enable-managed-gpu to be set to true."
            )

        if managed_gpu_driver_mode is None and enable_managed_gpu is True:
            managed_gpu_driver_mode = CONST_MANAGED_GPU_DRIVER_MODE_DEVICE_PLUGIN

        return managed_gpu_driver_mode

    def get_disable_artifact_streaming(self) -> bool:
        """Obtain the value of disable_artifact_streaming.
        :return: bool
        """

        return self.raw_param.get("disable_artifact_streaming")

    def get_pod_ip_allocation_mode(self: bool = False) -> Union[str, None]:
        """Get the value of pod_ip_allocation_mode.
        :return: str or None
        """

        # Get the value of pod_ip_allocation_mode from the raw parameters provided by the user
        pod_ip_allocation_mode = self.raw_param.get("pod_ip_allocation_mode")
        # In create mode, try to read the property value corresponding to the parameter from the `agentpool` object
        # if it exists and user has not provided any value in raw parameters
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                pod_ip_allocation_mode and
                self.agentpool and
                self.agentpool.pod_ip_allocation_mode is not None
            ):
                pod_ip_allocation_mode = self.agentpool.pod_ip_allocation_mode

        return pod_ip_allocation_mode

    def get_ssh_access(self) -> Union[str, None]:
        """Obtain the value of ssh_access.
        """
        return self.raw_param.get("ssh_access")

    def get_sku_name(self) -> str:
        return self.raw_param.get("sku")

    def get_yes(self) -> bool:
        """Obtain the value of yes.

        Note: yes will not be decorated into the `agentpool` object.

        :return: bool
        """
        # read the original value passed by the command
        yes = self.raw_param.get("yes")

        # this parameter does not need dynamic completion
        # this parameter does not need validation
        return yes

    def _get_os_sku(self, read_only: bool = False) -> Union[str, None]:
        """Internal function to dynamically obtain the value of os_sku according to the context.
        Note: Overwritten in aks-preview to support being updated.
        If snapshot_id is specified, dynamic completion will be triggerd, and will try to get the corresponding value
        from the Snapshot. When determining the value of the parameter, obtaining from `agentpool` takes precedence over
        user's explicit input over snapshot over default vaule.
        :return: string or None
        """
        # read the original value passed by the command
        raw_value = self.raw_param.get("os_sku")
        # try to read the property value corresponding to the parameter from the `agentpool` object
        value_obtained_from_agentpool = None
        if self.agentpool and hasattr(self.agentpool, "os_sku"):    # backward compatibility
            value_obtained_from_agentpool = self.agentpool.os_sku
        # try to retrieve the value from snapshot
        value_obtained_from_snapshot = None
        # skip dynamic completion if read_only is specified
        if not read_only:
            snapshot = self.get_snapshot()
            if snapshot:
                value_obtained_from_snapshot = snapshot.os_sku

        # set default value
        if self.decorator_mode == DecoratorMode.CREATE and value_obtained_from_agentpool is not None:
            os_sku = value_obtained_from_agentpool
        elif raw_value is not None:
            os_sku = raw_value
        elif not read_only and value_obtained_from_snapshot is not None:
            os_sku = value_obtained_from_snapshot
        else:
            os_sku = raw_value
        # this parameter does not need validation
        return os_sku

    def get_skip_gpu_driver_install(self) -> bool:
        """Obtain the value of skip_gpu_driver_install.
        :return: bool
        """

        # read the original value passed by the command
        skip_gpu_driver_install = self.raw_param.get("skip_gpu_driver_install")
        # In create mode, try to read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                self.agentpool.gpu_profile is not None and
                self.agentpool.gpu_profile.driver is not None and
                self.agentpool.gpu_profile.driver.lower() == CONST_GPU_DRIVER_NONE.lower()
            ):
                skip_gpu_driver_install = True

        return skip_gpu_driver_install

    def _get_gpu_driver(self) -> Union[str, None]:
        """Obtain the value of gpu_driver.

        :return: string
        """
        # read the original value passed by the command
        gpu_driver = self.raw_param.get("gpu_driver")
        if gpu_driver is not None and gpu_driver.lower() == CONST_GPU_DRIVER_NONE.lower():
            if (
                self.raw_param.get("enable_managed_gpu") is True or
                self.raw_param.get("gpu_mig_strategy") is not None or
                self.raw_param.get("gpu_mig_profiles") is not None
            ):
                raise MutuallyExclusiveArgumentError(
                    "--gpu-driver None cannot be used with --enable-managed-gpu true, "
                    "--gpu-mig-strategy or --gpu-mig-profiles. Managed GPU and MIG require "
                    "AKS driver installation. Omit --gpu-driver or use --gpu-driver Install."
                )

        # In create mode, try to read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                hasattr(self.agentpool, "gpu_profile") and      # backward compatibility
                self.agentpool.gpu_profile and
                self.agentpool.gpu_profile.driver is not None
            ):
                gpu_driver = self.agentpool.gpu_profile.driver

        # this parameter does not need dynamic completion
        return gpu_driver

    def get_gpu_driver(self) -> Union[str, None]:
        """Obtain the value of gpu_driver.

        :return: string or None
        """
        return self._get_gpu_driver()

    def get_driver_type(self) -> Union[str, None]:
        """Obtain the value of driver_type.
        :return: str or None
        """
        # read the original value passed by the command
        driver_type = self.raw_param.get("driver_type")

        # In create mode, try to read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                self.agentpool.gpu_profile is not None and
                self.agentpool.gpu_profile.driver_type is not None
            ):
                driver_type = self.agentpool.gpu_profile.driver_type

        return driver_type

    def get_gpu_mig_strategy(self) -> Union[str, None]:
        """Obtain the value of gpu_mig_strategy.
        :return: str or None
        """
        # read the original value passed by the command
        gpu_mig_strategy = self.raw_param.get("gpu_mig_strategy")

        # In create mode, try to read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                self.agentpool.gpu_profile is not None and
                self.agentpool.gpu_profile.nvidia is not None and
                self.agentpool.gpu_profile.nvidia.mig_strategy is not None
            ):
                gpu_mig_strategy = self.agentpool.gpu_profile.nvidia.mig_strategy

        return gpu_mig_strategy

    def get_gpu_mig_profiles(self) -> Union[List[str], None]:
        """Obtain the value of gpu_mig_profiles.
        :return: list of strings or None
        """
        gpu_mig_profiles = self.raw_param.get("gpu_mig_profiles")

        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                self.agentpool.gpu_profile is not None and
                self.agentpool.gpu_profile.nvidia is not None and
                self.agentpool.gpu_profile.nvidia.mig_profiles is not None
            ):
                gpu_mig_profiles = self.agentpool.gpu_profile.nvidia.mig_profiles

        return gpu_mig_profiles

    def get_enable_secure_boot(self) -> bool:
        """Obtain the value of enable_secure_boot.
        :return: bool
        """
        # read the original value passed by the command
        enable_secure_boot = self.raw_param.get("enable_secure_boot")

        # In create mode, try and read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                self.agentpool.security_profile is not None and
                self.agentpool.security_profile.enable_secure_boot is not None
            ):
                enable_secure_boot = self.agentpool.security_profile.enable_secure_boot

        if enable_secure_boot and self.get_disable_secure_boot():
            raise MutuallyExclusiveArgumentError(
                'Cannot specify "--enable-secure-boot" and "--disable-secure-boot" at the same time'
            )

        return enable_secure_boot

    def get_disable_secure_boot(self) -> bool:
        """Obtain the value of disable_secure_boot.
        :return: bool
        """

        return self.raw_param.get("disable_secure_boot")

    def get_enable_vtpm(self) -> bool:
        """Obtain the value of enable_vtpm.
        :return: bool
        """
        # read the original value passed by the command
        enable_vtpm = self.raw_param.get("enable_vtpm")

        # In create mode, try and read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                self.agentpool.security_profile is not None and
                self.agentpool.security_profile.enable_vtpm is not None
            ):
                enable_vtpm = self.agentpool.security_profile.enable_vtpm

        if enable_vtpm and self.get_disable_vtpm():
            raise MutuallyExclusiveArgumentError(
                'Cannot specify "--enable-vtpm" and "--disable-vtpm" at the same time'
            )

        return enable_vtpm

    def get_disable_vtpm(self) -> bool:
        """Obtain the value of disable_vtpm.
        :return: bool
        """

        return self.raw_param.get("disable_vtpm")

    def get_if_match(self) -> str:
        """Obtain the value of if_match.

        :return: string
        """
        return self.raw_param.get("if_match")

    def get_if_none_match(self) -> str:
        """Obtain the value of if_none_match.

        :return: string
        """
        return self.raw_param.get("if_none_match")

    def get_prepared_image_specification_id(self) -> Union[str, None]:
        """Obtain the value of prepared_image_specification_id.
        :return: str or None
        """
        return self.raw_param.get('prepared_image_specification_id')

    def get_gateway_prefix_size(self) -> Union[int, None]:
        """Obtain the value of gateway_prefix_size.
        :return: int or None
        """
        return self.raw_param.get('gateway_prefix_size')

    def get_vm_sizes(self) -> List[str]:
        """Obtain the value of vm_sizes.
        :return: list of strings
        """
        raw_value = self.raw_param.get("vm_sizes")
        if raw_value is not None:
            vm_sizes = [x.strip() for x in raw_value.split(",")]
        else:
            vm_sizes = [self.get_node_vm_size()]
            # Populate default values if vm_sizes still empty
            if vm_sizes == [""]:
                if self.get_os_type().lower() == "windows":
                    vm_sizes = [CONST_DEFAULT_WINDOWS_VMS_VM_SIZE]
                else:
                    vm_sizes = [CONST_DEFAULT_VMS_VM_SIZE]
        return vm_sizes

    # Overrides azure-cli command to allow changes after create
    def get_enable_fips_image(self) -> bool:
        """Obtain the value of enable_fips_image, default value is False.

        :return: bool
        """

        # read the original value passed by the command
        enable_fips_image = self.raw_param.get("enable_fips_image", False)
        # In create mode, try and read the property value corresponding to the parameter from the `agentpool` object
        if self.decorator_mode == DecoratorMode.CREATE:
            if (
                self.agentpool and
                hasattr(self.agentpool, "enable_fips") and      # backward compatibility
                self.agentpool.enable_fips is not None
            ):
                enable_fips_image = self.agentpool.enable_fips
            # Windows2025 requires a FIPS-enabled OS image, so it cannot be disabled and is
            # always turned on for these node pools, regardless of what was passed in.
            elif self.get_os_sku() == CONST_OS_SKU_WINDOWS2025:
                if self.get_disable_fips_image():
                    raise ArgumentUsageError(
                        '"--disable-fips-image" cannot be used with "--os-sku Windows2025", '
                        "which requires a FIPS-enabled OS image."
                    )
                enable_fips_image = True

        # Verify both flags have not been set
        if enable_fips_image and self.get_disable_fips_image():
            raise MutuallyExclusiveArgumentError(
                'Cannot specify "--enable-fips-image" and "--disable-fips-image" at the same time'
            )

        return enable_fips_image

    def get_disable_fips_image(self) -> bool:
        """Obtain the value of disable_fips_image.
        :return: bool
        """
        # read the original value passed by the command
        return self.raw_param.get("disable_fips_image")

    def get_localdns_config(self):
        return self.raw_param.get("localdns_config")

    def get_localdns_profile(self):
        """
        Returns the local DNS profile dict if set, or None.
        Only supports loading from --localdns-config (JSON file).
        Assumes the input is always a string filename.
        """
        config = self.get_localdns_config()
        if config:
            if not isinstance(config, str) or not os.path.isfile(config):
                raise InvalidArgumentValueError(
                    f"{config} is not a valid file, or not accessible."
                )
            profile = get_file_json(config)
            if not isinstance(profile, dict):
                raise InvalidArgumentValueError(
                    f"Error reading local DNS config from {config}. "
                    "Please provide a valid JSON file."
                )
            return profile
        return None

    def get_secondary_network_interfaces(self):
        """Obtain the value of secondary_network_interfaces.

        Parse inline JSON or @file reference into a list of AgentPoolNetworkInterface models.
        """
        raw = self.raw_param.get("secondary_network_interfaces")
        if raw is None:
            return None
        if isinstance(raw, str):
            if raw.startswith("@"):
                data = get_file_json(raw[1:])
            else:
                data = shell_safe_json_parse(raw)
        else:
            data = raw
        if not isinstance(data, list):
            raise InvalidArgumentValueError(
                "--secondary-network-interfaces must be a JSON array."
            )
        result = []
        for idx, item in enumerate(data):
            if not isinstance(item, dict):
                raise InvalidArgumentValueError(
                    f"--secondary-network-interfaces: element at index {idx} "
                    f"must be a JSON object, got {type(item).__name__}."
                )
            public_ip_config = item.get("publicIPAddressConfiguration")
            if public_ip_config is not None:
                if not isinstance(public_ip_config, dict):
                    raise InvalidArgumentValueError(
                        "--secondary-network-interfaces: publicIPAddressConfiguration "
                        f"at index {idx} must be a JSON object."
                    )
                ip_tags = public_ip_config.get("ipTags")
                if ip_tags is not None:
                    if public_ip_config.get("publicIPPrefixID") is not None:
                        raise InvalidArgumentValueError(
                            "--secondary-network-interfaces: ipTags and publicIPPrefixID are mutually "
                            f"exclusive in publicIPAddressConfiguration at index {idx}."
                        )
                    if not isinstance(ip_tags, list):
                        raise InvalidArgumentValueError(
                            "--secondary-network-interfaces: ipTags in "
                            f"publicIPAddressConfiguration at index {idx} must be a JSON array."
                        )
                    for tag_idx, ip_tag in enumerate(ip_tags):
                        if not isinstance(ip_tag, dict):
                            raise InvalidArgumentValueError(
                                "--secondary-network-interfaces: ipTags element at index "
                                f"{tag_idx} in publicIPAddressConfiguration at index {idx} "
                                "must be a JSON object."
                            )
            result.append(self.models.AgentPoolNetworkInterface(
                type=item.get("type"),
                vnet_subnet_id=item.get("vnetSubnetId"),
                enable_accelerated_networking=item.get("enableAcceleratedNetworking"),
                public_ip_address_configuration=public_ip_config,
            ))
        return result

    def build_localdns_profile(self, agentpool: AgentPool) -> AgentPool:
        """Build local DNS profile for the AgentPool object if provided via --localdns-config."""
        localdns_profile = self.get_localdns_profile()
        kube_dns_overrides, vnet_dns_overrides = None, None

        if localdns_profile is not None:
            def find_keys_case_insensitive(dictionary, target_keys):
                """Find multiple keys case-insensitively and return a dict mapping target_key -> actual_key"""
                result = {}
                lowered_keys = {key.lower(): key for key in dictionary.keys()}
                for target_key in target_keys:
                    lowered_target = target_key.lower()
                    if lowered_target in lowered_keys:
                        result[target_key] = lowered_keys[lowered_target]
                    else:
                        result[target_key] = None
                return result

            def build_override(override_dict):
                if not isinstance(override_dict, dict):
                    raise InvalidArgumentValueError(
                        f"Expected a dictionary for DNS override settings,"
                        f" but got {type(override_dict).__name__}: {override_dict}"
                    )
                camel_to_snake_case = {
                    "queryLogging": "query_logging",
                    "protocol": "protocol",
                    "forwardDestination": "forward_destination",
                    "forwardPolicy": "forward_policy",
                    "maxConcurrent": "max_concurrent",
                    "cacheDurationInSeconds": "cache_duration_in_seconds",
                    "serveStaleDurationInSeconds": "serve_stale_duration_in_seconds",
                    "serveStale": "serve_stale",
                }
                valid_keys = set(camel_to_snake_case.values())
                filtered = {}
                for k, v in override_dict.items():
                    if k in camel_to_snake_case:
                        filtered[camel_to_snake_case[k]] = v
                    elif k in valid_keys:
                        filtered[k] = v
                return self.models.LocalDNSOverride(**filtered)

            # Build kubeDNSOverrides and vnetDNSOverrides from the localdns_profile
            key_mappings = find_keys_case_insensitive(localdns_profile, ["kubeDNSOverrides", "vnetDNSOverrides"])
            actual_kube_key = key_mappings["kubeDNSOverrides"]
            if actual_kube_key:
                logger.debug("Found kubeDNSOverrides key as: %s", actual_kube_key)
                kube_dns_overrides = {}
                process_dns_overrides(
                    localdns_profile.get(actual_kube_key),
                    kube_dns_overrides,
                    build_override
                )

            actual_vnet_key = key_mappings["vnetDNSOverrides"]
            if actual_vnet_key:
                logger.debug("Found vnetDNSOverrides key as: %s", actual_vnet_key)
                vnet_dns_overrides = {}
                process_dns_overrides(
                    localdns_profile.get(actual_vnet_key),
                    vnet_dns_overrides,
                    build_override
                )

            agentpool.local_dns_profile = self.models.LocalDNSProfile(
                mode=localdns_profile.get("mode"),
                kube_dns_overrides=kube_dns_overrides,
                vnet_dns_overrides=vnet_dns_overrides,
            )
        return agentpool

    def get_node_count_and_enable_cluster_autoscaler_min_max_count_vms(
        self,
    ) -> Tuple[int, bool, Union[int, None], Union[int, None]]:
        """Obtain the value of node_count, enable_cluster_autoscaler, min_count and max_count.

        This function will verify the parameters through function "__validate_counts_in_autoscaler" by default.

        This function is for Virtual Machines nodepool only.

        :return: a tuple containing four elements: node_count of int type, enable_cluster_autoscaler of bool type,
        min_count of int type or None and max_count of int type or None
        """
        # node_count
        # read the original value passed by the command
        node_count = self.raw_param.get("node_count")
        # enable_cluster_autoscaler
        # read the original value passed by the command
        enable_cluster_autoscaler = self.raw_param.get("enable_cluster_autoscaler", False)
        # min_count
        # read the original value passed by the command
        min_count = self.raw_param.get("min_count")
        # max_count
        # read the original value passed by the command
        max_count = self.raw_param.get("max_count")
        # try to read the property value corresponding to the parameter from the `agentpool` object

        # validation
        self._AKSAgentPoolContext__validate_counts_in_autoscaler(
            node_count,
            enable_cluster_autoscaler,
            min_count,
            max_count,
            mode=self.get_mode(),
            decorator_mode=DecoratorMode.CREATE,
        )
        return node_count, enable_cluster_autoscaler, min_count, max_count

    def get_node_count_from_vms_agentpool(
        self, agentpool: AgentPool
    ) -> Union[int, None]:
        """Get current node count for vms agentpool.

        :return: the node count of the vms agentpool
        """
        count = 0
        if agentpool.virtual_machine_nodes_status:
            for node_status in agentpool.virtual_machine_nodes_status:
                if node_status.count is not None:
                    count += node_status.count
        if count == 0:
            # If no node status is available, return None
            return None
        return count

    def get_update_enable_disable_cluster_autoscaler_and_min_max_count_vmsize_vms(
        self,
    ) -> Tuple[bool, bool, Union[int, None], Union[int, None], str]:
        """Obtain the value of enable_cluster_autoscaler, disable_cluster_autoscaler,
        min_count and max_count, and vm size.

        This function is for VMs agentpool only.

        This function will verify the parameters through function "__validate_counts_in_autoscaler"
        by default.
        If update_cluster_autoscaler is specified, an InvalidArgumentValueError will be raised directing
        users to use "az aks nodepool auto-scale update" instead.
        If enable_cluster_autoscaler is specified and autoscaler is already enabled in `ap`,
        it will output warning messages and exit with code 0.
        If disable_cluster_autoscaler is specified and autoscaler is not enabled in `ap`,
        it will output warning messages and exit with code 0.

        :return: a tuple containing five elements: enable_cluster_autoscaler of bool type,
        disable_cluster_autoscaler of bool type, min_count of int type or None, max_count of int type
        or None, and vm_size of str type
        """
        update_cluster_autoscaler = self.raw_param.get("update_cluster_autoscaler", False)

        # enable_cluster_autoscaler
        # read the original value passed by the command
        enable_cluster_autoscaler = self.raw_param.get("enable_cluster_autoscaler", False)

        # disable_cluster_autoscaler
        # read the original value passed by the command
        disable_cluster_autoscaler = self.raw_param.get("disable_cluster_autoscaler", False)

        # min_count
        # read the original value passed by the command
        min_count = self.raw_param.get("min_count")

        # max_count
        # read the original value passed by the command
        max_count = self.raw_param.get("max_count")

        # vm_size
        # read the original value passed by the command
        vm_size = self.raw_param.get("node_vm_size")

        # validation
        if self.agentpool_decorator_mode == AgentPoolDecoratorMode.MANAGED_CLUSTER:
            # For multi-agent pool, use the az aks nodepool command
            if (enable_cluster_autoscaler or update_cluster_autoscaler) and len(self._agentpools) > 1:
                raise ArgumentUsageError(
                    'There are more than one node pool in the cluster. Please use "az aks nodepool" command '
                    "to update per node pool auto scaler settings"
                )

        if enable_cluster_autoscaler + update_cluster_autoscaler + disable_cluster_autoscaler > 1:
            raise MutuallyExclusiveArgumentError(
                "Can only specify one of --enable-cluster-autoscaler, --update-cluster-autoscaler and "
                "--disable-cluster-autoscaler"
            )

        if update_cluster_autoscaler:
            raise InvalidArgumentValueError(
                "--update-cluster-autoscaler is not supported for VirtualMachines node pools.\n"
                'Please use "az aks nodepool auto-scale update" to update individual autoscale profiles.'
            )

        self._AKSAgentPoolContext__validate_counts_in_autoscaler(
            None,
            enable_cluster_autoscaler,
            min_count,
            max_count,
            mode=self.get_mode(),
            decorator_mode=DecoratorMode.UPDATE,
        )

        autoscale_profile = (
            self.agentpool.virtual_machines_profile
            and self.agentpool.virtual_machines_profile.scale
            and self.agentpool.virtual_machines_profile.scale.autoscale
        )

        manual_scale_profile = (
            self.agentpool.virtual_machines_profile
            and self.agentpool.virtual_machines_profile.scale
            and self.agentpool.virtual_machines_profile.scale.manual
        )

        # if enabling cluster autoscaler
        if enable_cluster_autoscaler:
            if autoscale_profile:
                logger.warning(
                    "Cluster autoscaler is already enabled for this node pool.\n"
                    'Please use "az aks nodepool auto-scale update" '
                    "to update individual autoscale profiles."
                )
                raise DecoratorEarlyExitException()

        # if disabling cluster autoscaler
        if disable_cluster_autoscaler and not autoscale_profile:
            logger.warning(
                "Cluster autoscaler is already disabled for this node pool."
            )
            raise DecoratorEarlyExitException()

        # if vm_size is not specified, use the size from the existing agentpool profile
        if vm_size is None:
            if autoscale_profile:
                vm_size = autoscale_profile[0].size

            if manual_scale_profile:
                vm_size = manual_scale_profile[0].size

        return (
            enable_cluster_autoscaler,
            disable_cluster_autoscaler,
            min_count,
            max_count,
            vm_size,
        )


class AKSPreviewAgentPoolAddDecorator(AKSAgentPoolAddDecorator):
    def __init__(
        self,
        cmd: AzCliCommand,
        client: AgentPoolsOperations,
        raw_parameters: Dict,
        resource_type: ResourceType,
        agentpool_decorator_mode: AgentPoolDecoratorMode,
    ):
        self.__raw_parameters = raw_parameters
        super().__init__(cmd, client, raw_parameters, resource_type, agentpool_decorator_mode)

    def init_models(self) -> None:
        """Initialize an AKSPreviewAgentPoolModels object to store the models.

        :return: None
        """
        self.models = AKSPreviewAgentPoolModels(self.cmd, self.resource_type, self.agentpool_decorator_mode)

    def init_context(self) -> None:
        """Initialize an AKSPreviewAgentPoolContext object to store the context in the process of assemble the
        AgentPool object.

        :return: None
        """
        self.context = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict(self.__raw_parameters),
            self.models,
            DecoratorMode.CREATE,
            self.agentpool_decorator_mode,
        )

    def _validate_flexnodes_add_options(self) -> None:
        if self.agentpool_decorator_mode != AgentPoolDecoratorMode.STANDALONE:
            return
        vm_set_type = self.__raw_parameters.get("vm_set_type")
        if not vm_set_type or vm_set_type.lower() != CONST_FLEX_NODES.lower():
            return
        if self.__raw_parameters.get("node_taints") == "":
            raise InvalidArgumentValueError(
                "--node-taints must contain at least one taint for FlexNodes pools."
            )
        validate_flexnodes_options(
            self.cmd,
            self.__raw_parameters,
            {
                "kubernetes_version": "--kubernetes-version",
                "labels": "--labels",
                "max_pods": "--max-pods",
                "max_unavailable": "--max-unavailable",
                "mode": "--mode",
                "node_taints": "--node-taints",
            },
        )

    def set_up_preview_vm_properties(self, agentpool: AgentPool) -> AgentPool:
        """Set up preview vm related properties for the AgentPool object.

        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        crg_id = self.context.get_crg_id()
        if crg_id is not None:
            agentpool.capacity_reservation_group_id = crg_id
        return agentpool

    def _keep_supported_flexnodes_properties(self, agentpool: AgentPool) -> AgentPool:
        """Keep only properties supported by FlexNodes pools and remove defaulted values."""
        supported_properties = {
            "name",
            "orchestrator_version",
            "max_pods",
            "mode",
            "node_labels",
            "node_taints",
            "type",
            "type_properties_type",
            "upgrade_settings",
        }
        properties = getattr(agentpool, "properties", None) or agentpool
        for property_name in properties._attr_to_rest_field:  # pylint: disable=protected-access
            if property_name not in supported_properties:
                setattr(agentpool, property_name, None)

        if self.__raw_parameters.get("node_taints") is None:
            agentpool.node_taints = None

        upgrade_settings = agentpool.upgrade_settings
        if upgrade_settings is not None:
            for property_name in upgrade_settings._attr_to_rest_field:  # pylint: disable=protected-access
                if property_name != "max_unavailable":
                    setattr(upgrade_settings, property_name, None)
            if not upgrade_settings.as_dict():
                agentpool.upgrade_settings = None
        return agentpool

    def set_up_motd(self, agentpool: AgentPool) -> AgentPool:
        """Set up message of the day for the AgentPool object.

        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        agentpool.message_of_the_day = self.context.get_message_of_the_day()
        return agentpool

    def set_up_gpu_properties(self, agentpool: AgentPool) -> AgentPool:
        """Set up gpu related properties for the AgentPool object.

        Note: Inherited and extended in aks-preview to set workload runtime.

        :return: the AgentPool object
        """
        agentpool = super().set_up_gpu_properties(agentpool)

        agentpool.workload_runtime = self.context.get_workload_runtime()
        return agentpool

    def set_up_agentpool_windows_profile(self, agentpool: AgentPool) -> AgentPool:
        """Set up windows profile for the AgentPool object.

        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        disable_windows_outbound_nat = self.context.get_disable_windows_outbound_nat()

        # Construct AgentPoolWindowsProfile if one of the fields has been set
        if disable_windows_outbound_nat:
            agentpool.windows_profile = self.models.AgentPoolWindowsProfile(  # pylint: disable=no-member
                disable_outbound_nat=disable_windows_outbound_nat
            )

        return agentpool

    def set_up_agentpool_network_profile(self, agentpool: AgentPool) -> AgentPool:
        self._ensure_agentpool(agentpool)

        asg_ids = self.context.get_asg_ids()
        allowed_host_ports = self.context.get_allowed_host_ports()
        agentpool.network_profile = self.models.AgentPoolNetworkProfile()  # pylint: disable=no-member
        if allowed_host_ports is not None:
            agentpool.network_profile.allowed_host_ports = allowed_host_ports
            agentpool.network_profile.application_security_groups = asg_ids

        ip_tags = self.context.get_ip_tags()
        if ip_tags:
            agentpool.network_profile.node_public_ip_tags = ip_tags

        node_public_ip_prefix_ids = self.context.get_node_public_ip_prefix_ids()
        if node_public_ip_prefix_ids:
            agentpool.network_profile.node_public_ip_prefix_i_ds = node_public_ip_prefix_ids
            agentpool.enable_node_public_ip = True

        secondary_nics = self.context.get_secondary_network_interfaces()
        if secondary_nics is not None:
            agentpool.network_profile.secondary_network_interfaces = secondary_nics

        if self.context.get_enable_managed_dranet():
            agentpool.network_profile.dranet = self.models.DRANETProfile(
                mode="Managed"
            )

        return agentpool

    def set_up_taints(self, agentpool: AgentPool) -> AgentPool:
        """Set up label, tag, taint for the AgentPool object.

        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)
        agentpool.node_taints = self.context.get_node_taints()
        return agentpool

    def set_up_init_taints(self, agentpool: AgentPool) -> AgentPool:
        """Set up label, tag, taint for the AgentPool object.

        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)
        nodepool_initialization_taints = self.context.get_node_initialization_taints()
        # filter out taints with hard effects for System pools
        if agentpool.mode is None or agentpool.mode.lower() == "system":
            nodepool_initialization_taints = filter_hard_taints(nodepool_initialization_taints)
        agentpool.node_initialization_taints = nodepool_initialization_taints
        return agentpool

    def set_up_artifact_streaming(self, agentpool: AgentPool) -> AgentPool:
        """Set up artifact streaming property for the AgentPool object."""
        self._ensure_agentpool(agentpool)

        if self.context.get_enable_artifact_streaming():
            if agentpool.artifact_streaming_profile is None:
                agentpool.artifact_streaming_profile = (
                    self.models.AgentPoolArtifactStreamingProfile()  # pylint: disable=no-member
                )
            agentpool.artifact_streaming_profile.enabled = True
        return agentpool

    def set_up_os_disk_full_caching(self, agentpool: AgentPool) -> AgentPool:
        """Set up enable_os_disk_full_caching property for the AgentPool object."""
        self._ensure_agentpool(agentpool)

        if self.context.get_enable_os_disk_full_caching():
            agentpool.enable_os_disk_full_caching = True
        return agentpool

    def set_up_managed_gpu(self, agentpool: AgentPool) -> AgentPool:
        """Set up managed GPU property for the AgentPool object."""
        self._ensure_agentpool(agentpool)

        enable_managed_gpu = self.context.get_enable_managed_gpu()
        managed_gpu_driver_mode = self.context.get_managed_gpu_driver_mode()

        if enable_managed_gpu:
            if agentpool.gpu_profile is None:
                agentpool.gpu_profile = self.models.GPUProfile()  # pylint: disable=no-member
            if agentpool.gpu_profile.nvidia is None:
                agentpool.gpu_profile.nvidia = self.models.NvidiaGPUProfile()  # pylint: disable=no-member
            agentpool.gpu_profile.nvidia.management_mode = CONST_GPU_MANAGEMENT_MODE_MANAGED
            agentpool.gpu_profile.nvidia.driver_mode = managed_gpu_driver_mode
            agentpool.gpu_profile.driver = CONST_GPU_DRIVER_INSTALL
        return agentpool

    def set_up_ssh_access(self, agentpool: AgentPool) -> AgentPool:
        self._ensure_agentpool(agentpool)

        ssh_access = self.context.get_ssh_access()
        sku_name = self.context.get_sku_name()
        if sku_name and sku_name.lower() == CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC:
            return agentpool
        if ssh_access is not None:
            if agentpool.security_profile is None:
                agentpool.security_profile = self.models.AgentPoolSecurityProfile()  # pylint: disable=no-member
            agentpool.security_profile.ssh_access = ssh_access
            if ssh_access == CONST_SSH_ACCESS_LOCALUSER:
                logger.warning(
                    "The new node pool will enable SSH access, recommended to use "
                    "'--ssh-access disabled' option to disable SSH access for the node pool to make it more secure."
                )
        return agentpool

    def set_up_skip_gpu_driver_install(self, agentpool: AgentPool) -> AgentPool:
        """Set up install gpu driver property for the AgentPool object."""
        self._ensure_agentpool(agentpool)

        if self.context.get_skip_gpu_driver_install():
            if agentpool.gpu_profile is None:
                agentpool.gpu_profile = self.models.GPUProfile()  # pylint: disable=no-member
            agentpool.gpu_profile.driver = CONST_GPU_DRIVER_NONE
        return agentpool

    def set_up_gpu_profile(self, agentpool: AgentPool) -> AgentPool:
        """Set up gpu profile for the AgentPool object."""
        self._ensure_agentpool(agentpool)

        gpu_driver = self.context.get_gpu_driver()
        if gpu_driver is not None:
            if agentpool.gpu_profile is None:
                agentpool.gpu_profile = self.models.GPUProfile()
            agentpool.gpu_profile.driver = gpu_driver
        return agentpool

    def set_up_driver_type(self, agentpool: AgentPool) -> AgentPool:
        """Set up driver type property for the AgentPool object."""
        self._ensure_agentpool(agentpool)

        driver_type = self.context.get_driver_type()
        if driver_type is not None:
            if agentpool.gpu_profile is None:
                agentpool.gpu_profile = self.models.GPUProfile()  # pylint: disable=no-member
            agentpool.gpu_profile.driver_type = driver_type
        return agentpool

    def set_up_gpu_mig_strategy(self, agentpool: AgentPool) -> AgentPool:
        """Set up gpu mig strategy property for the AgentPool object."""
        self._ensure_agentpool(agentpool)

        gpu_mig_strategy = self.context.get_gpu_mig_strategy()
        if gpu_mig_strategy is not None:
            if agentpool.gpu_profile is None:
                agentpool.gpu_profile = self.models.GPUProfile()  # pylint: disable=no-member
            if agentpool.gpu_profile.nvidia is None:
                agentpool.gpu_profile.nvidia = self.models.NvidiaGPUProfile()  # pylint: disable=no-member
            agentpool.gpu_profile.nvidia.mig_strategy = gpu_mig_strategy
            agentpool.gpu_profile.driver = CONST_GPU_DRIVER_INSTALL
        return agentpool

    def set_up_gpu_mig_profiles(self, agentpool: AgentPool) -> AgentPool:
        """Set up gpu mig profiles for the AgentPool object."""
        self._ensure_agentpool(agentpool)

        gpu_mig_profiles = self.context.get_gpu_mig_profiles()
        if gpu_mig_profiles is not None:
            if agentpool.gpu_profile is None:
                agentpool.gpu_profile = self.models.GPUProfile()  # pylint: disable=no-member
            if agentpool.gpu_profile.nvidia is None:
                agentpool.gpu_profile.nvidia = self.models.NvidiaGPUProfile()  # pylint: disable=no-member
            agentpool.gpu_profile.nvidia.mig_profiles = gpu_mig_profiles
            agentpool.gpu_profile.driver = CONST_GPU_DRIVER_INSTALL
        return agentpool

    def set_up_pod_ip_allocation_mode(self, agentpool: AgentPool) -> AgentPool:
        """Set up pod ip allocation mode for the AgentPool object."""
        self._ensure_agentpool(agentpool)

        pod_ip_allocation_mode = self.context.get_pod_ip_allocation_mode()
        if pod_ip_allocation_mode is not None:
            agentpool.pod_ip_allocation_mode = pod_ip_allocation_mode
        return agentpool

    def set_up_secure_boot(self, agentpool: AgentPool) -> AgentPool:
        """Set up secure boot property for the AgentPool object."""
        self._ensure_agentpool(agentpool)

        if self.context.get_enable_secure_boot():
            if agentpool.security_profile is None:
                agentpool.security_profile = self.models.AgentPoolSecurityProfile()  # pylint: disable=no-member

            agentpool.security_profile.enable_secure_boot = True

        # Default is disabled so no need to worry about that here
        return agentpool

    def set_up_vtpm(self, agentpool: AgentPool) -> AgentPool:
        """Set up vtpm property for the AgentPool object."""
        self._ensure_agentpool(agentpool)

        if self.context.get_enable_vtpm():
            if agentpool.security_profile is None:
                agentpool.security_profile = self.models.AgentPoolSecurityProfile()  # pylint: disable=no-member

            agentpool.security_profile.enable_vtpm = True

        # Default is disabled so no need to worry about that here
        return agentpool

    def set_up_agentpool_gateway_profile(self, agentpool: AgentPool) -> AgentPool:
        """Set up agentpool gateway profile for the AgentPool object."""
        self._ensure_agentpool(agentpool)

        gateway_prefix_size = self.context.get_gateway_prefix_size()
        if gateway_prefix_size is not None:
            if agentpool.gateway_profile is None:
                agentpool.gateway_profile = self.models.AgentPoolGatewayProfile()  # pylint: disable=no-member

            agentpool.gateway_profile.public_ip_prefix_size = gateway_prefix_size

        return agentpool

    def set_up_virtual_machines_profile(self, agentpool: AgentPool) -> AgentPool:
        """Set up virtual machines profile for the AgentPool object."""
        self._ensure_agentpool(agentpool)

        if self.context.get_vm_set_type() != CONST_VIRTUAL_MACHINES:
            return agentpool

        sizes = self.context.get_vm_sizes()
        if len(sizes) != 1:
            raise InvalidArgumentValueError(f"We only accept single sku size for scale profile. {sizes} is invalid.")

        (
            node_count,
            enable_auto_scaling,
            min_count,
            max_count,
        ) = (
            self.context.get_node_count_and_enable_cluster_autoscaler_min_max_count_vms()
        )

        if enable_auto_scaling:
            agentpool.virtual_machines_profile = self.models.VirtualMachinesProfile(
                scale=self.models.ScaleProfile(
                    autoscale=[self.models.AutoScaleProfile(
                        size=sizes[0],
                        min_count=min_count,
                        max_count=max_count,
                    )]
                )
            )
        else:
            agentpool.virtual_machines_profile = self.models.VirtualMachinesProfile(
                scale=self.models.ScaleProfile(
                    manual=[
                        self.models.ManualScaleProfile(
                            size=sizes[0],
                            count=node_count,
                        )
                    ]
                )
            )

        # properties that doesn't need to be set for virtual machines agentpool
        # they are for vmss only
        agentpool.vm_size = None
        agentpool.count = None
        agentpool.enable_auto_scaling = False
        agentpool.min_count = None
        agentpool.max_count = None

        return agentpool

    def set_up_managed_system_mode(self, agentpool: AgentPool) -> AgentPool:
        """Handle the special ManagedSystem mode by resetting all properties except name and mode.

        :param agentpool: the AgentPool object
        :return: the AgentPool object
        """
        if self.context.raw_param.get("enable_managed_system_pool") is True:
            mode = CONST_NODEPOOL_MODE_MANAGEDSYSTEM
        else:
            mode = self.context.raw_param.get("mode")

        if mode == CONST_NODEPOOL_MODE_MANAGEDSYSTEM:
            # Raise error if agentpool is None
            if agentpool is None:
                raise CLIInternalError("agentpool cannot be None for ManagedSystem mode")

            agentpool = reset_agentpool_to_name_and_mode(
                agentpool, CONST_NODEPOOL_MODE_MANAGEDSYSTEM
            )

        return agentpool

    def set_up_machines_mode(self, agentpool: AgentPool) -> AgentPool:
        """Handle the special Machines mode by resetting all properties except name and mode.

        :param agentpool: the AgentPool object
        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        mode = self.context.get_mode()
        if mode == CONST_NODEPOOL_MODE_MACHINES:
            agentpool = reset_agentpool_to_name_and_mode(
                agentpool, CONST_NODEPOOL_MODE_MACHINES
            )

        return agentpool

    def set_up_localdns_profile(self, agentpool: AgentPool) -> AgentPool:
        """Set up local DNS profile for the AgentPool object if provided via --localdns-config."""
        self._ensure_agentpool(agentpool)
        return self.context.build_localdns_profile(agentpool)

    def set_up_prepared_image_specification(self, agentpool: AgentPool) -> AgentPool:
        """Set up prepared image specification profile for the AgentPool object."""
        self._ensure_agentpool(agentpool)

        prepared_image_specification_id = self.context.get_prepared_image_specification_id()
        if prepared_image_specification_id is not None:
            agentpool.prepared_image_specification_profile = self.models.PreparedImageSpecificationProfile(  # pylint: disable=no-member
                prepared_image_specification_id=prepared_image_specification_id,
            )

        return agentpool

    def construct_agentpool_profile_preview(self) -> AgentPool:
        """The overall controller used to construct the preview AgentPool profile.

        The completely constructed AgentPool object will later be passed as a parameter to the underlying SDK
        (mgmt-containerservice) to send the actual request.

        :return: the AgentPool object
        """
        self._validate_flexnodes_add_options()
        # DO NOT MOVE: construct the default AgentPool profile before applying preview properties
        agentpool = self.construct_agentpool_profile_default(bypass_restore_defaults=True)

        # Check if mode is ManagedSystem or Machines, if yes, reset all other properties
        agentpool = self.set_up_managed_system_mode(agentpool)
        agentpool = self.set_up_machines_mode(agentpool)

        # If mode is ManagedSystem or Machines, skip all other property setups
        if agentpool.mode == CONST_NODEPOOL_MODE_MANAGEDSYSTEM or agentpool.mode == CONST_NODEPOOL_MODE_MACHINES:
            return agentpool

        # set up preview vm properties
        agentpool = self.set_up_preview_vm_properties(agentpool)
        # set up message of the day
        agentpool = self.set_up_motd(agentpool)
        # set up agentpool windows profile
        agentpool = self.set_up_agentpool_windows_profile(agentpool)
        # set up agentpool network profile
        agentpool = self.set_up_agentpool_network_profile(agentpool)
        # set up taints
        agentpool = self.set_up_taints(agentpool)
        # set up initialization taints
        agentpool = self.set_up_init_taints(agentpool)
        # set up artifact streaming
        agentpool = self.set_up_artifact_streaming(agentpool)
        # set up os disk full caching
        agentpool = self.set_up_os_disk_full_caching(agentpool)
        # set up managed gpu
        agentpool = self.set_up_managed_gpu(agentpool)
        # set up skip_gpu_driver_install
        agentpool = self.set_up_skip_gpu_driver_install(agentpool)
        # set up gpu profile
        agentpool = self.set_up_gpu_profile(agentpool)
        # set up driver_type
        agentpool = self.set_up_driver_type(agentpool)
        # set up gpu_mig_strategy
        agentpool = self.set_up_gpu_mig_strategy(agentpool)
        # set up gpu_mig_profiles
        agentpool = self.set_up_gpu_mig_profiles(agentpool)
        # set up agentpool ssh access
        agentpool = self.set_up_ssh_access(agentpool)
        # set up agentpool pod ip allocation mode
        agentpool = self.set_up_pod_ip_allocation_mode(agentpool)
        # set up secure boot
        agentpool = self.set_up_secure_boot(agentpool)
        # set up vtpm
        agentpool = self.set_up_vtpm(agentpool)
        # set up agentpool gateway profile
        agentpool = self.set_up_agentpool_gateway_profile(agentpool)
        # set up virtual machines profile
        agentpool = self.set_up_virtual_machines_profile(agentpool)
        # set up local DNS profile
        agentpool = self.set_up_localdns_profile(agentpool)
        # set up upgrade strategy
        agentpool = self.set_up_upgrade_strategy(agentpool)
        # set up blue green upgrade settings
        agentpool = self.set_up_blue_green_upgrade_settings(agentpool)
        # set up upgrade gate settings
        agentpool = self.set_up_upgrade_gate_settings(agentpool)
        # set up prepared image specification
        agentpool = self.set_up_prepared_image_specification(agentpool)
        # DO NOT MOVE: keep this at the bottom, restore defaults
        agentpool = self._restore_defaults_in_agentpool(agentpool)
        vm_set_type = getattr(agentpool, "type_properties_type", getattr(agentpool, "type", None))
        if vm_set_type == CONST_FLEX_NODES:
            agentpool = self._keep_supported_flexnodes_properties(agentpool)
        return agentpool

    def set_up_upgrade_strategy(self, agentpool: AgentPool) -> AgentPool:
        """Set up upgrade strategy for the AgentPool object.

        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        # Set upgrade strategy (root-level agentpool property)
        upgrade_strategy = self.context.get_upgrade_strategy()
        if upgrade_strategy:
            agentpool.upgrade_strategy = upgrade_strategy

        return agentpool

    def set_up_upgrade_settings(self, agentpool: AgentPool) -> AgentPool:
        """Set up upgrade settings for the AgentPool object.

        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        upgrade_settings = self.models.AgentPoolUpgradeSettings()  # pylint: disable=no-member
        max_surge = self.context.get_max_surge()
        if max_surge:
            upgrade_settings.max_surge = max_surge

        drain_timeout = self.context.get_drain_timeout()
        if drain_timeout:
            upgrade_settings.drain_timeout_in_minutes = drain_timeout

        node_soak_duration = self.context.get_node_soak_duration()
        if node_soak_duration:
            upgrade_settings.node_soak_duration_in_minutes = node_soak_duration

        undrainable_node_behavior = self.context.get_undrainable_node_behavior()
        if undrainable_node_behavior:
            upgrade_settings.undrainable_node_behavior = undrainable_node_behavior

        max_unavailable = self.context.get_max_unavailable()
        if max_unavailable:
            upgrade_settings.max_unavailable = max_unavailable

        max_blocked_nodes = self.context.get_max_blocked_nodes()
        if max_blocked_nodes:
            upgrade_settings.max_blocked_nodes = max_blocked_nodes

        agentpool.upgrade_settings = upgrade_settings
        return agentpool

    def set_up_upgrade_gate_settings(self, agentpool: AgentPool) -> AgentPool:
        """Set up upgrade gate settings for the AgentPool object.

        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        upgrade_gate_enabled = self.context.get_upgrade_gate_enabled()
        if upgrade_gate_enabled is not None:
            if agentpool.upgrade_settings is None:
                agentpool.upgrade_settings = self.models.AgentPoolUpgradeSettings()  # pylint: disable=no-member
            agentpool.upgrade_settings.upgrade_gate_settings = (
                self.models.UpgradeGateSettings(enabled=upgrade_gate_enabled)  # pylint: disable=no-member
            )
        return agentpool

    def set_up_blue_green_upgrade_settings(self, agentpool: AgentPool) -> AgentPool:
        """Set up blue-green upgrade settings for the AgentPool object.

        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        blue_green_upgrade_settings = self.models.AgentPoolBlueGreenUpgradeSettings()  # pylint: disable=no-member

        # Set each field if provided in context
        drain_batch_size = self.context.get_drain_batch_size()
        if drain_batch_size is not None:
            blue_green_upgrade_settings.drain_batch_size = drain_batch_size

        drain_timeout_bg = self.context.get_drain_timeout_bg()
        if drain_timeout_bg is not None:
            blue_green_upgrade_settings.drain_timeout_in_minutes = drain_timeout_bg

        batch_soak_duration = self.context.get_batch_soak_duration()
        if batch_soak_duration is not None:
            blue_green_upgrade_settings.batch_soak_duration_in_minutes = batch_soak_duration

        final_soak_duration = self.context.get_final_soak_duration()
        if final_soak_duration is not None:
            blue_green_upgrade_settings.final_soak_duration_in_minutes = final_soak_duration

        # Set the blue-green upgrade settings as a separate property on agentpool
        agentpool.upgrade_settings_blue_green = blue_green_upgrade_settings

        return agentpool

    # pylint: disable=protected-access
    def add_agentpool(self, agentpool: AgentPool) -> AgentPool:
        """Send request to add a new agentpool."""
        self._ensure_agentpool(agentpool)
        etag, match_condition = _get_etag_match_condition(
            self.context.get_if_match(), self.context.get_if_none_match()
        )
        return sdk_no_wait(
            self.context.get_no_wait(),
            self.client.begin_create_or_update,
            self.context.get_resource_group_name(),
            self.context.get_cluster_name(),
            self.context._get_nodepool_name(enable_validation=False),
            agentpool,
            etag=etag,
            match_condition=match_condition,
            headers=self.context.get_aks_custom_headers(),
        )


class AKSPreviewAgentPoolUpdateDecorator(AKSAgentPoolUpdateDecorator):
    def __init__(
        self,
        cmd: AzCliCommand,
        client: AgentPoolsOperations,
        raw_parameters: Dict,
        resource_type: ResourceType,
        agentpool_decorator_mode: AgentPoolDecoratorMode,
    ):
        self.__raw_parameters = raw_parameters
        super().__init__(cmd, client, raw_parameters, resource_type, agentpool_decorator_mode)

    def init_models(self) -> None:
        """Initialize an AKSPreviewAgentPoolModels object to store the models.

        :return: None
        """
        self.models = AKSPreviewAgentPoolModels(self.cmd, self.resource_type, self.agentpool_decorator_mode)

    def init_context(self) -> None:
        """Initialize an AKSPreviewAgentPoolContext object to store the context in the process of assemble the
        AgentPool object.

        :return: None
        """
        self.context = AKSPreviewAgentPoolContext(
            self.cmd,
            AKSAgentPoolParamDict(self.__raw_parameters),
            self.models,
            DecoratorMode.UPDATE,
            self.agentpool_decorator_mode,
        )

    def _validate_flexnodes_update_options(self, agentpool: AgentPool) -> None:
        if self.agentpool_decorator_mode != AgentPoolDecoratorMode.STANDALONE or \
                agentpool.type_properties_type != CONST_FLEX_NODES:
            return
        validate_flexnodes_options(
            self.cmd,
            self.__raw_parameters,
            {
                "labels": "--labels",
                "max_unavailable": "--max-unavailable",
                "node_taints": "--node-taints",
            },
        )

    def update_network_profile(self, agentpool: AgentPool) -> AgentPool:
        self._ensure_agentpool(agentpool)

        asg_ids = self.context.get_asg_ids()
        allowed_host_ports = self.context.get_allowed_host_ports()
        enable_managed_dranet = self.context.get_enable_managed_dranet()
        node_public_ip_prefix_ids = self.context.get_node_public_ip_prefix_ids()
        if not agentpool.network_profile and (
            asg_ids is not None or allowed_host_ports is not None or enable_managed_dranet or node_public_ip_prefix_ids
        ):
            agentpool.network_profile = self.models.AgentPoolNetworkProfile()  # pylint: disable=no-member
        if asg_ids is not None:
            agentpool.network_profile.application_security_groups = asg_ids
        if allowed_host_ports is not None:
            agentpool.network_profile.allowed_host_ports = allowed_host_ports
        if enable_managed_dranet:
            agentpool.network_profile.dranet = self.models.DRANETProfile(
                mode="Managed"
            )
        if node_public_ip_prefix_ids:
            agentpool.network_profile.node_public_ip_prefix_i_ds = node_public_ip_prefix_ids
            # the legacy singular field is mutually exclusive with the plural one on PUT; clear it when migrating
            agentpool.node_public_ip_prefix_id = None
        return agentpool

    def update_gpu_profile(self, agentpool: AgentPool) -> AgentPool:
        self._ensure_agentpool(agentpool)

        gpu_driver = self.context.get_gpu_driver()
        driver_type = self.context.get_driver_type()
        if not agentpool.gpu_profile and (gpu_driver or driver_type):
            agentpool.gpu_profile = self.models.GPUProfile()
        if gpu_driver is not None:
            agentpool.gpu_profile.driver = gpu_driver
        return agentpool

    def update_gpu_mig_strategy(self, agentpool: AgentPool) -> AgentPool:
        """Update gpu mig strategy property for the AgentPool object."""
        self._ensure_agentpool(agentpool)

        gpu_mig_strategy = self.context.get_gpu_mig_strategy()
        if gpu_mig_strategy is not None:
            if agentpool.gpu_profile is None:
                agentpool.gpu_profile = self.models.GPUProfile()  # pylint: disable=no-member
            if agentpool.gpu_profile.nvidia is None:
                agentpool.gpu_profile.nvidia = self.models.NvidiaGPUProfile()  # pylint: disable=no-member
            agentpool.gpu_profile.nvidia.mig_strategy = gpu_mig_strategy
            agentpool.gpu_profile.driver = CONST_GPU_DRIVER_INSTALL
        return agentpool

    def update_gpu_mig_profiles(self, agentpool: AgentPool) -> AgentPool:
        """Update gpu mig profiles for the AgentPool object."""
        self._ensure_agentpool(agentpool)

        gpu_mig_profiles = self.context.get_gpu_mig_profiles()
        if gpu_mig_profiles is not None:
            if agentpool.gpu_profile is None:
                agentpool.gpu_profile = self.models.GPUProfile()  # pylint: disable=no-member
            if agentpool.gpu_profile.nvidia is None:
                agentpool.gpu_profile.nvidia = self.models.NvidiaGPUProfile()  # pylint: disable=no-member
            agentpool.gpu_profile.nvidia.mig_profiles = gpu_mig_profiles
            agentpool.gpu_profile.driver = CONST_GPU_DRIVER_INSTALL
        return agentpool

    def update_artifact_streaming(self, agentpool: AgentPool) -> AgentPool:
        """Update artifact streaming property for the AgentPool object.
        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        if self.context.get_enable_artifact_streaming():
            if agentpool.artifact_streaming_profile is None:
                agentpool.artifact_streaming_profile = self.models.AgentPoolArtifactStreamingProfile()  # pylint: disable=no-member
            agentpool.artifact_streaming_profile.enabled = True

        if self.context.get_disable_artifact_streaming():
            if agentpool.artifact_streaming_profile is None:
                agentpool.artifact_streaming_profile = self.models.AgentPoolArtifactStreamingProfile()  # pylint: disable=no-member
            agentpool.artifact_streaming_profile.enabled = False
        return agentpool

    def update_managed_gpu(self, agentpool: AgentPool) -> AgentPool:
        """Update managed GPU property for the AgentPool object.
        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        enable_managed_gpu = self.context.get_enable_managed_gpu()
        managed_gpu_driver_mode = self.context.get_managed_gpu_driver_mode()
        if enable_managed_gpu is None:
            return agentpool

        if enable_managed_gpu:
            if agentpool.gpu_profile is None:
                agentpool.gpu_profile = self.models.GPUProfile()  # pylint: disable=no-member
            if agentpool.gpu_profile.nvidia is None:
                agentpool.gpu_profile.nvidia = self.models.NvidiaGPUProfile()  # pylint: disable=no-member
            agentpool.gpu_profile.nvidia.management_mode = CONST_GPU_MANAGEMENT_MODE_MANAGED
            agentpool.gpu_profile.nvidia.driver_mode = managed_gpu_driver_mode
            agentpool.gpu_profile.driver = CONST_GPU_DRIVER_INSTALL
        else:
            if agentpool.gpu_profile and agentpool.gpu_profile.nvidia:
                agentpool.gpu_profile.nvidia.management_mode = CONST_GPU_MANAGEMENT_MODE_UNMANAGED

        return agentpool

    def update_os_sku(self, agentpool: AgentPool) -> AgentPool:
        self._ensure_agentpool(agentpool)

        os_sku = self.context.get_os_sku()
        if os_sku:
            agentpool.os_sku = os_sku
        return agentpool

    def update_ssh_access(self, agentpool: AgentPool) -> AgentPool:
        self._ensure_agentpool(agentpool)

        ssh_access = self.context.get_ssh_access()
        if ssh_access is not None:
            if agentpool.security_profile is None:
                agentpool.security_profile = self.models.AgentPoolSecurityProfile()  # pylint: disable=no-member
            current_ssh_access = agentpool.security_profile.ssh_access
            # already set to the same value, directly return
            if current_ssh_access.lower() == ssh_access.lower():
                return agentpool

            msg = (
                f"You're going to update agentpool {agentpool.name} ssh access to '{ssh_access}' "
                "This change will take effect after you upgrade the nodepool. Proceed?"
            )
            if not self.context.get_yes() and not prompt_y_n(msg, default="n"):
                raise DecoratorEarlyExitException()
            agentpool.security_profile.ssh_access = ssh_access
        return agentpool

    def update_secure_boot(self, agentpool: AgentPool) -> AgentPool:
        """Update secure boot property for the AgentPool object.
        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        if self.context.get_enable_secure_boot():
            if agentpool.security_profile is None:
                agentpool.secure_boot = self.models.AgentPoolSecurityProfile()  # pylint: disable=no-member
            agentpool.security_profile.enable_secure_boot = True

        if self.context.get_disable_secure_boot():
            if agentpool.security_profile is None:
                agentpool.security_profile = self.models.AgentPoolSecurityProfile()  # pylint: disable=no-member
            agentpool.security_profile.enable_secure_boot = False

        return agentpool

    def update_vtpm(self, agentpool: AgentPool) -> AgentPool:
        """Update vtpm property for the AgentPool object.
        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        if self.context.get_enable_vtpm():
            if agentpool.security_profile is None:
                agentpool.security_profile = self.models.AgentPoolSecurityProfile()  # pylint: disable=no-member
            agentpool.security_profile.enable_vtpm = True

        if self.context.get_disable_vtpm():
            if agentpool.security_profile is None:
                agentpool.security_profile = self.models.AgentPoolSecurityProfile()  # pylint: disable=no-member
            agentpool.security_profile.enable_vtpm = False

        return agentpool

    def update_fips_image(self, agentpool: AgentPool) -> AgentPool:
        """Update fips image property for the AgentPool object.
        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        # Updates enable_fips property allowing switching of fips mode
        if self.context.get_enable_fips_image():
            agentpool.enable_fips = True

        if self.context.get_disable_fips_image():
            agentpool.enable_fips = False

        return agentpool

    def update_crg(self, agentpool: AgentPool) -> AgentPool:
        """Update crg id for the AgentPool object.
        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        crg_id = self.context.get_crg_id()
        if crg_id is not None:
            agentpool.capacity_reservation_group_id = crg_id
        return agentpool

    def update_vm_size(self, agentpool: AgentPool) -> AgentPool:
        """Update VM size for the AgentPool object.

        Allows changing the VM size (SKU) of an existing VMSS-based agent pool.
        The RP will perform a rolling upgrade (surge new nodes, drain old, delete old)
        to replace nodes with the new VM size.

        Note: This is only for VMSS pools. VMs pools handle VM size changes through
        the autoscaler update path (update_auto_scaler_properties_vms).

        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        # Skip for VirtualMachines pools - they handle VM size via autoscaler path
        if self.context.get_vm_set_type() == CONST_VIRTUAL_MACHINES:
            return agentpool

        node_vm_size = self.context.raw_param.get("node_vm_size")
        if node_vm_size:
            agentpool.vm_size = node_vm_size

        return agentpool

    def update_zones(self, agentpool: AgentPool) -> AgentPool:
        """Update availability zones for the AgentPool object when explicitly requested.

        The inherited context getter prefers the value from the fetched AgentPool over
        the command-line value. Read the raw parameter here so an update can replace an
        existing value while an omitted ``--zones`` leaves it untouched.

        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        zones = self.context.raw_param.get("zones")
        if zones is not None:
            agentpool.availability_zones = zones

        return agentpool

    def update_localdns_profile(self, agentpool: AgentPool) -> AgentPool:
        """Update local DNS profile for the AgentPool object if provided via --localdns-config."""
        self._ensure_agentpool(agentpool)
        return self.context.build_localdns_profile(agentpool)

    def update_upgrade_strategy(self, agentpool: AgentPool) -> AgentPool:
        """Update upgrade strategy for the AgentPool object.

        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        upgrade_strategy = self.context.get_upgrade_strategy()
        if upgrade_strategy is not None:
            agentpool.upgrade_strategy = upgrade_strategy

        return agentpool

    def update_prepared_image_specification(self, agentpool: AgentPool) -> AgentPool:
        """Update prepared image specification profile for the AgentPool object."""
        self._ensure_agentpool(agentpool)

        prepared_image_specification_id = self.context.get_prepared_image_specification_id()
        if prepared_image_specification_id is not None:
            if prepared_image_specification_id == "":
                prepared_image_specification_id = None

            agentpool.prepared_image_specification_profile = self.models.PreparedImageSpecificationProfile(  # pylint: disable=no-member
                prepared_image_specification_id=prepared_image_specification_id,
            )

        return agentpool

    def update_agentpool_profile_preview(self, agentpools: List[AgentPool] = None) -> AgentPool:
        """The overall controller used to update the preview AgentPool profile.

        The completely constructed AgentPool object will later be passed as a parameter to the underlying SDK
        (mgmt-containerservice) to send the actual request.

        :return: the AgentPool object
        """
        # DO NOT MOVE: keep this on top, fetch and update the default AgentPool profile
        agentpool = self.update_agentpool_profile_default(agentpools)
        # Update has no --vm-set-type argument; the inherited path fetches the pool before we can validate its type.
        self._validate_flexnodes_update_options(agentpool)

        # Check if agentpool is in ManagedSystem mode and handle special case
        if agentpool.mode == CONST_NODEPOOL_MODE_MANAGEDSYSTEM:
            return reset_agentpool_to_name_and_mode(
                agentpool, CONST_NODEPOOL_MODE_MANAGEDSYSTEM
            )

        # update network profile
        agentpool = self.update_network_profile(agentpool)

        # update artifact streaming
        agentpool = self.update_artifact_streaming(agentpool)

        # update managed gpu
        agentpool = self.update_managed_gpu(agentpool)

        # update secure boot
        agentpool = self.update_secure_boot(agentpool)

        # update vtpm
        agentpool = self.update_vtpm(agentpool)

        # update os sku
        agentpool = self.update_os_sku(agentpool)

        # update fips image
        agentpool = self.update_fips_image(agentpool)

        # update ssh access
        agentpool = self.update_ssh_access(agentpool)

        # update vm size for VMSS pools
        agentpool = self.update_vm_size(agentpool)

        # Older CLI versions do not handle availability zones in the default update flow.
        if not hasattr(AKSAgentPoolUpdateDecorator, "update_zones"):
            agentpool = self.update_zones(agentpool)

        # update local DNS profile
        agentpool = self.update_localdns_profile(agentpool)

        # Older CLI versions do not handle VMS autoscaler properties in the default update flow.
        if not hasattr(AKSAgentPoolUpdateDecorator, "update_auto_scaler_properties_vms"):
            agentpool = self.update_auto_scaler_properties_vms(agentpool)

        # update upgrade strategy
        agentpool = self.update_upgrade_strategy(agentpool)

        # update blue-green upgrade settings
        agentpool = self.update_blue_green_upgrade_settings(agentpool)

        # update upgrade gate settings
        agentpool = self.update_upgrade_gate_settings(agentpool)

        # update gpu profile
        agentpool = self.update_gpu_profile(agentpool)

        # update gpu mig strategy
        agentpool = self.update_gpu_mig_strategy(agentpool)

        # update gpu mig profiles
        agentpool = self.update_gpu_mig_profiles(agentpool)

        # update crg id
        agentpool = self.update_crg(agentpool)

        # update prepared image specification
        agentpool = self.update_prepared_image_specification(agentpool)

        return agentpool

    # TODO: Remove this override after azext.minCliCoreVersion is raised to the first
    # Azure CLI release containing cf7097eb97 (expected 2.90.0).
    def update_auto_scaler_properties(self, agentpool: AgentPool) -> AgentPool:
        """Update auto scaler related properties for vmss Agentpool object.

        This function is for vmss agentpool only.

        :return: the Agentpool object
        """
        self._ensure_agentpool(agentpool)

        # skip it for virtual machines pool
        if self.context.get_vm_set_type() == CONST_VIRTUAL_MACHINES:
            return agentpool

        (
            update_cluster_autoscaler,
            enable_cluster_autoscaler,
            disable_cluster_autoscaler,
            min_count,
            max_count,
        ) = (
            self.context.get_update_enable_disable_cluster_autoscaler_and_min_max_count()
        )

        if update_cluster_autoscaler or enable_cluster_autoscaler:
            agentpool.enable_auto_scaling = True
            agentpool.min_count = min_count
            agentpool.max_count = max_count

        if disable_cluster_autoscaler:
            agentpool.enable_auto_scaling = False
            agentpool.min_count = None
            agentpool.max_count = None

        return agentpool

    def update_auto_scaler_properties_vms(self, agentpool: AgentPool) -> AgentPool:
        """Update auto scaler related properties for vmss Agentpool object.

        This function is for vms agentpool only.

        :return: the Agentpool object
        """
        self._ensure_agentpool(agentpool)

        # for virtual machines agentpool only, skip for other agentpool types
        if self.context.get_vm_set_type() != CONST_VIRTUAL_MACHINES:
            return agentpool

        (
            enable_cluster_autoscaler,
            disable_cluster_autoscaler,
            min_count,
            max_count,
            vm_size,
        ) = (
            self.context.get_update_enable_disable_cluster_autoscaler_and_min_max_count_vmsize_vms()
        )

        if enable_cluster_autoscaler:
            # Convert all manual profiles to autoscale profiles using the same min/max counts
            manual_profiles = (
                agentpool.virtual_machines_profile
                and agentpool.virtual_machines_profile.scale
                and agentpool.virtual_machines_profile.scale.manual
            )
            if manual_profiles:
                autoscale_profiles = [
                    self.models.AutoScaleProfile(
                        size=m.size,
                        min_count=min_count,
                        max_count=max_count,
                    )
                    for m in manual_profiles
                ]
            else:
                autoscale_profiles = [self.models.AutoScaleProfile(
                    size=vm_size,
                    min_count=min_count,
                    max_count=max_count,
                )]
            agentpool.virtual_machines_profile = self.models.VirtualMachinesProfile(
                scale=self.models.ScaleProfile(
                    autoscale=autoscale_profiles
                )
            )

        if disable_cluster_autoscaler:
            current_node_count = self.context.get_node_count_from_vms_agentpool(agentpool)
            autoscale_profiles = (
                agentpool.virtual_machines_profile
                and agentpool.virtual_machines_profile.scale
                and agentpool.virtual_machines_profile.scale.autoscale
            )
            if autoscale_profiles:
                manual_profiles = [
                    self.models.ManualScaleProfile(
                        size=a.size,
                        count=a.min_count if a.min_count is not None else current_node_count,
                    )
                    for a in autoscale_profiles
                ]
            else:
                manual_profiles = [
                    self.models.ManualScaleProfile(
                        size=vm_size,
                        count=current_node_count,
                    )
                ]
            agentpool.virtual_machines_profile = self.models.VirtualMachinesProfile(
                scale=self.models.ScaleProfile(
                    manual=manual_profiles
                )
            )

        return agentpool

    def update_upgrade_settings(self, agentpool: AgentPool) -> AgentPool:
        """Update upgrade settings for the Agentpool object.

        :return: the Agentpool object
        """
        self._ensure_agentpool(agentpool)

        upgrade_settings = agentpool.upgrade_settings
        if upgrade_settings is None:
            upgrade_settings = self.models.AgentPoolUpgradeSettings()  # pylint: disable=no-member

        max_surge = self.context.get_max_surge()
        if max_surge:
            upgrade_settings.max_surge = max_surge
            # why not always set this? so we don't wipe out a preview feaure in upgrade settigns like NodeSoakDuration?
            agentpool.upgrade_settings = upgrade_settings

        drain_timeout = self.context.get_drain_timeout()
        if drain_timeout:
            upgrade_settings.drain_timeout_in_minutes = drain_timeout
            agentpool.upgrade_settings = upgrade_settings

        node_soak_duration = self.context.get_node_soak_duration()
        if node_soak_duration:
            upgrade_settings.node_soak_duration_in_minutes = node_soak_duration
            agentpool.upgrade_settings = upgrade_settings

        undrainable_node_behavior = self.context.get_undrainable_node_behavior()
        if undrainable_node_behavior:
            upgrade_settings.undrainable_node_behavior = undrainable_node_behavior
            agentpool.upgrade_settings = upgrade_settings

        max_blocked_nodes = self.context.get_max_blocked_nodes()
        if max_blocked_nodes:
            upgrade_settings.max_blocked_nodes = max_blocked_nodes
            agentpool.upgrade_settings = upgrade_settings

        max_unavailable = self.context.get_max_unavailable()
        if max_unavailable:
            upgrade_settings.max_unavailable = max_unavailable

        return agentpool

    def update_upgrade_gate_settings(self, agentpool: AgentPool) -> AgentPool:
        """Update upgrade gate settings for the AgentPool object.

        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        upgrade_gate_enabled = self.context.get_upgrade_gate_enabled()
        if upgrade_gate_enabled is not None:
            if agentpool.upgrade_settings is None:
                agentpool.upgrade_settings = self.models.AgentPoolUpgradeSettings()  # pylint: disable=no-member
            if agentpool.upgrade_settings.upgrade_gate_settings is None:
                agentpool.upgrade_settings.upgrade_gate_settings = (
                    self.models.UpgradeGateSettings()  # pylint: disable=no-member
                )
            agentpool.upgrade_settings.upgrade_gate_settings.enabled = upgrade_gate_enabled
        return agentpool

    def update_blue_green_upgrade_settings(self, agentpool: AgentPool) -> AgentPool:
        """Update blue-green upgrade settings for the AgentPool object.

        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        # Get blue-green upgrade parameters from context
        drain_timeout_bg = self.context.get_drain_timeout_bg()
        batch_soak_duration = self.context.get_batch_soak_duration()
        final_soak_duration = self.context.get_final_soak_duration()
        drain_batch_size = self.context.get_drain_batch_size()

        should_mutate = False
        # Initialize blue-green upgrade settings with existing values as defaults
        upgrade_settings_blue_green = agentpool.upgrade_settings_blue_green
        if upgrade_settings_blue_green is None:
            upgrade_settings_blue_green = self.models.AgentPoolBlueGreenUpgradeSettings()  # pylint: disable=no-member

        if drain_batch_size is not None:
            upgrade_settings_blue_green.drain_batch_size = drain_batch_size
            should_mutate = True

        if drain_timeout_bg is not None:
            upgrade_settings_blue_green.drain_timeout_in_minutes = drain_timeout_bg
            should_mutate = True

        if batch_soak_duration is not None:
            upgrade_settings_blue_green.batch_soak_duration_in_minutes = batch_soak_duration
            should_mutate = True

        if final_soak_duration is not None:
            upgrade_settings_blue_green.final_soak_duration_in_minutes = final_soak_duration
            should_mutate = True

        # Set the blue-green upgrade settings as a separate property on agentpool
        if should_mutate:
            agentpool.upgrade_settings_blue_green = upgrade_settings_blue_green

        return agentpool

    def update_agentpool(self, agentpool: AgentPool) -> AgentPool:
        """Send request to add a new agentpool.

        The function "sdk_no_wait" will be called to use the Agentpool operations of ContainerServiceClient to send a
        reqeust to update an existing agent pool of the cluster.

        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        etag, match_condition = _get_etag_match_condition(
            self.context.get_if_match(), self.context.get_if_none_match()
        )
        return sdk_no_wait(
            self.context.get_no_wait(),
            self.client.begin_create_or_update,
            self.context.get_resource_group_name(),
            self.context.get_cluster_name(),
            self.context.get_nodepool_name(),
            agentpool,
            etag=etag,
            match_condition=match_condition,
            headers=self.context.get_aks_custom_headers(),
        )

    # pylint: disable=protected-access
    def add_agentpool(self, agentpool: AgentPool) -> AgentPool:
        """Send request to add a new agentpool.

        The function "sdk_no_wait" will be called to use the Agentpool operations of ContainerServiceClient to send a
        reqeust to add a new agent pool to the cluster.

        :return: the AgentPool object
        """
        self._ensure_agentpool(agentpool)

        etag, match_condition = _get_etag_match_condition(
            self.context.get_if_match(), self.context.get_if_none_match()
        )
        return sdk_no_wait(
            self.context.get_no_wait(),
            self.client.begin_create_or_update,
            self.context.get_resource_group_name(),
            self.context.get_cluster_name(),
            # validated in "init_agentpool", skip to avoid duplicate api calls
            self.context._get_nodepool_name(enable_validation=False),
            agentpool,
            etag=etag,
            match_condition=match_condition,
            headers=self.context.get_aks_custom_headers(),
        )
