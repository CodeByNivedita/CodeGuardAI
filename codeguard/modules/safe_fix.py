"""Review-only repair of one pasted snippet. Never execute or apply a suggestion."""
from difflib import SequenceMatcher
from time import monotonic

from codeguard.core.orchestrator import Outcome
from codeguard.execution.sandbox import check
from codeguard.llm.advice import safe
from codeguard.llm.repair import LANGUAGES
from codeguard.security.sandbox import authorize
from codeguard.storage import AuditEvent

ATTEMPTS = 3


def comparison(source, candidate):
    before, after = source.splitlines(True), candidate.code.splitlines(True)
    rows = []
    for tag, i, j, k, end in SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        rows.append([tag, "".join(before[i:j]), "".join(after[k:end])])
    return dict(cause=candidate.cause, code=candidate.code, rows=rows)


def run_fix(source, language, controller, guard, *, confirm, emit, automatic=False):
    store = controller.store
    try:
        store.migrate()
        sid = store.start_session()
    except Exception:
        return Outcome("INCONCLUSIVE", reason="Cannot start required audit.")

    def record(kind):
        store.append_event(AuditEvent(session_id=sid, kind=kind))

    def finish(status, reason):
        store.finish_session(sid, status)
        return Outcome("SUCCESS" if status == "COMPLETED" else status, sid, reason)

    deadline = monotonic() + 300
    try:
        record("SAFEFIX")
        if language not in LANGUAGES or not safe(source):
            return finish("DENIED", "Remove sensitive or unsupported text first.")
        try:
            image = authorize(source)
        except ValueError:
            return finish("DENIED", "Check snippet limits and the approved Docker image.")
        if type(automatic) is not bool:
            return finish("DENIED", "Unknown review mode.")
        if automatic:
            scope = (
                f"If syntax fails, send this original snippet and error line numbers to OpenAI "
                f"for up to {ATTEMPTS} paid attempts ({language})."
                if guard is not None else "AI off. Local Docker check only. No cloud transfer."
            )
            preview = (
                f"AutoFix · this snippet only · 5 minutes maximum for starting work.\n{scope}\n"
                "Docker may compile the original and up to three suggestions. "
                "No execution, workspace access or edits.\n"
                f"Image {image}\n\n{source}"
            )
            if confirm(preview) is not True:
                return finish("CANCELLED", "AutoFix declined or expired. No work started.")
            record("AUTOFIX_APPROVED")
            if guard is not None:
                record("FIX_CONSENT")
        seen = set()
        code = source
        for attempt in range(ATTEMPTS + 1):
            if authorize(code) != image:
                return finish("DENIED", "Image changed.")
            label = f"Candidate {attempt}" if attempt else "Original"
            if not automatic and confirm(f"{label} · Docker syntax only · no execution or mounts\n"
                       f"{image}\n{code}") is not True:
                return finish("CANCELLED", "Docker check declined or expired.")
            emit(label, "Checking syntax in Docker", attempt, ATTEMPTS)
            record("SANDBOX_APPROVED")
            if monotonic() >= deadline:
                return finish("BUDGET_EXHAUSTED", "Review time expired.")
            seen.add(code)
            result = check(code, image)
            if result == "VALID":
                record("SANDBOX_VALID")
                if not attempt:
                    return finish("COMPLETED", "Original syntax passed. No cloud request or execution.")
                emit(label, "Docker syntax passed · runtime untested", attempt, ATTEMPTS)
                emit("Review", "Syntax passed · ready for your decision", attempt, ATTEMPTS)
                if confirm(comparison(source, candidate)) is not True:
                    record("FIX_REJECTED")
                    return finish("CANCELLED", "Suggestion rejected or expired. No file changed.")
                record("FIX_ACCEPTED")
                return finish("COMPLETED", "Accepted for review only. Syntax passed. No execution or file changes.")
            if result.startswith("CLEANUP_UNKNOWN"):
                record("SANDBOX_CLEANUP_UNKNOWN")
                return finish("INCONCLUSIVE", "Check Docker cleanup for " + result.split()[1])
            if not result.startswith("INVALID line "):
                if result == "TIMEOUT":
                    record("SANDBOX_TIMEOUT")
                return finish("INCONCLUSIVE", "Docker check unavailable or timed out.")
            record("SANDBOX_INVALID")
            failed_line = int(result.split()[-1])
            emit(label, f"Syntax error near line {failed_line}", attempt, ATTEMPTS)
            if not attempt:
                line = failed_line
            if attempt == ATTEMPTS:
                return finish("FAILED", "Three unsuccessful suggestions. " + result)
            if guard is None:
                return finish("DENIED", result + ". AI off. Configure model and pricing.")
            if not automatic and confirm(f"Send original snippet and syntax line {line} to OpenAI? "
                       f"Attempt {attempt+1}/{ATTEMPTS} · {language} · charges may apply. "
                       f"Cancel to keep local.\n{source}") is not True:
                return finish("CANCELLED", result + ". Cloud request declined or expired.")
            if not automatic:
                record("FIX_CONSENT")
            if authorize(source) != image:
                return finish("DENIED", "Docker image changed. Start a new review.")
            emit("OpenAI", f"Generating suggestion {attempt+1} of {ATTEMPTS}", attempt, ATTEMPTS)
            if monotonic() >= deadline:
                return finish("BUDGET_EXHAUSTED", "Review time expired.")
            candidate, error = guard.suggest_fix(source, language, line, attempt+1,
                                                  audit=(store, sid), consent=True,
                                                  previous_line=failed_line if attempt and automatic else None)
            if error:
                status = {"budget_exhausted": "BUDGET_EXHAUSTED", "private": "DENIED"}
                if error == "budget_exhausted":
                    return finish("BUDGET_EXHAUSTED", "Session expired, usage unknown or budget reached. Check Usage.")
                return finish(status.get(error, "INCONCLUSIVE"), "AI stopped · " + error)
            code = candidate.code
            if automatic and code in seen:
                return finish("FAILED", "Repeated invalid snippet. Stopped to avoid duplicate work.")
        raise RuntimeError
    except Exception:
        try:
            return finish("INCONCLUSIVE", "Stopped. Check history and Docker Desktop.")
        except Exception:
            return Outcome("INCONCLUSIVE", sid, "Audit incomplete. Check history.")
