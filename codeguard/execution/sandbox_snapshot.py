"""Fixed, compile-only worker for an immutable in-memory Python snapshot."""
from base64 import b64encode
from dataclasses import dataclass
from hashlib import sha256
import json

from codeguard.execution.sandbox import compile_in_container, docker_call
from codeguard.security.source_reader import SourceReader

WORKER = """import base64, json, sys
for index, encoded in enumerate(json.load(sys.stdin)):
    try:
        compile(base64.b64decode(encoded, validate=True), '<snapshot>', 'exec')
    except (SyntaxError, ValueError):
        print('INVALID', index)
        break
else:
    print('VALID')
"""


@dataclass(frozen=True)
class Snapshot:
    digest: str
    paths: tuple[str, ...]
    contents: bytes
    omitted: tuple[str, ...]


def capture(root, expected):
    files = {}

    def collect(directory, name, data):
        path = name if directory == "." else f"{directory}/{name}"
        files[path] = b64encode(data).decode("ascii")

    reader = SourceReader()
    reader.scan(root, expected, collect)
    paths = tuple(sorted(files))
    omitted = tuple(sorted(reader.omitted))
    manifest = json.dumps([sorted(files.items()), omitted], separators=(",", ":")).encode()
    payload = json.dumps([files[path] for path in paths], separators=(",", ":")).encode()
    return Snapshot(sha256(manifest).hexdigest(), paths, payload, omitted)


def check_snapshot(snapshot, image):
    def decode(stdout):
        if stdout == b"VALID\n":
            return "VALID"
        prefix = b"INVALID "
        index = stdout[len(prefix):].strip()
        if stdout.startswith(prefix) and index.isdigit() and len(index) <= 3:
            position = int(index)
            if position < len(snapshot.paths):
                return f"INVALID {snapshot.paths[position]}"
        return "UNAVAILABLE"

    return docker_call(lambda call: compile_in_container(
        call, snapshot.contents, image, WORKER, decode,
    ))
