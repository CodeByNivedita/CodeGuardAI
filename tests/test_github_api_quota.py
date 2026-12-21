import io,json
from urllib.error import HTTPError
from unittest.mock import Mock
import pytest
from dashboard import github_preview as g,github_import

@pytest.fixture(autouse=True)
def clear(monkeypatch):
    g._cache.clear();monkeypatch.delenv('CODEGUARD_GITHUB_TOKEN',raising=False)
    yield
    g._cache.clear()

def stub(monkeypatch,obj):
    opener=Mock()
    opener.open.side_effect=lambda *a,**k:io.BytesIO(json.dumps(obj).encode())
    monkeypatch.setattr(g,'build_opener',lambda *_:opener)
    return opener

def test_token_only_fixed_api(monkeypatch):
    token='github_pat_'+'a'*30
    monkeypatch.setenv('CODEGUARD_GITHUB_TOKEN',token)
    opener=stub(monkeypatch,{'private':False})
    g.api('repos/o/r')
    req=opener.open.call_args.args[0]
    assert req.full_url=='https://api.github.com/repos/o/r'
    assert req.get_header('Authorization')=='Bearer '+token

def test_tree_cached_head_not_cached(monkeypatch):
    op=stub(monkeypatch,{'tree':[]})
    route='repos/o/r/git/trees/'+'a'*40+'?recursive=1'
    g.api(route);g.api(route)
    assert op.open.call_count==1
    g.api('repos/o/r/branches/main');g.api('repos/o/r/branches/main')
    assert op.open.call_count==3

def test_cache_separate_tokens(monkeypatch):
    op=stub(monkeypatch,[])
    route='repos/o/r/branches?per_page=100'
    g.api(route)
    monkeypatch.setenv('CODEGUARD_GITHUB_TOKEN','ghp_'+'x'*30)
    g.api(route)
    assert op.open.call_count==2

def test_rate_limit_sanitized(monkeypatch):
    op=stub(monkeypatch,{})
    op.open.side_effect=HTTPError('https://api.github.com/repos/o/r',403,'body',
                                  {'X-RateLimit-Remaining':'0'},None)
    with pytest.raises(g.GitHubRateLimit) as exc:g.api('repos/o/r')
    assert 'rate limit reached' in github_import.failure(exc.value)
