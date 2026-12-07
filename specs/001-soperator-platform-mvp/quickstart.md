# Quickstart and Validation Guide

**Feature**: [spec.md](./spec.md) | **Plan**: [plan.md](./plan.md)

These scenarios prove the feature works end to end. Scenarios 1–3 and 9 need no cloud
access. The others run against a real Nebius tenant and bill GPU time, so each one says what
it creates. Command details are in [contracts/cli.md](./contracts/cli.md). File formats are
in [contracts/project-file.md](./contracts/project-file.md) and
[contracts/job-file.md](./contracts/job-file.md).

## Prerequisites

- A Linux amd64 host and an Apple Silicon Mac, each with only `git` and either rootless
  Podman or Docker (SC-002 covers all four combinations).
- For live scenarios: a Nebius tenant with GPU quota for 2 × 8 GPUs; a user who may add a
  service account to the tenant's `editors` group; an SSH key pair.
- Optional: an MLflow or W&B endpoint and its token.

## 0. Build and offline tests (developer)

```sh
git clone <repo> sopctl && cd sopctl
./build.sh image     # amd64 + arm64
./build.sh test      # unit, contract and offline integration tests
```

**Expect**: both arches build. All tests pass with no network access beyond pulling base
images (FR-002, Constitution V).

## 1. Install and version (US1, SC-001)

```sh
./launcher/install.sh          # or the curl one-liner
sopctl version
```

**Expect**: `sopctl` is on `PATH`. `version` lists the image version, every pinned tool and
`recipe 5.1.0-1 (02854da7)`. `which terraform nebius kubectl` on the host finds nothing new.
Start a timer here for SC-001.

## 2. Hand run of the recipe README inside the container (US1 AS4) — first development task

```sh
sopctl shell        # dev-only entry point: a bash shell in the image (not a user command)
cp -r /opt/sopctl/recipe /tmp/recipe && cd /tmp/recipe/soperator   # writable copy of the pinned recipe
# follow README steps 2–8 and the quickcheck tests exactly as written
```

**Expect**: no tool is missing. Record every snag in `docs/hand-run.md` with the check id that
will catch it. The plain-sbatch fine-tune run here is the demo-day fallback. *Creates*: a full
cluster; destroy it at the end unless it becomes the demo cluster.

## 3. Project file and workspace identity, offline (US2 AS2, AS5; SC-008)

```sh
mkdir demo && cd demo && cp <repo>/examples/sopctl.yaml.example sopctl.yaml   # edit IDs
sopctl plan --json | jq '.result.no_changes'   # with fakes: SOPCTL_FAKE_CLOUD=1
```

**Expect**: `.sopctl/tf/soperator/installations/sopctl/sopctl.auto.tfvars.json` holds the
demo-safe values listed in research R6, and the copied recipe files match the pinned
manifest. Then:

- Copy the directory, change only `environment` and keep `.sopctl/`: every command exits 3
  and names `sopctl workspace reset`.
- Run the reset and keep the old `storage.state.url`: commands that touch state exit 3 and
  name the recorded owner (needs the marker from scenario 6, or the fake cloud).

## 4. Authenticate (US2 AS1)

```sh
sopctl auth            # open the printed link on the host and approve
sopctl auth --status
```

**Expect**: the profile `sopctl-demo` uses service account `sopctl-demo-sa`, which is a member
of `editors`. Later commands do not ask for a browser. Not approving within 10 minutes ends
with a timeout message and exit 4. *Creates*: a service account, a group membership and an
auth key.

## 5. Doctor (US3, SC-003)

```sh
sopctl doctor
sopctl doctor --json | jq '.result.summary'
```

**Expect**: every check passes and the exit code is 0. Stop the SC-001 timer: under 15
minutes, not counting sign-in approval. Then seed each case one at a time and expect the
named check to `fail` with a reason and a fix, and no billable resources created:

| Seed in `sopctl.yaml` or tenant | Expected failing check |
|---|---|
| `production: true` without `iam_merge_request_url` | `input.production` |
| `awake_nodes: 1`, `nodes: 2`, `auto_resume: false` | `input.awake_nodes` |
| `o11y: true`, no `soperator-telemetry` profile | `input.o11y` |
| `recipe_overrides.filesystem_jail.existing.id: <id>` | `input.jail_existing` |
| SA removed from `editors`, caller not admin | `iam.can_grant` |
| platform not offered in region | `input.platform_preset` |
| state bucket versioning suspended | `storage.versioning` |
| each snag in `docs/hand-run.md` | its listed check |

The `storage.roundtrip` check leaves no access key and no test object (verify with
`nebius iam v2 access-key list-by-account`).

## 6. Up, resume, no-change (US4, SC-004)

```sh
sopctl up                   # review the summary; confirm
# interrupt with Ctrl-C during apply, then:
sopctl up                   # resumes; re-plans; confirm
sopctl up                   # "no changes"; nothing applied; exit 0
```

**Expect**: the summary shows add/change/destroy counts, `2 × gpu-<platform>`, out-of-band
mutations (key, bucket) and unlabelled resources. Output is streamed and saved under
`.sopctl/logs/`. The ownership marker exists at `<state url>/sopctl-owner.json`. Running a
second `up` from another checkout during an apply stops with the lock named (US4 AS6).
*Creates*: the cluster (~40 min).

## 7. Verify (US5, SC-005)

```sh
sopctl verify
```

**Expect**: all checks pass in under 15 minutes, and the multi-node NCCL bus bandwidth is
shown. Then drain one worker (`scontrol update nodename=<n> state=drain reason=test` over
SSH) and re-run: `slurm.nodes` and `quickcheck` fail and name the node and its state. Resume
the node afterwards.

## 8. Demo job (US6, SC-006, SC-007)

```sh
cd <repo>/examples/finetune-demo      # or a copy committed as its own repo
sopctl data stage job.yaml            # first time: copies; second time: cache hit
sopctl run job.yaml                   # shows estimate + rendered script, submits, follows
sopctl status && sopctl runs
sopctl runs --remote --json | jq '.result.runs[0]'
```

**Expect**: the job starts on both nodes, and `NCCL_DEBUG` output shows the IB transport.
Loss lines appear in the logs. At least one checkpoint lands under
`<artifacts>/<run-id>/ckpt/` while the job is still running. The run finishes in 15–20
minutes. The record validates against
[contracts/run-record.schema.json](./contracts/run-record.schema.json), locally and from the
bucket. The cluster's `runs/<run-id>/.secrets.env` is gone. Negative checks:

- An uncommitted change in the repo makes `run` exit 3. With `--allow-dirty` it runs and the
  record has `code.dirty: true`.
- `nodes: 4` makes `run` exit 1 and suggests `cluster.nodes: 4` plus `sopctl up`.
- `secrets.HF_TOKEN: env:NOPE` makes `run` exit 3 before any upload. The output names
  `env:NOPE` and no value.
- A `raw-sbatch` job file submits the script unchanged and still writes a record.

## 9. Secret scan (SC-009)

```sh
./build.sh test -k secret_canary      # offline: full flow with canary secrets via fakes
```

After the live run, also scan the real outputs:

```sh
grep -rEf <canary-or-real-secret-patterns> .sopctl/ && echo LEAK || echo clean
```

**Expect**: `clean`.

## 10. Down (US4 AS5)

```sh
sopctl down                 # type "demo" to confirm
```

**Expect**: the cluster is destroyed. The jail and `/data` filesystems (`forbid_deletion`)
remain. Expired access keys of `sopctl-demo-sa` are deleted. Without the typed name or
`--confirm-destroy demo`, it exits 3.

## Demo-day run order (SC-010)

`sopctl doctor` → `sopctl plan` (no changes) → `sopctl verify` → `sopctl run job.yaml`,
plus the recording of scenario 6. No commands outside sopctl.
