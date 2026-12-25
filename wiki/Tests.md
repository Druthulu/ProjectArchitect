# Tests

Project Architect is tested at two levels. Automated suites test the code on every release. The [bench](Bench)
tests the agents' behaviour every week, because a code test can't tell whether a prompt still gets a model to do the
right thing.

## On every release

Each signed release tag starts the
[tests workflow](https://github.com/Druthulu/ProjectArchitect/actions/workflows/tests.yml) on Linux, Windows and
macOS (it can also be started by hand). It runs two suites:

- **The Python suite:** about 2,470 tests over the package (Python 3.12, standard library only). They run as
  `unittest`; CI runs them under pytest for the reports.
- **The mod's tests:** 775 TypeScript tests over the Claude Code mod, run by `claude plugin test`. No login is needed.

Where to read the results:

- **In the run:** its summary page lists every test file with its counts, the mod's included, and every failing
  test.
- **[Allure report](https://druthulu.github.io/ProjectArchitect/):** every test by operating system, with its
  duration and its history across releases.
- **[Coverage report](https://druthulu.github.io/ProjectArchitect/coverage/):** line coverage from the Linux run.
  It is measured in the Python processes the tests start, too: hooks, tools and installers run as separate processes,
  the way Claude Code runs them.

## What the Python suite covers

| Area | Tests | Files |
|---|---:|---|
| Usage ledger, prices and savings | ~540 | cli, savings, savings_tally, savings_v4, ledger_cli, ledger_scoped, ledger_reconcile, export, db, fit, prices, usage_api, accounts, credit, tools_credit, transcript, replay |
| Installers, configuration and upgrades | ~500 | install_root, install_project, install_onex, install_upgrade, install_stock20, install_overlay, install_migrate, install_managed, managed, ladder, config |
| Hooks and read guards (every Claude Code event Project Architect handles) | ~340 | hooks, session_start, post_tool_use, permission_request, liveness, guard |
| Statusline and session display | ~310 | statusline, status, card, feed |
| Plans, records, journal and audits | ~270 | summary, phaseend_index, task_log, records, history, journal_rollup, indexes, discussion, curate, audit, genplan |
| Tools for agents (outline, split, the stall guard, launch) | ~190 | tools, outline, split, pa_guard, launch, seed_floor |
| The bench harness and its grading | ~105 | bench, bench_grade, bench_grade_text, bench_ledger |
| Releases and updates (signatures, the update check, repairs) | ~75 | release, pa3_update, health, repairs, run_cleanup |
| External coders | ~75 | pa_ext, ext_child |
| End to end | 41 | acceptance |
| Notifications and the rest | ~35 | notify, desktop_app, pa_bugreport, fsutil |

Counts are approximate; each release's report has the exact ones.

## What the mod's tests cover

The mod runs inside Claude Code: it starts and steers the agents, keeps the plan moving, and draws the band and the
task view. Its tests run every module against Claude Code's test kit: the autopilot loop (291 tests), the band and its
rows (168), the run loop (72), routing (36), the feed (29), the policy (27), the card (23), and the rest.

## How the tests are built

- **Nothing touches your setup.** Every install test runs in a throwaway home folder, and no test reads or writes the
  real `~/.claude`.
- **Releases are tested with a real signature.** A throwaway ed25519 key signs fixture tags, so the update path's
  signature check runs for real: good tags, unsigned tags, wrong keys, a missing VirusTotal line, a wrong VERSION.
- **Real transcripts, anonymized.** The ledger and transcript tests read recorded Claude Code sessions with every id
  replaced by a synthetic one.
- **Speed is tested too.** Hooks run on every tool call, so tests hold the busiest hooks to a time budget in
  milliseconds and their imports to a few standard modules.

## Run them yourself

```sh
cd project-architect-3.0
python -m unittest discover -s tests     # the Python suite (git and Python 3.12+ needed)
claude plugin test mod/pa                # the mod's tests
```

## Agent behaviour: the bench

Project Architect's agents are prompts, and a prompt can't be unit-tested. The [bench](Bench) is a blind benchmark
harness for them: it runs each agent on fixed tasks in scratch clones and grades the results without a model in the
loop. Hidden tests the agent never sees decide the coder tasks. A pinned coder carries out an expert's brief, so the
hidden tests judge the brief. Retrievers are graded on the facts they must cite. GitHub Actions runs the light suite
every Monday and the full suite every fourth week, and the results are published in
[`bench/results/`](https://github.com/Druthulu/ProjectArchitect/tree/main/bench/results). Its results guide which
model each agent runs on.
