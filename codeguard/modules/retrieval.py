"""Request-local static evidence. Never retain AST nodes or source in records."""
import ast
import json
import re
import warnings
from collections import defaultdict, deque
from dataclasses import dataclass

from codeguard.execution.sandbox_snapshot import capture
from codeguard.modules.impact import index
from codeguard.security.inventory import safe_name


def check(condition):
    if not condition:
        raise ValueError("Unsupported or ambiguous repository evidence")


def valid(name):
    return isinstance(name, str) and bool(re.fullmatch(r'[a-zA-Z_]\w{0,63}', name, re.ASCII)
                                          and safe_name(name))


@dataclass(frozen=True, order=True)
class Record:
    path: str
    start: int
    end: int
    symbol: str
    kind: str
    target: tuple[str, str] | None = None
    distance: int = 0

    def label(self):
        return f"{self.path}:{self.start}-{self.end} [{self.symbol}]"


@dataclass(frozen=True)
class Selection:
    digest: str
    query: str
    mode: str
    records: tuple[Record, ...]
    excluded: int
    truncated: int
    cycle: bool


def collect(snapshot):
    check(not snapshot.omitted and len(snapshot.paths) <= 200)
    records = []
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)

    def add(node, path, name, kind, target=None):
        check(valid(name) and len(records) < 4096)
        records.append(Record(path, node.lineno, node.end_lineno, name, kind, target))

    def observe(path, tree, bindings):
        check(len(path) <= 160 and all(valid(part) for part in path[:-3].split('/')))
        check(all(valid(part) for key in bindings for part in key.split('.')))
        for item in tree.body:
            if isinstance(item, (ast.Import, ast.ImportFrom)):
                for alias in item.names:
                    key = alias.asname or alias.name
                    target, symbol = bindings[key]
                    add(item, path, key.split('.')[-1], 'import', (target, symbol or ''))
                continue
            check(isinstance(item, functions) and not item.decorator_list)
            check(not getattr(item, 'type_params', ()))
            # Defaults and annotations execute outside the function body.
            metadata = [item.args] + ([item.returns] if item.returns else [])
            check(not any(isinstance(n, ast.Call) for part in metadata for n in ast.walk(part)))
            add(item, path, item.name, 'definition')
            for node in ast.walk(item):
                if node is item:
                    continue
                check(not isinstance(node, (*functions, ast.ClassDef, ast.Lambda, ast.Global,
                                            ast.Nonlocal, ast.Match, ast.ExceptHandler, ast.Delete)))
                if not isinstance(node, ast.Call):
                    continue
                fn = node.func
                if isinstance(fn, ast.Name):
                    target, symbol = bindings[fn.id]
                else:
                    check(isinstance(fn, ast.Attribute))
                    target, imported = bindings[ast.unparse(fn.value)]
                    check(imported is None)
                    symbol = fn.attr
                check(valid(symbol))
                add(node, path, item.name, 'call', (target, symbol))

    check(len({path.casefold() for path in snapshot.paths}) == len(snapshot.paths))
    rows = list(zip(snapshot.paths, json.loads(snapshot.contents), strict=True))
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        data = index(rows, observe=observe)
    check(set(data['issues']) <= {'cycle'})
    check({(r.path, *r.target) for r in records if r.kind == 'call'} == set(data['calls']))
    return records, bool(data['issues'])


def select(snapshot, query, mode):
    check(valid(query) and mode in ('definition', 'callers', 'tests', 'search'))
    records, cycle = collect(snapshot)
    definitions = {(r.path, r.symbol): r for r in records if r.kind == 'definition'}
    matches = [key for key in definitions if key[1] == query]
    check(len(matches) <= 1)
    reverse = defaultdict(list)
    for row in records:
        if row.kind == 'call':
            reverse[row.target].append(row)
    ranked = {}
    if matches:
        root = matches[0]
        ranked[definitions[root]] = 0
        queue, seen = deque([(root, 0)]), {root}
        while queue and mode != 'definition':
            key, depth = queue.popleft()
            for edge in reverse[key]:
                caller = edge.path, edge.symbol
                if mode == 'callers':
                    ranked[edge] = 1
                    continue
                if caller in seen:
                    continue
                seen.add(caller)
                queue.append((caller, depth + 1))
                if mode == 'tests':
                    if edge.symbol.startswith('test_') and (
                            edge.path.startswith('tests/') or edge.path.split('/')[-1].startswith('test_')):
                        test = definitions[caller]
                        ranked[Record(test.path, test.start, test.end, test.symbol,
                                      'test', root, depth + 1)] = depth + 1
                else:
                    ranked[edge] = 2 + depth
    if mode == 'search':
        for row in records:
            if row.kind != 'call' and query.casefold() in row.symbol.casefold():
                ranked.setdefault(row, 1)
            elif matches and row.kind == 'import' and row.target in (matches[0], (matches[0][0], '')):
                ranked[row] = 2
    check(ranked and (mode not in ('tests', 'callers') or len(ranked) > 1))
    ordered = sorted(ranked, key=lambda r: (ranked[r], r))
    return Selection(snapshot.digest, query, mode, tuple(ordered[:10]),
                     len(records) - len(ordered), max(0, len(ordered) - 10), cycle)


def validate(root, expected, selection):
    check(select(capture(root, expected), selection.query, selection.mode) == selection)


def retrieve(root, expected, query, mode='search', *, adapter='local'):
    check(adapter in ('local', 'langchain') and valid(query))
    try:
        result = select(capture(root, expected), query, mode)
        output = _documents(result) if adapter == 'langchain' else result
        validate(root, expected, result)
        return output
    except Exception:
        raise ValueError("Evidence or requested adapter unavailable") from None


def _documents(selection):
    """Data-only bridge. Never invoke a Runnable, callback manager or tracer."""
    import os
    if any(os.environ.get(key) for key in ('LANGCHAIN_TRACING', 'LANGCHAIN_TRACING_V2',
                                            'LANGSMITH_TRACING', 'LANGSMITH_TRACING_V2')):
        raise ValueError('Tracing settings present')
    from langchain_core.documents import Document

    return tuple(Document(page_content=row.label(), metadata={
        'snapshot': selection.digest, 'kind': row.kind, 'path': row.path,
        'start': row.start, 'end': row.end, 'symbol': row.symbol,
        'target': list(row.target) if row.target else None, 'distance': row.distance,
    }) for row in selection.records)
