"""Unit tests for the core operations shell (T015; Constitution VIII).

Every command in contracts/cli.md § Commands has exactly one function in
``sopctl.core.ops``, taking an :class:`OpContext`; until its story lands
each stub raises :class:`OperationFailed` (exit 1).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from sopctl.core.errors import EXIT_OPERATION_FAILED, OperationFailed
from sopctl.core.ops import COMMANDS, OpContext, OpFlags
from sopctl.core.workspace import Workspace


class _RecordingSink:
    def __init__(self) -> None:
        self.events: list[tuple] = []

    def stage(self, stage: str, status: str) -> None:
        self.events.append(("stage", stage, status))

    def log(self, source: str, line: str) -> None:
        self.events.append(("log", source, line))

    def warning(self, code: str, message: str) -> None:
        self.events.append(("warning", code, message))

    def confirm_required(self, summary: dict) -> None:
        self.events.append(("confirm_required", summary))

    def result(self, ok: bool, result: object = None, errors: list | None = None) -> None:
        self.events.append(("result", ok, result, errors))


class _RecordingConfirm:
    def __init__(self, answer: bool = True) -> None:
        self.answer = answer
        self.prompts: list[str] = []

    def yes_no(self, prompt: str) -> bool:
        self.prompts.append(prompt)
        return self.answer

    def typed_name(self, prompt: str, expected: str) -> bool:
        self.prompts.append(f"{prompt} (type {expected})")
        return self.answer


def _context(**kwargs) -> OpContext:
    return OpContext(sink=_RecordingSink(), confirm=_RecordingConfirm(), **kwargs)


# --- the command surface -----------------------------------------------------

IMPLEMENTED = frozenset({"version"})
"""Commands whose story has landed; they no longer raise the stub (T031)."""


def test_every_contract_command_has_one_function() -> None:
    names = {fn.__name__ for fn in COMMANDS}
    assert names == {
        "version",
        "auth",
        "doctor",
        "plan",
        "up",
        "down",
        "state_unlock",
        "verify",
        "data_stage",
        "run",
        "status",
        "logs",
        "runs",
        "cancel",
        "workspace_reset",
        "schema",
    }
    assert len(COMMANDS) == len(names)


@pytest.mark.parametrize(
    "operation",
    [fn for fn in COMMANDS if fn.__name__ not in IMPLEMENTED],
    ids=lambda fn: fn.__name__,
)
def test_stub_raises_operation_failed_exit_1(operation) -> None:
    with pytest.raises(OperationFailed) as excinfo:
        operation(_context())
    assert excinfo.value.exit_code == EXIT_OPERATION_FAILED
    assert "not implemented" in str(excinfo.value)


# --- OpContext ---------------------------------------------------------------


def test_context_holds_workspace_sink_confirm_and_flags(temp_workspace) -> None:
    workspace = Workspace.find(temp_workspace)
    sink = _RecordingSink()
    confirm = _RecordingConfirm()
    flags = OpFlags(yes=True, confirm_destroy="demo", verbose=True)
    ctx = OpContext(workspace=workspace, sink=sink, confirm=confirm, flags=flags)
    assert ctx.workspace is workspace
    assert ctx.sink is sink and ctx.confirm is confirm
    assert ctx.flags.yes and ctx.flags.confirm_destroy == "demo" and ctx.flags.verbose


def test_default_flags_are_off() -> None:
    flags = OpFlags()
    assert not flags.yes
    assert flags.confirm_destroy is None
    assert not flags.verbose and not flags.skip_doctor and not flags.dry_run


def test_project_loader_runs_once_and_caches() -> None:
    calls = []

    def loader():
        calls.append(1)
        return SimpleNamespace(name="demo")

    ctx = OpContext(project_loader=loader)
    first = ctx.project()
    second = ctx.project()
    assert first is second
    assert len(calls) == 1


def test_require_workspace_discovers_from_the_filesystem(
    temp_workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(temp_workspace)
    ctx = OpContext()
    assert ctx.workspace is None
    found = ctx.require_workspace()
    assert found.root == temp_workspace.resolve()
    # The second call reuses the discovered workspace.
    assert ctx.require_workspace() is found


def test_ops_only_depends_on_core_protocols() -> None:
    # Constitution VIII: core never imports the CLI.
    from pathlib import Path

    import sopctl.core.ops as module

    source = Path(module.__file__).read_text(encoding="utf-8")
    assert "sopctl.cli" not in source
