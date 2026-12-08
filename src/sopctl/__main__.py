"""Entry point for ``python -m sopctl`` and the ``sopctl`` console script.

When ``SOPCTL_FAKE_CLOUD=1`` is set, the fake-CLI directory is prepended to
``PATH`` so the pinned-tool subprocess runner picks up the test fakes instead
of real binaries (tests/fakes; conftest sets this for fake-cloud fixtures).
"""

import os
import sys
from pathlib import Path


def _enable_fake_cloud() -> None:
    fakes_dir = os.environ.get("SOPCTL_FAKES_DIR")
    if not fakes_dir:
        # Default: tests/fakes/bin in the repository checkout the package
        # lives in (src/sopctl/__main__.py -> repo root is two levels up).
        candidate = Path(__file__).resolve().parents[2] / "tests" / "fakes" / "bin"
        fakes_dir = str(candidate) if candidate.is_dir() else ""
    if fakes_dir and Path(fakes_dir).is_dir():
        os.environ["PATH"] = f"{fakes_dir}{os.pathsep}{os.environ.get('PATH', '')}"
    else:
        print(
            f"sopctl: SOPCTL_FAKE_CLOUD=1 but no fake-CLI directory found"
            f" (looked in {fakes_dir or '<repo>/tests/fakes/bin'})",
            file=sys.stderr,
        )
        sys.exit(2)


def main() -> int:
    if os.environ.get("SOPCTL_FAKE_CLOUD") == "1":
        _enable_fake_cloud()
    from sopctl.cli.app import main as app_main

    return app_main()


if __name__ == "__main__":
    sys.exit(main())
