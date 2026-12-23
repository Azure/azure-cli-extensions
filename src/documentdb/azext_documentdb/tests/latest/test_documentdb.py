# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import json
import logging
import os
import tempfile
import unittest
from urllib.parse import quote, urlsplit
from uuid import UUID

from azure.cli.testsdk import ScenarioTest, ResourceGroupPreparer
from azure.cli.testsdk.scenario_tests.decorators import AllowLargeResponse
from azure.cli.testsdk.scenario_tests.recording_processors import GeneralNameReplacer


class MongoClusterOperationTokenReplacer(GeneralNameReplacer):
    """Remove signed polling tokens from recorded URLs, headers, and bodies."""

    def _register_url(self, url):
        parts = urlsplit(url)
        if not any(path in parts.path for path in (
                '/mongoClusterAzureAsyncOperation/', '/mongoClusterOperationResults/')):
            return
        query = '&'.join(
            pair.split('=', 1)[0] + '=REDACTED'
            if pair.split('=', 1)[0] in {'t', 'c', 's', 'h'} else pair
            for pair in parts.query.split('&')
        )
        sanitized = parts._replace(query=query).geturl()
        if sanitized != url and (url, sanitized) not in self.names_name:
            self.register_name_pair(url, sanitized)

    def process_request(self, request):
        self._register_url(request.uri)
        return super().process_request(request)

    def process_response(self, response):
        for header, values in response['headers'].items():
            if header.lower() in {'location', 'azure-asyncoperation'}:
                for value in values:
                    self._register_url(value)
        return super().process_response(response)


class MongoClusterPasswordReplacer(GeneralNameReplacer):
    """Redact administrator passwords, including their connection-string form."""

    def process_request(self, request):
        if ('/providers/microsoft.documentdb/mongoclusters/' in urlsplit(request.uri).path.lower()
                and request.body):
            try:
                password = json.loads(request.body)['properties']['administrator']['password']
            except (KeyError, TypeError, ValueError):
                password = None
            if isinstance(password, str) and password:
                for value in (json.dumps(password)[1:-1], password, quote(password, safe='')):
                    pair = (value, 'REDACTED')
                    if value != 'REDACTED' and pair not in self.names_name:
                        self.register_name_pair(*pair)
        return super().process_request(request)


class MongoClusterCurrentUserReplacer(GeneralNameReplacer):
    """Keep the current Graph user's ID consistent in recorded access policies."""

    MOCKED_USER_ID = '11111111-1111-1111-1111-111111111111'

    def __init__(self, graph_endpoint):
        super().__init__()
        self._graph_host = urlsplit(graph_endpoint).hostname
        self._is_me_request = False

    def process_request(self, request):
        url = urlsplit(request.uri)
        self._is_me_request = (
            self._graph_host is not None and url.hostname == self._graph_host
            and url.path.rstrip('/').lower().endswith('/me') and request.method.upper() == 'GET'
        )
        return super().process_request(request)

    def process_response(self, response):
        is_me_response, self._is_me_request = self._is_me_request, False
        if is_me_response:
            try:
                user_id = json.loads(response['body']['string'])['id']
                canonical_id = str(UUID(user_id)) if isinstance(user_id, str) else None
            except (KeyError, TypeError, ValueError):
                canonical_id = None
            if canonical_id is not None:
                for value in (user_id, canonical_id):
                    pair = (value, self.MOCKED_USER_ID)
                    if value != self.MOCKED_USER_ID and pair not in self.names_name:
                        self.register_name_pair(*pair)
        return super().process_response(response)


class DocumentdbScenario(ScenarioTest):
    """Scenario tests for `az documentdb mongocluster`.

    Each ``test_*`` method is an independent scenario with its own resource group
    and its own recording, so a failure in one scenario does not mask the others
    and a single scenario can be re-recorded on its own.

    Long-running operations either run synchronously or use an explicit wait
    followed by a terminal-state assertion. The mongo cluster service can keep an
    internal lock for a while after an operation reports ``Succeeded``, so
    ``_cmd_retry`` reissues a mutating command while the service still reports an
    operation ``in-progress``. It only sleeps between attempts during a live
    recording run; on playback the recorded responses replay in order.
    """

    FILTER_HEADERS = [
        *ScenarioTest.FILTER_HEADERS,
        'x-ms-operation-identifier',
        'x-ms-keyvault-network-info',
    ]

    # ---- helpers (not prefixed test_, so they never run as tests) ----

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.recording_processors.append(MongoClusterOperationTokenReplacer())
        self.recording_processors.append(MongoClusterPasswordReplacer())
        self.recording_processors.append(MongoClusterCurrentUserReplacer(
            self.cli_ctx.cloud.endpoints.microsoft_graph_resource_id,
        ))

    def _cmd_retry(self, command, checks=None, retries=12, delay=45):
        import time
        last_error = None
        for _ in range(retries):
            try:
                return self.cmd(command, checks=checks)
            except Exception as ex:  # pylint: disable=broad-except
                message = '{} {}'.format(getattr(ex, 'exception', ''), ex)
                if 'in-progress' in message or 'conflict' in message.lower():
                    last_error = ex
                    if self.in_recording or self.is_live:
                        time.sleep(delay)
                    continue
                raise
        if last_error is not None:
            raise last_error
        return None

    def _create_cluster(self, extra='', storage_type='PremiumSSDv2', checks=None):
        """Create the shared base cluster and block until it is provisioned.

        ``extra`` appends scenario-specific create flags (for example Entra auth
        or a user-assigned identity).
        """
        command = (
            'documentdb mongocluster create -n {cluster} -g {rg} --location {loc} '
            '--admin-user {admin} --password {password} '
            '--tier M30 --storage-size 128 --storage-type ' + storage_type + ' '
            '--shard-count 1 --high-availability Disabled ' + extra
        )
        self._cmd_retry(
            command,
            checks=[
                self.check('name', '{cluster}'),
                self.check('properties.provisioningState', 'Succeeded'),
            ] + (checks or []),
        )

    def _base_kwargs(self):
        self.kwargs.update({
            'cluster': self.create_random_name('cli-mc', 20),
            'loc': 'eastus2',
            'admin': 'testadmin',
            'password': 'CliTest2026!Pw',
        })

    def _wait_for_restore_point(self):
        self.cmd(
            'documentdb mongocluster wait -n {cluster} -g {rg} '
            '--custom "properties.backup.earliestRestoreTime!=null" '
            '--interval 60 --timeout 14400'
        )
        earliest = self.cmd(
            'documentdb mongocluster show -n {cluster} -g {rg} '
            '--query properties.backup.earliestRestoreTime -o tsv'
        ).output.strip()
        self.assertTrue(earliest, 'The source cluster did not expose a restore point.')
        self.kwargs['restore_time'] = earliest

    # ---- test 1: cluster CRUD + connection strings + reset-password ----

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_documentdb_crud', location='eastus2')
    def test_documentdb_mongocluster_crud(self, resource_group):
        self._base_kwargs()
        self.kwargs['new_password'] = 'CliReset2026!Pw'

        # Name availability for a fresh cluster name.
        self.cmd(
            'documentdb mongocluster check-name-availability --name {cluster} --location {loc}',
            checks=[self.check('nameAvailable', True)],
        )

        self._create_cluster()

        # Inspect the provisioned cluster.
        self.cmd(
            'documentdb mongocluster show -n {cluster} -g {rg}',
            checks=[
                self.check('name', '{cluster}'),
                self.check('properties.provisioningState', 'Succeeded'),
                self.check('properties.administrator.userName', '{admin}'),
                self.check('properties.compute.tier', 'M30'),
                self.check('properties.storage.sizeGb', 128),
                self.check('properties.storage.type', 'PremiumSSDv2'),
                self.check('properties.sharding.shardCount', 1),
            ],
        )

        # --ids addresses the cluster by its full ARM resource id.
        cluster_id = self.cmd(
            'documentdb mongocluster show -n {cluster} -g {rg}'
        ).get_output_in_json()['id']
        self.kwargs['cluster_id'] = cluster_id
        self.cmd(
            'documentdb mongocluster show --ids {cluster_id}',
            checks=[
                self.check('name', '{cluster}'),
                self.check('resourceGroup', '{rg}'),
            ],
        )

        # The cluster shows up in the resource-group listing.
        self.cmd(
            'documentdb mongocluster list -g {rg}',
            checks=[self.check("length([?name=='{cluster}'])", 1)],
        )

        # Connection strings are available for the provisioned cluster.
        self.cmd(
            'documentdb mongocluster list-connection-strings --cluster-name {cluster} -g {rg}',
            checks=[self.greater_than('length(connectionStrings)', 0)],
        )

        # Update the cluster (tags).
        self._cmd_retry(
            'documentdb mongocluster update -n {cluster} -g {rg} --tags env=test owner=cli',
            checks=[
                self.check('tags.env', 'test'),
                self.check('tags.owner', 'cli'),
            ],
        )

        # Tag updates can complete the LRO before the resource returns to Succeeded.
        self.cmd(
            'documentdb mongocluster wait -n {cluster} -g {rg} '
            '--custom "properties.provisioningState==\'Succeeded\'" '
            '--interval 30 --timeout 1800'
        )
        self.cmd(
            'documentdb mongocluster show -n {cluster} -g {rg}',
            checks=[
                self.check('properties.provisioningState', 'Succeeded'),
                self.check('tags.env', 'test'),
                self.check('tags.owner', 'cli'),
            ],
        )

        # Reset the administrator password (custom wrapper).
        self._cmd_retry(
            'documentdb mongocluster reset-password -n {cluster} -g {rg} --password {new_password}'
        )

        # Delete the cluster.
        self._cmd_retry('documentdb mongocluster delete -n {cluster} -g {rg} --yes')

    # ---- service-managed failover: explicit create and update modes ----
    # Live recording requires verified eligibility for the base cluster fixture.

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_documentdb_failover_create', location='eastus2')
    def test_documentdb_mongocluster_service_managed_failover_create(self, resource_group):
        self._base_kwargs()
        self._create_cluster(
            extra='--service-managed-failover-mode Enabled',
            checks=[self.check('properties.serviceManagedFailover.mode', 'Enabled')],
        )
        self.cmd(
            'documentdb mongocluster show -n {cluster} -g {rg}',
            checks=[
                self.check('name', '{cluster}'),
                self.check('properties.provisioningState', 'Succeeded'),
                self.check('properties.serviceManagedFailover.mode', 'Enabled'),
            ],
        )
        self.cmd(
            'documentdb mongocluster list -g {rg}',
            checks=[
                self.check("length([?name=='{cluster}'])", 1),
                self.check("[?name=='{cluster}'] | [0].properties.serviceManagedFailover.mode", 'Enabled'),
            ],
        )
        self._cmd_retry('documentdb mongocluster delete -n {cluster} -g {rg} --yes')

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_documentdb_failover_update', location='eastus2')
    def test_documentdb_mongocluster_service_managed_failover_update(self, resource_group):
        self._base_kwargs()
        expected_tags = {'owner': 'cli'}
        self._create_cluster(
            extra='--failover-mode Disabled --tags owner=cli',
            checks=[
                self.check('properties.serviceManagedFailover.mode', 'Disabled'),
                self.check('tags', expected_tags),
            ],
        )

        for mode, option in (
                ('Enabled', '--service-managed-failover-mode'),
                ('Disabled', '--failover-mode')):
            self.kwargs['failover_mode'] = mode
            self._cmd_retry(
                'documentdb mongocluster update -n {cluster} -g {rg} ' + option + ' {failover_mode}',
                checks=[
                    self.check('properties.serviceManagedFailover.mode', mode),
                    self.check('tags', expected_tags),
                ],
            )
            self.cmd(
                'documentdb mongocluster wait -n {cluster} -g {rg} '
                '--custom "properties.provisioningState==\'Succeeded\'" '
                '--interval 30 --timeout 1800'
            )
            self.cmd(
                'documentdb mongocluster show -n {cluster} -g {rg}',
                checks=[
                    self.check('properties.provisioningState', 'Succeeded'),
                    self.check('properties.serviceManagedFailover.mode', mode),
                    self.check('tags', expected_tags),
                ],
            )

            # Omit the mode on this unrelated update; preserve the explicit setting.
            expected_tags = {'owner': 'cli', 'failoverStep': mode}
            self._cmd_retry(
                'documentdb mongocluster update -n {cluster} -g {rg} '
                '--tags owner=cli failoverStep={failover_mode}',
                checks=[
                    self.check('tags', expected_tags),
                    self.check('properties.serviceManagedFailover.mode', mode),
                ],
            )
            self.cmd(
                'documentdb mongocluster wait -n {cluster} -g {rg} '
                '--custom "properties.provisioningState==\'Succeeded\'" '
                '--interval 30 --timeout 1800'
            )
            self.cmd(
                'documentdb mongocluster show -n {cluster} -g {rg}',
                checks=[
                    self.check('properties.provisioningState', 'Succeeded'),
                    self.check('tags', expected_tags),
                    self.check('properties.serviceManagedFailover.mode', mode),
                ],
            )

        self._cmd_retry('documentdb mongocluster delete -n {cluster} -g {rg} --yes')

    # ---- test 2: firewall rules (create/show/update/list/delete) ----

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_documentdb_fw', location='eastus2')
    def test_documentdb_mongocluster_firewall(self, resource_group):
        self._base_kwargs()
        self.kwargs['fw'] = 'allow-test-net'

        self._create_cluster()

        # Add a firewall rule using the explicit wait path: create returns
        # immediately with --no-wait, then the native wait command blocks until
        # the rule is provisioned. Reserved TEST-NET addresses avoid granting
        # public clients access to the test cluster.
        self.cmd(
            'documentdb mongocluster firewall-rule create -n {fw} --cluster-name {cluster} -g {rg} '
            '--start-ip-address 203.0.113.1 --end-ip-address 203.0.113.1 --no-wait'
        )
        self.cmd(
            'documentdb mongocluster firewall-rule wait -n {fw} --cluster-name {cluster} -g {rg} --created'
        )
        self.cmd(
            'documentdb mongocluster firewall-rule show -n {fw} --cluster-name {cluster} -g {rg}',
            checks=[
                self.check('name', '{fw}'),
                self.check('properties.startIpAddress', '203.0.113.1'),
                self.check('properties.endIpAddress', '203.0.113.1'),
                self.check('properties.provisioningState', 'Succeeded'),
            ],
        )

        # Expand the rule within the reserved TEST-NET range.
        self._cmd_retry(
            'documentdb mongocluster firewall-rule update -n {fw} --cluster-name {cluster} -g {rg} '
            '--start-ip-address 203.0.113.1 --end-ip-address 203.0.113.254',
            checks=[
                self.check('properties.startIpAddress', '203.0.113.1'),
                self.check('properties.endIpAddress', '203.0.113.254'),
            ],
        )
        self.cmd(
            'documentdb mongocluster firewall-rule list --cluster-name {cluster} -g {rg}',
            checks=[self.check("length([?name=='{fw}'])", 1)],
        )
        self._cmd_retry(
            'documentdb mongocluster firewall-rule delete -n {fw} --cluster-name {cluster} -g {rg} --yes'
        )

        self._cmd_retry('documentdb mongocluster delete -n {cluster} -g {rg} --yes')

    # ---- test 3: Microsoft Entra users (assign/show/list/remove) ----

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_documentdb_user', location='eastus2')
    def test_documentdb_mongocluster_user(self, resource_group):
        self._base_kwargs()
        playback_user_oid = '11111111-1111-1111-1111-111111111111'
        self.kwargs['user_oid'] = playback_user_oid
        if self.in_recording or self.is_live:
            user_oid = os.environ.get('DOCUMENTDB_TEST_USER_OBJECT_ID', '').strip()
            if not user_oid:
                raise ValueError('DOCUMENTDB_TEST_USER_OBJECT_ID is required for live recording.')
            try:
                user_oid = str(UUID(user_oid))
            except ValueError:
                raise ValueError('DOCUMENTDB_TEST_USER_OBJECT_ID must be a user object UUID.') from None
            self.kwargs['user_oid'] = user_oid
            self.name_replacer.register_name_pair(user_oid, playback_user_oid)

        # Entra auth must be enabled at create time to add Entra users.
        self._create_cluster(extra='--auth-allowed-modes NativeAuth MicrosoftEntraID ')

        # Grant a Microsoft Entra principal data-plane access (custom --type wrapper).
        self._cmd_retry(
            'documentdb mongocluster microsoft-entra-user assign -n {user_oid} --cluster-name {cluster} -g {rg} '
            '--type User --role db=admin role=root',
            checks=[
                self.check('name', '{user_oid}'),
                self.check('properties.provisioningState', 'Succeeded'),
                self.check('properties.identityProvider.type', 'MicrosoftEntraID'),
            ],
        )
        self.cmd(
            'documentdb mongocluster microsoft-entra-user show -n {user_oid} --cluster-name {cluster} -g {rg}',
            checks=[self.check('name', '{user_oid}')],
        )
        self.cmd(
            'documentdb mongocluster microsoft-entra-user list --cluster-name {cluster} -g {rg}',
            checks=[self.check("length([?name=='{user_oid}'])", 1)],
        )
        # Note: the service does not support updating an existing Microsoft Entra ID
        # user, so only assign/show/list/remove are exercised here.
        self._cmd_retry(
            'documentdb mongocluster microsoft-entra-user remove -n {user_oid} --cluster-name {cluster} -g {rg} --yes'
        )

        self._cmd_retry('documentdb mongocluster delete -n {cluster} -g {rg} --yes')

    # ---- test 4: managed identity (assign/show/remove) ----

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_documentdb_identity', location='eastus2')
    def test_documentdb_mongocluster_identity(self, resource_group):
        self._base_kwargs()
        self.kwargs.update({
            'mi1': self.create_random_name('cli-mc-mi', 20),
            'mi2': self.create_random_name('cli-mc-mi', 20),
        })

        # Two user-assigned identities. Normalize the resource group segment
        # casing returned by 'identity create'.
        mi1 = self.cmd('identity create -g {rg} -n {mi1} -l {loc}').get_output_in_json()
        self.kwargs['mi1_id'] = mi1['id'].replace('/resourcegroups/', '/resourceGroups/')
        mi2 = self.cmd('identity create -g {rg} -n {mi2} -l {loc}').get_output_in_json()
        self.kwargs['mi2_id'] = mi2['id'].replace('/resourcegroups/', '/resourceGroups/')

        # Create the cluster with the first user-assigned identity.
        self._create_cluster(
            extra='--user-assigned {mi1_id} --service-managed-failover-mode Disabled',
            checks=[self.check('properties.serviceManagedFailover.mode', 'Disabled')],
        )
        self.cmd(
            'documentdb mongocluster identity show -n {cluster} -g {rg}',
            checks=[
                self.check('type', 'UserAssigned'),
                self.exists('userAssignedIdentities."{mi1_id}"'),
            ],
        )

        # A second identity can be assigned once the cluster already has one.
        # The freshly assigned identity comes back with an empty value until its
        # client/principal ids populate, so the count is asserted instead.
        self._cmd_retry(
            'documentdb mongocluster identity assign -n {cluster} -g {rg} --user-assigned {mi2_id}',
            checks=[
                self.check('type', 'UserAssigned'),
                self.check('length(userAssignedIdentities)', 2),
            ],
        )
        self.cmd(
            'documentdb mongocluster wait -n {cluster} -g {rg} '
            '--custom "properties.provisioningState==\'Succeeded\'" '
            '--interval 30 --timeout 1800'
        )
        self.cmd(
            'documentdb mongocluster show -n {cluster} -g {rg}',
            checks=[
                self.check('properties.provisioningState', 'Succeeded'),
                self.check('properties.serviceManagedFailover.mode', 'Disabled'),
            ],
        )

        # 'identity list' returns the cluster's identity block (both identities).
        self.cmd(
            'documentdb mongocluster identity list -n {cluster} -g {rg}',
            checks=[
                self.check('type', 'UserAssigned'),
                self.check('length(userAssignedIdentities)', 2),
            ],
        )

        # Remove the second identity; it is no longer listed afterwards.
        # 'identity remove' now prompts for confirmation, so --yes is required.
        self._cmd_retry(
            'documentdb mongocluster identity remove -n {cluster} -g {rg} --user-assigned {mi2_id} --yes',
            checks=[self.not_exists('userAssignedIdentities."{mi2_id}"')],
        )
        self.cmd(
            'documentdb mongocluster wait -n {cluster} -g {rg} '
            '--custom "properties.provisioningState==\'Succeeded\'" '
            '--interval 30 --timeout 1800'
        )
        self.cmd(
            'documentdb mongocluster show -n {cluster} -g {rg}',
            checks=[
                self.check('properties.provisioningState', 'Succeeded'),
                self.check('properties.serviceManagedFailover.mode', 'Disabled'),
            ],
        )

        self._cmd_retry('documentdb mongocluster delete -n {cluster} -g {rg} --yes')

    # ---- test 5: cross-region replica (create/list/delete) ----

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_documentdb_replica', location='eastus2')
    def test_documentdb_mongocluster_replica(self, resource_group):
        self._base_kwargs()
        self.kwargs.update({
            'replica': self.create_random_name('cli-mc-rep', 20),
            'replica_loc': 'westus2',
        })

        self._create_cluster()

        # Compare the replica's own responses without assuming failover inheritance.
        self._cmd_retry(
            'documentdb mongocluster replica create -n {replica} -g {rg} '
            '--location {replica_loc} --source-cluster {cluster}',
            checks=[
                self.check('name', '{replica}'),
                self.check('properties.provisioningState', 'Succeeded'),
                self.check('properties.replica.role', 'GeoAsyncReplica'),
            ],
        )
        replica = self.cmd(
            'documentdb mongocluster show -n {replica} -g {rg}',
            checks=[self.check('properties.provisioningState', 'Succeeded')],
        ).get_output_in_json()
        replicas = self.cmd(
            'documentdb mongocluster replica list --source-cluster {cluster} -g {rg}',
            checks=[self.check("length([?name=='{replica}'])", 1)],
        ).get_output_in_json()
        listed_replica = next(item for item in replicas if item['name'] == self.kwargs['replica'])
        self.assertEqual(replica['id'].lower(), listed_replica['id'].lower())
        listed_properties = listed_replica.get('properties', {})
        if 'serviceManagedFailover' in listed_properties:
            self.assertIn('serviceManagedFailover', replica['properties'])
            self.assertEqual(
                replica['properties']['serviceManagedFailover'],
                listed_properties['serviceManagedFailover'],
            )
        else:
            logging.getLogger(__name__).info(
                'Replica list omitted optional failover data; its mode was not verified by that response.'
            )

        # Always compare the replica's full root-list representation with its own show.
        clusters = self.cmd(
            'documentdb mongocluster list -g {rg}',
            checks=[self.check("length([?name=='{replica}'])", 1)],
        ).get_output_in_json()
        listed_cluster = next(item for item in clusters if item['name'] == self.kwargs['replica'])
        self.assertEqual(replica['id'].lower(), listed_cluster['id'].lower())
        self.assertIn(
            'properties', listed_cluster,
            'Root cluster list omitted properties; replica failover comparison is unavailable.',
        )
        self.assertEqual(
            'serviceManagedFailover' in replica['properties'],
            'serviceManagedFailover' in listed_cluster['properties'],
        )
        self.assertEqual(
            replica['properties'].get('serviceManagedFailover'),
            listed_cluster['properties'].get('serviceManagedFailover'),
        )
        self._cmd_retry('documentdb mongocluster delete -n {replica} -g {rg} --yes')

        self._cmd_retry('documentdb mongocluster delete -n {cluster} -g {rg} --yes')

    # ---- test 6: point-in-time restore ----

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_documentdb_restore', location='eastus2')
    def test_documentdb_mongocluster_restore(self, resource_group):
        self._base_kwargs()
        self.kwargs['restored'] = self.create_random_name('cli-mc-rst', 20)

        self._create_cluster(storage_type='PremiumSSD')

        # Wait (via the native wait command) until the first backup produces a
        # restore point, then read that point in time and restore into a new
        # cluster from it.
        self._wait_for_restore_point()
        self._cmd_retry(
            'documentdb mongocluster restore -n {restored} -g {rg} --location {loc} '
            '--source-cluster {cluster} --restore-time {restore_time} '
            '--admin-user {admin} --password {password}',
            checks=[
                self.check('name', '{restored}'),
                self.check('properties.provisioningState', 'Succeeded'),
                self.check('properties.administrator.userName', '{admin}'),
                self.check('properties.compute.tier', 'M30'),
                self.check('properties.storage.sizeGb', 128),
                self.check('properties.storage.type', 'PremiumSSD'),
                self.check('properties.sharding.shardCount', 1),
                self.check('properties.highAvailability.targetMode', 'Disabled'),
                self.check('properties.authConfig.allowedModes[0]', 'NativeAuth'),
                self.check('length(properties.authConfig.allowedModes)', 1),
            ],
        )
        self._cmd_retry('documentdb mongocluster delete -n {restored} -g {rg} --yes')

        self._cmd_retry('documentdb mongocluster delete -n {cluster} -g {rg} --yes')

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_documentdb_restore_storage', location='eastus2')
    def test_documentdb_mongocluster_restore_storage_type(self, resource_group):
        self._test_restore_target_configuration(
            '--storage-type PremiumSSDv2',
            storage_type='PremiumSSDv2',
            public_network_access='Enabled',
        )

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_documentdb_restore_network', location='eastus2')
    def test_documentdb_mongocluster_restore_public_network_access(self, resource_group):
        self._test_restore_target_configuration(
            '--public-network-access Disabled',
            storage_type='PremiumSSD',
            public_network_access='Disabled',
        )

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_documentdb_restore_options', location='eastus2')
    def test_documentdb_mongocluster_restore_target_configuration(self, resource_group):
        self._test_restore_target_configuration(
            '--storage-type PremiumSSDv2 --public-network-access Disabled',
            storage_type='PremiumSSDv2',
            public_network_access='Disabled',
        )

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_documentdb_restore_tags', location='eastus2')
    def test_documentdb_mongocluster_restore_tags(self, resource_group):
        self._test_restore_target_configuration(
            '--tags environment=restored team=documentdb',
            storage_type='PremiumSSD',
            public_network_access='Enabled',
            expected_tags={'environment': 'restored', 'team': 'documentdb'},
        )

    def _test_restore_target_configuration(
            self, extra, storage_type, public_network_access, expected_tags=None):
        self._base_kwargs()
        self.kwargs['restored'] = self.create_random_name('cli-mc-rst', 20)

        create_extra = '--public-network-access Enabled'
        if expected_tags is not None:
            create_extra += ' --tags environment=source sourceOnly=present'
        self._create_cluster(extra=create_extra, storage_type='PremiumSSD')
        self.cmd(
            'documentdb mongocluster show -n {cluster} -g {rg}',
            checks=[
                self.check('properties.provisioningState', 'Succeeded'),
                self.check('properties.clusterStatus', 'Ready'),
                self.check('properties.storage.type', 'PremiumSSD'),
                self.check('properties.publicNetworkAccess', 'Enabled'),
            ] + ([
                self.check('tags', {'environment': 'source', 'sourceOnly': 'present'}),
            ] if expected_tags is not None else []),
        )
        self._wait_for_restore_point()
        self._cmd_retry(
            'documentdb mongocluster restore -n {restored} -g {rg} --location {loc} '
            '--source-cluster {cluster} --restore-time {restore_time} '
            '--admin-user {admin} --password {password} --no-wait ' + extra
        )
        self.cmd(
            'documentdb mongocluster wait -n {restored} -g {rg} '
            '--custom "properties.provisioningState==\'Succeeded\' && '
            'properties.clusterStatus==\'Ready\'" --interval 60 --timeout 7200'
        )
        self.cmd(
            'documentdb mongocluster show -n {restored} -g {rg}',
            checks=[
                self.check('name', '{restored}'),
                self.check('properties.provisioningState', 'Succeeded'),
                self.check('properties.clusterStatus', 'Ready'),
                self.check('properties.storage.type', storage_type),
                self.check('properties.storage.sizeGb', 128),
                self.check('properties.publicNetworkAccess', public_network_access),
                self.check('properties.authConfig.allowedModes', ['NativeAuth']),
                self.check('properties.administrator.userName', '{admin}'),
            ] + ([
                self.check('tags', expected_tags),
            ] if expected_tags is not None else []),
        )
        self._cmd_retry('documentdb mongocluster delete -n {restored} -g {rg} --yes')
        self._cmd_retry('documentdb mongocluster delete -n {cluster} -g {rg} --yes')

    # ---- test 8: point-in-time restore with CMK and managed identity ----

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_documentdb_restore_cmk', location='eastus2')
    def test_documentdb_mongocluster_restore_cmk(self, resource_group):
        self._test_restore_cmk(entra_only=False)

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_documentdb_restore_entra_cmk', location='eastus2')
    def test_documentdb_mongocluster_restore_entra_cmk(self, resource_group):
        self._test_restore_cmk(entra_only=True)

    def _test_restore_cmk(self, entra_only):
        self._base_kwargs()
        self.kwargs.update({
            'restored': self.create_random_name('cli-mc-rst', 20),
            'mi': self.create_random_name('climcmi', 20),
            'kv': self.create_random_name('climckv', 20),
            'key': 'cli-mc-restore-key',
        })

        if not entra_only:
            self._create_cluster(storage_type='PremiumSSD')

        mi = self.cmd('identity create -g {rg} -n {mi} -l {loc}').get_output_in_json()
        self.kwargs['mi_id'] = mi['id'].replace('/resourcegroups/', '/resourceGroups/')
        self.kwargs['mi_principal'] = mi['principalId']

        self.cmd(
            'keyvault create -g {rg} -n {kv} -l {loc} '
            '--enable-purge-protection true --enable-rbac-authorization false'
        )
        self.cmd(
            'keyvault set-policy -g {rg} -n {kv} --object-id {mi_principal} '
            '--key-permissions get list wrapKey unwrapKey'
        )
        key = self.cmd(
            'keyvault key create --vault-name {kv} -n {key} --kty RSA'
        ).get_output_in_json()
        self.kwargs['key_url'] = key['key']['kid'].rsplit('/', 1)[0]

        encryption_checks = [
            self.check(
                'properties.encryption.customerManagedKeyEncryption.'
                'keyEncryptionKeyIdentity.identityType',
                'UserAssignedIdentity',
            ),
            self.check(
                'properties.encryption.customerManagedKeyEncryption.'
                'keyEncryptionKeyIdentity.userAssignedIdentityResourceId',
                '{mi_id}',
            ),
            self.check(
                'properties.encryption.customerManagedKeyEncryption.keyEncryptionKeyUrl',
                '{key_url}',
            ),
        ]
        auth_checks = [
            self.check(
                'properties.authConfig.allowedModes[0]',
                'MicrosoftEntraID' if entra_only else 'NativeAuth',
            ),
            self.check('length(properties.authConfig.allowedModes)', 1),
        ]
        if entra_only:
            auth_checks.extend([
                self.not_exists('properties.administrator.userName'),
                self.not_exists('properties.administrator.password'),
            ])
            # Seed the encrypted Entra-only source via REST because generated
            # create still requires native credentials. Restore uses the CLI.
            self.kwargs['subscription_id'] = self.get_subscription_id()
            self.kwargs['source_body'] = json.dumps({
                'location': self.kwargs['loc'],
                'identity': {
                    'type': 'UserAssigned',
                    'userAssignedIdentities': {self.kwargs['mi_id']: {}},
                },
                'properties': {
                    'authConfig': {'allowedModes': ['MicrosoftEntraID']},
                    'compute': {'tier': 'M30'},
                    'storage': {'sizeGb': 128, 'type': 'PremiumSSD'},
                    'sharding': {'shardCount': 1},
                    'highAvailability': {'targetMode': 'Disabled'},
                    'encryption': {
                        'customerManagedKeyEncryption': {
                            'keyEncryptionKeyIdentity': {
                                'identityType': 'UserAssignedIdentity',
                                'userAssignedIdentityResourceId': self.kwargs['mi_id'],
                            },
                            'keyEncryptionKeyUrl': self.kwargs['key_url'],
                        },
                    },
                },
            })
            self.cmd(
                'rest --method put --url /subscriptions/{subscription_id}/resourceGroups/{rg}/'
                'providers/Microsoft.DocumentDB/mongoClusters/{cluster}?api-version=2026-10-15-preview '
                "--body '{source_body}'"
            )
            self.cmd(
                'documentdb mongocluster wait -n {cluster} -g {rg} '
                '--custom "properties.provisioningState==\'Succeeded\'" '
                '--interval 60 --timeout 14400'
            )
            self.cmd(
                'documentdb mongocluster show -n {cluster} -g {rg}',
                checks=[
                    self.check('properties.provisioningState', 'Succeeded'),
                    self.check('identity.type', 'UserAssigned'),
                    self.exists('identity.userAssignedIdentities."{mi_id}"'),
                    self.check('identity.userAssignedIdentities."{mi_id}".principalId', '{mi_principal}'),
                ] + encryption_checks + auth_checks,
            )
        else:
            auth_checks.append(self.check('properties.administrator.userName', '{admin}'))

        enc = {
            'customer-managed-key-encryption': {
                'key-encryption-key-identity': {
                    'identity-type': 'UserAssignedIdentity',
                    'user-assigned-identity-resource-id': self.kwargs['mi_id'],
                },
                'key-encryption-key-url': self.kwargs['key_url'],
            }
        }
        enc_file = os.path.join(
            tempfile.gettempdir(),
            'cli_documentdb_restore_cmk_enc_{}.json'.format(self.kwargs['cluster']),
        )
        with open(enc_file, 'w') as handle:
            json.dump(enc, handle)
        self.kwargs['enc_file'] = enc_file.replace('\\', '/')

        try:
            self._wait_for_restore_point()
            administrator_args = '' if entra_only else '--admin-user {admin} --password {password} '
            self._cmd_retry(
                'documentdb mongocluster restore -n {restored} -g {rg} --location {loc} '
                '--source-cluster {cluster} --restore-time {restore_time} '
                + administrator_args +
                '--user-assigned {mi_id} --encryption @{enc_file} --no-wait'
            )
            self.cmd(
                'documentdb mongocluster wait -n {restored} -g {rg} '
                '--custom "properties.provisioningState==\'Succeeded\'" '
                '--interval 60 --timeout 14400'
            )
            self.cmd(
                'documentdb mongocluster show -n {restored} -g {rg}',
                checks=[
                    self.check('name', '{restored}'),
                    self.check('properties.provisioningState', 'Succeeded'),
                ] + encryption_checks + auth_checks,
            )
        finally:
            if os.path.exists(enc_file):
                os.remove(enc_file)

        self.cmd(
            'documentdb mongocluster identity show -n {restored} -g {rg}',
            checks=[
                self.check('type', 'UserAssigned'),
                self.exists('userAssignedIdentities."{mi_id}"'),
                self.check('userAssignedIdentities."{mi_id}".principalId', '{mi_principal}'),
            ],
        )
        self._cmd_retry('documentdb mongocluster delete -n {restored} -g {rg} --yes')
        self._cmd_retry('documentdb mongocluster delete -n {cluster} -g {rg} --yes')

    # ---- test 9: customer-managed key (CMK) encryption at rest ----

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_documentdb_cmk', location='eastus2')
    def test_documentdb_mongocluster_cmk(self, resource_group):
        self._base_kwargs()
        self.kwargs.update({
            'mi': self.create_random_name('climcmi', 20),
            'kv': self.create_random_name('climckv', 20),
            'key': 'cli-mc-cmk-key',
        })

        # A user-assigned identity that the cluster uses to reach the key vault.
        mi = self.cmd('identity create -g {rg} -n {mi} -l {loc}').get_output_in_json()
        self.kwargs['mi_id'] = mi['id'].replace('/resourcegroups/', '/resourceGroups/')
        self.kwargs['mi_principal'] = mi['principalId']

        # A key vault with purge protection (required for CMK) using access
        # policies so the identity can wrap/unwrap the key.
        self.cmd(
            'keyvault create -g {rg} -n {kv} -l {loc} '
            '--enable-purge-protection true --enable-rbac-authorization false'
        )
        self.cmd(
            'keyvault set-policy -g {rg} -n {kv} --object-id {mi_principal} '
            '--key-permissions get list wrapKey unwrapKey'
        )
        key = self.cmd(
            'keyvault key create --vault-name {kv} -n {key} --kty RSA'
        ).get_output_in_json()
        # The key-encryption-key URL must not carry the key version.
        self.kwargs['key_url'] = key['key']['kid'].rsplit('/', 1)[0]

        # The encryption configuration is passed as a JSON file because the key
        # URL cannot go through the shorthand syntax cleanly.
        enc = {
            'customer-managed-key-encryption': {
                'key-encryption-key-identity': {
                    'identity-type': 'UserAssignedIdentity',
                    'user-assigned-identity-resource-id': self.kwargs['mi_id'],
                },
                'key-encryption-key-url': self.kwargs['key_url'],
            }
        }
        enc_file = os.path.join(
            tempfile.gettempdir(),
            'cli_documentdb_cmk_enc_{}.json'.format(self.kwargs['cluster']),
        )
        with open(enc_file, 'w') as handle:
            json.dump(enc, handle)
        self.kwargs['enc_file'] = enc_file.replace('\\', '/')

        try:
            self._cmd_retry(
                'documentdb mongocluster create -n {cluster} -g {rg} --location {loc} '
                '--admin-user {admin} --password {password} '
                '--tier M30 --storage-size 128 --storage-type PremiumSSD '
                '--shard-count 1 --high-availability Disabled '
                '--user-assigned {mi_id} --encryption @{enc_file}',
                checks=[
                    self.check('name', '{cluster}'),
                    self.check('properties.provisioningState', 'Succeeded'),
                    self.check(
                        'properties.encryption.customerManagedKeyEncryption.'
                        'keyEncryptionKeyIdentity.identityType',
                        'UserAssignedIdentity',
                    ),
                    self.check(
                        'properties.encryption.customerManagedKeyEncryption.'
                        'keyEncryptionKeyIdentity.userAssignedIdentityResourceId',
                        '{mi_id}',
                    ),
                    self.check(
                        'properties.encryption.customerManagedKeyEncryption.keyEncryptionKeyUrl',
                        '{key_url}',
                    ),
                ],
            )
        finally:
            if os.path.exists(enc_file):
                os.remove(enc_file)

        # CMK is the only scenario that uses a managed identity on the cluster
        # today, so validate that the user-assigned identity is actually assigned.
        self.cmd(
            'documentdb mongocluster identity show -n {cluster} -g {rg}',
            checks=[
                self.check('type', 'UserAssigned'),
                self.exists('userAssignedIdentities."{mi_id}"'),
                self.check(
                    'userAssignedIdentities."{mi_id}".principalId',
                    '{mi_principal}',
                ),
            ],
        )

        self._cmd_retry('documentdb mongocluster delete -n {cluster} -g {rg} --yes')

    # ---- tests 10-11: replica promote (forced and planned) ----

    def _test_replica_promote(self, promote_option):
        self._base_kwargs()
        self.kwargs.update({
            'replica': self.create_random_name('cli-mc-rep', 20),
            'replica_loc': 'westus2',
            'promote_option': promote_option,
        })

        # A source cluster and a cross-region replica are the starting topology
        # for a promote.
        self._create_cluster()
        self._cmd_retry(
            'documentdb mongocluster replica create -n {replica} -g {rg} '
            '--location {replica_loc} --source-cluster {cluster}',
            checks=[
                self.check('name', '{replica}'),
                self.check('properties.provisioningState', 'Succeeded'),
                self.check('properties.replica.role', 'GeoAsyncReplica'),
            ],
        )

        if promote_option == 'Forced':
            # A --source-cluster that does not match the replica's actual source
            # is rejected before any emergency promotion is attempted.
            self.cmd(
                'documentdb mongocluster replica promote -n {replica} -g {rg} '
                '--source-cluster wrong-source-cluster --mode Switchover '
                '--promote-option Forced --yes',
                expect_failure=True,
            )

        # Exercise the selected promotion option through the service request.
        self._cmd_retry(
            'documentdb mongocluster replica promote -n {replica} -g {rg} '
            '--source-cluster {cluster} --mode Switchover '
            '--promote-option {promote_option} --yes'
        )
        self.cmd(
            'documentdb mongocluster wait -n {replica} -g {rg} '
            '--custom "properties.provisioningState==\'Succeeded\'"'
        )
        self.cmd(
            'documentdb mongocluster show -n {replica} -g {rg}',
            checks=[
                self.check('properties.provisioningState', 'Succeeded'),
                self.check('properties.replica.role', 'Primary'),
            ],
        )

        # The roles are swapped by the switchover, so the former source is now a
        # replica and must be deleted before the newly promoted primary.
        self._cmd_retry('documentdb mongocluster delete -n {cluster} -g {rg} --yes')
        self._cmd_retry('documentdb mongocluster delete -n {replica} -g {rg} --yes')

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_documentdb_promote', location='eastus2')
    def test_documentdb_mongocluster_replica_promote(self, resource_group):
        self._test_replica_promote('Forced')

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_documentdb_promote', location='eastus2')
    def test_documentdb_mongocluster_replica_promote_planned(self, resource_group):
        self._test_replica_promote('Planned')

    # ---- test 12: additional cluster properties (create + update coverage) ----

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_documentdb_props', location='eastus2')
    def test_documentdb_mongocluster_properties(self, resource_group):
        self._base_kwargs()

        # Create a cluster exercising the additional create-time properties:
        # server version, public network access, tags, the allowed authentication
        # modes, and the preview-features switch. GeoReplicas is currently the
        # only preview feature; it is set here purely to cover the
        # --preview-features parameter and is unrelated to whether a geo-replica
        # can later be created. The data API can only be toggled after the cluster
        # is provisioned, so it is exercised via updates below.
        self._cmd_retry(
            'documentdb mongocluster create -n {cluster} -g {rg} --location {loc} '
            '--admin-user {admin} --password {password} '
            '--tier M30 --storage-size 128 --storage-type PremiumSSDv2 '
            '--shard-count 1 --high-availability Disabled '
            '--server-version 7.0 --public-network-access Enabled '
            '--auth-allowed-modes NativeAuth MicrosoftEntraID '
            '--preview-features GeoReplicas --tags env=prod team=cli',
            checks=[
                self.check('name', '{cluster}'),
                self.check('properties.provisioningState', 'Succeeded'),
                self.check('properties.serverVersion', '7.0'),
                self.check('properties.publicNetworkAccess', 'Enabled'),
                self.check('length(properties.authConfig.allowedModes)', 2),
                self.check('properties.previewFeatures[0]', 'GeoReplicas'),
                self.check('tags.env', 'prod'),
                self.check('tags.team', 'cli'),
            ],
        )

        # Enable the Mongo data API (only permitted once the cluster is
        # provisioned and while public network access is enabled). Enabling the
        # data API keeps the cluster in an ``Updating`` state while the data API
        # endpoint provisions, so wait for it to settle before the next update.
        self._cmd_retry(
            'documentdb mongocluster update -n {cluster} -g {rg} --data-api-mode Enabled',
            checks=[self.check('properties.dataApi.mode', 'Enabled')],
        )
        self.cmd(
            'documentdb mongocluster wait -n {cluster} -g {rg} '
            '--custom "properties.provisioningState==\'Succeeded\'"'
        )

        # Disable the data API and public network access and change tags. The
        # service only allows the network bypass mode to be enabled once public
        # network access is disabled, so this is the first step toward that.
        self._cmd_retry(
            'documentdb mongocluster update -n {cluster} -g {rg} '
            '--data-api-mode Disabled --public-network-access Disabled --tags env=dev',
            checks=[
                self.check('properties.dataApi.mode', 'Disabled'),
                self.check('properties.publicNetworkAccess', 'Disabled'),
                self.check('tags.env', 'dev'),
            ],
        )
        self.cmd(
            'documentdb mongocluster wait -n {cluster} -g {rg} '
            '--custom "properties.provisioningState==\'Succeeded\'"'
        )

        # Restrict authentication to Microsoft Entra ID only. The network bypass
        # mode also requires native authentication to be disabled.
        self._cmd_retry(
            'documentdb mongocluster update -n {cluster} -g {rg} '
            '--auth-allowed-modes MicrosoftEntraID',
            checks=[
                self.check('length(properties.authConfig.allowedModes)', 1),
                self.check('properties.authConfig.allowedModes[0]', 'MicrosoftEntraID'),
            ],
        )
        self.cmd(
            'documentdb mongocluster wait -n {cluster} -g {rg} '
            '--custom "properties.provisioningState==\'Succeeded\'"'
        )

        # Enable the Azure Cosmos DB network bypass mode. This is an update-only
        # property and its prerequisites (public network access disabled, Entra
        # ID-only auth) are now satisfied.
        self._cmd_retry(
            'documentdb mongocluster update -n {cluster} -g {rg} '
            '--network-bypass-mode AzureCosmosDB',
            checks=[self.check('properties.networkBypassMode', 'AzureCosmosDB')],
        )
        self.cmd(
            'documentdb mongocluster wait -n {cluster} -g {rg} '
            '--custom "properties.provisioningState==\'Succeeded\'"'
        )

        # Exercise the generic update arguments (--set/--add/--remove). The
        # update command performs a read-modify-write PATCH, so --set merges into
        # the existing tags rather than replacing them: the previously set
        # ``env=dev`` tag is preserved while a new tag is added.
        self._cmd_retry(
            'documentdb mongocluster update -n {cluster} -g {rg} '
            '--set tags.updatedBy=cli',
            checks=[
                self.check('tags.updatedBy', 'cli'),
                self.check('tags.env', 'dev'),
            ],
        )

        self._cmd_retry('documentdb mongocluster delete -n {cluster} -g {rg} --yes')

    # ---- test 13: negative cases (validation + service rejections) ----

    @AllowLargeResponse()
    @ResourceGroupPreparer(name_prefix='cli_test_documentdb_neg', location='eastus2')
    def test_documentdb_mongocluster_negative(self, resource_group):
        self._base_kwargs()

        # Client-side validation (invalid enum values and a missing required
        # argument) makes the parser raise SystemExit before any request is sent.
        client_side_failures = [
            'documentdb mongocluster create -n {cluster} -g {rg} --location {loc} '
            '--admin-user {admin} --password {password} --tier M30 --storage-size 128 '
            '--storage-type NotARealDisk --shard-count 1 --high-availability Disabled',
            'documentdb mongocluster create -n {cluster} -g {rg} --location {loc} '
            '--admin-user {admin} --password {password} --tier M30 --storage-size 128 '
            '--storage-type PremiumSSDv2 --shard-count 1 --high-availability NotAMode',
            'documentdb mongocluster replica promote -n {cluster} -g {rg} --mode Switchover',
            'documentdb mongocluster replica promote -n {cluster} -g {rg} '
            '--mode NotSwitchover --promote-option Forced',
        ]
        for command in client_side_failures:
            with self.assertRaises(SystemExit):
                self.cmd(command)

        # Operations on resources that do not exist are rejected by the service.
        self.cmd(
            'documentdb mongocluster show -n {cluster} -g {rg}',
            expect_failure=True,
        )
        self.cmd(
            'documentdb mongocluster firewall-rule show -n missing-rule '
            '--cluster-name {cluster} -g {rg}',
            expect_failure=True,
        )
        self.cmd(
            'documentdb mongocluster microsoft-entra-user show -n missing-user '
            '--cluster-name {cluster} -g {rg}',
            expect_failure=True,
        )
        self.cmd(
            'documentdb mongocluster replica list --source-cluster {cluster} -g {rg}',
            expect_failure=True,
        )


if __name__ == '__main__':
    unittest.main()
