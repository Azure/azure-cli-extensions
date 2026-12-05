# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import copy
import json
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from azure.cli.core.azclierror import CLIError
from azure.cli.core.util import user_confirmation
from knack.prompting import NoTTYException

from azext_aigateway._onboarding import FOUNDRY_API_VERSION, OnboardingError
from azext_aigateway._sync import sync_provider
from azext_aigateway.tests.latest import test_new_rp_cli as cli_tests


ROOT = cli_tests.ROOT_ID
ACCOUNT = (
    "/subscriptions/foundry/resourceGroups/models/providers/Microsoft.CognitiveServices/accounts/foundry"
)


class SyncArm:
    def __init__(self, new=True):
        self.root = ROOT if new else ROOT.replace("/aigateways/", "/service/")
        self.provider = self.root + "/workspaces/default/modelProviders/provider"
        self.models = self.provider + "/models"
        self.workspace_models = self.root + "/workspaces/default/models"
        self.aliases = self.root + "/workspaces/default/aliases"
        self.calls = []
        self.resources = {
            self.provider: {"id": self.provider, "properties": {
                "kind": "Foundry", "foundry": {"resourceIds": [ACCOUNT]},
            }},
        }
        self.deployments = [self.deployment("current"), self.deployment("new")]
        self.add_model("current")
        self.add_model("stale")
        self.overrides = {}

    @staticmethod
    def deployment(name, capabilities=None):
        return {
            "id": ACCOUNT + "/deployments/" + name,
            "name": name,
            "properties": {
                "model": {"name": "gpt", "version": "1"},
                "capabilities": (
                    {"chatCompletion": "true", "responses": "true"}
                    if capabilities is None
                    else capabilities
                ),
            },
        }

    def add_model(self, name, deployment=None):
        model_id = self.models + "/" + name
        self.resources[model_id] = {"id": model_id, "name": name, "properties": {
            "deployment": {"resourceId": ACCOUNT + "/deployments/" + (deployment or name)},
            "policies": [{"type": "contentSafety", "hateSeverity": "High"}],
        }}
        return model_id

    def request(self, method, path, version, body, missing_ok):
        self.calls.append((method, path, version, copy.deepcopy(body), missing_ok))
        if method == "GET":
            if path in self.overrides:
                return copy.deepcopy(self.overrides[path])
            if path == ACCOUNT + "/deployments":
                return {"value": copy.deepcopy(self.deployments)}
            if path in (self.models, self.workspace_models):
                return {"value": [
                    copy.deepcopy(model) for resource_id, model in self.resources.items()
                    if "/models/" in resource_id
                ]}
            if path == self.aliases:
                return {"value": [
                    copy.deepcopy(alias) for resource_id, alias in self.resources.items()
                    if resource_id.startswith(self.aliases + "/")
                ]}
            return copy.deepcopy(self.resources.get(path))
        if method == "PUT":
            self.resources[path] = {"id": path, "name": path.rsplit("/", 1)[-1], **copy.deepcopy(body)}
            return self.resources[path]
        if method == "DELETE":
            del self.resources[path]
            return None
        raise AssertionError(method)

    @property
    def writes(self):
        return [call for call in self.calls if call[0] != "GET"]


class ProviderSyncTests(unittest.TestCase):
    def run_sync(self, arm, dry=True, aliases=False, yes=False, confirm=None):
        return sync_provider(arm.request, arm.root, "provider", aliases, dry, yes, confirm or Mock())

    def test_dry_run_plans_creates_deletes_and_aliases_without_writes_or_confirmation(self):
        arm, confirm = SyncArm(), Mock()
        result = self.run_sync(arm, aliases=True, confirm=confirm)
        self.assertTrue(result["dryRun"])
        self.assertEqual({"current": "unchanged", "stale": "delete", "new": "create"},
                         {item["name"]: item["action"] for item in result["models"]})
        self.assertEqual(["current", "new"], [item["name"] for item in result["aliases"]])
        self.assertEqual([], arm.writes)
        confirm.assert_not_called()
        for _, path, version, _, _ in arm.calls:
            self.assertEqual(FOUNDRY_API_VERSION if path.startswith(ACCOUNT) else "2026-11-01", version)

    def test_both_families_apply_confirmed_sync_and_preserve_matching_models_policies(self):
        for new in (False, True):
            with self.subTest(new=new):
                arm, confirm = SyncArm(new), Mock()
                before = copy.deepcopy(arm.resources[arm.models + "/current"])
                result = self.run_sync(arm, dry=False, yes=True, confirm=confirm)
                self.assertFalse(result["dryRun"])
                confirm.assert_called_once()
                self.assertTrue(confirm.call_args.kwargs["yes"])
                self.assertEqual(["PUT", "DELETE"], [call[0] for call in arm.writes])
                self.assertEqual(before, arm.resources[arm.models + "/current"])
                self.assertNotIn(arm.models + "/stale", arm.resources)
                self.assertNotIn("policies", arm.resources[arm.models + "/new"]["properties"])
                # The next plan converges without additional mutations.
                arm.calls.clear()
                self.run_sync(arm, dry=False, yes=True)
                self.assertEqual([], arm.writes)

    def test_existing_alias_target_is_not_duplicated(self):
        arm = SyncArm()
        arm.resources[arm.aliases + "/custom-routing"] = {
            "id": arm.aliases + "/custom-routing", "properties": {
                "aliasName": "custom-routing",
                "backendModels": [{"resourceId": (arm.models + "/current").upper()}],
            },
        }
        result = self.run_sync(arm, aliases=True)
        self.assertEqual(["new"], [item["name"] for item in result["aliases"]])
        result = self.run_sync(arm, dry=False, aliases=True, yes=True)
        self.assertEqual(["new"], [item["name"] for item in result["aliases"]])
        self.assertEqual([{"resourceId": arm.models + "/new", "priority": 0, "weight": 100}],
                         arm.resources[arm.aliases + "/new"]["properties"]["backendModels"])

    def test_renamed_registration_is_preserved_and_gets_its_own_alias(self):
        arm = SyncArm()
        del arm.resources[arm.models + "/current"]
        arm.add_model("intentional-name", deployment="current")
        result = self.run_sync(arm, aliases=True)
        self.assertEqual("unchanged", next(item["action"] for item in result["models"]
                                          if item["name"] == "intentional-name"))
        self.assertEqual(["intentional-name", "new"], [item["name"] for item in result["aliases"]])

    def test_declined_and_noninteractive_confirmation_make_no_writes(self):
        for decision in (False, NoTTYException()):
            arm = SyncArm()
            kwargs = {"side_effect": decision} if isinstance(decision, Exception) else {"return_value": decision}
            with self.subTest(decision=decision), patch("knack.prompting.prompt_y_n", **kwargs):
                with self.assertRaises(CLIError):
                    self.run_sync(arm, dry=False, confirm=user_confirmation)
            self.assertEqual([], arm.writes)

    def test_yes_bypasses_noninteractive_prompt(self):
        arm = SyncArm()
        with patch("knack.prompting.prompt_y_n", side_effect=NoTTYException()) as prompt:
            self.run_sync(arm, dry=False, yes=True, confirm=user_confirmation)
        prompt.assert_not_called()
        self.assertEqual(2, len(arm.writes))

    def test_changed_confirmation_snapshot_aborts_before_writes(self):
        arm = SyncArm()
        confirm = Mock(side_effect=lambda *args, **kwargs: arm.deployments.append(arm.deployment("later")))
        with self.assertRaisesRegex(OnboardingError, "changed during confirmation"):
            self.run_sync(arm, dry=False, confirm=confirm)
        self.assertEqual([], arm.writes)

    def test_malformed_incomplete_or_cyclic_inventory_never_causes_deletion(self):
        for payload in ({}, {"value": None}, {"value": [None]}, {"value": [], "nextLink": 3},
                        {"value": [], "nextLink": ACCOUNT + "/deployments"},
                        {"value": [], "nextLink": ACCOUNT + "/deployments/other"}):
            arm = SyncArm()
            arm.overrides[ACCOUNT + "/deployments"] = payload
            with self.subTest(payload=payload), self.assertRaises(OnboardingError):
                self.run_sync(arm, dry=False, yes=True)
            self.assertEqual([], arm.writes)

    def test_all_deployment_pages_are_read_before_any_deletion(self):
        arm = SyncArm()
        next_page = ACCOUNT + "/deployments?skip=2"
        arm.overrides[ACCOUNT + "/deployments"] = {"value": arm.deployments, "nextLink": next_page}
        arm.overrides[next_page] = {"value": [arm.deployment("stale")]}
        result = self.run_sync(arm)
        self.assertFalse(any(item["action"] == "delete" for item in result["models"]))
        self.assertEqual([], arm.writes)

    def test_equivalent_absolute_relative_and_reordered_continuations_are_cycles(self):
        for absolute in (False, True):
            with self.subTest(absolute=absolute):
                arm = SyncArm()
                collection = ACCOUNT + "/deployments"
                first = collection + "?skip=two&filter=a&filter=b"
                repeat = collection + "?filter=b&api-version=" + FOUNDRY_API_VERSION + "&filter=a&skip=two"
                if absolute:
                    repeat = "https://management.azure.com" + repeat
                arm.overrides[collection] = {"value": arm.deployments, "nextLink": first}
                arm.overrides[first] = {"value": [], "nextLink": repeat}
                with self.assertRaisesRegex(OnboardingError, "repeated continuation"):
                    self.run_sync(arm, dry=False, yes=True)
                self.assertNotIn(repeat, [call[1] for call in arm.calls])
                self.assertEqual([], arm.writes)

    def test_initial_relative_collection_repeated_as_absolute_is_rejected(self):
        arm = SyncArm()
        collection = ACCOUNT + "/deployments"
        repeat = "https://management.azure.com" + collection + "?api-version=" + FOUNDRY_API_VERSION
        arm.overrides[collection] = {"value": [], "nextLink": repeat}
        with self.assertRaisesRegex(OnboardingError, "repeated continuation"):
            self.run_sync(arm)
        self.assertNotIn(repeat, [call[1] for call in arm.calls])
        self.assertEqual([], arm.writes)

    def test_custom_ambiguous_account_and_legacy_aliases_fail_explicitly(self):
        for kind in ("custom", "ambiguous", "legacy-alias"):
            arm = SyncArm(new=kind != "legacy-alias")
            properties = arm.resources[arm.provider]["properties"]
            if kind == "custom":
                properties["kind"] = "Custom"
            if kind == "ambiguous":
                properties["foundry"]["resourceIds"].append(ACCOUNT + "-other")
            with self.subTest(kind=kind), self.assertRaises(OnboardingError):
                self.run_sync(arm, dry=False, aliases=kind == "legacy-alias", yes=True)
            self.assertEqual([], arm.writes)

    def test_account_resource_id_field_is_supported(self):
        arm = SyncArm()
        arm.resources[arm.provider]["properties"]["foundry"] = {"accountResourceId": ACCOUNT}
        self.assertEqual(ACCOUNT, self.run_sync(arm)["foundryResourceId"])

    def test_workspace_model_rollup_normalizes_live_service_id_and_type(self):
        arm = SyncArm()
        for resource_id, model in arm.resources.items():
            if "/models/" in resource_id:
                model["type"] = "Microsoft.ApiManagement/aigateways/workspaces/modelProviders/models"
        arm.overrides[arm.workspace_models] = {"value": [
            {
                **copy.deepcopy(model),
                "id": resource_id.replace("/workspaces/default/modelProviders/", "/modelProviders/"),
                "type": "Microsoft.ApiManagement/aigateways/workspaces/models",
            }
            for resource_id, model in arm.resources.items() if "/models/" in resource_id
        ]}
        result = self.run_sync(arm)
        self.assertEqual({"current": "unchanged", "stale": "delete", "new": "create"},
                         {item["name"]: item["action"] for item in result["models"]})


    def test_invalid_deployment_association_is_not_interpreted_as_stale(self):
        for suffix in ("", "stale?query=1", "../stale", "stale/child"):
            arm = SyncArm()
            arm.resources[arm.models + "/stale"]["properties"]["deployment"]["resourceId"] = (
                ACCOUNT + "/deployments/" + suffix
            )
            with self.subTest(suffix=suffix), self.assertRaises(OnboardingError):
                self.run_sync(arm, dry=False, yes=True)
            self.assertEqual([], arm.writes)

    def test_alias_inventory_order_does_not_change_the_confirmation_plan(self):
        arm = SyncArm()
        for name in ("one", "two"):
            arm.resources[arm.aliases + "/" + name] = {
                "id": arm.aliases + "/" + name,
                "properties": {"aliasName": name, "backendModels": [{"resourceId": arm.models + "/current"}]},
            }
        def reverse_inventory(*args, **kwargs):
            aliases = arm.request("GET", arm.aliases, "2025-09-01-preview", None, False)["value"]
            arm.overrides[arm.aliases] = {"value": list(reversed(aliases))}
        self.run_sync(arm, dry=False, aliases=True, yes=True, confirm=Mock(side_effect=reverse_inventory))
        self.assertEqual(["PUT", "PUT", "DELETE"], [call[0] for call in arm.writes])

    def test_stale_model_targeted_by_alias_must_be_retargeted_before_sync(self):
        arm = SyncArm()
        arm.resources[arm.aliases + "/live-routing"] = {
            "id": arm.aliases + "/live-routing",
            "properties": {"backendModels": [{"resourceId": arm.models + "/stale"}]},
        }
        with self.assertRaisesRegex(OnboardingError, "still targeted"):
            self.run_sync(arm, dry=False, yes=True)
        self.assertEqual([], arm.writes)

    def test_alias_collision_and_unknown_deployment_fail_preflight(self):
        for case in ("alias", "deployment", "model"):
            arm = SyncArm()
            if case == "alias":
                arm.resources[arm.aliases + "/new"] = {
                    "id": arm.aliases + "/new",
                    "properties": {"aliasName": "other", "backendModels": []},
                }
            if case == "deployment":
                arm.resources[arm.models + "/stale"]["properties"]["deployment"] = {}
            if case == "model":
                arm.add_model("new", deployment="different")
            with self.subTest(case=case), self.assertRaises(OnboardingError):
                self.run_sync(arm, dry=False, aliases=True, yes=True)
            self.assertEqual([], arm.writes)

    def test_resources_appearing_or_changing_after_confirmation_are_not_overwritten_or_deleted(self):
        for change in ("create", "delete"):
            arm = SyncArm()
            def request(method, path, version, body, missing_ok):
                if method == "GET" and missing_ok:
                    if change == "create" and path.endswith("/new"):
                        arm.add_model("new", deployment="unexpected")
                    if change == "delete" and path.endswith("/stale"):
                        arm.resources[path]["properties"]["deployment"]["resourceId"] = ACCOUNT + "/deployments/current"
                return arm.request(method, path, version, body, missing_ok)
            with self.subTest(change=change), self.assertRaises(OnboardingError):
                sync_provider(request, arm.root, "provider", False, False, True, Mock())
            self.assertFalse(any(call[0] == "DELETE" for call in arm.writes))
            if change == "create":
                self.assertEqual([], arm.writes)

    def test_deployments_without_supported_capabilities_are_skipped(self):
        arm = SyncArm()
        arm.deployments.extend([
            self.deployment_without_capabilities("no-caps"),
            SyncArm.deployment("realtime", capabilities={"realtime": "true"}),
        ])
        result = self.run_sync(arm, aliases=True)
        self.assertEqual(
            {"current": "unchanged", "stale": "delete", "new": "create"},
            {item["name"]: item["action"] for item in result["models"]},
        )
        self.assertEqual(["current", "new"], [item["name"] for item in result["aliases"]])

    @staticmethod
    def deployment_without_capabilities(name):
        return {
            "id": ACCOUNT + "/deployments/" + name,
            "name": name,
            "properties": {"model": {"name": "sora", "version": "1"}},
        }


class ProviderSyncCliTests(unittest.TestCase):
    setUp = cli_tests.NewRpCliTests.setUp
    invoke = cli_tests.NewRpCliTests.invoke
    session = cli_tests.NewRpCliTests.session

    def test_real_parser_routes_both_families_and_confirmation_flags(self):
        for root, flags in ((ROOT, ["--dry-run", "--create-default-aliases"]),
                            (ROOT.replace("/aigateways/", "/service/"), ["-y"])):
            with self.subTest(root=root), patch("azext_aigateway._sync.sync_provider") as sync:
                sync.return_value = {"dryRun": "--dry-run" in flags}
                code, _, errors = self.invoke([
                    "aigateway", "model-provider", "sync", "--ids",
                    root + "/workspaces/default/modelProviders/provider", *flags,
                ])
                self.assertEqual(0, code, errors)
                self.assertEqual(root, sync.call_args.args[1])
                self.assertEqual("provider", sync.call_args.args[2])
                self.assertEqual("--dry-run" in flags, sync.call_args.args[4])
                self.assertEqual("-y" in flags, sync.call_args.args[5])
        self.client.send_request.assert_not_called()
        self.root_request.assert_not_called()

    def test_real_sdk_sync_keeps_api_versions_no_retry_and_secret_logging_disabled(self):
        for new in (False, True):
            arm = SyncArm(new)
            def respond(request, **_):
                parts = urlsplit(request.url)
                version = parse_qs(parts.query)["api-version"][0]
                result = arm.request(
                    request.method, parts.path, version,
                    json.loads(request.body) if request.body else None, True,
                )
                session = self.session(result)
                if result is None:
                    session.http_response.status_code = 404 if request.method == "GET" else 204
                return session
            self.client.send_request.reset_mock()
            self.client.send_request.side_effect = respond
            with self.subTest(new=new):
                code, result, errors = self.invoke([
                    "aigateway", "model-provider", "sync", "--ids", arm.provider, "--dry-run",
                ])
                self.assertEqual(0, code, errors)
                self.assertTrue(result.result["dryRun"])
                self.assertEqual([], arm.writes)
                code, _, errors = self.invoke([
                    "aigateway", "model-provider", "sync", "--ids", arm.provider, "--yes",
                ])
                self.assertEqual(0, code, errors)
                self.assertEqual(["PUT", "DELETE"], [call[0] for call in arm.writes])
                for call in self.client.send_request.call_args_list:
                    self.assertFalse(call.kwargs["logging_enable"])
                    self.assertEqual(0, call.kwargs["retry_total"])
                for _, path, version, _, _ in arm.calls:
                    expected_gw_version = "2026-11-01" if new else "2025-09-01-preview"
                    self.assertEqual(FOUNDRY_API_VERSION if path.startswith(ACCOUNT)
                                     else expected_gw_version, version)
