# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import copy
import importlib.util
import sys
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import patch


def _load_module(name):
    path = (
        Path(__file__).resolve().parents[2]
        / f"{name}.py"
    )
    package_name = "_aigateway_pure_tests"
    if package_name not in sys.modules:
        package = ModuleType(package_name)
        package.__path__ = [str(path.parent)]
        sys.modules[package_name] = package
    spec = importlib.util.spec_from_file_location(f"{package_name}.{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helpers = _load_module("_helpers")
onboarding_module = _load_module("_onboarding")
redact_secrets = helpers.redact_secrets
AI_GATEWAY_API_VERSION = onboarding_module.AI_GATEWAY_API_VERSION
FOUNDRY_API_VERSION = onboarding_module.FOUNDRY_API_VERSION
FOUNDRY_TOKEN_RESOURCE = onboarding_module.FOUNDRY_TOKEN_RESOURCE
FOUNDRY_USER_ROLE_ID = onboarding_module.FOUNDRY_USER_ROLE_ID
ROLE_ASSIGNMENT_API_VERSION = (
    onboarding_module.ROLE_ASSIGNMENT_API_VERSION
)
SUPPORTED_MODEL_ENDPOINTS = onboarding_module.SUPPORTED_MODEL_ENDPOINTS
FoundryOnboarding = onboarding_module.FoundryOnboarding
OnboardingError = onboarding_module.OnboardingError
account_display_name = onboarding_module.account_display_name
deterministic_role_assignment_name = (
    onboarding_module.deterministic_role_assignment_name
)
foundry_model_body = onboarding_module.foundry_model_body
parse_foundry_resource_id = onboarding_module.parse_foundry_resource_id
parse_piped_foundry_accounts = (
    onboarding_module.parse_piped_foundry_accounts
)
_list_all = onboarding_module._list_all


FOUNDRY_ID = (
    "/subscriptions/foundry-sub/resourceGroups/rg-models/providers/"
    "Microsoft.CognitiveServices/accounts/contoso-ai"
)
DEPLOYMENT_ID = f"{FOUNDRY_ID}/deployments/gpt-latest"
GATEWAY_ID = (
    "/subscriptions/gateway-sub/resourceGroups/rg-gateway/providers/"
    "Microsoft.ApiManagement/service/gateway"
)


class FakeArm:
    def __init__(self):
        self.calls = []
        self.roles = []
        self.account_deployments = {
            FOUNDRY_ID: [
                {
                    "id": DEPLOYMENT_ID,
                    "name": "gpt-latest",
                    "sku": {"name": "GlobalStandard", "capacity": 20},
                    "properties": {
                        "model": {
                            "name": "gpt-5.6-sol",
                            "version": "2026-07-09",
                        },
                        "capabilities": {
                            "chatCompletion": "true",
                            "responses": "true",
                        },
                    },
                },
            ],
        }
        self.resources = {
            FOUNDRY_ID: {
                "id": FOUNDRY_ID,
                "name": "contoso-ai",
                "kind": "AIServices",
                "properties": {
                    "endpoint": "https://models.cognitiveservices.azure.com"
                },
            },
            DEPLOYMENT_ID: {
                "id": DEPLOYMENT_ID,
                "sku": {"name": "GlobalStandard", "capacity": 20},
                "properties": {
                    "model": {
                        "name": "gpt-5.6-sol",
                        "version": "2026-07-09",
                    },
                    "capabilities": {
                        "chatCompletion": "true",
                        "responses": "true",
                    },
                },
            },
            GATEWAY_ID: {
                "id": GATEWAY_ID,
                "sku": {"name": "AIGateway"},
                "identity": {"type": "None"},
                "properties": {
                    "gatewayUrl": "https://gateway.example.azure-api.net"
                },
            },
        }

    def request(
        self,
        method,
        resource_id,
        api_version,
        body,
        missing_ok,
    ):
        self.calls.append(
            (
                method,
                resource_id,
                api_version,
                copy.deepcopy(body),
                missing_ok,
            )
        )
        if method == "GET" and "roleAssignments?$filter=" in resource_id:
            return {"value": list(self.roles)}
        if method == "GET" and resource_id.rstrip("/").endswith(
            "/deployments"
        ):
            account_id = resource_id.rsplit("/deployments", 1)[0]
            return {
                "value": list(self.account_deployments.get(account_id, []))
            }
        if (
            method == "GET"
            and "/workspaces/" in resource_id
            and resource_id.rstrip("/").endswith("/models")
            and "/modelProviders/" not in resource_id
        ):
            workspace_prefix = (
                resource_id.rsplit("/models", 1)[0] + "/modelProviders/"
            )
            value = [
                resource
                for key, resource in self.resources.items()
                if key.startswith(workspace_prefix) and "/models/" in key
            ]
            return {"value": value}
        if method == "GET":
            return self.resources.get(resource_id)
        if method == "PATCH":
            current = self.resources[resource_id]
            current.update(body)
            current["identity"]["principalId"] = "gateway-principal"
            return current
        if method == "PUT":
            resource = {"id": resource_id, **body}
            if "/models/" in resource_id:
                resource.setdefault("name", resource_id.rsplit("/models/", 1)[-1])
                resource.setdefault(
                    "type",
                    "Microsoft.ApiManagement/aigateways/workspaces/modelProviders/models"
                    if "/aigateways/" in resource_id
                    else "Microsoft.ApiManagement/service/workspaces/modelProviders/models",
                )
            if "/roleAssignments/" in resource_id:
                self.roles.append(resource)
            else:
                self.resources[resource_id] = resource
            return resource
        if method == "DELETE":
            self.resources.pop(resource_id, None)
            return {}
        raise AssertionError(f"Unexpected request: {method} {resource_id}")


class OnboardingTests(unittest.TestCase):
    def test_selected_registration_preserves_existing_policies_unless_explicitly_replaced(self):
        for new_rp in (False, True):
            with self.subTest(new_rp=new_rp):
                arm = FakeArm()
                root = GATEWAY_ID.replace("/service/", "/aigateways/") if new_rp else GATEWAY_ID
                if new_rp:
                    gateway = arm.resources.pop(GATEWAY_ID)
                    gateway.update(id=root, type="Microsoft.ApiManagement/aigateways")
                    arm.resources[root] = gateway
                onboarding = FoundryOnboarding(arm.request, lambda _: None)
                onboarding.register(root, "default", FOUNDRY_ID, "gpt-latest")
                model_id = root + "/workspaces/default/modelProviders/contoso-ai/models/gpt-latest"
                policies = [
                    {"type": "tokenLimit", "count": 77, "period": "hour",
                     "counterKey": ["ipAddress"] if new_rp else "IPAddress", "scope": "resource"},
                    {"type": "contentSafety", "hateSeverity": "High"},
                    {"type": "custom", "configuration": {"keep": True}},
                ]
                arm.resources[model_id]["properties"]["policies"] = copy.deepcopy(policies)
                arm.calls.clear()
                onboarding.register(root, "default", FOUNDRY_ID, "gpt-latest")
                self.assertFalse(any(call[0] == "PUT" and call[1] == model_id for call in arm.calls))
                self.assertEqual(policies, arm.resources[model_id]["properties"]["policies"])
                # Omitted fields are ignored by idempotent create comparison.
                arm.resources[model_id]["properties"]["apiFormat"] = "Outdated"
                onboarding.register(root, "default", FOUNDRY_ID, "gpt-latest")
                self.assertEqual(
                    "Outdated",
                    arm.resources[model_id]["properties"]["apiFormat"],
                )
                self.assertEqual(policies, arm.resources[model_id]["properties"]["policies"])
                with self.assertRaisesRegex(
                    OnboardingError,
                    "properties.policies",
                ):
                    onboarding.register(
                        root,
                        "default",
                        FOUNDRY_ID,
                        "gpt-latest",
                        policies=[],
                    )
                self.assertEqual(
                    policies,
                    arm.resources[model_id]["properties"]["policies"],
                )

    def test_selected_registration_applies_and_compares_explicit_metadata(self):
        arm = FakeArm()
        onboarding = FoundryOnboarding(arm.request, lambda _: None)
        created = onboarding.register(
            GATEWAY_ID,
            "default",
            FOUNDRY_ID,
            "gpt-latest",
            display_name="Research model",
            description="Research traffic",
        )
        self.assertEqual(
            "Research model",
            created["properties"]["displayName"],
        )
        self.assertEqual(
            "Research traffic",
            created["properties"]["description"],
        )
        arm.calls.clear()
        repeated = onboarding.register(
            GATEWAY_ID,
            "default",
            FOUNDRY_ID,
            "gpt-latest",
            display_name="Research model",
            description="Research traffic",
        )
        self.assertEqual(created, repeated)
        self.assertFalse(any(call[0] in {"PATCH", "PUT"} for call in arm.calls))

    def test_selected_registration_rejects_changed_api_format(self):
        arm = FakeArm()
        root = GATEWAY_ID.replace("/service/", "/aigateways/")
        gateway = arm.resources.pop(GATEWAY_ID)
        gateway.update(
            id=root,
            type="Microsoft.ApiManagement/aigateways",
        )
        arm.resources[root] = gateway
        onboarding = FoundryOnboarding(arm.request, lambda _: None)
        onboarding.register(
            root,
            "default",
            FOUNDRY_ID,
            "gpt-latest",
        )
        arm.calls.clear()
        with self.assertRaisesRegex(
            OnboardingError,
            "properties.supportedEndpoints",
        ):
            onboarding.register(
                root,
                "default",
                FOUNDRY_ID,
                "gpt-latest",
                api_format="ResponsesApi",
            )
        self.assertFalse(any(call[0] != "GET" for call in arm.calls))

    def test_selected_registration_rejects_changed_explicit_endpoints(self):
        arm = FakeArm()
        root = GATEWAY_ID.replace("/service/", "/aigateways/")
        gateway = arm.resources.pop(GATEWAY_ID)
        gateway.update(
            id=root,
            type="Microsoft.ApiManagement/aigateways",
        )
        arm.resources[root] = gateway
        onboarding = FoundryOnboarding(arm.request, lambda _: None)
        onboarding.register(
            root,
            "default",
            FOUNDRY_ID,
            "gpt-latest",
            endpoints=[{
                "api": "v1/chat/completions",
                "path": "/openai/v1/chat/completions",
            }],
        )
        arm.calls.clear()

        with self.assertRaisesRegex(OnboardingError, "properties.endpoints"):
            onboarding.register(
                root,
                "default",
                FOUNDRY_ID,
                "gpt-latest",
                endpoints=[{
                    "api": "v1/responses",
                    "path": "/openai/v1/responses",
                }],
            )

        self.assertFalse(any(call[0] != "GET" for call in arm.calls))

    def test_identical_registration_validates_provider_and_restores_role(self):
        arm = FakeArm()
        onboarding = FoundryOnboarding(arm.request, lambda _: None)
        onboarding.register(
            GATEWAY_ID,
            "default",
            FOUNDRY_ID,
            "gpt-latest",
        )
        provider_id = (
            f"{GATEWAY_ID}/workspaces/default/modelProviders/contoso-ai"
        )
        arm.resources[provider_id]["properties"]["foundry"]["resourceIds"] = [
            "/subscriptions/other/resourceGroups/rg/providers/"
            "Microsoft.CognitiveServices/accounts/other"
        ]
        arm.calls.clear()
        with self.assertRaisesRegex(
            OnboardingError,
            "different Foundry setting",
        ):
            onboarding.register(
                GATEWAY_ID,
                "default",
                FOUNDRY_ID,
                "gpt-latest",
            )
        self.assertFalse(any(call[0] != "GET" for call in arm.calls))

        arm.resources[provider_id]["properties"]["foundry"]["resourceIds"] = [
            FOUNDRY_ID
        ]
        arm.roles.clear()
        arm.calls.clear()
        onboarding.register(
            GATEWAY_ID,
            "default",
            FOUNDRY_ID,
            "gpt-latest",
        )
        self.assertEqual(1, len(arm.roles))
        self.assertFalse(
            any(
                call[0] == "PUT" and "/models/" in call[1]
                for call in arm.calls
            )
        )

        arm.calls.clear()
        with self.assertRaisesRegex(
            OnboardingError,
            "properties.displayName",
        ):
            onboarding.register(
                GATEWAY_ID,
                "default",
                FOUNDRY_ID,
                "gpt-latest",
                display_name="Changed",
            )
        self.assertFalse(any(call[0] in {"PATCH", "PUT"} for call in arm.calls))

    def test_new_rp_register_and_import_preserve_api_versions_identity_and_policy_shape(self):
        new_id = GATEWAY_ID.replace("/service/", "/aigateways/")
        for importing in (False, True):
            with self.subTest(importing=importing):
                arm = FakeArm()
                gateway = arm.resources.pop(GATEWAY_ID)
                gateway.update({"id": new_id, "type": "Microsoft.ApiManagement/aigateways", "sku": {"name": "Consumption"}})
                gateway["properties"] = {"frontend": {"defaultHostname": "gateway.example.test"}}
                arm.resources[new_id] = gateway
                onboarding = FoundryOnboarding(arm.request, lambda _: None)
                explicit_policies = [{"type": "tokenLimit", "period": "minute", "count": 1000, "counterKey": "Identity"}]
                model_id = new_id + "/workspaces/default/modelProviders/contoso-ai/models/gpt-latest"
                if importing:
                    result = onboarding.import_account(new_id, "default", FOUNDRY_ID)
                    self.assertEqual(1, result["summary"]["created"])
                    self.assertNotIn("policies", arm.resources[model_id]["properties"])
                else:
                    result = onboarding.register(new_id, "default", FOUNDRY_ID, "gpt-latest", policies=explicit_policies)
                    self.assertEqual(model_id, result["id"])
                    self.assertEqual("gpt-latest", result["name"])
                    self.assertEqual("Microsoft.ApiManagement/aigateways/workspaces/modelProviders/models", result["type"])
                    policy = arm.resources[model_id]["properties"]["policies"][0]
                    self.assertEqual(["identity"], policy["counterKey"])
                    policy["scope"] = "resource"
                identity_patch = next(call[3] for call in arm.calls if call[0] == "PATCH")
                self.assertEqual("Microsoft.ApiManagement/aigateways", identity_patch["type"])
                for _, path, version, _, _ in arm.calls:
                    if path.startswith(new_id):
                        self.assertEqual("2026-11-01", version)
                    elif "roleAssignments" in path:
                        self.assertEqual(ROLE_ASSIGNMENT_API_VERSION, version)
                    else:
                        self.assertEqual(FOUNDRY_API_VERSION, version)
                arm.calls.clear()
                if importing:
                    self.assertEqual(1, onboarding.import_account(new_id, "default", FOUNDRY_ID)["summary"]["unchanged"])
                else:
                    onboarding.register(new_id, "default", FOUNDRY_ID, "gpt-latest", policies=explicit_policies)
                self.assertFalse(any(call[0] == "PUT" and call[1] == model_id for call in arm.calls))

    def test_new_policy_normalization_preserves_arrays_unknown_fields_and_input(self):
        original = [
            {"type": "tokenLimit", "counterKey": "Identity", "count": 10},
            {"type": "tokenLimit", "counterKey": "IPAddress"},
            {"type": "tokenLimit", "counterKey": ["custom", "identity"], "scope": "resource"},
            {"type": "contentSafety", "hateSeverity": "Low"},
        ]
        before = copy.deepcopy(original)
        normalized = onboarding_module.new_rp_policies(original)
        self.assertEqual(before, original)
        self.assertEqual(["identity"], normalized[0]["counterKey"])
        self.assertEqual(["ipAddress"], normalized[1]["counterKey"])
        self.assertEqual(original[2:], normalized[2:])

    def test_validates_foundry_resource_ids(self):
        parsed = parse_foundry_resource_id(FOUNDRY_ID + "/")

        self.assertEqual(parsed["subscription"], "foundry-sub")
        self.assertEqual(parsed["account"], "contoso-ai")
        with self.assertRaisesRegex(
            OnboardingError,
            "Microsoft.CognitiveServices/accounts",
        ):
            parse_foundry_resource_id(DEPLOYMENT_ID)

    def test_parse_piped_foundry_accounts_filters_and_dedupes(self):
        payload = [
            {"id": FOUNDRY_ID, "kind": "AIServices"},
            {"id": FOUNDRY_ID, "kind": "aiservices"},
            {
                "id": FOUNDRY_ID.replace("contoso-ai", "contoso-openai"),
                "kind": "OpenAI",
            },
            {"id": "irrelevant", "kind": "TextAnalytics"},
        ]

        resource_ids = parse_piped_foundry_accounts(payload)

        self.assertEqual(
            resource_ids,
            [FOUNDRY_ID, FOUNDRY_ID.replace("contoso-ai", "contoso-openai")],
        )

    def test_parse_piped_foundry_accounts_accepts_single_object(self):
        resource_ids = parse_piped_foundry_accounts(
            {"id": FOUNDRY_ID, "kind": "aiservices"}
        )

        self.assertEqual(resource_ids, [FOUNDRY_ID])

    def test_parse_piped_foundry_accounts_rejects_non_list(self):
        with self.assertRaisesRegex(OnboardingError, "JSON object or array"):
            parse_piped_foundry_accounts("not-a-list")

    def test_parse_piped_foundry_accounts_rejects_non_object_items(self):
        with self.assertRaisesRegex(OnboardingError, "must be a Cognitive"):
            parse_piped_foundry_accounts(["not-an-object"])

    def test_parse_piped_foundry_accounts_rejects_missing_id(self):
        with self.assertRaisesRegex(OnboardingError, "no valid resource ID"):
            parse_piped_foundry_accounts([{"kind": "aiservices"}])

    def test_parse_piped_foundry_accounts_rejects_empty_result(self):
        with self.assertRaisesRegex(OnboardingError, "no AIServices or"):
            parse_piped_foundry_accounts(
                [{"id": "irrelevant", "kind": "TextAnalytics"}]
            )

    def test_role_assignment_name_is_stable_and_input_specific(self):
        first = deterministic_role_assignment_name(
            FOUNDRY_ID,
            GATEWAY_ID,
            "principal",
        )

        self.assertEqual(
            first,
            deterministic_role_assignment_name(
                FOUNDRY_ID.upper(),
                GATEWAY_ID.upper(),
                "PRINCIPAL",
            ),
        )
        self.assertNotEqual(
            first,
            deterministic_role_assignment_name(
                FOUNDRY_ID,
                GATEWAY_ID,
                "another-principal",
            ),
        )

    def test_foundry_journey_composes_requests_and_is_idempotent(self):
        arm = FakeArm()
        onboarding = FoundryOnboarding(
            arm.request,
            sleep=lambda _: None,
        )

        result = onboarding.register(
            gateway_resource_id=GATEWAY_ID,
            workspace_name="default",
            foundry_resource_id=FOUNDRY_ID,
            deployment_name="gpt-latest",
        )
        write_count = len(
            [call for call in arm.calls if call[0] in {"PATCH", "PUT"}]
        )
        repeated = onboarding.register(
            gateway_resource_id=GATEWAY_ID,
            workspace_name="default",
            foundry_resource_id=FOUNDRY_ID,
            deployment_name="gpt-latest",
        )

        self.assertEqual(result, repeated)
        self.assertEqual(result["name"], "gpt-latest")
        self.assertEqual(
            result["id"],
            f"{GATEWAY_ID}/workspaces/default/modelProviders/contoso-ai/models/gpt-latest",
        )
        self.assertEqual(
            result["properties"]["supportedEndpoints"],
            SUPPORTED_MODEL_ENDPOINTS,
        )
        self.assertNotIn("policies", result["properties"])
        self.assertEqual(
            write_count,
            len(
                [
                    call
                    for call in arm.calls
                    if call[0] in {"PATCH", "PUT"}
                ]
            ),
        )

        identity_call = next(
            call for call in arm.calls if call[0] == "PATCH"
        )
        self.assertEqual(
            identity_call[2],
            onboarding_module.LEGACY_SERVICE_API_VERSION,
        )
        self.assertEqual(
            identity_call[3],
            {
                "identity": {
                    "type": "SystemAssigned",
                }
            },
        )
        role_call = next(
            call
            for call in arm.calls
            if call[0] == "PUT" and "/roleAssignments/" in call[1]
        )
        self.assertEqual(role_call[2], ROLE_ASSIGNMENT_API_VERSION)
        self.assertEqual(
            role_call[3]["properties"]["roleDefinitionId"],
            (
                "/subscriptions/foundry-sub/providers/"
                "Microsoft.Authorization/roleDefinitions/"
                f"{FOUNDRY_USER_ROLE_ID}"
            ),
        )
        provider_call = next(
            call
            for call in arm.calls
            if call[0] == "PUT" and "/modelProviders/" in call[1]
            and "/models/" not in call[1]
        )
        self.assertEqual(
            provider_call[1],
            f"{GATEWAY_ID}/workspaces/default/modelProviders/contoso-ai",
        )
        self.assertEqual(
            provider_call[3]["properties"]["displayName"],
            "contoso-ai",
        )
        self.assertEqual(
            provider_call[3]["properties"]["foundry"]["authentication"],
            {
                "kind": "ManagedIdentity",
                "managedIdentity": {
                    "resource": FOUNDRY_TOKEN_RESOURCE,
                },
            },
        )
        model_call = next(
            call
            for call in arm.calls
            if call[0] == "PUT"
            and "/modelProviders/" in call[1]
            and "/models/" in call[1]
        )
        properties = model_call[3]["properties"]
        self.assertEqual(
            properties["deployment"]["modelName"],
            "gpt-latest",
        )
        self.assertEqual(
            properties["deployment"]["resourceId"],
            DEPLOYMENT_ID,
        )
        self.assertNotIn("policies", properties)
        self.assertTrue(
            any(
                call[1] == FOUNDRY_ID
                and call[2] == FOUNDRY_API_VERSION
                for call in arm.calls
            )
        )

    def test_provider_collision_precedes_authorization_for_both_families_and_flows(self):
        for new_rp in (False, True):
            for importing in (False, True):
                with self.subTest(new_rp=new_rp, importing=importing):
                    arm = FakeArm()
                    root = GATEWAY_ID.replace("/service/", "/aigateways/") if new_rp else GATEWAY_ID
                    if new_rp:
                        arm.resources[root] = arm.resources.pop(GATEWAY_ID)
                        arm.resources[root]["type"] = "Microsoft.ApiManagement/aigateways"
                    provider_id = root + "/workspaces/default/modelProviders/contoso-ai"
                    before = {"properties": {"kind": "Foundry", "foundry": {"resourceIds": ["/different/account"]}}}
                    arm.resources[provider_id] = copy.deepcopy(before)
                    onboarding = FoundryOnboarding(arm.request, sleep=lambda _: None)
                    with self.assertRaisesRegex(
                        OnboardingError,
                        r"different Foundry setting 'properties\.foundry\.endpoint'",
                    ):
                        if importing:
                            onboarding.import_account(root, "default", FOUNDRY_ID)
                        else:
                            onboarding.register(root, "default", FOUNDRY_ID, "gpt-latest")
                    self.assertTrue(all(call[0] == "GET" for call in arm.calls))
                    self.assertEqual([], arm.roles)
                    self.assertEqual({"type": "None"}, arm.resources[root]["identity"])
                    self.assertEqual(before, arm.resources[provider_id])

    def test_existing_different_provider_is_not_overwritten(self):
        arm = FakeArm()
        provider_id = (
            f"{GATEWAY_ID}/workspaces/default/modelProviders/contoso-ai"
        )
        arm.resources[provider_id] = {
            "properties": {
                "kind": "Foundry",
                "foundry": {
                    "resourceIds": ["/subscriptions/other/account"],
                },
            }
        }

        with self.assertRaisesRegex(
            OnboardingError,
            r"different Foundry setting 'properties\.foundry\.endpoint'",
        ):
            FoundryOnboarding(
                arm.request,
                sleep=lambda _: None,
            ).register(
                gateway_resource_id=GATEWAY_ID,
                workspace_name="default",
                foundry_resource_id=FOUNDRY_ID,
                deployment_name="gpt-latest",
            )

        self.assertFalse(
            any(
                call[0] == "PUT" and call[1] == provider_id
                for call in arm.calls
            )
        )

    def test_existing_provider_display_name_difference_is_ignored(self):
        arm = FakeArm()
        onboarding = FoundryOnboarding(arm.request, sleep=lambda _: None)
        onboarding.register(GATEWAY_ID, "default", FOUNDRY_ID, "gpt-latest")
        provider_id = f"{GATEWAY_ID}/workspaces/default/modelProviders/contoso-ai"
        arm.resources[provider_id]["properties"]["displayName"] = "Portal label"
        arm.calls.clear()

        result = onboarding.register(
            GATEWAY_ID, "default", FOUNDRY_ID, "gpt-latest",
        )

        self.assertEqual(
            f"{provider_id}/models/gpt-latest",
            result["id"],
        )
        self.assertFalse(
            any(call[0] == "PUT" and call[1] == provider_id for call in arm.calls)
        )

    def test_register_provider_name_override_still_uses_account_display(
        self,
    ):
        arm = FakeArm()

        result = FoundryOnboarding(
            arm.request,
            sleep=lambda _: None,
        ).register(
            gateway_resource_id=GATEWAY_ID,
            workspace_name="default",
            foundry_resource_id=FOUNDRY_ID,
            deployment_name="gpt-latest",
            provider_name="custom-provider",
        )

        self.assertEqual(
            result["id"],
            f"{GATEWAY_ID}/workspaces/default/modelProviders/custom-provider/models/gpt-latest",
        )
        provider_call = next(
            call
            for call in arm.calls
            if call[0] == "PUT" and "/modelProviders/" in call[1]
            and "/models/" not in call[1]
        )
        self.assertEqual(
            provider_call[1],
            (
                f"{GATEWAY_ID}/workspaces/default/modelProviders/"
                "custom-provider"
            ),
        )
        self.assertEqual(
            provider_call[3]["properties"]["displayName"],
            "contoso-ai",
        )

    def test_account_display_name_prefers_account_name_over_id_segment(
        self,
    ):
        foundry = parse_foundry_resource_id(FOUNDRY_ID)

        self.assertEqual(
            account_display_name({"name": "Contoso-AI"}, foundry),
            "Contoso-AI",
        )
        self.assertEqual(account_display_name({}, foundry), "contoso-ai")

    def test_list_all_follows_next_link_pagination(self):
        pages = {
            "/first": {
                "value": [{"name": "a"}],
                "nextLink": "https://management.azure.com/first?api-version=2025-09-01-preview&$skiptoken=two",
            },
            "https://management.azure.com/first?api-version=2025-09-01-preview&$skiptoken=two": {
                "value": [{"name": "b"}],
            },
        }
        calls = []

        def fake_request(method, resource_id, api_version, body, missing_ok):
            calls.append(resource_id)
            return pages[resource_id]

        items = _list_all(fake_request, "/first", "2025-09-01-preview")

        self.assertEqual([item["name"] for item in items], ["a", "b"])
        self.assertEqual(
            calls,
            ["/first", "https://management.azure.com/first?api-version=2025-09-01-preview&$skiptoken=two"],
        )

    def test_inventory_rejects_malformed_envelopes_before_onboarding_writes(self):
        for collection in ("deployments", "models"):
            for page in (None, {}, [], {"value": None}, {"value": {}}, {"value": [None]}, {"value": ["model"]}):
                with self.subTest(collection=collection, page=page):
                    arm = FakeArm()
                    request = arm.request
                    def malformed(method, path, *args):
                        if method == "GET" and path.endswith("/" + collection):
                            return page
                        return request(method, path, *args)
                    with self.assertRaisesRegex(OnboardingError, r"value\[\]"):
                        FoundryOnboarding(malformed, sleep=lambda _: None).import_account(
                            GATEWAY_ID, "default", FOUNDRY_ID,
                        )
                    self.assertFalse(any(call[0] != "GET" for call in arm.calls))

    def test_inventory_rejects_untrusted_continuations_before_following_or_writing(self):
        collection = FOUNDRY_ID + "/deployments"
        for continuation in (
            "", 42, False, [], "https://untrusted.example" + collection,
            "http://management.azure.com" + collection, "//untrusted.example" + collection,
            "https://management.azure.com@untrusted.example" + collection,
            "https://management.azure.com:443" + collection,
            "https://[malformed", collection + "/other", collection + "?api-version=wrong",
            collection + "?api-version=", collection + "?api-version=a&api-version=b",
            collection + "#fragment", collection + "\n", collection + "\\other",
        ):
            with self.subTest(continuation=continuation):
                calls = []
                def untrusted(method, path, *args):
                    calls.append(path)
                    return {"value": [], "nextLink": continuation}
                with self.assertRaises(OnboardingError):
                    _list_all(untrusted, collection, FOUNDRY_API_VERSION)
                self.assertEqual([collection], calls)

    def test_inventory_rejects_cyclic_and_equivalent_continuations(self):
        collection = FOUNDRY_ID + "/deployments"
        for continuation in (
            collection, "https://management.azure.com" + collection,
            "https://MANAGEMENT.AZURE.COM" + collection + "?api-version=" + FOUNDRY_API_VERSION,
        ):
            with self.subTest(continuation=continuation):
                calls = []
                def cyclic(method, path, *args):
                    calls.append(path)
                    return {"value": [], "nextLink": continuation}
                with self.assertRaisesRegex(OnboardingError, "repeated"):
                    _list_all(cyclic, collection, FOUNDRY_API_VERSION)
                self.assertEqual([collection], calls)

    def test_inventory_rejects_cycle_after_several_pages(self):
        calls = []
        def cyclic(method, path, *args):
            calls.append(path)
            return {"value": [], "nextLink": "/models?skip=two" if len(calls) == 1 else "/models?skip=one"}
        with self.assertRaisesRegex(OnboardingError, "repeated"):
            _list_all(cyclic, "/models?skip=one", FOUNDRY_API_VERSION)
        self.assertEqual(["/models?skip=one", "/models?skip=two"], calls)

    def test_inventory_uses_selected_cloud_origin_and_accepts_real_empty_pages(self):
        continuation = "https://management.usgovcloudapi.net/models?skip=two"
        calls = []
        def government(method, path, *args):
            calls.append(path)
            return {"value": [], "nextLink": continuation} if len(calls) == 1 else {"value": []}
        self.assertEqual([], _list_all(
            government, "/models", FOUNDRY_API_VERSION, "https://management.usgovcloudapi.net/",
        ))
        self.assertEqual(["/models", continuation], calls)

    def test_bad_inventory_continuations_leave_no_identity_roles_or_provider(self):
        for collection in ("deployments", "models"):
            for continuation in ("https://untrusted.example/inventory", "cycle"):
                with self.subTest(collection=collection, continuation=continuation):
                    arm = FakeArm()
                    request = arm.request
                    def bad_page(method, path, *args):
                        if method == "GET" and path.endswith("/" + collection):
                            return {"value": [], "nextLink": path if continuation == "cycle" else continuation}
                        return request(method, path, *args)
                    with self.assertRaises(OnboardingError):
                        FoundryOnboarding(bad_page, sleep=lambda _: None).import_account(
                            GATEWAY_ID, "default", FOUNDRY_ID,
                        )
                    self.assertFalse(any(call[0] != "GET" for call in arm.calls))
                    self.assertEqual([], arm.roles)
                    self.assertEqual({"type": "None"}, arm.resources[GATEWAY_ID]["identity"])

    def test_later_malformed_page_cannot_be_mistaken_for_partial_complete_inventory(self):
        calls = []
        def malformed(method, path, *args):
            calls.append(path)
            return {"value": [{"name": "valid"}], "nextLink": "/models?skip=two"} if len(calls) == 1 else {}
        with self.assertRaisesRegex(OnboardingError, r"value\[\]"):
            _list_all(malformed, "/models", FOUNDRY_API_VERSION)
        self.assertEqual(["/models", "/models?skip=two"], calls)

    def test_unsafe_selected_deployment_names_fail_before_any_network_calls(self):
        for name in ("", ".", "..", "a/b", "a\\b", "a?b", "a#b", "a\nb", "a\x00b", "a\x7fb", 42):
            with self.subTest(name=name):
                arm = FakeArm()
                with self.assertRaises(OnboardingError):
                    FoundryOnboarding(arm.request, sleep=lambda _: None).register(
                        GATEWAY_ID, "default", FOUNDRY_ID, name,
                    )
                self.assertEqual([], arm.calls)

    def test_unsafe_inventory_deployment_names_fail_before_mutation(self):
        for deployment in (
            {"name": ""}, {"name": "."}, {"name": ".."}, {"name": "a/b"}, {"name": "a\\b"},
            {"name": "a?b"}, {"name": "a#b"}, {"name": "a\nb"}, {"name": "a\x7fb"},
            {"name": 42}, {}, {"id": FOUNDRY_ID + "/deployments/"},
        ):
            with self.subTest(deployment=deployment):
                arm = FakeArm()
                arm.account_deployments[FOUNDRY_ID] = [deployment]
                with self.assertRaisesRegex(OnboardingError, "single ARM"):
                    FoundryOnboarding(arm.request, sleep=lambda _: None).import_account(
                        GATEWAY_ID, "default", FOUNDRY_ID,
                    )
                self.assertFalse(any(call[0] != "GET" for call in arm.calls))

    def test_bulk_inventory_reads_precede_identity_rbac_and_provider_mutations(self):
        arm = FakeArm()
        FoundryOnboarding(arm.request, sleep=lambda _: None).import_account(
            GATEWAY_ID, "default", FOUNDRY_ID,
        )
        first_write = next(index for index, call in enumerate(arm.calls) if call[0] != "GET")
        for path in (FOUNDRY_ID + "/deployments", GATEWAY_ID + "/workspaces/default/models"):
            self.assertLess(next(index for index, call in enumerate(arm.calls) if call[1] == path), first_write)

    def test_create_provider_creates_only_provider_with_rbac_and_identity(
        self,
    ):
        arm = FakeArm()
        onboarding = FoundryOnboarding(arm.request, sleep=lambda _: None)

        result = onboarding.create_provider(
            gateway_resource_id=GATEWAY_ID,
            workspace_name="default",
            foundry_resource_id=FOUNDRY_ID,
            display_name="Contoso AI",
            description="Contoso Foundry account",
        )

        self.assertEqual(result["name"], "contoso-ai")
        self.assertEqual(
            result["properties"]["displayName"], "Contoso AI"
        )
        self.assertEqual(
            result["properties"]["description"], "Contoso Foundry account"
        )
        self.assertEqual(
            result["properties"]["kind"], "Foundry"
        )
        self.assertFalse(
            any(
                call[0] == "PUT" and "/models/" in call[1]
                for call in arm.calls
            )
        )

        write_count = len(
            [call for call in arm.calls if call[0] in {"PATCH", "PUT"}]
        )
        repeated = onboarding.create_provider(
            gateway_resource_id=GATEWAY_ID,
            workspace_name="default",
            foundry_resource_id=FOUNDRY_ID,
            display_name="Contoso AI",
            description="Contoso Foundry account",
        )
        self.assertEqual(result, repeated)
        self.assertEqual(
            write_count,
            len(
                [
                    call
                    for call in arm.calls
                    if call[0] in {"PATCH", "PUT"}
                ]
            ),
        )

        other_foundry_id = (
            "/subscriptions/foundry-sub/resourceGroups/foundry-rg/"
            "providers/Microsoft.CognitiveServices/accounts/other-ai"
        )
        arm.resources[other_foundry_id] = {
            "id": other_foundry_id,
            "name": "other-ai",
            "kind": "AIServices",
            "properties": {
                "endpoint": "https://other.cognitiveservices.azure.com"
            },
        }
        with self.assertRaisesRegex(
            OnboardingError, "already has a different Foundry setting"
        ):
            onboarding.create_provider(
                gateway_resource_id=GATEWAY_ID,
                workspace_name="default",
                foundry_resource_id=other_foundry_id,
                provider_name="contoso-ai",
            )

    def test_import_account_creates_provider_and_all_deployments(self):
        arm = FakeArm()
        arm.account_deployments[FOUNDRY_ID].append(
            {
                "id": f"{FOUNDRY_ID}/deployments/gpt-mini",
                "name": "gpt-mini",
                "sku": {"name": "GlobalStandard", "capacity": 5},
                "properties": {
                    "model": {"name": "gpt-mini", "version": "1"},
                    "capabilities": {
                        "chatCompletion": "true",
                        "responses": "true",
                    },
                },
            }
        )
        onboarding = FoundryOnboarding(arm.request, sleep=lambda _: None)

        result = onboarding.import_account(
            gateway_resource_id=GATEWAY_ID,
            workspace_name="default",
            foundry_resource_id=FOUNDRY_ID,
        )

        self.assertEqual(result["providerName"], "contoso-ai")
        self.assertEqual(
            result["summary"],
            {"created": 2, "unchanged": 0, "failed": 0, "total": 2},
        )
        created_names = {
            item["name"]
            for item in result["models"]
            if item["status"] == "created"
        }
        self.assertEqual(created_names, {"gpt-latest", "gpt-mini"})
        provider_call = next(
            call
            for call in arm.calls
            if call[0] == "PUT" and "/modelProviders/" in call[1]
            and "/models/" not in call[1]
        )
        self.assertEqual(
            provider_call[1],
            f"{GATEWAY_ID}/workspaces/default/modelProviders/contoso-ai",
        )
        model_calls = [
            call
            for call in arm.calls
            if call[0] == "PUT" and "/models/" in call[1]
        ]
        self.assertEqual(len(model_calls), 2)

        write_count = len(
            [call for call in arm.calls if call[0] in {"PATCH", "PUT"}]
        )
        repeated = onboarding.import_account(
            gateway_resource_id=GATEWAY_ID,
            workspace_name="default",
            foundry_resource_id=FOUNDRY_ID,
        )

        self.assertEqual(
            repeated["summary"],
            {"created": 0, "unchanged": 2, "failed": 0, "total": 2},
        )
        self.assertEqual(
            write_count,
            len(
                [
                    call
                    for call in arm.calls
                    if call[0] in {"PATCH", "PUT"}
                ]
            ),
        )

    def test_import_account_allows_same_model_name_under_another_provider(
        self,
    ):
        arm = FakeArm()
        arm.account_deployments[FOUNDRY_ID].append(
            {
                "id": f"{FOUNDRY_ID}/deployments/gpt-mini",
                "name": "gpt-mini",
                "sku": {"name": "GlobalStandard", "capacity": 5},
                "properties": {
                    "model": {"name": "gpt-mini", "version": "1"},
                    "capabilities": {
                        "chatCompletion": "true",
                        "responses": "true",
                    },
                },
            }
        )
        conflicting_id = (
            f"{GATEWAY_ID}/workspaces/default/modelProviders/"
            "other-provider/models/gpt-mini"
        )
        arm.resources[conflicting_id] = {
            "id": conflicting_id,
            "name": "gpt-mini",
            "properties": {
                "deployment": {
                    "resourceId": "/subscriptions/other/deployments/x",
                    "modelName": "gpt-mini",
                }
            },
        }
        onboarding = FoundryOnboarding(arm.request, sleep=lambda _: None)

        result = onboarding.import_account(
            gateway_resource_id=GATEWAY_ID,
            workspace_name="default",
            foundry_resource_id=FOUNDRY_ID,
        )

        self.assertEqual(
            result["summary"],
            {"created": 2, "unchanged": 0, "failed": 0, "total": 2},
        )
        self.assertTrue(
            any(
                call[0] == "PUT"
                and call[1]
                == (
                    f"{GATEWAY_ID}/workspaces/default/modelProviders/"
                    "contoso-ai/models/gpt-mini"
                )
                for call in arm.calls
            )
        )

    def test_import_account_preflights_conflicts_in_target_provider(self):
        arm = FakeArm()
        model_id = (
            f"{GATEWAY_ID}/workspaces/default/modelProviders/contoso-ai/"
            "models/gpt-latest"
        )
        arm.resources[model_id] = {
            "id": model_id,
            "name": "gpt-latest",
            "properties": {
                "deployment": {"resourceId": "/subscriptions/other/deployments/x"}
            },
        }
        with self.assertRaisesRegex(
            OnboardingError,
            "already registered under provider 'contoso-ai'",
        ):
            FoundryOnboarding(arm.request, sleep=lambda _: None).import_account(
                GATEWAY_ID, "default", FOUNDRY_ID,
            )
        self.assertFalse(any(call[0] != "GET" for call in arm.calls))

    def test_import_account_provider_name_override(self):
        arm = FakeArm()
        onboarding = FoundryOnboarding(arm.request, sleep=lambda _: None)

        result = onboarding.import_account(
            gateway_resource_id=GATEWAY_ID,
            workspace_name="default",
            foundry_resource_id=FOUNDRY_ID,
            provider_name="custom-provider",
        )

        self.assertEqual(result["providerName"], "custom-provider")
        provider_call = next(
            call
            for call in arm.calls
            if call[0] == "PUT" and "/modelProviders/" in call[1]
            and "/models/" not in call[1]
        )
        self.assertEqual(
            provider_call[1],
            (
                f"{GATEWAY_ID}/workspaces/default/modelProviders/"
                "custom-provider"
            ),
        )

    def test_import_account_all_conflicts_fail_without_model_writes(self):
        arm = FakeArm()
        model_id = f"{GATEWAY_ID}/workspaces/default/modelProviders/contoso-ai/models/gpt-latest"
        arm.resources[model_id] = {
            "id": model_id, "properties": {"deployment": {"resourceId": "/another/deployment"}},
        }
        onboarding = FoundryOnboarding(arm.request, sleep=lambda _: None)
        with self.assertRaisesRegex(OnboardingError, r"already registered under provider 'contoso-ai'"):
            onboarding.import_account(GATEWAY_ID, "default", FOUNDRY_ID)
        self.assertFalse(any(method == "PUT" and "/models/" in path for method, path, *_ in arm.calls))

    def test_import_account_all_write_failures_raise_without_echoing_server_payloads(self):
        arm = FakeArm()
        request = arm.request

        def fail_models(method, path, *args):
            if method == "PUT" and "/models/" in path:
                raise RuntimeError("sensitive-server-payload")
            return request(method, path, *args)

        onboarding = FoundryOnboarding(fail_models, sleep=lambda _: None)
        with self.assertRaisesRegex(OnboardingError, r"failed for all attempted models \(1\): gpt-latest") as error:
            onboarding.import_account(GATEWAY_ID, "default", FOUNDRY_ID)
        self.assertNotIn("sensitive-server-payload", str(error.exception))
        provider_id = f"{GATEWAY_ID}/workspaces/default/modelProviders/contoso-ai"
        self.assertNotIn(provider_id, arm.resources)
        self.assertTrue(
            any(call[0] == "DELETE" and call[1] == provider_id for call in arm.calls)
        )

    def test_import_account_retains_provider_when_failed_model_write_committed(self):
        arm = FakeArm()
        request = arm.request

        def fail_after_commit(method, path, *args):
            if method == "PUT" and "/models/" in path:
                request(method, path, *args)
                raise RuntimeError("response lost after commit")
            return request(method, path, *args)

        with self.assertRaisesRegex(OnboardingError, "provider was retained"):
            FoundryOnboarding(fail_after_commit, sleep=lambda _: None).import_account(
                GATEWAY_ID, "default", FOUNDRY_ID,
            )

        provider_id = f"{GATEWAY_ID}/workspaces/default/modelProviders/contoso-ai"
        model_id = f"{provider_id}/models/gpt-latest"
        self.assertIn(provider_id, arm.resources)
        self.assertIn(model_id, arm.resources)
        self.assertFalse(
            any(call[0] == "DELETE" and call[1] == provider_id for call in arm.calls)
        )

    def test_import_account_preserves_partial_success_with_created_or_unchanged_models(self):
        for unchanged in (False, True):
            with self.subTest(unchanged=unchanged):
                arm = FakeArm()
                onboarding = FoundryOnboarding(arm.request, sleep=lambda _: None)
                if unchanged:
                    onboarding.import_account(GATEWAY_ID, "default", FOUNDRY_ID)
                arm.account_deployments[FOUNDRY_ID].append({
                    "id": FOUNDRY_ID + "/deployments/failing",
                    "name": "failing",
                    "properties": {
                        "capabilities": {
                            "chatCompletion": "true",
                            "responses": "true",
                        }
                    },
                })
                request = arm.request
                def fail_one(method, path, *args):
                    if method == "PUT" and path.endswith("/models/failing"):
                        raise RuntimeError("model registration rejected")
                    return request(method, path, *args)
                with patch.object(arm, "request", side_effect=fail_one):
                    result = FoundryOnboarding(arm.request, sleep=lambda _: None).import_account(
                        GATEWAY_ID, "default", FOUNDRY_ID,
                    )
                self.assertEqual({
                    "created": 0 if unchanged else 1, "unchanged": 1 if unchanged else 0,
                    "failed": 1, "total": 2,
                }, result["summary"])

    def test_import_account_with_no_deployments_fails_before_provider_creation(self):
        arm = FakeArm()
        arm.account_deployments[FOUNDRY_ID] = []
        with self.assertRaisesRegex(OnboardingError, "no deployments to import"):
            FoundryOnboarding(arm.request, sleep=lambda _: None).import_account(
                GATEWAY_ID, "default", FOUNDRY_ID,
            )
        self.assertFalse(
            any(
                call[0] == "PUT" and "/modelProviders/" in call[1]
                for call in arm.calls
            )
        )

    def test_foundry_model_accepts_first_class_policy_override(self):
        policies = [
            {
                "type": "tokenLimit",
                "period": "minute",
                "count": 5000,
                "counterKey": "Identity",
            }
        ]

        body = foundry_model_body(
            DEPLOYMENT_ID,
            "gpt-latest",
            FakeArm().resources[DEPLOYMENT_ID],
            policies=policies,
        )

        self.assertEqual(body["properties"]["policies"], policies)

    def test_foundry_model_derives_api_format_and_endpoints_from_deployment_and_overrides(self):
        anthropic_body = foundry_model_body(
            deployment_resource_id="/subscriptions/sub/resourceGroups/rg/providers/Microsoft.CognitiveServices/accounts/contoso-ai/deployments/claude-sonnet",
            deployment_name="claude-sonnet",
            deployment={
                "properties": {
                    "model": {"format": "Anthropic", "name": "claude-3-7-sonnet", "version": "1"},
                },
                "sku": {"name": "GlobalStandard", "capacity": 10},
            },
        )
        self.assertEqual(anthropic_body["properties"]["apiFormat"], "AnthropicMessages")
        self.assertEqual(
            anthropic_body["properties"]["supportedEndpoints"],
            ["/anthropic/v1/messages"],
        )
        self.assertNotIn("policies", anthropic_body["properties"])

        embeddings_body = foundry_model_body(
            deployment_resource_id="/subscriptions/sub/resourceGroups/rg/providers/Microsoft.CognitiveServices/accounts/contoso-ai/deployments/embed-large",
            deployment_name="embed-large",
            deployment={
                "properties": {
                    "model": {"format": "OpenAI", "name": "text-embedding-3-large", "version": "1"},
                    "capabilities": {"embeddings": "true"},
                },
            },
        )
        self.assertEqual(embeddings_body["properties"]["apiFormat"], "OpenAIChatCompletions")
        self.assertEqual(
            embeddings_body["properties"]["supportedEndpoints"],
            ["/openai/v1/embeddings"],
        )

        explicit_endpoints = foundry_model_body(
            deployment_resource_id="/subscriptions/sub/resourceGroups/rg/providers/Microsoft.CognitiveServices/accounts/contoso-ai/deployments/embed-large",
            deployment_name="embed-large",
            deployment={
                "properties": {
                    "model": {"format": "OpenAI", "name": "text-embedding-3-large"},
                    "capabilities": {"embeddings": "true"},
                },
            },
            new_rp=True,
            endpoints=[{"api": "v1/embeddings", "path": "/openai/v1/embeddings"}],
        )
        self.assertEqual(
            [{"api": "v1/embeddings", "path": "/openai/v1/embeddings"}],
            explicit_endpoints["properties"]["endpoints"],
        )
        self.assertNotIn("supportedEndpoints", explicit_endpoints["properties"])

        override_body = foundry_model_body(
            deployment_resource_id="/subscriptions/sub/resourceGroups/rg/providers/Microsoft.CognitiveServices/accounts/contoso-ai/deployments/custom-deployment",
            deployment_name="custom-deployment",
            deployment={
                "properties": {
                    "model": {"format": "OpenAI", "name": "custom-model", "version": "1"},
                },
            },
            api_format="AnthropicMessages",
            supported_endpoints=["/anthropic/v1/messages"],
        )
        self.assertEqual(override_body["properties"]["apiFormat"], "AnthropicMessages")
        self.assertEqual(
            override_body["properties"]["supportedEndpoints"],
            ["/anthropic/v1/messages"],
        )


if __name__ == "__main__":
    unittest.main()
