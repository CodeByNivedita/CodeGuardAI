"""Closed, non-executing grammar for small integer business rules."""
import ast
import re
import sys

from codeguard.llm.advice import safe
from codeguard.modules.discovery import require, number

MODULE = r'[a-z][a-z0-9_]{0,30}'
PATH = re.compile(rf'(?:{MODULE}/){{1,3}}(?:{MODULE}|__init__)\.py')
TOPICS = {
    'discount limit': ('discount', 'छूट की सीमा', 'Cap the calculated discount at the limit.'),
    'shipping fee': ('shipping', 'शिपिंग शुल्क', 'Correct the shipping fee calculation.'),
    'late fee': ('late', 'विलंब शुल्क', 'Correct the late fee calculation.'),
}


def imported(node):
    require(isinstance(node, ast.ImportFrom) and not node.level and node.module
            and len(node.names) == 1 and not node.names[0].asname)
    return node.module.replace('.', '/') + '.py', node.names[0].name


def expression(node, names):
    nodes = list(ast.walk(node))
    require(len(nodes) <= 40)
    for item in nodes:
        require(isinstance(item, (ast.Name, ast.Load, ast.Constant, ast.BinOp, ast.UnaryOp,
                                  ast.Add, ast.Sub, ast.Mult, ast.FloorDiv, ast.Mod, ast.USub,
                                  ast.UAdd, ast.IfExp, ast.Compare, ast.Lt, ast.LtE, ast.Gt,
                                  ast.GtE, ast.Eq, ast.NotEq)))
        if isinstance(item, ast.Name):
            require(item.id in names)
        if isinstance(item, ast.Constant):
            require(number(item))


def parse(text):
    require(len(text) <= 1800 and safe(text) and text.isascii() and text.endswith('\n')
            and not any(x in text for x in ('#', ';', '__', '\\', '\r', '\t')))
    body = ast.parse(text).body
    require(len(body) in (1, 2))
    dependency = imported(body[0]) if len(body) == 2 else None
    fn = body[-1]
    require(isinstance(fn, ast.FunctionDef) and not fn.decorator_list and not fn.returns
            and not getattr(fn, 'type_params', ()) and not fn.name.startswith(('test', 'pytest'))
            and 1 <= len(fn.body) <= 5)
    args = fn.args
    names = {a.arg for a in args.args}
    require(1 <= len(names) == len(args.args) <= 5 and not any(a.annotation for a in args.args)
            and not any((args.vararg, args.kwarg, args.defaults, args.kwonlyargs, args.posonlyargs)))
    call = None
    for stmt in fn.body[:-1]:
        require(isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name) and stmt.targets[0].id not in names)
        value = stmt.value
        if isinstance(value, ast.Call):
            require(dependency and call is None and isinstance(value.func, ast.Name)
                    and value.func.id == dependency[1] and not value.keywords
                    and all(isinstance(a, ast.Name) and a.id in names for a in value.args))
            call = value
        else:
            expression(value, names)
        names.add(stmt.targets[0].id)
    if dependency:
        require(call and dependency[1] not in names | {fn.name})
    ret = fn.body[-1]
    require(isinstance(ret, ast.Return) and ret.lineno == ret.end_lineno == len(text.splitlines())
            and text.splitlines()[-1].startswith('    return '))
    expression(ret.value, names)
    return fn, dependency, call


def signature(text):
    fn, _, _ = parse(text)
    return text[:-1].rsplit('\n', 1)[0], ast.dump(fn.body[-1].value)


def analyze(texts, goal, *, linked=False):
    modules, tests, links = {}, {}, {}
    for path, text in texts.items():
        require(PATH.fullmatch(path))
        parts = path.split('/')
        name = parts[-1]
        require(parts[0] not in sys.stdlib_module_names and parts[0] not in ('pytest', 'codeguard'))
        require(name not in ('conftest.py', 'setup.py', 'settings.py', 'config.py')
                and not name.endswith('_test.py'))
        if parts[0] == 'tests':
            require(name.startswith('test_') and name not in tests)
            tests[name] = path
            continue
        require(not any(p.startswith(('test', 'pytest')) for p in parts))
        for i in range(1, len(parts)):
            require('/'.join(parts[:i]) + '/__init__.py' in texts)
        if name == '__init__.py':
            require(not text.strip() and path[:-12] + '.py' not in texts)
        else:
            modules[path] = parse(text)
    require(1 <= len(modules) <= 8 and tests)
    for path, (_, dep, call) in modules.items():
        if dep:
            require(dep[0] in modules)
            helper, other, _ = modules[dep[0]]
            require(not other and helper.name == dep[1] and len(helper.args.args) == len(call.args))
            links[path] = dep[0]
    for path in tests.values():
        tree = ast.parse(texts[path])
        require(tree.body)
        file, symbol = imported(tree.body[0])
        require(file in modules and modules[file][0].name == symbol)
        links[path] = file
    candidates = set(links[p] for p in tests.values())
    if linked:
        require(goal is None and any(links.get(c) in candidates for c in candidates))
        return None, {p: value[0] for p, value in modules.items()}, links, tuple(tests.values())
    if goal is not None:
        from codeguard.modules.terminal_repair import ROUTES
        phrase = ' '.join(goal.lower().split()).rstrip('.।')
        op = ROUTES.get(phrase, (None,))[0]
        for topic, (_, _, instruction) in TOPICS.items():
            if goal == instruction:
                op = topic
        require(op in TOPICS)
        token = TOPICS[op][0]
        candidates = {p for p in candidates if token in modules[p][0].name.split('_')}
    file, = candidates
    return file, {p: value[0] for p, value in modules.items()}, links, tuple(tests.values())


def check_layout(root, expected, *, stage=None):
    """Reject unreviewed project inputs, including pytest and dependency config."""
    import os
    from codeguard.security.inventory import Reader, IGNORE

    class Layout(Reader):
        def walk(self, root, folder, parent, depth, visit):
            with os.scandir(parent) as entries:
                for index, entry in enumerate(entries):
                    if index >= 2000:
                        raise ValueError
                    if not depth and stage and entry.name == stage[0]:
                        from codeguard.modules.safe_patch import stamp
                        require(entry.name.startswith('.cg-') and stamp(root / entry.name) == stage[1])
                        continue
                    if entry.name == '.git' and not depth and entry.is_dir(follow_symlinks=False):
                        continue
                    require(not entry.name.startswith('.') and entry.name.lower() not in IGNORE)
            super().walk(root, folder, parent, depth, visit)

        def process(self, path, parent, meta, loc, visit):
            require(path.suffix == '.py' or path.name in ('README.md', 'LICENSE'))

    reader = Layout()
    reader.scan(root, expected, None)
    require(not reader.omitted)
