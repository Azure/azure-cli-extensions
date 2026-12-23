# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Expose Enclave command handlers while keeping build and lifecycle logic out of CLI registration."""

from pathlib import Path
from typing import Optional

from azure.cli.core.commands import AzCliCommand
from knack.log import get_logger
from knack.util import CLIError


logger = get_logger(__name__)
DEPENDENCIES_DIR = Path(__file__).parent / 'dependencies'
DEFAULT_DEPENDENCY_BUNDLE = DEPENDENCIES_DIR / 'dependencies.tar.gz'


def setup_enclave(yes: bool = False) -> dict:
    """Prepare supported host dependencies without modifying the developer environment."""
    from ._setup import setup_host
    try:
        return setup_host(yes)
    except (OSError, ValueError) as error:
        raise CLIError('Unable to set up Enclave host: {}'.format(error)) from error


def create_enclave(cmd: AzCliCommand, output_file: str, application: str, workspace: Optional[str] = None,
                   dependency_bundle: Optional[str] = None, init_script: Optional[str] = None,
                   signing_key: Optional[str] = None,
                   keep_intermediates: bool = False, app_cmd_line: Optional[str] = None,
                   force: bool = False, yes: bool = False, release_policy_file: Optional[str] = None,
                   memory_mib: Optional[int] = None) -> dict:
    """Compose an IGVM from trusted dependencies and a caller-supplied application."""
    from ._image_builder import (DEFAULT_INIT_SCRIPT, IgvmBuildError, SnpBuildOptions, build_igvm,
                                 validate_build_configuration)
    from ._isolation import IsolationType, load_isolation
    from ._release_policy import resolve_policy_file
    try:
        configuration = load_isolation()
        enable_guest_debug = '--debug' in cmd.cli_ctx.data['safe_params']
        isolation_options: Optional[SnpBuildOptions] = None
        if signing_key is not None:
            if configuration.isolation_type != IsolationType.SNP:
                raise ValueError(
                    'SNP ID-block signing is not supported for isolation type: ' + configuration.isolation_type)
            isolation_options = SnpBuildOptions(signing_key=Path(signing_key).expanduser())
        isolation_options = validate_build_configuration(
            configuration, isolation_options=isolation_options, enable_guest_debug=enable_guest_debug)
        policy_file = resolve_policy_file(Path(output_file).expanduser(), release_policy_file, {
            'output image': output_file,
            'application': application,
            'init script': init_script if init_script is not None else DEFAULT_INIT_SCRIPT,
            'signing key': signing_key,
            'dependency bundle': dependency_bundle if dependency_bundle is not None else DEFAULT_DEPENDENCY_BUNDLE,
        }, force, yes)
    except (OSError, ValueError) as error:
        raise CLIError('Unable to create Enclave image: {}'.format(error)) from error
    bundle = Path(dependency_bundle).expanduser() if dependency_bundle is not None else DEFAULT_DEPENDENCY_BUNDLE
    if dependency_bundle is None and not bundle.is_file():
        raise CLIError(
            'The packaged dependency bundle is missing at {}. Reinstall the extension, '
            'or supply --dependency-bundle with a trusted archive '
            'or bundle directory.'.format(bundle))
    if enable_guest_debug:
        logger.warning('Debug mode is enabled; do not use debug mode in production.')
    try:
        result = build_igvm(
            dependency_bundle=bundle,
            application=Path(application).expanduser(),
            init_script=Path(init_script).expanduser() if init_script is not None else None,
            app_cmd_line=app_cmd_line,
            workspace=Path(workspace).expanduser() if workspace is not None else None,
            output=Path(output_file).expanduser(),
            keep_intermediates=keep_intermediates,
            force=force,
            yes=yes,
            enable_guest_debug=enable_guest_debug,
            isolation_options=isolation_options,
            logger=logger,
            configuration=configuration,
            memory_mib=memory_mib)
    except IgvmBuildError as error:
        detail = 'Unable to create Enclave image: {}'.format(error)
        if error.workspace is not None:
            detail += '\nBuild workspace available at: {}'.format(error.workspace)
        raise CLIError(detail) from error
    return {'igvm': str(result.igvm), 'measurements': result.measurements,
            'releasePolicy': _write_release_policy(policy_file, configuration.isolation_type, result,
                                                   enable_guest_debug, force)}


def _write_release_policy(policy_file: Path, isolation_type, result, debug: bool, force: bool) -> str:
    """Write the image's release policy template and return its absolute path."""
    from ._release_policy import release_policy, write_release_policy
    measurement = result.measurements.get(str(isolation_type))
    try:
        path = write_release_policy(policy_file, release_policy(isolation_type, measurement, debug), force)
    except (OSError, ValueError) as error:
        raise CLIError('Created {} ({} measurement {}), but unable to write the release policy: {}'.format(
            result.igvm, str(isolation_type).upper(), measurement, error)) from error
    message = ('Wrote release policy template to {}. Replace <MAA_URL> with your attestation provider URL '
               'before applying it.').format(path)
    if debug:
        message += ' This policy allows a debug enclave; never apply it to a production key.'
    logger.warning(message)
    return path


def _instance_result(state: dict) -> dict:
    """Keep process ownership records internal while exposing the supervisor PID."""
    excluded = {'directory', 'expected_logs', 'openvmm', 'openvmm_sha256', 'supervisor'}
    result = {key: value for key, value in state.items() if key not in excluded}
    if state.get('supervisor') is not None:
        result['supervisor_pid'] = state['supervisor']['pid']
    return result


def launch_enclave(igvm: str, name_prefix: str = 'enclave', openvmm: str = 'openvmm',
                   timeout: float = 120,
                   allow_untested_runtime: bool = False, force: bool = False, yes: bool = False) -> dict:
    """Delegate local RPC launch and translate filesystem/record errors for Azure CLI users."""
    from ._lifecycle import launch
    try:
        return _instance_result(launch(igvm, name_prefix, openvmm, timeout, allow_untested_runtime, force, yes))
    except (OSError, ValueError, KeyError) as error:
        raise CLIError('Unable to launch Enclave instance: {}'.format(error)) from error


def destroy_enclave(name: str, timeout: float = 30, discard_logs: bool = False) -> dict:
    """Delegate instance teardown and translate filesystem/record errors for Azure CLI users."""
    from ._lifecycle import destroy
    try:
        return destroy(name, timeout, discard_logs)
    except (OSError, ValueError, KeyError) as error:
        raise CLIError('Unable to destroy Enclave instance: {}'.format(error)) from error


def get_collateral(report_file: str, output_file: str = './maa-request.json',
                   runtime_data_file: Optional[str] = None, force: bool = False) -> dict:
    """Write the MAA request body for an SNP attestation report and return its path and certificate source."""
    from ._attestation_collateral import get_collateral as write_request_body
    try:
        return write_request_body(report_file, output_file, runtime_data_file, force)
    except (OSError, ValueError) as error:
        raise CLIError('Unable to get attestation collateral: {}'.format(error)) from error
