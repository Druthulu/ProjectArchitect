![Project Architect 3.0](https://raw.githubusercontent.com/Druthulu/ProjectArchitect/main/project-architect-3.0/docs/images/banner.svg)

Project Architect turns a Claude Code session into a small team that works from a plan. You open a bare `claude`
and talk with one partner, Claude; you never type a command, invoke a skill or write a handoff. Claude plans each
phase with you: a planner agent drafts it and Claude presents it. Once you approve it, the mod runs every task in the
same session with a fresh expert. The mod is a plugin the installer sets up, and it is the orchestrator: code, not a
model. The expert briefs coders and retrievers, Claude settles every change to the plan or asks you, and the phase
closes on your yes. What the work produces (plans, task summaries, decisions, rules, techniques) lives in files in
your repository, so every later session starts cold from them instead of replaying a transcript.

Version 3 is a rebuild for token economy: each role runs in its own small context, and a local usage ledger prices
every request and shows on the statusline what the structure saved. This wiki describes version 3.38.1.

![A new project from claude to the phase close](https://raw.githubusercontent.com/Druthulu/ProjectArchitect/main/project-architect-3.0/docs/images/pa3-new-project-run-demo.gif)

*A new project from `claude` to the phase close, sped up. Recorded on an earlier version, which also ran a separate
router session. Today the mod does that work in code and Claude talks with you in one session; a planner agent still
drafts each plan, Claude presents it, and you approve it in the plan-mode view. The experts briefing a retriever and
coders work the same way.*

## Start here

- [What Project Architect is and does](What-Project-Architect-does): generations, phases, memory across sessions and
  what a project learns, in plain words.
- [Install](Install): the three steps, how your subscription tier picks the models, updating and removing.
- [Set up a repository](Set-up-a-repository): the step for each repository, with a recording.
- [How it works](How-it-works): the roles in one picture, what each agent does, and what is enforced.
- [How it compares](How-it-compares): Project Architect next to other ways of working with Claude Code.
- [Real-life numbers](Real-life-numbers): what it measured on real projects.
- [A day in the life](A-day-in-the-life): what a working day with Project Architect looks like.
- [How Project Architect knows a project's past](Project-past): what a fresh Claude starts with, and how it finds the
  rest.
- [The statusline and the savings](Statusline-and-savings): every line of the statusline, and what the savings
  figures mean.
- [The ladder](Ladder): what model and effort every agent runs on, and how to tell Claude to change it.
- [Usage limits and the buffer](Usage-limits): how work pauses before a limit and goes on after it, and what is kept for
  your chat. [Anthropic Usage Credits](Usage-credits) can carry it past the weekly limit, if you want.
- [When Project Architect needs you](Notifications): the moments it stops for you, its Windows toasts, and pushes to
  your phone.

## Benched, tested, signed

- [The bench](Bench): a blind benchmark harness for the agents' prompts. Each agent runs fixed tasks in scratch
  clones and is graded by hidden tests, not by a model. GitHub Actions runs it every week and publishes the results,
  and they guide which model each role runs on (Opus 5.6, Sonnet 5.6 and Haiku 5.5, with the numbers).
- [Tests](Tests): more than 3,200 tests on Linux, Windows and macOS for every release, with the Allure and coverage
  reports.
- [Security](Security): every release since v3.36.0 signed and scanned on VirusTotal, and how to check one yourself.

## More

- [External coders](External-coders): a task's coding on DeepSeek through OpenRouter, on your own key, with the bench
  numbers, the costs, the setup, and how Project Architect keeps them safe and learns from each run.
- [Savings the ledger can't see](Uncounted-savings): the Task tools and recaps Project Architect turns off, and why no
  figure counts what that saves.
- [Why medium is enough](Effort): why every expert and coder runs at medium effort, and what the higher levels bought in
  our tests.
- [Keeping caches warm](Warming): how long each kind of agent is kept warm while it waits, and the history behind
  the numbers.
- [Why the work stays serial](Speedups): one writer at a time, what runs in parallel, and the parallel designs that
  were studied and not taken.
- [FAQ](FAQ): settings, commits, privacy, big projects, costs, models, and more.
- [History](History): what 2.0 cost and why 3.0 exists.

The repository: [README](https://github.com/Druthulu/ProjectArchitect) ·
[INSTALL.md](https://github.com/Druthulu/ProjectArchitect/blob/main/project-architect-3.0/INSTALL.md) (every
switch) · [CHANGES.md](https://github.com/Druthulu/ProjectArchitect/blob/main/project-architect-3.0/CHANGES.md).
