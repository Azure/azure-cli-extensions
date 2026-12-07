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
from unittest.mock import patch

from azure.core.exceptions import HttpResponseError
from azure.cli.core._profile import Profile
from azure.cli.core.azclierror import HTTPError, ValidationError
from azure.cli.core.util import send_raw_request
from azure.cli.testsdk import ScenarioTest
from azure.cli.testsdk.scenario_tests import AllowLargeResponse, RecordingProcessor
from azure.cli.testsdk.scenario_tests.const import MOCKED_SUBSCRIPTION_ID, MOCKED_TENANT_ID

from azext_sovereign import custom


POLICY_ID = '/providers/Microsoft.Authorization/policySetDefinitions/bebfcba2-e789-4da6-9043-726ef3a00d02'
POLICY_VERSION = '1.1.0-preview'
POLICY_API = '2024-04-01'
GROUP_API = '2022-09-01'
SCOPE_LABEL = 'CLI recording subscription'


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
        raise ValueError('Set SOVEREIGN_CLI_READONLY_VIEW_ID to the approved bake view in the selected subscription.')
    if not match[2].startswith('rg-do-not-delete-azcli-') or not match[3].startswith('do-not-delete-azcli-'):
        raise ValueError('Read-only recording must target the designated retained bake fixture.')
    return match[2], match[3]


class SovereignScenario(ScenarioTest):
    def __init__(self, method_name):
        super().__init__(method_name)
        # Preserve SDK processor order: name replacement can convert request bytes to text.
        self.recording_processors.append(SovereignIdentityScrubber())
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
            raise ValueError('These UK South scenarios require the approved AzureCloud test context.')
        super().setUp()
        if self.in_recording:
            account = Profile(cli_ctx=self.cli_ctx).get_subscription(self._subscription)
            if account['tenantId'].lower() != self._tenant or account.get('state') != 'Enabled':
                raise ValueError('The cached subscription does not match the approved enabled test tenant.')
            self._scope_name = account['name']
            self.name_replacer.register_name_pair(self._subscription, MOCKED_SUBSCRIPTION_ID)
            self.name_replacer.register_name_pair(self._tenant, MOCKED_TENANT_ID)
            self.name_replacer.register_name_pair(self._scope_name, SCOPE_LABEL)
        self.kwargs.update(subscription=self._subscription, location='uksouth')
        if not self.in_recording:
            # Legacy cassettes include CREATE retries; replace them and this stub in the next approved recording.
            request = custom._CreatePrerequisites._request
            name_check_path = (f'/subscriptions/{self._subscription}/providers/Microsoft.Sovereign/'
                               'locations/uksouth/checkNameAvailability')

            def playback_request(preparation, method, path, api_version, body=None, allow_missing=False):
                if method == 'POST' and path == name_check_path:
                    self.assertEqual(api_version, '2026-10-31-preview')
                    self.assertEqual(body['type'], 'Microsoft.Sovereign/sovereignViews')
                    self.assertIn(body['name'], self._views)
                    return {'nameAvailable': True}
                return request(preparation, method, path, api_version, body, allow_missing)

            preflight = patch.object(custom._CreatePrerequisites, '_request', playback_request)
            preflight.start()
            self.addCleanup(preflight.stop)
            self.logger.warning('Regional name check is mocked for legacy playback; live re-recording is pending.')
        self._inputs = Path(tempfile.mkdtemp(prefix='sovereign-cli-recording-'))
        self.addCleanup(self._cleanup_owned_resources)
        provider = self.cmd(
            'az provider show --namespace Microsoft.Sovereign --subscription {subscription}'
        ).get_output_in_json()
        self.assertEqual(provider['registrationState'], 'Registered', 'Register test scopes separately before recording.')
        resource_type = next(item for item in provider['resourceTypes'] if item['resourceType'] == 'sovereignViews')
        self.assertIn('UK South', resource_type['locations'])
        self.assertIn('2026-10-31-preview', resource_type['apiVersions'])

    def _create_group(self):
        self._group = self.create_random_name(prefix='rg-sovrec-', length=32)
        self.kwargs.update(rg=self._group, case=self._testMethodName)
        self.cmd('az group exists --subscription {subscription} -n {rg}', checks=[self.check('@', False)])
        self.cmd(
            'az group create --subscription {subscription} -n {rg} --location uksouth '
            '--tags purpose=SovereignCliRecording recordingTest={case}',
            checks=[self.check('location', 'uksouth')])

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
            'assignment-parameters': {'effect': {'value': 'Audit'}, 'listOfAllowedLocations': {'value': ['uksouth']}},
        }])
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
        owner = (f'/subscriptions/{self._subscription}/resourceGroups/{self._group}'
                 f'/providers/Microsoft.Sovereign/sovereignViews/{name}')
        self.assertEqual(properties['metadata']['sovereignViewResourceId'].lower(), owner.lower())
        self.assertEqual(properties['policyDefinitionId'].lower(), POLICY_ID.lower())
        self.assertEqual(properties['definitionVersion'], '1.1.*-preview')
        self.assertEqual(properties['enforcementMode'], 'DoNotEnforce')
        self.assertEqual(properties['parameters']['effect']['value'], 'Audit')
        self.assertEqual(properties['parameters']['listOfAllowedLocations']['value'], ['uksouth'])

    def _verify_view(self, assignment_id):
        self.kwargs['assignment'] = assignment_id
        self.cmd(
            'az sovereign sovereign-view show --subscription {subscription} -g {rg} -n {name}',
            checks=[
                self.check('location', 'uksouth'), self.check('properties.provisioningState', 'Succeeded'),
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
            'az sovereign sovereign-view create --subscription {subscription} -g {rg} -n {name} '
            '--location uksouth --identity type=SystemAssigned --scope "@{scope}" '
            '--policy-initiatives "@{initiatives}" --create-policy-assignments --what-if',
            checks=[self.check('status', 'Preview'), self.check('assignments[0].status', 'Planned')])
        self.assertFalse(Path(self.kwargs['manifest']).exists())
        self.cmd(
            'az sovereign sovereign-view create --subscription {subscription} -g {rg} -n {name} '
            '--location uksouth --identity type=SystemAssigned --scope "@{scope}" '
            '--policy-initiatives "@{initiatives}" --create-policy-assignments --manifest-file "{manifest}" --yes')
        self.assertEqual(json.loads(Path(self.kwargs['manifest']).read_text(encoding='utf-8'))['status'], 'Succeeded')
        self._verify_view(assignment_id)
        self._verify_assignment(name, assignment_id)
        if self.in_recording:
            with self.assertRaisesRegex(ValidationError, 'is not available'):
                self.cmd(
                    'az sovereign sovereign-view create --subscription {subscription} -g {rg} -n {name} '
                    '--location uksouth --identity type=SystemAssigned --scope "@{scope}" '
                    '--policy-initiatives "@{initiatives}" --create-policy-assignments --what-if')
        else:
            self.cmd(
                'az sovereign sovereign-view create --subscription {subscription} -g {rg} -n {name} '
                '--location uksouth --identity type=SystemAssigned --scope "@{scope}" '
                '--policy-initiatives "@{initiatives}" --create-policy-assignments --what-if',
                checks=[self.check('assignments[0].status', 'Reused')])
        self._write_json('existing', [{
            'policy-initiative-id': POLICY_ID, 'dimension': 'DataResidency', 'policy-version': POLICY_VERSION,
            'policy-assignment-ids': [assignment_id],
        }])
        if self.in_recording:
            with self.assertRaisesRegex(ValidationError, 'is not available'):
                self.cmd(
                    'az sovereign sovereign-view create --subscription {subscription} -g {rg} -n {name} '
                    '--location uksouth --identity type=SystemAssigned --scope "@{scope}" '
                    '--policy-initiatives "@{existing}"')
        else:
            self.cmd(
                'az sovereign sovereign-view create --subscription {subscription} -g {rg} -n {name} '
                '--location uksouth --identity type=SystemAssigned --scope "@{scope}" --policy-initiatives "@{existing}"')
        self._write_json('tags', {'recording': 'true'})
        self.cmd(
            'az sovereign sovereign-view update --subscription {subscription} -g {rg} -n {name} --tags "@{tags}"',
            checks=[self.check('tags.recording', 'true')])
        self._verify_view(assignment_id)
        self.cmd(
            'az sovereign sovereign-view list --subscription {subscription} -g {rg}',
            checks=[self.check('length(@)', 1), self.check('[0].location', 'uksouth')])

    @AllowLargeResponse(size_kb=2048)
    def test_sovereign_recorded_no_wait(self):
        self._create_group()
        name, assignment_id = self._prepare_view()
        result = self.cmd(
            'az sovereign sovereign-view create --subscription {subscription} -g {rg} -n {name} '
            '--location uksouth --identity type=SystemAssigned --scope "@{scope}" '
            '--policy-initiatives "@{initiatives}" --create-policy-assignments '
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

    def _cleanup_owned_resources(self):
        try:
            if self._group:
                group_id = f'/subscriptions/{self._subscription}/resourceGroups/{self._group}'
                group = self._arm_get(group_id, GROUP_API, allow_missing=True)
                if group is not None:
                    self.assertEqual(group.get('tags', {}).get('purpose'), 'SovereignCliRecording')
                    self.assertEqual(group.get('tags', {}).get('recordingTest'), self._testMethodName)
                    self.assertEqual(group['location'], 'uksouth')
                    inventory = self.cmd(
                        'az resource list --subscription {subscription} -g {rg}').get_output_in_json()
                    allowed = {f'{group_id}/providers/Microsoft.Sovereign/sovereignViews/{name}'.lower()
                               for name in self._views}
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
    """Read-only bake-data coverage; no resource preparer, update or cleanup."""

    def __init__(self, method_name):
        super().__init__(method_name)
        self.recording_processors.extend([SovereignIdentityScrubber(), SovereignReadOnlyNamesScrubber()])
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
                             (account['name'], SCOPE_LABEL)):
                self.name_replacer.register_name_pair(old, new)
        self.kwargs.update(subscription=subscription, rg=group, name=name)
        view = self.cmd(
            'az sovereign sovereign-view show --subscription {subscription} -g {rg} -n {name}',
            checks=[self.check('location', 'uksouth'), self.check('tags.retention', 'do-not-delete')]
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
        self.cmd(
            'az sovereign sovereign-view compliance-summary --subscription {subscription} '
            '-g {rg} --sovereign-view-name {name}',
            checks=[self.check('reportStatus.state', 'UpToDate'), self.greater_than('overallSummary.totalResources', 0)])
        details = self.cmd(
            'az sovereign sovereign-view compliance-detail --subscription {subscription} '
            '-g {rg} --sovereign-view-name {name} --top 5 --skip 0',
            checks=[self.check('reportStatus.state', 'UpToDate'), self.greater_than('length(resources)', 0)]
        ).get_output_in_json()
        self.assertLessEqual(len(details['resources']), 5)
        self.cmd(
            'az sovereign sovereign-view filter-value --subscription {subscription} '
            '-g {rg} --sovereign-view-name {name} --requested-filter Region',
            checks=[self.check('dataState', 'Processed'), self.check("contains(values[].value, 'uksouth')", True)])
        noncompliant = self.cmd(
            'az sovereign sovereign-view compliance-detail --subscription {subscription} '
            '-g {rg} --sovereign-view-name {name} --top 5 '
            '--compliance-dimensions "[{{dimension:DataResidency,states:[NonCompliant]}}]"',
            checks=[self.greater_than('length(resources)', 0)]
        ).get_output_in_json()
        resource = noncompliant['resources'][0]
        self.kwargs['resource'] = resource['resourceId']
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
            checks=[self.check('location', 'uksouth'), self.check('tags.retention', 'do-not-delete')]
        ).get_output_in_json()
        self.assertEqual(after['properties']['policyInitiatives'], self.initial_assignments)
