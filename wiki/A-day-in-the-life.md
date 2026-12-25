# A day in the life

You open `claude` in the repository and talk with Claude. The mod tells Claude where the plan stands and which
deferred items belong to the phase ahead, and routes what you left in the inbox. If a new release is out, it applies it
first and tells you what changed.

If no phase is open, Claude briefs the planner, which drafts the next one from the generation plan: a milestone in a
plain sentence, and tasks that each say what done means and can name their files, the command that proves it, and
the earlier task summaries the expert must read. Every deferred idea gets a line: done in this phase, postponed to a
named one, or dropped. Claude presents the plan to you for approval. This is the first of the two gates a phase has.

After approval it runs. The mod spawns one expert per task while you keep talking with Claude. The expert reads only the plan's context, its own
task and the summaries it was pointed to, decides how to do the task, and briefs a coder for each change and
retrievers for each lookup. Coders commit when their tests pass; the expert writes a full log and a short summary
that the next task will read. If an expert wants to change the plan, Claude decides, and asks you when the change touches the milestone or the
scope; if a task hits a wall, it
comes back blocked with its evidence and a recommendation. Nobody stops to ask between the gates.
That is the default, `autopilot`; if you would rather talk first and run agreed batches of work, tell Claude to
switch to [`coop`](How-it-works#autopilot-or-coop).

You watch the [statusline](Statusline-and-savings): the running task and the phase's progress, your 5-hour and
7-day usage, your pace through the week, and what the helpers saved for this session, this project and your
account. Each file an agent edits or creates shows on screen as a diff, the way Claude Code shows its own edits;
commands and reads stay hidden. You can talk to the work at any time: tell Claude, who passes a correction to the running task's expert, or
write a line in the inbox for later. A [notification](Notifications) fires only when something waits on you: a question,
a review, a plan to approve, a close to confirm.

A task marked for review pauses. Claude reads its results and brings you numbered decisions, each with a
recommended answer, and the task closes on your word.

When the last task is done, Claude asks whether there is anything else before it closes. Your yes confirms the
milestone: Claude hands its phase report to the mod, which saves it as the plain-English recap and
assembles the phase's PhaseEnd: the recap, the decisions that still bind, what was deferred, every agent run with
what it saved, and an audit of what the agents carried in their context. Candidate rules wait for your ratification
at the next plan, and the phase is committed and archived. You push when you like; Project Architect never does.

The next session starts cold from those files. Nothing depends on a transcript surviving. What you and Claude
settled in conversation survives the same way: Claude files it as records when you pause, a quiet `Filed:` line
shows each one, and every fresh Claude starts from the ones that apply and finds the rest
([How Project Architect knows a project's past](Project-past)).
