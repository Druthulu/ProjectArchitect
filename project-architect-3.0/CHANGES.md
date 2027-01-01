# PA3 changes

One plain-English section per phase, newest first, written at the phase close as `## <phase> — <title>`. When it announces an update, Claude reads the sections newer than the phase a project last recorded and tells the developer what changed in those words.

## 3.40.0 — Claude reviews every finished task before the next one starts

- **The next task starts only after Claude has reviewed the last one's closing report.** Claude goes through everything the expert recommends or leaves
  open and puts each item where it belongs: a new task, a note for a task that's still waiting, or the inbox for a later phase. You see one line,
  such as `T28 reviewed: T30 split into three`. Until now the next task started within seconds, and good advice could be missed.
  ([how](https://github.com/Druthulu/ProjectArchitect/wiki/How-it-works))
- **Autopilot never asks you during a review; `coop` does.** In `coop`, when something should change, Claude tells you what it recommends and waits
  for your answer.
- **When a phase ends, you see everything the reviews put off or turned down,** before you close it.
- **Notes for a waiting task now reach its expert.** Claude could already add them to the plan, but the expert never saw them.
- **A coder no longer waits on a long command until its cache runs out.** After a little under 5 minutes the command moves to the background, where it
  keeps running, and the coder goes on when it ends. Until now a longer wait often made the coder send its whole context again at full price: on one
  project, 148 times in a week.
  ([how](https://github.com/Druthulu/ProjectArchitect/wiki/Warming))
- **A coder or expert that stops because its memory is full says so,** and that a fresh one takes over.

## 3.39.5 — The line follows the work, not an old note

- **The line under the running task says what its coder is doing,** even when the expert's note is older. A task resumed after a pause could still
  read `Paused` until its next coder.
  ([how](https://github.com/Druthulu/ProjectArchitect/wiki/Statusline-and-savings))

## 3.39.4 — How far the running task is

- **The running task shows its steps,** `◀ 1h48m · 7/11 steps`, and under it one plain line: what it's doing now and what comes next. Both appear
  with the task's first coder and update each time a new one starts. A task can find more work on the way, so `7/11` may become `7/12`. It takes one
  small Haiku call each time, well under a cent at API prices, and a switch turns it off.
  ([how](https://github.com/Druthulu/ProjectArchitect/wiki/Statusline-and-savings))
- **A task's time counts from when it really started.** Until now a restart set it back: a task that had run for 24 hours could read 2.
- **The license says it plainly:** free at work and at home, and you can sell what you build with it. Nobody may sell Project Architect or charge
  for it.

## 3.39.3 — The task order can change while a task runs

- **The task order can change while a task is running.** Add a task or move one ahead of others, and the plan and the task list show it right away.
  When the current task finishes, the work follows that order.
- Also fixed: when two tasks had the same mark, the lower number could go first even if the plan had them the other way round.
  ([how](https://github.com/Druthulu/ProjectArchitect/wiki/Statusline-and-savings))

## 3.39.2 — A long run says what it's doing now

- **After its main loops, a long run says in plain words what it's doing,** with how far it is and the time left:
  `13/22 checking that every function has one source · ~4m left`. The finished counts leave the row then.
- **Coders and experts now make every long run print those lines,** existing commands it calls included. A run that worked on for 5 minutes or more
  with nothing but full counts tells its coder so when it ends, to be put right before it runs again. Until then its row says `counts done · still working`.
  ([how](https://github.com/Druthulu/ProjectArchitect/wiki/Statusline-and-savings))

## 3.39.1 — Yellow means a run may be stuck

- **A long run whose counts are full but that is still at work no longer turns yellow.** Its row says
  `counts done · still working 11m`. It turns yellow, as `no output for 6m`, only when it also prints nothing new for 5 minutes.
- **The time left follows the stage at work.** A count that starts when the others are full is timed by its own pace; until now only
  the coder's estimate was left then, and a fourth count never reached the row.
  ([how](https://github.com/Druthulu/ProjectArchitect/wiki/Statusline-and-savings))

## 3.39.0 — Working behind a gateway

- **If a gateway sits between Claude Code and the model providers** and handles your usage limits itself, tell Claude "my gateway handles
  usage limits". Project Architect then keeps out of its way: no buffer at 98 %, no check for a new task's room, no switch from Fable to
  Opus, and the bench doesn't watch your five-hour window. A limit an agent really hits still pauses its task. It's off by default.
  ([how](https://github.com/Druthulu/ProjectArchitect/wiki/Using-a-gateway)) (GitHub #32)
- **Work a gateway sends to a model that isn't Claude gets a statusline line of its own,** `Gateway · 2.4M tokens`, and counts in no
  Claude usage or savings figure. It shows only when a reply names such a model.
- **A task whose expert stopped on an error now says what the error was,** and whether resuming can help, instead of "failed: reason
  unknown". A refused model says so: resuming won't help until the model is changed.
- **The External, Anthropic Usage Credits and Gateway lines can be hidden now,** as the Pace, Session, Project and Account lines can.
  ([how](https://github.com/Druthulu/ProjectArchitect/wiki/Statusline-and-savings#turning-lines-off))
- **Retrievers stay small:** the ladder no longer takes `inherit` for them, and one typed into `.claude/pa.json` by hand is left out, said once.

## 3.38.1 — What usage credits cost you is kept for good

- Every request that Anthropic Usage Credits pay for is now booked on its own in the ledger, as external coders are. The count stays after a limit
  resets, and it no longer counts as use of your subscription, which would have made those figures wrong. Ask Claude what you have spent on
  usage credits, by month and project. ([how](https://github.com/Druthulu/ProjectArchitect/wiki/Usage-credits#what-you-have-spent))
- Claude Code's fast mode (`/fast`) is always paid from usage credits, at twice the normal price. It's now counted that way; until now it
  counted as subscription use at the normal price.
- On the statusline's Anthropic Usage Credits line, "left" was worked out from the monthly limit when Anthropic doesn't report your balance: with
  $5 bought and a limit of $40 it would have said "$40.00 left". Now it says "$40.00 monthly limit", and "left" only when Anthropic
  reports the balance.

## 3.38.0 — A usage buffer for your chat, and Anthropic Usage Credits

- **Work now pauses at 98 % of the 5-hour limit and of the weekly limit,** so there is always a little left for you to talk to
  Claude. The running task saves its progress, and goes on by itself two minutes after the reset. Until now only the 5-hour limit was
  looked at, at 90 % and before a new task, and the weekly limit could run out completely. Tell Claude if you want another buffer.
  ([how](https://github.com/Druthulu/ProjectArchitect/wiki/Usage-limits))
- **A new task needs a bit more room in the 5-hour limit, by subscription tier:** with the 2 % buffer, tasks start until 88 % on Pro, 93 % on Max
  and 96 % on Ultra.
- **Work can go on past the weekly limit with Anthropic Usage Credits,** if you turn them on in your account and in the project. It's off by
  default. A line on the statusline shows the tokens, what was spent and, when Anthropic reports it, what is left.
  ([how](https://github.com/Druthulu/ProjectArchitect/wiki/Usage-credits)) (GitHub #33)
- **When the Fable limit is used up,** agents on Fable start on Opus 5.6 at the same effort and go back after the reset. Until now a
  task stopped with "failed: reason unknown".
- A failed task is now judged by what the refused request says, not by the percentage. While credits paid, any other failure was taken for the limit
  and the task waited until the reset. (GitHub #33)
- **The wiki comes with every install.** Ask Claude how something in Project Architect works: it looks it up in the pages for your
  version and gives you the link.

## 3.37.5 — Choose your own models and efforts again, and savings worked out in one go

- You can choose the model and the effort of any agent again, the retrievers included. Type `/ladder` to see what runs on what, and tell
  Claude what to change ([how](https://github.com/Druthulu/ProjectArchitect/wiki/Install#choose-your-own-models)). 3.37.0 took this
  away. What you had then comes back by itself with this update, without entries that no longer do anything, and one line says
  what came back. (GitHub #31, #35)
- Each Claude subscription tier (Pro, Max, Ultra) has its own ladder. When your tier changes, Claude tells you once and only that
  tier's ladder is used. Without one, every agent runs on the models we recommend, and a yellow line on the statusline
  reminds you for a day. The other ladders are kept for when you go back.
- We still recommend a 5.6 model at medium for experts and coders. Each new one that runs on something else says so in one line,
  with a link to the reasons. A phase plan still can't ask for an effort.
- A change counts from the next agent on. An agent at work keeps the effort it started with.
- In long sessions the work at the end of each turn was cut off, so the savings and other figures fell behind, and working them out
  again took hours. Now one pass gives every agent's figures: under half a second instead of 15 in a session of 56,000 turns. The
  figures are the same. (GitHub #34)
- A subscription tier you set by hand with `accounts tier` now also decides which model an agent starts on. Until now only the
  agent files followed it. (GitHub #35)
- On a Mac, Project Architect now sees which subscription tier you are on. Until now it stayed on the one given at install.
- Before each release, Claude Code's own checking tool now runs on the mod. 3.37.4 lacked a declaration it asks for; nothing you would
  have noticed.

## 3.37.4 — The time left of long runs, and no old messages in an agent's view

- A long run that prints more than one count, such as `keys 0/566` and `plans 53/374`, no longer shows a wildly wrong time left.
  Project Architect multiplied the counts, as if every key needed all the plans, and read hundreds or thousands of hours. While the
  first count is still at 0 it now shows no time left. Once that count moves, the time left follows it.
- A coder isn't told to hand such a run over because of that number any more. While the first count is at 0, it hands over only when
  the count that is moving needs longer, on its own, than the coder can be kept warm.
- The time left grows while a count stands still. It used to stay at its last value, so a run that was stuck for twenty minutes
  still read "11 min left", and its coder could be left to go cold beside it.
- A new agent's view in the terminal no longer shows your older messages as if you had typed them there. The agent never got them
  since 3.37.3, but Claude Code still drew them. What you type to an agent yourself stays. A line may show for a moment before it
  goes, and the Claude app still shows them, because Project Architect can't hide rows there.
- A coder isn't asked to hand over a run that a version before 3.37.3 started, since such a run can't change hands.

## 3.37.3 — Long runs change hands, and no coder is woken cold

- A run that will take longer than a coder can be kept warm is handed to the task's expert while the coder is still warm. The run
  goes on, the expert waits for it at about a ninth of the cost, and a fresh coder does what is left. Project Architect
  goes by the run's own progress, not by the estimate.
- An agent can't message a coder whose cache has gone cold any more. It is told to brief a fresh coder instead.
- What you type goes to Claude only again. Since version 2.1.347 Claude Code copies your messages into every agent at work, and new
  agents started with your older ones. Project Architect now leaves those copies out, so experts, coders and helpers read only
  what they are briefed with.
- Stopping a coder's shell still stops its run, and a second run can't start on a log that is in use.
- In the Claude app, the small rows that keep an agent's cache warm now say `‹warmer ping›`. The wiki's page on
  [keeping caches warm](https://github.com/Druthulu/ProjectArchitect/wiki/Warming) explains them, and why they can't be hidden today.
  3.37.2 showed them as `[//]: #` by mistake.

## 3.37.2 — Shorter instructions, and why medium is enough

- Agents start with less to read. Each one used to load the rules of all the others; now each rule sits with the agent
  that needs it. Claude starts with about 2,800 tokens less, the other agents with about 1,600 to 2,000 less.
- Rules written for older models are gone: agents may tell you what they find while they work, a brief to a coder can be
  as long as it needs to be, and a coder searches the code itself instead of always sending a helper.
- A few instructions contradicted each other, such as who writes the plans. They agree now.
- The steps of one-time jobs, such as the `.run/` cleanup, come with the job instead of sitting in every agent's
  instructions for good. You can still ask Claude for a cleanup at any time.
- The wiki page [Why medium is enough](https://github.com/Druthulu/ProjectArchitect/wiki/Effort) is rewritten: the
  numbers for newer and older models, where higher effort still pays, and what our own tests can't show.

## 3.37.1 — Claude moves to the new model by itself

- When an update changes the model Claude starts on, a session you have open moves to it by itself, once, and one line
  says so. Until now an open or resumed session stayed on the old model until you typed `/model`. Your default model for
  other projects stays as it was, and a model you picked yourself is left alone.
- Project Architect no longer reinstalls itself because a session was closed after a few seconds.
- A reinstall of the same version isn't announced any more when an update is already on its way.
- After an update, work goes on at once instead of waiting up to two minutes for a check that was already done.

## 3.37.0 — Opus and Sonnet 5.6, and medium effort for experts and coders

- Every agent that ran on Opus 5.5 or Sonnet 5.5 now runs on Opus 5.6 or Sonnet 5.6. Claude, the experts, the coders
  and the phase planner were tested first and did about as well as before. The retrievers stay on Haiku 5.5.
  If you picked another model for Claude yourself, it stays.
- Experts and coders now run at medium effort at most (Pro's expert stays at low). In our tests, higher effort cost more
  and didn't write better code. A plan can't ask for another level any more, and an agent asked for at another level
  starts at medium, with a line saying why. The planner and the thinkers still run higher.
- If your phase plan still names effort levels, the planner takes them out right after this update, before any task
  starts. Nothing else in the plan changes, and there is nothing for you to decide.
- A `ladder` setting in `.claude/pa.json` is no longer read. It is kept there, renamed `ladder.old`.
- On Ultra, the auditor and the tasks marked for high effort no longer use Fable. Only the deep-thinker does, when you
  ask for it by name.
- Project Architect now needs Claude Code 2.1.354 or newer, the first version that knows the 5.6 models.
- Costs are right for the 5.6 models, and the price of a model that comes out later is looked up by itself, once a day.
  Weeks with a usage promotion no longer skew the allowance figures.
- The health check no longer warns that your project card is too long when only Project Architect's own lines make it so
  (#30). Thanks to TheWyn for the report.

## 3.36.16 — A saved key stays with its own address

- Editing an external-coder config and typing a different address no longer offers to keep the saved key: the key
  you saved goes only to the address you saved it with. Setup says the address is new and asks for its key; pressing
  Enter saves nothing and leaves the config as it was. Thanks to TheWyn for the report (#29).

## 3.36.15 — No false "couldn't reach the source", and setup asks for the address

- A session you close within seconds no longer leaves Claude an old "the update check couldn't reach PA3's source"
  message for the next time you open it. That message is about one start only; a later start drops it.
- Opening a project again while the previous start is still downloading PA3's update no longer reads as "couldn't
  reach the source": the second start uses what is already downloaded.
- The external-coder setup no longer fills in OpenRouter's address for a new config. It lists the common ones
  (OpenRouter, Anthropic's API, a local server) and asks you to type one.
- The External coders wiki page says plainly how the key is kept: in its own file, read by Claude Code through a fixed
  command, never through the coder's environment, the same protection Claude Code gives its own sign-in.

## 3.36.14 — External coders without the sandbox, and on your plan's API credits

- An external coder's key now lives in its own file, `~/.claude/pa3-ext/<config>/key`, and Claude Code reads it from
  there, so nothing the coder runs can see it. Your configs move over by themselves at the next coder run or
  `check`; there is nothing to set up again.
- On Linux and WSL, external coders no longer run their commands in Claude Code's sandbox. It left empty files in the
  project (`package.json`, lock files, `.env.*` and a few more) and a list of those names in `.git/info/exclude`, one
  more copy at every coder start. An empty `package.json` stops Node scripts in the project, and the list hid a real
  `package.json` or lock file from git. This update removes them once: only empty files git doesn't track, only where
  that list is, and only while no external coder is running. bubblewrap and socat are no longer needed.
- External coders now work the same on Windows, macOS, Linux and WSL: PA3's judge and fixed rules guard all of them,
  as they always did on Windows.
- The `LEAK` line is gone from external coders' reports and the statusline. It flagged every Claude model, so a coder
  could not run on Anthropic's own API.
- So an external coder can now run on Anthropic's API, which the monthly API credits of Max, Ultra and Team plans pay
  for. The External coders wiki page has the setup. Thanks to TheWyn for working this out (#29).

## 3.36.13 — A stopped task never resumes on an expired cache

- When you stop a task with Ctrl+C and later tell Claude to go on, its expert is resumed by message only while its
  cache is still warm. An expert you stopped before its first turn ended, and that stayed stopped past its cache's
  life, now hands over to a fresh expert with its progress and your note, instead of being woken on an expired cache.
  A paused task works as before.

## 3.36.12 — Plan work stays with the plan's agents

- Claude no longer does any part of a plan task's work, however small. A task's patches, files, checks and commits
  stay with the task's expert, and its coder does them. If a task hands Claude its work (such as "ready for you to
  land"), Claude sends it back to the expert with its answer.
- An expert no longer hands its task's work to Claude or to you. Everything the task needs, changes to the project's
  own tools included, is done by its coders, told so from the start. A step past the task's plan goes to Claude,
  who asks you only when it would change what the phase delivers.
- Claude still handles small requests you make directly, outside the plan.
- A project rule that gave Claude a plan task's work is now retired instead of followed.

## 3.36.11 — Every long run shows its progress

- The rules for long runs are now one short recipe that every agent reads: a long run goes under PA3's guard, and
  the script itself prints its counts at every level of its work, like `batches 2/7` and `keys 41/187`, and only
  when they change. A script written before this gets its counts added before it runs again. Agents no longer start
  a second "reporter" shell to print counts for a script; earlier wording allowed that.
- A guarded run with no new count for 5 minutes turns yellow on the statusline and says `no progress for 12m`, so a
  long run never goes quiet unseen.
- The guard's stall stop works again for runs that print the same count over and over: a repeated count is no
  longer taken as a sign of life. A busy run is still never stopped, however long it takes. A run that waits a long
  time on something outside your computer, like a download, can be given a longer stall time.
- Runs already going when the update arrives finish as they are.

## 3.36.10 — Clearer update messages, and one setting for a whole organization

- When a new release did not pass its public virus scan, PA3 now says it plainly: the update is held, PA3 stays on
  the version it has, and the next release that passes installs by itself. There is nothing to do; reinstalling
  would not help. The statusline shows this in yellow. Before, it was told like a broken release, with the
  reinstall steps.
- A release that really fails PA3's checks is now called a failed release check, not a signature failure, and
  Claude no longer suggests that a later release will fix it by itself.
- If a new release waits more than a day for its public scan, the statusline says so, instead of PA3 quietly
  staying on the version it has.
- **Team and Enterprise:** your admin can now use one value for every PA3 user in the organization:
  `~/.claude/pa3/mod`, which Claude Code reads as each person's own home folder. The wiki's Team and Enterprise
  page has the keys, a route for computers your company doesn't manage, and what each means.

## 3.36.9 — Updates work again after 3.36.8

- 3.36.8 rebuilt each release's archive in your computer's time zone, but the release was signed in the
  developer's. Outside that time zone every update check said the release was refused, and the public scan failed
  the same way. The archive is now always built in UTC, so every computer and the public scan get the same hash.
- **If you updated to 3.36.8:** PA3 keeps working, but it cannot update past 3.36.8 by itself. Reinstall once:
  download PA3 from https://github.com/Druthulu/ProjectArchitect (Code, then Download ZIP) and run install.cmd
  (Windows) or ./install.sh from its project-architect-3.0 folder. Updates are automatic again after that.

## 3.36.8 — Updates check the virus scan for themselves

- An update no longer takes the developer's word that a release was scanned. Before taking a new release, PA3 now
  rebuilds the release's archive from the signed tag and requires the exact hash the developer signed, so the
  VirusTotal report the tag links is a report on exactly the code being installed.
- It then waits until the public repository's own workflow has passed its new **release scan** job for that release:
  the job checks the signature, rebuilds the archive and reads VirusTotal's report on it. A scan that ran and failed
  refuses the release. The result is public, as an entry in the test report and a VirusTotal badge on the README.
- With your own free VirusTotal API key in `PA3_VIRUSTOTAL_API_KEY`, PA3 also reads the report itself and refuses
  unless no engine flags it. The wiki's Security page says exactly what is checked.
- Releases are now scanned as an uncompressed zip, which every git rebuilds to the same bytes; the tests check that on
  Linux, Windows and macOS for each release.

## 3.36.7 — Updates mid-task, and no report lost

- An update no longer waits for the running task to finish. It installs as soon as no agent is in the middle of a
  turn; long shells keep running through it. When Claude, an expert or a coder is at work, each is asked to reach a
  safe point and wait a minute or two while PA3 installs and reloads, then goes on by itself. Nothing is stopped. If
  someone hasn't paused within 10 minutes, the update waits for the next quiet moment instead. The install's own
  commit now takes only PA3's files, so work an agent has staged stays out of it, and it waits out another git command.
- An expert that sent its report as a plain message and then ended no longer shows as "went away without a report",
  with its task held as stopped. Its words now reach Claude, who carries on from them. Experts are told to start such a
  message with its report word (`question` when Claude must act first, such as landing a patch). On bfm-decomp, T22's
  report never reached Claude, and the task sat as "held: stopped".
- The "your turn" notification no longer fires in the moment between an expert finishing and PA3 deciding what that
  means. It waits for PA3's word, so it no longer looks like you are needed when you aren't.

## 3.36.6 — Team and Enterprise logins

- On a Team or Enterprise login, or a computer with managed settings, Claude Code's built-in guard skips hooks PA3's
  mods need, unless your admin installs them as your organization's. PA3 then can't refuse compaction, and its display
  trim ran on a model, which could fill the main session until every message failed with "Context limit reached". PA3
  now checks at each session start: where the guard skips its mods, or where managed settings turn on
  `allowManagedHooksOnly`, it does nothing and answers every message with what's wrong and the steps for your admin.
  The wiki's new Team and Enterprise page has the three settings your admin adds.
- PA3 now also refuses any compaction that reaches Claude Code itself in a PA3 project (a new PreCompact hook), so a
  compaction that gets past the mod is skipped instead of run on a model.

## 3.36.5 — No lost credit notes on Windows with Python 3.12

- On Windows with Python 3.12, a governance script that recorded two files in quick succession could lose the first
  record (the clock there moves in 15.6 ms steps), so the savings undercounted that read. Every record now keeps its
  own name.
- PA3's tests now pass on GitHub's Linux, Windows and macOS machines: the slowest mod tests get more time, and two
  statusline tests no longer take two samples in the same millisecond.

## 3.36.4 — A finished update no longer stays "running"

- On Windows, a finished update could stay marked as still running if PA3's statusline was reading its status file at
  that moment: the project then never said it had updated and never reloaded. The status is now written until it lands.
- PA3's tests no longer assume a Windows machine; they pass on Linux and macOS too.

## 3.36.3 — Tests on every release, and a Security page

- Every release now runs PA3's tests on Linux, Windows and macOS. The README links the runs, a test report and a
  coverage report.
- The wiki has a Security page, with every release's signature and VirusTotal report and how to check a release
  yourself, and a Tests page.
- PA3 no longer ships a JavaScript test file (the outline test writes its sample while it runs).

## 3.36.2 — A project no longer reinstalls the update it has

- After an update, a project could install the same release again every minute and say so each time; it now
  compares the version it actually installed.

## 3.36 — Signed and scanned releases

- Every PA3 release is now signed. Before an update installs, PA3 checks its signature against the two signing keys
  built into PA3. A release that does not pass, or a PA3 copy that fetches from anywhere but PA3's own repository, is
  refused: nothing changes, work goes on, and Claude says how to fix it (download PA3 again and run its installer).
- Every release is scanned on VirusTotal before it is published, and the release carries the result.
- Updates install the newest release, never anything in between.
- The installer scripts (`install.cmd`, `install.sh`) now run the installer you downloaded, which checks the release
  it installs.
- The offline line says PA3 checks again in 15 minutes (it still said 8 hours).
- `install.source` in `.claude/pa.json` is no longer used; an update removes it.

## 3.35.3 — Every open project notices a newer PA3

- An open project now notices within a minute when another project on the machine has installed a newer PA3, also
  in a session whose start installed an update itself (before, such a session never noticed).
- Saying "update pa3" to Claude now always starts the update check; before, Claude could take the words as handled.

## 3.35.2 — Updates install by themselves, no question asked

- PA3 now checks for a new release every 15 minutes while you work (it was every 8 hours). One check serves every
  open project on the machine, so GitHub is asked at most once every 15 minutes.
- A release it finds installs by itself, with no picker: the running task finishes first, nothing running is
  stopped, and the next task starts on the new version a minute or so later. Nothing is said in chat while it
  installs; the statusline shows it.
- Once it has loaded, Claude says one line: "PA3 updated to X (hotfix): what changed. No action needed; work goes
  on.", and a desktop notification says the same (and Discord, when a webhook is set).
- A project with `upgrade: ask` in `.claude/pa.json` still gets the picker; "Not now" asks again in 8 hours.
- A check that cannot reach PA3's source says so once, not at every check, until it gets an answer again.
- A project waiting to install a release another project already put on the machine no longer shows the restart
  line on its statusline.

## 3.35.1 — Every project catches up with the machine's PA3, and says so

- A project that was open when another project installed a newer PA3 notices it within a minute, says so, and
  installs it for itself after the current task, then loads it with no restart. No new task starts on its old
  files meanwhile.
- While a project is brought up to the machine's PA3, Claude says so, and the project only names its new
  version once that is done.
- Saying "update pa3" now checks for a new release right away instead of waiting for the 8-hourly check.
- An update that changed a setting no longer asks for a restart: Claude Code picks settings up by itself.

## 3.35.0 — Updates load themselves, and work goes on

- An update no longer needs a restart. Once PA3 has installed it, it loads the new release itself, says so in the
  chat with what changed, and work carries on. Only if that reload doesn't happen does Claude ask you to restart
  (`/exit`, then `claude --continue`).
- A session start no longer waits for you to say "continue": the work picks up where it left off by itself. Only a
  pause you asked for holds until you release it.
- The one-time `.run/` catch-up question no longer holds the running task, and a brand-new project isn't asked it.
- When an expert or coder starts a long run, PA3 reminds it at that moment to print both counts for nested work, so
  the statusline shows real progress and time left from the start.

## 3.34.4 — Long nested runs show both counts

- A long run that works through batches of items now shows both counts on its statusline line, such as
  `batches 0/3 · keys 41/187`, and its time left follows the finer count, so it gets a real estimate within minutes
  instead of hours of guessing. Experts and coders print both counts for such runs from now on.
- Experts and coders no longer mistake Claude Code's closing `[exited with code 0]` line for the last thing a script
  printed.

## 3.34.3 — Every long run's line shows its progress

- A long run's statusline line now shows its progress, time left and processor use when its command builds the log
  path from a variable it sets itself (`P=.run/x; … --log $P/run.log`), even when the run's output is sent into that
  same log. 3.34.2 still missed that case. A run already going when you update picks this up without a restart.
- When a run's output is sent into the guard's own log, the guard adds its lines to the end of the log; before, its
  closing lines could overwrite the start of the log.

## 3.34.2 — Long runs show their progress, and PA3 never cuts them off for time

- A long run under PA3's guard now shows its progress, time left and processor use on its statusline line however
  the command was written. Before, a run whose log path used a variable (`--log $P/run.log`) showed only its title
  and elapsed time.
- The guard sees the whole run, including work that starts in its own process group or session, as a project's own
  batch watchdog may do. Before, it saw no processor use there and could stop a busy run as a stall after 10 minutes.
  Stopping a run now stops that work too.
- PA3's guard no longer stops a run for taking too long. It stops only a run that has stalled (no processor use and
  no output for 10 minutes); one that runs past its estimate goes on, and its line stops counting down.

## 3.34.1 — Shell lines that read well, shells agents can stop, and work that resumes

- A shell's line on the statusline now carries the coder's own title for the run, such as `Run pass-1 batch md_01 via
  loop`, not just the script's name. Its progress comes only from the `PROGRESS:` lines the run prints; a raw line of
  its output is never shown, so the line no longer fills with internal noise. Coders add a `PROGRESS:` line to an
  existing script they start again when it has none.
- Claude, experts and coders can stop a running shell themselves, so when you ask Claude to pause all work, the
  shells stop too. Claude's note of what is running lists each running shell for this. An agent is still never
  stopped: it gets a message instead. A run under PA3's guard stops whole, its child processes included.
- When you tell Claude to resume work, it releases everything holding the queue. Before, it could miss the hold your
  own message sets, and nothing ran until you asked again.

## 3.34.0 — Long runs show their progress, and plans carry fuller titles

- Coders now put any run expected to take more than about 10 minutes under PA3's guard. Its shell line on the
  statusline shows the run's latest progress, the time left and the processor cores it uses:
  `◐ shell loop.sh · running 2h10m · chunk 29/31 · ~14m left · 7.8 cores · coder waiting`. A run that stalls (no
  CPU and no output for 10 minutes) or runs past twice its estimate is stopped: its line turns red and one line in the
  conversation says why, which also reaches your phone. A shell outside the guard shows its latest line of output.
- The planners write every phase and task title as a short name and what the work does, 10 to 15 words, and the plan
  check warns about a title much shorter or longer. The statusline's first line shows the phase with its title
  (`Phase 3.45 · Struct consolidation: … · 15/28`), task lines show their whole titles, and the terminal tab and the
  prompt's border show the phase's short name. Plans you have now keep their titles; ask Claude to re-title one.
- The band counts the tasks done out of the plan's total, the same count as the statusline. It used to show the
  task's place in the plan.
- A reply from Claude that a very busy disk kept from showing (the conversation showed `‹sent›` instead) now shows a
  few seconds later, so you no longer have to ask for it again.

## 3.33.5 — No old shell lines on the statusline

- A shell line could stay on the statusline long after its shell had ended (bfm: `shell loop.sh · running 2d12h ·
  coder waiting`, from a coder stopped two days before). It happened when a coder handed back while its shell still
  ran: Claude Code then ended the shell and sent no notice, and nothing cleared the line, not even a restart. Now the
  line goes once the coder's report is delivered, and every line from before a restart of Claude Code goes at the
  first turn after it. A coder that says it waits on its shell keeps its line until the shell ends, as before.

## 3.33.4 — A user folder with a space works, and long plans open in the plan view

- On Windows, a user folder whose name has a space or an accented letter (`C:/Users/Jéan Dupont`) broke PA3. Updates
  stopped after their second step but said they were done, so the project stayed on its old version. Hooks failed on
  every tool call, and some of Claude's plan changes and the phase close were refused. Now updates run to the end,
  hook and statusline commands quote their paths, and those commands are accepted. A project left behind by this
  catches up at its next start. Nothing changes for a folder without a space.
- A plan with many long lines (none over the plan view's 4,096-character limit) could still be too heavy for the plan
  view. It then fell back to a pane and a picker. The plan view's copy is now wrapped until it fits, so such plans open
  in the plan view. The plan itself stays as written.
- The planner now knows that tasks run one at a time, and that a task marked for review holds the next one until you
  answer. A plan no longer promises work going on behind such a stop.

## 3.33.3 — A coder that outlives its expert stays the task's

- When a task's expert is replaced while one of its coders still works (the expert went cold during a long wait, or
  handed off, or a restart cut it off), that coder now stays the task's. The feed shows it as the task's coder
  (`Coder · T22`, green), not a white `pa-coder` with no task, and its finished report gets its card.
- Its report goes to the task's current expert, with a first line saying an earlier expert started it. Before, it
  went to the replaced expert, and a report wakes a finished agent from its transcript: two experts on one task, the
  old one on a cold cache.
- The task waits for that coder. Before, the new expert's report could be accepted while the coder was still at work.
  The keep-warm pings, an update's install, Claude's "running now" note and the progress a fresh expert reads count
  it too. On bfm-decomp a coder ran a chunk loop for hours across its expert's replacement.

## 3.33.2 — Terminal only, one window per project

- PA3 runs in Claude Code in a terminal only. A session in the Claude desktop app now does nothing: it starts no
  Claude, runs no task and installs no update, and answers every message with the two commands that open the project
  in a terminal (`cd "<project>"`, then `claude`), or, when the project is already open in a terminal, says to close
  the desktop session and continue there. On a reporter's machine a desktop session left open in the background held
  the work all morning while every "go" typed in the terminal went nowhere. (GitHub #22)
- One window per project. A second window on a project that is already open, in a terminal or anywhere else, does
  nothing and says to close it and keep working in the first. The "conversation only" mode is gone, with its
  statusline line. Once the first window has closed, the second one takes over at its next message. The same session
  resumed in two terminals counts as two windows; a `/clear` in one window does not.
- Closing a window with `/exit` hands the work over at once, so a window opened right after is never refused.
- A desktop session that still holds a project's work from an older version no longer blocks the terminal: the
  terminal takes the work over.
- The planner now runs at xhigh on Ultra and Max (was max) and at high on Pro (was medium). A task marked
  `effort: xhigh` now gets its expert at xhigh on every plan; before, only `effort: high` raised it.
- A background shell running an hour or more reads like the task row on the statusline: `4h59m`, not `299m 26s`.
- `/pa-bugreport` names each session's app (terminal or desktop app) and the app of the session that holds the work.

## 3.33.1 — The statusline's background work stays light

- The work behind the statusline's usage and savings figures took several minutes of a full CPU core for every
  refresh, and longer each week, so it ran nonstop while you worked and stayed busy after Claude Code closed. Each
  savings figure re-read every session you ever had, hundreds of times a pass. Now each turn's saving is worked out
  once and kept, and a window's, month's or lifetime's figure adds those up. On a ledger of a few months a pass went
  from about 7 minutes to about 15 seconds. The figures are the same. (GitHub #19)
- The first start after this update works out the savings of your past sessions once, in the background: about half
  a minute on a few months of use.
- A long pass of that background work can no longer start a second copy beside it.
- When a session switched accounts, one account's savings split by model could include savings earned under the
  other account. Each account's split now adds up to its own figure.
- The "whole account replayed as one session" estimate is now worked out only when you run `pa_ledger.py report`,
  which replays it every time. Summary passes no longer spend minutes on a number the statusline never shows.
- `"savings": {"tally": false}` in the ledger's `config.json` goes back to re-reading every session, should a figure
  ever look wrong.

## 3.33 — Scratch stays tidy, and every project catches up

- An expert that disappears is no longer reported as stopped by a Ctrl+C. Only a real stop (Claude Code lists the
  agent as killed) is a Ctrl+C. Otherwise Claude says the expert went away without a report, and when its coder's
  report never reached it, Claude tells you what that report says instead of recommending a resume. On bfm-decomp a
  full disk lost the coder's "the disk is full", and the night ended on a picker blaming a Ctrl+C nobody pressed.
- When the disk fills for a few minutes, PA3's messages between its parts and its journal entries are written again
  once there is room, instead of being lost. Lines Claude Code itself could not save to a transcript stay lost.
- `.run/` stays a temp folder all phase long. A coder deletes the copies it makes (tree copies, build output) when it
  is done with them and says what it left. An expert, at its task's end, moves what later tasks, docs or tools need out
  of `.run/` and clears leftover copies. A tool never relies on a phase's scratch: when its data is missing, it
  rebuilds it or stops with a message naming the command that does. `tools/run_cleanup.py --cites` lists the tracked
  files that still point into `.run/`.
- Every update now refreshes PA3's own lines in your card (`HOW_WE_WORK.md`) and `CLAUDE.md`. Until now that ran once,
  when a project first joined, so later changes never reached existing projects. Lines your project had edited go to
  Claude to merge after the restart. PA3's lines no longer count toward the card's size cap, and a fresh Claude sees
  all of its part of the card (it was cut at 6,000 characters).
- Once, after this update's restart: Claude offers to catch up `.run/` (earlier phases and this phase's finished
  tasks). What later work still needs moves to its proper place, each tool that relied on scratch is made to rebuild
  its data or say so, and Claude shows what it would delete, with sizes. Nothing is deleted until you say yes, and
  "Not now" asks again at the next start. Work resumes when you say so.

## 3.32.23 — The Session line's "fewer" and "longer" stay right after a /login

- The Session line's `N% fewer · lasts Mx longer` divided the whole session's savings by Claude Code's own cost
  figure, which starts again at $0 after a `/login` or a restart. A long session that had switched accounts read
  95% fewer and 18.5x longer instead of 64% and 2.8x. Both now come from the same figures as the line's `x/y of 7d`:
  the session's spend and savings in the seven-day window.

## 3.32.22 — A usage limit pauses the work, and the work stays in your window

- When an expert or coder hit your 5-hour or weekly limit in the middle of a task, PA3 took it for an unknown failure
  and waited for Claude, whom the same limit blocked, so the task stood still until you typed. Now the task waits for
  the limit to reset and starts again by itself, and the main session says so: "T7 paused: 5-hour limit reached.
  Resumes at 18:52."
- A task that finished while a question or the plan view was open waited for your answer before the next one started.
  It is now handed on at once; only the plan view still holds the next task's start until it closes.
- Your message or answer could share a turn with Claude filing its records, and that turn's reply isn't shown, so you
  got no answer. Filing now waits until Claude has answered you, and at a usage limit it is no longer retried every
  30 seconds.
- PA3 turns off Claude Code's agent view in its projects (`"disableAgentView": true` in `.claude/settings.json`). With
  tasks running, `/exit` offered "Move to background and exit", which kept PA3's work running in a background session
  you couldn't see or steer. Now `/exit` stops the running work, and your next session picks it up where it was.
  Agent view, `claude agents` and `--bg` stay on in your other projects; remove the line to have them here.
- A second window open on the same project shows `conversation only · the loop runs T5 in 28319876` on its statusline:
  you can talk there, and the work runs in the other session.
- External coders: the rule against paths outside the project now ignores letter case on a disk that ignores it
  (macOS's default), so `~/downloads/<project>` is the project `~/Downloads/<project>`. `pa_ext.py runs` names the real
  command of a refusal that starts with `export VAR=…`, and shows refusals outside the project or to the network with
  their reasons.

## 3.32.21 — Edits show when they happen

- Lines and file edits from experts and coders sometimes reached the main session one step late, only when the next
  one arrived, so the last one before a long command could wait minutes. They now show as they happen.
- A command that changes two or three files now shows each file's changes, as an edit does. Four or more still show
  as one line naming them.
- A file a command changed that Claude Code shows no changes for (a very large file, or a deleted one) was counted
  twice ("Changed 2 files" for one file) with a meaningless "(+0 -0)". It now shows as one file, by name.

## 3.32.20 — No false stops, and you see what coders do

- When a coder finished just as its expert had dropped off Claude Code's agent list, PA3 could take the expert for
  stopped with Ctrl+C: Claude told you the task was paused, sometimes that a coder had stopped partway, and the task
  waited for your answer. That no longer happens. A real Ctrl+C still holds the task as before.
- The main session now shows the line an expert or coder writes before it waits for a long command or a helper ("The
  gate suite is running now"). Before, those lines showed only in the agent's own view.
- Files changed by a command, such as a script that rewrites a table, now show as an edit card too, as edits made with
  the edit tools always did: one file with its changes, or one line naming the files when a command changes several.
  A command run in the background shows none.
- If you switch models with `/model` while Claude is answering, or while its planner or another helper is still at
  work, the switch now waits until Claude is free, so Claude never re-reads its whole conversation without the cache.
  A short note in the transcript says so, and how to switch sooner. Your first message after that starts a fresh
  Claude on the new model; switching back cancels it. Since Claude Code 2.1.327 such a switch was otherwise lost.
  `/effort` changes apply at Claude's next step and keep the cache.

## 3.32.19 — A pause holds until you say go

- When you ask Claude to pause and the running task's expert finishes the task instead of stopping partway, the next
  task no longer starts. The work stays paused until you tell Claude to go on.
- Signing out of Claude Code, for example to switch accounts, no longer makes PA3 think its mod failed. Before, the
  next session started a reinstall for no reason.
- That reinstall, PA3's self-repair, never ran for anyone who installed from the download: it stopped at once
  without a word, and its "update running" mark held every task for 20 minutes. It now reinstalls as meant, and if
  it ever cannot, Claude tells you the reinstall failed and the work goes on.

## 3.32.18 — Claude's replies show in long sessions

- In a session open for weeks, Claude's replies could stop showing in the main session. It happened after Claude
  started a planner or another job of its own: Claude Code then takes only its first reply as a hand-back, so PA3
  sends the later ones through the activity feed. Claude Code shortens a long feed line, and PA3 reads the full
  reply back from the feed's log, which had grown past the 4 MB a mod may read. PA3 now starts a new log every 1 MB
  and keeps one older one, so replies show however long the session runs. The summary of the feed that goes to
  Claude with your messages works again too.
- The statusline's task rows skip superseded tasks, as they skip finished ones. After a replan, the tasks it moved
  to a later phase stayed near the top of the plan and filled two of the three rows; the rows now show the work left.

## 3.32.17 — A stopped agent's shells leave the statusline

- A background shell of an expert or coder you stopped (Esc or Ctrl+C) no longer stays on the statusline. The stop
  ended the shell too, but nothing told PA3, so its row kept counting up as "running" for hours and moved under each
  new task. PA3 now removes it when the next agent turn starts, usually seconds after the stop.

## 3.32.16 — Account switches add up, and Fable 5.2

- The Session line no longer shows ?/? after you sign in to another account in the middle of a session. The
  session's usage in a window still counted its turns on the account it had left, so it seemed to cost more than its
  new account's whole window. It now counts only its turns on the account it is on.
- An agent that was running when you switched accounts now books each of its turns to the account it ran on. Its
  whole cost used to go to the account the session was on when the agent finished.
- Plans put an inbox item's id at the end of a task's title, `real returns for the s32 functions (I4)`, so a task
  list that shows only the start of a title shows the work, not just `I4`.
- Fable 5.2 replaces Fable 5.1 for the hard expert and the auditor on Ultra (at medium effort, as before) and for the
  deep-thinker you ask for by name, which now runs at xhigh instead of max. Fable 5.2 costs 20% less per token.
- PA3 now knows Fable 5.2's prices. Since Claude Code 2.1.321 made `/model fable` mean Fable 5.2, PA3 priced those
  turns as Fable 5, with cache reads five times too high; turns from now on are priced right.

## 3.32.15 — Busy projects keep their mod, and busy days stay in reach

- On a busy project, PA3's mod no longer switches itself off seconds after each start. It kept a monthly index of
  the journal and re-read the whole month after every message, and on a project writing thousands of journal entries
  a day Claude Code stopped it as stuck. The index is gone (only the bug report read it); any old index file is
  deleted at the next roll-up.
- A busy day's conversation now reaches a fresh Claude, and a restarted task's notes reach its fresh expert. PA3
  packs each finished day of the journal into one file, and the mod could not read a file over 4 MB, so such a day
  was left out. A small Python reader now reads the journal for the mod.
- "Remember what we decided about X?" now reaches talk from before the project's records, or never filed: when the
  records have nothing, Claude has a helper search the journal and reads the lines it finds.
- `/pa-bugreport` shows the mod version actually loaded, and `.claude/pa.json`'s `pa_version` now follows each update
  instead of keeping the version that first set the project up.
- Agent version numbers were recounted to one step per release that changed the agent, so a few agent files get a
  one-line update.

## 3.32.14 — Red shell lines leave the statusline too

- A background shell that failed now also leaves the statusline 2 minutes after it ended. 3.32.11 did this for the
  band only, so the statusline's own line for the shell stayed red until its agent reported, sometimes for the
  rest of a long task.

## 3.32.13 — Interrupted agents count on your account

- The Session line no longer shows ?/? for a window after you interrupt Claude or an expert. An agent still running
  when its session ended was booked with no account, so the session seemed to cost more in that window than its whole
  account, which the line shows as ?/?. Its cost now goes to the account the session is on.
- A one-time repair runs after the update: turns already booked without an account go to the account their session
  was on at the time, and the usage summary is rebuilt, so each account's weekly figures include them. On one machine
  that was 261 turns; the Session line's 7d figure was right again at once.

## 3.32.12 — Updates that say they loaded, and notes kept across midnight

- After an update installs on its own at a session start, the restart now always opens with "Project Architect
  <version> is installed and loaded", and work goes on. The start could wipe the note the install left, so the
  statusline showed no "installing" while it ran, no restart said the update had loaded, and Claude kept asking for
  one more restart. Updating to this release is the last time that can happen.
- When a task's expert is cut off without leaving its progress file (a crash, a closed terminal, a restart), PA3
  writes one for the fresh expert from the journal: what was committed, what the expert and its coders noted, and
  their last reasoning. An expert that had started on an earlier day lost that part, because PA3 packs each finished
  day of the journal into one file, and the fresh expert started from git alone. PA3 now reads the packed days too.

## 3.32.11 — Planning at max on Max, and a card for each new phase

- On Max (the plan called Max 5x until October 30), the planner now drafts plans at max effort, as on Ultra (the
  former Max 20x). Pro stays at medium. A generation plan can still lower it for a phase that needs less.
- When planning starts, Claude now posts a short card in plain English: what the phase is for and what it unlocks,
  what it builds, what must not change and how big it is. You know what is being planned while the planner works.
- An update is now named by what it brings. One that crosses a feature release is "a feature update", titled by
  the releases it brings: going from 3.30.9 to 3.32.1 used to say "a hotfix".
- A rule the auditor proposes after a phase is now asked as a rule (add or reject) and goes into the project's
  rules. It used to be asked as a tool to build.
- The plan check now refuses a `wait-for` the loop can't run, such as a wait for your answer written in words. Such
  a plan used to pass, then stop the loop when the task came up. A wait-for names a file and the text it must hold;
  a wait on you is a review stop.
- A background shell that failed now leaves the band 2 minutes after it ended, instead of staying red until its
  agent reported. Coders also end a background command with the step that matters, so a count of zero at the end
  no longer shows as a failed shell.
- The journal's month index now lists every agent's entries. It left out the expert's, planner's, retriever's,
  auditor's and curator's, about a third of the journal on one project.
- The docs use the plans' new names: Ultra, Max and Pro. PA3 reads your plan from your login as before.

## 3.32.10 — Rules explained before you choose, and three fixes from GitHub

- When you approve a phase plan that proposes rules, each rule now comes with a short card in plain English before
  its question: why it is proposed, with what went wrong last phase, what it will fix and what it costs. The planner
  writes it from the task that proposed the rule. Tool candidates get the same card. The questions and their
  recommended answers are as before.
- A reopened task now counts for the tasks that wait on it. When T30.8 is reopened as T30.9 and T30.9 is done, a
  task that depends on T30.8 (or on T30) starts. It used to stay blocked until the old versions were marked done by
  hand. (GitHub #11)
- The usage summary is rebuilt by one process at a time. A rebuild that ran longer than 10 minutes let a second one
  start, and each one removed the lock when it finished, so copies piled up at full CPU. A rebuild that takes a
  minute or more now leaves its time in `hooks.log`. (GitHub #12)
- Claude no longer answers one message twice. When Claude answered quickly, PA3 could take it for lost and give the
  message to a fresh Claude, which answered it again, sometimes with a second picker for the same question.
  (GitHub #13)

## 3.32.9 — A tidier journal, and fixes that take effect at once

- The journal no longer fills git with thousands of small files. Each entry is still written as its own file, so
  several agents can write at once, but git now gets only the day files PA3 packs them into, plus the index and the
  records list. The update adds the `.gitignore` line that keeps the live day folders out.
- A finished day is packed at the next session start, and now also every 8 hours of a session that stays open, since
  a session can run for weeks.
- Entries from external coders, and entries numbered past 999 in a long session, are packed and read like the rest.
  They used to stay behind as loose files (one project had nearly 5,000), and a decision numbered past 999 would not
  have been seen.
- After an update, the usage summary runs the new version right away. A busy session could keep the old one running
  for an hour, so a fix to the statusline's figures seemed not to work.
- 3.32.8's one-time savings repair now finishes even if it is interrupted partway through.
- The Project line no longer shows an empty `· ·` before "2 accounts".
- External coders' "outside the project" rule reads a relative path from the folder the coder's shell is in and
  follows each `cd` in the command, instead of reading it from the project root. A quoted string (such as a C
  `#include`) and a path with a variable now go to PA3's judge instead of being refused outright. On one project
  8 of the rule's 11 refusals had been wrong.
- Learning mode no longer counts a whole read of a big file that the read guard turned into the file's outline, or
  a call PA3's judge couldn't answer because your plan hit its usage limit. On one project that alone would have
  let 9 more of its last 60 runs count as clean.

## 3.32.8 — Honest savings, steadier statusline rows

- The savings were inflated. Each time an agent read PA3's journal of decisions, the ledger counted the whole
  journal as text a plain Claude Code session would have had to type, and as context it would have carried: on a
  busy project, about two thirds of a week's measured savings. A journal read now counts nothing (a plain session
  has no journal), and a one-time repair takes the credits already booked out of the usage ledger and rewrites the
  savings they touched, so the Session and Project lines show lower, honest figures. Claude tells you once when the
  repair has run.
- An external coder's statusline row lost its model and token count when its expert added anything after the brief
  on the command line, such as an output file. The row is now named from the brief itself.
- The Session line could show `?/?` after a turn when the session was the only one spending in its window: it
  compared the session's cost with an account total refreshed only when the usage reading changes. It now compares
  with the account's total taken at the same moment.

## 3.32.7 — External coders count their tokens and hand off on time

- An external coder's row on the statusline now shows how much context it is using, and the External line's
  tokens and spend move while coders run instead of only when one finishes. OpenRouter sends a reply's token
  counts only at its end, so PA3 never saw them while the coder ran and they read zero.
- The same count is what tells a coder to save its progress and hand off at its context limit (350k tokens by
  default), so external coders never got that ask: some ran far past it, and one ran until its model refused the
  prompt as too long. They now get it on time, as in-house coders do.
- A coder that `pa_ext.py run` turned away at the start (learning mode, a full lane, or the same coder already
  running) no longer leaves a red `✗` row on the statusline until its expert reports. It never ran; the expert
  starts it again when it is allowed to.

## 3.32.6 — No more question marks on the Session line

- The Session line could show `?/?` for both usage and savings when the session was the only one spending in that
  5-hour or 7-day window, for example a single long session on a machine. A rounding difference of less than a
  millionth of a dollar made the session look bigger than its account, which the line treats as mixed-up data. It
  now shows the real numbers; a genuine mix-up still shows `?`.

## 3.32.5 — Updates that can't get stuck

- An update check no longer cuts a slow download off. A session start still waits only a few seconds for it, since
  Claude Code ends PA3's start hook at 15 seconds, but the download now finishes in the background and the next check
  uses it. Before, it was thrown away after 8 seconds and reported as "offline", so a setup that downloads slowly, such
  as WSL reading PA3's source from a Windows drive, never caught up and stayed on its old version.
- Installing PA3 no longer gives up when its first download takes longer than 8 seconds on a slow connection.
- If an update fails, Claude now says "Automatic update failed: manual update required" and gives you the one command
  to type. The statusline shows it in red, and no task starts until PA3 is updated. Tell Claude to go on without
  updating and work goes on for that session, or ask Claude to try the install again.
- A release that comes out while you work is offered every 8 hours until it is installed: "Not now" no longer means
  not again.
- When an update check can't reach PA3's source, Claude says so with the same command, at a session start and at the
  8-hour check.

## 3.32.4 — Pictures reach Claude

- A screenshot or picture you paste or drag into the prompt now reaches Claude. Claude Code saves each one to a file
  and names that file in a hidden note beside your message. PA3 looked for that note too late and always missed it,
  so Claude saw only "[Image #1]". Now the note goes with your message and Claude opens the file. This works for
  screenshots pasted straight from the clipboard too, not only for files you drag in.
- After an update, the restart now says the new version is installed and loaded. When a newer release came out
  between the update check and the install, PA3 installed the newer one but kept the older number. The restart then
  said nothing, and the old "restart" line stayed the last word. The toast and the statusline now name the version
  actually installed.
- When a session start installs an update, Claude now says so in the chat ("Installing Project Architect … now;
  please wait"), as it already did for an update you chose. Before, only the statusline showed it. An install runs on
  the version you had, so you first see this line on the update after this one.

## 3.32.3 — Reports that come after a wait

- A helper that stops while its own background work runs, such as a long build or test, now gets its report through
  when that work ends. Since Claude Code 2.1.299 such a helper first sends a notice that it is waiting, and later its
  report with the same task id. PA3 took that report for a repeat and dropped it, so the task's expert never heard, and
  the task was held as if you had pressed Ctrl+C.
- The same went for a helper Claude sent another message to, such as a planner asked for a revision: its second report
  never arrived. Now only a true repeat is dropped: the same report twice, or the notice that only points at a report
  already passed on.

## 3.32.2 — Statusline lines you can turn off

- The Pace, Session, Project and Account lines each have a switch now: `pace_line`, `session_line`, `project_line`
  and `account_line` under `statusline.show` in `~/.claude/usage-ledger/config.json`. PA3 lists all four there; set
  one to `false` to hide that line. The change shows within seconds, in every open session.
- Everything else on the statusline always shows. The old switches for single figures, and `fewer_numbers`, are
  retired: the update removes them from your config.json. If you hid lines with them, set the line switches above
  instead.

## 3.32.1 — Holds that answer, reports that arrive, and a bug report

- When Claude releases a hold (a question, a stop, a session start) while PA3 is still checking for updates, an update
  is running, or a new PA3 is installed but not yet loaded, Claude now hears at once why it waits and what lets it
  go on: the check answers by itself within two minutes, the update ends, or you restart Claude Code (`/exit`, then
  `claude --continue`). The release then goes through by itself. Before, it waited silently, and Claude could think
  your own message had blocked it.
- When Claude Code's auto-mode check gives no verdict on starting a task's expert (a passing fault in Claude Code),
  PA3 no longer stops the task with a question. It tries again after 30 seconds, up to three times, and only the third
  refusal stops it, saying so. Any other refusal stops it at once, as before.
- PA3 now records who started each helper itself, as the helper starts. Claude Code sometimes leaves that out, and
  then a coder's finished report could reach the main chat instead of its expert, which never woke and was later
  shown as stopped. Reports now reach the right expert, and the loop and the running-now note count that coder as
  the expert's.
- The reminder about external coders now comes once per project instead of at every session start. To have it back,
  run `PY tools/pa_ext.py set --remind on`.
- New: `/pa-bugreport`. One command writes a file to attach to a GitHub issue, with what we need to find the cause.
  Your home folder, user name, email addresses and anything that looks like a key or password are taken out; read
  the file before you attach it.
- The memory curator can write files again: without it, sorting memories failed on a fresh install.
- On Team and Enterprise plans, Claude Code's security guard can skip PA3's hooks; the FAQ says what to ask your admin.
- After a PA3 update, restart Claude Code (`/exit`, then `claude --continue`) before carrying on.
- Updating now replaces the old `rhythm` setting in `.claude/pa.json` with `"drive": "autopilot"`, so there is a key to
  edit. A project that already has `drive` keeps it, and `rhythm` is simply removed.

## 3.32 — A project's past

- Installing PA3 moves a project's history aside, so a fresh Claude could lose sight of what was settled before the
  install. Now a fresh Claude starts small and looks up the rest: the past stays where it is, and PA3 tells every agent
  where to find it.
- A fresh Claude starts with the card, the plan, this generation as one line per phase with the three newest recaps,
  the current phase's outcomes, the outcomes that change how work is done from any phase, and your last exchanges word
  for word, even when they are already filed, so it picks up the conversation where it was. Every other outcome is
  one search away in `.claude-state/journal/TOPICS.md`.
- The docs index: `docs/PRE_PA3_INDEX.md` lists a project's older documents, one line each, then where its transcripts
  and memory archive are. A script builds it once, at install or after this update, and no agent loads it: one line in
  `CLAUDE.md` tells agents to check it before they change something or explain why it is that way. Notes saved under
  `docs/history/`, such as claude.ai chats, are listed like any other document.
- The PA3 intake: once per project, at the first session after an install or after this update, one agent reads the
  project in the background. It sorts the memories when a first run owes it, with no question first; maps the docs and
  writes a `## Living docs` section on the card (each doc, what it answers, when to update it); and writes
  `docs/PRE_PA3_STATE.md`, one page on where the project stands, which every fresh Claude starts with until the
  project's own records replace it. A card lists the steps and one line says when it's done. Talk goes on, and no plan
  starts until it's done; it reruns if stopped, and after three tries planning goes ahead and Claude says what's missing.
- The phase history: a file with one line per phase and this generation's recaps in full, added to at each close.
- The card's limit goes from 7,000 to 10,000 characters, to make room for the living docs.
- New setting, `drive`, in `.claude/pa.json`. `autopilot`, the default, is how tasks have always run. In `coop` nothing
  runs while you and Claude talk: a batch you lock in goes on the plan and runs on its own, never interrupted, and when
  it ends everything stops and Claude brings the results. There are no reminders, no close question and no nudge toward
  the next plan, and the phase closes on your word. Tell Claude to switch, or edit the key. The setting is read at the
  next task boundary, and it shows at the end of the statusline's Session line. The old `rhythm` setting is gone.
- Install fixes: a migration moves a project's PhaseEnds into `phase-ends/`, which the plan and PA3's own agents read,
  and leaves the rest of its old folder where it was; a project that kept them in another folder stopped at its first
  plan. A document edited in the last 30 days stays where it is, the migration's own PhaseEnd never takes a real phase's
  number, and `CLAUDE.md` names the project's real `phase_ends_dir`.
- A planner now checks each plan against every outcome in force, instead of only the outcomes that change how work is
  done. A plan that contradicts one names it and says why. Claude's filing to-do no longer asks it to copy those
  outcomes into the plan or the card: experts still get them in their briefs and planners read them anyway.
- New page: [How PA3 knows a project's past](https://github.com/Druthulu/ProjectArchitect/wiki/Project-past).

## 3.31 — The journal records

- A fresh Claude used to start from the newest part of your conversation, word for word: about 40,000 tokens, and
  nothing older than two weeks. In a busy project that is about one day, while a phase runs two or three weeks, so
  what you had settled a few days earlier was gone ("we already decided that…"). Now what a conversation settles
  survives by whether it still holds, not by how old it is.
- Claude files records of your conversation: per topic, your idea in your own words, what Claude confirmed or
  corrected and why, and the outcomes: a decision we now follow (and what it replaces), a finding with its evidence,
  an idea parked for later (and where it should go), plus a one-line headline. Claude's own calls and the results it
  relayed from tasks count too, not only what you said yes to. A discussion not settled yet is filed as an open item
  saying where it stands, so a fresh Claude can pick it up. PA3's own housekeeping (update offers, reminders, cleanups,
  warming) is never filed. The journal still keeps every exchange word for word.
- Filing happens on its own, in a turn you don't see: after 15 quiet minutes, and before Claude is replaced (a new
  topic, a full context, a `/model` switch: the warm Claude files at the end of the turn that made it due, so a
  message you send right away waits for the filing and reaches the fresh one). The main session shows one quiet
  `Filed: <topic>: <headline>` line per topic, so an outcome written down wrong is caught the day it is written
  (`journal.show_filed` in `pa.json` turns it off). Filing does not count as a real turn for keeping caches warm.
- Records are never rewritten. A later outcome replaces an earlier one or retires it. When an outcome overrides a card
  line, a memory or a rule, Claude narrows or retires the old one in the open with your next message, rather than
  leaving it live and outvoted; a decision that changes how work is done lands in the plan or the card.
- A fresh Claude now starts from the exchanges not filed yet, word for word, then every outcome still in force, then
  the headlines of earlier topics. Every outcome is listed in `.claude-state/journal/TOPICS.md`, so "remember what we
  decided about X?" is one search and one short read. A project that has filed nothing yet starts as before.
- Experts get the outcomes that change how work is done in their brief, and the planner reads them before drafting
  a plan. Both treat them as binding: an expert asks rather than contradict one, and a plan names any it departs from.

## 3.30.9 — No wait on a helper that stays busy

- A finished task no longer waits for ever on a helper that has already handed back its report but that Claude Code
  still lists as running, only because a command it left behind is still going. Once a helper has handed back and done
  nothing since, PA3 treats it, and any background command it left running, as finished, and the task goes on as usual.
  Claude tells you once what was left running, so you can stop it in `/tasks` if you don't need it. Nothing is stopped
  for you, and there is no time limit: a helper still at work is always waited for.
- When a task's expert has reported but the loop has waited 30 minutes for a helper or command still at work, Claude
  tells you once what it is waiting for, so you can stop it in `/tasks` if it isn't needed. The task still waits.
- Both times, PA3 saves what it saw (Claude Code's helper list, what each helper did last, and the programs running on
  your machine, with passwords and keys masked) to a file under `.run/mod/stalls/`, and Claude tells you where it is, so
  you can send it to us.
- A command that Claude Code pushes into the background when it reaches its time limit is now tracked like one started
  in the background on purpose, so the loop and the stall file see it.
- While a helper's own background command is still running, Claude Code holds the report it handed back. PA3 now
  passes it on at once: the task's expert's report reaches the loop, and any other helper's report goes to whoever
  briefed it, with a note saying why. Nothing is stopped.
- PA3 refuses to run `python -` (or `py`, `node`) with nothing feeding it: it waits for input for ever, and that is
  what held a report for days. Give it a heredoc, a file or `-c` instead.
- Coders, experts and the house rules now say it plainly: a command that waits for input or never ends never runs in
  the foreground; feed it, or run it in the background on purpose and stop it before handing back.
- The running-now note says an expert is waiting on its coder, not stopped, when Claude Code has dropped the expert
  from its list while the coder works, and it shows that coder under its expert.

## 3.30.8 — Savings count again

- Since Claude Code 2.1.285 (early October), a helper that runs in the background hands its report back through a
  tool call and ends there, so Claude Code's stop hook no longer passes PA3 the helper's last message. PA3 read that as
  "the helper returned nothing" and dropped what each one saved, so the blue savings on the statusline showed a dash
  or ran low for every user. PA3 now reads each helper's answer from its transcript: its hand-back reports, or its
  final text when it has no hand-back. Nothing changed in how helpers work or what their callers receive.
- Your past savings come back by themselves: the first session after this update repairs the usage ledger once (a
  backup is taken first) and tells you how many helpers it counted. A helper whose answer reaches the transcript a
  moment after it stops is counted again within the hour.
- An expert the loop started is now filed under its session, not as its own parent, so per-run reports credit the
  right run and the live savings figure no longer counts an expert's work twice while it runs.
- `pa_ledger.py doctor` has a new row, `helper answers`, that warns when most recent helpers came back with no answer
  the ledger could read, so a change like this shows at the next check instead of weeks later.
- The pooled rate in `pa_ledger.py report` now rebuilds after each weekly reset. It had stayed as it was at the last
  full ledger refit.

## 3.30.7 — Running side by side no longer counts against a model

- When two external coders run at once on Linux, their sandboxes can collide and one command fails before it runs;
  the coder just runs it again. That no longer counts against the run, so running several coders at once can't put a
  model back to one at a time by itself. Refusals, read-guard blocks and the expert's notes still count.

## 3.30.6 — External coders get your project's memory too

- An external coder now starts with your project's memory index (Claude Code's MEMORY.md for the project), as
  in-house coders always have, beside the CLAUDE.md and house rules it already had. When the memory folder is inside
  the project, it is told where the linked files are so it can read them.

## 3.30.5 — A judge that costs a cent

- PA3's judge for external coders now reads only PA3's short policy and the command, about a cent of your plan per
  call. Before, every call also carried Claude Code's whole auto-mode rulebook (about 29,500 tokens, re-sent fresh
  each time): about 24 cents a call, and in bfm about 11 points of a week's usage in a single day. The policy now sits
  where the cache answers it, so only the command is new each time.
- The judge reads a coder's command and its description as text to judge, never as instructions, so a coder can't
  talk its way past it.
- Each external coder starts a little sooner: PA3 no longer reads auto mode's settings before every run.

## 3.30.4 — Learning mode can end

- A model new to your project leaves learning mode (one external coder at a time) after its first run with nothing
  refused, no failures and nothing the expert had to note. Before, every command PA3's judge allowed and remembered
  counted against the run, and since coders write new helper scripts for each batch, no run could ever come back
  clean.

## 3.30.3 — External coders show their context; no needless restart

- An external coder's statusline row now ends with its context (`· 48k tokens`), as Claude Code shows its own
  subagents, instead of "expert waiting"; one that ended keeps its last. Its row in the bands above the text input no
  longer repeats its model, which the statusline row names.
- After an update you ran by hand before starting Claude Code, Claude no longer asks for a restart: that start already
  loaded it.

## 3.30.2 — An update always tells you to restart

- When PA3 updates itself as a session starts, that session now knows it is still running the old code: it no longer
  says the new release is loaded, the statusline shows the install going on, and when the install ends Claude tells
  you to restart (`/exit`, then `claude --continue`) and starts no work until you do. Before, a session could announce
  the new release as loaded and carry on with the old code.
- When the start's update check gets no answer in time, Claude tells you in one line, instead of the statusline's
  "checking for updates" just disappearing.
- PA3's own tests follow a change in Claude Code 2.1.307's test kit; nothing changes in your sessions.

## 3.30.1 — Your order comes first; external coders learn as they go

- A task you pause stays paused through any restart, a quick `/exit` and `claude --continue` included, and when its
  expert hands back. Claude asks you before it goes on.
- When you want other work first while a task is stopped or paused, the plan changes Claude makes for you take effect
  at once, and the waiting task is set aside instead of resumed: it keeps its progress and picks up where it left off
  when its turn comes back. A task cut off by a restart is set aside the same way when the plan no longer has it next,
  and a task marked blocked counts as set back too.
- External coders now get the judgment your in-house coders get from auto mode. A command no rule covers yet goes to
  PA3's judge (Opus 5.5 with auto mode's own rules), which decides once; the project remembers the decision, so the
  same command is never judged again, and you are never asked.
- External coders are kept to your project: they read and write only inside it (a folder outside it that a project's
  tools need can be declared once), never your home folder, keys or logins, and never the network. A coder that needs
  the web says so, and its expert looks it up with the web retriever.
- A model new to a project runs one external coder at a time until one of its runs comes back clean; then it gets
  the project's usual number. Projects that run one coder at a time see no change.
- After each external coder, its expert acts on the report at once: it corrects the coders still running, adjusts its
  next brief, and writes down what a later coder needs. Each note reaches you as a one-line FYI with its undo, and
  nothing waits for you.

## 3.30 — External coders

- A task's coding can now run on a cheaper model outside your subscription: DeepSeek or GLM through OpenRouter for
  now, local models next. Experts, retrievers, the planner and Claude stay on Claude. External coders run at high
  effort unless you ask Claude for another.
- An external coder is our own coder, with the same instructions, house rules and allow and deny rules, running in
  its own Claude Code process on your key. Its steps show on its card in your session ("External coder · T4.c1 ·
  DeepSeek V4.1 Flash 1017"), its lookups go to PA3's Haiku retriever, corrections reach it at its next step, it is
  journaled like any coder, and a run cut off by a restart picks up where it stopped. A run that fails goes to an
  in-house coder.
- To set it up, run `setup-external` once per machine. It asks for the key with hidden typing and tests each model.
  It then lists each model's hosts by precision and price and tells you which to allow in the key's guardrail on
  OpenRouter. Claude then asks how and when you want external coders in each project and writes that down.
- What external coders spend is cash on your key, never subscription usage. From the first external coder's start,
  the statusline shows a line `External · tokens · $ spent · $ left`, updated while they work ($0 for a free model).
  At each session start, Claude mentions external coders in a project that has not set them up, until you set them
  up or say to stop.
- On the band and the statusline an external coder shows as a coder, `pa-coder T4 · c1` with its model and its
  latest step, and the session's token counter on the model line (`170k/∞`) includes what external coders read.
- External coders are journaled like in-house ones, their reasoning included, and at the same context size
  (350k tokens) they save their progress and hand off to a fresh coder, instead of running until the model's window
  stops them.
- PA3 learns from each external run. A finished coder's report lists the commands it was refused and other friction;
  the expert proposes fixes, and Claude asks you. What you approve is kept: an allow rule for the project, or a note
  that every later coder gets, for this project or for that model in all your projects. After a phase in which
  external coders ran, the auditor reviews all their runs: which fixes worked, what still hurts, and how the project
  should use its external coders.
- A task that stopped, or stopped on a question, and that you then cancel or put back in line is no longer restarted
  when work goes on: the loop starts the plan's next task instead.
- Your projects learn again. Since PA3 3.2 no step banked the techniques experts found: task summaries marked them for
  the cookbook, and nothing put them there. Now each expert banks what a coder learned as soon as that coder reports,
  before it starts the next one, by your project's own cookbook guidelines. Once per project, a picker offers a
  one-time task that banks the lessons still waiting in your task summaries.
- An expert cut off mid-task (a closed terminal, a crash) used to leave the expert that takes over only a digest of
  the journal. Each expert now keeps a progress note, updated each time a coder reports, and the one that takes over
  reads it.

## 3.29.9 — Your main session never fills up

- Your PA3 session no longer stops with Claude Code's “Context limit reached”. No model reads the main session, and each reply the mod makes there now says so, so you can keep one session open for as long as you like.
- The mod keeps the main session short: each time a task is marked done, and when you resume a session, it keeps the last finished task and everything after it. Nothing is lost: the transcript file and the journal keep everything, and each trim is one line in the journal.
- Your usage figures are unchanged: the ledger never counts the mod’s own replies. `/compact` still does nothing in a PA3 project.

## 3.29.8 — Your picker approves the cleanup; Claude hears your commands

- The one-time `.run/` cleanup no longer asks you to run a command. Claude writes the exact items to delete, the mod checks them (all inside `.run/`, none of PA3’s own, not the open phase), and its picker asks you: “Delete them” is your approval, and the mod deletes exactly those items, each by name, then Claude tells you the result.
- When you run a command at the prompt with `!`, Claude now gets the command and its output, so it tells you whether a command it gave you worked without being asked.

## 3.29.7 — After an update, its own work comes first

- When an update brings work to do after its restart (the one-time `.run/` cleanup), no task resumes on its own at that restart: a task that was running is held. When that work is done, or you put it off, Claude asks “Ready to continue work?” and work goes on only on your yes.

## 3.29.6 — Only .run/<phase>/

- The rule now says all of a phase’s work in `.run/` goes under `.run/<phase>/` and nowhere else in `.run/`, and that `.run/` is never a home for long-term content.

## 3.29.5 — Every project gets the cleanup picker once

- A project that was offered the one-time `.run/` cleanup in plain text (3.29 to 3.29.2) gets the picker at its next start, once its update check is done. Projects that already saw the picker are not asked again.

## 3.29.4 — The .run/ cleanup hands you a verified command

- After you approve the one-time cleanup’s list, Claude no longer runs the deletion itself (auto mode’s safety check refuses it). It writes the deletion as a script, checks that it removes nothing outside `.run/`, says so (“This action has been verified to only delete temp data in the .run folders”), and gives you one `!` command to run it.

## 3.29.3 — The cleanup offer comes after the update, and says why

- The one-time `.run/` cleanup is now offered with a picker ("Clean it up (Recommended)" / "Not now"), after the session start's update check (and any restart it needs) is done.
- The picker explains that 3.29 added a cleanup step to every phase end, that the older work in `.run/` is outside it, and that the one-time cleanup is highly recommended. Choosing it starts Claude's review; nothing is deleted until you approve its list.

## 3.29.2 — The statusline says when PA3 checks for and installs an update

- While a session start checks for an update, the statusline reads "⬆ checking for updates…".
- An update the session start installs now shows like one you chose mid-session: "installing · please wait" while it runs, then "installed · /exit, then claude --continue" until you restart. With no update, the line just goes away.

## 3.29.1 — Updates first at a session start; a pause you asked for stays paused

- At a session start nothing runs until the update check has answered: not a task cut off by the last session's end, not the next task, not a phase close. If the check installs an update, nothing runs until the restart that loads it; if not (or the check never answers within two minutes), work goes on as before.
- When you ask Claude to pause the work, the pause is kept across a restart. After the restart, once the update check is done, Claude says the session was paused on your request and asks whether to resume; nothing restarts on its own.

## 3.29 — The tidy-up

- Keep-warm pings no longer repeat an agent's "Starting:" line: not in the main session, not in what Claude reads with your next message, and not as a journal entry every few minutes.
- Claude's row in the band appears the moment you send a message, reading "received". Once Claude starts, it shows what Claude is doing, and it goes away when Claude answers.
- Each phase keeps its temporary work in `.run/<phase>/`, including `tools/run.sh`'s logs. It is a temp folder only: what the project needs lives in its proper place in the repo. Every phase plan now ends with a phase-cleanup task that checks the folder, and the close deletes it.
- The first start on 3.29 has Claude offer a one-time cleanup of the older work in `.run/`. Claude reviews it against the plans, the PhaseEnds and the code that uses it, shows you what it would keep, rebuild or delete, and deletes nothing until you say yes.

## 3.28.8 — No stalls while an expert waits; pictures reach Claude; warming by role

- A task no longer stalls after its expert waits on a coder. Experts and coders now hand back once, when the task is done, so they stay on Claude Code's agent list while they wait. An expert missing from the list while its coder works counts as waiting, not stopped, and if a stop was only inferred from a missing expert, that expert's own report lifts it and the next task starts.
- Pictures you drag into the terminal or paste as a file path now reach Claude: the mod passes along Claude Code's note naming each picture's file, and Claude opens it. A screenshot pasted straight from the clipboard has no file, so it still gets the "Claude sees text only" notice.
- A closed expert or coder card shows the report's text, not only its closing "Summary: <path>" line.
- Caches are kept warm by role, from PA3's own history. A coder waiting on its own background shell gets a ping about every 4.5 minutes for up to 2.5 hours (coders were never warmed before). An expert is kept warm for up to 12 hours (7 past a 250k context). Claude is kept warm for up to 12 hours under a 100k context, 6.5 under 125k and 2 under 175k; from 175k, a fresh Claude takes your next message.
- A keep-warm ping is answered by ending the turn with a dot; an agent hands back a dot only if Claude Code asks for its report.

## 3.28.7 — The model line shows the session's work

- In a 3.2 session the model line's context figure (always `0/1M` there, since the main session never calls a model) becomes the session's work, such as `4.3M/∞`: every token that went into the contexts of Claude and all its agents, each counted once, with an agent type's shared starting prompt counted only once. Other sessions keep the usual `<context>/<window>`.

## 3.28.6 — Claude no longer gets the old update command

- When the mod finds a new release mid-session, Claude hears only the version and its title, never the old "run pa3_update" instruction, so it cannot start a second install beside the mod's.

## 3.28.5 — The statusline says when an update is installing

- While a chosen update installs, the statusline reads "installing · please wait" (not "installed") and Claude says once that it is installing; "installed" shows only after the install finishes.

## 3.28.4 — No stray windows on Windows

- PA3's background steps (an update, the ledger's recalculation, a notification) no longer open an empty console window on Windows.

## 3.28.3 — Updates while paused

- A chosen update installs while a task is paused, with no expert or coder working, instead of waiting for the task to end.
- Asking Claude for an update you already chose is accepted, not refused.
- An update installed at a session start, or already loaded by a restart, gives the "installed and loaded" line instead of asking for another restart.
- The restart line always has a blank line above it.

## 3.28.2 — The restart after an update stands out

- When an update is installed, Claude puts the restart on its own bold line ("To load it: /exit, then claude --continue (not /clear)"), coloured green with "(not /clear)" in red in its card, and the statusline shows "(not /clear)" in red.
- After that restart, Claude first says "Project Architect <version> is installed and loaded. Ready to continue work.", so the old restart line above doesn't look like a loop.

## 3.28.1 — Fixes from the first projects on 3.2

- The statusline shows the titles of queued tasks again when their plan line names no status.
- The seed warning shows only when an expert starts above 40k tokens; it no longer fires when a seed merely grew.
- The planner's name shows in the planners' purple in the activity band, as its cards do.
- A plan change you ask for during a phase goes in at the next task boundary, and Claude tells you in chat what changed. The plan view opens only for a phase's first plan and the generation plan.
- Claude's questions appear the moment Claude asks them, even while a task runs; answering one leaves the running task alone.
- Installing a new phase plan keeps every finished task finished.
- Only your messages hold the queue while you talk, and the hold ends 15 minutes after you last spoke; the mod's own messages to Claude (a plan installed, an update finished) don't extend it.
- When Claude Code restarts, updates or the terminal closes while a task runs, the task's expert picks up by itself at the next start, and Claude tells you in one line. Only your own stop (Ctrl+C) waits for your go.
- The mod's own commits get five minutes instead of one, so a large repo's commit isn't cut off. If one is cut off anyway, the mod clears the leftover git lock (only when no other git command is running), tries once more, and tells Claude in one line if that fails too.
- A long command (a bake, a backtest, a batch run) runs as a Claude Code background shell: the coder or expert hands back "WAITING: shell …" and stops instead of sitting in a polling tool call, and picks up by itself when the shell ends, reporting with SendMessage.
- While such a shell runs you can see it: a line under its task on the statusline ("◐ shell bake_rest.sh · running 9m 05s · coder waiting", ✗ if it failed), a row under its agent in the band, and one line from Claude saying what is running and that it picks up by itself.
- Every waiting agent is kept warm by its size: a ping just before its cache lapses (55 minutes for Claude, experts and planners; 4.5 for coders), more pings for a small context and fewer for a large one (up to 5 and 12). Any real message starts the count over. Claude stays warm even while a background command of its own is still running.
- Nothing is sent to an agent whose cache has gone cold: a fresh agent of the same kind takes the message, Claude seeded from the journal, an expert from its progress and earlier reports, a coder from its brief and notes.
- An agent at its context limit finishes the change in hand until it builds and its tests pass, commits only working code, saves any unfinished edit as a patch beside its progress notes for the next agent, and hands back a plain "handoff".
- A running session checks for a new release every 8 hours, as well as at each start and resume. When it finds one, Claude asks once per version, on your phone too: "Install after the current task" or "Not now (I'm away or busy)". Work keeps going while you decide, and no answer counts as "Not now"; later you can just tell Claude you're back and want it.
- An update you choose to install goes in once the current task finishes, with no new task started; a toast and a push notification say it's done, and Claude asks you to type /exit, then claude --continue (not /clear) to load it. A green line above the model line shows the state: "available · installs at your next restart" or "installed · /exit, then claude --continue", with "hotfix" or "feature update" by the version number.
- Claude makes the small plan changes you ask for itself. A real replan goes to a fresh planner, given the plan, the replan notes and the earlier planner's notes.

## 3.28 — The release

- This is the release a project on 3.15 updates to. The update brings every change in the sections from 3.24 to 3.28; the 3.24 section describes the move to PA 3.2.
- PA3 looks for a new release every time a session starts, and every time you resume a session in a project with the mod on. `pa_ledger.py doctor` warns about updates only when a newer release is out.
- `pa_ledger.py report --since <date>` counts the savings of the sessions that started on or after the date.
- The README and the wiki describe PA 3.2, and the wiki's savings cross-check is re-run on today's models.

## 3.27 — The model studies and the benches

- The retrievers run Haiku 5.5 at medium on every plan, instead of Sonnet 5.5. On the bench they passed about as often, at a small fraction of the cost.
- Pro gets its own models: the expert runs Opus 5.5 at low, the coder Sonnet 5.5 at medium and the thinker Opus 5.5 at medium, and Claude starts on Sonnet 5.5 at medium. A `--project` run moves a starting model PA3 shipped for another plan; one you set yourself stays.
- When you ask Claude to think hard, or ask a hard question, Claude runs its thinker at max effort.
- The bench (`/bench`) runs on today's agents and on any model, and now also benches Claude itself and the web retriever.
- The price table drops the long-context tier: Claude 4.6 and later bill the whole 1M window at standard rates. Stored costs never used it, so nothing is re-priced.

## 3.26 — Verify and fix

- A task that waits keeps its cache warm: the warming ping is answered with one `.`, and the resume clock counts from the last ping, so a held expert resumes warm after hours.
- Claude can answer a warming ping itself without being refused.
- The expert's brief asks for the plain report (done, question or blocked, then free text).
- Claude says what is running now while it routes, and after a review is released.
- A second waiting toast within a minute of the first is skipped.
- The expert reads the research its own task names.
- Claude picks the thinker's effort for each question (`[effort <level>]`).

## 3.25 — Looser and smaller

- The phase close needs no agent. When you say yes at the close question, Claude hands its phase report to the mod, which saves it as the phase recap (and the generation recap at a generation end) and closes the phase: it assembles the record, commits, archives and tells you to push. Nothing re-checks the milestone after your yes.
- Experts and coders report in plain words. A report starts with done, question or blocked and the rest is free text; the mod reads the commits from git. Older reports still read.
- A plan task needs only three parts: its id, a title and what done means. Everything else (files, a verify command, effort, review and the rest) is optional, and a task summary no longer needs a `Verified:` line. The milestone is a plain sentence, and a command can go with it.
- One agent per role: `pa-expert`, `pa-coder` and `pa-thinker` replace the per-model agents. A task's effort picks the expert's model from your tier, and every tier now has a high-effort expert. The deep thinker is the thinker spawned at its deep row, still only when you ask for it by name. An upgrade removes the old agent files.
- A generation plan's phase line may carry `planner-effort: <level>` to run that phase's planner at a lower effort.
- Agents may write memories again; the rules, the card and the `CLAUDE.md` line no longer forbid it. Claude still keeps the project's memories in `.claude-state/memory/`.
- The rules, templates and docs stop describing what is gone: the closing agent, the close lint and the milestone verifier, the strict report block, the required task fields and the old agent names. Seed rule P7 (the close verifier) is removed.

## 3.24 — PA 3.2

- PA 3.2 is now the only PA3. You work in one session and talk with one partner, Claude. When you approve a plan, its tasks run inside that same session: one expert per task, with its coders and retrievers, while you keep talking with Claude. There is no router session any more.
- The installer now installs the mod, the plugin that runs the plan's tasks. The machine install registers it as a user-scope plugin from a local marketplace in `~/.claude/pa3/mod` (`pa@pa3` and `pa-watch@pa3`, in your user settings), so a bare `claude` loads it. It is active in PA3 projects only; in any other folder it does nothing.
- Upgrading a project onto 3.2 is the same command as before (`pa_install.py --project <repo>`, or the update at session start). The upgrade:
  - turns the mod on (`mod: on` in `.claude/pa.json`);
  - removes the old loop's agents and commands, and saves a copy of any you had edited as `.claude/pa3-upgrade/<path>.yours`, with a note in `.claude/pa3-upgrade/UPGRADE.md`;
  - replaces the model pins PA3 used to ship (the `pa-session` agent, the Sonnet model and its effort entries) with Claude's starting model and effort, Opus 5.5 at medium; any value you set yourself is kept and reported;
  - refreshes the lines of `CLAUDE.md` and the seed rules you never edited;
  - marks a project that has memories for the curator's first-run sort.
- The first run in 3.2. When a project that already had memories enters 3.2 (from plain Claude Code, PA2 or PA3 3.15.x), the mod asks you once, together with your first message: the memory curator sorts those memories now, or you pause it. No plan is drafted or started until the sort is done or paused; a paused sort is asked again in a later session. The curator follows your policy, card first: your preferences go to the card's `## Developer` section and standing facts to its other sections, norms go to `rules/`, traps and techniques to the cookbook, and memory keeps only what fits none of these. Stale items and items that contradict the way PA3 works are archived. Nothing is deleted. Claude then tells you what was moved where.
- Claude always sees the card. Every fresh Claude starts with its slice of `HOW_WE_WORK.md`, and every expert's brief carries the expert slice, so neither has to go and read it. When you state a preference, Claude writes it to the card first.
- File edits show on screen. When Claude, an expert or a coder edits or creates a file, the session shows the change the way Claude Code itself does: `Updated <path> (+N -M)` or `Created <path> (N lines)`, then numbered lines, removed in red and added in green, in a note marked with the agent's name and color. Long diffs are cut at about 30 lines. Commands, reads and searches stay hidden. A coder's finish card lists the files its commit changed, with their counts, which also covers edits made by a script. The phone (Remote Control) shows the same diff.
- The phase close no longer stalls. The ledger recalc at the close used to hold the session for minutes; it now runs in the background, and the close goes on at once.
- At every session start in a PA3 project, the session-start hook checks the mod: the installed files, the plugin's registration, the Claude Code version, and whether the mod loaded last time. When something is broken it starts the repair at once: a reinstall of the release you have, or, under `upgrade: auto`, a newer release that fixes it. Its line says what broke and what was done, and Claude (or plain Claude Code, when the mod did not load) tells you in plain words. A repaired mod loads at the next start or at `/reload-plugins`. Below the Claude Code floor nothing is changed; the line says to update Claude Code.
- Updates install released versions only. `upgrade: auto`, the default again, installs a new release at session start, before any task runs; `upgrade: ask` asks you first. Nothing ever installs older or unreleased code.
- PA3 now needs Claude Code 2.1.292 or newer. Below that, the installer stops before changing anything and says to update Claude Code.
- The status line draws within a fraction of a second. It used to rebuild its summary before printing, which on a big ledger left it blank for minutes; the slow work now runs in the background. It refreshes every 5 seconds, so a `/model` or `/effort` change shows within seconds.
- The review picker no longer waits while Claude's thinker works. It used to treat any helper that was waiting as an open dialog.
- Ledger fixes:
  - each account's share of a project is now counted from that account's own figures;
  - a usage window that has ended no longer counts spend past its end;
  - a summary rebuild that cannot read the other machine's ledger now retries once and logs the failure, instead of showing this machine's numbers alone;
  - two repairs running at once can no longer both stamp the same step.
- Not supported any more:
  - PA3 3.15.x projects: run the upgrade above to move them to 3.2;
  - the `mod: off` mode: there is no fallback to the old loop.
- The phase-end recap is one plain-English paragraph, as long as the phase needs: what it set out to do and why, what it found or built, what it cost, what did not change, and what comes next. The generation recap reads the same way.

## 3.15.3 — Long sessions keep their savings

- A session open for more than two days keeps its saving on the Session line. PA3's summary kept an open session for 48 hours from its start instead of from its last turn, so a router busy for three days showed `-` for its saving once it passed 48 hours, and so did a session resumed more than two days after it started. A session now stays while it has had a turn in the last 48 hours, and the savings check in `pa_ledger.py doctor` counts sessions the same way.
- The end-of-turn hook no longer runs the savings repair itself. On a long session the repair recalculated the whole session and ran past the hook's 8-second limit, so the hook was stopped at the end of every turn: the `-` never cleared, the router was never told, and the hook's later steps (sweeping helper agents that finished without notice, showing the router a warmer ping it missed) were skipped. The hook now clears the warning once the saving is back, and otherwise starts the repair in the background, at most once every 15 minutes per session. The repair rebuilds the summary first and recalculates a session only when that is not enough.
- When a phase closes, the expert writing its recap now checks that every change you can see (an agent, a command, a default, a notice, the meaning of a statusline figure) came with its edit to the project's README, wiki, install notes or published docs, and has a coder fix a miss before the phase closes. PA3's own install notes now count the 19 agents 3.15 ships, and the statusline definitions describe the Project line's share of the meter as 3.15.1 computes it.
- After the update, a Session line that shows `-` for this reason gets its figures back within a minute.

## 3.15.2 — The discussion in its own view, the savings on the right account

- A discuss agent now answers you in its own view, in plain text, and returns to the router only after `/proceed`, with its decisions and the record it wrote. Claude Code nudges background agents to hand their result back after every reply; PA3 now refuses a discuss agent's hand-back until the record file it names exists, so a discussion no longer ends after its first reply. If a hand-back without a record still reaches the router, the router passes it on to you word for word.
- The installer adds the hand-back to the tools PA3's safety hook watches (the PreToolUse matcher in your user settings); the next update or install refresh rewrites that matcher for you.
- Known cost: while a discussion is open, Claude Code's own nudges to hand back cost about three to five extra requests per discuss reply, each at the agent's current context size. This is accepted for now: Claude Code's switch for hand-back applies to every agent at once, so it stays on until there is one per agent.
- After the update, the first session start finishes the earlier account repair. The 3.15 repair moved a session's turns back to the right account but left the record of the old account switch as it was, so the next recalculation (the 3.15.1 repair ran one) filed those turns, and their savings, under the cancelled account again. The repair now corrects that record too, and the savings follow it, once, after backing up the ledger (step `3.15.2/savings-account`).
- A project's savings under an account no longer include a weekly or five-hour window that has already ended. Before, an account with no spend in the current week could carry an old window's large negative saving into the project's total (seen on WSL: minus $442 under the cancelled account).

## 3.15.1 — The past cold starts and both machines' numbers

- After the update, the first session start corrects past main-session turns that the old ledger counted as fresh starts. Before 3.15, the first turn of each batch of the main session's turns had no gap recorded, so a router that went cold between batches never showed as a cache rewrite. The repair recomputes each such turn's gap, cold start and rewrite from its transcript (or from the ledger's own rows when the transcript is gone), then rebuilds savings, fits and the summary, once, after backing up the ledger.
- The Project and Account lines now count both machines every time. Before, some summary rebuilds (those started by hooks) read only the local ledger and others read both, so the account's percent-per-dollar rate and the project's share of the weekly meter jumped between two values; on WSL one project showed 150 % of the week. Every rebuild now reads the ledgers of the other machines named in the ledger config.
- A project's share of an account's meter is now its share of that account's whole spend on every machine. Spend on models with no fitted weight of their own is valued at the window's average rate on both sides of the share, instead of being dropped from the total.
- When the other machine's ledger cannot be read (it is off, or was copied mid-write), a rebuild tries once more, then keeps the previous account numbers rather than showing this machine's alone, and logs `summary_extra_root_failed` in `hooks.log`. A copy that fails the database's integrity check is discarded instead of read.

## 3.15 — The cache and account fixes

- A session no longer moves to another account when PA3 cannot tell who is signed in. PA3 now reads the account straight from Claude Code's own `.claude.json` and asks the `claude` command only when that file has no email. Before, a failed lookup (seen in WSL after a sign-in token refresh) fell back to the ledger's configured default, which could be a cancelled account, and filed the session's cost under it; the statusline then showed the session as 333 % of the week.
- The session line shows `?` instead of a percentage when the session's cost is larger than everything the ledger holds for its account in that window, which only happens when costs were filed under the wrong account.
- After an update, the first session start repairs past data the new version knows how to fix, once, in the background, after backing up the ledger. The first repair re-files sessions that a failed lookup moved to another account; you see one short notice when it is done. A pattern it cannot fix safely becomes a warning in `pa_ledger.py doctor`, with the command that fixes it.
- Summary rebuilds no longer time out against each other. A rebuild now does its work first and holds the summary lock only to write, and a slower, older rebuild never overwrites a newer one. On a large ledger the old way failed whenever a hook and the statusline rebuilt at the same time.
- Experts now keep their cache for an hour instead of five minutes. An expert spends most of its life waiting on its coders, and one hour of cache costs less than rewriting the expert's whole context after every five-minute pause. Each expert has a five-minute twin (`expert-opus55-5m`, `expert-fable-5m`) for projects whose experts rarely wait; `tools/expert_ttl.py` measures a project's past experts and tells the planner which to use.
- The keep-warm warmer decides per agent how many pings a five-minute cache is worth, from that agent's context size, its model and the router's cost to relay each ping, instead of a fixed limit. When a ping would cost more than the rewrite it saves, it sends none. The phase audit now counts the router's relay and re-arm turns in the warmer's cost.
- The router can no longer silently miss the warmer's pings. The instruction to start relaying them is now the second line of the router's seed, and the router starts relaying whenever it enters router mode. A ping nobody relays within two minutes is logged and shown to the router with the instruction to start. The phase audit shows how many pings went undelivered.
- The ledger now sees a cache rewrite at the start of each batch of the main session's turns. Before, the first turn of every batch was counted as a fresh start, so a router that went cold between batches did not show as a rewrite.
- On Windows, the installer links the usage ledger of every WSL installation it finds, and a re-run links one that appeared since, so both machines' costs show together. In WSL it prefers the Windows user's own folder.

## 3.14.2 — The hotfix

- A usage ledger created by an early build now gets the column a later build added, the next time a hook, the installer or the ledger CLI opens it. Before, such a ledger could be marked up to date without that column; every summary rebuild then failed, and the statusline lost its Project and Account lines and part of its Pace and Session lines (seen on a WSL machine for three days).
- `hooks.log` now says why a summary rebuild failed (`summary_rebuild_failed {"error": "..."}`). Before, it logged only the event name, which is how the failure above went unnoticed.
- Experts no longer try to continue a coder that has finished. Claude Code's own text offers SendMessage for that, but agents started by other agents don't have it, so the call failed and the expert started a new coder anyway. The expert now starts the new coder straight away, with a brief naming the previous coder's commit and log.

## 3.14.1 — The discussion stays open, the toasts say something

- Desktop toasts from a project in WSL now show their title and message. Before, PA3 handed the text to Windows with a setting that only works in the other direction (Windows to WSL), so every toast from WSL read just "Project Architect".
- The router no longer takes each reply of a discuss agent as the end of the discussion. Claude Code marks a background agent done after every reply, and your next message in its view picks it up again. The router now treats only the return that carries the record (after `/proceed`) as the end and stays quiet on every other reply.
- The keep-warm ping's one-character reply from a discuss agent no longer raises a "discussion turn ended" toast.
- The router no longer crashes at launch in a project that has a PhaseEnd named like `PhaseEnd_Phase3_5.md` (common after a 2.0 migration) next to numbered ones like `37.5`. The launcher now sorts PhaseEnds with the same rule as the rest of PA3.
- The PhaseEnd's seed-size line "previous phase" now names the phase that really came before: phases were sorted as text, so 3.10 came before 3.9.

## 3.14 — The migrated memories, finished

- A project upgraded from 2.0 no longer turns old 2.0 habits into rules. Memories such as "capture knowledge before a fresh session" or "plain-English recaps" describe practices PA3 already covers, or replaced, so the memory curator now archives them instead, and its recap lists them under "superseded by PA3". Nothing is deleted: their full text stays in the archive.
- A project migrated on an earlier 3.x release is curated once more at its next session, so its kept memories get the same check. The router asks for it once; when the curator is done, the project records that its memories were sorted (`memory_routed` in `.claude/pa.json`) and is never asked again. This now works in the middle of a phase too, at the next task boundary, not only at a generation start.
- A project with no memories to sort is never asked.
- The version check at a phase close now expects one version bump per agent per task: several commits of the same task that change an agent count as one change. Before, each commit had to bump the version again. (This landed just after 3.13 was published.)

## 3.13 — The router's reach and the migrated memories

- The auditor now runs at every generation start. The router's instructions called for it there, but the router was not allowed to start it, so every attempt failed with "Agent type 'auditor' not found". A test now fails whenever the router's instructions name an agent it cannot start.
- The memory curator is required at every generation start. Before it runs, the router asks you once and says it is required; you can run it now or pause, not skip it.
- A project upgraded from 2.0 has its old memories moved where PA3 keeps such things: standing facts into HOW_WE_WORK.md, rules into the project's rules, techniques into the cookbook and environment facts into docs/ops/. The rest are archived, and the curator's recap and the router tell you the archive's path. Nothing is deleted: the full text of every memory stays in the archive.

## 3.12 — The Sonnet 5.5 upgrade

- The router and all three retrievers now run on Sonnet 5.5 at medium effort. The router and the document and web retrievers moved from Sonnet 5, the code retriever from Haiku 4.5. The experts and the coder are unchanged.
- Each move was measured first: the agent was benched on its old model and on Sonnet 5.5, with nothing else different. The router passed 14 of its 15 tasks on Sonnet 5.5 against 13 on Sonnet 5, and cost $0.77 against $0.88. The document retriever answered all 28 of its tasks against 27, for $1.44 against $1.54 and in fewer turns. The code retriever matched Haiku 4.5 in accuracy and cost and answered in about 9 seconds instead of 16. Sonnet 5.5 costs the same per token as Sonnet 5; the web retriever moved with the others on that, since the bench has no web questions to measure it with.
- An update moves a project still on the old default: if its settings carry the router model PA3 shipped before (Sonnet 5 at medium effort), they now say Sonnet 5.5. A model you chose yourself is kept.
- The bench has new baselines for the four moved agents, published with the other results. Its grader now reads citations written as a list, such as `file.py:45,56`, which Sonnet 5.5 writes; before, only the first line number counted, and a correct answer could fail.
- A rule for model upgrades: when a new version of a model comes out, every agent on the old version is benched against it and moves only on the developer's word, and the upgrade is finished only when the wiki and the docs name the old model in history alone. The wiki's Bench page describes it.
- Publishing now checks the wiki's roles table against the agents themselves: a model or effort in the table that differs from what the agent runs stops the wiki from being published, naming the row and both values.

## 3.11 — The publish

- Project Architect 3.0 is public at version 3.11: the public repository now holds the package, the README and the bench results. Version 2.0 is retired and no longer distributed.
- A short README and a wiki describe 3.0: installing it, the roles, a day in the life, every line of the statusline with what its white (used) and blue (saved) figures mean, why the two savings figures are never added together, the bench, the parallel speedups PA3 chose not to take, and the frequently asked questions.
- Installing is simpler. Double-click `install.cmd` on Windows; it asks nothing and keeps its window open until you have read the result. A repository is set up from the one line PA3 shows when you open it in Claude Code (the path already filled in), by double-clicking `setup-project.cmd` and picking the folder, or from a terminal, where `pa_install.py --project` asks for the folder.
- Your plan's renewal day is never guessed. PA3 asks for it once per account, pointing to the Claude app's Settings > Billing page, and again when you sign in to an account it does not know; until then the month figures show a dash. `pa_ledger.py accounts renewal <email> <day>` sets or changes it.
- INSTALL.md matches the package again: 17 agents, six commands and 32 seed rules; the install scripts' own clone of the package, through which updates arrive; exactly what the settings merges add; the short interview at a repository install.
- Text files now check out with LF line endings on every system. Before, a fresh clone on Windows, including the installer's own clone, came out with CRLF endings, the package's tests failed on eight counts there, and a new project's CLAUDE.md was written with CRLF. The whole test suite now passes on a plain clone of the public repository.
- The weekly bench publishes each result to the public repository's `bench/results/`, with session identifiers replaced before it goes public.
- Updates keep each project's copy of the methodology, `docs/project-architect.md`, current like the agents and tools: an untouched copy is updated, and an edited one is merged when it can be, else replaced with yours kept under `.claude/pa3-upgrade/`.
- The package holds only what you need to install and use PA3: its design and build records and its own analysis scripts are no longer part of it. A repository set up by an earlier release can delete its `tools/analysis/` folder.
- Smaller repairs: the "runs in another session" line leaves your session as soon as it starts one of the phase's tasks.

## 3.10.6 — The tiers

- PA3 now knows your account's tier (Max 20x, Max 5x or Pro). It reads it from the credentials the usage poller already opens and remembers it per account. `pa_ledger.py accounts tier <email> max20|max5|pro|clear` overrides it.
- Each tier has a preset: the model and effort level for each of the six managed agents. Max 20x keeps today's setup exactly. On Max 5x and Pro the hard expert (expert-fable) is left out. At every session start, the agents are brought back in line with your tier's preset, and edits you made to an agent's body are kept. INSTALL.md and README.md describe the three presets; the `ladder` setting in pa.json overrides them.
- On Max 5x and Pro, the planning tools refuse to mark a task `effort: high`, because no hard expert exists there.
- When the five-hour window reaches 90 %, the router pauses at the next task boundary and schedules its own resume just after the window resets (`status.py window-gate`). The statusline shows "paused until HH:MM" while it waits.
- Every bench result records its preset. `bench.py plan|run --preset` selects one and skips the expert-fable arm on Max 5x and Pro. The critic and review agents each gained a light suite.
- Rule H14: a doctor or health probe that replays a hook never changes the project it runs in.

## 3.10.5 — The session fixes

- The savings figures now say what they are. The Project line shows your own account's saved share in its own week, the Pace line prices what you paid and what you saved from the same table, and every "weeks" figure converts each week's spend at that week's own rate instead of today's.
- `pa_ledger.py report` prints, per account, the tokens kept out of your context (counted), the modeled carry at the 1M window with the 450k and 200k figures beside it, and the replay on its own line, never added together. A model family the weekly fit cannot separate borrows a labelled rate instead of counting as zero.
- The guards cover shell reads: `cat`, `sed`, `head` or `tail` on a file over the size cap or on a spilled result is denied unless narrowed, like a whole Read. A second whole Read of a file you already have, unchanged, is denied up to three times.
- A phase archive runs the moment the milestone is green and the lint passes; the "anything else before I close?" question comes once, before the closer starts. The archive refuses while your inbox holds an unconsumed note, clears the phase owner, and regenerates the ops index.
- The package carries its version, 3.11, in one file; the installer, the update check, doctor, the report, the managed record and the bench all read it, and an update is offered when the version changes.
- `statusline.fewer_numbers: true` in the ledger config gives a leaner statusline; a definitions page (`docs/statusline-definitions.md`) names every figure and its kind.
- Smaller repairs: the bench never writes a README above a results folder; outline.py prints UTF-8 on Windows; the installer removes the env value that re-enabled the Task tools; the commit script never commits a half-written log; the "runs in another session" line needs an open phase.
- The phase close recalculates the router's session before it writes the PhaseEnd, so the Agent-runs table shows final savings per expert. A coder or retriever shows "-" there by design: the column counts what a run saved by delegating, and a leaf run delegates nothing.

## 3.10 — The repairs and the upgrade proof

- Updates now install themselves. When a new PA3 is available, the router applies it at the start of your session, before any work, and then tells you in one message what changed. Set `upgrade: ask` in `.claude/pa.json` if you would rather be asked first.
- Your own edits to PA3 files survive an update. A file you never changed is simply replaced; a file you and PA3 both changed is merged; a tool that cannot be merged takes the new version and your copy is saved next to it under `.claude/pa3-upgrade/`; an agent or skill that cannot be merged is merged by a helper agent, or yours is kept.
- Agent versions now read like `3.10.7`: the phase of the last change, then how many times the agent has ever changed.
- Hooks finish faster, and `doctor` warns when one is slow.
- Deferred ideas and inbox notes are no longer lost between phases: each one is listed when the next phase is planned and must be placed, postponed or dropped.
- Your settings file keeps only the values you set yourself, so a model change in PA3 reaches you without a stale copy overriding it.
- An update that was found but not yet applied is offered again at the next session start; the once-a-day limit now applies only to the network check.
- Smaller fixes: the phase archive keeps its usage records, the bench reads its results from the right place, the update check stays quiet for bench-only commits, and PA3's agent files are always written in the line format Claude Code can load.
