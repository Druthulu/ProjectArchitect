"""pa/limits.py (3.38.0, GitHub #33): the buffer and credits settings, Anthropic's reading of the credits, the used-up Fable
limit in the ladder, what credits paid for, and its statusline line.  Nothing here asks the network."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pa import db, ladder_row, limits, statusline, tiers, usage_api   # noqa: E402

ME = "me@example.com"
# as the usage endpoint answers (2026-12-24, credits off; the amounts' shape is its own `spend.used`)
OFF = {"extra_usage": {"is_enabled": False, "monthly_limit": None, "used_credits": None, "currency": None, "decimal_places": None,
                       "disabled_reason": None, "spend_limit_reached": False, "credits_can_pay": "no"},
       "spend": {"used": {"amount_minor": 0, "currency": "USD", "exponent": 2}, "limit": None, "balance": None}}


# credits on, $5 bought, a monthly limit of $40, nothing spent (the endpoint's answer of 2026-12-24)
ON = {"extra_usage": {"is_enabled": True, "monthly_limit": 4000, "used_credits": 0.0, "utilization": None, "currency": "USD", "decimal_places": 2,
                      "disabled_reason": None, "user_disabled": False, "spend_limit_reached": False, "credits_can_pay": "yes"},
      "spend": {"used": {"amount_minor": 0, "currency": "USD", "exponent": 2}, "limit": {"amount_minor": 4000, "currency": "USD", "exponent": 2},
                "percent": 0, "enabled": True, "disabled_reason": None, "cap": {"money": None, "credits": {"amount_minor": 4000, "exponent": 2}},
                "balance": None, "auto_reload": None}}


def usd(cents):
    return {"amount_minor": cents, "currency": "USD", "exponent": 2}


def on(balance=2000, limit=None, used=420, **extra):
    return {"extra_usage": dict({"is_enabled": True, "disabled_reason": None, "spend_limit_reached": False, "credits_can_pay": "yes"}, **extra),
            "spend": {"used": usd(used), "limit": None if limit is None else usd(limit), "balance": None if balance is None else usd(balance)}}


class CreditsReading(unittest.TestCase):
    def test_off(self):
        got = usage_api.credits_from(OFF)
        self.assertEqual((got["can_pay"], got["enabled"], got["why"], got["left"]), (False, False, "off in the account", None))

    def test_nothing_said(self):
        self.assertIsNone(usage_api.credits_from({"limits": []}))
        self.assertIsNone(usage_api.credits_from(None))

    def test_on_with_a_limit_and_no_balance_named(self):
        """3.38.1: the monthly limit is never told as what is left."""
        got = usage_api.credits_from(ON)
        self.assertEqual((got["can_pay"], got["used"], got["left"], got["limit"], got["why"]), (True, 0.0, None, 40.0, None))

    def test_left_is_the_balance_alone(self):
        self.assertEqual(usage_api.credits_from(on())["left"], 20.0)
        got = usage_api.credits_from(on(limit=1000))
        self.assertEqual((got["left"], got["limit"]), (20.0, 10.0))
        got = usage_api.credits_from(on(balance=None))
        self.assertEqual((got["left"], got["used"], got["can_pay"], got["currency"]), (None, 4.2, True, "USD"))

    def test_on_but_stopped(self):
        for body, why in ((on(disabled_reason="out_of_credits"), "out_of_credits"), (on(spend_limit_reached=True), "the monthly spend limit is reached"),
                          (on(balance=0), "used up"), (on(credits_can_pay="no"), "Anthropic says they can't pay")):
            got = usage_api.credits_from(body)
            self.assertEqual((got["enabled"], got["can_pay"], got["why"]), (True, False, why))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pa3-limits-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root, self.ledger, conf = (os.path.join(self.tmp, n) for n in ("proj", "ledger", "conf"))
        for d in (os.path.join(self.root, ".claude"), self.ledger, conf):
            os.makedirs(d)
        env = mock.patch.dict(os.environ, {"PA_LEDGER_DIR": self.ledger, "CLAUDE_CONFIG_DIR": conf})
        env.start()
        self.addCleanup(env.stop)
        net = mock.patch.object(usage_api, "fetch", side_effect=AssertionError("the network was asked"))
        self.fetch = net.start()
        self.addCleanup(net.stop)
        self._json(os.path.join(conf, ".claude.json"), {"oauthAccount": {"emailAddress": ME}})
        self._json(os.path.join(conf, ".credentials.json"), {"claudeAiOauth": {"accessToken": "t"}})
        self.now = time.time()

    def _json(self, path, doc):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)

    def pa(self, **doc):
        self._json(os.path.join(self.root, ".claude", "pa.json"), dict({"project": "t", "preset": "max5"}, **doc))
        return tiers.read_pa(self.root)

    def reading(self, fable=None, body=None, age=0, account=ME, **windows):
        w = {k: {"pct": v, "resets_at": self.now + 7200} for k, v in windows.items()}
        if fable is not None:
            w["model_scoped:Fable"] = {"pct": fable, "resets_at": self.now + 7200}
        self._json(os.path.join(self.ledger, "usage_api.json"), {"ts": self.now - age, "account": account, "windows": w,
                                                               "credits": usage_api.credits_from(body or OFF)})

    def run_(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = limits.main(list(argv) + ["--project", self.root])
        return code, out.getvalue()


class Settings(Base):
    def test_defaults_and_odd_values(self):
        two = {"five_hour": 2.0, "seven_day": 2.0}
        for pa in (None, {}, {"usage_buffer": "5"}, {"usage_buffer": {"5h": 80, "7d": True}}, {"anthropic_usage_credits": "yes"}):
            self.assertEqual(limits.settings(pa), {"buffer": two, "credits": False, "gateway": False})
        self.assertEqual(limits.settings({"usage_buffer": {"5h": 5}})["buffer"], {"five_hour": 5.0, "seven_day": 2.0})
        self.assertEqual(limits.settings({"usage_buffer": 0})["buffer"], {"five_hour": 0.0, "seven_day": 0.0})

    def test_set_keeps_the_rest_of_the_file(self):
        self.pa(drive="coop")
        self.assertEqual(self.run_("set", "--5h", "5")[0], 0)
        self.assertEqual(tiers.read_pa(self.root), {"project": "t", "preset": "max5", "drive": "coop", "usage_buffer": {"5h": 5, "7d": 2}})
        self.reading(body=on())
        code, out = self.run_("set", "--credits", "yes")
        self.assertEqual(code, 0)
        self.assertIs(tiers.read_pa(self.root)["anthropic_usage_credits"], True)
        self.assertIn("A new task starts until:      90% of the 5-hour limit (Max)", out)
        self.assertIn("yes: work goes on with them", out)

    def test_gateway_on_and_off(self):
        """3.39.0 (GitHub #32): a gateway handles the limits: said by show, kept in pa.json, the rest of the file kept."""
        self.pa(drive="coop")
        for v in ("yes", 1, "true", None):
            self.assertFalse(limits.settings({"gateway_limits": v})["gateway"])
        code, out = self.run_("set", "--gateway", "on")
        self.assertEqual(code, 0)
        self.assertEqual(tiers.read_pa(self.root), {"project": "t", "preset": "max5", "drive": "coop", "gateway_limits": True})
        self.assertIn("Your gateway handles usage limits: yes.", out)
        self.assertNotIn("Buffer, kept for chat", out)
        code, out = self.run_("set", "--gateway", "off")
        self.assertIs(tiers.read_pa(self.root)["gateway_limits"], False)
        self.assertIn("Buffer, kept for chat", out)

    def test_set_refuses_nonsense(self):
        self.pa()
        for argv in (("set",), ("set", "--5h", "70"), ("set", "--7d", "-1")):
            self.assertEqual(self.run_(*argv)[0], 2)
        with self.assertRaises(SystemExit):
            self.run_("set", "--gateway", "yes")
        self.assertNotIn("usage_buffer", tiers.read_pa(self.root))

    def test_rules_per_tier(self):
        for preset, room in (("pro", 10.0), ("max5", 5.0), ("max20", 2.0)):
            self.pa(preset=preset)
            self.reading(five_hour=93, seven_day=40, body=on())
            doc = json.loads(self.run_("rules")[1])
            self.assertEqual((doc["reserve"], doc["can_pay"], [(x["kind"], x["pct"]) for x in doc["limits"]]),
                             (room, True, [("five_hour", 93), ("seven_day", 40)]))

    def test_another_logins_or_an_old_reading_is_none(self):
        self.pa()
        for kw in ({"account": "other@example.com"}, {"age": 1900}):
            self.reading(five_hour=99, body=on(), **kw)
            doc = json.loads(self.run_("rules")[1])
            self.assertEqual((doc["can_pay"], doc["limits"], doc["read_at"]), (False, [], 0))

    def test_a_429_is_waited_out(self):
        self.pa()
        self.reading(age=600)
        path = os.path.join(self.ledger, "usage_api.json")
        doc = json.load(open(path, encoding="utf-8"))
        self._json(path, dict(doc, backoff_until=self.now + 100))
        self.assertFalse(limits.refresh())
        self.fetch.assert_not_called()


class Fable(Base):
    ON_FABLE = {"max": {"pa-planner": {"model": "claude-fable-5-2[1m]", "effort": "high"}}}

    def row(self, poll=False):
        return ladder_row.resolve("pa-planner", self.root, poll=poll)

    def test_used_up_goes_to_opus_at_the_same_effort_and_back(self):
        self.pa(ladder=self.ON_FABLE)
        self.reading(fable=99)
        self.assertEqual((self.row()["model"], "fallback" in self.row()), ("claude-fable-5-2[1m]", False))
        self.reading(fable=100)
        got = self.row()
        self.assertEqual((got["model"], got["effort"], got["fallback"]["from"]), ("claude-opus-5-6[1m]", "high", "claude-fable-5-2[1m]"))
        self.assertIn("The Fable limit is used up: agents on Fable start on Opus 5.6", "\n".join(tiers.table(self.root, "max5", "preset")))
        with mock.patch.object(limits.time, "time", return_value=self.now + 7300):
            self.assertEqual(self.row()["model"], "claude-fable-5-2[1m]")

    def test_a_gateway_that_handles_the_limits_keeps_fable(self):
        """3.39.0: the gateway fails over by itself; no switch, and the ladder's table says none."""
        self.pa(ladder=self.ON_FABLE, gateway_limits=True)
        self.reading(fable=100)
        limits.refused_fable()
        self.assertEqual((self.row()["model"], "fallback" in self.row()), ("claude-fable-5-2[1m]", False))
        self.assertIsNone(limits.fable_spent(tiers.read_pa(self.root)))
        self.assertNotIn("The Fable limit is used up", "\n".join(tiers.table(self.root, "max5", "preset")))

    def test_an_agent_not_on_fable_is_left_alone(self):
        self.pa()
        self.reading(fable=100)
        self.assertNotIn("fallback", self.row())

    def test_credits_that_can_pay_stay_on_fable_until_a_request_is_refused(self):
        self.pa(ladder=self.ON_FABLE, anthropic_usage_credits=True)
        self.reading(fable=100, body=on())
        self.assertEqual(self.row()["model"], "claude-fable-5-2[1m]")
        limits.refused_fable()
        self.assertEqual(self.row()["model"], "claude-opus-5-6[1m]")

    def test_credits_that_cannot_pay_go_to_opus(self):
        self.pa(ladder=self.ON_FABLE, anthropic_usage_credits=True)
        self.reading(fable=100, body=on(balance=0))
        self.assertEqual(self.row()["model"], "claude-opus-5-6[1m]")

    def test_a_refusal_counts_before_the_reading_does(self):
        self.pa(ladder=self.ON_FABLE)
        self.reading(fable=97)
        self.assertEqual(json.loads(self.run_("rules", "--fable-refused")[1])["reserve"], 5.0)
        self.assertEqual(self.row()["model"], "claude-opus-5-6[1m]")

    def test_near_its_end_the_start_of_an_agent_asks_again(self):
        self.pa(ladder=self.ON_FABLE)
        self.reading(fable=95, age=600)
        self.fetch.side_effect = None
        self.fetch.return_value = ({"limits": [{"kind": "weekly_scoped", "percent": 100, "resets_at": self.now + 7200,
                                                "scope": {"model": {"display_name": "Fable"}}}]}, None)
        self.assertEqual(self.row(poll=False)["model"], "claude-fable-5-2[1m]")
        self.fetch.assert_not_called()
        self.assertEqual(self.row(poll=True)["model"], "claude-opus-5-6[1m]")


class Spent(Base):
    def setUp(self):
        super().setUp()
        self.conn = db.connect()
        self.addCleanup(db.close, self.conn)
        db.migrate(self.conn)
        stamp = lambda s: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(self.now + s))
        for s, pct, end in ((-7200, 99, 7200), (-3600, 100, 7200), (-90000, 100, -80000)):
            self.conn.execute("INSERT INTO utilization(ts, account, window, pct, resets_at) VALUES (?,?,?,?,?)",
                              (stamp(s), ME, "seven_day", pct, int(self.now + end)))
        for i, (s, who, cost) in enumerate(((-5000, ME, 9.0), (-3000, ME, 1.5), (-100, ME, 2.7), (-100, "other@example.com", 50.0))):
            self.conn.execute("INSERT INTO turns(msg_id, run_id, session_id, account, ts, input, cache_write, cache_read, output, cost_usd)"
                              " VALUES (?,?,?,?,?,?,?,?,?,?)", ("m%d" % i, "r", "s", who, stamp(s), 10, 20, 1000, 70, cost))
        self.path = os.path.join(self.ledger, "credits.json")

    def test_only_what_came_after_the_limit_counts(self):
        self.reading(seven_day=100, body=on())
        doc = limits.write_spent(self.conn, ME)
        self.assertEqual((round(doc["usd"], 2), doc["tokens"], doc["left"], doc["limit"]), (4.2, 2200, 20.0, None))
        self.assertTrue(os.path.isfile(self.path))

    def accounts(self):
        return dict(self.conn.execute("SELECT msg_id, account FROM turns"))

    def turn(self, mid, s, **kw):
        """A request written as the hooks write it."""
        db.upsert_turn(self.conn, dict({"msg_id": mid, "run_id": "r", "session_id": "s", "account": ME, "ts": limits._iso(self.now + s),
                                        "model": "claude-opus-5-6", "input": 10, "output": 5, "cost_usd": 1.0, "kind": "api"}, **kw))
        return self.accounts()[mid]

    def test_booked_for_good_like_an_external_coder(self):
        """3.38.1: what credits paid for is kept under credits:<login>, out of the subscription's figures, after the reset too."""
        self.reading(seven_day=100, body=on())
        limits.write_spent(self.conn, ME)
        self.assertEqual(self.accounts(), {"m0": ME, "m1": "credits:" + ME, "m2": "credits:" + ME, "m3": "other@example.com"})
        self.assertEqual(self.turn("late", -50), "credits:" + ME)               # an agent's turns arrive when it ends
        self.assertEqual(self.turn("m2", -100, cost_usd=2.7), "credits:" + ME)  # read again from its transcript
        self.assertEqual(self.turn("before", -5000), ME)
        self.assertEqual(self.turn("refused", -40, cost_usd=0), ME)
        self.assertEqual(self.turn("ext", -40, account="ext:openrouter"), "ext:openrouter")
        self.conn.execute("DELETE FROM utilization")                            # the readings are vacuumed; the span stays
        with mock.patch.object(limits.time, "time", return_value=self.now + 8000):
            self.reading()
            self.assertIsNone(limits.write_spent(self.conn, ME))
            self.assertEqual(self.turn("again", -60), "credits:" + ME)
            self.assertEqual(self.turn("next week", 7900), ME)
        self.assertAlmostEqual(sum(r[4] for r in limits.spent(self.conn)), 1.5 + 2.7 + 1 + 1)

    def test_booked_once_however_often_it_is_looked_at(self):
        self.reading(seven_day=100, body=on())
        for _ in range(3):
            limits.write_spent(self.conn, ME)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM events WHERE kind='credits_span'").fetchone()[0], 1)

    def test_without_credits_the_end_of_a_limit_is_the_plans(self):
        self.reading(seven_day=100)
        limits.write_spent(self.conn, ME)
        self.assertEqual(set(self.accounts().values()), {ME, "other@example.com"})

    def test_an_early_reset_ends_the_span(self):
        for s, pct, sid in ((-3600, 100, "a"), (-1800, 97, "idle"), (-1000, 100, "a"), (-500, 1, "a")):
            self.conn.execute("INSERT INTO utilization(ts, account, session_id, window, pct, resets_at) VALUES (?,?,?,?,?,?)",
                              (limits._iso(self.now + s), ME, sid, "five_hour", pct, int(self.now + 7200)))
        self.conn.execute("DELETE FROM utilization WHERE window='seven_day'")
        self.reading(body=on())
        self.assertEqual(limits.book(self.conn, ME), [])                        # over already; an idle session's old 97% ended nothing
        self.assertEqual((self.turn("in", -900), self.turn("after", -400)), ("credits:" + ME, ME))

    def test_the_fable_limit_books_fable_alone(self):
        self.conn.execute("DELETE FROM utilization")
        self.conn.execute("INSERT INTO utilization(ts, account, session_id, window, pct, resets_at) VALUES (?,?,?,?,?,?)",
                          (limits._iso(self.now - 3600), ME, "a", "model_scoped:Fable", 100, int(self.now + 7200)))
        self.reading(fable=100, body=on())
        limits.book(self.conn, ME)
        self.assertEqual((self.turn("f", -10, model="claude-fable-5-2"), self.turn("o", -10)), ("credits:" + ME, ME))

    def test_fast_mode_is_credits_at_twice_the_price(self):
        """The message of 2026-12-24 that took $0.68 off a balance of $5.00."""
        req = {"msg_id": "fast", "model": "claude-opus-5-5", "ts_iso": limits._iso(self.now), "input": 2, "cache_write": 42481, "cache_write_5m": 0,
               "cache_write_1h": 42481, "split": True, "cache_read": 0, "output": 136, "speed": "fast"}
        self.conn.execute("INSERT INTO accounts(email, tier) VALUES (?, 'max5')", (ME,))
        row = db.turn_row_from_request(req, account=ME)
        self.assertAlmostEqual(row["cost_usd"], 0.6852, 4)
        db.upsert_turn(self.conn, row)
        self.assertEqual(self.accounts()["fast"], "credits:" + ME)
        self.assertAlmostEqual(db.turn_row_from_request(dict(req, speed="standard"))["cost_usd"], 0.3426, 4)
        db.upsert_turn(self.conn, dict(row, msg_id="console", account="key@example.com"))        # a Console key pays for itself
        self.assertEqual(self.accounts()["console"], "key@example.com")

    def test_a_gateway_reply_under_another_model_is_booked_apart(self):
        """3.39.0 (GitHub #32): the reply's name alone decides; Claude names stay the login's; external and credits rows stay."""
        for name in ("claude-opus-5-6", "claude-opus-5-6[1m]", "claude/claude-opus-5-6", "us.anthropic.claude-haiku-5-5-v1:0",
                     "opus", "haiku[1m]", "<synthetic>", "", None):
            self.assertTrue(limits.is_claude(name), name)
        for name in ("codex/gpt-6.3-astra", "group/astra-test", "deepseek-v4", "gpt-6.2-sol"):
            self.assertFalse(limits.is_claude(name), name)
        self.assertEqual(self.turn("g1", -10, model="codex/gpt-6.3-astra", cost_usd=0.0), "gateway:" + ME)
        self.assertEqual(self.turn("g2", -10, model="claude/claude-opus-5-6"), ME)
        self.assertEqual(self.turn("g3", -10, model="deepseek/deepseek-v4", account="ext:openrouter"), "ext:openrouter")
        self.assertEqual(self.turn("g4", -10, model="gpt-6.2-sol", account="gateway:" + ME), "gateway:" + ME)   # read again
        self.assertEqual(limits.session_gateway(self.conn, "s"), 30)
        self.assertEqual(limits.session_gateway(self.conn, "nobody"), 0)

    def test_gateway_rows_are_in_no_subscription_figure_and_never_credits(self):
        from pa import config, summary, price_learn
        self.turn("g1", -100, model="codex/gpt-6.3-astra", cost_usd=0.0)
        self.reading(seven_day=100, body=on())
        limits.write_spent(self.conn, ME)
        self.assertEqual(self.accounts()["g1"], "gateway:" + ME)
        self.conn.execute("INSERT INTO accounts(email, tier) VALUES (?, 'max5')", (ME,))
        self.conn.commit()
        self.assertEqual([a for a in summary.accounts_block(self.conn, config.load()) if a.startswith("gateway:")], [])
        self.assertNotIn("codex/gpt-6.3-astra", price_learn.seen_models(self.conn, days=100000))
        n = self.conn.execute("SELECT COUNT(*) FROM turns WHERE " + limits.apart_sql()).fetchone()[0]
        self.assertEqual(n, len(self.accounts()) - sum(1 for a in self.accounts().values() if a.startswith(limits.APART)))

    def test_the_lookup_and_no_subscription_figure_has_it(self):
        from pa import config, summary
        self.reading(seven_day=100, body=on())
        limits.write_spent(self.conn, ME)
        out = "\n".join(limits.spent_table(limits.spent(self.conn), {"used": 0.68}))
        self.assertIn("$    4.20         2k tokens       2 requests", out)
        self.assertIn("Anthropic says $0.68 this month", out)
        self.assertIn("paid for nothing", limits.spent_table([])[0])
        self.conn.execute("INSERT INTO accounts(email, tier) VALUES (?, 'max5')", (ME,))
        self.conn.commit()
        block = summary.accounts_block(self.conn, config.load())
        self.assertEqual([a for a in block if a.startswith("credits:")], [])

    def test_no_credits_no_file(self):
        self.reading(seven_day=100, body=on())
        limits.write_spent(self.conn, ME)
        self.reading(seven_day=100)
        self.assertIsNone(limits.write_spent(self.conn, ME))
        self.assertFalse(os.path.exists(self.path))

    def lines(self, ext=None, **doc):
        base = {"account": ME, "until": self.now + 60, "usd": 4.2, "tokens": 3100000, "left": 15.8, "currency": "USD"}
        cfg = statusline.sl_config({})
        cfg["colors"] = False
        return statusline._lines_credits({"credits": dict(base, **doc), "account": ME, "ext": ext}, cfg, self.now)

    def test_the_lines(self):
        line, hint = self.lines()
        self.assertEqual(line, "Anthropic Usage Credits · 3.1M tokens · $4.20 spent · $15.80 left")
        self.assertEqual(hint, "External coders cost about 4 to 30 times less in our bench: "
                               "https://github.com/Druthulu/ProjectArchitect/wiki/External-coders")
        self.assertEqual(self.lines(limit=40.0)[0], line)                # a balance says more than the limit
        self.assertEqual(self.lines(left=None, limit=40.0)[0], "Anthropic Usage Credits · 3.1M tokens · $4.20 spent · $40.00 monthly limit")
        self.assertEqual(self.lines(left=None)[0], "Anthropic Usage Credits · 3.1M tokens · $4.20 spent")
        self.assertEqual(self.lines(currency="EUR")[0].split(" · ")[-1], "15.80 EUR left")

    def test_no_line_after_the_reset_for_another_login_or_with_nothing_spent(self):
        for doc in ({"until": self.now - 1}, {"account": "other@example.com"}, {"usd": 0}):
            self.assertEqual(self.lines(**doc), [])

    def test_no_hint_beside_external_coders(self):
        self.assertEqual(len(self.lines(ext={"runs": 1, "usd": 0.1, "tokens": 5})), 1)


if __name__ == "__main__":
    unittest.main()
