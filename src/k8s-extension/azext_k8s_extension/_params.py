# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

from azure.cli.core.commands.parameters import (
    get_enum_type,
    get_three_state_flag
)
from azure.cli.core.commands.validators import get_default_location_from_resource_group
from . import consts

from .action import (
    AddConfigurationSettings,
    AddConfigurationProtectedSettings,
)

from knack.commands import CLICommand


def load_arguments(self, _: CLICommand) -> None:
    with self.argument_context(consts.EXTENSION_NAME) as c:
        c.argument('location',
                   validator=get_default_location_from_resource_group)
        c.argument('name',
                   options_list=['--name', '-n'],
                   help='Name of the extension instance')
        c.argument('extension_type',
                   help='Name of the extension type.')
        c.argument('cluster_name',
                   options_list=['--cluster-name', '-c'],
                   help='Name of the Kubernetes cluster')
        c.argument('cluster_type',
                   arg_type=get_enum_type(['connectedClusters', 'managedClusters', 'fleets', 'appliances', 'provisionedClusters']),
                   options_list=['--cluster-type', '-t'],
                   help='Specify Arc clusters or AKS managed clusters or Fleet resources or Arc appliances or provisionedClusters.')
        c.argument('cluster_resource_provider',
                   options_list=['--cluster-resource-provider', '--cluster-rp'],
                   help='Cluster Resource Provider name for this clusterType (Required for provisionedClusters)')
        c.argument('scope',
                   arg_type=get_enum_type(['cluster', 'namespace']),
                   help='Specify the extension scope.')
        c.argument('auto_upgrade_minor_version',
                   arg_group="Version",
                   options_list=['--auto-upgrade-minor-version', '--auto-upgrade'],
                   deprecate_info=c.deprecate(target='--auto-upgrade-minor-version / --auto-upgrade', redirect='--auto-upgrade-mode'),
                   arg_type=get_three_state_flag(),
                   help='Automatically upgrade minor version of the extension instance.')
        c.argument('auto_upgrade_mode',
                   arg_group="Version",
                   options_list=['--auto-upgrade-mode'],
                   arg_type=get_enum_type(['none', 'patch', 'compatible']),
                   help='Automatically upgrade version of the extension instance based on the selected mode. Default mode is \'compatible\' which is equivalent to \'--auto-upgrade-minor-version true\'. Use \'none\' to disable auto upgrade. Use \'patch\' to upgrade to the latest patch version. Use \'compatible\' to upgrade to the latest compatible minor/patch version.')
        c.argument('version',
                   arg_group="Version",
                   help='Specify the version to install for the extension instance if'
                   ' --auto-upgrade-minor-version is not enabled.')
        c.argument('release_train',
                   arg_group="Version",
                   help='Specify the release train for the extension type.')
        c.argument('configuration_settings',
                   arg_group="Configuration",
                   options_list=['--configuration-settings', '--config', c.deprecate(target='--config-settings', redirect='--configuration-settings')],
                   action=AddConfigurationSettings,
                   nargs='+',
                   help='Configuration Settings as key=value pair.  Repeat parameter for each setting. Do not use this for secrets, as this value is returned in response.')
        c.argument('configuration_protected_settings',
                   arg_group="Configuration",
                   options_list=['--config-protected-settings', '--config-protected', c.deprecate(target='--configuration-protected-settings', redirect='--config-protected-settings')],
                   action=AddConfigurationProtectedSettings,
                   nargs='+',
                   help='Configuration Protected Settings as key=value pair.  Repeat parameter for each setting.  Only the key is returned in response, the value is not.')
        c.argument('configuration_settings_file',
                   arg_group="Configuration",
                   options_list=['--config-settings-file', '--config-file', c.deprecate(target='--configuration-settings-file', redirect='--config-settings-file')],
                   help='JSON file path for configuration-settings')
        c.argument('configuration_protected_settings_file',
                   arg_group="Configuration",
                   options_list=['--config-protected-settings-file', '--config-protected-file', c.deprecate(target='--configuration-protected-settings-file', redirect='--config-protected-file')],
                   help='JSON file path for configuration-protected-settings')
        c.argument('release_namespace',
                   help='Specify the namespace to install the extension release.')
        c.argument('target_namespace',
                   help='Specify the target namespace to install to for the extension instance. This'
                   ' parameter is required if extension scope is set to \'namespace\'')
        c.argument('plan_name',
                   arg_group="Marketplace",
                   options_list=['--plan-name'],
                   help='The plan name is referring to the Plan ID of the extension that is being taken from Marketplace portal under Usage Information + Support')
        c.argument('plan_product',
                   arg_group="Marketplace",
                   options_list=['--plan-product'],
                   help='The plan product is referring to the Product ID of the extension that is being taken from Marketplace portal under Usage Information + Support. An example of this is the name of the ISV offering used.')
        c.argument('plan_publisher',
                   arg_group="Marketplace",
                   options_list=['--plan-publisher'],
                   help='The plan publisher is referring to the Publisher ID of the extension that is being taken from Marketplace portal under Usage Information + Support')
    with self.argument_context(f"{consts.EXTENSION_NAME} create") as c:
        c.argument('chaos_expected_endpoint',
                   arg_group='Chaos Studio',
                   options_list=['--chaos-expected-endpoint', '--chaos-expect-url'],
                   help='Require this exact HTTPS origin from the Microsoft.ChaosStudio Workspace Connection '
                   'before activation. Does not override the endpoint.')
        c.argument('chaos_install_id',
                   arg_group='Chaos Studio',
                   help='A new non-secret, lowercase UUIDv4 identifying a guarded Microsoft.ChaosStudio install. '
                   'Requires --chaos-expected-endpoint.')
        c.argument('chaos_resume_install',
                   arg_group='Chaos Studio',
                   action='store_true',
                   help='Resume only an existing, disabled Microsoft.ChaosStudio bootstrap '
                   'matching the original --chaos-install-id and install inputs.')

    with self.argument_context(f"{consts.EXTENSION_NAME} update") as c:
        c.argument('yes',
                   options_list=['--yes', '-y'],
                   help='Ignore confirmation prompts')

    with self.argument_context(f"{consts.EXTENSION_NAME} delete") as c:
        c.argument('yes',
                   options_list=['--yes', '-y'],
                   help='Ignore confirmation prompts')
        c.argument('force',
                   help='Specify whether to force delete the extension from the cluster.')

    with self.argument_context(f"{consts.EXTENSION_NAME} extension-types") as c:
        c.argument('cluster_name',
                   options_list=['--cluster-name', '-c'],
                   help='Name of the Kubernetes cluster')
        c.argument('cluster_type',
                   arg_type=get_enum_type(['connectedClusters', 'managedClusters', 'fleets', 'appliances']),
                   options_list=['--cluster-type', '-t'],
                   help='Specify Arc clusters or AKS managed clusters or Fleet resources or Arc appliances.')
        c.argument('extension_type',
                   help='Name of the extension type.')
        c.argument('location',
                   validator=get_default_location_from_resource_group,
                   help='Name of the location. Values from: `az account list-locations`')
        c.argument('version',
                   help='Version for the extension type.')
        c.argument('plan_name',
                   arg_group="Marketplace",
                   options_list=['--plan-name'],
                   help='The plan name is referring to the Marketplace Plan ID of the extension.')
        c.argument('plan_product',
                   arg_group="Marketplace",
                   options_list=['--plan-product'],
                   help='The plan product is referring to the Marketplace Product ID of the extension.')
        c.argument('plan_publisher',
                   arg_group="Marketplace",
                   options_list=['--plan-publisher'],
                   help='The plan publisher is referring to the Marketplace Publisher ID of the extension')
        c.argument('major_version',
                   help='Filter results by only the major version of an extension type. For example if 1 is specified, all versions with major version 1 (1.1, 1.1.2) will be shown. The default value is None')
        c.argument('show_latest',
                   arg_type=get_three_state_flag(),
                   help='Filter results by only the latest version. For example, if this flag is used the latest version of the extensionType will be shown.')

    with self.argument_context(f"{consts.EXTENSION_NAME} troubleshoot") as c:
        c.argument('name',
                   options_list=['--name', '-n'],
                   help='Name of the Kubernetes extension')
        c.argument('namespace_list',
                   options_list=['--namespace-list'],
                   help='Comma-separated list of namespaces to troubleshoot')
        c.argument('kube_config',
                   options_list=['--kube-config'],
                   help='Path to the kube config file. If not specified, the default kube config file will be used.')
        c.argument('kube_context',
                   options_list=['--kube-context'],
                   help='Kubeconfig context from current machine. If not specified, the current context from kube config file will be used.')
        c.argument('skip_ssl_verification',
                   action="store_true",
                   help='Skip SSL verification for any cluster connection.')
