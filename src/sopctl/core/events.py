"""Event sink and confirmation protocols; SIGINT handling (T009).

The core never prints and never prompts: streaming commands emit events
through an :class:`EventSink`, and every confirmation goes through a
:class:`Confirm` callback (Constitution VIII — the CLI and a later UI both
implement these protocols; contracts/cli.md § Output defines the event
shapes).

SIGINT has two helpers:

- :func:`defer_sigint` holds SIGINT until a block exits (``up``/``down``
  stages, ``sbatch``): the stage finishes and is recorded, then the block
  raises :class:`~sopctl.core.errors.Interrupted`.
- :func:`raise_interrupted_on_sigint` turns SIGINT into
  :class:`~sopctl.core.errors.Interrupted` immediately, for everything else.
"""

from __future__ import annotations

import signal
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Protocol, runtime_checkable

from sopctl.core.errors import Interrupted


@runtime_checkable
class EventSink(Protocol):
    """Streaming output of a command (rendered by the CLI, T013)."""

    def stage(self, stage: str, status: str) -> None:
        """A stage started or changed state (``running``, ``done``, …)."""
        ...

    def log(self, source: str, line: str) -> None:
        """One redacted line of subprocess output (``source``: tool name)."""
        ...

    def warning(self, code: str, message: str) -> None:
        """A warning event (e.g. ``doctor_skipped``)."""
        ...

    def confirm_required(self, summary: dict[str, Any]) -> None:
        """A confirmation is needed; ``summary`` describes the mutation."""
        ...

    def result(
        self, ok: bool, result: Any = None, errors: list[dict[str, Any]] | None = None
    ) -> None:
        """The final ``result`` event, shaped like the one-shot envelope."""
        ...


@runtime_checkable
class Confirm(Protocol):
    """Confirmations, interactive or pre-answered from flags (T014)."""

    def yes_no(self, prompt: str) -> bool:
        """Ask a y/N question (``--yes`` answers true without a prompt)."""
        ...

    def typed_name(self, prompt: str, expected: str) -> bool:
        """Ask for the project name (``--confirm-destroy NAME`` answers it)."""
        ...


@contextmanager
def defer_sigint() -> Iterator[None]:
    """Hold SIGINT until the block exits.

    A SIGINT inside the block does not raise: the handler only records it, so
    the current stage can finish and be recorded (research R9, FR-024). When
    the block exits normally, a recorded SIGINT is raised as
    :class:`Interrupted`. If the block raises anything else, that propagates
    unchanged. Off the main thread the SIGINT handling is a no-op.
    """
    received: list[int] = []

    def _record(signum: int, _frame: Any) -> None:
        received.append(signum)

    try:
        previous = signal.signal(signal.SIGINT, _record)
    except ValueError:  # not the main thread: nothing to defer
        yield
        return
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, previous)
    if received:
        raise Interrupted("interrupted; SIGINT held until the block exited")


@contextmanager
def raise_interrupted_on_sigint() -> Iterator[None]:
    """Turn SIGINT into :class:`Interrupted` immediately (research R18)."""

    def _raise(signum: int, _frame: Any) -> None:
        raise Interrupted("interrupted")

    previous = signal.signal(signal.SIGINT, _raise)
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, previous)
