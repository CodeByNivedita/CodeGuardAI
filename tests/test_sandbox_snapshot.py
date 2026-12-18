import base64
import json
import os
import subprocess
import sys
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from codeguard import cli
from codeguard.core.orchestrator import Orchestrator
from codeguard.execution import sandbox_snapshot as execution
from codeguard.modules import sandbox_snapshot as module
from codeguard.security.inventory import identity

IMAGE = "sha256:" + "a" * 64


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEGUARD_SANDBOX_IMAGE", IMAGE)
    root = tmp_path / "project"
    root.mkdir()
    return Orchestrator(root, directory=tmp_path / "audit")


def worker(snapshot):
    output = subprocess.check_output(
        [sys.executable, "-I", "-B", "-S", "-c", execution.WORKER],
        input=snapshot.contents,
    )
    return output.replace(b"\r\n", b"\n")


def test_capture_disposable_dirty_workspace(project):
    root = project.root
    (root / "app.py").write_bytes(b"raise RuntimeError('must never execute')")
    (root / "secret_config.py").write_bytes(b"private content")
    (root / ".env").write_bytes(b"private content")
    (root / "new.py").write_bytes(b"pass")
    snap = execution.capture(root, identity(root))
    assert snap.paths == ("app.py", "new.py")
    assert snap.omitted
    assert b"private content" not in b"".join(map(base64.b64decode, json.loads(snap.contents)))
    assert worker(snap) == b"VALID\n"
    (root / "new.py").write_bytes(b"if :")
    changed = execution.capture(root, identity(root))
    assert changed.digest != snap.digest
    assert worker(changed) == b"INVALID 1\n"
    assert worker(snap) == b"VALID\n"
    assert (root / "new.py").read_bytes() == b"if :"


@pytest.mark.parametrize("decision, expected", [(False, "APPROVAL_DECLINED"), ("stale", "CONFLICT"),
                                               (True, "SUCCESS")])
def test_review(project, monkeypatch, decision, expected):
    source = project.root / "app.py"
    source.write_bytes(b"# private source marker\npass")
    check = Mock(return_value="VALID")
    monkeypatch.setattr(module, "check_snapshot", check)

    def confirm(preview):
        assert '"app.py"' in preview and "private source marker" not in preview
        if decision == "stale":
            source.write_bytes(b"if :")
            return True
        return decision

    outcome = module.run_snapshot(project, confirm=confirm)
    assert outcome.status == expected
    assert check.call_count == int(decision is True)
    assert "private source marker" not in str(project.store.list_events(outcome.session_id))


@pytest.mark.parametrize("event, removed, outcome", [
    (Mock(returncode=0, stdout=b"INVALID 0\n"), 0, "INVALID app.py"),
    (Mock(returncode=0, stdout=b"INVALID 100\n"), 0, "UNAVAILABLE"),
    (subprocess.TimeoutExpired("docker", 12), 0, "TIMEOUT"),
    (KeyboardInterrupt(), 0, "INTERRUPTED"),
    (Mock(returncode=0, stdout=b"VALID\n"), 1, "CLEANUP_UNKNOWN"),
])
def test_worker_bounds_and_cleanup(project, monkeypatch, event, removed, outcome):
    (project.root / "app.py").write_bytes(b"if :")
    snap = execution.capture(project.root, identity(project.root))
    call = Mock(side_effect=[event, Mock(returncode=removed)])
    monkeypatch.setattr(execution, "docker_call", lambda operation: operation(call))
    assert execution.check_snapshot(snap, IMAGE).startswith(outcome)
    run, cleanup = call.call_args_list
    args, payload = run.args
    assert payload == snap.contents and "app.py" not in str(args)
    assert run.kwargs["timeout"] == 12
    assert {"--network=none", "--read-only", "--cap-drop=ALL", "--pull=never",
            "--user=65534:65534", "--cpus=0.5", "--memory=128m", "--memory-swap=128m",
            "--pids-limit=16", "--security-opt=no-new-privileges"} <= set(args)
    assert not any(arg.startswith(("--mount", "--volume", "--privileged")) for arg in args)
    assert cleanup.args[0] == ["rm", "--force", args[2]]


def test_missing_backend(project, monkeypatch):
    (project.root / "app.py").write_bytes(b"pass")
    monkeypatch.setattr(execution, "docker_call", lambda _: "UNAVAILABLE")
    assert module.run_snapshot(project, confirm=lambda _: True).status == "INCONCLUSIVE"


def test_cli_entry_point(project, monkeypatch):
    monkeypatch.chdir(project.root)
    monkeypatch.setattr(cli, "Orchestrator", lambda _: project)
    monkeypatch.setattr(cli, "_interactive", lambda: True)
    monkeypatch.setattr(module, "check_snapshot", lambda *_: "VALID")
    (project.root / "app.py").write_bytes(b"pass")
    result = CliRunner().invoke(cli.app, ["sandbox-snapshot"], input="y\n")
    assert result.exit_code == 0, result.output
    assert "syntax valid for 1 Python files" in result.output


@pytest.mark.skipif(os.name != "nt" or os.getenv("CODEGUARD_DOCKER_TEST") != "1",
                    reason="opt-in Windows Docker Desktop")
def test_live_docker_snapshot(tmp_path):
    from codeguard.security.sandbox import approved_image

    source = tmp_path / "fixture.py"
    source.write_bytes(b"raise RuntimeError('compile only')")
    assert execution.check_snapshot(execution.capture(tmp_path, identity(tmp_path)),
                                    approved_image()) == "VALID"
    source.write_bytes(b"if :")
    assert execution.check_snapshot(execution.capture(tmp_path, identity(tmp_path)),
                                    approved_image()) == "INVALID fixture.py"
    assert source.read_bytes() == b"if :"
