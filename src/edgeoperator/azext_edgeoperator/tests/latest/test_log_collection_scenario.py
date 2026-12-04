# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import os
import re
from unittest.mock import patch
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from azure.cli.testsdk import ScenarioTest
from azure.cli.testsdk.scenario_tests import RecordingProcessor

from ._recording_processors import (
    ArmEndpointNormalizer,
    LogCollectionDestinationScrubber,
    PrivateAuthRequestFilter,
)

# Fixed values keep playback requests identical to the recording. Adjust them before recording live.
LOG_RANGE_START_TIME = "2026-12-04T19:50:00Z"
LOG_RANGE_END_TIME = "2026-12-04T19:51:00Z"
INDIRECT_LOG_RANGE_START_TIME = "2026-12-04T19:50:00Z"
INDIRECT_LOG_RANGE_END_TIME = "2026-12-04T19:51:00Z"
_JOB_NAME = re.compile(r"/logCollections/([0-9a-fA-F-]{36})$")


def _scrub_operation_status_url(url):
    # RPaaS operation-status URLs carry signed query parameters; keep only api-version.
    if "operationstatuses/" not in url.lower():
        return url
    parts = urlsplit(url)
    query = [(key, value) for key, value in parse_qsl(parts.query) if key.lower() == "api-version"]
    return urlunsplit(parts._replace(query=urlencode(query)))


class OperationStatusUrlScrubber(RecordingProcessor):

    def process_request(self, request):
        request.uri = _scrub_operation_status_url(request.uri)
        return request

    def process_response(self, response):
        for name, values in response.get("headers", {}).items():
            if name.lower() in ("azure-asyncoperation", "location"):
                response["headers"][name] = [_scrub_operation_status_url(value) for value in values]
        return response


class LogCollectionScenarioTest(ScenarioTest):

    def __init__(self, method_name, **kwargs):
        recording_processors = kwargs.pop("recording_processors", [])
        replay_processors = kwargs.pop("replay_processors", [])
        super().__init__(
            method_name,
            recording_processors=[
                PrivateAuthRequestFilter(), ArmEndpointNormalizer(),
                OperationStatusUrlScrubber(), LogCollectionDestinationScrubber(),
            ] + recording_processors,
            replay_processors=[ArmEndpointNormalizer(), OperationStatusUrlScrubber()] + replay_processors,
            **kwargs
        )

    def setUp(self):
        super().setUp()
        if not self.in_recording:
            token_patch = patch(
                "azure.cli.core._profile.Profile.get_raw_token",
                return_value=(("Bearer", "recording-placeholder", {}), None, None),
            )
            token_patch.start()
            self.addCleanup(token_patch.stop)
        self.kwargs.update({"log_range_start": LOG_RANGE_START_TIME, "log_range_end": LOG_RANGE_END_TIME})

    def _assert_job(self, job):
        self.assertTrue(_JOB_NAME.search(job["id"]), job["id"])
        self.assertEqual(job["type"].lower(), "microsoft.edgeoperator/logcollections")
        self.assertIn(job["properties"]["provisioningState"], ("Succeeded", "Failed", "Canceled", "Running"))
        for field in ("jobStartTime", "jobEndTime", "collectionStartTime", "collectionEndTime",
                      "logRangeStartTime", "logRangeEndTime"):
            self.assertIn(field, job["properties"])
        for field in ("startTime", "endTime", "collectionTime", "fromDate", "toDate"):
            self.assertNotIn(field, job["properties"])
        return _JOB_NAME.search(job["id"]).group(1)

    def test_log_collection_collect_show_and_list(self):
        job = self.cmd(
            "aldo log-collection collect --log-range-start-time {log_range_start} "
            "--log-range-end-time {log_range_end} --filter-roles Agents"
        ).get_output_in_json()
        self.kwargs["job"] = self._assert_job(job)

        self.cmd("aldo log-collection show --job-id {job}", checks=[
            self.check("name", "{job}"),
            self.check("properties.provisioningState", "Succeeded"),
        ])
        jobs = self.cmd("aldo log-collection list --log-range-start-time {log_range_start}").get_output_in_json()
        for item in jobs:
            self._assert_job(item)
        self.assertIn(self.kwargs["job"], [item["name"] for item in jobs])
        if not self.in_recording:
            self.assertTrue(self.cassette.all_played)

    def test_log_collection_collect_indirect(self):
        destination = LogCollectionDestinationScrubber
        path, username, password = destination.SAVE_TO_PATH, destination.USERNAME, destination.PASSWORD
        if self.in_recording:
            required = ("EDGEOPERATOR_LOG_SHARE", "EDGEOPERATOR_LOG_USERNAME", "EDGEOPERATOR_LOG_PASSWORD")
            missing = [name for name in required if not os.environ.get(name)]
            self.assertFalse(missing, "Set live indirect collection inputs: {}".format(", ".join(missing)))
            path, username, password = (os.environ[name] for name in required)
        self.kwargs.update({
            "log_range_start": INDIRECT_LOG_RANGE_START_TIME, "log_range_end": INDIRECT_LOG_RANGE_END_TIME,
            "path": path, "username": username,
        })
        with patch("knack.prompting.prompt_pass", return_value=password):
            accepted = self.cmd(
                "aldo log-collection collect-indirect --log-range-start-time {log_range_start} "
                "--log-range-end-time {log_range_end} "
                "--save-to-path '{path}' --username '{username}' --filter-roles Agents --no-wait"
            ).get_output_in_json()
        self.assertEqual(accepted["status"], "Accepted")
        self.kwargs["operation"] = accepted["operationStatusUrl"]
        job = self.cmd(
            "aldo log-collection wait --operation-status-url \"{operation}\" --interval 5 --timeout 600"
        ).get_output_in_json()
        self.kwargs["job"] = self._assert_job(job)
        self.assertEqual(job["properties"]["provisioningState"], "Succeeded")
        self.cmd("aldo log-collection show --job-id {job}", checks=[
            self.check("name", "{job}"),
            self.check("properties.provisioningState", "Succeeded"),
        ])
        if not self.in_recording:
            self.assertTrue(self.cassette.all_played)

    def test_log_collection_show_rejects_unknown_job(self):
        self.cmd("aldo log-collection show --job-id 00000000-0000-0000-0000-000000000001", expect_failure=True)
        if not self.in_recording:
            self.assertTrue(self.cassette.all_played)
