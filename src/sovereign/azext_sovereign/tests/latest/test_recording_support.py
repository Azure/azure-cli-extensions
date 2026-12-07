# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import json
from unittest import SkipTest
from unittest.mock import Mock
from types import SimpleNamespace

import pytest
from vcr.request import Request

from azure.cli.testsdk import ScenarioTest
from azure.cli.testsdk.scenario_tests.const import MOCKED_SUBSCRIPTION_ID

from . import test_sovereign as recordings


SUBSCRIPTION = '11111111-1111-4111-8111-111111111111'
TENANT = '22222222-2222-4222-8222-222222222222'


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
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
        'resourceTypes': [{'resourceType': 'sovereignViews', 'locations': ['UK South'],
                          'apiVersions': ['2026-10-31-preview']}],
    }
    case.setUp()
    try:
        assert case.vcr.record_mode == 'none'
        assert case._subscription == MOCKED_SUBSCRIPTION_ID
    finally:
        case.doCleanups()
    forbid_network.assert_not_called()


def test_legacy_playback_stubs_only_the_regional_name_check(monkeypatch, forbid_network):
    monkeypatch.delenv('AZURE_TEST_SKIP_ASSERT', raising=False)
    monkeypatch.setattr(ScenarioTest, 'setUp', Mock())
    request = Mock(return_value={'unchanged': True})
    monkeypatch.setattr(recordings.custom._CreatePrerequisites, '_request', request)
    case = recordings.SovereignScenario('test_sovereign_recorded_lifecycle')
    case.in_recording = False
    case.cli_ctx.cloud = SimpleNamespace(name='AzureCloud')
    case.cmd = Mock()
    case.cmd.return_value.get_output_in_json.return_value = {
        'registrationState': 'Registered',
        'resourceTypes': [{'resourceType': 'sovereignViews', 'locations': ['UK South'],
                          'apiVersions': ['2026-10-31-preview']}],
    }
    case.setUp()
    try:
        case._views['test-view'] = 'test-assignment'
        preflight = recordings.custom._CreatePrerequisites._request
        path = (f'/subscriptions/{MOCKED_SUBSCRIPTION_ID}/providers/Microsoft.Sovereign/'
                'locations/uksouth/checkNameAvailability')
        assert preflight(None, 'POST', path, '2026-10-31-preview', {
            'name': 'test-view', 'type': 'Microsoft.Sovereign/sovereignViews'}) == {'nameAvailable': True}
        request.assert_not_called()
        assert preflight(None, 'GET', '/another-resource', 'test-version') == {'unchanged': True}
        request.assert_called_once_with(None, 'GET', '/another-resource', 'test-version', None, False)
    finally:
        case.doCleanups()
    forbid_network.assert_not_called()


def test_live_recording_does_not_stub_name_availability(monkeypatch, forbid_network):
    monkeypatch.delenv('AZURE_TEST_SKIP_ASSERT', raising=False)
    monkeypatch.setenv('SOVEREIGN_CLI_ALLOW_LIVE', '1')
    monkeypatch.setenv('SOVEREIGN_CLI_TEST_SUBSCRIPTION_ID', SUBSCRIPTION)
    monkeypatch.setenv('SOVEREIGN_CLI_TEST_TENANT_ID', TENANT)
    monkeypatch.setattr(ScenarioTest, 'setUp', Mock())
    profile = Mock()
    profile.return_value.get_subscription.return_value = {
        'tenantId': TENANT, 'state': 'Enabled', 'name': 'Approved recording subscription'}
    monkeypatch.setattr(recordings, 'Profile', profile)
    request = recordings.custom._CreatePrerequisites._request
    case = recordings.SovereignScenario('test_sovereign_recorded_lifecycle')
    case.in_recording = True
    case.is_live = True
    case.cli_ctx.cloud = SimpleNamespace(name='AzureCloud')
    case.cmd = Mock()
    case.cmd.return_value.get_output_in_json.return_value = {
        'registrationState': 'Registered',
        'resourceTypes': [{'resourceType': 'sovereignViews', 'locations': ['UK South'],
                          'apiVersions': ['2026-10-31-preview']}],
    }
    case.setUp()
    try:
        assert recordings.custom._CreatePrerequisites._request is request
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
    '/subscriptions/33333333-3333-4333-8333-333333333333/resourceGroups/rg-do-not-delete-azcli-test/'
    'providers/Microsoft.Sovereign/sovereignViews/do-not-delete-azcli-test',
    '/not-a-view',
])
def test_readonly_fixture_must_be_designated_and_in_the_approved_subscription(fixture):
    with pytest.raises(ValueError):
        recordings._readonly_fixture(fixture, SUBSCRIPTION)
