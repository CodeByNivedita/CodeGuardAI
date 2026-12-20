"""One bounded request using the existing terminal repair and local Ask paths."""
import re
import secrets
import sys
from time import monotonic

from codeguard.core.orchestrator import Outcome
from codeguard.modules import terminal_repair as repair
from codeguard.modules.smart_terminal import answer
from codeguard.security.inventory import identity


def classify(request):
    if type(request) is not str or not request.isprintable() or not 1 <= len(request) <= 256:
        raise ValueError
    parts = request.strip().split(maxsplit=1)
    if not parts:
        raise ValueError
    verb = parts[0].lower()
    if verb not in ("ask", "do"):
        return "ask", request.strip()
    if len(parts) != 2:
        raise ValueError
    text = parts[1]
    if verb == "ask":
        return "ask", text
    phrase = re.sub(r"[.।]$", "", " ".join(text.lower().split()))
    from codeguard.modules import advanced
    if phrase in advanced.REQUESTS:
        return advanced.REQUESTS[phrase][1], text
    from codeguard.modules.general_repair import REQUESTS
    if phrase in REQUESTS:
        return REQUESTS[phrase][1], text
    intent = repair.ROUTES.get(phrase)
    if not intent:
        raise ValueError
    return intent[2], text


def approve(preview):
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        return False
    print(preview)
    token = secrets.token_hex(4)
    print("Type " + token + " for this step only (Enter cancels): ", end="", flush=True)
    return sys.stdin.readline(10) == token + "\n" and sys.stdin.isatty() and sys.stdout.isatty()


def run(controller, request, *, cloud=False, apply=False, guard_factory=None,
        confirm=approve, progress=lambda message: None):
    try:
        stage, text = classify(request)
    except ValueError:
        return "invalid", Outcome("INVALID_INPUT", reason=repair.GUIDE)
    if cloud is not (stage in ("proposal", "apply")) or apply is not (stage == "apply"):
        return stage, Outcome("DENIED", reason="Check intent. Proposal requires --cloud. "
                              "Apply requires explicit apply wording, --cloud and --apply. "
                              "Ask and diagnosis take neither flag.")
    try:
        root = controller.root
        expected = identity(root)
        deadline = monotonic() + 300
        stopped = False

        def review(preview):
            nonlocal stopped
            if stopped or monotonic() >= deadline or identity(root) != expected:
                stopped = True
                return False
            accepted = confirm(preview) is True
            stopped = not (accepted and monotonic() < deadline and identity(root) == expected)
            return not stopped

        guard = guard_factory() if cloud else None
        result = repair.route(text, stage != "ask", root, expected, controller, guard, review, progress)
        if result is None and stage == "ask":
            result = answer(text, root, expected, explicit=True)
        if result is None:
            return stage, Outcome("INVALID_INPUT", reason=repair.GUIDE)
        return stage, result
    except (Exception, KeyboardInterrupt):
        return stage, Outcome("INCONCLUSIVE", reason="Stopped. Inspect local history and pending patches.")
