# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import base64
import json
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock, patch

from requests import Response
from requests.exceptions import Timeout
from azure.core import PipelineClient
from azure.core.pipeline.policies import ContentDecodePolicy
from azure.cli.core import get_default_cli
from azure.cli.core.azclierror import (
    AzureResponseError, HTTPError, InvalidArgumentValueError,
)

from azext_aigateway import COMMAND_LOADER_CLS
from azext_aigateway._rp import (
    CHILD_READS, GatewayRootClient, _DefaultStr, _parse_create_child_id,
    capture_gateway_target, gateway_id, resolve_target,
    generated_route, route_command, wait_for_new_root,
)
from azext_aigateway.custom import List


NEW = "/subscriptions/sub/resourceGroups/rg/providers/Microsoft.ApiManagement/aigateways/gateway"
OLD = NEW.replace("/aigateways/", "/service/")
SUBNET = (
    "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-network/providers/"
    "Microsoft.Network/virtualNetworks/vnet/subnets/integration"
)


def response(status=200, body=None, headers=None):
    result = Response()
    result.status_code = status
    result._content = json.dumps(body).encode() if body is not None else b""
    result.headers.update(headers or {})
    return result


def resource(state="Active"):
    return {
        "id": NEW, "name": "gateway", "type": "Microsoft.ApiManagement/aigateways",
        "properties": {"provisioningState": state, "frontend": {"defaultHostname": "actual.example"}},
    }


def not_found():
    return HTTPError("not found", response(404))


class RootProtocolTests(unittest.TestCase):
    def setUp(self):
        cli = SimpleNamespace(cloud=SimpleNamespace(
            endpoints=SimpleNamespace(resource_manager="https://management.azure.com/")
        ))
        self.client = GatewayRootClient(cli, NEW)

    @patch("azext_aigateway._rp.send_raw_request")
    def test_conditional_create_uses_exact_id_version_and_json(self, request):
        request.side_effect = [response(201), response(body=resource())]
        self.assertEqual(NEW, self.client.create({"sku": {"name": "AIGateway", "capacity": 1}})["id"])
        args = request.call_args_list[0]
        self.assertEqual("PUT", args.args[1])
        self.assertEqual("https://management.azure.com" + NEW + "?api-version=2026-11-01", args.args[2])
        self.assertEqual(["If-None-Match=*"], args.kwargs["headers"])
        self.assertEqual({"sku": {"name": "AIGateway", "capacity": 1}}, json.loads(args.kwargs["body"]))

    @patch("azext_aigateway._rp.send_raw_request")
    def test_no_wait_sends_one_put_only(self, request):
        request.return_value = response(202)
        self.assertIsNone(self.client.create({}, no_wait=True))
        request.assert_called_once()

    @patch("azext_aigateway._rp.send_raw_request")
    def test_rejected_create_does_not_retry_or_rollback(self, request):
        error = HTTPError("conflict", response(412))
        request.side_effect = error
        with self.assertRaises(HTTPError):
            self.client.create({})
        request.assert_called_once()

    @patch("azext_aigateway._rp.send_raw_request")
    def test_unknown_delivery_is_not_success_or_rollback(self, request):
        request.side_effect = Timeout()
        with self.assertRaisesRegex(AzureResponseError, "delivery is unconfirmed"):
            self.client.create({})
        request.assert_called_once()

    @patch("azext_aigateway._rp.send_raw_request")
    def test_create_preserves_definitive_failure_and_tracking_error_messages(self, request):
        for state in ("Failed", "Canceled", "Cancelled"):
            with self.subTest(state=state):
                failed = resource(state)
                failed["error"] = {"message": "Provisioning was rejected."}
                request.side_effect = [response(201), response(body=failed)]
                with self.assertRaises(AzureResponseError) as error:
                    self.client.create({})
                self.assertIn(state, str(error.exception))
                self.assertIn("Provisioning was rejected.", str(error.exception))
                self.assertNotIn("unconfirmed", str(error.exception))
        request.side_effect = [response(202, headers={"Location": "https://evil.example/op"})]
        with self.assertRaisesRegex(AzureResponseError, "unexpected origin"):
            self.client.create({})
        request.side_effect = [response(201, body=resource("Failed"))]
        with self.assertRaisesRegex(AzureResponseError, "state Failed"):
            self.client.create({})

    @patch("azext_aigateway._rp.time.sleep")
    @patch("azext_aigateway._rp.send_raw_request")
    def test_delete_tracks_disappearance_of_previously_failed_gateway(self, request, sleep):
        request.side_effect = [
            response(202), response(body=resource("Failed")), not_found(),
        ]
        self.assertIsNone(self.client.delete())
        self.assertEqual(["DELETE", "GET", "GET"], [call.args[1] for call in request.call_args_list])

    @patch("azext_aigateway._rp.send_raw_request")
    def test_no_header_delete_tracks_disappearance(self, request):
        request.side_effect = [response(202), not_found()]
        self.assertIsNone(self.client.delete())
        self.assertEqual(["DELETE", "GET"], [call.args[1] for call in request.call_args_list])

    @patch("azext_aigateway._rp.send_raw_request")
    def test_location_delete_empty_completion(self, request):
        request.side_effect = [response(202, headers={"Location": "/operation?api-version=own"}), response(204)]
        self.client.delete()
        self.assertEqual("https://management.azure.com/operation?api-version=own", request.call_args.args[2])

    @patch("azext_aigateway._rp.send_raw_request")
    def test_async_failure_and_foreign_origin_are_errors(self, request):
        request.return_value = response(body={"status": "Failed"})
        with self.assertRaisesRegex(AzureResponseError, "Failed"):
            self.client.poll(response=response(202, headers={"Azure-AsyncOperation": "/operation"}))
        request.reset_mock()
        with self.assertRaisesRegex(AzureResponseError, "origin"):
            self.client.poll(response=response(202, headers={"Location": "https://evil.example/operation"}))
        request.assert_not_called()

    @patch("azext_aigateway._rp.time.sleep")
    @patch("azext_aigateway._rp.send_raw_request")
    def test_retry_after_and_both_success_states(self, request, sleep):
        request.side_effect = [response(body=resource("Creating")), response(body=resource("Succeeded"))]
        self.client.poll(response=response(202, headers={"Retry-After": "7"}))
        sleep.assert_called_once_with(7)
        for state in ("Canceled", "Cancelled"):
            with self.assertRaises(AzureResponseError):
                self.client._check_state(state)

    @patch("azext_aigateway._rp.send_raw_request")
    def test_timeout_is_failure(self, request):
        request.return_value = response(body=resource("Creating"))
        with self.assertRaisesRegex(AzureResponseError, "timed out"):
            self.client.poll(timeout=0)

    @patch("azext_aigateway._rp.time.sleep")
    @patch("azext_aigateway._rp.send_raw_request")
    def test_inflight_async_operation_does_not_complete_from_stale_active_root(self, request, sleep):
        request.side_effect = [
            response(body={"status": "InProgress"}),
            response(body={"status": "Succeeded"}),
            response(body=resource()),
        ]
        self.client.poll(response=response(202, headers={"Azure-AsyncOperation": "/operation"}))
        self.assertEqual("/operation?api-version=2026-11-01",
                         request.call_args_list[1].args[2].removeprefix("https://management.azure.com"))
        sleep.assert_called_once()

    def test_invalid_ids_are_not_gateway_context(self):
        for value in (NEW + "?bad=1", "https://management.azure.com" + NEW, NEW.replace("aigateways", "connectorGateways")):
            with self.assertRaises(InvalidArgumentValueError):
                gateway_id(value)

    def test_direct_create_child_ids_derive_exact_names(self):
        cases = {
            "aigateway model-provider create": (
                NEW + "/workspaces/default/modelProviders/provider-a",
                {"provider_name": "provider-a"},
            ),
            "aigateway model create": (
                NEW + "/workspaces/default/modelProviders/provider-a/models/model-a",
                {"provider_name": "provider-a", "model_name": "model-a"},
            ),
            "aigateway model-alias create": (
                NEW + "/workspaces/default/aliases/alias-a",
                {"alias_name": "alias-a"},
            ),
            "aigateway mcp create": (
                NEW + "/workspaces/default/toolServers/tool-a",
                {"tool_server_name": "tool-a"},
            ),
            "aigateway api-key create": (
                NEW + "/apiKeys/key-a",
                {"api_key_name": "key-a"},
            ),
            "aigateway telemetry-exporter create": (
                NEW + "/workspaces/default/telemetryExporters/exporter-a",
                {"telemetry_exporter_name": "exporter-a"},
            ),
        }
        for command, (resource_id, expected) in cases.items():
            with self.subTest(command=command):
                self.assertEqual(
                    (NEW, expected),
                    _parse_create_child_id(command, [resource_id]),
                )


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.cli = get_default_cli()
        self.table = COMMAND_LOADER_CLS(cli_ctx=self.cli).load_command_table(["aigateway"])
        self.args = {"subscription": "sub", "resource_group": "rg", "gateway_name": "gateway"}
        self.create_args = {
            **self.args,
            "publisher_email": "noreply@aigateway.azure.com",
            "publisher_name": "AI Gateway Administrator",
        }

    def test_gateway_id_ignores_configured_name_and_group_defaults(self):
        command = self.table["aigateway model-provider list"]
        with (
            patch("azext_aigateway._rp.read_child", return_value=[]) as read,
            patch.object(GatewayRootClient, "get") as parent_get,
        ):
            result = route_command(
                command,
                Mock(),
                {
                    "subscription": "sub",
                    "gateway_id": NEW,
                    "gateway_name": _DefaultStr("configured-gateway"),
                    "resource_group": _DefaultStr("configured-group"),
                },
            )
        self.assertEqual([], result)
        read.assert_called_once()
        parent_get.assert_not_called()

    @patch("azext_aigateway._rp.GatewayRootClient.get")
    @patch("azext_aigateway._rp.GatewayRootClient.request")
    def test_tag_updates_use_narrow_typed_patch_and_authoritative_readback(self, request, get):
        tagged = {**resource(), "tags": {"env": "test"}}
        get.return_value = tagged
        request.return_value = response(200, tagged)
        args = {**self.args, "gateway_resource_id": NEW, "tags": {"env": "test"}}
        self.assertEqual(tagged, route_command(self.table["aigateway update"], Mock(), args))
        self.assertEqual({"type": "Microsoft.ApiManagement/aigateways", "tags": {"env": "test"}},
                         request.call_args.kwargs["body"])
        request.return_value = response(200)
        self.assertEqual(tagged, route_command(self.table["aigateway update"], Mock(), args))
        with patch("azext_aigateway._rp.GatewayRootClient.poll", return_value=tagged) as poll:
            request.return_value = response(202)
            self.assertEqual(tagged, route_command(self.table["aigateway update"], Mock(), args))
            poll.assert_called_once()
        request.reset_mock()
        with self.assertRaisesRegex(InvalidArgumentValueError, "Location and publisher"):
            route_command(self.table["aigateway update"], Mock(), {**args, "publisher_name": "legacy"})
        request.assert_not_called()

    @patch("azext_aigateway._rp.GatewayRootClient.request")
    def test_sku_update_patches_the_new_gateway_and_reads_back(self, request):
        consumption = {**resource(), "sku": {"name": "Consumption"}}
        request.return_value = response(200, consumption)
        result = route_command(self.table["aigateway update"], Mock(), {
            **self.args, "gateway_resource_id": NEW, "gateway_sku": "Consumption",
        })
        self.assertEqual(consumption, result)
        self.assertEqual({
            "type": "Microsoft.ApiManagement/aigateways",
            "sku": {"name": "Consumption"},
        }, request.call_args.kwargs["body"])
        self.assertEqual("PATCH", request.call_args.args[0])

    @patch("azext_aigateway._rp.GatewayRootClient.get")
    def test_invalid_policy_arguments_precede_even_named_gateway_discovery(self, get):
        with self.assertRaisesRegex(InvalidArgumentValueError, "positive integer"):
            self.table["aigateway model policy set-token-limit"]({
                **self.args, "provider_name": "p", "model_name": "m", "token_limit": 0,
            })
        get.assert_not_called()

    def test_policy_table_renders_array_counter_key_without_changing_json(self):
        from azext_aigateway.custom import TABLE_TRANSFORMERS

        policies = [{"type": "tokenLimit", "count": 10, "counterKey": ["identity", "ipAddress"]}]
        result = TABLE_TRANSFORMERS["aigateway model policy list"](policies)
        self.assertEqual("identity, ipAddress", result[0]["CounterKey"])
        self.assertEqual(["identity", "ipAddress"], policies[0]["counterKey"])

    def test_explicit_new_pec_and_network_edits_are_captured_for_routing(self):
        for command in (
            "aigateway network update",
            "aigateway network private-endpoint-connection list",
            "aigateway network private-endpoint-connection show",
            "aigateway network private-endpoint-connection approve",
            "aigateway network private-endpoint-connection reject",
            "aigateway network private-endpoint-connection delete",
            "aigateway network private-endpoint-connection wait",
        ):
            namespace = SimpleNamespace(_ids=[NEW])
            with patch("azext_aigateway._rp.send_raw_request") as request:
                capture_gateway_target(None, command, namespace)
                request.assert_not_called()
            self.assertEqual([NEW], namespace.gateway_resource_id)

    def test_legacy_selection_is_retained_in_namespace(self):
        namespace = SimpleNamespace(_ids=[OLD])
        capture_gateway_target(None, "aigateway network update", namespace)
        self.assertEqual([OLD], namespace.gateway_resource_id)

    @patch("azext_aigateway._rp.GatewayRootClient.get")
    def test_name_lookup_prefers_new_resource_provider(self, get):
        get.return_value = resource()
        target = resolve_target(self.table["aigateway show"], dict(self.args))
        self.assertEqual(NEW, target.resource_id)
        get.assert_called_once()

    @patch("azext_aigateway._rp.GatewayRootClient.get")
    def test_denied_new_resource_read_does_not_fall_back_to_legacy(self, get):
        get.side_effect = HTTPError("denied", response(403))
        with self.assertRaises(HTTPError):
            resolve_target(self.table["aigateway show"], dict(self.args))
        get.assert_called_once()

    @patch("azext_aigateway._rp.GatewayRootClient.get", autospec=True)
    def test_name_lookup_falls_back_to_legacy_only_after_new_family_404(self, get):
        get.side_effect = [not_found(), resource()]
        target = resolve_target(self.table["aigateway show"], dict(self.args))
        self.assertEqual(OLD, target.resource_id)
        self.assertEqual(
            [NEW, OLD],
            [call.args[0].resource_id for call in get.call_args_list],
        )

    def test_explicit_legacy_uses_original_handler(self):
        handler = Mock(return_value={"legacy": True})
        args = {**self.args, "gateway_resource_id": OLD}
        with patch("azext_aigateway._rp.send_raw_request") as request:
            self.assertEqual({"legacy": True}, route_command(self.table["aigateway show"], handler, args))
            request.assert_not_called()
        handler.assert_called_once_with(args)

    def test_sku_updates_are_rejected_for_legacy_service_gateways(self):
        handler = Mock()
        with self.assertRaisesRegex(InvalidArgumentValueError, "only for new-RP"):
            route_command(self.table["aigateway update"], handler, {
                **self.args, "gateway_resource_id": OLD, "gateway_sku": "Consumption",
            })
        handler.assert_not_called()

    @patch("azext_aigateway._rp.GatewayRootClient.request")
    @patch("azext_aigateway._rp.GatewayRootClient.get")
    def test_name_selected_new_network_update_validates_and_patches_new_rp(self, get, request):
        get.return_value = resource()
        handler = Mock()
        with self.assertRaisesRegex(InvalidArgumentValueError, "complete Microsoft.Network subnet ARM ID"):
            route_command(self.table["aigateway network update"], handler, {
                **self.args, "subnet": "/subnet",
            })
        request.assert_not_called()
        handler.assert_not_called()

        updated = {
            **resource(),
            "properties": {
                "provisioningState": "Active",
                "publicNetworkAccess": "Disabled",
                "backend": {"subnet": {"id": SUBNET.strip()}},
            },
        }
        request.return_value = response(200, updated)
        result = route_command(self.table["aigateway network update"], handler, {
            **self.args, "subnet": SUBNET.strip(), "public_network_access": "Disabled",
        })
        expected_network = {
            "publicNetworkAccess": "Disabled",
            "backend": {"subnet": {"id": SUBNET.strip()}},
            "provisioningState": "Active",
        }
        self.assertEqual(expected_network, result)
        self.assertEqual(
            {
                "type": "Microsoft.ApiManagement/aigateways",
                "properties": {
                    "publicNetworkAccess": "Disabled",
                    "backend": {"subnet": {"id": SUBNET.strip()}},
                },
            },
            request.call_args.kwargs["body"],
        )
        handler.assert_not_called()

        op_url = (
            "https://management.azure.com/subscriptions/00000000-0000-0000-0000-000000000000"
            "/providers/Microsoft.ApiManagement/locations/eastus2/operationStatuses/op-1"
            "?api-version=2025-09-01-preview"
        )
        request.side_effect = [
            response(202, {"properties": {"provisioningState": "Updating"}}, {
                "Operation-Location": op_url, "Retry-After": "1",
            }),
            response(200, {"status": "Succeeded"}),
        ]
        get.return_value = updated
        with patch("azext_aigateway._rp.time.sleep"):
            polled = route_command(self.table["aigateway network update"], handler, {
                **self.args, "public_network_access": "Disabled",
            })
        self.assertEqual(expected_network, polled)
        self.assertEqual(op_url, request.call_args_list[-1].kwargs["path"])

    @patch("azext_aigateway._rp.GatewayRootClient.get")
    def test_explicit_network_show_reads_backend_without_invented_pna(self, get):
        get.return_value = {"properties": {"backend": {"subnet": {"id": "/real/subnet"}}, "provisioningState": "Active"}}
        result = route_command(self.table["aigateway network show"], Mock(), {
            **self.args, "gateway_resource_id": NEW,
        })
        self.assertIsNone(result["publicNetworkAccess"])
        self.assertEqual("/real/subnet", result["backend"]["subnet"]["id"])

        for disabled_props in (
            {"backend": {"subnet": None}, "provisioningState": "Succeeded"},
            {"backend": None, "provisioningState": "Succeeded"},
        ):
            get.return_value = {"properties": disabled_props}
            result = route_command(self.table["aigateway network show"], Mock(), {
                **self.args, "gateway_resource_id": NEW,
            })
            self.assertIsNone(result["backend"]["subnet"])

    @patch("azext_aigateway._rp.GatewayRootClient.create")
    def test_root_create_omits_sku_by_default_and_preserves_identity_tags(self, create):
        create.return_value = resource()
        route_command(self.table["aigateway create"], Mock(), {
            **self.create_args, "location": "eastus2", "mi_system_assigned": "true",
            "tags": {"owner": "platform"}, "no_wait": True,
        })
        self.assertEqual({
            "type": "Microsoft.ApiManagement/aigateways", "location": "eastus2",
            "identity": {"type": "SystemAssigned"}, "tags": {"owner": "platform"},
            "properties": {"publicNetworkAccess": "Enabled"},
        }, create.call_args.args[0])
        self.assertTrue(create.call_args.kwargs["no_wait"])

    @patch("azext_aigateway._rp.GatewayRootClient.create")
    def test_root_create_supports_user_assigned_managed_identities(self, create):
        create.return_value = resource()
        uami = "/subscriptions/sub/resourceGroups/rg/providers/Microsoft.ManagedIdentity/userAssignedIdentities/u1"
        route_command(self.table["aigateway create"], Mock(), {
            **self.create_args, "location": "eastus2", "mi_user_assigned": [uami],
        })
        self.assertEqual(
            {"type": "UserAssigned", "userAssignedIdentities": {uami: {}}},
            create.call_args.args[0]["identity"],
        )

    @patch("azext_aigateway._rp.GatewayRootClient.create")
    def test_root_create_maps_trimmed_subnet_to_backend_subnet_id(self, create):
        create.return_value = resource()
        subnet = SUBNET.strip()
        route_command(self.table["aigateway create"], Mock(), {
            **self.create_args, "location": "eastus2", "subnet": f"  {subnet}\n",
        })
        self.assertEqual(
            {"publicNetworkAccess": "Enabled", "backend": {"subnet": {"id": subnet}}},
            create.call_args.args[0]["properties"],
        )

    @patch("azext_aigateway._rp.GatewayRootClient.create")
    def test_invalid_subnet_stops_before_create(self, create):
        for value in ("", "   ", "/subnet", SUBNET + "/extra"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(InvalidArgumentValueError, "subnet ARM ID"):
                    route_command(self.table["aigateway create"], Mock(), {
                        **self.create_args, "location": "eastus2", "subnet": value,
                    })
        create.assert_not_called()

    def test_legacy_create_rejects_subnet_instead_of_dropping_it(self):
        handler = Mock()
        with self.assertRaisesRegex(InvalidArgumentValueError, "supported only for new-RP"):
            route_command(self.table["aigateway create"], handler, {
                **self.create_args, "gateway_name": OLD, "location": "eastus2", "subnet": SUBNET,
            })
        with self.assertRaisesRegex(InvalidArgumentValueError, "--sku at creation is supported only for new-RP"):
            route_command(self.table["aigateway create"], handler, {
                **self.create_args, "gateway_name": OLD, "location": "eastus2", "gateway_sku": "Consumption",
            })
        handler.assert_not_called()

    @patch("azext_aigateway._rp.GatewayRootClient.create")
    def test_nondefault_publishers_are_not_ignored(self, create):
        with self.assertRaisesRegex(InvalidArgumentValueError, "Publisher"):
            route_command(self.table["aigateway create"], Mock(), {
                **self.create_args, "location": "eastus2", "publisher_name": "Custom",
            })
        create.assert_not_called()

    def test_legacy_create_can_be_explicit_without_new_flag(self):
        handler = Mock(return_value={"legacy": True})
        result = route_command(self.table["aigateway create"], handler, {
            **self.create_args, "gateway_name": OLD, "location": "eastus2",
        })
        self.assertEqual({"legacy": True}, result)
        self.assertEqual("gateway", handler.call_args.args[0]["gateway_name"])
        self.assertEqual("sub", handler.call_args.args[0]["subscription"])

    @patch("azext_aigateway._rp.GatewayRootClient.get")
    def test_wait_accepts_active_without_rewriting_custom_query(self, get):
        get.return_value = resource()
        for condition in ({"updated": True}, {"custom": "properties.provisioningState == 'Active'"}):
            self.assertTrue(wait_for_new_root(self.table["aigateway wait"], {
                **self.args, "gateway_resource_id": NEW, "timeout": 1, "interval": 1,
                **condition,
            }))

    @patch("azext_aigateway._rp.GatewayRootClient.request")
    @patch("azext_aigateway._rp.GatewayRootClient.get")
    def test_identity_remove_uses_targeted_nulls_and_keeps_other_uamis(self, get, request):
        current = resource()
        current["identity"] = {
            "type": "SystemAssigned, UserAssigned",
            "userAssignedIdentities": {"/identity/keep": {}, "/identity/remove": {}},
        }
        get.return_value = current
        updated = deepcopy(current)
        del updated["identity"]["userAssignedIdentities"]["/identity/remove"]
        request.return_value = response(body=updated)
        result = route_command(self.table["aigateway identity remove"], Mock(), {
            **self.args, "gateway_resource_id": NEW,
            "mi_user_assigned": ["/identity/remove"],
        })
        self.assertEqual({"/identity/keep": {}}, result["userAssignedIdentities"])
        self.assertEqual({
            "type": "Microsoft.ApiManagement/aigateways",
            "identity": {
                "type": "SystemAssigned, UserAssigned",
                "userAssignedIdentities": {"/identity/remove": None},
            },
        }, request.call_args.kwargs["body"])

    @patch("azext_aigateway._rp.GatewayRootClient.request")
    @patch("azext_aigateway._rp.GatewayRootClient.get")
    def test_identity_enable_preserves_uamis_without_sending_readonly_ids(self, get, request):
        current = resource()
        current["identity"] = {
            "type": "UserAssigned",
            "userAssignedIdentities": {"/identity/keep": {"clientId": "read-only"}},
        }
        get.return_value = current
        request.return_value = response(body=current)
        route_command(self.table["aigateway identity assign"], Mock(), {
            **self.args, "gateway_resource_id": NEW, "mi_system_assigned": "true",
        })
        self.assertEqual({
            "type": "Microsoft.ApiManagement/aigateways",
            "identity": {"type": "SystemAssigned, UserAssigned"},
        }, request.call_args.kwargs["body"])

    @patch("azext_aigateway._rp.GatewayRootClient.request")
    @patch("azext_aigateway._rp.GatewayRootClient.get")
    def test_identity_update_rereads_when_response_omits_identity(self, get, request):
        updated = resource()
        updated["identity"] = {"type": "SystemAssigned"}
        get.side_effect = [resource(), updated]
        request.return_value = response(body=resource())
        result = route_command(self.table["aigateway identity assign"], Mock(), {
            **self.args, "gateway_resource_id": NEW, "mi_system_assigned": "true",
        })
        self.assertEqual({"type": "SystemAssigned"}, result)
        self.assertEqual(2, get.call_count)


class GeneratedRoutingTests(unittest.TestCase):
    def test_runtime_pin_is_central_and_generated_source_stays_2026(self):
        from azext_aigateway._generated_new_rp_routes import OPERATIONS
        from azext_aigateway._rp import (
            API_VERSION,
            LEGACY_API_VERSION,
            PREVIOUS_API_VERSION,
            SOURCE_API_VERSION,
            resolve_api_version,
        )

        self.assertEqual("2026-11-01", API_VERSION)
        self.assertEqual("2025-09-01-preview", LEGACY_API_VERSION)
        self.assertEqual("2025-09-01-preview", PREVIOUS_API_VERSION)
        self.assertEqual("2026-11-01", SOURCE_API_VERSION)
        original = OPERATIONS["AIGateway_Get"]
        operation, _ = generated_route("AIGateway_Get", root_id=NEW)
        self.assertEqual(API_VERSION, operation["api_version"])
        fallback_op, _ = generated_route("AIGateway_Get", root_id=NEW, api_version="2025-09-01-preview")
        self.assertEqual("2025-09-01-preview", fallback_op["api_version"])
        ctx = SimpleNamespace(data={"aigateway_api_version": "2025-09-01-preview"})
        ctx_op, _ = generated_route("AIGateway_Get", root_id=NEW, cli_ctx=ctx)
        self.assertEqual("2025-09-01-preview", ctx_op["api_version"])
        self.assertEqual("2025-09-01-preview", resolve_api_version(ctx))
        self.assertEqual(SOURCE_API_VERSION, original["api_version"])
        with patch.dict(
            OPERATIONS,
            {"AIGateway_Get": {**original, "api_version": "2020-01-01"}},
        ):
            with self.assertRaisesRegex(AzureResponseError, "Missing or invalid generated"):
                generated_route("AIGateway_Get", root_id=NEW)

    def test_generated_child_parameters_are_required_and_escaped(self):
        with self.assertRaisesRegex(InvalidArgumentValueError, "requires providerName"):
            generated_route("AIGatewayModelProvider_Get", root_id=NEW)
        _, path = generated_route(
            "AIGatewayModelProvider_Get", {"providerName": "p/?#"},
            root_id=NEW,
        )
        self.assertEqual(NEW + "/workspaces/default/modelProviders/p%2F%3F%23", path)

    def test_generated_required_headers_are_enforced_without_defaults(self):
        for headers in (None, {"If-None-Match": "wrong"}):
            with self.subTest(headers=headers):
                with self.assertRaisesRegex(InvalidArgumentValueError, "If-None-Match"):
                    generated_route("AIGateway_CreateOrUpdate", root_id=NEW, headers=headers)
        with self.assertRaisesRegex(InvalidArgumentValueError, "If-Match"):
            generated_route("AIGatewayToolServer_Update", {"toolServerName": "t"}, root_id=NEW)
        generated_route(
            "AIGatewayToolServer_Update", {"toolServerName": "t"},
            root_id=NEW, headers={"if-match": '"v1"'},
        )

    def test_generated_route_cannot_substitute_placeholders_inside_selected_root(self):
        with self.assertRaisesRegex(AzureResponseError, "invalid path"):
            generated_route(
                "AIGatewayModelProvider_Get", {"providerName": "other"},
                root_id=NEW.replace("/gateway", "/{providerName}"),
            )


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.cli = get_default_cli()
        self.command = COMMAND_LOADER_CLS(cli_ctx=self.cli).load_command_table(["aigateway"])["aigateway list"]
        self.links = []
        self.client = Mock()
        self.builder = PipelineClient(base_url="https://management.azure.com")
        self.addCleanup(self.builder.close)
        self.client.format_url.side_effect = self.builder.format_url
        self.client._request.side_effect = self.record_request
        self.client.send_request.return_value = ChildReadTests.session({"value": [resource()]})
        self.http = patch("azure.cli.core.aaz._command_ctx.AAZCommandCtx.get_http_client", return_value=self.client)
        self.http.start()
        self.addCleanup(self.http.stop)

    def record_request(self, method, url, query, *unused):
        from urllib.parse import urlencode
        self.links.append(url + "?" + urlencode(query, doseq=True))
        return self.builder._request(method, url, query, *unused)

    def emit(self, operation):
        link = operation.ctx.next_link
        self.links.append(link)
        if not link:
            legacy_id = OLD
            if operation.ctx.args.resource_group:
                legacy_id = OLD.replace("/resourceGroups/rg/", "/resourceGroups/other-rg/")
            value = [{
                **resource(), "id": legacy_id, "sku": {"name": "AIGateway", "capacity": 1},
            }, {
                **resource(), "id": OLD + "-apim", "sku": {"name": "Standard", "capacity": 1},
            }]
        else:
            value = [{
                **resource(), "sku": {"name": "AIGateway", "capacity": 1},
            }]
        operation.ctx.set_var("instance", {"value": value}, schema_builder=operation._build_schema_on_200)

    def test_native_paging_visits_each_family_once(self):
        with patch.object(List.AIGatewayList, "__call__", autospec=True, side_effect=self.emit):
            results = list(self.command({"subscription": "sub"}))
        self.assertEqual([OLD, NEW], [item["id"] for item in results])
        self.assertEqual(2, len(self.links))
        self.assertIn("/aigateways?api-version=2026-11-01", self.links[1])

    def test_resource_group_request_does_not_expand_to_subscription_scope(self):
        identifier = NEW.replace("/resourceGroups/rg/", "/resourceGroups/other-rg/")
        self.client.send_request.return_value = ChildReadTests.session({"value": [{"id": identifier}]})
        with patch.object(List.AIGatewayListByResourceGroup, "__call__", autospec=True, side_effect=self.emit) as legacy:
            with patch.object(GatewayRootClient, "get", autospec=True, return_value={**resource(), "id": identifier}) as typed_get:
                results = list(self.command({"subscription": "sub", "resource_group": "other-rg"}))
        self.assertEqual([OLD.replace("/resourceGroups/rg/", "/resourceGroups/other-rg/"), identifier], [item["id"] for item in results])
        legacy.assert_called_once()
        typed_get.assert_called_once()
        self.assertEqual(identifier, typed_get.call_args.args[0].resource_id)
        call = self.client._request.call_args
        self.assertEqual("https://management.azure.com/subscriptions/sub/resourceGroups/other-rg/resources", call.args[1])
        from azure.cli.core.profiles import ResourceType, get_api_version
        self.assertEqual([get_api_version(self.cli, ResourceType.MGMT_RESOURCE_RESOURCES)], call.args[2]["api-version"])
        self.assertIn("Microsoft.ApiManagement", call.args[2]["$filter"][0])
        self.assertNotIn("/subscriptions/sub/providers/", call.args[1])
        from urllib.parse import parse_qs, urlsplit
        request = self.client.send_request.call_args.kwargs["request"]
        self.assertEqual("/subscriptions/sub/resourceGroups/other-rg/resources", urlsplit(request.url).path)
        self.assertEqual(["resourceType eq 'Microsoft.ApiManagement/aigateways'"], parse_qs(urlsplit(request.url).query)["$filter"])

    def test_foreign_continuation_fails_before_http(self):
        with patch.object(List.AIGatewayList, "__call__") as operation:
            self.command.ctx = SimpleNamespace(
                next_link="https://evil.example/resources",
                args=SimpleNamespace(top=None, skip_token=None, resource_group=None),
            )
            with self.assertRaisesRegex(AzureResponseError, "origin"):
                self.command._execute_operations()
            operation.assert_not_called()

    def test_max_items_and_resume_keep_native_cross_family_token(self):
        next_collection = (
            "https://management.azure.com/subscriptions/sub/providers/"
            "Microsoft.ApiManagement/aigateways?api-version=2025-09-01-preview"
        )
        with patch.object(List.AIGatewayList, "__call__", autospec=True, side_effect=self.emit):
            results = list(self.command({"subscription": "sub", "pagination_limit": 1}))
        self.assertEqual([OLD], [item["id"] for item in results])
        token = base64.b64encode(json.dumps({"next_link": next_collection, "offset": 0}).encode()).decode()
        self.links.clear()
        with patch.object(List.AIGatewayList, "__call__", autospec=True, side_effect=self.emit):
            results = list(self.command({
                "subscription": "sub", "pagination_limit": 1, "pagination_token": token,
            }))
        self.assertEqual([NEW], [item["id"] for item in results])
        self.assertEqual([next_collection], self.links)

    def test_legacy_server_controls_are_not_globally_disabled_or_sent_to_new_family(self):
        with patch.object(List.AIGatewayList, "__call__", autospec=True, side_effect=self.emit) as operation:
            with patch("azext_aigateway.custom.get_logger") as log:
                results = list(self.command({"subscription": "sub", "skip_token": "server-token"}))
            self.assertEqual([OLD], [item["id"] for item in results])
            operation.assert_called_once()
            self.client.send_request.assert_not_called()
            self.assertIn("legacy-only", log.return_value.warning.call_args.args[0])
            query = operation.call_args.args[0].query_parameters
            self.assertEqual("server-token", query["$skipToken"])

        with patch.object(List.AIGatewayList, "__call__", autospec=True, side_effect=self.emit) as operation:
            results = list(self.command({"subscription": "sub", "top": 10}))
        self.assertEqual([OLD, NEW], [item["id"] for item in results])
        self.assertEqual("10", operation.call_args.args[0].query_parameters["$top"])
        with patch.object(List.AIGatewayList, "__call__", autospec=True, side_effect=self.emit):
            limited = list(self.command({"subscription": "sub", "top": 1}))
        self.assertEqual([OLD], [item["id"] for item in limited])

    def test_legacy_rg_server_controls_keep_the_actual_generated_request(self):
        from urllib.parse import parse_qs, urlsplit
        with patch.object(List.AIGatewayListByResourceGroup, "__call__", autospec=True, side_effect=self.emit) as operation:
            with patch("azext_aigateway.custom.get_logger"):
                list(self.command({"subscription": "sub", "resource_group": "rg", "top": 7, "skip_token": "opaque"}))
        request = operation.call_args.args[0].make_request()
        self.assertEqual(
            "/subscriptions/sub/resourceGroups/rg/providers/Microsoft.ApiManagement/service",
            urlsplit(request.url).path,
        )
        self.assertEqual(
            {"api-version": ["2025-09-01-preview"], "$top": ["7"], "$skipToken": ["opaque"]},
            parse_qs(urlsplit(request.url).query),
        )
        self.client.send_request.assert_not_called()

    def test_rg_resume_cannot_switch_to_another_group_inventory(self):
        link = "https://management.azure.com/subscriptions/sub/resourceGroups/other/resources?api-version=2024-11-01"
        token = base64.b64encode(json.dumps({"next_link": link, "offset": 0}).encode()).decode()
        with self.assertRaisesRegex(AzureResponseError, "outside the requested scope"):
            list(self.command({
                "subscription": "sub", "resource_group": "rg", "pagination_limit": 1, "pagination_token": token,
            }))
        self.client.send_request.assert_not_called()

    def test_rg_inventory_does_not_follow_out_of_scope_resource_ids(self):
        self.client.send_request.return_value = ChildReadTests.session({"value": [{
            "id": NEW.replace("/resourceGroups/rg/", "/resourceGroups/other-rg/"),
        }]})
        with patch.object(List.AIGatewayListByResourceGroup, "__call__", autospec=True, side_effect=self.emit):
            with patch.object(GatewayRootClient, "get") as getter:
                with self.assertRaisesRegex(AzureResponseError, "outside the requested scope"):
                    list(self.command({"subscription": "sub", "resource_group": "rg"}))
                getter.assert_not_called()


class ChildReadTests(unittest.TestCase):
    def setUp(self):
        self.cli = get_default_cli()
        self.table = {
            name: COMMAND_LOADER_CLS(cli_ctx=self.cli).load_command_table(name.split())[name]
            for name in CHILD_READS
        }
        self.args = {
            "subscription": "sub", "resource_group": "rg", "gateway_name": "gateway",
            "gateway_resource_id": NEW,
        }
        self.client = Mock()
        builder = PipelineClient(base_url="https://management.azure.com")
        self.addCleanup(builder.close)
        self.client._request.side_effect = builder._request
        self.client.format_url.side_effect = lambda path: "https://management.azure.com" + path
        client = patch(
            "azure.cli.core.aaz._command_ctx.AAZCommandCtx.get_http_client",
            return_value=self.client,
        )
        client.start()
        self.addCleanup(client.stop)

    @staticmethod
    def session(body, status=200):
        return SimpleNamespace(
            http_response=response(status, body),
            context={ContentDecodePolicy.CONTEXT_NAME: body},
        )

    def test_two_provider_discovery_anchors_ids_and_redacts_authentication(self):
        providers = [{
            "id": OLD + f"/workspaces/default/modelProviders/{name}",
            "name": name,
            "properties": {
                "kind": "Foundry",
                "foundry": {"authentication": {"apiKey": {"value": "not-a-real-secret"}}},
                "unknown": {"retained": True},
            },
        } for name in ("foundry-a", "foundry-b")]
        self.client.send_request.return_value = self.session({"value": providers})
        result = list(self.table["aigateway model-provider list"](dict(self.args)))
        self.assertEqual(2, len(result))
        self.assertEqual(NEW + "/workspaces/default/modelProviders/foundry-a", result[0]["id"])
        self.assertEqual("***", result[0]["properties"]["foundry"]["authentication"]["apiKey"]["value"])
        self.assertTrue(result[0]["properties"]["unknown"]["retained"])
        call = self.client._request.call_args
        self.assertEqual("GET", call.args[0])
        self.assertEqual("https://management.azure.com" + NEW + "/workspaces/default/modelProviders", call.args[1])
        self.assertEqual({"api-version": "2026-11-01"}, call.args[2])
        self.assertFalse(self.client.send_request.call_args.kwargs["logging_enable"])

    def test_model_rollup_repairs_workspace_and_preserves_ordered_unknown_policies(self):
        policies = [
            {"id": "first", "type": "tokenLimit", "counterKey": ["ApiKey", "Model"], "unknown": 7},
            {"id": "second", "type": "tokenLimit", "counterKey": ["IPAddress"]},
        ]
        model = {
            "id": OLD + "/modelProviders/foundry-a/models/chat",
            "name": "chat", "properties": {"providerKind": "Foundry", "policies": policies},
        }
        self.client.send_request.return_value = self.session({"value": [model]})
        result = list(self.table["aigateway model list"]({**self.args, "model_type": "Foundry"}))
        self.assertEqual(NEW + "/workspaces/default/modelProviders/foundry-a/models/chat", result[0]["id"])
        self.assertEqual(policies, result[0]["properties"]["policies"])
        self.client.send_request.return_value = self.session({**model, "id": result[0]["id"]})
        result = self.table["aigateway model policy list"]({
            **self.args, "provider_name": "foundry-a", "model_name": "chat",
        })
        self.assertEqual(policies, result)

    def test_provider_selection_and_native_continuation_are_not_dropped(self):
        next_link = "https://management.azure.com" + NEW + "/workspaces/default/modelProviders/foundry-a/models?api-version=2026-11-01&skip=next"
        model = {
            "id": NEW + "/workspaces/default/modelProviders/foundry-a/models/chat",
            "name": "chat", "properties": {"providerKind": "Foundry"},
        }
        self.client.send_request.side_effect = [
            self.session({
                "id": (
                    NEW
                    + "/workspaces/default/modelProviders/foundry-a"
                ),
                "properties": {},
            }),
            self.session({"value": [model], "nextLink": next_link}),
            self.session({"value": [{**model, "name": "second"}]}),
        ]
        result = list(self.table["aigateway model list"]({**self.args, "provider_name": "foundry-a"}))
        self.assertEqual(2, len(result))
        self.assertIn("/modelProviders/foundry-a/models", self.client._request.call_args_list[1].args[1])
        self.assertEqual(["next"], self.client._request.call_args_list[2].args[2]["skip"])

    def test_two_page_http_route_and_actual_native_token_resume(self):
        path = NEW + "/workspaces/default/modelProviders/foundry-a/models"
        url = "https://management.azure.com" + path
        next_link = url + "?api-version=2026-11-01&skip=next"
        first = {"id": path + "/first", "name": "first"}
        second = {"id": path + "/second", "name": "second"}
        provider = {
            "id": NEW + "/workspaces/default/modelProviders/foundry-a",
            "properties": {},
        }
        self.client.send_request.side_effect = [
            self.session(provider),
            self.session({"value": [first], "nextLink": next_link}),
            self.session({"value": [second]}),
        ]
        args = {**self.args, "provider_name": "foundry-a", "pagination_limit": 1}
        with patch.object(self.cli, "register_event") as register:
            result = list(self.table["aigateway model list"](args))
        self.assertEqual(["first"], [item["name"] for item in result])
        calls = self.client._request.call_args_list
        self.assertEqual(("GET", url, {"api-version": "2026-11-01"}), calls[1].args[:3])
        self.assertEqual(("GET", url, {"api-version": ["2026-11-01"], "skip": ["next"]}), calls[2].args[:3])
        self.assertEqual(next_link, self.client.send_request.call_args.kwargs["request"].url)
        with patch("knack.log.get_logger") as logger:
            register.call_args.args[1](None, None)
        token = logger.return_value.warning.call_args.args[1]
        self.assertEqual({"next_link": next_link, "offset": 0}, json.loads(base64.b64decode(token)))
        self.client._request.reset_mock()
        self.client.send_request.side_effect = [
            self.session(provider),
            self.session({"value": [second]}),
        ]
        resumed = list(self.table["aigateway model list"]({**args, "pagination_token": token}))
        self.assertEqual(["second"], [item["name"] for item in resumed])
        self.assertEqual(2, self.client._request.call_count)
        self.assertEqual(calls[2].args[:3], self.client._request.call_args.args[:3])
        self.assertEqual(next_link, self.client.send_request.call_args.kwargs["request"].url)

    def test_mcp_sources_keep_endpoint_identity_and_never_read_secrets(self):
        server = {
            "id": NEW + "/workspaces/default/toolServers/tools",
            "name": "tools",
            "properties": {"endpoints": [{
                "id": "stable", "namespace": "weather", "unknown": ["preserved"],
                "credentials": {"oauth2": {"clientSecret": "fake", "accessToken": "fake"}},
            }]},
        }
        self.client.send_request.return_value = self.session(server)
        result = self.table["aigateway mcp source list"]({**self.args, "tool_server_name": "tools"})
        self.assertEqual("stable", result[0]["id"])
        self.assertEqual(["preserved"], result[0]["unknown"])
        self.assertEqual("***", result[0]["credentials"]["oauth2"]["accessToken"])
        self.assertNotIn("listSecrets", self.client._request.call_args.args[1])

    def test_key_metadata_synthesizes_source_canonical_id_and_masks_echoed_values(self):
        self.client.send_request.return_value = self.session({
            "name": "default", "properties": {
                "displayName": "Default", "primaryValue": "fake", "secondaryKey": "fake",
                "primaryKeyHint": "1234",
            },
        })
        result = self.table["aigateway api-key show"]({**self.args, "api_key_name": "default"})
        self.assertEqual(NEW + "/apiKeys/default", result["id"])
        self.assertEqual("***", result["properties"]["primaryValue"])
        self.assertEqual("***", result["properties"]["secondaryKey"])
        self.assertEqual("1234", result["properties"]["primaryKeyHint"])

    def test_remaining_metadata_commands_use_the_exact_source_established_path(self):
        cases = [
            ("aigateway model-provider show", {"provider_name": "foundry-a"},
             "/workspaces/default/modelProviders/foundry-a", False),
            ("aigateway model show", {"provider_name": "foundry-a", "model_name": "chat"},
             "/workspaces/default/modelProviders/foundry-a/models/chat", False),
            ("aigateway mcp show", {"tool_server_name": "tools"},
             "/workspaces/default/toolServers/tools", False),
            ("aigateway mcp list", {}, "/workspaces/default/toolServers", True),
            ("aigateway api-key list", {}, "/apiKeys", True),
        ]
        for command, args, suffix, collection in cases:
            with self.subTest(command=command):
                identifier = NEW + suffix + ("/item" if collection else "")
                item = {"id": identifier, "name": "item", "properties": {"unknown": True}}
                self.client.send_request.return_value = self.session(
                    {"value": [item]} if collection else item,
                )
                result = self.table[command]({**self.args, **args})
                if collection:
                    result = list(result)[0]
                self.assertTrue(result["properties"]["unknown"])
                self.assertEqual("https://management.azure.com" + NEW + suffix,
                                 self.client._request.call_args.args[1])
                self.assertFalse(self.client.send_request.call_args.kwargs["logging_enable"])

    def test_malformed_or_foreign_continuation_fails_instead_of_empty_success(self):
        for page in ({}, {"value": [], "nextLink": "https://evil.example/keys"}):
            with self.subTest(page=page):
                self.client.send_request.return_value = self.session(page)
                with self.assertRaises(AzureResponseError):
                    list(self.table["aigateway api-key list"](dict(self.args)))

    def test_child_list_rejects_mismatched_continuation_or_item_route(self):
        cases = (
            ("aigateway model-provider list", {}, "/workspaces/default/modelProviders",
             NEW + "/workspaces/default/toolServers/wrong"),
            ("aigateway model list", {"provider_name": "foundry-a"},
             "/workspaces/default/modelProviders/foundry-a/models",
             NEW + "/workspaces/default/modelProviders/foundry-b/models/chat"),
            ("aigateway mcp list", {}, "/workspaces/default/toolServers",
             NEW + "/workspaces/default/modelProviders/wrong"),
            ("aigateway api-key list", {}, "/apiKeys",
             NEW.replace("/gateway", "/other") + "/apiKeys/item"),
        )
        for command, extra, suffix, wrong_id in cases:
            for link in (
                "https://management.azure.com" + NEW + "/workspaces/default/aliases?api-version=2025-09-01-preview",
                "https://management.azure.com" + NEW + suffix + "?api-version=2024-05-01-preview",
            ):
                token = base64.b64encode(json.dumps({"next_link": link, "offset": 0}).encode("utf-8")).decode("ascii")
                with self.subTest(command=command, link=link):
                    self.client.send_request.return_value = self.session({"value": [], "nextLink": link})
                    with self.assertRaises(AzureResponseError):
                        list(self.table[command]({**self.args, **extra}))
                    with self.assertRaises(AzureResponseError):
                        list(self.table[command]({
                            **self.args, **extra, "pagination_limit": 1, "pagination_token": token,
                        }))
            with self.subTest(command=command, wrong_id=wrong_id):
                self.client.send_request.return_value = self.session(
                    {"value": [{"id": wrong_id, "name": "item", "properties": {}}]},
                )
                with self.assertRaises(AzureResponseError):
                    list(self.table[command]({**self.args, **extra}))


class Issue1414FixesTests(unittest.TestCase):
    def test_arg_value_handles_aaz_simple_value_arg(self):
        from azext_aigateway.custom import _arg_value

        class _FakeSimpleValueArg:
            _data = "Updated Key Name"

            @staticmethod
            def to_serialized_data():
                raise AssertionError("Operation is not supported")

        self.assertEqual("Updated Key Name", _arg_value(_FakeSimpleValueArg()))

    def test_model_alias_shorthand_expands_provider_model_path(self):
        from azext_aigateway._model_alias import validate_targets

        targets = [{"resourceId": "prov-a/gpt-6.1-sol", "priority": 1, "weight": 100}]
        normalized = validate_targets(targets, NEW)
        self.assertEqual(
            f"{NEW}/workspaces/default/modelProviders/prov-a/models/gpt-6.1-sol",
            normalized[0]["resourceId"],
        )

    def test_child_poll_url_accepts_aigateway_operation_statuses_with_apim_type(self):
        from azext_aigateway._rp import GatewayRootClient, _child_poll_url

        cli = SimpleNamespace(cloud=SimpleNamespace(
            endpoints=SimpleNamespace(resource_manager="https://management.azure.com/")
        ))
        client = GatewayRootClient(cli, NEW)
        poll_url = (
            "https://management.azure.com/subscriptions/sub/providers/"
            "Microsoft.ApiManagement/locations/westus2/aiGatewayOperationStatuses/"
            "00000000-0000-0000-0000-000000000001?api-version=2025-09-01-preview&apimType=AiGateway"
        )
        self.assertEqual(
            poll_url,
            _child_poll_url(
                client,
                f"https://management.azure.com{NEW}/privateEndpointConnections/pec?api-version=2025-09-01-preview",
                poll_url,
                "2025-09-01-preview",
            ),
        )

    def test_extension_user_agent_is_registered(self):
        import os
        from azext_aigateway import EXTENSION_USER_AGENT, _ensure_extension_user_agent

        cli = SimpleNamespace(data={})
        _ensure_extension_user_agent(cli)
        self.assertIn(EXTENSION_USER_AGENT, os.environ.get("AZURE_HTTP_USER_AGENT", ""))
        self.assertEqual("aigateway", cli.data.get("command_extension_name"))

    # Content safety policy builder is commented out pending upstream API alignment:
    # def test_content_safety_rejects_all_none_severities(self):
    #     from azext_aigateway._policies import content_safety_policy
    #
    #     with self.assertRaises(ValueError) as ctx:
    #         content_safety_policy("None")
    #     self.assertIn("At least one severity category must have a severity level other than None.", str(ctx.exception))

    def test_inline_policies_normalized_with_default_counter_keys(self):
        from azext_aigateway._policies import new_rp_policies

        normalized = new_rp_policies([
            {"type": "tokenLimit", "count": 5000, "period": "minute"},
            {"type": "requestRateLimit", "callsPerPeriod": 100, "periodSeconds": 60},
            {"type": "costLimit", "amount": 50, "period": "month"},
        ])
        self.assertEqual(["identity"], normalized[0]["counterKey"])
        self.assertEqual(["identity"], normalized[1]["counterKey"])
        self.assertEqual(["identity"], normalized[2]["counterKey"])
        self.assertEqual("default", normalized[2]["id"])
