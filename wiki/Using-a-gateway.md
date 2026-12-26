# Using a gateway

Some people put a gateway between Claude Code and the model providers: a program on their computer, or a service, that answers
as Anthropic's API does and sends each request on to a model it picks, often another company's once a Claude limit is used up.
Project Architect works behind one, but it is built and tested on Claude.

**Read Anthropic's word first.** Anthropic supports pointing Claude Code at a gateway, but it
"doesn't support routing Claude Code to non-Claude models through any gateway"
([Anthropic's gateway page](https://code.claude.com/docs/en/llm-gateway)). Its terms also don't allow a third-party tool to carry
the sign-in of your Claude subscription ([Claude Code's legal page](https://code.claude.com/docs/en/legal-and-compliance)). Check
both, and your other providers' terms, before you set one up.

## Set it up

1. **Tell Project Architect that your gateway handles the usage limits.** Tell Claude "my gateway handles usage limits". By hand:

   ```bash
   python ~/.claude/pa3/pa_ledger.py limits set --gateway on
   ```

   It is stored in the project's `.claude/pa.json` as `"gateway_limits": true`. It is off by default, and it counts at once.
2. **Give your gateway a route for every model Project Architect asks for.** Each agent asks for its model by its Claude name, so
   a gateway that routes by model name needs a group, an alias or a route under each of these names:

   | Claude subscription tier | The names |
   |---|---|
   | Pro | `claude-opus-5-6`, `claude-sonnet-5-6`, `claude-haiku-5-5` |
   | Max and Ultra | `claude-opus-5-6`, `claude-haiku-5-5`, `claude-fable-5-2` (the deep thinker alone) |

   - Claude, the agent you talk with, runs on the session's own model.
   - Claude Code itself asks for a small model for its own work, such as titles.
   - [Your own ladder](Ladder) changes these names. `/ladder` lists what each agent asks for.
   - The names change with Project Architect's releases. Check them after an update.
3. **Set your gateway to name the model that answered in its replies.** Many gateways answer under the name that was asked for.
   Project Architect counts what a reply's name says, so under a Claude name the work counts as Claude's.

## What the setting changes

- **No [buffer](Usage-limits):** a running task doesn't hand over at 98 %, and a new task doesn't wait for room.
- **No switch from Fable to Opus** when the Fable limit is used up. Your gateway's own routing decides.
- **The [bench](Bench) doesn't watch your five-hour window.**
- **What stays:** when an agent's request really is refused at a limit, its task still pauses until the reset.

To undo it: `limits set --gateway off`.

## What you see

- **A line of its own on the statusline** for replies under a model that isn't Claude:

  `Gateway · 2.4M tokens`

  It counts this session's work from its start, the agents' too. It shows tokens alone, since such a model's prices and limits are
  your gateway's. That work never counts in your Claude usage or savings figures. To hide the line, see
  [Turning lines off](Statusline-and-savings#turning-lines-off).
- **Replies under a Claude name count as Claude**, priced as Claude. If your gateway answers under the name it was asked for, your
  figures can show more use than your Claude account really had, even over 100 %.

## What to expect

- **Built and tested on Claude alone.** Project Architect's rules and agents were written and measured on Claude. Another model may
  follow them less well: weaker work, missed hand-backs, or plans that fail their checks.
- **Bench your gateway's models first.** [The bench](Bench) runs Project Architect's agents on fixed tasks and grades them with hidden
  tests; `bench.py ab` compares two models on the same tasks.
- **Room in the context.** An agent that asks for a Claude name gets that model's window from Claude Code, 1M for most of them. A
  smaller model behind the name can run out of room on a long task, and the request then fails at the gateway. Route these names to
  models with large windows.
- **No compaction,** as always.
- **Less reasoning in the journal.** The journal keeps each agent's reasoning when the model returns it. Some providers return less,
  or none. A task started again after a cut-off then picks up less of what its earlier expert thought.
- **Warming.** The small pings that keep Claude's cache warm go to whatever model your gateway picks. See
  [Keeping caches warm](Warming).
- **External coders.** The check that approves an [external coder's](External-coders) unusual command always asks Anthropic on your
  subscription, past the gateway. When your Claude limit is used up it can't answer, and that command is refused.
