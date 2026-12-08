"""``recipe/terraform.lock.hcl`` locks every provider for both architectures (T026).

The upstream recipe ships no provider lock file; Constitution II requires one,
so sopctl generates and commits ``recipe/terraform.lock.hcl`` with
``terraform providers lock -platform=linux_amd64 -platform=linux_arm64``
against ``soperator/installations/example`` of the pinned recipe. The image
build (T027) mirrors exactly these providers and the container's ``init`` is
offline against that mirror — a provider missing a platform hash, or missing
entirely, breaks either the mirror or the locked ``init`` on one of the two
supported architectures.

These tests parse the file only — no network, no terraform binary — so they
run in the ordinary ``pytest -m "not live"`` suite.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

LOCK = Path(__file__).resolve().parents[2] / "recipe" / "terraform.lock.hcl"

PROVIDER_BLOCK = re.compile(r'^provider "(?P<source>[\w./-]+)" \{(?P<body>.*?)^\}', re.M | re.S)
H1 = re.compile(r'^\s*"h1:[\w+/=]+"', re.M)
ZH = re.compile(r'^\s*"zh:[0-9a-f]{64}"', re.M)

# Providers the example installation and its modules require. The nebius
# provider is the one the whole stack runs on; the rest come in through the
# recipe's modules.
EXPECTED_SOURCES = {
    "registry.terraform.io/dstaroff/units",
    "registry.terraform.io/fluxcd/flux",
    "registry.terraform.io/hashicorp/helm",
    "registry.terraform.io/hashicorp/kubernetes",
    "registry.terraform.io/hashicorp/local",
    "registry.terraform.io/nebius/nebius",
    "registry.terraform.io/random-things/string-functions",
}


def _providers() -> dict[str, str]:
    text = LOCK.read_text(encoding="utf-8")
    return {m.group("source"): m.group("body") for m in PROVIDER_BLOCK.finditer(text)}


@pytest.fixture(scope="module")
def providers() -> dict[str, str]:
    return _providers()


def test_the_lock_file_exists_and_parses(providers: dict[str, str]) -> None:
    assert LOCK.is_file(), LOCK
    assert providers, "the lock parsed to no providers"


def test_every_provider_the_recipe_needs_is_locked(providers: dict[str, str]) -> None:
    missing = EXPECTED_SOURCES - providers.keys()
    extra = providers.keys() - EXPECTED_SOURCES
    assert not missing, f"missing providers: {sorted(missing)}"
    assert not extra, f"unexpected providers: {sorted(extra)}"


@pytest.mark.parametrize("source", sorted(EXPECTED_SOURCES))
def test_each_provider_pins_a_version_and_both_platform_hashes(
    source: str, providers: dict[str, str]
) -> None:
    body = providers[source]
    assert re.search(r'^\s*version\s*=\s*"[^"]+"', body, re.M), f"{source}: no pinned version"
    # `providers lock -platform=linux_amd64 -platform=linux_arm64` records one
    # `h1:` hash per platform; anything fewer means one arch is unlocked.
    h1 = H1.findall(body)
    assert len(h1) == 2, f"{source}: expected 2 platform hashes, found {len(h1)}"
    # And a full set of zip hashes for both platforms, so the mirror can be
    # verified as well as the extracted binary.
    assert len(ZH.findall(body)) >= 2, f"{source}: no zip hashes"


def test_the_nebius_provider_is_the_one_the_recipe_requires(providers: dict[str, str]) -> None:
    body = providers["registry.terraform.io/nebius/nebius"]
    # installations/example requires `>= 0.6.23` (its terraform.tf).
    assert ">= 0.6.23" in body or re.search(r'version\s*=\s*"0\.', body), body


def test_the_lock_documents_its_provenance_and_regeneration() -> None:
    text = LOCK.read_text(encoding="utf-8")
    assert "terraform providers lock" in text, "the generating command is missing"
    assert "-platform=linux_amd64" in text and "-platform=linux_arm64" in text, (
        "both platforms must be named in the header"
    )
