"""What memory is allowed to keep.

Memory never stores credentials, absolute host paths or raw sensitive logs.
Everything written to the durable store passes through this module first, so
there is one place to audit. Terms kept for lexical retrieval are identifier
shaped only; literal payloads are dropped rather than masked, because a masked
secret is still a secret with a hint attached.
"""
import re
import unicodedata

# Identifier-like tokens are the retrieval vocabulary. Anything else is noise
# for ranking and a privacy risk to retain.
_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]{1,63}")

# Splits camelCase, PascalCase and SCREAMING_SNAKE into retrievable parts.
_PARTS = re.compile(r"[A-Z]+(?![a-z])|[A-Z][a-z0-9]*|[a-z0-9]+|_+")

# A token that looks like key material, regardless of surrounding syntax.
_SECRETISH = re.compile(
    r"^(?:sk|pk|rk|ghp|gho|ghu|ghs|ghr|github_pat|xoxb|xoxa|xoxp|xoxr|xoxs|AIza|AKIA|ASIA)",
)

# Names whose *value* must never be retained, even as a term.
_SENSITIVE_NAME = re.compile(
    r"(?:pass(?:wd|word)?|pwd|secret|token|apikey|api_key|auth|credential|cookie|"
    r"private_key|privatekey|access_key|accesskey|session_key|bearer|otp|mfa|totp)",
    re.I,
)

# Lines withheld wholesale: assignments of long literals, connection strings,
# absolute user paths and anything matching the existing credential gate.
_LINE_WITHHOLD = re.compile(
    r"-----BEGIN|://|(?:[A-Za-z]:[\\/])|(?:/(?:home|Users|root)/)|"
    r"[A-Za-z0-9_+/=-]{40,}",
)

STOPWORDS = frozenset("""
the and for with that this from into than then they them there these those your yours
should when where which while what who whom why how code issue fix test tests have has
had return returns expected actual error errors function functions file files use used
using bug bugs not but all any can cannot will would could does did done get got set
new old add adds added make makes made run runs ran self none true false null undefined
import from def class const let var function return if else elif for while try except
catch finally raise throw throws async await yield lambda pass break continue global
print console log string number boolean object array list dict tuple int str float bool
""".split())

# Terms this short carry no retrieval signal once split.
MIN_TERM = 3
MAX_TERMS = 220


def _normalize(text):
    return unicodedata.normalize("NFKC", text)


def withhold_lines(text, *, marker="[withheld by privacy filter]"):
    """Replace whole lines that may carry credentials or host paths.

    Whole lines are withheld rather than substrings so a partial mask can never
    reconstruct a secret, and so a withheld line is never usable as an edit
    anchor downstream.
    """
    if type(text) is not str:
        return ""
    out = []
    for line in _normalize(text).splitlines():
        if not line.strip():
            out.append(line)
            continue
        if _LINE_WITHHOLD.search(line) or (
            _SENSITIVE_NAME.search(line) and re.search(r"[:=]\s*\S", line)
        ):
            out.append(marker)
            continue
        out.append(line)
    return "\n".join(out)


def split_identifier(name):
    """Split an identifier into retrievable lowercase parts, keeping the whole."""
    parts = {name.lower()}
    for piece in _PARTS.findall(name):
        piece = piece.strip("_").lower()
        if len(piece) >= MIN_TERM:
            parts.add(piece)
    return {p for p in parts if len(p) >= MIN_TERM and not p.isdigit()}


def terms(text, *, limit=MAX_TERMS):
    """Extract an identifier-shaped, de-credentialed term bag for ranking.

    The result is what memory keeps about a chunk of source. It is deliberately
    lossy: an attacker reading memory.db learns which identifiers a project
    uses, not the contents of its files.
    """
    if type(text) is not str:
        return ()
    collected = {}
    skip_next_value = False
    for raw in _TOKEN.findall(_normalize(text)):
        if _SECRETISH.match(raw):
            continue
        if _SENSITIVE_NAME.search(raw):
            # Keep neither the name nor whatever token follows it.
            skip_next_value = True
            continue
        if skip_next_value:
            skip_next_value = False
            continue
        for part in split_identifier(raw):
            if part in STOPWORDS:
                continue
            collected[part] = collected.get(part, 0) + 1
            if len(collected) > limit * 4:
                break
    ranked = sorted(collected.items(), key=lambda kv: (-kv[1], kv[0]))
    return tuple(term for term, _ in ranked[:limit])


def query_terms(text):
    """Terms for a user request. Keeps rarer words the source filter drops."""
    if type(text) is not str:
        return ()
    found = {}
    for raw in _TOKEN.findall(_normalize(text)):
        if _SECRETISH.match(raw) or _SENSITIVE_NAME.search(raw):
            continue
        for part in split_identifier(raw):
            if part in STOPWORDS:
                continue
            found[part] = found.get(part, 0) + 1
    return tuple(sorted(found, key=lambda t: (-found[t], t))[:120])


def safe_label(text, limit=200):
    """A short, printable, path-free label safe to show and to store."""
    if type(text) is not str:
        return ""
    cleaned = withhold_lines(text).replace("\n", " ")
    cleaned = "".join(c if c.isprintable() else " " for c in cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()[:limit]
