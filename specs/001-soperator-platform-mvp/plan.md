# Implementation Plan: Soperator Platform Layer MVP with Demo Job Path

**Branch**: `main` (spec dir `specs/001-soperator-platform-mvp`; no feature branch, per spec) | **Date**: 2026-12-06 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/001-soperator-platform-mvp/spec.md`

## Summary

sopctl wraps the self-deployed Soperator Terraform recipe (pinned at 5.1.0-1, upstream commit
`02854da7`) in a pinned container, built natively on amd64 or arm64 hosts, with a POSIX-sh launcher. It adds a project file
(`sopctl.yaml`), browserless auth to a per-project service account, preflight checks
(`doctor`, which `up` also runs as a gate before it creates anything), a resumable
saved-plan `up`/`down`, cluster readiness checks (`verify`) and a thin job layer that runs
the demo fine-tune: `run`, `data stage`, `status`, `logs`, `runs`, `cancel`. Ctrl-C while
following a job only detaches; `cancel` is the one way to end a job, after confirmation. All
users of a project share one cluster identity (the project SSH key, cluster root); per-user
accounts are deferred and the limitation is documented (R20). `auth` previews the service
account, the tenant-wide `editors` membership and the new key, and asks before creating them
(R5).

The orchestrator is Python 3.14, the Ubuntu 26.04 system Python, run from a virtual
environment so the system Python is never modified. It has a framework-free core library and a Typer CLI over it,
so a later web UI can call the same core. It calls the pinned tools (`terraform`, `nebius`,
`kubectl`, `ssh`, `crane`) as subprocesses through one runner that redacts secrets. The recipe
is never edited: sopctl copies `installations/example` into `.sopctl/tf/` (the README's own
step 2), deep-merges generated overrides into `sopctl.auto.tfvars.json`, and writes a backend
override with native S3 state locking. All decisions are in [research.md](./research.md).

## Technical Context

**Language/Version**: Python 3.14 (orchestrator; Ubuntu 26.04's `python3.14` in a uv-managed
virtual environment at `/opt/sopctl/venv`); POSIX sh (installer, launcher, `build.sh`);
bash (cluster-side helpers rendered from templates); HCL only in generated files and one
`terraform test` file. Requirement drivers are in research R1.

**Primary Dependencies**: Typer, Pydantic v2, ruamel.yaml, Jinja2, python-hcl2, boto3, rich.
All are pinned in `uv.lock`. The base image is `ubuntu:26.04` pinned by digest; Ubuntu
packages (python3.14, jq, GNU coreutils, bash, openssh-client, git) are pinned by version and
installed from `snapshot.ubuntu.com` at a fixed timestamp. Downloaded tools are pinned with
per-arch SHA-256 in `image/tools.lock`: uv, Terraform ≥ 1.12, the nebius CLI, kubectl (±1 minor
of k8s 1.36), rclone, AWS CLI v2 and crane (research R2, R3).

**Storage**: Terraform state is in S3-compatible object storage: Nebius by default, AWS
supported. It uses `use_lockfile` locking, versioning and an ownership marker (R7). Job storage
is one provider and bucket with `data/`, `code/`, `artifacts/` and `runs/` prefixes (R8).
Local generated state is JSON and YAML under `.sopctl/`. Cluster-side files live under
`<shared_root>` on the `/data` jail submount (R13). There is no database.

**Testing**: pytest and moto (S3 server mode). Fake CLI scripts on `PATH` replay fixtures.
`terraform test` with `mock_provider` covers the generated overrides against the real recipe.
Live tests are opt-in (`@pytest.mark.live`, `SOPCTL_LIVE=1`). Everything runs through
`./build.sh test` inside the image (R19).

**Target Platform**: an OCI image built natively for the host's architecture (linux/amd64 or
linux/arm64), locally on each host; no registry is used for it. It runs under rootless
Podman or Docker on Linux, and under Podman machine or Docker Desktop on macOS (arm64).
Windows gets best effort via Docker Desktop with WSL2. The target cloud is Nebius AI Cloud,
running Soperator 5.1.0-1 on Managed Kubernetes.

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
| `up` gated by doctor (Clarification 2026-12-06) | R9 `doctor` stage, R10 bootstrap-creatable rule |
| Ctrl-C and cancel (Clarification 2026-12-06) | R14 "Following, detaching and cancelling" |
| Data scientist access (Clarification 2026-12-06) | R20 |

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Gate | Status | How the plan satisfies it |
|---|---|---|---|
| I. Container-First | All tools pinned in the image; host needs only a runtime and git; one build command; runtime config not baked in | ✅ | R3, R4: `ubuntu:26.04` by digest, Ubuntu packages pinned by version from a fixed apt snapshot, downloaded tools in `image/tools.lock` with SHA-256; `./build.sh image` builds natively and needs only the runtime; config from `sopctl.yaml`, mounts, env, args |
| II. Infrastructure as Code | Cloud resources via Terraform; mutating CLI use documented; versions and lock file pinned | ✅ with documented exceptions | The recipe owns every cluster resource. sopctl commits `recipe/terraform.lock.hcl` (upstream has none). Out-of-band mutations are listed in **Remote Mutations Outside Terraform** below and shown in each plan preview (FR-037). |
| III. Safe Remote Operations | Preview before mutation; explicit destructive confirmation; idempotent; no leaked credentials; least privilege | ✅ | `auth` looks up what exists, shows what it will create or reuse (SA, tenant-wide `editors` membership, new key and existing key count) and asks before creating it; `--dry-run` stops there (R5, FR-015). `up` runs the doctor checks before bootstrap and stops on any `fail`; `--skip-doctor` is explicit and logged (R9, FR-017). `up`'s bootstrap stage previews the access key, the Nebius state bucket and the project claim, and asks before creating the bucket or the claim; it never creates the SA or its `editors` membership, which only `auth` does (R9, FR-021a). `down` keeps protected filesystems by excluding them from a targeted destroy plan (a plain `plan -destroy` when none are kept), so they stay in state and under Terraform (Principle II), and releases the claim only when state holds no managed resources, data sources ignored (R9, FR-008b). Saved plan → summary → apply exactly that plan (R9). Stateful destroy needs `--confirm-destroy` even with `--yes`. `cancel` needs confirmation; Ctrl-C never ends a job (R14). Stage records and no-change detection give idempotence. A redactor covers all output (R16). Short-lived storage keys. ⚠ The SA is in `editors`, which the recipe requires; least privilege is limited by upstream. ⚠ All project users share cluster root and the same SA (FR-033f, R20); recorded in Complexity Tracking. |
| IV. Requirements-Driven Tech | Language choices named with drivers; second language justified; deps pinned | ✅ | R1/R2 name Python with its drivers. POSIX sh and bash are justified in Complexity Tracking. `uv.lock`, `tools.lock` and `recipe.lock` are committed. |
| V. Simplicity & Proportional Testing | YAGNI; remote-deciding logic tested offline; live tests opt-in and self-cleaning | ✅ | Offline unit, contract and integration tests cover overrides, plan classification, resume, identity, validation and redaction (R19). Live tests are marked and run `down` in teardown. Deferred items stay out (UI, cost guard, quota API, NeMo/MPI). |
| VI. Wrap Soperator, Don't Fork | Pinned upstream release recorded; no in-place edits; patches as files | ✅ | `recipe/recipe.lock` holds the commit and tarball SHA-256. Files are byte-copied and integrity-checked; overrides only (R6). `recipe/patches/` is empty. Upgrades are a separate change with a plan diff (spec Edge Case). |
| VII. Portable, Labeled Projects | One definition → one project; isolated state; copyable by identifiers; required labels on every labelable resource | ✅ with recorded exception | A per-project state key, an ownership marker, a local identity, and a project claim keyed by the Nebius tenant and project, so one Nebius project hosts at most one sopctl project even when a half-edited copy's default state URL has moved (R7, FR-008b). User labels are optional; `environment`, `sopctl-project` and `managed-by` are always applied. Labels go through worker `extra_labels` and sopctl-owned resources. Recipe resources with no labels input are **reported**, not patched (FR-010, spec Assumptions), and the gap is in Complexity Tracking. The hand run checks for provider-wide default labels, which would close most of it (R9). |
| VIII. One Core, Two Interfaces | Logic in core; CLI covers every operation; JSON plus exit codes; same previews and redaction | ✅ | `sopctl.core.ops` returns results and emits events through a sink, and confirmations are callbacks. The CLI only renders (contracts/cli.md). |
| Platform constraints | Remote S3-compatible state backend with versioning and locking (v1.2.0); Podman and Docker; registries | ✅ | Nebius S3 backend by default, AWS supported, with `use_lockfile` and versioning; doctor checks both (R7, R10). The sopctl image is a standard OCI image built locally, so it stays publishable to Nebius CR, ghcr.io and quay.io with a plain `push`; publishing is out of scope until a CI/CD feature (spec Out of scope). |
| Workflow | Conventional Commits; image builds and tests pass before merge | ✅ | Followed by hand; `./build.sh image && ./build.sh test` is the merge gate. |

**Gate result (pre-research)**: PASS. The exceptions are recorded below.
**Gate result (post-design)**: PASS. Phase 1 artifacts introduced no new violations. The
design narrowed the out-of-band mutations to the list below and kept all cluster resources in
the recipe's Terraform.
**Gate result (re-check after the 2026-12-06 clarifications)**: PASS. The doctor gate on `up`
and the confirmed `cancel` strengthen Principle III. The shared cluster identity (FR-033f) is
a least-privilege limitation (a SHOULD in Principle III), recorded in Complexity Tracking
with the deferral that removes it.
**Gate result (re-check after the 2026-12-07 analysis)**: PASS. `auth` now previews and
confirms its mutations (Principle III). The label gap and the shared, tenant-wide service
account are recorded in Complexity Tracking (Principle VII, Governance). The image uses a
digest-pinned Ubuntu 26.04 base, a fixed apt snapshot and pinned tools, and builds natively
with only a container runtime (Principle I).
**Gate result (re-check after the second 2026-12-07 analysis)**: PASS. `up` no longer
creates a bucket, claim or Terraform resource before its preview; the only earlier calls are
short-lived access-key creates and deletes (`identity`, `doctor`, `bootstrap`). Its bootstrap
stage shows the access key, the state bucket and the project claim, and asks before creating
the bucket or the claim. It no longer creates the SA or its `editors` membership; `auth`
alone does (Principle III, FR-021a). A project claim keyed by the Nebius tenant and project
enforces one sopctl project per Nebius project (Principle VII, FR-008b). Offline tests now cover `state unlock`, bootstrap idempotence and
`down`'s jail warning (Principle V). sopctl's own pinned files ship in `/opt/sopctl/pins/`,
so the installed container never reads the repository (Principle I, R3). `down` keeps
protected filesystems through a targeted destroy plan, not `terraform state rm`. They stay
managed in state, and deleting them goes through `recipe_overrides`, `up` and `down`, never
the console (Principle II, R9).
**Gate result (re-check after the third and fourth 2026-12-07 analyses)**: PASS. The
statement that `up` makes no mutating call before its confirmation is narrowed to what
`identity` and `doctor` need: short-lived access-key creates and deletes, shown but not
prompted, as runtime credentials (Principle III, R9, R19). `down` saves an untargeted destroy
plan when no protected filesystem is kept, and releases the project claim once state holds no
managed resources, ignoring data sources (FR-008b, FR-025). Checkpoints sync under the
artifacts location (FR-028), and the training-repo contract keeps training when the tracker is
unreachable. None of these changes adds a mutation or a violation.

### Remote Mutations Outside Terraform (Constitution II, FR-037)

`auth` shows the first three rows in its own preview and asks before running them; no other
command runs them. `up`'s `bootstrap` stage shows the access key, the state bucket and the
project claim in its own summary, and asks before creating the bucket or the claim (R9).
`down`'s summary lists the key deletions and the claim release. Short-lived storage access
keys are created and deleted by `identity` and `doctor` before any preview; they are runtime
credentials and appear in the stage output, not in a confirmation. Every other mutation below
is shown in the `plan`/`up` preview's `out_of_band` list before it runs.

| Operation | Tool | Command(s) | Why not Terraform |
|---|---|---|---|
| Create or reuse the service account (`auth` only) | nebius CLI | `iam service-account create` | Bootstrap: Terraform runs *as* this account and stores state with its key. `.envrc` does the same. |
| Add the SA to the tenant `editors` group (`auth` only) | nebius CLI | `iam group-membership create` | Bootstrap, as above. Tenant-scoped, outside the project's state. |
| Generate the SA auth key | nebius CLI | `iam auth-public-key generate` | A credential delivered to the credentials volume; it must never enter Terraform state. |
| Create and delete short-lived storage access keys | nebius CLI | `iam v2 access-key create/delete` | Runtime credential with a 1-day (or job-length) expiry, rotated per use. In state it would leak and churn. |
| Create the Nebius state bucket, which also holds the project claim (if missing; created even when state is on AWS, for the claim) | nebius CLI | `storage bucket create --versioning-policy enabled` | The state store cannot be declared in the state it holds. AWS buckets are never created. |
| Write the ownership marker, the project claim (bootstrap) and the doctor probe objects; delete the claim (`down`, once state is empty) | boto3 | conditional PutObject, DeleteObject | Data objects, not infrastructure. |
| Upload code snapshots and run records; stage datasets; sync checkpoints | boto3, rclone | PutObject, `rclone copy` | Runtime data movement for jobs. |
| Submit or cancel jobs (`cancel` after confirmation); quickcheck jobs | ssh → Slurm | `sbatch`, `scancel` | Runtime actions on existing resources (allowed by II). |
| Install helper binaries and per-run files on the jail | ssh | write under `<shared_root>` | Files on an existing filesystem, not cloud resources. |
| Clear a stale state lock | terraform | `force-unlock` via `sopctl state unlock` | Recovery action. Needs typed confirmation. |

## Project Structure

### Documentation (this feature)

```text
specs/001-soperator-platform-mvp/
├── plan.md                         # This file
├── research.md                     # Phase 0: decisions R1–R20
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
build.sh                            # POSIX sh: image | test | test-live
image/
├── Containerfile                   # stages: tools → recipe → runtime → dev
└── tools.lock                      # base digest, apt snapshot, package and tool versions, per-arch SHA-256
recipe/
├── recipe.lock                     # upstream repo, commit 02854da7, version 5.1.0-1, tarball sha256
├── terraform.lock.hcl              # provider lock for linux_amd64 + linux_arm64
├── sopctl_overrides.tftest.hcl     # mock-provider plan over generated tfvars (R6)
└── patches/                        # empty; documented patch files only (Constitution VI)
launcher/
├── install.sh                      # POSIX sh installer: build natively from the clone, install the shim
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
│   ├── ownership.py                # marker and project claim read/write/release, refusal errors
│   ├── up.py / down.py               # up runs doctor as its first remote stage (R9)
│   ├── doctor/                     # registry.py + checks/{workspace,identity,iam,storage,network,tf,input}.py
│   ├── verify.py
│   ├── cluster.py                  # ssh (ControlMaster), slurm JSON queries, helper install
│   ├── jobs/                       # jobfile.py, fit.py, render.py, snapshot.py, submit.py, follow.py, cancel.py, records.py, staging.py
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
├── training-repo-contract.md
└── access-model.md                 # shared cluster identity and its risks; onboarding a data scientist (FR-033f, R20)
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
| SA in tenant `editors` group (broad privilege), and every project user's auth key acts as that SA | The recipe requires it (`.envrc`); `auth` previews the grant and lists keys (`--list-keys`) | A narrower custom role is not supported by the pinned recipe; a second, narrower SA for data scientists' `run`/`logs` needs its own IAM design and is deferred with per-user accounts. The risk is documented in `docs/access-model.md` |
| Recipe resources without labels (Principle VII) | The pinned recipe's only labels input is worker `extra_labels`; editing recipe files would break Principle VI | Patching the recipe forks it; labelling after apply with the CLI creates drift (Principle II). `up` reports every unlabelled resource; the hand run checks for provider-wide default labels, set through a generated `*_override.tf` if available (R9) |
| sopctl-owned provider lock file for an upstream recipe | Constitution II requires a committed lock; upstream ships none | Unlocked providers break reproducibility and the offline mirror |
| All project users share cluster root via the project SSH key (FR-033f) | The recipe gives root keys only; the demo has one trusted team; spec defers per-user accounts | Per-user Linux/Slurm accounts need user provisioning in the jail, per-user secrets ownership and key distribution, which is a feature of its own. The risk is documented in `docs/access-model.md` (R20) |
