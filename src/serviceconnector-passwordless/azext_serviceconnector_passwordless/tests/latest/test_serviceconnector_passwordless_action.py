# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import unittest

from azext_serviceconnector_passwordless.action import AddSystemAssignedIdentityAuthInfo
from azure.cli.core.azclierror import ValidationError


class AddSystemAssignedIdentityAuthInfoTestCase(unittest.TestCase):
    def test_error_names_the_unsupported_key(self):
        action = AddSystemAssignedIdentityAuthInfo(option_strings=[], dest="system_identity")
        with self.assertRaisesRegex(ValidationError, "Unsupported Key foo is provided"):
            action.get_action(["foo=bar"], "--system-identity", "webapp connection create postgres-flexible")


if __name__ == "__main__":
    unittest.main()
