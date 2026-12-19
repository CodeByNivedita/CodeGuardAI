"""Local committed-tree evidence. No publication or repair authority."""
import base64
import json
import os
import re
import time
from pathlib import Path

from codeguard.core.orchestrator import Outcome
from codeguard.execution import testguard
from codeguard.modules import pushguard, safe_patch as sp
from codeguard.modules.push_snapshot import Reader, require
from codeguard.security.source_reader import EACH, EXCLUDED, FILES, TOTAL, safe_name
from codeguard.storage.models import AuditEvent
from codeguard.verification.evidence import fingerprint, policy

FORMAT = "codeguard.git-candidate.v1"
PROMPT = {
    "English": "Run all committed tests in isolated Docker? Approve only a trusted reviewed tree.",
    "Hindi": "क्या अलग Docker में सभी कमिट किए टेस्ट चलाएँ? केवल जाँचे हुए कोड को अनुमति दें।",
    "Hinglish": "Committed tests isolated Docker mein chalayein? Sirf reviewed trusted code approve karein.",
}


def rules():
    package = Path(__file__).resolve().parents[1]
    names = ("verification/candidate", "modules/pushguard", "modules/push_snapshot",
             "security/source_reader", "security/inventory", "security/policy", "execution/capture",
             "execution/windows_job", "execution/windows_launch", "execution/process", "execution/output")
    return fingerprint([policy(), pushguard.POLICY, [
        sp.digest((package / (name + ".py")).read_bytes().replace(b"\r\n", b"\n"))
        for name in names]])


def snapshot(root, branch, scope):
    checks = scope.split(",")
    require(1 <= len(checks) <= 32 and len(set(checks)) == len(checks)
            and all(len(c) <= 200 and testguard.NODE.fullmatch(c) for c in checks))
    image = os.environ["CODEGUARD_TESTGUARD_IMAGE"]
    require(re.fullmatch("sha256:[0-9a-f]{64}", image))
    reader = Reader(root, time.monotonic() + 30)
    binding, chain, index = reader.snapshot(branch, os.environ["CODEGUARD_PUSH_ORIGIN"])
    entries, commit = chain[-1]
    require(len(chain) > 1 and index == entries and 0 < len(entries) <= FILES)
    files = {}
    total = 0
    for name, mode, oid in sorted(entries.values()):
        require(mode == 0o100644 and re.fullmatch(r"(?:[A-Za-z_]\w*/)*[A-Za-z_]\w*\.py", name)
                and name.split("/")[-1].lower() != "conftest.py"
                and all(safe_name(p) and not EXCLUDED.search(p) for p in name.split("/")))
        data = reader.obj(oid, b"blob")
        total += len(data)
        require(len(data) <= EACH and total <= TOTAL)
        files[name] = base64.b64encode(data).decode("ascii")
    require(all(c.split("::")[0] in files for c in checks))
    payload = json.dumps([list(files.items()), checks, 1]).encode()
    manifest = dict(git=sp.digest(repr(binding).encode()), tip=binding[-2],
                    tree=commit.splitlines()[0][5:].decode(),
                    history=fingerprint([sp.digest(c) for _, c in chain]),
                    export=sp.digest(payload), scope=fingerprint(checks), count=len(checks),
                    runtime=fingerprint([image, testguard.RUNNER]), policy=rules())
    return binding, manifest, payload, image


def scan(root, branch, plan):
    value = pushguard._scan(root, branch, expected=plan[0])
    require(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value))
    return value


def receipt(store, sid):
    require(re.fullmatch("[0-9a-f]{32}", sid))
    return sp.location(store).with_name("candidate-" + sid + ".json")


def audit(store, sid):
    session = store.get_session(sid)
    events = store.list_events(sid)
    require(session.status == "COMPLETED" and session.project_key == store.project_key
            and [e.kind for e in events] == ["START", "TESTGUARD", "TESTGUARD_APPROVED",
                                             "TESTGUARD_COMPLETE", "END"])
    return fingerprint([session.model_dump(), [e.model_dump() for e in events]])


def passed(result, count):
    require(result["status"] == "PASSED" and result["results"] == ["PASS"] * count
            and result["counts"] == {"PASS": count} and type(result["exit"]) is int
            and result["exit"] == 0 and "cleanup_unknown" not in result
            and all(re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", result[k])
                    for k in ("python", "pytest")))


def record(store, sid, manifest, digest, result):
    passed(result, manifest["count"])
    return dict(format=FORMAT, sid=sid, project=store.project_key, candidate=manifest,
                scan=digest, approval=audit(store, sid), result=result)


def run(controller, branch, scope, language, *, confirm, sid=""):
    store, root = controller.store, controller.root
    active = None
    try:
        label = pushguard.LABELS[language][0]
        require(root == store.project)
        if sid:
            saved = sp.load(receipt(store, sid))
            require(saved["format"] == FORMAT and saved["sid"] == sid)
        plan = snapshot(root, branch, scope)
        _, manifest, payload, image = plan
        digest = scan(root, branch, plan)
        require(snapshot(root, branch, scope) == plan)
        if sid:
            require(saved == record(store, sid, manifest, digest, saved["result"]))
            return Outcome("SUCCESS", sid, "LOCAL MATCH | Historical tests only. " + label)

        store.migrate()
        active = store.start_session()

        def event(kind):
            store.append_event(AuditEvent(session_id=active, kind="TESTGUARD" + kind))

        event("")
        preview = (PROMPT[language] + "\nNo network or mounts. 30s, 256 MiB, 32 processes."
                   + "\n" + label + "\nHEAD " + manifest["tip"] + " | tree " + manifest["tree"]
                   + "\nChecks " + str(manifest["count"]) + " | scope " + manifest["scope"]
                   + "\nPlan " + fingerprint([manifest, digest]))
        if confirm(preview) is not True:
            store.finish_session(active, "CANCELLED")
            return Outcome("APPROVAL_DECLINED", active, label)
        require(snapshot(root, branch, scope) == plan and scan(root, branch, plan) == digest)
        event("_APPROVED")
        result = testguard.execute(payload, image, manifest["count"])
        passed(result, manifest["count"])
        require(scan(root, branch, plan) == digest and snapshot(root, branch, scope) == plan)
        event("_COMPLETE")
        store.finish_session(active, "COMPLETED")
        sid, active = active, None
        path = receipt(store, sid)
        require(not os.path.lexists(path) and not os.path.lexists(path.with_suffix(".key")))
        data = record(store, sid, manifest, digest, result)
        sealed = sp.seal(path, data, create=True)
        require(len(sealed) < 8192)
        with open(path, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
            sp.write(stream, sealed)
        sp.sync(path.parent)
        require(sp.load(path) == data)
        return Outcome("SUCCESS", sid, "LOCAL PASS | " + label)
    except (Exception, KeyboardInterrupt) as error:
        if active:
            try:
                store.finish_session(active, "INTERRUPTED" if isinstance(error, KeyboardInterrupt)
                                     else "INCONCLUSIVE")
            except Exception:
                return Outcome("INCONCLUSIVE", reason="BLOCKED | Audit closure unknown.")
        return Outcome("INCONCLUSIVE", reason="BLOCKED | Candidate incomplete, cancelled or stale.")
