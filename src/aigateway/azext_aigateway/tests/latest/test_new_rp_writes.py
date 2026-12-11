# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import json
import io
from urllib.parse import parse_qs, urlsplit, urlunsplit
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from azure.cli.core import get_default_cli
from azure.cli.core.aaz._arg_action import AAZArgActionOperations
from azure.cli.core.azclierror import AzureResponseError, CLIError, HTTPError, InvalidArgumentValueError
from azure.cli.core.util import send_raw_request
from azure.core.exceptions import HttpResponseError, ResourceExistsError, ServiceResponseError
from azure.core.pipeline.policies import ContentDecodePolicy
from azure.core.pipeline.transport import HttpRequest, HttpResponse
from azure.core.pipeline import Pipeline
from azure.core.pipeline.policies import RetryPolicy
from azure.core.pipeline.transport import HttpTransport

from azext_aigateway import COMMAND_LOADER_CLS
from azext_aigateway.custom import _table_value
from azext_aigateway._onboarding import OnboardingError
from azext_aigateway._rp import CHILD_WRITES, GatewayRootClient, _etag
from azext_aigateway.tests.latest.test_new_rp import NEW, resource, response

_MANAGEMENT_ENDPOINT = "https://management.azure.com"


class SdkResponse(HttpResponse):
    def __init__(self, body, status, etag):
        super().__init__(HttpRequest("GET", _MANAGEMENT_ENDPOINT), None)
        self.status_code = status
        self.headers = {"Content-Type": "application/json", **({"ETag": etag} if etag else {})}
        self.reason = "Precondition Failed" if status == 412 else "Response"
        self._body = json.dumps(body).encode() if body is not None else b""

    def body(self):
        return self._body


class LostResponseTransport(HttpTransport):
    def __init__(self):
        self.requests = []

    def open(self):
        pass

    def close(self):
        pass

    def __exit__(self, *args):
        self.close()

    def send(self, request, **kwargs):
        self.requests.append(request)
        raise ServiceResponseError("Lost response after sending")


class RootHeaderParsingTests(unittest.TestCase):
    def test_create_header_reaches_the_prepared_request_through_real_cli_parsing(self):
        cli = get_default_cli()
        for status in (201, 412):
            reply = response(status, resource())
            reply.reason = "Created" if status == 201 else "Precondition Failed"
            with self.subTest(status=status), patch.dict(cli.data, {"command": "aigateway create"}), \
                    patch("azure.cli.core._profile.Profile") as profile, \
                    patch("requests.sessions.Session.send", return_value=reply) as send, \
                    patch("azure.cli.core.util._log_request"), patch("azure.cli.core.util._log_response"), \
                    patch("azext_aigateway._rp.send_raw_request", wraps=send_raw_request) as raw:
                profile.return_value.get_raw_token.return_value = (("Bearer", "fake-token", {}), None, None)
                client = GatewayRootClient(cli, NEW)
                if status == 412:
                    with self.assertRaises(HTTPError):
                        client.create({"type": "Microsoft.ApiManagement/aigateways"}, no_wait=True)
                else:
                    client.create({"type": "Microsoft.ApiManagement/aigateways"}, no_wait=True)
                self.assertEqual(["If-None-Match=*"], raw.call_args.kwargs["headers"])
                send.assert_called_once()
                prepared = send.call_args.args[0]
                self.assertEqual("*", prepared.headers["If-None-Match"])
                self.assertEqual("PUT", prepared.method)
                self.assertEqual(NEW, urlsplit(prepared.url).path)


class ChildWriteTests(unittest.TestCase):
    def setUp(self):
        self.cli = get_default_cli()
        self.table = {
            name: COMMAND_LOADER_CLS(cli_ctx=self.cli).load_command_table(name.split())[name]
            for name in CHILD_WRITES
        }
        self.args = {
            "subscription": "sub", "resource_group": "rg", "gateway_name": "gateway",
            "gateway_resource_id": NEW,
        }
        self.client = Mock()
        self.client.format_url.side_effect = lambda path: _MANAGEMENT_ENDPOINT + path
        for target, value in (
            ("azure.cli.core.aaz._command_ctx.AAZCommandCtx.get_http_client", self.client),
            ("azext_aigateway._rp.GatewayRootClient.get", resource()),
        ):
            fixture = patch(target, return_value=value)
            fixture.start()
            self.addCleanup(fixture.stop)

    @staticmethod
    def session(body=None, status=200, etag=None):
        # SDK responses are not requests.Response and need not expose .content.
        return SimpleNamespace(
            http_response=SdkResponse(body, status, etag),
            context={ContentDecodePolicy.CONTEXT_NAME: body},
        )

    def invoke(self, name, **args):
        return self.table[name]({**self.args, **args})

    def request(self, index=-1):
        return self.client._request.call_args_list[index].args

    def test_source_remove_rejects_ambiguous_namespace_before_secrets_or_patch(self):
        self.client.send_request.return_value = self.session({
            "properties": {"endpoints": [
                {"id": "one", "namespace": "shared", "kind": "mcp"},
                {"id": "two", "namespace": "shared", "kind": "mcp"},
            ]},
        }, etag="v1")
        with self.assertRaisesRegex(InvalidArgumentValueError, "ambiguous across endpoint IDs"):
            self.invoke("aigateway mcp source remove", tool_server_name="t", namespace="shared")
        self.client.send_request.assert_called_once()
        self.assertEqual("GET", self.request()[0])

    def test_provider_create_and_patch_use_existing_authentication_field_mapping(self):
        self.client.send_request.return_value = self.session({"properties": {"modelProviderType": "Custom"}})
        self.invoke(
            "aigateway model-provider create", provider_name="custom", kind="Custom",
            custom={"endpoint": "https://example.test", "authentication": {
                "kind": "ApiKey", "api_key": {"header_name": "Authorization", "value": "fake-secret"},
            }},
        )
        method, url, query, _, body, *_ = self.request()
        self.assertEqual("PUT", method)
        self.assertEqual("https://management.azure.com" + NEW + "/workspaces/default/modelProviders/custom", url)
        self.assertEqual({"api-version": "2026-11-01"}, query)
        self.assertEqual("Custom", body["properties"]["modelProviderType"])
        self.assertNotIn("kind", body["properties"])
        self.assertEqual({"url": "https://example.test"}, body["properties"]["custom"]["endpoint"])
        self.assertEqual(
            [{"name": "Authorization", "value": "fake-secret"}],
            body["properties"]["authentication"]["headers"],
        )
        self.invoke("aigateway model-provider update", provider_name="custom", description=None)
        self.assertEqual("PATCH", self.request()[0])
        self.assertEqual({"properties": {"description": None}}, self.request()[4])
        self.assertFalse(self.client.send_request.call_args.kwargs["logging_enable"])

    def test_provider_create_accepts_ga_input_shape(self):
        self.client.send_request.return_value = self.session(
            {"properties": {"modelProviderType": "Custom"}}
        )
        self.invoke(
            "aigateway model-provider create",
            provider_name="custom",
            kind="Custom",
            custom={"endpoint": {"url": "https://example.test"}},
            authentication={
                "headers": [
                    {"name": "Authorization", "value": "fake-secret"},
                ],
            },
        )
        body = self.request()[4]
        self.assertEqual(
            {"url": "https://example.test"},
            body["properties"]["custom"]["endpoint"],
        )
        self.assertEqual(
            [{"name": "Authorization", "value": "fake-secret"}],
            body["properties"]["authentication"]["headers"],
        )

    def test_provider_create_rejects_conflicting_authentication(self):
        with self.assertRaisesRegex(
            InvalidArgumentValueError,
            "either at the top level",
        ):
            self.invoke(
                "aigateway model-provider create",
                provider_name="custom",
                kind="Custom",
                custom={
                    "endpoint": {"url": "https://example.test"},
                    "authentication": {
                        "kind": "ApiKey",
                        "apiKey": {
                            "headerName": "X-Key",
                            "value": "nested",
                        },
                    },
                },
                authentication={
                    "headers": [{"name": "X-Key", "value": "top"}],
                },
            )
        self.client.send_request.assert_not_called()

    def test_foundry_onboarding_rejects_explicit_authentication(self):
        foundry_id = (
            "/subscriptions/sub/resourceGroups/rg-ai/providers/"
            "Microsoft.CognitiveServices/accounts/contoso-ai"
        )
        for extra in (
            {"foundry_resource_id": foundry_id},
            {
                "foundry_resource_id": foundry_id,
                "import_models": True,
            },
        ):
            with self.subTest(extra=extra):
                self.client.send_request.reset_mock()
                with self.assertRaisesRegex(
                    InvalidArgumentValueError,
                    "--authentication",
                ):
                    self.invoke(
                        "aigateway model-provider create",
                        authentication={
                            "managedIdentity": {
                                "resource": (
                                    "https://cognitiveservices.azure.com/"
                                ),
                            },
                        },
                        **extra,
                    )
                self.client.send_request.assert_not_called()

    def test_provider_update_rejects_conflicting_authentication(self):
        with self.assertRaisesRegex(
            InvalidArgumentValueError,
            "either at the top level",
        ):
            self.invoke(
                "aigateway model-provider update",
                provider_name="custom",
                custom={
                    "authentication": {
                        "kind": "ApiKey",
                        "apiKey": {
                            "headerName": "X-Key",
                            "value": "nested",
                        },
                    },
                },
                authentication={
                    "headers": [{"name": "X-Key", "value": "top"}],
                },
            )
        self.client.send_request.assert_not_called()

    def test_partial_provider_config_update_merges_current_fields_and_redacts_secrets(self):
        provider_id = NEW + "/workspaces/default/modelProviders/custom"
        provider = {
            "id": provider_id,
            "properties": {
                "modelProviderType": "Custom",
                "custom": {"endpoint": {"url": "https://old.example"}},
                "authentication": {"headers": [{"name": "x-api-key", "value": "fixture-secret"}]},
            },
        }
        updated = {
            **provider,
            "properties": {
                **provider["properties"],
                "custom": {"endpoint": {"url": "https://new.example"}},
            },
        }
        self.client.send_request.side_effect = [
            self.session(provider),
            self.session(updated),
        ]
        result = self.invoke(
            "aigateway model-provider update", provider_name="custom",
            custom={"endpoint": "https://new.example"},
        )
        self.assertEqual("GET", self.request(0)[0])
        self.assertEqual("PATCH", self.request(1)[0])
        self.assertEqual({
            "properties": {
                "custom": {
                    "endpoint": {"url": "https://new.example"},
                },
            },
        }, self.request(1)[4])
        self.assertNotIn("fixture-secret", json.dumps(result))

    def test_partial_foundry_update_preserves_account_and_identity_resource(self):
        provider_id = NEW + "/workspaces/default/modelProviders/foundry"
        foundry = {
            "endpoint": {"url": "https://foundry.example/"},
            "resourceIds": ["/subscriptions/sub/resourceGroups/rg/providers/Microsoft.CognitiveServices/accounts/f"],
        }
        provider = {
            "id": provider_id,
            "properties": {
                "modelProviderType": "Foundry",
                "foundry": foundry,
                "authentication": {
                    "managedIdentity": {
                        "resource": "https://cognitiveservices.azure.com/",
                        "clientId": "00000000-0000-0000-0000-000000000001",
                    },
                },
            },
        }
        self.client.send_request.side_effect = [
            self.session(provider),
            self.session(provider),
        ]
        self.invoke(
            "aigateway model-provider update", provider_name="foundry",
            foundry={
                "authentication": {
                    "kind": "ManagedIdentity",
                    "managed_identity": {"client_id": "00000000-0000-0000-0000-000000000002"},
                },
            },
        )
        self.assertEqual({
            "properties": {
                "foundry": foundry,
                "authentication": {
                    "managedIdentity": {
                        "resource": "https://cognitiveservices.azure.com/",
                        "clientId": "00000000-0000-0000-0000-000000000002",
                    },
                },
            },
        }, self.request(1)[4])

    def test_foundry_provider_and_model_onboarding_keep_exact_new_parent(self):
        foundry = "/subscriptions/sub/resourceGroups/rg/providers/Microsoft.CognitiveServices/accounts/foundry"
        with patch("azext_aigateway.custom.FoundryOnboarding") as onboarding:
            for name, options, method in (
                ("aigateway model-provider create", {"foundry_resource_id": foundry}, "create_provider"),
                (
                    "aigateway model-provider create",
                    {"foundry_resource_id": foundry, "import_models": True},
                    "import_account",
                ),
                ("aigateway model-provider import", {"foundry_resource_id": foundry}, "import_account"),
                ("aigateway model create", {"foundry_resource_id": foundry, "deployment": "chat"}, "register"),
            ):
                with self.subTest(command=name, method=method):
                    self.invoke(name, **options)
                    call = getattr(onboarding.return_value, method).call_args
                    self.assertEqual(NEW, call.kwargs["gateway_resource_id"])
                    self.assertEqual(foundry, call.kwargs["foundry_resource_id"])
            with patch("azext_aigateway.custom.sys.stdin", io.StringIO(json.dumps([
                {"id": foundry, "kind": "AIServices"},
            ]))):
                self.invoke("aigateway model-provider import")
            self.assertEqual(
                NEW, onboarding.return_value.import_account.call_args.kwargs["gateway_resource_id"],
            )
        self.client.send_request.assert_not_called()

    def test_all_failed_foundry_import_is_a_cli_error_for_direct_and_piped_accounts(self):
        foundry = "/subscriptions/sub/resourceGroups/rg/providers/Microsoft.CognitiveServices/accounts/foundry"
        with patch("azext_aigateway.custom.FoundryOnboarding") as onboarding:
            onboarding.return_value.import_account.side_effect = OnboardingError("Foundry import failed for all 2 models")
            with self.assertRaisesRegex(CLIError, "failed for all 2 models"):
                self.invoke("aigateway model-provider import", foundry_resource_id=foundry)
            with self.assertRaisesRegex(CLIError, "failed for all 2 models"):
                self.invoke(
                    "aigateway model-provider create",
                    foundry_resource_id=foundry,
                    import_models=True,
                )
            with patch("azext_aigateway.custom.sys.stdin", io.StringIO(json.dumps({
                "id": foundry, "kind": "AIServices",
            }))), self.assertRaisesRegex(CLIError, "failed for all 2 models"):
                self.invoke("aigateway model-provider import")

    def test_model_create_and_update_send_only_supplied_wire_fields(self):
        for action, deployment_arg in (("create", "deployment_config"), ("update", "deployment")):
            with self.subTest(action=action):
                self.client.send_request.return_value = self.session({"properties": {"displayName": "Chat"}})
                self.client.send_request.side_effect = (
                    [self.session(None, status=404), self.client.send_request.return_value]
                    if action == "create" else None
                )
                self.invoke(
                    "aigateway model " + action, provider_name="p", model_name="m",
                    display_name="Chat", description="Description", api_format="OpenAIChatCompletions",
                    supported_endpoints=["/openai/v1/responses"],
                    policies=[{"type": "tokenLimit", "count": 10, "counterKey": "IPAddress"}],
                    **{deployment_arg: {"model_name": "chat", "model_version": "v1", "resource_id": "/deployment"}},
                )
                method, url, query, _, body, *_ = self.request()
                self.assertEqual("PUT" if action == "create" else "PATCH", method)
                self.assertTrue(url.endswith("/modelProviders/p/models/m"))
                self.assertIn("/aigateways/", url)
                self.assertEqual({"api-version": "2026-11-01"}, query)
                self.assertEqual({
                    "displayName": "Chat", "description": "Description",
                    "supportedEndpoints": ["/openai/v1/responses"],
                    "deployment": {"modelName": "chat", "modelVersion": "v1", "resourceId": "/deployment"},
                    "policies": [{"type": "tokenLimit", "count": 10, "counterKey": ["ipAddress"]}],
                }, body["properties"])
        self.invoke("aigateway model update", provider_name="p", model_name="m", display_name="Only")
        self.assertEqual({"properties": {"displayName": "Only"}}, self.request()[4])

    def test_low_level_model_create_defaults_model_name_api_format_and_endpoints(self):
        for api_format, expected_endpoints in (
            (None, ["/v1/chat/completions"]),
            ("ResponsesApi", ["/v1/responses"]),
            ("AnthropicMessages", ["/v1/messages"]),
        ):
            with self.subTest(api_format=api_format):
                self.client.send_request.reset_mock()
                self.client.send_request.side_effect = [
                    self.session(status=404),
                    self.session({"properties": {}}),
                ]
                args = {
                    "provider_name": "p",
                    "model_name": "m",
                    "deployment_config": {"resource_id": "/deployment"},
                }
                if api_format is not None:
                    args["api_format"] = api_format
                self.invoke("aigateway model create", **args)
                properties = self.request()[4]["properties"]
                self.assertEqual("m", properties["deployment"]["modelName"])
                self.assertNotIn("apiFormat", properties)
                self.assertEqual(expected_endpoints, properties["supportedEndpoints"])
        for api_format, expected_endpoints in (
            (None, ["/openai/v1/chat/completions"]),
            ("ResponsesApi", ["/openai/v1/responses"]),
            ("AnthropicMessages", ["/anthropic/v1/messages"]),
        ):
            with self.subTest(foundry_api_format=api_format):
                self.client.send_request.reset_mock()
                self.client.send_request.side_effect = [
                    self.session(status=404),
                    self.session({"properties": {}}),
                ]
                foundry_dep = (
                    "/subscriptions/sub/resourceGroups/rg/providers/"
                    "Microsoft.CognitiveServices/accounts/foundry/deployments/bb-gpt-4.1-nano"
                )
                args = {
                    "provider_name": "p",
                    "model_name": "m",
                    "deployment_config": {"resource_id": foundry_dep},
                }
                if api_format is not None:
                    args["api_format"] = api_format
                self.invoke("aigateway model create", **args)
                properties = self.request()[4]["properties"]
                self.assertEqual("bb-gpt-4.1-nano", properties["deployment"]["modelName"])
                self.assertNotIn("apiFormat", properties)
                self.assertEqual(expected_endpoints, properties["supportedEndpoints"])
        with self.assertRaisesRegex(CLIError, "does not match deployment segment"):
            self.invoke(
                "aigateway model update",
                provider_name="p",
                model_name="m",
                deployment={
                    "model_name": "gpt-4.1",
                    "resource_id": (
                        "/subscriptions/sub/resourceGroups/rg/providers/"
                        "Microsoft.CognitiveServices/accounts/foundry/deployments/bb-gpt-4.1-nano"
                    ),
                },
            )

    def test_low_level_model_create_is_idempotent_only_for_supplied_fields(self):
        existing = {
            "id": NEW + "/workspaces/default/modelProviders/p/models/m",
            "properties": {
                "displayName": "Existing",
                "supportedEndpoints": ["/v1/chat/completions"],
                "endpoints": [
                    {"api": "v1/chat/completions", "path": "/v1/chat/completions"},
                ],
                "deployment": {
                    "modelName": "chat",
                    "resourceId": "/DEPLOYMENT/",
                },
                "policies": [{"type": "future"}],
                "serviceField": "ignored",
            },
        }
        self.client.send_request.return_value = self.session(existing)
        result = self.invoke(
            "aigateway model create",
            provider_name="p",
            model_name="m",
            deployment_config={
                "model_name": "chat",
                "resource_id": "/deployment",
            },
        )
        self.assertEqual(existing["id"], result["id"])
        self.assertEqual(["GET"], [
            call.args[0] for call in self.client._request.call_args_list
        ])

        for extra, field in (
            ({"display_name": "Changed"}, "properties.displayName"),
            (
                {"api_format": "ResponsesApi"},
                "properties.supportedEndpoints",
            ),
            (
                {
                    "endpoints": [
                        {"api": "v1/responses", "path": "/v1/responses"},
                    ],
                },
                r"properties\.endpoints\[0\]\.api",
            ),
            ({"policies": []}, "properties.policies"),
            (
                {
                    "deployment_config": {
                        "model_name": "chat",
                        "resource_id": "/other",
                    }
                },
                "properties.deployment.resourceId",
            ),
        ):
            with self.subTest(extra=extra):
                self.client.send_request.reset_mock()
                self.client._request.reset_mock()
                self.client.send_request.return_value = self.session(existing)
                args = {
                    "provider_name": "p",
                    "model_name": "m",
                    "deployment_config": {
                        "model_name": "chat",
                        "resource_id": "/deployment",
                    },
                    **extra,
                }
                with self.assertRaisesRegex(
                    ResourceExistsError,
                    field,
                ):
                    self.invoke("aigateway model create", **args)
                self.assertEqual(["GET"], [
                    call.args[0]
                    for call in self.client._request.call_args_list
                ])

    def test_low_level_model_create_aborts_on_failed_absence_check(self):
        self.client.send_request.return_value = self.session({"error": {"code": "Forbidden"}}, status=403)
        with self.assertRaises(HttpResponseError):
            self.invoke("aigateway model create", provider_name="p", model_name="m",
                        deployment_config={"model_name": "chat", "resource_id": "/deployment"})
        self.client.send_request.assert_called_once()
        self.assertEqual("GET", self.request()[0])

    def test_foundry_workflows_execute_new_rp_sdk_transport_with_external_api_versions(self):
        from azext_aigateway.tests.latest.test_onboarding import FakeArm, FOUNDRY_ID, GATEWAY_ID

        for importing in (False, True):
            with self.subTest(importing=importing):
                arm = FakeArm()
                gateway = arm.resources.pop(GATEWAY_ID)
                gateway.update({"id": NEW, "type": "Microsoft.ApiManagement/aigateways", "sku": {"name": "Consumption"}})
                arm.resources[NEW] = gateway

                def send(**_):
                    method, url, query, _, body, *_ = self.request()
                    path = url.removeprefix("https://management.azure.com")
                    version = query.get("api-version") or parse_qs(urlsplit(url).query)["api-version"][0]
                    result = arm.request(method, path, version, body, True)
                    return self.session(result, status=404 if result is None else 200)

                self.client.send_request.side_effect = send
                if importing:
                    provider = self.invoke("aigateway model-provider create", foundry_resource_id=FOUNDRY_ID)
                    self.assertEqual("contoso-ai", provider["name"])
                    result = self.invoke("aigateway model-provider import", foundry_resource_id=FOUNDRY_ID)
                    self.assertEqual(1, result["summary"]["created"])
                else:
                    result = self.invoke(
                        "aigateway model create", foundry_resource_id=FOUNDRY_ID, deployment="gpt-latest",
                        policies=[{"type": "tokenLimit", "period": "minute", "count": 1000, "counterKey": "Identity"}],
                    )
                    self.assertEqual("gpt-latest", result["name"])
                    model = arm.resources[NEW + "/workspaces/default/modelProviders/contoso-ai/models/gpt-latest"]
                    self.assertEqual(["identity"], model["properties"]["policies"][0]["counterKey"])
                self.assertTrue(all(not call.kwargs["logging_enable"]
                                    for call in self.client.send_request.call_args_list))

    def test_policy_mutations_use_current_etag_and_preserve_unmanaged_policies(self):
        unknown = {"type": "future", "id": "keep", "scope": "resource"}
        existing_cs = {"type": "contentSafety", "hate": "low"}
        cases = (
            ("set", {"token_limit": 42}, [unknown, existing_cs], ["future", "contentSafety", "tokenLimit"]),
            ("set-token-limit", {"token_limit": 42, "token_counter_key": ["IPAddress"]}, [unknown], ["future", "tokenLimit"]),
            ("remove", {"remove_token_limit": True}, [unknown, {"type": "tokenLimit", "count": 5, "counterKey": ["identity"]}], ["future"]),
        )
        for action, options, initial_policies, expected in cases:
            with self.subTest(action=action):
                self.client.send_request.side_effect = [
                    self.session({"properties": {"policies": initial_policies}}, etag='"v1"'),
                    self.session({"properties": {}}),
                ]
                result = self.invoke(
                    "aigateway model policy " + action, provider_name="p", model_name="m", **options,
                )
                self.assertEqual(expected, [policy["type"] for policy in result])
                self.assertEqual(unknown, result[0])
                self.assertEqual("PATCH", self.request()[0])
                self.assertEqual('"v1"', self.request()[3]["If-Match"])
                self.assertEqual({"properties": {"policies": result}}, self.request()[4])
                for policy in result:
                    if policy["type"] == "tokenLimit":
                        self.assertEqual(
                            ["ipAddress"] if action == "set-token-limit" else ["identity"], policy["counterKey"],
                        )
                self.assertFalse(self.client.send_request.call_args.kwargs["logging_enable"])

    def test_new_rp_token_limit_update_warns_only_for_existing_limit(self):
        for policies, expected in (
            ([{"type": "tokenLimit", "count": 5}], True),
            ([{"type": "future"}], False),
        ):
            with self.subTest(policies=policies):
                self.client.send_request.reset_mock()
                self.client.send_request.side_effect = [
                    self.session(
                        {"properties": {"policies": policies}},
                        etag='"v1"',
                    ),
                    self.session({"properties": {"policies": []}}),
                ]
                with patch("azext_aigateway._rp.logger.warning") as warning:
                    self.invoke(
                        "aigateway model policy set-token-limit",
                        provider_name="p",
                        model_name="m",
                        token_limit=10,
                    )
                self.assertEqual(expected, warning.called)
                if expected:
                    warning.assert_called_once_with(
                        "The existing token limit policy will be updated."
                    )

    def test_policy_remove_preserves_array_counter_keys_and_rejects_missing_or_stale_etag(self):
        policies = [{"type": "tokenLimit", "counterKey": ["identity"], "scope": "resource", "count": 5}]
        self.client.send_request.side_effect = [
            self.session({"properties": {"policies": policies}}, etag='"v1"'),
        ]
        self.client._request.reset_mock()
        with self.assertLogs("cli.azext_aigateway", level="WARNING") as captured:
            result = self.invoke(
                "aigateway model policy remove", provider_name="p", model_name="m", remove_cost_limit=True,
            )
        self.assertEqual(policies, result)
        self.assertEqual(["GET"], [call.args[0] for call in self.client._request.call_args_list])
        self.assertTrue(any("No cost limit policy is configured. No changes were made." in m for m in captured.output))
        self.client.send_request.side_effect = None
        self.client.send_request.return_value = self.session({"properties": {"policies": []}})
        self.client._request.reset_mock()
        with self.assertRaisesRegex(AzureResponseError, "omitted its ETag"):
            self.invoke("aigateway model policy set-token-limit", provider_name="p", model_name="m", token_limit=1)
        self.assertEqual(["GET"], [call.args[0] for call in self.client._request.call_args_list])
        self.client._request.reset_mock()
        self.client.send_request.side_effect = [
            self.session({"properties": {"policies": []}}, etag='"stale"'),
            self.session({"error": {"code": "PreconditionFailed", "message": "stale"}}, status=412),
        ]
        with self.assertRaises(HttpResponseError):
            self.invoke("aigateway model policy set-token-limit", provider_name="p", model_name="m", token_limit=1)
        self.assertEqual(["GET", "PATCH"], [call.args[0] for call in self.client._request.call_args_list])

    def test_child_deletes_use_exact_resource_paths_and_sdk_empty_responses(self):
        cases = [
            ("aigateway model-provider delete", {"provider_name": "p"}, "/workspaces/default/modelProviders/p"),
            ("aigateway model delete", {"provider_name": "p", "model_name": "m"}, "/workspaces/default/modelProviders/p/models/m"),
            ("aigateway mcp delete", {"tool_server_name": "t"}, "/workspaces/default/toolServers/t"),
            ("aigateway api-key delete", {"api_key_name": "k"}, "/apiKeys/k"),
        ]
        for name, args, suffix in cases:
            with self.subTest(command=name):
                self.client.send_request.return_value = self.session(status=204)
                self.assertIsNone(self.invoke(name, **args))
                self.assertEqual(("DELETE", "https://management.azure.com" + NEW + suffix), self.request()[:2])

    def test_delete_acceptance_failure_and_network_uncertainty_are_not_success(self):
        self.client.send_request.return_value = self.session(status=202)
        with self.assertRaisesRegex(AzureResponseError, "accepted.*completion is unconfirmed"):
            self.invoke("aigateway api-key delete", api_key_name="k")
        self.client.send_request.return_value = self.session({"status": "Failed", "error": {"message": "denied"}})
        with self.assertRaisesRegex(AzureResponseError, "Failed.*denied"):
            self.invoke("aigateway api-key delete", api_key_name="k")
        self.client.send_request.reset_mock()
        self.client.send_request.side_effect = ServiceResponseError("missing response")
        with self.assertRaisesRegex(AzureResponseError, "delivery is unconfirmed"):
            self.invoke("aigateway api-key delete", api_key_name="k")
        self.assertEqual(1, self.client.send_request.call_count)
        self.assertEqual(0, self.client.send_request.call_args.kwargs["retry_total"])

    def test_sdk_retry_policy_cannot_replay_rotation_after_a_lost_response(self):
        transport = LostResponseTransport()
        pipeline = Pipeline(transport=transport, policies=[RetryPolicy(retry_backoff_factor=0)])
        self.client._request.side_effect = lambda method, url, *unused: HttpRequest(method, url)
        self.client.send_request.side_effect = pipeline.run
        with self.assertRaisesRegex(AzureResponseError, "delivery is unconfirmed"):
            self.invoke("aigateway api-key regenerate", api_key_name="k", key_type="primary")
        self.assertEqual(1, len(transport.requests))
        self.assertTrue(transport.requests[0].url.endswith("/regeneratePrimaryKey"))
        transport.requests.clear()
        with self.assertRaisesRegex(AzureResponseError, "delivery is unconfirmed"):
            self.invoke(
                "aigateway model-provider create", provider_name="custom", kind="Custom",
                custom={"endpoint": "https://example.test", "authentication": {
                    "kind": "ManagedIdentity", "managed_identity": {"resource": "https://example.test"},
                }},
            )
        self.assertEqual(1, len(transport.requests))
        self.assertEqual("PUT", transport.requests[0].method)

    def test_key_create_is_metadata_only_and_rotation_does_not_read_secrets(self):
        self.client.send_request.return_value = self.session({
            "name": "k", "properties": {"displayName": "Key", "primaryValue": "fake-secret"},
        })
        result = self.invoke("aigateway api-key create", api_key_name="k", display_name="Key")
        self.assertEqual("***", result["properties"]["primaryValue"])
        self.assertEqual({"properties": {"displayName": "Key"}}, self.request()[4])
        self.client.send_request.return_value = self.session(status=204)
        self.invoke("aigateway api-key regenerate", api_key_name="k", key_type="primary")
        self.assertTrue(self.request()[1].endswith("/apiKeys/k/regeneratePrimaryKey"))
        self.assertEqual("POST", self.request()[0])
        self.assertIsNone(self.request()[4])
        self.invoke("aigateway api-key regenerate", api_key_name="k", key_type="secondary")
        self.assertTrue(self.request()[1].endswith("/apiKeys/k/regenerateSecondaryKey"))
        self.assertIsNone(self.request()[4])
        self.invoke("aigateway api-key regenerate-secondary-key", api_key_name="k")
        self.assertTrue(self.request()[1].endswith("/apiKeys/k/regenerateSecondaryKey"))

    def test_explicit_key_secret_action_understands_observed_envelopes(self):
        for payload in (
            {"primaryKey": "fake-primary", "secondaryKey": "fake-secondary"},
            {"properties": {"primaryValue": "fake-primary", "secondaryValue": "fake-secondary"}},
            {"target": "Primary", "value": "fake-primary"},
        ):
            with self.subTest(payload=payload):
                self.client.send_request.return_value = self.session(payload)
                result = self.invoke("aigateway api-key list-secrets", api_key_name="k")
                self.assertEqual("fake-primary", result["primaryKey"])
                self.assertTrue(self.request()[1].endswith("/apiKeys/k/listSecrets"))
                self.assertEqual({}, self.request()[4])
        self.client.send_request.return_value = self.session({"properties": {}})
        with self.assertRaisesRegex(AzureResponseError, "omitted every"):
            self.invoke("aigateway api-key list-secrets", api_key_name="k")

    def test_mcp_existing_name_fails_before_put(self):
        self.client.send_request.return_value = self.session({"properties": {"endpoints": []}})
        with self.assertRaises(ResourceExistsError):
            self.invoke(
                "aigateway mcp create", tool_server_name="t",
                endpoints=[{"namespace": "one", "kind": "mcp", "mcp": {"url": "https://example.test"}}],
            )
        self.assertEqual(["GET"], [call.args[0] for call in self.client._request.call_args_list])

    def test_mcp_create_uses_atomic_header_and_wire_endpoint_fields(self):
        self.client.send_request.side_effect = [
            self.session(status=404), self.session({"properties": {"endpoints": []}}),
        ]
        self.invoke(
            "aigateway mcp create", tool_server_name="t", endpoints=[{
                "namespace": "one", "kind": "mcp",
                "mcp": {"url": "https://example.test", "transport": "streamableHttp"},
                "credentials": {"type": "managedIdentity", "managed_identity": {"resource": "https://example.test"}},
            }],
        )
        self.assertEqual("PUT", self.request()[0])
        self.assertEqual("*", self.request()[3]["If-None-Match"])
        self.assertEqual("mcp", self.request()[4]["properties"]["toolServerType"])
        endpoint = self.request()[4]["properties"]["endpoints"][0]
        self.assertEqual({"url": "https://example.test"}, endpoint["mcp"]["endpoint"])
        self.assertEqual("https://example.test", endpoint["authentication"]["managedIdentity"]["resource"])

    def test_mcp_create_and_update_write_versions(self):
        self.client.send_request.side_effect = [
            self.session(status=404),
            self.session({"properties": {"endpoints": []}}),
        ]
        self.invoke(
            "aigateway mcp create",
            tool_server_name="t",
            endpoints=[{
                "namespace": "one",
                "kind": "mcp",
                "mcp": {"url": "https://example.test"},
                "tools": ["one_search", "one_read"],
            }],
            versions=["2025-03-26", "2024-11-05"],
            allow_list=["one_*"],
            blocked=["one_delete"],
        )
        self.assertEqual("mcp", self.request()[4]["properties"]["toolServerType"])
        self.assertEqual(
            ["2025-03-26", "2024-11-05"],
            self.request()[4]["properties"]["versions"],
        )
        self.assertEqual(
            ["one_*"],
            self.request()[4]["properties"]["allowList"],
        )
        self.assertEqual(
            ["one_delete"],
            self.request()[4]["properties"]["blockList"],
        )
        self.assertNotIn("blocked", self.request()[4]["properties"])
        self.assertEqual(
            ["one_search", "one_read"],
            self.request()[4]["properties"]["endpoints"][0]["tools"],
        )

        self.client.send_request.reset_mock()
        self.client.send_request.side_effect = [
            self.session({"properties": {"endpoints": []}}, etag="v1"),
            self.session({"properties": {"endpoints": []}}, etag="v1"),
        ]
        self.invoke(
            "aigateway mcp update",
            tool_server_name="t",
            versions=["2025-03-26"],
            allow_list=["one_search"],
            blocked=["one_admin_*"],
        )
        self.assertEqual("PATCH", self.request()[0])
        self.assertEqual("v1", self.request()[3]["If-Match"])
        self.assertNotIn("toolServerType", self.request()[4]["properties"])
        self.assertNotIn("type", self.request()[4]["properties"])
        self.assertEqual(["2025-03-26"], self.request()[4]["properties"]["versions"])
        self.assertEqual(["one_search"], self.request()[4]["properties"]["allowList"])
        self.assertEqual(["one_admin_*"], self.request()[4]["properties"]["blockList"])

    def test_mcp_access_state_update_does_not_read_endpoint_secrets(self):
        self.client.send_request.side_effect = [
            self.session(
                {
                    "properties": {
                        "endpoints": [],
                        "policies": [],
                    }
                },
                etag="v1",
            ),
            self.session({
                "properties": {
                    "accessState": "Blocked",
                    "endpoints": [],
                    "policies": [],
                }
            }),
        ]

        result = self.invoke(
            "aigateway mcp update",
            tool_server_name="t",
            access_state="Blocked",
        )

        self.assertEqual(["GET", "PATCH"], [
            call.args[0] for call in self.client._request.call_args_list
        ])
        self.assertEqual(
            {"properties": {"accessState": "Blocked"}},
            self.request(1)[4],
        )
        self.assertEqual("Blocked", result["properties"]["accessState"])

    def test_mcp_policy_update_merges_and_explicit_empty_clears(self):
        current = {
            "properties": {
                "endpoints": [],
                "policies": [{
                    "type": "requestRateLimit",
                    "count": 10,
                    "period": "minute",
                }],
            }
        }
        self.client.send_request.side_effect = [
            self.session(current, etag="v1"),
            self.session({"properties": {"policies": []}}),
        ]
        self.invoke(
            "aigateway mcp update",
            tool_server_name="t",
            policies=[{
                "type": "agentHooks",
                "id": "guard",
                "mode": "failClosed",
            }],
        )
        self.assertEqual(
            [
                {
                    "type": "requestRateLimit",
                    "count": 10,
                    "period": "minute",
                    "counterKey": ["identity"],
                },
                {
                    "type": "agentHooks",
                    "id": "guard",
                    "mode": "failClosed",
                },
            ],
            self.request(1)[4]["properties"]["policies"],
        )
        self.assertEqual(["GET", "PATCH"], [
            call.args[0] for call in self.client._request.call_args_list
        ])

        self.client.send_request.reset_mock()
        self.client._request.reset_mock()
        self.client.send_request.side_effect = [
            self.session(current, etag="v2"),
            self.session({"properties": {"policies": []}}),
        ]
        self.invoke(
            "aigateway mcp update",
            tool_server_name="t",
            policies=[],
        )
        self.assertEqual(
            [],
            self.request(1)[4]["properties"]["policies"],
        )

    def test_mcp_policy_update_can_replace_duplicate_types_explicitly(self):
        replacement = [
            {
                "type": "requestRateLimit",
                "count": 10,
                "period": "minute",
            },
            {
                "type": "requestRateLimit",
                "count": 20,
                "period": "hour",
            },
        ]
        self.client.send_request.side_effect = [
            self.session(
                {"properties": {"endpoints": [], "policies": []}},
                etag="v1",
            ),
            self.session({"properties": {"policies": replacement}}),
        ]
        self.invoke(
            "aigateway mcp update",
            tool_server_name="t",
            policies=replacement,
            replace_policies=True,
        )
        self.assertEqual(
            [
                {**replacement[0], "counterKey": ["identity"]},
                {**replacement[1], "counterKey": ["identity"]},
            ],
            self.request(1)[4]["properties"]["policies"],
        )

    def test_preview_mcp_create_failure_mode_maps_to_required(self):
        self.client.send_request.side_effect = [
            self.session(status=404),
            self.session({"properties": {"endpoints": []}}),
        ]
        with patch.dict(
            "os.environ",
            {"AZURE_AIGATEWAY_API_VERSION": "2025-09-01-preview"},
        ):
            self.invoke(
                "aigateway mcp create",
                tool_server_name="learn",
                url="https://learn.microsoft.com/api/mcp",
                failure_mode="failClosed",
            )
        endpoint = self.request()[4]["properties"]["endpoints"][0]
        self.assertTrue(endpoint["required"])
        self.assertNotIn("mode", endpoint)

    def test_mcp_create_with_single_source_url_executes_end_to_end(self):
        self.client.send_request.side_effect = [
            self.session(status=404),
            self.session({"properties": {"endpoints": []}}),
        ]
        self.invoke(
            "aigateway mcp create",
            tool_server_name="learn",
            url="https://learn.microsoft.com/api/mcp",
            tools=["search_docs"],
        )
        self.assertEqual("PUT", self.request()[0])
        self.assertEqual(
            [
                {
                    "kind": "mcp",
                    "mode": "failOpen",
                    "namespace": "learn",
                    "mcp": {
                        "transport": "streamableHttp",
                        "endpoint": {"url": "https://learn.microsoft.com/api/mcp"},
                    },
                    "tools": ["search_docs"],
                }
            ],
            self.request()[4]["properties"]["endpoints"],
        )

    def test_mcp_create_failure_mode_executes_end_to_end(self):
        self.client.send_request.side_effect = [
            self.session(status=404),
            self.session({"properties": {"endpoints": []}}),
        ]
        self.invoke(
            "aigateway mcp create",
            tool_server_name="learn",
            url="https://learn.microsoft.com/api/mcp",
            failure_mode="failClosed",
            required=True,
        )
        self.assertEqual(
            "failClosed",
            self.request()[4]["properties"]["endpoints"][0]["mode"],
        )

    def test_mcp_create_rejects_endpoints_with_single_source_flags(self):
        with self.assertRaisesRegex(
            InvalidArgumentValueError,
            "Specify either --endpoints or single-source flags",
        ):
            self.invoke(
                "aigateway mcp create",
                tool_server_name="learn",
                endpoints=[{
                    "namespace": "learn",
                    "kind": "mcp",
                    "mcp": {"url": "https://learn.microsoft.com/api/mcp"},
                }],
                url="https://learn.microsoft.com/api/mcp",
            )

    def test_api_key_create_defaults_display_name_and_update_patches_supplied_fields(self):
        self.client.send_request.return_value = self.session(
            {"name": "client", "properties": {"displayName": "All APIs subscription"}},
        )
        result = self.invoke("aigateway api-key create", api_key_name="client")
        self.assertEqual("PUT", self.request()[0])
        self.assertEqual(
            {"properties": {"displayName": "client"}},
            self.request()[4],
        )
        self.assertEqual("client", result["properties"]["displayName"])

        self.client.send_request.return_value = self.session(
            {"name": "client", "properties": {"state": "suspended"}},
        )
        self.invoke(
            "aigateway api-key update",
            api_key_name="client",
            state="suspended",
            primary_key="fake-secret",
        )
        self.assertEqual("PATCH", self.request()[0])
        self.assertEqual(
            {
                "properties": {
                    "state": "suspended",
                    "primaryKey": "fake-secret",
                }
            },
            self.request()[4],
        )

    def test_telemetry_exporter_update_uses_default_workspace_and_wire_properties(self):
        self.client.send_request.return_value = self.session(
            {"properties": {"telemetryExporterType": "ApplicationInsights"}},
        )
        self.invoke(
            "aigateway telemetry-exporter update",
            telemetry_exporter_name="appinsights",
            kind="ApplicationInsights",
            application_insights={"connectionString": "fake"},
        )
        method, url, query, _, body, *_ = self.request()
        self.assertEqual("PATCH", method)
        self.assertTrue(url.endswith("/workspaces/default/telemetryExporters/appinsights"))
        self.assertEqual({"api-version": "2026-11-01"}, query)
        self.assertEqual(
            {
                "properties": {
                    "applicationInsights": {"connectionString": "fake"},
                }
            },
            body,
        )

    def test_telemetry_exporter_create_defaults_name_and_delete_targets_it(self):
        self.client.send_request.side_effect = [
            self.session(status=404),
            self.session({"properties": {"telemetryExporterType": "OpenTelemetry"}}),
        ]
        self.invoke(
            "aigateway telemetry-exporter create",
            kind="OpenTelemetry",
            payload_capture=False,
            open_telemetry={"endpoint": "https://collector.example"},
        )
        self.assertEqual(["GET", "PUT"], [
            call.args[0] for call in self.client._request.call_args_list
        ])
        method, url, _, _, body, *_ = self.request()
        self.assertEqual("PUT", method)
        self.assertTrue(url.endswith("/workspaces/default/telemetryExporters/appinsights"))
        self.assertEqual(
            {
                "properties": {
                    "telemetryExporterType": "OpenTelemetry",
                    "payloadCapture": False,
                    "openTelemetry": {"endpoint": {"url": "https://collector.example"}},
                }
            },
            body,
        )

        self.client.send_request.reset_mock()
        self.client.send_request.side_effect = None
        self.client.send_request.return_value = self.session(status=204)
        self.invoke(
            "aigateway telemetry-exporter delete",
            telemetry_exporter_name="appinsights",
        )
        method, url, *_ = self.request()
        self.assertEqual("DELETE", method)
        self.assertTrue(url.endswith("/workspaces/default/telemetryExporters/appinsights"))

    def test_gateway_policy_uses_default_workspace_and_workspace_scope(self):
        self.client.send_request.side_effect = [
            self.session({
                "id": NEW + "/workspaces/default",
                "etag": "workspace-etag",
                "properties": {"policies": [{"type": "custom", "enabled": True}]},
            }),
            self.session({
                "id": NEW + "/workspaces/default",
                "properties": {"policies": []},
            }),
        ]
        self.invoke("aigateway policy set-token-limit", token_limit=100)
        self.assertEqual(
            ["GET", "PATCH"],
            [call.args[0] for call in self.client._request.call_args_list],
        )
        method, url, query, _, body, *_ = self.request()
        self.assertEqual("PATCH", method)
        self.assertTrue(url.endswith("/workspaces/default"))
        self.assertEqual({"api-version": "2026-11-01"}, query)
        self.assertEqual(
            {
                "properties": {
                    "policies": [
                        {"type": "custom", "enabled": True},
                        {
                            "type": "tokenLimit",
                            "count": 100,
                            "period": "minute",
                            "counterKey": ["identity"],
                            "scope": "workspace",
                        },
                    ]
                }
            },
            body,
        )
        self.assertEqual("workspace-etag", self.request()[3]["If-Match"])

    def test_gateway_cost_rate_and_ip_policies_use_live_wire_shapes(self):
        cases = (
            (
                "aigateway policy set-cost-limit",
                {
                    "cost_limit": 5,
                    "cost_period": "day",
                    "cost_counter_key": ["Identity"],
                },
                {
                    "type": "costLimit",
                    "id": "default",
                    "amount": 5,
                    "period": "day",
                    "counterKey": ["identity"],
                    "scope": "workspace",
                },
            ),
            (
                "aigateway policy set-rate-limit",
                {
                    "rate_limit": 100,
                    "period_seconds": 60,
                    "rate_counter_key": ["Identity"],
                },
                {
                    "type": "requestRateLimit",
                    "count": 100,
                    "period": "minute",
                    "counterKey": ["identity"],
                    "scope": "workspace",
                },
            ),
            (
                "aigateway policy set-ip-filter",
                {
                    "ip_filter_mode": "Allow",
                    "ip_addresses": ["203.0.113.0/24"],
                },
                {
                    "type": "ipFilter",
                    "action": "allow",
                    "cidrRanges": ["203.0.113.0/24"],
                },
            ),
        )
        for command, args, expected_policy in cases:
            with self.subTest(command=command):
                self.client.send_request.side_effect = [
                    self.session({"properties": {"policies": []}}),
                    self.session({
                        "properties": {"policies": [expected_policy]}
                    }),
                ]
                self.invoke(command, **args)
                self.assertEqual(
                    expected_policy,
                    self.request()[4]["properties"]["policies"][0],
                )
                self.client.send_request.reset_mock()
                self.client.send_request.side_effect = None
        with self.assertRaisesRegex(
            InvalidArgumentValueError,
            "Specify at least one request rate limit property.",
        ):
            self.invoke("aigateway policy set-rate-limit")
        self.client.send_request.assert_not_called()

    def test_source_add_merges_secrets_by_server_id_and_preserves_unknown_fields(self):
        endpoint = {
            "id": "stable-id", "namespace": "one", "kind": "mcp", "unknown": ["keep"],
            "mcp": {"endpoint": {"url": "https://example.test"}, "transport": "sse"},
            "authentication": {"oauth2": {"clientId": "client", "clientSecret": None}},
        }
        self.client.send_request.side_effect = [
            self.session({"properties": {"endpoints": [endpoint]}}, etag="v1"),
            self.session({"endpoints": [{"id": "stable-id", "authentication": {
                "oauth2": {"clientSecret": "fake", "refreshToken": "fake-refresh", "status": "ready"},
            }}]}),
            self.session({"properties": {"endpoints": [endpoint]}}, etag="v1"),
            self.session({"properties": {"endpoints": []}}),
        ]
        result = self.invoke(
            "aigateway mcp source add", tool_server_name="t", namespace="two",
            kind="mcp", mcp={"url": "https://second.test", "transport": "sse"},
        )
        self.assertEqual(["GET", "POST", "GET", "PATCH"], [call.args[0] for call in self.client._request.call_args_list])
        self.assertEqual("v1", self.request()[3]["If-Match"])
        original = self.request()[4]["properties"]["endpoints"][0]
        self.assertEqual("stable-id", original["id"])
        self.assertEqual(["keep"], original["unknown"])
        self.assertEqual("fake", original["authentication"]["oauth2"]["clientSecret"])
        self.assertNotIn("refreshToken", original["authentication"]["oauth2"])
        self.assertNotIn("status", original["authentication"]["oauth2"])
        self.assertEqual("***", result[0]["authentication"]["oauth2"]["clientSecret"])
        self.assertFalse(any(call.kwargs["logging_enable"] for call in self.client.send_request.call_args_list))

    def test_stale_secret_etag_and_user_if_match_never_send_patch(self):
        server = {"properties": {"endpoints": [{"id": "id", "namespace": "one"}]}}
        self.client.send_request.side_effect = [
            self.session(server, etag="v1"), self.session({"endpoints": []}, etag="v2"),
        ]
        with self.assertRaisesRegex(AzureResponseError, "changed while secrets"):
            self.invoke(
                "aigateway mcp source add", tool_server_name="t", namespace="two",
                kind="mcp", mcp={"url": "https://example.test"},
            )
        self.assertNotIn("PATCH", [call.args[0] for call in self.client._request.call_args_list])
        self.client._request.reset_mock()
        self.client.send_request.side_effect = None
        self.client.send_request.return_value = self.session(server, etag="v1")
        with self.assertRaisesRegex(InvalidArgumentValueError, "--if-match"):
            self.invoke("aigateway mcp update", tool_server_name="t", description="change", if_match="old")
        self.assertEqual(["GET"], [call.args[0] for call in self.client._request.call_args_list])

    def test_etag_accepts_either_body_spelling_or_header_and_fails_closed(self):
        def reply(header=None):
            return SimpleNamespace(headers={"ETag": header} if header else {})

        accepted = (
            ({"etag": "v1"}, None), ({"eTag": "v1"}, None), ({}, "v1"),
            ({"etag": "v1", "eTag": "v1"}, None),
            ({"etag": "v1", "eTag": "v1"}, "v1"), ({"eTag": "v1"}, "v1"),
        )
        for body, header in accepted:
            with self.subTest(body=body, header=header):
                self.assertEqual("v1", _etag(body, reply(header), "x"))
        conflicts = (
            ({"etag": "v1", "eTag": "v2"}, None), ({"eTag": "v1"}, "v2"),
            ({"etag": "v1"}, "v2"), ({"etag": "v1", "eTag": "v1"}, "v2"),
        )
        for body, header in conflicts:
            with self.subTest(body=body, header=header):
                with self.assertRaisesRegex(AzureResponseError, "inconsistent ETags"):
                    _etag(body, reply(header), "x")
        for body in ({}, {"etag": ""}, {"eTag": None}, {"eTag": 7}):
            with self.subTest(body=body):
                with self.assertRaisesRegex(AzureResponseError, "omitted its ETag"):
                    _etag(body, reply(), "x")

    def test_mcp_update_uses_upstream_body_etag_and_requires_matching_secrets(self):
        server = {"properties": {"endpoints": [{"id": "id", "namespace": "one"}]}, "eTag": "v1"}
        endpoints = [{"id": "id", "kind": "mcp", "namespace": "one", "mcp": {"url": "https://example.test"}}]
        self.client.send_request.side_effect = [
            self.session(server), self.session({"endpoints": [], "eTag": "v1"}),
            self.session({"properties": {}}),
        ]
        self.invoke("aigateway mcp update", tool_server_name="t", endpoints=endpoints)
        self.assertEqual(["GET", "POST", "PATCH"], [call.args[0] for call in self.client._request.call_args_list])
        self.assertEqual("v1", self.request()[3]["If-Match"])
        self.client._request.reset_mock()
        self.client.send_request.side_effect = [
            self.session(server), self.session({"endpoints": [], "eTag": "v2"}),
        ]
        with self.assertRaisesRegex(AzureResponseError, "changed while secrets"):
            self.invoke("aigateway mcp update", tool_server_name="t", endpoints=endpoints)
        self.assertNotIn("PATCH", [call.args[0] for call in self.client._request.call_args_list])
        self.client._request.reset_mock()
        self.client.send_request.side_effect = [self.session({**server, "etag": "v9"})]
        with self.assertRaisesRegex(AzureResponseError, "inconsistent ETags"):
            self.invoke("aigateway mcp update", tool_server_name="t", description="x")
        self.client._request.reset_mock()
        self.client.send_request.side_effect = [self.session({"properties": {"endpoints": []}})]
        with self.assertRaisesRegex(AzureResponseError, "omitted its ETag"):
            self.invoke("aigateway mcp update", tool_server_name="t", description="x")
        self.assertEqual(["GET"], [call.args[0] for call in self.client._request.call_args_list])

    def test_mcp_source_origin_change_requires_explicit_authentication(self):
        for version, mcp, field, auth in (
            ("2026-11-01", {"endpoint": {"url": "https://old.example/sse"}},
             "authentication", {"headers": [{"name": "X-Test", "value": "fixture"}]}),
            ("2026-11-01", {"endpoint": {"url": "https://old.example/sse"}},
             "backend_authentication", {"headers": {"X-Test": ["fixture"], "X-Old": ["fixture"]}}),
            ("2025-09-01-preview", {"url": "https://old.example/sse"},
             "credentials", {"type": "header", "headers": {"X-Test": ["fixture"]}}),
        ):
            wire_field = "backendAuthentication" if field == "backend_authentication" else field
            endpoint = {"id": "id", "namespace": "one", "kind": "mcp", "mcp": mcp}
            fragment = {"id": "id", wire_field: auth}
            incomplete = {"X-Test": ["***"]} if field == "credentials" else [{"name": "X-Test"}]
            for url, supplied, blocked in (
                ("https://new.example/sse", {}, True),
                ("https://new.example/sse", {field: {**auth, "headers": incomplete}}, True),
                ("https://new.example/sse", {field: {**auth, "headers": {"X-Test": ["new-fixture"]}}}, False),
                ("https://new.example/sse", {field: None}, False),
                ("https://OLD.example:443/updated", {}, False),
            ):
                with (
                    self.subTest(version=version, field=field, url=url, supplied=bool(supplied), blocked=blocked),
                    patch.dict("os.environ", {"AZURE_AIGATEWAY_API_VERSION": version}),
                ):
                    self.client._request.reset_mock()
                    self.client.send_request.side_effect = [
                        self.session({"properties": {"endpoints": [endpoint]}}, etag="v1"),
                        self.session({"endpoints": [fragment]}, etag="v1"),
                        self.session({"properties": {}}),
                    ]
                    selector = {"namespace": "one"} if field == "credentials" else {"id": "id"}
                    change = {**selector, "mcp": {"url": url}, **supplied}
                    args = {"tool_server_name": "t", "endpoints": [change]}
                    if blocked:
                        with self.assertRaisesRegex(InvalidArgumentValueError, "source recipient changed"):
                            self.invoke("aigateway mcp update", **args)
                        self.assertEqual(["GET", "POST"], [call.args[0] for call in self.client._request.call_args_list])
                    else:
                        self.invoke("aigateway mcp update", **args)
                        self.assertEqual("v1", self.request()[3]["If-Match"])
                        self.assertEqual(version, self.request()[2]["api-version"])
                        sent = self.request()[4]["properties"]["endpoints"][0]
                        self.assertEqual(url, sent["mcp"].get("url") or sent["mcp"]["endpoint"]["url"])
                        if supplied:
                            self.assertNotIn("X-Old", json.dumps(sent))
                            if supplied[field] is None:
                                self.assertIsNone(sent.get(wire_field))
                        else:
                            self.assertEqual(auth, sent[wire_field])

    def test_mcp_oauth_token_recipient_change_requires_a_new_secret(self):
        oauth = {
            "grantType": "clientCredentials", "clientId": "app",
            "tokenEndpoint": {"url": "https://identity.example/token"},
        }
        source = {
            "id": "id", "namespace": "one", "kind": "mcp",
            "mcp": {"endpoint": {"url": "https://source.example/sse"}},
            "authentication": {"oauth2": oauth},
        }
        for fields, expected_url, expected_client, blocked in (
            ({"tokenUrl": "https://identity.example/new-token"}, None, None, True),
            ({"client_id": "new-app"}, None, None, True),
            ({"clientId": "new-app", "clientSecret": "***"}, None, None, True),
            ({"client_id": "new-app", "client_secret": "new-fixture",
              "token_url": "https://identity.example/new-token"}, "https://identity.example/new-token", "new-app", False),
            ({"scopes": ["scope"]}, "https://identity.example/token", "app", False),
        ):
            with self.subTest(expected_url=expected_url, expected_client=expected_client, blocked=blocked):
                self.client._request.reset_mock()
                self.client.send_request.side_effect = [
                    self.session({"properties": {"endpoints": [source]}}, etag="v1"),
                    self.session({"endpoints": [
                        {"id": "id", "authentication": {"oauth2": {"clientSecret": "old-fixture"}}},
                    ]}, etag="v1"),
                    self.session({"properties": {}}),
                ]
                args = {
                    "tool_server_name": "t",
                    "endpoints": [{"id": "id", "authentication": {"oauth2": fields}}],
                }
                if blocked:
                    with self.assertRaisesRegex(InvalidArgumentValueError, "token endpoint or client ID changed"):
                        self.invoke("aigateway mcp update", **args)
                    self.assertEqual(["GET", "POST"], [call.args[0] for call in self.client._request.call_args_list])
                else:
                    with patch("azext_aigateway._rp.logger") as logger:
                        self.invoke("aigateway mcp update", **args)
                    self.assertEqual("v1", self.request()[3]["If-Match"])
                    sent = self.request()[4]["properties"]["endpoints"][0]["authentication"]["oauth2"]
                    self.assertEqual(expected_url, sent["tokenEndpoint"]["url"])
                    self.assertEqual(expected_client, sent["clientId"])
                    self.assertEqual(fields.get("client_secret", "old-fixture"), sent["clientSecret"])
                    self.assertNotIn("client_secret", sent)
                    patch_log = next(call.args[-1] for call in logger.debug.call_args_list if call.args[1] == "PATCH")
                    self.assertNotIn("old-fixture", patch_log)
                    self.assertNotIn("new-fixture", patch_log)
                    logged_oauth = json.loads(patch_log)["properties"]["endpoints"][0]["authentication"]["oauth2"]
                    self.assertEqual("***", logged_oauth["clientSecret"])

    def test_mcp_update_rejects_duplicate_oauth_secret_spellings(self):
        source = {"id": "id", "namespace": "one", "kind": "mcp", "mcp": {"url": "https://source.example/sse"}}
        self.client.send_request.side_effect = [
            self.session({"properties": {"endpoints": [source]}}, etag="v1"),
            self.session({"endpoints": []}, etag="v1"),
        ]
        with self.assertRaisesRegex(InvalidArgumentValueError, "Use only one spelling for OAuth field clientSecret"):
            self.invoke(
                "aigateway mcp update", tool_server_name="t",
                endpoints=[{"id": "id", "authentication": {"oauth2": {
                    "clientSecret": "fixture-one", "client_secret": "fixture-two",
                }}}],
            )
        self.assertEqual(["GET", "POST"], [call.args[0] for call in self.client._request.call_args_list])

    def test_mcp_update_masks_opaque_backend_auth_in_logs_and_output(self):
        source = {"id": "id", "namespace": "one", "kind": "mcp", "mcp": {"url": "https://source.example/sse"}}
        backend_auth = {"custom": {"material": "dummy-opaque-value"}}
        for field in ("backendAuthentication", "backend_authentication"):
            with self.subTest(field=field):
                self.client._request.reset_mock()
                self.client.send_request.side_effect = [
                    self.session({"properties": {"endpoints": [source]}}, etag="v1"),
                    self.session({"endpoints": []}, etag="v1"),
                    self.session({"properties": {"endpoints": [{**source, field: backend_auth}]}}),
                ]
                with patch("azext_aigateway._rp.logger") as logger:
                    output = self.invoke(
                        "aigateway mcp update", tool_server_name="t",
                        endpoints=[{"id": "id", "backend_authentication": backend_auth}],
                    )
                sent = self.request()[4]["properties"]["endpoints"][0]
                self.assertEqual(backend_auth, sent["backendAuthentication"])
                self.assertEqual("***", output["properties"]["endpoints"][0][field])
                patch_log = next(call.args[-1] for call in logger.debug.call_args_list if call.args[1] == "PATCH")
                logged = json.loads(patch_log)["properties"]["endpoints"][0]
                self.assertEqual("***", logged["backendAuthentication"])
                self.assertNotIn("dummy-opaque-value", patch_log)

    def test_source_url_redaction_keeps_exact_request_url(self):
        user, password, query, fragment = "dummy-user", "dummy-pass", "dummy-query", "dummy-fragment"
        authority = "source.example:443"
        raw_url = urlunsplit(("https", f"{user}:{password}@{authority}", "/tool", f"sig={query}", fragment))
        safe_url = urlunsplit(("https", authority, "/tool", "", ""))
        endpoint = {"id": "one", "namespace": "one", "kind": "mcp", "mcp": {"endpoint": {"url": raw_url}}}
        self.client.send_request.side_effect = [
            self.session({"properties": {"endpoints": [endpoint]}}, etag="v1"),
            self.session({"endpoints": []}, etag="v1"),
            self.session({"properties": {"endpoints": []}}),
        ]
        with patch("azext_aigateway._rp.logger") as logger:
            output = self.invoke(
                "aigateway mcp source add", tool_server_name="t", namespace="two",
                kind="mcp", mcp={"url": "https://second.example"},
            )
        self.assertEqual(raw_url, self.request()[4]["properties"]["endpoints"][0]["mcp"]["endpoint"]["url"])
        self.assertEqual(safe_url, output[0]["mcp"]["endpoint"]["url"])
        self.assertEqual(safe_url, _table_value(endpoint, "@source-endpoint"))
        patch_log = next(call.args[-1] for call in logger.debug.call_args_list if call.args[1] == "PATCH")
        for marker in (user, password, query, fragment):
            self.assertNotIn(marker, patch_log)
        self.assertIn(safe_url, patch_log)
        open_api = {"kind": "openApi", "openApi": {"specSource": {"type": "url", "url": raw_url}}}
        self.assertEqual(safe_url, _table_value(open_api, "@source-endpoint"))

    def test_oauth_namespace_compatibility_resolves_actual_server_id(self):
        self.client.send_request.side_effect = [
            self.session({"properties": {"endpoints": [{"id": "server-id", "namespace": "old-selector"}]}}),
            self.session({"loginLink": "https://identity.example/login", "redirectUri": "https://gateway.example/callback"}),
        ]
        result = self.invoke("aigateway mcp authorize", tool_server_name="t", endpoint_id="old-selector")
        self.assertEqual("https://identity.example/login", result["loginLink"])
        self.assertTrue(self.request()[1].endswith("/toolServers/t/getOauth2LoginLinks"))
        self.assertEqual({"endpointId": "server-id"}, self.request()[4])

    def test_oauth_get_login_links_falls_back_to_legacy_endpoint_route_on_rollout_gap(self):
        self.client.send_request.side_effect = [
            self.session({"properties": {"endpoints": [{"id": "server-id", "namespace": "old-selector"}]}}),
            self.session({"error": {"code": "NotFound", "message": "Not found"}}, status=404),
            self.session({"loginLink": "https://identity.example/login", "redirectUri": "https://gateway.example/callback"}),
        ]
        result = self.invoke("aigateway mcp authorize", tool_server_name="t", endpoint_id="old-selector")
        self.assertEqual("https://identity.example/login", result["loginLink"])
        self.assertTrue(self.request(1)[1].endswith("/toolServers/t/getOauth2LoginLinks"))
        self.assertEqual({"endpointId": "server-id"}, self.request(1)[4])
        self.assertTrue(self.request(2)[1].endswith("/toolServers/t/endpoints/server-id/oauth2/getLoginLinks"))
        self.assertEqual({}, self.request(2)[4])

    def test_metadata_only_patch_does_not_read_secrets_and_preserves_rejected_write(self):
        self.client.send_request.side_effect = [
            self.session({"properties": {"endpoints": []}}, etag="v1"),
            self.session({"error": {"code": "PreconditionFailed", "message": "Changed by another writer"}}, status=412),
        ]
        with self.assertRaisesRegex(HttpResponseError, "Changed by another writer"):
            self.invoke("aigateway mcp update", tool_server_name="t", display_name="New")
        self.assertEqual(["GET", "PATCH"], [call.args[0] for call in self.client._request.call_args_list])
        self.assertEqual({"properties": {"displayName": "New"}}, self.request()[4])
        self.assertEqual("v1", self.request()[3]["If-Match"])

    def test_source_remove_preserves_order_and_never_resurrects_removed_secrets(self):
        endpoints = [{"id": name, "namespace": name, "unknown": name} for name in ("first", "remove", "last")]
        self.client.send_request.side_effect = [
            self.session({"properties": {"endpoints": endpoints}}, etag="v1"),
            self.session({"endpoints": [{"id": "remove", "credentials": {"type": "header", "headers": {"X-Key": ["fake"]}}}]}, etag="v1"),
            self.session({"properties": {"endpoints": []}}),
        ]
        result = self.invoke("aigateway mcp source remove", tool_server_name="t", namespace="remove")
        self.assertEqual(["first", "last"], [item["id"] for item in result])
        self.assertEqual(["first", "last"], [item["unknown"] for item in self.request()[4]["properties"]["endpoints"]])

    def test_hidden_primary_alias_and_invalid_policy_args_are_network_free(self):
        self.client.send_request.return_value = self.session(status=204)
        self.invoke("aigateway api-key regenerate-primary-key", api_key_name="k")
        self.assertTrue(self.request()[1].endswith("/regeneratePrimaryKey"))
        name = "aigateway model policy set-token-limit"
        command = COMMAND_LOADER_CLS(cli_ctx=self.cli).load_command_table(name.split())[name]
        self.client.send_request.reset_mock()
        with self.assertRaisesRegex(InvalidArgumentValueError, "positive integer"):
            command({**self.args, "provider_name": "p", "model_name": "m", "token_limit": -1})
        self.client.send_request.assert_not_called()

    def test_empty_foundry_resource_id_is_rejected_before_child_requests(self):
        with self.assertRaisesRegex(InvalidArgumentValueError, "cannot be empty"):
            self.invoke(
                "aigateway model create",
                provider_name="p",
                model_name="m",
                foundry_resource_id="",
            )
        self.client.send_request.assert_not_called()

    def test_empty_foundry_action_operations_are_rejected_before_handler_processing(self):
        for command in (
            "aigateway model create",
            "aigateway model-provider create",
        ):
            for value in ("", "  \t"):
                with self.subTest(command=command, value=value):
                    foundry_resource_id = AAZArgActionOperations()
                    foundry_resource_id.add(value)
                    handler = self.table[command]._handler.args[1]
                    with self.assertRaisesRegex(
                        InvalidArgumentValueError, "cannot be empty",
                    ):
                        handler({"foundry_resource_id": foundry_resource_id})
        self.client.send_request.assert_not_called()

    def test_new_rp_model_create_rejects_empty_foundry_before_generated_routing(self):
        foundry_resource_id = AAZArgActionOperations()
        foundry_resource_id.add("")
        with self.assertRaisesRegex(InvalidArgumentValueError, "cannot be empty"):
            self.table["aigateway model create"]({
                **self.args,
                "foundry_resource_id": foundry_resource_id,
            })
        self.client.send_request.assert_not_called()

    def test_child_get_logs_as_a_request_not_a_write(self):
        self.client.send_request.side_effect = [
            self.session({
                "id": NEW + "/workspaces/default/modelProviders/p/models/m",
                "etag": "v1",
                "properties": {"policies": []},
            }),
            self.session({"properties": {"policies": []}}),
        ]
        with patch("azext_aigateway._rp.logger") as mock_logger:
            self.invoke(
                "aigateway model policy set-token-limit",
                provider_name="p",
                model_name="m",
                token_limit=10,
            )
        get_log = mock_logger.debug.call_args_list[0].args
        self.assertEqual("Child request: %s %s", get_log[0])
        self.assertEqual("GET", get_log[1])

    def test_child_write_logs_redacted_request_body_in_debug_without_raw_transport_logging(self):
        self.client.send_request.return_value = self.session({"properties": {"kind": "Custom"}})
        with patch("azext_aigateway._rp.logger") as mock_logger:
            self.invoke(
                "aigateway model-provider create",
                provider_name="custom",
                kind="Custom",
                custom={
                    "endpoint": "https://example.test",
                    "authentication": {
                        "kind": "ApiKey",
                        "api_key": {"header_name": "Authorization", "value": "super-secret-key"},
                    },
                },
            )
        self.assertTrue(all(not call.kwargs["logging_enable"] for call in self.client.send_request.call_args_list))
        mock_logger.debug.assert_called_once()
        debug_args = mock_logger.debug.call_args.args
        self.assertEqual("PUT", debug_args[1])
        self.assertIn("/modelProviders/custom", debug_args[2])
        self.assertNotIn("super-secret-key", debug_args[3])
        self.assertIn('"value": "***"', debug_args[3])

    def test_mcp_create_supports_token_exchange_and_client_credentials_oauth2(self):
        for oauth2, expected in (
            (
                {
                    "grant_type": "tokenExchange",
                    "token_exchange": {
                        "type": "entraOnBehalfOf",
                        "entra_on_behalf_of": {"federated_client_application": "app-id-123"},
                    },
                    "scopes": ["api://mcp/.default"],
                },
                {
                    "grantType": "tokenExchange",
                    "tokenExchange": {
                        "type": "entraOnBehalfOf",
                        "entraOnBehalfOf": {"federatedClientApplication": "app-id-123"},
                    },
                    "scopes": ["api://mcp/.default"],
                },
            ),
            (
                {
                    "grant_type": "clientCredentials",
                    "token_url": "https://login.example.test/token",
                    "client_id": "client-123",
                    "client_secret": "secret-xyz",
                },
                {
                    "grantType": "clientCredentials",
                    "tokenEndpoint": {"url": "https://login.example.test/token"},
                    "clientId": "client-123",
                    "clientSecret": "secret-xyz",
                },
            ),
        ):
            with self.subTest(grant_type=oauth2["grant_type"]):
                self.client.send_request.reset_mock()
                self.client.send_request.side_effect = [
                    self.session(status=404),
                    self.session({"properties": {"endpoints": []}}),
                ]
                self.invoke(
                    "aigateway mcp create",
                    tool_server_name="t",
                    endpoints=[{
                        "namespace": "one",
                        "kind": "mcp",
                        "mcp": {"url": "https://example.test", "transport": "streamableHttp"},
                        "credentials": {"type": "oauth2", "oauth2": oauth2},
                    }],
                )
                self.assertEqual("PUT", self.request()[0])
                endpoint = self.request()[4]["properties"]["endpoints"][0]
                self.assertEqual(expected, endpoint["authentication"]["oauth2"])

    def test_mcp_authorize_rejects_non_oauth2_endpoint_before_login_links_post(self):
        self.client.send_request.return_value = self.session({
            "properties": {
                "endpoints": [{
                    "id": "ep1",
                    "namespace": "one",
                    "kind": "mcp",
                    "mcp": {"endpoint": {"url": "https://example.test"}},
                }],
            },
        })
        with self.assertRaisesRegex(InvalidArgumentValueError, "is not configured with OAuth 2.0 credentials"):
            self.invoke("aigateway mcp authorize", tool_server_name="t", open_browser=False)
        self.client.send_request.assert_called_once()
        self.assertEqual("GET", self.request()[0])

    def test_model_provider_delete_cleans_up_paginated_aliases_and_validates_next_link(self):
        p1_model = f"{NEW}/workspaces/default/modelProviders/p/models/m1"
        p2_model = f"{NEW}/workspaces/default/modelProviders/p/models/m2"
        other_model = f"{NEW}/workspaces/default/modelProviders/other/models/m3"
        next_url = (
            f"https://management.azure.com{NEW}/workspaces/default/aliases"
            "?api-version=2026-11-01&$skiptoken=page2"
        )
        alias_single = {"name": "a-single", "properties": {"backendModels": [{"resourceId": p1_model}]}}
        alias_shared = {
            "name": "a-shared",
            "properties": {"backendModels": [{"resourceId": p2_model}, {"resourceId": other_model}]},
        }
        self.client.send_request.side_effect = [
            self.session({"value": [alias_single], "nextLink": next_url}),
            self.session({"value": [alias_shared]}),
            self.session(alias_single, etag="e1"),
            self.session(status=204),
            self.session(alias_shared, etag="e2"),
            self.session({"properties": {"backendModels": [{"resourceId": other_model}]}}),
            self.session(status=204),
        ]
        self.assertIsNone(self.invoke("aigateway model-provider delete", provider_name="p"))
        calls = [(c.args[0], c.args[1]) for c in self.client._request.call_args_list]
        self.assertEqual([
            ("GET", f"https://management.azure.com{NEW}/workspaces/default/aliases"),
            ("GET", next_url),
            ("GET", f"https://management.azure.com{NEW}/workspaces/default/aliases/a-single"),
            ("DELETE", f"https://management.azure.com{NEW}/workspaces/default/aliases/a-single"),
            ("GET", f"https://management.azure.com{NEW}/workspaces/default/aliases/a-shared"),
            ("PATCH", f"https://management.azure.com{NEW}/workspaces/default/aliases/a-shared"),
            ("DELETE", f"https://management.azure.com{NEW}/workspaces/default/modelProviders/p"),
        ], calls)

        bad_links = (
            ("https://evil.example/workspaces/default/aliases?api-version=2026-11-01", "unexpected origin"),
            (
                "https://management.azure.com/subscriptions/00000000-0000-0000-0000-000000000000/"
                "resourceGroups/rg/providers/Microsoft.ApiManagement/aigateways/other/workspaces/"
                "default/aliases?api-version=2026-11-01",
                "outside the selected gateway's alias collection",
            ),
            (
                f"https://management.azure.com{NEW}/workspaces/default/aliases?api-version=2026-11-01",
                "repeated an earlier page",
            ),
            ("", "requires value\\[\\] and an optional nextLink"),
        )
        for bad_link, pattern in bad_links:
            with self.subTest(bad_link=bad_link):
                self.client._request.reset_mock()
                self.client.send_request.side_effect = [
                    self.session({"value": [alias_single], "nextLink": bad_link}),
                ]
                with self.assertRaisesRegex(AzureResponseError, pattern):
                    self.invoke("aigateway model-provider delete", provider_name="p")
                self.assertEqual(["GET"], [c.args[0] for c in self.client._request.call_args_list])

    def test_2025_09_01_preview_fallback_preserves_legacy_wire_shapes_end_to_end(self):
        with patch.dict("os.environ", {"AZURE_AIGATEWAY_API_VERSION": "2025-09-01-preview"}):
            self.client.send_request.return_value = self.session({"properties": {"kind": "Custom"}})
            self.invoke(
                "aigateway model-provider create", provider_name="custom", kind="Custom",
                custom={"endpoint": "https://example.test", "authentication": {
                    "kind": "ApiKey", "api_key": {"header_name": "Authorization", "value": "fake-secret"},
                }},
            )
            _, _, query, _, body, *_ = self.request()
            self.assertEqual({"api-version": "2025-09-01-preview"}, query)
            self.assertEqual("Custom", body["properties"]["kind"])
            self.assertEqual("fake-secret", body["properties"]["custom"]["authentication"]["apiKey"]["value"])

            self.client.send_request.reset_mock()
            self.client.send_request.side_effect = [
                self.session(status=404),
                self.session({"properties": {}}),
            ]
            self.invoke(
                "aigateway model create", provider_name="p", model_name="m",
                api_format="ResponsesApi", deployment_config={"resource_id": "/deployment"},
            )
            self.assertEqual({"api-version": "2025-09-01-preview"}, self.request()[2])
            self.assertEqual("ResponsesApi", self.request()[4]["properties"]["apiFormat"])

            self.client.send_request.reset_mock()
            self.client.send_request.side_effect = [
                self.session(status=404),
                self.session({"properties": {"endpoints": []}}),
            ]
            self.invoke(
                "aigateway mcp create", tool_server_name="t",
                blocked=["one_delete"],
                endpoints=[{
                    "namespace": "one", "kind": "mcp",
                    "mcp": {"url": "https://example.test"},
                    "credentials": {"type": "managedIdentity", "managed_identity": {"resource": "https://example.test"}},
                }],
            )
            mcp_props = self.request()[4]["properties"]
            self.assertEqual(["one_delete"], mcp_props["blocked"])
            self.assertEqual("https://example.test", mcp_props["endpoints"][0]["credentials"]["managedIdentity"]["resource"])

            self.client.send_request.reset_mock()
            self.client.send_request.side_effect = [
                self.session(status=404),
                self.session({"properties": {"kind": "OpenTelemetry"}}),
            ]
            self.invoke(
                "aigateway telemetry-exporter create",
                kind="OpenTelemetry",
                payload_capture=False,
                open_telemetry={"endpoint": "https://collector.example"},
            )
            self.assertEqual({
                "properties": {
                    "kind": "OpenTelemetry",
                    "payloadCapture": False,
                    "openTelemetry": {"endpoint": "https://collector.example"},
                },
            }, self.request()[4])

            self.client.send_request.reset_mock()
            self.client.send_request.side_effect = [
                self.session({"properties": {"policies": []}}, etag="e1"),
                self.session({"properties": {"policies": []}}),
            ]
            self.invoke(
                "aigateway policy set-rate-limit",
                rate_limit=100, period_seconds=60, rate_counter_key=["Identity"],
            )
            self.assertEqual({
                "type": "requestRateLimit",
                "callsPerPeriod": 100,
                "periodSeconds": 60,
                "counterKey": ["identity"],
                "scope": "workspace",
            }, self.request()[4]["properties"]["policies"][0])

    def test_november_list_secrets_without_etag_rechecks_get_etag_before_patch(self):
        endpoint = {
            "id": "ep-1", "namespace": "one", "kind": "mcp",
            "mcp": {"endpoint": {"url": "https://example.test"}},
        }
        self.client.send_request.side_effect = [
            self.session({"properties": {"endpoints": [endpoint]}}, etag="v1"),
            self.session({"endpoints": [{"id": "ep-1"}]}),
            self.session({"properties": {"endpoints": [endpoint]}}, etag="v2"),
        ]
        with self.assertRaisesRegex(AzureResponseError, "changed while secrets"):
            self.invoke(
                "aigateway mcp source add", tool_server_name="t", namespace="two",
                kind="mcp", mcp={"url": "https://second.test"},
            )
        self.assertEqual(
            ["GET", "POST", "GET"],
            [call.args[0] for call in self.client._request.call_args_list],
        )
