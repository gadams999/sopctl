# Research: Soperator Platform Layer MVP with Demo Job Path

**Feature**: [spec.md](./spec.md) | **Plan**: [plan.md](./plan.md) | **Date**: 2026-12-06

This file resolves every open point in the plan's Technical Context. Each entry gives the
decision, the reason for it, and the alternatives considered. Facts about the recipe come from
reading `nebius/nebius-solutions-library` at commit `02854da7` (`soperator/VERSION` = `5.1.0`,
`SUBVERSION` = `1`). The design overview names this commit as the recipe's current state.

---

## R1. Orchestrator language

- **Decision**: Python 3.13, a single package `sopctl` with a Typer CLI over a framework-free
  core library.
- **Rationale**:
  - The job layer must validate job files against a schema (FR-029). Pydantic v2 models give
    that validation and also export the JSON Schema that the contracts publish, with no second
    source of truth.
  - The example training repo (FR-033e) is Python and PyTorch. Writing the orchestrator in
    Python keeps the project to one general-purpose language (Constitution IV, "prefer an
    existing choice").
  - A later web UI (FR-036) can be FastAPI over the same core, as the design proposes.
  - Everything runs inside the container (FR-001), so Go's main advantage, a static binary,
    buys nothing here. The design doc notes Python with Typer is faster to write for a
    single developer.
- **Alternatives considered**:
  - **Go** fits Nebius's stack (Soperator and its acceptance runner are Go) and has
    `terraform-exec` and client-go. It was rejected: it would add a second language beside the
    Python training example and is slower to iterate on. It stays the obvious choice if sopctl
    is later contributed upstream; the core/CLI split keeps a port possible.
  - **Bash around `.envrc`** was rejected. FR-008, FR-012 and FR-034 need structured state,
    JSON output and testable logic (Constitution V).

## R2. Python dependencies (all pinned through `uv.lock`)

| Need | Choice | Why |
|---|---|---|
| CLI | Typer | Subcommands and typed options with little code. |
| Models, validation, JSON Schema | Pydantic v2 | Field-level errors (US6 AS1); exports the schema. |
| YAML | ruamel.yaml (safe loader) | Keeps line numbers, so errors can name the line. |
| Templates (sbatch, backend, helper scripts) | Jinja2 with `StrictUndefined` | A missing variable fails the render instead of producing an empty value. |
| Reading upstream `terraform.tfvars` | python-hcl2 | Parses the example tfvars so overrides deep-merge onto upstream defaults (R6). |
| S3 (Nebius and AWS) | boto3 | One client for both providers; the endpoint comes from the provider (R8). |
| Terminal output | rich | Tables, progress and colour; turned off by `--json` and when stdout is not a TTY. |
| Tests | pytest, moto (S3 server mode) | Run offline (Constitution V). |
| Lint and format | ruff | One tool. |

- **Package manager**: `uv`, with `uv.lock` committed. The image installs from the lock with
  `uv sync --frozen`.
- **Not used**: kubernetes-client, paramiko or a Terraform SDK. sopctl calls the pinned CLIs
  (`kubectl`, `ssh`, `terraform`, `nebius`) as subprocesses through one runner. The runner
  streams output, applies redaction and writes the log. The tools the recipe needs are already
  in the image, so this adds no dependencies, and it behaves the same as the README hand run.

## R3. Container image and toolset

- **Decision**: one multi-arch image (`linux/amd64`, `linux/arm64`) built from
  `image/Containerfile` on a Debian stable slim base. Each tool is fetched by exact version and
  checked against a per-arch SHA-256 recorded in `image/tools.lock`. Tools:

  | Tool | Constraint | Reason |
  |---|---|---|
  | terraform | ≥ 1.12 (recipe `required_version`); pin latest 1.x at build task | recipe |
  | nebius CLI | pinned release | recipe, auth |
  | kubectl | within ±1 minor of recipe `k8s_version` (1.36) | verify |
  | jq, GNU coreutils, bash | Debian packages pinned by version | `.envrc`, recipe scripts (GNU `date`, `md5sum`) |
  | openssh-client | Debian package | login node access, quickcheck |
  | git | Debian package | training-repo snapshot |
  | rclone | pinned static release, both arches | in-cluster data staging and checkpoint sync (shipped to the jail, R13) |
  | AWS CLI v2 | pinned | Platform & Tooling Constraints, "AWS CLI where AWS is used"; also for debugging during the hand run |
  | crane (go-containerregistry) | pinned static release | resolves the training image digest for the run record (R15) |
  | Python 3.13 + sopctl (from `uv.lock`) | — | orchestrator |

  Helm and the flux CLI are left out. verify reads Flux `HelmRelease` objects through
  `kubectl`, the README's hand-run steps need neither, and Constitution V says to build the
  simplest thing.
- **Recipe in the image**: `/opt/sopctl/recipe/` holds the release tarball layout
  (`soperator/{installations,modules,test,README.md,VERSION}` and the top-level
  `modules/{gpu-operator,network-operator,nfs-server}`). This is what upstream's
  `release_terraform.sh` packs. The example's `main.tf` sources both `../../modules/*` and
  `../../../modules/*`, so both trees are needed. The build fetches `git archive` of commit
  `02854da7` and checks its SHA-256 against `recipe/recipe.lock`.
- **Provider lock and mirror**: upstream commits no `.terraform.lock.hcl` (checked: none in
  the tree). Constitution II requires one, so sopctl commits `recipe/terraform.lock.hcl`,
  produced by `terraform providers lock -platform=linux_amd64 -platform=linux_arm64` against
  the pinned recipe. The image runs `terraform providers mirror` into `/opt/sopctl/tf-mirror`
  and points `TF_CLI_CONFIG_FILE` at that filesystem mirror. `init` is then offline,
  reproducible and fast. This also avoids the registry flakiness that upstream's Makefile works
  around with `TF_REGISTRY_CLIENT_TIMEOUT`.
- **Build command**: `./build.sh image` (POSIX sh). It finds Podman or Docker, then runs
  `podman build --platform linux/amd64,linux/arm64 --manifest …` or
  `docker buildx build --platform …`. `./build.sh test` runs the test suite inside the image's
  `dev` stage. The host needs no make, Python or Terraform (Constitution I). A cross-arch build
  needs qemu-user-static on the build host; this is documented.
- **Registries**: the image is pushed to Nebius Container Registry (primary), ghcr.io and
  quay.io using the same tags (Platform & Tooling Constraints).
- **Alternatives considered**: Alpine was rejected because musl breaks the glibc builds of
  some tools and Python wheels. A Nix-based image is reproducible but adds a toolchain the
  project does not otherwise need.

## R4. Launcher, mounts and runtimes

- **Decision**: `launcher/install.sh` (POSIX sh) checks for `podman` or `docker` and `git`,
  pulls the image tag it was released with, and writes the `sopctl` shim to `~/.local/bin`.
  It warns if that directory is not on PATH. The shim runs `<runtime> run --rm -i [-t]` with:
  - **Workspace**: the directory holding `sopctl.yaml`, found by walking up from the current
    directory or given by `SOPCTL_PROJECT`/`--project`. It is mounted read-write at the same
    absolute path inside the container, so paths in messages match the host.
  - **Current directory**: if it is outside the workspace (a data scientist's training repo),
    it is mounted read-only at the same path. The snapshot only needs `git archive`, which
    reads. Job files must lie under one of the mounted paths, or `run` refuses and says which.
  - **SSH private key**: `SOPCTL_SSH_KEY` (default `~/.ssh/id_ed25519`, then `~/.ssh/id_rsa`)
    mounted read-only at `/run/sopctl/ssh/id`.
  - **Secrets directory**: `SOPCTL_SECRETS_DIR` (default `~/.config/sopctl/secrets`, if it
    exists) mounted read-only at `/secrets`. `file:` references resolve under it.
  - **Credentials**: the named volume `sopctl-home` mounted at `/home/sopctl` (`HOME`). It
    holds `~/.nebius`, `~/.aws`, `~/.kube`, `~/.ssh/known_hosts` and the access-key cache.
  - **Environment**: forwards a fixed list (`HF_TOKEN`, `WANDB_API_KEY`,
    `MLFLOW_TRACKING_TOKEN`, `MLFLOW_TRACKING_USERNAME`, `MLFLOW_TRACKING_PASSWORD`, `AWS_*`,
    `NEBIUS_*`, `SOPCTL_*`) plus the names in `SOPCTL_FORWARD_ENV`. It uses `--env NAME`
    with no value, which both runtimes copy from the host only when the variable is set. Values
    never appear on the command line.
- **User mapping** (avoids Docker-only behaviour, FR-004):
  - **Podman** (rootless, and `podman machine` on macOS): `--userns=keep-id`, so files in the
    workspace stay owned by the host user.
  - **Docker on Linux**: `--user $(id -u):$(id -g)`. The first time `sopctl-home` is created,
    the shim runs a one-off `--user 0` container to `chown` the volume. This is a container
    operation, not a socket mount.
  - **Docker Desktop on macOS/Windows WSL2**: the default user; the VM's file sharing maps
    ownership.
- **No daemon socket** is mounted, and nothing in the image calls a container API.
- **Alternatives considered**: bind-mounting `~/.nebius` from the host was rejected because of
  the Windows permission problems the design notes, and because a volume keeps credentials out
  of the workspace. A Python launcher was rejected because the host may not have Python.

## R5. Authentication flow (FR-014 to FR-016)

- **Decision**:
  1. `nebius profile create sopctl-<project>-user --endpoint api.nebius.cloud
     --federation-endpoint auth.nebius.com --no-browser`. The CLI prints a link, which sopctl
     relays. The user opens it on the host. sopctl waits up to `--timeout` (default 10 min)
     and then fails with a clear message (Edge Cases).
  2. As the user: find or create the service account `sopctl-<project>-sa` in the Nebius
     project. Find the tenant's `editors` group, then add the account if it is not a member.
     These are the same calls `.envrc` makes; see the Remote Mutations table in the plan.
  3. `nebius iam auth-public-key generate --service-account-id <SA> --output
     ~/.nebius/sopctl-<project>-sa.json`, written into the credentials volume.
  4. `nebius profile create sopctl-<project> --endpoint api.nebius.cloud
     --service-account-file … --parent-id <project>`. Every later call passes
     `--profile sopctl-<project>` explicitly. sopctl never relies on the default profile
     (FR-016; Nebius recommends one profile per project).
- **Service account name**: per project rather than upstream's shared `slurm-terraform-sa`.
  Two projects in one Nebius project then never share a key (Constitution VII). `auth` reuses
  an existing `slurm-terraform-sa` only when `auth.service_account` in the project file names
  it.
- **Caller's right to grant** (doctor `iam.can_grant`): Nebius has no permission dry run. The
  check passes if the account is already in `editors`. Otherwise it passes only if the caller
  (from `nebius iam whoami`) is a member of the tenant's admin group, and fails with the
  missing permission named. The hand run must confirm that this heuristic matches real
  behaviour; if it does not, the snag goes into `docs/hand-run.md` (FR-020).
- **Alternatives considered**: a user-token-only flow with no service account was rejected. It
  needs a browser again whenever the token expires and contradicts FR-015.

## R6. Using the recipe without editing it (FR-007, Constitution VI)

- **Decision**: `.sopctl/tf/` mirrors the tarball layout, so the recipe's relative module paths
  still resolve:

  ```text
  .sopctl/tf/
  ├── modules            -> /opt/sopctl/recipe/modules            (symlink, read-only image path)
  └── soperator/
      ├── modules        -> /opt/sopctl/recipe/soperator/modules  (symlink)
      └── installations/sopctl/
          ├── main.tf, variables.tf, terraform.tf, driver_presets.tf, weka.tf,
          │   terraform.tfvars, .tflint.hcl        (byte copies of installations/example)
          ├── .terraform.lock.hcl                  (copy of recipe/terraform.lock.hcl)
          ├── sopctl.auto.tfvars.json              (generated overrides)
          └── sopctl_backend_override.tf           (generated backend)
  ```

  This is the README's own step 2 (`cp -r ../example/* .`). The copies are checked against
  the image's SHA-256 manifest on every run and rewritten if they differ, so a local edit
  cannot drift in (`recipe.integrity` doctor check).
- **Overrides**: Terraform loads `*.auto.tfvars.json` after `terraform.tfvars`, and a
  top-level variable set there replaces the upstream value as a whole. Objects and lists are
  not merged. So sopctl parses upstream `terraform.tfvars` with python-hcl2, deep-merges the
  project's changes into each top-level variable it touches (for example the whole
  `slurm_nodeset_workers` list, keeping upstream defaults for fields the project does not
  set), and writes only those top-level keys. Upstream defaults for untouched fields carry
  over on a recipe upgrade.
- **Demo-safe values** generated from `sopctl.yaml` (FR-007, US2 AS2):

  | Variable | Upstream example | Generated |
  |---|---|---|
  | `company_name` | `""` | project name |
  | `production` | `true` | `false` (unless `cluster.production: true`, which doctor gates on `iam_merge_request_url`) |
  | `slurm_nodeset_workers[0]` | 128 × `gpu-b300-sxm`, ephemeral, `initial_number_ephemeral_nodes = 1`, `auto_resume = false` | `size`, `platform`, `preset`, `infiniband_fabric` from the project; `initial_number_ephemeral_nodes = size` (all awake); `extra_labels` = project labels |
  | `slurm_nodesets_partitions[main].topology` | `""` | `tree-ib` for GPU platforms |
  | `filesystem_jail` | `existing` placeholder | `spec` with `forbid_deletion = true` and the project's size |
  | `filesystem_jail_submounts` | `existing` placeholder | `/data` `spec` with `forbid_deletion = true` and the project's size, or an `existing` ID from the project (a submount, never the jail) |
  | `nfs_in_k8s.enabled` | `true` | `false` |
  | `public_o11y_enabled` | `true` | `false` unless `cluster.o11y: true` |
  | `slurm_login_ssh_root_public_keys` | `[""]` | project SSH public key |
  | `region`, `iam_tenant_id`, `iam_project_id`, `vpc_subnet_id`, `o11y_*`, `aws_*` | from `.envrc` `TF_VAR_*` | passed as `TF_VAR_*` environment variables to the Terraform process, never written to disk (secrets) |

- **Offline override test**: upstream ships `tests/*.tftest.hcl` using `mock_provider` for
  every provider. sopctl adds its own `sopctl_overrides.tftest.hcl` (copied into the working
  directory only for the check) that runs `command = plan` with mocked providers against the
  generated tfvars. This catches the recipe's own variable validations offline, both in CI
  (Constitution V) and as doctor check `tf.mock_plan`.
- **Alternatives considered**: a fully generated `terraform.tfvars` from a sopctl template was
  rejected because it drops upstream defaults on upgrade and needs a hand-maintained template
  per version. An HCL `*.auto.tfvars` was rejected in favour of JSON, which needs no HCL
  writer. A wrapper root module that calls the example as a child module was rejected because
  the example declares providers and a backend, so it cannot be a child module without edits.

## R7. Terraform state, ownership marker and locking (FR-008, FR-011, FR-012)

- **Decision**: the project file sets `storage.state: {url: s3://<bucket>/<prefix>,
  provider: nebius|aws}`. The default is upstream's bucket name
  `tfstate-slurm-k8s-<md5(tenant-project)>` with prefix `sopctl/<project>/<environment>`. Then:
  - State key: `<prefix>/terraform.tfstate`. No Terraform workspaces: each project has its own
    key, which is simpler and matches "one project, one state". The run record's
    "Terraform workspace" field records `default` plus the state URL.
  - Backend: generated `sopctl_backend_override.tf` with `backend "s3"`, the provider's
    endpoint and `use_lockfile = true` (Terraform ≥ 1.10 native S3 locking). The recipe's
    generated backend does not lock state.
  - Ownership marker: `<prefix>/sopctl-owner.json` holding `{project, environment,
    tenant_id, project_id, created_at, sopctl_version}`. It is written by the first `up` with
    a conditional put (`If-None-Match: *`), so two first-ups cannot both write it. It is read
    before every command that touches remote state.
  - Local identity: `.sopctl/identity.json` holds the same identity tuple plus the state URL.
    A mismatch with `sopctl.yaml` stops the command and points to `sopctl workspace reset`,
    which removes only `.sopctl/` (FR-008a).
- **Locking on Nebius**: Nebius's S3 compatibility page says `PutObject` honours
  `If-None-Match: "*"` on standard buckets (best effort only on filesystem buckets). That is
  what Terraform's `use_lockfile` relies on. Doctor `storage.locking` proves it on the real
  bucket: it writes a probe object conditionally, writes it again conditionally and expects
  HTTP 412, then deletes it. If the second write succeeds, the check fails with "this bucket
  cannot lock state". Bucket versioning is checked with `GetBucketVersioning`.
- **Bucket creation**: if the state bucket is missing, `up` creates it as `.envrc` does (Nebius
  CLI, `--versioning-policy enabled`, project labels) and lists this in the preview. This is
  the bootstrap exception: the state store cannot be declared in the state it holds. An AWS
  state bucket must already exist; doctor checks it and sopctl never creates AWS buckets.
- **Alternatives considered**: Terraform workspaces in a shared key were rejected because they
  make cross-project reads possible through one key prefix and complicate the ownership
  marker. DynamoDB locking was rejected: it is AWS-only and deprecated by Terraform in favour
  of `use_lockfile`.

## R8. Storage provider model (FR-011, FR-013)

- **Decision**: a `StorageLocation` is `s3://bucket[/prefix]` plus `provider`.
  - **nebius**: endpoint `https://storage.<region>.nebius.cloud:443`, region = project region.
    Credentials are a service-account access key from `nebius iam v2 access-key create` with
    an expiry. sopctl caches the key in the credentials volume
    (`~/.sopctl/keys/<project>.json`, mode 0600) and re-issues it when less than
    `max(6 h, expected operation time)` is left. Before issuing a key it deletes the account's
    `EXPIRED` keys, as `.envrc` does. This answers the Edge Case "Short-lived storage keys".
  - **aws**: the standard AWS credential chain inside the container (`AWS_*` forwarded
    environment variables, or `~/.aws` in the credentials volume, with `AWS_PROFILE`).
    Endpoint and region come from the bucket's region.
- **Job storage**: `storage.jobs` holds one provider plus four prefixes: `data`, `code`,
  `artifacts`, `runs`. It defaults to one bucket with four prefixes, so at most two buckets
  (state and jobs) are in play (FR-013).
- **Credentials on the cluster** (for rclone): for nebius, a dedicated per-run access key that
  expires at the job's time limit plus 2 h. For aws, the resolved credentials. Either way they
  go into the per-run secrets file (R12), never into the bucket or the run record.

## R9. up, saved plans and stage records (FR-021 to FR-024)

- **Decision**: `up` runs these stages. Each records `{status, started, finished,
  inputs_hash}` in `.sopctl/stages/up.json`:
  1. `identity`: check the local identity and the ownership marker (no writes).
  2. `bootstrap`: service account, group membership, storage key, state bucket. Idempotent;
     each mutation is listed in the preview.
  3. `render`: working directory, overrides, backend.
  4. `init`: `terraform init -input=false` against the offline mirror.
  5. `plan`: `terraform plan -out .sopctl/plans/<ts>.tfplan`, then `terraform show -json` to
     build the summary.
  6. `confirm`: show the summary and wait for confirmation.
  7. `apply`: `terraform apply <saved plan>`.
  8. `marker`: write the ownership marker on the first successful apply.
  9. `post`: write the kubeconfig context and capture the login IP from state.
- **Resume**: a stage is skipped when it completed and its `inputs_hash` (project file, recipe
  manifest, override contents) is unchanged. An interrupted `apply` makes the saved plan stale
  (Terraform refuses it), so resume re-enters at `plan` and asks again. This is correct and
  safe: the user confirms what actually remains. A stale state lock left by a killed process is
  shown with its lock ID and holder. `sopctl state unlock <id>` (confirmation required) clears
  it. sopctl never unlocks on its own.
- **No-change**: if the plan JSON has no `resource_changes` with actions other than `no-op`,
  `up` reports "no changes", exits 0 and applies nothing (US4 AS4, SC-004).
- **Destructive set**: resource changes whose actions include `delete` (including
  `delete,create` replaces) are listed separately. If any is a stateful type in
  `src/sopctl/data/stateful_types.yaml` (filesystems, buckets, disks, the mk8s cluster, PVC
  retention-sensitive objects), `--yes` is not enough. The user must type the project name or
  pass `--confirm-destroy=<project-name>` (FR-022, Constitution III).
- **Labels report** (FR-010): labels reach recipe resources only through `extra_labels` on
  worker node groups (the recipe has no generic labels input; checked in `variables.tf`) and
  through sopctl-owned resources (bucket, service account, keys). The plan JSON is scanned and
  every planned Nebius resource with a `labels` attribute missing the project labels is listed
  as "not labelled (recipe has no input)". Nothing is patched (spec Assumptions).
- **Output** (FR-024): Terraform runs with `-no-color` when not on a TTY. Every line goes
  through the redactor (R16), then to the terminal and to `.sopctl/logs/up-<ts>.log`.

## R10. doctor design (FR-017 to FR-020)

- **Decision**: a registry of check functions, each with a stable id, a category, a declared
  side-effect class (`read`, `ephemeral-write`) and dependencies. Example: `storage.*` is
  skipped (status `skip`, reason given) when `identity.token` fails. Checks run in dependency
  order, independent ones in a thread pool. Initial catalogue (ids match spec items):

  | id | Checks | Spec |
  |---|---|---|
  | `workspace.identity` | `.sopctl/identity.json` matches `sopctl.yaml` | FR-008a |
  | `state.owner` | ownership marker, if present, names this project | FR-008 |
  | `recipe.integrity` | working copy matches the pinned recipe manifest | FR-007 |
  | `identity.whoami` | `nebius iam whoami` succeeds with the project profile | FR-018 |
  | `identity.token` | token is issued and not near expiry | FR-018 |
  | `project.resolve` | tenant, project and region resolve and match the project file | FR-018 |
  | `iam.sa_editors` | service account exists and is in `editors` | FR-018 |
  | `iam.can_grant` | caller can add it, if it is not yet a member (R5) | FR-018, US3 AS6 |
  | `storage.roundtrip` | short-lived key; put, get, list, delete on state and jobs locations; key removed | US3 AS7 |
  | `storage.versioning` | state bucket versioning enabled | FR-012 |
  | `storage.locking` | conditional-write probe (R7) and `use_lockfile` in the generated backend | FR-012 |
  | `network.api` | TLS to `api.nebius.cloud:443` | FR-018 |
  | `network.registry` | reach the Terraform registry and provider hosts; `warn` instead of `fail` when the offline mirror covers every locked provider | FR-018 |
  | `network.subnet` | subnet exists in the project (first subnet, as `.envrc`, or the one named) | FR-018 |
  | `tf.init` / `tf.validate` / `tf.fmt` | `init -backend=false`, `validate`, `fmt -check` on generated files | FR-018 |
  | `tf.mock_plan` | recipe variable validations pass with mocked providers (R6) | FR-019 (added) |
  | `input.ssh_key` | public key present and parseable | FR-019 |
  | `input.platform_preset` | platform and preset offered in the region (`nebius compute platform list`) | FR-019 |
  | `input.ib_fabric` | fabric belongs to the region and platform (`src/sopctl/data/fabrics.yaml`, refreshed during the hand run) | FR-019 |
  | `input.jail_existing` | an `existing` filesystem is never used as the jail | FR-019, US3 AS5 |
  | `input.o11y` | o11y off, or the `soperator-telemetry` profile exists | US3 AS4 |
  | `input.cpu_arch` | all worker platforms share one CPU architecture | FR-019 |
  | `input.production` | production off unless `iam_merge_request_url` is set | US3 AS2 |
  | `input.awake_nodes` | `initial_number_ephemeral_nodes` (or static nodes) ≥ `cluster.min_job_nodes`, or `auto_resume` on | US3 AS3 |

- **Hand-run snags** (FR-020): each snag in `docs/hand-run.md` gets a row with the check id
  that now catches it and the seeded test that proves it (SC-003).
- **Quotas** are deferred (spec). `input.platform_preset` only proves the platform exists in
  the region, not that quota allows it.

## R11. verify design (FR-026, FR-027)

- **Decision**: checks in this order, each a `CheckResult`:
  1. `k8s.context`: the context `nebius-<company_name>-slurm` exists. The name comes from the
     recipe's kubeconfig naming. `post` writes it with
     `nebius mk8s cluster get-credentials --context-name …`.
  2. `k8s.pods`: no pod in `CrashLoopBackOff`, `Error`, `ImagePullBackOff` or `Failed`
     (`kubectl get pods -A -o json`).
  3. `k8s.helmreleases`: every `helmreleases.helm.toolkit.fluxcd.io` has `Ready=True`.
  4. `ssh.login`: `ssh root@<login-ip> true`, using the mounted key and a known_hosts file in
     the volume. The first connection pins the host key (TOFU) and reports it.
  5. `slurm.nodes`: `sinfo --json`. Every worker is `idle` (or `mixed`/`allocated`, which
     pass with a note). Otherwise the check fails, naming each node and its state (FR-027).
  6. `quickcheck`: deliver `test/quickcheck/*` and `test/common/*` from the pinned recipe to
     `/opt/slurm-test` as `test/deliver.sh` does, then submit `hello`, `containers`,
     `nccl_single_node` and `nccl_multi_node` and wait. sopctl parses
     `results/nccl_multi_node.out` for the `Avg bus bandwidth` line and shows it (US5 AS1).
     A failing multi-node run names the nodes in its allocation.
- **Time budget**: SC-005 allows 15 minutes. Quickcheck jobs run with `--time` limits, and
  verify fails with a timeout reason rather than hanging.

## R12. Secrets (FR-033a, FR-033b, FR-035)

- **Decision**: `SecretRef = "<kind>:<key>"`. Resolvers register in a dict keyed by kind:
  - `env`: reads the container environment, which the launcher forwards (R4).
  - `file`: reads a file under `/secrets`, or an absolute path inside a mounted directory.
    Trailing newlines are stripped.

  Unknown kinds, unset variables and unreadable files fail before anything is uploaded (Edge
  Case). The error names the reference, never a value.
- **On the cluster**: values are written over the SSH session's stdin into
  `<shared_root>/runs/<run-id>/.secrets.env` with `umask 077`, owned by the job user. They are
  never passed on a command line. The rendered script `set -a; . "$SOPCTL_SECRETS_FILE";
  set +a` before `srun` and removes the file in an `EXIT`/`TERM` trap. `status`, `runs` and
  `run` also remove the files of runs in a terminal state and report when removal cannot be
  confirmed (Edge Case "Run ends abnormally"). With `raw-sbatch`, sopctl only exports the
  path, `SOPCTL_SECRETS_FILE`; the script opts in, and removal falls to that finalize retry.
- **Future providers** (PAM, MysteryBox, AWS Secrets Manager) add one resolver module. Job
  files and other resolvers are untouched.

## R13. Cluster-side helpers, data staging and checkpoint sync (FR-030, FR-031, FR-033d)

- **Decision**: sopctl keeps one shared root on the cluster, `cluster.shared_root` (default
  `/data/sopctl`, on the `/data` jail submount):

  ```text
  /data/sopctl/
  ├── bin/rclone                      # pinned static binary, copied from the image, checksum-verified
  ├── bin/sopctl-stage, sopctl-sync   # small bash helpers rendered from templates
  ├── datasets/<url-hash>/<src-hash>/ # staged dataset cache entry, with .complete and manifest.json
  ├── datasets/<url-hash>/.lock       # flock for concurrent staging
  └── runs/<run-id>/{code/, ckpt/, logs/, out/, .secrets.env, tracker.json}
  ```

  The jail is shared by every node, so one copy serves all nodes. The helpers are installed
  idempotently by the first `verify`, `data stage` or `run` (version-stamped).
- **Source checksum**: sopctl lists the dataset prefix on the host (boto3 `ListObjectsV2`) and
  hashes the sorted `(key, size, ETag)` tuples. The cache entry is
  `datasets/<sha256(url)[:16]>/<listing-hash[:16]>/`. An unchanged listing means a cache hit
  with no copy. A changed listing creates a new entry, and older entries stay until a later
  cleanup (eviction is not in scope; staging never evicts, Edge Case).
- **Staging** runs on the login node over SSH: `flock` the URL's lock, re-check `.complete`
  (the second stager reuses the result), compare `rclone size` with `df` free space and stop
  with both sizes if it does not fit, then `rclone copy` into a temporary directory, write
  `manifest.json` and `.complete`, and rename into place. Login-node bandwidth is enough for
  the demo dataset. Staging from compute nodes is deferred with larger data.
- **Checkpoint sync**: the rendered `torchrun` script starts `sopctl-sync` in the background
  on the batch host. It runs `rclone copy --update ckpt/ <artifacts>/<run-id>/ckpt/` every
  `checkpoints.sync_interval` (default 120 s) and runs a final copy of `ckpt/` and `out/` in
  the `EXIT` trap. Training writes to the shared filesystem and never waits on the upload
  (FR-031).

## R14. Job file, templates and submission (FR-028 to FR-030)

- **Decision**: the job file is YAML, validated by a Pydantic model. `sopctl schema job`
  prints its JSON Schema, and a contract test checks it against `contracts/job-file.md`.
  - Templates are `torchrun` and `raw-sbatch`, as Jinja2 files under
    `src/sopctl/templates/`. `torchrun` renders `#SBATCH` lines from `resources`, the
    staging, secrets and trap preamble, and
    `srun --container-image=<image@digest> --container-mounts=<shared_root>:<shared_root>
    torchrun --nnodes … --nproc-per-node … --rdzv-backend=c10d
    --rdzv-endpoint=$MASTER:29500 <entrypoint> <args>` with `NCCL_DEBUG=INFO` on by default
    for the demo.
  - `raw-sbatch` submits the named script unchanged. sopctl adds only command-line options
    (`--output`, `--job-name`, `--export=ALL,SOPCTL_RUN_ID=…,SOPCTL_RUN_DIR=…,
    SOPCTL_SECRETS_FILE=…`).
- **Three-layer validation**:
  1. Schema.
  2. Live cluster. `sinfo --json` and `scontrol show partition --json` give node count, GPUs
     per node (gres), partition and awake state. `df -B1 <shared_root>` gives submount space.
     InfiniBand: a node `extra` containing `ib_pod`, or partition topology `tree-ib`. Each gap
     is reported with a suggested `sopctl.yaml` change and the instruction to run `sopctl up`.
  3. Dry run: `sbatch --test-only`, with its estimate parsed ("Job N to start at T using P
     processors on nodes …").
- **Code snapshot**: `git -C <code> rev-parse --show-toplevel` and `HEAD`. A dirty tree
  (`git status --porcelain` not empty) is refused unless `--allow-dirty`. Then
  `git archive --format=tar.gz HEAD[:<subdir>]`, plus a diff of working changes when dirty
  (which the record flags). Upload to `<jobs.code>/<run-id>/code.tar.gz`. The script
  preamble fetches and unpacks it into `runs/<run-id>/code/` before training.
- **Run ID**: `<UTC YYYYMMDD-HHMMSS>-<job.name>-<4 hex>`, which sorts by time and is unique
  per workspace.

## R15. Run records (FR-032, FR-033)

- **Decision**: `RunRecord` is a JSON document (schema in `contracts/run-record.schema.json`).
  It is written to `.sopctl/runs/<run-id>/record.json` and to
  `<jobs.runs>/<run-id>/record.json`, with `job.resolved.yaml` and `job.sbatch` beside it.
  - Created at submit (status `submitted`). It is finalized when `sacct --json` reports a
    terminal state, by whichever of `run` (when following), `status` or `runs` sees it first.
    Elapsed time, exit state, nodes and GPU-hours (`AllocTRES gres/gpu` × `ElapsedRaw` /
    3600) are filled in then.
  - The image digest comes from `crane digest <image>` on the host before submit, using the
    image's registry credentials from a secret reference if given. sopctl submits the image
    pinned by digest, so the record is exact. The hand run must confirm that enroot/pyxis
    accept `repo@sha256:` for the chosen registry; if not, sopctl submits the tag and records
    the resolved digest with a note.
  - The tracker link is read from `runs/<run-id>/tracker.json`, written by the training code
    under the training-repo contract. If it is missing, `tracker.link` is null with a reason
    (Edge Case "tracker unreachable").
  - Cluster info: state URL, Terraform workspace (`default`), recipe version `5.1.0-1` and
    `slurm_operator_version` from the overrides.
- **`sopctl runs`** reads local records, and remote ones with `--remote`, so a record can be
  read back from object storage (US6 AS9, SC-007).

## R16. Redaction (FR-035, SC-009)

- **Decision**: one `Redactor` per process, and every byte of output passes through it: the
  terminal, `--json`, log files and run records. It masks:
  1. **Exact values** sopctl handles: access-key secrets, IAM tokens, service-account private
     keys, resolved secret values, and the kubeconfig token. Each is registered with the
     redactor at the moment sopctl obtains it.
  2. **Patterns**: PEM blocks, `AWS_SECRET_ACCESS_KEY=…`, `Authorization: Bearer …`, Nebius
     token prefixes, and `"token":`/`"secret":` JSON fields.

  The subprocess runner passes secrets to child processes only through environment variables
  or stdin, never as arguments (arguments show in `ps` and in error messages). The
  release check for SC-009 is a test that runs the whole flow against fakes seeded with canary
  secrets and scans every output for them.

## R17. Demo job and example training repo (FR-033e, SC-006)

- **Decision**: `examples/finetune-demo/` meets the training-repo contract
  (`contracts/training-repo.md`):
  - `train.py`: Hugging Face Transformers with PyTorch FSDP via `torchrun`. It fine-tunes an
    ungated 7–8B instruct model (default `Qwen/Qwen2.5-7B-Instruct`; the job sets `MODEL_ID`)
    on a small instruction dataset staged from the bucket. Loss is logged every N steps, a
    checkpoint is written to `$SOPCTL_CHECKPOINT_DIR` every M steps, and MLflow or W&B is used
    when the tracker variables are set.
  - `job.yaml`: 2 nodes × 8 GPUs, a 30-minute limit, data/code/artifacts locations, and an
    optional `HF_TOKEN` reference.
  - `Containerfile`: `FROM` a pinned NGC PyTorch image, plus pinned `transformers`, `datasets`
    and `accelerate`. It is built and pushed by the developer to the Nebius registry, and the
    job references the pushed image. Installing packages per run was rejected as too slow and
    too network-dependent for a live demo.
  - Hyperparameters (sequence length, steps) are tuned on the real cluster during the hand run
    to land within 15–20 minutes. This is a tuning task, not a design question.
- **Location**: the example lives inside this repo. `code:` may point at a subdirectory; the
  snapshot archives `HEAD:<subdir>` (R14). Users copy it to start their own repo.

## R18. Exit codes and JSON envelope (FR-034)

- **Decision**: exit codes are `0` success; `1` operation or check failed; `2` usage or
  validation error; `3` refused by a safety rule (ownership mismatch, lock held, confirmation
  missing, dirty tree); `4` environment unreachable (API, login node, storage); `130`
  interrupted. One-shot commands print one JSON object (`contracts/cli.md`). Streaming
  commands (`up`, `down`, `logs -f`, `run` while following) print NDJSON events and end with a
  `result` event.

## R19. Testing strategy (Constitution V)

- **Unit**: override generation, plan-JSON classification (destructive set, no-change, label
  report), stage resume logic, identity and ownership decisions, job validation, template
  rendering, secret resolution, and the redactor.
- **Contract**: generated JSON Schemas match `contracts/*.schema.json`; CLI `--json` output
  validates against the envelope.
- **Integration (offline)**: fake `nebius`, `terraform`, `ssh`, `kubectl` and `crane` scripts
  on `PATH` replay recorded fixtures, with S3 from moto server mode. These cover doctor's
  seeded misconfigurations (SC-003), half-edited copies (SC-008) and the canary-secret scan
  (SC-009). `terraform test` with mock providers covers the overrides against the real recipe.
- **Live (opt-in)**: marked `@pytest.mark.live` and only run with
  `SOPCTL_LIVE=1 ./build.sh test-live`. They create a tagged throwaway project and run `down`
  in teardown. Demo-day acceptance (SC-005, SC-006, SC-010) is a manual checklist in
  `quickstart.md`.

## Constitution follow-up

- Platform & Tooling Constraints carried `TODO(TF_STATE_BACKEND)`. This plan resolves it:
  Nebius Object Storage by default, AWS S3 supported, Cloudflare R2 out of scope. The owner
  approved this as constitution v1.2.0. That amendment also makes state-bucket versioning and
  state locking MUST rules, which this plan already meets (R7).
