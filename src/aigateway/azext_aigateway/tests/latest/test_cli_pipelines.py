# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Real parser/transport coverage for configured defaults and JSON pipelines."""

import io
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from azure.cli.core.azclierror import HTTPError, InvalidArgumentValueError
from azure.cli.core import get_default_cli

from azext_aigateway import COMMAND_LOADER_CLS
from azext_aigateway._pipe import _records, route_piped
from azext_aigateway.tests.latest.test_new_rp import response
from azext_aigateway.tests.latest import test_new_rp_cli as cli_tests


ROOT_ID = cli_tests.ROOT_ID
PROVIDER_ID = ROOT_ID + "/workspaces/default/modelProviders/provider"
MODEL_ID = PROVIDER_ID + "/models/chat"
ALIAS_ID = ROOT_ID + "/workspaces/default/aliases/chat"


class PipelineCliTests(unittest.TestCase):
    setUp = cli_tests.NewRpCliTests.setUp
    invoke = cli_tests.NewRpCliTests.invoke
    session = cli_tests.NewRpCliTests.session

    def piped(self, args, data):
        with patch("sys.stdin", io.StringIO(json.dumps(data))):
            return self.invoke(["aigateway", *args])

    def test_gateway_defaults_work_for_root_child_and_alias_commands(self):
        Path(self.config.name, "config").write_text("[defaults]\ngroup=rg\naigateway=gw\n")
        for words, payload in (
            (["show"], {"id": ROOT_ID, "name": "gw"}),
            (["model-provider", "list"], {"value": []}),
            (["model-alias", "list"], {"value": []}),
        ):
            with self.subTest(command=words):
                self.root_request.reset_mock()
                self.root_request.side_effect = (
                    lambda _, method, url, **kwargs: (
                        self._root_response(url, payload if words == ["show"] else {"id": ROOT_ID})
                    )
                )
                self.client.send_request.return_value = self.session(payload)
                with patch("sys.stdin", io.StringIO("")):
                    code, _, errors = self.invoke(["aigateway", *words])
                self.assertEqual(0, code, errors)
                self.assertTrue(any(ROOT_ID in call.args[2] for call in self.root_request.call_args_list))

    @staticmethod
    def _root_response(url, payload):
        if "/service/" in url:
            raise HTTPError("not found", response(404))
        return response(body=payload)

    def test_provider_pipe_lists_models_and_preserves_provider_scope(self):
        for data in ({"id": PROVIDER_ID}, [{"id": PROVIDER_ID}, {"id": PROVIDER_ID.upper()}]):
            self.client.send_request.reset_mock()
            self.client.send_request.side_effect = [
                self.session({"id": PROVIDER_ID, "properties": {}}),
                self.session({
                    "value": [{
                        "id": MODEL_ID,
                        "name": "chat",
                        "properties": {},
                    }],
                }),
            ]
            code, result, errors = self.piped(["model", "list"], data)
            self.assertEqual(0, code, errors)
            self.assertEqual([MODEL_ID], [model["id"] for model in result.result])
            self.assertEqual(2, self.client.send_request.call_count)
            self.assertIn(PROVIDER_ID + "/models?", self.client.send_request.call_args.kwargs["request"].url)
        self.root_request.assert_not_called()

    def test_models_pipe_filters_aliases_case_insensitively_across_all_pages(self):
        matching = {"id": ALIAS_ID, "properties": {"backendModels": [{"resourceId": MODEL_ID.upper()}]}}
        other = {"id": ALIAS_ID + "-other", "properties": {"backendModels": [{"resourceId": MODEL_ID + "-other"}]}}
        collection = ROOT_ID + "/workspaces/default/aliases"
        self.client.send_request.side_effect = [
            self.session({"value": [other], "nextLink": "https://management.azure.com" + collection + "?page=2"}),
            self.session({"value": [matching]}),
        ]
        code, result, errors = self.piped(["model-alias", "list"], [{"id": MODEL_ID}])
        self.assertEqual(0, code, errors)
        self.assertEqual([matching["id"]], [alias["id"] for alias in result.result])
        self.assertEqual(matching["properties"], result.result[0]["properties"])
        self.assertEqual(2, self.client.send_request.call_count)
        self.root_request.assert_not_called()

    def test_models_pipe_creates_default_alias_with_explicit_backend_weights(self):
        self.root_request.return_value = response(body={"id": ROOT_ID})
        self.client.send_request.side_effect = [
            self._missing_alias(),
            self.session({"id": ALIAS_ID, "properties": {"aliasName": "chat"}}),
        ]
        code, result, errors = self.piped(["model-alias", "create"], {"id": MODEL_ID, "name": "chat"})
        self.assertEqual(0, code, errors)
        self.assertEqual(ALIAS_ID, result.result[0]["id"])
        request = self.client.send_request.call_args.kwargs["request"]
        self.assertEqual("PUT", request.method)
        self.assertEqual({
            "aliasName": "chat",
            "backendModels": [{"resourceId": MODEL_ID, "priority": 0, "weight": 100}],
        }, json.loads(request.body)["properties"])

    def test_model_alias_create_empty_stdin_without_scope_reports_gateway_error(self):
        with patch("sys.stdin", io.StringIO("")):
            code, result, _ = self.invoke(["aigateway", "model-alias", "create"])
        self.assertNotEqual(0, code)
        self.assertIn("Specify --gateway-name and --resource-group", str(result.error))
        self.assertNotIn("'None'", str(result.error))
        self.root_request.assert_not_called()
        self.client.send_request.assert_not_called()

    def test_model_alias_create_empty_stdin_without_name_reports_name_or_pipe_error(self):
        with patch("sys.stdin", io.StringIO("")):
            code, result, _ = self.invoke([
                "aigateway", "model-alias", "create", "-g", "rg", "--gateway-name", "gw",
            ])
        self.assertNotEqual(0, code)
        self.assertIn(
            "Specify --name/-n for the model alias, or pipe JSON from "
            "'az aigateway model list -o json'; no request was sent.",
            str(result.error),
        )
        self.assertNotIn("'None'", str(result.error))
        self.root_request.assert_not_called()
        self.client.send_request.assert_not_called()

    def test_model_alias_create_non_tty_empty_stdin_with_explicit_args_succeeds(self):
        self.root_request.return_value = response(
            body={"id": ROOT_ID, "properties": {"provisioningState": "Active"}},
        )
        self.client.send_request.side_effect = [
            self._missing_alias(),
            self.session({"id": ALIAS_ID, "properties": {"aliasName": "chat"}}),
        ]
        with patch("sys.stdin", io.StringIO("")):
            code, result, errors = self.invoke([
                "aigateway", "model-alias", "create", "-g", "rg", "--gateway-name", "gw",
                "-n", "chat", "--backend-model", f"resource-id={MODEL_ID}",
            ])
        self.assertEqual(0, code, (errors, result.error))
        self.assertEqual(ALIAS_ID, result.result["id"])

    def test_piped_table_text_reports_contextual_output_json_for_each_command(self):
        table_text = "Name    ResourceGroup\n------  ---------------\nchat    rg-aigateway\n"
        for argv, expected in (
            (
                ["aigateway", "model", "list"],
                "az aigateway model-provider list ... -o json | az aigateway model list",
            ),
            (
                ["aigateway", "model-alias", "list"],
                "az aigateway model list ... -o json | az aigateway model-alias list",
            ),
            (
                ["aigateway", "model-alias", "create"],
                "az aigateway model list ... -o json | az aigateway model-alias create",
            ),
            (
                ["aigateway", "model-provider", "import", "-g", "rg", "--gateway-name", "gw"],
                "az cognitiveservices account list ... -o json | az aigateway model-provider import",
            ),
        ):
            with self.subTest(argv=argv), patch("sys.stdin", io.StringIO(table_text)):
                code, result, _ = self.invoke(argv)
                self.assertNotEqual(0, code)
                self.assertIn(expected, str(result.error))

    def test_provider_models_alias_pipeline_aggregates_multiple_providers(self):
        second_provider = PROVIDER_ID + "-second"
        second_model = second_provider + "/models/second"
        self.client.send_request.side_effect = [
            self.session({"id": PROVIDER_ID, "properties": {}}),
            self.session({"value": [{"id": MODEL_ID, "name": "chat"}]}),
            self.session({"id": second_provider, "properties": {}}),
            self.session({"value": [{"id": second_model, "name": "second"}]}),
        ]
        code, result, errors = self.piped(
            ["model", "list"], [{"id": PROVIDER_ID}, {"id": second_provider}],
        )
        self.assertEqual(0, code, errors)
        models = result.result
        self.assertEqual([MODEL_ID, second_model], [item["id"] for item in models])
        self.root_request.return_value = response(body={"id": ROOT_ID})
        self.client.send_request.side_effect = [
            self._missing_alias(), self.session({"id": ALIAS_ID, "properties": {"aliasName": "chat"}}),
            self._missing_alias(),
            self.session({"id": ALIAS_ID.replace("/chat", "/second"), "properties": {"aliasName": "second"}}),
        ]
        code, result, errors = self.piped(["model-alias", "create"], models)
        self.assertEqual(0, code, errors)
        self.assertEqual(["chat", "second"], [item["properties"]["aliasName"] for item in result.result])

    def test_provider_pipeline_preserves_legacy_family(self):
        provider_id = PROVIDER_ID.replace("/aigateways/", "/service/")
        model_id = MODEL_ID.replace("/aigateways/", "/service/")
        self.client.send_request.side_effect = [
            self.session({
                "value": [{
                    "id": model_id,
                    "name": "chat",
                    "properties": {},
                }],
            }),
        ]
        self.root_request.return_value = response(
            body={"id": provider_id, "properties": {}},
        )
        code, result, errors = self.piped(["model", "list"], {"id": provider_id})
        self.assertEqual(0, code, errors)
        self.assertEqual(model_id, result.result[0]["id"])
        self.assertIn(provider_id + "/models?", self.client.send_request.call_args.kwargs["request"].url)
        self.root_request.assert_called_once()

    def _missing_alias(self):
        session = self.session({"error": {"code": "ResourceNotFound"}})
        session.http_response.status_code = 404
        return session

    def test_model_provider_option_alias_and_get_command_parse(self):
        self.root_request.side_effect = lambda _, method, url, **kwargs: self._root_response(url, {"id": ROOT_ID})
        self.client.send_request.return_value = self.session({"id": MODEL_ID, "properties": {}})
        code, result, errors = self.invoke([
            "aigateway", "model", "get", "--resource-group", "rg", "--gateway-name", "gw",
            "--model-provider", "provider", "--name", "chat",
        ])
        self.assertEqual(0, code, errors)
        self.assertEqual(MODEL_ID, result.result["id"])
        for name in (
            "show", "get", "create", "update", "delete",
            "policy list", "policy set", "policy set-token-limit", "policy set-cost-limit", "policy remove",
        ):
            command = "aigateway model " + name
            recipe = COMMAND_LOADER_CLS(cli_ctx=get_default_cli()).load_command_table(command.split())[command]
            self.assertIn("--model-provider", recipe.get_arguments_schema().provider_name._options)

    def test_missing_low_level_deployment_is_rejected_without_put_for_both_families(self):
        for root in (ROOT_ID, ROOT_ID.replace("/aigateways/", "/service/")):
            self.client.send_request.reset_mock()
            def discover(_, method, url, **kwargs):
                if root not in url:
                    raise HTTPError("not found", response(404))
                return response(body={"id": root})
            self.root_request.side_effect = discover
            code, result, _ = self.invoke([
                "aigateway", "model", "create", "--resource-group", "rg", "--gateway-name", "gw",
                "--model-provider", "provider", "--name", "chat",
            ])
            self.assertNotEqual(0, code)
            self.assertIn("--deployment-config is required", str(result.error))
            self.client.send_request.assert_not_called()
        self.assertTrue(all(call.args[1] == "GET" for call in self.root_request.call_args_list))

    def test_all_generated_gateway_arguments_have_the_configured_default(self):
        loader = COMMAND_LOADER_CLS(cli_ctx=get_default_cli())
        for name, recipe in loader.load_command_table(["aigateway"]).items():
            schema = recipe.get_arguments_schema()
            if hasattr(schema, "gateway_name"):
                with self.subTest(command=name):
                    self.assertEqual("aigateway", schema.gateway_name._configured_default)


class PipelineValidationTests(unittest.TestCase):
    def run_pipe(self, name, data, args=None):
        execute = Mock(return_value=[])
        with patch("sys.stdin", io.StringIO(json.dumps(data))):
            result = route_piped(SimpleNamespace(name=name), args or {}, execute)
        return result, execute

    def test_empty_input_array_is_network_free(self):
        result, execute = self.run_pipe("aigateway model-alias create", [])
        self.assertEqual((True, []), result)
        execute.assert_not_called()

    def test_records_with_table_text_mentions_contextual_output_json(self):
        table_text = "Name    ResourceGroup\n------  ---------------\nchat    rg-aigateway\n"
        with self.assertRaises(InvalidArgumentValueError) as alias_ctx:
            _records(table_text, models=True)
        self.assertIn("-o json", str(alias_ctx.exception))
        self.assertIn(
            "az aigateway model list ... -o json | az aigateway model-alias create",
            str(alias_ctx.exception),
        )

        with self.assertRaises(InvalidArgumentValueError) as alias_list_ctx:
            _records(table_text, models=True, command_name="aigateway model-alias list")
        self.assertIn(
            "az aigateway model list ... -o json | az aigateway model-alias list",
            str(alias_list_ctx.exception),
        )

        with self.assertRaises(InvalidArgumentValueError) as model_list_ctx:
            _records(table_text, models=False)
        self.assertIn("-o json", str(model_list_ctx.exception))
        self.assertIn(
            "az aigateway model-provider list ... -o json | az aigateway model list",
            str(model_list_ctx.exception),
        )
        self.assertNotIn("model-alias create", str(model_list_ctx.exception))

        with self.assertRaises(InvalidArgumentValueError) as import_ctx:
            _records(table_text, models=False, command_name="aigateway model-provider import")
        self.assertIn(
            "az cognitiveservices account list ... -o json | az aigateway model-provider import",
            str(import_ctx.exception),
        )

    def test_bad_input_and_scope_conflicts_are_rejected_before_any_write(self):
        for data, args in (
            ([{"id": MODEL_ID}, {"id": "invalid"}], {}),
            ([{"id": MODEL_ID}], {"gateway_name": "different"}),
            ([{"id": MODEL_ID}], {"pagination_limit": 1}),
            ([{"id": MODEL_ID}, {"id": MODEL_ID.replace("/provider/", "/other/")}], {}),
        ):
            execute = Mock()
            with self.subTest(data=data, args=args), patch("sys.stdin", io.StringIO(json.dumps(data))):
                with self.assertRaises(InvalidArgumentValueError):
                    route_piped(SimpleNamespace(name="aigateway model-alias create"), args, execute)
                execute.assert_not_called()

    def test_sanitized_alias_name_preserves_callable_model_name(self):
        execute = Mock(return_value={})
        with patch("sys.stdin", io.StringIO(json.dumps({"id": MODEL_ID, "name": "chat/v2"}))):
            route_piped(SimpleNamespace(name="aigateway model-alias create"), {}, execute)
        self.assertEqual("chat-v2", execute.call_args.args[0]["alias_name"])
        self.assertEqual("chat/v2", execute.call_args.args[0]["routing_name"])

    def test_invalid_callable_model_name_is_rejected(self):
        execute = Mock(return_value={})
        with patch("sys.stdin", io.StringIO(json.dumps({"id": MODEL_ID, "name": "chat(v2)"}))):
            with self.assertRaises(InvalidArgumentValueError):
                route_piped(SimpleNamespace(name="aigateway model-alias create"), {}, execute)
        execute.assert_not_called()

    def test_piped_resource_ignores_configured_defaults_but_rejects_conflicting_explicit_subscription(self):
        from azure.cli.core.commands.validators import DefaultStr

        execute = Mock(return_value=[])
        cmd = SimpleNamespace(name="aigateway model list", _explicit_subscription=None)
        args = {
            "subscription": DefaultStr("configured-sub"),
            "resource_group": DefaultStr("configured-rg"),
            "gateway_name": DefaultStr("configured-gw"),
        }
        with patch("sys.stdin", io.StringIO(json.dumps({"id": PROVIDER_ID}))):
            route_piped(cmd, args, execute)
        execute.assert_called_once()
        self.assertEqual(cli_tests.SUBSCRIPTION, execute.call_args.args[0]["subscription"])

        conflict_execute = Mock(return_value=[])
        conflict_cmd = SimpleNamespace(
            name="aigateway model list",
            _explicit_subscription="11111111-1111-1111-1111-111111111111",
        )
        with patch("sys.stdin", io.StringIO(json.dumps({"id": PROVIDER_ID}))):
            with self.assertRaises(InvalidArgumentValueError):
                route_piped(conflict_cmd, {"subscription": "11111111-1111-1111-1111-111111111111"}, conflict_execute)
        conflict_execute.assert_not_called()
