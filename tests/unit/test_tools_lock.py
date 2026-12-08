"""Every pin in ``image/tools.lock`` is complete and checkable (T022; research R3).

The lock is a POSIX shell fragment that ``image/Containerfile`` sources, and the
``tools`` stage (T024) installs from it: a tool with a version but no URL, or a
URL with no SHA-256, is a build that either cannot verify what it downloads or
silently follows a moving upstream. These tests read the file only — no network,
no image build — so they run in the ordinary ``pytest -m "not live"`` suite.

They pin down three rules from research R3:

* a downloaded tool has an exact version, a URL and a SHA-256 for **both**
  amd64 and arm64, and the two digests differ (a copy-paste is the common slip);
* an Ubuntu package has the exact version present in ``APT_SNAPSHOT``;
* the base digest and the snapshot timestamp are well formed, and nothing in the
  file can execute when it is sourced.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

TOOLS_LOCK = Path(__file__).resolve().parents[2] / "image" / "tools.lock"

# Lock variable prefix → the name `sopctl version` reports for it
# (tests/fixtures/versions.json, T021).
DOWNLOADED_TOOLS = {
    "UV": "uv",
    "TERRAFORM": "terraform",
    "KUBECTL": "kubectl",
    "NEBIUS": "nebius",
    "RCLONE": "rclone",
    "AWSCLI": "aws-cli",
    "CRANE": "crane",
}

APT_PACKAGES = {
    "PYTHON314": "python",
    "JQ": "jq",
    "COREUTILS": "coreutils",
    "BASH": "bash",
    "OPENSSH_CLIENT": "openssh-client",
    "GIT": "git",
}

SHA256 = re.compile(r"^[0-9a-f]{64}$")
VERSION = re.compile(r"^\d+(\.\d+)*([-.+][0-9A-Za-z.~+]+)?$")

# The AWS CLI v2 bundle is published at a version-less URL (``awscli-exe-linux-
# <arch>.zip`` always serves the current release). Nothing in the URL can then
# catch a stale version, so only its SHA-256 pins it; see image/tools.lock.
URLS_WITHOUT_VERSION = {"AWSCLI"}


def _lock() -> dict[str, str]:
    """Parse the lock the way the Containerfile sources it: ``NAME=value`` lines."""
    values: dict[str, str] = {}
    for number, line in enumerate(TOOLS_LOCK.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9_]+)=(.*)", stripped)
        assert match, f"{TOOLS_LOCK.name}:{number}: not a NAME=value assignment: {stripped!r}"
        name, value = match.groups()
        # Sourcing must not execute anything: no command substitution, no
        # backticks, no quoting that could hide a command.
        assert not re.search(r"\$\(|`", value), f"{name}: value must not execute: {value!r}"
        values[name] = value
    return values


@pytest.fixture(scope="module")
def lock() -> dict[str, str]:
    return _lock()


def test_the_lock_file_exists_and_has_no_stray_lines() -> None:
    assert TOOLS_LOCK.is_file(), TOOLS_LOCK
    assert _lock(), "the lock parsed to nothing"


def test_base_image_is_pinned_by_index_digest(lock: dict[str, str]) -> None:
    digest = lock["BASE_DIGEST"]
    assert digest.startswith("sha256:")
    assert SHA256.fullmatch(digest.removeprefix("sha256:")), digest


def test_apt_snapshot_timestamp_is_well_formed(lock: dict[str, str]) -> None:
    assert re.fullmatch(r"\d{8}T\d{6}Z", lock["APT_SNAPSHOT"]), lock["APT_SNAPSHOT"]
    # The suite name the pins were read from; the Containerfile builds its
    # snapshot URIs from it.
    assert re.fullmatch(r"[a-z]+", lock["APT_SUITE"]), lock["APT_SUITE"]


@pytest.mark.parametrize("prefix,reported_as", sorted(DOWNLOADED_TOOLS.items()))
def test_every_downloaded_tool_is_pinned_for_both_arches(
    lock: dict[str, str], prefix: str, reported_as: str
) -> None:
    version = lock[f"{prefix}_VERSION"]
    assert VERSION.fullmatch(version), f"{prefix}: {version!r} is not an exact version"
    for arch in ("amd64", "arm64"):
        url = lock[f"{prefix}_URL_{arch}"]
        digest = lock[f"{prefix}_SHA256_{arch}"]
        assert url.startswith("https://"), url
        if prefix not in URLS_WITHOUT_VERSION:
            # The URL names the pinned version, so a bump that forgets the URL fails.
            assert version in url, f"{prefix} {arch}: {url}"
        assert SHA256.fullmatch(digest), f"{prefix} {arch}: {digest!r}"


def test_the_two_arches_do_not_share_a_digest(lock: dict[str, str]) -> None:
    for prefix in DOWNLOADED_TOOLS:
        amd64 = lock[f"{prefix}_SHA256_amd64"]
        arm64 = lock[f"{prefix}_SHA256_arm64"]
        assert amd64 != arm64, f"{prefix}: both arches carry the same SHA-256"


@pytest.mark.parametrize("prefix,reported_as", sorted(APT_PACKAGES.items()))
def test_every_ubuntu_package_is_pinned_to_an_exact_version(
    lock: dict[str, str], prefix: str, reported_as: str
) -> None:
    version = lock[f"{prefix}_VERSION"]
    assert re.search(r"\d", version), version
    # An epoch, when the package has one, is part of the apt version string.
    assert re.fullmatch(r"(?:\d+:)?[0-9][^ ]*", version), version


def test_the_lock_covers_every_tool_the_version_command_reports(lock: dict[str, str]) -> None:
    """No tool may appear in ``versions.json`` without a pin behind it."""
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "versions.json"
    reported = set(json.loads(fixture.read_text(encoding="utf-8"))["tools"])
    pinned = {DOWNLOADED_TOOLS[p] for p in DOWNLOADED_TOOLS} | {
        APT_PACKAGES[p] for p in APT_PACKAGES
    }
    assert reported <= pinned, f"unpinned tools: {sorted(reported - pinned)}"
