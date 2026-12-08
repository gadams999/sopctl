"""Core operations: one function per CLI command (T015).

The CLI calls only these functions (Constitution VIII, FR-036): every
command in contracts/cli.md § Commands is one function here, taking an
:class:`OpContext` that carries the workspace, the project loader, the
:class:`~sopctl.core.events.EventSink`, the
:class:`~sopctl.core.events.Confirm` callback and the global flags.

The bodies are stubs until their story lands (US1's ``version`` is
implemented; US2 replaces ``auth``/``workspace reset``/``schema``, and so
on). A stub raises :class:`~sopctl.core.errors.OperationFailed` (exit 1),
so nothing half-works silently.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from sopctl.core.errors import OperationFailed
from sopctl.core.events import Confirm, EventSink
from sopctl.core.workspace import Workspace

VERSIONS_PATH = Path("/opt/sopctl/versions.json")
"""The one file ``sopctl version`` reads (T027 writes it at image build).

Everything ``version`` reports comes from this file — no repository checkout,
no network, no workspace (US1 AS1). Tests point here at their fixture via
monkeypatch (T021).
"""


class RecipeVersions(BaseModel):
    """The pinned Soperator recipe as recorded in ``versions.json``."""

    repo: str
    version: str
    subversion: int
    commit: str
    tarball_sha256: str | None = None


class VersionInfo(BaseModel):
    """What ``sopctl version`` reports: image, every pinned tool, the recipe."""

    image: str
    tools: dict[str, str]
    recipe: RecipeVersions


@dataclass(frozen=True)
class OpFlags:
    """The global flags an operation may consult (contracts/cli.md § Global options)."""

    yes: bool = False
    confirm_destroy: str | None = None
    verbose: bool = False
    skip_doctor: bool = False
    dry_run: bool = False


@dataclass
class OpContext:
    """Everything an operation needs; built by the CLI, one per invocation.

    ``workspace`` may be ``None`` until discovery runs (``version`` works
    without a workspace). ``project_loader`` returns the parsed project on
    first call and is cached; ``sink`` receives the streaming events and
    ``confirm`` every confirmation (Constitution VIII).
    """

    workspace: Workspace | None = None
    project_loader: Callable[[], Any] | None = None
    sink: EventSink | None = None
    confirm: Confirm | None = None
    flags: OpFlags = field(default_factory=OpFlags)
    _project: Any = field(default=None, repr=False)

    def project(self) -> Any:
        """The loaded project, via the loader, cached after the first call."""
        if self._project is None and self.project_loader is not None:
            self._project = self.project_loader()
        return self._project

    def require_workspace(self) -> Workspace:
        """The workspace, discovering it if needed (usage error when absent)."""
        if self.workspace is None:
            self.workspace = Workspace.find()
        return self.workspace


def _stub(command: str, **_options: Any) -> Any:
    """The placeholder every unimplemented command raises (exit 1)."""
    raise OperationFailed(f"sopctl {command} is not implemented yet")


# One stub per contracts/cli.md § Commands. Signatures mirror the command's
# options; each story replaces its stubs.


def version(ctx: OpContext, *, versions_path: Path | None = None) -> VersionInfo:
    """``sopctl version`` — image, tool, recipe versions (US1 AS1, T031).

    Reads only ``versions.json`` (``VERSIONS_PATH``, or ``versions_path`` when
    given): the image version, every pinned tool and the recipe version and
    commit. No workspace discovery, no repository checkout, no network.
    """
    path = Path(versions_path) if versions_path is not None else VERSIONS_PATH
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        raise OperationFailed(
            f"cannot read {path}: versions.json is missing or unreadable"
        ) from None
    except json.JSONDecodeError as error:
        raise OperationFailed(f"cannot parse {path}: versions.json is malformed: {error}") from None
    try:
        return VersionInfo.model_validate(raw)
    except ValidationError as error:
        raise OperationFailed(f"{path} is malformed: {error}") from error


def auth(ctx: OpContext, **options: Any) -> Any:
    """``sopctl auth`` — device sign-in, SA, membership, key, profile (US2, T037)."""
    return _stub("auth", **options)


def doctor(ctx: OpContext, **options: Any) -> Any:
    """``sopctl doctor`` — preflight checks (US3, FR-017–020)."""
    return _stub("doctor", **options)


def plan(ctx: OpContext, **options: Any) -> Any:
    """``sopctl plan`` — render overrides, saved-plan summary (US4, FR-021)."""
    return _stub("plan", **options)


def up(ctx: OpContext, **options: Any) -> Any:
    """``sopctl up`` — doctor gate, bootstrap, plan, confirm, apply (US4)."""
    return _stub("up", **options)


def down(ctx: OpContext, **options: Any) -> Any:
    """``sopctl down`` — targeted destroy excluding protected filesystems (US4, FR-025)."""
    return _stub("down", **options)


def state_unlock(ctx: OpContext, **options: Any) -> Any:
    """``sopctl state unlock`` — clear a stale state lock (US4, R9)."""
    return _stub("state unlock", **options)


def verify(ctx: OpContext, **options: Any) -> Any:
    """``sopctl verify`` — cluster readiness including multi-node NCCL (US5)."""
    return _stub("verify", **options)


def data_stage(ctx: OpContext, **options: Any) -> Any:
    """``sopctl data stage`` — stage job datasets into the shared cache (US6)."""
    return _stub("data stage", **options)


def run(ctx: OpContext, **options: Any) -> Any:
    """``sopctl run`` — validate, render, snapshot, stage, submit, follow (US6)."""
    return _stub("run", **options)


def status(ctx: OpContext, **options: Any) -> Any:
    """``sopctl status`` — queue and run state (US6, FR-033)."""
    return _stub("status", **options)


def logs(ctx: OpContext, **options: Any) -> Any:
    """``sopctl logs`` — print or follow job output (US6, FR-033)."""
    return _stub("logs", **options)


def runs(ctx: OpContext, **options: Any) -> Any:
    """``sopctl runs`` — list run records (US6, FR-033)."""
    return _stub("runs", **options)


def cancel(ctx: OpContext, **options: Any) -> Any:
    """``sopctl cancel`` — scancel after confirmation, finalize record (US6, FR-033)."""
    return _stub("cancel", **options)


def workspace_reset(ctx: OpContext, **options: Any) -> Any:
    """``sopctl workspace reset`` — delete only ``.sopctl/`` (US2, FR-008a)."""
    return _stub("workspace reset", **options)


def schema(ctx: OpContext, **options: Any) -> Any:
    """``sopctl schema {project,job,run-record}`` — print a JSON Schema."""
    return _stub("schema", **options)


COMMANDS: tuple[Callable[..., Any], ...] = (
    version,
    auth,
    doctor,
    plan,
    up,
    down,
    state_unlock,
    verify,
    data_stage,
    run,
    status,
    logs,
    runs,
    cancel,
    workspace_reset,
    schema,
)
"""One entry per contracts/cli.md § Commands; each story replaces its stubs."""
