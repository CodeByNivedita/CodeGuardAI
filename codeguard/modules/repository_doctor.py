"""Inventory only. Never resolve packages or import project modules."""
import json
import re
from pathlib import PurePosixPath
from codeguard.schemas.inventory import Component, Dependency, Inventory
from codeguard.security.inventory import Reader, PRIVATE, SUFFIX, label

try:
    import tomllib
except ImportError:
    tomllib = None

FRAMEWORKS = {"fastapi": "FastAPI", "next": "Next.js", "react": "React"}
GROUPS = ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")
VERSION = re.compile(r"(?:[~^<>=!*\dvxX. ,|+-]{1,64}|latest)")
NAME = re.compile(r"(?:@[a-z0-9_-]+/)?[a-z0-9][a-z0-9_.-]*", re.I)


def invalid_number(_):
    raise ValueError


def unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError
    return obj


def declarations(file, data):
    text = data.decode("utf-8-sig")
    if file == "package.json":
        obj = json.loads(text, object_pairs_hook=unique,
                         parse_constant=invalid_number)
        for group in GROUPS:
            for name, version in obj.get(group, {}).items():
                yield group, name, version
        return
    if file == "pyproject.toml":
        if tomllib is None:
            raise NotImplementedError
        obj = tomllib.loads(text)
        project = obj.get("project", {})
        if "dependencies" in project.get("dynamic", []) or "poetry" in obj.get("tool", {}):
            yield "unsupported", "", ""
        rows = project.get("dependencies", [])
        extras = project.get("optional-dependencies", {})
        if not isinstance(rows, list) or not all(isinstance(v, list) for v in extras.values()):
            raise ValueError
        groups = [("project.dependencies", rows)]
        groups.extend(("project.optional-dependencies", v) for v in extras.values())
    else:
        groups = [("requirement", text.splitlines())]
    for group, lines in groups:
        for line in lines:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            match = re.fullmatch(r"([a-zA-Z0-9_.-]+)(?:\[[\w., -]+\])?\s*(.*)", line)
            if match and not (match[2] and match[2][0] not in "<>=!~"):
                yield group, *match.groups()
            else:
                yield group, "", ""


def inspect_repository(root, expected):
    reader = Reader()
    files, languages, deps = {}, {}, {}
    count = 0

    def visit(loc, name, data):
        nonlocal count
        if name in SUFFIX:
            languages.setdefault(loc, set()).add(name)
            return
        files.setdefault(loc, set()).add(name)
        if data is None:
            return
        path = str(PurePosixPath(loc) / name)
        pending = []
        try:
            for group, package, version in declarations(name, data):
                if count >= 2000:
                    reader.omitted.add(f"{path} · declaration limit")
                    break
                count += 1
                if (not isinstance(version, str) or len(package) > 100 or not NAME.fullmatch(package)
                        or PRIVATE.search(package) or (version and not VERSION.fullmatch(version))):
                    reader.omitted.add(f"{path} · unsupported or private declaration")
                    continue
                pending.append(Dependency(name=package, constraint=version or "unspecified",
                                          evidence=f"{name} · {group}"))
        except NotImplementedError:
            reader.omitted.add(f"{path} · TOML unavailable")
        except (TypeError, ValueError, AttributeError, RecursionError, OverflowError):
            reader.omitted.add(f"{path} · malformed manifest")
        else:
            deps.setdefault(loc, []).extend(pending)

    reader.scan(root, expected, visit)
    signals = {}
    for folder, extensions in languages.items():
        path = PurePosixPath(folder)
        owner = next((str(p) for p in (path, *path.parents) if str(p) in files), ".")
        files.setdefault(owner, set())
        for ext in extensions:
            signals.setdefault(owner, set()).add(f"{SUFFIX[ext]} · {ext} files")
    components = []
    for loc, found in sorted(files.items()):
        evidence = signals.get(loc, set())
        findings = []
        for marker, technology in (("pyproject.toml", "Python"), ("requirements.txt", "Python"),
                                   ("package.json", "Node.js"), ("tsconfig.json", "TypeScript config"),
                                   ("Dockerfile", "Docker")):
            if marker in found:
                evidence.add(f"{technology} · {marker}")
        seen = set()
        for dep in deps.get(loc, []):
            key = dep.name.lower()
            node = dep.evidence.startswith("package.json")
            if key in FRAMEWORKS and node == (key != "fastapi") and key not in seen:
                evidence.add(f"{FRAMEWORKS[key]} declared · {dep.evidence}.{key}")
                seen.add(key)
        locks = {"package-lock.json", "pnpm-lock.yaml", "yarn.lock"} & found
        if "package.json" in found and not locks and not reader.omitted:
            findings.append("NO_LOCAL_LOCK · No recognized Node lockfile here. Check workspace root.")
        if len(locks) > 1:
            findings.append("MULTIPLE_LOCKS · Confirm which package manager applies.")
        if not evidence:
            evidence.add("Framework unknown")
        components.append(Component(location=loc, files=tuple(sorted(found)), signals=tuple(sorted(evidence)),
                                    dependencies=tuple(deps.get(loc, [])), findings=tuple(findings)))
    status = ("partial" if reader.omitted else "complete" if components else
              "unsupported" if reader.files_seen else "empty")
    return Inventory(project=label(root), status=status, components=tuple(components),
                     entries=reader.entries, manifests_read=reader.read,
                     dependency_count=sum(len(c.dependencies) for c in components),
                     omissions=tuple(sorted(reader.omitted)))
