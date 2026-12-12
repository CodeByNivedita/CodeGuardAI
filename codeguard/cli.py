from pathlib import Path
import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from codeguard import __version__
from codeguard.core.context import (ContextError,inspect_context,)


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
def main(ctx: typer.Context):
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
    """Initialize CodeGuard in the current project."""

    project_path = Path.cwd()
    config_path = project_path / ".codeguard"

    if config_path.is_symlink():
        console.print(
            "[red]Refusing to use a symbolic link.[/red]"
        )
        raise typer.Exit(code=1)

    if config_path.exists():

        if not config_path.is_dir():
            console.print(
                "[red]Configuration path is not a directory.[/red]"
            )
            raise typer.Exit(code=1)

        console.print(
            "[yellow]CodeGuard is already initialized.[/yellow]"
        )
        return

    config_path.mkdir(exist_ok=False)

    console.print(
        "[green]CodeGuard initialized successfully.[/green]"
    )

    console.print(f"Project: {project_path}")
    console.print(f"Configuration: {config_path}")

def safe_text(value: str) -> Text:
    """Render untrusted metadata without control characters."""

    sanitized = "".join(
        char if char.isprintable() else repr(char)[1:-1]
        for char in value
    )

    return Text(sanitized)


if __name__ == "__main__":
    app()
