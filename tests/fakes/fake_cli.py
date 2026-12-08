#!/usr/bin/env python3
"""Fixture-driven fake for the pinned CLIs (T016).

``fake_cli.py <tool> [args…]`` matches ``args`` against the rules in
``<fixtures>/<tool>/*.yaml``, prints the recorded stdout/stderr and exit
code, and appends every call as one JSON line to ``$SOPCTL_FAKE_LOG``.

Fixtures live in ``tests/fakes/fixtures/<tool>/`` by default; set
``SOPCTL_FIXTURES_DIR`` to override the parent directory (tests use this for
temporary rule sets).

Rule file — a YAML list, or a single mapping:

    - name: whoami                      # human label, for failure messages
      match:
        argv: ["iam", "whoami"]         # exact argv after the tool name, or
        argv_prefix: ["storage"]        # argv starts with this
      stdout: |                         # printed verbatim (default: "")
        tenant_id: tenant-abc
      stderr: ""                        # printed verbatim (default: "")
      exit_code: 0                      # default: 0

The first rule in filename order (then document order) wins. An unmatched
argv exits 1 with "no matching rule" on stderr, so a test can never pass by
accidentally replaying the wrong fixture.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

_DEFAULT_FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _load_rules(rules_dir: Path) -> list[dict[str, Any]]:
    yaml = YAML(typ="safe")
    rules: list[dict[str, Any]] = []
    for path in sorted(rules_dir.glob("*.yaml")):
        data = yaml.load(path.read_text())
        if data is None:
            continue
        if isinstance(data, dict):
            data = [data]
        for rule in data:
            rule = dict(rule)
            rule["_file"] = path.name
            rules.append(rule)
    return rules


def _matches(rule: dict[str, Any], argv: list[str]) -> bool:
    match = rule.get("match") or {}
    if "argv" in match:
        return list(match["argv"]) == argv
    if "argv_prefix" in match:
        prefix = list(match["argv_prefix"])
        return argv[: len(prefix)] == prefix
    return False


def _log_call(tool: str, argv: list[str]) -> None:
    log_path = os.environ.get("SOPCTL_FAKE_LOG")
    if not log_path:
        return
    entry = {"tool": tool, "argv": argv, "cwd": os.getcwd()}
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


def main(argv: list[str]) -> int:
    if len(argv) < 1:
        print("usage: fake_cli.py <tool> [args…]", file=sys.stderr)
        return 2
    tool, args = argv[0], argv[1:]

    fixtures_dir = Path(os.environ.get("SOPCTL_FIXTURES_DIR", str(_DEFAULT_FIXTURES)))
    rules_dir = fixtures_dir / tool
    _log_call(tool, args)

    if not rules_dir.is_dir():
        print(f"fake_cli: no fixtures for {tool!r} ({rules_dir})", file=sys.stderr)
        return 1
    for rule in _load_rules(rules_dir):
        if _matches(rule, args):
            sys.stdout.write(str(rule.get("stdout") or ""))
            sys.stdout.flush()
            sys.stderr.write(str(rule.get("stderr") or ""))
            sys.stderr.flush()
            return int(rule.get("exit_code", 0))
    print(
        f"fake_cli: no matching rule for {tool} {' '.join(args)!r} in {rules_dir}",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
