"""Static index and single-return edit contract for supported pytest projects."""
import ast
import base64
import json
import re
import sys

from codeguard.modules.repair_context import bind

from codeguard.llm.advice import safe
from codeguard.modules import testguard as tg
from codeguard.modules.discovery import number, require
from codeguard.modules.repository_repair import check_layout
from codeguard.security.inventory import safe_name

GOAL = "Repair the function selected by the failing pytest assertion."
FORMS = {
    "English": ("diagnose failing tests", "fix failing tests", "apply verified fix for failing tests"),
    "Hinglish": ("failing tests dhundo", "failing tests fix karo",
                 "failing tests ka verified fix apply karo"),
    "Hindi": ("असफल टेस्ट खोजो", "असफल टेस्ट ठीक करो", "असफल टेस्ट का सुधार लागू करो"),
}
REQUESTS = {phrase: (lang, stage) for lang, phrases in FORMS.items()
            for phrase, stage in zip(phrases, ("diagnose", "proposal", "apply"))}


def scalar(node):
    return number(node) or (isinstance(node, ast.Constant) and
           (type(node.value) is bool or (type(node.value) is str and len(node.value) <= 48
            and re.fullmatch(r"[a-zA-Z0-9 _.-]*", node.value) and safe(repr(node.value)))))


def expression(node, names):
    require(node is not None)
    nodes = list(ast.walk(node))
    require(len(nodes) <= 48)
    for part in nodes:
        require(isinstance(part, (ast.Name, ast.Load, ast.Constant, ast.BinOp, ast.UnaryOp,
                ast.Add, ast.Sub, ast.Mult, ast.FloorDiv, ast.Mod, ast.USub, ast.UAdd,
                ast.IfExp, ast.Compare, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq,
                ast.Not, ast.BoolOp, ast.And, ast.Or, ast.Subscript, ast.Slice)))
        if isinstance(part, ast.Name):
            require(part.id in names)
        if isinstance(part, ast.Constant):
            require(scalar(part))


def functions(text):
    require(0 < len(text) <= 1800 and text.isascii() and safe(text)
            and not any(c in text for c in ("#", ";", "__", "\\", "\r", "\t"))
            and all(c.isprintable() or c == "\n" for c in text))
    body = ast.parse(text).body
    require(1 <= len(body) <= 12)
    result = {}
    for fn in body:
        require(isinstance(fn, ast.FunctionDef) and not fn.decorator_list
                and not getattr(fn, "type_params", ()) and fn.name not in result
                and not fn.name.startswith(("test", "pytest", "setup", "teardown")))
        args = fn.args
        names = {a.arg for a in args.args}
        require(1 <= len(names) == len(args.args) <= 6 and not any((
            args.vararg, args.kwarg, args.defaults, args.kwonlyargs, args.posonlyargs)))
        for ann in [fn.returns, *(a.annotation for a in args.args)]:
            require(ann is None or isinstance(ann, ast.Name) and ann.id in ("int", "bool", "str"))
        require(1 <= len(fn.body) <= 8)
        for stmt in fn.body[:-1]:
            if isinstance(stmt, ast.If):
                require(not stmt.orelse and len(stmt.body) == 1 and isinstance(stmt.body[0], ast.Return))
                expression(stmt.test, names)
                expression(stmt.body[0].value, names)
            else:
                require(isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                        and isinstance(stmt.targets[0], ast.Name) and stmt.targets[0].id not in names)
                expression(stmt.value, names)
                names.add(stmt.targets[0].id)
        ret = fn.body[-1]
        require(isinstance(ret, ast.Return) and ret.lineno == ret.end_lineno
                and text.splitlines()[ret.lineno-1].startswith("    return "))
        expression(ret.value, names)
        result[fn.name] = fn
    return result


def region(text, symbol):
    fn = functions(text)[symbol]
    lines = text.split("\n")
    return ("\n".join(lines[fn.lineno-1:fn.end_lineno]) + "\n", fn.end_lineno)


def edit(text, symbol, proposal):
    snippet, line = region(text, symbol)
    require(proposal.endswith("\n") and proposal.count("\n") == snippet.count("\n")
            and proposal.split("\n")[:-2] == snippet.split("\n")[:-2])
    lines = text.split("\n")
    lines[line-1] = proposal.split("\n")[-2]
    updated = "\n".join(lines)
    fn = functions(updated)[symbol]
    expr = fn.body[-1].value
    require(fn.end_lineno == line and any(isinstance(n, ast.Name) for n in ast.walk(expr)))
    return updated, ast.dump(expr)


def validate_change(before, after, symbol):
    old = before.decode("ascii").replace("\r\n", "\n")
    new = after.decode("ascii").replace("\r\n", "\n")
    updated, expr = edit(old, symbol, region(new, symbol)[0])
    require(expr != ast.dump(functions(old)[symbol].body[-1].value))
    require(updated.replace("\n", "\r\n" if b"\r\n" in before else "\n").encode() == after)


def index(texts):
    modules, tests, seen = {}, [], set()
    for path, text in texts.items():
        require(text.isascii() and all(c.isprintable() or c == "\n" for c in text)
                and not any(c in text for c in ("#", ";", "\\")))
        parts = path.split("/")
        leaf = parts[-1]
        require(len(parts) <= 4 and all(safe_name(p) for p in parts)
                and re.fullmatch(r"(?:[a-z][a-z0-9_]{0,30}/)*(?:[a-z][a-z0-9_]{0,30}|__init__)\.py", path)
                and parts[0].removesuffix(".py") not in sys.stdlib_module_names | {"pytest", "codeguard"}
                and leaf not in ("conftest.py", "setup.py", "settings.py", "config.py",
                                 "sitecustomize.py", "usercustomize.py"))
        if leaf.startswith("test_"):
            require((len(parts) == 1 or parts[0] == "tests") and leaf not in seen)
            tests.append(path)
            seen.add(leaf)
            continue
        require(all(not p.startswith(("test", "pytest")) for p in parts))
        for i in range(1, len(parts)):
            require("/".join(parts[:i]) + "/__init__.py" in texts)
        if leaf == "__init__.py":
            require(not text.strip() and path[:-12]+".py" not in texts)
        else:
            require(not leaf.endswith("_test.py"))
            modules[path] = functions(text)
    owners, symbols, lines, inputs, values = {}, {}, {}, {}, {}
    for path in tests:
        aliases = {}
        body = ast.parse(texts[path]).body
        require(body and isinstance(body[-1], ast.FunctionDef))
        for test in body:
            if isinstance(test, ast.ImportFrom):
                require(not test.level and test.module)
                owner = test.module.replace(".", "/") + ".py"
                require(owner in modules)
                for item in test.names:
                    name = item.asname or item.name
                    require(item.name in modules[owner] and name not in aliases
                            and not name.startswith(("test", "pytest", "setup", "teardown", "__")))
                    aliases[name] = (owner, item.name)
                continue
            require(isinstance(test, ast.FunctionDef) and not test.decorator_list
                    and not getattr(test, "type_params", ()) and len(test.body) == 1
                    and test.returns is None and ast.dump(test.args) == ast.dump(ast.parse("def f(): pass").body[0].args))
            require(test.name.startswith("test_"))
            node = path + "::" + test.name
            require(tg.NODE.fullmatch(node) and node not in lines and len(lines) < 32)
            stmt = test.body[0]
            require(isinstance(stmt, ast.Assert) and stmt.msg is None and stmt.lineno == stmt.end_lineno)
            expr = stmt.test
            require(isinstance(expr, ast.Compare) and len(expr.ops) == 1
                    and isinstance(expr.ops[0], ast.Eq))
            call, expected = expr.left, expr.comparators[0]
            if isinstance(expected, ast.Call):
                call, expected = expected, call
            require(scalar(expected))
            require(isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                    and call.func.id in aliases)
            owner, symbol = aliases[call.func.id]
            owners[node], symbols[node], lines[node] = owner, symbol, stmt.lineno
            inputs[node] = bind(call, modules[owner][symbol], scalar)
            values[node] = ast.literal_eval(expected)
    require(len(lines) >= 2)
    return dict(owners=owners, symbols=symbols, assertions=lines, inputs=inputs, expected_values=values)


def inventory(root, identity):
    check_layout(root, identity)
    snap = tg.capture(root, identity)
    require(not snap.omitted and 2 <= len(snap.paths) <= 33)
    texts = {}
    for name, encoded in zip(snap.paths, json.loads(snap.contents)):
        text = base64.b64decode(encoded, validate=True).decode("ascii")
        require(len(text) <= 16384 and ("\r" not in text or
                "\n" not in text.replace("\r\n", "") and "\r" not in text.replace("\r\n", "")))
        texts[name] = text.replace("\r\n", "\n")
    fields = index(texts)
    lines = fields["assertions"]
    first, *others = lines
    scope, paths, payload = tg.review(root, identity, first, lines[first], ",".join(others))
    if scope["snapshot"] != snap.digest or paths != snap.paths:
        raise FileExistsError
    files, checks, _ = json.loads(payload)
    scope.pop("expected_line")
    scope.update(fields, files=paths, request=GOAL, selection="after discovery")
    return scope, json.dumps([files, checks, list(lines.values())]).encode()


def select(scope, target):
    owner, symbol = scope["owners"][target], scope["symbols"][target]
    require(any(n != target and scope["owners"][n] == owner and scope["symbols"][n] == symbol
                and scope["inputs"][n] != scope["inputs"][target] for n in scope["checks"]))
    return dict(scope, file=owner, function=symbol, selection="direct-function-v1")
