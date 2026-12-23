# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Runs the examples of every command against a local mock of Azure Resource Manager.

The mock serves the Commvault.ContentStore OpenAPI specification from https://github.com/Azure/azure-rest-api-specs and
reports every request that the specification doesn't allow: an unknown operation, another api-version, a request body
that breaks the schema or sends unknown or read-only properties. The test also checks which requests carry the
user-context token. It signs in with the test SDK's fake account, so nothing reaches Azure.

The test runs only when COMMVAULT_SPEC_DIR is the folder of the API version that the extension uses, for example
`<azure-rest-api-specs>/specification/liftrcommvault/resource-manager/Commvault.ContentStore/stable/2026-09-30`.
"""

import glob
import io
import json
import os
import re
import shlex
import unittest
from contextlib import redirect_stderr
from unittest import mock

from azure.cli.testsdk.patches import (patch_load_cached_subscriptions, patch_long_run_operation_delay,
                                       patch_retrieve_token_for_user)

SPEC_DIR_VARIABLE = 'COMMVAULT_SPEC_DIR'
AAZ_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                       'aaz', 'latest', 'commvault')
COMMANDS_WITHOUT_TOKEN = ['commvault cloud-account create']

# invocations of the commands that have no example
EXTRA_INVOCATIONS = [
    'az commvault cloud-account wait -g rg-commvault-demo -n contoso-commvault --created',
    'az commvault cloud-account plan wait -g rg-commvault-demo --cloud-account-name contoso-commvault '
    '-n plan-daily --created',
    'az commvault cloud-account storage wait -g rg-commvault-demo --cloud-account-name contoso-commvault '
    '-n storage-hot --created',
    'az commvault cloud-account protection-group wait -g rg-commvault-demo --cloud-account-name contoso-commvault '
    '-n pg-prod-vms --created',
]


def _invocations():
    """Return `(command, arguments)` for every example of the generated commands and the extra invocations."""
    commands, invocations = [], []
    for path in sorted(glob.glob(os.path.join(AAZ_DIR, '**', '_*.py'), recursive=True)):
        with open(path, encoding='utf-8') as file:
            source = file.read()
        name = re.search(r'@register_command\(\s*"([^"]+)"', source)
        if name:
            commands.append(name.group(1))
            invocations += [(name.group(1), shlex.split(example)[1:])
                            for example in re.findall(r':example: [^\n]+\n\s+(az [^\n]+)', source)]
    for line in EXTRA_INVOCATIONS:
        arguments = shlex.split(line)[1:]
        invocations.append((next(c for c in commands if arguments[:len(c.split())] == c.split()), arguments))
    return commands, invocations


@unittest.skipUnless(os.environ.get(SPEC_DIR_VARIABLE), f'{SPEC_DIR_VARIABLE} is not set')
class CommvaultMockArmTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        try:
            from azext_commvault.tests.latest._mock_arm import MockArm
        except ImportError as ex:
            raise unittest.SkipTest(f'the mock needs jsonschema: {ex}')
        swagger_path = os.path.join(os.environ[SPEC_DIR_VARIABLE], 'commvault.json')
        with open(swagger_path, encoding='utf-8') as file:
            api_version = json.load(file)['info']['version']
        cls.arm = MockArm(swagger_path, api_version)
        cls.arm.start()
        cls.addClassCleanup(cls.arm.stop)

    def setUp(self):
        patch_load_cached_subscriptions(self)
        patch_retrieve_token_for_user(self)
        patch_long_run_operation_delay(self)
        # azure-core sends bearer tokens over https only, the mock is local and the token is fake
        https_patch = mock.patch('azure.cli.core.aaz._http_policy.AAZBearerTokenCredentialPolicy._enforce_https',
                                 staticmethod(lambda *_, **__: None))
        https_patch.start()
        self.addCleanup(https_patch.stop)

    def _invoke(self, arguments):
        from azure.cli.core import get_default_cli
        cli = get_default_cli()
        cli.cloud.endpoints.resource_manager = self.arm.url + '/'
        self.arm.reset()
        output, errors = io.StringIO(), io.StringIO()
        try:
            with redirect_stderr(errors):
                code = cli.invoke(arguments + ['--only-show-errors', '-o', 'json'], out_file=output)
        except SystemExit as ex:
            code = ex.code
        return code, errors.getvalue(), list(self.arm.requests)

    def test_commvault_commands_follow_the_specification(self):
        commands, invocations = _invocations()
        self.assertEqual(sorted(set(commands) - {command for command, _ in invocations}), [],
                         'commands without an example or extra invocation')
        for command, arguments in invocations:
            if command.endswith(' delete'):
                arguments.append('--yes')
            with self.subTest(invocation=' '.join(arguments)):
                code, errors, requests = self._invoke(arguments)
                self.assertEqual(code, 0, errors)
                self.assertTrue(requests, 'the command sent no request')
                for request in requests:
                    request_name = f"{request['method']} {request['path']} ({request['operation']})"
                    self.assertEqual(request['problems'], [], request_name)
                    self.assertEqual(request['user_context_token'], command not in COMMANDS_WITHOUT_TOKEN,
                                     f'{request_name}: user-context token sent')
