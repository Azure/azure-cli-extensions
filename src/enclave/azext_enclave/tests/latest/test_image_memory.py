# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Test direct IGVM memory-size parsing and recipe conversion."""

import io
import subprocess
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from azext_enclave._image_memory import (
    MAX_MEMORY_MIB, MIN_MEMORY_MIB, PAGES_PER_MIB, UnsupportedImageMemory, _memory_from_dump,
    inspect_image_memory_mib, memory_mib_from_page_count, memory_page_count_from_mib,
)


SNP_DUMP = """
SupportedPlatform(
    IGVM_VHS_SUPPORTED_PLATFORM {
        compatibility_mask: 0x1,
        highest_vtl: 0x0,
        platform_type: SEV_SNP,
        platform_version: 0x1,
        shared_gpa_boundary: 0x0,
    },
)
RequiredMemory {
    gpa: 0x0,
    compatibility_mask: 0x1,
    number_of_bytes: 0xA000000,
    vtl2_protectable: false,
}
"""


class ImageMemoryTest(unittest.TestCase):
    def test_page_counts_must_be_whole_mib(self) -> None:
        self.assertEqual(memory_mib_from_page_count(40960), 160)
        for value in (0, -1, True, 1.5, 40961, 159 * PAGES_PER_MIB,
                      (MAX_MEMORY_MIB + 1) * PAGES_PER_MIB):
            with self.subTest(value=value), self.assertRaises(ValueError):
                memory_mib_from_page_count(value)

    def test_memory_mib_converts_to_page_count(self) -> None:
        self.assertEqual(memory_page_count_from_mib(160), 40960)
        self.assertEqual(memory_page_count_from_mib(256), 65536)
        for value in (0, 159, -1, True, 1.5):
            with self.subTest(value=value), self.assertRaises(ValueError):
                memory_page_count_from_mib(value)
        with self.assertRaisesRegex(ValueError, 'must not exceed'):
            memory_page_count_from_mib(MAX_MEMORY_MIB + 1)
        self.assertEqual(MIN_MEMORY_MIB, 160)

    def test_reads_only_unambiguous_snp_required_memory(self) -> None:
        self.assertEqual(_memory_from_dump(SNP_DUMP), 160)
        self.assertEqual(_memory_from_dump(SNP_DUMP.replace('0xA000000', '0xC000000')), 192)
        for dump in (
                '', SNP_DUMP + SNP_DUMP, SNP_DUMP.replace('SEV_SNP', 'VBS'),
                SNP_DUMP.replace('0xA000000', '0x9F00000'),
                SNP_DUMP.replace('gpa: 0x0', 'gpa: 0x1000'),
                SNP_DUMP.replace('number_of_bytes: 0xA000000', 'number_of_bytes: 0xA000001'),
                SNP_DUMP.replace('vtl2_protectable: false', 'vtl2_protectable: true'),
                SNP_DUMP.replace('compatibility_mask: 0x1,\n    number', 'compatibility_mask: 0x2,\n    number')):
            with self.subTest(dump=dump), self.assertRaises(ValueError):
                _memory_from_dump(dump)

    def test_inspection_bounds_output_and_time(self) -> None:
        process = Mock(stdout=io.BytesIO(SNP_DUMP.encode()), returncode=0)
        with patch('azext_enclave._image_memory.subprocess.Popen', return_value=process):
            self.assertEqual(inspect_image_memory_mib(Path('image'), Path('tool')), 160)

        process = Mock(stdout=io.BytesIO(b'x' * 100), returncode=0)
        with patch('azext_enclave._image_memory.subprocess.Popen', return_value=process), \
                patch('azext_enclave._image_memory._DUMP_LIMIT', 10):
            with self.assertRaisesRegex(ValueError, 'exceeds the supported size'):
                inspect_image_memory_mib(Path('image'), Path('tool'))
        process.kill.assert_called_once()

        process = Mock(stdout=io.BytesIO(b''), returncode=None)
        process.wait.side_effect = [subprocess.TimeoutExpired('tool', 60), 0]
        with patch('azext_enclave._image_memory.subprocess.Popen', return_value=process):
            with self.assertRaises(subprocess.TimeoutExpired):
                inspect_image_memory_mib(Path('image'), Path('tool'))
        process.kill.assert_called_once()
