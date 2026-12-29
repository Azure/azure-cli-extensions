.. :changelog:

Release History
===============

1.0.0b12
++++++++
* Updated ``az managedcleanroom`` management (ARM) commands to API version ``2026-12-31-preview``. ``consortium update`` and ``consortium-view update`` stay on ``2026-04-30-preview``; frontend commands are unchanged
* Added ``az managedcleanroom collaboration upgrade`` to upgrade a collaboration to the release selected by the service
* ``az managedcleanroom collaboration show/list`` now return ``version`` (``consortiumVersion``, ``analyticsWorkloadVersion``) and ``upgradeInfo`` (``upgradeStatus``, ``phase``, ``startedAt``)

1.0.0b11
++++++++
* Added CGS as a secure key release (SKR) authority for CPK datasets, aligned with the frontend ``2026-03-01-preview`` spec
* Added: ``--kek-authority-type`` (``CGS``, ``MAA``) and ``--kek-authority-endpoint`` to ``az managedcleanroom frontend analytics dataset publish``. The KEK is sent with an ``authority`` object
* Deprecated: ``--kek-maa-url`` on ``az managedcleanroom frontend analytics dataset publish``; use ``--kek-authority-type MAA --kek-authority-endpoint`` instead
* ``az managedcleanroom frontend analytics skr-policy``: ``--dataset-id`` is now optional. Without it, the command returns the collaboration-level CGS SKR policy
* Regenerated analytics frontend client: added ``collaboration.analytics_contract_skr_policy_get(collaboration_id)``
* ``az managedcleanroom frontend analytics dataset publish``: ``--identity-issuer-url`` is deprecated and ignored, and ``issuerUrl`` is no longer sent because the frontend rejects it. Configure the OIDC issuer with ``az managedcleanroom frontend oidc set-issuer-url``
* ``az managedcleanroom frontend analytics dataset publish``: ``--allowed-fields`` is now required, matching the frontend's required ``allowedFields``
* ``az managedcleanroom frontend analytics dataset publish``: ``--access-mode`` now accepts only ``read`` or ``write``
* ``az managedcleanroom frontend analytics dataset publish``: combining ``--body`` with any individual parameter is now rejected instead of silently ignoring the parameters
* Fixed ``dataset publish`` help to use valid ``--storage-account-type`` (``Azure_BlobStorage``), ``--access-mode`` (``read``/``write``) and ``--schema-format`` (``csv``/``json``/``parquet``) values

1.0.0b10
++++++++
* Regenerated the analytics frontend client from the latest ``2026-03-01-preview`` frontend spec
* Added: ``--scale-sku`` (``small``, ``medium``, ``large``) to ``az managedcleanroom frontend analytics query run``
* ``az managedcleanroom frontend analytics query runresult show`` now takes ``--run-id``; ``--job-id`` is deprecated

1.0.0b9
+++++++
* Update commands to reflect new API version 2026-09-30-preview
* Added: ``--target-config`` alias for ``az managedcleanroom collaboration create --target-resource-configuration``
* Added: ``az managedcleanroom consortium-view contract wait``
* Added: ``az managedcleanroom frontend collaborator list`` to list collaborators in a collaboration
* Added: ``az managedcleanroom frontend analytics query cancel-run`` to cancel a query run

1.0.0b6
+++++++
* Update commands to reflect new API version 2026-04-30-preview
* Added: ``az managedcleanroom collaboration get-readonly-kube-config`` to fetch the read-only kubeconfig for a collaboration
* PUT -> PATCH on ``collaboration update``, ``consortium update``, ``consortium-view update``
* Restored ``PrivateEndpointUtil`` and rewired generated URLs through env-var driven namespace (``Microsoft.CleanRoom`` / ``Private.CleanRoom``)

1.0.0b1
+++++++
* Initial release.

1.0.0b2
+++++++
* Add frontend commandlets
* Add MSAL device code flow authentication

1.0.0b3
++++++
* Update commands to reflect new API version 2026-03-31-preview

1.0.0b4
+++++++
* Updated to latest Frontend API spec from develop branch (2026-03-01-preview)
* Regenerated analytics_frontend_api SDK with updated method signatures
* SDK Changes (internal, transparent to CLI users):
  - Method renames: collaboration.list → collaboration.list_get
  - Method renames: analytics_dataset_* → analytics_datasets_* (dataset → datasets, plural)
  - Method renames: check_consent_document_id_get → consent_document_id_get
  - Method renames: set_consent_document_id_put → consent_document_id_put
* BREAKING CHANGE: All frontend API endpoints now require api-version=2026-03-01-preview query parameter
* Added: --api-version parameter to all frontend commands (default: 2026-03-01-preview)
* Updated: SDK client now automatically injects api-version into all API requests
* BREAKING CHANGE: Removed deprecated commands (APIs no longer supported in SDK):
  - `az managedcleanroom frontend workloads list`
  - `az managedcleanroom frontend analytics deploymentinfo`
  - `az managedcleanroom frontend attestation cgs`
  - `az managedcleanroom frontend analytics attestationreport cleanroom`
  - `az managedcleanroom frontend analytics query vote accept`
  - `az managedcleanroom frontend analytics query vote reject`
* BREAKING CHANGE: Consent action values changed from 'accept/reject' to 'enable/disable'
* BREAKING CHANGE: Vote commands consolidated into single unified endpoint
* Added: `az managedcleanroom frontend report` - Comprehensive attestation report (replaces cgs/cleanroom commands)
* Added: `az managedcleanroom frontend oidc set-issuer-url` - Configure OIDC issuer URL
* Added: `az managedcleanroom frontend oidc keys` - Get OIDC signing keys (JWKS)
* Added: `az managedcleanroom frontend analytics dataset queries` - List queries using a specific dataset
* Added: `az managedcleanroom frontend analytics secret set` - Set analytics secrets
* Added: `az managedcleanroom frontend analytics query vote` - Unified vote command with --vote-action parameter
* Updated: Added --active-only filter to collaboration list and show commands
* Updated: Added --pending-only filter to invitation list command
* Updated: Added --scope, --from-seqno, --to-seqno filters to audit event list command
* Updated: Response structures modernized (many list endpoints now return structured objects with value arrays)

1.0.0b5
+++++++
* Updated to latest Frontend API spec (2026-03-01-preview with SKR policy)
* Regenerated analytics_frontend_api SDK with updated method signatures and SKR policy support
* BREAKING CHANGE: Removed `az managedcleanroom frontend analytics cleanroompolicy` command
* Added: `az managedcleanroom frontend analytics skr-policy` - Get SKR (Secure Key Release) policy for a specific dataset
  - New required parameter: --dataset-id to specify the dataset for which to retrieve the SKR policy
* SDK Changes (internal):
  - Added: collaboration.analytics_skr_policy_get(collaboration_id, dataset_id) method
  - Removed: collaboration.analytics_cleanroompolicy_get(collaboration_id) method
  - Fixed: analytics_queries_document_id_runhistory_get → analytics_queries_document_id_runs_get
  - Fixed: analytics_queries_jobid_get → analytics_runs_job_id_get
* Bug Fixes:
  - Fixed token normalization in _frontend_auth.py to handle tuple, AccessToken, and string token formats
  - Added SSL verification environment variable support (AZURE_CLI_DISABLE_CONNECTION_VERIFICATION, REQUESTS_CA_BUNDLE)
  - Fixed schema_file parameter handling in dataset publish to support Azure CLI auto-loading (dict, string, and @file formats)
  - Fixed runhistory API endpoint method name
  - Fixed runresult API endpoint method name

1.0.0b7
+++++++
* Added: ``--subdirectory`` parameter to ``az managedcleanroom frontend analytics dataset publish``
  to mount a specific subdirectory/prefix inside the storage container. Validation of
  encryption-mode compatibility is enforced by the service.
* SDK: ``analytics_frontend_api`` updated with the new ``store.subdirectory`` field
  in the JSON dict templates (sync + async) to match the regenerated autorest output.

1.0.0b8
+++++++
* Add encryption for token cache.
