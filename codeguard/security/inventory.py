"""Bounded local inventory. Pin directory ancestry throughout each read."""
import os
import re
import stat
from contextlib import ExitStack, contextmanager

from codeguard.core.context import canonicalize_root, _is_unsafe_path

DEPTH, ENTRIES, MANIFESTS = 4, 2000, 64
PER_FILE, TOTAL = 256 * 1024, 2 * 1024 * 1024
PARSE = {"package.json", "pyproject.toml", "requirements.txt"}
MARKERS = PARSE | {"Dockerfile", "tsconfig.json", "package-lock.json", "yarn.lock",
                   "pnpm-lock.yaml", "poetry.lock", "uv.lock", "Pipfile.lock"}
IGNORE = {"node_modules", "venv", "env", "dist", "build", "coverage", "__pycache__",
          "vendor", "target", "out", "credentials", "secrets", "runtime", "logs"}
SUFFIX = {".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript",
          ".mjs": "JavaScript", ".cjs": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript"}
PRIVATE = re.compile(r"(?i)token|password|secret|credential|api[_-]?key|sk-|gh[pousr]_|github_pat_|AKIA|[a-z0-9]{32}")


def safe_name(name):
    return (re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_. -]{0,63}", name)
            and not name.endswith((" ", ".")) and not PRIVATE.search(name)
            and not re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name))


def label(root):
    return root.name if safe_name(root.name) else "Local project"


def identity(path):
    info = path.lstat()
    if _is_unsafe_path(info) or not stat.S_ISDIR(info.st_mode) or not info.st_ino:
        raise PermissionError
    return info.st_dev, info.st_ino


@contextmanager
def _windows_handle(path, directory):
    import ctypes as c
    from ctypes import wintypes as w
    api = c.WinDLL("kernel32", use_last_error=True)
    create = api.CreateFileW
    create.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
    create.restype = w.HANDLE
    api.CloseHandle.argtypes = [w.HANDLE]
    # OPEN_REPARSE_POINT, BACKUP_SEMANTICS. No delete sharing on ancestors.
    handle = create(str(path), 128 if directory else 0x80000000,
                    3 if directory else 1, None, 3, 0x02200000, None)
    if handle == w.HANDLE(-1).value:
        raise OSError
    try:
        info = (w.DWORD * 13)()  # BY_HANDLE_FILE_INFORMATION
        if not api.GetFileInformationByHandle(w.HANDLE(handle), c.byref(info)):
            raise OSError
        if info[0] & 0x400 or bool(info[0] & 16) != directory:
            raise PermissionError
        current = path.lstat()
        index = (info[11] << 32) | info[12]
        if not index or current.st_ino != index or (not directory and info[10] != 1):
            raise PermissionError
        yield handle
    finally:
        api.CloseHandle(handle)


@contextmanager
def directory(path, parent=None):
    if os.name == "nt":
        with _windows_handle(path, True):
            yield path
    else:
        fd = os.open(path if parent is None else path.name,
                     os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY, dir_fd=parent)
        try:
            if not os.path.samestat(os.fstat(fd), path.lstat()):
                raise PermissionError
            yield fd
        finally:
            os.close(fd)


def read_manifest(path, parent, before, size):
    def verify():
        now = path.lstat()
        if (_is_unsafe_path(now) or now.st_nlink != 1 or not os.path.samestat(now, before)
                or now.st_size != size or now.st_mtime_ns != before.st_mtime_ns):
            raise PermissionError

    if os.name == "nt":
        import ctypes as c
        from ctypes import wintypes as w
        with _windows_handle(path, False) as handle:
            verify()
            buffer = c.create_string_buffer(size)
            count = w.DWORD()
            if not c.windll.kernel32.ReadFile(w.HANDLE(handle), buffer, size, c.byref(count), None):
                raise OSError
            data = buffer.raw[:count.value]
            verify()
    else:
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        try:
            opened = os.fstat(fd)
            if not os.path.samestat(opened, before) or opened.st_nlink != 1 or not opened.st_ino:
                raise PermissionError
            verify()
            data = os.read(fd, size)
            verify()
        finally:
            os.close(fd)
    if len(data) != size:
        raise OSError
    return data


class Reader:
    def __init__(self):
        self.entries = self.attempts = self.used = self.read = 0
        self.omitted = set()
        self.files_seen = False

    def scan(self, root, expected, visit):
        root = canonicalize_root(root)
        if not root.name or identity(root) != expected:
            raise PermissionError
        with ExitStack() as stack:
            parent = None
            for part in reversed((root, *root.parents)):
                parent = stack.enter_context(directory(part, parent))
            if identity(root) != expected:
                raise PermissionError
            self.walk(root, root, parent, 0, visit)
            if identity(root) != expected:
                raise PermissionError

    def walk(self, root, folder, parent, depth, visit):
        loc = folder.relative_to(root).as_posix()
        names = []
        with os.scandir(parent) as stream:
            for entry in stream:
                if self.entries >= ENTRIES:
                    self.omitted.add(f"{loc} · entry limit")
                    return
                self.entries += 1
                if not entry.name.startswith(".") and entry.name.lower() not in IGNORE:
                    names.append(entry.name)
        if len(set(map(str.casefold, names))) != len(names):
            self.omitted.add(f"{loc} · ambiguous names")
            return
        for name in sorted(names):
            path = folder / name
            try:
                meta = path.lstat()
                if _is_unsafe_path(meta) or meta.st_dev != root.stat().st_dev:
                    raise PermissionError
                if stat.S_ISDIR(meta.st_mode):
                    if depth >= DEPTH or not safe_name(name):
                        self.omitted.add(f"{loc} · depth limit or excluded directory")
                        continue
                    with directory(path, parent) as child:
                        self.walk(root, path, child, depth + 1, visit)
                    continue
                if not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1:
                    raise PermissionError
                self.files_seen = True
                self.process(path, parent, meta, loc, visit)
            except (OSError, ValueError, OverflowError):
                self.omitted.add(f"{loc} · unsafe, changed or inaccessible entry")

    def process(self, path, parent, meta, loc, visit):
        name = path.name
        if name not in MARKERS:
            if path.suffix.lower() in SUFFIX:
                visit(loc, path.suffix.lower(), None)
            return
        visit(loc, name, None)
        if name not in PARSE:
            return
        size = meta.st_size
        if self.attempts >= MANIFESTS or size > PER_FILE or self.used + size > TOTAL:
            self.omitted.add(f"{(name if loc == '.' else loc + '/' + name)} · input limit")
            return
        self.used += size
        self.attempts += 1
        data = read_manifest(path, parent, meta, size)
        self.read += 1
        visit(loc, name, data)
