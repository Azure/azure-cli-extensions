# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

from knack.help_files import helps


helps["aldo"] = """
    type: group
    short-summary: Manage Azure Local Disconnected Operations resources.
"""

helps["aldo system-readiness"] = """
    type: group
    short-summary: Manage Azure Local Disconnected Operations system readiness.
"""

helps["aldo system-readiness show"] = """
    type: command
    short-summary: Show the current Azure Local Disconnected Operations system readiness status.
    long-summary: Retrieves the read-only system readiness singleton for the current subscription.
"""

helps["aldo observability-configuration"] = """
    type: group
    short-summary: Manage Azure Local Disconnected Operations observability configuration.
"""

helps["aldo observability-configuration show"] = """
    type: command
    short-summary: Show the active Azure Local Disconnected Operations observability configuration.
    long-summary: Retrieves the read-only observability configuration singleton for the current subscription.
"""

helps["aldo system-configuration"] = """
    type: group
    short-summary: Manage Azure Local Disconnected Operations system configuration.
"""

helps["aldo system-configuration show"] = """
    type: command
    short-summary: Show the active Azure Local Disconnected Operations system configuration.
    long-summary: Retrieves the system configuration singleton. The current subscription must be the Operator subscription.
    examples:
      - name: Show the active system configuration.
        text: az aldo system-configuration show
"""

helps["aldo system-configuration create"] = """
    type: command
    short-summary: Create or fully replace the active Azure Local Disconnected Operations system configuration.
    long-summary: >-
        Sends a PUT request for the default singleton. This replaces the configuration rather than merging changes;
        omitted writable fields are not preserved.
        The service requires --dns-forwarder-ip, --connection-intent, --stamp-id, and --device-resource-id on every PUT.
        The current subscription must be the Operator subscription.
    examples:
      - name: Replace the system configuration with all four required writable values.
        text: >-
            az aldo system-configuration create --dns-forwarder-ip 192.0.2.53 --connection-intent Connected
            --stamp-id 11111111-1111-1111-1111-111111111111
            --device-resource-id /subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-edgeoperator/providers/Microsoft.Edge/disconnectedOperations/example-device
"""

helps["aldo log-collection"] = """
    type: group
    short-summary: Collect Azure Local Disconnected Operations logs and manage log collection jobs.
    long-summary: The current subscription must be the Operator subscription.
"""

helps["aldo log-collection collect"] = """
    type: command
    short-summary: Collect logs for a time range and wait for completion by default.
    long-summary: >-
        Starts a log collection job, waits for it to finish, and returns the job.
        Use the returned name with 'az aldo log-collection show --job-id JOB_ID' to view the result later.
        With --no-wait, returns immediately with status Accepted and operationStatusUrl instead of waiting.
        Pass that URL to 'az aldo log-collection wait --operation-status-url OPERATION_STATUS_URL'
        to wait for completion and return the job.
    examples:
      - name: Collect logs for one day and wait for the job to finish.
        text: >-
            az aldo log-collection collect --log-range-start-time 2026-01-01T00:00:00Z
            --log-range-end-time 2026-01-02T00:00:00Z
      - name: Collect logs from specific roles and wait for completion.
        text: >-
            az aldo log-collection collect --log-range-start-time 2026-01-01T00:00:00Z
            --log-range-end-time 2026-01-02T00:00:00Z
            --filter-roles Agents Oplets
"""

helps["aldo log-collection collect-indirect"] = """
    type: command
    short-summary: Collect logs to a file share and wait for completion by default.
    long-summary: >-
        Starts a log collection job that saves logs to --save-to-path, waits for it
        to finish and returns the job. If --username is given without --password, you are prompted for the password.
        Use the returned name with 'az aldo log-collection show --job-id JOB_ID' to view the result later.
        With --no-wait, returns immediately with status Accepted and operationStatusUrl instead of waiting.
        Pass that URL to 'az aldo log-collection wait --operation-status-url OPERATION_STATUS_URL'
        to wait for completion and return the job.
    examples:
      - name: Collect logs to a destination path that requires credentials.
        text: >-
            az aldo log-collection collect-indirect --log-range-start-time 2026-01-01T00:00:00Z
            --log-range-end-time 2026-01-02T00:00:00Z --save-to-path \\\\fileserver\\share\\logs --username operator
"""

helps["aldo log-collection show"] = """
    type: command
    short-summary: Show a log collection job.
    long-summary: >-
        Pass the job's name returned by collect, wait, show, or list to --job-id.
    examples:
      - name: Show a log collection job by its GUID.
        text: az aldo log-collection show --job-id 11111111-1111-1111-1111-111111111111
"""

helps["aldo log-collection list"] = """
    type: command
    short-summary: List log collection jobs from a date-time onward.
    long-summary: >-
        The service requires a history start time, so --log-range-start-time is required.
    examples:
      - name: List log collection jobs since the start of 2026 as a table.
        text: az aldo log-collection list --log-range-start-time 2026-01-01T00:00:00Z --output table
"""

helps["aldo log-collection wait"] = """
    type: command
    short-summary: Wait for completion of a previously started log collection operation.
    long-summary: >-
        Does not start a new collection. The collect and collect-indirect commands already wait by default.
        Pass operationStatusUrl from collect --no-wait or collect-indirect --no-wait to --operation-status-url.
        Waits for completion and returns the collection; reports failed or canceled operations.
        Use the same cloud and subscription as the collection request.
        Use --interval to override the service's polling interval and --timeout to limit the wait.
    examples:
      - name: Wait for a collection submitted with --no-wait and return the result.
        text: az aldo log-collection wait --operation-status-url "OPERATION_STATUS_URL"
"""
