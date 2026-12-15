"""Bounded terminal interface. CommandGuard owns all planning and dispatch."""
import secrets
import sys
from time import monotonic

import typer

from codeguard.modules.command_guard import CommandGuard

HELP = """Ask in English, Hindi or Hinglish. Bare requests are suggestions only.
  ask Which branch am I on?
  ask गिट की स्थिति बताओ
  do mera git status dikhao
  help | exit | quit
Only Git status and current branch. Avoid sensitive text. Cloud calls may cost money."""


def _line(prompt, interactive):
    # Avoid readline history and never parse a truncated suffix as a new turn.
    if not interactive():
        raise PermissionError
    typer.echo(prompt, nl=False)
    line = sys.stdin.readline(263)
    if not line:
        raise EOFError
    if not line.endswith("\n") or not line[:-1].isprintable():
        raise ValueError
    return line[:-1]


def interact(settings, controller, interactive, display):
    end = monotonic() + settings.session_seconds
    guard = CommandGuard(settings)
    typer.echo(HELP)

    def confirm(preview):
        typer.echo(preview)
        # A pasted request followed by a generic 'yes' cannot authorize a plan.
        code = secrets.token_hex(3)
        try:
            answer = _line(f"Type {code} to request policy review (Enter cancels): ", interactive)
        except EOFError:
            raise KeyboardInterrupt from None
        return answer == code and interactive()

    for _ in range(100):
        if monotonic() >= end:
            break
        try:
            line = _line("codeguard> ", interactive)
        except EOFError:
            return 0
        except KeyboardInterrupt:
            typer.echo("Interrupted.")
            return 130
        except ValueError:
            typer.echo("Invalid or oversized input. Shell stopped.")
            return 2
        if monotonic() >= end:
            break
        parts = line.strip().split(maxsplit=1)
        if not parts:
            continue
        verb = parts[0].lower()
        if verb in {"exit", "quit", "help", "ask", "do"}:
            if verb in {"ask", "do"}:
                if len(parts) != 2:
                    typer.echo("Provide a Git request.")
                    continue
                text = parts[1]
            elif len(parts) != 1:
                typer.echo("Unexpected arguments.")
                continue
            elif verb == "help":
                typer.echo(HELP)
                continue
            else:
                return 0
        else:
            text = line.strip()
        if verb == "do":
            outcome = guard.do(text, controller, confirm=confirm)
        else:
            outcome = guard.ask(text)
        display(outcome)
        if outcome.status not in {"SUCCESS", "INVALID_INPUT", "DENIED", "APPROVAL_DECLINED"}:
            return outcome.exit_code
    typer.echo("Shell session limit reached.")
    return 5
