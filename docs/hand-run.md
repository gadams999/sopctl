# Hand run of the recipe README (T032, US1 AS4)

Manual run of the pinned recipe (`recipe/recipe.lock`: `nebius-solutions-library`
`02854da7`, soperator 5.1.0-1) inside the sopctl image, per quickstart scenario 2:

```sh
./build.sh image && ./launcher/install.sh
sopctl shell
cp -r /opt/sopctl/recipe /tmp/recipe && cd /tmp/recipe/soperator
# README steps 2-8, then the quickcheck tests, then a plain-sbatch fine-tune
```

**Status: NOT YET RUN.** This run provisions a real Nebius cluster and bills GPU time;
it must be done by the operator on a real tenant. Everything below marked
`pending live` is an open question this task exists to answer. The upstream
(evidence: pinned recipe, commit `02854da7`) is quoted where it informs the
question, but documentary evidence is not confirmation.

## Run steps and sign-off

| # | Step | Upstream reference | Done | Notes |
|---|---|---|---|---|
| 1 | Copy the recipe to a writable dir, `INSTALLATION_NAME` set, `source .envrc`, `nebius iam whoami` | README step 2–3 | pending live | |
| 2 | Storage: jail filesystem decision (`existing` vs Terraform `spec` with `forbid_deletion`) | README step 4 | pending live | feeds the `forbid_deletion` questions below |
| 3 | Configure `terraform.tfvars` (workers, SSH key, o11y profile) | README step 5 | pending live | |
| 4 | `terraform init`, optional workspace, `terraform apply` (~40 min) | README step 6 | pending live | |
| 5 | kubectl context `nebius-<company>-slurm`, no pods in error state | README step 7 | pending live | |
| 6 | Get login IP (`terraform state show module.login_script...`), SSH in | README step 8 | pending live | |
| 7 | `./deliver.sh -t quickcheck`; run `hello.sh`, `containers.sh`, `nccl_single_node.sh`, `sbatch --nodes=4 nccl_multi_node.sh` | test/quickcheck/README.md | pending live | multi-node NCCL required by T032 |
| 8 | Plain-sbatch fine-tune (see below); save the working script as `examples/finetune-demo/fallback/plain.sbatch` | this repo | pending live | draft committed in this file's sibling dir; must be finished and re-saved from the real run |

## Snag log (FR-020)

Every snag found during the run gets a row here, with the doctor check id that now
catches it and the seeded test (quickstart scenario 5 table) that proves it.

| Snag | Doctor check id | Seeded test | Status |
|---|---|---|---|
| *(none yet — run not performed)* | | | |

## Open questions

### 1. `iam.can_grant` heuristic (R5)

Question: is the caller-owns-`editors`-membership heuristic in `sopctl auth` / doctor
`iam.can_grant` correct against the real API (can the caller add the SA to `editors`
when not already a member; what error does a non-admin get)?

Answer: pending live.

### 2. Pyxis accepts `repo@sha256:` references (R15)

Question: does enroot/pyxis accept digest references (`repo@sha256:...`) for the
chosen registry (`cr.eu-north1.nebius.cloud`)? Test on the login node:

```sh
srun --nodes=2 --ntasks-per-node=1 enroot import -o /tmp/t.sqsh docker://<image>@sha256:<digest>
# or the pyxis mpirun path sopctl uses, with the image set to the digest reference
```

If it fails, sopctl submits the tag and records the digest (R15 fallback).

Answer: pending live.

### 3. Labels (R9)

Questions:

1. Do worker `extra_labels` become Nebius resource labels on the created instance
   groups, or only Kubernetes node labels? Check after apply:

   ```sh
   nebius compute instance-group list   # then inspect labels on the worker group
   kubectl get nodes -o json | jq '.items[0].metadata.labels'
   ```

2. Does the pinned `nebius/nebius` provider (see `recipe/terraform.lock.hcl`) support
   provider-wide default labels (like the AWS provider's `default_tags`)? Check the
   provider schema/docs for the pinned version; if yes, sopctl generates
   `sopctl_provider_override.tf` (R9) and most of the labels gap closes.

Answers: pending live.

### 4. `forbid_deletion` (R9)

Questions:

1. Is `forbid_deletion` a Nebius API attribute (delete of the filesystem fails) or a
   Terraform `prevent_destroy` lifecycle guard (full `terraform destroy` **plan** fails)?
   Documentary evidence from the pinned recipe README (step 9): "`forbid_deletion = true`
   prevents accidental provider-side deletion, but removing the retained filesystems from
   Terraform state is what allows `terraform destroy` to complete without trying to delete
   them" — i.e. the docs describe a provider-side guard requiring `state rm`, and the
   recipe itself never relies on a failed delete. Confirm live which layer actually
   rejects the delete.
2. Does a targeted destroy (`terraform plan -destroy` with one `-target` per non-protected
   address, the sopctl `down` design in R9) leave the protected filesystems in state?
3. Does a later `terraform apply`/`sopctl up` plan around them and reuse them (no
   replacement, no data loss)?
4. Does turning protection off need only an `apply` (set `forbid_deletion = false` via
   `cluster.recipe_overrides`, apply)? If anything else is needed, record it here and in
   the docs.

Answers: pending live.

## Plain-sbatch fine-tune (demo-day fallback)

The working script from step 8 is the demo-day fallback and lives at
[`examples/finetune-demo/fallback/plain.sbatch`](../examples/finetune-demo/fallback/plain.sbatch).
It must be run for real, snags fixed, and the exact working version re-saved before
T032 can be ticked. It mirrors the demo job in
[contracts/job-file.md](../specs/001-soperator-platform-mvp/contracts/job-file.md)
(Qwen2.5-7B-Instruct, 2 nodes × 8 GPUs, IB fabric, dataset on the jail's `/data`).