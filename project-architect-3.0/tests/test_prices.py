"""pa.prices: T2 -- cost-state reconciliation and model-id normalization.

T2 (design doc F, section 0 V2): recompute every ``modelUsage[m].costUSD`` of
the two reference ``cost-state`` records from its own token counts.

What reconciles, measured on this machine:

  fixture  model                        1h writes   5m writes   asserted
  -------  ---------------------------  ----------  ----------  --------------------
  vantage  claude-fable-5-1 (main)      +0.000 %    -15.53 %    <= 0.1 % at 1h
  vantage  claude-sonnet-5 (subagents)  +20.61 %    +0.000 %    <= 5 % at 5m
  vantage  claude-haiku-4-5-2025…       +0.000 %    +0.000 %    <= 5 % (no cache use)
  td       claude-opus-5[1m] (main)     +0.000 %    -4.81 %     <= 0.1 % at 1h
  td       claude-haiku-4-5-2025…       +0.000 %    +0.000 %    <= 5 %
  td       claude-fable-5-1 (mixed)     +7.22 %     -12.05 %    bracketed only

The TD session ran Fable as *both* an expert model (1h writes) and subagent
traffic (5m writes), so no single TTL reproduces its row; the test asserts only
that the actual cost lies inside the 5m..1h bracket and documents the split.
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pa import prices  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")

# fixture file -> (main model priced at 1h, models that are pure 5m subagent traffic)
CASES = {
    "cost_state_vantage_e2eed858.json": ("claude-fable-5-1",
                                         ("claude-sonnet-5", "claude-haiku-4-5-20251001")),
    "cost_state_td_76c977f4.json": ("claude-opus-5[1m]",
                                    ("claude-haiku-4-5-20251001",)),
}


def _load(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as fh:
        return json.load(fh)


def _pct(computed, actual):
    return abs(computed - actual) / actual * 100.0 if actual else 0.0


class CostStateReconciliationTest(unittest.TestCase):

    def test_main_model_reconciles_to_the_cent_at_1h(self):
        for name, (main, _) in CASES.items():
            with self.subTest(fixture=name, model=main):
                usage = _load(name)["modelUsage"][main]
                cost, parts = prices.cost_of(usage, main, ttl_default="1h")
                self.assertTrue(parts["priced"])
                self.assertLessEqual(_pct(cost, usage["costUSD"]), 0.1,
                                     "%s/%s: %r vs %r" % (name, main, cost, usage["costUSD"]))

    def test_subagent_models_reconcile_at_5m(self):
        for name, (_, subs) in CASES.items():
            for model in subs:
                with self.subTest(fixture=name, model=model):
                    usage = _load(name)["modelUsage"][model]
                    cost, _parts = prices.cost_of(usage, model, ttl_default="5m")
                    self.assertLessEqual(_pct(cost, usage["costUSD"]), 5.0,
                                         "%s/%s: %r vs %r" % (name, model, cost, usage["costUSD"]))

    def test_mixed_ttl_row_is_bracketed_not_asserted(self):
        # TD's Fable row mixes expert (1h) and subagent (5m) writes: 5m under-
        # counts by 12.0 %, 1h over-counts by 7.2 %, the truth is in between.
        usage = _load("cost_state_td_76c977f4.json")["modelUsage"]["claude-fable-5-1"]
        low, _ = prices.cost_of(usage, "claude-fable-5-1", ttl_default="5m")
        high, _ = prices.cost_of(usage, "claude-fable-5-1", ttl_default="1h")
        self.assertLess(low, usage["costUSD"])
        self.assertGreater(high, usage["costUSD"])

    def test_totals_cover_the_session_cost(self):
        # Sum of the per-model reconciliations is within 0.1 % of totalCostUSD
        # when each model is priced with its own TTL (mixed row excluded).
        cs = _load("cost_state_vantage_e2eed858.json")
        total = 0.0
        for model, usage in cs["modelUsage"].items():
            ttl = "1h" if model == "claude-fable-5-1" else "5m"
            total += prices.cost_of(usage, model, ttl_default=ttl)[0]
        self.assertLessEqual(_pct(total, cs["totalCostUSD"]), 0.1)

    def test_split_in_the_record_beats_the_ttl_default(self):
        usage = {"input_tokens": 0, "cache_creation_input_tokens": 1000,
                 "cache_read_input_tokens": 0, "output_tokens": 0,
                 "cache_creation": {"ephemeral_5m_input_tokens": 400,
                                    "ephemeral_1h_input_tokens": 600}}
        cost, parts = prices.cost_of(usage, "claude-fable-5-1", ttl_default="5m")
        self.assertEqual(parts["ttl"], "split")
        self.assertAlmostEqual(cost, (400 * 12.5 + 600 * 20.0) / 1e6, places=12)

    def test_unknown_model_is_unpriced_not_fatal(self):
        cost, parts = prices.cost_of({"input_tokens": 10}, "gpt-5-turbo")
        self.assertEqual(cost, 0.0)
        self.assertFalse(parts["priced"])
        self.assertIsNone(prices.price_for("<synthetic>"))


class PromptTierTest(unittest.TestCase):
    """3.22: Haiku 5.5 is priced by prompt length, stepping at 100,000 tokens."""

    LOW = (0.10, 0.125, 0.20, 0.01, 0.50)
    HIGH = (0.50, 0.625, 1.00, 0.05, 2.50)

    @staticmethod
    def _usage(inp, w1, read, out):
        return {"input_tokens": inp, "cache_read_input_tokens": read, "output_tokens": out,
                "cache_creation_input_tokens": w1,
                "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": w1}}

    def _want(self, rates, inp, w1, read, out):
        return (inp * rates[0] + w1 * rates[2] + read * rates[3] + out * rates[4]) / 1e6

    def test_haiku_5_5_has_its_own_key(self):
        self.assertEqual(prices.model_key("claude-haiku-5-5"), "haiku-5-5")
        self.assertEqual(prices.model_key("claude-haiku-5-5-20261001"), "haiku-5-5")
        self.assertEqual(prices.prompt_tier("claude-haiku-5-5"), prices.PROMPT_TIERS["haiku-5-5"])
        self.assertIsNone(prices.prompt_tier("claude-haiku-4-5"))

    def test_below_and_at_100k_bills_the_base_rates(self):
        for inp, w1, read in ((1000, 2000, 50000), (10000, 40000, 50000)):   # 53k, exactly 100k
            with self.subTest(ctx=inp + w1 + read):
                cost, parts = prices.cost_of(self._usage(inp, w1, read, 500), "claude-haiku-5-5")
                self.assertFalse(parts["prompt_tier"])
                self.assertAlmostEqual(cost, self._want(self.LOW, inp, w1, read, 500), places=12)

    def test_over_100k_bills_the_whole_request_at_the_tier(self):
        cost, parts = prices.cost_of(self._usage(10000, 40000, 50001, 500), "claude-haiku-5-5")
        self.assertTrue(parts["prompt_tier"])
        self.assertAlmostEqual(cost, self._want(self.HIGH, 10000, 40000, 50001, 500), places=12)

    def test_the_tier_at_300k(self):
        u = self._usage(100000, 100000, 100000, 1000)                       # 300k
        tiered = prices.cost_of(u, "claude-haiku-5-5")
        self.assertAlmostEqual(tiered[0], self._want(self.HIGH, 100000, 100000, 100000, 1000),
                               places=12)

    def test_explicit_ctx_overrides_the_usage(self):
        u = self._usage(10000, 40000, 60000, 500)                            # 110k by usage
        self.assertFalse(prices.cost_of(u, "claude-haiku-5-5", ctx=0)[1]["prompt_tier"])
        small = self._usage(100, 0, 0, 10)
        self.assertTrue(prices.cost_of(small, "claude-haiku-5-5", ctx=150000)[1]["prompt_tier"])

    def test_rates_for(self):
        row = prices.price_for("claude-haiku-5-5")
        self.assertEqual(prices.rates_for(row, 100000), ({"input": 0.10, "write_5m": 0.125,
                         "write_1h": 0.20, "read": 0.01, "output": 0.50}, None))
        self.assertEqual(prices.rates_for(row, 100001)[1], "prompt")   # 3.24 T3.2: warmer._rates left


class NormalizeModelTest(unittest.TestCase):

    def test_date_suffix_and_context_tag_are_stripped(self):
        cases = {
            "claude-haiku-4-5-20251001": "claude-haiku-4-5",
            "claude-opus-5[1m]": "claude-opus-5",
            "claude-fable-5-1[1m]": "claude-fable-5-1",
            "CLAUDE-SONNET-5": "claude-sonnet-5",
            "claude-opus-4-6-20260115": "claude-opus-4-6",
            "": "",
        }
        for raw, want in cases.items():
            with self.subTest(model=raw):
                self.assertEqual(prices.normalize_model(raw), want)
        self.assertEqual(prices.normalize_model(None), "")

    def test_most_specific_key_wins(self):
        self.assertEqual(prices.model_key("claude-fable-5-2[1m]"), "fable-5-2")   # 3.32.16: was "fable-5"
        self.assertEqual(prices.model_key("claude-fable-5-1"), "fable-5-1")
        self.assertEqual(prices.model_key("claude-fable-5"), "fable-5")
        self.assertEqual(prices.model_key("claude-sonnet-5-5"), "sonnet-5-5")
        self.assertEqual(prices.model_key("claude-sonnet-5-5[1m]"), "sonnet-5-5")
        self.assertEqual(prices.model_key("claude-sonnet-5"), "sonnet-5")
        self.assertEqual(prices.model_key("claude-sonnet-4-6"), "sonnet-4-6")
        self.assertEqual(prices.model_key("claude-opus-4-6"), "opus-4-6")
        self.assertEqual(prices.model_key("claude-opus-5-5"), "opus-5-5")
        self.assertEqual(prices.model_key("claude-opus-5-6[1m]"), "opus-5-6")       # 3.37.0: was "opus-5"
        self.assertEqual(prices.model_key("claude-sonnet-5-6[1m]"), "sonnet-5-6")   # 3.37.0: was "sonnet-5"
        self.assertEqual(prices.model_key("claude-opus-5[1m]"), "opus-5")
        self.assertEqual(prices.model_key("claude-haiku-4-5-20251001"), "haiku-4-5")
        self.assertIsNone(prices.model_key("llama-3"))

    def test_price_columns_match_the_spec_table(self):
        want = {
            "claude-opus-4-6": (5, 6.25, 10, 0.50, 25, "old"),
            "claude-opus-5-5": (4, 5.00, 8, 0.20, 20, "new"),
            "claude-opus-5-6": (4, 5.00, 8, 0.20, 20, "new"),
            "claude-sonnet-5-6": (2, 2.50, 4, 0.10, 10, "new"),
            "claude-opus-5": (5, 6.25, 10, 0.50, 25, "new"),
            "claude-sonnet-5-5": (2, 2.50, 4, 0.10, 10, "new"),
            "claude-haiku-5-5": (0.10, 0.125, 0.20, 0.01, 0.50, "new"),
            "claude-sonnet-5": (2, 2.50, 4, 0.20, 10, "new"),
            "claude-sonnet-4-6": (3, 3.75, 6, 0.30, 15, "old"),
            "claude-haiku-4-5": (1, 1.25, 2, 0.10, 5, "old"),
            "claude-fable-5-2": (8, 10.00, 16, 0.20, 40, "new"),
            "claude-fable-5-1": (10, 12.50, 20, 0.25, 50, "new"),
            "claude-fable-5": (10, 12.50, 20, 1.00, 50, "new"),
        }
        for model, row in want.items():
            with self.subTest(model=model):
                p = prices.price_for(model)
                self.assertEqual((p["input"], p["write_5m"], p["write_1h"], p["read"],
                                  p["output"], p["tokenizer"]), row)

    def test_effective_from_selects_the_latest_row_at_or_before_at(self):
        p_now = prices.price_for("claude-fable-5-1")
        p_then = prices.price_for("claude-fable-5-1", at="2026-09-30")
        self.assertEqual(p_now["effective_from"], p_then["effective_from"])
        # a date before every row still prices (oldest row), never returns None
        self.assertIsNotNone(prices.price_for("claude-fable-5-1", at="2020-01-01"))

    def test_sonnet_5_5_cache_read_halves_from_2026_10_07(self):
        self.assertEqual(prices.price_for("claude-sonnet-5-5", at="2026-10-06")["read"], 0.20)
        self.assertEqual(prices.price_for("claude-sonnet-5-5", at="2026-10-07T00:01:00Z")["read"], 0.10)
        self.assertEqual(prices.price_for("claude-sonnet-5-5")["read"], 0.10)
        self.assertEqual(prices.price_for("claude-opus-5-5")["read"], 0.20)
        usage = {"input_tokens": 0, "cache_read_input_tokens": 1000000, "output_tokens": 0}
        self.assertAlmostEqual(prices.cost_of(usage, "claude-sonnet-5-5", at="2026-10-01")[0], 0.20)
        self.assertAlmostEqual(prices.cost_of(usage, "claude-sonnet-5-5", at="2026-10-07")[0], 0.10)

    def test_rows_for_db_shape(self):
        rows = prices.rows_for_db()
        self.assertEqual(len(rows), len(prices.PRICES))
        self.assertEqual(len(rows[0]), 9)


if __name__ == "__main__":
    unittest.main()
