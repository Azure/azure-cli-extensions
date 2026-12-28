# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------
"""A module to handle ORAS calls to the registry."""
# pylint: disable=line-too-long
# pylint: disable=logging-fstring-interpolation
import os
import dataclasses
import shutil
import json

from oras.client import OrasClient
from azure.cli.core.azclierror import AzCLIError, InvalidArgumentValueError
from azure.cli.command_modules.acr._docker_utils import get_login_credentials
from azure.cli.command_modules.acr.repository import acr_repository_delete
from azure.mgmt.core.tools import parse_resource_id
from jsonschema import validate
from jsonschema.exceptions import ValidationError
from knack.log import get_logger
from tempfile import NamedTemporaryFile
from ._constants import (
    CONTINUOUSPATCH_CONFIG_SCHEMA_V1,
    CONTINUOUSPATCH_OCI_ARTIFACT_CONFIG,
    CONTINUOUSPATCH_OCI_ARTIFACT_CONFIG_TAG_V1,
    CONTINUOUSPATCH_OCI_ARTIFACT_CONFIG_TAG_DRYRUN,
    CONTINUOUSPATCH_TASK_SCANREGISTRY_NAME,
    CSSC_WORKFLOW_POLICY_REPOSITORY,
    ERROR_MESSAGE_INVALID_JSON_PARSE,
    ERROR_MESSAGE_INVALID_JSON_SCHEMA,
    RESOURCE_GROUP
)
from ._utility import (
    convert_cron_to_schedule,
    get_task
)

logger = get_logger(__name__)


def create_oci_artifact_continuous_patch(cmd, registry, cssc_config_file, dryrun):
    logger.debug(f"Entering create_oci_artifact_continuouspatching with parameters: {registry.name} {cssc_config_file} {dryrun}")

    oras_client = None
    try:
        oras_client = _oras_client(cmd, registry)

        # the ORAS client can only work with files under the current directory
        with NamedTemporaryFile(
            prefix="cssc_config_tmp_",
            mode="w+b",
            dir=os.getcwd(),
            delete=False
        ) as temp_artifact, open(cssc_config_file, "rb") as user_artifact:
            shutil.copyfileobj(user_artifact, temp_artifact)
            temp_artifact.flush()  # Ensure all data is written to disk
            temp_artifact_name = temp_artifact.name

            if dryrun:
                oci_target_name = f"{CSSC_WORKFLOW_POLICY_REPOSITORY}/{CONTINUOUSPATCH_OCI_ARTIFACT_CONFIG}:{CONTINUOUSPATCH_OCI_ARTIFACT_CONFIG_TAG_DRYRUN}"
            else:
                oci_target_name = f"{CSSC_WORKFLOW_POLICY_REPOSITORY}/{CONTINUOUSPATCH_OCI_ARTIFACT_CONFIG}:{CONTINUOUSPATCH_OCI_ARTIFACT_CONFIG_TAG_V1}"

            logger.debug(f"Publish OCI artifact to: {oci_target_name}")
            oras_client.push(
                target=oci_target_name,
                files=[temp_artifact_name])
    except Exception as exception:
        raise AzCLIError(f"Failed to push OCI artifact to ACR: {exception}")
    finally:
        if oras_client:
            oras_client.logout(hostname=str.lower(registry.login_server))


def get_oci_artifact_continuous_patch(cmd, registry):
    logger.debug("Entering get_oci_artifact_continuous_patch with parameter: %s", registry.login_server)
    config = None
    file_name = None
    oras_client = None
    try:
        oras_client = _oras_client(cmd, registry)

        oci_target_name = f"{CSSC_WORKFLOW_POLICY_REPOSITORY}/{CONTINUOUSPATCH_OCI_ARTIFACT_CONFIG}:{CONTINUOUSPATCH_OCI_ARTIFACT_CONFIG_TAG_V1}"

        logger.debug(f"Pull OCI artifact from: {oci_target_name}")
        oci_artifacts = oras_client.pull(target=oci_target_name,
                                         overwrite=True)

        if not oci_artifacts:
            raise AzCLIError(f"Failed to pull OCI artifact from ACR: {oci_target_name}")

        trigger_task = get_task(cmd, registry, CONTINUOUSPATCH_TASK_SCANREGISTRY_NAME)
        file_name = oci_artifacts[0]
        logger.debug(f"OCI artifact file name: {file_name}, trigger task: {trigger_task}")
        config = ContinuousPatchConfig().from_file(file_name, trigger_task)
    except Exception as exception:
        raise AzCLIError(f"Failed to get OCI artifact from ACR: {exception}")
    finally:
        if oras_client:
            oras_client.logout(hostname=str.lower(registry.login_server))

    return config, file_name


def delete_oci_artifact_continuous_patch(cmd, registry):
    logger.debug(f"Entering delete_oci_artifact_continuous_patch with parameters {registry}")
    oci_target_name = f"{CSSC_WORKFLOW_POLICY_REPOSITORY}/{CONTINUOUSPATCH_OCI_ARTIFACT_CONFIG}"

    try:
        username, password = _get_acr_credentials(cmd, registry)
        # Delete repository, removing only image isn't deleting the repository always (Bug)
        acr_repository_delete(
            cmd=cmd,
            registry_name=registry.name,
            repository=oci_target_name,
            username=username,
            password=password,
            yes=True)
        logger.debug("Call to acr_repository_delete completed successfully")
    except Exception as exception:
        logger.debug(exception)
        logger.error(f"{oci_target_name}:{CONTINUOUSPATCH_OCI_ARTIFACT_CONFIG_TAG_V1} might not exist or attempt to delete failed.")
        raise


def _oras_client(cmd, registry):
    try:
        username, password = _get_acr_credentials(cmd, registry)
        client = OrasClient(hostname=str.lower(registry.login_server), auth_backend="token")
        client.login(username, password)
        logger.debug(f"Login to ACR {registry.name} completed successfully.")
    except Exception as exception:
        raise AzCLIError(f"Failed to login to Artifact Store ACR {registry.name}: {exception}")

    return client


def _get_acr_credentials(cmd, registry):
    logger.debug(f"Using CLI user credentials to log into {registry.name}")
    resource_group = parse_resource_id(registry.id)[RESOURCE_GROUP]

    try:
        _, username, password = get_login_credentials(
            cmd=cmd,
            registry_name=registry.name,
            resource_group_name=resource_group)
    except Exception as exception:
        error = str(exception)
        logger.debug(f"Error while retrieving ACR token: {error}")
        if "401" in error or "unauthorized" in error.lower():
            raise AzCLIError(
                " Failed to login to Artifact Store ACR.\n"
                " It looks like you do not have permissions. You need to have"
                " the AcrPush role over the"
                " registry in order to be able to upload to the new"
                " artifact store."
            ) from exception

        raise AzCLIError(f"Failed to retrieve ACR token: {error}") from exception

    if not password:
        raise AzCLIError("Failed to retrieve ACR token. The token is empty.")

    return username, password


class ContinuousPatchConfig:
    def __init__(self):
        self.version = ""
        self.repositories = []
        self.schedule = None

    def from_file(self, file_path, trigger_task=None):
        with open(file_path, "r") as file:
            return self.from_json(file.read(), trigger_task)

    def from_json(self, json_str, trigger_task=None):
        try:
            json_config = json.loads(json_str)
            validate(json_config, CONTINUOUSPATCH_CONFIG_SCHEMA_V1)
        except json.JSONDecodeError as e:
            raise AzCLIError(ERROR_MESSAGE_INVALID_JSON_PARSE) from e
        except ValidationError as e:
            logger.error(f"Error validating the continuous patch config file: {e}")
            raise AzCLIError(ERROR_MESSAGE_INVALID_JSON_SCHEMA) from e
        except Exception as e:
            logger.error(f"Error validating the continuous patch config file: {e}")
            if json_str:
                logger.debug(f"Config file content: {json_str}")
            raise InvalidArgumentValueError(ERROR_MESSAGE_INVALID_JSON_PARSE) from e

        self.version = json_config.get("version", "")
        repositories = json_config.get("repositories", [])
        for repo in repositories:
            enabled = repo.get("enabled", True)  # optional field, default to True
            repository = Repository(repo["repository"], repo["tags"], enabled)
            self.repositories.append(repository)

        if trigger_task:
            trigger = trigger_task.trigger
            if trigger and trigger.timer_triggers:
                self.schedule = convert_cron_to_schedule(trigger.timer_triggers[0].schedule, just_days=True)

        return self

    def get_enabled_images(self):
        enabled_images = []
        for repository in self.repositories:
            if repository.enabled:
                for tag in repository.tags:
                    image = f"{repository.repository}:{tag}"
                    enabled_images.append(image)
        return enabled_images


@dataclasses.dataclass
class Repository:
    repository: str
    tags: list[str]
    enabled: bool
