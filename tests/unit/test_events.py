"""Unit tests for the event sink / confirmation protocols and the SIGINT
helpers (T009)."""

import os
import signal

import pytest

from sopctl.core.errors import Interrupted
from sopctl.core.events import Confirm, EventSink, defer_sigint, raise_interrupted_on_sigint


class _FakeSink:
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


class _FakeConfirm:
    def __init__(self, answer: bool = True) -> None:
        self.answer = answer
        self.prompts: list[str] = []

    def yes_no(self, prompt: str) -> bool:
        self.prompts.append(prompt)
        return self.answer

    def typed_name(self, prompt: str, expected: str) -> bool:
        self.prompts.append(f"{prompt} (type {expected})")
        return self.answer


def test_event_sink_protocol_matches_a_plain_implementation() -> None:
    assert isinstance(_FakeSink(), EventSink)


def test_confirm_protocol_matches_a_plain_implementation() -> None:
    assert isinstance(_FakeConfirm(), Confirm)


def test_defer_sigint_holds_sigint_until_the_block_exits() -> None:
    reached_end = False
    with pytest.raises(Interrupted), defer_sigint():
        os.kill(os.getpid(), signal.SIGINT)
        # No KeyboardInterrupt raised inside the block: the signal is
        # held so the current stage can finish and be recorded.
        reached_end = True
    assert reached_end


def test_defer_sigint_without_a_signal_passes_through() -> None:
    with defer_sigint():
        pass  # no exception


def test_defer_sigint_restores_the_previous_handler() -> None:
    before = signal.getsignal(signal.SIGINT)
    with defer_sigint():
        assert signal.getsignal(signal.SIGINT) is not before
    assert signal.getsignal(signal.SIGINT) is before


def test_block_exception_propagates_instead_of_interrupted() -> None:
    with pytest.raises(RuntimeError, match="boom"), defer_sigint():
        os.kill(os.getpid(), signal.SIGINT)
        raise RuntimeError("boom")


def test_raise_interrupted_on_sigint_turns_sigint_into_interrupted() -> None:
    with pytest.raises(Interrupted), raise_interrupted_on_sigint():
        os.kill(os.getpid(), signal.SIGINT)


def test_raise_interrupted_on_sigint_restores_the_previous_handler() -> None:
    before = signal.getsignal(signal.SIGINT)
    with raise_interrupted_on_sigint():
        pass
    assert signal.getsignal(signal.SIGINT) is before


def test_defer_sigint_nests_inside_raise_interrupted_on_sigint() -> None:
    # A deferred SIGINT inside `up` stages must not be turned into an
    # KeyboardInterrupt by an outer helper; defer wins inside its block.
    with pytest.raises(Interrupted), raise_interrupted_on_sigint(), defer_sigint():
        os.kill(os.getpid(), signal.SIGINT)
