# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import json
import unittest
from unittest.mock import Mock

from knack.cli import CLI

from azure.cli.core.aaz import AAZUndefined

from azext_documentdb import DocumentdbCommandsLoader
from azext_documentdb.aaz.latest.documentdb.mongocluster import Create, List, Show, Update
from azext_documentdb.aaz.latest.documentdb.mongocluster.identity import Assign, Remove
from azext_documentdb.aaz.latest.documentdb.mongocluster.replica import List as ReplicaList
from azext_documentdb.tests.latest.test_stable_api import AAZRequestTestMixin


class ServiceManagedFailoverTest(AAZRequestTestMixin, unittest.TestCase):

    _MODES = (None, "Enabled", "Disabled", "FutureServiceMode")

    def _cluster(self, mode):
        resource = {
            "id": self._CLUSTER_ID,
            "name": "test-cluster",
            "type": "Microsoft.DocumentDB/mongoClusters",
            "location": "eastus2",
            "tags": {"owner": "before", "obsolete": "remove-me"},
            "properties": {
                "provisioningState": "Succeeded",
                "compute": {"tier": "M30"},
                "storage": {"sizeGb": 128, "type": "PremiumSSD"},
                "previewFeatures": ["GeoReplicas"],
            },
        }
        if mode is not None:
            resource["properties"]["serviceManagedFailover"] = {"mode": mode}
        return resource

    def _assert_failover(self, properties, mode):
        if mode is None:
            self.assertNotIn("serviceManagedFailover", properties)
        else:
            self.assertEqual({"mode": mode}, properties["serviceManagedFailover"])

    def _assert_update_requests(self, client, method="PATCH"):
        requests = [call.kwargs["request"] for call in client.send_request.call_args_list]
        self.assertEqual(2, len(requests))
        self._assert_request(requests[0], "GET", self._CLUSTER_ID)
        self._assert_request(requests[1], method, self._CLUSTER_ID)

    def test_create_omits_unspecified_mode_and_serializes_known_and_future_strings(self):
        for mode in self._MODES:
            with self.subTest(mode=mode):
                arguments = {} if mode is None else {"service_managed_failover_mode": mode}
                command = self._create_command(
                    Create, cluster_name="test-cluster", location="eastus2",
                    admin_user="testadmin", admin_password="unit-test-password", tier="M30",
                    storage_size=128, shard_count=1, high_availability="Disabled", **arguments,
                )

                request, _ = self._send_request(command)

                self._assert_request(request, "PUT", self._CLUSTER_ID)
                properties = {
                    "administrator": {"userName": "testadmin", "password": "unit-test-password"},
                    "compute": {"tier": "M30"},
                    "storage": {"sizeGb": 128},
                    "sharding": {"shardCount": 1},
                    "highAvailability": {"targetMode": "Disabled"},
                }
                if mode is not None:
                    properties["serviceManagedFailover"] = {"mode": mode}
                self.assertEqual({
                    "location": "eastus2", "properties": properties,
                }, json.loads(request.body))

    def test_update_sets_known_and_future_modes_without_changing_other_properties(self):
        for mode in self._MODES[1:]:
            with self.subTest(mode=mode):
                command = self._create_command(
                    Update, cluster_name="test-cluster", service_managed_failover_mode=mode,
                )

                request, client = self._send_request(
                    command, initial_resource=self._cluster("PreviousFutureMode"),
                )

                self._assert_update_requests(client)
                expected = self._cluster(mode)
                expected["properties"].pop("provisioningState")
                self.assertEqual({
                    key: expected[key] for key in ("location", "tags", "properties")
                }, json.loads(request.body))

    def test_unrelated_typed_and_generic_updates_preserve_omission_and_open_modes(self):
        for mode in self._MODES:
            for generic in (False, True):
                with self.subTest(mode=mode, generic=generic):
                    arguments = {
                        "generic_update_args": {"actions": [
                            ("set", ["tags.owner=after", "properties.compute.tier=M40"]),
                            ("add", ["properties.previewFeatures", "FuturePreviewFeature"]),
                            ("remove", ["tags.obsolete"]),
                        ]},
                    } if generic else {
                        "tags": {"owner": "after"}, "tier": "M40",
                        "preview_features": ["GeoReplicas", "FuturePreviewFeature"],
                    }
                    command = self._create_command(
                        Update, cluster_name="test-cluster", **arguments,
                    )

                    request, client = self._send_request(command, initial_resource=self._cluster(mode))

                    self._assert_update_requests(client)
                    payload = json.loads(request.body)
                    expected = self._cluster(mode)
                    expected["properties"].pop("provisioningState")
                    expected["properties"]["compute"]["tier"] = "M40"
                    expected["properties"]["previewFeatures"].append("FuturePreviewFeature")
                    self.assertEqual({
                        "location": "eastus2", "tags": {"owner": "after"},
                        "properties": expected["properties"],
                    }, payload)
                    self._assert_failover(payload["properties"], mode)

    def test_show_list_and_replica_output_retain_omission_and_open_modes(self):
        cases = (
            (Show, {"cluster_name": "test-cluster"}, self._CLUSTER_ID),
            (List, {}, self._RESOURCE_GROUP_ID + "/providers/Microsoft.DocumentDB/mongoClusters"),
            (List, {"resource_group": None},
             "/subscriptions/" + self._SUBSCRIPTION_ID + "/providers/Microsoft.DocumentDB/mongoClusters"),
            (ReplicaList, {"source_cluster": "test-cluster"}, self._CLUSTER_ID + "/replicas"),
        )
        for mode in self._MODES:
            for command_type, arguments, path in cases:
                with self.subTest(mode=mode, command=command_type.AZ_NAME, path=path):
                    resource = self._cluster(mode)
                    response = resource if command_type is Show else {"value": [resource]}
                    command = self._create_command(command_type, **arguments)

                    requests, _ = self._execute_requests(command, [(200, response)])
                    output = command._output()

                    self._assert_request(requests[0], "GET", path)
                    if command_type is not Show:
                        items, next_link = output
                        self.assertEqual(AAZUndefined, next_link)
                        self.assertEqual(1, len(items))
                        output = items[0]
                    self.assertEqual(self._CLUSTER_ID, output["id"])
                    self.assertEqual("test-cluster", output["name"])
                    self._assert_failover(output["properties"], mode)

    def test_identity_get_put_preserves_omission_and_open_modes(self):
        other_identity = self._IDENTITY_ID + "-other"
        for mode in self._MODES:
            for command_type in (Assign, Remove):
                with self.subTest(mode=mode, command=command_type.AZ_NAME):
                    initial = self._cluster(mode)
                    identities = {
                        self._IDENTITY_ID if command_type is Remove else other_identity: {},
                    }
                    initial["identity"] = {
                        "type": "UserAssigned", "userAssignedIdentities": identities,
                    }
                    command = self._create_command(
                        command_type, cluster_name="test-cluster",
                        mi_user_assigned=[self._IDENTITY_ID],
                    )

                    request, client = self._send_request(command, initial_resource=initial)

                    self._assert_update_requests(client, method="PUT")
                    expected_identity = {"type": "None"} if command_type is Remove else {
                        "type": "UserAssigned",
                        "userAssignedIdentities": {other_identity: {}, self._IDENTITY_ID: {}},
                    }
                    expected_properties = self._cluster(mode)["properties"]
                    expected_properties.pop("provisioningState")
                    self.assertEqual({
                        "identity": expected_identity,
                        "location": "eastus2",
                        "tags": initial["tags"],
                        "properties": expected_properties,
                    }, json.loads(request.body))

    def test_only_create_update_register_preview_failover_input_and_commands_stay_stable(self):
        cli_ctx = Mock(spec=CLI, enable_color=False, cloud=Mock(profile="latest"))
        loader = DocumentdbCommandsLoader(cli_ctx=cli_ctx)
        commands = loader.load_command_table(None)
        expected = {"documentdb mongocluster create", "documentdb mongocluster update"}
        found = set()
        previews = set()
        self.assertTrue(expected.issubset(commands))
        for name, command in commands.items():
            with self.subTest(command=name):
                self.assertIsNone(command.preview_info)
                self.assertIsNone(command.experimental_info)
                command.load_arguments()
                for argument in command.arguments.values():
                    settings = argument.type.settings
                    if settings.get("preview_info") is not None:
                        previews.add((name, tuple(argument.options_list)))
                    if "--service-managed-failover-mode" in argument.options_list:
                        found.add(name)
                        self.assertFalse(settings.get("required", False))
                        self.assertEqual(AAZUndefined, settings.get("default", AAZUndefined))
                        self.assertIsNotNone(argument.preview_info)

        self.assertEqual(expected, found)
        self.assertEqual({
            (name, ("--service-managed-failover-mode",)) for name in expected
        }, previews)
        for name, group in loader.command_group_table.items():
            with self.subTest(group=name):
                self.assertIsNone(group.AZ_PREVIEW_INFO)
                self.assertIsNone(group.AZ_EXPERIMENTAL_INFO)


if __name__ == "__main__":
    unittest.main()
