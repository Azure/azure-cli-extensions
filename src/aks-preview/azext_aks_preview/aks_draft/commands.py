# pylint: disable=too-many-lines
# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import hashlib
import logging
import os
import platform
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests
from azext_aks_preview._consts import CONST_DRAFT_CLI_SHA256, CONST_DRAFT_CLI_VERSION
from azure.cli.core.azclierror import ClientRequestError, FileOperationError, ValidationError
from knack.prompting import prompt_y_n


# `az aks draft create` function
def aks_draft_cmd_create(destination: str,
                         app_name: str,
                         language: str,
                         create_config: str,
                         dockerfile_only: str,
                         deployment_only: str,
                         download_path: str,
                         yes: bool = False) -> None:
    file_path, arguments = _pre_run(download_path, yes=yes,
                                    destination=destination,
                                    app_name=app_name,
                                    language=language,
                                    create_config=create_config,
                                    dockerfile_only=dockerfile_only,
                                    deployment_only=deployment_only)
    run_successful = _run(file_path, 'create', arguments)
    if run_successful:
        _run_finish()
    else:
        raise ValueError('`az aks draft create` was NOT executed successfully')


# `az aks draft setup-gh` function
def aks_draft_cmd_setup_gh(app: str,
                           subscription_id: str,
                           resource_group: str,
                           provider: str,
                           gh_repo: str,
                           download_path: str,
                           yes: bool = False) -> None:
    file_path, arguments = _pre_run(download_path, yes=yes,
                                    app=app,
                                    subscription_id=subscription_id,
                                    resource_group=resource_group,
                                    provider=provider,
                                    gh_repo=gh_repo)
    run_successful = _run(file_path, 'setup-gh', arguments)
    if run_successful:
        _run_finish()
    else:
        raise ValueError('`az aks draft setup-gh` was NOT executed successfully')


# `az aks draft generate-workflow` function
def aks_draft_cmd_generate_workflow(cluster_name: str,
                                    registry_name: str,
                                    container_name: str,
                                    resource_group: str,
                                    destination: str,
                                    branch: str,
                                    download_path: str,
                                    yes: bool = False) -> None:
    file_path, arguments = _pre_run(download_path, yes=yes,
                                    cluster_name=cluster_name,
                                    registry_name=registry_name,
                                    container_name=container_name,
                                    resource_group=resource_group,
                                    destination=destination,
                                    branch=branch)
    run_successful = _run(file_path, 'generate-workflow', arguments)
    if run_successful:
        _run_finish()
    else:
        raise ValueError('`az aks draft generate-workflow` was NOT executed successfully')


# `az aks draft up` function
def aks_draft_cmd_up(app: str,
                     subscription_id: str,
                     resource_group: str,
                     provider: str,
                     gh_repo: str,
                     cluster_name: str,
                     registry_name: str,
                     container_name: str,
                     destination: str,
                     branch: str,
                     download_path: str,
                     yes: bool = False) -> None:
    file_path = _binary_pre_check(download_path, yes=yes)

    setup_gh_args = _build_args(app=app,
                                subscription_id=subscription_id,
                                resource_group=resource_group,
                                provider=provider,
                                gh_repo=gh_repo)

    run_successful = _run(file_path, 'setup-gh', setup_gh_args)
    if not run_successful:
        raise ValueError('`az aks draft setup-gh` was NOT executed successfully')

    generate_workflow_args = _build_args(cluster_name=cluster_name,
                                         registry_name=registry_name,
                                         container_name=container_name,
                                         resource_group=resource_group,
                                         destination=destination,
                                         branch=branch)
    run_successful = _run(file_path, 'generate-workflow', generate_workflow_args)
    if run_successful:
        _run_finish()
    else:
        raise ValueError('`az aks draft generate-workflow` was NOT executed successfully')


# `az aks draft update` function
def aks_draft_cmd_update(host: str, certificate: str, destination: str, download_path: str, yes: bool = False) -> None:
    file_path, arguments = _pre_run(download_path, yes=yes, host=host, certificate=certificate, destination=destination)
    run_successful = _run(file_path, 'update', arguments)
    if run_successful:
        _run_finish()
    else:
        raise ValueError('`az aks draft update` was NOT executed successfully')


# Returns binary file path and arguments
def _pre_run(download_path: str, yes: bool = False, **kwargs) -> Tuple[str, List[str]]:
    file_path = _binary_pre_check(download_path, yes=yes)
    arguments = _build_args(kwargs)
    return file_path, arguments


# Executes the Draft command
# Returns True if the process executed sucessfully, False otherwise
def _run(binary_path: str, command: str, arguments: List[str]) -> bool:
    if binary_path is None:
        raise ValueError('The given Binary path was null or empty')

    logging.info("Running `az aks draft %s`", command)
    cmd = [binary_path, command] + arguments
    with subprocess.Popen(cmd) as process:
        exit_code = process.wait()
    return exit_code == 0


# Function for clean up logic
def _run_finish():
    # Clean up logic can go here if needed
    logging.info('Finished running Draft command')


def _build_args(args_dict: Dict[str, str] = None, **kwargs) -> List[str]:
    if not args_dict:
        args_dict = kwargs
    args_list = []
    for key, val in args_dict.items():
        arg = key.replace('_', '-')
        if val:
            args_list.append(f'--{arg}={val}')
    return args_list


def _binary_pre_check(download_path: Optional[str], yes: bool = False) -> str:
    """Reuse only a verified managed installation. An explicit --path requests a new download."""
    filename = _get_filename()
    directory = Path(download_path).expanduser().absolute() if download_path else Path.home() / '.aksdraft'
    target = directory / filename
    expected = CONST_DRAFT_CLI_SHA256[filename]
    try:
        if not download_path:
            if not target.is_symlink() and target.is_file() and os.access(target, os.X_OK):
                digest = hashlib.sha256()
                with target.open('rb') as binary:
                    for chunk in iter(lambda: binary.read(1024 * 1024), b''):
                        digest.update(chunk)
                if digest.hexdigest() == expected:
                    return str(target)
            if not yes and not prompt_y_n(f'Download Draft {CONST_DRAFT_CLI_VERSION} to {target}?', default='n'):
                raise ValidationError('A verified Draft installation is required. No command was run.')
        _download_binary(target, expected)
    except OSError as ex:
        raise FileOperationError(f'Unable to access the Draft installation at {target}: {ex}') from ex
    return str(target)


def _get_filename() -> str:
    operating_system = platform.system().lower()
    architecture = platform.machine().lower()

    if architecture == 'x86_64':
        architecture = 'amd64'
    elif architecture == 'aarch64':
        architecture = 'arm64'
    file_suffix = ".exe" if operating_system == "windows" else ""
    filename = f'draft-{operating_system}-{architecture}{file_suffix}'
    if filename not in CONST_DRAFT_CLI_SHA256:
        raise ValidationError(f'Draft is not available for {operating_system} on {architecture}.')
    return filename


def _download_binary(target: Path, expected: str) -> None:
    url = f'https://github.com/Azure/draft/releases/download/{CONST_DRAFT_CLI_VERSION}/{target.name}'
    try:
        response = requests.get(url, headers={'Accept': 'application/octet-stream'}, timeout=60)
        response.raise_for_status()
    except requests.RequestException as ex:
        raise ClientRequestError('Unable to download Draft. Please retry later.') from ex
    if hashlib.sha256(response.content).hexdigest() != expected:
        raise ValidationError('The downloaded Draft binary did not match the expected SHA-256 digest.')

    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as staging:
        binary = Path(staging) / target.name
        binary.write_bytes(response.content)
        binary.chmod(0o755)
        binary.replace(target)
