"""pa.statusline: the four-line renderer and the live sampler (design A §D).

Every test runs against a temporary ``PA_LEDGER_DIR`` and a temporary project
directory; nothing touches the real ``~/.claude``.
"""

import json
import os
import shutil
import subprocess
import re
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from pa import config, paths, statusline  # noqa: E402

FIXTURE = os.path.join(ROOT, "tests", "fixtures", "statusline_live.json")
ESC = "\x1b["

PLAN = """# Phase 36 — levers-off        (implements GENERATION_PLAN.md phase 4.2)
Milestone: the levers are off — verified by: python -m unittest discover tests

## Tasks
- T1 | done    | expert-fable | coder: opus46 | effort: high | title: first lever | files: a.py
- T2 | done    | expert-fable | coder: none   | effort: high | title: second lever | files: b.py
- T3 | next    | expert-fable | coder: opus46 | effort: high | title: recipe rung | files: c.py
- T4 | queued  | expert-fable | coder: none   | effort: high | title: overnight bake | files: d.py

## Changes
- 2026-09-12 planner: plan approved
"""


def load_fixture():
    with open(FIXTURE, encoding="utf-8") as handle:
        return json.load(handle)


def plain_cfg():
    cfg = config.defaults()
    cfg["statusline"]["colors"] = False
    return cfg


def write_json(path, obj):
    directory = os.path.dirname(path)
    if directory and not os.path.isdir(directory):
        os.makedirs(directory)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(obj, handle)


class LedgerCase(unittest.TestCase):
    """Base: a private ledger dir, a private project dir, no cached reads."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pa3-sl-")
        self.ledger = os.path.join(self.tmp, "usage-ledger")
        self.project = os.path.join(self.tmp, "project")
        os.makedirs(self.ledger)
        os.makedirs(self.project)
        self._env = os.environ.get("PA_LEDGER_DIR")
        os.environ["PA_LEDGER_DIR"] = self.ledger
        statusline._JSON_CACHE.clear()
        self.payload = load_fixture()
        # the captured cwd is the PA repo, which became a PA3 project at M3: point the
        # payload at the empty temp project so lines 2 and 4 stay absent until make_project()
        self.payload["workspace"]["project_dir"] = self.project
        self.payload["cwd"] = self.project
        self.sid = self.payload["session_id"]
        self.cfg = plain_cfg()
        from pa import notify
        notify.set_spawner(self._spawn)
        self.addCleanup(notify.set_spawner, None)

    def _spawn(self, cmd, env):
        """The sampler's detached child runs in-process (3.24 T9): its effects show at once."""
        if "pa.statusline" in cmd:
            statusline.run_background()

    def tearDown(self):
        if self._env is None:
            os.environ.pop("PA_LEDGER_DIR", None)
        else:
            os.environ["PA_LEDGER_DIR"] = self._env
        statusline._JSON_CACHE.clear()
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- helpers ----------------------------------------------------------
    def make_project(self, plan=PLAN, status=None, pa_json=None):
        """A PA3 project: `.claude/pa.json`, a PHASE_PLAN and `.run/status.json`."""
        write_json(os.path.join(self.project, ".claude", "pa.json"),
                   pa_json if pa_json is not None else
                   {"pa_version": "3.0.0", "project": "demo", "phase_ends_dir": "phase-ends"})
        if plan is not None:
            current = os.path.join(self.project, "phase-ends", "current")
            os.makedirs(current, exist_ok=True)
            with open(os.path.join(current, "PHASE_PLAN.md"), "w",
                      encoding="utf-8", newline="\n") as handle:
                handle.write(plan)
        if status is not None:
            write_json(os.path.join(self.project, ".run", "status.json"), status)
        self.payload["workspace"]["project_dir"] = self.project
        self.payload["cwd"] = self.project
        return self.project

    def render(self, cfg=None):
        statusline._JSON_CACHE.clear()
        return statusline.render(self.payload, cfg or self.cfg)

    def lines(self, cfg=None):
        return self.render(cfg).split("\n")


# --------------------------------------------------------------------------- line 1

class RenderFixtureTest(LedgerCase):
    """The captured Claude Code 2.1.270 payload, rendered with no project."""

    def test_fixture_lines_and_fields(self):
        lines = self.lines()
        # No `.claude/pa.json` -> no task block, no project line -> model + Pace
        self.assertGreaterEqual(len(lines), 2, lines)
        model_line = lines[0]
        for token in ("Fable 5.1", "max", "472k/1M", "5h 19%", "7d 1%"):
            self.assertIn(token, model_line, model_line)
        # no summary -> no Session line (dollars off, no windowed data)
        joined = "\n".join(lines)
        self.assertNotIn("$11.70", joined)

    def test_bar_is_ten_cells(self):
        first = self.lines()[0]
        self.assertEqual(first.count(statusline.BAR_FULL) + first.count(statusline.BAR_EMPTY), 10)
        # context_window.used_percentage = 47 -> 5 filled cells
        self.assertEqual(first.count(statusline.BAR_FULL), 5)

    def test_eta_and_pace(self):
        first = self.lines()[0]
        self.assertIn(statusline.RESET_MARK + " ", first)    # the countdown marker, then a space
        # the 7d parenthetical is gone (T1.c1); pace goes to the Pace line
        self.assertNotIn("(pace ", first)

    def test_colours_on_and_off(self):
        colored = statusline.render(self.payload, config.defaults())
        self.assertIn(ESC, colored)
        self.assertNotIn(ESC, self.render())

    def test_model_scoped_fable_bucket(self):
        """`utilization` <= 1 is a fraction; a string `resets_at` is accepted."""
        self.payload["rate_limits"]["model_scoped"] = [
            {"display_name": "Fable 5.1", "utilization": 0.89,
             "resets_at": "2026-09-20T00:00:00Z"}]
        statusline._JSON_CACHE.clear()
        cfg = plain_cfg()
        cfg["statusline"]["max_width"] = 160     # the 7d rate pieces (T13) can otherwise crowd it out
        self.assertIn("fable 89%", self.lines(cfg)[0])

    def test_usage_readings_uncolored_on_live_fixture(self):
        """T10.c1: model and the 5h/7d window percents carry no colour code (fable N%
        is plain too since T22 -- see test_fable_label_dim_percent_plain_on_live_fixture)."""
        self.payload["rate_limits"]["model_scoped"] = [
            {"display_name": "Fable 5.1", "utilization": 0.89,
             "resets_at": "2026-09-20T00:00:00Z"}]
        statusline._JSON_CACHE.clear()
        cfg = config.defaults()
        cfg["statusline"]["max_width"] = 160     # the 7d rate pieces can otherwise crowd it out
        line = self.lines(cfg)[0]
        for token in ("Fable 5.1", "5h 19%", "7d 1%",
                      statusline.DIM + "fable" + statusline.RESET + " 89%"):
            self.assertIn(token, line, line)
        for color in (statusline.GREEN, statusline.YELLOW, statusline.RED, statusline.LIGHT_BLUE):
            self.assertNotIn(color + "Fable", line)
            self.assertNotIn(color + "5h", line)
            self.assertNotIn(color + "7d", line)

    def test_fable_label_dim_percent_plain_on_live_fixture(self):
        """T22: fable is a bare reading -- label DIM, N% plain; neither pace (a future
        resets_at makes it computable) nor a usage-API severity colours it."""
        resets = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 3 * 86400))
        cfg = config.defaults()
        cfg["statusline"]["max_width"] = 160     # the 7d rate pieces can otherwise crowd it out
        cases = [(0.03, "3%", None), (0.60, "60%", None), (1.0, "100%", None),
                 (0.60, "60%", "warning")]
        for util, text, sev in cases:
            entry = {"display_name": "Fable 5.1", "utilization": util, "resets_at": resets}
            if sev:
                entry["severity"] = sev
            self.payload["rate_limits"]["model_scoped"] = [entry]
            statusline._JSON_CACHE.clear()
            line = self.lines(cfg)[0]
            self.assertIn(statusline.DIM + "fable" + statusline.RESET + " " + text, line, line)
            for color in (statusline.GREEN, statusline.YELLOW, statusline.RED,
                          statusline.LIGHT_BLUE):
                self.assertNotIn(color + "fable", line, line)
                self.assertNotIn(color + text, line, line)

    def test_model_scoped_absent_means_segment_absent(self):
        self.assertNotIn("fable", self.lines()[0])

    def test_missing_rate_limits_still_renders(self):
        self.payload.pop("rate_limits", None)
        line = self.lines()[0]
        self.assertIn("Fable 5.1", line)
        self.assertNotIn("5h", line)

    def test_empty_payload_never_raises(self):
        self.assertIsInstance(statusline.render({}, self.cfg), str)

    def test_max_width_is_respected(self):
        cfg = plain_cfg()
        cfg["statusline"]["max_width"] = 40
        for line in self.lines(cfg):
            self.assertLessEqual(len(line), 40, line)


class FiveHourPaceTest(LedgerCase):
    """Line 1's 5h pace segment (T4.1): mirrors the 7d one, its own window duration."""

    def _set_five_hour(self, pct, elapsed_fraction):
        now = time.time()
        duration = statusline.FIVE_HOUR_S
        elapsed = duration * elapsed_fraction
        self.payload["rate_limits"] = {
            "five_hour": {"used_percentage": pct, "resets_at": now + (duration - elapsed)}}

    def test_five_hour_pace_absent_by_default(self):
        """T10.1: five_hour_pace defaults to False, so the 5h segment has no pace."""
        self._set_five_hour(34, 0.25)
        first = self.lines()[0]
        self.assertIn("5h 34%", first)
        self.assertNotIn("pace", first)

class SevenDayRateTest(LedgerCase):
    """Line 1's 7d segment (T13): pace plus used/day and left/day, each on its own guard."""

    def _set_seven_day(self, pct, elapsed_days):
        now = time.time()
        duration = statusline.DEFAULT_WINDOW_S
        elapsed = elapsed_days * 86400.0
        self.payload["rate_limits"] = {
            "seven_day": {"used_percentage": pct, "resets_at": now + (duration - elapsed)}}

    def test_seven_day_rate_pieces_default(self):
        """Default seven_day='all': the 7d parenthetical is gone from line 1 (T1.c1);
        pace figures appear on the Pace line instead."""
        self._set_seven_day(45, 4.8)                    # 45% used, 4.8d elapsed of 7
        cfg = plain_cfg()
        cfg["statusline"]["max_width"] = 300
        first = self.lines(cfg)[0]
        # the 7d parenthetical is removed from line 1
        self.assertNotIn("(pace", first)
        self.assertIn("7d 45%", first)
        # the Pace line carries the figures now
        joined = "\n".join(self.lines(cfg))
        self.assertIn("Pace:", joined)
        self.assertIn("0.7x", joined)

    def test_seven_day_rate_pieces_pace_used(self):
        """seven_day='pace,used': the 7d parenthetical is gone from line 1."""
        self._set_seven_day(45, 4.8)
        cfg = plain_cfg()
        cfg["statusline"]["seven_day"] = "pace,used"
        first = self.lines(cfg)[0]
        self.assertNotIn("(pace", first)
        self.assertIn("7d 45%", first)

    def test_seven_day_rate_pieces_all(self):
        """seven_day='all': the 7d parenthetical is gone from line 1."""
        self._set_seven_day(45, 4.8)
        cfg = plain_cfg()
        cfg["statusline"]["seven_day"] = "all"
        cfg["statusline"]["max_width"] = 300
        first = self.lines(cfg)[0]
        self.assertNotIn("(pace", first)
        self.assertIn("7d 45%", first)

    def test_seven_day_pace_and_used_omitted_too_early(self):
        self._set_seven_day(5, 7 * 0.005)                # under 1% elapsed: too early to mean anything
        cfg = plain_cfg()
        cfg["statusline"]["seven_day"] = "all"
        first = self.lines(cfg)[0]
        self.assertIn("7d 5%", first)
        self.assertNotIn("pace", first)
        # the Pace line might still show left/day
        pace_lines = [l for l in self.lines(cfg) if l.startswith("Pace:")]
        if pace_lines:
            self.assertIn("left", pace_lines[0])

    def test_seven_day_left_shown_near_reset(self):
        self._set_seven_day(90, 7 - 0.1)                 # 0.1d (2.4h) remaining (6h guard dropped, T23)
        cfg = plain_cfg()
        cfg["statusline"]["seven_day"] = "all"
        # left = (100 - 90) / max(1 day, 0.1d) = 10%/day
        pace_lines = [l for l in self.lines(cfg) if l.startswith("Pace:")]
        self.assertTrue(pace_lines)
        self.assertIn("10%/day left", pace_lines[0])

    def test_seven_day_left_omitted_after_reset(self):
        self._set_seven_day(90, 7 + 0.1)                 # resets_at already passed
        cfg = plain_cfg()
        cfg["statusline"]["seven_day"] = "all"
        pace_lines = [l for l in self.lines(cfg) if l.startswith("Pace:")]
        for line in pace_lines:
            self.assertNotIn("left", line)

    def test_seven_day_none_hides_all_rates(self):
        """seven_day='none': no rate pieces on line 1."""
        self._set_seven_day(45, 4.8)
        cfg = plain_cfg()
        cfg["statusline"]["seven_day"] = "none"
        first = self.lines(cfg)[0]
        self.assertIn("7d 45%", first)
        self.assertNotIn("pace", first)
        self.assertNotIn("used", first)
        self.assertNotIn("left", first)

    def test_five_hour_segment_unaffected_by_seven_day_rates(self):
        now = time.time()
        self.payload["rate_limits"] = {
            "five_hour": {"used_percentage": 34,
                          "resets_at": now + (statusline.FIVE_HOUR_S - statusline.FIVE_HOUR_S * 0.25)},
            "seven_day": {"used_percentage": 45,
                          "resets_at": now + (statusline.DEFAULT_WINDOW_S - 4.8 * 86400.0)}}
        cfg = plain_cfg()
        cfg["statusline"]["max_width"] = 300
        cfg["statusline"]["seven_day"] = "all"
        first = self.lines(cfg)[0]
        self.assertIn("5h 34%", first)                   # 5h: unchanged
        # 7d parenthetical is gone from line 1
        self.assertNotIn("(pace 0.7x", first)


# --------------------------------------------------------------------------- line 2

class ProjectLineTest(LedgerCase):

    def test_task_block_has_counts_and_phase(self):
        """T7.c1: the header line carries progress and phase; the running line carries elapsed."""
        self.make_project(status={
            "generation": "Gen4.W", "phase": "36", "phase_name": "levers-off",
            "task": "T3", "task_title": "recipe rung", "expert_agent_type": "expert-fable",
            "run_id": "agent-1", "started": "2026-09-12T20:58:00Z"})
        lines = self.lines()
        self.assertGreaterEqual(len(lines), 3, lines)
        # the header line is first, carrying phase + progress
        header = lines[0]
        self.assertIn("2/4", header)
        self.assertIn("Phase 36", header)
        self.assertIn("levers-off", header)  # 3.34: the full phase title (was T1.c2: number only)
        self.assertNotIn("demo", header)     # 3.34: the prompt's border shows the project
        joined = "\n".join(lines)
        self.assertIn("T3", joined)
        self.assertIn("recipe rung", joined)
        self.assertIn(statusline.ARROW_BACK, joined)
        # the running line itself carries no phase or counter
        running = [l for l in lines if l.startswith("T3")][0]
        self.assertNotIn("Phase", running)
        self.assertNotIn("2/4", running)
        self.assertNotIn("demo", running)

    def _steps_project(self, title="recipe rung", **doc):
        plan = "# Phase 36 — levers-off\n\n- T3 | next | title: %s\n- T4 | queued | title: later\n" % title
        self.make_project(plan=plan, status={"phase": "36", "task": "T3", "started": "2026-09-12T20:58:00Z"})
        steps = {"v": 1, "task": "T3", "coders": ["C1"], "done": ["a"] * 7, "left": ["b"] * 4, "at": 1,
                 "text": "Merging the menu code's copies into one, then the lighting group"}
        steps.update(doc)
        write_json(os.path.join(self.project, ".run", "mod", "steps.json"), steps)

    def _t3(self, cfg=None):
        """The running row, and the row under it."""
        lines = self.lines(cfg)
        i = [n for n, l in enumerate(lines) if l.startswith("T3")][0]
        return lines[i], lines[i + 1]

    def test_running_task_shows_its_steps(self):
        """3.39.4: `◀ time · 7/11 steps`, and one plain line under it; another task's file, a broken one or the
        switch off show neither."""
        self._steps_project()
        row, under = self._t3()
        self.assertRegex(row, r"^T3 . recipe rung %s \S.* · 7/11 steps$" % statusline.ARROW_BACK)
        self.assertEqual(under, "    Merging the menu code's copies into one, then the lighting group")
        off = json.loads(json.dumps(self.cfg))
        off.setdefault("statusline", {}).setdefault("show", {})["steps_line"] = False
        self.assertNotIn("steps", "".join(self._t3(off)))
        for bad in ({"task": "T4"}, {"left": []}, {"done": "x"}):
            self._steps_project(**bad)
            row, under = self._t3()
            self.assertNotIn("steps", row, bad)
            self.assertTrue(under.startswith("T4"), (bad, under))

    def test_a_long_title_is_cut_not_the_time_and_steps(self):
        self._steps_project(title="engine shape twins " * 12, text="word " * 60)
        row, under = self._t3()
        width = statusline.STATUSLINE_DEFAULTS["max_width"]
        self.assertLessEqual(max(len(row), len(under)), width)
        self.assertRegex(row, r"… %s \S.* · 7/11 steps$" % statusline.ARROW_BACK)
        self.assertTrue(under.endswith("…"), under)

    def test_header_line_present_without_running_task(self):
        """T7.c1: the header line is present even with no running task."""
        self.make_project()
        self.assertEqual(self.lines()[0], "Phase 36 · levers-off · 2/4")

    def test_next_falls_back_to_first_queued(self):
        plan = PLAN.replace("- T3 | next  ", "- T3 | done  ")
        self.make_project(plan=plan, status={"task": "T4"})
        # T4 is now the current task in the task block
        joined = "\n".join(self.lines())
        self.assertIn("T4", joined)

    def test_running_expert_ctx_and_handoff(self):
        """3.24 T13s: no agent line under the current task (the mod's bands show agents);
        the retired compact line keeps its handoff mark."""
        self.make_project(status={"task": "T3", "run_id": "agent-1",
                                  "started": "2026-09-12T20:58:00Z"})
        write_json(paths.running_path(), {
            "schema": 1, "sessions": {self.sid: {
                "account": "dev@example.com", "expert": "agent-1",
                "agents": {"agent-1": {"ctx": 210437, "handoff_fired": True,
                                       "saved_live_usd": 0.0}}}}})
        joined = "\n".join(self.lines())
        self.assertNotIn("ctx 210k", joined)                 # agent ctx dropped (T27)
        self.assertNotIn(statusline.HANDOFF_MARK, joined)    # agent line dropped (3.24 T13s)
        self.assertIn("T3", joined)
        cfg = config.defaults()
        line = statusline._line2(self.payload, statusline._gather(self.payload, cfg), cfg,
                                 statusline.sl_config(cfg), time.time())
        self.assertIn(statusline.HANDOFF_MARK, line)
        self.assertNotIn("ctx ", line)

    def test_no_agent_line_after_return(self):
        """T27: task done in the plan, running.json holds only the session's own entry
        (key == sid, ctx 0, no agent_type): no agent line in either renderer."""
        plan = PLAN.replace("- T3 | next  ", "- T3 | done  ")
        self.make_project(plan=plan, status={"task": "T3", "run_id": None,
                                             "expert_agent_type": "expert-opus55",
                                             "started": "2026-09-12T20:58:00Z"})
        write_json(paths.running_path(), {
            "schema": 1, "sessions": {self.sid: {
                "account": "dev@example.com",
                "agents": {self.sid: {"ctx": 0}}}}})
        joined = "\n".join(self.lines())
        self.assertNotIn("expert-opus55", joined)
        self.assertNotIn("ctx 0", joined)
        cfg = config.defaults()
        line = statusline._line2(self.payload, statusline._gather(self.payload, cfg), cfg,
                                 statusline.sl_config(cfg), time.time())
        self.assertNotIn("expert-opus55", line)

    def test_self_entry_never_the_agent(self):
        """T27: the session's own entry is never chosen; a non-running status is not in flight."""
        sid = self.sid
        running = {"sessions": {sid: {"expert": sid, "agents": {sid: {"ctx": 0}}}}}
        self.assertIsNone(statusline._running_agent(running, sid, sid)[0])
        running["sessions"][sid]["agents"]["run-9"] = {"agent_type": "expert-opus55",
                                                      "status": "completed"}
        self.assertIsNone(statusline._running_agent(running, sid, None)[0])
        running["sessions"][sid]["agents"]["run-9"]["status"] = "running"
        entry = statusline._running_agent(running, sid, None)[0]
        self.assertEqual(entry["agent_type"], "expert-opus55")

    def test_running_agent_label_and_warm_pings(self):
        """3.24 T13s: no agent label or warm count under the current task; the label and
        the warm count still resolve for the compact line (3.9.5 T4: warmer.json)."""
        import time as _time

        self.make_project(status={"task": "T3", "run_id": "agent-1",
                                  "expert_agent_type": "expert-fable",
                                  "started": "2026-09-12T20:58:00Z"})
        write_json(paths.running_path(), {
            "schema": 1, "sessions": {self.sid: {
                "account": "dev@example.com", "expert": "agent-1",
                "agents": {"agent-1": {"agent_type": "expert-fable", "ctx": 90000,
                                       "model_seen": "claude-fable-5-1",
                                       "effort_seen": "medium", "saved_live_usd": 0.0}}}}})
        def warmer(pings, last_ping, run_id="agent-1"):
            write_json(os.path.join(self.project, ".run", "warmer.json"), {
                "session": self.sid, "updated": int(_time.time()), "runs": {run_id: {
                    "last_request": int(_time.time()) - 30, "ttl": "5m", "pings": pings,
                    "last_ping": last_ping, "via": "monitor",
                    "agent_type": "expert-fable", "idle": True}}})
            # 3.36.10 CI (Windows): two writes of the same size inside one 15.6 ms clock step keep the file's
            # (mtime, size), so _read_json's cache served the first one; a rewrite is a new read
            statusline._JSON_CACHE.clear()

        def warm():
            return statusline._warm_pings(self.project, _time.time(), "agent-1")

        warmer(3, int(_time.time()) - 60)
        joined = "\n".join(self.lines())
        self.assertNotIn("expert-fable", joined)             # agent line dropped (3.24 T13s)
        self.assertNotIn("warm", joined)
        self.assertIn("T3", joined)
        agent = statusline._running_agent(statusline._read_json(paths.running_path(), {}),
                                          self.sid, "agent-1")[0]
        self.assertEqual(statusline._agent_label({}, agent), "expert-fable fable/medium")
        self.assertEqual(warm(), 3)
        warmer(3, int(_time.time()) - 3400)             # stale: now - last_ping >= WARM_FRESH_S
        self.assertEqual(warm(), 0)
        warmer(3, None)                                  # no ping yet
        self.assertEqual(warm(), 0)
        warmer(5, int(_time.time()) - 60, run_id="agent-2")   # another run's pings
        self.assertEqual(warm(), 0)
        self.assertEqual(statusline._model_short("claude-fable-5-1[1m]"), "fable")
        self.assertEqual(statusline._model_short("claude-opus-4-6"), "opus46")
        self.assertEqual(statusline._model_short("claude-sonnet-5"), "sonnet")
        self.assertEqual(statusline._model_short("claude-haiku-4-5-20251001"), "haiku")
        self.assertEqual(statusline._model_short(""), "")

    def test_no_agent_line_in_coloured_render(self):
        """3.24 T13s: the coloured render prints no agent line under the running task
        (was T1.c4's per-piece paint of that line); the task row stays."""
        self.make_project(status={"task": "T3", "run_id": "agent-1",
                                  "expert_agent_type": "expert-fable",
                                  "started": "2026-09-12T20:58:00Z"})
        write_json(paths.running_path(), {
            "schema": 1, "sessions": {self.sid: {
                "account": "dev@example.com", "expert": "agent-1",
                "agents": {"agent-1": {"agent_type": "expert-fable", "ctx": 250000,
                                       "model_seen": "claude-fable-5-1",
                                       "effort_seen": "medium", "saved_live_usd": 0.0}}}}})
        write_json(os.path.join(self.project, ".run", "warmer.json"), {
            "session": self.sid, "updated": int(time.time()), "runs": {"agent-1": {
                "last_request": int(time.time()) - 30, "ttl": "5m", "pings": 3,
                "last_ping": int(time.time()) - 60, "via": "monitor",
                "agent_type": "expert-fable", "idle": True}}})
        cfg = config.defaults()
        out = self.render(cfg)
        self.assertNotIn("expert-fable", out)
        self.assertNotIn("warm ×3", out)
        self.assertIn("T3", out)

    def test_compact_line_has_no_agent_ctx(self):
        """T27: the compact line's agent segment carries no ctx figure (was T1.c4's
        GREEN-below-ctx_yellow check on ``_line2``)."""
        self.make_project(status={"task": "T3", "run_id": "agent-1",
                                  "started": "2026-09-12T20:58:00Z"})
        write_json(paths.running_path(), {
            "schema": 1, "sessions": {self.sid: {
                "account": "dev@example.com", "expert": "agent-1",
                "agents": {"agent-1": {"ctx": 50000}}}}})
        cfg = config.defaults()
        sl = statusline.sl_config(cfg)
        ctx = statusline._gather(self.payload, cfg)
        line = statusline._line2(self.payload, ctx, cfg, sl, time.time())
        self.assertNotIn("ctx 50k", line)

    def _paused_line(self, resume):
        self.make_project(status={"kind": "paused", "resume_at": time.strftime(
            "%Y-%m-%dT%H:%M:%SZ", time.gmtime(resume))})
        cfg = config.defaults()
        return statusline._line2(self.payload, statusline._gather(self.payload, cfg), cfg,
                                 statusline.sl_config(cfg), time.time())

    def test_paused_segment_until_resume(self):
        """T5.c1: window-gate pause shows `paused until HH:MM` (local) with no task segment."""
        resume = int(time.time()) + 3600
        line = self._paused_line(resume)
        day = "" if time.localtime(resume)[:3] == time.localtime()[:3] else r"[A-Z][a-z]{2} \d+, "  # the hour before midnight
        self.assertRegex(line, re.escape(statusline.YELLOW) + "paused until " + day + time.strftime("%H:%M", time.localtime(resume)))

    def test_paused_segment_hidden_after_resume(self):
        self.assertNotIn("paused until", self._paused_line(int(time.time()) - 60))

    def test_no_pa_json_drops_task_block(self):
        """No pa.json -> no task block, no governed lines (but Pace may appear from rate_limits)."""
        self.payload["workspace"]["project_dir"] = self.project
        current = os.path.join(self.project, "phase-ends", "current")
        os.makedirs(current)
        with open(os.path.join(current, "PHASE_PLAN.md"), "w",
                  encoding="utf-8", newline="\n") as handle:
            handle.write(PLAN)
        write_json(os.path.join(self.project, ".run", "status.json"), {"task": "T3"})
        lines = self.lines()
        self.assertNotIn("2/4", "\n".join(lines))    # no task block without pa.json

    def test_phase_ends_dir_override(self):
        self.make_project(plan=None, pa_json={"phase_ends_dir": "Project Context Markdowns"},
                          status={"task": "T3"})
        current = os.path.join(self.project, "Project Context Markdowns", "current")
        os.makedirs(current)
        with open(os.path.join(current, "PHASE_PLAN.md"), "w",
                  encoding="utf-8", newline="\n") as handle:
            handle.write(PLAN)
        joined = "\n".join(self.lines())
        self.assertIn("2/4", joined)


class TaskProjectNameTest(LedgerCase):
    """T11.c1: the project name on the task block's current line."""

    def test_project_name_from_pa_json(self):
        """3.34: with a phase known the header has no project name (the prompt's border shows it);
        with none, the project name from pa.json keeps the line from being empty."""
        self.make_project(status={
            "task": "T3", "phase": "36", "started": "2026-09-12T20:58:00Z"})
        lines = self.lines()
        self.assertNotIn("demo", lines[0])
        self.assertEqual(lines[0], "Phase 36 · levers-off · 2/4")
        running = [l for l in lines if l.startswith("T3")][0]
        self.assertNotIn("demo", running)
        self.assertNotIn("Phase", running)
        self.assertNotIn("2/4", running)

    def test_project_name_fallback_to_folder(self):
        """Without pa.json 'project', the folder name is used on the header line."""
        self.make_project(pa_json={"pa_version": "3.0.0", "phase_ends_dir": "phase-ends"},
                          plan=None, status={})     # 3.34: the project shows only with no phase known
        lines = self.lines()
        # the folder name is the temp dir's basename (from self.project)
        folder = os.path.basename(self.project)
        self.assertEqual(lines[0], "%s · no phase" % folder)


class EmptyPlanHeaderTest(LedgerCase):
    """T13.c1: the header survives an empty plan: no phase / Phase <n> planning."""

    GEN = ("# Generation\n\n## Phases\n"
           "- 3.9 The proof | milestone: x | status: closed\n"
           "- 3.9.5 The warmer | milestone: y\n"
           "- 3.10 Publish | status: open\n\n## Notes\n- 4 Later\n")

    def write_gen(self, text):
        with open(os.path.join(self.project, "GENERATION_PLAN.md"), "w",
                  encoding="utf-8", newline="\n") as handle:
            handle.write(text)

    def test_no_phase(self):
        """No GENERATION_PLAN.md, no PHASE_PLAN.md: header reads '<project> · no phase'."""
        self.make_project(plan=None)
        self.assertEqual(self.lines()[0], "demo · no phase")

    def test_all_closed_is_no_phase(self):
        self.make_project(plan=None)
        self.write_gen("## Phases\n- 3.9 The proof | status: closed\n")
        self.assertEqual(self.lines()[0], "demo · no phase")

    def test_planning_without_phase_plan(self):
        """Open phase (missing status = open), no PHASE_PLAN.md: 'Phase <id> · planning'."""
        self.make_project(plan=None)
        self.write_gen(self.GEN)
        lines = self.lines()
        self.assertEqual(lines[0], "Phase 3.9.5 · planning")
        self.assertFalse(any(l.startswith("T") for l in lines[1:2]))

    def test_planning_with_taskless_phase_plan(self):
        self.make_project(plan="# Phase 3.9.5 — The warmer (draft)\n\n## Tasks\n")
        self.write_gen(self.GEN)
        self.assertEqual(self.lines()[0], "Phase 3.9.5 · planning")


class PhasePlanScanTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pa3-plan-")
        self.path = os.path.join(self.tmp, "PHASE_PLAN.md")
        with open(self.path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(PLAN)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_header_and_tasks(self):
        out = statusline.scan_phase_plan(self.path)
        self.assertEqual(out["phase"], "36")
        self.assertEqual(out["phase_name"], "levers-off")
        self.assertEqual((out["done"], out["total"]), (2, 4))
        self.assertEqual(out["next"], "T3")
        self.assertEqual(out["titles"]["T3"], "recipe rung")

    def test_example_fixture_scans(self):
        example = os.path.join(ROOT, "tests", "fixtures", "PHASE_PLAN.example.md")
        if not os.path.exists(example):
            self.skipTest("PHASE_PLAN.example.md absent")
        out = statusline.scan_phase_plan(example)
        self.assertEqual(out["phase"], "24")
        self.assertEqual(out["total"], 5)        # T1 T2 T3.1 T4 T5; T3 superseded leaves the count (3.5 T8.1)
        self.assertEqual(out["done"], 2)
        self.assertEqual(out["next"], "T3.1")

    def test_missing_file(self):
        out = statusline.scan_phase_plan(os.path.join(self.tmp, "nope.md"))
        self.assertEqual((out["done"], out["total"], out["next"]), (0, 0, None))

    def test_context_bullets_are_not_tasks(self):
        """3.24 T13f: a `## Context` bullet `- T2 transcripts … | …` is not a task row (plan_edit TASK_RE)."""
        with open(self.path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("## Context\n- T2 transcripts (the review's evidence): `printf 'a' | calc` |\n"
                         "- T3 release docs (`coder: opus55`) | anchors\n- T1x | done |\n" + PLAN)
        out = statusline.scan_phase_plan(self.path)
        self.assertEqual((out["done"], out["total"]), (2, 4))
        self.assertEqual([t["id"] for t in out["tasks"]], ["T1", "T2", "T3", "T4"])

    def test_specimen_5_2_plan_has_four_tasks(self):
        """3.24 T13f: the specimen's archived 5.2 plan showed 4/6; it holds T1-T4 only."""
        specimen = "Z:/Storage/git/pa3-calc-g5/phase-ends/phase-5.2/PHASE_PLAN.md"
        if not os.path.exists(specimen):
            self.skipTest("specimen absent")
        out = statusline.scan_phase_plan(specimen)
        self.assertEqual((out["done"], out["total"]), (4, 4))
        self.assertEqual([t["id"] for t in out["tasks"]], ["T1", "T2", "T3", "T4"])

    def test_superseded_leaves_the_count(self):
        """3.5 T8.1: a superseded task is not work left; it stays listed but leaves done/total."""
        with open(self.path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(PLAN.replace("- T2 | done    ", "- T2 | superseded"))
        out = statusline.scan_phase_plan(self.path)
        self.assertEqual((out["done"], out["total"]), (1, 3))
        self.assertIn("T2", [t["id"] for t in out["tasks"]])


# --------------------------------------------------------------------------- line 3 / line 4

class SavingsLineTest(LedgerCase):
    """Line 3 (this project, T12) and line 4 (the account, moved here from line 3)."""

    def summary(self, fit_quality="ok", period_cost_used=None, lifetime=None,
                project=None, ppd=0.0855, **extra):
        account = {"label": "win-main", "windows": {
            "five_hour": {"pct_saved": 21.0, "fit_quality": fit_quality, "pct_per_dollar": ppd},
            "seven_day": {"pct_saved": 6.0, "fit_quality": fit_quality, "pct_per_dollar": ppd},
            "model_scoped:Fable": {"pct_saved": None, "fit_quality": "none"},
        }}
        if period_cost_used is not None:
            account["period"] = {"cost_used": period_cost_used}
            if period_cost_used > 0:              # per-window weeks from the summary (fix-9.c2)
                account["period"].update({"weeks_used": period_cost_used * 0.01,
                                          "weeks_saved": 0.0, "unrated_usd": 0.0})
        if lifetime is not None:
            account["lifetime"] = lifetime
        doc = {
            "schema": 1,
            "accounts": {"dev@example.com": account},
            "sessions": {self.sid: {"account": "dev@example.com", "saved_measured": 9.1,
                                    "saved_modeled": 31.4, "ratio": 0.78,
                                    "windows": {
                                        "five_hour": {"cost_used": 11.70, "net_saved": 9.1},
                                        "seven_day": {"cost_used": 11.70, "net_saved": 9.1}}}},
        }
        if project is not None:
            doc["projects"] = {statusline._project_key(self.project): project}
        doc.update(extra)
        write_json(paths.summary_path(), doc)
        return doc

    # -- session line --------------------------------------------------------

    def test_session_with_cost_and_savings(self):
        """T1.c7: Session line with windowed pairs and discount/multiplier."""
        self.summary()
        session = [l for l in self.lines() if "Session:" in l]
        self.assertTrue(session, self.lines())
        # dollars hidden by default; windowed pairs and discount visible
        self.assertNotIn("$11.70", session[0])
        self.assertIn("of 5h", session[0])
        self.assertIn("fewer", session[0])

    def test_project_usage_and_lifetime(self):
        """T1.c7: Project line with windowed pairs, weeks and discount/multiplier."""
        self.summary(project={"label": "demo",
                              "windows": {"five_hour": {"cost_used": 5.0, "net_saved": 3.0},
                                          "seven_day": {"cost_used": 20.0, "net_saved": 15.0}},
                              "lifetime": {"cost_used": 50.0, "cost_saved_measured": 120.0,
                                           "weeks_used": 1.25, "weeks_saved": 2.5,
                                           "unrated_usd": 0.0}})
        joined ="\n".join(self.lines())
        self.assertIn("Project:", joined)
        project_line = [l for l in self.lines() if l.strip().startswith("Project:")][0]
        self.assertIn("of 5h", project_line)
        self.assertIn("of 7d", project_line)
        # lifetime in weeks (not dollars): the summary's per-instance weeks (fix-9)
        self.assertIn("lifetime ~1.2w/2.5w", project_line)
        self.assertNotIn("$50", project_line)

    def test_project_weeks_skipped_without_fields(self):
        """fix-9: old summary data without weeks_used skips the segment, never today's rate."""
        self.summary(project={"label": "demo",
                              "windows": {"five_hour": {"cost_used": 5.0, "net_saved": 3.0},
                                          "seven_day": {"cost_used": 20.0, "net_saved": 15.0}},
                              "period": {"cost_used": 30.0, "cost_saved_measured": 60.0},
                              "lifetime": {"cost_used": 50.0, "cost_saved_measured": 120.0}})
        project_line = [l for l in self.lines() if l.strip().startswith("Project:")][0]
        self.assertNotIn("lifetime", project_line)
        self.assertNotIn("month", project_line)

    def test_project_weeks_approx_when_unrated(self):
        """fix-9: unrated spend over 10% of the block's cost marks the weeks with the approx sign."""
        self.summary(project={"label": "demo",
                              "windows": {"five_hour": {"cost_used": 5.0, "net_saved": 3.0},
                                          "seven_day": {"cost_used": 20.0, "net_saved": 15.0}},
                              "period": {"cost_used": 30.0, "weeks_used": 0.4,
                                         "unrated_usd": 2.0},
                              "lifetime": {"cost_used": 50.0, "cost_saved_measured": 120.0,
                                           "weeks_used": 1.0, "unrated_usd": 6.0}})
        project_line = [l for l in self.lines() if l.strip().startswith("Project:")][0]
        self.assertIn("month ~0.4w", project_line)
        self.assertIn("lifetime %s1.0w" % statusline.APPROX, project_line)

    def test_project_dash_without_fit(self):
        self.summary(fit_quality="none",
                     project={"label": "demo", "windows": {}, "lifetime": {}})
        # no fit -> no windowed pairs -> no project line (no vanilla pieces either with empty lifetime)
        project_lines = [l for l in self.lines() if "Project:" in l]
        self.assertEqual(len(project_lines), 0)

    def test_session_line_ends_with_the_drive(self):
        """3.32 B8: pa.json `drive`, autopilot by default; only a 3.2 project shows it."""
        self.summary()
        session = lambda: [l for l in self.lines() if "Session:" in l][0]
        self.make_project(pa_json={"project": "demo", "mod": "on"})
        self.assertTrue(session().endswith("autopilot"), session())
        self.make_project(pa_json={"project": "demo", "mod": "on", "drive": "coop"})
        self.assertTrue(session().endswith("coop"), session())
        self.make_project(pa_json={"project": "demo"})
        self.assertNotIn("autopilot", session())

    def test_live_savings_are_provisional(self):
        self.summary()
        write_json(paths.running_path(), {"schema": 1, "sessions": {self.sid: {
            "account": "dev@example.com", "expert": "agent-1",
            "agents": {"agent-1": {"ctx": 1000, "saved_live_usd": 0.9}}}}})
        session = [l for l in self.lines() if "Session:" in l][0]
        # with live helper running, the discount shows ~ prefix
        self.assertIn("~", session)
        self.assertIn("fewer", session)

    def test_session_windows_fallback_before_rebuild(self):
        """T7.c2: a patch-only session entry (SessionStart, no rebuild yet) still
        shows both windowed pairs, approximated from the session-wide cost."""
        started = 1700000000
        self.summary(sessions={self.sid: {"account": "dev@example.com", "started": started}})
        write_json(paths.running_path(), {"schema": 1, "sessions": {self.sid: {
            "account": "dev@example.com", "expert": "agent-1",
            "agents": {"agent-1": {"ctx": 1000, "saved_live_usd": 0.9}}}}})
        session = [l for l in self.lines() if "Session:" in l][0]
        self.assertIn("of 5h", session)
        self.assertIn("of 7d", session)
        self.assertIn("fewer", session)
        # no windows block: y is DASH, live not added (T11.1; was 100%/8%)
        self.assertIn("100%%/%s of 5h" % statusline.DASH, session)
        self.assertIn("100%%/%s of 7d" % statusline.DASH, session)

    def test_session_windows_fallback_skips_unstarted_window(self):
        """T7.c2: a window that started after the session did is left out of the
        fallback (its cost predates that window)."""
        started = 1700000000
        account = {"label": "win-main", "windows": {
            "five_hour": {"pct_saved": 21.0, "fit_quality": "ok", "pct_per_dollar": 0.0855,
                          "started_at": started + 100},
            "seven_day": {"pct_saved": 6.0, "fit_quality": "ok", "pct_per_dollar": 0.0855},
            "model_scoped:Fable": {"pct_saved": None, "fit_quality": "none"},
        }}
        self.summary(sessions={self.sid: {"account": "dev@example.com", "started": started}},
                     accounts={"dev@example.com": account})
        write_json(paths.running_path(), {"schema": 1, "sessions": {self.sid: {
            "account": "dev@example.com", "expert": "agent-1",
            "agents": {"agent-1": {"ctx": 1000, "saved_live_usd": 0.9}}}}})
        session = [l for l in self.lines() if "Session:" in l][0]
        self.assertNotIn("of 5h", session)
        self.assertIn("of 7d", session)
        self.assertIn("100%%/%s of 7d" % statusline.DASH, session)  # T11.1: was 100%/8%

    def test_show_modeled_true_no_monolithic(self):
        """T10.c1: show_modeled is accepted but the vs-monolithic segment is removed."""
        self.summary()
        cfg = plain_cfg()
        cfg["statusline"]["show_modeled"] = True
        joined = "\n".join(self.lines(cfg))
        self.assertNotIn("monolithic", joined)

    def test_line3_without_summary(self):
        """T1.c7: without summary no windowed pairs; T11.1: the vanilla pieces print DASH
        (was: Session line absent)."""
        session = [l for l in self.lines() if "Session:" in l]
        self.assertEqual(session, ["Session: {0} fewer · lasts {0} longer".format(statusline.DASH)])

    # -- account line -------------------------------------------------------

    def test_account_dash_without_fit(self):
        """T1.c1: Account line uses x/y schema; x=meter pct, y=~savings pct."""
        self.summary(fit_quality="none")
        acct = [l for l in self.lines() if "Account:" in l][0]
        # no fit: x=meter pct (from pct_last, which is absent here), y=DASH
        self.assertIn("of 5h", acct)
        self.assertIn("of 7d", acct)

    def test_account_band_shows_approx(self):
        """T1.c1: band quality uses approx mark on y."""
        self.summary(fit_quality="band")
        acct = [l for l in self.lines() if "Account:" in l][0]
        self.assertIn(statusline.APPROX, acct)

    def test_account_ok_shows_tilde(self):
        """T1.c1: ok quality uses tilde on y."""
        self.summary(fit_quality="ok")
        acct = [l for l in self.lines() if "Account:" in l][0]
        self.assertIn("~", acct)

    def test_lifetime_saved_shown_when_positive(self):
        self.summary(lifetime={"cost_saved_measured": 612.0, "cost_used": 900.0, "ratio": 0.68,
                               "weeks_used": 2.0, "weeks_saved": 1.5, "unrated_usd": 0.0})
        acct = [l for l in self.lines() if "Account:" in l][0]
        # lifetime in weeks from the summary's per-window fields (fix-9.c2), not dollars
        self.assertIn("lifetime ~2.0w/1.5w", acct)
        self.assertNotIn("$612", acct)

    def test_lifetime_saved_hidden_at_zero(self):
        self.summary(lifetime={"cost_saved_measured": 0.0, "cost_used": 900.0, "ratio": 0.0,
                               "weeks_used": 2.0, "weeks_saved": 0.0, "unrated_usd": 0.0})
        acct = [l for l in self.lines() if "Account:" in l][0]
        # cost_used > 0: lifetime shown in weeks; saved = 0, no savings pair
        self.assertIn("lifetime ~2.0w", acct)
        self.assertNotIn("~2.0w/", acct)
        self.assertNotIn("$900", acct)

    def test_account_weeks_skipped_without_fields(self):
        """fix-9.c2: old summary data without weeks_used skips month and lifetime."""
        self.summary(lifetime={"cost_saved_measured": 612.0, "cost_used": 900.0, "ratio": 0.68},
                     period_cost_used=0)
        acct = [l for l in self.lines() if "Account:" in l][0]
        self.assertNotIn("lifetime", acct)
        self.assertNotIn("month", acct)

    def test_account_weeks_approx_when_unrated(self):
        """fix-9.c2: unrated spend over 10% of cost_used marks the weeks with the approx sign."""
        self.summary(lifetime={"cost_saved_measured": 612.0, "cost_used": 900.0, "ratio": 0.68,
                               "weeks_used": 2.0, "weeks_saved": 1.5, "unrated_usd": 200.0})
        acct = [l for l in self.lines() if "Account:" in l][0]
        self.assertIn("lifetime %s2.0w/1.5w" % statusline.APPROX, acct)

    def test_project_weeks_first_segment_labelled(self):
        """fix-9.c2: a weeks segment that comes first carries the "Project:" label."""
        self.summary(fit_quality="none",
                     project={"label": "demo", "windows": {},
                              "lifetime": {"cost_used": 50.0, "weeks_used": 1.0,
                                           "unrated_usd": 0.0}})
        proj = [l for l in self.lines() if "lifetime ~1.0w" in l]
        self.assertTrue(proj, self.lines())
        self.assertTrue(proj[0].startswith("Project: lifetime ~1.0w"), proj[0])

    def test_lifetime_saved_hidden_when_absent(self):
        self.summary()
        acct = [l for l in self.lines() if "Account:" in l]
        # no lifetime data, no lifetime segment
        if acct:
            self.assertNotIn("lifetime", acct[0])

    def test_account_segment_order_with_month(self):
        """T1.c7: Account line order: x/y of 5h, x/y of 7d, month, lifetime, discount."""
        self.summary(period_cost_used=48.3, lifetime={"cost_saved_measured": 120.0,
                                                       "cost_used": 300.0, "ratio": 0.4,
                                                       "weeks_used": 3.0, "weeks_saved": 1.2})
        acct = [l for l in self.lines() if "Account:" in l][0]
        self.assertIn("month", acct)
        self.assertIn("lifetime", acct)
        # month and lifetime in weeks
        self.assertIn("w", acct)
        marks = ("Account:", "of 5h", "of 7d", "month", "lifetime", "fewer")
        positions = [acct.index(m) for m in marks]
        self.assertEqual(positions, sorted(positions), acct)

    def test_month_hidden_at_zero(self):
        self.summary(period_cost_used=0)
        acct = [l for l in self.lines() if "Account:" in l]
        if acct:
            self.assertNotIn("month", acct[0])

    def test_main_thread_mismatch_ignores_a_gained_window_tag(self):
        cfg = {"pinned_models": {"pa-session": "claude-sonnet-5", "expert-fable": "claude-fable-5-1[1m]"}}
        def payload(agent, model):
            return {"agent": {"name": agent}, "model": {"id": model}}
        self.assertIsNone(statusline._mismatch(payload("pa-session", "claude-sonnet-5[1m]"), cfg))
        self.assertIsNone(statusline._mismatch(payload("pa-session", "claude-sonnet-5"), cfg))
        lost = statusline._mismatch(payload("expert-fable", "claude-fable-5-1"), cfg)
        self.assertEqual(lost["seen"], "claude-fable-5-1")            # pinned [1m], ran without it
        other = statusline._mismatch(payload("pa-session", "claude-opus-5"), cfg)
        self.assertEqual(other["expected"], "claude-sonnet-5")

    def test_resolved_model_alert_leaves_the_statusline(self):
        cfg = {"pinned_models": {"pa-session": "claude-sonnet-5"}}
        alert = {"kind": "model_mismatch", "session_id": "s1", "agent": "pa-session",
                 "expected": "claude-sonnet-5", "seen": "claude-sonnet-5[1m]", "ts": "2026-09-19T19:33:17Z"}
        ctx = {"summary": {"alerts": [alert]}, "status": {}, "sid": "s1"}
        payload = {"session_id": "s1", "agent": {"name": "pa-session"}, "model": {"id": "claude-sonnet-5[1m]"}}
        self.assertIsNone(statusline._mismatch(payload, cfg))   # the condition does not hold, so line 5 must not show it
        payload_bad = {"session_id": "s1", "agent": {"name": "pa-session"}, "model": {"id": "claude-opus-5"}}
        self.assertIsNotNone(statusline._mismatch(payload_bad, cfg))


# --------------------------------------------------------------------------- line 5

class WaitingLineTest(LedgerCase):

    def test_waiting_file_adds_line_five(self):
        self.make_project(status={"task": "T3", "started": "2026-09-12T20:58:00Z"})
        write_json(paths.waiting_path(self.sid),
                   {"kind": "question", "agent": "expert-fable", "ts": "2026-09-12T21:00:00Z"})
        lines = self.lines()
        self.assertGreaterEqual(len(lines), 4, lines)   # task block adds lines after line 5
        joined = "\n".join(lines)
        self.assertIn("waiting on you: question (expert-fable)", joined)
        self.assertIn(statusline.FLAG, joined)

    def test_waiting_replan_and_review(self):
        self.make_project(status={"task": "T3"})
        write_json(paths.waiting_path(self.sid), {"kind": "REPLAN.md"})
        joined = "\n".join(self.lines())
        self.assertIn("REPLAN.md", joined)
        write_json(paths.waiting_path(self.sid), {"kind": "review"})
        joined = "\n".join(self.lines())
        self.assertIn("REVIEW.md", joined)

    def test_review_file_newer_than_session_start(self):
        self.make_project(status={"task": "T3", "started": "2000-01-01T00:00:00Z"})
        current = os.path.join(self.project, "phase-ends", "current")
        with open(os.path.join(current, "REVIEW.md"), "w",
                  encoding="utf-8", newline="\n") as handle:
            handle.write("# review\n")
        lines = self.lines()
        self.assertGreaterEqual(len(lines), 4, lines)
        joined = "\n".join(lines)
        self.assertIn("REVIEW.md", joined)

    def test_model_fallback_alert(self):
        self.make_project(status={"task": "T3"})
        write_json(paths.summary_path(), {"schema": 1, "accounts": {}, "sessions": {},
                                          "alerts": [{"kind": "model_mismatch",
                                                      "session_id": self.sid,
                                                      "agent": "expert-fable",
                                                      "expected": "claude-fable-5-1",
                                                      "seen": "claude-opus-5"}]})
        joined = "\n".join(self.lines())
        self.assertIn("model fallback", joined)
        self.assertIn("claude-opus-5", joined)

    def test_nothing_waiting_means_at_least_three_lines(self):
        self.make_project(status={"task": "T3"})
        self.assertGreaterEqual(len(self.lines()), 3)  # task block adds lines after line 5

    def test_full_render_when_everything_present(self):
        """T1.c7: task block + model + Pace + Session + Project + Account + alerts."""
        self.make_project(status={"task": "T3", "started": "2026-09-12T20:58:00Z"})
        write_json(paths.summary_path(), {
            "schema": 1,
            "accounts": {"dev@example.com": {"label": "win-main", "windows": {
                "five_hour": {"pct_saved": 21.0, "pct_last": 19.0, "fit_quality": "ok",
                              "pct_per_dollar": 0.0855},
                "seven_day": {"pct_saved": 6.0, "pct_last": 1.0, "fit_quality": "ok",
                              "pct_per_dollar": 0.0855}},
                "period": {"cost_used": 48.3, "cost_saved_measured": 120.0},
                "lifetime": {"cost_saved_measured": 120.0, "cost_used": 300.0, "ratio": 0.4}}},
            "sessions": {self.sid: {"account": "dev@example.com", "saved_measured": 9.1,
                                    "windows": {
                                        "five_hour": {"cost_used": 11.70, "net_saved": 9.1},
                                        "seven_day": {"cost_used": 11.70, "net_saved": 9.1}}}},
            "projects": {statusline._project_key(self.project): {
                "label": "demo",
                "windows": {"five_hour": {"cost_used": 5.0, "net_saved": 3.0},
                            "seven_day": {"cost_used": 20.0, "net_saved": 15.0}},
                "lifetime": {"cost_used": 50.0, "cost_saved_measured": 40.0,
                             "weeks_used": 1.0, "weeks_saved": 0.8, "unrated_usd": 0.0}}},
        })
        write_json(paths.waiting_path(self.sid),
                   {"kind": "question", "agent": "expert-fable", "ts": "2026-09-12T21:00:00Z"})
        lines = self.lines()
        self.assertGreaterEqual(len(lines), 6, lines)
        joined = "\n".join(lines)
        self.assertIn("Session:", joined)
        self.assertIn("Project:", joined)
        self.assertIn("Account:", joined)
        self.assertIn("waiting on you: question", joined)


    def test_the_tier_reminder_on_line_five(self):
        """3.37.5: yellow for a day after a change to a subscription tier without a ladder, or until one is set."""
        self.make_project(pa_json={"project": "x", "mod": "on", "ladder": {"pro": {"pa-coder": {"effort": "low"}}}})
        want = "Claude subscription tier: Max \u00b7 no ladder set, recommended models in use \u00b7 tell Claude to set one"
        path = os.path.join(self.project, ".run", "mod", "tier.json")
        self.assertNotIn(want, "\n".join(self.lines()))
        write_json(path, {"tier": "max5", "at": 1, "remind_until": time.time() + 3600})
        self.assertIn(want, "\n".join(self.lines()))
        write_json(path, {"tier": "max5", "at": 1, "remind_until": time.time() - 1})
        self.assertNotIn(want, "\n".join(self.lines()))

    def test_seed_growth_alert_on_line_five(self):
        """T10: a seed_growth alert in the summary shows on line 5 in RED."""
        self.make_project(status={"task": "T3"})
        pkey = statusline._project_key(self.project)
        write_json(paths.summary_path(), {
            "schema": 1, "accounts": {}, "sessions": {},
            "alerts": [{"kind": "seed_growth", "project": pkey,
                        "phase": "3.3", "median": 45000, "max": 50000,
                        "suspects": [{"path": "CLAUDE.md", "size": 960},
                                     {"path": ".claude/skills/project-architect/SKILL.md",
                                      "size": 11400}]}]})
        joined = "\n".join(self.lines())
        self.assertIn("seed growth", joined)
        self.assertIn("45k", joined)
        self.assertIn("CLAUDE.md", joined)

    def test_memory_linked_alert_on_line_five(self):
        """T5: a fresh memory_linked alert for this session asks for a restart on line 5."""
        import time as _time
        self.make_project(status={"task": "T3"})
        write_json(paths.summary_path(), {
            "schema": 1, "accounts": {}, "sessions": {},
            "alerts": [{"kind": "memory_linked", "session_id": self.sid,
                        "ts": _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime())},
                       {"kind": "memory_linked", "session_id": "someone-else",
                        "ts": _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime())}]})
        joined = "\n".join(self.lines())
        self.assertIn("memory linked", joined)
        # only one per session (the other session's alert is not shown)
        self.assertEqual(joined.count("memory linked"), 1)

    def test_seed_block_in_summary(self):
        """T10: rebuild stores seed data in projects[p].seed."""
        from pa import summary, db as _db
        conn = _db.connect(os.path.join(self.ledger, "ledger.sqlite"))
        try:
            _db.init_schema(conn)
            sid = "seed-sl-0000-0000-000000000001"
            pdir = self.project.replace("\\", "/")
            _db.upsert(conn, "sessions", {
                "session_id": sid, "account": "dev@example.com",
                "project": pdir, "cwd": pdir,
                "kind": "main", "started": "2026-09-20T10:00:00Z",
                "ended": "2026-09-20T11:00:00Z", "phase": "3.3"})
            for i, seed in enumerate([20000, 25000, 30000]):
                _db.upsert(conn, "agent_runs", {
                    "run_id": "seed-slr-%04d" % i, "session_id": sid,
                    "kind": "expert", "agent_type": "expert-fable", "phase": "3.3",
                    "seed_ctx": seed, "started": "2026-09-20T10:%02d:00Z" % i})
            conn.commit()
            doc = summary.rebuild(conn)
        finally:
            _db.close(conn)
        self.assertIsInstance(doc, dict)
        pkey = os.path.normcase(os.path.normpath(pdir))
        projects = doc.get("projects", {})
        # the project may or may not appear depending on whether there are window instances
        # so check via the seed_for_projects function directly
        from pa.summary import _seed_for_projects
        fake_projects = {pkey: {"label": "demo"}}
        conn2 = _db.connect(os.path.join(self.ledger, "ledger.sqlite"))
        try:
            _seed_for_projects(conn2, fake_projects)
        finally:
            _db.close(conn2)
        seed = fake_projects[pkey].get("seed")
        self.assertIsNotNone(seed, fake_projects[pkey])
        self.assertEqual(seed["phase"], "3.3")
        self.assertEqual(seed["median"], 25000)
        self.assertEqual(seed["max"], 30000)
        self.assertEqual(seed["n"], 3)

    def test_seed_rise_under_cap_no_alert(self):
        """3.28 T4e: a phase-over-phase seed rise under seed.max_tokens raises no alert."""
        from pa import db as _db
        from pa.summary import _seed_for_projects
        conn = _db.connect(os.path.join(self.ledger, "ledger.sqlite"))
        try:
            _db.init_schema(conn)
            sid = "seed-rise-0000-0000-000000000001"
            pdir = self.project.replace("\\", "/")
            _db.upsert(conn, "sessions", {
                "session_id": sid, "account": "dev@example.com",
                "project": pdir, "cwd": pdir, "kind": "main",
                "started": "2026-09-20T10:00:00Z", "phase": "3.3"})
            for i, (phase, seed) in enumerate([("3.2", 10000), ("3.3", 30000)]):
                _db.upsert(conn, "agent_runs", {
                    "run_id": "seed-rise-%04d" % i, "session_id": sid,
                    "kind": "expert", "agent_type": "expert-opus55", "phase": phase,
                    "seed_ctx": seed, "started": "2026-09-20T10:%02d:00Z" % i})
            conn.commit()
            pkey = os.path.normcase(os.path.normpath(pdir))
            fake_projects = {pkey: {"label": "demo"}}
            alerts = _seed_for_projects(conn, fake_projects)
        finally:
            _db.close(conn)
        self.assertEqual(fake_projects[pkey]["seed"]["max"], 30000)   # +200% over 3.2
        self.assertEqual(alerts, [])


# --------------------------------------------------------------------------- T1.c2: period cost_used kind='api' only

class AccountPeriodApiOnlyTest(LedgerCase):
    """T1.c2: accounts_block period.cost_used counts only kind='api' turns,
    so residual corrections never make the month exceed the lifetime."""

    def test_residual_excluded_from_period(self):
        from pa import summary, db as _db
        conn = _db.connect(os.path.join(self.ledger, "ledger.sqlite"))
        try:
            _db.init_schema(conn)
            _db.set_meta(conn, "created", "2026-09-01T00:00:00Z")  # era before fixture sessions
            sid = "period-test-0000-0000-000000000001"
            email = "dev@example.com"
            _db.upsert(conn, "sessions", {
                "session_id": sid, "account": email,
                "kind": "main", "started": "2026-09-21T10:00:00Z",
                "ended": "2026-09-21T11:00:00Z", "cost_usd": 5.0})
            # register the account so accounts_block discovers it
            conn.execute("INSERT OR IGNORE INTO accounts (email) VALUES (?)", (email,))
            # an api turn
            _db.upsert_turn(conn, {"msg_id": "m1", "session_id": sid, "account": email,
                                   "ts": "2026-09-21T10:30:00Z", "model": "claude-sonnet-5",
                                   "cost_usd": 3.0, "kind": "api"})
            # a residual turn (reconciliation correction)
            _db.upsert_turn(conn, {"msg_id": "m2", "session_id": sid, "account": email,
                                   "ts": "2026-09-21T10:35:00Z", "model": "claude-sonnet-5",
                                   "cost_usd": 100.0, "kind": "residual"})
            conn.commit()
            # 3.11 T9: a period needs the account's own renewal day (was the default 21). 3.30: the period is pinned
            # to the fixture's (from 2026-09-21; now 2026-10-01): on the real clock it moved on at 2026-10-21.
            from unittest import mock
            pin = summary.period_start
            with mock.patch.object(summary, "period_start",
                                   lambda cfg=None, now=None, account=None: pin(cfg, 1790812800, account)):
                block = summary.accounts_block(conn, cfg={"accounts": {email: {"renewal_day": 21}}})
            acct = block.get(email) or {}
            period_cost = (acct.get("period") or {}).get("cost_used", 0.0)
            lifetime_cost = (acct.get("lifetime") or {}).get("cost_used", 0.0)
            # period must exclude the residual row, so it equals the api cost
            self.assertAlmostEqual(period_cost, 3.0, places=2)
            # lifetime also counts api only
            self.assertAlmostEqual(lifetime_cost, 3.0, places=2)
            # month must never exceed lifetime
            self.assertLessEqual(period_cost, lifetime_cost + 0.01)
        finally:
            _db.close(conn)


# --------------------------------------------------------------------------- helpers

class FormattingTest(unittest.TestCase):

    def test_fmt_tokens(self):
        self.assertEqual(statusline.fmt_tokens(471873), "472k")
        self.assertEqual(statusline.fmt_tokens(1000000), "1M")
        self.assertEqual(statusline.fmt_tokens(1234567), "1.2M")
        self.assertEqual(statusline.fmt_tokens(512), "512")
        self.assertEqual(statusline.fmt_tokens(None), "?")

    def test_fmt_elapsed(self):
        self.assertEqual(statusline.fmt_elapsed(720), "12m")
        self.assertEqual(statusline.fmt_elapsed(6420), "1h47m")
        self.assertEqual(statusline.fmt_elapsed(-5), "0m")
        self.assertEqual(statusline.fmt_elapsed(180000), "2d02h")

    def test_parse_epoch(self):
        self.assertEqual(statusline.parse_epoch(1789272600), 1789272600.0)
        self.assertEqual(statusline.parse_epoch("1789272600"), 1789272600.0)
        self.assertEqual(statusline.parse_epoch("1970-01-01T00:00:00Z"), 0.0)
        self.assertEqual(statusline.parse_epoch("2026-09-12T20:58:00Z"), 1789246680.0)
        self.assertEqual(statusline.parse_epoch("2026-09-12T21:58:00+01:00"), 1789246680.0)
        self.assertIsNone(statusline.parse_epoch("not-a-date"))
        self.assertIsNone(statusline.parse_epoch(None))

    def test_windows_of_scaling(self):
        windows = statusline.windows_of({"rate_limits": {
            "five_hour": {"used_percentage": 19, "resets_at": 10},
            "model_scoped": [{"display_name": "Fable 5.1", "utilization": 0.89},
                             {"display_name": "Opus", "utilization": 42}]}})
        self.assertEqual(windows["five_hour"]["pct"], 19.0)
        self.assertAlmostEqual(windows["model_scoped:Fable 5.1"]["pct"], 89.0)
        self.assertAlmostEqual(windows["model_scoped:Opus"]["pct"], 42.0)


# --------------------------------------------------------------------------- sampler

class SamplerTest(LedgerCase):

    def setUp(self):
        super().setUp()
        # 3.36.5: a sample is keyed by its millisecond (UNIQUE(session_id, ts, window)), and CI's fast macOS runner fit
        # two of a test's back-to-back samples into one, so one row was dropped; real refreshes come seconds apart.
        from unittest import mock
        real = statusline.sample

        def spaced(*args, **kwargs):
            time.sleep(0.002)
            return real(*args, **kwargs)

        patcher = mock.patch.object(statusline, "sample", spaced)
        patcher.start()
        self.addCleanup(patcher.stop)

    def spool_lines(self):
        path = paths.spool_path(self.sid)
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]

    def rows(self, sql, args=()):
        from pa import db

        conn = db.connect()
        try:
            return conn.execute(sql, args).fetchall()
        finally:
            db.close(conn)

    def test_first_then_identical_then_change(self):
        statusline.sample(self.payload, self.cfg)
        spooled = self.spool_lines()
        self.assertEqual([s["reason"] for s in spooled], ["first"])
        self.assertTrue(os.path.exists(paths.session_state_path(self.sid)))

        statusline._JSON_CACHE.clear()
        statusline.sample(self.payload, self.cfg)               # nothing changed
        self.assertEqual(len(self.spool_lines()), 1)

        self.payload["rate_limits"]["five_hour"]["used_percentage"] = 21
        statusline._JSON_CACHE.clear()
        statusline.sample(self.payload, self.cfg)
        reasons = [s["reason"] for s in self.spool_lines()]
        self.assertEqual(reasons, ["first", "prev", "change"])

        util = self.rows("SELECT window, pct, reason FROM utilization ORDER BY id")
        self.assertGreaterEqual(len(util), 6)                   # 3 samples x 2 windows
        self.assertIn("five_hour", [r["window"] for r in util])
        self.assertIn(21.0, [r["pct"] for r in util])

        instances = self.rows("SELECT * FROM window_instances WHERE window='five_hour'")
        self.assertEqual(len(instances), 1)
        self.assertEqual(instances[0]["reset_source"], "resets_at")
        self.assertEqual(instances[0]["started_at"],
                         self.payload["rate_limits"]["five_hour"]["resets_at"] - 18000)
        self.assertIsNone(instances[0]["pct_per_dollar"])       # the fit is a later milestone

    def test_resets_at_change_creates_a_second_instance(self):
        statusline.sample(self.payload, self.cfg)
        self.payload["rate_limits"]["five_hour"]["used_percentage"] = 21
        statusline._JSON_CACHE.clear()
        statusline.sample(self.payload, self.cfg)
        self.assertEqual(len(self.rows("SELECT * FROM window_instances WHERE window='five_hour'")), 1)

        self.payload["rate_limits"]["five_hour"]["resets_at"] += 18000
        self.payload["rate_limits"]["five_hour"]["used_percentage"] = 2
        statusline._JSON_CACHE.clear()
        statusline.sample(self.payload, self.cfg)
        instances = self.rows(
            "SELECT * FROM window_instances WHERE window='five_hour' ORDER BY resets_at")
        self.assertEqual(len(instances), 2)
        self.assertEqual(instances[1]["reset_source"], "resets_at")

    def test_drop_without_resets_change_is_flagged(self):
        statusline.sample(self.payload, self.cfg)
        self.payload["rate_limits"]["five_hour"]["used_percentage"] = 21
        statusline._JSON_CACHE.clear()
        statusline.sample(self.payload, self.cfg)
        self.payload["rate_limits"]["five_hour"]["used_percentage"] = 3   # -18 pts, same reset
        statusline._JSON_CACHE.clear()
        statusline.sample(self.payload, self.cfg)
        row = self.rows("SELECT * FROM window_instances WHERE window='five_hour'")[0]
        self.assertEqual(row["reset_source"], "drop")
        self.assertTrue(self.rows("SELECT * FROM events WHERE kind='reset'"))

    def test_model_change_and_cache_miss(self):
        statusline.sample(self.payload, self.cfg)
        self.payload["model"]["id"] = "claude-opus-5"
        statusline._JSON_CACHE.clear()
        statusline.sample(self.payload, self.cfg)
        self.assertEqual([s["reason"] for s in self.spool_lines()], ["first", "model"])

        self.payload["prompt_cache"]["misses"] = 1
        self.payload["prompt_cache"]["last_miss_cause"] = "ttl_expired"
        statusline._JSON_CACHE.clear()
        statusline.sample(self.payload, self.cfg)
        self.assertEqual([s["reason"] for s in self.spool_lines()][-1], "miss")

    def test_heartbeat(self):
        statusline.sample(self.payload, self.cfg)
        state_path = paths.session_state_path(self.sid)
        with open(state_path, encoding="utf-8") as handle:
            state = json.load(handle)
        state["last_written_ts"] = time.time() - 10000
        with open(state_path, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(state, handle)
        statusline._JSON_CACHE.clear()
        statusline.sample(self.payload, self.cfg)
        self.assertEqual([s["reason"] for s in self.spool_lines()], ["first", "heartbeat"])

    def test_session_cost_is_the_payload_cost(self):
        statusline.sample(self.payload, self.cfg)
        self.assertAlmostEqual(self.spool_lines()[0]["session_cost"],
                               self.payload["cost"]["total_cost_usd"])

    def test_spool_is_drained_once(self):
        statusline.sample(self.payload, self.cfg)
        for pct in (21, 22, 23):
            self.payload["rate_limits"]["five_hour"]["used_percentage"] = pct
            statusline._JSON_CACHE.clear()
            statusline.sample(self.payload, self.cfg)
        rows = self.rows("SELECT COUNT(*) AS n FROM utilization")[0]["n"]
        spooled = len(self.spool_lines())
        self.assertEqual(rows, spooled * 2)            # two windows per spool line

    def test_child_batches_changes_into_one_rebuild(self):
        """3.24 T9: queued changes drain in order; one refit pass and one rebuild per batch."""
        from unittest import mock
        from pa import notify, summary as summary_mod

        notify.set_spawner(lambda cmd, env: None)      # queue only; the child runs below
        statusline.sample(self.payload, self.cfg)
        for pct in (21, 22, 23):
            self.payload["rate_limits"]["five_hour"]["used_percentage"] = pct
            statusline._JSON_CACHE.clear()
            statusline.sample(self.payload, self.cfg)
        self.assertFalse(os.path.exists(paths.db_path()))
        with mock.patch.object(summary_mod, "rebuild", wraps=summary_mod.rebuild) as rb:
            statusline.run_background()
        self.assertEqual(rb.call_count, 1)
        rows = self.rows("SELECT COUNT(*) AS n FROM utilization")[0]["n"]
        self.assertEqual(rows, len(self.spool_lines()) * 2)
        self.assertFalse(os.path.exists(statusline._sampler_path("child.lock")))

    def _queue_one(self, pct=21):
        """One change queued, no child spawned (the tests run it themselves)."""
        from pa import notify

        notify.set_spawner(lambda cmd, env: None)
        self.payload["rate_limits"]["five_hour"]["used_percentage"] = pct
        statusline._JSON_CACHE.clear()
        statusline.sample(self.payload, self.cfg)
        statusline._JSON_CACHE.clear()

    def test_a_live_childs_lock_is_never_taken_over(self):
        """3.33.1 (GitHub #19): a batch past the 10 min stale age let the next request start a second child beside the
        first (bfm, 2026-11-22). The heartbeat keeps a live child's lock fresh: the request spawns nothing."""
        from unittest import mock
        from pa import notify, summary as summary_mod

        self._queue_one()
        lock = statusline._sampler_path("child.lock")
        spawned, requested = [], []

        def long_batch(jobs, cfg):
            old = time.time() - 700                        # the batch has run past _LOCK_STALE_S
            os.utime(lock, (old, old))
            time.sleep(0.3)                                # several heartbeats
            notify.set_spawner(lambda cmd, env: spawned.append(cmd))
            requested.append(statusline.request_background())

        with mock.patch.object(summary_mod, "HEARTBEAT_S", 0.05), \
                mock.patch.object(statusline, "_run_jobs", side_effect=long_batch):
            statusline.run_background()
        self.assertEqual(requested, [False])
        self.assertEqual(spawned, [])
        self.assertFalse(os.path.exists(lock))

    def test_a_child_that_lost_its_lock_leaves_it_and_stops(self):
        """3.33.1 (GitHub #19): the child rewrote the lock after each batch and removed it on exit, whoever held it. A
        child whose lock another took stops after its batch and leaves the lock and the queue to the owner."""
        from unittest import mock

        self._queue_one()
        lock = statusline._sampler_path("child.lock")
        other = "%d background\n" % os.getppid()          # a live process that is not this one
        batches = []

        def taken_over(jobs, cfg):
            batches.append(len(jobs))
            with open(lock, "w", encoding="utf-8") as fh:
                fh.write(other)
            self._queue_one(22)                            # more work arrives for the owner

        with mock.patch.object(statusline, "_run_jobs", side_effect=taken_over):
            statusline.run_background()
        self.assertEqual(len(batches), 1)
        with open(lock, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), other)
        self.assertTrue(os.path.exists(statusline._sampler_path("queue.jsonl")))

    def test_a_slow_batch_is_logged_with_its_time(self):
        """3.33.1 (GitHub #19): a batch of SLOW_PASS_S or more leaves its time in hooks.log."""
        from unittest import mock
        from pa import summary as summary_mod

        self._queue_one()
        with mock.patch.object(summary_mod, "SLOW_PASS_S", 0), mock.patch.object(statusline, "_run_jobs"), \
                mock.patch.object(statusline, "_log") as logged:
            statusline.run_background()
        slow = [c for c in logged.call_args_list if c.args[:1] == ("statusline.background_slow",)]
        self.assertEqual([sorted(c.kwargs) for c in slow], [["jobs", "seconds"]])

    def test_a_newer_install_hands_the_queue_to_a_fresh_child(self):
        """3.33.1: a process keeps the code it started with; while the queue refills, a newer install ends the loop
        and a fresh child takes the queue."""
        from unittest import mock
        from pa import notify, summary as summary_mod

        self._queue_one()
        lock = statusline._sampler_path("child.lock")
        spawned = []

        def batch(jobs, cfg):
            self._queue_one(22)
            notify.set_spawner(lambda cmd, env: spawned.append(cmd))

        with mock.patch.object(summary_mod, "_newer_installed", return_value=True), \
                mock.patch.object(statusline, "_run_jobs", side_effect=batch) as runs:
            statusline.run_background()
        self.assertEqual(runs.call_count, 1)
        self.assertEqual(spawned, [statusline.background_command()[0]])
        self.assertTrue(os.path.exists(statusline._sampler_path("queue.jsonl")))
        self.assertTrue(os.path.exists(lock))              # taken by the request for the fresh child
        os.remove(lock)

    def test_no_session_id_is_a_no_op(self):
        self.payload.pop("session_id")
        self.assertIsNone(statusline.sample(self.payload, self.cfg))
        self.assertFalse(os.path.exists(paths.spool_dir())
                         and os.listdir(paths.spool_dir()))

    def test_no_sqlite_without_a_change(self):
        statusline.sample(self.payload, self.cfg)      # `first` only
        self.assertFalse(os.path.exists(paths.db_path()))

    def test_sampler_labels_row_with_restamped_account(self):
        """T8.c3: when the credentials key changed, the child re-stamps and the next refresh's
        rows carry the new account (3.24 T9: the refresh left the printing process)."""
        from pa import accounts, fsutil, running

        old_email = "old@example.com"
        new_email = "switched@example.com"
        # populate running.json so the sampler sees an initial account
        running.ensure_session(self.sid, account=old_email)
        # stamp the session with the old account and a known cred_key
        stamp_dir = os.path.join(self.ledger, "state", "accounts")
        os.makedirs(stamp_dir, exist_ok=True)
        fsutil.atomic_write_json(
            os.path.join(stamp_dir, "%s.json" % self.sid),
            {"session_id": self.sid, "account": old_email,
             "source": "auth", "cred_key": "100:200",
             "ts": "2026-09-12T20:00:00Z"}, indent=1)
        orig_cred = accounts.credentials_key
        orig_auth = accounts.auth_status
        try:
            accounts.credentials_key = lambda: "999:200"  # different from stamp
            accounts.auth_status = lambda *a, **k: {"email": new_email, "source": "auth"}
            statusline._JSON_CACHE.clear()
            statusline.sample(self.payload, self.cfg)      # the row first, then the child
            self.payload["rate_limits"]["five_hour"]["used_percentage"] = 21
            statusline._JSON_CACHE.clear()
            statusline.sample(self.payload, self.cfg)
        finally:
            accounts.credentials_key = orig_cred
            accounts.auth_status = orig_auth
        spooled = self.spool_lines()
        self.assertTrue(spooled)
        self.assertEqual(spooled[0]["account"], old_email)
        self.assertEqual(spooled[-1]["account"], new_email)
        # the render ctx picks up the re-stamped account from running.json
        statusline._JSON_CACHE.clear()
        ctx = statusline._gather(self.payload, self.cfg)
        self.assertEqual(ctx["account"], new_email)


# --------------------------------------------------------------------------- timing

class MainReturnsFastTest(LedgerCase):
    """3.24 T9: main prints and returns; no slow path runs in the printing process."""

    def test_main_runs_no_slow_path(self):
        import contextlib
        import io
        from unittest import mock
        from pa import accounts, db, liveness, notify, summary as summary_mod, usage_api

        conn = db.connect()                            # a ledger exists: the repair is due
        db.init_schema(conn)
        db.close(conn)
        write_json(paths.summary_path(), {"schema": 1, "sessions": {}})
        statusline.sample(self.payload, self.cfg)      # `first`: the next one is a change
        self.payload["rate_limits"]["five_hour"]["used_percentage"] = 21
        os.remove(statusline._sampler_path("tick"))
        os.remove(paths.state_path("session_rebuild", "%s.stamp" % self.sid))  # repair due again
        spawned, called = [], []
        notify.set_spawner(lambda cmd, env: spawned.append(cmd))

        def fail(name):
            return lambda *a, **k: called.append(name)

        with mock.patch.object(statusline, "read_payload", return_value=self.payload), \
                mock.patch.object(statusline, "_on_change", fail("_on_change")), \
                mock.patch.object(statusline, "_repair_session", fail("_repair_session")), \
                mock.patch.object(summary_mod, "rebuild", fail("rebuild")), \
                mock.patch.object(usage_api, "poll", fail("poll")), \
                mock.patch.object(liveness, "sweep_if_due", fail("sweep")), \
                mock.patch.object(accounts, "refresh_account", fail("refresh_account")), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            statusline._JSON_CACHE.clear()
            self.assertEqual(statusline.main([]), 0)
        self.assertTrue(out.getvalue().strip())
        self.assertEqual(called, [])
        self.assertEqual(spawned, [statusline.background_command()[0]])
        with open(statusline._sampler_path("queue.jsonl"), encoding="utf-8") as fh:
            job = json.loads(fh.read().splitlines()[-1])
        self.assertEqual(job["sid"], self.sid)
        self.assertTrue(job["repair"])
        self.assertEqual(job["cur"]["windows"]["five_hour"]["pct"], 21.0)

    def test_held_lock_spawns_nothing(self):
        from pa import notify, summary as summary_mod

        spawned = []
        notify.set_spawner(lambda cmd, env: spawned.append(cmd))
        lock = statusline._sampler_path("child.lock")
        os.makedirs(os.path.dirname(lock), exist_ok=True)
        summary_mod._write_lock(lock, "background")    # this live pid holds it
        self.assertFalse(statusline.request_background())
        self.assertEqual(spawned, [])
        os.remove(lock)
        self.assertTrue(statusline.request_background())
        self.assertEqual(len(spawned), 1)


class TimingTest(LedgerCase):

    def test_render_under_20ms(self):
        cfg = config.defaults()
        statusline.render(self.payload, cfg)           # warm the caches
        best = min(self._time_render(cfg) for _ in range(5))
        sys.stderr.write("\n  render(): %.2f ms (best of 5)\n" % best)
        self.assertLess(best, 20.0, "render() took %.2f ms" % best)

    def _time_render(self, cfg):
        start = time.perf_counter()
        statusline.render(self.payload, cfg)
        return (time.perf_counter() - start) * 1000.0


class EntryPointTest(LedgerCase):

    def test_entry_point_prints_and_exits_zero(self):
        env = dict(os.environ)
        env["PA_LEDGER_DIR"] = self.ledger
        with open(FIXTURE, "rb") as handle:
            raw = handle.read()
        start = time.perf_counter()
        proc = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", os.path.join(ROOT, "pa_statusline.py")],
            input=raw, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=ROOT)
        elapsed = (time.perf_counter() - start) * 1000.0
        sys.stderr.write("\n  pa_statusline.py: %.0f ms wall\n" % elapsed)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        out = proc.stdout.decode("utf-8", "replace")
        self.assertNotIn("\r", out)                    # LF only
        lines = [l for l in out.split("\n") if l]
        self.assertGreaterEqual(len(lines), 2)
        # model line may not be lines[0] if the entry point's cwd is a governed project
        joined = "\n".join(lines)
        self.assertIn(ESC, joined)                     # ANSI colours somewhere
        self.assertIn("Fable 5.1", joined)
        self.assertTrue(os.path.exists(paths.spool_path(self.sid)))

    def test_broken_stdin_still_prints_and_exits_zero(self):
        env = dict(os.environ)
        env["PA_LEDGER_DIR"] = self.ledger
        proc = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", os.path.join(ROOT, "pa_statusline.py")],
            input=b"not json at all", stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=env, cwd=ROOT)
        self.assertEqual(proc.returncode, 0)
        self.assertTrue(proc.stdout.decode("utf-8", "replace").strip() != "")


if __name__ == "__main__":
    unittest.main()


class SevenDayRateShrinkTest(SevenDayRateTest):
    """Too wide, the 7d rate piece gives up its figures one by one; the 7d segment itself
    is never dropped for them (the developer lost the 7d segment on 2026-09-20)."""

    def _first(self, max_width, seven_day="all"):
        cfg = {"statusline": {"colors": False, "max_width": max_width, "seven_day": seven_day}}
        return self.lines(cfg)[0]

    def test_seven_day_has_no_parenthetical(self):
        """T1.c1: the 7d parenthetical is removed from line 1; pace is on the Pace line."""
        self._set_seven_day(45, 4.8)
        full = self._first(400)
        self.assertIn("7d 45%", full)
        self.assertNotIn("(pace", full)


# --------------------------------------------------------------------------- T1.c3: Pace line colours

class PaceLineColorTest(LedgerCase):
    """T10.c1: Pace line per-piece colouring: the multiplier and the used number share the
    pace tier (GREEN/YELLOW/RED, T1.c4); the left number is its own tier by pace_left_green
    /pace_left_yellow. Suffixes stay DIM."""

    def _set_seven_day(self, pct, elapsed_days):
        now = time.time()
        duration = statusline.DEFAULT_WINDOW_S
        elapsed = elapsed_days * 86400.0
        self.payload["rate_limits"] = {
            "seven_day": {"used_percentage": pct, "resets_at": now + (duration - elapsed)}}

    def _pace_line(self, **kw):
        self._set_seven_day(kw.get("pct", 45), kw.get("elapsed", 4.8))
        cfg = config.defaults()
        for k, v in kw.items():
            if k.startswith("pace_"):
                cfg["statusline"][k] = v
        colored = statusline.render(self.payload, cfg)
        for line in colored.split("\n"):
            if "Pace:" in line:
                return line
        return ""

    def test_multiplier_green_below_yellow(self):
        """T1.c4: the leading pace multiplier is GREEN under pace_yellow (was LIGHT_BLUE, T10.c1)."""
        line = self._pace_line(pct=45, elapsed=4.8)  # pace 0.7x, under 1.25
        self.assertIn(statusline.GREEN + "0.7x", line)

    def test_used_number_colored_pace_zone_dim_suffix(self):
        """T10.c1: the used number shares the multiplier's pace-zone colour, '/day used' DIM."""
        line = self._pace_line(pct=45, elapsed=4.8)  # pace 0.7x, GREEN; 45% / 5 days begun
        self.assertIn(statusline.GREEN + "9%", line)
        self.assertIn(statusline.DIM + "/day used", line)

    def _used_plain(self, pct, elapsed_s):
        """T21.1.1.1: the Pace line at a fixed now, ANSI stripped."""
        import re
        now = 1_800_000_000.0
        self.payload["rate_limits"] = {"seven_day": {
            "used_percentage": pct,
            "resets_at": now + (statusline.DEFAULT_WINDOW_S - elapsed_s)}}
        cfg = config.defaults()
        line = statusline._line_pace(self.payload, statusline._gather(self.payload, cfg), cfg,
                                     statusline.sl_config(cfg), now)
        return re.sub(r"\x1b\[[0-9;]*m", "", line)

    def test_left_number_colored_green_high(self):
        """T10.c1: left number at or above pace_left_green is GREEN."""
        line = self._pace_line(pct=10, elapsed=2.0)  # 90% left over 5 days -> 18%/day, >= 14
        self.assertIn(statusline.GREEN + "18%", line)
        self.assertIn("/day left", line)

    def test_left_number_colored_yellow_mid(self):
        """T10.c1: left number between pace_left_yellow and pace_left_green is YELLOW."""
        line = self._pace_line(pct=45, elapsed=2.5)  # left ~12.2%/day, between 10 and 14
        self.assertIn(statusline.YELLOW + "12%", line)

    def test_left_number_colored_red_low(self):
        """T10.c1: left number below pace_left_yellow is RED."""
        line = self._pace_line(pct=90, elapsed=5.0)  # left 5%/day, below 10
        self.assertIn(statusline.RED + "5%", line)

    def test_left_thresholds_configurable_move_color(self):
        """T10.c1: custom pace_left thresholds move the left number's colour."""
        line = self._pace_line(pct=45, elapsed=2.5,
                               pace_left_green=12, pace_left_yellow=8)  # left ~12.2%/day, now >= green
        self.assertIn(statusline.GREEN + "12%", line)


class PerDayRealBoundaryTest(unittest.TestCase):
    """T21.1.1.1.1: used = pct / max(1 day, now - real start); left = remaining /
    max(1 day, time to reset); start = drop-aware summary start else resets - 7d."""

    NOW = 1_800_000_000.0
    WEEK = 7 * 86400

    def _plain(self, pct, resets, now, ctx=None):
        import re
        payload = {"rate_limits": {"seven_day": {"used_percentage": pct, "resets_at": resets}}}
        cfg = config.defaults()
        line = statusline._line_pace(payload, ctx, cfg, statusline.sl_config(cfg), now)
        return re.sub(r"\x1b\[[0-9;]*m", "", line)

    def _at(self, pct, elapsed_s):
        return self._plain(pct, self.NOW + self.WEEK - elapsed_s, self.NOW)

    def test_a_three_hours(self):
        line = self._at(3, 3 * 3600)
        # was 1.7x (raw-elapsed pace basis); T26: one-day accrual floor
        for text in ("0.2x", "3%/day used", "14%/day left"):
            self.assertIn(text, line)

    def test_b_three_and_half_days(self):
        line = self._at(40, 3.5 * 86400)
        for text in ("0.8x", "11%/day used", "17%/day left"):
            self.assertIn(text, line)

    def test_c_exactly_one_day(self):
        line = self._at(12, 86400)
        for text in ("12%/day used", "15%/day left"):
            self.assertIn(text, line)

    def test_d_continuity_past_one_day(self):
        self.assertIn("12%/day used", self._at(12.5, 86400 + 3600))

    def test_e_exactly_two_days(self):
        line = self._at(20, 2 * 86400)
        for text in ("10%/day used", "16%/day left"):
            self.assertIn(text, line)

    def test_f_no_calendar_midnight_effect(self):
        import calendar
        start = calendar.timegm((2026, 9, 20, 14, 30, 0))       # 14:30 UTC
        resets = start + self.WEEK
        for now in (start + 33 * 3600, start + 34 * 3600):       # 23:30, 00:30 next day
            self.assertIn("13%/day used", self._plain(18, resets, now))

    def _ctx(self, resets_at, started_at):
        return {"account": "a@x", "summary": {"accounts": {"a@x": {"windows": {
            "seven_day": {"resets_at": resets_at, "started_at": started_at}}}}}}

    def test_g_drop_reset_start(self):
        resets = self.NOW + 3 * 86400
        line = self._plain(2, resets, self.NOW, self._ctx(resets + 30, self.NOW - 5 * 3600))
        # was 0.3x (raw-elapsed pace basis); T26: one-day accrual floor
        for text in ("0.1x", "2%/day used", "33%/day left"):
            self.assertIn(text, line)
        line = self._plain(2, resets, self.NOW,
                           self._ctx(resets + 2 * 86400, self.NOW - 5 * 3600))
        self.assertIn("0.0x", line)                              # nominal start

    def test_h_past_reset(self):
        line = self._plain(50, self.NOW - 60, self.NOW)
        self.assertNotIn("/day used", line)
        self.assertNotIn("/day left", line)

    def _colored(self, pct, resets, now, ctx=None):
        payload = {"rate_limits": {"seven_day": {"used_percentage": pct, "resets_at": resets}}}
        cfg = config.defaults()
        return statusline._line_pace(payload, ctx, cfg, statusline.sl_config(cfg), now)

    def test_i_live_moment_t26(self):
        """T26: the live report; was RED 2.1x beside a GREEN-worthy 6%/day used."""
        resets, now = 1791079200, 1790492062
        ctx = self._ctx(1791079200, 1790474400)
        line = self._plain(6, resets, now, ctx)
        for text in ("0.4x", "6%/day used", "14%/day left"):
            self.assertIn(text, line)
        colored = self._colored(6, resets, now, ctx)
        self.assertIn(statusline.GREEN + "0.4x", colored)
        self.assertIn(statusline.GREEN + "6%", colored)

    def test_j_pace_and_used_colour_share_base(self):
        """T26: pace and /day used share one base, so they agree in colour and value."""
        import re
        esc = r"\x1b\[[0-9;]*m"
        pace_re = re.compile("(%s)(\\d+\\.\\d)x" % esc)
        used_re = re.compile("(%s)(\\d+)%%(?:%s)*/day used" % (esc, esc))
        seen = 0
        for days in (0.1, 0.2, 0.5, 0.9, 1, 1.5, 3, 6.5):
            for pct in (2, 6, 12, 30, 60):
                colored = self._colored(pct, self.NOW + self.WEEK - days * 86400, self.NOW)
                p, u = pace_re.search(colored), used_re.search(colored)
                if not (p and u):
                    continue
                seen += 1
                self.assertEqual(p.group(1), u.group(1), (days, pct))
                pace, used = float(p.group(2)), int(u.group(2))
                self.assertLessEqual(abs(pace * 100 / 7 - used), 0.051 * 100 / 7 + 0.5,
                                     (days, pct))
        self.assertGreater(seen, 0)


    def _paid_ctx(self, resets, **seven):
        seven.update({"resets_at": resets, "started_at": self.NOW - 3 * 86400,
                      "cost_saved_measured": 100.0})
        return {"account": "a@x", "summary": {"accounts": {"a@x": {"windows": {
            "seven_day": seven}}}}}

    def test_k_paid_on_ledger_basis(self):
        """fix-8: paid reads ledger_cost_in_window, not the harness cost_in_window."""
        resets = self.NOW + 4 * 86400
        line = self._plain(40, resets, self.NOW, self._paid_ctx(
            resets, cost_in_window=100.0, ledger_cost_in_window=50.0))
        for text in ("67% fewer", "lasts 3.0x longer"):
            self.assertIn(text, line)
        self.assertNotIn("50% fewer", line)

    def test_l_paid_falls_back_to_cost_in_window(self):
        """fix-8: old summary data without ledger_cost_in_window renders the old figures."""
        resets = self.NOW + 4 * 86400
        line = self._plain(40, resets, self.NOW, self._paid_ctx(resets, cost_in_window=100.0))
        for text in ("50% fewer", "lasts 2.0x longer"):
            self.assertIn(text, line)


class SessionTotalLabelTest(LedgerCase):
    """T1.c7: dollars on the session line are behind show.dollars (default off)."""

    def test_dollars_hidden_by_default(self):
        """Session line: dollars off by default."""
        write_json(paths.summary_path(), {
            "schema": 1,
            "accounts": {"dev@example.com": {"label": "win-main", "windows": {}}},
            "sessions": {self.sid: {"account": "dev@example.com", "saved_measured": 9.1}}})
        session = [l for l in self.lines() if "Session:" in l]
        if session:
            self.assertNotIn("$11.70", session[0])

# --------------------------------------------------------------------------- T10: pace colors

class PaceColorTest(unittest.TestCase):
    """T1.c4: pace colors: green <= pace_yellow (1.25), yellow <= pace_red (1.75), red above."""

    def _color(self, pace, **over):
        cfg = config.defaults()
        cfg["statusline"].update(over)
        return statusline._pace_color(pace, statusline.sl_config(cfg))

    def test_pace_green_at_one(self):
        self.assertEqual(self._color(1.0), statusline.GREEN)

    def test_pace_yellow_between_thresholds(self):
        self.assertEqual(self._color(1.4), statusline.YELLOW)

    def test_pace_red_above_threshold(self):
        self.assertEqual(self._color(2.0), statusline.RED)

    def test_pace_thresholds_configurable(self):
        self.assertEqual(self._color(1.0, pace_yellow=0.8, pace_red=0.9), statusline.RED)


class EffortColorTest(LedgerCase):
    """T1.c4: EFFORT_COLORS render through line 1's effort segment."""

    def test_effort_segment_colored_per_level(self):
        cfg = config.defaults()
        self.assertEqual(statusline.EFFORT_COLORS, {
            "max": statusline.MAGENTA, "xhigh": statusline.BRIGHT_MAGENTA,
            "high": statusline.CYAN, "medium": statusline.DIM, "low": statusline.DIM})
        self.assertEqual(statusline.BRIGHT_MAGENTA, "[0;95m")
        for level, color in statusline.EFFORT_COLORS.items():
            self.payload["effort"]["level"] = level
            first = self.render(cfg).split("\n")[0]
            self.assertIn(color + level, first)


# --------------------------------------------------------------------------- T10: line 3 format

class Line3FormatTest(LedgerCase):
    """T1.c7: Session/Project lines with windowed pairs, weeks and discount/multiplier."""

    def summary(self, project=None, **extra):
        account = {"label": "win-main", "windows": {
            "five_hour": {"pct_saved": 21.0, "fit_quality": "ok", "pct_per_dollar": 0.0855},
            "seven_day": {"pct_saved": 6.0, "fit_quality": "ok", "pct_per_dollar": 0.0855,
                          "started_at": "2026-09-14T00:00:00Z"},
        }}
        doc = {
            "schema": 1,
            "accounts": {"dev@example.com": account},
            "sessions": {self.sid: {"account": "dev@example.com", "saved_measured": 9.1,
                                    "windows": {
                                        "five_hour": {"cost_used": 11.70, "net_saved": 9.1},
                                        "seven_day": {"cost_used": 11.70, "net_saved": 9.1}}}},
        }
        if project is not None:
            doc["projects"] = {statusline._project_key(self.project): project}
        doc.update(extra)
        write_json(paths.summary_path(), doc)
        return doc

    def test_session_label_format(self):
        """T1.c7: Session line with discount/multiplier, no dollars."""
        self.summary()
        session_line = [l for l in self.lines() if "Session:" in l][0]
        self.assertIn("Session:", session_line)
        self.assertNotIn("$11.70", session_line)      # dollars off by default
        self.assertIn("fewer", session_line)

    def test_project_label_format(self):
        """T1.c7: Project line uses x/y of Xh schema with windows data."""
        self.summary(project={"label": "demo",
                              "windows": {"five_hour": {"cost_used": 5.0, "net_saved": 3.0},
                                          "seven_day": {"cost_used": 20.0, "net_saved": 15.0}},
                              "lifetime": {"cost_used": 50.0, "cost_saved_measured": 120.0}})
        project_line = [l for l in self.lines() if "Project:" in l][0]
        self.assertIn("Project:", project_line)
        self.assertIn("of 5h", project_line)

    def test_project_with_savings_pct(self):
        """T1.c7: project x/y of Xh where x = cost and y = net_saved through fit."""
        doc = {"schema": 1,
               "accounts": {"dev@example.com": {"label": "win-main", "windows": {
                   "five_hour": {"pct_saved": 21.0, "fit_quality": "ok",
                                 "pct_per_dollar": 0.05},
                   "seven_day": {"pct_saved": 6.0, "fit_quality": "ok",
                                 "pct_per_dollar": 0.02}}}},
               "sessions": {self.sid: {"account": "dev@example.com", "saved_measured": 9.1}},
               "projects": {statusline._project_key(self.project): {
                   "label": "demo",
                   "windows": {"five_hour": {"cost_used": 1.0, "net_saved": 1.0},
                               "seven_day": {"cost_used": 5.0, "net_saved": 3.0}},
                   "lifetime": {"cost_used": 50.0, "cost_saved_measured": 10.0}}}}
        write_json(paths.summary_path(), doc)
        project_line = [l for l in self.lines() if "Project:" in l][0]
        # 5h: x = $1 * 0.05 * 100 = 5%, y = $1 * 0.05 * 100 = 5%
        # 7d: x = $5 * 0.02 * 100 = 10%, y = $3 * 0.02 * 100 = 6%
        self.assertIn("5%/5% of 5h", project_line)
        self.assertIn("10%/6% of 7d", project_line)

    def test_project_savings_dash_without_fit(self):
        """T1.c7: 5h window skipped when fit is none; 7d shown through its fit."""
        doc = {"schema": 1,
               "accounts": {"dev@example.com": {"label": "win-main", "windows": {
                   "five_hour": {"pct_saved": None, "fit_quality": "none"},
                   "seven_day": {"pct_saved": 6.0, "fit_quality": "ok",
                                 "pct_per_dollar": 0.02}}}},
               "sessions": {self.sid: {"account": "dev@example.com", "saved_measured": 0.0}},
               "projects": {statusline._project_key(self.project): {
                   "label": "demo",
                   "windows": {"five_hour": {"cost_used": 1.0, "net_saved": 1.0},
                               "seven_day": {"cost_used": 5.0, "net_saved": 3.0}},
                   "lifetime": {"cost_used": 50.0, "cost_saved_measured": 10.0}}}}
        write_json(paths.summary_path(), doc)
        project_line = [l for l in self.lines() if "Project:" in l][0]
        # 5h has no fit: window skipped entirely; 7d shown
        self.assertNotIn("of 5h", project_line)
        self.assertIn("of 7d", project_line)

    def test_session_usage_pct_through_fit(self):
        """T1.c7: session x/y of Xh from per-window cost_used/net_saved through the fit."""
        doc = {"schema": 1,
               "accounts": {"dev@example.com": {"label": "win-main", "windows": {
                   "five_hour": {"pct_saved": 21.0, "fit_quality": "ok",
                                 "pct_per_dollar": 0.05},
                   "seven_day": {"pct_saved": 6.0, "fit_quality": "ok",
                                 "pct_per_dollar": 0.02}}}},
               "sessions": {self.sid: {"account": "dev@example.com", "saved_measured": 4.0,
                                       "windows": {
                                           "five_hour": {"cost_used": 11.70, "net_saved": 4.0},
                                           "seven_day": {"cost_used": 11.70, "net_saved": 4.0}}}}}
        write_json(paths.summary_path(), doc)
        session_line = [l for l in self.lines() if "Session:" in l][0]
        # 5h: x = $11.70 * 0.05 * 100 = 58%, y = $4 * 0.05 * 100 = 20%
        # 7d: x = $11.70 * 0.02 * 100 = 23%, y = $4 * 0.02 * 100 = 8%
        self.assertIn("58%/20% of 5h", session_line)
        self.assertIn("23%/8% of 7d", session_line)


# --------------------------------------------------------------------------- T10: multi-account project line

class MultiAccountProjectLineTest(LedgerCase):
    """T10: Project line with two accounts on one project."""

    def _summary_two_accounts(self):
        """summary.json with two accounts on one project, by_account slices."""
        acct_a_slice = {
            "cost_in_window": {"five_hour": {"opus": 6.0}, "seven_day": {"opus": 6.0}},
            "pct_used": {"five_hour": 25.7, "seven_day": 12.9},
            "pct_est": {"five_hour": 25.7, "seven_day": 12.9},
            "cost_saved_measured": {"five_hour": 2.0, "seven_day": 2.0},
            "lifetime": {"cost_used": 50.0, "cost_saved_measured": 10.0},
            "period": {"start": "2026-09-01", "cost_used": 20.0, "cost_saved_measured": 5.0},
            "windows": {"five_hour": {"cost_used": 6.0, "net_saved": 2.0},
                        "seven_day": {"cost_used": 6.0, "net_saved": 2.0}},
        }
        acct_b_slice = {
            "cost_in_window": {"five_hour": {"sonnet": 1.0}, "seven_day": {"sonnet": 1.0}},
            "pct_used": {"five_hour": 4.3, "seven_day": 2.1},
            "pct_est": {"five_hour": 4.3, "seven_day": 2.1},
            "cost_saved_measured": {"five_hour": 0.5, "seven_day": 0.5},
            "lifetime": {"cost_used": 10.0, "cost_saved_measured": 3.0},
            "period": {"start": "2026-09-01", "cost_used": 5.0, "cost_saved_measured": 1.0},
            "windows": {"five_hour": {"cost_used": 1.0, "net_saved": 0.5},
                        "seven_day": {"cost_used": 1.0, "net_saved": 0.5}},
        }
        project = {
            "label": "demo",
            "by_account": {"dev@example.com": acct_a_slice, "other@example.com": acct_b_slice},
            "cost_in_window": {"five_hour": {"opus": 6.0, "sonnet": 1.0},
                               "seven_day": {"opus": 6.0, "sonnet": 1.0}},
            "pct_used": {"five_hour": 25.7, "seven_day": 12.9},
            "pct_est": {"five_hour": 25.7, "seven_day": 12.9},
            "cost_saved_measured": {"five_hour": 2.5, "seven_day": 2.5},
            "lifetime": {"cost_used": 60.0, "cost_saved_measured": 13.0},
            "period": {"start": "2026-09-01", "cost_used": 25.0, "cost_saved_measured": 6.0},
            "windows": {"five_hour": {"cost_used": 7.0, "net_saved": 2.5},
                        "seven_day": {"cost_used": 7.0, "net_saved": 2.5}},
        }
        doc = {"schema": 1,
               "accounts": {"dev@example.com": {"label": "win-main", "windows": {
                   "five_hour": {"pct_saved": 21.0, "fit_quality": "ok", "pct_per_dollar": 0.05},
                   "seven_day": {"pct_saved": 6.0, "fit_quality": "ok", "pct_per_dollar": 0.02}}}},
               "sessions": {self.sid: {"account": "dev@example.com", "saved_measured": 0.0}},
               "projects": {statusline._project_key(self.project): project}}
        write_json(paths.summary_path(), doc)

    def test_usage_from_current_account(self):
        """T10: x is this account's apportioned share, not the all-accounts total."""
        self._summary_two_accounts()
        project_line = [l for l in self.lines() if "Project:" in l][0]
        # dev@example.com's pct_used for five_hour is 25.7 -> rounds to 26%
        self.assertIn("26%/", project_line)

    def test_savings_from_this_account(self):
        """fix-7: y is this account's own cost_saved_measured through its fit, not the pooled net_saved."""
        self._summary_two_accounts()
        project_line = [l for l in self.lines() if "Project:" in l][0]
        # A's own saved: 5h 2.0*0.05*100 = 10%, 7d 2.0*0.02*100 = 4%
        self.assertIn("26%/10% of 5h", project_line)
        self.assertIn("13%/4% of 7d", project_line)
        # pooled windows.net_saved (2.5) would read 12% of 5h and 5% of 7d
        self.assertNotIn("/12% of 5h", project_line)
        self.assertNotIn("/5% of 7d", project_line)
        self.assertIn("· 2 accounts", project_line)

    def test_multi_account_marker(self):
        """T10: 2 accounts marker appears when by_account has two entries; 3.32.9: one separator before it."""
        self._summary_two_accounts()
        project_line = [l for l in self.lines() if "Project:" in l][0]
        self.assertIn("· 2 accounts", project_line)
        self.assertNotIn("· · ", project_line)

    def test_marker_absent_for_single_account(self):
        """T10: no accounts marker for a single-account project."""
        project = {
            "label": "demo",
            "by_account": {"dev@example.com": {
                "pct_used": {"five_hour": 20.0, "seven_day": 10.0},
            }},
            "windows": {"five_hour": {"cost_used": 5.0, "net_saved": 3.0},
                        "seven_day": {"cost_used": 20.0, "net_saved": 15.0}},
            "lifetime": {"cost_used": 50.0, "cost_saved_measured": 120.0},
        }
        doc = {"schema": 1,
               "accounts": {"dev@example.com": {"label": "win-main", "windows": {
                   "five_hour": {"pct_saved": 21.0, "fit_quality": "ok", "pct_per_dollar": 0.05},
                   "seven_day": {"pct_saved": 6.0, "fit_quality": "ok", "pct_per_dollar": 0.02}}}},
               "sessions": {self.sid: {"account": "dev@example.com", "saved_measured": 0.0}},
               "projects": {statusline._project_key(self.project): project}}
        write_json(paths.summary_path(), doc)
        project_line = [l for l in self.lines() if "Project:" in l][0]
        self.assertNotIn("accounts", project_line)

    def test_usage_omitted_when_no_slice(self):
        """T10: when the current account has no by_account slice, no crash and no usage
        segment (another account's share is not this account's)."""
        project = {
            "label": "demo",
            "by_account": {"other@example.com": {
                "pct_used": {"five_hour": 20.0, "seven_day": 10.0},
            }},
            "windows": {"five_hour": {"cost_used": 5.0, "net_saved": 3.0},
                        "seven_day": {"cost_used": 20.0, "net_saved": 15.0}},
            "lifetime": {"cost_used": 50.0, "cost_saved_measured": 120.0},
        }
        doc = {"schema": 1,
               "accounts": {"dev@example.com": {"label": "win-main", "windows": {
                   "five_hour": {"pct_saved": 21.0, "fit_quality": "ok", "pct_per_dollar": 0.05},
                   "seven_day": {"pct_saved": 6.0, "fit_quality": "ok", "pct_per_dollar": 0.02}}}},
               "sessions": {self.sid: {"account": "dev@example.com", "saved_measured": 0.0}},
               "projects": {statusline._project_key(self.project): project}}
        write_json(paths.summary_path(), doc)
        # no crash; the project line may still appear with savings
        project_lines = [l for l in self.lines() if "Project:" in l]
        if project_lines:
            # was assertIn(DASH): it held only while the line lacked its "Project:" label (fix-9)
            self.assertNotIn("of 5h", project_lines[0])


# --------------------------------------------------------------------------- T10: line 4 format

class Line4FormatTest(LedgerCase):
    """T1.c7: Account line uses x/y schema, weeks, and discount/multiplier."""

    def summary(self, **kw):
        account = {"label": "win-main", "windows": {
            "five_hour": {"pct_saved": 21.0, "pct_last": 19.0, "fit_quality": "ok",
                          "pct_per_dollar": 0.0855},
            "seven_day": {"pct_saved": 6.0, "pct_last": 1.0, "fit_quality": "ok",
                          "pct_per_dollar": 0.0855},
        }}
        if "period_cost_used" in kw:
            account["period"] = {"cost_used": kw.pop("period_cost_used")}
        if "lifetime" in kw:
            account["lifetime"] = kw.pop("lifetime")
        doc = {"schema": 1, "accounts": {"dev@example.com": account},
               "sessions": {self.sid: {"account": "dev@example.com", "saved_measured": 0.0}}}
        doc.update(kw)
        write_json(paths.summary_path(), doc)

    def test_account_label(self):
        self.summary()
        acct = [l for l in self.lines() if "Account:" in l][0]
        self.assertIn("Account:", acct)

    def test_savings_light_blue_in_y(self):
        """T1.c4: y (savings pct) is LIGHT_BLUE (was GREEN, T1.c1)."""
        self.summary()
        colored = statusline.render(self.payload, config.defaults())
        # ok quality -> y = "~21%" -> LIGHT_BLUE via _xy_seg
        self.assertIn(statusline.LIGHT_BLUE + "/~21%", colored)

    def test_lifetime_label_value_split(self):
        self.summary(lifetime={"cost_saved_measured": 612.0, "cost_used": 900.0, "ratio": 0.68,
                               "weeks_used": 2.0, "weeks_saved": 1.5})
        colored = statusline.render(self.payload, config.defaults())
        # "lifetime" dim
        self.assertIn(statusline.DIM + "lifetime", colored)
        # weeks: saved in LIGHT_BLUE after the slash (not dollars)
        self.assertIn("w", colored)
        self.assertNotIn("$612", colored)


# --------------------------------------------------------------------------- T10: show dict

# --------------------------------------------------------------------------- T10: task block

class TaskBlockTest(LedgerCase):
    """T10: the expanded task block after line 5."""

    PLAN_SIX = """# Phase 36 — levers-off        (implements GENERATION_PLAN.md phase 4.2)
Milestone: the levers are off — verified by: python -m unittest discover tests

## Tasks
- T1 | done    | expert-fable | coder: opus46 | effort: high | title: first lever | files: a.py
- T2 | done    | expert-fable | coder: none   | effort: high | title: second lever | files: b.py
- T3 | next    | expert-fable | coder: opus46 | effort: high | title: recipe rung | files: c.py
- T4 | queued  | expert-fable | coder: none   | effort: high | title: overnight bake | files: d.py
- T5 | queued  | expert-fable | coder: opus46 | effort: high | title: final test | files: e.py
- T6 | queued  | expert-fable | coder: none   | effort: high | title: ship it | files: f.py

## Changes
- 2026-09-12 planner: plan approved
"""

    def test_task_block_shows_three_tasks(self):
        """T10.c1: the active task first, then the open tasks in plan order."""
        self.make_project(plan=self.PLAN_SIX,
                          status={"task": "T3", "started": "2026-09-12T20:58:00Z"})
        lines = self.lines()
        task_lines = [l for l in lines if l.strip() and l.strip()[0] == "T"]
        self.assertEqual(len(task_lines), 3)    # T3, T4, T5 (T2 is done: dropped)
        t3_line = [l for l in task_lines if "T3" in l]
        self.assertTrue(t3_line)
        self.assertIn(statusline.GLYPH_RUNNING, t3_line[0])
        self.assertIn("recipe rung", t3_line[0])

    def test_task_block_skips_superseded_tasks(self):
        """3.32.18: superseded tasks are not work left: the rows after the active task skip them as done ones (bfm: a
        replan's superseded T3 and T9 sat above the new work and filled two of the three rows)."""
        plan = self.PLAN_SIX.replace("- T4 | queued ", "- T4 | superseded").replace("- T5 | queued ", "- T5 | superseded")
        self.make_project(plan=plan, status={"task": "T3", "started": "2026-09-12T20:58:00Z"})
        task_lines = [l for l in self.lines() if l.strip() and l.strip()[0] == "T"]
        self.assertEqual([l.split()[0] for l in task_lines], ["T3", "T6"])

    def test_task_block_glyphs(self):
        self.make_project(plan=self.PLAN_SIX,
                          status={"task": "T3", "started": "2026-09-12T20:58:00Z"})
        lines = self.lines()
        task_lines = [l for l in lines if l.strip() and l.strip()[0] == "T"]
        t3 = [l for l in task_lines if "T3" in l][0]
        t4 = [l for l in task_lines if "T4" in l][0]
        self.assertIn(statusline.GLYPH_RUNNING, t3)
        self.assertIn(statusline.GLYPH_QUEUED, t4)

    def test_task_block_children_hidden_by_default(self):
        """T10.c1: helper lines hidden by default (task_helpers off)."""
        self.make_project(plan=self.PLAN_SIX,
                          status={"task": "T3", "run_id": "expert-1",
                                  "started": "2026-09-12T20:58:00Z"})
        write_json(paths.running_path(), {"schema": 1, "sessions": {self.sid: {
            "account": "dev@example.com", "expert": "expert-1",
            "agents": {"expert-1": {"agent_type": "expert-fable", "ctx": 100000},
                       "coder-1": {"agent_type": "coder-opus46",
                                   "started": "2026-09-12T21:00:00Z"}}}}})
        lines = self.lines()
        joined = "\n".join(lines)
        # 3.24 T13s: no agent line under the task (the mod's bands show agents), and helper lines stay hidden
        self.assertNotIn("expert-fable", joined)
        self.assertNotIn("coder-opus46", joined)

    def test_owner_session_shows_task_block(self):
        """T28.c4: the owner session keeps the task block."""
        self.make_project(plan=self.PLAN_SIX, status={
            "task": "T3", "phase": "36", "router_session": self.sid,
            "started": "2026-09-12T20:58:00Z"})
        joined = self.render()
        self.assertIn("recipe rung", joined)
        self.assertNotIn("runs in another session", joined)

    def _loop(self, owner, age_s, holds=()):
        write_json(os.path.join(self.project, ".run", "mod", "loop.json"), {
            "v": 1, "ownerSid": owner, "heartbeatAt": (time.time() - age_s) * 1000,
            "state": "running", "holds": list(holds)})

    def test_loop_owner_window_unchanged(self):
        """3.32.22 (GitHub #17): the loop owner's own window shows the running task as before."""
        self.make_project(plan=self.PLAN_SIX, status={"task": "T3", "phase": "36",
                                                      "started": "2026-09-12T20:58:00Z"})
        self._loop(self.sid, 5)
        joined = self.render()
        self.assertIn("recipe rung", joined)
        self.assertNotIn("conversation only", joined)

    def test_other_window_shows_no_conversation_only_line(self):
        """3.33.2 (GitHub #22): no conversation-only line: another session's fresh heartbeat changes nothing here
        (the mod refuses a second window in its chat)."""
        self.make_project(plan=self.PLAN_SIX, status={"task": "T3", "phase": "36",
                                                      "started": "2026-09-12T20:58:00Z"})
        self._loop("28319876-aaaa-bbbb", 10, ["talk", "stopped"])
        joined = self.render()
        self.assertIn("recipe rung", joined)
        self.assertNotIn("conversation only", joined)

    def test_running_task_shows_its_background_shells(self):
        """3.28.1 T15: the mod's shells.json: a line per expert or coder shell under the
        running task, a spinner frame and the elapsed time; a dead one ✗ with its exit."""
        self.make_project(plan=self.PLAN_SIX, status={
            "task": "T3", "phase": "36", "started": "2026-09-12T20:58:00Z"})
        at = (time.time() - 545) * 1000
        write_json(os.path.join(self.project, ".run", "mod", self.sid, "shells.json"), {
            "C1": [{"id": "b1", "name": "bake_rest.sh", "at": at, "type": "pa-coder"},
                   {"id": "b2", "name": "make", "at": at, "type": "pa-coder", "exit": 2}],
            "R1": [{"id": "b3", "name": "x.sh", "at": at, "type": "retriever-code"}]})
        lines = self.lines()
        shells = [ln for ln in lines if " shell " in ln]
        self.assertEqual(len(shells), 2, lines)
        self.assertIn(shells[0][2], statusline.SHELL_SPINNER)
        self.assertRegex(shells[0], r"shell bake_rest\.sh · running 9m 0[4-6]s · coder waiting$")
        self.assertEqual(shells[1], "  ✗ shell make · ended exit 2 · coder waiting")

    def test_a_shell_past_an_hour_reads_in_hours(self):
        """3.33.2: from an hour on the shell's time reads as the task row's (bfm: ``running 299m 26s``)."""
        self.make_project(plan=self.PLAN_SIX, status={
            "task": "T3", "phase": "36", "started": "2026-09-12T20:58:00Z"})
        at = (time.time() - (4 * 3600 + 59 * 60 + 26)) * 1000
        write_json(os.path.join(self.project, ".run", "mod", self.sid, "shells.json"), {
            "C1": [{"id": "b1", "name": "batch.sh", "at": at, "type": "pa-coder"}]})
        shells = [ln for ln in self.lines() if " shell " in ln]
        self.assertRegex(shells[0], r"shell batch\.sh · running 4h59m · coder waiting$")

    def test_a_red_shell_leaves_two_minutes_after_it_ended(self):
        """3.32.14: as the mod's band (3.32.11): a shell that ended badly stays red for 2 minutes after its end, then
        goes; one with no end time stays until its agent reports, as before (bfm: a red row 20 minutes on)."""
        self.make_project(plan=self.PLAN_SIX, status={
            "task": "T3", "phase": "36", "started": "2026-09-12T20:58:00Z"})
        now_ms = time.time() * 1000
        write_json(os.path.join(self.project, ".run", "mod", self.sid, "shells.json"), {
            "E1": [{"id": "b1", "name": "recent.sh", "at": now_ms - 300000, "type": "pa-expert", "exit": 2,
                    "ended": now_ms - 60000},
                   {"id": "b2", "name": "old.sh", "at": now_ms - 1500000, "type": "pa-expert", "exit": 2,
                    "ended": now_ms - 1200000},
                   {"id": "b3", "name": "noend.sh", "at": now_ms - 1500000, "type": "pa-expert", "exit": 1}]})
        shells = [ln for ln in self.lines() if " shell " in ln]
        self.assertEqual(shells, ["  ✗ shell recent.sh · ended exit 2 · expert waiting",
                                  "  ✗ shell noend.sh · ended exit 1 · expert waiting"])

    def test_an_external_coder_shell_shows_as_the_coder(self):
        """3.30: a `pa_ext.py run` shell (`external <label>`) is drawn as pa-coder with its model (facts file);
        3.30.3: its context in place of the waiting expert, an ended one's last."""
        self.make_project(plan=self.PLAN_SIX, status={
            "task": "T3", "phase": "36", "started": "2026-09-12T20:58:00Z"})
        at = (time.time() - 286) * 1000
        write_json(os.path.join(self.project, ".run", "mod", self.sid, "shells.json"), {
            "E1": [{"id": "b1", "name": "external T3.cG05", "at": at, "type": "pa-expert"},
                   {"id": "b2", "name": "external T3.cG06", "at": at, "type": "pa-expert", "exit": 1},
                   {"id": "b3", "name": "external T3.cG07", "at": at, "type": "pa-expert", "exit": 1}]})
        write_json(os.path.join(self.project, ".run", "mod", self.sid, "agents", "ext-T3.cG05.json"),
                   {"model": "MiniMax M3.1 Flash (free)", "type": "ext-coder", "line": "Created c0.c", "ctx": 48210})
        write_json(os.path.join(self.project, ".run", "mod", self.sid, "agents", "ext-T3.cG07.json"),
                   {"model": "MiniMax M3.1 Flash (free)", "type": "ext-coder", "ctx": 352000})
        lines = [ln for ln in self.lines() if "pa-coder" in ln]
        self.assertEqual(len(lines), 3, self.lines())
        self.assertRegex(lines[0], r"^  . pa-coder T3\.cG05 · MiniMax M3\.1 Flash \(free\) · running 4m 4[5-7]s · "
                                   r"48k tokens$")
        self.assertEqual(lines[1], "  ✗ pa-coder T3.cG06 · ended exit 1")   # no facts: no model, no context
        self.assertEqual(lines[2], "  ✗ pa-coder T3.cG07 · MiniMax M3.1 Flash (free) · ended exit 1 · 352k tokens")
        self.assertFalse(any(" shell " in ln for ln in self.lines()))
        self.assertFalse(any("waiting" in ln for ln in lines))

    def _guarded(self, name, status, rel="logs/run.log", **rec):
        """A coder shell record with C2's fields and its guard status file (C1) under the project."""
        self.make_project(plan=self.PLAN_SIX, status={
            "task": "T3", "phase": "36", "started": "2026-09-12T20:58:00Z"})
        if status is not None:
            write_json(os.path.join(self.project, rel + ".guard.json"), status)
        record = {"id": "b1", "name": name, "at": (time.time() - 125) * 1000, "type": "pa-coder",
                  "cmd": "python tools/pa_guard.py --log %s -- make" % rel, "log": rel, "guard": rel + ".guard.json"}
        record.update(rec)
        record = {k: v for k, v in record.items() if v is not None}     # None: the field is absent
        write_json(os.path.join(self.project, ".run", "mod", self.sid, "shells.json"), {"C1": [record]})
        return [ln for ln in self.lines() if " shell " in ln]

    def test_a_guarded_shell_shows_progress_eta_and_cores(self):
        """3.34 (C3): a running guarded shell: its progress text, ~ETA left and cores to one decimal."""
        shells = self._guarded("bake.sh", {"v": 1, "state": "running", "cores": 3.46, "eta_s": 1260,
                                           "progress": {"text": "1,204/9,000 functions", "n": 1204, "m": 9000},
                                           "last_line": "compiling f1204"})
        self.assertRegex(shells[0], r"^  . shell bake\.sh · running 2m 0[4-6]s · 1,204/9,000 functions · ~21m left · "
                                    r"3\.5 cores · coder waiting$")

    def test_a_guard_path_written_with_a_variable_is_found_through_the_output(self):
        """3.34.2 (bfm: `P=.run/3.45/t22; … pa_guard.py --log $P/x13/loopA.log …` recorded as written, the row showed
        only its title): the guard's `pa_guard: status <path>` line in the shell's output names the file; output
        printed before it (bfm's `git status … | wc -l`) is passed over."""
        status = {"v": 1, "state": "running", "cores": 0.0, "eta_s": 52391,
                  "progress": {"text": "batches 0/7", "n": 0, "m": 7}}
        real = os.path.join(self.project, ".run", "3.45", "t22", "x13", "loopA.log.guard.json")
        write_json(real, status)
        out = os.path.join(self.project, "task-out.txt")
        with open(out, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("12\npa_guard: status %s\n" % real)
        self._guarded("loop.sh", None, rel="unused", log="$P/x13/loopA.log", guard="$P/x13/loopA.log.guard.json",
                      out=out, type="pa-expert", desc="Rung-T pass 1 over md and ov_MAIN/main batches")
        rows = [ln for ln in self.lines() if "Rung-T" in ln]
        self.assertRegex(rows[0], r"^  . Rung-T pass 1 over md and ov_MAIN/main batches · running 2m 0[4-6]s · "
                                  r"batches 0/7 · ~14h33m left · 0\.0 cores · expert waiting$")

    def test_a_record_written_with_a_variable_is_expanded_from_its_command(self):
        """3.34.3 (bfm: the guard's output redirected into its own log, so Claude Code's output file was empty, and
        the record kept `$P/x13/loopA2.log.guard.json`): the variable the record's command sets is expanded."""
        self.make_project(plan=self.PLAN_SIX)
        write_json(os.path.join(self.project, ".run", "3.45", "t22", "x13", "loopA2.log.guard.json"),
                   {"v": 1, "state": "running", "cores": 2.179, "eta_s": 44730,
                    "progress": {"text": "batches 0/6", "n": 0, "m": 6}})
        out = os.path.join(self.project, "task-out.txt")
        open(out, "w").close()      # the guard's output went to its log
        cmd = ("rm .run/3.45/t22/c18/STOP && P=.run/3.45/t22; RATE=25 /usr/bin/python3 tools/pa_guard.py --log "
               "$P/x13/loopA2.log --estimate 45000 -- bash $P/c18/loop.sh 2 pass > $P/x13/loopA2.log ")
        self._guarded("loop.sh", None, rel="unused", cmd=cmd, out=out, log="$P/x13/loopA2.log",
                      guard="$P/x13/loopA2.log.guard.json", type="pa-expert",
                      desc="Rung-T pass 1 batches 2-7 (md_02..03, ov_MAIN/main)")
        rows = [ln for ln in self.lines() if "Rung-T" in ln]
        self.assertRegex(rows[0], r"· running 2m 0[4-6]s · batches 0/6 · ~12h25m left · 2\.2 cores · expert waiting$")

    def test_shell_vars_reads_assignments_in_order(self):
        """3.34.3: `P=…`, `export P=…`, quoted values, `${P}` and a value built from an earlier one; an unset one stays."""
        found = statusline._shell_vars('export D=".run/3.45"; Q=${D}/t22 && RATE=25 make LOG=$Q/x.log')
        self.assertEqual((found["D"], found["Q"], found["RATE"], found["LOG"]),
                         (".run/3.45", ".run/3.45/t22", "25", ".run/3.45/t22/x.log"))
        self.assertEqual(statusline._expand_vars("$Q/a/${D}/$UNSET/b", found), ".run/3.45/t22/a/.run/3.45/$UNSET/b")
        self.assertNotIn("log", statusline._shell_vars("tool --log=x.log"))     # an option, not an assignment

    def test_a_guard_started_inside_a_script_is_found_through_the_output(self):
        """3.34.2: a record with no `guard` (the guard runs inside `bash run.sh`): its output's status line still
        gives the guarded row."""
        self.make_project(plan=self.PLAN_SIX)
        status = {"v": 1, "state": "running", "cores": 2.0, "eta_s": 600, "progress": {"text": "chunk 3/9"}}
        write_json(os.path.join(self.project, "logs", "inner.log.guard.json"), status)
        out = os.path.join(self.project, "task-out.txt")
        with open(out, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("pa_guard: status logs/inner.log.guard.json\n")
        shells = self._guarded("run.sh", None, rel="unused", guard=None, log=None, out=out)
        self.assertRegex(shells[0], r"· running 2m 0[4-6]s · chunk 3/9 · ~10m left · 2\.0 cores · coder waiting$")

    def test_nested_counts_show_the_outer_and_inner_level(self):
        """3.34.4 (bfm: `batches 0/3 · ~18h32m left` for hours): two or more levels show the outermost and the
        innermost; one level reads as before."""
        status = {"v": 1, "state": "running", "cores": 13.5, "eta_s": 4000,
                  "progress": {"text": "keys 41/187", "n": 41, "m": 187},
                  "levels": [{"label": "batches", "text": "batches 0/3", "n": 0, "m": 3},
                             {"label": "keys", "text": "keys 41/187", "n": 41, "m": 187}]}
        shells = self._guarded("loop.sh", status)
        self.assertRegex(shells[0], r"· running 2m 0[4-6]s · batches 0/3 · keys 41/187 · ~1h06m left · 13\.5 cores · "
                                    r"coder waiting$")
        status["levels"] = status["levels"][:1]
        status["progress"] = {"text": "batches 0/3", "n": 0, "m": 3}
        shells = self._guarded("loop.sh", status)
        self.assertRegex(shells[0], r"· running 2m 0[4-6]s · batches 0/3 · ~1h06m left · 13\.5 cores · coder waiting$")

    def test_a_guarded_run_with_no_new_count_for_five_minutes_is_yellow(self):
        """3.36.11 (the developer: "instead of blind days long work"): counts unchanged for 5 minutes (the guard's
        `progress_new`), or none printed in 5 minutes, put `no progress for <t>` after the running time, in yellow."""
        ten = (time.time() - 600) * 1000
        status = {"v": 1, "state": "running", "cores": 12.4, "eta_s": 2305, "progress_new": time.time() - 400,
                  "progress": {"text": "keys 34/103", "n": 34, "m": 103, "at": time.time() - 20},
                  "levels": [{"label": "batches", "text": "batches 1/4", "n": 1, "m": 4},
                             {"label": "keys", "text": "keys 34/103", "n": 34, "m": 103}]}
        shells = self._guarded("loop.sh", status, at=ten)
        self.assertRegex(shells[0], r"· running 10m 0[0-2]s · no progress for 6m · batches 1/4 · keys 34/103 · "
                                    r"~38m left · 12\.4 cores · coder waiting$")
        self.assertIn(statusline.YELLOW + "  ", statusline.render(self.payload, config.defaults()))
        status["progress_new"] = time.time() - 60                      # a count moved a minute ago: no mark
        self.assertNotIn("no progress", self._guarded("loop.sh", status, at=ten)[0])
        none = {"v": 1, "state": "running", "cores": 0.2, "progress": None, "levels": [], "progress_new": None}
        self.assertRegex(self._guarded("bake.sh", none, at=ten)[0], r"· running 10m 0[0-2]s · no progress for 10m · "
                                                                       r"0\.2 cores · coder waiting$")
        self.assertNotIn("no progress", self._guarded("bake.sh", none)[0])     # 2 minutes in: too early to say

    def full_run(self, **over):
        """A guarded run 10 minutes in, its one count full for 6 (bfm's tools check, `stages 8/8`)."""
        now = time.time()
        status = {"v": 1, "state": "running", "cores": 1.0, "eta_s": 317, "progress_new": now - 400, "output_new": now - 5,
                  "progress": {"text": "stages 8/8", "n": 8, "m": 8, "left": None, "at": now - 400},
                  "levels": [{"label": "stages", "text": "stages 8/8", "n": 8, "m": 8, "left": None}]}
        status.update(over)
        row = self._guarded("th.sh", status, at=(now - 600) * 1000)[0]
        return row, statusline.YELLOW + "  " in statusline.render(self.payload, config.defaults())

    def test_full_counts_and_the_run_at_work_is_no_yellow(self):
        """3.39.1 (bfm: 12 yellow rows in 3 days, every one with its counts full): the row says it's still working."""
        row, yellow = self.full_run()
        self.assertRegex(row, r"· running 10m 0[0-2]s · stages 8/8 · counts done · still working 6m · ~5m left · "
                              r"1\.0 cores · coder waiting$")
        self.assertFalse(yellow)
        row, yellow = self.full_run(progress_new=time.time() - 60)     # between two stages: nothing said
        self.assertNotIn("counts done", row)
        self.assertFalse(yellow)

    def test_full_counts_and_a_silent_log_is_yellow(self):
        """3.39.1: nothing new in the log for 5 minutes either."""
        row, yellow = self.full_run(output_new=time.time() - 380)
        self.assertRegex(row, r"· running 10m 0[0-2]s · no output for 6m · stages 8/8 · ~5m left · ")
        self.assertNotIn("counts done", row)
        self.assertTrue(yellow)

    def test_a_count_that_names_its_step_says_what_the_run_does(self):
        """3.39.2 (the developer: "the word checks doesn't convey whats happening"): the step in words, in full."""
        step = {"label": "final", "text": "final 13/22: checking that every function has one source", "n": 13, "m": 22, "left": None}
        row, yellow = self.full_run(progress=step, levels=[step], progress_new=time.time() - 30)
        self.assertRegex(row, r"· running 10m 0[0-2]s · 13/22 checking that every function has one source · ~5m left · ")
        self.assertFalse(yellow)
        files = {"label": "files", "text": "files 120/2055", "n": 120, "m": 2055, "left": None}
        self.assertIn("· 13/22 checking that every function has one source · files 120/2055 ·",
                      self.full_run(progress=files, levels=[step, files], progress_new=time.time() - 30)[0])

    def test_count_text(self):
        for text, shown in (("final 1,300/2,200: linking", "1,300/2,200 linking"), ("final: 3/9: linking", "3/9 linking"),
                            ("final checks 3/9: a: b", "3/9 a: b"), ("keys 41/187", "keys 41/187"), ("keys: 41/187", "keys: 41/187"),
                            ("steps 3/9: ", "steps 3/9:"), ("tree 2/2 (a.jsonl)", "tree 2/2 (a.jsonl)"), ("at 10:30: idle", "at 10:30: idle"),
                            ("", ""), (None, "")):
            self.assertEqual(statusline._count_text(text), shown, text)
        self.assertEqual(len(statusline._count_text("final 3/9: " + "word " * 40)), statusline.STEP_TEXT_MAX)
        self.assertEqual(len(statusline._count_text("w" * 90)), statusline.SHELL_TEXT_MAX)

    def test_a_count_short_of_its_end_is_never_counts_done(self):
        """3.39.1: the newest count may have no level (a fourth one inside three), and a `left` level is a count too."""
        newest = {"text": "newo-objects 100/4284", "n": 100, "m": 4284, "left": None}
        rows = {"label": "rows", "text": "300 rows left", "n": None, "m": None, "left": 300}
        stages = {"label": "stages", "text": "stages 8/8", "n": 8, "m": 8, "left": None}
        for over in ({"progress": newest}, {"levels": [rows, stages]}):
            row, yellow = self.full_run(**over)
            self.assertIn("· no progress for 6m ·", row)
            self.assertTrue(yellow)
        words = {"label": "", "text": "writing results", "n": None, "m": None, "left": None}
        self.assertIn("counts done", self.full_run(progress=words, levels=[stages, words])[0])
        self.assertIn("no progress for", self.full_run(progress=words, levels=[words])[0])      # words alone: no count

    def test_a_guard_from_before_3_39_1_with_full_counts(self):
        """3.39.1: it has no `output_new` and its levels no `left`: dim while full, yellow when a level can't be told."""
        old = {"label": "stages", "text": "stages 8/8", "n": 8, "m": 8}
        row, yellow = self.full_run(output_new=None, levels=[old])
        self.assertIn("· counts done · still working 6m ·", row)
        self.assertFalse(yellow)
        row, yellow = self.full_run(output_new=None, levels=[{"label": "rows", "text": "300 rows left", "n": None, "m": None}, old])
        self.assertTrue(yellow)

    def test_a_guard_from_before_3_36_11_is_read_by_its_progress_time(self):
        """3.36.11: a running guard with no `progress_new` (started before the update) is read by its progress's
        `at`; none at all: from the run's start."""
        ten = (time.time() - 600) * 1000
        old = {"v": 1, "state": "running", "cores": 1.0,
               "progress": {"text": "chunk 3/9", "n": 3, "m": 9, "at": time.time() - 360}}
        self.assertIn("· no progress for 6m · chunk 3/9 ·", self._guarded("run.sh", old, at=ten)[0])
        old["progress"]["at"] = time.time() - 30
        self.assertNotIn("no progress", self._guarded("run.sh", old, at=ten)[0])

    def test_a_guarded_shell_under_a_minute_left_reads_lt_1m(self):
        """3.34: under a minute left reads `<1m left`, never `~0m left` (the end-to-end check's row)."""
        shells = self._guarded("work.py", {"v": 1, "state": "running", "cores": 0.0, "eta_s": 58,
                                           "progress": {"text": "chunk 5/10", "n": 5, "m": 10}})
        self.assertRegex(shells[0], r"· chunk 5/10 · <1m left · 0\.0 cores · coder waiting$")

    def test_a_guarded_shell_without_progress_shows_no_raw_line(self):
        """3.34.1: no progress: no text from the log (its last_line is not shown), only the cores; no ETA without eta_s."""
        shells = self._guarded("bake.sh", {"v": 1, "state": "running", "cores": 0.94, "progress": None,
                                           "last_line": "linking " + "x" * 60})
        self.assertRegex(shells[0], r"· running 2m 0[4-6]s · 0\.9 cores · coder waiting$")
        self.assertNotIn("linking", shells[0])
        self.assertNotIn("left", shells[0])

    def test_a_shell_is_titled_by_its_calls_description(self):
        """3.34.1 (bfm: `shell loop.sh · … · batch T22c18-pass01 …`): the coder's description titles the row, a
        trailing "in background" dropped; without one, `shell <name>`; a stopped row keeps the title."""
        titled = lambda: [ln for ln in self.lines() if "Run pass-1" in ln]     # the row has no "shell" in it now
        self._guarded("loop.sh", None, rel="unused", guard=None, log=None, desc="Run pass-1 batch md_01 via loop in background")
        self.assertRegex(titled()[0], r"^  . Run pass-1 batch md_01 via loop · running 2m 0[4-6]s · coder waiting$")
        guard = {"v": 1, "state": "stalled", "reason": "no CPU and no output for 10 min"}
        self._guarded("loop.sh", guard, desc="Run pass-1 batch md_01 via loop", exit=124, ended=(time.time() - 30) * 1000)
        self.assertEqual(titled(), ["  ✗ Run pass-1 batch md_01 via loop · stopped: no CPU and no output for 10 min · coder waiting"])

    def test_a_stalled_guarded_shell_is_red_with_its_reason(self):
        """3.34 (C3): a stalled guard state (3.34.2: the only stop): the red stopped row with the guard's reason; it leaves 2 minutes
        after the record's end, as an ended row."""
        guard = {"v": 1, "state": "stalled", "rc": 124, "reason": "no CPU and no output for 10 min"}
        shells = self._guarded("bake.sh", guard, exit=124, ended=(time.time() - 30) * 1000)
        self.assertEqual(shells, ["  ✗ shell bake.sh · stopped: no CPU and no output for 10 min · coder waiting"])
        cfg = config.defaults()
        self.assertIn(statusline.RED + "  ✗ shell bake.sh · stopped:", statusline.render(self.payload, cfg))
        self.assertEqual(self._guarded("bake.sh", guard, exit=124, ended=(time.time() - 200) * 1000), [])

    def test_an_unguarded_shell_shows_its_logs_last_progress_line(self):
        """3.34 (C3): an unguarded shell with a log: the last PROGRESS: line of the file's last 4 KB."""
        log = os.path.join(self.project, "out", "bake.log")
        os.makedirs(os.path.dirname(log))
        with open(log, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("noise\n" * 2000 + "PROGRESS: 10/90 rows\nrow 11\nPROGRESS: 12/90 rows\nrow 13 done\n\n")
        shells = self._guarded("bake.sh", None, rel="unused", guard=None, log="out/bake.log")
        self.assertRegex(shells[0], r"· running 2m 0[4-6]s · 12/90 rows · coder waiting$")

    def test_an_unguarded_shell_without_progress_lines_shows_none(self):
        """3.34.1: no PROGRESS: line in Claude Code's output file (absolute path): no text from it, never a raw line."""
        out = os.path.join(self.project, "task-out.txt")
        with open(out, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("step one\r\nstep two\r\n\r\n")
        shells = self._guarded("bake.sh", None, rel="unused", guard=None, log=None, out=out)
        self.assertRegex(shells[0], r"^  . shell bake\.sh · running 2m 0[4-6]s · coder waiting$")

    def test_a_shell_record_without_the_new_fields_renders_as_before(self):
        """3.34: a record with no cmd/out/log/guard reads as before."""
        shells = self._guarded("make", None, rel="unused", cmd=None, log=None, guard=None)
        self.assertRegex(shells[0], r"^  . shell make · running 2m 0[4-6]s · coder waiting$")

    def test_header_shows_the_full_phase_title_without_the_project(self):
        """3.34: the header is `Phase <n> · <full title> · <done>/<total>`: the whole name, its own parentheses kept,
        the (implements …) tail dropped, no project name."""
        plan = self.PLAN_SIX.replace("# Phase 36 — levers-off ",
                                     "# Phase 36 — Levers off: turn every lever (but the bake) off ")
        self.make_project(plan=plan, status={"task": "T3", "phase": "36", "started": "2026-09-12T20:58:00Z"})
        self.assertEqual(self.lines()[0], "Phase 36 · Levers off: turn every lever (but the bake) off · 2/6")

    def test_other_session_shows_the_loop_task(self):
        """3.24 T9: the mod's status.json mirror shows phase and task in any session (was
        T28.c4's "runs in another session" beside line)."""
        self.make_project(plan=self.PLAN_SIX, status={
            "task": "T3", "phase": "36", "router_session": "someone-else",
            "started": "2026-09-12T20:58:00Z"})
        lines = self.lines()
        joined = "\n".join(lines)
        self.assertNotIn("another session", joined)
        self.assertTrue(lines[0].startswith("Phase 36 · levers-off"))
        self.assertIn("recipe rung", joined)

    def test_phase_end_shows_closing(self):
        """3.24 T9: the mod's closer (status.json task PHASE-END) shows as closing."""
        self.make_project(plan=self.PLAN_SIX, status={
            "task": "PHASE-END", "phase": "36", "started": "2026-09-12T20:58:00Z"})
        self.assertIn("Phase 36 · levers-off · 2/6 · closing", self.lines()[0])

    def test_other_session_closed_phase_shows_no_phase(self):
        """fix-18: a null phase shows the no-phase header, whoever stamped status.json."""
        self.make_project(plan=None, status={
            "task": None, "phase": None, "router_session": "someone-else"})
        lines = self.lines()
        self.assertNotIn("runs in another session", "\n".join(lines))
        self.assertEqual(lines[0], "demo · no phase")

    def test_no_router_session_shows_task_block(self):
        """T28.c4: router_session null -> the block shows as before."""
        self.make_project(plan=self.PLAN_SIX, status={
            "task": "T3", "phase": "36", "router_session": None,
            "started": "2026-09-12T20:58:00Z"})
        joined = self.render()
        self.assertIn("recipe rung", joined)
        self.assertNotIn("runs in another session", joined)

    def test_scan_phase_plan_returns_tasks(self):
        plan_path = os.path.join(self.project, "test_plan.md")
        with open(plan_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(self.PLAN_SIX)
        result = statusline.scan_phase_plan(plan_path)
        self.assertEqual(len(result["tasks"]), 6)
        self.assertEqual(result["tasks"][0]["id"], "T1")
        self.assertEqual(result["tasks"][0]["status"], "done")
        self.assertEqual(result["tasks"][2]["title"], "recipe rung")

    def test_status_less_task_lines(self):
        """3.28 T4f: since 3.25 a task's status is optional; a `key: value` second field is no status
        (TerrainDiffusion's plan drew `T3 ·` with no title)."""
        plan = ("# Phase 2 — towns\n\n## Tasks\n"
                "- T1 | done | title: ridge pass | done-when: ok\n"
                "- T2 | next | title: road graph | done-when: ok\n"
                "- T3 | title: watershed before town placement, no island towns (I6) | coder: opus55 "
                "| deps: T2 | done-when: ok\n"
                "- T4 | title: biome seams | deps: T3\n")
        self.make_project(plan=plan, status={})
        scan = statusline.scan_phase_plan(os.path.join(self.project, "phase-ends", "current", "PHASE_PLAN.md"))
        self.assertEqual([(t["id"], t["status"], t["title"]) for t in scan["tasks"]],
                         [("T1", "done", "ridge pass"), ("T2", "next", "road graph"),
                          ("T3", "", "watershed before town placement, no island towns (I6)"),
                          ("T4", "", "biome seams")])
        self.assertEqual((scan["done"], scan["total"], scan["next"]), (1, 4, "T2"))
        task_lines = [l.strip() for l in self.lines() if l.strip()[:1] == "T"]
        self.assertEqual([l.split()[:2] for l in task_lines],
                         [["T2", statusline.GLYPH_NEXT], ["T3", statusline.GLYPH_QUEUED],
                          ["T4", statusline.GLYPH_QUEUED]])
        self.assertIn("watershed", task_lines[1])
        self.assertIn("biome seams", task_lines[2])

    def test_task_block_active_first_then_open_in_plan_order(self):
        """T10.c1: active task first, then not-done tasks in plan order (T3 is
        earlier in the plan than the active T4, but still follows it: fill order
        is plan order over the not-done tasks, not a window around the active one)."""
        self.make_project(plan=self.PLAN_SIX,
                          status={"task": "T4", "started": "2026-09-12T20:58:00Z"})
        lines = self.lines()
        task_lines = [l for l in lines if l.strip() and l.strip()[0] == "T"]
        ids = [l.split()[0] for l in task_lines]
        self.assertEqual(ids, ["T4", "T3", "T5"])

    def test_task_block_active_done_shows_own_mark_then_open(self):
        """T10.c1: active task T1 is done in the plan -- it still shows first, with
        its own done mark (not forced running), then the open tasks follow."""
        self.make_project(plan=self.PLAN_SIX,
                          status={"task": "T1", "started": "2026-09-12T20:58:00Z"})
        lines = self.lines()
        task_lines = [l for l in lines if l.strip() and l.strip()[0] == "T"]
        ids = [l.split()[0] for l in task_lines]
        self.assertEqual(ids, ["T1", "T3", "T4"])
        t1 = [l for l in task_lines if "T1" in l][0]
        self.assertIn(statusline.GLYPH_DONE, t1)
        self.assertNotIn(statusline.GLYPH_RUNNING, t1)

    def test_task_block_active_last_task_then_open(self):
        """T10.c1: active is T6 (not done) -- runs, then the open tasks fill in plan order."""
        self.make_project(plan=self.PLAN_SIX,
                          status={"task": "T6", "started": "2026-09-12T20:58:00Z"})
        lines = self.lines()
        task_lines = [l for l in lines if l.strip() and l.strip()[0] == "T"]
        ids = [l.split()[0] for l in task_lines]
        self.assertEqual(ids, ["T6", "T3", "T4"])
        t6 = [l for l in task_lines if "T6" in l][0]
        self.assertIn(statusline.GLYPH_RUNNING, t6)

    def test_task_block_no_status_task_lists_open_tasks(self):
        """T10.c2/T10.c1: status.task empty -> no active task, just the plan's open
        tasks in plan order; the first one keeps its own glyph (not GLYPH_RUNNING)."""
        self.make_project(plan=self.PLAN_SIX, status={})
        lines = self.lines()
        task_lines = [l for l in lines if l.strip() and l.strip()[0] == "T"]
        ids = [l.split()[0] for l in task_lines]
        self.assertEqual(ids, ["T3", "T4", "T5"])
        t3 = [l for l in task_lines if "T3" in l][0]
        self.assertNotIn(statusline.GLYPH_RUNNING, t3)
        self.assertIn(statusline.GLYPH_NEXT, t3)

    def test_task_block_unknown_status_task_lists_open_tasks(self):
        """T10.c2: status.task names a task not in the plan -> same fallback as empty."""
        self.make_project(plan=self.PLAN_SIX, status={"task": "T99"})
        lines = self.lines()
        task_lines = [l for l in lines if l.strip() and l.strip()[0] == "T"]
        ids = [l.split()[0] for l in task_lines]
        self.assertEqual(ids, ["T3", "T4", "T5"])

    PLAN_ALL_DONE = """# Phase 36 — levers-off        (implements GENERATION_PLAN.md phase 4.2)
Milestone: the levers are off — verified by: python -m unittest discover tests

## Tasks
- T1 | done    | expert-fable | coder: opus46 | effort: high | title: first lever | files: a.py
- T2 | done    | expert-fable | coder: none   | effort: high | title: second lever | files: b.py
- T3 | done    | expert-fable | coder: opus46 | effort: high | title: recipe rung | files: c.py
- T4 | done    | expert-fable | coder: none   | effort: high | title: overnight bake | files: d.py
- T5 | done    | expert-fable | coder: opus46 | effort: high | title: final test | files: e.py
- T6 | done    | expert-fable | coder: none   | effort: high | title: ship it | files: f.py

## Changes
- 2026-09-12 planner: plan approved
"""

    def test_task_block_all_done_no_active_shows_nothing(self):
        """T10.c1: every task done and no status.task -> no active task and no open
        tasks to list, so the block is empty."""
        self.make_project(plan=self.PLAN_ALL_DONE, status={})
        lines = self.lines()
        task_lines = [l for l in lines if l.strip() and l.strip()[0] == "T"]
        self.assertEqual(task_lines, [])

    def test_task_block_active_done_task_shows_own_mark(self):
        """T10.c1: status.task naming a task that's done in the plan shows it first
        with its own done mark, not forced running (was: unconditionally running)."""
        self.make_project(plan=self.PLAN_SIX,
                          status={"task": "T2", "started": "2026-09-12T20:58:00Z"})
        lines = self.lines()
        task_lines = [l for l in lines if l.strip() and l.strip()[0] == "T"]
        ids = [l.split()[0] for l in task_lines]
        self.assertEqual(ids, ["T2", "T3", "T4"])
        t2 = [l for l in task_lines if "T2" in l][0]
        self.assertIn(statusline.GLYPH_DONE, t2)
        self.assertNotIn(statusline.GLYPH_RUNNING, t2)

    def test_task_block_blocked_glyph(self):
        """T1.c1: blocked tasks get ✗ (superseded gets its own ↷ since 3.10 T25)."""
        plan = self.PLAN_SIX.replace("- T2 | done  ", "- T2 | blocked")
        self.make_project(plan=plan,
                          status={"task": "T3", "started": "2026-09-12T20:58:00Z"})
        lines = self.lines()
        self.assertFalse([l for l in lines if "T2" in l])          # 3.39.3: others can run: they are listed
        self.make_project(plan=plan.replace("| queued ", "| done   "), status={"task": "T3", "started": "2026-09-12T20:58:00Z"})
        t2 = [l for l in self.lines() if "T2" in l][0]
        self.assertIn(statusline.GLYPH_BLOCKED, t2)

    def test_superseded_glyph_and_color_distinct(self):
        """3.10 T25: superseded never renders as blocked (red ✗) nor as done."""
        g, c = statusline._TASK_GLYPHS, statusline._TASK_COLORS
        for other in ("blocked", "done"):
            self.assertNotEqual(g["superseded"], g[other])
            self.assertNotEqual(c["superseded"], c[other])
        self.assertNotEqual(statusline.GLYPH_SUPERSEDED, statusline.GLYPH_BLOCKED)
        self.assertNotEqual(statusline.GLYPH_SUPERSEDED, statusline.GLYPH_DONE)

    def test_task_block_superseded_glyph(self):
        """3.10 T25: superseded tasks (incl. a reopened-chain id) never show ✗; 3.32.18: they leave the rows as done
        ones do, the open tasks after them filling the block."""
        plan = self.PLAN_SIX.replace("- T2 | done  ", "- T2 | superseded").replace(
            "- T4 | queued  | expert-fable | coder: none   | effort: high | title: overnight bake",
            "- T21.1.1.1.1 | superseded | expert-fable | coder: none | effort: high "
            "| title: overnight bake")
        self.make_project(plan=plan,
                          status={"task": "T3", "started": "2026-09-12T20:58:00Z"})
        task_lines = [l for l in self.lines() if l.strip() and l.strip()[0] == "T"]
        self.assertEqual([l.split()[0] for l in task_lines], ["T3", "T5", "T6"])
        self.assertFalse(any(statusline.GLYPH_BLOCKED in l for l in task_lines))

    def test_task_block_done_tasks_dropped_unless_active(self):
        """T10.c1: T2 is done and not the active task -- it is dropped from the block."""
        self.make_project(plan=self.PLAN_SIX,
                          status={"task": "T3", "started": "2026-09-12T20:58:00Z"})
        cfg = config.defaults()
        colored = statusline.render(self.payload, cfg)
        self.assertNotIn("T2", colored)

    def test_full_titles_cut_only_at_the_width(self):
        """3.34: task and next-task rows show the full title (was T7.c1's cut at ':', ' — ', ';'), each row cut
        with '…' at max_width, painted or plain."""
        plan = self.PLAN_SIX.replace("| title: recipe rung |", "| title: Recipe rung: wire the rung; test it |") \
            .replace("| title: overnight bake |", "| title: Overnight bake: run the bake through the night |")
        self.make_project(plan=plan, status={"task": "T3", "started": "2026-09-12T20:58:00Z"})
        task_lines = [l for l in self.lines() if l.startswith("T")]
        self.assertIn("Recipe rung: wire the rung; test it", task_lines[0])
        self.assertIn("Overnight bake: run the bake through the night", task_lines[1])
        cfg = plain_cfg()
        cfg["statusline"]["max_width"] = 30
        narrow = [l for l in self.lines(cfg) if l.startswith("T")]
        self.assertEqual(narrow[1], "T4 %s Overnight bake: run the …" % statusline.GLYPH_QUEUED)
        self.assertRegex(narrow[0], r"^T3 . Recipe.*… %s \S+" % statusline.ARROW_BACK)   # 3.39.4: the title is cut, never the time
        self.assertLessEqual(len(narrow[0]), 30)
        colored_cfg = config.defaults()
        colored_cfg["statusline"]["max_width"] = 30
        painted = statusline.render(self.payload, colored_cfg)
        self.assertIn("Overnight bake: run the …", painted)
        self.assertNotIn("the night", painted)

    def test_long_delimiter_free_title_cut_only_by_max_width(self):
        """T7.c1: a 100-char, delimiter-free title shows whole when it fits the
        line's max_width, and is cut with '…' only when it does not."""
        long_title = "x" * 100
        plan = self.PLAN_SIX.replace("| title: recipe rung |", "| title: %s |" % long_title)
        self.make_project(plan=plan, status={"task": "T3", "started": "2026-09-12T20:58:00Z"})
        cfg_wide = plain_cfg()
        cfg_wide["statusline"]["max_width"] = 130
        wide = [l for l in self.lines(cfg_wide) if l.startswith("T3")][0]
        self.assertIn(long_title, wide)
        cfg_narrow = plain_cfg()
        cfg_narrow["statusline"]["max_width"] = 80
        narrow = [l for l in self.lines(cfg_narrow) if l.startswith("T3")][0]
        self.assertNotIn(long_title, narrow)
        self.assertRegex(narrow, r"x… %s \S+" % statusline.ARROW_BACK)       # 3.39.4: was cut at the line's end
        self.assertEqual(len(narrow), 80)


# --------------------------------------------------------------------------- T1.c7: money lines in subscriber's units

class WindowedPairsTest(LedgerCase):
    """T1.c7: session x/y uses per-window cost_used/net_saved from the summary."""

    def test_session_inside_window_equals_whole_cost(self):
        """A session that started inside the window: cost_used == whole session cost."""
        write_json(paths.summary_path(), {
            "schema": 1,
            "accounts": {"dev@example.com": {"label": "win", "windows": {
                "five_hour": {"fit_quality": "ok", "pct_per_dollar": 0.05},
                "seven_day": {"fit_quality": "ok", "pct_per_dollar": 0.02}}}},
            "sessions": {self.sid: {"account": "dev@example.com", "saved_measured": 5.0,
                                    "windows": {
                                        "five_hour": {"cost_used": 11.70, "net_saved": 5.0},
                                        "seven_day": {"cost_used": 11.70, "net_saved": 5.0}}}}})
        session = [l for l in self.lines() if "Session:" in l][0]
        # 5h: x = 11.70 * 0.05 * 100 = 58%, y = 5 * 0.05 * 100 = 25%
        self.assertIn("58%/25% of 5h", session)

    def test_session_before_window_uses_partial_cost(self):
        """A session that started before t0: cost_used < whole session cost."""
        write_json(paths.summary_path(), {
            "schema": 1,
            "accounts": {"dev@example.com": {"label": "win", "windows": {
                "five_hour": {"fit_quality": "ok", "pct_per_dollar": 0.05},
                "seven_day": {"fit_quality": "ok", "pct_per_dollar": 0.02}}}},
            "sessions": {self.sid: {"account": "dev@example.com", "saved_measured": 5.0,
                                    "windows": {
                                        "five_hour": {"cost_used": 3.0, "net_saved": 2.0},
                                        "seven_day": {"cost_used": 8.0, "net_saved": 4.0}}}}})
        session = [l for l in self.lines() if "Session:" in l][0]
        # 5h: x = 3 * 0.05 * 100 = 15%, y = 2 * 0.05 * 100 = 10%
        self.assertIn("15%/10% of 5h", session)
        # 7d: x = 8 * 0.02 * 100 = 16%, y = 4 * 0.02 * 100 = 8%
        self.assertIn("16%/8% of 7d", session)

    def _guard_summary(self, five_ledger, five_same=None):
        five = {"cost_used": 3.0, "net_saved": 2.0}
        if five_same is not None:                       # 3.32.8: the account's cost summed with the session's
            five["account_cost_used"] = five_same
        write_json(paths.summary_path(), {
            "schema": 1,
            "accounts": {"dev@example.com": {"label": "win", "windows": {
                "five_hour": {"fit_quality": "ok", "pct_per_dollar": 0.05,
                              "ledger_cost_in_window": five_ledger},
                "seven_day": {"fit_quality": "ok", "pct_per_dollar": 0.02,
                              "ledger_cost_in_window": 50.0}}}},
            "sessions": {self.sid: {"account": "dev@example.com", "saved_measured": 5.0,
                                    "windows": {
                                        "five_hour": five,
                                        "seven_day": {"cost_used": 8.0, "net_saved": 4.0}}}}})
        return [l for l in self.lines() if "Session:" in l][0]

    def test_session_after_the_accounts_rebuild_is_not_question(self):
        """3.32.8: the windows group's ledger cost lags (rebuilt only when the usage reading changes); the account's
        cost summed with the session's is current: no ?/? (WSL bfm-decomp: 3.3919 vs a stale 3.3776)."""
        session = self._guard_summary(2.0, five_same=3.0)
        self.assertIn("15%/10% of 5h", session)
        self.assertNotIn("?/?", session)

    def test_session_above_its_account_now_prints_question(self):
        """3.32.8: the same-time sum still catches a session above its account (C0079's mixed data)."""
        session = self._guard_summary(3.5, five_same=2.0)
        self.assertIn("?/? of 5h", session)

    def test_session_cost_above_ledger_window_prints_question(self):
        """3.15 T1: session cost_used > the account window's ledger cost prints ?/? (C0079)."""
        session = self._guard_summary(2.0)
        self.assertIn("?/? of 5h", session)
        self.assertIn("16%/8% of 7d", session)

    def test_session_cost_within_ledger_window_unchanged(self):
        session = self._guard_summary(3.0)
        self.assertIn("15%/10% of 5h", session)
        self.assertIn("16%/8% of 7d", session)

    def test_session_the_windows_only_spend_rounded_up_is_not_question(self):
        """3.32.6: the session's cost (6 places) rounded a hair above the account's unrounded window cost when it was
        the window's only spend (WSL bfm-decomp: 3.943309 vs 3.9433086): no ?/?."""
        session = self._guard_summary(2.9999996)
        self.assertIn("15%/10% of 5h", session)
        self.assertNotIn("?/?", session)


class DiscountMultiplierTest(unittest.TestCase):
    """T1.c7: discount = 100*net/(paid+net), multiplier = (paid+net)/paid."""

    def test_arithmetic(self):
        """paid 129, net 187 -> 59% fewer, lasts 2.4x longer."""
        v = statusline._vanilla_pieces(129, 187, False, False)
        self.assertIsNotNone(v)
        d_seg, m_seg, m_fold = v
        # discount: 100 * 187 / (129 + 187) = 59.2 -> 59%
        self.assertIn("59%", d_seg[0])
        self.assertIn("fewer", d_seg[0])
        # multiplier: (129+187)/129 = 2.45 -> 2.4x (one decimal rounds down)
        self.assertIn("2.4x", m_seg[0])
        self.assertIn("longer", m_seg[0])

    def test_omitted_when_net_zero(self):
        """net <= 0 -> omitted."""
        self.assertIsNone(statusline._vanilla_pieces(100, 0, False, False))
        self.assertIsNone(statusline._vanilla_pieces(100, -5, False, False))

    def test_omitted_when_paid_zero(self):
        """paid == 0 -> omitted."""
        self.assertIsNone(statusline._vanilla_pieces(0, 100, False, False))

    def test_full_text_on_pace(self):
        """Pace line uses 'fewer tokens than vanilla'."""
        v = statusline._vanilla_pieces(100, 100, True, False)
        self.assertIn("fewer tokens than vanilla", v[0][0])

    def test_short_text_on_session(self):
        """Session/Project/Account use 'fewer'."""
        v = statusline._vanilla_pieces(100, 100, False, False)
        self.assertIn("fewer", v[0][0])
        self.assertNotIn("vanilla", v[0][0])


class WeeksPieceTest(unittest.TestCase):
    """fix-9.c2: weeks render from the summary's per-window fields; was WeeksConversionTest
    over _weeks(dollars, ppd), removed with it (today's rate for every week)."""

    def test_weeks_piece(self):
        seg = statusline._weeks_piece({"weeks_used": 0.76, "cost_used": 887.0}, "month", False)
        self.assertEqual(seg[0], "month ~0.8w")

    def test_weeks_piece_none_without_fields(self):
        self.assertIsNone(statusline._weeks_piece({"cost_used": 100.0}, "month", False))

    def test_month_dash_without_a_renewal_day(self):
        """3.11 T9: an account with no renewal day shows `month —`, never a guessed month."""
        seg = statusline._weeks_piece({"start": None, "unknown": True}, "month", False)
        self.assertEqual(seg[0], "month %s" % statusline.DASH)


class DollarsShowKeyTest(LedgerCase):
    """T1.c7: dollars hidden by default, shown with show.dollars."""

    def test_dollars_hidden(self):
        write_json(paths.summary_path(), {
            "schema": 1,
            "accounts": {"dev@example.com": {"label": "win", "windows": {}}},
            "sessions": {self.sid: {"account": "dev@example.com", "saved_measured": 5.0}}})
        joined = "\n".join(self.lines())
        self.assertNotIn("$11.70", joined)

class StraddleTest(LedgerCase):
    """T1.c7: the straddle piece appears only when the session predates t0."""

    def _summary(self, session_started, seven_day_started_at, weeks=True):
        sess = {"account": "dev@example.com", "saved_measured": 5.0,
                "started": session_started,
                "windows": {"seven_day": {"cost_used": 11.70, "net_saved": 5.0}}}
        if weeks:                                 # per-window weeks from the summary (fix-9.c2)
            sess.update({"weeks_used": 0.5, "weeks_saved": 0.2, "unrated_usd": 0.0})
        write_json(paths.summary_path(), {
            "schema": 1,
            "accounts": {"dev@example.com": {"label": "win", "windows": {
                "seven_day": {"fit_quality": "ok", "pct_per_dollar": 0.0855,
                              "started_at": seven_day_started_at}}}},
            "sessions": {self.sid: sess}})

    def test_straddle_skipped_without_fields(self):
        """fix-9.c2: no weeks fields on the session entry -> no straddle piece."""
        now = time.time()
        self._summary(session_started=now - 700000, seven_day_started_at=now - 600000,
                      weeks=False)
        session = [l for l in self.lines() if "Session:" in l]
        self.assertTrue(session)
        self.assertNotIn("total", session[0])

    def test_straddle_absent_inside_window(self):
        """Session started inside the window: no straddle piece."""
        now = time.time()
        self._summary(session_started=now - 3600, seven_day_started_at=now - 86400)
        session = [l for l in self.lines() if "Session:" in l]
        if session:
            self.assertNotIn("total", session[0])

    def test_straddle_present_before_window(self):
        """Session started before the window: straddle piece present."""
        now = time.time()
        self._summary(session_started=now - 700000, seven_day_started_at=now - 600000)
        session = [l for l in self.lines() if "Session:" in l]
        self.assertTrue(session)
        self.assertIn("total ~0.5w/0.2w", session[0])


class PaceVanillaTest(LedgerCase):
    """T1.c7: the Pace line gains discount/multiplier from account 7d window."""

    def test_pace_vanilla_present(self):
        now = time.time()
        self.payload["rate_limits"] = {
            "seven_day": {"used_percentage": 45,
                          "resets_at": now + (statusline.DEFAULT_WINDOW_S - 4.8 * 86400)}}
        write_json(paths.summary_path(), {
            "schema": 1,
            "accounts": {"dev@example.com": {"label": "win", "windows": {
                "seven_day": {"fit_quality": "ok", "pct_per_dollar": 0.0855,
                              "cost_in_window": 100.0, "cost_saved_measured": 200.0}}}},
            "sessions": {self.sid: {"account": "dev@example.com"}}})
        pace = [l for l in self.lines() if "Pace:" in l]
        self.assertTrue(pace, self.lines())
        self.assertIn("fewer tokens than vanilla", pace[0])
        self.assertIn("longer", pace[0])


class VanillaColorsTest(LedgerCase):
    """T1.c7: discount number LIGHT_BLUE (was GREEN, T1.c4), words DIM, multiplier number LIGHT_BLUE."""

    def test_discount_number_light_blue_words_dim(self):
        write_json(paths.summary_path(), {
            "schema": 1,
            "accounts": {"dev@example.com": {"label": "win", "windows": {
                "five_hour": {"fit_quality": "ok", "pct_per_dollar": 0.05},
                "seven_day": {"fit_quality": "ok", "pct_per_dollar": 0.005}}}},
            "sessions": {self.sid: {"account": "dev@example.com", "saved_measured": 5.0,
                                    "windows": {"five_hour": {"cost_used": 11.70, "net_saved": 5.0},
                                                "seven_day": {"cost_used": 11.70, "net_saved": 5.0}}}}})
        colored = statusline.render(self.payload, config.defaults())
        # discount number LIGHT_BLUE
        self.assertIn(statusline.LIGHT_BLUE + "30%", colored)
        # "fewer" DIM
        self.assertIn(statusline.DIM + " fewer", colored)
        # "lasts" DIM, multiplier LIGHT_BLUE, "longer" DIM
        self.assertIn(statusline.DIM + "lasts ", colored)
        self.assertIn(statusline.LIGHT_BLUE + "1.4x", colored)
        self.assertIn(statusline.DIM + " longer", colored)


class FoldAtNarrowWidthTest(LedgerCase):
    """T1.c7: fold 'lasts Mx longer' into '(Mx)' before dropping other segments."""

    def test_fold_before_drop(self):
        write_json(paths.summary_path(), {
            "schema": 1,
            "accounts": {"dev@example.com": {"label": "win", "windows": {
                "five_hour": {"fit_quality": "ok", "pct_per_dollar": 0.05},
                "seven_day": {"fit_quality": "ok", "pct_per_dollar": 0.02}}}},
            "sessions": {self.sid: {"account": "dev@example.com", "saved_measured": 5.0,
                                    "windows": {
                                        "five_hour": {"cost_used": 11.70, "net_saved": 5.0},
                                        "seven_day": {"cost_used": 11.70, "net_saved": 5.0}}}}})
        # normal width
        cfg_wide = plain_cfg()
        cfg_wide["statusline"]["max_width"] = 200
        session_wide = [l for l in self.lines(cfg_wide) if "Session:" in l][0]
        self.assertIn("lasts", session_wide)
        # narrow: fold 'lasts Mx longer' into '(Mx)'
        cfg_narrow = plain_cfg()
        cfg_narrow["statusline"]["max_width"] = 65
        session_narrow = [l for l in self.lines(cfg_narrow) if "Session:" in l]
        if session_narrow:
            self.assertNotIn("lasts", session_narrow[0])
            # the folded form (Mx) or the segment was dropped entirely
            self.assertTrue("x)" in session_narrow[0] or "fewer" in session_narrow[0],
                            session_narrow[0])


class ConfigSavingsValidationTest(unittest.TestCase):
    """T1.c7: validate accepts/rejects the savings block."""

    def test_valid_savings(self):
        cfg = config.defaults()
        self.assertEqual(config.validate(cfg), [])

    def test_bad_vanilla_ttl(self):
        cfg = config.defaults()
        cfg["savings"]["vanilla_ttl_s"] = -1
        problems = config.validate(cfg)
        self.assertTrue(any("savings.vanilla_ttl_s" in p for p in problems))

    def test_bad_window_tokens(self):
        cfg = config.defaults()
        cfg["savings"]["window_tokens"] = "nope"
        problems = config.validate(cfg)
        self.assertTrue(any("savings.window_tokens" in p for p in problems))


class InputDumpTest(LedgerCase):
    """T14 probe: ``.run/statusline-dump`` marker -> raw stdin to ``statusline-input-<n>.json``."""

    def _raw(self, tag):
        payload = dict(self.payload, probe_tag=tag, note="caf\u00e9 \u2248")
        return json.dumps(payload, ensure_ascii=False, indent=1)

    def _read(self, raw):
        import io
        return statusline.read_payload(io.BytesIO(raw.encode("utf-8")))

    def _dumps(self):
        run = os.path.join(self.project, ".run")
        if not os.path.isdir(run):
            return []
        return sorted(n for n in os.listdir(run) if n.startswith("statusline-input-"))

    def test_marker_absent_writes_nothing(self):
        self.assertEqual(self._read(self._raw("a"))["probe_tag"], "a")
        self.assertEqual(self._dumps(), [])

    def test_marker_present_writes_raw_verbatim(self):
        os.makedirs(os.path.join(self.project, ".run"))
        open(os.path.join(self.project, ".run", "statusline-dump"), "w").close()
        raws = [self._raw("one"), self._raw("two")]
        for raw in raws:
            self._read(raw)
        self.assertEqual(self._dumps(), ["statusline-input-1.json", "statusline-input-2.json"])
        for n, raw in enumerate(raws, 1):
            path = os.path.join(self.project, ".run", "statusline-input-%d.json" % n)
            with open(path, "rb") as fh:
                self.assertEqual(fh.read(), raw.encode("utf-8"))

    def test_cap_at_twenty(self):
        os.makedirs(os.path.join(self.project, ".run"))
        open(os.path.join(self.project, ".run", "statusline-dump"), "w").close()
        for i in range(23):
            self._read(self._raw(str(i)))
        self.assertEqual(len(self._dumps()), 20)
        self.assertFalse(os.path.exists(
            os.path.join(self.project, ".run", "statusline-input-21.json")))


class SessionMissingBlockTest(LedgerCase):
    """T11.1: no sessions[sid].windows -> DASH y and vanilla pieces; render-time rebuild; health flag."""

    ACCT = "dev@example.com"

    def _summary(self, sessions, started_at=None):
        wins = {}
        for wkey in ("five_hour", "seven_day"):
            wins[wkey] = {"fit_quality": "ok", "pct_per_dollar": 0.0855}
            if started_at is not None:
                wins[wkey]["started_at"] = started_at
        write_json(paths.summary_path(), {"schema": 1, "accounts": {self.ACCT: {
            "label": "win", "windows": wins}}, "sessions": sessions})

    def _live(self, usd):
        write_json(paths.running_path(), {"schema": 1, "sessions": {self.sid: {
            "account": self.ACCT, "agents": {"agent-1": {"ctx": 1000, "saved_live_usd": usd}}}}})

    def _session(self, cfg=None):
        found = [l for l in self.lines(cfg) if "Session:" in l]
        return found[0] if found else ""

    def _ledger(self, session_row=True, cost=2.0):
        from pa import db, summary as summary_mod
        conn = db.connect()
        db.init_schema(conn)
        now = time.time()
        if session_row:
            conn.execute("INSERT INTO sessions(session_id, account, project, cwd, started)"
                         " VALUES(?, ?, ?, ?, ?)",
                         (self.sid, self.ACCT, self.project, self.project,
                          summary_mod._iso(now - 3600)))
        if cost:
            conn.execute("INSERT INTO turns(msg_id, session_id, account, ts, model, cost_usd, kind)"
                         " VALUES(?, ?, ?, ?, ?, ?, 'api')",
                         ("m1", self.sid, self.ACCT, summary_mod._iso(now - 1800),
                          "claude-opus-4-6", cost))
        conn.commit()
        db.close(conn)
        return now

    def _counting(self):
        from unittest import mock
        from pa import summary as summary_mod
        return mock.patch.object(summary_mod, "rebuild", wraps=summary_mod.rebuild)

    def test_no_entry_renders_dashes(self):
        self._summary({})
        self._live(0.9)  # live is not added without a windows block
        self.assertEqual(self._session(),
                         "Session: 100%/{0} of 5h · 100%/{0} of 7d · {0} fewer · lasts {0} longer"
                         .format(statusline.DASH))

    def test_entry_with_windows_renders_numbers(self):
        self._summary({self.sid: {"account": self.ACCT, "saved_measured": 5.0, "windows": {
            "five_hour": {"cost_used": 11.70, "net_saved": 5.0},
            "seven_day": {"cost_used": 11.70, "net_saved": 5.0}}}})
        line = self._session()
        self.assertIn("100%/43% of 5h", line)
        self.assertIn("30% fewer", line)
        self.assertNotIn(statusline.DASH, line)

    def test_fewer_lasts_from_saved_net_not_saved_measured(self):
        """3.9.8 T4: fewer/lasts come from saved_net (the walk), never saved_measured."""
        self._summary({self.sid: {"account": self.ACCT, "saved_measured": 11.15,
                                  "saved_net": 37.19, "windows": {
            "five_hour": {"cost_used": 11.70, "net_saved": 5.0},
            "seven_day": {"cost_used": 11.70, "net_saved": 37.19}}}})
        line = self._session()
        cost = 11.70
        fewer = int(round(100.0 * 37.19 / (cost + 37.19)))
        lasts = "%.1fx" % ((cost + 37.19) / cost)
        self.assertIn("%d%% fewer" % fewer, line)
        self.assertIn("lasts %s longer" % lasts, line)
        self.assertNotIn("%d%% fewer" % int(round(100.0 * 11.15 / (cost + 11.15))), line)
        self.assertNotIn("lasts %.1fx longer" % ((cost + 11.15) / cost), line)
        wins = {"seven_day": {"fit_quality": "ok", "pct_per_dollar": 0.0855}}
        self.assertIn("/%d%% of 7d" % statusline._cost_as_pct(37.19, wins, "seven_day"), line)

    def test_fewer_lasts_from_the_seven_day_window_not_the_harness_counter(self):
        """3.32.23: the pair is the 7d window's cost and savings, the x/y beside it: never the whole
        session's saved_net over cost.total_cost_usd, which restarts at 0 on a /login (bfm: 95%, 18.5x)."""
        self.payload["cost"]["total_cost_usd"] = 82.11          # since the /login
        self._summary({self.sid: {"account": self.ACCT, "cost_usd": 1505.11, "saved_net": 1440.21,
                                  "windows": {
            "five_hour": {"cost_used": 2.48, "net_saved": 0.81},
            "seven_day": {"cost_used": 90.37, "net_saved": 158.51}}}})
        line = self._session()
        self.assertIn("64% fewer", line)
        self.assertIn("lasts 2.8x longer", line)
        self.assertNotIn("95% fewer", line)

    def test_live_only_never_zero_percent(self):
        self._summary({self.sid: {"account": self.ACCT, "saved_measured": 0.0, "windows": {
            "five_hour": {"cost_used": 11.70, "net_saved": 0.0},
            "seven_day": {"cost_used": 11.70, "net_saved": None}}}})
        self._live(0.01)
        line = self._session()
        self.assertNotIn("/0%", line)
        self.assertNotIn(" 0% fewer", line)
        self.assertIn("100%%/%s of 5h" % statusline.DASH, line)
        self.assertIn("%s fewer" % statusline.DASH, line)

    def _sample(self, cfg=None):
        statusline._JSON_CACHE.clear()
        statusline.sample(self.payload, cfg or self.cfg)

    def test_render_never_rebuilds_the_child_does_once(self):
        """3.24 T9: render reads the cached summary only; the sampler's child repairs it."""
        now = self._ledger(session_row=True, cost=2.0)
        self._summary({}, started_at=int(now - 7200))
        with self._counting() as rb:
            self._session()
            self.assertEqual(rb.call_count, 0)
            self._sample()
            self.assertEqual(rb.call_count, 1)
            # ledger cost $2.00 through the fit (not the payload's $11.70 fallback)
            self.assertIn("17%%/%s of 5h" % statusline.DASH, self._session())
            self._sample()
            self.assertEqual(rb.call_count, 1)
        self.assertFalse(os.path.exists(os.path.join(self.project, ".run", "health.json")))

    def test_no_ledger_cost_no_rebuild(self):
        self._ledger(session_row=True, cost=0)
        self._summary({})
        with self._counting() as rb:
            self._sample()
            self._session()
            self.assertEqual(rb.call_count, 0)

    def test_still_missing_writes_health_and_honours_cooldown(self):
        now = self._ledger(session_row=False, cost=2.0)  # turns but no sessions row
        self._summary({}, started_at=int(now - 7200))
        health = os.path.join(self.project, ".run", "health.json")
        write_json(health, {"other": {"keep": 1}})
        with self._counting() as rb:
            self._sample()
            self._sample()
            self.assertEqual(rb.call_count, 1)  # inside the 60 s cooldown
            with open(health, encoding="utf-8") as fh:
                doc = json.load(fh)
            self.assertEqual(doc["other"], {"keep": 1})
            flag = doc["savings_missing"]
            self.assertEqual(flag["session"], self.sid)
            self.assertIsInstance(flag["since"], float)
            self.assertIn("no windows block after rebuild", flag["detail"])
            self.assertIn("$2.00", flag["detail"])
            self.assertIsNone(flag["hook_repair"])
            self.assertIsNone(flag["row"])
            cfg = plain_cfg()
            cfg["summary"]["session_rebuild_cooldown_s"] = 0
            from unittest import mock
            with mock.patch.object(config, "load", return_value=cfg):   # the child loads its own
                self._sample(cfg)
            self.assertEqual(rb.call_count, 1)  # 3.24 T10: past the cooldown, no ledger change
            from pa import db, summary as summary_mod
            conn = db.connect()
            conn.execute("INSERT INTO turns(msg_id, session_id, account, ts, model, cost_usd, kind)"
                         " VALUES('m2', ?, ?, ?, 'claude-opus-4-6', 1.0, 'api')",
                         (self.sid, self.ACCT, summary_mod._iso(time.time() - 60)))
            conn.commit()
            db.close(conn)
            with mock.patch.object(config, "load", return_value=cfg):
                self._sample(cfg)
            self.assertEqual(rb.call_count, 2)  # a new turn: once per change
            with open(health, encoding="utf-8") as fh:
                self.assertEqual(json.load(fh)["savings_missing"]["since"], flag["since"])


class RatioSessionLineTest(LedgerCase):
    """T31: end to end, a young 7d instance past fit.ratio_min_pct prices sessions by meter/cost."""

    ACCT = "dev@example.com"
    OTHER = "ratio-other-0000-0000-000000000002"

    def _build(self, pct):
        from pa import db, summary as summary_mod
        conn = db.connect()
        db.init_schema(conn)
        now = time.time()
        resets = int(now + 6 * 86400)              # 7d instance started a day ago
        conn.execute("INSERT OR IGNORE INTO accounts (email) VALUES (?)", (self.ACCT,))
        for i, p in enumerate((pct / 2.0, pct)):   # few samples: the instance is young
            conn.execute("INSERT INTO utilization(ts, account, session_id, window, pct, resets_at)"
                         " VALUES(?, ?, ?, 'seven_day', ?, ?)",
                         (summary_mod._iso(now - 1800 + i * 600), self.ACCT, self.sid, p, resets))
        for sid, cost in ((self.sid, 30.0), (self.OTHER, 10.0)):
            conn.execute("INSERT INTO sessions(session_id, account, project, cwd, started)"
                         " VALUES(?, ?, ?, ?, ?)",
                         (sid, self.ACCT, self.project, self.project, summary_mod._iso(now - 3600)))
            conn.execute("INSERT INTO turns(msg_id, session_id, account, ts, model, cost_usd, kind)"
                         " VALUES(?, ?, ?, ?, ?, ?, 'api')",
                         (sid + "_m1", sid, self.ACCT, summary_mod._iso(now - 1200),
                          "claude-opus-4-6", cost))
        conn.commit()
        summary_mod.rebuild(conn, self.cfg)
        db.close(conn)
        with open(paths.summary_path(), encoding="utf-8") as fh:
            return json.load(fh)["accounts"][self.ACCT]["windows"]["seven_day"]

    def _session(self, sid):
        self.payload["session_id"] = sid
        found = [l for l in self.lines() if "Session:" in l]
        return found[0] if found else ""

    def test_ratio_prices_each_session_share_of_meter(self):
        win = self._build(20.0)
        self.assertEqual(win["fit_method"], "ratio")
        # ppd = 0.20 / $40: $30 -> 15%, $10 -> 5%, sum = the meter's 20
        self.assertRegex(self._session(self.sid), r"15%/\S+ of 7d")
        self.assertRegex(self._session(self.OTHER), r"5%/\S+ of 7d")

    def test_below_ratio_min_no_ratio(self):
        win = self._build(3.0)
        self.assertNotEqual(win["fit_method"], "ratio")


# --------------------------------------------------------------------------- issue #10: row switches

class RowSwitchTest(LedgerCase):
    """issue #10: one switch per row (pace, session, project, account); every other part always shows."""

    def setUp(self):
        super().setUp()
        now = time.time()
        self.payload["rate_limits"] = {
            "five_hour": {"used_percentage": 20, "resets_at": now + 3600},
            "seven_day": {"used_percentage": 45,
                          "resets_at": now + (statusline.DEFAULT_WINDOW_S - 4.8 * 86400)}}
        weeks = {"cost_used": 50.0, "cost_saved_measured": 80.0,
                 "weeks_used": 1.5, "weeks_saved": 2.5}
        project = {
            "label": "demo",
            "by_account": {"dev@example.com": {
                "pct_used": {"five_hour": 20.0, "seven_day": 11.0},
                "cost_saved_measured": {"five_hour": 3.0, "seven_day": 6.0}},
                "other@example.com": {"pct_used": {"five_hour": 1.0, "seven_day": 1.0}}},
            "period": dict(weeks, weeks_used=0.5, weeks_saved=0.8),
            "lifetime": weeks,
        }
        write_json(paths.summary_path(), {
            "schema": 1,
            "accounts": {"dev@example.com": {
                "label": "win", "period": dict(weeks), "lifetime": dict(weeks),
                "windows": {
                    "five_hour": {"pct_saved": 21.0, "pct_last": 19.0, "fit_quality": "ok",
                                  "pct_per_dollar": 0.05},
                    "seven_day": {"pct_saved": 6.0, "pct_last": 1.0, "fit_quality": "ok",
                                  "pct_per_dollar": 0.02, "cost_in_window": 100.0,
                                  "cost_saved_measured": 200.0}}}},
            "sessions": {self.sid: {"account": "dev@example.com", "saved_measured": 0.0}},
            "projects": {statusline._project_key(self.project): project}})

    def _line(self, label, cfg):
        statusline._JSON_CACHE.clear()
        found = [l for l in statusline.render(self.payload, cfg).split("\n") if label in l]
        return found[0] if found else None

    def test_default_keeps_every_piece(self):
        cfg = plain_cfg()
        cfg["statusline"]["max_width"] = 400
        pace, project = self._line("Pace:", cfg), self._line("Project:", cfg)
        self.assertIn("/day used", pace)
        for piece in ("of 5h", "of 7d", "month", "lifetime", "fewer", "longer"):
            self.assertIn(piece, project)
        self.assertIsNotNone(self._line("Account:", cfg))

    def test_row_keys_hide_whole_rows(self):
        """issue #10: one key per row hides it whole."""
        cfg = plain_cfg()
        cfg["statusline"]["max_width"] = 400
        cfg["statusline"]["show"] = {"session_line": False, "project_line": False,
                                     "account_line": False}
        for label in ("Session:", "Project:", "Account:"):
            self.assertIsNone(self._line(label, cfg), label)
        self.assertIsNotNone(self._line("Pace:", cfg))

    def test_old_part_keys_and_fewer_numbers_do_nothing(self):
        cfg = plain_cfg()
        cfg["statusline"]["max_width"] = 400
        cfg["statusline"]["fewer_numbers"] = True
        cfg["statusline"]["show"] = {"month": False, "model": False, "alerts": False}
        self.assertIn("month", self._line("Project:", cfg))
        self.assertIsNotNone(self._line("Account:", cfg))

class ReleaseLineTest(LedgerCase):
    """3.28.1 T14: the 8-hour check's release, green, directly above the model line, in two stages."""

    def setUp(self):
        super().setUp()
        from unittest import mock
        self.pa3 = os.path.join(self.tmp, "pa3")
        os.makedirs(self.pa3)
        patcher = mock.patch.object(paths, "install_dir", return_value=self.pa3)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.installed("3.28.1")

    def installed(self, version):
        with open(os.path.join(self.pa3, "VERSION"), "w", encoding="utf-8") as fh:
            fh.write("version: %s\ngit: abc\n" % version)

    def release(self, doc):
        write_json(os.path.join(self.project, ".run", "mod", "release.json"), doc)

    def test_waits_for_the_task_then_installed_above_the_model_line(self):
        self.release({"version": "3.28.2", "kind": "hotfix"})
        out = self.lines()
        model = statusline._line1(self.payload, None, self.cfg, statusline.sl_config(self.cfg), time.time())
        i = out.index("⬆ Project Architect 3.28.2 hotfix · installs at the next safe point")
        self.assertEqual(out[i + 1].split(" ")[0], model.split(" ")[0])
        self.installed("3.28.2")
        self.assertIn("⬆ Project Architect 3.28.2 hotfix installed · /exit, then claude --continue (not /clear)", self.lines())

    def test_installing_while_the_run_goes_then_installed(self):
        """3.28.5 T18: the run going (release record or run marker) reads installing, even past VERSION; then installed."""
        self.release({"version": "3.28.2", "kind": "hotfix", "state": "install"})
        self.assertIn("⬆ Project Architect 3.28.2 hotfix · installs at the next safe point", self.lines())
        self.release({"version": "3.28.2", "kind": "hotfix", "state": "running"})
        self.installed("3.28.2")                # the run already copied VERSION
        self.assertIn("⬆ Project Architect 3.28.2 hotfix installing · please wait", self.lines())
        self.release({"version": "3.28.2", "kind": "hotfix", "state": "install"})
        marker = os.path.join(self.project, ".run", "mod", "update.json")
        write_json(marker, {"state": "running", "at": time.time() - 60})
        self.assertIn("⬆ Project Architect 3.28.2 hotfix installing · please wait", self.lines())
        write_json(marker, {"state": "running", "at": time.time() - 3600})   # stale: not running
        # 3.35.2: `install` waits for this project's clean stop though the machine has it (another project's update)
        self.assertIn("⬆ Project Architect 3.28.2 hotfix · installs at the next safe point", self.lines())
        self.assertFalse(any("/exit" in ln for ln in self.lines()))
        write_json(marker, {"state": "done", "rc": 0, "at": time.time()})
        self.release({"version": "3.28.2", "kind": "hotfix", "state": "installed"})
        self.assertIn("⬆ Project Architect 3.28.2 hotfix installed · /exit, then claude --continue (not /clear)", self.lines())

    def test_refused_update_red(self):
        """3.36: an update refused (its source or newest release failed the signature check): red, no version."""
        self.release({"state": "refused", "why": "v3.36.1 did not verify as a PA3 release (it is not signed)"})
        colored = statusline.render(self.payload, config.defaults())
        self.assertIn(statusline.RED + "⬆ PA3 update refused · it failed PA3's release check (ask Claude)", colored)

    def test_a_failed_public_scan_is_held_yellow_and_a_long_wait_says_so(self):
        """3.36.10: a release whose public scan failed is held (the next one that passes installs by itself), and a
        release that has waited a day for its scan says so; both yellow."""
        self.release({"state": "refused", "why": "v3.37.0: its public release scan did not pass (x)", "scan": True})
        colored = statusline.render(self.payload, config.defaults())
        self.assertIn(statusline.YELLOW + "⬆ PA3 update held · its release did not pass the public virus scan; the next "
                      "one that passes installs by itself", colored)
        self.assertNotIn("ask Claude", colored)
        self.release({"state": "waiting", "version": "3.37.0", "since": 1})
        self.assertIn("⬆ PA3 3.37.0 waits for its public virus scan (a day or more)", self.lines())

    def test_loading_while_the_mod_reloads_itself(self):
        """3.35 (GitHub #27): installed and the mod's own /reload-plugins queued: `loading`, no restart line."""
        self.installed("3.28.2")
        self.release({"version": "3.28.2", "kind": "hotfix", "state": "loading"})
        lines = self.lines()
        self.assertIn("⬆ Project Architect 3.28.2 hotfix installed · loading", lines)
        self.assertFalse(any("/exit" in ln for ln in lines))

    def test_checking_for_updates_while_the_start_check_runs(self):
        """3.29.2: the start hook's check under way reads checking; its answer, or an old note, shows nothing."""
        note = os.path.join(self.project, ".run", "mod", "start-check.json")
        write_json(note, {"session": "s", "at": time.time(), "update": False, "state": "checking"})
        self.assertIn("⬆ checking for updates…", self.lines())
        write_json(note, {"session": "s", "at": time.time(), "update": False, "state": "done"})
        self.assertFalse(any("checking for updates" in l for l in self.lines()))
        write_json(note, {"session": "s", "at": time.time() - 600, "update": False, "state": "checking"})
        self.assertFalse(any("checking for updates" in l for l in self.lines()))

    def test_installed_not_clear_in_red(self):
        """3.28.2 T16: the installed line is green but its "(not /clear)", red."""
        self.release({"version": "3.28.2", "kind": "hotfix"})
        self.installed("3.28.2")
        colored = statusline.render(self.payload, config.defaults())
        self.assertIn(statusline.GREEN + "⬆ Project Architect 3.28.2 hotfix installed · /exit, then claude --continue "
                      + statusline.RESET + statusline.RED + "(not /clear)" + statusline.RESET, colored)

    def test_not_now_available_until_the_next_restart(self):
        self.release({"version": "3.28.2", "kind": "hotfix", "state": "later"})
        self.assertIn("⬆ Project Architect 3.28.2 hotfix available · installs at your next restart", self.lines())

    def test_failed_update_red_until_updated(self):
        """3.32.5: a failed update reads red, manual update required, until PA3 reaches it (then the installed line)."""
        self.release({"version": "3.28.2", "kind": "hotfix", "state": "failed"})
        colored = statusline.render(self.payload, config.defaults())
        self.assertIn(statusline.RED + "⬆ Project Architect 3.28.2 update failed · manual update required (ask Claude)", colored)
        self.release({"state": "failed"})                    # a failed run whose release is unknown
        self.assertIn("⬆ Project Architect update failed · manual update required (ask Claude)", self.lines())
        self.release({"version": "3.28.2", "kind": "hotfix", "state": "failed"})
        self.installed("3.28.2")                             # updated by hand: the restart loads it
        self.assertIn("⬆ Project Architect 3.28.2 hotfix installed · /exit, then claude --continue (not /clear)", self.lines())

    def test_green_and_feature_update(self):
        self.release({"version": "3.29", "kind": "feature update"})
        colored = statusline.render(self.payload, config.defaults())
        self.assertIn(statusline.GREEN + "⬆ Project Architect 3.29 feature update · installs at the next safe point", colored)

    def test_hidden_without_a_release_or_after_the_restart(self):
        self.assertFalse(any(l.startswith("⬆") for l in self.lines()))
        self.release({})                       # the mod's start empties it
        self.assertFalse(any(l.startswith("⬆") for l in self.lines()))


class SessionWorkTest(LedgerCase):
    """3.28.7 T20: a mod-on session's context segment is ``<work>/∞``; every other session keeps ``<ctx>/<window>``."""

    def make_ledger(self):
        from pa import db
        conn = db.connect()
        db.init_schema(conn)
        sid = self.sid
        turns = [  # run, ts, input, cache_write, output, ctx
            (sid, "1", 10, 1000, 50, 1010), (sid, "2", 0, 200, 70, 1260),
            ("c1", "1", 5, 16000, 100, 16005), ("c1", "2", 0, 3000, 400, 19105),
            ("c2", "1", 5, 17000, 100, 17005), ("c3", "1", 5, 18000, 300, 18005),
            ("e1", "1", 0, 21000, 900, 21000)]
        for i, (run, ts, inp, cw, out, ctx) in enumerate(turns):
            db.upsert(conn, "turns", {"msg_id": "m%d" % i, "run_id": run, "session_id": sid, "ts": ts,
                                      "input": inp, "cache_write": cw, "output": out, "ctx": ctx, "kind": "api"})
        for run, kind, seed in (("c1", "pa-coder", 16005), ("c2", "pa-coder", 17005), ("c3", "pa-coder", None),
                                ("e1", "pa-expert", 21000)):
            db.upsert(conn, "agent_runs", {"run_id": run, "session_id": sid, "agent_type": kind, "seed_ctx": seed})
        return conn

    def model_line(self):
        return next(l for l in self.lines() if "Fable 5.1" in l)

    def test_duplicate_seeds_subtracted_once_per_type(self):
        from pa import db
        conn = self.make_ledger()
        try:
            work = statusline.session_work(conn, self.sid)
        finally:
            db.close(conn)
        fresh = 1010 + 200 + 16005 + 3000 + 17005 + 18005 + 21000
        last = 70 + 400 + 100 + 300 + 900        # each run's last output only
        self.assertEqual(work, fresh + last - 2 * 16005)   # three coders: two duplicate seeds; one expert: none

    def test_external_coders_count_as_the_sessions_own_type(self):
        """3.30: the counter takes in the external coders the session started (their own sessions, linked by
        parent_run_id with parent_source ext), their duplicate seeds subtracted as the type ext-coder; another
        session's external coder never counts."""
        from pa import db
        conn = self.make_ledger()
        try:
            for i, (xsid, parent, inp, cw, out, ctx) in enumerate(
                    (("x1", self.sid, 30000, 0, 800, 30000), ("x2", self.sid, 31000, 0, 900, 31000),
                     ("x3", "someone-else", 99000, 0, 9, 99000))):
                db.upsert(conn, "turns", {"msg_id": "x%d" % i, "run_id": xsid, "session_id": xsid, "ts": "1",
                                          "input": inp, "cache_write": cw, "output": out, "ctx": ctx, "kind": "api"})
                db.upsert(conn, "agent_runs", {"run_id": xsid, "session_id": xsid, "parent_run_id": parent,
                                               "parent_source": "ext", "agent_type": "pa-coder"})
            work = statusline.session_work(conn, self.sid)
        finally:
            db.close(conn)
        before = (1010 + 200 + 16005 + 3000 + 17005 + 18005 + 21000) + (70 + 400 + 100 + 300 + 900) - 2 * 16005
        self.assertEqual(work, before + (30000 + 800) + (31000 + 900) - 30000)   # x2's seed duplicates x1's

    def test_mod_on_shows_work_over_infinity(self):
        self.make_ledger().close()
        self.make_project(pa_json={"project": "demo", "phase_ends_dir": "phase-ends", "mod": "on"})
        statusline._JSON_CACHE.clear()
        statusline.sample(self.payload, self.cfg)          # queues the work job; the child runs in-process
        first = self.model_line()
        self.assertIn("46k/∞", first)                    # 77,995 entered - 32,010 duplicate coder seeds
        self.assertNotIn("472k/1M", first)
        self.assertNotIn(statusline.BAR_FULL, first)

    def test_mod_off_and_no_pa_json_keep_the_context_segment(self):
        self.assertIn("472k/1M", self.model_line())
        self.make_project(pa_json={"project": "demo", "phase_ends_dir": "phase-ends", "mod": "off"})
        self.assertIn("472k/1M", self.model_line())
        self.assertNotIn("/∞", self.model_line())


class ExternalLineTest(LedgerCase):
    """3.3 T8: the External line from the launcher's `.run/mod/<sid>/ext.json`, after Session."""

    EXT = {"runs": 2, "tokens": 2100000, "usd": 0.04,
           "models": {"deepseek/deepseek-v4": {"tokens": 2100000, "usd": 0.04}},
           "key": {"openrouter-deepseek": {"usage_first": 0.0, "usage": 0.03,
                                           "limit_remaining": 49.97, "at": 1}}}

    def ext(self, doc):
        write_json(os.path.join(self.project, ".run", "mod", self.sid, "ext.json"), doc)

    def external(self, cfg=None):
        return [l for l in self.lines(cfg) if l.startswith("External")]

    def test_absent_file_or_no_runs_no_line(self):
        self.make_project()
        self.assertEqual(self.external(), [])
        self.ext(dict(self.EXT, runs=0))
        self.assertEqual(self.external(), [])

    def test_running_coders_show_before_the_first_run_ends(self):
        """3.30: each running coder's live tally counts at once (a free model: $0); a stale one is a dead launcher's."""
        self.make_project()
        now = int(time.time())
        doc = {"live": {"T11.cG05": {"tokens": 1200000, "usd": 0.0, "at": now},
                        "T11.cG06": {"tokens": 300000, "usd": 0.0, "at": now - 600}}}
        self.ext(doc)
        self.assertEqual(self.external(), ["External · 1.2M tokens · $0.000 spent"])
        self.ext(dict(self.EXT, live={"T5.c3": {"tokens": 400000, "usd": 0.01, "at": now}}))
        self.assertEqual(self.external(), ["External · 2.5M tokens · $0.050 spent · $49.97 left"])
        self.ext({"live": {"T11.cG06": {"tokens": 300000, "usd": 0.0, "at": now - 600}}})
        self.assertEqual(self.external(), [])

    def test_tokens_spent_and_left(self):
        self.make_project()
        self.ext(self.EXT)
        self.assertEqual(self.external(), ["External · 2.1M tokens · $0.040 spent · $49.97 left"])
        self.ext(dict(self.EXT, usd=1.5, key={}))
        self.assertEqual(self.external(), ["External · 2.1M tokens · $1.50 spent"])

    def test_no_cap(self):
        self.make_project()
        key = dict(self.EXT["key"], other={"limit_remaining": None})
        self.ext(dict(self.EXT, key=key))
        self.assertEqual(self.external(), ["External · 2.1M tokens · $0.040 spent · no cap"])

    def test_an_older_files_leaked_ids_show_nothing(self):
        """3.36.14: the leak check is gone; a session file written before still holds `leaked`."""
        self.make_project()
        self.ext(dict(self.EXT, leaked=["a1b2"]))
        self.assertEqual(self.external(), ["External · 2.1M tokens · $0.040 spent · $49.97 left"])

    def test_line_cap_and_ungoverned(self):
        self.ext(self.EXT)
        self.assertEqual(self.external(), [])        # no pa.json: not governed
        self.make_project()
        cfg = plain_cfg()
        cfg["statusline"]["lines"] = 6
        self.assertEqual(self.external(cfg), [])
        self.assertEqual(len(self.external()), 1)

    def test_its_switch_hides_it(self):
        """3.39.0: statusline.show.external_line, as the four older rows have."""
        self.make_project()
        self.ext(self.EXT)
        cfg = plain_cfg()
        cfg["statusline"]["show"]["external_line"] = False
        self.assertEqual(self.external(cfg), [])
        self.assertEqual(len(self.external()), 1)


class GatewayLineTest(LedgerCase):
    """3.39.0 (GitHub #32): the Gateway line: this session's replies under a model that isn't Claude, tokens alone, from
    the child's work file (_write_work), after External; its own switch."""

    def work(self, gateway):
        write_json(statusline._work_path(self.sid), {"sid": self.sid, "work": 1000, "gateway": gateway, "ts": time.time()})

    def gateway(self, cfg=None):
        return [l for l in self.lines(cfg) if l.startswith("Gateway")]

    def test_the_line_and_none_without_such_work(self):
        self.make_project()
        self.assertEqual(self.gateway(), [])
        self.work(0)
        self.assertEqual(self.gateway(), [])
        self.work(2400000)
        self.assertEqual(self.gateway(), ["Gateway · 2.4M tokens"])

    def test_its_switch_and_the_credits_switch(self):
        self.make_project()
        self.work(2400000)
        cfg = plain_cfg()
        cfg["statusline"]["show"]["gateway_line"] = False
        self.assertEqual(self.gateway(cfg), [])
        cfg["statusline"]["show"]["credits_line"] = False      # the credits line's own test is in test_limits
        self.assertEqual(statusline.sl_config(cfg)["show"]["credits_line"], False)

    def test_the_work_file_carries_the_sum(self):
        from pa import db
        conn = db.connect()
        db.migrate(conn)
        for i, (model, account) in enumerate((("codex/gpt-6.3-astra", "a@example.com"), ("claude-opus-5-6", "a@example.com"),
                                              ("deepseek/deepseek-v4", "a@example.com"))):
            db.upsert_turn(conn, {"msg_id": "g%d" % i, "run_id": "r", "session_id": self.sid, "account": account, "model": model,
                                  "ts": "2026-12-25T10:00:0%dZ" % i, "input": 100, "output": 10, "cost_usd": 0.0, "kind": "api"})
        conn.commit()
        db.close(conn)
        statusline._write_work(self.sid)
        with open(statusline._work_path(self.sid), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["gateway"], 220)
