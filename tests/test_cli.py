import pytest

from codeguard import cli
from codeguard.storage import HistoryStore, HistoryError
from typer.testing import CliRunner

from codeguard import __version__
from codeguard.cli import app


runner = CliRunner()


def test_help():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "doctor" in result.output


def test_banner():
    result = runner.invoke(app, [])
    assert result.exit_code == 0
    assert "CODEGUARD AI" in result.output


def test_version():
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_doctor(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0
    assert "Development Environment" in result.output
    assert not list(tmp_path.iterdir())


@pytest.fixture
def private(tmp_path, monkeypatch):
    folder = tmp_path / "private"
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.chdir(project)
    store = HistoryStore(project, directory=folder)

    def isolated(root):
        assert root == store.project
        return store

    monkeypatch.setattr(cli, "HistoryStore", isolated)
    return store


def test_init(private):
    tmp_path = private.project
    result = runner.invoke(app, ["init"])
    assert result.exit_code == 0
    assert (tmp_path / ".codeguard").is_dir()
    assert private.list_sessions() == []
    assert not (private.directory / "runtime.json").exists()


def test_repeated_init(private):
    tmp_path = private.project
    first = runner.invoke(app, ["init"])
    assert first.exit_code == 0

    marker = tmp_path / ".codeguard" / "marker.txt"
    marker.write_text("preserve me")

    result = runner.invoke(app, ["init"])
    assert result.exit_code == 0
    assert "already initialized" in result.output
    assert marker.read_text() == "preserve me"


def test_existing_marker_prepares_history_without_pruning(private, monkeypatch):
    (private.project / ".codeguard").mkdir()
    monkeypatch.setattr(private, "_prune", lambda db: pytest.fail("unexpected pruning"))
    result = runner.invoke(app, ["init"])
    assert result.exit_code == 0, result.output
    assert private.list_sessions() == []


def test_marker_file_refused(private):
    marker = private.project / ".codeguard"
    marker.write_text("keep")
    assert runner.invoke(app, ["init"]).exit_code == 1
    assert marker.read_text() == "keep"
    assert not private.directory.exists()


def test_private_failure_no_marker(private, monkeypatch):
    def fail(**kwargs):
        raise HistoryError("sensitive detail")
    monkeypatch.setattr(private, "migrate", fail)
    result = runner.invoke(app, ["init"])
    assert result.exit_code == 1
    assert "sensitive detail" not in result.output
    assert not (private.project / ".codeguard").exists()
