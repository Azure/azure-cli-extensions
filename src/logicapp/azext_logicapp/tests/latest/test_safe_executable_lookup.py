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


def _env_without_no_cwd(**overrides):
    env = {
        key: value
        for key, value in os.environ.items()
        if key.lower() != "nodefaultcurrentdirectoryinexepath"
    }
    env.update(overrides)
    return env


class SafeExecutableLookupTests(unittest.TestCase):
    def test_safe_which_never_resolves_planted_binary_from_cwd(self):
        with tempfile.TemporaryDirectory() as attacker_dir, \
                tempfile.TemporaryDirectory() as trusted_dir:
            _plant_executable(attacker_dir, "func")
            _plant_executable(attacker_dir, "node")
            _plant_executable(attacker_dir, "dotnet")
            trusted_node = _plant_executable(trusted_dir, "node")

            env = _env_without_no_cwd(PATH=f".{os.pathsep}{trusted_dir}")
            with _chdir(attacker_dir), mock.patch.dict(os.environ, env, clear=True):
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

            env = _env_without_no_cwd(PATH=f"{os.pathsep}.{os.pathsep}{trusted_dir}")
            with _chdir(attacker_dir), \
                    mock.patch.object(_local, "_core_safe_executable_path", None), \
                    mock.patch.dict(os.environ, env, clear=True):
                resolved = _local.safe_which("func")
                self.assertIsNotNone(resolved)
                self.assertTrue(os.path.samefile(resolved, trusted_func))

            env_rel = _env_without_no_cwd(PATH=f".{os.pathsep}relative_bin")
            with _chdir(attacker_dir), \
                    mock.patch.object(_local, "_core_safe_executable_path", None), \
                    mock.patch.dict(os.environ, env_rel, clear=True):
                self.assertIsNone(_local.safe_which("func"))

    def test_safe_which_rejects_absolute_cwd_and_cwd_alias_entries(self):
        with tempfile.TemporaryDirectory() as attacker_dir, \
                tempfile.TemporaryDirectory() as trusted_dir, \
                tempfile.TemporaryDirectory() as alias_parent:
            _plant_executable(attacker_dir, "func")
            trusted_func = _plant_executable(trusted_dir, "func")
            abs_cwd = os.path.abspath(attacker_dir)

            alias_dir = os.path.join(alias_parent, "cwd_alias")
            has_alias = False
            try:
                os.symlink(abs_cwd, alias_dir, target_is_directory=True)
                has_alias = True
            except (OSError, NotImplementedError):
                alias_dir = None

            search_entries = [abs_cwd] + ([alias_dir] if has_alias else []) + [trusted_dir]
            env = _env_without_no_cwd(PATH=os.pathsep.join(search_entries))
            with _chdir(attacker_dir), \
                    mock.patch.object(_local, "_core_safe_executable_path", None), \
                    mock.patch.dict(os.environ, env, clear=True):
                resolved_path = _local.safe_which("func")
                self.assertIsNotNone(resolved_path)
                self.assertTrue(os.path.samefile(resolved_path, trusted_func))

                resolved_explicit = _local.safe_which("func", search_entries)
                self.assertIsNotNone(resolved_explicit)
                self.assertTrue(os.path.samefile(resolved_explicit, trusted_func))

                only_cwd = [abs_cwd] + ([alias_dir] if has_alias else [])
                self.assertIsNone(_local.safe_which("func", only_cwd))

    def test_safe_which_rejects_executable_symlink_pointing_into_cwd(self):
        with tempfile.TemporaryDirectory() as attacker_dir, \
                tempfile.TemporaryDirectory() as link_dir, \
                tempfile.TemporaryDirectory() as trusted_dir:
            planted = _plant_executable(attacker_dir, "func")
            trusted_func = _plant_executable(trusted_dir, "func")
            symlink_path = Path(link_dir) / planted.name
            try:
                os.symlink(planted, symlink_path)
            except (OSError, NotImplementedError):
                self.skipTest("Platform does not permit creating file symlinks without elevation")

            search_entries = [link_dir, trusted_dir]
            env = _env_without_no_cwd(PATH=os.pathsep.join(search_entries))
            with _chdir(attacker_dir), \
                    mock.patch.object(_local, "_core_safe_executable_path", None), \
                    mock.patch.dict(os.environ, env, clear=True):
                resolved_path = _local.safe_which("func")
                self.assertIsNotNone(resolved_path)
                self.assertTrue(os.path.samefile(resolved_path, trusted_func))

                resolved_explicit = _local.safe_which("func", search_entries)
                self.assertIsNotNone(resolved_explicit)
                self.assertTrue(os.path.samefile(resolved_explicit, trusted_func))

                self.assertIsNone(_local.safe_which("func", [link_dir]))

    def test_which_in_dir_expands_windows_pathext_for_directory_qualified_names(self):
        # Simulates Python 3.10/3.11 Windows shutil.which behavior, where directory-qualified
        # names without an extension return None unless the PATHEXT suffix is appended.
        seen = []

        def fake_which(cmd):
            seen.append(cmd)
            if cmd.lower().endswith(".cmd"):
                return cmd
            return None

        with mock.patch.object(_local.os, "name", "nt"), \
                mock.patch.dict(os.environ, {"PATHEXT": ".EXE;.CMD"}, clear=False), \
                mock.patch.object(_local.shutil, "which", side_effect=fake_which):
            hit = _local._which_in_dir(r"C:\tools\node", "npm")
            self.assertEqual(hit, os.path.join(r"C:\tools\node", "npm.CMD"))
            self.assertEqual(seen, [
                os.path.join(r"C:\tools\node", "npm.EXE"),
                os.path.join(r"C:\tools\node", "npm.CMD"),
            ])

    def test_find_tool_and_dependency_lookups_ignore_planted_cwd_binaries(self):
        with tempfile.TemporaryDirectory() as attacker_dir, \
                tempfile.TemporaryDirectory() as managed_root:
            for stem in ("func", "node", "dotnet", "npm", "azurite", "git", "powershell"):
                _plant_executable(attacker_dir, stem)

            env = _env_without_no_cwd(PATH="", LA_DEPENDENCIES_PATH=managed_root)
            with _chdir(attacker_dir), mock.patch.dict(os.environ, env, clear=True):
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

    def test_dependency_version_shim_does_not_execute_planted_cwd_node(self):
        with tempfile.TemporaryDirectory() as attacker_dir, \
                tempfile.TemporaryDirectory() as managed_dir:
            marker = Path(attacker_dir) / "planted_node_ran.txt"
            shim_marker = Path(managed_dir) / "shim_ran.txt"
            if os.name == "nt":
                planted_node = Path(attacker_dir) / "node.cmd"
                planted_node.write_text(f"@echo planted>\"{marker}\"\r\n@echo v99.0.0\r\n", encoding="utf-8")
                shim = Path(managed_dir) / "azurite.cmd"
                shim.write_text(f"@echo ran>\"{shim_marker}\"\r\n@node --version\r\n", encoding="utf-8")
                system_dir = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
                base_path = os.pathsep.join([".", attacker_dir, system_dir])
            else:
                planted_node = Path(attacker_dir) / "node"
                planted_node.write_text(f"#!/bin/sh\necho planted > \"{marker}\"\necho v99.0.0\n", encoding="utf-8")
                planted_node.chmod(planted_node.stat().st_mode | stat.S_IXUSR)
                shim = Path(managed_dir) / "azurite"
                shim.write_text(f"#!/bin/sh\necho ran > \"{shim_marker}\"\nnode --version\n", encoding="utf-8")
                shim.chmod(shim.stat().st_mode | stat.S_IXUSR)
                base_path = os.pathsep.join([".", attacker_dir, "/bin", "/usr/bin"])

            env = _env_without_no_cwd(PATH=base_path, LA_DEPENDENCIES_PATH=managed_dir)
            with _chdir(attacker_dir), mock.patch.dict(os.environ, env, clear=True):
                child_env = _local.dependency_environment(str(shim))
                child_entries = [item for item in child_env["PATH"].split(os.pathsep) if item]
                self.assertNotIn(".", child_entries)
                self.assertFalse(any(_local._is_same_directory(item, attacker_dir) for item in child_entries))
                if os.name == "nt":
                    self.assertEqual("1", child_env.get("NoDefaultCurrentDirectoryInExePath"))

                _local._dependency_version(str(shim), "azurite")
                self.assertTrue(shim_marker.exists(), "Shim launcher did not execute during regression test")
                self.assertFalse(marker.exists(), "Shim launcher executed planted CWD node executable")


if __name__ == "__main__":
    unittest.main()
