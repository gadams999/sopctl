"""Unit tests for ``sopctl version`` (T021; US1 AS1, quickstart scenario 1).

``version`` reads one file — ``/opt/sopctl/versions.json``, written at image build time
from ``recipe/recipe.lock`` (research R3) — and reports the image version, every pinned
tool and the pinned Soperator recipe version and commit. It needs no workspace, no
repository checkout and no network (US1 AS1).

These tests are the specification ``ops.version`` and the ``version`` command (T031) must
satisfy. They are red against the T015 stub, so the whole module is ``xfail(strict=True)``
until T031 lands and removes that marker; a strict marker turns a half-landed
implementation into a loud XPASS failure rather than a silent pass.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from sopctl.cli.app import app
from sopctl.core import ops
from sopctl.core.errors import SopctlError
from sopctl.core.ops import OpContext
from sopctl.core.workspace import Workspace

VERSIONS_JSON = Path(__file__).resolve().parents[1] / "fixtures" / "versions.json"

# The pinned tools the image must report (image/tools.lock, T022).
EXPECTED_TOOLS = {
    "aws-cli",
    "bash",
    "coreutils",
    "crane",
    "git",
    "jq",
    "kubectl",
    "nebius",
    "openssh-client",
    "python",
    "rclone",
    "terraform",
    "uv",
}

IMAGE_VERSION = "0.1.0"
REPO = "nebius/nebius-solutions-library"
RECIPE_VERSION = "5.1.0"
RECIPE_SUBVERSION = 1
RECIPE_COMMIT = "02854da7c1f4e5b6a7d8e9f0a1b2c3d4e5f60718"
# quickstart scenario 1: `version-subversion (commit[:8])`.
RECIPE_LINE = f"recipe {RECIPE_VERSION}-{RECIPE_SUBVERSION} ({RECIPE_COMMIT[:8]})"

runner = CliRunner()

pytestmark = pytest.mark.xfail(
    strict=True,
    reason="T031 implements ops.version and src/sopctl/cli/commands/version.py",
)


def _fixture() -> dict:
    return json.loads(VERSIONS_JSON.read_text(encoding="utf-8"))


def _version(ctx: OpContext | None = None, **kwargs) -> object:
    return ops.version(ctx if ctx is not None else OpContext(), **kwargs)


def _patched(monkeypatch: pytest.MonkeyPatch) -> None:
    """Point the CLI at the fixture instead of the image's own versions file."""
    monkeypatch.setattr(ops, "VERSIONS_PATH", VERSIONS_JSON)
    monkeypatch.delenv("SOPCTL_PROJECT", raising=False)


# --- the reported versions --------------------------------------------------


def test_version_reports_every_pinned_tool_in_versions_json() -> None:
    info = _version(versions_path=VERSIONS_JSON)
    assert set(info.tools) == EXPECTED_TOOLS
    assert info.tools == _fixture()["tools"]


def test_version_reports_the_image_version() -> None:
    info = _version(versions_path=VERSIONS_JSON)
    assert info.image == IMAGE_VERSION


def test_version_reports_the_recipe_version_and_commit() -> None:
    info = _version(versions_path=VERSIONS_JSON).recipe
    assert info.repo == REPO
    assert info.version == RECIPE_VERSION
    assert info.subversion == RECIPE_SUBVERSION
    # The full commit, not the eight characters the human form abbreviates to.
    assert info.commit == RECIPE_COMMIT


# --- no workspace, no repository checkout ----------------------------------


def test_version_works_without_a_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # A directory outside any workspace and outside the sopctl repository.
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SOPCTL_PROJECT", raising=False)
    with pytest.raises(SopctlError):
        Workspace.find()  # the workspace really is missing

    ctx = OpContext()
    info = _version(ctx, versions_path=VERSIONS_JSON)
    assert info.image == IMAGE_VERSION
    # Discovery was never needed.
    assert ctx.workspace is None


# --- the command line ------------------------------------------------------


def test_version_human_form_lists_every_tool_and_the_recipe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patched(monkeypatch)
    result = runner.invoke(app, ["--no-color", "version"])
    assert result.exit_code == 0, result.output
    for tool in EXPECTED_TOOLS:
        assert tool in result.output
    assert RECIPE_LINE in result.output


def test_version_json_form_is_one_result_envelope(monkeypatch: pytest.MonkeyPatch) -> None:
    _patched(monkeypatch)
    result = runner.invoke(app, ["--json", "version"])
    assert result.exit_code == 0, result.output
    envelope = json.loads(result.output)
    assert envelope["schema"] == "sopctl.result/v1"
    assert envelope["command"] == "version"
    assert envelope["ok"] is True
    assert envelope["errors"] == []
    # No workspace was needed, so no project travels with the envelope.
    assert envelope["project"] is None

    result = envelope["result"]
    assert result["image"] == IMAGE_VERSION
    assert set(result["tools"]) == EXPECTED_TOOLS
    assert result["tools"] == _fixture()["tools"]
    recipe = result["recipe"]
    assert recipe["version"] == RECIPE_VERSION
    assert recipe["subversion"] == RECIPE_SUBVERSION
    assert recipe["commit"] == RECIPE_COMMIT


def test_version_json_form_works_without_a_workspace(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _patched(monkeypatch)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["--json", "version"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["ok"] is True


def test_version_without_a_versions_file_fails_clearly(tmp_path: Path) -> None:
    # Outside the container there is no /opt/sopctl/versions.json: a sopctl
    # error naming the file it wanted, not a traceback and not a bare stub.
    with pytest.raises(SopctlError, match="versions.json"):
        ops.version(OpContext(), versions_path=tmp_path / "absent" / "versions.json")
