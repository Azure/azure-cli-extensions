# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------
# pylint: disable=line-too-long, deprecated-method, global-statement
# from logging import Logger  # , log
import subprocess
import shlex
import os
import re
from json import loads
import importlib.util
import requests

from knack.log import get_logger
from knack.prompting import prompt_y_n, NoTTYException

from .encryption_types import Encryption
from .exceptions import (AzCommandError, WindowsOsNotAvailableError, RunScriptNotFoundForIdError, SkuDoesNotSupportHyperV, SkuNotAvailableError)

from azure.cli.core.azclierror import CLIError, InvalidArgumentValueError
from azure.cli.core.aaz import has_value
from azure.cli.core.commands import LongRunningOperation
from azure.cli.command_modules.vm.operations.vm import VMUpdate

# The run drivers download the script bundle from this same fork and branch. Keep the map
# URL derived from them so a run id cannot resolve from one branch and execute from another.
REPAIR_LIBRARY_FORK = 'Azure'
REPAIR_LIBRARY_BRANCH = 'main'
# external-url-exempt: Azure/repair-script-library is the upstream source this command fetches scripts from
REPAIR_MAP_URL = 'https://raw.githubusercontent.com/{fork}/repair-script-library/{branch}/map.json' \
                 .format(fork=REPAIR_LIBRARY_FORK, branch=REPAIR_LIBRARY_BRANCH)

logger = get_logger(__name__)


def _get_cloud_init_script():
    REPAIR_DIR_NAME = 'azext_vm_repair'
    SCRIPTS_DIR_NAME = 'scripts'
    CLOUD_INIT = 'linux-build_setup-cloud-init.txt'
    # Build absoulte path of driver script
    mod_spec = importlib.util.find_spec(REPAIR_DIR_NAME)
    rootpath = os.path.dirname(mod_spec.origin)
    return os.path.join(rootpath, SCRIPTS_DIR_NAME, CLOUD_INIT)


def _set_repair_map_url(url):
    raw_url = str(url)
    if "github.com" in raw_url:
        # external-url-exempt: --preview names a user fork, which cannot be mirrored internally
        raw_url = raw_url.replace("https://github.com/", "https://raw.githubusercontent.com/", 1)
        # Both forms reach here because the preview URL validator accepts either.
        raw_url = re.sub(r'/(?:blob|tree)/', '/', raw_url, count=1)
        global REPAIR_MAP_URL
        REPAIR_MAP_URL = raw_url
        print(REPAIR_MAP_URL)


def _uses_managed_disk(vm):
    if vm.get('storageProfile', {}).get('osDisk', {}).get('managedDisk') is None:
        return False
    return True


def _attach_unmanaged_disk_by_aaz(cmd, resource_group_name, vm_name, disk_name, disk_uri):
    def attach_disk(instance, **_):
        storage_profile = instance.properties.storage_profile
        storage_profile.image_reference = None
        if not has_value(storage_profile.data_disks):
            storage_profile.data_disks = []
        disks = storage_profile.data_disks
        used_luns = {disk.lun.to_serialized_data() for disk in disks}
        lun = next(value for value in range(len(used_luns) + 1) if value not in used_luns)
        disks.append({
            'name': disk_name,
            'lun': lun,
            'createOption': 'Attach',
            'vhd': {'uri': disk_uri},
        })

    return LongRunningOperation(cmd.cli_ctx)(VMUpdate(cli_ctx=cmd.cli_ctx, callbacks={
        'post_instance_update': attach_disk,
    })(command_args={'resource_group': resource_group_name, 'vm_name': vm_name}))


def _detach_unmanaged_disk_by_aaz(cmd, resource_group_name, vm_name, disk_name):
    def detach_disk(instance, **_):
        storage_profile = instance.properties.storage_profile
        storage_profile.image_reference = None
        disks = storage_profile.data_disks
        matches = [index for index, disk in enumerate(disks) if has_value(disk.name)
                   and disk.name.to_serialized_data().lower() == disk_name.lower()] if has_value(disks) else []
        if not matches:
            raise InvalidArgumentValueError('The repaired data disk was not found on the repair VM.')
        for index in reversed(matches):
            del disks[index]

    return LongRunningOperation(cmd.cli_ctx)(VMUpdate(cli_ctx=cmd.cli_ctx, callbacks={
        'post_instance_update': detach_disk,
    })(command_args={'resource_group': resource_group_name, 'vm_name': vm_name}))


def _is_gen2(vm):
    gen = vm.get('instanceView', {}).get('hyperVGeneration')
    if gen and gen.lower() == 'v2':
        return 2
    return 1


def _is_unsafe_command_value(value):
    return (
        any(char in value for char in ('"', '%', '!'))
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in value)
    )


def _validate_command_token(token, field_name=None, tag_style=False, uri=False, file_reference=False):
    """
    Validate an original value before it is placed into a legacy command.
    Omit the token from errors because it may carry a secret.
    """
    unsafe = ('"' in token or any(ord(char) < 32 or ord(char) == 127 for char in token)) if uri else \
        _is_unsafe_command_value(token)
    if not tag_style and not uri and not (file_reference and token.startswith('@')):
        unsafe = unsafe or any(char in token for char in "'&|<>^$`;")
    if unsafe:
        where = f' (from {field_name})' if field_name else ''
        raise InvalidArgumentValueError(
            f'A value being passed to a nested az command{where} contains an unsupported character. '
            'The value has been omitted because it may be sensitive. '
            'Remove or rename the offending value on the affected resource and retry.')


def _validate_tags_for_command(merged_tags):
    """
    Preserve the pre-PR tag restrictions.
    """
    for tag_key, tag_value in merged_tags.items():
        for tag_field in (str(tag_key), str(tag_value)):
            if _is_unsafe_command_value(tag_field):
                raise InvalidArgumentValueError(
                    'Tag keys and values must not contain double quotes, percent signs, '
                    'exclamation marks, or control characters.'
                )


def _validate_command_values(command_string, field_name=None):
    """
    Pre-flight-check command_string (tokenized the same way _call_az_command will) without
    running anything, on Windows only. Lets a caller validate a later, hard-to-reverse step
    (e.g. a reattach/revert command) before an earlier, one-way step runs.
    """
    if os.name != 'nt':
        return
    _validate_legacy_tokens(shlex.split(command_string)[1:], field_name=field_name)


def _validate_legacy_tokens(tokens, field_name=None):
    query = False
    run_command = tokens[:3] == ['vm', 'run-command', 'invoke']
    script_files = False
    for token in tokens:
        if token.startswith('-'):
            script_files = run_command and token == '--scripts'
        _validate_command_token(token, field_name=field_name, tag_style=query,
                                file_reference=script_files and token.startswith('@'))
        query = token == '--query'


def _quote_cmd_arg(value):
    # Double trailing backslashes for the receiving Windows argument parser.
    trailing = len(value) - len(value.rstrip('\\'))
    return '"' + value + '\\' * trailing + '"'


def _legacy_value(value, file_reference=False):
    value = str(value)
    if os.name == 'nt':
        _validate_command_token(value, file_reference=file_reference)
    return shlex.quote(value)


def _validate_legacy_values(*values):
    if os.name != 'nt':
        return

    for value in values:
        if value is not None:
            _validate_command_token(str(value))


def _call_az_command(command_string, run_async=False, secure_params=None):
    """
    Uses subprocess to run a command string. To hide sensitive parameters from logs, add the
    parameter in secure_params. If run_async is False then function returns the stdout.
    Raises AzCommandError if command fails.
    """

    # Check originals before shlex can consume quotes or control characters.
    if os.name == 'nt' and secure_params:
        for param in secure_params:
            if param:
                _validate_command_token(param)

    tokenized_command = shlex.split(command_string)

    # If command does not start with 'az' then raise exception
    if not tokenized_command or tokenized_command[0] != 'az':
        raise AzCommandError("The command string is not an 'az' command!")

    # Hide sensitive data such as passwords from logs
    if secure_params:
        for param in secure_params:
            if param:
                command_string = command_string.replace(param, '********')
    logger.debug("Calling: %s", command_string)

    windows_os_name = 'nt'
    process_options = {}
    if os.name == windows_os_name:
        _validate_legacy_tokens(tokenized_command[1:])
        arguments = ' '.join(_quote_cmd_arg(token) for token in tokenized_command[1:])
        interpreter = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'cmd.exe')
        command_to_run = subprocess.list2cmdline([interpreter]) + ' /d /v:off /s /c "az ' + arguments + '"'
        environment = dict(os.environ)
        environment.pop('PYTHONPATH', None)
        environment['PYTHONSAFEPATH'] = '1'
        process_options = {'cwd': os.path.dirname(os.path.abspath(__file__)), 'env': environment}
    else:
        command_to_run = tokenized_command

    process = subprocess.Popen(command_to_run, shell=False, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, universal_newlines=True, **process_options)

    # Wait for process to terminate and fetch stdout and stderror
    if not run_async:
        stdout, stderr = process.communicate()
        if process.returncode != 0:
            # A failing launcher (for example a broken CLI install) reports on stdout and
            # leaves stderr empty, which used to surface an error with no message at all.
            error_message = (stderr or '').strip() or (stdout or '').strip()
            if not error_message:
                error_message = 'The az command failed with exit code {code} and produced no output.' \
                    .format(code=process.returncode)
            if secure_params:
                for param in secure_params:
                    if param:
                        error_message = error_message.replace(param, '********')
            raise AzCommandError(error_message)

        logger.debug('Success.\n')

        return stdout
    return None


def _invoke_run_command(script_name, vm_name, rg_name, is_linux, parameters=None, additional_custom_scripts=None):
    """
    Use azure run command to run the scripts within the vm-repair/scripts file and return stdout, stderr.
    """

    REPAIR_DIR_NAME = 'azext_vm_repair'
    SCRIPTS_DIR_NAME = 'scripts'
    RUN_COMMAND_RUN_SHELL_ID = 'RunShellScript'
    RUN_COMMAND_RUN_PS_ID = 'RunPowerShellScript'

    # Build absoulte path of driver script
    mod_spec = importlib.util.find_spec(REPAIR_DIR_NAME)
    rootpath = os.path.dirname(mod_spec.origin)
    run_script = os.path.join(rootpath, SCRIPTS_DIR_NAME, script_name)

    if is_linux:
        command_id = RUN_COMMAND_RUN_SHELL_ID
    else:
        command_id = RUN_COMMAND_RUN_PS_ID

    # Process script list to scripts string
    additional_scripts_string = ''
    if additional_custom_scripts:
        for script in additional_custom_scripts:
            if os.name == 'nt':
                script_path = os.path.abspath(script)
            else:
                # Preserve symlink/.. traversal on POSIX.
                script_path = os.path.join(os.getcwd(), script)
            additional_scripts_string += ' ' + _legacy_value('@' + script_path, file_reference=True)

    run_command = 'az vm run-command invoke -g {rg} -n {vm} --command-id {command_id} ' \
                  '--scripts {run_script}{additional_scripts} -o json' \
                  .format(rg=_legacy_value(rg_name), vm=_legacy_value(vm_name), command_id=command_id,
                          run_script=_legacy_value('@' + run_script, file_reference=True),
                          additional_scripts=additional_scripts_string)
    if parameters:
        parameter_tokens = []
        for param in parameters:
            parts = shlex.split(param)
            if len(parts) != 1:
                raise InvalidArgumentValueError('Each run-command parameter must contain exactly one value.')
            parameter_tokens.append(_legacy_value(parts[0]))
        run_command += " --parameters {params}".format(params=' '.join(parameter_tokens))
    return_str = _call_az_command(run_command)

    # Extract stdout and stderr, if stderr exists then possible error
    run_command_return = loads(return_str)

    if is_linux:
        run_command_message = run_command_return['value'][0]['message'].split('[stdout]')[1].split('[stderr]')
        stdout = run_command_message[0].strip('\n')
        stderr = run_command_message[1].strip('\n')
    else:
        stdout = run_command_return['value'][0]['message']
        stderr = run_command_return['value'][1]['message']

    return stdout, stderr


MANA_PROBE_MARKER = 'VMREPAIR_MANA_PROBE'
LINUX_MANA_PROBE_SCRIPT = 'linux-mana-driver-probe.sh'
WINDOWS_MANA_PROBE_SCRIPT = 'win-mana-driver-probe.ps1'
MANA_PROBE_VALUES = {
    'hardware': {'mana', 'mellanox', 'none', 'unknown'},
    'driver': {'present', 'missing', 'unknown'}
}


def _parse_mana_probe_output(stdout):
    """
    Return {'hardware': ..., 'driver': ...} from the probe's single marker line, or None when the output
    does not contain exactly one well-formed marker line.
    """
    if not isinstance(stdout, str):
        return None
    marker_lines = [line.strip() for line in stdout.splitlines()
                    if line.strip().startswith(MANA_PROBE_MARKER + ' ')]
    if len(marker_lines) != 1:
        return None
    fields = marker_lines[0].split()[1:]
    result = {}
    for field in fields:
        name, separator, value = field.partition('=')
        if not separator or name not in MANA_PROBE_VALUES or name in result or value not in MANA_PROBE_VALUES[name]:
            return None
        result[name] = value
    if set(result) != set(MANA_PROBE_VALUES):
        return None
    return result


def _check_guest_mana_driver(vm_name, resource_group_name, is_linux):
    """
    Run the packaged read-only MANA probe in the guest and return
    {'hardware': mana|mellanox|none|unknown, 'driver': present|missing|unknown, 'source': run-command|skipped}.

    Never raises. 'unknown' means not determined and must not be read as absent: Run Command needs a ready
    VM agent and outbound guest connectivity to return results, so it is least reliable when guest
    networking is broken. Not currently called by any command.
    """
    script_name = LINUX_MANA_PROBE_SCRIPT if is_linux else WINDOWS_MANA_PROBE_SCRIPT
    try:
        stdout, _ = _invoke_run_command(script_name, vm_name, resource_group_name, is_linux)
    # OSError covers a missing or unlaunchable az; AttributeError a run-command response of an unexpected shape.
    except (AzCommandError, InvalidArgumentValueError, OSError, AttributeError,
            KeyError, IndexError, TypeError, ValueError) as exception:
        logger.debug('Guest MANA probe could not run: %s', type(exception).__name__)
        return {'hardware': 'unknown', 'driver': 'unknown', 'source': 'skipped'}

    parsed = _parse_mana_probe_output(stdout)
    if parsed is None:
        logger.debug('Guest MANA probe returned unrecognized output.')
        return {'hardware': 'unknown', 'driver': 'unknown', 'source': 'run-command'}
    parsed['source'] = 'run-command'
    return parsed


def _get_current_vmrepair_version():
    from azure.cli.core.extension.operations import list_extensions
    version = [ext['version'] for ext in list_extensions() if ext['name'] == 'vm-repair']
    if version:
        return version[0]
    return None


def check_extension_version(extension_name):
    from azure.cli.core.extension.operations import list_available_extensions, list_extensions

    available_extensions = list_available_extensions()
    installed_extensions = list_extensions()
    extension_to_check = [ext for ext in installed_extensions if ext['name'] == extension_name]
    if not extension_to_check:
        logger.debug('The extension with name %s does not exist within installed extensions.', extension_name)
        return

    extension_to_check = extension_to_check[0]

    # On some Azure CLI versions (e.g. 2.87) the installed extension metadata is missing because
    # newer setuptools no longer generates 'metadata.json', so the version resolves to None. Skip
    # the up-to-date check instead of crashing the command on a None comparison (fixed in CLI 2.88).
    installed_version = extension_to_check.get('version')
    if not installed_version:
        logger.debug('Could not determine the installed version of the %s extension; skipping version check.', extension_name)
        return

    for ext in available_extensions:
        if ext['name'] == extension_name and ext.get('version') and ext['version'] > installed_version:
            logger.warning('The %s extension is not up to date, please update with az extension update -n %s', extension_name, extension_name)
            return

    logger.debug('The extension with name %s does not exist within available extensions.', extension_name)


def _clean_up_resources(resource_group_name, confirm, skip_cleanup=False, raise_on_failure=False):

    if skip_cleanup:
        logger.warning("Skipping clean-up. The repair resources in the resource group '%s' were kept. "
                       "Delete them with 'az group delete --name %s --yes --no-wait' once you no longer need them, to avoid undesired costs.",
                       resource_group_name, resource_group_name)
        return

    try:
        if confirm:
            message = 'The clean-up will remove the resource group \'{rg}\' and all repair resources within:\n\n{r}' \
                      .format(rg=resource_group_name, r='\n'.join(_list_resource_ids_in_rg(resource_group_name)))
            logger.warning(message)
            if not prompt_y_n('Continue with clean-up and delete resources?'):
                logger.warning('Skipping clean-up')
                return

        delete_resource_group_command = 'az group delete --name {name} --yes --no-wait'.format(name=_legacy_value(resource_group_name))
        logger.info('Cleaning up resources by deleting repair resource group \'%s\'...', resource_group_name)
        _call_az_command(delete_resource_group_command)
    # NoTTYException exception only thrown from confirm block
    except NoTTYException:
        logger.warning('Cannot confirm clean-up resouce in non-interactive mode.')
        logger.warning('Skipping clean-up')
        return
    except AzCommandError as azCommandError:
        # Only way to distinguish errors
        resource_not_found_error_string = 'could not be found'
        if resource_not_found_error_string in str(azCommandError):
            logger.info('Resource group not found. Skipping clean up.')
            return
        if raise_on_failure:
            raise
        logger.error(azCommandError)
        logger.error("Clean up failed.")


def _check_existing_rg(rg_name):
    # Check for existing dup name
    try:
        exists_rg_command = 'az group exists -n {resource_group_name} -o json'.format(resource_group_name=_legacy_value(rg_name))
        logger.info('Checking for existing resource groups with identical name within subscription...')
        group_exists = loads(_call_az_command(exists_rg_command))
    except AzCommandError as azCommandError:
        logger.error(azCommandError)
        raise CLIError('Unexpected error occured while fetching existing resource groups.')

    logger.info('Pre-existing repair resource group with the same name is \'%s\'', group_exists)
    return group_exists


def _check_n_start_vm(vm_name, resource_group_name, confirm, vm_off_message, vm_instance_view):
    """
    Checks if the VM is running and prompts to auto-start it.
    Returns: True if VM is already running or succeeded in running it.
             False if user selected not to run the VM or running in non-interactive mode.
    Raises: AzCommandError if vm start command fails
            Exception if something went wrong while fetching VM power state
    """
    VM_RUNNING = 'PowerState/running'
    try:
        logger.info('Checking VM power state...\n')
        VM_TURNED_ON = False
        vm_statuses = vm_instance_view.get('instanceView', {}).get('statuses', [])
        for vm_status in vm_statuses:
            if vm_status.get('code') == VM_RUNNING:
                VM_TURNED_ON = True
        # VM already on
        if VM_TURNED_ON:
            logger.info('VM is running\n')
            return True

        logger.warning(vm_off_message)
        # VM Stopped or Deallocated. Ask to run it
        if confirm:
            if not prompt_y_n('Continue to auto-start VM?'):
                logger.warning('Skipping VM start')
                return False

        start_vm_command = 'az vm start --resource-group {rg} --name {n}'.format(rg=_legacy_value(resource_group_name), n=_legacy_value(vm_name))
        logger.info('Starting the VM. This might take a few minutes...\n')
        _call_az_command(start_vm_command)
        logger.info('VM started\n')
    # NoTTYException exception only thrown from confirm block
    except NoTTYException:
        logger.warning('Cannot confirm VM auto-start in non-interactive mode.')
        logger.warning('Skipping auto-start')
        return False
    except AzCommandError as azCommandError:
        logger.error("Failed to start VM.")
        raise azCommandError
    except Exception as exception:
        logger.error("Failed to check VM power status.")
        raise exception
    else:
        return True


def _fetch_compatible_sku(source_vm, hyperv, requested_sku=None):
    location = source_vm.get('location')
    source_vm_sku = source_vm.get('hardwareProfile', {}).get('vmSize')

    if requested_sku:
        # override the auto-selection with a provided sku
        logger.info('Repair VM size provided on commandline is %s, overriding selection', requested_sku)
        determined_sku = requested_sku
    else:
        # No requested sku provided, proceed with mirroring the source
        logger.info('Using source VM size %s for repair VM', source_vm_sku)
        determined_sku = source_vm_sku

    # We could check a variety of other things for compatibility, like disk types, etc., potential for future improvement
    # hyperv would have special requirements, so lets exit if the source VM SKU does not support it
    if hyperv and not _supports_nested_virtualization(determined_sku):
        if requested_sku:
            # user made a bad choice, exit
            raise SkuDoesNotSupportHyperV('Selected VM size \'{}\' does not support nested virtualization. Cannot create repair VM with nested virtualization enabled.'.format(determined_sku))
        # auto-determined VM sku, try to find another sku for nested
        logger.info('Source VM size \'%s\' does not support the needed nested virtualization. Searching for alternative sizes', determined_sku)
        list_sku_command = 'az vm list-skus -s _v3 -l {loc} --query ' \
            '"[?capabilities[?name==\'vCPUs\' && to_number(value)>= to_number(\'2\')] && ' \
            'capabilities[?name==\'vCPUs\' && to_number(value)<= to_number(\'16\')] && ' \
            'capabilities[?name==\'MemoryGB\' && to_number(value)>=to_number(\'8\')] && ' \
            'capabilities[?name==\'MemoryGB\' && to_number(value)<=to_number(\'32\')] && ' \
            'capabilities[?name==\'MaxDataDiskCount\' && to_number(value)>to_number(\'0\')] && ' \
            'capabilities[?name==\'PremiumIO\' && value==\'True\'] && ' \
            'capabilities[?name==\'CpuArchitectureType\' && value==\'x64\'] && ' \
            'capabilities[?name==\'HyperVGenerations\']].name" -o json ' \
            .format(loc=_legacy_value(location))
        logger.info('Fetching available VM sizes for repair VM candidate ...')
        sku_list = loads(_call_az_command(list_sku_command).strip('\n'))

        if sku_list:
            logger.info('VM size \'%s\' is available. Using it to create repair VM.\n', sku_list[0])
            return sku_list[0]
        raise SkuNotAvailableError('Failed to find compatible VM size for source VM\'s OS disk within given region and subscription that supports nested virtualization.')

    # could also check "permissions" and/or availability, but for now, check if the sku is available in the region
    check_sku_command = 'az vm list-skus -s {sku} -l {loc} --query [].name -o tsv'.format(sku=_legacy_value(determined_sku), loc=_legacy_value(location))
    logger.info('Checking if provided VM size is available...')
    sku_check = _call_az_command(check_sku_command).strip()

    if sku_check:
        logger.info('Selected VM size \'%s\' is available. Selecting it to create repair VM.\n', determined_sku)
        return determined_sku
    raise CLIError('Selected VM size: \'{}\' is NOT available in location: \'{}\'.'.format(determined_sku, location))


def _fetch_source_disk_controller_type(source_vm):
    """Return the source VM disk controller type, or None when it is unavailable."""
    controller = source_vm.get('storageProfile', {}).get('diskControllerType')
    if controller:
        return str(controller)
    vm_id = source_vm.get('id')
    if not vm_id:
        return None
    show_command = 'az vm show --ids {id} --query storageProfile.diskControllerType -o tsv'.format(id=_legacy_value(vm_id))
    return (_call_az_command(show_command) or '').strip() or None


def _fetch_sku_disk_controller_types(sku, location):
    """Return the disk controller types supported by a VM size."""
    query = "[0].capabilities[?name=='DiskControllerTypes'].value"
    command = 'az vm list-skus -s {sku} -l {loc} --query "{query}" -o tsv'.format(
        sku=_legacy_value(sku), loc=_legacy_value(location), query=query)
    raw = (_call_az_command(command) or '').strip()
    return [part.strip() for part in raw.split(',') if part.strip()]


NVME_ONLY_REPAIR_VM_WARNING = 'The repair VM size only supports NVMe. Repair scripts that select disks by the SCSI model string will not find the attached OS disk. Use --size to pick a size that supports SCSI, or verify the script handles NVMe.'


def _select_repair_disk_controller_type(source_controller, supported_types, requested=None):
    """Select a repair VM controller while preserving existing SCSI-based repair scripts."""
    if requested:
        return requested, 'info', 'Using requested repair VM disk controller type: {}'.format(requested)
    if not supported_types:
        return None, 'debug', 'Could not determine supported disk controller types; using the platform default.'
    if not source_controller or str(source_controller).lower() != 'nvme':
        return None, 'debug', 'Source VM is not NVMe; using the platform default for the repair VM size.'
    normalized_types = {controller.lower(): controller for controller in supported_types}
    if 'scsi' in normalized_types:
        return 'SCSI', 'info', 'Source VM uses the NVMe disk controller. Creating the repair VM with SCSI so repair scripts can enumerate the attached OS disk. Override with --disk-controller-type.'
    return None, 'warning', NVME_ONLY_REPAIR_VM_WARNING


def _fetch_disk_info(resource_group_name, disk_name):
    """ Returns sku, location, os_type, hyperVgeneration, and disk_id as a tuple """
    show_disk_command = 'az disk show -g {g} -n {name} --query [sku.name,location,osType,hyperVGeneration,id] -o json'.format(g=_legacy_value(resource_group_name), name=_legacy_value(disk_name))
    disk_info = loads(_call_az_command(show_disk_command))
    # Note that disk_info will always have 5 elements if the command succeeded, if it fails it will cause an exception
    sku, location, os_type, hyper_v_version, disk_id = disk_info[0], disk_info[1], disk_info[2], disk_info[3], disk_info[4]
    return (sku, location, os_type, hyper_v_version, disk_id)


def _get_repair_resource_tag(resource_group_name, source_vm_name):
    return 'repair_source={rg}/{vm_name}'.format(rg=resource_group_name, vm_name=source_vm_name)


def _list_resource_ids_in_rg(resource_group_name):
    get_resources_command = 'az resource list --resource-group {rg} --query [].id -o json' \
                            .format(rg=_legacy_value(resource_group_name))
    logger.debug('Fetching resources in resource group...')
    ids = loads(_call_az_command(get_resources_command))
    return ids


def _fetch_encryption_settings(source_vm):
    key_vault = None
    kekurl = None
    secreturl = None
    if source_vm.get('storageProfile', {}).get('osDisk', {}).get('encryptionSettings') is not None:
        return Encryption.DUAL, key_vault, kekurl, secreturl
    # Unmanaged disk only support dual
    if not _uses_managed_disk(source_vm):
        return Encryption.NONE, key_vault, kekurl, secreturl

    disk_id = source_vm.get('storageProfile', {}).get('osDisk', {}).get('managedDisk', {}).get('id')
    show_disk_command = 'az disk show --id {i} --query [encryptionSettingsCollection,encryptionSettingsCollection.enabled,encryptionSettingsCollection.encryptionSettings[].diskEncryptionKey.sourceVault.id,encryptionSettingsCollection.encryptionSettings[].keyEncryptionKey.keyUrl,encryptionSettingsCollection.encryptionSettings[].diskEncryptionKey.secretUrl] -o json' \
                        .format(i=_legacy_value(disk_id))
    encryption_type, enabled, key_vault, kekurl, secreturl = loads(_call_az_command(show_disk_command))
    if [encryption_type, key_vault, kekurl] == [None, None, None]:
        return Encryption.NONE, key_vault, kekurl, secreturl
    if not enabled:
        return Encryption.NONE, key_vault, kekurl, secreturl
    if kekurl == []:
        key_vault, secreturl = key_vault[0], secreturl[0]
        return Encryption.SINGLE_WITHOUT_KEK, key_vault, kekurl, secreturl
    key_vault, kekurl, secreturl = key_vault[0], kekurl[0], secreturl[0]
    return Encryption.SINGLE_WITH_KEK, key_vault, kekurl, secreturl


def _check_hyperV_gen(source_vm):
    disk_id = source_vm.get('storageProfile', {}).get('osDisk', {}).get('managedDisk', {}).get('id')
    show_disk_command = 'az disk show --id {i} --query [hyperVgeneration] -o json' \
                        .format(i=_legacy_value(disk_id))
    hyperVGen = loads(_call_az_command(show_disk_command))
    if hyperVGen == 'V2':
        raise SkuDoesNotSupportHyperV('Cannot support V2 HyperV generation. Please run command without --enabled-nested')


# this function seems redundant
# TODO: test if this can be merged with _check_hyperV_gen, the test mid-function seems to be a relic
def _check_linux_hyperV_gen(source_vm):
    disk_id = source_vm.get('storageProfile', {}).get('osDisk', {}).get('managedDisk', {}).get('id')
    show_disk_command = 'az disk show --id {i} --query [hyperVgeneration] -o json' \
                        .format(i=_legacy_value(disk_id))
    disk_hyperVGen = loads(_call_az_command(show_disk_command))

    if disk_hyperVGen != 'V2':
        logger.info('Checking if source VM is gen2')
        # if image is created from Marketplace gen2 image , the disk will not have the mark for gen2
        fetch_hypervgen_command = 'az vm get-instance-view --ids {id} --query "[instanceView.hyperVGeneration]" -o json'.format(id=_legacy_value(source_vm.get('id')))
        hyperVGen_list = loads(_call_az_command(fetch_hypervgen_command))
        vm_hyperVGen = hyperVGen_list[0]
        if vm_hyperVGen != 'V2':
            vm_hyperVGen = 'V1'

        return vm_hyperVGen

    return disk_hyperVGen


def _secret_tag_check(resource_group_name, copy_disk_name, secreturl):
    DEFAULT_LINUXPASSPHRASE_FILENAME = 'LinuxPassPhraseFileName'
    show_disk_command = 'az disk show -g {g} -n {n} --query encryptionSettingsCollection.encryptionSettings[].diskEncryptionKey.secretUrl -o json' \
                        .format(n=copy_disk_name, g=resource_group_name)
    secreturl_new = loads(_call_az_command(show_disk_command))[0]
    if secreturl == secreturl_new:
        logger.debug('Secret urls are same. Skipping the tag check...')
    else:
        logger.debug('Secret urls are not same. Changing the tag...')
        show_tag_command = 'az keyvault secret show --id {securl} --query [tags.DiskEncryptionKeyEncryptionAlgorithm,tags.DiskEncryptionKeyEncryptionKeyURL] -o json' \
                           .format(securl=secreturl_new)
        algorithm, keyurl = loads(_call_az_command(show_tag_command))
        set_tag_command = 'az keyvault secret set-attributes --tags DiskEncryptionKeyFileName={keyfile} DiskEncryptionKeyEncryptionAlgorithm={alg} DiskEncryptionKeyEncryptionKeyURL={kekurl} --id {securl}' \
                          .format(keyfile=DEFAULT_LINUXPASSPHRASE_FILENAME, alg=algorithm, kekurl=keyurl, securl=secreturl_new)
        _call_az_command(set_tag_command)


def _unlock_singlepass_encrypted_disk(repair_vm_name, repair_group_name, is_linux, encrypt_recovery_key):
    logger.info('Unlocking attached copied disk...')
    if is_linux:
        return _unlock_mount_linux_encrypted_disk(repair_vm_name, repair_group_name)
    return _unlock_mount_windows_encrypted_disk(repair_vm_name, repair_group_name, encrypt_recovery_key)


def _unlock_singlepass_encrypted_disk_fallback(source_vm, resource_group_name, repair_vm_name, repair_group_name, copy_disk_name, is_linux):
    """
    This method is not actually invoked.
    Fallback for unlocking disk when script fails. This will install the ADE extension to unlock the Data disk.
    """

    # Installs the extension on repair VM and mounts the disk after unlocking.
    encryption_type, key_vault, kekurl, secreturl = _fetch_encryption_settings(source_vm)
    if is_linux:
        volume_type = 'DATA'
    else:
        volume_type = 'ALL'

    try:
        if encryption_type is Encryption.SINGLE_WITH_KEK:
            install_ade_extension_command = 'az vm encryption enable --disk-encryption-keyvault {vault} --name {repair} --resource-group {g} --key-encryption-key {kek_url} --volume-type {volume}' \
                                            .format(g=repair_group_name, repair=repair_vm_name, vault=key_vault, kek_url=kekurl, volume=volume_type)
        elif encryption_type is Encryption.SINGLE_WITHOUT_KEK:
            install_ade_extension_command = 'az vm encryption enable --disk-encryption-keyvault {vault} --name {repair} --resource-group {g} --volume-type {volume}' \
                                            .format(g=repair_group_name, repair=repair_vm_name, vault=key_vault, volume=volume_type)
        else:
            # catch-all for unexpected encryption type, mainly a linter issue but bad logic by original author
            install_ade_extension_command = None
            raise CLIError('Unexpected encryption type for single pass encrypted disk.')

        # Add format-all flag for linux vms
        if is_linux:
            install_ade_extension_command += " --encrypt-format-all"
        logger.info('Unlocking attached copied disk...')
        _call_az_command(install_ade_extension_command)
        # Linux VM encryption extension has a bug and we need to manually unlock and mount its disk
        if is_linux:
            # Validating secret tag and setting original tag if it got changed
            _secret_tag_check(resource_group_name, copy_disk_name, secreturl)
            logger.debug("Manually unlocking and mounting disk for Linux VMs.")
            _unlock_mount_linux_encrypted_disk(repair_vm_name, repair_group_name)
    except AzCommandError as azCommandError:
        error_message = str(azCommandError)
        # Linux VM encryption extension bug where it fails and then continue to mount disk manually
        if is_linux and "Failed to encrypt data volumes with error" in error_message:
            logger.debug("Expected bug for linux VMs. Ignoring error.")
            # Validating secret tag and setting original tag if it got changed
            _secret_tag_check(resource_group_name, copy_disk_name, secreturl)
            _unlock_mount_linux_encrypted_disk(repair_vm_name, repair_group_name)
        else:
            raise


def _unlock_mount_linux_encrypted_disk(repair_vm_name, repair_group_name):
    # Unlocks the disk using the phasephrase and mounts it on the repair VM.
    LINUX_RUN_SCRIPT_NAME = 'linux-mount-encrypted-disk.sh'
    return _invoke_run_command(LINUX_RUN_SCRIPT_NAME, repair_vm_name, repair_group_name, True)


def _unlock_mount_windows_encrypted_disk(repair_vm_name, repair_group_name, encrypt_recovery_key):
    # Unlocks the disk using the phasephrase and mounts it on the repair VM.
    if encrypt_recovery_key:
        logger.info('Using bitlocker password to unlock...')
        WINDOWS_RUN_SCRIPT_NAME = 'win-mount-encrypted-disk-bitlockerV.ps1'
        BITLOCKER_RECOVERY_PARAMS = []
        BITLOCKER_RECOVERY_PARAMS.append('bitlockerkey="{}"'.format(encrypt_recovery_key))
        return _invoke_run_command(WINDOWS_RUN_SCRIPT_NAME, repair_vm_name, repair_group_name, False, parameters=BITLOCKER_RECOVERY_PARAMS)

    WINDOWS_RUN_SCRIPT_NAME = 'win-mount-encrypted-disk.ps1'
    return _invoke_run_command(WINDOWS_RUN_SCRIPT_NAME, repair_vm_name, repair_group_name, False)


def _fetch_compatible_windows_os_urn(source_vm, source_vm_instance_view):
    location = source_vm.get('location')
    _validate_legacy_values(location)
    publisher = "MicrosoftWindowsServer"
    offer = "WindowsServer"
    sku = "2022-datacenter-smalldisk"
    vmgen = _is_gen2(source_vm_instance_view)
    # added to cover VM families running on Gen2-only hardware, like _v6, these two windows functions need to be rewritten entirely, but this will work for now
    if vmgen == 2:
        sku = "2022-datacenter-smalldisk-g2"

    fetch_urn_command = 'az vm image list -s {sku_arg} -f {offer} -p {publisher} -l {loc} --verbose --all --query "[?sku==\'{sku}\'].urn | reverse(sort(@))" -o json'.format(
        loc=_legacy_value(location), publisher=_legacy_value(publisher),
        offer=_legacy_value(offer), sku_arg=_legacy_value(sku), sku=sku)
    logger.info('Fetching compatible Windows OS images from gallery...')
    urns = loads(_call_az_command(fetch_urn_command))

    # No OS images available for Windows2016
    if not urns:
        raise WindowsOsNotAvailableError()

    logger.debug('Fetched Urns:\n%s', urns)
    # temp fix to mitigate Windows disk signature collision error
    os_image_ref = source_vm.get('storageProfile', {}).get('imageReference', {})
    if os_image_ref and isinstance(os_image_ref.get('version'), str) and os_image_ref.get('version') in urns[0]:
        if len(urns) < 2:
            logger.debug('Avoiding Win2022-datacenter-smalldisk latest image due to expected disk collision. But no other image available.')
            raise WindowsOsNotAvailableError()
        logger.debug('Returning Urn 1 to avoid disk collision error: %s', urns[1])
        return urns[1]
    logger.debug('Returning Urn 0: %s', urns[0])
    return urns[0]


def _fetch_matching_windows_os_urn(source_vm):
    location = source_vm.get('location')
    _validate_legacy_values(location)

    # We will prefer to fetch image using source vm sku, that we match the CVM requirements.
    if source_vm.get('storageProfile', {}).get('imageReference') is not None:
        sku = source_vm['storageProfile']['imageReference'].get('sku')
        offer = source_vm['storageProfile']['imageReference'].get('offer')
        publisher = source_vm['storageProfile']['imageReference'].get('publisher')
        _validate_legacy_values(sku, offer, publisher)
        fetch_urn_command = 'az vm image list -s {sku_arg} -f {offer} -p {publisher} -l {loc} --verbose --all --query "[?sku==\'{sku}\'].urn | reverse(sort(@))" -o json'.format(
            loc=_legacy_value(location), sku_arg=_legacy_value(sku), sku=sku,
            offer=_legacy_value(offer), publisher=_legacy_value(publisher))
        logger.info('Fetching compatible Windows OS images from gallery V2...')
        urns = loads(_call_az_command(fetch_urn_command))

    if not urns or len(urns) == 0:
        # If source SKU not available then defaulting 2022 datacenter image.
        fetch_urn_command = 'az vm image list -s "2022-Datacenter" -f WindowsServer -p MicrosoftWindowsServer -l {loc} --verbose --all --query "[?sku==\'2022-datacenter\'].urn | reverse(sort(@))" -o json'.format(loc=_legacy_value(location))
        logger.info('Fetching compatible Windows OS images from gallery for 2022 Datacenter V2...')
        urns = loads(_call_az_command(fetch_urn_command))

    # No OS images available for Windows2016
    if not urns:
        raise WindowsOsNotAvailableError()
    logger.debug('Fetched Urns:\n%s', urns)
    logger.debug('Defaulting to first image available. Returning Urn 0: %s', urns[0])
    return urns[0]


def _select_distro_linux(distro):
    # list of images needs to be added to before the docs reflect, and the docs need to remove the keywords long before we remove the reference from the extension
    # https://learn.microsoft.com/cli/azure/vm/repair?view=azure-cli-latest#az-vm-repair-create-optional-parameters
    image_lookup = {
        'rhel7': 'RedHat:rhel-raw:7-raw:latest',
        'rhel8': 'RedHat:rhel-raw:8-raw:latest',
        'rhel9': 'RedHat:rhel-raw:9-raw:latest',
        'rhel10': 'RedHat:rhel-raw:10-raw:latest',
        'ubuntu20': 'Canonical:0001-com-ubuntu-server-focal:20_04-lts:latest',
        'ubuntu22': 'Canonical:0001-com-ubuntu-server-jammy:22_04-lts:latest',
        'ubuntu24': 'Canonical:ubuntu-24_04-lts:server-gen1:latest',
        'centos6': 'OpenLogic:CentOS:6.10:latest',
        'centos7': 'OpenLogic:CentOS:7_9:latest',
        'centos8': 'OpenLogic:CentOS:8_4:latest',
        'oracle8': 'Oracle:Oracle-Linux:ol810-lvm:latest',
        'oracle9': 'Oracle:Oracle-Linux:ol96-lvm:latest',
        'oracle10': 'Oracle:Oracle-Linux:ol10-lvm:latest',
        'sles12': 'SUSE:sles-12-sp5:gen1:latest',
        'sles15': 'SUSE:sles-15-sp6:gen1:latest',
    }
    if distro in image_lookup:
        os_image_urn = image_lookup[distro]
    else:
        if distro.count(":") == 3:
            logger.info('A custom URN was provided , will be used as distro for the recovery VM')
            os_image_urn = distro
        else:
            logger.info('No specific distro was provided , using the default Ubuntu distro')
            os_image_urn = "Canonical:ubuntu-24_04-lts:server-gen1:latest"
    return os_image_urn


def _select_distro_linux_Arm64(distro):
    # list of images needs to be added to before the docs reflect, and the docs need to remove the keywords long before we remove the reference from the extension
    # https://learn.microsoft.com/cli/azure/vm/repair?view=azure-cli-latest#az-vm-repair-create-optional-parameters
    image_lookup = {
        'rhel8': 'RedHat:rhel-arm64:8_8-arm64-gen2:latest',
        'rhel9': 'RedHat:rhel-arm64:9_3-arm64:latest',
        'rhel10': 'RedHat:rh-rhel:rh-rhel10-arm64:latest',
        'ubuntu20': 'Canonical:0001-com-ubuntu-server-focal:20_04-lts-arm64:latest',
        'ubuntu22': 'Canonical:0001-com-ubuntu-server-jammy:22_04-lts-arm64:latest',
        'ubuntu24': 'Canonical:ubuntu-24_04-lts:server-arm64:latest',
        'centos7': 'OpenLogic:CentOS:7_9-arm64:latest',
    }
    if distro in image_lookup:
        os_image_urn = image_lookup[distro]
    else:
        if distro.count(":") == 3:
            logger.info('A custom URN was provided , will be used as distro for the recovery VM')
            os_image_urn = distro
        else:
            logger.info('No specific distro was provided , using the default ARM64 Ubuntu distro')
            os_image_urn = "Canonical:ubuntu-24_04-lts:server-arm64:latest"
    return os_image_urn


def _select_distro_linux_gen2(distro):
    # list of images needs to be added to before the docs reflect, and the docs need to remove the keywords long before we remove the reference from the extension
    # https://learn.microsoft.com/cli/azure/vm/repair?view=azure-cli-latest#az-vm-repair-create-optional-parameters
    image_lookup = {
        'rhel7': 'RedHat:rhel-raw:7-raw-gen2:latest',
        'rhel8': 'RedHat:rhel-raw:8-raw-gen2:latest',
        'rhel9': 'RedHat:rhel-raw:9-raw-gen2:latest',
        'rhel10': 'RedHat:rhel-raw:10-raw-gen2:latest',
        'ubuntu20': 'Canonical:0001-com-ubuntu-server-focal:20_04-lts-gen2:latest',
        'ubuntu22': 'Canonical:0001-com-ubuntu-server-jammy:22_04-lts-gen2:latest',
        'ubuntu24': 'Canonical:ubuntu-24_04-lts:server:latest',
        'centos7': 'OpenLogic:CentOS:7_9-gen2:latest',
        'centos8': 'OpenLogic:CentOS:8_4-gen2:latest',
        'oracle7': 'Oracle:Oracle-Linux:ol79-gen2:latest',
        'oracle8': 'Oracle:Oracle-Linux:ol810-lvm-gen2:latest',
        'oracle9': 'Oracle:Oracle-Linux:ol96-lvm-gen2:latest',
        'oracle10': 'Oracle:Oracle-Linux:ol10-lvm-gen2:latest',
        'sles12': 'SUSE:sles-12-sp5:gen2:latest',
        'sles15': 'SUSE:sles-15-sp6:gen2:latest',
    }
    if distro in image_lookup:
        os_image_urn = image_lookup[distro]
    else:
        if distro.count(":") == 3:
            logger.info('A custom URN was provided , will be used as distro for the recovery VM')
            if distro.find('gen2'):
                os_image_urn = distro
            else:
                logger.info('The provided URN does not contain Gen2 in it and this VM is a gen2 , dropping to default image')
                os_image_urn = "Canonical:ubuntu-24_04-lts:server:latest"
        else:
            logger.info('No specific distro was provided , using the default Ubuntu distro')
            os_image_urn = "Canonical:ubuntu-24_04-lts:server:latest"
    return os_image_urn


def _resolve_api_version(rcf, resource_provider_namespace, parent_resource_path, resource_type):

    provider = rcf.providers.get(resource_provider_namespace)
    # If available, we will use parent resource's api-version

    resource_type_str = (parent_resource_path.split('/')[0] if parent_resource_path else resource_type)
    rt = [t for t in provider.resource_types if t.resource_type.lower() == resource_type_str.lower()]
    if not rt:
        raise CLIError('Resource type {} not found.'.format(resource_type_str))
    if len(rt) == 1 and rt[0].api_versions:
        npv = [v for v in rt[0].api_versions if 'preview' not in v.lower()]
        return npv[0] if npv else rt[0].api_versions[0]
    raise CLIError(
        'API version is required and could not be resolved for resource {}'
        .format(resource_type))


def _fetch_run_script_map():

    # Fetch map.json from GitHub
    response = requests.get(url=REPAIR_MAP_URL)
    # Raise exception when request fails
    response.raise_for_status()

    return response.json()


def _fetch_run_script_path(run_id):

    map_json = _fetch_run_script_map()
    repair_script_path = [script['path'] for script in map_json if script['id'] == run_id]
    if repair_script_path:
        return repair_script_path[0]

    raise RunScriptNotFoundForIdError('Run-script not found for id: {}. Please validate if the id is correct.'.format(run_id))


def _process_ps_parameters(parameters):
    """
    Returns a ps script formatted parameter string from a list of parameters.
    Example: [param1=1, param2=2] => -param1 1 -param2 2
    """
    param_string = ''
    for param in parameters:
        if '=' in param:
            n, v = param.split('=', 1)
            param_string += '-{name} {value} '.format(name=n, value=v)
        else:
            param_string += '{} '.format(param)

    return param_string.strip(' ')


def _process_bash_parameters(parameters):
    """
    Returns a bash script formatted parameter string from a list of parameters.
    Example: [param1=1, param2=2] => 1 2
    """
    param_string = ''

    for param in parameters:
        if param.startswith("++"):
            # Retain the entire string after the `++` prefix
            param = param[2:]
        elif '=' in param:
            # Split and keep only the value after `=`
            param = param.split('=', 1)[1]
        # Ensure safe output for bash scripts
        param_string += '{p} '.format(p=param)

    return param_string.strip(' ')


def _parse_run_script_raw_logs(log_string):
    """
    Splits one aggregate log string into a list of each log entry.
    """
    pattern = r'((?=\[(?:Log-Start|Log-End|Output|Info|Warning|Error|Debug) ' \
              r'[0-9][0-9]/[0-9][0-9]/[0-9][0-9][0-9][0-9] [0-9][0-9]:[0-9][0-9]:[0-9][0-9]\])|(?=\[STATUS\]))'
    log_list = _regex_split(pattern, log_string)
    # Remove empty strings in logs
    log_list = list(filter(None, log_list))
    # Format them in dictionary to parse out level
    logs_dict_list = []
    for log in log_list:
        log_dict = {}
        log_dict['message'] = log.strip('\n')
        # Set log level property
        if '[STATUS]::' in log_dict['message']:
            log_dict['level'] = 'STATUS'
        else:
            log_dict['level'] = log_dict['message'].split(' ', 1)[0][1:]
        logs_dict_list.append(log_dict)

    return logs_dict_list


_RUN_LOG_START_MARKER = re.compile(r'^\[Log-Start [^\]]*\]')
_RUN_LOG_STATUS_MARKER = re.compile(r'^\[STATUS\]::(?:SUCCESS|ERROR)')


def _script_failure_diagnostic(output, raw_logs):
    """Return the diagnostic text of a failed repair script run, or '' when there is none.

    The script's Error output is the diagnostic when it exists. A script can also fail without any
    structured Error entry, in which case the other log content is what is available to investigate.
    That includes plain output that follows a log-start or status marker, which the parser keeps in
    the same entry as the marker. The markers themselves carry no diagnostic information, and what
    follows a log-end marker is the path of the log file, not script output.
    """
    if output and output.strip():
        return output
    diagnostics = []
    for entry in _parse_run_script_raw_logs(raw_logs or ''):
        message = entry['message']
        if entry['level'] == 'Log-End':
            continue
        if entry['level'] == 'Log-Start':
            message = _RUN_LOG_START_MARKER.sub('', message, count=1)
        elif entry['level'] == 'STATUS':
            message = _RUN_LOG_STATUS_MARKER.sub('', message, count=1)
        message = message.strip()
        if message:
            diagnostics.append(message)
    return '\n'.join(diagnostics)


def _regex_split(pattern, string):
    """
    Custom split function for zero width split fix.
    """
    splits = list((m.start(), m.end()) for m in re.finditer(pattern, string))
    starts = [0] + [i[1] for i in splits]
    ends = [i[0] for i in splits] + [len(string)]
    return [string[start:end] for start, end in zip(starts, ends)]


def _check_script_succeeded(log_string):

    status_success = '[STATUS]::SUCCESS'
    # status_failure = '[STATUS]::ERROR'

    return status_success in log_string


def _get_function_param_dict(frame):
    import inspect
    args = inspect.getargvalues(frame)
    # Explicitly materialize a real dict (works for dict + FrameLocalsProxy)
    values = dict(args.locals)
    # old way that doesn't return a valid dict but a FrameLocalsProxy instead (python 3.13+), kept for reference
    # _, _, _, values = inspect.getargvalues(frame)
    if 'cmd' in values:
        del values['cmd']
    secure_params = ['repair_password', 'repair_username', 'encrypt_recovery_key']
    for param in secure_params:
        if param in values:
            values[param] = '********'
    return values


def _unlock_encrypted_vm_run(repair_vm_name, repair_group_name, is_linux, encrypt_recovery_key=""):
    stdout, stderr = _unlock_singlepass_encrypted_disk(repair_vm_name, repair_group_name, is_linux, encrypt_recovery_key)
    logger.debug('Unlock script STDOUT:\n%s', stdout)
    if stderr:
        logger.warning('Encryption unlock script error was generated:\n%s', stderr)
        raise CLIError('Unexpected error occured while unlocking encrypted disk.')


def _create_repair_vm(cmd, copy_disk_id, arguments, fix_uuid=False):
    from .vm_creation import create_repair_vm
    arguments = dict(arguments)
    if not fix_uuid:
        arguments['attach_data_disks'] = [copy_disk_id]

    logger.info('Validating VM template before continuing...')
    create_repair_vm(cmd, arguments, validate=True)
    logger.info('Creating repair VM...')
    create_repair_vm(cmd, arguments)


def _fetch_architecture(source_vm):
    """
    Returns the architecture of the source VM.
    """
    location = source_vm.get('location')
    vm_size = source_vm.get('hardwareProfile', {}).get('vmSize')
    architecture_type_cmd = 'az vm list-skus -l {loc} --size {vm_size} --query "[].capabilities[?name==\'CpuArchitectureType\'].value" -o json' \
                            .format(loc=_legacy_value(location), vm_size=_legacy_value(vm_size))

    logger.info('Fetching architecture type of the source VM...')
    architecture = loads(_call_az_command(architecture_type_cmd).strip('\n'))

    return architecture[0][0]


def _fetch_non_standard_security_type(source_vm):
    """
    Returns security type if security type is not standard and needs to be set.
    """
    if source_vm.get('securityProfile', {}).get('securityType') is None:
        return
    if source_vm['securityProfile']['securityType'].lower() == "standard":
        return
    return source_vm['securityProfile']['securityType']


def _fetch_vm_security_profile_parameters(source_vm):
    create_repair_vm_command = ''
    non_standard_security_type = _fetch_non_standard_security_type(source_vm)
    if non_standard_security_type is None:
        return create_repair_vm_command
    create_repair_vm_command += ' --security-type {securityType}'.format(securityType=non_standard_security_type)
    if source_vm.get('securityProfile', {}).get('uefiSettings') is not None:
        if source_vm['securityProfile']['uefiSettings'].get('secureBootEnabled') is not None:
            create_repair_vm_command += ' --enable-secure-boot {enableSecureBoot}'.format(enableSecureBoot=source_vm['securityProfile']['uefiSettings']['secureBootEnabled'])

        if source_vm['securityProfile']['uefiSettings'].get('vTpmEnabled') is not None:
            create_repair_vm_command += ' --enable-vtpm {enableVTpm}'.format(enableVTpm=source_vm['securityProfile']['uefiSettings']['vTpmEnabled'])
    return create_repair_vm_command


def _fetch_osdisk_security_profile_parameters(source_vm):
    create_repair_vm_command = ''
    managed_disk = source_vm.get('storageProfile', {}).get('osDisk', {}).get('managedDisk')
    if managed_disk is not None and managed_disk.get('securityProfile') is not None:
        create_repair_vm_command += ' --os-disk-security-encryption-type {val}'.format(val=managed_disk['securityProfile'].get('securityEncryptionType'))

        if managed_disk['securityProfile'].get('diskEncryptionSet') is not None:
            create_repair_vm_command += ' --os-disk-secure-vm-disk-encryption-set {val}'.format(val=managed_disk['securityProfile']['diskEncryptionSet'].get('id'))

    return create_repair_vm_command


def _make_public_ip_name(repair_vm_name, associate_public_ip):
    public_ip_name = '""'
    if associate_public_ip:
        public_ip_name = repair_vm_name + "PublicIP"
    return public_ip_name


def _supports_nested_virtualization(vm_size: str) -> bool:
    """
    Determine whether an Azure VM size supports nested virtualization, by simple text matching, not arm calls, for performance as api calls are slow!
    Accepts the exact string format used by 'az vm create --size',
    e.g., 'Standard_D4s_v3', 'Standard_D2ps_v5', 'Standard_E16ds_v4'.

    Rules implemented:
      - ARM64 SKUs (Dps_v5, Dplsv5, EAs_v5, etc.) NEVER support nested virtualization
      - x64 SKUs in D/E/F/M families with v3+ generations DO support nested virtualization
    """

    if not vm_size:
        return False

    size = vm_size.lower().replace("standard_", "")

    # Extract family (letters before the first digit)
    # Examples:
    #   "d4s_v3"     → "d"
    #   "d4ds_v4"    → "dds"
    #   "d2ps_v5"    → "dps"
    prefix = size.split("_v")[0]   # "d32pds"
    family = "".join([c for c in prefix if c.isalpha()])  # "dpds"

    # Extract generation marker (_v3, _v4, etc.)
    gen_match = re.search(r"_v(\d+)", size)
    generation = f"v{gen_match.group(1)}" if gen_match else ""

    # ARM64 families → nested virtualization unsupported
    arm64_families = {
        "dps", "dpls", "dpds",  # D-series ARM
        "eas", "das",           # E and D AS-series ARM
        "mps",                  # M-series ARM variants
    }

    if family in arm64_families:
        return False

    # Valid x64 VM families
    x64_families = {
        "d", "ds", "dd", "dds", "das", "dads", "dals", "dalds",
        "e", "es", "ed", "eds", "eas", "eads",
        "f", "fs", "fsv2", "fx",
        "m"
    }

    # Valid nested‑virtualization generations
    supported_gens = {"v3", "v4", "v5", "v6"}

    # Final evaluation
    if family in x64_families and generation in supported_gens:
        return True

    return False
