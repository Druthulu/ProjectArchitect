"""3.37.0: usage promotions from Claude Code's own usage-bar notice (pa.promo) keep the fit's windows apart."""

import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from pa import fit, ledger_cli, paths, promo  # noqa: E402

TEXT = "Up to 2x usage until Jan 3, 4pm PT \u00b7 Terms apply: clau.de/2x-terms"
DEC22 = dt.datetime(2026, 12, 22, 7, 0, tzinfo=dt.timezone.utc).timestamp()
JAN4 = dt.datetime(2027, 1, 4, 0, 0, tzinfo=dt.timezone.utc).timestamp()
DEC21 = dt.datetime(2026, 12, 21, 8, 0, tzinfo=dt.timezone.utc).timestamp()


class PromoCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="pa3-promo-")
        self._env = os.environ.get("PA_LEDGER_DIR")
        os.environ["PA_LEDGER_DIR"] = os.path.join(self.dir, "ledger")
        os.makedirs(os.environ["PA_LEDGER_DIR"])
        promo._CACHE.update(path=None, mtime=None, rows=())
        self.cj = os.path.join(self.dir, ".claude.json")

    def tearDown(self):
        if self._env is None:
            os.environ.pop("PA_LEDGER_DIR", None)
        else:
            os.environ["PA_LEDGER_DIR"] = self._env
        promo._CACHE.update(path=None, mtime=None, rows=())
        shutil.rmtree(self.dir, ignore_errors=True)

    def claude_json(self, notices):
        with open(self.cj, "w", encoding="utf-8") as fh:
            json.dump({"cachedGrowthBookFeatures": {promo.FLAG: notices}}, fh)


class ParseTest(PromoCase):
    def test_the_holiday_notice(self):
        self.assertEqual(promo.parse(TEXT, now=DEC22), {"multiplier": 2.0, "end": JAN4})   # 4pm PST = 00:00 UTC

    def test_daylight_time_and_no_time_of_day(self):
        jun = dt.datetime(2027, 6, 1, tzinfo=dt.timezone.utc).timestamp()
        got = promo.parse("3x usage until Jul 4, 9am PT", now=jun)
        self.assertEqual(got["end"], dt.datetime(2027, 7, 4, 16, 0, tzinfo=dt.timezone.utc).timestamp())  # PDT
        self.assertEqual(promo.parse("2x until Jul 4", now=jun)["end"],
                         dt.datetime(2027, 7, 5, 6, 59, tzinfo=dt.timezone.utc).timestamp())

    def test_not_a_promotion(self):
        self.assertIsNone(promo.parse("Weekly limit resets Mon 4am", now=DEC22))
        self.assertIsNone(promo.parse("", now=DEC22))


class ObserveTest(PromoCase):
    def test_recorded_once_with_the_seeded_start(self):
        self.claude_json([{"bar": "seven_day", "text": TEXT, "variant": "suggestion"}])
        new = promo.observe(now=DEC22, claude_json=self.cj)
        self.assertEqual(len(new), 1)
        self.assertEqual((new[0]["multiplier"], new[0]["start"], new[0]["end"]), (2.0, DEC21, JAN4))
        self.assertEqual(promo.observe(now=DEC22 + 60, claude_json=self.cj), [])
        self.assertEqual(promo.active(DEC22)["text"], TEXT)
        self.assertIsNone(promo.active(JAN4 + 1))
        self.assertIsNone(promo.active(DEC21 - 1))

    def test_a_new_notice_starts_when_first_seen(self):
        self.claude_json([{"text": "Up to 3x usage until Feb 1, 4pm PT"}])
        promo.observe(now=DEC22, claude_json=self.cj)
        self.assertEqual(promo.recorded()[0]["start"], DEC22)

    def test_no_notice_no_file(self):
        self.claude_json([])
        self.assertEqual(promo.observe(now=DEC22, claude_json=self.cj), [])
        self.assertFalse(os.path.exists(promo.path()))
        self.assertEqual(promo.notices(os.path.join(self.dir, "missing.json")), [])


class PoolingTest(PromoCase):
    def fits(self):
        return [{"slope": 0.006, "se": 0.0001, "window": "five_hour", "resets_at": DEC21 - 3600 * k} for k in (30, 20, 10)] \
            + [{"slope": 0.003, "se": 0.0001, "window": "five_hour", "resets_at": DEC22 - 3600 * k} for k in (12, 6)]

    def test_promotion_windows_pool_only_with_each_other(self):
        self.claude_json([{"text": TEXT}])
        promo.observe(now=DEC22, claude_json=self.cj)
        import time
        want = 0.003 if DEC21 <= time.time() < JAN4 else 0.006                   # pooled_slope judges now
        self.assertAlmostEqual(fit.pooled_slope(self.fits())["slope"], want)
        self.assertAlmostEqual(fit._current_period(self.fits(), {}, at=DEC22)[0]["slope"], 0.003)
        self.assertEqual(len(fit._current_period(self.fits(), {}, at=DEC22)), 2)
        self.assertEqual(len(fit._current_period(self.fits(), {}, at=DEC21 - 60)), 3)

    def test_without_a_promotion_everything_pools(self):
        self.assertEqual(len(fit._current_period(self.fits(), {}, at=DEC22)), 5)

    def test_status_at_judges_a_window_at_its_middle(self):
        self.claude_json([{"text": TEXT}])
        promo.observe(now=DEC22, claude_json=self.cj)
        self.assertEqual(promo.status_at("seven_day", DEC21 + 4 * 86400), TEXT)      # middle Dec 21 20:00: inside
        self.assertIsNone(promo.status_at("seven_day", DEC21 + 3 * 86400))            # middle Dec 20 20:00: before
        self.assertIsNone(promo.status_at("five_hour", "not a time"))


class DoctorTest(PromoCase):
    def test_the_row(self):
        doc = ledger_cli._Doctor()
        ledger_cli._doctor_rate_periods(doc, None)
        self.assertEqual(doc.lines, ["OK   usage promotion: none running"])
        self.claude_json([{"text": TEXT}])
        promo.observe(now=DEC22, claude_json=self.cj)
        promo._CACHE["path"] = None
        doc = ledger_cli._Doctor()
        orig = promo.active
        promo.active = lambda at=None: orig(DEC22)
        try:
            ledger_cli._doctor_rate_periods(doc, None)
        finally:
            promo.active = orig
        self.assertIn("usage promotion: Up to 2x usage until Jan 3, 4pm PT", doc.lines[0])
        self.assertIn("2026-12-21 08:00 UTC to 2027-01-04 00:00 UTC", doc.lines[0])


class EarlyRatioTest(unittest.TestCase):
    def test_rate_change(self):
        self.assertAlmostEqual(fit.rate_change(0.006, 0.003), 0.5)
        self.assertIsNone(fit.rate_change(0.006, 0.0055))
        self.assertIsNone(fit.rate_change(0.006, 0.003, old_se=0.002, new_se=0.001))  # inside the noise
        self.assertIsNone(fit.rate_change(0, 0.003))


if __name__ == "__main__":
    unittest.main()
