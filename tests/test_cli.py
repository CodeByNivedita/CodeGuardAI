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


def test_init(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init"])
    assert result.exit_code == 0
    assert (tmp_path / ".codeguard").is_dir()


def test_repeated_init(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    first = runner.invoke(app, ["init"])
    assert first.exit_code == 0

    marker = tmp_path / ".codeguard" / "marker.txt"
    marker.write_text("preserve me")

    result = runner.invoke(app, ["init"])
    assert result.exit_code == 0
    assert "already initialized" in result.output
    assert marker.read_text() == "preserve me"