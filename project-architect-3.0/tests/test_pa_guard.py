"""Tests for tools/pa_guard.py -- the guard (3.34 C1): progress, ETA, the status file, the stall stop (3.34.2: no
overrun stop)."""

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
          "progress", "levels", "progress_new", "eta_s", "eta_basis", "last_line", "ended", "reason"}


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
        fr = [{"at": 0, "f": 0.10}, {"at": 600, "f": 0.15}]            # 5 % in 10 min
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
        self.assertIsNone(G.overall_fraction(levels))                   # one counted level: no nested fraction
        G.take_level(levels, G.parse_progress("PROGRESS: keys 10/200"))
        self.assertAlmostEqual(G.overall_fraction(levels), 2.05 / 4)
        self.assertIsNone(G.overall_fraction(levels[:1]))

    def test_at_most_three_levels(self):
        levels = []
        for line in ("PROGRESS: a 1/2", "PROGRESS: b 1/2", "PROGRESS: c 1/2", "PROGRESS: d 1/2"):
            G.take_level(levels, G.parse_progress(line))
        self.assertEqual([lv["label"] for lv in levels], ["a", "b", "c"])
        self.assertAlmostEqual(G.overall_fraction(levels), (1 + (1 + 0.5) / 2) / 2)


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
