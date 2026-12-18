"""Approve and audit a bounded snapshot check without touching the working tree."""
import json

from codeguard.core.context import canonicalize_root
from codeguard.core.orchestrator import Outcome
from codeguard.execution.sandbox_snapshot import capture, check_snapshot
from codeguard.security.inventory import identity
from codeguard.security.sandbox import approved_image
from codeguard.storage.models import AuditEvent


def run_snapshot(controller, *, confirm):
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
                 "INVALID_INPUT": "FAILED", "TIMEOUT": "FAILED"}.get(status, status)
        store.finish_session(sid, state)
        return Outcome(status, sid, reason)

    try:
        record("SANDBOX")
        try:
            image = approved_image()
            root = canonicalize_root(controller.root)
            expected = identity(root)
            snapshot = capture(root, expected)
        except (OSError, ValueError):
            return finish("DENIED", "An approved image and accessible project are required.")
        if not snapshot.paths:
            return finish("INVALID_INPUT", "No eligible Python source found.")
        preview = (
            "Compile-only snapshot in local Docker (no network or host mounts)\n"
            "128 MiB, 0.5 CPU, 16 processes, 12 s client timeout\n"
            f"Image: {image}\nSnapshot: {snapshot.digest}\n"
            f"Scope: {len(snapshot.paths)} Python files, {len(snapshot.omitted)} omission notices\n"
            + "\n".join(json.dumps(path) for path in snapshot.paths)
        )
        if confirm(preview) is not True:
            return finish("APPROVAL_DECLINED", "Snapshot check cancelled.")
        try:
            current = capture(root, expected)
            unchanged = current.digest == snapshot.digest and approved_image() == image
        except (OSError, ValueError):
            unchanged = False
        if not unchanged:
            return finish("CONFLICT", "Snapshot or image changed. Review again.")
        record("SANDBOX_APPROVED")
        result = check_snapshot(snapshot, image)
        if result.startswith("CLEANUP_UNKNOWN "):
            record("SANDBOX_CLEANUP_UNKNOWN")
            return finish("INCONCLUSIVE", "Check Docker Desktop for " + result.split()[1])
        if result == "TIMEOUT":
            record("SANDBOX_TIMEOUT")
            return finish("TIMEOUT", "Compiler timed out. Container removed.")
        if result == "INTERRUPTED":
            return finish("INTERRUPTED", "Compiler interrupted. Container removed.")
        if result == "VALID":
            record("SANDBOX_VALID")
            scope = "Partial scope" if snapshot.omitted else "Selected scope"
            return finish("SUCCESS", f"{scope}: syntax valid for {len(snapshot.paths)} Python files.")
        if result.startswith("INVALID "):
            record("SANDBOX_INVALID")
            return finish("INVALID_INPUT", "Compiler rejected " + result[8:])
        return finish("INCONCLUSIVE", "Check Docker Desktop and the approved image.")
    except KeyboardInterrupt:
        return finish("INTERRUPTED", "Snapshot check interrupted.")
    except Exception:
        try:
            return finish("INCONCLUSIVE", "Snapshot check or audit incomplete.")
        except Exception:
            return Outcome("INCONCLUSIVE", sid, "Audit closure unconfirmed.")
