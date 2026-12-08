"""Unit tests for CheckResult and CheckReport (T011; data-model.md)."""

import json

import pytest
from pydantic import ValidationError

from sopctl.core.models.check import CheckReport, CheckResult, CheckStatus
from sopctl.core.redact import get_redactor

CANARY = "check-details-canary-0123456789"


def make_result(**overrides) -> CheckResult:
    base = dict(id="storage.versioning", title="State bucket is versioned", duration_ms=12)
    base.update(overrides)
    return CheckResult(**base)


class TestCheckResult:
    def test_pass_needs_no_reason(self) -> None:
        result = make_result(status=CheckStatus.PASS)
        assert result.reason is None
        assert result.fix is None

    @pytest.mark.parametrize("status", [CheckStatus.WARN, CheckStatus.FAIL, CheckStatus.SKIP])
    def test_non_pass_requires_reason(self, status: CheckStatus) -> None:
        with pytest.raises(ValidationError, match="reason"):
            make_result(status=status)

    def test_fail_requires_fix(self) -> None:
        with pytest.raises(ValidationError, match="fix"):
            make_result(status=CheckStatus.FAIL, reason="bucket missing")

    def test_warn_and_skip_do_not_require_fix(self) -> None:
        assert make_result(status=CheckStatus.WARN, reason="new project", fix=None).fix is None
        assert make_result(status=CheckStatus.SKIP, reason="identity.token failed").fix is None

    def test_fields_round_trip(self) -> None:
        result = make_result(
            status=CheckStatus.FAIL,
            reason="no state bucket",
            fix="sopctl auth",
            details={"bucket": "tfstate-slurm-k8s-abc"},
        )
        dumped = result.model_dump(mode="json")
        assert dumped["id"] == "storage.versioning"
        assert dumped["status"] == "fail"
        assert dumped["details"] == {"bucket": "tfstate-slurm-k8s-abc"}
        assert dumped["duration_ms"] == 12


class TestDetailsRedaction:
    def test_registered_secret_in_details_is_masked_on_serialization(
        self,
    ) -> None:
        get_redactor().register(CANARY)
        result = make_result(
            status=CheckStatus.PASS,
            details={"kubeconfig_token": CANARY, "nested": {"note": f"token {CANARY}"}},
        )
        text = json.dumps(result.model_dump(mode="json"))
        assert CANARY not in text
        assert "REDACTED" in text

    def test_details_are_untouched_in_memory(self) -> None:
        get_redactor().register(CANARY)
        result = make_result(status=CheckStatus.PASS, details={"token": CANARY})
        assert result.details["token"] == CANARY  # only serialization is redacted

    def test_plain_details_pass_through(self) -> None:
        result = make_result(status=CheckStatus.PASS, details={"nodes": 2})
        assert result.model_dump(mode="json")["details"] == {"nodes": 2}


class TestCheckReport:
    def make_report(self, *results: CheckResult) -> CheckReport:
        return CheckReport(kind="doctor", results=list(results))

    def test_summary_counts_and_ok(self) -> None:
        report = self.make_report(
            make_result(id="a", status=CheckStatus.PASS),
            make_result(id="b", status=CheckStatus.PASS),
            make_result(id="c", status=CheckStatus.WARN, reason="new project"),
            make_result(id="d", status=CheckStatus.FAIL, reason="no bucket", fix="sopctl auth"),
            make_result(id="e", status=CheckStatus.SKIP, reason="prerequisite failed"),
        )
        assert report.summary == {"pass": 2, "warn": 1, "fail": 1, "skip": 1}
        assert report.ok is False

    def test_ok_is_true_without_fail(self) -> None:
        report = self.make_report(
            make_result(id="a", status=CheckStatus.PASS),
            make_result(id="b", status=CheckStatus.WARN, reason="new project"),
            make_result(id="c", status=CheckStatus.SKIP, reason="prerequisite failed"),
        )
        assert report.ok is True

    def test_empty_report_is_ok(self) -> None:
        report = self.make_report()
        assert report.ok is True
        assert report.summary == {"pass": 0, "warn": 0, "fail": 0, "skip": 0}

    def test_kind(self) -> None:
        assert self.make_report().kind == "doctor"
        assert CheckReport(kind="verify", results=[]).kind == "verify"
        with pytest.raises(ValidationError):
            CheckReport(kind="lint", results=[])

    def test_serialized_shape_matches_contract(self) -> None:
        report = self.make_report(make_result(status=CheckStatus.PASS))
        dumped = report.model_dump(mode="json")
        assert set(dumped) == {"kind", "results", "summary", "ok"}
        assert set(dumped["summary"]) == {"pass", "warn", "fail", "skip"}
        assert set(dumped["results"][0]) == {
            "id",
            "title",
            "status",
            "reason",
            "fix",
            "details",
            "duration_ms",
        }
