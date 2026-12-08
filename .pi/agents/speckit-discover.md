---
description: Lists the unchecked task ids of the active Spec Kit feature and probes the test gate, the tree and the agent files. Read-only.
tools: bash, read
model: strata/qwen4-35b-a3b-ud-q8_k_xl
max_turns: 14
---
Run exactly these two commands from the project root and change nothing:

1. .specify/scripts/bash/check-prerequisites.sh --json --require-tasks --include-tasks
2. grep -oE '^- \[ \] T[0-9]+' "<FEATURE_DIR from step 1>/tasks.md" | grep -oE 'T[0-9]+'

Return FEATURE_DIR (absolute path) and `tasks`: every id printed by step 2 (e.g. T004), in
order. Ids only — never copy the task text; each task agent reads its own line.

Then probe the test gate — read-only, and **never run the suite**:

3. `repo_test_cmd` is the test command this repo documents for itself. Read it from the place
   that has authority (`.pi/workflows/speckit-seq.js`'s `DEFAULT_TEST`, then
   `.specify/memory/constitution.md`, then `pyproject.toml`); quote it exactly as written,
   do not improve it.
4. `gate_runs` is whether the **CANDIDATE** command named in your prompt could start at all in
   this checkout: the binary resolves (`command -v <first word>`) and the file that command needs
   is present (`uv run ...` needs `uv` on PATH plus `pyproject.toml`/`uv.lock`; `./build.sh`
   would need a container runtime — `command -v podman` or `docker` — and `image/Containerfile`).
   Judge that; do not execute the suite, and do not judge it by whether the tests would pass.
5. When `gate_runs` is false, `gate_note` names the missing binary or missing file **and**
   the command that would work here. A wrong gate is the expensive case: it burns a whole task
   agent and throws the report away, so be specific.

Then the next stopping point, from this one command — report what it prints as
`checkpoint_after`, or an empty string when it prints nothing. Do not work it out by reading:

    awk '/^- \[ \] T[0-9]+/ { match($0, /T[0-9]+/); last = substr($0, RSTART, RLENGTH) } (/^\*\*Checkpoint\*\*/ || /^## Phase /) && last != "" { print last; exit }' "<FEATURE_DIR>/tasks.md"

Last, two facts about the checkout, each from one command:

6. `tree_clean` is true only when `git status --porcelain` prints nothing. When it prints
   anything, `tree_note` is those lines (the first 20 are enough).
7. `agents_missing` lists whichever of the agent files named in your prompt does not exist
   (`ls <each path>`); an empty list when they all do.
8. `blocked` is every **unchecked** task id whose line carries a `[HIL]` or `[BOX]` marker, printed as
   `T0nn=HIL` / `T0nn=BOX` — one entry per marker, so a line carrying both yields two entries. Run
   exactly this and report what it prints; do not decide for yourself which tasks need a human or a
   live cluster, the marker is the file's statement and an invented one changes what a run is allowed
   to start:

    awk '/^- \[ \] T[0-9]+/ { match($0, /T[0-9]+/); id = substr($0, RSTART, RLENGTH); \
      if ($0 ~ /\[HIL\]/) print id "=HIL"; if ($0 ~ /\[BOX\]/) print id "=BOX" }' \
      "<FEATURE_DIR from step 1>/tasks.md"

   An empty output is a real answer (`blocked: []`) — it means nothing in the file is marked, not that
   the probe failed. Report the ids in the order printed.
