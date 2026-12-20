"""Bounded read-only Python projection of a public commit, never an execution target."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha1
from pathlib import Path
import re
import shutil
import tempfile
from time import monotonic
from urllib.parse import quote
from urllib.request import Request, build_opener

from codeguard.security.inventory import IGNORE, DEPTH, safe_name
from codeguard.security.source_reader import EXCLUDED, FILES, EACH, TOTAL
from dashboard.github_preview import NoRedirect, preview


def eligible(item):
    parts = item['path'].split('/')
    return (item.get('mode') in ('100644', '100755') and
            type(item.get('size')) is int and 0 <= item['size'] <= EACH and
            re.fullmatch('[0-9a-f]{40}', item.get('sha', '')) and
            len(parts) <= DEPTH and len(item['path']) <= 155 and
            all(safe_name(p) and not EXCLUDED.search(p) and p.lower() not in IGNORE for p in parts))


def fetch(repo, commit, item, deadline):
    if monotonic() >= deadline:
        return None
    path = quote(item['path'], safe='/')
    url = f'https://raw.githubusercontent.com/{repo}/{commit}/{path}'
    try:
        with build_opener(NoRedirect()).open(Request(url, headers={'User-Agent':'CodeGuardAI'}), timeout=10) as response:
            data = response.read(item['size'] + 1)
        if len(data) != item['size']:
            return None
        # Compare with Git's existing object ID. Never enroll a runtime trust pin.
        digest = sha1(b'blob %d\0' % len(data) + data, usedforsecurity=False).hexdigest()
        return data if digest == item['sha'] else None
    except (OSError, ValueError):
        return None


def import_python(url, branch, commit, folder, register, *, multi=False):
    meta = preview(url, branch)
    if meta['commit'] != commit:
        raise ValueError('Branch changed; reconnect')
    repo = meta['repository']
    if not re.fullmatch(r'[A-Za-z0-9-]+/[A-Za-z0-9_.-]+',repo) or repo.split('/')[1] in ('.','..'):
        raise ValueError('Invalid repository')
    from dashboard.multi_scan import language, MARKERS
    def supported(path):
        return bool(language(path) or Path(path).name in MARKERS) if multi else path.endswith('.py')
    candidates = [i for i in meta['entries'] if i['type']=='blob' and supported(i['path'])
                  and (not folder or i['path'].startswith(folder+'/'))]
    chosen, used, seen = [], 0, set()
    for item in candidates:
        key = item['path'].casefold()
        if not eligible(item) or key in seen or used + item['size'] > TOTAL:
            continue
        seen.add(key)
        used += item['size']
        chosen.append(item)
        if len(chosen) >= FILES:
            break
    if not chosen:
        raise ValueError('No selectable sources')
    deadline = monotonic()+90
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = pool.map(lambda item: fetch(repo,commit,item,deadline),chosen)
        files = {i['path']:data for i,data in zip(chosen,results) if data is not None}
    if not files:
        raise ValueError('No verified downloads')
    root = Path(tempfile.mkdtemp(prefix='codeguard-view-'))
    try:
        for name, raw in files.items():
            target = root/name
            target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('xb') as stream:
                stream.write(raw)
        info = dict(repository=repo,commit=commit,path=str(root),entries=len(files),
                    bytes=sum(map(len,files.values())),source_view=True)
        result = register(info,None,{k:v for k,v in files.items() if k.endswith('.py')}, sources=files) if multi else register(info,None,files)
        result['report']['coverage'] = dict(folder=folder or 'All folders',kind='supported source' if multi else 'Python',listed=len(candidates),
            verified=len(files),excluded=len(candidates)-len(chosen),unavailable=len(chosen)-len(files),
            listing_truncated=meta['truncated'])
        return result
    except BaseException:
        shutil.rmtree(root,ignore_errors=True)
        raise
