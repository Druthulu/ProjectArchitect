"""3.39.3: the order a plan's tasks run in: one rule in the plan tool, the status line and the mod (order.vectors.ts), and a
task put elsewhere in the plan.

    python -m unittest discover -s project-architect-3.0/tests -p test_plan_order.py
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
sys.path[:0] = [PKG, os.path.join(PKG, "tools")]

import plan_edit  # noqa: E402
from pa import config, statusline  # noqa: E402

HEAD = "# Phase 9 — order\nMilestone: it works.\n\n## Triage\n- (none)\n\n## Tasks\n"


def vectors():
    with open(os.path.join(PKG, "mod", "pa", "hooks", "order.vectors.ts"), encoding="utf-8") as handle:
        text = handle.read()
    return json.loads(text[text.index("= [") + 2:])


class OrderCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.plan = os.path.join(tmp.name, "plan.md")

    def write(self, rows):
        with open(self.plan, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(HEAD + "\n".join(rows) + "\n\n## Changes\n")

    def text(self):
        with open(self.plan, encoding="utf-8") as handle:
            return handle.read()

    def tool(self, *args):
        p = subprocess.run([sys.executable, "-X", "utf8", os.path.join(PKG, "tools", "plan_edit.py"), "--file", self.plan] + list(args),
                           cwd=self.dir, capture_output=True, text=True, encoding="utf-8")
        return p.returncode, (p.stdout + p.stderr).strip()

    def order(self, running=""):
        _, tasks, _ = plan_edit.parse(self.text())
        return [t.id for t in plan_edit.run_order(tasks, dict((t.id, t) for t in tasks), running)]


class OneOrder(OrderCase):
    def test_the_plan_tool_and_the_status_line_agree(self):
        for name, rows, running, want in vectors():
            with self.subTest(name):
                self.write(rows)
                self.assertEqual(self.order(running), want)
                scan = statusline.scan_phase_plan(self.plan)
                self.assertEqual(statusline._run_order(scan["tasks"], running), want)
                if not running:
                    self.assertEqual(scan["next"], (want or [None])[0])

    def test_next_picks_them_in_that_order(self):
        """The pick itself, task after task, each done before the next."""
        for name, rows, running, want in vectors():
            if running:
                continue
            with self.subTest(name):
                self.write(rows)
                got = []
                for _ in range(len(want) + 1):
                    pick = json.loads(self.tool("next", "--brief", "--json")[1])
                    if pick["kind"] != "task":
                        break
                    got.append(pick["task"]["id"])
                    self.assertEqual(self.tool("set-status", got[-1], "done")[0], 0)
                self.assertEqual(got, want)


class Move(OrderCase):
    ROWS = ["- T1 | done | pa-expert | title: a | done-when: d", "- T2 | next | pa-expert | title: b | done-when: d", "  its second line",
            "- T3 | next | pa-expert | title: c | done-when: d", "- T4 | queued | pa-expert | title: d | done-when: d | deps: T3",
            "- T5 | queued | pa-expert | title: e | done-when: d", "- T6 | blocked | pa-expert | title: f | done-when: d"]

    def setUp(self):
        super().setUp()
        self.write(self.ROWS)
        self.assertEqual(self.order(), ["T2", "T3", "T4", "T5"])

    def test_it_runs_where_it_is_put(self):
        for args, want in ((("T5", "--after", "T2"), ["T2", "T5", "T3", "T4"]), (("T5", "--before", "T2"), ["T5", "T2", "T3", "T4"]),
                           (("T5", "--after", "T1"), ["T5", "T2", "T3", "T4"]), (("T2", "--after", "T3"), ["T3", "T2", "T4", "T5"]),
                           (("T2", "--after", "T5"), ["T3", "T4", "T5", "T2"]), (("T5", "--before", "T4"), ["T2", "T3", "T5", "T4"])):
            with self.subTest(args):
                self.write(self.ROWS)
                rc, out = self.tool("move", *args, "--by", "partner", "--why", "agreed")
                self.assertEqual(rc, 0, out)
                self.assertEqual(self.order(), want)
                text = self.text()
                self.assertIn("partner: %s moved %s %s — agreed" % (args[0], args[1][2:], args[2]), text)
                self.assertIn("title: b | done-when: d\n  its second line\n", text)       # a task's lines stay together
                self.assertEqual(sorted(x[:4] for x in text.splitlines() if x.startswith("- T")), ["- T%d" % n for n in range(1, 7)])
                self.assertIn("OK", self.tool("lint")[1])

    def test_refused_and_nothing_written(self):
        before = self.text()
        for args, why in ((("T9", "--after", "T2"), "no task T9"), (("T2", "--after", "T9"), "no task T9"),
                          (("T2", "--after", "T2"), "itself"), (("T1", "--after", "T2"), "T1 is done"),
                          (("T2", "--before", "T1"), "nothing can run before it"), (("T4", "--before", "T3"), "a dependency"),
                          (("T3", "--after", "T4"), "a dependency"), (("T2",), "required"),
                          (("T2", "--after", "T3", "--before", "T5"), "not allowed")):
            rc, out = self.tool("move", *args)
            self.assertNotEqual(rc, 0, args)
            self.assertIn(why, out)
            self.assertEqual(self.text(), before, args)

    def test_a_blocked_task_stays_blocked(self):
        self.assertIn("(status blocked)", self.tool("move", "T6", "--before", "T2")[1])
        self.assertEqual(self.order(), ["T2", "T3", "T4", "T5"])

    def test_an_added_task_runs_where_it_is_put(self):
        """bfm: each task added in front needed a second call to mark it, and still ran by its number."""
        for args, want in ((("--after", "T2"), ["T2", "T7", "T3", "T4", "T5"]), (("--after", "T4"), ["T2", "T3", "T4", "T7", "T5"]),
                           ((), ["T2", "T3", "T4", "T5", "T7"])):
            self.write(self.ROWS)
            self.assertEqual(self.tool("add-task", "--title", "g", "--done-when", "d", *args)[0], 0)
            self.assertEqual(self.order(), want, args)


class Listed(OrderCase):
    """The status line's three task lines: the running one, then what runs next."""

    def lines(self, rows, running):
        cur = os.path.join(self.dir, "phase-ends", "current")
        os.makedirs(cur, exist_ok=True)
        os.makedirs(os.path.join(self.dir, ".run"), exist_ok=True)
        os.makedirs(os.path.join(self.dir, ".claude"), exist_ok=True)
        self.plan = os.path.join(cur, "PHASE_" + "PLAN.md")
        self.write(rows)
        for rel, doc in ((".run/status.json", {"phase": "9", "task": running, "kind": "task"}), (".claude/pa.json", {"mod": "on"})):
            with open(os.path.join(self.dir, rel), "w", encoding="utf-8") as handle:
                json.dump(doc, handle)
        out = statusline.render({"session_id": "s1", "cwd": self.dir, "workspace": {"current_dir": self.dir, "project_dir": self.dir}},
                                dict(config.defaults(), colors=False))
        return [ln.split()[0] for ln in out.splitlines() if ln[:1] == "T" and ln[1:2].isdigit()]

    def test_what_runs_next_is_listed_next(self):
        t = "- %s | %s | pa-expert | title: x | done-when: d"
        rows = [t % r for r in (("T42", "queued"), ("T23", "blocked"), ("T40", "next"), ("T37", "queued"), ("T36", "next"))]
        self.assertEqual(self.lines(rows, "T40"), ["T40", "T36", "T42"])
        self.assertEqual(self.lines(rows[:3], "T40"), ["T40", "T42", "T23"])       # nothing else can run: the blocked one


if __name__ == "__main__":
    unittest.main()
