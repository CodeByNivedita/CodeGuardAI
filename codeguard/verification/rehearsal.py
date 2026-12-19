"""Interactive simulation only. No transport or persistent grant loader."""
import os
import secrets
import sys
import threading
import time

from codeguard.modules import safe_patch as sp
from codeguard.modules.push_snapshot import require
from codeguard.verification.destination import preflight

TEXT = {
    "English": "Local fixture ref checked. Historical tests only. Approve one simulation?",
    "Hindi": "स्थानीय लक्ष्य जाँचा गया। टेस्ट पुराने हैं। एक बार अभ्यास की अनुमति दें?",
    "Hinglish": "Local target check hua. Tests purane hain. Ek rehearsal approve karein?",
}


def interactive(review):
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        return False
    print(review)
    return input("Type REHEARSE > ") == "REHEARSE"


def private_record(path, data):
    require(not os.path.lexists(path.with_suffix(".key")))
    body = sp.seal(path, data, create=True)
    with open(path, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
        sp.write(stream, body)
    sp.sync(path.parent)
    require(sp.load(path) == data)


def rehearse(agent, target, sid, scope, language="English", *, scenario="accept"):
    return _review(agent, target, sid, scope, language, scenario, interactive)


def _review(agent, target, sid, scope, language, scenario, confirm):
    """Private test seam. A failed or interrupted attempt cannot be resumed."""
    try:
        require(type(scenario) is str and scenario in ("accept", "reject", "timeout", "unknown"))
        plan = preflight(agent, target, sid, scope)
        deadline = time.monotonic_ns() + 60_000_000_000
        review = (TEXT[language] + "\nSIMULATION ONLY | LIVE PUBLICATION BLOCKED | 60s"
                  + "\nFixture " + plan["target"] + " / demo | " + scenario
                  + "\nBase " + plan["base"] + "\nHEAD " + plan["tip"] + "\nTree " + plan["tree"]
                  + "\nCommits {commits} | added/deleted/modified {changes} | checks {checks}".format(**plan)
                  + "\nEvidence " + plan["binding"])
        if confirm(review) is not True:
            return "DECLINED"
        require(time.monotonic_ns() < deadline)
        nonce = secrets.token_hex(24)
        data = dict(format="rehearsal.v1", plan=plan, nonce=nonce, deadline=deadline,
                    scenario=scenario, pid=os.getpid(), session=sid)
        path = sp.location(agent.store).with_name("rehearse-" + nonce + ".json")
        private_record(path, data)
        return _consume_once(agent, target, scope, path, data)()
    except (Exception, KeyboardInterrupt):
        return "BLOCKED"


def _consume_once(agent, target, scope, path, data):
    gate = threading.Lock()

    def consume():
        if not gate.acquire(blocking=False):
            return "BLOCKED"
        result = "BLOCKED"
        try:
            require(sp.location(agent.store).with_name("rehearse-" + data["nonce"] + ".json") == path
                    and os.getpid() == data["pid"] and sp.load(path) == data)
            # Exclusive claim burns even stale approvals. Never remove or retry.
            claim = path.with_suffix(".spent")
            with open(claim, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
                sp.write(stream, sp.seal(path, dict(state="CLAIMED", approval=data)))
            sp.sync(path.parent)
            require(time.monotonic_ns() < data["deadline"])
            require(preflight(agent, target, data["session"], scope) == data["plan"])
            require(sp.load(claim) == dict(state="CLAIMED", approval=data))
            require(sp.load(path) == data and time.monotonic_ns() < data["deadline"])
            result = "UNKNOWN"
            status = {"accept": "SIMULATED_ACCEPTED", "reject": "SIMULATED_REJECTED",
                      "timeout": "UNKNOWN", "unknown": "UNKNOWN"}[data["scenario"]]
            private_record(path.with_name(path.stem + "-result.json"), dict(approval=data, status=status))
            return status
        except (Exception, KeyboardInterrupt):
            return result

    return consume
