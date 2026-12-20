"""Local, conservative file dependencies. Never import project modules."""
import ast
import base64
import json
import re
from collections import defaultdict

from codeguard.execution.sandbox_snapshot import capture
from codeguard.modules.discovery import require


def reach(edges, start):
    seen, todo = set(), [start]
    while todo:
        node = todo.pop()
        if node not in seen:
            seen.add(node)
            todo.extend(edges[node] - seen)
    return seen - {start}


def index(rows, *, observe=None):
    require(0 < len(rows) <= 200 and len(dict(rows)) == len(rows))
    modules, definitions = defaultdict(list), defaultdict(set)
    trees, issues, calls = {}, set(), set()
    remaining = 50000
    for path, encoded in sorted(rows):
        require(re.fullmatch(r'[A-Za-z0-9_/]+\.py', path))
        module = path[:-3].removesuffix('/__init__').replace('/', '.')
        modules[module].append(path)
        tree = ast.parse(base64.b64decode(encoded, validate=True).decode('utf-8-sig'))
        trees[path] = tree
        for node in ast.walk(tree):
            remaining -= 1
            require(remaining >= 0)
            if isinstance(node, (ast.Import, ast.ImportFrom)) and node not in tree.body:
                issues.add('nested import')
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name in definitions[path] or node.decorator_list:
                    issues.add('ambiguous definition')
                definitions[path].add(node.name)
            elif not isinstance(node, (ast.Import, ast.ImportFrom)):
                issues.add('unsupported statement')
    if any(len(paths) != 1 for paths in modules.values()):
        issues.add('ambiguous module')
    edges = {p: set() for p in trees}
    reverse = {p: set() for p in trees}
    for path, tree in trees.items():
        names = {name: (path, name) for name in definitions[path]}
        for node in tree.body:
            if not isinstance(node, (ast.ImportFrom, ast.Import)):
                continue
            for alias in node.names:
                mod, symbol = alias.name, None
                if isinstance(node, ast.ImportFrom):
                    mod, symbol = node.module, alias.name
                    if node.level:
                        issues.add('relative import')
                        continue
                local = alias.asname or alias.name
                if local in names:
                    issues.add('ambiguous alias')
                if len(modules.get(mod, [])) != 1:
                    issues.add('unresolved import')
                    continue
                target = modules[mod][0]
                if symbol and symbol not in definitions[target]:
                    issues.add('unresolved symbol')
                names[local] = (target, symbol)
                edges[path].add(target)
                reverse[target].add(path)
        if observe is not None:
            observe(path, tree, names.copy())
        for node in ast.walk(tree):
            if isinstance(node, ast.arg) and node.arg in names or (
                    isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and node.id in names):
                issues.add('ambiguous binding')
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if isinstance(func, ast.Name):
                target, symbol = names.get(func.id, (None, None))
            elif isinstance(func, ast.Attribute) and isinstance(func.value, (ast.Name, ast.Attribute)):
                target, imported = names.get(ast.unparse(func.value), (None, None))
                symbol = func.attr if imported is None else None
            else:
                target = symbol = None
            if target and symbol in definitions[target]:
                calls.add((path, target, symbol))
            else:
                issues.add('unresolved dynamic call')
    require(sum(map(len, edges.values())) <= 2000)
    impacted = {p: sorted(reach(reverse, p)) for p in trees}
    for p in trees:
        if p in edges[p] or edges[p].intersection(impacted[p]):
            issues.add('cycle')
    return dict(functions={p: sorted(definitions[p]) for p in trees},
                dependencies={p: sorted(edges[p]) for p in trees},
                reverse={p: sorted(reverse[p]) for p in trees}, impact=impacted,
                tests={p: [q for q in paths if q.startswith('tests/') or
                           q.split('/')[-1].startswith('test_')] for p, paths in impacted.items()},
                calls=sorted(calls), issues=sorted(issues))


def crosscheck(rows, scope, targets):
    data = index(rows)
    require(not data['issues'])
    links = scope['imports']
    require(links[targets[1]] == targets[0] and set(scope['checks']) == set(scope['owners']))
    require(sorted((a, b) for a, b, _ in data['calls']) == sorted(links.items()))
    for check, owner in scope['owners'].items():
        path = check.split('::')[0]
        require(owner in targets and links[path] == owner and path in data['tests'][owner]
                and check.split('::')[-1] in data['functions'][path])


def advice(root, expected, label):
    try:
        snap = capture(root, expected)
        require(not snap.omitted)
        data = index(list(zip(snap.paths, json.loads(snap.contents))))
        require(capture(root, expected) == snap)
        lines = [label, 'Static associations only. No measured coverage.',
                 'Warnings: ' + (', '.join(data['issues']) or 'none')]
        for p in snap.paths:
            if data['impact'][p]:
                lines.append(p + ' -> ' + ', '.join(data['impact'][p][:8])
                             + ' | tests: ' + ', '.join(data['tests'][p][:8]))
        return '\n'.join(lines[:18])[:3000]
    except Exception:
        return 'Impact unavailable. Incomplete, changed or unsupported snapshot.'
