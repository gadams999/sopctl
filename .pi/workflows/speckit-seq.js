export const meta = {
  name: 'speckit-seq',
  description: 'Implement Spec Kit tasks in order up to the next checkpoint, one fresh subagent per task',
  phases: [{ title: 'Discover' }, { title: 'Implement' }],
}

// Ported from the comfyui-test rig. Every defensive rule below was paid for by a real failed run
// there; the sopctl-specific parts are the gate (this repo's documented suite), the [BOX] marker
// (a live Nebius cluster, not a render box), the [HIL] verdict location (NOTES_FILE — this repo
// has no STATUS.md), and the evidence classes (offline fakes vs SOPCTL_LIVE=1).

// The gate is this repo's suite, run locally: the same three checks `./build.sh test` runs in
// the dev image (ruff check, ruff format --check, pytest -m "not live"), minus the container.
// The container build stays the merge-time standard (constitution) and a checkpoint concern, not
// a per-task gate — this feature is built per speckit, not migrated step by step. `.specify`
// holds vendored spec-kit scripts that are not this repo's code to format, so they are excluded
// here rather than via pyproject (a repo change of its own). A gate that cannot run has to stop
// the run *before* the first task agent, which is what the `gate_runs` probe in Discover is for.
const DEFAULT_TEST = 'uv run ruff check . && uv run ruff format --check --exclude .specify . && uv run pytest -q -m "not live"'

// Model for every child, including the built-in readers the script spawns inline: the rig was
// commissioned to run on this repo's current model. Agent files (.pi/agents/*.md) pin the same
// model; this covers the agentType-less calls.
const MODEL = 'strata/qwen4-35b-a3b-ud-q8_k_xl'

// `args.gate` overrides the suite (e.g. a scoped `uv run pytest -q <path>` for a fast inner
// check). Precedence: explicit arg > what the repo's docs name > the default above.
const argGate = [args?.gate, args?.test]
  .map(v => (typeof v === 'string' ? v.trim() : ''))
  .find(v => v.length > 0) ?? null

// T-ids only, never verbatim task text: each task agent greps its own line. An id is also all
// the gate ever used.
const PLAN_SCHEMA = {
  type: 'object',
  properties: {
    feature_dir: { type: 'string' },
    tasks: { type: 'array', items: { type: 'string' }, description: 'Unchecked T-ids, in file order' },
    // The gate probe. `gate_runs` is required so a run can never proceed on an unchecked command.
    repo_test_cmd: { type: 'string', description: 'The test command this repo documents' },
    gate_runs: { type: 'boolean', description: 'Can the candidate gate command start here at all?' },
    gate_note: { type: 'string', description: 'Why it cannot, and what would work instead' },
    // The other two things that are cheaper to learn before the first task than after it.
    tree_clean: { type: 'boolean', description: 'Did `git status --porcelain` print nothing?' },
    tree_note: { type: 'string', description: 'The porcelain lines, when it printed any' },
    checkpoint_after: {
      type: 'string',
      description: 'The id the checkpoint command printed; an empty string when it printed nothing',
    },
    agents_missing: {
      type: 'array', items: { type: 'string' },
      description: 'Which of the agent files named in the prompt do not exist (empty when all do)',
    },
    // Which unchecked task lines carry a `[HIL]` or `[BOX]` marker, as `T039=HIL` strings. The file
    // says in prose which tasks end in a human verdict and which need the real cluster; this makes
    // that statement machine-readable, because neither is a task a child can finish alone and the
    // run cannot ask a question mid-flight.
    blocked: {
      type: 'array', items: { type: 'string' },
      description: 'Unchecked ids whose line carries [HIL] or [BOX], as "T039=HIL" (one per entry)',
    },
  },
  required: ['feature_dir', 'tasks', 'gate_runs', 'tree_clean', 'agents_missing', 'checkpoint_after'],
}

// An `agentType` that names no agent falls back to `general-purpose` *silently*: a renamed
// `speckit-task.md` would run every task with no turn cap and none of its instructions. The files
// are checked by name instead.
const AGENT_FILES = ['.pi/agents/speckit-task.md', '.pi/agents/speckit-gate.md']

// `args.allow_dirty: true` starts on a tree that already has changes in it — the way to resume a
// task a stopped run left half-written. Without it a dirty tree stops the run before any task,
// because the gate's exit 43 would otherwise blame the first task for files it never touched.
const allowDirty = args?.allow_dirty === true

// Two kinds of task a run must not start on its own. `[HIL]` ends in a verdict only the operator
// can record — a gate can read a checkbox and cannot read a person. `[BOX]` needs the real cloud:
// a live Nebius cluster with SOPCTL_LIVE=1, credentials this repo's tests deliberately never see.
// `args.allow: ["T032"]` is the operator's word that this run may take one anyway — never
// inferred, and honoured only for an id the file really marks, so a typo cannot widen the
// permission.
const KIND_WHY = {
  HIL: 'tasks.md marks it [HIL]: it ends in a verdict only the operator can record',
  BOX: 'tasks.md marks it [BOX]: it needs a live cluster (SOPCTL_LIVE=1) or real credentials',
}
const allowArg = args?.allow === undefined || args?.allow === null ? []
  : (Array.isArray(args.allow) ? args.allow : String(args.allow).split(/[,\s]+/))
const allowed = [...new Set(allowArg.map(v => String(v).trim().toUpperCase()))].filter(v => /^T\d+$/.test(v))
if (allowArg.length > 0 && allowed.length === 0) {
  return { error: `allow: ${JSON.stringify(args.allow)} names no T-id`, done: 0, task_agents: 0,
    hint: 'Pass the ids the file marks [HIL] or [BOX] that you are authorising, e.g. {"allow": ["T032"]}.' }
}

// Where to stop on purpose. Without a bound the loop takes every unchecked task in the file,
// straight through each phase's **Checkpoint**, which is the place tasks.md asks a person to
// look. So the default is the next checkpoint, and running past it is something the caller has
// to ask for.
//   `args.until` — omitted or "checkpoint": through the last unchecked task before the next
//                  `**Checkpoint**` line or `## Phase` heading (discovery finds it);
//                  a T-id: up to and including that task; "end": every unchecked task.
//   `args.max`   — at most N tasks this run.
// Both may be given; the shorter list wins. A bounded stop is a finished run, not a failed one.
// A bound that names nothing must not turn into no bound: anything present but not a positive
// whole number for `max` is refused below rather than ignored.
const rawMax = args?.max === undefined || args?.max === null ? null : Number(args.max)
const argMax = rawMax !== null && Number.isInteger(rawMax) && rawMax > 0 ? rawMax : null
if (rawMax !== null && argMax === null) {
  return { error: `max: ${JSON.stringify(args.max)} is not a positive whole number`, done: 0, task_agents: 0 }
}
const rawUntil = typeof args?.until === 'string' && args.until.trim() ? args.until.trim().toUpperCase() : 'CHECKPOINT'
const untilMode = rawUntil === 'CHECKPOINT' ? 'checkpoint' : (rawUntil === 'END' || rawUntil === 'ALL' ? 'end' : 'task')

phase('Discover')
const plan = await agent(
  `List the ids of the unchecked tasks. Then probe the test gate as your instructions describe, ` +
  `and report repo_test_cmd (the suite this repo's own docs name), gate_runs, and gate_note. Judge ` +
  `whether the CANDIDATE command can *start* here — the binary exists and the file it needs ` +
  `exists — without running the suite. ` +
  `CANDIDATE: ${argGate ? `\`${argGate}\` (supplied by the caller)` : 'the repo_test_cmd you find'}. ` +
  `Report checkpoint_after from the checkpoint command in your instructions. ` +
  `Also report tree_clean (and tree_note) from \`git status --porcelain\`, and agents_missing: ` +
  `whichever of these files does not exist: ${AGENT_FILES.join(', ')}. ` +
  `Last, report blocked: the [HIL]/[BOX] markers of unchecked tasks, from the command in your ` +
  `instructions, as "T0nn=HIL" strings. Do not judge which tasks those are — the marker is the ` +
  `file's own statement, and this list is what stops the run from starting a task that needs a ` +
  `person or the live cluster.`,
  { label: 'discover', agentType: 'speckit-discover', model: MODEL, schema: PLAN_SCHEMA },
)
if (!plan || !plan.feature_dir) return { error: 'Discovery failed: could not read tasks.md' }

const discovered = (plan.repo_test_cmd || '').trim()
const test = argGate || discovered || DEFAULT_TEST

// Ids go into a shell command (the gate) and a file name, so they are held to their shape here.
const unchecked = [...new Set((plan.tasks || []).map(v => String(v).trim()))].filter(v => /^T\d+$/.test(v))
// `blocked` arrives as "T039=HIL" strings from the file's own markers; anything malformed is
// dropped rather than obeyed, so a mangled entry cannot silently un-block a task.
const blocked = {}
for (const raw of (plan.blocked || [])) {
  const m = /^(T\d+)\s*=\s*(HIL|BOX)$/i.exec(String(raw).trim())
  // A line can carry both markers. HIL wins: the cluster half can be handed to the owner as
  // commands and read back from disk in the next session; the human half has no substitute.
  if (m) { const k = m[1].toUpperCase(); if (blocked[k] !== 'HIL') blocked[k] = m[2].toUpperCase() }
}
let ids = unchecked
// An empty `checkpoint_after` means the file has no checkpoint or phase heading after the first
// unchecked task, so there is nothing to stop at and the run goes to the end (and says so). An id
// that is not in the list is different: a bound that names nothing must not turn into no bound.
const stopAt = untilMode === 'task' ? rawUntil
  : untilMode === 'checkpoint' ? String(plan.checkpoint_after || '').trim().toUpperCase()
  : ''
if (stopAt !== '') {
  const at = ids.indexOf(stopAt)
  if (at === -1) {
    return { feature_dir: plan.feature_dir, done: 0, total: unchecked.length, task_agents: 0,
      error: untilMode === 'checkpoint'
        ? `Discovery put the next checkpoint after ${stopAt}, which is not an unchecked task`
        : `until: ${stopAt} is not an unchecked task`,
      hint: `Unchecked tasks start at ${unchecked[0] || '(none)'} and end at ${unchecked[unchecked.length - 1] || '(none)'}.` +
            (untilMode === 'checkpoint' ? ' Pass "until": "<T-id>" to name the stop yourself.' : '') }
  }
  ids = ids.slice(0, at + 1)
} else if (untilMode === 'checkpoint' && ids.length > 0) {
  log('No checkpoint or phase heading after the first unchecked task; running to the end of tasks.md.')
}
if (argMax !== null) ids = ids.slice(0, argMax)
const beyond = unchecked.length - ids.length   // unchecked, and deliberately not in this run
const gate_from = argGate ? 'args' : (discovered ? 'repo docs' : 'script default')

// Stop here, before any task agent. Past this point the cost of a broken precondition is one full
// task per run plus a verdict that blames the task: the agent does the work, the gate calls it a
// failure, and the record says `ok: false`.
const refuse = (error, hint) => ({
  feature_dir: plan.feature_dir, test, gate_from, error, hint, done: 0, total: ids.length, task_agents: 0,
})
if (plan.gate_runs === false) {
  return refuse(`Gate cannot run: ${test}`,
    plan.gate_note || (discovered ? `The repo documents \`${discovered}\`.` : ''))
}
if ((plan.agents_missing || []).length > 0) {
  return refuse(`Agent file missing: ${plan.agents_missing.join(', ')}`,
    'Without it that agentType silently runs as general-purpose. Restore the file under .pi/agents/.')
}
if (plan.tree_clean === false && !allowDirty) {
  return refuse('Working tree is not clean',
    `${plan.tree_note || 'git status --porcelain printed changes.'} Commit or revert them, or pass ` +
    'args {"allow_dirty": true} to resume a half-written task — the first task then owns every ' +
    'change in the tree and its gate (43) expects all of it committed.')
}
if (ids.length === 0) return { done: true, message: 'No unchecked tasks.' }
log(`${ids.length} tasks${beyond ? ` (bounded; ${beyond} more unchecked after ${ids[ids.length - 1]})` : ''} · gate: ${test}`)

// Two defects fixed here that a failed run in the source repo paid for: a gate failure used to
// discard the child's report (so "work landed, line unticked" and "child produced nothing"
// arrived as the same `null`), and children reported in free prose (a malformed final turn
// silently yielded no payload). `schema` buys a retry for the abort and keeps the report as data.
const REPORT_SCHEMA = {
  type: 'object',
  required: ['id', 'status', 'ticked', 'tests', 'notes'],
  properties: {
    id: { type: 'string', description: 'The task id you were given' },
    status: {
      type: 'string',
      enum: ['done', 'partial', 'failed'],
      description: 'done ONLY if the code, the tests and the tasks.md tick are all in place',
    },
    ticked: { type: 'boolean', description: 'Is your own tasks.md line `- [X]` right now?' },
    tests: { type: 'string', description: 'Test command run and its literal result line' },
    files: { type: 'array', items: { type: 'string' }, description: 'Paths changed' },
    notes: { type: 'string', description: 'What the next task must know, and what is still owed' },
    // This repo's own line: fakes and mocks prove the offline path, SOPCTL_LIVE=1 proves the
    // real one. That distinction now rides on every row and an omission says `unstated`.
    evidence_class: {
      type: 'string', enum: ['offline', 'live', 'mixed'],
      description: 'offline: fakes, moto, mock_provider — nothing touched the cloud. '
                 + 'live: ran against a real cluster with SOPCTL_LIVE=1. mixed: more than one.',
    },
    evidence_note: { type: 'string', description: 'The suite run or fixtures, in one line' },
  },
}

// The gate's verdicts are still unreadable from inside the script (`null` is all a failed gate
// says), so it writes them to a file the *caller* can read. One log per feature, trimmed to its
// last 400 lines on every gate run.
const slug = plan.feature_dir.replace(/[^A-Za-z0-9]+/g, '-').replace(/^-+|-+$/g, '')
const GATE_LOG = `/tmp/speckit-seq-${slug}.gate.log`
// Where a task child keeps its working notes — outside the tree, so they never trip gate 43, and
// keyed by task so a later attempt starts from them. For an authorised [HIL] task the operator's
// `operator verdict:` line lives here too (this repo has no STATUS.md).
const notesFile = id => `/tmp/speckit-seq-${slug}-${id}.notes.md`

// A `partial` (or `done` with the line unticked) buys a fresh child that starts from that report
// instead of from zero. `failed` is the child saying it cannot, and `null` is also what a
// deliberate skip from the inspector looks like, so neither is retried.
const MAX_CONTINUATIONS = 2
const finished = w => w.status === 'done' && w.ticked === true
const render = w => `${w.status.toUpperCase()} ${w.id}\nEVIDENCE CLASS: ${w.evidence_class || 'unstated'}` +
                    (w.evidence_note ? ` (${w.evidence_note})` : '') + '\n' +
                    `FILES: ${(w.files || []).join(', ')}\n` +
                    `TESTS: ${w.tests}\nNOTES: ${w.notes}`

// What all four gate checks said, as data. A failed `gate:` marks the whole agent call failed and
// discards its output, so the script can see that the gate said no and nothing else. The gate logs
// every verdict and this transcribes it for the caller.
const VERDICT_SCHEMA = {
  type: 'object',
  required: ['ticked', 'suite', 'committed', 'pushed', 'verdict_line'],
  properties: {
    ticked: { type: 'string', description: 'pass | fail | unrun | unchecked | error | unrecorded' },
    suite: { type: 'string', description: 'the same six words for the suite check' },
    committed: { type: 'string', description: 'the same six words for "nothing uncommitted"' },
    pushed: { type: 'string', description: 'the same six words for the push check' },
    verdict_line: { type: 'string', description: 'the newest VERDICTS line, verbatim; "no VERDICTS line" if absent' },
    suite_line: { type: 'string', description: 'the suite summary line, verbatim, if there is one' },
    why: { type: 'string', description: 'one short line from the log or the tree. No judgement.' },
  },
}

// One cheap read-only agent, run only when a task is about to be reported as not-done. It judges
// nothing: either it quotes the gate's own VERDICTS line, or — when no gate ran, the `partial`
// stop — it measures the four checks itself.
async function verdicts(id, gate_ran) {
  const src = gate_ran
    ? `Read the tail of ${GATE_LOG}. Quote verbatim the newest line beginning "VERDICTS ${id}" and, `
      + `if the log holds one, the suite summary line.`
    : `No gate ran for ${id}, so measure the four checks yourself, read-only: the ${id} line in `
      + `"${plan.feature_dir}/tasks.md" (is it - [X]?); \`git status --porcelain\` (name the first `
      + `paths); \`git rev-list --count '@{u}..HEAD'\`; and \`${test}\` -- quote its summary line. `
      + `Change nothing, commit nothing, submit nothing.`
  const v = await agent(
    `Transcribe the state of ${id} for a caller that cannot read files. ${src} Put pass, fail, unrun, `
    + `unchecked or error in the four fields (unrecorded if there is no VERDICTS line for ${id}). Do `
    + `not say whether the task is finished, correct or good — the gate and the human decide that.`,
    { label: `${id}:verdicts`, agentType: 'Explore', model: MODEL, effort: 'low', schema: VERDICT_SCHEMA },
  )
  if (v) {
    log(`${id}: all four verdicts — ticked=${v.ticked} suite=${v.suite} committed=${v.committed} `
        + `pushed=${v.pushed}${v.suite_line ? ` (${v.suite_line})` : ''}`)
  }
  return v
}
const said = v => v ? ` The tree itself: ticked=${v.ticked} suite=${v.suite} `
                    + `committed=${v.committed} pushed=${v.pushed}`
                    + `${v.suite_line ? ` -- ${v.suite_line}` : ''}` : ''

const results = []
phase('Implement')
for (const id of ids) {
  // Stop in front of a task that needs a person or the live cluster — before spending a child on
  // it, not after it reports `partial` for the reason the file already stated.
  if (blocked[id] && !allowed.includes(id)) {
    results.push({ id, ok: false, stage: 'needs_human', attempts: 0, report: null, work: null,
      reason: `${KIND_WHY[blocked[id]]}. Nothing was dispatched for it. ${
        blocked[id] === 'HIL'
          ? `Give the verdict first (it goes in ${notesFile(id)} as an ` +
            `'operator verdict:' line), then re-run with args {"allow": ["${id}"]} — gate 45 then ` +
            `requires that line to exist and be non-empty, which proves the line, not the person.`
          : `Then re-run with args {"allow": ["${id}"]} once the cluster and SOPCTL_LIVE=1 are ` +
            `available, or hand the commands to the owner and read the results back next session.`}` })
    log(`${id}: ${KIND_WHY[blocked[id]]} — not dispatchable without the operator. Stopping here; ` +
        `the tree was left as it was and nothing after it was attempted.`)
    break
  }
  const say = `say() { echo "$(date '+%F %T') ${id}: $1" | tee -a ${GATE_LOG}; }`
  const ticked = `grep -Eq '^- \\[[xX]\\] ${id}\\b' "${plan.feature_dir}/tasks.md"`
  // Four checks, four exit codes, and a verdict the caller can read off disk. 43 and 44 are the
  // constitution's "committed" rules plus the push the gate holds tasks to. Every check runs even
  // when an earlier one failed — the first failure used to hide the rest — and the exit code is
  // the FIRST failure, so 41/42/43/44 mean exactly what they mean.
  //
  // A task the operator authorised by name with [HIL] gets one mechanical check the others do not:
  // the task's NOTES_FILE must carry a non-empty `operator verdict:` line. Read what that can and
  // cannot prove — it shows the line exists, and a model that wanted to could type it. That is
  // exactly why the run refuses to dispatch such a task at all unless the operator named it.
  const hil = blocked[id] === 'HIL' && allowed.includes(id)
  const v45 = hil
    ? `v_v=na; if grep -Eq '^operator verdict:[[:space:]]*[^[:space:]]' ${notesFile(id)} 2>/dev/null; ` +
      `then v_v=pass; else v_v=fail; ` +
      `say "GATE 45 - [HIL] task and its NOTES_FILE has no non-empty operator verdict line, so the ` +
      `human half is missing"; [ "$first" = 0 ] && first=45; fi; `
    : ''
  const gate =
    `${say}; [ -f ${GATE_LOG} ] && tail -n 400 ${GATE_LOG} > ${GATE_LOG}.tmp && mv ${GATE_LOG}.tmp ${GATE_LOG}; ` +
    `v_t=unrun; v_s=unrun; v_c=unrun; v_p=unrun; v_v=na; first=0; ` +
    `if ${ticked}; then v_t=pass; else v_t=fail; say "GATE 41 - not ticked in tasks.md, the task did not finish"; ` +
    `first=41; fi; ` +
    `if ${test} > ${GATE_LOG}.suite 2>&1; then v_s=pass; say "suite: $(tail -1 ${GATE_LOG}.suite)"; ` +
    `else tail -25 ${GATE_LOG}.suite | tee -a ${GATE_LOG}; v_s=fail; ` +
    `say "GATE 42 - suite red or unrunnable: ${test}"; [ "$first" = 0 ] && first=42; fi; ` +
    `if dirty=$(git status --porcelain); then v_c=pass; ` +
    `[ -z "$dirty" ] || { echo "$dirty" | head -20 | tee -a ${GATE_LOG}; v_c=fail; ` +
    `say "GATE 43 - uncommitted changes, the task is not committed"; [ "$first" = 0 ] && first=43; }; ` +
    `else v_c=error; say "GATE 43 - git status itself failed"; [ "$first" = 0 ] && first=43; fi; ` +
    `if git rev-parse -q --verify '@{u}' > /dev/null 2>&1; then ` +
    `if ahead=$(git rev-list --count '@{u}..HEAD'); then v_p=pass; ` +
    `[ "$ahead" = 0 ] || { say "GATE 44 - $ahead commit(s) not pushed to $(git rev-parse --abbrev-ref '@{u}')"; ` +
    `v_p=fail; [ "$first" = 0 ] && first=44; }; ` +
    `else v_p=error; say "GATE 44 - git rev-list itself failed"; [ "$first" = 0 ] && first=44; fi; ` +
    `else v_p=unchecked; say "no upstream branch - push not checked"; fi; ` +
    v45 +
    `say "VERDICTS ${id} ticked=$v_t suite=$v_s committed=$v_c pushed=$v_p first_fail=$first` +
    `${hil ? ' verdict=$v_v' : ''}"; ` +
    `[ "$first" = 0 ] || exit "$first"`

  const brief =
    `FEATURE_DIR=${plan.feature_dir}\nTASK_ID=${id}\nNOTES_FILE=${notesFile(id)}\n` +
    `Your task line: grep -n '^- \\[ \\] ${id}\\b' "${plan.feature_dir}/tasks.md"\n\n`
  const closing =
    `Report through the structured output tool. Never end a turn with only thinking: the last ` +
    `thing you do must be that report, and if you are running out of room, say so in the status ` +
    `field rather than stopping silently.`

  // One child per attempt, no gate: whatever it concludes, it has to come back as data.
  const attempts = []
  let work = null
  for (let n = 0; n <= MAX_CONTINUATIONS; n++) {
    const prev = attempts[attempts.length - 1]
    const handoff = n === 0 ? '' :
      `This is attempt ${n + 1}. The previous attempt stopped short and its changes are in the ` +
      `working tree, uncommitted. Do not start over and do not re-derive what its report settles: ` +
      `check what is there (git status, git diff --stat, an import check), then finish what is ` +
      `still owed. Its report:\n\n${render(prev)}\n\n`
    work = await agent(brief + handoff + closing, {
      label: n === 0 ? id : `${id}:cont${n}`, agentType: 'speckit-task', model: MODEL, schema: REPORT_SCHEMA,
    })
    if (work === null) break
    attempts.push(work)
    if (finished(work) || work.status === 'failed') break
    if (n < MAX_CONTINUATIONS) log(`${id}: attempt ${n + 1} says status=${work.status} ticked=${work.ticked}; continuing from its report.`)
  }
  const kept = attempts[attempts.length - 1]
  let report = kept ? render(kept) : null
  const tried = attempts.length + (work === null ? 1 : 0)

  if (work === null) {
    // A silent child is not an unfinished task: in the source repo, children read the task, wrote
    // the code, ticked tasks.md, committed AND pushed, then died before the structured-output
    // call — every one graded as "nothing was graded and the gate never ran", while `git log`
    // said the work was done. Gates 41-44 *are* the definition of done, so a child that cannot
    // speak for itself is now graded from the tree, and the run continues when they pass. The
    // lost thing is the handoff prose, not the task.
    const nf = notesFile(id)
    let rec = await agent(
      `Recover the report of a task child that died before it could file one. You are NOT ` +
      `implementing anything — read only, change nothing, commit nothing.\n` +
      `Read, in this order: ${nf} (an earlier attempt's or the child's own working notes; it may be ` +
      `stale, so trust the tree over it); the \`${id}\` line in ${plan.feature_dir}/tasks.md; ` +
      `\`git log --oneline -3\`, \`git status --porcelain\` and \`git show --stat HEAD\`.\n` +
      `Then answer in four short lines, from what is on disk and never from what the notes planned: ` +
      `RECOVERY for ${id}; TICKED yes/no; COMMITTED the HEAD subject and whether the tree is clean ` +
      `and pushed; HANDOFF the two or three things the next task must know, lifted from NOTES_FILE. ` +
      `Say plainly if the code for ${id} is NOT in HEAD.\n` +
      `A gate command runs after you and is the real check.`,
      { label: `${id}:recover`, agentType: 'Explore', model: MODEL, effort: 'low' },
    )
    // The reader is deliberately NOT gated: `gate:` marks the whole agent call failed and discards
    // its output when the command exits non-zero, and the account that proved the work was in HEAD
    // is precisely what a failing gate would have thrown away.
    const carrier = await agent(
      `Reply "ok". A gate command runs after you and is the real check.`,
      { label: `${id}:gate`, agentType: 'speckit-gate', model: MODEL, effort: 'low', gate },
    )
    let graded = carrier !== null
    const account = rec ||
      '(no report from the child or from the recovery reader; graded off the gate alone)'
    if (graded) {
      report = account
      results.push({ id, ok: true, stage: 'ok', attempts: tried, report, work: kept || null,
        recovered: true })
      log(`${id}: the child never reported, so the tree was graded from disk — the gate passed. ` +
          `Continuing. The handoff report is lost: read ${nf} yourself.`)
      continue
    }
    const tree_off = await verdicts(id, true)
    // One shape among the gate's four "no"s deserves a second child rather than a stop: ticked,
    // suite green, and only the commit missing — bookkeeping, not judgement. The trigger is the
    // gate's own VERDICTS line, not a model's opinion, and it is granted exactly once.
    if (tree_off && tree_off.ticked === 'pass' && tree_off.suite === 'pass' &&
        tree_off.committed === 'fail') {
      log(`${id}: silent child, ticked and green but uncommitted — one continuation, triggered by ` +
          `the gate's verdicts.`)
      const again = await agent(
        `Recovery attempt for ${id}. The child that had it finished the work and died before it ` +
        `could report. The gate's own verdicts: ${JSON.stringify(tree_off)} — ticked and green, ` +
        `NOT committed. Read ${nf}, then \`git status --porcelain\` and \`git diff --stat\`, and do ` +
        `the bookkeeping it did not get to: stage the files it changed BY NAME, commit with a ` +
        `Conventional Commit message, push. Do not re-do the work, do not start over, do not add ` +
        `anything new.`,
        { label: `${id}:cont-quiet`, agentType: 'speckit-task', model: MODEL, schema: REPORT_SCHEMA },
      )
      if (again !== null) {
        attempts.push(again)
        const carrier2 = await agent(
          `Reply "ok". A gate command runs after you and is the real check.`,
          { label: `${id}:gate2`, agentType: 'speckit-gate', model: MODEL, effort: 'low', gate },
        )
        if (carrier2 !== null) {
          results.push({ id, ok: true, stage: 'ok', attempts: tried + 1, report: render(again),
            work: again, recovered: true })
          log(`${id}: carried home by one continuation (commit and push only). Still marked ` +
              `recovered: its own handoff was written after the fact.`)
          continue
        }
      }
    }
    results.push({ id, ok: false, stage: 'gate', attempts: tried,
      report: report || account, work: kept || null,
      recovered: false, gates: tree_off,
      reason: 'the task child returned no report, and the gate then graded the tree and said no '
        + '(41 = not ticked, 42 = suite red or unrunnable, 43 = uncommitted changes, '
        + '44 = not pushed)' + said(tree_off) })
    log(`${id}: no report from the child and the gate said no (see ${GATE_LOG}). Stopping; the ` +
        `tasks after it were never attempted.`)
    break
  }

  if (!finished(work)) {
    // The child's own verdict, kept verbatim.
    const tree = await verdicts(id, false)
    results.push({ id, ok: false, stage: 'child-selfreport', attempts: tried, report, work,
      gates: tree,
      reason: `after ${tried} attempt(s) the child reported status=${work.status}, tasks.md ` +
              `ticked=${work.ticked}; its files are in the working tree, uncommitted — finish or ` +
              'revert them before resuming.' + said(tree) })
    log(`${id}: child says status=${work.status} ticked=${work.ticked}. Stopping with its report.`)
    break
  }

  // A child only says it is done, which does not prove the intent was carried out, so the gate
  // stays authoritative — it just runs on a carrier with no tools, so a red suite or an unticked
  // line costs a verdict instead of the report it is grading.
  const verdict = await agent(
    `Reply "ok". A gate command runs after you and is the real check.`,
    { label: `${id}:gate`, agentType: 'speckit-gate', model: MODEL, effort: 'low', gate },
  )
  const failed_gate = verdict === null
  const tree_gate = failed_gate ? await verdicts(id, true) : null
  results.push({ id, ok: !failed_gate, stage: failed_gate ? 'gate' : 'ok', attempts: tried,
    report, work, gates: tree_gate })
  if (failed_gate) {
    log(`${id} failed its gate (41 = not ticked, 42 = suite red/unrunnable, 43 = uncommitted ` +
        `changes, 44 = not pushed; see ${GATE_LOG}). Stopping; the tasks after it were never attempted. ` +
        `The child's report is kept.` +
        (tree_gate ? ` All four verdicts: ticked=${tree_gate.ticked} suite=${tree_gate.suite} ` +
                     `committed=${tree_gate.committed} pushed=${tree_gate.pushed}.` : ''))
    break
  }
}

const last = results[results.length - 1]
const stopped_at = last && !last.ok ? last.id : null
return {
  feature_dir: plan.feature_dir,
  test,
  gate_from,
  done: results.filter(r => r.ok).length,
  attempted: results.length,
  // Unattempted because the loop stopped: `done: 0` alone reads as "nothing happened".
  unattempted: stopped_at ? ids.length - results.length : 0,
  stopped_at,
  // Tasks that needed more than one child, so a run that only looks slow says why.
  continued: results.filter(r => r.attempts > 1).map(r => r.id),
  // Tasks whose child never spoke and that passed the gate anyway: done, but graded off the tree
  // rather than off their own report, so their handoff notes are missing. Not failures, not clean.
  recovered: results.filter(r => r.recovered).map(r => r.id),
  // Tasks the file marks [HIL]/[BOX] that this run would not start without the operator. The run
  // stopped in front of them with a clean tree: a finished run waiting on a person, not a failure.
  needs_human: results.filter(r => r.stage === 'needs_human')
    .map(r => ({ id: r.id, kind: blocked[r.id] || '?', why: r.reason })),
  // What each task's claim rests on, straight off its own report. `unstated` is a child that did
  // not say, and reads as such instead of silently looking like a live result.
  evidence: results.reduce((acc, r) => {
    acc[r.id] = (r.work && r.work.evidence_class) || 'unstated'
    return acc
  }, {}),
  // Set when `max`/`until` cut the list: the run ended where it was told to, and `beyond` tasks
  // are still unchecked after it. Not a failure, and not counted in `unattempted`.
  bound: beyond > 0 ? { max: argMax, until: untilMode === 'task' ? rawUntil : untilMode, last: ids[ids.length - 1], beyond } : null,
  // Which stage said no, per row, so "the child died" and "the suite is red" stop looking alike.
  failed_stage: stopped_at ? results[results.length - 1].stage : null,
  // Only when a gate actually ran and said no.
  gate_log: stopped_at && results[results.length - 1].stage === 'gate' ? GATE_LOG : null,
  // A stopped run leaves a dirty tree; say so instead of letting the next session find it. A run
  // that stopped at a [HIL]/[BOX] task leaves nothing dirty at all, and says what to bring back.
  resume_hint: stopped_at
    ? (results[results.length - 1].stage === 'needs_human'
        ? `Nothing to revert — nothing was dispatched for ${stopped_at}. Bring what it needs (the ` +
          `verdict, or the cluster), then re-run with args {"allow": ["${stopped_at}"]}.`
        : `git -C ${plan.feature_dir.replace(/\/specs\/.*$/, '')} status --porcelain  # revert, or ` +
          `finish by re-running with args {"allow_dirty": true}; resumes at ${stopped_at}`)
    : null,
  total: ids.length,  // unchecked at discovery — NOT the size of tasks.md
  results,
}
