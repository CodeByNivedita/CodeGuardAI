import re
import unicodedata


MAX_OUTPUT_BYTES = 65536
MAX_OUTPUT_CHARS = 65536

REDACTED = "[REDACTED]"
TRUNCATED = "\n[OUTPUT TRUNCATED]"


_ANSI_CSI = re.compile(
    r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]"
)


_SECRET_PATTERNS = (
    # Credentials and environment variable assignments.
    re.compile(
        r"(?i)(?:^|[^a-z0-9])"
        r"(?:password|passwd|pwd|secret|token|"
        r"api[_-]?key|access[_-]?key|"
        r"authorization|private[_-]?key|"
        r"client[_-]?secret|connection[_-]?string)"
        r"""["']?[ \t]*[:=][^\r\n]*""",
        re.MULTILINE,
    ),

    # Plain credential labels.
    re.compile(
        r"(?i)\b(?:password|passwd|secret|token|"
        r"api[_-]?key|access[_-]?key|"
        r"authorization|bearer|basic)"
        r"\b[ \t]+[^\r\n]+"
    ),

    # Credentials embedded in URLs.
    re.compile(
        r"(?i)\b[a-z][a-z0-9+.-]{0,31}://"
        r"[^\s/@]+@"
    ),

    # GitHub tokens.
    re.compile(
        r"(?:ghp_|gho_|ghu_|ghs_|ghr_|"
        r"github_pat_)[A-Za-z0-9_]+"
    ),

    # API keys.
    re.compile(
        r"sk-[A-Za-z0-9_-]{12,}"
    ),

    # AWS access identifiers.
    re.compile(
        r"(?:AKIA|ASIA)[A-Z0-9]{16}"
    ),

    # JSON Web Tokens.
    re.compile(
        r"eyJ[A-Za-z0-9_-]+\."
        r"[A-Za-z0-9_-]+\."
        r"[A-Za-z0-9_-]+"
    ),

    # Slack tokens.
    re.compile(
        r"xox[baprs]-[A-Za-z0-9-]+"
    ),

    # GitLab personal access tokens.
    re.compile(
        r"glpat-[A-Za-z0-9_-]+"
    ),

    # Google API key format.
    re.compile(
        r"AIza[A-Za-z0-9_-]{35}"
    ),
)


_PRIVATE_KEY_HEADER = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----",
    re.IGNORECASE,
)


def _sanitize_terminal(text: str) -> str:
    """Remove terminal escape sequences and unsafe controls."""

    text = _ANSI_CSI.sub("", text)

    safe_characters: list[str] = []

    for character in text:

        if character == "\n":
            safe_characters.append(character)
            continue

        if character == "\t":
            safe_characters.append(" ")
            continue

        category = unicodedata.category(character)

        if category in {
            "Cc",
            "Cf",
            "Cs",
            "Zl",
            "Zp",
        }:
            continue

        safe_characters.append(character)

    return "".join(safe_characters)


def _redact_secrets(text: str) -> str:
    """Redact recognized credential and secret patterns."""

    if _PRIVATE_KEY_HEADER.search(text):
        return REDACTED

    for pattern in _SECRET_PATTERNS:
        text = pattern.sub(REDACTED, text)

    return text


def sanitize_output(
    data: bytes,
    *,
    truncated: bool = False,
) -> str:
    """Return bounded and sanitized subprocess output."""

    if type(data) is not bytes:
        raise TypeError(
            "Output must be bytes."
        )

    if type(truncated) is not bool:
        raise TypeError(
            "Truncation flag must be a boolean."
        )

    if len(data) > MAX_OUTPUT_BYTES or truncated:
        return REDACTED + TRUNCATED

    try:
        text = data.decode(
            "utf-8",
            errors="strict",
        )

    except UnicodeDecodeError:
        return REDACTED

    text = text.replace("\r\n", "\n")

    text = _sanitize_terminal(text)

    text = _redact_secrets(text)

    if len(text) > MAX_OUTPUT_CHARS:
        return REDACTED + TRUNCATED

    return text