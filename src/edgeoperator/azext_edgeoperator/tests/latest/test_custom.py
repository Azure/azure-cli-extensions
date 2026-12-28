# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import json

from unittest import TestCase
from unittest.mock import Mock, patch

from azext_edgeoperator.custom import (
    API_VERSION,
    create_system_configuration,
    show_observability_configuration,
    show_system_configuration,
    show_system_readiness,
)


class SystemReadinessCustomTest(TestCase):

    @patch("azext_edgeoperator.custom.send_raw_request")
    @patch("azext_edgeoperator.custom.get_subscription_id")
    def test_show_uses_singleton_resource(self, get_subscription_id, send_raw_request):
        get_subscription_id.return_value = "00000000-0000-0000-0000-000000000000"
        response = Mock()
        response.json.return_value = {"properties": {"systemReady": True}}
        send_raw_request.return_value = response

        cli_ctx = Mock()
        cli_ctx.cloud.endpoints.resource_manager = "https://management.example.com/"
        cmd = Mock(cli_ctx=cli_ctx)

        result = show_system_readiness(cmd)

        expected_url = (
            "https://management.example.com/subscriptions/"
            "00000000-0000-0000-0000-000000000000/providers/Microsoft.EdgeOperator/"
            "systemReadiness/default?api-version={}"
        ).format(API_VERSION)
        send_raw_request.assert_called_once_with(cli_ctx, "GET", expected_url)
        self.assertTrue(result["properties"]["systemReady"])


class ObservabilityConfigurationCustomTest(TestCase):

    @patch("azext_edgeoperator.custom.send_raw_request")
    @patch("azext_edgeoperator.custom.get_subscription_id")
    def test_show_uses_singleton_resource(self, get_subscription_id, send_raw_request):
        get_subscription_id.return_value = "00000000-0000-0000-0000-000000000000"
        response = Mock()
        response.json.return_value = {"properties": {"provisioningState": "Succeeded"}}
        send_raw_request.return_value = response

        cli_ctx = Mock()
        cli_ctx.cloud.endpoints.resource_manager = "https://management.example.com/"
        cmd = Mock(cli_ctx=cli_ctx)

        result = show_observability_configuration(cmd)

        expected_url = (
            "https://management.example.com/subscriptions/"
            "00000000-0000-0000-0000-000000000000/providers/Microsoft.EdgeOperator/"
            "observabilityConfiguration/default?api-version={}"
        ).format(API_VERSION)
        send_raw_request.assert_called_once_with(cli_ctx, "GET", expected_url)
        self.assertEqual(result["properties"]["provisioningState"], "Succeeded")


class SystemConfigurationCustomTest(TestCase):

    def setUp(self):
        subscription_patch = patch("azext_edgeoperator.custom.get_subscription_id")
        subscription_patch.start().return_value = "00000000-0000-0000-0000-000000000000"
        self.addCleanup(subscription_patch.stop)
        request_patch = patch("azext_edgeoperator.custom.send_raw_request")
        self.send_raw_request = request_patch.start()
        self.addCleanup(request_patch.stop)
        self.cli_ctx = Mock()
        self.cli_ctx.cloud.endpoints.resource_manager = "https://management.example.com/"
        self.cmd = Mock(cli_ctx=self.cli_ctx)
        self.expected_url = (
            "https://management.example.com/subscriptions/"
            "00000000-0000-0000-0000-000000000000/providers/Microsoft.EdgeOperator/"
            "systemConfiguration/default?api-version={}"
        ).format(API_VERSION)

    def test_show_uses_singleton_resource(self):
        for endpoint in ("https://management.example.com/", "https://management.example.com"):
            with self.subTest(endpoint=endpoint):
                self.cli_ctx.cloud.endpoints.resource_manager = endpoint
                self.send_raw_request.reset_mock()

                result = show_system_configuration(self.cmd)

                self.send_raw_request.assert_called_once_with(self.cli_ctx, "GET", self.expected_url)
                self.assertEqual(result, self.send_raw_request.return_value.json.return_value)

    def test_create_sends_writable_properties(self):
        device_resource_id = (
            "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-edgeoperator/"
            "providers/Microsoft.Edge/disconnectedOperations/example-device"
        )
        result = create_system_configuration(
            self.cmd, dns_forwarder_ip_address="192.0.2.53", connection_intent="Connected",
            stamp_id="11111111-1111-1111-1111-111111111111", device_resource_id=device_resource_id
        )

        self.send_raw_request.assert_called_once_with(
            self.cli_ctx, "PUT", self.expected_url, body=self.send_raw_request.call_args.kwargs["body"]
        )
        self.assertEqual(json.loads(self.send_raw_request.call_args.kwargs["body"]), {
            "properties": {
                "dnsForwarderIpAddress": "192.0.2.53",
                "connectionIntent": "Connected",
                "stampId": "11111111-1111-1111-1111-111111111111",
                "deviceResourceId": device_resource_id,
            }
        })
        self.assertEqual(result, self.send_raw_request.return_value.json.return_value)

    def test_create_omits_unspecified_properties(self):
        create_system_configuration(self.cmd, connection_intent="Disconnected")

        self.assertEqual(json.loads(self.send_raw_request.call_args.kwargs["body"]), {
            "properties": {"connectionIntent": "Disconnected"}
        })

    def test_create_allows_empty_properties(self):
        create_system_configuration(self.cmd)

        self.assertEqual(json.loads(self.send_raw_request.call_args.kwargs["body"]), {"properties": {}})

    def test_create_preserves_extensible_connection_intent(self):
        create_system_configuration(self.cmd, connection_intent="FutureIntent")

        self.assertEqual(json.loads(self.send_raw_request.call_args.kwargs["body"]), {
            "properties": {"connectionIntent": "FutureIntent"}
        })
