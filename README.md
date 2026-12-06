<p align="center">
  <img src="project-architect-3.0/docs/images/banner.svg" alt="Project Architect 3.0: a team with a plan, inside Claude Code" width="860">
</p>

<p align="center">
  <img alt="version 3.36.12" src="https://img.shields.io/badge/version-3.36.12-3b82f6">
  <img alt="for Claude Code" src="https://img.shields.io/badge/for-Claude%20Code-d97757">
  <img alt="Windows, WSL, Linux, macOS" src="https://img.shields.io/badge/runs%20on-Windows%20%7C%20WSL%20%7C%20Linux%20%7C%20macOS-64748b">
  <br>
  <a href="https://github.com/Druthulu/ProjectArchitect/actions/workflows/tests.yml"><img alt="tests" src="https://img.shields.io/endpoint?url=https%3A%2F%2Fdruthulu.github.io%2FProjectArchitect%2Fbadges%2Ftests.json"></a>
  <a href="https://druthulu.github.io/ProjectArchitect/coverage/"><img alt="coverage" src="https://img.shields.io/endpoint?url=https%3A%2F%2Fdruthulu.github.io%2FProjectArchitect%2Fbadges%2Fcoverage.json"></a>
  <a href="https://github.com/Druthulu/ProjectArchitect/wiki/Security"><img alt="releases: signed" src="https://img.shields.io/badge/releases-signed-16a34a"></a>
  <a href="https://github.com/Druthulu/ProjectArchitect/wiki/Security"><img alt="VirusTotal" src="https://img.shields.io/endpoint?url=https%3A%2F%2Fdruthulu.github.io%2FProjectArchitect%2Fbadges%2Fvirustotal.json"></a>
</p>

**Project Architect turns Claude Code into a small team that works from a plan.** It is a project management
system and a token-saving system in one. As a project manager, it keeps the plan: phases with a milestone a machine
can check, your approval before any work starts, and a memory in your repository that every new session starts from.
As a token saver, it runs each task in a small, fresh context, and helpers do the long reading and the build-and-test
loops, so your session never carries them; a local ledger measures what that saves, and the statusline shows it.
[What PA3 is and does](https://github.com/Druthulu/ProjectArchitect/wiki/What-PA3-does) explains every part in plain
words.

**Terminal only, no desktop app support.** PA3 runs in Claude Code in a terminal, one window per project. A session in
the Claude desktop app, or a second window on the same project, does nothing and tells you where to work instead.

## What you get

- **A plan that outlives every session.** Phases with a milestone a machine can check, task summaries, decisions,
  rules and techniques, all kept as files in your repository. A new session starts from them, not from a transcript.
- **Work that runs on its own between two gates.** You approve the plan and confirm the close; in between, nobody
  stops to ask unless a decision is genuinely yours.
- **Savings you can see.** A local ledger prices every request, and the statusline shows, live, what the helpers kept
  out of your context.
- **Models that fit your plan.** Ultra, Max or Pro: PA3 reads which from your login and picks its models to
  match.
- **Cheaper coders when you want them.** A task's coding can run on DeepSeek or GLM through OpenRouter, on your own
  key, while planning and judgment stay on Claude.

## See it

<p align="center">
  <img src="project-architect-3.0/docs/images/statusline.png" alt="The PA3 statusline during a phase" width="860">
</p>

White is what you used; blue is what the helpers saved. Here this session used 2 % of the five-hour window and its
helpers saved another 3 %, and over the project's life its work has gone 4.1 times as far as it would have without
them. [Every number, line by line](https://github.com/Druthulu/ProjectArchitect/wiki/Statusline-and-savings).

## Install

You need Claude Code 2.1.292 or newer in a terminal (not the Claude desktop app), a Claude subscription (Ultra, Max or Pro), Python 3.12 or newer, and git.

1. **Once per machine.** Download this repository (**Code → Download ZIP**, then extract) and open its
   `project-architect-3.0` folder. On Windows, double-click **`install.cmd`**; on WSL, Linux or macOS, run
   `./install.sh`. It asks nothing, and it also installs the mod, the Claude Code plugin that runs a plan's tasks.
2. **Once per repository.** Open the repository in Claude Code: PA3 shows one line that sets it up, with the path
   already filled in. Type it, then restart Claude Code (`/exit`, then `claude`). Or double-click
   **`setup-project.cmd`** and pick the folder. It makes one commit and never pushes.
3. **Start.** Open a bare `claude` in your repository and talk with Claude, who works out where the project stands
   and takes it from there. The first session shows a line pointing to the Claude app's Settings → Billing page and
   the command that stores the day your plan renews, so the month figures count from it.

Step by step, updating and removing: [Install](https://github.com/Druthulu/ProjectArchitect/wiki/Install). Every
switch: [INSTALL.md](project-architect-3.0/INSTALL.md).

## How it works

```mermaid
flowchart LR
    you((You)) <--> claude["Claude"]
    claude --> thinkers["thinkers"]
    claude --> retrievers["retrievers"]
    mod["the mod<br/>runs the loop"] --> expert["expert<br/>one per task"]
    expert --> coder["coder"]
    expert --> retrievers
```

You talk with one partner, Claude, in one session. Claude drafts each phase's plan with you; after you approve it,
the mod runs one expert per task in a fresh context while you keep talking with Claude, and the expert briefs coders
and retrievers. Every change an expert wants to make to the plan goes to Claude, who settles what stays inside the
milestone and asks you about the rest. A task that hits a wall comes back blocked with its evidence and a
recommendation. When the milestone is met, Claude asks you before the phase closes, and the close leaves a
plain-English recap of what was done.
The session can stay open for as long as you like: no model reads the main session, the mod tells Claude Code so,
and it trims the main session to the last finished task. Claude, every expert and every coder runs in its own
context, handed to a fresh one before it grows too large, so nothing grows without bound.
[One session that never fills up](https://github.com/Druthulu/ProjectArchitect/wiki/How-it-works#one-session-that-never-fills-up) ·
[What PA3 is and does](https://github.com/Druthulu/ProjectArchitect/wiki/What-PA3-does) ·
[The roles](https://github.com/Druthulu/ProjectArchitect/wiki/How-it-works) ·
[A day in the life](https://github.com/Druthulu/ProjectArchitect/wiki/A-day-in-the-life)

## Why Project Architect

A long Claude Code session re-sends everything it has seen with every request: the files it read, the command
output, its own reasoning. The context keeps growing, and every later request pays for all of it again. Project
Architect changes the shape of the work:

- **Memory that carries forward.** Every session, and every expert inside one, starts from the files the work left
  behind (the plan, the task summaries, the decisions, the rules and techniques) instead of a long transcript.
  Nothing has to stay in context to be remembered.
- **Helpers that keep the weight off.** Retrievers read the long files and return one answer, coders run the edit,
  build and test loops, and each expert starts its task with a small, fresh context. What they read never lands in
  your session, and the statusline counts what that kept out.

| | Vanilla | Project Architect |
|---|---|---|
| Average context per request | 459k to 547k tokens | 47k to 69k tokens |
| Context when the work starts | 100k to 300k tokens | about 15k tokens |
| Cost per request, at API prices | $0.35 to $0.42 | $0.08 to $0.11 |

Vanilla: real projects worked in one long Claude Code session. Project Architect: its own first phases, measured the
same way. [The whole story, with the measurements](https://github.com/Druthulu/ProjectArchitect/wiki/History).

## Tested, signed and scanned

- **Tested on every release.** About 3,250 tests, the Python suite and the mod's, run on Linux, Windows and macOS for
  each release tag: [the runs](https://github.com/Druthulu/ProjectArchitect/actions/workflows/tests.yml), the
  [Allure report](https://druthulu.github.io/ProjectArchitect/), the
  [coverage report](https://druthulu.github.io/ProjectArchitect/coverage/), and
  [what they cover](https://github.com/Druthulu/ProjectArchitect/wiki/Tests).
- **The agents are benched.** A prompt can't be unit-tested, so [the bench](https://github.com/Druthulu/ProjectArchitect/wiki/Bench)
  runs each agent blind on fixed tasks and grades it with hidden tests, not a model. GitHub Actions runs it every
  week and publishes the results in [`bench/results/`](bench/results/); it decides which model each role runs on.
- **Signed and scanned.** Every release is a signed git tag, scanned on VirusTotal before it is published, and PA3
  installs only a release whose signature verifies against the keys pinned in its code.
  [Security](https://github.com/Druthulu/ProjectArchitect/wiki/Security) shows how to check one yourself.

## Learn more

The [wiki](https://github.com/Druthulu/ProjectArchitect/wiki) has the rest: the
[statusline and the savings](https://github.com/Druthulu/ProjectArchitect/wiki/Statusline-and-savings),
[the bench](https://github.com/Druthulu/ProjectArchitect/wiki/Bench) that measures the agents themselves,
[external coders](https://github.com/Druthulu/ProjectArchitect/wiki/External-coders),
[why PA3 stays serial](https://github.com/Druthulu/ProjectArchitect/wiki/Speedups), and the
[FAQ](https://github.com/Druthulu/ProjectArchitect/wiki/FAQ). What changed in each release:
[CHANGES.md](project-architect-3.0/CHANGES.md).

## License

See [LICENSE](LICENSE).
