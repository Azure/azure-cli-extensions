# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for
# license information.
# --------------------------------------------------------------------------------------------

import json
from azure.cli.core.azclierror import InvalidArgumentValueError, ValidationError
from azure.cli.core.commands.client_factory import get_mgmt_service_client
from azure.mgmt.core.tools import parse_resource_id
from knack.log import get_logger
from knack.prompting import prompt_y_n, NoTTYException

logger = get_logger(__name__)


K8S_EXTENSION_NAME = "k8s-extension"

# Tag used to identify storage accounts created for AKS backup
# Format: AKSAzureBackup: <location>
AKS_BACKUP_TAG_KEY = "AKSAzureBackup"


def _ensure_k8s_extension(cmd, yes=False):
    """Ensure the k8s-extension CLI extension is installed and importable.

    If the extension is not installed, prompt the user to install it
    (or install silently when ``yes`` is True). Raises
    ``ValidationError`` if the user declines.
    """
    from azure.cli.core.extension.operations import add_extension_to_path

    try:
        add_extension_to_path(K8S_EXTENSION_NAME)
        from importlib import import_module
        import_module("azext_k8s_extension.custom")  # verify importable
        return
    except (ImportError, Exception):  # pylint: disable=broad-except
        pass

    install_msg = (
        f"The '{K8S_EXTENSION_NAME}' CLI extension is required to install "
        "the data protection extension on the AKS cluster but is not "
        "installed. Install it now?"
    )
    proceed = yes
    if not proceed:
        try:
            proceed = prompt_y_n(install_msg, default="y")
        except NoTTYException:
            proceed = False
    if not proceed:
        raise ValidationError(
            f"The '{K8S_EXTENSION_NAME}' CLI extension is required for "
            "AKS backup operations.\n"
            f"Run `az extension add --name {K8S_EXTENSION_NAME}` "
            "and retry, or rerun with --yes to auto-install."
        )

    logger.warning("Installing CLI extension '%s'...", K8S_EXTENSION_NAME)
    from azure.cli.core.extension.operations import add_extension
    add_extension(cmd=cmd, extension_name=K8S_EXTENSION_NAME)
    add_extension_to_path(K8S_EXTENSION_NAME)


def _check_and_assign_role(
        cmd, role, assignee_object_id, scope, identity_name="identity", max_retries=3, retry_delay=10):
    """
    Check if a role assignment already exists, and create it if not.

    Args:
        cmd: CLI command context
        role: Role name (e.g., 'Contributor', 'Reader')
        assignee_object_id: Object ID of the managed identity to assign the role to
        scope: Resource ID scope for the role assignment
        identity_name: Friendly name for log messages
        max_retries: Max retries for transient failures
        retry_delay: Delay in seconds between retries

    Returns:
        True if role was assigned (new or existing), raises on failure
    """
    import time
    from azure.cli.command_modules.role.custom import list_role_assignments, create_role_assignment

    # AKS backup assigns roles only to managed identities; use their object IDs to avoid Graph lookup.
    manual_command = (
        f'az role assignment create --role "{role}" --assignee-object-id "{assignee_object_id}" '
        f'--assignee-principal-type "ServicePrincipal" --scope "{scope}"'
    )

    # Check if role assignment already exists
    try:
        if list_role_assignments(
                cmd, assignee_object_id=assignee_object_id, role=role, scope=scope, include_inherited=True):
            logger.warning("\tRole '%s' already assigned to %s", role, identity_name)
            return True
    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.warning("\tWarning: Could not list role assignments for %s: %s", identity_name, str(e)[:100])
        # Continue to try creating the assignment

    # Try to create with retries for transient identity propagation errors
    for attempt in range(max_retries):
        try:
            create_role_assignment(
                cmd,
                role=role,
                assignee_object_id=assignee_object_id,
                assignee_principal_type="ServicePrincipal",
                scope=scope)
            logger.warning("\tRole '%s' assigned to %s", role, identity_name)
            return True
        except Exception as e:  # pylint: disable=broad-exception-caught
            error_str = str(e).lower()

            # Already exists — treat as success
            if "conflict" in error_str or "already exists" in error_str:
                logger.warning("\tRole '%s' already assigned to %s", role, identity_name)
                return True

            # Principal not found — retryable (identity propagation)
            is_propagation_error = (
                "principal" in error_str
                or "does not exist" in error_str
                or "cannot find" in error_str
            )
            if is_propagation_error and attempt < max_retries - 1:
                logger.warning("\tWaiting for identity to propagate... (attempt %d/%d)", attempt + 1, max_retries)
                time.sleep(retry_delay)
                continue

            # Permission denied — actionable error
            if "authorization" in error_str or "forbidden" in error_str:
                raise InvalidArgumentValueError(
                    f"Insufficient permissions to assign '{role}' role to {identity_name}.\n"
                    f"Run manually:\n\n"
                    f"  {manual_command}\n"
                )

            # Non-retryable error — break and raise
            break

    raise InvalidArgumentValueError(
        f"Failed to assign '{role}' role to {identity_name}.\n"
        f"Run manually:\n\n"
        f"  {manual_command}\n"
    )


def _validate_request(datasource_id, backup_strategy, configuration_params):
    """
    Validate the request parameters. Raises InvalidArgumentValueError on validation failure.

    Args:
        datasource_id: Full ARM resource ID of the AKS cluster
        backup_strategy: Backup strategy (Week, Month, DisasterRecovery, Custom)
        configuration_params: Dict with configuration settings (camelCase keys)
            - storageAccountResourceId: Storage account resource ID
            - blobContainerName: Blob container name
            - backupResourceGroupId: Resource group for backup resources
            - backupVaultId: Backup vault resource ID (required for Custom)
            - backupPolicyId: Backup policy resource ID (required for Custom)
            - tags: Resource tags dict
    """
    # Ensure configuration_params is a dict
    if configuration_params is None:
        configuration_params = {}

    # Parse if string
    if isinstance(configuration_params, str):
        try:
            json.loads(configuration_params)
        except json.JSONDecodeError:
            raise InvalidArgumentValueError("Invalid JSON in backup-configuration-file")

    # Validate Custom strategy requirements
    if backup_strategy == 'Custom':
        if not configuration_params.get("backupVaultId"):
            raise InvalidArgumentValueError(
                "backupVaultId is required in --backup-configuration-file when using Custom strategy"
            )
        if not configuration_params.get("backupPolicyId"):
            raise InvalidArgumentValueError(
                "backupPolicyId is required in --backup-configuration-file when using Custom strategy"
            )

    # Parse cluster subscription for validation
    cluster_id_parts = parse_resource_id(datasource_id)
    cluster_subscription_id = cluster_id_parts['subscription']

    # Validate provided resource IDs are in the same subscription as cluster
    backup_resource_group_id = configuration_params.get("backupResourceGroupId")
    if backup_resource_group_id:
        rg_parts = parse_resource_id(backup_resource_group_id)
        if rg_parts['subscription'].lower() != cluster_subscription_id.lower():
            raise InvalidArgumentValueError(
                f"backupResourceGroupId must be in the same subscription as the cluster. "
                f"Cluster subscription: {cluster_subscription_id}, "
                f"Resource group subscription: {rg_parts['subscription']}"
            )

    storage_account_id = configuration_params.get("storageAccountResourceId")
    if storage_account_id:
        sa_parts = parse_resource_id(storage_account_id)
        if sa_parts['subscription'].lower() != cluster_subscription_id.lower():
            raise InvalidArgumentValueError(
                f"storageAccountResourceId must be in the same subscription as the cluster. "
                f"Cluster subscription: {cluster_subscription_id}, "
                f"Storage account subscription: {sa_parts['subscription']}"
            )

    backup_vault_id = configuration_params.get("backupVaultId")
    if backup_vault_id:
        vault_parts = parse_resource_id(backup_vault_id)
        if vault_parts['subscription'].lower() != cluster_subscription_id.lower():
            raise InvalidArgumentValueError(
                f"backupVaultId must be in the same subscription as the cluster. "
                f"Cluster subscription: {cluster_subscription_id}, "
                f"Backup vault subscription: {vault_parts['subscription']}"
            )


def _check_existing_backup_instance(resource_client, datasource_id, cluster_name):
    """
    Check if a backup instance already exists for this cluster using extension routing.

    Calls: GET {datasource_id}/providers/Microsoft.DataProtection/backupInstances

    Returns:
        None if no backup instance exists, raises error with details if one exists
    """
    logger.warning("Checking for existing backup configuration...")

    try:
        # Use extension routing to query backup instances on the cluster
        extension_resource_id = f"{datasource_id}/providers/Microsoft.DataProtection/backupInstances"
        response = resource_client.resources.get_by_id(
            extension_resource_id,
            api_version="2024-04-01"
        )

        # Parse the response to get backup instances list
        bi_list = []
        if hasattr(response, 'value'):
            bi_list = response.value if response.value else []
        elif hasattr(response, 'additional_properties'):
            props = response.additional_properties
            if isinstance(props, dict) and 'value' in props:
                bi_list = props['value'] if props['value'] else []

        # If list is empty, no backup instance exists
        if not bi_list:
            logger.warning("No existing backup instance found")
            return None

        # Get details of the first backup instance
        bi = bi_list[0] if isinstance(bi_list, list) else bi_list
        bi_id = bi.get('id', 'Unknown') if isinstance(bi, dict) else getattr(bi, 'id', 'Unknown')
        bi_name = bi.get('name', 'Unknown') if isinstance(bi, dict) else getattr(bi, 'name', 'Unknown')

        # Get protection status from properties
        bi_properties = bi.get('properties', {}) if isinstance(bi, dict) else getattr(bi, 'properties', {})
        if isinstance(bi_properties, dict):
            protection_status = bi_properties.get('currentProtectionState', 'Unknown')
            protection_error = bi_properties.get('protectionErrorDetails', None)
        else:
            protection_status = getattr(bi_properties, 'current_protection_state', 'Unknown')
            protection_error = getattr(bi_properties, 'protection_error_details', None)

        # Parse vault info from the BI resource ID
        # Format: /subscriptions/../resourceGroups/../providers/
        #   Microsoft.DataProtection/backupVaults/{vault}/backupInstances/{bi}
        vault_name = "Unknown"
        vault_rg = "Unknown"
        if bi_id and '/backupvaults/' in str(bi_id).lower():
            bi_parts = parse_resource_id(bi_id)
            vault_name = bi_parts.get('name', 'Unknown')
            vault_rg = bi_parts.get('resource_group', 'Unknown')

        logger.warning("Found existing backup instance!")
        logger.warning("  - Backup Instance: %s", bi_name)
        logger.warning("  - Backup Vault:    %s", vault_name)
        logger.warning("  - Resource Group:  %s", vault_rg)
        logger.warning("  - Protection State: %s", protection_status)

        error_info = ""
        if protection_error:
            if isinstance(protection_error, dict):
                error_msg = protection_error.get('message', str(protection_error))
            else:
                error_msg = str(protection_error)
            if len(str(error_msg)) > 100:
                logger.warning("  - Error Details:   %s...", error_msg[:100])
            else:
                logger.warning("  - Error Details:   %s", error_msg)
            error_info = f"\n  Protection Error: {error_msg}\n"

        raise InvalidArgumentValueError(
            f"Cluster '{cluster_name}' is already protected by a backup instance.\n\n"
            f"Existing Backup Configuration:\n"
            f"  Backup Instance: {bi_name}\n"
            f"  Backup Vault:    {vault_name}\n"
            f"  Resource Group:  {vault_rg}\n"
            f"  Protection State: {protection_status}{error_info}\n"
            f"To reconfigure backup, first delete the existing backup instance:\n\n"
            f"  az dataprotection backup-instance delete \\\n"
            f"    --name \"{bi_name}\" \\\n"
            f"    --vault-name \"{vault_name}\" \\\n"
            f"    --resource-group \"{vault_rg}\" \\\n"
            f"    --yes\n\n"
            f"Then re-run this command."
        )

    except InvalidArgumentValueError:
        raise
    except Exception as e:  # pylint: disable=broad-exception-caught
        # 404 or other errors mean no backup instance exists
        error_str = str(e).lower()
        if "not found" in error_str or "404" in error_str or "does not exist" in error_str:
            logger.warning("No existing backup instance found")
            return None
        # For other errors, log and continue (don't block on extension routing failures)
        logger.warning("Could not check for existing backup (will proceed): %s", str(e)[:100])
        return None

    logger.warning("No existing backup instance found")
    return None


def _get_cluster_msi_principal_id(cluster_resource, cluster_name):
    """
    Extract the managed identity principal ID from an AKS cluster resource.

    Supports both:
    - System-Assigned Managed Identity (SAMI): identity.principal_id
    - User-Assigned Managed Identity (UAMI): identity.user_assigned_identities[*].principal_id

    Returns:
        str: principal ID of the cluster's managed identity
    Raises:
        InvalidArgumentValueError if no managed identity is found
    """
    identity = cluster_resource.identity
    if not identity:
        raise InvalidArgumentValueError(
            f"Cluster '{cluster_name}' does not have a managed identity configured.\n"
            f"AKS backup requires a cluster with managed identity enabled."
        )

    identity_type = getattr(identity, 'type', '') or ''

    # System-assigned identity
    if identity.principal_id:
        logger.warning("Identity type: %s (system-assigned)", identity_type)
        return identity.principal_id

    # User-assigned identity — get the first UAMI's principal ID
    user_assigned = getattr(identity, 'user_assigned_identities', None)
    if user_assigned:
        # user_assigned_identities is a dict: {resource_id: {principal_id, client_id}}
        if isinstance(user_assigned, dict):
            for uami_id, uami_info in user_assigned.items():
                principal_id = None
                if isinstance(uami_info, dict):
                    principal_id = uami_info.get('principal_id') or uami_info.get('principalId')
                else:
                    principal_id = getattr(uami_info, 'principal_id', None) or getattr(uami_info, 'principalId', None)

                if principal_id:
                    uami_name = uami_id.split('/')[-1] if '/' in uami_id else uami_id
                    logger.warning("Identity type: %s (user-assigned: %s)", identity_type, uami_name)
                    return principal_id

    raise InvalidArgumentValueError(
        f"Could not extract managed identity principal ID from cluster '{cluster_name}'.\n"
        f"Identity type: {identity_type}\n"
        f"AKS backup requires a cluster with a system-assigned or user-assigned managed identity."
    )


def _validate_cluster(resource_client, datasource_id, cluster_name):
    """Validate the AKS cluster exists and get its details."""
    cluster_resource = resource_client.resources.get_by_id(datasource_id, api_version="2024-08-01")
    cluster_location = cluster_resource.location
    logger.warning("Cluster: %s", cluster_name)
    logger.warning("Location: %s", cluster_location)
    cluster_identity_principal_id = _get_cluster_msi_principal_id(cluster_resource, cluster_name)
    logger.warning("[OK] Cluster validated")
    return cluster_resource, cluster_location, cluster_identity_principal_id


def _is_not_found_error(error):
    status_code = getattr(error, "status_code", None)
    response = getattr(error, "response", None)
    if status_code is None and response is not None:
        status_code = getattr(response, "status_code", None)
    error_message = str(error).lower()
    return (
        status_code == 404
        or "404" in error_message
        or "not found" in error_message
        or "could not be found" in error_message
        or "does not exist" in error_message
    )


def _plan_backup_resource_group(
        resource_client, cluster_subscription_id, cluster_location,
        backup_resource_group_id=None):
    """Resolve the backup resource group without modifying Azure resources."""
    if backup_resource_group_id:
        resource_group_name = parse_resource_id(
            backup_resource_group_id)['resource_group']
        try:
            resource_group = resource_client.resource_groups.get(
                resource_group_name)
        except Exception as ex:  # pylint: disable=broad-exception-caught
            raise InvalidArgumentValueError(
                f"Resource group '{resource_group_name}' not found. "
                "Please ensure the resource group exists or remove "
                "'backupResourceGroupId' from configuration to create "
                "one automatically."
            ) from ex
        resource_group_id = getattr(resource_group, 'id', None) or \
            backup_resource_group_id
        return {
            "action": "reuse",
            "source": "configuration",
            "name": resource_group_name,
            "id": resource_group_id,
            "resource": resource_group,
        }

    logger.warning(
        "Searching for existing AKS backup resource group in region %s...",
        cluster_location)
    resource_group = _find_existing_backup_resource_group(
        resource_client, cluster_location)
    if resource_group:
        resource_group_name = resource_group.name
        resource_group_id = getattr(resource_group, 'id', None) or (
            f"/subscriptions/{cluster_subscription_id}/resourceGroups/"
            f"{resource_group_name}"
        )
        return {
            "action": "reuse",
            "source": f"tag {AKS_BACKUP_TAG_KEY}={cluster_location}",
            "name": resource_group_name,
            "id": resource_group_id,
            "resource": resource_group,
        }

    resource_group_name = _generate_backup_resource_group_name(
        cluster_location)
    try:
        resource_group = resource_client.resource_groups.get(
            resource_group_name)
    except Exception as ex:  # pylint: disable=broad-exception-caught
        if not _is_not_found_error(ex):
            raise InvalidArgumentValueError(
                f"Unable to verify generated backup resource group "
                f"'{resource_group_name}': {ex}"
            ) from ex
    else:
        return {
            "action": "reuse",
            "source": "existing generated-name resource group",
            "name": resource_group_name,
            "id": getattr(resource_group, 'id', None) or (
                f"/subscriptions/{cluster_subscription_id}/resourceGroups/"
                f"{resource_group_name}"
            ),
            "resource": resource_group,
        }

    return {
        "action": "create",
        "source": "generated name",
        "name": resource_group_name,
        "id": (
            f"/subscriptions/{cluster_subscription_id}/resourceGroups/"
            f"{resource_group_name}"
        ),
        "resource": None,
    }


def _validate_backup_storage_account_location(
        storage_account, storage_account_id, cluster_location):
    storage_location = getattr(storage_account, "location", None)
    if (
            isinstance(storage_location, str)
            and storage_location.lower() != cluster_location.lower()):
        raise InvalidArgumentValueError(
            f"Storage account '{storage_account_id}' is in "
            f"'{storage_location}', but it must be in the same location as "
            f"the AKS cluster ('{cluster_location}')."
        )


def _plan_backup_storage_account(
        cmd, cluster_subscription_id, cluster_location,
        cluster_name, cluster_resource_group_name,
        backup_resource_group_name, storage_account_id=None,
        blob_container_name=None, existing_extension=None):
    """Resolve the backup storage account without modifying it."""
    if existing_extension:
        storage_account, storage_account_name, container_name, \
            storage_account_rg = _get_storage_account_from_extension(
                cmd, existing_extension, cluster_subscription_id)
        if storage_account:
            storage_account_id = (
                getattr(storage_account, 'id', None)
                or _generate_arm_id(
                    cluster_subscription_id,
                    storage_account_rg,
                    "Microsoft.Storage/storageAccounts",
                    storage_account_name,
                )
            )
            _validate_backup_storage_account_location(
                storage_account, storage_account_id, cluster_location)
            return {
                "action": "reuse",
                "source": "existing AKS backup extension",
                "name": storage_account_name,
                "id": storage_account_id,
                "resource": storage_account,
                "resource_group_name": storage_account_rg,
                "container_name": container_name,
                "from_existing_extension": True,
            }

    from azure.mgmt.storage import StorageManagementClient
    storage_client = get_mgmt_service_client(
        cmd.cli_ctx, StorageManagementClient,
        subscription_id=cluster_subscription_id)

    if storage_account_id:
        storage_account_parts = parse_resource_id(storage_account_id)
        storage_account_name = storage_account_parts['name']
        storage_account_rg = storage_account_parts['resource_group']
        try:
            storage_account = storage_client.storage_accounts.get_properties(
                storage_account_rg, storage_account_name)
        except Exception as ex:  # pylint: disable=broad-exception-caught
            raise InvalidArgumentValueError(
                f"Storage account '{storage_account_id}' could not be read: "
                f"{ex}"
            ) from ex
        _validate_backup_storage_account_location(
            storage_account, storage_account_id, cluster_location)
        container_name = blob_container_name or \
            _generate_backup_storage_account_container_name(
                cluster_name, cluster_resource_group_name)
        return {
            "action": "reuse",
            "source": "configuration",
            "name": storage_account_name,
            "id": getattr(storage_account, 'id', None) or storage_account_id,
            "resource": storage_account,
            "resource_group_name": storage_account_rg,
            "container_name": container_name,
        }

    logger.warning(
        "Searching for existing AKS backup storage account in region %s...",
        cluster_location)
    storage_account, storage_account_rg = \
        _find_existing_backup_storage_account(
            storage_client, cluster_location)
    if storage_account:
        storage_account_name = storage_account.name
        storage_account_id = (
            getattr(storage_account, 'id', None)
            or _generate_arm_id(
                cluster_subscription_id,
                storage_account_rg,
                "Microsoft.Storage/storageAccounts",
                storage_account_name,
            )
        )
        _validate_backup_storage_account_location(
            storage_account, storage_account_id, cluster_location)
        return {
            "action": "reuse",
            "source": f"tag {AKS_BACKUP_TAG_KEY}={cluster_location}",
            "name": storage_account_name,
            "id": storage_account_id,
            "resource": storage_account,
            "resource_group_name": storage_account_rg,
            "container_name": _generate_backup_storage_account_container_name(
                cluster_name, cluster_resource_group_name),
        }

    storage_account_name = _generate_backup_storage_account_name(
        cluster_location)
    return {
        "action": "create",
        "source": "generated name",
        "name": storage_account_name,
        "id": _generate_arm_id(
            cluster_subscription_id,
            backup_resource_group_name,
            "Microsoft.Storage/storageAccounts",
            storage_account_name,
        ),
        "resource": None,
        "resource_group_name": backup_resource_group_name,
        "container_name": _generate_backup_storage_account_container_name(
            cluster_name, cluster_resource_group_name),
    }


def _plan_backup_infrastructure(
        cmd, resource_client, cluster_subscription_id, cluster_location,
        cluster_name, cluster_resource_group_name, configuration_params):
    """Resolve all RG and storage selections before customer consent."""
    resource_group_plan = _plan_backup_resource_group(
        resource_client,
        cluster_subscription_id,
        cluster_location,
        configuration_params.get("backupResourceGroupId"),
    )
    existing_extension = _get_existing_backup_extension(
        cmd,
        cluster_subscription_id,
        cluster_resource_group_name,
        cluster_name,
    )
    storage_account_plan = _plan_backup_storage_account(
        cmd,
        cluster_subscription_id,
        cluster_location,
        cluster_name,
        cluster_resource_group_name,
        resource_group_plan["name"],
        configuration_params.get("storageAccountResourceId"),
        configuration_params.get("blobContainerName"),
        existing_extension,
    )
    return {
        "resource_group": resource_group_plan,
        "storage_account": storage_account_plan,
        "existing_extension": existing_extension,
    }


def _find_existing_backup_resource_group(resource_client, cluster_location):
    """
    Search for an existing AKS backup resource group in the subscription by tag.

    Looks for resource groups with tag: AKSAzureBackup = <location>

    Returns:
        resource_group if found, None otherwise
    """
    try:
        # List all resource groups in the subscription
        for rg in resource_client.resource_groups.list():
            if rg.tags:
                # Check if this RG has the AKS backup tag matching the location
                tag_value = rg.tags.get(AKS_BACKUP_TAG_KEY)
                if tag_value and tag_value.lower() == cluster_location.lower():
                    return rg
    except Exception:  # pylint: disable=broad-exception-caught
        # If we can't list resource groups, we'll create a new one
        pass
    return None


def _setup_resource_group(cmd, resource_client, backup_resource_group_id,
                          cluster_location, _cluster_name,
                          cluster_identity_principal_id, resource_tags,
                          resource_group_plan=None):
    """Create or reuse the exact backup resource group in the plan."""
    if resource_group_plan is None:
        cluster_subscription_id = None
        if backup_resource_group_id:
            cluster_subscription_id = parse_resource_id(
                backup_resource_group_id)['subscription']
        else:
            cluster_subscription_id = getattr(
                resource_client, 'subscription_id', None)
            if not isinstance(cluster_subscription_id, str):
                resource_config = getattr(resource_client, '_config', None)
                cluster_subscription_id = getattr(
                    resource_config, 'subscription_id', None)
        if not isinstance(cluster_subscription_id, str) or not \
                cluster_subscription_id:
            raise InvalidArgumentValueError(
                "Unable to determine the subscription for the backup "
                "resource group"
            )
        resource_group_plan = _plan_backup_resource_group(
            resource_client,
            cluster_subscription_id,
            cluster_location,
            backup_resource_group_id,
        )

    backup_resource_group_name = resource_group_plan["name"]
    if resource_group_plan["action"] == "reuse":
        backup_resource_group = resource_group_plan["resource"]
        logger.warning(
            "Using confirmed backup resource group: %s (%s)",
            backup_resource_group_name,
            resource_group_plan["source"])
    else:
        logger.warning(
            "Creating confirmed backup resource group: %s",
            backup_resource_group_name)
        rg_tags = {AKS_BACKUP_TAG_KEY: cluster_location}
        if resource_tags:
            rg_tags.update(resource_tags)
        backup_resource_group = resource_client.resource_groups.create_or_update(
            backup_resource_group_name,
            {"location": cluster_location, "tags": rg_tags})

    logger.warning("Resource Group: %s", backup_resource_group.id)
    _check_and_assign_role(
        cmd,
        role="Contributor",
        assignee_object_id=cluster_identity_principal_id,
        scope=backup_resource_group.id,
        identity_name="cluster identity")
    logger.warning("[OK] Resource group ready")

    return backup_resource_group, backup_resource_group_name


def _find_existing_backup_storage_account(storage_client, cluster_location):
    """
    Search for an existing AKS backup storage account in the subscription by tag.

    Looks for storage accounts with tag: AKSAzureBackup = <location>

    Returns:
        tuple: (storage_account, resource_group_name) if found, (None, None) otherwise
    """
    try:
        # List all storage accounts in the subscription
        for sa in storage_client.storage_accounts.list():
            if sa.tags:
                # Check if this SA has the AKS backup tag matching the location
                tag_value = sa.tags.get(AKS_BACKUP_TAG_KEY)
                if tag_value and tag_value.lower() == cluster_location.lower():
                    # Parse resource group from the SA id
                    sa_parts = parse_resource_id(sa.id)
                    return sa, sa_parts['resource_group']
    except Exception:  # pylint: disable=broad-exception-caught
        # If we can't list storage accounts, we'll create a new one
        pass
    return None, None


def _setup_storage_account(cmd, cluster_subscription_id, storage_account_id,
                           blob_container_name, backup_resource_group_name,
                           cluster_location, cluster_name,
                           cluster_resource_group_name, resource_tags,
                           storage_account_plan=None):
    """Create or reuse the exact backup storage account in the plan."""
    from azure.mgmt.storage import StorageManagementClient
    from azure.mgmt.storage.models import Sku, StorageAccountCreateParameters

    storage_client = get_mgmt_service_client(
        cmd.cli_ctx, StorageManagementClient,
        subscription_id=cluster_subscription_id)

    if storage_account_plan is not None:
        backup_storage_account_name = storage_account_plan["name"]
        storage_account_rg = storage_account_plan["resource_group_name"]
        backup_storage_account_container_name = \
            storage_account_plan["container_name"]
        if storage_account_plan["action"] == "reuse":
            backup_storage_account = storage_account_plan["resource"]
            logger.warning(
                "Using confirmed storage account: %s (%s)",
                backup_storage_account.id,
                storage_account_plan["source"])
        else:
            logger.warning(
                "Creating confirmed storage account: %s",
                storage_account_plan["id"])
            sa_tags = {AKS_BACKUP_TAG_KEY: cluster_location}
            if resource_tags:
                sa_tags.update(resource_tags)
            storage_params = StorageAccountCreateParameters(
                location=cluster_location,
                kind="StorageV2",
                sku=Sku(name="Standard_LRS"),
                allow_blob_public_access=False,
                allow_shared_key_access=False,
                tags=sa_tags,
            )
            backup_storage_account = storage_client.storage_accounts.begin_create(
                resource_group_name=storage_account_rg,
                account_name=backup_storage_account_name,
                parameters=storage_params).result()
    else:
        storage_account_rg = backup_resource_group_name
        if storage_account_id:
            sa_parts = parse_resource_id(storage_account_id)
            backup_storage_account_name = sa_parts['name']
            storage_account_rg = sa_parts['resource_group']
            logger.warning(
                "Using provided storage account: %s",
                backup_storage_account_name)
            backup_storage_account = \
                storage_client.storage_accounts.get_properties(
                    storage_account_rg, backup_storage_account_name)
            backup_storage_account_container_name = \
                blob_container_name or \
                _generate_backup_storage_account_container_name(
                    cluster_name, cluster_resource_group_name)
        else:
            logger.warning(
                "Searching for existing AKS backup storage account in "
                "region %s...", cluster_location)
            backup_storage_account, existing_rg = \
                _find_existing_backup_storage_account(
                    storage_client, cluster_location)
            if backup_storage_account:
                backup_storage_account_name = backup_storage_account.name
                storage_account_rg = existing_rg
                logger.warning(
                    "Found existing backup storage account: %s",
                    backup_storage_account_name)
            else:
                backup_storage_account_name = \
                    _generate_backup_storage_account_name(cluster_location)
                logger.warning(
                    "Creating storage account: %s",
                    backup_storage_account_name)
                sa_tags = {AKS_BACKUP_TAG_KEY: cluster_location}
                if resource_tags:
                    sa_tags.update(resource_tags)
                storage_params = StorageAccountCreateParameters(
                    location=cluster_location,
                    kind="StorageV2",
                    sku=Sku(name="Standard_LRS"),
                    allow_blob_public_access=False,
                    allow_shared_key_access=False,
                    tags=sa_tags,
                )
                backup_storage_account = \
                    storage_client.storage_accounts.begin_create(
                        resource_group_name=storage_account_rg,
                        account_name=backup_storage_account_name,
                        parameters=storage_params).result()
            backup_storage_account_container_name = \
                _generate_backup_storage_account_container_name(
                    cluster_name, cluster_resource_group_name)

    logger.warning("Storage Account: %s", backup_storage_account.id)
    logger.warning(
        "Creating blob container: %s",
        backup_storage_account_container_name)
    storage_client.blob_containers.create(
        storage_account_rg,
        backup_storage_account_name,
        backup_storage_account_container_name,
        {})
    logger.warning("[OK] Storage account ready")

    return (
        backup_storage_account,
        backup_storage_account_name,
        backup_storage_account_container_name,
    )


def _install_backup_extension(cmd, cluster_subscription_id,
                              cluster_resource_group_name, cluster_name,
                              backup_storage_account_name,
                              backup_storage_account_container_name,
                              backup_resource_group_name,
                              backup_storage_account, yes=False):
    """Install backup extension on the cluster."""
    backup_extension = _create_backup_extension(
        cmd,
        cluster_subscription_id,
        cluster_resource_group_name,
        cluster_name,
        backup_storage_account_name,
        backup_storage_account_container_name,
        backup_resource_group_name,
        cluster_subscription_id,
        yes=yes)

    _check_and_assign_role(
        cmd,
        role="Storage Blob Data Contributor",
        assignee_object_id=backup_extension.aks_assigned_identity.principal_id,
        scope=backup_storage_account.id,
        identity_name="backup extension identity")
    logger.warning("[OK] Backup extension ready")

    return backup_extension


def _get_existing_backup_extension(cmd, cluster_subscription_id,
                                   cluster_resource_group_name, cluster_name):
    """
    Check if a backup extension already exists on the cluster.

    Returns:
        extension object if found and healthy, None if not found.
        Raises on Failed or transient states.
    """
    from azext_dataprotection.vendored_sdks.azure_mgmt_kubernetesconfiguration import (
        SourceControlConfigurationClient)
    k8s_configuration_client = get_mgmt_service_client(
        cmd.cli_ctx, SourceControlConfigurationClient,
        subscription_id=cluster_subscription_id)

    try:
        extensions = k8s_configuration_client.extensions.list(
            cluster_rp="Microsoft.ContainerService",
            cluster_resource_name="managedClusters",
            resource_group_name=cluster_resource_group_name,
            cluster_name=cluster_name)

        for page in extensions.by_page():
            for extension in page:
                ext_type = extension.extension_type
                if ext_type and ext_type.lower() == 'microsoft.dataprotection.kubernetes':
                    provisioning_state = extension.provisioning_state
                    if provisioning_state == "Succeeded":
                        return extension
                    if provisioning_state == "Failed":
                        raise InvalidArgumentValueError(
                            f"Data protection extension '{extension.name}' exists "
                            f"on cluster '{cluster_name}' but is in Failed state.\n"
                            f"Please take corrective action before running this command again:\n"
                            f"  1. Check extension logs: az k8s-extension show "
                            f"--name {extension.name} --cluster-name {cluster_name} "
                            f"--resource-group {cluster_resource_group_name} "
                            f"--cluster-type managedClusters\n"
                            f"  2. Delete the failed extension: az k8s-extension delete "
                            f"--name {extension.name} --cluster-name {cluster_name} "
                            f"--resource-group {cluster_resource_group_name} "
                            f"--cluster-type managedClusters --yes\n"
                            f"  3. Re-run this command to install a fresh extension.\n"
                            f"For troubleshooting, visit: https://aka.ms/aksclusterbackup"
                        )
                    raise InvalidArgumentValueError(
                        f"Data protection extension '{extension.name}' "
                        f"is in '{provisioning_state}' state.\n"
                        f"Please wait for the operation to complete and try again."
                    )
    except InvalidArgumentValueError:
        raise
    except Exception:  # pylint: disable=broad-exception-caught
        pass

    return None


def _get_storage_account_from_extension(cmd, extension, cluster_subscription_id):
    """
    Extract the storage account details from an existing backup extension's configuration.

    The extension stores config in Velero-style keys:
      - configuration.backupStorageLocation.config.storageAccount
      - configuration.backupStorageLocation.bucket
      - configuration.backupStorageLocation.config.resourceGroup

    Returns:
        tuple: (storage_account_object, storage_account_name, container_name, resource_group)
    """
    from azure.mgmt.storage import StorageManagementClient

    config = extension.configuration_settings or {}
    sa_name = config.get("configuration.backupStorageLocation.config.storageAccount")
    container = config.get("configuration.backupStorageLocation.bucket")
    sa_rg = config.get("configuration.backupStorageLocation.config.resourceGroup")

    if not sa_name or not sa_rg:
        return None, None, None, None

    logger.warning(
        "Extension is configured with storage account: "
        "%s (RG: %s, container: %s)", sa_name, sa_rg, container)

    storage_client = get_mgmt_service_client(
        cmd.cli_ctx, StorageManagementClient,
        subscription_id=cluster_subscription_id)
    try:
        sa = storage_client.storage_accounts.get_properties(sa_rg, sa_name)
        return sa, sa_name, container, sa_rg
    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.warning(
            "Warning: Could not fetch storage account '%s' "
            "from extension config: %s", sa_name, str(e)[:100])
        return None, None, None, None


def _find_existing_backup_vault(
    cmd, cluster_subscription_id, cluster_location, backup_resource_group_name=None
):
    """
    Search for an existing AKS backup vault by tag, scoped to the explicit
    backup resource group when one is known.

    Looks for backup vaults with tag: AKSAzureBackup = <location>

    Scoping the ``list`` call to ``backup_resource_group_name`` (derived from
    the caller-supplied ``backupResourceGroupId``, or the per-cluster
    resource group we just created/validated) is required: without it, every
    parallel run/test that happens to omit ``backupResourceGroupId`` shares
    the same subscription-wide, tag-matched vault, so one run's
    ``aks delete``/vault cleanup can race another run's discovery and lookup
    (``ResourceGroupBeingDeleted``/404 on the shared vault). Restricting
    discovery to the caller's own resource group keeps each run isolated.

    Returns:
        backup_vault if found, None otherwise
    """
    from azext_dataprotection.aaz.latest.dataprotection.backup_vault import List as _BackupVaultList

    try:
        list_args = {"subscription": cluster_subscription_id}
        if backup_resource_group_name:
            list_args["resource_group"] = backup_resource_group_name
        vaults = _BackupVaultList(cli_ctx=cmd.cli_ctx)(command_args=list_args)

        for vault in vaults:
            if vault.get('tags'):
                # Check if this vault has the AKS backup tag matching the location
                tag_value = vault['tags'].get(AKS_BACKUP_TAG_KEY)
                if tag_value and tag_value.lower() == cluster_location.lower():
                    return vault
    except Exception:  # pylint: disable=broad-exception-caught
        # If we can't list vaults, we'll create a new one
        pass
    return None


def _wait_for_backup_vault_ready(
    cmd, backup_vault_name, backup_resource_group_name,
    cluster_subscription_id, retries=30, interval_seconds=10
):
    """
    Poll the backup vault until its service-reported ``provisioningState``
    reaches a terminal state (or a bounded number of retries is exhausted).

    ``_BackupVaultCreate(...).result()`` returns as soon as the ARM PUT's LRO
    completes, but the vault's own ``provisioningState`` can briefly lag
    behind (eventual consistency) before role-assignment/backup-instance
    operations against it will reliably succeed. This uses precise, bounded
    polling against the service-visible state rather than a fixed sleep.

    Returns the latest vault payload (refreshed via Show) when available;
    falls back to whatever was last observed if polling itself fails.
    """
    import time
    from azext_dataprotection.aaz.latest.dataprotection.backup_vault import Show as _BackupVaultShow

    terminal_states = {"succeeded", "failed", "canceled"}
    latest_vault = None
    for attempt in range(retries):
        try:
            latest_vault = _BackupVaultShow(cli_ctx=cmd.cli_ctx)(command_args={
                "vault_name": backup_vault_name,
                "resource_group": backup_resource_group_name,
                "subscription": cluster_subscription_id,
            })
            state = (latest_vault.get("properties", {}) or {}).get("provisioningState", "")
            if state.lower() in terminal_states:
                if state.lower() != "succeeded":
                    raise InvalidArgumentValueError(
                        f"Backup vault '{backup_vault_name}' reached terminal "
                        f"provisioning state '{state}' instead of 'Succeeded'."
                    )
                return latest_vault
        except InvalidArgumentValueError:
            raise
        except Exception:  # pylint: disable=broad-exception-caught
            # Transient lookup failure (e.g. RP propagation delay); keep retrying.
            pass
        if attempt < retries - 1:
            time.sleep(interval_seconds)
    logger.warning(
        "Backup vault '%s' did not report a terminal provisioning state "
        "after %d retries; proceeding with the last known state.",
        backup_vault_name, retries)
    return latest_vault


def _try_create_vault_with_storage_type(
        cmd, vault_create_cls, backup_vault_name,
        backup_resource_group_name, cluster_location, vault_tags,
        storage_type, cluster_subscription_id=None):
    """
    Attempt to create a backup vault with the given storage type.

    Returns:
        backup_vault dict on success, None on failure
    """
    backup_vault_args = {
        "vault_name": backup_vault_name,
        "resource_group": backup_resource_group_name,
        "location": cluster_location,
        "type": "SystemAssigned",
        "storage_setting": [{'type': storage_type, 'datastore-type': 'VaultStore'}],
        "soft_delete_state": "On",
        "retention_duration_in_days": 14.0,
        "immutability_state": "Unlocked",
        "cross_subscription_restore_state": "Enabled",
        "tags": vault_tags
    }

    if cluster_subscription_id:
        backup_vault_args["subscription"] = cluster_subscription_id

    # Enable CRR only for GRS vaults (requires paired region)
    if storage_type == 'GeoRedundant':
        backup_vault_args["cross_region_restore_state"] = "Enabled"

    try:
        backup_vault = vault_create_cls(cli_ctx=cmd.cli_ctx)(command_args=backup_vault_args).result()
        return backup_vault
    except Exception as e:  # pylint: disable=broad-exception-caught
        logger.warning("Vault creation with %s failed: %s", storage_type, str(e)[:120])
        return None


def _setup_backup_vault(
        cmd, backup_strategy, backup_vault_id, cluster_subscription_id,
        cluster_location, backup_resource_group_name, cluster_resource,
        backup_resource_group, resource_tags):
    """Create or use backup vault."""
    from azext_dataprotection.aaz.latest.dataprotection.backup_vault import Create as _BackupVaultCreate

    if backup_strategy == 'Custom' and backup_vault_id:
        # Use provided vault for Custom strategy
        vault_parts = parse_resource_id(backup_vault_id)
        backup_vault_name = vault_parts['name']
        vault_rg = vault_parts['resource_group']
        logger.warning("Using provided backup vault: %s", backup_vault_name)
        from azext_dataprotection.aaz.latest.dataprotection.backup_vault import Show as _BackupVaultShow
        backup_vault = _BackupVaultShow(cli_ctx=cmd.cli_ctx)(command_args={
            "vault_name": backup_vault_name,
            "resource_group": vault_rg,
            "subscription": cluster_subscription_id
        })
    else:
        # Search for existing backup vault with matching tag, scoped to the
        # explicit backup resource group so parallel/other runs' vaults are
        # never picked up (see _find_existing_backup_vault docstring).
        logger.warning(
            "Searching for existing AKS backup vault in region %s (resource group %s)...",
            cluster_location, backup_resource_group_name)
        backup_vault = _find_existing_backup_vault(
            cmd, cluster_subscription_id, cluster_location, backup_resource_group_name)

        if backup_vault:
            # Found existing vault - reuse it
            backup_vault_name = backup_vault['name']
            logger.warning("Found existing backup vault: %s", backup_vault_name)
        else:
            # Create new backup vault with AKS backup tag
            backup_vault_name = _generate_backup_vault_name(cluster_location)
            logger.warning("Creating backup vault: %s", backup_vault_name)

            # Build tags - include AKS backup tag plus any user-provided tags
            vault_tags = {AKS_BACKUP_TAG_KEY: cluster_location}
            if resource_tags:
                vault_tags.update(resource_tags)

            # Try storage types in order of preference: GRS → ZRS → LRS
            # Not all regions support all types, so we fall back gracefully.
            backup_vault = None
            storage_type = None

            for try_type in ['GeoRedundant', 'ZoneRedundant', 'LocallyRedundant']:
                logger.warning("Trying storage type: %s...", try_type)
                backup_vault = _try_create_vault_with_storage_type(
                    cmd, _BackupVaultCreate, backup_vault_name, backup_resource_group_name,
                    cluster_location, vault_tags, try_type, cluster_subscription_id)
                if backup_vault:
                    storage_type = try_type
                    logger.warning("Vault created with storage type: %s", storage_type)
                    break

            if not backup_vault:
                raise InvalidArgumentValueError(
                    f"Failed to create backup vault '{backup_vault_name}' in region '{cluster_location}' "
                    f"with any storage type (GeoRedundant, ZoneRedundant, LocallyRedundant).\n"
                    f"Please check region availability and try again."
                )

            # The vault create LRO can return before the vault's own
            # provisioningState (and downstream role-assignment/backup-instance
            # eligibility) is fully settled. Wait on the service-visible state
            # with bounded retries rather than assuming immediate readiness.
            logger.warning("Waiting for backup vault '%s' to become ready...", backup_vault_name)
            refreshed_vault = _wait_for_backup_vault_ready(
                cmd, backup_vault_name, backup_resource_group_name, cluster_subscription_id)
            if refreshed_vault:
                backup_vault = refreshed_vault

    logger.warning("Backup Vault: %s", backup_vault['id'])
    _check_and_assign_role(
        cmd,
        role="Reader",
        assignee_object_id=backup_vault["identity"]["principalId"],
        scope=cluster_resource.id,
        identity_name="backup vault identity (on cluster)")

    _check_and_assign_role(
        cmd,
        role="Reader",
        assignee_object_id=backup_vault["identity"]["principalId"],
        scope=backup_resource_group.id,
        identity_name="backup vault identity (on resource group)")

    _check_and_assign_role(
        cmd,
        role="Disk Snapshot Contributor",
        assignee_object_id=backup_vault["identity"]["principalId"],
        scope=backup_resource_group.id,
        identity_name="backup vault identity (snapshot contributor on resource group)")
    logger.warning("[OK] Backup vault ready")

    return backup_vault, backup_vault_name


def _setup_backup_policy(cmd, _backup_vault, backup_vault_name,
                         backup_resource_group_name, backup_strategy,
                         backup_vault_id, backup_policy_id,
                         cluster_subscription_id):
    """Create or use backup policy."""
    from azext_dataprotection.manual.aaz_operations.backup_policy import Create as _BackupPolicyCreate
    from azext_dataprotection.aaz.latest.dataprotection.backup_policy import List as _BackupPolicyList

    # Create or use backup policy
    if backup_strategy == 'Custom' and backup_policy_id:
        # Use provided policy for Custom strategy
        backup_policy_name = parse_resource_id(backup_policy_id)['name']
        logger.warning("Using provided backup policy: %s", backup_policy_name)
        backup_policy = {"id": backup_policy_id}
    else:
        # Get vault RG - for custom with provided vault, use vault's RG
        vault_rg_for_policy = backup_resource_group_name
        if backup_strategy == 'Custom' and backup_vault_id:
            vault_rg_for_policy = parse_resource_id(backup_vault_id)['resource_group']

        # Check if policy already exists in this vault
        backup_policy_name = _generate_backup_policy_name(backup_strategy)
        existing_policy = None
        try:
            policies = _BackupPolicyList(cli_ctx=cmd.cli_ctx)(command_args={
                "resource_group": vault_rg_for_policy,
                "vault_name": backup_vault_name,
                "subscription": cluster_subscription_id
            })
            for policy in policies:
                if policy.get('name') == backup_policy_name:
                    existing_policy = policy
                    break
        except Exception:  # pylint: disable=broad-exception-caught
            pass

        if existing_policy:
            logger.warning("Found existing backup policy: %s", backup_policy_name)
            backup_policy = existing_policy
        else:
            # Create policy based on strategy
            policy_config = _get_policy_config_for_strategy(backup_strategy)
            logger.warning("Creating backup policy: %s", backup_policy_name)

            backup_policy = _BackupPolicyCreate(cli_ctx=cmd.cli_ctx)(command_args={
                "backup_policy_name": backup_policy_name,
                "resource_group": vault_rg_for_policy,
                "vault_name": backup_vault_name,
                "policy": policy_config,
                "subscription": cluster_subscription_id
            })

    logger.warning(
        "Backup Policy: %s",
        backup_policy.get('id', backup_policy_id or 'N/A'))
    logger.warning("[OK] Backup policy ready")

    return backup_policy


def _setup_trusted_access(cmd, cluster_subscription_id,
                          cluster_resource_group_name, cluster_name,
                          backup_vault):
    """Setup trusted access role binding between backup vault and cluster."""
    from azext_dataprotection.vendored_sdks.azure_mgmt_containerservice import ContainerServiceClient
    from azext_dataprotection.vendored_sdks.azure_mgmt_containerservice.models import TrustedAccessRoleBinding

    cluster_client = get_mgmt_service_client(
        cmd.cli_ctx, ContainerServiceClient,
        subscription_id=cluster_subscription_id)
    vault_id = backup_vault["id"]
    vault_name = backup_vault["name"]

    logger.warning("Configuring trusted access between:")
    logger.warning("  - Backup Vault: %s", vault_name)
    logger.warning("  - AKS Cluster:  %s", cluster_name)

    # Check if trusted access binding already exists for this vault-cluster pair
    logger.warning("Checking for existing trusted access binding...")
    try:
        existing_bindings = cluster_client.trusted_access_role_bindings.list(
            resource_group_name=cluster_resource_group_name,
            resource_name=cluster_name
        )
        for binding in existing_bindings:
            if binding.source_resource_id.lower() == vault_id.lower():
                logger.warning("Found existing binding: %s", binding.name)
                logger.warning("[OK] Trusted access already configured")
                return
    except Exception:  # pylint: disable=broad-exception-caught
        # If we can't list, we'll try to create
        pass

    # Create new trusted access role binding with GUID-based name
    binding_name = _generate_trusted_access_role_binding_name()
    logger.warning("Creating trusted access role binding: %s", binding_name)
    logger.warning("  Role: Microsoft.DataProtection/backupVaults/backup-operator")

    _trusted_access_role_binding = TrustedAccessRoleBinding(
        source_resource_id=vault_id,
        roles=["Microsoft.DataProtection/backupVaults/backup-operator"])

    cluster_client.trusted_access_role_bindings.begin_create_or_update(
        resource_group_name=cluster_resource_group_name,
        resource_name=cluster_name,
        trusted_access_role_binding_name=binding_name,
        trusted_access_role_binding=_trusted_access_role_binding).result()
    logger.warning("[OK] Trusted access configured - vault can now access cluster for backup operations")


def _create_backup_instance(
        cmd, cluster_name, _cluster_resource_group_name, datasource_id,
        cluster_location, backup_vault_name, backup_resource_group_name,
        backup_strategy, backup_vault_id, backup_policy, backup_policy_id,
        backup_resource_group, cluster_subscription_id):
    """Create backup instance."""
    from azext_dataprotection.manual.aaz_operations.backup_instance import (
        ValidateAndCreate as _BackupInstanceValidateAndCreate)
    import uuid

    backup_instance_name = f"{cluster_name}-{str(uuid.uuid4())[:8]}"

    # Get vault RG for backup instance - use backup RG unless custom vault provided
    vault_rg_for_bi = backup_resource_group_name
    if backup_strategy == 'Custom' and backup_vault_id:
        vault_rg_for_bi = parse_resource_id(backup_vault_id)['resource_group']

    # Get policy ID
    policy_id_for_bi = backup_policy.get("id") if isinstance(backup_policy, dict) else backup_policy_id

    logger.warning("Creating backup instance: %s", backup_instance_name)
    backup_instance_payload = _get_backup_instance_payload(
        backup_instance_name=backup_instance_name,
        cluster_name=cluster_name,
        datasource_id=datasource_id,
        cluster_location=cluster_location,
        policy_id=policy_id_for_bi,
        backup_resource_group_id=backup_resource_group.id
    )

    backup_instance = _BackupInstanceValidateAndCreate(cli_ctx=cmd.cli_ctx)(command_args={
        "backup_instance_name": backup_instance_name,
        "resource_group": vault_rg_for_bi,
        "vault_name": backup_vault_name,
        "backup_instance": backup_instance_payload,
        "subscription": cluster_subscription_id
    }).result()

    # Check and report the protection state
    protection_state = backup_instance.get('properties', {}).get('currentProtectionState', 'Unknown')
    logger.warning("Protection State: %s", protection_state)

    if protection_state == "ProtectionConfigured":
        logger.warning("[OK] Backup instance created and protection configured")
    elif protection_state == "ConfiguringProtection":
        logger.warning("[OK] Backup instance created - protection configuration in progress")
    elif protection_state == "ProtectionError":
        error_details = backup_instance.get('properties', {}).get(
            'protectionErrorDetails', {})
        if isinstance(error_details, dict):
            error_msg = error_details.get('message', 'Unknown error')
        else:
            error_msg = str(error_details)
        logger.warning(
            "[WARNING] Backup instance created but "
            "protection has errors: %s", error_msg)
    else:
        logger.warning("[OK] Backup instance created")

    return backup_instance, policy_id_for_bi


def _parse_and_validate_config(datasource_id, backup_strategy, configuration_params):
    """Parse, validate configuration and extract settings.

    Returns:
        tuple: (config_dict, cluster_subscription_id, cluster_resource_group_name,
                cluster_name)
    """
    if configuration_params is None:
        configuration_params = {}
    if isinstance(configuration_params, str):
        configuration_params = json.loads(configuration_params)

    _validate_request(datasource_id, backup_strategy, configuration_params)

    cluster_id_parts = parse_resource_id(datasource_id)
    return (
        configuration_params,
        cluster_id_parts['subscription'],
        cluster_id_parts['resource_group'],
        cluster_id_parts['name'],
    )


def _show_plan_and_confirm(
        cluster_subscription_id, cluster_name, backup_strategy,
        cluster_location=None, infrastructure_plan=None, yes=False):
    """Show the resolved AKS infrastructure plan before any mutation."""
    logger.warning("Resolved AKS backup infrastructure plan:")
    logger.warning(
        "No Azure resources or role assignments have been changed yet.")
    if infrastructure_plan:
        resource_group_plan = infrastructure_plan["resource_group"]
        storage_account_plan = infrastructure_plan["storage_account"]
        logger.warning(
            "  Backup resource group: %s %s",
            resource_group_plan["action"].upper(),
            resource_group_plan["id"])
        logger.warning(
            "    Selection source: %s", resource_group_plan["source"])
        logger.warning(
            "  Storage account: %s %s",
            storage_account_plan["action"].upper(),
            storage_account_plan["id"])
        logger.warning(
            "    Selection source: %s", storage_account_plan["source"])
        logger.warning(
            "    Blob container: %s",
            storage_account_plan.get("container_name") or
            "managed by the existing backup extension")
        existing_extension = infrastructure_plan.get("existing_extension")
        if existing_extension:
            logger.warning(
                "  Backup extension: REUSE %s", existing_extension.name)
        else:
            logger.warning("  Backup extension: INSTALL")

    logger.warning("")
    logger.warning("This command will then:")
    logger.warning("  [1] Create or reuse the selected backup resource group")
    logger.warning("  [2] Create or reuse the selected storage account")
    logger.warning("  [3] Reuse or install the backup extension")
    logger.warning("  [4] Create or reuse a backup vault and policy")
    logger.warning("  [5] Configure trusted access and role assignments")
    logger.warning("  [6] Create a backup instance to start protection")
    logger.warning("")
    logger.warning("The following RBAC role assignments will be created:")
    logger.warning("  - Cluster MSI   -> Contributor on Backup Resource Group")
    logger.warning("  - Extension MSI -> Storage Blob Data Contributor on SA")
    logger.warning("  - Vault MSI     -> Reader on AKS Cluster")
    logger.warning("  - Vault MSI     -> Reader on Backup Resource Group")
    logger.warning("  - Vault MSI     -> Disk Snapshot Contributor on Backup RG")
    logger.warning("  - Vault MSI     -> Storage Blob Data Reader on SA")
    logger.warning("")
    logger.warning("  Subscription: %s", cluster_subscription_id)
    logger.warning("  Cluster:      %s", cluster_name)
    logger.warning("  Region:       %s", cluster_location or "unknown")
    logger.warning("  Strategy:     %s", backup_strategy)
    logger.warning("")
    logger.warning("NOTE: This command requires elevated privileges (Owner or")
    logger.warning("  User Access Administrator) on the subscription to create")
    logger.warning("  RBAC role assignments listed above.")
    logger.warning("")

    if yes:
        logger.warning("Proceeding because --yes was specified.")
        return True

    return prompt_y_n(
        "Proceed with the selected or planned resource group and storage "
        "account?",
        default='y')


def _setup_extension_and_storage(
        cmd, cluster_subscription_id, cluster_resource_group_name,
        cluster_name, storage_account_id, blob_container_name,
        backup_resource_group_name, cluster_location, resource_tags,
        yes=False, infrastructure_plan=None):
    """Apply the confirmed backup extension and storage-account plan."""
    logger.warning("[3/8] Applying confirmed backup storage plan...")

    if infrastructure_plan is None:
        existing_extension = _get_existing_backup_extension(
            cmd, cluster_subscription_id,
            cluster_resource_group_name, cluster_name)
        storage_account_plan = _plan_backup_storage_account(
            cmd,
            cluster_subscription_id,
            cluster_location,
            cluster_name,
            cluster_resource_group_name,
            backup_resource_group_name,
            storage_account_id,
            blob_container_name,
            existing_extension,
        )
    else:
        existing_extension = infrastructure_plan["existing_extension"]
        storage_account_plan = infrastructure_plan["storage_account"]

    if existing_extension:
        logger.warning(
            "Backup extension already installed: %s",
            existing_extension.name)
        if storage_account_plan.get("from_existing_extension"):
            backup_storage_account = storage_account_plan["resource"]
            logger.warning(
                "Using extension's confirmed storage account: %s",
                storage_account_plan["id"])
        else:
            logger.warning(
                "The extension storage account was not readable; applying "
                "the confirmed fallback storage plan.")
            backup_storage_account = _setup_storage_account(
                cmd, cluster_subscription_id, storage_account_id,
                blob_container_name, backup_resource_group_name,
                cluster_location, cluster_name,
                cluster_resource_group_name, resource_tags,
                storage_account_plan=storage_account_plan)[0]

        _check_and_assign_role(
            cmd,
            role="Storage Blob Data Contributor",
            assignee_object_id=existing_extension.aks_assigned_identity.principal_id,
            scope=backup_storage_account.id,
            identity_name="backup extension identity")
        logger.warning("[OK] Storage account ready")
        logger.warning("[4/8] Backup extension already installed...")
        logger.warning("[OK] Backup extension ready")
    else:
        logger.warning("No existing extension found, setting up storage...")
        sa_result = _setup_storage_account(
            cmd, cluster_subscription_id, storage_account_id,
            blob_container_name, backup_resource_group_name,
            cluster_location, cluster_name,
            cluster_resource_group_name, resource_tags,
            storage_account_plan=storage_account_plan)
        backup_storage_account = sa_result[0]

        logger.warning("[4/8] Installing backup extension...")
        _install_backup_extension(
            cmd, cluster_subscription_id,
            cluster_resource_group_name, cluster_name,
            sa_result[1], sa_result[2],
            storage_account_plan["resource_group_name"],
            backup_storage_account,
            yes=yes)

    return backup_storage_account


def dataprotection_enable_backup_helper(
        cmd, datasource_id: str, backup_strategy='Week',
        configuration_params=None, yes=False):
    """
    Enable backup for an AKS cluster.

    Args:
        cmd: CLI command context
        datasource_id: Full ARM resource ID of the AKS cluster
        backup_strategy: Backup strategy
        configuration_params: Dict with configuration settings
    """
    logger.warning("=" * 60)
    logger.warning("Enabling backup for AKS cluster")
    logger.warning("=" * 60)
    logger.warning("Datasource ID: %s", datasource_id)
    logger.warning("Backup Strategy: %s", backup_strategy)

    # Parse and validate configuration
    configuration_params, cluster_subscription_id, \
        cluster_resource_group_name, cluster_name = \
        _parse_and_validate_config(
            datasource_id, backup_strategy, configuration_params)

    # Extract configuration values (camelCase keys)
    resource_tags = configuration_params.get("tags")

    if resource_tags:
        logger.warning("Resource Tags: %s", json.dumps(resource_tags))

    from azure.mgmt.resource import ResourceManagementClient
    resource_client = get_mgmt_service_client(
        cmd.cli_ctx, ResourceManagementClient,
        subscription_id=cluster_subscription_id)

    # Pre-check: Verify no existing backup instance for this cluster
    logger.warning("[Pre-check] Checking for existing backup...")
    _check_existing_backup_instance(resource_client, datasource_id, cluster_name)

    # Step 1: Validate cluster
    logger.warning("[1/8] Validating cluster...")
    cluster_resource, cluster_location, cluster_identity_principal_id = \
        _validate_cluster(resource_client, datasource_id, cluster_name)

    infrastructure_plan = _plan_backup_infrastructure(
        cmd,
        resource_client,
        cluster_subscription_id,
        cluster_location,
        cluster_name,
        cluster_resource_group_name,
        configuration_params,
    )
    if not _show_plan_and_confirm(
            cluster_subscription_id,
            cluster_name,
            backup_strategy,
            cluster_location,
            infrastructure_plan,
            yes=yes):
        logger.warning("Operation cancelled by user.")
        return

    # Step 2: Setup resource group
    logger.warning("[2/8] Setting up backup resource group...")
    backup_resource_group, backup_resource_group_name = _setup_resource_group(
        cmd, resource_client, configuration_params.get("backupResourceGroupId"),
        cluster_location, cluster_name,
        cluster_identity_principal_id, resource_tags,
        resource_group_plan=infrastructure_plan["resource_group"])

    # Step 3 & 4: Setup storage and extension
    backup_storage_account = _setup_extension_and_storage(
        cmd, cluster_subscription_id, cluster_resource_group_name,
        cluster_name, configuration_params.get("storageAccountResourceId"),
        configuration_params.get("blobContainerName"),
        backup_resource_group_name, cluster_location, resource_tags,
        yes=yes, infrastructure_plan=infrastructure_plan)

    # Step 5: Setup backup vault
    logger.warning("[5/8] Setting up backup vault...")
    backup_vault, backup_vault_name = _setup_backup_vault(
        cmd, backup_strategy, configuration_params.get("backupVaultId"),
        cluster_subscription_id, cluster_location,
        backup_resource_group_name, cluster_resource,
        backup_resource_group, resource_tags)

    # Grant vault identity read access to the backup storage account
    _check_and_assign_role(
        cmd,
        role="Storage Blob Data Reader",
        assignee_object_id=backup_vault["identity"]["principalId"],
        scope=backup_storage_account.id,
        identity_name="backup vault identity (on storage account)")

    # Step 6: Setup backup policy
    logger.warning("[6/8] Setting up backup policy...")
    backup_policy = _setup_backup_policy(
        cmd, backup_vault, backup_vault_name,
        backup_resource_group_name, backup_strategy,
        configuration_params.get("backupVaultId"),
        configuration_params.get("backupPolicyId"),
        cluster_subscription_id)

    # Step 7: Setup trusted access
    logger.warning("[7/8] Setting up trusted access...")
    _setup_trusted_access(
        cmd, cluster_subscription_id, cluster_resource_group_name,
        cluster_name, backup_vault)

    # Wait for role assignment propagation before creating backup instance
    import time
    wait_seconds = 120
    logger.warning(
        "Waiting %d seconds for permission propagation "
        "across Azure AD...", wait_seconds)
    for remaining in range(wait_seconds, 0, -10):
        logger.warning("  %d seconds remaining...", remaining)
        time.sleep(min(10, remaining))
    logger.warning("Permission propagation wait complete.")

    # Step 8: Create backup instance
    logger.warning("[8/8] Configuring backup instance...")
    backup_instance, policy_id_for_bi = _create_backup_instance(
        cmd, cluster_name, cluster_resource_group_name,
        datasource_id, cluster_location, backup_vault_name,
        backup_resource_group_name, backup_strategy,
        configuration_params.get("backupVaultId"),
        backup_policy, configuration_params.get("backupPolicyId"),
        backup_resource_group, cluster_subscription_id)

    # Print summary
    logger.warning("=" * 60)
    logger.warning("Backup enabled successfully!")
    logger.warning("=" * 60)
    logger.warning("Backup Configuration:")
    logger.warning("  * Resource Group:   %s", backup_resource_group.id)
    logger.warning("  * Storage Account:  %s", backup_storage_account.id)
    logger.warning("  * Backup Vault:     %s", backup_vault['id'])
    logger.warning("  * Backup Policy:    %s", policy_id_for_bi)
    logger.warning("  * Backup Instance:  %s",
                   backup_instance.get('id', 'N/A'))
    logger.warning("=" * 60)


def _get_policy_config_for_strategy(backup_strategy):
    """Get backup policy configuration based on strategy.

    Strategies:
    - Week: 7 days operational tier only, daily incremental
    - Month: 30 days operational tier only, daily incremental
    - DisasterRecovery: 7 days operational tier + 90 days vault tier, daily incremental with FirstOfDay vault copy
    """
    if backup_strategy == 'Week':
        op_retention = "P7D"
        vault_retention = None
    elif backup_strategy == 'Month':
        op_retention = "P30D"
        vault_retention = None
    elif backup_strategy == 'DisasterRecovery':
        op_retention = "P7D"
        vault_retention = "P90D"
    else:
        raise InvalidArgumentValueError(
            f"Unknown backup strategy '{backup_strategy}'. Supported strategies: Week, Month, DisasterRecovery, Custom."
        )

    # Operational Store retention rule (all strategies)
    policy_rules = [
        {
            "isDefault": True,
            "lifecycles": [
                {
                    "deleteAfter": {
                        "duration": op_retention,
                        "objectType": "AbsoluteDeleteOption"
                    },
                    "sourceDataStore": {
                        "dataStoreType": "OperationalStore",
                        "objectType": "DataStoreInfoBase"
                    },
                    "targetDataStoreCopySettings": []
                }
            ],
            "name": "Default",
            "objectType": "AzureRetentionRule"
        }
    ]

    # Vault Store retention rule (only when vault_retention is set)
    if vault_retention:
        policy_rules.append({
            "isDefault": False,
            "lifecycles": [
                {
                    "deleteAfter": {
                        "duration": vault_retention,
                        "objectType": "AbsoluteDeleteOption"
                    },
                    "sourceDataStore": {
                        "dataStoreType": "VaultStore",
                        "objectType": "DataStoreInfoBase"
                    },
                    "targetDataStoreCopySettings": []
                }
            ],
            "name": "Vault",
            "objectType": "AzureRetentionRule"
        })

    # Tagging criteria — Default for all, Vault (FirstOfDay) when vault tier is enabled
    tagging_criteria = [
        {
            "isDefault": True,
            "tagInfo": {"id": "Default_", "tagName": "Default"},
            "taggingPriority": 99
        }
    ]
    if vault_retention:
        tagging_criteria.append({
            "isDefault": False,
            "tagInfo": {"id": "Vault_", "tagName": "Vault"},
            "taggingPriority": 50,
            "criteria": [
                {
                    "objectType": "ScheduleBasedBackupCriteria",
                    "absoluteCriteria": ["FirstOfDay"]
                }
            ]
        })

    # Backup rule — daily incremental
    policy_rules.append({
        "backupParameters": {
            "backupType": "Incremental",
            "objectType": "AzureBackupParams"
        },
        "dataStore": {
            "dataStoreType": "OperationalStore",
            "objectType": "DataStoreInfoBase"
        },
        "name": "BackupDaily",
        "objectType": "AzureBackupRule",
        "trigger": {
            "objectType": "ScheduleBasedTriggerContext",
            "schedule": {
                "repeatingTimeIntervals": ["R/2024-01-01T00:00:00+00:00/P1D"],
                "timeZone": "Coordinated Universal Time"
            },
            "taggingCriteria": tagging_criteria
        }
    })

    return {
        "objectType": "BackupPolicy",
        "datasourceTypes": ["Microsoft.ContainerService/managedClusters"],
        "policyRules": policy_rules
    }


def _get_backup_instance_payload(
        backup_instance_name, cluster_name, datasource_id,
        cluster_location, policy_id, backup_resource_group_id):
    """Get backup instance payload for AKS cluster."""
    return {
        "backup_instance_name": backup_instance_name,
        "properties": {
            "friendly_name": f"{cluster_name}\\fullbackup",
            "object_type": "BackupInstance",
            "data_source_info": {
                "datasource_type": "Microsoft.ContainerService/managedClusters",
                "object_type": "Datasource",
                "resource_id": datasource_id,
                "resource_location": cluster_location,
                "resource_name": cluster_name,
                "resource_type": "Microsoft.ContainerService/managedclusters",
                "resource_uri": datasource_id
            },
            "data_source_set_info": {
                "datasource_type": "Microsoft.ContainerService/managedClusters",
                "object_type": "DatasourceSet",
                "resource_id": datasource_id,
                "resource_location": cluster_location,
                "resource_name": cluster_name,
                "resource_type": "Microsoft.ContainerService/managedclusters",
                "resource_uri": datasource_id
            },
            "policy_info": {
                "policy_id": policy_id,
                "policy_parameters": {
                    "backup_datasource_parameters_list": [
                        {
                            "objectType": "KubernetesClusterBackupDatasourceParameters",
                            "include_cluster_scope_resources": True,
                            "snapshot_volumes": True
                        }
                    ],
                    "data_store_parameters_list": [
                        {
                            "object_type": "AzureOperationalStoreParameters",
                            "data_store_type": "OperationalStore",
                            "resource_group_id": backup_resource_group_id
                        }
                    ]
                }
            }
        }
    }


def _generate_arm_id(subscription_id, resource_group_name,
                     resource_type, resource_name):
    """Generate a full ARM resource ID."""
    return (
        f"/subscriptions/{subscription_id}"
        f"/resourceGroups/{resource_group_name}"
        f"/providers/{resource_type}/{resource_name}"
    )


def _generate_backup_resource_group_name(cluster_location):
    """
    Generate backup resource group name (one per region, shared across clusters).

    Naming constraints:
    - Length: 1-90 characters
    - Allowed characters: alphanumerics, underscores, parentheses, hyphens, periods
    - Cannot end with a period

    Format: AKSAzureBackup_<location> (one resource group per region)
    Example: AKSAzureBackup_eastasia
    """
    return f"AKSAzureBackup_{cluster_location}"


def _generate_backup_storage_account_name(cluster_location):
    """
    Generate backup storage account name (one per region, shared across clusters).

    Naming constraints:
    - Length: 3-24 characters
    - Allowed characters: lowercase letters and numbers only
    - Must be globally unique

    Format: aksbkp<location><guid_suffix> (one storage account per region)
    Example: aksbkpeastasia1a2b3c
    """
    import uuid
    # Remove any non-alphanumeric chars from location and make lowercase
    sanitized_location = ''.join(c for c in cluster_location.lower() if c.isalnum())
    # Generate a short GUID suffix for uniqueness
    guid_suffix = str(uuid.uuid4()).replace('-', '')[:6]
    # Truncate location to fit: 24 chars max - 6 (aksbkp) - 6 (guid) = 12 chars for location
    sanitized_location = sanitized_location[:12]
    return f"aksbkp{sanitized_location}{guid_suffix}"


def _generate_backup_storage_account_container_name(cluster_name, cluster_resource_group_name):
    """
    Generate backup blob container name (unique per cluster).

    Naming constraints:
    - Length: 3-63 characters
    - Allowed characters: lowercase letters, numbers, and hyphens
    - Must start with a letter or number
    - Cannot contain consecutive hyphens

    Format: <sanitized_cluster_name>-<sanitized_cluster_rg_name>
    Example: contoso-aks-hack-contoso-aks-rg
    """
    import re

    def sanitize(name):
        # Lowercase, replace invalid chars with hyphens
        sanitized = re.sub(r'[^a-z0-9-]', '-', name.lower())
        # Remove consecutive hyphens
        sanitized = re.sub(r'-+', '-', sanitized)
        # Remove leading/trailing hyphens
        return sanitized.strip('-')

    sanitized_cluster = sanitize(cluster_name)
    sanitized_rg = sanitize(cluster_resource_group_name)

    # Combine and truncate to 63 chars max
    container_name = f"{sanitized_cluster}-{sanitized_rg}"
    return container_name[:63].rstrip('-')


def _generate_backup_vault_name(cluster_location):
    """
    Generate backup vault name (one per region, shared across clusters).

    Naming constraints:
    - Length: 2-50 characters
    - Allowed characters: alphanumerics and hyphens
    - Must start with a letter
    - Cannot end with a hyphen

    Format: AKSAzureBackup-<location> (one vault per region)
    Example: AKSAzureBackup-eastasia
    """
    return f"AKSAzureBackup-{cluster_location}"


def _generate_backup_policy_name(backup_strategy):
    """
    Generate backup policy name (shared per strategy).

    Naming constraints:
    - Length: 3-150 characters
    - Allowed characters: alphanumerics and hyphens

    Format: AKSBackupPolicy-<strategy>
    """
    return f"AKSBackupPolicy-{backup_strategy}"


def _generate_trusted_access_role_binding_name():
    """
    Generate trusted access role binding name using GUID.

    Naming constraints:
    - Length: 1-24 characters
    - Allowed characters: alphanumerics, underscores, hyphens

    Format: tarb-<guid_first_16_chars>
    Example: tarb-a1b2c3d4e5f6g7h8
    """
    import uuid
    # Generate GUID and take first 16 chars (without hyphens)
    guid_suffix = str(uuid.uuid4()).replace('-', '')[:16]
    # "tarb-" (5 chars) + guid (16 chars) = 21 chars
    return f"tarb-{guid_suffix}"


def _wait_for_backup_extension_identity(
        cmd, extension_poller, extensions_client,
        cluster_resource_group_name, cluster_name, storage_account_id,
        retries=60, interval_seconds=10):
    """Grant extension storage access, then await the SDK poller."""
    import time

    role_assigned = False
    for attempt in range(retries):
        try:
            latest_extension = extensions_client.extensions.get(
                cluster_resource_group_name,
                "Microsoft.ContainerService",
                "managedClusters",
                cluster_name,
                "azure-aks-backup",
            )
        except Exception:  # pylint: disable=broad-exception-caught
            latest_extension = None

        identity = getattr(latest_extension, "aks_assigned_identity", None)
        principal_id = getattr(identity, "principal_id", None)
        if principal_id and not role_assigned:
            _check_and_assign_role(
                cmd,
                role="Storage Blob Data Contributor",
                assignee_object_id=principal_id,
                scope=storage_account_id,
                identity_name="backup extension identity")
            role_assigned = True

        if role_assigned:
            return extension_poller.result()

        if extension_poller.done():
            completed_extension = extension_poller.result()
            identity = getattr(
                completed_extension, "aks_assigned_identity", None)
            principal_id = getattr(identity, "principal_id", None)
            if not principal_id:
                raise InvalidArgumentValueError(
                    "Backup extension completed without exposing its managed "
                    "identity; unable to grant storage access safely."
                )
            _check_and_assign_role(
                cmd,
                role="Storage Blob Data Contributor",
                assignee_object_id=principal_id,
                scope=storage_account_id,
                identity_name="backup extension identity")
            return completed_extension

        if attempt < retries - 1:
            time.sleep(interval_seconds)

    raise InvalidArgumentValueError(
        "Backup extension did not expose a managed identity within "
        f"{retries} attempts."
    )


def _create_backup_extension(
        cmd, subscription_id, resource_group_name, cluster_name,
        storage_account_name, storage_account_container_name,
        storage_account_resource_group,
        storage_account_subscription_id, yes=False):
    """Create or reuse the data protection k8s extension."""
    from azext_dataprotection.vendored_sdks.azure_mgmt_kubernetesconfiguration import SourceControlConfigurationClient
    k8s_configuration_client = get_mgmt_service_client(
        cmd.cli_ctx, SourceControlConfigurationClient,
        subscription_id=subscription_id)

    extensions = k8s_configuration_client.extensions.list(
        cluster_rp="Microsoft.ContainerService",
        cluster_resource_name="managedClusters",
        resource_group_name=resource_group_name,
        cluster_name=cluster_name)

    for page in extensions.by_page():
        for extension in page:
            if extension.extension_type.lower() == 'microsoft.dataprotection.kubernetes':
                provisioning_state = extension.provisioning_state
                if provisioning_state == "Succeeded":
                    logger.warning(
                        "Data protection extension (%s) "
                        "is already installed and healthy.",
                        extension.name)
                    return extension
                if provisioning_state == "Failed":
                    raise InvalidArgumentValueError(
                        f"Data protection extension '{extension.name}' "
                        f"exists on cluster '{cluster_name}' "
                        f"but is in Failed state.\n"
                        f"Please take corrective action:\n"
                        f"  1. Check extension logs: az k8s-extension "
                        f"show --name {extension.name} "
                        f"--cluster-name {cluster_name} "
                        f"--resource-group {resource_group_name} "
                        f"--cluster-type managedClusters\n"
                        f"  2. Delete: az k8s-extension delete "
                        f"--name {extension.name} "
                        f"--cluster-name {cluster_name} "
                        f"--resource-group {resource_group_name} "
                        f"--cluster-type managedClusters --yes\n"
                        f"  3. Re-run this command.\n"
                        f"For troubleshooting: "
                        f"https://aka.ms/aksclusterbackup"
                    )
                raise InvalidArgumentValueError(
                    f"Data protection extension '{extension.name}' "
                    f"is in '{provisioning_state}' state.\n"
                    f"Please wait for the operation to complete "
                    f"and try again."
                )

    logger.warning("Installing data protection extension (azure-aks-backup)...")

    _ensure_k8s_extension(cmd, yes=yes)

    from azure.cli.core.extension.operations import add_extension_to_path
    from importlib import import_module
    add_extension_to_path(K8S_EXTENSION_NAME)
    k8s_ext_client_factory = import_module(
        "azext_k8s_extension._client_factory")
    k8s_extension_module = import_module("azext_k8s_extension.custom")

    # The k8s-extension client factory uses the CLI context subscription,
    # not a parameter. Set it to the cluster's subscription.
    cmd.cli_ctx.data['subscription_id'] = subscription_id
    extension_poller = k8s_extension_module.create_k8s_extension(
        cmd=cmd,
        client=k8s_ext_client_factory.cf_k8s_extension_operation(
            cmd.cli_ctx),
        resource_group_name=resource_group_name,
        cluster_name=cluster_name,
        name="azure-aks-backup",
        cluster_type="managedClusters",
        extension_type="microsoft.dataprotection.kubernetes",
        cluster_resource_provider="Microsoft.ContainerService",
        scope="cluster",
        auto_upgrade_minor_version=True,
        release_train="stable",
        configuration_settings=[{
            "blobContainer": storage_account_container_name,
            "storageAccount": storage_account_name,
            "storageAccountResourceGroup":
                storage_account_resource_group,
            "storageAccountSubscriptionId":
                storage_account_subscription_id
        }],
    )
    extension = _wait_for_backup_extension_identity(
        cmd,
        extension_poller,
        k8s_configuration_client,
        resource_group_name,
        cluster_name,
        _generate_arm_id(
            storage_account_subscription_id,
            storage_account_resource_group,
            "Microsoft.Storage/storageAccounts",
            storage_account_name,
        ),
    )

    # Verify extension is in healthy state after installation
    if extension.provisioning_state == "Succeeded":
        logger.warning("Extension installed and healthy "
                       "(Provisioning State: Succeeded)")
    else:
        logger.warning("Warning: Extension provisioning state is '%s'",
                       extension.provisioning_state)

    return extension
