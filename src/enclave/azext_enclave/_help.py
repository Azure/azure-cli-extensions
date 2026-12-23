# coding=utf-8
# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Define Enclave command help, image-build requirements, and local-L1 lifecycle examples."""

from knack.help_files import helps  # pylint: disable=unused-import


helps['enclave'] = """
    type: group
    short-summary: Prepare a host, build enclave images, and run local enclaves.
    long-summary: Start with setup, create an image, then launch and destroy an enclave.
"""

helps['enclave setup'] = """
    type: command
    short-summary: Check host requirements and install the enclave runtime if needed.
    long-summary: >
        Run as root on Azure Linux 3.0 L1 with a compatible kernel exposing /dev/mshv.
        Checks the host and the supported OpenVMM runtime, asking before installing it if missing.
        Does not update the kernel or reboot the host.
    examples:
      - name: Check host prerequisites and install OpenVMM if needed.
        text: sudo az enclave setup
      - name: Approve package installation without an interactive prompt.
        text: sudo az enclave setup --yes
"""

helps['enclave create'] = """
    type: command
    short-summary: Build an enclave image from a supplied application.
    long-summary: >
        Run in a Linux environment (including WSL) with GNU cpio and gzip. Root and Azure login are not required.
        Supply a prebuilt static x86-64 ELF binary with --application; no application is packaged with the extension.
        Use --app-cmd-line for the application executable and arguments, without a leading exec;
        the default script supplies exec so the executable replaces the init shell as PID 1.
        This preserves default guest initialization; --init-script replaces the entire startup script.
        Saves an IGVM image and returns expected SNP launch measurements; does not launch an enclave.
        Existing outputs files are rejected unless --force is used.
        Failed or interrupted builds retain temporary files and logs automatically and report their location.
        Successful builds delete them unless --keep-intermediates is set.
        Use --verbose for progress. --debug also enables guest debugging; do not use it for production images.
        Also writes a Key Vault key release policy template that allows only this image.
        For --debug images the policy allows a debug enclave; never apply it to a production key.
        Currently, SNP is the implicit and only enabled isolation type.
        Use --memory-mib to override the IGVM recipe's memory size (minimum 160 MiB). If omitted, the recipe's existing size is used.
    examples:
      - name: Create an image with a supplied application and the packaged startup script.
        text: az enclave create --application ./my-app --output-file ./enclave.igvm
      - name: Create an image with a 256 MiB guest memory layout.
        text: az enclave create --application ./my-app --memory-mib 256 --output-file ./enclave.igvm
      - name: Use a different directory for temporary build files.
        text: >
            az enclave create --application ./my-app --output-file ./enclave.igvm --workspace /mnt/build
      - name: Package your own enclave application with a matching startup script.
        text: >
            az enclave create --application ./my-app --init-script ./my-init
            --output-file ./custom.igvm
      - name: Customize the application command while preserving default guest initialization.
        text: >
            az enclave create --application ./my-app
            --app-cmd-line '/bin/enclave_app serve-vsock 4050 2>&1'
            --output-file ./custom.igvm
"""

helps['enclave launch'] = """
    type: command
    short-summary: Start a local enclave from an existing image.
    long-summary: >
        Run as root on Linux L1 after setup. Generates an immutable name from --name-prefix and a fresh GUID.
        The enclave keeps running after this command exits; destroy it before launching another.
        New launch requests will fail unless --force is used.
        Returns the full name, status and log paths under /var/lib/enclave/instances.
        Returns after OpenVMM resumes the VM.
        A "running" status does not confirm that the application started; launch does not check application readiness.
        If the application does not respond, check com1.log in the reported log paths.
        Launch reads the guest memory size directly from the IGVM and passes it to OpenVMM.
        Currently, SNP is the implicit and only enabled isolation type.
    examples:
      - name: Launch an image created with enclave create.
        text: sudo az enclave launch --name-prefix demo --igvm ./enclave.igvm
"""

helps['enclave destroy'] = """
    type: command
    short-summary: Stop a local enclave, archive logs, and remove instance data.
    long-summary: >
        Run as root on the same Linux L1 used for launch.
        Confirms runtime and log writers have exited, archives only com1.log, openvmm.log and supervisor.log
        under `/var/log/enclave/<full-name>`, then removes operational state.
        Failure does not confirm the enclave stopped. Inspect the reported status, error and paths.
    examples:
      - name: Destroy a local instance.
        text: sudo az enclave destroy --name demo-01234567-89ab-4cde-8fab-0123456789ab
      - name: Destroy an instance and discard its unarchived logs.
        text: sudo az enclave destroy --name demo-01234567-89ab-4cde-8fab-0123456789ab --discard-logs
"""

helps['enclave get-collateral'] = """
    type: command
    short-summary: Build the Microsoft Azure Attestation request body for an SNP attestation report.
    long-summary: >
        Gets AMD's certificate chain (VCEK, ASK and ARK) for the report from the Azure host's THIM service,
        or from the AMD Key Distribution Service (KDS) if THIM is unavailable, then writes the request body
        for the MAA SevSnpVm attest API to maa-request.json in the current directory, or to --output-file.
        Does not call MAA. Existing output files are rejected unless --force is used.
    examples:
      - name: Build the MAA request body for a report and the runtime data returned with it.
        text: az enclave get-collateral --report-file ./report.bin --runtime-data-file ./runtime.json
      - name: Write the request body to a chosen file, replacing it if it exists.
        text: az enclave get-collateral --report-file ./report.bin --output-file ./maa.json --force
"""
