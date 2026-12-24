# A `.run/` cleanup: Claude's steps

For Claude, when the mod's notice says the developer chose the cleanup or the catch-up in its picker, or when the
developer asks for one. The mod asks about the job; never ask it yourself. Deletion always waits for their yes on your
list.

## The cleanup
Do it with judgment, never a script or an age rule: go folder by folder (not file by file), opening samples, and check
each against the open plan and its task summaries, the PhaseEnds and closed phases' records, the project's code and
config that read or write `.run/` paths (globs and tools' default output folders too) and `HOW_WE_WORK.md`, with
retrievers doing the searches.

PA3's own entries stay: `.run/mod/`, `status.json`, `health.json`, the plan drafts, `.run/plans/` and the open phase's
`.run/<phase>/`.

Show the developer what you would keep (and its proper place in the repo), what can be rebuilt (and by what command) and
what you would delete, with sizes; when unsure, keep it and ask. A move that changes where a tool reads or writes goes to
a coder now, never after a phase's close.

Never delete anything yourself, by any command or script (auto mode's safety check refuses it, and a tool like
`git clean` deletes more than its list):
1. write exactly the items to delete, each by name, as `{"paths": [...]}` (paths inside `.run/`) to
   `.run/mod/cleanup.json`;
2. read it back against the list you showed;
3. call `cleanup({summary})` with one line (the count and size). The mod checks the list (all inside `.run/`, no PA3
   entry, not the open phase), asks the developer with its own picker, and on their yes deletes exactly those items. Its
   notice gives you the result: tell them at once. A list that fails the check comes back refused: fix it, call again.

## The catch-up
As the cleanup, with these differences:
- **Scope:** everything in `.run/` but PA3's own entries and the running task's folder: earlier phases and the open
  phase's finished tasks' folders too (allowed on the deletion list; the running task's never).
- **Start** from `PY tools/run_cleanup.py --cites` (what tracked files cite under `.run/`) and the cleanup's checks.
- **What later work, docs or tools still need** moves out of `.run/` to its proper place now, through a coder, never
  waiting for a phase close: a script other tasks run goes to the project's tools; a cited file to where its readers
  expect it, the references following.
- **A tool that read a phase's scratch by a fixed path** gets the smallest change, through a coder: its default follows
  the open phase, and data it doesn't find is rebuilt, or the tool stops with a message naming the rebuild command, never
  skipping a check quietly; nothing else in the tool changes.
- **A cookbook entry that cites a one-off script** keeps its technique and quotes the few lines that matter or drops the
  link; ask the developer about evidence files a config cites.
- Then the deletion list, and the card lines when the notice has them. When it is done, ask "Ready to continue work?".
