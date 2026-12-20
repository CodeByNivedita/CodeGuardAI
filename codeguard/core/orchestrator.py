"""Phase 1 controller. Only ExecutionEngine may dispatch a process."""
from dataclasses import dataclass
import json
from pathlib import Path
from uuid import uuid4

from codeguard.core.context import canonicalize_root, inspect_context
from codeguard.execution.dependencies import compute_dependency_digest
from codeguard.execution.executor import ExecutionEngine
from codeguard.execution.output import sanitize_output
from codeguard.security.config import parse_policy_config, _reject_duplicate_keys
from codeguard.security.permits import PermitError, PermitService
from codeguard.security.policy import PolicyEngine
from codeguard.security.registry import parse_supported_argv, resolve, RegistryError
from codeguard.security.repository import GitRepositoryVerifier
from codeguard.storage.history import HistoryStore, read_private_runtime

CODES = {"SUCCESS": 0, "INVALID_INPUT": 2, "DENIED": 3, "APPROVAL_DECLINED": 4,
         "BUDGET_EXHAUSTED": 5, "CONFLICT": 6}
FINAL = {"SUCCESS": "COMPLETED", "INVALID_INPUT": "FAILED", "TIMEOUT": "FAILED",
         "APPROVAL_DECLINED": "CANCELLED"}


@dataclass(frozen=True)
class Outcome:
    status: str
    session_id: str | None = None
    reason: str = ""
    process_exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""

    @property
    def exit_code(self):
        return CODES.get(self.status, 1)


def _runtime(store):
    raw = read_private_runtime(store.directory, store.project)
    data = json.loads(raw, object_pairs_hook=_reject_duplicate_keys)
    if type(data) is not dict or set(data) != {"policy", "dependencies"}:
        raise ValueError("Invalid runtime")
    config = parse_policy_config(json.dumps(data["policy"], ensure_ascii=False))
    pins = data["dependencies"]
    if (not config.trusted_git_executable or
            compute_dependency_digest(pins) != config.trusted_git_dependencies_sha256):
        raise ValueError("Missing or inconsistent runtime pins")
    return config, pins


def _evaluate(config, action, context):
    return PolicyEngine(config, repository_verifier=GitRepositoryVerifier()).evaluate(
        action, context
    )


def _display(text):
    clean = sanitize_output(text.encode("utf-8"))
    return "".join(c if c.isprintable() or c == "\n" else "?" for c in clean)


class Orchestrator:
    def __init__(self, project_root, *, directory=None):
        self.root = canonicalize_root(Path(project_root))
        self.store = HistoryStore(self.root, directory=directory)

    def policy(self):
        """Inspect both templates without issuing authority or creating storage."""
        config, _ = _runtime(self.store)
        context = inspect_context(self.root)
        decisions = {}
        for argv in (("git", "status"), ("git", "branch", "--show-current")):
            action = resolve(parse_supported_argv(argv, uuid4().hex), context)
            decision = _evaluate(config, action, context)
            decisions[" ".join(argv)] = (decision.decision, decision.rule_id)
        return decisions

    def history(self, *, status=None, limit=20, offset=0):
        sessions = self.store.list_sessions(status=status, limit=limit, offset=offset)
        return [(s, self.store.list_events(s.session_id)) for s in sessions]

    def run_action(self, argv, *, prepare=None):
        """Optional trusted planning callback runs inside the required audit session."""
        try:
            self.store.migrate()
            sid = self.store.start_session()
        except (Exception, KeyboardInterrupt):
            try:
                if self.store.list_sessions(status="CREATED", limit=1):
                    return Outcome("CONFLICT", reason="Active session. Verify writer state.")
            except (Exception, KeyboardInterrupt):
                pass
            return Outcome("INCONCLUSIVE", reason="Cannot initialize required audit.")

        try:
            if prepare is None:
                result = self._run(sid, argv)
            else:
                if argv is not None:
                    raise ValueError("Conflicting action sources")
                plan = prepare(self.store, sid)
                if isinstance(plan, Outcome):
                    if plan.session_id != sid or plan.status not in {
                        "INVALID_INPUT", "DENIED", "APPROVAL_DECLINED",
                        "BUDGET_EXHAUSTED", "INCONCLUSIVE", "TIMEOUT",
                    }:
                        raise ValueError("Invalid planning stop")
                    result = plan
                else:
                    result = self._run(sid, plan)
        except KeyboardInterrupt:
            result = Outcome("INTERRUPTED", sid, "Interrupted. Check history before retrying.")
        except (RegistryError, PermitError):
            result = Outcome("DENIED", sid, "Resolution or authorization refused.")
        except Exception:
            result = Outcome("INCONCLUSIVE", sid, "Audit or execution failed. Do not retry automatically.")
        try:
            self.store.finish_session(sid, FINAL.get(result.status, result.status))
        except (Exception, KeyboardInterrupt):
            return Outcome("INCONCLUSIVE", sid, "Audit closure uncertain. Do not retry automatically.")
        return result

    def _run(self, sid, argv):
        if (type(argv) not in (tuple, list) or not argv or
                any(type(a) is not str or not a or len(a) > 128 for a in argv)):
            return Outcome("INVALID_INPUT", sid, "Invalid arguments.")
        request = parse_supported_argv(argv, uuid4().hex)
        context = inspect_context(self.root)
        action = resolve(request, context)
        try:
            config, pins = _runtime(self.store)
        except Exception:
            return Outcome("DENIED", sid, "Trusted runtime missing or invalid.")
        decision = _evaluate(config, action, context)
        self.store.record_policy(sid, action, decision)
        if decision.decision != "ALLOW":
            # No approval channel exists in Phase 1. Never imply a user declined.
            return Outcome("DENIED", sid, decision.decision + " " + decision.rule_id)

        permits = PermitService(config)
        try:
            engine = ExecutionEngine(config, permits, pins)
            permit = permits.issue_permit(action, context)
            execution = engine.execute(action, context, permit)
            if execution.action_id != action.action_id:
                raise ValueError("Unexpected result identity")
            self.store.record_result(sid, execution)
            return Outcome(execution.status, sid, decision.rule_id, execution.exit_code,
                           _display(execution.stdout), _display(execution.stderr))
        finally:
            permits.revoke_all()
