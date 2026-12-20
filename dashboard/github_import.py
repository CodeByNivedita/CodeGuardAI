"""Bounded public GitHub snapshot; never execute imported files."""
import io, re, stat, tempfile, zipfile, shutil
from pathlib import Path
from urllib.request import Request, build_opener
from dashboard.github_preview import NoRedirect, preview

LIMIT = 20_000_000

def extract(raw, root):
    seen = set()
    total = 0
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        entries = z.infolist()
        if len(entries) > 3000: raise ValueError('Too many entries')
        prefix = None
        for entry in entries:
            parts = entry.filename.rstrip('/').split('/')
            if prefix is None: prefix = parts[0]
            if parts[0] != prefix: raise ValueError('Invalid archive root')
            parts = parts[1:]
            if not parts: continue
            for part in parts:
                if (not re.fullmatch(r'[A-Za-z0-9_. @+()-]{1,120}', part) or part in ('.','..') or part.endswith(('.', ' ')) or part.lower() == '.git' or part.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}):
                    raise ValueError('Unsupported path')
            mode = stat.S_IFMT(entry.external_attr >> 16)
            if mode not in (0, stat.S_IFREG, stat.S_IFDIR): raise ValueError('Special file')
            key = '/'.join(parts).casefold()
            if key in seen: raise ValueError('Duplicate path')
            seen.add(key)
            target = root.joinpath(*parts)
            if entry.is_dir(): target.mkdir(parents=True, exist_ok=True); continue
            total += entry.file_size
            if total > LIMIT: raise ValueError('Snapshot too large')
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(entry) as src, target.open('xb') as dst:
                data = src.read(entry.file_size + 1)
                if len(data) != entry.file_size: raise ValueError('Invalid size')
                dst.write(data)
    return len(seen), total

def import_snapshot(url, branch, commit):
    data = preview(url, branch)
    if data['commit'] != commit: raise ValueError('Branch changed; reconnect')
    repo = data['repository']
    if not re.fullmatch(r'[A-Za-z0-9-]+/[A-Za-z0-9_.-]+', repo): raise ValueError('Invalid repository')
    req = Request(f'https://codeload.github.com/{repo}/zip/{commit}', headers={'User-Agent':'CodeGuardAI'})
    with build_opener(NoRedirect()).open(req, timeout=20) as response:
        raw = response.read(LIMIT+1)
    if len(raw)>LIMIT: raise ValueError('Download too large')
    root = Path(tempfile.mkdtemp(prefix='codeguard-import-'))
    try:
        count, size = extract(raw, root)
        return {'repository':repo,'commit':commit,'path':str(root),'entries':count,'bytes':size}
    except BaseException:
        shutil.rmtree(root, ignore_errors=True)
        raise
