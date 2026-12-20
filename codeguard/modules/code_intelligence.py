"""Build an ephemeral Python graph from fresh local inventory and bounded source."""
import base64
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path, PurePosixPath

from codeguard.modules.repository_doctor import inspect_repository
from codeguard.schemas.code_intelligence import Evidence, Intelligence
from codeguard.security.inventory import PRIVATE, identity
from codeguard.security.source_reader import SourceReader

EDGES = 2000
WORKER = Path(__file__).resolve().with_name("python_analyzer.py")


def parse_batch(files):
    # Trusted host interpreter, isolated stdlib, fixed worker, no shell or target arguments.
    payload = b"".join(base64.b64encode(data) + b"\n" for data in files)
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-S", str(WORKER)], cwd=WORKER.parent,
            input=payload, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=10, check=False,
        )
        lines = result.stdout.splitlines()
    except (OSError, subprocess.TimeoutExpired):
        lines = []
    for i in range(len(files)):
        try:
            yield json.loads(lines[i])
        except (IndexError, ValueError):
            yield [["parser limit", None]]


def module_parts(path):
    parts = path.with_suffix("").parts
    return parts[:-1] if path.name == "__init__.py" else parts


class Index:
    def __init__(self, paths, components):
        self.owner = {}
        self.roots = {}
        self.paths = defaultdict(set)
        self.prefixes = set()
        for path in paths:
            owner = next((p for p in path.parents if p in components), PurePosixPath("."))
            self.owner[path] = str(owner)
            relative = path.relative_to(owner)
            root = owner / "src" if relative.parts[0] == "src" else owner
            self.roots[path] = root
            for base in {root, owner}:
                parts = module_parts(path.relative_to(base))
                if parts:
                    self.paths[owner, parts].add(str(path))
                    self.prefixes.add((owner, parts[0]))

    def resolve(self, path, module, member):
        owner = PurePosixPath(self.owner[path])
        name = module.lstrip(".")
        level = len(module) - len(name)
        parts = tuple(name.split(".")) if name else ()
        if level:
            package = path.parent.relative_to(self.roots[path]).parts
            if level > len(package):
                return "unresolved local", ""
            parts = package[:len(package) - level + 1] + parts
        if len(self.paths.get((owner, parts), ())) > 1:
            return "ambiguous", ""
        keys = [parts]
        if member and member != "*":
            keys.insert(0, parts + (member,))
            # "from . import x" may be a re-export. Do not report __init__
            # as the resolved x module without a matching local file.
            if level and not name:
                keys.pop()
        for key in keys:
            matches = self.paths.get((owner, key), set())
            if len(matches) > 1:
                return "ambiguous", ""
            if matches:
                return "local", next(iter(matches))
        local = level or (parts and (owner, parts[0]) in self.prefixes)
        return ("unresolved local" if local else "external or unknown"), ""


def inspect_code(root, expected):
    inventory = inspect_repository(root, expected)
    reader = SourceReader()
    files = {}

    def collect(loc, name, data):
        files[PurePosixPath(loc) / name] = data

    reader.scan(root, expected, collect)
    index = Index(files, {PurePosixPath(c.location) for c in inventory.components})
    omissions = reader.omitted.union(inventory.omissions)
    entries, edges, gaps = [], [], []
    parsed = 0
    batches = parse_batch(files.values()) if files else ()
    for path, events in zip(files, batches):
        common = dict(component=index.owner[path], path=str(path))
        if path.name == "__main__.py":
            entries.append(Evidence(**common, line=None, rule="main module", status="observed"))
        complete = True
        for rule, line, *args in events:
            evidence = dict(**common, line=line, rule=rule)
            if rule in ("syntax", "encoding", "parser limit", "private import"):
                gaps.append(Evidence(**evidence, status="unknown"))
                complete = False
            elif rule in ("main guard", "FastAPI candidate"):
                entries.append(Evidence(**evidence, status="candidate" if args else "observed",
                                        binding_line=args[0] if args else None))
            elif len(edges) >= EDGES:
                omissions.add("Import limit reached")
            else:
                module, member, conditional = args
                if any(PRIVATE.search(s) or not s.isascii() for s in (module, member)):
                    gaps.append(Evidence(**common, line=line, rule="private import", status="unknown"))
                    continue
                status, target = (("dynamic", "") if rule == "dynamic"
                                  else index.resolve(path, module, member))
                edges.append(Evidence(**evidence, status=status, target=target,
                                      module=module + (" import " + member if member else ""),
                                      conditional=conditional))
        parsed += int(complete)
    if identity(root) != expected:
        raise PermissionError
    status = ("partial" if gaps or omissions else "complete" if files else
              "unsupported" if reader.files_seen else "empty")

    def ordered(items):
        return tuple(sorted(set(items), key=lambda e: (e.path, e.line or 0, e.rule, e.module)))

    return Intelligence(inventory=inventory, status=status, files_read=reader.read,
                        files_parsed=parsed, entries=ordered(entries), imports=ordered(edges),
                        gaps=ordered(gaps), omissions=tuple(sorted(omissions)))
