# Contract: project file `sopctl.yaml`

One file per workspace, at the workspace root (FR-006). `sopctl schema project` prints the
JSON Schema generated from the model. Contract tests check that it matches this document.
Field rules are in [data-model.md § Project](../data-model.md#project).

## Example (demo environment)

```yaml
# sopctl.yaml
version: 1
name: demo
environment: dev

nebius:
  tenant_id: tenant-e00xxxxxxxxxxxxxxx
  project_id: project-e00xxxxxxxxxxxxxxx
  region: eu-north1
  # subnet_id: vpcsubnet-...        # optional; default is the project's first subnet

cluster:
  platform: gpu-h100-sxm
  preset: 8gpu-128vcpu-1600gb
  nodes: 2
  infiniband_fabric: fabric-3
  # awake_nodes: 2                  # default: nodes
  # auto_resume: false
  jail_size_gib: 2048               # created with forbid_deletion = true
  data_submount:
    size_gib: 4096                  # or: existing_id: computefilesystem-...
  shared_root: /data/sopctl
  ssh_public_key: file:~/.ssh/id_ed25519.pub
  o11y: false
  production: false
  # recipe_overrides:               # extra recipe variables, deep-merged last; shown by doctor
  #   active_checks_scope: essential

storage:
  state:                            # optional; default shown
    url: s3://tfstate-slurm-k8s-<md5(tenant-project)>/sopctl/demo/dev
    provider: nebius
  jobs:
    provider: nebius                # or aws
    bucket: demo-sopctl-jobs
    data: data/
    code: code/
    artifacts: artifacts/
    runs: runs/

tracker:                            # optional project default
  kind: mlflow
  address: https://mlflow.example.internal
  project: sopctl-demo
  credential: env:MLFLOW_TRACKING_TOKEN

labels:
  team: ml-platform
  cost-center: demo
```

## Rules

- `version` is required and is `1` for this feature.
- Unknown keys are an error (exit 2), and the error names the key and its line.
- `ssh_public_key` accepts a literal key or `file:<path>`. The path must be readable inside
  the container (the home directory is not mounted; the launcher mounts the key's directory
  read-only when it is a `file:` path under `~/.ssh`).
- Reserved label keys (`environment`, `sopctl-project`, `managed-by`) cannot be set in
  `labels`.
- Secret values are never accepted here. Any credential field takes a `SecretRef`
  (`env:NAME` or `file:path`).

## Copying a workspace (FR-009, US2)

To make a new environment, copy the workspace directory, then:

1. Change `name` and/or `environment`, and `nebius.*` if the target differs.
2. Change `storage.state.url` (or delete it to take the default for the new name and
   environment).
3. Run `sopctl workspace reset` (or don't copy `.sopctl/`, which is git-ignored).

A copy that changes `name`/`environment` but keeps a state URL owned by another identity is
refused by `state.owner` (exit 3). A copy that keeps `.sopctl/` is refused by
`workspace.identity` (exit 3). An unchanged copy is the same environment.
