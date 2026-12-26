"""The usage limits' rules (3.38.0, GitHub #33): a project's buffer, the room a new task needs, Anthropic Usage Credits, and a
used-up Fable limit.

``pa_ledger.py limits`` is asked by the mod (``rules``, before a task and near a limit) and by Claude (``show``, ``set``).
Read-only and fast unless ``--poll`` asks Anthropic again.

pa.json, per project, all optional:
    "usage_buffer": {"5h": 2, "7d": 2}      the last percent of each limit, kept for chat (the mod reads it: loop.ts usageRules)
    "anthropic_usage_credits": false        true: work goes on with the account's usage credits once the weekly limit is
                                            used up.  Amounts and refills are the account's own settings, never PA3's.
    "gateway_limits": false                 3.39.0 (GitHub #32): true when a gateway in front of Claude Code handles the usage
                                            limits: no buffer, no new task's room check, no Fable swap; a limit an agent
                                            really hits still stops its task.

What Anthropic says comes from the usage poll's cache (``usage_api.json``, 15 min): ``credits`` and the Fable limit's window.

Public:
    BUFFER, RESERVE         the default buffer; what a new task needs of the five-hour limit on top of it, per tier
    settings(pa)            ``{"buffer": {"five_hour", "seven_day"}, "credits": bool, "gateway": bool}``
    credits(now=None)       the poll's reading of the login's credits, or None (none, stale, another login's)
    refresh(min_age=60)     polls again when the reading is older; keeps to a 429's wait
    fable_spent(pa, now=None, poll=False)   until when (epoch) the login's Fable limit is used up with nothing paying, else None
                            (always None while a gateway handles the limits)
    refused_fable(now=None) files a request refused at the Fable limit, whatever the reading says
    PAID, paid_account(conn, row)   a request credits paid for is booked under ``credits:<login>``, as an external coder's is
                            under ``ext:<config>``: kept for good, and in no figure of the subscription (3.38.1)
    GATEWAY, APART, is_claude(model), booked_account(conn, row)   3.39.0: a reply naming a model that isn't Claude (a
                            gateway's) is booked under ``gateway:<login>``, the same way; APART, every such prefix
    session_gateway(conn, sid)  the tokens a session's replies under such models used, for the statusline's Gateway line
    book(conn, account, now=None)   files the spans in which credits pay (``events``, kept) and moves their requests there
    spent(conn)             what credits paid for, by month and project
    write_spent(conn, account, now=None)    ``credits.json``: the same since the limit was used up, for the statusline
    main(argv=None) -> int
"""

import calendar
import json
import os
import sys
import time

BUFFER = 2.0
RESERVE = {"pro": 10.0, "max5": 5.0, "max20": 2.0}      # developer 2026-12-24: one task is a bigger part of a smaller limit
WINDOWS = {"5h": "five_hour", "7d": "seven_day"}
FRESH_S = 1800                                          # two polls: pa/statusline.py's freshness rule
SPENT = "credits.json"
PAID = "credits:"
GATEWAY = "gateway:"                                    # 3.39.0 (GitHub #32): a reply a gateway gave under a model that isn't Claude
APART = ("ext:", PAID, GATEWAY)                         # booked apart and kept for good: in no figure of the subscription
CLAUDE_ALIASES = ("default", "best", "opus", "sonnet", "haiku", "fable", "opusplan")
SPAN = "credits_span"                                   # events: ts = the reading at 100%, detail {window, until}
REFUSED = "fable_refused.json"


def _ledger(name):
    from . import paths
    return os.path.join(paths.ledger_dir(), name)


def _read(path):
    from . import fsutil
    doc = fsutil.read_json(path, None)
    return doc if isinstance(doc, dict) else {}


def _num(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _login():
    """The login's email, or ""."""
    from . import accounts
    return str((accounts._claude_json_email() or {}).get("email") or "").lower()


def settings(pa):
    """The project's settings; a missing or unusable one is the default (loop.ts usageRules reads them the same way)."""
    pa = pa if isinstance(pa, dict) else {}
    raw, out = pa.get("usage_buffer"), {}
    for short, window in WINDOWS.items():
        n = _num(raw.get(short) if isinstance(raw, dict) else raw)
        out[window] = n if n is not None and 0 <= n <= 50 else BUFFER
    return {"buffer": out, "credits": pa.get("anthropic_usage_credits") is True, "gateway": pa.get("gateway_limits") is True}


def _cache(now):
    """The poll's cache when it is fresh and this login's, else {}."""
    doc = _read(_ledger("usage_api.json"))
    ts, account = _num(doc.get("ts")), str(doc.get("account") or "").lower()
    if ts is None or not 0 <= now - ts <= FRESH_S or not account or account != _login():
        return {}
    return doc


def credits(now=None):
    got = _cache(time.time() if now is None else now).get("credits")
    return got if isinstance(got, dict) else None


def refresh(min_age=60, now=None):
    """Ask Anthropic again unless the reading is younger than ``min_age`` or a 429 or a refused login still waits."""
    now = time.time() if now is None else now
    raw = _read(_ledger("usage_api.json"))
    if now - (_num(_cache(now).get("ts")) or 0) < min_age or now < (_num(raw.get("backoff_until")) or 0):
        return False
    login = _login()
    if not login:
        return False
    try:
        from . import config, usage_api
        return usage_api.poll(config.load(), now=now, force=True, account=login) is not None
    except Exception:
        return False


def _fable(cache):
    for key, node in (cache.get("windows") or {}).items():
        if key.startswith("model_scoped:") and "fable" in key.lower() and isinstance(node, dict):
            return node
    return {}


def fable_spent(pa, now=None, poll=False):
    if settings(pa)["gateway"]:                         # 3.39.0: a gateway handles the limits; nothing is switched
        return None
    now = time.time() if now is None else now
    mark = _read(_ledger(REFUSED))
    if mark and str(mark.get("account") or "") == _login() and (_num(mark.get("until")) or 0) > now:
        return mark["until"]                            # a request was refused: nothing pays, whatever the reading says
    cache, on = _cache(now), settings(pa)["credits"]
    pct = _num(_fable(cache).get("pct"))
    # near its end the 15-minute reading is too old to go by; at 100% only the credits can have changed
    if poll and pct is not None and pct >= 90 and (pct < 100 or on and not (cache.get("credits") or {}).get("can_pay")) \
            and refresh(now=now):
        cache = _cache(now)
        pct = _num(_fable(cache).get("pct"))
    until = _num(_fable(cache).get("resets_at"))
    if pct is None or pct < 100 or until is None or until <= now:
        return None
    return None if on and (cache.get("credits") or {}).get("can_pay") else until


def refused_fable(now=None):
    from . import fsutil
    now = time.time() if now is None else now
    refresh(now=now)
    until = _num(_fable(_cache(now)).get("resets_at"))
    until = until if until is not None and until > now else now + 3600      # no reading: looked at again in an hour
    fsutil.atomic_write_json(_ledger(REFUSED), {"account": _login(), "until": until, "at": now})
    return until


def _iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))


def _spans(conn, account):
    """``[(id, since, until, window)]`` filed for the account."""
    out = []
    for i, ts, raw in conn.execute("SELECT id, ts, detail_json FROM events WHERE kind=? AND account=?", (SPAN, account)).fetchall():
        try:
            d = json.loads(raw or "{}")
        except ValueError:
            continue
        out.append((i, ts, str(d.get("until") or ""), str(d.get("window") or "")))
    return out


def _fable_only(window):
    return window.startswith("model_scoped:")


def is_claude(model):
    """Whether ``model`` is a Claude model as a reply names it: ``claude`` in the name (``claude-opus-5-6``, a cloud's
    ``us.anthropic.claude-...``, a gateway's ``claude/claude-opus-5-6``), one of Claude Code's aliases, Claude Code's own
    ``<synthetic>``, or no name at all (nothing to go by)."""
    name = str(model or "").strip().lower()
    base = name.split("[", 1)[0]
    return not name or "claude" in name or name == "<synthetic>" or base in CLAUDE_ALIASES


def booked_account(conn, row):
    """The account ``row``, a request, is booked under: ``gateway:<login>`` when its reply names a model that isn't Claude
    (3.39.0), else :func:`paid_account`'s."""
    account = row.get("account")
    if account and not str(account).startswith(APART) and not is_claude(row.get("model")):
        return GATEWAY + account
    return paid_account(conn, row)


def apart_sql(column="account"):
    """SQL that leaves every APART account out: ``COALESCE(account,'') NOT LIKE 'ext:%' AND ...``."""
    return " AND ".join("COALESCE(%s,'') NOT LIKE '%s%%'" % (column, p) for p in APART)


def session_gateway(conn, sid):
    """The tokens the session's replies under a model that isn't Claude used, its subagents' too; 0 for none."""
    got = conn.execute("SELECT SUM(" + _TOKENS + ") FROM turns t WHERE t.session_id=? AND t.account LIKE ?", (sid, GATEWAY + "%")).fetchone()
    return int(got[0] or 0) if got else 0


def paid_account(conn, row):
    """The account ``row``, a request, is booked under: ``credits:<login>`` when usage credits paid for it, else its own.

    They pay for fast mode on a subscription always, and for what gets through while a limit is used up (a span)."""
    account = row.get("account")
    if not account or str(account).startswith(APART) or (row.get("kind") or "api") != "api" or not (row.get("cost_usd") or 0) > 0:
        return account
    if row.get("fast"):
        plan = conn.execute("SELECT 1 FROM accounts WHERE email=? AND (tier IS NOT NULL OR subscription IS NOT NULL)", (account,)).fetchone()
        return PAID + account if plan else account
    ts = str(row.get("ts") or "")
    for _i, since, until, window in _spans(conn, account):
        if since < ts <= until and (not _fable_only(window) or "fable" in str(row.get("model") or "").lower()):
            return PAID + account
    return account


def book(conn, account, now=None):
    """File the spans running now and book their requests; ``[(since, until)]`` of them.

    A span goes from the first reading at 100% to the window's reset, or to a session's own reading back under 90% (a reset
    given early).  Only with credits on in the account: without them nothing gets through, and what still ends just after
    the limit is the plan's."""
    now = time.time() if now is None else now
    got, out = credits(now), []
    if not got or not got.get("enabled"):
        return out
    for window, since, resets in conn.execute(
            "SELECT window, MIN(ts), MAX(resets_at) FROM utilization WHERE account=? AND pct>=100 AND resets_at>? AND"
            " (window IN ('five_hour', 'seven_day') OR window LIKE 'model_scoped:%fable%') GROUP BY window", (account, int(now))).fetchall():
        early = conn.execute(
            "SELECT MIN(u.ts) FROM utilization u WHERE u.account=? AND u.window=? AND u.pct<90 AND u.ts>? AND EXISTS (SELECT 1 FROM"
            " utilization h WHERE h.session_id=u.session_id AND h.account=u.account AND h.window=u.window AND h.pct>=100 AND h.ts>=? AND"
            " h.ts<u.ts)", (account, window, since, since)).fetchone()[0]
        until = min(_iso(resets), early) if early else _iso(resets)
        known = [s for s in _spans(conn, account) if s[3] == window and s[1] <= until and since <= s[2]]
        detail = json.dumps({"window": window, "until": until})
        if known:
            since = min(since, known[0][1])
            conn.execute("UPDATE events SET ts=?, detail_json=? WHERE id=?", (since, detail, known[0][0]))
        else:
            conn.execute("INSERT INTO events(ts, account, kind, detail_json) VALUES (?,?,?,?)", (since, account, SPAN, detail))
        conn.execute("UPDATE turns SET account=? WHERE account=? AND kind='api' AND cost_usd>0 AND ts>? AND ts<=?"
                     + (" AND model LIKE '%fable%'" if _fable_only(window) else ""), (PAID + account, account, since, until))
        if until > _iso(now):
            out.append((since, until))
    conn.commit()
    return out


_TOKENS = "COALESCE(t.input,0)+COALESCE(t.cache_write,0)+COALESCE(t.cache_read,0)+COALESCE(t.output,0)"


def spent(conn):
    """``[(month, project, requests, tokens, usd)]`` credits paid for on this computer, newest month first."""
    rows = conn.execute("SELECT substr(t.ts,1,7), COALESCE(s.project, s.cwd, ''), COUNT(*), SUM(" + _TOKENS + "), SUM(t.cost_usd) FROM turns t"
                        " LEFT JOIN sessions s ON s.session_id=t.session_id WHERE t.account LIKE 'credits:%' GROUP BY 1, 2").fetchall()
    return sorted((tuple(r) for r in rows), key=lambda r: (r[0], r[4] or 0), reverse=True)


def write_spent(conn, account, now=None):
    """Books what credits pay for now, and writes its sum since the limit was used up for the statusline; the file goes when
    no limit is used up."""
    from . import fsutil
    now = time.time() if now is None else now
    if str(account or "").lower() != _login():
        return None
    path, got = _ledger(SPENT), credits(now)
    running = book(conn, account, now)
    if not running:
        if os.path.exists(path):
            os.remove(path)
        return None
    since, until = min(s for s, _u in running), max(u for _s, u in running)
    used = conn.execute("SELECT SUM(" + _TOKENS + "), SUM(t.cost_usd) FROM turns t WHERE t.account=? AND t.ts>?", (PAID + account, since)).fetchone()
    doc = {"account": account, "since": since, "until": calendar.timegm(time.strptime(until[:19], "%Y-%m-%dT%H:%M:%S")), "tokens": used[0] or 0, "usd": used[1] or 0.0,
           "left": got.get("left"), "limit": got.get("limit"), "currency": got.get("currency"), "at": now}
    fsutil.atomic_write_json(path, doc)
    return doc


# --------------------------------------------------------------------------- the command

def rules(pa, tier, now=None):
    """What the mod needs beside pa.json: the tier's room, whether credits can pay, and the last known readings."""
    now = time.time() if now is None else now
    cache, got = _cache(now), credits(now) or {}
    return {"reserve": RESERVE.get(tier, RESERVE["max5"]),
            "can_pay": bool(got.get("can_pay")), "why": got.get("why") or "", "read_at": _num(cache.get("ts")) or 0,
            "limits": [{"kind": k, "pct": n.get("pct"), "resets_at": n.get("resets_at")}
                       for k, n in (cache.get("windows") or {}).items() if k in WINDOWS.values() and isinstance(n, dict)]}


def _percent(n):
    return "%g%%" % n


def table(pa, tier):
    """The lines of ``show``."""
    from .install import ladder
    s, got = settings(pa), credits() or {}
    five, week, need = s["buffer"]["five_hour"], s["buffer"]["seven_day"], RESERVE.get(tier, RESERVE["max5"])
    if s["gateway"]:            # 3.39.0: the gateway's own limits count, not these
        return ["Your gateway handles usage limits: yes. No buffer, no check of a new task's room, no switch from Fable to Opus;",
                "                              a task still stops when one of its agents really hits a limit"]
    out = ["Buffer, kept for chat:        the last %s of the 5-hour limit, the last %s of the weekly limit" % (_percent(five), _percent(week)),
           "A running task stops at:      %s of the 5-hour limit, %s of the weekly limit" % (_percent(100 - five), _percent(100 - week)),
           "A new task starts until:      %s of the 5-hour limit (%s)" % (_percent(100 - five - need), ladder.TITLES.get(tier, "Max")),
           "Anthropic Usage Credits:      %s" % ("yes: work goes on with them when the weekly limit is used up" if s["credits"]
                                                 else "no: work waits for the reset")]
    if s["credits"] and not got.get("can_pay"):
        out.append("                              but they can't pay just now (%s), so the weekly buffer counts" % (got.get("why") or "no reading yet"))
    return out


def spent_table(rows, got=None):
    """The lines of ``spent``: by month, its projects under it, then all of it."""
    if not rows:
        return ["Anthropic Usage Credits have paid for nothing on this computer yet."]
    line = lambda name, rs: "%-34s $%8.2f   %8s tokens   %5d request%s" % (
        name[:34], sum(r[4] or 0 for r in rs), fmt(sum(r[3] or 0 for r in rs)), sum(r[2] for r in rs), "" if sum(r[2] for r in rs) == 1 else "s")
    from .statusline import fmt_tokens as fmt
    out = ["Anthropic Usage Credits, spent on this computer (our figure, from API prices)", ""]
    for month in sorted({r[0] for r in rows}, reverse=True):
        mine = [r for r in rows if r[0] == month]
        out.append(line(month, mine))
        out += [line("  " + (os.path.basename(str(r[1]).replace("\\", "/").rstrip("/")) or "no project"), [r]) for r in mine]
    out += ["", line("In all", rows)]
    if got and got.get("used") is not None:
        out += ["", "Anthropic says $%.2f this month, on all your devices. That figure can be an hour or more behind." % got["used"]]
    return out


def main(argv=None):
    import argparse
    from . import tiers
    from .hooks import find_project_root
    ap = argparse.ArgumentParser(prog="pa-ledger limits", description="The usage buffer, Anthropic Usage Credits and a gateway's limits of a project (pa.json).")
    sub = ap.add_subparsers(dest="do", required=True)
    for name, text in (("show", "the buffer, when a task starts and stops, and whether credits are used"),
                       ("set", "the buffer of either limit, whether credits are used, or whether a gateway handles the limits"),
                       ("spent", "what usage credits paid for on this computer, by month and project"),
                       ("rules", "one JSON line for the mod")):
        p = sub.add_parser(name, help=text, description=text)
        p.add_argument("--project", default=None, help="the project's folder (default: this one)")
        if name == "set":
            p.add_argument("--5h", dest="five", type=float, default=None, help="percent of the 5-hour limit kept for chat, 0 to 50")
            p.add_argument("--7d", dest="week", type=float, default=None, help="percent of the weekly limit kept for chat, 0 to 50")
            p.add_argument("--credits", choices=("yes", "no"), default=None, help="go on with Anthropic Usage Credits past the weekly limit")
            p.add_argument("--gateway", choices=("on", "off"), default=None,
                           help="on: a gateway in front of Claude Code handles the usage limits (no buffer, no Fable swap)")
        if name == "rules":
            p.add_argument("--poll", action="store_true", help="ask Anthropic again when the reading is over a minute old")
            p.add_argument("--fable-refused", action="store_true", help="a request was refused at the Fable limit")
    a = ap.parse_args(argv)
    if a.do == "spent":
        from . import db
        conn = db.connect()
        try:
            print("\n".join(spent_table(spent(conn), credits())))
        finally:
            db.close(conn)
        return 0
    root = find_project_root(a.project or os.getcwd())
    pa = tiers.read_pa(root) if root else {}
    if not pa:
        sys.stderr.write("limits: no Project Architect project here (.claude/pa.json)\n")
        return 2
    tier = tiers.live_tier(pa)[0] or "max5"
    if a.do == "rules":
        if a.fable_refused:
            refused_fable()
        elif a.poll:
            refresh()
        sys.stdout.write(json.dumps(rules(pa, tier)) + "\n")
        return 0
    if a.do == "set":
        if a.five is None and a.week is None and a.credits is None and a.gateway is None:
            sys.stderr.write("limits: give --5h, --7d, --credits or --gateway\n")
            return 2
        if any(n is not None and not 0 <= n <= 50 for n in (a.five, a.week)):
            sys.stderr.write("limits: a buffer is a percentage from 0 to 50\n")
            return 2
        if a.five is not None or a.week is not None:
            have = settings(pa)["buffer"]
            new = {"5h": have["five_hour"] if a.five is None else a.five, "7d": have["seven_day"] if a.week is None else a.week}
            pa["usage_buffer"] = {k: int(v) if float(v).is_integer() else v for k, v in new.items()}
        if a.credits is not None:
            pa["anthropic_usage_credits"] = a.credits == "yes"
            if pa["anthropic_usage_credits"]:
                refresh()
        if a.gateway is not None:
            pa["gateway_limits"] = a.gateway == "on"
        tiers.write_pa(root, pa)
        print("OK: it counts from now on.\n")
    print("\n".join(table(pa, tier)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
