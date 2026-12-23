# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------
"""Register host setup, image creation, and local lifecycle arguments."""


def load_arguments(self, _):
    """Attach command-specific setup, build, and lifecycle options to the command loader."""
    with self.argument_context('enclave setup') as context:
        context.argument('yes', options_list=['--yes', '-y'], action='store_true',
                         help='Approve installation of the supported OpenVMM package without prompting.')
    with self.argument_context('enclave create') as context:
        context.argument('dependency_bundle', required=False,
                         help='Path to a trusted compatible dependency bundle (tar/tar.gz or directory). '
                              'Defaults to the packaged bundle.')
        context.argument('application', required=True,
                         help='Path to a prebuilt static x86-64 ELF application. '
                              'Use --app-cmd-line or --init-script to customize how it starts.')
        context.argument('app_cmd_line', required=False,
                         help='Application executable and arguments to run after default guest initialization. '
                              'Supply the complete command, for example "/bin/enclave_app worker", '
                              'without a leading "exec"; the script supplies it so the executable replaces '
                              'the init shell as PID 1. For other startup logic, '
                              'use --init-script instead. '
                              'This will change the image measurement, so any release policy based on it needs updating. '
                              'Defaults to /bin/enclave_app serve-vsock 4050. '
                              'Cannot be combined with --init-script; shell content is not validated.')
        context.argument('init_script', required=False,
                         help='Path to a guest startup script with a shebang and LF line endings. '
                              'Replaces the entire default script; the application is installed at /bin/enclave_app. '
                              'Cannot be combined with --app-cmd-line.')
        context.argument('workspace', required=False,
                         help='Parent directory for temporary build files; defaults to the system temporary location '
                              '(honoring TMPDIR). Needs space and execution support.')
        context.argument('output_file', options_list=['--output-file'], required=True,
                         help='Destination IGVM filename. Use --force to replace an existing image')
        context.argument('memory_mib', options_list=['--memory-mib'], type=int, default=None,
                         help='Guest memory in whole MiB (minimum 160 MiB). Overrides the IGVM recipe; launch reads this layout from the IGVM.')
        context.argument('signing_key',
                         help='Optional unencrypted PEM ECDSA P-384 private key for SNP ID-block signing.')
        context.argument('release_policy_file',
                         help='Path for the Key Vault key release policy template. Defaults to the output path '
                              'with a .policy.json extension, for example approved.policy.json. '
                              'Use --force to replace an existing file.')
        context.argument('keep_intermediates', action='store_true',
                         help='Keep the private build directory and stage logs on success. '
                              'Failures retain them automatically; the retained path is reported.')
        context.argument('force', action='store_true',
                         help='Replace an existing output image and release policy after a successful build.')
        context.argument('yes', options_list=['--yes', '-y'], action='store_true',
                         help='Approve --force replacement without prompting.')
    for command in ('enclave launch', 'enclave destroy'):
        with self.argument_context(command) as context:
            context.argument('timeout', type=float, help='Operation timeout in seconds.')
    with self.argument_context('enclave launch') as context:
        context.argument('force', action='store_true',
                         help='Destroy the running instance on the host (if it exists), archive its logs, and retry once.')
        context.argument('yes', options_list=['--yes', '-y'], action='store_true',
                         help='Approve --force replacement without prompting.')
        context.argument('name_prefix',
                         help='Optional name prefix (default: enclave): 1-24 ASCII letters, digits, underscores '
                              'or hyphens, starting with a letter or digit. Launch appends a unique GUID.')
        context.argument('igvm', required=True, help='Path to an existing compatible SNP enclave image (IGVM).')
        context.argument('openvmm', help='OpenVMM executable path or command name.')
        context.argument('allow_untested_runtime', action='store_true',
                         help='Skip the supported runtime package check. For testing only; '
                              'you must ensure the runtime is compatible.')
    with self.argument_context('enclave destroy') as context:
        context.argument('name', options_list=['--name', '-n'], required=True,
                         help='Full immutable `<prefix>-<guid>` name returned by launch. Prefixes are not resolved.')
        context.argument('discard_logs', action='store_true',
                         help='Discard this run\'s unarchived logs instead of retaining them.')
    with self.argument_context('enclave get-collateral') as context:
        context.argument('report_file', required=True,
                         help='Path to the raw 1184-byte AMD SEV-SNP attestation report (version 2 or later).')
        context.argument('output_file', options_list=['--output-file'],
                         help='Destination for the MAA request body. Defaults to maa-request.json in the current '
                              'directory. Use --force to replace an existing file.')
        context.argument('runtime_data_file',
                         help='Path to the JSON file your enclave returned with the report, such as a nonce and a '
                              'public key. Added to the request body as JSON runtime data.')
        context.argument('force', action='store_true', help='Replace an existing output file.')
