"""Symbol extraction across the languages the scanner already parses.

The V2 report's three real-world retrieval failures were all the same failure:
the agent ranked text instead of locating a definition. Gitalk returned an
unrelated i18n excerpt; More Itertools could not find `take()`; Express never
reached the handler. Fixing that needs an actual symbol table, so this module
builds one — Python through `ast`, everything else through the tree-sitter
grammars already pinned in the dashboard requirements.

Never imports, evaluates or executes repository code. Parsing only.
"""
import ast
import re
from pathlib import PurePosixPath

MAX_SYMBOLS_PER_FILE = 600
MAX_SOURCE_BYTES = 256 * 1024  # keep in step with multi_scan.MAX_FILE

# Node types that name something worth retrieving, per grammar family.
_TS_KINDS = {
    "function_declaration": "function",
    "generator_function_declaration": "function",
    "function_definition": "function",
    "method_definition": "method",
    "method_declaration": "method",
    "constructor_declaration": "method",
    "method_signature": "method",
    "abstract_method_signature": "method",
    "class_declaration": "class",
    "class_specifier": "class",
    "class_definition": "class",
    "struct_specifier": "class",
    "interface_declaration": "interface",
    "enum_declaration": "enum",
    "enum_specifier": "enum",
    "type_alias_declaration": "type",
    "namespace_definition": "namespace",
    "public_field_definition": "field",
}

# Declarators wrapping a C/C++ function name.
_DECLARATORS = ("function_declarator", "pointer_declarator", "parenthesized_declarator",
                "array_declarator", "reference_declarator")


def is_test_path(path):
    """Whether a repository path is a test or spec file.

    Co-retrieving the test that exercises a symbol is half of what makes a
    repair reviewable, so this has to be reliable across ecosystems.
    """
    parts = PurePosixPath(path).parts
    if not parts:
        return False
    name = parts[-1].lower()
    if any(part.lower() in ("test", "tests", "spec", "specs", "__tests__", "testing")
           for part in parts[:-1]):
        return True
    return bool(name.startswith(("test_", "test-")) or name in ("conftest.py",)
                or re.search(r"(?:_test|_spec)\.[a-z]+$", name)
                or re.search(r"\.(?:test|spec)\.[a-z]+$", name))


def _python_symbols(text):
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    found = []

    def visit(node, prefix):
        for child in ast.iter_child_nodes(node):
            name = kind = None
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name, kind = child.name, ("method" if prefix else "function")
            elif isinstance(child, ast.ClassDef):
                name, kind = child.name, "class"
            elif isinstance(child, (ast.Assign, ast.AnnAssign)) and not prefix:
                targets = (child.targets if isinstance(child, ast.Assign)
                           else [child.target])
                for target in targets:
                    if isinstance(target, ast.Name):
                        found.append(dict(
                            symbol=target.id, qualified=target.id, kind="variable",
                            start_line=child.lineno, end_line=getattr(
                                child, "end_lineno", child.lineno)))
                continue
            if name is None:
                visit(child, prefix)
                continue
            qualified = ".".join(filter(None, (prefix, name)))
            found.append(dict(symbol=name, qualified=qualified, kind=kind,
                              start_line=child.lineno,
                              end_line=getattr(child, "end_lineno", child.lineno)))
            if len(found) >= MAX_SYMBOLS_PER_FILE:
                return
            visit(child, qualified)

    visit(tree, "")
    return found[:MAX_SYMBOLS_PER_FILE]


def _named_child(node, field="name"):
    try:
        return node.child_by_field_name(field)
    except (AttributeError, ValueError):
        return None


def _declarator_name(node):
    """Walk a C/C++ declarator chain down to the identifier."""
    seen = 0
    current = _named_child(node, "declarator")
    while current is not None and seen < 8:
        seen += 1
        if current.type in ("identifier", "field_identifier", "type_identifier",
                            "qualified_identifier", "operator_name"):
            return current
        nxt = _named_child(current, "declarator")
        if nxt is None and current.type in _DECLARATORS:
            for child in current.named_children:
                if child.type in ("identifier", "field_identifier",
                                  "qualified_identifier"):
                    return child
        current = nxt
    return None


def _arrow_assignments(node, source, found, prefix):
    """`const handler = () => {}` and `Foo.prototype.bar = function () {}`.

    These dominate JavaScript repositories, and missing them is exactly why a
    text ranker cannot find an editor event handler.
    """
    for declarator in node.named_children:
        if declarator.type != "variable_declarator":
            continue
        name_node = _named_child(declarator, "name")
        value = _named_child(declarator, "value")
        if name_node is None or value is None:
            continue
        if value.type not in ("arrow_function", "function_expression", "function",
                              "generator_function", "class"):
            continue
        name = source[name_node.start_byte:name_node.end_byte].decode(
            "utf-8", "replace")
        if not name:
            continue
        found.append(dict(symbol=name, qualified=".".join(filter(None, (prefix, name))),
                          kind="class" if value.type == "class" else "function",
                          start_line=declarator.start_point[0] + 1,
                          end_line=declarator.end_point[0] + 1))


def _assignment_symbols(node, source, found, prefix):
    left = _named_child(node, "left")
    right = _named_child(node, "right")
    if left is None or right is None:
        return
    if right.type not in ("arrow_function", "function_expression", "function",
                          "generator_function", "class"):
        return
    text = source[left.start_byte:left.end_byte].decode("utf-8", "replace")
    name = text.split(".")[-1].strip()
    if not re.fullmatch(r"[A-Za-z_$][\w$]*", name or ""):
        return
    found.append(dict(symbol=name, qualified=text[:300] or name, kind="function",
                      start_line=node.start_point[0] + 1,
                      end_line=node.end_point[0] + 1))


def _tree_symbols(path, raw):
    try:
        from dashboard.multi_scan import parser_for
    except ImportError:
        return None
    try:
        tree = parser_for(path).parse(raw)
    except (ImportError, KeyError, ValueError, RecursionError, RuntimeError, TypeError):
        return None
    found = []
    stack = [(tree.root_node, "")]
    while stack and len(found) < MAX_SYMBOLS_PER_FILE:
        node, prefix = stack.pop()
        kind = _TS_KINDS.get(node.type)
        child_prefix = prefix
        if node.type == "lexical_declaration" or node.type == "variable_declaration":
            _arrow_assignments(node, raw, found, prefix)
        elif node.type in ("assignment_expression", "assignment"):
            _assignment_symbols(node, raw, found, prefix)
        if kind is not None:
            name_node = _named_child(node, "name") or _named_child(node, "declarator")
            if name_node is not None and name_node.type in _DECLARATORS:
                name_node = _declarator_name(node)
            elif name_node is None:
                name_node = _declarator_name(node)
            if name_node is not None:
                name = raw[name_node.start_byte:name_node.end_byte].decode(
                    "utf-8", "replace").strip()
                if re.fullmatch(r"[A-Za-z_$~][\w$:~]{0,199}", name or ""):
                    qualified = "::".join(filter(None, (prefix, name))) if kind in (
                        "method", "field") else name
                    found.append(dict(symbol=name.split("::")[-1], qualified=qualified[:300],
                                      kind=kind,
                                      start_line=node.start_point[0] + 1,
                                      end_line=node.end_point[0] + 1))
                    if kind in ("class", "interface", "namespace", "enum"):
                        child_prefix = qualified[:200]
        stack.extend((child, child_prefix) for child in reversed(node.named_children))
    return found[:MAX_SYMBOLS_PER_FILE]


def extract(path, raw):
    """Symbols defined in one file.

    Returns a list of dicts, or None when the file could not be parsed at all —
    the caller must treat None as "no symbol evidence", never as "no symbols".
    """
    if type(raw) is not bytes or not raw or len(raw) > MAX_SOURCE_BYTES:
        return None
    try:
        from dashboard.multi_scan import language
    except ImportError:
        return None
    lang = language(path)
    if lang is None:
        return None
    if lang == "Python":
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeError:
            return None
        return _python_symbols(text)
    return _tree_symbols(path, raw)


def references_in(raw, names):
    """Line numbers where each name appears, for cheap test co-retrieval.

    Textual, deliberately: a test referring to a symbol is evidence regardless
    of whether the grammar models the call, and this runs over every candidate
    test file.
    """
    hits = {}
    if type(raw) is not bytes or len(raw) > MAX_SOURCE_BYTES:
        return hits
    try:
        text = raw.decode("utf-8", "replace")
    except (UnicodeError, AttributeError):
        return hits
    for name in names:
        if not re.fullmatch(r"[A-Za-z_$][\w$]{1,199}", name or ""):
            continue
        pattern = re.compile(r"\b" + re.escape(name) + r"\b")
        lines = [n for n, line in enumerate(text.splitlines(), 1) if pattern.search(line)]
        if lines:
            hits[name] = lines[:40]
    return hits
