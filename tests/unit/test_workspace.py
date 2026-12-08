"""Unit tests for workspace discovery and the .sopctl layout (T012; FR-006)."""

import os
from pathlib import Path

import pytest

from sopctl.core.errors import ValidationFailed
from sopctl.core.workspace import GENERATED_SUBDIRS, Workspace


@pytest.fixture
def outer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A workspace root with sopctl.yaml, and cwd inside a nested subdirectory."""
    root = tmp_path / "ws"
    (root / "deep" / "nested").mkdir(parents=True)
    (root / "sopctl.yaml").write_text("version: 1\nname: demo\n")
    monkeypatch.chdir(root / "deep" / "nested")
    monkeypatch.delenv("SOPCTL_PROJECT", raising=False)
    return root


class TestDiscovery:
    def test_finds_workspace_by_walking_up(self, outer: Path) -> None:
        ws = Workspace.find()
        assert ws.root == outer.resolve()
        assert ws.sopctl_yaml == outer / "sopctl.yaml"

    def test_explicit_project_wins_over_walk_up(self, outer: Path, tmp_path: Path) -> None:
        other = tmp_path / "other"
        other.mkdir()
        (other / "sopctl.yaml").write_text("version: 1\nname: other\n")
        ws = Workspace.find(other)
        assert ws.root == other.resolve()

    def test_sopctl_project_env_is_used(self, outer: Path, tmp_path: Path, monkeypatch) -> None:
        other = tmp_path / "other"
        other.mkdir()
        (other / "sopctl.yaml").write_text("version: 1\nname: other\n")
        monkeypatch.setenv("SOPCTL_PROJECT", str(other))
        ws = Workspace.find()
        assert ws.root == other.resolve()

    def test_explicit_project_without_yaml_refuses(self, tmp_path: Path) -> None:
        empty = tmp_path / "empty"
        empty.mkdir()
        with pytest.raises(ValidationFailed):
            Workspace.find(empty)

    def test_no_yaml_anywhere_refuses(self, tmp_path: Path, monkeypatch) -> None:
        bare = tmp_path / "bare"
        bare.mkdir()
        monkeypatch.chdir(bare)
        with pytest.raises(ValidationFailed, match="sopctl.yaml"):
            Workspace.find()


class TestLayout:
    def test_path_helpers(self, outer: Path) -> None:
        ws = Workspace.find()
        assert ws.sopctl_dir == outer / ".sopctl"
        assert ws.tf_dir == outer / ".sopctl" / "tf"
        assert ws.stages_dir == outer / ".sopctl" / "stages"
        assert ws.plans_dir == outer / ".sopctl" / "plans"
        assert ws.logs_dir == outer / ".sopctl" / "logs"
        assert ws.runs_dir == outer / ".sopctl" / "runs"
        assert not ws.sopctl_dir.exists()  # helpers do not create anything

    def test_ensure_creates_layout_and_gitignore(self, outer: Path) -> None:
        ws = Workspace.find()
        sopctl = ws.ensure()
        assert sopctl == outer / ".sopctl"
        assert sopctl.is_dir()
        for name in GENERATED_SUBDIRS:
            assert (sopctl / name).is_dir()
        gitignore = sopctl / ".gitignore"
        assert gitignore.is_file()
        assert gitignore.read_text() == "*\n"  # FR-006: everything under it is ignored

    def test_ensure_is_idempotent_and_keeps_existing_files(self, outer: Path) -> None:
        ws = Workspace.find()
        ws.ensure()
        marker = ws.sopctl_dir / "stages" / "up.json"
        marker.write_text("{}")
        ws.ensure()  # second call must not delete generated files
        assert marker.read_text() == "{}"
        assert (ws.sopctl_dir / ".gitignore").read_text() == "*\n"

    def test_generated_path_returns_path_without_creating_the_file(self, outer: Path) -> None:
        ws = Workspace.find()
        path = ws.generated_path("logs", "up-20261207.log")
        assert path == outer / ".sopctl" / "logs" / "up-20261207.log"
        assert path.parent.is_dir()  # layout ensured
        assert not path.exists()  # the file itself is not created

    def test_root_is_resolved(self, tmp_path: Path, monkeypatch) -> None:
        link = tmp_path / "link"
        link.symlink_to(outer_target := tmp_path / "real")
        (outer_target / "sub").mkdir(parents=True)
        (outer_target / "sopctl.yaml").write_text("version: 1\n")
        monkeypatch.chdir(tmp_path)
        ws = Workspace.find(link / "sub" / "..")
        assert ws.root == outer_target.resolve()
        assert not os.path.islink(str(ws.root))
