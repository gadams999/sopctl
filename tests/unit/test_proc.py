"""Unit tests for the subprocess runner (T010; part of T018: streamed output
is redacted on terminal and log file, a secret in argv raises, timeout
raises)."""

from pathlib import Path

import pytest

from sopctl.core.errors import OperationFailed, SafetyRefusal
from sopctl.core.proc import ProcResult, run
from sopctl.core.redact import get_redactor

CANARY = "proc-canary-secret-value-9876543210"


class RecordingSink:
    """Minimal EventSink that records (source, line) log events."""

    def __init__(self) -> None:
        self.logs: list[tuple[str, str]] = []

    def stage(self, stage: str, status: str) -> None:
        pass

    def log(self, source: str, line: str) -> None:
        self.logs.append((source, line))

    def warning(self, code: str, message: str) -> None:
        pass

    def confirm_required(self, summary: dict) -> None:
        pass

    def result(self, ok: bool, result=None, errors=None) -> None:
        pass

    def lines(self) -> str:
        return "\n".join(line for _, line in self.logs)


def sh(script: str) -> list[str]:
    return ["sh", "-c", script]


class TestRunBasics:
    def test_returns_exit_code_and_captured_output(self) -> None:
        result = run(sh("echo out; echo err >&2; exit 7"))
        assert isinstance(result, ProcResult)
        assert result.exit_code == 7
        assert result.stdout == "out\n"
        assert result.stderr == "err\n"

    def test_stdin_is_passed_through(self) -> None:
        result = run(sh("cat"), stdin="secret-value-from-stdin\n")
        assert result.stdout == "secret-value-from-stdin\n"

    def test_env_is_merged(self) -> None:
        result = run(sh("echo $MY_VAR"), env={"MY_VAR": "hello"})
        assert result.stdout == "hello\n"


class TestRedaction:
    # The secret reaches the child through env= (never argv), and comes back
    # on stdout: the runner must mask it on the way out.

    def test_streamed_output_is_redacted_on_the_sink(self) -> None:
        get_redactor().register(CANARY)
        sink = RecordingSink()
        run(sh("echo leaking $LEAK now"), env={"LEAK": CANARY}, sink=sink, source="terraform")
        assert CANARY not in sink.lines()
        assert "REDACTED" in sink.lines()
        assert all(source == "terraform" for source, _ in sink.logs)

    def test_streamed_output_is_redacted_in_the_log_file(self, tmp_path: Path) -> None:
        get_redactor().register(CANARY)
        log_file = tmp_path / "up-20261207.log"
        run(sh("echo leaking $LEAK"), env={"LEAK": CANARY}, log_file=log_file, source="terraform")
        content = log_file.read_text()
        assert CANARY not in content
        assert "REDACTED" in content
        assert "[terraform]" in content  # lines are attributed to their tool

    def test_captured_output_is_redacted_too(self) -> None:
        get_redactor().register(CANARY)
        result = run(sh("echo $LEAK"), env={"LEAK": CANARY})
        assert CANARY not in result.stdout
        assert "REDACTED" in result.stdout

    def test_secret_in_argv_raises_and_never_names_the_value(self) -> None:
        get_redactor().register(CANARY)
        with pytest.raises(SafetyRefusal) as excinfo:
            run(["sh", "-c", "echo hi", CANARY])
        assert CANARY not in str(excinfo.value)


class TestTimeout:
    def test_timeout_raises_and_kills_the_process(self) -> None:
        with pytest.raises(OperationFailed, match="timed out"):
            run(sh("sleep 30"), timeout=0.3)


class TestVerbose:
    def test_verbose_echoes_the_redacted_argv(self) -> None:
        get_redactor().register(CANARY)
        sink = RecordingSink()
        # The extra arguments after the script become $0/$1... for sh and are
        # ignored by the process; they are here to exercise argv echoing.
        run(["sh", "-c", "echo quiet", "--token", "visible-flag"], sink=sink, verbose=True)
        argv_echo = [line for _, line in sink.logs if line.startswith("$ ")]
        assert argv_echo, "verbose mode must echo the command"
        assert "visible-flag" in argv_echo[0]  # ordinary arguments stay readable

    def test_quiet_by_default(self) -> None:
        sink = RecordingSink()
        run(sh("echo quiet"), sink=sink)
        assert not [line for _, line in sink.logs if line.startswith("$ ")]


class TestFailureModes:
    def test_missing_binary_raises_operation_failed(self) -> None:
        with pytest.raises(OperationFailed):
            run(["sopctl-does-not-exist-xyz", "--version"])
