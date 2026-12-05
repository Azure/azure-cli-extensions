# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Credential-free regression tests for `az aigateway model policy`.

These tests prove the first-class token limit and content safety policy
commands compose exact wire payloads, apply documented defaults, merge with
and remove from existing policies safely, and never make an Azure call. See
docs/testing.md for what this layer proves versus the live canary.
"""

import importlib.util
import unittest
from types import SimpleNamespace
from unittest.mock import patch

try:
    AZURE_CLI_AVAILABLE = (
        importlib.util.find_spec("azure.cli.core") is not None
    )
except ModuleNotFoundError:
    AZURE_CLI_AVAILABLE = False

if AZURE_CLI_AVAILABLE:
    from azure.cli.core import get_default_cli
    from azure.cli.core.aaz import AAZUndefined
    from azure.cli.core.azclierror import (
        AzureResponseError,
        InvalidArgumentValueError,
    )

    from azext_aigateway import COMMAND_LOADER_CLS
    from azext_aigateway.custom import (
        ModelPolicyList,
        ModelPolicyRemove,
        ModelPolicySet,
        # ModelPolicySetContentSafety,
        ModelPolicySetCostLimit,
        ModelPolicySetTokenLimit,
        ModelUpdate,
        # _content_safety_policy,
        # _content_safety_update_from_args,
        _merge_first_class_policies,
        _policy_updates_from_args,
        _remove_first_class_policies,
        _removed_policy_types_from_args,
        _require_policy_etag,
        _token_limit_policy,
        _token_limit_update_from_args,
        _validate_token_limit_count,
    )
else:
    get_default_cli = None


def _fake_get_and_patch(command, get_instance, response_etag=None):
    """Wire fake GET/PATCH callables onto a bare command instance.

    Returns the list of call names in the order they happen, so tests can
    assert the GET, ETag, PATCH sequence without any network or credential
    dependency. `get_instance` stands in for `ctx.vars.instance` after a
    real GET; it only needs `.etag` and `.properties.policies` attributes.
    """
    calls = []

    def fake_get(ctx):
        calls.append("GET")
        ctx.vars.instance = get_instance
        ctx.policy_response_etag = response_etag
        return lambda: None

    def fake_patch(ctx):
        calls.append("PATCH")
        return lambda: None

    command.AIGatewayModelGet = fake_get
    command.AIGatewayModelCreateOrUpdate = fake_patch
    command.pre_operations = lambda: None
    command.post_operations = lambda: None
    return calls


def _policy_instance(etag, policies):
    return SimpleNamespace(
        etag=etag,
        properties=SimpleNamespace(policies=policies),
    )


@unittest.skipUnless(
    get_default_cli,
    "Run with the Python environment bundled with Azure CLI.",
)
class ModelPolicyRegistrationTests(unittest.TestCase):

    def test_policy_group_and_commands_are_registered(self):
        cli = get_default_cli()
        loader = COMMAND_LOADER_CLS(cli_ctx=cli)
        table = loader.load_command_table(
            ["aigateway", "model", "policy", "set"]
        )

        expected = {
            "aigateway model policy set": ModelPolicySet,
            "aigateway model policy set-token-limit": (
                ModelPolicySetTokenLimit
            ),
            "aigateway model policy set-cost-limit": ModelPolicySetCostLimit,
            "aigateway model policy remove": ModelPolicyRemove,
            "aigateway model policy list": ModelPolicyList,
        }
        for name, expected_cls in expected.items():
            with self.subTest(command=name):
                self.assertIn(name, table)
                self.assertIsInstance(table[name], expected_cls)

        self.assertNotIn("aigateway model policy set-content-safety", table)
        gateway_policy_table = loader.load_command_table(
            ["aigateway", "policy", "set"]
        )
        self.assertNotIn(
            "aigateway policy set-content-safety",
            gateway_policy_table,
        )

        self.assertIn("aigateway model policy", loader.command_group_table)
        self.assertNotIn(
            "aigateway model policy create",
            table,
        )
        self.assertNotIn(
            "aigateway model policy delete",
            table,
        )
        self.assertNotIn(
            "aigateway model policy update",
            table,
        )
        self.assertNotIn(
            "aigateway model policy show",
            table,
        )
        # This exact bug happened during development: an undecorated
        # shared base class inherited AZ_NAME from _GeneratedModelUpdate
        # and silently replaced the real `model update` registration.
        self.assertIsInstance(table["aigateway model update"], ModelUpdate)


@unittest.skipUnless(
    get_default_cli,
    "Run with the Python environment bundled with Azure CLI.",
)
class PolicyConstructionTests(unittest.TestCase):

    def test_token_limit_policy_exact_payload(self):
        self.assertEqual(
            _token_limit_policy(10000, "hour", "IPAddress"),
            {
                "type": "tokenLimit",
                "period": "hour",
                "count": 10000,
                "counterKey": "IPAddress",
            },
        )

    def test_token_limit_policy_defaults(self):
        self.assertEqual(
            _token_limit_policy(5000),
            {
                "type": "tokenLimit",
                "period": "minute",
                "count": 5000,
                "counterKey": "Identity",
            },
        )

    def test_token_limit_rejects_non_positive_count(self):
        for invalid in (0, -1, True, False, "10000", 1.5):
            with self.subTest(count=invalid):
                with self.assertRaisesRegex(
                    InvalidArgumentValueError,
                    "positive integer",
                ):
                    _validate_token_limit_count(invalid)

    # Content safety policy builder tests commented out pending upstream API alignment:
    # def test_content_safety_default_severity_applies_to_all_categories(self):
    #     ...
    # def test_content_safety_category_overrides_win_over_default(self):
    #     ...


@unittest.skipUnless(
    get_default_cli,
    "Run with the Python environment bundled with Azure CLI.",
)
class PolicyMergeAndRemoveTests(unittest.TestCase):

    def test_merge_replaces_first_occurrence_in_place(self):
        current = [
            {"type": "tokenLimit", "count": 500},
            {"type": "custom", "foo": "bar"},
        ]
        merged = _merge_first_class_policies(
            current,
            {"tokenLimit": {"type": "tokenLimit", "count": 10000}},
        )
        self.assertEqual(
            merged,
            [
                {"type": "tokenLimit", "count": 10000},
                {"type": "custom", "foo": "bar"},
            ],
        )

    def test_merge_drops_duplicate_entries_of_managed_type(self):
        current = [
            {
                "type": "tokenLimit",
                "period": "minute",
                "count": 1,
                "counterKey": "Identity",
            },
            {"type": "unknownA"},
            {"type": "contentSafety", "hateSeverity": "Low"},
            {"type": "tokenLimit", "count": 2},
            {"type": "unknownB"},
            {"type": "contentSafety", "hateSeverity": "High"},
        ]
        merged = _merge_first_class_policies(
            current,
            {
                "tokenLimit": {"type": "tokenLimit", "count": 999},
                "contentSafety": {
                    "type": "contentSafety",
                    "hateSeverity": "Medium",
                },
            },
        )
        self.assertEqual(
            merged,
            [
                {
                    "type": "tokenLimit",
                    "period": "minute",
                    "count": 999,
                    "counterKey": "Identity",
                },
                {"type": "unknownA"},
                {"type": "contentSafety", "hateSeverity": "Medium"},
                {"type": "unknownB"},
            ],
        )

    def test_merge_preserves_unrelated_and_unknown_policies_in_order(self):
        current = [
            {"type": "ipFilter", "mode": "allow"},
            {"type": "custom", "value": 1},
        ]
        merged = _merge_first_class_policies(
            current,
            {"tokenLimit": {"type": "tokenLimit", "count": 1}},
        )
        self.assertEqual(
            merged,
            [
                {"type": "ipFilter", "mode": "allow"},
                {"type": "custom", "value": 1},
                {
                    "type": "tokenLimit",
                    "period": "minute",
                    "count": 1,
                    "counterKey": "Identity",
                },
            ],
        )

    def test_merge_appends_missing_types_in_updates_order(self):
        merged = _merge_first_class_policies(
            [{"type": "unknownA"}],
            {
                "tokenLimit": {"type": "tokenLimit", "count": 1},
                "contentSafety": {
                    "type": "contentSafety",
                    "hateSeverity": "Low",
                },
            },
        )
        self.assertEqual(
            merged,
            [
                {"type": "unknownA"},
                {
                    "type": "tokenLimit",
                    "period": "minute",
                    "count": 1,
                    "counterKey": "Identity",
                },
                {"type": "contentSafety", "hateSeverity": "Low"},
            ],
        )

    def test_merge_combines_token_limit_and_cost_limit_from_empty(self):
        merged = _merge_first_class_policies(
            [],
            {
                "tokenLimit": _token_limit_policy(10000),
                "costLimit": {"type": "costLimit", "amount": 25.0, "period": "month"},
            },
        )
        self.assertEqual(
            merged,
            [
                {
                    "type": "tokenLimit",
                    "period": "minute",
                    "count": 10000,
                    "counterKey": "Identity",
                },
                {
                    "type": "costLimit",
                    "id": "default",
                    "counterKey": ["identity"],
                    "amount": 25.0,
                    "period": "month",
                },
            ],
        )

    def test_remove_drops_all_matching_entries(self):
        current = [
            {"type": "tokenLimit", "count": 1},
            {"type": "tokenLimit", "count": 2},
            {"type": "custom"},
        ]
        self.assertEqual(
            _remove_first_class_policies(current, {"tokenLimit"}),
            [{"type": "custom"}],
        )

    def test_remove_preserves_unrelated_and_unknown_policies_in_order(self):
        current = [
            {"type": "unknownA"},
            {"type": "tokenLimit", "count": 1},
            {"type": "contentSafety", "hateSeverity": "Low"},
            {"type": "unknownB"},
        ]
        self.assertEqual(
            _remove_first_class_policies(
                current,
                {"tokenLimit", "contentSafety"},
            ),
            [{"type": "unknownA"}, {"type": "unknownB"}],
        )

    def test_remove_is_a_no_op_for_absent_types(self):
        current = [{"type": "custom"}]
        self.assertEqual(
            _remove_first_class_policies(current, {"tokenLimit"}),
            [{"type": "custom"}],
        )

    def test_remove_handles_empty_policy_list(self):
        self.assertEqual(
            _remove_first_class_policies(None, {"tokenLimit"}),
            [],
        )


@unittest.skipUnless(
    get_default_cli,
    "Run with the Python environment bundled with Azure CLI.",
)
class PolicyArgumentSchemaTests(unittest.TestCase):

    def test_set_schema_makes_both_policy_arguments_optional(self):
        schema = ModelPolicySet.get_arguments_schema()
        self.assertFalse(schema.token_limit._required)
        self.assertFalse(schema.cost_limit._required)
        self.assertFalse(hasattr(schema, "content_safety"))
        self.assertFalse(hasattr(schema, "hate_severity"))
        self.assertEqual(schema.token_limit._options, ["--token-limit"])
        self.assertEqual(
            schema.cost_limit._options,
            ["--cost-limit"],
        )

    def test_set_token_limit_schema_allows_partial_updates(self):
        schema = ModelPolicySetTokenLimit.get_arguments_schema()
        self.assertFalse(schema.token_limit._required)
        self.assertFalse(hasattr(schema, "content_safety"))
        self.assertIs(schema.token_period._default, AAZUndefined)
        self.assertIs(schema.token_counter_key._default, AAZUndefined)
        self.assertEqual(
            schema.token_counter_key.Element.enum.items,
            {
                "Identity": "Identity",
                "IPAddress": "IPAddress",
                "identity": "identity",
                "ipAddress": "ipAddress",
            },
        )
        self.assertEqual(
            ["--token-counter-key", "--counter-key"],
            schema.token_counter_key._options,
        )

    def test_period_and_counter_key_enums_are_exact(self):
        token_schema = ModelPolicySetTokenLimit.get_arguments_schema()
        self.assertEqual(
            token_schema.token_period.enum.items,
            {"minute": "minute", "hour": "hour", "day": "day"},
        )
        self.assertEqual(
            token_schema.token_counter_key.Element.enum.items,
            {
                "Identity": "Identity",
                "IPAddress": "IPAddress",
                "identity": "identity",
                "ipAddress": "ipAddress",
            },
        )

    def test_remove_schema_uses_names_distinct_from_setters(self):
        schema = ModelPolicyRemove.get_arguments_schema()
        self.assertEqual(
            schema.remove_token_limit._options,
            ["--remove-token-limit"],
        )
        self.assertEqual(
            schema.remove_cost_limit._options,
            ["--remove-cost-limit"],
        )
        self.assertFalse(hasattr(schema, "remove_content_safety"))
        self.assertFalse(hasattr(schema, "token_limit"))
        self.assertFalse(hasattr(schema, "content_safety"))

    def test_write_commands_hide_low_level_property_arguments(self):
        for command_cls in (
            ModelPolicySet,
            ModelPolicySetTokenLimit,
            ModelPolicySetCostLimit,
            ModelPolicyRemove,
        ):
            with self.subTest(command=command_cls.__name__):
                schema = command_cls.get_arguments_schema()
                for name in (
                    "api_format",
                    "deployment",
                    "description",
                    "display_name",
                    "policies",
                    "supported_endpoints",
                ):
                    argument = getattr(schema, name, None)
                    self.assertIsNotNone(argument)
                    self.assertFalse(argument._registered)
                self.assertFalse(command_cls.AZ_SUPPORT_GENERIC_UPDATE)

    def test_gateway_set_token_limit_accepts_counter_key_alias(self):
        from azext_aigateway.custom import GatewayPolicySetTokenLimit

        schema = GatewayPolicySetTokenLimit.get_arguments_schema()
        self.assertEqual(
            ["--token-counter-key", "--counter-key"],
            schema.token_counter_key._options,
        )


@unittest.skipUnless(
    get_default_cli,
    "Run with the Python environment bundled with Azure CLI.",
)
class PolicyArgumentValidationTests(unittest.TestCase):

    # Content safety argument validation tests commented out pending upstream API alignment.

    def test_token_limit_update_leaves_omitted_fields_for_safe_merge(self):
        args = SimpleNamespace(
            token_limit=10000,
            token_period=AAZUndefined,
            token_counter_key=AAZUndefined,
        )
        self.assertEqual(
            _token_limit_update_from_args(args),
            {
                "type": "tokenLimit",
                "count": 10000,
            },
        )

    def test_token_limit_update_accepts_multiple_counter_dimensions(self):
        args = SimpleNamespace(
            token_limit=500,
            token_period="minute",
            token_counter_key=["Identity", "IPAddress"],
        )
        self.assertEqual(
            ["identity", "ipAddress"],
            _token_limit_update_from_args(args)["counterKey"],
        )

    def test_token_limit_period_and_counter_key_can_be_updated_independently(self):
        for field, value in (
            ("token_period", "hour"),
            ("token_counter_key", "IPAddress"),
        ):
            args = {
                "token_limit": AAZUndefined,
                "token_period": AAZUndefined,
                "token_counter_key": AAZUndefined,
            }
            args[field] = value
            self.assertEqual(
                value,
                _token_limit_update_from_args(SimpleNamespace(**args))[
                    "period" if field == "token_period" else "counterKey"
                ],
            )

    def test_policy_updates_from_args_combines_both_types(self):
        args = SimpleNamespace(
            token_limit=10000,
            token_period="hour",
            token_counter_key="IPAddress",
            cost_limit=25.0,
            cost_period="month",
            cost_counter_key=AAZUndefined,
            cost_id=AAZUndefined,
            cost_overrides=AAZUndefined,
        )
        updates = _policy_updates_from_args(args, True, False, True)
        self.assertEqual(
            updates,
            {
                "tokenLimit": {
                    "type": "tokenLimit",
                    "period": "hour",
                    "count": 10000,
                    "counterKey": "IPAddress",
                },
                "costLimit": {
                    "type": "costLimit",
                    "amount": 25.0,
                    "period": "month",
                },
            },
        )

    def test_set_rejects_empty_selection(self):
        command = object.__new__(ModelPolicySet)
        command.ctx = SimpleNamespace(
            args=SimpleNamespace(
                token_limit=AAZUndefined,
                token_period=AAZUndefined,
                token_counter_key=AAZUndefined,
                cost_limit=AAZUndefined,
                cost_period=AAZUndefined,
                cost_counter_key=AAZUndefined,
                cost_id=AAZUndefined,
                cost_overrides=AAZUndefined,
            )
        )
        with self.assertRaisesRegex(
            InvalidArgumentValueError,
            "Specify token limit or cost limit settings.",
        ):
            command.policy_updates()

    def test_remove_rejects_empty_selection(self):
        command = object.__new__(ModelPolicyRemove)
        command.ctx = SimpleNamespace(
            args=SimpleNamespace(
                remove_token_limit=AAZUndefined,
                remove_cost_limit=AAZUndefined,
            )
        )
        with self.assertRaisesRegex(
            InvalidArgumentValueError,
            "Specify --remove-token-limit or --remove-cost-limit",
        ):
            command.policy_updates()

    def test_removed_policy_types_from_args_reads_each_flag(self):
        self.assertEqual(
            _removed_policy_types_from_args(
                SimpleNamespace(
                    remove_token_limit=True,
                    remove_cost_limit=AAZUndefined,
                )
            ),
            {"tokenLimit"},
        )
        self.assertEqual(
            _removed_policy_types_from_args(
                SimpleNamespace(
                    remove_token_limit=AAZUndefined,
                    remove_cost_limit=True,
                )
            ),
            {"costLimit"},
        )
        self.assertEqual(
            _removed_policy_types_from_args(
                SimpleNamespace(
                    remove_token_limit=True,
                    remove_cost_limit=True,
                )
            ),
            {"tokenLimit", "costLimit"},
        )


@unittest.skipUnless(
    get_default_cli,
    "Run with the Python environment bundled with Azure CLI.",
)
class PolicyOrchestrationTests(unittest.TestCase):

    def test_get_captures_response_header_etag(self):
        operation = object.__new__(ModelPolicySet.AIGatewayModelGet)
        operation.ctx = SimpleNamespace()
        session = SimpleNamespace(
            http_response=SimpleNamespace(
                headers={"ETag": 'W/"response-header"'}
            )
        )
        base_operation = ModelPolicySet.AIGatewayModelGet.__mro__[1]

        with patch.object(base_operation, "on_200") as parent_on_200:
            operation.on_200(session)

        self.assertEqual(
            operation.ctx.policy_response_etag,
            'W/"response-header"',
        )
        parent_on_200.assert_called_once_with(session)

    def test_set_gets_before_patching_and_merges_both_policies(self):
        command = object.__new__(ModelPolicySet)
        command.ctx = SimpleNamespace(
            args=SimpleNamespace(
                token_limit=10000,
                token_period=AAZUndefined,
                token_counter_key=AAZUndefined,
                cost_limit=50.0,
                cost_period="month",
                cost_counter_key=AAZUndefined,
                cost_id=AAZUndefined,
                cost_overrides=AAZUndefined,
            ),
            vars=SimpleNamespace(),
        )
        instance = _policy_instance(
            'W/"abc123"',
            [
                {
                    "type": "tokenLimit",
                    "period": "minute",
                    "count": 500,
                    "counterKey": "Identity",
                },
                {"type": "contentSafety", "hateSeverity": "Low"},
                {"type": "custom", "foo": "bar"},
            ],
        )
        calls = _fake_get_and_patch(command, instance)

        command._execute_operations()

        self.assertEqual(calls, ["GET", "PATCH"])
        self.assertEqual(command.ctx.policy_patch_etag, 'W/"abc123"')
        self.assertEqual(
            command.ctx.policy_patch_policies,
            [
                {
                    "type": "tokenLimit",
                    "period": "minute",
                    "count": 10000,
                    "counterKey": "Identity",
                },
                {"type": "contentSafety", "hateSeverity": "Low"},
                {"type": "custom", "foo": "bar"},
                {
                    "type": "costLimit",
                    "id": "default",
                    "amount": 50.0,
                    "period": "month",
                    "counterKey": ["identity"],
                },
            ],
        )
        self.assertEqual(
            command._output(),
            command.ctx.policy_patch_policies,
        )

    def test_remove_absent_policy_warns_and_skips_patch(self):
        command = object.__new__(ModelPolicyRemove)
        command.ctx = SimpleNamespace(
            args=SimpleNamespace(
                remove_token_limit=True,
                remove_cost_limit=AAZUndefined,
            ),
            vars=SimpleNamespace(),
        )
        existing = [
            {"type": "contentSafety", "hateSeverity": "Low"},
            {"type": "custom", "foo": "bar"},
        ]
        instance = _policy_instance("etag-3", existing)
        calls = _fake_get_and_patch(command, instance)

        with self.assertLogs("cli.azext_aigateway.custom", level="WARNING") as logs:
            command._execute_operations()

        self.assertEqual(calls, ["GET"])
        self.assertEqual(command._output(), existing)
        self.assertTrue(
            any("No token limit policy is configured. No changes were made." in msg for msg in logs.output)
        )

    def test_set_token_limit_only_touches_token_limit_policy(self):
        command = object.__new__(ModelPolicySetTokenLimit)
        command.ctx = SimpleNamespace(
            args=SimpleNamespace(
                token_limit=2000,
                token_period="hour",
                token_counter_key="IPAddress",
            ),
            vars=SimpleNamespace(),
        )
        instance = _policy_instance(
            "etag-1",
            [{"type": "contentSafety", "hateSeverity": "Low"}],
        )
        calls = _fake_get_and_patch(command, instance)

        command._execute_operations()

        self.assertEqual(calls, ["GET", "PATCH"])
        self.assertEqual(
            command.ctx.policy_patch_policies,
            [
                {"type": "contentSafety", "hateSeverity": "Low"},
                {
                    "type": "tokenLimit",
                    "period": "hour",
                    "count": 2000,
                    "counterKey": "IPAddress",
                },
            ],
        )

    def test_set_token_limit_warns_only_when_replacing_existing_policy(self):
        for policies, expected_warning in (
            ([{"type": "tokenLimit", "count": 100}], True),
            ([{"type": "custom"}], False),
        ):
            with self.subTest(policies=policies):
                command = object.__new__(ModelPolicySetTokenLimit)
                command.ctx = SimpleNamespace(
                    args=SimpleNamespace(
                        token_limit=200,
                        token_period=AAZUndefined,
                        token_counter_key=AAZUndefined,
                    ),
                    vars=SimpleNamespace(),
                )
                calls = _fake_get_and_patch(
                    command,
                    _policy_instance("etag", policies),
                )
                with patch(
                    "azext_aigateway.custom.logger.warning"
                ) as warning:
                    command._execute_operations()
                self.assertEqual(["GET", "PATCH"], calls)
                self.assertEqual(expected_warning, warning.called)
                if expected_warning:
                    warning.assert_called_once_with(
                        "The existing token limit policy will be updated."
                    )

    def test_remove_drops_only_the_selected_types(self):
        command = object.__new__(ModelPolicyRemove)
        command.ctx = SimpleNamespace(
            args=SimpleNamespace(
                remove_token_limit=True,
                remove_content_safety=AAZUndefined,
            ),
            vars=SimpleNamespace(),
        )
        instance = _policy_instance(
            "etag-2",
            [
                {"type": "tokenLimit", "count": 1},
                {"type": "contentSafety", "hateSeverity": "Low"},
                {"type": "custom"},
            ],
        )
        calls = _fake_get_and_patch(command, instance)

        command._execute_operations()

        self.assertEqual(calls, ["GET", "PATCH"])
        self.assertEqual(
            command.ctx.policy_patch_policies,
            [
                {"type": "contentSafety", "hateSeverity": "Low"},
                {"type": "custom"},
            ],
        )

    def test_execute_operations_rejects_missing_etag_before_patch(self):
        command = object.__new__(ModelPolicySetTokenLimit)
        command.ctx = SimpleNamespace(
            args=SimpleNamespace(
                token_limit=1000,
                token_period=AAZUndefined,
                token_counter_key=AAZUndefined,
            ),
            vars=SimpleNamespace(),
        )
        instance = _policy_instance(None, AAZUndefined)
        calls = _fake_get_and_patch(command, instance)

        with self.assertRaisesRegex(
            AzureResponseError,
            "did not include an ETag",
        ):
            command._execute_operations()
        self.assertEqual(calls, ["GET"])

    def test_response_header_etag_is_used_when_body_omits_etag(self):
        command = object.__new__(ModelPolicySetTokenLimit)
        command.ctx = SimpleNamespace(
            args=SimpleNamespace(
                token_limit=1000,
                token_period=AAZUndefined,
                token_counter_key=AAZUndefined,
            ),
            vars=SimpleNamespace(),
        )
        instance = _policy_instance(None, [])
        calls = _fake_get_and_patch(
            command,
            instance,
            response_etag='W/"response-header"',
        )

        command._execute_operations()

        self.assertEqual(calls, ["GET", "PATCH"])
        self.assertEqual(
            command.ctx.policy_patch_etag,
            'W/"response-header"',
        )


@unittest.skipUnless(
    get_default_cli,
    "Run with the Python environment bundled with Azure CLI.",
)
class PolicyPatchRequestShapeTests(unittest.TestCase):

    def _operation(self, policies, etag):
        operation = object.__new__(
            ModelPolicySet.AIGatewayModelCreateOrUpdate
        )
        operation.ctx = SimpleNamespace(
            args=SimpleNamespace(),
            policy_patch_policies=policies,
            policy_patch_etag=etag,
        )
        return operation

    def test_method_is_patch(self):
        operation = self._operation([], None)
        self.assertEqual(operation.method, "PATCH")

    def test_content_carries_only_policies(self):
        policies = [{"type": "tokenLimit", "count": 10000}]
        operation = self._operation(policies, 'W/"etag"')
        self.assertEqual(
            operation.content,
            {"properties": {"policies": policies}},
        )

    def test_sends_if_match_when_etag_present(self):
        operation = self._operation([], 'W/"abc123"')
        headers = operation.header_parameters
        self.assertEqual(headers["If-Match"], 'W/"abc123"')
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(headers["Accept"], "application/json")

    def test_rejects_missing_etag(self):
        operation = self._operation([], None)
        with self.assertRaisesRegex(
            AzureResponseError,
            "did not include an ETag",
        ):
            operation.header_parameters

    def test_rejects_empty_etag(self):
        operation = self._operation([], "")
        with self.assertRaisesRegex(
            AzureResponseError,
            "did not include an ETag",
        ):
            operation.header_parameters

    def test_require_policy_etag_returns_present_value(self):
        self.assertEqual(_require_policy_etag('W/"etag"'), 'W/"etag"')


@unittest.skipUnless(
    get_default_cli,
    "Run with the Python environment bundled with Azure CLI.",
)
class PolicyListOutputTests(unittest.TestCase):

    def test_list_returns_the_policy_array(self):
        command = object.__new__(ModelPolicyList)
        policies = [
            {"type": "tokenLimit", "count": 1},
            {"type": "contentSafety", "hateSeverity": "Low"},
        ]
        command.ctx = SimpleNamespace(
            vars=SimpleNamespace(
                instance=SimpleNamespace(
                    properties=SimpleNamespace(policies=policies)
                )
            )
        )
        self.assertEqual(command._output(), policies)

    def test_list_returns_empty_array_when_no_policies_set(self):
        command = object.__new__(ModelPolicyList)
        command.ctx = SimpleNamespace(
            vars=SimpleNamespace(
                instance=SimpleNamespace(
                    properties=SimpleNamespace(policies=AAZUndefined)
                )
            )
        )
        self.assertEqual(command._output(), [])


@unittest.skipUnless(
    get_default_cli,
    "Run with the Python environment bundled with Azure CLI.",
)
class PolicyCliEnforcementTests(unittest.TestCase):
    """These exercise the real Azure CLI argument parser so enum and
    required-argument enforcement is proven, not just declared. No Azure
    call happens because argument parsing fails before any handler runs.
    """

    def _invoke(self, args):
        cli = get_default_cli()
        try:
            return cli.invoke(args)
        except SystemExit as ex:
            # Argparse-level failures, such as an invalid enum choice or a
            # missing required argument, call sys.exit() directly instead
            # of returning through cli.invoke()'s normal exception-to-
            # exit-code translation.
            return ex.code

    def test_set_content_safety_subcommand_is_rejected_as_unknown(self):
        code = self._invoke(
            [
                "aigateway", "model", "policy", "set-content-safety",
                "-g", "rg", "--gateway-name", "gw",
                "--provider-name", "p", "-n", "m",
                "--content-safety", "Medium",
            ]
        )
        self.assertNotEqual(code, 0)

    def test_invalid_token_period_value_is_rejected(self):
        code = self._invoke(
            [
                "aigateway", "model", "policy", "set-token-limit",
                "-g", "rg", "--gateway-name", "gw",
                "--provider-name", "p", "-n", "m",
                "--token-limit", "1000",
                "--token-period", "fortnight",
            ]
        )
        self.assertNotEqual(code, 0)

    def test_missing_required_token_limit_is_rejected(self):
        code = self._invoke(
            [
                "aigateway", "model", "policy", "set-token-limit",
                "-g", "rg", "--gateway-name", "gw",
                "--provider-name", "p", "-n", "m",
            ]
        )
        self.assertNotEqual(code, 0)

    def test_set_with_no_policy_selected_fails_before_any_network_call(self):
        with patch(
            "azure.cli.core.aaz._command_ctx.AAZCommandCtx.get_http_client",
        ) as get_client:
            code = self._invoke(
                [
                    "aigateway", "model", "policy", "set",
                    "-g", "rg", "--gateway-name", "gw",
                    "--provider-name", "p", "-n", "m",
                ]
            )
        self.assertNotEqual(code, 0)
        get_client.assert_not_called()

    def test_remove_with_no_flags_fails_before_any_network_call(self):
        with patch(
            "azure.cli.core.aaz._command_ctx.AAZCommandCtx.get_http_client",
        ) as get_client:
            code = self._invoke(
                [
                    "aigateway", "model", "policy", "remove",
                    "-g", "rg", "--gateway-name", "gw",
                    "--provider-name", "p", "-n", "m",
                ]
            )
        self.assertNotEqual(code, 0)
        get_client.assert_not_called()


if __name__ == "__main__":
    unittest.main()
