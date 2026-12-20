"""Read-only Python call and assertion analysis. No target imports or evaluation."""
import ast
import base64
import json
import re
from collections import defaultdict, deque

from codeguard.modules import testguard as tg
from codeguard.modules.discovery import require

FN = (ast.FunctionDef, ast.AsyncFunctionDef)
PATH = re.compile(r'(?:[A-Za-z0-9_]+/)*[A-Za-z0-9_]+\.py')


def walk(edges, start):
    distances = {start: 0}
    todo = deque([start])
    while todo:
        key = todo.popleft()
        for other in sorted(edges.get(key, ())):
            if other not in distances:
                distances[other] = distances[key] + 1
                todo.append(other)
    return distances


def is_test(key):
    path, *names = key.split('::')
    leaf = path.split('/')[-1]
    return ((leaf.startswith('test_') or leaf.endswith('_test.py'))
            and names[-1].startswith('test_')
            and (len(names) == 1 or names[0].startswith('Test')))


class Index:
    def __init__(self, files):
        require(0 < len(files) <= 200)
        self.funcs, self.classes, self.names = {}, {}, {}
        self.edges, self.reverse = defaultdict(set), defaultdict(set)
        self.locations, self.issues = {}, set()
        self.work = 100000
        modules, trees = {}, {}
        remaining = 50000
        for path, text in sorted(files.items()):
            require(PATH.fullmatch(path) and len(path) <= 256)
            module = path[:-3].removesuffix('/__init__').replace('/', '.')
            require(module not in modules)
            modules[module] = path
            tree = trees[path] = ast.parse(text)
            for _ in ast.walk(tree):
                remaining -= 1
                require(remaining >= 0)
        for path, tree in trees.items():
            names = self.names[path] = {}
            for node in tree.body:
                if isinstance(node, (ast.ImportFrom, ast.Import)):
                    package = path.split('/')[:-1]
                    level = getattr(node, 'level', 0)
                    require(level <= len(package))
                    prefix = package[:len(package)-level+1] if level else []
                    for alias in node.names:
                        require(alias.name != '*')
                        if isinstance(node, ast.Import):
                            mod = alias.name if alias.asname else alias.name.split('.')[0]
                            local, ref = alias.asname or mod, modules.get(mod)
                        else:
                            mod = '.'.join(prefix + ([node.module] if node.module else []))
                            local = alias.asname or alias.name
                            sub = modules.get(mod + '.' + alias.name)
                            ref = sub or (mod in modules and modules[mod] + '::' + alias.name)
                        require(local not in names)
                        names[local] = ref or None
                elif isinstance(node, FN + (ast.ClassDef,)):
                    require(node.name not in names)
                    key = names[node.name] = path + '::' + node.name
                    if isinstance(node, FN):
                        self.funcs[key] = node
                    else:
                        self.classes[key] = node
                        if node.bases or node.keywords or node.decorator_list:
                            self.issues.add(key + ' dynamic class')
                        for method in node.body:
                            if isinstance(method, FN):
                                name = key + '::' + method.name
                                require(name not in self.funcs)
                                self.funcs[name] = method
                            elif not isinstance(method, (ast.Pass, ast.Expr)):
                                self.issues.add(key + ' class binding')
                elif not isinstance(node, (ast.Expr, ast.Pass)):
                    self.issues.add(path + ' module binding')
        require(len(self.funcs) <= 1500)
        for alias_map in self.names.values():
            for ref in alias_map.values():
                if ref and ref.count('::') == 1 and ref not in self.classes and ref not in self.funcs:
                    self.issues.add('unresolved imported symbol')
        for key, fn in self.funcs.items():
            self.analyze(key, fn)

    def analyze(self, key, fn):
        path = key.split('::')[0]
        owner = key.rsplit('::', 1)[0] if key.count('::') == 2 else None
        args = fn.args
        params = [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg]
        local = {p.arg: None for p in params if p}
        if owner and params[0] and params[0].arg in ('self', 'cls'):
            local[params[0].arg] = owner
        aliases = self.names[path]
        for binding in ast.walk(fn):
            if isinstance(binding, ast.Name) and isinstance(binding.ctx, ast.Store):
                local.setdefault(binding.id, None)
        values = {}
        if fn.decorator_list:
            self.issues.add(key + ' decorated')

        def resolve(expr):
            if isinstance(expr, ast.Name):
                return local.get(expr.id, aliases.get(expr.id))
            if isinstance(expr, ast.Attribute):
                base = resolve(expr.value)
                if base:
                    return base + '::' + expr.attr
            if isinstance(expr, ast.Call):
                name = resolve(expr.func)
                if name in self.classes:
                    return name
            return None

        for stmt in fn.body:
            if not isinstance(stmt, (ast.Assert, ast.Assign, ast.AnnAssign, ast.Expr,
                                     ast.Return, ast.Pass, ast.Raise)):
                self.issues.add(key + ' unsupported control flow')
                break
            found = set()
            if isinstance(stmt, ast.Assert) and (key, stmt.lineno) in self.locations:
                raise ValueError('Ambiguous assertion line')
            for node in ast.walk(stmt.test if isinstance(stmt, ast.Assert) else stmt):
                if isinstance(node, (ast.Lambda, ast.comprehension, ast.NamedExpr)):
                    self.issues.add(key + ' dynamic scope')
                    return
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                    refs = values.get(node.id, ())
                    self.work -= len(refs)
                    require(self.work >= 0)
                    found.update(refs)
                if isinstance(node, ast.Call):
                    target = resolve(node.func)
                    if target in self.classes:
                        target += '::__init__'
                        if target not in self.funcs:
                            continue
                    if target in self.funcs:
                        found.add(target)
                        self.edges[key].add(target)
                        self.reverse[target].add(key)
                    else:
                        self.issues.add(f'{key}:{node.lineno} unresolved call')
            if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
                binding = resolve(stmt.value)
                self.work -= len(targets) * len(found)
                require(self.work >= 0)
                for dest in targets:
                    if isinstance(dest, ast.Name):
                        local[dest.id] = binding
                        values[dest.id] = found.copy()
                    elif not isinstance(dest, ast.Attribute):
                        self.issues.add(key + ' unsupported binding')
                        return
            if isinstance(stmt, (ast.Return, ast.Raise)):
                break
            if isinstance(stmt, ast.Assert):
                self.locations[key, stmt.lineno] = sorted(found)

    def report(self, test='', line=0):
        require(type(line) is int and line >= 0 and (test or not line))
        result = dict(mode='STATIC ONLY | no execution, edits or approval | LIVE PUBLICATION BLOCKED',
                      classes={key: node.lineno for key, node in self.classes.items()},
                      symbols={key: dict(line=fn.lineno, end=fn.end_lineno,
                                        calls=sorted(self.edges[key]), callers=sorted(self.reverse[key]))
                               for key, fn in self.funcs.items()}, limitations=sorted(self.issues))
        if not test:
            return result
        require(test in self.funcs and is_test(test))
        matches = [(n, calls) for (key, n), calls in self.locations.items()
                   if key == test and (not line or line == n)]
        require(len(matches) == 1)
        n, calls = matches[0]
        starts = [k for k in calls if not is_test(k)]
        require(len(starts) <= 32)
        distance = {}
        for k in starts:
            for dep, depth in walk(self.edges, k).items():
                distance[dep] = min(depth, distance.get(dep, depth))
        require(len(distance) <= 128)
        related = set()
        candidates = []
        for key in sorted(distance, key=lambda k: (distance[k], k)):
            if is_test(key):
                continue
            upstream = walk(self.reverse, key)
            controls = sorted(k for k in upstream if is_test(k) and k != test)
            related.update(controls)
            fn = self.funcs[key]
            candidates.append(dict(symbol=key, depth=distance[key],
                                   role='assertion input' if distance[key] == 0 else 'downstream dependency',
                                   related_test_count=len(controls),
                                   inspect_lines=[s.lineno for s in fn.body if isinstance(
                                       s, (ast.Return, ast.Assign, ast.AnnAssign, ast.If, ast.Raise))]))
        assertion = next(s for s in self.funcs[test].body
                         if isinstance(s, ast.Assert) and s.lineno == n)
        comparison = assertion.test
        operators = ([type(op).__name__ for op in comparison.ops]
                     if isinstance(comparison, ast.Compare) else [])
        result['plan'] = dict(operators=operators,reported_test=test, assertion_line=n, candidates=candidates,
                              related_tests=sorted(related - {test}),
                              status='REVIEW' if candidates and not self.issues else 'INCONCLUSIVE',
                              basis='User-selected assertion. Static candidates only. Cause unconfirmed.',
                              next_steps=['Confirm the reported failure on the same snapshot.',
                                          'Inspect argument binding and return values in candidate order.',
                                          'Review unresolved calls before proposing any edit.',
                                          'Preserve tests and request separate approval for isolated checks.'])
        return result


def inspect(root, test='', line=0, snapshot=''):
    identity = tg.identity(root)
    snap = tg.capture(root, identity)
    require(not snap.omitted and (not snapshot or snapshot == snap.digest))
    files = {p: base64.b64decode(v, validate=True).decode('utf-8-sig')
             for p, v in zip(snap.paths, json.loads(snap.contents), strict=True)}
    report = Index(files).report(test, line)
    require(tg.capture(root, identity) == snap)
    return dict(snapshot=snap.digest, **report)
