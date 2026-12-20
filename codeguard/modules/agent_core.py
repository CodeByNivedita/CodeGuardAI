"""Bounded local goal planner. Only the orchestrator can authorize actions."""
from dataclasses import dataclass
import re
from time import monotonic
from typing import Literal

from codeguard.core.orchestrator import Outcome
from codeguard.execution.output import sanitize_output
from codeguard.modules.command_guard import _TEMPLATES

Operation = Literal["current_branch", "git_status"]
BRANCH, STATUS = "current_branch", "git_status"
LABEL = {BRANCH: "Current branch", STATUS: "Working tree"}
HELP = ("Please clarify your goal. Try “current branch and git status”, "
        "“branch aur status dikhao” or “ब्रांच और स्थिति बताओ”.")


@dataclass(frozen=True)
class Plan:
    steps: tuple[Operation, ...]
    condition: str | None = None


def valid_name(name):
    return (bool(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]{0,79}", name))
            and name != "HEAD" and ".." not in name
            and all(part and not part.startswith(".") and not part.endswith((".", ".lock"))
                    for part in name.split("/"))
            and sanitize_output(name.encode()) == name)


# Only named, positive branch conditions. Never infer a condition from keywords.
_CONDITIONS = [
    r"if (?:i am on |i'm on |on |(?:the )?(?:current )?branch is )(\S+?)\s*,? (?:then )?",
    r"agar (?:current )?branch (\S+?) hai\s*,? (?:toh? )?",
    r"अगर (?:वर्तमान )?ब्रांच (\S+?) है\s*,? (?:तो )?",
]
_WORDS = set("""
please check show tell me my the which i am on what is current git branch and
whether working tree clean status changes uncommitted any are there do have
repo repository of this find out if get name also
meri mera main mai ka ki kaun kon si se par pe hu hoon hai aur batao btao
dikhao dikha do karo karke abhi kya hain
मेरी मेरा मैं अभी किस कौन सी पर हूँ हूं क्या है और भी की का बताओ बताइए
दिखाओ दिखाइए चेक करो गिट ब्रांच शाखा स्थिति स्टेटस वर्किंग ट्री साफ बदलाव हैं
""".split())


def plan_goal(text: str) -> Plan | None:
    if type(text) is not str or not 0 < len(text) <= 256:
        return None
    goal = " ".join(text.split()).strip(" .?।!")
    condition = None
    for pattern in _CONDITIONS:
        match = re.match(pattern, goal, re.I)
        if match:
            condition = match[1]
            if not valid_name(condition):
                return None
            goal = goal[match.end():]
            break
    words = goal.lower().replace(",", " ").split()
    tokens = set(words)
    if not tokens <= _WORDS:
        return None
    if ("if" in tokens and (words.count("if") != 1 or "tell me if" not in goal.lower())
            or re.search(r"(?:^| )(?:please )?(?:clean|साफ) ", goal.lower())
            or goal.lower().endswith((" and", " aur", " और"))):
        return None
    branch = bool(tokens & {"branch", "ब्रांच", "शाखा"})
    status = bool(tokens & {"status", "स्थिति", "स्टेटस", "changes", "बदलाव"}
                  or {"working", "tree"} <= tokens or {"वर्किंग", "ट्री"} <= tokens)
    if tokens & {"aur", "and", "और"} and not (branch and status):
        return None
    if tokens & {"clean", "साफ"} and (not status or tokens & {"करो", "karo"}):
        return None
    if condition:
        return Plan((BRANCH, STATUS), condition) if status and not branch else None
    steps = tuple(op for op, wanted in ((BRANCH, branch), (STATUS, status)) if wanted)
    return Plan(steps) if steps else None


def evidence(operation, result, previous=None):
    """Recognize only bounded C-locale Git evidence. Never display filenames."""
    text = result.stdout
    if (result.status != "SUCCESS" or result.process_exit_code != 0 or result.stderr
            or not text.endswith("\n") or len(text) >= 65536
            or "[REDACTED]" in text or "[OUTPUT TRUNCATED]" in text):
        return None
    if operation == BRANCH:
        name = text[:-1]
        return name if valid_name(name) else None
    lines = text[:-1].split("\n")
    if operation != STATUS or not lines[0].startswith("On branch "):
        return None
    name = lines[0][10:]
    if not valid_name(name) or (previous and previous != name):
        return None
    body = lines[1:]
    if body and re.fullmatch(r"Your branch is up to date with '[A-Za-z0-9_./-]+'\.", body[0]):
        body = body[1:]
    if body == ["", "nothing to commit, working tree clean"]:
        return "Clean"
    headings = {"Changes to be committed:", "Changes not staged for commit:",
                "Untracked files:", "Unmerged paths:"}
    if "nothing to commit, working tree clean" in body:
        return None
    section = None
    for line in body:
        if line in headings:
            section = line
        elif section and line.startswith(" ") and line.strip() and not line.lstrip().startswith("("):
            if section == "Untracked files:" or re.match(
                    r"\s+(modified|new file|deleted|renamed|copied|typechange|both modified):\s+\S", line):
                return "Changes present"
    return None


def policy_record(controller, result, operation):
    if not result.session_id:
        return "Unavailable"
    events = controller.store.list_events(result.session_id)
    policy = [e for e in events if e.kind == "POLICY" and e.operation == operation]
    if len(policy) != 1:
        return "Unavailable"
    if result.status == "SUCCESS":
        if ([e.kind for e in events] != ["START", "POLICY", "RESULT", "END"]
                or events[2].action_key != policy[0].action_key
                or events[2].status != "SUCCESS" or events[2].exit_code != 0):
            return "Unavailable"
    return policy[0].decision


def run_agent(text, controller, *, confirm, emit, clock=monotonic):
    """One task, at most two independent sessions, no retries or cloud calls."""
    deadline = clock() + 150
    plan = plan_goal(text)
    if not plan:
        return Outcome("INVALID_INPUT", reason=HELP)
    total = len(plan.steps)
    summary = " → ".join(LABEL[op] for op in plan.steps)
    if plan.condition:
        summary += f" (status only on {plan.condition})"
    rows = [f"{LABEL[op]} · Unresolved" for op in plan.steps]
    completed = 0
    previous = None
    sid = None

    def finish(status, note):
        report = f"{completed}/{total} verified · {note}\n" + "\n".join(rows)
        return Outcome(status, sid, report)

    try:
        emit("Plan", summary, 0, total)
        for index, operation in enumerate(plan.steps):
            if clock() >= deadline:
                return finish("BUDGET_EXHAUSTED", "Task deadline reached")
            if index and plan.condition and previous != plan.condition:
                rows[index] = "Working tree · Skipped (branch mismatch)"
                emit("Skip", rows[index], completed, total)
                return finish("SUCCESS", "Condition false. Status was not requested.")
            argv, description = _TEMPLATES[operation]
            label = LABEL[operation]
            prompt = (f"Plan · {summary}\nStep {index + 1}/{total} · {' '.join(argv)}\n"
                      f"{description}\nProject: {ascii(str(controller.root))}")

            def prepare(store, session):
                emit("Review", label, completed, total)
                if confirm(prompt) is not True:
                    return Outcome("APPROVAL_DECLINED", session)
                emit("Act", f"{label} · Requesting safety check", completed, total)
                if clock() >= deadline:
                    return Outcome("BUDGET_EXHAUSTED", session)
                return argv

            result = controller.run_action(None, prepare=prepare)
            sid = result.session_id
            policy = policy_record(controller, result, operation)
            emit("Observe", f"{label} · {result.status} · Policy {policy}", completed, total)
            if result.status != "SUCCESS":
                return finish(result.status, f"{label} stopped · Policy {policy}")
            if clock() >= deadline:
                return finish("BUDGET_EXHAUSTED", "Task deadline reached")
            value = evidence(operation, result, previous) if policy == "ALLOW" else None
            if not value:
                return finish("INCONCLUSIVE", "Unknown or inconsistent evidence. Check history.")
            if operation == BRANCH:
                previous = value
            rows[index] = f"{label} · {value} · Policy ALLOW"
            completed += 1
            emit("Verify", rows[index], completed, total)
        return finish("SUCCESS", "Evidence verified")
    except Exception:
        return finish("INCONCLUSIVE", "Task interrupted. Check history before retrying.")
