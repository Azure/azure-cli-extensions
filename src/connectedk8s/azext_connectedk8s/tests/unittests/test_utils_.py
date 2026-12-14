# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------
import json
import os
import sys
from base64 import b64encode
from types import SimpleNamespace
from unittest.mock import MagicMock
from urllib.parse import urlunsplit

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../..")))

from azure.cli.core.azclierror import (
    ArgumentUsageError,
    ClientRequestError,
    CLIInternalError,
    FileOperationError,
    InvalidArgumentValueError,
    ManualInterrupt,
    MutuallyExclusiveArgumentError,
    RequiredArgumentMissingError,
    ValidationError,
)

import azext_connectedk8s._constants as consts
import azext_connectedk8s._errors as errors_module
import azext_connectedk8s._utils as utils_module
from azext_connectedk8s._errors import ArcError
from azext_connectedk8s._utils import (
    HelmTimeoutReport,
    _build_helm_timeout_telemetry_properties,
    _collect_timeout_diagnostics_from_events,
    _collect_timeout_diagnostics_from_pods,
    _get_underlying_exception_type,
    _resolve_helm_timeout_classification,
    arm_exception_handler,
    build_helm_timeout_report,
    check_cluster_DNS,
    check_cluster_outbound_connectivity,
    get_advanced_helm_timeout_fault_type,
    get_mcr_path,
    health_check_dp,
    is_helm_timeout_error,
    process_helm_error_detail,
    redact_sensitive_fields_from_string,
    remove_rsa_private_key,
    report_connectedk8s_diagnostic,
    report_connectedk8s_error,
    report_connectedk8s_warning,
    report_helm_timeout_error,
    sanitize_telemetry_exception,
    sanitize_telemetry_payload,
    scrub_proxy_url,
    should_use_secret_injection_flow,
)


def _build_test_proxy_url(username, password):
    # Avoid storing credential-shaped URLs in the test source.
    credentials = f"{username}:{password}"
    return urlunsplit(("http", f"{credentials}@example.com:8080", "", "", ""))


def test_check_provider_registrations_reports_unregistered_provider(monkeypatch):
    cmd = SimpleNamespace(cli_ctx=SimpleNamespace(data={}))
    rp_client = MagicMock()
    rp_client.get.return_value = SimpleNamespace(registration_state="NotRegistered")
    monkeypatch.setattr(
        utils_module, "resource_providers_client", MagicMock(return_value=rp_client)
    )
    monkeypatch.setattr(utils_module, "telemetry", MagicMock())

    with pytest.raises(ValidationError, match=r"\[AZK8S0408\]"):
        utils_module.check_provider_registrations(
            cmd,
            "subscription-id",
            is_gateway_enabled=False,
            is_workload_identity_enabled=False,
        )


def test_check_provider_registrations_continues_when_lookup_fails(monkeypatch):
    cmd = SimpleNamespace(cli_ctx=SimpleNamespace(data={}))
    lookup_error = RuntimeError("provider API unavailable")
    mock_logger = MagicMock()
    monkeypatch.setattr(
        utils_module,
        "resource_providers_client",
        MagicMock(side_effect=lookup_error),
    )
    monkeypatch.setattr(utils_module, "logger", mock_logger)

    utils_module.check_provider_registrations(
        cmd,
        "subscription-id",
        is_gateway_enabled=False,
        is_workload_identity_enabled=False,
    )

    mock_logger.exception.assert_called_once_with(
        "Couldn't check the required provider's registration status"
    )


def test_get_underlying_exception_type_uses_transport_reason():
    underlying = type("NameResolutionError", (Exception,), {})("sensitive endpoint")
    outer = type("MaxRetryError", (Exception,), {"reason": underlying})("retry")

    assert _get_underlying_exception_type(outer) == "NameResolutionError"


def test_get_underlying_exception_type_uses_explicit_cause():
    underlying = PermissionError("sensitive path")
    outer = RuntimeError("wrapper")
    outer.__cause__ = underlying

    assert _get_underlying_exception_type(outer) == "PermissionError"


def test_get_underlying_exception_type_stops_on_cycle():
    outer = RuntimeError("wrapper")
    underlying = OSError("underlying")
    outer.__cause__ = underlying
    underlying.__cause__ = outer

    assert _get_underlying_exception_type(outer) == "OSError"


def test_get_underlying_exception_type_is_bounded():
    exception = type("E" * 256, (Exception,), {})("sensitive detail")

    assert _get_underlying_exception_type(exception) == "E" * 128


def test_remove_rsa_private_key():
    _header = "-----BEGIN " + "RSA PRIVATE KEY" + "-----"
    _footer = "-----END " + "RSA PRIVATE KEY" + "-----"
    input_text = f"Error: {_header}\nFAKE_KEY_DATA_FOR_TESTING\n{_footer}"
    expected_output = "Error: [RSA PRIVATE KEY REMOVED]"
    assert remove_rsa_private_key(input_text) == expected_output

    input_text_no_key = "Error: No RSA key here"
    assert remove_rsa_private_key(input_text_no_key) == input_text_no_key


def test_scrub_proxy_url_with_url():
    proxy_url = _build_test_proxy_url("proxy", "pass")
    redacted_proxy_url = _build_test_proxy_url("[REDACTED]", "[REDACTED]")
    input_text = f"text with proxy URL {proxy_url} in it"
    expected_output = f"text with proxy URL {redacted_proxy_url} in it"
    assert scrub_proxy_url(input_text) == expected_output


def test_scrub_proxy_url_without_url():
    input_text = "text without proxy URL"
    assert scrub_proxy_url(input_text) == input_text


def test_process_helm_error_detail():
    _header = "-----BEGIN " + "RSA PRIVATE KEY" + "-----"
    _footer = "-----END " + "RSA PRIVATE KEY" + "-----"
    proxy_url = _build_test_proxy_url("proxy", "pass")
    redacted_proxy_url = _build_test_proxy_url("[REDACTED]", "[REDACTED]")
    input_text = (
        f"Some text\n{_header}\nkey\n{_footer}\nwith proxy URL {proxy_url} in it"
    )
    expected_output = (
        "Some text\n[RSA PRIVATE KEY REMOVED]\n"
        f"with proxy URL {redacted_proxy_url} in it"
    )
    assert process_helm_error_detail(input_text) == expected_output


def test_process_helm_error_detail_no_changes():
    input_text = "Some text without RSA key or proxy URL"
    assert process_helm_error_detail(input_text) == input_text


def test_redact_sensitive_fields_from_string():
    sensitive_fields = ("user" + "name", "pass" + "word", "to" + "ken")
    input_text = "\n".join(f"{field}: test-value" for field in sensitive_fields)
    expected_output = "username: [REDACTED]\npassword: [REDACTED]\ntoken: [REDACTED]"
    assert redact_sensitive_fields_from_string(input_text) == expected_output

    input_text_no_sensitive = "No sensitive data here"
    assert (
        redact_sensitive_fields_from_string(input_text_no_sensitive)
        == input_text_no_sensitive
    )

    input_text_partial = "\n".join(
        (
            f"{sensitive_fields[0]}: test-value",
            "hello_data: safe",
            f"{sensitive_fields[1]}: test-value",
        )
    )
    expected_output_partial = (
        "username: [REDACTED]\nhello_data: safe\npassword: [REDACTED]"
    )
    assert (
        redact_sensitive_fields_from_string(input_text_partial)
        == expected_output_partial
    )


def test_redact_sensitive_fields_handles_json_and_case_variants():
    input_text = json.dumps(
        {
            "Token": "short-secret",
            "PASSWORD": "mixed case secret",
            "token_status": "unchanged",
            "safe": "unchanged",
        }
    )

    sanitized = redact_sensitive_fields_from_string(input_text)

    assert json.loads(sanitized) == {
        "Token": "[REDACTED]",
        "PASSWORD": "[REDACTED]",
        "token_status": "unchanged",
        "safe": "unchanged",
    }


def test_get_mcr_path():
    input_active_directory = "login.microsoftonline.com"
    expected_output = "mcr.microsoft.com"
    assert get_mcr_path(input_active_directory) == expected_output

    input_active_directory = "login.microsoftonline.us"
    expected_output = "mcr.microsoft.com"
    assert get_mcr_path(input_active_directory) == expected_output

    input_active_directory = "login.chinacloudapi.cn"
    expected_output = "mcr.microsoft.com"
    assert get_mcr_path(input_active_directory) == expected_output

    input_active_directory = "https://login.microsoftonline.microsoft.foo"
    expected_output = "mcr.microsoft.foo"
    assert get_mcr_path(input_active_directory) == expected_output

    input_active_directory = "https://login.microsoftonline.some.cloud.bar"
    expected_output = "mcr.microsoft.some.cloud.bar"
    assert get_mcr_path(input_active_directory) == expected_output


def test_is_helm_timeout_error():
    assert is_helm_timeout_error("Error: timed out waiting for the condition")
    assert is_helm_timeout_error("context deadline exceeded")
    assert not is_helm_timeout_error("Error: forbidden")


def test_collect_timeout_diagnostics_from_pods_image_pull_and_crashloop():
    pods = [
        SimpleNamespace(
            metadata=SimpleNamespace(name="config-agent-123"),
            status=SimpleNamespace(
                phase="Pending",
                init_container_statuses=None,
                container_statuses=[
                    SimpleNamespace(
                        name="config-agent",
                        ready=False,
                        restart_count=0,
                        state=SimpleNamespace(
                            waiting=SimpleNamespace(
                                reason="ImagePullBackOff",
                                message="failed to pull image",
                            )
                        ),
                    )
                ],
            ),
        ),
        SimpleNamespace(
            metadata=SimpleNamespace(name="clusteridentityoperator-123"),
            status=SimpleNamespace(
                phase="Running",
                init_container_statuses=None,
                container_statuses=[
                    SimpleNamespace(
                        name="clusteridentityoperator",
                        ready=False,
                        restart_count=4,
                        state=SimpleNamespace(
                            waiting=SimpleNamespace(
                                reason="CrashLoopBackOff",
                                message="back-off restarting failed container",
                            )
                        ),
                    )
                ],
            ),
        ),
    ]

    evidence, classifications = _collect_timeout_diagnostics_from_pods(pods)

    assert "ImagePullFailure" in classifications
    assert "CrashLoopBackOff" in classifications
    assert any("ImagePullBackOff" in item for item in evidence)
    assert any("CrashLoopBackOff" in item for item in evidence)


def test_collect_timeout_diagnostics_from_events_cluster_constraints():
    events = [
        SimpleNamespace(
            type="Warning",
            reason="FailedScheduling",
            message="0/3 nodes are available: 3 Insufficient cpu.",
            involved_object=SimpleNamespace(name="clusteridentityoperator-123"),
            last_timestamp="2026-07-01T00:00:00Z",
            event_time=None,
            metadata=SimpleNamespace(creation_timestamp=None),
        )
    ]

    evidence, classifications = _collect_timeout_diagnostics_from_events(events)

    assert "ClusterResourceOrSchedulingConstraint" in classifications
    assert any("Insufficient cpu" in item for item in evidence)


def test_collect_timeout_diagnostics_from_events_missing_kap_secret_is_key_sync():
    events = [
        SimpleNamespace(
            type="Warning",
            reason="FailedMount",
            message=(
                'MountVolume.SetUp failed for volume "kube-aad-proxy-tls" : '
                'secret "kube-aad-proxy-certificate" not found'
            ),
            involved_object=SimpleNamespace(name="kube-aad-proxy-123"),
            last_timestamp="2026-07-01T00:00:00Z",
            event_time=None,
            metadata=SimpleNamespace(creation_timestamp=None),
        )
    ]

    evidence, classifications = _collect_timeout_diagnostics_from_events(events)

    assert "KeyPairOrIdentityCertificateSync" in classifications
    assert "MissingKubeAadProxyCertificateSecret" in classifications
    assert any("kube-aad-proxy-certificate" in item for item in evidence)


def test_build_helm_timeout_telemetry_properties_marks_classifications():
    properties = _build_helm_timeout_telemetry_properties(
        {"ImagePullFailure", "CrashLoopBackOff"},
        evidence_count=2,
        diagnostics_status="Collected",
        helm_operation="install",
    )

    assert properties["Context.Default.AzureCLI.helmTimeout"] == "true"
    assert properties["Context.Default.AzureCLI.helmOperation"] == "install"
    assert (
        properties["Context.Default.AzureCLI.helmTimeoutClassification"]
        == "ImagePullFailure"
    )
    assert properties["Context.Default.AzureCLI.helmTimeoutEvidenceCount"] == "2"
    assert properties["Context.Default.AzureCLI.helmTimeoutImagePullFailure"] == "true"
    assert (
        properties["Context.Default.AzureCLI.helmTimeoutGenericHelmTimeout"] == "false"
    )
    assert (
        properties["Context.Default.AzureCLI.helmTimeoutPendingOrUnschedulable"]
        == "false"
    )


def test_resolve_helm_timeout_classification_priority():
    assert (
        _resolve_helm_timeout_classification(
            {"ImagePullFailure", "KeyPairOrIdentityCertificateSync"}
        )
        == "ImagePullFailure"
    )
    assert (
        _resolve_helm_timeout_classification(
            {"ImagePullFailure", "PendingOrUnschedulable"}
        )
        == "ImagePullFailure"
    )
    assert (
        _resolve_helm_timeout_classification(
            {
                "ClusterResourceOrSchedulingConstraint",
                "KeyPairOrIdentityCertificateSync",
            }
        )
        == "PendingOrUnschedulable"
    )
    assert (
        _resolve_helm_timeout_classification({"CrashLoopBackOff"})
        == "GenericHelmTimeout"
    )


def test_get_advanced_helm_timeout_fault_type_from_error_message():
    error_message = (
        "context deadline exceeded\n\n"
        "Read-only cluster checks after Helm timeout:\n"
        "[AZK8S0309] Azure Arc agent identity/certificate sync did not finish "
        "before the Helm timeout."
    )

    assert (
        get_advanced_helm_timeout_fault_type(error_message)
        == "helm-timeout-cluster-identity-error"
    )


@pytest.mark.parametrize(
    "release_train,agent_version,expected",
    [
        # Stable train, agents older than 1.35.3 must use the legacy flow
        # (helm value injection) to avoid zeroing out the secret.
        ("stable", "1.35.2", False),
        ("stable", "1.34.9", False),
        ("stable", "1.20.0", False),
        ("STABLE", "1.14.0", False),
        # Stable train at or above the cutoff uses the secure flow.
        ("stable", "1.35.3", True),
        ("stable", "1.36.2", True),
        ("stable", "2.0.0", True),
        # Preview train uses 1.35.3-preview as the cutoff (same scheme).
        ("preview", "1.34.0", False),
        ("preview", "1.35.2-preview", False),
        ("preview", "1.35.3-preview", True),
        ("preview", "1.36.0-preview", True),
        ("PREVIEW", "1.20.0", False),
        # Dev-suffixed agent versions always use the secure flow, regardless of
        # the release train DP attributed them to.
        ("preview", "0.2.5738-dev", True),
        ("stable", "0.2.6689-dev", True),
        ("STABLE", "1.34.0-DEV", True),
        (None, "0.2.5738-dev", True),
        # Missing version on a gated train -> safe default (legacy flow).
        ("stable", None, False),
        ("preview", "", False),
        # Missing release train defaults to "stable".
        (None, "1.34.0", False),
        (None, "1.35.3", True),
        # Unparseable version on a gated train -> safe default (legacy flow).
        ("stable", "not-a-version", False),
    ],
)
def test_should_use_secret_injection_flow(release_train, agent_version, expected):
    assert should_use_secret_injection_flow(release_train, agent_version) is expected


def test_arc_error_requires_code_name_message_and_fault_type():
    valid = {
        "code": "AZK8S0009",
        "name": "TestError",
        "message": "Test message.",
        "fault_type": "test-error",
    }
    for field in valid:
        invalid = valid.copy()
        invalid[field] = ""
        with pytest.raises(ValueError):
            ArcError(**invalid)


def test_arc_error_formats_optional_tsg_link():
    error = ArcError(
        code="AZK8S0009",
        name="TestError",
        message="Test message: {details}",
        fault_type="test-error",
        tsg_link="https://aka.ms/connectedk8s-test",
    )

    assert error.format(details="details") == (
        "[AZK8S0009] TestError: Test message: details\n"
        "Troubleshooting: https://aka.ms/connectedk8s-test"
    )


def test_error_catalog_contains_allocated_codes_and_fault_type_aliases():
    expected_codes = {
        *(f"AZK8S{code:04d}" for code in range(1, 4)),
        *(f"AZK8S{code:04d}" for code in range(100, 108)),
        *(f"AZK8S{code:04d}" for code in range(200, 207)),
        "AZK8S0208",
        "AZK8S0209",
        "AZK8S0210",
        "AZK8S0211",
        *(f"AZK8S{code:04d}" for code in range(300, 310)),
        *(f"AZK8S{code:04d}" for code in range(400, 410)),
        *(f"AZK8S{code:04d}" for code in range(500, 516)),
        *(f"AZK8S{code:04d}" for code in range(600, 608)),
        *(f"AZK8S{code:04d}" for code in range(700, 703)),
        *(f"AZK8S{code:04d}" for code in range(800, 806)),
    }
    assert set(errors_module.ERROR_CATALOG) == expected_codes
    assert (
        errors_module.get_error("AZK8S0805")
        is errors_module.CLUSTER_CREDENTIALS_GET_FAILED
    )
    assert (
        errors_module.get_error_by_fault_type(
            errors_module.consts.Custom_Locations_OID_Fetch_Fault_Type_CLOid_None
        )
        is errors_module.CUSTOM_LOCATIONS_OID_FETCH_FAILED
    )
    assert (
        errors_module.get_error_by_fault_type(
            errors_module.consts.Get_Helm_Values_Failed
        )
        is errors_module.HELM_VALUES_GET_FAILED
    )
    assert (
        errors_module.get_error_by_fault_type(
            errors_module.consts.Helm_Client_Error_Type
        )
        is errors_module.HELM_CLIENT_ERROR
    )


def test_arc_cluster_configmap_read_error_uses_existing_code():
    error = errors_module.get_error("AZK8S0201")

    assert error is errors_module.ARC_CLUSTER_CONFIGMAP_READ_FAILED
    assert error.code == "AZK8S0201"
    assert error.name == "ArcClusterConfigMapReadFailed"
    assert error.fault_type == errors_module.consts.Read_ConfigMap_Fault_Type
    assert error.az_error_cls is ValidationError
    assert error.format(details="Access was denied.") == (
        "[AZK8S0201] ArcClusterConfigMapReadFailed: "
        "Failed to read the Azure Arc cluster registration ConfigMap. "
        "Access was denied."
    )


def test_container_insights_configmap_read_error_uses_new_code():
    error = errors_module.get_error("AZK8S0210")

    assert error is errors_module.CONTAINER_INSIGHTS_CONFIGMAP_READ_FAILED
    assert error.name == "ContainerInsightsConfigMapReadFailed"
    assert (
        error.fault_type
        == errors_module.consts.Container_Insights_ConfigMap_Read_Fault_Type
    )
    assert error.az_error_cls is ValidationError
    assert error.format() == (
        "[AZK8S0210] ContainerInsightsConfigMapReadFailed: "
        "Failed to read the Container Insights ConfigMap."
    )
    assert not hasattr(errors_module, "CONFIGMAP_READ_FAILED")


def test_error_catalog_codes_use_standard_format():
    assert all(
        len(error.code) == 9
        and error.code.startswith("AZK8S")
        and error.code[5:].isdigit()
        for error in errors_module.ALL_ERRORS
    )
    with pytest.raises(ValueError):
        ArcError(
            code="INVALID",
            name="InvalidCode",
            message="Invalid code.",
            fault_type="invalid-code",
        )


def test_error_catalog_fault_types_are_stable_identifiers():
    assert all(
        "{" not in fault_type and "}" not in fault_type
        for error in errors_module.ALL_ERRORS
        for fault_type in error.all_fault_types
    )


def test_non_fatal_catalog_entries_do_not_build_cli_exceptions():
    with pytest.raises(ValueError, match="non-raising diagnostic error"):
        errors_module.DNS_NXDOMAIN.as_error()


def test_error_catalog_uses_proposed_exception_classes():
    non_default_classes = {
        "AZK8S0003": InvalidArgumentValueError,
        "AZK8S0100": InvalidArgumentValueError,
        "AZK8S0101": RequiredArgumentMissingError,
        "AZK8S0102": MutuallyExclusiveArgumentError,
        "AZK8S0103": InvalidArgumentValueError,
        "AZK8S0104": InvalidArgumentValueError,
        "AZK8S0105": ArgumentUsageError,
        "AZK8S0106": InvalidArgumentValueError,
        "AZK8S0107": ValidationError,
        "AZK8S0200": FileOperationError,
        "AZK8S0201": ValidationError,
        "AZK8S0202": ValidationError,
        "AZK8S0205": ValidationError,
        "AZK8S0206": ValidationError,
        "AZK8S0209": ValidationError,
        "AZK8S0210": ValidationError,
        "AZK8S0211": ValidationError,
        "AZK8S0403": ArgumentUsageError,
        "AZK8S0404": ArgumentUsageError,
        "AZK8S0405": ArgumentUsageError,
        "AZK8S0406": ValidationError,
        "AZK8S0408": ValidationError,
        "AZK8S0508": ClientRequestError,
        "AZK8S0602": ValidationError,
        "AZK8S0603": ValidationError,
        "AZK8S0801": ClientRequestError,
        "AZK8S0803": FileOperationError,
        "AZK8S0804": ManualInterrupt,
    }
    non_raising_codes = {
        "AZK8S0301",
        "AZK8S0302",
        "AZK8S0303",
        "AZK8S0304",
        "AZK8S0305",
        "AZK8S0306",
        "AZK8S0307",
        "AZK8S0308",
        "AZK8S0606",
    }

    for code, error in errors_module.ERROR_CATALOG.items():
        if code in non_raising_codes:
            assert error.az_error_cls is None
        else:
            assert error.az_error_cls is non_default_classes.get(code, CLIInternalError)


@pytest.mark.parametrize(
    "error, expected_exception, operation, user_fault",
    [
        (errors_module.HELM_RELEASE_INSTALL_FAILED, CLIInternalError, "install", False),
        (errors_module.HELM_RELEASE_DELETE_FAILED, CLIInternalError, None, False),
        (errors_module.HELM_CHART_PULL_FAILED, CLIInternalError, None, False),
        (errors_module.HELM_CHART_EXPORT_FAILED, CLIInternalError, None, False),
        (errors_module.HELM_REPO_ADD_FAILED, CLIInternalError, None, False),
        (errors_module.HELM_RELEASE_LIST_FAILED, CLIInternalError, None, True),
        (errors_module.AGENT_STATE_TIMEOUT, CLIInternalError, "update", False),
        (errors_module.KEY_PAIR_GENERATION_FAILED, CLIInternalError, None, False),
        (errors_module.RELEASE_NAMESPACE_NOT_FOUND, ClientRequestError, None, True),
        (errors_module.HELM_VALUES_GET_FAILED, CLIInternalError, None, True),
        (errors_module.HELM_NOT_INSTALLED, CLIInternalError, None, True),
        (errors_module.HELM_VERSION_TOO_OLD, CLIInternalError, None, True),
        (
            errors_module.HELM_TIMEOUT_PENDING_OR_UNSCHEDULABLE,
            CLIInternalError,
            None,
            True,
        ),
        (errors_module.HELM_TIMEOUT_IMAGE_PULL_FAILED, CLIInternalError, None, True),
        (errors_module.HELM_TIMEOUT_GENERIC, CLIInternalError, None, False),
        (errors_module.HELM_CLIENT_ERROR, CLIInternalError, None, True),
    ],
    ids=lambda value: value.code if isinstance(value, ArcError) else None,
)
def test_helm_error_reporter_contract(
    monkeypatch, error, expected_exception, operation, user_fault
):
    cmd = SimpleNamespace(cli_ctx=SimpleNamespace(data={}))
    mock_telemetry = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)
    context = {"details": "injected failure detail"}
    if operation:
        context["operation"] = operation

    reported_error = report_connectedk8s_error(
        cmd,
        error,
        exception=RuntimeError("underlying Helm failure"),
        user_fault=user_fault,
        **context,
    )

    expected_message = error.format(**context)
    assert isinstance(reported_error, expected_exception)
    assert str(reported_error) == expected_message
    assert expected_message.startswith(f"[{error.code}] {error.name}:")
    assert "injected failure detail" in expected_message
    if operation:
        assert operation in expected_message

    event_name, properties = mock_telemetry.add_extension_event.call_args.args
    assert event_name == "connectedk8s"
    assert properties["Context.Default.AzureCLI.errorCode"] == error.code
    assert properties["Context.Default.AzureCLI.errorName"] == error.name
    assert properties["Context.Default.AzureCLI.errorFaultType"] == error.fault_type
    expected_telemetry_message = expected_message.replace("'", "")
    assert (
        properties["Context.Default.AzureCLI.errorMessage"]
        == expected_telemetry_message
    )
    assert (
        mock_telemetry.set_exception.call_args.kwargs["summary"]
        == expected_telemetry_message
    )
    mock_telemetry.add_extension_event.assert_called_once()
    mock_telemetry.set_exception.assert_called_once()
    if user_fault:
        mock_telemetry.set_user_fault.assert_called_once_with()
    else:
        mock_telemetry.set_user_fault.assert_not_called()


def test_report_connectedk8s_error_uses_same_message_and_includes_arm_id(
    monkeypatch,
):
    class TestCLIError(Exception):
        pass

    error = ArcError(
        code="AZK8S0009",
        name="TestError",
        message="Test message: {details}",
        fault_type="test-error",
        az_error_cls=TestCLIError,
    )
    arm_id = (
        "/subscriptions/sub/resourceGroups/rg/providers/"
        "Microsoft.Kubernetes/connectedClusters/cluster"
    )
    cmd = SimpleNamespace(cli_ctx=SimpleNamespace(data={"connectedk8s_arm_id": arm_id}))
    mock_telemetry = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)

    reported_error = report_connectedk8s_error(
        cmd,
        error,
        exception=RuntimeError("underlying"),
        user_fault=True,
        details="details",
    )

    expected_message = "[AZK8S0009] TestError: Test message: details"
    assert isinstance(reported_error, TestCLIError)
    assert str(reported_error) == expected_message
    event_name, properties = mock_telemetry.add_extension_event.call_args.args
    assert event_name == "connectedk8s"
    assert properties["Context.Default.AzureCLI.resourceid"] == arm_id
    assert properties["Context.Default.AzureCLI.errorCode"] == "AZK8S0009"
    assert properties["Context.Default.AzureCLI.errorFaultType"] == "test-error"
    assert properties["Context.Default.AzureCLI.errorName"] == "TestError"
    assert properties["Context.Default.AzureCLI.errorMessage"] == expected_message
    assert properties["Context.Default.AzureCLI.errorExceptionType"] == "RuntimeError"
    assert mock_telemetry.set_exception.call_args.kwargs["summary"] == expected_message
    mock_telemetry.set_user_fault.assert_called_once_with()


def test_report_connectedk8s_error_sanitizes_telemetry(monkeypatch):
    class TestCLIError(Exception):
        pass

    error = ArcError(
        code="AZK8S0009",
        name="TestError",
        message="Test message: {details}",
        fault_type="test-error",
        az_error_cls=TestCLIError,
    )
    mock_telemetry = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)
    proxy_url = _build_test_proxy_url("repo-user", "repo-password")
    redacted_proxy_url = _build_test_proxy_url("[REDACTED]", "[REDACTED]")
    details = f"can't connect to {proxy_url}"

    reported_error = report_connectedk8s_error(
        None,
        error,
        exception=RuntimeError(details),
        telemetry_properties={"customDetail": "proxy's connection failed"},
        details=details,
    )

    assert str(reported_error) == (
        f"[AZK8S0009] TestError: Test message: can't connect to {proxy_url}"
    )
    _, properties = mock_telemetry.add_extension_event.call_args.args
    telemetry_message = properties["Context.Default.AzureCLI.errorMessage"]
    assert telemetry_message == (
        f"[AZK8S0009] TestError: Test message: cant connect to {redacted_proxy_url}"
    )
    assert properties["customDetail"] == "proxys connection failed"
    telemetry_exception = mock_telemetry.set_exception.call_args.kwargs["exception"]
    assert type(telemetry_exception).__name__ == "RuntimeError"
    assert str(telemetry_exception) == f"cant connect to {redacted_proxy_url}"
    assert mock_telemetry.set_exception.call_args.kwargs["summary"] == telemetry_message
    mock_telemetry.add_extension_event.assert_called_once()
    mock_telemetry.set_exception.assert_called_once()


def test_sanitize_telemetry_payload_redacts_nested_sensitive_values():
    proxy_url = _build_test_proxy_url("repo-user", "repo-password")
    redacted_proxy_url = _build_test_proxy_url("[REDACTED]", "[REDACTED]")
    encoded_secret = b64encode(("sensitive-value-for-testing-" * 2).encode()).decode()
    payload = {
        "message": f"Couldn't connect to {proxy_url}",
        "details": [f"token: {encoded_secret}", 5],
    }

    sanitized = sanitize_telemetry_payload(payload)

    assert sanitized["message"] == f"Couldnt connect to {redacted_proxy_url}"
    assert sanitized["details"] == ["token: [REDACTED]", 5]


def test_sanitize_telemetry_exception_uses_fallback_for_missing_exception():
    sanitized = sanitize_telemetry_exception(None, "Couldn't run 'helm version'")

    assert sanitized.__class__ is Exception
    assert str(sanitized) == "Couldnt run helm version"


def test_sanitize_telemetry_exception_preserves_safe_exception():
    exception = RuntimeError("Microsoft Graph request failed")

    assert sanitize_telemetry_exception(exception, "fallback") is exception


def test_report_connectedk8s_diagnostic_does_not_build_cli_exception(monkeypatch):
    error = ArcError(
        code="AZK8S0009",
        name="TestDiagnostic",
        message="Test diagnostic: {details}",
        fault_type="test-diagnostic",
        az_error_cls=None,
    )
    mock_telemetry = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)
    add_event = MagicMock()
    monkeypatch.setattr(utils_module, "add_connectedk8s_telemetry_event", add_event)

    message = report_connectedk8s_diagnostic(
        None,
        error,
        exception=RuntimeError("underlying"),
        details="details",
    )

    assert message == "[AZK8S0009] TestDiagnostic: Test diagnostic: details"
    add_event.assert_called_once()
    mock_telemetry.set_exception.assert_called_once()
    mock_telemetry.set_user_fault.assert_not_called()
    mock_telemetry.set_failure.assert_not_called()


def test_report_connectedk8s_error_sets_user_fault(monkeypatch):
    error = ArcError(
        code="AZK8S0009",
        name="TestError",
        message="Test error: {details}",
        fault_type="test-error",
        az_error_cls=ValidationError,
    )
    mock_telemetry = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)
    monkeypatch.setattr(utils_module, "add_connectedk8s_telemetry_event", MagicMock())

    result = utils_module.report_connectedk8s_error(
        None, error, user_fault=True, details="details"
    )

    assert isinstance(result, ValidationError)
    mock_telemetry.set_user_fault.assert_called_once_with()


def test_arm_exception_handler_reports_standardized_arm_error(monkeypatch):
    class ReportedError(Exception):
        pass

    class ArmError(Exception):
        pass

    cmd = SimpleNamespace(cli_ctx=SimpleNamespace(data={}))
    source_error = RuntimeError("ARM request failed")
    report_error = MagicMock(return_value=ReportedError("reported"))
    monkeypatch.setattr(utils_module, "report_connectedk8s_error", report_error)
    monkeypatch.setattr(utils_module, "HttpOperationError", ArmError)
    monkeypatch.setattr(utils_module, "HttpResponseError", ArmError)
    monkeypatch.setattr(utils_module, "ResourceNotFoundError", ArmError)

    with pytest.raises(ReportedError, match="reported"):
        arm_exception_handler(
            source_error,
            errors_module.CONNECTED_CLUSTER_CREATE_FAILED.fault_type,
            "Unable to create connected cluster resource",
            cmd=cmd,
            error=errors_module.CONNECTED_CLUSTER_CREATE_FAILED,
        )

    report_error.assert_called_once_with(
        cmd,
        errors_module.CONNECTED_CLUSTER_CREATE_FAILED,
        exception=source_error,
        user_fault=False,
        details="ARM request failed",
    )


def test_arm_exception_handler_emits_one_fault_for_operation(monkeypatch):
    class ArmOperationError(Exception):
        pass

    class ArmResponseError(Exception):
        status_code = 500
        error = SimpleNamespace(code="InternalServerError")

    cmd = SimpleNamespace(cli_ctx=SimpleNamespace(data={}))
    mock_telemetry = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)
    monkeypatch.setattr(utils_module, "HttpOperationError", ArmOperationError)
    monkeypatch.setattr(utils_module, "HttpResponseError", ArmResponseError)
    monkeypatch.setattr(utils_module, "ResourceNotFoundError", ArmResponseError)

    with pytest.raises(CLIInternalError):
        arm_exception_handler(
            ArmResponseError("ARM request failed"),
            errors_module.CONNECTED_CLUSTER_CREATE_FAILED.fault_type,
            "Unable to create connected cluster resource",
            cmd=cmd,
            error=errors_module.CONNECTED_CLUSTER_CREATE_FAILED,
        )

    mock_telemetry.set_exception.assert_called_once()
    mock_telemetry.add_extension_event.assert_called_once()


@pytest.mark.parametrize(
    "status_code, service_error_code, operation_error, expected_error, user_fault",
    [
        (
            404,
            "ConnectedClusterNotFound",
            errors_module.CONNECTED_CLUSTER_UPDATE_FAILED,
            errors_module.RESOURCE_NOT_FOUND,
            True,
        ),
        (
            409,
            "ResourceAlreadyExists",
            errors_module.CONNECTED_CLUSTER_CREATE_FAILED,
            errors_module.RESOURCE_ALREADY_EXISTS,
            True,
        ),
        (
            404,
            "ResourceGroupNotFound",
            errors_module.CONNECTED_CLUSTER_CREATE_FAILED,
            errors_module.CONNECTED_CLUSTER_CREATE_FAILED,
            True,
        ),
        (
            409,
            "MissingSubscriptionRegistration",
            errors_module.CONNECTED_CLUSTER_CREATE_FAILED,
            errors_module.CONNECTED_CLUSTER_CREATE_FAILED,
            True,
        ),
        (
            408,
            "RequestTimeout",
            errors_module.CONNECTED_CLUSTER_UPDATE_FAILED,
            errors_module.CONNECTED_CLUSTER_UPDATE_FAILED,
            False,
        ),
        (
            429,
            "TooManyRequests",
            errors_module.CONNECTED_CLUSTER_DELETE_FAILED,
            errors_module.CONNECTED_CLUSTER_DELETE_FAILED,
            False,
        ),
    ],
)
def test_arm_exception_handler_maps_arm_status_codes(
    monkeypatch,
    status_code,
    service_error_code,
    operation_error,
    expected_error,
    user_fault,
):
    class ReportedError(Exception):
        pass

    class ArmOperationError(Exception):
        pass

    class ArmResponseError(Exception):
        def __init__(self, status, service_code):
            super().__init__(f"ARM status {status}")
            self.status_code = status
            self.error = SimpleNamespace(code=service_code)

    cmd = SimpleNamespace(cli_ctx=SimpleNamespace(data={}))
    source_error = ArmResponseError(status_code, service_error_code)
    report_error = MagicMock(return_value=ReportedError("reported"))
    monkeypatch.setattr(utils_module, "report_connectedk8s_error", report_error)
    monkeypatch.setattr(utils_module, "HttpOperationError", ArmOperationError)
    monkeypatch.setattr(utils_module, "HttpResponseError", ArmResponseError)
    monkeypatch.setattr(utils_module, "ResourceNotFoundError", ArmResponseError)

    with pytest.raises(ReportedError, match="reported"):
        arm_exception_handler(
            source_error,
            operation_error.fault_type,
            "Connected cluster ARM operation failed",
            cmd=cmd,
            error=operation_error,
        )

    report_error.assert_called_once_with(
        cmd,
        expected_error,
        exception=source_error,
        user_fault=user_fault,
        details=f"ARM status {status_code}",
    )


def test_arm_exception_handler_ignores_expected_not_found(monkeypatch):
    class ArmOperationError(Exception):
        pass

    class ArmResponseError(Exception):
        status_code = 404
        error = SimpleNamespace(code="ResourceGroupNotFound")

    report_error = MagicMock()
    monkeypatch.setattr(utils_module, "report_connectedk8s_error", report_error)
    monkeypatch.setattr(utils_module, "HttpOperationError", ArmOperationError)
    monkeypatch.setattr(utils_module, "HttpResponseError", ArmResponseError)
    monkeypatch.setattr(utils_module, "ResourceNotFoundError", ArmResponseError)

    arm_exception_handler(
        ArmResponseError("not found"),
        errors_module.consts.Get_ConnectedCluster_Fault_Type,
        "Checking whether the connected cluster exists",
        return_if_not_found=True,
    )

    report_error.assert_not_called()


def test_report_connectedk8s_warning_logs_without_marking_command_failed(
    monkeypatch,
):
    cmd = SimpleNamespace(cli_ctx=SimpleNamespace(data={}))
    mock_telemetry = MagicMock()
    mock_logger = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)
    monkeypatch.setattr(utils_module, "logger", mock_logger)

    message = report_connectedk8s_warning(
        cmd,
        errors_module.KUBERNETES_NAMESPACE_GET_FAILED,
        details="namespace lookup failed",
    )

    assert message.startswith(
        "[AZK8S0204] KubernetesNamespaceGetFailed: "
        "Failed to determine the Kubernetes namespace."
    )
    _, properties = mock_telemetry.add_extension_event.call_args.args
    assert properties["Context.Default.AzureCLI.warningCode"] == "AZK8S0204"
    assert (
        properties["Context.Default.AzureCLI.warningFaultType"]
        == errors_module.KUBERNETES_NAMESPACE_GET_FAILED.fault_type
    )
    mock_logger.warning.assert_called_once_with("%s", message)
    mock_telemetry.set_exception.assert_not_called()
    mock_telemetry.set_user_fault.assert_not_called()


def test_build_helm_timeout_report_preserves_failed_diagnostics(monkeypatch):
    telemetry_properties = _build_helm_timeout_telemetry_properties(
        set(), 0, "Failed", "install"
    )
    monkeypatch.setattr(
        utils_module,
        "_collect_arc_agent_timeout_diagnostics",
        lambda: ("Unable to collect diagnostics", telemetry_properties),
    )

    report = build_helm_timeout_report(
        "context deadline exceeded", helm_operation="install"
    )

    assert report is not None
    assert report.error.code == "AZK8S0514"
    assert report.error.name == "HelmTimeout"
    assert report.details == (
        "Helm command output:\ncontext deadline exceeded\n\n"
        "Post-timeout diagnostics:\nUnable to collect diagnostics"
    )


def test_report_helm_timeout_error_uses_one_message_for_console_and_telemetry(
    monkeypatch,
):
    class TestCLIError(Exception):
        pass

    error = ArcError(
        code="AZK8S0009",
        name="TestTimeout",
        message="Timeout occurred.\n{details}",
        fault_type="test-timeout",
        az_error_cls=TestCLIError,
    )
    report = HelmTimeoutReport(
        error=error,
        details="Helm command output:\ncontext deadline exceeded",
        telemetry_properties={
            "Context.Default.AzureCLI.helmTimeoutClassification": "GenericHelmTimeout"
        },
        user_fault=False,
    )
    cmd = SimpleNamespace(cli_ctx=SimpleNamespace(data={}))
    mock_telemetry = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)

    reported_error = report_helm_timeout_error(cmd, report)

    expected_message = (
        "[AZK8S0009] TestTimeout: Timeout occurred.\n"
        "Helm command output:\ncontext deadline exceeded"
    )
    assert str(reported_error) == expected_message
    _, properties = mock_telemetry.add_extension_event.call_args.args
    assert properties["Context.Default.AzureCLI.errorMessage"] == expected_message
    assert (
        properties["Context.Default.AzureCLI.onboardingErrorMessage"]
        == expected_message
    )
    assert mock_telemetry.set_exception.call_args.kwargs["summary"] == expected_message
    mock_telemetry.add_extension_event.assert_called_once()
    mock_telemetry.set_exception.assert_called_once()


def _mock_reported_error(monkeypatch):
    class ReportedError(Exception):
        pass

    report_error = MagicMock(return_value=ReportedError("reported"))
    monkeypatch.setattr(utils_module, "report_connectedk8s_error", report_error)
    return ReportedError, report_error


def test_validate_connect_rp_location_reports_invalid_location(monkeypatch):
    cmd = SimpleNamespace(cli_ctx=SimpleNamespace(data={}))
    resource_type = SimpleNamespace(
        resource_type="connectedClusters", locations=["East US", "West US"]
    )
    provider_client = MagicMock()
    provider_client.get.return_value = SimpleNamespace(resource_types=[resource_type])
    monkeypatch.setattr(utils_module, "get_subscription_id", lambda _cli_ctx: "sub")
    monkeypatch.setattr(
        utils_module,
        "resource_providers_client",
        MagicMock(return_value=provider_client),
    )
    mock_telemetry = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)

    with pytest.raises(InvalidArgumentValueError) as raised:
        utils_module.validate_connect_rp_location(cmd, "centralus")

    assert str(raised.value).startswith("[AZK8S0104] InvalidLocation:")
    assert "eastus, westus" in str(raised.value)
    _, properties = mock_telemetry.add_extension_event.call_args.args
    assert properties["Context.Default.AzureCLI.errorCode"] == "AZK8S0104"
    mock_telemetry.add_extension_event.assert_called_once()
    mock_telemetry.set_exception.assert_called_once()
    mock_telemetry.set_user_fault.assert_called_once_with()


def test_pull_helm_chart_reports_standardized_error(monkeypatch):
    process = MagicMock(returncode=1)
    process.communicate.return_value = (b"", b"pull failed")
    monkeypatch.setattr(
        utils_module.subprocess, "Popen", MagicMock(return_value=process)
    )
    reported_error, report_error = _mock_reported_error(monkeypatch)

    with pytest.raises(reported_error):
        utils_module.pull_helm_chart(
            "mcr.microsoft.com/chart:1.14.0",
            "/tmp/chart",
            None,
            None,
            "/usr/bin/helm",
            True,
            retry_count=1,
        )

    assert report_error.call_args.args[1] is errors_module.HELM_CHART_PULL_FAILED


def test_get_chart_path_reports_missing_export(monkeypatch, tmp_path):
    monkeypatch.setattr(utils_module, "pull_helm_chart", MagicMock())
    monkeypatch.setattr(utils_module.os.path, "expanduser", lambda _path: str(tmp_path))
    reported_error, report_error = _mock_reported_error(monkeypatch)

    with pytest.raises(reported_error):
        utils_module.get_chart_path(
            "mcr.microsoft.com/chart:1.0.0",
            None,
            None,
            "/usr/bin/helm",
        )

    assert report_error.call_args.args[1] is errors_module.HELM_CHART_EXPORT_FAILED


def test_get_chart_path_validates_helmchart_override(monkeypatch, tmp_path):
    override_path = tmp_path / "override-chart"
    override_path.mkdir()
    monkeypatch.setenv("HELMCHART", str(override_path))
    monkeypatch.setattr(utils_module, "pull_helm_chart", MagicMock())
    monkeypatch.setattr(utils_module.os.path, "expanduser", lambda _path: str(tmp_path))

    chart_path = utils_module.get_chart_path(
        "mcr.microsoft.com/chart:1.0.0",
        None,
        None,
        "/usr/bin/helm",
    )

    assert chart_path == str(override_path)


def test_get_chart_path_accepts_helmchart_archive_file(monkeypatch, tmp_path):
    override_path = tmp_path / "override-chart.tgz"
    override_path.touch()
    monkeypatch.setenv("HELMCHART", str(override_path))
    monkeypatch.setattr(utils_module, "pull_helm_chart", MagicMock())
    monkeypatch.setattr(utils_module.os.path, "expanduser", lambda _path: str(tmp_path))

    chart_path = utils_module.get_chart_path(
        "mcr.microsoft.com/chart:1.0.0",
        None,
        None,
        "/usr/bin/helm",
    )

    assert chart_path == str(override_path)


def test_add_helm_repo_reports_standardized_error(monkeypatch):
    process = MagicMock(returncode=1)
    process.communicate.return_value = (b"", b"repo failed")
    monkeypatch.setattr(utils_module, "Popen", MagicMock(return_value=process))
    monkeypatch.setenv("HELMREPONAME", "arc")
    monkeypatch.setenv("HELMREPOURL", "https://example.test/helm")
    reported_error, report_error = _mock_reported_error(monkeypatch)

    with pytest.raises(reported_error):
        utils_module.add_helm_repo(None, None, "/usr/bin/helm")

    assert report_error.call_args.args[1] is errors_module.HELM_REPO_ADD_FAILED


def test_delete_arc_agents_reports_standardized_error(monkeypatch):
    process = MagicMock(returncode=1)
    process.communicate.return_value = (b"", b"delete failed")
    monkeypatch.setattr(utils_module, "Popen", MagicMock(return_value=process))
    reported_error, report_error = _mock_reported_error(monkeypatch)

    with pytest.raises(reported_error):
        utils_module.delete_arc_agents("azure-arc", None, None, "/usr/bin/helm")

    assert report_error.call_args.args[1] is errors_module.HELM_RELEASE_DELETE_FAILED


def test_get_release_namespace_reports_standardized_error(monkeypatch):
    process = MagicMock(returncode=1)
    process.communicate.return_value = (b"", b"list failed")
    monkeypatch.setattr(utils_module, "Popen", MagicMock(return_value=process))
    monkeypatch.setattr(utils_module, "get_helm_major_version", lambda _path: 3)
    reported_error, report_error = _mock_reported_error(monkeypatch)

    with pytest.raises(reported_error):
        utils_module.get_release_namespace(None, None, "/usr/bin/helm")

    assert report_error.call_args.args[1] is errors_module.HELM_RELEASE_LIST_FAILED


@pytest.mark.parametrize("version_output", ["v3.20.1+g123", "v4.1.0+g456"])
def test_validate_helm_client_accepts_supported_versions(monkeypatch, version_output):
    process = MagicMock(returncode=0)
    process.communicate.return_value = (version_output.encode("ascii"), b"")
    monkeypatch.setattr(utils_module, "Popen", MagicMock(return_value=process))

    utils_module.validate_helm_client(MagicMock(), "/usr/bin/helm")


def test_validate_helm_client_replaces_non_ascii_version_output(monkeypatch):
    process = MagicMock(returncode=0)
    process.communicate.return_value = (b"v3.20.1+\xff", b"")
    monkeypatch.setattr(utils_module, "Popen", MagicMock(return_value=process))

    utils_module.validate_helm_client(MagicMock(), "/usr/bin/helm")


def test_validate_helm_client_allows_inconclusive_command_failure(monkeypatch):
    process = MagicMock(returncode=1)
    process.communicate.return_value = (b"", b"helm failed: \xff")
    monkeypatch.setattr(utils_module, "Popen", MagicMock(return_value=process))
    _, report_error = _mock_reported_error(monkeypatch)

    utils_module.validate_helm_client(MagicMock(), "/usr/bin/helm")

    report_error.assert_not_called()


def test_validate_helm_client_reports_old_version(monkeypatch):
    process = MagicMock(returncode=0)
    process.communicate.return_value = (b"v2.17.0+g123", b"")
    monkeypatch.setattr(utils_module, "Popen", MagicMock(return_value=process))
    reported_error, report_error = _mock_reported_error(monkeypatch)

    with pytest.raises(reported_error):
        utils_module.validate_helm_client(MagicMock(), "/usr/bin/helm")

    assert report_error.call_args.args[1] is errors_module.HELM_VERSION_TOO_OLD


def test_validate_helm_client_allows_unparseable_version(monkeypatch):
    process = MagicMock(returncode=0)
    process.communicate.return_value = (b"unexpected output", b"")
    monkeypatch.setattr(utils_module, "Popen", MagicMock(return_value=process))
    _, report_error = _mock_reported_error(monkeypatch)

    utils_module.validate_helm_client(MagicMock(), "/usr/bin/helm")

    report_error.assert_not_called()


@pytest.mark.parametrize(
    "client_error",
    [
        FileNotFoundError("helm not found"),
        PermissionError("permission denied"),
        OSError("network filesystem unavailable"),
    ],
)
def test_validate_helm_client_reports_client_os_error(monkeypatch, client_error):
    monkeypatch.setattr(utils_module, "Popen", MagicMock(side_effect=client_error))
    reported_error, report_error = _mock_reported_error(monkeypatch)

    with pytest.raises(reported_error):
        utils_module.validate_helm_client(MagicMock(), "/missing/helm")

    assert report_error.call_args.args[1] is errors_module.HELM_CLIENT_ERROR
    assert report_error.call_args.kwargs["exception"] is client_error
    assert report_error.call_args.kwargs["user_fault"] is True


def _assert_standardized_telemetry(mock_telemetry, error, user_fault):
    _, properties = mock_telemetry.add_extension_event.call_args.args
    assert properties["Context.Default.AzureCLI.errorCode"] == error.code
    assert properties["Context.Default.AzureCLI.errorName"] == error.name
    assert properties["Context.Default.AzureCLI.errorFaultType"] == error.fault_type
    assert (
        mock_telemetry.set_exception.call_args.kwargs["summary"]
        == properties["Context.Default.AzureCLI.errorMessage"]
    )
    mock_telemetry.add_extension_event.assert_called_once()
    mock_telemetry.set_exception.assert_called_once()
    if user_fault:
        mock_telemetry.set_user_fault.assert_called_once_with()
    else:
        mock_telemetry.set_user_fault.assert_not_called()


def _cmd_without_arm_id():
    return SimpleNamespace(cli_ctx=SimpleNamespace(data={}))


def test_helm_install_release_reports_real_standardized_error(monkeypatch):
    process = MagicMock(returncode=1)
    process.communicate.return_value = (b"", b"Error: install failed")
    monkeypatch.setattr(utils_module, "Popen", MagicMock(return_value=process))
    mock_telemetry = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)

    with pytest.raises(CLIInternalError) as raised:
        utils_module.helm_install_release(
            resource_manager="https://management.azure.com/",
            chart_path="/tmp/chart",
            kubernetes_distro="generic",
            kubernetes_infra="generic",
            location="eastus",
            private_key_pem="test-private-key",
            kube_config=None,
            kube_context=None,
            no_wait=True,
            values_file=None,
            cloud_name="AzureCloud",
            enable_custom_locations=False,
            custom_locations_oid="",
            helm_client_location="/usr/bin/helm",
            enable_private_link=False,
            arm_metadata={},
            helm_content_values={},
            registry_path="mcr.microsoft.com/azurearck8s/agent",
            aad_identity_principal_id=None,
            cmd=_cmd_without_arm_id(),
        )

    assert str(raised.value).startswith("[AZK8S0500] HelmReleaseInstallFailed:")
    assert "install" in str(raised.value)
    assert "Error: install failed" in str(raised.value)
    _assert_standardized_telemetry(
        mock_telemetry, errors_module.HELM_RELEASE_INSTALL_FAILED, False
    )


@pytest.mark.parametrize(
    "helm_error, expected_user_fault",
    [
        ("Error: delete failed", False),
        ("Error: forbidden", True),
        ("Error: timed out waiting for the condition", True),
    ],
)
def test_delete_arc_agents_reports_real_standardized_error(
    monkeypatch, helm_error, expected_user_fault
):
    process = MagicMock(returncode=1)
    process.communicate.return_value = (b"", helm_error.encode("ascii"))
    monkeypatch.setattr(utils_module, "Popen", MagicMock(return_value=process))
    mock_telemetry = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)

    with pytest.raises(CLIInternalError) as raised:
        utils_module.delete_arc_agents(
            "azure-arc", None, None, "/usr/bin/helm", cmd=_cmd_without_arm_id()
        )

    assert str(raised.value).startswith("[AZK8S0501] HelmReleaseDeleteFailed:")
    assert helm_error in str(raised.value)
    _assert_standardized_telemetry(
        mock_telemetry,
        errors_module.HELM_RELEASE_DELETE_FAILED,
        expected_user_fault,
    )


def test_pull_helm_chart_reports_real_standardized_error(monkeypatch):
    process = MagicMock(returncode=1)
    process.communicate.return_value = (b"", b"Error: pull failed")
    monkeypatch.setattr(
        utils_module.subprocess, "Popen", MagicMock(return_value=process)
    )
    mock_telemetry = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)

    with pytest.raises(CLIInternalError) as raised:
        utils_module.pull_helm_chart(
            "mcr.microsoft.com/chart:1.14.0",
            "/tmp/chart",
            None,
            None,
            "/usr/bin/helm",
            True,
            retry_count=1,
            cmd=_cmd_without_arm_id(),
        )

    assert str(raised.value).startswith("[AZK8S0502] HelmChartPullFailed:")
    assert "mcr.microsoft.com/chart:1.14.0" in str(raised.value)
    assert "Error: pull failed" in str(raised.value)
    _assert_standardized_telemetry(
        mock_telemetry, errors_module.HELM_CHART_PULL_FAILED, False
    )


def test_get_chart_path_reports_real_standardized_error(monkeypatch, tmp_path):
    monkeypatch.setattr(utils_module, "pull_helm_chart", MagicMock())
    monkeypatch.setattr(utils_module.os.path, "expanduser", lambda _path: str(tmp_path))
    mock_telemetry = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)

    with pytest.raises(CLIInternalError) as raised:
        utils_module.get_chart_path(
            "mcr.microsoft.com/chart:1.14.0",
            None,
            None,
            "/usr/bin/helm",
            cmd=_cmd_without_arm_id(),
        )

    expected_path = str(tmp_path / ".azure" / "AzureArcCharts" / "azure-arc-k8sagents")
    assert str(raised.value).startswith("[AZK8S0503] HelmChartExportFailed:")
    assert expected_path in str(raised.value)
    _assert_standardized_telemetry(
        mock_telemetry, errors_module.HELM_CHART_EXPORT_FAILED, False
    )


def test_add_helm_repo_reports_real_standardized_error(monkeypatch):
    process = MagicMock(returncode=1)
    process.communicate.return_value = (b"", b"Error: repo failed \xff")
    monkeypatch.setattr(utils_module, "Popen", MagicMock(return_value=process))
    monkeypatch.setenv("HELMREPONAME", "arc")
    repo_url = _build_test_proxy_url("repo-user", "repo-password")
    monkeypatch.setenv("HELMREPOURL", repo_url)
    mock_telemetry = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)

    with pytest.raises(CLIInternalError) as raised:
        utils_module.add_helm_repo(
            None, None, "/usr/bin/helm", cmd=_cmd_without_arm_id()
        )

    assert str(raised.value).startswith("[AZK8S0504] HelmRepositoryAddFailed:")
    assert "repo-user" not in str(raised.value)
    assert "repo-password" not in str(raised.value)
    assert "example.com" not in str(raised.value)
    assert "Error: repo failed \ufffd" in str(raised.value)
    _, properties = mock_telemetry.add_extension_event.call_args.args
    assert "repo-user" not in properties["Context.Default.AzureCLI.errorMessage"]
    assert "repo-password" not in properties["Context.Default.AzureCLI.errorMessage"]
    assert "example.com" not in properties["Context.Default.AzureCLI.errorMessage"]
    telemetry_exception = mock_telemetry.set_exception.call_args.kwargs["exception"]
    assert "repo-user" not in str(telemetry_exception)
    assert "repo-password" not in str(telemetry_exception)
    assert "example.com" not in str(telemetry_exception)
    _assert_standardized_telemetry(
        mock_telemetry, errors_module.HELM_REPO_ADD_FAILED, False
    )


@pytest.mark.parametrize(
    "helm_error, expected_user_fault",
    [
        ("Error: list failed", False),
        ("Error: forbidden", True),
        ("Kubernetes cluster unreachable", True),
    ],
)
def test_get_release_namespace_reports_real_standardized_error(
    monkeypatch, helm_error, expected_user_fault
):
    process = MagicMock(returncode=1)
    process.communicate.return_value = (b"", helm_error.encode("ascii"))
    monkeypatch.setattr(utils_module, "Popen", MagicMock(return_value=process))
    monkeypatch.setattr(utils_module, "get_helm_major_version", lambda _path: 3)
    mock_telemetry = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)

    with pytest.raises(CLIInternalError) as raised:
        utils_module.get_release_namespace(
            None, None, "/usr/bin/helm", cmd=_cmd_without_arm_id()
        )

    assert str(raised.value).startswith("[AZK8S0505] HelmReleaseListFailed:")
    assert helm_error in str(raised.value)
    _assert_standardized_telemetry(
        mock_telemetry,
        errors_module.HELM_RELEASE_LIST_FAILED,
        expected_user_fault,
    )


def test_helm_update_agent_reports_real_values_error(monkeypatch, tmp_path):
    azure_dir = tmp_path / ".azure"
    azure_dir.mkdir()
    monkeypatch.setattr(utils_module.os.path, "expanduser", lambda _path: str(tmp_path))
    process = MagicMock(returncode=1)
    process.communicate.return_value = (b"", b"Error: forbidden")
    monkeypatch.setattr(utils_module, "Popen", MagicMock(return_value=process))
    mock_telemetry = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)

    with pytest.raises(CLIInternalError) as raised:
        utils_module.helm_update_agent(
            "/usr/bin/helm",
            None,
            None,
            {},
            None,
            "cluster",
            "azure-arc",
            "/tmp/chart",
            cmd=_cmd_without_arm_id(),
        )

    assert str(raised.value).startswith("[AZK8S0509] HelmValuesGetFailed:")
    assert "Error: forbidden" in str(raised.value)
    _assert_standardized_telemetry(
        mock_telemetry, errors_module.HELM_VALUES_GET_FAILED, True
    )


@pytest.mark.parametrize("action", ["unrelated", "replace", "clear"])
def test_helm_update_agent_preserves_and_serializes_arc_ownership(
    monkeypatch, tmp_path, action
):
    azure_dir = tmp_path / ".azure"
    azure_dir.mkdir()
    user_values_file = azure_dir / "userValues.txt"
    monkeypatch.setattr(utils_module.os.path, "expanduser", lambda _path: str(tmp_path))
    endpoints = ",".join(
        endpoint.format(cloud_based_domain="com")
        for endpoint in consts.Arc_Service_Endpoints
    )
    old_range = "10.0.0.0/8," + endpoints
    old_state = b64encode(
        json.dumps({"userNoProxy": "10.0.0.0/8", "noProxy": old_range}).encode("ascii")
    ).decode("ascii")
    existing_values = {
        "global": {"noProxy": old_range},
        "connectedk8sCli": {"arcProxyBypass": old_state},
        "unrelated": {"setting": "preserved"},
    }
    overrides = {"global.isProxyEnabled": "False"}
    if action == "replace":
        new_range = "192.168.0.0/16," + endpoints
        new_state = b64encode(
            json.dumps({"userNoProxy": "192.168.0.0/16", "noProxy": new_range}).encode(
                "ascii"
            )
        ).decode("ascii")
        overrides = {
            "global.noProxy": new_range.replace(",", r"\,").replace("/", r"\/"),
            consts.Proxy_Bypass_Arc_Helm_Value: new_state,
        }
    elif action == "clear":
        overrides = {"global.noProxy": "", consts.Proxy_Bypass_Arc_Helm_Value: "null"}

    def run_helm(command, **kwargs):
        process = MagicMock(returncode=0)
        process.communicate.return_value = (b"", b"")
        if command[1] == "get":
            json.dump(existing_values, kwargs["stdout"])
        else:
            assert command[1] == "upgrade"
            assert command[command.index("-f") + 1] == str(user_values_file)
            assert (
                json.loads(user_values_file.read_text(encoding="utf-8"))
                == existing_values
            )
            set_values = [
                command[index + 1]
                for index, argument in enumerate(command)
                if argument == "--set"
            ]
            assert set_values == [f"{key}={value}" for key, value in overrides.items()]
        return process

    popen = MagicMock(side_effect=run_helm)
    monkeypatch.setattr(utils_module, "Popen", popen)
    utils_module.helm_update_agent(
        "helm",
        None,
        None,
        overrides,
        None,
        "cluster",
        "azure-arc",
        "chart",
        cmd=_cmd_without_arm_id(),
    )
    assert popen.call_count == 2
    assert not user_values_file.exists()


def test_validate_helm_client_defers_real_client_execution_error(monkeypatch):
    process = MagicMock(returncode=1)
    process.communicate.return_value = (b"", b"Error: Helm is unavailable")
    monkeypatch.setattr(utils_module, "Popen", MagicMock(return_value=process))
    mock_telemetry = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)

    utils_module.validate_helm_client(_cmd_without_arm_id(), "/usr/bin/helm")

    mock_telemetry.add_extension_event.assert_not_called()
    mock_telemetry.set_exception.assert_not_called()


def test_validate_helm_client_reports_real_old_version_error(monkeypatch):
    version_output = "v2.17.0+g123"
    process = MagicMock(returncode=0)
    process.communicate.return_value = (version_output.encode("ascii"), b"")
    monkeypatch.setattr(utils_module, "Popen", MagicMock(return_value=process))
    mock_telemetry = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)

    with pytest.raises(CLIInternalError) as raised:
        utils_module.validate_helm_client(_cmd_without_arm_id(), "/usr/bin/helm")

    assert str(raised.value).startswith("[AZK8S0511] HelmVersionTooOld:")
    assert version_output in str(raised.value)
    _assert_standardized_telemetry(
        mock_telemetry, errors_module.HELM_VERSION_TOO_OLD, True
    )


@pytest.mark.parametrize(
    "signals, expected_error, expected_user_fault",
    [
        (
            {"PendingOrUnschedulable"},
            errors_module.HELM_TIMEOUT_PENDING_OR_UNSCHEDULABLE,
            True,
        ),
        (
            {"ImagePullFailure"},
            errors_module.HELM_TIMEOUT_IMAGE_PULL_FAILED,
            True,
        ),
        (set(), errors_module.HELM_TIMEOUT_GENERIC, False),
    ],
)
def test_helm_timeout_classifications_report_real_standardized_errors(
    monkeypatch, signals, expected_error, expected_user_fault
):
    properties = _build_helm_timeout_telemetry_properties(
        signals, 1 if signals else 0, "Succeeded", "upgrade"
    )
    monkeypatch.setattr(
        utils_module,
        "_collect_arc_agent_timeout_diagnostics",
        lambda: ("diagnostic evidence", properties),
    )
    mock_telemetry = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)

    report = build_helm_timeout_report(
        "Error: context deadline exceeded", helm_operation="upgrade"
    )
    assert report is not None
    assert report.error is expected_error

    raised = report_helm_timeout_error(_cmd_without_arm_id(), report)

    assert isinstance(raised, CLIInternalError)
    assert str(raised).startswith(f"[{expected_error.code}] {expected_error.name}:")
    assert "context deadline exceeded" in str(raised)
    _assert_standardized_telemetry(mock_telemetry, expected_error, expected_user_fault)


@pytest.mark.parametrize(
    "client_error",
    [
        FileNotFoundError("helm not found"),
        PermissionError("permission denied"),
        OSError("filesystem unavailable"),
    ],
)
def test_validate_helm_client_reports_real_client_error(monkeypatch, client_error):
    monkeypatch.setattr(utils_module, "Popen", MagicMock(side_effect=client_error))
    mock_telemetry = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)

    with pytest.raises(CLIInternalError) as raised:
        utils_module.validate_helm_client(_cmd_without_arm_id(), "/missing/helm")

    assert str(raised.value).startswith("[AZK8S0515] HelmClientError:")
    assert str(client_error) in str(raised.value)
    _assert_standardized_telemetry(
        mock_telemetry, errors_module.HELM_CLIENT_ERROR, True
    )


if __name__ == "__main__":
    pytest.main()


class TestCheckClusterDNS:
    def _run(self, dns_log, cmd=None):
        diagnoser_output = []
        result, _ = check_cluster_DNS(
            dns_log,
            os.path.join(os.path.dirname(__file__), "tmp_dns"),
            False,
            diagnoser_output,
            cmd,
        )
        return result, diagnoser_output

    def test_nxdomain_detected(self):
        log = "DNS Result: ** server can't find kubernetes.default.svc.cluster.local: NXDOMAIN"
        result, diag = self._run(log)
        assert result == "Failed"
        assert diag[0].startswith("[AZK8S0301]")

    def test_servfail_detected(self):
        log = "DNS Result: ;; Got SERVFAIL reply from 10.96.0.10\n** server can't find kubernetes.default.dns.podman: SERVFAIL"
        result, diag = self._run(log)
        assert result == "Failed"
        assert diag[0].startswith("[AZK8S0303]")

    def test_timeout_detected(self):
        log = "DNS Result: ;; connection timed out; no servers could be reached"
        result, diag = self._run(log)
        assert result == "Failed"
        assert diag[0].startswith("[AZK8S0304]")

    def test_single_generic_timeout_warns_and_is_not_applicable(self, monkeypatch):
        warning = MagicMock()
        monkeypatch.setattr(utils_module.logger, "warning", warning)

        result, diag = self._run("DNS Result: query timed out")

        assert result == consts.Diagnostic_Check_Not_Applicable
        assert diag == []
        warning.assert_called_once_with(
            "The DNS diagnostic timed out once. Continuing onboarding because "
            "the timeout may be transient."
        )

    def test_repeated_generic_timeouts_fail(self):
        log = "DNS Result: query timed out\nRetry: query timed out"

        result, diag = self._run(log)

        assert result == consts.Diagnostic_Check_Failed
        assert diag[0].startswith("[AZK8S0302]")

    def test_passed(self):
        log = (
            "DNS Result: Name: kubernetes.default.svc.cluster.local\nAddress: 10.96.0.1"
        )
        result, diag = self._run(log)
        assert result == "Passed"
        assert diag == []

    def test_transient_timeout_followed_by_success_passes(self):
        log = """\
DNS Result:;; communications error to 10.0.0.10#53: timed out
Server: 10.0.0.10
Address: 10.0.0.10#53

Name: kubernetes.default.svc.cluster.local
Address: 10.0.0.1"""

        result, diag = self._run(log)

        assert result == consts.Diagnostic_Check_Passed
        assert diag == []

    def test_timeout_after_success_fails(self):
        log = """\
DNS Result:
Name: kubernetes.default.svc.cluster.local
Address: 10.0.0.1
;; communications error to 10.0.0.10#53: timed out"""

        result, diag = self._run(log)

        assert result == consts.Diagnostic_Check_Failed
        assert diag[0].startswith("[AZK8S0302]")

    def test_latest_failure_is_reported_as_root_cause(self):
        log = """\
DNS Result: server returned SERVFAIL
** server can't find kubernetes.default.svc.cluster.local: NXDOMAIN"""

        result, diag = self._run(log)

        assert result == consts.Diagnostic_Check_Failed
        assert diag[0].startswith("[AZK8S0301]")

    @pytest.mark.parametrize("address", ["10.96.0.1", "2001:db8::1"])
    def test_valid_ip_address_passes(self, address):
        log = (
            "DNS Result:\n"
            "Name: kubernetes.default.svc.cluster.local\n"
            f"Address: {address}"
        )

        result, diag = self._run(log)

        assert result == consts.Diagnostic_Check_Passed
        assert diag == []

    @pytest.mark.parametrize("address", ["not-an-ip", "10.96.0.999", "10.96.0.1#53"])
    def test_invalid_resolved_address_is_incomplete(self, address):
        log = (
            "DNS Result:\n"
            "Name: kubernetes.default.svc.cluster.local\n"
            f"Address: {address}"
        )

        result, diag = self._run(log)

        assert result == consts.Diagnostic_Check_Incomplete
        assert diag == []

    @pytest.mark.parametrize(
        "dns_log, expected_code, expected_fault_type",
        [
            (
                "DNS Result: server can't find example.invalid: NXDOMAIN",
                "AZK8S0301",
                "prediagnostics-dns-nxdomain",
            ),
            (
                "DNS Result: connection timed out while resolving example.com",
                "AZK8S0302",
                "prediagnostics-dns-timeout",
            ),
            (
                "DNS Result: server returned SERVFAIL for example.com",
                "AZK8S0303",
                "prediagnostics-dns-servfail",
            ),
            (
                "DNS Result: no servers could be reached",
                "AZK8S0304",
                "prediagnostics-dns-no-servers-reachable",
            ),
            (
                "DNS Result: communications error to 10.0.0.10#53",
                "AZK8S0305",
                "prediagnostics-dns-communications-error",
            ),
        ],
    )
    def test_failure_emits_specific_structured_error(
        self, monkeypatch, dns_log, expected_code, expected_fault_type
    ):
        cmd = SimpleNamespace(cli_ctx=SimpleNamespace(data={}))
        mock_telemetry = MagicMock()
        monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)

        result, diagnoser_output = self._run(dns_log, cmd)

        assert result == consts.Diagnostic_Check_Failed
        assert diagnoser_output[0].startswith(f"[{expected_code}]")
        _, properties = mock_telemetry.add_extension_event.call_args.args
        assert properties[consts.Telemetry_Error_Code_Key] == expected_code
        assert properties[consts.Telemetry_Error_Fault_Type_Key] == expected_fault_type
        assert (
            mock_telemetry.set_exception.call_args.kwargs["fault_type"]
            == expected_fault_type
        )
        mock_telemetry.add_extension_event.assert_called_once()
        mock_telemetry.set_exception.assert_called_once()


def _run_outbound_check(monkeypatch, log):
    cmd = SimpleNamespace(cli_ctx=SimpleNamespace(data={}))
    mock_telemetry = MagicMock()
    monkeypatch.setattr(utils_module, "telemetry", mock_telemetry)
    result, _ = check_cluster_outbound_connectivity(
        log,
        os.path.join(os.path.dirname(__file__), "tmp_outbound"),
        False,
        [],
        cmd=cmd,
    )
    return result, mock_telemetry


def test_cluster_connect_failure_emits_azk8s0307_and_remains_nonfatal(monkeypatch):
    result, mock_telemetry = _run_outbound_check(
        monkeypatch,
        "Response Code - Outbound Network Connectivity Check for Cluster Connect : "
        "https://example.invalid : 000  "
        "Outbound Network Connectivity Check for MCR Repo URL Result : mcr.microsoft.com : 200",
    )

    assert result == consts.Diagnostic_Check_Passed
    _, properties = mock_telemetry.add_extension_event.call_args.args
    assert properties[consts.Telemetry_Error_Code_Key] == "AZK8S0307"
    mock_telemetry.add_extension_event.assert_called_once()
    mock_telemetry.set_exception.assert_called_once()
    mock_telemetry.set_user_fault.assert_not_called()


def test_onboarding_failure_emits_azk8s0306_and_fails_check(monkeypatch):
    result, mock_telemetry = _run_outbound_check(
        monkeypatch,
        "Response Code - Outbound Network Connectivity Check for Cluster Connect : "
        "https://example.com : 200  "
        "Outbound Network Connectivity Check for MCR Repo URL Result : mcr.microsoft.com : 000",
    )

    assert result == consts.Diagnostic_Check_Failed
    _, properties = mock_telemetry.add_extension_event.call_args.args
    assert properties[consts.Telemetry_Error_Code_Key] == "AZK8S0306"
    mock_telemetry.add_extension_event.assert_called_once()
    mock_telemetry.set_exception.assert_called_once()
    mock_telemetry.set_user_fault.assert_not_called()


def test_non2xx_response_emits_informational_azk8s0308(monkeypatch):
    result, mock_telemetry = _run_outbound_check(
        monkeypatch,
        "Response Code - Outbound Network Connectivity Check for Cluster Connect : "
        "https://example.com : 404  "
        "Outbound Network Connectivity Check for MCR Repo URL Result : mcr.microsoft.com : 200",
    )

    assert result == consts.Diagnostic_Check_Passed
    _, properties = mock_telemetry.add_extension_event.call_args.args
    assert properties[consts.Telemetry_Error_Code_Key] == "AZK8S0308"
    mock_telemetry.add_extension_event.assert_called_once()
    mock_telemetry.set_exception.assert_called_once()
    mock_telemetry.set_user_fault.assert_not_called()


def test_data_plane_health_failure_raises_azk8s0300(monkeypatch):
    cmd = SimpleNamespace(
        cli_ctx=SimpleNamespace(
            cloud=SimpleNamespace(
                endpoints=SimpleNamespace(active_directory_resource_id="resource")
            )
        )
    )
    response = SimpleNamespace(status_code=503)
    monkeypatch.setattr(
        utils_module, "send_request_with_retries", lambda *_args, **_kwargs: response
    )

    class ExpectedError(Exception):
        pass

    def report_error(report_cmd, error, **context):
        assert report_cmd is cmd
        assert error is errors_module.DATA_PLANE_HEALTH_CHECK_FAILED
        assert "HTTP 503" in context["details"]
        return ExpectedError(error.format(details=context["details"]))

    monkeypatch.setattr(utils_module, "report_connectedk8s_error", report_error)

    with pytest.raises(ExpectedError, match="AZK8S0300"):
        health_check_dp(cmd, "https://example.com")


def test_data_plane_health_transport_failure_raises_azk8s0300(monkeypatch):
    cmd = SimpleNamespace(
        cli_ctx=SimpleNamespace(
            cloud=SimpleNamespace(
                endpoints=SimpleNamespace(active_directory_resource_id="resource")
            )
        )
    )
    transport_error = RuntimeError("connection timed out")

    def fail_request(*_args, **_kwargs):
        raise transport_error

    monkeypatch.setattr(utils_module, "send_request_with_retries", fail_request)

    class ExpectedError(Exception):
        pass

    def report_error(report_cmd, error, **context):
        assert report_cmd is cmd
        assert error is errors_module.DATA_PLANE_HEALTH_CHECK_FAILED
        assert "connection timed out" in context["details"]
        return ExpectedError(error.format(details=context["details"]))

    monkeypatch.setattr(utils_module, "report_connectedk8s_error", report_error)

    with pytest.raises(ExpectedError, match="AZK8S0300"):
        health_check_dp(cmd, "https://example.com")
