# How it works

## The roles in one picture

```mermaid
flowchart LR
    you((You))
    claude["Claude<br/>pa-claude"]
    mod["the mod<br/>runs the loop"]
    planner["planner"]
    thinkers["thinkers"]
    expert["expert<br/>one per task"]
    coder["coder"]
    retrievers["retrievers"]
    ledger[("hooks and<br/>usage ledger")]

    you <--> claude
    claude --> planner
    claude --> thinkers
    claude --> retrievers
    claude --> coder
    planner --> retrievers
    mod --> expert
    expert --> coder
    expert --> retrievers
    coder --> retrievers
    ledger -. statusline .-> you
```

You talk with one agent, Claude. A planner agent drafts each plan and Claude presents it to you; after you approve
it, the mod runs one expert per task, each in a fresh context, while you keep talking with Claude (the running task
goes on, and the next one waits until you're done). The expert briefs coders, who
edit, build, test and commit, and retrievers, who look things up and return only the answer. Every change an expert
wants to make to the plan goes to Claude, who settles what stays inside the milestone and asks you about the rest. A
task that needs your eyes pauses, and Claude turns its results into numbered decisions for you. Hooks record every
request in a local usage ledger, and the statusline shows it.

**Between two tasks, Claude reviews the finished one** (since 3.40.0). It gets the expert's closing report, and the next
task can't start until the review is finished; no time limit skips it, and a restart doesn't either. Claude goes through
everything the report recommends or leaves open and puts each item where it belongs:

| What the report says | What Claude does |
|---|---|
| Extra work this phase needs and no task covers | Adds a task, in the right order |
| Extra work that belongs to a waiting task | Adds a note to that task; its expert gets the note when it starts |
| Useful work outside this phase's goal | Puts it in the inbox for a later phase, whose planner must deal with it |
| Already done, already planned or not worth doing | Changes nothing, and writes down why |

You see one line per task, such as `T28 reviewed: T30 split into three`. On `autopilot` Claude decides by itself; in `coop`
it tells you what it recommends and waits for your answer. When the whole approach must change, a planner redoes the
open tasks. At the end of the phase, before you close it, Claude lists everything the reviews put off or turned down.

The mod is a Claude Code plugin the machine install registers in your user settings, so a bare `claude` loads it.
It is active only in a repository whose `.claude/pa.json` says `mod: on`, which the project install writes; anywhere
else it does nothing. At a session start the loop picks up where it left off by itself; only a pause you asked for
holds until you release it. Before that, Project Architect's session-start hook checks the mod and repairs a broken
one, and installs a new release under `upgrade: auto` ([Install](Install#when-something-breaks)). If the mod cannot
load, the session is plain Claude Code, which tells you what the hook found.

Claude always sees the card. Every fresh Claude starts with its slice of `HOW_WE_WORK.md`: the project, your
preferences in `## Developer`, the paths, the build and test commands, the conventions and the environment. Every
expert's brief carries the expert slice. When you state a preference, Claude writes it to the card first.

When a project that already had memories gets Project Architect, its first session sorts them once, as the first
step of the [intake](Project-past#the-pa3-intake) (on screen, **PA3 intake**). It starts with your first message, and
until it is done no plan is drafted or started. One agent files each memory by your policy, card first: preferences
to `## Developer`, standing facts to the card's other sections, norms to `rules/`, traps and techniques to the
cookbook, and only what fits none of these stays a memory. Stale items and items that contradict the way Project
Architect works are archived, nothing is deleted, and the line at the end names the archive.

The project's past stays where it is, and Project Architect makes it findable: an index of older documents, a
one-page state of the project when it arrived, a phase history and a list of the docs still in use. A fresh Claude
starts small and looks up the rest ([How Project Architect knows a project's past](Project-past)).

File edits show on screen. When Claude, an expert or a coder edits or creates a file, you see the change the way
Claude Code shows its own: `Updated <path> (+N -M)` or `Created <path> (N lines)`, numbered lines, removed in red and
added in green, in a note marked with the agent's name and color, cut at about 30 lines. A command that changes
files shows them too: up to three files each as its diff, more as one line naming them (`Changed 12 files: a, b, c
and 9 more (+40 -12)`); one run in the background shows none. What an expert or coder says as it works shows in the
same notes, including the line it leaves before it waits on a long command or a helper. The commands themselves,
reads and searches stay hidden. A coder's finish card lists the files its commit changed. On the phone (Remote
Control) you see the same diff.

## An orchestrator with no model

The mod is code, not a model. It runs the plan, starts each task's expert, holds the work at your decisions, keeps
waiting agents warm, and picks the work up again after a usage limit or a restart.

Elsewhere a model holds the orchestrator's seat: the main session in Superpowers, your session in Matt Pocock's
`/implement-spec`, the lead in Claude Code's agent teams. Project Architect's own first 3.x design had one too, a
Sonnet router session, and version 3.24 replaced it with code.

Judgment stays with models. Claude settles plan changes and steers the work, and each expert decides how to do its
task.

## What is enforced, and what is instruction

Claude Code's hooks and the mod enforce these, whatever an agent decides:
- The plan is frozen at approval. A hook denies any edit to `PHASE_PLAN.md` except through `tools/plan_edit.py`,
  which logs every change.
- Holds stop the work at your decisions: a plan to approve, a review, a question, the close, a stop you asked for.
- `git push` is denied in the project's settings, so you push.
- Compaction is refused, by the mod and by a `PreCompact` hook.
- Each agent gets only the tools its file lists; the retrievers and the thinker have no shell at all.
- The read guard: a whole read of a file over the size limit is refused, and the agent gets the file's outline to
  read the part it needs.
- The model ladder: the mod sets each agent's model and effort when it starts, from your subscription tier's preset or
  [your own choice](Ladder).

What agents do inside a task is instruction, checked when you review the work:
- A coder commits only when its tests are green.
- A task's `verify:` command goes into its expert's brief; the mod doesn't run it.
- A task's "done when".
- `review: yes` stops a task for your decisions; the default is no.

## Zero ceremony

You never type a command, invoke a skill or write a handoff. You open a bare `claude` and talk. Claude works out
where the project stands, and plans, holds, handoffs and resumes happen around the conversation. Even switching how
the work runs is a sentence ([Autopilot or coop](#autopilot-or-coop)).

## A phase, from plan to close

```mermaid
flowchart LR
    gen["generation plan<br/>phases and milestones"] --> plan["phase plan<br/>drafted by the planner"]
    plan -->|you approve| tasks["tasks<br/>one expert each"]
    tasks --> check{"close question<br/>anything else?"}
    check -->|your yes| close["PhaseEnd<br/>recap, decisions, audit"]
    check -->|more work| tasks
    close --> plan
```

A phase has two gates: your approval of its plan, and your yes at the close, which confirms the milestone. A command
that checks the milestone can go with it, but no machine check closes the phase. Between the gates nobody stops to
ask; a task that hits a wall comes back blocked with its evidence and a recommendation.

## Autopilot or coop

The `drive` setting says how work runs.

- **`autopilot`**, the default. The tasks run one after another, and the phase ends with Claude's close question;
  your yes closes it, as described above.
- **`coop`**. Talk is the default. Nothing runs while you and Claude talk, however many turns that takes. When the two
  of you lock in the next batch of work, however many tasks that is, Claude adds it to the plan with no approval step
  and it runs on its own. Nothing interrupts a running batch. When it ends everything stops, and Claude brings you the
  results to discuss. A plan paused for many sessions just waits: there are no reminders, no close question and no
  nudge toward the next plan or generation, and the phase closes on your word.

To switch, say so ("let's go coop", "go autopilot"), or set `"drive": "coop"` in `.claude/pa.json`. It takes no
restart: the setting is read at the next task boundary and stays with the project. The statusline shows it at the end
of the [Session line](Statusline-and-savings#line-by-line).

## Why an expert and a coder, not one agent

Would one agent that plans and codes be cheaper? We priced it, by replaying the requests real tasks made as if a single
agent had made them in one growing context.

| Coders the task needed | Expert and coders | One merged agent |
|---|---|---|
| one (61 tasks) | $161 | 24–27% more |
| two (26 tasks) | $174 | 41–66% more |
| 105, one very long task | $689 | 2% more handing over at 200k tokens, 17% more at 300k |

Most requests are the coder's, and every request reads its whole context again. In its own context a coder reads only its
brief and its files; merged, it would carry the expert's reading too. On the long task the merged agent would also have
handed over about 150 times instead of 13, and taken about a quarter longer. A small task skips the coder anyway: two thirds
of one machine's experts did the work alone. This is a model on real requests, not a test: it assumes a merged agent would
need the same number of them.

## One session that never fills up

You open one session and can keep it open for days or weeks. Nothing in it grows without bound:

- **The main session.** It is what you see, not a model's context: the mod answers every turn there itself, and no
  model ever reads it. Each of those answers tells Claude Code the main session holds no model context, so Claude
  Code's context meter stays at one token and never stops the session with "Context limit reached". Each time a task is
  marked done, and when you resume a session, the mod also trims the main session to the last finished task and
  everything after it, so it stays light on screen and on your phone. Nothing is lost: the transcript file keeps every
  row, the journal keeps the record, and each trim is one line in the journal. No model is involved in a trim.
- **Claude.** Your partner runs in its own context. While it waits, the mod keeps its cache warm for a time that
  shrinks as its context grows; after that, a fresh Claude takes your next message
  ([Keeping caches warm](Warming)). What you settled stays in files, and the fresh Claude starts from a seed of
  them capped at 28k tokens, about 60k of context in all. It remembers most of what came before, not every word, and
  looks up the rest:
  - The journal keeps every exchange word for word, and Claude files what came out of the conversation as records.
    Each topic gets your idea in your own words, what Claude confirmed or corrected, the outcomes (a decision and what
    it replaces, a finding with its evidence, an idea parked for later or a discussion still open and where it
    stands) and a one-line headline. Project Architect's own housekeeping is never filed. A later record can replace or retire an
    earlier outcome; nothing is rewritten.
  - Claude files after 15 quiet minutes, and before it is replaced, in a turn you don't see. The main session shows
    one `Filed:` line per topic, so an outcome written down wrong is caught the day it is written
    (`journal.show_filed: false` in `.claude/pa.json` hides it).
  - A fresh Claude starts small: your last exchanges word for word, filed or not, the outcomes of the current phase,
    and the outcomes that change how work is done, however old
    ([what else it starts with](Project-past#what-a-fresh-claude-starts-with)).
  - Every outcome is listed in `.claude-state/journal/TOPICS.md`. Ask "remember what we decided about X?" and Claude
    finds it there and reads the record. However long ago something was settled, it can be found while it holds.
    Talk the records don't hold, Claude has a helper find in the journal itself.
  - The outcomes that change how work is done also reach every expert's brief. A planner checks its plan against
    every outcome in force, and a plan that contradicts one names it and says why.
- **Experts and coders.** Each task starts a fresh expert, and each brief a fresh coder. One that nears 350k tokens of
  context hands off to a fresh one that picks up from its progress notes. A coder still at work when its expert is
  replaced stays the task's: it reports to the new expert, and the task waits for it.

Compaction is refused: `/compact` does nothing in a Project Architect project, and you never need `/clear` or a new
session to keep going.

## The agents

| Role | Agent | Model, effort | What it does |
|---|---|---|---|
| Planner | `pa-planner` | Opus 5.6, high | Drafts each generation and phase plan for Claude, exploring through retrievers, and lints it; Claude presents the draft. It never writes the plan files or talks to you. |
| Thinker | `pa-thinker` | Opus 5.6, max | Claude's second opinion on a hard question; it reads and thinks, and never edits. Asked for the deep-thinker by name, it runs on Fable 5.2 at xhigh. |
| Expert | `pa-expert` | Opus 5.6, medium | Runs one task each in a fresh context: reads the plan, decides, briefs coders and retrievers, writes the task's log and summary. We recommend medium at most: [why](Effort). |
| Coder | `pa-coder` | Opus 5.6, medium | The edit, build and test loop for one briefed change; commits when the tests pass. |
| Retrievers | `retriever-code`, `retriever-digest`, `retriever-web` | Haiku 5.5, medium | Answer one question about the code, a long document or the web, and return only the answer. |
| Auditor | `auditor` | Opus 5.6, medium | Reads a closed phase's audit of what agents carried in their context and proposes tools that would cut it. |
| Memory curator | `memory-curator` | Opus 5.6, medium | At the start of each generation, retires memories, techniques and rules that no longer apply; once per project, runs the [intake](Project-past#the-pa3-intake). |

Claude itself (`pa-claude`) runs on the model and effort you pick with `/model` and `/effort`. The table shows each
agent's own settings; the planner, expert, coder, thinker and auditor rows then follow your subscription tier's preset
([Install](Install#your-subscription-tier-picks-the-models)). The planner, for one, runs at xhigh on Ultra and Max, and at high on Pro.
A task's coder can also be an [external coder](External-coders): the same `pa-coder` on DeepSeek through OpenRouter,
paid from your own key. It is kept to your project, Project Architect's judge decides the commands its rules don't
cover, and a model new to a project runs one coder at a time until a run comes back clean.

## What lives in your repository

- `phase-ends/`: the current phase's plan, task summaries and logs, and one PhaseEnd per closed phase.
- `GENERATION_PLAN.md`: the phases of the current generation with their milestones.
- `HOW_WE_WORK.md`: the card of standing facts each role reads a slice of.
- `rules/` and `cookbook/`: the rules the project keeps and the techniques it learned, one file each, with an index.
- `.claude/`: the agents, the skill, the commands and `pa.json`; `tools/`: the scripts the agents call.
