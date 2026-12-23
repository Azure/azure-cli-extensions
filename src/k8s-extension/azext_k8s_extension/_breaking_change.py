# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

try:
    from azure.cli.core.breaking_change import (
        AzCLIOtherChange, print_conditional_breaking_change, register_conditional_breaking_change
    )
except ModuleNotFoundError as error:
    # CLI versions before 2.64 lack the announcement API.
    if error.name != "azure.cli.core.breaking_change":
        raise
    print_conditional_breaking_change = None

_TAG = "VirtualNodesDelete"
_VERSION = "2.0.0"
_MESSAGE = (
    f"Planned breaking change in k8s-extension {_VERSION}: deleting Microsoft.virtualnodes, even with --force, "
    "will require AKS user credentials, Kubernetes API access, kubelogin for Entra clusters, and permission "
    "to list Nodes and to list StatefulSets and Pods across all namespaces. Move workloads off the virtual "
    "nodes before uninstalling. Any Pods still assigned to those nodes, including completed or terminating "
    "Pods, will block deletion."
)

if print_conditional_breaking_change is not None:
    register_conditional_breaking_change(
        _TAG, AzCLIOtherChange("k8s-extension delete", _MESSAGE, target_version=_VERSION)
    )


def warn_virtual_nodes_delete(cli_ctx, logger):
    if print_conditional_breaking_change is None:
        logger.warning(_MESSAGE)
    else:
        print_conditional_breaking_change(cli_ctx, _TAG, custom_logger=logger)
