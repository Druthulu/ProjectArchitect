# How Project Architect knows a project's past

A fresh Claude starts small and looks up the rest. It doesn't read a project's whole past. It starts with what matters
now and knows where everything older is kept, so it can go and read the part a question touches. Nothing here needs
you: Project Architect sets it up at install, or once after the update on a project that already had it.

## Why it works this way

Installing Project Architect moves a project's history aside. Old PhaseEnds go into `phase-ends/` behind an index,
older working files go into `docs/retired/`, and agents stay out of both unless a task sends a retriever. That keeps
every context small, but on its own it would leave a fresh Claude not knowing why the code is the way it is, what was
tried and dropped, or what you settled two years ago, even though all of that is written down somewhere.

So Project Architect gives Claude four things, and none of them changes or moves what it points to:

- the [docs index](#the-docs-index) says what older documents exist and where they are;
- the [state page](#the-pa3-intake) says where the project stood when Project Architect arrived;
- the [phase history](#the-phase-history) says what each phase did;
- the [living docs](#the-pa3-intake) say which documents still matter, and when to update them.

## What a fresh Claude starts with

- **The card.** Its slice of `HOW_WE_WORK.md`: your preferences, the project's standing facts and its living docs.
- **Where things stand.** The memory index, the plan, and pointers to everything below.
- **This generation.** One line per phase, with the three newest recaps in full.
- **The outcomes that apply.** What the current phase has settled, plus the outcomes that change how work is done,
  from any phase, however old.
- **Your last exchanges, word for word.** These are always there, even when they are already filed, so a fresh Claude
  picks up the conversation where it was.
- **The state page** (`docs/PRE_PA3_STATE.md`), on a project new to Project Architect, until the project's own
  records replace it.

Every other outcome is one search away in `.claude-state/journal/TOPICS.md`, so "remember what we decided about X?"
reaches back as far as the project's records go. For talk the records don't hold (from before the project's first
filing, or never filed), Claude has a helper search the journal itself and reads the lines it finds. A planner reads
more: it checks its plan against every outcome in force.

## Where the journal lives

The journal is in `.claude-state/journal/`. Each entry is its own small file in the folder for its day, so Claude, the
watcher and the external coders can all write at once. Once a day is over, Project Architect packs its folder into
one file, `<date>.md`, at the next session start or within 8 hours in a session that stays open. Git gets only the
packed day files and `TOPICS.md`, so a day's entries reach your repository once its day is packed.

## The docs index

`docs/PRE_PA3_INDEX.md` has one line per document from before Project Architect: its dates, its path and its title.
A big folder is one line. Its last lines say where the project's Claude Code transcripts are and where the memory
archive is.

A script builds it, so no model reads your documents to make it. It runs once: at install, or after the update on a
project already set up. It leaves out Project Architect's own files, tools, templates and build output.

No agent loads the index. `CLAUDE.md`, which every agent does load, has one line pointing to it and telling agents to
check it for a doc before they change something or explain why it is that way. An agent that finds a doc reads that
doc.

## The PA3 intake

Some things only a reader can work out: where a project stands, and which of its documents are still in use. So one
agent reads the project once, in the background. Every project gets this once: at the first session after an install,
or after the update on a project already set up. A project with no past and no memories has nothing to read and skips
it.

It starts with your first message of a session. A card in the conversation lists what it will do, and one line says when
it's done. The steps run in this order:

1. **Sort the memories**, on a project that arrives with memories (from plain Claude Code, Project Architect 2.0 or
   3.15.x). Each one is filed by your policy, card first. Stale items, and items that contradict the way
   Project Architect works, are archived in the memory folder's `gen3.2.md`. Nothing is deleted.
2. **Map the docs and write the living docs.** Some documents are still in use: a setup guide, a data format, a design
   everyone works from. The agent reads `docs/retired/` and the project's docs, and writes a `## Living docs` section
   on the card. Each entry names the doc, what it answers and when to update it.
3. **Write where the project stands.** `docs/PRE_PA3_STATE.md` is one page, written from the living docs, the git
   history, the roadmap files, the newest PhaseEnds and any checkpoint: where the project is, what's in flight, what's
   next and what must not be undone. Every fresh Claude starts with that page until the project's own records replace
   it, and the planner reads it too.

Keep talking while it runs. Only plans wait: no generation or phase plan is drafted, presented or installed until the
intake is done, because the planner builds on what it writes. Sorting the memories also waits for a running task, and
no new task starts during the sort. The other two steps run beside your work.

If the intake is stopped or cut off, it starts again with your next message and does only the steps still missing.
After three tries planning goes ahead anyway and Claude tells you what's missing, so it can never block a project.

Claude and the experts see the living docs in their slice of the card, so they know which doc answers a question and
which doc a change has to keep current. You can edit that section like the rest of the card, or tell Claude.

## The phase history

The project keeps a phase history file: one line per phase, plus this generation's plain-English recaps in full. It is
added to at each close, so it never needs rebuilding. A fresh Claude sees this generation's lines and the three newest
recaps, and looks up the rest when a question needs it.

## History that isn't on this machine

Conversations in claude.ai, and notes kept anywhere else, aren't anywhere Project Architect can see. Save what you
want kept as files under `docs/history/`, and the index lists them like any other document. The best moment is before
you install it. For anything that turns up later, tell Claude where it is and ask it to add a line to the index.

## If something from the past comes up wrong

Tell Claude when you notice. A wrong outcome is corrected the way anything else you settle is: Claude files a new
outcome that replaces the old one, and you see the usual `Filed:` line. Records are never rewritten: the old outcome
stays, marked as replaced, with the reason.
