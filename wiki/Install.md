# Install

You need Claude Code 2.1.354 or newer (keep it updated; Project Architect builds on its current features and keeps
no fallbacks), a Claude subscription (Ultra, Max or Pro), Python 3.12 or newer, and git, on Windows 11, WSL, Linux or
macOS. Project Architect runs in a terminal only, one window per project: a session in the Claude desktop app, or a
second window on a project that is already open, does nothing and says where to work instead.
Every switch, the upgrade rules and the migration of a 2.0 project are in
[INSTALL.md](https://github.com/Druthulu/ProjectArchitect/blob/main/project-architect-3.0/INSTALL.md).

## 1. Once per machine

Download this repository (**Code → Download ZIP** on GitHub, then extract it) or clone it, and open its
`project-architect-3.0` folder:

- **Windows:** double-click `install.cmd`. A window opens, shows what it does, and waits for Enter at the end so you
  can read the result.
- **WSL, Linux, macOS:** run `./install.sh` in a terminal.

It asks nothing. It finds or installs a Python 3.12, keeps its own clone of the package in `~/.claude/pa3-src`
(updates arrive through it), installs the runtime into `~/.claude/pa3/`, creates the usage ledger in
`~/.claude/usage-ledger/`, and adds Project Architect's hooks and statusline to `~/.claude/settings.json` after
backing that file up. It also installs the mod, the Claude Code plugin that runs a plan's tasks: it registers it in
your user settings as a plugin loaded from `~/.claude/pa3/mod`, so a bare `claude` loads it. The mod is active only in
repositories set up for Project Architect; anywhere else it does nothing.

## 2. Once per repository

Open the repository in Claude Code: until it is set up, Project Architect shows one line at startup with the path
filled in. Type it (it starts with `!`), then restart Claude Code: `/exit`, then `claude`. On Windows you can instead
double-click `setup-project.cmd` and pick the folder, or run `pa_install.py --project` from a terminal. Each way makes
one commit in the repository and never pushes. [Set up a repository](Set-up-a-repository) walks through all three
with a recording, and lists what the setup writes.

## 3. Start

Open a bare `claude` in the repository and talk with Claude. Project Architect works out where the project stands
and takes it from there: generation planning for a new project, the next phase plan, or the task that was running.

If the project has a past, you have nothing to do: it stays where it is, and Project Architect indexes it so a fresh
Claude can look it up ([How Project Architect knows a project's past](Project-past)). If you have history that isn't
on this machine, such as claude.ai chats, save it under `docs/history/` and ask Claude to add it to the index.

## Your subscription's renewal day

The month figures on the statusline count from the day your subscription renews, and Project Architect never guesses it. The
first session with an account whose day it does not know shows a line pointing to the Claude app's
**Settings → Billing** page and the command that stores the day. Until then those
figures show `—`. Signing in to another account asks again for that account.

## Your subscription tier picks the models

Project Architect reads your subscription tier (Ultra, Max or Pro; Ultra was called Max 20x and Max was Max 5x until 2026-10-30)
from the Claude Code login at every session start and gives the expert, the coder, the thinker, the planner, the
auditor and the memory curator the models of the matching preset. The planner runs Opus 5.6 at xhigh on Ultra and
Max. On Pro the expert runs Opus 5.6 at low, the coder Sonnet 5.6 at medium, the thinker Opus 5.6 at medium, the
planner Opus 5.6 at high, and
Claude starts on Sonnet 5.6 at medium instead of Opus 5.6. The retrievers run Haiku 5.5 at medium on every subscription tier. Experts
and coders run at medium at most, and no task can ask for more: [Why medium is enough](Effort).

When an update changes the model Claude starts on, the session you have open moves to it by itself, once, and a line says so.
A model you picked with `/model` is left alone, and so is your default for other projects.

### Choose your own models

You can run any of these agents on another model or effort. Type `/ladder` to see what every agent runs on, and tell Claude what to
change, in your own words: "run the coders on Opus at high". It counts for this project, from the next agent on, and updates
keep it. Each subscription tier has its own.

What you can say, what we recommend for each agent, and what happens when your tier changes: [The ladder](Ladder).

## Autopilot or coop

An approved plan's tasks run one after another by default (`autopilot`). To see each task's results and start the next
one yourself, tell Claude to switch to `coop`, or set `"drive": "coop"` in `.claude/pa.json`
([how each one runs](How-it-works#autopilot-or-coop)).

## Updating

When a new release is out, the next `claude` session installs it before any task runs, and Claude tells you what
changed. Only released versions are installed, never older or unreleased code: since 3.36 every release is signed
and scanned on VirusTotal before it is published, and Project Architect installs a release only after checking its
signature against the keys built into it. A release that fails the check is refused; nothing changes, and Claude tells
you to download Project Architect again and run its installer. Set `upgrade: ask` in
`.claude/pa.json` if you would rather Claude asked first. Your own edits to Project Architect's files survive an
update: a file you never changed is replaced, a file you and it both changed is merged, and an agent or skill that
will not merge is staged for you to settle.

While you work, Project Architect checks for a new release every 15 minutes (one check serves every open project
on the machine).
A release it finds installs by itself, with no question, at the next safe point: at once if no agent is in the
middle of a turn (long shells keep running), else Claude, experts and coders at work are asked to pause at a safe point,
wait a minute or two while it installs, and go on by themselves. Nothing running is stopped. The update loads with no restart; Claude then says, in one
line, "PA3 updated to X: what changed. No action needed; work goes on", and a desktop notification says the same.
Other open projects follow within a minute. With `upgrade: ask`, a picker asks first, and "Not now" asks again in 8
hours. Only if the reload does not happen does Claude ask you to restart (`/exit`, then `claude --continue`). If an update fails, Claude says
a manual update is required and gives you the one command to type; the statusline shows it in red, and no task starts
until Project Architect is updated, unless you tell Claude to go on without it for that session.

A project still on Project Architect 3.15.x (the old router) is no longer supported; the same update, or
`pa_install.py --project`, moves it to the current version.

## When something breaks

At every session start in a project set up for it, Project Architect checks the mod: its installed files, its
registration, the Claude Code version, and that it loaded last time. If something is broken, it starts the repair
straight away, by reinstalling the release you have (or a newer release that fixes it, under the default
`upgrade: auto`), and tells you what broke and what it did. The repaired mod loads at the next start, or after
`/reload-plugins`; if the mod did not load, the session meanwhile works as plain Claude Code.

## If Claude Code is too old

Below Claude Code 2.1.354 the installers stop before changing anything, and in a project the mod stays off and the
session-start line asks you to update. Run `claude update`, then run the install again or start a new session.

## Uninstalling

Restore the newest `~/.claude/settings.json.bak-<date>`, delete `~/.claude/pa3/` and `~/.claude/pa3-src/`, and
revert the install commit in each repository (or delete the installed paths and the `memory` link under
`~/.claude/projects/<slug>/`).
