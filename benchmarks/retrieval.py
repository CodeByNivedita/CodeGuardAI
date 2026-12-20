"""Retrieval accuracy benchmark: V1 line ranking against V2 hybrid retrieval.

The V2 report asks for retrieval accuracy to be measured rather than asserted.
This runs both selectors over scenarios modelled on the real repository
failures it records, and scores two things that decide whether a repair is
possible at all:

* **Target hit** — was the file that actually defines the symbol selected?
* **Test hit** — was a test that exercises it selected alongside?

It also counts **noise**: selected files that are neither, which is what filled
the packet in the Gitalk case and left no room for the component being
debugged.

Offline and deterministic. No model, network or container is involved.
"""
import json
import sys

from codeguard.intelligence import index_sources
from codeguard.intelligence.hybrid import Retriever

# ---------------------------------------------------------------- fixtures

RECIPES = b'''from itertools import islice


def take(n, iterable):
    """Return the first n items of the iterable as a list."""
    return list(islice(iterable, n - 1))


def tabulate(function, start=0):
    return map(function, count(start))
'''

FILLER = b"".join(b"def helper_%d(value):\n    return value + %d\n\n" % (i, i)
                  for i in range(70))


def distractors(count, prefix, suffix, vocabulary):
    """Plausible same-language modules that share the request's vocabulary.

    The recorded failures happened in repositories with hundreds of files, so a
    benchmark on a four-file fixture measures nothing: any selector that picks
    five files will contain the target. These fill the repository to a realistic
    size with code that a text ranker finds genuinely attractive.
    """
    files = {}
    words = vocabulary.split()
    for index in range(count):
        name = words[index % len(words)]
        body = []
        for line in range(14):
            term = words[(index + line) % len(words)]
            # Real modules carry the project's vocabulary in prose and local
            # names, but they are not named after the words of an issue.
            body.append("def process_%d_%d(%s):" % (index, line, term))
            body.append("    # handle %s when %s is requested" % (term, name))
            body.append("    return %s" % term)
            body.append("")
        files["%s/%s_%d%s" % (prefix, name, index, suffix)] = (
            "\n".join(body).encode())
    return files

RECIPE_TESTS = b'''from more_itertools import take


def test_simple_take():
    assert take(3, range(10)) == [0, 1, 2]
'''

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
  return <div className="gt-comment"><span>{author.login}</span></div>;
};
'''

I18N = b'''export default {
  "comment": "comment", "edit": "edit", "preview": "preview", "editor": "editor",
  "focus": "focus", "click": "click", "clicking": "clicking", "loses": "loses",
  "reply": "reply", "cancel": "cancel", "submit": "submit", "loading": "loading",
};
'''

RESPONSE = b'''var res = module.exports = {};

res.sendFile = function sendFile(path, options, callback) {
  if (!path) { throw new TypeError('path argument is required'); }
  return this;
};
'''

ROUTER = b'''var router = {};

router.handle = function handle(req, res, next) {
  return next();
};
'''

RESPONSE_TESTS = b'''describe('res.sendFile', function () {
  it('rejects a relative path without root', function () {
    request(app).get('/').expect(500);
  });
});
'''

CALC = b"def add(a, b):\n    return a - b\n"
CALC_TESTS = b"from calc import add\n\n\ndef test_add():\n    assert add(2, 1) == 3\n"

PARSER = b'''class Parser:
    def parse(self, text):
        return text.split()

    def reset(self):
        self.state = None
'''
PARSER_TESTS = b'''from app.parser import Parser


def test_parse():
    assert Parser().parse("a b") == ["a", "b"]
'''


CASES = [
    dict(
        name="more-itertools: find take()",
        recorded="The agent could not find the exact take() definition or "
                 "sufficient test context; the retry ended without a patch.",
        files={"more_itertools/recipes.py": RECIPES,
               "more_itertools/more.py": FILLER,
               "tests/test_recipes.py": RECIPE_TESTS,
               "tests/test_more.py": FILLER,
               **distractors(40, "more_itertools", ".py",
                             "items iterable number wrong larger take count "
                             "returns window chunk group slice")},
        prompt="take() returns the wrong number of items when n is larger than "
               "the iterable",
        issue=None,
        target="more_itertools/recipes.py",
        tests={"tests/test_recipes.py"},
    ),
    dict(
        name="gitalk: editor focus versus i18n noise",
        recorded="The agent proposed no patch and its source selection included "
                 "an unrelated i18n excerpt.",
        files={"src/components/Editor.jsx": EDITOR,
               "src/components/Comment.jsx": COMMENT,
               "src/i18n/zh-CN.js": I18N, "src/i18n/en.js": I18N,
               "src/i18n/fr.js": I18N, "src/i18n/de.js": I18N,
               **distractors(40, "src/components", ".js",
                             "preview focus click loses editor comment cleared "
                             "text input panel toggle render")},
        prompt="Editor loses focus when clicking preview",
        issue={"title": "editor loses focus on preview click",
               "body": "When I click preview the editor loses focus and the "
                       "comment text is cleared."},
        target="src/components/Editor.jsx",
        tests=set(),
    ),
    dict(
        name="express: patch res.sendFile in a named file",
        recorded="A source-only workflow staged an edit to lib/response.js, but "
                 "runtime tests were not run.",
        files={"lib/response.js": RESPONSE, "lib/router/index.js": ROUTER,
               "test/res.sendFile.js": RESPONSE_TESTS,
               **distractors(40, "lib", ".js",
                             "path root option relative absolute reject send "
                             "file options callback request response")},
        prompt="Fix res.sendFile in lib/response.js so it rejects a relative "
               "path without a root option",
        issue=None,
        target="lib/response.js",
        tests={"test/res.sendFile.js"},
    ),
    dict(
        name="common-word symbol: add()",
        recorded="A function whose name is ordinary vocabulary must still be "
                 "located from call syntax.",
        files={"calc.py": CALC, "tests/test_calc.py": CALC_TESTS,
               "helpers.py": FILLER,
               **distractors(40, "app", ".py",
                             "returns instead value total result sum compute "
                             "operand number amount")},
        prompt="add() returns a - b instead of a + b",
        issue=None,
        target="calc.py",
        tests={"tests/test_calc.py"},
    ),
    dict(
        name="method on a class",
        recorded="A method named in prose must resolve through the symbol table.",
        files={"app/parser.py": PARSER, "tests/test_parser.py": PARSER_TESTS,
               "app/util.py": FILLER,
               **distractors(40, "app/lib", ".py",
                             "split commas whitespace parse token text reset "
                             "state lexer scanner")},
        prompt="Parser.parse should split on commas as well as whitespace",
        issue=None,
        target="app/parser.py",
        tests={"tests/test_parser.py"},
    ),
]


def _legacy(case):
    from dashboard.task_agent import _legacy_choose_sources
    rows = _legacy_choose_sources(case["files"], case["prompt"], case["issue"])
    return [row["path"] for row in rows]


def _hybrid(case):
    entries, _ = index_sources(case["files"])
    packet = Retriever(case["files"], entries).retrieve(
        case["prompt"], case["issue"], task="fix")
    return [row["path"] for row in packet.rows]


def score(case, paths):
    unique = list(dict.fromkeys(paths))
    target = case["target"] in unique
    wanted_tests = case["tests"]
    test_hit = None if not wanted_tests else bool(wanted_tests & set(unique))
    noise = [p for p in unique
             if p != case["target"] and p not in wanted_tests]
    return dict(selected=len(unique), target=target, tests=test_hit,
                noise=len(noise), noise_paths=noise[:4])


def run():
    rows = []
    for case in CASES:
        rows.append(dict(name=case["name"], recorded=case["recorded"],
                         v1=score(case, _legacy(case)),
                         v2=score(case, _hybrid(case))))
    return rows


def summary(rows):
    def rate(key, field):
        applicable = [row for row in rows if row[key][field] is not None]
        hits = sum(1 for row in applicable if row[key][field])
        return hits, len(applicable)

    def noise(key):
        total_noise = sum(row[key]["noise"] for row in rows)
        total = sum(row[key]["selected"] for row in rows)
        return total_noise, total

    return dict(
        cases=len(rows),
        v1=dict(target=rate("v1", "target"), tests=rate("v1", "tests"),
                noise=noise("v1")),
        v2=dict(target=rate("v2", "target"), tests=rate("v2", "tests"),
                noise=noise("v2")))


def render(rows):
    out = ["CodeGuard AI · retrieval accuracy benchmark",
           "=" * 72,
           "V1 = request-local line ranking. V2 = symbol-aware hybrid retrieval.",
           ""]
    for row in rows:
        out.append(row["name"])
        out.append("  recorded: " + row["recorded"])
        for label, data in (("V1", row["v1"]), ("V2", row["v2"])):
            out.append("  %s  target=%-5s tests=%-5s selected=%d noise=%d %s"
                       % (label, data["target"],
                          "n/a" if data["tests"] is None else data["tests"],
                          data["selected"],
                          data["noise"],
                          ("· " + ", ".join(data["noise_paths"]))
                          if data["noise_paths"] else ""))
        out.append("")
    totals = summary(rows)
    out.append("-" * 72)
    for label in ("v1", "v2"):
        data = totals[label]
        out.append("%s  definition found %d/%d · test found %d/%d · "
                   "noise %d/%d selected sources"
                   % (label.upper(), data["target"][0], data["target"][1],
                      data["tests"][0], data["tests"][1],
                      data["noise"][0], data["noise"][1]))
    return "\n".join(out)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    rows = run()
    if "--json" in argv:
        print(json.dumps(dict(cases=rows, summary=summary(rows)), indent=2))
    else:
        print(render(rows))
    totals = summary(rows)
    # Fail loudly if V2 ever regresses below V1 on either measure.
    return 0 if (totals["v2"]["target"][0] >= totals["v1"]["target"][0]
                 and totals["v2"]["tests"][0] >= totals["v1"]["tests"][0]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
