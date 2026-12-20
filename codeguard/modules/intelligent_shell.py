"""Bounded terminal interface. Git and repair retain their own approval paths."""
import secrets
import sys
from time import monotonic

import typer

from codeguard.core.context import canonicalize_root
from codeguard.core.orchestrator import Outcome
from codeguard.modules.command_guard import CommandGuard
from codeguard.modules.smart_terminal import answer
from codeguard.modules.terminal_repair import route
from codeguard.security.inventory import identity

HELP = """Ask in English, Hindi or Hinglish. Bare requests are suggestions only.
  Where does this app start?
  project ka summary batao
  local imports: codeguard/cli.py
  आगे क्या जाँचूँ?
  ask Which branch am I on?
  ask गिट की स्थिति बताओ
  do mera git status dikhao
  ask Why might addition fail?
  ask show repository impact
  do fix two-file discount with retry
  do diagnose two-file discount
  do diagnose discount limit
  do discount limit ka bug diagnose karo aur verified fix dikhao
  do diagnose addition
  do addition ka bug diagnose karo aur verified fix dikhao
  do जोड़ का सत्यापित सुधार लागू करो
  Repair proposals need --cloud. Applying needs a separate review.
  help | exit | quit
Repository advice is local. Git requests require --cloud and may cost money."""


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
    end = monotonic() + (settings.session_seconds if settings is not None else 600)
    guard = CommandGuard(settings) if settings is not None else None
    try:
        root = canonicalize_root(controller.root)
        expected = identity(root)
    except (OSError, ValueError):
        root, expected = controller.root, (-1, -1)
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

    def review(preview):
        nonlocal malformed
        if not interactive() or monotonic() >= end or identity(root) != expected:
            return False
        typer.echo(preview)
        token = secrets.token_hex(4)
        try:
            reply = _line(f"Type {token} for this step only (Enter cancels): ", interactive)
        except ValueError:
            malformed = True  # Never process a truncated suffix as another request.
            return False
        except EOFError:
            return False
        return (reply == token and interactive() and monotonic() < end
                and identity(root) == expected)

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
                    typer.echo("Provide a request.")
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
        malformed = False
        try:
            repair = route(text, verb == "do", root, expected, controller, guard, review, typer.echo)
        except (Exception, KeyboardInterrupt):
            repair = Outcome("INCONCLUSIVE", reason="Repair stopped. Inspect audit and pending patches.")
        if repair is not None:
            display(repair)
            if malformed:
                return 2
            continue
        if verb == "do":
            outcome = (guard.do(text, controller, confirm=confirm) if guard else
                       Outcome("DENIED", reason="Git requests require --cloud."))
        else:
            outcome = answer(text, root, expected, explicit=guard is None)
            if outcome is None:
                outcome = guard.ask(text)
        if monotonic() >= end:
            break
        display(outcome)
        if outcome.status not in {"SUCCESS", "INVALID_INPUT", "DENIED", "APPROVAL_DECLINED"}:
            return outcome.exit_code
    typer.echo("Shell session limit reached.")
    return 5
