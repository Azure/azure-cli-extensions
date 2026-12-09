# Testing nvme-conversion

## Local regression suite

From `src/nvme-conversion`, using the development environment described in
[DEVELOPMENT.md](DEVELOPMENT.md):

```bash
python -B -m pytest azext_nvme_conversion/tests/latest \
  -k "not NvmeConversionCheckTest and not NvmeConversionConvertTest" \
  -q -p no:cacheprovider
```

Linux guest-payload tests require Linux root and existing Bash/coreutils/awk tools
for disposable chroots. They do not mount real disks, install packages or call
Azure. Native Windows payload tests require PowerShell (`pwsh`); `NVME_TEST_PWSH`
can select an existing executable. They mock registry, disk, SC and flush
operations rather than changing the host. Missing platform prerequisites cause
explicit skips, not acceptance.

The two `ScenarioTest` placeholders remain skipped; unskipping them does not
provision a lab or supply their resource placeholders. They are not the live
validation procedure.

For the standalone GRUB/BLS fixtures, from the repository root:

```bash
python -B -m unittest discover \
  -s src/nvme-conversion/azext_nvme_conversion/tests/latest \
  -p test_linux_efi_timeout.py -v
```

Run full-package style and build checks from the extension directory:

```bash
python -B -m flake8 --max-line-length=120 --ignore=E501,W503,W504,C901 azext_nvme_conversion
python -B -m pylint --rcfile ../../pylintrc azext_nvme_conversion
python -B setup.py bdist_wheel
git diff --check
```

Use `azdev style nvme-conversion` and `azdev linter nvme-conversion` in a configured
azdev environment as the repository-level checks. CI is authoritative for the
configured interpreter matrix; do not treat a stalled local discovery command
as a pass.

Coverage includes explicit completion/error propagation, Gen2 and ADE gates,
SKU restrictions, stopped/current-controller checks, namespace aliases and
provider upgrades, boot-file inventories, compressed kernel images, all-entry
GRUB/BLS timeout checks, UUID migration and mutation failures. Windows tests cover
ControlSets, parameter types, allowed PCI overrides, SC/flush/readback failures,
guest-agent deadlines, startup/restart persistence and partial-conversion errors.

Orchestration regressions also exercise full preflight without skip flags,
preservation of VM configuration, request/poller failures at each conversion
boundary, rejected confirmation, unmanaged OS disks and Windows resource-disk
compatibility. No-wait must skip only the start poller, not preceding updates.
Native Windows fixtures reject missing ControlSets and ambiguous/non-NVMe boot
disks, including an NVMe data disk alongside a SCSI OS disk.

## Repeatable live-test procedure

Use only explicitly approved disposable resources with a known cost/time limit
and ownership tags. Never select an existing VM merely because its name looks
like a test. Build and install the exact candidate into an isolated extension
directory, record its SHA256 and resolve `latest` image references to exact
versions before provisioning.

For each Gen2, managed-disk, ADE-free case:

1. Provision on a SCSI-capable source size and verify the actual SCSI OS disk
   inside the guest using RunCommand. Record its boot identity.
2. Run `check --controller-type NVMe --vm-size <target-size>`. An unprepared guest
   may fail OS readiness; other preflight failures must be resolved, not bypassed.
3. On Linux, run `convert --controller-type NVMe --vm-size <target-size> --dry-run`
   and confirm the controller and size have not changed.
4. Run `convert --controller-type NVMe --vm-size <target-size> --fix-os --start-vm --yes`.
   Do not use OS/SKU skip flags in a positive acceptance case.
5. Verify the physical NVMe OS disk in the guest, not just the ARM controller
   property. Linux checks include `findmnt`/`lsblk`, runtime
   `/sys/module/nvme_core/parameters/io_timeout=240` and exactly one corresponding
   argument in `/proc/cmdline`. Windows checks include the OS disk's NVMe bus
   and persisted `IoTimeoutValue=240`.
6. Restart and repeat guest verification with a different boot identity.
   Explicit current-NVMe checks must also run guest validation.
7. Convert to SCSI with the original size, start it, and verify an actual SCSI
   boot. Windows may expose its SCSI transport as SAS; that is never accepted
   as NVMe.
8. Delete only the newly created owned resources, verify their absence, and
   preserve sanitized command/results evidence outside the extension source.

Also test stopped-VM refusal, a provider-advertised unavailable target SKU,
managed fallback upgrades with azure-vm-utils present, and alias-dependent
fstab behavior. A negative SKU case may explicitly disable OS checks to isolate
the SKU gate, but must keep SKU validation enabled and verify VM/disk state is
unchanged. Do not corrupt or delete boot files on real VMs to reproduce the
missing-file cases; disposable chroot regressions cover those safely.

## Recorded 13-case baseline: 2026-12-08

The following matrix passed real conversion, two NVMe boot observations and SCSI
rollback using the candidate represented by commit `a01bda368`, Azure CLI 2.94.1,
`westus3` zone 1 and **Standard security**. It is dated baseline evidence, not
certification of subsequent payload changes or Trusted Launch/Secure Boot.

| OS | x86_64 exact image URN | ARM64 exact image URN |
|---|---|---|
| Ubuntu 22.04 | `Canonical:0001-com-ubuntu-server-jammy:22_04-lts-gen2:22.04.202612030` | `Canonical:0001-com-ubuntu-server-jammy:22_04-lts-arm64:22.04.202612030` |
| Ubuntu 24.04 | `Canonical:ubuntu-24_04-lts:server:24.04.202612030` | `Canonical:ubuntu-24_04-lts:server-arm64:24.04.202612030` |
| RHEL 9 | `RedHat:RHEL:9-lvm-gen2:9.9.2026112411` | `RedHat:rhel-arm64:9_8-arm64:9.8.2026102709` |
| SLES 15 SP6 | `SUSE:sles-15-sp6:gen2:2026.11.16` | `SUSE:sles-15-sp6-arm64:gen2:2026.11.16` |
| SLES 16 | `SUSE:sles-16-0-x86-64:gen2:2026.10.30` | `SUSE:sles-16-0-arm64:gen2:2026.10.30` |
| Windows Server 2019 | `MicrosoftWindowsServer:WindowsServer:2019-datacenter-gensecond:17763.9488.261112` | Not tested |
| Windows Server 2022 | `MicrosoftWindowsServer:WindowsServer:2022-datacenter-g2:20348.5773.261025` | Not tested |
| Windows Server 2025 | `MicrosoftWindowsServer:WindowsServer:2025-datacenter-g2:26100.33828.261112` | Not tested |

Most x86_64 cases used `Standard_D2s_v5 -> Standard_D2s_v6`; RHEL x86_64 used
`Standard_E4bds_v5` for both controllers. ARM64 cases used
`Standard_D2ps_v6 -> Standard_D2ps_v7`. All 13 passed, yielding 52 guest proofs
and four distinct boot observations per case. The verified global peak was
three concurrent VM jobs. All five created groups, including diagnostic labs,
were deleted; existing resources and the global extension were untouched.

Tested baseline wheel SHA256:
`c0b05ef990a9de635fbb38518ff29b041eec85621d35ddfeb2f338ed55878fcb`.

The baseline included deallocated-VM refusal and an SDK-inventoried
`NotAvailableForSubscription` negative case with no VM/disk changes. Ubuntu
24.04 cases separately activated the exact fallback installer and verified
LUN 7/namespace 9 aliases across boots, including an ARM64 data device named
`nvme1n1`. That direct-installer check did not establish the wrapper's
already-installed-provider upgrade behavior; dedicated regressions now cover it.

Initial SLES runs exposed compressed `vmlinux` names being treated as extra
kernel releases. The baseline includes the corrected `.gz`/`.xz` inventory
behavior on both architectures. Current tests also cover `.zst` and preserve
failure for genuinely missing modules and required boot images.

## Review-remediation verification: 2026-12-09

The final review-remediation payload passed 168 local tests and 164 subtests;
two historical ScenarioTest placeholders were deselected. Full-package flake8,
repository-configured Pylint (10.00/10), wheel build/CRC, exact source parity,
Python compilation and embedded Bash syntax checks passed. The standalone
GRUB/BLS command passed 22 tests; the index command reported 9 tests with two
CI-only skips.

The exact candidate below also passed a fresh four-case live run using the
same image versions and SKU paths listed above:

- Ubuntu 24.04 ARM64.
- RHEL 9 x86_64.
- SLES 16 ARM64.
- SLES 15 SP6 x86_64.

All four completed actual SCSI-to-NVMe conversion, two distinct NVMe boots,
explicit already-current NVMe guest readiness checks and SCSI rollback:
16 physical guest proofs with four distinct boot identities per case.
Ubuntu additionally verified that `convert --fix-os` repaired seeded unsafe
managed fallback rules, preserved working root/data aliases, and refused a
stopped already-current NVMe guest without changing its controller or size.
Peak concurrency was three jobs; all eight NVMe lab groups created across the
baseline and follow-up attempts were absent from fresh Azure inventory.

Tested review-remediation wheel SHA256:
`38fb8fc80b46f796647e5951abe9161c33fce2c3e0b4cd9d49585a67f84aaf87`.

Earlier follow-up attempts exposed RHEL's optional `tuned_initrd` and SLES
ARM `Image` compatibility gaps in the new boot-file guards. Both were fixed
before this successful run. An interrupted attempt is not counted as acceptance.
The other nine baseline cases were not rerun with this newer payload; the
Standard-security and synthetic missing-file coverage limits above still apply.
