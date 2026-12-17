# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import json
from pathlib import Path
from unittest import SkipTest
from unittest.mock import Mock
from types import SimpleNamespace

import pytest
from vcr.request import Request
import yaml

from azure.cli.testsdk import ScenarioTest
from azure.cli.testsdk.scenario_tests.const import MOCKED_SUBSCRIPTION_ID

from . import test_sovereign as recordings


SUBSCRIPTION = '11111111-1111-4111-8111-111111111111'
TENANT = '22222222-2222-4222-8222-222222222222'


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
    monkeypatch.setattr('azure.cli.core.util.handle_version_update', lambda: None)
    transport = Mock(side_effect=AssertionError('Recording-preparation tests must not call Azure.'))
    monkeypatch.setattr('requests.sessions.Session.send', transport)
    return transport


@pytest.mark.parametrize('key,value', [
    ('SOVEREIGN_CLI_TEST_SUBSCRIPTION_ID', 'not-a-guid'),
    ('SOVEREIGN_CLI_TEST_TENANT_ID', '00000000-0000-0000-0000-000000000000'),
    ('AZURE_CLI_TEST_DEV_RESOURCE_GROUP_NAME', 'shared-rg'),
    ('AZURE_TEST_SKIP_ASSERT', 'True'),
])
def test_invalid_recording_target_is_rejected(key, value):
    environment = {'SOVEREIGN_CLI_TEST_SUBSCRIPTION_ID': SUBSCRIPTION, 'SOVEREIGN_CLI_TEST_TENANT_ID': TENANT}
    environment[key] = value
    with pytest.raises(ValueError):
        recordings._live_target(environment)


@pytest.mark.parametrize('forced_live,opt_in', [(False, '1'), (True, ''), (False, '')])
def test_missing_cassette_cannot_start_live_implicitly(monkeypatch, forbid_network, forced_live, opt_in):
    monkeypatch.setenv('SOVEREIGN_CLI_ALLOW_LIVE', opt_in)
    setup = Mock()
    monkeypatch.setattr(ScenarioTest, 'setUp', setup)
    case = recordings.SovereignScenario('test_sovereign_recorded_lifecycle')
    case.in_recording = True
    case.is_live = forced_live

    with pytest.raises(SkipTest, match='No implicit live fallback'):
        case.setUp()

    setup.assert_not_called()
    forbid_network.assert_not_called()


def test_playback_forbids_network_fallback_without_live_configuration(monkeypatch, forbid_network):
    monkeypatch.delenv('AZURE_TEST_SKIP_ASSERT', raising=False)
    monkeypatch.setattr(ScenarioTest, 'setUp', Mock())
    case = recordings.SovereignScenario('test_sovereign_recorded_lifecycle')
    case.in_recording = False
    case.cli_ctx.cloud = SimpleNamespace(name='AzureCloud')
    case.cmd = Mock()
    case.cmd.return_value.get_output_in_json.return_value = {
        'registrationState': 'Registered',
        'resourceTypes': [{'resourceType': 'sovereignViews', 'locations': ['Korea Central'],
                          'apiVersions': ['2026-10-31-preview']}],
    }
    case.setUp()
    try:
        assert case.vcr.record_mode == 'none'
        assert case._subscription == MOCKED_SUBSCRIPTION_ID
    finally:
        case.doCleanups()
    forbid_network.assert_not_called()


def test_sdk_recording_scrubs_hash_ids_and_replays_matching_payloads(tmp_path, forbid_network):
    case = recordings.SovereignScenario('test_sovereign_recorded_lifecycle')
    case.in_recording = True
    group, view = 'rg-sovrec-realabc', 'sv-sovrec-realabc'
    replay_group, replay_view = 'rg-sovrec-000001', 'sv-sovrec-000002'
    actual_id = recordings._assignment_id(SUBSCRIPTION, group, view)
    replay_id = recordings._assignment_id(MOCKED_SUBSCRIPTION_ID, replay_group, replay_view)
    for old, new in ((SUBSCRIPTION, MOCKED_SUBSCRIPTION_ID), (group, replay_group), (view, replay_view),
                     (actual_id.rsplit('/', 1)[1], replay_id.rsplit('/', 1)[1])):
        case.name_replacer.register_name_pair(old, new)
    body = {
        'properties': {
            'scope': {'subscriptions': [{'id': SUBSCRIPTION}]},
            'policyAssignmentIds': [actual_id], 'policyDefinitionId': recordings.POLICY_ID,
        },
    }
    response = {
        'status': {'code': 200, 'message': 'OK'},
        'headers': {
            'content-type': ['application/json'], 'set-cookie': ['private-cookie'],
            'x-ms-operation-identifier': [f'tenantId={TENANT},objectId={TENANT}/uksouth/private-operation'],
        },
        'body': {'string': json.dumps({
            **body, 'identity': {'principalId': TENANT, 'tenantId': TENANT},
            'systemData': {'createdBy': 'person@example.invalid'},
        })},
    }
    cassette_path = tmp_path / 'synthetic-sdk-unit.yaml'
    request = Request('PUT', f'https://management.azure.com{actual_id}', json.dumps(body).encode(),
                      {'Content-Type': 'application/json', 'Authorization': 'Bearer do-not-record',
                       'Cookie': 'session=private-request-cookie'})
    with case.vcr.use_cassette(str(cassette_path), record_mode='all') as cassette:
        cassette.append(request, response)
    saved = cassette_path.read_text(encoding='utf-8')
    for private_value in (SUBSCRIPTION, TENANT, 'person@example.invalid', 'private-cookie', 'do-not-record',
                          'private-request-cookie', actual_id.rsplit('/', 1)[1]):
        assert private_value not in saved
    assert recordings.POLICY_ID in saved

    playback = recordings.SovereignScenario('test_sovereign_recorded_lifecycle')
    playback.in_recording = False
    expected_body = json.loads(json.dumps(body).replace(SUBSCRIPTION, MOCKED_SUBSCRIPTION_ID)
                               .replace(actual_id.rsplit('/', 1)[1], replay_id.rsplit('/', 1)[1]))
    replay_request = Request('PUT', f'https://management.azure.com{replay_id}', json.dumps(expected_body).encode(),
                             {'Content-Type': 'application/json'})
    with playback.vcr.use_cassette(str(cassette_path), record_mode='none') as cassette:
        assert cassette.can_play_response_for(replay_request)
        replayed = cassette.play_response(replay_request)
        payload = json.loads(replayed['body']['string'])
        assert payload['properties']['policyAssignmentIds'] == [replay_id]
        assert payload['identity']['principalId'] == MOCKED_SUBSCRIPTION_ID
        changed = Request('PUT', replay_request.uri, b'{"properties": {"different": true}}',
                          {'Content-Type': 'application/json'})
        assert not cassette.can_play_response_for(changed)
    forbid_network.assert_not_called()


def test_readonly_names_scrubber_preserves_types_and_maps_request_response_ids():
    scrubber = recordings.SovereignReadOnlyNamesScrubber()
    resource_id = (f'/subscriptions/{MOCKED_SUBSCRIPTION_ID}/resourceGroups/private-person-rg'
                   '/providers/Microsoft.Sovereign/sovereignViews/private-view-name')
    response = {'headers': {}, 'body': {'string': json.dumps({
        'resourceId': resource_id, 'message': f"No details for '{resource_id}'.",
        'resourceGroupName': 'private-person-rg',
    })}}
    scrubbed = scrubber.process_response(response)
    data = json.loads(scrubbed['body']['string'])
    assert 'private-person-rg' not in scrubbed['body']['string']
    assert 'private-view-name' not in scrubbed['body']['string']
    assert '/providers/Microsoft.Sovereign/sovereignViews/' in data['resourceId']
    request = Request('POST', 'https://management.azure.com/queries',
                      json.dumps({'resourceId': resource_id}).encode(), {'Content-Type': 'application/json'})
    mapped = scrubber.process_request(request)
    assert json.loads(mapped.body)['resourceId'] == data['resourceId']
    retained_alias = (f'/subscriptions/{MOCKED_SUBSCRIPTION_ID}/resourceGroups/recorded-bake-rg'
                      '/providers/Microsoft.Sovereign/sovereignViews/recorded-bake-view')
    assert scrubber._replace(retained_alias) == retained_alias


@pytest.mark.parametrize('fixture', [
    f'/subscriptions/{SUBSCRIPTION}/resourceGroups/ordinary-rg/providers/Microsoft.Sovereign/sovereignViews/ordinary-view',
    '/subscriptions/33333333-3333-4333-8333-333333333333/resourceGroups/rg-sovrec-readonly-abcdef012345/'
    'providers/Microsoft.Sovereign/sovereignViews/sv-sovrec-readonly-abcdef012345',
    f'/subscriptions/{SUBSCRIPTION}/resourceGroups/rg-sovrec-readonly-abcdef012345/'
    'providers/Microsoft.Sovereign/sovereignViews/sv-sovrec-readonly-012345abcdef',
    '/not-a-view',
])
def test_readonly_fixture_must_be_designated_and_in_the_approved_subscription(fixture):
    with pytest.raises(ValueError):
        recordings._readonly_fixture(fixture, SUBSCRIPTION)


@pytest.mark.parametrize('placeholder,replacement', [
    (SUBSCRIPTION, '33333333-3333-4333-8333-333333333333'),
    ('rg-sovrec-sql-', 'shared-rg-'),
    ('Microsoft.Sql', 'MicrosoftXSql'),
    ('db-sovrec-abcdef012345', 'db-sovrec-012345abcdef'),
])
def test_remediation_fixture_rejects_ids_outside_approved_scope(placeholder, replacement):
    resource_id = (f'/subscriptions/{SUBSCRIPTION}/resourceGroups/rg-sovrec-sql-abcdef012345'
                   '/providers/Microsoft.Sql/servers/sql-sovrec-abcdef012345/databases/db-sovrec-abcdef012345')
    assert recordings._remediation_fixture_suffix(resource_id, SUBSCRIPTION) == 'abcdef012345'
    with pytest.raises(ValueError, match='dedicated SQL recording fixture'):
        recordings._remediation_fixture_suffix(resource_id.replace(placeholder, replacement), SUBSCRIPTION)


@pytest.mark.parametrize('route,token', [
    ('operationStatuses', '44444444-4444-4444-8444-444444444444*private-signature'),
    ('operationStatuses', '44444444-4444-4444-8444-444444444444%2Aprivate-signature'),
    ('operationResults', 'opaque-private-result'),
])
def test_operation_scrubber_preserves_poll_result_link_without_signed_values(route, token):
    scrubber = recordings.SovereignOperationScrubber()
    remediation_id = '33333333-3333-4333-8333-333333333333'
    query = 'api-version=2026-10-31-preview&t=private-time&C=private-cert&s=private-signing&h=private-hash&sig=private-sig'
    uri = f'https://management.azure.com/locations/koreacentral/{route}/{token}?{query}'
    headers = ('location', 'Azure-AsyncOperation', 'Operation-Location')
    recorded = scrubber.process_response({
        'headers': {header: [uri] for header in headers},
        'body': {'string': json.dumps({'remediationId': remediation_id, 'name': token, 'poll': uri})},
    })
    poll = scrubber.process_request(Request('GET', uri, None, {}))
    result = scrubber.process_request(Request(
        'POST', 'https://management.azure.com/remediationResult', json.dumps({'remediationId': remediation_id}), {}))
    payload = json.loads(recorded['body']['string'])
    assert all(recorded['headers'][header] == [poll.uri] for header in headers)
    assert payload['poll'] == poll.uri
    assert payload['name'] == poll.uri.split('?', 1)[0].rsplit('/', 1)[1]
    assert json.loads(result.body)['remediationId'] == payload['remediationId']
    assert poll.uri.endswith(
        '?api-version=2026-10-31-preview&t=REDACTED&C=REDACTED&s=REDACTED&h=REDACTED&sig=REDACTED')
    replay_scrubber = recordings.SovereignOperationScrubber()
    assert replay_scrubber.process_request(poll).uri == poll.uri
    assert replay_scrubber.process_response(recorded) == recorded
    assert scrubber.process_request(Request('GET', uri.replace(token, 'distinct-poll'), None, {})).uri != poll.uri
    assert 'private-' not in json.dumps(recorded)
    assert remediation_id.encode() not in result.body


@pytest.mark.parametrize('scenario', ['lifecycle', 'no_wait', 'readonly_data', 'remediation'])
def test_recordings_do_not_retain_arm_polling_credentials(scenario):
    path = Path(__file__).with_name('recordings') / f'test_sovereign_recorded_{scenario}.yaml'
    scrubber = recordings.SovereignOperationScrubber()
    for interaction in yaml.safe_load(path.read_text(encoding='utf-8'))['interactions']:
        request, response = interaction['request'], interaction['response']
        cells = [request['uri'], request.get('body'), response['body']['string']]
        cells.extend(value for message in (request, response)
                     for values in message['headers'].values() for value in values)
        for cell in cells:
            if cell:
                sanitized = scrubber._replace(cell)
                if sanitized != cell:
                    pytest.fail(f'{path.name} contains an unsanitized operation value.', pytrace=False)
