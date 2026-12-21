"""Source-only scope. Inherit the pinned walk, never the manifest policy."""
import re

from codeguard.security.inventory import Reader, read_manifest, safe_name

# Source-only scope. A 2 MB / 200-file budget could not hold a mid-sized
# library such as pendulum, so a connect silently truncated or found nothing.
# These bound memory and scan time; raise them together, never one alone.
FILES, EACH, TOTAL = 900, 256 * 1024, 12 * 1024 * 1024
EXCLUDED = re.compile(r"(?i)(?:^|[._ -])(?:config|settings|private|local|generated|pb2|env|authdata|keys?)(?:[._ -]|$)")


class SourceReader(Reader):
    def process(self, path, parent, meta, loc, visit):
        if path.suffix != ".py":
            return
        if not safe_name(path.name) or EXCLUDED.search(path.name):
            self.omitted.add(f"{loc} · excluded source")
            return
        size = meta.st_size
        if self.attempts >= FILES or size > EACH or self.used + size > TOTAL:
            self.omitted.add(f"{loc} · source limit")
            return
        self.attempts += 1
        self.used += size
        # Same descriptor/handle checks as manifest reads. No manifest parsing.
        data = read_manifest(path, parent, meta, size)
        self.read += 1
        visit(loc, path.name, data)

    def walk(self, root, folder, parent, depth, visit):
        if depth and EXCLUDED.search(folder.name):
            self.omitted.add(f"{folder.parent.relative_to(root).as_posix()} · excluded tree")
            return
        super().walk(root, folder, parent, depth, visit)
