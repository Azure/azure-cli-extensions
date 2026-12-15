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
                   force: bool = False, yes: bool = False) -> dict:
    """Compose an IGVM from trusted dependencies and a caller-supplied application."""
    from ._image_builder import IgvmBuildError, SnpBuildOptions, build_igvm, validate_build_configuration
    from ._isolation import IsolationType, load_isolation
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
    except (OSError, ValueError) as error:
        raise CLIError('Unable to create Enclave image: {}'.format(error)) from error
    bundle = Path(dependency_bundle).expanduser() if dependency_bundle is not None else DEFAULT_DEPENDENCY_BUNDLE
    if dependency_bundle is None and not bundle.is_file():
        raise CLIError(
            'The packaged dependency bundle is missing at {}. Reinstall the extension, '
            'or supply --dependency-bundle with a trusted archive '
            'or bundle directory.'.format(bundle))
    if enable_guest_debug:
        logger.warning(
            'Debug mode is enabled. Secure Key Release (SKR) policies that require a non-debug enclave '
            'will deny key release. For testing, ensure your SKR policy explicitly allows debug-enabled '
            'enclaves; do not use debug mode in production.')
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
            configuration=configuration)
    except IgvmBuildError as error:
        detail = 'Unable to create Enclave image: {}'.format(error)
        if error.workspace is not None:
            detail += '\nBuild workspace available at: {}'.format(error.workspace)
        raise CLIError(detail) from error
    return {'igvm': str(result.igvm), 'measurements': result.measurements}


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
