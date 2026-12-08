"""``recipe/recipe.lock`` is complete and checkable (T023; research R3, R6).

The lock is a POSIX shell fragment that the Containerfile sources and the
``recipe`` stage (T025) verifies against: it names the upstream repository, the
exact commit, the recipe version, and the SHA-256 of the ``git archive`` tar
stream the build downloads. A lock missing any of those is a build that either
cannot verify what it fetches or silently follows a moving upstream. These
tests read the file only — no network, no clone — so they run in the ordinary
``pytest -m "not live"`` suite.

The digest and SHA were resolved against the live upstream on 2026-12-08 and
are pinned here verbatim; if the build ever disagrees, the fix is an explicit
re-pin, not a relaxed check (see the file's comments).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

RECIPE_LOCK = Path(__file__).resolve().parents[2] / "recipe" / "recipe.lock"

SHA256 = re.compile(r"^[0-9a-f]{64}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")

# The full commit the `02854da7…` prefix in the spec and research resolves to.
EXPECTED_COMMIT = "02854da7b841a0c090717b8ca832a8908f77156d"

REQUIRED_FIELDS = {
    "REPO",
    "REPO_URL",
    "COMMIT",
    "VERSION",
    "SUBVERSION",
    "ARCHIVE_FORMAT",
    "TARBALL_SHA256",
}


def _lock() -> dict[str, str]:
    """Parse the lock the way the Containerfile sources it: ``NAME=value`` lines."""
    values: dict[str, str] = {}
    for number, line in enumerate(RECIPE_LOCK.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9_]+)=(.*)", stripped)
        assert match, f"{RECIPE_LOCK.name}:{number}: not a NAME=value assignment: {stripped!r}"
        name, value = match.groups()
        # Sourcing must not execute anything: no command substitution, no
        # backticks, no quoting that could hide a command.
        assert not re.search(r"\$\(|`", value), f"{name}: value must not execute: {value!r}"
        values[name] = value
    return values


@pytest.fixture(scope="module")
def lock() -> dict[str, str]:
    return _lock()


def test_the_lock_file_exists_and_parses(lock: dict[str, str]) -> None:
    assert RECIPE_LOCK.is_file(), RECIPE_LOCK
    assert lock, "the lock parsed to nothing"


def test_every_required_field_is_present(lock: dict[str, str]) -> None:
    missing = REQUIRED_FIELDS - lock.keys()
    assert not missing, f"missing fields: {sorted(missing)}"


def test_upstream_repo_and_url_agree(lock: dict[str, str]) -> None:
    assert lock["REPO"] == "nebius/nebius-solutions-library", lock["REPO"]
    assert lock["REPO_URL"] == f"https://github.com/{lock['REPO']}", lock["REPO_URL"]


def test_commit_is_a_full_sha_matching_the_pinned_prefix(lock: dict[str, str]) -> None:
    commit = lock["COMMIT"]
    assert COMMIT.fullmatch(commit), f"not a full 40-hex SHA: {commit!r}"
    # The spec, research and plan all quote the commit as `02854da7…`.
    assert commit.startswith("02854da7"), commit
    assert commit == EXPECTED_COMMIT, commit


def test_version_and_subversion_form_the_recipe_version(lock: dict[str, str]) -> None:
    assert lock["VERSION"] == "5.1.0", lock["VERSION"]
    assert re.fullmatch(r"\d+", lock["SUBVERSION"]), lock["SUBVERSION"]
    # The recipe reports itself as `VERSION-SUBVERSION` (data-model.md).
    assert f"{lock['VERSION']}-{lock['SUBVERSION']}" == "5.1.0-1"


def test_archive_format_is_the_reproducible_one(lock: dict[str, str]) -> None:
    # Plain tar, not tar.gz: gzip output depends on the zlib build, the tar
    # stream does not (see the lock's comments). T025 must fetch `--format=tar`
    # and hash the stream it downloads.
    assert lock["ARCHIVE_FORMAT"] == "tar", lock["ARCHIVE_FORMAT"]


def test_tarball_digest_is_well_formed_and_not_a_placeholder(lock: dict[str, str]) -> None:
    digest = lock["TARBALL_SHA256"]
    assert SHA256.fullmatch(digest), f"not a SHA-256: {digest!r}"
    # The fixture in tests/fixtures/versions.json carries a placeholder; a
    # placeholder here would mean the digest was never computed.
    assert digest != "1" * 64, digest


def test_the_lock_documents_how_to_reproduce_the_digest(lock: dict[str, str]) -> None:
    text = RECIPE_LOCK.read_text(encoding="utf-8")
    assert "git archive --format=tar" in text, "the reproduction command is missing"
    assert "sha256sum" in text, "the reproduction command is missing"
