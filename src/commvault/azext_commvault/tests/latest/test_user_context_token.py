# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import types
import unittest
from unittest import mock

from azure.cli.core.aaz import AAZHttpOperation
from azure.cli.core.azclierror import AuthenticationError
from azure.cli.core.mock import DummyCli
from azure.core.pipeline import PipelineContext, PipelineRequest
from azure.core.rest import HttpRequest

from azext_commvault import CommvaultCommandsLoader
from azext_commvault._user_context_token import CommvaultMgmtClient, _UserContextTokenOperation

HEADER = 'x-ms-liftr-cv-user-context-token'
SCOPE = 'dbecf3cc-a6b3-47b8-97f8-425b0b35157d/.default'
SUBSCRIPTION = '00000000-0000-0000-0000-000000000000'
TOKEN = 'user-context-token-value'

CCA = 'commvault cloud-account'
PG = f'{CCA} protection-group'


def _ctx(user_type='user', token_error=None):
    profile = mock.MagicMock()
    profile.get_subscription.return_value = {'user': {'name': 'user@contoso.com', 'type': user_type}}
    if token_error:
        profile.get_raw_token.side_effect = token_error
    else:
        profile.get_raw_token.return_value = (('Bearer', TOKEN, {}), SUBSCRIPTION, 'tenant')
    return types.SimpleNamespace(subscription_id=SUBSCRIPTION, profile=profile,
                                 get_http_client=mock.MagicMock(name='get_http_client'))


class UserContextTokenTest(unittest.TestCase):
    """Checks which commands send the user-context token, without sending requests."""

    @classmethod
    def setUpClass(cls):
        cls.command_table = CommvaultCommandsLoader(cli_ctx=DummyCli()).load_command_table(None)

    def _operation(self, command, operation, ctx):
        return getattr(type(self.command_table[command]), operation)(ctx=ctx)

    def test_protection_group_command_sends_token(self):
        ctx = _ctx()
        operation = self._operation(f'{PG} list', 'ProtectionGroupsListByCloudAccount', ctx)
        self.assertEqual(operation.header_parameters, {'Accept': 'application/json', HEADER: TOKEN})
        ctx.profile.get_raw_token.assert_called_once_with(scopes=[SCOPE], subscription=SUBSCRIPTION)
        ctx.get_http_client.assert_called_once_with('CommvaultMgmtClient')

    def test_token_is_acquired_once_per_command(self):
        ctx = _ctx()
        for name in ('ProtectionGroupsGet', 'ProtectionGroupsCreateOrupdate'):
            self.assertEqual(self._operation(f'{PG} update', name, ctx).header_parameters[HEADER], TOKEN)
        ctx.profile.get_raw_token.assert_called_once()

    def test_protected_item_command_fails_without_user_login(self):
        ctx = _ctx(user_type='servicePrincipal')
        operation = self._operation(f'{PG} protected-item list', 'ProtectedItemsListByProtectionGroup', ctx)
        with self.assertRaisesRegex(AuthenticationError, 'service principal or managed identity') as context:
            operation.header_parameters  # pylint: disable=pointless-statement
        self.assertIn('Sign in with a user account by running `az login`.', context.exception.recommendations)
        ctx.profile.get_raw_token.assert_not_called()

    def test_not_preauthorized_error_recommends_portal(self):
        ctx = _ctx(token_error=AuthenticationError('AADSTS65001: The user or administrator has not consented.'))
        operation = self._operation(f'{PG} show', 'ProtectionGroupsGet', ctx)
        with self.assertRaisesRegex(AuthenticationError, 'AADSTS65001') as context:
            operation.header_parameters  # pylint: disable=pointless-statement
        self.assertTrue(any('not preauthorized' in r for r in context.exception.recommendations))

    def test_storage_command_sends_request_without_token_when_unavailable(self):
        ctx = _ctx(user_type='servicePrincipal')
        operation = self._operation(f'{CCA} storage update', 'StoragesCreateOrUpdate', ctx)
        with self.assertLogs('cli.azext_commvault', level='WARNING') as logs:
            parameters = operation.header_parameters
        self.assertNotIn(HEADER, parameters)
        self.assertIn('sending the request without it', logs.output[0])

    def test_cloud_account_create_does_not_send_token(self):
        ctx = _ctx()
        self.assertNotIn(HEADER, self._operation(f'{CCA} create', 'CloudAccountsCreateOrUpdate', ctx).header_parameters)
        ctx.profile.get_raw_token.assert_not_called()
        ctx.get_http_client.assert_called_once_with('MgmtClient')

    def test_every_other_command_sends_token(self):
        # Protection groups and their protected items fail without the token, the other commands send it if available.
        for command, instance in self.command_table.items():
            if command == f'{CCA} create':
                continue
            command_cls = type(instance)
            operations = [member for member in (getattr(command_cls, name) for name in dir(command_cls))
                          if isinstance(member, type) and issubclass(member, AAZHttpOperation)]
            with self.subTest(command=command):
                self.assertTrue(operations)
                for operation in operations:
                    self.assertTrue(issubclass(operation, _UserContextTokenOperation), operation.__name__)
                    self.assertEqual(operation.USER_CONTEXT_TOKEN_REQUIRED, command.startswith(PG))

    def test_client_adds_token_to_its_own_requests_to_resource_manager_only(self):
        # The long-running operation poller sends its requests without the operation's header parameters.
        ctx = types.SimpleNamespace(cli_ctx=types.SimpleNamespace(cloud=DummyCli().cloud))
        policy = CommvaultMgmtClient._build_per_call_policies(ctx)[-1]  # pylint: disable=protected-access
        arm = ctx.cli_ctx.cloud.endpoints.resource_manager.rstrip('/')
        poll = HttpRequest('GET', f'{arm}/providers/Commvault.ContentStore/locations/eastus/operationStatuses/1')
        other_host = HttpRequest('GET', 'https://contoso.com/operationStatuses/1')
        policy.on_request(PipelineRequest(poll, PipelineContext(None)))
        self.assertNotIn(HEADER, poll.headers, 'no token was acquired yet')
        ctx.commvault_user_context_token = TOKEN
        for request in (poll, other_host):
            policy.on_request(PipelineRequest(request, PipelineContext(None)))
        self.assertEqual(poll.headers[HEADER], TOKEN)
        self.assertNotIn(HEADER, other_host.headers)

    def test_debug_log_redacts_token(self):
        cli_ctx = types.SimpleNamespace(cloud=DummyCli().cloud)
        configuration = CommvaultMgmtClient._build_configuration(  # pylint: disable=protected-access
            types.SimpleNamespace(cli_ctx=cli_ctx), credential=mock.MagicMock())
        request = HttpRequest('GET', 'https://management.azure.com/', headers={HEADER: TOKEN})
        with self.assertLogs('cli.azure.cli.core.sdk.policies', level='DEBUG') as logs:
            configuration.logging_policy.on_request(PipelineRequest(request, PipelineContext(None)))
        self.assertIn(f"    '{HEADER}': '*****'", [record.getMessage() for record in logs.records])
        self.assertNotIn(TOKEN, '\n'.join(logs.output))


if __name__ == '__main__':
    unittest.main()
