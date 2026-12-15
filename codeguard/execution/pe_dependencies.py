import re
import struct
from pathlib import Path
from typing import Mapping

MAX_BINARY_BYTES = 256 * 1024 * 1024
MAX_SECTIONS = 96
MAX_IMPORTS = 512
MAX_DLL_NAME = 128


class PEInspectionError(RuntimeError):
    """Raised when binary imports cannot be verified."""


_SYSTEM_DLLS = frozenset({
    "kernel32.dll",
    "kernelbase.dll",
    "ntdll.dll",
    "msvcrt.dll",
    "ucrtbase.dll",
    "user32.dll",
    "advapi32.dll",
    "ws2_32.dll",
    "shell32.dll",
    "ole32.dll",
    "oleaut32.dll",
    "secur32.dll",
    "bcrypt.dll",
    "crypt32.dll",
    "gdi32.dll",
    "shlwapi.dll",
    "version.dll",
    "rpcrt4.dll",
})


_DLL_NAME = re.compile(
    r"[a-z0-9][a-z0-9_.-]{0,126}\.dll"
)


def inspect_pe_imports(path: Path) -> frozenset[str]:
    """Read directly imported DLL names from a PE binary."""

    try:
        with path.open("rb") as file:
            data = file.read(MAX_BINARY_BYTES + 1)

        if not 0 < len(data) <= MAX_BINARY_BYTES:
            raise PEInspectionError(
                "Invalid binary size."
            )

        def read16(offset: int) -> int:
            return struct.unpack_from(
                "<H", data, offset
            )[0]

        def read32(offset: int) -> int:
            return struct.unpack_from(
                "<I", data, offset
            )[0]

        if data[:2] != b"MZ":
            raise PEInspectionError(
                "Invalid executable header."
            )

        pe_offset = read32(60)

        if data[pe_offset:pe_offset + 4] != b"PE\x00\x00":
            raise PEInspectionError(
                "Invalid PE signature."
            )

        machine = read16(pe_offset + 4)

        if machine != 0x8664:
            raise PEInspectionError(
                "Only AMD64 binaries are supported."
            )

        section_count = read16(pe_offset + 6)

        if not 1 <= section_count <= MAX_SECTIONS:
            raise PEInspectionError(
                "Invalid section count."
            )

        optional_size = read16(pe_offset + 20)
        optional = pe_offset + 24

        if read16(optional) != 0x20B:
            raise PEInspectionError(
                "PE32+ executable required."
            )

        if optional_size < 224:
            raise PEInspectionError(
                "Incomplete optional header."
            )

        if read32(optional + 108) < 14:
            raise PEInspectionError(
                "Incomplete data directories."
            )

        directories = optional + 112
        sections = optional + optional_size

        if sections + section_count * 40 > len(data):
            raise PEInspectionError(
                "Invalid section table."
            )

        def resolve_rva(rva: int, length: int) -> int:

            matches = []

            for index in range(section_count):

                section = sections + index * 40

                address = read32(section + 12)
                raw_size = read32(section + 16)
                raw_offset = read32(section + 20)

                if (
                    address <= rva
                    and rva + length <= address + raw_size
                ):
                    offset = raw_offset + rva - address

                    if offset + length > len(data):
                        raise PEInspectionError(
                            "Section exceeds binary size."
                        )

                    matches.append(offset)

            if len(matches) != 1:
                raise PEInspectionError(
                    "Invalid or ambiguous import address."
                )

            return matches[0]

        # Unsupported delayed imports fail closed.
        delay_rva = read32(directories + 13 * 8)
        delay_size = read32(directories + 13 * 8 + 4)

        if delay_rva or delay_size:
            raise PEInspectionError(
                "Delay-loaded imports are unsupported."
            )

        import_rva = read32(directories + 8)
        import_size = read32(directories + 12)

        if not import_rva and not import_size:
            return frozenset()

        if not import_rva or import_size < 20:
            raise PEInspectionError(
                "Invalid import directory."
            )

        dependencies: set[str] = set()

        for index in range(MAX_IMPORTS + 1):

            if (index + 1) * 20 > import_size:
                raise PEInspectionError(
                    "Unterminated import directory."
                )

            offset = resolve_rva(
                import_rva + index * 20,
                20,
            )

            descriptor = struct.unpack_from(
                "<IIIII",
                data,
                offset,
            )

            if not any(descriptor):
                return frozenset(dependencies)

            if index == MAX_IMPORTS:
                raise PEInspectionError(
                    "Import limit exceeded."
                )

            name_rva = descriptor[3]

            if not name_rva:
                raise PEInspectionError(
                    "Missing DLL name."
                )

            start = resolve_rva(name_rva, 1)

            end = data.find(
                b"\x00",
                start,
                start + MAX_DLL_NAME + 1,
            )

            if end == -1:
                raise PEInspectionError(
                    "Unterminated DLL name."
                )

            resolve_rva(
                name_rva,
                end - start + 1,
            )

            name = data[start:end].decode(
                "ascii",
                errors="strict",
            ).lower()

            if (
                _DLL_NAME.fullmatch(name) is None
                or ".." in name
            ):
                raise PEInspectionError(
                    "Unsupported DLL name."
                )

            dependencies.add(name)

        raise PEInspectionError(
            "Import verification incomplete."
        )

    except PEInspectionError:
        raise

    except (
        OSError,
        ValueError,
        UnicodeError,
        struct.error,
        OverflowError,
    ) as exc:
        raise PEInspectionError(
            "Unable to verify PE dependencies."
        ) from exc


def verify_dependency_graph(
    executable: Path,
    manifest: Mapping[str, str],
) -> None:
    """Check declared direct and transitive DLL dependencies."""

    if not executable.is_absolute():
        raise PEInspectionError(
            "Absolute executable path required."
        )

    if executable.name.lower() != "git.exe":
        raise PEInspectionError(
            "Unsupported executable."
        )

    approved = set(manifest)

    if approved.intersection(_SYSTEM_DLLS):
        raise PEInspectionError(
            "System DLL replacements are forbidden."
        )

    pending = [executable]
    inspected: set[str] = set()
    required: set[str] = set()

    while pending:

        binary = pending.pop()
        name = binary.name.lower()

        if name in inspected:
            continue

        inspected.add(name)

        imports = inspect_pe_imports(binary)

        for dependency in imports:

            if dependency in _SYSTEM_DLLS:
                continue

            if dependency not in approved:
                raise PEInspectionError(
                    "Unapproved runtime dependency."
                )

            required.add(dependency)

            if dependency not in inspected:
                pending.append(
                    executable.parent / dependency
                )

    if required != approved:
        raise PEInspectionError(
            "Dependency manifest does not match imports."
        )