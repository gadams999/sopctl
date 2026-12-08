export const meta = {
  name: 'speckit-par',
  description: 'Fan out [P]-marked Spec Kit tasks to parallel worktree-isolated subagents; returns branches for the caller to merge',
  phases: [{ title: 'Discover' }, { title: 'Fan out' }],
}

// Parallel variant of speckit-seq, built to test fan-out. Differences that matter:
//
//   1. `isolation: "worktree"` per child: each task child gets its own git worktree on a
//      `pi-agent-*` branch, so parallel children never touch the main tree's index, files or
//      tasks.md. The worktree is committed on settle and removed; the branch is the deliverable.
//   2. FEATURE_DIR is passed RELATIVE (specs/001-...), never absolute: an absolute path would
//      point every child at the main tree's tasks.md and the ticks would collide there. The
//      child's cwd is its worktree root, so relative paths resolve inside it.
//   3. Children commit but do NOT push: their branches are merged into main by the caller, in
//      order, and the merge run pushes once. Gate 44 degrades to "unchecked" on a branch with
//      no upstream, which is the intended shape here.
//   4. No partial-continuation: a settled worktree is removed with its work on the branch, and
//      resume is refused for a child that left changes. A `partial` child is reported, not
//      retried — its branch is listed under needs_attention for a human or a follow-up run.
//   5. Default selection is the leading run of consecutive unchecked [P] tasks; `args.tasks`
//      names ids explicitly. Everything else (gate probe, refuse-before-dispatch, [HIL]/[BOX]
//      guards) is speckit-seq's, unchanged in spirit.
//
// The caller merges: for each `branches` entry in order, `git merge --no-ff <branch>`, run the
// gate on the merged tree, push once. A conflict on adjacent tasks.md tick lines is expected
// and benign — keep both ticks. A conflict on code files means the [P] marking was wrong.

const DEFAULT_TEST = 'uv run ruff check . && uv run ruff format --check --exclude .specify . && uv run pytest -q -m "not live"'
const MODEL = 'strata/qwen4-35b-a3b-ud-q8_k_xl'

const argGate = [args?.gate, args?.test]
  .map(v => (typeof v === 'string' ? v.trim() : ''))
  .find(v => v.length > 0) ?? null

const PLAN_SCHEMA = {
  type: 'object',
  properties: {
    feature_dir: { type: 'string' },
    tasks: { type: 'array', items: { type: 'string' }, description: 'Unchecked T-ids, in file order' },
    // Unchecked ids whose line carries the [P] marker — tasks.md's own statement that they touch
    // different files and may run in parallel. The fan-out defaults to the leading run of these.
    parallel: { type: 'array', items: { type: 'string' }, description: 'Unchecked [P]-marked T-ids' },
    repo_test_cmd: { type: 'string', description: 'The test command this repo documents' },
    gate_runs: { type: 'boolean', description: 'Can the candidate gate command start here at all?' },
    gate_note: { type: 'string', description: 'Why it cannot, and what would work instead' },
    tree_clean: { type: 'boolean', description: 'Did `git status --porcelain` print nothing?' },
    tree_note: { type: 'string', description: 'The porcelain lines, when it printed any' },
    agents_missing: {
      type: 'array', items: { type: 'string' },
      description: 'Which of the agent files named in the prompt do not exist (empty when all do)',
    },
    blocked: {
      type: 'array', items: { type: 'string' },
      description: 'Unchecked ids whose line carries [HIL] or [BOX], as "T039=HIL" (one per entry)',
    },
  },
  required: ['feature_dir', 'tasks', 'parallel', 'gate_runs', 'tree_clean', 'agents_missing'],
}

const AGENT_FILES = ['.pi/agents/speckit-task.md', '.pi/agents/speckit-gate.md']
const allowDirty = args?.allow_dirty === true

const KIND_WHY = {
  HIL: 'tasks.md marks it [HIL]: it ends in a verdict only the operator can record',
  BOX: 'tasks.md marks it [BOX]: it needs a live cluster (SOPCTL_LIVE=1) or real credentials',
}
const allowArg = args?.allow === undefined || args?.allow === null ? []
  : (Array.isArray(args.allow) ? args.allow : String(args.allow).split(/[,\s]+/))
const allowed = [...new Set(allowArg.map(v => String(v).trim().toUpperCase()))].filter(v => /^T\d+$/.test(v))

const rawMax = args?.max === undefined || args?.max === null ? null : Number(args.max)
const argMax = rawMax !== null && Number.isInteger(rawMax) && rawMax > 0 ? rawMax : null
if (rawMax !== null && argMax === null) {
  return { error: `max: ${JSON.stringify(args.max)} is not a positive whole number`, done: 0 }
}

phase('Discover')
const plan = await agent(
  `List the ids of the unchecked tasks, and the [P]-marked ones. Then probe the test gate as your ` +
  `instructions describe, and report repo_test_cmd, gate_runs, and gate_note. Judge whether the ` +
  `CANDIDATE command can *start* here — the binary exists and the file it needs exists — without ` +
  `running the suite. ` +
  `CANDIDATE: ${argGate ? `\`${argGate}\` (supplied by the caller)` : 'the repo_test_cmd you find'}. ` +
  `Also report tree_clean (and tree_note) from \`git status --porcelain\`, and agents_missing: ` +
  `whichever of these files does not exist: ${AGENT_FILES.join(', ')}. ` +
  `Report blocked: the [HIL]/[BOX] markers of unchecked tasks, from the command in your ` +
  `instructions, as "T0nn=HIL" strings. ` +
  `Last, report parallel: every unchecked task id whose line carries the [P] marker, in file ` +
  `order, from exactly this command:\n\n` +
  `    awk '/^- \\[ \\] T[0-9]+/ { match($0, /T[0-9]+/); id = substr($0, RSTART, RLENGTH); ` +
  `if ($0 ~ /\\[P\\]/) print id }' "<FEATURE_DIR from step 1>/tasks.md"`,
  { label: 'discover', agentType: 'speckit-discover', model: MODEL, schema: PLAN_SCHEMA },
)
if (!plan || !plan.feature_dir) return { error: 'Discovery failed: could not read tasks.md' }

const discovered = (plan.repo_test_cmd || '').trim()
const test = argGate || discovered || DEFAULT_TEST
const sanitize = list => [...new Set((list || []).map(v => String(v).trim()))].filter(v => /^T\d+$/.test(v))
const unchecked = sanitize(plan.tasks)
const parallelSet = new Set(sanitize(plan.parallel))

// Which ids this run fans out over.
//   `args.tasks` — explicit ids; each must be unchecked (a typo cannot silently pick up nothing)
//                  and should carry [P]; a named id without [P] is warned about, not refused.
//   default     — the leading run of consecutive unchecked [P] tasks: from the first unchecked
//                  id, take every [P] id until the first unchecked non-[P] id. That is exactly
//                  the set tasks.md itself calls parallel-safe, and nothing more.
let ids
const argTasks = args?.tasks === undefined || args?.tasks === null ? null
  : (Array.isArray(args.tasks) ? args.tasks : String(args.tasks).split(/[,\s]+/))
if (argTasks !== null && argTasks.length > 0) {
  ids = sanitize(argTasks)
  if (ids.length === 0) return { error: `tasks: ${JSON.stringify(args.tasks)} names no T-id`, done: 0 }
  const missing = ids.filter(v => !unchecked.includes(v))
  if (missing.length > 0) {
    return { feature_dir: plan.feature_dir, done: 0,
      error: `tasks names id(s) that are not unchecked: ${missing.join(', ')}`,
      hint: `Unchecked tasks: ${unchecked.join(', ') || '(none)'}.` }
  }
  const notP = ids.filter(v => !parallelSet.has(v))
  if (notP.length > 0) {
    log(`Warning: ${notP.join(', ')} carry no [P] marker — tasks.md does not vouch that they ` +
        `touch different files. Fan-out may collide; they run anyway because you named them.`)
  }
} else {
  ids = []
  for (const id of unchecked) {
    if (parallelSet.has(id)) ids.push(id)
    else break
  }
}
if (argMax !== null) ids = ids.slice(0, argMax)

const blocked = {}
for (const raw of (plan.blocked || [])) {
  const m = /^(T\d+)\s*=\s*(HIL|BOX)$/i.exec(String(raw).trim())
  if (m) { const k = m[1].toUpperCase(); if (blocked[k] !== 'HIL') blocked[k] = m[2].toUpperCase() }
}

const refuse = (error, hint) => ({
  feature_dir: plan.feature_dir, test, error, hint, done: 0, total: ids.length,
})
if (plan.gate_runs === false) {
  return refuse(`Gate cannot run: ${test}`, plan.gate_note || '')
}
if ((plan.agents_missing || []).length > 0) {
  return refuse(`Agent file missing: ${plan.agents_missing.join(', ')}`,
    'Without it that agentType silently runs as general-purpose. Restore the file under .pi/agents/.')
}
if (plan.tree_clean === false && !allowDirty) {
  return refuse('Working tree is not clean',
    `${plan.tree_note || 'git status --porcelain printed changes.'} Commit or revert them, or pass ` +
    'args {"allow_dirty": true}: the worktrees branch from HEAD, so uncommitted work in the main ' +
    'tree is invisible to every child and its merge.')
}
const gated = ids.filter(id => !blocked[id] || allowed.includes(id))
const held = ids.filter(id => blocked[id] && !allowed.includes(id))
if (gated.length === 0) {
  return { feature_dir: plan.feature_dir, done: 0, total: ids.length,
    message: 'No dispatchable tasks',
    needs_human: held.map(id => ({ id, kind: blocked[id], why: KIND_WHY[blocked[id]] })) }
}
if (held.length > 0) {
  log(`Holding ${held.join(', ')}: ${held.map(id => KIND_WHY[blocked[id]]).join('; ')}. ` +
      `Nothing is dispatched for them.`)
}
log(`Fanning out ${gated.length} task(s) in worktrees: ${gated.join(', ')} · gate: ${test}`)

// The gate grades the child's OWN worktree: relative paths, per-id log, push check degrades to
// "unchecked" (the branch has no upstream until the caller merges). Otherwise identical to
// speckit-seq's: all four checks run even after a failure, exit code is the first failure.
const gateFor = (id, relFeature) => {
  const log_ = `/tmp/speckit-par-${id}.gate.log`
  const say = `say() { echo "$(date '+%F %T') ${id}: $1" | tee -a ${log_}; }`
  const ticked = `grep -Eq '^- \\[[xX]\\] ${id}\\b' "${relFeature}/tasks.md"`
  return (
    `${say}; [ -f ${log_} ] && tail -n 400 ${log_} > ${log_}.tmp && mv ${log_}.tmp ${log_}; ` +
    `v_t=unrun; v_s=unrun; v_c=unrun; v_p=unrun; first=0; ` +
    `if ${ticked}; then v_t=pass; else v_t=fail; say "GATE 41 - not ticked, the task did not finish"; ` +
    `first=41; fi; ` +
    `if ${test} > ${log_}.suite 2>&1; then v_s=pass; say "suite: $(tail -1 ${log_}.suite)"; ` +
    `else tail -25 ${log_}.suite | tee -a ${log_}; v_s=fail; ` +
    `say "GATE 42 - suite red or unrunnable: ${test}"; [ "$first" = 0 ] && first=42; fi; ` +
    `if dirty=$(git status --porcelain); then v_c=pass; ` +
    `[ -z "$dirty" ] || { echo "$dirty" | head -20 | tee -a ${log_}; v_c=fail; ` +
    `say "GATE 43 - uncommitted changes in the worktree"; [ "$first" = 0 ] && first=43; }; ` +
    `else v_c=error; say "GATE 43 - git status failed"; [ "$first" = 0 ] && first=43; fi; ` +
    `if git rev-parse -q --verify '@{u}' > /dev/null 2>&1; then ` +
    `if ahead=$(git rev-list --count '@{u}..HEAD'); then v_p=pass; ` +
    `[ "$ahead" = 0 ] || { say "GATE 44 - $ahead commit(s) not pushed"; v_p=fail; ` +
    `[ "$first" = 0 ] && first=44; }; ` +
    `else v_p=error; [ "$first" = 0 ] && first=44; fi; ` +
    `else v_p=unchecked; say "worktree branch has no upstream - push not checked (expected here)"; fi; ` +
    `say "VERDICTS ${id} ticked=$v_t suite=$v_s committed=$v_c pushed=$v_p first_fail=$first"; ` +
    `[ "$first" = 0 ] || exit "$first"`
  )
}

// REPORT_SCHEMA plus the worktree branch: the merge step needs to know which branch carries
// which task. Required, so a report without one is retried rather than silently unmergeable.
const REPORT_SCHEMA = {
  type: 'object',
  required: ['id', 'status', 'ticked', 'tests', 'notes', 'branch'],
  properties: {
    id: { type: 'string', description: 'The task id you were given' },
    status: { type: 'string', enum: ['done', 'partial', 'failed'],
      description: 'done ONLY if the code, the tests and the tasks.md tick are all in place' },
    ticked: { type: 'boolean', description: 'Is your own tasks.md line `- [X]` right now?' },
    tests: { type: 'string', description: 'Test command run and its literal result line' },
    files: { type: 'array', items: { type: 'string' }, description: 'Paths changed' },
    notes: { type: 'string', description: 'What the merge and the next task must know' },
    branch: { type: 'string', description: 'Your current branch (git branch --show-current)' },
    evidence_class: { type: 'string', enum: ['offline', 'live', 'mixed'] },
    evidence_note: { type: 'string' },
  },
}

// Relative feature dir: the main tree's absolute path with everything up to and including the
// repo-root-relative "specs/" prefix cut off, so each child resolves it inside its own worktree.
const featureDir = String(plan.feature_dir)
const m = /^(.*)\/(specs\/.+)$/.exec(featureDir)
const relFeature = m ? m[2] : featureDir.replace(/^\/+/, '')

const briefFor = id =>
  `FEATURE_DIR=${relFeature} (relative to the repo root — your cwd is your own git worktree)\n` +
  `TASK_ID=${id}\nNOTES_FILE=/tmp/speckit-par-${id}.notes.md\n` +
  `Your task line: grep -n '^- \\[ \\] ${id}\\b' "${relFeature}/tasks.md"\n\n` +
  `This is a PARALLEL run: you are alone in your worktree. Worktrees may start on a DETACHED ` +
  `HEAD: if \`git branch --show-current\` prints nothing, run \`git switch -c task/<id>-<slug>\` ` +
  `BEFORE committing — a commit on a detached HEAD is unmergeable and the caller cannot find it. ` +
  `Commit your work (Conventional Commit) but do NOT push — the caller merges your branch. Report ` +
  `the branch name from \`git branch --show-current\` (non-empty, verified after committing) as ` +
  `"branch". Everything else in your instructions stands.\n\n` +
  `Report through the structured output tool. Never end a turn with only thinking: the last thing ` +
  `you do must be that report.`

phase('Fan out')
const settled = await Promise.all(
  gated.map(id =>
    agent(briefFor(id), {
      label: id, agentType: 'speckit-task', model: MODEL,
      isolation: 'worktree', schema: REPORT_SCHEMA, gate: gateFor(id, relFeature),
    }).then(report => ({ id, report })),
  ),
)

const results = settled.map(({ id, report }) => ({
  id,
  ok: report !== null && report.status === 'done' && report.ticked === true,
  status: report ? report.status : 'no-report',
  branch: report?.branch ?? null,
  report: report
    ? `${report.status.toUpperCase()} ${report.id}\nEVIDENCE CLASS: ${report.evidence_class || 'unstated'}` +
      (report.evidence_note ? ` (${report.evidence_note})` : '') + '\n' +
      `FILES: ${(report.files || []).join(', ')}\nTESTS: ${report.tests}\nNOTES: ${report.notes}`
    : 'the child returned no report; its gate graded the worktree (see /tmp/speckit-par-' +
      `${id}.gate.log) and the call itself carries the gate's verdict`,
}))

const mergeable = results.filter(r => r.ok && r.branch)
const attention = results.filter(r => !r.ok)
const repoRoot = featureDir.replace(/\/specs\/.*$/, '')
return {
  feature_dir: plan.feature_dir,
  test,
  done: results.filter(r => r.ok).length,
  attempted: results.length,
  branches: Object.fromEntries(mergeable.map(r => [r.id, r.branch])),
  // Merge in this order (file order in tasks.md), then run the gate on the merged tree and push
  // once. --no-ff keeps each task's commits identifiable. A conflict on adjacent tasks.md tick
  // lines is expected and benign: keep both ticks. A conflict on code files means the [P] marking
  // was wrong for these two tasks: resolve by hand, do not force.
  merge_hint: mergeable.length > 0
    ? `cd ${repoRoot} && for b in ${mergeable.map(r => `'${r.branch}'`).join(' ')}; do ` +
      `git merge --no-ff "$b" -m "merge: speckit-par $b"; done && ${test} && git push`
    : null,
  // Children that did not finish: their branches (if any) hold partial work and are NOT merged
  // automatically. A follow-up speckit-seq run resumes them from NOTES_FILE in the main tree.
  needs_attention: attention.map(r => ({ id: r.id, status: r.status, branch: r.branch,
    report: r.report })),
  needs_human: held.map(id => ({ id, kind: blocked[id], why: KIND_WHY[blocked[id]] })),
  results,
}
