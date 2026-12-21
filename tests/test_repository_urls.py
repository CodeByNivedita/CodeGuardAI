"""Any public repository is accepted, whoever owns it.

There is no allow-list, no owner check and no notion of "your" repositories.
These pin that, so a future change cannot quietly narrow it, and pin the limits
that do exist: public only, a real GitHub URL, and a pinned commit.
"""
import pytest

from dashboard import github_preview as preview_module

COMMIT = "a" * 40


@pytest.fixture(autouse=True)
def clear_cache():
    preview_module._cache.clear()
    yield
    preview_module._cache.clear()


def fake_api(monkeypatch, *, private=False, default="main",
             branches=("main", "develop")):
    """Stand in for the GitHub REST API, recording the paths requested."""
    seen = []

    def api(path):
        seen.append(path)
        if path.endswith("/branches?per_page=100"):
            return [{"name": name} for name in branches]
        if "/branches/" in path:
            return {"commit": {"sha": COMMIT}}
        if "/git/trees/" in path:
            return {"tree": [{"path": "app.py", "type": "blob", "size": 10,
                              "sha": "b" * 40}], "truncated": False}
        owner_repo = path.split("repos/", 1)[1]
        return {"full_name": owner_repo, "default_branch": default,
                "private": private,
                "visibility": "private" if private else "public"}

    monkeypatch.setattr(preview_module, "api", api)
    return seen


# ------------------------------------------------------------- any owner

@pytest.mark.parametrize("owner,repo", [
    ("expressjs", "express"),
    ("more-itertools", "more-itertools"),
    ("gitalk", "gitalk"),
    ("torvalds", "linux"),
    ("CodeByNivedita", "CodeGuardAI"),
    ("a", "b"),
    ("Open-Source-Org", "some_project.name"),
])
def test_any_public_owner_is_accepted(monkeypatch, owner, repo):
    fake_api(monkeypatch)
    result = preview_module.preview("https://github.com/%s/%s" % (owner, repo))
    assert result["repository"] == "%s/%s" % (owner, repo)
    assert result["commit"] == COMMIT


def test_no_owner_is_treated_specially(monkeypatch):
    """Two different owners take exactly the same path through the code."""
    seen_a = fake_api(monkeypatch)
    preview_module.preview("https://github.com/expressjs/express")
    shape_a = [p.replace("expressjs/express", "OWNER/REPO") for p in seen_a]

    seen_b = fake_api(monkeypatch)
    preview_module.preview("https://github.com/CodeByNivedita/CodeGuardAI")
    shape_b = [p.replace("CodeByNivedita/CodeGuardAI", "OWNER/REPO")
               for p in seen_b]
    assert shape_a == shape_b


def test_trailing_git_suffix_is_stripped(monkeypatch):
    fake_api(monkeypatch)
    assert preview_module.preview(
        "https://github.com/expressjs/express.git")["repository"] == \
        "expressjs/express"


def test_trailing_slash_is_accepted(monkeypatch):
    fake_api(monkeypatch)
    assert preview_module.preview("https://github.com/expressjs/express/")


# ----------------------------------------------------------- real limits

def test_private_repository_is_refused(monkeypatch):
    fake_api(monkeypatch, private=True)
    with pytest.raises(ValueError, match="Public repositories only"):
        preview_module.preview("https://github.com/expressjs/express")


@pytest.mark.parametrize("url", [
    "https://gitlab.com/owner/repo",
    "https://github.com.evil.test/owner/repo",
    "https://evilgithub.com/owner/repo",
    "http://github.com/owner/repo",
    "https://github.com/owner",
    "https://github.com/",
    "https://github.com/owner/repo/tree/main/lib",
    "ftp://github.com/owner/repo",
    "",
])
def test_non_repository_urls_are_refused(monkeypatch, url):
    fake_api(monkeypatch)
    with pytest.raises(ValueError):
        preview_module.preview(url)


def test_unknown_branch_is_refused(monkeypatch):
    fake_api(monkeypatch)
    with pytest.raises(ValueError, match="Unknown branch"):
        preview_module.preview("https://github.com/expressjs/express",
                               "no-such-branch")


def test_named_branch_is_pinned_to_its_commit(monkeypatch):
    fake_api(monkeypatch)
    result = preview_module.preview("https://github.com/expressjs/express",
                                    "develop")
    assert result["branch"] == "develop" and result["commit"] == COMMIT


def test_default_branch_is_listed_first(monkeypatch):
    fake_api(monkeypatch, default="develop", branches=("main", "develop"))
    assert preview_module.preview(
        "https://github.com/expressjs/express")["branches"][0] == "develop"
