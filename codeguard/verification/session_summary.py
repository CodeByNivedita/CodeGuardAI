"""Bounded historical interpretation. No test execution or release authority."""
import json
import re

from codeguard.verification import evidence

POST = {"PROPOSAL": "NOT_RUN", "APPLIED": "PASSED", "RESTORED": "NOT_VERIFIED"}


def summary(controller, sid):
    report = dict(session="UNAVAILABLE", proof="INCONCLUSIVE", kind="UNVERIFIED",
                  post_check="UNVERIFIED", historical=True, fresh_tests=False,
                  publication="BLOCKED")
    try:
        if type(sid) is not str or not re.fullmatch("[0-9a-f]{32}", sid):
            return report
        store = controller.store
        session = store.get_session(sid)
        if session.session_id != sid or session.project_key != store.project_key:
            return report
        report["session"] = session.status
        outcome = evidence.verify(controller, sid)
        if outcome.status == "CONFLICT":
            report["proof"] = "CONFLICT"
            return report
        if outcome.status != "SUCCESS" or outcome.session_id != sid:
            return report
        data = json.loads(outcome.stdout)
        kind = data["kind"]
        if (data["format"] != evidence.FORMAT or evidence.STATES[kind] != session.status
                or POST[kind] != data["post_check"] or type(data["checks"]) is not int
                or not 1 <= data["checks"] <= 32 or type(data["attempts"]) is not int
                or data["attempts"] not in (1, 2)):
            return report
        report.update(proof="MATCH", kind=kind, post_check=POST[kind],
                      checks=data["checks"], attempts=data["attempts"])
    except (Exception, KeyboardInterrupt):
        pass
    return report


def render(report):
    return ("Historical session {session} | proof {proof} | {kind} | post-check {post_check}"
            .format(**report) + (f" | checks {report['checks']} | attempts {report['attempts']}"
                                 if report["proof"] == "MATCH" else "")
            + "\nNo fresh tests in report | LIVE PUBLICATION BLOCKED")
