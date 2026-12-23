# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import json
import unittest
from copy import deepcopy
from unittest.mock import Mock, patch
from urllib.parse import quote

from knack.cli import CLI
from vcr import VCR
from vcr.cassette import Cassette
from vcr.request import Request

from azure.cli.core.aaz._command_ctx import AAZCommandCtx
from azure.cli.core.azclierror import InvalidArgumentValueError

from azext_documentdb.aaz.latest.documentdb.mongocluster import Create, Update
from azext_documentdb.custom import Restore
from azext_documentdb.tests.latest import test_documentdb as scenario_tests
from azext_documentdb.tests.latest.test_documentdb import (
    MongoClusterOperationTokenReplacer, MongoClusterPasswordReplacer,
)


class RestoreTest(unittest.TestCase):

    _SUBSCRIPTION_ID = "00000000-0000-0000-0000-000000000000"
    _SOURCE_ID = (
        "/subscriptions/00000000-0000-0000-0000-000000000000/"
        "resourceGroups/source-rg/providers/Microsoft.DocumentDB/"
        "mongoClusters/source-cluster"
    )
    _IDENTITY_ID = (
        "/subscriptions/00000000-0000-0000-0000-000000000000/"
        "resourceGroups/identity-rg/providers/Microsoft.ManagedIdentity/"
        "userAssignedIdentities/documentdb-cmk"
    )
    _KEY_URL = "https://example.vault.azure.net/keys/documentdb-cmk"

    def _create_command(self, **overrides):
        command_args = {
            "subscription": self._SUBSCRIPTION_ID,
            "resource_group": "restore-rg",
            "cluster_name": "restored-cluster",
            "location": "eastus2",
            "source_cluster": self._SOURCE_ID,
            "restore_time": "2026-06-30T10:00:00Z",
            **overrides,
        }
        command = Restore(cli_ctx=Mock(spec=CLI, enable_color=False))
        with patch("azure.cli.core.aaz._command_ctx.Profile"):
            command.ctx = AAZCommandCtx(
                command.cli_ctx,
                command.get_arguments_schema(),
                command_args,
                no_wait_arg="no_wait",
            )
        command.ctx.format_args()
        return command

    def _serialize_content(self, command):
        command.pre_operations()
        command.ctx.get_http_client = Mock(return_value=Mock())
        operation = command.MongoClustersCreateOrUpdate(ctx=command.ctx)
        return operation.content

    def _cmk_encryption(self, identity_id=None):
        return {
            "customer_managed_key_encryption": {
                "key_encryption_key_identity": {
                    "identity_type": "UserAssignedIdentity",
                    "user_assigned_identity_resource_id": (
                        identity_id or self._IDENTITY_ID
                    ),
                },
                "key_encryption_key_url": self._KEY_URL,
            }
        }

    def test_legacy_native_auth_payload_is_unchanged(self):
        content = self._serialize_content(self._create_command(
            admin_user="dbadmin",
            admin_password="P@ssword123!",
        ))

        self.assertEqual({
            "location": "eastus2",
            "properties": {
                "administrator": {
                    "password": "P@ssword123!",
                    "userName": "dbadmin",
                },
                "createMode": "PointInTimeRestore",
                "restoreParameters": {
                    "pointInTimeUTC": "2026-06-30T10:00:00Z",
                    "sourceResourceId": self._SOURCE_ID,
                },
            },
        }, content)

    def test_tags_payload(self):
        for tags in (
                {"environment": "restored", "team": "documentdb"},
                {"description": "restored cluster", "empty": ""},
                {}):
            with self.subTest(tags=tags):
                content = self._serialize_content(self._create_command(
                    admin_user="dbadmin",
                    admin_password="P@ssword123!",
                    tags=tags,
                ))

                self.assertEqual({
                    "location": "eastus2",
                    "tags": tags,
                    "properties": {
                        "administrator": {
                            "password": "P@ssword123!",
                            "userName": "dbadmin",
                        },
                        "createMode": "PointInTimeRestore",
                        "restoreParameters": {
                            "pointInTimeUTC": "2026-06-30T10:00:00Z",
                            "sourceResourceId": self._SOURCE_ID,
                        },
                    },
                }, content)

    def test_storage_type_payload(self):
        for storage_type in ("PremiumSSD", "PremiumSSDv2"):
            with self.subTest(storage_type=storage_type):
                content = self._serialize_content(self._create_command(
                    admin_user="dbadmin",
                    admin_password="P@ssword123!",
                    storage_type=storage_type,
                ))

                self.assertEqual({"type": storage_type}, content["properties"]["storage"])
                self.assertNotIn("publicNetworkAccess", content["properties"])

    def test_public_network_access_payload(self):
        for public_network_access in ("Enabled", "Disabled"):
            with self.subTest(public_network_access=public_network_access):
                content = self._serialize_content(self._create_command(
                    admin_user="dbadmin",
                    admin_password="P@ssword123!",
                    public_network_access=public_network_access,
                ))

                self.assertEqual(
                    public_network_access, content["properties"]["publicNetworkAccess"])
                self.assertNotIn("storage", content["properties"])

    def test_target_configuration_payload(self):
        content = self._serialize_content(self._create_command(
            admin_user="dbadmin",
            admin_password="P@ssword123!",
            storage_type="PremiumSSDv2",
            public_network_access="Disabled",
            tags={"environment": "restored"},
        ))

        self.assertEqual({
            "location": "eastus2",
            "tags": {"environment": "restored"},
            "properties": {
                "administrator": {
                    "password": "P@ssword123!",
                    "userName": "dbadmin",
                },
                "createMode": "PointInTimeRestore",
                "restoreParameters": {
                    "pointInTimeUTC": "2026-06-30T10:00:00Z",
                    "sourceResourceId": self._SOURCE_ID,
                },
                "storage": {"type": "PremiumSSDv2"},
                "publicNetworkAccess": "Disabled",
            },
        }, content)

    def test_target_configuration_with_cmk_payload(self):
        content = self._serialize_content(self._create_command(
            admin_user="dbadmin",
            admin_password="P@ssword123!",
            mi_user_assigned=[self._IDENTITY_ID],
            encryption=self._cmk_encryption(),
            storage_type="PremiumSSDv2",
            public_network_access="Disabled",
            tags={"environment": "cmk-restored"},
        ))

        self.assertEqual("UserAssigned", content["identity"]["type"])
        self.assertIn(self._IDENTITY_ID, content["identity"]["userAssignedIdentities"])
        self.assertEqual(
            self._KEY_URL,
            content["properties"]["encryption"]["customerManagedKeyEncryption"]["keyEncryptionKeyUrl"],
        )
        self.assertEqual(
            {"userName": "dbadmin", "password": "P@ssword123!"},
            content["properties"]["administrator"],
        )
        self.assertEqual({"type": "PremiumSSDv2"}, content["properties"]["storage"])
        self.assertEqual("Disabled", content["properties"]["publicNetworkAccess"])
        self.assertEqual({"environment": "cmk-restored"}, content["tags"])
        self.assertNotIn("tags", content["properties"])

    def test_restore_argument_registration_is_independent(self):
        schemas = [
            command_type(cli_ctx=Mock(spec=CLI, enable_color=False)).get_arguments_schema()
            for command_type in (Create, Update)
        ]
        restore_schema = self._create_command().get_arguments_schema()

        for argument in ("storage_type", "public_network_access", "tags", "auth_allowed_modes"):
            with self.subTest(argument=argument):
                self.assertTrue(getattr(restore_schema, argument)._registered)
                self.assertFalse(getattr(restore_schema, argument)._required)
                for schema in schemas:
                    self.assertTrue(getattr(schema, argument)._registered)
                    self.assertFalse(getattr(schema, argument)._required)

        for argument in (
                "server_version", "tier", "storage_size", "shard_count",
                "high_availability", "data_api_mode", "network_bypass_mode",
                "preview_features", "service_managed_failover_mode"):
            with self.subTest(argument=argument):
                self.assertFalse(getattr(restore_schema, argument)._registered)
                for schema in schemas:
                    self.assertTrue(getattr(schema, argument)._registered)

        self.assertEqual(["NativeAuth"], restore_schema.auth_allowed_modes.Element.enum.to_choices())
        for schema in schemas:
            self.assertCountEqual(
                ["NativeAuth", "MicrosoftEntraID"],
                schema.auth_allowed_modes.Element.enum.to_choices(),
            )

    def test_explicit_native_auth_payload(self):
        content = self._serialize_content(self._create_command(
            admin_user="dbadmin",
            admin_password="P@ssword123!",
            auth_allowed_modes=["NativeAuth"],
        ))
        self.assertEqual({
            "location": "eastus2",
            "properties": {
                "administrator": {"userName": "dbadmin", "password": "P@ssword123!"},
                "authConfig": {"allowedModes": ["NativeAuth"]},
                "createMode": "PointInTimeRestore",
                "restoreParameters": {
                    "pointInTimeUTC": "2026-06-30T10:00:00Z",
                    "sourceResourceId": self._SOURCE_ID,
                },
            },
        }, content)

    def test_restore_rejects_entra_authentication_modes(self):
        for modes in (["MicrosoftEntraID"], ["NativeAuth", "MicrosoftEntraID"]):
            with self.subTest(modes=modes):
                command = self._create_command(auth_allowed_modes=modes)
                with self.assertRaisesRegex(InvalidArgumentValueError, "single NativeAuth"):
                    command.pre_operations()

    def test_native_auth_requires_administrator_even_with_cmk(self):
        command = self._create_command(
            auth_allowed_modes=["NativeAuth"],
            mi_user_assigned=[self._IDENTITY_ID],
            encryption=self._cmk_encryption(),
        )
        with self.assertRaisesRegex(InvalidArgumentValueError, "NativeAuth is specified"):
            command.pre_operations()

    def test_restore_rejects_empty_or_duplicate_authentication_modes(self):
        for modes in ([], ["NativeAuth", "NativeAuth"]):
            with self.subTest(modes=modes):
                command = self._create_command(auth_allowed_modes=modes)
                with self.assertRaisesRegex(InvalidArgumentValueError, "single NativeAuth"):
                    command.pre_operations()

    def test_legacy_restore_requires_administrator_credentials(self):
        command = self._create_command()

        with self.assertRaisesRegex(
                InvalidArgumentValueError, "--encryption is omitted"):
            command.pre_operations()

    def test_administrator_credentials_must_be_provided_together(self):
        for credentials in ({"admin_user": "dbadmin"}, {"admin_password": "P@ssword123!"}):
            with self.subTest(argument=next(iter(credentials))):
                command = self._create_command(**credentials)
                with self.assertRaisesRegex(
                        InvalidArgumentValueError, "must be provided together"):
                    command.pre_operations()

    def test_cmk_payload_includes_matching_user_assigned_identity(self):
        content = self._serialize_content(self._create_command(
            mi_user_assigned=[self._IDENTITY_ID],
            encryption=self._cmk_encryption(),
        ))

        self.assertNotIn("administrator", content["properties"])
        self.assertNotIn("authConfig", content["properties"])
        self.assertEqual("UserAssigned", content["identity"]["type"])
        self.assertIn(
            self._IDENTITY_ID,
            content["identity"]["userAssignedIdentities"],
        )
        cmk = content["properties"]["encryption"]["customerManagedKeyEncryption"]
        self.assertEqual(self._KEY_URL, cmk["keyEncryptionKeyUrl"])
        self.assertEqual(
            self._IDENTITY_ID,
            cmk["keyEncryptionKeyIdentity"]["userAssignedIdentityResourceId"],
        )

    def test_cmk_native_auth_payload_includes_administrator(self):
        content = self._serialize_content(self._create_command(
            admin_user="dbadmin",
            admin_password="P@ssword123!",
            mi_user_assigned=[self._IDENTITY_ID],
            encryption=self._cmk_encryption(),
        ))

        self.assertEqual(
            {"userName": "dbadmin", "password": "P@ssword123!"},
            content["properties"]["administrator"],
        )
        self.assertNotIn("authConfig", content["properties"])
        self.assertEqual("UserAssigned", content["identity"]["type"])
        self.assertIn(self._IDENTITY_ID, content["identity"]["userAssignedIdentities"])
        cmk = content["properties"]["encryption"]["customerManagedKeyEncryption"]
        self.assertEqual(self._KEY_URL, cmk["keyEncryptionKeyUrl"])
        self.assertEqual(
            self._IDENTITY_ID,
            cmk["keyEncryptionKeyIdentity"]["userAssignedIdentityResourceId"],
        )

    def test_cmk_identity_must_be_assigned_to_cluster(self):
        command = self._create_command(
            admin_user="dbadmin",
            admin_password="P@ssword123!",
            mi_user_assigned=["/subscriptions/example/identity/other"],
            encryption=self._cmk_encryption(),
        )

        with self.assertRaisesRegex(
                InvalidArgumentValueError, "must also be supplied"):
            command.pre_operations()

    def test_cmk_requires_complete_encryption_configuration(self):
        for missing_field in (
                "identity_type", "user_assigned_identity_resource_id", "key_encryption_key_url"):
            with self.subTest(missing_field=missing_field):
                encryption = self._cmk_encryption()
                cmk = encryption["customer_managed_key_encryption"]
                if missing_field == "key_encryption_key_url":
                    del cmk[missing_field]
                else:
                    del cmk["key_encryption_key_identity"][missing_field]
                command = self._create_command(
                    admin_user="dbadmin",
                    admin_password="P@ssword123!",
                    mi_user_assigned=[self._IDENTITY_ID],
                    encryption=encryption,
                )

                with self.assertRaisesRegex(
                        InvalidArgumentValueError, "requires identity-type"):
                    command.pre_operations()


class RecordingHeaderFilterTest(unittest.TestCase):

    def test_recorded_response_filters_private_headers_without_losing_operation_data(self):
        body = '{"status": "InProgress"}'
        preserved_headers = {
            "content-type": ["application/json"],
            "date": ["Wed, 09 Dec 2026 18:00:00 GMT"],
            "location": ["https://management.example.test/operations/result"],
            "azure-asyncoperation": ["https://management.example.test/operations/status"],
        }
        principal_header = ["principal=22222222-2222-2222-2222-222222222222"]
        network_header = ["conn_type=Ipv4;addr=203.0.113.1;act_addr_fam=InterNetwork;"]
        for case in (str.lower, str.title, str.upper):
            with self.subTest(header_case=case.__name__):
                response = {
                    "status": {"code": 202, "message": "Accepted"},
                    "headers": {
                        **{name.upper(): ["synthetic-filtered-value"]
                           for name in scenario_tests.ScenarioTest.FILTER_HEADERS},
                        **{name.title(): value for name, value in preserved_headers.items()},
                        case("x-ms-operation-identifier"): principal_header,
                        case("x-ms-keyvault-network-info"): network_header,
                    },
                    "body": {"string": body},
                }
                for scenario_type in (scenario_tests.DocumentdbScenario, scenario_tests.ScenarioTest):
                    # Exercise the SDK callback without initializing CLI/auth or a cassette.
                    scenario = scenario_type.__new__(scenario_type)
                    scenario.in_recording = True
                    scenario.recording_processors = []
                    scenario.recording_post_processors = []
                    result = scenario._process_response_recording(deepcopy(response))

                    expected_headers = dict(preserved_headers)
                    if scenario_type is scenario_tests.ScenarioTest:
                        expected_headers["x-ms-operation-identifier"] = principal_header
                        expected_headers["x-ms-keyvault-network-info"] = network_header
                    self.assertEqual(expected_headers, result["headers"])
                    self.assertEqual(response["status"], result["status"])
                    self.assertEqual(response["body"], result["body"])


class CurrentUserRecordingTest(unittest.TestCase):

    _USER_ID = "22222222-2222-2222-2222-222222222222"
    _UAMI_ID = "33333333-3333-3333-3333-333333333333"
    _SP_ID = "44444444-4444-4444-4444-444444444444"
    _TENANT_ID = "55555555-5555-5555-5555-555555555555"

    def _response(self, body):
        return {
            "status": {"code": 200, "message": "OK"},
            "headers": {"content-type": ["application/json"]},
            "body": {"string": json.dumps(body)},
        }

    def _recording(self, graph_endpoint):
        scenario_type = scenario_tests.DocumentdbScenario
        scenario = scenario_type.__new__(scenario_type)
        scenario.in_recording = True
        scenario.disable_recording = False
        scenario.recording_processors = [
            scenario_tests.MongoClusterCurrentUserReplacer(graph_endpoint),
        ]
        scenario.recording_post_processors = []
        recorder = VCR(
            filter_headers=scenario.FILTER_HEADERS,
            before_record_request=scenario._process_request_recording,
            before_record_response=scenario._process_response_recording,
        )
        # append only: exercise VCR's real copy/filter path without loading or saving a file.
        return Cassette(
            path="synthetic-current-user-not-saved.yaml",
            before_record_request=recorder._build_before_record_request({}),
            before_record_response=recorder._build_before_record_response({}),
        )

    def test_graph_profile_and_key_vault_policies_share_fake_id_only_in_recordings(self):
        for endpoint in ("https://graph.example.test", "https://graph.sovereign.example.test"):
            with self.subTest(endpoint=endpoint):
                recording = self._recording(endpoint)
                profile = {"id": self._USER_ID, "displayName": "Test User"}
                profile_response = self._response(profile)
                original_profile_response = deepcopy(profile_response)
                recording.append(Request("GET", endpoint + "/v1.0/me", None, {}), profile_response)

                policy = {
                    "properties": {
                        "tenantId": self._TENANT_ID,
                        "accessPolicies": [
                            {"objectId": value, "tenantId": self._TENANT_ID, "permissions": {"keys": ["get"]}}
                            for value in (self._USER_ID, self._UAMI_ID, self._SP_ID)
                        ],
                    },
                }
                vault_url = (
                    "https://management.example.test/subscriptions/example/resourceGroups/example/"
                    "providers/Microsoft.KeyVault/vaults/example"
                )
                request = Request(
                    "PUT", vault_url, json.dumps(policy).encode(), {"Content-Type": "application/json"},
                )
                response = self._response(policy)
                original_request_body = request.body
                original_response = deepcopy(response)
                recording.append(request, response)
                recording.append(Request("GET", vault_url, None, {}), response)

                fake_id = scenario_tests.MongoClusterCurrentUserReplacer.MOCKED_USER_ID
                expected_policy = deepcopy(policy)
                expected_policy["properties"]["accessPolicies"][0]["objectId"] = fake_id
                self.assertEqual(
                    {"id": fake_id, "displayName": "Test User"},
                    json.loads(recording.data[0][1]["body"]["string"]),
                )
                self.assertEqual(expected_policy, json.loads(recording.data[1][0].body))
                for recorded_response in (recording.data[1][1], recording.data[2][1]):
                    self.assertEqual(expected_policy, json.loads(recorded_response["body"]["string"]))
                self.assertEqual(vault_url, recording.data[1][0].uri)
                self.assertEqual(original_profile_response, profile_response)
                self.assertEqual(original_request_body, request.body)
                self.assertEqual(original_response, response)

    def test_other_graph_objects_and_unconfigured_hosts_do_not_register_ids(self):
        endpoint = "https://graph.example.test"
        for method, url in (
                ("GET", endpoint + "/v1.0/users/" + self._USER_ID),
                ("GET", endpoint + "/v1.0/servicePrincipals/" + self._SP_ID),
                ("GET", "https://other.example.test/v1.0/me"),
                ("POST", endpoint + "/v1.0/me")):
            with self.subTest(method=method, url=url):
                processor = scenario_tests.MongoClusterCurrentUserReplacer(endpoint)
                processor.process_request(Request(method, url, None, {}))
                response = self._response({"id": self._USER_ID, "objectId": self._UAMI_ID})
                self.assertEqual(response, processor.process_response(deepcopy(response)))
                policy = json.dumps({"properties": {"accessPolicies": [{"objectId": self._USER_ID}]}})
                request = Request("PUT", "https://management.example.test/vault", policy.encode(),
                                  {"Content-Type": "application/json"})
                self.assertEqual(policy, processor.process_request(request).body.decode())

    def test_failed_profile_lookup_does_not_capture_a_later_unrelated_id(self):
        processor = scenario_tests.MongoClusterCurrentUserReplacer("https://graph.example.test")
        processor.process_request(Request("GET", "https://graph.example.test/v1.0/me", None, {}))
        denied = self._response({"error": {"code": "Forbidden"}})
        denied["status"] = {"code": 403, "message": "Forbidden"}
        processor.process_response(denied)
        unrelated = self._response({"id": self._SP_ID})
        self.assertEqual(unrelated, processor.process_response(deepcopy(unrelated)))


class OperationTokenReplacerTest(unittest.TestCase):

    _URL = (
        "https://management.example.test/subscriptions/example/providers/"
        "Microsoft.DocumentDB/locations/example/mongoClusterAzureAsyncOperation/op"
        "?api-version=2026-06-15-preview&t=timestamp&c=encrypted%2Bvalue&s=signature&h=hash"
    )
    _SANITIZED_URL = (
        "https://management.example.test/subscriptions/example/providers/"
        "Microsoft.DocumentDB/locations/example/mongoClusterAzureAsyncOperation/op"
        "?api-version=2026-06-15-preview&t=REDACTED&c=REDACTED&s=REDACTED&h=REDACTED"
    )
    _RESULT_URL = _URL.replace("mongoClusterAzureAsyncOperation", "mongoClusterOperationResults")
    _SANITIZED_RESULT_URL = _SANITIZED_URL.replace(
        "mongoClusterAzureAsyncOperation", "mongoClusterOperationResults",
    )

    def test_request_tokens_are_redacted_without_changing_operation_or_api(self):
        for url, sanitized in (
                (self._URL, self._SANITIZED_URL),
                (self._RESULT_URL, self._SANITIZED_RESULT_URL)):
            with self.subTest(url=url):
                processor = MongoClusterOperationTokenReplacer()
                request = Request("GET", url, None, {})
                self.assertEqual(sanitized, processor.process_request(request).uri)

    def test_response_headers_and_echoed_body_url_are_redacted(self):
        processor = MongoClusterOperationTokenReplacer()
        response = {
            "headers": {
                "Azure-AsyncOperation": [self._URL],
                "Location": [self._RESULT_URL],
                "content-type": ["application/json"],
            },
            "body": {"string": '{"name": "' + self._RESULT_URL + '"}'},
        }
        result = processor.process_response(response)
        self.assertEqual([self._SANITIZED_URL], result["headers"]["Azure-AsyncOperation"])
        self.assertEqual([self._SANITIZED_RESULT_URL], result["headers"]["Location"])
        self.assertEqual(
            '{"name": "' + self._SANITIZED_RESULT_URL + '"}', result["body"]["string"],
        )

    def test_previously_registered_request_url_is_redacted_in_response_body(self):
        processor = MongoClusterOperationTokenReplacer()
        processor.process_request(Request("GET", self._URL, None, {}))
        response = {
            "headers": {"content-type": ["application/json"]},
            "body": {"string": '{"name": "' + self._URL + '"}'},
        }
        self.assertEqual(
            '{"name": "' + self._SANITIZED_URL + '"}',
            processor.process_response(response)["body"]["string"],
        )

    def test_other_endpoints_and_already_sanitized_urls_are_unchanged(self):
        for url in (
                self._URL.replace("/mongoClusterAzureAsyncOperation/", "/otherOperation/"),
                self._SANITIZED_URL,
                self._SANITIZED_RESULT_URL):
            with self.subTest(url=url):
                processor = MongoClusterOperationTokenReplacer()
                self.assertEqual(url, processor.process_request(Request("GET", url, None, {})).uri)
                self.assertEqual([], processor.names_name)


class PasswordReplacerTest(unittest.TestCase):

    _URL = (
        "https://management.example.test/subscriptions/example/resourceGroups/example/"
        "providers/Microsoft.DocumentDB/mongoClusters/example?api-version=2026-10-15-preview"
    )

    def test_administrator_password_and_echoed_connection_strings_are_redacted(self):
        processor = MongoClusterPasswordReplacer()
        password = 'test+password!/?"'
        body = {
            "properties": {
                "administrator": {"userName": "testadmin", "password": password},
                "serviceManagedFailover": {"mode": "Enabled"},
            },
        }
        request = Request(
            "PUT", self._URL, json.dumps(body).encode(), {"Content-Type": "application/json"},
        )
        result = processor.process_request(request)
        expected = {
            "properties": {
                "administrator": {"userName": "testadmin", "password": "REDACTED"},
                "serviceManagedFailover": {"mode": "Enabled"},
            },
        }
        self.assertEqual(expected, json.loads(result.body))
        self.assertEqual(self._URL, result.uri)

        for credential in (password, quote(password, safe="")):
            with self.subTest(encoded=credential != password):
                response = {
                    "headers": {"content-type": ["application/json"]},
                    "body": {"string": json.dumps({
                        "connectionString": "mongodb://testadmin:" + credential + "@example.test/",
                    })},
                }
                result = processor.process_response(response)
                self.assertEqual(
                    {"connectionString": "mongodb://testadmin:REDACTED@example.test/"},
                    json.loads(result["body"]["string"]),
                )

    def test_other_resources_and_requests_without_a_password_are_unchanged(self):
        for url, body in (
                (self._URL.replace("/mongoClusters/", "/otherResources/"),
                 {"properties": {"administrator": {"password": "unrelated-value"}}}),
                (self._URL, {"properties": {"serviceManagedFailover": {"mode": "Disabled"}}}),
                (self._URL, None)):
            with self.subTest(url=url, has_body=body is not None):
                processor = MongoClusterPasswordReplacer()
                content = json.dumps(body).encode() if body is not None else None
                request = Request("GET", url, content, {"Content-Type": "application/json"})
                result = processor.process_request(request)
                self.assertEqual(content, result.body)
                self.assertEqual([], processor.names_name)


if __name__ == "__main__":
    unittest.main()
