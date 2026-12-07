# Implementation Plan: Soperator Platform Layer MVP with Demo Job Path

**Branch**: `main` (spec dir `specs/001-soperator-platform-mvp`; no feature branch, per spec) | **Date**: 2026-12-06 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/001-soperator-platform-mvp/spec.md`

## Summary

sopctl wraps the self-deployed Soperator Terraform recipe (pinned at 5.1.0-1, upstream commit
`02854da7`) in a pinned multi-arch container with a POSIX-sh launcher. It adds a project file
(`sopctl.yaml`), browserless auth to a per-project service account, preflight checks
(`doctor`), a resumable saved-plan `up`/`down`, cluster readiness checks (`verify`) and a thin
job layer that runs the demo fine-tune: `run`, `data stage`, `status`, `logs`, `runs`.

The orchestrator is Python 3.13. It has a framework-free core library and a Typer CLI over it,
so a later web UI can call the same core. It calls the pinned tools (`terraform`, `nebius`,
`kubectl`, `ssh`, `crane`) as subprocesses through one runner that redacts secrets. The recipe
is never edited: sopctl copies `installations/example` into `.sopctl/tf/` (the README's own
step 2), deep-merges generated overrides into `sopctl.auto.tfvars.json`, and writes a backend
override with native S3 state locking. All decisions are in [research.md](./research.md).

## Technical Context

**Language/Version**: Python 3.13 (orchestrator); POSIX sh (installer, launcher, `build.sh`);
bash (cluster-side helpers rendered from templates); HCL only in generated files and one
`terraform test` file. Requirement drivers are in research R1.

**Primary Dependencies**: Typer, Pydantic v2, ruamel.yaml, Jinja2, python-hcl2, boto3, rich.
All are pinned in `uv.lock`. Image tools are pinned with per-arch SHA-256 in `image/tools.lock`:
Terraform ≥ 1.12, the nebius CLI, kubectl (±1 minor of k8s 1.36), jq, GNU coreutils, bash,
openssh-client, git, rclone, AWS CLI v2 and crane (research R2, R3).

**Storage**: Terraform state is in S3-compatible object storage: Nebius by default, AWS
supported. It uses `use_lockfile` locking, versioning and an ownership marker (R7). Job storage
is one provider and bucket with `data/`, `code/`, `artifacts/` and `runs/` prefixes (R8).
Local generated state is JSON and YAML under `.sopctl/`. Cluster-side files live under
`<shared_root>` on the `/data` jail submount (R13). There is no database.

**Testing**: pytest and moto (S3 server mode). Fake CLI scripts on `PATH` replay fixtures.
`terraform test` with `mock_provider` covers the generated overrides against the real recipe.
Live tests are opt-in (`@pytest.mark.live`, `SOPCTL_LIVE=1`). Everything runs through
`./build.sh test` inside the image (R19).

**Target Platform**: an OCI image for linux/amd64 and linux/arm64. It runs under rootless
Podman or Docker on Linux, and under Podman machine or Docker Desktop on macOS (arm64).
Windows gets best effort via Docker Desktop with WSL2. The target cloud is Nebius AI Cloud,
running Soperator 5.1.0 on Managed Kubernetes.

**Project Type**: CLI tool (single Python package with a core library + CLI), plus a container image and a shell launcher.

**Performance Goals**: installer to doctor result in under 15 minutes (SC-001); `verify` in
under 15 minutes (SC-005); the demo job in 15–20 minutes on 2 × 8 GPUs (SC-006). Doctor runs
independent checks in parallel. `terraform init` is offline from the image's provider mirror.

**Constraints**:
- No credentials in the image, files, arguments, logs, records or JSON (FR-005, FR-035).
- No Docker socket and no Docker-only flags (FR-004).
- Recipe files are never modified (FR-007).
- Every remote mutation is previewed (Constitution III).
- Destroying a stateful resource needs a typed name or `--confirm-destroy` (FR-022).

**Scale/Scope**: one developer; one demo environment (2 GPU nodes) plus copies for further
environments; about 16 CLI commands; about 25 doctor checks; 6 verify checks; 2 job
templates.

No NEEDS CLARIFICATION items remain. Each open point the design overview listed is resolved in
research.md or carried as an explicit hand-run verification item:

| Open point | Resolution |
|---|---|
| Orchestrator language | R1 |
| Quota subcommand | deferred by spec; `input.platform_preset` checks availability only |
| Caller's grant right | R5 heuristic, confirmed during the hand run |
| Pyxis accepts digest references | R15, confirmed during the hand run |
| IB fabric table | R10 `fabrics.yaml`, refreshed during the hand run |

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Gate | Status | How the plan satisfies it |
|---|---|---|---|
| I. Container-First | All tools pinned in the image; host needs only a runtime and git; one build command; runtime config not baked in | ✅ | R3, R4: `image/tools.lock` with SHA-256; `./build.sh image`; config from `sopctl.yaml`, mounts, env, args |
| II. Infrastructure as Code | Cloud resources via Terraform; mutating CLI use documented; versions and lock file pinned | ✅ with documented exceptions | The recipe owns every cluster resource. sopctl commits `recipe/terraform.lock.hcl` (upstream has none). Out-of-band mutations are listed in **Remote Mutations Outside Terraform** below and shown in each plan preview (FR-037). |
| III. Safe Remote Operations | Preview before mutation; explicit destructive confirmation; idempotent; no leaked credentials; least privilege | ✅ | Saved plan → summary → apply exactly that plan (R9). Stateful destroy needs `--confirm-destroy` even with `--yes`. Stage records and no-change detection give idempotence. A redactor covers all output (R16). Short-lived storage keys. ⚠ The SA is in `editors`, which the recipe requires; least privilege is limited by upstream. |
| IV. Requirements-Driven Tech | Language choices named with drivers; second language justified; deps pinned | ✅ | R1/R2 name Python with its drivers. POSIX sh and bash are justified in Complexity Tracking. `uv.lock`, `tools.lock` and `recipe.lock` are committed. |
| V. Simplicity & Proportional Testing | YAGNI; remote-deciding logic tested offline; live tests opt-in and self-cleaning | ✅ | Offline unit, contract and integration tests cover overrides, plan classification, resume, identity, validation and redaction (R19). Live tests are marked and run `down` in teardown. Deferred items stay out (UI, cost guard, quota API, NeMo/MPI). |
| VI. Wrap Soperator, Don't Fork | Pinned upstream release recorded; no in-place edits; patches as files | ✅ | `recipe/recipe.lock` holds the commit and tarball SHA-256. Files are byte-copied and integrity-checked; overrides only (R6). `recipe/patches/` is empty. Upgrades are a separate change with a plan diff (spec Edge Case). |
| VII. Portable, Labeled Projects | One definition → one project; isolated state; copyable by identifiers; required labels on every labelable resource | ✅ with reported gaps | A per-project state key, an ownership marker and a local identity (R7). Labels go through worker `extra_labels` and sopctl-owned resources. Recipe resources with no labels input are **reported**, not patched (FR-010, spec Assumptions). |
| VIII. One Core, Two Interfaces | Logic in core; CLI covers every operation; JSON plus exit codes; same previews and redaction | ✅ | `sopctl.core.ops` returns results and emits events through a sink, and confirmations are callbacks. The CLI only renders (contracts/cli.md). |
| Platform constraints | Remote S3-compatible state backend with versioning and locking (v1.2.0); Podman and Docker; registries | ✅ | Nebius S3 backend by default, AWS supported, with `use_lockfile` and versioning; doctor checks both (R7, R10). Pushes go to Nebius CR, ghcr.io and quay.io. |
| Workflow | Conventional Commits; image builds and tests pass before merge | ✅ | Followed by hand; `./build.sh image && ./build.sh test` is the merge gate. |

**Gate result (pre-research)**: PASS. The exceptions are recorded below.
**Gate result (post-design)**: PASS. Phase 1 artifacts introduced no new violations. The
design narrowed the out-of-band mutations to the list below and kept all cluster resources in
the recipe's Terraform.

### Remote Mutations Outside Terraform (Constitution II, FR-037)

Each mutation below is shown in the `plan`/`up` preview's `out_of_band` list before it runs.

| Operation | Tool | Command(s) | Why not Terraform |
|---|---|---|---|
| Create or reuse the service account | nebius CLI | `iam service-account create` | Bootstrap: Terraform runs *as* this account and stores state with its key. `.envrc` does the same. |
| Add the SA to the tenant `editors` group | nebius CLI | `iam group-membership create` | Bootstrap, as above. Tenant-scoped, outside the project's state. |
| Generate the SA auth key | nebius CLI | `iam auth-public-key generate` | A credential delivered to the credentials volume; it must never enter Terraform state. |
| Create and delete short-lived storage access keys | nebius CLI | `iam v2 access-key create/delete` | Runtime credential with a 1-day (or job-length) expiry, rotated per use. In state it would leak and churn. |
| Create the state bucket (Nebius, if missing) | nebius CLI | `storage bucket create --versioning-policy enabled` | The state store cannot be declared in the state it holds. AWS buckets are never created. |
| Write the ownership marker and the doctor probe objects | boto3 | conditional PutObject, DeleteObject | Data objects, not infrastructure. |
| Upload code snapshots and run records; stage datasets; sync checkpoints | boto3, rclone | PutObject, `rclone copy` | Runtime data movement for jobs. |
| Submit or cancel jobs; quickcheck jobs | ssh → Slurm | `sbatch`, `scancel` | Runtime actions on existing resources (allowed by II). |
| Install helper binaries and per-run files on the jail | ssh | write under `<shared_root>` | Files on an existing filesystem, not cloud resources. |
| Clear a stale state lock | terraform | `force-unlock` via `sopctl state unlock` | Recovery action. Needs typed confirmation. |

## Project Structure

### Documentation (this feature)

```text
specs/001-soperator-platform-mvp/
├── plan.md                         # This file
├── research.md                     # Phase 0: decisions R1–R19
├── data-model.md                   # Phase 1: entities, validation, state machines
├── quickstart.md                   # Phase 1: validation scenarios
├── contracts/
│   ├── cli.md                      # commands, options, exit codes, JSON envelope, confirmations
│   ├── project-file.md             # sopctl.yaml
│   ├── job-file.md                 # job.yaml (torchrun, raw-sbatch)
│   ├── training-repo.md            # what a training repo must contain; env it receives
│   ├── launcher.md                 # installer, shim mounts, build commands
│   └── run-record.schema.json      # run record JSON Schema
├── checklists/requirements.md
└── tasks.md                        # Phase 2 (/speckit-tasks; not created here)
```

### Source Code (repository root)

```text
build.sh                            # POSIX sh: image | test | test-live | push
image/
├── Containerfile                   # stages: tools → recipe → runtime → dev
└── tools.lock                      # tool versions + per-arch SHA-256
recipe/
├── recipe.lock                     # upstream repo, commit 02854da7, version 5.1.0-1, tarball sha256
├── terraform.lock.hcl              # provider lock for linux_amd64 + linux_arm64
├── sopctl_overrides.tftest.hcl     # mock-provider plan over generated tfvars (R6)
└── patches/                        # empty; documented patch files only (Constitution VI)
launcher/
├── install.sh                      # POSIX sh installer
└── sopctl                          # POSIX sh shim (mounts, user mapping, env forwarding)
pyproject.toml
uv.lock
src/sopctl/
├── __main__.py
├── cli/                            # Typer app; rendering only (human + --json/NDJSON)
│   ├── app.py
│   ├── render.py
│   └── commands/                   # auth, doctor, plan, up, down, state, verify, data, run, status, logs, runs, cancel, workspace, schema, version
├── core/
│   ├── ops.py                      # public operations the CLI (and later UI) call
│   ├── events.py                   # event sink, confirmation callback protocol
│   ├── models/                     # Pydantic: project, storage, job, run_record, check, stage, tracker, secretref
│   ├── project.py                  # load sopctl.yaml, identity, labels
│   ├── workspace.py                # .sopctl layout, LocalIdentity, reset
│   ├── proc.py                     # subprocess runner: streaming, logging, redaction, env-only secrets
│   ├── redact.py
│   ├── nebius.py                   # nebius CLI wrapper (profile-explicit, JSON)
│   ├── auth.py                     # device sign-in, SA, membership, key, profiles
│   ├── storage.py                  # StorageLocation, providers, access-key cache, conditional put
│   ├── recipe.py                   # materialize .sopctl/tf, integrity manifest
│   ├── overrides.py                # hcl2 parse + deep-merge → sopctl.auto.tfvars.json; backend
│   ├── terraform.py                # init/plan/show/apply/destroy/force-unlock; plan JSON classifier
│   ├── stages.py                   # StageRecord, resume logic
│   ├── ownership.py                # marker read/write, refusal errors
│   ├── up.py / down.py
│   ├── doctor/                     # registry.py + checks/{workspace,identity,iam,storage,network,tf,input}.py
│   ├── verify.py
│   ├── cluster.py                  # ssh (ControlMaster), slurm JSON queries, helper install
│   ├── jobs/                       # jobfile.py, fit.py, render.py, snapshot.py, submit.py, records.py, staging.py
│   ├── secrets/                    # registry.py, env.py, file.py
│   └── trackers/                   # registry.py, mlflow.py, wandb.py
├── templates/                      # torchrun.sbatch.j2, backend.tf.j2, sopctl-stage.sh.j2, sopctl-sync.sh.j2
└── data/                           # stateful_types.yaml, fabrics.yaml
tests/
├── unit/
├── contract/                       # schemas vs contracts/, CLI JSON envelope
├── integration/                    # fake CLIs + moto; seeded doctor cases; secret canary scan
├── fakes/                          # nebius, terraform, ssh, kubectl, crane fake scripts + fixtures
└── live/                           # opt-in, self-cleaning
examples/
├── sopctl.yaml.example
└── finetune-demo/                  # job.yaml, train.py, Containerfile, README (training-repo contract)
docs/
├── hand-run.md                     # README hand-run log; snag → doctor check id → seeded test
└── training-repo-contract.md
.gitignore                          # .sopctl/, .env, *.pem, *credentials*.json, kubeconfig*
```

**Structure Decision**: one Python package (`src/sopctl`) with a strict `core` / `cli` split
(Constitution VIII). Around it sit three non-Python surfaces that the platform requires: the
image definition, the pinned recipe metadata and the POSIX-sh launcher. The example training
repo lives under `examples/` and is snapshotted from its subdirectory (R14, R17). The web UI is
deferred; when it comes it will be `src/sopctl/ui/` over `core.ops`, with no new logic.

## Phasing Notes for /speckit-tasks

The order follows the spec's assumptions:

1. **Image first**: tools, recipe and mirror, so the README hand run (quickstart scenario 2)
   can start immediately. Its snag log feeds the doctor catalogue, the override defaults and
   `fabrics.yaml`.
2. **US1, then US2 and US3** (P1): the launcher, the project and identity model, auth, and
   doctor with its seeded tests.
3. **US4 and US5** (P2): stages, plan classification, up/down, verify.
4. **US6** (P3): job file, snapshot, secrets, staging, templates, submission, records,
   trackers, and the example repo, tuned on the real cluster to 15–20 minutes.

The hand-run plain-sbatch fine-tune is the demo fallback at every point after step 1.

## Complexity Tracking

| Violation / addition | Why needed | Simpler alternative rejected because |
|---|---|---|
| POSIX sh beside Python (installer, shim, `build.sh`) | The host has only a container runtime and git (Constitution I), so code that runs before the container exists cannot be Python | A Python launcher needs Python on the host; a compiled launcher needs a per-OS build pipeline |
| Bash helpers rendered onto the cluster (staging, sync, sbatch preamble) | They run on Slurm nodes inside jobs, where sopctl's Python is not installed | Shipping Python to nodes adds an interpreter dependency to the jail; the helpers are small and template-tested |
| CLI-side remote mutations (table above) | Bootstrap credentials and runtime actions that Terraform cannot or must not hold | Terraform-managing the SA, key and bucket would put secrets in state and needs state to exist before the bucket does |
| SA in tenant `editors` group (broad privilege) | The recipe requires it (`.envrc`) | A narrower custom role is not supported by the pinned recipe; revisit upstream |
| sopctl-owned provider lock file for an upstream recipe | Constitution II requires a committed lock; upstream ships none | Unlocked providers break reproducibility and the offline mirror |
