from pathlib import Path
from typing import get_args
import typer
from codeguard.core.orchestrator import Orchestrator
from codeguard.storage.models import Session
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.console import Console
from codeguard import __version__
from codeguard.core.context import ContextError, canonicalize_root, inspect_context
from codeguard.storage import HistoryStore


app = typer.Typer(
    name="codeguard",
    help="Safety-first autonomous developer automation engine.",
    no_args_is_help=False,
    add_completion=False,
)

console = Console()


def show_banner():
    console.print(
        Panel(
            "[bold green]CODEGUARD AI[/bold green]\n"
            "Autonomous Developer Automation Engine\n\n"
            "[cyan]You Describe. It Executes. Safety Verifies.[/cyan]\n\n"
            f"Version: {__version__}",
            border_style="green",
            expand=False,
        )
    )


@app.callback(invoke_without_command=True)
def main(ctx: typer.Context, show_version: bool = typer.Option(False, "--version")):
    if show_version:
        version()
        raise typer.Exit()
    if ctx.invoked_subcommand is None:
        show_banner()

        console.print(
            "\nUse [bold cyan]codeguard --help[/bold cyan] "
            "to view available commands."
        )


@app.command()
def version():
    """Display CodeGuard version."""

    console.print(f"CodeGuard AI v{__version__}")


@app.command()
def doctor():
    """Check the development environment."""

    show_banner()

    try:
        context = inspect_context(Path.cwd())

    except ContextError as exc:
        console.print(
            safe_text(f"Context inspection failed: {exc}"), style="red"
        )
        raise typer.Exit(code=1) from exc

    table = Table(
        title="Development Environment",
        border_style="cyan",
    )

    table.add_column("Component", style="cyan")
    table.add_column("Details")
    table.add_column("Status")

    table.add_row(
        "Operating System",
        safe_text(context.os),
        "[green]Detected[/green]",
    )

    table.add_row(
        "OS Version",
        safe_text(context.os_version),
        "[green]Detected[/green]",
    )

    table.add_row(
        "Python",
        safe_text(context.python_version),
        "[green]Available[/green]",
    )

    table.add_row(
        "Architecture",
        safe_text(context.architecture),
        "[green]Detected[/green]",
    )

    table.add_row(
        "Project Directory",
        safe_text(context.canonical_root),
        "[green]Detected[/green]",
    )

    table.add_row(
        "Project ID",
        safe_text(context.project_id),
        "[green]Generated[/green]",
    )

    table.add_row(
        "Shell",
        safe_text(context.shell),
        (
            "[yellow]Unverified[/yellow]"
            if context.shell == "unknown"
            else "[green]Detected[/green]"
        ),
    )

    table.add_row(
        "Project Language",
        safe_text(context.language),
        (
            "[yellow]Unknown[/yellow]"
            if context.language == "unknown"
            else "[green]Inferred[/green]"
        ),
    )

    table.add_row(
        "Project Manifests",
        safe_text(", ".join(context.manifests) or "None"),
        (
            "[green]Detected[/green]"
            if context.manifests
            else "[yellow]Not detected[/yellow]"
        ),
    )

    table.add_row(
        "Git Repository",
        safe_text(context.git.repository_status),
        (
            "[green]Marker detected[/green]"
            if context.git.repository_status == "detected"
            else "[yellow]Unverified[/yellow]"
        ),
    )

    table.add_row(
        "Git Branch",
        safe_text(context.git.branch or "Unknown"),
        "[yellow]Unverified[/yellow]",
    )

    table.add_row(
        "Git Working Tree",
        "Unknown",
        "[yellow]Unverified[/yellow]",
    )

    for tool in context.available_tools:
        table.add_row(
            tool.name,
            safe_text(tool.path or "Not found"),
            (
                "[green]Available[/green]"
                if tool.available
                else "[yellow]Unavailable[/yellow]"
            ),
        )

    console.print(table)

    console.print(
        "\n[yellow]Tool discovery does not establish "
        "executable trust.[/yellow]"
    )

    console.print(
        "[yellow]Arbitrary project execution remains "
        "disabled.[/yellow]"
    )


@app.command()
def init():
    """Register the local project marker and prepare private history without granting trust."""
    try:
        root = canonicalize_root(Path.cwd())
        marker = root / ".codeguard"
        try:
            marker.lstat()
        except FileNotFoundError:
            existing = False
        else:
            existing = True
            if canonicalize_root(marker) != marker:
                raise ContextError("Invalid project marker")

        HistoryStore(root).migrate(prune=False)
        if not existing:
            marker.mkdir(mode=0o700)
    except (OSError, ValueError, RuntimeError):
        typer.echo("Initialization failed. Check project marker and private history.", err=True)
        raise typer.Exit(code=1) from None

    if existing:
        typer.echo("CodeGuard is already initialized. Private history ready.")
    else:
        typer.echo("CodeGuard initialized successfully.")
    console.print(safe_text(f"Project: {root}"))
    console.print(safe_text(f"Configuration: {marker}"))


def safe_text(value: str) -> Text:
    """Render untrusted metadata without control characters."""

    sanitized = "".join(
        char if char.isprintable() else repr(char)[1:-1]
        for char in value
    )

    return Text(sanitized)



@app.command()
def run(argv: list[str] = typer.Argument(None)):
    """Run an exact supported Git template after --."""
    try:
        outcome = Orchestrator(Path.cwd()).run_action(argv)
    except (Exception, KeyboardInterrupt):
        typer.echo("Project or controller unavailable.", err=True)
        raise typer.Exit(1)
    _show_outcome(outcome)


def _print_outcome(outcome):
    typer.echo(f"{outcome.status} {outcome.reason}  session={outcome.session_id or '-'}")
    if outcome.stdout:
        typer.echo(outcome.stdout)
    if outcome.stderr:
        typer.echo(outcome.stderr, err=True)


def _show_outcome(outcome):
    _print_outcome(outcome)
    raise typer.Exit(outcome.exit_code)


@app.command()
def policy():
    """Inspect Phase 1 policy without executing Git."""
    typer.echo("Default DENY | read-only Git | runtime checks required at dispatch")
    try:
        decisions = Orchestrator(Path.cwd()).policy()
    except (Exception, KeyboardInterrupt):
        typer.echo("DENY both templates: trusted runtime or project unavailable.", err=True)
        raise typer.Exit(1)
    for command, (decision, rule) in decisions.items():
        typer.echo(f"{command}  {decision}  {rule}")


@app.command()
def history(status: str = typer.Option(None), limit: int = typer.Option(20, min=1, max=200),
            offset: int = typer.Option(0, min=0, max=1000000)):
    """List private audit records for this project."""
    if status is not None and status not in get_args(Session.model_fields["status"].annotation):
        typer.echo("Invalid session status.", err=True)
        raise typer.Exit(2)
    try:
        rows = Orchestrator(Path.cwd()).history(status=status, limit=limit, offset=offset)
    except (Exception, KeyboardInterrupt):
        typer.echo("History unavailable or not initialized.", err=True)
        raise typer.Exit(1)
    if not rows:
        typer.echo("No matching sessions.")
    for session, events in rows:
        typer.echo(f"{session.session_id}  {session.status}")
        for event in events:
            if event.kind == "POLICY":
                typer.echo(f"  {event.operation}  {event.decision}  {event.rule_id}")
            elif event.kind == "RESULT":
                typer.echo(f"  {event.status}  process={event.exit_code}  {event.duration_ms} ms")
            elif event.usage:
                usage = event.usage
                typer.echo(f"  tokens={usage.input_tokens}/{usage.output_tokens} "
                           f"cost_usd_micros={usage.cost_usd_micros}")


def _interactive():
    import sys
    return sys.stdin.isatty() and sys.stdout.isatty()


def _confirm_plan(preview):
    typer.echo(preview)
    if not _interactive():
        typer.echo("Interactive terminal required for confirmation.")
        return False
    return typer.confirm("Request execution subject to policy?", default=False)


def _cloud_settings(cloud):
    import os
    from codeguard.llm import Settings

    if not cloud:
        typer.echo("Cloud disabled. Use --cloud to send filtered request text to OpenAI.")
        raise typer.Exit(3)
    try:
        settings = Settings(cloud=True, model=os.environ["CODEGUARD_LLM_MODEL"],
                            input_rate=int(os.environ["CODEGUARD_LLM_INPUT_RATE"]),
                            output_rate=int(os.environ["CODEGUARD_LLM_OUTPUT_RATE"]))
    except (KeyError, ValueError, OverflowError):
        typer.echo("Invalid model or pricing. See docs/COMMAND_GUARD.md.", err=True)
        raise typer.Exit(2)
    typer.echo("Cloud enabled: filtered request text may be sent to OpenAI.")
    return settings


def _command_guard(text, cloud, execute):
    from codeguard.modules.command_guard import CommandGuard

    if not execute:
        from codeguard.modules.smart_terminal import answer

        result = answer(text, Path.cwd())
        if result is not None:
            _show_outcome(result)
            return
    settings = _cloud_settings(cloud)
    try:
        guard = CommandGuard(settings)
        if execute:
            outcome = guard.do(text, Orchestrator(Path.cwd()), confirm=_confirm_plan)
        else:
            outcome = guard.ask(text)
    except (Exception, KeyboardInterrupt):
        typer.echo("Controller unavailable. Check history before retrying.", err=True)
        raise typer.Exit(1)
    _show_outcome(outcome)


@app.command()
def ask(text: str, cloud: bool = typer.Option(False, "--cloud", help="Send filtered text to OpenAI.")):
    """Show local repository evidence or suggest a read-only Git command."""
    _command_guard(text, cloud, False)


@app.command()
def do(text: str, cloud: bool = typer.Option(False, "--cloud", help="Send filtered text to OpenAI.")):
    """Preview one read-only Git command and request confirmation."""
    _command_guard(text, cloud, True)


@app.command()
def shell(cloud: bool = typer.Option(False, "--cloud", help="Send filtered text to OpenAI.")):
    """Start Smart Terminal. Bare requests provide advice without execution."""
    from codeguard.modules.intelligent_shell import interact

    try:
        settings = _cloud_settings(cloud) if cloud else None
    except typer.Exit:
        typer.echo("Cloud unavailable. Continuing with local requests only.")
        settings = None
    if not _interactive():
        typer.echo("Interactive terminal required.", err=True)
        raise typer.Exit(3)
    try:
        code = interact(settings, Orchestrator(Path.cwd()), _interactive, _print_outcome)
    except (Exception, KeyboardInterrupt):
        typer.echo("Shell stopped. Check history before retrying.", err=True)
        code = 1
    raise typer.Exit(code)


@app.command("sandbox-snapshot")
def sandbox_snapshot():
    """Review and compile a bounded Python snapshot in local Docker."""
    from codeguard.modules.sandbox_snapshot import run_snapshot

    _show_outcome(run_snapshot(Orchestrator(Path.cwd()), confirm=_confirm_plan))


@app.command("linked-local")
def linked_local(apply: bool = False):
    """Review a local integer-rule proposal with real TestGuard. Never calls a model."""
    from codeguard.modules import coordinated, testguard
    from codeguard.modules.unified_agent import approve
    from codeguard.verification.session_summary import summary, render
    if not _interactive():
        raise typer.Exit(3)
    controller = Orchestrator(Path.cwd())
    typer.echo("Local rules | real Docker | no AI call | LIVE PUBLICATION BLOCKED")
    result = coordinated.run(controller, testguard.identity(controller.root), "Hinglish",
                             "apply" if apply else "proposal", None, approve, typer.echo,
                             linked=True, local_rules=True)
    typer.echo(result.status + " " + result.reason)
    if result.status != "SUCCESS":
        raise typer.Exit(result.exit_code or 1)
    report = summary(controller, result.session_id)
    typer.echo(render(report))
    if report["proof"] != "MATCH" or report["kind"] != ("APPLIED" if apply else "PROPOSAL"):
        raise typer.Exit(1)


@app.command("repair-plan")
def repair_plan(test: str = "", line: int = 0, snapshot: str = ""):
    """Map methods, or locate a reported pytest assertion with --test and optional --line."""
    import json
    from codeguard.modules.method_plan import inspect
    try:
        report = inspect(Path.cwd(), test, line, snapshot)
    except Exception:
        typer.echo("Check snapshot, Python layout, exact test ID and unique assertion line.", err=True)
        raise typer.Exit(1)
    typer.echo(json.dumps(report, indent=2, ensure_ascii=True))
    if report.get("plan", {}).get("status") == "INCONCLUSIVE":
        raise typer.Exit(2)


@app.command("repo-map")
def repository_map():
    """Read local Python structure and static test associations without running project code."""
    import json
    from codeguard.modules.advanced import repository_map as analyze
    try:
        typer.echo(json.dumps(analyze(Path.cwd()), indent=2, ensure_ascii=True))
    except Exception:
        typer.echo("Incomplete, changed or unsupported Python snapshot.", err=True)
        raise typer.Exit(1)


@app.command("generate-test")
def generate_test(target: str, cloud: bool = False, linked: bool = False):
    """Preview one extra integer test for module.py::function using a passing suite."""
    from codeguard.llm import Planner
    from codeguard.modules.generated_checks import propose
    from codeguard.modules.unified_agent import approve
    if not cloud or not _interactive():
        typer.echo("Interactive --cloud and separate approvals required.", err=True)
        raise typer.Exit(3)
    _show_outcome(propose(Orchestrator(Path.cwd()), target, Planner(_cloud_settings(True)),
                          approve, linked=linked))


@app.command("agent")
def unified_agent(request: str, cloud: bool = False, apply: bool = False):
    """One local Ask or explicit supervised Do repair on a supported fixture."""
    from codeguard.modules.command_guard import CommandGuard
    from codeguard.modules.unified_agent import run
    from codeguard.verification.session_summary import render, summary

    def guard():
        return CommandGuard(_cloud_settings(True))

    if request.strip().lower().split(maxsplit=1)[:1] == ["do"] and not _interactive():
        typer.echo("Interactive terminal required for Do.")
        raise typer.Exit(3)
    controller = Orchestrator(Path.cwd())
    stage, result = run(controller, request, cloud=cloud, apply=apply,
                        guard_factory=guard, progress=typer.echo)
    typer.echo("Agent | " + stage + " | LIVE PUBLICATION BLOCKED")
    if stage == "ask" or not result.session_id:
        _show_outcome(result)
    typer.echo(result.status + " " + result.reason)
    report = summary(controller, result.session_id)
    typer.echo(render(report))
    if _interactive():
        typer.echo("Private local session " + result.session_id)
        if stage == "proposal" and result.status == "SUCCESS" and report["kind"] == "PROPOSAL":
            for line in result.stdout.splitlines():
                if line.startswith(("+", "-", "@@")) and line.isprintable():
                    typer.echo(line)
    if result.status == "SUCCESS" and stage in ("proposal", "apply"):
        if report["proof"] != "MATCH" or report["kind"] != {"proposal": "PROPOSAL", "apply": "APPLIED"}[stage]:
            raise typer.Exit(1)
    raise typer.Exit(result.exit_code)


@app.command("agent-report")
def agent_report(session_id: str, as_json: bool = typer.Option(False, "--json")):
    """Read historical session and ProofGuard status without rerunning work."""
    import json
    from codeguard.verification.session_summary import render, summary

    report = summary(Orchestrator(Path.cwd()), session_id)
    typer.echo(json.dumps(report, sort_keys=True) if as_json else render(report))
    raise typer.Exit(0 if report["proof"] == "MATCH" else 1)


@app.command("proof-report")
def proof_report(session_id: str):
    """Check local repair evidence without running tests or requesting approval."""
    from codeguard.verification.evidence import verify

    _show_outcome(verify(Orchestrator(Path.cwd()), session_id))


@app.command("discover-repair")
def discover_repair(goal: str, language: str = "English", cloud: bool = False, apply: bool = False):
    """Diagnose a reviewed fixture. Use --cloud for proposals and --apply for separate review."""
    from codeguard.llm import Planner
    from codeguard.modules.discovery import discover

    if apply and not cloud:
        raise typer.BadParameter("--apply requires --cloud and separate approval")
    planner = Planner(_cloud_settings(True)) if cloud else None
    _show_outcome(discover(Orchestrator(Path.cwd()), goal, language, planner=planner,
                           confirm=_confirm_plan, apply=apply, progress=typer.echo))


@app.command("recovery-agent")
def recovery_agent(file: str, target: str, line: int, protect: str, goal: str,
                   language: str = "English", cloud: bool = False, apply: bool = False):
    """Review a Python behavior repair on a disposable TestGuard fixture."""
    from codeguard.llm import Planner
    from codeguard.modules.recovery import recover

    planner = Planner(_cloud_settings(cloud))
    _show_outcome(recover(Orchestrator(Path.cwd()), planner, file, target, line,
                          protect, goal, language, confirm=_confirm_plan, apply=apply))


@app.command("patch-recover")
def patch_recover():
    """Inspect an interrupted patch and optionally restore the exact backup."""
    from codeguard.modules.safe_patch import resume
    _show_outcome(resume(Orchestrator(Path.cwd()), _confirm_plan))


@app.command("test-guard")
def test_guard(target: str, line: int, protect: str = ""):
    """Approve pytest for a disposable project. PROTECT is a comma-separated list."""
    from codeguard.modules.testguard import baseline

    _show_outcome(baseline(Orchestrator(Path.cwd()), target, line, protect,
                           confirm=_confirm_plan))


@app.command("candidate-check")
def candidate_check(branch: str = typer.Option(..., "--branch"),
                    checks: str = typer.Option(..., "--checks"), language: str = "English",
                    session_id: str = typer.Option(None, "--session-id")):
    """Verify committed Python tests or recheck a local receipt with --session-id."""
    from codeguard.verification.candidate import run
    if session_id == "":
        raise typer.Exit(2)
    _show_outcome(run(Orchestrator(Path.cwd()), branch, checks, language,
                      confirm=_confirm_plan, sid=session_id or ""))


@app.command("scan")
def scan(branch: str = typer.Option(..., "--branch")):
    """Check the index and local outgoing history against approved origin."""
    from codeguard.modules.pushguard import report
    ok, text = report(Path.cwd(), branch)
    typer.echo(text)
    if not ok:
        raise typer.Exit(3)


@app.command("push")
def push(branch: str = typer.Option(..., "--branch"), dry_run: bool = False,
         language: str = "English", session_id: str = ""):
    """Local release preview only. Publication is disabled."""
    if not dry_run:
        typer.echo("BLOCKED | Only --dry-run is supported.")
        raise typer.Exit(3)
    from codeguard.modules.pushguard import report
    _, text = report(Path.cwd(), branch, preview=True, language=language, sid=session_id)
    typer.echo(text)
    raise typer.Exit(3)


if __name__ == "__main__":
    app()
