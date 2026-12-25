# Why the work stays serial

The mod runs one task at a time on purpose. Each task has one writer chain: its expert and the coders that expert
briefs. So no two agents edit the same files, and the tasks land in the order the plan gives them.

## What runs in parallel

- **Retrievers.** An expert runs them in the background while it works, and each returns only the answer.
- **You and Claude.** You keep talking with Claude while a task runs. The running task goes on; the next one waits
  until you're done.
- **External coders**, once their learning mode ends. A model new to a project runs one coder at a time there until a
  run comes back clean; then an expert can start as many at once as the project allows
  ([External coders](External-coders)).

## What parallel agents cost

Each agent running side by side carries its own context, so the same work takes more tokens and fills your 5-hour
window sooner. Anthropic measured its multi-agent systems at about 15 times the tokens of a chat
([2025-06-13](https://www.anthropic.com/engineering/multi-agent-research-system)), and Claude Code's docs put agent
teams at about 7 times the tokens of a standard session.

## The parallel designs studied (2026-09-25, Generation 3)

Two ways to run tasks in parallel were studied and not adopted. The measurements below come from Generation 3, when a
Sonnet router session ran the work; the mod replaced it in 3.24.

### Waves

A wave would run two, at most three, tasks with disjoint files and no shared imports, none of them touching the
card, the plan, the skill, a measurement, a review-gated task or the close. Shared record shapes would be fixed at
plan approval, the mod would refresh nothing mid-wave, gate each task after its sibling's commit, and fall back
to serial on the first collision. The mod has no wave step. The task grammar's `wait-for:` key is something else: a
task waits until a file contains a given text (`wait-for: <file> contains <literal>`), a wait on an outside condition.

### Worktrees

One git worktree per expert, merged at the task boundary. Repositories can be huge, so a checkout per task
multiplies disk and time; promotion, the installed copies and the single plan file all assume one tree, so the merge
step would be new machinery; and conflicts would come back as merge conflicts, needing an agent of their own or a
rule that the later task rebases.

### What was measured

In phases 3.1 to 3.8 the plans' dependencies would have allowed three- to five-way parallelism; later phases became
chains (3.9.6 was a chain of 8 tasks out of 10, 3.9.7 of 7 out of 11). Experts were busy 42 % (3.9.5) and 41 %
(3.9.6) of a phase's wall-clock time; the rest was waiting on the developer and on measurement runs. A wave would
save an estimated 20 to 30 % of expert-busy time in a phase shaped for it and almost nothing in a chain. The
decision, on 2026-09-25, was to stay serial.
