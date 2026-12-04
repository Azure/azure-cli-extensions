# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from urllib.parse import urljoin
from unittest.mock import patch

from azure.cli.core.azclierror import AzureResponseError
from azure.cli.core.aaz._client import AAZMgmtClient
from azure.core.pipeline import Pipeline
from azure.core.pipeline.policies import ContentDecodePolicy

from azext_aigateway._rp import API_VERSION, GatewayRootClient, _child_poll_delay, _child_poll_url
from azext_aigateway.tests.latest.test_new_rp import NEW
from azext_aigateway.tests.latest import test_new_rp_writes as fixtures


TARGET = NEW + "/workspaces/default/modelProviders/custom"
OPERATION = (
    "https://management.azure.com/subscriptions/sub/resourceGroups/rg/providers/"
    "Microsoft.ApiManagement/locations/eastus2/operationStatuses/operation-one"
    "?api-version=" + API_VERSION
)


class ChildAsyncTests(unittest.TestCase):
    invoke = fixtures.ChildWriteTests.invoke
    request = fixtures.ChildWriteTests.request

    def setUp(self):
        fixtures.ChildWriteTests.setUp(self)
        self.client.format_url.side_effect = lambda path: urljoin("https://management.azure.com/", path)

    @staticmethod
    def session(body=None, status=200, headers=None):
        result = fixtures.ChildWriteTests.session(body, status)
        result.http_response.headers.update(headers or {})
        return result

    def create(self):
        return self.invoke(
            "aigateway model-provider create", provider_name="custom", kind="Custom",
            custom={"endpoint": "https://fieldprobe.invalid", "authentication": {
                "kind": "ApiKey", "api_key": {"header_name": "Authorization", "value": "fake-secret"},
            }},
        )

    def resource(self, **properties):
        return {"id": TARGET, "properties": {"kind": "Custom", **properties}}

    def test_sync_200_and_201_do_not_poll_even_with_headers(self):
        for status in (200, 201):
            with self.subTest(status=status):
                self.client.send_request.reset_mock()
                self.client.send_request.return_value = self.session(
                    self.resource(), status, {"Azure-AsyncOperation": OPERATION})
                self.assertEqual(TARGET, self.create()["id"])
                self.assertEqual(1, self.client.send_request.call_count)

    @patch("azext_aigateway._rp.time.sleep")
    def test_async_precedence_retry_after_and_final_secret_redaction(self, sleep):
        self.client.send_request.side_effect = [
            self.session(status=202, headers={
                "azure-asyncoperation": OPERATION, "Location": "https://foreign.invalid/op",
                "Retry-After": "3",
            }),
            self.session({"status": "InProgress"}, headers={"Retry-After": "4"}),
            self.session({"status": "Succeeded"}),
            self.session(self.resource(custom={"authentication": {"apiKey": {"value": "secret"}}})),
        ]
        result = self.create()
        self.assertEqual("***", result["properties"]["custom"]["authentication"]["apiKey"]["value"])
        self.assertEqual([3, 4], [call.args[0] for call in sleep.call_args_list])
        self.assertEqual(("GET", OPERATION), self.request(1)[:2])
        self.assertEqual({}, self.request(1)[2])
        self.assertEqual("GET", self.request(3)[0])
        self.assertEqual({"api-version": API_VERSION}, self.request(3)[2])
        self.assertTrue(all(call.kwargs["retry_total"] == 0 and not call.kwargs["logging_enable"]
                            for call in self.client.send_request.call_args_list))

    @patch("azext_aigateway._rp.time.sleep")
    def test_location_pending_then_resource_readback(self, sleep):
        self.client.send_request.side_effect = [
            self.session(status=202, headers={"Location": TARGET}),
            self.session(status=202, headers={"Retry-After": "2"}),
            self.session(self.resource(provisioningState="Succeeded")),
        ]
        self.assertEqual(TARGET, self.create()["id"])
        self.assertEqual([20, 2], [call.args[0] for call in sleep.call_args_list])
        self.assertEqual({"api-version": API_VERSION}, self.request(1)[2])

    @patch("azext_aigateway._rp.time.sleep")
    def test_terminal_failure_cancel_and_unknown_do_not_print_secrets(self, _):
        for status in ("Failed", "Canceled", "Cancelled", "Unrecognized"):
            with self.subTest(status=status):
                self.client.send_request.side_effect = [
                    self.session(status=202, headers={"Azure-AsyncOperation": OPERATION}),
                    self.session({"status": status, "error": {"message": "secret-bearing-detail"}}),
                ]
                with self.assertRaises(AzureResponseError) as caught:
                    self.create()
                self.assertNotIn("secret-bearing-detail", str(caught.exception))

    @patch("azext_aigateway._rp.time.sleep")
    def test_async_missing_status_malformed_envelope_and_wrong_readback(self, _):
        for body in (None, [], {"status": "Mystery"}, {"status": []}):
            with self.subTest(body=body):
                self.client.send_request.side_effect = [
                    self.session(status=202, headers={"Azure-AsyncOperation": OPERATION}),
                    self.session(body),
                ]
                with self.assertRaises(AzureResponseError):
                    self.create()
        for resource in ({"id": NEW + "/other", "properties": {}},
                         self.resource(provisioningState="Unrecognized")):
            self.client.send_request.side_effect = [
                self.session(status=202, headers={"Azure-AsyncOperation": OPERATION}),
                self.session({"status": "Succeeded"}), self.session(resource),
            ]
            with self.assertRaisesRegex(AzureResponseError, "readback"):
                self.create()

    @patch("azext_aigateway._rp.time.sleep")
    def test_operation_success_waits_for_resource_provisioning(self, _):
        self.client.send_request.side_effect = [
            self.session(status=202, headers={"Azure-AsyncOperation": OPERATION}),
            self.session({"status": "Succeeded"}),
            self.session(self.resource(provisioningState="Updating"), headers={"Retry-After": "1"}),
            self.session(self.resource(provisioningState="Succeeded")),
        ]
        self.assertEqual(TARGET, self.create()["id"])
        self.assertEqual("GET", self.request(3)[0])
        self.assertTrue(self.request(3)[1].endswith(TARGET))

    def test_timeout_and_invalid_retry_after_do_not_repeat_mutation(self):
        for value in ("1801", "-1", "not-a-date"):
            with self.subTest(retry_after=value):
                self.client.send_request.reset_mock()
                self.client.send_request.return_value = self.session(
                    status=202, headers={"Azure-AsyncOperation": OPERATION, "Retry-After": value})
                with self.assertRaisesRegex(AzureResponseError, "timed out|Retry-After"):
                    self.create()
                self.assertEqual(1, self.client.send_request.call_count)

    @patch("azext_aigateway._rp.time.sleep")
    def test_delete_async_status_and_location_empty_completion(self, _):
        for header, response in (("Azure-AsyncOperation", self.session({"status": "Succeeded"})),
                                 ("Location", self.session(status=204)),
                                 ("Location", self.session(status=404))):
            with self.subTest(header=header, status=response.http_response.status_code):
                self.client.send_request.side_effect = [
                    self.session(status=202, headers={
                        header: NEW + "/apiKeys/k" if response.http_response.status_code == 404 else OPERATION
                    }), response,
                ]
                self.assertIsNone(self.invoke("aigateway api-key delete", api_key_name="k"))

    @patch("azext_aigateway._rp.time.sleep")
    def test_missing_operation_endpoint_does_not_prove_deletion(self, _):
        self.client.send_request.side_effect = [
            self.session(status=202, headers={"Location": OPERATION}),
            self.session(status=404),
        ]
        with self.assertRaisesRegex(AzureResponseError, "deletion completion is unconfirmed"):
            self.invoke("aigateway api-key delete", api_key_name="k")

    @patch("azext_aigateway._rp.time.sleep")
    def test_patch_uses_same_tracking_and_final_target(self, _):
        self.client.send_request.side_effect = [
            self.session(status=202, headers={"Azure-AsyncOperation": OPERATION}),
            self.session({"status": "Succeeded"}),
            self.session(self.resource(description="updated")),
        ]
        result = self.invoke(
            "aigateway model-provider update", provider_name="custom", description="updated")
        self.assertEqual("updated", result["properties"]["description"])
        self.assertEqual("PATCH", self.request(0)[0])
        self.assertTrue(self.request(2)[1].endswith(TARGET))

    def test_scope_and_version_rejections_happen_before_authenticated_get(self):
        urls = [
            "https://foreign.invalid/operation",
            OPERATION.replace("/subscriptions/sub/", "/subscriptions/other/"),
            OPERATION.replace("/resourceGroups/rg/", "/resourceGroups/other/"),
            OPERATION.replace(API_VERSION, "2026-09-01-preview"),
            OPERATION + "&api-version=" + API_VERSION,
            TARGET + "/../other",
            NEW + "/workspaces/default/modelProviders/other",
        ]
        for url in urls:
            with self.subTest(url=url):
                self.client.send_request.reset_mock()
                self.client.send_request.return_value = self.session(
                    status=202, headers={"Azure-AsyncOperation": url})
                with self.assertRaises(AzureResponseError):
                    self.create()
                self.assertEqual(1, self.client.send_request.call_count)

    def test_supported_operation_routes_include_subscription_scoped_route(self):
        client = GatewayRootClient(self.cli, NEW)
        for url in (OPERATION, OPERATION.replace("/resourceGroups/rg", ""),
                    TARGET + "/operations/one", NEW + "/operationResults/one"):
            self.assertTrue(_child_poll_url(client, TARGET, url, API_VERSION)
                            .startswith("https://management.azure.com/"))

    def test_post_acceptance_remains_uncertain_without_action_completion_contract(self):
        self.client.send_request.return_value = self.session(
            status=202, headers={"Azure-AsyncOperation": OPERATION})
        with self.assertRaisesRegex(AzureResponseError, "completion is unconfirmed"):
            self.invoke("aigateway api-key regenerate", api_key_name="k", key_type="primary")
        self.assertEqual(1, self.client.send_request.call_count)

    def test_retry_after_http_date(self):
        date = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=60), usegmt=True)
        delay = _child_poll_delay(self.session(headers={"Retry-After": date}).http_response, 20)
        self.assertGreater(delay, 58)
        self.assertLessEqual(delay, 60)

    @patch("azext_aigateway._rp.time.sleep")
    def test_real_sdk_decode_pipeline_tracks_wire_responses(self, _):
        responses = [
            self.session(status=202, headers={"Azure-AsyncOperation": OPERATION}).http_response,
            self.session({"status": "Succeeded"}).http_response,
            self.session(self.resource()).http_response,
        ]

        class WireTransport(fixtures.LostResponseTransport):
            def send(self, request, **kwargs):
                self.requests.append(request)
                response = responses.pop(0)
                response.request = request
                return response

        transport = WireTransport()
        pipeline = Pipeline(transport=transport, policies=[ContentDecodePolicy()])
        self.client._request.side_effect = lambda *args: AAZMgmtClient._request(self.client, *args)
        self.client.send_request.side_effect = pipeline.run
        self.assertEqual(TARGET, self.create()["id"])
        self.assertEqual(["PUT", "GET", "GET"], [request.method for request in transport.requests])
        self.assertTrue(all(API_VERSION in request.url for request in transport.requests))
        malformed = self.session().http_response
        malformed._body = b'{"status":secret-not-json'
        responses.append(malformed)
        with self.assertRaisesRegex(AzureResponseError, "could not be decoded") as caught:
            self.create()
        self.assertNotIn("secret-not-json", str(caught.exception))
