# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Role assignments for the managed identity of a machine-bound Target.

The machine's identity needs Contributor on the Target (to write back status) and on the
subscription (to update operation statuses). The RP only verifies these grants; they are
created here with the signed-in user's credential.
"""

import hashlib
import json
import time
import uuid
from urllib.parse import quote

from azure.cli.core.azclierror import AzureResponseError, InvalidArgumentValueError
from azure.cli.core.util import send_raw_request
from knack.log import get_logger

from azext_workload_orchestration.common.consts import (
    HYBRID_COMPUTE_API_VERSION,
    MACHINE_SUBSCRIPTION_ROLE_DEFINITION_ID,
    MACHINE_TARGET_API_VERSION,
    MACHINE_TARGET_ROLE_DEFINITION_ID,
    ROLE_ASSIGNMENT_API_VERSION,
    get_arm_endpoint,
)

logger = get_logger(__name__)

ARC_MACHINE_TYPE = "arcmachine"
SCOPE_RETRY_ATTEMPTS = 12
SCOPE_RETRY_DELAY_SEC = 5
_RETRYABLE_CODES = ("PrincipalNotFound", "ResourceNotFound", "ParentResourceNotFound",
                    "InvalidResourceNamespace", "ScopeNotFound")


def get_machine_id(target_location):
    """Return the Arc machine ID of a --target-location value, or None for other types."""
    if not target_location:
        return None
    location_type = str(target_location.get("type") or "")
    machine_id = target_location.get("name")
    if location_type.lower() != ARC_MACHINE_TYPE or not machine_id:
        return None
    return str(machine_id)


def subscription_scope(resource_id):
    """Return /subscriptions/{id} for an ARM resource ID."""
    parts = resource_id.strip("/").split("/")
    if len(parts) < 2 or parts[0].lower() != "subscriptions":
        raise InvalidArgumentValueError(f"'{resource_id}' is not a valid ARM resource ID.")
    return f"/subscriptions/{parts[1]}"


def role_assignment_name(scope, principal_id, role_guid):
    """Name the assignment exactly as the RP does (SHA-256 over scope|principal|role, .NET Guid layout)."""
    digest = hashlib.sha256(f"{scope}|{principal_id}|{role_guid}".lower().encode("utf-8")).digest()
    return str(uuid.UUID(bytes_le=digest[:16]))


def get_machine_principal_id(cli_ctx, machine_id):
    """Return the system-assigned identity principal of an Arc machine."""
    url = f"{get_arm_endpoint(cli_ctx)}{machine_id}?api-version={HYBRID_COMPUTE_API_VERSION}"
    try:
        machine = send_raw_request(cli_ctx, "GET", url).json()
    except Exception as exc:  # pylint: disable=broad-except
        raise InvalidArgumentValueError(f"Could not read machine '{machine_id}': {exc}") from exc
    principal_id = ((machine or {}).get("identity") or {}).get("principalId")
    if not principal_id:
        raise InvalidArgumentValueError(
            f"Machine '{machine_id}' has no system-assigned managed identity. "
            "Reconnect the machine to Azure Arc and retry.")
    return principal_id


def grant_subscription_role(cli_ctx, resource_id, principal_id):
    """Grant the machine identity the subscription-scope role used for operation statuses."""
    return assign_role(cli_ctx, subscription_scope(resource_id), principal_id,
                       MACHINE_SUBSCRIPTION_ROLE_DEFINITION_ID)


def grant_target_role(cli_ctx, target_id, principal_id):
    """Grant the machine identity the Target-scope role; retries until the new Target is visible."""
    return assign_role(cli_ctx, target_id, principal_id, MACHINE_TARGET_ROLE_DEFINITION_ID,
                       attempts=SCOPE_RETRY_ATTEMPTS)


def assign_role(cli_ctx, scope, principal_id, role_guid, attempts=SCOPE_RETRY_ATTEMPTS,
                delay=SCOPE_RETRY_DELAY_SEC):
    """Create the role assignment idempotently; an existing equivalent assignment counts as success."""
    sub_scope = subscription_scope(scope)
    name = role_assignment_name(scope, principal_id, role_guid)
    url = (f"{get_arm_endpoint(cli_ctx)}{scope}/providers/Microsoft.Authorization/roleAssignments/"
           f"{name}?api-version={ROLE_ASSIGNMENT_API_VERSION}")
    body = {
        "properties": {
            "roleDefinitionId": f"{sub_scope}/providers/Microsoft.Authorization/roleDefinitions/{role_guid}",
            "principalId": principal_id,
            "principalType": "ServicePrincipal",
        }
    }
    for attempt in range(1, attempts + 1):
        try:
            send_raw_request(cli_ctx, "PUT", url, body=json.dumps(body),
                             headers=["Content-Type=application/json"])
            logger.info("Granted role %s on %s to principal %s.", role_guid, scope, principal_id)
            return name
        except Exception as exc:  # pylint: disable=broad-except
            message = str(exc)
            if "RoleAssignmentExists" in message:
                logger.info("Role %s on %s already granted to principal %s.", role_guid, scope, principal_id)
                return name
            if attempt < attempts and (_status(exc) == 404 or any(c in message for c in _RETRYABLE_CODES)):
                logger.debug("Role assignment on %s not possible yet (attempt %d/%d): %s",
                             scope, attempt, attempts, message)
                time.sleep(delay)
                continue
            raise AzureResponseError(
                f"Failed to grant role '{role_guid}' on '{scope}' to the machine identity "
                f"'{principal_id}': {message}. You need Microsoft.Authorization/roleAssignments/write "
                "on this scope (for example Owner or Role Based Access Control Administrator).") from exc
    return name


def find_target_role_assignments(cli_ctx, target_id):
    """Return the machine identity's Target-scope assignment IDs for a machine-bound Target.

    Best effort: returns an empty list when the Target is not machine-bound or cannot be read.
    """
    url = f"{get_arm_endpoint(cli_ctx)}{target_id}?api-version={MACHINE_TARGET_API_VERSION}"
    try:
        target = send_raw_request(cli_ctx, "GET", url).json() or {}
    except Exception as exc:  # pylint: disable=broad-except
        logger.debug("Could not read Target '%s' for machine role cleanup: %s", target_id, exc)
        return []
    machine_id = get_machine_id((target.get("properties") or {}).get("targetLocation"))
    if not machine_id:
        return []
    try:
        principal_id = get_machine_principal_id(cli_ctx, machine_id)
        return list_target_role_assignments(cli_ctx, target_id, principal_id)
    except Exception as exc:  # pylint: disable=broad-except
        logger.warning("Could not look up the machine identity's role assignments on '%s': %s",
                       target_id, exc)
        return []


def list_target_role_assignments(cli_ctx, target_id, principal_id):
    """Return the IDs of the machine identity's assignments made directly on the Target."""
    principal_filter = quote(f"principalId eq '{principal_id}'")
    url = (f"{get_arm_endpoint(cli_ctx)}{target_id}/providers/Microsoft.Authorization/roleAssignments"
           f"?api-version={ROLE_ASSIGNMENT_API_VERSION}&$filter={principal_filter}")
    assignments = send_raw_request(cli_ctx, "GET", url).json().get("value", []) or []
    role_suffix = f"/roleDefinitions/{MACHINE_TARGET_ROLE_DEFINITION_ID}".lower()
    return [
        a["id"] for a in assignments
        if str(a.get("properties", {}).get("scope", "")).lower() == target_id.lower()
        and str(a.get("properties", {}).get("roleDefinitionId", "")).lower().endswith(role_suffix)
    ]


def remove_role_assignments(cli_ctx, assignment_ids):
    """Delete role assignments by ID, best effort."""
    for assignment_id in assignment_ids:
        url = f"{get_arm_endpoint(cli_ctx)}{assignment_id}?api-version={ROLE_ASSIGNMENT_API_VERSION}"
        try:
            send_raw_request(cli_ctx, "DELETE", url)
            logger.info("Removed role assignment %s.", assignment_id)
        except Exception as exc:  # pylint: disable=broad-except
            if _status(exc) != 404:
                logger.warning("Could not remove role assignment '%s': %s", assignment_id, exc)


def _status(exc):
    response = getattr(exc, "response", None)
    return getattr(response, "status_code", None)
