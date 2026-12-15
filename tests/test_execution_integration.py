"""Combined Execution Engine security and integration tests."""

import hashlib
import io
import struct
import subprocess
import time

from pathlib import Path
from unittest.mock import Mock

import pytest

from codeguard.core.context import inspect_context

from codeguard.security.config import (
    SafetyConfig,
    compute_policy_hash,
)

from codeguard.security.permits import PermitService

from codeguard.security.registry import (
    parse_supported_argv,
    resolve,
)

from codeguard.execution.capture import BoundedCapture

from codeguard.execution.dependencies import (
    DependencyError,
    compute_dependency_digest,
    validate_dependency_manifest,
)

from codeguard.execution.executor import (
    ExecutionEngine,
    ExecutorError,
)

from codeguard.execution.git_runtime import (
    GitRuntimeError,
    build_runtime_environment,
)

from codeguard.execution.metadata import (
    MetadataError,
    verify_dispatch_metadata,
)

from codeguard.execution.output import (
    MAX_OUTPUT_BYTES,
    sanitize_output,
)

from codeguard.execution.pe_dependencies import (
    PEInspectionError,
    inspect_pe_imports,
    verify_dependency_graph,
)

from codeguard.execution.process import (
    GitProcess,
    ProcessError,
    StreamReader,
)

from codeguard.execution.runner import (
    ProcessControlError,
    supervise_process,
    validate_timeout,
)


# --------------------------------------------------
# Fixtures
# --------------------------------------------------

@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()

    git = root / ".git"
    git.mkdir()

    (git / "objects").mkdir()
    (git / "refs").mkdir()

    (git / "HEAD").write_text(
        "ref: refs/heads/develop\n",
        encoding="ascii",
    )

    (git / "config").write_text(
        "[core]\n"
        "repositoryformatversion = 0\n"
        "bare = false\n",
        encoding="ascii",
    )

    return root.resolve()


@pytest.fixture
def executable(tmp_path):
    directory = tmp_path / "runtime"
    directory.mkdir()

    path = directory / "git.exe"
    path.write_bytes(b"synthetic-git-executable")

    return path.resolve()


@pytest.fixture
def manifest():
    return {
        "example.dll": hashlib.sha256(
            b"synthetic-dependency"
        ).hexdigest()
    }


@pytest.fixture
def config(project, executable, manifest):
    return SafetyConfig(
        schema_version=1,
        policy_version="1.0.0",
        default_decision="DENY",
        allowed_operations=(
            "git_status",
            "current_branch",
        ),
        trusted_roots=(str(project),),
        trusted_git_executable=str(executable),
        trusted_git_sha256=hashlib.sha256(
            executable.read_bytes()
        ).hexdigest(),
        trusted_git_dependencies_sha256=(
            compute_dependency_digest(manifest)
        ),
        permit_ttl_seconds=30,
    )


@pytest.fixture
def context(project):
    return inspect_context(project)


@pytest.fixture
def action(context):
    request = parse_supported_argv(
        ("git", "status"),
        "execution_integration",
    )

    return resolve(request, context)


@pytest.fixture
def service(config):
    return PermitService(config)


@pytest.fixture
def permit(service, action, context):
    return service.issue_permit(action, context)


@pytest.fixture
def engine(config, service, manifest):
    return ExecutionEngine(
        config,
        service,
        manifest,
    )


# --------------------------------------------------
# Timeout validation
# --------------------------------------------------

@pytest.mark.parametrize(
    "value",
    [1, 2, 5, 10, 15, 30, 0.5, 1.25],
)
def test_valid_timeout(value):
    assert validate_timeout(value) == float(value)


@pytest.mark.parametrize(
    "value",
    [
        0,
        -1,
        31,
        100,
        True,
        False,
        None,
        "10",
        [],
        {},
        float("inf"),
        float("-inf"),
        float("nan"),
    ],
)
def test_invalid_timeout(value):
    with pytest.raises(ProcessControlError):
        validate_timeout(value)


# --------------------------------------------------
# Process supervision
# --------------------------------------------------

class FakeProcess:

    def __init__(self):
        self.stdout = BoundedCapture()
        self.stderr = BoundedCapture()

        self.exit_code = 0
        self.cleanup_success = True
        self.capture_success = True

        self.closed = False
        self.terminated = False
        self.wait_called = False

    def wait(self, timeout):
        self.wait_called = True
        return self.exit_code

    def terminate_tree(self, timeout):
        self.terminated = True
        return self.cleanup_success

    def finish_capture(self, timeout):
        return self.capture_success

    def close(self):
        self.closed = True


def supervise(process):
    return supervise_process(
        process,
        "test_process",
        time.monotonic_ns(),
        5,
    )


def test_process_success():
    process = FakeProcess()

    process.stdout.append(b"develop")

    result = supervise(process)

    assert result.status == "SUCCESS"
    assert result.exit_code == 0
    assert result.stdout == "develop"
    assert process.closed
    assert process.terminated


@pytest.mark.parametrize(
    "code",
    [1, 2, 3, 127, 128, 255, -1],
)
def test_process_failure(code):
    process = FakeProcess()
    process.exit_code = code

    result = supervise(process)

    assert result.status == "FAILED"
    assert result.exit_code == code
    assert process.closed


def test_process_timeout():
    process = FakeProcess()
    process.exit_code = None

    result = supervise(process)

    assert result.status == "TIMEOUT"
    assert result.timed_out is True
    assert result.exit_code is None
    assert process.terminated
    assert process.closed


def test_cleanup_failure():
    process = FakeProcess()
    process.cleanup_success = False

    result = supervise(process)

    assert result.status == "INCONCLUSIVE"
    assert process.closed


def test_timeout_cleanup_failure():
    process = FakeProcess()
    process.exit_code = None
    process.cleanup_success = False

    result = supervise(process)

    assert result.status == "INCONCLUSIVE"
    assert result.timed_out is False


def test_capture_failure():
    process = FakeProcess()
    process.capture_success = False

    result = supervise(process)

    assert result.status == "INCONCLUSIVE"


def test_process_wait_exception():
    process = FakeProcess()

    process.wait = Mock(
        side_effect=RuntimeError("synthetic failure")
    )

    result = supervise(process)

    assert result.status == "FAILED"
    assert process.closed
    assert process.terminated


def test_process_cleanup_exception():
    process = FakeProcess()

    process.terminate_tree = Mock(
        side_effect=RuntimeError("synthetic failure")
    )

    result = supervise(process)

    assert result.status == "INCONCLUSIVE"
    assert process.closed


def test_process_close_exception():
    process = FakeProcess()

    process.close = Mock(
        side_effect=RuntimeError("synthetic failure")
    )

    result = supervise(process)

    assert result.status == "INCONCLUSIVE"


def test_expired_deadline():
    process = FakeProcess()

    result = supervise_process(
        process,
        "expired_deadline",
        time.monotonic_ns() - 20_000_000_000,
        5,
    )

    assert result.status == "TIMEOUT"
    assert process.wait_called is False
    assert process.terminated


def test_process_output_overflow():
    process = FakeProcess()

    process.stdout.append(
        b"A" * (MAX_OUTPUT_BYTES + 1)
    )

    result = supervise(process)

    assert result.status == "INCONCLUSIVE"


def test_process_secret_redaction():
    process = FakeProcess()

    process.stdout.append(
        b"password=synthetic123"
    )

    result = supervise(process)

    assert "synthetic123" not in result.stdout


# --------------------------------------------------
# Stream readers
# --------------------------------------------------

def test_stream_reader_normal():
    capture = BoundedCapture()

    reader = StreamReader(
        io.BytesIO(b"Hello"),
        capture,
    )

    reader.start()

    assert reader.finish(3)
    assert capture.sanitized_text() == "Hello"


def test_stream_reader_empty():
    capture = BoundedCapture()

    reader = StreamReader(
        io.BytesIO(b""),
        capture,
    )

    reader.start()

    assert reader.finish(3)
    assert capture.captured_bytes == 0


def test_stream_reader_overflow():
    capture = BoundedCapture()

    reader = StreamReader(
        io.BytesIO(b"A" * 200000),
        capture,
    )

    reader.start()

    assert reader.finish(3)
    assert capture.truncated
    assert capture.captured_bytes == 0


def test_reader_double_start():
    reader = StreamReader(
        io.BytesIO(b"test"),
        BoundedCapture(),
    )

    reader.start()

    with pytest.raises(ProcessError):
        reader.start()

    assert reader.finish(3)


def test_unstarted_reader():
    reader = StreamReader(
        io.BytesIO(b"test"),
        BoundedCapture(),
    )

    assert reader.finish(1) is False

    reader.close_unstarted()


def test_reader_failure():
    stream = Mock()

    stream.read.side_effect = OSError(
        "Synthetic read failure"
    )

    capture = BoundedCapture()
    reader = StreamReader(stream, capture)

    reader.start()

    assert reader.finish(3)
    assert capture.failed


def test_missing_stdout():
    process = Mock()
    process.stdout = None

    with pytest.raises(ProcessError):
        GitProcess(process, Mock())


def test_missing_stderr():
    process = Mock()
    process.stdout = io.BytesIO()
    process.stderr = None

    with pytest.raises(ProcessError):
        GitProcess(process, Mock())


def test_managed_process_timeout():
    process = Mock()

    process.stdout = io.BytesIO(b"")
    process.stderr = io.BytesIO(b"")

    process.wait.side_effect = subprocess.TimeoutExpired(
        "synthetic",
        1,
    )

    managed = GitProcess(process, Mock())

    managed.start_readers()

    assert managed.wait(1) is None
    assert managed.finish_capture(3)

    managed.close()


# --------------------------------------------------
# Dependency manifest security
# --------------------------------------------------

def test_manifest_digest_deterministic(manifest):
    first = compute_dependency_digest(manifest)
    second = compute_dependency_digest(manifest)

    assert first == second
    assert len(first) == 64


def test_manifest_order_independent():
    first = {
        "a.dll": "a" * 64,
        "b.dll": "b" * 64,
    }

    second = {
        "b.dll": "b" * 64,
        "a.dll": "a" * 64,
    }

    assert compute_dependency_digest(
        first
    ) == compute_dependency_digest(second)


def test_manifest_digest_changes(manifest):
    modified = {
        "example.dll": "f" * 64
    }

    assert (
        compute_dependency_digest(manifest)
        != compute_dependency_digest(modified)
    )


def test_manifest_immutable(manifest):
    result = validate_dependency_manifest(
        manifest
    )

    with pytest.raises(TypeError):
        result["new.dll"] = "a" * 64


@pytest.mark.parametrize(
    "invalid",
    [
        {},
        None,
        [],
        True,
        123,
        "invalid",
        {"../example.dll": "a" * 64},
        {"example.exe": "a" * 64},
        {"example.dll": "invalid"},
        {"example.dll": None},
        {"example.dll": "A" * 64},
        {"example.dll": "a" * 63},
        {"example.dll": "a" * 65},
        {"EXAMPLE.DLL": "a" * 64},
        {"a/b.dll": "a" * 64},
    ],
)
def test_invalid_manifest(invalid):
    with pytest.raises(DependencyError):
        validate_dependency_manifest(invalid)


def test_dependency_policy_binding(config):
    changed = config.model_copy(
        update={
            "trusted_git_dependencies_sha256":
                "a" * 64,
        }
    )

    assert compute_policy_hash(
        config
    ) != compute_policy_hash(changed)


# --------------------------------------------------
# Git runtime configuration
# --------------------------------------------------

def test_runtime_repository_binding(project, config):
    environment = build_runtime_environment(
        str(project),
        config,
    )

    assert environment["GIT_DIR"] == str(
        project / ".git"
    )

    assert environment["GIT_WORK_TREE"] == str(project)


def test_runtime_configuration_count(project, config):
    environment = build_runtime_environment(
        str(project),
        config,
    )

    count = int(environment["GIT_CONFIG_COUNT"])

    assert count > 0

    for index in range(count):
        assert f"GIT_CONFIG_KEY_{index}" in environment
        assert f"GIT_CONFIG_VALUE_{index}" in environment


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("core.fsmonitor", "false"),
        ("core.hooksPath", "/dev/null"),
        ("core.untrackedCache", "false"),
        ("credential.helper", ""),
        ("credential.interactive", "false"),
        ("protocol.allow", "never"),
        ("protocol.file.allow", "never"),
        ("protocol.https.allow", "never"),
        ("submodule.recurse", "false"),
        ("gc.auto", "0"),
        ("maintenance.auto", "false"),
        ("color.ui", "false"),
        ("pager.status", "false"),
        ("pager.branch", "false"),
    ],
)
def test_runtime_security_setting(
    project,
    config,
    key,
    expected,
):
    environment = build_runtime_environment(
        str(project),
        config,
    )

    count = int(environment["GIT_CONFIG_COUNT"])

    settings = {
        environment[f"GIT_CONFIG_KEY_{index}"]:
        environment[f"GIT_CONFIG_VALUE_{index}"]
        for index in range(count)
    }

    assert settings[key] == expected


def test_runtime_untrusted_scope(config, tmp_path):
    with pytest.raises(GitRuntimeError):
        build_runtime_environment(
            str(tmp_path),
            config,
        )


# --------------------------------------------------
# Repository metadata security
# --------------------------------------------------

def test_valid_metadata(project, executable):
    assert verify_dispatch_metadata(
        project,
        executable,
    ) is None


@pytest.mark.parametrize(
    "name",
    [
        "commondir",
        "config.worktree",
        "shallow",
        "index.lock",
        "HEAD.lock",
        "config.lock",
        "info/grafts",
        "info/attributes",
        "objects/info/alternates",
        "objects/info/http-alternates",
    ],
)
def test_unsupported_metadata(
    project,
    executable,
    name,
):
    path = project / ".git" / name

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    path.write_bytes(b"synthetic")

    with pytest.raises(MetadataError):
        verify_dispatch_metadata(
            project,
            executable,
        )


@pytest.mark.parametrize(
    "name",
    [
        "HEAD",
        "config",
        "objects",
        "refs",
    ],
)
def test_missing_required_metadata(
    project,
    executable,
    name,
):
    path = project / ".git" / name

    if path.is_dir():
        path.rmdir()
    else:
        path.unlink()

    with pytest.raises(MetadataError):
        verify_dispatch_metadata(
            project,
            executable,
        )


def test_empty_head(project, executable):
    (project / ".git" / "HEAD").write_bytes(b"")

    with pytest.raises(MetadataError):
        verify_dispatch_metadata(
            project,
            executable,
        )


def test_oversized_head(project, executable):
    (project / ".git" / "HEAD").write_bytes(
        b"A" * 4097
    )

    with pytest.raises(MetadataError):
        verify_dispatch_metadata(
            project,
            executable,
        )


# --------------------------------------------------
# PE inspection
# --------------------------------------------------

@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"invalid",
        b"MZ",
        b"MZ" + b"\x00" * 100,
        b"PE\x00\x00",
        b"\xff" * 1024,
    ],
)
def test_invalid_pe_binary(tmp_path, content):
    path = tmp_path / "git.exe"
    path.write_bytes(content)

    with pytest.raises(PEInspectionError):
        inspect_pe_imports(path)


def test_invalid_pe_signature(tmp_path):
    data = bytearray(512)

    data[:2] = b"MZ"
    struct.pack_into("<I", data, 60, 128)

    path = tmp_path / "git.exe"
    path.write_bytes(data)

    with pytest.raises(PEInspectionError):
        inspect_pe_imports(path)


def test_system_dll_replacement(executable):
    with pytest.raises(PEInspectionError):
        verify_dependency_graph(
            executable,
            {"kernel32.dll": "a" * 64},
        )


def test_relative_executable_rejected():
    with pytest.raises(PEInspectionError):
        verify_dependency_graph(
            Path("git.exe"),
            {"example.dll": "a" * 64},
        )


# --------------------------------------------------
# Additional redaction tests
# --------------------------------------------------

@pytest.mark.parametrize(
    "data",
    [
        b"OPENAI_API_KEY=synthetic123",
        b'{"password":"synthetic123"}',
        b"client_secret=synthetic123",
        b"Authorization: Basic synthetic123",
        b"Bearer synthetic123",
        b"connection_string=synthetic123",
        b"private_key=synthetic123",
        b"glpat-synthetic123",
        b"xoxb-synthetic123",
    ],
)
def test_extended_redaction(data):
    result = sanitize_output(data)

    assert "synthetic123" not in result


def test_complete_ansi_removal():
    result = sanitize_output(
        b"\x1b[31mHello\x1b[0m"
    )

    assert result == "Hello"


# --------------------------------------------------
# Execution dispatcher security
# --------------------------------------------------

def test_executor_initialization(engine):
    assert isinstance(engine, ExecutionEngine)


@pytest.mark.parametrize(
    "invalid",
    [None, True, 123, {}, [], "invalid"],
)
def test_invalid_permit_service(
    config,
    manifest,
    invalid,
):
    with pytest.raises(ExecutorError):
        ExecutionEngine(
            config,
            invalid,
            manifest,
        )


@pytest.mark.parametrize(
    "timeout",
    [-1, 0, 31, True, None, "10"],
)
def test_invalid_executor_timeout(
    config,
    service,
    manifest,
    timeout,
):
    with pytest.raises(ExecutorError):
        ExecutionEngine(
            config,
            service,
            manifest,
            timeout=timeout,
        )


def test_missing_permit(engine, action, context):
    result = engine.execute(
        action,
        context,
        None,
    )

    assert result.status == "INVALID_INPUT"
    assert result.exit_code is None


def test_invalid_action(engine, context, permit):
    result = engine.execute(
        None,
        context,
        permit,
    )

    assert result.status == "INVALID_INPUT"


def test_invalid_context(engine, action, permit):
    result = engine.execute(
        action,
        None,
        permit,
    )

    assert result.status == "INVALID_INPUT"


def test_tampered_permit(
    engine,
    action,
    context,
    permit,
):
    modified = permit.model_copy(
        update={"action_digest": "0" * 64}
    )

    result = engine.execute(
        action,
        context,
        modified,
    )

    assert result.status == "DENIED"
    assert result.exit_code is None


def test_tampered_operation(
    engine,
    action,
    context,
    permit,
):
    modified = action.model_copy(
        update={"operation": "unknown"}
    )

    result = engine.execute(
        modified,
        context,
        permit,
    )

    assert result.status == "DENIED"


def test_tampered_arguments(
    engine,
    action,
    context,
    permit,
):
    modified = action.model_copy(
        update={"arguments": ("status", "--short")}
    )

    result = engine.execute(
        modified,
        context,
        permit,
    )

    assert result.status == "DENIED"


def test_tampered_policy(
    engine,
    action,
    context,
    permit,
):
    modified = permit.model_copy(
        update={"policy_hash": "0" * 64}
    )

    result = engine.execute(
        action,
        context,
        modified,
    )

    assert result.status == "DENIED"


def test_no_process_on_denial(
    monkeypatch,
    engine,
    action,
    context,
    permit,
):
    launcher = Mock()

    monkeypatch.setattr(
        "codeguard.execution.executor.subprocess.Popen",
        launcher,
    )

    modified = permit.model_copy(
        update={"policy_hash": "0" * 64}
    )

    result = engine.execute(
        action,
        context,
        modified,
    )

    assert result.status == "DENIED"
    launcher.assert_not_called()


def test_synthetic_runtime_cannot_execute(
    monkeypatch,
    engine,
    action,
    context,
    permit,
):
    launcher = Mock()

    monkeypatch.setattr(
        "codeguard.execution.executor.subprocess.Popen",
        launcher,
    )

    result = engine.execute(
        action,
        context,
        permit,
    )

    assert result.status == "DENIED"
    assert result.exit_code is None

    launcher.assert_not_called()

# Final dispatch checks. These tests never start an unpinned system Git.
import os
from types import SimpleNamespace

from codeguard.execution import executor as dispatcher
from codeguard.execution import windows_launch
from codeguard.execution.integrity import IntegrityError
from codeguard.execution.runtime_guard import RuntimeChanged, RuntimeWatch, verify_checkout
from codeguard.security.permits import PermitError


@pytest.mark.parametrize("name", ["untrusted.dll", "x.local", "x.manifest", ".gitmodules", "child/.git"])
def test_reject_unsupported_checkout(project, executable, name):
    target = project / name
    target.parent.mkdir(exist_ok=True)
    target.touch()
    guard = SimpleNamespace(root=project, executable=executable, _open_protected=Mock())
    with pytest.raises(IntegrityError):
        verify_checkout(guard, time.monotonic_ns() + 5_000_000_000)


@pytest.mark.parametrize("signal", [0, 0xFFFFFFFF, 128])
def test_change_or_invalid_watch_rejected(signal):
    watch = object.__new__(RuntimeWatch)
    watch._handles = [123]
    watch._wait = Mock(return_value=signal)
    with pytest.raises(RuntimeChanged):
        watch.check()


def test_deadline_before_resume(monkeypatch):
    child = Mock()
    child.poll.return_value = None
    child.pid = 27
    api = Mock()
    api.OpenThread.return_value = 4
    api.GetProcessIdOfThread.return_value = 27
    monkeypatch.setattr(windows_launch, "_find_initial_thread", lambda *_: 1)
    with pytest.raises(windows_launch.LaunchTimeoutError):
        windows_launch._resume_initial_thread(api, child, 0, lambda: None)
    api.ResumeThread.assert_not_called()
    api.CloseHandle.assert_called_once_with(4)


@pytest.mark.parametrize("scenario", ["ok", "replay", "launch_error", "changed", "timeout"])
def test_dispatch_with_fake_windows_io(
    scenario, monkeypatch, engine, context, permit, action, service, project, executable
):
    # Real policy, registry, permit store, metadata checks and supervisor.
    # Substitute platform-specific handles, DLLs and child I/O only.
    from contextlib import nullcontext
    guard = SimpleNamespace(root=project, executable=executable, _open_protected=Mock())
    watch = Mock()
    monkeypatch.setattr(dispatcher, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(dispatcher, "DispatchIntegrity", lambda *_: nullcontext(guard))
    monkeypatch.setattr(dispatcher, "RuntimeWatch", lambda *_: watch)
    monkeypatch.setattr(dispatcher, "authorize_dependencies", Mock())
    monkeypatch.setattr(dispatcher, "WindowsJob", Mock())
    launch = Mock()
    monkeypatch.setattr(dispatcher, "subprocess", SimpleNamespace(
        Popen=launch, CREATE_NO_WINDOW=0x08000000, PIPE=-1, DEVNULL=-3,
        SubprocessError=subprocess.SubprocessError,
    ))
    child = FakeProcess()
    start = Mock(return_value=child)
    monkeypatch.setattr(dispatcher, "_start_contained_process", start)
    if scenario == "replay":
        service.consume_permit(permit, action, context)
    elif scenario == "changed":
        watch.check.side_effect = RuntimeChanged("fixture")
    elif scenario == "launch_error":
        launch.side_effect = OSError("fixture")
    elif scenario == "timeout":
        start.side_effect = windows_launch.LaunchTimeoutError("fixture")
    result = engine.execute(action, context, permit)
    assert result.status == {
        "ok": "SUCCESS", "replay": "DENIED", "launch_error": "FAILED",
        "changed": "INCONCLUSIVE", "timeout": "TIMEOUT",
    }[scenario]
    if scenario in ("replay", "changed"):
        launch.assert_not_called()
        return
    launch.assert_called_once()
    assert launch.call_args.args[0] == (str(executable), "status")
    kwargs = launch.call_args.kwargs
    assert kwargs["cwd"] == str(project)
    assert kwargs["shell"] is False
    assert kwargs["creationflags"] & windows_launch.CREATE_SUSPENDED
    assert kwargs["env"]["GIT_COMMON_DIR"] == str(project / ".git")
    with pytest.raises(PermitError):
        service.consume_permit(permit, action, context)


@pytest.mark.parametrize("argv", [("git", "status"), ("git", "branch", "--show-current")])
@pytest.mark.parametrize("cancel_startup", [False, True])
def test_windows_pinned_git_round_trip(project, argv, cancel_startup, monkeypatch):
    """Opt in with an isolated Git runtime and independently supplied test pins."""
    if os.name != "nt" or not os.environ.get("CODEGUARD_TEST_RUNTIME"):
        pytest.skip("Requires a dedicated Windows Git test runtime")
    root = Path(os.environ["CODEGUARD_TEST_RUNTIME"])
    assert root.is_absolute()
    pins = {
        item.name: hashlib.sha256(item.read_bytes()).hexdigest()
        for item in root.glob("*.dll")
        if not item.is_symlink() and item.stat().st_size <= 128 * 1024 * 1024
    }
    expected = os.environ["CODEGUARD_TEST_DLL_SHA256"]
    assert compute_dependency_digest(pins) == expected
    cfg = SafetyConfig(
        schema_version=1, policy_version="1.0.0", default_decision="DENY",
        allowed_operations=("git_status", "current_branch"),
        trusted_roots=(str(project),), trusted_git_executable=str(root / "git.exe"),
        trusted_git_sha256=os.environ["CODEGUARD_TEST_GIT_SHA256"],
        trusted_git_dependencies_sha256=expected, permit_ttl_seconds=30,
    )
    ctx = inspect_context(project)
    resolved = resolve(parse_supported_argv(argv, "windows_round_trip"), ctx)
    auth = PermitService(cfg)
    executor = ExecutionEngine(cfg, auth, pins)
    ticket = auth.issue_permit(resolved, ctx)
    def snapshot():
        return {str(p.relative_to(project)): p.read_bytes() if p.is_file() else None
                for p in project.rglob("*")}
    before = snapshot()
    if cancel_startup:
        # Force deadline expiry after real job assignment. Never resume the child.
        suspended = []
        def expire(api, process, deadline_ns, verify_inputs):
            suspended.append(process)
            raise windows_launch.LaunchTimeoutError("Synthetic deadline")
        monkeypatch.setattr(windows_launch, "_resume_initial_thread", expire)
        result = executor.execute(resolved, ctx, ticket)
        assert result.status == "TIMEOUT", (result.status, result.stderr)
        assert len(suspended) == 1 and suspended[0].poll() is not None
        assert before == snapshot()
        with pytest.raises(PermitError):
            auth.consume_permit(ticket, resolved, ctx)
        return
    result = executor.execute(resolved, ctx, ticket)
    assert result.status == "SUCCESS", (result.status, result.exit_code, result.stderr)
    assert result.exit_code == 0
    if argv[1] == "branch":
        assert result.stdout.strip() == "develop"
    else:
        assert "On branch develop" in result.stdout
    assert snapshot() == before
    with pytest.raises(PermitError):
        auth.consume_permit(ticket, resolved, ctx)
    assert executor.execute(resolved, ctx, ticket).status == "DENIED"
