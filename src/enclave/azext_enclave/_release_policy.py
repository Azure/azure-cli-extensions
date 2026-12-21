# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Build and write Azure Key Vault secure key release policy templates for enclave images."""

import json
from pathlib import Path
from typing import Mapping, Optional, Union

from azure.cli.core.util import user_confirmation

from ._isolation import IsolationType


def release_policy(isolation_type: IsolationType, measurement: str, debug: bool = False) -> dict:
    """Release only to a non-migratable enclave at VMPL 0 with this launch measurement.

    Debug enclaves are denied unless debug is set; a debug policy must never be applied to a production key.
    The key owner replaces the <MAA_URL> authority with their attestation provider URL before applying it.
    """
    if isolation_type != IsolationType.SNP:
        raise ValueError('Release policy templates are not supported for isolation type: {}'.format(isolation_type))
    claims = [
        ('x-ms-attestation-type', 'sevsnpvm'),
        ('x-ms-sevsnpvm-is-debuggable', debug),
        ('x-ms-sevsnpvm-migration-allowed', False),
        ('x-ms-sevsnpvm-vmpl', 0),
        # Attestation tokens report the measurement in lowercase hex.
        ('x-ms-sevsnpvm-launchmeasurement', measurement.lower()),
    ]
    return {'version': '1.0.0', 'anyOf': [{
        'authority': '<MAA_URL>',
        'allOf': [{'claim': claim, 'equals': value} for claim, value in claims],
    }]}


def resolve_policy_file(output: Path, release_policy_file: Optional[str],
                        protected: Mapping[str, Optional[Union[str, Path]]], force: bool, yes: bool) -> Path:
    """Choose the policy path and reject unsafe or unconfirmed replacements before the build starts.

    protected maps a label to each path the policy must never replace, such as the output image and build inputs;
    a protected directory also covers every file inside it.
    """
    if release_policy_file is None:
        # Next to the image; the build creates the output directory if needed.
        policy_file = output.with_name(output.stem + '.policy.json')
    else:
        policy_file = Path(release_policy_file).expanduser()
        if not policy_file.parent.is_dir():
            raise ValueError('Release policy directory does not exist: {}'.format(policy_file.parent))
    # Even --force --yes must not replace the image or a build input, including the packaged defaults.
    policy_path = policy_file.resolve()
    for label, path in protected.items():
        if path is None:
            continue
        protected_path = Path(path).expanduser().resolve()
        if policy_path == protected_path or (protected_path.is_dir() and protected_path in policy_path.parents):
            raise ValueError('Release policy file must not overwrite the {}: {}'.format(label, policy_file))
    if policy_file.exists():
        if not force:
            raise ValueError('Release policy file already exists: {}. Use --force to replace it'.format(policy_file))
        user_confirmation('Replace the existing release policy at {} after a successful build?'.format(policy_file),
                          yes)
    return policy_file


def write_release_policy(policy_file: Path, policy: dict, force: bool) -> str:
    """Write a release policy template and return its absolute path."""
    with policy_file.open('w' if force else 'x', encoding='utf-8') as stream:
        json.dump(policy, stream, indent=2)
        stream.write('\n')
    return str(policy_file.resolve())
