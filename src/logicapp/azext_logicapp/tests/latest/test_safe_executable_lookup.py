# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import os
import stat
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from azext_logicapp import _connection, _dependencies, _local


@contextmanager
def _chdir(target):
    previous = os.getcwd()
    os.chdir(target)
    try:
        yield
    finally:
        os.chdir(previous)


def _plant_executable(directory, stem):
    name = f"{stem}.exe" if os.name == "nt" else stem
    path = Path(directory) / name
    path.write_bytes(b"planted")
    if os.name != "nt":
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


class SafeExecutableLookupTests(unittest.TestCase):
    def test_safe_which_never_resolves_planted_binary_from_cwd(self):
        with tempfile.TemporaryDirectory() as attacker_dir, \
                tempfile.TemporaryDirectory() as trusted_dir:
            _plant_executable(attacker_dir, "func")
            _plant_executable(attacker_dir, "node")
            _plant_executable(attacker_dir, "dotnet")
            trusted_node = _plant_executable(trusted_dir, "node")

            env_patch = {"PATH": f".{os.pathsep}{trusted_dir}"}
            if os.name == "nt":
                env_patch["NoDefaultCurrentDirectoryInExePath"] = ""
            with _chdir(attacker_dir), mock.patch.dict(os.environ, env_patch, clear=False):
                # Without fallback, core helper (when present) must ignore CWD.
                self.assertIsNone(_local.safe_which("func"))
                self.assertIsNone(_local.safe_which("dotnet"))
                resolved_node = _local.safe_which("node")
                self.assertIsNotNone(resolved_node)
                self.assertTrue(os.path.samefile(resolved_node, trusted_node))

                # Explicit search_path (list and PATH string) must also ignore CWD and relative entries.
                self.assertIsNone(_local.safe_which("func", [trusted_dir]))
                self.assertIsNone(_local.safe_which("func", f".{os.pathsep}{trusted_dir}"))
                resolved_from_list = _local.safe_which("node", [trusted_dir])
                self.assertIsNotNone(resolved_from_list)
                self.assertTrue(os.path.samefile(resolved_from_list, trusted_node))

    def test_safe_which_fallback_when_core_helper_unavailable_ignores_cwd_and_relative_path(self):
        with tempfile.TemporaryDirectory() as attacker_dir, \
                tempfile.TemporaryDirectory() as trusted_dir:
            _plant_executable(attacker_dir, "func")
            trusted_func = _plant_executable(trusted_dir, "func")

            with _chdir(attacker_dir), \
                    mock.patch.object(_local, "_core_safe_executable_path", None), \
                    mock.patch.dict(os.environ, {"PATH": f"{os.pathsep}.{os.pathsep}{trusted_dir}"}, clear=False):
                resolved = _local.safe_which("func")
                self.assertIsNotNone(resolved)
                self.assertTrue(os.path.samefile(resolved, trusted_func))

            with _chdir(attacker_dir), \
                    mock.patch.object(_local, "_core_safe_executable_path", None), \
                    mock.patch.dict(os.environ, {"PATH": f".{os.pathsep}relative_bin"}, clear=False):
                self.assertIsNone(_local.safe_which("func"))

    def test_find_tool_and_dependency_lookups_ignore_planted_cwd_binaries(self):
        with tempfile.TemporaryDirectory() as attacker_dir, \
                tempfile.TemporaryDirectory() as managed_root:
            for stem in ("func", "node", "dotnet", "npm", "azurite", "git", "powershell"):
                _plant_executable(attacker_dir, stem)

            with _chdir(attacker_dir), \
                    mock.patch.dict(os.environ, {"PATH": "", "LA_DEPENDENCIES_PATH": managed_root}, clear=False):
                for kind in ("core-tools", "node", "dotnet", "azurite"):
                    found, source = _local.find_tool(kind, root=managed_root)
                    self.assertIsNone(found, f"find_tool({kind!r}) resolved planted CWD executable")
                    self.assertEqual("not-found", source)

                self.assertIsNone(_dependencies._resolve_npm(managed_root))
                self.assertIsNone(_dependencies._azurite_launcher(managed_root))
                self.assertIsNone(_connection.is_tracked_by_git(attacker_dir, "local.settings.json"))
                ps_path = _local._powershell_executable()
                self.assertNotEqual(os.path.normcase(os.path.dirname(os.path.abspath(ps_path))),
                                    os.path.normcase(os.path.abspath(attacker_dir)))

    def test_safe_which_rejects_path_separators_in_executable_name(self):
        with tempfile.TemporaryDirectory() as trusted_dir:
            _plant_executable(trusted_dir, "node")
            self.assertIsNone(_local.safe_which(os.path.join("..", "node"), [trusted_dir]))
            self.assertIsNone(_local.safe_which("", [trusted_dir]))


if __name__ == "__main__":
    unittest.main()
