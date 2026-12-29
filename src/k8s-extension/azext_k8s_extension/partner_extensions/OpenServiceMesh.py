# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

# pylint: disable=unused-argument
# pylint: disable=redefined-outer-name
# pylint: disable=no-member

import json
from knack.log import get_logger

from azure.cli.core.azclierror import InvalidArgumentValueError
from azure.cli.core.commands.client_factory import get_subscription_id

from packaging import version
import requests

from .DefaultExtension import DefaultExtension

from ..vendored_sdks.models import (
    Extension,
    ScopeCluster,
    Scope
)

from .._client_factory import cf_resources

logger = get_logger(__name__)


class OpenServiceMesh(DefaultExtension):

    def Create(self, cmd, client, resource_group_name, cluster_name, name, cluster_type, cluster_rp,
               extension_type, scope, auto_upgrade_minor_version, auto_upgrade_mode, release_train, version, target_namespace,
               release_namespace, configuration_settings, configuration_protected_settings,
               configuration_settings_file, configuration_protected_settings_file, plan_name, plan_publisher, plan_product):
        """ExtensionType 'microsoft.openservicemesh' specific validations & defaults for Create
           Must create and return a valid 'Extension' object.
        """
        # NOTE-1: Replace default scope creation with your customization, if required
        # Scope must always be cluster
        ext_scope = None
        if scope == 'namespace':
            raise InvalidArgumentValueError("Invalid scope '{}'.  This extension can be installed "
                                            "only at 'cluster' scope.".format(scope))

        scope_cluster = ScopeCluster(release_namespace=release_namespace)
        ext_scope = Scope(cluster=scope_cluster, namespace=None)

        # NOTE-2: Return a valid Extension object, Instance name and flag for Identity
        create_identity = True

        if cluster_type == "connectedClusters":
            _validate_tested_distro(cmd, resource_group_name, cluster_name, version, release_train)

        extension = Extension(
            extension_type=extension_type,
            auto_upgrade_minor_version=auto_upgrade_minor_version,
            auto_upgrade_mode=auto_upgrade_mode,
            release_train=release_train,
            version=version,
            scope=ext_scope,
            configuration_settings=configuration_settings,
            configuration_protected_settings=configuration_protected_settings,
        )
        return extension, name, create_identity


def _validate_tested_distro(cmd, cluster_resource_group_name, cluster_name, extension_version, extension_release_train):

    field_unavailable_error = '\"testedDistros\" field unavailable for version {0} of microsoft.openservicemesh, ' \
        'cannot determine if this Kubernetes distribution has been properly tested'.format(extension_version)

    logger.debug('Input version: %s', extension_version)

    subscription_id = get_subscription_id(cmd.cli_ctx)
    resources = cf_resources(cmd.cli_ctx, subscription_id)

    cluster_resource_id = '/subscriptions/{0}/resourceGroups/{1}/providers/Microsoft.Kubernetes' \
        '/connectedClusters/{2}'.format(subscription_id, cluster_resource_group_name, cluster_name)

    resource = resources.get_by_id(cluster_resource_id, '2021-10-01')
    cluster_location = resource.location
    cluster_distro = resource.properties['distribution'].lower()

    if extension_version is None and extension_release_train != "staging":
        if str(cluster_location) == "eastus2euap":
            ring = "canary"
        else:
            ring = "batch1"

        if extension_release_train is None:
            extension_release_train = "stable"

        req_url = 'https://mcr.microsoft.com/v2/oss/openservicemesh/{0}/{1}/osm-arc/tags/list'\
            .format(ring, extension_release_train)
        req = requests.get(url=req_url)
        req_json = json.loads(req.text)
        tags = req_json['tags']

        extension_version = tags[len(tags) - 1]

    ext_str = str(extension_version)

    # Don't parse version for test and CI tags
    if "pr" in ext_str or "release" in ext_str or "beta" in ext_str:
        return

    if version.parse(ext_str) <= version.parse("0.8.3"):
        logger.warning(field_unavailable_error)
        return

    if cluster_distro == "general":
        logger.warning('Unable to determine if distro has been tested for microsoft.openservicemesh, '
                       'kubernetes distro: \"general\"')
        return

    _check_version_valid(extension_version)

    if cluster_distro not in _get_tested_distros().split():
        logger.warning('Untested kubernetes distro for microsoft.openservicemesh, Kubernetes distro is %s',
                       cluster_distro)


def _check_version_valid(chart_version):

    old_url = 'https://mcr.microsoft.com/v2/oss/openservicemesh/osm-controller/tags/list'
    new_url = 'https://mcr.microsoft.com/v2/oss/v2/openservicemesh/osm-controller/tags/list'
    tag = 'v{}'.format(chart_version)

    if not _check_tag_exists(tag, old_url) and not _check_tag_exists(tag, new_url):
        raise InvalidArgumentValueError(
            "Invalid version '{}' for microsoft.openservicemesh".format(chart_version)
        )


def _check_tag_exists(tag, url):

    resp = requests.get(url=url)
    if resp.status_code == 404:
        logger.warning('Unable to fetch available tags from artifact registry %s',
                       url)
        return False

    resp_json = json.loads(resp.text)
    tags = resp_json['tags']
    return tag in tags


def _get_tested_distros():

    # This value has never changed since the time it was introduced and
    # it will never change considering OpenServiceMesh is getting
    # decommissioned in 2027.
    #
    # Historically this check queried values.yaml from the Azure/osm-azure
    # repository directly, but we want to make the repository private and
    # such a check cannot work with a private repository, so instead we directly
    # hardcoded this value as the simplest possible solution.
    return "aks gke eks openshift rancher_rke"
