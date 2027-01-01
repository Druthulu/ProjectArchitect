# Keeping caches warm

Claude Code keeps each agent's context in a prompt cache, so its next request reads that context cheaply instead
of paying to write it again. The cache lasts **5 minutes** after the agent's last request for a coder, and
**1 hour** for an expert and for Claude. An agent that waits longer than that pays to write its whole context again
on its next request, or Project Architect starts a fresh agent in its place.

Warming is the mod sending a waiting agent a one-character message, a dot, shortly before its cache would expire.
The agent answers by ending its turn with a dot. That one small request reads the cache and keeps it alive for
another 5 minutes or another hour.

## The rule

A ping is worth sending while the wait is more likely to end soon than the ping costs compared with going cold.

- **A ping is cheap.** It reads the agent's context once, at a twenty-fifth of the price of writing it on the
  5-minute cache and a fortieth on the 1-hour cache, plus a few tokens of reply.
- **Going cold is not.** A coder writes its whole context again. An expert is replaced by a fresh expert seeded
  with the task's progress notes (a median $0.37 to get back to work). Claude is replaced by a fresh Claude seeded
  from the journal and Claude's records (about $0.46).

Project Architect set each limit from its own history: how long agents' waits actually lasted, and how likely a wait
that had already run long was to end in the next half hour or hour.

## The limits

| Agent | Cache | Ping | Kept warm for up to | After that |
|---|---|---|---|---|
| A coder waiting on its own background shell | 5 min | about every 4.5 min (due 4 min after its last request) | **2.5 hours** (33 pings) | it doesn't get that far with a run under Project Architect's guard: it [hands the run over](#runs-that-outlast-the-coder) first. With any other shell, it writes its context again when the shell's end wakes it |
| An expert | 1 hour | every 55 min | **12 hours** (12 pings); 7 hours past a 250k context | a fresh expert with the task's progress takes over; a coder still at work reports to it |
| Claude, under 100k context | 1 hour | every 55 min | **12 hours** | a fresh Claude, seeded from the journal and its records, takes your next message |
| Claude, 100k to 125k | 1 hour | every 55 min | **6.5 hours** | the same |
| Claude, 125k to 175k | 1 hour | once, at 55 min | **about 2 hours** | the same |
| Claude, 175k and up | 1 hour | none | its free hour | the same |

**Coders.** Of the 40 background-shell waits in Project Architect's history, 82% ended within an hour, and all but one
overnight job within about 2 hours 10 minutes. Half an hour of pings costs about a third of a cold rewrite, whatever the
coder's size, because both grow with its context. So warming pays until about 2.5 hours.

**Experts.** Of the 44 expert waits that outlasted the 1-hour cache, every one ended, the longest after 9.2 hours.
Even after 4 to 6 hours, about a quarter of those still waiting ended in each following hour, while an hour of
warming costs 3% to 18% of a fresh start. 12 hours also covers a question asked in the evening and answered the next
morning.

**Claude.** A fresh Claude is cheap and starts lean, and Claude reads its whole context again with every message.
After a long pause, a big Claude costs more to keep than to replace.

## Runs that outlast the coder

Some runs take longer than a coder can be kept warm. Claude Code wakes the agent that started a shell when the shell ends,
so the coder would wake cold and write its whole context again. Since 3.37.3 the run changes hands before that:

1. The coder is pinged as usual while Project Architect reads the run's own progress.
2. After three pings, about a quarter of an hour, that progress says how long the run still needs. When that is longer than the pings
   that are left, or when the coder is at its last ping, it is told to hand over. A run can print more than one count, say `keys 0/566` and
   `plans 53/374`. While the first is still at 0, nothing shows how the two belong together, so no time left is shown. The coder then hands
   over only when the count that is moving needs longer by itself than the pings that are left.
3. While it is still warm, the coder commits, writes down where things stand and lets go of the run. The run goes on.
4. The task's expert waits for it. An expert's cache lasts an hour, so its waiting costs about a ninth of a coder's.
5. When the run ends, the expert is woken, and a fresh coder does what is left.

An estimate alone never decides this. On bfm-decomp, of 25 runs expected to take over 2.6 hours, 4 took over 1.9.

A message can't wake a cold coder either: Project Architect refuses it and tells the sender to brief a fresh one. Two cases remain:
a long shell started without the guard, or by a version before 3.37.3, which can't change hands, and several commands sent in one reply that together pass 5 minutes.

## A command a coder waits for

While a coder waits for a command inside its turn, no ping can reach it. So since 3.40.0 that wait ends by itself a little under 5 minutes after the
coder's last request, before its cache does. Claude Code moves the command to the background, where it keeps running; the coder ends its turn, is pinged
as in any other wait, and goes on when the command ends. Nothing is stopped. If the same reply held another command after it, that one waits too, so it
doesn't start on half-finished results. Experts and Claude have a 1-hour cache and keep their own limits.

On bfm-decomp, in the week of December 22, 2026, 148 such waits went cold and 32 million tokens were written again. Of 290 waits that ended within
310 seconds, none did.

## What it saves

- On the six coder waits after 3.28.7 in two live projects, warming would have cost $0.34 against $1.66 going cold.
- On the 44 expert waits in Project Architect's history, the 12-hour limit costs $1.64, against $3.69 with the earlier
  size rule and $31.42 with no warming.

Warming does not always pay. A gateway vendor's study of 30 days of the traffic through its gateway
([Requesty](https://requesty.ai/blog/claude-5-minute-prompt-cache), 2026-12-01) found that adaptive keep-alive pings
cut net cost by 8% to 9%, but cost more than they saved in 43% to 52% of long sessions. A ping pays only when the
wait ends soon enough, and that is what the limits above are for: each role gets a fixed budget of pings, set from
Project Architect's own history (a coder 33 pings over about 2.5 hours, an expert 12, Claude fewer as its context
grows, and none from 175k), and past it the agent goes cold.

## One long task, measured

The hardest case so far is one task on bfm-decomp (November 25 to December 22, 2026): 105 coder runs under 13 expert
runs, one after another, most of their time spent waiting on long shells. The usage ledger booked $725 for them.

| | Worked | Waited | Pings | Cost of the pings |
|---|---|---|---|---|
| Coders (5-minute cache) | 37 hours | 275 hours | 2,079 | $63 |
| Experts (1-hour cache) | 14 hours | 249 hours | 170 | $7 |
| **Together** | **51 hours** | **524 hours** | **2,249** | **$70** |

The hours overlap: an expert is usually waiting on a coder that is itself waiting on a shell.

- **The price of waiting:** $70 is about a tenth of the task's bill, and about 5% of one week of that account's allowance.
- **What it saved:** the same requests priced without pings come to about $125 more, after paying for the pings.
- **What it missed:** 74 waits still went cold, for about $49. Most were commands a coder ran in the foreground, where
  its turn never ends and no ping can reach it (since 3.40.0 they move to the background in time).
- **An hour of waiting costs an expert about a ninth of what it costs a coder** ($0.045 against $0.40), because the
  1-hour cache needs a ping every 55 minutes instead of every 4.5.
- **The 1-hour cache isn't the answer for coders.** Writing to it costs 60% more. It would have saved about 2% on this
  task, and made the coders of ordinary tasks, which rarely wait, about 15% dearer.

**Against one long session.** The same requests, priced as a single Claude Code session on the 1-hour cache with no
pings, come to $1,520 to $1,790 when it fills to 1M tokens, and $1,010 to $1,130 when it compacts at 500k. That is a
model, not a run: it assumes one session would need the same number of requests. Most of the difference is not warming
but context size: a 1M session reads about half a million tokens again on an average request, a coder on this task about
135,000. Warming makes the long waits cheap; small contexts make the work cheap.

## How it works

- The mod checks every 30 seconds. A coder is pinged only while it waits on a background shell of its own with its
  turn ended. An expert is pinged while it waits on a coder, a shell or your answer to its question. Claude is
  pinged while it is idle. Nobody is pinged while working, or while their task is stopped.
- The ping is a dot, and the agent answers by ending its turn with a dot. If Claude Code then asks it for a report,
  it hands back a dot. A ping's answer is never filed in the journal, and the terminal doesn't show it. The Claude app
  does show a small row for it ([below](#what-you-see-in-the-claude-app)).
- A real turn (a report, your message, a shell ending) starts the count over. Claude's filing turn (writing down
  what a conversation settled, after 15 quiet minutes) refreshes the cache like a ping and does not start the
  count over.
- Nothing Project Architect sends goes to an expert or a Claude whose cache has expired: a fresh one takes the
  message instead (since 3.36.13 this includes an expert you stopped before its first turn ended). One delivery is
  Claude Code's own: a helper's report reaches the agent that started it, warm or not.
- Each ping is recorded in the usage ledger as a `warm_ping` event, with what it cost and the rewrite it avoided.

## What you see in the Claude app

When you follow a session from your phone (Remote Control), every ping leaves a row that says `‹warmer ping›`
(`‹sent›` before 3.37.3). In the terminal Project Architect hides these rows, but it can't hide them in the app.

**Why there is a row at all.** When an agent has answered its ping, Claude Code tells the main session, and that starts a
turn there. Left alone, that turn would go to a model and cost usage. So Project Architect answers it itself, with a short
placeholder. A `‹sent›` row is the same thing after a helper's report or your own message.

**How often.** While a coder waits on a long shell, about every 4.5 minutes, up to 33 times. Over one day on bfm-decomp, 148 of
236 such rows came from pings. They are harmless: no model ran for them, and the work isn't affected.

**There is no good way to remove them today.** We tried each of these on a phone and in the terminal (Claude Code 2.1.357, December 2026):

| Instead of the placeholder | In the app | In the terminal |
|---|---|---|
| Refuse the message, so no turn starts | nothing | a line for every ping, which can be shortened but not hidden |
| Answer with no text | a "Received message from subagent" row | not compared; Claude Code also asks for the answer again |
| Answer with an invisible character code | an empty row with its buttons, taller than the placeholder | not compared |

Each one moves the clutter or makes it bigger. If Claude Code gives mods a way to take such a message silently, we'll use it.

## How it was checked

- **A simulated run** drove the mod's own code on a mock clock, answering each ping as an agent would:
  - a coder: 33 pings, 4.5 minutes apart, warm for 2.56 hours, never more than 4.33 minutes after its last request;
  - an expert: 12 pings, 55 minutes apart, warm for 12 hours (7 pings and 7.4 hours past 250k);
  - Claude: 12, 6, 1 and 0 pings at 60k, 110k, 150k and 200k.
- **In real use**, 26 pings to coders that landed 4.2 to 4.6 minutes after their previous request, and all 22 expert
  and Claude pings after 3.28.7, read the cache rather than writing it again.
