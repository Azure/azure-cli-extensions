# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import argparse
import os
import sys

import pytest
from azure.cli.core.azclierror import ArgumentUsageError

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../..")))
from azext_connectedk8s.action import (
    AddConfigurationProtectedSettings,
    AddConfigurationSettings,
)


@pytest.mark.parametrize(
    "action,option,dest",
    [
        (
            AddConfigurationSettings,
            "--configuration-settings",
            "configuration_settings",
        ),
        (
            AddConfigurationProtectedSettings,
            "--configuration-protected-settings",
            "configuration_protected_settings",
        ),
    ],
)
def test_configuration_settings_combine_feature_names_case_insensitively(
    action,
    option,
    dest,
):
    parser = argparse.ArgumentParser()
    parser.add_argument(option, action=action, nargs="+")

    namespace = parser.parse_args(
        [
            option,
            "workloadidentity.version=1.0.7",
            "workloadIdentity.autoUpgradeMinorVersion=false",
        ]
    )

    assert getattr(namespace, dest) == {
        "workloadidentity": {
            "version": "1.0.7",
            "autoUpgradeMinorVersion": "false",
        }
    }


@pytest.mark.parametrize("feature", ["WorkloadIdentity", "PROXY", "Logging"])
def test_configuration_options_share_canonical_features_with_injected_settings(feature):
    from azext_connectedk8s import custom

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--configuration-settings", action=AddConfigurationSettings, nargs="+"
    )
    parser.add_argument(
        "--config-protected-settings",
        dest="configuration_protected_settings",
        action=AddConfigurationProtectedSettings,
        nargs="+",
    )
    namespace = parser.parse_args(
        [
            "--configuration-settings",
            f"{feature}.version=1.0.12",
            "--config-protected-settings",
            f"{feature.lower()}.custom=value",
        ]
    )
    settings, protected, redacted = custom.add_config_protected_settings(
        "http://proxy.example:8080",
        "",
        "",
        "",
        "/var/log/containers",
        namespace.configuration_settings,
        namespace.configuration_protected_settings,
    )
    configurations = custom.generate_arc_agent_configuration(
        settings, redacted, is_dp_call=True
    )
    matching = [
        item for item in configurations if item.feature.casefold() == feature.casefold()
    ]

    assert len(matching) == 1
    assert matching[0].feature == feature.casefold()
    assert matching[0].settings["version"] == "1.0.12"
    assert (
        matching[0].protected_settings["custom"]
        == f"redacted:{feature.casefold()}:custom"
    )
    assert protected[feature.casefold()]["custom"] == "value"


@pytest.mark.parametrize(
    "action,option",
    [
        (AddConfigurationSettings, "--configuration-settings"),
        (AddConfigurationProtectedSettings, "--configuration-protected-settings"),
    ],
)
@pytest.mark.parametrize(
    "duplicate",
    [
        "workloadidentity.version=1.0.8",
        "WorkloadIdentity.VERSION=1.0.8",
        " WorkloadIdentity . VERSION =1.0.8",
    ],
)
def test_configuration_settings_reject_duplicate_settings_case_insensitively(
    action,
    option,
    duplicate,
):
    parser = argparse.ArgumentParser()
    parser.add_argument(option, action=action, nargs="+")

    with pytest.raises(ArgumentUsageError, match=r"Duplicate .* setting"):
        parser.parse_args(
            [
                option,
                "workloadidentity.version=1.0.7",
                duplicate,
            ]
        )


@pytest.mark.parametrize(
    "action,option,dest",
    [
        (
            AddConfigurationSettings,
            "--configuration-settings",
            "configuration_settings",
        ),
        (
            AddConfigurationProtectedSettings,
            "--configuration-protected-settings",
            "configuration_protected_settings",
        ),
    ],
)
def test_configuration_settings_trim_names_and_values_across_repeated_options(
    action, option, dest
):
    parser = argparse.ArgumentParser()
    parser.add_argument(option, action=action, nargs="+")

    namespace = parser.parse_args(
        [
            option,
            " \tworkloadidentity \t. version \t= \t1.0.12 \t",
            option,
            " WorkloadIdentity . autoupgrademinorversion = false ",
            " logging . custom = value with spaces=preserved ",
            " logging . empty = \t",
        ]
    )

    assert getattr(namespace, dest) == {
        "workloadidentity": {"version": "1.0.12", "autoupgrademinorversion": "false"},
        "logging": {"custom": "value with spaces=preserved", "empty": ""},
    }


@pytest.mark.parametrize(
    "action,option",
    [
        (AddConfigurationSettings, "--configuration-settings"),
        (AddConfigurationProtectedSettings, "--configuration-protected-settings"),
    ],
)
@pytest.mark.parametrize(
    "item",
    [" .version=1.0.12", "workloadidentity. =1.0.12", " . =value"],
)
def test_configuration_settings_reject_names_that_are_empty_after_trimming(
    action, option, item
):
    parser = argparse.ArgumentParser()
    parser.add_argument(option, action=action, nargs="+")

    with pytest.raises(ArgumentUsageError, match="Usage error"):
        parser.parse_args([option, item])
