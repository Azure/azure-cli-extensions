# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import io
import json
import logging
import tempfile
import traceback
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

from unittest import TestCase
from unittest.mock import MagicMock, Mock, call, patch

from azure.cli.core.azclierror import (
    AzureResponseError,
    HTTPError,
    InvalidArgumentValueError,
    RequiredArgumentMissingError,
)
from knack.log import get_logger
from requests import Response
from requests.exceptions import ConnectionError as RequestConnectionError, SSLError, Timeout

from azext_edgeoperator._format import transform_log_collection_list
from azext_edgeoperator._params import load_arguments
from azext_edgeoperator.commands import load_command_table
from azext_edgeoperator.custom import (
    API_VERSION,
    collect_logs,
    collect_logs_indirect,
    list_log_collections,
    show_log_collection,
    wait_log_collection,
)

SUBSCRIPTION_ID = "00000000-0000-0000-0000-000000000000"
JOB_ID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
PROVIDER_URL = "https://management.example.com/subscriptions/{}/providers/Microsoft.EdgeOperator/".format(
    SUBSCRIPTION_ID
)
STATUS_URL = (
    "https://management.example.com/providers/Microsoft.EdgeOperator/locations/local/operationStatuses/op1"
    "?api-version=2026-06-01-preview&sig=redacted"
)
JOB_RESOURCE_ID = "/subscriptions/{}/providers/Microsoft.EdgeOperator/logCollections/{}".format(
    SUBSCRIPTION_ID, JOB_ID
)


def _response(body=None, headers=None):
    response = Mock()
    response.headers = headers or {}
    response.json.return_value = body
    response.content = json.dumps(body).encode("utf-8") if body is not None else b""
    return response


class LogCollectionHttpLoggingTest(TestCase):

    def setUp(self):
        self.cli_ctx = Mock()
        self.cli_ctx.data = {"command": "aldo log-collection collect-indirect", "safe_params": []}
        self.cli_ctx.cloud.endpoints.resource_manager = "https://management.example.com/"
        self.cli_ctx.cloud.endpoints.active_directory_resource_id = "https://management.example.com/"
        self.cmd = Mock(cli_ctx=self.cli_ctx)
        subscription_patch = patch("azext_edgeoperator.custom.get_subscription_id", return_value=SUBSCRIPTION_ID)
        subscription_patch.start()
        self.addCleanup(subscription_patch.stop)
        profile_patch = patch("azure.cli.core._profile.Profile")
        profile = profile_patch.start().return_value
        profile.get_raw_token.return_value = (("Bearer", "test-token", {}), SUBSCRIPTION_ID, None)
        profile.get_subscription_id.return_value = SUBSCRIPTION_ID
        self.addCleanup(profile_patch.stop)
        sleep_patch = patch("azext_edgeoperator.custom.time.sleep")
        sleep_patch.start()
        self.addCleanup(sleep_patch.stop)
        self.http_loggers = (
            get_logger("azure.cli.core.util"),
            logging.getLogger("urllib3.connectionpool"),
            logging.getLogger("urllib3.util.retry"),
        )
        self.log_output = io.StringIO()
        handler = logging.StreamHandler(self.log_output)
        for http_logger in self.http_loggers:
            self.addCleanup(http_logger.setLevel, http_logger.level)
            self.addCleanup(setattr, http_logger, "propagate", http_logger.propagate)
            self.addCleanup(setattr, http_logger, "handlers", http_logger.handlers)
            http_logger.setLevel(logging.DEBUG)
            http_logger.propagate = False
            http_logger.handlers = [handler]

    def test_debug_logs_redact_prompted_password_and_signed_urls_without_changing_requests(self):
        password = 'smb-password-secret-marker"\\\n'
        signed_url = STATUS_URL.replace("sig=redacted", "sig=operation-signature-secret")
        job = {"id": JOB_RESOURCE_ID, "name": JOB_ID, "properties": {"provisioningState": "Succeeded"}}
        for no_wait in (False, True):
            with self.subTest(no_wait=no_wait):
                self.log_output.seek(0)
                self.log_output.truncate()
                requests = []

                def send(request, **_):
                    requests.append(request)
                    self.http_loggers[1].debug("Request URL: %s", request.url)
                    self.http_loggers[2].warning("Retry URL: %s", request.url)
                    response = Response()
                    response.request = request
                    response.url = request.url
                    response.status_code = 200
                    response.headers["Content-Type"] = "application/json"
                    if request.method == "POST":
                        with ThreadPoolExecutor(max_workers=1) as pool:
                            pool.submit(self.http_loggers[0].debug, "Unrelated request diagnostics").result(timeout=5)
                        response.status_code = 202
                        response.headers.update({"Azure-AsyncOperation": signed_url, "Location": signed_url})
                        payload = None
                    elif "operationStatuses/" in request.url:
                        payload = {"status": "Succeeded", "properties": {"resourceId": JOB_RESOURCE_ID}}
                    else:
                        payload = job
                    response._content = json.dumps(payload).encode("utf-8")  # pylint: disable=protected-access
                    return response

                with patch("requests.Session.send", side_effect=send), \
                        patch("knack.prompting.prompt_pass", return_value=password):
                    result = collect_logs_indirect(
                        self.cmd, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z",
                        r"\\fileserver\logs", username="operator", no_wait=no_wait,
                    )
                    self.http_loggers[0].debug("Subsequent request diagnostics")

                output = self.log_output.getvalue()
                self.assertNotIn("smb-password-secret-marker", output)
                self.assertNotIn("operation-signature-secret", output)
                self.assertIn("Log collection HTTP details redacted.", output)
                self.assertIn("Unrelated request diagnostics", output)
                self.assertIn("Subsequent request diagnostics", output)
                self.assertEqual(json.loads(requests[0].body)["userPassword"], password)
                if no_wait:
                    self.assertEqual(result["operationStatusUrl"], signed_url.split("&")[0])
                    self.assertEqual(len(requests), 1)
                else:
                    self.assertEqual(result, job)
                    self.assertEqual(requests[1].url, signed_url)
                    self.assertEqual(len(requests), 3)

    def test_http_logging_recovers_after_transport_failure(self):
        with patch("requests.Session.send", side_effect=RuntimeError("test transport failure")):
            with self.assertRaisesRegex(RuntimeError, "test transport failure"):
                collect_logs_indirect(
                    self.cmd, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z",
                    r"\\fileserver\logs", username="operator", password="smb-password-secret-marker",
                )
            self.http_loggers[0].error("Subsequent request error")

        output = self.log_output.getvalue()
        self.assertNotIn("smb-password-secret-marker", output)
        self.assertIn("Subsequent request error", output)

    def test_transport_failures_redact_secrets_in_cli_error_output(self):
        from azure.cli.core.util import handle_exception

        password = "smb-password-secret-marker"
        signed_url = STATUS_URL.replace("sig=redacted", "sig=operation-signature-secret")
        for error_type in (RequestConnectionError, SSLError, Timeout):
            for level in (logging.ERROR, logging.DEBUG):
                for failing_method in ("POST", "GET"):
                    with self.subTest(error=error_type, level=level, method=failing_method):
                        requests = []

                        def send(request, **_):
                            requests.append(request)
                            if request.method == failing_method:
                                try:
                                    raise ValueError("{} {}".format(request.url, password))
                                except ValueError as cause:
                                    raise error_type("{} {}".format(request.url, password)) from cause
                            response = Response()
                            response.request = request
                            response.url = request.url
                            response.status_code = 202
                            response.headers["Azure-AsyncOperation"] = signed_url
                            return response

                        with patch("requests.Session.send", side_effect=send), \
                                self.assertLogs("cli.azure.cli.core.azclierror", level=level) as errors, \
                                self.assertLogs("az_command_data_logger", level=level) as command_errors:
                            try:
                                collect_logs_indirect(
                                    self.cmd, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z",
                                    r"\\fileserver\logs", username="operator", password=password,
                                )
                            except AzureResponseError as error:
                                rendered_traceback = traceback.format_exc()
                                handle_exception(error)
                            else:
                                self.fail("Expected a safe transport error.")

                        output = "\n".join(errors.output + command_errors.output) + rendered_traceback
                        self.assertIn("Log collection request failed", output)
                        self.assertNotIn(password, output)
                        self.assertNotIn("operation-signature-secret", output)
                        self.assertNotIn("direct cause", rendered_traceback)
                        if failing_method == "GET":
                            self.assertEqual(requests[-1].url, signed_url)


class LogCollectionCustomTest(TestCase):

    def setUp(self):
        from azure.cli.core import _session
        # CLI invocation tests initialize global sessions with temporary configuration paths.
        for session in vars(_session).values():
            if isinstance(session, _session.Session):
                session_patch = patch.dict(vars(session), deepcopy(vars(session)), clear=True)
                session_patch.start()
                self.addCleanup(session_patch.stop)
        subscription_patch = patch("azext_edgeoperator.custom.get_subscription_id")
        subscription_patch.start().return_value = SUBSCRIPTION_ID
        self.addCleanup(subscription_patch.stop)
        request_patch = patch("azext_edgeoperator.custom.send_raw_request")
        self.send_raw_request = request_patch.start()
        self.addCleanup(request_patch.stop)
        sleep_patch = patch("azext_edgeoperator.custom.time.sleep")
        self.sleep = sleep_patch.start()
        self.addCleanup(sleep_patch.stop)
        self.cli_ctx = Mock()
        self.cli_ctx.cloud.endpoints.resource_manager = "https://management.example.com/"
        self.cmd = Mock(cli_ctx=self.cli_ctx)

    def _sent_body(self, index=0):
        return json.loads(self.send_raw_request.call_args_list[index].kwargs["body"])

    def _accepted(self, retry_after="5"):
        return _response(headers={"Azure-AsyncOperation": STATUS_URL, "Retry-After": retry_after})

    def _completed_collection(self):
        job = {"id": JOB_RESOURCE_ID, "name": JOB_ID, "properties": {"provisioningState": "Succeeded"}}
        self.send_raw_request.side_effect = [
            self._accepted(),
            _response({"status": "Succeeded", "properties": {"resourceId": JOB_RESOURCE_ID}}),
            _response(job),
        ]
        return job

    def test_collect_waits_and_returns_resulting_job(self):
        job = {"id": JOB_RESOURCE_ID, "name": JOB_ID, "properties": {"provisioningState": "Succeeded"}}
        self.send_raw_request.side_effect = [
            self._accepted(),
            _response({"status": "InProgress"}, {"Retry-After": "2"}),
            _response({"status": "Succeeded", "properties": {"resourceId": JOB_RESOURCE_ID}}),
            _response(job),
        ]

        result = collect_logs(self.cmd, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z", filter_roles=["Agents"])

        self.assertEqual(result, job)
        post, first_poll, second_poll, get_job = self.send_raw_request.call_args_list
        self.assertEqual(post.args, (self.cli_ctx, "POST", PROVIDER_URL + "collectLogs?api-version=" + API_VERSION))
        self.assertEqual(self._sent_body(), {
            "logRangeStartTime": "2026-01-01T00:00:00Z",
            "logRangeEndTime": "2026-01-02T00:00:00Z",
            "filterRoles": ["Agents"],
        })
        self.assertEqual(first_poll, call(self.cli_ctx, "GET", STATUS_URL))
        self.assertEqual(second_poll, call(self.cli_ctx, "GET", STATUS_URL))
        self.assertEqual(get_job, call(self.cli_ctx, "GET", JOB_RESOURCE_ID + "?api-version=" + API_VERSION))
        self.assertEqual(self.sleep.call_args_list, [call(5), call(2)])

    def test_collect_uses_default_poll_interval_without_valid_retry_after(self):
        self.send_raw_request.side_effect = [
            self._accepted(retry_after="soon"),
            _response({"status": "Succeeded", "properties": {"resourceId": JOB_RESOURCE_ID}}),
            _response({}),
        ]

        collect_logs(self.cmd, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z")

        self.sleep.assert_called_once_with(30)

    def test_collect_accepts_json_null_body(self):
        job = self._completed_collection()
        accepted = self._accepted()
        accepted.content = b"null"
        self.send_raw_request.side_effect = [
            accepted,
            _response({"status": "Succeeded", "properties": {"resourceId": JOB_RESOURCE_ID}}),
            _response(job),
        ]

        result = collect_logs(self.cmd, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z")

        self.assertEqual(result, job)
        accepted.json.assert_not_called()
        self.assertEqual(self.send_raw_request.call_count, 3)

    def test_collect_no_wait_sanitizes_operation_url(self):
        base = "https://management.example.com/providers/Microsoft.EdgeOperator/locations/local/operationStatuses/op1*ABC123"
        for query, expected in (
            ("?api-version=2026-06-01-preview&sig=secret&token=secret#fragment",
             "?api-version=2026-06-01-preview"),
            ("?sig=secret", "?api-version=" + API_VERSION),
        ):
            for body in (None, {"properties": {"resourceId": JOB_RESOURCE_ID}}):
                with self.subTest(query=query, body=body):
                    accepted = _response(body, {"Azure-AsyncOperation": base + query})
                    if body is None:
                        accepted.content = b"null"
                    self.send_raw_request.reset_mock(side_effect=True)
                    self.send_raw_request.return_value = accepted

                    result = collect_logs(
                        self.cmd, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z", no_wait=True,
                    )

                    self.assertEqual(result, {"status": "Accepted", "operationStatusUrl": base + expected})
                    self.send_raw_request.assert_called_once()
                    accepted.json.assert_not_called()
                    self.sleep.assert_not_called()

    def test_collect_no_wait_requires_operation_url(self):
        self.send_raw_request.return_value = _response()
        with self.assertRaisesRegex(AzureResponseError, "Azure-AsyncOperation"):
            collect_logs(self.cmd, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z", no_wait=True)
        self.send_raw_request.assert_called_once()
        self.sleep.assert_not_called()

    def test_cli_returns_completed_job_or_acceptance(self):
        from azure.cli.core import AzCli, MainCommandsLoader
        from azure.cli.core.commands import AzCliCommandInvoker
        from azure.cli.core.parser import AzCliCommandParser
        from azure.cli.core._help import AzCliHelp
        from azure.cli.core._output import AzOutputProducer
        from azext_edgeoperator import EdgeOperatorCommandsLoader

        class LocalCommandsLoader(MainCommandsLoader):
            def load_command_table(self, args):
                loader = EdgeOperatorCommandsLoader(self.cli_ctx)
                self.command_table.update(loader.load_command_table(args))
                self.cmd_to_loader_map = {name: [loader] for name in self.command_table}
                return self.command_table

        for command in ("collect", "collect-indirect"):
            for no_wait in (False, True):
                with self.subTest(command=command, no_wait=no_wait), \
                        tempfile.TemporaryDirectory(prefix="edgeoperator-cli-test-") as config:
                    cli = AzCli(
                        cli_name="az", config_dir=config, config_env_var_prefix="AZURE",
                        commands_loader_cls=LocalCommandsLoader, invocation_cls=AzCliCommandInvoker,
                        parser_cls=AzCliCommandParser, output_cls=AzOutputProducer, help_cls=AzCliHelp,
                    )
                    cli.cloud.endpoints.resource_manager = "https://management.example.com/"
                    self.send_raw_request.reset_mock()
                    self.sleep.reset_mock()
                    job = self._completed_collection()
                    args = [
                        "aldo", "log-collection", command,
                        "--log-range-start-time", "2026-01-01T00:00:00Z",
                        "--log-range-end-time", "2026-01-02T00:00:00Z",
                        "--output", "json",
                    ]
                    if command == "collect-indirect":
                        args.extend(["--save-to-path", "C:\\Logs"])
                    output = io.StringIO()

                    if no_wait:
                        args.append("--no-wait")
                        self.assertEqual(cli.invoke(args, out_file=output), 0)
                        self.assertEqual(json.loads(output.getvalue()), {
                            "status": "Accepted", "operationStatusUrl": STATUS_URL.split("&")[0],
                        })
                        self.send_raw_request.assert_called_once()
                        self.sleep.assert_not_called()
                        self.send_raw_request.reset_mock()
                        self.send_raw_request.side_effect = [
                            _response({"status": "Running"}, {"Retry-After": "2"}),
                            _response({"status": "Succeeded", "properties": {"resourceId": JOB_RESOURCE_ID}}),
                            _response(job),
                        ]
                        output = io.StringIO()
                        self.assertEqual(cli.invoke([
                            "aldo", "log-collection", "wait", "--operation-status-url",
                            STATUS_URL.split("&")[0], "--output", "json",
                        ], out_file=output), 0)
                        self.assertEqual(json.loads(output.getvalue()), job)
                        self.assertEqual(self.send_raw_request.call_count, 3)
                        self.sleep.assert_called_once_with(2)
                        continue

                    self.assertEqual(cli.invoke(args, out_file=output), 0)

                    self.assertEqual(json.loads(output.getvalue()), job)
                    self.assertNotIn(STATUS_URL, output.getvalue())
                    self.assertEqual(self.send_raw_request.call_count, 3)
                    self.assertEqual(self.send_raw_request.call_args_list[1].args[1:], ("GET", STATUS_URL))
                    self.sleep.assert_called_once_with(5)
                    self.send_raw_request.reset_mock(side_effect=True)
                    for obsolete_args in (
                        ["--job-id", JOB_ID], ["--name", JOB_ID], ["-n", JOB_ID],
                        ["--created"], ["--deleted"], ["--updated"], ["--exists"],
                        ["--custom", "properties.provisioningState=='Succeeded'"],
                    ):
                        with self.subTest(obsolete_args=obsolete_args), self.assertRaises(SystemExit) as caught:
                            cli.invoke([
                                "aldo", "log-collection", "wait",
                                "--operation-status-url", STATUS_URL.split("&")[0],
                            ] + obsolete_args, out_file=io.StringIO())
                        self.assertEqual(caught.exception.code, 2)
                    with self.assertRaises(SystemExit) as caught:
                        cli.invoke(["aldo", "log-collection", "wait"], out_file=io.StringIO())
                    self.assertEqual(caught.exception.code, 2)
                    self.send_raw_request.assert_not_called()
                    with patch("sys.stdout", new_callable=io.StringIO) as help_output, \
                            self.assertRaises(SystemExit) as caught:
                        cli.invoke(["aldo", "log-collection", "wait", "--help"])
                    self.assertEqual(caught.exception.code, 0)
                    help_text = help_output.getvalue()
                    self.assertIn("--operation-status-url", help_text)
                    self.assertIn("--interval", help_text)
                    self.assertEqual(help_text.count("Default: 3600."), 1)
                    for obsolete in ("--job-id", "--created", "--deleted", "--updated", "--exists", "--custom"):
                        self.assertNotIn(obsolete, help_text)

    def test_wait_operation_uses_active_cloud_and_preserves_operation_name(self):
        operation_url = (
            "https://armmanagement.example.com/providers/Microsoft.EdgeOperator/locations/local/"
            "operationStatuses/op1*ABC123?api-version=2026-06-01-preview&sig=secret"
        )
        job = {"id": JOB_RESOURCE_ID, "name": JOB_ID}
        self.send_raw_request.side_effect = [
            _response({"status": "Running"}, {"Retry-After": "7"}),
            _response({
                "status": "Succeeded", "resourceId": "/not-the-collection",
                "properties": {"resourceId": JOB_RESOURCE_ID},
            }),
            _response(job),
        ]
        result = wait_log_collection(self.cmd, operation_status_url=operation_url)
        expected = operation_url.replace("armmanagement.example.com", "management.example.com").split("&")[0]
        self.assertEqual(result, job)
        self.assertEqual(self.send_raw_request.call_args_list, [
            call(self.cli_ctx, "GET", expected), call(self.cli_ctx, "GET", expected),
            call(self.cli_ctx, "GET", JOB_RESOURCE_ID + "?api-version=" + API_VERSION),
        ])
        self.sleep.assert_called_once_with(7)

    def test_wait_operation_reports_failures_and_missing_results(self):
        for operation, message in (
            ({"status": "Failed", "error": {"code": "CollectionFailed", "message": "Disk full."}}, "Disk full"),
            ({"status": "Canceled"}, "Canceled"),
            ({"status": "Succeeded"}, "properties.resourceId"),
            (None, "did not contain a status"),
        ):
            with self.subTest(operation=operation):
                self.send_raw_request.reset_mock(side_effect=True)
                self.send_raw_request.return_value = _response(operation)
                with self.assertRaisesRegex(AzureResponseError, message):
                    wait_log_collection(self.cmd, operation_status_url=STATUS_URL)
                self.send_raw_request.assert_called_once()

    def test_wait_validates_arguments_before_requesting(self):
        for args, error in (
            ({"operation_status_url": STATUS_URL, "timeout": 0}, InvalidArgumentValueError),
            ({"operation_status_url": STATUS_URL, "interval": 0}, InvalidArgumentValueError),
            ({"operation_status_url": "http://example.com/anything"}, InvalidArgumentValueError),
            ({"operation_status_url": "https://example.com/subscriptions/test"}, InvalidArgumentValueError),
        ):
            with self.subTest(args=args), self.assertRaises(error):
                wait_log_collection(self.cmd, **args)
        self.send_raw_request.assert_not_called()

    @patch("azext_edgeoperator.custom.time.monotonic", side_effect=[0, 0, 2])
    def test_wait_operation_timeout(self, _):
        self.send_raw_request.return_value = _response({"status": "Running"})
        with self.assertRaisesRegex(AzureResponseError, "timed out"):
            wait_log_collection(self.cmd, operation_status_url=STATUS_URL, timeout=1)
        self.send_raw_request.assert_called_once()
        self.cli_ctx.get_progress_controller.return_value.end.assert_called_once()

    def test_wait_operation_interval_override(self):
        self.send_raw_request.side_effect = [
            _response({"status": "Running"}, {"Retry-After": "7"}),
            _response({"status": "Succeeded", "properties": {"resourceId": JOB_RESOURCE_ID}}),
            _response({"name": JOB_ID}),
        ]
        wait_log_collection(self.cmd, operation_status_url=STATUS_URL, interval=3)
        self.sleep.assert_called_once_with(3)

    def test_wait_operation_preserves_http_errors(self):
        for status_code in (404, 403, 500):
            with self.subTest(status_code=status_code):
                response = Response()
                response.status_code = status_code
                error = HTTPError("Request failed.", response)
                self.send_raw_request.reset_mock(side_effect=True)
                self.send_raw_request.side_effect = error

                with self.assertRaises(HTTPError) as caught:
                    wait_log_collection(self.cmd, operation_status_url=STATUS_URL)

                self.assertIs(caught.exception, error)
                self.send_raw_request.assert_called_once()
                self.sleep.assert_not_called()

    def test_show_preserves_not_found_error(self):
        response = Response()
        response.status_code = 404
        error = HTTPError("Job not found.", response)
        self.send_raw_request.side_effect = error

        with self.assertRaises(HTTPError) as caught:
            show_log_collection(self.cmd, JOB_ID)

        self.assertIs(caught.exception, error)
        self.send_raw_request.assert_called_once()

    def test_collect_raises_when_operation_fails(self):
        self.send_raw_request.side_effect = [
            self._accepted(),
            _response({"status": "Failed", "error": {"code": "CollectionFailed", "message": "Disk full."}}),
        ]

        with self.assertRaisesRegex(AzureResponseError, "Failed.*CollectionFailed: Disk full."):
            collect_logs(self.cmd, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z")

    def test_collect_raises_without_async_operation_header(self):
        self.send_raw_request.return_value = _response(headers={"Location": STATUS_URL})

        with self.assertRaisesRegex(AzureResponseError, "Azure-AsyncOperation"):
            collect_logs(self.cmd, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z")

    def test_collect_raises_without_result_resource_id(self):
        operation = {"status": "Succeeded"}
        self.send_raw_request.side_effect = [self._accepted(), _response(operation)]

        with self.assertRaisesRegex(AzureResponseError, "properties.resourceId"):
            collect_logs(self.cmd, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z")
        self.assertEqual(self.send_raw_request.call_count, 2)

    def test_collect_raises_when_operation_is_canceled(self):
        self.send_raw_request.side_effect = [self._accepted(), _response({"status": "Canceled"})]

        with self.assertRaisesRegex(AzureResponseError, "Canceled"):
            collect_logs(self.cmd, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z")
        self.assertEqual(self.send_raw_request.call_count, 2)

    def test_collect_normalizes_dates_to_utc(self):
        self._completed_collection()

        collect_logs(self.cmd, "2026-01-01T02:00:00+02:00", "2026-01-02T00:00:00")

        self.assertEqual(self._sent_body(), {
            "logRangeStartTime": "2026-01-01T00:00:00Z",
            "logRangeEndTime": "2026-01-02T00:00:00Z",
        })

    def test_collect_rejects_invalid_time_range(self):
        for log_range_start_time, log_range_end_time, message in (
            ("2026-01-02T00:00:00Z", "2026-01-01T00:00:00Z", "--log-range-end-time must be later"),
            ("2026-01-01T00:00:00Z", "2026-01-01T00:00:00Z", "--log-range-end-time must be later"),
            ("yesterday", "2026-01-01T00:00:00Z", "--log-range-start-time must be an ISO 8601"),
            ("2026-01-01T00:00:00Z", "tomorrow", "--log-range-end-time must be an ISO 8601"),
        ):
            with self.subTest(log_range_start_time=log_range_start_time, log_range_end_time=log_range_end_time):
                with self.assertRaisesRegex(InvalidArgumentValueError, message):
                    collect_logs(self.cmd, log_range_start_time, log_range_end_time)
        self.send_raw_request.assert_not_called()

    def test_collect_indirect_sends_destination_and_credentials(self):
        job = self._completed_collection()

        result = collect_logs_indirect(
            self.cmd, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z", "C:\\Logs\\IndirectCollection",
            username="operator", password="secret", filter_roles=["Agents"]
        )

        self.assertEqual(result, job)
        self.assertEqual(self.send_raw_request.call_args_list[0].args[2],
                         PROVIDER_URL + "collectLogsIndirect?api-version=" + API_VERSION)
        self.assertEqual(self._sent_body(), {
            "logRangeStartTime": "2026-01-01T00:00:00Z",
            "logRangeEndTime": "2026-01-02T00:00:00Z",
            "saveToPath": "C:\\Logs\\IndirectCollection",
            "userName": "operator",
            "userPassword": "secret",
            "filterRoles": ["Agents"],
        })

    def test_collect_indirect_omits_credentials_when_not_given(self):
        self._completed_collection()

        collect_logs_indirect(self.cmd, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z", "C:\\Logs")

        self.assertNotIn("userName", self._sent_body())
        self.assertNotIn("userPassword", self._sent_body())

    def test_collect_indirect_waits_and_fetches_exact_result(self):
        job = {"id": JOB_RESOURCE_ID, "name": JOB_ID, "properties": {"provisioningState": "Succeeded"}}
        self.send_raw_request.side_effect = [
            self._accepted(),
            _response({"status": "Succeeded", "properties": {"resourceId": JOB_RESOURCE_ID}}),
            _response(job),
        ]

        result = collect_logs_indirect(
            self.cmd, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z", "C:\\Logs",
        )

        self.assertEqual(result, job)
        self.assertEqual(self.send_raw_request.call_count, 3)
        self.assertEqual(self.send_raw_request.call_args_list[1:], [
            call(self.cli_ctx, "GET", STATUS_URL),
            call(self.cli_ctx, "GET", JOB_RESOURCE_ID + "?api-version=" + API_VERSION),
        ])

    @patch("knack.prompting.prompt_pass", return_value="prompted")
    def test_collect_indirect_prompts_for_missing_password(self, prompt_pass):
        self._completed_collection()

        collect_logs_indirect(self.cmd, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z", "C:\\Logs",
                              username="operator")

        prompt_pass.assert_called_once()
        self.assertEqual(self._sent_body()["userPassword"], "prompted")

    def test_collect_indirect_requires_password_without_terminal(self):
        from knack.prompting import NoTTYException
        with patch("knack.prompting.prompt_pass", side_effect=NoTTYException):
            with self.assertRaisesRegex(RequiredArgumentMissingError, "--password"):
                collect_logs_indirect(self.cmd, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z", "C:\\Logs",
                                      username="operator")
        self.send_raw_request.assert_not_called()

    def test_collect_indirect_rejects_empty_destination(self):
        with self.assertRaisesRegex(InvalidArgumentValueError, "--save-to-path"):
            collect_logs_indirect(self.cmd, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z", "  ")
        self.send_raw_request.assert_not_called()

    def test_show_gets_job_by_guid(self):
        result = show_log_collection(self.cmd, JOB_ID)

        self.send_raw_request.assert_called_once_with(
            self.cli_ctx, "GET", PROVIDER_URL + "logCollections/{}?api-version={}".format(JOB_ID, API_VERSION)
        )
        self.assertEqual(result, self.send_raw_request.return_value.json.return_value)

    def test_show_rejects_non_guid_job_id(self):
        with self.assertRaisesRegex(InvalidArgumentValueError, "GUID"):
            show_log_collection(self.cmd, "not-a-guid")
        self.send_raw_request.assert_not_called()

    def test_show_normalizes_job_id(self):
        self.send_raw_request.return_value = _response({
            "name": JOB_ID, "properties": {"provisioningState": "Succeeded"},
        })
        for job_id in (JOB_ID.upper(), JOB_ID.replace("-", ""), "{" + JOB_ID + "}"):
            with self.subTest(job_id=job_id):
                self.send_raw_request.reset_mock()
                show_log_collection(self.cmd, job_id)
                self.send_raw_request.assert_called_once_with(
                    self.cli_ctx, "GET",
                    PROVIDER_URL + "logCollections/{}?api-version={}".format(JOB_ID, API_VERSION),
                )

    def test_list_encodes_log_range_start_time_and_follows_next_link(self):
        next_link = PROVIDER_URL + "logCollections?api-version=" + API_VERSION + "&page=2"
        self.send_raw_request.side_effect = [
            _response({"value": [{"name": "job1"}], "nextLink": next_link}),
            _response({"value": [{"name": "job2"}]}),
        ]

        result = list_log_collections(self.cmd, "2026-01-01T00:00:00+00:00")

        self.assertEqual(result, [{"name": "job1"}, {"name": "job2"}])
        self.assertEqual(self.send_raw_request.call_args_list, [
            call(self.cli_ctx, "GET", PROVIDER_URL + "logCollections?api-version={}&logRangeStartTime={}".format(
                API_VERSION, "2026-01-01T00%3A00%3A00Z")),
            call(self.cli_ctx, "GET", next_link),
        ])

    def test_list_table_format(self):
        rows = transform_log_collection_list([{
            "name": JOB_ID,
            "properties": {"provisioningState": "Succeeded", "state": "Completed", "jobType": "OnDemand",
                           "jobStartTime": "2026-01-01T00:00:00Z", "jobEndTime": None},
        }, {"name": "job-without-properties"}])

        self.assertEqual(list(rows[0].items()), [
            ("Name", JOB_ID), ("ProvisioningState", "Succeeded"), ("State", "Completed"),
            ("JobType", "OnDemand"), ("JobStartTime", "2026-01-01T00:00:00Z"), ("JobEndTime", None),
        ])
        self.assertEqual(rows[1]["Name"], "job-without-properties")
        self.assertIsNone(rows[1]["State"])

    def test_show_preserves_renamed_job_timestamps(self):
        properties = {
            "jobStartTime": "2026-01-02T01:00:00Z",
            "jobEndTime": "2026-01-02T01:01:00Z",
            "collectionStartTime": "2026-01-02T01:00:01Z",
            "collectionEndTime": "2026-01-02T01:00:59Z",
            "logRangeStartTime": "2026-01-01T00:00:00Z",
            "logRangeEndTime": "2026-01-02T00:00:00Z",
        }
        job = {"name": JOB_ID, "properties": properties}
        self.send_raw_request.return_value = _response(job)

        result = show_log_collection(self.cmd, JOB_ID)

        self.assertEqual(result, job)
        self.assertEqual(result["properties"], properties)

    def test_log_range_argument_registration(self):
        loader = MagicMock()

        load_arguments(loader, None)

        contexts = loader.argument_context.return_value.__enter__.return_value
        arguments = [item.args[0] for item in contexts.argument.call_args_list]
        self.assertEqual(arguments.count("log_range_start_time"), 2)
        self.assertEqual(arguments.count("log_range_end_time"), 1)
        self.assertNotIn("from_date", arguments)
        self.assertNotIn("to_date", arguments)

    def test_command_groups_preserve_existing_commands_and_add_only_log_collection(self):
        loader = MagicMock()

        load_command_table(loader, None)

        self.assertEqual(loader.command_group.call_args_list, [
            call("aldo system-readiness"),
            call("aldo observability-configuration"),
            call("aldo system-configuration"),
            call("aldo log-collection"),
        ])
        group = loader.command_group.return_value.__enter__.return_value
        group.custom_command.assert_any_call("collect", "collect_logs")
        group.custom_command.assert_any_call("collect-indirect", "collect_logs_indirect")
        group.custom_show_command.assert_any_call("show", "show_log_collection")
        group.custom_command.assert_any_call("list", "list_log_collections",
                                            table_transformer=transform_log_collection_list)
        group.custom_command.assert_any_call("wait", "wait_log_collection")
        group.custom_wait_command.assert_not_called()
