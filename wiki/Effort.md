# Why medium is enough

Every Claude expert and coder runs at **medium** effort at most. A task can't ask for more, and neither can a plan or a
setting. This page is the reason, with the numbers. ([External coders](External-coders) run other companies' models and
keep their own setting.)

The short version: how good the code is used to depend on the effort level. With Opus 5.6 it depends on the model. On
coding, medium scores about what `xhigh` and `max` score, for a fraction of the cost. Higher levels still pay for some
work, mostly outside coding, and this page says where.

## The model does what effort used to do

FrontierCode 2.0 asks whether a project's maintainer would really merge the code an agent wrote. Opus 5.5 needed effort to do
well on it. Opus 5.6 doesn't:

```mermaid
%%{init: {"themeVariables": {"xyChart": {"plotColorPalette": "#2a78d6, #eb6834"}}}}%%
xychart-beta
    title "FrontierCode 2.0 by effort: Opus 5.6 (top line), Opus 5.5 (bottom line)"
    x-axis [low, medium, high, xhigh, max]
    y-axis "Score (%)" 0 --> 60
    line [56, 56, 56, 57.6, 56]
    line [14.8, 31.4, 36.3, 44.7, 47.3]
```

| FrontierCode 2.0, score | Low | Medium | High | Xhigh | Max |
|---|---|---|---|---|---|
| Opus 5.6 | ~56 | **56** | ~56 | 57.6 | ~56 |
| Opus 5.5 | 14.8 | **31.4** | 36.3 | 44.7 | 47.3 |
| Sonnet 5.6 | ~42 | **~47** | ~50 | 52.1 | ~52 |
| Sonnet 5.5 | 9.7 | **~15** | ~23 | ~37 | 42.2 |

Opus 5.6 at medium costs about $1.35 a run, `xhigh` $3.12 and `max` about $13. The numbers with a ~ are read off
[Anthropic's launch chart](https://www.anthropic.com/news/claude-opus-5-6), so they can be off by half a point. The others
are printed there, on [Cognition's leaderboard](https://cognition.com/frontiercode) or, for Opus 5.5, in
[Frontierlog's article](https://frontierlog.ai/stories/frontiercode-2-0-effort-gaps) on Cognition's data. The chart is ours.

**Older models.** If you remember needing high effort, you remember correctly. Nobody published every level for the older
models, but this is each one's best result on the same benchmark, and where Anthropic said to start:

| Model | Best FrontierCode 2.0 score | At | Cost per run | Anthropic's starting level for coding |
|---|---|---|---|---|
| Opus 4.8 | 15.3 | max | $12.13 | `xhigh` |
| Opus 5 | 28.1 | high | $8.36 | |
| Opus 5.5 | 47.3 | max | $12.82 | medium |
| Opus 5.6 | 57.6 | xhigh | $3.12 | medium |

Opus 5.6 at medium, for about $1.35, beats the best any earlier Opus in the table did at any level. The starting levels are from Anthropic's
[effort guide](https://platform.claude.com/docs/en/build-with-claude/effort), which gives `xhigh` for Opus 4.7 too.

## What we measured

On 2026-12-21 and 22 the coder and the expert ran at all five levels, on Opus 5.5 and Opus 5.6. The reverse-engineering
tasks give the coder one function of a real program as assembly; a pass is C that compiles to the same instructions. All the
results are on [The bench](Bench).

| Opus 5.6 | Low | Medium | High | Xhigh | Max |
|---|---|---|---|---|---|
| Reverse engineering, 15 functions | 15 | **15** | 15 | 15 | 15 |
| Reverse engineering, 5 larger functions | 5 | **5** | 5 | 5 | 5 |
| Everyday coder tasks, 14 | 14 | **14** | 14 | 14 | 14 |
| Everyday expert tasks, 8 | 7 | **7** | 8 | 8 | 8 |
| Cost against medium | 0.98–1.1× | **1×** | 1.1–1.3× | 1.3–1.6× | 3–7× |
| Output tokens against medium | 0.9–1.0× | **1×** | 1.2–1.4× | 1.6–2.0× | 5–11× |

- **The two expert misses are not wrong answers.** Both briefs ran past an 8-line limit we have since dropped. One was a
  different task at each level, and on Opus 5.5 the level that missed one was `xhigh`.
- **Then the expert ran three times as many attempts**, 24 at each level on Opus 5.6: low, medium and `xhigh` all passed 24 of 24.
  `xhigh` cost 60% more than medium.
- **Medium doesn't even take more turns.** On the 15 functions it took 7.7 on average, `xhigh` 9.1 and `max` 11.1.
- **Sixteen more functions, at medium only.** Eight of up to 1,586 instructions, and eight that only match with compiler
  tricks. Opus 5.6 at medium passed all sixteen on its first attempt, for $0.44 to $2.45 each.

**It isn't our instructions that make medium work.** Plain Claude Code, with nothing of Project Architect installed, got 21
of these functions in one session at medium. It passed all 21, as our coders had with one function each, for about the
same money ([the run](Bench#plain-claude-code-on-the-same-functions)). So the credit goes to the model first.

## What planning and checks add

What Project Architect adds is what keeps medium enough on a project too big for one prompt.

| Layer | What it settles | What the next layer no longer has to think about |
|---|---|---|
| **Roadmap** | what each phase is for | the direction |
| **Phase plan** | the tasks, their order, and how each one is known to be done | the scope, and when to stop |
| **Expert** | reads the task's own files and reports, decides the approach, splits it | which files matter, and which approach |
| **Coder brief** | one change, the files it touches, the check it must pass | everything but the change |

**The check does what long thinking would.** An agent has no turn limit. When its work is wrong the check says so, and
it goes again. One coder's score on a hard task went 0.78, 0.90, 0.99, 1.00. So the rule is not "medium". It is
**medium, plus a check that says when you're wrong**.

**The jobs are small.** Over the last two months on one machine, an expert's context peaked at a median of
84,000 tokens and a coder's at 87,000, and a coder worked for a median of 13 minutes. Anthropic's effort guide describes
`xhigh` as the level for agentic and coding work that runs over 30 minutes with token budgets in the millions.

## Where higher effort still belongs

More effort pays when a problem is hard, fits in one question, and nothing can tell you the answer is wrong.

- **Science and broad knowledge work.** On Anthropic's computational materials science benchmark Opus 5.6 scores 46 at medium
  and 56.6 at its highest level. On [Artificial Analysis's](https://artificialanalysis.ai/models/claude-opus-5-6) Intelligence
  Index, a broad mix of tasks, it goes from 59 at medium to 62 at `xhigh` and 65 at `max`, for two and six times the output tokens.
- **The planner** runs higher (`xhigh` on Ultra and Max, `high` on Pro). It makes a few decisions that everything below
  depends on, nothing checks them automatically, and it runs once per phase. Our blind test can't tell the two levels apart
  (39.5 points against 38.25, with plans of one level up to 4.5 apart), and `xhigh` costs about $1.40 more per plan.
- **The thinker** answers one hard question at the effort the question needs, when you ask for it. That is the place for
  "think hard about this".

## Why a plan can't choose

A model grades effort on a curve. Give it four tiny tasks and the largest of the four gets a higher level, although it is
tiny too. People do it as well: on one of our own plans we had put 16 of the 25 open tasks on high. And the choice is made
before anyone has opened the code, which is when least is known about how hard the task is.

## When medium isn't enough

It is almost always the task and not the effort. In this order:

1. **Split it.** A job that keeps growing is two jobs.
2. **Sharpen the check**, so the agent can tell what is still wrong.
3. **Ask the thinker** the one question that is blocking it.
4. **Have it reviewed.** Work no test can judge, such as a design, a layout or prose, needs your eyes
   (`review: yes`), not more thinking.

If you still want another effort or model for an agent, tell Claude: [The ladder](Ladder).

## The limits of this evidence

- **It holds for Opus 5.6, not for every model.** Sonnet 5.6, the coder on the Pro tier, still gains about 5 points above
  medium on FrontierCode. It runs at medium all the same, so on Pro the rule does cost something.
- **How much Opus 5.5 gained from effort depends on the test.** On FrontierCode 2.0 it climbed at every level. On our own tasks it
  passed as many at medium as at `max`.
- **Our pass is weaker than it sounds.** The checker compares instructions but can't see the tables behind a `switch`, so a
  pass can still have wrong `case` numbers. We compared the 21 functions of the plain run with the originals: 11 of our
  coders' 21 and 9 of plain Claude Code's were identical in every byte.
- **Some tasks were easier than they look.** Nine of those 21 came with notes on how that very function had been solved, and our coders read
  them. We haven't checked the other sets for such notes. Every level had the same files, so the levels still compare fairly.
- Most tasks ran once per level, and the expert's full suite twice, so a small difference in reliability wouldn't show.
- The tests sit at the ceiling for Opus: they show what higher effort costs here, not that it never helps anywhere.
- The program behind the reverse-engineering tasks has a public repository. In 15 of the 16 added tasks the score climbed
  in steps, which is what working it out looks like. The largest went from 0 to a perfect score in one go, so we can't
  rule out that the model had seen it.
- If you find a small, well-scoped task that medium keeps failing and a higher level solves, please
  [open an issue](https://github.com/Druthulu/ProjectArchitect/issues). That is the evidence that would change this page.
