# Real-life numbers

bfm-decomp is a long reverse-engineering project. It ran seven weeks on Project Architect's previous generation
(Jul 27 – Sep 13, 2026), one long main conversation with subagents beside it, and ten weeks on 3.0 (Sep 29 –
Dec 7, 2026). It is one developer's project, measured after the fact from what Claude Code itself recorded.

This page is the long version of the README's before-and-after table. How Project Architect sits beside other
methods is on [How it compares](How-it-compares).

## How it was measured

- **Every request, counted once.** The count covers every API request in Claude Code's own transcripts for the
  project: 94 session files and 9,865 subagent files. Each response is counted once, by its message id.
  - From week 42 the session you type into ran no model: the mod answered it. Its 19,924 one-token placeholder rows
    are left out of the request counts.
- **Priced twice.**
  - At each request's date, with the price table Project Architect itself uses, which reproduces Claude Code's own
    cost figure.
  - Again with both eras at Opus 5.5 list prices, so the price change between them can't flatter either side.
  - Each request records its own split of 5-minute and 1-hour cache writes, so no cache lifetime had to be assumed.
- **Cross-checked against the ledger.** Project Architect's usage ledger, priced with the same table, gives:
  - $24,548 for the previous era, against this count's $24,549;
  - $2,887 for the 3.0 era, 3% above this count's $2,797.

  The ledger also holds $3,088 of previous-era cost that Claude Code counted but no transcript holds, so Claude
  Code's own total for that era is about $27.6k. The tables leave it out, which makes the previous era look cheaper,
  not dearer.
- **Usage limits** come from the messages Claude Code writes into a transcript when a limit is hit, one event per
  reset time.

The two models that matter, in dollars per million tokens:

| | Input | 5-minute cache write | 1-hour cache write | Cache read | Output |
|---|---|---|---|---|---|
| Opus 5, most of the previous era | 5 | 6.25 | 10 | 0.50 | 25 |
| Opus 5.5, nearly all of 3.0 | 4 | 5 | 8 | 0.20 | 20 |

Opus 5.5's rates match Anthropic's [pricing page](https://platform.claude.com/docs/en/about-claude/pricing) (read
2026-12-09). Opus 5 was 44–93% of each previous-era week's cost; the rest was Sonnet 5, Fable 5 and 5.1, and Haiku
4.5.

## The headline

| bfm-decomp | Previous generation (Jul 27 – Sep 13, 2026) | Project Architect 3.0 (Sep 29 – Dec 7, 2026) |
|---|---|---|
| Context per request in the conversation you talk to | 516k tokens | 107k tokens (Claude, the partner) |
| Cost per request | $0.070 | $0.046 |
| Spend per active week | $2,384 | $316 |
| Cost per commit | $4.38 | $1.27 |
| 5-hour usage limits hit | 25 in 7 weeks | 0 in 10 weeks |

- **The conversation you talk to** was the main session in the previous era (27,325 requests) and Claude, the
  partner, in 3.0 (2,678 requests). 516k is in line with the 459k and 547k measured on two other projects of the
  previous generation ([History](History)).
- **The money rows are at Opus 5.5 prices.** At each era's own prices, a request cost $0.102 against $0.046, an
  active week $3,507 against $311, and a commit $6.45 against $1.25.

## Before and after, in full

The previous era had 7 active weeks and 3.0 had 9. "Each era's prices" means each request priced at its own date.

| Measure | Previous generation | 3.0 | Change |
|---|---|---|---|
| API requests | 239,772 | 61,388 | |
| Requests per active week | 34,253 | 6,821 | −80% |
| Cost, at each era's prices | $24,549 | $2,797 | |
| Cost per active week, at each era's prices | $3,507 | $311 | −91% |
| Cost per active week, at Opus 5.5 prices | $2,384 | $316 | −87% |
| Cost per request, at each era's prices | $0.102 | $0.046 | −55% |
| Cost per request, at Opus 5.5 prices | $0.070 | $0.046 | −33% |
| Average context per request, every agent | 151k | 120k | −20% |
| Median context per request | 87k | 107k | +23% |
| The conversation you talk to: requests, average context, cost per request | the main session: 27,325, **516k**, $0.366 | Claude: 2,678, **107k**, $0.047 | −79% context |
| Its share of the cost | 40.7% | 4.5% for Claude, plus 1.3% for the main session | |
| Subagents' average context | 104k (workflow workers 96k, general-purpose agents 169k) | 119k (coders 128k, experts 117k, the planner 144k, retrievers 26–30k) | |
| Cache reads, share of tokens | 96.9% | 97.6% | about the same |
| Output, share of tokens | 0.63% | 0.39% | |
| Output, share of cost | 18.9% | 19.7% | about the same |
| Cache reads, share of cost | 59.0% | 51.4% | |
| Cache writes (5-minute and 1-hour), share of cost | 22.0% | 28.9% | |
| Commits | 3,805 (544 a week) | 2,242 (204 a calendar week) | |
| Cost per commit, at each era's prices / at Opus 5.5 prices | $6.45 / $4.38 | $1.25 / $1.27 | −81% / −71% |
| Phases closed | 8, for $23,322 ($2,915 each) | 7, for $886 ($127 each); one more open 25 days, $1,910 so far | weak: phases differ widely in scope |
| 5-hour limit hits | 25 | 0 | |
| Weekly limit hits | 6 | 2 | |

The phases row is weak: in the previous era one phase took 21 days and $12.8k, another 0.2 days and $40. 3.0 also
closed 91 tasks in those seven phases, but the previous era kept no comparable task ledger, so tasks can't be
compared.

## Week by week

Weeks are ISO weeks, named by their Monday. Cost per request and per commit are at each era's prices. In week 40,
3.0's first design still ran a router model in the main session; from week 42 the main session ran no model.
Repricing at Opus 5.5 treats every request as an Opus 5.5 request, so 3.0's Haiku retrievers cost a little more
that way.

| Week of | Era | Requests | Cost, each era's prices | Cost at Opus 5.5 prices | Cost per request | Average context | Cache reads, % of tokens | Output, % of tokens | Main session: requests / average context | Commits | Cost per commit |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Jul 27 (W31) | previous | 12,737 | $1,953 | $1,080 | $0.153 | 204k | 97.6 | 0.53 | 3,217 / 558k | 296 | $6.60 |
| Aug 3 (W32) | previous | 25,422 | $2,949 | $2,019 | $0.116 | 188k | 97.4 | 0.56 | 3,265 / 583k | 182 | $16.20 |
| Aug 10 (W33) | previous | 61,589 | $4,523 | $3,725 | $0.073 | 110k | 96.2 | 1.02 | 3,397 / 488k | 900 | $5.03 |
| Aug 17 (W34) | previous | 32,724 | $2,377 | $2,047 | $0.073 | 104k | 95.7 | 1.16 | 1,778 / 432k | 163 | $14.58 |
| Aug 24 (W35) | previous | 47,817 | $3,716 | $2,901 | $0.078 | 127k | 96.1 | 0.52 | 3,569 / 509k | 748 | $4.97 |
| Aug 31 (W36) | previous | 39,188 | $5,572 | $3,137 | $0.142 | 193k | 97.1 | 0.40 | 6,953 / 503k | 687 | $8.11 |
| Sep 7 (W37) | previous | 20,295 | $3,458 | $1,777 | $0.170 | 248k | 98.2 | 0.36 | 5,146 / 517k | 829 | $4.17 |
| Sep 14 and 21 (W38, W39) | none | 0 | $0 | $0 | – | – | – | – | – | 0 | – |
| Sep 28 (W40) | 3.0, router | 5,477 | $163 | $164 | $0.030 | 82k | 97.2 | 0.09 | 937 / 152k | 358 | $0.46 |
| Oct 5 (W41) | 3.0 | 0 | $0 | $0 | – | – | – | – | – | 1 | – |
| Oct 12 (W42) | 3.0 | 6,367 | $178 | $184 | $0.028 | 87k | 97.7 | 0.04 | no model | 268 | $0.66 |
| Oct 19 (W43) | 3.0 | 641 | $25 | $26 | $0.039 | 82k | 96.6 | 0.38 | no model | 60 | $0.42 |
| Oct 26 (W44) | 3.0 | 0 | $0 | $0 | – | – | – | – | – | 0 | – |
| Nov 2 (W45) | 3.0 | 3,164 | $117 | $129 | $0.037 | 72k | 95.8 | 0.82 | no model | 203 | $0.58 |
| Nov 9 (W46) | 3.0 | 13,362 | $634 | $652 | $0.047 | 108k | 97.1 | 0.62 | no model | 604 | $1.05 |
| Nov 16 (W47) | 3.0 | 20,616 | $1,079 | $1,085 | $0.052 | 147k | 97.9 | 0.36 | no model | 327 | $3.30 |
| Nov 23 (W48) | 3.0 | 7,102 | $367 | $367 | $0.052 | 137k | 97.7 | 0.36 | no model | 216 | $1.70 |
| Nov 30 (W49) | 3.0 | 4,090 | $213 | $218 | $0.052 | 138k | 97.8 | 0.41 | no model | 195 | $1.09 |
| Dec 7 (W50, one day) | 3.0 | 569 | $21 | $22 | $0.038 | 111k | 98.3 | 0.29 | no model | 10 | $2.15 |

## Usage limits

| | Previous generation (7 weeks) | 3.0 (10 calendar weeks) |
|---|---|---|
| 5-hour limit hits | 25: 2, 3, 2, 6, 10 and 2 in weeks 32 to 37 | 0 |
| Weekly limit hits | 6 | 2 (Oct 23 and Nov 20) |
| Fable model limit hits | 2 | 0 |
| Server rate limits | 5 | 0 |

In the 3.0 era the statusline's readings cover 193 five-hour windows: none reached 100%, and 6 reached 90% or
more. The ledger has no window readings before 2026-09-13, so the previous era can't be compared this way.

## What changed besides Project Architect

1. **Different work.**
   - The previous era matched functions to 100% byte-identity, with a large fan-out of Claude Code workflow
     workers: 188,634 worker requests, 46% of that era's cost.
   - 3.0's weeks went to readability: types and structs.
   - There is no shared unit of output across the eras, and requests per week fell 80%.
   - The developer was also building Project Architect in those weeks: weeks 41 and 44 had no bfm-decomp usage, and
     week 43 cost $25.
2. **The model price change.**
   - Opus 5 gave way to Opus 5.5, whose cache reads are 60% cheaper ($0.50 to $0.20 per million), and cache reads
     are 97% of the tokens.
   - Repricing both eras at Opus 5.5 removes most of that: the drop in cost per request shrinks from 55% to 33%.
   - The previous era also ran Fable 5, whose cache reads cost $1.00 per million.
3. **A shift in cache lifetimes.**
   - In both eras the conversation you talk to wrote 1-hour caches.
   - The previous era's subagents wrote 5-minute caches. In 3.0, experts and Claude write 1-hour caches, and coders
     5-minute ones ([Warming](Warming)).
   - Cache writes rose from 22% of the cost to 29%.
4. **Accounts and plans.**
   - The ledger puts the previous era on one Ultra account (Max 20x at the time). That attribution was filled in
     later, so it is likely but not certain.
   - The 3.0 era ran on two Max accounts (Max 5x at the time), a plan a quarter the size, shared with the building
     of Project Architect itself.
   - Project Architect's usage-limit hold can pause work before a limit is hit, so a hit it prevented never shows in
     a transcript.
5. **Commit granularity.** The previous era had bursts of automated one-function commits: 900 in week 33. In 3.0,
   coders commit each step of a task.
6. **External coders.** In the 3.0 era, 17,868 requests went to [external coders](External-coders) (DeepSeek and
   MiniMax through OpenRouter), for $11 in cash. They aren't in Claude Code's transcripts, and they aren't in the
   tables.

This is one developer's project, not a controlled trial.

## Measured and modeled

The figures on this page are measured: the usage field of every request in Claude Code's transcripts, times list
prices. No one has run the same work in plain Claude Code or in another workflow.

The saving figures on the statusline are modeled. The ledger counts the tokens Project Architect's helpers kept out
of their parents' contexts, then prices what a plain session would have paid to carry them, under a stated
assumption ([Statusline and savings](Statusline-and-savings)). Nothing on this page uses those figures.
