# Contract: installer and launcher (FR-003, FR-004)

## Installer

```sh
curl -fsSL https://<release-host>/sopctl/install.sh | sh
# or, from a clone:
./launcher/install.sh
```

- Requires `podman` or `docker` (Podman is preferred when both exist; `SOPCTL_RUNTIME`
  overrides), and `git`. A missing requirement exits non-zero with the install hint for the
  OS.
- Pulls `${SOPCTL_IMAGE:-<registry>/sopctl:<release>}`. The installer is versioned with the
  image it pulls.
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
- No container-runtime socket is mounted. No `--privileged`. No host network is needed.
- `sopctl version` works without a workspace. Every other command except `auth` and `schema`
  needs one.
- The exit code is the container's exit code.

## Build

```sh
./build.sh image          # multi-arch image (amd64, arm64) with Podman or Docker
./build.sh test           # unit, contract and offline integration tests in the dev stage
./build.sh test-live      # opt-in live tests (SOPCTL_LIVE=1), cleans up what it creates
./build.sh push REGISTRY  # push the same tags to a registry (Nebius CR, ghcr.io, quay.io)
```
