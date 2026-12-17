# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import json
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from knack.cli import CLI

from azure.core import PipelineClient
from azure.core.pipeline.policies import ContentDecodePolicy, SansIOHTTPPolicy
from azure.core.pipeline.transport import HttpResponse, HttpTransport
from azure.cli.core.aaz import AAZUndefined
from azure.cli.core.aaz._command_ctx import AAZCommandCtx
from azure.mgmt.resource.resources import ResourceManagementClient

from azext_documentdb.aaz.latest.documentdb.mongocluster import Create, Update
from azext_documentdb.aaz.latest.documentdb import mongocluster
from azext_documentdb.aaz.latest.documentdb.mongocluster import firewall_rule, identity, microsoft_entra_user
from azext_documentdb.aaz.latest.documentdb.mongocluster.firewall_rule import Create as FirewallRuleCreate
from azext_documentdb.custom import ReplicaPromote, Restore


class _ResourceResponse(HttpResponse):

    def __init__(self, request, resource):
        super().__init__(request, None)
        self.status_code = 200
        self.headers = {"content-type": "application/json"}
        self.content_type = "application/json"
        self._body = json.dumps(resource).encode("utf-8")

    def body(self):
        return self._body

    def stream_download(self, pipeline, **kwargs):
        raise AssertionError("Streaming is not expected for these management requests.")


class AAZRequestTestMixin:

    _SUBSCRIPTION_ID = "00000000-0000-0000-0000-000000000000"
    _RESOURCE_GROUP_ID = "/subscriptions/" + _SUBSCRIPTION_ID + "/resourceGroups/test-rg"
    _CLUSTER_ID = _RESOURCE_GROUP_ID + "/providers/Microsoft.DocumentDB/mongoClusters/test-cluster"
    _SOURCE_ID = _RESOURCE_GROUP_ID + "/providers/Microsoft.DocumentDB/mongoClusters/source-cluster"
    _IDENTITY_ID = (
        _RESOURCE_GROUP_ID + "/providers/Microsoft.ManagedIdentity/userAssignedIdentities/test-cmk"
    )
    _BASE_URL = "https://management.example.test"

    def _create_command(self, command_type, **command_args):
        command = command_type(loader=Mock(cli_ctx=Mock(spec=CLI, enable_color=False)))
        command.load_arguments()
        # Replay parser defaults so omission tests detect accidentally introduced defaults.
        defaults = {
            name: argument.type.settings["default"] for name, argument in command.arguments.items()
            if argument.type.settings.get("default", AAZUndefined) != AAZUndefined
        }
        with patch("azure.cli.core.aaz._command_ctx.Profile"):
            command.ctx = AAZCommandCtx(
                command.cli_ctx,
                command.get_arguments_schema(),
                {
                    **defaults,
                    "subscription": self._SUBSCRIPTION_ID,
                    "resource_group": "test-rg",
                    **command_args,
                },
                no_wait_arg="no_wait",
            )
        command.ctx.format_args()
        if hasattr(command, "SubresourceSelector"):
            command.SubresourceSelector(ctx=command.ctx, name="subresource")
        return command

    def _execute_requests(self, command, responses):
        request_builder = PipelineClient(
            self._BASE_URL,
            transport=Mock(spec=HttpTransport),
            user_agent_policy=SansIOHTTPPolicy(),
        )
        # Keep the real URL, query and JSON encoding; intercept only sending and polling.
        client = Mock(wraps=request_builder)
        client.send_request = Mock(side_effect=[
            Mock(
                http_response=Mock(status_code=status),
                context={ContentDecodePolicy.CONTEXT_NAME: resource},
            )
            for status, resource in responses
        ])
        client.build_lro_polling = Mock()
        command.ctx.get_http_client = Mock(return_value=client)

        operations = command._execute_operations()
        if operations is not None:
            list(operations)

        self.assertEqual(len(responses), client.send_request.call_count)
        requests = [call.kwargs["request"] for call in client.send_request.call_args_list]
        for call in client.send_request.call_args_list:
            self.assertFalse(call.kwargs["stream"])
        return requests, client

    def _send_request(self, command, initial_resource=None):
        responses = []
        if initial_resource is not None:
            responses.append((200, initial_resource))
        responses.append((202, None))
        requests, client = self._execute_requests(command, responses)
        return requests[-1], client

    def _assert_request(self, request, method, path):
        url = urlsplit(request.url)
        self.assertEqual(method, request.method)
        self.assertEqual(self._BASE_URL, url.scheme + "://" + url.netloc)
        self.assertEqual(path, url.path)
        self.assertEqual({"api-version": ["2026-10-15-preview"]}, parse_qs(url.query))


class StableApiRequestTest(AAZRequestTestMixin, unittest.TestCase):

    def test_create_request_omits_unspecified_storage_type(self):
        command = self._create_command(
            Create,
            cluster_name="test-cluster",
            location="eastus2",
            admin_user="testadmin",
            admin_password="unit-test-password",
            tier="M30",
            storage_size=128,
            shard_count=1,
            high_availability="Disabled",
        )

        request, _ = self._send_request(command)

        self.assertEqual({
            "location": "eastus2",
            "properties": {
                "administrator": {
                    "userName": "testadmin",
                    "password": "unit-test-password",
                },
                "compute": {"tier": "M30"},
                "storage": {"sizeGb": 128},
                "sharding": {"shardCount": 1},
                "highAvailability": {"targetMode": "Disabled"},
            },
        }, json.loads(request.body))
        self._assert_request(request, "PUT", self._CLUSTER_ID)

    def test_tags_only_update_request_preserves_existing_storage_type(self):
        command = self._create_command(
            Update,
            cluster_name="test-cluster",
            tags={"environment": "after", "owner": "cli"},
        )
        initial_resource = {
            "id": self._CLUSTER_ID,
            "name": "test-cluster",
            "type": "Microsoft.DocumentDB/mongoClusters",
            "location": "eastus2",
            "tags": {"environment": "before"},
            "properties": {
                "provisioningState": "Succeeded",
                "storage": {"sizeGb": 128, "type": "PremiumSSD"},
            },
        }

        request, client = self._send_request(command, initial_resource=initial_resource)

        self.assertEqual({
            "location": "eastus2",
            "tags": {"environment": "after", "owner": "cli"},
            "properties": {
                "storage": {"sizeGb": 128, "type": "PremiumSSD"},
            },
        }, json.loads(request.body))
        get_request = client.send_request.call_args_list[0].kwargs["request"]
        self._assert_request(get_request, "GET", self._CLUSTER_ID)
        self._assert_request(request, "PATCH", self._CLUSTER_ID)

    def test_restore_cmk_request_preserves_omitted_auth_and_target_configuration(self):
        key_url = "https://example.vault.azure.net/keys/documentdb-cmk"
        command = self._create_command(
            Restore,
            cluster_name="test-cluster",
            location="eastus2",
            source_cluster=self._SOURCE_ID,
            restore_time="2026-06-30T10:00:00Z",
            mi_user_assigned=[self._IDENTITY_ID],
            encryption={
                "customer_managed_key_encryption": {
                    "key_encryption_key_identity": {
                        "identity_type": "UserAssignedIdentity",
                        "user_assigned_identity_resource_id": self._IDENTITY_ID,
                    },
                    "key_encryption_key_url": key_url,
                },
            },
            tags={"environment": "restored", "description": "CMK restore"},
            storage_type="PremiumSSDv2",
            public_network_access="Disabled",
        )

        request, _ = self._send_request(command)

        self.assertEqual({
            "identity": {
                "type": "UserAssigned",
                "userAssignedIdentities": {self._IDENTITY_ID: {}},
            },
            "location": "eastus2",
            "tags": {"environment": "restored", "description": "CMK restore"},
            "properties": {
                "createMode": "PointInTimeRestore",
                "restoreParameters": {
                    "sourceResourceId": self._SOURCE_ID,
                    "pointInTimeUTC": "2026-06-30T10:00:00Z",
                },
                "encryption": {
                    "customerManagedKeyEncryption": {
                        "keyEncryptionKeyIdentity": {
                            "identityType": "UserAssignedIdentity",
                            "userAssignedIdentityResourceId": self._IDENTITY_ID,
                        },
                        "keyEncryptionKeyUrl": key_url,
                    },
                },
                "storage": {"type": "PremiumSSDv2"},
                "publicNetworkAccess": "Disabled",
            },
        }, json.loads(request.body))
        self.assertEqual("application/json", request.headers["Content-Type"])
        self._assert_request(request, "PUT", self._CLUSTER_ID)

    def test_planned_promotion_checks_source_then_sends_nested_properties(self):
        command = self._create_command(
            ReplicaPromote,
            name="test-cluster",
            source_cluster="source-cluster",
            mode="Switchover",
            promote_option="Planned",
        )
        transport = Mock(spec=HttpTransport)
        transport.send.side_effect = lambda request, **kwargs: _ResourceResponse(
            request, {"properties": {"replica": {"sourceResourceId": self._SOURCE_ID}}},
        )
        resource_client = ResourceManagementClient(
            Mock(),
            self._SUBSCRIPTION_ID,
            base_url=self._BASE_URL,
            transport=transport,
            authentication_policy=SansIOHTTPPolicy(),
            user_agent_policy=SansIOHTTPPolicy(),
        )

        with patch(
                "azure.cli.core.commands.client_factory.get_mgmt_service_client",
                return_value=resource_client):
            request, client = self._send_request(command)

        transport.send.assert_called_once()
        source_request = transport.send.call_args.args[0]
        self.assertEqual({
            "properties": {"mode": "Switchover", "promoteOption": "Planned"},
        }, json.loads(request.body))
        client.build_lro_polling.assert_called_once()
        polling_call = client.build_lro_polling.call_args
        self.assertEqual({"final-state-via": "location"}, polling_call.kwargs["lro_options"])
        self.assertIsNone(polling_call.args[2](Mock()))
        for current, method, path in (
                (source_request, "GET", self._CLUSTER_ID),
                (request, "POST", self._CLUSTER_ID + "/promote")):
            with self.subTest(method=method):
                self._assert_request(current, method, path)

    def test_firewall_rule_request_preserves_subresource_route_and_ip_range(self):
        command = self._create_command(
            FirewallRuleCreate,
            cluster_name="test-cluster",
            firewall_rule_name="AllowOffice",
            start_ip_address="203.0.113.1",
            end_ip_address="203.0.113.9",
        )

        request, _ = self._send_request(command)

        self.assertEqual({
            "properties": {
                "startIpAddress": "203.0.113.1",
                "endIpAddress": "203.0.113.9",
            },
        }, json.loads(request.body))
        self._assert_request(request, "PUT", self._CLUSTER_ID + "/firewallRules/AllowOffice")

    def test_read_and_wait_operations_use_october_api_and_existing_routes(self):
        firewall_args = {"cluster_name": "test-cluster", "firewall_rule_name": "AllowOffice"}
        user_args = {"cluster_name": "test-cluster", "object_id": "11111111-1111-1111-1111-111111111111"}
        user_path = self._CLUSTER_ID + "/users/" + user_args["object_id"]
        firewall_path = self._CLUSTER_ID + "/firewallRules/AllowOffice"
        cluster = {"id": self._CLUSTER_ID, "location": "eastus2", "identity": {"type": "None"}}
        cases = (
            (mongocluster.ListConnectionStrings, {"cluster_name": "test-cluster"}, "POST",
             self._CLUSTER_ID + "/listConnectionStrings", {"connectionStrings": []}),
            (firewall_rule.List, {"cluster_name": "test-cluster"}, "GET",
             self._CLUSTER_ID + "/firewallRules", {"value": []}),
            (firewall_rule.Show, firewall_args, "GET", firewall_path, {"id": firewall_path}),
            (microsoft_entra_user.List, {"cluster_name": "test-cluster"}, "GET",
             self._CLUSTER_ID + "/users", {"value": []}),
            (microsoft_entra_user.Show, user_args, "GET", user_path, {"id": user_path}),
            (identity.Show, {"cluster_name": "test-cluster"}, "GET", self._CLUSTER_ID, cluster),
            (identity.List, {"cluster_name": "test-cluster"}, "GET", self._CLUSTER_ID, cluster),
            (mongocluster.Wait, {"cluster_name": "test-cluster"}, "GET", self._CLUSTER_ID, cluster),
            (firewall_rule.Wait, firewall_args, "GET", firewall_path, {"id": firewall_path}),
            (microsoft_entra_user.Wait, user_args, "GET", user_path, {"id": user_path}),
            (identity.Wait, {"cluster_name": "test-cluster"}, "GET", self._CLUSTER_ID, cluster),
        )
        for command_type, arguments, method, path, response in cases:
            with self.subTest(command=command_type.AZ_NAME):
                command = self._create_command(command_type, **arguments)
                requests, client = self._execute_requests(command, [(200, response)])

                self._assert_request(requests[0], method, path)
                self.assertIsNone(requests[0].body)
                client.build_lro_polling.assert_not_called()
                self.assertIsNotNone(command._output())

    def test_name_availability_uses_october_api_and_resource_type(self):
        command = self._create_command(
            mongocluster.CheckNameAvailability, location="eastus2", name="test-cluster",
        )
        response = {"nameAvailable": True}

        requests, _ = self._execute_requests(command, [(200, response)])

        self._assert_request(
            requests[0], "POST",
            "/subscriptions/" + self._SUBSCRIPTION_ID
            + "/providers/Microsoft.DocumentDB/locations/eastus2/checkMongoClusterNameAvailability",
        )
        self.assertEqual({
            "name": "test-cluster", "type": "Microsoft.DocumentDB/mongoClusters",
        }, json.loads(requests[0].body))
        self.assertEqual(response, command._output())

    def test_delete_operations_use_october_api_without_request_bodies(self):
        object_id = "11111111-1111-1111-1111-111111111111"
        cases = (
            (mongocluster.Delete, {}, self._CLUSTER_ID),
            (firewall_rule.Delete, {"firewall_rule_name": "AllowOffice"},
             self._CLUSTER_ID + "/firewallRules/AllowOffice"),
            (microsoft_entra_user.Remove, {"object_id": object_id},
             self._CLUSTER_ID + "/users/" + object_id),
        )
        for command_type, arguments, path in cases:
            with self.subTest(command=command_type.AZ_NAME):
                command = self._create_command(
                    command_type, cluster_name="test-cluster", **arguments,
                )

                request, client = self._send_request(command)

                self._assert_request(request, "DELETE", path)
                self.assertIsNone(request.body)
                client.build_lro_polling.assert_called_once()

    def test_firewall_update_uses_october_get_then_put_and_preserves_other_endpoint(self):
        path = self._CLUSTER_ID + "/firewallRules/AllowOffice"
        command = self._create_command(
            firewall_rule.Update, cluster_name="test-cluster", firewall_rule_name="AllowOffice",
            end_ip_address="203.0.113.10",
        )
        initial = {
            "id": path,
            "properties": {"startIpAddress": "203.0.113.1", "endIpAddress": "203.0.113.9"},
        }

        request, client = self._send_request(command, initial_resource=initial)

        self._assert_request(client.send_request.call_args_list[0].kwargs["request"], "GET", path)
        self._assert_request(request, "PUT", path)
        self.assertEqual({
            "properties": {"startIpAddress": "203.0.113.1", "endIpAddress": "203.0.113.10"},
        }, json.loads(request.body))

    def test_entra_assignment_uses_october_api_and_existing_role_shape(self):
        object_id = "11111111-1111-1111-1111-111111111111"
        command = self._create_command(
            microsoft_entra_user.Assign, cluster_name="test-cluster", object_id=object_id,
            identity_provider={"microsoft_entra_id": {"principal_type": "user"}},
            roles=[{"db": "admin", "role": "root"}],
        )

        request, _ = self._send_request(command)

        self._assert_request(request, "PUT", self._CLUSTER_ID + "/users/" + object_id)
        self.assertEqual({
            "properties": {
                "identityProvider": {
                    "type": "MicrosoftEntraID", "properties": {"principalType": "user"},
                },
                "roles": [{"db": "admin", "role": "root"}],
            },
        }, json.loads(request.body))


if __name__ == "__main__":
    unittest.main()
