# Set up a repository

After the [machine install](Install), each repository you want Project Architect in is set up once. The setup copies
its project files into the repository and records them in one commit; it never pushes. There are three ways to run
it, and all three do the same install.

![Setting up a repository from inside Claude Code](https://raw.githubusercontent.com/Druthulu/ProjectArchitect/main/project-architect-3.0/docs/images/pa3-new-project-setup.gif)

*Setting up a repository from inside Claude Code: the line Project Architect shows at startup, the install and its
commit, and the reminder to restart.*

## Inside Claude Code (the easiest)

1. Open Claude Code in the repository (`claude` in its folder). Until the repository is set up, Project Architect
   shows this at every start, with your paths filled in:

   ```text
   PA3: this repository is not set up for Project Architect yet. To set it up, type:
     ! <python> "<pa3-src>/project-architect-3.0/pa_install.py" --project "<your repository>" --yes
   then restart Claude Code (/exit, then claude). Not for this repository? Type:
     ! <python> "<pa3-src>/project-architect-3.0/pa_install.py" --ignore "<your repository>"
   ```

2. Type the first `!` line, or copy it from the message. A line that starts with `!` runs straight from your prompt,
   without a permission prompt, and its output lands in the conversation.
3. When it has finished, restart Claude Code: `/exit`, then `claude`. The mod becomes active in a repository only
   when a session starts there.

This way asks nothing: it takes every default. The second line tells Project Architect to leave the repository
alone, and it never offers again there. To turn the offer off on this machine altogether, set `"setup_offer": "off"` in
`~/.claude/usage-ledger/config.json`.

## By double-click (Windows)

Double-click `setup-project.cmd`, beside `install.cmd` in the `project-architect-3.0` folder, and pick the repository's
folder, or drop the folder onto it. The window shows the install and stays open at the end so you can read it.

## From a terminal

Run `python project-architect-3.0/pa_install.py --project path/to/your/repo` from the folder you downloaded. Without a
folder it asks which one, the current folder by default.

These two ways ask a few questions first: one line describing the project, a short interview for the project's card
(your name, experience, domain, how much autonomy you want, how Project Architect should notify you and your subscription tier),
and a confirmation. From the `!` line the card takes the defaults instead: your git `user.name`, the folder
name as the domain, `advanced`, full autonomy inside an approved plan, and toasts. Edit the `## Developer` section of
`HOW_WE_WORK.md` to change them.

## What the setup writes

It prints an inventory of the repository first, then:

- Project Architect's agents, the `project-architect` skill and the `/bench`, `/ladder` and `/pa-bugreport` commands into `.claude/`, its tools into
  `tools/`, and the templates and 31 seed rules;
- a short `CLAUDE.md` (an existing one moves to `docs/retired/`), `HOW_WE_WORK.md` (the project's card of standing
  facts), `docs/PRE_PA3_INDEX.md` (the [index of the project's older documents](Project-past#the-docs-index)), the
  `phase-ends/` folders for plans, task summaries and logs, `.claude/pa.json` (Project Architect's switches for the
  repository, such as `mod: on`, which makes the mod active here, the
  [`drive`](How-it-works#autopilot-or-coop) and the [toast level](Notifications#how-many-toasts))
  and a `.gitignore` block for its scratch folder, `.run/` (each phase's temp work goes in `.run/<phase>/`, which
  the phase's close deletes);
- `.claude/settings.json`: Claude's starting model and effort (Opus 5.6 at medium, Sonnet 5.6 at medium on Pro, only where the project has none;
  `/model` and `/effort` still change them), permissions for Project Architect's tools, and auto-compact,
  [recaps and the Task tools](Uncounted-savings) turned off;
- a link from Claude Code's memory folder for the project into the repository, so the project's memory lives with its
  code.

All of it goes into one commit, `chore: install Project Architect 3.0`. Running the setup again later is harmless: it
updates Project Architect's own files and keeps your edits ([Updating](Install#updating)).

## A Project Architect 3.15.x project

Project Architect 3.15.x, which ran a separate router session, is no longer supported. The same command upgrades it
to the current version: it turns the mod on, removes the old loop's agents and commands (an edited copy is saved under
`.claude/pa3-upgrade/` as `.yours`), replaces the model pins older versions shipped, and refreshes the lines of
`CLAUDE.md` and the seed rules you never edited. Restart Claude Code afterwards.

## A 2.0 project

The same command migrates a Project Architect 2.0 repository. Run it with `--dry-run` first to see every move;
[INSTALL.md](https://github.com/Druthulu/ProjectArchitect/blob/main/project-architect-3.0/INSTALL.md) has the details.

## Next

Open a bare `claude` in the repository and talk with Claude. It works out with you where the project stands and
takes it from there, and work starts with the generation plan ([A day in the life](A-day-in-the-life)). A project with
a past keeps it, indexed for a fresh Claude to look up
([How Project Architect knows a project's past](Project-past)).
