# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import unittest
from unittest.mock import Mock

from azure.cli.core import get_default_cli
from azure.cli.core.aaz._command_ctx import AAZCommandCtx

from azext_workload_manager.custom import (
    CapabilityCreate, CapabilityUpdate, RuntimeBindingCreate, RuntimeBindingUpdate,
    RuntimeLinkCreate, RuntimeLinkUpdate, logger,
)


class ProxyResourceArgsTest(unittest.TestCase):

    def test_legacy_flags_warn_without_changing_request(self):
        cases = (
            (CapabilityCreate, "CapabilitiesCreateOrUpdate", {"capability_name": "cap", "kind": "AgentSandbox"}),
            (RuntimeBindingCreate, "RuntimeBindingsCreateOrUpdate",
             {"binding_name": "aks", "kind": "Kubernetes", "managed": {"managed_profile": {"offering": "Automatic"}}}),
            (RuntimeLinkCreate, "RuntimeLinksCreateOrUpdate",
             {"link_name": "link", "orchestrator_binding_resource_id": "/subscriptions/sub/resourceGroups/rg/providers/"
              "Microsoft.Compute/workloadSpaces/space/runtimeBindings/aks"}),
            (CapabilityUpdate, "CapabilitiesUpdate", {"capability_name": "cap", "version_policy": "ServiceManaged"}),
            (RuntimeBindingUpdate, "RuntimeBindingsUpdate",
             {"binding_name": "aks", "network_profile": {"egress_mode": "ServiceManaged"}}),
            (RuntimeLinkUpdate, "RuntimeLinksUpdate", {"link_name": "link", "capacity_profile": {"minimum_nodes": 1}}),
        )
        for cls, operation, args in cases:
            with self.subTest(command=cls.__name__):
                command = cls(cli_ctx=get_default_cli())
                legacy = {"tags": {"env": "test"}}
                if operation.endswith("CreateOrUpdate"):
                    legacy["location"] = "eastus2"
                bodies = []
                for flags in ({}, legacy):
                    command.ctx = AAZCommandCtx(command.cli_ctx, command.get_arguments_schema(),
                                                {"resource_group": "rg", "space_name": "space", **args, **flags})
                    command.ctx.format_args()
                    command.ctx.get_http_client = Mock(return_value=Mock())
                    if flags:
                        with self.assertLogs(logger, level="WARNING") as messages:
                            command.pre_operations()
                        for flag in flags:
                            self.assertIn(f"--{flag} is deprecated", "\n".join(messages.output))
                    else:
                        with self.assertNoLogs(logger, level="WARNING"):
                            command.pre_operations()
                    bodies.append(getattr(command, operation)(ctx=command.ctx).content)
                self.assertEqual(bodies[0], bodies[1])
                self.assertNotIn("location", bodies[1])
                self.assertNotIn("tags", bodies[1])
