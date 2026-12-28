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
Windows dry-run fixtures exercise ready/repairable/blocked guests, complete
preview confirmations, preserved registry values and zero service/flush/write
operations, including with `--fix-os`. Conversion tests retain ADE/power/SKU
checks and assert no lifecycle or disk/controller writes after preview.
The complete 27-repair plan for three ControlSets is also checked against the
4096-byte RunCommand output limit using CRLF-encoded guest output.
Windows completion tests start stopped guests when authorized, repair/restart/
verify without reconversion, enforce confirmation and preflight gates, and
surface failures without reporting verified status. They also cover read-only
completion previews and rejection of resize/no-wait/disabled-OS-check requests.
Linux preview tests compare guest-file hashes and modification times, including
preserving an old staging directory. Linux boot tests cover LVM, Btrfs, root
device fallback, non-NVMe/mixed disk ancestry, runtime timeouts and duplicate or
missing kernel arguments. Linux completion mirrors Windows without an extra
automatic restart and returns `linuxPostBoot` rather than `windowsPostBoot`.
Real CLI-invoker tests isolate account/config stores and block networking. They
verify that --no-wait preserves dry-run report JSON/table rows and pending
conversion JSON, while still awaiting disk/VM updates and skipping only start
polling. Handler-only mocks cannot detect framework output suppression.
SLES regressions use the full observed SLES 15 SP6/16 kernel releases and
compressed `vmlinux`, `vmlinuz` and ARM `Image` layouts in check/fix/preview modes.
Injected inspection/dracut failures verify that later GRUB/fstab repairs do not
run, boot-image bytes remain unchanged and command/exit/cause details reach the
Python caller. Failure injection is synthetic, not corruption of live guests.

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
3. Run `convert --controller-type NVMe --vm-size <target-size> --dry-run`.
   Inspect the output-only repair report. Confirm the controller/size and guest
   files/registry have not changed and no staging files were created.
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
For a deferred conversion, run `windowsPostBoot.completeCommand` or
`linuxPostBoot.completeCommand` and verify guest health without any new
deallocation, resize or disk/controller update. Windows with --fix-os verifies a
controlled restart; Linux must not add an automatic restart. Unapplied Linux
boot-time repairs must not be reported as verified.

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

The baselines above belong to their recorded payloads. The following live smoke
test validates the newer parity and CLI-output payload without recertifying all
13 baseline image combinations.

## Live parity and CLI-output verification: 2026-12-09

The corrected candidate passed all three representative real-VM cases using
Azure CLI 2.94.1, the exact image versions listed above, `westus3` zone 1 and
Standard security:

| Case | Size/controller path | Startup mode | Guest observations / distinct boots |
|---|---|---|---|
| RHEL 9 x86_64, LVM image | `Standard_E4bds_v5`, SCSI -> NVMe -> SCSI | Synchronous | 5 / 4 |
| SLES 16 ARM64, Btrfs image | `Standard_D2ps_v6 -> Standard_D2ps_v7 -> Standard_D2ps_v6` | No-wait, then CLI completion | 5 / 4 |
| Windows Server 2022 x86_64 | `Standard_D2s_v5 -> Standard_D2s_v6 -> Standard_D2s_v5` | Deferred start, then CLI completion | 5 / 5 |

Across the accepted cases:

- All three proved physical NVMe guest root disks, current timeout settings,
  explicit current-NVMe checks and actual SCSI rollback.
- Initial and already-NVMe previews with `--fix-os --start-vm --no-wait --dry-run`
  returned report JSON without changing the inspected boot/configuration files
  or registry values, boot identity or VM/disk configuration. Linux created no
  staging directory.
- Unsupported-size transitions failed before OS preparation; before/after
  fingerprints and VM/disk state were unchanged. Windows hit the earlier
  resource-disk compatibility guard before the NVMe controller-capability check.
- Already-NVMe completion returned `conversionPerformed: false`, retained disk
  identity, size, SKU and controller, and verified OS-specific boot health.
  Windows completion changed the boot identity through its controlled restart;
  Linux completion did not. A separate harness restart then proved another
  NVMe boot on both platforms.

There were **15 physical guest observations and 13 distinct observed boots**.
The verified peak was three concurrent VM jobs. All three groups created for
these attempts were deleted, and a fresh subscription inventory found no
remaining NVMe test groups. Existing VMs and the normal extension installation
were not changed.

Tested wheel SHA256:
`f871ec56412ec86faf853014762c82f654162be17362b118a425bde7770dcfcf`.

The first attempt exposed Azure CLI framework no-wait handling discarding the
handler's result dictionaries. The corrected payload explicitly registers
start-only no-wait, returns preview report arrays/table rows, and uses CLI-aware
diagnostic logging. Real CLI-invoker regressions passed on both OS paths, along
with 203 local tests and 296 subtests, full-package flake8, configured Pylint
(10.00/10), build and exact source/package checks.

Acceptance combines only fully passed cases against the same corrected wheel
across two runs; earlier failures remain qualified evidence, not passes. The
observer permits case-only ARM resource-ID differences and VM size/SKU fields
populated after startup only when independently confirmed by the authoritative
Disk API. Real identity/size/SKU/controller changes remain failures. No Trusted
Launch/Secure Boot certification is claimed.

## SLES repair-failure follow-up: 2026-12-10

The fail-fast/diagnostic candidate passed **207 local tests and 320 subtests**,
full-package flake8, configured Pylint (10.00/10), build and exact source/package
checks. Synthetic failures verify that failed image inspection or dracut stops
later GRUB/fstab repairs, retains tool command/exit/cause details and never emits
READY/DRYRUN success. Earlier repairs are not automatically rolled back.

The same candidate passed all four exact SLES image pins from the baseline
matrix above:

| Image | Observed kernel release | Root filesystem |
|---|---|---|
| SLES 15 SP6 x86_64 | `6.4.0-150600.23.143-default` | XFS |
| SLES 15 SP6 ARM64 | `6.4.0-150600.23.143-default` | XFS |
| SLES 16 x86_64 | `6.12.0-160000.40-azure` | Btrfs |
| SLES 16 ARM64 | `6.12.0-160000.40-default` | Btrfs |

Each ran real online `dracut -f --regenerate-all` through the exact candidate
helper and verified boot drivers, then completed a non-mutating preview,
SCSI-to-NVMe conversion, two distinct NVMe boots, current-NVMe readiness and
actual SCSI rollback. This yielded **16 physical guest proofs and 16 distinct
observed boots**; peak concurrency was three. No offline-only tmpdir override
was added. Live boot files were not corrupted to inject failures.

Tested wheel SHA256:
`1b461eef143c2abf9230e88a12b3a16babe5be0aa75f920802b97c5bbf55e6b3`.

Acceptance combines fully passed same-hash cases across two runs. Earlier
SLES 15 attempts rebuilt successfully but stopped before conversion because
the independent observer followed an existing `/boot/boot` symlink cycle.
The corrected observer hashes symlink metadata/text and regular-file target
bytes without following directory cycles; those earlier attempts are not
counted as full passes. Both new groups were deleted and fresh inventory found
no NVMe test groups. Standard-security and architecture-specific scope remains
explicit; this does not recertify other OS images or Trusted Launch/Secure Boot.
