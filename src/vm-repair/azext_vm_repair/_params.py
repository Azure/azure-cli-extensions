# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

from knack.arguments import CLIArgumentType

from azure.cli.core.commands.parameters import get_resource_name_completion_list

# pylint: disable=line-too-long


def load_arguments(self, _):

    # REUSABLE ARGUMENT DEFINITIONS
    name_arg_type = CLIArgumentType(options_list=['--name', '-n'], metavar='NAME')
    existing_vm_name = CLIArgumentType(overrides=name_arg_type,
                                       configured_default='vm',
                                       help="The name of the Virtual Machine. You can configure the default using `az configure --defaults vm=<name>`",
                                       completer=get_resource_name_completion_list('Microsoft.Compute/virtualMachines'), id_part='name')

    with self.argument_context('vm repair') as c:
        c.argument('vm_name', existing_vm_name)

    with self.argument_context('vm repair create') as c:
        c.argument('vnet_name', help='Name of the virtual network containing the repair VM subnet. Use with --subnet when specifying a subnet name.')
        c.argument('subnet', help='Name or resource ID of the subnet for the repair VM. A resource ID can reference a subnet in another resource group.')
        c.argument('nsg', help='Name or resource ID of the network security group for the repair VM NIC. Use an existing NSG to retain its rules, or an empty string for no NIC NSG. If omitted, core VM creation defaults apply.')
        c.argument('repair_username', help='Admin username for repair VM.')
        c.argument('repair_password', help='Admin password for the repair VM.')
        c.argument('repair_vm_name', help='Name of repair VM.')
        c.argument('copy_disk_name', help='Name of OS disk copy.')
        c.argument('repair_group_name', help='Name for new or existing resource group that will contain repair VM.')
        c.argument('unlock_encrypted_vm', help='Option to auto-unlock encrypted VMs using current subscription auth.')
        c.argument('encrypt_recovery_key', help='Option to auto-unlock encrypted VMs using provided recovery password. The \'--unlock-encrypted-vm\' parameter must be used to use this parameter.')
        c.argument('enable_nested', help='enable nested hyperv.')
        c.argument('associate_public_ip', help='Option to create a repair vm with a public ip. If this parameter is not used, only a private ip will be made.')
        c.argument('distro', help='Option to create repair vm from a specific linux distro (rhel7|rhel8|sles12|sles15|ubuntu20|centos7|centos8|oracle7)')
        c.argument('disable_trusted_launch', help='Option to disable Trusted Launch security type on the repair vm by setting the security type to Standard.')
        c.argument('os_disk_type', help='Change the OS Disk storage type from the default of PremiumSSD_LRS to the given value.')
        c.argument('disk_controller_type', help='Disk controller type for the repair VM (SCSI or NVMe). By default the repair VM uses SCSI when the selected size supports it, so that offline repair scripts can enumerate the attached OS disk.')
        c.argument('tags', help='Quoted string with space-separated key-value pairs in "key=value" format. Will be appended to the tags required for repair resources.')
        c.argument('copy_tags', help='Copy tags from the source VM to the repair VM and its resources.  Can be combined with --tags.')
        c.argument('size', help='The size of the repair VM to create. If not specified, a size matching the source VM will be used.')
        c.argument('yes', help='Deprecated - Creates the repair VM without confirmation.  No current behavior change, this parameter will be removed in a future release.')

    with self.argument_context('vm repair restore') as c:
        c.argument('repair_vm_id', help='Repair VM resource id.')
        c.argument('disk_name', help='Name of fixed data disk. Defaults to the first data disk in the repair VM.')
        c.argument('yes', help='Deletes the repair resources without confirmation.')
        c.argument('no_cleanup', options_list=['--no-cleanup', '--no'], help='Keeps the repair resources without confirmation. Use for unattended runs that need the repair VM and disk copy preserved for inspection. Cannot be combined with --yes.')

    with self.argument_context('vm repair run') as c:
        c.argument('repair_vm_id', help='Repair VM resource id.')
        c.argument('run_id', help='Unique run id for run scripts.')
        c.argument('custom_script_file', help='Custom script file to run on VM. Script should be PowerShell for windows, Bash for Linux.')
        c.argument('parameters', nargs='+', help="Space-separated parameters in the format of '[name=]value'. Positional for bash scripts. To avoid splitting on =, use the prefix \'++\' to send the entire string.")
        c.argument('run_on_repair', help="Script will be run on the linked repair VM.")
        c.argument('preview', help="URL of forked repair script library map.json https://github.com/{user}/repair-script-library/blob/main/map.json. The branch name must be a single path segment: a branch containing '/' resolves to a different repository.")

    with self.argument_context('vm repair list-scripts') as c:
        c.argument('preview', help="URL of forked repair script library map.json https://github.com/{user}/repair-script-library/blob/main/map.json. The branch name must be a single path segment: a branch containing '/' resolves to a different repository.")

    with self.argument_context('vm repair reset-nic') as c:
        c.argument('subscriptionid', help='Subscription id to default subscription using `az account set -s NAME_OR_ID`.')
        c.argument('yes', help='Do not prompt for confirmation to start VM if it is not running.')

    with self.argument_context('vm repair repair-and-restore') as c:
        c.argument('repair_username', help='Admin username for repair VM.')
        c.argument('repair_password', help='Admin password for the repair VM.')
        c.argument('copy_disk_name', help='Name of OS disk copy.')
        c.argument('repair_vm_name', help='Name of repair VM.')
        c.argument('copy_disk_name', help='Name of OS disk copy.')
        c.argument('repair_group_name', help='Name for new or existing resource group that will contain repair VM.')
        c.argument('tags', help='Quoted string with space-separated key-value pairs in "key=value" format. Will be appended to the tags required for repair resources.')
        c.argument('copy_tags', help='Copy tags from the source VM to the repair VM and its resources. Can be combined with --tags.')
        c.argument('size', help='The size of the repair VM to create. If not specified, a size matching the source VM will be used.')
        c.argument('no_cleanup', options_list=['--no-cleanup', '--no'], help='Keeps the repair resources instead of deleting them, including when the repair script fails. Use to inspect a failed repair.')

    with self.argument_context('vm repair repair-button') as c:
        c.argument('button_command', help='Button_command for repair VM.')
        c.argument('repair_username', help='Admin username for repair VM.')
        c.argument('repair_password', help='Admin password for the repair VM.')
        c.argument('copy_disk_name', help='Name of OS disk copy.')
        c.argument('repair_vm_name', help='Name of repair VM.')
        c.argument('copy_disk_name', help='Name of OS disk copy.')
        c.argument('repair_group_name', help='Name for new or existing resource group that will contain repair VM.')
        c.argument('tags', help='Quoted string with space-separated key-value pairs in "key=value" format. Will be appended to the tags required for repair resources.')
        c.argument('copy_tags', help='Copy tags from the source VM to the repair VM and its resources. Can be combined with --tags.')
        c.argument('size', help='The size of the repair VM to create. If not specified, a size matching the source VM will be used.')
        c.argument('yes', help='Deprecated - Creates the repair VM without confirmation.  No current behavior change, this parameter will be removed in a future release.')
        c.argument('no_cleanup', options_list=['--no-cleanup', '--no'], help='Keeps the repair resources instead of deleting them, including when the repair script fails. Use to inspect a failed repair.')
