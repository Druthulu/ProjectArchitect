# Frequently asked questions

**Do I copy this repository into my project?**
No. The per-machine install keeps the package in its own clone under your Claude config directory, and the
per-repository install writes into your repository only what a project needs, in one commit.

**Do I ever need to start a new session or run `/clear`?**
No. The session can stay open for as long as you like: the main session never fills up, and Claude, the experts and
the coders each move to a fresh context before theirs grows too large
([One session that never fills up](How-it-works#one-session-that-never-fills-up)). `/compact` does nothing in a
Project Architect project. You can still start a new session whenever you like; Claude picks up from the journal and
the records it filed of what you settled.

**Does it change my global Claude Code settings?**
Once, after a backup (`settings.json.bak-<date>`). It adds its hooks and statusline, registers the mod (the plugin
that runs a plan's tasks; it does nothing outside Project Architect repositories) and turns the Task tools off,
and only where you have set nothing yourself it adds longer bash timeouts, turns auto-compact and commit
attribution off, and turns notifications and Remote Control on. It never touches `model` or `modelSettings`.
Restoring the backup undoes all of it.

**Does it commit or push for me?**
It commits: each coder change whose tests pass, and each task's log and summary, with one-line messages and no AI
attribution. It never pushes. Pushing is always yours.

**What if the install is interrupted?**
Run it again. Both installs are idempotent: a second run completes what is missing and writes nothing else. The
settings merge checks that the merged file parses before writing it, and restores the backup if anything fails.

**Is my code sent anywhere unusual?**
No. Project Architect is local scripts around Claude Code. The ledger lives in `~/.claude/usage-ledger/` and reads
Claude Code's transcripts in place; nothing is uploaded. The only network traffic Project Architect adds is git
fetches of its own clone (for updates and the public bench series) and a read of your subscription's usage from Anthropic's
usage endpoint, with the login Claude Code already holds. If you set up [external coders](External-coders), an
external coder sends what it reads and writes to OpenRouter and to the host your key allows. It is kept to your
project: it reads and writes only inside it, never your home folder, keys or logins, and has no network of its own.

**Will it cope with a large, messy project?**
It was proven on three: a stock 2.0 repository (2,645 files), a 1.x-shaped one (58,115 files, 164 PhaseEnds) and an
overlay one inside WSL (15,721 files and a 3.66 MB cookbook). Each migrated in one commit, in 5 to 78 seconds, and
the proof was run twice. In daily work a size guard stops any agent from reading a big file whole: it gets an
outline with line numbers and reads the range it needs, and long material goes to a retriever so the expert receives
only the answer.

**What does it cost, and where do I see it?**
Every request of every agent is priced in the ledger from the transcripts at API list prices and converted into the
share of your five-hour and seven-day allowance it used. The [statusline](Statusline-and-savings) shows it for this
session, this project and your account; `pa_ledger.py report` prints the detail. [External coders](External-coders)
are the exception: they spend cash on your OpenRouter key, shown on the statusline's External line.

**Why does Project Architect ask which day my plan renews?**
The month figures count weeks of allowance from the day your subscription renews, and it never guesses that day. It asks
once per account (the Claude app shows the date under Settings → Billing); until you answer, the month figures show
`—`. To change it later: `python ~/.claude/pa3/pa_ledger.py accounts renewal <email> <day>`.

**What do "N% fewer tokens than vanilla" and "lasts Mx longer" mean, and why trust them?**
Over your current seven-day window, "paid" is your ledger cost and "saved" is the carry model's saving. "Fewer" is
saved over paid plus saved; "lasts longer" is paid plus saved over paid. Everything beneath them is counted from the
API's own usage figures; the one modeled step states its assumption and shows how the result moves with it; and the
replay checks it from the other side. See [the statusline and the savings](Statusline-and-savings).

**Why does the Session line show `-` instead of a saving?**
Project Architect has the session's cost but not yet its saving in the summary the statusline reads. At the end of
the next turn it checks again and, if the saving is still missing, repairs it in the background; the `-` clears on
its own. A repair that fails is reported to the mod, which starts a fix. To repair it by hand, run
`python ~/.claude/pa3/pa_ledger.py doctor --repair savings` in the project.

**Which models does it use, and how do I change them?**
Each agent's model and effort are pinned in its own file ([How it works](How-it-works#the-agents)). The expert, the
coder, the thinker, the planner, the auditor and the memory curator follow your subscription tier's preset
([Install](Install#your-subscription-tier-picks-the-models)). To choose others, for these or for the retrievers, tell Claude; `/ladder` shows
what runs on what: [The ladder](Ladder). For an agent of your own, edit its
`model:` line. A task's coding can also run outside
Claude, on DeepSeek through OpenRouter: see [External coders](External-coders).

**Do I ever use `/effort`, `/model` or plan mode?**
Only for Claude, which runs on the model and effort you pick. Every other agent's are pinned in its file, and agents
never switch their own. A `/model` switch made while Claude is answering, or while its planner or another helper is
at work, waits until Claude is free, so it never re-reads its whole conversation without the cache; a note in the
transcript says so and how to switch sooner, and your next message then starts a fresh Claude on the new model.
`/effort` applies at Claude's next step and keeps the cache. A plan is shown to you in the plan-mode view for approval. If a request runs on a model other than the pinned one, the ledger records the fallback and the statusline's
alert line shows it.

**Can I see each task's results before the next one runs?**
Yes: tell Claude "let's go coop", or set `"drive": "coop"` in `.claude/pa.json`. Nothing then runs while you talk. When
you and Claude lock in a batch of work, it runs on its own and is never interrupted; when it ends everything stops and
Claude brings you the results. There are no reminders, no close question and no nudge toward the next plan, and the
phase closes on your word. The default is `autopilot`, where the tasks run one after another. The setting is read at
the next task boundary, and the end of the statusline's Session line shows which one is on. See
[Autopilot or coop](How-it-works#autopilot-or-coop).

**Can I talk to it in the middle of a phase?**
Yes. Talk with Claude: it works through a question with you, and when you object to what a running task is doing,
it passes the correction to that task's expert. And for anything that can wait, write a line in
`phase-ends/current/INBOX.md`: the mod reads it at the next task boundary and routes it now, to the phase you name,
or `later`.

**What happens when a session dies?**
Nothing that matters is lost. The plan, every task's log and summary, and an expert's progress file are on disk and
committed per task. Open `claude` again and the mod picks up from the plan: an expert cut off mid-task is replaced by
a fresh one that reads the progress note it kept each time a coder reported. An expert that fills
its context writes its progress file and hands the task to a fresh expert on its own.

**Can I pause a task, or have other work go first?**
Yes, tell Claude. A paused task stays paused through any restart until you say it goes on; if its expert finishes it
first, nothing new starts until you say so. When you want other work
first, the waiting task is set aside with its progress, and it picks up where it left off when its turn comes back.

**What happens when I hit my 5-hour or weekly limit?**
Work pauses a little before it, at 98 %, so you can still talk to Claude, and goes on by itself after the reset. The main session
says so ("T7 paused with its progress saved: 98% of the 5-hour limit is used. Resumes at 18:52."). You can change how much is
kept for you: [Usage limits and the buffer](Usage-limits).

**Can work go on past my weekly limit?**
Yes, with [Anthropic Usage Credits](Usage-credits), if you turn them on in your account and in the project. They are billed at
API prices, and [external coders](External-coders) are much cheaper.

**How does Claude know so much about Project Architect?**
This wiki is installed with every version. Ask Claude how something works: it looks it up in the pages that fit your version and gives you the
link.

**Why is Claude Code's agent view off in my Project Architect project?**
Project Architect sets `"disableAgentView": true` in the project's `.claude/settings.json`. With agent view on, `/exit`
offers to move a session with running work to the background, and the work then goes on in a session you can't see or
steer. With it off, `/exit` stops the running work and your next session picks it up. Agent view, `claude agents` and
`--bg` stay on in your other projects; remove the line to have them in this one.

**Why does an agent sometimes get a message that is just a dot?**
It keeps the agent's prompt cache warm. While an agent waits, the mod pings it with `.` shortly before its prompt
cache would expire, so the cache is kept instead of rewritten; the agent answers by ending its turn with a dot. How
long each kind of agent is kept warm, and why, is in [Keeping caches warm](Warming).

**Can I show Claude a picture?**
Yes: paste a screenshot into the prompt, drag the picture's file into the terminal, or paste its path. Claude Code
saves each picture to a file and names it in a note beside your message; the mod passes that note along with your
message, and Claude opens the file. If Claude Code could not save a picture, Project Architect says under your
message that Claude sees text only; save the picture and drag the file in instead.

**What is the line "PA3 repaired the usage ledger"?**
After an update, Project Architect checks your usage ledger once for damage a fixed bug left behind and repairs it
in the background: it copies the ledger to `~/.claude/usage-ledger/backups/` first, applies the fix, and records that
it ran, so it never runs twice. The line at your next session start says what it changed and where the copy is; it
is shown to you only, never to the agents. A repair it cannot be sure of is left alone, and `doctor` names the
command to run instead.

**How do I switch it off or remove it?**
`PA_HOOKS_OFF=1` makes every hook return at once and `PA_LEDGER_OFF=1` stops ledger writes, for as long as the
variable is set. To remove it, see
[Install](Install#uninstalling).

**Two machines, or Windows and WSL?**
Install once per machine, and once per Claude config directory if you keep two accounts apart. Each machine keeps
its own ledger; at install you can name another machine's ledger (WSL's, seen from Windows, for example) and reports
combine the two.

**Where do memories and transcripts go?**
Transcripts stay where Claude Code writes them and are read in place; Project Architect raises their retention
to ten years so the ledger can always be rebuilt. Claude Code's memory folder for the project is linked into the
repository (`.claude-state/memory/`), so it is versioned with the code. Claude keeps what should outlive a
conversation, card first: a preference of yours or a standing fact goes to `HOW_WE_WORK.md`, a norm to `rules/`, a
technique to `cookbook/`, and only what fits none of them becomes a memory.

**Does Claude remember what I told it?**
Yes, through the card and the records. When you state a preference, Claude writes it as one short line in the
`## Developer` section of `HOW_WE_WORK.md`, and every fresh Claude starts with its slice of the card, so a new
session knows it without being told again. Experts get their own slice of the card in every brief. What a
conversation settles (a decision, a finding, an idea parked for later) Claude files as a record. A fresh Claude
starts small, with the current phase's outcomes and the ones that change how work is done; the rest is one search
away in `.claude-state/journal/TOPICS.md`, so "remember what we decided about X?" works weeks later. Each filing shows
one `Filed:` line, so you can correct one written down wrong.

**How does Project Architect know what happened before it was installed?**
You have nothing to do unless you have history that isn't on the machine. The past stays where it is, and
Project Architect makes it findable: an index of older documents that every agent can check, a one-page state of
the project from the day it arrived, a phase history, and a section on the card listing the docs still in use. A
fresh Claude starts small and looks up the rest. Save claude.ai chats and other notes as files under
`docs/history/`, and the index lists them. See [How Project Architect knows a project's past](Project-past).

**Claude has something from the past wrong. How do I fix it?**
Tell Claude, whenever it comes up. It files the correction as a new outcome that replaces the old one, like anything
else you settle.

**My project already had memories. What happens to them?**
The first session sorts them once, as the first step of the [PA3 intake](Project-past#the-pa3-intake). It starts with
your first message, nobody has to say yes, and no plan is drafted or started until it is done. One agent files
each memory by your policy, card first: your preferences go to the card's `## Developer` section, standing facts to
its other sections, norms to `rules/`, traps to the cookbook, and memory keeps only what fits none of these. Stale
items and items that contradict the way Project Architect works are archived. Nothing is deleted, and the line at
the end names the archive.

**Which Claude Code version and which subscription do I need?**
Claude Code 2.1.354 or newer, kept up to date, and any of Ultra, Max or Pro. Below that version the installers
stop before changing anything and ask you to update Claude Code.

**I use Project Architect 3.15.x. What now?**
3.15.x, with its separate router session, is no longer supported, and there is no mode that keeps the old loop. The
update at session start, or `pa_install.py --project`, moves the project to the current version: it turns the mod on,
removes the old loop's agents and commands (keeping a copy of any you edited), and replaces the model pins older
versions shipped.

**What if the mod breaks?**
Project Architect's session-start hook checks the mod at every start and repairs a broken one by itself, then tells
you what it found ([Install](Install#when-something-breaks)). If the mod could not load, the session works as plain
Claude Code until the next start or `/reload-plugins`.

**Something is stuck: how do I report it?**
Type `/pa-bugreport`. It writes one file, `.run/pa-bugreport-<date>-<time>.md`, with what we need to find the cause:
versions, settings, the loop's state, requests nobody answered and helpers that never finished. Your home folder, user
name, email addresses and anything that looks like a key or password are taken out, but read the file before you
attach it to your GitHub issue. If the trouble started after a Project Architect update, check that it loaded: it
loads by itself, and only if Claude says so do you restart Claude Code (`/exit`, then `claude --continue`).

**I sign in with a Team or Enterprise login, or my computer has managed settings**
Then Claude Code's built-in guard, `cc-plugin-sec-default`, skips hooks Project Architect's mods need, and it runs
only when your admin installs its two mods as your organization's. Without that, it does nothing and answers every
message with what's wrong. [Team and Enterprise](Team-and-Enterprise) has the three settings your admin adds.
