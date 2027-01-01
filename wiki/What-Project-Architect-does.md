# What Project Architect is and does

Project Architect is two things at once. It is a way to run a long project with Claude Code: a written plan you
approve, work done task by task against it, and a record of everything the project learns. And it is a way to spend
less of your subscription's allowance doing it: each piece of work runs in its own small context, and the
[statusline](Statusline-and-savings) shows what that saved. This page explains the working parts in plain words.
[How it works](How-it-works) shows the roles in a picture, and [A day in the life](A-day-in-the-life) shows them at
work.

## The constitution

Every project starts from `PROJECT_CONTEXT.md`, its constitution: what you are building and why, for whom, the key
decisions, the constraints, and what success looks like. You write it once, on your own or by working it out with
Claude. Project Architect plans from it and never edits it. Everything else in the
project can change; the constitution is the fixed point.

## Generations

A generation is one big stretch of the roadmap: a handful of phases that together reach a larger goal. Its plan,
`GENERATION_PLAN.md`, lists the phases in order, each with its scope and a milestone, and says why they run in that
order. A planner agent drafts it from the constitution, Claude presents it, and you approve it; only your approval
writes it.
Most projects need two or three generations: a new one starts only when something fundamentally new needs the previous
one stable and proven.

When the last phase of a generation closes, Project Architect assembles a GenerationEnd, the generation's record,
built from its phase records with a recap in plain words. The next session opens the new generation with a few steps
before any planning: a curator retires the memories, techniques and rules that only mattered to the old generation,
an auditor reviews what the agents carried in their context, and every deferred idea is sorted into a phase, a later
generation or the bin.

## Phases

A phase is a piece of work that ends in something you can check: a test suite that passes, a program that runs,
output that matches. Its plan, `phase-ends/current/PHASE_PLAN.md`, is drafted by a planner agent and presented by
Claude. It holds the milestone, the context every task needs, and the tasks. The milestone is a plain sentence, and
a command that checks it can go with it. Each task says what done means, and can also name the files it touches, a
command that proves it, and the earlier task summaries its expert should read.

A phase has two gates:

- The plan. While it is drafted, Claude tells you in plain English what the phase is for, what it builds, what must
  not change and how big it is. Claude presents the draft to you in the plan-mode view, and nothing starts until you
  approve it. From then on the plan changes only through a script that logs every change, and every change an expert
  wants goes to Claude first. Claude settles what stays inside the milestone and asks you about the rest, and an
  answer that changes the milestone or the scope sends the phase back to be planned again.
- The close. When the last task is done and the milestone is met, Claude asks you once whether there is anything
  else, and the phase closes on your yes.

Between the gates the mod runs the tasks in order, one expert per task, each in a fresh context, and nobody stops
to ask. You can keep talking with Claude meanwhile: the running task goes on, and the next one waits until you're
done. When a task is done, Claude reviews its expert's closing report, and the next one can't start until that review is
finished ([How it works](How-it-works)). A task marked for review waits for your decision on its results, and the next task starts after you answer.
You can leave a note in `INBOX.md` at any time; the mod reads it between tasks.

When the phase closes, Project Architect writes its record, `PhaseEnd_Phase<N>.md`: a plain-English recap, the
decisions that still bind, what was deferred and to where, every agent run with what it saved, and an audit of what
the agents carried in their context. The phase's working files move to `phase-ends/phase-<N>/`, and the next session
plans the next phase.

## The roles

You talk with one agent, Claude, which presents the plans, judges the changes experts want, and turns a task's results
into decisions for you; the mod runs the loop. A planner agent drafts each plan for Claude. An expert takes one task
in a fresh context, decides how to do it, and briefs coders, who edit, build, test and commit, and retrievers, who
read the code, long documents or the web and return only the answer. The thinkers give Claude a second opinion on a
hard question. [How it works](How-it-works#the-agents) lists every agent with its model.

## Memory across sessions

No session relies on the one before it. Everything the next session needs is in files in your repository:

- Where the project stands. At every start the mod gives Claude a short summary: the phase, the next task, and the
  deferred items that belong to the phase ahead. Claude works from that instead of the history.
- The card. `HOW_WE_WORK.md` holds the standing facts: the tools, paths, conventions and decisions that bind. It is
  kept under a size cap, and each role reads only its own slice.
- Task summaries and logs. Every task ends with a full log and a short summary. The next task reads the summaries it
  is pointed to, never the logs, so an expert starts from a few pages instead of a transcript.
- Phase and generation records. The PhaseEnds and GenerationEnds are the project's history, and history is
  append-only: nothing is deleted, and a retired file moves to `docs/retired/`. `phase-ends/TASK_INDEX.md`,
  `RESEARCH_INDEX.md` and `DISCUSSION_INDEX.md` index what every phase did, learned and discussed.
- Claude Code's own memory. Claude Code keeps a memory folder for each project; Project Architect moves it into the
  repository (`.claude-state/memory/`), so it is versioned and a fresh machine gets it back. Claude keeps it, card
  first: what belongs on the card, in the rules or in the cookbook goes there, and the curator trims it at each
  generation start.

So a session can start on another machine, after weeks away, or after a crash, and pick up where the work stopped.

## What the project learns

Four stores keep what the project learns. Each holds one file per entry and an index that agents search rather than
read whole.

- Rules (`rules/`): how work is done on this project. Project Architect ships 31. A task that finds a new one
  proposes it (so does the auditor, from what a closed phase's agents read that they shouldn't have), and you
  ratify it with one question when you approve the next phase plan, after a short card in plain English on why it is
  proposed, what it will fix and what it costs. A replaced rule keeps its file with a note; nothing is deleted.
- The cookbook (`cookbook/`): techniques that worked, from a build trick to a debugging recipe. Each time a coder
  reports, its expert banks what the coder learned before it starts the next coder. Agents check the
  cookbook before recurring work.
- Research reports (`research/`): what the retrievers found in the code, in documents or on the web, with their
  sources. An expert cites a report by its id instead of pasting it.
- Discussions (`discussions/`): a line for every note you left in the inbox saying where it went.
