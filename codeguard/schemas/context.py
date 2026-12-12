from typing import Literal
from pydantic import Field
from codeguard.schemas.actions import StrictModel

class ToolInfo(StrictModel):
    name: Literal["python", "git", "docker", "node", "npm"]
    path: str | None = Field(
        default=None,
        max_length=4096,
    )

    @property
    def available(self) -> bool:
        return self.path is not None


class GitContext(StrictModel):
    repository_status: Literal[
        "detected",
        "not_detected",
        "unsupported",
        "unknown",
    ] = "unknown"

    branch: str | None = Field(
        default=None,
        max_length=1024,
    )

    is_dirty: bool | None = None


class ProjectContext(StrictModel):
    schema_version: Literal[1] = 1

    project_id: str = Field(
        pattern=r"^[a-f0-9]{64}$",
    )

    canonical_root: str = Field(
        min_length=1,
        max_length=4096,
    )

    os: str = Field(min_length=1, max_length=128)

    os_version: str = Field(max_length=128)

    architecture: str = Field(max_length=128)

    python_version: str = Field(max_length=64)

    shell: Literal[
        "powershell",
        "cmd",
        "bash",
        "zsh",
        "unknown",
    ] = "unknown"

    language: Literal[
        "python",
        "javascript",
        "typescript",
        "mixed",
        "unknown",
    ] = "unknown"

    manifests: tuple[str, ...] = Field(
        default=(),
        max_length=32,
    )

    available_tools: tuple[ToolInfo, ...] = Field(
        default=(),
        max_length=5,
    )

    git: GitContext = Field(
        default_factory=GitContext,
    )