"""Transient static evidence, independent of Inventory v1."""
from typing import Literal

from codeguard.schemas.actions import StrictModel
from codeguard.schemas.inventory import Inventory


class Evidence(StrictModel):
    component: str
    path: str
    line: int | None
    rule: Literal["main module", "main guard", "FastAPI candidate", "import",
                  "from", "dynamic", "syntax", "encoding", "parser limit", "private import"]
    module: str = ""
    target: str = ""
    status: Literal["observed", "candidate", "local", "ambiguous", "external or unknown",
                    "unresolved local", "dynamic", "unknown"]
    conditional: bool = False
    binding_line: int | None = None


class Intelligence(StrictModel):
    schema_version: Literal[1] = 1
    inventory: Inventory
    status: Literal["complete", "empty", "partial", "unsupported"]
    files_read: int
    files_parsed: int
    entries: tuple[Evidence, ...]
    imports: tuple[Evidence, ...]
    gaps: tuple[Evidence, ...]
    omissions: tuple[str, ...]
    limitations: tuple[str, ...] = (
        "Python only. Other technologies have inventory coverage only.",
        "Static candidates do not prove startup, installation, reachability or readiness.",
        "No runtime search path, re-export or arbitrary dynamic binding evaluation.",
    )
