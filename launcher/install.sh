#!/bin/sh
# install.sh — one-command installer (T030; contracts/launcher.md § Installer).
#
# Run from a clone of the repository:
#
#   git clone <repo> sopctl && cd sopctl && ./launcher/install.sh
#
# It checks for a container runtime (Podman preferred; SOPCTL_RUNTIME picks
# one) and for git, building the image natively with `./build.sh image`
# (localhost/sopctl:<version>, no push), then writes the shim to
# ~/.local/bin/sopctl with the image reference recorded in it. It never needs
# root and installs nothing else on the host (FR-003).
set -eu

die() {
    printf 'install.sh: %s\n' "$*" >&2
    exit 1
}

warn() {
    printf 'install.sh: %s\n' "$*" >&2
}

repo_root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)

# --- OS-specific install hints ----------------------------------------------
os_hint_runtime() {
    case "$(uname -s)" in
        Darwin)
            printf 'install Podman or Docker, e.g. "brew install podman"\n'
            printf 'or install Docker Desktop from https://www.docker.com/products/docker-desktop/\n'
            ;;
        *)
            printf 'install Podman or Docker, e.g. "apt install podman" / "dnf install podman"\n'
            printf 'or follow https://docs.docker.com/engine/install/\n'
            ;;
    esac
}

os_hint_git() {
    case "$(uname -s)" in
        Darwin) printf 'install git, e.g. "brew install git" or Xcode Command Line Tools\n' ;;
        *) printf 'install git, e.g. "apt install git" / "dnf install git"\n' ;;
    esac
}

# --- requirement checks (missing → non-zero with an OS-specific hint) -------
if [ -n "${SOPCTL_RUNTIME:-}" ]; then
    RUNTIME=$SOPCTL_RUNTIME
    command -v "$RUNTIME" >/dev/null 2>&1 ||
        die "SOPCTL_RUNTIME=$RUNTIME was not found on PATH"
elif command -v podman >/dev/null 2>&1; then
    RUNTIME=podman
elif command -v docker >/dev/null 2>&1; then
    RUNTIME=docker
else
    warn "no container runtime found; sopctl needs Podman or Docker."
    os_hint_runtime
    exit 1
fi

command -v git >/dev/null 2>&1 || {
    warn "git is required but was not found on PATH."
    os_hint_git
    exit 1
}

# --- must run from a clone ----------------------------------------------------
[ -e "$repo_root/.git" ] ||
    die "install.sh must be run from a clone of the sopctl repository (no .git found here); clone it first, then run ./launcher/install.sh"
[ -f "$repo_root/build.sh" ] ||
    die "install.sh must be run from a clone of the sopctl repository (build.sh not found here)"

# --- version and image reference ----------------------------------------------
# The version comes from the clone's pyproject.toml, the same single source
# of truth build.sh uses.
version=$(sed -n 's/^version = "\([^"]*\)"$/\1/p' "$repo_root/pyproject.toml" | head -n1)
[ -n "$version" ] ||
    die "could not read the version from $repo_root/pyproject.toml"
image_ref="localhost/sopctl:$version"

# --- build the image natively for this host -----------------------------------
printf 'install.sh: building %s with %s ...\n' "$image_ref" "$RUNTIME"
"$repo_root/build.sh" image

# --- install the shim, recording the image reference in it --------------------
# The shim is written out from below — the same POSIX-sh launcher the
# repository carries at launcher/sopctl — so a clone always installs a working
# shim. SOPCTL_DEFAULT_IMAGE is set to the image built above; SOPCTL_IMAGE at
# run time still overrides it.
bin_dir="$HOME/.local/bin"
mkdir -p "$bin_dir"
cat >"$bin_dir/sopctl" <<"SOPCTL_SHIM_EOF"
#!/bin/sh
# sopctl — POSIX sh shim (T029; contracts/launcher.md § Shim behaviour, research R4).
#
# Runs the sopctl image with the project workspace, SSH keys and secrets
# mounted, credentials kept in a named volume, and the environment forwarded
# by name only. No container-runtime socket, no --privileged, no host network
# (FR-004). The exit code is the container's exit code.
#
# The default image reference below was rewritten by launcher/install.sh at
# install time (T030). SOPCTL_IMAGE at run time overrides everything.

set -eu

SOPCTL_DEFAULT_IMAGE="REPLACE_WITH_IMAGE_REF"

die() {
    printf 'sopctl: %s\n' "$*" >&2
    exit 1
}

# --- runtime detection (Podman preferred; SOPCTL_RUNTIME overrides) --------
if [ -n "${SOPCTL_RUNTIME:-}" ]; then
    RUNTIME=$SOPCTL_RUNTIME
elif command -v podman >/dev/null 2>&1; then
    RUNTIME=podman
elif command -v docker >/dev/null 2>&1; then
    RUNTIME=docker
else
    die "no container runtime found; install Podman or Docker and try again"
fi
command -v "$RUNTIME" >/dev/null 2>&1 ||
    die "SOPCTL_RUNTIME=$RUNTIME was not found on PATH"

# --- image reference ---------------------------------------------------------
if [ -n "${SOPCTL_IMAGE:-}" ]; then
    image=$SOPCTL_IMAGE
else
    image=$SOPCTL_DEFAULT_IMAGE
fi

# --- `sopctl shell`: developer entry point — bash in the image --------------
shell_mode=
if [ "${1:-}" = shell ]; then
    shift
    shell_mode=yes
fi

# --- workspace: SOPCTL_PROJECT, or the nearest ancestor with sopctl.yaml ----
workspace=
if [ -n "${SOPCTL_PROJECT:-}" ]; then
    workspace=$SOPCTL_PROJECT
    [ -d "$workspace" ] || die "SOPCTL_PROJECT=$workspace is not a directory"
else
    dir=$(pwd)
    while :; do
        if [ -f "$dir/sopctl.yaml" ]; then
            workspace=$dir
            break
        fi
        parent=$(dirname -- "$dir")
        if [ "$parent" = "$dir" ]; then
            break
        fi
        dir=$parent
    done
fi
cwd=$(pwd)

# --- assemble the runtime command -------------------------------------------
# sq() single-quote-escapes one word so the assembled command line below is
# re-parsed by eval exactly as built (paths may contain spaces).
sq() {
    printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"
}

cmd=$(sq "$RUNTIME")
add() { cmd="$cmd $(sq "$1")"; }

add run
add --rm
add -i
# --init (Docker's tini, Podman's catatonit) so Ctrl-C reaches sopctl as
# SIGINT with or without a TTY (research R4).
add --init
if [ -t 0 ]; then
    add -t
fi

# Workspace: read-write at the same absolute path, so paths in messages match
# the host. The current directory gets a read-only mount of its own only when
# it lies outside the workspace (a data scientist's training repo); the
# snapshot only needs `git archive`, which reads.
if [ -n "$workspace" ]; then
    add -v
    add "$workspace:$workspace:rw"
    case $cwd in
        "$workspace" | "$workspace"/*) ;;
        *)
            add -v
            add "$cwd:$cwd:ro"
            ;;
    esac
fi

# SSH private key, read-only at /run/sopctl/ssh/id. SOPCTL_SSH_KEY overrides
# the default search (~/.ssh/id_ed25519, then ~/.ssh/id_rsa).
ssh_key=${SOPCTL_SSH_KEY:-}
if [ -z "$ssh_key" ]; then
    for candidate in \
        "${HOME:-}/.ssh/id_ed25519" \
        "${HOME:-}/.ssh/id_rsa"; do
        if [ -f "$candidate" ]; then
            ssh_key=$candidate
            break
        fi
    done
fi
if [ -n "$ssh_key" ] && [ -f "$ssh_key" ]; then
    add -v
    add "$ssh_key:/run/sopctl/ssh/id:ro"
fi

# SSH public keys (~/.ssh/*.pub), mounted by name under /run/sopctl/ssh/ so
# `ssh_public_key: file:~/.ssh/...` references resolve.
if [ -n "${HOME:-}" ] && [ -d "$HOME/.ssh" ]; then
    for pub in "$HOME"/.ssh/*.pub; do
        if [ -f "$pub" ]; then
            add -v
            add "$pub:/run/sopctl/ssh/$(basename -- "$pub"):ro"
        fi
    done
fi

# Secrets directory, read-only at /secrets; `file:` secret references resolve
# under it. Mounted only when it exists.
secrets_dir=${SOPCTL_SECRETS_DIR:-${HOME:-}/.config/sopctl/secrets}
if [ -d "$secrets_dir" ]; then
    add -v
    add "$secrets_dir:/secrets:ro"
fi

# Credentials (~/.nebius, ~/.aws, ~/.kube, known_hosts, the access-key cache)
# live in the named volume sopctl-home at /home/sopctl (HOME in the image) —
# never on the host filesystem and never in the image.
add -v
add "sopctl-home:/home/sopctl:rw"

# Work in the current directory, at the same path.
add -w
add "$cwd"

# User mapping (FR-004, research R4):
#  - Podman (rootless, and podman machine on macOS): --userns=keep-id keeps
#    workspace files owned by the host user.
#  - Docker on Linux: an explicit --user, plus a one-off --user 0 container
#    the first time the volume is created so the mapped user owns it. That is
#    a container operation, not a socket mount.
#  - Docker Desktop on macOS/Windows WSL2: the default user; the VM's file
#    sharing maps ownership.
if [ "$RUNTIME" = podman ]; then
    add --userns=keep-id
elif [ "$RUNTIME" = docker ]; then
    if [ "$(uname -s)" = Linux ]; then
        add --user
        add "$(id -u):$(id -g)"
        if ! "$RUNTIME" volume inspect sopctl-home >/dev/null 2>&1; then
            "$RUNTIME" run --rm --user 0 \
                -v sopctl-home:/home/sopctl "$image" \
                chown -R "$(id -u):$(id -g)" /home/sopctl ||
                die "could not initialise the sopctl-home volume"
        fi
    fi
fi

# Environment: forwarded by name only. `--env NAME` makes the runtime copy the
# value from the host when the variable is set; values never appear on the
# command line (FR-005). Fixed list first, then every AWS_*/NEBIUS_*/SOPCTL_*
# variable, then the extra names in SOPCTL_FORWARD_ENV (comma-separated).
for name in \
    HF_TOKEN WANDB_API_KEY MLFLOW_TRACKING_TOKEN \
    MLFLOW_TRACKING_USERNAME MLFLOW_TRACKING_PASSWORD; do
    if env | grep -q "^$name="; then
        add --env
        add "$name"
    fi
done
for name in $(env | cut -d= -f1 | grep -E '^(AWS_|NEBIUS_|SOPCTL_)' | sort -u); do
    add --env
    add "$name"
done
if [ -n "${SOPCTL_FORWARD_ENV:-}" ]; then
    old_ifs=$IFS
    IFS=','
    for name in $SOPCTL_FORWARD_ENV; do
        name=$(printf '%s' "$name" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')
        if [ -n "$name" ]; then
            add --env
            add "$name"
        fi
    done
    IFS=$old_ifs
fi

# `sopctl shell` swaps the entrypoint for bash; everything else runs the
# image's own sopctl entrypoint.
if [ -n "$shell_mode" ]; then
    add --entrypoint
    add bash
fi

add "$image"

# The user's command line follows the image name, in order.
for user_arg in "$@"; do
    add "$user_arg"
done

# exec replaces the shim; the container's exit code becomes ours.
eval "exec $cmd"
SOPCTL_SHIM_EOF
# Record the built image reference in the installed shim (portable: rewrite
# through a temp file, since GNU sed -i and BSD sed -i disagree).
sed "s|^SOPCTL_DEFAULT_IMAGE=.*|SOPCTL_DEFAULT_IMAGE=\"$image_ref\"|" \
    "$bin_dir/sopctl" >"$bin_dir/sopctl.tmp" &&
    mv "$bin_dir/sopctl.tmp" "$bin_dir/sopctl"
chmod +x "$bin_dir/sopctl"

printf 'install.sh: installed the shim to %s/sopctl (image: %s)\n' "$bin_dir" "$image_ref"

# --- PATH warning (never fatal; still no root needed) -------------------------
case ":${PATH}:" in
    *":$bin_dir:"*) ;;
    *)
        warn "warning: $bin_dir is not on your PATH."
        warn "Add this to your shell profile to use the sopctl command:"
        warn "  export PATH=\"$bin_dir:\$PATH\""
        ;;
esac

printf 'install.sh: done. Run "sopctl --help" to get started.\n'