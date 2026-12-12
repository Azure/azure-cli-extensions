# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Shared, bounded guest-agent readiness polling."""

import time

from azure.cli.core.azclierror import ValidationError
from knack.log import get_logger

logger = get_logger(__name__)


def wait_guest_ready(compute_client, resource_group_name, vm_name, os_type):
    """Wait for a running VM and ready guest agent before post-boot checks."""
    deadline = time.monotonic() + 600
    while True:
        view = compute_client.virtual_machines.instance_view(resource_group_name, vm_name)
        if view is None:
            raise ValidationError(f'{os_type} boot validation returned no VM instance view.')
        running = any(status.code == 'PowerState/running' for status in (view.statuses or []))
        agent = view.vm_agent
        agent_ready = agent is not None and any(
            status.display_status == 'Ready' for status in (agent.statuses or []))
        if running and agent_ready:
            return
        logger.info('Waiting for %s boot: running=%s, guestAgentReady=%s.', os_type, running, agent_ready)
        if time.monotonic() >= deadline:
            raise ValidationError(
                f'{os_type} did not reach running and guest-agent-ready within 600 seconds. '
                'Inspect boot diagnostics and serial console.')
        time.sleep(15)
