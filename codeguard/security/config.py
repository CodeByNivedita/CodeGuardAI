import hashlib
import json

from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError, model_validator

from codeguard.core.context import (
    ContextError,
    canonicalize_root,
)
from codeguard.schemas.actions import StrictModel


MAX_CONFIG_BYTES = 65536


class PolicyConfigError(ValueError):
    """Raised when policy configuration is invalid."""


class SafetyConfig(StrictModel):
    """Strict, immutable safety policy configuration."""

    schema_version: Literal[1]

    policy_version: Literal["1.0.0"]

    default_decision: Literal["DENY"]

    allowed_operations: tuple[
        Literal["git_status", "current_branch"],
        ...,
    ] = Field(max_length=2)

    trusted_roots: tuple[str, ...] = Field(
        max_length=32,
    )

    trusted_git_executable: str | None = Field(
        min_length=1,
        max_length=4096,
    )

    trusted_git_sha256: str | None = Field(
        pattern=r"^[a-f0-9]{64}$",
    )

    permit_ttl_seconds: int = Field(
        ge=1,
        le=60,
    )
    trusted_git_dependencies_sha256: str | None = Field(
        default=None,
        pattern=r"^[a-f0-9]{64}$",
    )

    @model_validator(mode="before")
    @classmethod
    def validate_schema_version(cls, data):
        if isinstance(data, dict):
            if type(data.get("schema_version")) is not int:
                raise ValueError(
                    "Invalid schema version."
                )

        return data

    @model_validator(mode="after")
    def validate_policy(self) -> "SafetyConfig":

        if len(set(self.allowed_operations)) != len(
            self.allowed_operations
        ):
            raise ValueError(
                "Duplicate operations are forbidden."
            )

        validated_roots: set[Path] = set()

        for root in self.trusted_roots:

            if not root.strip() or len(root) > 4096:
                raise ValueError(
                    "Invalid trusted root."
                )

            path = Path(root)

            if not path.is_absolute():
                raise ValueError(
                    "Trusted roots must be absolute."
                )

            try:
                canonical = canonicalize_root(root)

            except (ContextError, OSError) as exc:
                raise ValueError(
                    "Unsafe trusted root."
                ) from exc

            if str(canonical) != root:
                raise ValueError(
                    "Trusted root must be canonical."
                )

            if canonical == Path(canonical.anchor):
                raise ValueError(
                    "Filesystem roots cannot be trusted."
                )

            if canonical in validated_roots:
                raise ValueError(
                    "Duplicate trusted root."
                )

            validated_roots.add(canonical)

        executable = self.trusted_git_executable
        digest = self.trusted_git_sha256

        if (executable is None) != (digest is None):
            raise ValueError(
                "Git executable and digest must "
                "be configured together."
            )

        if executable is not None:

            if "\x00" in executable:
                raise ValueError(
                    "Invalid executable path."
                )

            path = Path(executable)

            if not path.is_absolute():
                raise ValueError(
                    "Git executable must be absolute."
                )

            if ".." in path.parts:
                raise ValueError(
                    "Executable traversal is forbidden."
                )

            if path.drive.startswith("\\\\"):
                raise ValueError(
                    "Network executable paths are forbidden."
                )

            if path.name.lower() not in ("git", "git.exe"):
                raise ValueError(
                    "Unsupported Git executable name."
                )

            if str(path) != executable:
                raise ValueError(
                    "Executable path must be normalized."
                )

        return self


def _reject_duplicate_keys(
    pairs: list[tuple[str, object]],
) -> dict[str, object]:
    """Reject repeated JSON configuration keys."""

    result: dict[str, object] = {}

    for key, value in pairs:

        if key in result:
            raise PolicyConfigError(
                "Duplicate configuration key."
            )

        result[key] = value

    return result


def parse_policy_config(
    raw_config: str,
) -> SafetyConfig:
    """Parse explicitly supplied trusted configuration."""

    if type(raw_config) is not str:
        raise PolicyConfigError(
            "Configuration must be a string."
        )

    if not raw_config.strip():
        raise PolicyConfigError(
            "Configuration cannot be empty."
        )

    if len(raw_config) > MAX_CONFIG_BYTES:
        raise PolicyConfigError(
            "Configuration exceeds size limit."
        )

    try:
        if len(raw_config.encode("utf-8")) > MAX_CONFIG_BYTES:
            raise PolicyConfigError(
                "Configuration exceeds size limit."
            )

        data = json.loads(
            raw_config,
            object_pairs_hook=_reject_duplicate_keys,
        )

    except PolicyConfigError:
        raise

    except (ValueError, UnicodeError, RecursionError) as exc:
        raise PolicyConfigError(
            "Malformed JSON configuration."
        ) from exc

    if type(data) is not dict:
        raise PolicyConfigError(
            "Configuration must be a JSON object."
        )

    for key in ("allowed_operations", "trusted_roots"):

        if type(data.get(key)) is not list:
            raise PolicyConfigError(
                "Configuration requires JSON arrays."
            )

        data[key] = tuple(data[key])

    try:
        return SafetyConfig.model_validate(
            data,
            strict=True,
        )

    except (ValidationError, OSError, RuntimeError) as exc:
        raise PolicyConfigError(
            "Invalid safety configuration."
        ) from exc


def validate_policy_config(
    config: SafetyConfig,
) -> SafetyConfig:
    """Revalidate configuration before authorization."""

    if type(config) is not SafetyConfig:
        raise PolicyConfigError(
            "Untrusted configuration type."
        )

    try:
        fields = vars(config)

        if set(fields) != set(SafetyConfig.model_fields):
            raise PolicyConfigError(
                "Unexpected configuration fields."
            )

        return SafetyConfig.model_validate(
            dict(fields),
            strict=True,
        )

    except (ValidationError, OSError, RuntimeError) as exc:
        raise PolicyConfigError(
            "Policy configuration validation failed."
        ) from exc


def compute_policy_hash(
    config: SafetyConfig,
) -> str:
    """Generate a deterministic SHA-256 policy digest."""

    validated = validate_policy_config(config)

    payload = validated.model_dump(mode="json")

        # Preserve existing policy hashes for legacy configurations.
    if payload["trusted_git_dependencies_sha256"] is None:
        del payload["trusted_git_dependencies_sha256"]

    payload["allowed_operations"] = sorted(
        payload["allowed_operations"]
    )

    payload["trusted_roots"] = sorted(
        payload["trusted_roots"]
    )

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