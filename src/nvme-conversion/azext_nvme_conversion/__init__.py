# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Azure CLI extension for converting VM disk controllers between SCSI and NVMe."""

from azure.cli.core import AzCommandsLoader
from azext_nvme_conversion._help import helps  # noqa: F401 pylint: disable=unused-import


class NvmeConversionCommandsLoader(AzCommandsLoader):

    def __init__(self, cli_ctx=None):
        from azure.cli.core.commands import CliCommandType
        custom_command_type = CliCommandType(
            operations_tmpl='azext_nvme_conversion.custom#{}')
        super().__init__(cli_ctx=cli_ctx, custom_command_type=custom_command_type)

    def load_command_table(self, args):
        from azext_nvme_conversion.commands import load_command_table
        load_command_table(self, args)
        return self.command_table

    def load_arguments(self, command):
        from azext_nvme_conversion._params import load_arguments
        load_arguments(self, command)


COMMAND_LOADER_CLS = NvmeConversionCommandsLoader
