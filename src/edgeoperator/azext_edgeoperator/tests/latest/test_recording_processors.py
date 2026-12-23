# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import json
from types import SimpleNamespace
from unittest import TestCase

from ._recording_processors import (
    ArmEndpointNormalizer,
    LogCollectionDestinationScrubber,
    PrivateAuthRequestFilter,
)


class RecordingProcessorsTest(TestCase):

    def test_scrubs_indirect_destination_credentials(self):
        request = SimpleNamespace(body=json.dumps({
            "saveToPath": r"\\private-server\logs",
            "userName": "private-user",
            "userPassword": "private-password",
            "filterRoles": ["Agents"],
        }).encode("utf-8"))
        result = json.loads(LogCollectionDestinationScrubber().process_request(request).body)
        self.assertEqual(result, {
            "saveToPath": LogCollectionDestinationScrubber.SAVE_TO_PATH,
            "userName": LogCollectionDestinationScrubber.USERNAME,
            "userPassword": LogCollectionDestinationScrubber.PASSWORD,
            "filterRoles": ["Agents"],
        })

    def test_scrubs_indirect_response_destination_without_changing_body_type(self):
        payload = json.dumps({"properties": {"saveToPath": r"\\private-server\logs", "storageKind": "FileShare"}})
        for body in (payload, payload.encode("utf-8")):
            with self.subTest(body_type=type(body)):
                response = {"body": {"string": body}}
                result = LogCollectionDestinationScrubber().process_response(response)["body"]["string"]
                self.assertIsInstance(result, type(body))
                self.assertEqual(json.loads(result)["properties"], {
                    "saveToPath": LogCollectionDestinationScrubber.SAVE_TO_PATH, "storageKind": "FileShare",
                })

    def test_scrubs_all_history_destinations_without_changing_other_fields_or_body_type(self):
        jobs = [
            {"name": "first", "properties": {"saveToPath": r"\\private-server\logs", "storageKind": "FileShare"}},
            {"name": "second", "properties": {"saveToPath": r"\\another-server\logs"}},
            {"name": "azure", "properties": {"storageKind": "Azure"}},
            {"name": "missing"},
            {"name": "null", "properties": None},
        ]
        next_link = "https://management.azure.com/history?next=page2"
        payload = json.dumps({"value": jobs, "nextLink": next_link})
        expected = json.loads(payload)
        for job in expected["value"][:2]:
            job["properties"]["saveToPath"] = LogCollectionDestinationScrubber.SAVE_TO_PATH
        for body in (payload, payload.encode("utf-8")):
            with self.subTest(body_type=type(body)):
                response = {"body": {"string": body}}
                result = LogCollectionDestinationScrubber().process_response(response)["body"]["string"]
                self.assertIsInstance(result, type(body))
                self.assertEqual(json.loads(result), expected)

    def test_preserves_history_bodies_without_destinations(self):
        for payload in ('{"value": []}', '{"value": [{"properties": {"storageKind": "Azure"}}]}'):
            for body in (payload, payload.encode("utf-8")):
                with self.subTest(body=body):
                    response = {"body": {"string": body}}
                    result = LogCollectionDestinationScrubber().process_response(response)["body"]["string"]
                    self.assertEqual(result, body)

    def test_normalizes_arm_request_hosts(self):
        for host in ("management", "armmanagement"):
            with self.subTest(host=host):
                request = SimpleNamespace(
                    uri="https://{}.autonomous.cloud.private/providers/Microsoft.EdgeOperator/test".format(host)
                )
                result = ArmEndpointNormalizer().process_request(request)
                self.assertEqual(result.uri, "https://management.azure.com/providers/Microsoft.EdgeOperator/test")

    def test_normalizes_response_urls_without_changing_body_type(self):
        url = "https://management.autonomous.cloud.private/providers/Microsoft.EdgeOperator/test"
        expected = "https://management.azure.com/providers/Microsoft.EdgeOperator/test"
        for body in (url, url.encode("utf-8")):
            with self.subTest(body_type=type(body)):
                response = {
                    "headers": {"Azure-AsyncOperation": [url], "Location": [url]},
                    "body": {"string": body},
                }
                result = ArmEndpointNormalizer().process_response(response)
                self.assertEqual(result["headers"]["Azure-AsyncOperation"], [expected])
                self.assertEqual(result["headers"]["Location"], [expected])
                self.assertIsInstance(result["body"]["string"], type(body))
                self.assertEqual(
                    result["body"]["string"], expected.encode("utf-8") if isinstance(body, bytes) else expected
                )

    def test_filters_private_authentication_requests(self):
        request = SimpleNamespace(uri="https://login.autonomous.cloud.private/organizations/oauth2/v2.0/token")
        self.assertIsNone(PrivateAuthRequestFilter().process_request(request))

    def test_preserves_edgeoperator_requests_and_public_endpoints(self):
        for url in (
            "https://management.autonomous.cloud.private/providers/Microsoft.EdgeOperator/operationStatuses/test",
            "https://management.azure.com/subscriptions/test/providers/Microsoft.EdgeOperator/logCollections",
        ):
            with self.subTest(url=url):
                request = SimpleNamespace(uri=url)
                self.assertIs(PrivateAuthRequestFilter().process_request(request), request)
