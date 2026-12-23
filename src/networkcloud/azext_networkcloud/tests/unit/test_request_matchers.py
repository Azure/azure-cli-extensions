# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Regression tests for migrated scenario request matching."""

import json
import unittest

from vcr.request import Request

from ..latest.utils.request_matchers import match_updated_fields


def request(body):
    return Request(
        "POST", "https://management.azure.com/resource", json.dumps(body), {}
    )


class RequestMatcherTest(unittest.TestCase):
    def test_refreshed_fields_must_match_in_both_directions(self):
        bodies = [
            {"safeguardMode": "All"},
            {"properties": {"subnetId": "/subnets/test"}},
            {
                "properties": {
                    "networkFabricSettings": {
                        "associatedIdentity": {
                            "identityType": "UserAssignedIdentity",
                            "userAssignedIdentityResourceId": "/identities/test",
                        }
                    }
                }
            },
        ]
        for body in bodies:
            with self.subTest(body=body):
                match_updated_fields(request(body), request(body))
                with self.assertRaises(AssertionError):
                    match_updated_fields(request({}), request(body))
                with self.assertRaises(AssertionError):
                    match_updated_fields(request(body), request({}))
        with self.assertRaises(AssertionError):
            match_updated_fields(
                request({"safeguardMode": "All"}),
                request({"safeguardMode": "None"}),
            )

    def test_unrelated_historical_fields_are_not_new_match_requirements(self):
        match_updated_fields(
            request({"properties": {"clusterLocation": "new"}}),
            request({"properties": {"clusterLocation": "old"}}),
        )
        match_updated_fields(
            Request("GET", "https://management.azure.com/resource", None, {}),
            Request("GET", "https://management.azure.com/resource", None, {}),
        )
