"""Measured retriever savings (design doc E.1, spec 3.9.2 / 3.9.5).

Public:
    SAVINGS_VERSION
    KEPT_OUT_MODES
    kept_out_tokens(turns, result_tokens_est, own_output_est, answer_tokens, mode)
                                            -> (R, detail)
    retrieval_row(...)                      -> a ``retrievals`` row dict
    rebook_answers(conn, since=None, limit=None)      -> (rows, session ids)
    price_read(model, at=None)              -> $/MTok cache-read price (0.0 if unknown)
    measured_saved(conn, expert_run_id, until=None)   -> dict
    live_saved(agent_entry, price_read)     -> float          (running.json shape)
    window_saved_measured(conn, account, t0, t1, by_family=False, project=None)  -> float | dict
    headline_ratio(cost_saved_measured, cost_used)    -> float | None

Definitions (spec 3.9.2, vanilla-net-v3, 3.5 T9): the carrier is a 1h main
session.  For each non-void kept-out row of a session, the first session turn
(any run) after the row's return charges R × write_1h; every later turn charges
R × read, except when the gap between consecutive session turns exceeds
``savings.vanilla_ttl_s`` (default 3600 s) the carried mass is rewritten at
write_1h.  The vanilla window is a plain ``savings.window_tokens`` (1M, every
model) that cycles (T30): carried mass accumulates across turns; on a turn
where ctx + carried + first > window the carried rows are dropped for good
and the carry restarts at 0; first writes credit min(first, window − ctx),
carried rows their full mass.  Net = gross − seed carry,
where the seed carry for a subagent run is Σ_turns min(1, seed_ctx/ctx) ×
cost_usd.  Rule C (task-boundary rewrites, 3.2 T11) is retired: the
comparison is now vanilla, not PA2.

Modeled (architecture) savings live in ``pa/replay.py``: a rolling virtual
single context per account across sessions, paying reads, writes and cold
rewrites at each request's model, in the same plain window that cycles to 0
when a turn would overflow it (T30).  Nothing in this module ever adds a
measured figure to a modeled one (D39).
"""

from . import prices

SAVINGS_VERSION = "vanilla-net-v4"  # was "vanilla-net-v3"
KEPT_OUT_MODES = ("results_share", "all_growth", "results_est")


# --------------------------------------------------------------------------- helpers

def _field(row, name, default=None):
    """Read ``name`` from a dict, a ``sqlite3.Row`` or an object."""
    if row is None:
        return default
    val = default
    if isinstance(row, dict):
        val = row.get(name, default)
    else:
        try:
            val = row[name]
        except (TypeError, KeyError, IndexError):
            val = getattr(row, name, default)
    return default if val is None else val


def _int(val, default=0):
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def price_read(model, at=None):
    """Cache-read price ($/MTok) of ``model``; 0.0 when the model is unknown."""
    row = prices.price_for(model, at)
    return float(row["read"]) if row else 0.0


def price_write(model, at=None):
    """5-minute cache-write price ($/MTok) of ``model``; 0.0 when the model is unknown."""
    row = prices.price_for(model, at)
    return float(row["write_5m"]) if row else 0.0


def price_input(model, at=None):
    """Uncached input price ($/MTok) of ``model``: what a cold read costs; 0.0 when unknown."""
    row = prices.price_for(model, at)
    return float(row["input"]) if row else 0.0


def price_output(model, at=None):
    """Output price ($/MTok) of ``model``; 0.0 when the model is unknown."""
    row = prices.price_for(model, at)
    return float(row["output"]) if row else 0.0


def _prices3(model):
    return price_input(model), price_read(model), price_write(model)


def _ttl_seconds(ttl):
    t = str(ttl or "5m").strip().lower()
    return 3600 if t in ("1h", "60m", "3600") else 300


def _epoch(ts):
    """ISO ``YYYY-MM-DDTHH:MM:SS[.fff]Z`` -> seconds since the epoch (None when unparsable)."""
    text = str(ts or "").strip()
    if len(text) < 19:
        return None
    try:
        import calendar
        import time as _time

        return calendar.timegm(_time.strptime(text[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, OverflowError):
        return None


def _same_model(a, b):
    return prices.model_key(a) == prices.model_key(b)


def _model_window(model):
    """Context window size in tokens from the price table's ``window`` column.
    ``'1m'`` → 1 000 000; ``None`` → 200 000; unknown model → ``_cfg_window_tokens()``."""
    p = prices.price_for(model)
    if not p:
        return _cfg_window_tokens()
    return 1000000 if p.get("window") == "1m" else 200000


def _cfg_vanilla_ttl_s():
    """``savings.vanilla_ttl_s`` from config, default 3600."""
    try:
        from . import config as _cfg
        return int(_cfg.get(_cfg.load(), "savings.vanilla_ttl_s", 3600))
    except Exception:
        return 3600


def _cfg_window_tokens():
    """``savings.window_tokens`` from config, default 1 000 000."""
    try:
        from . import config as _cfg
        return int(_cfg.get(_cfg.load(), "savings.window_tokens", 1000000))
    except Exception:
        return 1000000


def _kept_out_with_parent(conn, session_id):
    """Every non-void kept-out row of a session with its ``parent_run_id``,
    oldest first: ``[(run_id, returned_at, kept, parent_run_id)]``."""
    try:
        rows = conn.execute(
            "SELECT r.run_id, r.returned_at, r.kept_out_tokens, r.parent_run_id"
            " FROM retrievals r"
            " LEFT JOIN agent_runs a ON a.run_id = r.run_id"
            " LEFT JOIN agent_runs p ON p.run_id = r.parent_run_id"
            " WHERE COALESCE(a.session_id, p.session_id, r.parent_run_id)=?"
            " AND COALESCE(r.void, 0)=0 AND r.returned_at IS NOT NULL"
            " ORDER BY r.returned_at", (session_id,)).fetchall()
    except Exception:
        return []
    base = [(_field(r, "run_id"), _field(r, "returned_at"),
             _int(_field(r, "kept_out_tokens", 0)), _field(r, "parent_run_id"))
            for r in rows]
    # Merge tool-call carry rows (vanilla-net-v4)
    tc = _tool_calls_carry_rows(conn, session_id)
    if tc:
        base.extend(tc)
        base.sort(key=lambda x: str(x[1] or ""))
    return base


def _tool_calls_carry_rows(conn, session_id):
    """Tool-call carry rows for a session, shaped like ``_kept_out_with_parent``.

    Walks the session's ``tool_calls`` in ts order, computing ``credit.carry_tokens``
    for each.  ``read_paths`` is every path from the session's ``kind='read'`` rows
    (session-wide guard at recalc); ``seen_paths`` grows as rows are visited.
    Rows whose carry is 0 are omitted.  ``credit.carry_tokens`` returns the tokens of
    one row, not to be confused with the ``carry_token_turns`` detail key below
    (:func:`measured_saved`), which sums carried mass across the walk's turns.

    Returns ``[(call_id, ts, carry_tokens, run_id)]``.
    """
    from . import credit as _credit
    try:
        from . import config as _cfg
        cfg = _cfg.load()
    except Exception:
        cfg = {}
    # Gather session-wide read_paths (kind='read')
    read_paths = set()
    try:
        rrows = conn.execute(
            "SELECT path FROM tool_calls WHERE session_id=?"
            " AND kind IN ('read', 'outline-read')"
            " AND path IS NOT NULL AND path != ''",
            (session_id,)).fetchall()
        for r in rrows:
            p = r[0] if not isinstance(r, dict) else r.get("path", "")
            if p:
                read_paths.add(p)
    except Exception:
        pass
    # Walk non-read tool_calls in ts order
    try:
        rows = conn.execute(
            "SELECT id, run_id, ts, kind, path, file_tokens, emission_tokens,"
            " result_tokens, kept_tokens, model FROM tool_calls"
            " WHERE session_id=? AND kind != 'read'"
            " ORDER BY ts, kind = 'outline-read'",
            (session_id,)).fetchall()
    except Exception:
        return []
    seen_paths = set()
    outline_em = {}                                        # (run_id, path) -> the outline row's emission
    out = []
    for r in rows:
        row_dict = {
            "kind": r[3] if not isinstance(r, dict) else r.get("kind", ""),
            "path": r[4] if not isinstance(r, dict) else r.get("path", ""),
            "file_tokens": r[5] if not isinstance(r, dict) else r.get("file_tokens", 0),
            "result_tokens": r[7] if not isinstance(r, dict) else r.get("result_tokens", 0),
            "kept_tokens": r[8] if not isinstance(r, dict) else r.get("kept_tokens", 0),
        }
        _key = (r[1] if not isinstance(r, dict) else r.get("run_id", ""), row_dict["path"])
        if row_dict["kind"] == "outline":
            outline_em[_key] = _int(r[6] if not isinstance(r, dict) else r.get("emission_tokens", 0))
        elif row_dict["kind"] == "outline-read":
            row_dict["outline_emission_tokens"] = outline_em.get(_key, 0)
        carry = _credit.carry_tokens(row_dict, seen_paths, read_paths, cfg)
        if carry > 0:
            call_id = r[0] if not isinstance(r, dict) else r.get("id", "")
            run_id = r[1] if not isinstance(r, dict) else r.get("run_id", "")
            ts = r[2] if not isinstance(r, dict) else r.get("ts", "")
            out.append((call_id, ts, carry, run_id))
    return out


def _session_all_api_turns(conn, session_id, until=None):
    """All api turns of the session across all runs, oldest first."""
    sql = ("SELECT ts, model, ctx, run_id, cost_usd, account"
           " FROM turns WHERE session_id=? AND kind='api' AND ts IS NOT NULL")
    args = [session_id]
    if until:
        sql += " AND ts <= ?"
        args.append(until)
    sql += " ORDER BY ts"
    try:
        return conn.execute(sql, args).fetchall()
    except Exception:
        return []


def _seed_carry_run(conn, run_id, session_id):
    """Seed carry for one subagent run: ``Σ_turns min(1, seed_ctx/ctx) × cost_usd``."""
    if run_id == session_id:
        return 0.0
    try:
        r = conn.execute("SELECT seed_ctx FROM agent_runs WHERE run_id=?",
                         (run_id,)).fetchone()
    except Exception:
        return 0.0
    seed = _int(_field(r, "seed_ctx"))
    if seed <= 0:
        return 0.0
    try:
        turns = conn.execute(
            "SELECT ctx, cost_usd FROM turns WHERE run_id=? AND kind='api'",
            (run_id,)).fetchall()
    except Exception:
        return 0.0
    carry = 0.0
    for t in turns:
        ctx = _int(_field(t, "ctx"))
        cost = float(_field(t, "cost_usd") or 0)
        if ctx > 0:
            carry += min(1.0, seed / ctx) * cost
    return carry


def _all_seed_carries(conn, session_id):
    """Seed carry per subagent run: ``{run_id: usd}``."""
    try:
        runs = conn.execute(
            "SELECT run_id, seed_ctx FROM agent_runs"
            " WHERE session_id=? AND run_id!=?",
            (session_id, session_id)).fetchall()
    except Exception:
        return {}
    result = {}
    for r in runs:
        seed = _int(_field(r, "seed_ctx"))
        if seed <= 0:
            continue
        rid = _field(r, "run_id")
        try:
            turns = conn.execute(
                "SELECT ctx, cost_usd FROM turns WHERE run_id=? AND kind='api'",
                (rid,)).fetchall()
        except Exception:
            continue
        carry = 0.0
        for t in turns:
            ctx = _int(_field(t, "ctx"))
            cost = float(_field(t, "cost_usd") or 0)
            if ctx > 0:
                carry += min(1.0, seed / ctx) * cost
        if carry > 0:
            result[rid] = carry
    return result


def _seed_carry_by_account(conn, run_id, session_id):
    """Per-account seed carry: ``{account: usd}`` (T9)."""
    if run_id == session_id:
        return {}
    try:
        r = conn.execute("SELECT seed_ctx FROM agent_runs WHERE run_id=?",
                         (run_id,)).fetchone()
    except Exception:
        return {}
    seed = _int(_field(r, "seed_ctx"))
    if seed <= 0:
        return {}
    try:
        turns = conn.execute(
            "SELECT ctx, cost_usd, account FROM turns WHERE run_id=? AND kind='api'",
            (run_id,)).fetchall()
    except Exception:
        return {}
    by_acct = {}
    for t in turns:
        ctx = _int(_field(t, "ctx"))
        cost = float(_field(t, "cost_usd") or 0)
        acct = _field(t, "account")
        if ctx > 0 and acct is not None:
            by_acct[acct] = by_acct.get(acct, 0.0) + min(1.0, seed / ctx) * cost
    return by_acct


def _account_timeline(conn, run_id):
    """``[(ts, account)]`` for a run's api turns, oldest first (T9)."""
    try:
        rows = conn.execute(
            "SELECT ts, account FROM turns WHERE run_id=? AND kind='api'"
            " AND ts IS NOT NULL ORDER BY ts",
            (run_id,)).fetchall()
        return [(r[0] if not isinstance(r, dict) else r.get("ts"),
                 r[1] if not isinstance(r, dict) else r.get("account"))
                for r in rows]
    except Exception:
        return []


def _vanilla_walk(rows, turns, vtl_s, fallback_model=None, t0=None, t1=None, window=None,
                  on_credit=None, group=None):
    """Core vanilla-net-v4 session walk: a plain *window* (1M) that cycles.

    *rows* is ``[(krid, ret_at, kept, parent_run_id)]`` in ``ret_at`` order.
    *turns* is a sequence of rows with ts, model, ctx, account, in ts order.
    *window* is ``savings.window_tokens`` (default 1 000 000) for every model.

    Carried mass accumulates across turns.  On a turn where
    ``ctx + carried_mass + first_mass > window`` the carried rows are dropped
    (never credited nor re-written again) and the carry restarts at 0; then
    first writes credit ``min(first_mass, max(0, window - ctx))`` at write_1h
    and carried rows credit their full mass at read (write_1h when cold).

    3.37.5 (GitHub #34): one pass over the turns.  A turn's rate is the same for every carried row, so a row's
    credits are ``kept`` times what the running sum of rates grew by while it was carried; before, every turn
    visited every row, and a session of 56,000 turns took longer than a hook may run.

    ``on_credit(ts, account, group, usd)``: once per turn and ``group(parent_run_id)``, the sum of that group's
    credits on the turn (3.33.1: the savings tally records them).

    Walks all turns for state; credits only turns in ``[t0, t1)`` when given.
    Returns ``(per_row, gross, by_account)`` where per_row maps krid → dict
    with usd, R, N, n_cold, first_write_ttl, parent_run_id, by_account;
    ``by_account`` is ``{account: usd}`` of the gross split by each turn's
    account (T9).
    """
    window = int(window or 1000000)  # T30: plain 1M cycle; was 1M or 200k per the price table
    prev_epoch = None
    gross = 0.0
    by_account = {}
    rates = {}               # model -> (write_1h, read) per token, None without a price
    grown = {}               # account -> the sum of the carried rates credited so far
    n_carry = n_cold = 0     # credited turns with a carry, and the cold ones among them
    next_row = 0             # every row before this one has returned
    carried = []             # (row, its first write's (usd, account) or None, grown, n_carry, n_cold as it joined)
    mass = 0                 # the carry's tokens
    group_mass = {}          # the same per group (with on_credit)
    done = {}                # row -> (usd, N, n_cold, by_account)

    def drop():
        """The carry's rows with what they were credited."""
        for idx, first, since, n0, c0 in carried:
            kept = rows[idx][2]
            ba = {}
            for acct, total in grown.items():
                usd = kept * (total - since.get(acct, 0.0))
                if usd:
                    ba[acct] = usd
            if first is not None:
                ba[first[1]] = ba.get(first[1], 0.0) + first[0]
            done[idx] = (sum(ba.values()), n_carry - n0 + (1 if first is not None else 0), n_cold - c0, ba)

    for t in turns:
        ts = _field(t, "ts")
        m = _field(t, "model") or fallback_model
        ctx = _int(_field(t, "ctx"))
        account = _field(t, "account")
        e = _epoch(ts)

        cold = (prev_epoch is not None and e is not None
                and (e - prev_epoch) > vtl_s)
        if e is not None:
            prev_epoch = e

        # Rows returned since the last turn: their first write is on this one
        first_rows = []
        first_mass = 0
        while ts and next_row < len(rows):
            ret_at = rows[next_row][1]
            if ret_at and not str(ret_at) < str(ts):
                break
            if ret_at:
                first_rows.append(next_row)
                first_mass += rows[next_row][2]
            next_row += 1

        # The window cycles: the carry is dropped when this turn would overflow it
        if ctx + mass + first_mass > window:
            drop()
            carried, mass, group_mass = [], 0, {}

        if m not in rates:
            p = prices.price_for(m)
            rates[m] = (float(p["write_1h"]) / 1e6, float(p["read"]) / 1e6) if p else None
        rate = rates[m]
        # Should this turn contribute credits?
        if (t0 and str(ts) < str(t0)) or (t1 and str(ts) >= str(t1)):
            rate = None

        turn_usd = 0.0
        credits = {}
        # Carried mass in full (the cycle above keeps it inside the window)
        if rate and mass > 0:
            r = rate[0] if cold else rate[1]
            grown[account] = grown.get(account, 0.0) + r
            n_carry += 1
            n_cold += 1 if cold else 0
            turn_usd += mass * r
            for g, gm in group_mass.items():
                credits[g] = credits.get(g, 0.0) + gm * r
        # First writes at write_1h: only the room left in the window this turn
        cr_first = min(first_mass, max(0, window - ctx))
        scale = cr_first / first_mass * rate[0] if rate and first_rows and cr_first > 0 else None
        if first_rows:
            since = dict(grown)
            for idx in first_rows:
                _krid, _ret, kept, parent = rows[idx]
                first = None if scale is None else (kept * scale, account)
                carried.append((idx, first, since, n_carry, n_cold))
                if on_credit is not None:
                    g = group(parent) if group is not None else parent
                    group_mass[g] = group_mass.get(g, 0) + kept
                    if first is not None:
                        credits[g] = credits.get(g, 0.0) + first[0]
                if first is not None:
                    turn_usd += first[0]
            mass += first_mass
        gross += turn_usd
        if turn_usd > 0 and account is not None:
            by_account[account] = by_account.get(account, 0.0) + turn_usd
        if on_credit is not None:
            for g, usd in credits.items():
                on_credit(ts, account, g, usd)

    drop()
    per_row = {}
    for idx in sorted(done):
        usd, n, cold_n, ba = done[idx]
        if n <= 0:
            continue
        krid, _ret, kept, parent = rows[idx]
        entry = per_row.setdefault(krid, {"usd": 0.0, "R": kept, "N": 0, "n_cold": 0, "first_write_ttl": "1h",
                                          "parent_run_id": parent, "by_account": {}})
        entry["usd"] += usd
        entry["N"] += n
        entry["n_cold"] += cold_n
        for acct, val in ba.items():
            if acct is not None:
                entry["by_account"][acct] = entry["by_account"].get(acct, 0.0) + val
    return per_row, gross, by_account


def session_walk(conn, session_id, until=None, fallback_model=None):
    """The session's walk as every run's figure needs it: ``{parent_run_id: [(krid, info)]}``."""
    per_row, _gross, _by_account = _vanilla_walk(
        _kept_out_with_parent(conn, session_id), _session_all_api_turns(conn, session_id, until),
        _cfg_vanilla_ttl_s(), fallback_model=fallback_model, window=_cfg_window_tokens())
    out = {}
    for krid, info in per_row.items():
        out.setdefault(info.get("parent_run_id"), []).append((krid, info))
    return out


def shared_walk(conn, session_id):
    """3.37.5: one :func:`session_walk` for all of a session's runs, or None when an api turn has no model: each run
    then stands in with its own (:func:`measured_saved` walks for itself)."""
    try:
        if conn.execute("SELECT 1 FROM turns WHERE session_id=? AND kind='api' AND COALESCE(model, '')='' LIMIT 1",
                        (session_id,)).fetchone():
            return None
    except Exception:
        return None
    return session_walk(conn, session_id)


def kept_out_usd(kept, n_after, p_read, p_write):
    """What ``kept`` tokens kept out of a parent cost it to avoid: the cache write of those tokens
    on the first request after the return (billed instead of an input read), then a cache read on
    every later request (3.1).  Retained for callers and tests; ``measured_saved`` uses per-turn
    TTL-aware pricing (ttl-cold-v2) instead of this flat formula."""
    kept = _int(kept)
    n_after = _int(n_after)
    if kept <= 0 or n_after <= 0:
        return 0.0
    return kept * (float(p_write or 0.0) + (n_after - 1) * float(p_read or 0.0)) / 1e6


# --------------------------------------------------------------------------- kept-out tokens

def kept_out_tokens(turns, result_tokens_est=0, own_output_est=0, answer_tokens=0,
                    mode="results_share"):
    """Tokens a retriever kept out of its parent's context (design doc E.1).

    ``turns`` is the retriever's own requests in order (anything with a ``ctx``
    key: dicts from :func:`pa.transcript.iter_requests`, ``turns`` rows, or a
    two-element ``[{"ctx": seed}, {"ctx": end}]`` stand-in).  ``seed_ctx`` is the
    ctx of the first request (system + tools + CLAUDE.md + brief) and
    ``ctx_at_end`` the ctx of the last -- both API-measured, so ``growth`` is
    tokenizer-exact.

    Modes::

        results_share  R = growth * result_est/(result_est+own_output_est) - answer   (default)
        all_growth     R = growth - answer
        results_est    R = result_tokens_est                     (chars/4; undercounts)

    ``R`` is clamped at 0.  Returns ``(R, detail)``; ``detail`` is JSON-shaped
    and is what ``retrievals``/``savings.measured_detail_json`` store.
    """
    rows = list(turns or [])
    seed = _int(_field(rows[0], "ctx", 0)) if rows else 0
    end = _int(_field(rows[-1], "ctx", 0)) if rows else 0
    growth = max(0, end - seed)
    r_est = max(0, _int(result_tokens_est))
    o_est = max(0, _int(own_output_est))
    answer = max(0, _int(answer_tokens))
    use = mode if mode in KEPT_OUT_MODES else "results_share"

    share = None
    if use == "results_est":
        raw = float(r_est)
    elif use == "all_growth":
        raw = float(growth - answer)
    else:
        denom = r_est + o_est
        share = (r_est / float(denom)) if denom > 0 else 0.0
        raw = growth * share - answer
    kept = int(max(0.0, raw))
    detail = {
        "mode": use, "seed_ctx": seed, "ctx_at_end": end, "growth_tokens": growth,
        "result_tokens_est": r_est, "own_output_est": o_est, "answer_tokens": answer,
        "results_share": share, "raw": raw, "kept_out_tokens": kept, "n_turns": len(rows),
    }
    return kept, detail


def retrieval_row(run_id, parent_run_id=None, agent_type=None, model=None, turns=None,
                  result_tokens_est=0, own_output_est=0, answer_tokens=0,
                  status="completed", mode="results_share",
                  spawned_at=None, returned_at=None):
    """Build a ``retrievals`` row (design doc B.1) for one retriever run.

    ``void`` is set when the run did not complete or returned nothing: R is kept
    for audit but such a retrieval contributes 0 to ``measured_saved``.
    """
    kept, detail = kept_out_tokens(turns, result_tokens_est, own_output_est,
                                   answer_tokens, mode)
    rows = list(turns or [])
    if spawned_at is None and rows:
        spawned_at = _field(rows[0], "ts_iso", None) or _field(rows[0], "ts", None)
    if returned_at is None and rows:
        returned_at = _field(rows[-1], "ts_iso", None) or _field(rows[-1], "ts", None)
    ok = str(status or "completed").lower() in ("completed", "ok", "end_turn", "success", "handoff")
    void = 0 if (ok and max(0, _int(answer_tokens)) > 0) else 1
    return {
        "run_id": run_id,
        "parent_run_id": parent_run_id,
        "agent_type": agent_type,
        "model": model,
        "spawned_at": spawned_at,
        "returned_at": returned_at,
        "seed_ctx": detail["seed_ctx"],
        "ctx_at_end": detail["ctx_at_end"],
        "growth_tokens": detail["growth_tokens"],
        "result_tokens_est": detail["result_tokens_est"],
        "own_output_est": detail["own_output_est"],
        "kept_out_tokens": kept,
        "kept_out_mode": detail["mode"],
        "answer_tokens": detail["answer_tokens"],
        "status": status,
        "void": void,
    }


_OK_STATUS = ("completed", "ok", "end_turn", "success", "handoff")


def rebook_answers(conn, since=None, limit=None):
    """Re-book void helper rows whose transcript shows an answer (3.30.8); ``(rows, sids)``.

    A row voided for returning nothing (no answer read, mode ``all_growth`` or
    ``results_share``) takes its answer from :func:`pa.transcript.returned_answer`: since CC
    2.1.285 a helper ends at its hand-back, which SubagentStop's message misses and a recalc
    took for an interruption.  A run still running or orphaned stays void, and an interrupted
    one unless it ended at its hand-back.  ``since``: rows returned at or after it (ISO);
    ``limit``: the newest rows only.  The caller rewrites the touched sessions' savings.
    """
    import os
    from . import transcript

    sql = ("SELECT r.run_id, r.seed_ctx, r.ctx_at_end, r.result_tokens_est, r.own_output_est,"
           " r.kept_out_mode, r.status, a.session_id, a.status AS run_status, a.transcript_path"
           " FROM retrievals r JOIN agent_runs a ON a.run_id = r.run_id"
           " WHERE COALESCE(r.void, 0)=1 AND COALESCE(r.answer_tokens, 0)=0"
           " AND r.kept_out_mode IN ('all_growth', 'results_share')"
           " AND COALESCE(a.status, '') NOT IN ('running', 'orphaned')")
    args = []
    if since:
        sql += " AND r.returned_at >= ?"
        args.append(since)
    sql += " ORDER BY r.returned_at DESC"
    if limit:
        sql += " LIMIT %d" % int(limit)
    n, sids = 0, set()
    for row in conn.execute(sql, args).fetchall():
        path = _field(row, "transcript_path")
        if not path or not os.path.exists(path):
            continue
        answer, handback = transcript.returned_answer(path)
        run_status = _field(row, "run_status")
        if answer <= 0 or (run_status == "interrupted" and not handback):
            continue
        kept, _detail = kept_out_tokens(
            [{"ctx": _int(_field(row, "seed_ctx"))}, {"ctx": _int(_field(row, "ctx_at_end"))}],
            _field(row, "result_tokens_est", 0), _field(row, "own_output_est", 0), answer,
            _field(row, "kept_out_mode"))
        status = _field(row, "status")
        conn.execute("UPDATE retrievals SET answer_tokens=?, kept_out_tokens=?, void=0, status=?"
                     " WHERE run_id=?", (answer, kept, status if status in _OK_STATUS else "completed",
                                         _field(row, "run_id")))
        if run_status == "interrupted":
            conn.execute("UPDATE agent_runs SET status='completed' WHERE run_id=?",
                         (_field(row, "run_id"),))
        n += 1
        sids.add(_field(row, "session_id"))
    return n, sids


# --------------------------------------------------------------------------- measured savings

def _count_turns_after(conn, run_id, after, until=None):
    """E's api requests with ``after < ts [<= until]`` (ISO strings compare)."""
    if not after:
        return 0
    sql = "SELECT COUNT(*) FROM turns WHERE run_id=? AND kind='api' AND ts IS NOT NULL AND ts > ?"
    args = [run_id, after]
    if until:
        sql += " AND ts <= ?"
        args.append(until)
    row = conn.execute(sql, args).fetchone()
    return int(row[0] or 0) if row else 0


def kept_out_rows(conn, session_id, exclude_run=None):
    """Every kept-out row of a session (the ``retrievals`` table: retrievers, experts, planners,
    critics, coders), oldest first, void rows dropped: ``[(run_id, returned_at, kept)]``."""
    try:
        rows = conn.execute(
            "SELECT r.run_id, r.returned_at, r.kept_out_tokens FROM retrievals r"
            " LEFT JOIN agent_runs a ON a.run_id = r.run_id"
            " LEFT JOIN agent_runs p ON p.run_id = r.parent_run_id"
            " WHERE COALESCE(a.session_id, p.session_id, r.parent_run_id)=?"
            " AND COALESCE(r.void, 0)=0 AND r.returned_at IS NOT NULL"
            " ORDER BY r.returned_at", (session_id,)).fetchall()
    except Exception:
        return []
    out = []
    for r in rows:
        rid = _field(r, "run_id")
        if exclude_run and rid == exclude_run:
            continue
        out.append((rid, _field(r, "returned_at"), _int(_field(r, "kept_out_tokens", 0))))
    return out


def prior_kept(conn, session_id, before, exclude_run=None):
    """Tokens the session's already-finished agents keep out of a run that starts at ``before``."""
    return sum(k for (_rid, ret_at, k) in kept_out_rows(conn, session_id, exclude_run)
               if ret_at and before and str(ret_at) < str(before))


def session_requests(conn, session_id):
    """The session's api requests in time order, any run: ``[(ts, run_id, model, account, cold)]``.

    ``cold`` says a single context would have had to read everything from scratch here: the
    first request, a gap longer than the request's cache TTL, or the next request after a
    task-level agent (expert, planner, critic, review, coder) returned to the main run (T11).
    A model switch alone is not cold (``_same_model`` stays for other callers)."""
    try:
        rows = conn.execute(
            "SELECT ts, run_id, model, account, ttl_assumed FROM turns"
            " WHERE session_id=? AND kind='api' AND ts IS NOT NULL ORDER BY ts",
            (session_id,)).fetchall()
    except Exception:
        return []
    # T11: task-level boundaries — a non-void return of an expert, planner, critic, review
    # or coder whose parent_run_id is the session id (the main run)
    boundaries = []
    try:
        brows = conn.execute(
            "SELECT r.returned_at FROM retrievals r"
            " JOIN agent_runs a ON a.run_id = r.run_id"
            " WHERE COALESCE(r.void, 0)=0 AND r.returned_at IS NOT NULL"
            " AND r.parent_run_id=?"
            " AND a.kind IN ('expert','planner','critic','review','coder')",
            (session_id,)).fetchall()
        boundaries = sorted(str(b[0]) for b in brows)
    except Exception:
        pass
    # precompute which request indices are cold due to a boundary: for each boundary,
    # the first request with ts > boundary is cold
    cold_boundary = set()
    if boundaries:
        req_ts = [str(_field(r, "ts")) for r in rows]
        bi = 0
        for b in boundaries:
            while bi < len(req_ts) and req_ts[bi] <= b:
                bi += 1
            if bi < len(req_ts):
                cold_boundary.add(bi)
    out, prev_ts = [], None
    for i, r in enumerate(rows):
        ts = _field(r, "ts")
        cold = True
        if prev_ts is not None:
            e1, e0 = _epoch(ts), _epoch(prev_ts)
            gap = (e1 - e0) if (e1 is not None and e0 is not None) else 0
            cold = gap > _ttl_seconds(_field(r, "ttl_assumed")) or i in cold_boundary
        out.append((ts, _field(r, "run_id"), _field(r, "model"), _field(r, "account"), cold))
        prev_ts = ts
    return out


def _credit(kept, cold, first_here, model, cache):
    """What one request avoided for ``kept`` tokens of one finished agent: the cache write when a
    single context would have carried them for the first time here, or again after a cold point
    (the write rate replaces the input rate, never adds to it); a cache read otherwise."""
    if model not in cache:
        cache[model] = _prices3(model)
    _p_in, p_read, p_write = cache[model]
    return kept * (p_write if (cold or first_here) else p_read) / 1e6


def _turn_write_info(turn, model):
    """Write rate ($/MTok) and TTL label for a turn from its observed cache columns.
    Returns ``(rate, ttl_label)``: ttl_label is ``'1h'``, ``'5m'``, or ``'input'``."""
    cw1h = _int(_field(turn, "cache_write_1h"))
    cw5m = _int(_field(turn, "cache_write_5m"))
    cw = _int(_field(turn, "cache_write"))
    p = prices.price_for(model)
    if not p:
        return 0.0, "input"
    if cw1h > 0:
        return float(p["write_1h"]), "1h"
    if cw5m > 0:
        return float(p["write_5m"]), "5m"
    if cw > 0:
        ttl = _field(turn, "ttl_assumed")
        if _ttl_seconds(ttl) >= 3600:
            return float(p["write_1h"]), "1h"
        return float(p["write_5m"]), "5m"
    return float(p["input"]), "input"


def _turn_rate(turn, is_first, model):
    """Per-turn savings rate ($/MTok) for ttl-cold-v2.
    Returns ``(rate, ttl_label)``: the TTL write price on the first turn after the
    return or on a turn with ``rewrite=1``, the read price otherwise, the input
    price when the turn cached nothing."""
    if is_first or _int(_field(turn, "rewrite")):
        return _turn_write_info(turn, model)
    return price_read(model), None


def _run_api_turns(conn, run_id, session_id, until=None):
    """API turns of *run_id* with cache/rewrite columns, oldest first.
    For main-thread parents (run_id == session_id), includes turns with NULL run_id."""
    cols = "ts, model, cache_write_1h, cache_write_5m, cache_write, ttl_assumed, rewrite"
    if run_id == session_id:
        sql = ("SELECT %s FROM turns WHERE kind='api' AND ts IS NOT NULL"
               " AND session_id=? AND (run_id=? OR run_id IS NULL)" % cols)
        args = [session_id, run_id]
    else:
        sql = ("SELECT %s FROM turns WHERE kind='api' AND ts IS NOT NULL"
               " AND run_id=?" % cols)
        args = [run_id]
    if until:
        sql += " AND ts <= ?"
        args.append(until)
    sql += " ORDER BY ts"
    try:
        return conn.execute(sql, args).fetchall()
    except Exception:
        return []


def _model_timeline(conn, run_id):
    """``[(ts, model)]`` for a run's api turns, oldest first (NULL-model fallback)."""
    try:
        rows = conn.execute(
            "SELECT ts, model FROM turns WHERE run_id=? AND kind='api'"
            " AND ts IS NOT NULL ORDER BY ts",
            (run_id,)).fetchall()
        return [(r[0] if not isinstance(r, dict) else r.get("ts"),
                 r[1] if not isinstance(r, dict) else r.get("model"))
                for r in rows]
    except Exception:
        return []


def _nearest_model(timeline, ts):
    """Model of the nearest api turn at or before ``ts``."""
    best = None
    for t_ts, t_model in timeline:
        if ts and t_ts and str(t_ts) <= str(ts):
            best = t_model
        elif ts and t_ts and str(t_ts) > str(ts):
            break
    return best


def _emission_for_run(conn, run_id):
    """Emission term for one run's tool_calls.

    Returns ``(calls, carry_tok, emission_tok, emission_usd, by_account)``
    where ``by_account`` is ``{account: usd}`` attributing each call's
    emission to the account of the nearest api turn at or before the call's
    ts (T9).

    ``emission_usd = Σ emission_tokens × price_output(model)``.
    When a row's ``model`` is NULL the model of the run's nearest api turn at
    or before the call's ``ts`` is used so already-written rows are priced.
    """
    try:
        rows = conn.execute(
            "SELECT emission_tokens, model, ts FROM tool_calls WHERE run_id=?"
            " AND COALESCE(kind, '') != 'outline'",       # an outline's print is not model output
            (run_id,)).fetchall()
    except Exception:
        return 0, 0, 0, 0.0, {}
    calls = len(rows)
    total_emission = 0
    total_carry = 0
    total_usd = 0.0
    by_account = {}
    timeline = None                                        # lazy: only built when needed
    acct_tl = None
    for r in rows:
        et = _int(r[0] if not isinstance(r, dict) else r.get("emission_tokens", 0))
        m = r[1] if not isinstance(r, dict) else r.get("model", "")
        ts = r[2] if not isinstance(r, dict) else r.get("ts", "")
        if not m:
            if timeline is None:
                timeline = _model_timeline(conn, run_id)
            m = _nearest_model(timeline, ts)
        total_emission += et
        usd_val = et * price_output(m) / 1e6
        total_usd += usd_val
        # attribute to the account of the nearest api turn (T9)
        if acct_tl is None:
            acct_tl = _account_timeline(conn, run_id)
        acct = _nearest_model(acct_tl, ts)  # reuse: finds nearest value at-or-before ts
        if acct is not None and usd_val > 0:
            by_account[acct] = by_account.get(acct, 0.0) + usd_val
    # carry from the walk is summed in measured_saved; here just totals for the detail
    return calls, total_carry, total_emission, total_usd, by_account


def _emission_items(conn, session_id, t0=None, t1=None):
    """Emission of a session's tool_calls in ``[t0, t1)``, one item per call: ``[(ts, account, usd, tokens)]``.

    ``account``: the run's nearest api turn at or before the call (T9), None when there is none or the call's usd
    is not positive (only positive emission is attributed to an account).  A NULL ``model`` takes the run's
    nearest api turn's model.  ``None`` when the query fails.
    """
    sql = ("SELECT emission_tokens, model, ts, run_id FROM tool_calls"
           " WHERE session_id=? AND ts IS NOT NULL"
           " AND COALESCE(kind, '') != 'outline'")
    args = [session_id]
    if t0:
        sql += " AND ts >= ?"
        args.append(t0)
    if t1:
        sql += " AND ts < ?"
        args.append(t1)
    try:
        rows = conn.execute(sql, args).fetchall()
    except Exception:
        return None
    out = []
    tl_cache = {}                                          # run_id -> timeline
    acct_tl_cache = {}
    for r in rows:
        et = _int(r[0] if not isinstance(r, dict) else r.get("emission_tokens", 0))
        m = r[1] if not isinstance(r, dict) else r.get("model", "")
        ts = r[2] if not isinstance(r, dict) else r.get("ts", "")
        rid = r[3] if not isinstance(r, dict) else r.get("run_id", "")
        if not m:
            if rid not in tl_cache:
                tl_cache[rid] = _model_timeline(conn, rid)
            m = _nearest_model(tl_cache[rid], ts)
        usd_val = et * price_output(m) / 1e6
        # attribute to the account of the nearest api turn (T9)
        if rid not in acct_tl_cache:
            acct_tl_cache[rid] = _account_timeline(conn, rid)
        acct = _nearest_model(acct_tl_cache[rid], ts)
        out.append((ts, acct if (acct is not None and usd_val > 0) else None, usd_val, et))
    return out


def _emission_for_window(conn, session_id, t0, t1):
    """Emission term for a session's tool_calls in ``[t0, t1)``.

    Returns ``(emission_tokens, emission_usd, by_account)`` where
    ``by_account`` is ``{account: usd}`` attributing each call's emission
    to the account of the nearest api turn (T9).
    When a row's ``model`` is NULL the session's nearest api turn is used.
    """
    items = _emission_items(conn, session_id, t0, t1)
    if items is None:
        return 0, 0.0, {}
    total_tok = 0
    total_usd = 0.0
    by_account = {}
    for _ts, acct, usd_val, et in items:
        total_tok += et
        total_usd += usd_val
        if acct is not None:
            by_account[acct] = by_account.get(acct, 0.0) + usd_val
    return total_tok, total_usd, by_account


def measured_saved(conn, run_id, until=None, model=None, walk=None):
    """Measured savings of one run (vanilla-net-v4, 3.5 T9 + 3.6 T3).

    Session-wide walk, one write per result per session.  For each non-void
    kept-out row, the first session turn (any run) after the row's return
    charges R × write_1h(model); every later turn charges R × read(model),
    except when the gap between consecutive session turns exceeds
    ``savings.vanilla_ttl_s`` (default 3600 s) the carried mass is rewritten
    at write_1h.  On each turn the credited mass is capped at
    room = window − ctx_turn.

    Attribution: each row's credits go to the run that spawned it (the row's
    ``parent_run_id``).  Net = gross − seed carry.

    ``model`` stands in for turns that carry none; ``until`` caps the turns
    at a timestamp.  ``walk`` (3.37.5): the session's :func:`shared_walk`, for a caller that books many runs.

    Returns ``{run_id, session_id, phase, model, price_read, price_write,
    price_input, gross_usd, seed_usd, saved_usd (net), n_retrievals, n_void,
    until, savings_version, per_retrieval:[{run_id, R, N, usd, void, n_cold,
    first_write_ttl, savings_version}]}``.
    """
    run = None
    try:
        run = conn.execute(
            "SELECT run_id, session_id, phase, kind, model_seen, model_pinned"
            " FROM agent_runs WHERE run_id=?", (run_id,)).fetchone()
    except Exception:
        run = None
    session_id = _field(run, "session_id") or run_id
    use_model = model or _field(run, "model_seen") or _field(run, "model_pinned")
    p_in, p_read, p_write = _prices3(use_model)

    if walk is None:
        walk = session_walk(conn, session_id, until, fallback_model=use_model)

    # Filter to rows parented to this run
    gross = 0.0
    ba_gross = {}
    per = {}
    for krid, info in walk.get(run_id, ()):
        gross += info["usd"]
        for acct, val in info.get("by_account", {}).items():
            ba_gross[acct] = ba_gross.get(acct, 0.0) + val
        per[krid] = {"run_id": krid, "R": info["R"], "N": info["N"],
                     "usd": info["usd"], "void": 0, "n_cold": info["n_cold"],
                     "first_write_ttl": "1h",
                     "savings_version": SAVINGS_VERSION}

    # Void rows parented to this run
    n_void = 0
    try:
        for r in conn.execute("SELECT run_id, kept_out_tokens FROM retrievals"
                              " WHERE parent_run_id=? AND COALESCE(void, 0)=1",
                              (run_id,)).fetchall():
            n_void += 1
            per[_field(r, "run_id")] = {
                "run_id": _field(r, "run_id"),
                "R": _int(_field(r, "kept_out_tokens", 0)),
                "N": 0, "usd": 0.0, "void": 1, "n_cold": 0,
                "first_write_ttl": None,
                "savings_version": SAVINGS_VERSION}
    except Exception:
        pass

    seed_usd = _seed_carry_run(conn, run_id, session_id)
    ba_seed = _seed_carry_by_account(conn, run_id, session_id)

    # Emission term: tool-call output tokens priced at the call's model (v4)
    e_calls, _e_carry, e_tokens, e_usd, ba_emission = _emission_for_run(conn, run_id)
    # Carry tokens attributed to this run through the walk
    carry_tok = sum(info["R"] for info in per.values())

    # Per-account net: gross - seed + emission, split by turn account (T9)
    ba_keys = set(list(ba_gross) + list(ba_seed) + list(ba_emission))
    by_account = {}
    for acct in ba_keys:
        val = (ba_gross.get(acct, 0.0)
               - ba_seed.get(acct, 0.0)
               + ba_emission.get(acct, 0.0))
        if abs(val) > 1e-12:
            by_account[acct] = round(val, 10)

    net = gross - seed_usd + e_usd
    per_list = list(per.values())
    return {
        "run_id": run_id,
        "session_id": session_id,
        "phase": _field(run, "phase"),
        "model": use_model,
        "price_read": p_read,
        "price_write": p_write,
        "price_input": p_in,
        "gross_usd": gross,
        "seed_usd": seed_usd,
        "saved_usd": net,
        "n_retrievals": len(per_list),
        "n_void": n_void,
        "until": until,
        "per_retrieval": per_list,
        "savings_version": SAVINGS_VERSION,
        "by_account": by_account,
        "credit": {
            "calls": e_calls,
            "carry_token_turns": carry_tok,
            "emission_tokens": e_tokens,
            "emission_usd": e_usd,
        },
    }


def live_saved(agent_entry, read_price, write_price=0.0, input_price=None):
    """Provisional savings of a running agent from ``running.json`` (B.2).

    Vanilla-net-v3: starts at minus the run's seed carry so far, then adds
    credits at the read price for each own retrieval (never a write — the
    locked figure uses the session-wide walk which charges write_1h on first
    writes, so locked ≥ provisional holds, D43).  When ``seed_carry_usd`` is
    absent from the entry, the seed is treated as 0.
    """
    entry = agent_entry if isinstance(agent_entry, dict) else {}
    seed_carry = float(entry.get("seed_carry_usd") or 0)
    total = -seed_carry
    rets = entry.get("retrievals")
    if isinstance(rets, dict):
        for item in rets.values():
            if not isinstance(item, dict) or item.get("void"):
                continue
            r = _int(item.get("R"))
            n = _int(item.get("n_after"))
            if r > 0 and n > 0:
                total += r * n * float(read_price or 0.0) / 1e6
    total += float(entry.get("emission_live_usd") or 0)
    return total


def _norm_project(path):
    """Normalize a session's ``project``/``cwd`` path the same way as
    ``pa.summary._project_key`` (T12); a separate three-line copy so this module
    never imports ``pa.summary`` at module scope."""
    text = str(path or "").strip()
    if not text:
        return None
    import os
    return os.path.normcase(os.path.normpath(text))


def _walk_turns(conn, session_id):
    """A session's api turns as the window walk reads them, oldest first; equal timestamps in ``msg_id`` order
    (3.33.1: a fixed order, so the savings tally and the reference walk see the same sequence)."""
    return conn.execute(
        "SELECT ts, model, ctx, run_id, cost_usd, account FROM turns"
        " WHERE session_id=? AND kind='api' AND ts IS NOT NULL"
        " ORDER BY ts, msg_id", (session_id,)).fetchall()


def _seed_items(conn, session_id):
    """Seed carry of a session's subagent runs, one item per api turn with a context: ``[(ts, account, usd)]``,
    ``usd = min(1, seed_ctx/ctx) × cost_usd``."""
    try:
        runs = conn.execute(
            "SELECT run_id, seed_ctx FROM agent_runs"
            " WHERE session_id=? AND run_id!=?",
            (session_id, session_id)).fetchall()
    except Exception:
        runs = []
    out = []
    for r in runs:
        seed = _int(_field(r, "seed_ctx"))
        if seed <= 0:
            continue
        rid = _field(r, "run_id")
        try:
            rturns = conn.execute(
                "SELECT ts, ctx, cost_usd, account FROM turns"
                " WHERE run_id=? AND kind='api' AND ts IS NOT NULL",
                (rid,)).fetchall()
        except Exception:
            continue
        for rt in rturns:
            ctx = _int(_field(rt, "ctx"))
            cost = float(_field(rt, "cost_usd") or 0)
            if ctx > 0:
                out.append((_field(rt, "ts"), _field(rt, "account"), min(1.0, seed / ctx) * cost))
    return out


def _parent_family(conn, parent_run_id):
    """The family a kept-out row's savings go to: its parent run's ``model_seen`` (``fit.family_of``), or
    ``unknown`` when the parent has no ``agent_runs`` row."""
    fam = "unknown"
    try:
        pr = conn.execute("SELECT model_seen FROM agent_runs WHERE run_id=?",
                          (parent_run_id,)).fetchone()
        if pr:
            from . import fit as _fit
            fam = _fit.family_of(_field(pr, "model_seen"))
    except Exception:
        pass
    return fam


def _family_spread(by_fam, total_gross, total_emission, total_seeds):
    """Seeds subtracted and emission added across ``by_fam`` in proportion to each family's gross."""
    net_base = total_gross + total_emission
    if total_seeds > 0 and net_base > 0:
        for fam in by_fam:
            by_fam[fam] -= total_seeds * by_fam[fam] / net_base
    if total_emission > 0 and total_gross > 0:
        for fam in list(by_fam):
            by_fam[fam] += total_emission * by_fam.get(fam, 0.0) / total_gross
    return by_fam


def window_saved_measured(conn, account, t0, t1, by_family=False, project=None,
                          detail=False, session=None, window=None):
    """Measured savings accrued in ``[t0, t1)`` (vanilla-net-v4, 3.5 T9 + 3.6 T3).

    Session-wide walk restricted to the window: one write per result per
    session, idle-gap rewrites only, window bound, seed carry.  Net is the
    default return (a float); ``detail=True`` returns ``{gross, seeds, net}``.
    ``session``: when given, only that session's turns and rows are walked.
    ``by_family=True`` returns ``{family: net_usd}``.
    ``project``: only sessions whose project normalizes to this key.
    ``window``: carry window in tokens; default ``savings.window_tokens`` (fix-10).

    3.33.1 (GitHub #19): answered from the savings tally (each session's credits recorded once per turn, see
    :func:`tally_sync`), the same numbers as :func:`_window_saved_reference` without walking every session per call;
    the reference still answers a non-default ``window``, a session whose credits went negative, and
    ``savings.tally: false``.
    """
    if not window or _int(window) == _cfg_window_tokens():
        view = _tally_view(conn)
        if view is not None:
            try:
                got = view.saved(account, t0, t1, by_family=by_family, project=project, detail=detail,
                                 session=session)
            except Exception:
                got = None
            if got is not None:
                return got
    return _window_saved_reference(conn, account, t0, t1, by_family=by_family, project=project,
                                   detail=detail, session=session, window=window)


def _window_saved_reference(conn, account, t0, t1, by_family=False, project=None,
                            detail=False, session=None, window=None):
    """:func:`window_saved_measured` by walking every session the account ever had (the reference: 3.33.1, GitHub
    #19, the savings tally is checked against it)."""
    try:
        sql = ("SELECT DISTINCT t.session_id, s.project, s.cwd FROM turns t "
               "LEFT JOIN sessions s ON s.session_id = t.session_id "
               "WHERE t.kind='api' AND t.session_id IS NOT NULL"
               + (" AND t.account=?" if account else ""))
        srows = conn.execute(sql, ([account] if account else [])).fetchall()
    except Exception:
        if detail:
            return {"gross": 0.0, "seeds": 0.0, "net": 0.0}
        return {} if by_family else 0.0

    if session:
        sids = [session]
    elif project:
        sids = [r[0] for r in srows if _norm_project(r[1] or r[2]) == project]
    else:
        sids = [r[0] for r in srows]

    vtl = _cfg_vanilla_ttl_s()
    win = window or _cfg_window_tokens()
    total_gross = 0.0
    total_seeds = 0.0
    total_emission = 0.0
    by_fam = {} if by_family else None

    for sid in sids:
        rows = _kept_out_with_parent(conn, sid)
        try:
            full = _walk_turns(conn, sid)
        except Exception:
            continue

        per_row, gross, ba_gross = _vanilla_walk(rows, full, vtl, t0=t0, t1=t1, window=win)
        # When account is specified, take only that account's share (T9)
        if account:
            total_gross += ba_gross.get(account, 0.0)
        else:
            total_gross += gross

        # Emission term for tool_calls in [t0, t1) (v4)
        _e_tok, e_usd, ba_emission = _emission_for_window(conn, sid, t0, t1)
        if account:
            total_emission += ba_emission.get(account, 0.0)
        else:
            total_emission += e_usd

        if by_family:
            # each row's USD goes to the family of the row's parent run's model; per account, only the share that
            # account's turns credited (3.33.1: a row with none of it counted all accounts' credit)
            for krid, info in per_row.items():
                fam = _parent_family(conn, info.get("parent_run_id"))
                row_usd = info.get("by_account", {}).get(account, 0.0) if account else info["usd"]
                by_fam[fam] = by_fam.get(fam, 0.0) + row_usd

        # Seed carry of turns in [t0, t1); when account is specified, only this account's turns (T9)
        for ts, acct, seed_val in _seed_items(conn, sid):
            if (t0 and str(ts) < str(t0)) or (t1 and str(ts) >= str(t1)):
                continue
            if account and acct != account:
                continue
            total_seeds += seed_val

    if by_family:
        return _family_spread(by_fam, total_gross, total_emission, total_seeds)
    net = total_gross + total_emission - total_seeds
    if detail:
        return {"gross": total_gross, "seeds": total_seeds,
                "emission": total_emission, "net": net}
    return net


# --------------------------------------------------------------------------- the savings tally (3.33.1)
#
# GitHub #19: window_saved_measured walked every session the account ever had, per call, and a summary pass made
# 288 calls: minutes of CPU per pass, growing every week.  Each session's credits are now recorded once per turn in
# ``tally_credits`` (the walk's own credits, seeds and emission, from the functions the reference uses) and a window
# is a sum over them.  The triggers in pa.db log every session whose inputs change in ``tally_dirty``; tally_sync
# re-walks those sessions in full.  A view walks in memory any session still dirty or stored under another stamp,
# so its answers equal the reference's; a ledger read from another machine is walked in memory the same way unless
# its stamp is ours.

TALLY_VERSION = "1"
_STAMP_CACHE = {}
_PASS = {"depth": 0, "views": {}}


def _tally_enabled():
    """``savings.tally`` (default on): off sends every call to the reference walk."""
    try:
        from . import config as _cfg
        return bool(_cfg.get(_cfg.load(), "savings.tally", True))
    except Exception:
        return True


def _spill_chars():
    try:
        from . import config as _cfg
        return int((_cfg.load().get("credit") or {}).get("spill_chars") or 20000)
    except Exception:
        return 20000


def tally_stamp():
    """What every stored credit depends on besides the ledger's rows: the walk's code (this module, pa.credit,
    pa.prices) and the settings it reads.  A new stamp re-walks every session once."""
    key = (_cfg_vanilla_ttl_s(), _cfg_window_tokens(), _spill_chars())
    hit = _STAMP_CACHE.get(key)
    if hit:
        return hit
    import hashlib

    from . import credit as _credit
    from . import fit as _fit

    h = hashlib.sha1(repr((TALLY_VERSION, SAVINGS_VERSION, prices.PRICES_VERSION, prices.all_rows(),   # 3.37.0: learned rows too
                           _fit.FAMILIES, key)).encode("utf-8"))
    for path in (__file__, _credit.__file__, prices.__file__):
        try:
            with open(path, "rb") as fh:
                h.update(fh.read().replace(b"\r\n", b"\n"))
        except OSError:
            h.update(path.encode("utf-8", "replace"))
    _STAMP_CACHE[key] = stamp = h.hexdigest()[:16]
    return stamp


def _session_tally(conn, session_id, vtl, win):
    """One session's credits, summed per turn: ``(events, ref_only)`` with events ``[(ts, account, kind, family,
    usd)]``, kind ``row`` (a kept-out row's credit; family = its parent run's), ``seed`` or ``emis``.  ``ref_only``:
    a credit went negative, where the reference's per-turn account gate and these sums could part."""
    rows = _kept_out_with_parent(conn, session_id)
    full = _walk_turns(conn, session_id)
    agg, fams = {}, {}

    def family(parent):
        fam = fams.get(parent)
        if fam is None:
            fam = fams[parent] = _parent_family(conn, parent)
        return fam

    def on_credit(ts, account, fam, usd):
        key = (str(ts), account, "row", fam)
        agg[key] = agg.get(key, 0.0) + usd

    _vanilla_walk(rows, full, vtl, window=win, on_credit=on_credit, group=family)
    for ts, acct, val in _seed_items(conn, session_id):
        key = (str(ts), acct, "seed", None)
        agg[key] = agg.get(key, 0.0) + val
    for ts, acct, usd, _tok in (_emission_items(conn, session_id) or []):
        key = (str(ts), acct, "emis", None)
        agg[key] = agg.get(key, 0.0) + usd
    return [k + (v,) for k, v in agg.items()], any(r[2] < 0 for r in rows)


class _TallyView(object):
    """One connection's tally for one pass: stored credits of the sessions that are current, the rest walked in
    memory once, on first use.  ``saved`` returns None when the reference must answer."""

    def __init__(self, conn, stamp):
        self.conn = conn
        self.vtl, self.win = _cfg_vanilla_ttl_s(), _cfg_window_tokens()
        self.clean, self.ref_only = {}, set()          # clean: sid -> sk
        self.mem, self._win, self._mem_win = {}, {}, {}
        self._proj = None
        try:
            from . import db as _db

            stored_ok = _db.get_meta(conn, "tally_stamp") == stamp
            dirty = set(r[0] for r in conn.execute("SELECT DISTINCT session_id FROM tally_dirty"))
            for r in conn.execute("SELECT sk, session_id, stamp, ref_only FROM tally_sessions"):
                if stored_ok and r[2] == stamp and r[1] not in dirty:
                    self.clean[r[1]] = r[0]
                    if r[3]:
                        self.ref_only.add(r[1])
        except Exception:                               # no tally tables (another machine's older ledger)
            self.clean = {}
        self.sid_of = dict((sk, sid) for sid, sk in self.clean.items())
        self.all_sids, self.by_account = set(), {}
        for r in conn.execute("SELECT DISTINCT session_id, account FROM turns "
                              "WHERE kind='api' AND session_id IS NOT NULL"):
            self.all_sids.add(r[0])
            if r[1]:
                self.by_account.setdefault(r[1], set()).add(r[0])

    def _projects(self):
        if self._proj is None:
            self._proj = dict((r[0], _norm_project(r[1] or r[2]))
                              for r in self.conn.execute("SELECT session_id, project, cwd FROM sessions"))
        return self._proj

    def _stored(self, t0, t1):
        """``{sid: [(kind, account, family, usd)]}`` of the clean sessions' credits in ``[t0, t1)``."""
        key = (str(t0) if t0 else "", str(t1) if t1 else "")
        hit = self._win.get(key)
        if hit is not None:
            return hit
        sql, args, where = "SELECT sk, kind, account, fam, SUM(usd) FROM tally_credits", [], []
        if key[0]:
            where.append("ts >= ?")
            args.append(key[0])
        if key[1]:
            where.append("ts < ?")
            args.append(key[1])
        if where:
            sql += " WHERE " + " AND ".join(where)
        out = {}
        if self.clean:
            for r in self.conn.execute(sql + " GROUP BY sk, kind, account, fam", args):
                sid = self.sid_of.get(r[0])
                if sid is not None:
                    out.setdefault(sid, []).append((r[1], r[2], r[3], r[4]))
        self._win[key] = out
        return out

    def _walked(self, sid, t0, t1):
        """A session the store cannot answer for, walked once per view, its credits in ``[t0, t1)``."""
        if sid not in self.mem:
            events, neg = _session_tally(self.conn, sid, self.vtl, self.win)
            self.mem[sid] = events
            if neg:
                self.ref_only.add(sid)
        key = (sid, str(t0) if t0 else "", str(t1) if t1 else "")
        hit = self._mem_win.get(key)
        if hit is None:
            agg = {}
            for ts, acct, kind, fam, usd in self.mem[sid]:
                if (key[1] and ts < key[1]) or (key[2] and ts >= key[2]):
                    continue
                k = (kind, acct, fam)
                agg[k] = agg.get(k, 0.0) + usd
            hit = self._mem_win[key] = [k + (v,) for k, v in agg.items()]
        return hit

    def saved(self, account, t0, t1, by_family=False, project=None, detail=False, session=None):
        if session:
            sids = (session,)
        else:
            sids = self.by_account.get(account, ()) if account else self.all_sids
            if project:
                proj = self._projects()
                sids = [s for s in sids if proj.get(s) == project]
        stored = self._stored(t0, t1)
        gross = seeds = emission = 0.0
        by_fam = {} if by_family else None
        for sid in sids:
            items = stored.get(sid, ()) if sid in self.clean else self._walked(sid, t0, t1)
            if sid in self.ref_only:
                return None
            for kind, acct, fam, usd in items:
                mine = (not account) or acct == account
                if kind == "row":
                    if mine:
                        gross += usd
                    if by_fam is not None:
                        by_fam[fam] = by_fam.get(fam, 0.0) + (usd if mine else 0.0)
                elif not mine:
                    continue
                elif kind == "seed":
                    seeds += usd
                else:
                    emission += usd
        if by_family:
            return _family_spread(by_fam, gross, emission, seeds)
        net = gross + emission - seeds
        if detail:
            return {"gross": gross, "seeds": seeds, "emission": emission, "net": net}
        return net


def _tally_view(conn):
    """The connection's view: one per connection for the whole :class:`tally_pass`, else one per call."""
    if not _tally_enabled():
        return None
    views = _PASS["views"] if _PASS["depth"] else None
    if views is not None and conn in views:
        return views[conn]
    try:
        view = _TallyView(conn, tally_stamp())
    except Exception:
        view = None
    if views is not None:
        views[conn] = view
    return view


class tally_pass(object):
    """``with savings.tally_pass(conn):`` brings ``conn``'s tally up to date once (:func:`tally_sync`), then serves
    every :func:`window_saved_measured` call inside from one view per connection, union readers included."""

    def __init__(self, conn, sync=True):
        self.conn, self.sync = conn, sync

    def __enter__(self):
        if self.sync and self.conn is not None and _tally_enabled():
            try:
                tally_sync(self.conn)
            except Exception as exc:
                from . import log as _log

                _log.log("savings_tally_sync_failed", error=("%s: %s" % (type(exc).__name__, exc))[:200])
        _PASS["depth"] += 1
        return self

    def __exit__(self, *exc):
        _PASS["depth"] -= 1
        if _PASS["depth"] <= 0:
            _PASS["depth"] = 0
            _PASS["views"].clear()
        return False


def tally_sync(conn, spot_check=True):
    """Re-walk every session logged in ``tally_dirty`` or stored under another stamp, each in its own short write;
    returns how many were written.  A busy write stops the sync: the rest stays dirty for the next pass and views
    walk it in memory meanwhile."""
    import sqlite3

    from . import db as _db

    if conn.in_transaction:
        return 0
    stamp = tally_stamp()
    if _db.get_meta(conn, "tally_stamp") != stamp:
        _tally_enqueue_all(conn, stamp)
    todo = dict((r[0], r[1]) for r in conn.execute(
        "SELECT session_id, MAX(seq) FROM tally_dirty GROUP BY session_id"))
    for r in conn.execute("SELECT session_id FROM tally_sessions WHERE stamp IS NOT ?", (stamp,)):
        todo.setdefault(r[0], 0)
    vtl, win = _cfg_vanilla_ttl_s(), _cfg_window_tokens()
    done, failed = 0, []
    for sid in sorted(todo, key=lambda s: str(s)):
        try:
            _tally_write_session(conn, sid, stamp, vtl, win)
        except sqlite3.OperationalError:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            break
        except Exception as exc:                       # this session stays dirty: views walk it in memory
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            failed.append((sid, "%s: %s" % (type(exc).__name__, exc)))
            continue
        done += 1
    if failed:
        from . import log as _log

        _log.log("savings_tally_walk_failed", sessions=len(failed), first=failed[0][0],
                 error=failed[0][1][:200])
    if spot_check:
        _tally_spot_check(conn, stamp, vtl, win)
    return done


def _tally_enqueue_all(conn, stamp):
    """A new stamp (or the first sync): every session with api turns or tool calls goes in the log, then the stamp."""
    from . import db as _db

    sids = set(r[0] for r in conn.execute(
        "SELECT DISTINCT session_id FROM turns WHERE kind='api' AND session_id IS NOT NULL"))
    sids.update(r[0] for r in conn.execute(
        "SELECT DISTINCT session_id FROM tool_calls WHERE session_id IS NOT NULL"))
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.executemany("INSERT INTO tally_dirty(session_id) VALUES (?)", [(s,) for s in sorted(sids)])
        _db.set_meta(conn, "tally_stamp", stamp)
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def _tally_write_session(conn, sid, stamp, vtl, win):
    """Walk ``sid`` in one read snapshot with the newest log entry it covers (M), then in one short write replace its
    credits and clear its entries up to M.  A walk that covered less than one already stored is dropped."""
    conn.execute("BEGIN")
    try:
        m = conn.execute("SELECT MAX(seq) FROM tally_dirty WHERE session_id=?", (sid,)).fetchone()[0] or 0
        events, neg = _session_tally(conn, sid, vtl, win)
    finally:
        conn.execute("COMMIT")
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute("SELECT sk, walked_seq, stamp FROM tally_sessions WHERE session_id=?",
                           (sid,)).fetchone()
        if row is None or (row[1] or 0) < m or row[2] != stamp:
            if row is None:
                sk = conn.execute("INSERT INTO tally_sessions(session_id) VALUES (?)", (sid,)).lastrowid
                seq = m
            else:
                sk, seq = row[0], max(row[1] or 0, m)
                conn.execute("DELETE FROM tally_credits WHERE sk=?", (sk,))
            conn.executemany("INSERT INTO tally_credits(sk, ts, account, kind, fam, usd) VALUES (?, ?, ?, ?, ?, ?)",
                             [(sk,) + e for e in events])
            conn.execute("UPDATE tally_sessions SET walked_seq=?, stamp=?, ref_only=? WHERE sk=?",
                         (seq, stamp, 1 if neg else 0, sk))
        conn.execute("DELETE FROM tally_dirty WHERE session_id=? AND seq<=?", (sid, m))
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def _tally_spot_check(conn, stamp, vtl, win, now=None):
    """Re-walk one stored session from the last week and one from any time and compare with what is stored; a
    difference is logged (``savings_tally_mismatch``) and the session goes back in the log, so the next sync
    rewrites it.  Each check reads one snapshot, and skips a session that is dirty in it."""
    import time as _time

    since = _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime((now or _time.time()) - 7 * 86400))
    picks = []
    try:
        for sql, args in (("SELECT sk FROM tally_credits WHERE ts >= ? ORDER BY RANDOM() LIMIT 1", (since,)),
                          ("SELECT sk FROM tally_sessions WHERE stamp = ? ORDER BY RANDOM() LIMIT 1", (stamp,))):
            r = conn.execute(sql, args).fetchone()
            if r is not None and r[0] not in picks:
                picks.append(r[0])
    except Exception:
        return []
    bad = []
    for sk in picks:
        conn.execute("BEGIN")
        try:
            row = conn.execute("SELECT session_id, stamp FROM tally_sessions WHERE sk=?", (sk,)).fetchone()
            if row is None or row[1] != stamp or conn.execute(
                    "SELECT 1 FROM tally_dirty WHERE session_id=? LIMIT 1", (row[0],)).fetchone():
                continue
            stored = dict(((r[0], r[1], r[2], r[3]), r[4]) for r in conn.execute(
                "SELECT ts, account, kind, fam, usd FROM tally_credits WHERE sk=?", (sk,)))
            events, _neg = _session_tally(conn, row[0], vtl, win)
        finally:
            conn.execute("COMMIT")
        fresh = dict((e[:4], e[4]) for e in events)
        worst = max([abs(stored.get(k, 0.0) - fresh.get(k, 0.0)) for k in set(stored) | set(fresh)] or [0.0])
        if worst > 1e-9 or set(stored) != set(fresh):
            bad.append(row[0])
            from . import log as _log

            _log.log("savings_tally_mismatch", session=row[0], diff=round(worst, 9),
                     keys=len(set(stored) ^ set(fresh)))
            try:
                conn.execute("INSERT INTO tally_dirty(session_id) VALUES (?)", (row[0],))
            except Exception:
                pass
    return bad


def detail_by_account(detail_json, session_account, measured_usd):
    """Extract ``{account: usd}`` from a savings row's per-turn attribution.

    Reads ``by_account`` from the parsed detail when present (T9); falls back
    to attributing the whole ``measured_usd`` to ``session_account``.
    Used by both ``pa.summary.accounts_block`` and ``pa.ledger_cli.cmd_report``
    (one shared helper, no second formula).
    """
    if detail_json:
        try:
            import json as _json
            detail = _json.loads(detail_json) if isinstance(detail_json, str) else detail_json
            if isinstance(detail.get("by_account"), dict):
                return dict(detail["by_account"])
        except (ValueError, TypeError):
            pass
    return {session_account or "(unknown)": float(measured_usd or 0.0)}


def headline_ratio(cost_saved_measured, cost_used):
    """``saved / used`` (spec 3.9.5); ``None`` when nothing was spent."""
    try:
        used = float(cost_used or 0.0)
        saved = float(cost_saved_measured or 0.0)
    except (TypeError, ValueError):
        return None
    if used <= 0.0:
        return None
    return saved / used
