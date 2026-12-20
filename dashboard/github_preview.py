"""Read-only public GitHub repository browser; no checkout or execution."""
import json
import os
from collections import OrderedDict
from hashlib import sha256
from threading import Lock
from time import monotonic
from urllib.error import HTTPError
import re
from urllib.parse import quote
from urllib.request import Request, build_opener, HTTPRedirectHandler

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

_cache = OrderedDict()
_cache_lock = Lock()
MAX_CACHE = 8
CACHE_TTL = 90

class GitHubRateLimit(ValueError):
    pass

def api(path):
    # This function only sends credentials to the fixed GitHub REST API origin.
    # Redirects stay disabled; no token is passed to archive/raw URLs or the LLM.
    if not isinstance(path,str) or not path.startswith('repos/') or '\r' in path or '\n' in path:
        raise ValueError('Invalid REST path')
    token=os.environ.get('CODEGUARD_GITHUB_TOKEN','')
    if token and not re.fullmatch(r'(?:github_pat_|ghp_)[A-Za-z0-9_]{10,250}',token):
        raise ValueError('Invalid GitHub token format')
    headers={'User-Agent':'CodeGuardAI','Accept':'application/vnd.github+json'}
    if token:headers['Authorization']='Bearer '+token
    # Cache branch lists and immutable commit tree responses only; current
    # branch HEAD and repository public/private visibility are always fresh.
    cacheable=bool(re.fullmatch(r'repos/[^/]+/[^/]+/(?:branches\?per_page=100|git/trees/[a-f0-9]{40}\?recursive=1)',path))
    cache_key=(sha256(token.encode()).digest(),path)
    if cacheable:
        with _cache_lock:
            cached=_cache.get(cache_key)
            if cached and monotonic()-cached[0]<CACHE_TTL:
                _cache.move_to_end(cache_key)
                return json.loads(cached[1])
            if cached:_cache.pop(cache_key)
    req=Request('https://api.github.com/'+path,headers=headers)
    try:
        with build_opener(NoRedirect()).open(req,timeout=12) as response:
            raw=response.read(4_000_001)
    except HTTPError as exc:
        if exc.code==429 or (exc.code==403 and ((exc.headers or {}).get('X-RateLimit-Remaining')=='0' or (exc.headers or {}).get('Retry-After'))):
            raise GitHubRateLimit('GitHub API rate limit reached. Wait for reset or restart with an optional GitHub read-only token.') from None
        raise
    if len(raw)>4_000_000:raise ValueError('Response too large')
    data=json.loads(raw)
    if cacheable:
        with _cache_lock:
            _cache[cache_key]=(monotonic(),raw)
            _cache.move_to_end(cache_key)
            while len(_cache)>MAX_CACHE:_cache.popitem(last=False)
    return data

def preview(url, branch=''):
    match = re.fullmatch(r'https://github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9_.-]{1,100})/?', url.strip())
    if not match:
        raise ValueError('Invalid GitHub URL')
    owner, repo = match.groups()
    repo = repo.removesuffix('.git')
    if repo in ('', '.', '..'):
        raise ValueError('Invalid repository')
    base = f'repos/{owner}/{repo}'
    meta = api(base)
    if meta.get('private') or meta.get('visibility') != 'public':
        raise ValueError('Public repositories only')
    default = meta['default_branch']
    branches = [b['name'] for b in api(base + '/branches?per_page=100')]
    chosen = branch or default
    if chosen not in branches and chosen != default:
        raise ValueError('Unknown branch')
    ref = api(base + '/branches/' + quote(chosen, safe=''))
    sha = ref['commit']['sha']
    if not re.fullmatch(r'[a-f0-9]{40}', sha):
        raise ValueError('Invalid commit')
    tree = api(base + '/git/trees/' + sha + '?recursive=1')
    entries = [{'path': e['path'], 'type': e['type'], 'mode':e.get('mode'), 'size':e.get('size',0), 'sha':e.get('sha','')} for e in tree['tree'][:1000] if e['type'] in ('tree','blob','commit')]
    return {'repository':meta['full_name'], 'branch':chosen, 'branches':list(dict.fromkeys([default]+branches)), 'commit':sha, 'entries':entries, 'truncated':bool(tree.get('truncated') or len(tree['tree'])>1000)}
