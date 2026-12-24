"""3.37.0: a model priced by no row of its own (pa.prices.issue) gets one (pa/price_learn.py).

Temp ``PA_LEDGER_DIR``; the pricing page is a fixture string, never fetched; no spawn leaves the test.
"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from pa import db, ledger_cli, notify, paths, price_learn, prices  # noqa: E402

HEADER = ("| Model | Base input tokens | 5m cache writes | 1h cache writes | Cache hits and refreshes | Output tokens |\n"
          "| :---- | :---- | :---- | :---- | :---- | :---- |\n")
PAGE = HEADER + (
    "| Claude Opus 5.7 | $3 / MTok | $3.75 / MTok | $6 / MTok | $0.15 / MTok<sup>2</sup> | $15 / MTok |\n"
    "| Claude Opus 5.6 | $4 / MTok | $5 / MTok | $8 / MTok | $0.20 / MTok<sup>2</sup> | $20 / MTok |\n"
    "| Claude Sonnet 5.9 | $2 / MTok | $2.50 / MTok | $4 / MTok | $0.10 / MTok | $12 / MTok |\n"
    "| Claude Haiku 5.9 (for prompts up to 100,000 tokens) | $0.10 / MTok | $0.125 / MTok | $0.20 / MTok |"
    " $0.01 / MTok | $0.50 / MTok |\n"
    "| Claude Haiku 5.9 (for prompts over 100,000 tokens) | $0.50 / MTok | $0.625 / MTok | $1 / MTok |"
    " $0.05 / MTok | $2.50 / MTok |\n")


class PriceLearnCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="pa3-price-learn-")
        self._env = os.environ.get("PA_LEDGER_DIR")
        os.environ["PA_LEDGER_DIR"] = os.path.join(self.dir, "usage-ledger")
        paths.ensure_ledger_tree()
        prices._LEARNED.update(path=None, mtime=None, checked=0.0, rows=())
        prices._KEY_CACHE.clear()
        self.conn = ledger_cli.open_db()

    def tearDown(self):
        notify.set_spawner(None)
        db.close(self.conn)
        if self._env is None:
            os.environ.pop("PA_LEDGER_DIR", None)
        else:
            os.environ["PA_LEDGER_DIR"] = self._env
        prices._LEARNED.update(path=None, mtime=None, checked=0.0, rows=())
        prices._KEY_CACHE.clear()
        shutil.rmtree(self.dir, ignore_errors=True)

    def turn(self, msg, model, sid="s1", inp=1000000, out=1000000, cost=None, ts="2026-12-20T10:00:00Z"):
        if cost is None:
            cost = prices.cost_of({"input_tokens": inp, "output_tokens": out}, model, at=ts)[0]
        self.conn.execute("INSERT INTO turns(msg_id, session_id, run_id, ts, model, input, cache_write_5m,"
                          " cache_write_1h, cache_write, cache_read, output, cost_usd, ttl_assumed, kind)"
                          " VALUES (?,?,?,?,?,?,0,0,0,0,?,?,'5m','api')", (msg, sid, sid, ts, model, inp, out, cost))

    def session(self, sid, cost):
        self.conn.execute("INSERT INTO sessions(session_id, cost_usd, cost_source) VALUES (?,?,'turns')", (sid, cost))


class IssueTest(PriceLearnCase):
    def test_a_claude_model_priced_by_a_broader_row(self):
        self.assertEqual(prices.issue("claude-opus-5-7[1m]"), "priced as opus-5")
        self.assertEqual(prices.issue("claude-opus-4-1"), "priced as opus")      # $15/$75 on the page, $5/$25 here

    def test_a_model_with_its_own_row(self):
        for m in ("claude-opus-5-6[1m]", "claude-opus-5[1m]", "claude-sonnet-5-6", "claude-haiku-4-5-20251001",
                  "deepseek/deepseek-v4.1-flash-1017"):
            with self.subTest(m=m):
                self.assertIsNone(prices.issue(m))

    def test_no_row_at_all(self):
        self.assertEqual(prices.issue("moonshot/kimi-k3"), "no price")


class LearnedRowsTest(PriceLearnCase):
    def write(self, rows):
        with open(prices.learned_path(), "w", encoding="utf-8") as fh:
            json.dump({"rows": rows}, fh)
        prices._LEARNED["checked"] = 0.0

    def test_a_learned_row_prices_its_model_ahead_of_the_broader_row(self):
        self.write([{"model_key": "opus-5-7", "effective_from": "2026-12-30", "input": 3, "write_5m": 3.75,
                     "write_1h": 6, "read": 0.15, "output": 15}])
        self.assertEqual(prices.model_key("claude-opus-5-7[1m]"), "opus-5-7")
        self.assertIsNone(prices.issue("claude-opus-5-7"))
        self.assertEqual(prices.price_for("claude-opus-5-7")["output"], 15.0)
        self.assertEqual(prices.model_key("claude-opus-5[1m]"), "opus-5")       # the broader row still prices Opus 5

    def test_a_shipped_row_always_wins(self):
        self.write([{"model_key": "opus-5-5", "input": 99, "write_5m": 99, "write_1h": 99, "read": 99, "output": 99}])
        self.assertEqual(prices.price_for("claude-opus-5-5")["input"], 4.0)

    def test_a_broken_file_or_row_is_ignored(self):
        with open(prices.learned_path(), "w", encoding="utf-8") as fh:
            fh.write("{not json")
        prices._LEARNED["checked"] = 0.0
        self.assertEqual(prices.learned_rows(), ())
        self.write([{"model_key": "opus-5-7", "input": "x"}])
        self.assertEqual(prices.learned_rows(), ())


class PageTest(PriceLearnCase):
    def test_the_models_own_row(self):
        row, why = price_learn.anthropic_row("claude-opus-5-7", PAGE)
        self.assertIsNone(why)
        self.assertEqual((row["model_key"], row["input"], row["write_5m"], row["write_1h"], row["read"],
                          row["output"]), ("opus-5-7", 3.0, 3.75, 6.0, 0.15, 15.0))

    def test_a_row_breaking_anthropics_ratios_is_refused(self):
        row, why = price_learn.anthropic_row("claude-sonnet-5-9", PAGE)       # output 6x input: a misread
        self.assertIsNone(row)
        self.assertIn("ratios", why)

    def test_a_prompt_length_tier_waits_for_a_release(self):
        row, why = price_learn.anthropic_row("claude-haiku-5-9", PAGE)
        self.assertIsNone(row)
        self.assertIn("prompt length", why)

    def test_not_on_the_page(self):
        self.assertEqual(price_learn.anthropic_row("claude-opus-9-9", PAGE), (None, "not on Anthropic's pricing page"))
        self.assertEqual(price_learn.anthropic_row("moonshot/kimi-k3", PAGE)[1], "not a Claude model")


class CheckTest(PriceLearnCase):
    def test_a_new_model_is_learned_and_its_turns_repriced(self):
        self.turn("m1", "claude-opus-5-7")                     # priced as opus-5 at booking: $5 + $25
        self.turn("m2", "claude-opus-5-5")                     # $4 + $20
        self.session("s1", 54.0)
        found, lines = price_learn.check(self.conn, page=PAGE)
        self.assertEqual([f["model"] for f in found], ["claude-opus-5-7"])
        self.assertEqual(found[0]["learned"]["model_key"], "opus-5-7")
        self.assertEqual(prices.model_key("claude-opus-5-7"), "opus-5-7")
        cost = self.conn.execute("SELECT cost_usd FROM turns WHERE msg_id='m1'").fetchone()[0]
        self.assertAlmostEqual(cost, 18.0)                      # $3 + $15
        self.assertAlmostEqual(self.conn.execute("SELECT cost_usd FROM sessions WHERE session_id='s1'").fetchone()[0],
                               42.0)
        self.assertEqual(len(lines), 1)
        self.assertIn("priced claude-opus-5-7 from Anthropic's pricing page", lines[0])
        self.assertIn("$30.00 to $18.00", lines[0])
        self.assertEqual([r["model_key"] for r in price_learn.learned()], ["opus-5-7"])

    def test_once_a_day_per_model(self):
        self.turn("m1", "claude-opus-9-9")                      # on no page: told once, not looked up again
        state = {}
        _found, lines = price_learn.check(self.conn, page=PAGE, state=state)
        self.assertEqual(len(lines), 1)
        self.assertIn("has no price of its own", lines[0])
        with mock.patch.object(price_learn, "anthropic_row") as looked:
            _found, lines = price_learn.check(self.conn, page=PAGE, state=state)
        looked.assert_not_called()
        self.assertEqual(lines, [])

    def test_an_external_model_is_left_to_pa_ext(self):
        self.turn("m1", "moonshot/kimi-k3", cost=0.0)
        found, lines = price_learn.check(self.conn, page=PAGE)
        self.assertEqual(found[0]["issue"], "no price")
        self.assertIn("tools/pa_ext.py", found[0]["why_not"])
        self.assertEqual(lines, [])

    def test_a_prompt_tier_model_skips_the_claude_code_cross_check(self):
        self.turn("m1", "claude-haiku-5-5")
        with mock.patch.object(price_learn, "claude_delta", return_value=(-78.0, 0.01)) as delta:
            self.assertEqual(price_learn.findings(self.conn), [])
        delta.assert_not_called()

    def test_a_cross_check_miss_on_a_shipped_model_is_reported_not_overwritten(self):
        self.turn("m1", "claude-opus-5-6")
        with mock.patch.object(price_learn, "claude_delta", return_value=(12.0, 1.0)):
            found, lines = price_learn.check(self.conn, page=PAGE)
        self.assertIn("differs by +12.0%", found[0]["issue"])
        self.assertIn("matches the table", found[0]["why_not"])  # the page agrees with the shipped row
        self.assertEqual(price_learn.learned(), [])


class OpenRouterTest(PriceLearnCase):
    def test_rates_from_openrouter_pricing(self):
        r = price_learn.openrouter_rates({"prompt": "0.0000003", "completion": "0.0000012",
                                          "input_cache_read": "0.00000003"})
        self.assertEqual(r, {"input": 0.3, "write_5m": 0.3, "write_1h": 0.3, "read": 0.03, "output": 1.2})
        self.assertIsNone(price_learn.openrouter_rates({"prompt": "-1", "completion": "-1"}))

    def test_a_new_external_model_is_learned_once(self):
        row = price_learn.save_openrouter("moonshot/kimi-k3", "Moonshot", {"prompt": "0.0000006",
                                                                           "completion": "0.0000025"}, "at setup")
        self.assertEqual(row["model_key"], "kimi-k3")
        self.assertIsNone(prices.issue("moonshot/kimi-k3"))
        self.assertAlmostEqual(prices.cost_of({"input_tokens": 1000000, "output_tokens": 1000000},
                                              "moonshot/kimi-k3")[0], 3.1)
        self.assertIn("Moonshot", price_learn.pop_notice()[0])

    def test_a_shipped_external_model_is_not_overwritten(self):
        self.assertIsNone(price_learn.save_openrouter("deepseek/deepseek-v4.1-flash-1017", "X",
                                                      {"prompt": "1", "completion": "1"}, "at setup"))


class DailyRunTest(PriceLearnCase):
    def test_request_spawns_once_a_day(self):
        spawned = []
        notify.set_spawner(lambda cmd, env: spawned.append((cmd, env)) or True)
        self.assertTrue(price_learn.request())
        self.assertEqual(spawned[0][0][-2:], ["-m", "pa.price_learn"])
        self.assertFalse(price_learn.request())                 # the lock holds
        os.remove(price_learn._lock_path())
        with open(price_learn._state_path(), "w", encoding="utf-8") as fh:
            json.dump({"at": __import__("time").time()}, fh)
        self.assertFalse(price_learn.request())                 # checked today
        self.assertEqual(len(spawned), 1)

    def test_main_writes_state_and_notice(self):
        self.turn("m1", "claude-opus-5-7")
        self.conn.commit()
        with mock.patch.object(price_learn, "fetch_page", return_value=PAGE):
            self.assertEqual(price_learn.main([]), 0)
        self.assertFalse(price_learn.due())
        self.assertIn("priced claude-opus-5-7", price_learn.pop_notice()[0])
        self.assertEqual(price_learn.pop_notice(), [])
        self.assertFalse(os.path.exists(price_learn._lock_path()))


class DoctorTest(PriceLearnCase):
    def test_the_row_names_unpriced_models_and_learned_keys(self):
        self.turn("m1", "moonshot/kimi-k3", cost=0.0)
        price_learn.save_row({"model_key": "opus-5-7", "input": 3, "write_5m": 3.75, "write_1h": 6, "read": 0.15,
                              "output": 15}, "test")
        doc = ledger_cli._Doctor()
        ledger_cli._doctor_prices(doc, self.conn)
        self.assertTrue(doc.lines[0].startswith("WARN"), doc.lines)
        self.assertIn("moonshot/kimi-k3 no price", doc.lines[0])
        self.assertIn("learned (add to the next release): opus-5-7", doc.lines[0])

    def test_ok_when_every_model_has_its_row(self):
        self.turn("m1", "claude-opus-5-6")
        doc = ledger_cli._Doctor()
        ledger_cli._doctor_prices(doc, self.conn)
        self.assertEqual(doc.lines, ["OK   prices: every model seen in 30 days has its own row"])


if __name__ == "__main__":
    unittest.main()
