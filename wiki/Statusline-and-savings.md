# The statusline and the savings

![The Project Architect statusline during a phase](https://raw.githubusercontent.com/Druthulu/ProjectArchitect/main/project-architect-3.0/docs/images/statusline.png)

This is the statusline of a Project Architect session on a real project, bfm-decomp, during its phase 3.45 on
version 3.33.1, with a task running, one of its coders waiting on a long background shell, and an external coder that
has worked for the session. It draws within a fraction of a second and refreshes every 5 seconds, so a `/model` or
`/effort` change shows within seconds.

## White and blue

Every `x/y` pair reads the same way: **white is what was used, blue is what the helpers saved**, in the same unit.
`2%/3% of 5h` means this session used 2 % of your five-hour allowance, and the work its helpers kept out of your
context would have cost another 3 %. The blue figures after them (`64% fewer`, `lasts 2.8x longer`, `2.5w`) are
savings too. Green, yellow and red judge a reading against your window (green is comfortable), and magenta is the
work your session has done.

## Line by line

**`Phase 3.45 · Struct consolidation: fold 4,112 placeholder structs into real types, casts removed · 15/28`**: the
phase, its title and where it stands (tasks done out of the plan's total). The planners write every title as a short
name and what the work does. The project and the short name title the session, so the prompt's border and the
terminal tab read `bfm-decomp · 3.45 Struct consolidation · 15/28`. It reads the mod's loop, so every view of the
project shows the same phase. While the phase is being planned it reads `Phase <n> · planning`, and `closing` while
the phase closes.

**`T22 ▶ Typing wave B1: type ~33k pointer casts in shared bodies, main, resident, md_* and ov_MAIN ◀ 1d10h · 7/11 steps`**:
the running task, its title, the time since it started (a restart doesn't reset it) and how many of its steps are
done. A long title is cut with `…`, never the time or the steps.

**`Merging the menu code's copies into one, then the lighting group`**: under it, what the task is doing now and what
comes next, in plain words. Each time a new coder starts, Project Architect asks Haiku once, with the task's plan row,
its expert's notes and the newest commits; a look costs well under a cent at API prices. The steps are a guide, not a
clock: a task often finds more work on the way, so `7/11` can become `7/12`. The final checks and the summary are always the
last step, so a running task never reads 11/11. Both appear with the task's first coder. Experts and coders never see
the count, so it can't hurry them.

The tasks that run next follow, in that order, each with its title. A line wider than the window ends in `…`.

**`◐ Run the region loop over md_* · running 2h10m · chunk 29/31 · ~14m left · 7.8 cores · coder waiting`**: a
background shell the task's coder started and now waits on, with a turning spinner. Its title is the coder's own
description of the run (`shell <script>` when it gave none). A run's progress comes from the `PROGRESS:` lines its
script prints, never from its other output; nested work (batches of keys) shows both counts, and the time left
follows the inner one. A long run goes under Project Architect's guard (`tools/pa_guard.py`): the row then also
shows the time left (from its pace, or the coder's estimate while it lasts) and the processor cores it and every
process it starts are using. A guarded run with no new count for 5 minutes turns yellow and says
`no progress for 12m`, so a run never goes quiet unseen. When every count is full and the run is still at work, the row
keeps its color and says `counts done · still working 11m`; it turns yellow, as `no output for 6m`, only when nothing new
is printed for 5 minutes either. After its main loops a run says what it's doing now, with the time left at that pace:
`13/22 checking that every function has one source · ~4m left`. One that doesn't yet is named to its coder when it ends.
The guard stops only a run that stalls (no CPU and nothing
new in its output for 10 minutes; the same count printed again isn't new), never one that just runs long; the row
turns red
(`✗ Run the region loop over md_* · stopped: …`) and one line in the conversation says so, which also reaches your
phone. Claude, experts and coders can stop a running shell themselves; when you ask Claude to pause all work, that
includes the shells (an agent is never stopped).
The coder picks up by itself when the shell ends; a shell that ended badly turns red for 2 minutes. Since 3.33.5 the
line goes when its coder has handed back, and after a restart of Claude Code (the old one's shells have ended).

**`Opus 5.6 · medium · 112.5M/∞ · 5h 0% ↻ 4h43m · 7d 48% ↻ 3d09h · fable 0%`**: Claude's model and effort, the
session's work, and your subscription's usage straight from Claude Code. The main session itself calls no model, so instead of
a context size it shows the work done: `112.5M` tokens entered the session's contexts, Claude's and every helper's,
each counted once, and `∞` because there is no window for them to fill. Then 0 % of the five-hour window, which resets
in 4 h 43 min; 48 % of the seven-day window, which resets in 3 days 9 hours; and 0 % of the separate weekly Fable
limit.

**`Pace: 0.9x · 13%/day used · 15%/day left · 34% fewer tokens than vanilla · lasts 1.5x longer`**: how you are
spending the week. `0.9x` means you use the seven-day window at 0.9 times the even pace that would last exactly to
the reset. `13%/day used` is your average so far; `15%/day left` is what you can spend each day from now and still
last to the reset. `34% fewer tokens than vanilla` is your account's saving this week: saved over paid plus saved.
`lasts 1.5x longer` is the same saving as a multiplier: the week's allowance goes 1.5 times as far.

**`Session: 2%/3% of 5h · 14%/24% of 7d · ~64% fewer · lasts 2.8x longer · autopilot`**: this session. It used 2 % of
the five-hour window and its helpers saved 3 %; of the seven-day window, 14 % used and 24 % saved. Its work used about
64 % fewer tokens than it would have without the helpers; the `~` shows while a task's expert runs, whose saving is
counted as it goes. The end of the line shows the project's [drive](How-it-works#autopilot-or-coop), `autopilot` or
`coop`.

**`External · 1796.2M tokens · $5.61 spent · $66.88 left`**: the external coders this session started (a task's coding
on OpenRouter, on your own key): the tokens they used, what they cost, and the credit left on the key. It shows only in
a session that has run one.

**`Anthropic Usage Credits · 3.1M tokens · $4.20 spent · $40.00 monthly limit`**: shown only while your account's
[usage credits](Usage-credits) pay for the work, after a limit is used up. Under it is a reminder that
[external coders](External-coders) cost much less.

**`Gateway · 2.4M tokens`**: shown only behind a [gateway](Using-a-gateway) whose replies name a model that isn't Claude: the
tokens this session's work used on such models, from the start of the session. Tokens alone; they count in no other figure.

**`Project: 0%/0% of 5h · 14%/24% of 7d · month ~0.7w/2.5w · lifetime ~1.2w/3.5w · 75% fewer · lasts 4.1x longer · 2 accounts`**:
this project, as your account sees it: nothing of the five-hour window yet; 14 % of the week used and 24 % saved.
`month ~0.7w/2.5w` counts weeks of allowance: this billing month the project used about 0.7 weeks' worth and its
helpers saved 2.5 weeks' worth; `lifetime` is the same since the project began. `75% fewer` and `lasts 4.1x longer`
cover the project's whole life, every account included, and `2 accounts` have worked on it.

**`Account: 0%/≈0% of 5h · 48%/~23% of 7d · month ~1.4w/2.5w · lifetime ≈3.6w/3.9w · 45% fewer · lasts 1.8x longer`**:
the same figures for your whole account, every project together.

**`▸▸ auto mode on · 1 shell, 1 monitor · ↓ to manage`** and the list under it (`● main`, `○ pa-coder waiting on 1
shell · …`) are Claude Code's own: its permission mode, and the session's background work.

When the loop waits on you, an alert line shows above Claude Code's line, such as `⚑ waiting on you: REVIEW.md`; model
fallbacks and a low disk show there too.

A `~` marks a figure converted through a fitted rate: a saved share on the Account line, or weeks of allowance. It
turns into `≈` when the rate is less certain: the fit is only a band, or more than a tenth of the dollars behind a
weeks figure have no rate yet. `month —` means Project Architect does not know yet which day your subscription renews; it
asks once (the Claude app shows the date under Settings → Billing), and the month figures count from that day. Every
figure is defined in
[statusline-definitions.md](https://github.com/Druthulu/ProjectArchitect/blob/main/project-architect-3.0/docs/statusline-definitions.md).

## Turning lines off

The Pace, Session, External, Anthropic Usage Credits, Gateway, Project and Account lines, and the running task's steps,
each have a switch under `statusline.show` in `~/.claude/usage-ledger/config.json`, where Project Architect lists all eight:

```json
"statusline": {
  "show": {"pace_line": true, "session_line": true, "project_line": true, "account_line": true,
           "external_line": true, "credits_line": true, "gateway_line": true, "steps_line": true}
}
```

Set one to `false` to hide that line. With `steps_line` off, the steps and the line under the task are gone and Haiku
isn't asked. The statusline picks the change up at its next refresh, within seconds, in
every open session. Everything else on the statusline always shows.

## What the savings figures mean

Project Architect shows two kinds of numbers: what was counted, straight from the API's usage figures, and what was
modeled from those counts under a stated assumption.

**What is counted.** A helper (a retriever, a coder, an expert) reads material its parent never has to see. For
each helper run the ledger counts the tokens kept out of the parent's context: the API-measured growth of the
helper's context, times the share of that growth that was tool results, minus the answer it returned. Scripts that
read or edit a file on an agent's behalf add a credit of their own: the carry of the file they read or wrote, plus
the text an `Edit` would have had to send, net of what the script printed. Reading Project Architect's own journal
counts nothing: a plain session would have no journal to read.

**The saving you see: the carry model.** A token that entered the parent's context would have been re-read with
every later request of the session. The carry model prices that: each kept-out token is re-read at the cache-read
price on every later request, written once at the one-hour cache-write price and again after a cold gap, inside
one 1M-token window that starts over when it would overflow; the helper's own starting context is subtracted. The
definition's version is `vanilla-net-v4`, and `pa_ledger.py report` names it beside the kept-out counts. This is
the figure behind every blue value on the statusline. The one assumption is the 1M window, so the report also walks
the same figure at 450k and 200k.

**The replay: a second, separate model.** `pa_ledger.py report` also replays every request of your account as if
it had all been one monolithic session (`pa/replay.py`), under stated assumptions about the cache lifetime, the
starting context and the handoffs. It also charges two Claude Code features that session would have paid for, each
priced from a measured run: a prompt suggestion after every main-loop turn, and a compaction wherever its context
would overflow. The Task tools, the session recap and idle compaction are left out, because nothing measures them.
It answers a different question: what the same work would have cost without the harness's shape.

**Why the two are never added.** The replay is a counterfactual whose assumptions can be tuned, and folding it
into the headline would let the harness flatter itself. Its monolithic context also already contains the kept-out
tokens, so adding the two would count them twice (spec decision D39). They are shown apart, and they check each
other: over the author's billing period from 2026-09-10 up to 2026-09-25, the carry figure came to $528 and the
replay to $771.

**Dollars and allowance.** Dollars are API list prices from `pa/prices.py`, applied to every request the ledger
records. On a subscription they are a yardstick, not a bill, so the statusline converts them into a share of your
five-hour and seven-day allowance through a rate fitted to your own account's usage, each week at its own rate.

**Promotions.** When Claude Code shows a usage promotion on its usage bar (Holiday 2026: up to 2x usage until
January 3), Project Architect records it at the next session start and keeps the windows it covers apart from
full-rate ones. During and after a promotion, the share of your allowance a dollar takes is measured against
windows that ran at the same rate. A new window also trusts its own early reading over the previous window's rate
once the two clearly disagree. `pa_ledger.py doctor` names a running promotion.

**A new model gets its price by itself.** Once a day, Project Architect checks every model your sessions used in the
last 30 days. A model with no price of its own (a new release priced like an older one, or not priced at all), or
one whose cost differs from Claude Code's own record, is looked up on Anthropic's pricing page. The price is kept only
when it follows Anthropic's usual ratios between input, cache and output prices and matches Claude Code's own record.
Then that model's past requests are repriced, and the next session start tells you in one line. `pa_ledger.py doctor`
lists any model still without a price, and every price learned this way, until a release includes it.

**What no figure counts.** Project Architect's install turns off Claude Code's Task tools and its session recap. Both
save tokens, but the ledger has nothing to count them from, so no figure includes them:
[savings the ledger can't see](Uncounted-savings).
