"""Shared test fixtures (T017).

- ``live`` tests are skipped unless ``SOPCTL_LIVE=1`` (Constitution V).
- ``temp_workspace``: a temporary workspace root with a ``sopctl.yaml`` stub.
- ``moto_s3_server``: a moto S3 server; the endpoint URL is passed to the
  storage code instead of a real endpoint (research R19).
- ``fake_cloud``: the fake CLIs from ``tests/fakes/bin`` first on ``PATH``,
  with every call appended to a per-test call log.
- ``canary_secrets``: canary values registered with the process-wide
  Redactor, for the redaction and canary-scan tests (SC-009).
"""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
FAKE_BIN = REPO_ROOT / "tests" / "fakes" / "bin"


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Live tests are opt-in: they only run with SOPCTL_LIVE=1."""
    if os.environ.get("SOPCTL_LIVE") == "1":
        return
    skip_live = pytest.mark.skip(reason="live tests require SOPCTL_LIVE=1")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip_live)


@pytest.fixture
def temp_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A workspace root holding a minimal ``sopctl.yaml`` stub."""
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "sopctl.yaml").write_text("version: 1\nname: demo\nenvironment: dev\n")
    monkeypatch.delenv("SOPCTL_PROJECT", raising=False)
    return root


@pytest.fixture
def moto_s3_server() -> str:
    """A moto S3 server in thread mode; yields its endpoint URL."""
    pytest.importorskip("moto")
    from moto.server import ThreadedMotoServer

    server = ThreadedMotoServer(ip_address="127.0.0.1", port=0, verbose=False)
    server.start()
    try:
        host, port = server.get_host_and_port()
        yield f"http://{host}:{port}"
    finally:
        server.stop()


@pytest.fixture
def fake_cloud(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """Fake CLIs first on PATH; ``calls(tool=None)`` reads the call log."""
    log_path = tmp_path / "fake-calls.jsonl"
    monkeypatch.setenv("SOPCTL_FAKES_DIR", str(FAKE_BIN))
    monkeypatch.setenv("SOPCTL_FAKE_LOG", str(log_path))
    monkeypatch.setenv("PATH", f"{FAKE_BIN}{os.pathsep}{os.environ['PATH']}")

    def calls(tool: str | None = None) -> list[dict]:
        if not log_path.exists():
            return []
        entries = [json.loads(line) for line in log_path.read_text().splitlines()]
        return [entry for entry in entries if tool is None or entry["tool"] == tool]

    return SimpleNamespace(log_path=log_path, calls=calls)


@pytest.fixture
def canary_secrets() -> tuple[str, ...]:
    """Fresh canary values registered with the process-wide Redactor."""
    from sopctl.core.redact import get_redactor

    values = tuple(f"sopctl-canary-{uuid.uuid4().hex}" for _ in range(3))
    for value in values:
        get_redactor().register(value)
    return values
