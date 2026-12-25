# Anthropic Usage Credits

Usage credits are Anthropic's own way to keep using Claude after a limit of your subscription is used up. You buy them in your Claude
account, and every request is then billed at API prices ([Anthropic's page](https://support.claude.com/en/articles/12429409-manage-usage-credits-for-paid-claude-plans)).
Project Architect doesn't use them unless you say so.

## Turn them on

1. **In your Claude account:** type `/usage-credits` in Claude Code, or open Settings > Usage on claude.ai. There you buy credits and set
   a monthly limit and the refill. Project Architect never touches these.
2. **In the project:** tell Claude "use my usage credits in this project". By hand:

```bash
python ~/.claude/pa3/pa_ledger.py limits set --credits yes
```

It is stored in the project's `.claude/pa.json` as `"anthropic_usage_credits": true`, and it counts at once. If work is paused at the
weekly limit, it goes on.

## What changes

| | 5-hour limit | Weekly limit |
|---|---|---|
| Credits off (the default) | pauses at 98 % | pauses at 98 % |
| Credits on | pauses at 98 % | goes on, and credits pay from 100 % |
| Credits on, but off or used up in your account | pauses at 98 % | pauses at 98 % |

- Credits only start at 100 %, so there is no [buffer](Usage-limits) for the week when they are on.
- The 5-hour limit is a short wait, so work still pauses there.
- When your credits run out, work pauses until the weekly reset.
- Agents on Fable stay on Fable when its own limit is used up.

## What you see

- When credits start to pay, Claude tells you once.
- The statusline shows a line of its own:

  `Anthropic Usage Credits · 3.1M tokens · $4.20 spent · $40.00 monthly limit`

  It counts the work on this computer since the limit was used up. An agent's work is added when its turn ends. The cost is worked out
  by Project Architect from API prices, so your bill can differ a little. The monthly limit is the one you set in your account.
  When Anthropic reports your balance, the line shows that instead, as "$15.80 left". You always see your balance under Settings > Usage
  on claude.ai.

## What you have spent

Ask Claude "what have I spent on usage credits?", or look it up yourself:

```bash
python ~/.claude/pa3/pa_ledger.py limits spent
```

It lists every month and project on this computer, with the tokens and the cost. The count is kept for good, also after a limit resets. It
works as it does for [external coders](External-coders): what credits pay for is booked on its own, so it never counts as use of your
subscription in the other figures.

Next to it stands what Anthropic says you spent this month, on all your devices. That figure can be an hour or more behind.

**Fast mode counts too.** Claude Code's `/fast` is always paid from credits, at twice the normal price, even while you have usage left. It's
counted at that price since version 3.38.1.

## They cost a lot more than your subscription

- **Every token is billed.** On a subscription, the same work is part of the price you already pay.
- **Caches live 5 minutes instead of an hour.** Claude Code does that on credits, so waiting costs more. Project Architect
  [keeps caches warm](Warming) by the shorter time then.

**[External coders](External-coders) are a cheaper way to go on.** They run a task's coding on a model such as DeepSeek, on your own
key. In our bench the same tasks cost about 4 to 30 times less than on Opus: $0.10 instead of $3.30 for the light ones, $1.64 instead of
$17.10 for the hard ones. The expert that leads the task still runs on Claude.

## Good to know

- **The setting is about Project Architect's tasks.** If credits are on in your account, Claude Code uses them for anything past a
  limit, your chat included, whatever this setting says. If you don't want that, turn them off in your account.
- **With the setting off and credits on in your account,** a few minutes of work can still be billed: a task that didn't stop before 100 %, or an
  agent on Fable in the minutes before Project Architect sees that the Fable limit is used up.
- **These aren't the monthly API credits** that come with Max and Ultra. Those pay for the Agent SDK and `claude -p`, not for Claude Code
  ([more](External-coders#on-your-subscriptions-monthly-api-credits)).
