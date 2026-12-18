# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import json
import unittest
from unittest import mock

from azure.cli.core import get_default_cli
from azure.cli.core.aaz._command_ctx import AAZCommandCtx
from azure.cli.core.azclierror import AzureResponseError

from azext_workload_orchestration.aaz.latest.workload_orchestration.target._create import Create
from azext_workload_orchestration.aaz.latest.workload_orchestration.target._delete import Delete
from azext_workload_orchestration.common import machine_rbac

SUB = "00000000-0000-0000-0000-000000000000"
RG_ID = f"/subscriptions/{SUB}/resourceGroups/test-rg"
TARGET_ID = RG_ID + "/providers/Microsoft.Edge/targets/test-target"
MACHINE_ID = RG_ID + "/providers/Microsoft.HybridCompute/machines/test-machine"
PRINCIPAL = "11111111-1111-1111-1111-111111111111"
CONTRIBUTOR = "b24988ac-6180-42a0-ab88-20f7382dd24c"


class _HttpError(Exception):
    def __init__(self, status_code, message):
        super().__init__(message)
        self.response = mock.Mock(status_code=status_code)


def _response(payload):
    return mock.Mock(json=mock.Mock(return_value=payload))


class MachineRbacTest(unittest.TestCase):

    def setUp(self):
        self.cli_ctx = get_default_cli()
        sleep_patch = mock.patch.object(machine_rbac.time, "sleep")
        sleep_patch.start()
        self.addCleanup(sleep_patch.stop)
        request_patch = mock.patch.object(machine_rbac, "send_raw_request")
        self.send = request_patch.start()
        self.addCleanup(request_patch.stop)

    def test_assignment_name_matches_rp(self):
        # Value computed by the RP's MachineRoleAssignmentFactory (.NET Guid over SHA-256).
        self.assertEqual(
            machine_rbac.role_assignment_name(TARGET_ID, PRINCIPAL, CONTRIBUTOR),
            "ad884f8d-26f7-41d8-9752-c0dd3f554c28")

    def test_assign_role_puts_deterministic_assignment(self):
        machine_rbac.assign_role(self.cli_ctx, TARGET_ID, PRINCIPAL, CONTRIBUTOR)

        method, url = self.send.call_args.args[1:3]
        body = json.loads(self.send.call_args.kwargs["body"])["properties"]
        self.assertEqual(method, "PUT")
        self.assertIn(f"{TARGET_ID}/providers/Microsoft.Authorization/roleAssignments/"
                      "ad884f8d-26f7-41d8-9752-c0dd3f554c28?", url)
        self.assertEqual(body["principalId"], PRINCIPAL)
        self.assertEqual(body["principalType"], "ServicePrincipal")
        self.assertEqual(body["roleDefinitionId"],
                         f"/subscriptions/{SUB}/providers/Microsoft.Authorization/roleDefinitions/{CONTRIBUTOR}")

    def test_assign_role_treats_existing_assignment_as_success(self):
        self.send.side_effect = _HttpError(409, "(RoleAssignmentExists) The role assignment already exists.")

        machine_rbac.assign_role(self.cli_ctx, TARGET_ID, PRINCIPAL, CONTRIBUTOR)

        self.assertEqual(self.send.call_count, 1)

    def test_assign_role_retries_until_scope_is_visible(self):
        self.send.side_effect = [_HttpError(404, "(ResourceNotFound) not found"), None]

        machine_rbac.assign_role(self.cli_ctx, TARGET_ID, PRINCIPAL, CONTRIBUTOR)

        self.assertEqual(self.send.call_count, 2)

    def test_assign_role_fails_fast_when_caller_is_denied(self):
        self.send.side_effect = _HttpError(403, "(AuthorizationFailed) roleAssignments/write")

        with self.assertRaisesRegex(AzureResponseError, "roleAssignments/write"):
            machine_rbac.assign_role(self.cli_ctx, TARGET_ID, PRINCIPAL, CONTRIBUTOR)
        self.assertEqual(self.send.call_count, 1)

    def test_find_target_role_assignments_keeps_only_target_scope_role(self):
        own = TARGET_ID + "/providers/Microsoft.Authorization/roleAssignments/a"
        role = f"/subscriptions/{SUB}/providers/Microsoft.Authorization/roleDefinitions/{CONTRIBUTOR}"
        self.send.side_effect = [
            _response({"properties": {"targetLocation": {"name": MACHINE_ID, "type": "ArcMachine"}}}),
            _response({"identity": {"principalId": PRINCIPAL}}),
            _response({"value": [
                {"id": own, "properties": {"scope": TARGET_ID.lower(), "roleDefinitionId": role}},
                {"id": "inherited", "properties": {"scope": f"/subscriptions/{SUB}", "roleDefinitionId": role}},
                {"id": "other-role", "properties": {"scope": TARGET_ID, "roleDefinitionId": role[:-1] + "0"}},
            ]}),
        ]

        self.assertEqual(machine_rbac.find_target_role_assignments(self.cli_ctx, TARGET_ID), [own])

    def test_find_target_role_assignments_skips_targets_without_machine(self):
        self.send.return_value = _response({"properties": {}})

        self.assertEqual(machine_rbac.find_target_role_assignments(self.cli_ctx, TARGET_ID), [])
        self.assertEqual(self.send.call_count, 1)


class TargetCommandRbacTest(unittest.TestCase):

    def setUp(self):
        self.cli_ctx = get_default_cli()
        client_patch = mock.patch.object(AAZCommandCtx, "get_http_client")
        client_patch.start()
        self.addCleanup(client_patch.stop)

    def _context(self, command_type, arguments):
        context = AAZCommandCtx(self.cli_ctx, command_type.get_arguments_schema(), arguments)
        context.format_args()
        context._subscription_id = SUB
        return context

    def _create(self, **arguments):
        command = Create(cli_ctx=self.cli_ctx)
        command.ctx = self._context(Create, dict({
            "resource_group": "test-rg",
            "target_name": "test-target",
            "location": "eastus",
            "capabilities": ["test"],
            "context_id": RG_ID + "/providers/Microsoft.Edge/contexts/test-context",
            "description": "d",
            "display_name": "d",
            "hierarchy_level": "line",
            "target_specification": {},
        }, **arguments))
        return command

    @mock.patch.object(machine_rbac, "grant_subscription_role")
    @mock.patch.object(machine_rbac, "get_machine_principal_id", return_value=PRINCIPAL)
    def test_create_grants_subscription_role_before_put(self, _, grant_subscription):
        command = self._create(target_location={"name": MACHINE_ID, "type": "ArcMachine"})

        command.pre_operations()

        grant_subscription.assert_called_once_with(self.cli_ctx, f"/subscriptions/{SUB}", PRINCIPAL)
        self.assertEqual(command._machine_principal_id, PRINCIPAL)

    @mock.patch.object(machine_rbac, "get_machine_principal_id")
    def test_create_without_machine_location_skips_rbac(self, get_principal):
        command = self._create()

        command.pre_operations()

        get_principal.assert_not_called()

    def test_create_grants_target_role_before_polling(self):
        calls = mock.Mock()
        operation = Create.TargetsCreateOrUpdate(ctx=self._create().ctx)
        operation.machine_principal_id = PRINCIPAL
        operation.client.send_request.return_value.http_response.status_code = 202
        operation.client.format_url.return_value = "https://management.azure.com" + TARGET_ID
        operation.client.build_lro_polling.side_effect = lambda *a, **k: calls.poll()

        with mock.patch.object(machine_rbac, "grant_target_role",
                               side_effect=lambda *a: calls.grant(*a[1:])):
            operation()

        self.assertEqual(calls.mock_calls, [mock.call.grant(TARGET_ID, PRINCIPAL), mock.call.poll()])

    def test_delete_removes_target_grant_after_delete(self):
        command = Delete(cli_ctx=self.cli_ctx)
        command.ctx = self._context(Delete, {"resource_group": "test-rg", "target_name": "test-target"})
        command.ctx.get_http_client().format_url.return_value = "https://management.azure.com" + TARGET_ID
        with mock.patch.object(machine_rbac, "find_target_role_assignments", return_value=["a"]) as find, \
                mock.patch.object(machine_rbac, "remove_role_assignments") as remove:
            command.pre_operations()
            remove.assert_not_called()
            command.post_operations()

        find.assert_called_once_with(self.cli_ctx, TARGET_ID)
        remove.assert_called_once_with(self.cli_ctx, ["a"])
