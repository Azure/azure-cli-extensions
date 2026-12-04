# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import importlib.util
import unittest
from pathlib import Path


try:
    AZURE_CLI_AVAILABLE = (
        importlib.util.find_spec("azure.cli.core") is not None
    )
except ModuleNotFoundError:
    AZURE_CLI_AVAILABLE = False

if AZURE_CLI_AVAILABLE:
    from azext_aigateway._helpers import (
        AI_GATEWAY_SKU,
        filter_ai_gateways,
        is_ai_gateway,
        redact_secrets,
    )
else:
    helper_path = (
        Path(__file__).resolve().parents[2]
        / "_helpers.py"
    )
    spec = importlib.util.spec_from_file_location(
        "azext_aigateway_helpers",
        helper_path,
    )
    helpers = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helpers)
    AI_GATEWAY_SKU = helpers.AI_GATEWAY_SKU
    filter_ai_gateways = helpers.filter_ai_gateways
    is_ai_gateway = helpers.is_ai_gateway
    redact_secrets = helpers.redact_secrets


class ExtensionHelperTests(unittest.TestCase):

    def test_redacts_nested_model_and_mcp_secrets(self):
        payload = {
            "value": [
                {
                    "properties": {
                        "custom": {
                            "authentication": {
                                "apiKey": {
                                    "headerName": "api-key",
                                    "value": "provider-secret",
                                }
                            }
                        },
                        "endpoints": [
                            {
                                "credentials": {
                                    "headers": {
                                        "x-api-key": ["mcp-secret"]
                                    },
                                    "oauth2": {
                                        "clientSecret": "oauth-secret",
                                        "client_secret": "oauth-secret-alias",
                                    },
                                },
                                "openApi": {
                                    "specSource": {
                                        "contentBase64": "encoded-secret"
                                    }
                                },
                            }
                        ],
                    }
                }
            ],
            "count": 1,
        }

        redacted = redact_secrets(payload)

        self.assertIsInstance(redacted["value"], list)
        properties = redacted["value"][0]["properties"]
        self.assertEqual(
            properties["custom"]["authentication"]["apiKey"]["value"],
            "***",
        )
        endpoint = properties["endpoints"][0]
        self.assertEqual(endpoint["credentials"]["headers"], "***")
        self.assertEqual(
            endpoint["credentials"]["oauth2"]["clientSecret"],
            "***",
        )
        self.assertEqual(
            endpoint["credentials"]["oauth2"]["client_secret"],
            "***",
        )
        self.assertEqual(
            endpoint["openApi"]["specSource"]["contentBase64"],
            "***",
        )
        self.assertEqual(
            payload["value"][0]["properties"]["custom"][
                "authentication"
            ]["apiKey"]["value"],
            "provider-secret",
        )

    def test_masks_inline_openapi_spec_without_changing_request(self):
        for field in ("specContent", "spec_content"):
            with self.subTest(field=field):
                spec = "synthetic inline specification"
                payload = {"openApi": {field: spec, "name": "source"}}
                self.assertEqual(redact_secrets(payload), {"openApi": {field: "***", "name": "source"}})
                self.assertEqual(payload["openApi"][field], spec)

    def test_identifies_ai_gateway(self):
        self.assertTrue(
            is_ai_gateway({"sku": {"name": AI_GATEWAY_SKU}})
        )

    def test_rejects_other_apim_skus_and_malformed_values(self):
        self.assertFalse(is_ai_gateway({"sku": {"name": "Developer"}}))
        self.assertFalse(is_ai_gateway({"sku": None}))
        self.assertFalse(is_ai_gateway(None))

    def test_filters_mixed_apim_list(self):
        gateway = {"name": "gateway", "sku": {"name": AI_GATEWAY_SKU}}
        resources = [
            {"name": "apim", "sku": {"name": "Developer"}},
            gateway,
            {"name": "premium", "sku": {"name": "Premium"}},
        ]

        self.assertEqual(filter_ai_gateways(resources), [gateway])

    def test_none_is_an_empty_list(self):
        self.assertEqual(filter_ai_gateways(None), [])
