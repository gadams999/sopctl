"""Subprocess runner for the pinned tools (T010; research R2, R16).

Runs a pinned tool as a subprocess, streaming stdout and stderr line by line
through the Redactor to an :class:`~sopctl.core.events.EventSink` and an
optional log file. Secrets reach child processes only through ``env=`` or
stdin — never as arguments, which show in ``ps`` and in error messages — and
a registered secret in ``argv`` is refused before the process starts.
"""

from __future__ import annotations

import os
import subprocess
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from sopctl.core.errors import OperationFailed, SafetyRefusal
from sopctl.core.events import EventSink
from sopctl.core.redact import Redactor, get_redactor


@dataclass(frozen=True)
class ProcResult:
    """Exit code and the captured (redacted) output of a finished run."""

    exit_code: int
    stdout: str
    stderr: str


def run(
    argv: Sequence[str],
    *,
    source: str | None = None,
    env: Mapping[str, str] | None = None,
    stdin: str | None = None,
    timeout: float | None = None,
    verbose: bool = False,
    sink: EventSink | None = None,
    log_file: Path | None = None,
    cwd: Path | str | None = None,
    redactor: Redactor | None = None,
) -> ProcResult:
    """Run ``argv`` and stream its output through the Redactor.

    ``source`` names the tool in log events and the log file (default: the
    executable's name). ``env`` is merged over the current environment.
    ``timeout`` kills the process and raises :class:`OperationFailed` when
    exceeded. With ``verbose`` and a sink, the redacted argv is echoed as a
    ``$ …`` log line first.
    """
    redactor = redactor if redactor is not None else get_redactor()
    argv = list(argv)
    if not argv:
        raise ValueError("argv must not be empty")
    source = source or Path(argv[0]).name

    # Secrets never travel as arguments (research R16).
    for index, arg in enumerate(argv):
        if redactor.contains_registered(arg):
            raise SafetyRefusal(
                f"refusing to run {source}: argv[{index}] contains a registered "
                "secret; pass it through the environment or stdin instead"
            )

    full_env = {**os.environ, **(env or {})}

    if verbose and sink is not None:
        shown = " ".join(redactor.mask_line(arg) for arg in argv)
        sink.log(source, f"$ {shown}")

    log_fh: IO[str] | None = log_file.open("a", encoding="utf-8") if log_file else None
    try:
        proc = subprocess.Popen(
            argv,
            stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=full_env,
            cwd=cwd,
        )
    except OSError as exc:
        if log_fh:
            log_fh.close()
        raise OperationFailed(f"cannot run {source}: {exc}") from exc

    if stdin is not None and proc.stdin is not None:
        try:
            proc.stdin.write(stdin)
            proc.stdin.close()
        except BrokenPipeError:
            pass  # the child exited before reading; its exit code decides

    out_lines: list[str] = []
    err_lines: list[str] = []

    def pump(stream: IO[str] | None, lines: list[str]) -> None:
        if stream is None:
            return
        stream_state = redactor.new_stream()
        for chunk in iter(stream.readline, ""):
            _emit(stream_state.redact(chunk), source, sink, lines, log_fh)
        _emit(stream_state.flush(), source, sink, lines, log_fh)
        stream.close()

    threads = [
        threading.Thread(target=pump, args=(proc.stdout, out_lines)),
        threading.Thread(target=pump, args=(proc.stderr, err_lines)),
    ]
    for thread in threads:
        thread.start()
    try:
        exit_code = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        proc.kill()
        proc.wait()
        raise OperationFailed(f"{source} timed out after {timeout}s") from exc
    finally:
        for thread in threads:
            thread.join()
        if log_fh:
            log_fh.close()

    return ProcResult(exit_code=exit_code, stdout="".join(out_lines), stderr="".join(err_lines))


def _emit(
    masked: str,
    source: str,
    sink: EventSink | None,
    lines: list[str],
    log_fh: IO[str] | None,
) -> None:
    """Send already-redacted stream text to the sink, the log file and the capture."""
    for line in masked.splitlines():
        lines.append(f"{line}\n")
        if sink is not None:
            sink.log(source, line)
        if log_fh is not None:
            log_fh.write(f"[{source}] {line}\n")
            log_fh.flush()
