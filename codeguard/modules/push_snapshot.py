"""Restricted local SHA-1 Git reader. No Git invocation or worktree traversal."""
import hashlib
import os
import re
import stat
import time
import zlib
from pathlib import Path

from codeguard.core.context import canonicalize_root


def require(condition):
    if not condition:
        raise ValueError("unsupported snapshot")


def read(path, limit):
    for parent in reversed(path.parents):
        info = parent.lstat()
        require(stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 1024)
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= limit
            and not getattr(info, "st_file_attributes", 0) & 1024)
    with path.open("rb") as stream:
        require(os.path.samestat(info, os.fstat(stream.fileno())))
        data = stream.read(limit + 1)
    require(len(data) == info.st_size and os.path.samestat(info, path.lstat()) and info.st_mtime_ns == path.lstat().st_mtime_ns)
    return data


def absent(root, relative):
    path = root
    parts = relative.split("/")
    for i, part in enumerate(parts):
        path /= part
        try:
            info = path.lstat()
        except FileNotFoundError:
            return
        require(i < len(parts)-1 and stat.S_ISDIR(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 1024)


def validate_path(name):
    require(len(name) <= 240 and len(name.split("/")) <= 12)
    for part in name.split("/"):
        require(re.fullmatch(r"[A-Za-z0-9_.-]+", part) and not part.endswith(".")
                and part.lower() != ".git" and not getattr(os.path, "isreserved", lambda _: False)(part))



def index(raw):
    require(raw[:8] == b"DIRC\0\0\0\2" and hashlib.sha1(raw[:-20]).digest() == raw[-20:])
    count = int.from_bytes(raw[8:12], "big")
    require(count <= 256)
    entries, pos, last = {}, 12, ""
    for _ in range(count):
        end = raw.index(b"\0", pos + 62)
        name = raw[pos+62:end].decode("ascii")
        validate_path(name)
        require(name > last)
        last = name
        mode = int.from_bytes(raw[pos+24:pos+28], "big")
        require(mode in (0o100644, 0o100755) and name.lower() not in entries
                and int.from_bytes(raw[pos+60:pos+62], "big") == len(name))
        entries[name.lower()] = (name, mode, raw[pos+40:pos+60].hex())
        pos += ((end - pos + 8) // 8) * 8
        require(not any(raw[end:pos]))
    if raw[pos:pos+4] == b"TREE":
        pos += 8 + int.from_bytes(raw[pos+4:pos+8], "big")
    require(pos == len(raw)-20)
    for name in entries:
        parts = name.split("/")
        require(all("/".join(parts[:i]) not in entries for i in range(1, len(parts))))
    return entries


def config(data, url, branch):
    require(re.fullmatch(r"https://github\.com/[\w-]+/[\w.-]+\.git", url, re.ASCII))
    section, settings = "", {}
    for line in data.decode("ascii").splitlines():
        line = line.strip()
        if line == f'[branch "{branch}"]':
            section = "tracking"
            continue
        if line in ('[core]', '[remote "origin"]'):
            section = line
            continue
        key, sep, value = line.partition("=")
        key = key.strip().lower()
        require(sep and key not in settings)
        if section == "tracking":
            require((key, value.strip()) in (("remote", "origin"), ("merge", "refs/heads/" + branch)))
        elif section == '[core]':
            require(key in ("repositoryformatversion", "filemode", "bare", "logallrefupdates",
                            "symlinks", "ignorecase") and value.strip() in ("true", "false", "0"))
        else:
            require(section == '[remote "origin"]' and key in ("url", "fetch"))
        settings[key] = value.strip()
    require(settings.get("url") == url and settings.get("repositoryformatversion") == "0"
            and settings.get("bare") == "false"
            and settings.get("fetch") == "+refs/heads/*:refs/remotes/origin/*")


class Reader:
    def __init__(self, root, deadline):
        self.git = canonicalize_root(root) / ".git"
        self.deadline = deadline
        self.cache = {}
        self.remaining = 4 * 1024 * 1024

    def obj(self, oid, kind):
        require(time.monotonic() < self.deadline and re.fullmatch("[0-9a-f]{40}", oid))
        if (oid, kind) not in self.cache:
            require(len(self.cache) < 512)
            data = read(self.git / "objects" / oid[:2] / oid[2:], 270000)
            decoder = zlib.decompressobj()
            wire = decoder.decompress(data, 262170)
            require(decoder.eof and not decoder.unused_data and hashlib.sha1(wire).hexdigest() == oid)
            head, body = wire.split(b"\0", 1)
            self.remaining -= len(wire)
            require(head == kind + b" " + str(len(body)).encode() and self.remaining >= 0)
            self.cache[oid, kind] = body
        return self.cache[oid, kind]

    def tree(self, oid, entries, prefix=""):
        self.visits += 1
        require(self.visits <= 300)
        data = self.obj(oid, b"tree")
        pos, seen, last = 0, set(), ""
        require(data or not prefix)
        while pos < len(data):
            end = data.index(b"\0", pos)
            mode, part = data[pos:end].decode("ascii").split(" ")
            name = prefix + part
            validate_path(name)
            require("/" not in part and part.lower() not in seen and end+21 <= len(data))
            order = part + ("/" if mode == "40000" else "")
            require(order > last)
            last = order
            seen.add(part.lower())
            child = data[end+1:end+21].hex()
            pos = end+21
            if mode == "40000":
                self.tree(child, entries, name + "/")
            else:
                require(mode in ("100644", "100755") and len(entries) < 256)
                entries[name.lower()] = (name, int(mode, 8), child)

    def snapshot(self, branch, url):
        validate_path(branch)
        require(not any(p.startswith(".") or p.upper() in {"CON", "NUL", "PRN", "AUX"} for p in branch.split("/")) and not branch.startswith("-") and ".." not in branch and ".lock" not in branch)
        git = self.git
        cfg = read(git / "config", 16384)
        config(cfg, url, branch)
        for path in ("shallow", "commondir", "info/grafts", "objects/info/alternates",
                     "refs/replace", "packed-refs", "index.lock", "config.worktree", "HEAD.lock", "config.lock",
                     "objects/info/http-alternates", "refs/heads/" + branch + ".lock",
                     "refs/remotes/origin/" + branch + ".lock"):
            absent(git, path)
        head = "refs/heads/" + branch
        require(read(git / "HEAD", 300) == ("ref: " + head + "\n").encode())

        def ref(path):
            value = read(git / path, 41)
            require(re.fullmatch(b"[0-9a-f]{40}\n", value))
            return value[:-1].decode()

        base, tip = ref("refs/remotes/origin/" + branch), ref(head)
        raw = read(git / "index", 131072)
        staged = index(raw)
        chain, oid = [], tip
        while True:
            commit = self.obj(oid, b"commit")
            headers, message = commit.split(b"\n\n", 1)
            lines = headers.splitlines()
            require(re.fullmatch(b"tree [0-9a-f]{40}", lines[0]))
            entries = {}
            self.visits = 0
            self.tree(lines[0][5:].decode(), entries)
            chain.append((entries, commit))
            if oid == base:
                break
            require(len(chain) <= 32 and len(lines) == 4
                    and re.fullmatch(b"parent [0-9a-f]{40}", lines[1])
                    and lines[2].startswith(b"author ") and lines[3].startswith(b"committer "))
            oid = lines[1][7:].decode()
        binding = (str(git), git.lstat().st_dev, git.lstat().st_ino, branch, cfg, base, tip, hashlib.sha256(raw).digest())
        return binding, chain[::-1], staged
