
Release History
===============

2.5.2
+++++
Add structured quality telemetry that identifies command versus repair-script failures, correlates each invocation, reports diagnostics and warning counts, and distinguishes default, preview, and custom repair script sources. Command output continues to return warnings as messages only, without exposing internal warning codes. ``az vm repair repair-and-restore`` and ``az vm repair repair-button`` now return a result with the failure details and any advisory warnings when the repair VM creation, the repair script, the run step, the repair VM lookup, or the restore step fails, instead of returning nothing or raising an error when the creation, run, or lookup step itself fails. If the repair VM cannot be looked up after the script has run, the repair resources are kept and the result explains how to run ``az vm repair restore``. The log-truncation advisory from ``az vm repair run`` is now returned in its ``warnings`` output as well.

2.5.1
++++++
Ship read-only guest probe scripts that report whether a VM has a MANA or Mellanox accelerated-networking device and whether its operating system has the MANA network driver. They are groundwork for MANA migration diagnostics and are not run by any command yet, so command behavior, parameters, and output are unchanged.

2.5.0
++++++
Prepare MANA migration diagnostics by adding five networking properties to reset-nic telemetry. Unmeasured networking and guest-health values are explicitly reported as unknown. NIC reset behavior and command output are unchanged; this does not add MANA driver recovery or accelerated-networking fallback.

2.4.6
++++++
* Windows legacy commands reject shell-sensitive argument values and use a quoted batch launcher without Python ``-I``. Child processes ignore inherited ``PYTHONPATH`` and run from the installed extension directory. Linux and macOS retain their existing launch path.
* Repair VM creation reuses core argument preparation and ARM deployment in process. Tags and repair usernames retain the pre-existing tag restrictions on quotes, percent signs, exclamation marks, and control characters. Passwords use existing password validation without additional shell-character restrictions; accepted values are passed as structured data.
* Unmanaged snapshots, blob copies, and copy-status reads use the Storage SDK with existing account-key authentication, preserving source URI characters without shell parsing.
* Requires Azure CLI 2.90.0 or later so reused VM creation validators and Compute operations use AAZ rather than the Compute SDK.
* On Windows, ``restore`` and ``reset-nic`` now validate the follow-up command (re-attach disk / revert NIC) before detaching the disk or changing the NIC IP configuration, so a validation failure cannot leave the disk detached or the NIC on the temporary IP address.
* Unmanaged-disk restore now detaches the repair disk and updates the source OS-disk URI through in-process AAZ operations instead of nested CLI commands. Structured update arguments preserve literal ``%`` and ``&`` without shell or command-string parsing. Existing Windows quote/control-character validation remains before detach.
* Unmanaged repair-VM creation now attaches the copied VHD through an AAZ instance-update operation, preserving literal URI characters without constructing a nested attach command or using SDK-backed core helpers.

2.4.5
++++++
Documenting the Windows Generation 2 NVMe boot-driver recovery now available through the ``win-enable-nvme-boot-driver`` run id. The README and command help show the read-only report, explicit repair, and rollback flow, including the detector signatures that require the operator to stop instead of modifying the offline disk. Linux recovery and Generation 1 conversion remain unavailable.

2.4.4
++++++
Migrate code from Azure SDK to AAZ based commands for compute operations

2.4.3
++++++
Advisory warnings raised by ``az vm repair create`` are now also returned in its output under a ``warnings`` key, including the NVMe-only repair VM warning and the ``--yes`` deprecation warning. ``az vm repair repair-and-restore`` and ``az vm repair repair-button`` also return warnings raised while creating their repair VM, so scripts and portal experiences no longer need to parse the log to detect them. The key is only present when a warning was raised, so existing output is unchanged otherwise.

2.4.2
++++++
Adding examples to ``az vm repair run -h`` for checking whether Windows and Linux guests are ready to boot from an NVMe controller. Both examples run the corresponding read-only readiness detector on the linked repair VM. The README now also lists which platform-migration scenarios the extension can currently help with, so that an unsupported combination is not mistaken for a supported one.
Scripts are now fetched from the ``main`` branch of the repair script library instead of ``master``, both when a run id is resolved and when the Linux run driver downloads the script bundle. The library renamed its default branch, and the old name only kept working through a redirect that can be withdrawn at any time; if that happened, ``az vm repair run --run-id`` and ``az vm repair list-scripts`` would stop finding any script in the default library. Invocations that pass ``--preview`` are unaffected, because they replace the library location before it is used. The set of available scripts is unchanged.
Fixing ``az vm repair run --preview`` on Linux source VMs. The fork and branch taken from the preview URL were sent to the Linux VM but never used, so the run id was resolved from the fork while the scripts themselves were still downloaded from ``Azure``. The two values were also passed on to the repair script as its first two arguments, which shifted every parameter supplied with ``--parameters``. Previewing a forked script library now works the same way on Linux as it already did on Windows.
A preview URL that does not name a ``repair-script-library`` repository, or whose branch name contains a slash, is now rejected with guidance instead of being accepted. The URL is read positionally, so ``.../blob/feature/nvme/map.json`` previously resolved the owner to ``repair-script-library`` and downloaded scripts from an unrelated GitHub organization without reporting anything. The same check is applied by ``az vm repair run`` and ``az vm repair list-scripts``, and it runs before the library location is replaced, so a rejected URL is never fetched from.

2.4.1
++++++
Adding resource-shape dimensions to ``vm repair`` telemetry: operating system family, VM size, source and repair VM disk controller type, and Hyper-V generation. Until now the telemetry recorded which command ran and whether it succeeded, but nothing about the shape of the VM it ran against, so it was not possible to tell how often repairs run against NVMe-attached disks or whether the repair VM controller selection added in 2.3.1 changes anything in practice. The new dimensions are resource shape only; no resource names or customer content are recorded by them.
Also fixing ``az vm repair run`` emitting two telemetry events per invocation instead of one. Run counts in existing reports are inflated for that command and will drop to their true value from this release onward.

2.3.2
++++++
Adding a ``--no-cleanup`` parameter (alias ``--no``) to ``az vm repair restore``, ``az vm repair repair-and-restore`` and ``az vm repair repair-button``. Until now the only way to answer the "Continue with clean-up and delete resources?" prompt without a human present was ``--yes``, which deletes the repair VM, the disk copy and the repair resource group. There was no way to decline the deletion unattended, so scripted and multi-VM runs either blocked on the prompt or lost the repair resources they needed to inspect. With ``--no-cleanup`` the disk swap back to the source VM still happens, but the repair resources are kept and the command reports the resource group to delete later. ``--yes`` and ``--no-cleanup`` cannot be combined on ``az vm repair restore`` and the command now fails early if both are given. Behavior without either flag is unchanged: the command still prompts, and still skips clean-up in a non-interactive session.

2.3.1
++++++
The repair VM is now created with the SCSI disk controller whenever the selected VM size supports it, even when the source VM uses NVMe. Previously the repair VM inherited the platform default for the size, so a source VM on an NVMe-only size produced an NVMe repair VM. Several repair scripts locate the attached OS disk by its SCSI model name and therefore found no disk on such a repair VM: they completed, reported success, and repaired nothing. Pinning the repair VM to SCSI restores those scripts. When the size only supports NVMe the command now emits a warning instead of failing silently. A new ``--disk-controller-type`` parameter on ``az vm repair create`` overrides the selection.

2.2.6
++++++
Fixing ``az extension add --name vm-repair`` failing with ``Pip failed with status code 2`` on 32-bit Windows installations of the Azure CLI. The extension declared ``opencensus`` as a dependency but never imported it. Because extensions are installed with ``pip --target``, that unused dependency pulled roughly twenty extra packages into the extension folder, including ``cryptography``, which stopped publishing 32-bit Windows wheels in version 49.0.0. On a 32-bit CLI, pip had no compatible wheel, fell back to building ``cryptography`` from source, and failed. Removing the unused ``opencensus`` dependency removes that entire dependency tree.
Also declaring ``applicationinsights``, which the telemetry module imports on every command but which was never listed as a dependency. It previously resolved only because the Azure CLI happened to ship it, even though no Azure CLI package requires it, so any future CLI that dropped it would have broken every ``vm repair`` command at import time.

2.2.5
++++++
Fixing a regression introduced in 2.2.1 that could break every ``vm repair`` command on Windows when ``az`` resolves to the ``az.cmd`` launcher (the default for MSI installations). The command-injection hardening quoted every token of the nested ``az`` call, including the ``az`` program name itself. cmd.exe then treated it as a literal path instead of a PATH search, so ``%~dp0`` inside ``az.cmd`` no longer pointed at the launcher directory, the bundled Python interpreter was not found, and the call failed with ``Failed to load python executable.`` and exit code 1. The ``az`` token is no longer quoted; all arguments are still individually quoted, so the injection protection added in 2.2.1 (MSRC 115198) is unchanged.
Also fixing failed ``az`` calls that surfaced an empty error message. Because the launcher reports on standard output and leaves standard error empty, the failure previously produced a blank error and empty telemetry. The error now falls back to the command's standard output, reports the exit code when there is no output at all, and masks credentials passed as secure parameters.

2.2.4
++++++
Replacing deprecated ``datetime.utcnow()`` with timezone-aware ``datetime.now(timezone.utc)`` for Python 3.12+ forward compatibility. ``datetime.utcnow()`` is deprecated as of Python 3.12 and scheduled for removal in a future release. The generated timestamps (used for repair VM, copied disk, and repair resource group names) are unchanged. Also replacing ``pkgutil.get_loader()``/``loader.load_module()`` (deprecated in Python 3.12, removed in Python 3.14) with ``importlib.util.find_spec()`` when locating the bundled driver scripts, and extending the static Python 3.12+ compatibility guard to cover these APIs.

2.2.3
++++++
Fixing a crash ("version: null") when running any ``vm repair`` command on Azure CLI 2.87. Newer ``setuptools`` no longer generates the ``metadata.json`` that CLI 2.87 relied on to read the installed extension version, so the version resolved to ``None`` and the extension's version check raised a ``TypeError`` before the command could run. The version check now handles a missing version gracefully instead of failing. Azure CLI 2.88 also fixes the underlying metadata issue, so upgrading the CLI remains the recommended long-term resolution.

2.2.1
++++++
Fixing a command injection vulnerability (MSRC 115198 / VULN-185362). Source VM tag values copied via ``--copy-tags`` could contain shell metacharacters that, on Windows, were interpreted by ``cmd.exe`` and executed as arbitrary commands on the operator's workstation. Tag keys and values are now validated and quoted before being interpolated into the ``az`` command, and ``_call_az_command`` quotes every argument so ``cmd.exe`` treats shell metacharacters as literal text. Minimum fixed version: 2.2.1.

2.2.0
++++++
Adding `--tags` parameter to `vm repair create` and `vm repair repair-and-restore` commands to allow users to tag the repair VM for organizational requirements
Adding `--copy-tags` parameter to `vm repair create` and `vm repair repair-and-restore` commands to allow users to copy tags from the source VM to the repair VM
Adding `--size` parameter to `vm repair create` and `vm repair repair-and-restore` commands to allow users to specify the size of the repair VM
Changing the default to only create a public IP when `--associate-public-ip` flag is set
Updating Linux image list for new versions and removing EoL versions
TODO: update public docs after release to match new behaviors
TODO: remove `--yes` parameter in future release after users have adapted to new behavior

2.1.3
++++++
Fixing an issue with repair-and-restore related to the change to python3.13
Fixing an unreported issue with restore only sending the disk name instead of full ID, which works up until az-cli 2.81
linting/flake8 fixes
Removing logging of user/pass of repair VM

2.1.2
++++++
Added images available for --distro flag to include current distributions, will remove EoL versions in future releases
Fixing a logic bug to allow V2 linux detection to work properly, and with Arm64
Disabled trusted launch for Arm64

2.1.1
++++++
Updated README file for `vm repair` extension.

2.1.0
++++++
Added new parameter `--os-disk-type` to `vm repair create` to let users specify the repair vm's os disk storage account type.

2.0.3
++++++
Added new long parameter functionality in `vm repair run` cmd `parameters` parameter. When using the prefix `++`, the entire key=value string will be sent to the running script, not just the value.


2.0.2
++++++
Updated parameter descriptions and examples for `az vm repair create`.

2.0.1
++++++
Fixed 2 Unbound variable bugs in `vm repair create` and improved the code documentation.

2.0.0
++++++
Changed default VM image to 2022-datacenter-smalldisk for better default security.

1.1.1
++++++
Migrated VM Repair off of the `msrestazure` API to `azure.core` and `azure.mgmt` APIs.
Fixed a bug with `--associate-public-ip` where it was always creating a public IP. Now a private IP will be used if `--associate-public-ip` is not specified.

1.1.0
++++++
Added script for GT fixit button.
Added support for `--disable-trusted-launch` flag parameter to set security type to `Standard` on the repair VM no matter what the source VM has.

1.0.10
++++++
Added breaking change warning for the default image for Windows source VMs if the source VM image is not found in `az vm repair create`. It will change from a 2016 image to 2022 in November 2024.

1.0.9
++++++
Fixed and updated several vm-repair tests for better coverage.
Removed and updated broken image aliases pointing at images that no longer existed.
Add `--encrypt-recovery-key` string parameter to `vm repair create` to use recovery key provided by the user to unlock the disk for a confidential VM.

1.0.8
++++++
SELFHELP telemetry added as initiator. Extra parameters is introduced at the backend to capture the telemetry data.

1.0.7
++++++
az command adjustment

1.0.6
++++++
Add CLI update wait for ASG to wait for the operation done as the async 2rd operation will cancel the 1st call.

1.0.5
++++++
Bug fix ASG is not added properly when reset the nic
Add ASG if exist when nic is reset

1.0.4
++++++
Logging improvements and script fixing

1.0.3
++++++
Bug fix the win-nest specific SKU issue

1.0.2
++++++
Bug fix for repo null string check so its set to main correctly
Add more logging to capture issues

1.0.1
++++++
Fix bug in win-run-driver.ps1 for 1.0.0b1.

1.0.0b1
++++++
Fix bug in win-run-driver.ps1 default values for invoking run command through az vm repair run.

0.5.9
++++++
Adding default values in win-run-driver.ps1 script for repo_fork and branch_name.

0.5.8
++++++
Fix az vm repair run --preview parameter to take in fork and branch name of User's repository.

0.5.7
++++++
Remove VM-repair SUSE image check

0.5.6
++++++
Renaming the Public IP resource.
Fix the name of the resource, previously the name was always "yes". Now it follows the format repair-<VM>_PublicIP

0.5.5
++++++
Adding ARM64 support.
Fix for telemetry for repair-and-restore command.
Repair VM fix for gen1 VM attaching disk on SCSI controller, preventing nested VM from booting (by Ryan McCallum)

0.5.4
++++++
Adding repair-and-restore command to create a one command flow for vm-repair with fstab scripts.

0.5.3
++++++
Removing check for EncryptionSettingsCollection.enabled is string 'false'.

0.5.2
++++++
Fix bug in _fetch_encryption_settings, add check for EncryptionSettingsCollection.enabled is false.

0.5.1
++++++
Updated exsiting privateIpAddress field to privateIPAddress and privateIpAllocationMethod to privateIPAllocationMethod.

0.5.0
++++++
Support for hosting repair vm in existing resource group and fixing existing resource group logic

0.5.0
++++++
Support for hosting repair vm in existing resource group and fixing existing resource group logic

0.4.10
++++++
Support for hosting repair vm in existing resource group and fixing existing resource group logic

0.4.9
++++++
Fix for encrypted vm's auto unlock feature

0.4.8
++++++
Fix for encrypted vm's and fixing test cases

0.4.7
++++++
Setting subscription account for reset-nic

0.4.6
++++++
Updating the fetch_repair_vm to use the small letters in the query instead of capital letters

0.4.5
++++++
Improve az vm repair reset-nic command to use subnet list available ips command

0.4.4
++++++
Add az vm repair reset-nic command

0.4.3
++++++
Adding a new distro option for creating the recovery VM, adding the detect for gen2 Linux machine and create a gen2 recovery VM

0.4.2
++++++
Linux only: Fixing duplicated UUID issue. Data disk gets attached only after VM got created.

0.4.1
++++++
Fixing bug in preview parameter

0.4.0
++++++
Fixing issue in disk copy, removing floating point in disk name.

0.3.9
++++++
Add support for preview flag and fix Gen2 bug

0.3.8
++++++
Add support for optional public IP

0.3.6
++++++
Add support for ALAR2 which requires cloud-init script to prepare the recovery VM with a
build environment for Rust.

0.3.5
++++++

Add support for nested VMs
