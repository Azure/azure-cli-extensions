# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import json
import re

from azure.cli.testsdk.scenario_tests import RecordingProcessor


_ARM_HOST = re.compile(r"https?://(?:armmanagement|management)\.autonomous\.cloud\.private", re.IGNORECASE)


class LogCollectionDestinationScrubber(RecordingProcessor):

    SAVE_TO_PATH = r"\\192.0.2.1\edgeoperator-logs"
    USERNAME = "recording-user"
    PASSWORD = "recording-placeholder"

    def process_request(self, request):
        if request.body:
            body = json.loads(request.body)
            for key, value in (
                ("saveToPath", self.SAVE_TO_PATH),
                ("userName", self.USERNAME),
                ("userPassword", self.PASSWORD),
            ):
                if key in body:
                    body[key] = value
            request.body = json.dumps(body).encode("utf-8")
        return request

    def process_response(self, response):
        body = response.get("body", {}).get("string")
        if body:
            payload = json.loads(body)
            jobs = (payload or {}).get("value", [payload or {}])
            changed = False
            for job in jobs:
                properties = job.get("properties") or {}
                if "saveToPath" in properties:
                    properties["saveToPath"] = self.SAVE_TO_PATH
                    changed = True
            if changed:
                sanitized = json.dumps(payload)
                response["body"]["string"] = sanitized.encode("utf-8") if isinstance(body, bytes) else sanitized
        return response


class PrivateAuthRequestFilter(RecordingProcessor):

    def process_request(self, request):
        if "autonomous.cloud.private" in request.uri and "microsoft.edgeoperator" not in request.uri.lower():
            return None
        return request


class ArmEndpointNormalizer(RecordingProcessor):
    """Keep private-cloud recordings playable against the default CI cloud."""

    def process_request(self, request):
        request.uri = _ARM_HOST.sub("https://management.azure.com", request.uri)
        return request

    def process_response(self, response):
        for name, values in response.get("headers", {}).items():
            if name.lower() in ("azure-asyncoperation", "location"):
                response["headers"][name] = [
                    _ARM_HOST.sub("https://management.azure.com", value) for value in values
                ]
        body = response.get("body", {}).get("string")
        if body:
            is_bytes = isinstance(body, bytes)
            if is_bytes:
                body = body.decode("utf-8")
            body = _ARM_HOST.sub("https://management.azure.com", body)
            response["body"]["string"] = body.encode("utf-8") if is_bytes else body
        return response
