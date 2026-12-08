# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import os
from pathlib import Path
import subprocess

import pytest


@pytest.mark.skipif(os.name == 'nt', reason='Exercises the packaged Linux unlock script in Bash')
@pytest.mark.parametrize('manager,expected', [('apt', 'apt-get'), ('zypper', 'zypper'), ('yum', 'yum')])
def test_missing_other_package_managers_do_not_make_unlock_stderr_nonempty(tmp_path, manager, expected):
    script = Path(__file__).parents[2] / 'scripts' / 'linux-mount-encrypted-disk.sh'
    function = 'install_required_packages()\n' + script.read_text().split(
        'install_required_packages()\n', 1)[1].split('\nsetlog\n', 1)[0]
    for name in {manager, expected, 'date', 'which'}:
        executable = tmp_path / name
        if name == 'date':
            body = 'printf "test-date\\n"\n'
        elif name == 'which':
            body = 'printf "which: no %s in test PATH\\n" "$1" >&2\nexit 1\n'
        else:
            body = 'printf "%s\\n" "${0##*/}" >> "$PACKAGE_CALLS"\n'
        executable.write_text('#!/bin/bash\n' + body)
        executable.chmod(0o700)
    calls = tmp_path / 'calls'
    result = subprocess.run(
        ['/bin/bash', '-c', function + '\ninstall_required_packages\n'],
        env={'PATH': str(tmp_path), 'logpath': str(tmp_path), 'logfile': 'unlock.log',
             'PACKAGE_CALLS': str(calls)},
        capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ''
    assert calls.read_text().splitlines() == [expected]
