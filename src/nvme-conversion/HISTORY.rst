.. :changelog:

Release History
===============

1.0.0b1
++++++
* Initial preview for converting Gen2 managed-disk VMs between SCSI and NVMe, with optional resizing and startup.
* Validate VM-wide ADE absence, target SKU capabilities/subscription restrictions, running-guest prerequisites and confirmed deallocation.
* Check and optionally repair Linux boot drivers, kernel/boot-file inventories, GRUB/BLS timeout values, persistent mount paths and namespace-based Azure aliases.
* Support compressed SLES kernel images, ignore module-only directories and retain failure gates for genuine missing boot artifacts or failed repairs.
* Check and repair Windows boot-driver/ControlSet/NVMe parameters; verify synchronous NVMe startup and opt-in restart persistence, and complete deferred preparation through the CLI without manual guest scripts or reconversion.
* Provide read-only repair reports on both platforms without staging files, preserve report/pending JSON with --no-wait, and support explicit current-NVMe guest checks/completion with OS-specific post-boot results.
* Verify Linux physical NVMe root disks and running-kernel timeout settings after synchronous startup without an additional automatic restart.
* Stop subsequent Linux repair phases after failure, retain boot-tool command/exit/cause diagnostics and provide manual rollback instructions; no automatic rollback is performed.
