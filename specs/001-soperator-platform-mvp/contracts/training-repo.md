# Contract: training-code repo (FR-033e)

What a data scientist's repo needs for `sopctl run` to accept it. The reference
implementation is `examples/finetune-demo/`, which `docs/training-repo-contract.md` will
publish to users.

## The repo must

1. **Be a git work tree** with at least one commit. `code:` in the job file may point at the
   repo root or a subdirectory; only that subtree is snapshotted, at `HEAD`.
2. **Be clean**, or the user passes `--allow-dirty`. The run record then sets
   `code.dirty: true`, and uncommitted changes go into the snapshot.
3. **Contain the job file**, or have the job file's `code:` point at it.
4. **For `torchrun`**: contain the `entrypoint` script. It is started by `torchrun` on every
   node, with the working directory set to the unpacked snapshot.
5. **For `raw-sbatch`**: contain the `script`.
6. **Get its dependencies from the container image** named in `image`. sopctl installs
   nothing at run time. Packages are pinned in the image build (`examples/finetune-demo/Containerfile`).
7. **Keep secrets out of the repo**. Credentials arrive as environment variables named in
   `secrets:`.

The job runs as the cluster's shared user (`root` in this feature, FR-033f). Anyone with the
project's SSH key can read its run directory, staged data and secrets file; see
`docs/access-model.md`.

## The environment sopctl provides

| Variable | Meaning |
|---|---|
| `SOPCTL_RUN_ID` | Run ID, also the Slurm job name suffix |
| `SOPCTL_RUN_DIR` | `<shared_root>/runs/<run-id>/` on the shared filesystem |
| `SOPCTL_CODE_DIR` | Unpacked snapshot (the working directory) |
| `SOPCTL_DATA_DIR` | Directory with one entry per `data[].name`, pointing at the staged cache |
| `SOPCTL_CHECKPOINT_DIR` | Write checkpoints here; synced to `<artifacts>/<run-id>/ckpt/` in the background |
| `SOPCTL_OUTPUT_DIR` | Write final artifacts here; synced at the end of the run |
| `SOPCTL_SECRETS_FILE` | `raw-sbatch` only: the file to source for secrets |
| tracker variables | `MLFLOW_*` or `WANDB_*` when a tracker is configured (data-model § ExperimentTracker) |
| `env:` and `secrets:` entries | as named in the job file |

## The training code should

- **Report its tracker link** by writing `$SOPCTL_RUN_DIR/tracker.json` from rank 0:
  `{"kind": "mlflow", "link": "https://…/#/experiments/3/runs/abc"}`. sopctl copies it into
  the run record. If the file is missing, the record shows `tracker.link: null` with a note.
- **Keep training when the tracker is unreachable**: if tracker setup or logging fails, log a
  warning to stdout, continue with metrics in the logs only, and write no `tracker.json`.
- **Log loss to stdout** at a steady interval, so `sopctl logs` shows progress when no tracker
  is configured.
- **Write checkpoints atomically** (to a temporary name, then rename), so a background sync
  never uploads a half-written checkpoint.
- **Exit non-zero on failure**, so `sacct` reports `FAILED`.
- **Tolerate SIGTERM** from `sopctl cancel` or the time limit: the `EXIT`/`TERM` trap still
  runs the final checkpoint sync and removes the secrets file, so a checkpoint written
  atomically before the signal is kept.
