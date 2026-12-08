"""Write ``/opt/sopctl/versions.json`` at image build time (T027; research R3).

``sopctl version`` (T031) reads this one file; it is the only record inside the
installed container of what the image pins. It is generated — never hand-edited —
from the three sources the image already ships:

* ``image/tools.lock`` — every tool pin (T022);
* ``/opt/sopctl/pins/recipe.lock`` — the pinned upstream recipe (T023);
* the image version, read from ``pyproject.toml``.

The tool names and the JSON shape are the contract ``tests/unit/test_version.py``
and ``tests/fixtures/versions.json`` pin down. No credentials appear here or may
ever appear in the inputs (FR-005).
"""

from __future__ import annotations

import argparse
import json
import re
import tomllib
from pathlib import Path

# Lock variable prefix -> the name `sopctl version` reports for it. Kept in
# step with tests/unit/test_tools_lock.py, which enforces the same mapping.
TOOLS: dict[str, str] = {
    "UV": "uv",
    "TERRAFORM": "terraform",
    "KUBECTL": "kubectl",
    "NEBIUS": "nebius",
    "RCLONE": "rclone",
    "AWSCLI": "aws-cli",
    "CRANE": "crane",
    "PYTHON314": "python",
    "JQ": "jq",
    "COREUTILS": "coreutils",
    "BASH": "bash",
    "OPENSSH_CLIENT": "openssh-client",
    "GIT": "git",
}

_ASSIGNMENT = re.compile(r"([A-Za-z0-9_]+)=(.*)")


def parse_lock(path: Path) -> dict[str, str]:
    """Parse a lock the way the Containerfile sources it: ``NAME=value`` lines."""
    values: dict[str, str] = {}
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _ASSIGNMENT.fullmatch(stripped)
        if not match:
            raise SystemExit(f"{path}:{number}: not a NAME=value assignment: {stripped!r}")
        values[match.group(1)] = match.group(2)
    return values


def build_versions(pyproject: Path, tools_lock: Path, recipe_lock: Path) -> dict:
    tools = {name: parse_lock(tools_lock)[f"{prefix}_VERSION"] for prefix, name in TOOLS.items()}
    recipe = parse_lock(recipe_lock)
    with pyproject.open("rb") as handle:
        image_version = tomllib.load(handle)["project"]["version"]
    return {
        "image": image_version,
        "tools": tools,
        "recipe": {
            "repo": recipe["REPO"],
            "version": recipe["VERSION"],
            "subversion": int(recipe["SUBVERSION"]),
            "commit": recipe["COMMIT"],
            "tarball_sha256": recipe["TARBALL_SHA256"],
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pyproject", type=Path, required=True)
    parser.add_argument("--tools-lock", type=Path, required=True)
    parser.add_argument("--recipe-lock", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    versions = build_versions(args.pyproject, args.tools_lock, args.recipe_lock)
    args.out.write_text(json.dumps(versions, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
