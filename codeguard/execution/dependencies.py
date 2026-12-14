import hashlib
import hmac
import re
import stat

from contextlib import ExitStack
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from codeguard.core.context import canonicalize_root
import json

from codeguard.execution.pe_dependencies import verify_dependency_graph
from codeguard.security.config import (
    SafetyConfig,
    validate_policy_config,
)

from codeguard.execution.integrity import (
    DispatchIntegrity,
    FILE_ATTRIBUTE_REPARSE_POINT,
    HASH_CHUNK_SIZE,
)

import ctypes
from ctypes import wintypes


MAX_DEPENDENCIES = 64
MAX_DEPENDENCY_BYTES = 128 * 1024 * 1024

DLL_NAME_PATTERN = re.compile(
    r"[a-z0-9][a-z0-9_.-]{0,126}\.dll"
)

SHA256_PATTERN = re.compile(
    r"[a-f0-9]{64}"
)


class DependencyError(RuntimeError):
    """Raised when dependency integrity cannot be established."""


def validate_dependency_manifest(
    manifest: dict[str, str],
) -> Mapping[str, str]:
    """Validate and freeze a trusted dependency manifest."""

    if type(manifest) is not dict:
        raise DependencyError(
            "Invalid dependency manifest."
        )

    if not 1 <= len(manifest) <= MAX_DEPENDENCIES:
        raise DependencyError(
            "Invalid dependency count."
        )

    validated: dict[str, str] = {}

    for name, digest in manifest.items():

        if type(name) is not str:
            raise DependencyError(
                "Invalid dependency filename."
            )

        if DLL_NAME_PATTERN.fullmatch(name) is None:
            raise DependencyError(
                "Unsupported dependency filename."
            )

        if ".." in name:
            raise DependencyError(
                "Invalid dependency path."
            )

        if type(digest) is not str:
            raise DependencyError(
                "Invalid dependency digest."
            )

        if SHA256_PATTERN.fullmatch(digest) is None:
            raise DependencyError(
                "Malformed dependency digest."
            )

        if name in validated:
            raise DependencyError(
                "Duplicate dependency."
            )

        validated[name] = digest

    return MappingProxyType(validated)


class DependencyGuard:
    """Verify approved DLLs using protected file handles."""

    def __init__(
        self,
        integrity: DispatchIntegrity,
        manifest: dict[str, str],
    ) -> None:

        if type(integrity) is not DispatchIntegrity:
            raise DependencyError(
                "Trusted integrity guard required."
            )

        self._integrity = integrity

        self._manifest = validate_dependency_manifest(
            manifest
        )

        self._directory = integrity.executable.parent

        self._entered = False

    def _verify_directory(self) -> None:
        """Require a dedicated Git runtime directory."""

        canonical = canonicalize_root(
            self._directory
        )

        if str(canonical) != str(self._directory):
            raise DependencyError(
                "Runtime directory changed."
            )

        expected = set(self._manifest)
        expected.add("git.exe")

        discovered: set[str] = set()

        for entry in self._directory.iterdir():

            name = entry.name.casefold()

            if name not in expected:
                raise DependencyError(
                    "Unexpected runtime directory entry."
                )

            if name in discovered:
                raise DependencyError(
                    "Ambiguous runtime filenames."
                )

            metadata = entry.lstat()

            if not stat.S_ISREG(metadata.st_mode):
                raise DependencyError(
                    "Runtime entry must be a regular file."
                )

            if metadata.st_nlink != 1:
                raise DependencyError(
                    "Hard-linked runtime files are unsupported."
                )

            attributes = getattr(
                metadata,
                "st_file_attributes",
                0,
            )

            if attributes & FILE_ATTRIBUTE_REPARSE_POINT:
                raise DependencyError(
                    "Runtime reparse point rejected."
                )

            discovered.add(name)

        if discovered != expected:
            raise DependencyError(
                "Runtime dependency set is incomplete."
            )

    def _verify_dependency(
        self,
        name: str,
        expected_digest: str,
    ) -> None:
        """Hash an approved DLL through its protected handle."""

        path = self._directory / name

        handle = self._integrity._open_protected(
            path,
            directory=False,
        )

        information = self._integrity._information(
            handle
        )

        size = (
            information.nFileSizeHigh << 32
        ) | information.nFileSizeLow

        if not 0 < size <= MAX_DEPENDENCY_BYTES:
            raise DependencyError(
                "Invalid dependency size."
            )

        digest = hashlib.sha256()

        buffer = ctypes.create_string_buffer(
            HASH_CHUNK_SIZE
        )

        total = 0

        while True:

            received = wintypes.DWORD()

            success = (
                self._integrity._kernel32.ReadFile(
                    handle,
                    buffer,
                    HASH_CHUNK_SIZE,
                    ctypes.byref(received),
                    None,
                )
            )

            if not success:
                raise DependencyError(
                    "Dependency read failed."
                )

            if received.value == 0:
                break

            total += received.value

            if total > size:
                raise DependencyError(
                    "Dependency size changed."
                )

            digest.update(
                buffer.raw[:received.value]
            )

        if total != size:
            raise DependencyError(
                "Incomplete dependency verification."
            )

        if not hmac.compare_digest(
            digest.hexdigest(),
            expected_digest,
        ):
            raise DependencyError(
                "Dependency integrity mismatch."
            )

        if str(path.resolve(strict=True)) != str(path):
            raise DependencyError(
                "Dependency path changed."
            )

    def verify(self) -> None:
        """Verify dependencies while integrity handles are held."""

        if self._entered:
            raise DependencyError(
                "Dependency guard cannot be reused."
            )

        self._entered = True

        if (
            not self._integrity._entered
            or self._integrity._closed
        ):
            raise DependencyError(
                "Integrity guard is not active."
            )

        try:
            self._verify_directory()

            for name, digest in self._manifest.items():
                self._verify_dependency(
                    name,
                    digest,
                )

            self._verify_directory()

        except DependencyError:
            raise

        except Exception as exc:
            raise DependencyError(
                "Runtime dependency verification failed."
            ) from exc

def compute_dependency_digest(
    manifest: dict[str, str],
) -> str:
    """Calculate a deterministic dependency manifest digest."""

    validated = validate_dependency_manifest(
        manifest
    )

    payload = {
        "schema_version": 1,
        "dependencies": dict(validated),
    }

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )

    return hashlib.sha256(
        serialized.encode("utf-8")
    ).hexdigest()


def authorize_dependencies(
    integrity: DispatchIntegrity,
    config: SafetyConfig,
    manifest: dict[str, str],
) -> None:
    """Require policy-bound dependency integrity verification."""

    try:
        validated_config = validate_policy_config(
            config
        )

        expected_digest = (
            validated_config.trusted_git_dependencies_sha256
        )

        if expected_digest is None:
            raise DependencyError(
                "Trusted dependency digest is missing."
            )

        if type(integrity) is not DispatchIntegrity:
            raise DependencyError(
                "Invalid integrity guard."
            )

        if integrity._config != validated_config:
            raise DependencyError(
                "Integrity configuration mismatch."
            )

        # Freeze the supplied manifest before verification.
        validated_manifest = validate_dependency_manifest(
            manifest
        )

        trusted_manifest = dict(validated_manifest)

        actual_digest = compute_dependency_digest(
            trusted_manifest
        )

        if not hmac.compare_digest(
            actual_digest,
            expected_digest,
        ):
            raise DependencyError(
                "Dependency manifest is not authorized."
            )

        guard = DependencyGuard(
            integrity,
            trusted_manifest,
        )


        guard.verify()

        verify_dependency_graph(
            integrity.executable,
            trusted_manifest,
        )

    except DependencyError:
        raise

    except Exception as exc:
        raise DependencyError(
            "Dependency authorization failed."
        ) from exc