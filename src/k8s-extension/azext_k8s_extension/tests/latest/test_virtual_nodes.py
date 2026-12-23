# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import unittest
from unittest.mock import MagicMock, patch

from knack.util import CLIError

from azext_k8s_extension import custom

PREFIX = "azext_k8s_extension.partner_extensions.VirtualNodes."


class VirtualNodesDeleteTest(unittest.TestCase):
    def setUp(self):
        self.cmd = MagicMock()
        self.cmd.cli_ctx.invocation.commands_loader.command_name = "k8s-extension delete"
        self.cmd.cli_ctx.config.getboolean.return_value = False
        self.client = MagicMock()
        self.client.get.return_value.extension_type = "Microsoft.VirtualNodes"

    def run_delete(self, **kwargs):
        return custom.delete_k8s_extension(
            self.cmd, self.client, "rg", "cluster", "vn2", "managedClusters", **kwargs
        )

    def test_warns_once_and_keeps_arm_only_delete_for_all_flags(self):
        for force, no_wait in ((False, False), (False, True), (True, False), (True, True)):
            with self.subTest(force=force, no_wait=no_wait), \
                    patch(PREFIX + "get_mgmt_service_client", side_effect=AssertionError("Unexpected AKS access")), \
                    patch(PREFIX + "logger.warning") as warning:
                self.client.reset_mock()
                self.run_delete(yes=True, force=force, no_wait=no_wait)

                warning.assert_called_once()
                message = warning.call_args.args[0]
                self.assertIn("Microsoft.virtualnodes", message)
                self.assertIn("2.0.0", message)
                self.assertIn("--force", message)
                self.assertIn("Kubernetes API", message)
                self.assertIn("Pods", message)
                target = ("rg", "Microsoft.ContainerService", "managedClusters", "cluster", "vn2")
                self.client.get.assert_called_once_with(*target)
                options = {"polling": False} if no_wait else {}
                self.client.begin_delete.assert_called_once_with(*target, force_delete=force, **options)

    def test_warns_before_confirmation_and_respects_cancellation(self):
        with patch(PREFIX + "logger.warning") as warning, \
                patch(PREFIX + "user_confirmation_factory", side_effect=CLIError("Cancelled")):
            with self.assertRaisesRegex(CLIError, "Cancelled"):
                self.run_delete()
            warning.assert_called_once()
        self.client.begin_delete.assert_not_called()

    def test_older_cli_without_announcement_api_still_warns(self):
        with patch("azext_k8s_extension._breaking_change.print_conditional_breaking_change", None), \
                patch(PREFIX + "logger.warning") as warning:
            self.run_delete(yes=True)
            warning.assert_called_once()
            self.assertIn("Microsoft.virtualnodes", warning.call_args.args[0])
        self.client.begin_delete.assert_called_once()

    def test_other_extension_deletes_do_not_get_virtual_nodes_warning(self):
        self.client.get.return_value.extension_type = "Microsoft.Other"
        with patch(PREFIX + "logger.warning") as warning:
            self.run_delete(yes=True)
            warning.assert_not_called()
        self.client.begin_delete.assert_called_once()
