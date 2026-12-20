"""Offline Git-format fixture, no commands, no providers, no live scanner."""
import hashlib
import tempfile
import zlib
from pathlib import Path

from codeguard.modules.pushguard import report

URL = "https://github.com/example/disposable.git"
MARK = b"SYNTHETIC_FINDING"


class Offline:
    identity = ("SIMULATED",)

    def check(self):
        return self.identity

    def __call__(self, data, deadline):
        return MARK in data


def fixture(root, middle=b"v1", staged=b"v2", name="demo.py", *, base=b"base"):
    git = root / ".git"
    def write(path, data):
        target = git / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def obj(kind, body):
        wire = kind + b" " + str(len(body)).encode() + b"\0" + body
        oid = hashlib.sha1(wire).hexdigest()
        write("objects/" + oid[:2] + "/" + oid[2:], zlib.compress(wire))
        return oid

    write("config", ('[core]\nrepositoryformatversion = 0\nbare = false\n[remote "origin"]\n'
                     f'url = {URL}\nfetch = +refs/heads/*:refs/remotes/origin/*\n').encode())
    write("HEAD", b"ref: refs/heads/demo\n")
    parent = ""
    for i, data in enumerate((base, middle, b"v2")):
        blob = obj(b"blob", data)
        tree = obj(b"tree", b"100644 demo.py\0" + bytes.fromhex(blob))
        person = "Demo <demo@example.invalid> 1700000000 +0000"
        commit = obj(b"commit", (f"tree {tree}\n{parent}author {person}\ncommitter {person}\n\nedit\n").encode())
        if not i:
            write("refs/remotes/origin/demo", (commit+"\n").encode())
        parent = f"parent {commit}\n"
    write("refs/heads/demo", (commit+"\n").encode())
    entry = (bytes(24) + (0o100644).to_bytes(4, "big") + bytes(12)
             + bytes.fromhex(obj(b"blob", staged)) + len(name).to_bytes(2, "big") + name.encode() + b"\0")
    raw = b"DIRC\0\0\0\2\0\0\0\1" + entry + bytes(-len(entry) % 8)
    write("index", raw + hashlib.sha1(raw).digest())
    (root / "demo.py").write_bytes(b"unrelated working tree")


def run(root, **kwargs):
    kwargs.setdefault("scanner", Offline())
    kwargs.setdefault("approved", URL)
    return report(root, "demo", **kwargs)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        for opts, expected in (({}, "LOCAL SCAN ONLY"), ({"middle": MARK}, "OUTGOING_GITLEAKS"),
                               ({"staged": MARK}, "INDEX_GITLEAKS")):
            fixture(root, **opts)
            ok, text = run(root)
            if expected not in text or ok != (not opts):
                raise RuntimeError("Offline demo failed")
            print("SIMULATED scanner |", expected)
        ok, text = run(root, preview=True, language="Hinglish")
        if ok or "GIT_HISTORY_PROOF_INSUFFICIENT" not in text:
            raise RuntimeError("Preview failed")
        print("SIMULATED scanner |", text)
