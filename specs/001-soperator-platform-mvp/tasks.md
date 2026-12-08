---

description: "Task list for the Soperator Platform Layer MVP with Demo Job Path"
---

# Tasks: Soperator Platform Layer MVP with Demo Job Path

**Input**: Design documents from `/specs/001-soperator-platform-mvp/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: Included. Constitution Principle V and research R19 require offline automated tests
for any logic that decides what happens to remote resources: overrides, plan classification,
resume, identity and ownership, the doctor gate, job validation, interrupts, cancel and
redaction. Live tests are opt-in (`@pytest.mark.live`, `SOPCTL_LIVE=1`). Within each story,
write the test tasks first and confirm they fail before implementing.

**Organization**: Tasks are grouped by user story so each story can be implemented and tested
on its own.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependency on an incomplete task)
- **[Story]**: The user story the task belongs to (US1–US6)
- Paths are relative to the repository root. Field rules are cited as
  `data-model.md` `Entity.field` and are not repeated here.

## Path Conventions

Single Python package `src/sopctl/` (strict `core/` / `cli/` split), `tests/`, plus `image/`,
`recipe/`, `launcher/`, `examples/` and `docs/` at the repository root (plan.md § Project
Structure). All tests run through `./build.sh test` inside the image's `dev` stage.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Repository skeleton, Python project, and a minimal image that can run the tests

- [X] T001 Create the source tree from plan.md § Project Structure: `src/sopctl/{cli/commands,core/models,core/doctor/checks,core/jobs,core/secrets,core/trackers,templates,data}/`, `tests/{unit,contract,integration,fakes/bin,fakes/fixtures,live}/`, `examples/finetune-demo/`, `docs/`, `image/`, `recipe/patches/.gitkeep`, `launcher/`, with an empty `__init__.py` in every Python package under `src/sopctl/`
- [X] T002 Create `pyproject.toml` (`requires-python = ">=3.14,<3.15"`; runtime deps Typer, Pydantic v2, ruamel.yaml, Jinja2, python-hcl2, boto3, rich; dev deps pytest, moto[server], jsonschema, ruff; console script `sopctl = sopctl.__main__:main`; package data `templates/*.j2` and `data/*.yaml`; ruff settings; pytest marker `live`) and generate `uv.lock` with `uv lock`
- [X] T003 [P] Write the repository `.gitignore`: `.sopctl/`, `.env`, `*.pem`, `*credentials*.json`, `kubeconfig*`, plus Python build and cache directories
- [X] T004 [P] Create `src/sopctl/__init__.py` (`__version__` from package metadata) and `src/sopctl/__main__.py` (calls `sopctl.cli.app:main`; when `SOPCTL_FAKE_CLOUD=1`, prepends `$SOPCTL_FAKES_DIR`, default `<repo>/tests/fakes/bin`, to `PATH`)
- [X] T005 Create `image/Containerfile` with stages `base` (`FROM ubuntu:26.04@sha256:<digest>` with the digest from `image/tools.lock`; apt pointed at `snapshot.ubuntu.com` at the lock's snapshot timestamp; `python3.14` installed at its pinned version with no `python3-pip`; uv at its pinned version with SHA-256 check; `UV_PYTHON_DOWNLOADS=never`, `UV_PROJECT_ENVIRONMENT=/opt/sopctl/venv`; non-root user `sopctl`, `HOME=/home/sopctl`), `runtime` (`uv sync --frozen --no-dev --python /usr/bin/python3.14` into `/opt/sopctl/venv`, venv `bin` on `PATH`, `ENTRYPOINT ["sopctl"]`) and `dev` (adds dev dependencies to the same venv; repo mounted at `/src`). Nothing is installed into the system Python (research R2, R3). Until T022 the lock holds only the base digest, snapshot timestamp, `python3.14` and uv. The `tools` and `recipe` stages are added in US1
- [X] T006 Create `build.sh` (POSIX sh): detect Podman or Docker (Podman preferred, `SOPCTL_RUNTIME` overrides); `image` builds the native arch; `test` builds the `dev` target and runs `ruff check`, `ruff format --check` and `pytest -m "not live"` inside it; `test-live` runs `pytest -m live` with `SOPCTL_LIVE=1` (contracts/launcher.md § Build)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core plumbing every story uses: redaction, the subprocess runner, events, errors and exit codes, the CLI shell and JSON envelope, check results, and the fake-cloud test harness

**⚠️ CRITICAL**: No user story work except the US1 image and launcher tasks can begin until this phase is complete

- [X] T007 [P] Implement the process-wide `Redactor` in `src/sopctl/core/redact.py`: exact-value registration (`register(value)`) plus patterns for PEM blocks, `AWS_SECRET_ACCESS_KEY=…`, `Authorization: Bearer …`, Nebius token prefixes and `"token"`/`"secret"` JSON fields; line-oriented `redact(str)` safe for streamed chunks (research R16, FR-035)
- [X] T008 [P] Define the exception hierarchy and exit-code mapping in `src/sopctl/core/errors.py`: `OperationFailed`→1, `ValidationFailed`→2 (carries field path and line), `SafetyRefusal`→3, `Unreachable`→4, `Interrupted`→130 (research R18, contracts/cli.md § Exit codes)
- [X] T009 [P] Implement `src/sopctl/core/events.py`: `EventSink` protocol with `stage`, `log`, `warning`, `confirm_required` and `result` events; `Confirm` callback protocol (`yes_no`, `typed_name`); a `defer_sigint()` context manager that holds SIGINT until the block exits, plus a helper that turns SIGINT into `Interrupted` elsewhere
- [X] T010 Implement the subprocess runner in `src/sopctl/core/proc.py` (depends on T007, T009): run a pinned tool, stream stdout/stderr line by line through the Redactor to the sink and an optional log file, pass secrets only through `env=` or stdin and raise if a registered secret appears in argv, support timeouts, echo the redacted argv when verbose, return exit code and captured output
- [X] T011 [P] Create `CheckResult` and `CheckReport` models in `src/sopctl/core/models/check.py` per `data-model.md` CheckResult.id, CheckResult.title, CheckResult.status, CheckResult.reason, CheckResult.fix, CheckResult.details, CheckResult.duration_ms and the CheckReport aggregate (`ok`, `summary`); `details` passes through the Redactor on serialization
- [X] T012 [P] Implement workspace discovery and layout in `src/sopctl/core/workspace.py`: find the workspace (walk up for `sopctl.yaml`, or `--project`/`SOPCTL_PROJECT`), path helpers for `.sopctl/{tf,stages,plans,logs,runs}`, and create `.sopctl/.gitignore` containing `*` on first write (FR-006). `LocalIdentity` is added in US2
- [X] T013 Implement `src/sopctl/cli/render.py` (depends on T007–T009): human output with rich (disabled by `--json`, `--no-color` or a non-TTY stdout; progress and prompts on stderr), the one-shot `sopctl.result/v1` envelope and NDJSON `sopctl.event/v1` events from contracts/cli.md § Output, every string passed through the Redactor, exceptions mapped to exit codes (FR-034)
- [X] T014 Implement the Typer app in `src/sopctl/cli/app.py` (depends on T013): global options `--project`, `--json`, `--yes`, `--confirm-destroy NAME`, `-v/--verbose`, `--no-color`; TTY detection so a needed confirmation without a TTY and without `--yes` exits 3; command registration from `src/sopctl/cli/commands/`; top-level SIGINT handling to exit 130; every command gets human and `--json` output (FR-034)
- [X] T015 Create `src/sopctl/core/ops.py` with an `OpContext` (workspace, project loader, sink, confirm callback, flags) and one stub per contracts/cli.md command; each story replaces its stubs. The CLI calls only these functions (Constitution VIII, FR-036)
- [X] T016 [P] Build the fake-CLI harness: `tests/fakes/fake_cli.py` (matches argv against fixture rules in `tests/fakes/fixtures/<tool>/*.yaml`, prints the recorded stdout/stderr and exit code, appends each call to `$SOPCTL_FAKE_LOG`) and thin wrappers `tests/fakes/bin/{nebius,terraform,ssh,kubectl,crane}`
- [X] T017 [P] Create `tests/conftest.py`: skip `live` tests unless `SOPCTL_LIVE=1`; fixtures for a temp workspace, a moto S3 server (endpoint passed to storage code), the fake-CLI `PATH` with call log, and a canary-secret registry used by the redaction tests
- [X] T018 [P] Write `tests/unit/test_redact.py` (each pattern, registered exact values, values split across stream chunks) and `tests/unit/test_proc.py` (streamed output is redacted on terminal and log file, a secret in argv raises, timeout raises)
- [X] T019 [P] Write `tests/contract/test_cli_envelope.py`: one-shot result and NDJSON events validate against the shapes in contracts/cli.md § Output; each exception class maps to its exit code

**Checkpoint**: Foundation ready. User story work can begin.

---

## Phase 3: User Story 1 - Run sopctl from a pinned, portable container (Priority: P1) 🎯 MVP

**Goal**: A one-command install puts `sopctl` on the host's PATH. Every command runs in a pinned image, built natively for the host's architecture, that holds every tool and the pinned recipe, with the correct mounts and no Docker-only behaviour. The README hand run happens inside it.

**Independent Test**: On a clean Linux host and an Apple Silicon Mac with only a container runtime and git, clone the repository and run `./launcher/install.sh` (which builds the image natively), then `sopctl version`. It lists the image version, every pinned tool and `recipe 5.1.0-1 (02854da7)` (quickstart scenarios 0–1).

### Tests for User Story 1

- [X] T020 [P] [US1] Write `tests/integration/test_launcher.py`: run `launcher/sopctl` with fake `podman` and `docker` on `PATH` that print their argv, and assert the workspace walk-up and read-write mount, the read-only cwd mount outside the workspace, the read-only SSH key at `/run/sopctl/ssh/id`, `/secrets`, the `sopctl-home` volume, `--env NAME` with no values, `--init`, `-t` only with a TTY, Podman `--userns=keep-id` versus Docker `--user`, no socket mount and no `--privileged`, and exit-code passthrough (FR-004); and run `launcher/install.sh` with a fake `podman`/`docker` and a fake `build.sh` in a temp clone: it refuses outside a clone, calls `./build.sh image`, writes the shim with `localhost/sopctl:<version>` to a temp `~/.local/bin`, warns when that is not on `PATH`, exits non-zero with a hint when no runtime or no `git` is found, and never calls `sudo` (FR-003)
- [X] T021 [P] [US1] Write `tests/unit/test_version.py`: `version` reports every tool in a fixture `versions.json` and the recipe version and commit, works without a workspace, and has a `--json` form

### Implementation for User Story 1

- [X] T022 [P] [US1] Complete `image/tools.lock`: the `ubuntu:26.04` index digest and the apt snapshot timestamp (from T005); version plus per-arch (amd64, arm64) download URL and SHA-256 for uv, terraform (≥ 1.12, latest 1.x), the nebius CLI, kubectl (1.35–1.37 for k8s 1.36), rclone, AWS CLI v2 and crane; pinned Ubuntu package versions for python3.14, jq, coreutils, bash, openssh-client and git (research R3)
- [X] T023 [P] [US1] Create `recipe/recipe.lock` with the upstream repo `nebius/nebius-solutions-library`, the full SHA of commit `02854da7`, version `5.1.0`, subversion `1` and the `git archive` tarball SHA-256 (`data-model.md` Recipe)
- [X] T024 [US1] Add a `tools` stage to `image/Containerfile`: install each tool from `image/tools.lock` for `TARGETARCH` and fail the build on any SHA-256 mismatch
- [X] T025 [US1] Add a `recipe` stage to `image/Containerfile`: fetch the archive pinned in `recipe/recipe.lock`, verify its SHA-256, unpack `soperator/{installations,modules,test,README.md,VERSION}` and top-level `modules/{gpu-operator,network-operator,nfs-server}` into `/opt/sopctl/recipe/`, and write `/opt/sopctl/recipe/manifest.json` (path → SHA-256) (research R3, R6)
- [X] T026 [US1] Generate `recipe/terraform.lock.hcl` inside the image with `terraform providers lock -platform=linux_amd64 -platform=linux_arm64` against `installations/example` and commit it (Constitution II)
- [X] T027 [US1] Finish `image/Containerfile`: `terraform providers mirror` into `/opt/sopctl/tf-mirror`; a CLI config at `/opt/sopctl/terraformrc` with a filesystem mirror and `TF_CLI_CONFIG_FILE` pointing at it; copy the tools, recipe and mirror into `runtime`; copy sopctl's own pinned files `recipe/recipe.lock`, `recipe/terraform.lock.hcl` and `recipe/sopctl_overrides.tftest.hcl` into `/opt/sopctl/pins/` (outside `/opt/sopctl/recipe/`, so the upstream manifest stays upstream-only; the installed container never sees the repository); write `/opt/sopctl/versions.json` (image version, tool versions, and the recipe version and commit taken from `recipe.lock`); confirm no credentials are baked in (FR-001, FR-005, research R3)
- [X] T028 [US1] Extend `build.sh`: `image` builds the full image for the host's own architecture only (no `--platform` list, no emulation) and tags it `localhost/sopctl:<version>`; no `push` command; a header comment says multi-arch builds and publishing belong to a later CI/CD feature (FR-002, contracts/launcher.md § Build)
- [X] T029 [P] [US1] Write the POSIX-sh shim `launcher/sopctl` per contracts/launcher.md § Shim behaviour and research R4: runtime detection, workspace walk-up or `SOPCTL_PROJECT`, cwd read-only mount, SSH key and `~/.ssh/*.pub` mounts, secrets dir, `sopctl-home` volume (one-off `--user 0` chown on first Docker-on-Linux use), forwarded env list plus `SOPCTL_FORWARD_ENV`, per-runtime user mapping, `--init`, the image reference recorded at install time (overridden by `SOPCTL_IMAGE`), and `sopctl shell` as a developer entry point that runs bash in the image
- [X] T030 [US1] Write `launcher/install.sh` (POSIX sh; depends on T028): check for `podman`/`docker` and `git` with an OS-specific hint; refuse to run outside a clone; run `./build.sh image` and use `localhost/sopctl:<version>`; install the shim to `~/.local/bin/sopctl` with the image reference recorded in it; warn when that directory is not on `PATH`; never need root (FR-003, contracts/launcher.md § Installer)
- [ ] T031 [US1] Implement `ops.version` in `src/sopctl/core/ops.py` and `src/sopctl/cli/commands/version.py`, reading only `/opt/sopctl/versions.json` (which T027 fills from `recipe.lock`); it runs without a workspace or a repository checkout (US1 AS1)
- [ ] T032 [US1] Hand run (manual, quickstart scenario 2): in `sopctl shell`, follow the recipe README steps 2–8, the quickcheck tests (including multi-node NCCL) and a plain-sbatch fine-tune. Log every snag in `docs/hand-run.md` with columns snag → doctor check id → seeded test. Confirm the `iam.can_grant` heuristic (R5) and whether pyxis accepts `repo@sha256:` references (R15). Check labels (research R9): whether worker `extra_labels` become Nebius resource labels or only Kubernetes node labels, and whether the pinned `nebius/nebius` provider supports provider-wide default labels; record both answers in `docs/hand-run.md`. Check `forbid_deletion` (research R9): whether it is a Nebius API attribute (delete fails) or a Terraform `prevent_destroy` (full destroy plan fails), whether a `-target` destroy of everything else leaves the protected filesystems in state, whether a later apply reuses them, and whether turning protection off needs only an apply; record the answers in `docs/hand-run.md`. Save the fallback script as `examples/finetune-demo/fallback/plain.sbatch` (US1 AS4, FR-020)
- [ ] T033 [US1] Create `src/sopctl/data/fabrics.yaml` (region → platform → InfiniBand fabrics) from the hand run and the Nebius docs

**Checkpoint**: The image, launcher and `sopctl version` work on both arches; the hand run log and demo fallback exist.

---

## Phase 4: User Story 2 - Define a project and authenticate (Priority: P1)

**Goal**: `sopctl.yaml` loads and validates. `sopctl auth` signs in without a browser and switches to a per-project service account and profile. Recipe overrides and the backend are generated without touching recipe files. Workspace identity, the ownership marker and the project claim refuse mismatched copies.

**Independent Test**: Create a project file, run `sopctl auth` then `sopctl auth --status`; the service account is in use and the generated `sopctl.auto.tfvars.json` reflects the project file. Copy the workspace with only identifiers changed and confirm separate state and labels; a half-edited copy is refused (quickstart scenarios 3–4).

### Tests for User Story 2

- [ ] T034 [P] [US2] Write `tests/unit/test_project_model.py`: every rule of `data-model.md` Project (each field), unknown keys reported with their line, reserved label keys, defaults, and the derived `identity`, `effective_labels`, `cli_profile` and default state URL (`md5(tenant-project)` bucket, `sopctl/<name>/<environment>` prefix)
- [ ] T035 [P] [US2] Write `tests/unit/test_overrides.py` against a fixture copy of upstream `terraform.tfvars`: each demo-safe value in the research R6 table, upstream defaults kept for untouched fields of `slurm_nodeset_workers`, `recipe_overrides` merged last, no `TF_VAR_*` value written to disk, and the backend file has `use_lockfile = true`
- [ ] T036 [P] [US2] Write `tests/unit/test_identity_ownership.py`: a `LocalIdentity` mismatch exits 3 and names `sopctl workspace reset`; a marker mismatch exits 3 and names the recorded owner; a project-claim mismatch (claim at the default Nebius bucket, whatever `storage.state` says) exits 3 and names the recorded owner; an unchanged copy passes both; a fresh project with no bucket and no claim passes; a second conditional put of the marker or of the claim fails; releasing the claim deletes only `sopctl/project-claim.json` (moto)
- [ ] T037 [P] [US2] Write `tests/integration/test_auth.py` with fixtures in `tests/fakes/fixtures/nebius/auth_*.yaml`: the preview lists the resolved tenant, project and region and `create`/`reuse`/`skip` per item, names `editors` as tenant-wide and gives the existing key count; the fake call log has no mutating call before confirmation; `--dry-run` makes no mutating call; no TTY and no `--yes` exits 3; after confirmation a fresh sign-in creates the SA, membership, key and profile; a second user's preview shows reuse/skip and one new key, and only a key is added; `--list-keys` lists keys without their key material; no approval within the timeout exits 4; the key never appears in output; `--status` shows the profile, SA, membership and key expiry
- [ ] T038 [P] [US2] Write `tests/integration/test_workspace_copy.py`: seeded half-edited copies (environment changed with the same explicit state URL; environment changed with `storage.state` at its default and the same Nebius tenant and project, refused by the project claim; `name` changed likewise; Nebius project changed with the same explicit state URL; copied `.sopctl/`) are refused before any remote mutation in the fake call log; a fully edited copy (identifiers changed, `.sopctl/` cleared) gets its own state URL, marker, claim and labels, and an unchanged copy acts on the same environment (SC-008, US2 AS4–AS6, FR-008b, FR-009)
- [ ] T039 [P] [US2] Write `tests/contract/test_project_schema.py`: `sopctl schema project` validates the example in contracts/project-file.md and rejects unknown keys, reserved labels and a secret value in `tracker.credential`

### Implementation for User Story 2

- [ ] T040 [P] [US2] Create `src/sopctl/core/secrets/registry.py` (resolver registry keyed by kind; `env` and `file` kinds declared, resolvers added in US6) and the `SecretRef` model in `src/sopctl/core/models/secretref.py` per `data-model.md` SecretRef.kind and SecretRef.key
- [ ] T041 [P] [US2] Create `StorageLocation` and `JobStorage` in `src/sopctl/core/models/storage.py` per `data-model.md` StorageLocation.url, StorageLocation.provider, JobStorage.provider, JobStorage.bucket and JobStorage.data/code/artifacts/runs, with the derived `bucket`, `prefix`, `endpoint` and `credential_source` (research R8, FR-011, FR-013)
- [ ] T042 [US2] Create the `ExperimentTracker` model in `src/sopctl/core/models/tracker.py` per `data-model.md` ExperimentTracker.kind, ExperimentTracker.address, ExperimentTracker.project, ExperimentTracker.entity and ExperimentTracker.credential (depends on T040)
- [ ] T043 [US2] Create the `Project` model in `src/sopctl/core/models/project.py` (`extra="forbid"`) per `data-model.md` Project.version, Project.name, Project.environment, Project.nebius.tenant_id, Project.nebius.project_id, Project.nebius.region, Project.nebius.subnet_id, Project.cluster.platform, Project.cluster.preset, Project.cluster.nodes, Project.cluster.infiniband_fabric, Project.cluster.awake_nodes, Project.cluster.auto_resume, Project.cluster.min_job_nodes, Project.cluster.jail_size_gib, Project.cluster.data_submount, Project.cluster.shared_root, Project.cluster.ssh_public_key, Project.cluster.ssh_user, Project.cluster.o11y, Project.cluster.production, Project.cluster.iam_merge_request_url, Project.cluster.recipe_overrides, Project.auth.service_account, Project.storage.state, Project.storage.jobs, Project.tracker and Project.labels, plus the derived `identity`, `effective_labels` and `cli_profile`. Cross-field rules in the data-model.md "Validation beyond the schema" table are left to doctor `input.*` checks, not raised at load time
- [ ] T044 [US2] Implement the loader in `src/sopctl/core/project.py`: ruamel.yaml safe load keeping line numbers, Pydantic errors mapped to `field (line N): problem` and exit 2, and `file:` resolution for `cluster.ssh_public_key` inside the container
- [ ] T045 [US2] Add `LocalIdentity` to `src/sopctl/core/workspace.py` per `data-model.md` LocalIdentity: write `.sopctl/identity.json` on the first write under `.sopctl/`, compare it with the project identity and `storage.state.url`, and raise `SafetyRefusal` naming `sopctl workspace reset` on mismatch, except for `doctor` (reports it) and `workspace reset` (FR-008a)
- [ ] T046 [US2] Implement the nebius CLI wrapper in `src/sopctl/core/nebius.py` over `proc.py`: always `--profile sopctl-<name>` and JSON output; `whoami`, service account find/create, group find and membership list/create, `auth-public-key generate`, `auth-public-key list`, `iam v2 access-key create/delete/list-by-account`, `profile create`, bucket get/create, platform list and subnet list; register every returned secret with the Redactor
- [ ] T047 [US2] Implement `src/sopctl/core/storage.py`: a boto3 client per `StorageLocation` (Nebius endpoint, or the AWS default chain with the bucket's region); the Nebius access-key cache at `~/.sopctl/keys/<project>.json` (mode 0600) re-issued when less than `max(6 h, expected op time)` remains, deleting `EXPIRED` keys first; conditional put (`If-None-Match: *`); put/get/list/delete helpers (research R8)
- [ ] T048 [US2] Implement `src/sopctl/core/ownership.py` per `data-model.md` OwnershipMarker and ProjectClaim: read `<state prefix>/sopctl-owner.json` and `s3://tfstate-slurm-k8s-<md5(tenant_id-project_id)>/sopctl/project-claim.json`; `check()` checks both and raises `SafetyRefusal` naming the recorded owner, treats a missing bucket or object as unmarked or unclaimed (a fresh project passes), and reads with the cached short-lived storage key, issuing one unprompted through `storage.py` when none is cached; write-once conditional `write_marker()` for `up`'s `marker` stage and `write_claim()` for its `bootstrap` stage; `release_claim()` for `down`'s `release-claim` stage (FR-008, FR-008b)
- [ ] T049 [US2] Implement `src/sopctl/core/auth.py` per research R5: `nebius profile create … --no-browser` with the sign-in link relayed through the sink and a `--timeout` (default 10 min, `Unreachable` on expiry); a read-only lookup of the tenant, project, region, SA (`data-model.md` Project.auth.service_account), `editors` membership and existing keys that builds an `AuthPreview` (`create`/`reuse`/`skip` per item, tenant-wide scope noted, key count); a `confirm_required` event and the `Confirm` callback (`yes_no`), stopping there for `dry_run`; then SA create, `editors` membership, key into `~/.nebius/sopctl-<name>-sa.json` and project profile `sopctl-<name>`; the second-user reuse path; `status()`; and `list_keys()` (FR-014–FR-016)
- [ ] T050 [US2] Implement `ops.auth`, `ops.auth_status` and `ops.auth_list_keys` in `src/sopctl/core/ops.py` and `src/sopctl/cli/commands/auth.py` (`auth [--timeout] [--yes] [--dry-run]`, `auth --status`, `auth --list-keys`); the preview renders as a table in human mode and as the `confirm_required` summary with `--json`; `--status` points to `docs/access-model.md`
- [ ] T051 [US2] Implement `ops.workspace_reset` and `src/sopctl/cli/commands/workspace.py`: delete only `.sopctl/` after a `y/N` prompt or `--yes`
- [ ] T052 [US2] Implement `src/sopctl/core/recipe.py` per research R6: materialize `.sopctl/tf/` (symlinks to `/opt/sopctl/recipe/modules` and `/opt/sopctl/recipe/soperator/modules`, byte copies of `installations/example` into `soperator/installations/sopctl/`, plus `.terraform.lock.hcl` from `/opt/sopctl/pins/terraform.lock.hcl`), verify the copies against the image manifest and rewrite them on drift, and write `.sopctl-manifest.json` (`data-model.md` GeneratedOverride)
- [ ] T053 [P] [US2] Create `src/sopctl/templates/backend.tf.j2`: `backend "s3"` with bucket, key `<prefix>/terraform.tfstate`, endpoint, region and `use_lockfile = true` (research R7)
- [ ] T054 [US2] Implement `src/sopctl/core/overrides.py` (depends on T052, T053): parse upstream `terraform.tfvars` with python-hcl2; deep-merge the R6 demo-safe values into each top-level variable touched (`company_name`, `production`, `slurm_nodeset_workers` with `extra_labels` from `effective_labels`, `slurm_nodesets_partitions` topology, `filesystem_jail`, `filesystem_jail_submounts`, `nfs_in_k8s`, `public_o11y_enabled`, `slurm_login_ssh_root_public_keys`); merge `data-model.md` Project.cluster.recipe_overrides last; write `sopctl.auto.tfvars.json` and `sopctl_backend_override.tf`; if the hand run (T032) found provider-wide default labels in `nebius/nebius`, also write `sopctl_provider_override.tf` setting them to `effective_labels` (research R9); return the `TF_VAR_*` environment (region, tenant, project, subnet, o11y, `aws_*`) without writing it to disk (FR-007, US2 AS2–AS3)
- [ ] T055 [P] [US2] Write `recipe/sopctl_overrides.tftest.hcl`: `mock_provider` for every provider the recipe declares, one `run` with `command = plan` over the generated tfvars, copied into the working directory only for the check (research R6)
- [ ] T056 [US2] Implement `ops.render` in `src/sopctl/core/ops.py` (identity check → recipe materialize → overrides → backend). `doctor`, `plan`, `up` and `down` reuse it
- [ ] T057 [US2] Implement `src/sopctl/cli/commands/schema.py` with `sopctl schema project` (Pydantic JSON Schema export); `job` and `run-record` are added in US6
- [ ] T058 [P] [US2] Write `examples/sopctl.yaml.example` matching contracts/project-file.md § Example

**Checkpoint**: Projects load, auth works against fakes and live, overrides and backend are generated, and copies are handled correctly.

---

## Phase 5: User Story 3 - Preflight with doctor (Priority: P1)

**Goal**: `sopctl doctor` runs the R10 catalogue plus every hand-run snag, reporting pass/warn/fail/skip with a reason and fix, in human and `--json` form, and creates nothing billable.

**Independent Test**: Against a correctly set-up project every check passes (exit 0). Seed each misconfiguration in quickstart scenario 5 one at a time; the named check fails with a reason and fix and nothing billable is created.

### Tests for User Story 3

- [ ] T059 [P] [US3] Write `tests/unit/test_doctor_registry.py`: dependency order, a failed dependency skips dependants with a reason, independent checks run concurrently, `--only`/`--skip`, `warn` keeps `ok` true, and the bootstrap-creatable rule turns a missing Nebius state bucket or project claim into `warn` but keeps a missing AWS bucket, and a service account that is missing or not in `editors`, at `fail` (the latter with fix `sopctl auth`)
- [ ] T060 [P] [US3] Write `tests/unit/test_doctor_input.py`: for each `input.*` check, one passing project and one seeded failing project, asserting `reason` and `fix` are set (US3 AS2–AS5)
- [ ] T061 [P] [US3] Write `tests/integration/test_doctor_seeded.py` with fixtures under `tests/fakes/fixtures/`: a healthy project passes every check; each row of the quickstart scenario 5 seed table fails its named check; versioning suspended (moto) fails `storage.versioning`; a bucket that ignores `If-None-Match` fails `storage.locking`; the fake call log shows no billable creation and the roundtrip key and objects are removed (SC-003, US3 AS6–AS8)

### Implementation for User Story 3

- [ ] T062 [US3] Implement `src/sopctl/core/doctor/registry.py`: check declaration (`id`, `title`, category, side-effect class `read` or `ephemeral-write`, `depends_on`), dependency-ordered execution with a thread pool for independent checks, skip-on-dependency-failure, timing, `--only`/`--skip`, the bootstrap-creatable `warn` rule, and a `CheckReport` result (research R10). T063–T069 together cover every check FR-018 lists
- [ ] T063 [P] [US3] Implement `workspace.identity`, `state.owner` (ownership marker and project claim) and `recipe.integrity` in `src/sopctl/core/doctor/checks/workspace.py`
- [ ] T064 [P] [US3] Implement `identity.whoami`, `identity.token` and `project.resolve` in `src/sopctl/core/doctor/checks/identity.py`; `project.resolve` checks `data-model.md` Project.nebius.tenant_id, Project.nebius.project_id and Project.nebius.region against the live project
- [ ] T065 [P] [US3] Implement `iam.sa_editors` (fails, never `warn`, when the SA is missing or not in `editors`, with fix `sopctl auth`; FR-021a) and `iam.can_grant` (research R5 heuristic: pass if already a member, else pass only if the `whoami` caller is in the tenant admin group, else fail naming the missing permission) in `src/sopctl/core/doctor/checks/iam.py`
- [ ] T066 [P] [US3] Implement `storage.roundtrip` (short-lived key; put, get, list and delete on the state and jobs locations; key deleted in `finally`), `storage.versioning` (`GetBucketVersioning`) and `storage.locking` (conditional-write probe expecting HTTP 412, plus `use_lockfile` present in the generated backend) in `src/sopctl/core/doctor/checks/storage.py` (FR-012, US3 AS7)
- [ ] T067 [P] [US3] Implement `network.api` (TLS to `api.nebius.cloud:443`), `network.registry` (`warn` when the offline mirror covers every locked provider) and `network.subnet` (`data-model.md` Project.nebius.subnet_id, or the first subnet) in `src/sopctl/core/doctor/checks/network.py`
- [ ] T068 [P] [US3] Implement `tf.init` (`-backend=false`, offline mirror), `tf.validate`, `tf.fmt` (`-check` on generated files) and `tf.mock_plan` (copy `/opt/sopctl/pins/sopctl_overrides.tftest.hcl` in, run `terraform test`, remove it) in `src/sopctl/core/doctor/checks/tf.py`
- [ ] T069 [P] [US3] Implement the `input.*` checks in `src/sopctl/core/doctor/checks/input.py`: `input.ssh_key` (`data-model.md` Project.cluster.ssh_public_key), `input.platform_preset` (Project.cluster.platform, Project.cluster.preset), `input.ib_fabric` (Project.cluster.infiniband_fabric against `src/sopctl/data/fabrics.yaml`), `input.jail_existing` (Project.cluster.data_submount, Project.cluster.recipe_overrides), `input.o11y` (Project.cluster.o11y), `input.cpu_arch`, `input.production` (Project.cluster.production, Project.cluster.iam_merge_request_url), `input.awake_nodes` (Project.cluster.awake_nodes ≤ Project.cluster.nodes, and ≥ Project.cluster.min_job_nodes unless Project.cluster.auto_resume) and `input.shared_root` (Project.cluster.shared_root under Project.cluster.data_submount's mount path), one per row of the data-model.md "Validation beyond the schema" table (FR-019)
- [ ] T070 [US3] Implement `ops.doctor` in `src/sopctl/core/ops.py` (render first, then the registry) and `src/sopctl/cli/commands/doctor.py` (`--only`, `--skip`, a table in human mode, `CheckReport` with `--json`, exit 0 or 1) (FR-017, US3 AS8)
- [ ] T071 [US3] For each row of `docs/hand-run.md` not already covered, add a check in the matching `src/sopctl/core/doctor/checks/*.py` module and fill in its check id in `docs/hand-run.md` (FR-020; depends on T032)
- [ ] T072 [US3] Write `tests/integration/test_doctor_hand_run_snags.py`: one seeded case per `docs/hand-run.md` row, asserting its check fails with a reason and fix (SC-003)

**Checkpoint**: All P1 stories are done: portable toolbox, project and auth, and a doctor that catches every known misconfiguration.

---

## Phase 6: User Story 4 - Deploy and tear down safely (Priority: P2)

**Goal**: `sopctl plan`, `up` and `down` with a doctor gate, saved plans, separated stateful destruction, resumable stages, no-change detection, a lock-held refusal, streamed and saved logs, and `state unlock`.

**Independent Test**: `sopctl up` on a fresh project; interrupt mid-apply; re-run completes; a third run reports no changes; `sopctl down` with the typed name destroys the cluster and keeps protected filesystems (quickstart scenarios 5 "doctor gate", 6, 10).

### Tests for User Story 4

- [ ] T073 [P] [US4] Write `tests/unit/test_plan_classifier.py` with `terraform show -json` fixtures in `tests/fakes/fixtures/terraform/`: no-change, create-only, a stateful replace, an unlabelled resource and GPU summary extraction
- [ ] T074 [P] [US4] Write `tests/unit/test_stages.py`: resume skips stages that are done with the same `inputs_hash`; a changed hash resets that stage and every later one; `doctor` always re-runs; an interrupted `apply` re-enters at `plan`; SIGINT records `failed` and exits 130
- [ ] T075 [P] [US4] Write `tests/unit/test_up_gate.py`: a doctor `fail` stops before `bootstrap` and exit 1, with no bucket create, claim put or Terraform call in the fake call log (only short-lived access-key creates and deletes from `identity` and `doctor`, research R9), with `{stage: "doctor", doctor}`; `--skip-doctor` marks the stage `skipped`, emits `doctor_skipped`, and the note appears in `.sopctl/stages/up.json` and the log; `warn` does not stop; `--yes` does not confirm a stateful replace; no TTY and no `--yes` exits 3. Bootstrap preview (FR-021a): on a fresh project the bootstrap summary lists the access key, the state bucket and the project claim with `create`/`reuse`/`rotate` and emits `confirm_required` before any bucket create or claim put (short-lived access-key creates and deletes from `identity`, `doctor` and `bootstrap` are allowed before it: runtime credentials, research R9); answering N, or no TTY and no `--yes`, exits 3 with no bucket created and no claim written; `--yes` proceeds; with bucket and claim present, only a due key rotation runs and nothing prompts; the fake call log never shows `iam service-account create` or `iam group-membership create` from `up`
- [ ] T076 [US4] Write `tests/integration/test_up_down.py` (fake nebius and terraform, moto): full `up`; interrupt at each stage then resume (SC-004); a second `up` reports no changes and applies nothing, and its `bootstrap` stage makes no mutating call; the marker and the project claim are each written once; with `storage.state` on AWS and the bucket missing, `up` fails and the fake call log has no bucket creation on AWS (the Nebius claim bucket is still created after confirmation); a held lock exits 3 naming the lock; `state unlock LOCK_ID` without a TTY and without `--confirm-destroy` exits 3, with a wrong name it exits 3, and in both cases runs no `terraform force-unlock`, while the correct typed name or `--confirm-destroy <name>` runs `force-unlock LOCK_ID` once; `down` needs the typed name or `--confirm-destroy`; its saved destroy plan targets every resource except the `forbid_deletion` filesystems, which the summary lists under `kept` and which remain in the fake state afterwards; a following `up` plans no new filesystem; it deletes expired keys, warns before confirmation when the jail is Terraform-created without `forbid_deletion`, and lists the key deletions and the claim release in its summary; the claim stays (and `release-claim` is `skipped`) while protected filesystems remain in state, is released when state is empty (protection turned off through `recipe_overrides`, then `up`, then `down`, whose saved plan then has no `-target`), is also released when only `data.*` addresses remain in the fake state, and stays after a failed destroy (US4 AS1–AS7, FR-008b, FR-023, FR-025; Constitution V)

### Implementation for User Story 4

- [ ] T077 [P] [US4] Create the `StageRecord` model in `src/sopctl/core/models/stage.py` per `data-model.md` StageRecord.operation, StageRecord.attempt_id, StageRecord.stages[], StageRecord.plan_file and StageRecord.log_file, with the stage states from data-model.md § StageRecord
- [ ] T078 [P] [US4] Create `src/sopctl/data/stateful_types.yaml` listing the stateful Nebius resource types (filesystems, buckets, disks, the mk8s cluster, PVC-retention-sensitive objects) (research R9)
- [ ] T079 [US4] Implement `src/sopctl/core/stages.py`: load and save `.sopctl/stages/<operation>.json`, compute `inputs_hash` (project file, recipe manifest, override contents), apply the resume rules from data-model.md (doctor always re-runs; an interrupted apply resumes at `plan`), and record `failed` on error or SIGINT
- [ ] T080 [US4] Implement `src/sopctl/core/terraform.py`: `init -input=false`, `plan -out`, `show -json`, `apply <plan>`, `plan -destroy` (with an optional `-target` list, saved with `-out`), `state list`, `destroy` and `force-unlock` through `proc.py` with the `TF_VAR_*` env and `TF_CLI_CONFIG_FILE`; `-no-color` without a TTY; parse a held lock into `SafetyRefusal` naming the lock ID and holder (US4 AS7)
- [ ] T081 [US4] Add the plan classifier to `src/sopctl/core/terraform.py`: build the `PlanSummary` from contracts/cli.md (`changes`, `no_changes`, `gpu`, `destructive` flagged by `stateful_types.yaml`, `kept` for destroy plans (filesystems of a `stateful_types.yaml` type created with `forbid_deletion = true` in the rendered `filesystem_jail`/`filesystem_jail_submounts`, plus the `-target` address list for everything else), `out_of_band` from the plan.md § Remote Mutations table, and `unlabelled` for planned Nebius resources whose `labels` lack the project's effective labels, counting worker `extra_labels` as the hand run found them to behave) (FR-010, FR-021, FR-022, FR-037)
- [ ] T082 [US4] Implement the idempotent `bootstrap` stage in `src/sopctl/core/up.py` (research R9, FR-021a): look up the storage access key, the Nebius state bucket (also the claim bucket when state is on AWS) and the project claim; emit a summary with `create`/`reuse`/`rotate` per item; when the bucket or claim must be created, ask `y/N` through the `Confirm` callback (or `--yes`; no TTY and no `--yes` exits 3); then issue or rotate the key, create the bucket (`--versioning-policy enabled`, labels from `effective_labels`) when missing, and `ownership.write_claim()` when missing. Never create AWS buckets, the service account or its `editors` membership (those are `auth`'s, T049)
- [ ] T083 [US4] Implement the `up` pipeline in `src/sopctl/core/up.py` (`identity → doctor → bootstrap → render → init → plan → confirm → apply → marker → post`): doctor gate and `--skip-doctor` as in research R9; confirmation rules from contracts/cli.md (y/N, or the typed project name for stateful destruction even with `--yes`); no-change exits 0 without applying; streamed output saved to `.sopctl/logs/up-<ts>.log`; `identity` runs `ownership.check()` (marker and claim); the short-lived access keys that `identity` and `doctor` issue and delete before any preview are reported as `log` events in the stage output, not prompted (plan.md § Remote Mutations Outside Terraform, research R9); `marker` uses `ownership.write_marker`; `post` writes the kubeconfig context `nebius-<company_name>-slurm` and records the login IP from state (FR-017, FR-021–FR-024)
- [ ] T084 [US4] Implement `src/sopctl/core/down.py` (`identity → render → init → plan-destroy → confirm → destroy → cleanup-keys → release-claim`; research R9 "Keeping protected filesystems"): `plan-destroy` runs `terraform plan -destroy`, takes `kept` and the target list from the classifier (T081), and saves a targeted `plan -destroy -target …` that excludes the protected filesystems, or a plain `plan -destroy` with no `-target` when `kept` is empty; `destroy` applies exactly that saved plan, never `terraform state rm`; a typed name or `--confirm-destroy`; a warning before confirmation when the jail is Terraform-created and not protected; the summary's `out_of_band` list names the expired-key deletions and the claim release; deletion of `EXPIRED` access keys; `ownership.release_claim()` only when the destroy succeeded and `terraform state list` holds no managed resources (`data.*` addresses ignored), otherwise `release-claim` is `skipped` with a note naming the kept filesystems; and a saved log `.sopctl/logs/down-<ts>.log` (FR-008b, FR-025)
- [ ] T085 [US4] Implement `ops.plan`, `ops.up` and `ops.down` in `src/sopctl/core/ops.py` and `src/sopctl/cli/commands/{plan,up,down}.py`: `plan` runs render, init and plan and lists bootstrap mutations (key, bucket, claim) without running them, so on a fresh project it reports that `up` must bootstrap first instead of initializing against a missing backend; `up` takes `--yes`, `--confirm-destroy` and `--skip-doctor`; NDJSON with `--json`; prompts through the `Confirm` callback
- [ ] T086 [US4] Implement `ops.state_unlock` and `src/sopctl/cli/commands/state.py` (`state unlock LOCK_ID`, typed name or `--confirm-destroy`; `ownership.check()` first; `force-unlock` only after confirmation; tested in T076)

**Checkpoint**: The cluster can be deployed, resumed, re-planned with no changes, and torn down safely.

---

## Phase 7: User Story 5 - Verify the cluster is ready to train (Priority: P2)

**Goal**: `sopctl verify` checks the k8s context, pod health, Helm releases, SSH, Slurm node states and the quickcheck tests including multi-node NCCL, and names failing nodes.

**Independent Test**: On a healthy 2-node cluster, verify passes and shows the NCCL bus bandwidth. With one worker drained, `slurm.nodes` and `quickcheck` fail and name the node and its state (quickstart scenario 7). Offline: the same cases with fake kubectl and ssh.

### Tests for User Story 5

- [ ] T087 [P] [US5] Write `tests/unit/test_verify_parsing.py`: `sinfo --json` fixtures (idle, mixed, allocated, drained, down) map to pass or fail with node names and states; NCCL `Avg bus bandwidth` parsing; HelmRelease not ready; pod error states
- [ ] T088 [US5] Write `tests/integration/test_verify.py` with fake `kubectl` and `ssh` fixtures: a healthy cluster passes; a drained node fails `slurm.nodes` and `quickcheck` naming it; a quickcheck time-out fails with a reason instead of hanging (US5 AS1–AS3)

### Implementation for User Story 5

- [ ] T089 [US5] Implement `src/sopctl/core/cluster.py`: SSH as `data-model.md` Project.cluster.ssh_user with ControlMaster, key `/run/sopctl/ssh/id` and `known_hosts` in the volume (TOFU pin reported); remote commands with secrets over stdin; Slurm JSON queries (`sinfo`, `squeue`, `sacct`, `scontrol show partition`); `df -B1` on Project.cluster.shared_root; and an idempotent, version-stamped helper install under `<shared_root>/bin/` that copies a checksum-verified rclone (research R13)
- [ ] T090 [US5] Implement `src/sopctl/core/verify.py`: `k8s.context`, `k8s.pods`, `k8s.helmreleases`, `ssh.login`, `slurm.nodes` (fails naming each node and its state) and `quickcheck` (deliver `test/quickcheck/*` and `test/common/*` to `/opt/slurm-test`; submit `hello`, `containers`, `nccl_single_node` and `nccl_multi_node` with `--time` limits; parse the bandwidth; name the allocation's nodes on failure), within a 15-minute budget (research R11, FR-026, FR-027)
- [ ] T091 [US5] Implement `ops.verify` in `src/sopctl/core/ops.py` and `src/sopctl/cli/commands/verify.py` (`--skip-quickcheck`, streamed events, `CheckReport` result, exit 1 on any fail)

**Checkpoint**: The cluster's readiness to train is proven before training time is spent.

---

## Phase 8: User Story 6 - Run the demo fine-tuning job (Priority: P3)

**Goal**: The job layer: job file, three-layer validation, code snapshot, secrets, trackers, dataset staging, templates, submission, following and detaching, records, `status`/`logs`/`runs`/`cancel`, and the example training repo tuned to 15–20 minutes.

**Independent Test**: On a verified 2×8-GPU cluster, `sopctl run examples/finetune-demo/job.yaml` starts on both nodes, loss appears in the logs, a checkpoint lands in the artifacts location, and the run record holds every FR-032 field locally and in the bucket (quickstart scenario 8). Offline: the same flow with fakes and moto.

### Tests for User Story 6

- [ ] T092 [P] [US6] Write `tests/unit/test_jobfile.py`: schema errors name the field path and problem (US6 AS1); template-specific required fields; defaults; `tracker: null` disables the project default; a job file outside the mounted paths is refused
- [ ] T093 [P] [US6] Write `tests/unit/test_secrets.py`: `env` and `file` resolution; an unknown kind, an unset variable or an unreadable file exits 3 naming the reference and never the value; a test resolver registered at runtime works without changing others (FR-033b)
- [ ] T094 [P] [US6] Write `tests/unit/test_trackers.py`: the MLflow and W&B environment sets from data-model.md § ExperimentTracker; the credential goes to the secrets file, not `env`; no tracker leaves the environment unchanged
- [ ] T095 [P] [US6] Write `tests/unit/test_render.py` with a golden file `tests/unit/golden/torchrun.sbatch`: `#SBATCH` lines, preamble, secrets loading and `EXIT`/`TERM` trap, `srun … torchrun` with the image digest; StrictUndefined fails on a missing variable; `raw-sbatch` options and conflict warnings
- [ ] T096 [P] [US6] Write `tests/unit/test_snapshot.py` with temporary git repos: clean repo, dirty refused with exit 3, `--allow-dirty` sets `dirty`, subdirectory archive, not a git repo, no commits, missing entrypoint or script (US6 AS5–AS6)
- [ ] T097 [P] [US6] Write `tests/unit/test_fit.py`: each cluster-fit gap gives the suggested `sopctl.yaml` change and `sopctl up` with exit 1; `sbatch --test-only` output is parsed into a start estimate (US6 AS2–AS3)
- [ ] T098 [P] [US6] Write `tests/unit/test_staging.py`: the listing hash is stable and changes with any key, size or ETag; and, running the rendered `sopctl-stage` with bash and a fake `rclone` on a temp dir: concurrent stagers copy once, a cache hit copies nothing, a too-large dataset stops naming both sizes, and a stale temp directory is cleaned (US6 AS7)
- [ ] T099 [P] [US6] Write `tests/unit/test_records.py`: run-state transitions from data-model.md § RunRecord; finalize from `sacct` fixtures (elapsed, exit code, nodes, GPU-hours); never terminal without `sacct`; unreachable login node exits 4 and leaves the record unchanged; records validate against `contracts/run-record.schema.json`
- [ ] T100 [P] [US6] Write `tests/unit/test_interrupts.py`: SIGINT before `sbatch` exits 130 with no record and names any uploaded snapshot; during `sbatch` it is deferred until the record holds the job ID; while following it detaches with exit 0 and `following: "detached"`; `cancel` prompts, exits 3 without a TTY or `--yes`, finalizes on `sacct` `CANCELLED`, leaves the record unchanged after 60 s without confirmation, and is a no-op on a terminal run (US6 AS10–AS11)
- [ ] T101 [P] [US6] Write `tests/contract/test_job_and_record_schemas.py`: `sopctl schema job` accepts both examples in contracts/job-file.md; `sopctl schema run-record` matches `contracts/run-record.schema.json`
- [ ] T102 [US6] Write `tests/integration/test_run_flow.py` (fake `ssh` and `crane`, moto): `run` end to end; the record is written locally and to `<jobs.runs>/<run-id>/record.json` with `job.resolved.yaml` and `job.sbatch`; `status` finalizes it and removes the secrets file; a run left with `secrets.cleanup: unconfirmed` is retried and set to `removed` by the next `run`; `runs --remote` reads it back; a `raw-sbatch` job submits the script unchanged and still writes a record (US6 AS4, AS8, AS9, SC-007)

### Implementation for User Story 6

- [ ] T103 [P] [US6] Create the `JobFile` model in `src/sopctl/core/models/job.py` (`extra="forbid"`) per `data-model.md` JobFile.version, JobFile.name, JobFile.template, JobFile.code, JobFile.entrypoint, JobFile.args, JobFile.script, JobFile.resources.nodes, JobFile.resources.gpus_per_node, JobFile.resources.time_limit, JobFile.resources.partition, JobFile.image, JobFile.image_pull_secret, JobFile.data, JobFile.checkpoints.sync_interval, JobFile.artifacts, JobFile.env, JobFile.secrets and JobFile.tracker
- [ ] T104 [US6] Add `TrainingCodeRepo` and `StagedDataset` to `src/sopctl/core/models/job.py` per `data-model.md` TrainingCodeRepo.toplevel, TrainingCodeRepo.subdir, TrainingCodeRepo.commit, TrainingCodeRepo.dirty, TrainingCodeRepo.archive_url, TrainingCodeRepo.archive_sha256 and StagedDataset.source_url, StagedDataset.url_hash, StagedDataset.source_hash, StagedDataset.size_bytes, StagedDataset.object_count, StagedDataset.staged_at, StagedDataset.last_used_at, StagedDataset.staged_by_run
- [ ] T105 [P] [US6] Create the `RunRecord` model in `src/sopctl/core/models/run_record.py` per `data-model.md` RunRecord (Identity, What ran, Code and image, Scheduler, Outputs, Cluster, Data, Hygiene and Status groups) and `contracts/run-record.schema.json`, with the enums of `data-model.md` RunRecord.status and RunRecord.secrets.cleanup
- [ ] T106 [P] [US6] Implement the `env` and `file` resolvers in `src/sopctl/core/secrets/env.py` and `src/sopctl/core/secrets/file.py`, plus `resolve_all()` in `src/sopctl/core/secrets/registry.py`: values registered with the Redactor, `SafetyRefusal` naming the reference only (research R12, FR-033a, FR-033b)
- [ ] T107 [P] [US6] Implement `src/sopctl/core/trackers/{registry,mlflow,wandb}.py`: pick the job tracker over the project default, return the non-secret env (`MLFLOW_*`/`WANDB_*`, run name or group = run ID) and the secret env routed to the per-run secrets file (FR-033c)
- [ ] T108 [US6] Implement `src/sopctl/core/jobs/jobfile.py`: load YAML with line numbers, map errors to exit 2, apply defaults (partition `main`, artifacts `<jobs.artifacts>/<run-id>/`, sync interval 120 s), resolve `code` relative to the job file, refuse job files outside mounted paths, and build `job_resolved` with secret references only (FR-028)
- [ ] T109 [US6] Implement `src/sopctl/core/jobs/fit.py`: layer 2 (nodes ≤ awake idle nodes, GPUs ≤ per-node GRES, partition exists, data size ≤ free space on the shared root, InfiniBand when nodes > 1) with suggested `sopctl.yaml` changes and `sopctl up`; layer 3 `sbatch --test-only` with the start estimate parsed (FR-029, research R14)
- [ ] T110 [P] [US6] Write `src/sopctl/templates/torchrun.sbatch.j2`: `#SBATCH` from `resources`; the preamble fetches and unpacks the snapshot into `runs/<run-id>/code/` with rclone and per-run credentials, links staged datasets under `SOPCTL_DATA_DIR`, exports every `SOPCTL_*` variable in contracts/training-repo.md, loads the secrets file with `set -a`; an `EXIT`/`TERM` trap runs the final sync and removes the secrets file; starts `sopctl-sync` in the background; runs `srun --container-image=<image@digest> --container-mounts=<shared_root>:<shared_root> torchrun --nnodes … --nproc-per-node … --rdzv-backend=c10d --rdzv-endpoint=$MASTER:29500 <entrypoint> <args>` with `NCCL_DEBUG=INFO` by default
- [ ] T111 [P] [US6] Write `src/sopctl/templates/sopctl-stage.sh.j2` (bash): `flock` the URL lock, re-check `.complete`, compare `rclone size` with `df` free space and stop naming both, copy into a temp directory, write `manifest.json` and `.complete`, rename into place, remove stale temp directories, update `last_used_at` (research R13, FR-033d)
- [ ] T112 [P] [US6] Write `src/sopctl/templates/sopctl-sync.sh.j2` (bash): every `sync_interval`, `rclone copy --update ckpt/ <artifacts>/<run-id>/ckpt/`; on exit, a final copy of `ckpt/` and `out/`; checkpoints always land under the artifacts location (FR-028, FR-031)
- [ ] T113 [US6] Implement `src/sopctl/core/jobs/render.py`: Jinja2 with `StrictUndefined` for `torchrun`; the `raw-sbatch` option builder (`--job-name`, `--output`, `--export=ALL,SOPCTL_RUN_ID,…`) and a warning for each script `#SBATCH` option that conflicts with `resources`
- [ ] T114 [US6] Implement `src/sopctl/core/jobs/snapshot.py` filling `TrainingCodeRepo` (T104): training-repo contract checks (git work tree, at least one commit, entrypoint or script present), dirty refusal unless `--allow-dirty`, `git archive --format=tar.gz HEAD:<subdir>` (plus working changes when dirty), SHA-256, and upload to `<jobs.code>/<run-id>/code.tar.gz` (FR-030, contracts/training-repo.md)
- [ ] T115 [US6] Implement `src/sopctl/core/jobs/staging.py` filling `StagedDataset` (T104): host-side `ListObjectsV2` listing hash, cache-hit check over SSH, `sopctl-stage` invocation on the login node, and per-run credentials over stdin (a Nebius key expiring at the time limit plus 2 h, or the resolved AWS credentials) (research R8, R13)
- [ ] T116 [US6] Extend the helper install in `src/sopctl/core/cluster.py` to render and install `sopctl-stage` and `sopctl-sync` beside rclone, bumping the version stamp
- [ ] T117 [US6] Implement `src/sopctl/core/jobs/records.py`: run ID `<UTC YYYYMMDD-HHMMSS>-<name>-<4 hex>`; create the record at `submitting`/`submitted`; write it locally and to the runs location with `job.resolved.yaml` and `job.sbatch`; finalize from `sacct --json` (GPU-hours = `AllocTRES gres/gpu` × `ElapsedRaw` / 3600); read `runs/<run-id>/tracker.json` (null link with a note when missing); a `retry_pending_cleanup()` helper that retries secrets-file removal for every terminal run whose `data-model.md` RunRecord.secrets.cleanup is `unconfirmed` and updates it; move `data-model.md` RunRecord.status only along the transitions in data-model.md § RunRecord; fill the cluster fields (state URL, workspace `default`, recipe `5.1.0-1`, `slurm_operator_version`) (FR-032, research R15)
- [ ] T118 [US6] Implement `src/sopctl/core/jobs/submit.py`: validate in three layers → `crane digest` (with `image_pull_secret`) → render → show the start estimate and script (`--dry-run` stops here) → snapshot and upload → stage on a cache miss → write the secrets file over SSH stdin with `umask 077` → `sbatch` under `defer_sigint()` → record `submitted`; SIGINT before `sbatch` exits 130 with no record (FR-029, FR-030, FR-033a)
- [ ] T119 [US6] Implement `src/sopctl/core/jobs/follow.py`: `tail -F` of the job output over ControlMaster; on SIGINT print `run <run-id> (Slurm job <id>) is still running` and `sopctl logs <run-id> -f`, exit 0, ignore a second SIGINT; on job end, finalize the record (FR-033, US6 AS10)
- [ ] T120 [US6] Implement `src/sopctl/core/jobs/cancel.py`: look up the record, show run, Slurm job ID and state, confirm, `scancel`, wait up to 60 s for `sacct` `CANCELLED`, finalize `data-model.md` RunRecord.status as `cancelled` and remove the secrets file (RunRecord.secrets.cleanup `removed`, or `unconfirmed`); report and leave terminal runs alone (US6 AS11, research R14)
- [ ] T121 [US6] Implement `ops.run` (calls `retry_pending_cleanup()` from T117 before submitting), `ops.data_stage`, `ops.status` (`squeue` plus finalize and secrets cleanup for terminal runs), `ops.logs`, `ops.runs` (local, `--remote`, `--limit`) and `ops.cancel` in `src/sopctl/core/ops.py`
- [ ] T122 [P] [US6] Implement `src/sopctl/cli/commands/run.py` (`--detach`, `--allow-dirty`, `--dry-run`; `result` with `following`) and `src/sopctl/cli/commands/data.py` (`data stage JOB_FILE`)
- [ ] T123 [P] [US6] Implement `src/sopctl/cli/commands/{status,logs,runs,cancel}.py` with the result shapes in contracts/cli.md § `result` shapes
- [ ] T124 [US6] Add `job` and `run-record` to `src/sopctl/cli/commands/schema.py`
- [ ] T125 [P] [US6] Write `docs/training-repo-contract.md` from contracts/training-repo.md, linking `examples/finetune-demo/` (FR-033e)
- [ ] T126 [P] [US6] Write `docs/access-model.md`: shared cluster identity, that the SSH key gives cluster root and read access to every run's secrets file and staged data, that every user's auth key acts as the project SA with tenant-wide `editors` rights, how to review keys with `sopctl auth --list-keys`, onboarding a data scientist (workspace copy, key, `sopctl auth`) and offboarding (rotate the key through `sopctl up`, delete their SA auth key) (FR-033f, research R20)
- [ ] T127 [P] [US6] Write `examples/finetune-demo/train.py`: Transformers with FSDP under torchrun, `MODEL_ID` (default `Qwen/Qwen2.5-7B-Instruct`), dataset from `$SOPCTL_DATA_DIR/instructions`, loss to stdout every N steps, atomic checkpoints to `$SOPCTL_CHECKPOINT_DIR` every M steps, MLflow or W&B when their variables are set, and on tracker setup or logging failure a warning and training continued with no `tracker.json` (contracts/training-repo.md), `tracker.json` from rank 0 otherwise, non-zero exit on failure (research R17)
- [ ] T128 [P] [US6] Write `examples/finetune-demo/Containerfile` (pinned NGC PyTorch base, pinned `transformers`, `datasets`, `accelerate`) and `examples/finetune-demo/README.md` (build, push to Nebius CR, upload the dataset, run)
- [ ] T129 [P] [US6] Write `examples/finetune-demo/job.yaml` (2 × 8 GPUs, 30-minute limit, per contracts/job-file.md) and the `raw-sbatch` example `examples/finetune-demo/job-raw.yaml` with `examples/finetune-demo/slurm/finetune.sbatch`
- [ ] T130 [US6] Tune `examples/finetune-demo/job.yaml` arguments (sequence length, steps, save interval) on the real cluster so the run finishes in 15–20 minutes with a checkpoint synced mid-run; record the timing in `docs/hand-run.md` (SC-006; live, manual)

**Checkpoint**: The demo job runs end to end; all user stories work.

---

## Phase 9: Polish & Cross-Cutting Concerns

**Purpose**: Release checks that span stories

- [ ] T131 Write `tests/integration/test_secret_canary.py`: the full flow (auth, doctor, up, verify, run, status, cancel, down) against fakes and moto seeded with canary secrets; scan stdout, NDJSON, `.sopctl/logs/`, local and bucket run records and the fake call log's argv for every canary (SC-009, FR-035)
- [ ] T132 [P] Write `tests/live/test_live_demo.py` (`@pytest.mark.live`): a tagged throwaway project through doctor, up, verify and the demo job, with `down --confirm-destroy` in teardown (Constitution V)
- [ ] T133 [P] Write `tests/integration/test_image_hygiene.py` for `./build.sh test`: no credentials or key files under `/opt/sopctl` or `/home/sopctl` in the built image, and no runtime-socket references in the launcher (FR-004, FR-005)
- [ ] T134 [P] Write the repository `README.md`: install from a clone (native local build, no registry), `sopctl version`, the build commands, a pointer to quickstart.md, the dataset cache layout under `<shared_root>/datasets/` and how to free space by hand (no automatic eviction in this feature), Windows (Docker Desktop with WSL2) as best effort
- [ ] T135 Run quickstart.md scenarios 0–10 and record SC-001, SC-002 (four runtime and OS combinations), SC-005, SC-006 and SC-010 results in `docs/validation.md`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: no dependencies
- **Foundational (Phase 2)**: depends on Setup; blocks all story work except the US1 image and launcher tasks
- **US1 (Phase 3)**: T022–T030 and T032–T033 depend only on Setup (different files from Phase 2), so the image and the hand run can start straight away, as plan.md § Phasing Notes asks. T031 (`version`) needs Phase 2
- **US2 (Phase 4)**: depends on Foundational; its tests run in the image from T005. T054 also reads the hand run's (T032) answer on provider-wide default labels; until it is recorded, T054 writes no `sopctl_provider_override.tf`
- **US3 (Phase 5)**: depends on US2 (project model, nebius wrapper, storage, ownership, render); T071–T072 also depend on the hand run (T032)
- **US4 (Phase 6)**: depends on US3, because `up` runs doctor as a gate, and on US2. T081's `unlabelled` rule and `kept` detection also read the hand run's (T032) answers on worker `extra_labels` and `forbid_deletion`
- **US5 (Phase 7)**: code depends on US2 only and can be built offline in parallel with US4; live acceptance needs a cluster from US4 or the hand run
- **US6 (Phase 8)**: depends on US2 and on `cluster.py` from US5 (T089); live acceptance needs a verified cluster
- **Polish (Phase 9)**: depends on every story

### User Story Dependencies

```text
Setup ─▶ Foundational ─▶ US2 ─▶ US3 ─▶ US4
  │                       │      ▲
  └─▶ US1 (image, hand run)┼──────┘ (hand-run snags feed T071)
                           ├─▶ US5 (T089 cluster.py) ─▶ US6
                           └──────────────────────────▶ US6
```

### Within Each User Story

- Test tasks first, confirmed failing
- Models before services, services before `ops`, `ops` before CLI commands
- Templates before the renderer that uses them
- Story checkpoint before moving to the next priority

### Parallel Opportunities

- Setup: T003 and T004 alongside T002
- Foundational: T007, T008, T009, T011, T012, T016–T019 together; then T010 and T013
- US1: T020–T023 and T029 together; the Containerfile tasks T024–T027 are sequential (one file); T030 after T028
- US2: all six tests (T034–T039), then T040, T041, T053, T055, T058 together
- US3: after T062, all seven check modules (T063–T069) together
- US4: T073–T075 and T077–T078 together
- US5 can be built alongside US4
- US6: all ten unit and contract tests (T092–T101); then T103, T105–T107 and T110–T112; later T122–T123 and T125–T129

---

## Parallel Example: User Story 3

```bash
# After the registry (T062), launch every check module together:
Task: "Implement workspace.identity, state.owner, recipe.integrity in src/sopctl/core/doctor/checks/workspace.py"
Task: "Implement identity.whoami, identity.token, project.resolve in src/sopctl/core/doctor/checks/identity.py"
Task: "Implement iam.sa_editors, iam.can_grant in src/sopctl/core/doctor/checks/iam.py"
Task: "Implement storage.roundtrip, storage.versioning, storage.locking in src/sopctl/core/doctor/checks/storage.py"
Task: "Implement network.api, network.registry, network.subnet in src/sopctl/core/doctor/checks/network.py"
Task: "Implement tf.init, tf.validate, tf.fmt, tf.mock_plan in src/sopctl/core/doctor/checks/tf.py"
Task: "Implement input.* checks in src/sopctl/core/doctor/checks/input.py"
```

## Parallel Example: User Story 6

```bash
# Tests first:
Task: "tests/unit/test_jobfile.py"     Task: "tests/unit/test_secrets.py"
Task: "tests/unit/test_trackers.py"    Task: "tests/unit/test_render.py"
Task: "tests/unit/test_snapshot.py"    Task: "tests/unit/test_fit.py"
Task: "tests/unit/test_staging.py"     Task: "tests/unit/test_records.py"
Task: "tests/unit/test_interrupts.py"  Task: "tests/contract/test_job_and_record_schemas.py"

# Then independent models, resolvers and templates:
Task: "JobFile model in src/sopctl/core/models/job.py"
Task: "RunRecord model in src/sopctl/core/models/run_record.py"
Task: "env/file resolvers in src/sopctl/core/secrets/"
Task: "trackers in src/sopctl/core/trackers/"
Task: "src/sopctl/templates/torchrun.sbatch.j2"
Task: "src/sopctl/templates/sopctl-stage.sh.j2"
Task: "src/sopctl/templates/sopctl-sync.sh.j2"
```

---

## Implementation Strategy

### MVP First (User Story 1)

1. Phase 1 Setup, then the US1 image tasks (T022–T030) straight away; the image is built natively on each host, with no registry
2. Hand run (T032): this produces the demo-day fallback (a plain sbatch fine-tune) and the snag log
3. Phase 2 Foundational, then T031 (`version`)
4. **Stop and validate**: quickstart scenarios 0–2 on Linux and macOS

US1 alone gives a pinned, portable toolbox and a working demo fallback.

### Incremental Delivery

1. US1 → portable image and fallback demo
2. US2 + US3 (rest of P1) → project, auth and doctor: the first demo-worthy increment (`sopctl doctor` live)
3. US4 → `plan`/`up`/`down` (record the ~40-minute apply for demo day)
4. US5 → `verify` as a live demo step
5. US6 → the demo fine-tune; tune it to 15–20 minutes
6. Polish → canary scan, live tests, validation log

The hand-run plain-sbatch job stays the fallback at every step after T032.

---

## Notes

- [P] tasks touch different files and do not depend on an incomplete task
- `src/sopctl/core/ops.py`, `image/Containerfile`, `build.sh`, `src/sopctl/core/cluster.py` and `src/sopctl/core/terraform.py` are edited by several tasks: run those tasks in order
- Commit after each task or logical group, using Conventional Commits (Constitution workflow)
- Before merging to `main`: `./build.sh image && ./build.sh test`
- Manual or live tasks: T032, T130, T135
