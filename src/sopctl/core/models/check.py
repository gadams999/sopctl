"""CheckResult and CheckReport models (T011; data-model.md § CheckResult).

Doctor and verify produce a :class:`CheckReport`. ``ok`` is true when there
is no ``fail``; the CLI exits 0 when ok, else 1. ``details`` is check-specific
and passes through the process-wide Redactor on serialization (FR-035).
"""

from __future__ import annotations

from collections import Counter
from enum import StrEnum
from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    field_serializer,
    model_validator,
)

from sopctl.core.redact import get_redactor


class CheckStatus(StrEnum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"
    SKIP = "skip"


class ReportKind(StrEnum):
    DOCTOR = "doctor"
    VERIFY = "verify"


def _redacted(value: Any) -> Any:
    """Deep-copy ``value``, masking every string through the Redactor."""
    if isinstance(value, str):
        return get_redactor().mask_line(value)
    if isinstance(value, dict):
        return {key: _redacted(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redacted(item) for item in value]
    return value


class CheckResult(BaseModel):
    """One check outcome (data-model.md § CheckResult)."""

    id: str = Field(description="Stable dotted identifier, e.g. storage.locking")
    title: str = Field(description="One line")
    status: CheckStatus
    reason: str | None = Field(default=None, description="Required unless status is pass")
    fix: str | None = Field(default=None, description="Required when status is fail")
    details: dict[str, Any] | None = Field(
        default=None, description="Check-specific; redacted on serialization"
    )
    duration_ms: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _require_reason_and_fix(self) -> CheckResult:
        if self.status is not CheckStatus.PASS and not self.reason:
            raise ValueError("reason is required unless status is pass")
        if self.status is CheckStatus.FAIL and not self.fix:
            raise ValueError("fix is required when status is fail")
        return self

    @field_serializer("details", when_used="json")
    def _serialize_details(self, details: dict[str, Any] | None) -> dict[str, Any] | None:
        if details is None:
            return None
        return _redacted(details)


class CheckReport(BaseModel):
    """Aggregate of check results (data-model.md § CheckResult).

    ``ok`` is true when there is no ``fail``. Exit code 0 if ok, else 1.
    """

    model_config = ConfigDict(validate_assignment=True)

    kind: ReportKind
    results: list[CheckResult] = Field(default_factory=list)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def summary(self) -> dict[str, int]:
        counts = Counter(result.status.value for result in self.results)
        return {
            "pass": counts[CheckStatus.PASS.value],
            "warn": counts[CheckStatus.WARN.value],
            "fail": counts[CheckStatus.FAIL.value],
            "skip": counts[CheckStatus.SKIP.value],
        }

    @computed_field  # type: ignore[prop-decorator]
    @property
    def ok(self) -> bool:
        return self.summary["fail"] == 0
