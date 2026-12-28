# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Constants for workload orchestration CLI commands."""

# pylint: disable=line-too-long

# ---------------------------------------------------------------------------
# API Versions
# ---------------------------------------------------------------------------
SERVICE_GROUP_API_VERSION = "2024-02-01-preview"
SITE_API_VERSION = "2025-06-01"
CONFIGURATION_API_VERSION = "2025-08-01"
CONFIG_REF_API_VERSION = "2025-08-01"
TARGET_API_VERSION = "2025-08-01"
SG_MEMBER_API_VERSION = "2023-09-01-preview"
CONTEXT_API_VERSION = "2025-08-01"

# ---------------------------------------------------------------------------
# ARM Endpoints
# ---------------------------------------------------------------------------
ARM_ENDPOINT = "https://management.azure.com"  # fallback default


def get_arm_endpoint(cmd_or_cli_ctx):
    """Get ARM endpoint from active cloud configuration.

    Accepts either a cmd object (cmd.cli_ctx) or a cli_ctx directly.
    Returns the resource_manager endpoint configured via
    ``az cloud update --endpoint-resource-manager``.
    """
    try:
        cli_ctx = getattr(cmd_or_cli_ctx, "cli_ctx", cmd_or_cli_ctx)
        return cli_ctx.cloud.endpoints.resource_manager.rstrip("/")
    except AttributeError:
        return ARM_ENDPOINT


def get_regional_arm_endpoint(cmd_or_cli_ctx, location):
    """Build the regional ARM endpoint URL prefix.

    Constructs ``https://{location}.{domain}`` from the active cloud config,
    so it works across sovereign clouds and custom endpoints.
    """
    from urllib.parse import urlparse
    base = get_arm_endpoint(cmd_or_cli_ctx)
    hostname = urlparse(base).hostname or "management.azure.com"
    return f"https://{location}.{hostname}"


# ---------------------------------------------------------------------------
# Resource Providers
# ---------------------------------------------------------------------------
EDGE_RP_NAMESPACE = "Microsoft.Edge"

# ---------------------------------------------------------------------------
# Machine-bound Target RBAC
# ---------------------------------------------------------------------------
HYBRID_COMPUTE_API_VERSION = "2024-07-10"
ROLE_ASSIGNMENT_API_VERSION = "2022-04-01"
# First Target API version that returns properties.targetLocation.
MACHINE_TARGET_API_VERSION = "2026-09-01-preview"
# Built-in Contributor. Must match the RP's MachineTargetRoleDefinitionId and
# MachineSubscriptionRoleDefinitionId, which verify these grants before delivery.
MACHINE_TARGET_ROLE_DEFINITION_ID = "b24988ac-6180-42a0-ab88-20f7382dd24c"
MACHINE_SUBSCRIPTION_ROLE_DEFINITION_ID = "b24988ac-6180-42a0-ab88-20f7382dd24c"

# ---------------------------------------------------------------------------
# cert-manager + trust-manager defaults (installed via Certificate Management extension)
# ---------------------------------------------------------------------------
DEFAULT_CERT_MANAGER_VERSION = None  # None = extension default

# Registry of extension dependencies for `--extension-dependency-version`.
# Keys are the user-facing names; values configure the Arc extension install.
EXTENSION_DEPENDENCIES = {
    "iotplatform": {
        "extension_type": "microsoft.certmanagement",
        "extension_name": "azure-cert-management",
        "default_version": None,
    },
}

# ---------------------------------------------------------------------------
# Certificate Management extension (bundles cert-manager + trust-manager)
# ---------------------------------------------------------------------------
CERT_MANAGEMENT_EXTENSION_TYPE = "microsoft.certmanagement"
CERT_MANAGEMENT_EXTENSION_NAME = "azure-cert-management"

# ---------------------------------------------------------------------------
# WO Extension Defaults
# ---------------------------------------------------------------------------
DEFAULT_EXTENSION_TYPE = "Microsoft.workloadorchestration"
DEFAULT_EXTENSION_NAME = "wo-extension"
DEFAULT_RELEASE_TRAIN = "stable"
DEFAULT_EXTENSION_NAMESPACE = "workloadorchestrationresources"
DEFAULT_EXTENSION_SCOPE = "cluster"
DEFAULT_STORAGE_SIZE = "20Gi"
