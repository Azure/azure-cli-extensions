# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

from collections import OrderedDict
from jmespath import compile as compile_jmes, Options


def appnet_list_versions_table_format(results):
    rows = []
    for result in results:
        properties = result.get('properties', {})
        kubernetes_version = properties.get('kubernetesVersion', 'N/A')
        fully_managed = properties.get('fullyManagedVersions', {})
        if fully_managed:
            for channel in fully_managed.get('releaseChannels', []):
                rows.append({
                    'kubernetesVersion': kubernetes_version,
                    'mode': 'FullyManaged',
                    'releaseChannel': channel.get('releaseChannel', 'N/A'),
                    'version': channel.get('version', 'N/A'),
                })
        self_managed = properties.get('selfManagedVersions', {})
        if self_managed:
            for version in self_managed.get('versions', []):
                rows.append({
                    'kubernetesVersion': kubernetes_version,
                    'mode': 'SelfManaged',
                    'releaseChannel': 'N/A',
                    'version': version.get('version', 'N/A'),
                    'availableUpgrades': ', '.join(version.get('upgrades', [])) or 'None',
                })
    return rows


def appnet_member_list_table_format(results):
    return [_appnet_member_show_table_format(result) for result in results]


def _appnet_member_show_table_format(result):
    resource_id = result.get('id', '')
    parts = resource_id.split('/resourceGroups/') if resource_id else []
    resource_group = parts[1].split('/')[0] if len(parts) > 1 else 'N/A'
    parsed = compile_jmes("""{
        name: name,
        location: location,
        clusterType: properties.clusterType,
        mode: properties.upgradeProfile.mode,
        provisioningState: properties.provisioningState,
        clusterResourceId: properties.metadata.resourceId
    }""")
    row = parsed.search(result, Options(dict_cls=OrderedDict))
    row['resourceGroup'] = resource_group
    if row.get('clusterResourceId'):
        row['clusterName'] = row.pop('clusterResourceId').split('/')[-1]
    return row
