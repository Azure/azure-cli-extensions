# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

# pylint: disable=protected-access

import json
import requests
import unittest

from azure.cli.core.azclierror import InvalidArgumentValueError
from azext_k8s_extension.partner_extensions.OpenServiceMesh import _check_version_valid


def _make_response(status_code, text=""):
    resp = unittest.mock.Mock(spec=requests.Response)
    resp.status_code = status_code
    resp.text = text
    return resp

class TestOpenServiceMesh(unittest.TestCase):
    def test_bad_osm_arc_version(self):
        version = "0.7.1"
        err = "Invalid version \'" + str(version) + "\' for microsoft.openservicemesh"
        with self.assertRaises(InvalidArgumentValueError) as argError:
            _check_version_valid(version)
        self.assertEqual(str(argError.exception), err)


    def test_good_osm_arc_version(self):
         _check_version_valid("1.2.17")

    def test_container_registry_errors(self):
        version = "1.2.17"
        ok = _make_response(200, json.dumps({"tags": ["v1.2.17"]}))
        not_found = _make_response(404)
        with unittest.mock.patch("requests.get", side_effect=[ok, not_found]):
            _check_version_valid(version)
        with unittest.mock.patch("requests.get", side_effect=[not_found, ok]):
            _check_version_valid(version)
        with unittest.mock.patch("requests.get", return_value=not_found):
            err = "Invalid version \'" + str(version) + "\' for microsoft.openservicemesh"
            with self.assertRaises(InvalidArgumentValueError) as argError:
                _check_version_valid(version)
            self.assertEqual(str(argError.exception), err)

