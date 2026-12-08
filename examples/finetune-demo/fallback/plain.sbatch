#!/usr/bin/env bash
# Draft fallback for the demo day (T032, US1 AS4 / FR-020).
#
# PLAIN SBATCH fine-tune: the demo-day fallback that does not need sopctl's
# run pipeline. Run it from an SSH session on the Slurm login node of the
# hand-run cluster (quickstart scenario 2), or submit it with:
#
#   sbatch plain.sbatch && tail -f slurm-<jobid>.out
#
# It mirrors the demo job in specs/001-soperator-platform-mvp/contracts/job-file.md:
#   model    Qwen/Qwen2.5-7B-Instruct (MODEL_ID below)
#   cluster  2 nodes x 8 GPUs, InfiniBand fabric
#   data     instructions dataset staged under the jail's /data
#
# STATUS: DRAFT — must be validated on the real cluster during the T032 hand run
# and re-saved exactly as it worked (see docs/hand-run.md, run step 8). The
# placeholders marked FIX are to be confirmed there.

#SBATCH --job-name=finetune-fallback
#SBATCH --nodes=2
#SBATCH --ntasks-per-node=1        # one srun task per node; torchrun spawns the GPUs
#SBATCH --gpus-per-node=8
#SBATCH --time=00:30:00
#SBATCH --output=slurm-%x-%j.out

set -euo pipefail

# --- configuration (FIX during the hand run) -------------------------------
MODEL_ID="${MODEL_ID:-Qwen/Qwen2.5-7B-Instruct}"
# Training code: the demo training repo copied into the jail, or baked into the
# image. FIX: use whichever the hand run ended up with.
TRAIN_DIR="${TRAIN_DIR:-/data/finetune-demo}"
ENTRYPOINT="${ENTRYPOINT:-train.py}"
MAX_STEPS="${MAX_STEPS:-400}"
SAVE_EVERY="${SAVE_EVERY:-100}"
# Dataset staged from s3://demo-sopctl-jobs/data/instructions-v1/ onto the jail.
DATA_DIR="${DATA_DIR:-/data/instructions-v1}"
CKPT_DIR="${CKPT_DIR:-/data/ckpt/finetune-fallback}"

# NCCL over InfiniBand (the same variables the demo job file sets).
export NCCL_DEBUG="${NCCL_DEBUG:-INFO}"
export HF_TOKEN="${HF_TOKEN:?HF_TOKEN must be set (secret for the demo run)}"

# --- launch -----------------------------------------------------------------
# torchrun across the SLURM allocation; on a single node set --nnodes=1 and
# drop the master address.
srun \
    --ntasks=1 \
    --ntasks-per-node=1 \
    --gpus-per-task=8 \
    --set-ctx=false \
    --container-image="${IMAGE:-docker://nvcr.io/nvidia/pytorch:24.12-py3}" \
    --container-mounts="${DATA_DIR},${DATA_DIR},${CKPT_DIR},${CKPT_DIR},${TRAIN_DIR},${TRAIN_DIR}" \
    torchrun \
        --nnodes="$SLURM_NNODES" \
        --nproc-per-node=8 \
        --rdzv_backend=c10d \
        --rdzv_endpoint="$SLURM_JOB_NODELIST":29500 \
        "${ENTRYPOINT}" \
        --model "${MODEL_ID}" \
        --data "${DATA_DIR}" \
        --max-steps "${MAX_STEPS}" \
        --save-every "${SAVE_EVERY}" \
        --output-dir "${CKPT_DIR}"