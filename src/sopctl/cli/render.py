"""CLI rendering: human output, JSON envelopes and exit codes (T013).

The CLI only renders (Constitution VIII); every decision comes from
``sopctl.core``. This module implements the output side of
contracts/cli.md § Output:

- **Human** (default): concise text and tables on stdout; progress and
  prompts on stderr. Colour is disabled by ``--json``, ``--no-color`` or a
  non-TTY stdout.
- **``--json``, one-shot**: exactly one ``sopctl.result/v1`` object on
  stdout.
- **``--json``, streaming**: NDJSON ``sopctl.event/v1`` events on stdout,
  the last line always a ``result`` event shaped like the one-shot object.

Every string emitted passes through the process-wide Redactor (FR-035), and
sopctl exceptions map to their exit codes via
:func:`sopctl.core.errors.exit_code_for` (FR-034).
"""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, TextIO

from pydantic import BaseModel
from rich.console import Console
from rich.markup import escape
from rich.table import Table
from rich.text import Text

from sopctl import __version__
from sopctl.core.errors import EXIT_OPERATION_FAILED, SopctlError, exit_code_for
from sopctl.core.redact import MASK, get_redactor

_SECRET_KEYS = frozenset({"token", "secret"})
"""JSON field names whose string values are masked wholesale (FR-035).

The Redactor's ``"token"``/``"secret"`` pattern needs the whole ``key: value``
on one line; :func:`redact_json` walks structures key by key, so it masks
these keys directly.
"""

RESULT_SCHEMA = "sopctl.result/v1"
EVENT_SCHEMA = "sopctl.event/v1"


def redact_json(value: Any) -> Any:
    """Deep-copy ``value``, masking every string through the Redactor.

    Pydantic models are dumped first (``mode="json"``), so enums and nested
    models are handled; the dump already redacts ``CheckResult.details``,
    and masking twice is harmless.
    """
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    if isinstance(value, str):
        return get_redactor().mask_line(value)
    if isinstance(value, dict):
        return {
            key: (MASK if key in _SECRET_KEYS and isinstance(item, str) else redact_json(item))
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact_json(item) for item in value]
    return value


def _timestamp() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def event(event_type: str, **fields: Any) -> dict[str, Any]:
    """One ``sopctl.event/v1`` event, redacted, with a UTC timestamp."""
    return {
        "schema": EVENT_SCHEMA,
        "ts": _timestamp(),
        "type": event_type,
        **redact_json(fields),
    }


def result_envelope(
    command: str,
    ok: bool,
    *,
    result: Any = None,
    errors: list[dict[str, Any]] | None = None,
    project: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The one-shot ``sopctl.result/v1`` object (contracts/cli.md § Output)."""
    return {
        "schema": RESULT_SCHEMA,
        "command": command,
        "ok": ok,
        "sopctl_version": __version__,
        "project": redact_json(project),
        "result": redact_json(result),
        "errors": redact_json(errors or []),
    }


def error_entry(error: BaseException) -> dict[str, Any]:
    """One ``errors[]`` entry: stable code, redacted message, field path."""
    return {
        "code": error.code if isinstance(error, SopctlError) else "unexpected_error",
        "message": get_redactor().mask_line(str(error)),
        "field": getattr(error, "field", None),
    }


def render_exit_code(error: BaseException) -> int:
    """Exit code for an exception: sopctl errors map to their code (FR-034).

    Anything else is an unexpected failure: exit 1.
    """
    try:
        return exit_code_for(error)
    except TypeError:
        return EXIT_OPERATION_FAILED


@dataclass(frozen=True)
class RenderOptions:
    """Global rendering flags (contracts/cli.md § Global options)."""

    json: bool = False
    no_color: bool = False


def _is_tty(stream: TextIO | None) -> bool:
    return bool(stream is not None and getattr(stream, "isatty", lambda: False)())


class Renderer:
    """The CLI's rendering facade.

    Owns the human consoles (stdout and stderr) and produces the JSON
    output: :meth:`sink` for streaming commands, :meth:`finish` for
    one-shot results, :meth:`fail` for exceptions.
    """

    def __init__(
        self,
        options: RenderOptions | None = None,
        *,
        stdout: TextIO | None = None,
        stderr: TextIO | None = None,
    ) -> None:
        self.options = options or RenderOptions()
        self._stdout = stdout if stdout is not None else sys.stdout
        self._stderr = stderr if stderr is not None else sys.stderr
        # Colour is disabled by --json, --no-color or a non-TTY stdout.
        colour = not self.options.json and not self.options.no_color and _is_tty(self._stdout)
        self.out = Console(file=self._stdout, no_color=not colour, force_terminal=colour)
        # Progress and prompts live on stderr; colour follows the same rule.
        self.err = Console(
            file=self._stderr,
            no_color=not colour,
            force_terminal=colour and _is_tty(self._stderr),
        )

    # -- human output ---------------------------------------------------

    def print(self, text: str = "", *, end: str = "\n") -> None:
        """One redacted line of human output on stdout (no rich markup)."""
        self.out.print(Text(get_redactor().mask_line(text), end=""), end=end)

    def table(self, columns: Sequence[str], rows: Sequence[Sequence[Any]]) -> None:
        """A human table on stdout; every cell passes the Redactor."""
        table = Table(box=None, pad_edge=False, header_style="bold")
        for column in columns:
            table.add_column(escape(str(column)))
        for row in rows:
            table.add_row(*(escape(get_redactor().mask_line(str(cell))) for cell in row))
        self.out.print(table)

    # -- prompts (on stderr) ----------------------------------------------

    def prompt_yes_no(self, prompt: str) -> bool:
        """Ask a y/N question on stderr; ``n`` is the default."""
        from rich.prompt import Prompt

        answer = Prompt.ask(
            get_redactor().mask_line(prompt),
            choices=["y", "n"],
            default="n",
            console=self.err,
        )
        return answer.lower() == "y"

    def prompt_typed_name(self, prompt: str, expected: str) -> bool:
        """Ask for the project name on stderr; true only on an exact match."""
        from rich.prompt import Prompt

        answer = Prompt.ask(get_redactor().mask_line(prompt), console=self.err)
        return answer == expected

    # -- streaming commands -----------------------------------------------

    def sink(self, command: str, *, project: dict[str, Any] | None = None) -> Any:
        """An :class:`~sopctl.core.events.EventSink` for a streaming command.

        ``--json`` writes NDJSON ``sopctl.event/v1`` lines on stdout; the
        human sink puts progress and prompts on stderr.
        """
        if self.options.json:
            return JsonStreamSink(command, project=project)
        return HumanSink(self.err)

    def _write_json(self, payload: dict[str, Any]) -> None:
        """Exactly one JSON object on raw stdout.

        Bypasses rich: no wrapping, no markup, no colour — ``--json``
        consumers get one machine-readable object per call.
        """
        self._stdout.write(json.dumps(payload) + "\n")
        self._stdout.flush()

    # -- one-shot output ----------------------------------------------------

    def finish(
        self,
        command: str,
        ok: bool,
        *,
        result: Any = None,
        errors: list[dict[str, Any]] | None = None,
        project: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Emit the one-shot outcome and return the envelope.

        ``--json``: exactly one ``sopctl.result/v1`` object on stdout.
        Human: a concise verdict on stdout; details stay with the command.
        """
        envelope = result_envelope(command, ok, result=result, errors=errors, project=project)
        if self.options.json:
            self._write_json(envelope)
        else:
            word = "OK" if ok else "FAILED"
            self.print(f"{word}: {command}")
            for error in envelope["errors"]:
                field_suffix = f" [{error['field']}]" if error.get("field") else ""
                self.print(f"  {error['code']}{field_suffix}: {error['message']}")
        return envelope

    def fail(self, error: BaseException, *, command: str | None = None) -> int:
        """Report an exception and return its exit code (FR-034).

        ``--json``: one ``sopctl.result/v1`` object with ``ok: false`` and
        the error in ``errors``. Human: the message on stderr.
        """
        code = render_exit_code(error)
        if self.options.json:
            self._write_json(result_envelope(command or "", False, errors=[error_entry(error)]))
        else:
            self.err.print(Text(get_redactor().mask_line(f"error: {error}"), style="red"))
        return code


class JsonStreamSink:
    """NDJSON ``sopctl.event/v1`` events on stdout (``--json`` streaming).

    Implements :class:`~sopctl.core.events.EventSink`; the final
    :meth:`result` event is shaped like the one-shot envelope.
    """

    def __init__(self, command: str, *, project: dict[str, Any] | None = None) -> None:
        self._command = command
        self._project = project

    def _emit(self, payload: dict[str, Any]) -> None:
        sys.stdout.write(json.dumps(payload) + "\n")
        sys.stdout.flush()

    def stage(self, stage: str, status: str) -> None:
        self._emit(event("stage", stage=stage, status=status))

    def log(self, source: str, line: str) -> None:
        self._emit(event("log", source=source, line=line))

    def warning(self, code: str, message: str) -> None:
        self._emit(event("warning", code=code, message=message))

    def confirm_required(self, summary: dict[str, Any]) -> None:
        self._emit(event("confirm_required", summary=summary))

    def result(
        self, ok: bool, result: Any = None, errors: list[dict[str, Any]] | None = None
    ) -> None:
        envelope = result_envelope(
            self._command, ok, result=result, errors=errors, project=self._project
        )
        envelope.pop("schema")
        self._emit(event("result", **envelope))


class HumanSink:
    """Progress and prompts on stderr for human output.

    Implements :class:`~sopctl.core.events.EventSink`. The command's own
    text and tables go to stdout via :class:`Renderer`; the final
    :meth:`result` is rendered by :meth:`Renderer.finish`.
    """

    def __init__(self, console: Console) -> None:
        self._err = console

    def _emit(self, text: str, *, style: str | None = None) -> None:
        self._err.print(Text(get_redactor().mask_line(text), style=style))

    def stage(self, stage: str, status: str) -> None:
        self._emit(f"{stage}: {status}")

    def log(self, source: str, line: str) -> None:
        self._emit(line)

    def warning(self, code: str, message: str) -> None:
        self._emit(f"warning [{code}]: {message}", style="yellow")

    def confirm_required(self, summary: dict[str, Any]) -> None:
        self._emit(f"confirmation required: {json.dumps(redact_json(summary))}")
