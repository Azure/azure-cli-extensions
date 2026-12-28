# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import io
import unittest
from unittest.mock import Mock, patch

from azure.cli.core import MainCommandsLoader, get_default_cli
from azure.cli.core.aaz._command_ctx import AAZCommandCtx

from azext_workload_manager import WorkloadManagerCommandsLoader
from azext_workload_manager.custom import CapabilityCreate, CapabilityUpdate


class CapabilityCreateTest(unittest.TestCase):

    def test_create_and_update_settings_payloads(self):
        entries = [{"name": "example", "value": "enabled"}]
        for cls, operation, extra in (
                (CapabilityCreate, "CapabilitiesCreateOrUpdate", {"kind": "AgentSandbox"}),
                (CapabilityUpdate, "CapabilitiesUpdate", {})):
            for settings in (entries, [], None):
                with self.subTest(command=cls.__name__, settings=settings):
                    args = {"resource_group": "rg", "space_name": "space", "capability_name": "cap",
                            "version_policy": "ServiceManaged", **extra}
                    if settings is not None:
                        args["settings"] = settings
                    command = cls(cli_ctx=get_default_cli())
                    ctx = AAZCommandCtx(command.cli_ctx, command.get_arguments_schema(), args)
                    ctx.format_args()
                    ctx.get_http_client = Mock(return_value=Mock())
                    expected = {"versionPolicy": "ServiceManaged"}
                    if settings is not None:
                        expected["settings"] = settings
                    self.assertEqual(getattr(command, operation)(ctx=ctx).content,
                                     {**extra, "properties": expected})

    def test_update_response_includes_capability_readiness_and_settings(self):
        command = CapabilityUpdate(cli_ctx=get_default_cli())
        ctx = AAZCommandCtx(command.cli_ctx, command.get_arguments_schema(), {})
        properties = {"state": "Failed", "message": "Runtime unavailable",
                      "settings": [{"name": "example", "value": "enabled"}]}
        ctx.set_var("instance", {"kind": "AgentSandbox", "properties": properties},
                    schema_builder=command.CapabilitiesUpdate._build_schema_on_200)
        self.assertEqual(command.deserialize_output(ctx.vars.instance)["properties"], properties)

    def test_cli_registers_custom_command_and_validates_capability_kinds(self):
        requests = []

        def load_workload_commands(main_loader, args):
            loader = WorkloadManagerCommandsLoader(cli_ctx=main_loader.cli_ctx)
            main_loader.command_table = loader.load_command_table(args)
            main_loader.cmd_to_loader_map = {name: [loader] for name in main_loader.command_table}
            self.assertIsInstance(
                main_loader.command_table["workload-manager workload-space capability create"], CapabilityCreate,
            )
            for command in main_loader.command_table.values():
                command.command_source = "workload-manager"
            return main_loader.command_table

        def serialize_request(command, command_args):
            ctx = AAZCommandCtx(command.cli_ctx, command.get_arguments_schema(), command_args)
            ctx.format_args()
            ctx.get_http_client = Mock(return_value=Mock())
            content = command.CapabilitiesCreateOrUpdate(ctx=ctx).content
            requests.append(content)
            return content

        cases = (
            ("AgentSandbox", "AgentSandbox"),
            ("agentsandbox", "AgentSandbox"),
            ("PodSnapshotRestore", "PodSnapshotRestore"),
            ("podsnapshotrestore", "PodSnapshotRestore"),
            ("UnknownCapability", None),
        )
        with patch.object(MainCommandsLoader, "load_command_table", load_workload_commands), patch.object(
                CapabilityCreate, "_handler", autospec=True, side_effect=serialize_request), patch(
                "socket.socket.connect", side_effect=AssertionError("Unexpected network request")):
            for kind, expected_kind in cases:
                with self.subTest(kind=kind):
                    requests.clear()
                    cli = get_default_cli()
                    arguments = [
                        "workload-manager", "workload-space", "capability", "create",
                        "-g", "workload-rg", "--space-name", "workload-space", "-n", "capability",
                        "--kind", kind,
                        "--only-show-errors", "-o", "none",
                    ]
                    if expected_kind is None:
                        with self.assertRaises(SystemExit) as error:
                            cli.invoke(arguments, out_file=io.StringIO())
                        self.assertEqual(error.exception.code, 2)
                        self.assertEqual(requests, [])
                    else:
                        self.assertEqual(cli.invoke(arguments, out_file=io.StringIO()), 0)
                        self.assertEqual(requests, [{
                            "kind": expected_kind,
                            "properties": {},
                        }])


if __name__ == "__main__":
    unittest.main()
