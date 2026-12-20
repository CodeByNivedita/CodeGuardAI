"""Read-only public GitHub repository browser; no checkout or execution."""
import json
import re
from urllib.parse import quote
from urllib.request import Request, build_opener, HTTPRedirectHandler

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def api(path):
    req = Request('https://api.github.com/' + path, headers={'User-Agent':'CodeGuardAI', 'Accept':'application/vnd.github+json'})
    with build_opener(NoRedirect()).open(req, timeout=12) as response:
        raw = response.read(4_000_001)
    if len(raw) > 4_000_000:
        raise ValueError('Response too large')
    return json.loads(raw)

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
