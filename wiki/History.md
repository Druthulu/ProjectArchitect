# History: what 2.0 cost and why 3.0 exists

Project Architect 2.0 ran its method in the main Claude Code session: the plan, the rules registry, the in-progress
phase file, the cookbook and the ops notes all sat in or next to the load order, and every request re-sent them.
Measured on two real projects in September 2026, TerrainDiffusion7DTD on 2.0 and Vantage, still shaped like 1.x, the
average context per request was 459k and 547k tokens. The living files had grown without bound: phase files of 161 to
302 KB, rules registries of 103 KB and 324 KB, cookbooks of 226 KB, 306 KB and 3.6 MB. What Claude Code injected
into those sessions (prompt snapshots, reminders, instructions) came to 79k and 140k tokens, re-sent with every later
request. By Claude Code's own cost figures, at API list prices, the three projects' pre-3.0 sessions from late August
came to $4,197 (Vantage, 38 sessions), $4,000 (TerrainDiffusion7DTD, 28) and $14,400 (bfm-decomp, 52).

3.0 moves each role into its own small context and measures itself. The acceptance record of the first 3.0 design
compares that baseline with pa3-calc, a small trial project, run through that design's router while phases 3.1 to 3.3
were built:

| Measure | Baseline: TerrainDiffusion7DTD, Vantage | pa3-calc: phase 3.1 / 3.2 / 3.3 | Target |
|---|---|---|---|
| Average context per request (experts) | 459k / 547k | 47.1k / 68.6k / 48.0k | ≤150k |
| An expert's starting context (median) | 100–300k | 13.9k / 14.5k / 15.1k | ≤40k |
| Bash output per expert run (median) | ~140k per session | 6.0k / 14.1k / 5.4k | ≤30k |
| Task-tool reminders | 35–50 per session | 0 / 0 / 0 | 0 |
| Cost per request | $0.35–0.42 | $0.110 / $0.102 / $0.076 | ≤$0.10 |
| Cache prefix rewrites after a run's first request | 1–4 | 30 / 2 / 6 | 0 |
| A retriever's starting context (median) | 25–50k | 8.2k / 8.1k / 9.2k | ≤6k |

Read the table for what it is. The baseline is not plain Claude Code: it is two sessions of Project Architect itself,
with the heavy load orders above, TerrainDiffusion7DTD on 2.0 and Vantage shaped like 1.x. The other column is a trial
project under the first 3.0 design, whose separate Sonnet router session version 3.24 replaced with code. Project
Architect as it ships today was not measured against this baseline. For a measured before-and-after on a real
project, bfm-decomp, see [Real-life numbers](Real-life-numbers).

The table's last two rows missed their targets, as did the router's context at the phase end and the locking of every
live savings row, and they became later phases' work: 3.8 cut the retrievers' bodies and the router's own outputs,
and 3.9.5's warmer keeps caches from expiring while agents wait; 3.15 measured it on the first live projects, found
its relayed pings dearer than the rewrites they saved on Opus experts, and moved experts to the one-hour cache; 3.28.8
set how long each kind of agent is kept warm from Project Architect's own history of waits
([Keeping caches warm](Warming)). The full record, every row with its method, is the verification record, kept with
the build history rather than in the package. Its sharpest contrast needs no baseline at all: while 3.0 was being
built, this repository's own sessions also worked the 2.0 way, by hand, in the same weeks and by the same developer,
and averaged 505k to 591k tokens of context per request.

2.0 is retired: it is no longer supported or distributed.
