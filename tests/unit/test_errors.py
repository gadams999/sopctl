"""Unit tests for the exception hierarchy and exit-code mapping (T008;
research R18, contracts/cli.md § Exit codes)."""

import pytest

from sopctl.core.errors import (
    EXIT_INTERRUPTED,
    EXIT_OPERATION_FAILED,
    EXIT_SAFETY_REFUSAL,
    EXIT_UNREACHABLE,
    EXIT_VALIDATION_FAILED,
    Interrupted,
    OperationFailed,
    SafetyRefusal,
    SopctlError,
    Unreachable,
    ValidationFailed,
    exit_code_for,
)


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (OperationFailed("boom"), EXIT_OPERATION_FAILED),
        (ValidationFailed("bad value", field="cluster.nodes", line=4), EXIT_VALIDATION_FAILED),
        (SafetyRefusal("identity mismatch"), EXIT_SAFETY_REFUSAL),
        (Unreachable("login node down"), EXIT_UNREACHABLE),
        (Interrupted("SIGINT"), EXIT_INTERRUPTED),
    ],
)
def test_exit_code_mapping(error: SopctlError, code: int) -> None:
    assert exit_code_for(error) == code


def test_exit_code_values_match_contract() -> None:
    assert (EXIT_OPERATION_FAILED, EXIT_VALIDATION_FAILED) == (1, 2)
    assert (EXIT_SAFETY_REFUSAL, EXIT_UNREACHABLE, EXIT_INTERRUPTED) == (3, 4, 130)


def test_all_errors_derive_from_sopctl_error() -> None:
    for cls in (OperationFailed, ValidationFailed, SafetyRefusal, Unreachable, Interrupted):
        assert issubclass(cls, SopctlError)


def test_validation_failed_carries_field_and_line() -> None:
    err = ValidationFailed("not an integer", field="cluster.nodes", line=12)
    assert err.field == "cluster.nodes"
    assert err.line == 12
    assert "cluster.nodes" in str(err)


def test_validation_failed_field_and_line_optional() -> None:
    err = ValidationFailed("usage error")
    assert err.field is None
    assert err.line is None


def test_message_is_preserved() -> None:
    assert str(OperationFailed("terraform apply failed")) == "terraform apply failed"
    assert str(SafetyRefusal("ownership mismatch: recorded owner demo/dev")) == (
        "ownership mismatch: recorded owner demo/dev"
    )


def test_exit_code_for_rejects_foreign_exceptions() -> None:
    with pytest.raises(TypeError):
        exit_code_for(ValueError("not a sopctl error"))
