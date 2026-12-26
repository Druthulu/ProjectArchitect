"""pa/tiers.py (3.37.5): one ladder per Claude subscription tier: the change, its message, the reminder, the ``ladder`` command."""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from unittest import mock

PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PKG)

from pa import accounts, tiers  # noqa: E402
from pa.install import ladder, managed  # noqa: E402

OPUS, FABLE = "claude-opus-5-6[1m]", "claude-fable-5-2[1m]"
NOW = 1_800_000_000


class TiersTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="pa3-tiers-")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        agents = os.path.join(self.root, ".claude", "agents")
        os.makedirs(agents)
        files = {}
        for name in ladder.MANAGED:
            with open(os.path.join(PKG, "agents", name + ".md"), encoding="utf-8", newline="") as fh:
                text = ladder.render(name, fh.read().replace("\r\n", "\n"), "pro")
            with open(os.path.join(agents, name + ".md"), "w", encoding="utf-8", newline="") as fh:
                fh.write(text)
            files[".claude/agents/%s.md" % name] = {"base": managed.base_of(text), "sha": managed.sha(text.encode("utf-8")), "user": None}
        with open(os.path.join(self.root, ".claude", "pa3-managed.json"), "w", encoding="utf-8") as fh:
            json.dump({"files": files}, fh)
        self.tier = ("pro", "credentials")
        p = mock.patch.object(tiers, "live_tier", side_effect=lambda *_a, **_k: self.tier)
        p.start()
        self.addCleanup(p.stop)
        self.pa({"mod": "on", "preset": "pro"})

    def pa(self, doc):
        with open(os.path.join(self.root, ".claude", "pa.json"), "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2)

    def ladder(self):
        return tiers.read_pa(self.root).get("ladder")

    def notes(self):
        try:
            with open(os.path.join(self.root, tiers.NOTE), encoding="utf-8") as fh:
                return [n["text"] for n in json.load(fh)["notes"]]
        except OSError:
            return []

    def agent(self, name):
        return ladder._installed(os.path.join(self.root, ".claude", "agents", name + ".md"))

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = tiers.main(list(argv) + ["--project", self.root])
        return rc, out.getvalue() + err.getvalue()

    def check(self, tier, source="credentials", now=NOW):
        return tiers.check(self.root, tier, source, now)

    def test_there_and_back(self):
        """Pro's ladder is never used on Max, never lost, and in use again on the way back."""
        own = {"pro": {"pa-coder": {"model": OPUS, "effort": "high"}}}
        self.pa({"mod": "on", "preset": "pro", "ladder": own})
        self.assertIsNone(self.check("pro"))                                # the first time: filed, nothing to say
        self.assertIsNone(self.check("pro"))
        self.assertEqual(self.check("max5"), "Claude subscription tier changed: Pro \u2192 Max. You have no ladder for Max yet, so every agent "
                         "runs on our recommended models. Your Pro ladder is kept. To set one up for Max, just tell me.")
        self.assertEqual(self.ladder(), own)
        self.assertEqual(self.agent("pa-coder"), {"model": OPUS, "effort": "medium"})
        self.assertEqual(tiers.read_pa(self.root)["preset"], "max5")
        self.assertIsNone(self.check("max5"))                               # said once
        self.tier = ("max5", "credentials")
        self.assertEqual(self.run_cli("set", "planner", "--model", "Fable 5.2")[0], 0)
        self.assertEqual(self.agent("pa-planner"), {"model": FABLE, "effort": "xhigh"})
        self.assertEqual(self.check("pro"), "Claude subscription tier changed: Max \u2192 Pro. Your Pro ladder is in use now. Your Max ladder is kept.")
        self.assertEqual(self.agent("pa-coder"), {"model": OPUS, "effort": "high"})
        self.assertEqual(self.agent("pa-planner"), {"model": OPUS, "effort": "high"})
        self.assertEqual(len(self.notes()), 2)

    def test_without_any_ladder(self):
        self.check("pro")
        self.assertEqual(self.check("max20"), "Claude subscription tier changed: Pro \u2192 Ultra. Every agent now runs on the models we recommend for Ultra.")
        self.assertEqual(tiers.remind(self.root, NOW + 1), "")              # nobody to remind
        self.assertIsNone(self.ladder())

    def test_a_tier_that_cannot_be_read_is_no_change(self):
        self.check("pro")
        for tier, source in ((None, None), ("max5", "preset"), ("team", "credentials")):
            self.assertIsNone(self.check(tier, source))
        self.assertEqual(self.notes(), [])
        self.assertIsNotNone(self.check("max5", "override"))                # set by hand counts

    def test_a_ladder_without_a_tier_stays_with_the_one_it_was_written_on(self):
        self.pa({"mod": "on", "preset": "pro", "ladder": {"pa-coder": {"model": OPUS}, "pa-expert@high": {"effort": "high"}}})
        self.check("pro")
        self.assertEqual(self.ladder(), {"pro": {"pa-coder": {"model": OPUS}}})
        self.pa({"mod": "on", "preset": "pro", "ladder": {"pa-coder": {"model": OPUS}}})
        self.check("max5")
        self.assertEqual(self.ladder(), {"pro": {"pa-coder": {"model": OPUS}}})

    def test_the_reminder(self):
        """One day, or until a ladder is set or the recommended models are kept."""
        self.pa({"mod": "on", "preset": "pro", "ladder": {"pro": {"pa-coder": {"model": OPUS}}}})
        self.check("pro")
        self.assertEqual(tiers.remind(self.root, NOW), "")
        self.check("max5")
        self.assertEqual([tiers.remind(self.root, NOW + s) for s in (1, 86399, 86400)], ["Max", "Max", ""])
        self.pa({"mod": "on", "ladder": {"max": {"auditor": {"effort": "low"}}}})
        self.assertEqual(tiers.remind(self.root, NOW + 1), "")              # one written by hand counts
        self.pa({"mod": "on"})
        self.assertEqual(tiers.remind(self.root, NOW + 1), "Max")
        self.tier = ("max5", "credentials")
        self.assertEqual(self.run_cli("keep")[0], 0)
        self.assertEqual(tiers.remind(self.root, NOW + 1), "")

    def test_agents_starting_together_tell_it_once(self):
        self.pa({"mod": "on", "preset": "pro", "ladder": {"pro": {"pa-coder": {"model": OPUS}}}})
        self.check("pro")
        got = []
        threads = [threading.Thread(target=lambda: got.append(self.check("max5"))) for _ in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual((len([g for g in got if g]), len(self.notes())), (1, 1))
        self.assertFalse(os.path.exists(os.path.join(self.root, tiers.STATE + ".lock")))

    def test_the_command(self):
        rc, out = self.run_cli("set", "coder", "--model", "opus", "--effort", "HIGH")
        self.assertEqual((rc, out.strip()), (0, "OK: the Pro ladder: pa-coder on Opus 5.6 at high. It counts from the next agent on."))
        self.run_cli("set", "retrievers", "--model", "Sonnet 5.6")
        self.run_cli("set", "deep-thinker", "--effort", "max", "--tier", "ultra")
        self.assertEqual(self.ladder(), {"pro": dict({"pa-coder": {"model": OPUS, "effort": "high"}},
                                                     **{a: {"model": "claude-sonnet-5-6[1m]"} for a in ladder.RETRIEVERS}),
                                         "ultra": {"pa-thinker@deep": {"effort": "max"}}})
        self.assertEqual(self.agent("pa-coder"), {"model": OPUS, "effort": "high"})
        rc, out = self.run_cli("show")
        self.assertIn("Claude subscription tier: Pro (from your login)", out)
        self.assertRegex(out, r"pa-coder +Opus 5\.6 +high +you\n")
        self.assertRegex(out, r"pa-expert +Opus 5\.6 +low +Project Architect\n")
        self.assertRegex(out, r"retriever-web +Sonnet 5\.6 +medium +you\n")
        self.assertIn("Kept for Ultra, not in use: pa-thinker@deep at max", out)
        self.run_cli("clear", "coder")
        self.assertEqual(self.agent("pa-coder"), {"model": "claude-sonnet-5-6[1m]", "effort": "medium"})
        rc, out = self.run_cli("clear")
        self.assertIn("the Pro ladder: empty, the recommended models.", out)
        self.assertEqual(self.ladder(), {"ultra": {"pa-thinker@deep": {"effort": "max"}}})
        self.assertEqual(tiers.read_pa(self.root)["mod"], "on")

    def test_the_command_refuses_what_would_set_nothing(self):
        for argv, why in ((("set", "pa-claude", "--effort", "low"), "no such agent"), (("set", "pa-expert@high", "--effort", "high"), "no such agent"),
                          (("set", "coder", "--effort", "huge"), "no such effort"), (("set", "coder"), "give --model"),
                          (("set", "coder", "--effort", "low", "--tier", "team"), "--tier is")):
            rc, out = self.run_cli(*argv)
            self.assertEqual(rc, 2, argv)
            self.assertIn(why, out)
        self.assertIsNone(self.ladder())

    def test_a_retriever_never_inherits(self):
        """3.39.0: a retriever is small on purpose: `inherit` is refused, for one or all three; the others may inherit."""
        for who in ("retriever-code", "retrievers"):
            rc, out = self.run_cli("set", who, "--model", "inherit")
            self.assertEqual(rc, 2)
            self.assertIn("retrievers don't inherit the session's model; they run on Haiku. Nothing changed.", out)
        self.assertIsNone(self.ladder())
        self.assertEqual(self.run_cli("set", "retriever-code", "--model", "claude-sonnet-5-6")[0], 0)
        self.assertEqual(self.run_cli("set", "coder", "--model", "inherit")[0], 0)

    def test_model_names(self):
        self.assertEqual([tiers._model(w) for w in ("opus", "Fable 5.2", "claude-sonnet-5-6", "Claude Opus 5.5", "claude-haiku-5-5[1m]", "group/astra")],
                         [OPUS, FABLE, "claude-sonnet-5-6[1m]", "claude-opus-5-5[1m]", "claude-haiku-5-5[1m]", "group/astra"])


class LiveTierTest(unittest.TestCase):
    def test_the_order(self):
        cred = {"subscription_type": "pro", "rate_limit_tier": None}
        with mock.patch.object(accounts, "override_tier", return_value=None) as by_hand, \
                mock.patch("pa.usage_api.read_credentials", side_effect=lambda *_a: cred), \
                mock.patch.object(accounts, "claude_json_path", return_value="none"):
            self.assertEqual(tiers.live_tier({"preset": "max5"}, "x"), ("pro", "credentials"))
            by_hand.return_value = "max20"
            self.assertEqual(tiers.live_tier({"preset": "max5"}, "x"), ("max20", "override"))
            by_hand.return_value = None
            cred.clear()
            self.assertEqual(tiers.live_tier({"preset": "max5"}, "x"), ("max5", "preset"))
            self.assertEqual(tiers.live_tier({}, "x"), (None, None))


class LoginTierTest(unittest.TestCase):
    """3.37.5: a Mac has no ``.credentials.json`` (the Keychain holds the login); ``.claude.json`` says the tier there."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="pa3-login-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def write(self, name, doc):
        with open(os.path.join(self.dir, name), "w", encoding="utf-8") as fh:
            json.dump(doc, fh)

    def account(self, kind, rate, user=None):
        self.write(".claude.json", {"oauthAccount": {"emailAddress": "a@x", "organizationType": kind, "organizationRateLimitTier": rate,
                                                     "userRateLimitTier": user}})

    def test_from_claude_json(self):
        self.assertIsNone(accounts.login_tier(self.dir))
        for kind, rate, tier in (("claude_max", "default_claude_max_5x", "max5"), ("claude_max", "default_claude_max_20x", "max20"),
                                 ("claude_pro", "default_claude_ai", "pro"), ("claude_pro", None, "pro"), ("claude_max", "new", None),
                                 ("claude_team", "default_claude_max_5x", None), (None, None, None)):
            self.account(kind, rate)
            self.assertEqual(accounts.login_tier(self.dir), tier, (kind, rate))
        self.account("claude_max", "default_claude_max_5x", "default_claude_max_20x")       # the user's own limit first
        self.assertEqual(accounts.login_tier(self.dir), "max20")
        for doc in ({}, [], {"oauthAccount": 3}):
            self.write(".claude.json", doc)
            self.assertIsNone(accounts.login_tier(self.dir))

    def test_the_login_file_first(self):
        self.account("claude_max", "default_claude_max_20x")
        self.write(".credentials.json", {"claudeAiOauth": {"accessToken": "x", "subscriptionType": "pro", "rateLimitTier": None}})
        self.assertEqual(accounts.login_tier(self.dir), "pro")
        self.write(".credentials.json", {"claudeAiOauth": {"accessToken": "x", "subscriptionType": "team", "rateLimitTier": "x"}})
        self.assertIsNone(accounts.login_tier(self.dir))                    # an answer, if one without a preset
        self.write(".credentials.json", {"mcpOAuth": {}})                    # there, but not the login's
        self.assertEqual(accounts.login_tier(self.dir), "max20")

    def test_a_change_is_seen_without_a_login_file(self):
        self.account("claude_pro", "default_claude_ai")
        with mock.patch.object(accounts, "override_tier", return_value=None):
            self.assertEqual(tiers.live_tier({"preset": "max5"}, self.dir), ("pro", "credentials"))
            self.account("claude_max", "default_claude_max_5x")
            self.assertEqual(tiers.live_tier({"preset": "pro"}, self.dir), ("max5", "credentials"))


if __name__ == "__main__":
    unittest.main()
