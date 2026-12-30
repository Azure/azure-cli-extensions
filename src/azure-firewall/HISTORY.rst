.. :changelog:

Release History
===============

2.5.0
++++++
* `az network firewall policy rule-collection-group collection add-filter-collection/rule add/rule update` : Add `--source-geo-locations` and `--destination-geo-locations` for network rules.
* `az network firewall policy rule-collection-group draft collection add-filter-collection/rule add/rule update` : Add `--source-geo-locations` and `--destination-geo-locations` for network rules.
* Bump API version to `2026-01-01` for `az network firewall policy rule-collection-group` and `az network firewall policy rule-collection-group draft` commands.

2.4.0
++++++
* `az network firewall policy kube-selector-group` : Add new command group (`create`/`show`/`list`/`update`/`delete`/`wait`) to manage Kubernetes selector groups of a firewall policy, with `--pod-selector` and `--namespace-selector` supporting `matchLabels` and `matchExpressions`.
* `az network firewall show/list` : Expose read-only property `afcConfiguration` (with read-only `serviceEndpoint`) for the Azure Firewall for Containers endpoint.
* `az network firewall create/update` : Add `--create-afc-control-plane`/`--create-afc` to create an AFC control plane for the Azure Firewall.
* Bump API version to `2025-09-01` for `az network firewall` create/update/show/list/delete/wait.

2.3.0
++++++
* `az network firewall policy show` : Expose read-only property `afcManaged` indicating whether the firewall policy is managed by Azure Firewall Configuration (AFC).
* Bump API version to `2025-09-01` for `az network firewall policy` create/update/show/list/delete/wait.

2.2.1
++++++
* `az network firewall create` : Fix `managementIpConfiguration.subnet.id` not being set for non-Basic tier firewalls when `--m-conf-name` is provided.

2.2.0
++++++
* `az network firewall policy create` : Updated parameter `--identity` to support multiple MSIs
* `az network firewall policy update` : Updated parameter `--identity` to support multiple MSIs

2.1.1
++++++
* Update AzureFirewall model to support extended location.

2.1.0
++++++
* `az network firewall policy intrusion-detection add`: Update IDPS profile handling to use the latest supported profile values (`Off`, `Emerging`, `Core`, `Extended`).
* `az network firewall policy draft intrusion-detection add`: Update IDPS profile handling to use the latest supported profile values (`Off`, `Emerging`, `Core`, `Extended`).

2.0.1
++++++
* Remove `__import__('pkg_resources').declare_namespace(__name__)` to fix the namespace package issue.

2.0.0
++++++
* `az network firewall packet-capture-operation`: Add packet capture operation support for the azure firewall

1.5.0
++++++
* `az network firewall create`: Add parameter `--enable-dnstap-logging`

1.4.0
++++++
* `az network firewall create`: Add parameters `--min-capacity` and `--max-capacity` to support autoscale configuration

1.3.0
++++++
* `az network firewall create`: Add parameter `--edge-zone` to support extended location

1.2.3
++++++
* `az network firewall policy draft create`: Consume Policy Properies while creating draft
* `az network firewall policy rule collection group draft create`: Consume RCG Properies while creating RCG draft

1.2.2
++++++
* `az network firewall create`: add support public-ip for vhub sku firewall

1.2.1
++++++
* Remove ADAL dependencies

1.2.0
++++++
* `network firewall policy rule-collection-group collection rule add/update"`: Add parameter `--http-headers-to-insert`
* new intrusion-detection parameter: IDPS Profile

1.1.0
++++++
* `az network firewall policy draft create/update/show`: support policy draft commands
* `az network firewall policy rule collection group draft create/update/show`: support rule collection group draft commands

1.0.1
++++++
* `az network firewall policy create/update`: Add parameter `--explicit-proxy`

1.0.0
++++++
* [Fix] `az network firewall threat-intel-allowlist create/update/delete`: Remove the argument `--ids` as sub command should not support it.
* Make extension from preview to stable.

0.14.8
++++++
* `az network firewall policy`: Fix unhashable `--identity`

0.14.7
++++++
* `az network firewall policy create/update`: Add parameters `--private-ranges` and `--learn-ranges`

0.14.6
++++++
* `az network firewall create/update`: Add parameter `--route-server-id`
* Add command `az network firewall learned-ip-prefix`

0.14.5
++++++
* Fix `az network firewall create`: Creation fails with AZFW_Hub SKU

0.14.4
++++++
* `az network firewall create/update`: Add parameter `--udp-log-optimization`

0.14.3
++++++
* `az network firewall create`: Support Basic SKU creation with management IP configuration

0.14.2
++++++
* `az network firewall create/update`: add parameter `--fat-flow-logging`

0.14.1
++++++
* `az network firewall policy`: add parameter `sql`

0.14.0
++++++
* `az network firewall policy intrusion-detection add`: add new parameter --private-ranges

0.13.0
++++++
* `az network firewall policy`: fix a bug that will raise an error due to updating premium only property on standard policy

0.12.0
++++++
* `az network firewall policy rule-collection-group collection add-filter-collection`: Add parameter `--destination-fqdns`
* `az network firewall policy rule-collection-group collection rule add`: Add parameters `--destination-fqdns` and `--translated-fqdn`
* `az network firewall policy rule-collection-group collection rule update`: Add parameters `--destination-fqdns` and `--translated-fqdn`

0.11.0
++++++
* Fix issue: `create_or_update` not found

0.10.0
++++++
* `az network firewall create`: Add new parameter `--tier`
* Migrate to Track2 SDK.

0.9.0
++++++
* `az network firewall policy rule-collection-group collection add-filter-collection`: Add parameter 'web-categories'
* `az network firewall policy rule-collection-group collection rule add`: Add parameter 'web-categories'

0.8.0
++++++
* `az network firewall policy create`: support `--sku` to create premium tier firewall policy
* `az network firewall policy create`: support `--key-vault-secret-id` to configure transport security
* `az network firewall policy rule-collection-group collection`: support `--target-urls` to configure target URLs and `--enable-terminate-tls` to enable TLS terminate for rules for premium tier firewall policy
* `az network firewall policy intrusion-detection`: new commad group to support to configure intrusion detection policy for premium tier firewall policy

0.6.2
++++++
* `az network firewall create`: improve documentation of application and network rules options
0.6.1
++++++
* `az network firewall create`: make Network.DNS.EnableProxy option value lowercase
0.6.0
++++++
* [Breaking Change] `az network firewall threat-intel-allowlist`: rename whitelist to allowlist

0.5.1
++++++
* `az network firewall create/update`: support new `--allow-active-ftp` argument.
* `az network firewall network-rule delete`: refine help message.

0.5.0
++++++
* `az network firewall create/update`: support multiple ip addresses for vhub firewall.
* `az network firewall policy rule-collection-group rule-collection`: support multiple DNAT rules and ip groups.

0.4.0
++++++
* `az network firewall create/update`: add --dns-servers, --enable-dns-proxy, --require-dns-proxy-for-network-rules to configure DNS proxy settings.
* `az network firewall policy create/update`: add --dns-servers, --enable-dns-proxy, --require-dns-proxy-for-network-rules to configure DNS proxy settings.
* `az network firewall policy create`: support threat white list arguments.
* `az network firewall create/update`: support --threat-intel-model argument.
0.3.1
++++++
* `az network firewall network-rule/nat-rule`: Bug fixes.

0.3.0
++++++
* `az network firewall ip-config`: Add management ip config args group.
* `az network firewall management-ip-config`: Delete create command since service doesn't support it.

0.2.0
++++++
* `az network firewall ip-config`: deprecate --private-ip-address
* `az network firewall create/update`: support --sku, --firewall-policy and --vhub.

0.1.9
++++++
* `az network firewall management-ip-config`: support creating/showing management ip configuration.

0.1.8
++++++
* `az network firewall create`: support private-ranges
* `az network firewall threat-intel-whitelist`:  support threat intelligence whitelist.

0.1.7
++++++
* `az network firewall network-rule/nat-rule/application-rule`: support ip-groups for firewall rules.

0.1.6
++++++
* `az network firewall ip-config`: bug fix to support multiple ip-config creation.

0.1.5
++++++
* `az network firewall application-rule`: bug fix.

0.1.4
++++++
* `az network firewall policy`: support firewall policy and its child resource.

0.1.3
++++++
* `az network firewall create/update`: added `--zones` argument to support Availability Zones.
