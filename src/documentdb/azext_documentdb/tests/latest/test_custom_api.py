# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import argparse
import json
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from knack.cli import CLI
from knack.parser import CLICommandParser

from azure.core import PipelineClient
from azure.core.pipeline.policies import ContentDecodePolicy, SansIOHTTPPolicy
from azure.core.pipeline.transport import HttpTransport
from azure.cli.core.aaz._command_ctx import AAZCommandCtx
from azure.cli.core.azclierror import InvalidArgumentValueError
from azure.cli.core.profiles import ResourceType

from azext_documentdb import DocumentdbCommandsLoader
from azext_documentdb.aaz.latest.documentdb.mongocluster.microsoft_entra_user import Assign as GeneratedUserAssign
from azext_documentdb.custom import (
    ReplicaCreate, ReplicaPromote, ResetPassword, Restore, UserAssign, _get_cluster_resource,
)


class CustomApiRequestTest(unittest.TestCase):

    _SUBSCRIPTION_ID = "00000000-0000-0000-0000-000000000000"
    _RESOURCE_GROUP_ID = "/subscriptions/" + _SUBSCRIPTION_ID + "/resourceGroups/test-rg"
    _CLUSTER_ID = _RESOURCE_GROUP_ID + "/providers/Microsoft.DocumentDB/mongoClusters/test-cluster"
    _SOURCE_ID = _RESOURCE_GROUP_ID + "/providers/Microsoft.DocumentDB/mongoClusters/source-cluster"
    _BASE_URL = "https://management.example.test"

    def _create_command(self, command_type, **command_args):
        command = command_type(cli_ctx=Mock(spec=CLI, enable_color=False))
        with patch("azure.cli.core.aaz._command_ctx.Profile"):
            command.ctx = AAZCommandCtx(
                command.cli_ctx,
                command.get_arguments_schema(),
                {
                    "subscription": self._SUBSCRIPTION_ID,
                    "resource_group": "test-rg",
                    **command_args,
                },
                no_wait_arg="no_wait",
            )
        command.ctx.format_args()
        return command

    def _prepare_client(self, command, initial_resource=None):
        request_builder = PipelineClient(
            self._BASE_URL,
            transport=Mock(spec=HttpTransport),
            user_agent_policy=SansIOHTTPPolicy(),
        )
        client = Mock(wraps=request_builder)
        responses = []
        if initial_resource is not None:
            responses.append(Mock(
                http_response=Mock(status_code=200),
                context={ContentDecodePolicy.CONTEXT_NAME: initial_resource},
            ))
        responses.append(Mock(http_response=Mock(status_code=202)))
        client.send_request = Mock(side_effect=responses)
        client.build_lro_polling = Mock()
        command.ctx.get_http_client = Mock(return_value=client)
        return client

    def _assert_request(self, request, method, path):
        url = urlsplit(request.url)
        self.assertEqual(method, request.method)
        self.assertEqual(self._BASE_URL, url.scheme + "://" + url.netloc)
        self.assertEqual(path, url.path)
        self.assertEqual({"api-version": ["2026-10-15-preview"]}, parse_qs(url.query))

    @staticmethod
    def _argument_parser(command):
        command.load_arguments()
        parser = argparse.ArgumentParser()
        for argument in command.arguments.values():
            CLICommandParser._add_argument(parser, argument)
        return parser

    def test_auxiliary_lookup_uses_october_api_and_cli_management_factory(self):
        cli_ctx = Mock(spec=CLI)
        client = Mock()
        with patch(
                "azure.cli.core.commands.client_factory.get_mgmt_service_client",
                return_value=client) as factory:
            resource = _get_cluster_resource(cli_ctx, self._SOURCE_ID)

        factory.assert_called_once_with(cli_ctx, ResourceType.MGMT_RESOURCE_RESOURCES)
        client.resources.get_by_id.assert_called_once_with(self._SOURCE_ID, "2026-10-15-preview")
        self.assertIs(client.resources.get_by_id.return_value, resource)

    def test_wrappers_reject_failover_input_and_preserve_argument_whitelists(self):
        common = {"cluster_name", "resource_group", "no_wait"}
        cases = (
            (Restore, common | {
                "location", "source_cluster", "restore_time", "admin_user", "admin_password",
                "auth_allowed_modes", "mi_user_assigned", "encryption", "storage_type",
                "public_network_access", "tags",
            }, ["-n", "test-cluster", "-g", "test-rg", "-l", "eastus2",
                "--source-cluster", "source-cluster", "--restore-time", "2026-06-30T10:00:00Z"]),
            (ReplicaCreate, common | {"location", "source_cluster"},
             ["-n", "test-cluster", "-g", "test-rg", "-l", "eastus2",
              "--source-cluster", "source-cluster"]),
            (ResetPassword, common | {"admin_password"},
             ["-n", "test-cluster", "-g", "test-rg", "--password", "unit-test-password"]),
        )
        for command_type, expected, arguments in cases:
            with self.subTest(command=command_type.__name__):
                command = command_type(cli_ctx=Mock(spec=CLI, enable_color=False))
                parser = self._argument_parser(command)
                self.assertEqual(expected, set(command.arguments))
                parser.parse_args(arguments)
                with patch.object(parser, "error", side_effect=ValueError) as error:
                    with self.assertRaises(ValueError):
                        parser.parse_args(arguments + ["--service-managed-failover-mode", "Enabled"])
                self.assertIn("unrecognized arguments: --service-managed-failover-mode", error.call_args.args[0])

    def test_replica_create_resolves_source_without_copying_source_configuration(self):
        for source in ("source-cluster", self._SOURCE_ID.replace("test-rg", "source-rg")):
            with self.subTest(source=source):
                source_id = self._SOURCE_ID if source == "source-cluster" else source
                command = self._create_command(
                    ReplicaCreate, cluster_name="test-cluster", location="centralus",
                    source_cluster=source, no_wait=True,
                )
                client = self._prepare_client(command)
                with patch("azext_documentdb.custom._get_cluster_resource", return_value=Mock(
                        location="eastus2",
                        properties={"serviceManagedFailover": {"mode": "Enabled"}},
                )) as lookup:
                    list(command._execute_operations())

                lookup.assert_called_once_with(command.cli_ctx, source_id)
                client.send_request.assert_called_once()
                request = client.send_request.call_args.kwargs["request"]
                self._assert_request(request, "PUT", self._CLUSTER_ID)
                self.assertEqual({
                    "location": "centralus",
                    "properties": {
                        "createMode": "GeoReplica",
                        "replicaParameters": {
                            "sourceResourceId": source_id,
                            "sourceLocation": "eastus2",
                        },
                    },
                }, json.loads(request.body))
                self.assertTrue(client.build_lro_polling.call_args.args[0])

    def test_reset_password_preflight_supplies_administrator_to_get_patch_flow(self):
        command = self._create_command(
            ResetPassword, cluster_name="test-cluster", admin_password="unit-test-password",
        )
        client = self._prepare_client(command, initial_resource={
            "id": self._CLUSTER_ID,
            "location": "eastus2",
            "properties": {
                "storage": {"sizeGb": 128, "type": "PremiumSSD"},
                "provisioningState": "Succeeded",
            },
        })
        with patch("azext_documentdb.custom._get_cluster_resource", return_value=Mock(
                properties={"administrator": {"userName": "existingadmin"}},
        )) as lookup:
            list(command._execute_operations())

        lookup.assert_called_once_with(command.cli_ctx, self._CLUSTER_ID)
        self.assertEqual(2, client.send_request.call_count)
        get_request, patch_request = [
            call.kwargs["request"] for call in client.send_request.call_args_list
        ]
        self._assert_request(get_request, "GET", self._CLUSTER_ID)
        self._assert_request(patch_request, "PATCH", self._CLUSTER_ID)
        self.assertEqual({
            "location": "eastus2",
            "properties": {
                "administrator": {"userName": "existingadmin", "password": "unit-test-password"},
                "storage": {"sizeGb": 128, "type": "PremiumSSD"},
            },
        }, json.loads(patch_request.body))

    def test_forced_promotion_matches_source_case_insensitively_and_nests_payload(self):
        command = self._create_command(
            ReplicaPromote, name="test-cluster", source_cluster="source-cluster",
            mode="Switchover", promote_option="Forced", no_wait=True,
        )
        client = self._prepare_client(command)
        with patch("azext_documentdb.custom._get_cluster_resource", return_value=Mock(
                properties={"replica": {"sourceResourceId": self._SOURCE_ID.upper()}},
        )) as lookup:
            list(command._execute_operations())

        lookup.assert_called_once_with(command.cli_ctx, self._CLUSTER_ID)
        client.send_request.assert_called_once()
        request = client.send_request.call_args.kwargs["request"]
        self._assert_request(request, "POST", self._CLUSTER_ID + "/promote")
        self.assertEqual({
            "properties": {"mode": "Switchover", "promoteOption": "Forced"},
        }, json.loads(request.body))
        polling_call = client.build_lro_polling.call_args
        self.assertTrue(polling_call.args[0])
        self.assertEqual({"final-state-via": "location"}, polling_call.kwargs["lro_options"])
        self.assertIsNone(polling_call.args[2](Mock()))

    def test_planned_and_forced_promotions_reject_missing_or_mismatched_source_before_post(self):
        for option in ("Planned", "Forced"):
            for properties in (
                    None, {"replica": {}},
                    {"replica": {"sourceResourceId": self._SOURCE_ID + "-other"}}):
                with self.subTest(option=option, properties=properties):
                    command = self._create_command(
                        ReplicaPromote, name="test-cluster", source_cluster=self._SOURCE_ID,
                        promote_option=option,
                    )
                    client = self._prepare_client(command)
                    with patch("azext_documentdb.custom._get_cluster_resource",
                               return_value=Mock(properties=properties)):
                        with self.assertRaisesRegex(InvalidArgumentValueError, "Promotion aborted"):
                            list(command._execute_operations())
                    client.send_request.assert_not_called()
                    client.build_lro_polling.assert_not_called()

    def test_entra_registered_wrapper_preserves_aliases_and_nested_role_payload(self):
        # Preload the generated command so inherited caches cannot hide the wrapper's --type argument.
        generated = GeneratedUserAssign(cli_ctx=Mock(spec=CLI, enable_color=False))
        generated.load_arguments()
        self.assertNotIn("principal_type", generated.arguments)
        loader = DocumentdbCommandsLoader(
            cli_ctx=Mock(spec=CLI, enable_color=False, cloud=Mock(profile="latest")),
        )
        command_name = "documentdb mongocluster microsoft-entra-user assign"
        table = loader.load_command_table(command_name.split())
        self.assertIsInstance(table[command_name], UserAssign)
        object_id = "11111111-1111-1111-1111-111111111111"
        for alias, principal_type, expected_type in (
                ("--object-id", "User", "user"),
                ("--name", "ServicePrincipal", "servicePrincipal"),
                ("-n", "User", "user")):
            with self.subTest(alias=alias, principal_type=principal_type):
                arguments = vars(self._argument_parser(table[command_name]).parse_args([
                    "--cluster-name", "test-cluster", "-g", "test-rg", alias, object_id,
                    "--type", principal_type, "--role", "db=admin", "role=root",
                ]))
                command = self._create_command(UserAssign, **arguments)
                client = self._prepare_client(command)
                list(command._execute_operations())

                client.send_request.assert_called_once()
                request = client.send_request.call_args.kwargs["request"]
                self._assert_request(request, "PUT", self._CLUSTER_ID + "/users/" + object_id)
                self.assertEqual({
                    "properties": {
                        "identityProvider": {
                            "type": "MicrosoftEntraID",
                            "properties": {"principalType": expected_type},
                        },
                        "roles": [{"db": "admin", "role": "root"}],
                    },
                }, json.loads(request.body))
        self.assertTrue(generated.get_arguments_schema().identity_provider._registered)


if __name__ == "__main__":
    unittest.main()
