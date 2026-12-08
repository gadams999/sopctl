"""Exception hierarchy and exit-code mapping (T008; research R18,
contracts/cli.md § Exit codes).

The CLI catches :class:`SopctlError` and exits with :func:`exit_code_for`.
Usage errors raised by the framework itself are mapped to 2 separately.
"""

from __future__ import annotations

EXIT_SUCCESS = 0
"""Success (doctor/verify: no ``fail``)."""

EXIT_OPERATION_FAILED = 1
"""An operation or check failed."""

EXIT_VALIDATION_FAILED = 2
"""Usage error, or project/job file failed validation."""

EXIT_SAFETY_REFUSAL = 3
"""Refused by a safety rule: identity, ownership or project-claim mismatch,
lock held, confirmation missing, dirty tree, unresolved secret reference."""

EXIT_UNREACHABLE = 4
"""Environment unreachable: Nebius API, storage or login node."""

EXIT_INTERRUPTED = 130
"""Interrupted (stage record saved; re-run resumes)."""


class SopctlError(Exception):
    """Base class for every error sopctl maps to an exit code."""

    exit_code: int = EXIT_OPERATION_FAILED
    code: str = "operation_failed"
    """Stable machine-readable code used in the JSON envelope's ``errors``."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class OperationFailed(SopctlError):
    """An operation or check failed (exit 1)."""

    code = "operation_failed"


class ValidationFailed(SopctlError):
    """Usage or validation error (exit 2).

    ``field`` is the dotted field path (e.g. ``cluster.nodes``) and ``line``
    the 1-based line in the source file, when known.
    """

    exit_code = EXIT_VALIDATION_FAILED
    code = "validation_failed"

    def __init__(self, message: str, field: str | None = None, line: int | None = None) -> None:
        super().__init__(f"{field} (line {line}): {message}" if field and line else message)
        self.field = field
        self.line = line


class SafetyRefusal(SopctlError):
    """Refused by a safety rule (exit 3)."""

    exit_code = EXIT_SAFETY_REFUSAL
    code = "safety_refusal"


class Unreachable(SopctlError):
    """Environment unreachable (exit 4)."""

    exit_code = EXIT_UNREACHABLE
    code = "unreachable"


class Interrupted(SopctlError):
    """Interrupted by SIGINT (exit 130)."""

    exit_code = EXIT_INTERRUPTED
    code = "interrupted"


def exit_code_for(error: BaseException) -> int:
    """Map a sopctl error to its exit code.

    Raises ``TypeError`` for exceptions that are not sopctl errors; the CLI
    maps those to 1 as unexpected failures.
    """
    if isinstance(error, SopctlError):
        return error.exit_code
    raise TypeError(f"not a sopctl error: {type(error).__name__}")
