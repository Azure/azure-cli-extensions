# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

import unittest
import json
import os
import tempfile
import io
import tarfile
from unittest.mock import patch, mock_open
from pathlib import Path
from azext_aosm.common.utils import (
    convert_bicep_to_arm, render_bicep_contents_from_j2, get_template_path,
    extract_tarfile, safe_extract, snake_case_to_camel_case,
    call_subprocess_raise_output, clean_registry_name, push_image_from_local_registry_to_acr,
    login_to_artifact_store_registry, split_image_path, is_valid_nexus_image_version,
    generate_data_for_given_schema, append_text, resolve_executable,
    InvalidFileTypeError, MissingDependency, CLIError
)

class TestUtils(unittest.TestCase):
    def test_safe_extract_rejects_links_special_files_and_traversal(self):
        for member_type, name in (
            (tarfile.SYMTYPE, "chart/link"),
            (tarfile.LNKTYPE, "chart/link"),
            (tarfile.FIFOTYPE, "chart/pipe"),
            (tarfile.CHRTYPE, "chart/device"),
            (tarfile.REGTYPE, "../outside/target"),
        ):
            with self.subTest(member_type=member_type, name=name):
                with tempfile.TemporaryDirectory() as temp_dir:
                    root = Path(temp_dir)
                    outside = root / "outside"
                    outside.mkdir()
                    target = outside / "target"
                    target.write_text("unchanged", encoding="utf-8")
                    destination = root / "extracted"
                    destination.mkdir()
                    archive_path = root / "chart.tar"
                    with tarfile.open(archive_path, mode="w") as archive:
                        member = tarfile.TarInfo(name)
                        member.type = member_type
                        member.linkname = str(outside)
                        archive.addfile(member)
                        follow_up = tarfile.TarInfo("chart/link/target")
                        follow_up.size = 7
                        archive.addfile(follow_up, io.BytesIO(b"changed"))
                    with tarfile.open(archive_path) as archive:
                        with self.assertRaises(CLIError):
                            safe_extract(archive, destination)
                    self.assertEqual(target.read_text(encoding="utf-8"), "unchanged")
                    self.assertEqual(list(destination.iterdir()), [])

    def test_safe_extract_rejects_existing_outward_symlink(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            destination = root / "extracted"
            destination.mkdir()
            (root / "outside").mkdir()
            (destination / "link").symlink_to(root / "outside", target_is_directory=True)
            archive_path = root / "chart.tar"
            with tarfile.open(archive_path, mode="w") as archive:
                archive.addfile(tarfile.TarInfo("link/target"))
            with tarfile.open(archive_path) as archive:
                with self.assertRaises(CLIError):
                    safe_extract(archive, destination)
            self.assertFalse((root / "outside" / "target").exists())

    def test_safe_extract_preserves_regular_chart_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            archive_path = Path(temp_dir, "chart.tar")
            with tarfile.open(archive_path, mode="w") as archive:
                directory = tarfile.TarInfo("chart")
                directory.type = tarfile.DIRTYPE
                directory.mode = 0o755
                archive.addfile(directory)
                member = tarfile.TarInfo("chart/values.yaml")
                member.mode = 0o644
                member.size = 3
                archive.addfile(member, io.BytesIO(b"{}\n"))
            with tarfile.open(archive_path) as archive:
                safe_extract(archive, temp_dir)
            self.assertEqual(Path(temp_dir, "chart/values.yaml").read_bytes(), b"{}\n")

    def test_generate_data_with_valid_schema(self):
        """Test generating data with a valid JSON schema."""
        schema = json.dumps({
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"}
            },
            "required": ["name", "age"]
        })
        result = generate_data_for_given_schema(schema)
        self.assertIsInstance(result, dict)
        self.assertIn("name", result)
        self.assertIn("age", result)

    def test_resolve_executable_excludes_current_directory_entries(self):
        executable_name = "helm.exe" if os.name == "nt" else "helm"

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            package_directory = root / "package"
            trusted_directory = root / "trusted"
            package_directory.mkdir()
            trusted_directory.mkdir()

            planted_executable = package_directory / executable_name
            trusted_executable = trusted_directory / executable_name
            planted_executable.touch(mode=0o755)
            trusted_executable.touch(mode=0o755)
            canonical_alias = package_directory / ".." / package_directory.name
            path_value = os.pathsep.join(
                [
                    "",
                    ".",
                    str(package_directory),
                    str(canonical_alias),
                    str(trusted_directory),
                ]
            )

            with patch.dict(os.environ, {"PATH": path_value}, clear=False):
                with patch("pathlib.Path.cwd", return_value=package_directory):
                    result = resolve_executable("helm")

            self.assertEqual(result, str(trusted_executable.resolve()))

    def test_resolve_executable_rejects_relative_path_entries(self):
        executable_name = "helm.exe" if os.name == "nt" else "helm"

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            package_directory = root / "package"
            relative_directory = package_directory / "bin"
            trusted_directory = root / "trusted"
            relative_directory.mkdir(parents=True)
            trusted_directory.mkdir()
            (relative_directory / executable_name).touch(mode=0o755)
            trusted_executable = trusted_directory / executable_name
            trusted_executable.touch(mode=0o755)

            for path_entry in ("bin", "./bin"):
                for include_trusted in (False, True):
                    with self.subTest(path_entry=path_entry, include_trusted=include_trusted):
                        entries = [path_entry]
                        if include_trusted:
                            entries.append(str(trusted_directory))
                        with patch.dict(os.environ, {"PATH": os.pathsep.join(entries)}):
                            with patch("os.getcwd", return_value=str(package_directory)):
                                if include_trusted:
                                    self.assertEqual(
                                        resolve_executable("helm"),
                                        str(trusted_executable.resolve()),
                                    )
                                else:
                                    with self.assertRaises(MissingDependency):
                                        resolve_executable("helm")

    def test_resolve_executable_rejects_executable_in_current_directory(self):
        executable_name = "helm.exe" if os.name == "nt" else "helm"

        with tempfile.TemporaryDirectory() as temp_dir:
            package_directory = Path(temp_dir)
            (package_directory / executable_name).touch(mode=0o755)
            path_value = os.pathsep.join(["", ".", str(package_directory)])

            with patch.dict(os.environ, {"PATH": path_value}, clear=False):
                with patch("pathlib.Path.cwd", return_value=package_directory):
                    with self.assertRaises(MissingDependency):
                        resolve_executable("helm")