# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import hashlib
import json
import os
import re
import shutil
import tempfile
import uuid
from pathlib import Path

from azure.core.exceptions import HttpResponseError
from azure.cli.core._profile import Profile
from azure.cli.core.azclierror import HTTPError, ValidationError
from azure.cli.core.util import send_raw_request
from azure.cli.testsdk import ScenarioTest
from azure.cli.testsdk.scenario_tests import AllowLargeResponse, RecordingProcessor
from azure.cli.testsdk.scenario_tests.const import MOCKED_SUBSCRIPTION_ID, MOCKED_TENANT_ID

POLICY_ID = '/providers/Microsoft.Authorization/policySetDefinitions/bebfcba2-e789-4da6-9043-726ef3a00d02'
POLICY_VERSION = '1.1.0-preview'
POLICY_API = '2024-04-01'
GROUP_API = '2022-09-01'
SQL_API = '2023-08-01'
SCOPE_LABEL = 'CLI recording subscription'
LOCATION = 'koreacentral'
SQL_SOURCE_LOCATION = 'koreasouth'
SQL_SOURCE_PURPOSE = 'SovereignCliRemediationSource'
SQL_RECORDING_SUFFIX = '000000000001'
POLICY_PARAMETERS = {'effect': {'value': 'Audit'}, 'listOfAllowedLocations': {'value': [LOCATION]}}
CREATE_COMMAND = (
    'az sovereign sovereign-view create --subscription {subscription} -g {rg} -n {name} '
    '--location {location} --identity type=SystemAssigned --scope "@{scope}" --dimension-settings "@{settings}" ')


def _live_target(environment):
    if environment.get('AZURE_CLI_TEST_DEV_RESOURCE_GROUP_NAME'):
        raise ValueError('Sovereign recordings must not reuse an existing development resource group.')
    if environment.get('AZURE_TEST_SKIP_ASSERT', '').lower() == 'true':
        raise ValueError('Recording assertions must not be disabled.')
    values = []
    for key in ('SOVEREIGN_CLI_TEST_SUBSCRIPTION_ID', 'SOVEREIGN_CLI_TEST_TENANT_ID'):
        try:
            value = uuid.UUID(environment.get(key, ''))
        except ValueError as error:
            raise ValueError(f'Set {key} to the approved test scope GUID.') from error
        if not value.int:
            raise ValueError(f'{key} must not be the playback placeholder GUID.')
        values.append(str(value))
    return tuple(values)


def _assignment_id(subscription, group, view):
    # Map the real deterministic name to the name calculated from SDK-scrubbed inputs.
    scope = f'/subscriptions/{subscription}'
    owner = f'{scope}/resourceGroups/{group}/providers/Microsoft.Sovereign/sovereignViews/{view}'
    digest = hashlib.sha256(f'{owner.lower()}|{POLICY_ID.lower()}|{scope.lower()}'.encode()).hexdigest()[:20]
    return f'{scope}/providers/Microsoft.Authorization/policyAssignments/sv-{digest}'


class SovereignIdentityScrubber(RecordingProcessor):
    @classmethod
    def _scrub(cls, value):
        if isinstance(value, list):
            return [cls._scrub(item) for item in value]
        if isinstance(value, dict):
            result = {}
            for key, item in value.items():
                if key in ('principalId', 'tenantId') and isinstance(item, str):
                    result[key] = MOCKED_TENANT_ID
                elif key in ('createdBy', 'lastModifiedBy') and isinstance(item, str):
                    result[key] = 'recording@example.invalid'
                else:
                    result[key] = cls._scrub(item)
            return result
        return value

    def process_response(self, response):
        for key in list(response['headers']):
            if key.lower() in ('set-cookie', 'www-authenticate', 'x-ms-operation-identifier'):
                del response['headers'][key]
        try:
            body = json.loads(response['body']['string'])
        except (ValueError, TypeError):
            return response
        response['body']['string'] = json.dumps(self._scrub(body))
        return response


class SovereignOperationScrubber(RecordingProcessor):
    _sensitive_values = (
        re.compile(r"""/(?:operationStatuses|operationResults)/([^/?#\s"'<>\\]+)""", re.IGNORECASE),
        re.compile(r'\b([0-9a-f-]{36}(?:\*|%2a)[0-9a-f]{64})\b', re.IGNORECASE),
        re.compile(r'"(?:remediationId|databaseId)"\s*:\s*"([0-9a-f-]{36})"', re.IGNORECASE),
    )
    _placeholder = re.compile(r'00000000-0000-4000-8000-\d{12}')
    _signed_query = re.compile(
        r"""([?&](?:t|c|s|h|sig|signature|token|access_token)=)[^&#\s"'<>\\]+""", re.IGNORECASE)
    _poll_headers = ('location', 'azure-asyncoperation', 'operation-location')

    def __init__(self):
        self._aliases = {}

    def _replace(self, text):
        for pattern in self._sensitive_values:
            for value in pattern.findall(text):
                if value not in self._aliases and not self._placeholder.fullmatch(value):
                    self._aliases[value] = f'00000000-0000-4000-8000-{len(self._aliases) + 1:012d}'
        # A signed poll token can contain the same GUID that appears on its own.
        for value in sorted(self._aliases, key=len, reverse=True):
            text = text.replace(value, self._aliases[value])
        return self._signed_query.sub(r'\1REDACTED', text)

    def _scrub_body(self, body):
        if not body:
            return body
        if isinstance(body, bytes):
            return self._replace(body.decode('utf-8')).encode('utf-8')
        return self._replace(body)

    def process_request(self, request):
        request.uri = self._replace(request.uri)
        request.body = self._scrub_body(request.body)
        return request

    def process_response(self, response):
        for header in self._poll_headers:
            self.replace_header_fn(response, header, self._replace)
        response['body']['string'] = self._scrub_body(response['body']['string'])
        return response


class SovereignReadOnlyNamesScrubber(RecordingProcessor):
    def __init__(self):
        self.names = {}

    def _name(self, value, kind):
        if value.startswith('recorded-'):
            return value
        key = value.lower()
        if key not in self.names:
            self.names[key] = f'recorded-{kind}-{len(self.names) + 1:06}'
        return self.names[key]

    def _replace(self, text):
        def resource_id(match):
            parts = match.group().split('/')
            for index, part in enumerate(parts):
                if part.lower() == 'resourcegroups' and index + 1 < len(parts):
                    parts[index + 1] = self._name(parts[index + 1], 'rg')
                if part.lower() == 'providers' and index + 3 < len(parts):
                    for name_index in range(index + 3, len(parts), 2):
                        parts[name_index] = self._name(parts[name_index], 'resource')
            return '/'.join(parts)

        text = re.sub(r'/subscriptions/[0-9a-f-]{36}/[^"\s\'<>()?,]+', resource_id, text, flags=re.IGNORECASE)
        for old, new in sorted(self.names.items(), key=lambda item: len(item[0]), reverse=True):
            text = re.sub(r'(?<![\w.-])' + re.escape(old) + r'(?![\w.-])', new, text, flags=re.IGNORECASE)
        return text

    def process_request(self, request):
        request.uri = self._replace(request.uri)
        if request.body:
            is_bytes = isinstance(request.body, bytes)
            body = request.body.decode('utf-8') if is_bytes else request.body
            body = self._replace(body)
            request.body = body.encode('utf-8') if is_bytes else body
        return request

    def process_response(self, response):
        body = response['body']['string']
        if body:
            response['body']['string'] = self._replace(body.decode('utf-8') if isinstance(body, bytes) else body)
        return response


def _readonly_fixture(value, subscription):
    match = re.fullmatch(
        r'/subscriptions/([^/]+)/resourceGroups/([^/]+)/providers/Microsoft.Sovereign/sovereignViews/([^/]+)',
        value, re.IGNORECASE)
    if not match or match[1].lower() != subscription.lower():
        raise ValueError('Set SOVEREIGN_CLI_READONLY_VIEW_ID to the approved data fixture in the selected subscription.')
    group = re.fullmatch(r'rg-sovrec-readonly-([0-9a-f]{12})', match[2])
    if not group or match[3] != f'sv-sovrec-readonly-{group[1]}':
        raise ValueError('Read-only recording must target a dedicated Sovereign CLI recording fixture.')
    return match[2], match[3]


def _remediation_fixture_suffix(value, subscription):
    match = re.fullmatch(
        r'/subscriptions/([^/]+)/resourceGroups/rg-sovrec-sql-([0-9a-f]{12})'
        r'/providers/Microsoft\.Sql/servers/sql-sovrec-\2/databases/db-sovrec-\2',
        value, re.IGNORECASE)
    if not match or match[1].lower() != subscription.lower():
        raise ValueError('Set SOVEREIGN_CLI_REMEDIATION_DB_ID to a dedicated SQL recording fixture in this subscription.')
    return match[2].lower()


class SovereignScenario(ScenarioTest):
    def __init__(self, method_name):
        super().__init__(method_name)
        # Preserve SDK processor order: name replacement can convert request bytes to text.
        self.recording_processors.extend([SovereignIdentityScrubber(), SovereignOperationScrubber()])
        self.vcr.filter_headers = [*self.vcr.filter_headers, 'cookie', 'x-ms-operation-identifier']
        self.vcr.match_on = ('method', 'scheme', 'host', 'port', 'path', 'query', 'body')
        self._subscription = None
        self._tenant = None
        self._scope_name = SCOPE_LABEL
        self._group = None
        self._views = {}
        self._inputs = None

    def setUp(self):
        if os.environ.get('AZURE_TEST_SKIP_ASSERT', '').lower() == 'true':
            raise ValueError('Recording/playback assertions must not be disabled.')
        if self.in_recording:
            if not self.is_live or os.environ.get('SOVEREIGN_CLI_ALLOW_LIVE') != '1':
                self.skipTest('No implicit live fallback. Record with --live and SOVEREIGN_CLI_ALLOW_LIVE=1.')
            self._subscription, self._tenant = _live_target(os.environ)
        else:
            self._subscription, self._tenant = MOCKED_SUBSCRIPTION_ID, MOCKED_TENANT_ID
            self.vcr.record_mode = 'none'
        if self.cli_ctx.cloud.name != 'AzureCloud':
            raise ValueError('These Korea Central scenarios require the approved AzureCloud test context.')
        super().setUp()
        if self.in_recording:
            account = Profile(cli_ctx=self.cli_ctx).get_subscription(self._subscription)
            if account['tenantId'].lower() != self._tenant or account.get('state') != 'Enabled':
                raise ValueError('The cached subscription does not match the approved enabled test tenant.')
            self._scope_name = account['name']
            self.name_replacer.register_name_pair(self._subscription, MOCKED_SUBSCRIPTION_ID)
            self.name_replacer.register_name_pair(self._tenant, MOCKED_TENANT_ID)
            self.name_replacer.register_name_pair(self._scope_name, SCOPE_LABEL)
        self.kwargs.update(subscription=self._subscription, location=LOCATION)
        self._inputs = Path(tempfile.mkdtemp(prefix='sovereign-cli-recording-'))
        self.addCleanup(self._cleanup_owned_resources)
        provider = self.cmd(
            'az provider show --namespace Microsoft.Sovereign --subscription {subscription}'
        ).get_output_in_json()
        self.assertEqual(provider['registrationState'], 'Registered', 'Register test scopes separately before recording.')
        resource_type = next(item for item in provider['resourceTypes'] if item['resourceType'] == 'sovereignViews')
        self.assertIn('Korea Central', resource_type['locations'])
        self.assertIn('2026-10-31-preview', resource_type['apiVersions'])

    def _create_group(self):
        self._group = self.create_random_name(prefix='rg-sovrec-', length=32)
        self.kwargs.update(rg=self._group, case=self._testMethodName)
        self.cmd('az group exists --subscription {subscription} -n {rg}', checks=[self.check('@', False)])
        self.cmd(
            'az group create --subscription {subscription} -n {rg} --location {location} '
            '--tags purpose=SovereignCliRecording recordingTest={case}',
            checks=[self.check('location', LOCATION)])

    def _prepare_view(self):
        name = self.create_random_name(prefix='sv-sovrec-', length=32)
        assignment_id = _assignment_id(self._subscription, self._group, name)
        if self.in_recording:
            names = dict(self.name_replacer.names_name)
            sanitized = _assignment_id(MOCKED_SUBSCRIPTION_ID, names[self._group], names[name])
            self.name_replacer.register_name_pair(assignment_id.rsplit('/', 1)[1], sanitized.rsplit('/', 1)[1])
        self._views[name] = assignment_id
        self.kwargs['name'] = name
        self._write_json('scope', {
            'subscriptions': [{'id': self._subscription, 'name': self._scope_name}], 'management-groups': [],
        })
        self._write_json('initiatives', [{
            'policy-initiative-id': POLICY_ID, 'dimension': 'DataResidency', 'policy-version': POLICY_VERSION,
            'assignment-parameters': POLICY_PARAMETERS,
        }])
        self._write_json('settings', {
            'data-residency': {
                'resource-evaluation-scope': 'ResourceOnly', 'parameters': {'allowed-locations': [LOCATION]},
            },
        })
        self.kwargs['manifest'] = str(self._inputs / 'create-manifest.json')
        return name, assignment_id

    def _write_json(self, key, value):
        path = self._inputs / f'{key}.json'
        path.write_text(json.dumps(value), encoding='utf-8')
        self.kwargs[key] = str(path)

    def _arm_get(self, path, api_version, allow_missing=False):
        try:
            return send_raw_request(self.cli_ctx, 'GET', f'{path}?api-version={api_version}').json()
        except HTTPError as error:
            if allow_missing and error.response.status_code == 404:
                return None
            raise

    def _verify_assignment(self, name, assignment_id):
        properties = self._arm_get(assignment_id, POLICY_API)['properties']
        self.assertEqual(properties['metadata']['sovereignViewResourceId'].lower(), self._view_id(name).lower())
        self.assertEqual(properties['policyDefinitionId'].lower(), POLICY_ID.lower())
        self.assertEqual(properties['definitionVersion'], '1.1.*-preview')
        self.assertEqual(properties['enforcementMode'], 'DoNotEnforce')
        self.assertEqual(properties['parameters']['effect']['value'], 'Audit')
        self.assertEqual(properties['parameters']['listOfAllowedLocations']['value'], [LOCATION])

    def _view_id(self, name):
        return (f'/subscriptions/{self._subscription}/resourceGroups/{self._group}'
                f'/providers/Microsoft.Sovereign/sovereignViews/{name}')

    def _prepare_existing_assignment(self, name, assignment_id):
        self.assertIsNone(self._arm_get(assignment_id, POLICY_API, allow_missing=True))
        send_raw_request(self.cli_ctx, 'PUT', f'{assignment_id}?api-version={POLICY_API}', body=json.dumps({
            'properties': {
                'policyDefinitionId': POLICY_ID, 'definitionVersion': '1.1.*-preview',
                'displayName': f'{name} - DataResidency', 'enforcementMode': 'DoNotEnforce',
                'parameters': POLICY_PARAMETERS, 'metadata': {'sovereignViewResourceId': self._view_id(name)},
            },
        }))
        self._verify_assignment(name, assignment_id)

    def _verify_view(self, assignment_id):
        self.kwargs['assignment'] = assignment_id
        self.cmd(
            'az sovereign sovereign-view show --subscription {subscription} -g {rg} -n {name}',
            checks=[
                self.check('location', LOCATION), self.check('properties.provisioningState', 'Succeeded'),
                self.check('properties.dimensionSettings.dataResidency.parameters.allowedLocations', [LOCATION]),
                self.check('identity.type', 'SystemAssigned'),
                self.exists('identity.principalId'),
                self.check('properties.scope.subscriptions[0].id', '{subscription}'),
                self.check('properties.policyInitiatives[0].policyVersion', POLICY_VERSION),
                self.check('properties.policyInitiatives[0].policyAssignmentIds[0]', '{assignment}'),
            ])

    @AllowLargeResponse(size_kb=2048)
    def test_sovereign_recorded_lifecycle(self):
        self._create_group()
        name, assignment_id = self._prepare_view()
        self.cmd(
            CREATE_COMMAND + '--policy-initiatives "@{initiatives}" --create-policy-assignments --what-if',
            checks=[self.check('status', 'Preview'), self.check('assignments[0].status', 'Planned')])
        self.assertFalse(Path(self.kwargs['manifest']).exists())
        self.cmd(
            CREATE_COMMAND + '--policy-initiatives "@{initiatives}" --create-policy-assignments '
            '--manifest-file "{manifest}" --yes')
        self.assertEqual(json.loads(Path(self.kwargs['manifest']).read_text(encoding='utf-8'))['status'], 'Succeeded')
        self._verify_view(assignment_id)
        self._verify_assignment(name, assignment_id)
        with self.assertRaisesRegex(ValidationError, 'is not available'):
            self.cmd(CREATE_COMMAND + '--policy-initiatives "@{initiatives}" --create-policy-assignments --what-if')
        self._write_json('tags', {'recording': 'true'})
        self.cmd(
            'az sovereign sovereign-view update --subscription {subscription} -g {rg} -n {name} --tags "@{tags}"',
            checks=[self.check('tags.recording', 'true')])
        self._verify_view(assignment_id)

        direct_name, direct_assignment = self._prepare_view()
        self._prepare_existing_assignment(direct_name, direct_assignment)
        self._write_json('existing', [{
            'policy-initiative-id': POLICY_ID, 'dimension': 'DataResidency', 'policy-version': POLICY_VERSION,
            'policy-assignment-ids': [direct_assignment],
        }])
        self.cmd(CREATE_COMMAND + '--policy-initiatives "@{existing}"')
        self._verify_view(direct_assignment)
        self.cmd(
            'az sovereign sovereign-view list --subscription {subscription} -g {rg}',
            checks=[self.check('length(@)', 2), self.check('[].location', [LOCATION, LOCATION])])

    @AllowLargeResponse(size_kb=2048)
    def test_sovereign_recorded_no_wait(self):
        self._create_group()
        name, assignment_id = self._prepare_view()
        result = self.cmd(
            CREATE_COMMAND + '--policy-initiatives "@{initiatives}" --create-policy-assignments '
            '--manifest-file "{manifest}" --yes --no-wait')
        self.assertEqual(result.output, '')
        manifest = json.loads(Path(self.kwargs['manifest']).read_text(encoding='utf-8'))
        self.assertEqual(manifest['status'], 'ViewSubmitted')
        self.assertEqual(manifest['assignments'][0]['status'], 'Created')
        self._verify_assignment(name, assignment_id)
        self.cmd(
            'az sovereign sovereign-view wait --subscription {subscription} -g {rg} -n {name} '
            '--created --interval 5 --timeout 300')
        self._verify_view(assignment_id)

    @AllowLargeResponse(size_kb=2048)
    def test_sovereign_recorded_remediation(self):
        suffix = SQL_RECORDING_SUFFIX
        if self.in_recording:
            suffix = _remediation_fixture_suffix(os.environ.get('SOVEREIGN_CLI_REMEDIATION_DB_ID', ''),
                                                 self._subscription)
            self.name_replacer.register_name_pair(suffix, SQL_RECORDING_SUFFIX)
        database_id = (f'/subscriptions/{self._subscription}/resourceGroups/rg-sovrec-sql-{suffix}'
                       f'/providers/Microsoft.Sql/servers/sql-sovrec-{suffix}/databases/db-sovrec-{suffix}')
        database = self._arm_get(database_id, SQL_API)
        self.assertEqual(database['location'], SQL_SOURCE_LOCATION)
        self.assertEqual(database['properties']['status'], 'Online')
        self.assertEqual(database['tags']['purpose'], SQL_SOURCE_PURPOSE)
        self.assertEqual(database['tags']['recordingRun'], suffix)

        self._create_group()
        _, assignment_id = self._prepare_view()
        self.cmd(
            CREATE_COMMAND + '--policy-initiatives "@{initiatives}" --create-policy-assignments '
            '--manifest-file "{manifest}" --yes')
        self._verify_view(assignment_id)
        self._write_json('residency', {
            'configuration': {'target-region': LOCATION, 'target-resource-group-name': self._group},
            'resources': [{'id': database_id, 'configuration': {'source-region': SQL_SOURCE_LOCATION}}],
        })
        remediation = self.cmd(
            'az sovereign sovereign-view remediate --subscription {subscription} -g {rg} '
            '--sovereign-view-name {name} --dimension-type DataResidency --residency-request "@{residency}"'
        ).get_output_in_json()
        remediation_id = remediation['remediationId']
        self.assertTrue(uuid.UUID(remediation_id).int)
        self.kwargs['remediation_id'] = remediation_id
        result = self.cmd(
            'az sovereign sovereign-view remediation-result --subscription {subscription} -g {rg} '
            '--sovereign-view-name {name} --remediation-id {remediation_id}'
        ).get_output_in_json()
        self.assertEqual(result['remediationId'], remediation_id)
        self.assertEqual(result['dimensionType'], 'DataResidency')
        self.assertEqual(result['status'], 'Succeeded')
        self.assertEqual(len(result['results']), 1)
        bundle = result['results'][0]
        self.assertEqual(bundle['type'], 'ArmTemplateBundle')
        self.assertEqual([resource_id.lower() for resource_id in bundle['resourceIds']], [database_id.lower()])
        template = json.loads(bundle['result']['template'])
        nested_resources = template['resources'][0]['properties']['template']['resources']
        self.assertIn('Microsoft.Migrate/moveCollections', [resource['type'] for resource in nested_resources])
        collections = json.loads(bundle['result']['parameters'])['parameters']['collections']['value']
        self.assertEqual(len(collections), 1)
        collection = collections[0]
        self.assertEqual(collection['sourceRegion'], SQL_SOURCE_LOCATION)
        self.assertEqual(collection['targetRegion'], LOCATION)
        self.assertEqual(collection['moveCollectionLocation'], LOCATION)
        self.assertEqual(collection['resources'], [{'sourceId': database_id, 'targetResourceGroup': self._group}])

    def _cleanup_owned_resources(self):
        try:
            if self._group:
                group_id = f'/subscriptions/{self._subscription}/resourceGroups/{self._group}'
                group = self._arm_get(group_id, GROUP_API, allow_missing=True)
                if group is not None:
                    self.assertEqual(group.get('tags', {}).get('purpose'), 'SovereignCliRecording')
                    self.assertEqual(group.get('tags', {}).get('recordingTest'), self._testMethodName)
                    self.assertEqual(group['location'], LOCATION)
                    inventory = self.cmd(
                        'az resource list --subscription {subscription} -g {rg}').get_output_in_json()
                    allowed = {self._view_id(name).lower() for name in self._views}
                    self.assertTrue(all(item['id'].lower() in allowed for item in inventory),
                                    'Unexpected group resource; cleanup stopped.')
                    for item in inventory:
                        self.kwargs['delete_name'] = item['name']
                        self.cmd(
                            'az sovereign sovereign-view delete --subscription {subscription} '
                            '-g {rg} -n {delete_name} --yes')
                for name, assignment_id in self._views.items():
                    if self._arm_get(assignment_id, POLICY_API, allow_missing=True) is not None:
                        self._verify_assignment(name, assignment_id)
                        self.kwargs['orphan'] = assignment_id
                        self.cmd('az rest --subscription {subscription} --method delete '
                                 '--url "{orphan}?api-version=2024-04-01"')
                    self.assertIsNone(self._arm_get(assignment_id, POLICY_API, allow_missing=True))
                if group is not None:
                    self.assertEqual(self.cmd(
                        'az resource list --subscription {subscription} -g {rg}').get_output_in_json(), [])
                    self.cmd('az group delete --subscription {subscription} -n {rg} --yes')
                self.cmd('az group exists --subscription {subscription} -n {rg}', checks=[self.check('@', False)])
        except Exception:
            self.logger.error('Cleanup failed; recovery inputs/manifests retained in %s; group=%s, assignments=%s',
                              self._inputs, self._group, list(self._views.values()))
            raise
        else:
            shutil.rmtree(self._inputs)


class SovereignReadOnlyScenario(ScenarioTest):
    """Read-only report coverage; no resource preparer, update or cleanup."""

    def __init__(self, method_name):
        super().__init__(method_name)
        self.recording_processors.extend([
            SovereignIdentityScrubber(), SovereignReadOnlyNamesScrubber(), SovereignOperationScrubber(),
        ])
        self.vcr.filter_headers = [*self.vcr.filter_headers, 'cookie', 'x-ms-operation-identifier']
        self.vcr.match_on = ('method', 'scheme', 'host', 'port', 'path', 'query', 'body')

    def setUp(self):
        if os.environ.get('AZURE_TEST_SKIP_ASSERT', '').lower() == 'true':
            raise ValueError('Recording/playback assertions must not be disabled.')
        if self.in_recording:
            if not self.is_live or os.environ.get('SOVEREIGN_CLI_ALLOW_LIVE') != '1':
                self.skipTest('No implicit live fallback. Record with --live and SOVEREIGN_CLI_ALLOW_LIVE=1.')
            subscription, tenant = _live_target(os.environ)
            group, name = _readonly_fixture(os.environ.get('SOVEREIGN_CLI_READONLY_VIEW_ID', ''), subscription)
        else:
            subscription, tenant = MOCKED_SUBSCRIPTION_ID, MOCKED_TENANT_ID
            group, name = 'recorded-bake-rg', 'recorded-bake-view'
            self.vcr.record_mode = 'none'
        if self.cli_ctx.cloud.name != 'AzureCloud':
            raise ValueError('These read-only scenarios require the approved AzureCloud test context.')
        super().setUp()
        if self.in_recording:
            account = Profile(cli_ctx=self.cli_ctx).get_subscription(subscription)
            if account['tenantId'].lower() != tenant:
                raise ValueError('Read-only fixture tenant does not match the selected subscription.')
            for old, new in ((subscription, MOCKED_SUBSCRIPTION_ID), (tenant, MOCKED_TENANT_ID),
                             (group, 'recorded-bake-rg'), (name, 'recorded-bake-view'),
                             (name.rsplit('-', 1)[1], 'recorded-run'),
                             (account['name'], SCOPE_LABEL)):
                self.name_replacer.register_name_pair(old, new)
        self.kwargs.update(subscription=subscription, rg=group, name=name)
        view = self.cmd(
            'az sovereign sovereign-view show --subscription {subscription} -g {rg} -n {name}',
            checks=[
                self.check('location', LOCATION), self.check('tags.purpose', 'SovereignCliRecordingData'),
                self.check('properties.dimensionSettings.dataResidency.parameters.allowedLocations', [LOCATION]),
            ]
        ).get_output_in_json()
        self.initial_assignments = view['properties']['policyInitiatives']

    def test_sovereign_recorded_readonly_data(self):
        self.cmd(
            'az sovereign sovereign-view operational-status --subscription {subscription} '
            '-g {rg} --sovereign-view-name {name} --mode Summary',
            checks=[self.check('status', 'Healthy')])
        self.cmd(
            'az sovereign sovereign-view operational-status --subscription {subscription} '
            '-g {rg} --sovereign-view-name {name} --mode Detailed',
            checks=[self.check('status', 'Healthy')])
        summary = self.cmd(
            'az sovereign sovereign-view compliance-summary --subscription {subscription} '
            '-g {rg} --sovereign-view-name {name}').get_output_in_json()
        if summary['reportStatus']['state'] == 'Generating':
            self.assertIsNone(summary.get('overallSummary'))
        else:
            self.assertEqual(summary['reportStatus']['state'], 'UpToDate')
            self.assertGreater(summary['overallSummary']['totalResources'], 0)

        details = self.cmd(
            'az sovereign sovereign-view compliance-detail --subscription {subscription} '
            '-g {rg} --sovereign-view-name {name} --top 5 --skip 0').get_output_in_json()
        noncompliant = self.cmd(
            'az sovereign sovereign-view compliance-detail --subscription {subscription} '
            '-g {rg} --sovereign-view-name {name} --top 5 '
            '--compliance-dimensions "[{{dimension:DataResidency,states:[NonCompliant]}}]"').get_output_in_json()
        for page in (details, noncompliant):
            if page['reportStatus']['state'] == 'Generating':
                self.assertEqual(page['totalResources'], 0)
                self.assertFalse(page.get('resources'))
            else:
                self.assertEqual(page['reportStatus']['state'], 'UpToDate')
                self.assertGreater(len(page['resources']), 0)
                self.assertLessEqual(len(page['resources']), 5)

        filters = self.cmd(
            'az sovereign sovereign-view filter-value --subscription {subscription} '
            '-g {rg} --sovereign-view-name {name} --requested-filter Region').get_output_in_json()
        if filters['dataState'] == 'Processing':
            self.assertEqual(filters['totalCount'], 0)
            self.assertFalse(filters.get('values'))
        else:
            self.assertEqual(filters['dataState'], 'Processed')
            self.assertIn(LOCATION, [item['value'] for item in filters['values']])

        self.kwargs['resource'] = (
            noncompliant['resources'][0]['resourceId'] if noncompliant.get('resources') else
            '/subscriptions/{subscription}/resourceGroups/{rg}'.format_map(self.kwargs))
        try:
            reasoning = self.cmd(
                'az sovereign sovereign-view compliance-resource-detail --subscription {subscription} '
                '-g {rg} --sovereign-view-name {name} --resource-id "{resource}" --dimension DataResidency'
            ).get_output_in_json()
            self.assertFalse(reasoning.get('error'), 'Resource reasoning returned an error payload.')
        except HttpResponseError as error:
            self.assertIn('SovereignViewComplianceResourceDetailsNotFound', str(error))
            self.logger.warning('Recorded missing resource-reasoning details; happy-path fixture coverage is pending.')
        after = self.cmd(
            'az sovereign sovereign-view show --subscription {subscription} -g {rg} -n {name}',
            checks=[self.check('location', LOCATION), self.check('tags.purpose', 'SovereignCliRecordingData')]
        ).get_output_in_json()
        self.assertEqual(after['properties']['policyInitiatives'], self.initial_assignments)
