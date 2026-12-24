"""3.37.5 (GitHub #34): the one-pass savings walk gives what the walk it replaced gave, for every run at once, in a time that
grows with the turns and the rows, not with their product."""

import os
import random
import sys
import time
import unittest

PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PKG)

from pa import savings  # noqa: E402


def reference_walk(rows, turns, vtl_s, fallback_model=None, t0=None, t1=None, window=None,
                  on_credit=None):
    """The walk before 3.37.5, which visits every row on every turn: slow, and what the figures are held to."""
    window = int(window or 1000000)  # T30: plain 1M cycle; was 1M or 200k per the price table
    written = set()          # row indices that have had their first write
    dropped = set()          # row indices dropped by a window cycle (T30)
    prev_epoch = None
    per_row = {}
    gross = 0.0
    by_account = {}

    for t in turns:
        ts = savings._field(t, "ts")
        m = savings._field(t, "model") or fallback_model
        ctx = savings._int(savings._field(t, "ctx"))
        account = savings._field(t, "account")
        e = savings._epoch(ts)

        cold = (prev_epoch is not None and e is not None
                and (e - prev_epoch) > vtl_s)
        if e is not None:
            prev_epoch = e

        # Should this turn contribute credits?
        in_window = True
        if t0 and str(ts) < str(t0):
            in_window = False
        if t1 and str(ts) >= str(t1):
            in_window = False

        first_items = []
        carried_items = []
        first_mass = 0
        carried_mass = 0

        for idx, (krid, ret_at, kept, parent) in enumerate(rows):
            if not (ret_at and ts and str(ret_at) < str(ts)):
                continue
            if idx in dropped:
                continue
            if idx not in written:
                written.add(idx)
                first_mass += kept
                first_items.append((krid, kept, parent))
            else:
                carried_mass += kept
                carried_items.append((idx, krid, kept, parent))

        # The window cycles: the carry is dropped when this turn would overflow it
        if ctx + carried_mass + first_mass > window:
            for item in carried_items:
                dropped.add(item[0])
            carried_items = []
            carried_mass = 0

        p = savings.prices.price_for(m)
        if not p:
            # State updated above; skip credit
            continue
        w1h = float(p["write_1h"])
        rd = float(p["read"])

        if not in_window:
            continue

        turn_usd = 0.0

        # First writes: only the room left in the window this turn
        cr_first = min(first_mass, max(0, window - ctx))

        # Credit first writes at write_1h
        if first_items and cr_first > 0:
            scale = cr_first / first_mass
            for krid, kept, parent in first_items:
                usd = kept * scale * w1h / 1e6
                entry = per_row.setdefault(krid, {"usd": 0.0, "R": kept, "N": 0,
                    "n_cold": 0, "first_write_ttl": "1h", "parent_run_id": parent,
                    "by_account": {}})
                entry["usd"] += usd
                entry["N"] += 1
                if account is not None:
                    entry["by_account"][account] = entry["by_account"].get(account, 0.0) + usd
                gross += usd
                turn_usd += usd
                if on_credit is not None:
                    on_credit(ts, account, krid, parent, usd)

        # Credit carried mass in full (the cycle above keeps it inside the window)
        if carried_items and carried_mass > 0:
            rate = w1h if cold else rd
            for _idx, krid, kept, parent in carried_items:
                usd = kept * rate / 1e6
                entry = per_row.setdefault(krid, {"usd": 0.0, "R": kept, "N": 0,
                    "n_cold": 0, "first_write_ttl": "1h", "parent_run_id": parent,
                    "by_account": {}})
                entry["usd"] += usd
                entry["N"] += 1
                if cold:
                    entry["n_cold"] += 1
                if account is not None:
                    entry["by_account"][account] = entry["by_account"].get(account, 0.0) + usd
                gross += usd
                turn_usd += usd
                if on_credit is not None:
                    on_credit(ts, account, krid, parent, usd)

        if turn_usd > 0 and account is not None:
            by_account[account] = by_account.get(account, 0.0) + turn_usd

    return per_row, gross, by_account


MODELS = ("claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5", "no-such-model", None)


def stamp(s):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(1_790_000_000 + s))


def session(rng):
    """A random session: rows and turns in time order, with equal stamps, cold gaps, unpriced models, several accounts,
    rows of 0 tokens and rows that never returned."""
    at, turns = 0, []
    for _ in range(rng.randint(1, 60)):
        at += rng.choice((0, 1, 5, 60, 600, 4000, 9000))
        turns.append({"ts": stamp(at), "model": rng.choice(MODELS), "ctx": rng.randint(0, 900_000),
                      "account": rng.choice(("a", "b", None))})
    rows = [("r%d" % i, stamp(rng.randint(-10, at + 10)) if rng.random() < 0.95 else None,
             rng.choice((0, 1, 900, 40_000, 300_000)), rng.choice(("main", "e1", "c1", None)))
            for i in range(rng.randint(0, 40))]
    rows.sort(key=lambda r: str(r[1] or ""))
    if rows and rng.random() < 0.2:                 # one id twice, as a resumed helper books
        rows[-1] = (rows[0][0],) + rows[-1][1:]
    return rows, turns


class WalkTest(unittest.TestCase):
    def assertSame(self, got, want, msg):
        (rows, gross, accounts), (rows0, gross0, accounts0) = got, want
        self.assertEqual(set(rows), set(rows0), msg)
        self.assertAlmostEqual(gross, gross0, 9, msg)
        self.assertEqual(set(k for k, v in accounts.items() if v > 1e-12), set(k for k, v in accounts0.items() if v > 1e-12), msg)
        for k, v in accounts0.items():
            self.assertAlmostEqual(accounts.get(k, 0.0), v, 9, msg)
        for k, r0 in rows0.items():
            r = rows[k]
            self.assertEqual([r[f] for f in ("R", "N", "n_cold", "first_write_ttl", "parent_run_id")],
                             [r0[f] for f in ("R", "N", "n_cold", "first_write_ttl", "parent_run_id")], (msg, k))
            self.assertAlmostEqual(r["usd"], r0["usd"], 9, (msg, k))
            for acct, usd in r0["by_account"].items():
                self.assertAlmostEqual(r["by_account"].get(acct, 0.0), usd, 9, (msg, k))

    def test_random_sessions_against_the_old_walk(self):
        rng = random.Random(34)
        for n in range(1500):
            rows, turns = session(rng)
            kw = {"window": rng.choice((None, 200_000, 1_000_000)), "fallback_model": rng.choice((None, "claude-opus-5-6"))}
            if rng.random() < 0.5:
                kw["t0"], kw["t1"] = sorted((stamp(rng.randint(0, 60_000)), stamp(rng.randint(0, 60_000))))
            self.assertSame(savings._vanilla_walk(rows, turns, 3600, **kw), reference_walk(rows, turns, 3600, **kw), n)

    def test_the_credits_per_turn_and_group(self):
        """What the savings tally stores: each turn's credits by the family of the row's parent."""
        rng = random.Random(5)
        family = {"main": "opus", "e1": "opus", "c1": "sonnet", None: "unknown"}.get
        for n in range(400):
            rows, turns = session(rng)
            got, want = {}, {}

            def add(ts, account, fam, usd):
                got[(ts, account, fam)] = got.get((ts, account, fam), 0.0) + usd

            def add0(ts, account, _krid, parent, usd):
                key = (ts, account, family(parent))
                want[key] = want.get(key, 0.0) + usd
            savings._vanilla_walk(rows, turns, 3600, on_credit=add, group=family)
            reference_walk(rows, turns, 3600, on_credit=add0)
            self.assertEqual(set(got), set(want), n)
            for k, v in want.items():
                self.assertAlmostEqual(got[k], v, 9, (n, k))

    def test_a_long_session_is_walked_in_time(self):
        """The reporter's session had 53,937 turns and 2,610 rows and took 13-20 s, past the Stop hook's 8 s."""
        turns = [{"ts": stamp(i * 20), "model": "claude-opus-5-6", "ctx": 100_000, "account": "a"} for i in range(54_000)]
        rows = [("r%d" % i, stamp(i * 400 + 3), 300, "e%d" % (i % 600)) for i in range(2_600)]
        t0 = time.process_time()
        per_row, _gross, _accounts = savings._vanilla_walk(rows, turns, 3600)
        self.assertEqual(len(per_row), 2_600)
        self.assertLess(time.process_time() - t0, 4.0)      # about 0.3 s; the old walk's 140 million visits take 13 s and more


if __name__ == "__main__":
    unittest.main()
