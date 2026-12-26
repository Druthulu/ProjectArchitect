# The ladder: choose models and efforts

Project Architect picks a model and an effort for every agent, to suit your Claude subscription tier. You can change any of
them. Your choices are called your ladder.

You need two things: `/ladder` to see what runs on what, and Claude to change it.

**Each project has its own ladder.** What you change in one project doesn't touch the others, and a new project starts on our
recommended models. The ladder is saved with the project, so if you commit it, your teammates and your other computers get it too.

## See what runs on what

Type `/ladder`:

```text
Claude subscription tier: Max (from your login)

Agent              Model                  Effort   Chosen by
pa-expert          Opus 5.6               medium   Project Architect
pa-coder           Opus 5.6               high     you
pa-thinker         Opus 5.6               max      Project Architect
auditor            Opus 5.6               medium   Project Architect
memory-curator     Opus 5.6               medium   Project Architect
pa-planner         Fable 5.2              xhigh    you
retriever-code     Haiku 5.5              medium   Project Architect
retriever-digest   Haiku 5.5              medium   Project Architect
retriever-web      Haiku 5.5              medium   Project Architect
pa-thinker@deep    Fable 5.2              xhigh    Project Architect

Kept for Pro, not in use: pa-coder on Opus 5.6
```

## Change it: just tell Claude

There are no special words. Say it the way you would to a person:

| You want | Say, for example |
|---|---|
| a model and an effort for one agent | "Run the coders on Opus 5.6 at high." |
| only another model | "Put the planner on Fable." |
| only another effort | "Set the experts to low." |
| all three retrievers at once | "Run all retrievers on Sonnet." |
| to go back for one agent | "Put the coders back to the recommended model." |
| to go back for all of them | "Clear my ladder." |
| something for another tier | "On my Pro account, run the coders on Opus." |
| no more reminder | "The recommended models are fine." |

You can also put the change behind the command: `/ladder coder opus high`.

A change counts from the next agent on. An agent already at work keeps what it started with, because another model halfway would
cost it its whole cache. Updates keep your ladder.

When the weekly limit for Fable is used up, agents on Fable start on Opus 5.6 at the same effort until the reset. `/ladder` and one line in
the main session say so. Your ladder stays as it is. With [usage credits](Usage-credits) turned on, they stay on Fable.

The efforts are `low`, `medium`, `high`, `xhigh` and `max`.

## The agents, and what we recommend

| Agent | What it does | Pro | Max and Ultra |
|---|---|---|---|
| Expert (`pa-expert`) | runs one task: reads the plan, decides, briefs the coders | Opus 5.6, low | Opus 5.6, medium |
| Coder (`pa-coder`) | writes, builds and tests one change | Sonnet 5.6, medium | Opus 5.6, medium |
| Planner (`pa-planner`) | drafts the roadmap and each phase plan | Opus 5.6, high | Opus 5.6, xhigh |
| Thinker (`pa-thinker`) | answers one hard question when you ask for it | Opus 5.6, medium | Opus 5.6, max |
| Deep-thinker (`pa-thinker@deep`) | the same, only when you ask for it by name | Opus 5.6, medium | Fable 5.2, xhigh |
| Auditor (`auditor`) | looks at a finished phase for ways to use less | Opus 5.6, medium | Opus 5.6, medium |
| Memory curator (`memory-curator`) | tidies what the project remembers | Opus 5.6, medium | Opus 5.6, medium |
| Retrievers (`retriever-code`, `retriever-digest`, `retriever-web`) | look one thing up in the code, a long text or the web | Haiku 5.5, medium | Haiku 5.5, medium |

Claude itself isn't on the ladder: pick its model and effort with `/model` and `/effort`. [External coders](External-coders)
have their own settings.

**What is worth changing?** The coder on Pro is the one we would look at first. On a public coding benchmark (FrontierCode 2.0) Opus 5.6
scores 56 at medium and Sonnet 5.6 about 47; Opus also uses up your allowance faster. For experts and coders on any tier we
recommend a 5.6 model at medium. In our tests on Opus, higher effort cost more and didn't write better code. Sonnet 5.6 still gains about
5 points above medium on that benchmark, for more usage: [Why medium is enough](Effort).

When a new coder or expert runs on something else, one line reminds you of that:

> ‹pa› This pa-coder runs on Fable 5.2 at xhigh, as you set it. We recommend a 5.6 model at medium: in our tests, higher effort cost
> more and didn't write better code. Why: (a link to that page)

It only informs you. Your choice stands.

## One ladder per subscription tier

A choice made on Pro may not suit Max. So Pro, Max and Ultra each have their own ladder, and only the ladder of the tier you are on is
used. The others are kept.

When your tier changes, or you switch to an account on another one, Claude tells you once:

> Claude subscription tier changed: Pro → Max. You have no ladder for Max yet, so every agent runs on our recommended models. Your
> Pro ladder is kept. To set one up for Max, just tell me.

Work goes on, nothing waits for you. If you had a ladder before and have none for the new tier, a yellow line on the
statusline reminds you for a day. It goes away sooner when you set one, or tell Claude that the recommended models are fine. When you go back
to the old tier, its ladder is in use again.

**After an upgrade or a downgrade,** log out of Claude Code and back in once (`/logout`, `/login`). Until then it still reports your old
tier.

## By hand

Claude uses a small tool, and you can too. Run it in the project's folder:

```bash
python ~/.claude/pa3/pa_ledger.py ladder show
python ~/.claude/pa3/pa_ledger.py ladder set coder --model opus --effort high
python ~/.claude/pa3/pa_ledger.py ladder set retrievers --model sonnet
python ~/.claude/pa3/pa_ledger.py ladder set coder --model opus --tier pro
python ~/.claude/pa3/pa_ledger.py ladder clear coder
python ~/.claude/pa3/pa_ledger.py ladder clear
python ~/.claude/pa3/pa_ledger.py ladder keep
```

It refuses an agent or an effort that doesn't exist, so a typing mistake can't get in. The ladder is stored in the project's
`.claude/pa.json`:

```json
"ladder": {
  "pro": { "pa-coder": { "model": "claude-opus-5-6[1m]" } },
  "max": { "pa-planner": { "model": "claude-fable-5-2[1m]", "effort": "xhigh" } }
}
```

## If you had a ladder before 3.37.0

Versions 3.37.0 to 3.37.4 didn't read it. The update to 3.37.5 brings it back by itself, under the tier you are on. Entries that no
longer do anything, such as `pa-expert@high`, are left out: a phase plan can't ask for an effort any more. One line says
what came back and what was left out.

## Behind a gateway

A gateway routes by the model names the ladder gives. Which names to give a route, and what changes: [Using a gateway](Using-a-gateway).
Retrievers stay small: `ladder set` refuses `inherit` for them, and one typed into `.claude/pa.json` by hand is left out, said once.
