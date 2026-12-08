"""Smoke tests for the fake-CLI harness (T016): fixture matching, recorded
output and the call log."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
FAKE_CLI = REPO_ROOT / "tests" / "fakes" / "fake_cli.py"
FAKE_BIN = REPO_ROOT / "tests" / "fakes" / "bin"
WRAPPERS = ("nebius", "terraform", "ssh", "kubectl", "crane")

RULES_YAML = """
- name: whoami
  match:
    argv: ["iam", "whoami"]
  stdout: |
    tenant_id: tenant-abc
    project_id: project-xyz
  exit_code: 0
- name: bucket create fails
  match:
    argv_prefix: ["storage", "bucket"]
  stderr: "AccessDenied"
  exit_code: 4
"""


@pytest.fixture
def harness(tmp_path: Path) -> tuple[Path, Path]:
    """A fixtures parent dir (with a nebius rule file) and a call-log path."""
    fixtures = tmp_path / "fixtures"
    (fixtures / "nebius").mkdir(parents=True)
    (fixtures / "nebius" / "rules.yaml").write_text(RULES_YAML)
    log = tmp_path / "calls.jsonl"
    return fixtures, log


def invoke(fixtures: Path, log: Path, *argv: str) -> subprocess.CompletedProcess:
    env = {
        **os.environ,
        "SOPCTL_FIXTURES_DIR": str(fixtures),
        "SOPCTL_FAKE_LOG": str(log),
    }
    return subprocess.run(
        [sys.executable, str(FAKE_CLI), "nebius", *argv],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def test_replays_recorded_stdout_and_exit_code(harness: tuple[Path, Path]) -> None:
    fixtures, log = harness
    proc = invoke(fixtures, log, "iam", "whoami")
    assert proc.returncode == 0
    assert proc.stdout == "tenant_id: tenant-abc\nproject_id: project-xyz\n"


def test_prefix_matching_and_stderr(harness: tuple[Path, Path]) -> None:
    fixtures, log = harness
    proc = invoke(fixtures, log, "storage", "bucket", "create", "--name", "b")
    assert proc.returncode == 4
    assert "AccessDenied" in proc.stderr


def test_appends_every_call_to_the_log(harness: tuple[Path, Path]) -> None:
    fixtures, log = harness
    invoke(fixtures, log, "iam", "whoami")
    invoke(fixtures, log, "storage", "bucket", "list")
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert [call["argv"] for call in calls] == [
        ["iam", "whoami"],
        ["storage", "bucket", "list"],
    ]
    assert all(call["tool"] == "nebius" for call in calls)


def test_no_matching_rule_fails_loudly(harness: tuple[Path, Path]) -> None:
    fixtures, log = harness
    proc = invoke(fixtures, log, "iam", "delete-everything")
    assert proc.returncode != 0
    assert "no matching rule" in proc.stderr


def test_bin_wrappers_exist_and_are_executable() -> None:
    for name in WRAPPERS:
        wrapper = FAKE_BIN / name
        assert wrapper.is_file(), f"missing wrapper {wrapper}"
        assert os.access(wrapper, os.X_OK), f"{wrapper} is not executable"
