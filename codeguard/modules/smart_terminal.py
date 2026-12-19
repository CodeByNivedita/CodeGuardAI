"""Deterministic repository advice. Selectors filter evidence, never filesystem paths."""
from dataclasses import dataclass
from pathlib import PurePosixPath

from codeguard.core.context import canonicalize_root
from codeguard.core.orchestrator import Outcome
from codeguard.modules.code_intelligence import inspect_code
from codeguard.security.inventory import identity, safe_name


# Each phrase group maps to the same intent and evidence regardless of language.
GROUNDED = {
    "definition": ("definition|show definition", "परिभाषा दिखाओ", "definition dikhao"),
    "callers": ("callers|who calls", "कौन कॉल करता है", "kaun call karta hai"),
    "tests": ("relevant tests", "संबंधित टेस्ट", "relevant tests dikhao"),
}
QUESTIONS = {
    "summary": ("project summary|summarize this project|what is this project",
                "प्रोजेक्ट का सार बताओ|यह प्रोजेक्ट क्या है",
                "project ka summary batao|ye project kya hai"),
    "entry": ("entry points|where does this app start|where does this project start|"
              "where does this app starts|where does this project starts|"
              "where do i start this app|where do i start this project|what is the entry point",
              "एंट्री पॉइंट|यह ऐप कहाँ से शुरू होता है|यह ऐप कहां से शुरू होता है",
              "entry point batao|ye app kahan se start hota hai|app kaha se start hota hai"),
    "imports": ("local imports|what does this file import|show local relationships",
                "लोकल इंपोर्ट दिखाओ|इस फ़ाइल के इंपोर्ट बताओ",
                "local imports dikhao|ye file kya import karti hai"),
    "checks": ("next checks|what should i verify|is this ready to ship",
               "आगे क्या जाँचूँ|क्या यह रिलीज़ के लिए तैयार है",
               "aage kya check karun|kya ye release ke liye ready hai"),
}
ALIASES = {
    phrase: (intent, language)
    for intent, groups in (QUESTIONS | GROUNDED).items()
    for language, group in enumerate(groups)
    for phrase in group.split("|")
}

GUIDE = (
    "Try project summary, entry points, local imports, or next checks. Add : relative/label to select evidence.",
    "प्रोजेक्ट का सार बताओ, एंट्री पॉइंट, लोकल इंपोर्ट दिखाओ, या आगे क्या जाँचूँ। चयन के लिए : relative/label जोड़ें।",
    "Project ka summary batao, entry point batao, local imports dikhao, ya aage kya check karun. Selection ke liye : relative/label likho.",
)
INVALID = (
    "Use a relative component or file label from the report.",
    "रिपोर्ट से कंपोनेंट या फ़ाइल का सापेक्ष नाम चुनें।",
    "Report se component ya file ka relative label use karo.",
)
UNKNOWN = (
    "Label missing or ambiguous in current evidence. Use the full relative label.",
    "मौजूदा रिपोर्ट में यह नाम नहीं मिला या अस्पष्ट है। पूरा सापेक्ष नाम दें।",
    "Current evidence mein label missing ya ambiguous hai. Poora relative label do.",
)
INTRO = (
    ("Project summary", "Entry candidates", "Import relationships", "Verification gaps"),
    ("प्रोजेक्ट का सार", "संभावित एंट्री पॉइंट", "इंपोर्ट संबंध", "बाकी सत्यापन"),
    ("Project ka summary", "Possible entry points", "Import relationships", "Kaun se checks baaki hain"),
)
LIMITS = (
    "Static evidence only. Startup, installed dependencies, tests, build and release readiness are unverified.",
    "यह स्थिर विश्लेषण है। स्टार्टअप, इंस्टॉल की गई निर्भरताएँ, टेस्ट, बिल्ड और रिलीज़ का सत्यापन बाकी है।",
    "Ye static evidence hai. Startup, installed dependencies, tests, build aur release readiness abhi verify nahi hue.",
)
NEXT = (
    "Next: verify the candidate, then collect startup, dependency, test and build results for this revision.",
    "अगला कदम: संभावित एंट्री जाँचें, फिर इस रिविज़न के स्टार्टअप, निर्भरता, टेस्ट और बिल्ड के परिणाम लें।",
    "Agla step: candidate check karo, phir isi revision ke startup, dependencies, tests aur build ke results lo.",
)
EMPTY = ("No matching evidence.", "मिलता हुआ प्रमाण नहीं मिला।", "Matching evidence nahi mila.")
COVERAGE = (
    {"complete": "bounded scan complete", "empty": "empty", "partial": "partial", "unsupported": "unsupported"},
    {"complete": "सीमित स्कैन पूरा", "empty": "खाली", "partial": "आंशिक", "unsupported": "असमर्थित"},
    {"complete": "bounded scan complete", "empty": "khaali", "partial": "kuch evidence missing", "unsupported": "supported evidence nahi mila"},
)
DISPLAY_LIMIT = 12


@dataclass(frozen=True)
class Request:
    intent: str
    language: int
    selector: str | None


def parse_question(text):
    if not 1 <= len(text) <= 256 or not text.isprintable():
        return None
    phrase, sep, selector = text.partition(":")
    normalized = phrase.strip().rstrip("?.।!").casefold()
    match = ALIASES.get(" ".join(normalized.split()))
    return Request(*match, selector.strip() if sep else None) if match else None


def valid_selector(value):
    return value == "." or bool(value and all(safe_name(part) for part in value.split("/")))


def select_label(value, components, paths):
    labels = {c.location for c in components} | paths
    if value in labels:
        return value
    choices = {item for item in labels if PurePosixPath(item).name == value}
    return next(iter(choices)) if len(choices) == 1 else None


def evidence_line(row):
    line = f"{row.path}:{row.line}" if row.line is not None else row.path
    target = f" → {row.target}" if row.target else ""
    return f"{line} · {row.rule} · {row.status}{target}"


def answer(text, root, expected=None, *, explicit=False):
    """Return an inert outcome, or None for an unrelated legacy Ask request."""
    request = parse_question(text)
    # Reserve these prefixes even for malformed input so it cannot fall through to cloud.
    if request is None:
        prefix = " ".join(text[:256].partition(":")[0].strip().rstrip("?.।!").casefold().split())
        if any(prefix == key or prefix.startswith(key + " ")
               for key, (kind, _) in ALIASES.items() if kind in GROUNDED):
            return Outcome("INVALID_INPUT", reason="Use definition: symbol")
    if request is None:
        return Outcome("INVALID_INPUT", reason=GUIDE[0]) if explicit else None
    kind, lang, selector = request.intent, request.language, request.selector
    if kind in GROUNDED:
        return grounded(root, expected, selector, kind, lang)
    if selector is not None and not valid_selector(selector):
        return Outcome("INVALID_INPUT", reason=INVALID[lang])
    try:
        root = canonicalize_root(root)
        report = inspect_code(root, identity(root) if expected is None else expected)
    except (OSError, ValueError, RuntimeError):
        return Outcome("INCONCLUSIVE", reason=(
            "Current repository evidence is unavailable. Check the active project and retry.",
            "मौजूदा प्रोजेक्ट का प्रमाण उपलब्ध नहीं है। प्रोजेक्ट जाँचकर फिर कोशिश करें।",
            "Current repo evidence unavailable hai. Active project check karke retry karo.",
        )[lang])

    inventory = report.inventory
    components = inventory.components
    rows = (*report.entries, *report.imports, *report.gaps)
    if selector is not None:
        paths = {row.path for row in rows}
        selected = select_label(selector, components, paths)
        if selected is None:
            return Outcome("INVALID_INPUT", reason=UNKNOWN[lang])
        components = tuple(c for c in components if c.location == selected)
        rows = tuple(r for r in rows if r.path == selected or r.component == selected)

    if kind == "summary":
        evidence = [f"{c.location} · {signal}" for c in components for signal in c.signals]
        if selector is not None and not evidence:
            evidence = list(dict.fromkeys(evidence_line(r) for r in rows))
    elif kind == "checks":
        evidence = [f"{c.location} · {f}" for c in components for f in c.findings]
        evidence.extend(evidence_line(r) for r in rows if r.status in {
            "unknown", "ambiguous", "unresolved local", "external or unknown", "dynamic",
        })
    else:
        selected_rows = report.entries if kind == "entry" else report.imports
        allowed = set(rows) if selector is not None else None
        evidence = [evidence_line(r) for r in selected_rows if allowed is None or r in allowed]

    title = INTRO[lang][list(QUESTIONS).index(kind)]
    out = [f"{title} · {COVERAGE[lang][report.status]}",
           *(evidence[:DISPLAY_LIMIT] or [EMPTY[lang]])]
    if len(evidence) > DISPLAY_LIMIT:
        out.append(f"{DISPLAY_LIMIT}/{len(evidence)}")
    if report.omissions:
        out.append(("Scan omissions", "स्कैन में छूटी चीज़ें", "Scan mein chhooti cheezein")[lang]
                   + f" · {len(report.omissions)}")
    out.extend((LIMITS[lang], NEXT[lang]))
    return Outcome("SUCCESS", stdout="\n".join(out))


def grounded(root, expected, selector, kind, lang):
    from codeguard.modules.retrieval import retrieve, valid

    if not valid(selector):
        return Outcome("INVALID_INPUT", reason=("Use an exact function name.",
                       "फ़ंक्शन का सही नाम दें।", "Exact function naam do.")[lang])
    try:
        root = canonicalize_root(root)
        result = retrieve(root, identity(root) if expected is None else expected, selector, kind)
    except (Exception, KeyboardInterrupt):
        return Outcome("INCONCLUSIVE", reason=(
            "No verified match. Evidence missing, unresolved, ambiguous or changed.",
            "पुष्टि नहीं हुई। प्रमाण अधूरा, अस्पष्ट या बदला हुआ है।",
            "Match verify nahi hua. Evidence missing, unclear ya change hua hai.",
        )[lang])
    titles = {
        "definition": ("Exact definition", "सटीक परिभाषा", "Exact definition mili"),
        "call": ("Direct call", "सीधी कॉल", "Seedha call"),
        "test": ("Linked test · call depth", "संबंधित टेस्ट · कॉल दूरी", "Linked test · call distance"),
    }
    lines = [("Static links only. No tests run.", "केवल स्थिर संबंध। टेस्ट नहीं चले।",
              "Static links hain. Tests nahi chale.")[lang]]
    for row in result.records:
        distance = f" {row.distance}" if row.distance else ""
        lines.append(f"{titles[row.kind][lang]}{distance} · {row.label()}")
    lines.append(("Outside requested relation / over limit", "दायरे से बाहर / सीमा से अधिक",
                  "Scope se bahar / limit se zyada")[lang]
                 + f" · {result.excluded} / {result.truncated}")
    if result.cycle:
        lines.append(("Import cycle detected.", "इंपोर्ट चक्र मिला।", "Import cycle mila.")[lang])
    return Outcome("SUCCESS", stdout="\n".join(lines))
