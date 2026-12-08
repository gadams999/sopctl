"""The ``sopctl`` Typer app (T014; contracts/cli.md § Global options).

The app owns the global options (``--project``, ``--json``, ``--yes``,
``--confirm-destroy NAME``, ``-v/--verbose``, ``--no-color``), the
confirmation callback driven by those flags, command registration from
``sopctl.cli.commands/`` and top-level error handling: sopctl errors map to
their exit codes and SIGINT exits 130 (FR-034).

The app only renders and routes: every operation is one call into
``sopctl.core.ops`` with an :class:`~sopctl.core.events.EventSink` and a
:class:`~sopctl.core.events.Confirm` (Constitution VIII).
"""

from __future__ import annotations

import importlib
import pkgutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

import typer

from sopctl.cli.render import Renderer, RenderOptions
from sopctl.core.errors import Interrupted, SafetyRefusal, SopctlError

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Opinionated control plane for self-deployed Soperator clusters.",
)


class FlagConfirm:
    """The :class:`~sopctl.core.events.Confirm` driven by the global flags.

    ``--yes`` answers y/N questions without a prompt. Destroying
    confirmations need ``--confirm-destroy NAME`` with ``NAME`` equal to the
    project name. A needed confirmation without a TTY and without the flag
    exits 3 instead of waiting (contracts/cli.md § Global options); ``--json``
    turns prompts off the same way.
    """

    def __init__(
        self,
        renderer: Renderer,
        *,
        yes: bool = False,
        confirm_destroy: str | None = None,
        json_mode: bool = False,
        stdin: TextIO | None = None,
    ) -> None:
        self._renderer = renderer
        self._yes = yes
        self._confirm_destroy = confirm_destroy
        self._json = json_mode
        self._stdin = stdin

    def _tty(self) -> bool:
        stream = self._stdin if self._stdin is not None else sys.stdin
        return bool(getattr(stream, "isatty", lambda: False)())

    def _refuse(self, hint: str) -> SafetyRefusal:
        return SafetyRefusal(f"confirmation required; {hint}")

    def yes_no(self, prompt: str) -> bool:
        if self._yes:
            return True
        if self._json or not self._tty():
            raise self._refuse("re-run on a terminal or pass --yes")
        return self._renderer.prompt_yes_no(prompt)

    def typed_name(self, prompt: str, expected: str) -> bool:
        if self._confirm_destroy == expected:
            return True
        if self._json or not self._tty():
            raise self._refuse(f"re-run on a terminal or pass --confirm-destroy {expected}")
        if not self._renderer.prompt_typed_name(prompt, expected):
            raise SafetyRefusal(f"confirmation failed: the name does not match {expected}")
        return True


@dataclass
class CliState:
    """The global options of one CLI invocation (contracts/cli.md)."""

    project: Path | None = None
    json: bool = False
    yes: bool = False
    confirm_destroy: str | None = None
    verbose: bool = False
    no_color: bool = False

    def renderer(self) -> Renderer:
        return Renderer(
            RenderOptions(json=self.json, no_color=self.no_color),
            stdout=sys.stdout,
            stderr=sys.stderr,
        )

    def confirm(self, stdin: TextIO | None = None) -> FlagConfirm:
        return FlagConfirm(
            self.renderer(),
            yes=self.yes,
            confirm_destroy=self.confirm_destroy,
            json_mode=self.json,
            stdin=stdin,
        )


_STATE: CliState | None = None


@app.callback()
def global_options(
    ctx: typer.Context,
    project: Path | None = typer.Option(
        None, "--project", envvar="SOPCTL_PROJECT", help="Workspace holding sopctl.yaml."
    ),
    json_output: bool = typer.Option(
        False, "--json", help="Machine-readable output (one JSON object / NDJSON events)."
    ),
    yes: bool = typer.Option(
        False, "--yes", help="Confirm non-destructive changes without a prompt."
    ),
    confirm_destroy: str | None = typer.Option(
        None,
        "--confirm-destroy",
        help="Confirm destroying stateful resources; must equal the project name.",
    ),
    verbose: bool = typer.Option(
        False, "-v", "--verbose", help="Show the subprocess commands that run."
    ),
    no_color: bool = typer.Option(False, "--no-color", help="Plain output."),
) -> None:
    global _STATE
    _STATE = CliState(
        project=project,
        json=json_output,
        yes=yes,
        confirm_destroy=confirm_destroy,
        verbose=verbose,
        no_color=no_color,
    )
    ctx.obj = _STATE


def _register_commands() -> None:
    """Register every command module in ``sopctl.cli.commands``.

    Each module exposes ``register(app)``; stories add their command modules
    and they are picked up automatically.
    """
    package = importlib.import_module("sopctl.cli.commands")
    for info in pkgutil.iter_modules(package.__path__):
        module = importlib.import_module(f"{package.__name__}.{info.name}")
        register = getattr(module, "register", None)
        if callable(register):
            register(app)


_register_commands()


def _report(error: BaseException) -> int:
    """Render an error through the active renderer and return the exit code."""
    if _STATE is not None:
        return _STATE.renderer().fail(error)
    print(f"error: {error}", file=sys.stderr)
    from sopctl.cli.render import render_exit_code

    return render_exit_code(error)


def main(argv: list[str] | None = None) -> int:
    """Entry point: ``sopctl`` / ``python -m sopctl`` (FR-034)."""
    global _STATE
    _STATE = None
    try:
        app(argv)
    except SopctlError as error:
        return _report(error)
    except KeyboardInterrupt:
        return _report(Interrupted("interrupted"))
    except Exception as error:  # unexpected failure: exit 1
        return _report(error)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
