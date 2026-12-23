# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

from copy import deepcopy
from re import IGNORECASE, fullmatch

from knack.log import get_logger
from knack.util import CLIError
from azure.cli.core import get_default_cli
from azure.cli.core.aaz import AAZCommand, AAZStrArg, AAZUndefined, register_command
from azure.cli.core.azclierror import InvalidArgumentValueError

from .cluster.custom import ClusterCreate
from .cluster._show import Show as ClusterShow
from .cluster.pool.custom import PoolCreate
from .cluster.authentication.microsoft_entra._create import Create as MicrosoftEntraCreate
from .cluster.microsoft_entra_administrator._create import Create as MicrosoftEntraAdministratorCreate
from .cluster.authentication.password.custom import PasswordCreate, literal_password_arguments
from .cluster.pool.firewall_rule.custom import FirewallRuleCreate, validate_firewall_rule


logger = get_logger(__name__)


CLUSTER_ARGUMENTS = (
    'cluster_name', 'resource_group', 'location', 'tags', 'version', 'geo_redundancy',
    'backup_retention_days', 'public_access', 'primary_key_uri', 'primary_user_assigned_identity_id',
)
POOL_ARGUMENTS = (
    'pool_name', 'compute_generation', 'compute_processor', 'v_cores', 'node_count', 'high_availability_mode',
)
ADMIN_ARGUMENTS = ('object_id', 'principal_name', 'principal_type', 'tenant_id')
PASSWORD_ARGUMENTS = ('administrator_login', 'administrator_login_password')
FIREWALL_ARGUMENTS = ('firewall_rule_name', 'start_ip_address', 'end_ip_address', 'description')
PRIVATE_ENDPOINT_ARGUMENTS = ('subnet_id', 'private_endpoint_name')
DEFAULT_POOL_NAME = 'defaultpool'


@register_command('horizondb create', is_preview=True)
class HorizonDBCreate(AAZCommand):
    """Create a HorizonDB cluster and pool with optional authentication, firewall rules, and private connectivity.

    Waits for each operation in order: cluster, pool, Microsoft Entra authentication,
    Microsoft Entra administrator, password authentication, pool firewall rules, and private endpoint.
    Returns the cluster after all requested operations complete.
    If an operation fails, later operations are not run; resources already created are retained.

    :example: Create a cluster and pool
        az horizondb create --resource-group example-resource-group --name example-cluster --location eastus2 --version 17 --pool-name example-pool --compute-processor AMD --compute-generation 3 --v-cores 2 --node-count 1 --high-availability-mode Disabled
    :example: Create a cluster and pool with a private endpoint
        az horizondb create -g example-resource-group -n example-cluster -l eastus2 --subnet-id /subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/example-network-rg/providers/Microsoft.Network/virtualNetworks/example-vnet/subnets/example-subnet --private-endpoint-name example-endpoint
    """

    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        schema = super()._build_arguments_schema(*args, **kwargs)
        sources = (
            (ClusterCreate, CLUSTER_ARGUMENTS),
            (PoolCreate, POOL_ARGUMENTS),
            (MicrosoftEntraAdministratorCreate, ADMIN_ARGUMENTS),
            (PasswordCreate, PASSWORD_ARGUMENTS),
            (FirewallRuleCreate, FIREWALL_ARGUMENTS),
        )
        for command, names in sources:
            source = command._build_arguments_schema()  # pylint: disable=protected-access
            for name in names:
                argument = deepcopy(getattr(source, name))
                if name in ADMIN_ARGUMENTS:
                    argument._required = False  # pylint: disable=protected-access
                    argument._arg_group = 'Microsoft Entra administrator'  # pylint: disable=protected-access
                if name in FIREWALL_ARGUMENTS:
                    argument._required = False  # pylint: disable=protected-access
                    argument._arg_group = 'Firewall'  # pylint: disable=protected-access
                if name == 'pool_name':
                    argument._required = False  # pylint: disable=protected-access
                    argument._default = DEFAULT_POOL_NAME  # pylint: disable=protected-access
                if name in ('pool_name', 'object_id', 'firewall_rule_name'):
                    argument._options = ['--' + name.replace('_', '-')]  # pylint: disable=protected-access
                    argument._help['name'] = ' '.join(argument._options)  # pylint: disable=protected-access
                setattr(schema, name, argument)

        for name, command, group in (
                ('microsoft_entra_auth', MicrosoftEntraCreate, 'Microsoft Entra authentication'),
                ('password_auth', PasswordCreate, 'Password authentication')):
            source = command._build_arguments_schema()  # pylint: disable=protected-access
            argument = deepcopy(source.state)
            argument._options = ['--' + name.replace('_', '-')]  # pylint: disable=protected-access
            argument._help['name'] = ' '.join(argument._options)  # pylint: disable=protected-access
            argument._arg_group = group  # pylint: disable=protected-access
            setattr(schema, name, argument)

        for name, help_text in zip(PRIVATE_ENDPOINT_ARGUMENTS, (
                'Resource ID of an existing subnet.',
                'Name of the private endpoint to create for the pool.')):
            setattr(schema, name, AAZStrArg(
                options=['--' + name.replace('_', '-')],
                arg_group='Private endpoint',
                help=help_text + ' Supply --subnet-id and --private-endpoint-name together.',
            ))

        return schema

    def _cli_arguments_loader(self):
        return literal_password_arguments(super()._cli_arguments_loader())

    def _values(self, names):
        values = {name: getattr(self.ctx.args, name).to_serialized_data() for name in names}
        return {name: value for name, value in values.items() if value not in (AAZUndefined, None)}

    def _create_private_endpoint(self, cluster, common, pool_name, options):
        cluster_name = common['cluster_name']
        endpoint_name = options['private_endpoint_name']
        logger.warning("Creating private endpoint '%s' for pool '%s'...", endpoint_name, pool_name)
        if get_default_cli().invoke([
            'network', 'private-endpoint', 'create',
            '--subscription', common['subscription'],
            '--resource-group', common['resource_group'],
            '--name', endpoint_name,
            '--subnet', options['subnet_id'],
            '--private-connection-resource-id', cluster['id'],
            '--connection-name', cluster_name + 'connection',
            # The cluster exposes each pool as a separate Private Link group.
            '--group-id', pool_name,
            '--location', cluster['location'],
            '--output', 'none',
        ]) != 0:
            raise CLIError(f"Failed to create private endpoint '{endpoint_name}' for pool '{pool_name}'.")

    def _handler(self, command_args):
        super()._handler(command_args)
        common = self._values(('cluster_name', 'resource_group'))
        common['subscription'] = self.ctx.subscription_id
        cluster_args = dict(common, **self._values(CLUSTER_ARGUMENTS))
        if not cluster_args.get('version'):
            cluster_args['version'] = '17'
        pool_args = dict(common, **self._values(POOL_ARGUMENTS))
        for name, fallback in {
            'compute_generation': 1,
            'compute_processor': 'Intel',
            'v_cores': 2,
            'node_count': 2,
            'high_availability_mode': 'ZoneRedundant',
        }.items():
            if pool_args.get(name) in (None, ''):
                pool_args[name] = fallback
        if self.ctx.args.pool_name.to_serialized_data() is AAZUndefined:
            pool_args['pool_name'] = DEFAULT_POOL_NAME
        if not pool_args.get('pool_name'):
            raise InvalidArgumentValueError('--pool-name is required.')
        if pool_args['high_availability_mode'] == 'Disabled':
            if pool_args['node_count'] != 1:
                raise InvalidArgumentValueError('--high-availability-mode Disabled requires --node-count 1.')
        elif pool_args['node_count'] == 1:
            raise InvalidArgumentValueError('--node-count 1 requires --high-availability-mode Disabled.')
        admin_args = self._values(ADMIN_ARGUMENTS)
        password_args = self._values(PASSWORD_ARGUMENTS)
        auth = self._values(('microsoft_entra_auth', 'password_auth'))
        if admin_args:
            auth.setdefault('microsoft_entra_auth', 'Enabled')
            if auth['microsoft_entra_auth'] == 'Disabled':
                raise InvalidArgumentValueError(
                    'Microsoft Entra administrator arguments cannot be supplied with --microsoft-entra-auth Disabled.'
                )
            if not all(admin_args.get(name) for name in ADMIN_ARGUMENTS[:3]):
                raise InvalidArgumentValueError(
                    'Specify --object-id, --principal-name, and --principal-type together '
                    'when enabling Microsoft Entra authentication.'
                )
        if password_args and auth.get('password_auth') == 'Disabled':
            raise InvalidArgumentValueError(
                'Administrator credentials cannot be supplied with --password-auth Disabled.'
            )
        if password_args or auth.get('password_auth') == 'Enabled':
            if not all(password_args.get(name) for name in PASSWORD_ARGUMENTS):
                raise InvalidArgumentValueError(
                    'Specify --administrator-login and --admin-password together '
                    'when enabling password authentication.'
                )
            auth.setdefault('password_auth', 'Enabled')

        firewall_args = self._values(FIREWALL_ARGUMENTS)
        if firewall_args:
            if not all(firewall_args.get(name) for name in FIREWALL_ARGUMENTS[:3]):
                raise InvalidArgumentValueError(
                    'Specify --firewall-rule-name, --start-ip-address, and --end-ip-address together.'
                )
            validate_firewall_rule(self.ctx.args)

        private_endpoint_args = self._values(PRIVATE_ENDPOINT_ARGUMENTS)
        if private_endpoint_args:
            if not all(private_endpoint_args.get(name, '').strip() for name in PRIVATE_ENDPOINT_ARGUMENTS):
                raise InvalidArgumentValueError(
                    'Specify --subnet-id and --private-endpoint-name together to create a private endpoint.'
                )
            if not fullmatch(r'/subscriptions/[^/\s]+/resourceGroups/[^/\s]+/providers/Microsoft\.Network/'
                             r'virtualNetworks/[^/\s]+/subnets/[^/\s]+', private_endpoint_args['subnet_id'], IGNORECASE):
                raise InvalidArgumentValueError('--subnet-id must be the full resource ID of a virtual network subnet.')

        cluster = ClusterCreate(cli_ctx=self.cli_ctx)(command_args=cluster_args).result()
        logger.warning("Creating pool '%s' in cluster '%s'...", pool_args['pool_name'], common['cluster_name'])
        PoolCreate(cli_ctx=self.cli_ctx)(command_args=pool_args).result()
        if 'microsoft_entra_auth' in auth:
            logger.warning(
                "%s Microsoft Entra authentication for cluster '%s'...",
                'Enabling' if auth['microsoft_entra_auth'] == 'Enabled' else 'Disabling',
                common['cluster_name'],
            )
            MicrosoftEntraCreate(cli_ctx=self.cli_ctx)(
                command_args=dict(common, state=auth['microsoft_entra_auth'])
            ).result()
        if admin_args:
            logger.warning("Creating Microsoft Entra administrator for cluster '%s'...", common['cluster_name'])
            MicrosoftEntraAdministratorCreate(cli_ctx=self.cli_ctx)(command_args=dict(common, **admin_args)).result()
        if 'password_auth' in auth:
            logger.warning(
                "%s password authentication for cluster '%s'...",
                'Enabling' if auth['password_auth'] == 'Enabled' else 'Disabling',
                common['cluster_name'],
            )
            PasswordCreate(cli_ctx=self.cli_ctx)(
                command_args=dict(common, state=auth['password_auth'], **password_args)
            ).result()
        if firewall_args:
            FirewallRuleCreate(cli_ctx=self.cli_ctx)(command_args={
                **common, 'pool_name': pool_args['pool_name'], **firewall_args,
            }).result()
        if private_endpoint_args:
            self._create_private_endpoint(cluster, common, pool_args['pool_name'], private_endpoint_args)
        return ClusterShow(cli_ctx=self.cli_ctx)(command_args=common)
