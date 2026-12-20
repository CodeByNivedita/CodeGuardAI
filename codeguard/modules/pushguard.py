"""Local PushGuard. No publication capability."""
import hashlib
import json
import os
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from codeguard.modules.push_snapshot import Reader, read, require

POLICY = "pushguard-local-v2"
LABELS = {
    "English": ("Local preview only. Remote freshness unknown. Publication blocked.",
                "Update", "Review README for", "changed paths"),
    "Hinglish": ("Sirf local preview. Remote ki freshness unknown hai. Push blocked hai.",
                 "Update karo", "README check karo", "badle hue paths"),
    "Hindi": ("केवल स्थानीय पूर्वावलोकन। रिमोट की स्थिति अज्ञात है। प्रकाशन अवरुद्ध है।",
              "बदलें", "README की समीक्षा करें", "बदले हुए पथ"),
}


def verdict(code, output):
    if code == 42:
        return True
    require(code == 0 and json.loads(output) == [])
    return False


def completed(managed, code, sent, size, alive):
    out, err = managed.stdout, managed.stderr
    require(not alive and sent == [size] and type(code) is int
            and not any(c.truncated or c.failed for c in (out, err))
            and not err.captured_bytes)
    text = out.sanitized_text()
    require(len(text.encode()) == out.captured_bytes)
    if code == 42:
        rows = json.loads(text)
        require(type(rows) is list and rows and all(
            isinstance(row, dict) and isinstance(row.get("RuleID"), str)
            and row["RuleID"] for row in rows))
    return verdict(code, text)


def probe(scanner, deadline):
    # Synthetic, freshly generated input. A disabled detector must never look clean.
    marker = b'api_key = "' + os.urandom(24).hex().encode("ascii") + b'" # gitleaks:allow\n'
    require(scanner(b"ordinary text\n", deadline) is False)
    require(scanner(marker, deadline) is True)


class Gitleaks:
    """Only independently pinned Windows installations outside the project."""
    def __init__(self, root):
        self.root = root
        self.exe, self.rules = (Path(os.environ["CODEGUARD_" + key])
                                for key in ("GITLEAKS", "GITLEAKS_RULES"))
        self.identity = self.check()

    def check(self):
        require(os.name == "nt" and self.exe.name.lower() == "gitleaks.exe")
        pins = []
        for path, key, size in ((self.exe, "GITLEAKS", 67108864),
                                (self.rules, "GITLEAKS_RULES", 262144)):
            require(path.is_absolute() and len(path.drive) == 2 and ".." not in path.parts
                    and ":" not in str(path)[2:] and not path.is_relative_to(self.root)
                    and not any(part.endswith((" ", ".")) or getattr(os.path, "isreserved", lambda _: False)(part)
                                for part in path.parts[1:]))
            data = read(path, size)
            require(not path.resolve(strict=True).is_relative_to(self.root))
            pin = os.environ["CODEGUARD_" + key + "_SHA256"]
            require(hashlib.sha256(data).hexdigest() == pin)
            pins.append(pin)
        import tomllib
        rules = tomllib.loads(data.decode())
        require(rules.get("extend") == {"useDefault": True} and rules["extend"]["useDefault"] is True and set(rules) == {"extend"})
        require(all(os.environ["CODEGUARD_" + key] == str(path)
                    for key, path in (("GITLEAKS", self.exe), ("GITLEAKS_RULES", self.rules))))
        return tuple(pins)

    def __call__(self, payload, deadline):
        from codeguard.execution.windows_job import WindowsJob
        from codeguard.execution.windows_launch import CREATE_SUSPENDED, _start_contained_process

        def verify():
            require(self.check() == self.identity)

        verify()
        until = min(deadline, time.monotonic() + 5)
        args = [str(self.exe), "stdin", "--config", str(self.rules), "--redact",
                "--ignore-gitleaks-allow", "--no-banner", "--log-level", "warn", "--exit-code", "42",
                "--report-format", "json", "--report-path", "-"]
        temp = Path(os.environ["TEMP"])
        require(temp.is_absolute() and len(temp.drive) == 2 and ".." not in temp.parts
                and not temp.is_relative_to(self.root)
                and not temp.resolve(strict=True).is_relative_to(self.root))
        with tempfile.TemporaryDirectory(dir=temp) as cwd, WindowsJob() as job:
            require(not Path(cwd).resolve().is_relative_to(self.root))
            process = subprocess.Popen(args, cwd=cwd, shell=False, env={"SystemRoot": os.environ["SystemRoot"]},
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       creationflags=CREATE_SUSPENDED | subprocess.CREATE_NO_WINDOW)
            sent = []
            def send():
                try:
                    with process.stdin as pipe:
                        written = pipe.write(payload)
                        pipe.flush()
                    sent.append(written)
                except OSError:
                    sent.clear()

            managed = None
            try:
                managed = _start_contained_process(process, job, deadline_ns=int(until * 1e9),
                                                    verify_inputs=verify)
                writer = threading.Thread(target=send, daemon=True)
                writer.start()
                code = managed.wait(until - time.monotonic())
                require(time.monotonic() < until)
                require(managed.terminate_tree(2) and managed.finish_capture(2))
                writer.join(1)
                verify()
                return completed(managed, code, sent, len(payload), writer.is_alive())
            finally:
                if managed:
                    try:
                        managed.terminate_tree(2)
                    finally:
                        managed.close()
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=2)
                process.stdin.close()


def proof(root, sid):
    if not sid:
        return "PROOF_MISSING"
    if not re.fullmatch("[0-9a-f]{32}", sid):
        return "PROOF_INVALID"
    from codeguard.core.orchestrator import Orchestrator
    from codeguard.verification.evidence import verify
    result = verify(Orchestrator(root), sid)
    if result.status != "SUCCESS":
        return "PROOF_STALE_OR_INVALID"
    return classify(json.loads(result.stdout))


def classify(record):
    if record["kind"] == "APPLIED" and record["post_check"] == "PASSED":
        return "APPLIED_PYTHON_SCOPE_ONLY"
    return "PROOF_NOT_APPLIED"


def sensitive(path):
    return any(part.startswith((".env", "id_rsa", "id_ed25519", "credentials", "secrets"))
               or part.endswith((".pem", ".p12", ".key", ".pfx", ".kdbx"))
               or part in (".netrc", ".npmrc", ".aws", ".ssh")
               for part in path.lower().split("/"))


# Only fixed vocabulary reaches the terminal. Never interpolate repository text.
_CATEGORIES = {
    "cli": ("CLI", "Check CLI examples and options.", "CLI examples aur options check karo.", "CLI के उदाहरण और विकल्प जाँचें।"),
    "deps": ("dependencies", "Check installation steps and versions.", "Setup steps aur versions check karo.", "स्थापना के चरण और संस्करण जाँचें।"),
    "tests": ("tests", "Check test instructions and prerequisites.", "Test steps aur prerequisites check karo.", "परीक्षण के चरण और ज़रूरतें जाँचें।"),
    "readme": ("README", "", "", ""),
    "py": ("Python", "Check documented Python usage.", "Python usage ke examples check karo.", "Python के उपयोग के उदाहरण जाँचें।"),
    "docs": ("Markdown", "Check documentation links.", "Docs ke links check karo.", "दस्तावेज़ों के लिंक जाँचें।"),
    "other": ("other", "", "", ""),
}
_WORDS = {
    "English": (1, "Suggested subject", ("Add", "Modify", "Remove"), "No net changes",
                ("README added", "README modified", "README removed. Check replacement documentation.")),
    "Hinglish": (2, "Commit sujhav", ("Jodo", "Badlo", "Hatao"), "Net change nahi hai",
                 ("README add hua", "README badla", "README hata. Replacement docs check karo.")),
    "Hindi": (3, "सुझाया गया शीर्षक", ("जोड़ें", "बदलें", "हटाएँ"), "कुल बदलाव शून्य",
              ("README जोड़ा गया", "README बदला गया", "README हटाया गया। वैकल्पिक दस्तावेज़ जाँचें।")),
}


def _category(path):
    parts = path.lower().split("/")
    leaf = parts[-1]
    if len(parts) == 1 and leaf in ("readme", "readme.md", "readme.rst", "readme.txt"):
        return "readme"
    if ("tests" in parts[:-1] or "test" in parts[:-1] or leaf.startswith("test_")
            or leaf.endswith("_test.py") or ".test." in leaf or ".spec." in leaf):
        return "tests"
    if leaf in ("cli.py", "__main__.py", "cli.js", "cli.ts"):
        return "cli"
    if (leaf in ("pyproject.toml", "setup.py", "setup.cfg", "package.json", "package-lock.json",
                 "poetry.lock", "uv.lock", "pipfile", "pipfile.lock", "yarn.lock", "pnpm-lock.yaml")
            or re.fullmatch(r"requirements([-_.][a-z0-9_-]+)?\.txt", leaf)):
        return "deps"
    return "py" if leaf.endswith(".py") else "docs" if leaf.endswith(".md") else "other"


def _guidance(scope, before, after, language):
    column, title, verbs, zero, states = _WORDS[language]
    groups = [{}, {}, {}]
    for key in before.keys() | after.keys():
        if before.get(key) == after.get(key):
            continue
        action = 0 if key not in before else 2 if key not in after else 1
        kind = _category(key)
        bucket = groups[action]
        bucket[kind] = bucket.get(kind, 0) + 1
    prefix = scope + " | "
    if not any(groups):
        return [prefix + zero] if scope == "OUTGOING" else []
    labels = {"tests": "परीक्षण", "deps": "निर्भरताएँ", "other": "अन्य"} if column == 3 else {}
    details = []
    for verb, bucket in zip(verbs, groups):
        if bucket:
            items = [f"{labels.get(k, row[0])} ({bucket[k]})"
                     for k, row in _CATEGORIES.items() if k in bucket]
            details.append(verb + " " + ", ".join(items))
    summary = " / ".join(details)
    lines = []
    if scope == "INDEX":
        subject = summary
        if len(subject) > 72:
            subject = " / ".join(f"{v} {sum(g.values())}" for v, g in zip(verbs, groups) if g)
        lines.append(prefix + title + " | " + subject)
    if scope == "OUTGOING" or len(summary) > 72:
        lines.append(prefix + summary)
    for i, bucket in enumerate(groups):
        if "readme" in bucket:
            lines.append(prefix + states[i])
    for kind, row in _CATEGORIES.items():
        if row[column] and any(kind in bucket for bucket in groups):
            lines.append(prefix + "README | " + row[column])
    return lines


def _scan(root, branch, *, expected=None, preview=False, language="English", sid="", scanner=None, approved=None):
    """scanner and approved are trusted test seams, never parsed from the repository."""
    try:
        label = LABELS[language][0]
        deadline = time.monotonic() + 30
        url = approved or os.environ["CODEGUARD_PUSH_ORIGIN"]
        reader = Reader(root, deadline)
        binding, chain, staged = reader.snapshot(branch, url)
        if expected is not None:
            require(scanner is None and approved is None and binding == expected)
        blockers, lines = set(), []
        if scanner is None:
            try:
                scanner = Gitleaks(reader.git.parent)
                probe(scanner, deadline)
            except Exception:
                scanner = None
                blockers.add("SCANNER_UNAVAILABLE")
        identity = scanner.identity if scanner is not None else ()
        if expected is not None:
            require(os.name == "nt" and type(scanner) is Gitleaks and len(identity) == 2
                    and all(re.fullmatch("[0-9a-f]{64}", pin) for pin in identity))
        checked = {}
        def inspect(scope, data):
            require(len(data) <= 262144 and b"\0" not in data and time.monotonic() < deadline)
            data.decode("utf-8")
            require(not data.startswith(b"version https://git-lfs.github.com/spec/"))
            if scanner is None or not data:
                return
            if data not in checked:
                require(len(checked) < 128)
                found = scanner(data, deadline)
                require(type(found) is bool)
                checked[data] = found
            if checked[data]:
                blockers.add(scope + "_GITLEAKS")

        def scope(name, previous, snapshots):
            touched = set()
            for current, commit in snapshots:
                inspect(name, commit)
                changes = {k for k in previous.keys() | current.keys() if previous.get(k) != current.get(k)}
                touched.update(changes)
                for key in sorted(current.keys() | changes):
                    path, _, oid = current.get(key) or previous[key]
                    if sensitive(path):
                        blockers.add(name + "_SENSITIVE_PATH")
                    inspect(name, path.encode())
                    inspect(name, reader.obj(oid, b"blob"))
                previous = current
            lines.append(f"{name} changed={len(touched)}")

        lines.append(f"OUTGOING commits={len(chain)-1}")
        scope("OUTGOING", chain[0][0], chain[1:])
        scope("INDEX", chain[-1][0], [(staged, b"")])
        if len(chain) == 1:
            lines.append("OUTGOING | No local commits beyond tracking base.")
        if not checked:
            blockers.add("NO_SCANNED_INPUT")
        if preview:
            lines.insert(0, label)
            if not blockers:
                if len(chain) > 1:
                    lines.extend(_guidance("OUTGOING", chain[0][0], chain[-1][0], language))
                lines.extend(_guidance("INDEX", chain[-1][0], staged, language))
            blockers.update((proof(root, sid), "GIT_HISTORY_PROOF_INSUFFICIENT"))
        if scanner is not None:
            require(scanner.check() == identity)
        require(Reader(root, deadline).snapshot(branch, url)[0] == binding)
        require(approved or os.environ["CODEGUARD_PUSH_ORIGIN"] == url)
        require(time.monotonic() < deadline)
        digest = hashlib.sha256(repr((binding, POLICY, identity, sorted(blockers), lines)).encode()).hexdigest()
        if expected is not None:
            require(not blockers)
            return digest
        lines.append(f"binding={digest} inputs={len(checked)}")
        if blockers:
            lines.append("BLOCKED " + " ".join(sorted(blockers)))
        else:
            lines.append("LOCAL SCAN ONLY | No findings in supported scope. No release authority.")
        if any(b.endswith(("_GITLEAKS", "_SENSITIVE_PATH")) for b in blockers):
            lines.append("Review staged files and history privately. Rotate exposed credentials.")
        return not blockers, "\n".join(lines)
    except KeyboardInterrupt:
        if expected is not None:
            raise
        return False, "BLOCKED CANCELLED"
    except Exception:
        if expected is not None:
            raise
        return False, "BLOCKED INCOMPLETE | Check destination, history, index, scanner and limits."


def report(root, branch, *, preview=False, language="English", sid="", scanner=None, approved=None):
    return _scan(root, branch, preview=preview, language=language, sid=sid,
                 scanner=scanner, approved=approved)
