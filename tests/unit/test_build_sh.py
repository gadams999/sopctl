"""Contract tests for build.sh (T028).

The image command must build for the host's own architecture only: no
``--platform`` list, no emulation, tagged ``localhost/sopctl:<version>``,
and no ``push`` command. Multi-arch builds and publishing belong to a later
CI/CD feature (FR-002; contracts/launcher.md § Build), and the script header
must say so.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BUILD_SH = REPO_ROOT / "build.sh"


def _version() -> str:
    text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version = "([^"]+)"$', text, re.MULTILINE)
    assert match, "version not found in pyproject.toml"
    return match.group(1)


@pytest.fixture()
def script() -> str:
    assert BUILD_SH.is_file(), "build.sh is missing from the repository root"
    return BUILD_SH.read_text(encoding="utf-8")


def _run(
    args: list[str], *, tmp_path: Path, fake_runtime: str = "fakepodman"
) -> subprocess.CompletedProcess[str]:
    """Run build.sh with a fake runtime on PATH that records its argv."""
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    log = tmp_path / "runtime-argv.log"
    fake = bindir / fake_runtime
    fake.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" >> "{log}"\n', encoding="utf-8")
    fake.chmod(0o755)
    env = {
        "PATH": f"{bindir}:{os.environ.get('PATH', '')}",
        "SOPCTL_RUNTIME": fake_runtime,
    }
    return subprocess.run(
        ["/bin/sh", str(BUILD_SH), *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )


def test_image_builds_native_only_tagged_localhost(script: str) -> None:
    code = "\n".join(line for line in script.splitlines() if not line.lstrip().startswith("#"))
    assert "--platform" not in code, "must not pass --platform (native arch only)"
    assert "localhost/sopctl:" in script, "image must be tagged localhost/sopctl:<version>"


def test_image_tag_and_no_platform_via_fake_runtime(script: str, tmp_path: Path) -> None:
    result = _run(["image"], tmp_path=tmp_path)
    assert result.returncode == 0, result.stderr
    log = (tmp_path / "runtime-argv.log").read_text(encoding="utf-8").splitlines()
    assert log[0] == "build"
    assert "--platform" not in log, "the runtime must not receive --platform"
    assert f"localhost/sopctl:{_version()}" in log, log


def test_no_push_command(script: str, tmp_path: Path) -> None:
    result = _run(["push"], tmp_path=tmp_path)
    assert result.returncode != 0
    assert "push" in result.stderr or "unknown command" in result.stderr
    assert not (tmp_path / "runtime-argv.log").exists(), "push must not reach the runtime"


def test_header_says_multiarch_and_publishing_are_later(script: str) -> None:
    header = script.split("set -eu", 1)[0]
    assert "multi-arch" in header.lower()
    assert "ci/cd" in header.lower(), "header must say publishing belongs to a later CI/CD feature"
    assert "push" in header.lower()


def test_usage_prints_header_with_new_comment(script: str, tmp_path: Path) -> None:
    result = _run(["--help"], tmp_path=tmp_path)
    assert result.returncode == 0
    assert "multi-arch" in result.stdout.lower()
    assert "image" in result.stdout
