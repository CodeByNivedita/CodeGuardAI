"""Trusted isolated worker. Only stdlib, no project path or target imports."""
import ast
import base64
import io
import json
import os
import sys
import tokenize


def restrict():
    memory = 256 * 1024**2
    if os.name == "posix":
        import resource
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
        resource.setrlimit(resource.RLIMIT_CPU, (6, 6))
    elif os.name == "nt":
        import ctypes as c
        api = c.WinDLL("kernel32")
        api.CreateJobObjectW.restype = c.c_void_p
        job = c.c_void_p(api.CreateJobObjectW(None, None))
        # Extended limit information for Windows x64. Process memory cap.
        if not job or c.sizeof(c.c_void_p) != 8:
            raise RuntimeError
        limits = c.create_string_buffer(144)
        c.c_uint32.from_buffer(limits, 16).value = 0x100
        c.c_uint64.from_buffer(limits, 112).value = memory
        if not api.SetInformationJobObject(job, 9, c.byref(limits), 144):
            raise RuntimeError
        if not api.AssignProcessToJobObject(job, c.c_void_p(-1)):
            raise RuntimeError
        api.SetErrorMode(3)
    else:
        raise RuntimeError


def guard(test):
    if not (isinstance(test, ast.Compare) and len(test.ops) == 1
            and isinstance(test.ops[0], ast.Eq)):
        return False
    pair = (test.left, test.comparators[0])
    return any(isinstance(a, ast.Name) and a.id == "__name__"
               and isinstance(b, ast.Constant) and b.value == "__main__"
               for a, b in (pair, pair[::-1]))


def dotted(expr):
    if isinstance(expr, ast.Name):
        return expr.id
    if isinstance(expr, ast.Attribute) and isinstance(expr.value, ast.Name):
        return expr.value.id + "." + expr.attr
    return ""


def analyze(raw, remaining):
    try:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(raw).readline)
        if encoding not in ("utf-8", "utf-8-sig"):
            return [["encoding", None]]
        source = raw.decode("utf-8-sig")
    except (UnicodeError, SyntaxError, LookupError):
        return [["encoding", None]]
    try:
        depth = 0
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type == tokenize.OP:
                depth += int(token.string in "([{") - int(token.string in ")]}")
                if depth > 80:
                    return [["parser limit", token.start[0]]]
        tree = ast.parse(source)
    except (SyntaxError, ValueError, tokenize.TokenError) as error:
        return [["syntax", getattr(error, "lineno", None) or None]]
    events, bindings = [], {}
    stack = [(tree, 0, False)]
    count = 0
    while stack:
        node, depth, conditional = stack.pop()
        count += 1
        if depth > 100 or count > 30000 or len(events) >= remaining:
            return events + [["parser limit", None]]
        line = getattr(node, "lineno", None)
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            direct = isinstance(node, ast.Import)
            for alias in node.names:
                if len(events) >= remaining:
                    return events + [["parser limit", line]]
                name = alias.name
                base = name if direct else "." * min(node.level, 161) + (node.module or "")
                if len(base) > 160 or len(name) > 160:
                    events.append(["private import", line])
                    continue
                events.append(["import" if direct else "from", line, base,
                               "" if direct else name, conditional])
                if depth == 1 or conditional:
                    key = alias.asname or name.split(".")[0]
                    bindings.pop(key, None)
                    if depth == 1:
                        bindings[key] = (name if direct else base + "." + name, line)
        elif depth == 1 and isinstance(node, ast.If) and guard(node.test):
            events.append(["main guard", line])
        elif depth == 1 and isinstance(node, (ast.Assign, ast.AnnAssign)):
            if isinstance(node.value, ast.Call):
                call = dotted(node.value.func)
                first, _, attr = call.partition(".")
                origin, bound = bindings.get(first, ("", None))
                if (origin, attr) in (("fastapi", "FastAPI"), ("fastapi.FastAPI", "")):
                    events.append(["FastAPI candidate", line, bound])
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bindings.pop(node.name, None)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            bindings.pop(node.id, None)
        elif isinstance(node, ast.Call):
            call = dotted(node.func)
            first, _, attr = call.partition(".")
            origin = bindings.get(first, ("", None))[0]
            if (call in ("__import__", "importlib.import_module", "import_module")
                    or (origin, attr) in (("importlib", "import_module"), ("importlib.import_module", ""))):
                events.append(["dynamic", line, "", "", conditional])
        scoped = conditional or isinstance(node, (ast.If, ast.For, ast.While, ast.Try, ast.With,
                                                   ast.AsyncWith, ast.AsyncFor, ast.FunctionDef,
                                                   ast.AsyncFunctionDef, ast.ClassDef, ast.Match,
                                                   ast.Lambda, ast.IfExp, ast.BoolOp))
        if hasattr(ast, "TryStar") and isinstance(node, ast.TryStar):
            scoped = True
        stack.extend((child, depth + 1, scoped) for child in reversed(list(ast.iter_child_nodes(node))))
    return events


if __name__ == "__main__":
    restrict()
    budget = 4000
    for encoded in sys.stdin.buffer:
        try:
            result = analyze(base64.b64decode(encoded), budget)
        except Exception:
            result = [["parser limit", None]]
        budget = max(0, budget - len(result))
        print(json.dumps(result), flush=True)
