.. :changelog:

Release History
===============

1.0.0b1
++++++
* Initial preview for converting Gen2 managed-disk VMs between SCSI and NVMe, with optional resizing and startup.
* Validate VM-wide ADE absence, target SKU capabilities/subscription restrictions, running-guest prerequisites and confirmed deallocation.
* Check and optionally repair Linux boot drivers, kernel/boot-file inventories, GRUB/BLS timeout values, persistent mount paths and namespace-based Azure aliases.
* Support compressed SLES kernel images, ignore module-only directories and retain failure gates for genuine missing boot artifacts or failed repairs.
* Check and repair Windows boot-driver/ControlSet/NVMe parameters; verify synchronous NVMe startup and opt-in restart persistence.
* Provide Linux dry-run staging, explicit current-NVMe guest checks, structured readiness results and deferred/partial-conversion status.
* Preserve actionable guest diagnostics and provide manual rollback instructions; no automatic rollback is performed.
