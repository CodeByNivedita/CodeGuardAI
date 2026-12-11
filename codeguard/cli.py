import platform
import shutil
from pathlib import Path

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from codeguard import __version__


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

    table = Table(
        title="Development Environment",
        border_style="cyan",
    )

    table.add_column("Component", style="cyan")
    table.add_column("Details")
    table.add_column("Status")

    table.add_row(
        "Operating System",
        platform.system(),
        "[green]Detected[/green]",
    )

    table.add_row(
        "OS Version",
        platform.release(),
        "[green]Detected[/green]",
    )

    table.add_row(
        "Python",
        platform.python_version(),
        "[green]Available[/green]",
    )

    table.add_row(
        "Architecture",
        platform.machine(),
        "[green]Detected[/green]",
    )

    table.add_row(
        "Project Directory",
        str(Path.cwd()),
        "[green]Detected[/green]",
    )

    for tool in ["git", "docker", "node", "npm"]:
        tool_path = shutil.which(tool)

        if tool_path:
            table.add_row(
                tool,
                tool_path,
                "[green]Available[/green]",
            )
        else:
            table.add_row(
                tool,
                "Not found",
                "[yellow]Unavailable[/yellow]",
            )

    console.print(table)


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


if __name__ == "__main__":
    app()
