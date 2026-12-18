# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------
# pylint: disable=protected-access

import copy
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from azure.core.exceptions import HttpResponseError, ResourceNotFoundError, ServiceRequestError
from azure.cli.core.azclierror import AzureResponseError, InvalidArgumentValueError
from azext_k8s_extension import custom
from azext_k8s_extension.partner_extensions.ChaosStudio import ChaosStudio
from azext_k8s_extension.vendored_sdks.models import AutoUpgradeMode, Extension, PatchExtension

SUB = "00000000-0000-0000-0000-000000000001"
SUB2 = "00000000-0000-0000-0000-000000000006"
WORKSPACE = "/subscriptions/{}/resourceGroups/workspace/providers/Microsoft.Chaos/workspaces/test".format(SUB)
PRINCIPAL = "00000000-0000-0000-0000-000000000002"
TENANT = "00000000-0000-0000-0000-000000000003"
CLIENT = "00000000-0000-0000-0000-000000000004"
WORKSPACE_PRINCIPAL = "00000000-0000-0000-0000-000000000005"
CLUSTER = ChaosStudio._cluster_resource_id(SUB, "rg", "cluster")
EXTENSION = CLUSTER + "/providers/Microsoft.KubernetesConfiguration/extensions/chaos"
INSTALL_ID = "00000000-0000-4000-8000-000000000001"
LEGACY_ASSIGNMENT = CLUSTER + "/providers/Microsoft.Authorization/roleAssignments/04a346ed-1e6c-5aa1-bf46-98f14cee0bd5"
CONNECTION = "{}/connections/{}".format(
    WORKSPACE, ChaosStudio._recommended_connection_name(WORKSPACE, CLUSTER)
)
PREFIX = "azext_k8s_extension.partner_extensions.ChaosStudio."


class Arm:
    def __init__(self, events, subscription_id=SUB):
        self.subscription_id = subscription_id
        self.events = events
        self.endpoint = "https://dataplane.northeurope.chaos-test.azure.com"
        self.resources = {
            ChaosStudio._cluster_resource_id(subscription_id, "rg", "cluster"): {
                "location": "westus2", "properties": {
                    "securityProfile": {"workloadIdentity": {"enabled": True}},
                    "oidcIssuerProfile": {"enabled": True, "issuerURL": "https://issuer.test"},
                    "aadProfile": {"enableAzureRBAC": True},
                }},
            WORKSPACE: {"identity": {"type": "SystemAssigned", "principalId": WORKSPACE_PRINCIPAL}},
        }
        self.fail_connection = False
        self.lost_response = False
        self.fail_reads = set()

    def get(self, resource_id, *_args, allow_not_found=False):
        self.events.append(("arm-get", resource_id))
        if resource_id in self.fail_reads:
            error = AzureResponseError("Forbidden: AuthorizationFailed")
            error.status_code = 403
            raise error
        if resource_id not in self.resources and not allow_not_found:
            raise AzureResponseError("read failed")
        return copy.deepcopy(self.resources.get(resource_id))

    def put(self, resource_id, _api, _description, body):
        self.events.append(("arm-put", resource_id))
        if "/roleDefinitions/" in resource_id:
            raise AssertionError("The CLI must never provision role definitions.")
        if "/connections/" in resource_id:
            if self.fail_connection:
                raise AzureResponseError("grant publication failed")
            old = self.resources.get(resource_id)
            if old and any(old["properties"].get(k) != v for k, v in body["properties"].items()):
                raise AzureResponseError("immutable trust conflict")
            body = {"properties": dict(body["properties"], dataPlaneEndpoint=self.endpoint)}
        self.resources[resource_id] = copy.deepcopy(body)
        if "/connections/" in resource_id and self.lost_response:
            self.lost_response = False
            raise AzureResponseError("connection response lost")
        return copy.deepcopy(body)

    def delete(self, resource_id, *_args):
        self.events.append(("arm-delete", resource_id))
        self.resources.pop(resource_id, None)


class Poller:
    def __init__(self, client, stage):
        self.client, self.stage = client, stage

    def result(self):
        self.client.events.append(("wait", self.stage))
        self.client.extension.provisioning_state = "Succeeded"
        return self.client.extension


class Extensions:
    def __init__(self, events):
        self.events = events
        self.extension = None
        self._config = SimpleNamespace(polling_interval=0)
        self.next_states = []
        self.fail_after_create = False
        self.fail_after_update = False
        self.identity = {"principalId": PRINCIPAL, "tenantId": TENANT, "clientId": CLIENT}

    def get(self, *_args, **kwargs):
        self.events.append(("extension-get",))
        if self.extension is None:
            raise ResourceNotFoundError("not found")
        if self.next_states:
            self.extension.provisioning_state = self.next_states.pop(0)
        result = copy.deepcopy(self.extension)
        if "cls" in kwargs:
            return kwargs["cls"](SimpleNamespace(http_response=SimpleNamespace(headers={})), result, {})
        return result

    def begin_create(self, *_args):
        model = _args[-1]
        assert isinstance(model, Extension)
        assert model.configuration_settings["subscriber.enabled"] == "false"
        assert "subscriber.serverEndpoint" not in model.configuration_settings
        assert not any("Identity" in k or k.startswith("workloadIdentity.")
                       for k in model.configuration_settings if k != "workspaceManagedIdentity.objectId")
        self.events.append(("create", copy.deepcopy(model)))
        self.extension = Extension(dict(model.as_dict(), id=EXTENSION, properties=dict(
            model.as_dict()["properties"], provisioningState="Creating",
            aksAssignedIdentity=self.identity,
        )))
        if self.fail_after_create:
            self.fail_after_create = False
            raise AzureResponseError("bootstrap response lost")
        return Poller(self, "bootstrap")

    def begin_update(self, *_args, **kwargs):
        model = _args[-1]
        assert isinstance(model, PatchExtension)
        assert self.extension.provisioning_state in ("Succeeded", "Failed")
        assert "configurationProtectedSettings" not in model.as_dict().get("properties", {})
        self.events.append(("update", copy.deepcopy(model)))
        if kwargs.get("polling") is False:
            self.events.append(("no-poll",))
        self.extension.configuration_settings = dict(model.configuration_settings)
        self.extension.provisioning_state = "Updating"
        if self.fail_after_update:
            self.fail_after_update = False
            raise AzureResponseError("activation response lost")
        return Poller(self, "activation")


class ChaosStudioTests(unittest.TestCase):
    def setUp(self):
        self.reset_resources()
        self.registration = patch(PREFIX + "cf_k8s_extension_types")
        factory = self.registration.start()
        self.addCleanup(self.registration.stop)
        self.versions = factory.return_value.cluster_list_versions
        self.versions.return_value = [SimpleNamespace(properties=SimpleNamespace(version="0.1.6"))]
        wait = patch(PREFIX + "LongRunningOperation", return_value=lambda poller: poller.result())
        wait.start()
        self.addCleanup(wait.stop)

    def reset_resources(self, subscription_id=SUB):
        self.events = []
        self.arm = Arm(self.events, subscription_id)
        self.client = Extensions(self.events)
        self.partner = ChaosStudio()
        self.partner._arm_client_factory = lambda _cmd: self.arm
        self.cmd = SimpleNamespace(cli_ctx=SimpleNamespace())

    def prepare(self, **overrides):
        args = dict(
            cmd=self.cmd, client=self.client, resource_group_name="rg", cluster_name="cluster",
            name="chaos", cluster_type="managedClusters", cluster_rp="Microsoft.ContainerService",
            extension_type="Microsoft.ChaosStudio", scope="cluster", auto_upgrade_minor_version=None,
            auto_upgrade_mode=None, release_train=None, version=None, target_namespace=None,
            release_namespace=None, configuration_settings={"chaos-workspace-id": WORKSPACE},
            configuration_protected_settings=None, configuration_settings_file=None,
            configuration_protected_settings_file=None, plan_name=None, plan_publisher=None, plan_product=None,
        )
        args.update(overrides)
        return self.partner.Create(**args)[0]

    def run_install(self, no_wait=False, install_options=None, **overrides):
        return self.partner.Install(
            self.cmd, self.client, "rg", "Microsoft.ContainerService",
            "managedClusters", "cluster", "chaos", self.prepare(**overrides), no_wait,
            **(install_options or {}),
        )

    def test_private_cluster_create_needs_only_arm_and_never_claims_the_namespace(self):
        for guarded in (False, True):
            with self.subTest(guarded=guarded):
                self.reset_resources()
                self.arm.resources[CLUSTER]["properties"]["apiServerAccessProfile"] = {"enablePrivateCluster": True}
                options = {"expected_endpoint": self.arm.endpoint, "install_id": INSTALL_ID} if guarded else {}
                with patch.object(self.arm, "post", create=True, side_effect=AssertionError("No AKS credentials")), \
                        patch("kubernetes.config.new_client_from_config_dict",
                              side_effect=AssertionError("No route to Kubernetes")):
                    result = self.run_install(install_options=options)
                create = next(event[1] for event in self.events if event[0] == "create")
                for model in (create, result):
                    self.assertEqual(model.configuration_settings[ChaosStudio.NAMESPACE_CREATED_KEY], "false")
                self.assertEqual(result.configuration_settings["subscriber.enabled"], "true")
                self.assertEqual(result.configuration_settings["subscriber.serverEndpoint"], self.arm.endpoint)

    def test_resumed_creation_preserves_namespace_assertion(self):
        self.client.fail_after_create = True
        with self.assertRaises(AzureResponseError):
            self.run_install()
        self.client.extension.configuration_settings[ChaosStudio.NAMESPACE_CREATED_KEY] = "true"
        self.client.extension.provisioning_state = "Succeeded"
        final = self.run_install()
        self.assertEqual(final.configuration_settings[ChaosStudio.NAMESPACE_CREATED_KEY], "true")
        update = self.partner.Update(self.cmd, "rg", "cluster", None, None, None, None, {}, {}, final)
        self.assertEqual(update.configuration_settings[ChaosStudio.NAMESPACE_CREATED_KEY], "true")

    def test_namespace_input_is_managed_in_public_and_protected_settings(self):
        for field in ("configuration_settings", "configuration_protected_settings"):
            for key in (ChaosStudio.NAMESPACE_CREATED_KEY, ChaosStudio.NAMESPACE_CREATED_KEY.upper()):
                values = {key: "true"}
                if field == "configuration_settings":
                    values["chaos-workspace-id"] = WORKSPACE
                with self.subTest(field=field, key=key), self.assertRaisesRegex(InvalidArgumentValueError, "managed"):
                    self.prepare(**{field: values})
        self.run_install()
        with self.assertRaisesRegex(InvalidArgumentValueError, "managed"):
            self.partner.Update(self.cmd, "rg", "cluster", None, None, None, None,
                                {ChaosStudio.NAMESPACE_CREATED_KEY: "true"}, {}, self.client.extension)

    def test_legacy_resume_does_not_adopt_namespace(self):
        self.run_install()
        self.client.extension.configuration_settings.pop(ChaosStudio.NAMESPACE_CREATED_KEY)
        self.client.extension.provisioning_state = "Failed"
        final = self.run_install()
        self.assertNotIn(ChaosStudio.NAMESPACE_CREATED_KEY, final.configuration_settings)

    def test_post_delete_retains_namespaces_without_arm_or_cluster_access(self):
        for marker in (None, "true", "false"):
            extension = self.prepare()
            if marker is not None:
                extension.configuration_settings[ChaosStudio.NAMESPACE_CREATED_KEY] = marker
            with self.subTest(marker=marker), patch.object(self.partner, "_arm_client_factory") as arm_factory, \
                    patch("kubernetes.config.new_client_from_config_dict") as cluster, patch(PREFIX + "logger") as log:
                self.partner.PostDelete(self.cmd, "rg", "cluster", "chaos", extension)
                arm_factory.assert_not_called()
                cluster.assert_not_called()
                self.assertIn("retained", log.warning.call_args.args[0])

    def test_confirmed_arm_delete_and_404_retry_preserve_concurrent_customer_resources(self):
        self.run_install()
        get_existing = self.client.get
        state = {"deleted": False, "resources": []}
        poller = MagicMock()

        def finish():
            state["deleted"] = True
            state["resources"] = ["secrets/customer-created-during-delete"]

        def get(*args, **kwargs):
            if state["deleted"]:
                error = ResourceNotFoundError("extension already deleted")
                error.status_code = 404
                raise error
            return get_existing(*args, **kwargs)

        poller.result.side_effect = finish
        with patch.object(self.client, "get", side_effect=get), \
                patch.object(self.client, "begin_delete", create=True, return_value=poller) as begin, \
                patch("kubernetes.config.new_client_from_config_dict") as cluster, \
                patch("azext_k8s_extension.partner_extensions.DefaultExtension.DefaultExtension.Delete"), \
                patch("azext_k8s_extension.custom.ExtensionFactory", return_value=self.partner), \
                patch("azext_k8s_extension.custom.LongRunningOperation",
                      return_value=lambda result: result.result()), \
                patch(PREFIX + "logger") as log:
            self.assertIsNone(custom.delete_k8s_extension(
                self.cmd, self.client, "rg", "cluster", "chaos", "managedClusters", yes=True
            ))
            self.assertIsNone(custom.delete_k8s_extension(
                self.cmd, self.client, "rg", "cluster", "chaos", "managedClusters", yes=True
            ))
        self.assertTrue(state["deleted"])
        self.assertEqual(state["resources"], ["secrets/customer-created-during-delete"])
        self.assertNotIn(CONNECTION, self.arm.resources)
        self.assertFalse(any("/roleAssignments/" in key for key in self.arm.resources))
        begin.assert_called_once()
        self.assertEqual(poller.result.call_count, 2)
        cluster.assert_not_called()
        self.assertIn("retained", log.warning.call_args.args[0])

    def test_delete_dispatch_waits_before_post_delete(self):
        self.run_install()
        events = []
        poller = MagicMock()
        poller.result.side_effect = lambda: events.append("completed") if "completed" not in events else None
        with patch.object(self.partner, "Delete", side_effect=lambda *_: events.append("pre")), \
                patch.object(self.partner, "PostDelete", side_effect=lambda *_: events.append("post")), \
                patch("azext_k8s_extension.custom.ExtensionFactory", return_value=self.partner), \
                patch.object(self.client, "begin_delete", create=True, return_value=poller), \
                patch("azext_k8s_extension.custom.LongRunningOperation",
                      return_value=lambda result: result.result()):
            custom.delete_k8s_extension(self.cmd, self.client, "rg", "cluster", "chaos",
                                        "managedClusters", yes=True)
        self.assertEqual(events, ["pre", "completed", "post"])

    def test_failed_delete_poller_404_never_runs_namespace_cleanup(self):
        self.run_install()
        self.cmd.cli_ctx = MagicMock(data={"command": "k8s-extension delete"})
        failure = HttpResponseError("operation monitor not found")
        failure.status_code = 404
        poller = MagicMock()
        poller.done.return_value = True
        poller.result.side_effect = failure
        with patch.object(self.partner, "Delete"), \
                patch.object(self.partner, "PostDelete") as post, \
                patch("azext_k8s_extension.custom.ExtensionFactory", return_value=self.partner), \
                patch.object(self.client, "begin_delete", create=True, return_value=poller):
            with self.assertRaises(HttpResponseError) as raised:
                custom.delete_k8s_extension(self.cmd, self.client, "rg", "cluster", "chaos",
                                           "managedClusters", yes=True)
            self.assertIs(raised.exception, failure)
            post.assert_not_called()

    def test_failed_no_wait_and_force_delete_never_run_namespace_cleanup(self):
        self.run_install()
        for mode in ("begin-failed", "wait-failed", "no-wait", "force"):
            with self.subTest(mode=mode), patch.object(self.partner, "Delete"), \
                    patch.object(self.partner, "PostDelete") as post, \
                    patch("azext_k8s_extension.custom.ExtensionFactory", return_value=self.partner), \
                    patch.object(self.client, "begin_delete", create=True) as begin, \
                    patch("azext_k8s_extension.custom.LongRunningOperation",
                          return_value=lambda result: result.result()):
                if mode == "begin-failed":
                    begin.side_effect = AzureResponseError("delete failed")
                if mode == "wait-failed":
                    begin.return_value.result.side_effect = AzureResponseError("delete failed")
                if mode.endswith("failed"):
                    with self.assertRaisesRegex(AzureResponseError, "delete failed"):
                        custom.delete_k8s_extension(self.cmd, self.client, "rg", "cluster", "chaos",
                                                   "managedClusters", yes=True)
                else:
                    custom.delete_k8s_extension(self.cmd, self.client, "rg", "cluster", "chaos",
                                               "managedClusters", yes=True,
                                               no_wait=mode == "no-wait", force=mode == "force")
                post.assert_not_called()

    def test_missing_extension_is_idempotent_but_forbidden_read_is_failure(self):
        for status in (404, 403):
            error = HttpResponseError("extension read failed")
            error.status_code = status
            with self.subTest(status=status), patch.object(self.client, "get", side_effect=error), \
                    patch("azext_k8s_extension.custom.ExtensionFactory") as factory:
                if status == 404:
                    self.assertIsNone(custom.delete_k8s_extension(
                        self.cmd, self.client, "rg", "cluster", "chaos", "managedClusters", yes=True
                    ))
                else:
                    with self.assertRaises(HttpResponseError):
                        custom.delete_k8s_extension(
                            self.cmd, self.client, "rg", "cluster", "chaos", "managedClusters", yes=True
                        )
                factory.assert_not_called()

    def test_stages_use_real_identity_and_returned_cross_region_endpoint(self):
        for zone in ("chaos-test.azure.com", "chaos-prod.azure.com"):
            with self.subTest(zone=zone):
                self.reset_resources()
                self.arm.endpoint = "https://dataplane.northeurope." + zone
                result = self.run_install()
                self.assertEqual(result.configuration_settings["subscriber.serverEndpoint"], self.arm.endpoint)
                events = [event[0:2] for event in self.events]
                bootstrap_wait = events.index(("wait", "bootstrap"))
                connection_write = events.index(("arm-put", CONNECTION))
                activation = next(i for i, event in enumerate(events) if event[0] == "update")
                self.assertLess(bootstrap_wait, connection_write)
                self.assertLess(connection_write, activation)
                self.assertIn(("wait", "activation"), self.events)
                self.assertEqual(self.arm.resources[CONNECTION]["properties"]["principalId"], PRINCIPAL)
                self.assertNotEqual(PRINCIPAL, CLIENT)
                self.assertFalse(any("userAssignedIdentities" in str(e) or "federatedIdentityCredentials" in str(e)
                                     for e in self.events))

    def test_no_wait_waits_bootstrap_only(self):
        result = self.run_install(no_wait=True)
        self.assertIsInstance(result, Poller)
        self.assertIn(("wait", "bootstrap"), self.events)
        self.assertNotIn(("wait", "activation"), self.events)
        self.assertIn(("no-poll",), self.events)
        self.assertIn(CONNECTION, self.arm.resources)

    def test_actual_command_dispatch_and_other_partner_path(self):
        actual_factory = custom.ExtensionFactory

        def factory(name):
            partner = actual_factory(name)
            if isinstance(partner, ChaosStudio):
                partner._arm_client_factory = lambda _cmd: self.arm
            return partner

        with patch.object(custom, "ExtensionFactory", side_effect=factory), \
                patch.object(custom, "validate_cc_registration"), \
                patch.object(custom, "is_dogfood_cluster", return_value=False), \
                patch.object(custom, "__create_identity", return_value=(None, None)) as identity:
            result = custom.create_k8s_extension(
                self.cmd, self.client, "rg", "cluster", "chaos",
                "managedClusters", "Microsoft.ChaosStudio",
                configuration_settings=[{"chaos-workspace-id": WORKSPACE}],
            )
            self.assertEqual(result.configuration_settings["subscriber.enabled"], "true")
            identity.assert_not_called()
            self.assertEqual([e[0] for e in self.events if e[0] in ("create", "update")],
                             ["create", "update"])
            with patch.object(self.client, "begin_create", return_value="ordinary") as create:
                result = custom.create_k8s_extension(
                    self.cmd, self.client, "rg", "cluster", "other",
                    "managedClusters", "Other.Partner", scope="cluster", release_namespace="other",
                )
                self.assertEqual(result, "ordinary")
                create.assert_called_once()

    def test_pending_activation_no_wait_observes_without_mutation(self):
        self.run_install(no_wait=True)
        self.events.clear()
        result = self.run_install(no_wait=True)
        self.assertEqual(result.provisioning_state, "Updating")
        self.assertFalse(any(e[0] in ("create", "update", "arm-put", "wait") for e in self.events))

    def test_failed_or_canceled_bootstrap_retries_on_explicit_rerun(self):
        for state in ("Failed", "Canceled"):
            with self.subTest(state=state):
                self.reset_resources()
                self.client.fail_after_create = True
                with self.assertRaises(AzureResponseError):
                    self.run_install()
                self.client.extension.provisioning_state = state
                self.events.clear()
                self.run_install()
                self.assertEqual(sum(e[0] == "create" for e in self.events), 1)

    def test_unknown_state_and_connection_conflict_fail_without_writes(self):
        self.run_install()
        self.client.extension.provisioning_state = "Deleting"
        self.events.clear()
        with self.assertRaisesRegex(AzureResponseError, "state conflicts"):
            self.run_install(no_wait=True)
        self.assertFalse(any(e[0] in ("create", "update", "arm-put") for e in self.events))
        self.client.extension.provisioning_state = "Succeeded"
        self.arm.resources[CONNECTION]["properties"]["principalId"] = CLIENT
        with self.assertRaises(AzureResponseError):
            self.run_install()
        self.assertFalse(any(e[0] in ("create", "update", "arm-put") for e in self.events))

    def test_bad_endpoint_never_activates(self):
        for endpoint in ("", "http://dataplane.test", "https://user@host.test", "not-a-url"):
            with self.subTest(endpoint=endpoint):
                self.reset_resources()
                self.arm.endpoint = endpoint
                with self.assertRaises(AzureResponseError):
                    self.run_install()
                self.assertFalse(any(e[0] in ("update", "arm-delete") for e in self.events))

    def test_inspection_error_does_not_become_absent_extension(self):
        for error in (AzureResponseError("access denied"), ServiceRequestError("connection lost")):
            with self.subTest(error=error), patch.object(self.client, "get", side_effect=error):
                with self.assertRaisesRegex(AzureResponseError, "inspection.*retained"):
                    self.run_install()
        self.assertFalse(any(e[0] in ("create", "update", "arm-put") for e in self.events))

    def test_update_preserves_settings_and_workspace_permissions(self):
        self.run_install(configuration_settings={
            "chaos-workspace-id": WORKSPACE, "experiments.stressToolsImage": "test.invalid/image:0",
        })
        self.events.clear()
        update = self.partner.Update(
            self.cmd, "rg", "cluster", None, None, None, None,
            {"operator.logLevel": "debug"}, {}, self.client.extension,
        )
        self.assertEqual(update.configuration_settings["subscriber.enabled"], "true")
        self.assertEqual(update.configuration_settings["subscriber.serverEndpoint"], self.arm.endpoint)
        self.assertEqual(update.configuration_settings["experiments.stressToolsImage"], "test.invalid/image:0")
        self.assertEqual(update.configuration_settings["workspaceManagedIdentity.objectId"], WORKSPACE_PRINCIPAL)
        self.assertFalse(any(e[0] in ("arm-put", "arm-delete") for e in self.events))
        for changes in ({"chaos-workspace-id": WORKSPACE + "-other"}, {"namespace": "different"},
                        {"subscriber.enabled": "false"}):
            with self.subTest(changes=changes), self.assertRaises(InvalidArgumentValueError):
                self.partner.Update(self.cmd, "rg", "cluster", None, None, None, None,
                                    changes, {}, self.client.extension)

    def test_protected_settings_only_sent_at_bootstrap(self):
        self.run_install(configuration_protected_settings={"custom.secret": "synthetic"})
        create = next(e[1] for e in self.events if e[0] == "create")
        update = next(e[1] for e in self.events if e[0] == "update")
        self.assertEqual(create.configuration_protected_settings, {"custom.secret": "synthetic"})
        self.assertNotIn("configurationProtectedSettings", update.as_dict()["properties"])

    @staticmethod
    def role_id(subscription_id, guid):
        return "/subscriptions/{}/providers/Microsoft.Authorization/roleDefinitions/{}".format(
            subscription_id, guid)

    def assigned_role(self):
        assignment = next(v for k, v in self.arm.resources.items() if "/roleAssignments/" in k)
        return assignment["properties"]["roleDefinitionId"]

    def test_new_installs_assign_builtin_without_custom_role_reads_or_writes(self):
        for subscription in (SUB, SUB2):
            with self.subTest(subscription=subscription):
                self.reset_resources(subscription)
                self.run_install()
                self.assertEqual(self.assigned_role(), self.role_id(
                    subscription, "681440c1-3630-4424-a530-0305ac721cfd"))
                self.assertFalse(any("/roleDefinitions/" in event[1]
                                     for event in self.events if event[0].startswith("arm-")))

    def test_invalid_legacy_cleanup_id_is_rejected_before_install_writes(self):
        for value in ("invalid-role", self.role_id(SUB2, ChaosStudio.ROLE_DEFINITION_GUID),
                      self.role_id(SUB, "not-a-uuid")):
            with self.subTest(value=value):
                self.reset_resources()
                with self.assertRaises(InvalidArgumentValueError):
                    self.run_install(configuration_settings={
                        "chaos-workspace-id": WORKSPACE, ChaosStudio.EXISTING_ROLE_KEY: value,
                    })
                self.assertFalse(any(event[0] in ("arm-put", "arm-delete", "create", "update")
                                     for event in self.events))

    def test_legacy_cleanup_id_cannot_be_added_or_changed_by_update(self):
        role_id = self.role_id(SUB, "11111111-2222-3333-4444-555555555555")
        other_role_id = self.role_id(SUB, "22222222-3333-4444-5555-666666666666")
        for original in (None, role_id):
            for requested in (other_role_id, "invalid-role"):
                with self.subTest(original=original, requested=requested):
                    self.reset_resources()
                    settings = {"chaos-workspace-id": WORKSPACE}
                    if original is not None:
                        settings[ChaosStudio.EXISTING_ROLE_KEY] = original
                    self.run_install(configuration_settings=settings)
                    before = copy.deepcopy(self.client.extension.configuration_settings)
                    self.events.clear()
                    with self.assertRaises(InvalidArgumentValueError):
                        self.partner.Update(self.cmd, "rg", "cluster", None, None, None, None,
                                            {ChaosStudio.EXISTING_ROLE_KEY: requested}, {}, self.client.extension)
                    self.assertEqual(self.client.extension.configuration_settings, before)
                    self.assertFalse(any(event[0] in ("arm-put", "arm-delete", "create", "update")
                                         for event in self.events))

    def test_equivalent_legacy_cleanup_id_update_preserves_original_value(self):
        role_id = self.role_id(SUB, "11111111-2222-3333-4444-555555555555")
        self.run_install(configuration_settings={
            "chaos-workspace-id": WORKSPACE, ChaosStudio.EXISTING_ROLE_KEY: role_id,
        })
        update = self.partner.Update(self.cmd, "rg", "cluster", None, None, None, None,
                                     {ChaosStudio.EXISTING_ROLE_KEY: role_id.upper()}, {}, self.client.extension)
        self.assertEqual(update.configuration_settings[ChaosStudio.EXISTING_ROLE_KEY], role_id)

    def test_invalid_stored_legacy_cleanup_id_stops_delete_before_any_teardown(self):
        for value in ("invalid-role", self.role_id(SUB2, ChaosStudio.ROLE_DEFINITION_GUID)):
            with self.subTest(value=value):
                self.reset_resources()
                self.run_install()
                self.client.extension.configuration_settings[ChaosStudio.EXISTING_ROLE_KEY] = value
                before = copy.deepcopy(self.arm.resources)
                self.events.clear()
                with patch("azext_k8s_extension.partner_extensions.DefaultExtension.DefaultExtension.Delete"):
                    with self.assertRaises(InvalidArgumentValueError):
                        self.partner.Delete(self.cmd, self.client, "rg", "cluster", "chaos",
                                            "managedClusters", "Microsoft.ContainerService", True)
                self.assertEqual(self.arm.resources, before)
                self.assertFalse(any(event[0] == "arm-delete" for event in self.events))

    def test_legacy_migration_requires_assignment_write_only_until_migrated(self):
        for action in ("create", "update"):
            with self.subTest(action=action):
                self.reset_resources()
                self.run_install()
                builtin = next(key for key in self.arm.resources if "/roleAssignments/" in key)
                legacy = self.arm.resources.pop(builtin)
                legacy["properties"]["roleDefinitionId"] = self.role_id(SUB, ChaosStudio.ROLE_DEFINITION_GUID)
                self.arm.resources[LEGACY_ASSIGNMENT] = legacy
                before = copy.deepcopy(self.arm.resources)
                self.events.clear()

                def migrate():
                    if action == "create":
                        return self.run_install()
                    return self.partner.Update(self.cmd, "rg", "cluster", None, None, None, None,
                                               {"operator.logLevel": "debug"}, {}, self.client.extension)

                denied = AzureResponseError("AuthorizationFailed")
                denied.status_code = 403
                with patch.object(self.arm, "put", side_effect=denied) as put, \
                        self.assertRaisesRegex(AzureResponseError, "Microsoft.Authorization/roleAssignments/write"):
                    migrate()
                self.assertEqual(put.call_args.args[0], builtin)
                self.assertEqual(self.arm.resources, before)
                self.assertFalse(any(e[0] in ("create", "update", "arm-delete") for e in self.events))
                migrate()
                with patch.object(self.arm, "put", side_effect=denied) as put:
                    migrate()
                put.assert_not_called()
                self.assertEqual(self.arm.resources[LEGACY_ASSIGNMENT], legacy)

    def test_pending_active_legacy_install_reconciles_role_after_success(self):
        self.run_install()
        builtin = next(key for key in self.arm.resources if "/roleAssignments/" in key)
        legacy = self.arm.resources.pop(builtin)
        legacy["properties"]["roleDefinitionId"] = self.role_id(SUB, ChaosStudio.ROLE_DEFINITION_GUID)
        self.arm.resources[LEGACY_ASSIGNMENT] = copy.deepcopy(legacy)
        self.client.extension.provisioning_state = "Updating"
        self.client.next_states = ["Updating", "Succeeded"]
        self.events.clear()
        result = self.run_install()
        self.assertEqual(result.provisioning_state, "Succeeded")
        self.assertIn(builtin, self.arm.resources)
        self.assertEqual(self.arm.resources[LEGACY_ASSIGNMENT], legacy)
        self.assertEqual([event for event in self.events if event[0] == "arm-put"],
                         [("arm-put", builtin)])
        self.assertFalse(any(event[0] in ("create", "update", "arm-delete") for event in self.events))

    def test_pending_active_legacy_install_never_grants_before_success(self):
        for mode in ("no-wait", "failed"):
            with self.subTest(mode=mode):
                self.reset_resources()
                self.run_install()
                builtin = next(key for key in self.arm.resources if "/roleAssignments/" in key)
                self.arm.resources[LEGACY_ASSIGNMENT] = self.arm.resources.pop(builtin)
                self.client.extension.provisioning_state = "Updating"
                self.client.next_states = ["Updating"] + (["Failed"] if mode == "failed" else [])
                self.events.clear()
                if mode == "failed":
                    with self.assertRaises(AzureResponseError):
                        self.run_install()
                else:
                    self.run_install(no_wait=True)
                self.assertNotIn(builtin, self.arm.resources)
                self.assertIn(LEGACY_ASSIGNMENT, self.arm.resources)
                self.assertFalse(any(event[0] in ("arm-put", "arm-delete", "create", "update")
                                     for event in self.events))

    def test_existing_installs_add_builtin_and_preserve_legacy_until_delete(self):
        for mode in ("create", "update"):
            for legacy, guid in (
                ("fixed", "f8c5a7b1-8383-51b3-8d63-bcc642505edd"),
                ("subscription", "1a5f27eb-d6e5-52b5-bf86-2d6d80133664"),
                ("explicit", "11111111-2222-3333-4444-555555555555"),
            ):
                with self.subTest(mode=mode, legacy=legacy):
                    self.reset_resources()
                    self.run_install()
                    builtin_assignment = next(key for key in self.arm.resources if "/roleAssignments/" in key)
                    role_id = self.role_id(SUB, guid)
                    original_role = {"properties": {"type": "CustomRole", "permissions": []}}
                    self.arm.resources[role_id] = copy.deepcopy(original_role)
                    self.arm.resources[LEGACY_ASSIGNMENT] = copy.deepcopy(self.arm.resources.pop(builtin_assignment))
                    self.arm.resources[LEGACY_ASSIGNMENT]["properties"]["roleDefinitionId"] = role_id
                    if legacy == "explicit":
                        self.client.extension.configuration_settings[ChaosStudio.EXISTING_ROLE_KEY] = role_id
                    self.events.clear()
                    if mode == "create":
                        self.run_install()
                    else:
                        self.partner.Update(self.cmd, "rg", "cluster", None, None, None, None,
                                            {}, {}, self.client.extension)
                    self.assertEqual(self.arm.resources[builtin_assignment]["properties"]["roleDefinitionId"],
                                     self.role_id(SUB, "681440c1-3630-4424-a530-0305ac721cfd"))
                    self.assertIn(LEGACY_ASSIGNMENT, self.arm.resources)
                    self.assertFalse(any(e[0] == "arm-delete" for e in self.events))
                    with patch("azext_k8s_extension.partner_extensions.DefaultExtension.DefaultExtension.Delete"):
                        self.partner.Delete(self.cmd, self.client, "rg", "cluster", "chaos",
                                            "managedClusters", "Microsoft.ContainerService", True)
                    self.assertNotIn(builtin_assignment, self.arm.resources)
                    self.assertNotIn(LEGACY_ASSIGNMENT, self.arm.resources)
                    self.assertEqual(self.arm.resources[role_id], original_role)

    def test_delete_preserves_foreign_assignments_at_both_deterministic_ids(self):
        for legacy in (False, True):
            for foreign in ("role", "description"):
                with self.subTest(legacy=legacy, foreign=foreign):
                    self.reset_resources()
                    self.run_install()
                    builtin_assignment = next(key for key in self.arm.resources if "/roleAssignments/" in key)
                    assignment_id = LEGACY_ASSIGNMENT if legacy else builtin_assignment
                    assignment = copy.deepcopy(self.arm.resources[builtin_assignment])
                    if foreign == "role":
                        assignment["properties"]["roleDefinitionId"] = self.role_id(
                            SUB, "11111111-2222-3333-4444-555555555555")
                    else:
                        assignment["properties"]["description"] = "Customer-owned"
                    self.arm.resources[assignment_id] = copy.deepcopy(assignment)
                    with patch("azext_k8s_extension.partner_extensions.DefaultExtension.DefaultExtension.Delete"):
                        self.partner.Delete(self.cmd, self.client, "rg", "cluster", "chaos",
                                            "managedClusters", "Microsoft.ContainerService", True)
                    self.assertEqual(self.arm.resources[assignment_id], assignment)

    def test_conflicting_workspace_assignment_is_not_overwritten(self):
        self.run_install()
        assignment_id = next(key for key in self.arm.resources if "/roleAssignments/" in key)
        self.arm.resources[assignment_id]["properties"]["principalId"] = CLIENT
        self.client.extension.provisioning_state = "Failed"
        self.events.clear()
        with self.assertRaises(AzureResponseError):
            self.run_install()
        self.assertFalse(any(e[0] in ("create", "update", "arm-put", "arm-delete") for e in self.events))

    def test_delete_conflict_stops_before_cleanup_and_retry_is_safe(self):
        self.run_install()
        self.arm.resources[CONNECTION]["properties"]["principalId"] = CLIENT
        self.events.clear()
        with patch("azext_k8s_extension.partner_extensions.DefaultExtension.DefaultExtension.Delete"):
            with self.assertRaises(InvalidArgumentValueError):
                self.partner.Delete(self.cmd, self.client, "rg", "cluster", "chaos",
                                    "managedClusters", "Microsoft.ContainerService", True)
            self.assertFalse(any(e[0] == "arm-delete" for e in self.events))
            self.arm.resources[CONNECTION]["properties"]["principalId"] = PRINCIPAL
            for _ in range(2):
                self.partner.Delete(self.cmd, self.client, "rg", "cluster", "chaos",
                                    "managedClusters", "Microsoft.ContainerService", True)
        self.assertEqual(sum(e == ("arm-delete", CONNECTION) for e in self.events), 1)

    def test_active_rerun_does_not_mutate(self):
        self.run_install()
        self.events.clear()
        self.run_install()
        self.assertFalse(any(e[0] in ("arm-put", "create", "update") for e in self.events))

    def test_resume_after_lost_connection_response(self):
        self.arm.lost_response = True
        with self.assertRaisesRegex(AzureResponseError, "connection.*retained"):
            self.run_install()
        self.events.clear()
        self.run_install()
        self.assertFalse(any(e[0] == "create" for e in self.events))
        self.assertTrue(any(e[0] == "update" for e in self.events))

    def test_resume_pending_bootstrap_without_second_put(self):
        self.client.fail_after_create = True
        with self.assertRaises(AzureResponseError):
            self.run_install()
        self.events.clear()
        self.client.next_states = ["Creating", "Creating", "Succeeded"]
        self.run_install()
        self.assertFalse(any(e[0] == "create" for e in self.events))

    def test_resume_pending_activation_without_reset(self):
        self.client.fail_after_update = True
        with self.assertRaises(AzureResponseError):
            self.run_install()
        self.events.clear()
        self.client.next_states = ["Updating", "Succeeded"]
        self.run_install()
        self.assertFalse(any(e[0] in ("create", "update", "arm-put") for e in self.events))

    def test_missing_platform_identity_and_connection_failure_prevent_activation(self):
        self.client.identity = {}
        with self.assertRaisesRegex(AzureResponseError, "aksAssignedIdentity"):
            self.run_install()
        self.assertNotIn(CONNECTION, self.arm.resources)
        self.assertFalse(any(e[0] == "update" for e in self.events))

    def test_publication_failure_retains_bootstrap_and_permissions(self):
        self.arm.fail_connection = True
        with self.assertRaisesRegex(AzureResponseError, "grant publication"):
            self.run_install()
        self.assertEqual(self.client.extension.configuration_settings["subscriber.enabled"], "false")
        self.assertFalse(any(e[0] in ("update", "arm-delete") for e in self.events))

    def test_failed_activation_can_retry_without_bootstrap(self):
        self.run_install()
        self.client.extension.provisioning_state = "Failed"
        self.events.clear()
        self.run_install()
        self.assertFalse(any(e[0] == "create" for e in self.events))
        self.assertTrue(any(e[0] == "update" for e in self.events))

    def test_endpoint_mismatch_fails_before_writes(self):
        self.run_install()
        self.arm.resources[CONNECTION]["properties"]["dataPlaneEndpoint"] = "https://different.test"
        self.events.clear()
        with self.assertRaisesRegex(AzureResponseError, "conflicts"):
            self.run_install()
        self.assertFalse(any(e[0] in ("create", "update", "arm-put") for e in self.events))

    def test_guarded_endpoint_mismatch_retains_disabled_bootstrap(self):
        with self.assertRaisesRegex(AzureResponseError, "does not match --chaos-expected-endpoint"):
            self.run_install(no_wait=True, install_options={"expected_endpoint": "https://different.test"})
        self.assertIn(CONNECTION, self.arm.resources)
        self.assertEqual(self.client.extension.configuration_settings["subscriber.enabled"], "false")
        self.assertNotIn("subscriber.serverEndpoint", self.client.extension.configuration_settings)
        self.assertFalse(any(e[0] in ("update", "arm-delete") for e in self.events))

    def test_active_resume_honors_expected_endpoint(self):
        self.run_install()
        self.events.clear()
        with self.assertRaisesRegex(AzureResponseError, "does not match --chaos-expected-endpoint"):
            self.run_install(install_options={"expected_endpoint": "https://different.test"})
        self.assertFalse(any(e[0] in ("create", "update", "arm-put") for e in self.events))

    def test_waiting_for_active_resume_rechecks_connection(self):
        self.run_install()
        self.client.next_states = ["Updating", "Succeeded"]
        connection = self.arm.resources[CONNECTION]
        changed = copy.deepcopy(connection)
        changed["properties"]["dataPlaneEndpoint"] = "https://different.test"
        get = self.arm.get
        readbacks = iter((connection, changed))

        def read(resource_id, *args, **kwargs):
            return next(readbacks) if resource_id == CONNECTION else get(resource_id, *args, **kwargs)

        self.events.clear()
        with patch.object(self.arm, "get", side_effect=read):
            with self.assertRaisesRegex(AzureResponseError, "does not match --chaos-expected-endpoint"):
                self.run_install(install_options={"expected_endpoint": self.arm.endpoint})
        self.assertFalse(any(e[0] in ("create", "update", "arm-put") for e in self.events))

    def test_malformed_install_options_are_refused_before_mutation(self):
        for options in (
                {"expected_endpoint": "https://approved.test/"},
                {"expected_endpoint": "https://approved.test?"},
                {"expected_endpoint": "https://user@approved.test"},
                {"install_id": INSTALL_ID},
                {"expected_endpoint": self.arm.endpoint, "install_id": "not-a-uuid"},
                {"resume_install": True}):
            with self.subTest(options=options), self.assertRaises(InvalidArgumentValueError):
                self.run_install(install_options=options)
        self.assertEqual(self.events, [])

    def test_guarded_recovery_only_activates_the_owned_disabled_bootstrap(self):
        options = {"expected_endpoint": self.arm.endpoint, "install_id": INSTALL_ID}
        self.arm.lost_response = True
        with self.assertRaisesRegex(AzureResponseError, "connection response lost"):
            self.run_install(install_options=options)
        self.assertEqual(self.client.extension.configuration_settings[ChaosStudio.INSTALL_ID_KEY], INSTALL_ID)

        self.events.clear()
        with self.assertRaisesRegex(AzureResponseError, "requires --chaos-resume-install"):
            self.run_install()
        self.assertFalse(any(e[0] in ("create", "update", "arm-put", "arm-delete") for e in self.events))

        self.events.clear()
        final = self.run_install(install_options=dict(options, resume_install=True))
        self.assertEqual(final.configuration_settings["subscriber.enabled"], "true")
        self.assertEqual(final.configuration_settings["subscriber.serverEndpoint"], self.arm.endpoint)
        self.assertEqual(final.configuration_settings[ChaosStudio.INSTALL_ID_KEY], INSTALL_ID)
        self.assertEqual(sum(event[0] == "update" for event in self.events), 1)
        self.assertFalse(any(event[0] in ("create", "arm-delete") for event in self.events))

    def test_guarded_recovery_refuses_missing_foreign_or_unsettled_installs(self):
        options = {"expected_endpoint": self.arm.endpoint, "install_id": INSTALL_ID, "resume_install": True}
        with self.assertRaisesRegex(AzureResponseError, "No matching disabled extension"):
            self.run_install(install_options=options)
        self.assertFalse(any(e[0] in ("create", "update", "arm-put", "arm-delete") for e in self.events))

        self.arm.fail_connection = True
        with self.assertRaisesRegex(AzureResponseError, "grant publication failed"):
            self.run_install(install_options=dict(options, resume_install=False))
        self.arm.fail_connection = False
        bootstrap = self.client.extension
        for mismatch in ("marker", "id", "state", "enabled", "endpoint", "connection-endpoint"):
            with self.subTest(mismatch=mismatch):
                self.client.extension = copy.deepcopy(bootstrap)
                self.events.clear()
                settings = self.client.extension.configuration_settings
                if mismatch == "marker":
                    settings[ChaosStudio.INSTALL_ID_KEY] = "different"
                elif mismatch == "id":
                    self.client.extension.id += "-different"
                elif mismatch == "state":
                    self.client.extension.provisioning_state = "Updating"
                elif mismatch == "enabled":
                    settings["subscriber.enabled"] = "true"
                elif mismatch == "endpoint":
                    settings["subscriber.serverEndpoint"] = self.arm.endpoint
                else:
                    self.arm.resources[CONNECTION] = {"properties": {
                        "kind": ChaosStudio.CONNECTION_KIND, "targetResourceId": CLUSTER,
                        "principalId": PRINCIPAL, "tenantId": TENANT, "dataPlaneEndpoint": "https://different.test",
                    }}
                with self.assertRaises(AzureResponseError):
                    self.run_install(install_options=options)
                self.assertFalse(any(e[0] in ("create", "update", "arm-put", "arm-delete") for e in self.events))

    def test_guarded_create_rejects_auto_upgrade_before_connection_write(self):
        get = self.client.get

        def read(*args, **kwargs):
            result = get(*args, **kwargs)
            result.auto_upgrade_mode = AutoUpgradeMode.PATCH
            return result

        with patch.object(self.client, "get", side_effect=read), self.assertRaisesRegex(
                AzureResponseError, "auto-upgrade"):
            self.run_install(install_options={"expected_endpoint": self.arm.endpoint, "install_id": INSTALL_ID})
        self.assertNotIn(CONNECTION, self.arm.resources)
        self.assertFalse(any(e[0] == "update" for e in self.events))

    def test_guarded_resume_requires_both_upgrade_settings_to_be_off(self):
        options = {"expected_endpoint": self.arm.endpoint, "install_id": INSTALL_ID}
        self.arm.lost_response = True
        with self.assertRaisesRegex(AzureResponseError, "connection response lost"):
            self.run_install(install_options=options)
        resume = dict(options, resume_install=True)
        bootstrap = copy.deepcopy(self.client.extension)
        for mode in ("patch", "compatible", "unknown", ""):
            with self.subTest(mode=mode):
                self.client.extension = copy.deepcopy(bootstrap)
                self.client.extension.auto_upgrade_mode = mode
                self.events.clear()
                with self.assertRaisesRegex(AzureResponseError, "auto-upgrade"):
                    self.run_install(install_options=resume)
                self.assertFalse(any(e[0] in ("arm-put", "arm-delete", "create", "update") for e in self.events))
        for mode in (AutoUpgradeMode.NONE, "NONE", None):
            with self.subTest(mode=mode):
                self.client.extension = copy.deepcopy(bootstrap)
                self.client.extension.auto_upgrade_mode = mode
                result = self.run_install(install_options=resume)
                self.assertEqual(result.configuration_settings["subscriber.enabled"], "true")

    def test_guarded_install_accepts_equivalent_release_train_readback(self):
        options = {"expected_endpoint": self.arm.endpoint, "install_id": INSTALL_ID}
        for requested, stored in ((None, "Stable"), ("stable", None), ("dev", "DEV")):
            with self.subTest(requested=requested, stored=stored):
                self.reset_resources()
                get = self.client.get

                def read(*args, **kwargs):
                    result = get(*args, **kwargs)
                    result.release_train = stored
                    return result

                self.arm.lost_response = True
                with patch.object(self.client, "get", side_effect=read):
                    with self.assertRaisesRegex(AzureResponseError, "connection response lost"):
                        self.run_install(install_options=options, release_train=requested)
                    result = self.run_install(install_options=dict(options, resume_install=True),
                                              release_train=requested)
                self.assertEqual(result.configuration_settings["subscriber.enabled"], "true")
                self.assertEqual(sum(e[0] == "update" for e in self.events), 1)

    def test_guarded_resume_does_not_treat_an_omitted_train_as_a_wildcard(self):
        options = {"expected_endpoint": self.arm.endpoint, "install_id": INSTALL_ID}
        self.arm.lost_response = True
        with self.assertRaisesRegex(AzureResponseError, "connection response lost"):
            self.run_install(install_options=options, release_train="dev")
        self.events.clear()
        with self.assertRaisesRegex(AzureResponseError, "version or state conflicts"):
            self.run_install(install_options=dict(options, resume_install=True))
        self.assertFalse(any(e[0] in ("arm-put", "arm-delete", "create", "update") for e in self.events))

    def test_guarded_resume_requires_exact_workload_namespaces(self):
        options = {"expected_endpoint": self.arm.endpoint, "install_id": INSTALL_ID}
        settings = {"chaos-workspace-id": WORKSPACE, "experiments.targetNamespaces[0]": "checkout"}
        self.arm.lost_response = True
        with self.assertRaisesRegex(AzureResponseError, "connection response lost"):
            self.run_install(install_options=options, configuration_settings=settings)
        bootstrap = copy.deepcopy(self.client.extension)
        resume = dict(options, resume_install=True)
        for key, value in (("experiments.targetNamespaces[0]", None),
                           ("experiments.targetNamespaces[0]", "other"),
                           ("experiments.targetNamespaces[1]", "other")):
            with self.subTest(key=key, value=value):
                self.client.extension = copy.deepcopy(bootstrap)
                stored = self.client.extension.configuration_settings
                if value is None:
                    del stored[key]
                else:
                    stored[key] = value
                self.events.clear()
                with self.assertRaisesRegex(AzureResponseError, "setting"):
                    self.run_install(install_options=resume, configuration_settings=settings)
                self.assertFalse(any(e[0] in ("create", "update", "arm-put", "arm-delete") for e in self.events))
        self.client.extension = bootstrap
        final = self.run_install(install_options=resume, configuration_settings=settings)
        self.assertEqual(final.configuration_settings["subscriber.enabled"], "true")

    def test_guarded_activation_rejects_extra_namespace_on_readback(self):
        options = {"expected_endpoint": self.arm.endpoint, "install_id": INSTALL_ID}
        for change_on_get in (2, 3):
            with self.subTest(change_on_get=change_on_get):
                self.reset_resources()
                get = self.client.get

                def read(*args, **kwargs):
                    result = get(*args, **kwargs)
                    if sum(e[0] == "extension-get" for e in self.events) == change_on_get:
                        result.configuration_settings["experiments.targetNamespaces[1]"] = "other"
                    return result

                with patch.object(self.client, "get", side_effect=read), self.assertRaisesRegex(
                        AzureResponseError, "setting"):
                    self.run_install(install_options=options, configuration_settings={
                        "chaos-workspace-id": WORKSPACE, "experiments.targetNamespaces[0]": "checkout",
                    })
                self.assertFalse(any(e[0] == "update" for e in self.events))
                self.assertEqual(CONNECTION in self.arm.resources, change_on_get == 3)

    def test_guarded_recovery_gives_state_specific_guidance_without_retrying(self):
        options = {"expected_endpoint": self.arm.endpoint, "install_id": INSTALL_ID}
        self.run_install(install_options=options)
        for state, enabled, guidance in (("Failed", "false", "failed"), ("Canceled", "false", "canceled"),
                                         ("Failed", "true", "failed"), ("Updating", "true", "pending"),
                                         ("Succeeded", "true", "enabled")):
            with self.subTest(state=state, enabled=enabled):
                self.client.extension.provisioning_state = state
                self.client.extension.configuration_settings["subscriber.enabled"] = enabled
                self.events.clear()
                with self.assertRaises(AzureResponseError) as raised:
                    self.run_install(install_options=dict(options, resume_install=True))
                message = str(raised.exception)
                self.assertIn("az k8s-extension show", message)
                self.assertIn(guidance, message.lower())
                self.assertNotIn("rerun after correcting", message)
                self.assertFalse(any(e[0] in ("create", "update", "arm-put", "arm-delete") for e in self.events))

    def test_guarded_final_readback_rejects_extra_namespace(self):
        get = self.client.get

        def read(*args, **kwargs):
            result = get(*args, **kwargs)
            if sum(e[0] == "extension-get" for e in self.events) == 4:
                result.configuration_settings["experiments.targetNamespaces[1]"] = "other"
            return result

        with patch.object(self.client, "get", side_effect=read), self.assertRaisesRegex(
                AzureResponseError, r"experiments\.targetNamespaces\[1\]"):
            self.run_install(install_options={"expected_endpoint": self.arm.endpoint, "install_id": INSTALL_ID},
                             configuration_settings={"chaos-workspace-id": WORKSPACE,
                                                     "experiments.targetNamespaces[0]": "checkout"})

    def test_ordinary_rerun_keeps_subset_settings_comparison(self):
        settings = {"chaos-workspace-id": WORKSPACE, "experiments.targetNamespaces[0]": "checkout"}
        self.arm.lost_response = True
        with self.assertRaises(AzureResponseError):
            self.run_install(configuration_settings=settings)
        self.client.extension.configuration_settings["experiments.targetNamespaces[1]"] = "other"
        final = self.run_install(configuration_settings=settings)
        self.assertEqual(final.configuration_settings["subscriber.enabled"], "true")

    def test_guarded_update_and_ordinary_rerun_point_to_the_allowed_path(self):
        options = {"expected_endpoint": self.arm.endpoint, "install_id": INSTALL_ID}
        self.arm.lost_response = True
        with self.assertRaises(AzureResponseError):
            self.run_install(install_options=options)
        update = (self.cmd, "rg", "cluster", None, None, None, None, {}, {})
        with self.assertRaisesRegex(InvalidArgumentValueError, "--chaos-resume-install"):
            self.partner.Update(*update, self.client.extension)
        self.client.extension.provisioning_state = "Failed"
        with self.assertRaisesRegex(InvalidArgumentValueError, "ended in state 'failed'"):
            self.partner.Update(*update, self.client.extension)
        self.events.clear()
        with self.assertRaises(AzureResponseError) as raised:
            self.run_install()
        self.assertIn("ended in state 'failed'", str(raised.exception))
        self.assertIn("az k8s-extension show", str(raised.exception))
        self.assertFalse(any(e[0] in ("create", "update", "arm-put", "arm-delete") for e in self.events))
        self.client.extension.provisioning_state = "Succeeded"
        final = self.run_install(install_options=dict(options, resume_install=True))
        self.assertEqual(self.partner.Update(*update, final).configuration_settings["subscriber.enabled"], "true")

    def test_guarded_ineligible_states_never_advise_resume(self):
        options = {"expected_endpoint": self.arm.endpoint, "install_id": INSTALL_ID}
        self.arm.lost_response = True
        with self.assertRaises(AzureResponseError):
            self.run_install(install_options=options)
        bootstrap = copy.deepcopy(self.client.extension)
        self.arm.lost_response = False
        self.run_install(install_options=dict(options, resume_install=True))
        active = copy.deepcopy(self.client.extension)
        update = (self.cmd, "rg", "cluster", None, None, None, None, {}, {})
        for case, expected in (("endpoint", "subscriber.serverEndpoint"), ("auto-upgrade", "auto-upgrade"),
                               ("active", "already active"), ("failed", "ended in state 'failed'")):
            with self.subTest(case=case):
                self.client.extension = copy.deepcopy(active if case == "active" else bootstrap)
                if case == "endpoint":
                    self.client.extension.configuration_settings["subscriber.serverEndpoint"] = self.arm.endpoint
                elif case == "auto-upgrade":
                    self.client.extension.auto_upgrade_minor_version = True
                elif case == "failed":
                    self.client.extension.provisioning_state = "Failed"
                self.events.clear()
                for attempt in ({}, dict(options, resume_install=True)):
                    with self.assertRaises(AzureResponseError) as raised:
                        self.run_install(install_options=attempt)
                    message = str(raised.exception)
                    self.assertIn(expected, message)
                    for misleading in ("requires --chaos-resume-install", "retained", "rerun"):
                        self.assertNotIn(misleading, message)
                if case != "active":
                    with self.assertRaisesRegex(InvalidArgumentValueError, expected) as raised:
                        self.partner.Update(*update, self.client.extension)
                    self.assertNotIn("--chaos-resume-install", str(raised.exception))
                self.assertFalse(any(e[0] in ("create", "update", "arm-put", "arm-delete") for e in self.events))

    def test_guarded_no_wait_returns_after_activation_submission(self):
        options = {"expected_endpoint": self.arm.endpoint, "install_id": INSTALL_ID}
        self.assertIsInstance(self.run_install(no_wait=True, install_options=options), Poller)
        self.assertEqual([e[0] for e in self.events if e[0] in ("update", "no-poll")], ["update", "no-poll"])
        self.assertNotIn(("wait", "activation"), self.events)
        self.events.clear()
        with self.assertRaisesRegex(AzureResponseError, "pending"):
            self.run_install(install_options=dict(options, resume_install=True))
        self.assertFalse(any(e[0] in ("create", "update", "arm-put", "arm-delete") for e in self.events))

    def test_failed_explicit_resume_reports_the_cause_without_add_flag_advice(self):
        options = {"expected_endpoint": self.arm.endpoint, "install_id": INSTALL_ID}
        self.arm.lost_response = True
        with self.assertRaises(AzureResponseError) as first:
            self.run_install(install_options=options)
        self.assertIn("add --chaos-resume-install", str(first.exception))
        conflict = AzureResponseError("Failed to PUT Chaos Studio workspace connection: (Conflict) connection conflict")
        conflict.status_code = 409
        self.events.clear()
        with patch.object(self.arm, "put", side_effect=conflict) as put, \
                self.assertRaises(AzureResponseError) as raised:
            self.run_install(install_options=dict(options, resume_install=True))
        put.assert_called_once()
        self.assertEqual(put.call_args.args[0], CONNECTION)
        self.assertIs(raised.exception.__cause__, conflict)
        message = str(raised.exception)
        for expected in ("Chaos connection failed", "(Conflict) connection conflict", "az k8s-extension show",
                         "before any further retry"):
            self.assertIn(expected, message)
        self.assertNotIn("add --chaos-resume-install", message)
        self.assertFalse(any(e[0] in ("create", "update", "arm-delete") for e in self.events))
        self.assertEqual(self.client.extension.configuration_settings["subscriber.enabled"], "false")

    def test_guarded_activation_rechecks_install_ownership_after_connection_write(self):
        put = self.arm.put

        def replace_owner(resource_id, *args):
            response = put(resource_id, *args)
            if resource_id == CONNECTION:
                self.client.extension.configuration_settings[ChaosStudio.INSTALL_ID_KEY] = "different"
            return response

        with patch.object(self.arm, "put", side_effect=replace_owner):
            with self.assertRaisesRegex(AzureResponseError, "guarded install ownership does not match"):
                self.run_install(install_options={"expected_endpoint": self.arm.endpoint, "install_id": INSTALL_ID})
        self.assertFalse(any(event[0] in ("update", "arm-delete") for event in self.events))

    def test_create_command_forwards_guard_only_to_chaos_studio(self):
        args = dict(
            cmd=self.cmd, client=self.client, resource_group_name="rg", cluster_name="cluster",
            name="chaos", cluster_type="managedClusters", version="0.1.6",
            configuration_settings=[{"chaos-workspace-id": WORKSPACE}],
            chaos_expected_endpoint=self.arm.endpoint, chaos_install_id=INSTALL_ID,
        )
        with patch.object(custom, "ExtensionFactory", return_value=self.partner) as factory:
            with self.assertRaisesRegex(InvalidArgumentValueError, "require Microsoft.ChaosStudio"):
                custom.create_k8s_extension(extension_type="Microsoft.Flux", **args)
            factory.assert_not_called()
            with patch.object(custom, "validate_cc_registration"):
                final = custom.create_k8s_extension(extension_type="Microsoft.ChaosStudio", **args)
        self.assertEqual(final.configuration_settings[ChaosStudio.INSTALL_ID_KEY], INSTALL_ID)
        self.assertEqual(final.configuration_settings["subscriber.serverEndpoint"], self.arm.endpoint)

    def registered(self, *versions):
        self.versions.return_value = [SimpleNamespace(properties=SimpleNamespace(version=v)) for v in versions]

    def test_unregistered_version_rejected_before_writes(self):
        self.registered("0.1.6")
        with self.assertRaisesRegex(AzureResponseError, "not registered"):
            self.run_install(version="0.1.3")
        self.assertFalse(any(e[0] in ("create", "update", "arm-put") for e in self.events))

    def test_omitted_version_resolves_to_latest_registered(self):
        self.registered("0.2.10")
        extension = self.prepare()
        self.assertEqual(extension.version, "0.2.10")
        self.assertIsNone(extension.release_train)
        self.assertFalse(extension.auto_upgrade_minor_version)
        self.versions.assert_called_with("rg", "Microsoft.ContainerService", "managedClusters", "cluster",
                                         "Microsoft.ChaosStudio", release_train=None, show_latest=True)
        self.registered()
        with self.assertRaisesRegex(InvalidArgumentValueError, "No Microsoft.ChaosStudio version"):
            self.prepare()

    def test_create_update_delete_at_registered_non_pinned_version(self):
        self.registered("0.1.6", "0.2.0", "0.3.0")
        result = self.run_install(version="0.2.0")
        self.assertEqual(result.version, "0.2.0")
        create = next(e[1] for e in self.events if e[0] == "create")
        self.assertEqual(create.version, "0.2.0")
        update = self.partner.Update(self.cmd, "rg", "cluster", None, None, None, "0.3.0",
                                     {}, {}, self.client.extension)
        self.assertEqual(update.version, "0.3.0")
        update = self.partner.Update(self.cmd, "rg", "cluster", None, None, None, None,
                                     {}, {}, self.client.extension)
        self.assertEqual(update.version, "0.2.0")
        self.events.clear()
        with patch("azext_k8s_extension.partner_extensions.DefaultExtension.DefaultExtension.Delete"):
            self.partner.Delete(self.cmd, self.client, "rg", "cluster", "chaos",
                                "managedClusters", "Microsoft.ContainerService", True)
        self.assertIn(("arm-delete", CONNECTION), [e[0:2] for e in self.events])

    def test_resume_rejects_version_mismatch(self):
        self.registered("0.2.0", "0.3.0")
        self.client.fail_after_create = True
        with self.assertRaises(AzureResponseError):
            self.run_install(version="0.2.0")
        self.events.clear()
        with self.assertRaisesRegex(AzureResponseError, "version or state conflicts"):
            self.run_install(version="0.3.0")
        self.assertFalse(any(e[0] in ("create", "update", "arm-put") for e in self.events))

    def test_customer_cannot_override_stage_identity_or_endpoint(self):
        for key in ChaosStudio.MANAGED_KEYS:
            with self.subTest(key=key), self.assertRaises(InvalidArgumentValueError):
                self.prepare(configuration_settings={"chaos-workspace-id": WORKSPACE, key: "override"})

    def test_prerequisite_failure_precedes_writes(self):
        self.arm.resources[CLUSTER]["properties"]["aadProfile"]["enableAzureRBAC"] = False
        with self.assertRaisesRegex(AzureResponseError, "Azure RBAC"):
            self.run_install()
        self.assertFalse(any(e[0] in ("create", "update", "arm-put") for e in self.events))

    def test_delete_only_owned_connection_and_workspace_permissions(self):
        self.run_install()
        self.events.clear()
        with patch("azext_k8s_extension.partner_extensions.DefaultExtension.DefaultExtension.Delete"):
            self.partner.Delete(self.cmd, self.client, "rg", "cluster", "chaos",
                                "managedClusters", "Microsoft.ContainerService", True)
        deletes = [e[1] for e in self.events if e[0] == "arm-delete"]
        self.assertEqual(deletes[0], CONNECTION)
        self.assertEqual(len(deletes), 2)
        self.assertIn("roleAssignments", deletes[1])

    SAFEGUARDS = CLUSTER + "/providers/Microsoft.ContainerService/deploymentSafeguards/default"

    def set_safeguards(self, level, excluded=None, system_excluded=None):
        properties = {"level": level}
        if excluded is not None:
            properties["excludedNamespaces"] = excluded
        if system_excluded is not None:
            properties["systemExcludedNamespaces"] = system_excluded
        self.arm.resources[self.SAFEGUARDS] = {"properties": properties}

    def daemon_settings(self):
        create = next(e[1] for e in self.events if e[0] == "create")
        update = next(e[1] for e in self.events if e[0] == "update")
        return (create.configuration_settings["chaosDaemon.enabled"],
                update.configuration_settings["chaosDaemon.enabled"])

    def test_safeguards_enforce_without_exclusion_skips_daemon_before_bootstrap(self):
        self.set_safeguards("Enforce", excluded=["other"], system_excluded=["kube-system"])
        with patch(PREFIX + "logger") as log:
            result = self.run_install()
        self.assertEqual(self.daemon_settings(), ("false", "false"))
        self.assertEqual(result.configuration_settings["chaosDaemon.enabled"], "false")
        events = [e[0:2] for e in self.events]
        self.assertLess(events.index(("arm-get", self.SAFEGUARDS)),
                        next(i for i, e in enumerate(self.events) if e[0] == "create"))
        call = log.warning.call_args_list[0]
        warning = call.args[0] % call.args[1:]
        for text in ("'chaos-infrastructure'", "PodNetworkLatency and PodNetworkLoss",
                     "PodDelete, PodCpuHog and PodMemoryHog still work", "az k8s-extension update"):
            self.assertIn(text, warning)

    def test_safeguards_exclusion_or_warn_or_absent_keeps_daemon(self):
        cases = {
            "customer exclusion": dict(level="Enforce", excluded=["chaos-infrastructure"]),
            "system exclusion": dict(level="Enforce", system_excluded=["chaos-infrastructure"]),
            "warn": dict(level="Warn"),
            "not configured": None,
        }
        for name, safeguards in cases.items():
            with self.subTest(name):
                self.reset_resources()
                if safeguards:
                    self.set_safeguards(**safeguards)
                self.run_install()
                self.assertEqual(self.daemon_settings(), ("true", "true"))

    def test_safeguards_uses_custom_release_namespace(self):
        self.set_safeguards("Enforce", excluded=["chaos-infrastructure"])
        self.run_install(release_namespace="custom-chaos")
        self.assertEqual(self.daemon_settings(), ("false", "false"))
        self.reset_resources()
        self.set_safeguards("Enforce", excluded=["custom-chaos"])
        self.run_install(release_namespace="custom-chaos")
        self.assertEqual(self.daemon_settings(), ("true", "true"))

    def test_safeguards_read_failure_or_malformed_response_fails_before_writes(self):
        cases = {
            "forbidden": None,
            "unknown level": {"properties": {"level": "Audit"}},
            "missing properties": {},
            "malformed exclusions": {"properties": {"level": "Enforce", "excludedNamespaces": "chaos-infrastructure"}},
        }
        for name, body in cases.items():
            with self.subTest(name):
                self.reset_resources()
                if body is None:
                    self.arm.fail_reads.add(self.SAFEGUARDS)
                else:
                    self.arm.resources[self.SAFEGUARDS] = body
                with self.assertRaises(AzureResponseError):
                    self.run_install()
                self.assertFalse(any(e[0] in ("create", "update", "arm-put") for e in self.events))

    def test_safeguards_forbidden_names_required_permission(self):
        self.arm.fail_reads.add(self.SAFEGUARDS)
        with self.assertRaises(AzureResponseError) as raised:
            self.run_install()
        self.assertIn("Microsoft.ContainerService/deploymentSafeguards/read", str(raised.exception))
        self.assertIn("Reader", str(raised.exception))

    def test_safeguards_daemon_setting_cannot_be_overridden(self):
        for value in ("true", "false"):
            with self.subTest(value=value), self.assertRaises(InvalidArgumentValueError):
                self.prepare(configuration_settings={"chaos-workspace-id": WORKSPACE, "chaosDaemon.enabled": value})
        self.set_safeguards("Enforce")
        self.run_install()
        with self.assertRaises(InvalidArgumentValueError):
            self.partner.Update(self.cmd, "rg", "cluster", None, None, None, None,
                                {"chaosDaemon.enabled": "true"}, {}, self.client.extension)

    def test_safeguards_update_reevaluates_and_recovers(self):
        self.set_safeguards("Enforce")
        self.run_install()
        self.assertEqual(self.client.extension.configuration_settings["chaosDaemon.enabled"], "false")
        self.set_safeguards("Enforce", excluded=["chaos-infrastructure"])
        update = self.partner.Update(self.cmd, "rg", "cluster", None, None, None, None,
                                     {}, {}, self.client.extension)
        self.assertEqual(update.configuration_settings["chaosDaemon.enabled"], "true")
        self.client.extension.configuration_settings = dict(update.configuration_settings)
        self.set_safeguards("Enforce")
        update = self.partner.Update(self.cmd, "rg", "cluster", None, None, None, None,
                                     {}, {}, self.client.extension)
        self.assertEqual(update.configuration_settings["chaosDaemon.enabled"], "false")
        del self.arm.resources[self.SAFEGUARDS]
        update = self.partner.Update(self.cmd, "rg", "cluster", None, None, None, None,
                                     {}, {}, self.client.extension)
        self.assertEqual(update.configuration_settings["chaosDaemon.enabled"], "true")

    def test_workspace_identity_variants(self):
        self.assertEqual(ChaosStudio._workspace_principal_id(
            {"identity": {"type": "SystemAssigned", "principalId": PRINCIPAL}}), PRINCIPAL)
        with self.assertRaises(InvalidArgumentValueError):
            ChaosStudio._workspace_principal_id({"identity": {"type": "UserAssigned", "userAssignedIdentities": {}}})

    def test_connection_name_is_canonical(self):
        self.assertEqual(ChaosStudio._recommended_connection_name(WORKSPACE, CLUSTER),
                         ChaosStudio._recommended_connection_name(WORKSPACE.upper() + "/", CLUSTER.upper()))


if __name__ == "__main__":
    unittest.main()
