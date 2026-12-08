"""``/opt/sopctl/versions.json`` and the runtime wiring it depends on (T027).

The installed container reads exactly one record of what the image pins:
``/opt/sopctl/versions.json``, generated at build time by
``image/write_versions.py`` from ``image/tools.lock`` and the shipped pins
(research R3). ``sopctl version`` (T031) is tested against
``tests/fixtures/versions.json``, which stands in for that generated file.

These tests are offline by construction: they run the generator against the
repo's own locks, check the Containerfile wiring by reading it, and scan the
shipped files for anything credential-shaped (FR-005). No network, no image
build.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
CONTAINERFILE = REPO / "image" / "Containerfile"
WRITE_VERSIONS = REPO / "image" / "write_versions.py"
PYPROJECT = REPO / "pyproject.toml"
TOOLS_LOCK = REPO / "image" / "tools.lock"
RECIPE_LOCK = REPO / "recipe" / "recipe.lock"
FIXTURE = REPO / "tests" / "fixtures" / "versions.json"

# The files the installed container receives from the repository (FR-005: none
# of them may carry a credential).
SHIPPED = [
    CONTAINERFILE,
    WRITE_VERSIONS,
    TOOLS_LOCK,
    RECIPE_LOCK,
    REPO / "recipe" / "terraform.lock.hcl",
    REPO / "recipe" / "sopctl_overrides.tftest.hcl",
]

CREDENTIAL = re.compile(
    r"(?i)(token|secret|passw|api[_-]?key|credential|private[_-]?key)[\"']?\s*[=:]\s*\S"
)


@pytest.fixture(scope="module")
def generated(tmp_path_factory) -> dict:
    import importlib.util

    spec = importlib.util.spec_from_file_location("write_versions", WRITE_VERSIONS)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.build_versions(PYPROJECT, TOOLS_LOCK, RECIPE_LOCK)


# --- the generator ------------------------------------------------------------


def test_versions_json_shape_matches_the_fixture(generated: dict) -> None:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    # The fixture carries a leading "_comment" the generated file does not.
    assert set(generated) == {"image", "tools", "recipe"}
    assert {k for k in fixture if not k.startswith("_")} == set(generated)
    assert set(generated["tools"]) == set(fixture["tools"])
    assert set(generated["recipe"]) == set(fixture["recipe"])


def test_versions_json_reports_the_repo_pins(generated: dict) -> None:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    with PYPROJECT.open("rb") as handle:
        assert generated["image"] == tomllib.load(handle)["project"]["version"]

    lock = dict(
        line.strip().split("=", 1)
        for line in TOOLS_LOCK.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    )
    for name, value in generated["tools"].items():
        prefix = next(k for k, v in _tool_names().items() if v == name)
        assert value == lock[f"{prefix}_VERSION"], name

    assert generated["recipe"]["repo"] == "nebius/nebius-solutions-library"
    assert generated["recipe"]["version"] == "5.1.0"
    assert generated["recipe"]["subversion"] == 1
    # The fixture carries a placeholder commit and digest (T021); the generated
    # file must carry the real ones from recipe/recipe.lock (T023).
    assert re.fullmatch(r"[0-9a-f]{40}", generated["recipe"]["commit"])
    assert generated["recipe"]["commit"] != fixture["recipe"]["commit"]
    assert re.fullmatch(r"[0-9a-f]{64}", generated["recipe"]["tarball_sha256"])


def _tool_names() -> dict[str, str]:
    import importlib.util

    spec = importlib.util.spec_from_file_location("write_versions", WRITE_VERSIONS)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.TOOLS


# --- the Containerfile wiring --------------------------------------------------


def test_containerfile_mirrors_the_locked_providers() -> None:
    text = CONTAINERFILE.read_text(encoding="utf-8")
    assert "terraform providers mirror /opt/sopctl/tf-mirror" in text
    assert "recipe/terraform.lock.hcl" in text


def test_containerfile_points_terraform_at_the_offline_mirror() -> None:
    text = CONTAINERFILE.read_text(encoding="utf-8")
    assert "TF_CLI_CONFIG_FILE=/opt/sopctl/terraformrc" in text
    assert "filesystem_mirror" in text
    assert 'path = "/opt/sopctl/tf-mirror"' in text
    # The registry namespace is excluded from direct downloads, so init cannot
    # silently reach the network.
    assert 'exclude = ["registry.terraform.io/*/*"]' in text


def test_containerfile_ships_the_pins_outside_the_recipe_tree() -> None:
    text = CONTAINERFILE.read_text(encoding="utf-8")
    for pin in ("recipe.lock", "terraform.lock.hcl", "sopctl_overrides.tftest.hcl"):
        assert pin in text, pin
    # The pins land in /opt/sopctl/pins/, never inside /opt/sopctl/recipe/, so
    # the upstream manifest stays upstream-only (research R3).
    assert "/opt/sopctl/pins/" in text
    # A COPY whose source names the pins and whose destination is the pins dir;
    # line continuations are folded so the check sees the whole instruction.
    folded = text.replace("\\\n", " ")
    assert re.search(r"COPY[^\n]*recipe\.lock[^\n]*/opt/sopctl/pins/", folded)


def test_containerfile_writes_versions_json_from_the_locks() -> None:
    text = CONTAINERFILE.read_text(encoding="utf-8")
    assert "write_versions.py" in text
    assert "--out /opt/sopctl/versions.json" in text
    assert "--tools-lock" in text
    assert "--recipe-lock /opt/sopctl/pins/recipe.lock" in text


# --- FR-005: no credentials in anything that ships ----------------------------


@pytest.mark.parametrize("path", SHIPPED, ids=lambda p: p.name)
def test_no_credentials_are_baked_into_shipped_files(path: Path) -> None:
    assert path.is_file(), path
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if line.lstrip().startswith("#"):
            continue
        assert not CREDENTIAL.search(line), f"{path.name}:{number}: {line!r}"
