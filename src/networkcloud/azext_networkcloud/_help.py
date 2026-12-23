# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
#
# Custom help for commands synthesized by aaz-dev-tools.
# --------------------------------------------------------------------------------------------

# pylint: disable=line-too-long
# pylint: disable=too-many-lines

from knack.help_files import helps


_WAIT_IDENTIFIERS = {
    "accessbridge": '--name "Bastion"',
    "baremetalmachine": '--name "bareMetalMachineName"',
    "cloudservicesnetwork": '--name "cloudServicesNetworkName"',
    "cluster": '--name "clusterName"',
    "cluster baremetalmachinekeyset": '--cluster-name "clusterName" --name "bareMetalMachineKeySetName"',
    "cluster bmckeyset": '--cluster-name "clusterName" --name "bmcKeySetName"',
    "cluster metricsconfiguration": '--cluster-name "clusterName" --name "default"',
    "clustermanager": '--name "clusterManagerName"',
    "edgecluster": '--name "edgeClusterName"',
    "edgecluster capacityprofile": '--edge-cluster-name "edgeClusterName" --name "capacityProfileName"',
    "kubernetescluster": '--name "kubernetesClusterName"',
    "kubernetescluster agentpool": '--kubernetes-cluster-name "kubernetesClusterName" --name "agentPoolName"',
    "kubernetescluster feature": '--kubernetes-cluster-name "kubernetesClusterName" --name "featureName"',
    "kubernetesversion": '--name "kubernetesVersionName"',
    "l2network": '--name "l2NetworkName"',
    "l3network": '--name "l3NetworkName"',
    "rack": '--name "rackName"',
    "storageappliance": '--name "storageApplianceName"',
    "trunkednetwork": '--name "trunkedNetworkName"',
    "virtualmachine": '--name "virtualMachineName"',
    "virtualmachine console": '--virtual-machine-name "virtualMachineName" --name "default"',
    "volume": '--name "volumeName"',
}

for _group, _identifiers in _WAIT_IDENTIFIERS.items():
    helps[f"networkcloud {_group} wait"] = f"""
type: command
short-summary: Place the CLI in a waiting state until a condition is met.
examples:
  - name: Wait until the resource exists.
    text: az networkcloud {_group} wait --resource-group "resourceGroupName" {_identifiers} --exists
"""

helps["networkcloud cluster wait"] += """
  - name: Wait for cluster provisioning to succeed, checking every 30 seconds for up to 30 minutes.
    text: az networkcloud cluster wait --resource-group "resourceGroupName" --name "clusterName" --created --interval "30" --timeout "1800"
  - name: Wait for a cluster update to finish.
    text: az networkcloud cluster wait --resource-group "resourceGroupName" --name "clusterName" --updated
  - name: Wait until the cluster is deleted.
    text: az networkcloud cluster wait --resource-group "resourceGroupName" --name "clusterName" --deleted
  - name: Wait for the cluster deployment to complete.
    text: az networkcloud cluster wait --resource-group "resourceGroupName" --name "clusterName" --custom "detailedStatus=='Running'"
"""
