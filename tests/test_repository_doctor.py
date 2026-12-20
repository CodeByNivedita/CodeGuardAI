import os
import subprocess
import socket
import pytest
from codeguard.modules import repository_doctor as doctor
from codeguard.security import inventory as fs


def scan(root):
    return doctor.inspect_repository(root, fs.identity(root))


def test_mixed(tmp_path, monkeypatch):
    (tmp_path / "requirements.txt").write_text("FastAPI>=0.115")
    web = tmp_path / "web"
    web.mkdir()
    (web / "package.json").write_text('{"dependencies":{"next":"14","react":"^18"},'
                                     '"devDependencies":{"react":"18"},"scripts":{"start":"exit 1"}}')
    for name in ("tsconfig.json", "Dockerfile", "app.tsx", "index.js", "app.py", "README.md"):
        (web / name).write_text("raise Exception()")
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("process"))
    monkeypatch.setattr(socket, "socket", lambda *a, **k: pytest.fail("network"))
    report = scan(tmp_path)
    assert report.status == "complete"
    assert report.dependency_count == 4
    a, b = report.components
    assert "FastAPI declared" in str(a.signals)
    assert b.location == "web" and str(b.signals).count("React declared") == 1
    assert all(x in str(b.signals) for x in ("Next.js", "Docker", "JavaScript", "TypeScript"))
    assert b.findings
    assert before == {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}


def test_empty_unknown(tmp_path):
    assert scan(tmp_path).status == "empty"
    (tmp_path / "foo.rs").touch()
    assert scan(tmp_path).status == "unsupported"


@pytest.mark.parametrize("text,found", [("[project]", False), ('[project]\ndependencies=["fastapi"]', True)])
def test_python(tmp_path, text, found):
    (tmp_path / "pyproject.toml").write_text(text)
    assert ("FastAPI declared" in str(scan(tmp_path))) == (found and doctor.tomllib is not None)


@pytest.mark.parametrize("raw", [b"{", b"x" * 262145, b"[]", b"\xff", b'{"dependencies":null}'])
def test_partial(tmp_path, raw):
    (tmp_path / "package.json").write_bytes(raw)
    (tmp_path / "requirements.txt").write_text("requests")
    r = scan(tmp_path)
    assert r.status == "partial" and "requests" in str(r)


def test_private(tmp_path, caplog):
    (tmp_path / ".env").write_text("PRIVATEVALUE")
    (tmp_path / "requirements.txt").write_text("thing @ https://PRIVATEVALUE@example.com")
    (tmp_path / "package.json").write_text('{"dependencies":{"next":"file:PRIVATEVALUE"}}')
    r = scan(tmp_path)
    assert r.status == "partial" and r.dependency_count == 0
    assert "PRIVATEVALUE" not in r.model_dump_json() + caplog.text
    assert str(tmp_path) not in r.model_dump_json()


@pytest.mark.parametrize("limit", ["TOTAL", "ENTRIES", "DEPTH", "MANIFESTS", "PER_FILE"])
def test_limits(tmp_path, monkeypatch, limit):
    monkeypatch.setattr(fs, limit, 0)
    (tmp_path / "web").mkdir()
    (tmp_path / "web/package.json").write_text("{}")
    assert scan(tmp_path).status == "partial"


@pytest.mark.parametrize("link", ["hard", "symbolic"])
def test_links(tmp_path, link):
    source = tmp_path / "other"
    source.write_text("fastapi")
    try:
        (os.link if link == "hard" else os.symlink)(source, tmp_path / "requirements.txt")
    except OSError:
        pytest.skip("link creation unavailable")
    r = scan(tmp_path)
    assert r.status == "partial" and r.manifests_read == 0


def test_replaced_file(tmp_path, monkeypatch):
    original = fs.read_manifest
    def replace(path, *args):
        path.rename(path.with_suffix(".old"))
        path.write_text("fastapi")
        return original(path, *args)
    monkeypatch.setattr(fs, "read_manifest", replace)
    (tmp_path / "requirements.txt").touch()
    assert scan(tmp_path).manifests_read == 0


def test_root(tmp_path):
    with pytest.raises(PermissionError):
        doctor.inspect_repository(tmp_path, (0, 0))


def test_inaccessible(tmp_path, monkeypatch):
    def deny(*args):
        raise PermissionError("private message")
    monkeypatch.setattr(fs, "read_manifest", deny)
    (tmp_path / "requirements.txt").touch()
    r = scan(tmp_path)
    assert r.status == "partial" and "private message" not in str(r)


def test_toml_unavailable(tmp_path, monkeypatch):
    monkeypatch.setattr(doctor, "tomllib", None)
    (tmp_path / "pyproject.toml").write_text('[project]\ndependencies=["fastapi"]')
    r = scan(tmp_path)
    assert r.status == "partial" and "FastAPI" not in str(r)


def test_excluded(tmp_path):
    for name in (".git", ".venv", "node_modules", "dist", ".env.local"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "requirements.txt").write_text("fastapi")
    assert scan(tmp_path).status == "empty"


def test_windows_junction(tmp_path):
    if os.name != "nt" or not hasattr(os.path, "isjunction"):
        pytest.skip("Windows junction fixture needs Windows Python 3.12+")
    import _winapi
    target = tmp_path / ".private"
    target.mkdir()
    (target / "requirements.txt").write_text("fastapi")
    link = tmp_path / "web"
    _winapi.CreateJunction(str(target), str(link))
    try:
        assert os.path.isjunction(link)
        result = scan(tmp_path)
        assert result.status == "partial" and result.manifests_read == 0
    finally:
        link.rmdir()
