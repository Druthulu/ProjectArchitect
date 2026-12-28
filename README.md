<p align="center">
  <img src="project-architect-3.0/docs/images/banner.svg" alt="Project Architect 3.0: a team with a plan, inside Claude Code" width="860">
</p>

<p align="center">
  <img alt="version 3.39.5" src="https://img.shields.io/badge/version-3.39.5-3b82f6">
  <img alt="for Claude Code" src="https://img.shields.io/badge/for-Claude%20Code-d97757">
  <img alt="Windows, WSL, Linux, macOS" src="https://img.shields.io/badge/runs%20on-Windows%20%7C%20WSL%20%7C%20Linux%20%7C%20macOS-64748b">
  <br>
  <a href="https://github.com/Druthulu/ProjectArchitect/actions/workflows/tests.yml"><img alt="tests" src="https://img.shields.io/endpoint?url=https%3A%2F%2Fdruthulu.github.io%2FProjectArchitect%2Fbadges%2Ftests.json"></a>
  <a href="https://druthulu.github.io/ProjectArchitect/coverage/"><img alt="coverage" src="https://img.shields.io/endpoint?url=https%3A%2F%2Fdruthulu.github.io%2FProjectArchitect%2Fbadges%2Fcoverage.json"></a>
  <a href="https://github.com/Druthulu/ProjectArchitect/wiki/Security"><img alt="releases: signed" src="https://img.shields.io/badge/releases-signed-16a34a"></a>
  <a href="https://github.com/Druthulu/ProjectArchitect/wiki/Security"><img alt="VirusTotal" src="https://img.shields.io/endpoint?url=https%3A%2F%2Fdruthulu.github.io%2FProjectArchitect%2Fbadges%2Fvirustotal.json"></a>
</p>

**Project Architect turns Claude Code into a small team that works from a plan.** Its orchestrator is code, not a
model, and the session you talk in never fills up.

**Best practices, enforced, with zero ceremony.** Project Architect's rules aren't instructions you have to remember
or a model has to choose to follow. Its mod (a Claude Code plugin) and Claude Code's own hooks enforce them:
- a plan's tasks start only after you approve it; small fixes you ask for are done directly;
- every task gets a fresh context;
- the work stops at every decision that's yours;
- nothing is pushed, and nothing is compacted.

You never type a command, invoke a skill or write a handoff. You open a bare `claude` and talk.

- **Claude plans with you.** A roadmap of phases first, then a plan for each phase.
- **The work runs itself.** Once you approve a plan, the orchestrator (a Claude Code plugin called the mod, working
  with Claude Code's own hooks) runs it task by task, each in a fresh context, and holds the work at every point where the decision is yours.
- **The bill is visible.** A local ledger prices every request, and the statusline shows your pace against your
  5-hour and weekly windows.

**Terminal only, no desktop app support.** Project Architect runs in Claude Code in a terminal, one window per project. A session in
the Claude desktop app, or a second window on the same project, does nothing and tells you where to work instead.

## How it works

- **You just talk; Project Architect enforces the process.** Other workflows are instructions you have to remember to invoke and the
  model has to choose to follow. Project Architect enforces its rules with Claude Code's hooks and its mod:
  - the approved plan is locked: only one tool can change it, every change is logged, and changes of scope are yours;
  - work stops at your decisions, because the loop holds, not because a prompt asks it to;
  - `git push` is denied, so you push;
  - compaction is refused.

  What agents do inside a task (tests green before a commit, the task's "done when") is still instruction, checked
  at your review.
- **The orchestrator is code, not a model.**
  - **In Superpowers and Matt Pocock's skills, a model runs the loop.** Project Architect uses code, inside your normal
    Claude Code session, so you keep talking while the plan runs. GSD Pi also uses code, as a separate program.
  - **Project Architect's own history:** its first 3.x design had a Sonnet router session, and version 3.24 replaced
    that with code.
  - **What the mod does, with no model:** it runs the plan, starts each task's expert, holds the work at your
    decisions, keeps waiting agents warm, and picks the work up again after a usage limit or a restart.
  - **Where judgment still lives:** in models. Claude, your partner, settles plan changes and steers the work, and
    each expert decides how to do its task.
  - **The session you type into runs no model either.** The mod answers it and relays your words to Claude, who is
    a background agent, so that session holds nothing that grows.
- **One session, as long as you like.** There's no `/compact`, no `/clear`, and no handoff document to write.
  - Before Claude, an expert or a coder grows too large, a fresh one takes over, seeded from the project's journal
    of decisions and the plan.
  - Agents waiting for you are kept warm within a budget, so their cache doesn't lapse while you're away.
  - An expert or a Claude whose cache has lapsed is replaced, not resumed cold.
  - A fresh Claude starts from about 60k tokens of the journal. It remembers most of what came before, not every
    word.
- **Serial subagents, one task at a time.**
  - Each task gets one expert in a fresh context. The expert briefs coders, which run the edit-build-test loops, and
    retrievers on Haiku, which do the long reading in parallel and return only the answer.
  - Only one writer chain works at a time, so no two agents edit the same files and the plan's order holds.
  - You keep talking with Claude while the work runs.
- **Plan twice, then let it run.**
  - You approve the roadmap, then each phase's plan. A planner agent drafts it, and Claude presents it.
  - **Autopilot** carries the tasks to the close, overnight if you like. **Coop** runs the batches you lock in and
    otherwise talks turn by turn.
  - A task that hits a wall comes back with its evidence and a recommendation. A usage limit holds the work and
    resumes it two minutes after the reset.
  - The phase closes on your yes, with a plain-English recap.

```mermaid
flowchart LR
    you((You)) <--> mod["the mod: orchestrator<br/>(code, no model)"]
    mod <--> claude["Claude<br/>background agent"]
    claude --> planner["planner"]
    claude --> thinkers["thinkers"]
    mod --> expert["expert<br/>one per task"]
    expert --> coder["coders"]
    expert --> retrievers["retrievers (Haiku)"]
```

[One session that never fills up](https://github.com/Druthulu/ProjectArchitect/wiki/How-it-works#one-session-that-never-fills-up) ·
[What Project Architect is and does](https://github.com/Druthulu/ProjectArchitect/wiki/What-Project-Architect-does) ·
[Why the work stays serial](https://github.com/Druthulu/ProjectArchitect/wiki/Speedups) ·
[A day in the life](https://github.com/Druthulu/ProjectArchitect/wiki/A-day-in-the-life)

## One real project, before and after

bfm-decomp is a long reverse-engineering project. It ran seven weeks on Project Architect's previous generation
(one long main conversation with subagents beside it) and ten weeks on 3.0. These figures are measured from Claude Code's own
transcripts (the usage field of every request), and both eras are priced at Opus 5.5 list prices so a price change
can't flatter either side.

| bfm-decomp | Previous generation (Jul 27 – Sep 13, 2026) | Project Architect 3.0 (Sep 29 – Dec 7, 2026) |
|---|---|---|
| Context per request in the conversation you talk to | 516k tokens | 107k tokens (Claude, the partner) |
| Cost per request | $0.070 | $0.046 |
| Spend per active week | $2,384 | $316 |
| Cost per commit | $4.38 | $1.27 |
| 5-hour usage limits hit | 25 in 7 weeks | 0 in 10 weeks |

Most of the weekly saving is less work: requests fell 80%, and cost per request fell 33%. Average context across all
agents fell from 151k to 120k tokens. Weekly limit hits went from 6 to 2. Over a fifth of the 3.0 era's requests ran on
external coders and aren't counted here.

The work differed between the eras. The first was function matching with a large fan-out of workers; the second was readability
work, and requests per week fell 80 %. Read these as one developer's project, not a controlled trial.
[The method, the weekly numbers and every caveat](https://github.com/Druthulu/ProjectArchitect/wiki/Real-life-numbers).

## How Project Architect compares

OpenSpec is the go-to for planning with specs. Matt Pocock's skills and Superpowers are the go-to ways to work with
coding agents. Project Architect overlaps with all three, but it is a different kind of thing: a runtime with an
orchestrator that is code, not a set of instructions a model has to follow.

We know of no test that runs these tools on the same work. This compares what each one does, from its own docs.

✅ marks the strongest in each row.

| | **Project Architect** | **OpenSpec** | **Matt Pocock's skills** | **Superpowers** |
|---|---|---|---|---|
| The orchestrator | ✅ **Code (the mod), no model** | You and your session's model | Your session's model | Your session's model |
| How you drive it | ✅ **You talk; the mod runs the approved plan. No commands, no ceremony** | You run each stage: propose, apply, archive | You run each stage: `/grill-me`, `/to-spec`, `/to-tickets`, `/implement` | Its skills trigger as you work |
| What enforces the process | ✅ **Hooks and the mod: frozen plan, holds, no push, no compaction** | Instructions to the model | Instructions to the model | Instructions to the model (mandatory skills) |
| Planning a long project | ✅ **A roadmap of phases, then a plan per phase, each approved by you** | One change at a time | An interview, a spec, then tickets in your tracker | A design, then a plan of bite-sized tasks |
| Specifying each change | A plan per phase with a "done when" per task | ✅ **A proposal, a design and spec changes with scenarios, archived by date** | A spec per feature | A design doc per feature |
| Who does the work | ✅ **A fresh expert per task, its coders, retrievers on Haiku** | Your session | Your session; subagents for implementing a spec and for review | A fresh subagent per task |
| The conversation you talk in | ✅ **Runs no model; never fills. Nothing to compact or clear** | Your ordinary session; clear it before implementing | Your ordinary session | Your ordinary session |
| Long projects | ✅ **Fresh agents reseeded from the journal; resumes after usage limits and restarts. No handoff to write, no ceremony** | Specs on disk let a cleared session pick up | `/handoff` writes a note for a fresh session | Plans on disk |
| Cost | ✅ **A ledger per request, task and phase; pace against your windows, live on the statusline. Nothing to run** | Not tracked | Not tracked | Not tracked |
| Checking the work | A "done when" per task, green tests before commits, your review and your yes | A verify step | Test-first, then a code review | ✅ **Test-first, plus a spec review and a quality review on every task** |
| Getting started | Two install commands, then a full runtime | A CLI and a few commands | ✅ **A few small skills; adopt one at a time** | One plugin |
| Updates | ✅ **Every release, hotfixes included, installs itself while you work and reloads without a Claude Code restart. Signed, hash-checked, VirusTotal-scanned** | npm or a script | Plugin marketplace | Plugin marketplace |
| Runs on | Claude Code, in a terminal | ✅ **30+ coding assistants** | Claude Code, Codex, Copilot, Gemini CLI | 16 coding agents |

**Where each one is the better fit**
- You want one method across many coding assistants: **OpenSpec** or **Superpowers**.
- You want a spec of the whole system that people review in pull requests: **OpenSpec**.
- You want test-first coding and an independent reviewer on every task by default: **Superpowers**.
- You want a few small skills you can read in an afternoon and adopt one at a time: **Matt Pocock's skills**.

**You run long projects in Claude Code and want the process enforced, the context kept small and the cost visible,
without typing a single command: that's Project Architect.**

[The full comparison, with sources](https://github.com/Druthulu/ProjectArchitect/wiki/How-it-compares).

## And the token savers

Caveman and Ponytail are popular ways to cut Claude Code's bill. They shrink a different part of it from Project Architect:

| | What it shrinks | Result |
|---|---|---|
| [Caveman](https://github.com/JuliusBrussee/caveman) | Claude's replies (output tokens) | about 8.5% fewer output tokens, at best ([JetBrains test, as reported](https://www.techtimes.com/articles/320756/20260716/jetbrains-tests-caveman-token-skill-86-real-tasks-savings-hit-9-not-65.htm), July 2026) |
| [Ponytail](https://github.com/DietrichGebert/ponytail) | the code Claude writes | 15 % fewer lines, 10.3 % lower cost ([JetBrains test, as reported](https://capitalandcompute.net/md/does-ponytail-cut-claude-code-costs.md), July 2026) |
| Project Architect | the context every request carries | on bfm-decomp, 516k down to 107k tokens per request in the conversation you talk to (above; our own measurement) |

On bfm-decomp under Project Architect, output was under 1 % of tokens and about 20 % of cost. Nearly all the rest was context: cached tokens read
back (51 %) and written (29 %). That's the part Project Architect is built to keep small.

## See it

<p align="center">
  <img src="project-architect-3.0/docs/images/statusline.png" alt="The Project Architect statusline during a phase" width="860">
</p>

White is what you used. Blue is Project Architect's estimate of what the helpers kept out of your context, modeled from the ledger
and not a measured bill. [Every number, line by line](https://github.com/Druthulu/ProjectArchitect/wiki/Statusline-and-savings).

## Install

You need:
- Claude Code 2.1.354 or newer, in a terminal (not the Claude desktop app);
- a Claude subscription (Ultra, Max or Pro);
- Python 3.12 or newer;
- git.

On a Team or Enterprise login, your admin installs Project Architect's two mods for the organization
([Team and Enterprise](https://github.com/Druthulu/ProjectArchitect/wiki/Team-and-Enterprise)).

1. **Once per machine.** Download this repository (**Code → Download ZIP**, then extract) and open its
   `project-architect-3.0` folder. On Windows, double-click **`install.cmd`**; on WSL, Linux or macOS, run
   `./install.sh`. It asks nothing, and it also installs the mod.
2. **Once per repository.** Open the repository in Claude Code. Project Architect shows one line that sets it up, with the path
   already filled in. Type it, then restart Claude Code (`/exit`, then `claude`). Or double-click
   **`setup-project.cmd`** and pick the folder. It makes one commit and never pushes.
3. **Start.** Open a bare `claude` in your repository and talk with Claude, who works out where the project stands
   and takes it from there.

Step by step, updating and removing: [Install](https://github.com/Druthulu/ProjectArchitect/wiki/Install). Every
switch: [INSTALL.md](project-architect-3.0/INSTALL.md).

## Tested, signed and scanned

- **Tested on every release.** More than 3,200 tests, the Python suite and the mod's, run on Linux, Windows and macOS for
  each release tag: [the runs](https://github.com/Druthulu/ProjectArchitect/actions/workflows/tests.yml), the
  [Allure report](https://druthulu.github.io/ProjectArchitect/), the
  [coverage report](https://druthulu.github.io/ProjectArchitect/coverage/), and
  [what they cover](https://github.com/Druthulu/ProjectArchitect/wiki/Tests).
- **The agents are benched.** A prompt can't be unit-tested, so [the bench](https://github.com/Druthulu/ProjectArchitect/wiki/Bench)
  runs each agent blind on fixed tasks and grades it with hidden tests, not a model. GitHub Actions runs it every
  week and publishes the results in [`bench/results/`](bench/results/). Its results guide which model each role runs
  on.
- **Signed and scanned.**
  - Since v3.36.0, every release is a git tag signed with a key pinned in Project Architect's code, and its archive is scanned on
    VirusTotal before it is published.
  - Since v3.36.9, Project Architect also rebuilds each release on your machine and checks it against the signed hash, so you
    install exactly the bytes that were scanned. It waits for the public scan to pass, and with your own VirusTotal
    key it reads the report itself.
  - [Security](https://github.com/Druthulu/ProjectArchitect/wiki/Security) shows how to check a release yourself.

## Learn more

The [wiki](https://github.com/Druthulu/ProjectArchitect/wiki) has the rest:
- [the statusline and the savings](https://github.com/Druthulu/ProjectArchitect/wiki/Statusline-and-savings);
- [warming](https://github.com/Druthulu/ProjectArchitect/wiki/Warming);
- [the bench](https://github.com/Druthulu/ProjectArchitect/wiki/Bench);
- [external coders](https://github.com/Druthulu/ProjectArchitect/wiki/External-coders) (a task's coding on DeepSeek
  through OpenRouter, on your own key);
- [the history](https://github.com/Druthulu/ProjectArchitect/wiki/History);
- the [FAQ](https://github.com/Druthulu/ProjectArchitect/wiki/FAQ).

What changed in each release: [CHANGES.md](project-architect-3.0/CHANGES.md).

## License

**100% free, made for developers, and never for sale.** Use it at work or at home, and sell what you build with it.
Nobody may sell Project Architect itself, or charge for it in any way. The full text: [LICENSE](LICENSE).
