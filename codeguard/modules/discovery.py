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


def inspect_fixture(root, identity):
    from codeguard.modules.recovery import signature

    snap = tg.capture(root, identity)
    require(not snap.omitted and 2 <= len(snap.paths) <= 33)
    texts = {}
    for path, data in zip(snap.paths, json.loads(snap.contents)):
        require(re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*\.py', path))
        text = base64.b64decode(data, validate=True).decode('ascii').replace('\r\n', '\n')
        require(len(text) <= 16384 and '#' not in text and '\r' not in text)
        texts[path] = text
    file, = [p for p in texts if not p.startswith('test_')]
    require(not file.lower().startswith('test_') and not file.lower().endswith('_test.py')
            and file.lower() != 'conftest.py')
    signature(texts[file])
    fn = ast.parse(texts[file]).body[0]
    require(not fn.args.defaults and not fn.args.posonlyargs)
    lines = {}
    expected_values = {}
    for path, text in texts.items():
        if path == file:
            continue
        body = ast.parse(text).body
        require(len(body) >= 2)
        imp = body[0]
        require(isinstance(imp, ast.ImportFrom) and not imp.level and imp.module == file[:-3]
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
            lines[node] = assertion.lineno
            expected_values[node] = ast.literal_eval(expected)
    require(len(lines) >= 2)
    first, *others = lines
    manifest, paths, payload = tg.review(root, identity, first, lines[first], ','.join(others))
    if manifest['snapshot'] != snap.digest or paths != snap.paths:
        raise FileExistsError
    files, checks, _ = json.loads(payload)
    manifest.pop('expected_line')
    manifest.update(file=file, files=paths, assertions=lines, function=fn.name,
                    expected_values=expected_values)
    return manifest, json.dumps([files, checks, list(lines.values())]).encode()


def discover(controller, goal, language='English', *, confirm, planner=None,
             apply=False, progress=lambda message: None):
    from codeguard.modules.recovery import recover
    return recover(controller, planner, None, None, None, None, goal, language,
                   confirm=confirm, apply=apply, progress=progress)
