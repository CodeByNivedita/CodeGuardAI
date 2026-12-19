"""Interactive simulation only. No transport or persistent grant loader."""
import os
import re
import secrets
import sys
import threading
import time

from codeguard.modules import safe_patch as sp, pushguard
from codeguard.modules.push_snapshot import require
from codeguard.verification.destination import Fixture, preflight
from codeguard.verification.evidence import fingerprint

TEXT = {
    "English": "Local fixture ref checked. Historical tests only. Approve one simulation?",
    "Hindi": "स्थानीय लक्ष्य जाँचा गया। टेस्ट पुराने हैं। एक बार अभ्यास की अनुमति दें?",
    "Hinglish": "Local target check hua. Tests purane hain. Ek rehearsal approve karein?",
}


LABELS = {
    "English": ("Committed base to tip, index matches", "added/deleted/modified",
                "Intermediate commits", "Historical checks only, no fresh run", "No net changes"),
    "Hindi": ("बेस से अंतिम कमिट तक, इंडेक्स समान", "जोड़ीं/हटाईं/बदलीं",
              "बीच के कमिट", "केवल पुराने परीक्षण, दोबारा नहीं चलाए", "कुल बदलाव शून्य"),
    "Hinglish": ("Base se committed tip tak, index match", "jode/hataye/badle",
                 "Beech ke commits", "Purane checks, fresh run nahi hua", "Net change nahi hai"),
}
RESULTS = {"accept": "SIMULATED_ACCEPTED", "reject": "SIMULATED_REJECTED",
           "timeout": "UNKNOWN", "unknown": "UNKNOWN"}


def summary(plan, language):
    scope, actions, middle, checks, zero = LABELS[language]
    rows = [scope, f"{actions} {plan['changes']}",
            f"{middle} {plan['commits'] - 1} | {checks} {plan['checks']}"]
    for kind, labels in pushguard._CATEGORIES.items():
        if kind in plan["groups"]:
            rows.append(f"{labels[0]} {plan['groups'][kind]}")
    if not plan["groups"]:
        rows.append(zero)
    return "\n".join(rows)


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
        require(type(scenario) is str and scenario in RESULTS)
        plan = preflight(agent, target, sid, scope)
        deadline = time.monotonic_ns() + 60_000_000_000
        attempt = secrets.token_hex(16)
        details = summary(plan, language)
        review = (TEXT[language] + "\nSIMULATION ONLY | LIVE PUBLICATION BLOCKED | 60s"
                  + "\nFixture " + plan["target"] + " / demo | " + scenario
                  + "\nBase " + plan["base"] + "\nHEAD " + plan["tip"] + "\nTree " + plan["tree"]
                  + "\nAttempt " + attempt + "\n" + details
                  + "\nEvidence " + plan["binding"])
        if confirm(review) is not True:
            return "DECLINED"
        require(time.monotonic_ns() < deadline)
        nonce = secrets.token_hex(24)
        data = dict(format="rehearsal.v2", attempt=attempt, project=agent.store.project_key,
                    language=language, review=fingerprint([plan, language, details]),
                    plan=plan, nonce=nonce, deadline=deadline,
                    scenario=scenario, pid=os.getpid(), session=sid)
        path = sp.location(agent.store).with_name("rehearse-" + attempt + ".json")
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
            require(sp.location(agent.store).with_name("rehearse-" + data["attempt"] + ".json") == path
                    and os.getpid() == data["pid"] and sp.load(path) == data)
            # Exclusive claim burns even stale approvals. Never remove or retry.
            claim = path.with_suffix(".spent")
            with open(claim, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
                sp.write(stream, sp.seal(path, dict(state="CLAIMED", approval=data)))
            sp.sync(path.parent)
            require(time.monotonic_ns() < data["deadline"])
            require(preflight(agent, target, data["session"], scope) == data["plan"])
            lang = data["language"]
            require(fingerprint([data["plan"], lang, summary(data["plan"], lang)]) == data["review"])
            require(sp.load(claim) == dict(state="CLAIMED", approval=data))
            require(sp.load(path) == data and time.monotonic_ns() < data["deadline"])
            result = "UNKNOWN"
            status = RESULTS[data["scenario"]]
            private_record(path.with_name(path.stem + "-result.json"), dict(approval=data, status=status))
            return status
        except (Exception, KeyboardInterrupt):
            return result

    return consume


def _hex(value, size):
    require(type(value) is str and len(value) == size and re.fullmatch("[0-9a-f]+", value))


def _counts(values):
    require(type(values) is list and len(values) == 3
            and all(type(n) is int and 0 <= n <= 256 for n in values))


def _validate(data, store, target, sid, attempt, scenario):
    require(type(data) is dict and set(data) == {
        "format", "attempt", "project", "plan", "language", "review", "nonce", "deadline", "scenario", "pid", "session"})
    require(data["format"] == "rehearsal.v2" and data["attempt"] == attempt
            and data["project"] == store.project_key and data["session"] == sid
            and data["scenario"] == scenario)
    _hex(data["nonce"], 48)
    _hex(data["review"], 64)
    require(data["language"] in LABELS)
    _hex(data["project"], 64)
    for field in ("deadline", "pid"):
        require(type(data[field]) is int and 0 < data[field] < 2**64)
    plan = data["plan"]
    require(type(plan) is dict and set(plan) == {
        "target", "branch", "base", "tip", "tree", "checks", "commits", "changes", "groups", "binding"})
    require(plan["branch"] == "demo" and plan["target"] == target.identity and plan["base"] != plan["tip"])
    for key in ("base", "tip", "tree", "target", "binding"):
        _hex(plan[key], 64 if key in ("target", "binding") else 40)
    for key in ("checks", "commits"):
        require(type(plan[key]) is int and 1 <= plan[key] <= 32)
    groups = plan["groups"]
    require(type(groups) is dict and groups.keys() <= pushguard._CATEGORIES.keys())
    for row in groups.values():
        _counts(row)
        require(any(row))
    _counts(plan["changes"])
    lang = data["language"]
    require(fingerprint([plan, lang, summary(plan, lang)]) == data["review"])
    require(plan["changes"] == [sum(row[i] for row in groups.values()) for i in range(3)])


def _present(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    sp._inspect(path)
    return True


def _observe(store, target, sid, attempt, scenario):
    path = sp.location(store).with_name("rehearse-" + attempt + ".json")
    claim = path.with_suffix(".spent")
    result = path.with_name(path.stem + "-result.json")
    data = sp.load(path)
    _validate(data, store, target, sid, attempt, scenario)
    if not _present(claim):
        require(not _present(result) and not _present(result.with_suffix(".key")))
        return data, "UNCLAIMED"
    # Canonical comparison also distinguishes JSON true from integer 1.
    require(sp.seal(path, sp.load(claim)) == sp.seal(path, dict(state="CLAIMED", approval=data)))
    if not _present(result):
        return data, "UNKNOWN"
    status = RESULTS[scenario]
    require(sp.seal(result, sp.load(result)) == sp.seal(result, dict(approval=data, status=status)))
    return data, "SIMULATED_TIMEOUT" if scenario == "timeout" else status


def outcome(store, target, sid, attempt, scenario):
    """Historical observation only. Requires an independently retained fixture identity."""
    try:
        _hex(attempt, 32)
        _hex(sid, 32)
        require(type(target) is Fixture and type(scenario) is str and scenario in RESULTS)
        first = _observe(store, target, sid, attempt, scenario)
        require(first == _observe(store, target, sid, attempt, scenario))
        return first[1]
    except (Exception, KeyboardInterrupt):
        return "INVALID"


def describe(status, language="English"):
    codes = ("SIMULATED_ACCEPTED", "SIMULATED_REJECTED", "SIMULATED_TIMEOUT",
             "UNKNOWN", "UNCLAIMED", "INVALID")
    labels = {
        "English": ("Historical simulation only", "accepted", "rejected", "timeout",
                    "unknown", "unclaimed", "invalid evidence"),
        "Hinglish": ("Sirf purani simulation", "accept hua", "reject hua", "time khatam",
                     "pata nahi", "claim nahi hua", "saboot invalid"),
        "Hindi": ("केवल पुराना अभ्यास", "स्वीकृत", "अस्वीकृत", "समय समाप्त",
                  "अज्ञात", "दावा नहीं हुआ", "अमान्य प्रमाण"),
    }[language]
    return labels[0] + " | " + labels[1 + codes.index(status if status in codes else "INVALID")]
