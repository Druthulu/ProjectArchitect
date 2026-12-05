"""Tests for tools/pa_park.py -- an agent waits at a safe point while a PA3 update installs and reloads (3.36.7)."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(PKG, "tools", "pa_park.py")
sys.path.insert(0, os.path.join(PKG, "tools"))

import pa_park as P  # noqa: E402


def write_park(root, doc):
    path = os.path.join(root, ".run", "mod", "park.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


class VerdictTest(unittest.TestCase):
    def test_done_off_missing(self):
        now = 1_000_000_000_000
        self.assertEqual(P.verdict({"version": "3.36.8", "state": "done", "at": now}, now),
                         "The PA3 update is in (3.36.8). Go on with your work where you left it.")
        self.assertEqual(P.verdict({"version": "3.36.8", "state": "off", "at": now, "why": "the update failed"}, now),
                         "The PA3 update was put off (the update failed). Go on with your work where you left it.")
        self.assertEqual(P.verdict(None, now), "No PA3 update is waiting. Go on with your work.")

    def test_waiting_and_stale(self):
        now = 1_000_000_000_000
        self.assertIsNone(P.verdict({"version": "3.36.8", "state": "asked", "at": now - 60_000}, now))
        self.assertIsNone(P.verdict({"version": "3.36.8", "state": "installing", "at": now - 60_000}, now))
        self.assertEqual(P.verdict({"version": "3.36.8", "state": "installing", "at": now - 31 * 60_000}, now),
                         "The PA3 update was put off (PA3 stopped answering). Go on with your work where you left it.")


class RunTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="pa3park-")
        os.makedirs(os.path.join(self.root, ".claude"))
        with open(os.path.join(self.root, ".claude", "pa.json"), "w", encoding="utf-8") as fh:
            fh.write("{}\n")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def run_tool(self, *args, cwd=None):
        r = subprocess.run([sys.executable, TOOL, *args], cwd=cwd or self.root, capture_output=True, text=True,
                           encoding="utf-8", timeout=60)
        return r.returncode, r.stdout.strip()

    def test_waits_until_done_then_goes_on(self):
        now = int(time.time() * 1000)
        write_park(self.root, {"version": "3.36.8", "state": "installing", "at": now})
        timer = threading.Timer(1.0, write_park, (self.root, {"version": "3.36.8", "state": "done", "at": now + 1000}))
        timer.start()
        try:
            t0 = time.time()
            rc, out = self.run_tool("--max-wait", "20", "--poll", "0.1")
        finally:
            timer.cancel()
        self.assertEqual((rc, out), (0, "The PA3 update is in (3.36.8). Go on with your work where you left it."))
        self.assertGreaterEqual(time.time() - t0, 0.9)

    def test_time_limit_says_run_again(self):
        write_park(self.root, {"version": "3.36.8", "state": "asked", "at": int(time.time() * 1000)})
        rc, out = self.run_tool("--max-wait", "0.3", "--poll", "0.1")
        self.assertEqual((rc, out), (0, "PA3 is still installing. Run the same command again now."))

    def test_root_found_from_a_subfolder(self):
        sub = os.path.join(self.root, ".run", "3.45", "t22")
        os.makedirs(sub)
        write_park(self.root, {"version": "3.36.8", "state": "off", "at": int(time.time() * 1000), "why": "x"})
        rc, out = self.run_tool("--max-wait", "1", cwd=sub)
        self.assertEqual((rc, out), (0, "The PA3 update was put off (x). Go on with your work where you left it."))

    def test_nothing_waiting(self):
        rc, out = self.run_tool("--max-wait", "1")
        self.assertEqual((rc, out), (0, "No PA3 update is waiting. Go on with your work."))


if __name__ == "__main__":
    unittest.main()
