# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import unittest
from unittest.mock import MagicMock

from azext_aks_preview.addonconfiguration import update_addons
from azext_aks_preview.custom import _update_addons
from knack.util import CLIError


class AddonAlreadyEnabledTestCase(unittest.TestCase):
    def test_error_shows_the_disable_command(self):
        cases = (("monitoring", "omsagent"), ("virtual-node", "aciConnectorLinux"))
        for function in (update_addons, _update_addons):
            for addon, profile_name in cases:
                with self.subTest(function=function.__name__, addon=addon):
                    instance = MagicMock()
                    instance.addon_profiles = {profile_name: MagicMock(enabled=True)}
                    with self.assertRaises(CLIError) as context:
                        function(MagicMock(), instance, "sub_id", "rg", "cluster", addon, True)
                    self.assertIn(
                        f'"az aks disable-addons -a {addon} -n cluster -g rg" before enabling it again.',
                        str(context.exception),
                    )


if __name__ == "__main__":
    unittest.main()
