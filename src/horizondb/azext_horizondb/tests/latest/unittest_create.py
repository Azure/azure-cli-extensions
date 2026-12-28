# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import json
from argparse import ArgumentParser
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from azure.cli.core import get_default_cli
from azure.cli.core.aaz import AAZUndefined
from azure.cli.core.azclierror import InvalidArgumentValueError
from azure.core import PipelineClient
from azure.core.exceptions import HttpResponseError
from azure.core.pipeline.policies import ContentDecodePolicy
from knack.util import CLIError

from azext_horizondb import HorizonDBCommandsLoader
from azext_horizondb.aaz.latest.horizondb import custom as horizondb_custom
from azext_horizondb.aaz.latest.horizondb.cluster import custom as cluster_custom
from azext_horizondb.aaz.latest.horizondb.cluster.pool.firewall_rule import custom as firewall_custom
from azext_horizondb.aaz.latest.horizondb.custom import HorizonDBCreate


class HorizonDBCreateTests(TestCase):
    def setUp(self):
        self.command = HorizonDBCreate(cli_ctx=get_default_cli())
        self.args = {
            'subscription': '00000000-0000-0000-0000-000000000001',
            'resource_group': 'rg',
            'cluster_name': 'db',
            'location': 'eastus2',
            'version': '17',
            'pool_name': 'pool',
            'compute_processor': 'AMD',
            'compute_generation': 3,
            'v_cores': 2,
            'node_count': 1,
            'high_availability_mode': 'Disabled',
        }
        self.events = []
        self.requests = []
        self.fail_on = None
        self.cluster = {'name': 'db', 'location': 'eastus2', 'properties': {'provisioningState': 'Succeeded'}}
        self.cluster['id'] = (f"/subscriptions/{self.args['subscription']}/resourceGroups/rg/"
                              "providers/Microsoft.HorizonDb/clusters/db")
        self.client = Mock(wraps=PipelineClient('https://management.azure.com'))
        self.client.send_request.side_effect = self.send_request
        self.client.build_lro_polling = Mock(side_effect=self.build_polling)
        http = patch('azure.cli.core.aaz._command_ctx.AAZCommandCtx.get_http_client', return_value=self.client)
        http.start()
        self.addCleanup(http.stop)
        self.secret = '[' + uuid4().hex + ']'
        self.admin = {
            'object_id': '11111111-1111-1111-1111-111111111111',
            'principal_name': 'database-admins',
            'principal_type': 'Group',
            'tenant_id': '22222222-2222-2222-2222-222222222222',
        }
        self.firewall = {
            'firewall_rule_name': 'office',
            'start_ip_address': '192.0.2.1',
            'end_ip_address': '192.0.2.10',
            'description': 'Office network',
        }
        self.subnet_id = (f"/subscriptions/{self.args['subscription']}/resourceGroups/network-rg/"
                          "providers/Microsoft.Network/virtualNetworks/office-vnet/subnets/db-subnet")
        self.private_endpoint = {'subnet_id': self.subnet_id, 'private_endpoint_name': 'db-pe'}
        network_cli = patch.object(horizondb_custom, 'get_default_cli')
        self.network_cli = network_cli.start()
        self.addCleanup(network_cli.stop)

    def send_request(self, request, **_kwargs):
        path = request.url.split('/clusters/')[1].split('?')[0]
        self.events.append((request.method, path))
        self.requests.append(request)
        body = self.cluster if path == 'db' else {
            'name': path.rsplit('/', 1)[-1],
            'properties': {'provisioningState': 'Succeeded'},
        }
        response = Mock(context={ContentDecodePolicy.CONTEXT_NAME: body})
        response.http_response.status_code = 200
        response.path = path
        return response

    def build_polling(self, no_wait, session, callback, *_args, **_kwargs):
        self.assertFalse(no_wait)
        poller = Mock()

        def wait():
            self.events.append(('wait', session.path))
            if session.path == self.fail_on:
                raise HttpResponseError('Provisioning failed')

        poller.run.side_effect = wait
        poller.resource.side_effect = lambda: callback(session)
        return poller

    def run_command(self, **overrides):
        return self.command(command_args=dict(self.args, **overrides))

    def test_registered_command_has_unambiguous_options_and_no_no_wait(self):
        loader = HorizonDBCommandsLoader(cli_ctx=self.command.cli_ctx)
        command = loader.load_command_table(['horizondb', 'create'])['horizondb create']
        self.assertIsInstance(command, HorizonDBCreate)
        command.load_arguments()
        self.assertFalse(command.supports_no_wait)
        self.assertNotIn('no_wait', command.arguments)
        options = [option for argument in command.arguments.values()
                   for option in argument.type.settings.get('options_list', [])]
        self.assertEqual(len(options), len(set(options)))
        self.assertEqual(command.arguments['pool_name'].type.settings['options_list'], ['--pool-name'])
        self.assertEqual(command.arguments['object_id'].type.settings['options_list'], ['--object-id'])
        self.assertNotIn('firewall_rules', command.arguments)
        for name in ('firewall_rule_name', 'start_ip_address', 'end_ip_address'):
            self.assertEqual(command.arguments[name].type.settings['options_list'], ['--' + name.replace('_', '-')])
            self.assertFalse(getattr(command.get_arguments_schema(), name)._required)  # pylint: disable=protected-access

    def test_required_steps_wait_and_return_final_cluster(self):
        result = self.run_command(version='18', v_cores=4, tags={'environment': 'test'})
        self.assertEqual(self.events, [
            ('PUT', 'db'), ('wait', 'db'), ('GET', 'db'), ('GET', 'db'),
            ('PUT', 'db/pools/pool'), ('wait', 'db/pools/pool'), ('GET', 'db'),
        ])
        self.assertEqual(result['name'], 'db')
        self.assertEqual(result['properties']['provisioningState'], 'Succeeded')
        cluster = json.loads(self.requests[0].body)
        pool = json.loads(self.requests[3].body)
        self.assertEqual(cluster['tags'], {'environment': 'test'})
        self.assertEqual(cluster['properties']['postgreSqlVersion'], '18')
        self.assertEqual(pool['properties']['computeModel'], {
            'type': 'Provisioned', 'computeProcessor': 'AMD', 'computeGeneration': 3, 'vCores': 4,
        })
        self.assertEqual(pool['properties']['nodeCount'], 1)
        self.assertEqual(pool['properties']['highAvailability']['mode'], 'Disabled')
        self.network_cli.assert_not_called()

    def test_omitted_creation_settings_use_runtime_fallbacks_without_schema_defaults(self):
        names = ('version', 'compute_generation', 'compute_processor', 'v_cores', 'node_count',
                 'high_availability_mode')
        for name in (*names, 'pool_name'):
            del self.args[name]
        self.run_command()
        writes = [request for request in self.requests if request.method == 'PUT']
        self.assertEqual(json.loads(writes[0].body)['properties']['postgreSqlVersion'], '17')
        pool = json.loads(writes[1].body)['properties']
        self.assertEqual(pool['computeModel'], {
            'type': 'Provisioned', 'computeProcessor': 'Intel', 'computeGeneration': 1, 'vCores': 2,
        })
        self.assertEqual(pool['nodeCount'], 2)
        self.assertEqual(pool['highAvailability']['mode'], 'ZoneRedundant')
        self.assertIn(('wait', 'db/pools/defaultpool'), self.events)
        self.command.load_arguments()
        for name in names:
            self.assertIs(self.command.arguments[name].type.settings['default'], AAZUndefined)

    def test_empty_creation_settings_use_runtime_fallbacks(self):
        self.run_command(version='', compute_generation=None, compute_processor='', v_cores=None,
                         node_count=None, high_availability_mode='')
        writes = [request for request in self.requests if request.method == 'PUT']
        self.assertEqual(json.loads(writes[0].body)['properties']['postgreSqlVersion'], '17')
        pool = json.loads(writes[1].body)['properties']
        self.assertEqual(pool['computeModel'], {
            'type': 'Provisioned', 'computeProcessor': 'Intel', 'computeGeneration': 1, 'vCores': 2,
        })
        self.assertEqual(pool['nodeCount'], 2)
        self.assertEqual(pool['highAvailability']['mode'], 'ZoneRedundant')

    def test_invalid_availability_and_node_count_combinations_prevent_provisioning(self):
        for mode, count in (('AnyZone', 1), ('ZoneRedundant', 1), ('Disabled', 2),
                            ('Disabled', 16), (None, 1), ('Disabled', None)):
            with self.subTest(mode=mode, count=count):
                with self.assertRaisesRegex(InvalidArgumentValueError, 'requires --'):
                    self.run_command(high_availability_mode=mode, node_count=count)
        self.client.send_request.assert_not_called()

    def test_omitted_pool_name_defaults_pool_and_firewall_to_defaultpool(self):
        del self.args['pool_name']
        result = self.run_command(**self.firewall)
        self.assertEqual([path for method, path in self.events if method == 'PUT'], [
            'db', 'db/pools/defaultpool', 'db/pools/defaultpool/firewallRules/office',
        ])
        self.assertIn(('wait', 'db/pools/defaultpool'), self.events)
        self.assertEqual(self.events[-1], ('GET', 'db'))
        self.assertEqual(result['name'], 'db')

    def test_all_optional_steps_run_in_order_and_wait_before_final_get(self):
        result = self.run_command(
            microsoft_entra_auth='Enabled', **self.admin,
            password_auth='Enabled', administrator_login='dbadmin',
            administrator_login_password=self.secret, **self.firewall,
        )
        stages = [
            'db', 'db/pools/pool', 'db/authentications/microsoftEntra',
            'db/microsoftEntraAdministrators/' + self.admin['object_id'],
            'db/authentications/passwordMethod', 'db/pools/pool/firewallRules/office',
        ]
        self.assertEqual([path for method, path in self.events if method == 'PUT'], stages)
        self.assertEqual([path for method, path in self.events if method == 'wait'], stages)
        for index, stage in enumerate(stages[:-1]):
            self.assertLess(self.events.index(('wait', stage)), self.events.index(('PUT', stages[index + 1])))
        self.assertEqual(self.events[-1], ('GET', 'db'))
        self.assertEqual(result['name'], 'db')
        writes = [r for r in self.requests if r.method == 'PUT']
        self.assertEqual(json.loads(writes[2].body), {'properties': {'state': 'Enabled'}})
        self.assertEqual(json.loads(writes[3].body)['properties']['principalName'], 'database-admins')
        self.assertEqual(json.loads(writes[4].body)['properties']['administratorLoginPassword'], self.secret)
        self.assertEqual(json.loads(writes[-1].body)['properties']['description'], 'Office network')
        self.assertNotIn(self.secret, str(result))
        password_call = next(call for call in self.client.send_request.call_args_list
                             if '/passwordMethod?' in call.kwargs['request'].url)
        self.assertFalse(password_call.kwargs['logging_enable'])

    def test_optional_steps_are_independent(self):
        cases = [
            ({'microsoft_entra_auth': 'Enabled'}, 'db/authentications/microsoftEntra'),
            ({'microsoft_entra_auth': 'Disabled'}, 'db/authentications/microsoftEntra'),
            ({'password_auth': 'Disabled'}, 'db/authentications/passwordMethod'),
            ({'administrator_login': 'dbadmin', 'administrator_login_password': self.secret},
             'db/authentications/passwordMethod'),
            (self.firewall, 'db/pools/pool/firewallRules/office'),
        ]
        for options, stage in cases:
            with self.subTest(options=list(options)):
                self.events.clear()
                self.run_command(**options)
                self.assertEqual([path for method, path in self.events if method == 'PUT'],
                                 ['db', 'db/pools/pool', stage])

    def test_progress_is_logged_before_each_requested_operation(self):
        cluster_progress = ('Creating cluster "db"...', 'db')
        pool_progress = ("Creating pool 'pool' in cluster 'db'...", 'db/pools/pool')
        cases = [
            ({}, [cluster_progress, pool_progress]),
            ({**self.admin, **self.firewall,
              'administrator_login': 'dbadmin', 'administrator_login_password': self.secret}, [
                cluster_progress,
                pool_progress,
                ("Enabling Microsoft Entra authentication for cluster 'db'...", 'db/authentications/microsoftEntra'),
                ("Creating Microsoft Entra administrator for cluster 'db'...",
                 'db/microsoftEntraAdministrators/' + self.admin['object_id']),
                ("Enabling password authentication for cluster 'db'...", 'db/authentications/passwordMethod'),
                ("Configuring firewall rule to accept connections from '192.0.2.1' to '192.0.2.10'...",
                 'db/pools/pool/firewallRules/office'),
            ]),
            ({'microsoft_entra_auth': 'Disabled', 'password_auth': 'Disabled'}, [
                cluster_progress,
                pool_progress,
                ("Disabling Microsoft Entra authentication for cluster 'db'...", 'db/authentications/microsoftEntra'),
                ("Disabling password authentication for cluster 'db'...", 'db/authentications/passwordMethod'),
            ]),
        ]
        for options, progress in cases:
            with self.subTest(arguments=list(options)):
                self.events.clear()
                with patch.object(horizondb_custom.logger, 'warning',
                                  side_effect=lambda message, *args: self.events.append(('log', message % args))) as log, \
                        patch.object(cluster_custom.logger, 'warning', side_effect=log), \
                        patch.object(firewall_custom.logger, 'warning', side_effect=log):
                    self.run_command(**options)
                messages = [message for event, message in self.events if event == 'log']
                self.assertEqual(messages, [message for message, _ in progress])
                self.assertNotIn(self.secret, str(messages))
                for message, path in progress:
                    self.assertLess(self.events.index(('log', message)), self.events.index(('PUT', path)))

    def test_administrator_arguments_enable_microsoft_entra_authentication(self):
        result = self.run_command(**self.admin)
        writes = [request for request in self.requests if request.method == 'PUT']
        self.assertEqual([path for method, path in self.events if method == 'PUT'], [
            'db', 'db/pools/pool', 'db/authentications/microsoftEntra',
            'db/microsoftEntraAdministrators/' + self.admin['object_id'],
        ])
        self.assertEqual(json.loads(writes[2].body), {'properties': {'state': 'Enabled'}})
        self.assertLess(self.events.index(('wait', 'db/authentications/microsoftEntra')),
                        self.events.index(('PUT', 'db/microsoftEntraAdministrators/' + self.admin['object_id'])))
        self.assertEqual(self.events[-1], ('GET', 'db'))
        self.assertEqual(result['name'], 'db')

    def test_disabled_microsoft_entra_authentication_rejects_any_administrator_arguments(self):
        cases = [{name: value} for name, value in self.admin.items()] + [self.admin]
        for options in cases:
            with self.subTest(arguments=list(options)):
                with self.assertRaisesRegex(InvalidArgumentValueError,
                                            'cannot be supplied with --microsoft-entra-auth Disabled'):
                    self.run_command(microsoft_entra_auth='Disabled', **options)
        self.client.send_request.assert_not_called()

    def test_failure_at_each_stage_stops_later_operations_and_final_output(self):
        for stage in (
                'db', 'db/pools/pool', 'db/authentications/microsoftEntra',
                'db/microsoftEntraAdministrators/' + self.admin['object_id'],
                'db/authentications/passwordMethod', 'db/pools/pool/firewallRules/office'):
            with self.subTest(stage=stage):
                self.events.clear()
                self.fail_on = stage
                with self.assertRaisesRegex(HttpResponseError, 'Provisioning failed'):
                    self.run_command(
                        microsoft_entra_auth='Enabled', **self.admin, password_auth='Enabled',
                        administrator_login='dbadmin', administrator_login_password=self.secret,
                        **self.firewall, **self.private_endpoint,
                    )
                self.assertEqual(self.events[-1], ('wait', stage))
        self.network_cli.assert_not_called()

    def test_private_endpoint_is_created_after_firewall_and_preserves_cluster_output(self):
        invoke = self.network_cli.return_value.invoke

        def create_endpoint(_):
            self.events.append(('network', 'private-endpoint'))
            return 0

        invoke.side_effect = create_endpoint
        self.command.load_arguments()
        parser = ArgumentParser()
        for name in self.private_endpoint:
            parser.add_argument(*self.command.arguments[name].type.settings['options_list'], dest=name)
        options = vars(parser.parse_args([
            '--subnet-id', self.subnet_id, '--private-endpoint-name', 'db-pe',
        ]))
        result = self.run_command(**self.firewall, **options)

        self.assertEqual(self.events[-3:], [
            ('wait', 'db/pools/pool/firewallRules/office'), ('network', 'private-endpoint'), ('GET', 'db'),
        ])
        invoke.assert_called_once_with([
            'network', 'private-endpoint', 'create',
            '--subscription', self.args['subscription'],
            '--resource-group', 'rg', '--name', 'db-pe', '--subnet', self.subnet_id,
            '--private-connection-resource-id', self.cluster['id'],
            '--connection-name', 'dbconnection', '--group-id', 'pool', '--location', 'eastus2', '--output', 'none',
        ])
        self.assertEqual(result['id'], self.cluster['id'])

    def test_private_endpoint_targets_default_pool_when_pool_name_is_omitted(self):
        del self.args['pool_name']
        invoke = self.network_cli.return_value.invoke
        invoke.return_value = 0
        self.run_command(**self.private_endpoint)
        args = invoke.call_args.args[0]
        self.assertEqual(args[args.index('--group-id') + 1], 'defaultpool')
        self.assertIn(('wait', 'db/pools/defaultpool'), self.events)

    def test_private_endpoint_failure_is_reported_without_final_cluster_read(self):
        self.network_cli.return_value.invoke.return_value = 1
        with self.assertRaisesRegex(CLIError, "Failed to create private endpoint 'db-pe'"):
            self.run_command(**self.private_endpoint)
        self.assertEqual(self.events[-1], ('wait', 'db/pools/pool'))

    def test_incomplete_private_endpoint_arguments_are_rejected_before_provisioning(self):
        for name, value in self.private_endpoint.items():
            for options in ({name: value}, dict(self.private_endpoint, **{name: ''})):
                with self.subTest(options=options):
                    with self.assertRaisesRegex(InvalidArgumentValueError,
                                                'Specify --subnet-id and --private-endpoint-name'):
                        self.run_command(**options)
        self.client.send_request.assert_not_called()
        self.network_cli.assert_not_called()

    def test_subnet_id_requires_a_subnet_resource_before_provisioning(self):
        for value in ('db-subnet', self.subnet_id.split('/subnets/')[0]):
            with self.subTest(value=value):
                with self.assertRaisesRegex(InvalidArgumentValueError, '--subnet-id must be the full resource ID'):
                    self.run_command(subnet_id=value, private_endpoint_name='db-pe')
        self.client.send_request.assert_not_called()

    def test_invalid_inputs_are_rejected_before_provisioning(self):
        cases = [
            {'pool_name': ''},
            {'object_id': self.admin['object_id']},
            {'microsoft_entra_auth': 'Enabled', 'principal_name': 'incomplete'},
            {'password_auth': 'Disabled', 'administrator_login_password': self.secret},
            {'primary_key_uri': 'https://test.vault.azure.net/keys/test-key'},
            dict(self.firewall, start_ip_address='192.0.2.11'),
            dict(self.firewall, start_ip_address='not-an-ip'),
        ]
        for options in cases:
            with self.subTest(options=options):
                with self.assertRaises(InvalidArgumentValueError):
                    self.run_command(**options)
        self.client.send_request.assert_not_called()

    def test_incomplete_firewall_arguments_are_rejected_before_provisioning(self):
        for missing in ('firewall_rule_name', 'start_ip_address', 'end_ip_address'):
            with self.subTest(missing=missing):
                options = {name: value for name, value in self.firewall.items() if name != missing}
                with self.assertRaisesRegex(InvalidArgumentValueError, 'Specify --firewall-rule-name'):
                    self.run_command(**options)
        for name, value in self.firewall.items():
            with self.subTest(only=name):
                with self.assertRaisesRegex(InvalidArgumentValueError, 'Specify --firewall-rule-name'):
                    self.run_command(**{name: value})
        self.client.send_request.assert_not_called()

    def test_password_auth_requires_paired_credentials_unless_disabled(self):
        credentials = {'administrator_login': 'dbadmin', 'administrator_login_password': self.secret}
        for state in (None, 'Enabled', 'Disabled'):
            for supplied in ((), ('administrator_login',), ('administrator_login_password',), tuple(credentials)):
                if state == 'Disabled':
                    if not supplied:
                        continue
                    message = 'cannot be supplied with --password-auth Disabled'
                else:
                    if len(supplied) == 2 or (state is None and not supplied):
                        continue
                    message = 'Specify --administrator-login and --admin-password together'
                with self.subTest(state=state, supplied=supplied):
                    options = {name: credentials[name] for name in supplied}
                    if state is not None:
                        options['password_auth'] = state
                    with self.assertRaisesRegex(InvalidArgumentValueError, message) as error:
                        self.run_command(**options)
                    self.assertNotIn(self.secret, str(error.exception))
        self.client.send_request.assert_not_called()

    def test_password_prompt_and_literal_parsing_preserve_secret(self):
        self.command.load_arguments()
        settings = self.command.arguments['administrator_login_password'].type.settings
        parser = ArgumentParser()
        parser.add_argument(*settings['options_list'], dest='administrator_login_password',
                            nargs=settings['nargs'], action=settings['action'])
        for values in (['--admin-password', self.secret], ['--admin-password']):
            with self.subTest(prompt=len(values) == 1):
                with patch('azure.cli.core.aaz._prompt.prompt_pass', return_value=self.secret) as prompt:
                    self.run_command(administrator_login='dbadmin', **vars(parser.parse_args(values)))
                    self.assertEqual(prompt.call_count, int(len(values) == 1))
                request = next(r for r in reversed(self.requests) if '/passwordMethod?' in r.url)
                self.assertEqual(json.loads(request.body)['properties']['administratorLoginPassword'], self.secret)

    def test_invalid_password_errors_do_not_echo_secret(self):
        for secret in (self.secret[:7], self.secret * 4):
            with self.subTest(length=len(secret)):
                with self.assertRaises(InvalidArgumentValueError) as error:
                    self.run_command(administrator_login='dbadmin', administrator_login_password=secret)
                self.assertNotIn(secret, str(error.exception))
        self.client.send_request.assert_not_called()

    def test_firewall_arguments_parse_and_create_rule(self):
        self.command.load_arguments()
        parser = ArgumentParser()
        for name in self.firewall:
            settings = self.command.arguments[name].type.settings
            parser.add_argument(*settings['options_list'], dest=name,
                                nargs=settings.get('nargs'), action=settings['action'])
        options = vars(parser.parse_args([
            '--firewall-rule-name', 'client',
            '--start-ip-address', '203.0.113.10', '--end-ip-address', '203.0.113.10',
        ]))
        self.run_command(**options)
        self.assertIn(('wait', 'db/pools/pool/firewallRules/client'), self.events)
        self.assertEqual(json.loads(self.requests[-2].body)['properties']['startIpAddress'], '203.0.113.10')

    def test_final_cluster_read_failure_is_reported(self):
        original_send = self.client.send_request.side_effect

        def send(request, **kwargs):
            if request.method == 'GET' and ('wait', 'db/pools/pool') in self.events:
                raise HttpResponseError('Cannot read completed cluster')
            return original_send(request, **kwargs)

        self.client.send_request.side_effect = send
        with self.assertRaisesRegex(HttpResponseError, 'Cannot read completed cluster'):
            self.run_command()
