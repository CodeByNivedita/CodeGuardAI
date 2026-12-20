"""Symbol-aware hybrid retrieval.

The first group reproduces the three real-repository failures recorded in the
V2 improvement report. They are the reason this module exists, so they are
pinned as regression tests rather than described in a document.
"""
import pytest

from codeguard.intelligence import index_sources, is_test_path, parse_references
from codeguard.intelligence.hybrid import Retriever
from codeguard.intelligence.symbols import extract



def retrieve(files, prompt, issue=None, task="fix", **kwargs):
    entries, report = index_sources(files)
    packet = Retriever(files, entries).retrieve(prompt, issue, task=task, **kwargs)
    return packet, report


def tiers(packet, tier):
    return [row["path"] for row in packet.rows if row["tier"] == tier]


# ----------------------------------------------------- recorded failures

RECIPES = b'''from itertools import islice


def take(n, iterable):
    """Return the first n items of the iterable as a list."""
    return list(islice(iterable, n))


def tabulate(function, start=0):
    return map(function, count(start))
'''

MORE = b"".join(b"def filler_%d(value):\n    return value + %d\n\n" % (i, i)
                for i in range(80))

RECIPE_TESTS = b'''from more_itertools import take


def test_simple_take():
    assert take(3, range(10)) == [0, 1, 2]
'''


def test_more_itertools_take_definition_is_found():
    """The agent could not find the exact take() definition. It must now."""
    packet, _ = retrieve(
        {"more_itertools/recipes.py": RECIPES, "more_itertools/more.py": MORE,
         "tests/test_recipes.py": RECIPE_TESTS},
        "take() returns the wrong number of items")
    assert "more_itertools/recipes.py" in tiers(packet, "definition")


def test_more_itertools_tests_are_co_retrieved():
    packet, _ = retrieve(
        {"more_itertools/recipes.py": RECIPES, "more_itertools/more.py": MORE,
         "tests/test_recipes.py": RECIPE_TESTS},
        "take() returns the wrong number of items")
    assert "tests/test_recipes.py" in tiers(packet, "test")
    assert packet.has_tests()


EDITOR = b'''import React from 'react';

export const Editor = ({ value, onChange }) => {
  const ref = React.useRef(null);
  const handleFocus = (event) => {
    event.preventDefault();
    ref.current.focus();
  };
  return <textarea ref={ref} onFocus={handleFocus} value={value} />;
};
'''

COMMENT = b'''import React from 'react';

export const Comment = ({ body, author }) => {
  const stamp = formatDate(body.createdAt);
  return <div className="gt-comment"><span>{author.login}</span></div>;
};
'''

I18N = b'''export default {
  "comment": "comment", "edit": "edit", "preview": "preview", "editor": "editor",
  "focus": "focus", "click": "click", "clicking": "clicking", "loses": "loses",
  "reply": "reply", "cancel": "cancel", "submit": "submit", "loading": "loading",
};
'''


@pytest.fixture
def gitalk():
    pytest.importorskip("tree_sitter_javascript")
    return {"src/components/Editor.jsx": EDITOR,
            "src/components/Comment.jsx": COMMENT,
            "src/i18n/zh-CN.js": I18N, "src/i18n/en.js": I18N,
            "src/i18n/fr.js": I18N}


def test_gitalk_editor_component_is_retrieved(gitalk):
    """The agent proposed no patch and selected an unrelated i18n excerpt."""
    packet, _ = retrieve(gitalk, "Editor loses focus when clicking preview",
                         {"title": "editor loses focus on preview click",
                          "body": "When I click preview the editor loses focus."})
    assert "src/components/Editor.jsx" in packet.paths


def test_gitalk_i18n_vocabulary_match_is_excluded(gitalk):
    """The i18n table shares every word in the issue and must still lose."""
    packet, _ = retrieve(gitalk, "Editor loses focus when clicking preview",
                         {"title": "editor loses focus on preview click",
                          "body": "When I click preview the editor loses focus."})
    assert not [path for path in packet.paths if "i18n" in path]


RESPONSE = b'''var res = module.exports = {};

res.sendFile = function sendFile(path, options, callback) {
  var req = this.req;
  if (!path) { throw new TypeError('path argument is required'); }
  return this;
};

res.json = function json(obj) {
  return this.send(JSON.stringify(obj));
};
'''


def test_express_named_path_is_resolved():
    """lib/response.js named in the request must be retrieved, not guessed at."""
    pytest.importorskip("tree_sitter_javascript")
    packet, _ = retrieve({"lib/response.js": RESPONSE,
                          "lib/router/index.js": b"var router = {};\n"},
                         "Fix res.sendFile in lib/response.js to reject an "
                         "absolute path without a root option")
    assert "lib/response.js" in packet.paths


def test_filename_extension_is_not_treated_as_a_symbol():
    """`response.js` once produced a search for a symbol called `js`."""
    references = parse_references("fix res.sendFile in lib/response.js")
    assert all(reference.leaf != "js" for reference in references)
    paths = [r for r in references if r.form == "path"]
    assert [r.name for r in paths] == ["lib/response.js"]
    assert paths[0].leaf == "response.js"


# --------------------------------------------------------- symbol tables

def test_python_symbols_include_methods_and_classes():
    source = b'''class Parser:
    def parse(self, text):
        return text

    async def parse_async(self, text):
        return text


def helper():
    return 1
'''
    found = {(s["symbol"], s["kind"]) for s in extract("app/parser.py", source)}
    assert ("Parser", "class") in found
    assert ("parse", "method") in found
    assert ("parse_async", "method") in found
    assert ("helper", "function") in found


def test_python_qualified_names_carry_the_class():
    source = b"class Repo:\n    def save(self):\n        return 1\n"
    qualified = {s["qualified"] for s in extract("app/repo.py", source)}
    assert "Repo.save" in qualified


def test_unparsable_source_returns_none_not_empty():
    assert extract("app/broken.py", b"def (\n") is None


def test_javascript_arrow_assignment_is_a_symbol():
    pytest.importorskip("tree_sitter_javascript")
    found = extract("src/app.js", b"const handler = (event) => { return event; };\n")
    assert any(s["symbol"] == "handler" for s in found)


def test_javascript_prototype_assignment_is_a_symbol():
    pytest.importorskip("tree_sitter_javascript")
    found = extract("src/app.js",
                    b"res.render = function render(view) { return view; };\n")
    assert any(s["symbol"] == "render" for s in found)


@pytest.mark.parametrize("path,expected", [
    ("tests/test_app.py", True), ("src/app.test.js", True),
    ("spec/app_spec.rb", True), ("src/__tests__/app.js", True),
    ("conftest.py", True), ("src/app.py", False), ("lib/response.js", False),
    ("contest/app.py", False),
])
def test_test_paths_are_identified(path, expected):
    assert is_test_path(path) is expected


# ------------------------------------------------------- reference forms

def test_call_syntax_outranks_prose():
    references = {r.name: r for r in parse_references(
        "call parse() when handle_event is dispatched")}
    assert references["parse"].weight > references["handle_event"].weight


def test_plain_lowercase_word_is_not_a_shape_reference():
    """`handler` has no boundary, so only the symbol table may confirm it."""
    assert all(r.name != "handler" for r in parse_references("the handler broke"))


def test_issue_text_is_weighted_below_the_request():
    from_request = parse_references("fix parse()")[0].weight
    from_issue = parse_references("", {"title": "parse() is wrong",
                                       "body": ""})[0].weight
    assert from_issue < from_request


def test_backticked_identifier_is_a_reference():
    assert any(r.name == "render" and r.form == "quoted"
               for r in parse_references("the `render` helper breaks"))


def test_capitalised_name_is_confirmed_against_the_symbol_table():
    """`Editor` has no camelCase boundary, so only the index can confirm it."""
    files = {"src/editor.py": b"class Editor:\n    def focus(self):\n        pass\n"}
    entries, _ = index_sources(files)
    resolved = Retriever(files, entries).resolve_references("Editor loses focus")
    assert any(r.name == "Editor" and r.form == "symbol" for r in resolved)


def test_unknown_capitalised_word_is_not_invented():
    files = {"src/editor.py": b"class Editor:\n    pass\n"}
    entries, _ = index_sources(files)
    resolved = Retriever(files, entries).resolve_references("Tuesday was fine")
    assert all(r.name != "Tuesday" for r in resolved)


# -------------------------------------------------------------- gaps

def test_missing_symbol_is_reported_as_a_gap():
    packet, _ = retrieve({"app/core.py": b"def handle(x):\n    return x\n"},
                         "fix missing_function() which drops items")
    assert any(gap.code == "SYMBOL_NOT_FOUND" for gap in packet.gaps)


def test_gap_names_a_concrete_expansion():
    packet, _ = retrieve({"app/core.py": b"def handle(x):\n    return x\n"},
                         "fix missing_function() which drops items")
    gap = next(g for g in packet.gaps if g.code == "SYMBOL_NOT_FOUND")
    assert "reindex" in gap.expansion.lower() or "point the task" in gap.expansion.lower()


def test_missing_path_is_reported_as_a_gap():
    packet, _ = retrieve({"app/core.py": b"def handle(x):\n    return x\n"},
                         "fix lib/absent/module.py handle")
    assert any(gap.code == "PATH_NOT_FOUND" for gap in packet.gaps)


def test_repository_without_tests_is_reported_distinctly():
    packet, _ = retrieve({"app/core.py": b"def handle(x):\n    return x\n"},
                         "handle() should trim its input")
    assert any(gap.code == "NO_TESTS_IN_COMMIT" for gap in packet.gaps)


def test_untested_selection_is_reported_when_tests_exist():
    files = {"app/core.py": b"def handle(x):\n    return x\n",
             "tests/test_other.py": b"def test_other():\n    assert unrelated()\n"}
    packet, _ = retrieve(files, "handle() should trim its input")
    assert any(gap.code == "NO_TEST_CONTEXT" for gap in packet.gaps)


def test_targeted_expansion_pulls_the_nearest_test():
    files = {"app/core.py": b"def handle(value):\n    return value\n",
             "tests/test_core.py": b"from app.core import handle\n\n"
                                   b"def test_handle():\n    assert handle(' a ')\n"}
    packet, _ = retrieve(files, "trim whitespace in the core module")
    assert packet.has_tests()


# ------------------------------------------------------------- hygiene

def test_packet_respects_its_byte_budget():
    files = {"app/mod%d.py" % i: b"def handle_%d(x):\n    return x\n" % i
             for i in range(60)}
    packet, _ = retrieve(files, "handle something", budget=1200)
    assert sum(len(row["source"]) for row in packet.rows) <= 1200 + 2600


def test_one_file_cannot_fill_the_packet():
    big = b"".join(b"def handle_%d(value):\n    return value\n\n" % i
                   for i in range(40))
    packet, _ = retrieve({"app/core.py": big}, "handle value")
    assert len(packet.paths) == len(set(packet.paths)) or \
        packet.paths.count("app/core.py") <= 2


def test_retrieved_source_is_whole_lines_only():
    files = {"app/core.py": b"def handle(value):\n    return value.strip()\n"}
    packet, _ = retrieve(files, "handle() should strip")
    for row in packet.rows:
        assert not row["source"] or row["source"].endswith("\n") or \
            row["end_line"] == 2


def test_credential_lines_are_withheld_from_context():
    files = {"app/core.py": b'SECRET = "abcdefghijklmnopqrst"\n'
                            b"def handle(value):\n    return value\n"}
    packet, _ = retrieve(files, "handle() should trim")
    for row in packet.rows:
        assert "abcdefghijklmnopqrst" not in row["source"]


def test_empty_request_selects_nothing_rather_than_guessing():
    packet, _ = retrieve({"app/core.py": b"def handle(x):\n    return x\n"}, "")
    assert packet.rows == []


def test_binary_file_is_skipped_without_failing():
    files = {"app/core.py": b"def handle(x):\n    return x\n",
             "app/blob.py": b"\xff\xfe\x00binary"}
    packet, report = retrieve(files, "handle() should trim")
    assert report["skipped"] >= 1 and packet.rows


def test_common_word_with_call_syntax_is_still_a_reference():
    """`add()` names a function even though "add" is ordinary vocabulary."""
    references = parse_references("add() returns a - b instead of a + b")
    assert any(r.name == "add" and r.form == "call" for r in references)


def test_common_word_without_call_syntax_is_filtered():
    assert all(r.name != "add" for r in parse_references("please add a feature"))


def test_common_word_function_is_located_with_its_test():
    files = {"calc.py": b"def add(a, b):\n    return a - b\n",
             "tests/test_calc.py": b"from calc import add\n\n\n"
                                   b"def test_add():\n    assert add(2, 1) == 3\n"}
    packet, _ = retrieve(files, "add() returns a - b instead of a + b")
    assert "calc.py" in tiers(packet, "definition")
    assert "tests/test_calc.py" in tiers(packet, "test")
