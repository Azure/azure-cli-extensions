# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import json
import unittest
from argparse import ArgumentParser
from contextlib import contextmanager
from unittest.mock import Mock

from knack.cli import CLI
from knack.parser import CLICommandParser

from azure.cli.core.aaz import AAZUndefined

from azext_documentdb import DocumentdbCommandsLoader
from azext_documentdb.aaz.latest.documentdb.mongocluster import Create, List, Show, Update
from azext_documentdb.aaz.latest.documentdb.mongocluster.identity import Assign, Remove
from azext_documentdb.aaz.latest.documentdb.mongocluster.replica import List as ReplicaList
from azext_documentdb.custom import MongoClusterCreate, MongoClusterUpdate, ReplicaCreate, ResetPassword, Restore
from azext_documentdb.tests.latest.test_stable_api import AAZRequestTestMixin


class ServiceManagedFailoverTest(AAZRequestTestMixin, unittest.TestCase):

    _MODES = (None, "Enabled", "Disabled", "FutureServiceMode")
    _FAILOVER_OPTIONS = ("--service-managed-failover-mode", "--failover-mode")

    @contextmanager
    def _fresh_argument_schemas(self):
        missing = object()
        cached = [
            (command_type, name, command_type.__dict__.get(name, missing))
            for command_type in (Create, Update, MongoClusterCreate, MongoClusterUpdate,
                                 Restore, ReplicaCreate, ResetPassword)
            for name in ("_arguments_schema", "_args_schema")
        ]
        try:
            for command_type, name, value in cached:
                # Do not add a missing local cache: that would hide the inheritance regression.
                if value is not missing:
                    setattr(command_type, name, None)
            yield
        finally:
            for command_type, name, value in cached:
                if value is not missing:
                    setattr(command_type, name, value)
                elif name in command_type.__dict__:
                    delattr(command_type, name)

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

    def test_replica_list_preserves_identity_when_properties_are_omitted(self):
        resource = {
            "id": self._CLUSTER_ID,
            "name": "test-cluster",
            "location": "eastus2",
        }
        command = self._create_command(ReplicaList, source_cluster="test-cluster")

        requests, _ = self._execute_requests(command, [(200, {"value": [resource]})])
        items, next_link = command._output()

        self._assert_request(requests[0], "GET", self._CLUSTER_ID + "/replicas")
        self.assertEqual(AAZUndefined, next_link)
        self.assertEqual(1, len(items))
        self.assertEqual(self._CLUSTER_ID, items[0]["id"])
        self.assertEqual("test-cluster", items[0]["name"])
        self.assertNotIn("properties", items[0])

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

    def test_registered_aliases_serialize_identically_after_generated_schemas_are_cached(self):
        for public_cache in (False, True):
            with self.subTest(public_cache=public_cache), self._fresh_argument_schemas():
                for generated in (Create, Update):
                    if public_cache:
                        generated.get_arguments_schema()
                    else:
                        generated._build_arguments_schema()

                cli_ctx = Mock(spec=CLI, enable_color=False, cloud=Mock(profile="latest"))
                commands = DocumentdbCommandsLoader(cli_ctx=cli_ctx).load_command_table(None)
                cases = (
                    ("documentdb mongocluster create", MongoClusterCreate, {
                        "cluster_name": "test-cluster", "location": "eastus2",
                        "admin_user": "testadmin", "admin_password": "unit-test-password", "tier": "M30",
                        "storage_size": 128, "shard_count": 1, "high_availability": "Disabled",
                    }),
                    ("documentdb mongocluster update", MongoClusterUpdate, {
                        "cluster_name": "test-cluster", "tags": {"owner": "after"},
                    }),
                )
                for name, command_type, arguments in cases:
                    registered = commands[name]
                    self.assertIsInstance(registered, command_type)
                    registered.load_arguments()
                    parser = ArgumentParser()
                    CLICommandParser._add_argument(
                        parser, registered.arguments["service_managed_failover_mode"],
                    )
                    for mode in self._MODES:
                        payloads = []
                        options = (None,) if mode is None else self._FAILOVER_OPTIONS
                        for option in options:
                            with self.subTest(command=name, mode=mode, option=option):
                                parsed = vars(parser.parse_args([] if option is None else [option, mode]))
                                command = self._create_command(type(registered), **arguments, **parsed)
                                initial = self._cluster(None) if command_type is MongoClusterUpdate else None

                                request, client = self._send_request(command, initial_resource=initial)

                                if command_type is MongoClusterUpdate:
                                    self._assert_update_requests(client)
                                else:
                                    self._assert_request(request, "PUT", self._CLUSTER_ID)
                                payload = json.loads(request.body)
                                self._assert_failover(payload["properties"], mode)
                                payloads.append(payload)
                        if mode is not None:
                            self.assertEqual(payloads[0], payloads[1])

                for generated in (Create, Update):
                    self.assertEqual(
                        ["--service-managed-failover-mode"],
                        generated.get_arguments_schema().service_managed_failover_mode._options,
                    )

    def test_derived_create_parsers_do_not_expose_either_failover_option(self):
        with self._fresh_argument_schemas():
            Create.get_arguments_schema()
            Update.get_arguments_schema()
            cli_ctx = Mock(spec=CLI, enable_color=False, cloud=Mock(profile="latest"))
            commands = DocumentdbCommandsLoader(cli_ctx=cli_ctx).load_command_table(None)
            cases = (
                ("documentdb mongocluster restore", ["--restore-time", "2026-06-30T10:00:00Z"]),
                ("documentdb mongocluster replica create", []),
            )
            for name, extra_args in cases:
                command = commands[name]
                command.load_arguments()
                parser = ArgumentParser()
                for argument in command.arguments.values():
                    CLICommandParser._add_argument(parser, argument)
                base_args = [
                    "-n", "test-cluster", "-g", "test-rg", "--location", "eastus2",
                    "--source-cluster", self._SOURCE_ID,
                ] + extra_args
                for option in self._FAILOVER_OPTIONS:
                    with self.subTest(command=name, option=option):
                        _, unknown = parser.parse_known_args(base_args + [option, "Enabled"])
                        self.assertEqual([option, "Enabled"], unknown)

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
                        previews.add((name, frozenset(argument.options_list)))
                    if set(self._FAILOVER_OPTIONS).intersection(argument.options_list):
                        found.add(name)
                        self.assertEqual(set(self._FAILOVER_OPTIONS), set(argument.options_list))
                        self.assertFalse(settings.get("required", False))
                        self.assertEqual(AAZUndefined, settings.get("default", AAZUndefined))
                        self.assertIsNotNone(argument.preview_info)

        self.assertEqual(expected, found)
        self.assertEqual({
            (name, frozenset(self._FAILOVER_OPTIONS)) for name in expected
        }, previews)
        for name, group in loader.command_group_table.items():
            with self.subTest(group=name):
                self.assertIsNone(group.AZ_PREVIEW_INFO)
                self.assertIsNone(group.AZ_EXPERIMENTAL_INFO)


if __name__ == "__main__":
    unittest.main()
