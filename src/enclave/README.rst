Azure CLI Enclave Extension
===========================

``az enclave`` manages local SNP enclave VMs using OpenVMM. The intended workflow
lets you generate launch artifacts with ``az enclave create`` or bring your own
compatible IGVM. Enclave is not yet a general-purpose image launcher.

Initial set up for development environment
------------------------------------------

Use Azure Linux 3.0 L1 with a compatible kernel exposing ``/dev/mshv``.
Have Python 3.12 with pip/venv, git, and sudo. Make sure this repo has been cloned locally.

Run the developer bootstrap as your normal user, adjusting the paths if needed::

    export ENCLAVE_REPO="$HOME/azure-cli-extensions"
    export ENCLAVE_VENV="$HOME/.venvs/enclave-dev"
    bash "$ENCLAVE_REPO/src/enclave/scripts/bootstrap-dev.sh"
    source "$ENCLAVE_VENV/activate-enclave.sh"

``bootstrap-dev.sh`` creates a virtual environment, configures azdev with isolated
Azure CLI directories, and installs Enclave in editable mode with its Python
dependencies. Register the same editable extension in root's separate CLI
configuration once::

    sudo env AZURE_CONFIG_DIR=/root/.azure-enclave \
        AZURE_EXTENSION_DIR="$AZURE_EXTENSION_DIR" \
        "$ENCLAVE_VENV/bin/az" config set \
        extension.dev_sources="$ENCLAVE_REPO/src/enclave"

Always use the virtual environment's absolute ``az`` path under sudo, not
plain ``sudo az``. This runs your checkout and dependencies as root: use
trusted code in directories not writable by untrusted users.

Why separate setup? ``setup.py`` installs Python runtime dependencies with the extension.
``az enclave setup`` handles privileged host dependencies, not its own installation.
Keeping them separate avoids changing your Python environment as root.

Reactivating development environment
------------------------------------

In a new terminal or SSH session, restore the same paths and activate the
existing environment; no bootstrap or package installation is needed::

    export ENCLAVE_VENV="$HOME/.venvs/enclave-dev"
    source "$ENCLAVE_VENV/activate-enclave.sh"

Source edits take effect on the next CLI invocation. If dependencies or
packaging metadata change, stop managed instances before rerunning bootstrap.
Do not remove or update their environment/checkout while they are running.
Existing environments created without the bootstrap need one bootstrap run
to generate ``activate-enclave.sh``.

Testing extension using a wheel (.whl)
--------------------------------------

Install a trusted Enclave wheel to use or test a packaged version of the
extension. The target host does not need a development venv, azdev or a
source checkout. This tests the packaged artifact rather than editable
source.

On the development machine, activate the venv and build the extension. The resulting ``.whl`` is written to ``dist/`` under the directory where you run the build
command::

    export ENCLAVE_REPO="$HOME/azure-cli-extensions"
    export ENCLAVE_VENV="$HOME/.venvs/enclave-dev"

    bash "$ENCLAVE_REPO/src/enclave/scripts/bootstrap-dev.sh"

    source "$ENCLAVE_VENV/activate-enclave.sh"

    azdev extension build enclave

*Note: If the development venv is
already set up and its dependencies have not changed, skip the bootstrap command
and run only activate-enclave.sh.*

Copy the ``.whl`` to the target host. If you want to test the wheel on the same machine instead,
run below commands to deactivate the venv and unset variables configured during initial setup::

    deactivate
    unset AZURE_CONFIG_DIR AZURE_EXTENSION_DIR

Alternatively, start a new shell before installing the wheel. Deactivation
alone leaves these variables pointing to the
development environment, so the normal-user installation would still go there.
Make sure to use the standard system-installed ``az`` when testing the wheel,
not ``$ENCLAVE_VENV/bin/az``.

Install Azure CLI
system-wide on Azure Linux using tdnf::

    sudo tdnf install ca-certificates
    sudo tdnf install azure-cli
    hash -r

This installs the standard ``az`` command for normal-user and sudo use;
it does not modify the development venv. See the
`Azure CLI installation instructions for Azure Linux
<https://learn.microsoft.com/cli/azure/install-azure-cli-linux?view=azure-cli-latest&pivots=tdnf>`_
for details.

Verify that both invocations select the intended standard CLI installation::

    az --version
    sudo az --version

Install the wheel separately for your normal user and root, adjusting ``ENCLAVE_WHEEL`` to match the artifact you copied::

    export ENCLAVE_WHEEL="$HOME/dist/enclave-0.1.0-py3-none-any.whl"

    az extension add --source "$ENCLAVE_WHEEL"
    sudo az extension add --source "$ENCLAVE_WHEEL"

    az enclave --help
    sudo az enclave --help

The normal-user installation supports image creation and attestation collateral; root's installation
supports setup, launch and destroy. If the extension is already installed, stop any
managed instances before replacing it and use ``--upgrade`` with the
extension installation commands.

Extension commands
------------------

The examples below assume the wheel is installed for your normal user and root
as described above, using the standard ``az`` commands outside the development environment.

Setup
~~~~~

Validate Azure Linux 3.0 and ``/dev/mshv``, install
``openvmm-0.2.0-2.azl3`` if absent, and verify its RPM version and integrity::

    sudo az enclave setup

.. list-table::
   :header-rows: 1
   :widths: 25 12 63

   * - Parameter
     - Required
     - Description and default
   * - ``--yes``, ``-y``
     - No
     - Approve installation of the supported OpenVMM package without prompting. Disabled by default.

Create
~~~~~~

Build an IGVM using the packaged dependency archive and init script, and a
required caller-supplied application. No application is packaged with the
extension. Run as your normal user on Linux L1
with GNU cpio and gzip installed::

    az enclave create \
        --application "$HOME/path/to/my-app" \
        --output-file "$HOME/images/enclave.igvm"

.. list-table::
   :header-rows: 1
   :widths: 25 12 63

   * - Parameter
     - Required
     - Description and default
   * - ``--output-file``
     - Yes
     - Destination IGVM filename. Existing files are rejected unless ``--force`` is used.
   * - ``--application``
     - Yes
     - Prebuilt static x86-64 ELF binary installed as ``/bin/enclave_app``. Must be supplied by the caller.
   * - ``--memory-mib``
     - No
     - Guest memory in whole MiB (minimum 160 MiB). Overrides the IGVM recipe's ``memory_page_count`` before generation.
       If omitted, the bundled recipe's existing memory size is used.
   * - ``--dependency-bundle``
     - No
     - Trusted tar/tar.gz archive or bundle directory. Defaults to the packaged dependency archive.
   * - ``--app-cmd-line``
     - No
     - Application executable and arguments, without a leading ``exec``. Preserves default guest initialization.
       Defaults to ``/bin/enclave_app serve-vsock 4050``. Cannot be combined with ``--init-script``.
   * - ``--init-script``
     - No
     - Complete guest startup script with a shebang and LF line endings. Defaults to the packaged init.
       Cannot be combined with ``--app-cmd-line``.
   * - ``--workspace``
     - No
     - Parent directory for private build files, with enough space and execution support.
       Defaults to the system temporary directory, honoring ``TMPDIR``.
   * - ``--signing-key``
     - No
     - Unencrypted PEM ECDSA P-384 private key for SNP ID-block signing. Requires OpenSSL; no signing by default.
   * - ``--release-policy-file``
     - No
     - Path for the key release policy template (see below). Defaults to the output name with a ``.policy.json``
       extension, for example ``approved.policy.json`` for ``approved.igvm``. Existing files are rejected unless
       ``--force`` is used, and it can never be the output image or the application, init script, signing key or
       dependency bundle file, including the packaged defaults.
   * - ``--keep-intermediates``
     - No
     - Retain the private build directory and stage logs after success. Disabled by default.
   * - ``--force``
     - No
     - Replace an existing output image and release policy after a successful build, with confirmation.
       Disabled by default.
   * - ``--yes``, ``-y``
     - No
     - Skip the ``--force`` replacement confirmation. Disabled by default.
   * - ``--verbose``
     - No
     - Show build-stage progress without enabling guest debugging. Disabled by default.
   * - ``--debug``
     - No
     - Enable diagnostic logging and SNP guest debugging. Disabled by default; do not use for production images.

Failed or interrupted builds automatically retain their private build directory
and stage logs and report the path for debugging. Successful builds normally
delete temporary files and stage logs.
Cleanup failures report any remaining paths so they can be inspected and removed;
if cleanup fails after publication, the completed output image remains.

The packaged inputs are under ``azext_enclave/dependencies/``:

* ``dependencies.tar.gz``: the trusted ``measured-pcie-v1`` bundle containing
  the kernel, base initrd, SNP boot shim, ``igvmfilegen``, guest manifest,
  and artifact hashes.
* ``initramfs/enclave-init``: the default guest startup script, which starts
  the application on guest vsock port 4050.

Guest debugging is disabled by default, regardless of the bundle's setting.
``--debug`` also shows intermediate paths.

Create also writes a Key Vault key release policy template next to the image,
for example ``approved.policy.json`` for ``approved.igvm``, and returns its path
as ``releasePolicy``. The policy releases the key only to this image, running as
a non-migratable SNP enclave at VMPL 0, and denies debug enclaves. Copy it to the key owner's
machine, replace ``<MAA_URL>`` with your attestation provider URL, and use it as
the release policy when you create or update an exportable key. See
`Secure Key Release <https://learn.microsoft.com/azure/confidential-computing/concept-skr-attestation>`_.
For ``--debug`` images the policy allows the debug enclave instead, for testing
only; never apply it to a production key.

Launch
~~~~~~

Create and resume a VM from the IGVM supplied with ``--igvm``. This can be create's
output or your own compatible IGVM. Launch reads the guest memory size directly from
that IGVM and configures OpenVMM with the matching allocation. Run as root on L1,
using an optional name prefix. Set ``IGVM`` to your image::

    export IGVM="$HOME/images/enclave.igvm"
    sudo az enclave launch --name-prefix demo --igvm "$IGVM"

.. list-table::
   :header-rows: 1
   :widths: 25 12 63

   * - Parameter
     - Required
     - Description and default
   * - ``--igvm``
     - Yes
     - Path to an existing compatible SNP enclave image.
   * - ``--name-prefix``
     - No
     - Prefix of 1-24 ASCII letters, digits, underscores or hyphens, starting with a letter or digit.
       Defaults to ``enclave``; launch appends a fresh GUID.
   * - ``--openvmm``
     - No
     - OpenVMM executable path or command name. Defaults to ``openvmm`` on ``PATH``.
   * - ``--timeout``
     - No
     - Startup timeout in seconds. Defaults to 120.
   * - ``--force``
     - No
     - Destroy the managed instance blocking launch, archive its logs, and retry once, with confirmation.
       Disabled by default.
   * - ``--yes``, ``-y``
     - No
     - Skip the ``--force`` replacement confirmation. Disabled by default.
   * - ``--allow-untested-runtime``
     - No
     - Skip the supported runtime package check. Disabled by default; for testing only.
       You must ensure runtime compatibility.

Launch returns the immutable full name, for example
``demo-01234567-89ab-4cde-8fab-0123456789ab``. All subsequent commands require
the exact full name, never a prefix.

Currently, only one Enclave-managed enclave may be active on an L1, even with
different names. Without replacement, the existing runtime must stop before
another launch can succeed.

Destroy
~~~~~~~

Stop the VM and OpenVMM, wait for log writers to exit, archive logs, and remove
instance data. Run on the same L1 host::

    sudo az enclave destroy --name "$ENCLAVE_NAME"

.. list-table::
   :header-rows: 1
   :widths: 25 12 63

   * - Parameter
     - Required
     - Description and default
   * - ``--name``, ``-n``
     - Yes
     - Exact full ``<prefix>-<guid>`` name returned by launch. Prefixes are not resolved.
   * - ``--timeout``
     - No
     - Shutdown RPC timeout in seconds. Defaults to 30; cleanup has additional bounded grace periods.
   * - ``--discard-logs``
     - No
     - Discard this instance's unarchived logs instead of archiving them. Disabled by default.
       Existing archives are unchanged.

By default only ``com1.log``, ``openvmm.log`` and ``supervisor.log`` are copied
to ``/var/log/enclave/<full-name>/``.

Failed destruction is not confirmation that the VM stopped; inspect the
reported status, error and paths.

After the instance's OpenVMM and supervisor exit, a new instance can be launched
with a fresh generated name. The host-wide guard remains held while either
process lives.

Always destroy test instances before leaving the shell: leaving the shell does
not stop them, and a host reboot does not automatically restart them.

Get collateral
~~~~~~~~~~~~~~

Build the `Microsoft Azure Attestation (MAA)
<https://learn.microsoft.com/azure/attestation/overview>`_ request body for an
AMD SEV-SNP attestation report returned by your enclave application. Run as
your normal user on L1::

    az enclave get-collateral --report-file report.bin --runtime-data-file runtime.json

The command does not call MAA; MAA verifies the report. It gets AMD's certificate
chain (VCEK, ASK and ARK) for the report from the Azure host's THIM service, or
from the AMD Key Distribution Service (KDS) at ``kdsintf.amd.com`` if THIM is
unavailable.

The output file holds the request body: the report, the PEM VCEK, ASK and ARK
chain, and the JSON runtime data if supplied. The command returns the file's path
and the certificate source (``thim`` or ``kds``).

.. list-table::
   :header-rows: 1
   :widths: 25 12 63

   * - Parameter
     - Required
     - Description and default
   * - ``--report-file``
     - Yes
     - Raw 1184-byte SNP attestation report, version 2 or later. AMD KDS needs version 3 or later.
   * - ``--output-file``
     - No
     - Destination for the MAA request body. Defaults to ``maa-request.json`` in the current directory.
       Existing files are rejected unless ``--force`` is used.
   * - ``--runtime-data-file``
     - No
     - JSON file your enclave returned with the report, such as a nonce and a public key. The command
       adds it to the request body as JSON runtime data. No runtime data by default.
   * - ``--force``
     - No
     - Replace an existing output file. Disabled by default.

Processes and connections
-------------------------

The launching CLI starts a detached Python supervisor, which starts OpenVMM
as its child. Both outlive the CLI command::

    az enclave launch / destroy -- gRPC via rpc.sock --> OpenVMM
    separate guest client ----- CONNECT via vsock.sock --> guest app, port 4050
    supervisor <------------ COM1 via serial.sock ---- OpenVMM
        |
        +-- owns and reaps the OpenVMM child

These are three separate local Unix-socket connections:

* ``rpc.sock`` carries management RPCs, not application requests. Closing
  the CLI's gRPC channel does not stop OpenVMM.
* ``vsock.sock`` is OpenVMM's guest relay for a separate client to communicate
  with the guest application.
* ``serial.sock`` is the supervisor's listener for OpenVMM's COM1 connection.
  The supervisor writes guest serial output to ``com1.log`` and directs
  OpenVMM stdout/stderr to ``openvmm.log``. Its own output goes to
  ``supervisor.log``.

A host-wide lock permits only one Enclave-managed runtime. Its descriptor is
inherited by the supervisor and OpenVMM, so the lock remains held while
either process survives the CLI. A separate per-instance lock prevents
concurrent commands from managing the same instance.

View launch records
--------------------

Launch saves instance records and logs. Enclave requires root-owned state directories with mode
``0700`` under the fixed root. Your normal user cannot
enter these directories; use sudo to read the records directly without
changing directories::

    sudo python3 -m json.tool \
        "/var/lib/enclave/instances/$ENCLAVE_NAME/instance.json"

Inspect instance records before destruction. Successful destroy removes the
instance directory and archives only the three runtime logs under
``/var/log/enclave/<full-name>/``, unless ``--discard-logs`` was selected.
