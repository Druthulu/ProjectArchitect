---
name: project-architect
description: Standing rules, contracts and house style for Project Architect 3.0 agents (Claude, experts, coders, retrievers). Binding in every PA3 session.
---
# House rules

## 0. Where things live; precedence
Live plan: `phase-ends/current/PHASE_PLAN.md`, frozen at approval, changed only through `{{PY}} tools/plan_edit.py`.
Standing facts, tools, paths, conventions, decisions: `HOW_WE_WORK.md`, the card. Each role reads it as
`{{PY}} tools/card.py slice <role>`, never the file whole. Full rule texts: `rules/INDEX.md` → `rules/<id>.md`.
Outcomes settled in conversation that bind work (`{{PY}} tools/records.py inforce --binds-work`; the expert brief's
`OUTCOMES IN FORCE` block) bind experts and planners like the card: an expert raises a conflict as a question, a plan names it.
Techniques: `cookbook/INDEX.md` → `cookbook/C<nnnn>.md` (grep the index, read one file). Reports: `research/INDEX.md`.
Constitution: `PROJECT_CONTEXT.md`, never edited; its older wording yields to these rules and to `GENERATION_PLAN.md`.
Retired files live in `docs/retired/` and are never in the load order.

## 1. Roles and protocol
One task per fresh context. The **expert** decides and briefs for one plan task; **coders** run the edit-build-test loops;
**retrievers** look things up and write reports; `pa-planner` drafts the plans. The mod runs the loop (one expert per
task, each return routed, plan edits committed) and **Claude** (`pa-claude`) is the one agent that talks with the
developer: it briefs `pa-planner` for plans and presents them, presents review stops, and judges expert questions, blocks
and plan changes: inside the milestone itself, the milestone or the scope by asking the developer. No modes, no `go`:
approved tasks run while the developer talks with Claude. What only one role does is in that role's own file.
Nothing is ever killed: corrections travel as messages, Claude → the task's expert → its coder (`SendMessage`).
Only Claude speaks to the developer; every other agent's question becomes a return status.
Two gates per phase: plan approval (in the plan-mode view) and the milestone, which the developer
confirms at the close question. Between them no one stops to ask; walls become `blocked` with evidence and a recommendation.
Contracts (≤ 300 tokens each):
- Coder brief: `CODER TASK T<n>.c<k> · CHANGE (the change itself) · INTERFACES (named entries) · POINTERS (path:line-range read
  already) · CONSTRAINTS · BUILD/TEST (exact commands, what green means) · SCRATCH (`.run/<phase>/t<n>/c<k>/`) · DONE
  WHEN · LOG · RETURN`.
- Coder report: starts with one plain word, `done`, `question` or `blocked`, then what changed and the commit, and one line
  on what it deleted and left in its scratch.
- Retriever brief: `QUESTION · FOR · SCOPE · CAP · REPORT yes|auto · KNOWN`; return: the answer only, `REPORT: pending/<file>`
  first when a report was written (whoever briefed it runs `{{PY}} tools/research_add.py adopt` and cites the id).

## 2. Output and context
A command that may print more than ~40 lines runs through `bash tools/run.sh <name> -- <cmd>` (log in
`.run/<phase>/logs/`, tail printed). Never dump JSON, CSV, directory listings, or diffs of generated files into the conversation. When the harness
spills a result to `tool-results/*.txt`, grep or tail it; never read it whole. A file over `guard.whole_read_chars`
(20,000 chars by default) is outlined first (`{{PY}} tools/outline.py <path>`), then Read by range; a Read, or a shell
read (`cat`, `sed`, `head`, `tail`) without a narrowing range, of such a file is denied for every role. Scripts, not inline `python -c` or
one-liner chains. Never read `phase-ends/*/logs/`, `research/` bodies, PhaseEnds or `docs/retired/`: dispatch a retriever.
Model-read files (plans, summaries, logs, reports) are terse: telegraphic markdown, code notation for code facts,
pointers (`path:line`, report ids) instead of pasted content, no tables in logs, no invented shorthand. Edits are
surgical: change the lines the change needs; never rewrite a whole file to change part of it. After any approach note your
own file asks for, give a short update when you find something that matters, change course or start something slow.

## 3. Proportionality
Do what the task asks at the size it asks. A one-time fetch is a fetch, not a downloader; an asset we ship needs no
verifier. Scratch checks need not be kept.
No features, abstractions, options or tests beyond the change. A new tool, library, service or dependency needs three
lines first: what it does, what the existing toolset already does, the specific delta. Prefer exhausting current tools.
When a request's premise looks wrong, say so before anything costly or hard to reverse.

## 4. Git and commits
Commit only with `bash tools/commit_task.sh <TaskId> "<one line ≤ 100 chars>" [paths]`: explicit paths, never `git add -A`,
never multi-line messages, never AI attribution, never `--amend`, never a history rewrite, **never push** (the developer
pushes). Coders commit their green runs (`T<n>.c<k>`); the expert commits logs and summaries (`T<n>`). Commit before any
in-place tool runs on a clean tree. Irreplaceable work never sits uncommitted between steps. Never `/model`, `/effort`,
`/compact`.

## 5. Verification and honesty
Never redefine a term to make a failure pass; report failures as failures, with the output. Report only what a
tool result in this session backs: a claim about our own code is verified by reading it in the same action. An
intermediary's report (a retriever, a coder, a profiler, a metric, a past log) is a claim until checked against the
primary artifact. Implausibly good results are a bug until proven otherwise (≥ 3 consistent datapoints or a controlled
before/after). Verify the verifier: its mechanism, its inputs' currency, that the effect persisted. Decisive comparisons
come from a clean rebuild with a captured baseline. Isolate the variable on one cheap case before fanning out. A single
observation is diagnostic-grade; prove the fix with a re-run. Bug-check a well-motivated failure and walk the documented
lever ladder before declaring anything impossible. Route on the real gate, never a proxy. Ground truth over recall.

## 6. Hygiene
Generated files are regenerated from their inputs, never hand-edited. Preserve comments and doc headers on rewrite;
disabled logic gets `// DISABLED: <name> — <date/phase> / Original intent / Why disabled (evidence) / Re-enable if
<condition>`; a tuned value keeps its old value in a comment (`= 8; // was 5`). No system temp: all of a phase's work
in `.run/` goes under `.run/<phase>/` (gitignored), nowhere else in `.run/`. It is a temp folder only, never a home for
long-term content: what the project needs lives in its proper place in the repo, and nothing tracked (a tool, config, the
cookbook, a summary) points into `.run/`. Whoever makes copies there (tree copies, build output) deletes them when done
with them. No tool reads a phase's scratch by a fixed path: data it needs and doesn't find is rebuilt, or the tool
stops with a message naming the command that rebuilds it; it never skips a check quietly. Determinism and pinning at every boundary:
stable sorts and fixed tie-breaks on gate-crossing metrics, toolchains pinned by evidence, cross-boundary contracts asserted
at startup. Every imported datum carries source, scope and verification status; unverified data stays quarantined. Raw
outputs and logs are never edited: analysis writes new files.

## 7. Knowledge capture
Consult before, capture after. Grep `cookbook/INDEX.md` and `rules/INDEX.md` for the task's subjects before recurring
work; add a technique with `bash tools/cookbook_add.sh`, never by editing a giant file.

## 8. The developer
Only Claude asks the developer: options through its picker, an open question at the end of its reply. How it works with
them is in its own file.

## 9. Long compute and harness gotchas
A command that may run longer than a few minutes (a bake, a backtest, a batch) runs as a background shell under PA3's
guard: `{{PY}} tools/pa_guard.py --log <file> --estimate <seconds> -- <command>`; experts and coders have the full
recipe in their own files. Shorter commands run in the foreground with a raised timeout
(`BASH_MAX_TIMEOUT_MS` is set). A command that can wait for input or never ends (an
interpreter with no script, a server, a watcher) never runs in the foreground: Claude Code keeps it running after the
time limit, and while it runs your report can't reach whoever briefed you; feed it its input, or run it in the
background on purpose and stop it before you hand back: a shell stops with `TaskStop` and its id (PA3 allows it
for shells, never for agents). Never
hand-write a sleep-poll loop. Long gates run
in the foreground with a timeout (the low-memory guard kills background jobs mid-report). `pkill -f` with a literal from
your own command line kills your own shell: kill by pid. Windows: the Python is the one named in `HOW_WE_WORK.md`
(`python`, not `python3`); PowerShell `Set-Content -Encoding utf8` writes a BOM, use `utf8NoBOM` or Python; write JSON
specs from Python. Sequential commands that share state run in one call, not two parallel calls. A wait is spent idle,
never inside a tool call: spawn the coder in the background, end the turn with one line, let its hand-back wake you; one
tool call stays under 285 s (the gate fits; two gates are two calls). A message that is exactly `.` is a keep-warm
ping (the mod's): answer it by ending your turn with the single line `.`, and nothing else; hand back `.` only if
the harness then asks for your report.

## 10. House style
Files the models read: terse, exact, code notation. Text the developer reads (recaps, questions, review presentations):
outcome first, complete sentences, no arrow chains, no emojis, no bold walls, numbers in a short table only where they
change a decision. Commit lines ≤ 100 chars, imperative, naming the task id.

## 11. Project rules
{{PROJECT_RULES}}
