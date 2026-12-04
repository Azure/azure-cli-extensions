# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Real CLI parsing with isolated configuration and intercepted HTTP."""

import contextlib
import io
import json
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from azure.cli.core import AzCli
from azure.cli.core._help import AzCliHelp
from azure.cli.core._output import AzOutputProducer
from azure.cli.core.azlogging import AzCliLogging
from azure.cli.core.azclierror import HTTPError
from azure.cli.core.commands import AzCliCommandInvoker
from azure.cli.core.commands.arm import register_global_subscription_argument
from azure.cli.core.parser import AzCliCommandParser
from azure.core import PipelineClient
from azure.core.pipeline.policies import ContentDecodePolicy

from azext_aigateway import COMMAND_LOADER_CLS
from azext_aigateway._rp import OPERATIONS
from azext_aigateway.tests.latest.test_new_rp import response
from azext_aigateway.tests.latest.test_new_rp_writes import SdkResponse


SUBSCRIPTION = "00000000-0000-0000-0000-000000000001"
ROOT_ID = (
    f"/subscriptions/{SUBSCRIPTION}/resourceGroups/rg/providers/"
    "Microsoft.ApiManagement/aigateways/gw"
)


class OfflineLoader(COMMAND_LOADER_CLS):
    """Replace module discovery, retaining normal argument reflection/update."""

    def load_command_table(self, args):
        table = super().load_command_table(args)
        self.cmd_to_loader_map = {name: [self] for name in table}
        for command in table.values():
            command.command_source = "offline-aigateway"
        return table

    def load_arguments(self, command):
        self.command_name = command
        self.command_table[command].load_arguments()
        super().load_arguments(command)
        self._update_command_definitions()


class NewRpCliTests(unittest.TestCase):
    def setUp(self):
        self.config = tempfile.TemporaryDirectory()
        self.addCleanup(self.config.cleanup)
        self.client = Mock()
        builder = PipelineClient(base_url="https://management.azure.com")
        self.addCleanup(builder.close)
        self.client._request.side_effect = builder._request
        self.client.format_url.side_effect = builder.format_url
        for target, value in (
            (
                "azure.cli.core._profile.Profile.get_subscription",
                {"id": SUBSCRIPTION, "name": "offline", "tenantId": "offline", "isDefault": True},
            ),
            (
                "azure.cli.core.aaz._command_ctx.AAZCommandCtx.get_http_client",
                self.client,
            ),
            ("azure.cli.core.util.show_updates_available", None),
        ):
            fixture = patch(target, return_value=value)
            fixture.start()
            self.addCleanup(fixture.stop)
        self.root_request = Mock()
        fixture = patch("azext_aigateway._rp.send_raw_request", self.root_request)
        fixture.start()
        self.addCleanup(fixture.stop)

    def create_cli(self):
        cli = AzCli(
            cli_name="az", config_dir=self.config.name,
            config_env_var_prefix="OFFLINE_AIGATEWAY",
            commands_loader_cls=OfflineLoader,
            invocation_cls=AzCliCommandInvoker, parser_cls=AzCliCommandParser,
            logging_cls=AzCliLogging, output_cls=AzOutputProducer,
            help_cls=AzCliHelp,
        )
        register_global_subscription_argument(cli)
        return cli

    def invoke(self, args, cli=None):
        if cli is None:
            cli = self.create_cli()
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(errors):
            try:
                code = cli.invoke([*args, "--output", "json"], out_file=output)
            except SystemExit as ex:
                code = ex.code
        return code, cli.result, errors.getvalue()

    def session(self, body, etag=None):
        return SimpleNamespace(
            http_response=SdkResponse(body, 200, etag),
            context={ContentDecodePolicy.CONTEXT_NAME: body},
        )

    def test_root_ids_select_exact_new_family_without_discovery(self):
        self.root_request.return_value = response(body={
            "id": ROOT_ID, "name": "gw", "properties": {"provisioningState": "Active"},
        })
        code, result, errors = self.invoke(["aigateway", "show", "--ids", ROOT_ID])
        self.assertEqual(0, code, (errors, result.error))
        self.assertEqual(ROOT_ID, result.result["id"])
        self.root_request.assert_called_once()
        self.assertEqual(
            "https://management.azure.com" + ROOT_ID + "?api-version=2026-11-01",
            self.root_request.call_args.args[2],
        )
        self.client.send_request.assert_not_called()

    def test_gateway_id_lists_workspace_assets_without_parent_read(self):
        provider_id = ROOT_ID + "/workspaces/default/modelProviders/provider-a"
        self.client.send_request.return_value = self.session({
            "value": [{
                "id": provider_id,
                "name": "provider-a",
                "properties": {"modelProviderType": "Custom"},
            }],
        })
        code, result, errors = self.invoke([
            "aigateway", "model-provider", "list", "--gateway-id", ROOT_ID,
        ])
        self.assertEqual(0, code, errors)
        self.assertEqual(provider_id, result.result[0]["id"])
        self.root_request.assert_not_called()
        request = self.client.send_request.call_args.kwargs["request"]
        self.assertEqual(
            "https://management.azure.com" + ROOT_ID
            + "/workspaces/default/modelProviders?api-version=2026-11-01",
            request.url,
        )

    def test_gateway_id_covers_policy_and_private_endpoint_lists(self):
        cases = (
            (
                ["aigateway", "policy", "list", "--gateway-id", ROOT_ID],
                {"id": ROOT_ID + "/workspaces/default", "properties": {"policies": []}},
            ),
            (
                [
                    "aigateway", "network", "private-endpoint-connection",
                    "list", "--gateway-id", ROOT_ID,
                ],
                {"value": []},
            ),
        )
        for words, payload in cases:
            with self.subTest(command=words[1:]):
                self.client.reset_mock()
                self.root_request.reset_mock()
                self.client.send_request.return_value = self.session(payload)
                code, _, errors = self.invoke(words)
                self.assertEqual(0, code, errors)
                self.root_request.assert_not_called()
                self.assertEqual(1, self.client.send_request.call_count)

    def test_gateway_id_rejects_name_and_scope_conflicts(self):
        code, result, _ = self.invoke([
            "aigateway", "api-key", "list", "--gateway-id", ROOT_ID,
            "-g", "rg", "--gateway-name", "gw",
        ])
        self.assertNotEqual(0, code)
        self.assertIn("cannot be combined", str(result.error))
        self.root_request.assert_not_called()
        self.client.send_request.assert_not_called()

    def test_all_direct_create_commands_parse_exact_child_ids(self):
        ids = {
            "model-provider": ROOT_ID + "/workspaces/default/modelProviders/provider-a",
            "model": ROOT_ID + "/workspaces/default/modelProviders/provider-a/models/model-a",
            "model-alias": ROOT_ID + "/workspaces/default/aliases/alias-a",
            "mcp": ROOT_ID + "/workspaces/default/toolServers/tool-a",
            "api-key": ROOT_ID + "/apiKeys/key-a",
            "telemetry-exporter": ROOT_ID + "/workspaces/default/telemetryExporters/exporter-a",
        }
        for group, resource_id in ids.items():
            with self.subTest(group=group):
                code, _, errors = self.invoke([
                    "aigateway", group, "create", "--ids", resource_id, "--help",
                ])
                self.assertEqual(0, code, errors)

    def test_github_provider_kind_reaches_ga_wire(self):
        provider_id = ROOT_ID + "/workspaces/default/modelProviders/github"
        self.client.send_request.return_value = self.session({
            "id": provider_id,
            "name": "github",
            "properties": {"modelProviderType": "GitHub"},
        })
        code, result, errors = self.invoke([
            "aigateway", "model-provider", "create",
            "--ids", provider_id, "--kind", "GitHub",
        ])
        self.assertEqual(0, code, (errors, result.error))
        request = self.client.send_request.call_args.kwargs["request"]
        self.assertEqual(
            "GitHub",
            json.loads(request.data)["properties"]["modelProviderType"],
        )

    def test_preview_and_legacy_reject_github_provider_before_write(self):
        provider_id = ROOT_ID + "/workspaces/default/modelProviders/github"
        code, result, _ = self.invoke([
            "aigateway", "model-provider", "create",
            "--ids", provider_id, "--kind", "GitHub",
            "--api-version", "2025-09-01-preview",
        ])
        self.assertNotEqual(0, code)
        self.assertIn("require API version 2026-11-01", str(result.error))
        self.client.send_request.assert_not_called()
        self.root_request.reset_mock()
        self.root_request.side_effect = [
            HTTPError("not found", response(404)),
            response(body={
                "id": ROOT_ID.replace("/aigateways/", "/service/"),
                "sku": {"name": "AIGateway"},
            }),
        ]
        code, result, _ = self.invoke([
            "aigateway", "model-provider", "create",
            "-g", "rg", "--gateway-name", "gw", "-n", "github",
            "--kind", "GitHubCopilot",
        ])
        self.assertNotEqual(0, code)
        self.assertIn("require Microsoft.ApiManagement/aigateways", str(result.error))
        self.client.send_request.assert_not_called()

    def test_preview_provider_update_rejects_null_authentication(self):
        provider_id = ROOT_ID + "/workspaces/default/modelProviders/custom"
        self.client.send_request.return_value = self.session({
            "id": provider_id,
            "properties": {"kind": "Custom"},
        })
        for flag, value in (("--authentication", "null"), ("--custom", '{"authentication":null}')):
            with self.subTest(flag=flag):
                code, result, _ = self.invoke([
                    "aigateway", "model-provider", "update", "--ids", provider_id,
                    "--api-version", "2025-09-01-preview", flag, value,
                ])
                self.assertNotEqual(0, code)
                self.assertIn("does not support clearing provider authentication", str(result.error))
        self.client.send_request.assert_not_called()

    def test_telemetry_create_ids_do_not_conflict_with_default_name(self):
        exporter_id = ROOT_ID + "/workspaces/default/telemetryExporters/custom"
        missing = SimpleNamespace(
            http_response=SdkResponse(
                {"error": {"code": "ResourceNotFound", "message": "not found"}},
                404,
                None,
            ),
            context={ContentDecodePolicy.CONTEXT_NAME: {
                "error": {"code": "ResourceNotFound", "message": "not found"},
            }},
        )
        resource = {
            "id": exporter_id,
            "name": "custom",
            "properties": {
                "telemetryExporterType": "ApplicationInsights",
                "applicationInsights": {"connectionString": "redacted"},
            },
        }
        self.client.send_request.side_effect = [missing, self.session(resource)]
        code, result, errors = self.invoke([
            "aigateway", "telemetry-exporter", "create",
            "--ids", exporter_id,
            "--kind", "ApplicationInsights",
            "--application-insights", '{"connectionString":"redacted"}',
        ])
        self.assertEqual(0, code, (errors, result.error))
        self.assertEqual(exporter_id, result.result["id"])

    def test_mcp_create_ids_bypass_parent_gateway_read(self):
        tool_id = ROOT_ID + "/workspaces/default/toolServers/learn"
        missing = SimpleNamespace(
            http_response=SdkResponse(
                {"error": {"code": "ResourceNotFound", "message": "ToolServer not found."}},
                404,
                None,
            ),
            context={ContentDecodePolicy.CONTEXT_NAME: {
                "error": {"code": "ResourceNotFound", "message": "ToolServer not found."},
            }},
        )
        resource = {
            "id": tool_id,
            "name": "learn",
            "properties": {
                "toolServerType": "mcp",
                "endpoints": [{
                    "id": "endpoint-1",
                    "kind": "mcp",
                    "namespace": "learn",
                    "mode": "failOpen",
                    "mcp": {
                        "transport": "streamableHttp",
                        "endpoint": {"url": "https://learn.example/mcp"},
                    },
                }],
            },
        }
        self.client.send_request.side_effect = [missing, self.session(resource)]
        code, result, errors = self.invoke([
            "aigateway", "mcp", "create", "--ids", tool_id,
            "--endpoints", json.dumps([{
                "kind": "mcp",
                "namespace": "learn",
                "mcp": {
                    "transport": "streamableHttp",
                    "endpoint": {"url": "https://learn.example/mcp"},
                },
            }]),
        ])
        self.assertEqual(0, code, (errors, result.error))
        self.root_request.assert_not_called()
        self.assertEqual(
            ["GET", "PUT"],
            [call.kwargs["request"].method for call in self.client.send_request.call_args_list],
        )

    def test_legacy_model_commands_reject_ga_endpoints_before_write(self):
        legacy_root = ROOT_ID.replace("/aigateways/", "/service/")
        self.root_request.side_effect = [
            HTTPError("not found", response(404)),
            response(body={"id": legacy_root, "sku": {"name": "AIGateway"}}),
        ]
        code, result, _ = self.invoke([
            "aigateway", "model", "create", "-g", "rg",
            "--gateway-name", "gw", "--provider-name", "provider-a",
            "-n", "model-a", "--deployment-config", '{"modelName":"model-a"}',
            "--endpoint", "api=v1/embeddings", "path=/v1/embeddings",
        ])
        self.assertNotEqual(0, code)
        self.assertIn("only with API version 2026-11-01", str(result.error))
        self.client.send_request.assert_not_called()
        self.root_request.reset_mock()
        legacy_model = (
            legacy_root
            + "/workspaces/default/modelProviders/provider-a/models/model-a"
        )
        code, result, _ = self.invoke([
            "aigateway", "model", "update", "--ids", legacy_model,
            "--endpoint", "api=v1/embeddings", "path=/v1/embeddings",
        ])
        self.assertNotEqual(0, code)
        self.assertIn("only with API version 2026-11-01", str(result.error))
        self.client.send_request.assert_not_called()

    def test_sku_update_accepts_consumption_and_patches_the_new_root(self):
        self.root_request.return_value = response(body={
            "id": ROOT_ID, "sku": {"name": "Consumption"},
        })
        code, result, errors = self.invoke([
            "aigateway", "update", "--ids", ROOT_ID, "--sku", "Consumption",
        ])
        self.assertEqual(0, code, errors)
        self.assertEqual("Consumption", result.result["sku"]["name"])
        self.root_request.assert_called_once()
        call = self.root_request.call_args
        self.assertEqual("PATCH", call.args[1])
        self.assertEqual({"type": "Microsoft.ApiManagement/aigateways", "sku": {"name": "Consumption"}},
                         json.loads(call.kwargs["body"]))
        self.client.send_request.assert_not_called()

    def test_child_ids_expand_names_and_preserve_exact_root(self):
        for words, suffix in (
            (["model-provider", "show"], "/workspaces/default/modelProviders/provider-a"),
            (["model", "show"], "/workspaces/default/modelProviders/provider-b/models/chat"),
            (["mcp", "show"], "/workspaces/default/toolServers/tools"),
            (["api-key", "show"], "/apiKeys/key"),
        ):
            with self.subTest(command=words):
                child_id = ROOT_ID + suffix
                self.client.reset_mock()
                self.client.send_request.return_value = self.session({
                    "id": child_id, "name": child_id.rsplit("/", 1)[1],
                    "properties": {"unknown": "preserved"},
                })
                code, result, errors = self.invoke(["aigateway", *words, "--ids", child_id])
                self.assertEqual(0, code, errors)
                self.assertEqual(child_id, result.result["id"])
                self.assertEqual("preserved", result.result["properties"]["unknown"])
                self.client.send_request.assert_called_once()
                request = self.client.send_request.call_args.kwargs["request"]
                self.assertEqual("GET", request.method)
                self.assertEqual(
                    "https://management.azure.com" + child_id + "?api-version=2026-11-01",
                    request.url,
                )
                self.root_request.assert_not_called()

    def test_disable_vnet_flag_patches_backend_subnet_null_on_new_family(self):
        self.root_request.return_value = response(body={
            "id": ROOT_ID,
            "properties": {"publicNetworkAccess": "Enabled", "backend": {"subnet": None}},
        })
        code, result, errors = self.invoke([
            "aigateway", "network", "update", "--ids", ROOT_ID, "--disable-vnet",
        ])
        self.assertEqual(0, code, errors)
        self.root_request.assert_called_once()
        call = self.root_request.call_args
        self.assertEqual("PATCH", call.args[1])
        self.assertEqual(
            {
                "type": "Microsoft.ApiManagement/aigateways",
                "properties": {"backend": {"subnet": None}},
            },
            json.loads(call.kwargs["body"]),
        )
        self.assertEqual(
            {
                "publicNetworkAccess": "Enabled",
                "backend": {"subnet": None},
                "provisioningState": None,
            },
            result.result,
        )
        self.client.send_request.assert_not_called()

    def test_new_family_private_endpoint_connection_list_and_approve(self):
        pec_id = ROOT_ID + "/privateEndpointConnections/conn-1"
        self.root_request.return_value = response(body={
            "id": ROOT_ID,
            "type": "Microsoft.ApiManagement/aigateways",
        })
        self.client.send_request.return_value = self.session({
            "value": [{
                "id": pec_id,
                "name": "conn-1",
                "properties": {
                    "provisioningState": "Succeeded",
                    "privateLinkServiceConnectionState": {"status": "Pending"},
                },
            }],
        })
        code, result, errors = self.invoke([
            "aigateway", "network", "private-endpoint-connection", "list",
            "-g", "rg", "--gateway-name", "gw", "--subscription", SUBSCRIPTION,
        ])
        self.assertEqual(0, code, errors)
        self.assertEqual(pec_id, result.result[0]["id"])
        request = self.client.send_request.call_args.kwargs["request"]
        self.assertEqual("GET", request.method)
        self.assertEqual(
            "https://management.azure.com" + ROOT_ID
            + "/privateEndpointConnections?api-version=2026-11-01",
            request.url,
        )

        self.client.reset_mock()
        self.client.send_request.return_value = self.session({
            "id": pec_id,
            "name": "conn-1",
            "properties": {
                "provisioningState": "Succeeded",
                "privateLinkServiceConnectionState": {
                    "status": "Approved",
                    "description": "Approved by CLI",
                },
            },
        })
        code, result, errors = self.invoke([
            "aigateway", "network", "private-endpoint-connection", "approve",
            "--ids", pec_id, "--description", "Approved by CLI",
        ])
        self.assertEqual(0, code, (errors, result.error))
        self.assertEqual(pec_id, result.result["id"])
        request = self.client.send_request.call_args.kwargs["request"]
        self.assertEqual("PUT", request.method)
        self.assertEqual(
            "https://management.azure.com" + pec_id + "?api-version=2026-11-01",
            request.url,
        )
        self.assertEqual(
            {
                "id": pec_id,
                "properties": {
                    "privateLinkServiceConnectionState": {
                        "status": "Approved",
                        "description": "Approved by CLI",
                    },
                },
            },
            json.loads(request.data),
        )

        code, result, _ = self.invoke([
            "aigateway", "network", "private-endpoint-connection", "approve",
            "--ids", ROOT_ID + "/apiKeys/not-a-pec",
        ])
        self.assertNotEqual(0, code)
        self.assertIn("privateEndpointConnections child ARM ID", str(result.error))

    def test_private_link_resource_list_returns_required_zones(self):
        resource_id = ROOT_ID + "/privateLinkResources/Gateway"
        self.client.send_request.return_value = self.session({
            "value": [{
                "id": resource_id,
                "name": "Gateway",
                "properties": {
                    "groupId": "Gateway",
                    "requiredMembers": ["Gateway"],
                    "requiredZoneNames": ["privatelink.westus2.aigateway.azure-api.net"],
                },
            }],
        })
        code, result, errors = self.invoke([
            "aigateway", "network", "private-link-resource", "list",
            "--gateway-id", ROOT_ID,
        ])
        self.assertEqual(0, code, errors)
        self.assertEqual(
            ["privatelink.westus2.aigateway.azure-api.net"],
            result.result[0]["properties"]["requiredZoneNames"],
        )
        self.root_request.assert_not_called()

    def test_private_endpoint_connection_show_resolves_backing_name(self):
        pec_id = ROOT_ID + "/privateEndpointConnections/33333333-3333-3333-3333-333333333333"
        private_endpoint_id = (
            f"/subscriptions/{SUBSCRIPTION}/resourceGroups/rg-network/providers/"
            "Microsoft.Network/privateEndpoints/example-pe"
        )
        missing = SimpleNamespace(
            http_response=SdkResponse(
                {"error": {"code": "ResourceNotFound", "message": "not found"}},
                404,
                None,
            ),
            context={ContentDecodePolicy.CONTEXT_NAME: {
                "error": {"code": "ResourceNotFound", "message": "not found"},
            }},
        )
        connection = {
            "id": pec_id,
            "name": pec_id.rsplit("/", 1)[-1],
            "properties": {
                "privateEndpoint": {"id": private_endpoint_id},
                "privateLinkServiceConnectionState": {"status": "Approved"},
            },
        }
        next_link = (
            "https://management.azure.com" + ROOT_ID
            + "/privateEndpointConnections?api-version=2026-11-01&$skiptoken=page2"
        )
        self.client.send_request.side_effect = [
            missing,
            self.session({"value": [], "nextLink": next_link}),
            self.session({"value": [connection]}),
            self.session(connection),
        ]
        code, result, errors = self.invoke([
            "aigateway", "network", "private-endpoint-connection", "show",
            "--gateway-id", ROOT_ID, "-n", "example-pe",
        ])
        self.assertEqual(0, code, errors)
        self.assertEqual(pec_id, result.result["id"])
        self.root_request.assert_not_called()

    def test_private_endpoint_connection_rejects_cross_page_name_ambiguity(self):
        private_endpoint_id = (
            f"/subscriptions/{SUBSCRIPTION}/resourceGroups/rg-network/providers/"
            "Microsoft.Network/privateEndpoints/example-pe"
        )
        missing = SimpleNamespace(
            http_response=SdkResponse(
                {"error": {"code": "ResourceNotFound", "message": "not found"}},
                404,
                None,
            ),
            context={ContentDecodePolicy.CONTEXT_NAME: {
                "error": {"code": "ResourceNotFound", "message": "not found"},
            }},
        )
        def connection(name):
            return {
                "id": ROOT_ID + "/privateEndpointConnections/" + name,
                "name": name,
                "properties": {
                    "privateEndpoint": {"id": private_endpoint_id},
                    "privateLinkServiceConnectionState": {"status": "Pending"},
                },
            }
        next_link = (
            "https://management.azure.com" + ROOT_ID
            + "/privateEndpointConnections?api-version=2026-11-01&$skiptoken=page2"
        )
        self.client.send_request.side_effect = [
            missing,
            self.session({"value": [connection("one")], "nextLink": next_link}),
            self.session({"value": [connection("two")]}),
        ]
        code, result, _ = self.invoke([
            "aigateway", "network", "private-endpoint-connection", "approve",
            "--gateway-id", ROOT_ID, "-n", "example-pe",
        ])
        self.assertNotEqual(0, code)
        self.assertIn("Multiple private endpoint connections", str(result.error))
        self.assertEqual(
            ["GET", "GET", "GET"],
            [
                call.kwargs["request"].method
                for call in self.client.send_request.call_args_list
            ],
        )

    def test_exact_connection_ids_never_fall_back_to_backing_names(self):
        pec_id = ROOT_ID + "/privateEndpointConnections/gone"
        missing = SimpleNamespace(
            http_response=SdkResponse(
                {"error": {"code": "ResourceNotFound", "message": "not found"}},
                404,
                None,
            ),
            context={ContentDecodePolicy.CONTEXT_NAME: {
                "error": {"code": "ResourceNotFound", "message": "not found"},
            }},
        )
        self.client.send_request.return_value = missing
        code, result, _ = self.invoke([
            "aigateway", "network", "private-endpoint-connection", "show",
            "--ids", pec_id,
        ])
        self.assertNotEqual(0, code)
        self.assertIn("does not exist", str(result.error))
        self.assertEqual(1, self.client.send_request.call_count)
        self.client.reset_mock()
        self.client.send_request.return_value = missing
        code, result, _ = self.invoke([
            "aigateway", "network", "private-endpoint-connection", "delete",
            "--ids", pec_id, "--yes",
        ])
        self.assertNotEqual(0, code)
        self.assertIn("does not exist", str(result.error))
        self.assertEqual(["GET"], [
            call.kwargs["request"].method
            for call in self.client.send_request.call_args_list
        ])
        self.client.reset_mock()
        self.client.send_request.return_value = missing
        code, _, errors = self.invoke([
            "aigateway", "network", "private-endpoint-connection", "wait",
            "--ids", pec_id, "--deleted", "--timeout", "1", "--interval", "1",
        ])
        self.assertEqual(0, code, errors)
        self.assertEqual(1, self.client.send_request.call_count)

    def test_mutations_reject_service_and_backing_name_collisions(self):
        service_connection = {
            "id": ROOT_ID + "/privateEndpointConnections/shared",
            "name": "shared",
            "properties": {
                "privateEndpoint": {
                    "id": (
                        f"/subscriptions/{SUBSCRIPTION}/resourceGroups/network/providers/"
                        "Microsoft.Network/privateEndpoints/other"
                    ),
                },
                "privateLinkServiceConnectionState": {"status": "Pending"},
            },
        }
        backing_collision = {
            "id": ROOT_ID + "/privateEndpointConnections/generated",
            "name": "generated",
            "properties": {
                "privateEndpoint": {
                    "id": (
                        f"/subscriptions/{SUBSCRIPTION}/resourceGroups/network/providers/"
                        "Microsoft.Network/privateEndpoints/shared"
                    ),
                },
                "privateLinkServiceConnectionState": {"status": "Pending"},
            },
        }
        for action in ("approve", "reject", "delete"):
            with self.subTest(action=action):
                self.client.reset_mock()
                self.client.send_request.side_effect = [
                    self.session(service_connection),
                    self.session({"value": [service_connection, backing_collision]}),
                ]
                words = [
                    "aigateway", "network", "private-endpoint-connection", action,
                    "--gateway-id", ROOT_ID, "-n", "shared",
                ]
                if action == "delete":
                    words.append("--yes")
                code, result, _ = self.invoke(words)
                self.assertNotEqual(0, code)
                self.assertIn("different backing private endpoint", str(result.error))
                self.assertEqual(
                    ["GET", "GET"],
                    [
                        call.kwargs["request"].method
                        for call in self.client.send_request.call_args_list
                    ],
                )

    def test_show_and_wait_reject_service_and_backing_name_collisions(self):
        service_connection = {
            "id": ROOT_ID + "/privateEndpointConnections/shared",
            "name": "shared",
            "properties": {
                "privateEndpoint": {
                    "id": (
                        f"/subscriptions/{SUBSCRIPTION}/resourceGroups/network/providers/"
                        "Microsoft.Network/privateEndpoints/other"
                    ),
                },
                "privateLinkServiceConnectionState": {"status": "Pending"},
            },
        }
        backing_collision = {
            "id": ROOT_ID + "/privateEndpointConnections/generated",
            "name": "generated",
            "properties": {
                "privateEndpoint": {
                    "id": (
                        f"/subscriptions/{SUBSCRIPTION}/resourceGroups/network/providers/"
                        "Microsoft.Network/privateEndpoints/shared"
                    ),
                },
                "privateLinkServiceConnectionState": {"status": "Pending"},
            },
        }
        for action in ("show", "wait"):
            with self.subTest(action=action):
                self.client.reset_mock()
                self.client.send_request.side_effect = [
                    self.session(service_connection),
                    self.session({"value": [service_connection, backing_collision]}),
                ]
                words = [
                    "aigateway", "network", "private-endpoint-connection", action,
                    "--gateway-id", ROOT_ID, "-n", "shared",
                ]
                if action == "wait":
                    words.extend(["--created", "--timeout", "1", "--interval", "1"])
                code, result, _ = self.invoke(words)
                self.assertNotEqual(0, code)
                self.assertIn("different backing private endpoint", str(result.error))
                self.assertEqual(
                    ["GET", "GET"],
                    [
                        call.kwargs["request"].method
                        for call in self.client.send_request.call_args_list
                    ],
                )

    def test_pec_writes_reject_conflicting_child_and_gateway_ids(self):
        pec_id = ROOT_ID + "/privateEndpointConnections/connection-a"
        other_root = ROOT_ID.rsplit("/", 1)[0] + "/other-gateway"
        for action in ("approve", "reject", "delete"):
            with self.subTest(action=action):
                self.client.reset_mock()
                self.root_request.reset_mock()
                words = [
                    "aigateway", "network", "private-endpoint-connection", action,
                    "--ids", pec_id, "--gateway-id", other_root,
                ]
                if action == "delete":
                    words.append("--yes")
                code, result, _ = self.invoke(words)
                self.assertNotEqual(0, code)
                self.assertIn("conflicts with the parent gateway", str(result.error))
                self.client.send_request.assert_not_called()
                self.root_request.assert_not_called()

    def test_explicit_legacy_root_keeps_generated_service_get(self):
        legacy_id = ROOT_ID.replace("/aigateways/", "/service/")
        self.client.send_request.return_value = self.session({
            "id": legacy_id, "name": "gw", "type": "Microsoft.ApiManagement/service",
            "location": "eastus2", "properties": {"provisioningState": "Succeeded"},
        })
        code, result, errors = self.invoke(["aigateway", "show", "--ids", legacy_id])
        self.assertEqual(0, code, errors)
        self.assertEqual(legacy_id, result.result["id"])
        self.root_request.assert_not_called()
        self.client.send_request.assert_called_once()
        request = self.client.send_request.call_args.kwargs["request"]
        self.assertEqual(
            "https://management.azure.com" + legacy_id + "?api-version=2025-09-01-preview",
            request.url,
        )

    def test_nested_provider_update_json_is_parsed_and_serialized(self):
        provider_id = ROOT_ID + "/workspaces/default/modelProviders/custom"
        self.client.send_request.return_value = self.session({
            "id": provider_id, "properties": {"modelProviderType": "Custom"},
        })
        code, _, errors = self.invoke([
            "aigateway", "model-provider", "update", "--ids", provider_id,
            "--custom", json.dumps({
                "endpoint": "https://example.test",
                "authentication": {
                    "kind": "ApiKey",
                    "api_key": {"header_name": "Authorization", "value": "fake-secret"},
                },
            }),
        ])
        self.assertEqual(0, code, errors)
        self.root_request.assert_not_called()
        self.assertEqual(2, self.client.send_request.call_count)
        request = self.client.send_request.call_args_list[-1].kwargs["request"]
        self.assertEqual("PATCH", request.method)
        self.assertEqual(
            "https://management.azure.com" + provider_id + "?api-version=2026-11-01",
            request.url,
        )
        self.assertEqual({
            "properties": {
                "custom": {"endpoint": {"url": "https://example.test"}},
                "authentication": {
                    "headers": [{"name": "Authorization", "value": "fake-secret"}],
                },
            },
        }, json.loads(request.data))

    def test_mcp_update_rejects_unsupported_failure_mode_before_http(self):
        tool_server_id = ROOT_ID + "/workspaces/default/toolServers/learn"
        code, result, errors = self.invoke([
            "aigateway", "mcp", "update", "--ids", tool_server_id,
            "--failure-mode", "failOpen",
        ])
        self.assertEqual(2, code)
        self.client.send_request.assert_not_called()
        self.root_request.assert_not_called()

    def test_mcp_access_state_requires_ga_new_rp(self):
        tool_server_id = ROOT_ID + "/workspaces/default/toolServers/learn"
        for extra, expected in (
            (
                ["--api-version", "2025-09-01-preview"],
                "requires API version 2026-11-01",
            ),
            (
                ["--ids", tool_server_id.replace("/aigateways/", "/service/")],
                "supported only for new-RP",
            ),
        ):
            with self.subTest(extra=extra):
                self.client.send_request.reset_mock()
                self.root_request.reset_mock()
                code, result, _ = self.invoke([
                    "aigateway", "mcp", "update",
                    *(
                        ["--ids", tool_server_id]
                        if "--ids" not in extra
                        else []
                    ),
                    *extra,
                    "--access-state", "Blocked",
                ])
                self.assertNotEqual(0, code)
                self.assertIn(expected, str(result.error))
                self.client.send_request.assert_not_called()

    def test_mcp_show_normalizes_missing_policies_to_empty_array(self):
        tool_server_id = ROOT_ID + "/workspaces/default/toolServers/learn"
        self.client.send_request.return_value = self.session({
            "id": tool_server_id,
            "name": "learn",
            "properties": {"endpoints": []},
        })

        code, result, errors = self.invoke([
            "aigateway", "mcp", "show", "--ids", tool_server_id,
        ])

        self.assertEqual(0, code, errors)
        self.assertEqual([], result.result["properties"]["policies"])

    def test_nondefault_workspace_ids_do_not_retarget_to_default(self):
        provider_id = ROOT_ID + "/workspaces/other/modelProviders/provider-a"
        self.client.send_request.return_value = self.session({
            "id": provider_id, "name": "provider-a", "properties": {},
        })
        code, result, _ = self.invoke([
            "aigateway", "model-provider", "show", "--ids", provider_id,
        ])
        self.assertNotEqual(0, code)
        self.assertIn("default workspace", str(result.error))
        self.root_request.assert_not_called()
        self.client.send_request.assert_not_called()

    def test_legacy_server_pagination_flags_reach_rg_scoped_request(self):
        legacy_id = ROOT_ID.replace("/aigateways/", "/service/")
        self.client.send_request.return_value = self.session({"value": [{
            "id": legacy_id, "name": "gw", "type": "Microsoft.ApiManagement/service",
            "location": "eastus2", "properties": {"provisioningState": "Succeeded"},
        }]})
        code, _, errors = self.invoke([
            "aigateway", "list", "-g", "rg", "--subscription", SUBSCRIPTION,
            "--top", "1", "--skip-token", "opaque",
        ])
        self.assertEqual(0, code, errors)
        self.root_request.assert_not_called()
        self.client.send_request.assert_called_once()
        request = self.client.send_request.call_args.kwargs["request"]
        url = urlsplit(request.url)
        self.assertEqual(
            f"/subscriptions/{SUBSCRIPTION}/resourceGroups/rg/providers/Microsoft.ApiManagement/service",
            url.path,
        )
        self.assertEqual({
            "api-version": ["2025-09-01-preview"],
            "$top": ["1"], "$skipToken": ["opaque"],
        }, parse_qs(url.query))

    def test_child_get_consumes_generated_path_not_a_parallel_hardcoded_route(self):
        provider_id = ROOT_ID + "/workspaces/default/modelProviders/provider-a"
        self.client.send_request.return_value = self.session({
            "id": provider_id, "name": "provider-a", "properties": {"unknown": "retained"},
        })
        descriptor = {
            **OPERATIONS["AIGatewayModelProvider_Get"],
            "path": OPERATIONS["AIGatewayModelProvider_Get"]["path"] + "/generated-proof",
        }
        with patch.dict(OPERATIONS, {"AIGatewayModelProvider_Get": descriptor}):
            code, result, errors = self.invoke([
                "aigateway", "model-provider", "show", "--ids", provider_id,
            ])
        self.assertEqual(0, code, errors)
        self.assertEqual("retained", result.result["properties"]["unknown"])
        request = self.client.send_request.call_args.kwargs["request"]
        self.assertEqual(
            "https://management.azure.com" + provider_id + "/generated-proof?api-version=2026-11-01",
            request.url,
        )

    def test_missing_generated_operation_fails_without_http_or_fallback(self):
        with patch.dict(OPERATIONS, {}, clear=True):
            code, result, _ = self.invoke(["aigateway", "show", "--ids", ROOT_ID])
        self.assertNotEqual(0, code)
        self.assertIn("Missing or invalid generated", str(result.error))
        self.root_request.assert_not_called()
        self.client.send_request.assert_not_called()

    def test_model_create_registers_without_implicitly_creating_callable_alias(self):
        self.assertIn("AIGatewayModel_CreateOrUpdate", OPERATIONS)
        self.root_request.side_effect = [
            response(body={"id": ROOT_ID, "properties": {"provisioningState": "Active"}}),
            response(body={"id": ROOT_ID, "properties": {"provisioningState": "Active"}}),
        ]
        self.client.send_request.side_effect = [
            SimpleNamespace(http_response=SdkResponse(None, 404, None), context={}),
            self.session({"properties": {"displayName": "Chat"}}),
        ]
        with patch("azure.cli.core.commands.client_factory.get_mgmt_service_client") as management:
            code, result, _ = self.invoke([
                "aigateway", "model", "create", "-g", "rg", "--gateway-name", "gw",
                "--provider-name", "p", "-n", "chat", "--api-format", "OpenAIChatCompletions",
                "--deployment-config", json.dumps({
                    "resource_id": f"/subscriptions/{SUBSCRIPTION}/resourceGroups/rg/providers/Microsoft.CognitiveServices/accounts/foundry/deployments/chat",
                    "model_name": "chat",
                }),
            ])
        self.assertEqual(0, code, str(result.error))
        management.assert_not_called()
        self.assertEqual(2, self.client.send_request.call_count)
        self.assertEqual("GET", self.client.send_request.call_args_list[0].kwargs["request"].method)
        request = self.client.send_request.call_args.kwargs["request"]
        self.assertEqual("PUT", request.method)
        self.assertEqual(
            "https://management.azure.com" + ROOT_ID
            + "/workspaces/default/modelProviders/p/models/chat?api-version=2026-11-01",
            request.url,
        )
        self.assertEqual(1, self.root_request.call_count)
        self.assertTrue(all(call.args[1] == "GET" for call in self.root_request.call_args_list))

    def test_filtered_model_list_requires_an_existing_provider(self):
        self.root_request.return_value = response(
            body={"id": ROOT_ID, "properties": {"provisioningState": "Active"}},
        )
        missing = SimpleNamespace(
            http_response=SdkResponse(
                {"error": {"code": "ResourceNotFound"}},
                404,
                None,
            ),
            context={
                ContentDecodePolicy.CONTEXT_NAME: {
                    "error": {"code": "ResourceNotFound"}
                }
            },
        )
        self.client.send_request.return_value = missing

        code, result, _ = self.invoke([
            "aigateway", "model", "list", "-g", "rg",
            "--gateway-name", "gw", "--provider-name", "missing",
        ])

        self.assertNotEqual(0, code)
        self.assertIn("ResourceNotFound", str(result.error))
        self.assertEqual(1, self.client.send_request.call_count)

    def test_filtered_model_list_propagates_provider_lookup_failures(self):
        self.root_request.return_value = response(
            body={"id": ROOT_ID, "properties": {"provisioningState": "Active"}},
        )
        for status in (403, 500):
            with self.subTest(status=status):
                self.client.send_request.reset_mock()
                failed = SimpleNamespace(
                    http_response=SdkResponse(
                        {"error": {"code": "Failure"}},
                        status,
                        None,
                    ),
                    context={
                        ContentDecodePolicy.CONTEXT_NAME: {
                            "error": {"code": "Failure"}
                        }
                    },
                )
                self.client.send_request.return_value = failed
                code, result, _ = self.invoke([
                    "aigateway", "model", "list", "-g", "rg",
                    "--gateway-name", "gw", "--provider-name", "provider",
                ])
                self.assertNotEqual(0, code)
                self.assertIsNotNone(result.error)
                self.assertEqual(1, self.client.send_request.call_count)

    def test_empty_lists_return_without_warnings(self):
        cases = (
            (
                ["model-provider", "list"],
                [self.session({"value": []})],
            ),
            (
                ["mcp", "list"],
                [self.session({"value": []})],
            ),
            (
                ["model", "list", "--provider-name", "provider"],
                [
                    self.session({
                        "id": (
                            ROOT_ID
                            + "/workspaces/default/modelProviders/provider"
                        ),
                        "properties": {},
                    }),
                    self.session({"value": []}),
                ],
            ),
        )
        for words, replies in cases:
            with self.subTest(words=words):
                self.client.send_request.reset_mock()
                self.root_request.reset_mock()
                self.root_request.return_value = response(
                    body={
                        "id": ROOT_ID,
                        "properties": {"provisioningState": "Active"},
                    },
                )
                self.client.send_request.side_effect = replies
                code, result, errors = self.invoke([
                    "aigateway", *words, "-g", "rg",
                    "--gateway-name", "gw",
                ])
                self.assertEqual(0, code, (errors, result.error))
                self.assertEqual([], result.result)
                self.assertNotIn("WARNING", errors)

    def test_hidden_secondary_rotation_sends_bodyless_post(self):
        self.client.send_request.return_value = SimpleNamespace(
            http_response=SdkResponse(None, 204, None), context={},
        )
        code, result, _ = self.invoke([
            "aigateway", "api-key", "regenerate-secondary-key",
            "--ids", ROOT_ID + "/apiKeys/key",
        ])
        self.assertEqual(0, code, str(result.error))
        self.root_request.assert_not_called()
        self.client.send_request.assert_called_once()
        request = self.client.send_request.call_args.kwargs["request"]
        self.assertEqual("POST", request.method)
        self.assertEqual(
            "https://management.azure.com" + ROOT_ID
            + "/apiKeys/key/regenerateSecondaryKey?api-version=2026-11-01", request.url,
        )
        self.assertIsNone(request.data)

    def test_api_key_update_parses_properties_and_sends_a_patch(self):
        key_id = ROOT_ID + "/apiKeys/key"
        self.client.send_request.return_value = self.session({
            "id": key_id,
            "name": "key",
            "properties": {"state": "suspended"},
        })
        code, result, errors = self.invoke([
            "aigateway", "api-key", "update", "--ids", key_id,
            "--state", "suspended", "--primary-key", "fake-secret",
        ])
        self.assertEqual(0, code, errors)
        request = self.client.send_request.call_args.kwargs["request"]
        self.assertEqual("PATCH", request.method)
        self.assertEqual(
            "https://management.azure.com" + key_id + "?api-version=2026-11-01",
            request.url,
        )
        self.assertEqual(
            {
                "properties": {
                    "state": "suspended",
                    "primaryKey": "fake-secret",
                }
            },
            json.loads(request.data),
        )
        self.assertNotIn("fake-secret", str(result.result))


SUBNET_ID = (
    f"/subscriptions/{SUBSCRIPTION}/resourceGroups/rg-network/providers/"
    "Microsoft.Network/virtualNetworks/vnet/subnets/integration"
)


class NewRpCreateSubnetTests(NewRpCliTests):
    def create(self, *extra, name="gw"):
        return self.invoke([
            "aigateway", "create", "-g", "rg", "-n", name, "-l", "eastus2",
            "--no-wait", *extra,
        ])

    def put_request(self):
        self.root_request.assert_called_once()
        call = self.root_request.call_args
        self.assertEqual("PUT", call.args[1])
        self.assertEqual(
            "https://management.azure.com" + ROOT_ID + "?api-version=2026-11-01",
            call.args[2],
        )
        self.assertEqual(["If-None-Match=*"], call.kwargs["headers"])
        return json.loads(call.kwargs["body"])

    def test_subnet_maps_to_backend_subnet_id_without_other_network_changes(self):
        self.root_request.return_value = response(202)
        code, _, errors = self.create("--subnet", SUBNET_ID)
        self.assertEqual(0, code, errors)
        self.assertEqual({
            "type": "Microsoft.ApiManagement/aigateways", "location": "eastus2",
            "properties": {
                "publicNetworkAccess": "Enabled",
                "backend": {"subnet": {"id": SUBNET_ID}},
            },
        }, self.put_request())
        self.client.send_request.assert_not_called()

    def test_without_subnet_create_omits_sku_by_default(self):
        self.root_request.return_value = response(202)
        code, _, errors = self.create()
        self.assertEqual(0, code, errors)
        self.assertEqual({
            "type": "Microsoft.ApiManagement/aigateways", "location": "eastus2",
            "properties": {"publicNetworkAccess": "Enabled"},
        }, self.put_request())

    def test_malformed_subnet_ids_are_rejected_before_any_request(self):
        wrong_type = SUBNET_ID.replace("virtualNetworks", "networkInterfaces")
        for value in (
            "", "subnet", "/subnet", SUBNET_ID + "/extra", SUBNET_ID + "?x=1",
            SUBNET_ID.rsplit("/subnets/", 1)[0],
            SUBNET_ID.replace(SUBSCRIPTION, "sub"), wrong_type,
            SUBNET_ID.replace("integration", "bad name"),
            "https://management.azure.com" + SUBNET_ID,
        ):
            with self.subTest(value=value):
                code, result, _ = self.create("--subnet", value)
                self.assertNotEqual(0, code)
                self.assertIn("complete Microsoft.Network subnet ARM ID", str(result.error))
                self.root_request.assert_not_called()
                self.client.send_request.assert_not_called()

    def test_create_accepts_explicit_consumption_sku_and_rejects_others(self):
        self.root_request.reset_mock()
        self.root_request.return_value = response(202)
        code, _, errors = self.create("--sku", "Consumption")
        self.assertEqual(0, code, errors)
        self.assertEqual("Consumption", self.put_request()["sku"]["name"])
        for invalid_sku in ("Premium", "Standard"):
            with self.subTest(sku=invalid_sku):
                self.root_request.reset_mock()
                code, _, _ = self.create("--sku", invalid_sku)
                self.assertNotEqual(0, code)
                self.root_request.assert_not_called()

    def test_legacy_target_gets_explicit_error_not_a_silent_drop(self):
        legacy_id = ROOT_ID.replace("/aigateways/", "/service/")
        code, result, _ = self.create("--subnet", SUBNET_ID, name=legacy_id)
        self.assertNotEqual(0, code)
        self.assertIn("supported only for new-RP", str(result.error))
        self.root_request.assert_not_called()
        self.client.send_request.assert_not_called()

    def test_create_wait_and_terminal_failure_semantics_are_preserved(self):
        failed = {
            "id": ROOT_ID, "error": {"message": "Subnet is not delegated."},
            "properties": {"provisioningState": "Failed"},
        }
        self.root_request.return_value = response(201, body=failed)
        code, result, _ = self.invoke([
            "aigateway", "create", "-g", "rg", "-n", "gw", "--location", "eastus2",
            "--subnet", SUBNET_ID,
        ])
        self.assertNotEqual(0, code)
        self.assertIn("Failed", str(result.error))
        self.assertIn("Subnet is not delegated.", str(result.error))
        self.root_request.assert_called_once()
        self.assertEqual("PUT", self.root_request.call_args.args[1])

    def _patch_subscriptions(self):
        subscriptions = [
            {"id": SUBSCRIPTION, "name": "default-sub", "tenantId": "offline", "isDefault": True},
            {"id": ALT_SUBSCRIPTION, "name": "BTS4", "tenantId": "offline", "isDefault": False},
            {"id": CFG_SUBSCRIPTION, "name": "configured-sub", "tenantId": "offline", "isDefault": False},
            {"id": IDS_SUBSCRIPTION, "name": "ids-sub", "tenantId": "offline", "isDefault": False},
        ]
        fixture = patch(
            "azure.cli.core._profile.Profile.load_cached_subscriptions",
            return_value=subscriptions,
        )
        fixture.start()
        self.addCleanup(fixture.stop)

    def test_default_subscription_used_when_unscoped(self):
        self._patch_subscriptions()
        self.client.send_request.return_value = self.session({"value": []})
        code, _, errors = self.invoke(["aig", "list"])
        self.assertEqual(0, code, errors)
        request = self.client.send_request.call_args.kwargs["request"]
        self.assertIn(f"/subscriptions/{SUBSCRIPTION}/", request.url)

    def test_explicit_subscription_id_and_name_override_default_for_list_and_child_commands(self):
        self._patch_subscriptions()
        for flag_val in (ALT_SUBSCRIPTION, "BTS4"):
            with self.subTest(flag=flag_val):
                self.client.send_request.reset_mock()
                self.root_request.reset_mock()
                self.client.send_request.return_value = self.session({"value": []})
                code, _, errors = self.invoke(["aig", "list", "--subscription", flag_val])
                self.assertEqual(0, code, errors)
                request = self.client.send_request.call_args.kwargs["request"]
                self.assertIn(f"/subscriptions/{ALT_SUBSCRIPTION}/", request.url)

                self.client.send_request.reset_mock()
                self.root_request.reset_mock()
                alt_root = ROOT_ID.replace(SUBSCRIPTION, ALT_SUBSCRIPTION)
                self.root_request.return_value = response(body={"id": alt_root, "name": "gw"})
                self.client.send_request.return_value = self.session({"value": []})
                code, _, errors = self.invoke([
                    "aig", "model", "list", "-g", "rg", "--gateway-name", "gw",
                    "--subscription", flag_val,
                ])
                self.assertEqual(0, code, errors)
                self.assertIn(
                    f"/subscriptions/{ALT_SUBSCRIPTION}/",
                    self.root_request.call_args.args[2],
                )
                child_req = self.client.send_request.call_args.kwargs["request"]
                self.assertIn(f"/subscriptions/{ALT_SUBSCRIPTION}/", child_req.url)

    def test_configured_default_subscription_and_precedence_layers(self):
        self._patch_subscriptions()
        with patch.dict("os.environ", {"OFFLINE_AIGATEWAY_DEFAULTS_SUBSCRIPTION": "configured-sub"}):
            self.client.send_request.return_value = self.session({"value": []})
            code, _, errors = self.invoke(["aig", "list"])
            self.assertEqual(0, code, errors)
            request = self.client.send_request.call_args.kwargs["request"]
            self.assertIn(f"/subscriptions/{CFG_SUBSCRIPTION}/", request.url)

            self.client.send_request.reset_mock()
            code, _, errors = self.invoke(["aig", "list", "--subscription", "BTS4"])
            self.assertEqual(0, code, errors)
            request = self.client.send_request.call_args.kwargs["request"]
            self.assertIn(f"/subscriptions/{ALT_SUBSCRIPTION}/", request.url)

            self.client.send_request.reset_mock()
            self.root_request.reset_mock()
            ids_root = ROOT_ID.replace(SUBSCRIPTION, IDS_SUBSCRIPTION)
            ids_model = ids_root + "/workspaces/default/modelProviders/openai/models/chat"
            self.client.send_request.return_value = self.session({"id": ids_model, "name": "chat"})
            code, _, errors = self.invoke(["aig", "model", "show", "--ids", ids_model])
            self.assertEqual(0, code, errors)
            child_req = self.client.send_request.call_args.kwargs["request"]
            self.assertIn(f"/subscriptions/{IDS_SUBSCRIPTION}/", child_req.url)

            self.client.send_request.reset_mock()
            self.root_request.reset_mock()
            ids_provider = ids_root + "/workspaces/default/modelProviders/openai"
            self.client.send_request.return_value = self.session({"value": []})
            with patch("sys.stdin", io.StringIO(json.dumps({"id": ids_provider}))):
                code, _, errors = self.invoke(["aig", "model", "list"])
            self.assertEqual(0, code, errors)
            child_req = self.client.send_request.call_args.kwargs["request"]
            self.assertIn(f"/subscriptions/{IDS_SUBSCRIPTION}/", child_req.url)

    def test_subscription_id_takes_precedence_over_display_name_and_duplicate_names_fail(self):
        subscriptions = [
            {"id": SUBSCRIPTION, "name": ALT_SUBSCRIPTION, "tenantId": "offline", "isDefault": True},
            {"id": ALT_SUBSCRIPTION, "name": "dup-sub", "tenantId": "offline", "isDefault": False},
            {"id": CFG_SUBSCRIPTION, "name": "dup-sub", "tenantId": "offline", "isDefault": False},
        ]
        with patch(
            "azure.cli.core._profile.Profile.load_cached_subscriptions",
            return_value=subscriptions,
        ):
            self.client.send_request.return_value = self.session({"value": []})
            code, _, errors = self.invoke(["aig", "list", "--subscription", ALT_SUBSCRIPTION])
            self.assertEqual(0, code, errors)
            request = self.client.send_request.call_args.kwargs["request"]
            self.assertIn(f"/subscriptions/{ALT_SUBSCRIPTION}/", request.url)

            self.client.send_request.reset_mock()
            code, result, _ = self.invoke(["aig", "list", "--subscription", "dup-sub"])
            self.assertNotEqual(0, code)
            self.assertIn("Multiple subscriptions found with name 'dup-sub'", str(result.error))
            self.client.send_request.assert_not_called()

    def test_api_version_flag_and_env_fallback_to_2025_09_01_preview(self):
        provider_id = ROOT_ID + "/workspaces/default/modelProviders/custom"
        self.client.send_request.return_value = self.session({
            "id": provider_id, "properties": {"kind": "Custom"},
        })
        code, _, errors = self.invoke([
            "aigateway", "model-provider", "update", "--ids", provider_id,
            "--api-version", "2025-09-01-preview",
            "--custom", json.dumps({
                "endpoint": "https://example.test",
                "authentication": {
                    "kind": "ApiKey",
                    "api_key": {"header_name": "Authorization", "value": "fake-secret"},
                },
            }),
        ])
        self.assertEqual(0, code, errors)
        request = self.client.send_request.call_args_list[-1].kwargs["request"]
        self.assertEqual(
            "https://management.azure.com" + provider_id + "?api-version=2025-09-01-preview",
            request.url,
        )
        self.assertEqual({
            "properties": {"custom": {
                "endpoint": "https://example.test",
                "authentication": {
                    "kind": "ApiKey",
                    "apiKey": {"headerName": "Authorization", "value": "fake-secret"},
                },
            }},
        }, json.loads(request.data))

        self.client.send_request.reset_mock()
        self.client.send_request.side_effect = [
            self.session({
                "id": provider_id,
                "properties": {
                    "kind": "Custom",
                    "custom": {
                        "endpoint": "https://old.example",
                        "authentication": {
                            "kind": "ApiKey",
                            "apiKey": {
                                "headerName": "Authorization",
                                "value": "old",
                            },
                        },
                    },
                },
            }),
            self.session({
                "id": provider_id,
                "properties": {"kind": "Custom"},
            }),
        ]
        code, _, errors = self.invoke([
            "aigateway", "model-provider", "update", "--ids", provider_id,
            "--api-version", "2025-09-01-preview",
            "--custom", json.dumps({
                "endpoint": {"url": "https://example.test"},
            }),
            "--authentication", json.dumps({
                "headers": [{
                    "name": "Authorization",
                    "value": "fake-secret",
                }],
            }),
        ])
        self.assertEqual(0, code, errors)
        request = self.client.send_request.call_args_list[-1].kwargs["request"]
        self.assertEqual({
            "properties": {
                "custom": {
                    "endpoint": "https://example.test",
                    "authentication": {
                        "kind": "ApiKey",
                        "apiKey": {
                            "headerName": "Authorization",
                            "value": "fake-secret",
                        },
                    },
                },
            },
        }, json.loads(request.data))

        self.root_request.reset_mock()
        self.root_request.return_value = response(body={"id": ROOT_ID, "name": "gw"})
        with patch.dict("os.environ", {"AZURE_AIGATEWAY_API_VERSION": "2025-09-01-preview"}):
            code, _, errors = self.invoke(["aigateway", "show", "-g", "rg", "-n", "gw"])
        self.assertEqual(0, code, errors)
        self.assertEqual(
            "https://management.azure.com" + ROOT_ID + "?api-version=2025-09-01-preview",
            self.root_request.call_args.args[2],
        )

    def test_api_version_flag_does_not_leak_between_invocations(self):
        cli = self.create_cli()
        self.root_request.return_value = response(body={"id": ROOT_ID, "name": "gw"})
        args = ["aigateway", "show", "--ids", ROOT_ID]
        for configured, environment, expected in (
            ("", "", "2026-11-01"),
            ("2026-01-01", "", "2026-01-01"),
            ("2026-01-01", "2026-02-01", "2026-02-01"),
        ):
            with self.subTest(expected=expected), patch.dict("os.environ", {
                "AZURE_AIGATEWAY_API_VERSION": environment,
                "OFFLINE_AIGATEWAY_AIGATEWAY_API_VERSION": configured,
            }):
                code, _, errors = self.invoke([*args, "--api-version", "2025-09-01-preview"], cli)
                self.assertEqual(0, code, errors)
                self.assertEqual("2025-09-01-preview", self.root_request.call_args.args[2].rsplit("=", 1)[-1])

                code, _, errors = self.invoke(args, cli)
                self.assertEqual(0, code, errors)
                self.assertEqual(expected, self.root_request.call_args.args[2].rsplit("=", 1)[-1])

    def test_at_file_json_validation_reports_file_line_and_column_without_breaking_shorthand(self):
        from pathlib import Path

        base_dir = Path(self.config.name)
        bad_json = base_dir / "bad-backends.json"
        bad_json.write_text('[{"resource_id": "/models/a", priority: 1}]', encoding="utf-8")

        alias_id = ROOT_ID + "/workspaces/default/aliases/chat"
        code, result, _ = self.invoke([
            "aigateway", "model-alias", "create", "-g", "rg", "--gateway-name", "gw", "-n", "chat",
            "--backend-models", f"@{bad_json}",
        ])
        self.assertNotEqual(0, code)
        err_msg = str(result.error)
        self.assertIn(f"Invalid JSON in '{bad_json}'", err_msg)
        self.assertIn("line 1", err_msg)
        self.assertNotIn("Shorthand Syntax Error", err_msg)
        self.client.send_request.assert_not_called()

        self.root_request.return_value = response(
            body={"id": ROOT_ID, "properties": {"provisioningState": "Active"}},
        )
        good_json = base_dir / "good-backends.json"
        model_id = ROOT_ID + "/workspaces/default/modelProviders/p/models/m"
        good_json.write_text(
            json.dumps([{"resourceId": model_id, "priority": 1, "weight": 100}]),
            encoding="utf-8",
        )
        missing_resp = SimpleNamespace(
            http_response=SdkResponse({"error": {"code": "ResourceNotFound"}}, 404, None),
            context={ContentDecodePolicy.CONTEXT_NAME: {"error": {"code": "ResourceNotFound"}}},
        )
        self.client.send_request.side_effect = [
            missing_resp,
            self.session({"id": alias_id, "name": "chat", "properties": {}}),
        ]
        code, result, errors = self.invoke([
            "aigateway", "model-alias", "create", "-g", "rg", "--gateway-name", "gw", "-n", "chat",
            "--backend-models", f"@{good_json}",
        ])
        self.assertEqual(0, code, (errors, result.error))

        self.client.send_request.reset_mock()
        self.client.send_request.side_effect = [
            missing_resp,
            self.session({"id": alias_id, "name": "chat", "properties": {}}),
        ]
        code, result, errors = self.invoke([
            "aigateway", "model-alias", "create", "-g", "rg", "--gateway-name", "gw", "-n", "chat",
            "--backend-models", f"[{{resourceId:{model_id},priority:1,weight:100}}]",
        ])
        self.assertEqual(0, code, (errors, result.error))


ALT_SUBSCRIPTION = "00000000-0000-0000-0000-000000000002"
CFG_SUBSCRIPTION = "00000000-0000-0000-0000-000000000003"
IDS_SUBSCRIPTION = "00000000-0000-0000-0000-000000000004"
