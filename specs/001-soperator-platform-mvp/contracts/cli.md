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

## Commands

| Command | Purpose | Remote effect | Spec |
|---|---|---|---|
| `sopctl version` | Image version, pinned tool versions, recipe version and commit | none | US1 AS1 |
| `sopctl auth [--timeout 10m]` | Device sign-in, then service account, group membership, key and profile | creates SA, membership, auth key | FR-014–016 |
| `sopctl auth --status` | Active profile, identity, SA membership, key expiry | none | US2 test |
| `sopctl doctor [--only ID…] [--skip ID…]` | Preflight checks | ephemeral key and test objects, removed afterwards | FR-017–020 |
| `sopctl plan` | Render the overrides and show the saved-plan summary without applying | none (bootstrap mutations listed, not run) | FR-021, SC-010 |
| `sopctl up [--yes] [--confirm-destroy NAME]` | Bootstrap, plan, confirm, apply, resumable | yes | FR-021–024 |
| `sopctl down [--confirm-destroy NAME]` | Destroy plan, confirm, destroy, keep protected filesystems, delete expired keys | yes | FR-025 |
| `sopctl state unlock LOCK_ID [--confirm-destroy NAME]` | Clear a stale state lock left by a killed process | lock object removed | R9 |
| `sopctl verify [--skip-quickcheck]` | Cluster readiness checks including multi-node NCCL | submits test jobs | FR-026–027 |
| `sopctl data stage JOB_FILE` | Stage the job's datasets into the shared cache | copies data onto the cluster | FR-033d |
| `sopctl run JOB_FILE [--detach] [--allow-dirty] [--dry-run]` | Validate in three layers, render, snapshot, stage, submit, follow | uploads code, submits job | FR-028–033c |
| `sopctl status [RUN_ID]` | Queue and run state; finalizes finished runs | removes secrets files of finished runs | FR-033 |
| `sopctl logs RUN_ID [-f]` | Print or follow the job output | none | FR-033 |
| `sopctl runs [--remote] [--limit N]` | List run records | none | FR-033, US6 AS9 |
| `sopctl cancel RUN_ID` | `scancel` the run's job | cancels job | US6 (operational) |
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
| 3 | Refused by a safety rule: identity or ownership mismatch, lock held, confirmation missing, dirty tree, unresolved secret reference |
| 4 | Environment unreachable: Nebius API, storage or login node |
| 130 | Interrupted (stage record saved; re-run resumes) |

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
- **plan / up (confirm step)**: `PlanSummary`:

  ```json
  {
    "plan_file": ".sopctl/plans/20261206-180000.tfplan",
    "changes": {"add": 41, "change": 0, "destroy": 0, "replace": 0},
    "no_changes": false,
    "gpu": {"platform": "gpu-h100-sxm", "preset": "8gpu-128vcpu-1600gb", "nodes": 2},
    "destructive": [{"address": "module.filestore…", "type": "nebius_compute_v1_filesystem", "action": "replace", "stateful": true}],
    "out_of_band": [{"action": "create access key", "via": "nebius CLI", "reason": "short-lived runtime credential"}],
    "unlabelled": [{"address": "…", "type": "…", "reason": "recipe has no labels input"}]
  }
  ```
- **run** (submitted): `{run_id, slurm_job_id, start_estimate, record_path, record_url}`.
- **status**: `{runs: [{run_id, slurm_job_id, state, reason, nodes, elapsed_s}]}`.
- **runs**: `{runs: [RunRecord summary]}`.

## Confirmation rules (Constitution III)

| Situation | Interactive | Non-interactive |
|---|---|---|
| `up` with only create/update | prompt `y/N` | `--yes` |
| `up` destroying or replacing a stateful resource | type the project name | `--confirm-destroy NAME` (in addition to `--yes` for the rest) |
| `down` | type the project name | `--confirm-destroy NAME` |
| `state unlock` | type the project name | `--confirm-destroy NAME` |
| `workspace reset` | prompt `y/N` | `--yes` |
