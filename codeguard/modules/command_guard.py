"""Single-step, read-only natural language plans. No provider-supplied argv."""
from time import monotonic
from types import MappingProxyType
from uuid import uuid4

from codeguard.core.orchestrator import Outcome
from codeguard.llm import Planner, Proposal
from codeguard.llm import provider
from codeguard.security.registry import parse_supported_argv

_TEMPLATES = MappingProxyType({
    "git_status": (("git", "status"), "Lists working tree changes. May reveal filenames."),
    "current_branch": (("git", "branch", "--show-current"),
                       "Shows the current branch name. Detached HEAD may return no name."),
})
_STOPS = {
    "ambiguous": ("INVALID_INPUT", "Choose one: Git status or current branch?"),
    "unsupported": ("INVALID_INPUT", "Only Git status and current branch are supported."),
    "private": ("DENIED", "Cloud disabled or request withheld by privacy checks."),
    "budget_exhausted": ("BUDGET_EXHAUSTED", "Planning limit reached."),
    "timeout": ("TIMEOUT", "Provider timed out. Check usage before retrying."),
    "unavailable": ("INCONCLUSIVE", "Provider unavailable."),
    "invalid_response": ("INCONCLUSIVE", "Invalid provider response."),
    "audit_failed": ("INCONCLUSIVE", "Required usage audit failed."),
}


class CommandGuard:
    """Keep this instance for the logical session, including after a refusal."""

    def __init__(self, settings, *, send=None):
        self._settings = settings
        self._planner = Planner(settings, send=provider.complete if send is None else send)
        self._deadline = monotonic() + settings.session_seconds

    def begin_task(self):
        """Refill this guard's per-task limits after the user approves a task."""
        self._planner.begin_task()
        self._deadline = monotonic() + self._settings.session_seconds

    def recover(self, packet, language, *, audit, consent):
        """Share the shell planner's call, time and spend limits."""
        return self._planner.recover(packet, language, audit=audit, consent=consent)

    def suggest_fix(self, source, language, line, attempt, *, audit, consent, previous_line=None):
        return self._planner.repair(source, language, line, attempt, audit=audit, consent=consent, previous_line=previous_line)

    def _plan(self, text, audit=None):
        sid = None if audit is None else audit[1]
        proposal = self._planner.propose(text, audit=audit)
        proposal = Proposal.model_validate(proposal.model_dump())
        if proposal.status != "proposed":
            status, message = _STOPS[proposal.status]
            return Outcome(status, sid, message)
        argv, explanation = _TEMPLATES[proposal.operation]
        parse_supported_argv(argv, uuid4().hex)
        return argv, f"{' '.join(argv)} | Read-only. {explanation}"

    def ask(self, text, *, audit=None):
        """Suggestion only. Optional usage audit, no permit or execution."""
        try:
            plan = self._plan(text, audit)
            if isinstance(plan, Outcome):
                return plan
            return Outcome("SUCCESS", reason=f"Suggestion only: {plan[1]}")
        except Exception:
            return Outcome("INCONCLUSIVE", reason="Planning failed.")

    def do(self, text, controller, *, confirm):
        """confirm is a trusted local UI callback, never an API request value."""
        def prepare(store, sid):
            plan = self._plan(text, (store, sid))
            if isinstance(plan, Outcome):
                return plan
            argv, preview = plan
            target = ascii(str(controller.root))
            if confirm(f"{preview}\nProject: {target}") is not True:
                return Outcome("APPROVAL_DECLINED", sid, "No confirmation.")
            if monotonic() >= self._deadline:
                return Outcome("BUDGET_EXHAUSTED", sid, "Session expired.")
            return argv

        return controller.run_action(None, prepare=prepare)

    def repository_task(self, packet, *, audit):
        return self._planner.repository_task(packet, audit=audit)

    def review_function(self, text, *, audit):
        """A single advice-only request sharing the active planner limits."""
        answer, error = self._planner.answer(text, [], audit=audit, review=True)
        if not error:
            return Outcome("SUCCESS", stdout=answer)
        reasons = {
            "review_length": "Output limit reached. Partial response withheld.",
            "review_filtered": "Provider filtered the response.",
            "review_refused": "Provider declined the review.",
            "review_oversize": "Reply exceeded the local display limit.",
            "review_empty": "Provider returned an empty answer.",
            "review_privacy": "Local privacy check withheld the answer.",
            "review_envelope": "Invalid provider response or usage data. Check billing before retrying.",
            "invalid_response": "Unsupported answer format. No content displayed."
        }
        if error in reasons:
            return Outcome("INCONCLUSIVE", reason=reasons[error])
        status, reason = _STOPS[error]
        return Outcome(status, reason=reason)

    def explain(self, text, history, *, audit):
        """Advice has no action, permit or confirmation path."""
        answer, error = self._planner.answer(text, history, audit=audit)
        if error:
            status, reason = _STOPS[error]
            if error == "private":
                reason = "Withheld locally. Remove private details, credentials, links or long IDs."
            if error == "invalid_response":
                reason = "Answer withheld or incomplete. Try a shorter, non-sensitive question."
            return Outcome(status, reason=reason)
        return Outcome("SUCCESS", stdout=answer)
