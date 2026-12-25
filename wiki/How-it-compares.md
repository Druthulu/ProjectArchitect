# How it compares

OpenSpec is the go-to for planning with specs. Matt Pocock's skills and Superpowers are the go-to ways to work with
coding agents. Project Architect overlaps with all three, but it is a different kind of thing: a runtime whose
orchestrator is code, not a model. It enforces the process with Claude Code's hooks and its mod, with zero ceremony:
you open a bare `claude` and talk.

This page is the long version of the comparison in the README. Facts about other tools were read on 2026-12-09
unless a source gives another date, and star counts come from GitHub's API that day. A figure we could read only
second-hand is marked "as reported".

## At a glance

✅ marks the strongest in each row.

| | **Project Architect** | **OpenSpec** | **Matt Pocock's skills** | **Superpowers** |
|---|---|---|---|---|
| The orchestrator | ✅ **Code (the mod), no model** | You and your session's model | Your session's model | Your session's model |
| How you drive it | ✅ **You talk; the mod runs the approved plan. No commands, no ceremony** | You run each stage: propose, apply, archive | You run each stage: `/grill-me`, `/to-spec`, `/to-tickets`, `/implement` | Its skills trigger as you work |
| What enforces the process | ✅ **Hooks and the mod: frozen plan, holds, no push, no compaction** | Instructions to the model | Instructions to the model | Instructions to the model (mandatory skills) |
| Planning a long project | ✅ **A roadmap of phases, then a plan per phase, each approved by you** | One change at a time | An interview, a spec, then tickets in your tracker | A design, then a plan of bite-sized tasks |
| Specifying each change | A plan per phase with a "done when" per task | ✅ **A proposal, a design and spec changes with scenarios, archived by date** | A spec per feature | A design doc per feature |
| Who does the work | ✅ **A fresh expert per task, its coders, retrievers on Haiku** | Your session | Your session; subagents for implementing a spec and for review | A fresh subagent per task |
| The conversation you talk in | ✅ **Runs no model; never fills. Nothing to compact or clear** | Your ordinary session; clear it before implementing | Your ordinary session | Your ordinary session |
| Long projects | ✅ **Fresh agents reseeded from the journal; resumes after usage limits and restarts. No handoff to write, no ceremony** | Specs on disk let a cleared session pick up | `/handoff` writes a note for a fresh session | Plans on disk |
| Cost | ✅ **A ledger per request, task and phase; pace against your windows, live on the statusline. Nothing to run** | Not tracked | Not tracked | Not tracked |
| Checking the work | A "done when" per task, green tests before commits, your review and your yes | A verify step | Test-first, then a code review | ✅ **Test-first, plus a spec review and a quality review on every task** |
| Getting started | Two install commands, then a full runtime | A CLI and a few commands | ✅ **A few small skills; adopt one at a time** | One plugin |
| Updates | ✅ **Every release, hotfixes included, installs itself while you work and reloads without a Claude Code restart. Signed, hash-checked, VirusTotal-scanned** | npm or a script | Plugin marketplace | Plugin marketplace |
| Runs on | Claude Code, in a terminal | ✅ **30+ coding assistants** | Claude Code, Codex, Copilot, Gemini CLI | 16 coding agents |

## OpenSpec

[Fission-AI/OpenSpec](https://github.com/Fission-AI/OpenSpec): 76,787 stars on 2026-12-09, started 2025-08-05.

**What it is.** Spec-driven development: you agree on what to build before any code is written. A change goes
through four stages, each a skill you invoke or ask for in plain words
([README](https://github.com/Fission-AI/OpenSpec), 2026-12-09):
1. `/openspec-explore` thinks the change through with you and reads your code.
2. `/openspec-propose` writes the change.
3. `/openspec-apply-change` builds it.
4. `/openspec-archive-change` merges it into the specs.

An expanded profile adds more steps, such as `openspec-verify-change`.

**What it keeps on disk** ([concepts](https://github.com/Fission-AI/OpenSpec/blob/main/docs/concepts.md),
2026-12-09):
- `openspec/specs/`: how the system works now, as requirements, each with WHEN/THEN scenarios.
- One folder per change: a proposal, a design, tasks and delta specs (what the change adds, modifies or removes).
- At the archive, the deltas merge into the main specs and the folder moves to `openspec/changes/archive/`, under
  its date.

**Session and context.** OpenSpec runs in your ordinary session. It has no subagent design and makes no
token-saving claim. Its context advice is one line: "Clear your context before starting implementation and maintain
good context hygiene throughout your session" ([README](https://github.com/Fission-AI/OpenSpec), 2026-12-09). The
specs on disk are what let a cleared session pick up.

**Where OpenSpec is stronger.**
- **A statement of intended behaviour.** Code shows what a system does, never whether that is a bug. OpenSpec keeps
  what the system is meant to do, refreshed at each archive. Project Architect keeps decisions and outcomes instead,
  in the journal's records, and reads behaviour from the code. It saves the spec's upkeep and gives up the artifact.
  The records have an upkeep of their own: Claude files them, and replaces or retires them when they change.
- **Scenarios that last.** They outlive the change and can become tests. A Project Architect task's "done when"
  lives and ends with its task.
- **Teams.** Changes sit in separate folders, and "Multiple changes can exist simultaneously without conflicting"
  ([concepts](https://github.com/Fission-AI/OpenSpec/blob/main/docs/concepts.md), 2026-12-09). People review a
  change folder in a pull request. Project Architect is built for one developer.
- **Reach and size.** It works with 30+ coding assistants, and it is a CLI and a few skills.

**Where Project Architect is stronger.**
- **Nothing to invoke.** You talk, and the mod runs the approved plan. OpenSpec works when you run each stage, and
  each stage is an instruction to the model.
- **Long projects.** A roadmap of phases, then a plan for each phase, each approved by you. OpenSpec takes one change
  at a time.
- **Who does the work.** A fresh expert per task, with coders and retrievers on Haiku. OpenSpec does the work in your
  session.
- **Context.** The conversation you talk in runs no model and never fills. With OpenSpec, clearing it is your job.
- **Cost.** A ledger per request, task and phase. OpenSpec doesn't track cost.

## Matt Pocock's skills

[mattpocock/skills](https://github.com/mattpocock/skills): 343,606 stars on 2026-12-09, started 2026-02-03, and in
Claude Code's official plugin marketplace.

**What it is.** A pack of small skills of two kinds ([README](https://github.com/mattpocock/skills), 2026-12-09).
User-invoked skills orchestrate, and they "are reachable only when you type them". Model-invoked skills, such as
`tdd` and `code-review`, hold the reusable discipline, and the agent can reach for them itself. The main loop:
1. `/grill-me` or `/grill-with-docs`: an interview "until every branch of the design tree is resolved".
2. `/to-spec`: the conversation becomes a spec, published to your issue tracker.
3. `/to-tickets`: the spec becomes tracer-bullet tickets, each declaring what blocks it.
4. `/implement`: builds a spec or its tickets, drives `/tdd` at agreed seams, and closes with `/code-review` before
   committing. `/implement-spec` works a whole spec's tickets as a task graph, with implementer subagents on one
   branch, and then runs `/code-review`.

`/wayfinder` plans work too big for one session as a map of decision tickets. `/handoff` passes a conversation on to
a fresh agent.

**What it keeps on disk.**
- A `GLOSSARY.md` of the project's terms, and ADRs, both updated as the interview goes.
- Specs and tickets live in your issue tracker: GitHub, GitLab, local files or another you describe.
- `/handoff` writes its document to a temporary folder
  ([handoff skill](https://github.com/mattpocock/skills/blob/main/skills/productivity/handoff/SKILL.md), 2026-12-09).

**Session and context.** You work in your ordinary session.
- Pocock's framing is the "smart zone" and the "dumb zone": a model works worse as its context fills
  ([Pragmatic Engineer interview](https://newsletter.pragmaticengineer.com/p/ai-skills-with-matt-pocock), 2026-09-17).
- He prefers clearing a session to compacting it, and the threshold he names is about 100k to 150k tokens (as
  reported, [Sean Weldon](https://www.sean-weldon.com/blog/2026-04-27-workflow-for-ai-coding-matt-pocock),
  2026-04-27).
- Subagents keep some work out of your session: `/implement-spec`'s implementers, and `code-review`'s two axes, run
  "as parallel sub-agents so neither pollutes the other".
- Nothing else keeps the session lean. Clearing it and writing a handoff are yours to do. The motive is quality, and
  the pack makes no measured token-saving claim.

**Where Pocock's skills are stronger.**
- **The front end of a plan.** The interview is an explicit step that removes ambiguity before anything is planned.
  Project Architect leaves that to your conversation with Claude and the planner's research.
- **Test discipline.** `/tdd` builds one vertical slice at a time, red-green-refactor. `/code-review` then checks
  the coding standards and the spec in two separate subagents, once, when an implementation closes.
- **A shared glossary,** which Pocock says makes the agent spend fewer tokens on thinking. He gives no figure.
- **Size and reach.** Skills you can read in an afternoon and adopt one at a time, on Claude Code, Codex, Copilot
  and Gemini CLI.

**Where Project Architect is stronger.**
- **Nothing to remember.** In Pocock's pack a stage happens when you type it. Project Architect's gates hold because
  the runtime holds them.
- **The session never fills,** so there is no handoff to write and no moment to clear.
- **Who does the work.** Each task runs in a fresh expert's context, not in the session you talk in.
- **Long projects.** A roadmap of phases, and the work picks itself up after a usage limit or a restart.
- **Cost.** Tracked per request, task and phase. Pocock's skills don't track it.

## Superpowers

[obra/superpowers](https://github.com/obra/superpowers): 335,466 stars on 2026-12-09, released in October 2025.
Version 7.0 came with its first anniversary ([blog](https://blog.fsck.com/2026/10/09/what-a-year/), 2026-10-09).

**What it is.** Skills that trigger by themselves as you work ([README](https://github.com/obra/superpowers),
2026-12-09):
1. **Brainstorming.** Before any code, it asks what you're really trying to do, and shows the design in chunks short
   enough to read.
2. **A plan.** Once you sign off, it writes bite-sized tasks for "an enthusiastic junior engineer with poor taste, no
   judgement, no project context", with red/green TDD, YAGNI and DRY.
3. **Subagent-driven development** in a git worktree: "a fresh implementer subagent per task, a task review (spec
   compliance + code quality) after each, and a broad whole-branch review at the end"
   ([skill](https://github.com/obra/superpowers/blob/main/skills/subagent-driven-development/SKILL.md), 2026-12-09).

It is "not uncommon for your agent to work autonomously for a couple hours at a time". Once a plan runs, the
controller doesn't check in between tasks. It settles conflicts and ambiguities itself and records each one as a
ruling. It stops for four things only: an irreversible or destructive operation, a security-sensitive action, a side
effect outside the worktree (a merge, a push to a shared branch, a publish), and a plan too broken to follow.

**What it keeps on disk** ([skills](https://github.com/obra/superpowers/tree/main/skills), 2026-12-09):
- designs in `docs/superpowers/specs/`, dated and committed;
- plans in `docs/superpowers/plans/`, dated;
- one git-ignored workspace per plan under `.superpowers/sdd/`: a progress ledger, briefs, reports and review
  packages, deleted when the final review is clean.

**Session and context.**
- Your ordinary session is the controller. It dispatches each implementer and reviewer, and they "never inherit your
  session's context or history". That keeps the session for coordination, but it still grows.
- The skill plans for compaction: "Conversation memory does not survive compaction", so it keeps its progress in the
  ledger, its "recovery map".
- Its one hook runs at session start and injects the skills' bootstrap text. No hook blocks a tool call
  ([hooks.json](https://github.com/obra/superpowers/blob/main/hooks/hooks.json), 2026-12-09).
- The skill names its own price: it "costs a fresh context per task and per review".

**Where Superpowers is stronger.**
- **Checking the work.** A reviewer from outside the work checks every task against the spec and for quality, and a
  whole-branch review follows. In Project Architect, what agents do inside a task (tests green before a commit, the
  task's "done when") is instruction, checked at your review. No automated reviewer sits between the coder and your
  yes.
- **Test-first by default.**
- **Reach.** One plugin, on 16 coding agents.

**Where Project Architect is stronger.**
- **The orchestrator.** It is code, not your session's model, so no model spends tokens on bookkeeping every turn,
  and the session you talk in never fills.
- **Enforcement.** Superpowers' mandatory skills are still instructions a model can skip. Project Architect's frozen
  plan, holds, push denial and compaction refusal are hooks and the mod.
- **Your decisions.** Superpowers decides plan conflicts itself, by design: in its words, a session parked on a
  question "costs their whole day". Project Architect holds the work at the decisions that are yours, and a task
  that hits a wall comes back with its evidence and a recommendation.
- **Long projects.** A roadmap of phases. Work resumes after usage limits and restarts, and fresh agents are reseeded
  from the journal.
- **Cost.** Tracked live. Superpowers doesn't track it.

## Others, briefly

- **GSD Core** ([open-gsd/gsd-core](https://github.com/open-gsd/gsd-core), 12,153 stars on 2026-12-09), the
  successor to "Get Shit Done", is the closest public relative of Project Architect's shape. Each phase runs discuss,
  plan, execute, verify and ship. Heavy work runs "in fresh-context subagents while keeping your main session lean",
  and each executor starts with a clean 200k-token context ([README](https://github.com/open-gsd/gsd-core),
  2026-12-09).
  - It has attended and unattended modes: `interactive`, or `yolo`, which "auto-approves decisions", and
    `/gsd-autonomous` to "Run all remaining phases"
    ([configuration](https://github.com/open-gsd/gsd-core/blob/main/docs/CONFIGURATION.md),
    [commands](https://github.com/open-gsd/gsd-core/blob/main/docs/COMMANDS.md), 2026-12-09).
  - It sets a model tier per agent: "All 36 shipped agents have explicit per-profile tier assignments".
  - Its orchestrators are skills that run at the top level of your session, on Claude Code and many other
    runtimes.
- **GitHub Spec Kit** ([github/spec-kit](https://github.com/github/spec-kit), 154,812 stars on 2026-12-09). A
  constitution once per project, then specify, plan, tasks, implement, and converge until it reports `Converged`
  ([README](https://github.com/github/spec-kit), 2026-12-09). Its documents are thorough: one trial counted 2,577
  lines of markdown for 689 lines of code
  ([Scott Logic](https://blog.scottlogic.com/2025/11/26/putting-spec-kit-through-its-paces-radical-idea-or-reinvented-waterfall.html),
  2025-11-26).
- **BMAD Method** ([bmad-code-org/BMAD-METHOD](https://github.com/bmad-code-org/BMAD-METHOD), 56,429 stars on
  2026-12-09). A BMad agent acts as chief of staff over named specialist agents: Mary clarifies; John, Sally and
  Winston plan and design; Sofia slices; Amelia builds and verifies. Small changes take the Fast Lane straight to
  Amelia, the rest go Full Depth ([README](https://github.com/bmad-code-org/BMAD-METHOD), 2026-12-09).
- **Kiro** (AWS). A spec-driven agent harness across an IDE, VS Code, a CLI, the web and mobile. Its specs are
  `requirements.md`, `design.md` and `tasks.md`, alongside steering files. Autopilot mode runs on; Supervised mode
  "pauses for your approval after each turn that contains file edits"
  ([docs](https://kiro.dev/docs/), [modes](https://kiro.dev/docs/ide/chat/autopilot/), 2026-12-09).
- **Claude Code's own agent teams and workflows.** These are the floor every Claude Code method stands on, Project
  Architect included.
  - In an agent team, "One session acts as the team lead", and each teammate has its own context window. Teams are
    experimental and off by default ([agent teams](https://code.claude.com/docs/en/agent-teams), 2026-12-09). They
    use "approximately 7x more tokens than standard sessions when teammates run in plan mode"
    ([costs](https://code.claude.com/docs/en/costs), 2026-12-09).
  - A dynamic workflow runs many agents with no input from you mid-run. It pauses only for permission prompts and
    a usage-limit wait ([workflows](https://code.claude.com/docs/en/workflows), 2026-12-09).
  - Plan mode, auto mode and `/goal` cover attended and unattended runs
    ([goal](https://code.claude.com/docs/en/goal), 2026-12-09).

## The token savers

Caveman, Ponytail, rtk and Headroom are popular ways to cut Claude Code's bill. Each shrinks one slice of it, and
each independent test found a fraction of the tool's own claim.

| | What it shrinks | Its claim | Independent result |
|---|---|---|---|
| [Caveman](https://github.com/JuliusBrussee/caveman), 125,834 stars | Claude's replies (output tokens): terse prose, with code, commands and errors kept word for word. Since v5 a local proxy also trims tool output | about 65% fewer output tokens, early on (as reported, [TechTimes](https://www.techtimes.com/articles/320756/20260716/jetbrains-tests-caveman-token-skill-86-real-tasks-savings-hit-9-not-65.htm), 2026-07-16) | about 8.5% fewer output tokens, about 10% lower cost per task, no measurable loss of quality ([JetBrains test, as reported](https://www.techtimes.com/articles/320756/20260716/jetbrains-tests-caveman-token-skill-86-real-tasks-savings-hit-9-not-65.htm), July 2026). 0.4% of spend in a replay of 500 real sessions ([codepointer](https://codepointer.dev/p/cutting-llm-token-costs-with-rtk), 2026-06-18) |
| [Ponytail](https://github.com/DietrichGebert/ponytail), 207,857 stars | the code Claude writes: a ladder of questions, starting with whether the code needs to exist | 53% less code, 45% fewer tokens, 26% lower cost, on the author's benchmark with Bash turned off ([README](https://github.com/DietrichGebert/ponytail), read 2026-12-09; [method](https://github.com/DietrichGebert/ponytail/blob/main/benchmarks/results/2026-10-07-agentic.md), 2026-10-07) | 15% fewer lines, 10.3% lower cost ([JetBrains test, as reported](https://capitalandcompute.net/md/does-ponytail-cut-claude-code-costs.md), July 2026) |
| [rtk](https://github.com/rtk-ai/rtk), 89,314 stars | command output: a Bash hook swaps in filtered commands. Claude Code's own Read, Grep and Glob tools bypass it | 60–90% less output on common commands. Its README adds that "a cut in command output is not a cut in total cost" | median session cost 7.6% higher at low effort ([JetBrains test, as reported](https://www.techtimes.com/articles/321223/20260721/rtk-raises-claude-code-costs-low-effort-jetbrains-benchmark-debunks-6090-claim.htm), 2026-07-21). 0.5% of spend in the replay |
| [Headroom](https://github.com/headroomlabs-ai/headroom), 81,802 stars | tool output, logs and files, compressed by type in a local proxy | 20% fewer tokens for coding agents | 2.8% of spend in the replay, because its cuts land on cheap cache reads ([codepointer](https://codepointer.dev/p/cutting-llm-token-costs-with-rtk), 2026-06-18) |

Star counts are from 2026-12-09. The same replay stacked rtk, Headroom and Caveman and found 3.7% of spend. Caveman's
own README now says `/caveman` beats a one-line "Answer concisely." by only about 3% at the median
([README](https://github.com/JuliusBrussee/caveman), 2026-12-09).

### Where the tokens go

| Breakdown | Date | Sample | Cache reads | Cache writes | Output |
|---|---|---|---|---|---|
| Claude Code's `/usage` example, our arithmetic ([docs](https://code.claude.com/docs/en/costs)) | read 2026-12-09 | 1 session, $0.55 | 51% | 34% | 14% |
| The same tokens at Opus 5.5 prices | read 2026-12-09 | the same | 34% | 46% | 19% |
| [wartzarbee, 66 sessions](https://dev.to/wartzarbee/where-your-claude-code-bill-actually-goes-i-measured-66-of-my-own-sessions-471e) | 2026-05-29 (year inferred) | 4,339 turns, $2,650.90 | 60% | 25% | 15% |
| [wartzarbee, one long session](https://dev.to/wartzarbee/i-ran-a-single-claude-code-session-for-1270-turns-it-cost-1278-heres-the-breakdown-554c) | 2026-05-31 (year inferred) | 1,270 turns, $1,278 | 66% | 20% | 14% |
| [codepointer replay](https://codepointer.dev/p/cutting-llm-token-costs-with-rtk), Opus 4.8 prices | 2026-06-18 | 500 sessions, $926.31 | not given | 42% | 29% |
| bfm-decomp under Project Architect ([Real-life numbers](Real-life-numbers)) | Sep 29 – Dec 7, 2026 | 61,388 requests, $2,797 | 51.4% | 28.9% | 19.7% |

Output is 14–29% of a Claude Code bill in every dated breakdown we found. On bfm-decomp under Project Architect it
was 19.7% of the cost and under 1% of the tokens (0.39%). Cache reads were 97.6% of the tokens.

So an output compressor can touch a fifth of a bill like that at most: a tool that cuts output by a tenth cuts the
bill by about 2%. Opus 5.5's cheap cache reads (a twentieth of its input price) make output's share larger, not
smaller ([pricing](https://platform.claude.com/docs/en/about-claude/pricing), 2026-12-09).

Project Architect targets the other side: the context every request carries. It keeps the conversation you talk in
free of a model, starts each task in a fresh context, sends long reading to retrievers on Haiku, and seeds a fresh
Claude from the journal instead of compacting. The two approaches aren't rivals; they work on different slices.

## The costs of this design, honestly

- **Each fresh agent pays its own cache write.** A subagent doesn't read its parent's cache. It writes its own, at
  1.25 times the input price for a 5-minute cache or twice it for a 1-hour one
  ([prompt caching](https://code.claude.com/docs/en/prompt-caching),
  [pricing](https://platform.claude.com/docs/en/about-claude/pricing), 2026-12-09). Project Architect starts a fresh
  expert per task and a fresh coder per brief, so it pays that write each time. On bfm-decomp, cache writes rose from
  22% of the cost to 29%.
- **Multi-agent systems use many more tokens.** Anthropic measured about 4 times the tokens of a chat for one agent,
  and about 15 times for a multi-agent system
  ([Anthropic](https://www.anthropic.com/engineering/multi-agent-research-system), 2025-06-13). Claude Code's agent
  teams use about 7 times a standard session ([costs](https://code.claude.com/docs/en/costs), 2026-12-09). Project
  Architect runs one task at a time with one writer chain, but every expert, coder and retriever still carries a
  context of its own.
- **Warming pings can lose money.** In one gateway vendor's 30 days of production traffic, keep-alive pings cut net
  cost 8–9% overall, but cost more than they saved in 43–52% of long sessions. A blanket 1-hour cache made 87–89% of
  sessions pay more ([Requesty](https://requesty.ai/blog/claude-5-minute-prompt-cache), 2026-12-01). That is why
  Project Architect budgets its pings per role, from how long its own agents' waits actually lasted, and stops
  warming a large Claude early ([Warming](Warming)). Warming itself isn't new: Aider pings to keep its cache warm
  ([Aider](https://aider.chat/docs/usage/caching.html), read 2026-12-09), and small Claude Code plugins warm the main
  session ([one example](https://github.com/yujiachen-y/claude-code-cache-keepalive), 2026-04-14). We found no
  other tool that warms subagents.
- **It runs only in Claude Code, in a terminal, for one developer per project.**
  - Its enforcement rests on Claude Code's hooks and mods, so it can't come to other assistants. A session in the
    Claude desktop app, or a second window on the same project, does nothing.
  - Several developers in one repository is untested: the one live plan and the per-day journal files would
    conflict.
  - It follows Claude Code's internals, so a Claude Code release can break something, and Project Architect has to
    follow it.
- **Nobody has measured it against another workflow.** The bfm-decomp figures compare Project Architect with its own
  previous generation ([Real-life numbers](Real-life-numbers)). No one has run it against GSD Core, Superpowers or
  plain Claude Code on the same work, and the savings on the statusline are modeled
  ([Statusline and savings](Statusline-and-savings)).

## Where each one is the better fit

- You want one method across many coding assistants: **OpenSpec** or **Superpowers**.
- You want a spec of the whole system that people review in pull requests: **OpenSpec**.
- You want test-first coding and an independent reviewer on every task by default: **Superpowers**.
- You want a few small skills you can read in an afternoon and adopt one at a time: **Matt Pocock's skills**.

**You run long projects in Claude Code and want the process enforced, the context kept small and the cost visible,
without typing a single command: that's Project Architect.**

## Sources

Star counts and repository dates: GitHub's API, 2026-12-09.

**The methods**
- OpenSpec: [README](https://github.com/Fission-AI/OpenSpec) and
  [concepts](https://github.com/Fission-AI/OpenSpec/blob/main/docs/concepts.md), read 2026-12-09.
- Matt Pocock's skills: [README](https://github.com/mattpocock/skills) and the
  [handoff skill](https://github.com/mattpocock/skills/blob/main/skills/productivity/handoff/SKILL.md), read
  2026-12-09; [Pragmatic Engineer interview](https://newsletter.pragmaticengineer.com/p/ai-skills-with-matt-pocock),
  2026-09-17; [Sean Weldon](https://www.sean-weldon.com/blog/2026-04-27-workflow-for-ai-coding-matt-pocock),
  2026-04-27 (secondary).
- Superpowers: [README](https://github.com/obra/superpowers),
  [subagent-driven development](https://github.com/obra/superpowers/blob/main/skills/subagent-driven-development/SKILL.md),
  [writing plans](https://github.com/obra/superpowers/blob/main/skills/writing-plans/SKILL.md),
  [brainstorming](https://github.com/obra/superpowers/blob/main/skills/brainstorming/SKILL.md) and
  [hooks.json](https://github.com/obra/superpowers/blob/main/hooks/hooks.json), read 2026-12-09;
  ["what a year"](https://blog.fsck.com/2026/10/09/what-a-year/), 2026-10-09.
- GSD Core: [README](https://github.com/open-gsd/gsd-core),
  [configuration](https://github.com/open-gsd/gsd-core/blob/main/docs/CONFIGURATION.md) and
  [commands](https://github.com/open-gsd/gsd-core/blob/main/docs/COMMANDS.md), read 2026-12-09.
- Spec Kit: [README](https://github.com/github/spec-kit), read 2026-12-09;
  [Scott Logic](https://blog.scottlogic.com/2025/11/26/putting-spec-kit-through-its-paces-radical-idea-or-reinvented-waterfall.html),
  2025-11-26.
- BMAD Method: [README](https://github.com/bmad-code-org/BMAD-METHOD), read 2026-12-09.
- Kiro: [docs](https://kiro.dev/docs/) and [Autopilot and Supervised modes](https://kiro.dev/docs/ide/chat/autopilot/),
  read 2026-12-09.
- Claude Code: [agent teams](https://code.claude.com/docs/en/agent-teams),
  [workflows](https://code.claude.com/docs/en/workflows), [goal](https://code.claude.com/docs/en/goal),
  [costs](https://code.claude.com/docs/en/costs) and [prompt caching](https://code.claude.com/docs/en/prompt-caching),
  read 2026-12-09.

**Tokens and caching**
- Anthropic: [pricing](https://platform.claude.com/docs/en/about-claude/pricing), read 2026-12-09;
  [How we built our multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system),
  2025-06-13.
- Caveman: [README](https://github.com/JuliusBrussee/caveman) (v5.1.0, 2026-11-30), read 2026-12-09; the JetBrains
  test as reported by
  [TechTimes](https://www.techtimes.com/articles/320756/20260716/jetbrains-tests-caveman-token-skill-86-real-tasks-savings-hit-9-not-65.htm),
  2026-07-16. JetBrains' own post could not be opened.
- Ponytail: [README](https://github.com/DietrichGebert/ponytail), read 2026-12-09;
  [the author's benchmark](https://github.com/DietrichGebert/ponytail/blob/main/benchmarks/results/2026-10-07-agentic.md),
  2026-10-07; the JetBrains test as reported by
  [Capital and Compute](https://capitalandcompute.net/md/does-ponytail-cut-claude-code-costs.md), 2026-10-27,
  updated 2026-12-09.
- rtk: [README](https://github.com/rtk-ai/rtk), read 2026-12-09; the JetBrains test as reported by
  [TechTimes](https://www.techtimes.com/articles/321223/20260721/rtk-raises-claude-code-costs-low-effort-jetbrains-benchmark-debunks-6090-claim.htm),
  2026-07-21.
- Headroom: [README](https://github.com/headroomlabs-ai/headroom), read 2026-12-09.
- The 500-session replay: [codepointer](https://codepointer.dev/p/cutting-llm-token-costs-with-rtk), 2026-06-18.
- Bill breakdowns:
  [66 sessions](https://dev.to/wartzarbee/where-your-claude-code-bill-actually-goes-i-measured-66-of-my-own-sessions-471e),
  2026-05-29, and
  [one 1,270-turn session](https://dev.to/wartzarbee/i-ran-a-single-claude-code-session-for-1270-turns-it-cost-1278-heres-the-breakdown-554c),
  2026-05-31 (years inferred).
- Warming: [Requesty](https://requesty.ai/blog/claude-5-minute-prompt-cache), 2026-12-01;
  [Aider](https://aider.chat/docs/usage/caching.html), read 2026-12-09;
  [claude-code-cache-keepalive](https://github.com/yujiachen-y/claude-code-cache-keepalive), 2026-04-14.
