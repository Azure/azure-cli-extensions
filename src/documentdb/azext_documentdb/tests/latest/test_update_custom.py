# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import argparse
import copy
import unittest
from unittest.mock import Mock, patch

from azure.core.pipeline.policies import ContentDecodePolicy
from azure.cli.core import get_default_cli
from azure.cli.core.aaz._command_ctx import AAZCommandCtx

from azext_documentdb import DocumentdbCommandsLoader
from azext_documentdb.aaz.latest.documentdb.mongocluster import Create, Update as GeneratedUpdate
from azext_documentdb.custom import ResetPassword, Restore, Update


class UpdateTest(unittest.TestCase):

    _COMMAND = "documentdb mongocluster update"
    _LATEST_DEFAULT = "Defaults to the latest available version if not specified."
    _SUBSCRIPTION_ID = "00000000-0000-0000-0000-000000000000"
    _CLASSES = (Create, GeneratedUpdate, Update, ResetPassword, Restore)

    def setUp(self):
        # Reset both levels of caches, even if another test built the base first.
        # Restore their original ownership/values afterward to isolate this suite.
        for command_type in self._CLASSES:
            for name in ("_arguments_schema", "_args_schema"):
                original = command_type.__dict__.get(name)
                owned = name in command_type.__dict__
                self.addCleanup(self._restore_cache, command_type, name, owned, original)
                setattr(command_type, name, None)
        self.cli_ctx = get_default_cli()

    @staticmethod
    def _restore_cache(command_type, name, owned, original):
        if owned:
            setattr(command_type, name, original)
        else:
            delattr(command_type, name)

    def _command_table(self):
        loader = DocumentdbCommandsLoader(cli_ctx=self.cli_ctx)
        return loader.load_command_table(["documentdb", "mongocluster", "update"])

    def test_registered_update_help_and_release_stage(self):
        command = self._command_table()[self._COMMAND]
        self.assertIsInstance(command, Update)
        self.assertIs(command.AZ_PREVIEW_INFO, GeneratedUpdate.AZ_PREVIEW_INFO)
        self.assertIs(command.AZ_EXPERIMENTAL_INFO, GeneratedUpdate.AZ_EXPERIMENTAL_INFO)
        self.assertEqual(command._aaz_info, GeneratedUpdate._aaz_info)
        self.assertEqual(command.AZ_SUPPORT_GENERIC_UPDATE, GeneratedUpdate.AZ_SUPPORT_GENERIC_UPDATE)
        self.assertEqual(command.AZ_SUPPORT_NO_WAIT, GeneratedUpdate.AZ_SUPPORT_NO_WAIT)
        # Use the actual parser argument adapter, not a copied string/schema.
        argument = dict(command._cli_arguments_loader())["server_version"]
        help_text = argument.type.settings["help"]
        self.assertNotIn(self._LATEST_DEFAULT, help_text)
        for text in (
                "leaves the current version unchanged", "--set", "--remove",
                "lower version requests a downgrade", "does not validate",
                "service owner"):
            self.assertIn(text, help_text)
        self.assertEqual([{
            "name": "Update compute tier without requesting a server-version change.",
            "text": "az documentdb mongocluster update -n MyCluster -g MyResourceGroup --tier M40",
        }], command.help["examples"])

    def test_create_retains_latest_default_help(self):
        argument = dict(Create(cli_ctx=self.cli_ctx)._cli_arguments_loader())["server_version"]
        self.assertIn(self._LATEST_DEFAULT, argument.type.settings["help"])

    def _assert_schema_isolation(self, order):
        schemas = {command_type: command_type.get_arguments_schema() for command_type in order}
        self.assertEqual(len(schemas), len({id(schema) for schema in schemas.values()}))
        self.assertIn(self._LATEST_DEFAULT, schemas[Create].server_version._help["short-summary"])
        self.assertIn(self._LATEST_DEFAULT, schemas[GeneratedUpdate].server_version._help["short-summary"])
        self.assertNotIn(self._LATEST_DEFAULT, schemas[Update].server_version._help["short-summary"])
        for command_type in (Create, GeneratedUpdate, Update):
            self.assertTrue(schemas[command_type].server_version._registered)
            self.assertTrue(schemas[command_type].tier._registered)
        for command_type in (ResetPassword, Restore):
            self.assertFalse(schemas[command_type].server_version._registered)
            self.assertFalse(schemas[command_type].tier._registered)
        reset_args = dict(ResetPassword(cli_ctx=self.cli_ctx)._cli_arguments_loader())
        self.assertEqual({"cluster_name", "resource_group", "admin_password", "no_wait"}, set(reset_args))
        self.assertTrue(schemas[ResetPassword].admin_password._required)
        self.assertFalse(schemas[Update].admin_password._required)
        self.assertEqual(["--admin-password", "--password", "-p"], schemas[ResetPassword].admin_password._options)
        self.assertEqual(["-p", "--password", "--admin-password"], schemas[Update].admin_password._options)
        self.assertEqual(["NativeAuth"], schemas[Restore].auth_allowed_modes.Element.enum.to_choices())
        self.assertCountEqual(
            ["NativeAuth", "MicrosoftEntraID"], schemas[Update].auth_allowed_modes.Element.enum.to_choices())

    def test_schema_isolation_base_first(self):
        self._assert_schema_isolation(self._CLASSES)

    def test_schema_isolation_custom_first(self):
        self._assert_schema_isolation(tuple(reversed(self._CLASSES)))

    def test_update_schema_changes_only_help(self):
        # Comparing real CLI argument settings covers defaults, requiredness,
        # validators, registration and generic update options without freezing
        # unrelated generated schema details.
        base = dict(GeneratedUpdate(cli_ctx=self.cli_ctx)._cli_arguments_loader())
        custom = dict(Update(cli_ctx=self.cli_ctx)._cli_arguments_loader())
        self.assertEqual(set(base), set(custom))
        for name in base:
            expected = base[name].type.settings.copy()
            actual = custom[name].type.settings.copy()
            if name == "server_version":
                expected.pop("help")
                actual.pop("help")
            # AAZ actions have independently constructed schema objects; compare
            # their types while checking all other argument settings directly.
            expected_action = expected.pop("action")
            actual_action = actual.pop("action")
            self.assertEqual(expected_action.__mro__[1:], actual_action.__mro__[1:])
            for settings in (expected, actual):
                if "local_context_attribute" in settings:
                    settings["local_context_attribute"] = vars(settings["local_context_attribute"])
            self.assertEqual(expected, actual, name)
        for name in ("_handler", "_execute_operations", "MongoClustersGet", "MongoClustersUpdate",
                     "InstanceUpdateByJson", "InstanceUpdateByGeneric", "pre_operations"):
            self.assertIs(getattr(Update, name), getattr(GeneratedUpdate, name))

    def _run_update(self, **overrides):
        command = self._command_table()[self._COMMAND]
        generic_options = overrides.pop("generic_options", [])
        parser = argparse.ArgumentParser()
        registered_args = dict(command._cli_arguments_loader())
        for name in ("generic_update_set", "generic_update_remove"):
            argument = registered_args[name]
            parser.add_argument(*argument.options_list, dest=name,
                                action=argument.type.settings["action"], nargs=argument.type.settings["nargs"])
        args = {
            **vars(parser.parse_args(generic_options)),
            "subscription": self._SUBSCRIPTION_ID,
            "resource_group": "test-rg",
            "cluster_name": "test-cluster",
            "no_wait": True,
            **overrides,
        }
        resource = {
            "id": "/subscriptions/" + self._SUBSCRIPTION_ID +
                  "/resourceGroups/test-rg/providers/Microsoft.DocumentDB/mongoClusters/test-cluster",
            "name": "test-cluster",
            "location": "eastus2",
            "properties": {"serverVersion": "7.0", "compute": {"tier": "M30"}},
        }
        session = Mock()
        session.http_response.status_code = 200
        session.context = {ContentDecodePolicy.CONTEXT_NAME: copy.deepcopy(resource)}
        client = Mock()
        client.format_url.side_effect = lambda template, **kwargs: (
            "https://management.example.test" + template.format(**kwargs))
        client.send_request.return_value = session
        # Execute the real registered handler, GET deserializer, JSON/generic
        # updates and PATCH serializer; only the HTTP client/poller is mocked.
        with patch.object(AAZCommandCtx, "get_http_client", return_value=client), \
                patch("requests.sessions.Session.request", side_effect=AssertionError("Unexpected network request")):
            command(args)
        requests = client._request.call_args_list
        self.assertEqual(["GET", "PATCH"], [call.args[0] for call in requests])
        self.assertEqual(2, client.send_request.call_count)
        client.build_lro_polling.assert_called_once()
        return requests[1].args[4]

    def test_tier_only_update_preserves_current_version(self):
        content = self._run_update(tier="M40")
        self.assertEqual("7.0", content["properties"]["serverVersion"])
        self.assertEqual({"tier": "M40"}, content["properties"]["compute"])

    def test_explicit_version_is_passed_through(self):
        # These are request-serialization fixtures, not supported transitions.
        for version in ("6.0", "8.0", "owner-confirmed-version"):
            with self.subTest(version=version):
                content = self._run_update(server_version=version)
                self.assertEqual(version, content["properties"]["serverVersion"])

    def test_generic_set_can_change_version_when_argument_is_omitted(self):
        content = self._run_update(generic_options=["--set", 'properties.serverVersion="8.0"'])
        self.assertEqual("8.0", content["properties"]["serverVersion"])

    def test_generic_remove_can_remove_version_when_argument_is_omitted(self):
        content = self._run_update(generic_options=["--remove", "properties.serverVersion"])
        self.assertNotIn("serverVersion", content["properties"])


if __name__ == "__main__":
    unittest.main()
