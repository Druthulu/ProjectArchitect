# Usage limits and the buffer

Your Claude subscription has two limits: one for every 5 hours, and one for the week. Project Architect pauses its work before either is
used up, so there is always a little left for you to talk to Claude. After the reset, the work goes on by itself.

## What happens near a limit

1. **At 98 % the running task pauses.** Its expert finishes the change in hand, saves its progress and hands over. Nothing is
   killed. The last 2 % is the buffer.
2. **The main session says so,** with the time: "T7 paused with its progress saved: 98% of the 5-hour limit is used. Resumes at 18:52."
   The statusline shows "paused until 18:52".
3. **You can go on talking to Claude.** What you ask for in the chat is still done, inside the buffer.
4. **Two minutes after the reset a fresh expert goes on** from the saved progress. You don't have to do anything.

This is the same for the 5-hour limit and the weekly limit. If a task can't stop in time and the limit is reached, it is held too, and
goes on after the reset from what it had saved.

A small buffer can be gone quickly. On a busy project, 10 minutes of work can use 4 % of the 5-hour limit or more. If you often find it
empty, make it bigger.

## When a new task starts

A task that starts just before the limit would be paused right away. So a new task needs some room in the 5-hour limit, on top of the
buffer. One task is a bigger part of a smaller limit, so the room depends on your subscription tier:

| Tier | Room for a new task | With the 2 % buffer, new tasks start until |
|---|---|---|
| Pro | 10 % | 88 % |
| Max | 5 % | 93 % |
| Ultra | 2 % | 96 % |

With another tier, such as Team, the numbers for Max count. The weekly limit has only the buffer. If your account has no 5-hour limit,
nothing is checked for it.

Until version 3.38.0, new tasks waited at 90 % of the 5-hour limit on every tier, a running task was never paused, and the weekly limit
had no buffer.

## Change the buffer

Tell Claude, for example "keep 5 % of the 5-hour limit for me" or "no buffer for the week". It counts at once, in this project. An
important project can so use more of your limit than the others.

By hand, in the project's folder:

```bash
python ~/.claude/pa3/pa_ledger.py limits show
python ~/.claude/pa3/pa_ledger.py limits set --5h 5 --7d 2
```

Each number is a percentage from 0 to 50. They are stored in the project's `.claude/pa.json`:

```json
"usage_buffer": { "5h": 5, "7d": 2 }
```

## Going on past the weekly limit

If your account has Anthropic Usage Credits, a project can go on with them when the week is used up:
[Anthropic Usage Credits](Usage-credits). It's off unless you turn it on.

## The Fable limit

Max and Ultra have a weekly limit of their own for Fable. When it is used up, new agents that run on Fable start on Opus 5.6 instead, at
the same effort. One line says so, and they go back to Fable after the reset. A task whose expert was on Fable goes on with a fresh one.
With [usage credits](Usage-credits) turned on, agents stay on Fable and the credits pay.

## Behind a gateway

A gateway in front of Claude Code that handles the limits itself can turn the buffer and the switch from Fable off for a project:
[Using a gateway](Using-a-gateway).
