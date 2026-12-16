"""One approval and one local syntax check per session."""
from codeguard.core.orchestrator import Outcome
from codeguard.execution.sandbox import check
from codeguard.security.sandbox import authorize
from codeguard.storage.models import AuditEvent


def run_sandbox(source, controller, *, confirm, emit):
    store = controller.store
    try:
        store.migrate()
        sid = store.start_session()
    except Exception:
        return Outcome("INCONCLUSIVE", reason="Cannot start required audit.")

    def record(kind):
        store.append_event(AuditEvent(session_id=sid, kind=kind))

    def finish(status, reason):
        state = {"SUCCESS": "COMPLETED", "APPROVAL_DECLINED": "CANCELLED",
                 "TIMEOUT": "FAILED", "INVALID_INPUT": "FAILED"}.get(status, status)
        store.finish_session(sid, state)
        return Outcome(status, sid, reason)

    try:
        record("SANDBOX")
        try:
            image = authorize(source)
        except ValueError:
            return finish("DENIED", "Check snippet limits and CODEGUARD_SANDBOX_IMAGE.")
        emit("Review", "Python syntax only · no project access", 0, 2)
        preview = ("Compile only in local Docker · no network or repository mounts\n"
                   "128 MiB · 0.5 CPU · 16 processes · 12 s client timeout\n"
                   + image + "\nSnippet (escaped): " + ascii(source))
        if confirm(preview) is not True:
            return finish("APPROVAL_DECLINED", "No container requested.")
        if authorize(source) != image:
            return finish("DENIED", "Image changed. Review again.")
        emit("Check", "Starting isolated compiler", 1, 2)
        record("SANDBOX_APPROVED")
        result = check(source, image)
        if result.startswith("CLEANUP_UNKNOWN"):
            record("SANDBOX_CLEANUP_UNKNOWN")
            return finish("INCONCLUSIVE", "Check Docker Desktop for " + result.split()[1])
        if result == "TIMEOUT":
            record("SANDBOX_TIMEOUT")
            return finish("TIMEOUT", "Compiler timed out. Container removed.")
        if result != "VALID" and not result.startswith("INVALID line "):
            return finish("INCONCLUSIVE", "Check Docker Desktop and the local image.")
        valid = result == "VALID"
        record("SANDBOX_VALID" if valid else "SANDBOX_INVALID")
        emit("Cleanup", "Container removed", 2, 2)
        return finish("SUCCESS" if valid else "INVALID_INPUT",
                      "Python syntax valid. Snippet was not run." if valid else result)
    except Exception:
        try:
            return finish("INCONCLUSIVE", "Interrupted. Check Docker Desktop and history.")
        except Exception:
            return Outcome("INCONCLUSIVE", sid, "Audit incomplete. Check Docker Desktop.")
