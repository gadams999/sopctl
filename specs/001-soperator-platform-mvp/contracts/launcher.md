# Contract: installer and launcher (FR-003, FR-004)

## Installer

```sh
# Build the image natively for this host, then install the shim
git clone <repo> sopctl && cd sopctl && ./launcher/install.sh
```

The image is built locally on every host and never pushed. Published images, a `curl … | sh`
one-liner and multi-arch tags would come with a CI/CD feature, if sopctl is offered to
others.

- Requires `podman` or `docker` (Podman is preferred when both exist; `SOPCTL_RUNTIME`
  overrides), and `git`. A missing requirement exits non-zero with the install hint for the
  OS.
- Must run from a clone; otherwise exits non-zero and says so.
- Runs `./build.sh image`, which builds `localhost/sopctl:<version>` for the host's
  architecture.
- Records that image reference in the shim. `SOPCTL_IMAGE` set at run time overrides it (for
  example to try another local build).
- Writes `~/.local/bin/sopctl` (the shim) and warns if `~/.local/bin` is not on `PATH`.
- Does not need root. Installs nothing else on the host.

## Shim behaviour

`sopctl <args>` runs `<runtime> run --rm -i [-t when stdin is a TTY]` with:

| Mount / setting | Source (host) | Target (container) | Mode |
|---|---|---|---|
| Workspace | dir of `sopctl.yaml`, found by walking up from the cwd, or `SOPCTL_PROJECT` | same absolute path | rw |
| Current dir (if outside the workspace) | `$PWD` | same absolute path | ro |
| SSH private key | `SOPCTL_SSH_KEY`, default `~/.ssh/id_ed25519` then `~/.ssh/id_rsa` | `/run/sopctl/ssh/id` | ro |
| SSH public key dir (when `ssh_public_key: file:~/.ssh/...`) | `~/.ssh/*.pub` files named | `/run/sopctl/ssh/` | ro |
| Secrets dir | `SOPCTL_SECRETS_DIR`, default `~/.config/sopctl/secrets` if present | `/secrets` | ro |
| Credentials | named volume `sopctl-home` | `/home/sopctl` (`HOME`) | rw |
| Working dir | `$PWD` | same | — |
| Environment | the fixed list plus `SOPCTL_FORWARD_ENV` names, passed as `--env NAME` (no values on the command line) | — | — |
| User | Podman: `--userns=keep-id`; Docker on Linux: `--user $(id -u):$(id -g)`; Docker Desktop: default | — | — |

- The forwarded fixed list: `HF_TOKEN`, `WANDB_API_KEY`, `MLFLOW_TRACKING_TOKEN`,
  `MLFLOW_TRACKING_USERNAME`, `MLFLOW_TRACKING_PASSWORD`, and every `AWS_*`, `NEBIUS_*` and
  `SOPCTL_*` variable.
- The shim passes `--init` (supported by Docker and Podman), so Ctrl-C reaches sopctl as
  SIGINT with or without a TTY. What an interrupt does is defined in
  [cli.md § Interrupts](./cli.md#interrupts-ctrl-c).
- No container-runtime socket is mounted. No `--privileged`. No host network is needed.
- `sopctl version` works without a workspace. Every other command except `auth` and `schema`
  needs one.
- The exit code is the container's exit code.

## Build

```sh
./build.sh image          # image for this host's architecture (amd64 or arm64), Podman or Docker; no qemu
./build.sh test           # unit, contract and offline integration tests in the dev stage
./build.sh test-live      # opt-in live tests (SOPCTL_LIVE=1), cleans up what it creates
```

There is no `push`: multi-arch builds and publishing belong to a later CI/CD feature.
