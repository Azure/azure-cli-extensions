# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

from __future__ import unicode_literals

import os
import os.path
import re
from ipaddress import ip_network
from math import isclose, isnan

from azext_aks_preview._consts import (
    ADDONS,
    CONST_AZURE_SERVICE_MESH_MAX_EGRESS_NAME_LENGTH,
    CONST_LOAD_BALANCER_BACKEND_POOL_TYPE_NODE_IP,
    CONST_LOAD_BALANCER_BACKEND_POOL_TYPE_NODE_IPCONFIGURATION,
    CONST_MANAGED_CLUSTER_SKU_NAME_ALPHA,
    CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC,
    CONST_MANAGED_CLUSTER_SKU_TIER_FREE,
    CONST_MANAGED_CLUSTER_SKU_TIER_PREMIUM,
    CONST_MANAGED_CLUSTER_SKU_TIER_STANDARD,
    CONST_NETWORK_POD_IP_ALLOCATION_MODE_DYNAMIC_INDIVIDUAL,
    CONST_NETWORK_POD_IP_ALLOCATION_MODE_STATIC_BLOCK,
    CONST_NODEPOOL_MODE_GATEWAY, CONST_OS_DISK_TYPE_MANAGED,
    CONST_OS_SKU_AZURELINUX,
    CONST_OS_SKU_CBLMARINER, CONST_OS_SKU_MARINER)
from azext_aks_preview._helpers import _fuzzy_match
from azure.cli.core import keys
from azure.cli.core.azclierror import (ArgumentUsageError,
                                       InvalidArgumentValueError,
                                       MutuallyExclusiveArgumentError,
                                       RequiredArgumentMissingError)
from azure.cli.core.commands.validators import validate_tag
from azure.cli.core.util import CLIError
from azure.mgmt.core.tools import is_valid_resource_id, parse_resource_id
from knack.log import get_logger

logger = get_logger(__name__)


def validate_ssh_key(namespace):
    if hasattr(namespace, 'no_ssh_key') and namespace.no_ssh_key:
        return
    # Automatic SKU clusters use a fully managed system node pool that rejects any SSH key
    # configuration. Skip reading/generating an SSH key so users don't need --no-ssh-key.
    if getattr(namespace, 'sku', None) is not None and \
            namespace.sku.lower() == CONST_MANAGED_CLUSTER_SKU_NAME_AUTOMATIC:
        # ssh_key_value defaults to "~/.ssh/id_rsa.pub" (expanded to an absolute path by
        # the arg's file_type); only treat a non-default value as an explicit user request.
        default_ssh_key_value = os.path.expanduser(os.path.join("~", ".ssh", "id_rsa.pub"))
        explicit_ssh_key = (
            namespace.ssh_key_value and
            os.path.expanduser(namespace.ssh_key_value) != default_ssh_key_value
        )
        if namespace.generate_ssh_keys or explicit_ssh_key:
            raise MutuallyExclusiveArgumentError(
                'SSH key configuration is not supported for the Automatic SKU. '
                'Do not specify "--ssh-key-value" or "--generate-ssh-keys" when using "--sku automatic".'
            )
        return
    string_or_file = (namespace.ssh_key_value or
                      os.path.join(os.path.expanduser('~'), '.ssh', 'id_rsa.pub'))
    content = string_or_file
    if os.path.exists(string_or_file):
        logger.info('Use existing SSH public key file: %s', string_or_file)
        with open(string_or_file, 'r', encoding="utf-8") as f:
            content = f.read()
    elif not keys.is_valid_ssh_rsa_public_key(content):
        if namespace.generate_ssh_keys:
            # figure out appropriate file names:
            # 'base_name'(with private keys), and 'base_name.pub'(with public keys)
            public_key_filepath = string_or_file
            if public_key_filepath[-4:].lower() == '.pub':
                private_key_filepath = public_key_filepath[:-4]
            else:
                private_key_filepath = public_key_filepath + '.private'
            content = keys.generate_ssh_keys(
                private_key_filepath, public_key_filepath)
            logger.warning("SSH key files '%s' and '%s' have been generated under ~/.ssh to "
                           "allow SSH access to the VM. If using machines without "
                           "permanent storage like Azure Cloud Shell without an attached "
                           "file share, back up your keys to a safe location",
                           private_key_filepath, public_key_filepath)
        else:
            raise CLIError('An RSA key file or key value must be supplied to SSH Key Value. '
                           'You can use --generate-ssh-keys to let CLI generate one for you')
    namespace.ssh_key_value = content


def validate_ssh_key_for_update(namespace):
    string_or_file = namespace.ssh_key_value
    if not string_or_file:
        return
    content = string_or_file
    if os.path.exists(string_or_file):
        logger.info('Use existing SSH public key file: %s', string_or_file)
        with open(string_or_file, 'r', encoding="utf-8") as f:
            content = f.read()
    elif not keys.is_valid_ssh_rsa_public_key(content):
        raise InvalidArgumentValueError('An RSA key file or key value must be supplied to SSH Key Value')
    namespace.ssh_key_value = content


def validate_create_parameters(namespace):
    if not namespace.name:
        raise CLIError('--name has no value')
    if namespace.dns_name_prefix is not None and not namespace.dns_name_prefix:
        raise CLIError('--dns-prefix has no value')


def validate_k8s_version(namespace):
    """Validates a string as a possible Kubernetes version. An empty string is also valid, which tells the server
    to use its default version."""
    if namespace.kubernetes_version:
        k8s_release_regex = re.compile(r'^[v|V]?(\d+\.\d+(?:\.\d+)?)$')
        found = k8s_release_regex.findall(namespace.kubernetes_version)
        if found:
            namespace.kubernetes_version = found[0]
        else:
            raise CLIError('--kubernetes-version should be the full version number or alias minor version, '
                           'such as "1.7.12" or "1.7"')


def validate_linux_host_name(namespace):
    """Validates a string as a legal host name component.

    This validation will also occur server-side in the ARM API, but that may take
    a minute or two before the user sees it. So it's more user-friendly to validate
    in the CLI pre-flight.
    """
    # https://stackoverflow.com/questions/106179/regular-expression-to-match-dns-hostname-or-ip-address
    rfc1123_regex = re.compile(
        r'^([a-zA-Z0-9]|[a-zA-Z0-9][a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])(\.([a-zA-Z0-9]|[a-zA-Z0-9][a-zA-Z0-9\-]{0,61}[a-zA-Z0-9]))*$')  # pylint:disable=line-too-long
    found = rfc1123_regex.findall(namespace.name)
    if not found:
        raise CLIError('--name cannot exceed 63 characters and can only contain '
                       'letters, numbers, or dashes (-).')


def validate_nodes_count(namespace):
    """Validate that min_count and max_count is set to 0-1000"""
    if namespace.min_count is not None:
        if namespace.min_count < 0 or namespace.min_count > 1000:
            raise CLIError('--min-count must be in the range [0,1000]')
    if namespace.max_count is not None:
        if namespace.max_count < 0 or namespace.max_count > 1000:
            raise CLIError('--max-count must be in the range [0,1000]')


def validate_ip_ranges(namespace):
    if not namespace.api_server_authorized_ip_ranges:
        return

    restrict_traffic_to_agentnodes = "0.0.0.0/32"
    allow_all_traffic = ""
    ip_ranges = [ip.strip()
                 for ip in namespace.api_server_authorized_ip_ranges.split(",")]

    if restrict_traffic_to_agentnodes in ip_ranges and len(ip_ranges) > 1:
        raise CLIError(("Setting --api-server-authorized-ip-ranges to 0.0.0.0/32 is not allowed with other IP ranges."
                        "Refer to https://aka.ms/aks/whitelist for more details"))

    if allow_all_traffic in ip_ranges and len(ip_ranges) > 1:
        raise CLIError(
            "--api-server-authorized-ip-ranges cannot be disabled and simultaneously enabled")

    for ip in ip_ranges:
        if ip in [restrict_traffic_to_agentnodes, allow_all_traffic]:
            continue
        try:
            ip = ip_network(ip)
            if not ip.is_global:
                raise CLIError(
                    "--api-server-authorized-ip-ranges must be global non-reserved addresses or CIDRs")
            if ip.version == 6:
                raise CLIError(
                    "--api-server-authorized-ip-ranges cannot be IPv6 addresses")
        except ValueError:
            pass


def validate_namespace_name(namespace):
    _validate_namespace_name(namespace.name)


def _validate_namespace_name(name):
    """
    Validates a Kubernetes namespace name.
    Raises ValueError if the name is invalid.
    """
    if name != "":
        if len(name) < 1 or len(name) > 63:
            raise ValueError("Namespace name must be between 1 and 63 characters.")
        pattern = r'^[a-z0-9]([-a-z0-9]*[a-z0-9])?$'
        if not re.match(pattern, name):
            raise ValueError(
                f"Invalid namespace '{name}'. Must consist of lower case alphanumeric characters or '-', "
                "and must start and end with an alphanumeric character."
            )


def validate_resource_quota(namespace):
    if namespace.cpu_request is not None:
        if not namespace.cpu_request.endswith("m"):
            raise ValueError("--cpu-request must be specified in millicores, like 200m")
    if namespace.cpu_limit is not None:
        if not namespace.cpu_limit.endswith("m"):
            raise ValueError("--cpu-limit must be specified in millicores, like 200m")
    pattern = r"^\d+(Ki|Mi|Gi|Ti|Pi|Ei)$"
    if namespace.memory_request is not None:
        if not re.match(pattern, namespace.memory_request):
            raise ValueError("--memory-request must be specified in the power-of-two equivalents form:"
                             "Ei, Pi, Ti, Gi, Mi, Ki.")
    if namespace.memory_limit is not None:
        if not re.match(pattern, namespace.memory_limit):
            raise ValueError("--memory-limit must be specified in the power-of-two equivalents form:"
                             "Ei, Pi, Ti, Gi, Mi, Ki.")


def _validate_nodepool_name(nodepool_name):
    """Validates a nodepool name to be at most 39 characters, alphanumeric only."""
    if nodepool_name != "":
        if len(nodepool_name) > 39:
            raise InvalidArgumentValueError('--nodepool-name can contain at most 39 characters')
        if not nodepool_name.isalnum():
            raise InvalidArgumentValueError('--nodepool-name should contain only alphanumeric characters')


def validate_nodepool_name(namespace):
    """Validates a nodepool name to be at most 39 characters, alphanumeric only."""
    _validate_nodepool_name(namespace.nodepool_name)


def validate_agent_pool_name(namespace):
    """Validates a nodepool name to be at most 39 characters, alphanumeric only."""
    _validate_nodepool_name(namespace.agent_pool_name)


def validate_vm_set_type(namespace):
    """Validates the vm set type string."""
    if namespace.vm_set_type is not None:
        if namespace.vm_set_type == '':
            return
        if namespace.vm_set_type.lower() != "availabilityset" and \
            namespace.vm_set_type.lower() != "virtualmachines" and \
            namespace.vm_set_type.lower() != "virtualmachinescalesets" and \
                namespace.vm_set_type.lower() != "flexnodes":
            raise CLIError(
                "--vm-set-type can only be VirtualMachineScaleSets, AvailabilitySet, "
                "VirtualMachines(Preview), or FlexNodes(Preview)")


def validate_load_balancer_sku(namespace):
    """Validates the load balancer sku string."""
    if namespace.load_balancer_sku is not None:
        if namespace.load_balancer_sku == '':
            return
        if namespace.load_balancer_sku.lower() != "basic" and namespace.load_balancer_sku.lower() != "standard":
            raise CLIError("--load-balancer-sku can only be standard or basic")


def validate_sku_tier(namespace):
    """Validates the sku tier string."""
    if namespace.tier is not None:
        if namespace.tier == '':
            return
        if namespace.tier.lower() not in (
            CONST_MANAGED_CLUSTER_SKU_TIER_FREE,
            CONST_MANAGED_CLUSTER_SKU_TIER_STANDARD,
            CONST_MANAGED_CLUSTER_SKU_TIER_PREMIUM,
        ):
            raise InvalidArgumentValueError("--tier can only be free, standard, or premium")
        # checked at argument parsing so an invalid alpha/tier combination fails before any role assignment
        sku = getattr(namespace, "sku", None)
        if sku and sku.lower() == CONST_MANAGED_CLUSTER_SKU_NAME_ALPHA and \
                namespace.tier.lower() != CONST_MANAGED_CLUSTER_SKU_TIER_FREE:
            raise InvalidArgumentValueError("--sku alpha only supports --tier free.")


def validate_nodepool_taints(namespace):
    """Validates that provided node taints is a valid format"""
    if hasattr(namespace, 'nodepool_taints'):
        taintsStr = namespace.nodepool_taints
    else:
        taintsStr = namespace.node_taints

    if taintsStr is None or taintsStr == '':
        return

    for taint in taintsStr.split(','):
        validate_taint(taint)


def validate_taint(taint):
    """Validates that provided taint is a valid format"""

    regex = re.compile(
        r"^[a-zA-Z\d][\w\-\.\/]{0,252}=[a-zA-Z\d][\w\-\.]{0,62}:(NoSchedule|PreferNoSchedule|NoExecute)$")  # pylint: disable=line-too-long

    if taint == "":
        return
    found = regex.findall(taint)
    if not found:
        raise ArgumentUsageError(f'Invalid node taint: {taint}')


def validate_priority(namespace):
    """Validates the node pool priority string."""
    if namespace.priority is not None:
        if namespace.priority == '':
            return
        if namespace.priority not in ("Spot", "Regular"):
            raise CLIError("--priority can only be Spot or Regular")


def validate_eviction_policy(namespace):
    """Validates the node pool priority string."""
    if namespace.eviction_policy is not None:
        if namespace.eviction_policy == '':
            return
        if namespace.eviction_policy not in ("Delete", "Deallocate"):
            raise CLIError("--eviction-policy can only be Delete or Deallocate")


def validate_spot_max_price(namespace):
    """Validates the spot node pool max price."""
    if not isnan(namespace.spot_max_price):
        if namespace.priority != "Spot":
            raise CLIError(
                "--spot_max_price can only be set when --priority is Spot")
        if len(str(namespace.spot_max_price).split(".")) > 1 and len(str(namespace.spot_max_price).split(".")[1]) > 5:
            raise CLIError(
                "--spot_max_price can only include up to 5 decimal places")
        if namespace.spot_max_price <= 0 and not isclose(namespace.spot_max_price, -1.0, rel_tol=1e-06):
            raise CLIError(
                "--spot_max_price can only be any decimal value greater than zero, or -1 which indicates "
                "default price to be up-to on-demand")


def validate_message_of_the_day(namespace):
    """Validates message of the day can only be used on Linux."""
    if namespace.message_of_the_day is not None and namespace.message_of_the_day != "":
        if namespace.os_type is not None and namespace.os_type != "Linux":
            raise ArgumentUsageError(
                '--message-of-the-day can only be set for linux nodepools')


def validate_acr(namespace):
    if namespace.attach_acr and namespace.detach_acr:
        raise CLIError(
            'Cannot specify "--attach-acr" and "--detach-acr" at the same time.')


def validate_user(namespace):
    if namespace.user.lower() != "clusteruser" and \
            namespace.user.lower() != "clustermonitoringuser":
        raise CLIError(
            "--user can only be clusterUser or clusterMonitoringUser")


def validate_pod_ip_allocation_mode(namespace):
    """Validates the pod ip allocation mode string."""
    if namespace.pod_ip_allocation_mode is not None:
        if namespace.pod_ip_allocation_mode not in (
            CONST_NETWORK_POD_IP_ALLOCATION_MODE_DYNAMIC_INDIVIDUAL,
            CONST_NETWORK_POD_IP_ALLOCATION_MODE_STATIC_BLOCK,
        ):
            raise InvalidArgumentValueError("--pod-ip-allocation-mode can only be DynamicIndividual or StaticBlock")


def validate_vnet_subnet_id(namespace):
    _validate_subnet_id(namespace.vnet_subnet_id, "--vnet-subnet-id")


def validate_pod_subnet_id(namespace):
    _validate_subnet_id(namespace.pod_subnet_id, "--pod-subnet-id")


def validate_apiserver_subnet_id(namespace):
    _validate_subnet_id(namespace.apiserver_subnet_id, "--apiserver-subnet-id")


def validate_system_node_subnet_id(namespace):
    _validate_subnet_id(namespace.system_node_subnet_id, "--system-node-subnet-id")


def validate_node_subnet_id(namespace):
    _validate_subnet_id(namespace.node_subnet_id, "--node-subnet-id")


def _validate_subnet_id(subnet_id, name):
    if subnet_id is None or subnet_id == '':
        return
    if not is_valid_resource_id(subnet_id):
        raise CLIError(name + " is not a valid Azure resource ID.")


def validate_load_balancer_backend_pool_type(namespace):
    """validate load balancer backend pool type"""
    if namespace.load_balancer_backend_pool_type is not None:
        if namespace.load_balancer_backend_pool_type not in [
            CONST_LOAD_BALANCER_BACKEND_POOL_TYPE_NODE_IP,
            CONST_LOAD_BALANCER_BACKEND_POOL_TYPE_NODE_IPCONFIGURATION,
        ]:
            raise InvalidArgumentValueError(
                f"Invalid Load Balancer Backend Pool Type {namespace.load_balancer_backend_pool_type}, "
                "supported values are nodeIP and nodeIPConfiguration"
            )


def validate_nodepool_tags(ns):
    """ Extracts multiple space-separated tags in key[=value] format """
    if isinstance(ns.nodepool_tags, list):
        tags_dict = {}
        for item in ns.nodepool_tags:
            tags_dict.update(validate_tag(item))
        ns.nodepool_tags = tags_dict


def validate_node_public_ip_tags(ns):
    """ Extracts multiple space-separated tags in key[=value] format """
    if isinstance(ns.node_public_ip_tags, list):
        tags_dict = {}
        for item in ns.node_public_ip_tags:
            tags_dict.update(validate_tag(item))
        ns.node_public_ip_tags = tags_dict


def validate_node_public_ip_prefix_ids(ns):
    """Validate --node-public-ip-prefix-ids value and mutual exclusion with --node-public-ip-prefix-id."""
    ids_value = getattr(ns, "node_public_ip_prefix_ids", None)
    singular_value = getattr(ns, "node_public_ip_prefix_id", None)
    if ids_value and singular_value:
        raise MutuallyExclusiveArgumentError(
            "--node-public-ip-prefix-ids and --node-public-ip-prefix-id cannot be used at the same time."
        )
    if ids_value is not None:
        parsed = [x.strip() for x in ids_value.split(",") if x.strip()] if isinstance(ids_value, str) else ids_value
        if not parsed:
            raise InvalidArgumentValueError(
                "--node-public-ip-prefix-ids must contain at least one public IP prefix resource ID."
            )
        if len(parsed) > 2:
            raise InvalidArgumentValueError(
                "--node-public-ip-prefix-ids accepts at most two public IP prefix resource IDs "
                "(one IPv4 and one IPv6)."
            )
        for prefix_id in parsed:
            if not is_valid_resource_id(prefix_id):
                raise InvalidArgumentValueError(
                    f"'{prefix_id}' is not a valid Azure resource ID for --node-public-ip-prefix-ids."
                )


def validate_bastion_public_ip_id(namespace):
    if namespace.bastion_public_ip is None or namespace.bastion_public_ip == '':
        return
    if not is_valid_resource_id(namespace.bastion_public_ip):
        raise InvalidArgumentValueError(
            "--bastion-public-ip is not a valid Azure resource ID.")


def validate_nodepool_labels(namespace):
    """Validates that provided node labels is a valid format"""

    if hasattr(namespace, 'nodepool_labels'):
        labels = namespace.nodepool_labels
    else:
        labels = namespace.labels

    if labels is None:
        return

    if isinstance(labels, list):
        labels_dict = {}
        for item in labels:
            labels_dict.update(validate_label(item))
        after_validation_labels = labels_dict
    else:
        after_validation_labels = validate_label(labels)

    if hasattr(namespace, 'nodepool_labels'):
        namespace.nodepool_labels = after_validation_labels
    else:
        namespace.labels = after_validation_labels


def validate_label(label):
    """Validates that provided label is a valid format"""
    prefix_regex = re.compile(
        r"^[a-z0-9]([-a-z0-9]*[a-z0-9])?(\.[a-z0-9]([-a-z0-9]*[a-z0-9])?)*$")
    name_regex = re.compile(r"^([A-Za-z0-9][-A-Za-z0-9_.]*)?[A-Za-z0-9]$")
    value_regex = re.compile(r"^(([A-Za-z0-9][-A-Za-z0-9_.]*)?[A-Za-z0-9])?$")

    if label == "":
        return {}
    kv = label.split('=')
    if len(kv) != 2:
        raise CLIError(
            f"Invalid label: {label}. Label definition must be of format name=value."
        )
    name_parts = kv[0].split('/')
    if len(name_parts) == 1:
        name = name_parts[0]
    elif len(name_parts) == 2:
        prefix = name_parts[0]
        if not prefix or len(prefix) > 253:
            raise CLIError(
                f"Invalid label: {label}. Label prefix can't be empty or more than 253 chars."
            )
        if not prefix_regex.match(prefix):
            raise CLIError(
                f"Invalid label: {label}. Prefix part a DNS-1123 label must consist of lower case alphanumeric "
                "characters or '-', and must start and end with an alphanumeric character"
            )
        name = name_parts[1]
    else:
        raise CLIError(
            f"Invalid label: {label}. A qualified name must consist of alphanumeric characters, '-', '_' "
            "or '.', and must start and end with an alphanumeric character (e.g. 'MyName',  or "
            "'my.name',  or '123-abc') with an optional DNS subdomain prefix and '/' "
            "(e.g. 'example.com/MyName')"
        )

    # validate label name
    if not name or len(name) > 63:
        raise CLIError(
            f"Invalid label: {label}. Label name can't be empty or more than 63 chars."
        )
    if not name_regex.match(name):
        raise CLIError(
            f"Invalid label: {label}. A qualified name must consist of alphanumeric characters, '-', '_' "
            "or '.', and must start and end with an alphanumeric character (e.g. 'MyName',  or "
            "'my.name',  or '123-abc') with an optional DNS subdomain prefix and '/' (e.g. "
            "'example.com/MyName')"
        )

    # validate label value
    if len(kv[1]) > 63:
        raise CLIError(
            f"Invalid label: {label}. Label must be more than 63 chars."
        )
    if not value_regex.match(kv[1]):
        raise CLIError(
            f"Invalid label: {label}. A valid label must be an empty string or consist of alphanumeric "
            "characters, '-', '_' or '.', and must start and end with an alphanumeric character"
        )

    return {kv[0]: kv[1]}


def validate_max_surge(namespace):
    """validates parameters like max surge are positive integers or percents. less strict than RP"""
    if namespace.max_surge is None:
        return
    int_or_percent = namespace.max_surge
    if int_or_percent.endswith('%'):
        int_or_percent = int_or_percent.rstrip('%')

    try:
        if int(int_or_percent) < 0:
            raise CLIError("--max-surge must be positive")
    except ValueError:
        # pylint: disable=raise-missing-from
        raise CLIError("--max-surge should be an int or percentage")


def validate_max_unavailable(namespace):
    """validates parameters max unavailable are positive integers or percents."""
    if namespace.max_unavailable is None:
        return
    int_or_percent = namespace.max_unavailable
    if int_or_percent.endswith('%'):
        int_or_percent = int_or_percent.rstrip('%')

    try:
        if int(int_or_percent) < 0:
            raise CLIError("--max-unavailable must be positive")
    except ValueError:
        # pylint: disable=raise-missing-from
        raise CLIError("--max-unavailable should be an int or percentage")


def validate_max_blocked_nodes(namespace):
    """validates parameters max blocked nodes is positive integers or percents."""
    if namespace.max_blocked_nodes is None:
        return
    int_or_percent = namespace.max_blocked_nodes
    if int_or_percent.endswith('%'):
        int_or_percent = int_or_percent.rstrip('%s')

    try:
        if int(int_or_percent) < 0:
            raise InvalidArgumentValueError('--max-blocked-nodes must be be positive')
    except ValueError:
        # pylint: disable=raise-missing-from
        raise InvalidArgumentValueError('--max-blocked-nodes should be an int or percentage')


def validate_drain_batch_size(namespace):
    """validates drain batch size parameter as non-zero integers or percentages."""
    if namespace.drain_batch_size is None:
        return
    int_or_percent = namespace.drain_batch_size
    if int_or_percent.endswith('%'):
        int_or_percent = int_or_percent.rstrip('%')

    try:
        value = int(int_or_percent)
        if value <= 0:
            raise InvalidArgumentValueError('--drain-batch-size must be a non-zero value')
    except ValueError:
        # pylint: disable=raise-missing-from
        raise InvalidArgumentValueError('--drain-batch-size should be an integer or percentage (e.g., "5" or "50%")')


def validate_assign_identity(namespace):
    if namespace.assign_identity is not None:
        if namespace.assign_identity == '':
            return
        if not is_valid_resource_id(namespace.assign_identity):
            raise CLIError(
                "--assign-identity is not a valid Azure resource ID.")


def _recognize_addons(addon_args):
    for addon_arg in addon_args:
        if addon_arg not in ADDONS:
            matches = _fuzzy_match(addon_arg, list(ADDONS))
            matches = str(matches)[1:-1]
            all_addons = list(ADDONS)
            all_addons = str(all_addons)[1:-1]
            if not matches:
                raise CLIError(
                    f"The addon \"{addon_arg}\" is not a recognized addon option. Possible options: {all_addons}")

            raise CLIError(
                f"The addon \"{addon_arg}\" is not a recognized addon option. Did you mean {matches}? Possible options: {all_addons}")  # pylint:disable=line-too-long


def validate_addon(namespace):
    if not hasattr(namespace, 'addon'):
        return
    addon = namespace.addon
    if ',' in addon:
        raise CLIError("Please pick only 1 addon.")
    _recognize_addons([addon])


def validate_addons(namespace):
    if not hasattr(namespace, 'addons'):
        return
    addons = namespace.addons
    addon_args = addons.split(',')
    _recognize_addons(addon_args)


def validate_pod_identity_pod_labels(namespace):
    if not hasattr(namespace, 'pod_labels'):
        return
    labels = namespace.pod_labels

    if labels is None:
        # no specify any labels
        namespace.pod_labels = {}
        return

    if isinstance(labels, list):
        labels_dict = {}
        for item in labels:
            labels_dict.update(validate_label(item))
        after_validation_labels = labels_dict
    else:
        after_validation_labels = validate_label(labels)

    namespace.pod_labels = after_validation_labels


def validate_pod_identity_resource_name(attr_name, required):
    "Validate custom resource name for pod identity addon."

    def validator(namespace):
        if not hasattr(namespace, attr_name):
            return

        attr_value = getattr(namespace, attr_name)
        if not attr_value:
            if required:
                raise CLIError('--name is required')
            # set empty string for the resource name
            attr_value = ''

        setattr(namespace, attr_name, attr_value)

    return validator


def validate_pod_identity_resource_namespace(namespace):
    "Validate custom resource name for pod identity addon."
    if not hasattr(namespace, 'namespace'):
        return

    namespace_value = namespace.namespace
    if not namespace_value:
        # namespace cannot be empty
        raise CLIError('--namespace is required')


def validate_assign_kubelet_identity(namespace):
    if namespace.assign_kubelet_identity is not None:
        if namespace.assign_kubelet_identity == '':
            return
        if not is_valid_resource_id(namespace.assign_kubelet_identity):
            raise CLIError(
                "--assign-kubelet-identity is not a valid Azure resource ID.")


def validate_snapshot_name(namespace):
    """Validates a nodepool snapshot name to be alphanumeric and dashes."""
    rfc1123_regex = re.compile(
        r'^([a-zA-Z0-9]|[a-zA-Z0-9][a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])(\.([a-zA-Z0-9]|[a-zA-Z0-9][a-zA-Z0-9\-]{0,61}[a-zA-Z0-9]))*$')  # pylint:disable=line-too-long
    found = rfc1123_regex.findall(namespace.snapshot_name)
    if not found:
        raise InvalidArgumentValueError('--name cannot exceed 63 characters and can only contain '
                                        'letters, numbers, or dashes (-).')


def validate_nodepool_id(namespace):
    if not is_valid_resource_id(namespace.nodepool_id):
        raise InvalidArgumentValueError(
            "--nodepool-id is not a valid Azure resource ID.")


def validate_cluster_id(namespace):
    if not is_valid_resource_id(namespace.cluster_id):
        raise InvalidArgumentValueError(
            "--cluster-id is not a valid Azure resource ID.")


def validate_snapshot_id(namespace):
    if namespace.snapshot_id:
        if not is_valid_resource_id(namespace.snapshot_id):
            raise InvalidArgumentValueError(
                "--snapshot-id is not a valid Azure resource ID.")


def validate_cluster_snapshot_id(namespace):
    if namespace.cluster_snapshot_id:
        if not is_valid_resource_id(namespace.cluster_snapshot_id):
            raise InvalidArgumentValueError(
                "--cluster-snapshot-id is not a valid Azure resource ID.")


def validate_host_group_id(namespace):
    if namespace.host_group_id:
        if not is_valid_resource_id(namespace.host_group_id):
            raise InvalidArgumentValueError(
                "--host-group-id is not a valid Azure resource ID.")


def validate_crg_id(namespace):
    if namespace.crg_id:
        if not is_valid_resource_id(namespace.crg_id):
            raise InvalidArgumentValueError(
                "--crg-id is not a valid Azure resource ID.")


def validate_capacity_reservation_group(namespace):
    if namespace.capacity_reservation_group:
        if not is_valid_resource_id(namespace.capacity_reservation_group):
            raise InvalidArgumentValueError(
                "--capacity-reservation-group is not a valid Azure resource ID.")


def validate_azure_keyvault_kms_key_id(namespace):
    key_id = namespace.azure_keyvault_kms_key_id
    if key_id:
        https_prefix = "https://"
        if not key_id.startswith(https_prefix):
            err_msg = (
                "--azure-keyvault-kms-key-id is not a valid Key Vault key ID. "
                "See https://docs.microsoft.com/en-us/azure/key-vault/general/about-keys-secrets-certificates#vault-name-and-object-name"  # pylint: disable=line-too-long
            )
            raise InvalidArgumentValueError(err_msg)
        segments = key_id[len(https_prefix):].split("/")
        if len(segments) < 3 or segments[1] != "keys":
            err_msg = (
                "--azure-keyvault-kms-key-id is not a valid Key Vault key ID. "
                "See https://docs.microsoft.com/en-us/azure/key-vault/general/about-keys-secrets-certificates#vault-name-and-object-name"  # pylint: disable=line-too-long
            )
            raise InvalidArgumentValueError(err_msg)
        if len(segments) > 3 and segments[3]:
            logger.warning(
                "The key ID provided to --azure-keyvault-kms-key-id is versioned, which selects the legacy "
                "KMS experience where key versions must be rotated manually. Provide an unversioned key ID "
                "to use the new KMS experience with automatic key version rotation. See "
                "https://learn.microsoft.com/en-us/azure/aks/kms-data-encryption-concepts for more details."
            )


def validate_azure_keyvault_kms_key_vault_resource_id(namespace):
    key_vault_resource_id = namespace.azure_keyvault_kms_key_vault_resource_id
    if key_vault_resource_id:
        if not is_valid_resource_id(key_vault_resource_id):
            raise InvalidArgumentValueError(
                "--azure-keyvault-kms-key-vault-resource-id is not a valid Azure resource ID."
            )

        try:
            parsed = parse_resource_id(key_vault_resource_id)
            provider = parsed.get('namespace', '').lower()
            if provider != 'microsoft.keyvault':
                raise InvalidArgumentValueError(
                    "--azure-keyvault-kms-key-vault-resource-id must reference a "
                    "Microsoft.KeyVault resource."
                )
            resource_type = parsed.get('type', '').lower()
            if resource_type not in ['vaults', 'managedhsms']:
                raise InvalidArgumentValueError(
                    "--azure-keyvault-kms-key-vault-resource-id must reference a Key Vault "
                    "(vaults) or Managed HSM (managedHSMs)."
                )
        except InvalidArgumentValueError:
            # Re-raise our validation errors
            raise
        except Exception as ex:
            raise InvalidArgumentValueError(
                f"--azure-keyvault-kms-key-vault-resource-id parsing failed: {str(ex)}"
            )


def validate_bootstrap_container_registry_resource_id(namespace):
    container_registry_resource_id = namespace.bootstrap_container_registry_resource_id
    if container_registry_resource_id is None or container_registry_resource_id == '':
        return
    if not is_valid_resource_id(container_registry_resource_id):
        raise InvalidArgumentValueError("--bootstrap-container-registry-resource-id is not a valid Azure resource ID.")


def validate_custom_ca_trust_certificates(namespace):
    """Validates Custom CA Trust Certificates can only be used on Linux."""
    if namespace.custom_ca_trust_certificates is not None and namespace.custom_ca_trust_certificates != "":
        if hasattr(namespace, 'os_type') and namespace.os_type != "Linux":
            raise ArgumentUsageError(
                '--custom-ca-trust-certificates can only be set for linux nodepools')


def validate_disable_windows_outbound_nat(namespace):
    """Validates disable_windows_outbound_nat can only be used on Windows."""
    if namespace.disable_windows_outbound_nat:
        if hasattr(namespace, 'os_type') and str(namespace.os_type).lower() != "windows":
            raise ArgumentUsageError(
                '--disable-windows-outbound-nat can only be set for Windows nodepools')


def validate_defender_config_parameter(namespace):
    if namespace.defender_config and not namespace.enable_defender:
        raise RequiredArgumentMissingError("Please specify --enable-defnder")


def validate_defender_disable_and_enable_parameters(namespace):
    if namespace.disable_defender and namespace.enable_defender:
        raise ArgumentUsageError('Providing both --disable-defender and --enable-defender flags is invalid')


def validate_force_upgrade_disable_and_enable_parameters(namespace):
    if namespace.disable_force_upgrade and namespace.enable_force_upgrade:
        raise MutuallyExclusiveArgumentError(
            'Providing both --disable-force-upgrade and --enable-force-upgrade flags is invalid'
        )


def validate_upgrade_gate_disable_and_enable_parameters(namespace):
    if namespace.disable_upgrade_gate and namespace.enable_upgrade_gate:
        raise MutuallyExclusiveArgumentError(
            'Providing both --disable-upgrade-gate and --enable-upgrade-gate flags is invalid'
        )


def sanitize_resource_id(resource_id):
    resource_id = resource_id.strip()
    if not resource_id.startswith("/"):
        resource_id = "/" + resource_id
    if resource_id.endswith("/"):
        resource_id = resource_id.rstrip("/")
    return resource_id.lower()


def validate_azuremonitorworkspaceresourceid(namespace):
    resource_id = namespace.azure_monitor_workspace_resource_id
    if resource_id is None:
        return
    resource_id = sanitize_resource_id(resource_id)
    if (
        bool(
            re.match(
                r"/subscriptions/.*/resourcegroups/.*/providers/microsoft.monitor/accounts/.*",
                resource_id,
            )
        )
    ) is False:
        raise ArgumentUsageError(
            "--azure-monitor-workspace-resource-id not in the correct format. It should match "
            "`/subscriptions/<subscriptionId>/resourceGroups/<resourceGroupName>/providers/microsoft.monitor/accounts/<resourceName>`"  # pylint: disable=line-too-long
        )


def validate_grafanaresourceid(namespace):
    resource_id = namespace.grafana_resource_id
    if resource_id is None:
        return
    resource_id = sanitize_resource_id(resource_id)
    if (
        bool(
            re.match(
                r"/subscriptions/.*/resourcegroups/.*/providers/microsoft.dashboard/grafana/.*",
                resource_id,
            )
        )
    ) is False:
        raise ArgumentUsageError(
            "--grafana-resource-id not in the correct format. It should match "
            "`/subscriptions/<subscriptionId>/resourceGroups/<resourceGroupName>/providers/microsoft.dashboard/grafana/<resourceName>`"  # pylint: disable=line-too-long
        )


def validate_allowed_host_ports(namespace):
    if hasattr(namespace, "nodepool_allowed_host_ports"):
        host_ports = namespace.nodepool_allowed_host_ports
    else:
        host_ports = namespace.allowed_host_ports
    if not host_ports:
        return

    regex = re.compile(r'^((\d+)|(\d+-\d+))/(tcp|udp)$')
    for port_range in host_ports.split(","):
        found = regex.findall(port_range)
        if found:
            continue
        raise InvalidArgumentValueError(
            "--allowed-host-ports must be a comma-separated list of port ranges "
            "in the format of <port-range>/<protocol>"
        )


def validate_application_security_groups(namespace):
    is_nodepool_operation = False
    if hasattr((namespace), "nodepool_asg_ids"):
        is_nodepool_operation = True
        asg_ids = namespace.nodepool_asg_ids
        host_ports = namespace.nodepool_allowed_host_ports
    else:
        asg_ids = namespace.asg_ids
        host_ports = namespace.allowed_host_ports

    if not asg_ids:
        return

    if not host_ports:
        if is_nodepool_operation:
            raise ArgumentUsageError(
                '--nodepool-asg-ids must be used with --nodepool-allowed-host-ports'
            )
        raise ArgumentUsageError(
            '--asg-ids must be used with --allowed-host-ports'
        )

    for asg in asg_ids.split(","):
        if not is_valid_resource_id(asg):
            raise InvalidArgumentValueError(asg + " is not a valid Azure resource ID.")


def validate_utc_offset(namespace):
    """Validates --utc-offset for aks maintenanceconfiguration add/update commands."""
    if namespace.utc_offset is None:
        return
    utc_offset_regex = re.compile(r'^[+-]\d{2}:\d{2}$')
    found = utc_offset_regex.findall(namespace.utc_offset)
    if not found:
        raise InvalidArgumentValueError(
            '--utc-offset must be in format: "+/-HH:mm". For example, "+05:30" and "-12:00".'
        )


def validate_start_date(namespace):
    """Validates --start-date for aks maintenanceconfiguration add/update commands."""
    if namespace.start_date is None:
        return
    start_dt_regex = re.compile(r'^\d{4}-\d{2}-\d{2}$')
    found = start_dt_regex.findall(namespace.start_date)
    if not found:
        raise InvalidArgumentValueError('--start-date must be in format: "yyyy-MM-dd". For example, "2023-01-01".')


def validate_start_time(namespace):
    """Validates --start-time for aks maintenanceconfiguration add/update commands."""
    if namespace.start_time is None:
        return
    start_time_regex = re.compile(r'^\d{2}:\d{2}$')
    found = start_time_regex.findall(namespace.start_time)
    if not found:
        raise InvalidArgumentValueError('--start-time must be in format "HH:mm". For example, "09:30" and "17:00".')


def validate_duration_hours(namespace):
    """Validates --duration for aks maintenancewindow / maintenanceconfiguration commands.

    The RP enforces 4-24 hours; fail locally with a clear argparse error
    instead of letting the user discover the constraint via an opaque
    server-side 400.
    """
    if namespace.duration_hours is None:
        return
    if not isinstance(namespace.duration_hours, int) or namespace.duration_hours < 4 or namespace.duration_hours > 24:
        raise InvalidArgumentValueError(
            f'--duration must be an integer between 4 and 24 hours (inclusive). Got: {namespace.duration_hours}.'
        )


def validate_os_sku(namespace):
    os_sku = namespace.os_sku
    if os_sku in [CONST_OS_SKU_MARINER, CONST_OS_SKU_CBLMARINER]:
        logger.warning(
            'The osSKU "%s" should be used going forward instead of "%s" or "%s". '
            'The osSKUs "%s" and "%s" will eventually be deprecated.',
            CONST_OS_SKU_AZURELINUX,
            CONST_OS_SKU_CBLMARINER,
            CONST_OS_SKU_MARINER,
            CONST_OS_SKU_CBLMARINER,
            CONST_OS_SKU_MARINER,
        )


def validate_azure_service_mesh_revision(namespace):
    """Validates the user provided revision parameter for azure service mesh commands."""
    if namespace.revision is None:
        return
    revision = namespace.revision
    asm_revision_regex = re.compile(r'^asm-\d+-\d+$')
    found = asm_revision_regex.findall(revision)
    if not found:
        raise InvalidArgumentValueError(f"Revision {revision} is not supported by the service mesh add-on.")


def validate_asm_egress_name(namespace):
    if namespace.istio_egressgateway_name is None:
        return
    name = namespace.istio_egressgateway_name
    asm_egress_name_regex = re.compile(r'^[a-z0-9]([-a-z0-9]*[a-z0-9])?(.[a-z0-9]([-a-z0-9]*[a-z0-9])?)*$')
    match = asm_egress_name_regex.match(name)
    if not match or len(name) > CONST_AZURE_SERVICE_MESH_MAX_EGRESS_NAME_LENGTH:
        raise InvalidArgumentValueError(
            f"Istio egress name {name} is invalid. Name must be between 1 and "
            f"{CONST_AZURE_SERVICE_MESH_MAX_EGRESS_NAME_LENGTH} characters, must consist of lower case alphanumeric "
            "characters, '-' or '.', and must start and end with an alphanumeric character."
        )


def validate_os_disk_full_caching(namespace):
    """Reject --enable-osdisk-full-caching when OS disk type is explicitly Managed.

    Full-cache OS disk requires Ephemeral storage; failing fast at the CLI gives
    a clearer error than waiting for an ARM round-trip.
    """
    if not getattr(namespace, "enable_os_disk_full_caching", False):
        return
    node_osdisk_type = getattr(namespace, "node_osdisk_type", None)
    if node_osdisk_type == CONST_OS_DISK_TYPE_MANAGED:
        raise ArgumentUsageError(
            "--enable-osdisk-full-caching requires Ephemeral OS disk; "
            "it cannot be used with --node-osdisk-type Managed."
        )


def validate_artifact_streaming(namespace):
    """Validates artifact streaming flags for mutual exclusivity and OS support."""
    enable_artifact_streaming = getattr(namespace, "enable_artifact_streaming", False)
    disable_artifact_streaming = getattr(namespace, "disable_artifact_streaming", False)

    if enable_artifact_streaming and disable_artifact_streaming:
        raise MutuallyExclusiveArgumentError(
            "Cannot specify both --enable-artifact-streaming and --disable-artifact-streaming at the same time."
        )

    if hasattr(namespace, "os_type") and str(namespace.os_type).lower() == "windows":
        if enable_artifact_streaming:
            raise ArgumentUsageError('--enable-artifact-streaming can only be set for Linux nodepools')
        if disable_artifact_streaming:
            raise ArgumentUsageError('--disable-artifact-streaming can only be set for Linux nodepools')


def validate_custom_endpoints(namespace):
    """Validates that custom endpoints do not contain protocol."""
    if not namespace.custom_endpoints:
        return

    if isinstance(namespace.custom_endpoints, list):
        for endpoint in namespace.custom_endpoints:
            if "://" in endpoint:
                raise InvalidArgumentValueError(f"Custom endpoint {endpoint} should not contain protocol.")


def validate_gateway_prefix_size(namespace):
    """Validates the gateway prefix size."""
    if namespace.gateway_prefix_size is not None:
        if not hasattr(namespace, 'mode') or namespace.mode != CONST_NODEPOOL_MODE_GATEWAY:
            raise ArgumentUsageError("--gateway-prefix-size can only be set for Gateway-mode nodepools")
        if namespace.gateway_prefix_size < 28 or namespace.gateway_prefix_size > 31:
            raise CLIError("--gateway-prefix-size must be in the range [28, 31]")


def validate_resource_group_parameter(namespace):
    """Validates that if the user specified the cluster name, resource group name is also specified and vice versa"""
    if namespace.resource_group_name and not namespace.cluster_name:
        raise RequiredArgumentMissingError("Please specify --cluster")
    if not namespace.resource_group_name and namespace.cluster_name:
        raise RequiredArgumentMissingError("Please specify --resource-group")


def validate_location_resource_group_cluster_parameters(namespace):
    """Validates location or cluster details are specified and not mutually exclusive"""
    location = namespace.location
    resource_group_name = namespace.resource_group_name
    cluster_name = namespace.cluster_name
    if not namespace.location and not namespace.cluster_name and not namespace.resource_group_name:
        raise RequiredArgumentMissingError(
            "You must specify --location or --resource-group and --cluster."
        )
    if location and (resource_group_name or cluster_name):
        raise RequiredArgumentMissingError(
            "You must specify --location or --resource-group and --cluster."
        )

    if location and resource_group_name and cluster_name:
        raise MutuallyExclusiveArgumentError(
            "Cannot specify --location and --resource-group and --cluster at the same time."
        )


def validate_opentelemetry_ports(namespace):
    """Validate that the OpenTelemetry HTTP and gRPC ports are in range and all distinct."""
    ports = [
        ("--opentelemetry-metrics-port-http", getattr(namespace, 'opentelemetry_metrics_port', None)),
        ("--opentelemetry-metrics-port-grpc", getattr(namespace, 'opentelemetry_metrics_port_grpc', None)),
        ("--opentelemetry-logs-traces-port-http", getattr(namespace, 'opentelemetry_logs_port', None)),
        ("--opentelemetry-logs-traces-port-grpc", getattr(namespace, 'opentelemetry_logs_traces_port_grpc', None)),
    ]

    # Validate port ranges
    for flag, port in ports:
        if port is not None and not (1 <= port <= 65535):
            raise ArgumentUsageError(
                f"OpenTelemetry port {flag} must be between 1 and 65535, got {port}."
            )

    # All specified OpenTelemetry ports (HTTP and gRPC, metrics and logs/traces) must be distinct
    specified = [(flag, port) for flag, port in ports if port is not None]
    for i in range(len(specified)):
        for j in range(i + 1, len(specified)):
            if specified[i][1] == specified[j][1]:
                raise ArgumentUsageError(
                    "OpenTelemetry ports must all be different. "
                    f"{specified[i][0]} and {specified[j][0]} cannot both be set to {specified[i][1]}."
                )


def validate_opentelemetry_metrics_dependencies(namespace):
    """Validate OpenTelemetry metrics dependencies for create operations."""
    enable_otlp_metrics = getattr(namespace, 'enable_opentelemetry_metrics', False)
    disable_otlp_metrics = getattr(namespace, 'disable_opentelemetry_metrics', False)
    # Try both new and deprecated parameter names for Azure Monitor metrics
    enable_azure_monitor_metrics = getattr(namespace, 'enable_azure_monitor_metrics', False)
    enable_azuremonitormetrics = getattr(namespace, 'enable_azuremonitormetrics', False)  # deprecated flag

    # Check mutual exclusion
    if enable_otlp_metrics and disable_otlp_metrics:
        raise MutuallyExclusiveArgumentError(
            "Cannot specify both --enable-opentelemetry-metrics and --disable-opentelemetry-metrics at the same time."
        )

    # Check if trying to enable OTLP metrics without Azure Monitor metrics
    # For create operations, require explicit Azure Monitor enablement
    azure_monitor_enabled_via_params = enable_azure_monitor_metrics or enable_azuremonitormetrics

    if enable_otlp_metrics and not azure_monitor_enabled_via_params:
        raise ArgumentUsageError(
            "OpenTelemetry metrics requires Azure Monitor metrics to be enabled. "
            "Please add --enable-azure-monitor-metrics or --enable-azuremonitormetrics to your command."
        )


def validate_opentelemetry_metrics_dependencies_for_update(namespace):
    """Validate OpenTelemetry metrics dependencies for update operations."""
    enable_otlp_metrics = getattr(namespace, 'enable_opentelemetry_metrics', False)
    disable_otlp_metrics = getattr(namespace, 'disable_opentelemetry_metrics', False)

    # Check mutual exclusion
    if enable_otlp_metrics and disable_otlp_metrics:
        raise MutuallyExclusiveArgumentError(
            "Cannot specify both --enable-opentelemetry-metrics and --disable-opentelemetry-metrics at the same time."
        )

    # For update operations, validation is deferred to the decorator where we have access
    # to the cluster's Azure Monitor profile


def validate_opentelemetry_logs_dependencies(namespace):
    """Validate OpenTelemetry logs dependencies for create operations."""
    enable_otlp_logs = getattr(namespace, 'enable_opentelemetry_logs', False)
    disable_otlp_logs = getattr(namespace, 'disable_opentelemetry_logs', False)
    enable_azure_monitor_logs = getattr(namespace, 'enable_azure_monitor_logs', False)
    enable_addons = getattr(namespace, 'enable_addons', None)

    # Check mutual exclusion
    if enable_otlp_logs and disable_otlp_logs:
        raise MutuallyExclusiveArgumentError(
            "Cannot specify both --enable-opentelemetry-logs-traces and --disable-opentelemetry-logs-traces at the same time."
        )

    # Check if trying to enable OTLP logs without Azure Monitor
    # For create operations, require explicit Azure Monitor enablement via either:
    # 1. --enable-azure-monitor-logs
    # 2. --enable-addons monitoring
    azure_monitor_logs_enabled = (enable_azure_monitor_logs or
                                  (enable_addons and 'monitoring' in enable_addons))

    if enable_otlp_logs and not azure_monitor_logs_enabled:
        raise ArgumentUsageError(
            "OpenTelemetry logs requires Azure Monitor logs to be enabled. "
            "Please add --enable-azure-monitor-logs to your command."
        )


def validate_opentelemetry_logs_dependencies_for_update(namespace):
    """Validate OpenTelemetry logs dependencies for update operations."""
    enable_otlp_logs = getattr(namespace, 'enable_opentelemetry_logs', False)
    disable_otlp_logs = getattr(namespace, 'disable_opentelemetry_logs', False)

    # Check mutual exclusion
    if enable_otlp_logs and disable_otlp_logs:
        raise MutuallyExclusiveArgumentError(
            "Cannot specify both --enable-opentelemetry-logs-traces and --disable-opentelemetry-logs-traces at the same time."
        )
    # For update operations, validation is deferred to the decorator where we have access
    # to the cluster's Azure Monitor profile


def validate_opentelemetry_ports_not_disabled(namespace):
    """Reject OpenTelemetry port flags that target a receiver being disabled.

    The decorator's port getters enforce this too, but only after cleanup of the
    Azure Monitor collection resources has already run. Validating here fails the
    command before any destructive work happens.
    """
    metrics_disables = (
        ("--disable-azure-monitor-metrics", "disable_azure_monitor_metrics"),
        ("--disable-opentelemetry-metrics", "disable_opentelemetry_metrics"),
    )
    logs_traces_disables = (
        ("--disable-azure-monitor-logs", "disable_azure_monitor_logs"),
        ("--disable-opentelemetry-logs-traces", "disable_opentelemetry_logs"),
    )
    ports = (
        ("--opentelemetry-metrics-port-http", "opentelemetry_metrics_port", metrics_disables),
        ("--opentelemetry-metrics-port-grpc", "opentelemetry_metrics_port_grpc", metrics_disables),
        ("--opentelemetry-logs-traces-port-http", "opentelemetry_logs_port", logs_traces_disables),
        ("--opentelemetry-logs-traces-port-grpc", "opentelemetry_logs_traces_port_grpc", logs_traces_disables),
    )
    for port_flag, port_attr, disables in ports:
        if getattr(namespace, port_attr, None) is None:
            continue
        for disable_flag, disable_attr in disables:
            if getattr(namespace, disable_attr, False):
                raise InvalidArgumentValueError(
                    f"{port_flag} cannot be specified when {disable_flag} is used."
                )


def validate_azure_monitor_and_opentelemetry_for_create(namespace):
    """Main validator for Azure Monitor and OpenTelemetry configurations for create operations."""
    # Run all OpenTelemetry-related validations
    validate_opentelemetry_ports(namespace)
    validate_opentelemetry_ports_not_disabled(namespace)
    validate_opentelemetry_metrics_dependencies(namespace)
    validate_opentelemetry_logs_dependencies(namespace)


def validate_azure_monitor_and_opentelemetry_for_update(namespace):
    """Main validator for Azure Monitor and OpenTelemetry configurations for update operations."""
    # Run all OpenTelemetry-related validations
    validate_opentelemetry_ports(namespace)
    validate_opentelemetry_ports_not_disabled(namespace)
    validate_opentelemetry_metrics_dependencies_for_update(namespace)
    validate_opentelemetry_logs_dependencies_for_update(namespace)


def _reject_msi_auth_flag_with_azure_monitor_logs(namespace, explicit_values):
    """Reject --enable-msi-auth-for-monitoring alongside --enable-azure-monitor-logs.

    Onboarding through the Azure Monitor profile is managed identity only, so the auth flag has no
    meaning there. ``explicit_values`` differs by command because the flag's default does: it is
    ``True`` on create, where only an explicit ``false`` is distinguishable from the default, and
    ``None`` on update, where any value is explicit.
    """
    if not getattr(namespace, "enable_azure_monitor_logs", False):
        return
    if getattr(namespace, "enable_msi_auth_for_monitoring", None) in explicit_values:
        raise MutuallyExclusiveArgumentError(
            "Cannot specify both '--enable-azure-monitor-logs' and "
            "'--enable-msi-auth-for-monitoring'. '--enable-azure-monitor-logs' onboards through "
            "the Azure Monitor profile, which always uses managed identity authentication."
        )


def validate_azure_monitor_logs_and_enable_addons(namespace):
    """Validate that enable_azure_monitor_logs and enable_addons don't conflict."""
    if hasattr(namespace, 'enable_azure_monitor_logs') and namespace.enable_azure_monitor_logs:
        if hasattr(namespace, 'enable_addons') and namespace.enable_addons:
            if 'monitoring' in namespace.enable_addons:
                raise ArgumentUsageError(
                    "Cannot specify both '--enable-azure-monitor-logs' and '--enable-addons monitoring'. "
                    "Use either '--enable-azure-monitor-logs' or '--enable-addons monitoring'."
                )
    # On create the flag defaults to True, so only an explicit false is detectable here.
    _reject_msi_auth_flag_with_azure_monitor_logs(namespace, (False,))


def validate_azure_monitor_logs_enable_disable(namespace):
    """Validate that enable and disable azure monitor logs parameters don't conflict."""
    if (hasattr(namespace, 'enable_azure_monitor_logs') and namespace.enable_azure_monitor_logs and
            hasattr(namespace, 'disable_azure_monitor_logs') and namespace.disable_azure_monitor_logs):
        raise ArgumentUsageError(
            "Cannot specify both '--enable-azure-monitor-logs' and '--disable-azure-monitor-logs'. "
            "Use either '--enable-azure-monitor-logs' or '--disable-azure-monitor-logs'."
        )
    # On update the flag defaults to None, so any value is an explicit use.
    _reject_msi_auth_flag_with_azure_monitor_logs(namespace, (True, False))


def _specified_container_insights_setting_flags(namespace):
    """Return the AMP containerInsights tuning flags explicitly present on the command line."""
    flags = []
    if getattr(namespace, 'syslog_port', None) is not None:
        flags.append("--syslog-port")
    if getattr(namespace, 'enable_prometheus_metrics_scraping', False):
        flags.append("--enable-prometheus-metrics-scraping")
    if getattr(namespace, 'disable_prometheus_metrics_scraping', False):
        flags.append("--disable-prometheus-metrics-scraping")
    return flags


def _validate_container_insights_settings_common(namespace):
    """Validations for the containerInsights tuning flags that do not depend on cluster state."""
    if (getattr(namespace, 'enable_prometheus_metrics_scraping', False) and
            getattr(namespace, 'disable_prometheus_metrics_scraping', False)):
        raise MutuallyExclusiveArgumentError(
            "Cannot specify both --enable-prometheus-metrics-scraping and "
            "--disable-prometheus-metrics-scraping at the same time."
        )

    syslog_port = getattr(namespace, 'syslog_port', None)
    if syslog_port is not None and not 1 <= syslog_port <= 65535:
        raise InvalidArgumentValueError(
            f"--syslog-port must be a valid TCP port between 1 and 65535, got {syslog_port}."
        )

    flags = _specified_container_insights_setting_flags(namespace)
    if flags and getattr(namespace, 'disable_azure_monitor_logs', False):
        raise ArgumentUsageError(
            f"{', '.join(flags)} cannot be specified with --disable-azure-monitor-logs."
        )


def validate_container_insights_settings_for_create(namespace):
    """Validate the containerInsights tuning flags for create operations."""
    _validate_container_insights_settings_common(namespace)

    flags = _specified_container_insights_setting_flags(namespace)
    if flags and not getattr(namespace, 'enable_azure_monitor_logs', False):
        raise ArgumentUsageError(
            f"{', '.join(flags)} requires Azure Monitor logs to be enabled. "
            "Please add --enable-azure-monitor-logs to your command."
        )


def validate_container_insights_settings_for_update(namespace):
    """Validate the containerInsights tuning flags for update operations."""
    _validate_container_insights_settings_common(namespace)
    # Whether Azure Monitor logs is already enabled on the cluster is only visible once the
    # ManagedCluster has been fetched, so that dependency check is deferred to the decorator.


def validate_nat_gateway_managed_outbound_ipv6_count(namespace):
    """validate NAT gateway profile managed outbound IPv6 count"""
    if namespace.nat_gateway_managed_outbound_ipv6_count is not None:
        if (namespace.nat_gateway_managed_outbound_ipv6_count < 1 or
                namespace.nat_gateway_managed_outbound_ipv6_count > 16):
            raise InvalidArgumentValueError(
                "--nat-gateway-managed-outbound-ipv6-count "
                "must be in the range [1,16]"
            )


def _reject_legacy_managed_nat_gateway_v2(namespace):
    """Reject the retired ``managedNATGatewayV2`` outbound type value.

    This extension targets the GA-aligned api-version, where NAT Gateway V2 is expressed as
    ``--outbound-type managedNATGateway --outbound-type-sku StandardV2`` and the legacy
    ``managedNATGatewayV2`` string is rejected by the server. Fail fast locally with an actionable
    message instead of surfacing the RP's 400.
    """
    if getattr(namespace, 'outbound_type', None) == 'managedNATGatewayV2':
        raise InvalidArgumentValueError(
            "--outbound-type managedNATGatewayV2 is no longer supported. "
            "Use --outbound-type managedNATGateway --outbound-type-sku StandardV2 instead."
        )


def validate_nat_gateway_v2_params(namespace):
    """Validate V2-only NAT gateway params on create.

    V2-only params (managed IPv6 count, BYO outbound IPs / IP prefixes) drive building a NAT gateway
    profile and require the managed NAT gateway outbound type with the StandardV2 SKU
    (``--outbound-type managedNATGateway --outbound-type-sku StandardV2``); the Standard (V1) SKU
    cannot carry them. On create --outbound-type must be set explicitly to managedNATGateway;
    omitting it defaults the cluster to loadBalancer and produces an incompatible request.
    """
    _reject_legacy_managed_nat_gateway_v2(namespace)
    v2_params = [
        getattr(namespace, 'nat_gateway_managed_outbound_ipv6_count', None),
        getattr(namespace, 'nat_gateway_outbound_ip_ids', None),
        getattr(namespace, 'nat_gateway_outbound_ip_prefix_ids', None),
    ]
    if not any(p is not None for p in v2_params):
        return
    outbound_type = getattr(namespace, 'outbound_type', None)
    sku = getattr(namespace, 'nat_gateway_sku', None)
    if outbound_type != 'managedNATGateway' or sku == 'Standard':
        raise InvalidArgumentValueError(
            "--nat-gateway-managed-outbound-ipv6-count, "
            "--nat-gateway-outbound-ips, and "
            "--nat-gateway-outbound-ip-prefixes are only valid with "
            "--outbound-type managedNATGateway and --outbound-type-sku StandardV2; "
            "specify --outbound-type managedNATGateway explicitly."
        )


def validate_nat_gateway_v2_params_for_update(namespace):
    """Validate V2-only NAT gateway params on update.

    Unlike create, --outbound-type may be omitted when the cluster is already managed NAT gateway;
    only an explicit non-managed-NAT-gateway outbound type or the Standard SKU is rejected here. The
    update decorator additionally verifies the cluster's existing outbound type.
    """
    _reject_legacy_managed_nat_gateway_v2(namespace)
    v2_params = [
        getattr(namespace, 'nat_gateway_managed_outbound_ipv6_count', None),
        getattr(namespace, 'nat_gateway_outbound_ip_ids', None),
        getattr(namespace, 'nat_gateway_outbound_ip_prefix_ids', None),
    ]
    if not any(p is not None for p in v2_params):
        return
    outbound_type = getattr(namespace, 'outbound_type', None)
    sku = getattr(namespace, 'nat_gateway_sku', None)
    if (outbound_type is not None and outbound_type != 'managedNATGateway') or sku == 'Standard':
        raise InvalidArgumentValueError(
            "--nat-gateway-managed-outbound-ipv6-count, "
            "--nat-gateway-outbound-ips, and "
            "--nat-gateway-outbound-ip-prefixes are only valid with "
            "--outbound-type managedNATGateway and --outbound-type-sku StandardV2."
        )


def validate_prepared_image_specification_id(namespace):
    if namespace.prepared_image_specification_id:
        if not is_valid_resource_id(namespace.prepared_image_specification_id):
            raise InvalidArgumentValueError(
                "--prepared-image-specification-id is not a valid Azure resource ID."
            )
        parsed = parse_resource_id(namespace.prepared_image_specification_id)
        resource_type = (parsed.get("type", "") + "/" + parsed.get("resource_type", "")).lower()
        resource_namespace = parsed.get("namespace", "").lower()
        if resource_namespace != "microsoft.containerservice" or \
                resource_type != "preparedimagespecifications/versions":
            raise InvalidArgumentValueError(
                "--prepared-image-specification-id must be a resource ID of type "
                "Microsoft.ContainerService/preparedImageSpecifications/versions."
            )


def validate_outbound_type_sku(namespace):
    """Validate --outbound-type-sku on create (managed NAT gateway SKU).

    The SKU only applies to the managed NAT gateway outbound type and, on create, drives building a
    NAT gateway profile. --outbound-type must therefore be set explicitly to managedNATGateway;
    omitting it defaults the cluster to loadBalancer and produces an incompatible request. Region
    availability and downgrade (StandardV2 -> Standard) rules are enforced server-side by the RP.
    """
    sku = getattr(namespace, 'nat_gateway_sku', None)
    if sku is None:
        return
    outbound_type = getattr(namespace, 'outbound_type', None)
    if outbound_type != 'managedNATGateway':
        raise InvalidArgumentValueError(
            "--outbound-type-sku is only valid with --outbound-type managedNATGateway; "
            "specify --outbound-type managedNATGateway explicitly."
        )


def validate_outbound_type_sku_for_update(namespace):
    """Validate --outbound-type-sku on update (managed NAT gateway SKU).

    Unlike create, --outbound-type may be omitted when the cluster is already managed NAT gateway;
    only an explicit non-managed-NAT-gateway outbound type is rejected.
    """
    sku = getattr(namespace, 'nat_gateway_sku', None)
    if sku is None:
        return
    outbound_type = getattr(namespace, 'outbound_type', None)
    if outbound_type is not None and outbound_type != 'managedNATGateway':
        raise InvalidArgumentValueError(
            "--outbound-type-sku is only valid with --outbound-type managedNATGateway."
        )


def validate_action_group_id(namespace):
    """Validate that --action-group-id refers to a Microsoft.Insights/actionGroups resource.

    An unset or empty value is allowed: the RP accepts an empty actionGroupId, and the CLI
    always sends the key so the required-property contract is satisfied.
    """
    action_group_id = getattr(namespace, "action_group_id", None)
    if not action_group_id:
        return
    if not is_valid_resource_id(action_group_id):
        raise InvalidArgumentValueError(
            f"--action-group-id is not a valid Azure resource ID: {action_group_id}"
        )
    parsed = parse_resource_id(action_group_id)
    provider_namespace = (parsed.get("namespace") or "").lower()
    resource_type = (parsed.get("type") or "").lower()
    if provider_namespace != "microsoft.insights" or resource_type != "actiongroups":
        raise InvalidArgumentValueError(
            "--action-group-id must reference a Microsoft.Insights/actionGroups resource, "
            f"got: {action_group_id}"
        )
