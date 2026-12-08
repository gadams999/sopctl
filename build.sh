#!/bin/sh
# build.sh — build the sopctl image and run its checks/tests inside it.
#
#   ./build.sh image      build the image for this host's architecture
#   ./build.sh test       ruff check, ruff format --check, pytest (not live)
#                         in the dev stage
#   ./build.sh test-live  opt-in live tests (SOPCTL_LIVE=1)
#
# Container runtime: Podman is preferred; Docker works. Set SOPCTL_RUNTIME
# to pick one explicitly.
#
# `image` builds for the host's own architecture only: no --platform list, no
# emulation, and there is no `push` command. Multi-arch builds and publishing
# belong to a later CI/CD feature (FR-002; contracts/launcher.md § Build).
set -eu

usage() {
    sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'
    exit "${1:-0}"
}

[ $# -ge 1 ] || usage 1
case "$1" in
    image | test | test-live) command_name=$1 ;;
    -h | --help) usage 0 ;;
    *) echo "build.sh: unknown command: $1" >&2; usage 1 ;;
esac

# --- runtime detection (Podman preferred, SOPCTL_RUNTIME overrides) -------
if [ -n "${SOPCTL_RUNTIME:-}" ]; then
    RUNTIME=$SOPCTL_RUNTIME
elif command -v podman >/dev/null 2>&1; then
    RUNTIME=podman
elif command -v docker >/dev/null 2>&1; then
    RUNTIME=docker
else
    echo "build.sh: no container runtime found; install Podman or Docker" >&2
    exit 1
fi
command -v "$RUNTIME" >/dev/null 2>&1 || {
    echo "build.sh: SOPCTL_RUNTIME=$RUNTIME not found" >&2
    exit 1
}

repo_root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)

# Version comes from pyproject.toml (single source of truth).
version=$(sed -n 's/^version = "\([^"]*\)"$/\1/p' "$repo_root/pyproject.toml" | head -n1)
[ -n "$version" ] || { echo "build.sh: could not read version from pyproject.toml" >&2; exit 1; }
image_ref="localhost/sopctl:$version"

case "$command_name" in
    image)
        # Native architecture only: no --platform list, no emulation.
        # Multi-arch builds and publishing belong to a later CI/CD feature.
        cd "$repo_root"
        exec "$RUNTIME" build -f image/Containerfile --target runtime -t "$image_ref" .
        ;;
    test)
        cd "$repo_root"
        "$RUNTIME" build -f image/Containerfile --target dev -t "$image_ref-dev" .
        exec "$RUNTIME" run --rm \
            -v "$repo_root:/src" \
            -w /src \
            --entrypoint sh "$image_ref-dev" -c '
                set -eu
                ruff check .
                ruff format --check .
                pytest -m "not live"
            '
        ;;
    test-live)
        cd "$repo_root"
        "$RUNTIME" build -f image/Containerfile --target dev -t "$image_ref-dev" .
        exec "$RUNTIME" run --rm \
            -v "$repo_root:/src" \
            -w /src \
            -e SOPCTL_LIVE=1 \
            --entrypoint sh "$image_ref-dev" -c 'pytest -m live'
        ;;
esac