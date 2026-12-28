# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

from azure.cli.core import AzCommandsLoader
from azure.cli.core.profiles import ResourceType

from azext_acrcssc._help import helps  # pylint: disable=unused-import


class AcrcsscCommandsLoader(AzCommandsLoader):

    def __init__(self, cli_ctx=None):
        from azure.cli.core.commands import CliCommandType
        from azext_acrcssc._client_factory import cf_acr
        acrcssc_custom = CliCommandType(
            operations_tmpl='azext_acrcssc.custom#{}',
            client_factory=cf_acr)
        # The core ACR credential helpers resolve SDK models from the command's resource type.
        super(AcrcsscCommandsLoader, self).__init__(cli_ctx=cli_ctx,
                                                    resource_type=ResourceType.MGMT_CONTAINERREGISTRY,
                                                    operation_group='registries',
                                                    custom_command_type=acrcssc_custom)

    def load_command_table(self, args):
        from azext_acrcssc.commands import load_command_table
        load_command_table(self, args)
        return self.command_table

    def load_arguments(self, command):
        from azext_acrcssc._params import load_arguments
        load_arguments(self, command)


COMMAND_LOADER_CLS = AcrcsscCommandsLoader
