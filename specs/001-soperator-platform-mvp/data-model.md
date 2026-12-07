# Data Model: Soperator Platform Layer MVP with Demo Job Path

**Feature**: [spec.md](./spec.md) | **Plan**: [plan.md](./plan.md) | **Research**: [research.md](./research.md)

Entities are Pydantic models in `src/sopctl/core/models/`. On-disk formats are given per
entity. Field-level detail for the user-edited files is in [contracts/](./contracts/); this
file covers structure, relationships, validation and state.

## Overview

```text
Workspace ──1:1── Project (sopctl.yaml) ──1:1── Terraform state (StorageLocation "state")
   │                 │                                  └── OwnershipMarker
   │                 ├──1:1── Nebius project ── ProjectClaim (default Nebius state bucket)
   │                 ├── StorageLocation "jobs" (data, code, artifacts, runs prefixes)
   │                 ├── ExperimentTracker? (default)
   │                 └── GeneratedOverride ──derived from── pinned Recipe
   ├── .sopctl/identity.json  (LocalIdentity)
   ├── .sopctl/stages/*.json  (StageRecord)
   └── .sopctl/runs/<id>/     (RunRecord, local copy)

JobFile ──points at── TrainingCodeRepo (snapshot per run)
   ├── SecretRef*           (resolved at submit, never stored)
   ├── ExperimentTracker?   (overrides project default)
   └── data → StagedDataset (cache on cluster shared root)

RunRecord ──refs── JobFile (resolved), TrainingCodeRepo@sha, image digest, cluster identity
CheckResult  ◀── doctor / verify
```

---

## Project

Source: `sopctl.yaml` at the workspace root. Contract: [contracts/project-file.md](./contracts/project-file.md).

| Field | Type | Rules |
|---|---|---|
| `version` | const | `1` for this feature; required |
| `name` | slug | `^[a-z][a-z0-9-]{1,30}[a-z0-9]$`; used in names (service account, profile, labels) |
| `environment` | enum | `dev`, `staging`, `prod` |
| `nebius.tenant_id` | string | `^tenant-` |
| `nebius.project_id` | string | `^project-` |
| `nebius.region` | string | must equal the project's region (`project.resolve`) |
| `nebius.subnet_id` | string? | default: first subnet in the project, as `.envrc` does |
| `cluster.platform` | string | e.g. `gpu-h100-sxm`; checked in the region |
| `cluster.preset` | string | e.g. `8gpu-128vcpu-1600gb` |
| `cluster.nodes` | int ≥ 1 | worker count |
| `cluster.infiniband_fabric` | string | must match the region and platform |
| `cluster.awake_nodes` | int | default `= nodes`; ≤ `nodes` |
| `cluster.auto_resume` | bool | default `false` |
| `cluster.min_job_nodes` | int | default `= nodes`; used by `input.awake_nodes` |
| `cluster.jail_size_gib` | int | jail filesystem created with `forbid_deletion = true` |
| `cluster.data_submount` | object | `{size_gib}` (created, protected) **or** `{existing_id}` (attached as a submount) |
| `cluster.shared_root` | abs path | default `/data/sopctl`; must lie under a submount path |
| `cluster.ssh_public_key` | string or `file:` path | parsed as an OpenSSH public key |
| `cluster.ssh_user` | string | default `root` (recipe gives root keys); the one cluster identity every project user shares (FR-033f, research R20) |
| `cluster.o11y` | bool | default `false` |
| `cluster.production` | bool | default `false`; `true` requires `cluster.iam_merge_request_url` |
| `cluster.iam_merge_request_url` | URL? | `https://` URL; required when `production: true`, ignored otherwise; checked by `input.production` |
| `cluster.recipe_overrides` | map | escape hatch: extra top-level recipe variables, deep-merged last; doctor shows them |
| `auth.service_account` | string? | default `sopctl-<name>-sa` |
| `storage.state` | StorageLocation | default Nebius bucket `tfstate-slurm-k8s-<md5>` with prefix `sopctl/<name>/<environment>` |
| `storage.jobs` | JobStorage | required for `run`/`data stage` |
| `tracker` | ExperimentTracker? | project default |
| `labels` | map[str,str] | optional user labels; keys `environment`, `sopctl-project`, `managed-by` are reserved |

**Derived**:
- `identity = (name, environment, tenant_id, project_id)`, the tuple compared against
  `LocalIdentity`, `OwnershipMarker` and `ProjectClaim`.
- `effective_labels = labels ∪ {environment, sopctl-project: name, managed-by: sopctl}`.
- `cli_profile = sopctl-<name>` (FR-016).

**Validation beyond the schema** (raised as doctor `input.*` checks, not load errors, so the
user sees every problem at once):

| Rule | Check |
|---|---|
| `awake_nodes ≤ nodes` | `input.awake_nodes` |
| `awake_nodes ≥ min_job_nodes` unless `auto_resume` | `input.awake_nodes` |
| `production ⇒ iam_merge_request_url` | `input.production` |
| `o11y ⇒ soperator-telemetry profile exists` | `input.o11y` |
| a `data_submount.existing_id` is never used as the jail | `input.jail_existing` |
| `shared_root` lies under the data submount's mount path (`/data`) | `input.shared_root` |

## StorageLocation

| Field | Type | Rules |
|---|---|---|
| `url` | string | `^s3://[a-z0-9][a-z0-9.-]{1,61}[a-z0-9](/.*)?$`; a trailing `/` is normalized away |
| `provider` | enum | `nebius`, `aws` |

**Derived**: `bucket`, `prefix`, `endpoint` (nebius: `https://storage.<region>.nebius.cloud:443`;
aws: the bucket region's endpoint), `credential_source` (nebius: a cached service-account
access key; aws: the default AWS chain).

## JobStorage

| Field | Type | Rules |
|---|---|---|
| `provider` | enum | one provider for all job prefixes (FR-013) |
| `bucket` | string | |
| `data` / `code` / `artifacts` / `runs` | prefix string | defaults `data/`, `code/`, `artifacts/`, `runs/`; no prefix may be a parent of another |

Each prefix resolves to a `StorageLocation`. Together with the state location, at most two
buckets are used.

## LocalIdentity

`.sopctl/identity.json`: `{identity tuple, state_url, created_at, sopctl_version}`.

- Created by the first command that writes anything under `.sopctl/`.
- If it differs from `Project.identity` or `storage.state.url`, every command except `doctor`
  (which reports it) and `workspace reset` refuses with exit 3 (FR-008a).

## OwnershipMarker

`<state prefix>/sopctl-owner.json`: `{name, environment, tenant_id, project_id, created_at,
created_by_sopctl_version}`.

- Written once, by `up` stage `marker`, with a conditional put (`If-None-Match: *`).
- Checked before any command that reads or writes remote state. A mismatch refuses with exit 3
  and names the recorded owner (FR-008, US2 AS5, SC-008).
- Never rewritten. Moving a project to a new state location means a new marker there.

## ProjectClaim

`s3://tfstate-slurm-k8s-<md5(tenant_id-project_id)>/sopctl/project-claim.json` (Nebius
provider): `{name, environment, tenant_id, project_id, state_url, created_at,
created_by_sopctl_version}`. The location depends only on the Nebius tenant and project, so
every workspace that targets a Nebius project finds the same claim, wherever its own state
lives (FR-008b, Constitution VII).

- Written by `up` stage `bootstrap`, after the bootstrap summary is confirmed, with a
  conditional put (`If-None-Match: *`). The bucket is the recipe's default state bucket;
  bootstrap creates it (versioned, labelled) when missing, even if the project keeps its state
  on AWS.
- Checked with the OwnershipMarker before any command that reads or writes remote state. A
  claim naming a different identity refuses with exit 3 and names the recorded owner. An
  unchanged copy (same identity) passes.
- Deleted by `down` stage `release-claim` only when a successful destroy leaves the project's
  state empty (no managed resources; leftover `data.*` data sources are ignored), so the Nebius project can then host a different sopctl project. It is kept
  after a failed destroy and while protected filesystems remain in state (research R9).

## Recipe and GeneratedOverride

**Recipe** (read-only, in the image): `{version: "5.1.0", subversion: 1, source_repo,
commit: "02854da7…", tarball_sha256, file_manifest: {path: sha256}}` from `recipe/recipe.lock`.

**GeneratedOverride** (`.sopctl/tf/soperator/installations/sopctl/`):

| File | Content |
|---|---|
| `sopctl.auto.tfvars.json` | the top-level variables sopctl sets, each deep-merged onto the upstream value (research R6) |
| `sopctl_backend_override.tf` | `backend "s3"` with bucket, key, endpoint, region, `use_lockfile = true` |
| `.sopctl-manifest.json` | input hash and the hashes of the copied recipe files, for `recipe.integrity` and stage resume |

Secrets and per-run identifiers (`aws_*`, tenant/project/subnet, o11y IDs) are passed as
`TF_VAR_*` environment variables and are never written to these files.

## CheckResult

| Field | Type | Rules |
|---|---|---|
| `id` | string | stable, dotted (`storage.locking`) |
| `title` | string | one line |
| `status` | enum | `pass`, `warn`, `fail`, `skip` |
| `reason` | string | plain language; required unless `pass` |
| `fix` | string? | required when `fail` |
| `details` | object? | check-specific (e.g. NCCL bandwidth, node states); redacted |
| `duration_ms` | int | |

**Aggregate**: a `CheckReport` is `{kind: doctor|verify, results[], summary{pass,warn,fail,skip}, ok}`.
`ok` is true when there is no `fail`. Exit code 0 if ok, else 1.

## StageRecord

`.sopctl/stages/<operation>.json` for `up` and `down`.

| Field | Type |
|---|---|
| `operation` | `up` or `down` |
| `attempt_id` | uuid |
| `stages[]` | `{name, status, inputs_hash, started_at, finished_at, error?, note?}`; `note` records e.g. `doctor checks skipped by --skip-doctor` |
| `plan_file` | path to the saved plan (up; for down, the targeted destroy plan) |
| `log_file` | path under `.sopctl/logs/` |

**Stage states**:

```text
pending ──start──▶ running ──ok──▶ done
   │                 │
   └──--skip-doctor (doctor), or state not empty (release-claim)──▶ skipped
                     │
                     ├──error / interrupt──▶ failed ──re-run──▶ running
                     └──(apply interrupted)──▶ failed; resume re-enters at `plan`
done ──inputs_hash changed──▶ pending (stage and all after it)
```

The `doctor` stage is the exception to resume: it always re-runs on every `up` (it checks the
live environment, not local inputs). Any `fail` leaves it `failed` and stops `up` before
`bootstrap`.

Stage order for `up`: `identity → doctor → bootstrap → render → init → plan → confirm →
apply → marker → post`. For `down`: `identity → render → init → plan-destroy → confirm →
destroy → cleanup-keys → release-claim`. `plan-destroy` saves a targeted destroy plan that
excludes protected filesystems, which stay in state; with none to keep, it saves a plain
`plan -destroy` with no `-target`. `release-claim` is a no-op, recorded as
`skipped` with a note, while state is not empty.

`bootstrap` previews before it mutates: it looks up the storage access key, the Nebius state
bucket and the ProjectClaim, shows `create`/`reuse`/`rotate` per item, and asks `y/N` (or
takes `--yes`) when it will create the bucket or the claim. Rotating only the short-lived
access key is shown but not prompted. It never creates the service account or its `editors`
membership (FR-021a); those come from `auth`.

## SecretRef

String form `<kind>:<key>`, e.g. `env:HF_TOKEN`, `file:hf-token`.

| Field | Rules |
|---|---|
| `kind` | registered resolver (`env`, `file`); unknown kinds fail validation |
| `key` | `env`: `^[A-Z_][A-Z0-9_]*$`; `file`: a relative path under `/secrets`, or an absolute path inside a mounted directory |

Job and project files may hold a reference only where a credential is needed: `secrets` map
values, `tracker.credential` and `image_pull_secret`. Run records store the reference string
only.

## ExperimentTracker

| Field | Type | Rules |
|---|---|---|
| `kind` | enum | `mlflow`, `wandb` (pluggable registry) |
| `address` | URL | MLflow tracking URI or W&B base URL |
| `project` | string | MLflow experiment name or W&B project |
| `entity` | string? | W&B only |
| `credential` | SecretRef? | MLflow token or W&B API key |

**Environment given to the job**: mlflow sets `MLFLOW_TRACKING_URI`, `MLFLOW_EXPERIMENT_NAME`
and `MLFLOW_TRACKING_TOKEN` (secret), plus `MLFLOW_RUN_NAME=<run-id>`. wandb sets
`WANDB_BASE_URL`, `WANDB_PROJECT`, `WANDB_ENTITY`, `WANDB_API_KEY` (secret) and
`WANDB_RUN_GROUP=<run-id>`. Secrets go through the per-run secrets file.

## JobFile

Source: any YAML file under a mounted path. Contract: [contracts/job-file.md](./contracts/job-file.md).

| Field | Type | Rules |
|---|---|---|
| `version` | const | `1` for this feature; required |
| `name` | slug | used in run ID and Slurm job name |
| `template` | enum | `torchrun`, `raw-sbatch` |
| `code` | path | relative to the job file; must be inside a git work tree |
| `entrypoint` | string | `torchrun` only; a path inside `code` |
| `args` | list[str] | `torchrun` only |
| `script` | path | `raw-sbatch` only; inside `code` |
| `resources.nodes` | int ≥ 1 | |
| `resources.gpus_per_node` | int 1–8 | |
| `resources.time_limit` | `HH:MM:SS` or minutes | |
| `resources.partition` | string | default `main` |
| `image` | string | OCI reference; required for `torchrun` |
| `image_pull_secret` | SecretRef? | registry credential for digest resolution and pull |
| `data` | list[`{name, url}`] | prefixes under `storage.jobs.data`; staged and mounted at `$SOPCTL_DATA_DIR/<name>` |
| `checkpoints.sync_interval` | duration | default `120s` |
| `artifacts` | prefix? | default `<jobs.artifacts>/<run-id>/` |
| `env` | map[str,str] | non-secret variables |
| `secrets` | map[str, SecretRef] | environment variable name → reference |
| `tracker` | ExperimentTracker? | overrides the project default; `tracker: null` disables it |

**Validation layers** (FR-029): (1) this schema; (2) cluster fit, i.e. nodes ≤ awake idle
nodes, gpus ≤ per-node GRES, partition exists, data size ≤ free space on the shared root, and
InfiniBand present when nodes > 1; (3) `sbatch --test-only`.

## TrainingCodeRepo (snapshot)

| Field | Type |
|---|---|
| `toplevel` | absolute path of the git work tree |
| `subdir` | path of `code` relative to `toplevel` (may be empty) |
| `commit` | 40-hex SHA of `HEAD` |
| `dirty` | bool; true only with `--allow-dirty` |
| `archive_url` | `<jobs.code>/<run-id>/code.tar.gz` |
| `archive_sha256` | hash of the uploaded tarball |

Contract: [contracts/training-repo.md](./contracts/training-repo.md).

## StagedDataset

Stored on the cluster at `<shared_root>/datasets/<url_hash>/<source_hash>/manifest.json`.

| Field | Type |
|---|---|
| `source_url` | s3 URL |
| `url_hash` | first 16 hex of sha256(url) |
| `source_hash` | first 16 hex of sha256(sorted (key, size, etag) listing) |
| `size_bytes` | int |
| `object_count` | int |
| `staged_at` / `last_used_at` | timestamps |
| `staged_by_run` | run ID or `data-stage` |

**States**: `absent → staging (lock held, tmp dir) → complete (.complete present)`. A failed
stage leaves only a temporary directory, which the next stager removes under the lock.
`last_used_at` is updated by each run that uses the entry.

## RunRecord

Local `.sopctl/runs/<run-id>/record.json`, remote `<jobs.runs>/<run-id>/record.json`.
Schema: [contracts/run-record.schema.json](./contracts/run-record.schema.json).

| Group | Fields |
|---|---|
| Identity | `run_id`, `job_name`, `project` (identity tuple), `created_at`, `sopctl_version` |
| What ran | `job_resolved` (job file with defaults applied, secret refs only), `rendered_script`, `template` |
| Code and image | `code.commit`, `code.dirty`, `code.subdir`, `code.archive_url`, `image.ref`, `image.digest` |
| Scheduler | `slurm.job_id`, `slurm.partition`, `slurm.state`, `slurm.exit_code`, `slurm.elapsed_s`, `slurm.nodes[]`, `slurm.gpu_hours`, `slurm.start_estimate` |
| Outputs | `logs.path` (cluster), `artifacts.url`, `checkpoints.url`, `tracker.kind`, `tracker.link` (nullable, with `tracker.note`) |
| Cluster | `cluster.state_url`, `cluster.terraform_workspace`, `cluster.recipe_version`, `cluster.soperator_version` |
| Data | `datasets[]`: `{name, url, source_hash, cache_hit}` |
| Hygiene | `secrets.refs[]` (references only), `secrets.cleanup` |
| Status | `status`, `finalized_at` |

**Constrained fields** (the same enums as `contracts/run-record.schema.json`):

| Field | Rules |
|---|---|
| `status` | enum `submitting`, `failed_to_submit`, `submitted`, `running`, `completed`, `failed`, `cancelled`, `timeout`, `node_fail`; transitions below |
| `secrets.cleanup` | enum `not_applicable` (no secrets file was written), `pending` (run not finished), `removed`, `unconfirmed` (removal could not be confirmed; retried by the next `status` or `run`) |

**Run states**:

```text
validated ──upload+stage──▶ submitting ──sbatch ok──▶ submitted ──▶ running
    │                           │                                     │
    └─fail─▶ (no record)        └─sbatch fail─▶ failed_to_submit       ▼
                                          completed | failed | cancelled | timeout | node_fail
```

- No record exists before `submitting`, so a refused run leaves no record claiming anything.
- `submitted` and `running` come from `squeue`. Terminal states come from `sacct` and set
  `finalized_at`; only finalized records carry `slurm.elapsed_s` and `slurm.gpu_hours`.
- If the login node is unreachable, the record is left unchanged and the command exits 4. A
  record never moves to a terminal state without `sacct` evidence (Edge Case).
- Ctrl-C while following never changes the state: the job keeps running (research R14). A
  Ctrl-C during `sbatch` is held until the record reaches `submitted`.
- `sopctl cancel` (after confirmation) moves `submitted` or `running` to `cancelled` once
  `sacct` reports `CANCELLED`, and removes the secrets file (`secrets.cleanup: removed`). On a
  terminal record it changes nothing.
