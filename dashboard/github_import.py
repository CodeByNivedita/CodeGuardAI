"""Bounded public GitHub snapshot; never execute imported files."""
import io, re, stat, tempfile, zipfile, shutil
from pathlib import Path
from urllib.request import Request, build_opener
from dashboard.github_preview import NoRedirect, preview

LIMIT = 20_000_000

def extract(raw, root, expected=None, *, replacement=None):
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
                if replacement and '/'.join(parts) == replacement[0]:
                    if data != replacement[1]: raise ValueError('Candidate baseline changed')
                    data = replacement[2]
                dst.write(data)
                if expected is not None and target.suffix.lower() == '.py':
                    expected['/'.join(parts)] = data
    return len(seen), total

def import_snapshot(url, branch, commit, register=None):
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
        expected = {}
        count, size = extract(raw, root, expected)
        result = {'repository':repo,'commit':commit,'path':str(root),'entries':count,'bytes':size}
        return register(result, raw, expected) if register else result
    except BaseException:
        shutil.rmtree(root, ignore_errors=True)
        raise


def failure(exc):
    """Never return provider bodies, file paths or exception messages."""
    from urllib.error import HTTPError, URLError
    from dashboard.github_preview import GitHubRateLimit
    if isinstance(exc, GitHubRateLimit):
        return "GitHub API rate limit reached. Wait for reset or restart with an optional GitHub read-only token."
    if isinstance(exc, HTTPError):
        return f'GitHub HTTP {exc.code}. Check access, branch and API quota.'
    if isinstance(exc, TimeoutError):
        return 'GitHub request timed out.'
    if isinstance(exc, URLError):
        return 'GitHub network or TLS connection failed.'
    if isinstance(exc, zipfile.BadZipFile):
        return 'Invalid or incomplete ZIP response.'
    if isinstance(exc, OSError):
        return 'Local file or network error. OS code ' + str(getattr(exc,'winerror',None) or exc.errno)
    known = {'Invalid GitHub URL':'Invalid public GitHub URL.', 'Public repositories only':'Only public repositories are supported.', 'Invalid GitHub token format':'GitHub token format invalid. Restart and enter a valid token.', 'Too many entries':'Archive exceeds 3,000 entries.',
             'No verified downloads':'No files verified. Check raw.githubusercontent.com access or select a smaller folder.',
             'Download too large':'ZIP exceeds 20 MB. Choose Analyze Python sources below.',
             'Snapshot too large':'Expanded archive exceeds 20 MB.',
             'Unsupported path':'Archive contains an unsupported Windows filename.',
             'Duplicate path':'Duplicate or case-conflicting path.',
             'Special file':'Archive contains a link or special file.',
             'Branch changed; reconnect':'Branch changed. Reconnect and review the new commit.',
             'Response too large':'GitHub API response exceeded the limit.',
             'Unknown branch':'Branch not found. Reconnect.',
             'Invalid archive root':'Invalid ZIP directory structure.',
             'No selectable sources':'No eligible Python files in this folder.',
             'Bad blob':'GitHub file response failed validation.',
             'Invalid size':'ZIP size mismatch.'}
    return known.get(str(exc), 'Import interrupted (' + type(exc).__name__ + ').')


def sample(url, branch, commit, folder):
    """Separate static-only operation. Never extract, register or pass a sample to the agent."""
    from dashboard.github_preview import api
    from dashboard.import_agent import scan
    from codeguard.security.inventory import safe_name
    import base64
    from time import monotonic
    data = preview(url, branch)
    if data['commit'] != commit:
        raise ValueError('Branch changed; reconnect')
    repo = data['repository']
    if not re.fullmatch(r'[A-Za-z0-9-]+/[A-Za-z0-9_.-]+',repo) or repo.split('/')[1] in ('.','..'):
        raise ValueError
    files = {}
    deadline = monotonic()+35
    choices = []
    for item in data['entries']:
        path = item['path']
        if (item['type'] == 'blob' and path.endswith('.py') and
                (not folder or path.startswith(folder + '/')) and
                item.get('mode') in ('100644','100755') and
                0 < item.get('size',0) <= 32768 and
                re.fullmatch('[0-9a-f]{40}',item.get('sha','')) and
                all(safe_name(part) for part in path.split('/'))):
            choices.append(item)
    if not choices:
        raise ValueError('No selectable sources')
    for item in choices[:8]:
        if monotonic() > deadline:
            break
        obj = api('repos/'+repo+'/git/blobs/'+item['sha'])
        if obj.get('sha') != item['sha'] or obj.get('encoding') != 'base64':
            raise ValueError('Bad blob')
        raw = base64.b64decode(''.join(obj['content'].split()), validate=True)
        if len(raw) != item['size']:
            raise ValueError('Bad blob')
        files[item['path']] = raw
    report = scan(files)
    return dict(paths=list(files), eligible=len(choices), functions=report['functions'],
                classes=report['classes'], imports=report['imports'], findings=report['findings'])
