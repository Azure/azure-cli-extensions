# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import copy
import io
import json
import shlex
from pathlib import Path
from unittest.mock import Mock

import pytest

from azure.cli.core import AzCli, get_default_cli
from azure.cli.core.aaz import AAZCommand
from azure.cli.core.aaz._command_ctx import AAZCommandCtx
from azure.cli.core.azclierror import ArgumentUsageError, HTTPError, InvalidArgumentValueError, ValidationError
from azure.cli.core.extension import DevExtension

from azext_sovereign import SovereignCommandsLoader
from azext_sovereign import custom


SUBSCRIPTION = '11111111-1111-4111-8111-111111111111'
OTHER_SUBSCRIPTION = '22222222-2222-4222-8222-222222222222'
POLICY = '/providers/Microsoft.Authorization/policySetDefinitions/bebfcba2-e789-4da6-9043-726ef3a00d02'
ASSIGNMENT = f'/subscriptions/{SUBSCRIPTION}/providers/Microsoft.Authorization/policyAssignments/existing'
GROUP = '/providers/Microsoft.Management/managementGroups/test-mg'


@pytest.fixture(autouse=True)
def forbid_unmocked_arm(monkeypatch):
    transport = Mock(side_effect=AssertionError('An unmocked ARM request is forbidden in these offline tests.'))
    monkeypatch.setattr(custom, 'send_raw_request', transport)
    client = Mock()
    client.send_request.side_effect = AssertionError('The generated ARM transport must be mocked.')
    monkeypatch.setattr(AAZCommandCtx, 'get_http_client', lambda *_: client)
    return transport


@pytest.fixture
def arguments():
    return {
        'subscription': SUBSCRIPTION,
        'resource_group': 'test-rg',
        'sovereign_view_name': 'test-view',
        'location': 'swedencentral',
        'scope': {'subscriptions': [{'id': SUBSCRIPTION}]},
        'policy_initiatives': [{
            'dimension': 'DataResidency',
            'policy_initiative_id': POLICY,
            'policy_version': '1.0.0-preview',
            'policy_assignment_ids': [ASSIGNMENT],
        }],
    }


@pytest.fixture
def arm(monkeypatch):
    stored = {ASSIGNMENT: {'properties': {'policyDefinitionId': POLICY}}}
    calls = []

    def request(self, method, path, api_version, body=None, allow_missing=False):
        calls.append((method, path, body))
        if method == 'POST' and path.endswith('/checkNameAvailability'):
            assert api_version == '2026-10-31-preview'
            return {'nameAvailable': True}
        if path.startswith('/subscriptions/') and path.count('/') == 2:
            return {'displayName': 'Test subscription'}
        if path.lower() == GROUP.lower():
            return {'name': 'test-mg', 'properties': {'displayName': 'Test management group'}}
        if path.endswith('/providers/Microsoft.Sovereign/register'):
            return {}
        if path.endswith('/providers/Microsoft.Sovereign'):
            return {'registrationState': 'Registered'}
        if '/policySetDefinitions/' in path:
            return {'properties': {
                'version': '1.0.0-preview',
                'parameters': {
                    'effect': {'type': 'String', 'defaultValue': 'Audit'},
                    'listOfAllowedLocations': {'type': 'Array'},
                },
            }}
        if '/policyAssignments/' in path:
            if method == 'PUT':
                stored[path] = copy.deepcopy(body)
            if path in stored:
                return stored[path]
            if allow_missing:
                return None
        raise AssertionError(f'Unexpected ARM request: {method} {path}')

    monkeypatch.setattr(custom._CreatePrerequisites, '_request', request)
    return calls, stored


def make_prerequisites(arguments):
    command = custom.SovereignViewCreate(cli_ctx=get_default_cli())
    AAZCommand._handler(command, arguments)
    return command, custom._CreatePrerequisites(command)


def with_new_assignments(arguments, manifest=None):
    result = copy.deepcopy(arguments)
    result['create_policy_assignments'] = True
    result['yes'] = True
    if manifest:
        result['manifest_file'] = str(manifest)
    initiative = result['policy_initiatives'][0]
    initiative.pop('policy_assignment_ids')
    initiative['assignment_parameters'] = {'listOfAllowedLocations': {'value': ['swedencentral']}}
    return result


def assert_read_only(calls):
    assert all(method == 'GET' or (method == 'POST' and path.endswith('/checkNameAvailability'))
               for method, path, _ in calls)


class Polling:
    def __init__(self):
        self.run = Mock()

    @staticmethod
    def resource():
        return {}


@pytest.fixture
def generated_put(monkeypatch):
    submissions = []
    polling = Polling()

    def submit(operation):
        content = operation.content
        submissions.append(json.loads(content) if isinstance(content, str) else content)
        operation.ctx.set_var(
            'instance',
            {'id': '/view-id', 'location': 'swedencentral', 'properties': {
                'scope': {}, 'policyInitiatives': [], 'provisioningState': 'Succeeded',
            }},
            schema_builder=operation._build_schema_on_200_201)
        return polling

    monkeypatch.setattr(custom.SovereignViewCreate.SovereignViewOperationsCreate, '__call__', submit)
    return submissions, polling


@pytest.fixture
def generated_delete(monkeypatch):
    from azext_sovereign.aaz.latest.sovereign.sovereign_view._delete import Delete

    polling = Polling()
    submit = Mock(return_value=polling)
    monkeypatch.setattr(Delete.SovereignViewOperationsDelete, '__call__', submit)
    return submit, polling


@pytest.fixture
def cli(monkeypatch, tmp_path):
    extension = DevExtension('sovereign', str(Path(custom.__file__).resolve().parents[1]))
    extension._metadata = {
        'name': 'sovereign', 'version': '1.0.0b1', 'azext.isPreview': True, 'azext.minCliCoreVersion': '2.75.0',
    }
    monkeypatch.setattr('azure.cli.core.extension.get_extensions', lambda **_: [extension])
    monkeypatch.setattr('azure.cli.core.commands.client_factory.get_subscription_id', lambda **_: SUBSCRIPTION)
    monkeypatch.setattr(custom.Profile, 'get_subscription', lambda *_args, **_kwargs: {
        'id': SUBSCRIPTION, 'name': 'Offline test subscription', 'tenantId': OTHER_SUBSCRIPTION,
        'environmentName': 'AzureCloud', 'state': 'Enabled', 'isDefault': True,
        'user': {'name': 'offline@example.invalid', 'type': 'user'},
    })
    base = get_default_cli()
    return AzCli(
        cli_name='az', config_dir=str(tmp_path / 'cli-config'), config_env_var_prefix='AZURE',
        commands_loader_cls=base.commands_loader_cls, invocation_cls=base.invocation_cls,
        parser_cls=base.parser_cls, help_cls=base.help_cls, output_cls=base.output_cls, logging_cls=base.logging_cls)


def test_preview_commands_keep_view_wait_and_disable_remediation_no_wait():
    loader = SovereignCommandsLoader(get_default_cli())
    table = loader.load_command_table(['sovereign', 'sovereign-view', 'create'])
    assert isinstance(table['sovereign sovereign-view create'], custom.SovereignViewCreate)
    remediate = table['sovereign sovereign-view remediate']
    assert isinstance(remediate, custom.SovereignViewRemediate)
    assert not remediate.supports_no_wait
    assert table['sovereign sovereign-view create'].supports_no_wait
    assert table['sovereign sovereign-view create'].preview_info
    assert table['sovereign sovereign-view wait'].preview_info


@pytest.mark.parametrize('answer', ['n', 'y'])
def test_delete_warns_before_confirmation_and_respects_answer(cli, generated_delete, monkeypatch, answer):
    submit, polling = generated_delete
    prompts = []
    monkeypatch.setattr('knack.prompting.verify_is_a_tty', lambda: None)

    def respond(message):
        prompts.append(message)
        assert 'will also delete its associated policy assignments' in message
        assert message.index('policy assignments') < message.index('Are you sure')
        submit.assert_not_called()
        return answer

    monkeypatch.setattr('knack.prompting._input', respond)
    code = cli.invoke([
        'sovereign', 'sovereign-view', 'delete', '--subscription', SUBSCRIPTION,
        '-g', 'test-rg', '-n', 'test-view',
    ], out_file=io.StringIO())

    assert len(prompts) == 1
    if answer == 'n':
        assert code == 1
        submit.assert_not_called()
        polling.run.assert_not_called()
    else:
        assert code == 0
        submit.assert_called_once()
        polling.run.assert_called_once()


@pytest.mark.parametrize('no_wait', [False, True])
def test_delete_explicit_yes_preserves_noninteractive_execution(cli, generated_delete, monkeypatch, no_wait):
    submit, polling = generated_delete
    prompt = Mock(side_effect=AssertionError('--yes must not prompt for confirmation.'))
    monkeypatch.setattr('knack.prompting._input', prompt)
    arguments = [
        'sovereign', 'sovereign-view', 'delete', '--subscription', SUBSCRIPTION,
        '-g', 'test-rg', '-n', 'test-view', '--yes',
    ]
    if no_wait:
        arguments.append('--no-wait')

    assert cli.invoke(arguments, out_file=io.StringIO()) == 0
    prompt.assert_not_called()
    submit.assert_called_once()
    if no_wait:
        polling.run.assert_not_called()
    else:
        polling.run.assert_called_once()


def test_cli_accepts_json_files_and_outputs_a_read_only_plan(arm, cli, tmp_path):
    scope_file = tmp_path / 'scope.json'
    scope_file.write_text(json.dumps({'subscriptions': [{'id': SUBSCRIPTION}]}), encoding='utf-8')
    initiatives_file = tmp_path / 'initiatives.json'
    initiatives_file.write_text(json.dumps([{
        'dimension': 'DataResidency', 'policy-initiative-id': POLICY, 'policy-version': '1.0.0-preview',
        'assignment-parameters': {'listOfAllowedLocations': {'value': ['swedencentral']}},
    }]), encoding='utf-8')
    output = io.StringIO()
    code = cli.invoke([
        'sovereign', 'sovereign-view', 'create', '-g', 'test-rg', '-n', 'test-view', '-l', 'swedencentral',
        '--scope', f'@{scope_file}', '--policy-initiatives', f'@{initiatives_file}',
        '--create-policy-assignments', '--what-if', '-o', 'json',
    ], out_file=output)
    assert code == 0
    plan = json.loads(output.getvalue())
    assert plan['status'] == 'Preview'
    assert len(plan['assignments']) == 1
    assert_read_only(arm[0])


def test_cli_short_create_aliases_preserve_payload(arm, cli, generated_put, tmp_path):
    scope = tmp_path / 'scope.json'
    scope.write_text(json.dumps({'subscriptions': [{'id': SUBSCRIPTION, 'name': 'Test subscription'}]}), encoding='utf-8')
    initiatives = tmp_path / 'initiatives.json'
    initiatives.write_text(json.dumps([{
        'dimension': 'DataResidency', 'policy-initiative-id': POLICY, 'policy-version': '1.0.0-preview',
        'assignment-parameters': {'listOfAllowedLocations': {'value': ['uksouth']}},
    }]), encoding='utf-8')
    output = io.StringIO()
    code = cli.invoke([
        'sovereign', 'sovereign-view', 'create', '-g', 'test-rg', '-n', 'test-view', '-l', 'uksouth',
        '--scope', f'@{scope}', '--policy-initiatives', f'@{initiatives}',
        '--create-assignments', '--skip-registration', '--regulatory-doc', 'SovereignControlBaseline',
        '--manifest-file', str(tmp_path / 'aliases.json'), '--yes', '-o', 'json',
    ], out_file=output)

    assert code == 0
    assert json.loads(output.getvalue())['id'] == '/view-id'
    assert generated_put[0][0]['properties']['regulatoryDocumentName'] == 'SovereignControlBaseline'
    assert not any(path.endswith('/providers/Microsoft.Sovereign') for _, path, _ in arm[0])


@pytest.mark.parametrize('no_wait', [False, True])
def test_cli_short_remediation_alias_parses_without_execution(cli, monkeypatch, tmp_path, caplog, no_wait):
    from azext_sovereign.aaz.latest.sovereign.sovereign_view._remediate import Remediate

    def parse_only(command, arguments):
        AAZCommand._handler(command, arguments)
        return command.ctx.args.to_serialized_data()

    monkeypatch.setattr(Remediate, '_handler', parse_only)
    request = tmp_path / 'request.json'
    request.write_text(json.dumps({
        'configuration': {'target-region': 'uksouth'},
        'resources': [{'id': ASSIGNMENT, 'configuration': {'source-region': 'uksouth'}}],
    }), encoding='utf-8')
    output = io.StringIO()
    arguments = [
        'sovereign', 'sovereign-view', 'remediate', '--subscription', SUBSCRIPTION,
        '-g', 'test-rg', '--sovereign-view-name', 'test-view', '--dimension-type', 'DataResidency',
        '--residency-request', f'@{request}', '-o', 'json',
    ]
    if no_wait:
        with pytest.raises(SystemExit) as error:
            cli.invoke([*arguments, '--no-wait'], out_file=output)
        assert error.value.code == 2
        assert 'unrecognized arguments: --no-wait' in caplog.text
        return
    code = cli.invoke(arguments, out_file=output)

    assert code == 0
    assert json.loads(output.getvalue())['residency_remediation_request']['configuration']['target_region'] == 'uksouth'


@pytest.mark.parametrize('overrides,expected', [
    ({}, ['eastus2']),
    ({'listOfAllowedLocations': {'value': ['westus2']}}, ['westus2']),
    ({'listOfAllowedLocations': {'value': ['eastus2', 'uksouth']}}, None),
])
def test_policy_array_allowed_values_apply_to_elements(overrides, expected):
    definitions = {'listOfAllowedLocations': {
        'type': 'Array', 'defaultValue': ['eastus2'], 'allowedValues': ['eastus2', 'westus2'],
    }}
    if expected is None:
        with pytest.raises(InvalidArgumentValueError, match='listOfAllowedLocations.*allowed values'):
            custom._resolve_parameters(definitions, overrides)
    else:
        assert custom._resolve_parameters(definitions, overrides) == {'listOfAllowedLocations': {'value': expected}}


@pytest.mark.parametrize('command_name', [
    'update', 'operational-status', 'compliance-summary', 'compliance-detail',
    'compliance-resource-detail', 'filter-value', 'remediate', 'remediation-result',
])
def test_generated_help_examples_parse_without_azure_calls(cli, monkeypatch, tmp_path, command_name):
    from importlib import import_module

    module = import_module(
        'azext_sovereign.aaz.latest.sovereign.sovereign_view._' + command_name.replace('-', '_'))
    command_type = next(value for value in vars(module).values()
                        if isinstance(value, type) and issubclass(value, AAZCommand)
                        and value.AZ_NAME == 'sovereign sovereign-view ' + command_name)

    def parse_only(command, arguments):
        AAZCommand._handler(command, arguments)
        return command.ctx.args.to_serialized_data()

    monkeypatch.setattr(command_type, '_handler', parse_only)
    monkeypatch.chdir(tmp_path)
    templates = Path(custom.__file__).resolve().parents[1] / 'examples'
    for template in templates.glob('*.json'):
        text = template.read_text(encoding='utf-8')
        for old, new in (('<subscription-id>', SUBSCRIPTION), ('<resource-group>', 'myResourceGroup'),
                         ('<approved-resource-name>', 'myVM'), ('<actual-source-region>', 'uksouth')):
            text = text.replace(old, new)
        (tmp_path / template.name).write_text(text, encoding='utf-8')
    example = command_type.AZ_HELP['examples'][0]['text']
    output = io.StringIO()
    code = cli.invoke([*shlex.split(example)[1:], '-o', 'json'], out_file=output)

    assert code == 0
    parsed = json.loads(output.getvalue())
    assert parsed['sovereign_view_name'] == 'myView'
    assert parsed['resource_group'] == 'myResourceGroup'
    if command_name == 'update':
        assert parsed['tags'] == {'environment': 'test'}
    if command_name == 'remediate':
        assert parsed['residency_remediation_request']['configuration']['target_region'] == 'uksouth'


@pytest.mark.parametrize('example_index', range(4))
def test_create_help_examples_execute_with_companion_json(
        cli, arm, generated_put, monkeypatch, tmp_path, example_index):
    monkeypatch.chdir(tmp_path)
    templates = Path(custom.__file__).resolve().parents[1] / 'examples'
    for template in templates.glob('*.json'):
        content = template.read_text(encoding='utf-8')
        content = content.replace('<evaluation-subscription-id>', SUBSCRIPTION)
        content = content.replace('<dedicated-assignment-name>', 'existing')
        (tmp_path / template.name).write_text(content, encoding='utf-8')
    request = custom._CreatePrerequisites._request

    def example_version(self, method, path, api_version, body=None, allow_missing=False):
        result = request(self, method, path, api_version, body, allow_missing)
        if '/policySetDefinitions/' in path:
            result['properties']['version'] = '1.1.0-preview'
        return result

    monkeypatch.setattr(custom._CreatePrerequisites, '_request', example_version)
    text = custom.SovereignViewCreate.AZ_HELP['examples'][example_index]['text']
    text = text.replace('<subscription-id>', SUBSCRIPTION)
    text = text.replace('<resource-group>', 'test-rg').replace('<view-name>', 'test-view')
    command = shlex.split(text)[1:]
    output = io.StringIO()
    code = cli.invoke([*command, '--yes', '-o', 'json'], out_file=output)

    assert code == 0
    if '--what-if' in command:
        assert json.loads(output.getvalue())['assignments'][0]['status'] == 'Planned'
        assert_read_only(arm[0])
        assert not generated_put[0]
    else:
        assert len(generated_put[0]) == 1
        assert generated_put[0][0]['location'] == 'uksouth'
        if '--no-wait' in command:
            manifest = json.loads((tmp_path / 'view-submit-manifest.json').read_text(encoding='utf-8'))
            assert manifest['status'] == 'ViewSubmitted'
            generated_put[1].run.assert_not_called()
        else:
            assert json.loads(output.getvalue())['id'] == '/view-id'
            generated_put[1].run.assert_called_once()


def test_create_help_renders_examples_without_arm_calls(cli, forbid_unmocked_arm, capsys):
    with pytest.raises(SystemExit) as result:
        cli.invoke(['sovereign', 'sovereign-view', 'create', '--help'])
    output = capsys.readouterr().out

    assert result.value.code == 0
    assert 'Examples' in output
    assert 'uksouth' in output
    assert 'view-submit-manifest.json' in output
    forbid_unmocked_arm.assert_not_called()


def test_direct_create_preserves_generated_payload_and_lro(arguments, arm, generated_put):
    command = custom.SovereignViewCreate(cli_ctx=get_default_cli())
    output = command(arguments).result()
    submissions, polling = generated_put
    assert output['id'] == '/view-id'
    assert len(submissions) == 1
    assert submissions[0]['properties']['policyInitiatives'][0]['policyAssignmentIds'] == [ASSIGNMENT]
    assert submissions[0]['properties']['scope']['subscriptions'][0]['name'] == 'Test subscription'
    assert 'assignmentParameters' not in submissions[0]['properties']['policyInitiatives'][0]
    polling.run.assert_called_once()
    assert arm[0][0] == (
        'POST', f'/subscriptions/{SUBSCRIPTION}/providers/Microsoft.Sovereign/'
        'locations/swedencentral/checkNameAvailability',
        {'name': 'test-view', 'type': 'Microsoft.Sovereign/sovereignViews'})
    assert_read_only(arm[0])


def test_name_check_uses_selected_deployment_subscription_and_location(arguments, forbid_unmocked_arm, monkeypatch):
    arguments['subscription'] = OTHER_SUBSCRIPTION
    arguments['location'] = 'uksouth'
    _, preparation = make_prerequisites(arguments)
    profile = Mock()
    monkeypatch.setattr(custom, 'Profile', profile)
    forbid_unmocked_arm.side_effect = None
    forbid_unmocked_arm.return_value.json.return_value = {'nameAvailable': True}

    preparation._check_name_availability()

    forbid_unmocked_arm.assert_called_once_with(
        preparation.cli_ctx, 'POST',
        f'/subscriptions/{OTHER_SUBSCRIPTION}/providers/Microsoft.Sovereign/'
        'locations/uksouth/checkNameAvailability?api-version=2026-10-31-preview',
        headers=None, body=json.dumps({'name': 'test-view', 'type': 'Microsoft.Sovereign/sovereignViews'}))
    profile.assert_not_called()


@pytest.mark.parametrize('mode', ['new-assignments', 'existing-ids', 'preview', 'no-wait', 'skip-registration'])
def test_unavailable_name_blocks_create_before_prerequisites_or_manifest(
        arguments, generated_put, monkeypatch, tmp_path, mode):
    manifest = tmp_path / 'unavailable.json'
    args = with_new_assignments(arguments, manifest) if mode != 'existing-ids' else {
        **arguments, 'manifest_file': str(manifest)}
    args['what_if'] = mode == 'preview'
    args['no_wait'] = mode == 'no-wait'
    args['skip_provider_registration'] = mode == 'skip-registration'
    request = Mock(return_value={'nameAvailable': False, 'reason': 'AlreadyExists', 'message': 'Name already in use.'})
    monkeypatch.setattr(custom._CreatePrerequisites, '_request', request)
    confirm = Mock()
    monkeypatch.setattr(custom, 'user_confirmation', confirm)

    with pytest.raises(ValidationError, match="is not available.*Name already in use"):
        custom.SovereignViewCreate(cli_ctx=get_default_cli())(args)

    request.assert_called_once_with(
        'POST', f'/subscriptions/{SUBSCRIPTION}/providers/Microsoft.Sovereign/'
        'locations/swedencentral/checkNameAvailability',
        '2026-10-31-preview', body={'name': 'test-view', 'type': 'Microsoft.Sovereign/sovereignViews'})
    confirm.assert_not_called()
    assert not generated_put[0]
    assert not manifest.exists()


@pytest.mark.parametrize('response', [{}, {'nameAvailable': None}, {'nameAvailable': 'true'}, []])
def test_invalid_name_check_response_stops_create(arguments, generated_put, monkeypatch, tmp_path, response):
    manifest = tmp_path / 'invalid-name-check.json'
    request = Mock(return_value=response)
    monkeypatch.setattr(custom._CreatePrerequisites, '_request', request)

    with pytest.raises(ValidationError, match='valid nameAvailable result'):
        custom.SovereignViewCreate(cli_ctx=get_default_cli())(with_new_assignments(arguments, manifest))

    request.assert_called_once()
    assert not generated_put[0]
    assert not manifest.exists()


@pytest.mark.parametrize('status_code', [403, 404, 500])
def test_name_check_http_failure_is_not_ignored(arguments, generated_put, monkeypatch, tmp_path, status_code):
    manifest = tmp_path / 'failed-name-check.json'
    request = Mock(side_effect=HTTPError('Name check failed.', Mock(status_code=status_code)))
    monkeypatch.setattr(custom._CreatePrerequisites, '_request', request)

    with pytest.raises(HTTPError, match='Name check failed'):
        custom.SovereignViewCreate(cli_ctx=get_default_cli())(with_new_assignments(arguments, manifest))

    request.assert_called_once()
    assert not generated_put[0]
    assert not manifest.exists()


def test_what_if_resolves_parameters_but_writes_nothing(arguments, arm, tmp_path):
    manifest = tmp_path / 'plan.json'
    args = with_new_assignments(arguments, manifest)
    args['scope']['management_groups'] = [{'id': GROUP}]
    args['what_if'] = True
    output = custom.SovereignViewCreate(cli_ctx=get_default_cli())(args)
    assert output['status'] == 'Preview'
    assert len(output['assignments']) == 2
    assert output['assignments'][1]['scope'] == GROUP
    assert output['assignments'][0]['enforcementMode'] == 'DoNotEnforce'
    assert 'parameterNames' in output['assignments'][0]
    assert_read_only(arm[0])
    assert not manifest.exists()


@pytest.mark.parametrize('include_new_assignment', [False, True])
def test_preview_and_manifest_include_supplied_ids_without_writing_them(
        arguments, arm, generated_put, monkeypatch, tmp_path, include_new_assignment):
    manifest = tmp_path / 'supplied.json'
    args = {**arguments, 'manifest_file': str(manifest)}
    if include_new_assignment:
        args = with_new_assignments(arguments, manifest)
        args['policy_initiatives'][0].update(
            dimension='EncryptionAtRest',
            policy_initiative_id='/providers/Microsoft.Authorization/policySetDefinitions/other-initiative')
        args['policy_initiatives'].insert(0, arguments['policy_initiatives'][0])
    arm[1][ASSIGNMENT]['properties'].update(
        definitionVersion='1.0.*-preview', enforcementMode='DoNotEnforce',
        parameters={'effect': {'value': 'Audit'}})
    confirm = Mock()
    monkeypatch.setattr(custom, 'user_confirmation', confirm)

    plan = custom.SovereignViewCreate(cli_ctx=get_default_cli())({**args, 'what_if': True})
    supplied = {
        'id': ASSIGNMENT, 'scope': f'/subscriptions/{SUBSCRIPTION}', 'status': 'Supplied',
        'policyInitiativeId': POLICY, 'policyVersion': '1.0.0-preview', 'definitionVersion': '1.0.*-preview',
        'enforcementMode': 'DoNotEnforce', 'parameterNames': ['effect'],
    }
    assert plan['assignments'][0] == supplied
    new_ids = [item['id'] for item in plan['assignments'] if item['status'] == 'Planned']
    assert len(new_ids) == int(include_new_assignment)
    assert_read_only(arm[0])
    assert not manifest.exists()

    custom.SovereignViewCreate(cli_ctx=get_default_cli())(args).result()
    saved = json.loads(manifest.read_text(encoding='utf-8'))
    assert saved['status'] == 'Succeeded'
    assert saved['assignments'][0] == supplied
    assert [path for method, path, _ in arm[0] if method == 'PUT'] == new_ids
    assert confirm.call_count == int(include_new_assignment)
    initiatives = generated_put[0][0]['properties']['policyInitiatives']
    assert initiatives[0]['policyAssignmentIds'] == [ASSIGNMENT]


def test_create_with_new_assignments_prepares_both_scope_types_before_put(arguments, arm, generated_put, tmp_path):
    args = with_new_assignments(arguments, tmp_path / 'create.json')
    args['scope']['subscriptions'].append({'id': OTHER_SUBSCRIPTION})
    args['scope']['management_groups'] = [{'id': GROUP}]
    command = custom.SovereignViewCreate(cli_ctx=get_default_cli())
    command(args).result()
    calls, stored = arm
    assignments = generated_put[0][0]['properties']['policyInitiatives'][0]['policyAssignmentIds']
    assert len(assignments) == 3
    assert any(method == 'POST' and GROUP in path for method, path, _ in calls)
    assert all(assignment_id in stored for assignment_id in assignments)
    assert all(stored[item]['properties']['parameters']['effect']['value'] == 'Audit' for item in assignments)
    assert all('assignmentParameters' not in item
               for item in generated_put[0][0]['properties']['policyInitiatives'])
    manifest = json.loads((tmp_path / 'create.json').read_text(encoding='utf-8'))
    assert manifest['status'] == 'Succeeded'
    assert all(item['status'] == 'Created' for item in manifest['assignments'])
    assert manifest['registrations'][-1]['status'] == 'RegistrationRequested'


@pytest.mark.parametrize('bad_mode', ['missing-ids', 'missing-manifest', 'existing-manifest', 'existing-parameters'])
def test_invalid_input_never_writes_or_submits(arguments, bad_mode, arm, generated_put, tmp_path):
    args = copy.deepcopy(arguments)
    if bad_mode == 'missing-ids':
        args['policy_initiatives'][0]['policy_assignment_ids'] = []
    elif bad_mode == 'missing-manifest':
        args = with_new_assignments(arguments)
    elif bad_mode == 'existing-manifest':
        file = tmp_path / 'existing.json'
        file.write_text('do not change', encoding='utf-8')
        args = with_new_assignments(arguments, file)
    else:
        args['policy_initiatives'][0]['assignment_parameters'] = {'effect': {'value': 'Audit'}}
    with pytest.raises((ArgumentUsageError, InvalidArgumentValueError)):
        custom.SovereignViewCreate(cli_ctx=get_default_cli())(args)
    assert not arm[0]
    assert not generated_put[0]
    if bad_mode == 'existing-manifest':
        assert file.read_text(encoding='utf-8') == 'do not change'


@pytest.mark.parametrize('parameter,error', [
    ({}, 'has no default'),
    ({'unknown': {'value': True}}, 'Unknown policy parameters'),
    ({'listOfAllowedLocations': 'swedencentral'}, 'value'),
    ({'listOfAllowedLocations': {'value': 'swedencentral'}}, 'type array'),
    ({'listOfAllowedLocations': {'value': []}}, 'nonempty approved'),
    ({'listOfAllowedLocations': {'value': ['swedencentral']}, 'effect': {'value': 'Modify'}},
     'requires an assignment identity'),
])
def test_invalid_policy_parameters_fail_before_azure_writes(arguments, parameter, error, arm):
    args = with_new_assignments(arguments)
    args['what_if'] = True
    args['policy_initiatives'][0]['assignment_parameters'] = parameter
    with pytest.raises(InvalidArgumentValueError, match=error):
        custom.SovereignViewCreate(cli_ctx=get_default_cli())(args)
    assert_read_only(arm[0])


def test_declined_confirmation_makes_no_writes(arguments, arm, monkeypatch, tmp_path):
    args = with_new_assignments(arguments, tmp_path / 'cancelled.json')
    args['yes'] = False
    _, preparation = make_prerequisites(args)
    preparation.prepare()
    confirm = Mock(side_effect=ArgumentUsageError('Operation cancelled.'))
    monkeypatch.setattr(custom, 'user_confirmation', confirm)
    monkeypatch.setattr(custom.sys.stdout, 'isatty', lambda: True)
    with pytest.raises(ArgumentUsageError, match='cancelled'):
        preparation.apply()
    assert_read_only(arm[0])
    assert not (tmp_path / 'cancelled.json').exists()


def test_hidden_confirmation_fails_before_writes(arguments, arm, generated_put, monkeypatch, tmp_path):
    args = with_new_assignments(arguments, tmp_path / 'hidden.json')
    args['yes'] = False
    monkeypatch.setattr(custom.sys, 'stdout', io.StringIO())
    monkeypatch.setattr(custom.sys, 'stderr', io.StringIO())

    with pytest.raises(ArgumentUsageError, match='stdout and stderr are redirected'):
        custom.SovereignViewCreate(cli_ctx=get_default_cli())(args).result()

    assert_read_only(arm[0])
    assert not generated_put[0]
    assert not (tmp_path / 'hidden.json').exists()


@pytest.mark.parametrize('stderr_visible', [True, False])
def test_confirmation_uses_visible_output_stream(arguments, arm, monkeypatch, tmp_path, stderr_visible):
    args = with_new_assignments(arguments, tmp_path / 'visible.json')
    args['yes'] = False
    _, preparation = make_prerequisites(args)
    preparation.prepare()
    stdout, stderr = io.StringIO(), io.StringIO()
    monkeypatch.setattr(stdout, 'isatty', lambda: not stderr_visible)
    monkeypatch.setattr(stderr, 'isatty', lambda: stderr_visible)
    monkeypatch.setattr(custom.sys, 'stdout', stdout)
    monkeypatch.setattr(custom.sys, 'stderr', stderr)
    monkeypatch.setattr(custom.sys.stdin, 'isatty', lambda: True)

    def approve(message):
        assert_read_only(arm[0])
        assert not (tmp_path / 'visible.json').exists()
        print(message, end='', flush=True)
        return 'y'

    monkeypatch.setattr('builtins.input', approve)
    preparation.apply()

    visible, redirected = (stderr, stdout) if stderr_visible else (stdout, stderr)
    assert 'Create 1 DoNotEnforce policy assignments' in visible.getvalue()
    assert redirected.getvalue() == ''
    assert any(method == 'PUT' for method, _, _ in arm[0])


def test_explicit_yes_allows_redirected_output(arguments, arm, generated_put, monkeypatch, tmp_path):
    args = with_new_assignments(arguments, tmp_path / 'confirmed.json')
    monkeypatch.setattr(custom.sys, 'stdout', io.StringIO())
    monkeypatch.setattr(custom.sys, 'stderr', io.StringIO())
    prompt = Mock(side_effect=AssertionError('An explicitly confirmed command must not read input.'))
    monkeypatch.setattr('builtins.input', prompt)

    custom.SovereignViewCreate(cli_ctx=get_default_cli())(args).result()

    prompt.assert_not_called()
    assert len(generated_put[0]) == 1
    assert json.loads((tmp_path / 'confirmed.json').read_text(encoding='utf-8'))['status'] == 'Succeeded'


def test_registration_timeout_prevents_assignments_and_view(arguments, arm, monkeypatch, generated_put, tmp_path):
    args = with_new_assignments(arguments, tmp_path / 'timeout.json')
    args['registration_timeout'] = 1
    original = custom._CreatePrerequisites._request

    def pending(self, method, path, *positional, **kwargs):
        result = original(self, method, path, *positional, **kwargs)
        if method == 'GET' and path.endswith('/providers/Microsoft.Sovereign'):
            result['registrationState'] = 'Registering'
        return result

    monkeypatch.setattr(custom._CreatePrerequisites, '_request', pending)
    monkeypatch.setattr(custom.time, 'monotonic', Mock(side_effect=[0, 2]))
    with pytest.raises(ValidationError, match='did not complete'):
        custom.SovereignViewCreate(cli_ctx=get_default_cli())(args).result()
    assert any(method == 'POST' and path.endswith('/register') for method, path, _ in arm[0])
    assert not any(method == 'PUT' for method, _, _ in arm[0])
    assert not generated_put[0]
    manifest = json.loads((tmp_path / 'timeout.json').read_text(encoding='utf-8'))
    assert manifest['status'] == 'PrerequisitesFailed'


def test_registration_wait_finishes_before_assignments(arguments, arm, generated_put, monkeypatch, tmp_path):
    args = with_new_assignments(arguments, tmp_path / 'registered.json')
    original = custom._CreatePrerequisites._request
    states = iter(['NotRegistered', 'Registering', 'Registered'])

    def registering(self, method, path, *positional, **kwargs):
        result = original(self, method, path, *positional, **kwargs)
        if method == 'GET' and path.endswith('/providers/Microsoft.Sovereign'):
            result['registrationState'] = next(states)
        return result

    monkeypatch.setattr(custom._CreatePrerequisites, '_request', registering)
    monkeypatch.setattr(custom.time, 'sleep', Mock())
    custom.SovereignViewCreate(cli_ctx=get_default_cli())(args).result()
    calls = arm[0]
    registration = next(index for index, (method, path, _) in enumerate(calls)
                        if method == 'POST' and path.endswith('/register'))
    assignment = next(index for index, (method, _, _) in enumerate(calls) if method == 'PUT')
    assert registration < assignment
    assert len(generated_put[0]) == 1


def test_partial_assignment_failure_retains_created_ids(arguments, arm, generated_put, monkeypatch, tmp_path):
    args = with_new_assignments(arguments, tmp_path / 'partial.json')
    args['scope']['management_groups'] = [{'id': GROUP}]
    original = custom._CreatePrerequisites._request

    def fail_second(self, method, path, *positional, **kwargs):
        if method == 'PUT' and GROUP in path:
            raise ValidationError('Policy write denied.')
        return original(self, method, path, *positional, **kwargs)

    monkeypatch.setattr(custom._CreatePrerequisites, '_request', fail_second)
    with pytest.raises(ValidationError, match='denied'):
        custom.SovereignViewCreate(cli_ctx=get_default_cli())(args).result()
    manifest = json.loads((tmp_path / 'partial.json').read_text(encoding='utf-8'))
    assert manifest['status'] == 'PrerequisitesFailed'
    assert [item['status'] for item in manifest['assignments']] == ['Created', 'Creating']
    assert not any(method == 'DELETE' for method, _, _ in arm[0])
    assert not generated_put[0]


def test_retry_reuses_only_identically_owned_assignments(arguments, arm, tmp_path):
    args = with_new_assignments(arguments, tmp_path / 'first.json')
    _, preparation = make_prerequisites(args)
    preparation.prepare()
    preparation.apply()
    writes = len([method for method, _, _ in arm[0] if method == 'PUT'])
    args['manifest_file'] = str(tmp_path / 'retry.json')
    _, retry = make_prerequisites(args)
    retry.prepare()
    retry.apply()
    assert retry.assignments[0]['status'] == 'Reused'
    assert len([method for method, _, _ in arm[0] if method == 'PUT']) == writes
    assignment_id = retry.assignments[0]['id']
    arm[1][assignment_id]['properties']['metadata']['sovereignViewResourceId'] = '/another-view'
    args['manifest_file'] = str(tmp_path / 'collision.json')
    _, conflict = make_prerequisites(args)
    with pytest.raises(ValidationError, match='different ownership'):
        conflict.prepare()


@pytest.mark.parametrize('change,error', [
    ('deleted', 'no longer exists'),
    ('modified', 'changed after planning'),
])
def test_reused_assignment_is_revalidated_after_registration(
        arguments, arm, generated_put, monkeypatch, tmp_path, change, error):
    manifest = tmp_path / 'reuse.json'
    args = with_new_assignments(arguments, manifest)
    _, preparation = make_prerequisites(args)
    preparation.prepare()
    assignment = preparation.assignments[0]
    assignment_id = assignment['id']
    arm[1][assignment_id] = {'properties': copy.deepcopy(assignment['properties'])}

    def change_assignment(_self, _item):
        if change == 'deleted':
            del arm[1][assignment_id]
        else:
            arm[1][assignment_id]['properties']['metadata']['sovereignViewResourceId'] = '/another-view'

    monkeypatch.setattr(custom._CreatePrerequisites, '_register_scope', change_assignment)
    with pytest.raises(ValidationError, match=error):
        custom.SovereignViewCreate(cli_ctx=get_default_cli())(args).result()
    assert not generated_put[0]
    assert not any(method == 'PUT' for method, _, _ in arm[0])
    assert json.loads(manifest.read_text(encoding='utf-8'))['status'] == 'PrerequisitesFailed'


def test_assignment_created_by_someone_else_after_planning_is_not_overwritten(arguments, arm, tmp_path):
    args = with_new_assignments(arguments, tmp_path / 'changed.json')
    _, preparation = make_prerequisites(args)
    preparation.prepare()
    assignment_id = preparation.assignments[0]['id']
    arm[1][assignment_id] = {'properties': {'policyDefinitionId': POLICY}}
    with pytest.raises(ValidationError, match='refusing to overwrite'):
        preparation.apply()
    assert not any(method == 'PUT' for method, _, _ in arm[0])


def test_scope_registration_is_case_insensitive(arguments, arm):
    args = copy.deepcopy(arguments)
    args['scope']['management_groups'] = [{'id': GROUP.replace('/providers/', '/Providers/')}]
    _, preparation = make_prerequisites(args)
    preparation.prepare()
    preparation.apply()
    assert preparation.registrations[-1]['status'] == 'RegistrationRequested'
    assert any(method == 'POST' and '/Providers/' in path for method, path, _ in arm[0])


def test_no_wait_still_creates_prerequisites_and_records_submission(arguments, arm, generated_put, tmp_path, caplog):
    args = with_new_assignments(arguments, tmp_path / 'submitted.json')
    args['no_wait'] = True
    assert custom.SovereignViewCreate(cli_ctx=get_default_cli())(args) is None
    assert len(generated_put[0]) == 1
    generated_put[1].run.assert_not_called()
    manifest = json.loads((tmp_path / 'submitted.json').read_text(encoding='utf-8'))
    assert manifest['status'] == 'ViewSubmitted'
    assert manifest['assignments'][0]['status'] == 'Created'
    assert f'wait --subscription {SUBSCRIPTION}' in caplog.text


def test_skip_provider_registration_does_not_skip_assignment_validation(arguments, arm):
    arguments['skip_provider_registration'] = True
    _, preparation = make_prerequisites(arguments)
    preparation.prepare()
    preparation.apply()
    assert arm[0] == [
        ('POST', f'/subscriptions/{SUBSCRIPTION}/providers/Microsoft.Sovereign/'
         'locations/swedencentral/checkNameAvailability',
         {'name': 'test-view', 'type': 'Microsoft.Sovereign/sovereignViews'}),
        ('GET', f'/subscriptions/{SUBSCRIPTION}', None), ('GET', ASSIGNMENT, None),
    ]


def test_http_404_is_optional_but_permission_errors_are_not(arguments, forbid_unmocked_arm):
    _, preparation = make_prerequisites(arguments)
    response = Mock(status_code=404)
    forbid_unmocked_arm.side_effect = HTTPError('not found', response)
    assert preparation._request('GET', ASSIGNMENT, custom.POLICY_API_VERSION, allow_missing=True) is None
    response.status_code = 403
    with pytest.raises(HTTPError):
        preparation._request('GET', ASSIGNMENT, custom.POLICY_API_VERSION, allow_missing=True)


@pytest.mark.parametrize('method,path,api_version', [
    ('GET', f'{POLICY}/versions/1.0.0-preview', custom.DEFINITION_API_VERSION),
    ('POST', f'{GROUP}/providers/Microsoft.Sovereign/register', custom.PROVIDER_API_VERSION),
])
def test_tenant_scoped_reads_and_registration_use_selected_subscription(
        arguments, forbid_unmocked_arm, monkeypatch, method, path, api_version):
    _, preparation = make_prerequisites(arguments)
    profile = Mock()
    profile.get_raw_token.return_value = (('Bearer', 'mock-arm-token', None), None, None)
    factory = Mock(return_value=profile)
    monkeypatch.setattr(custom, 'Profile', factory)
    forbid_unmocked_arm.side_effect = None
    forbid_unmocked_arm.return_value.json.return_value = {}

    preparation._request(method, path, api_version)

    profile.get_raw_token.assert_called_once_with(
        resource=preparation.cli_ctx.cloud.endpoints.active_directory_resource_id,
        subscription=SUBSCRIPTION)
    assert forbid_unmocked_arm.call_args.kwargs['headers'] == ['Authorization=Bearer mock-arm-token']


def test_subscription_scoped_requests_keep_url_based_credentials(arguments, forbid_unmocked_arm, monkeypatch):
    _, preparation = make_prerequisites(arguments)
    factory = Mock()
    monkeypatch.setattr(custom, 'Profile', factory)
    forbid_unmocked_arm.side_effect = None
    forbid_unmocked_arm.return_value.json.return_value = {}

    preparation._request('GET', ASSIGNMENT, custom.POLICY_API_VERSION)

    factory.assert_not_called()
    assert forbid_unmocked_arm.call_args.kwargs['headers'] is None


@pytest.mark.parametrize('version,reference', [('1.0.0', '1.0.*'), ('1.0.0-preview', '1.0.*-preview')])
def test_assignment_version_reference_preserves_requested_view_version(
        arguments, arm, generated_put, monkeypatch, tmp_path, version, reference):
    request = custom._CreatePrerequisites._request

    def versioned_request(self, method, path, api_version, body=None, allow_missing=False):
        result = request(self, method, path, api_version, body, allow_missing)
        if '/policySetDefinitions/' in path:
            result['properties']['version'] = version
        return result

    monkeypatch.setattr(custom._CreatePrerequisites, '_request', versioned_request)
    manifest = tmp_path / 'version.json'
    args = with_new_assignments(arguments, manifest)
    args['policy_initiatives'][0]['policy_version'] = version

    custom.SovereignViewCreate(cli_ctx=get_default_cli())(args).result()

    recorded = json.loads(manifest.read_text(encoding='utf-8'))['assignments'][0]
    assert recorded['policyVersion'] == version
    assert recorded['definitionVersion'] == reference
    assert arm[1][recorded['id']]['properties']['definitionVersion'] == reference
    assert generated_put[0][0]['properties']['policyInitiatives'][0]['policyVersion'] == version


@pytest.mark.parametrize('version', ['0.1.0', '01.0.0', '1.0.0-beta'])
def test_unsupported_assignment_versions_fail_before_arm_reads(arguments, arm, version):
    args = with_new_assignments(arguments)
    args['what_if'] = True
    args['policy_initiatives'][0]['policy_version'] = version
    _, preparation = make_prerequisites(args)

    with pytest.raises(InvalidArgumentValueError, match='explicit policy-version'):
        preparation.prepare()

    assert not arm[0]


def test_supplied_scope_labels_are_preserved_without_metadata_reads(arguments, arm, generated_put):
    arguments['scope']['subscriptions'][0]['name'] = 'Caller subscription label'
    arguments['scope']['management_groups'] = [{'id': GROUP, 'name': 'Caller management group label'}]

    custom.SovereignViewCreate(cli_ctx=get_default_cli())(arguments).result()

    scope = generated_put[0][0]['properties']['scope']
    assert scope['subscriptions'][0]['name'] == 'Caller subscription label'
    assert scope['managementGroups'][0]['name'] == 'Caller management group label'
    assert not any(path in (f'/subscriptions/{SUBSCRIPTION}', GROUP) for _, path, _ in arm[0])


@pytest.mark.parametrize('collection', ['subscriptions', 'management_groups'])
def test_unresolved_scope_labels_fail_before_assignment_writes(arguments, arm, monkeypatch, tmp_path, collection):
    request = custom._CreatePrerequisites._request
    path_to_fail = f'/subscriptions/{SUBSCRIPTION}' if collection == 'subscriptions' else GROUP

    def nameless_scope(self, method, path, api_version, body=None, allow_missing=False):
        result = request(self, method, path, api_version, body, allow_missing)
        return {} if path == path_to_fail else result

    monkeypatch.setattr(custom._CreatePrerequisites, '_request', nameless_scope)
    manifest = tmp_path / 'unresolved.json'
    args = with_new_assignments(arguments, manifest)
    args['scope'] = {collection: [{'id': SUBSCRIPTION if collection == 'subscriptions' else GROUP}]}
    _, preparation = make_prerequisites(args)

    with pytest.raises(ValidationError, match='No display name'):
        preparation.prepare()

    assert_read_only(arm[0])
    assert not manifest.exists()
