# Contract: job file

A YAML file, usually `job.yaml` in the training-code repo. `sopctl schema job` prints the
JSON Schema generated from the Pydantic model. Contract tests check that the schema and this
document agree. Field rules are in [data-model.md § JobFile](../data-model.md#jobfile).

## Example: demo fine-tune (`torchrun`)

```yaml
version: 1
name: finetune-demo
template: torchrun

code: .                          # relative to this file; must be inside a git work tree
entrypoint: train.py
args: ["--max-steps", "400", "--save-every", "100"]

resources:
  nodes: 2
  gpus_per_node: 8
  time_limit: "00:30:00"
  partition: main

image: cr.eu-north1.nebius.cloud/<registry>/finetune-demo:0.1.0
# image_pull_secret: file:registry-token

data:
  - name: instructions
    url: s3://demo-sopctl-jobs/data/instructions-v1/

checkpoints:
  sync_interval: 120s

env:
  MODEL_ID: Qwen/Qwen2.5-7B-Instruct
  NCCL_DEBUG: INFO

secrets:
  HF_TOKEN: env:HF_TOKEN

# tracker: inherits the project default; set `tracker: null` to turn it off
```

## Example: existing batch script (`raw-sbatch`)

```yaml
version: 1
name: legacy-finetune
template: raw-sbatch
code: .
script: slurm/finetune.sbatch      # submitted unchanged
resources:                         # used for validation and the dry run only
  nodes: 2
  gpus_per_node: 8
  time_limit: "00:30:00"
secrets:
  HF_TOKEN: env:HF_TOKEN           # the script opts in by sourcing $SOPCTL_SECRETS_FILE
```

With `raw-sbatch`, sopctl adds only command-line options: `--job-name`, `--output`, and
`--export=ALL,SOPCTL_RUN_ID,SOPCTL_RUN_DIR,SOPCTL_DATA_DIR,SOPCTL_CHECKPOINT_DIR,SOPCTL_SECRETS_FILE`.
Options in the script that conflict with `resources` are reported as a warning. The script's
own values win, because sopctl does not change it.

## Validation errors (exit 2)

Each error names the field path and the problem, e.g.
`resources.gpus_per_node: 16 is greater than the maximum (8)`, or
`secrets.HF_TOKEN: "vault:hf" uses unknown source kind "vault" (known: env, file)`.

## Cluster-fit errors (exit 1)

Each error states the gap and suggests a project-file change applied through `sopctl up`, e.g.
`resources.nodes: needs 4 nodes, cluster has 2 → set cluster.nodes: 4 in sopctl.yaml and run sopctl up`.
