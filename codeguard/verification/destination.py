"""Read-only observation of one trusted disposable bare repository."""
import os
import re
import stat
import time
from dataclasses import dataclass
from pathlib import Path

from codeguard.modules.push_snapshot import Reader, read, require, absent
from codeguard.verification import candidate as c
from codeguard.verification.evidence import fingerprint

# Fixed fixture policy, never resolve a network address.
ORIGIN = "https://github.com/example/disposable.git"
CONFIG = b"[core]\nrepositoryformatversion = 0\nbare = true\n"


def exact(folder, names):
    info = folder.lstat()
    require(stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 1024)
    remaining = set(names)
    with os.scandir(folder) as entries:
        for entry in entries:
            require(entry.name in remaining)
            remaining.remove(entry.name)
    require(not remaining)


@dataclass(frozen=True)
class Fixture:
    bare: Path
    identity: str

    @classmethod
    def provision(cls, bare):
        """Called only by the trusted setup harness before candidate review."""
        require(bare.is_absolute() and bare.resolve(strict=True) == bare and bare.name == "target.git")
        info = bare.lstat()
        require(len(read(bare / "fixture-id", 32)) == 32)
        require(info.st_ino and read(bare / "config", 256) == CONFIG)
        return cls(bare, fingerprint(["fixture.v1", str(bare), info.st_dev, info.st_ino,
                                      ORIGIN, "demo", read(bare / "fixture-id", 32).hex()]))

    def observe(self, root):
        bare = self.bare
        require(bare == root.parent / "target.git" and root.name == "project")
        require(Fixture.provision(bare) == self)
        exact(bare, {"config", "HEAD", "objects", "refs", "fixture-id"})
        exact(bare / "refs", {"heads"})
        exact(bare / "refs/heads", {"demo"})
        require(read(bare / "HEAD", 64) == b"ref: refs/heads/demo\n")
        absent(bare, "objects/info/alternates")
        absent(bare, "objects/info/http-alternates")
        absent(bare, "objects/pack")
        ref = read(bare / "refs/heads/demo", 41)
        require(re.fullmatch(rb"[0-9a-f]{40}\n", ref))
        oid = ref[:-1].decode()
        reader = Reader(root, time.monotonic() + 5)
        reader.git = bare
        commit = reader.obj(oid, b"commit")
        require(read(bare / "refs/heads/demo", 41) == ref and Fixture.provision(bare) == self)
        return oid, commit


def breakdown(before, after):
    groups = {key: [0, 0, 0] for key in c.pushguard._CATEGORIES}
    for name in before.keys() | after.keys():
        if before.get(name) != after.get(name):
            action = 0 if name not in before else 1 if name not in after else 2
            groups[c.pushguard._category(name)][action] += 1
    return {k: v for k, v in groups.items() if any(v)}


def preflight(agent, target, sid, scope, branch="demo"):
    root, store = agent.root, agent.store
    require(type(target) is Fixture and root == store.project and branch == "demo"
            and os.environ["CODEGUARD_PUSH_ORIGIN"] == ORIGIN)
    observed = target.observe(root)
    path = c.receipt(store, sid)
    saved = c.sp.load(path)
    plan = c.snapshot(root, branch, scope)
    binding, manifest = plan[:2]
    require(binding[-3] == observed[0])
    digest = c.scan(root, branch, plan)
    require(saved == c.record(store, sid, manifest, digest, saved["result"]))
    current, chain, index = Reader(root, time.monotonic() + 30).snapshot(branch, ORIGIN)
    require(current == binding and chain[0][1] == observed[1])
    before, after = chain[0][0], chain[-1][0]
    require(index == after)
    groups = breakdown(before, after)
    counts = [len(after.keys() - before.keys()), len(before.keys() - after.keys()),
              sum(before[k] != after[k] for k in before.keys() & after.keys())]
    policy = [c.sp.digest(Path(__file__).with_name(name).read_bytes())
              for name in ("destination.py", "rehearsal.py")]
    require(c.snapshot(root, branch, scope) == plan and c.sp.load(path) == saved
            and c.audit(store, sid) == saved["approval"] and target.observe(root) == observed)
    return dict(target=target.identity, branch=branch, base=observed[0], tip=manifest["tip"],
                tree=manifest["tree"], checks=manifest["count"], commits=len(chain)-1,
                changes=counts, groups=groups,
                binding=fingerprint([policy, saved, target.identity, branch, counts, groups]))
