---
description: Implement unchecked Spec Kit tasks sequentially up to the next checkpoint, one subagent per task
argument-hint: "[test command override] [max N] [until T-id] [everything] [resume] [allow T-id] — omit all to run to the next checkpoint with the repo suite"
---
Call the SubagentWorkflow tool with name "speckit-seq", with args set as follows:

- **No argument given:** `args` is `{}`. The script owns the default, and the default is this
  repo's suite run locally (ruff check + ruff format --check + `pytest -m "not live"` via uv).
- **The user supplied a command:** `args` is `{"gate": "<that exact command>"}`.
- **The user asks for a limit:** add `"max": <N>` for "at most N tasks", and/or
  `"until": "<T-id>"` for "up to and including that task".
- **The user asks for everything / all remaining tasks / to run past the checkpoint:** add
  `"until": "end"`. Never add it on your own: with no `until` the run stops at the next
  `**Checkpoint**` or phase heading in tasks.md, which is where a person is meant to look.
- **The user says to resume or finish a half-written task:** add `"allow_dirty": true`. Never
  add it on your own: without it a tree with uncommitted changes stops the run before any task.
- **The user names a task that needs them or the live cluster:** add `"allow": ["<T-id>", ...]`.
  Tasks whose tasks.md line carries `[HIL]` (ends in an operator judgement) or `[BOX]` (needs a
  real cluster, `SOPCTL_LIVE=1`) are never dispatched without this. Never add it on your own, and
  never add it because the run stopped: the stop *is* the question. Ask the user, quote the
  `needs_human[].why` line, and put the id in `allow` only once they have said so — a `[HIL]`
  task released without their verdict just produces the `[X]` with nothing behind it that these
  markers exist to prevent.

Never write a test command from memory — the script probes the gate before it dispatches
anything; if the result carries `error` with `task_agents: 0`, the run was refused before any
task (gate cannot run, an agent file is missing, or the tree has uncommitted changes): report its
`error` and `hint`, do not retry with a guessed command or with `allow_dirty`.

Do not read tasks.md, call the Agent tool, or implement anything yourself. When the
workflow finishes, show its result as a table: task, status, attempts, and the NOTES line, then
list any task that failed with its report. If `stopped_at` is set, say how many tasks in
`unattempted` were never attempted — `done: 0` on its own does not distinguish "the task
failed" from "the run stopped before it got there".
If `needs_human` is non-empty, that task was not a failure and not an omission: the run declined to
start it. Quote `why`, say what it needs from the user (their verdict, or the cluster), and stop —
`resume_hint` names the `allow` call that would release it. If `evidence` is present, put the class
per task in the table: `offline` means fakes and mocks only — it is not a live-cloud result.
If a row carries `gates`, all four gate verdicts are in it — quote them rather than paraphrasing
"failed", because the first failure hides the rest.
If `bound` is set, the run ended where `max`/`until` (by default the next checkpoint) told it
to: say so, and that `bound.beyond` tasks are still unchecked — that is a finished run, not a
failure.

Arguments supplied with this command: ${@:-(none given)}

They are free text, and the only five things the script reads are `gate`, `max`, `until`,
`allow_dirty` and `allow`. Read the line above before choosing `args`: if it is anything other than
`(none given)`, an argument *was* supplied and an empty `args` object is wrong. A quoted run of
words is the gate command; `max N`, `until T-nnn`, `everything`/`all`/`past the checkpoint`,
`resume`/`finish`/`half-written`, and `allow T-nnn` / "run T032 anyway" map to the rules above. If the
line names something the script cannot read, ask instead of guessing.
