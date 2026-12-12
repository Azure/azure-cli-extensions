Microsoft Azure CLI ``edgeoperator`` Extension
==============================================

This package provides Azure CLI commands for Azure Local Disconnected Operations.

Use ``az aldo system-readiness show`` to retrieve the current system readiness status.

The command uses the public `Microsoft.EdgeOperator SystemReadiness REST API specification <https://github.com/Azure/azure-rest-api-specs/tree/main/specification/edgeoperator/resource-manager/Microsoft.EdgeOperator/SystemReadiness>`_.

Use ``az aldo observability-configuration show`` to retrieve the active observability configuration.

The command uses the public `Microsoft.EdgeOperator ObservabilityConfiguration REST API specification <https://github.com/Azure/azure-rest-api-specs/tree/main/specification/edgeoperator/resource-manager/Microsoft.EdgeOperator/ObservabilityConfiguration>`_.

Use ``az aldo system-configuration show`` to retrieve the active system configuration.

Use ``az aldo system-configuration create`` to create or fully replace the configuration with
``--dns-forwarder-ip``, ``--connection-intent``, ``--stamp-id``, and ``--device-resource-id``.
This command uses PUT, not PATCH: omitted writable fields are not preserved. Supply all writable
values on every PUT; the service requires all four. Both commands require the Operator subscription.

The commands use the public `Microsoft.EdgeOperator SystemConfiguration REST API specification <https://github.com/Azure/azure-rest-api-specs/tree/main/specification/edgeoperator/resource-manager/Microsoft.EdgeOperator/SystemConfiguration>`_.

Use ``az aldo log-collection collect`` or ``az aldo log-collection collect-indirect`` to collect logs for a
time range. Both commands wait for completion and return the log collection job.
Use the returned ``name`` with ``show --job-id`` to view the result later.
With ``--no-wait``, both commands immediately return ``status: Accepted`` and an ``operationStatusUrl``
derived from the ``Azure-AsyncOperation`` response header, with signed query parameters removed.
HTTP trace details for collection submission and operation-status polling are redacted, including
with ``--debug``, because they can contain destination credentials or signed URLs.
Transport failures return a generic error without the underlying exception details,
which can also contain destination credentials or signed URLs.

To start collection and wait for the result later::

    $result = az aldo log-collection collect --log-range-start-time $from --log-range-end-time $to --no-wait | ConvertFrom-Json
    $job = az aldo log-collection wait --operation-status-url $result.operationStatusUrl | ConvertFrom-Json
    az aldo log-collection show --job-id $job.name

The ``wait`` command requires ``--operation-status-url``, returns the completed collection,
and reports failed or canceled operations. It does not start a new collection.
Use ``--timeout`` to set the maximum wait in seconds (default: 3600).
Polling follows the service's retry interval unless ``--interval`` is supplied.
Use the same cloud and subscription as the original collection request.
Waiting by job ID or generic resource conditions is not supported. Use ``show --job-id`` to
retrieve an existing job without polling.

To collect logs and wait for the result::

    $job = az aldo log-collection collect --log-range-start-time $from --log-range-end-time $to | ConvertFrom-Json
    az aldo log-collection show --job-id $job.name

Use ``az aldo log-collection list --log-range-start-time <date-time>`` to view job history.
For indirect collection, ``--save-to-path`` must be an absolute UNC path to a file share
accessible to the backend, for example ``\\fileserver\share\logs``.

The commands use the public `Microsoft.EdgeOperator LogCollections REST API specification <https://github.com/Azure/azure-rest-api-specs/tree/36d6e55a9329bd27812467e7b39af9c2b0e06828/specification/edgeoperator/resource-manager/Microsoft.EdgeOperator/LogCollections>`_
at commit ``36d6e55a9329bd27812467e7b39af9c2b0e06828`` (API version ``2026-06-01-preview``).
Log collection commands require the Operator subscription.

The CLI follows the timestamp names defined by this pinned specification.
``--log-range-start-time`` maps to ``logRangeStartTime`` in collection requests and history queries;
``--log-range-end-time`` maps to ``logRangeEndTime`` in collection requests.
Job responses preserve the service's ``jobStartTime`` / ``jobEndTime``,
``collectionStartTime`` / ``collectionEndTime``, and ``logRangeStartTime`` / ``logRangeEndTime`` fields
without CLI-side renaming.
Table output uses ``JobStartTime`` and ``JobEndTime``.

Recording scenario tests
------------------------

The scenarios under ``azext_edgeoperator/tests/latest`` use the Azure CLI test SDK.
Authenticate to AzureLocal and select the Operator subscription before recording live.
Private-cloud authentication traffic is excluded, ARM endpoints are normalized for playback,
and signed log-collection operation-status query parameters are scrubbed.
Indirect destination paths, usernames, and passwords are replaced with playback placeholders.

Before recording log collection, set ``LOG_RANGE_START_TIME`` and ``LOG_RANGE_END_TIME`` in
``test_log_collection_scenario.py`` to a recent one-minute UTC interval. The direct scenario
collects logs, polls the operation, waits for the job, retrieves it, and lists job history.
For indirect collection, update ``INDIRECT_LOG_RANGE_START_TIME`` and ``INDIRECT_LOG_RANGE_END_TIME`` to a recent
one-minute UTC interval and supply ``EDGEOPERATOR_LOG_SHARE`` (a backend-accessible UNC path),
``EDGEOPERATOR_LOG_USERNAME``, and ``EDGEOPERATOR_LOG_PASSWORD`` through the test process environment.
The password is supplied through a mocked interactive prompt, not a command-line argument.
The scenario starts collection with ``--no-wait``, waits using the operation-status URL, and
verifies a successful job with ``show``. Playback needs no share or credentials.
Verify that nonempty log files reached the destination after the live run; an HTTP 202 alone
does not establish that collection succeeded. Remove temporary shares and accounts afterward.
