.. :changelog:

Release History
===============

1.0.0b1
++++++
* Normalize compressed vmlinux filenames in Linux kernel inventory, preserving refusal for genuinely missing modules and boot images on SLES.
* Require a running guest for NVMe OS checks and conversion unless explicitly skipped; reject unavailable target-SKU resizes before deallocation.
* Match fallback NVMe OS aliases by namespace ID and refresh older extension-managed rules.
* Normalize timeout arguments and verify exactly one 240-second value in every effective GRUB/BLS kernel entry before and after repair.
* Verify and persist Windows NVMe parameters and PCI boot state, preserve allowed PCI overrides, and validate the NVMe boot disk after startup.
* Reapply opt-in Windows settings after first NVMe boot, restart and verify persistence; report deferred verification and partial-conversion failures explicitly.
* Identify Linux kernels from installed package and boot references; ignore module-only directories without skipping genuine missing boot images or changing check/fix/dry-run behavior.
* Reject incomplete or failed guest preparation; verify NVMe/Hyper-V PCI modules per installed Linux kernel and stornvme/vpci across Windows ControlSets.
* Await Windows driver fixes, reject Windows dry-run before mutation, and require confirmed VM deallocation before disk/controller writes.
* Correct fallback udev dollar escaping and multi-letter SCSI device UUID resolution; preserve fstab on unresolved entries.
* Refuse NVMe for OS/data-disk ADE and unknown encryption inventory; return diagnostic encryption inventory.
* Fix RHEL 7 standalone EFI timeout readiness and regeneration when GRUB defaults already contain the required value.
* Initial preview release
* Convert VMs between SCSI and NVMe disk controllers
* Pre-flight validation checks (SKU, OS, generation, ADE)
* OS preparation for Windows (stornvme/vpci drivers) and Linux (initrd, fstab, io_timeout)
* Dry-run mode for Linux VMs
* Fallback udev rules when azure-vm-utils is not installed
* Auto-detect controller type; reuse current VM size if compatible
