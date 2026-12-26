# Installing Project Architect 3.0

Project Architect 3.0, version 3.39.0: PA 3.3 (the version is the phase that published it).

PA 3.2 is one session: you open a bare `claude` and talk with Claude, your partner. When you
approve a plan, the mod (a Claude Code plugin the installer sets up) runs its tasks inside that
session, one expert per task. There is no router session and no fallback mode.

**Requirements.** Claude Code **2.1.354 or newer** (the mod's floor; see
[If Claude Code is too old](#if-claude-code-is-too-old)), Python 3.12+ (standard library only)
and git. PA3 follows the latest Claude Code: keep it updated. A version named anywhere else in
these docs is the one a fact was checked on, not a supported range.

**Terminal only, one window per project.** PA3 runs in Claude Code in a terminal (VS Code's or an IDE's terminal
counts). A session in the Claude desktop app does nothing: it answers every message with the two commands that open
the project in a terminal. A second window on a project that is already open does nothing either, and says to close
it and work in the first; once the first has closed, the second one takes over at its next message.

**Team and Enterprise.** On a Team or Enterprise login, or a computer with managed settings, Claude Code's built-in
guard (`cc-plugin-sec-default`) skips hooks PA3's mods need. There PA3 runs only when your admin installs its two mods
as your organization's, with three keys in managed settings (the wiki's
[Team and Enterprise](https://github.com/Druthulu/ProjectArchitect/wiki/Team-and-Enterprise) page). Without them, and
under `allowManagedHooksOnly`, a session does nothing and answers every message with what is wrong.

Two commands: the first runs **once per machine** (once per Claude config dir), the second
**once per repository** you want PA3 to drive. Both are idempotent — a second run writes
nothing (each step reports `SKIP` or zero files written). Run them from this folder, with the
interpreter the hooks should use.

## 1. Per machine — `install.cmd` / `install.sh`, or `python pa_install.py --root`

Double-click `install.cmd` on Windows, or run `./install.sh` on WSL, Linux or macOS, once per
machine (once per Claude config dir). A double-clicked `install.cmd` shows a short banner and
waits for Enter at the end so the result can be read; run from a terminal, it does not wait.
Each finds a Python 3.12+ interpreter on `PATH`, prints which one it
picked, and runs `pa_install.py --root` with every argument passed through unchanged
(`--dry-run`, `--yes`, `--config-dir …`, …): `install.cmd` tries `py -3`, `python`, `python3`,
then installs one with `winget install --id Python.Python.3.12` if none qualifies; `install.sh`
tries `python3`, `python`, then `sudo apt-get install -y python3` if none qualifies and `apt-get`
is on `PATH` (otherwise it prints the install command for the platform and exits 1). Then each
runs the `pa_install.py --root` beside it, which clones PA3's public repository into `pa3-src`
under the Claude config dir (an existing clone has its `origin` put back to it and is fetched),
checks the newest release tag's signature and installs exactly that release; without git on
`PATH` it runs with `--no-clone`. Updates arrive through that clone, so with git the script alone
is enough. Since 3.36 every release is a signed tag: PA3 installs only a tag signed by one of the
two keys pinned in its code and carrying its VirusTotal line, never `main`'s tip, and refuses (with
this reinstall as the fix) a clone whose `origin` is not PA3's repository or a newest tag that does
not verify. Since 3.36.8 it also rebuilds the release's archive and requires the hash in the signed
tag, and takes a new release only once the public repository's release scan job passed for it
(VirusTotal's report on that archive; set `PA3_VIRUSTOTAL_API_KEY` to your own key to have it read
the report too). Details: the wiki's Security page. Neither script does anything else — the
installer itself stays plain Python. Already know which interpreter should run the hooks? Call it
directly instead: `python pa_install.py --root`.

First it checks Claude Code's version against the mod's floor (2.1.354); below it, it stops
before writing anything. Then it copies `pa/`, the entry scripts, the mod (`mod/`, both plugins
and their marketplace, without tests), the agents and `CHANGES.md` to `~/.claude/pa3/`, removes
mod files the package no longer ships, and writes a file manifest (`MANIFEST.json`) and then
`VERSION` last, so a half-finished copy shows. It creates the usage ledger at
`~/.claude/usage-ledger/` (SQLite + `config.json`), and merges `settings/user.snippet.json`
into `~/.claude/settings.json` **after backing that file up** (`settings.json.bak-<date>`):
**the mod's registration** (`extraKnownMarketplaces.pa3` pointing at `~/.claude/pa3/mod`, and
`enabledPlugins` `pa@pa3` and `pa-watch@pa3`, so a bare `claude` loads the mod in place from the
root; it is active only in PA3 projects and does nothing elsewhere), the Task tools off
(`todoFeatureEnabled: false`, the one forced value), the twelve PA hooks and
the PA statusline (asked, default replace; the old one is kept), and — only where you have not
set them yourself — longer bash timeouts, auto-compact off, commit and PR attribution off, and
notifications and Remote Control on; a `CLAUDE_CODE_ENABLE_TODO_TOOLS` env value that would
re-enable the Task tools is removed and reported. `model` and `modelSettings` are never touched;
a non-PA hook is never removed, except 2.0's `ctx_guard.sh` and `ctx90.sh` entries (their scripts
are renamed `*.retired`).

Transcript policy: transcripts are never copied into a project — they stay under the Claude
config dir, and PA3 only ever reads them in place. The user settings snippet sets
`cleanupPeriodDays` to 3650, raise-only (an existing higher value is never lowered). Migrating
from Project Architect 2.0 removes its `SessionEnd` backup hook — PA3 keeps no parallel copy.

It asks nothing. A label for your account (`--label EMAIL=LABEL`) and other machines'
ledgers to include in reports (`--extra-root DIR`) are flags. The other machine's ledger is
linked on its own: under WSL the current Windows user's, on Windows each WSL distro's that has
one; a re-run links any that appeared since and leaves existing links as they are. It ends with a reminder (turn the
**Remote Control** push toggles on in `/config` if you want questions on your phone) and the next step: open a
repository in Claude Code, or double-click `setup-project.cmd`.

Your subscription's renewal day is never guessed. The first session with an account whose day PA3
does not know shows one line: read the renewal date in the Claude app under Settings >
Billing, then set it with `python ~/.claude/pa3/pa_ledger.py accounts renewal <email> <day>`
(the line carries the exact command; inside Claude Code prefix it with `!`). Until then the
month figures on the statusline show `—`. Signing in to another account mid-session asks
again for that account; `accounts renewal <email> clear` forgets a day, and `--renewal-day
EMAIL=N` sets one at install.

Useful switches: `--dry-run` (print the plan, write nothing) · `--yes` (take every default) ·
`--python /usr/bin/python3` (WSL, or whichever interpreter the hooks should use) ·
`--config-dir ~/.claude-vantage` (a second config dir: run it again) · `--hooks off` ·
`--no-statusline` · `--allow-stale` (install even when the source clone could not be updated;
without it an offline clone prints `WARN clone offline: …` and stops before writing anything).

## 2. Per repository — `python pa_install.py --project <repo>`

Three ways in, one install:

- **Inside Claude Code.** Open the repository in Claude Code. At every start there, until
  the repository is set up, PA3 shows one line with the repository's path filled in; type it
  (it starts with `!`, so it runs without a permission prompt), then restart Claude Code
  (`/exit`, then `claude`). The same message carries a `--ignore` line for a repository you
  want left alone; `"setup_offer": "off"` in `~/.claude/usage-ledger/config.json` turns the
  offer off on this machine.
- **By double-click (Windows).** Double-click `setup-project.cmd` beside `install.cmd` and
  pick the folder, or drop the folder onto it.
- **From a terminal.** `python pa_install.py --project <repo>`; without a folder it asks
  which one (default: the current folder).

It prints an inventory of the repository and one confirmation (skipped from the `!` line,
which runs with `--yes`), then:

- **bootstrap** — `.run/` (gitignored; a phase's temp work goes in `.run/<phase>/`, which the phase's close
  deletes), `phase-ends/` with `current/{tasks,logs,research,discussions}` and their indexes, `.claude/pa.json`, a
  `.gitignore` block;
- **files** — the 10 agents, the `project-architect` skill and the `/bench` command into `.claude/`, the tools into `tools/`, plus
  `templates/`, the 31 seed rules into `rules/`, `cookbook/INDEX.md` and
  `docs/project-architect.md` (every copy is byte-compared; an edited rule or cookbook index is
  listed and left alone, and the managed files follow the classes below);
- **CLAUDE.md and settings** — a ≤300-token `CLAUDE.md` (an older one is moved to
  `docs/retired/CLAUDE.pre-pa3.md` with `git mv`), `HOW_WE_WORK.md` from the template and the
  interview below, the memory stub, and `settings/project.snippet.json` merged into
  `.claude/settings.json`: Claude's starting model and effort, `claude-opus-5-6[1m]` at
  `medium`, `claude-sonnet-5-6[1m]` on Pro (only where the project has none; `/model` and `/effort` still change them in a
  session), permissions (`defaultMode: auto`) and env added, thinking summaries on, auto-compact,
  recaps and the Task tools off — **no hooks**: those are per machine, from step 1. `.claude/pa.json`
  gets `mod: on` (the switch that makes the mod active in this repository) and
  `upgrade: auto` unless it already says `ask`. `CLAUDE.md` names the project's real `phase_ends_dir`, the memory
  archive, and `docs/PRE_PA3_INDEX.md`, the index of older documents, which this step builds by script;
- **memory link** — creates `.claude-state/memory/` in the repo with a `MEMORY.md`
  index, then junctions (Windows) or symlinks (elsewhere) `~/.claude/projects/<slug>/memory`
  to point there so Claude Code's auto-memory reads and writes go to the repo. If a real
  `memory/` directory already existed under the projects dir, its files are moved into the
  repo (a name collision keeps both, the incoming file renamed with the machine tag);
- **close** — the manifest, then `git add` by explicit path and one commit,
  `chore: install Project Architect 3.0`, with no trailer. It never pushes.

It asks for one line describing the project (or pass `--tagline`; the default is the
`**Project:**` line of your `PROJECT_CONTEXT.md` when there is one), and for confirmation
(skipped by `--yes`, by `--dry-run`, and when stdin is not a terminal). At a terminal it also
asks the card's short interview: your name, experience, domain, autonomy posture and notification
channel for `HOW_WE_WORK.md`, and your subscription tier (max20, max5 or pro; default max5).

Useful switches: `--dry-run` · `--yes` · `--name NAME` · `--tagline TEXT` · `--python EXE` ·
`--no-commit` · `--force` (overwrite project-edited copies of the packaged files).

Re-running it on an installed repository is the **upgrade path** for the agents, the skill,
the commands, `tools/`, `templates/` and `docs/project-architect.md`. Each managed file falls
in one of these classes: unchanged → nothing; changed by you only → kept; upstream-changed
(yours untouched, including a file equal to any past package version) → updated and recorded
in `.claude/pa3-managed.json`;
changed by both → merged with `git merge-file` when it merges cleanly; else, for `tools/`,
commands, `templates/` and the methodology doc, replaced by upstream with yours saved as
`.claude/pa3-upgrade/<rel>.yours`; for agents and skills, a conflict: upstream staged as
`.claude/pa3-upgrade/<rel>.upstream` with a line in `.claude/pa3-upgrade/UPGRADE.md`, which the
mod hands to an upgrade expert. A file the package no longer ships is removed when you never
edited it, and staged in `.claude/pa3-upgrade/` when you did. `--force` overwrites all;
`--dry-run` writes nothing. Beyond that it changes only text PA3 itself wrote: every line of
`HOW_WE_WORK.md` and `CLAUDE.md`, and the seed rules 3.2 rewrote, that equals a past package
version takes the current text (3.33: at every update, not only a project's first). PA3 lines your
project had edited stay as they are; the current ones go to Claude, after the restart, to merge
(`.run/mod/card-merge.json`). Your own lines, the plan and the cookbook are left alone. PA3's
lines don't count toward the card's cap (`card.max_chars`, the project's own lines).

### Upgrading a PA3 3.15.x project to 3.2

PA3 3.15.x (the router, Generation 3) is no longer supported, and there is no `mod: off` mode
to stay on. The same command upgrades it: `python pa_install.py --project <repo>`, or the
update at session start once the machine install is 3.24. Below the Claude Code floor it stops
before changing anything. Otherwise it:

- writes `mod: on`, and `upgrade: auto` unless the project says `ask`;
- removes the old loop's agents (pa-session, critic, review, the discuss agents, the planners,
  the `-5m` expert twins, plain), its commands (`/discuss`, `/plangen`, `/planphase`,
  `/proceed`, `/thoughts`), `tools/expert_ttl.py` and the discussion template; a copy you had
  edited is saved as `.claude/pa3-upgrade/<rel>.yours`, with a note in
  `.claude/pa3-upgrade/UPGRADE.md`;
- replaces the pins PA3 shipped in `.claude/settings.json` (`agent: pa-session`, the
  `claude-sonnet-5[1m]`, `claude-sonnet-5-5[1m]` and `claude-opus-5-5[1m]` models, their `modelSettings` effort
  entries) with Claude's starting `model` and `effortLevel`; any other value is yours, kept and
  reported, and the run says `restart: needed`;
- refreshes `CLAUDE.md`'s Roles line and memory clause, and the seed rules P3, P5, P8, P10 and
  H8, where they still equal a past PA3 text;
- marks a project that has memories (`first_run` in `.claude/pa.json`) for the curator's
  first-run sort, which files them into the card, the rules, the cookbook, memory or the
  archive.

Restart Claude Code after it (`/exit`, then `claude`).

### Account tiers: the three presets

PA3 reads your subscription tier from the Claude Code login (`rateLimitTier` and `subscriptionType` in the
credentials file the usage poller already opens; on a Mac, where the login is in the Keychain, the account entry of
`.claude.json`) and stamps it on your account in the ledger at
session start: Ultra (called Max 20x until 2026-10-30) → `max20`, Max (Max 5x) → `max5`, Pro → `pro`; anything else (team, enterprise, an
unknown value) → the install interview's answer, `.claude/pa.json` `tier`, default `max5`. The tier
picks a preset for six agents and Claude's starting model (Opus 5.6 at medium; Sonnet 5.6 at medium on Pro);
every other agent is the same on every tier (the retrievers run Haiku 5.5 at medium).
Experts and coders run at medium at most unless you set otherwise (below), and no task can ask for more
([why](https://github.com/Druthulu/ProjectArchitect/wiki/Effort)).
The deep row is the thinker spawned with `[effort deep]`.

| row | max20 (Ultra) | max5 (Max) | pro |
|---|---|---|---|
| pa-expert | Opus 5.6 medium | Opus 5.6 medium | Opus 5.6 low |
| pa-coder | Opus 5.6 medium | Opus 5.6 medium | Sonnet 5.6 medium |
| pa-thinker | Opus 5.6 max | Opus 5.6 max | Opus 5.6 medium |
| pa-thinker, deep | Fable 5.2 xhigh | Fable 5.2 xhigh | the thinker's row |
| auditor | Opus 5.6 medium | Opus 5.6 medium | Opus 5.6 medium |
| memory-curator | Opus 5.6 medium | Opus 5.6 medium | Opus 5.6 medium |
| pa-planner | Opus 5.6 xhigh | Opus 5.6 xhigh | Opus 5.6 high |

- **Managed lines.** The `model:` and `effort:` lines of these six agents are written by PA3 (install,
  update and every session start re-render them from the package file plus the preset); do not
  hand-edit them, the next session start puts the preset back.
- **Your own models and efforts: the ladder.** `.claude/pa.json` `ladder` holds one ladder per subscription tier, and only the
  one of the tier you are on counts: `"ladder": {"pro": {"pa-coder": {"model": "claude-opus-5-6[1m]"}}, "max": {"pa-planner":
  {"model": "claude-fable-5-2[1m]", "effort": "xhigh"}}}`. `/ladder` shows it, Claude changes it when you ask, and
  `pa_ledger.py ladder show|set|clear` does the same by hand. It can set the six agents, the three retrievers and
  `pa-thinker@deep` (the deep row): a model, an effort (`low`, `medium`, `high`, `xhigh`, `max`) or both; a retriever never
  `inherit` (3.39.0). It wins over the preset,
  survives updates and counts from the next agent on; an agent at work keeps what it started with. PA3 recommends a 5.6
  model at medium for experts and coders and says so once for each new one that runs on something else.
- **Another subscription tier** is seen at the start of a session and of every agent. Claude says so once, the ladder of that tier
  counts from then on, and the others are kept. Without a ladder for it every agent runs on the preset, and the statusline says so in
  yellow for a day, or until you set one or run `pa_ledger.py ladder keep`.
- **From before 3.37.5.** 3.37.0 to 3.37.4 didn't read the ladder and kept it as `ladder.old`. The update puts it back once, under
  the tier you are on, and leaves out what sets nothing, such as `pa-expert@high`; one line says what came back.
- **A plan from before 3.37.0** may still name effort levels. Nothing starts until the planner has taken them out, right
  after the update: `plan_edit.py drop-effort` installs its copy only when nothing else in the plan changed.
- **A stale tier.** After an upgrade or a downgrade of your subscription, log out and back in to Claude Code
  (`/logout`, `/login`) so the credentials carry the new tier; the next session start re-stamps it.
- **Setting the tier by hand.** `python ~/.claude/pa3/pa_ledger.py accounts tier <email> ultra|max|pro`
  overrides the detected tier for that account (a later re-login never overwrites it);
  `accounts tier <email> clear` returns to detection. `accounts` lists each account's tier.
- **Two tiers, one repository.** The tier belongs to the login, not the repository: two accounts or
  two collaborators on different plans sharing a git-tracked `.claude/agents/` rewrite each other's
  lines, each until the next session start on the other tier.

### External coders (optional)

A task's coding can run on DeepSeek or GLM through OpenRouter instead of the coder's Claude row; the
experts, the retrievers and Claude stay on your subscription
([External coders](https://github.com/Druthulu/ProjectArchitect/wiki/External-coders)). Once per
machine, and again inside WSL for a project that runs there:

1. Create a key on openrouter.ai with a credit limit. Never paste it into a chat.
2. In a normal terminal, run `setup-external.cmd` (Windows) or `sh setup-external.sh` (Linux, WSL)
   from `~/.claude/pa3-src/project-architect-3.0/`. It reads the key with hidden typing, tests each
   model, saves nothing on a failure, and then lists each model's hosts with the guardrail to add to
   the key on openrouter.ai (one key per model when their best hosts differ).
3. In a project, `python tools/pa_ext.py check` prints each config's state.

Claude then writes the project's choice with `tools/pa_ext.py set` (`--coder <config>/<alias>`,
`--lanes`, `--escalate`, `--effort`); `set --show` prints it. The key stays in
`~/.claude/pa3-ext/<config>/key` on that machine; Claude Code reads it through a fixed command, never
through the coder's environment: the protection it gives its own sign-in file.

Then start working: open a bare `claude` in the repo and talk with Claude.

## What the first session does

Open a bare `claude` in the repository. The mod sees `mod: on` and becomes active, the
session-start hook runs its health check (below), and Claude works out with you where the
project stands: generation planning for a new project, the next phase plan, or the task that was
running. At a session start the loop picks up where it left off by itself; only a pause you asked
for holds until you release it. `pa-planner` drafts each plan and the mod shows it in the plan-mode
view for your approval; then the tasks run in the same session while you keep talking with
Claude.

**The PA3 intake.** Once per project, one agent reads the project in the background: at the first
session after an install, or after the update on a project already on PA3. It starts with your
first message, and a card lists its steps. No plan is drafted or started until it is done; talk
goes on as usual. If it is stopped it starts again with your next message and does only what is
missing; after three tries planning goes ahead and Claude tells you what's missing.

If the project already had memories when it entered 3.2 (from plain Claude Code, PA2 or PA3
3.15.x), the first step sorts them by your policy, card first: your preferences go to the card's `## Developer` section
(`HOW_WE_WORK.md`) and standing facts to its other sections, norms to `rules/`, traps and
techniques to the cookbook, and memory keeps only what fits none of these. Stale items and items
that contradict PA3's way of working are archived in the memory folder's `gen3.2.md`. Nothing is
deleted, and the line at the end of the intake names the archive.

**The project's past.** A fresh Claude starts small and looks up the rest. The past stays where
it is, and PA3 makes it findable:

- `docs/PRE_PA3_INDEX.md` lists the older documents, a project's own `docs/history/` included,
  one line each, then where the transcripts and the memory archive are. A script builds it once,
  at install or after the update on a project already on PA3. One line in `CLAUDE.md` points to
  it; no agent loads it.
- The intake writes `docs/PRE_PA3_STATE.md`, one page on where the project stands. Every fresh
  Claude starts with it until the project's own records replace it, and the planner reads it too.
- The phase history file holds one line per phase and this generation's recaps in full, added to at
  each close. A fresh Claude sees this generation's lines and the three newest recaps.
- The intake reads `docs/retired/` and the project's docs, and writes `## Living docs` on the
  card: the doc, what it answers, when to update it.

Save claude.ai chats and other notes as files under `docs/history/` before you install, so the
index lists them. The
[wiki page](https://github.com/Druthulu/ProjectArchitect/wiki/Project-past) has the details.

**`usage_buffer` and `anthropic_usage_credits`.** Work pauses at 98 % of the 5-hour and the weekly limit and goes on
after the reset; `usage_buffer` (`{"5h": 2, "7d": 2}`) says how much is kept for your chat, and
`anthropic_usage_credits: true` lets work go on past the weekly limit with your account's usage credits
([Usage limits](https://github.com/Druthulu/ProjectArchitect/wiki/Usage-limits),
[Usage credits](https://github.com/Druthulu/ProjectArchitect/wiki/Usage-credits)). Tell Claude, or run
`python ~/.claude/pa3/pa_ledger.py limits set`.

**`gateway_limits`.** Off by default. `true` when a gateway in front of Claude Code handles the usage limits itself: no
buffer, no check of a new task's room and no switch from Fable to Opus; a limit an agent really hits still pauses its task
([Using a gateway](https://github.com/Druthulu/ProjectArchitect/wiki/Using-a-gateway)). Tell Claude "my gateway handles usage
limits", or run `python ~/.claude/pa3/pa_ledger.py limits set --gateway on`.

**`drive`.** `.claude/pa.json` `drive` says how work runs. `autopilot`, the default, runs a plan's
tasks one after another up to the close question. In `coop` nothing runs while you and Claude talk:
a batch you lock in goes on the plan and runs on its own, never interrupted, and when it ends
everything stops and Claude brings the results. There are no reminders, no close question and no
nudge toward the next plan, and the phase closes on your word. Tell Claude to switch, or edit the
key. The value is read at the next task boundary, and it shows at the end of the statusline's
Session line.

## Updating and healing

Both live in the session-start hook, which is plain Python and works whether or not the mod
loads.

**Updates.** Only released versions are installed: an update needs the clone's package
`VERSION` to be above the installed one, and nothing ever installs older or unreleased code.
`upgrade: auto` (the default) makes the hook start the update itself at session start; no task
starts while it runs, and Claude then tells you what changed, from `CHANGES.md`. `upgrade: ask`
makes Claude ask first; after your yes the mod starts the update in the background, so the
session never waits on it. No task starts until it finishes, and Claude reports it when it does. The run is one command, `<python> tools/pa3_update.py`, which pulls the
clone, refreshes the per-machine copy (`~/.claude/pa3`) and then refreshes the repository.
When the mod's own files changed, Claude says once that the new mod loads at the next start or
at `/reload-plugins`, and no task starts on the old code until then. The first install pre-approves
it at both levels (`~/.claude/settings.json` allows `Bash(<python> tools/pa3_update.py)`, the
project's `.claude/settings.json` allows `Bash(<python> tools/*)`). If a hand-edited
`settings.json` lost those rules and the update is denied, the session asks once; you can also run it
yourself at the prompt: `! <python> tools/pa3_update.py` (in quotes when the interpreter's path has a space,
as PA3 writes it in those rules and its hook commands).

If an update fails, Claude says "Automatic update failed: manual update required" and gives that
command; the statusline shows the same in red, and no task starts until PA3 is updated (tell Claude to
go on without updating and work goes on for that session). While a session runs, the mod checks for a
release every 15 minutes; one fetch serves the machine (a check skips its fetch when any project fetched in
the last 14 minutes, and `update pa3` always fetches). Under `upgrade: auto` a release it finds installs at
the next safe point with no question (at once if no agent is in a turn; agents at work are asked to pause at a
safe point and go on once it is in; shells keep running; no new task starts meanwhile), the mod
reloads itself, and Claude says one line, "PA3 updated to X (hotfix): what changed. No action needed; work
goes on", with a desktop toast (cause `update`; also to Discord when a webhook is set). Nothing is said in
chat while it installs; the statusline shows it. Under `upgrade: ask` the picker asks, and "Not now" asks
again in 8 hours. A session start, or a running check, that cannot reach PA3's source says so once, with
the same command, until a check gets an answer. The fetch behind a check is never cut off: a slow one
finishes in the background and the next check uses it.

Agents or skills you edited that do not merge are listed in `.claude/pa3-upgrade/UPGRADE.md`. Each
line is settled by appending ` | resolve: keep`, ` | resolve: upstream` or ` | resolve: merged: <path>`
(a merged file outside `.claude/`, by convention `.run/pa3-upgrade/<rel>`); the next
`tools/pa3_update.py` run applies them. When an update meets such conflicts, the mod runs
`UPGRADE.md` as a one-off expert task at the next task boundary and then runs the update once
more.

**Healing.** In a `mod: on` project the hook also checks, at every session start: the root's
files against `MANIFEST.json`, the plugin's registration in your user settings, the Claude Code
version against the floor, and that the mod loaded in the last session (the first prompt checks
this session too). A break starts the repair at once, once per session, and logged:
`tools/pa3_update.py --repair` reinstalls the release you have (never a downgrade), or, under
`upgrade: auto`, a newer release that fixes it is installed instead. The hook's line says what
broke and what was done; if the mod did not load, plain Claude Code relays it. A repair that
cannot run writes why to `.run/mod/update.log`, and Claude says so; it holds no work. A repaired mod
loads at the next start or at `/reload-plugins`. `python ~/.claude/pa3/pa_ledger.py doctor` runs
the same checks.

## If Claude Code is too old

PA3 needs Claude Code 2.1.354 or newer. Below it:

- the machine install and the project install stop before changing anything, with the line
  `Claude Code <version> is older than 2.1.354, the oldest release PA3 runs on: update Claude
  Code first (claude update), then run this again. Nothing was changed.`;
- in a project, the mod stays inactive and the session-start hook changes nothing; its line
  says to update Claude Code.

Run `claude update` (or your package manager's update), check `claude --version`, then run the
install again or start a new session.

## Verify

`python ~/.claude/pa3/pa_ledger.py doctor` checks settings, interpreter, ledger and hook
latency: it WARNs a hook whose run() exceeds `doctor.hook_warn_ms` in
`~/.claude/usage-ledger/config.json` (2000 ms by default). `python pa_install.py --root --dry-run` should report `SKIP` for
every step after detection, and
`python tools/launch.py --state-json` in the repo prints the state the mod reads.
`/bench` pulls the public bench series, compares each installed agent (`match`, `update`, `run-offered`,
`lightly-altered`, `no-series`) and runs only on your word. Agent versions are `<phase>.<N>` (every agent became
`3.10.N` at 3.10; a release that changes an agent sets `<phase of the release>.<N+1>` once, where N counts the
releases that changed the agent over its lifetime and never resets: `3.10.5` changed in 4.2 becomes `4.2.6`, never
`4.2.1`), compared as integer tuples. Mark your own
edits on the `version:` line: `3.10.1+u1` for an edited PA3 agent (never overwritten when light), `user/1` for your own.
When the interview is skipped (`--yes`, the `!` line, or no terminal), the `## Developer`
section of `HOW_WE_WORK.md` takes the interview's defaults: your git `user.name`, the folder
name as the domain, `advanced`, full autonomy inside an approved plan, `toast`. Edit that
section to change them.

## 3. Migrating a 2.0 project

Run a dry run first to see exactly what will move:

    python pa_install.py --project <repo> --dry-run

The output lists every `git mv`, split and retire, plus an `unmapped:` section naming any
markdown file the migration does not touch.  When it looks right, run the real migration:

    python pa_install.py --project <repo> --yes

The installer detects the stock 2.0 layout (`RULES_REGISTRY.md` + `phase-ends/`) and
migrates it in one commit: the registry is split into `rules/` (one file per `###` heading),
the cookbook into `cookbook/`, ops-setup into `docs/ops/`.  `CLAUDE.md`, effort-map, the phase
templates and `docs/project-architect.md` move to `docs/retired/`.  `CURRENT_PHASE.md`
becomes `phase-ends/logs/PhaseLog_<N>.partial.md` (where N is the next phase number), and
an interphase `PhaseEnd_Phase<N-1>.PA3.md` is generated with a summary table.
`HOW_WE_WORK.md`, `GENERATION_PLAN.md` and `LEGACY_INDEX.md` are written from templates.
The SessionEnd backup hook is removed from `.claude/settings.json` (the script stays in
place).  Nothing is deleted; everything retired is under `docs/retired/`.  A document edited
in the last 30 days stays where it is.

Use `--interphase NAME` to override the interphase PhaseEnd label (default: "PA3 migration").

The **1.x layout** (a `Project Context Markdowns`-style folder holding registry, context and
PhaseEnds) moves its PhaseEnds to `phase-ends/`, renamed where needed; research documents are
archived to `docs/research-archive/`, the registry split into `rules/`, and the folder's other
documents stay where they are.

The **overlay** layout (a `*-architect` or `*-kit` directory beside the project) follows the
same pattern: rules come from both `DIGEST.md` bullets and the kit's registry templates, ops
from `docs/SETUP.md` splits plus kit ops sections, and the kit's CLAUDE overlay constraints
feed `HOW_WE_WORK.md`; the kit folder itself is left untouched.

### What the real trees showed (proof on clones, 2026-09-21)

Run on local clones of a stock-2.0 repo (2,645 files), a 1.x-shaped one (58,115 files, 164
PhaseEnds) and an overlay one inside WSL (15,721 files, a 3.66 MB cookbook): each migration is
one commit and takes 5 to 78 seconds; a second run prints only SKIP lines.  Before you migrate for
real: commit or stash your working tree (the migration commits only its own paths); expect an
`unmapped:` list naming your project's own documents (README, design notes, maps), which stay
where they are; a 2.0 repo that tracks `.claude-state/transcripts/` keeps tracking it (PA3 adds
the ignore line and untracks nothing); the first `claude` after a migration opens generation
planning, because every legacy phase is closed.  On WSL, re-run the root install first so the
hooks match the package.

## If something misbehaves

`PA_HOOKS_OFF=1` makes every hook exit immediately; `PA_LEDGER_OFF=1` stops all ledger
writes. Both are environment variables — nothing needs reinstalling, and the ledger can be
rebuilt afterwards with `pa_ledger.py recalc --from transcripts`.

## Uninstall

Per machine: restore the newest `~/.claude/settings.json.bak-<date>` over `settings.json`
(or remove PA3's entries by hand, the mod's included: `extraKnownMarketplaces.pa3` and the
`pa@pa3` and `pa-watch@pa3` lines of `enabledPlugins`), then delete `~/.claude/pa3/` and the package clone `~/.claude/pa3-src/` (and
`~/.claude/usage-ledger/` if you want the cost history gone too). Per repository: `git revert`
the install commit, or delete the installed paths, and remove the `memory` link under
`~/.claude/projects/<slug>/` — nothing outside the repo holds project state.
