# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

class _RoutedHandler:  # pylint: disable=too-few-public-methods
    def __init__(self, cls, raw_handler):
        self.cls = cls
        self.raw_handler = raw_handler

    def __get__(self, instance, owner=None):
        if instance is None:
            return self.raw_handler
        bound = self.raw_handler.__get__(instance, owner)
        if self.cls is not type(instance) or not getattr(
            instance, "_routed_command", False
        ):
            return bound
        from functools import partial
        from ._rp import route_command

        return partial(route_command, instance, bound)


def load_command_table(self, _):  # pylint: disable=unused-argument
    import inspect

    from azure.cli.core.aaz import AAZCommand, AAZCommandGroup

    from . import custom
    from ._help import load_help

    def _is_custom_recipe(value, base):
        return (
            inspect.isclass(value)
            and issubclass(value, base)
            and value is not base
            and getattr(value, "AZ_NAME", None)
            and value.__module__ == custom.__name__
        )

    recipes = [
        value
        for value in vars(custom).values()
        if _is_custom_recipe(value, AAZCommand)
    ]
    if not recipes:
        raise RuntimeError(
            "azext_aigateway.custom registered no AAZ command recipes."
        )
    for recipe in recipes:
        transformer = custom.TABLE_TRANSFORMERS.get(recipe.AZ_NAME)
        options = {"table_transformer": transformer} if transformer else {}
        self.command_table[recipe.AZ_NAME] = recipe(loader=self, **options)

    # Some list/show commands need no behavioral overlay beyond their table
    # projection, so they remain generated recipes. Attach the same explicit
    # transformer metadata after generated and custom registration converge.
    for name, transformer in custom.TABLE_TRANSFORMERS.items():
        command = self.command_table.get(name)
        if command is not None:
            command.table_transformer = transformer

    # The generated private endpoint connection "create" command is a raw
    # PUT of the whole connection resource. The confirmed service contract
    # only supports setting privateLinkServiceConnectionState, so the safe
    # surface is `approve`/`reject` (registered above from custom.py, both
    # built on the same generated PUT operation); the raw generated command
    # is removed here rather than left reachable alongside them.
    self.command_table.pop(
        "aigateway network private-endpoint-connection create",
        None,
    )

    # Policies are inline properties.policies[] on the model, so there is
    # no generated Swagger operation and no generated __cmd_group.py for
    # `aigateway model policy`. custom.py registers that group directly
    # with @register_command_group, so it has to be added to the loader's
    # command_group_table here rather than through load_aaz_command_table.
    groups = [
        value
        for value in vars(custom).values()
        if _is_custom_recipe(value, AAZCommandGroup)
    ]
    for group in groups:
        self.command_group_table[group.AZ_NAME] = group(cli_ctx=self.cli_ctx)

    # Mirror the canonical `az aigateway` command tree under the `az aig`
    # shorthand alias. Each mirrored command and group uses a distinct
    # instance and `alias_cmd.name = "aig ..."` so Azure CLI's `--ids`
    # metadata registration and command index treat both trees independently.
    for group_name, group in list(self.command_group_table.items()):
        if group_name == "aigateway" or group_name.startswith("aigateway "):
            alias_group_name = "aig" + group_name[len("aigateway"):]
            self.command_group_table[alias_group_name] = type(group)(
                cli_ctx=self.cli_ctx
            )

    for cmd_name, command in list(self.command_table.items()):
        if cmd_name.startswith("aigateway "):
            alias_cmd_name = "aig " + cmd_name[len("aigateway "):]
            options = (
                {"table_transformer": command.table_transformer}
                if command.table_transformer
                else {}
            )
            alias_cmd = type(command)(loader=self, **options)
            alias_cmd.name = alias_cmd_name
            self.command_table[alias_cmd_name] = alias_cmd

    load_help(self)

    for command in self.command_table.values():
        cls = type(command)
        raw_handler = cls.__dict__.get("_handler", cls._handler)
        if not isinstance(raw_handler, _RoutedHandler):
            setattr(cls, "_handler", _RoutedHandler(cls, raw_handler))
        command._routed_command = True  # pylint: disable=protected-access
