"""Workspace discovery and the ``.sopctl/`` layout (T012; FR-006).

One project per workspace: ``sopctl.yaml`` at the workspace root, found by
walking up from the current directory or given explicitly (``--project`` /
``SOPCTL_PROJECT``, contracts/cli.md § Global options). Everything sopctl
generates lives under ``.sopctl/`` in the workspace, which is git-ignored
with a ``*`` written on first use.

``LocalIdentity`` (FR-008a) is added in US2.
"""

from __future__ import annotations

import os
from pathlib import Path

from sopctl.core.errors import ValidationFailed

PROJECT_FILE = "sopctl.yaml"
SOPCTL_DIR = ".sopctl"
GENERATED_SUBDIRS = ("tf", "stages", "plans", "logs", "runs")
"""Generated subdirectories of ``.sopctl/`` (plan.md § Project Structure)."""

_GITIGNORE = "*\n"
"""FR-006: everything sopctl generates under ``.sopctl/`` is git-ignored."""


class Workspace:
    """The directory holding ``sopctl.yaml`` and its generated state."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).resolve()

    @classmethod
    def find(cls, project: Path | str | None = None) -> Workspace:
        """Locate the workspace.

        Order: the explicit ``project`` argument (``--project``), then the
        ``SOPCTL_PROJECT`` environment variable, then a walk up from the
        current directory. Anything else is a usage error (exit 2).
        """
        explicit = project or os.environ.get("SOPCTL_PROJECT")
        if explicit:
            root = Path(explicit)
            if not (root / PROJECT_FILE).is_file():
                raise ValidationFailed(
                    f"no {PROJECT_FILE} in {root}; --project must name a workspace root",
                    field="--project",
                )
            return cls(root)
        for candidate in (Path.cwd(), *Path.cwd().parents):
            if (candidate / PROJECT_FILE).is_file():
                return cls(candidate)
        raise ValidationFailed(
            f"no {PROJECT_FILE} found in this directory or its parents; "
            "use --project or SOPCTL_PROJECT",
            field="--project",
        )

    # --- paths (these never create anything) ------------------------------

    @property
    def sopctl_yaml(self) -> Path:
        return self.root / PROJECT_FILE

    @property
    def sopctl_dir(self) -> Path:
        return self.root / SOPCTL_DIR

    @property
    def tf_dir(self) -> Path:
        """Materialized recipe tree (T052)."""
        return self.sopctl_dir / "tf"

    @property
    def stages_dir(self) -> Path:
        """Stage records for up/down resume (T052 area, data-model StageRecord)."""
        return self.sopctl_dir / "stages"

    @property
    def plans_dir(self) -> Path:
        """Saved Terraform plans."""
        return self.sopctl_dir / "plans"

    @property
    def logs_dir(self) -> Path:
        """Stage logs (FR-024)."""
        return self.sopctl_dir / "logs"

    @property
    def runs_dir(self) -> Path:
        """Local copies of run records."""
        return self.sopctl_dir / "runs"

    # --- writing ------------------------------------------------------------

    def ensure(self) -> Path:
        """Create the ``.sopctl/`` layout on first write (FR-006).

        Idempotent: existing generated files and a hand-edited ``.gitignore``
        are never touched. Returns the ``.sopctl/`` directory.
        """
        sopctl = self.sopctl_dir
        sopctl.mkdir(parents=True, exist_ok=True)
        for name in GENERATED_SUBDIRS:
            (sopctl / name).mkdir(exist_ok=True)
        gitignore = sopctl / ".gitignore"
        if not gitignore.exists():
            gitignore.write_text(_GITIGNORE)
        return sopctl

    def generated_path(self, *parts: str) -> Path:
        """A path under ``.sopctl/``, ensuring the layout exists.

        The file itself is not created; callers write through it.
        """
        self.ensure()
        return self.sopctl_dir.joinpath(*parts)
