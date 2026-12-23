# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

"""Read guest memory requirements directly from supported SNP Linux IGVMs."""

from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import threading


MIB_BYTES = 1024 * 1024
IGVM_PAGE_BYTES = 4096
PAGES_PER_MIB = MIB_BYTES // IGVM_PAGE_BYTES
MAX_MEMORY_MIB = ((1 << 64) - 1) // MIB_BYTES
MIN_MEMORY_MIB = 160
_DUMP_LIMIT = 32 * MIB_BYTES


class UnsupportedImageMemory(ValueError):
    """A successfully inspected image does not have a supported memory layout."""


def memory_mib_from_page_count(page_count: int) -> int:
    """Convert 4-KiB guest pages to an exactly representable whole MiB size."""
    if not isinstance(page_count, int) or isinstance(page_count, bool) or page_count <= 0:
        raise ValueError("IGVM memory_page_count must be a positive integer")
    memory_mib, remainder = divmod(page_count, PAGES_PER_MIB)
    if remainder:
        raise ValueError("IGVM memory_page_count must be a multiple of {} pages (1 MiB)".format(PAGES_PER_MIB))
    if memory_mib < MIN_MEMORY_MIB:
        raise ValueError("IGVM memory is below the supported minimum of {} MiB".format(MIN_MEMORY_MIB))
    if memory_mib > MAX_MEMORY_MIB:
        raise ValueError("IGVM memory_page_count exceeds the supported memory range")
    return memory_mib


def validate_memory_mib(memory_mib: int) -> int:
    """Validate a memory quantity that fits in OpenVMM and the supported guest minimum."""
    if not isinstance(memory_mib, int) or isinstance(memory_mib, bool):
        raise ValueError("Memory must be a whole-MiB integer")
    if memory_mib < MIN_MEMORY_MIB:
        raise ValueError("Memory must be at least {} MiB; requested {} MiB".format(
            MIN_MEMORY_MIB, memory_mib))
    if memory_mib > MAX_MEMORY_MIB:
        raise ValueError("Memory must not exceed {} MiB".format(MAX_MEMORY_MIB))
    return memory_mib


def memory_page_count_from_mib(memory_mib: int) -> int:
    """Convert a create-time whole-MiB guest memory size to 4-KiB pages."""
    if not isinstance(memory_mib, int) or isinstance(memory_mib, bool):
        raise ValueError("--memory-mib must be a whole-MiB integer")
    if memory_mib < MIN_MEMORY_MIB:
        raise ValueError(
            "--memory-mib must be at least {} MiB. Requested {} MiB. "
            "Re-run with --memory-mib {} or omit the option to retain the bundle recipe default."
            .format(MIN_MEMORY_MIB, memory_mib, MIN_MEMORY_MIB))
    if memory_mib > MAX_MEMORY_MIB:
        raise ValueError("--memory-mib must not exceed {} MiB".format(MAX_MEMORY_MIB))
    return memory_mib * PAGES_PER_MIB


def _memory_from_dump(dump: str) -> int:
    """Read the pinned tool's SNP Linux-direct required-memory representation."""
    platforms = re.findall(r'SupportedPlatform\(\s*IGVM_VHS_SUPPORTED_PLATFORM\s*\{([^{}]*)\}', dump)
    if len(platforms) != 1 or len(re.findall(r'SupportedPlatform\(', dump)) != 1:
        raise UnsupportedImageMemory("Expected one supported IGVM platform")
    platform = re.fullmatch(
        r'\s*compatibility_mask:\s*(0x[0-9A-Fa-f]+),\s*highest_vtl:\s*0x0,\s*'
        r'platform_type:\s*SEV_SNP,\s*platform_version:\s*0x[0-9A-Fa-f]+,\s*'
        r'shared_gpa_boundary:\s*0x0,\s*', platforms[0])
    if platform is None:
        raise UnsupportedImageMemory("Expected a single SNP VTL0 IGVM platform")
    headers = re.findall(r'RequiredMemory\s*\{([^{}]*)\}', dump)
    if len(headers) != 1 or len(re.findall(r'RequiredMemory\s*\{', dump)) != 1:
        raise UnsupportedImageMemory("Expected one IGVM required-memory directive")
    memory = re.fullmatch(
        r'\s*gpa:\s*(0x[0-9A-Fa-f]+),\s*compatibility_mask:\s*(0x[0-9A-Fa-f]+),\s*'
        r'number_of_bytes:\s*(0x[0-9A-Fa-f]+),\s*vtl2_protectable:\s*false,\s*', headers[0])
    if (memory is None or int(memory.group(1), 16) != 0
            or int(memory.group(2), 16) != int(platform.group(1), 16)):
        raise UnsupportedImageMemory("Unsupported IGVM required-memory layout")
    byte_count = int(memory.group(3), 16)
    if byte_count % IGVM_PAGE_BYTES:
        raise UnsupportedImageMemory("IGVM required memory is not page aligned")
    try:
        return memory_mib_from_page_count(byte_count // IGVM_PAGE_BYTES)
    except ValueError as error:
        raise UnsupportedImageMemory(str(error)) from error


def inspect_image_memory_mib(image: Path, tool: Path) -> int:
    """Ask the bundled generator to parse an IGVM and interpret its dump format."""
    process = subprocess.Popen(
        [str(tool), "dump", "--filepath", str(image)],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if process.stdout is None:
        raise RuntimeError("Unable to capture IGVM inspection output")
    stream = process.stdout
    output = bytearray()
    errors = []
    oversized = []

    def terminate() -> None:
        try:
            process.kill()
        except ProcessLookupError:
            pass

    def read_output() -> None:
        try:
            while True:
                chunk = stream.read(65536)
                if not chunk:
                    return
                if len(output) + len(chunk) > _DUMP_LIMIT:
                    oversized.append(True)
                    terminate()
                    return
                output.extend(chunk)
        except OSError as error:
            errors.append(error)
            terminate()

    reader = threading.Thread(target=read_output, daemon=True)
    reader.start()
    try:
        process.wait(timeout=60)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        terminate()
        process.wait()
        raise
    finally:
        reader.join()
        stream.close()
    if errors:
        raise errors[0]
    if oversized:
        raise ValueError("IGVM inspection output exceeds the supported size")
    if process.returncode:
        detail = bytes(output[-4096:]).decode("utf-8", errors="replace").strip()
        raise ValueError("igvmfilegen could not inspect the image: {}".format(
            detail or "exit status {}".format(process.returncode)))
    return _memory_from_dump(output.decode("utf-8"))


def resolve_image_memory_mib(image: Path) -> int:
    """Read memory directly from the IGVM using the packaged igvmfilegen."""
    # Import lazily because the builder uses this module for create-time conversion.
    from ._image_builder import _dependencies, _extract_bundle

    archive = Path(__file__).parent / "dependencies" / "dependencies.tar.gz"
    with tempfile.TemporaryDirectory(prefix="enclave-igvm-inspect-") as directory:
        bundle = _extract_bundle(archive, Path(directory) / "dependencies")
        tool = _dependencies(bundle)["igvmfilegen"]
        return inspect_image_memory_mib(image, tool)
