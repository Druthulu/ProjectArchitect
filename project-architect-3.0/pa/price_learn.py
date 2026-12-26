"""3.37.0 (the developer, 2026-12-21): a model PA3 prices by no row of its own gets one by itself.

The check (:func:`check`): every model the ledger saw in the last ``SEEN_DAYS`` days whose price has an
:func:`pa.prices.issue` ("no price", "priced as <key>"), and every Claude model whose priced cost differs from
Claude Code's own cost record (the transcript's ``cost-state``, :func:`claude_delta`) by more than
``TOLERANCE_PCT``. Each is looked up once a day at most:

* a Claude model in Anthropic's pricing page (``PAGE_URL``, markdown, no sign-in): its own row, taken only when
  the five prices keep Anthropic's ratios (5m writes 1.25x input, 1h writes 2x, output 5x, reads below input)
  and, when Claude Code's cost record exists, reproduce it within ``TOLERANCE_PCT``; a row priced by prompt
  length (a tier) waits for a release, since tiers live in code;
* an external model (OpenRouter) is priced by tools/pa_ext.py at setup and at its first run
  (:func:`save_openrouter`).

A learned row goes to ``<ledger>/prices-learned.json`` (:func:`pa.prices.learned_rows`; a shipped row always
wins), the turns that model already booked are repriced (:func:`reprice`), and one notice line is shown once at
the next session start (:func:`pop_notice`). :func:`request` runs the check detached, once a day, single flight.
"""

import datetime as dt
import json
import os
import sys
import time

from . import paths, prices

PAGE_URL = "https://platform.claude.com/docs/en/about-claude/pricing.md"
SEEN_DAYS = 30
DAY_S = 86400
TOLERANCE_PCT = 2.0
_LOCK_STALE_S = 1800
_RATIOS = {"write_5m": 1.25, "write_1h": 2.0, "output": 5.0}


def _state_path():
    return paths.state_path("prices-check.json")


def _notice_path():
    return paths.state_path("prices-notice.json")


def _lock_path():
    return paths.state_path("prices-check.lock")


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _today():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")


# --------------------------------------------------------------------------- learned rows

def save_row(row, source):
    """Add ``row`` (``model_key`` and the five rates, optional ``effective_from`` / ``tokenizer`` / ``window``)
    to the learned file, replacing that key's row of the same date. Returns the row written."""
    from . import fsutil
    rec = {"model_key": str(row["model_key"]).lower(), "effective_from": row.get("effective_from") or _today(),
           "input": float(row["input"]), "write_5m": float(row["write_5m"]), "write_1h": float(row["write_1h"]),
           "read": float(row["read"]), "output": float(row["output"]),
           "tokenizer": row.get("tokenizer", "new"), "window": row.get("window", "1m"),
           "source": source, "learned_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}

    def fn(data):
        data = data if isinstance(data, dict) else {}
        rows = [r for r in (data.get("rows") or []) if isinstance(r, dict)
                and not (r.get("model_key") == rec["model_key"] and r.get("effective_from") == rec["effective_from"])]
        rows.append(rec)
        data["rows"] = rows
        return data
    path = prices.learned_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fsutil.locked_update(path, fn, default={})
    prices._LEARNED["checked"] = 0.0                    # re-read at the next lookup
    return rec


def learned():
    """The learned file's rows as written (with source and date), for the doctor."""
    data = _read_json(prices.learned_path(), {})
    return [r for r in (data.get("rows") or []) if isinstance(r, dict)] if isinstance(data, dict) else []


# --------------------------------------------------------------------------- Anthropic's pricing page

def ratios_ok(row):
    """True when ``row`` keeps Anthropic's price ratios (a misread page fails them)."""
    try:
        base = float(row["input"])
        if base <= 0:
            return False
        for field, ratio in _RATIOS.items():
            if abs(float(row[field]) - base * ratio) > base * ratio * 0.005:
                return False
        return 0 < float(row["read"]) < base
    except (KeyError, TypeError, ValueError):
        return False


def anthropic_row(model, text):
    """``(row, why_not)``: the pricing page's row for Claude ``model`` (``text``: the page), or None and why."""
    from . import ledger_cli
    own = prices.own_key(model)
    if not own:
        return None, "not a Claude model"
    rows = [r for r in ledger_cli.parse_price_table(text or "", [], any_key=True) if r.get("model_key") == own]
    if not rows:
        return None, "not on Anthropic's pricing page"
    row = rows[0]
    if row.get("tier"):
        return None, "priced by prompt length on the pricing page (a release adds its tier)"
    if not ratios_ok(row):
        return None, "the pricing page's row does not keep Anthropic's price ratios (misread)"
    return dict(row, model_key=own), None


def fetch_page(url=PAGE_URL, timeout=20):
    from . import ledger_cli
    return ledger_cli.fetch_price_page(url, timeout=timeout)


# --------------------------------------------------------------------------- Claude Code's own cost

def claude_delta(conn, model):
    """``(delta_pct, cost_state_usd)`` of ``model`` in the newest session transcript holding Claude Code's cost
    record for it (priced at the current table), or ``(None, None)``."""
    from . import ledger_cli, transcript
    nk = prices.normalize_model(model)
    try:
        rows = conn.execute(
            "SELECT s.transcript_path AS p FROM turns t JOIN sessions s ON s.session_id = t.session_id"
            " WHERE t.model = ? AND s.transcript_path IS NOT NULL GROUP BY s.session_id"
            " ORDER BY MAX(t.ts) DESC LIMIT 3", (model,)).fetchall()
    except Exception:
        return None, None
    for r in rows:
        path = r["p"] if hasattr(r, "keys") else r[0]
        state = transcript.cost_state_last(path) if path and os.path.isfile(path) else None
        if not state:
            continue
        models, _worst, _ok = ledger_cli._price_check(state, {})
        for m in models:
            if m["model"] == nk and m.get("graded") and m.get("delta_pct") is not None:
                return float(m["delta_pct"]), float(m["cost_state_usd"])
    return None, None


# --------------------------------------------------------------------------- external (OpenRouter) rows

def openrouter_rates(pricing):
    """$/MTok rates from an OpenRouter ``pricing`` object (USD per token as strings), or None.

    Caching is implicit there, so both write rates equal the input rate (as the shipped external rows)."""
    def per_m(k):
        try:
            v = float(pricing[k])
        except (KeyError, TypeError, ValueError):
            return None
        return None if v < 0 else round(v * 1e6, 6)
    if not isinstance(pricing, dict):
        return None
    inp, out = per_m("prompt"), per_m("completion")
    if inp is None or out is None:
        return None
    read = per_m("input_cache_read")
    return {"input": inp, "write_5m": inp, "write_1h": inp, "read": inp if read is None else read, "output": out}


def external_key(model_id):
    """``deepseek/deepseek-v4.1-flash-1017`` -> ``deepseek-v4.1-flash-1017``: the id after the author, lowercase."""
    return prices.normalize_model(str(model_id or "").split("/", 1)[-1])


def save_openrouter(model_id, host, pricing, why):
    """Learn an OpenRouter model's row from one host's ``pricing``; None when the pricing is unusable.

    Skipped when a shipped row already prices the model."""
    rates = openrouter_rates(pricing)
    key = external_key(model_id)
    if not rates or not key or any(t[0] in prices.normalize_model(model_id) for t in prices.PRICES):
        return None
    row = save_row(dict(rates, model_key=key, tokenizer=None), "openrouter %s (%s)" % (host or "?", why))
    _notice(["PA3: priced %s at %s's OpenRouter rates ($%s in / $%s out per million tokens), %s." % (
        model_id, host or "its host", _usd(rates["input"]), _usd(rates["output"]), why)])
    return row


# --------------------------------------------------------------------------- repricing

def _sum_back(conn, table, id_col, ids, old):
    """``<table>.cost_usd`` = the sum of its turns, for rows whose cost was that sum before the reprice."""
    for i in ids:
        try:
            row = conn.execute("SELECT cost_usd FROM %s WHERE %s = ?" % (table, id_col), (i,)).fetchone()
        except Exception:
            return
        if row is None or row[0] is None or abs(float(row[0]) - old.get(i, -1.0)) > 1e-6:
            continue
        new = conn.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM turns WHERE %s = ?" % (
            "session_id" if table == "sessions" else "run_id"), (i,)).fetchone()[0]
        conn.execute("UPDATE %s SET cost_usd = ? WHERE %s = ?" % (table, id_col), (new, i))


def reprice(conn, model):
    """Reprice every turn of ``model`` at the current table; sessions and agent runs whose cost was the sum of
    their turns follow. Returns ``(turns, usd_before, usd_after)``."""
    rows = conn.execute("SELECT msg_id, session_id, run_id, ts, input, cache_write_5m, cache_write_1h, cache_write,"
                        " cache_read, output, cost_usd, ttl_assumed FROM turns WHERE model = ?", (model,)).fetchall()
    if not rows:
        return 0, 0.0, 0.0
    sids = sorted({r["session_id"] for r in rows if r["session_id"]})
    rids = sorted({r["run_id"] for r in rows if r["run_id"]})
    old_s = {i: conn.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM turns WHERE session_id = ?", (i,)).fetchone()[0]
             for i in sids}
    old_r = {i: conn.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM turns WHERE run_id = ?", (i,)).fetchone()[0]
             for i in rids}
    before = after = 0.0
    for r in rows:
        w5, w1, cw = r["cache_write_5m"] or 0, r["cache_write_1h"] or 0, r["cache_write"] or 0
        usage = {"input_tokens": r["input"] or 0, "cache_read_input_tokens": r["cache_read"] or 0,
                 "output_tokens": r["output"] or 0, "cache_creation_input_tokens": cw}
        if w5 or w1:
            usage["cache_creation"] = {"ephemeral_5m_input_tokens": w5, "ephemeral_1h_input_tokens": w1}
        ttl = r["ttl_assumed"] if r["ttl_assumed"] in ("5m", "1h") else "1h"
        cost = prices.cost_of(usage, model, ttl_default=ttl, at=r["ts"])[0]
        before += float(r["cost_usd"] or 0)
        after += cost
        conn.execute("UPDATE turns SET cost_usd = ? WHERE msg_id = ?", (cost, r["msg_id"]))
    _sum_back(conn, "sessions", "session_id", sids, old_s)
    _sum_back(conn, "agent_runs", "run_id", rids, old_r)
    return len(rows), before, after


# --------------------------------------------------------------------------- the check

def seen_models(conn, days=SEEN_DAYS):
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
    try:
        # 3.39.0: a gateway's other models are tokens only, never priced (pa/limits.py GATEWAY)
        rows = conn.execute("SELECT DISTINCT model FROM turns WHERE ts >= ? AND model IS NOT NULL AND model != ''"
                            " AND COALESCE(account, '') NOT LIKE 'gateway:%'", (since,)).fetchall()
    except Exception:
        return []
    return sorted({r[0] for r in rows if r[0] and r[0] != "<synthetic>"})


def findings(conn, cross_check=True):
    """``[{model, issue}]``: the models seen lately whose price has an issue (:func:`pa.prices.issue`), and the
    Claude models whose cost differs from Claude Code's own by more than ``TOLERANCE_PCT``."""
    out = []
    for model in seen_models(conn):
        why = prices.issue(model)
        # a model priced by prompt length bills each request at its tier: a session's pooled tokens cannot be
        # compared with Claude Code's total (Haiku 5.5 read -78% that way), so it skips the cross-check
        if not why and cross_check and prices.own_key(model) and not prices.prompt_tier(model):
            delta, _cs = claude_delta(conn, model)
            if delta is not None and abs(delta) > TOLERANCE_PCT:
                why = "Claude Code's own cost differs by %+.1f%%" % delta
        if why:
            out.append({"model": model, "issue": why})
    return out


def check(conn, learn=True, page=None, state=None):
    """Run the check; with ``learn``, look each finding up (once a day per model) and apply what is found.

    Returns ``(findings, lines)``: the lines are the notice for the developer. ``page`` is the pricing page's text
    (fetched once, lazily, when None); ``state`` the check's state dict (updated in place)."""
    state = state if isinstance(state, dict) else {}
    tried = state.setdefault("tried", {})
    found = findings(conn)
    lines = []
    for f in found:
        model = f["model"]
        if not learn or tried.get(model) == _today():
            continue
        tried[model] = _today()
        if not prices.own_key(model):
            f["why_not"] = "an external model: priced by tools/pa_ext.py at setup and at its first run"
            continue
        if page is None:
            try:
                page = fetch_page()
            except Exception as exc:
                f["why_not"] = "the pricing page did not load: %s" % str(exc)[:80]
                page = ""
                continue
        row, why_not = anthropic_row(model, page)
        if row is None:
            f["why_not"] = why_not
            lines.append("PA3: %s has no price of its own (%s) and %s; its costs read as %s until a release adds it."
                         % (model, f["issue"], why_not, _as_priced(model)))
            continue
        old = prices.price_for(model)
        if old and all(abs(float(old[k]) - float(row[k])) < 1e-9 for k in prices._RATE_KEYS) \
                and prices.model_key(model) == row["model_key"]:
            f["why_not"] = "the pricing page matches the table; Claude Code's cost record differs for another reason"
            continue
        rec = save_row(row, "pricing page %s" % _today())
        delta, _cs = claude_delta(conn, model)
        if delta is not None and abs(delta) > TOLERANCE_PCT:      # still off at the page's prices: do not keep it
            _drop_row(rec)
            f["why_not"] = "the pricing page's prices miss Claude Code's own cost by %+.1f%%" % delta
            lines.append("PA3: %s's price could not be confirmed (%s); its costs read as %s." % (
                model, f["why_not"], _as_priced(model)))
            continue
        n, before, after = reprice(conn, model)
        f["learned"] = rec
        lines.append("PA3: priced %s from Anthropic's pricing page ($%s in / $%s out per million tokens; was %s); "
                     "%d turns repriced ($%.2f to $%.2f)." % (model, _usd(row["input"]), _usd(row["output"]),
                                                               f["issue"], n, before, after))
    return found, lines


def _drop_row(rec):
    from . import fsutil

    def fn(data):
        data = data if isinstance(data, dict) else {}
        data["rows"] = [r for r in (data.get("rows") or []) if r != rec]
        return data
    fsutil.locked_update(prices.learned_path(), fn, default={})
    prices._LEARNED["checked"] = 0.0


def _as_priced(model):
    key = prices.model_key(model)
    return "the %s row" % key if key else "$0"


def _usd(v):
    v = float(v)
    return "%.2f" % v if abs(round(v, 2) - v) < 1e-9 else ("%.3f" % v).rstrip("0")


# --------------------------------------------------------------------------- notices and the daily run

def _notice(lines):
    lines = [str(x) for x in lines if x]
    if not lines:
        return
    from . import fsutil
    path = _notice_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fsutil.locked_update(path, lambda d: (d if isinstance(d, list) else []) + lines, default=[])


def pop_notice():
    """The pending notice lines (oldest first), deleting the file; ``[]`` when none."""
    path = _notice_path()
    lines = _read_json(path, [])
    try:
        os.remove(path)
    except OSError:
        pass
    return [str(x) for x in lines if x] if isinstance(lines, list) else []


def due(now=None):
    state = _read_json(_state_path(), {})
    at = state.get("at") if isinstance(state, dict) else None
    return not isinstance(at, (int, float)) or (now or time.time()) - at >= DAY_S


def _take_lock(lock):
    os.makedirs(os.path.dirname(lock), exist_ok=True)
    for _attempt in (0, 1):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                stale = time.time() - os.path.getmtime(lock) > _LOCK_STALE_S
            except OSError:
                stale = True
            if not stale:
                return False
            try:
                os.remove(lock)
            except OSError:
                return False
            continue
        except OSError:
            return False
        os.close(fd)
        return True
    return False


def request(cfg=None):
    """Spawn one detached ``python -m pa.price_learn`` once a day (single flight); True when spawned."""
    try:
        if os.environ.get("PA_LEDGER_OFF") or os.environ.get("PA_HOOKS_OFF") or not due():
            return False
        lock = _lock_path()
        if not _take_lock(lock):
            return False
        from . import notify
        pkg = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cmd = [sys.executable, "-s", "-P", "-X", "utf8", "-m", "pa.price_learn"]
        if notify.spawn_detached(cmd, {"PYTHONPATH": pkg}):
            return True
        os.remove(lock)
    except Exception as exc:
        try:
            from . import log
            log.log("prices_check_request_failed", exc=type(exc).__name__, msg=str(exc)[:200])
        except Exception:
            pass
    return False


def main(argv=None):
    """``python -m pa.price_learn``: the daily check, learning what it can; prints nothing, releases the lock."""
    from . import db, fsutil   # noqa: F401 (db.close)
    try:
        state = _read_json(_state_path(), {})
        state = state if isinstance(state, dict) else {}
        from . import ledger_cli
        conn = ledger_cli.open_db()
        try:
            found, lines = check(conn, learn=True, state=state)
            conn.commit()
        finally:
            db.close(conn)
        state["at"] = time.time()
        state["findings"] = [{k: v for k, v in f.items() if k != "learned"} for f in found]
        fsutil.atomic_write_json(_state_path(), state)
        _notice(lines)
    except Exception as exc:
        try:
            from . import log
            log.log("prices_check_failed", exc=type(exc).__name__, msg=str(exc)[:200])
        except Exception:
            pass
    finally:
        try:
            os.remove(_lock_path())
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
