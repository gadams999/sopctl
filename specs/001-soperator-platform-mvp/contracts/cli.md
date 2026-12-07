# Contract: `sopctl` command line

The CLI is the reference interface (Constitution VIII). Every command below is a thin wrapper
over one core operation in `sopctl.core.ops`. A later UI calls the same operations.

## Global options

| Option | Meaning |
|---|---|
| `--project PATH` / `SOPCTL_PROJECT` | Workspace holding `sopctl.yaml`. Default: walk up from the current directory. |
| `--json` | Machine-readable output (see Output). Turns off colour, prompts and spinners. |
| `--yes` | Confirm non-destructive changes without a prompt. Never confirms destroying stateful resources. |
| `--confirm-destroy NAME` | Confirms destruction of stateful resources; `NAME` must equal the project name. |
| `-v` / `--verbose` | Show the subprocess commands that run (with redaction). |
| `--no-color` | Plain output. |

Without a TTY and without `--yes`, any command that needs confirmation exits 3 instead of
waiting.

## Interrupts (Ctrl-C)

| Command | Effect of Ctrl-C | Exit |
|---|---|---|
| `up`, `down` | Stop after recording the current stage; re-run resumes (research R9) | 130 |
| `run`, before `sbatch` | Abort; nothing submitted, no run record | 130 |
| `run`, during `sbatch` | Held until the job ID is recorded, then as below | 0 |
| `run` (following), `logs -f` | Stop following; the job keeps running. Prints the run ID and `sopctl logs RUN_ID -f` | 0 |

Ctrl-C never cancels a job. Only `sopctl cancel` does.

## Commands

| Command | Purpose | Remote effect | Spec |
|---|---|---|---|
| `sopctl version` | Image version, pinned tool versions, recipe version and commit | none | US1 AS1 |
| `sopctl auth [--timeout 10m] [--yes] [--dry-run]` | Device sign-in; look up the service account, `editors` membership and existing keys; show what will be created or reused and confirm; then create them and the profile. `--dry-run` stops after the summary | creates SA, membership, auth key (after confirmation) | FR-014–016 |
| `sopctl auth --list-keys` | The service account's auth keys: ID, created, expiry | none | FR-015 |
| `sopctl auth --status` | Active profile, identity, SA membership, key expiry; points to `docs/access-model.md` | none | US2 test, FR-033f |
| `sopctl doctor [--only ID…] [--skip ID…]` | Preflight checks | ephemeral key and test objects, removed afterwards | FR-017–020 |
| `sopctl plan` | Render the overrides and show the saved-plan summary without applying | none (bootstrap mutations listed, not run) | FR-021, SC-010 |
| `sopctl up [--yes] [--confirm-destroy NAME] [--skip-doctor]` | Doctor gate; bootstrap (preview the access key, state bucket and project claim, confirm before creating the bucket or claim); plan, confirm, apply; resumable. Stops on any doctor `fail` before creating anything; `--skip-doctor` bypasses that and is recorded in the saved log. Never creates the service account or its group membership (`auth` does) | yes | FR-008b, FR-017, FR-021–024, US4 AS2 |
| `sopctl down [--confirm-destroy NAME]` | Targeted destroy plan that excludes protected filesystems (listed as `kept`; they stay in state for a later `up`), confirm, destroy, delete expired keys, release the project claim only when state is left empty | yes | FR-008b, FR-025 |
| `sopctl state unlock LOCK_ID [--confirm-destroy NAME]` | Clear a stale state lock left by a killed process | lock object removed | R9 |
| `sopctl verify [--skip-quickcheck]` | Cluster readiness checks including multi-node NCCL | submits test jobs | FR-026–027 |
| `sopctl data stage JOB_FILE` | Stage the job's datasets into the shared cache | copies data onto the cluster | FR-033d |
| `sopctl run JOB_FILE [--detach] [--allow-dirty] [--dry-run]` | Validate in three layers, render, snapshot, stage, submit, follow. Ctrl-C while following detaches; the job keeps running | uploads code, submits job | FR-028–033c, US6 AS10 |
| `sopctl status [RUN_ID]` | Queue and run state; finalizes finished runs | removes secrets files of finished runs | FR-033 |
| `sopctl logs RUN_ID [-f]` | Print or follow the job output. Ctrl-C stops following only | none | FR-033, US6 AS10 |
| `sopctl runs [--remote] [--limit N]` | List run records | none | FR-033, US6 AS9 |
| `sopctl cancel RUN_ID [--yes]` | After confirmation, `scancel` the run's job, wait for `sacct` to confirm, finalize the record as `cancelled`, remove its secrets file. No-op on a finished run | cancels job | FR-033, US6 AS11 |
| `sopctl workspace reset [--yes]` | Delete only `.sopctl/` (generated local files) | none | FR-008a |
| `sopctl schema {project,job,run-record}` | Print a JSON Schema | none | contracts |

**Developer entry points** (not part of the user contract): `sopctl shell` opens bash in the
image, for the README hand run. `SOPCTL_FAKE_CLOUD=1` puts the fake `nebius`, `terraform`,
`ssh`, `kubectl` and `crane` scripts from `tests/fakes/` first on `PATH`; it is used by
offline tests and demos.

`sopctl run --dry-run` stops after the scheduler dry run and prints the rendered script. It
uploads and submits nothing.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Success (doctor/verify: no `fail`) |
| 1 | An operation or check failed |
| 2 | Usage error, or project/job file failed validation |
| 3 | Refused by a safety rule: identity, ownership or project-claim mismatch, lock held, confirmation missing, dirty tree, unresolved secret reference |
| 4 | Environment unreachable: Nebius API, storage or login node |
| 130 | Interrupted (stage record saved; re-run resumes), or `run` interrupted before submission (nothing submitted) |

## Output

**Human** (default): concise text and tables on stdout; progress and prompts on stderr.

**`--json`, one-shot commands**: exactly one object on stdout.

```json
{
  "schema": "sopctl.result/v1",
  "command": "doctor",
  "ok": false,
  "sopctl_version": "0.1.0",
  "project": {"name": "demo", "environment": "dev"},
  "result": { },
  "errors": [{"code": "check_failed", "message": "…", "field": null}]
}
```

**`--json`, streaming commands** (`up`, `down`, `verify`, `run` while following, `logs -f`):
NDJSON on stdout. Each line is an event:

```json
{"schema": "sopctl.event/v1", "ts": "2026-12-06T18:00:00Z", "type": "stage", "stage": "plan", "status": "running"}
{"schema": "sopctl.event/v1", "ts": "…", "type": "log", "source": "terraform", "line": "module.k8s…: Creating..."}
{"schema": "sopctl.event/v1", "ts": "…", "type": "confirm_required", "summary": { }}
{"schema": "sopctl.event/v1", "ts": "…", "type": "result", "ok": true, "result": { }, "errors": []}
```

The last line is always a `result` event shaped like the one-shot object. Every string in
every event has passed the redactor (FR-035).

### `result` shapes

- **doctor / verify**: a `CheckReport`, i.e. `{kind, ok, summary: {pass, warn, fail, skip}, results: [CheckResult]}`.
  A `CheckResult` is `{id, title, status: pass|warn|fail|skip, reason, fix, details, duration_ms}`
  (US3 AS8, US5 AS3).
- **plan / up / down (confirm step)**: `PlanSummary`. `kept` is filled only by `down`: the
  protected filesystems that the targeted destroy leaves in state (empty for `plan` and `up`):

  ```json
  {
    "plan_file": ".sopctl/plans/20261206-180000.tfplan",
    "changes": {"add": 41, "change": 0, "destroy": 0, "replace": 0},
    "no_changes": false,
    "gpu": {"platform": "gpu-h100-sxm", "preset": "8gpu-128vcpu-1600gb", "nodes": 2},
    "destructive": [{"address": "module.filestore…", "type": "nebius_compute_v1_filesystem", "action": "replace", "stateful": true}],
    "out_of_band": [{"action": "create access key", "via": "nebius CLI", "reason": "short-lived runtime credential"}],
    "kept": [{"address": "module.filestore…", "type": "nebius_compute_v1_filesystem", "reason": "forbid_deletion"}],
    "unlabelled": [{"address": "…", "type": "…", "reason": "recipe has no labels input"}]
  }
  ```
- **up** (doctor gate failed): `{stage: "doctor", doctor: CheckReport}` with `ok: false`, exit 1. With
  `--skip-doctor`, the stream carries a `{"type": "warning", "code": "doctor_skipped"}` event.
- **run** (submitted): `{run_id, slurm_job_id, start_estimate, record_path, record_url, following}`,
  where `following` is `completed` (the job ended while followed), `detached` (Ctrl-C) or
  `not_followed` (`--detach`).
- **cancel**: `{run_id, slurm_job_id, previous_state, state, secrets_cleanup}`; `state` is
  `cancelled`, or the unchanged state with a note when `sacct` has not yet confirmed.
- **status**: `{runs: [{run_id, slurm_job_id, state, reason, nodes, elapsed_s}]}`.
- **runs**: `{runs: [RunRecord summary]}`.

## Confirmation rules (Constitution III)

| Situation | Interactive | Non-interactive |
|---|---|---|
| `up` bootstrap creating the Nebius state bucket or the project claim | prompt `y/N` after the bootstrap summary (`create`/`reuse`/`rotate` for the access key, bucket and claim) | `--yes` |
| `up` bootstrap only rotating the access key | no prompt; shown in the summary | none needed |
| `up` with only create/update | prompt `y/N` | `--yes` |
| `up` destroying or replacing a stateful resource | type the project name | `--confirm-destroy NAME` (in addition to `--yes` for the rest) |
| `down` | type the project name | `--confirm-destroy NAME` |
| `state unlock` | type the project name | `--confirm-destroy NAME` |
| `auth` creating or reusing the SA, membership and a key | prompt `y/N` after the summary (tenant, project, region; `create`/`reuse`/`skip` per item; `editors` named as tenant-wide; existing key count) | `--yes` |
| `workspace reset` | prompt `y/N` | `--yes` |
| `cancel` | prompt `y/N`, showing the run, Slurm job ID and state | `--yes` |
| `up --skip-doctor` | no extra prompt; the bypass is printed as a warning and saved in the log | the flag itself |
