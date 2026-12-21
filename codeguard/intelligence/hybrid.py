"""Hybrid retrieval: exact symbols first, then tests, then semantic ranking.

The order matters and is the whole point. The reviewed V1 path scored every
line of every file against issue words, so a request naming `take()` could
return an i18n file that happened to share vocabulary, and a request for an
editor handler could miss the handler entirely.

V2 retrieves in tiers:

1. **Exact definition.** Symbols named in the request are looked up in the
   commit's symbol table. A definition is included whole.
2. **Tests that exercise them.** The test files referencing those symbols are
   co-retrieved, because a repair without its test is not reviewable.
3. **Lexical.** BM25 over redacted term bags.
4. **Semantic.** Cosine over the offline chunk vectors.
5. **Fusion and diversity.** Reciprocal rank fusion, then a per-path cap so one
   large file cannot fill the packet.

If a named symbol has no definition in the index, that is reported as a
retrieval gap with a concrete expansion, rather than silently returning
whatever ranked highest. A gap is a blocked state, not a patch attempt.
"""
import math
import re
from dataclasses import dataclass, field

from codeguard.intelligence.symbols import is_test_path
from codeguard.memory import redaction
from codeguard.memory.vectors import VectorIndex, embed, unpack

# Explicit references a user or issue can make to code.
_CALL = re.compile(r"\b([A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*)\s*\(")
_DOTTED = re.compile(r"\b([A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)+)\b")
_PATHISH = re.compile(r"\b((?:[\w.-]+/)+[\w.-]+\.[A-Za-z]{1,6})\b")
# A bare filename is just as explicit as a path: "fix a.py" names a file.
_FILEISH = re.compile(r"\b([\w-]+\.[A-Za-z]{1,6})\b")
_BACKTICK = re.compile(r"`([^`\n]{1,80})`")
_CAMEL = re.compile(r"\b([a-z][a-z0-9]*(?:[A-Z][a-z0-9]*)+|[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]*)+)\b")
_SNAKE = re.compile(r"\b([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\b")
_WORD = re.compile(r"[A-Za-z_$][\w$]{1,63}")

# A dotted reference ending in one of these is a filename, not a symbol.
_EXTENSIONS = frozenset("""
py pyi js jsx mjs cjs ts tsx mts cts java c h cpp cc cxx hpp hh html htm css scss
sql json yaml yml toml md txt lock cfg ini xml
""".split())

# Chunks that define something outrank chunks that merely contain text. This is
# what keeps a localisation table from outranking the component being debugged.
_KIND_WEIGHT = {"function": 1.0, "method": 1.0, "class": 0.95, "interface": 0.9,
                "type": 0.85, "enum": 0.8, "namespace": 0.8, "variable": 0.6,
                "field": 0.6, "block": 0.5}

MAX_PACKET_BYTES = 5200
MAX_PACKET_ROWS = 7
MAX_PER_PATH = 2
WINDOW_LINES = 80


@dataclass
class Reference:
    """A code reference parsed out of the request, with how it was written."""
    name: str
    form: str          # call | dotted | quoted | camel | snake | path
    weight: int

    @property
    def leaf(self):
        """The part to look up: a file's basename, or a symbol's last segment."""
        if self.form == "path":
            return self.name.rsplit("/", 1)[-1]
        return self.name.split(".")[-1]


@dataclass
class Gap:
    code: str
    detail: str
    expansion: str


@dataclass
class Packet:
    rows: list = field(default_factory=list)
    gaps: list = field(default_factory=list)
    references: list = field(default_factory=list)
    tiers: dict = field(default_factory=dict)
    expanded: bool = False

    @property
    def paths(self):
        return [row["path"] for row in self.rows]

    def has_tests(self):
        return any(row.get("is_test") for row in self.rows)

    def as_sources(self):
        """The shape the planner payload expects."""
        return [dict(path=row["path"], line=row["start_line"], source=row["source"])
                for row in self.rows]


def parse_references(prompt, issue=None):
    """Extract what the request actually names, strongest form first.

    A call like `take(5)` is near-certain evidence; a lone camelCase word in an
    issue body is weak. Weighting by form is what stops issue prose from
    outvoting an explicit symbol.
    """
    text = prompt or ""
    issue_text = ""
    if issue:
        issue_text = "%s\n%s" % (issue.get("title") or "", issue.get("body") or "")
    found = {}

    # Explicit forms are evidence regardless of vocabulary: `add()` names a
    # function even though "add" is a common English word. Only the weak,
    # shape-guessed forms are filtered against the stop list.
    explicit = ("path", "call", "quoted")

    def add(name, form, weight):
        name = name.strip().strip(".")
        if not name or len(name) > 200:
            return
        if not re.fullmatch(r"[A-Za-z_$][\w$.\-/]*", name):
            return
        leaf = name.split(".")[-1]
        if len(leaf) < 2:
            return
        if form not in explicit and leaf.lower() in redaction.STOPWORDS:
            return
        current = found.get(name)
        if current is None or weight > current.weight:
            found[name] = Reference(name, form, weight)

    for source, scale in ((text, 1.0), (issue_text, 0.45)):
        if not source:
            continue
        for match in _PATHISH.finditer(source):
            add(match.group(1), "path", int(120 * scale))
        for match in _FILEISH.finditer(source):
            if match.group(1).rsplit(".", 1)[-1].lower() in _EXTENSIONS:
                add(match.group(1), "path", int(105 * scale))
        for match in _CALL.finditer(source):
            add(match.group(1), "call", int(100 * scale))
        for match in _BACKTICK.finditer(source):
            token = match.group(1)
            if _PATHISH.fullmatch(token):
                add(token, "path", int(110 * scale))
            elif re.fullmatch(r"[A-Za-z_$][\w$.]*", token):
                add(token, "quoted", int(85 * scale))
        for match in _DOTTED.finditer(source):
            # `response.js` is a filename that happens to contain a dot.
            if match.group(1).rsplit(".", 1)[-1].lower() in _EXTENSIONS:
                continue
            add(match.group(1), "dotted", int(60 * scale))
        for match in _SNAKE.finditer(source):
            add(match.group(1), "snake", int(40 * scale))
        for match in _CAMEL.finditer(source):
            add(match.group(1), "camel", int(35 * scale))

    # A token already inside a named path is not a separate reference, and a
    # bare filename is redundant once the fuller path is present.
    paths = [r.name.lower() for r in found.values() if r.form == "path"]
    if paths:
        for name in list(found):
            lowered = name.lower()
            if any(lowered != path and lowered in path for path in paths):
                del found[name]

    return sorted(found.values(), key=lambda r: (-r.weight, r.name))[:12]


def _bm25(query_terms, documents, *, k1=1.4, b=0.72):
    """Classic BM25 over term bags. Rewards rare, specific identifiers."""
    if not query_terms or not documents:
        return {}
    frequency = {}
    lengths = {}
    for key, terms in documents.items():
        lengths[key] = max(1, len(terms))
        for term in set(terms):
            frequency[term] = frequency.get(term, 0) + 1
    total = len(documents)
    average = sum(lengths.values()) / total
    scores = {}
    for key, terms in documents.items():
        bag = {}
        for term in terms:
            bag[term] = bag.get(term, 0) + 1
        score = 0.0
        for term in query_terms:
            count = bag.get(term)
            if not count:
                continue
            seen = frequency.get(term, 0)
            idf = math.log(1 + (total - seen + 0.5) / (seen + 0.5))
            norm = count * (k1 + 1) / (
                count + k1 * (1 - b + b * lengths[key] / average))
            score += idf * norm
        if score > 0:
            scores[key] = score
    return scores


def _rank(scores, limit):
    return [key for key, _ in sorted(scores.items(),
                                     key=lambda kv: (-kv[1], str(kv[0])))[:limit]]


def _fuse(rankings, *, k=60):
    """Reciprocal rank fusion. No score calibration between tiers needed."""
    fused = {}
    for weight, ranking in rankings:
        for position, key in enumerate(ranking):
            fused[key] = fused.get(key, 0.0) + weight / (k + position + 1)
    return fused


def _window(lines, start, end, *, budget):
    """Whole lines only; a truncated tail cannot be an edit anchor."""
    start = max(1, start)
    end = min(len(lines), max(start, end))
    chunk, used = [], 0
    for number in range(start, end + 1):
        line = lines[number - 1]
        if used + len(line) > budget and chunk:
            break
        chunk.append(line)
        used += len(line)
    return start, start + len(chunk) - 1, "".join(chunk)


class Retriever:
    """Retrieval over one commit's verified source.

    `files` is the trusted `{path: bytes}` mapping; `entries` is the matching
    indexer output. Memory is optional — when present, its persisted index
    answers symbol lookups without re-parsing, which is what makes retrieval
    fast on the second task against the same commit.
    """

    def __init__(self, files, entries, *, store=None, pid=None, commit=None):
        self.files = files
        self.entries = {entry["path"]: entry for entry in entries}
        self.store = store
        self.pid = pid
        self.commit = commit
        self._text = {}
        self._chunks = None
        self._vectors = None
        self._names = None

    # --------------------------------------------------------------- source

    def lines(self, path):
        if path not in self._text:
            raw = self.files.get(path)
            try:
                self._text[path] = (raw or b"").decode("utf-8-sig").splitlines(keepends=True)
            except UnicodeError:
                self._text[path] = []
        return self._text[path]

    def _all_chunks(self):
        if self._chunks is None:
            rows = []
            for entry in self.entries.values():
                for chunk in entry["chunks"]:
                    rows.append(dict(chunk, path=entry["path"],
                                     is_test=entry["is_test"],
                                     language=entry["language"]))
            self._chunks = {row["chunk_id"]: row for row in rows}
        return self._chunks

    def _vector_index(self):
        if self._vectors is None:
            index = VectorIndex()
            for key, row in self._all_chunks().items():
                vector = row.get("vector")
                if vector is None:
                    vector = embed(tuple(row.get("terms") or ()))
                index.add(key, vector)
            self._vectors = index
        return self._vectors

    # ------------------------------------------------------------- lookups

    def symbol_names(self):
        """Lowercase names of everything defined in this commit."""
        if self._names is None:
            names = {}
            for entry in self.entries.values():
                for symbol in entry["symbols"]:
                    if symbol["kind"] in ("function", "method", "class", "interface",
                                          "type", "enum"):
                        names.setdefault(symbol["symbol"].lower(), symbol["symbol"])
            self._names = names
        return self._names

    def resolve_references(self, prompt, issue=None):
        """Parse the request, then confirm it against the real symbol table.

        Shape heuristics miss a plain capitalised name like `Editor`, and no
        heuristic should decide what exists. Any word in the request that names
        something this commit actually defines is promoted to a strong
        reference; the symbol table is the authority.
        """
        references = parse_references(prompt, issue)
        known = self.symbol_names()
        if not known:
            return references
        seen = {r.name.lower() for r in references} | {
            r.leaf.lower() for r in references}
        text = prompt or ""
        issue_text = ""
        if issue:
            issue_text = "%s\n%s" % (issue.get("title") or "", issue.get("body") or "")
        confirmed = []
        for source, weight in ((text, 95), (issue_text, 50)):
            for match in _WORD.finditer(source or ""):
                token = match.group(0)
                lowered = token.lower()
                if lowered in seen or lowered in redaction.STOPWORDS:
                    continue
                if lowered not in known or len(lowered) < 3:
                    continue
                seen.add(lowered)
                confirmed.append(Reference(known[lowered], "symbol", weight))
        return sorted(references + confirmed,
                      key=lambda r: (-r.weight, r.name))[:14]

    def definitions(self, name):
        """Every definition of a symbol in this commit, definitions first."""
        leaf = name.split(".")[-1]
        rows = []
        if self.store is not None and self.pid and self.commit:
            try:
                rows = self.store.find_symbol(self.pid, self.commit, leaf)
            except Exception:
                rows = []
        if not rows:
            for entry in self.entries.values():
                for symbol in entry["symbols"]:
                    if symbol["symbol"].lower() == leaf.lower():
                        rows.append(dict(symbol, path=entry["path"],
                                         is_test=entry["is_test"],
                                         language=entry["language"]))
        definitions = [r for r in rows if r.get("kind") in
                       ("function", "method", "class", "interface", "type", "enum")]
        ordered = definitions or rows
        ordered.sort(key=lambda r: (bool(r.get("is_test")), r.get("path", ""),
                                    r.get("start_line", 0)))
        return ordered

    def tests_for(self, names):
        """Test files that reference any of these symbols, best first."""
        from codeguard.intelligence.symbols import references_in
        wanted = {n.split(".")[-1] for n in names if n}
        if not wanted:
            return []
        hits = []
        for path, raw in self.files.items():
            if raw is None or not is_test_path(path) or path not in self.entries:
                continue
            found = references_in(raw, wanted)
            if not found:
                continue
            first = min(min(v) for v in found.values())
            hits.append(dict(path=path, line=first, names=sorted(found),
                             matches=sum(len(v) for v in found.values())))
        hits.sort(key=lambda h: (-len(h["names"]), -h["matches"], h["path"]))
        return hits

    def path_matches(self, fragment):
        """Resolve a path the request mentions, exactly or by suffix."""
        fragment = fragment.strip().lstrip("./")
        if not fragment:
            return []
        lowered = fragment.lower()
        exact = [p for p in self.entries if p.lower() == lowered]
        if exact:
            return exact
        return sorted(p for p in self.entries
                      if p.lower().endswith("/" + lowered) or lowered in p.lower())[:4]

    # ------------------------------------------------------------ retrieval

    def retrieve(self, prompt, issue=None, *, task="fix", budget=MAX_PACKET_BYTES,
                 rows=MAX_PACKET_ROWS, expand=True):
        """Build a context packet, or report why one could not be built."""
        references = self.resolve_references(prompt, issue)
        packet = Packet(references=[dict(name=r.name, form=r.form, weight=r.weight)
                                    for r in references])
        selected = []
        used = 0
        per_path = {}
        chosen = set()

        def take(path, start, end, *, tier, symbol="", why=""):
            nonlocal used
            if len(selected) >= rows or used >= budget:
                return False
            if per_path.get(path, 0) >= MAX_PER_PATH:
                return False
            lines = self.lines(path)
            if not lines:
                return False
            first, last, body = _window(lines, start, end,
                                        budget=min(2600, budget - used))
            if not body.strip():
                return False
            key = (path, first)
            if key in chosen:
                return False
            clean = redaction.withhold_lines(body)
            if not clean.strip() or clean.strip() == "[withheld by privacy filter]":
                return False
            chosen.add(key)
            per_path[path] = per_path.get(path, 0) + 1
            used += len(clean)
            entry = self.entries.get(path, {})
            selected.append(dict(path=path, start_line=first, end_line=last,
                                 source=clean, tier=tier, symbol=symbol, why=why,
                                 is_test=bool(entry.get("is_test")),
                                 language=entry.get("language", "unknown")))
            return True

        # Tier 0 — paths the request names outright.
        named_paths = []
        for reference in references:
            if reference.form != "path":
                continue
            matches = self.path_matches(reference.name)
            if not matches:
                packet.gaps.append(Gap(
                    "PATH_NOT_FOUND",
                    "The request names %s, which is not in this commit's indexed "
                    "sources." % reference.name,
                    "Confirm the path against the pinned commit, or name the "
                    "function instead of the file."))
                continue
            named_paths.extend(matches)
            for path in matches[:2]:
                take(path, 1, WINDOW_LINES, tier="named-path",
                     why="named in the request")

        # Tier 1 — exact definitions of named symbols.
        symbol_refs = [r for r in references
                       if r.form in ("call", "quoted", "dotted", "snake", "camel",
                                     "symbol")]
        located, missing = [], []
        for reference in symbol_refs[:6]:
            definitions = self.definitions(reference.name)
            if not definitions:
                missing.append(reference)
                continue
            located.append(reference)
            for definition in definitions[:2]:
                take(definition["path"], definition["start_line"],
                     definition["end_line"], tier="definition",
                     symbol=definition.get("symbol", reference.leaf),
                     why="definition of %s" % reference.leaf)

        # A strongly named symbol with no definition is a retrieval gap. Saying
        # so is more useful than proposing an edit against the wrong file.
        for reference in missing:
            if reference.weight < 55 and located:
                continue
            packet.gaps.append(Gap(
                "SYMBOL_NOT_FOUND",
                "No definition of %s was found in the indexed sources for this "
                "commit." % reference.name,
                "Reindex the commit, widen the source limit, or point the task at "
                "the file that defines %s." % reference.leaf))

        # Tier 2 — the tests that exercise those symbols.
        names = [r.name for r in (located or symbol_refs)]
        if task != "security":
            for hit in self.tests_for(names)[:2]:
                take(hit["path"], max(1, hit["line"] - 6), hit["line"] + 40,
                     tier="test", why="tests %s" % ", ".join(hit["names"][:3]))

        # Tiers 3 and 4 — lexical and semantic ranking over the remainder.
        implementation_pool = []
        query = redaction.query_terms(
            "%s %s %s" % (prompt or "",
                          (issue or {}).get("title", "") if issue else "",
                          (issue or {}).get("body", "") if issue else ""))
        if query:
            chunks = self._all_chunks()
            documents = {key: tuple(row.get("terms") or ())
                         for key, row in chunks.items()}
            lexical = _rank(_bm25(query, documents), 40)
            semantic = [key for key, _ in self._vector_index().search(
                embed(query), 40, floor=0.02)]
            packet.tiers = dict(lexical=len(lexical), semantic=len(semantic),
                                definitions=len(located), gaps=len(packet.gaps))
            boost = {r.leaf.lower() for r in references}
            fused = _fuse([(1.0, lexical), (0.85, semantic)])
            for key, score in fused.items():
                row = chunks[key]
                # A chunk that defines something is stronger evidence than a
                # chunk that only mentions the same words.
                score *= _KIND_WEIGHT.get(row.get("kind") or "block", 0.5)
                # A file that defines nothing is data, not behaviour: a
                # localisation table, a fixture, a constants blob. It can match
                # every word of an issue and still never be the thing to edit.
                if not self.entries.get(row["path"], {}).get("symbols"):
                    score *= 0.45
                if row.get("symbol", "").lower() in boost:
                    score *= 1.6
                if row["path"] in named_paths:
                    score *= 1.3
                if task in ("fix", "refactor") and row.get("is_test"):
                    score *= 0.8
                fused[key] = score
            # When exact definitions were located, the ranked tier is support,
            # not the answer. Leave room rather than filling the packet.
            # Once the exact definition and its test are in hand, the ranked
            # tier is supporting evidence, not the answer. Padding the packet
            # with vocabulary lookalikes is what buried the real file in the
            # recorded failures — and every extra source is tokens the user
            # pays for.
            grounded = bool(located) or bool(named_paths)
            has_test = any(row["is_test"] for row in selected)
            if grounded and has_test:
                ceiling = min(rows, len(selected) + 1)
            elif grounded:
                ceiling = min(rows, len(selected) + 2)
            else:
                ceiling = rows
            ordered = _rank(fused, 40)
            # Kept for the test-only fallback further down: the best ranked
            # chunks that are not tests, whatever the relevance cliff says.
            implementation_pool = [chunks[key] for key in ordered
                                   if not chunks[key].get("is_test")][:6]
            # Relevance cliff: once ranked candidates fall far below the best
            # one, they are vocabulary coincidences. Returning fewer, stronger
            # sources beats padding the packet with lookalikes.
            cliff = (fused[ordered[0]] * (0.6 if grounded else 0.35)) if ordered else 0.0
            for key in ordered:
                if len(selected) >= ceiling or used >= budget:
                    break
                if fused[key] < cliff:
                    break
                row = chunks[key]
                take(row["path"], row["start_line"], row["end_line"],
                     tier="ranked", symbol=row.get("symbol", ""),
                     why="ranked match")

        # Targeted expansion: if a change task has context but no test evidence,
        # pull the nearest test rather than proposing an unverifiable edit.
        if (expand and task in ("fix", "feature", "refactor", "tests")
                and selected and not any(r["is_test"] for r in selected)):
            candidates = []
            for row in selected:
                stem = row["path"].rsplit("/", 1)[-1].rsplit(".", 1)[0]
                candidates.extend(redaction.split_identifier(stem))
                if row.get("symbol"):
                    candidates.append(row["symbol"])
            for hit in self.tests_for(candidates)[:1]:
                if take(hit["path"], max(1, hit["line"] - 6), hit["line"] + 40,
                        tier="test", why="nearest test for the changed files"):
                    packet.expanded = True
            if not packet.expanded:
                if any(entry["is_test"] for entry in self.entries.values()):
                    packet.gaps.append(Gap(
                        "NO_TEST_CONTEXT",
                        "This commit has test files, but none of them reference the "
                        "selected sources.",
                        "A repair here cannot be proven by the existing suite; add an "
                        "issue-specific regression test alongside the change."))
                else:
                    packet.gaps.append(Gap(
                        "NO_TESTS_IN_COMMIT",
                        "No test files were found in the indexed sources for this "
                        "commit.",
                        "Runtime verification cannot establish this repair. Generate a "
                        "regression test, or accept a statically checked candidate."))

        # The mirror of the expansion above: a change task whose packet holds
        # only tests asks the model to edit source it was never shown, and
        # test files are protected, so every proposal is refused however good
        # the model is. Pull in the implementation those tests exercise.
        if (expand and task in ("fix", "feature", "refactor")
                and selected and all(r["is_test"] for r in selected)):
            wanted = []
            for row in selected:
                if row.get("symbol"):
                    wanted.append(row["symbol"])
                stem = row["path"].rsplit("/", 1)[-1].rsplit(".", 1)[0]
                wanted.extend(redaction.split_identifier(stem))
            seen_names = set()
            for name in wanted:
                leaf = (name or "").split(".")[-1]
                if len(leaf) < 3 or leaf.lower() in seen_names:
                    continue
                seen_names.add(leaf.lower())
                for hit in self.definitions(leaf):
                    if hit.get("is_test"):
                        continue
                    if take(hit["path"], hit.get("start_line", 1),
                            hit.get("end_line", hit.get("start_line", 1)) + 20,
                            tier="definition", symbol=hit.get("symbol", ""),
                            why="implementation under test"):
                        packet.expanded = True
                        break
                if any(not r["is_test"] for r in selected):
                    break
            if all(r["is_test"] for r in selected):
                # No definition matched the test names either. Fall back to the
                # best ranked implementation chunk, ignoring the relevance
                # cliff: a weak editable source beats a packet of pure tests,
                # which cannot produce any accepted edit at all.
                for row in implementation_pool:
                    if take(row["path"], row["start_line"], row["end_line"],
                            tier="editable", symbol=row.get("symbol", ""),
                            why="nearest editable source"):
                        packet.expanded = True
                        break
            if all(r["is_test"] for r in selected):
                packet.gaps.append(Gap(
                    "NO_EDITABLE_SOURCE",
                    "Only test files matched this request, and tests are "
                    "protected from edits.",
                    "Name the file or function to change, or quote the failing "
                    "behaviour, so the implementation can be located."))

        # Strongest evidence first. The model reads this in order, and so does
        # the reviewer, so an exact definition must not sit behind a wide
        # file-header window that merely shares a path.
        # "editable" outranks tests here on purpose: on a change task it is
        # the only row an edit can land in, and the payload is trimmed from
        # the end, so leaving it last threw away the one source that mattered.
        order = {"definition": 0, "named-path": 1, "editable": 2,
                 "test": 3, "ranked": 4}
        selected.sort(key=lambda row: (order.get(row["tier"], 9), row["path"],
                                       row["start_line"]))
        packet.rows = selected[:rows]
        packet.tiers.setdefault("definitions", len(located))
        packet.tiers["selected"] = len(packet.rows)
        packet.tiers["bytes"] = sum(len(r["source"]) for r in packet.rows)
        return packet
