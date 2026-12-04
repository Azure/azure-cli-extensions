# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import copy
import unittest

from azext_aigateway.tests.latest.test_onboarding import _load_module


policies = _load_module("_policies")


class SharedPolicyTests(unittest.TestCase):
    def test_build_merge_normalize_and_remove_without_cli_dependencies(self):
        current = [
            {"type": "custom", "settings": {"preserved": True}},
            {"type": "tokenLimit", "count": 1, "counterKey": "IPAddress"},
            {"type": "tokenLimit", "count": 2},
        ]
        before = copy.deepcopy(current)
        updates = policies.policy_updates({
            "token_limit": 50, "token_counter_key": "Identity",
        }, True, False)
        merged = policies.apply_policy_updates(current, updates)
        normalized = policies.new_rp_policies(merged)
        self.assertEqual(["custom", "tokenLimit"], [item["type"] for item in normalized])
        self.assertEqual(["identity"], normalized[1]["counterKey"])
        self.assertEqual(before, current)
        removed = policies.removed_policy_types({"remove_token_limit": True})
        self.assertEqual([current[0]], policies.apply_policy_updates(current, removed))

    def test_normalizes_multiple_counter_keys_without_mutating_input(self):
        current = [{
            "type": "tokenLimit",
            "counterKey": ["Identity", "IPAddress"],
        }]
        normalized = policies.new_rp_policies(current)
        self.assertEqual(
            [{"type": "tokenLimit", "counterKey": ["identity", "ipAddress"]}],
            normalized,
        )
        self.assertEqual(["Identity", "IPAddress"], current[0]["counterKey"])

    def test_policy_builder_preserves_multiple_counter_dimensions(self):
        result = policies.policy_updates({
            "token_limit": 50,
            "token_counter_key": ["Identity", "IPAddress"],
        }, True, False)
        self.assertEqual(
            ["identity", "ipAddress"],
            result["tokenLimit"]["counterKey"],
        )

    def test_partial_token_limit_updates_preserve_omitted_fields(self):
        current = [{
            "type": "tokenLimit",
            "period": "hour",
            "count": 25,
            "counterKey": ["identity", "ipAddress"],
            "unknown": "preserved",
        }]
        updates = policies.policy_updates(
            {"token_period": "day"},
            True,
            False,
        )
        self.assertEqual(
            [{
                "type": "tokenLimit",
                "period": "day",
                "count": 25,
                "counterKey": ["identity", "ipAddress"],
                "unknown": "preserved",
            }],
            policies.merge_policies(current, updates),
        )

    def test_partial_cost_limit_updates_preserve_identity_and_overrides(self):
        current = [{
            "type": "costLimit",
            "amount": 100,
            "period": "day",
            "id": "provider-budget",
            "overrides": [{"model": "expensive", "amount": 25}],
        }]
        updates = policies.policy_updates(
            {"cost_limit": 200},
            False,
            False,
            True,
        )
        self.assertEqual(
            [{
                "type": "costLimit",
                "amount": 200,
                "period": "day",
                "id": "provider-budget",
                "overrides": [{"model": "expensive", "amount": 25}],
            }],
            policies.merge_policies(current, updates),
        )

    def test_new_cost_limit_defaults_id_and_normalizes_counter_keys(self):
        updates = policies.policy_updates(
            {
                "cost_amount": 5,
                "cost_period": "day",
                "cost_counter_key": ["Identity", "IPAddress"],
            },
            False,
            False,
            True,
        )
        self.assertEqual(
            [{
                "type": "costLimit",
                "amount": 5,
                "period": "day",
                "counterKey": ["identity", "ipAddress"],
                "id": "default",
            }],
            policies.new_rp_policies(policies.merge_policies([], updates)),
        )

    def test_rate_limit_conversion_and_partial_merge(self):
        updates = policies.request_rate_limit_policy(
            count=100,
            period="minute",
            counter_key=["Identity", "IPAddress"],
            scope="workspace",
        )
        created = policies.new_rp_policies(
            policies.merge_policies([], {"requestRateLimit": updates})
        )
        self.assertEqual(
            [{
                "type": "requestRateLimit",
                "callsPerPeriod": 100,
                "periodSeconds": 60,
                "counterKey": ["identity", "ipAddress"],
                "scope": "workspace",
            }],
            created,
        )
        current = [{
            "type": "requestRateLimit",
            "callsPerPeriod": 50,
            "periodSeconds": 3600,
            "counterKey": ["ipAddress"],
            "scope": "workspace",
        }]
        partial = policies.request_rate_limit_policy(period_seconds=60)
        self.assertEqual(
            [{
                **current[0],
                "periodSeconds": 60,
            }],
            policies.new_rp_policies(
                policies.merge_policies(current, {"requestRateLimit": partial})
            ),
        )

    def test_ip_filter_uses_live_arm_wire_names(self):
        self.assertEqual(
            {
                "type": "ipFilter",
                "action": "allow",
                "cidrRanges": ["203.0.113.0/24"],
            },
            policies.ip_filter_policy("Allow", ["203.0.113.0/24"]),
        )

    def test_cost_limit_accepts_fractional_amounts_and_rejects_non_finite_values(self):
        updates = policies.policy_updates(
            {"cost_amount": 10.25, "cost_period": "month"},
            False,
            False,
            True,
        )
        self.assertEqual(
            {"type": "costLimit", "amount": 10.25, "period": "month"},
            updates["costLimit"],
        )
        for amount in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(amount=amount), self.assertRaisesRegex(
                ValueError, "non-negative number"
            ):
                policies.policy_updates(
                    {"cost_amount": amount},
                    False,
                    False,
                    True,
                )

    def test_partial_token_limit_requires_count_when_creating_policy(self):
        updates = policies.policy_updates(
            {"token_period": "hour"},
            True,
            False,
        )
        with self.assertRaisesRegex(ValueError, "token-limit is required"):
            policies.merge_policies([], updates)

    def test_shared_validation_rejects_invalid_counts(self):
        for values in (
            {"token_limit": 0}, {"token_limit": True},
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                policies.policy_updates(values, True, False)

    def test_serialize_policies_for_api_switches_rate_limit_and_cost_claims_by_version(self):
        canonical = policies.new_rp_policies([
            {
                "type": "requestRateLimit",
                "callsPerPeriod": 120,
                "periodSeconds": 60,
                "counterKey": ["Identity", "IPAddress"],
                "scope": "workspace",
            },
            {
                "type": "requestRateLimit",
                "callsPerPeriod": 15,
                "periodSeconds": 45,
                "counterKey": ["ipAddress"],
            },
            {
                "type": "costLimit",
                "amount": 25,
                "period": "month",
                "counterKey": ["identity"],
                "overrides": [{"amount": 10, "claims": {"tid": "tenant-1"}}],
            },
        ])
        november = policies.serialize_policies_for_api(canonical, "2026-11-01")
        self.assertEqual(
            november[0],
            {
                "type": "requestRateLimit",
                "count": 120,
                "period": "minute",
                "counterKey": ["identity", "ipAddress"],
                "scope": "workspace",
            },
        )
        self.assertEqual(
            november[1],
            {
                "type": "requestRateLimit",
                "count": 15,
                "period": "PT45S",
                "counterKey": ["ipAddress"],
            },
        )
        self.assertEqual(
            november[2]["overrides"],
            [{"amount": 10, "claims": [{"name": "tid", "value": "tenant-1"}]}],
        )

        preview = policies.serialize_policies_for_api(canonical, "2025-09-01-preview")
        self.assertEqual(
            preview[0],
            {
                "type": "requestRateLimit",
                "callsPerPeriod": 120,
                "periodSeconds": 60,
                "counterKey": ["identity", "ipAddress"],
                "scope": "workspace",
            },
        )
        self.assertEqual(
            preview[2]["overrides"],
            [{"amount": 10, "claims": {"tid": "tenant-1"}}],
        )

    def test_missing_policy_types_preserves_deterministic_order(self):
        current = [{"type": "costLimit", "amount": 10, "period": "day"}]
        self.assertEqual(
            ["tokenLimit", "requestRateLimit"],
            policies.missing_policy_types(
                current,
                {"requestRateLimit", "tokenLimit", "costLimit"},
            ),
        )

    def test_mcp_policy_merge_preserves_unrelated_and_partial_fields(self):
        current = [
            {
                "type": "requestRateLimit",
                "count": 100,
                "period": "minute",
                "counterKey": ["identity"],
            },
            {
                "type": "agentHooks",
                "id": "guard",
                "mode": "failClosed",
                "headers": [
                    {"name": "Authorization", "value": "Bearer secret"},
                ],
            },
        ]
        merged = policies.merge_policy_array(
            current,
            [
                {
                    "type": "agentHooks",
                    "id": "guard",
                    "mode": "failOpen",
                    "headers": [
                        {"name": "Authorization", "value": "***"},
                    ],
                },
            ],
        )
        self.assertEqual(
            {
                "type": "requestRateLimit",
                "callsPerPeriod": 100,
                "periodSeconds": 60,
                "counterKey": ["identity"],
            },
            merged[0],
        )
        self.assertEqual("failOpen", merged[1]["mode"])
        self.assertEqual(
            "Bearer secret",
            merged[1]["headers"][0]["value"],
        )

    def test_mcp_policy_merge_applies_ga_alias_updates(self):
        merged = policies.merge_policy_array(
            [
                {
                    "type": "requestRateLimit",
                    "callsPerPeriod": 10,
                    "periodSeconds": 60,
                },
                {
                    "type": "ipFilter",
                    "action": "allow",
                    "cidrRanges": ["10.0.0.0/8"],
                },
            ],
            [
                {"type": "requestRateLimit", "count": 20},
                {
                    "type": "ipFilter",
                    "mode": "deny",
                    "addresses": ["192.0.2.0/24"],
                },
            ],
        )
        self.assertEqual(20, merged[0]["callsPerPeriod"])
        self.assertEqual(60, merged[0]["periodSeconds"])
        self.assertNotIn("count", merged[0])
        self.assertEqual("deny", merged[1]["action"])
        self.assertEqual(["192.0.2.0/24"], merged[1]["cidrRanges"])
        self.assertNotIn("mode", merged[1])

    def test_mcp_policy_merge_matches_unique_default_id_and_can_clear(self):
        current = [{
            "type": "costLimit",
            "id": "default",
            "amount": 5,
            "period": "day",
        }]
        self.assertEqual(
            [{
                "type": "costLimit",
                "id": "default",
                "amount": 10,
                "period": "day",
            }],
            policies.merge_policy_array(
                current,
                [{"type": "costLimit", "amount": 10}],
            ),
        )
        self.assertEqual([], policies.merge_policy_array(current, []))

    def test_mcp_policy_merge_recovers_dictionary_headers(self):
        current = [{
            "type": "agentHooks",
            "authentication": {
                "kind": "header",
                "headers": {"X-Key": ["secret"]},
            },
        }]
        merged = policies.merge_policy_array(
            current,
            [{
                "type": "agentHooks",
                "authentication": {
                    "kind": "header",
                    "headers": "***",
                },
            }],
        )
        self.assertEqual(
            {"X-Key": ["secret"]},
            merged[0]["authentication"]["headers"],
        )

    def test_mcp_policy_merge_rejects_redaction_in_recovered_headers(self):
        for headers in ({"X-Key": ["***"]}, [{"name": "X-Key", "value": "***"}]):
            with self.subTest(headers=headers), self.assertRaisesRegex(
                ValueError,
                "could not be recovered",
            ):
                policies.merge_policy_array(
                    [{"type": "agentHooks", "headers": headers}],
                    [{"type": "agentHooks", "headers": "***"}],
                )

    def test_mcp_policy_merge_fails_closed_for_ambiguous_or_unresolved_values(self):
        for current, requested, message in (
            (
                [{"type": "agentHooks"}, {"type": "agentHooks"}],
                [{"type": "agentHooks", "mode": "failOpen"}],
                "multiple",
            ),
            (
                [],
                [{
                    "type": "agentHooks",
                    "headers": [{"name": "Authorization", "value": "***"}],
                }],
                "could not be recovered",
            ),
            (
                [],
                [
                    {"type": "agentHooks"},
                    {"type": "agentHooks"},
                ],
                "duplicate",
            ),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(
                ValueError,
                message,
            ):
                policies.merge_policy_array(current, requested)

    def test_mcp_policy_full_replacement_allows_duplicate_types(self):
        requested = [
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
        self.assertEqual(
            [
                {
                    "type": "requestRateLimit",
                    "callsPerPeriod": 10,
                    "periodSeconds": 60,
                },
                {
                    "type": "requestRateLimit",
                    "callsPerPeriod": 20,
                    "periodSeconds": 3600,
                },
            ],
            policies.replace_policy_array(requested),
        )

    def test_mcp_policy_full_replacement_requires_nonempty_type(self):
        for invalid in ({}, {"id": "policy"}, {"type": ""}, "policy"):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(
                ValueError,
                "policy|type|object",
            ):
                policies.replace_policy_array([invalid])

    def test_mcp_policy_merge_rejects_ambiguous_current_headers(self):
        for names in (("X-Key", "X-Key"), ("X-Key", "x-key")):
            with self.subTest(names=names), self.assertRaisesRegex(
                ValueError,
                "header names are ambiguous",
            ):
                policies.merge_policy_array(
                    [{
                        "type": "agentHooks",
                        "headers": [
                            {"name": names[0], "value": "first"},
                            {"name": names[1], "value": "second"},
                        ],
                    }],
                    [{
                        "type": "agentHooks",
                        "headers": [{
                            "name": "X-Key",
                            "value": "***",
                        }],
                    }],
                )

    def test_mcp_policy_merge_replaces_incompatible_authentication(self):
        current = [{
            "type": "agentHooks",
            "authentication": {
                "managedIdentity": {"resource": "https://old"},
            },
        }]
        merged = policies.merge_policy_array(
            current,
            [{
                "type": "agentHooks",
                "authentication": {
                    "headers": [{"name": "X-Key", "value": "replacement"}],
                },
            }],
        )
        self.assertNotIn(
            "managedIdentity",
            merged[0]["authentication"],
        )
