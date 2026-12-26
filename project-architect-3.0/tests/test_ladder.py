"""pa.install.ladder: presets, render, mismatches; agents written only through render (3.10.6 T2).

    cd project-architect-3.0 && python -m unittest tests.test_ladder -v
"""

import glob
import os
import re
import shutil
import sys
import tempfile
import unittest

PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PKG)

from pa.install import ladder  # noqa: E402


def pkg_text(agent):
    with open(os.path.join(PKG, "agents", agent + ".md"), "r", encoding="utf-8", newline="") as fh:
        return fh.read()


def diff_lines(a, b):
    la, lb = a.splitlines(), b.splitlines()
    return [(x, y) for x, y in zip(la, lb) if x != y], len(la) == len(lb)


class TestRender(unittest.TestCase):

    def test_max20_is_the_shipped_file(self):
        for agent in ladder.MANAGED:
            if agent == "pa-planner":       # 3.24 T17: the file holds the safe default, Opus at high
                continue
            self.assertEqual(ladder.render(agent, pkg_text(agent), "max20"), pkg_text(agent), agent)

    def test_rows(self):
        self.assertIsNone(ladder.row("expert-fable", "max20"))       # 3.25 T6a: pa-expert@high replaced it
        self.assertIsNone(ladder.row("pa-expert@low", "max20"))      # a variant the table lacks
        self.assertEqual(ladder.row("auditor", "max5"),
                         {"model": "claude-opus-5-6[1m]", "effort": "medium"})
        self.assertEqual(ladder.row("memory-curator", "pro"),
                         {"model": "claude-opus-5-6[1m]", "effort": "medium"})
        # 3.24 T17e: the curator is Opus 5.5 at medium on every tier; 3.37.0: so is the auditor (Ultra's was Fable)
        for preset in ("max20", "max5"):
            self.assertEqual(ladder.row("memory-curator", preset),
                             {"model": "claude-opus-5-6[1m]", "effort": "medium"}, preset)
            self.assertEqual(ladder.row("auditor", preset),
                             {"model": "claude-opus-5-6[1m]", "effort": "medium"}, preset)
        self.assertIsNone(ladder.row("coder-opus55", "max20"))
        self.assertIsNone(ladder.row("retriever-code@high", "max20"))  # an unmanaged type's variant

    def test_the_retrievers_row_is_their_files_own(self):
        for agent in ladder.RETRIEVERS:
            self.assertIsNone(ladder.row(agent, "max20"))                               # no row without a setting
            self.assertEqual(ladder.row(agent, "max20", {agent: {"effort": "low"}}),
                             dict(ladder._installed(os.path.join(PKG, "agents", agent + ".md")), effort="low"), agent)

    def test_render_with_a_setting(self):
        own = {"auditor": {"model": "claude-fable-5-2[1m]", "effort": "high"}, "retriever-web": {"effort": "low"}}
        text = ladder.render("auditor", pkg_text("auditor"), "max20", own)
        self.assertIn("\nmodel: claude-fable-5-2[1m]\neffort: high\n", text)
        self.assertEqual(ladder.render("pa-coder", pkg_text("pa-coder"), "max20", own), pkg_text("pa-coder"))
        self.assertEqual(ladder.render("retriever-web", pkg_text("retriever-web"), "max20", own), pkg_text("retriever-web"))

    def test_tidy(self):
        """3.37.5: one ladder per tier; what sets nothing is left out and named; the old shape goes under the tier in use."""
        coder, planner = {"model": "claude-opus-5-5", "effort": "high"}, {"effort": "low"}
        self.assertEqual(ladder.tidy({"pa-coder": coder, "pa-expert@high": coder, "pa-claude": coder, "auditor": {"effort": "huge"},
                                      "pa-planner": {"effort": " LOW ", "model": 3, "x": 1}, "pa-thinker@deep": planner, "y": 7}, "max5"),
                         ({"max": {"pa-coder": coder, "pa-planner": planner, "pa-thinker@deep": planner}},
                          ["pa-expert@high", "pa-claude", "auditor", "pa-planner model", "pa-planner x", "y"]))
        both = {"pro": {"pa-coder": planner}, "ultra": {"auditor": planner}}
        self.assertEqual(ladder.tidy(both, "max5"), (both, []))
        # 3.39.0: a retriever's inherit sets nothing (its effort still does); a coder's is kept
        self.assertEqual(ladder.tidy({"max": {"retriever-code": {"model": "inherit"}, "retriever-web": {"model": " Inherit ", "effort": "low"},
                                              "pa-coder": {"model": "inherit"}}}, "max5"),
                         ({"max": {"retriever-web": {"effort": "low"}, "pa-coder": {"model": "inherit"}}},
                          ["retriever-code", "retriever-web model"]))
        self.assertEqual(ladder.tidy({"Max 20x": {"auditor": planner}, "max5": {}, "pa-coder": coder, "pro": {"pa-coder": planner}}, "pro"),
                         (both, []))                                    # under a tier wins over one without
        for raw in (None, [], "x", {}):
            self.assertEqual(ladder.tidy(raw, "pro"), ({}, []))
        self.assertEqual(ladder.own(both, "max20"), {"auditor": planner})
        self.assertEqual((ladder.own(both, "max5"), ladder.own(both, None)), ({}, {}))
        self.assertEqual([ladder.tier_of(w) for w in ("Pro", "max", "Max 5x", "ULTRA", "max20", "team", None)],
                         ["pro", "max5", "max5", "max20", "max20", None, None])
        self.assertEqual(ladder.describe({"pa-planner": {"model": "claude-fable-5-2[1m]", "effort": "xhigh"}, "auditor": {"model": "group/x"},
                                          "pa-coder": {"effort": "high"}}), "pa-planner on Fable 5.2 at xhigh, auditor on group/x, pa-coder at high")

    def test_role_rows(self):
        """3.25 T6a: one agent per role; the rows carry the old agents' values."""
        opus, fable = "claude-opus-5-6[1m]", "claude-fable-5-2[1m]"   # 3.32.16: Fable 5.2
        for preset in ("max20", "max5"):
            self.assertEqual(ladder.row("pa-expert", preset), {"model": opus, "effort": "medium"}, preset)
            self.assertEqual(ladder.row("pa-coder", preset), {"model": opus, "effort": "medium"}, preset)
            self.assertEqual(ladder.row("pa-thinker", preset), {"model": opus, "effort": "max"}, preset)
        # 3.27 T11: Pro's own role rows
        self.assertEqual(ladder.row("pa-expert", "pro"), {"model": opus, "effort": "low"})
        self.assertEqual(ladder.row("pa-coder", "pro"), {"model": "claude-sonnet-5-6[1m]", "effort": "medium"})
        self.assertEqual(ladder.row("pa-thinker", "pro"), {"model": opus, "effort": "medium"})
        self.assertEqual(ladder.row("pa-thinker@deep", "max5"), {"model": fable, "effort": "xhigh"})   # 3.32.16
        self.assertIsNone(ladder.row("pa-thinker@deep", "pro"))

    def test_medium_at_most(self):
        """3.37.0 (developer 2026-12-22): no expert or coder row above medium, no Fable among them, on any tier."""
        for preset, rows in ladder.PRESETS.items():
            for key, r in rows.items():
                if key.split("@", 1)[0] in ("pa-expert", "pa-coder", "auditor", "memory-curator"):
                    self.assertIn(r["effort"], ("low", "medium"), (preset, key))
                    self.assertNotIn("fable", r["model"], (preset, key))
            self.assertEqual([k for k in rows if "@" in k], ["pa-thinker@deep"], preset)

    def test_render_touches_only_model_and_effort(self):
        for preset in ("max5", "pro"):
            for agent in ladder.MANAGED:
                text = pkg_text(agent)
                out = ladder.render(agent, text, preset)
                diffs, same_len = diff_lines(text, out)
                self.assertTrue(same_len, agent)
                for old, new in diffs:
                    self.assertTrue(old.startswith(("model:", "effort:")), (agent, old))
                    self.assertEqual(old.split(":", 1)[0], new.split(":", 1)[0])
                r = ladder.row(agent, preset)
                self.assertIn("\nmodel: %s\n" % r["model"], out)
                self.assertIn("\neffort: %s\n" % r["effort"], out)

    def test_unmanaged_passes_through(self):
        text = pkg_text("retriever-code")
        self.assertIs(ladder.render("retriever-code", text, "pro"), text)


class TestMismatches(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="pa3-ladder-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def place(self, preset):
        for agent in ladder.MANAGED:
            out = ladder.render(agent, pkg_text(agent), preset)
            path = os.path.join(self.dir, agent + ".md")
            if out is None:
                if os.path.exists(path):
                    os.remove(path)
                continue
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(out)

    def test_mismatches(self):
        self.place("max5")
        self.assertEqual(ladder.mismatches(self.dir, "max5"), [])
        self.assertEqual(ladder.mismatches(self.dir, "max20"), [])  # 3.37.0: the auditor is Opus on both
        self.assertEqual(ladder.mismatches(self.dir, "pro"),   # 3.24 T17e: the curator is Opus at medium on every tier
                         ["pa-expert", "pa-coder", "pa-thinker", "pa-planner"])  # 3.27 T11: Pro's role rows; 3.32: the auditor matches
        self.place("max20")
        self.assertEqual(ladder.mismatches(self.dir, "max5"), [])
        os.remove(os.path.join(self.dir, "pa-coder.md"))
        self.assertEqual(ladder.mismatches(self.dir, "max20"), ["pa-coder"])   # a missing base-row file

    def test_gen3_agents_left(self):
        """3.24 T3.1: the Gen 3 agents have no rows; 3.25 T6a: nor the per-model role agents."""
        for agent in ("critic", "review", "plain", "expert-fable-5m",
                      "expert-fable", "expert-opus55", "coder-opus55", "thinker", "deep-thinker"):
            self.assertNotIn(agent, ladder.MANAGED)
            self.assertIsNone(ladder.row(agent, "max20"))
        self.assertEqual(ladder.MANAGED,
                         ("pa-expert", "pa-coder", "pa-thinker", "auditor", "memory-curator", "pa-planner"))


class TestThinkerRows(unittest.TestCase):

    def test_rows(self):
        fable = {"model": "claude-fable-5-2[1m]", "effort": "xhigh"}    # 3.32.16: was Fable 5.1 at max
        self.assertEqual(ladder.row("pa-thinker@deep", "max20"), fable)    # 3.22 T8f's deep-thinker
        self.assertEqual(ladder.row("pa-thinker@deep", "max5"), fable)
        self.assertIsNone(ladder.row("pa-thinker@deep", "pro"))           # absent at pro
        self.assertEqual(ladder.render("pa-thinker", pkg_text("pa-thinker"), "pro"),     # 3.27 T11: Pro thinks at medium
                         pkg_text("pa-thinker").replace("\neffort: max\n", "\neffort: medium\n"))
        self.assertIsNone(ladder.row("pa-claude", "max20"))      # model: inherit, no row


class TestPlannerRows(unittest.TestCase):
    """3.24 T17f: Opus 5.5 at max on Max 20x, medium on Pro (developer 2026-10-12); 3.32.11: max on Max 5x too
    (developer 2026-11-08; was high); 3.33.2 (developer 2026-11-28): xhigh on Ultra and Max, high on Pro.
    The file's own default is Opus at high."""

    def test_rows(self):
        opus = "claude-opus-5-6[1m]"
        self.assertEqual(ladder.row("pa-planner", "max20"), {"model": opus, "effort": "xhigh"})
        self.assertEqual(ladder.row("pa-planner", "max5"), {"model": opus, "effort": "xhigh"})
        self.assertEqual(ladder.row("pa-planner", "pro"), {"model": opus, "effort": "high"})
        text = pkg_text("pa-planner")
        self.assertIn("\nmodel: %s\neffort: high\n" % opus, text)
        for preset in ("max20", "max5"):
            diffs, same = diff_lines(text, ladder.render("pa-planner", text, preset))
            self.assertTrue(same, preset)
            self.assertEqual(diffs, [("effort: high", "effort: xhigh")], preset)


class TestLadderRow(unittest.TestCase):
    """3.24 T17: ``pa_ledger.py ladder-row``, one source each: credentials, preset, default."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="pa3-ladder-row-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.cfg = os.path.join(self.dir, "cfg")
        self.proj = os.path.join(self.dir, "proj")
        os.makedirs(os.path.join(self.cfg, "agents"))
        os.makedirs(os.path.join(self.proj, ".claude", "agents"))
        for agent in ("pa-planner", "pa-thinker", "retriever-code"):
            with open(os.path.join(self.proj, ".claude", "agents", agent + ".md"), "w", encoding="utf-8",
                      newline="\n") as fh:
                fh.write(pkg_text(agent))

    def creds(self, rate_tier, sub="max"):
        import json
        with open(os.path.join(self.cfg, ".credentials.json"), "w", encoding="utf-8") as fh:
            json.dump({"claudeAiOauth": {"accessToken": "x", "subscriptionType": sub,
                                         "rateLimitTier": rate_tier}}, fh)

    def pa(self, doc):
        import json
        with open(os.path.join(self.proj, ".claude", "pa.json"), "w", encoding="utf-8") as fh:
            json.dump(doc, fh)

    def resolve(self, agent, effort=None):
        from pa import ladder_row
        return ladder_row.resolve(agent, self.proj, self.cfg, effort)

    def test_credentials(self):
        self.creds("default_claude_max_20x")
        self.pa({"preset": "pro"})
        self.assertEqual(self.resolve("pa-planner"),
                         {"agent": "pa-planner", "managed": True, "model": "claude-opus-5-6[1m]",
                          "effort": "xhigh", "tier": "max20", "source": "credentials", "set": False})
        self.creds(None, sub="pro")
        self.assertEqual(self.resolve("pa-planner")["effort"], "high")  # 3.24 T17f; 3.33.2: was medium

    def test_preset(self):
        self.pa({"preset": "pro"})
        got = self.resolve("pa-planner")
        self.assertEqual((got["tier"], got["source"], got["effort"]), ("pro", "preset", "high"))

    def test_the_project_s_own_ladder(self):
        """3.37.5 (#31, #35): pa.json ``ladder`` decides model and effort for every agent it names, retrievers too."""
        fable, opus = "claude-fable-5-2[1m]", "claude-opus-5-6[1m]"
        self.creds(None, sub="pro")
        self.pa({"ladder": {"max": {"pa-coder": {"model": fable}}, "pro": {"pa-planner": {"model": fable}, "pa-coder": {"model": opus}, "pa-expert": {"effort": "xhigh"},
                            "pa-thinker@deep": {"effort": "high"}, "retriever-code": {"model": "claude-sonnet-5-6"},
                            "auditor": {"model": "", "effort": "huge"}, "memory-curator": "opus"}}})
        got = lambda agent, level=None: tuple(self.resolve(agent, level)[k] for k in ("model", "effort", "managed", "set"))
        self.assertEqual(got("pa-planner"), (fable, "high", True, True))
        self.assertEqual(got("pa-coder"), (opus, "medium", True, True))                 # Pro's coder is Sonnet otherwise
        self.assertEqual(got("pa-expert"), (opus, "xhigh", True, True))
        self.assertEqual(got("pa-expert", "low"), (opus, "low", True, True))            # a spawn may still lower it
        self.assertEqual(got("pa-thinker", "deep"), (fable, "high", True, True))        # absent at pro: named, so installed
        self.assertEqual(got("pa-thinker"), (opus, "medium", True, False))
        self.assertEqual(got("retriever-code"), ("claude-sonnet-5-6", "medium", True, True))
        self.assertEqual(got("retriever-web")[2:], (False, False))
        self.assertEqual(got("auditor"), (opus, "medium", True, False))                 # nothing valid: PA3's own row
        self.assertEqual(got("memory-curator"), (opus, "medium", True, False))
        self.creds("default_claude_max_5x")                      # another tier: its own ladder, nothing of Pro's
        self.assertEqual(got("pa-coder"), (fable, "medium", True, True))
        self.assertEqual(got("pa-planner"), (opus, "xhigh", True, False))
        self.creds("default_claude_max_20x")                     # a tier without one: the recommended rows
        self.assertEqual(got("pa-coder"), (opus, "medium", True, False))
        self.assertEqual(got("retriever-code")[2:], (False, False))
        self.creds(None, sub="pro")
        self.pa({"ladder": {"pa-coder": {"model": opus}}})       # not filed under a tier yet: it counts for the one in use
        self.assertEqual(got("pa-coder"), (opus, "medium", True, True))
        for junk in (None, [], "x", {"pa-coder": None}, {"pro": None}, {"pro": {"pa-coder": 3}}):
            self.pa({"ladder": junk})
            self.assertEqual(got("pa-coder"), ("claude-sonnet-5-6[1m]", "medium", True, False), junk)

    def test_the_tier_set_by_hand(self):
        """3.37.5 (#35): ``accounts tier`` counts at a spawn as in the agent files, over the login's own tier."""
        from unittest import mock

        from pa import accounts, db
        path = os.path.join(self.dir, "ledger.sqlite")
        conn = db.connect(path)
        db.init_schema(conn)
        accounts.stamp_tier(conn, "a@x", "pro", source="credentials")
        conn.commit()
        self.creds(None, sub="pro")
        with mock.patch("pa.paths.db_path", return_value=path), \
                mock.patch.object(accounts, "_claude_json_email", return_value={"email": "a@x"}):
            self.assertIsNone(accounts.override_tier())
            self.assertEqual(self.resolve("pa-coder")["model"], "claude-sonnet-5-6[1m]")
            accounts.stamp_tier(conn, "a@x", "max5", source="override")
            conn.commit()
            got = self.resolve("pa-coder")
            self.assertEqual((got["model"], got["tier"], got["source"]), ("claude-opus-5-6[1m]", "max5", "override"))
            self.assertEqual(got["model"], ladder.row("pa-coder", accounts.tier_for(conn, "a@x", {}))["model"])
            accounts.stamp_tier(conn, "a@x", None, source="override")
            conn.commit()
            self.assertEqual(self.resolve("pa-coder")["source"], "credentials")
        conn.close()

    def test_default(self):
        got = self.resolve("pa-planner")                       # no credentials, no pa.json
        self.assertEqual((got["tier"], got["source"], got["model"], got["effort"]),
                         (None, "default", "claude-opus-5-6[1m]", "high"))
        self.creds("default_claude_max_20x")
        got = self.resolve("retriever-code")                    # unmanaged: its own file
        self.assertEqual((got["managed"], got["source"], got["tier"]), (False, "default", "max20"))
        own = ladder._installed(os.path.join(PKG, "agents", "retriever-code.md"))
        self.assertEqual((got["model"], got["effort"]), (own["model"], own["effort"]))

    def test_effort_hint(self):
        """3.25 T6a: ``--effort``: the tier's variant row, else the base row lowered (never raised)."""
        opus = "claude-opus-5-6[1m]"
        self.creds(None, sub="pro")
        got = self.resolve("pa-thinker", "deep")                # no variant at pro: the base thinker row
        self.assertEqual((got["agent"], got["model"], got["effort"]), ("pa-thinker@deep", opus, "medium"))  # 3.27 T11
        self.assertEqual(self.resolve("pa-thinker", "medium")["effort"], "medium")   # lowered
        self.assertEqual(self.resolve("pa-expert", "low")["effort"], "low")
        got = self.resolve("pa-thinker", "max")                 # never above the base row
        self.assertEqual((got["agent"], got["effort"]), ("pa-thinker@max", "medium"))
        self.assertEqual(self.resolve("pa-thinker")["agent"], "pa-thinker")          # no hint: the type

    def test_never_above_the_row(self):
        """3.37.0: a level above an expert's or a coder's own is not taken, on any tier; was the @high, @xhigh rows."""
        for preset, low in (("max20", "medium"), ("max5", "medium"), ("pro", "low")):
            self.pa({"preset": preset})
            for agent, own in (("pa-expert", low), ("pa-coder", "medium")):
                base = self.resolve(agent)
                self.assertEqual(base["effort"], own, (preset, agent))
                for level in ("high", "xhigh", "max"):
                    got = self.resolve(agent, level)
                    self.assertEqual((got["agent"], got["model"], got["effort"]),
                                     ("%s@%s" % (agent, level), base["model"], own), (preset, level))

    def test_cli_line(self):
        import json
        import subprocess
        self.creds("default_claude_max_5x")
        env = dict(os.environ, CLAUDE_CONFIG_DIR=self.cfg)
        out = subprocess.run([sys.executable, os.path.join(PKG, "pa_ledger.py"), "ladder-row", "--agent",
                              "pa-planner", "--project", self.proj, "--json"], env=env,
                             stdout=subprocess.PIPE, timeout=60).stdout.decode("utf-8")
        self.assertEqual(len(out.splitlines()), 1)
        doc = json.loads(out)
        self.assertEqual(list(doc), ["agent", "managed", "model", "effort", "tier", "source", "set"])
        self.assertEqual((doc["tier"], doc["source"], doc["effort"]), ("max5", "credentials", "xhigh"))  # 3.32.11; 3.33.2
        out = subprocess.run([sys.executable, os.path.join(PKG, "pa_ledger.py"), "ladder-row", "--agent",
                              "pa-thinker", "--effort", "deep", "--project", self.proj, "--json"], env=env,
                             stdout=subprocess.PIPE, timeout=60).stdout.decode("utf-8")
        doc = json.loads(out)                                   # 3.25 T6a: the hint's variant row
        self.assertEqual((doc["agent"], doc["model"], doc["effort"]),
                         ("pa-thinker@deep", "claude-fable-5-2[1m]", "xhigh"))

    def gen(self, *lines):
        with open(os.path.join(self.proj, "GENERATION_PLAN.md"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write("# Plan\n\n## Phases\n" + "".join("- %s\n" % ln for ln in lines))

    def test_planner_effort(self):
        """3.25 T5: the open phase's ``planner-effort`` lowers the planner row, never raises it."""
        self.creds("default_claude_max_20x")                    # planner row: xhigh (3.33.2)
        self.gen("3.1 A | milestone: m | status: closed | planner-effort: low",
                 "3.2 B | milestone: m | status: open | planner-effort: medium",
                 "3.3 C | milestone: m | status: open | planner-effort: high")
        self.assertEqual(self.resolve("pa-planner")["effort"], "medium")   # the first open phase
        self.gen("3.2 B | milestone: m | status: open")
        self.assertEqual(self.resolve("pa-planner")["effort"], "xhigh")    # no field
        self.gen("3.2 B | milestone: m | status: open | planner-effort: lots")
        self.assertEqual(self.resolve("pa-planner")["effort"], "xhigh")    # bad value
        self.creds("default_claude_max_5x")                     # planner row: xhigh (3.33.2)
        self.gen("3.2 B | milestone: m | status: open | planner-effort: high")
        self.assertEqual(self.resolve("pa-planner")["effort"], "high")     # lowered
        self.creds(None, sub="pro")                             # planner row: high (3.33.2)
        self.gen("3.2 B | milestone: m | status: open | planner-effort: max")
        self.assertEqual(self.resolve("pa-planner")["effort"], "high")     # never above the row


class TestOnlyRenderWritesAgents(unittest.TestCase):

    def test_install_sources(self):
        """Only project.copy_agents names the agents destination; overlay only reads it."""
        hits = []
        for path in sorted(glob.glob(os.path.join(PKG, "pa", "install", "*.py"))):
            with open(path, "r", encoding="utf-8") as fh:
                for n, line in enumerate(fh, 1):
                    code = line.split("#", 1)[0]
                    if re.search(r"""["']\.claude/agents["'/]|"\.claude",\s*"agents\"""", code):
                        hits.append("%s:%d" % (os.path.basename(path), n))
        with open(os.path.join(PKG, "pa", "install", "project.py"), "r", encoding="utf-8") as fh:
            src = fh.read()
        self.assertNotRegex(src, r"copy_dir\([^)]*\"agents\"")
        self.assertIn("ladder.render(", src)
        allowed = {"project.py": ("copy_agents", "RETIRED", "_stage_earlier_prunes", "_lf_only"),
                   "managed.py": ("PKG_MAP", "RESTART", "_compare", "_transform", "_gone_what"),  # 3.24 T5: a step text
                   "overlay.py": ("_project_agents", "extra_agents"),
                   "detect.py": ("pa3_agents",)}                      # isfile probe only
        for hit in hits:
            name, n = hit.split(":")
            self.assertIn(name, allowed, hit)
            with open(os.path.join(PKG, "pa", "install", name), "r", encoding="utf-8") as fh:
                lines = fh.read().splitlines()
            ctx = "\n".join(lines[max(0, int(n) - 40):int(n)])
            self.assertTrue(any(k in ctx for k in allowed[name]), hit)
        with open(os.path.join(PKG, "pa", "install", "overlay.py"), "r", encoding="utf-8") as fh:
            overlay = fh.read()
        self.assertNotRegex(overlay, r"place\([^)]*agents|copy_dir\([^)]*agents")


if __name__ == "__main__":
    unittest.main()
