.. :changelog:

Release History
===============

1.2.0
++++++
* Target the ``2026-10-15-preview`` management API.
* Add the optional Preview argument ``--service-managed-failover-mode`` to
  ``mongocluster create`` and ``mongocluster update``, with known values ``Enabled``
  and ``Disabled`` and no CLI default.
* Expose ``properties.serviceManagedFailover.mode`` in cluster show/list and replica
  list responses when returned by the service.
* Keep the extension package, command groups, and commands Stable.

1.1.0
++++++
* Prepare the extension package for stable release.
* Target the ``2026-09-01`` stable API instead of ``2026-06-15-preview``,
  retaining existing capabilities, including planned replica promotion and GeoReplicas.
* Mark all command groups and commands as Stable.

1.1.0b2
+++++++
* Keep Microsoft Entra ID authentication and user assignment separate from point-in-time restore.
* Add customer-managed-key and user-assigned identity options to point-in-time restore.
* Add storage type and public network access options to point-in-time restore.
* Add optional resource tags to point-in-time restore.
* Document existing core networking and REST command paths for Private Link.
* Preserve the existing native-authentication restore payload when new options are omitted.
* Expand restore validation, help, and test coverage.

1.1.0b1
+++++++
* Regenerate the extension with the ``2026-06-15-preview`` API.
* Return the extension and its command surface to Preview status while using
  the Preview API.
* Add the ``Planned`` replica promotion option, which waits for the replica to
  catch up before switching roles to avoid data loss.

1.0.0
++++++
* Stable release of the Azure DocumentDB extension.

1.0.0b2
+++++++
* Rename ``az documentdb mongocluster user`` to ``entra-user``; the group only supports
  Microsoft Entra ID principals, so the name makes that explicit.
* The user identifier is now ``--object-id`` (the Entra object/client ID GUID), keeping the
  ``-n``/``--name`` aliases.
* Rename ``entra-user create``/``delete`` to ``assign``/``remove``: the Entra principal already
  exists, so the command grants or revokes its data-plane access, matching
  ``mongocluster identity assign/remove``.
* Add ``--password``/``-p`` aliases to the administrator password across create, update,
  reset-password, and restore.
* Mark all commands and groups as Preview so the reference docs reflect the preview status.
* Rebrand the extension name to Azure DocumentDB.
* ``mongocluster update`` now performs a partial update (HTTP PATCH): only the properties you
  specify are modified and all other properties are left unchanged. Generic update arguments
  (``--set``/``--add``/``--remove``) are supported.
* Add ``mongocluster replica create --source-cluster`` and ``mongocluster restore
  --source-cluster`` (name or resource ID); ``mongocluster replica promote`` now requires
  ``--source-cluster`` and validates it matches the replica's source.
* Add ``mongocluster identity list`` to list the cluster's user-assigned managed identities.
* Add confirmation prompts to ``mongocluster identity remove`` and ``mongocluster replica
  promote``.
* ``--preview-features`` now accepts free-form feature names instead of a fixed enum.

1.0.0b1
+++++++
* Initial release of the Azure DocumentDB extension.
* Add ``az documentdb mongocluster`` commands to create, update, show, list, and delete
  mongo clusters, list connection strings, and check name availability.
* Add ``az documentdb mongocluster firewall-rule`` commands to manage IP firewall rules.
* Add ``az documentdb mongocluster entra-user`` commands to manage Microsoft Entra ID
  database users.
* Add ``az documentdb mongocluster identity`` commands to manage the cluster's
  user-assigned managed identity.
* Add ``az documentdb mongocluster replica`` commands to list and promote read replicas,
  and ``replica create`` to create a cross-region GeoReplica.
* Add ``az documentdb mongocluster restore`` for point-in-time restore into a new cluster.
* Add ``az documentdb mongocluster reset-password`` to reset the administrator password.