# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Sends the signed-in user's Commvault user-context token with the requests that need it.

The Commvault.ContentStore resource provider calls Commvault on behalf of the signed-in user. It exchanges a token that
the caller acquires for the Commvault application and sends in the ``x-ms-liftr-cv-user-context-token`` request header.
Every command except `cloud-account create` sends the token.
"""

from urllib.parse import urlparse

from azure.cli.core.aaz import AAZHttpOperation, register_client
from azure.cli.core.aaz._client import AAZMgmtClient
from azure.cli.core.azclierror import AuthenticationError
from azure.core.pipeline.policies import SansIOHTTPPolicy
from knack.log import get_logger
from knack.util import CLIError

logger = get_logger(__name__)

USER_CONTEXT_TOKEN_HEADER = 'x-ms-liftr-cv-user-context-token'
USER_CONTEXT_TOKEN_SCOPE = 'dbecf3cc-a6b3-47b8-97f8-425b0b35157d/.default'
COMMVAULT_CLIENT_TYPE = 'CommvaultMgmtClient'

_HEADERS_TO_REDACT = ['authorization', 'x-ms-authorization-auxiliary', USER_CONTEXT_TOKEN_HEADER]
_TOKEN_ATTRIBUTE = 'commvault_user_context_token'
_NOT_PREAUTHORIZED_CODES = ('AADSTS65001', 'AADSTS65002')


class _UserContextTokenPolicy(SansIOHTTPPolicy):
    """Adds the token that the command acquired to the requests that the client sends on its own, such as the polling
    requests of a long-running operation and the request for its result. It sends the token to Azure Resource Manager
    only."""

    def __init__(self, ctx):
        super().__init__()
        self._ctx = ctx
        self._host = urlparse(ctx.cli_ctx.cloud.endpoints.resource_manager).netloc.lower()

    def on_request(self, request):
        token = getattr(self._ctx, _TOKEN_ATTRIBUTE, None)
        if token and urlparse(request.http_request.url).netloc.lower() == self._host:
            request.http_request.headers[USER_CONTEXT_TOKEN_HEADER] = token


@register_client(COMMVAULT_CLIENT_TYPE)
class CommvaultMgmtClient(AAZMgmtClient):
    """ARM client that sends the user-context token with every request of the command, and redacts it from the
    `--debug` network trace."""

    @classmethod
    def _build_configuration(cls, ctx, credential, **kwargs):
        from azure.cli.core.sdk.policies import SafeNetworkTraceLoggingPolicy
        kwargs['logging_policy'] = SafeNetworkTraceLoggingPolicy(headers_to_redact=_HEADERS_TO_REDACT)
        return super()._build_configuration(ctx, credential, **kwargs)

    @classmethod
    def _build_per_call_policies(cls, ctx, **kwargs):
        return super()._build_per_call_policies(ctx, **kwargs) + [_UserContextTokenPolicy(ctx)]


def _acquire_token(ctx):
    """Return `(token, None)`, or `(None, (reason, recommendations))` when no token can be acquired."""
    account = ctx.profile.get_subscription(ctx.subscription_id)
    if account.get('user', {}).get('type') != 'user':
        return None, ('the Azure CLI is signed in with a service principal or managed identity, and the token can '
                      'only be acquired for a user account', ['Sign in with a user account by running `az login`.'])
    try:
        (_, token, _), _, tenant = ctx.profile.get_raw_token(scopes=[USER_CONTEXT_TOKEN_SCOPE],
                                                             subscription=ctx.subscription_id)
    except CLIError as ex:
        message = getattr(ex, 'error_msg', None) or str(ex)
        recommendations = list(getattr(ex, 'recommendations', None) or [])
        if any(code in message for code in _NOT_PREAUTHORIZED_CODES):
            recommendations.append('The Azure CLI is not preauthorized for the Commvault application in this '
                                   'tenant yet. Use the Azure portal instead.')
        return None, (message, recommendations)
    logger.debug('Acquired the Commvault user-context token for tenant %s.', tenant)
    return token, None


def _get_token(ctx, required):
    if not hasattr(ctx, _TOKEN_ATTRIBUTE):
        token, failure = _acquire_token(ctx)
        if failure:
            reason, recommendations = failure
            if required:
                raise AuthenticationError(f'Failed to acquire the Commvault user-context token: {reason}',
                                          recommendation=recommendations)
            logger.warning('Failed to acquire the Commvault user-context token, sending the request without it: %s',
                           reason)
        setattr(ctx, _TOKEN_ATTRIBUTE, token)
    return getattr(ctx, _TOKEN_ATTRIBUTE)


class _UserContextTokenOperation(AAZHttpOperation):  # pylint: disable=abstract-method
    CLIENT_TYPE = COMMVAULT_CLIENT_TYPE
    USER_CONTEXT_TOKEN_REQUIRED = True

    @property
    def header_parameters(self):
        parameters = super().header_parameters
        token = _get_token(self.ctx, self.USER_CONTEXT_TOKEN_REQUIRED)
        if token:
            parameters.update(self.serialize_header_param(USER_CONTEXT_TOKEN_HEADER, token))
        return parameters


def with_user_context_token(command_cls, required=True):
    """Subclass a generated command so that each of its HTTP operations sends the user-context token.

    With `required`, the command fails before it sends a request when the token can't be acquired. Otherwise it
    logs a warning and sends the requests without the token.
    """
    namespace = {}
    for name, member in vars(command_cls).items():
        if isinstance(member, type) and issubclass(member, AAZHttpOperation):
            namespace[name] = type(name, (_UserContextTokenOperation, member),
                                   {'USER_CONTEXT_TOKEN_REQUIRED': required})
    if not namespace:
        raise TypeError(f'{command_cls.AZ_NAME} has no HTTP operations.')
    return type(command_cls.__name__, (command_cls,), namespace)
