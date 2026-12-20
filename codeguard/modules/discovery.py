"""Static inventory of the narrow Recovery fixture grammar. Never import project code."""
import ast
import base64
import json
import re

from codeguard.modules import testguard as tg


def require(condition):
    if not condition:
        raise ValueError('Unsupported discovery fixture')


def number(node):
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        node = node.operand
    return isinstance(node, ast.Constant) and type(node.value) is int and abs(node.value) <= 9999


def inspect_fixture(root, identity, goal=None, *, linked=False):
    from codeguard.modules.recovery import signature

    snap = tg.capture(root, identity)
    require(not snap.omitted and 2 <= len(snap.paths) <= 33)
    nested = any("/" in p for p in snap.paths)
    require(not linked or nested)
    texts = {}
    for path, data in zip(snap.paths, json.loads(snap.contents)):
        require(nested or re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*\.py', path))
        raw = base64.b64decode(data, validate=True).decode('ascii')
        if nested:
            require('\r\n' not in raw or '\n' not in raw.replace('\r\n', ''))
        text = raw.replace('\r\n', '\n')
        require(len(text) <= 16384 and '#' not in text and '\r' not in text)
        texts[path] = text
    if nested:
        from codeguard.modules.repository_repair import analyze, check_layout
        check_layout(root, identity)
        file, functions, links, test_paths = analyze(texts, goal, linked=linked)
    else:
        file, = [p for p in texts if not p.startswith('test_')]
        signature(texts[file])
        fn = ast.parse(texts[file]).body[0]
        require(not fn.args.defaults and not fn.args.posonlyargs)
        test_paths = [p for p in texts if p != file]
    require(linked or not file.lower().startswith('test_') and not file.lower().endswith('_test.py')
            and file.lower() != 'conftest.py')
    owners, inputs = {}, {}
    lines = {}
    expected_values = {}
    for path in test_paths:
        text = texts[path]
        owner = links[path] if nested else file
        if nested:
            fn = functions[owner]
        body = ast.parse(text).body
        require(len(body) >= 2)
        imp = body[0]
        require(isinstance(imp, ast.ImportFrom) and not imp.level and imp.module == owner[:-3].replace('/', '.')
                and len(imp.names) == 1 and imp.names[0].name == fn.name
                and imp.names[0].asname is None)
        for test in body[1:]:
            require(isinstance(test, ast.FunctionDef) and not test.decorator_list
                    and not test.returns and not getattr(test, 'type_params', ())
                    and ast.dump(test.args) == ast.dump(ast.parse('def f(): pass').body[0].args)
                    and len(test.body) == 1)
            node = path + '::' + test.name
            require(tg.NODE.fullmatch(node) and node not in lines and len(lines) < 32)
            assertion = test.body[0]
            require(isinstance(assertion, ast.Assert) and assertion.msg is None
                    and assertion.lineno == assertion.end_lineno)
            expr = assertion.test
            require(isinstance(expr, ast.Compare) and len(expr.ops) == 1
                    and isinstance(expr.ops[0], ast.Eq))
            expected = expr.comparators[0]
            require(number(expected) or (isinstance(expected, ast.Constant)
                                         and type(expected.value) is bool))
            call = expr.left
            require(isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                    and call.func.id == fn.name and not call.keywords
                    and len(call.args) == len(fn.args.args) and all(map(number, call.args)))
            owners[node] = owner
            inputs[node] = [ast.literal_eval(a) for a in call.args]
            lines[node] = assertion.lineno
            expected_values[node] = ast.literal_eval(expected)
    require(len(lines) >= 2)
    if nested and not linked:
        require(list(owners.values()).count(file) >= 2)
        fn = functions[file]
    first, *others = lines
    manifest, paths, payload = tg.review(root, identity, first, lines[first], ','.join(others))
    if manifest['snapshot'] != snap.digest or paths != snap.paths:
        raise FileExistsError
    files, checks, _ = json.loads(payload)
    manifest.pop('expected_line')
    manifest.update(file=file, files=paths, assertions=lines, function=None if linked else fn.name,
                    expected_values=expected_values)
    if nested:
        manifest.update(owners=owners, imports=links, inputs=inputs, request=goal)
    return manifest, json.dumps([files, checks, list(lines.values())]).encode()


def discover(controller, goal, language='English', *, confirm, planner=None,
             apply=False, progress=lambda message: None):
    from codeguard.modules.recovery import recover
    return recover(controller, planner, None, None, None, None, goal, language,
                   confirm=confirm, apply=apply, progress=progress)
