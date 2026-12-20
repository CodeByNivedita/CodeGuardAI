"""Static map and failure-directed selection for supervised two-module repairs."""
import ast
import base64
import json
from collections import defaultdict

from codeguard.modules import impact, testguard as tg
from codeguard.modules.discovery import inspect_fixture, require
from codeguard.modules.repository_repair import parse

LABELS = {'English': 'Linked modules', 'Hindi': 'जुड़ी फ़ाइलें', 'Hinglish': 'Linked files'}
FORMS = {
    'English': ('diagnose linked tests', 'fix linked tests', 'apply verified linked fix'),
    'Hinglish': ('linked tests dhundo', 'linked tests fix karo', 'linked fix apply karo'),
    'Hindi': ('जुड़े टेस्ट खोजो', 'जुड़े टेस्ट ठीक करो', 'सत्यापित संयुक्त सुधार लागू करो'),
}
REQUESTS = {text: (lang, stage) for lang, forms in FORMS.items()
            for text, stage in zip(forms, ('diagnose', 'proposal', 'apply'))}
RULE = ('Infer both integer rules from names, code and examples. Preserve helper use. '
        'Do not hard-code the examples. Each fix must resolve its own failing example alone.')


def repository_map(root):
    identity = tg.identity(root)
    snap = tg.capture(root, identity)
    require(not snap.omitted)
    rows = list(zip(snap.paths, json.loads(snap.contents)))
    graph = impact.index(rows)
    modules = defaultdict(list)
    for path in snap.paths:
        modules[path[:-3].removesuffix('/__init__').replace('/', '.')].append(path)
    result = {}
    for path, encoded in rows:
        tree = ast.parse(base64.b64decode(encoded, validate=True).decode('utf-8-sig'))
        funcs = (ast.FunctionDef, ast.AsyncFunctionDef)
        classes = [{'name': c.name, 'line': c.lineno,
                    'methods': [m.name for m in c.body if isinstance(m, funcs)]}
                   for c in tree.body if isinstance(c, ast.ClassDef)]
        deps, unresolved = set(), set()
        package = path.split('/')[:-1]
        for node in tree.body:
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            for alias in node.names:
                if isinstance(node, ast.Import):
                    choices = [alias.name]
                else:
                    if node.level > len(package):
                        unresolved.add('invalid relative import')
                        continue
                    base = package[:len(package)-node.level+1] if node.level else []
                    mod = '.'.join(base + ([node.module] if node.module else []))
                    choices = [mod + '.' + alias.name, mod]
                for name in choices:
                    if name in modules:
                        if len(modules[name]) == 1:
                            deps.add(modules[name][0])
                        else:
                            unresolved.add(name)
                        break
                else:
                    unresolved.add(choices[-1])
        result[path] = dict(functions=graph['functions'][path], classes=classes,
                            imports=sorted(deps), external_or_unresolved=sorted(unresolved))
    reverse = {p: set() for p in result}
    for p, row in result.items():
        for dep in row['imports']:
            reverse[dep].add(p)
    for path, row in result.items():
        affected = sorted(impact.reach(reverse, path))
        row.update(dependents=affected, related_tests=[p for p in affected if
                   p.startswith('tests/') or p.split('/')[-1].startswith('test_')])
    require(tg.capture(root, identity) == snap)
    return dict(scope='Static Python associations only. No execution or coverage.',
                files=result, resolved_calls=graph['calls'], limitations=graph['issues'])


def inventory(root, identity):
    scope, payload = inspect_fixture(root, identity, linked=True)
    rows = json.loads(payload)[0]
    graph = impact.index(rows)
    require(not graph['issues'] and
            sorted((a, b) for a, b, _ in graph['calls']) == sorted(scope['imports'].items()))
    owners = sorted(set(scope['owners'].values()))
    require(all(scope['imports'][n.split('::')[0]] == p for n, p in scope['owners'].items()))
    scope.update(linked=True, request=RULE)
    return scope, payload, owners


def select(scope, rows, failed):
    from codeguard.modules.coordinated import dependency, source
    require(len(failed) == 2)
    owners = {scope['owners'][n] for n in failed}
    require(len(owners) == 2)
    caller, = [p for p in owners if scope['imports'].get(p) in owners]
    helper = scope['imports'][caller]
    for n in failed:
        require(any(scope['owners'][k] == scope['owners'][n] and
                    scope['inputs'][k] != scope['inputs'][n] for k in scope['checks'] if k not in failed))
    text = source(rows, caller).replace('\r\n', '\n')
    dependency(text)
    fn, link, _ = parse(text)
    require(link[0] == helper)
    return dict(scope, file=caller, function=fn.name), [helper, caller]


def check_edits(payload, targets):
    from codeguard.modules.coordinated import dependency, source
    rows = json.loads(payload)[0]
    for target in targets:
        text = source(rows, target).replace('\r\n', '\n')
        fn, _, _ = parse(text)
        require(any(isinstance(n, ast.Name) for n in ast.walk(fn.body[-1].value)))
        if target == targets[1]:
            dependency(text)
