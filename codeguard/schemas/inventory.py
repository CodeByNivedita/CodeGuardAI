"""Ephemeral inventory contracts. No raw manifest data."""
from typing import Literal
from codeguard.schemas.actions import StrictModel


class Dependency(StrictModel):
    name: str
    constraint: str
    evidence: str


class Component(StrictModel):
    location: str
    files: tuple[str, ...]
    signals: tuple[str, ...]
    dependencies: tuple[Dependency, ...]
    findings: tuple[str, ...]


class Inventory(StrictModel):
    schema_version: Literal[1] = 1
    project: str
    status: Literal["complete", "empty", "unsupported", "partial"]
    components: tuple[Component, ...]
    entries: int
    manifests_read: int
    dependency_count: int
    omissions: tuple[str, ...]
    limitations: tuple[str, ...] = (
        "Tests not run. Installation, builds and production readiness unknown.",
        "Local declarations and filenames only. Private, generated and dependency folders excluded.",
    )
