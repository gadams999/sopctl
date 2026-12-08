"""Process-wide secret redaction (T007; research R16, FR-035).

Every byte of sopctl output — terminal, ``--json``, log files, run records —
passes through one :class:`Redactor` per process, obtained with
:func:`get_redactor`. It masks two kinds of content:

1. **Exact values** sopctl handles (access-key secrets, IAM tokens, service
   account private keys, resolved secret values, kubeconfig tokens). Each is
   registered with :meth:`Redactor.register` at the moment sopctl obtains it.
2. **Patterns**: PEM blocks, ``AWS_SECRET_ACCESS_KEY=…``,
   ``Authorization: Bearer …``, Nebius IAM token prefixes (``v0.``, ``ne1``,
   ``nd1`` — the same formats the Nebius Python SDK's own token sanitizer
   recognises) and ``"token"``/``"secret"`` JSON fields.

:meth:`Redactor.redact` is line-oriented and holds back partial lines, so a
registered value split across streamed chunks is never emitted before its
line is complete. Streamed output with several concurrent streams (stdout and
stderr of one subprocess) gives each stream its own buffered view with
:meth:`Redactor.new_stream`; views share the registered values.
"""

from __future__ import annotations

import re
import threading

MASK = "[REDACTED]"
"""Replacement for a masked value."""

PEM_MASK = "[REDACTED:PEM]"
"""Replacement for every line of a PEM block."""

MIN_REGISTERED_LENGTH = 8
"""Exact values shorter than this are not registered: short values like
``root`` would mask ordinary output."""

_PEM_BEGIN = re.compile(r"-----BEGIN [A-Za-z0-9 ]*-----")
_PEM_END = re.compile(r"-----END [A-Za-z0-9 ]*-----")

_B64 = r"A-Za-z0-9._~+/=-"


def _mask_value(match: re.Match[str]) -> str:
    # Keep the label (group 1), mask the value (group 2).
    return f"{match.group(1)}{MASK}"


def _mask_json_value(match: re.Match[str]) -> str:
    return f"{match.group(1)}{MASK}{match.group(3)}"


def _mask_token(match: re.Match[str]) -> str:
    return MASK


# Ordered list of (compiled pattern, replacement) applied to each line.
_PATTERNS: list[tuple[re.Pattern[str], object]] = [
    # AWS credentials in env- or yaml-style output: KEY=value / KEY: value
    (re.compile(r"(AWS_SECRET_ACCESS_KEY\s*[=:]\s*)(\S+)"), _mask_value),
    # HTTP bearer tokens (any scheme value after "Bearer")
    (re.compile(rf"(Authorization:\s*[Bb]earer\s+)([{_B64}]+)"), _mask_value),
    # Nebius IAM access tokens and JWT credentials. Prefixes match the Nebius
    # Python SDK token_sanitizer: v0., ne1, nd1, eyJ (JWT).
    (
        re.compile(
            rf"\b(?:v0\.[{_B64}]{{8,}}"
            rf"|ne1\.[{_B64}]{{8,}}"
            rf"|nd1\.[{_B64}]{{8,}}"
            rf"|eyJ[{_B64}]{{4,}}\.[{_B64}]{{4,}})"
        ),
        _mask_token,
    ),
    # "token" / "secret" fields in JSON output
    (re.compile(r'((?:"token"|"secret")\s*:\s*")([^"]*)(")'), _mask_json_value),
]


def _mask_line(line: str, exact: list[str]) -> str:
    """Apply the patterns and the registered exact values to one line."""
    for pattern, replacement in _PATTERNS:
        line = pattern.sub(replacement, line)
    for value in exact:
        if value in line:
            line = line.replace(value, MASK)
    return line


class _StreamState:
    """Line buffer and PEM state for one output stream.

    Shares the Redactor's lock and registered values, so values registered
    while a stream is open are still masked.
    """

    def __init__(self, lock: threading.Lock, exact: list[str]) -> None:
        self._lock = lock
        self._exact = exact
        self._buffer = ""
        self._in_pem = False

    def redact(self, chunk: str) -> str:
        """Feed one chunk of the stream and return the safe part to emit.

        Complete lines (terminated by ``\\n``) are masked and returned; a
        trailing partial line is held until the next chunk completes it, so
        values split across chunks are never emitted early. Call :meth:`flush`
        at the end of the stream.
        """
        out: list[str] = []
        with self._lock:
            self._buffer += chunk
            while "\n" in self._buffer:
                line, self._buffer = self._buffer.split("\n", 1)
                out.append(self._mask_line(line) + "\n")
        return "".join(out)

    def flush(self) -> str:
        """Mask and return any held partial line (end of stream)."""
        with self._lock:
            rest, self._buffer = self._buffer, ""
            in_pem, self._in_pem = self._in_pem, False
            masked = self._mask_line(rest) if rest else ""
            self._in_pem = in_pem  # flush does not end a PEM block mid-stream
            return masked + "\n" if masked else ""

    def _mask_line(self, line: str) -> str:
        # Caller holds self._lock.
        if self._in_pem:
            if _PEM_END.search(line):
                self._in_pem = False
            return PEM_MASK
        if _PEM_BEGIN.search(line):
            self._in_pem = _PEM_END.search(line) is None
            return PEM_MASK
        return _mask_line(line, self._exact)


class Redactor:
    """Masks secrets in text. One instance per process (see get_redactor).

    Instances are thread-safe; the subprocess runner feeds stdout and stderr
    from separate threads, each with its own :meth:`new_stream`.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._exact: list[str] = []
        self._state = _StreamState(self._lock, self._exact)

    def register(self, value: str) -> None:
        """Register an exact secret value to mask everywhere it appears.

        Values shorter than ``MIN_REGISTERED_LENGTH`` or containing newlines
        are ignored (they cannot be matched line by line).
        """
        if not value or "\n" in value or len(value) < MIN_REGISTERED_LENGTH:
            return
        with self._lock:
            if value not in self._exact:
                self._exact.append(value)

    def new_stream(self) -> _StreamState:
        """A buffered stream view sharing this Redactor's registered values."""
        return _StreamState(self._lock, self._exact)

    def contains_registered(self, text: str) -> bool:
        """True when a registered exact value occurs in ``text``."""
        with self._lock:
            return any(value in text for value in self._exact)

    def mask_line(self, line: str) -> str:
        """Mask secrets in a standalone string (no streaming state).

        PEM state is not tracked here; the streaming :meth:`redact` is the
        entry point for streamed output. Safe to call concurrently.
        """
        with self._lock:
            return _mask_line(line, self._exact)

    def redact(self, chunk: str) -> str:
        """Feed one chunk; see :meth:`_StreamState.redact`."""
        return self._state.redact(chunk)

    def flush(self) -> str:
        """Flush the convenience stream; see :meth:`_StreamState.flush`."""
        return self._state.flush()


_REDACTOR = Redactor()


def get_redactor() -> Redactor:
    """The process-wide Redactor (research R16: one per process)."""
    return _REDACTOR
