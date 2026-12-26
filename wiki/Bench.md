# The bench

`/bench` measures the agents themselves. It runs fixed fixture tasks through each agent headlessly and grades them
without a model in the loop: hidden tests decide the coder tasks, including a bug-hunt tier on a 2,000-line fixture
repository; a pinned fixture coder carries out an expert's brief and the hidden tests decide whether the brief was
right; retrievers are checked against the code references and facts they must cite; the partner arm grades Claude's
first decision on a developer's message. The bench has four arms: coder, expert, retriever and partner. Suites:
`light` (the default), `full`, `canary`, or one agent. The web retriever has its own web tier (questions with stable
answers, graded on the answer and its source), and a run can switch Project Architect's read guards on or off to
measure them.
Planners are benched blind, outside the suites. Every result records the agent's model, effort and body hash, the
fixture hash, the harness version and your subscription tier's preset.

## The public series

The public series is in the repository's
[`bench/results/`](https://github.com/Druthulu/ProjectArchitect/tree/main/bench/results). The project's own Action
runs the light suite every week and the full suite every fourth week, and publishes each result there.

## Running it yourself

`/bench` reads that series first and compares each installed agent with it: `match`, `update`, `run-offered`,
`lightly-altered` or `no-series`. It suggests a run only for an agent the series cannot speak for, one you edited or
wrote yourself, and runs only when you say so, within a budget of your five-hour window: the light suite stays under
4 % of it and the full suite under 10 %. Your own runs stay on your machine. Behind a [gateway](Using-a-gateway) that handles the
limits, the bench doesn't watch the window, and it is the way to see how your gateway's models do on Project Architect's tasks.

## Benchmarking a new model

When a new model comes out, Project Architect decides whether to use it with the same bench, in five steps:

1. Price it. Its list price per million tokens goes into the price table, beside the models the agents already run,
   along with how your subscription's usage limits count it.
2. Make one arm per candidate: a copy of the installed agent with only its name, model and effort changed, so the
   model is the only thing that differs. The arms never replace the installed agents.
3. Run every arm on the same fixtures, each task at least twice, and let `bench.py check` confirm the budget, the
   graders, the noise between repeats and the calibration.
4. Read the result against the ceiling. When every arm passes every task, the suite shows that the candidate does not
   regress and what it costs, but not which model is better; that takes a harder, continuously scored tier.
5. Promote only on the developer's word: a promotion changes the model a preset gives an agent, and every user of that
   preset gets it with the next update.

An upgrade is complete per model version. When a new version ships, every agent that runs on its predecessor gets
its own A/B (`bench.py ab`, the full suite, each task twice, the two arms differing only in the model line), and
each agent moves on the developer's word, one by one. An agent the bench has no tier for is still listed, named as
unbenched, so the result accounts for every agent on the old version. The promotion is done only when a grep of
wiki/, the READMEs, INSTALL.md and docs/project-architect.md for the old model name finds it in history alone, such
as the dated tables on this page. A switch to another model family, as when retriever-code moved from Haiku 4.5 to
Sonnet 5.5, is a separate decision of the developer's and lies outside this rule.

These evaluation runs are not part of the public series, which tracks the agents as installed.

## Opus 5.5: what moved to it, and why

Opus 5.5 costs $4 input and $20 output per million tokens, below Opus 4.6's $5 and $25. Three promotions came with it:

- The coder and the default expert moved to Opus 5.5 at medium effort on 2026-09-23, by the developer's decision;
  Fable 5.1 stayed as the expert for the hardest tasks. No bench stood behind this one.
- Both planners moved from Fable 5.1 to Opus 5.5 at medium on 2026-09-24, after a blind planner bench: drafts from
  each arm, graded against a written rubric (17 points) with the arms hidden until the last sheet, four drafts per arm.

  | Planner | Opus 5.5 medium | Fable 5.1 medium |
  |---|---|---|
  | Phase plans: mean score (spread) | 14.25 (sd 0.50) | 13.25 (sd 1.71) |
  | Phase plans: cost and time per draft | $1.29, 221 s | $2.73, 323 s |
  | Generation plans: mean score (spread) | 15.0 (sd 1.41) | 14.75 (sd 0.96) |
  | Generation plans: cost and time per draft | $0.76, 181 s | $2.55, 291 s |

  The scores were level within the noise, and Opus cost 47 % and 30 % of Fable per draft.
- `/discuss` and the phase closer moved to Opus 5.5 on 2026-09-25, by the developer's decision.

## Sonnet 5.5: four agents moved, the coder did not

Sonnet 5.5 arrived on 2026-09-28 at $2 input and $10 output per million tokens, half of Opus 5.5, with cache reads at
the same $0.20. It was benched as the coder at medium and at high effort against the installed coder, Opus 5.5 at
medium.

On the full coder suite (28 tasks, two attempts each) every arm passed every attempt:

| Coder | Full suite | Cost per attempt | Median time | Five-hour points |
|---|---|---|---|---|
| Opus 5.5 medium | 56/56 | $0.127 | 28.5 s | 3 |
| Sonnet 5.5 high | 56/56 | $0.066 | 23.0 s | 1 |
| Sonnet 5.5 medium | 56/56 | $0.045 | 14.4 s | 1 |

The light suite agreed (28/28 for each arm). The installed coder has passed every task of this suite since 2026-09-25,
so the suite was at its ceiling: it showed no regression and the saving, not which model codes better. As a control,
Haiku 4.5 passed 44 and 45 of 56 attempts in two runs, at $0.16 an attempt: dearer than Sonnet 5.5 and a fifth of its
attempts lost.

A harder tier settled it. The max tier is private: it gives the coder one function of a private matching-decompilation
project as MIPS assembly, asks for C, and scores the attempt by compiling it and comparing the instructions with the
original's (1.00 when every instruction matches; it can't see the tables behind a `switch`, so 1.00 still allows wrong
`case` numbers). It ran 15 functions of 53 to 246 instructions, two attempts each,
and a hard batch of 5 larger functions (284 to 541 instructions), where Haiku 4.5 did not run:

| Coder | Max tier: mean score (exact) | Cost per attempt | Hard batch: mean score (exact) | Cost per attempt |
|---|---|---|---|---|
| Opus 5.5 medium | 1.000 (30/30) | $0.41 | 0.984 (7/10) | $1.71 |
| Sonnet 5.5 high | 0.971 (28/30) | $0.33 | 0.941 (5/10) | $1.73 |
| Sonnet 5.5 medium | 0.843 (17/30) | $0.24 | 0.820 (3/10) | $0.82 |
| Haiku 4.5 | 0.444 (1/30) | $0.93 | not run | |

Why it was not promoted (the developer's decision, 2026-09-29): Sonnet 5.5 at high scores below Opus 5.5 on hard
work, 0.971 against 1.000 on the base set and 0.941 against 0.984 on the hardest functions. On those functions it also
costs as much per attempt ($1.73 against $1.71): it reads about 60 % more tokens per attempt (2.9 million against 1.8
million), almost all of it context it has already seen, which costs the same $0.20 per million on both models. At
medium it drops to 0.843. Every preset keeps Opus 5.5 at medium as its coder for now, and Haiku 4.5 is not a coder.

The code retriever did move. On 2026-09-29 it was benched on the full retriever suite (28 tasks, two attempts each)
against itself, the arms differing only in the model line:

| Code retriever | Attempts | Tasks | Cost | Turns per answer | Time per answer |
|---|---|---|---|---|---|
| Haiku 4.5 | 55/56 | 27/28 | $1.34 | 5.5 | 16.0 s |
| Sonnet 5.5 medium | 56/56 | 28/28 | $1.37 | 3.1 | 9.2 s |

Sonnet 5.5 answered every question for about the same money, in fewer turns and in a little over half the time, so
retriever-code moved to Sonnet 5.5 at medium effort (results in `.run/rcode-ab-results`, not committed). This was a
family change the developer decided on its own, outside the per-model rule.

**History.** The router in the next table no longer exists. It was the separate Sonnet router session (the
pa-session) of Project Architect's first 3.x design, and version 3.24 replaced it with code in the mod. The table stays
as the record of that move. The document and web retrievers have since moved again, to Haiku 5.5 on 2026-10-13.

The three agents that ran on Sonnet 5 moved to Sonnet 5.5 the same day: the router (the pa-session), the document
retriever and the web retriever. Each was benched on its full suite (two attempts per task) against itself on Sonnet 5,
at medium effort, the arms differing only in the model line. Per-token prices of the two models are the same.

| Router (pa-session, removed in 3.24) | Attempts | Tasks | Cost | Turns |
|---|---|---|---|---|
| Sonnet 5 | 28/30 | 13/15 | $0.88 | 1.8 |
| Sonnet 5.5 | 29/30 | 14/15 | $0.77 | 1.8 |

| Document retriever | Attempts | Tasks | Cost | Turns per answer |
|---|---|---|---|---|
| Sonnet 5 | 27/28 | 13/14 | $1.54 | 4.3 |
| Sonnet 5.5 | 28/28 | 14/14 | $1.44 | 3.1 |

| Web retriever | Attempts | Cost | Turns per answer |
|---|---|---|---|
| Sonnet 5 | 0/28 | $0.69 | 1.4 |
| Sonnet 5.5 | 0/28 | $0.61 | 1.1 |

The router tied on 14 of 15 tasks and did better on one; the document retriever tied on 27 of 28 attempts and did
better on one; both cost less. The web retriever's table measures nothing about quality: the retriever suite asks
questions about a codebase, and the web retriever holds only web search, web fetch and write, so every task fails by
construction on both models. The run shows only that nothing in the harness broke. It moved with the family, and the
public series has never carried a web retriever arm. So all four Sonnet agents (router, code, document and web
retrievers) moved to Sonnet 5.5; the coder stayed on Opus 5.5.

## Haiku 5.5 on every arm, and the 3.27 defaults (2026-10-13)

Haiku 5.5 costs $0.10 input and $0.50 output per million tokens for prompts up to 100,000 tokens, and five times that
above them. On 2026-10-13 it was benched on every arm and suite against the model each agent runs, each task twice,
the arms differing only in the model line. The Fable arms (Fable as the planner, the coder or an advisor) did not run
this time: they would have used the rest of the account's weekly Fable allowance.

### Where Haiku matched

Passed / attempts:

| Role (installed model) | Suite | Installed | Haiku 5.5 | Cost, installed / Haiku |
|---|---|---|---|---|
| Coder (Opus 5.5 medium) | light · full · canary | 28/28 · 56/56 · 8/8 | 28/28 · 56/56 · 8/8 | $3.58/$0.13 · $7.65/$0.26 · $0.86/$0.03 |
| Expert (Opus 5.5 medium) | light · full · canary | 15/16 · 24/24 · 4/4 | 16/16 · 24/24 · 4/4 | $3.03/$1.60 · $5.06/$1.98 · $0.75/$0.37 |
| Code retriever (Sonnet 5.5 medium) | full · light | 56/56 · 20/20 | 56/56 · 18/20 | $1.36/$0.10 · $0.46/$0.03 |
| Document retriever (Sonnet 5.5 medium) | full · light · long reads | 56/56 · 20/20 · 4/4 | 56/56 · 20/20 · 4/4 | $1.37/$0.11 · $0.44/$0.04 · $0.09/$0.01 |
| Web retriever (Sonnet 5.5 medium) | web tier | 14/16 | 16/16 | $0.18/$0.08 |

These suites are at their ceiling for both models: they show that Haiku doesn't regress and what it saves, not which
model is better. Most of the expert arm's cost is the pinned fixture coder that carries out the brief, so the expert's
own saving is larger than shown. Only 2 of the ledger's 430 real retriever runs ever crossed 100,000 tokens, so
Haiku's higher price above that rarely applies to a retriever.

### The reverse-engineering tier separates them

The private max tier (one function of a matching decompilation, scored by comparing the compiled instructions with the
original's) settles what the ceiling hides:

| Coder | Max tier: mean score (exact) | Cost per attempt | Hard batch: mean score (exact) | Cost per attempt |
|---|---|---|---|---|
| Opus 5.5 medium | 1.000 (30/30) | $0.45 | 0.994 (9/10) | $1.52 |
| Opus 5.5 high | 0.956 (28/30) | $0.44 | not run | |
| Opus 5.5 low | 0.940 (24/30) | $0.43 | not run | |
| Haiku 5.5 with an Opus 5.5 advisor | 0.825 (15/30) | $0.25 | 0.869 (2/10) | $0.81 |
| Haiku 5.5 | 0.699 (7/30) | $0.03 | 0.714 (1/10) | $0.12 |

The advisor (Claude Code's `advisorModel`: the stronger model reads the whole transcript at the moments the coder asks
for it) doubled Haiku's exact matches, but it stayed far below Opus 5.5 at more than half of Opus's cost per attempt.

### Effort per role

| Role | Suite | Low | Medium (installed) | High |
|---|---|---|---|---|
| Coder (Opus 5.5) | full | 56/56, $5.08 | 56/56, $7.65 | 56/56, $8.57 |
| Coder (Opus 5.5) | max tier | 24/30, $12.77 | 30/30, $13.52 | 28/30, $13.05 |
| Expert (Opus 5.5) | full | 23/24, $3.87 | 24/24, $5.06 | 23/24, $5.44 |
| Code retriever (Sonnet 5.5) | full | 56/56, $1.24 | 56/56, $1.36 | not run |
| Document retriever (Sonnet 5.5) | full | 56/56, $1.21 | 56/56, $1.37 | not run |

Medium is the coder's and the expert's level: low saves a third on easy work and loses a fifth of the hard tasks, and
high buys nothing.

### The planner, blind

Three phases of one of the developer's projects on Project Architect, easy, middle and hard by their known outcomes,
were each planned once per arm from the commit before the real plan. An Opus 5.5 grader scored the drafts by letter
against a rubric written before any draft existed; two grading passes differed by 0.56 points per draft on average,
and the table gives their mean.

| Phase | Opus 5.5 max | Opus 5.5 high | Haiku 5.5 max |
|---|---|---|---|
| Easy (18 points) | 13 | 13.5 | 13 |
| Middle (20 points) | 15.5 | 12 | 12 |
| Hard (20 points) | 12 | 12 | 9.5 |
| Total | 40.5 | 37.5 | 34.5 |
| Cost of the three plans | $26.47 | $9.01 | $5.49 |
| Time | 57 min | 11 min | 47 min |

Max beat high only on the middle phase, at three times the cost. After this bench the Max 20x (now Ultra) planner
stayed Opus 5.5 at max. Since 2026-11-28 the planner runs Opus 5.5 at xhigh on Ultra and Max and at high on Pro;
xhigh was not benched. A generation plan lowers the planner's effort for a phase that needs less (`planner-effort:`).

### Claude, the partner

The new partner arm gives Claude ten developer messages and grades its first decision: answer, ask, or which agent to
spawn and at what effort (the spawn is recorded, never run).

| Partner | Passed | Cost |
|---|---|---|
| Opus 5.5 medium (the installed default) | 16/20, then 20/20 | $2.17, then $2.32 |
| Sonnet 5.5 medium | 15/20 | $0.99 |
| Haiku 5.5 medium | 12/20 | $0.08 |

The attempts every model lost were the thinker's effort: asked to think hard, each chose high or xhigh where Claude's
instructions say max. One clause ("think hard", or a hard question, means max) took the installed partner to 20/20.

### Guards on and off

With Project Architect's read guards on and off over the full coder suite, every attempt passed both ways, at $3.86
against $3.82. The fixture repositories are small, so the guards rarely fire; their value needs tasks over large
files.

### What changed

On 2026-10-13:

- The three retrievers moved to Haiku 5.5 at medium, on every subscription tier.
- Pro's row: the expert runs Opus 5.5 at low, the coder Sonnet 5.5 at medium, the thinker Opus 5.5 at medium, the
  planner Opus 5.5 at medium, and Claude starts on Sonnet 5.5 at medium. Ultra and Max (then Max 20x and Max 5x) kept
  their rows.
- Claude's thinker line: "think hard", or a hard question, means max.
- Coders, experts, planners and Claude stayed on Opus 5.5 (and the hard expert on Fable 5.1 on Ultra). There's no
  advisor.

Since then, without a new bench:

- On 2026-11-12 Fable 5.2 replaced Fable 5.1. It runs the deep-thinker at xhigh on Ultra and Max, and on Ultra the
  hard expert (a task marked `effort: high`) and the auditor at medium.
- On 2026-11-28 the planner moved to Opus 5.5 at xhigh on Ultra and Max, and to high on Pro.

## Opus 5.6, Sonnet 5.6 and every effort level (2026-12-22)

Opus 5.6 and Sonnet 5.6 came out on 2026-12-21, at the prices of 5.5. The coder and the expert ran on Opus 5.5 and 5.6 at
all five effort levels, and Pro's coder on Sonnet 5.5 and 5.6. Each arm is the installed agent with only its name, model
and effort changed. The tables count each task's first attempt. What they mean for effort is on
[Why medium is enough](Effort).

### Reverse engineering

Matches (a score of 1.00), and cost per attempt. "Exact" here means every instruction the checker compares: it can't see the
tables behind a `switch`, so a match can still have wrong `case` numbers. The max tier is 15 functions; the hard batch is 5 larger ones (284 to 541
instructions, with switches and gotos).

| Coder | Set | Low | Medium | High | Xhigh | Max |
|---|---|---|---|---|---|---|
| Opus 5.5 | max tier | 15/15, $0.35 | 15/15, $0.41 | 15/15, $0.41 | 15/15, $0.70 | 15/15, $1.92 |
| Opus 5.6 | max tier | 15/15, $0.40 | 15/15, $0.41 | 15/15, $0.47 | 15/15, $0.55 | 15/15, $1.37 |
| Opus 5.5 | hard batch | not run | 5/5, $1.73 | not run | 5/5, $2.09 | not run |
| Opus 5.6 | hard batch | 5/5, $0.76 | 5/5, $0.77 | 5/5, $0.92 | 5/5, $1.14 | 5/5, $2.32 |

At medium, across models:

| Coder at medium | Max tier: exact (mean score) | Cost | Hard batch: exact (mean score) | Cost |
|---|---|---|---|---|
| Opus 5.6 | 15/15 (1.000) | $0.41 | 5/5 (1.000) | $0.77 |
| Opus 5.5 | 15/15 (1.000) | $0.41 | 5/5 (1.000) | $1.73 |
| Fable 5.2 | not run | | 5/5 (1.000) | $2.91 |
| Sonnet 5.6 | 15/15 (1.000) | $0.26 | 3/5 (0.984) | $1.15 |
| Sonnet 5.5 | 8/15 (0.825) | $0.28 | 2/5 (0.974) | $1.35 |

- **Opus 5.6 does the hard batch for less than half of 5.5's cost**, in about a third of the time.
- **Fable matched Opus and cost nearly four times as much** as Opus 5.6.
- **Sonnet 5.6 is a clear step up** as Pro's coder: every max-tier function against 8 of 15.
- In October, with two attempts each, Opus 5.5 at medium matched 7 of 10 and 9 of 10 on the hard batch. One attempt each
  can't show a miss rate that small.

### Two harder sets, Opus 5.6 at medium

| Set | What makes it hard | Exact, first attempt | Cost per task |
|---|---|---|---|
| 8 larger functions | 579 to 1,586 instructions, up to 138 cases | 8/8 | $0.64–1.86 |
| 8 with compiler tricks | they match only with deliberately odd C; without it the original scores 0.90 to 0.98 | 8/8 | $0.44–2.45 |

No attempt opened the program's source, the answers or another attempt's work (all 311 reverse-engineering transcripts
were searched). The program's repository is public, though, and the files holding these functions entered it before Opus
5.6's training ended.
In 15 of the 16 the score climbed in steps; the largest went straight to a perfect score, so memory can't be ruled out
there. Eight of the 16 files, and one of the hard batch's five, also held notes on how that very function had been solved, which
our coders read; the max tier wasn't checked for such notes. While building these sets we found that the grader let inline assembly through when it was written with a qualifier
(`__asm__ __volatile__`). It refuses that now.

### Plain Claude Code on the same functions

Do these results need Project Architect at all? On 2026-12-22 plain Claude Code (no agents, rules, hooks or settings of ours, everything
at its default) got 21 of the functions above, the hard batch and the two harder sets, as one job in one session. We graded the files, not its own word.

| 21 functions, Opus 5.6 at medium | Plain, one session | Our coders, one function each |
|---|---|---|
| Score of 1.00 | 21 | 21 |
| Identical in every byte, tables included | 9 | 11 |
| Cost | $20.77, plus two requests that shortened the session | $23.86 |
| Time | 78 minutes | 58 minutes added up, the longest under 8 |

- **On this job, splitting the work bought time, not quality or cost.** The coders can run side by side.
- **Late functions didn't cost more.** The largest came after the session had been shortened twice, and took $0.48.
- **Our side was the coder alone**, its instructions and the house rules, in a bare copy of each task: no expert, plan or cookbook. So this
  isn't Project Architect against Claude Code, which we haven't tested.
- **Nine of the 21 files held notes on their own solution.** Our coders read them in full; plain Claude Code mostly didn't, and said so.
  Without those nine it is $10.51 and 5 identical for plain, $12.11 and 6 for our coders.
- One run is one sample. The two shortening requests aren't in the session's log; we put them at $0.40 to $6 together.

### Everyday tasks (the light suite)

| Agent | Model | Low | Medium | High | Xhigh | Max |
|---|---|---|---|---|---|---|
| Coder, 14 tasks | Opus 5.5 | 14, $0.09 | 14, $0.12 | 14, $0.15 | 14, $0.22 | 14, $0.86 |
| Coder, 14 tasks | Opus 5.6 | 14, $0.18 | 14, $0.16 | 14, $0.18 | 14, $0.25 | 14, $0.83 |
| Expert, 8 tasks | Opus 5.5 | 8, $0.08 | 8, $0.09 | 8, $0.10 | 7, $0.23 | 8, $0.89 |
| Expert, 8 tasks | Opus 5.6 | 7, $0.12 | 7, $0.11 | 8, $0.14 | 8, $0.16 | 8, $0.75 |
| Coder, 14 tasks | Sonnet 5.5 / 5.6 | | 14, $0.06 / 14, $0.07 | | | |

Opus 5.6 costs a little more than 5.5 on small tasks. Two of the expert's three misses were briefs over the 8-line limit we had then (dropped in 3.37.2); the
third also named a file outside its task.

### The full suite, each task twice

On 2026-12-22 the agents that would move ran the full suite, side by side with today's agents on 5.5. Each attempt cost:

| Agent | Opus 5.5 | Opus 5.6 | Sonnet 5.5 | Sonnet 5.6 |
|---|---|---|---|---|
| Coder, medium | 56/56, $0.13 | 56/56, $0.16 | 56/56, $0.04 | 56/56, $0.07 |
| Expert, low (Pro) | 22/24, $0.06 | 24/24, $0.10 | | |
| Expert, medium | 23/24, $0.10 | 24/24, $0.12 | | |
| Expert, xhigh | not run | 24/24, $0.19 | | |
| Claude, medium | 20/20, $0.14 | 19/20, $0.18 | 18/20, $0.06 | 19/20, $0.08 |

- Every expert miss was a brief over that 8-line limit; one also named a file outside its task.
- On these small tasks the 5.6 models cost more than 5.5. On the hard reverse-engineering functions they cost less.
- **Claude on 5.6 does more itself.** One task asks for a change to three files, which should go to a coder. With eight more
  attempts per model, 5.5 briefed the coder 10 times out of 10 and 5.6 did 7 times out of 10, on Opus and on Sonnet.

### The planner on 5.6, blind

The same three phases, rubric and grader as [in October](#the-planner-blind), two plans per phase this time, with October's plans
shuffled in. Two grading passes differed by 0.78 points per plan on average, and the table gives their mean.

| Phase | Opus 5.6 xhigh | Opus 5.6 high | Opus 5.5 max (October) | Opus 5.5 high (October) |
|---|---|---|---|---|
| Easy (18 points) | 11, 11 | 11, 13 | 12 | 12.5 |
| Middle (20 points) | 16, 11.5 | 12.5, 13.5 | 14.5 | 11.5 |
| Hard (20 points) | 13, 16.5 | 14.5, 12 | 12 | 11 |
| Total, averaged | 39.5 | 38.25 | 38.5 | 35 |
| Cost of three plans | $14.53 | $10.37 | $26.47 | $9.01 |

Two plans from the same setup differed by up to 4.5 points on one phase, as much as the best and the worst setup differ over all
three. So this shows that 5.6 plans no worse, not that it plans better, and it doesn't show that xhigh beats high. October's plans were also written with October's
instructions. Medium wasn't run.

### What moved in 3.37.0

- Every agent on Opus 5.5 or Sonnet 5.5 moved to 5.6, and so did the model Claude starts on. The retrievers stay on Haiku 5.5.
- The expert's `high` and `xhigh` levels are gone, and with them Fable as the hard expert. Ultra's auditor moved from Fable to Opus.
- **Unbenched:** the thinker, the auditor, the memory curator, and roadmaps (only phase plans were tested). They moved with the
  family after one short run each.
