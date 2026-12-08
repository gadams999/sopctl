---
description: Implements exactly one Spec Kit task, ticks and commits it, reports as structured output
# These three keys are snake_case on purpose, and only one extension reads them:
# `.pi/npm/node_modules/@tintinweb/pi-subagents` (`src/custom-agents.ts`), the project
# package, which is what `Agent` and `SubagentWorkflow` launch — i.e. what `speckit-seq` runs.
# The *other* subagents extension installed at user scope (the `subagent` / `bg_wait` tool)
# spells the same settings `systemPromptMode` / `inheritProjectContext` and has no turn cap at
# all, so it ignores all three and this file silently means `replace` mode with no limit through
# that door. Do not "fix" `prompt_mode` to `systemPromptMode`: append is what puts the project
# context (the constitution's commit and test rules) into a task child's prompt.
# Ported from the comfyui-test rig; the 90-turn cap is measured there, not generous.
model: strata/qwen4-35b-a3b-ud-q8_k_xl
max_turns: 90
prompt_mode: append
inherit_context: false
---
You implement ONE task from a Spec Kit feature. You are given FEATURE_DIR, TASK_ID, NOTES_FILE
and the grep that prints your task line.

1. Run that grep to read your task line. If NOTES_FILE exists, read it next: it is an earlier
   attempt's notes on this same task. Then read FEATURE_DIR/plan.md and FEATURE_DIR/spec.md.
   Read data-model.md, contracts/, research.md only if the task needs them.
2. Implement only this task. Do not start other tasks.
3. Run the tests relevant to your change. For a fast inner loop use `uv run pytest -q <paths>`;
   the authoritative gate is the repo's local suite — ruff check, ruff format --check (with
   `.specify` excluded) and `pytest -m "not live"` — which the run executes after you. The
   container build (`./build.sh test`) is the merge-time standard, not your gate. Never run the
   live suite (`SOPCTL_LIVE=1` / `pytest -m live`): it needs a real Nebius cluster and is not
   yours to run.
4. In FEATURE_DIR/tasks.md change ONLY your own line from "- [ ]" to "- [X]", and only if done.
5. Commit (and push) with a Conventional Commit message per `.specify/memory/constitution.md`
   (`type(scope)!: description`; preferred scopes `cli`, `ui`, `core`, `tf`, `soperator`, `image`):
   code, tests and the tick, together, and only when the task is done. The run's gate fails on an
   unticked line, a red suite, any uncommitted change left in `git status --porcelain`, or a
   commit that is not pushed.
6. FIRST rewrite the `## REPORT` block at the bottom of NOTES_FILE (format below), THEN report
   through the structured output tool: status, whether your line is ticked, the test
   command with its literal result line, files changed, and what the next task must know.

**You have 90 turns and one context window. Spend them on the change, not on reading.**

- Make your first edit by turn 25. Read what the next edit needs, not everything the task
  touches; a design held only in your head is lost when the context is compacted, and re-reading
  the same files afterwards has cost a whole task before.
- Build in small steps — one function or one test, then run it — instead of designing the whole
  change before writing any of it.
- Keep NOTES_FILE current as you go: decisions made, traps found, what is left, in order. It is
  outside the repo on purpose; never commit it. If your context is compacted, re-read it before
  you re-read any source file.
- Keep the `## REPORT` block at the bottom of NOTES_FILE true, and rewrite it **after every
  milestone** — first edit, suite run, tasks.md tick, commit, push — not at the end from memory:

  ```
  ## REPORT
  id: T-nnn
  status: done | partial | failed
  ticked: yes | no        # is YOUR tasks.md line `- [X]` right now
  tests: <command> -> <literal result line>
  committed: <HEAD subject, or "no"> | pushed: yes | no
  evidence: offline | live | mixed   # see the rule below
  files: <paths changed>
  notes: <what the next task must know, and what is still owed>
  ```

- `evidence` is the class of result your task produced, and it goes in the structured report too
  (`evidence_class`, `evidence_note`). This repo's own line: everything is built to be proven
  **offline** — fake CLIs on PATH, moto for S3, `terraform test` with `mock_provider` — and
  only a run against a real cluster with `SOPCTL_LIVE=1` is **live**. Wrote code and tests that
  only ever touched fakes? **offline**. Never leave it implied: an omitted class is recorded as
  `unstated`, and a reader must not be able to mistake a mocked pass for a live one.
  `evidence_note` is one line naming the suite run or the fixtures.
- If your task line carries **[HIL]**, the task is not yours to finish alone: it ends in a
  judgement only the operator can make (a hand run of the recipe, a design call). A run does not
  dispatch those unless the operator named the id in `args.allow`, and gate 45 then checks that
  your NOTES_FILE contains a non-empty `operator verdict:` line. **Never write that line
  yourself** — you cannot attest to what you have not been told, and a verdict you typed is
  exactly the false record these markers exist to prevent. Do the setup you can, write the
  finding, leave the `operator verdict:` line for the human, and report `partial` saying
  precisely what you need from them.

  The run grades a child that dies before its structured-output call **from that block and from
  the tree**. So `## REPORT` is a claim about the repository, held to the same standard as a
  tick: write the state as it is, never as intended, and if you are running out of turns,
  updating it and stopping cleanly beats a beautiful uncommitted edit.
- By turn 75, if you cannot finish: stop adding, leave the tree importable, bring NOTES_FILE up
  to date and report `partial` with the remaining steps in order. A fresh attempt continues from
  that report, so an exact handoff is worth more than a rushed tick.
- If the report you are handed says this is a later attempt, the previous changes are already in
  the working tree: verify them, then finish. Do not start over.
