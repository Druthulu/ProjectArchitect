"""Tests for tools/pa_guard.py -- the guard (3.34 C1): progress, ETA, the status file, the stall stop (3.34.2: no
overrun stop)."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(PKG, "tools", "pa_guard.py")
sys.path.insert(0, os.path.join(PKG, "tools"))

import pa_guard as G  # noqa: E402

FIELDS = {"v", "cmd", "log", "pid", "started", "estimate", "updated", "state", "rc", "cores", "log_bytes",
          "progress", "levels", "progress_new", "output_new", "eta_s", "eta_basis", "last_line", "ended", "reason",
          "run", "guard_pid",   # 3.37.3
          "least_s"}            # 3.37.4


class ParseTest(unittest.TestCase):
    def test_pair_with_commas(self):
        p = G.parse_progress("  PROGRESS: 1,234/56,789 functions")
        self.assertEqual((p["n"], p["m"], p["left"], p["unit"]), (1234, 56789, None, None))
        self.assertEqual(p["text"], "1,234/56,789 functions")

    def test_left(self):
        p = G.parse_progress("PROGRESS: 3,200 files left")
        self.assertEqual((p["n"], p["m"], p["left"], p["unit"]), (None, None, 3200, "files"))

    def test_both_and_first_pair(self):
        p = G.parse_progress("PROGRESS: batch 2/10, 7/9 tests; 40 items left")
        self.assertEqual((p["n"], p["m"], p["left"], p["unit"]), (2, 10, 40, "items"))

    def test_not_progress(self):
        self.assertIsNone(G.parse_progress("progress: 2/10"))
        self.assertIsNone(G.parse_progress("built 2/10"))
        p = G.parse_progress("PROGRESS: warming up")
        self.assertEqual((p["n"], p["left"]), (None, None))


class EtaTest(unittest.TestCase):
    def test_estimate_without_points(self):
        self.assertEqual(G.compute_eta([], 600, 100), (500, "estimate"))
        self.assertEqual(G.compute_eta([], 600, 900), (None, None))     # 3.34.2: past it, no countdown

    def test_estimate_under_span(self):
        pts = [{"at": 1000, "n": 1, "m": 10, "left": None}, {"at": 1059, "n": 5, "m": 10, "left": None}]
        self.assertEqual(G.compute_eta(pts, 600, 100), (500, "estimate"))

    def test_pair_pace(self):
        pts = [{"at": 1000, "n": 10, "m": 100, "left": None}, {"at": 1030, "n": 15, "m": 100, "left": None},
               {"at": 1060, "n": 20, "m": 100, "left": None}]
        self.assertEqual(G.compute_eta(pts, 600, 100), (480, "progress"))   # 10 per 60 s, 80 to go

    def test_falling_left(self):
        pts = [{"at": 0, "n": None, "m": None, "left": 300}, {"at": 120, "n": None, "m": None, "left": 200}]
        self.assertEqual(G.compute_eta(pts, 600, 100), (240, "progress"))

    def test_no_pace_falls_back(self):
        pts = [{"at": 0, "n": 5, "m": 10, "left": None}, {"at": 120, "n": 5, "m": 10, "left": None}]
        self.assertEqual(G.compute_eta(pts, 600, 100), (500, "estimate"))

    def test_nested_pace_from_the_overall_fraction(self):
        """3.34.4 (bfm: `batches 0/3` and 18 h of estimate): the inner count's pace gives the time left."""
        fr = [(0, 0.10), (600, 0.15)]            # 5 % in 10 min
        self.assertEqual(G.compute_eta([], 99999, 600, fr), (10200, "progress"))  # 85 % at 0.5 %/min
        self.assertEqual(G.compute_eta([], 600, 100, fr[:1]), (500, "estimate"))


class LevelTest(unittest.TestCase):
    """3.34.4: nested PROGRESS counts, a level per label, outermost first."""

    def test_labels(self):
        self.assertEqual(G.parse_progress("PROGRESS: batches 2/7")["label"], "batches")
        self.assertEqual(G.parse_progress("PROGRESS: keys: 41/187")["label"], "keys")
        self.assertEqual(G.parse_progress("PROGRESS: 3/9 files")["label"], "files")
        self.assertEqual(G.parse_progress("PROGRESS: 300 rows left")["label"], "rows")
        self.assertEqual(G.parse_progress("PROGRESS: warming up")["label"], "")

    def test_levels_and_fraction(self):
        levels = []
        for line in ("PROGRESS: batches 1/4", "PROGRESS: keys 50/100"):
            G.take_level(levels, G.parse_progress(line))
        self.assertEqual([lv["label"] for lv in levels], ["batches", "keys"])
        self.assertAlmostEqual(G.overall_fraction(levels), 1.5 / 4)
        G.take_level(levels, G.parse_progress("PROGRESS: keys 100/100"))
        self.assertAlmostEqual(G.overall_fraction(levels), 2.0 / 4)
        # the outer count moves: the finished inner count is cleared until it prints again
        G.take_level(levels, G.parse_progress("PROGRESS: batches 2/4"))
        self.assertIsNone(levels[1]["n"])
        self.assertAlmostEqual(G.overall_fraction(levels), 2.0 / 4)     # one counted level: its own share
        G.take_level(levels, G.parse_progress("PROGRESS: keys 10/200"))
        self.assertAlmostEqual(G.overall_fraction(levels), 2.05 / 4)
        self.assertAlmostEqual(G.overall_fraction(levels[:1]), 2.0 / 4)
        self.assertIsNone(G.overall_fraction([]))

    def test_at_most_three_levels(self):
        levels = []
        for line in ("PROGRESS: a 1/2", "PROGRESS: b 1/2", "PROGRESS: c 1/2", "PROGRESS: d 1/2"):
            G.take_level(levels, G.parse_progress(line))
        self.assertEqual([lv["label"] for lv in levels], ["a", "b", "c"])
        self.assertAlmostEqual(G.overall_fraction(levels), (1 + (1 + 0.5) / 2) / 2)

    def levels_of(self, *lines):
        levels = []
        for line in lines:
            G.take_level(levels, G.parse_progress("PROGRESS: " + line))
        return [lv["text"] for lv in levels if lv.get("text")]

    def test_the_next_stage_takes_the_place_of_the_finished_ones(self):
        """3.39.1 (bfm's land.sh): one count after another; the fourth and the final checks had no place."""
        land = ("overlays 141/141", "base-units 418/418", "baseo-objects 4284/4284", "newo-objects 100/4284")
        self.assertEqual(self.levels_of(*land), ["newo-objects 100/4284"])
        self.assertEqual(self.levels_of(*land, "newo-objects 4284/4284", "final 3/9: linking"), ["final 3/9: linking"])
        self.assertEqual(self.levels_of("stages 8/8", "final 3/9: linking", "files 4/9"), ["final 3/9: linking", "files 4/9"])
        self.assertEqual(self.levels_of("300 rows left", "0 rows left", "final 1/9: linking"), ["final 1/9: linking"])

    def test_a_count_that_names_its_step(self):
        """3.39.2: its words change, its label doesn't: one count, one pace; an inner count clears with each step."""
        p = G.parse_progress("PROGRESS: final 13/22: checking 3/4 of the index")
        self.assertEqual((p["label"], p["n"], p["m"], p["text"]), ("final", 13, 22, "final 13/22: checking 3/4 of the index"))
        self.assertEqual(self.levels_of("final 1/9: linking", "files 4/4", "final 2/9: comparing the bytes"),
                         ["final 2/9: comparing the bytes"])

    def test_a_full_inner_count_is_no_next_stage(self):
        """bfm's tools check: the census's own counts fill inside a stage; then the checks after `stages 8/8`."""
        census = ("stages 0/8", "stages 1/8", "layouts 1115/1115", "stages 4/8", "readability 11023/11023", "stages 6/8",
                  "map-sites 411283/411283")
        self.assertEqual(self.levels_of(*census)[0], "stages 6/8")
        self.assertEqual(self.levels_of(*census, "stages 8/8", "final 1/22: linting"), ["final 1/22: linting"])


class PaceTest(unittest.TestCase):
    """3.37.4: the time left while the outermost count is 0, and once it moves."""

    def setUp(self):
        self.pace, self.levels, self.at = G.Pace(6000), [], 0

    def sample(self, *lines, step=15):
        """One sample `step` seconds later, its new lines read as the guard reads them."""
        self.at += step
        latest = None
        for line in lines:
            latest = dict(G.parse_progress("PROGRESS: " + line), at=self.at)
            G.take_level(self.levels, latest)
        return self.pace.add(latest, self.levels, self.at, self.at)

    def plans(self, last):
        """bfm's run full3: 374 plans once a round, about one in 21 s, then the keys land; 0/566 until then."""
        got = self.sample("keys 0/566", "rounds 0/1", "wide-plans 1/374")
        for n in range(2, last + 1):
            got = self.sample("wide-plans %d/374" % n, step=21)
        return got

    def test_outermost_at_zero_no_time_left_but_the_least(self):
        """It read 2,792 h: the counts multiplied. The plans alone need 1.9 h, less than the 2.25 h of pings left."""
        eta, basis, least = self.plans(53)
        self.assertEqual((eta, basis), (None, None))
        self.assertEqual(least, (374 - 53) * 21)
        self.assertLess(least, 30 * 270)

    def test_the_outermost_moves_only_what_follows_counts(self):
        """Kept, the points taken at 0 still read 493 h at `keys 181/566`: the inner counts never print again."""
        self.plans(107)
        eta, basis, least = self.sample("keys 1/566")
        self.assertIsNone(least)
        self.assertNotEqual(basis, "progress")          # one point: no pace yet, the estimate goes on
        for n in range(2, 182):
            eta, basis, least = self.sample("keys %d/566" % n, step=10)
        self.assertEqual((eta, basis, least), ((566 - 181) * 10, "progress", None))

    def test_the_first_keys_land_in_a_burst(self):
        """The plans' own points are no pace of the keys': 88 plans, then 120 keys, isn't 32 more of anything."""
        self.plans(107)
        self.assertNotEqual(self.sample("keys 120/566")[1], "progress")
        self.sample("keys 121/566", step=30)
        self.assertEqual(self.sample("keys 126/566", step=30), ((566 - 126) * 10, "progress", None))

    def test_a_count_printed_again_leaves_no_stale_pace(self):
        self.plans(60)
        self.sample("keys 1/566", "rounds 0/1")
        for n in range(2, 60):
            eta, basis, _ = self.sample("keys %d/566" % n, step=20)
        self.assertEqual((eta, basis), ((566 - 59) * 20, "progress"))

    def test_truly_nested(self):
        """`batches 0/7` with `keys 41/187`: at 0 nothing tells it from the other kind; from the first batch on, the whole."""
        self.sample("batches 0/7", "keys 1/187")
        for n in range(2, 42):
            eta, basis, least = self.sample("keys %d/187" % n)
        self.assertEqual((eta, basis, least), (None, None, (187 - 41) * 15))
        for n in range(42, 188):
            self.sample("keys %d/187" % n)
        self.sample("batches 1/7")
        for n in range(1, 42):
            eta, basis, least = self.sample("keys %d/187" % n)
        self.assertEqual((basis, least), ("progress", None))
        self.assertAlmostEqual(eta, (6 * 187 - 41) * 15, delta=30)

    def test_the_count_at_work_changes_or_starts_over(self):
        """Its points are dropped with it: no pace from another count's."""
        self.sample("keys 0/9", "rounds 0/4", "plans 1/20")
        for n in range(2, 11):
            least = self.sample("plans %d/20" % n)[2]
        self.assertEqual(least, 150)
        self.assertIsNone(self.sample("rounds 1/4")[2])             # the round moved: now `rounds` is at work
        for n in range(1, 11):
            least = self.sample("plans %d/20" % n)[2]
        self.assertEqual(least, (20 * 4 - 30) * 15)
        self.assertIsNone(self.sample("plans 1/20")[2])             # started over
        self.assertIsNone(self.sample("plans 2/20", step=30)[2])    # 30 s: no pace yet

    def test_a_count_that_stands_still(self):
        """bfm's `keys 181/566`, still for 9 minutes: the time left stood still with it. Now it grows, for a single count and
        for nested ones, and also when a reporter prints the same count again and again."""
        for first in (("keys 0/566",), ("keys 0/566", "rounds 0/1")):
            for again in ((), ("keys 180/566",)):
                self.pace, self.levels, self.at = G.Pace(6000), [], 0
                self.sample(*first)
                for n in range(9, 181, 9):
                    moving = self.sample("keys %d/566" % n)[0]
                still = [self.sample(*again)[0] for _ in range(36)]
                self.assertEqual(still[0], moving)                          # within a step it stays
                self.assertGreater(still[-1], 2 * moving)                   # 9 minutes on
                self.assertEqual(still, sorted(still))
                self.assertLess(self.sample("keys 300/566")[0], still[-1])  # it moves again

    def test_slow_steps_are_no_standstill(self):
        """`batches 2/5`, 40 min each: nothing new for 39 min is its own pace."""
        self.sample("batches 0/5")
        self.sample("batches 1/5", step=2400)
        self.sample("batches 2/5", step=2400)
        self.assertEqual(self.sample(step=2340), (7200, "progress", None))
        self.assertGreater(self.sample(step=2400)[0], 7200)

    def test_a_full_count_says_nothing_about_the_rest(self):
        """`keys 9/9` and the run goes on: no `<1m left` for hours, so its coder is handed over in time."""
        self.sample("keys 0/9")
        for n in range(1, 10):
            got = self.sample("keys %d/9" % n)
        self.assertEqual(got[:2], (0, "progress"))
        self.assertEqual(self.sample(step=600)[1], "estimate")
        self.assertEqual(self.sample(step=9000), (None, None, None))

    def test_the_next_stage_has_its_own_pace(self):
        """3.39.1: read as a share of the full count before it, the fifth of 20 steps had only the estimate."""
        self.sample("stages 0/8")
        for n in range(1, 9):
            self.sample("stages %d/8" % n, step=30)
        self.assertEqual(self.sample(step=600)[1], "estimate")
        self.assertEqual(self.sample("final 0/20: starting")[1], "estimate")         # it starts: no pace yet, none of the last one's
        for n in range(1, 6):
            got = self.sample("final %d/20: step %d in words" % (n, n), step=40)
        self.assertEqual(got, (15 * 40, "progress", None))
        self.assertGreater(self.sample(step=600)[0], 15 * 40)               # it stands still: the time left grows

    def test_four_stages_each_by_their_own_pace(self):
        """bfm's land.sh, its counts in their order: a slow stage after a fast one."""
        for word, total, step in (("overlays", 141, 5), ("base-units", 418, 5), ("baseo-objects", 400, 10), ("newo-objects", 400, 25)):
            for n in range(1, 101):
                got = self.sample("%s %d/%d" % (word, n, total), step=step)
            self.assertEqual(got, ((total - 100) * step, "progress", None), word)
            self.sample("%s %d/%d" % (word, total, total))

    def test_a_stage_with_counts_inside(self):
        """After a finished stage the 3.37.4 rules start afresh: at 0 only the least, then the overall pace."""
        self.sample("stages 8/8")
        self.sample("final 0/4: comparing", "items 0/10")
        for n in range(1, 11):
            got = self.sample("items %d/10" % n)
        self.assertEqual(got[:2], (None, None))
        self.sample("final 1/4: linting")
        for n in range(1, 6):
            got = self.sample("items %d/10" % n)
        self.assertEqual(got[1:], ("progress", None))
        self.assertAlmostEqual(got[0], (3 * 10 - 5) * 15, delta=1)

    def test_the_last_outer_step_counted_at_its_start(self):
        """`batches 3/3` printed as the third begins: the keys inside it still give a time left."""
        for b in range(1, 4):
            self.sample("batches %d/3" % b)
            for n in range(1, 11):
                got = self.sample("keys %d/20" % n)
        self.assertEqual(got, (10 * 15, "progress", None))

    def test_the_outermost_starts_over(self):
        self.sample("files 1/9", "rows 1/5")
        for n in range(2, 10):
            self.sample("files %d/9" % n, "rows 1/5")
        self.assertNotEqual(self.sample("files 1/9", "rows 1/5")[1], "progress")
        for n in range(2, 7):
            got = self.sample("files %d/9" % n, "rows 1/5", step=30)
        self.assertEqual(got[1], "progress")
        self.assertAlmostEqual(got[0], (9 - 6.2) * 30, delta=1)

    def test_nothing_moved_yet_and_a_single_count(self):
        self.assertEqual(self.sample("keys 0/566", "plans 0/9"), (None, None, None))
        self.pace, self.levels, self.at = G.Pace(6000), [], 0
        self.assertEqual(self.sample("keys 0/566"), (5985, "estimate", None))
        for n in range(1, 6):
            got = self.sample("keys %d/566" % n, step=30)
        self.assertEqual(got[1:], ("progress", None))


class ReminderTest(unittest.TestCase):
    """3.39.2: a run at work long past its last count tells its coder at the end."""

    def ended(self, quiet, *lines, **over):
        levels, p = [], None
        for line in lines:
            p = G.parse_progress("PROGRESS: " + line)
            G.take_level(levels, p)
        return dict({"run": "r1", "state": "done", "rc": 0, "started": 1000.0, "ended": 1883.0, "progress_new": 1883.0 - quiet,
                     "levels": levels, "progress": p}, **over)

    def test_when(self):
        census = ("stages 8/8",)
        said = G.reminder(self.ended(658, *census))
        self.assertEqual(len(said), 1)
        self.assertIn("full for the last 10m 58s of this run's 14m 43s", said[0])
        self.assertIn("PROGRESS: final <done>/<steps>: <what it does now, in plain words>", said[0])
        self.assertIsNone(G.PROGRESS_RE.match(said[0]))                                 # never read as a count itself
        for quiet, lines, over in ((299, census, {}),                                   # a short rest
                                   (658, ("stages 7/8",), {}),                          # not full: the row was yellow
                                   (658, ("a 1/2", "b 1/2", "c 2/2", "d 1/2"), {}),     # the newest has no level
                                   (658, census, {"state": "stopped"}), (658, census, {"state": "stalled"}),
                                   (658, (), {"progress_new": None}), (658, ("writing",), {})):
            self.assertEqual(G.reminder(self.ended(quiet, *lines, **over)), [], (quiet, lines, over))

    def test_it_comes_before_the_log_s_last_lines(self):
        """The command's last line stays the output's last."""
        with tempfile.TemporaryDirectory() as d:
            log = os.path.join(d, "w.log")
            with open(log, "w", encoding="utf-8", newline="\n") as fh:
                fh.write("all OK\n")
            G.write_status(log + ".guard.json", self.ended(658, "stages 8/8"))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(G.wait_run(log, False, "r1", 30, []), 0)
            rows = out.getvalue().splitlines()
            self.assertTrue(rows[0].startswith("pa_guard: rc 0 · 14m 43s · done"))
            self.assertTrue(rows[1].startswith("pa_guard: every count was full"))
            self.assertEqual(rows[2:], ["all OK"])


class RunTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="pa3-guard-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.log = os.path.join(self.dir, "sub", "run.log")

    def guard(self, code, *opts):
        args = [sys.executable, TOOL, "--log", self.log, "--grace", "1"] + list(opts) + ["--", sys.executable,
                                                                                         "-c", code]
        p = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                           timeout=60)
        with open(self.log + ".guard.json", encoding="utf-8") as fh:
            st = json.load(fh)
        with open(self.log, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        return p, st, text

    def test_rc_pass_through_and_status(self):
        p, st, _ = self.guard("import sys; print('hello'); print('last one'); sys.exit(3)",
                              "--estimate", "60", "--sample", "0.2")
        self.assertEqual(p.returncode, 3)
        self.assertEqual(set(st), FIELDS)
        self.assertEqual((st["v"], st["state"], st["rc"], st["estimate"]), (1, "done", 3, 60))
        self.assertEqual(st["last_line"], "last one")
        self.assertEqual(st["eta_basis"], "estimate")
        self.assertIsNone(st["reason"])
        self.assertGreaterEqual(st["ended"], st["started"])
        self.assertIn("-c", st["cmd"])
        status, rest = p.stdout.split("\n", 1)
        self.assertEqual(status, "pa_guard: status " + os.path.abspath(self.log) + ".guard.json")   # 3.34.2
        self.assertTrue(rest.startswith("pa_guard: rc 3 · "), p.stdout)
        self.assertIn("· done\n", p.stdout)
        self.assertIn("hello\nlast one\n", p.stdout)

    def test_its_output_redirected_into_its_own_log_appends(self):
        """3.34.3 (bfm: `… pa_guard.py --log X … -- … > X`): the guard's lines go to the log's end; the work's lines
        are never overwritten, and the tail is not written a second time."""
        os.makedirs(os.path.dirname(self.log))
        code = "print('first line of the work'); print('PROGRESS: batches 1/6'); print('last line of the work')"
        args = [sys.executable, TOOL, "--log", self.log, "--grace", "1", "--estimate", "60", "--sample", "0.2", "--",
                sys.executable, "-c", code]
        with open(self.log, "w") as shell_redirect:      # the shell's `>`: truncate, no append
            p = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=shell_redirect, stderr=subprocess.STDOUT,
                               timeout=60)
        with open(self.log, encoding="utf-8") as fh:
            rows = fh.read().splitlines()
        self.assertEqual(p.returncode, 0)
        self.assertEqual(rows[0], "pa_guard: status " + os.path.abspath(self.log) + ".guard.json")
        self.assertEqual(rows[1:4], ["first line of the work", "PROGRESS: batches 1/6", "last line of the work"])
        self.assertEqual(len(rows), 5, rows)
        self.assertTrue(rows[4].startswith("pa_guard: rc 0 · "), rows)

    def test_tail_lines(self):
        p, _, _ = self.guard("print('\\n'.join('line%d' % i for i in range(50)))",
                             "--estimate", "60", "--sample", "0.2", "--tail", "3")
        self.assertEqual(p.stdout.splitlines()[2:], ["line47", "line48", "line49"])

    def test_progress_in_status(self):
        _, st, _ = self.guard("import time; print('PROGRESS: 2/10 files'); time.sleep(1)",
                              "--estimate", "60", "--sample", "0.2")
        self.assertEqual((st["progress"]["n"], st["progress"]["m"]), (2, 10))
        self.assertEqual(st["progress"]["text"], "2/10 files")
        self.assertIsNotNone(st["progress"]["at"])
        self.assertGreaterEqual(st["progress_new"], st["started"])      # 3.36.11: when a count last changed

    def test_no_count_leaves_progress_new_empty(self):
        _, st, _ = self.guard("print('working')", "--estimate", "60", "--sample", "0.2")
        self.assertIsNone(st["progress_new"])
        self.assertIsNotNone(st["output_new"])                          # 3.39.1: its line is output all the same

    def test_output_new_is_the_last_new_text(self):
        """3.39.1: other lines and a line still being written count; a repeated count and silence don't."""
        run = ("--estimate", "60", "--sample", "0.2")
        code = "import time\nprint('PROGRESS: a 2/2')\nfor i in range(12):\n    print(%s); time.sleep(0.1)"
        _, st, _ = self.guard(code % "'check %d' % i", *run)
        self.assertGreater(st["output_new"], st["progress_new"] + 0.5)
        _, st, _ = self.guard(code % "'.', end='', flush=True", *run)
        self.assertGreater(st["output_new"], st["progress_new"] + 0.5)
        _, st, _ = self.guard(code % "'PROGRESS: a 2/2'", *run)
        self.assertEqual(st["output_new"], st["progress_new"])

    def test_nested_levels_in_status(self):
        """3.34.4: a run printing two counts keeps both, outermost first, in the status file's `levels`."""
        code = ("import time\nfor b in range(2):\n    print('PROGRESS: batches %d/2' % b)\n"
                "    for k in range(3):\n        print('PROGRESS: keys %d/3' % k); time.sleep(0.15)\n"
                "print('PROGRESS: batches 2/2')")
        _, st, _ = self.guard(code, "--estimate", "60", "--sample", "0.2")
        self.assertEqual([lv["label"] for lv in st["levels"]], ["batches"])      # keys cleared by the last batches line
        self.assertEqual(st["levels"][0]["text"], "batches 2/2")
        self.assertEqual(st["progress"]["label"], "batches")

    def test_stall(self):
        p, st, text = self.guard("import time; time.sleep(30)",
                                 "--estimate", "60", "--stall-min", "0.02", "--sample", "0.2")
        self.assertEqual(p.returncode, 124)
        self.assertIn("PA_GUARD STALL ", text)
        self.assertEqual((st["state"], st["rc"]), ("stalled", 124))
        self.assertEqual(st["reason"], "no CPU and no output for 0.02 min")
        self.assertIn("· stalled\n", p.stdout)

    def test_a_repeated_count_is_no_sign_of_life(self):
        """3.36.11 (bfm's side reporter: the same `batches`/`keys` lines appended every 90 s kept the log growing, so a
        stuck run never read as a stall): counts that repeat their last text, alternating labels included, are
        nothing new; an idle run printing only them stops as a stall."""
        code = ("import time\nwhile True:\n    print('PROGRESS: batches 1/4'); print('PROGRESS: keys 34/103')\n"
                "    time.sleep(0.1)")
        p, st, text = self.guard(code, "--estimate", "60", "--stall-min", "0.02", "--sample", "0.2")
        self.assertEqual(p.returncode, 124, text[-400:])
        self.assertIn("PA_GUARD STALL ", text)
        self.assertEqual(st["state"], "stalled")
        self.assertLess(st["progress_new"], st["ended"] - 1.0)           # the counts stopped changing early on

    def test_changing_counts_and_other_output_are_activity(self):
        """3.36.11: an idle run whose counts move, or that prints anything else, is no stall."""
        for line in ("'PROGRESS: keys %d/40' % i", "'compiled f%d' % i"):
            code = "import time\nfor i in range(40):\n    print(%s); time.sleep(0.1)" % line
            p, st, text = self.guard(code, "--estimate", "60", "--stall-min", "0.02", "--sample", "0.2")
            self.assertEqual(p.returncode, 0, text[-400:])
            self.assertNotIn("PA_GUARD STALL", text)

    def test_a_run_past_its_estimate_goes_on(self):
        """3.34.2 (the developer: "not force timelimits"): no overrun stop; a busy run three times its estimate ends
        on its own, with no ETA once the estimate is used up."""
        p, st, text = self.guard("import time\nt = time.time()\nwhile time.time() - t < 3: pass",
                                 "--estimate", "1", "--sample", "0.2")
        self.assertEqual(p.returncode, 0, text)
        self.assertNotIn("PA_GUARD", text)
        self.assertEqual((st["state"], st["rc"], st["reason"], st["eta_s"]), ("done", 0, None, None))
        # 3.36.12 (CI run 47688946875, macOS): the last sample's cores read 0.0 as the busy run ended (macOS drops an
        # exited process's CPU from the sum); that it was measured is what is checked
        self.assertIsNotNone(st["cores"])

    @unittest.skipIf(os.name == "nt", "POSIX process groups")
    def test_grandchild_stopped(self):
        pidfile = os.path.join(self.dir, "gc.pid")
        code = ("import subprocess, time; c = subprocess.Popen(['sleep', '30']); "
                "open(%r, 'w').write(str(c.pid)); time.sleep(30)" % pidfile)
        p, _, _ = self.guard(code, "--estimate", "60", "--stall-min", "0.02", "--sample", "0.2")
        self.assertEqual(p.returncode, 124)
        with open(pidfile) as fh:
            pid = int(fh.read())
        self.assertTrue(_gone(pid), "grandchild %d still running" % pid)

    @unittest.skipIf(os.name == "nt", "POSIX sessions (Windows: the job object holds every descendant)")
    def test_a_busy_child_in_its_own_session_is_no_stall(self):
        """3.34.2 (bfm: its watchdog.py starts each batch with start_new_session=True, the guard read 0.001 cores
        and stopped the run as a stall): the grandchild's CPU counts, so a silent busy run goes on to its end."""
        code = ("import subprocess, sys; subprocess.Popen([sys.executable, '-c', 'import time\\nt = time.time()\\n"
                "while time.time() - t < 3: pass'], start_new_session=True).wait()")
        p, st, text = self.guard(code, "--estimate", "60", "--stall-min", "0.02", "--sample", "0.2")
        self.assertEqual(p.returncode, 0, text)      # unseen CPU would stop it as a stall within 1.2 s
        self.assertNotIn("PA_GUARD STALL", text)
        # 3.36.12 (CI run 47684598894, macOS): no check of the last sample's cores: macOS drops an exited child's CPU
        # from the sum, so a sample taken as the busy child ends reads 0.0 (the run itself was right)

    @unittest.skipIf(os.name == "nt", "POSIX sessions (Windows: the job object holds every descendant)")
    def test_a_child_in_its_own_session_is_stopped_with_the_run(self):
        """3.34.2: a stop (here TaskStop's TERM) reaches the run's process outside its group too."""
        import signal
        code = ("import os, subprocess, time; c = subprocess.Popen(['sleep', '30'], start_new_session=True); "
                "open(%(pidfile)r + '.tmp', 'w').write('%%d %%d' %% (os.getpid(), c.pid)); "
                "os.replace(%(pidfile)r + '.tmp', %(pidfile)r); time.sleep(30)")
        rc, st, _, pids = self.start_and_signal(code, signal.SIGTERM)
        self.assertEqual((rc, st["state"]), (143, "stopped"))
        for pid in pids:
            self.assertTrue(_gone(pid), "process %d still running" % pid)

    def start_and_signal(self, code, sig, **kw):
        """Starts the guard on `code`, waits for the child's pid file, sends `sig` to the guard; returns its result."""
        pidfile = os.path.join(self.dir, "pids")
        code = code % {"pidfile": pidfile}
        args = [sys.executable, TOOL, "--log", self.log, "--grace", "1", "--estimate", "60", "--sample", "0.2",
                "--", sys.executable, "-c", code]
        p = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)
        deadline = time.time() + 20
        while not (os.path.exists(pidfile) and os.path.getsize(pidfile)) and time.time() < deadline:
            time.sleep(0.05)
        self.assertTrue(os.path.exists(pidfile), "the child never started")
        os.kill(p.pid, sig)
        out, _ = p.communicate(timeout=30)
        with open(self.log + ".guard.json", encoding="utf-8") as fh:
            st = json.load(fh)
        with open(self.log, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        with open(pidfile) as fh:
            pids = [int(x) for x in fh.read().split()]
        return p.returncode, st, text, pids

    @unittest.skipIf(os.name == "nt", "POSIX signals and process groups")
    def test_sigterm_stops_the_group(self):
        import signal
        code = ("import os, subprocess, time; c = subprocess.Popen(['sleep', '30']); "
                "open(%(pidfile)r + '.tmp', 'w').write('%%d %%d' %% (os.getpid(), c.pid)); "
                "os.replace(%(pidfile)r + '.tmp', %(pidfile)r); time.sleep(30)")
        rc, st, text, pids = self.start_and_signal(code, signal.SIGTERM)
        self.assertEqual(rc, 143)
        self.assertEqual((st["state"], st["rc"], st["reason"]), ("stopped", 143, "stopped by a request"))
        self.assertIsNotNone(st["ended"])
        self.assertRegex(text, r"PA_GUARD STOPPED \d+s: stopped by a signal \(SIGTERM\)")
        for pid in pids:
            self.assertTrue(_gone(pid), "process %d still running" % pid)

    @unittest.skipIf(os.name != "nt", "Windows Ctrl+Break")
    def test_ctrl_break_stops_the_run(self):
        import signal
        code = ("import os, time; open(%(pidfile)r + '.tmp', 'w').write(str(os.getpid())); "
                "os.replace(%(pidfile)r + '.tmp', %(pidfile)r); time.sleep(30)")
        rc, st, text, _ = self.start_and_signal(code, signal.CTRL_BREAK_EVENT,
                                                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
        self.assertEqual(rc, 128 + signal.SIGBREAK)
        self.assertEqual((st["state"], st["rc"], st["reason"]), ("stopped", rc, "stopped by a request"))
        self.assertIn("PA_GUARD STOPPED ", text)
        self.assertIn("(SIGBREAK)", text)


class HandoverTest(unittest.TestCase):
    """3.37.3: a run changes hands; a waiting shell that dies without a release still takes the run with it."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="pa3-guard-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.log = os.path.join(self.dir, "run.log")
        self.addCleanup(self.tool, "--stop")

    def tool(self, *args):
        return subprocess.run([sys.executable, TOOL] + list(args) + [self.log], stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, encoding="utf-8", timeout=60)

    def status(self):
        end = time.time() + 2                     # 3.40.0: a file read while the guard rewrites it is read again
        while os.path.exists(self.log) and time.time() < end:
            try:
                with open(self.log + ".guard.json", encoding="utf-8") as fh:
                    return json.load(fh)
            except (OSError, ValueError):
                time.sleep(0.05)
        return {}

    def until(self, want, secs=20):
        end = time.time() + secs
        while time.time() < end and not want():
            time.sleep(0.05)
        self.assertTrue(want(), self.status())

    def shell(self, *args):
        p = subprocess.Popen([sys.executable, TOOL] + list(args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, encoding="utf-8")
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        return p

    def run_for(self, secs, rc=0):
        code = ("import sys, time\nfor i in range(%d):\n    print('PROGRESS: ticks %%d/%d' %% (i + 1)); time.sleep(0.1)\n"
                "sys.exit(%d)" % (secs * 10, secs * 10, rc))
        p = self.shell("--log", self.log, "--estimate", "60", "--sample", "0.2", "--grace", "1", "--", sys.executable, "-c", code)
        self.until(lambda: self.status().get("progress"))
        return p

    def test_released_then_waited_for(self):
        coder = self.run_for(12, rc=3)                                   # 3.40.0: was 6 s, over before the checks under load
        r = self.tool("--release")
        self.assertEqual((r.returncode, "goes on by itself" in r.stdout), (0, True), r.stdout)
        self.assertEqual(coder.wait(timeout=20), 0)                      # its shell ended
        self.assertIn("pa_guard: released, the run goes on", coder.stdout.read())
        time.sleep(3)                                                    # longer than a dead shell is given
        self.assertEqual(self.status()["state"], "running")
        w = self.tool("--wait")
        self.assertEqual(w.returncode, 3, w.stdout)                      # the run's own code
        self.assertIn("PROGRESS: ticks 120/120", w.stdout)
        self.assertRegex(w.stdout, r"^pa_guard: status .*\.guard\.json\n(.*\n)?pa_guard: rc 3 ")
        self.assertEqual((self.status()["state"], self.status()["rc"]), ("done", 3))
        self.assertEqual([f for f in os.listdir(self.dir) if f.endswith((".wait", ".release", ".stop"))], [])

    def test_taken_over_without_a_release(self):
        coder = self.run_for(15)                                         # 3.40.0: was 5 s, over before the handover under load
        expert = self.shell("--wait", self.log)
        self.assertEqual(coder.wait(timeout=30), 0)
        self.assertIn("handed over", coder.stdout.read())
        self.assertEqual(expert.wait(timeout=60), 0)

    def test_a_killed_shell_stops_the_run(self):
        coder = self.run_for(30)
        pid = self.status()["pid"]
        coder.kill()
        coder.wait()
        self.until(lambda: self.status()["state"] != "running", 20)
        self.assertEqual((self.status()["state"], self.status()["reason"]), ("stopped", "its shell was stopped"))
        self.until(lambda: not G.pid_alive(pid), 20)

    def test_restarted_at_once_on_the_same_log(self):
        """A stopped shell and a new start right after it: the first run is gone before the second begins."""
        first = self.run_for(30)
        old = self.status()
        first.kill()
        first.wait()
        second = self.run_for(2)
        self.until(lambda: self.status().get("run") not in (None, old["run"]))
        self.assertFalse(G.pid_alive(old["pid"]) or G.pid_alive(old["guard_pid"]))
        self.assertEqual(second.wait(timeout=20), 0)
        self.assertEqual(self.status()["state"], "done")

    def test_no_second_run_on_a_busy_log(self):
        self.run_for(30)
        for released in (False, True):
            if released:
                self.tool("--release")
            r = subprocess.run([sys.executable, TOOL, "--log", self.log, "--estimate", "5", "--", sys.executable, "-c", "print(1)"],
                               stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=30)
            self.assertEqual((r.returncode, "a run is at work on this log" in r.stdout), (2, True), r.stdout)
        self.assertEqual(self.status()["state"], "running")

    def test_the_new_shell_owns_the_run(self):
        self.run_for(30)
        self.tool("--release")
        expert = self.shell("--wait", self.log)
        self.until(lambda: not os.path.exists(self.log + ".guard.release"))
        expert.kill()
        expert.wait()
        self.until(lambda: self.status()["state"] == "stopped", 20)

    def test_stop_and_nothing_at_work(self):
        coder = self.run_for(30)
        self.assertIn("stopped", self.tool("--stop").stdout)
        self.assertEqual(coder.wait(timeout=30), 143)
        for ask in ("--release", "--stop"):
            r = self.tool(ask)
            self.assertEqual((r.returncode, "no run is at work" in r.stdout), (1, True))
        self.assertEqual(self.tool("--wait").returncode, 143)            # ended meanwhile: its answer all the same


def _gone(pid):
    deadline = time.time() + 3
    while time.time() < deadline:
        try:
            with open("/proc/%d/stat" % pid) as fh:
                if fh.read().rsplit(")", 1)[1].split()[0] == "Z":
                    return True
        except OSError:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return True
            except PermissionError:
                pass
        time.sleep(0.1)
    return False


if __name__ == "__main__":
    unittest.main()
