# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

# pylint: disable=too-many-lines
# pylint: disable=too-many-statements

from knack.log import get_logger
from azure.cli.core.aaz import AAZDictArg, AAZStrArg, has_value
from azure.cli.core.azclierror import InvalidArgumentValueError

from azext_workload_manager.aaz.latest.workload_manager.workload_space.capability import (
    Create as _CapabilityCreate,
    Update as _CapabilityUpdate,
)
from azext_workload_manager.aaz.latest.workload_manager.workload_space.runtime_binding import (
    Create as _RuntimeBindingCreate,
    Update as _RuntimeBindingUpdate,
)
from azext_workload_manager.aaz.latest.workload_manager.workload_space.runtime_link import (
    Create as _RuntimeLinkCreate,
    Update as _RuntimeLinkUpdate,
)


logger = get_logger(__name__)


# These mixins only implement AAZ argument and lifecycle hooks.
class _ProxyUpdateArgs:  # pylint: disable=too-few-public-methods
    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        schema = super()._build_arguments_schema(*args, **kwargs)
        schema.tags = AAZDictArg(options=["--tags"], help="Deprecated and ignored. Set tags on the workload space.")
        schema.tags.Element = AAZStrArg()
        return schema

    def pre_operations(self):
        if has_value(self.ctx.args.tags):
            logger.warning("--tags is deprecated and ignored for workload-space child resources.")
        super().pre_operations()


class _ProxyCreateArgs(_ProxyUpdateArgs):  # pylint: disable=too-few-public-methods
    @classmethod
    def _build_arguments_schema(cls, *args, **kwargs):
        schema = super()._build_arguments_schema(*args, **kwargs)
        schema.location = AAZStrArg(options=["-l", "--location"],
                                    help="Deprecated and ignored. Set location on the workload space.")
        return schema

    def pre_operations(self):
        if has_value(self.ctx.args.location):
            logger.warning("--location is deprecated and ignored for workload-space child resources.")
        super().pre_operations()


class CapabilityCreate(_ProxyCreateArgs, _CapabilityCreate):
    pass


class CapabilityUpdate(_ProxyUpdateArgs, _CapabilityUpdate):
    pass


class RuntimeBindingCreate(_ProxyCreateArgs, _RuntimeBindingCreate):

    def pre_operations(self):
        super().pre_operations()
        args = self.ctx.args
        if has_value(args.managed) and has_value(args.referenced):
            raise InvalidArgumentValueError(
                "Specify exactly one of --managed or --referenced."
            )

        execution_identity = args.identity_profile.execution_identity
        if has_value(execution_identity.referenced) and has_value(execution_identity.service_managed):
            raise InvalidArgumentValueError(
                "Specify exactly one execution identity variant: referenced or service-managed."
            )


class RuntimeBindingUpdate(_ProxyUpdateArgs, _RuntimeBindingUpdate):
    pass


class RuntimeLinkCreate(_ProxyCreateArgs, _RuntimeLinkCreate):
    pass


class RuntimeLinkUpdate(_ProxyUpdateArgs, _RuntimeLinkUpdate):
    pass
