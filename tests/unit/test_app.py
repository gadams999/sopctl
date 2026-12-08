"""Unit tests for the Typer app shell (T014; contracts/cli.md § Global
options, § Exit codes)."""

from __future__ import annotations

import io
import json

import pytest
import typer
from typer.testing import CliRunner

from sopctl.cli import app as app_module
from sopctl.cli.app import CliState, FlagConfirm, app, main
from sopctl.cli.render import Renderer
from sopctl.core.errors import (
    EXIT_INTERRUPTED,
    EXIT_SAFETY_REFUSAL,
    SafetyRefusal,
    Unreachable,
)
from sopctl.core.events import Confirm

runner = CliRunner()


class _FakeStdin:
    """A stdin stub whose isatty() is controlled by the test."""

    def __init__(self, tty: bool) -> None:
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty


def _renderer(stdout: io.StringIO | None = None) -> Renderer:
    return Renderer(stdout=stdout or io.StringIO(), stderr=io.StringIO())


# --- the Confirm protocol ---------------------------------------------------


def test_flag_confirm_is_a_confirm() -> None:
    assert isinstance(FlagConfirm(_renderer()), Confirm)


def test_yes_flag_answers_without_a_prompt() -> None:
    confirm = FlagConfirm(_renderer(), yes=True, stdin=_FakeStdin(tty=False))
    assert confirm.yes_no("apply?") is True


def test_yes_flag_does_not_confirm_destroy() -> None:
    # --yes never confirms destroying stateful resources (contracts/cli.md).
    confirm = FlagConfirm(_renderer(), yes=True, stdin=_FakeStdin(tty=False))
    with pytest.raises(SafetyRefusal, match="--confirm-destroy demo"):
        confirm.typed_name("type the project name", "demo")


def test_confirmation_without_tty_and_without_yes_exits_3() -> None:
    confirm = FlagConfirm(_renderer(), stdin=_FakeStdin(tty=False))
    with pytest.raises(SafetyRefusal) as excinfo:
        confirm.yes_no("apply?")
    assert excinfo.value.exit_code == EXIT_SAFETY_REFUSAL
    assert "--yes" in str(excinfo.value)


def test_confirmation_without_tty_needs_confirm_destroy() -> None:
    confirm = FlagConfirm(_renderer(), stdin=_FakeStdin(tty=False))
    with pytest.raises(SafetyRefusal, match="--confirm-destroy demo"):
        confirm.typed_name("type the project name", "demo")


def test_json_mode_turns_prompts_off_like_a_non_tty() -> None:
    confirm = FlagConfirm(_renderer(), json_mode=True, stdin=_FakeStdin(tty=True))
    with pytest.raises(SafetyRefusal):
        confirm.yes_no("apply?")


def test_confirm_destroy_matching_the_project_name_confirms() -> None:
    confirm = FlagConfirm(_renderer(), confirm_destroy="demo", stdin=_FakeStdin(tty=False))
    assert confirm.typed_name("type the project name", "demo") is True


def test_typed_name_mismatch_is_a_safety_refusal(monkeypatch: pytest.MonkeyPatch) -> None:
    confirm = FlagConfirm(_renderer(), stdin=_FakeStdin(tty=True))
    monkeypatch.setattr(confirm._renderer, "prompt_typed_name", lambda prompt, expected: False)
    with pytest.raises(SafetyRefusal, match="does not match demo"):
        confirm.typed_name("type the project name", "demo")


def test_tty_yes_no_prompts_through_the_renderer(monkeypatch: pytest.MonkeyPatch) -> None:
    renderer = _renderer()
    confirm = FlagConfirm(renderer, stdin=_FakeStdin(tty=True))
    monkeypatch.setattr(renderer, "prompt_yes_no", lambda prompt: True)
    assert confirm.yes_no("apply?") is True


# --- the Typer app ----------------------------------------------------------


def test_app_shows_help_without_commands() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for option in ("--project", "--json", "--yes", "--confirm-destroy", "--verbose", "--no-color"):
        assert option in result.output


def test_global_options_are_parsed_into_the_state(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[CliState] = []

    @app.command("probe")
    def probe(ctx: typer.Context) -> None:  # pragma: no cover - body trivial
        seen.append(ctx.obj)

    try:
        result = runner.invoke(
            app,
            [
                "--project",
                "/tmp/ws",
                "--json",
                "--yes",
                "--confirm-destroy",
                "demo",
                "-v",
                "--no-color",
                "probe",
            ],
        )
        assert result.exit_code == 0, result.output
        state = seen[-1]
        assert state.project is not None and str(state.project) == "/tmp/ws"
        assert state.json and state.yes and state.verbose and state.no_color
        assert state.confirm_destroy == "demo"
        assert isinstance(state.confirm(), Confirm)
    finally:
        app.registered_commands[:] = [cmd for cmd in app.registered_commands if cmd.name != "probe"]


def test_state_confirm_carries_the_flags() -> None:
    state = CliState(yes=True, confirm_destroy="demo", json=True)
    confirm = state.confirm(stdin=_FakeStdin(tty=False))
    assert confirm.yes_no("apply?") is True


# --- top-level error handling -----------------------------------------------


def _patch_app(monkeypatch: pytest.MonkeyPatch, behavior) -> None:
    def fake_app(argv=None):
        behavior(argv)

    monkeypatch.setattr(app_module, "app", fake_app)


def test_main_maps_sopctl_errors_to_exit_codes(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_app(monkeypatch, lambda argv: (_ for _ in ()).throw(Unreachable("down")))
    assert main([]) == 4


def test_main_sigint_exits_130(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_app(monkeypatch, lambda argv: (_ for _ in ()).throw(KeyboardInterrupt()))
    assert main([]) == EXIT_INTERRUPTED


def test_main_unexpected_exception_exits_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    _patch_app(monkeypatch, lambda argv: (_ for _ in ()).throw(RuntimeError("boom")))
    assert main([]) == 1
    assert "boom" in capsys.readouterr().err


def test_main_reports_through_the_active_renderer(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    # With a CLI state active (callback ran), --json errors render as one
    # sopctl.result/v1 envelope on stdout.
    state = CliState(json=True)

    def raise_after_callback(argv):
        app_module._STATE = state
        err = SafetyRefusal("identity mismatch")
        raise err

    _patch_app(monkeypatch, raise_after_callback)
    code = main([])
    assert code == EXIT_SAFETY_REFUSAL
    envelope = json.loads(capsys.readouterr().out)
    assert envelope["schema"] == "sopctl.result/v1"
    assert envelope["ok"] is False
    assert envelope["errors"][0]["code"] == "safety_refusal"


def test_main_resets_state_between_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_app(monkeypatch, lambda argv: None)
    app_module._STATE = CliState(json=True)
    assert main([]) == 0
    assert app_module._STATE is None
