"""Build a commit-pinned code index from already verified source bytes.

The indexer never touches the filesystem or the network. It receives the same
`{path: bytes}` mapping the scanner already validated, and produces rows the
memory store can persist: file hashes, symbol ranges, and per-symbol chunks
described by a redacted term bag and an offline vector.
"""
from hashlib import sha256

from codeguard.intelligence.symbols import extract, is_test_path
from codeguard.memory import redaction
from codeguard.memory.vectors import embed

MAX_CHUNK_LINES = 120
MIN_CHUNK_LINES = 1
MAX_CHUNKS_PER_FILE = 90


def _chunk_id(path, start, end, digest):
    return sha256(("%s:%d:%d:%s" % (path, start, end, digest)).encode()).hexdigest()[:32]


def _weights(symbol, path):
    """Symbol name and path parts outrank body tokens when embedding a chunk.

    Without this, a 100-line function is described mostly by its loop
    variables, which is how a search for `take` lands on an i18n file.
    """
    weights = {}
    for term in redaction.split_identifier(symbol or ""):
        weights[term] = 3.0
    for part in path.replace("/", " ").replace(".", " ").split():
        for term in redaction.split_identifier(part):
            weights.setdefault(term, 1.6)
    return weights


def _slice(lines, start, end):
    return "".join(lines[start - 1:end])


def index_file(path, raw, *, language=None):
    """Index one file. Returns None when it cannot be read as text."""
    if type(raw) is not bytes or not raw:
        return None
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        return None
    if language is None:
        try:
            from dashboard.multi_scan import language as detect
            language = detect(path)
        except ImportError:
            language = None
    lines = text.splitlines(keepends=True)
    digest = sha256(raw).hexdigest()
    symbols = extract(path, raw)
    entry = dict(path=path, content_sha256=digest, language=language or "unknown",
                 lines=len(lines), bytes=len(raw), is_test=is_test_path(path),
                 symbols=symbols or [], chunks=[], parsed=symbols is not None)
    chunks = []
    covered = set()
    for symbol in (symbols or []):
        start = max(1, int(symbol["start_line"]))
        end = min(len(lines), max(start, int(symbol["end_line"])))
        if end - start + 1 > MAX_CHUNK_LINES:
            end = start + MAX_CHUNK_LINES - 1
        body = _slice(lines, start, end)
        if not body.strip():
            continue
        terms = redaction.terms(body) + tuple(redaction.split_identifier(symbol["symbol"]))
        terms = tuple(dict.fromkeys(terms))
        chunks.append(dict(
            chunk_id=_chunk_id(path, start, end, digest), symbol=symbol["symbol"],
            kind=symbol["kind"], start_line=start, end_line=end,
            content_sha256=sha256(body.encode("utf-8", "replace")).hexdigest(),
            terms=terms, vector=embed(terms, _weights(symbol["symbol"], path))))
        covered.update(range(start, end + 1))
        if len(chunks) >= MAX_CHUNKS_PER_FILE:
            break

    # Module-level code outside any symbol still matters: route tables, config
    # objects and JSX bodies live there. Cover the gaps in fixed windows.
    if len(chunks) < MAX_CHUNKS_PER_FILE:
        start = None
        for number in range(1, len(lines) + 1):
            inside = number in covered
            if not inside and start is None:
                start = number
            if (inside or number == len(lines)) and start is not None:
                end = number if not inside else number - 1
                while start <= end and len(chunks) < MAX_CHUNKS_PER_FILE:
                    stop = min(end, start + MAX_CHUNK_LINES - 1)
                    body = _slice(lines, start, stop)
                    if body.strip():
                        terms = redaction.terms(body)
                        chunks.append(dict(
                            chunk_id=_chunk_id(path, start, stop, digest), symbol="",
                            kind="block", start_line=start, end_line=stop,
                            content_sha256=sha256(
                                body.encode("utf-8", "replace")).hexdigest(),
                            terms=terms, vector=embed(terms, _weights("", path))))
                    start = stop + 1
                start = None
    entry["chunks"] = chunks
    return entry


# One parsed index per snapshot, so running several tasks against a large
# repository does not re-parse it every time. Keyed by the snapshot digest, so
# any change to any file produces a different key and a fresh index.
_CACHE = {}
_CACHE_MAX = 3


def index_sources_cached(files, *, limit=4000):
    """index_sources with a small per-process cache keyed by snapshot digest."""
    try:
        key = (source_digest(files), limit)
    except (TypeError, AttributeError):
        return index_sources(files, limit=limit)
    hit = _CACHE.get(key)
    if hit is not None:
        return hit
    result = index_sources(files, limit=limit)
    _CACHE[key] = result
    while len(_CACHE) > _CACHE_MAX:
        _CACHE.pop(next(iter(_CACHE)))
    return result


def index_sources(files, *, limit=4000):
    """Index a verified source mapping. Returns (entries, report)."""
    entries = []
    skipped = unparsed = 0
    for path in sorted(files):
        raw = files[path]
        if raw is None:
            skipped += 1
            continue
        if len(entries) >= limit:
            skipped += 1
            continue
        entry = index_file(path, raw)
        if entry is None:
            skipped += 1
            continue
        if not entry["parsed"]:
            unparsed += 1
        entries.append(entry)
    report = dict(
        files=len(entries), skipped=skipped, unparsed=unparsed,
        symbols=sum(len(e["symbols"]) for e in entries),
        chunks=sum(len(e["chunks"]) for e in entries),
        tests=sum(1 for e in entries if e["is_test"]))
    return entries, report


def source_digest(files):
    """A single digest identifying a whole source snapshot."""
    hasher = sha256()
    for path in sorted(files):
        raw = files[path]
        hasher.update(path.encode("utf-8"))
        hasher.update(b"\x00")
        hasher.update(sha256(raw).digest() if raw else b"\x00" * 32)
    return hasher.hexdigest()


def file_hashes(files):
    return {path: sha256(raw).hexdigest() for path, raw in files.items() if raw}
