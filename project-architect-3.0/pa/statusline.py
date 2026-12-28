"""The PA3 statusline: a five-line renderer and the ledger's live sampler.

Public:
    render(payload, cfg=None) -> str        the printable lines (no trailing "\\n")
    sample(payload, cfg=None) -> None       spool + queue the slow paths for the child
    run_background() -> None                the detached child (``-m pa.statusline --background``)
    main(argv=None) -> int                  stdin -> print -> sample; always 0

    fmt_tokens(n), fmt_eta(epoch, now), fmt_elapsed(seconds)
    parse_epoch(value)                      epoch number | numeric string | ISO 8601
    scan_phase_plan(path)                   {phase, phase_name, done, total, next, titles}
    build_sample(payload, cfg)              the sample dict ``S`` of design D step 1
    windows_of(payload)                     {window: {pct, resets_at}}
    session_work(conn, sid)                 a 3.2 session's work tokens (the model line's ``<work>/∞``)

Design: ``docs/pa3-build/design/A-ledger-statusline-hooks.md`` §D (renderer + sampler),
§B.2/§B.3/§B.4 (``running.json`` / ``summary.json`` / ``.run/status.json``),
§E.3-E.4 (the rows the sampler stores -- this milestone stores, never fits),
§G (``statusline``, ``sampling``, ``fit.drop_reset_pct``); layout: spec §3.7.

Hot path: this module imports ``json, os, sys, time`` plus ``pa.paths`` and
``pa.fsutil`` only.  ``sqlite3`` (via ``pa.db``), ``shutil`` (via
``fsutil.disk_free_mb``) and ``pa.summary`` are imported lazily on the ``change``
path, which runs in the detached child (3.24 T9: the printing process spools, queues a job
and exits; ``pa.summary`` and ``pa.notify`` load there only to request the child).  ``re`` and ``datetime`` are never
imported: the PHASE_PLAN scan and the ISO parser are hand-rolled.

No transcript is ever opened.  Every file read is a small JSON document or one
linear scan of ``PHASE_PLAN.md``.
"""

import json
import os
import sys
import time

from . import fsutil
from . import paths

# --------------------------------------------------------------------------- ansi

RESET = "\033[0m"
GREEN = "\033[0;32m"
LIGHT_BLUE = "\033[0;94m"
BRIGHT_MAGENTA = "\033[0;95m"
YELLOW = "\033[0;33m"
RED = "\033[0;31m"
CYAN = "\033[0;36m"
MAGENTA = "\033[0;35m"
DIM = "\033[0;90m"
BOLD_YELLOW = "\033[1;33m"
BOLD_RED = "\033[1;31m"

SEP = " · "                      # " · "
BAR_FULL = "█"                   # █
BAR_EMPTY = "░"                  # ░
ARROW_BACK = "◀"                 # ◀
RESET_MARK = "↻"                 # ↻
FLAG = "⚑"                       # ⚑
WARN = "⚠"                       # ⚠
HANDOFF_MARK = "⇢handoff"        # ⇢handoff
DASH = "—"                       # —
APPROX = "≈"                     # ≈

EFFORT_COLORS = {"max": MAGENTA, "xhigh": BRIGHT_MAGENTA, "high": CYAN,  # was xhigh LIGHT_BLUE
                 "medium": DIM, "low": DIM}  # was YELLOW

STATUSLINE_DEFAULTS = {
    "lines": 7, "colors": True, "ctx_yellow": 200000, "ctx_red": 300000,  # was 6, was 5
    "win_yellow": 50, "win_red": 80, "show_modeled": False, "show_pace": True,  # was: show_modeled rendered "vs monolithic"; retired T10.c1
    "max_width": 130, "seven_day": "all",  # was the 7d parenthetical's level on line 1; retired to the Pace line (T1.c1)  # was "pace,used"
    "pace_yellow": 1.25, "pace_red": 1.75,  # was 1.0  # was 1.2
    "pace_left_green": 14, "pace_left_yellow": 10,
    # issue #10: one switch per row; every other part always shows (was a key per part, and
    # fewer_numbers, a preset of them; both retired: config.SUPERSEDED). 3.39.0: the External, Anthropic Usage
    # Credits and Gateway lines have one too
    "show": {"pace_line": True, "session_line": True, "project_line": True, "account_line": True,
             "external_line": True, "credits_line": True, "gateway_line": True, "steps_line": True},
}
HEARTBEAT_S = 600
WARM_FRESH_S = 3300  # warmer.fire_1h_s: a last_ping older than this is stale (was 330: the retired loop's state file)
DROP_RESET_PCT = 2
FIVE_HOUR_S = 18000
DEFAULT_WINDOW_S = 604800
DISK_MIN_FREE_MB = 50
PHASE_END_TASK = "PHASE-END"  # the mod's closer task id in status.json (autopilot.tsx PHASE_END)
BACKGROUND_TICK_S = 30   # a quiet refresh queues the child's poll/sweep/account work at most this often (3.24 T9)

_JSON_CACHE = {}


# --------------------------------------------------------------------------- tiny helpers

def _num(value, default=None):
    """A float if ``value`` is a number or a numeric string, else ``default``."""
    if isinstance(value, bool) or value is None:
        return default
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


def _dig(obj, *keys):
    """``_dig(payload, "model", "id")`` without KeyError/TypeError."""
    node = obj
    for key in keys:
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _read_json(path, default=None):
    """``fsutil.read_json`` with a per-process (mtime, size) cache.

    render() and sample() run back to back in one process and read the same
    ``summary.json`` / ``running.json``; the cache halves those reads.
    """
    if not path:
        return default
    try:
        st = os.stat(path)
        stamp = (st.st_mtime_ns, st.st_size)
    except OSError:
        return default
    hit = _JSON_CACHE.get(path)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    data = fsutil.read_json(path, default)
    _JSON_CACHE[path] = (stamp, data)
    return data


def _log(event, **fields):
    """Log without importing ``pa.log`` on the happy path."""
    try:
        from . import log as _logmod

        _logmod.log(event, **fields)
    except Exception:
        pass


# --------------------------------------------------------------------------- formatting

def fmt_tokens(n):
    """1234567 -> ``1.2M``, 471873 -> ``472k``, 512 -> ``512`` (PA2 convention)."""
    value = _num(n, None)
    if value is None:
        return "?"
    value = float(value)
    if value >= 1000000:
        scaled = value / 1000000.0
        if abs(scaled - int(scaled)) < 0.05:
            return "%dM" % int(round(scaled))
        return "%.1fM" % scaled
    if value >= 1000:
        return "%dk" % int(value / 1000.0 + 0.5)
    return "%d" % int(value)


def fmt_elapsed(seconds):
    """Seconds -> ``12m`` / ``1h47m`` / ``2d03h`` (never negative)."""
    total = int(max(_num(seconds, 0) or 0, 0))
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days:
        return "%dd%02dh" % (days, hours)
    if hours:
        return "%dh%02dm" % (hours, minutes)
    return "%dm" % minutes


def fmt_eta(resets_at, now=None):
    """Countdown to a reset stamp (epoch or ISO); ``""`` when unknown."""
    epoch = parse_epoch(resets_at)
    if epoch is None:
        return ""
    return fmt_elapsed(epoch - (now if now is not None else time.time()))


def fmt_money(value, decimals=2):
    amount = _num(value, None)
    if amount is None:
        return ""
    return "$%.*f" % (decimals, amount)


def _days_from_civil(year, month, day):
    """Days since 1970-01-01 (Howard Hinnant's civil calendar algorithm)."""
    year -= 1 if month <= 2 else 0
    era = (year if year >= 0 else year - 399) // 400
    yoe = year - era * 400
    doy = (153 * (month + (-3 if month > 2 else 9)) + 2) // 5 + day - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def parse_epoch(value):
    """Epoch seconds from a number, a numeric string or an ISO-8601 string.

    ``rate_limits[*].resets_at`` is an integer today but the ``model_scoped``
    bucket is documented as a string (design §0 V3, §H.2), so both shapes are
    accepted.  ``datetime`` stays out of the hot path.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = _text(value)
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        pass
    try:
        offset = 0.0
        if text.endswith("Z") or text.endswith("z"):
            text = text[:-1]
        else:
            for sign in ("+", "-"):
                pos = text.rfind(sign)
                if pos > 9:                     # after the date part
                    tz = text[pos + 1:]
                    parts = tz.replace(":", "")
                    if parts.isdigit() and len(parts) in (2, 4):
                        hours = int(parts[:2])
                        minutes = int(parts[2:]) if len(parts) == 4 else 0
                        offset = (hours * 3600 + minutes * 60) * (1 if sign == "+" else -1)
                        text = text[:pos]
                    break
        date_part, sep, clock = text.partition("T")
        if not sep:
            date_part, sep, clock = text.partition(" ")
        ymd = date_part.split("-")
        if len(ymd) != 3:
            return None
        year, month, day = int(ymd[0]), int(ymd[1]), int(ymd[2])
        hours = minutes = 0
        seconds = 0.0
        if clock:
            cp = clock.split(":")
            hours = int(cp[0])
            if len(cp) > 1:
                minutes = int(cp[1])
            if len(cp) > 2:
                seconds = float(cp[2])
        return (_days_from_civil(year, month, day) * 86400.0
                + hours * 3600 + minutes * 60 + seconds - offset)
    except (ValueError, IndexError):
        return None


def utc_stamp(now=None):
    """``2026-09-12T21:10:03.412Z`` -- the stamp a sample is keyed by.

    Milliseconds, not whole seconds: ``utilization`` is UNIQUE(session_id, ts,
    window) and the statusline refreshes on every API response, so a
    second-resolution stamp would silently drop refreshes -- including the
    ``prev``/``change`` pair that brackets a percent crossing, which is written
    by a single call.  Every other ledger writer keeps whole seconds; both
    forms sort and parse identically.
    """
    now = time.time() if now is None else now
    return "%s.%03dZ" % (time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now)),
                         int((now % 1) * 1000))


# --------------------------------------------------------------------------- config

def sl_config(cfg):
    """``config.statusline`` merged over :data:`STATUSLINE_DEFAULTS`; ``show`` holds only the
    row switches (issue #10; seven since 3.39.0), any other show key is ignored."""
    node = cfg.get("statusline") if isinstance(cfg, dict) else None
    out = dict(STATUSLINE_DEFAULTS)
    out["show"] = dict(STATUSLINE_DEFAULTS["show"])
    if isinstance(node, dict):
        for key, default in STATUSLINE_DEFAULTS.items():
            if key not in node or node[key] is None:
                continue
            if key == "show":
                if isinstance(node[key], dict):
                    for sk, sv in node[key].items():
                        if sk in out["show"]:
                            out["show"][sk] = bool(sv)
                continue
            if isinstance(default, bool):
                out[key] = bool(node[key])
            elif isinstance(default, str):
                out[key] = str(node[key])
            else:
                out[key] = _num(node[key], default)
    out["max_width"] = int(out["max_width"] or 110)
    out["lines"] = int(out["lines"] or 4)
    return out


def _cfg_num(cfg, dotted, default):
    node = cfg if isinstance(cfg, dict) else {}
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return default
        node = node[part]
    value = _num(node, None)
    return default if value is None else value


# --------------------------------------------------------------------------- painting

def _paint(text, color, colors):
    if not colors or not color or not text:
        return text
    return "%s%s%s" % (color, text, RESET)


def _seg(text, color, colors):
    """One segment: ``(visible text, color, painted text)``.

    Width arithmetic always uses the *visible* half, so ANSI escapes can never
    make a line look wider than it is.
    """
    return (text, color, _paint(text, color, colors))


def _seg_of(pieces, colors):
    """A composite segment built from ``[(text, color), ...]`` joined by a space."""
    pieces = [(t, c) for t, c in pieces if t]
    return (" ".join(t for t, _ in pieces), None,
            " ".join(_paint(t, c, colors) for t, c in pieces))


def _visible(segments):
    if not segments:
        return 0
    return sum(len(s[0]) for s in segments) + 3 * (len(segments) - 1)


def _join(segments, colors):
    sep = " %s " % _paint(SEP.strip(), DIM, colors) if colors else SEP
    return sep.join(s[2] for s in segments if s[0])


def _fit(segments, max_width, colors, shrink=None):
    """Trim a line to ``max_width`` visible characters.

    ``shrink`` is the index of the segment that gives up characters first (the
    task title on line 2); after that, trailing segments are dropped.
    """
    if max_width <= 0 or _visible(segments) <= max_width:
        return segments
    segments = list(segments)
    if shrink is not None and 0 <= shrink < len(segments):
        over = _visible(segments) - max_width
        text, color, _painted = segments[shrink]
        keep = len(text) - over - 1
        if keep >= 8:
            cut = text[:keep].rstrip() + "…"
            segments[shrink] = _seg(cut, color, colors)
            if _visible(segments) <= max_width:
                return segments
    while len(segments) > 1 and _visible(segments) > max_width:
        segments.pop()
    if _visible(segments) > max_width and segments:
        text, color, _painted = segments[0]
        segments[0] = _seg(text[:max(max_width - 1, 1)] + "…", color, colors)
    return segments


# --------------------------------------------------------------------------- payload readers

def _pct_of(node):
    """``used_percentage`` (0-100) or ``utilization`` (<=1 means a fraction)."""
    if not isinstance(node, dict):
        return None
    pct = _num(node.get("used_percentage"), None)
    if pct is not None:
        return pct
    util = _num(node.get("utilization"), None)
    if util is None:
        return None
    return util * 100.0 if util <= 1.0 else util


def windows_of(payload):
    """``{window: {"pct": float, "resets_at": epoch|None}}`` from ``rate_limits``.

    Window names follow the ``utilization.window`` vocabulary of design §B.1:
    the ``rate_limits`` keys verbatim (``five_hour``, ``seven_day``, ...) plus
    ``model_scoped:<display_name>`` for each entry of ``model_scoped``.
    """
    out = {}
    limits = _dig(payload, "rate_limits")
    if not isinstance(limits, dict):
        return out
    for key, node in limits.items():
        if key == "model_scoped" or not isinstance(node, dict):
            continue
        pct = _pct_of(node)
        if pct is None:
            continue
        out[str(key)] = {"pct": pct, "resets_at": parse_epoch(node.get("resets_at"))}
    scoped = limits.get("model_scoped")
    if isinstance(scoped, list):
        for item in scoped:
            if not isinstance(item, dict):
                continue
            pct = _pct_of(item)
            if pct is None:
                continue
            name = _text(item.get("display_name")) or _text(item.get("name")) or "unknown"
            out["model_scoped:%s" % name] = {"pct": pct,
                                             "resets_at": parse_epoch(item.get("resets_at"))}
    return out


def _fable_window(windows):
    """The ``model_scoped:*`` key whose display name mentions Fable, or None."""
    for key in windows:
        if key.startswith("model_scoped:") and "fable" in key.lower():
            return key
    return None


def project_dir_of(payload):
    """``workspace.project_dir`` else ``cwd`` else the process cwd."""
    for candidate in (_dig(payload, "workspace", "project_dir"),
                      payload.get("cwd") if isinstance(payload, dict) else None,
                      _dig(payload, "workspace", "current_dir")):
        text = _text(candidate)
        if text:
            return os.path.abspath(text)
    return os.path.abspath(os.getcwd())


# --------------------------------------------------------------------------- PHASE_PLAN

def scan_phase_plan(path):
    """One linear scan of ``PHASE_PLAN.md`` (design §D line 2).

    Returns ``{"phase", "phase_name", "done", "total", "next", "titles", "tasks"}``.
    ``tasks`` is an ordered list of ``{"id", "status", "title"}`` for the task block.
    Header grammar: ``# Phase <id> — <name> (…)``; task grammar:
    ``- T<id> | <status> | …`` with an optional ``| title: … |`` field; the status is optional
    (3.25): a second field that is ``key: value`` leaves it empty, drawn and counted as queued.
    Hand-rolled so the hot path never imports ``re``.
    """
    out = {"phase": None, "phase_name": None, "done": 0, "total": 0,
           "next": None, "titles": {}, "tasks": []}
    try:
        handle = open(path, "r", encoding="utf-8", errors="replace")
    except OSError:
        return out
    try:
        for raw in handle:
            line = raw.strip()
            if not line:
                continue
            if out["phase"] is None and line.startswith("# Phase "):
                rest = line[8:].strip()
                head = rest.split(None, 1)
                out["phase"] = head[0] if head else None
                tail = head[1] if len(head) > 1 else ""
                tail = tail.lstrip("—-– ").strip()
                cut = tail.find("(implements")     # 3.34: a full title may hold its own parentheses
                if cut < 0:
                    cut = tail.find("(")
                if cut >= 0:
                    tail = tail[:cut]
                out["phase_name"] = tail.strip() or None
                continue
            if not line.startswith("- T") or "|" not in line:
                continue
            fields = line.split("|")
            task_id = fields[0].strip()[2:].strip()
            # plan_edit TASK_RE: `T<digits>(.<digits>)* |`, never a `## Context` bullet (3.24 T13f)
            if task_id[:1] != "T" or not all(part.isdigit() for part in task_id[1:].split(".")):
                continue
            status = fields[1].strip().lower() if len(fields) > 1 else ""
            key = status.split(":", 1)[0].rstrip()
            if ":" in status and key[:1].isalpha() and key.replace("-", "_").replace("_", "a").isalnum():
                status = ""                     # a `key: value` field (plan_edit KEY_RE): no status (3.25)
            if status != "superseded":          # a reopened or moved task's parent is not work left
                out["total"] += 1
            title, deps = "", []
            for field in fields[1:]:
                stripped = field.strip()
                if stripped[:6].lower() == "title:" and not title:
                    title = stripped[6:].strip()
                    out["titles"][task_id] = title
                elif stripped[:5] == "deps:":
                    deps = [d.strip() for d in stripped[5:].split(",") if d.strip() not in ("", "-", "—", "none")]
            out["tasks"].append({"id": task_id, "status": status, "title": title, "deps": deps})
            if status == "done":
                out["done"] += 1
    except (OSError, ValueError):
        pass
    finally:
        handle.close()
    out["next"] = (_run_order(out["tasks"], most=1) or [None])[0]
    return out


def _run_order(tasks, running="", most=0):
    """3.39.3: the ids of the tasks that can still run, in the order they will (tools/plan_edit.py ``run_order``, whose rule
    this is: top to bottom, ``next`` before ``queued``, each once its deps are done). The rows were listed as they stand,
    blocked ones included, while the lowest task number ran."""
    status = {t["id"]: "done" if t["id"] == running else t["status"] or "queued" for t in tasks}

    def met(dep):
        if status.get(dep) != "superseded":
            return status.get(dep) == "done"
        root = dep.split(".")[0] + "."      # a reopened task: every version still standing is done
        live = [st for tid, st in status.items() if tid.startswith(root) and st != "superseded"]
        return bool(live) and all(st == "done" for st in live)

    out = []
    while not most or len(out) < most:
        tid = next((t["id"] for st in ("next", "queued") for t in tasks
                    if status[t["id"]] == st and all(met(d) for d in t.get("deps") or [])), None)
        if tid is None:
            break
        status[tid] = "done"
        out.append(tid)
    return out


# --------------------------------------------------------------------------- context

def _model_short(model):
    """``claude-fable-5-1[1m]`` -> ``fable``, ``claude-sonnet-5`` -> ``sonnet``, ``claude-opus-4-6`` ->
    ``opus55`` (the agent-name convention); anything else comes back as it is."""
    text = _text(model).split("[")[0].strip()
    parts = [p for p in text.split("-") if p]
    if parts and parts[0] == "claude":
        parts = parts[1:]
    if not parts:
        return text
    family = parts[0]
    digits = "".join(p for p in parts[1:] if p.isdigit() and len(p) <= 2)
    return family + digits if family == "opus" else family


def _agent_label(status, agent):
    """``pa-expert opus55/medium`` for the running subagent (design A line 2, 3.1 T10)."""
    who = _text(agent.get("agent_type")) or _text(status.get("expert_agent_type"))
    model = _model_short(_text(agent.get("model_seen")) or _text(agent.get("model_pinned")))
    effort = _text(agent.get("effort_seen"))
    if not (who or model or effort):
        return ""
    if model or effort:
        return ("%s %s/%s" % (who, model or "?", effort or "?")).strip()
    return who


def _warm_pings(project, now, run_id):
    """``pings`` of the running expert run in ``.run/warmer.json`` while its
    ``last_ping`` is fresh (3.9.5 T4; was the retired loop's state file), else 0."""
    if not project or not run_id:
        return 0
    doc = _read_json(os.path.join(project, ".run", "warmer.json"), None)
    runs = doc.get("runs") if isinstance(doc, dict) else None
    run = runs.get(run_id) if isinstance(runs, dict) else None
    if not isinstance(run, dict):
        return 0
    stamp = _num(run.get("last_ping"), None)
    count = _num(run.get("pings"), None)
    if stamp is None or count is None or now - stamp >= WARM_FRESH_S:
        return 0
    return int(count)


def _running_agent(running, sid, run_id):
    """``running.json`` -> (agent entry, expert flag) for this session.

    The session's own entry (key == sid) is never the agent, and an entry whose
    ``status`` is present and not ``running`` is not in flight (T27)."""
    session = _dig(running, "sessions", sid)
    if not isinstance(session, dict):
        return None, False
    agents = session.get("agents")
    agents = agents if isinstance(agents, dict) else {}
    agents = {k: v for k, v in agents.items()
              if k != sid and isinstance(v, dict)
              and v.get("status") in (None, "running")}
    expert = session.get("expert")
    key = run_id if run_id and run_id in agents else (expert if expert in agents else None)
    if key is None and len(agents) == 1:
        key = next(iter(agents))
    entry = agents.get(key) if key else None
    live = bool(expert) or bool(agents)
    return (entry if isinstance(entry, dict) else None), live


def _gather(payload, cfg):
    """Every file the renderer needs, read once (all small, none a transcript)."""
    sid = _text(payload.get("session_id")) if isinstance(payload, dict) else ""
    project = project_dir_of(payload)
    pj = paths.project_paths(project)
    pa_json = _read_json(os.path.join(project, ".claude", "pa.json"), None)
    phase_plan, replan, review = pj["phase_plan"], pj["replan"], pj["review"]
    if isinstance(pa_json, dict):
        # `pa.json.phase_ends_dir` is not always "phase-ends" (design B §G.14).
        phase_dir = _text(pa_json.get("phase_ends_dir")) or _text(pa_json.get("phase_dir"))
        if phase_dir:
            current = os.path.join(project, phase_dir, "current")
            phase_plan = os.path.join(current, "PHASE_PLAN.md")
            replan = os.path.join(current, "REPLAN.md")
            review = os.path.join(current, "REVIEW.md")
    pj = dict(pj, phase_plan=phase_plan, replan=replan, review=review)
    summary = _read_json(paths.summary_path(), None)
    running = _read_json(paths.running_path(), None)
    status = _read_json(pj["status_json"], None)
    account = (_dig(summary, "sessions", sid, "account")
               or _dig(running, "sessions", sid, "account"))
    # usage API cache: model_scoped windows from the OAuth endpoint (T1.c4)
    usage_api_windows = None
    try:
        ua_cache = _read_json(os.path.join(paths.ledger_dir(), "usage_api.json"), None)
        if isinstance(ua_cache, dict):
            usage_api_windows = ua_cache.get("windows")
    except Exception:
        pass
    # 3.3: the external coders' totals the launcher writes (tools/pa_ext.py); bad or missing -> None
    ext = _read_json(os.path.join(project, ".run", "mod", sid, "ext.json"), None) if sid else None
    # 3.38.0: what Anthropic Usage Credits paid for since a limit was used up (pa/limits.py write_spent)
    credits = _read_json(os.path.join(paths.ledger_dir(), "credits.json"), None)
    # 3.39.0: the tokens this session's replies under a model that isn't Claude used (the child's work file, _write_work)
    gateway = _num(_dig(_read_json(_work_path(sid), None), "gateway"), 0) if sid else 0
    return {
        "gateway": gateway or 0,
        "ext": ext if isinstance(ext, dict) else None,
        "credits": credits if isinstance(credits, dict) else None,
        "sid": sid, "project": project, "paths": pj, "pa_json": pa_json,
        "phase_plan": phase_plan, "summary": summary, "running": running,
        "status": status if isinstance(status, dict) else None, "account": account,
        "usage_api_windows": usage_api_windows if isinstance(usage_api_windows, dict) else None,
    }


# --------------------------------------------------------------------------- line 1

def _bar(pct, colors):
    """PA2's 10-cell gradient bar: cells 0-3 green, 4-6 yellow, 7-9 red."""
    filled = int((_num(pct, 0) or 0) / 100.0 * 10 + 0.5)
    filled = min(max(filled, 0), 10)
    plain = []
    painted = []
    for i in range(10):
        zone = GREEN if i < 4 else (YELLOW if i < 7 else RED)  # was LIGHT_BLUE
        cell = BAR_FULL if i < filled else BAR_EMPTY
        plain.append(cell)
        painted.append(_paint(cell, zone if i < filled else DIM, colors))
    return "".join(plain), "".join(painted)


def _window_color(pct, sl):
    """Tier colour for a window's percent-used judgement (not the rendered number itself)."""
    value = _num(pct, 0) or 0
    if value >= sl["win_red"]:
        return RED
    if value >= sl["win_yellow"]:
        return YELLOW
    return GREEN  # was LIGHT_BLUE


def _pace(resets_at, pct, now, duration, started=None):
    """Consumption pace: share of the window used / share of the window elapsed.

    With ``started`` (the window's real start, T21.1.1.1.1) the elapsed share is
    max(1 day, now - started) / (resets - started): T26, the same one-day accrual
    floor as _day_rates, so pace == used/day / (100 / span days) (was: forward
    basis over the raw elapsed, T21.1.1.1.1). Without it, the nominal duration.
    """
    resets = parse_epoch(resets_at)
    if resets is None or not duration:
        return None
    if started is not None:
        span = resets - started
        elapsed = now - started
        if span <= 0 or elapsed <= span * 0.01:   # too early in the window to mean anything
            return None
        # was: ... / (elapsed / float(span))
        return (_num(pct, 0) or 0) / 100.0 / (max(86400.0, elapsed) / float(span))
    elapsed = duration - (resets - now)
    if elapsed <= duration * 0.01:        # too early in the window to mean anything
        return None
    return (_num(pct, 0) or 0) / 100.0 / (elapsed / float(duration))


def _window_start(payload_resets, account_window, duration, now):
    """The 7d window's real start (T21.1.1.1.1): resets - duration, or the summary's
    drop-aware ``started_at`` when that window's resets_at is within 3600 s of the
    payload's and it started before now (a later start wins)."""
    resets = parse_epoch(payload_resets)
    if resets is None:
        return None
    start = resets - duration
    if isinstance(account_window, dict):
        acc_resets = parse_epoch(account_window.get("resets_at"))
        acc_start = parse_epoch(account_window.get("started_at"))
        if (acc_resets is not None and acc_start is not None
                and abs(acc_resets - resets) <= 3600 and acc_start < now):
            start = max(start, acc_start)
    return start


def _day_rates(pct, start, resets, now):
    """``(used, left)`` per day (T21.1.1.1.1): used = pct / max(1 day, now - start);
    left = (100 - pct) / max(1 day, resets - now); used None when now >= resets or
    now <= start. Replaces _days_passed (was: pct / days begun, ceil)."""
    pct = _num(pct, 0) or 0
    used = None
    if start is not None and start < now < resets:
        used = pct / max(1.0, (now - start) / 86400.0)
    left = (100 - pct) / max(1.0, (resets - now) / 86400.0)
    return used, left


def _fmt_per_day(value):
    """Whole percents at every magnitude (T3 / was: one decimal below 10)."""
    return "%d%%/day" % int(round(value))


def _pace_color(pace, sl):
    """GREEN at or under pace_yellow, YELLOW up to pace_red, RED above."""
    if pace <= sl.get("pace_yellow", 1.0):
        return GREEN  # was LIGHT_BLUE
    if pace <= sl.get("pace_red", 1.2):
        return YELLOW
    return RED


_SEVEN_DAY_CAPS = {"all": 3, "pace,used": 2, "pace": 1, "none": 0}


def _seven_day_cap(sl):
    """Config ``statusline.seven_day`` -> initial level for _rate_pieces."""
    return _SEVEN_DAY_CAPS.get(sl.get("seven_day", "pace,used"), 2)


def _account_seven_day(ctx):
    """The summary's account ``windows.seven_day`` block for ctx, or None (ctx may be None)."""
    if not isinstance(ctx, dict):
        return None
    account = _account_block(ctx.get("summary"), ctx.get("account"))
    account_windows = account.get("windows") if account else None
    seven = account_windows.get("seven_day") if isinstance(account_windows, dict) else None
    return seven if isinstance(seven, dict) else None


def _rate_pieces(pace, resets_at, pct, now, duration, level=2, sl=None, ctx=None):  # was level=3
    """7d segment's ``(pace Nx · used/day · left/day)`` piece (T13): the pace as
    `_pace` computes it, plus average used per day and allowance left per day,
    both from this window's own pct and resets_at; each omitted on its own guard.
    ``level`` shrinks the piece when line 1 is too wide: 3 = all three, 2 = pace
    and used, 1 = pace only, 0 = nothing (the 7d segment is never dropped for it).
    The start is `_window_start`'s drop-aware one; rates from `_day_rates` (T21.1.1.1.1).
    """
    resets = parse_epoch(resets_at)
    parts = []
    if pace is not None and level >= 1:
        color = _pace_color(pace, sl) if sl else (RED if pace > 1.2 else DIM)
        parts.append(("pace %.1fx" % pace, color))
    if resets is not None and duration:
        start = _window_start(resets, _account_seven_day(ctx), duration, now)
        elapsed = now - start
        remaining = resets - now
        used, left = _day_rates(pct, start, resets, now)
        if (level >= 2 and used is not None                # was level >= 3
                and elapsed > (resets - start) * 0.01):    # same guard as _pace
            parts.append(("%s used" % _fmt_per_day(used), DIM))
        if level >= 3 and remaining > 0:                 # was remaining >= 21600 (6h guard, dropped T23)  # was level >= 2
            parts.append(("%s left" % _fmt_per_day(left), DIM))
    if not parts:
        return []
    last = len(parts) - 1
    return [(("(" if i == 0 else "· ") + text + (")" if i == last else ""), color)
            for i, (text, color) in enumerate(parts)]


def _mod_on(ctx):
    """True for a 3.2 session: ``pa.json`` says ``mod: on`` and PA_MOD_OFF is not set (as ``health.mod_on``)."""
    pa_json = ctx.get("pa_json") if isinstance(ctx, dict) else None
    return (isinstance(pa_json, dict) and pa_json.get("mod") == "on"
            and os.environ.get("PA_MOD_OFF", "") in ("", "0"))


def _work_path(sid):
    return _sampler_path(os.path.join("work", "%s.json" % sid))


def session_work(conn, sid):
    """3.28.7 T20: the tokens that entered the session's contexts (main session and every subagent), each once,
    minus the duplicated agent seeds. 3.30: and the external (or local) coders the session started, each in its own
    session (``agent_runs.parent_source = 'ext'``, ``parent_run_id`` the session), as the type ``ext-coder``.

    Per request: uncached input + cache writes (a write holds the previous request's output, so output is not
    added again), plus each run's last output (never re-written).  Seeds: a type's smallest ``agent_runs.seed_ctx``
    (else its runs' first-request ctx) counts once; each further run of the type subtracts it.  Runs with no
    type share the ``""`` type; the main session (``run_id == sid``) has no seed.
    """
    ext = "SELECT session_id FROM agent_runs WHERE parent_run_id = ? AND parent_source = 'ext'"
    runs = {}
    for run_id, fresh, out, ctx in conn.execute(
            "SELECT run_id, COALESCE(input, 0) + COALESCE(cache_write, 0), COALESCE(output, 0), COALESCE(ctx, 0) "
            "FROM turns WHERE (session_id = ? OR session_id IN (%s)) AND kind = 'api' ORDER BY run_id, ts, msg_id"
            % ext, (sid, sid)):
        run = runs.get(run_id)
        if run is None:
            run = runs[run_id] = {"fresh": 0, "seed": int(ctx), "type": ""}
        run["fresh"] += int(fresh)
        run["last_out"] = int(out)
    for run_id, agent_type, seed, source in conn.execute(
            "SELECT run_id, agent_type, seed_ctx, parent_source FROM agent_runs WHERE session_id = ? "
            "OR (parent_run_id = ? AND parent_source = 'ext')", (sid, sid)):
        if run_id in runs:
            runs[run_id]["type"] = "ext-coder" if source == "ext" else (agent_type or "")
            if seed:
                runs[run_id]["seed"] = int(seed)
    seeds = {}
    for run_id, run in runs.items():
        if run_id != sid and run["seed"] > 0:
            seeds.setdefault(run["type"], []).append(run["seed"])
    total = sum(run["fresh"] + run["last_out"] for run in runs.values())
    total -= sum((len(v) - 1) * min(v) for v in seeds.values())
    return max(0, total)


def _write_work(sid):
    """The child's job (3.28.7 T20): :func:`session_work` from the ledger into ``state/sampler/work/<sid>.json``."""
    from . import db, limits
    # a failure keeps the last figures and is written anyway, so it is not re-queued on every refresh
    last = _read_json(_work_path(sid), None)
    work, gateway = _dig(last, "work"), _dig(last, "gateway")
    try:
        conn = db.connect(readonly=True)
        try:
            work = session_work(conn, sid)
            gateway = limits.session_gateway(conn, sid)     # 3.39.0: the Gateway line's running total
        finally:
            db.close(conn)
    except Exception as exc:
        _log("statusline.work_failed", sid=sid, err=repr(exc))
    try:
        fsutil.atomic_write_json(_work_path(sid), {"sid": sid, "work": work, "gateway": gateway, "ts": time.time()})
    except OSError as exc:
        _log("statusline.work_failed", sid=sid, err=repr(exc))


def _work_due(payload, sid, now):
    """True in a mod-on project when the session's work file is missing or BACKGROUND_TICK_S old."""
    if not _mod_on({"pa_json": _read_json(os.path.join(project_dir_of(payload), ".claude", "pa.json"), None)}):
        return False
    try:
        return not 0 <= now - os.path.getmtime(_work_path(sid)) < BACKGROUND_TICK_S
    except OSError:
        return True


def _line1(payload, ctx, cfg, sl, now):
    colors = sl["colors"]
    segments = []
    model = _text(_dig(payload, "model", "display_name")) or _text(_dig(payload, "model", "id"))
    effort = _text(_dig(payload, "effort", "level"))
    if model:
        segments.append(_seg(model, None, colors))
    if effort:
        segments.append(_seg(effort, EFFORT_COLORS.get(effort.lower(), CYAN), colors))

    used = _num(_dig(payload, "context_window", "used_percentage"), None)
    if used is None:
        remaining = _num(_dig(payload, "context_window", "remaining_percentage"), None)
        used = (100.0 - remaining) if remaining is not None else None
    total_in = _num(_dig(payload, "context_window", "total_input_tokens"), None)
    size = _num(_dig(payload, "context_window", "context_window_size"), None)
    if _mod_on(ctx):
        # 3.28.7 T20: the mod's main session calls no model; show the session's work instead
        work = _dig(_read_json(_work_path(ctx["sid"]), None), "work") if ctx.get("sid") else None
        segments.append(_seg("%s/∞" % (fmt_tokens(work) if work is not None else "—"), MAGENTA, colors))
    elif total_in is not None and size:
        ctx_text = "%s/%s" % (fmt_tokens(total_in), fmt_tokens(size))
        if used is None:
            segments.append(_seg(ctx_text, MAGENTA, colors))
        else:
            bar_plain, bar_painted = _bar(used, colors)
            segments.append(("%s %s" % (ctx_text, bar_plain), None,
                             "%s %s" % (_paint(ctx_text, MAGENTA, colors), bar_painted)))

    windows = windows_of(payload)
    # merge model_scoped windows from usage API cache when payload lacks them (T1.c4)
    if ctx is not None and not any(k.startswith("model_scoped:") for k in windows):
        api_windows = ctx.get("usage_api_windows") if isinstance(ctx, dict) else None
        if isinstance(api_windows, dict):
            for _ak, _av in api_windows.items():
                if _ak.startswith("model_scoped:") and isinstance(_av, dict):
                    windows[_ak] = _av
    seven = None                          # (segment index, base pieces, pace, resets_at, pct, duration)
    for key, label in (("five_hour", "5h"), ("seven_day", "7d")):
        window = windows.get(key)
        if not window:
            continue
        pct = window["pct"]
        pieces = [("%s %d%%" % (label, int(round(pct))), None)]   # usage reading: no colour (T10.c1)
        eta = fmt_eta(window.get("resets_at"), now)
        if eta:
            pieces.append(("%s %s" % (RESET_MARK, eta), DIM))
        # was: the 5h pace behind show.five_hour_pace (default off); retired with the per-part keys (issue #10)
        segments.append(_seg_of(pieces, colors))

    fable = _fable_window(windows)
    if fable:
        fpct = windows[fable]["pct"]
        # fable: label DIM, reading plain; no pace/severity colour (T22)
        segments.append(_seg_of([("fable", DIM), ("%d%%" % int(round(fpct)), None)], colors))
    return _join(_fit(segments, sl["max_width"], colors), colors)


# --------------------------------------------------------------------------- Pace line

def _left_color(per_day, sl):
    """GREEN at or above pace_left_green, YELLOW at or above pace_left_yellow, RED below.

    Colors the Pace line's ``/day left`` number (T10.c1)."""
    if per_day >= sl.get("pace_left_green", 14):
        return GREEN  # was LIGHT_BLUE
    if per_day >= sl.get("pace_left_yellow", 10):
        return YELLOW
    return RED


def _pace_rate_seg(number_text, suffix, number_color, colors):
    """A rate segment: the number in ``number_color``, the suffix DIM."""
    vis = "%s%s" % (number_text, suffix)
    if not colors:
        return (vis, None, vis)
    painted = "%s%s%s" % (_paint(number_text, number_color, True), RESET,
                          _paint(suffix, DIM, True))
    return (vis, None, painted)


def _line_pace(payload, ctx, cfg, sl, now):
    """Pace: 1.9x · 27%/day used · 10%/day left · N% fewer tokens than vanilla · lasts Mx longer."""
    colors = sl["colors"]
    if not sl["show"].get("pace_line", True):
        return ""
    windows = windows_of(payload)
    window = windows.get("seven_day")
    if not window:
        return ""
    pct = window["pct"]
    duration = _window_duration(cfg, "seven_day")
    resets = parse_epoch(window.get("resets_at"))
    # drop-aware real start (T21.1.1.1.1); None when resets_at is missing
    start = _window_start(resets, _account_seven_day(ctx), duration, now) if duration else None
    pace = _pace(window.get("resets_at"), pct, now, duration, started=start)
    parts = []
    if pace is not None:
        color = _pace_color(pace, sl)
        parts.append(_seg("%.1fx" % pace, color, colors))
    if resets is not None and duration:
        elapsed = now - start
        remaining = resets - now
        used, left = _day_rates(pct, start, resets, now)
        if (used is not None and elapsed > (resets - start) * 0.01 and pace is not None):
            num = "%d%%" % int(round(used))  # was pct / days begun (T21.1.1.1)
            parts.append(_pace_rate_seg(num, "/day used", _pace_color(pace, sl), colors))
        if remaining > 0:  # was remaining >= 21600 (6h guard, dropped T23)
            left_val = int(round(left))
            num = "%d%%" % left_val
            parts.append(_pace_rate_seg(num, "/day left", _left_color(left_val, sl), colors))
    if not parts:
        return ""
    # attach label to the first piece with a space, not a separator
    first = parts[0]
    label_seg = _seg("Pace:", DIM, colors)
    vis = "%s %s" % (label_seg[0], first[0])
    painted = "%s %s" % (label_seg[2], first[2])
    segments = [(vis, None, painted)] + parts[1:]
    # discount and multiplier: account 7d window scope (T1.c7); paid on the ledger price basis,
    # like the saving and the fit (fix-8)
    fold_idx = fold_seg = None
    if ctx is not None:
        summary = ctx.get("summary")
        account = _account_block(summary, ctx.get("account"))
        account_windows = account.get("windows") if account else None
        if isinstance(account_windows, dict):
            seven = account_windows.get("seven_day")
            if isinstance(seven, dict):
                paid = _num(seven.get("ledger_cost_in_window"), None)
                if paid is None:  # old summary data
                    paid = _num(seven.get("cost_in_window"), None)
                net = _num(seven.get("cost_saved_measured"), None)
                v = _vanilla_pieces(paid, net, True, colors)
                if v:
                    segments.append(v[0])
                    fold_idx = len(segments)
                    segments.append(v[1])
                    fold_seg = v[2]
    return _join(_fit_fold(segments, sl["max_width"], colors, fold_idx, fold_seg), colors)


# --------------------------------------------------------------------------- line 2 (retired)

def _line2(payload, ctx, cfg, sl, now):
    # was: the phase line; folded into the task block (T1.c1)
    colors = sl["colors"]
    status = ctx["status"] or {}
    plan = scan_phase_plan(ctx["phase_plan"])
    segments = []
    shrink = None

    generation = _text(status.get("generation"))
    if generation:
        segments.append(_seg(generation, CYAN, colors))

    phase = _text(status.get("phase")) or (plan["phase"] or "")
    phase_name = _text(status.get("phase_name")) or (plan["phase_name"] or "")
    if (phase or phase_name):
        segments.append(_seg(("Phase %s %s" % (phase, phase_name)).strip(), None, colors))
    # was: launch.json's Gen 3 mode label between phases (router/planner seeds), gone with Gen 3 (3.24 T9)

    task = _text(status.get("task"))
    if task:
        title = _text(status.get("task_title")) or _text(plan["titles"].get(task))
        text = ("%s %s" % (task, title)).strip()
        started = parse_epoch(status.get("started"))
        if started is not None:
            text = "%s %s %s" % (text, ARROW_BACK, fmt_elapsed(now - started))
        shrink = len(segments)
        segments.append(_seg(text, None, colors))

    run_id = _text(status.get("run_id")) or None
    agent, _live = _running_agent(ctx["running"], ctx["sid"], run_id)
    task_done = any(t["id"] == task and t["status"] == "done" for t in plan["tasks"])
    if agent and not task_done:
        # agent ctx figure dropped (T27): label, handoff mark, warm count only
        label = _agent_label(status, agent)
        if label:
            segments.append(_seg(label, CYAN, colors))
        if agent.get("handoff_fired"):
            segments.append(_seg(HANDOFF_MARK, YELLOW, colors))

    # window-gate pause (status.py window-gate): shown until the scheduled resume passes
    resume = parse_epoch(status.get("resume_at")) if _text(status.get("kind")) == "paused" else None
    if resume is not None and now < resume:
        # 3.38.0: a pause at the weekly limit names its day
        at, today = time.localtime(resume), time.localtime(now)
        day = "" if at[:3] == today[:3] else "%s %d, " % (time.strftime("%b", at), at.tm_mday)
        segments.append(_seg("paused until %s%s" % (day, time.strftime("%H:%M", at)), YELLOW, colors))

    warm = _warm_pings(ctx.get("project"), now, run_id)
    if warm:
        segments.append(_seg("warm ×%d" % warm, DIM, colors))

    if plan["total"]:
        segments.append(_seg("%d/%d" % (plan["done"], plan["total"]), None, colors))
    after = _run_order(plan["tasks"], task, most=1)       # 3.39.3: never the running task itself
    if after:
        segments.append(_seg("next %s" % after[0], DIM, colors))

    waiting = _text(status.get("waiting"))
    note = _text(status.get("note"))
    if not segments and (waiting or note):
        segments.append(_seg(waiting or note, DIM, colors))
    if not segments:
        return ""
    return _join(_fit(segments, sl["max_width"], colors, shrink), colors)


# --------------------------------------------------------------------------- line 3

def _account_block(summary, account):
    """``summary.accounts[account]``, or the summary's only account when ``account`` is unknown."""
    block = _dig(summary, "accounts", account) if account else None
    if not isinstance(block, dict):
        accounts = _dig(summary, "accounts")
        if isinstance(accounts, dict) and len(accounts) == 1:
            block = next(iter(accounts.values()))
    return block if isinstance(block, dict) else None


def _window_saved_segment(window, label, prefix_ok):
    """``~21% of 5h`` (ok) / ``≈21% of 5h`` (band) / ``— of 5h`` (none)."""
    if not isinstance(window, dict):
        return None
    quality = _text(window.get("fit_quality")).lower() or "none"
    pct = _num(window.get("pct_saved"), None)
    if quality == "none" or pct is None:
        return "%s of %s" % (DASH, label)
    mark = APPROX if quality == "band" else prefix_ok
    return "%s%d%% of %s" % (mark, int(round(pct)), label)


def _fable_saved_segment(windows):
    key = _fable_window(windows) if isinstance(windows, dict) else None
    if not key:
        return None
    window = windows.get(key) or {}
    quality = _text(window.get("fit_quality")).lower() or "none"
    pct = _num(window.get("pct_saved"), None)
    if quality == "none" or pct is None:
        return "fable %s" % DASH
    mark = APPROX if quality == "band" else "~"
    return "fable %s%d%%" % (mark, int(round(pct)))


def _live_saved(running, sid):
    """Σ ``saved_live_usd`` of this session's running agents (design §B.2)."""
    session = _dig(running, "sessions", sid)
    if not isinstance(session, dict):
        return 0.0, False
    agents = session.get("agents")
    if not isinstance(agents, dict):
        return 0.0, bool(session.get("expert"))
    total = 0.0
    for entry in agents.values():
        if isinstance(entry, dict):
            total += _num(entry.get("saved_live_usd"), 0.0) or 0.0
    return total, bool(agents) or bool(session.get("expert"))


def _project_key(path):
    """Normalize a session's ``project``/``cwd`` path into the ``summary.json``
    ``projects`` key (T12); mirrors ``pa.summary._project_key`` and
    ``pa.savings._norm_project`` (kept a separate three-line copy so this module's
    imports stay ``os, sys, time`` on the hot path)."""
    text = str(path or "").strip()
    if not text:
        return None
    return os.path.normcase(os.path.normpath(text))


def _project_use_text(pct, quality, label):
    """``12% of 5h`` (a fit exists) or ``— of 5h`` (none) -- no quality mark (T12):
    the project's usage share is a plain number, the ``~``/``≈`` marks stay on the
    account's own saved-share segments (line 4)."""
    if pct is None or (_text(quality) or "none").lower() == "none":
        return "%s of %s" % (DASH, label)
    return "%d%% of %s" % (int(round(pct)), label)


def _saved_pct_text(saved_by_window, account_windows):
    """``(3% of 5h · 1% of 7d)`` -- saved dollars as usage percent through the fit.

    ``saved_by_window``: a number (used for all windows) or ``{window: usd}``.
    Omits a window whose fit_quality is ``"none"`` or whose saved amount is <= 0.
    """
    parts = []
    if not isinstance(account_windows, dict):
        return ""
    for key, label in (("five_hour", "5h"), ("seven_day", "7d")):
        win = account_windows.get(key)
        if not isinstance(win, dict):
            continue
        quality = (_text(win.get("fit_quality")) or "none").lower()
        ppd = _num(win.get("pct_per_dollar"), None)
        if quality == "none" or ppd is None:
            continue
        if isinstance(saved_by_window, dict):
            usd = _num(saved_by_window.get(key), None)
        else:
            usd = _num(saved_by_window, None)
        if usd is None or usd <= 0:
            continue
        pct = usd * ppd * 100.0
        parts.append("%d%% of %s" % (int(round(pct)), label))
    if not parts:
        return ""
    return "(%s)" % " · ".join(parts)


def _line_project(payload, ctx, cfg, sl, now):
    """Project: x/y of 5h · x/y of 7d · month ~Xw/Yw · lifetime ~Xw/Yw · N% fewer · lasts Mx longer."""
    colors = sl["colors"]
    segments = []
    summary = ctx["summary"]
    account = _account_block(summary, ctx["account"])
    account_windows = account.get("windows") if account else None
    pkey = _project_key(ctx.get("project"))
    project = _dig(summary, "projects", pkey) if pkey else None
    if not isinstance(project, dict):
        return ""                         # no project data -> skip the line entirely
    proj_windows = project.get("windows") or {}
    by_account = project.get("by_account")
    acct_slice = by_account.get(ctx.get("account")) if isinstance(by_account, dict) else None

    # windowed pairs: x = this account's usage share, y = this account's own saved share (T10, fix-7)
    if isinstance(account_windows, dict) and account_windows:
        first = True
        for key, label in (("five_hour", "5h"), ("seven_day", "7d")):
            if key not in account_windows:
                continue
            pw = proj_windows.get(key) or {}
            # usage: this account's apportioned share (T10); fall back to cost through fit
            # when by_account is absent (backward compat with old summary data)
            x_pct = None
            if isinstance(acct_slice, dict):
                x_raw = _num((acct_slice.get("pct_used") or {}).get(key), None)
                if x_raw is not None:
                    x_pct = int(round(x_raw))
            elif not isinstance(by_account, dict):
                cu = _num(pw.get("cost_used"), None)
                x_pct = _cost_as_pct(cu, account_windows, key)
            # savings: this account's own saved in its window, through its fit (fix-7); fall
            # back to the project's net_saved when by_account is absent (old summary data)
            if isinstance(acct_slice, dict):
                ns = _num((acct_slice.get("cost_saved_measured") or {}).get(key), None)
            elif not isinstance(by_account, dict):
                ns = _num(pw.get("net_saved"), None)
            else:
                ns = None
            y_pct = _cost_as_pct(ns, account_windows, key) if ns and ns > 0 else None
            if x_pct is None and y_pct is None:
                continue
            x_str = "%d%%" % x_pct if x_pct is not None else DASH
            y_str = "%d%%" % y_pct if y_pct is not None else DASH
            seg = _xy_seg(x_str, y_str, " of %s" % label, colors)
            if first:
                label_seg = _seg("Project:", DIM, colors)
                vis = "%s %s" % (label_seg[0], seg[0])
                painted = "%s %s" % (label_seg[2], seg[2])
                segments.append((vis, None, painted))
                first = False
            else:
                segments.append(seg)

    # month and lifetime in weeks of allowance (T1.c7): the summary's per-window weeks (fix-9);
    # a weeks segment that comes first carries the "Project:" label (fix-9.c2)
    for show_key, blk, name in (
            ("project_month", project.get("period") if isinstance(project, dict) else None, "month"),
            ("project_lifetime", project.get("lifetime") if isinstance(project, dict) else None,
             "lifetime")):
        if (name == "month" and isinstance(blk, dict)
                and ctx.get("account") in (blk.get("unknown_accounts") or ())):
            blk = {"unknown": True}                         # 3.11 T9: the active account has no renewal day
        seg = _weeks_piece(blk, name, colors)
        if seg and not segments:
            label_seg = _seg("Project:", DIM, colors)
            seg = ("%s %s" % (label_seg[0], seg[0]), None, "%s %s" % (label_seg[2], seg[2]))
        if seg:
            segments.append(seg)
    lifetime = project.get("lifetime") if isinstance(project, dict) else None

    # discount and multiplier: project lifetime scope (T1.c7)
    fold_idx = fold_seg = None
    if isinstance(lifetime, dict):
        lt_cost = _num(lifetime.get("cost_used"), None)
        lt_saved = _num(lifetime.get("cost_saved_measured"), None)
        v = _vanilla_pieces(lt_cost, lt_saved, False, colors)
        if v:
            if not segments:
                label_seg = _seg("Project:", DIM, colors)
                vis = "%s %s" % (label_seg[0], v[0][0])
                painted = "%s %s" % (label_seg[2], v[0][2])
                segments.append((vis, None, painted))
            else:
                segments.append(v[0])
            fold_idx = len(segments)
            segments.append(v[1])
            fold_seg = v[2]

    # multi-account marker (T10); 3.32.9: its text without a "· " of its own (the join adds one: "· · 2 accounts")
    if isinstance(by_account, dict) and len(by_account) > 1:
        if segments:
            segments.append(_seg("%d accounts" % len(by_account), DIM, colors))

    if not segments:
        return ""
    return _join(_fit_fold(segments, sl["max_width"], colors, fold_idx, fold_seg), colors)


def _cost_as_pct(cost, account_windows, wkey):
    """Cost as usage percent of a window through the fit, or None."""
    if not isinstance(account_windows, dict) or cost is None or cost <= 0:
        return None
    win = account_windows.get(wkey)
    if not isinstance(win, dict):
        return None
    ppd = _num(win.get("pct_per_dollar"), None)
    quality = (_text(win.get("fit_quality")) or "none").lower()
    if quality == "none" or ppd is None:
        return None
    return int(round(cost * ppd * 100.0))


def _xy_seg(x_str, y_str, suffix, colors):
    """Segment for ``x/y of Xh``: x white, y LIGHT_BLUE (was GREEN), suffix DIM."""
    vis = "%s/%s%s" % (x_str, y_str, suffix)
    if not colors:
        return (vis, None, vis)
    painted = "%s%s%s%s%s" % (x_str, RESET, _paint("/%s" % y_str, LIGHT_BLUE, True),
                              RESET, _paint(suffix, DIM, True))
    return (vis, None, painted)


def _vanilla_pieces(paid, net, full_text, colors, approx=""):
    """Discount and multiplier segments for the vanilla comparison.

    Returns ``(discount_seg, mult_seg, mult_fold_seg)`` or None when net <= 0 or
    paid == 0.  ``full_text`` selects 'fewer tokens than vanilla' vs 'fewer'.
    """
    if not paid or paid <= 0 or net is None or net <= 0:
        return None
    discount = int(round(100.0 * net / (paid + net)))
    mult = (paid + net) / paid
    d_num = "%s%d%%" % (approx, discount)
    d_suffix = " fewer tokens than vanilla" if full_text else " fewer"
    d_seg = _pace_rate_seg(d_num, d_suffix, LIGHT_BLUE, colors)  # was GREEN
    m_num = "%.1fx" % mult
    m_vis = "lasts %s longer" % m_num
    if not colors:
        m_seg = (m_vis, None, m_vis)
    else:
        m_seg = (m_vis, None,
                 "%s%s%s" % (_paint("lasts ", DIM, True),
                             _paint(m_num, LIGHT_BLUE, True),  # was GREEN
                             _paint(" longer", DIM, True)))
    m_fold = _seg("(%s)" % m_num, LIGHT_BLUE, colors)  # was GREEN
    return d_seg, m_seg, m_fold


def _vanilla_dash(colors):
    """``— fewer`` / ``lasts — longer`` / ``(—)``: the vanilla pieces when no savings figure is known (T11.1)."""
    d_seg = _pace_rate_seg(DASH, " fewer", LIGHT_BLUE, colors)
    m_vis = "lasts %s longer" % DASH
    if not colors:
        m_seg = (m_vis, None, m_vis)
    else:
        m_seg = (m_vis, None,
                 "%s%s%s" % (_paint("lasts ", DIM, True), _paint(DASH, LIGHT_BLUE, True),
                             _paint(" longer", DIM, True)))
    return d_seg, m_seg, _seg("(%s)" % DASH, LIGHT_BLUE, colors)


def _weeks_piece(blk, name, colors, cost_key="cost_used"):
    """``<name> ~Xw/Yw`` from ``blk``'s ``weeks_used``/``weeks_saved`` (fix-9: each seven-day
    instance at its own rate), ``≈`` when ``unrated_usd`` exceeds 10% of ``blk[cost_key]``;
    None when the fields are absent (old summary data), never today's rate."""
    if not isinstance(blk, dict):
        return None
    if blk.get("unknown"):                                  # 3.11 T9: no renewal day, no month
        label_s = _seg(name, DIM, colors)
        return ("%s %s" % (label_s[0], DASH), None, "%s %s" % (label_s[2], DASH))
    wu = _num(blk.get("weeks_used"), None)
    if wu is None or wu <= 0:
        return None
    ws = _num(blk.get("weeks_saved"), None)
    unrated = _num(blk.get("unrated_usd"), 0.0) or 0.0
    cost = _num(blk.get(cost_key), 0.0) or 0.0
    mark = APPROX if cost > 0 and unrated > 0.1 * cost else "~"
    uw = "%s%.1fw" % (mark, wu)
    if ws is not None and ws > 0:
        seg = _xy_seg(uw, "%.1fw" % ws, "", colors)
    else:
        seg = _seg(uw, None, colors)
    label_s = _seg(name, DIM, colors)
    return ("%s %s" % (label_s[0], seg[0]), None, "%s %s" % (label_s[2], seg[2]))


def _fit_fold(segments, max_width, colors, fold_idx=None, fold_seg=None):
    """``_fit`` with one foldable segment: compress it before dropping others."""
    if max_width <= 0 or _visible(segments) <= max_width:
        return segments
    segments = list(segments)
    if fold_idx is not None and fold_seg is not None and 0 <= fold_idx < len(segments):
        segments[fold_idx] = fold_seg
        if _visible(segments) <= max_width:
            return segments
    while len(segments) > 1 and _visible(segments) > max_width:
        segments.pop()
    if _visible(segments) > max_width and segments:
        text, color, _painted = segments[0]
        segments[0] = _seg(text[:max(max_width - 1, 1)] + "…", color, colors)
    return segments


def _flag_savings_missing(project, sid, detail, now):
    """Read-modify-write ``<project>/.run/health.json`` key ``savings_missing`` (T11.1).

    Other top-level keys are kept; ``since`` (and the reader's ``hook_repair``/``row``)
    survive while the flagged session is the same.
    """
    path = os.path.join(project, ".run", "health.json")
    doc = fsutil.read_json(path, None)
    doc = doc if isinstance(doc, dict) else {}
    prev = doc.get("savings_missing")
    same = isinstance(prev, dict) and prev.get("session") == sid
    since = _num(prev.get("since"), None) if same else None
    doc["savings_missing"] = {
        "session": sid, "since": since if since is not None else float(now), "detail": detail,
        "hook_repair": prev.get("hook_repair") if same else None,
        "row": prev.get("row") if same else None}
    fsutil.atomic_write_text(path, json.dumps(doc, indent=2, sort_keys=True) + "\n")


def _repair_cooling(sid, cfg, now):
    """True while the sid's last repair is inside ``summary.session_rebuild_cooldown_s``."""
    cooldown = _cfg_num(cfg, "summary.session_rebuild_cooldown_s", 60)
    stamp = paths.state_path("session_rebuild", "%s.stamp" % sid)
    try:
        with open(stamp, encoding="utf-8") as fh:
            last = _num(fh.readline().strip(), None)      # line 2: the ledger signature (T10)
    except OSError:
        last = None
    return last is not None and 0 <= now - last < cooldown


def _repair_due(sid, summary, cfg, now):
    """The sampler's cheap check (3.24 T9): no ``sessions[sid].windows``, a ledger exists, and
    the cooldown has passed -> the child runs :func:`_repair_session`.  No sqlite here."""
    row = _dig(summary, "sessions", sid) if sid else None
    if not sid or (isinstance(row, dict) and "windows" in row):
        return False
    try:
        return os.path.isfile(paths.db_path()) and not _repair_cooling(sid, cfg, now)
    except Exception:
        return False


def _repair_session(ctx, cfg, now):
    """The background child's repair (T11.1; render-time until 3.24 T9): no
    ``sessions[sid].windows`` in summary.json but the
    ledger has cost for this sid -> ``summary.rebuild(sessions_only=True)`` and re-read,
    at most once per sid per ``summary.session_rebuild_cooldown_s``, and only when the sid's
    ledger rows changed since the last try (3.24 T10: an aged-out session re-ran the ~80 s
    rebuild every cooldown); a block still missing
    after the rebuild writes the ``savings_missing`` health flag.  Never raises.
    """
    sid = ctx.get("sid")
    row = _dig(ctx.get("summary"), "sessions", sid) if sid else None
    if not sid or (isinstance(row, dict) and "windows" in row):
        return
    try:
        if not os.path.isfile(paths.db_path()):
            return
        if _repair_cooling(sid, cfg, now):
            return
        stamp = paths.state_path("session_rebuild", "%s.stamp" % sid)
        try:
            with open(stamp, encoding="utf-8") as fh:
                last_sig = (fh.read().splitlines() + ["", ""])[1].strip()
        except OSError:
            last_sig = ""
        from . import db
        from . import summary as summary_mod

        conn = db.connect(create=False)
        try:
            crow = conn.execute("SELECT COALESCE(SUM(cost_usd), 0), COUNT(*), MAX(ts) FROM turns "
                                "WHERE session_id=?", (sid,)).fetchone()
            ledger_cost = float(crow[0] or 0.0) if crow else 0.0
            srow = conn.execute("SELECT cost_usd FROM sessions WHERE session_id=?",
                                (sid,)).fetchone()
            if srow and _num(srow[0], None):
                ledger_cost = max(ledger_cost, float(srow[0]))
            sig = "%.6f %s %s" % (ledger_cost, crow[1] if crow else 0, crow[2] if crow else None)
            fsutil.atomic_write_text(stamp, "%.3f\n%s\n" % (now, sig))
            if ledger_cost <= 0 or sig == last_sig:     # once per change, not once per cooldown
                return
            doc = summary_mod.rebuild(conn, cfg, sessions_only=True)
        finally:
            db.close(conn)
        if not isinstance(doc, dict):
            fsutil.atomic_write_text(stamp, "%.3f\n" % now)    # a failed rebuild retries next cooldown
            doc = _read_json(paths.summary_path(), None)
        ctx["summary"] = doc
        if not ctx.get("account"):
            ctx["account"] = _dig(doc, "sessions", sid, "account") or ctx.get("account")
        row = _dig(doc, "sessions", sid)
        _log("statusline.session_rebuild", sid=sid, ok=isinstance(row, dict) and "windows" in row)
        if not (isinstance(row, dict) and "windows" in row):
            _flag_savings_missing(ctx["project"], sid,
                                  "no windows block after rebuild; ledger cost $%.2f" % ledger_cost,
                                  now)
    except Exception as exc:
        _log("statusline.session_repair_failed", sid=sid, err=repr(exc))


def _line_session(payload, ctx, cfg, sl, now):
    """Session: x/y of 5h · x/y of 7d [· total ~Xw/Yw] [· $cost/$saved] · N% fewer · lasts Mx longer."""
    colors = sl["colors"]
    segments = []
    # T11.1's repair of a missing sessions[sid].windows runs in the sampler's child (3.24 T9)
    summary = ctx["summary"]
    account = _account_block(summary, ctx["account"])
    account_windows = account.get("windows") if account else None

    cost = _num(_dig(payload, "cost", "total_cost_usd"), None)
    session_row = _dig(summary, "sessions", ctx["sid"]) or {}
    live, expert_running = _live_saved(ctx["running"], ctx["sid"])
    approx = "~" if expert_running else ""

    # windowed pairs from per-session data in summary (T1.c7)
    session_windows = session_row.get("windows") or {}
    no_block = "windows" not in session_row  # T11.1: no entry / no windows -> y and fewer/lasts print DASH
    if no_block and cost is not None and cost > 0:
        # summary.patch_session (SessionStart, pa/summary.py) writes account/started/
        # cost but no windows; until the first full rebuild this session's whole cost
        # sits inside the account's current windows, so approximate cost_used from the
        # session-wide cost (net_saved 0: the live-provisional add below still carries
        # the running savings) -- but only for a window that had already started by
        # the time this session did (T7.c2).
        started = _num(session_row.get("started"), None)
        fallback = {}
        for wkey in ("five_hour", "seven_day"):
            win = account_windows.get(wkey) if isinstance(account_windows, dict) else None
            w_started = _num(win.get("started_at"), None) if isinstance(win, dict) else None
            if w_started is None or started is None or w_started <= started:
                fallback[wkey] = {"cost_used": cost, "net_saved": 0.0}
        session_windows = fallback
    if isinstance(account_windows, dict):
        first = True
        for wkey, wlabel in (("five_hour", "5h"), ("seven_day", "7d")):
            sw = session_windows.get(wkey) or {}
            cu = _num(sw.get("cost_used"), None)
            ns = _num(sw.get("net_saved"), None)
            ns_windowed = ns
            if ns is not None and not no_block:
                ns = ns + live                    # add live provisional (not without a windows block, T11.1)
            x_pct = _cost_as_pct(cu, account_windows, wkey)
            y_pct = _cost_as_pct(ns, account_windows, wkey) if ns and ns > 0 and not no_block else None
            if y_pct == 0 and not ns_windowed:
                y_pct = None                      # live-only y rounding to 0 prints DASH, never 0% (T11.1)
            aw = account_windows.get(wkey)
            ledger_cost = _num(aw.get("ledger_cost_in_window"), None) if isinstance(aw, dict) else None
            # 3.32.8: the account's cost summed with the session's, when the summary has it: the windows group
            # above is rebuilt only when the usage reading changes, so it lags the session's own sum
            same_time = _num(sw.get("account_cost_used"), None)
            if same_time is not None:
                ledger_cost = same_time
            if cu is not None and ledger_cost is not None and cu > ledger_cost + 1e-5:
                # session cost above its account's window cost: mixed accounts or windows (C0079). 3.32.6: past
                # rounding: the session's cost is stored to 6 places, the account's not, so a session that is its
                # window's only spend rounded up by a hair and printed ?/? (WSL bfm-decomp: 3.943309 vs 3.9433086)
                xy = ("?", "?")
            elif x_pct is None and y_pct is None:
                continue
            else:
                xy = ("%d%%" % x_pct if x_pct is not None else DASH,
                               "%d%%" % y_pct if y_pct is not None else DASH)
            x_str, y_str = xy
            seg = _xy_seg(x_str, y_str, " of %s" % wlabel, colors)
            if first:
                label_seg = _seg("Session:", DIM, colors)
                vis = "%s %s" % (label_seg[0], seg[0])
                painted = "%s %s" % (label_seg[2], seg[2])
                segments.append((vis, None, painted))
                first = False
            else:
                segments.append(seg)

    # straddle piece: total ~Xw/Yw when session predates the 7d window (T1.c7); the session
    # entry's per-window weeks (fix-9.c2), skipped without them
    # was _weeks(cost, _ppd_7d(account_windows)): earlier weeks shown in today's weeks
    if isinstance(account_windows, dict):
        seven = account_windows.get("seven_day")
        if isinstance(seven, dict):
            t0 = seven.get("started_at")
            session_started = _num(session_row.get("started"), None)
            if session_started is None:
                session_started = parse_epoch(_dig(ctx.get("status"), "started"))
            if t0 is not None and session_started is not None and session_started < t0:
                seg = _weeks_piece(session_row, "total", colors, cost_key="cost_usd")
                if seg:
                    vis, painted = seg[0], seg[2]
                    if not segments:
                        label_seg = _seg("Session:", DIM, colors)
                        vis = "%s %s" % (label_seg[0], vis)
                        painted = "%s %s" % (label_seg[2], painted)
                    segments.append((vis, None, painted))

    # was: $cost/$net behind show.dollars (default off, T1.c7); retired with the per-part keys (issue #10)

    # discount and multiplier: the session's cost and savings in its account's seven-day window, the
    # x/y of 7d beside them. Was the whole session's saved_net over Claude Code's cost.total_cost_usd,
    # which restarts at 0 on a /login or a restart: bfm read 95% fewer, 18.5x for 64%, 2.8x (3.32.23)
    fold_idx = fold_seg = None
    sw7 = session_windows.get("seven_day") or {}
    paid = _num(sw7.get("cost_used"), None)
    measured = _num(sw7.get("net_saved"), None)
    saved = (measured or 0.0) + live
    v = None if no_block else _vanilla_pieces(paid, saved, False, colors, approx)
    spent = (cost is not None and cost > 0) or (paid is not None and paid > 0)
    if spent and (no_block or (not measured and (
            v is None or int(round(100.0 * saved / (paid + saved))) == 0))):
        v = _vanilla_dash(colors)  # no windows block, or live-only rounding to 0% fewer (T11.1)
    if v:
        if not segments:
            label_seg = _seg("Session:", DIM, colors)
            vis = "%s %s" % (label_seg[0], v[0][0])
            painted = "%s %s" % (label_seg[2], v[0][2])
            segments.append((vis, None, painted))
        else:
            segments.append(v[0])
        fold_idx = len(segments)
        segments.append(v[1])
        fold_seg = v[2]

    if not segments:
        return ""
    if _mod_on(ctx):        # 3.32 B8: the project's drive, the line's last word
        segments.append(_seg("coop" if ctx["pa_json"].get("drive") == "coop" else "autopilot", DIM, colors))
    return _join(_fit_fold(segments, sl["max_width"], colors, fold_idx, fold_seg), colors)


EXT_LIVE_STALE_S = 180   # a running external coder's tally beats every 30 s: an older one is a dead launcher's


def _line_external(ext, cfg, now=None):
    """3.3: ``External · 2.1M tokens · $0.04 spent · $49.97 left`` (3.36.14: no LEAK segment, the check is gone).

    ``ext``: the launcher's ``<root>/.run/mod/<sid>/ext.json``; ``cfg``: the merged statusline
    config (:func:`sl_config`). The finished runs' totals plus each running coder's tally so far
    (``live``, 3.30), so the line shows from the first external start; ``""`` without the file or
    with neither."""
    if not isinstance(ext, dict):
        return ""
    now = time.time() if now is None else now
    live = [v for v in (ext.get("live") if isinstance(ext.get("live"), dict) else {}).values()
            if isinstance(v, dict) and now - (_num(v.get("at"), 0) or 0) < EXT_LIVE_STALE_S]
    if not _num(ext.get("runs"), 0) and not live:
        return ""
    colors = cfg["colors"]
    usd = (_num(ext.get("usd"), 0.0) or 0.0) + sum(_num(v.get("usd"), 0.0) or 0.0 for v in live)
    tokens = (_num(ext.get("tokens"), 0) or 0) + sum(_num(v.get("tokens"), 0) or 0 for v in live)
    segments = [_seg("External", DIM, colors),
                _seg("%s tokens" % fmt_tokens(tokens), None, colors),
                _seg("%s spent" % fmt_money(usd, 3 if usd < 0.10 else 2), None, colors)]
    keys = ext.get("key")
    if isinstance(keys, dict) and keys:
        left = [_num(k.get("limit_remaining"), None) if isinstance(k, dict) else None
                for k in keys.values()]
        text = "no cap" if any(v is None for v in left) else "%s left" % fmt_money(sum(left))
        segments.append(_seg(text, None, colors))
    return _join(segments, colors)


EXTERNAL_PAGE = "https://github.com/Druthulu/ProjectArchitect/wiki/External-coders"


def _line_gateway(ctx, cfg):
    """3.39.0 (GitHub #32): ``Gateway · 2.4M tokens``: what this session's replies under a model that isn't Claude used, its
    agents' too, from the start of the session (as External's).  Tokens alone: such a model's price and limits are the
    gateway's own.  ``""`` with none."""
    tokens = _num(ctx.get("gateway"), 0) or 0
    if not tokens > 0:
        return ""
    colors = cfg["colors"]
    return _join([_seg("Gateway", BRIGHT_MAGENTA, colors), _seg("%s tokens" % fmt_tokens(tokens), None, colors)], colors)


def _lines_credits(ctx, cfg, now):
    """3.38.0 (GitHub #33): ``Anthropic Usage Credits · 3.1M tokens · $4.20 spent · $40.00 monthly limit`` while credits pay, and under
    it, unless this session has external coders already, where the same coding costs less.

    The cost is ours, from API prices, since the limit was used up.  ``$15.80 left`` stands in place of the monthly limit when
    Anthropic reports a balance (3.38.1)."""
    doc = ctx.get("credits") or {}
    if not (_num(doc.get("until"), 0) or 0) > now or not (_num(doc.get("usd"), 0) or 0) > 0 \
            or _account_key(doc.get("account")) != _account_key(ctx.get("account")):
        return []
    colors = cfg["colors"]
    segments = [_seg("Anthropic Usage Credits", YELLOW, colors),
                _seg("%s tokens" % fmt_tokens(doc.get("tokens") or 0), None, colors),
                _seg("%s spent" % fmt_money(doc["usd"]), None, colors)]
    money = _text(doc.get("currency")) or "USD"
    for key, word in (("left", "left"), ("limit", "monthly limit")):
        amount = _num(doc.get(key), None)
        if amount is not None:
            segments.append(_seg("%s %s" % (fmt_money(amount) if money == "USD" else "%.2f %s" % (amount, money), word), None, colors))
            break
    out = [_join(segments, colors)]
    if not _line_external(ctx.get("ext"), cfg, now):
        out.append(_paint("External coders cost about 4 to 30 times less in our bench: %s" % EXTERNAL_PAGE, DIM, colors))
    return out


# --------------------------------------------------------------------------- line 4

def _line3(payload, ctx, cfg, sl, now):
    """The ``--line3`` output: Pace, Session, Project, Account on separate lines."""
    parts = []
    pace = _line_pace(payload, ctx, cfg, sl, now)
    if pace:
        parts.append(pace)
    s = _line_session(payload, ctx, cfg, sl, now)
    if s:
        parts.append(s)
    p = _line_project(payload, ctx, cfg, sl, now)
    if p:
        parts.append(p)
    a = _line4(payload, ctx, cfg, sl, now)
    if a:
        parts.append(a)
    return "\n".join(parts) if parts else ""


def _line4(payload, ctx, cfg, sl, now):
    """Account: x/~y of 5h · x/~y of 7d · month ~Xw/Yw · lifetime ~Xw/Yw · N% fewer · lasts Mx longer."""
    colors = sl["colors"]
    segments = []
    summary = ctx["summary"]
    account = _account_block(summary, ctx["account"])
    windows = account.get("windows") if account else None

    # x = meter pct repeated, y = savings pct (fitted, marked ~)
    if isinstance(windows, dict):
        first = True
        for key, label in (("five_hour", "5h"), ("seven_day", "7d")):
            win = windows.get(key)
            if not isinstance(win, dict):
                continue
            # x = the meter's own reading
            pct_last = _num(win.get("pct_last"), None)
            x_str = "%d%%" % int(round(pct_last)) if pct_last is not None else DASH
            # y = savings pct (fitted), marked with ~
            quality = (_text(win.get("fit_quality")) or "none").lower()
            pct_saved = _num(win.get("pct_saved"), None)
            if quality == "none" or pct_saved is None:
                y_str = DASH
            else:
                mark = APPROX if quality == "band" else "~"
                y_str = "%s%d%%" % (mark, int(round(pct_saved)))
            seg = _xy_seg(x_str, y_str, " of %s" % label, colors)
            if first:
                label_seg = _seg("Account:", DIM, colors)
                vis = "%s %s" % (label_seg[0], seg[0])
                painted = "%s %s" % (label_seg[2], seg[2])
                segments.append((vis, None, painted))
                first = False
            else:
                segments.append(seg)

    # month and lifetime in weeks of allowance (T1.c7): the summary's per-window weeks (fix-9.c2)
    # was _weeks(cost, _ppd_7d(windows)): earlier weeks shown in today's weeks
    if account:
        seg = _weeks_piece(account.get("period"), "month", colors)
        if seg:
            segments.append(seg)

    lifetime = account.get("lifetime") if account else None
    seg = _weeks_piece(lifetime, "lifetime", colors)
    if seg:
        segments.append(seg)

    # discount and multiplier: account lifetime scope (T1.c7)
    fold_idx = fold_seg = None
    if isinstance(lifetime, dict):
        lt_cost = _num(lifetime.get("cost_used"), None)
        lt_saved = _num(lifetime.get("cost_saved_measured"), None)
        v = _vanilla_pieces(lt_cost, lt_saved, False, colors)
        if v:
            segments.append(v[0])
            fold_idx = len(segments)
            segments.append(v[1])
            fold_seg = v[2]

    if not segments:
        return ""
    return _join(_fit_fold(segments, sl["max_width"], colors, fold_idx, fold_seg), colors)


# --------------------------------------------------------------------------- line 5

def _tier_reminder(project, now):
    """The tier's name while :func:`pa.tiers.remind` says so; one exists check for every other render."""
    if not project or not os.path.isfile(os.path.join(project, ".run", "mod", "tier.json")):
        return ""
    try:
        from . import tiers
        return tiers.remind(project, now)
    except Exception:
        return ""


def _line5(payload, ctx, cfg, sl, now):
    """The alerts (T12, moved from line 4): waiting-on-you flags, model fallback, disk low."""
    colors = sl["colors"]
    sid = ctx["sid"]
    items = []

    waiting = _read_json(paths.waiting_path(sid), None) if sid else None
    kind = agent = ""
    if isinstance(waiting, dict):
        kind = _text(waiting.get("kind") or waiting.get("reason") or waiting.get("what"))
        agent = _text(waiting.get("agent") or waiting.get("agent_type"))
    elif isinstance(waiting, str):
        kind = _text(waiting)
    low = kind.lower()
    if "replan" in low:
        items.append(_seg(FLAG + " waiting on you: REPLAN.md", BOLD_YELLOW, colors))
    elif "review" in low:
        items.append(_seg(FLAG + " waiting on you: REVIEW.md", BOLD_YELLOW, colors))
    elif kind:
        text = FLAG + " waiting on you: question"
        if agent:
            text += " (%s)" % agent
        items.append(_seg(text, BOLD_YELLOW, colors))

    if not items:
        started = parse_epoch(_dig(ctx["status"], "started")) if ctx["status"] else None
        if started is None:
            started = parse_epoch(_dig(ctx["summary"], "sessions", sid, "started")) if sid else None
        for name, path in (("REPLAN.md", ctx["paths"]["replan"]),
                           ("REVIEW.md", ctx["paths"]["review"])):
            stamp = fsutil.mtime(path)
            if stamp and (started is None or stamp >= started):
                items.append(_seg(FLAG + " waiting on you: " + name, BOLD_YELLOW, colors))
                break

    # 3.37.5: for a day after a change to a Claude subscription tier without a ladder, or until one is set (pa/tiers.py)
    tier = _tier_reminder(ctx.get("project"), now)
    if tier:
        items.append(_seg("Claude subscription tier: %s \u00b7 no ladder set, recommended models in use \u00b7 tell Claude to set one"
                          % tier, YELLOW, colors))

    alerts = _dig(ctx["summary"], "alerts")
    if isinstance(alerts, list):
        for alert in alerts:
            if not isinstance(alert, dict):
                continue
            if _text(alert.get("session_id")) != sid:
                continue
            if "model" not in _text(alert.get("kind")).lower():
                continue
            # a fallback alert is shown only while it still holds (the session still runs on the
            # wrong model) and only for an hour after it was recorded; resolved ones stay in the
            # ledger for reports but leave the statusline
            main_agent = _text(_dig(payload, "agent", "name"))
            if _text(alert.get("agent")) == main_agent and _mismatch(payload, cfg) is None:
                continue                      # about this main thread, and no longer true
            age = parse_epoch(alert.get("ts"))
            if age is not None and now - age > 3600:
                continue
            detail = "%s expected %s, ran on %s" % (
                _text(alert.get("agent")) or _text(alert.get("agent_type")) or "agent",
                _text(alert.get("expected")) or "?", _text(alert.get("seen")) or "?")
            items.append(_seg("%s model fallback: %s" % (WARN, detail), BOLD_RED, colors))
            break

    # memory_linked (T5): the SessionStart hook linked the memory dir; the index loads next start
    if isinstance(alerts, list):
        for alert in alerts:
            if not isinstance(alert, dict) or _text(alert.get("kind")) != "memory_linked":
                continue
            if _text(alert.get("session_id")) != sid:
                continue
            age = parse_epoch(alert.get("ts"))
            if age is not None and now - age > 3600:
                continue
            items.append(_seg("%s memory linked: restart the session to load the index" % WARN,
                              BOLD_YELLOW, colors))
            break

    if os.path.exists(paths.state_path("disk_low")):
        items.append(_seg("%s ledger: disk low" % WARN, BOLD_RED, colors))

    # seed_growth alert (T10): expert seed max over seed.max_tokens
    pkey = _project_key(ctx.get("project"))
    if pkey and isinstance(alerts, list):
        for alert in alerts:
            if not isinstance(alert, dict):
                continue
            if _text(alert.get("kind")) != "seed_growth":
                continue
            if _project_key(alert.get("project")) != pkey:
                continue
            parts = []
            for s in (alert.get("suspects") or []):
                if isinstance(s, dict):
                    sz = s.get("size", 0)
                    parts.append("%s %s" % (s.get("path", "?"), fmt_tokens(sz) if sz else "0"))
            detail = "seed growth: median %dk max %dk" % (
                int((alert.get("median") or 0) / 1000),
                int((alert.get("max") or 0) / 1000))
            if parts:
                detail += " (%s)" % ", ".join(parts[:3])
            items.append(_seg("%s %s" % (WARN, detail), BOLD_RED, colors))
            break

    if not items:
        return ""
    return _join(_fit(items, sl["max_width"], colors), colors)


# --------------------------------------------------------------------------- task block

GLYPH_RUNNING = "▶"      # ▶
GLYPH_DONE = "✓"         # ✓
GLYPH_QUEUED = "·"       # ·
GLYPH_BLOCKED = "✗"      # ✗
GLYPH_NEXT = "▸"         # ▸
GLYPH_SUPERSEDED = "↷"   # ↷ reopened/moved: a normal terminal state (3.10 T25)

_TASK_GLYPHS = {
    "done": GLYPH_DONE, "next": GLYPH_NEXT, "queued": GLYPH_QUEUED,
    "blocked": GLYPH_BLOCKED, "running": GLYPH_RUNNING,
    "superseded": GLYPH_SUPERSEDED,  # was GLYPH_BLOCKED
}
_TASK_COLORS = {
    "done": GREEN, "next": GREEN, "queued": DIM,  # was done: DIM
    "blocked": RED, "running": GREEN, "superseded": DIM,  # was superseded: RED
}


# was: _short_title (the text before the first `:`, ` — ` or `;`); 3.34: task rows show the full title

def _task_project_name(ctx):
    """Project name from ``pa.json`` ``project``, falling back to the repo folder name."""
    pa_json = ctx.get("pa_json")
    if isinstance(pa_json, dict):
        name = _text(pa_json.get("project"))
        if name:
            return name
    project = ctx.get("project") or ""
    if project:
        return os.path.basename(project.rstrip("/\\")) or None
    return None


def _gen_open_phase(project):
    """First phase id under ``## Phases`` of ``GENERATION_PLAN.md`` whose status is not
    ``closed`` (missing status = open), else None (T13.c1).

    Mirrors ``tools/launch.py gen_phases``: ``- <id> <name> | … | status: <s>`` with
    id ``[0-9]+(\\.[0-9]+)*``. Hand-rolled (no ``re``); never raises on a bad file.
    """
    if not project:
        return None
    try:
        handle = open(os.path.join(project, "GENERATION_PLAN.md"), "r",
                      encoding="utf-8", errors="replace")
    except OSError:
        return None
    try:
        inside = False
        for raw in handle:
            body = raw.rstrip("\r\n")
            if body.startswith("## "):
                inside = body[3:].strip().lower().startswith("phases")
                continue
            if not inside:
                continue
            line = body.lstrip()
            if not line.startswith("-") or not line[1:2].isspace():
                continue
            head = line[1:].split(None, 1)
            if len(head) < 2:
                continue
            pid = head[0]
            if not all(p and all(c in "0123456789" for c in p)
                                  for p in pid.split(".")):
                continue
            state = "open"
            pos = body.find("status:")
            if pos >= 0:
                token = body[pos + 7:].split(None, 1)
                if token:
                    state = token[0]
            if state != "closed":
                return pid
    except OSError:
        return None
    finally:
        handle.close()
    return None


def _task_steps(ctx, sl, task_id):
    """3.39.4: how far the running task is, from the mod's ``.run/mod/steps.json`` (steps.ts: Haiku's two lists and
    its line, asked at each new coder): ``("7/11 steps", "<what is happening now, then what comes next>")``;
    ``("", "")`` before the first look, for another task's file, or with ``show.steps_line`` off. The closing work is
    always an open step, so a running task never reads 11/11."""
    if not sl["show"].get("steps_line", True) or not ctx.get("project"):
        return "", ""
    doc = _read_json(os.path.join(ctx["project"], ".run", "mod", "steps.json"), None)
    if not isinstance(doc, dict) or _text(doc.get("task")) != task_id:
        return "", ""
    done, left = doc.get("done"), doc.get("left")
    if not isinstance(done, list) or not isinstance(left, list) or not left:
        return "", ""
    return "%d/%d steps" % (len(done), len(done) + len(left)), " ".join(_text(doc.get("text")).split())


def _task_block(payload, ctx, cfg, sl, now):
    """The task block (T10.c1): a header line, then the active task first, then
    the plan's not-done tasks in plan order, within the same line budget as
    before (T1.c1's window of 3). Done tasks are dropped unless the active task
    itself is done (it still shows, with its own done mark, and the open ones
    follow).

    The header line (T7.c1) carries ``Phase <n> · <full title> · <done>/<total>``
    (3.34: no project name when a phase is known, the prompt's border shows it;
    the plan header's whole name, without its ``(implements …)`` tail), present
    with or without a running task; with no phase known it reads
    ``<project> · no phase``. Task rows show the full title (3.34: no cut at
    ``:``), each line cut with ``…`` at max_width; the running line carries only
    elapsed. Running helpers are indented under the active line.
    """
    colors = sl["colors"]
    max_w = sl["max_width"]
    # ``.run/status.json`` is the 3.2 loop's mirror (the mod stamps it through tools/status.py
    # beside its own loop.json): phase and task show in every session, the loop owner's or not
    # (3.24 T9; was T28.c4's "runs in another session" beside line for a Gen 3 router_session)
    status = ctx["status"] or {}
    current_task = _text(status.get("task"))
    plan = scan_phase_plan(ctx["phase_plan"])
    tasks = plan.get("tasks") or []

    # header: Phase <n> · <full title> · <done>/<total> (T7.c1, was on the running line;
    # 3.34: the project name only when no phase is known, the prompt's border shows it)
    header_parts = []
    pname = _task_project_name(ctx)
    if tasks:
        header_phase = _text(status.get("phase")) or plan.get("phase") or ""
        if header_phase:
            header_parts.append("Phase %s" % header_phase)
            if plan.get("phase_name"):
                header_parts.append(plan["phase_name"])
        elif pname:
            header_parts.append(pname)
        if plan["total"]:
            header_parts.append("%d/%d" % (plan["done"], plan["total"]))
        if current_task == PHASE_END_TASK:
            header_parts.append("closing")      # the loop's closer runs (mod PHASE_END)
    else:
        # no task lines (T13.c1): the generation's open phase is being planned, or none is open
        open_phase = _gen_open_phase(ctx.get("project"))
        if open_phase:
            header_parts.extend(["Phase %s" % open_phase, "planning"])
        else:
            if pname:
                header_parts.append(pname)
            header_parts.append("no phase")
    header_text = SEP.join(header_parts)
    if max_w > 0 and len(header_text) > max_w:
        header_text = header_text[:max_w - 1] + "…"
    header = _paint(header_text, DIM, colors)
    if not tasks:     # 3.33.2 (GitHub #22): no conversation-only line: a second window does nothing
        return [header]
    task_ids = {t["id"] for t in tasks}
    if current_task not in task_ids:
        current_task = ""     # status names no task in the plan: nothing is "running" (T10.c2)

    window_size = min(3, len(tasks))
    active = next((t for t in tasks if t["id"] == current_task), None) if current_task else None
    block_tasks = [active] if active is not None else []
    # 3.39.3: what runs next, in that order; then the open rows nothing can start yet (blocked), as they stand
    order = _run_order(tasks, current_task, most=window_size)
    for t in sorted(tasks, key=lambda t: order.index(t["id"]) if t["id"] in order else len(order)):
        if active is not None and t["id"] == active["id"]:
            continue
        if t["status"] in ("done", "superseded"):   # 3.32.18: superseded is not work left (bfm: a replan's T3, T9)
            continue
        block_tasks.append(t)
        if len(block_tasks) >= window_size:
            break

    lines = [header]

    for t in block_tasks:
        tid = t["id"]
        st = t["status"]
        title = (t["title"] or "").strip()     # 3.34: the full title (was _short_title's cut at `:`)
        if tid == current_task and st != "done":
            st = "running"
        glyph = _TASK_GLYPHS.get(st, GLYPH_QUEUED)
        color = _TASK_COLORS.get(st, DIM)

        if st == "running":
            # current line: Tn ▶ title ◀ elapsed · 7/11 steps (project/phase/counter moved to the header, T7.c1);
            # 3.39.4: a long title is cut, never the time and the steps after it (was: the whole line's end)
            started = parse_epoch(status.get("started"))
            tail = " %s %s" % (ARROW_BACK, fmt_elapsed(now - started)) if started is not None else ""
            steps, doing = _task_steps(ctx, sl, tid)
            if steps:
                tail += (SEP if tail else " %s " % ARROW_BACK) + steps
            room = max_w - len("%s %s " % (tid, glyph)) - len(tail)
            if max_w > 0 and len(title) > room > 0:
                title = title[:room - 1].rstrip() + "…"
            text = "%s %s %s%s" % (tid, glyph, title, tail)
        else:
            # non-current: Tn glyph title (title DIM)
            text = "%s %s %s" % (tid, glyph, title)
            color = DIM  # title DIM for non-current tasks

        if max_w > 0 and len(text) > max_w:
            text = text[:max_w - 1] + "…"

        if colors:
            # Tn white (default), glyph in status colour, summary/rest DIM; the rest is the
            # width-cut text's (3.34: full titles, so the painted line is cut as the plain one)
            glyph_color = _TASK_COLORS.get(st, DIM)
            rest = text[len("%s %s " % (tid, glyph)):]
            painted = "%s %s %s" % (tid, _paint(glyph, glyph_color, True),
                                    _paint(rest, DIM, True))
            lines.append(painted)
        else:
            lines.append(text)

        # 3.39.4: what the running task is doing now, in plain words
        if st == "running" and doing:
            doing = "    " + doing
            if max_w > 0 and len(doing) > max_w:
                doing = doing[:max_w - 1] + "…"
            lines.append(_paint(doing, DIM, colors) if colors else doing)

        # children of the running task
        if tid == current_task:
            lines.extend(_shell_lines(ctx, now, max_w, colors))
            # DISABLED: running-agent line (label, handoff mark, warm count) under the task — 3.24 T13s
            # Original intent: show the running subagent, e.g. `pa-expert opus55/medium` (design A line 2)
            # Why disabled: the developer, 2026-10-10: the bands above the text input show agents better
            # Re-enable if: the mod's agent bands are gone; the block is in git at 03a77f8b (pa/statusline.py:1955-1985)
            # was: one line per helper behind show.task_helpers (default off, T10.c1); retired (issue #10)
    return lines


SHELL_SPINNER = ("◐", "◓", "◑", "◒")
RED_ROW_S = 120     # 3.32.14: as the mod's band (card.ts RED_ROW_MS): a red shell goes 2 minutes after it ended
SHELL_TEXT_MAX = 40     # 3.34 (C3): a shell row's progress or last-line text
STEP_TEXT_MAX = 72      # 3.39.2: a count that says what the run does now: room to read it
SHELL_TAIL_BYTES = 4096     # 3.34 (C3): an unguarded shell's log is read from its last 4 KB only
GUARD_REASONS = {"stalled": "no CPU and no output for 10 min"}     # 3.34.2: a stall is the guard's only stop
QUIET_S = 300       # 3.36.11: a guarded run with no new count for 5 minutes reads "no progress for <t>", yellow


def _counts_full(guard):
    """3.39.1: every count of a guarded run is at its end, the newest one included (it may have no level of its own).
    A level with neither a pair nor a `left` (a guard from before 3.39.1 writes no `left`) may still be under way."""
    prog = guard.get("progress") if isinstance(guard.get("progress"), dict) else {}
    counts = [lv for lv in guard.get("levels") or [] if isinstance(lv, dict)] + [prog]
    seen = False
    for c in counts:
        n, m, left = _num(c.get("n"), None), _num(c.get("m"), None), _num(c.get("left"), None)
        if n is not None and m is not None:
            full = n >= m
        elif left is not None:
            full = left == 0
        elif "left" in c or not c:
            continue            # words only: no count
        else:
            return False
        if not full:
            return False
        seen = True
    return seen


SHELL_WORD_END = " \t\n;&|()<>"     # 3.34.3: what ends an unquoted shell word


def _expand_vars(value, found):
    """3.34.3: ``$NAME`` and ``${NAME}`` in ``value`` replaced from ``found``; one not in it stays as written.
    Hand-rolled: ``re`` is never imported on this path."""
    out, i, n = [], 0, len(value)
    while i < n:
        if value[i] == "$" and i + 1 < n:
            if value[i + 1] == "{":
                end = value.find("}", i + 2)
                name = value[i + 2:end] if end > 0 else ""
                if name in found:
                    out.append(found[name])
                    i = end + 1
                    continue
            else:
                j = i + 1
                while j < n and (value[j].isalnum() or value[j] == "_"):
                    j += 1
                if value[i + 1:j] in found:
                    out.append(found[value[i + 1:j]])
                    i = j
                    continue
        out.append(value[i])
        i += 1
    return "".join(out)


def _shell_vars(cmd):
    """3.34.3 (bfm: ``P=.run/3.45/t22; … --log $P/x13/loopA2.log`` recorded as written): the variables a command
    sets itself (``P=…``, ``export P=…``, in order, a value's own references expanded), ``HOME`` beside them. Each
    Bash call is a fresh shell, so a path's variable is set in its own command. pa-watch expands new records; this
    reads the record's ``cmd`` (its first 300 characters) for one written before."""
    found = {"HOME": os.path.expanduser("~")}
    text = _text(cmd)
    i, n = 0, len(text)
    while i < n:
        if (i == 0 or text[i - 1] in SHELL_WORD_END) and (text[i].isalpha() or text[i] == "_"):
            j = i
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            if j < n and text[j] == "=":
                name, k = text[i:j], j + 1
                if k < n and text[k] in "\"'":
                    end = text.find(text[k], k + 1)
                    end = n if end < 0 else end
                    value, i = text[k + 1:end], end + 1
                else:
                    end = k
                    while end < n and text[end] not in SHELL_WORD_END:
                        end += 1
                    value, i = text[k:end], end
                found[name] = _expand_vars(value, found)
                continue
            i = j
            continue
        i += 1
    return found


def _shell_path(project, value, cmd=None):
    """A record's ``log``/``out``/``guard`` path: absolute as written, else under the project root. 3.34.3: a
    ``$NAME`` its command sets (``cmd``) is expanded, and a leading ``~``."""
    value = _text(value)
    if not value:
        return ""
    if "$" in value:
        value = _expand_vars(value, _shell_vars(cmd))
    value = os.path.expanduser(value)
    return value if os.path.isabs(value) else os.path.join(project, value)


def _shell_text(text, most=SHELL_TEXT_MAX):
    """One display line: the last ``\\r`` frame, control characters dropped, at most ``most`` characters."""
    text = "".join(c for c in _text(text).rstrip("\r\n").split("\r")[-1] if c >= " ").strip()
    return text[:most - 1] + "…" if len(text) > most else text


def _count_text(text):
    """3.39.2 (the developer: a bare ``checks 3/20`` "doesn't convey whats happening"): a count that names its step,
    ``final 13/22: checking the cookbook index``, reads ``13/22 checking the cookbook index``, up to STEP_TEXT_MAX;
    any other as it is. No ``re`` on this path."""
    text = _text(text)
    at = text.find(": ")
    while at >= 0:
        count, now = text[:at].rsplit(" ", 1)[-1], text[at + 2:].strip()
        n, slash, m = count.partition("/")
        if slash and now and n.replace(",", "").isdigit() and m.replace(",", "").isdigit():
            return _shell_text("%s %s" % (count, now), STEP_TEXT_MAX)
        at = text.find(": ", at + 2)
    return _shell_text(text)


SHELL_TITLE_MAX = 60    # 3.34.1: a shell row's title (its call's description)


def _shell_title(desc):
    """3.34.1: the run's title from its Bash call's description (pa-watch's ``desc``), a trailing "in (the)
    background" dropped (every such call runs there), at most SHELL_TITLE_MAX; ``""`` without one."""
    text = " ".join(_text(desc).split())
    for tail in (" in the background", " in background"):
        if text.lower().endswith(tail):
            text = text[:-len(tail)].rstrip()
    return text[:SHELL_TITLE_MAX - 1] + "…" if len(text) > SHELL_TITLE_MAX else text


def _log_tail_text(path):
    """3.34 (C3): the last ``PROGRESS:`` line's text in the file's last 4 KB, else ``""``. 3.34.1: never a
    plain line (bfm: ``batch T22c18-pass01 .run/3.45/t22/c20/p…`` read as gibberish). A seek and one small
    read: the render runs every few seconds."""
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            start = max(0, size - SHELL_TAIL_BYTES)
            handle.seek(start)
            data = handle.read(SHELL_TAIL_BYTES)
    except OSError:
        return ""
    rows = data.decode("utf-8", "replace").split("\n")
    if start > 0 and len(rows) > 1:
        rows = rows[1:]         # the first row may be cut mid-line
    for row in reversed(rows):
        frame = row.rstrip("\r").split("\r")[-1].strip()     # a progress bar's last frame
        if frame.startswith("PROGRESS:"):
            return _count_text(frame[9:])
    return ""


GUARD_ANNOUNCE = "pa_guard: status "     # 3.34.2: the guard's first output line names its status file
SHELL_HEAD_BYTES = 16384    # 3.34.2: the head of a shell's output file read for it (a command may print first)


def _guard_announced(path):
    """3.34.2 (bfm: ``--log $P/x13/loopA.log`` recorded as written, the row lost its progress): the status file
    the last ``pa_guard: status <path>`` line in the head of a shell's output file names, else ``""``."""
    try:
        with open(path, "rb") as handle:
            head = handle.read(SHELL_HEAD_BYTES)
    except OSError:
        return ""
    found = ""
    for row in head.decode("utf-8", "replace").split("\n"):
        row = row.strip()
        if row.startswith(GUARD_ANNOUNCE):
            found = row[len(GUARD_ANNOUNCE):].strip()
    return found


def _shell_guard(project, s):
    """A shell's guard status (C1) or None: the record's ``guard`` path, else (3.34.2) the file the guard named in
    the shell's output (``out``, then ``log``), so a path written with a variable, after a ``cd`` or inside a
    script still finds it."""
    cmd = s.get("cmd")
    paths = [_shell_path(project, s.get("guard"), cmd)] if s.get("guard") else []
    for key in ("out", "log"):
        path = _shell_path(project, s.get(key), cmd)
        named = _guard_announced(path) if path else ""
        if named:
            paths.append(_shell_path(project, named))
    for path in paths:
        guard = _read_json(path, None)
        if isinstance(guard, dict):
            return guard
    return None


def _shell_lines(ctx, now, max_w, colors):
    """3.28.1 T15: one line per background shell of an expert or a coder (the mod's
    ``.run/mod/<sid>/shells.json``, pa-watch's record from the Bash call to its completion
    notice): ``◐ shell <name> · running 9m 05s · coder waiting`` (3.33.2: ``4h59m`` from an hour on); one that ended badly
    ``✗ shell <name> · ended exit <n> · coder waiting`` until its agent reports, or (3.32.14, as the mod's band
    since 3.32.11) 2 minutes after it ended, by pa-watch's ``ended``; a record without one stays as before. A
    ``pa_ext.py run`` shell (``external <label>``) is the coder it runs (3.30):
    ``◐ pa-coder <label> · <model> · running … · <ctx> tokens``, the model and (3.30.3) the
    context, as Claude Code shows a subagent's, from its facts file. The spinner's frame
    comes from the clock, one step per redraw second.

    3.34 (contract C3, pa-watch's ``cmd``/``out``/``log``/``guard`` fields): a guarded shell (its
    ``<log>.guard.json`` reads) runs as ``◐ shell <name> · running <t> · <progress> · ~<eta> left ·
    <cores> cores · coder waiting`` (progress text at most 40 characters; the ETA only with ``eta_s``);
    stalled, ``✗ shell <name> · stopped: <reason> · coder waiting`` (red, the 2-minute rule
    by the record's ``ended``). An unguarded shell with a ``log`` or ``out`` shows the last ``PROGRESS:``
    line of the file's last 4 KB. Paths are absolute or relative to the project root.

    3.34.1 (bfm: ``shell loop.sh · … · batch T22c18-pass01 .run/3.45/t22/c20/p…``): the row's title is
    the coder's own description of the run (pa-watch's ``desc``: ``◐ Run pass-1 batch md_01 via loop ·
    running …``), ``shell <name>`` only without one; progress comes from ``PROGRESS:`` lines alone,
    never a raw log line (the guard's ``last_line`` included).

    3.34.2: a guard whose recorded path does not read (bfm's ``$P/x13/loopA.log``) is found through the
    ``pa_guard: status <path>`` line it prints first to the shell's output (``_shell_guard``).

    3.36.11 (the developer: "instead of blind days long work"): a guarded run whose counts have not changed for
    ``QUIET_S`` (the guard's ``progress_new``, else its start), or that has printed none, reads
    ``◐ <title> · running <t> · no progress for <q> · …`` in yellow. A guard from before 3.36.11 (no
    ``progress_new``) is read by its progress's ``at``.

    3.39.1 (bfm: 12 yellow rows in 3 days, each with its counts full and the run at work on what follows them): with
    every count full the row stays dim and reads ``… · <counts> · counts done · still working <q> · …``; yellow, as
    ``no output for <t>``, only when the log has had nothing new for ``QUIET_S`` either (the guard's ``output_new``;
    a guard from before 3.39.1 has none, and its row stays dim).

    3.39.2: a count that names its step shows the step: ``… · 13/22 checking the cookbook index · ~4m left · …``
    (``_count_text``)."""
    sid, project = ctx.get("sid") or "", ctx.get("project") or ""
    if not sid or not project:
        return []
    doc = _read_json(os.path.join(project, ".run", "mod", sid, "shells.json"), None)
    if not isinstance(doc, dict):
        return []
    out = []
    for shells in doc.values():
        for s in shells if isinstance(shells, list) else []:
            if not isinstance(s, dict):
                continue
            typ = _text(s.get("type"))
            role = "expert" if (typ == "pa-expert" or typ.startswith("expert-")) else \
                "coder" if (typ == "pa-coder" or typ.startswith("coder-")) else ""
            if not role:
                continue
            name = _text(s.get("name")) or "shell"
            label = name[len("external "):] if name.startswith("external ") else ""
            tail = " · %s waiting" % role
            if label and " " not in label:
                facts = _read_json(os.path.join(project, ".run", "mod", sid, "agents", "ext-%s.json" % label), None)
                facts = facts if isinstance(facts, dict) else {}
                model, tokens = _text(facts.get("model")), _num(facts.get("ctx"), 0) or 0
                who = "pa-coder %s%s" % (label, " · " + model if model else "")
                tail = " · %s tokens" % fmt_tokens(tokens) if tokens > 0 else ""   # none before its first request
            else:
                who = _shell_title(s.get("desc")) or "shell " + name     # 3.34.1: the coder's title for the run
            guard = None if label else _shell_guard(project, s)
            gstate = _text(guard.get("state")) if guard else ""
            ended = _num(s.get("ended"), None)
            if gstate in GUARD_REASONS:
                if ended is not None and now - ended / 1000.0 >= RED_ROW_S:
                    continue        # as an ended row: gone 2 minutes after its shell ended
                reason = _shell_text(guard.get("reason")) or GUARD_REASONS[gstate]
                text = "  ✗ %s · stopped: %s%s" % (who, reason, tail)
                color = RED
            elif isinstance(s.get("exit"), (int, float)):
                if ended is not None and now - ended / 1000.0 >= RED_ROW_S:
                    continue        # 3.32.14: gone 2 minutes after its shell ended (bfm: red 20 minutes on)
                text = "  ✗ %s · ended exit %d%s" % (who, int(s["exit"]), tail)
                color = RED
            else:
                secs = max(0, int(now - _num(s.get("at"), 0) / 1000.0))
                # 3.33.2: from an hour on, as the task row reads (4h59m, not 299m 26s)
                ran = fmt_elapsed(secs) if secs >= 3600 else "%dm %02ds" % (secs // 60, secs % 60)
                detail = ""
                color = DIM
                if guard:           # 3.34 (C3): the guard's status file
                    prog = guard.get("progress")
                    pieces = [_count_text(prog.get("text")) if isinstance(prog, dict) else ""]   # 3.34.1: no last_line
                    # 3.34.4 (bfm: `batches 0/3` for 18 h): nested counts show the outermost and the innermost level
                    levels = [lv for lv in guard.get("levels") or [] if isinstance(lv, dict) and _text(lv.get("text"))]
                    if len(levels) >= 2:
                        pieces = [_count_text(levels[0].get("text")), _count_text(levels[-1].get("text"))]
                    # 3.36.11: no new count for QUIET_S, from the run's start when it printed none
                    since = guard.get("progress_new") if "progress_new" in guard else \
                        prog.get("at") if isinstance(prog, dict) else None
                    since = _num(since, None)
                    quiet = now - since if since is not None else secs
                    if secs >= QUIET_S and quiet >= QUIET_S:
                        heard = _num(guard.get("output_new"), None)
                        if not _counts_full(guard):
                            pieces.insert(0, "no progress for %s" % fmt_elapsed(min(quiet, secs)))
                            color = YELLOW
                        elif heard is not None and now - heard >= QUIET_S:      # 3.39.1
                            pieces.insert(0, "no output for %s" % fmt_elapsed(min(now - heard, secs)))
                            color = YELLOW
                        else:
                            pieces.append("counts done · still working %s" % fmt_elapsed(min(quiet, secs)))
                    eta = _num(guard.get("eta_s"), None)
                    if eta is not None:   # under a minute: "<1m", never "~0m"
                        pieces.append("~%s left" % fmt_elapsed(eta) if eta >= 60 else "<1m left")
                    cores = _num(guard.get("cores"), None)
                    if cores is not None:
                        pieces.append("%.1f cores" % cores)
                    detail = "".join(" · " + p for p in pieces if p)
                elif not label:     # 3.34 (C3): an unguarded shell's own log or Claude Code's output file
                    for key in ("log", "out"):
                        path = _shell_path(project, s.get(key), s.get("cmd"))
                        found = _log_tail_text(path) if path else ""
                        if found:
                            detail = " · " + found
                            break
                text = "  %s %s · running %s%s%s" % (SHELL_SPINNER[int(now) % 4], who, ran, detail, tail)
            if max_w > 0 and len(text) > max_w:
                text = text[:max_w - 1] + "…"
            out.append(_paint(text, color, colors) if colors else text)
    return out


def _task_children(ctx, status):
    """Children of the running task from ``running.json``.

    An entry whose transcript has not changed for more than ``liveness.dead_min``
    and whose last record is a tool result renders with a dim ``?`` after the
    elapsed time until the liveness sweep removes it (a cheap mtime check only;
    no transcript scan on the render path).
    """
    running = ctx["running"]
    sid = ctx["sid"]
    session = _dig(running, "sessions", sid)
    if not isinstance(session, dict):
        return []
    agents = session.get("agents")
    if not isinstance(agents, dict):
        return []
    expert_run = _text(status.get("run_id")) or _text(session.get("expert"))
    dead_s = 20 * 60.0  # liveness.dead_min default; no config on the render path
    children = []
    now = time.time()
    for run_id, entry in agents.items():
        if not isinstance(entry, dict):
            continue
        if run_id == expert_run:
            continue
        agent_type = _text(entry.get("agent_type")) or "agent"
        # determine status from entry
        if entry.get("ended"):
            child_status = "done"
        else:
            child_status = "running"
        started = parse_epoch(entry.get("started"))
        elapsed = fmt_elapsed(now - started) if started else ""
        # stale marker: transcript mtime older than dead_min -> dim "?"
        stale = False
        if child_status == "running":
            tp = _text(entry.get("transcript_path"))
            if tp:
                try:
                    mtime = os.path.getmtime(tp)
                    if (now - mtime) >= dead_s:
                        stale = True
                except OSError:
                    pass
        if stale and elapsed:
            elapsed = elapsed + "?"
        children.append({"agent_type": agent_type, "status": child_status,
                         "elapsed": elapsed, "stale": stale})
    return children


# --------------------------------------------------------------------------- render

def _version_key(text):
    """``(3, 28, 2)`` from a version's leading dotted numbers, else None."""
    import re
    m = re.match(r"^\s*(\d+(?:\.\d+)*)", text or "")
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def _installed_key():
    """The installed PA3's VERSION as a version key, else None."""
    try:
        with open(os.path.join(paths.install_dir(), "VERSION"), "r", encoding="utf-8") as fh:
            first = fh.readline().lstrip("﻿").strip()
    except OSError:
        first = ""
    return _version_key(first.split(":", 1)[1] if first.startswith("version:") else first)


def _release_line(project, colors):
    """3.28.1 T14: the mod's ``.run/mod/release.json`` (``{version, kind, state}``, the release check's release; the
    mod empties it when it starts) against the installed VERSION: below it, the update installs at the next restart
    (state ``later``) or at the next safe point (3.36.7: agents at work park briefly); reached, it is installed and waits for the restart. '' with no
    release. 3.28.5 T18: while the run goes (state ``running``, or the run marker ``.run/mod/update.json`` running and
    under 20 min old, pa/health.py RUN_STALE_S) it is installing, whatever VERSION says."""
    doc = _read_json(os.path.join(project, ".run", "mod", "release.json"), None)
    want = _version_key(_text(doc.get("version"))) if isinstance(doc, dict) else None
    if isinstance(doc, dict) and _text(doc.get("state")) == "failed":
        # 3.32.5: the automatic update failed: red, until an update goes through (the marker changes) or the installed
        # VERSION reaches it (updated by hand: the "installed" line below, until the restart)
        if want is None or (_installed_key() or ()) < want:
            failed = _text(doc.get("version"))
            return _paint("⬆ Project Architect %supdate failed · manual update required (ask Claude)"
                          % ((failed + " ") if failed else ""), RED, colors)
    if isinstance(doc, dict) and _text(doc.get("state")) == "refused":
        # 3.36: an update refused (its source or its newest release failed PA3's release check): nothing was
        # installed; red until a check passes (the mod empties the marker then). 3.36.10: a failed public scan is
        # held, not refused for good: PA3 takes the next release that passes, by itself (yellow, nothing to do)
        if doc.get("scan") is True:
            return _paint("⬆ PA3 update held · its release did not pass the public virus scan; the next one that "
                          "passes installs by itself", YELLOW, colors)
        return _paint("⬆ PA3 update refused · it failed PA3's release check (ask Claude)", RED, colors)
    if isinstance(doc, dict) and _text(doc.get("state")) == "waiting":
        # 3.36.10: the newest release has waited a day for its public scan (the mod writes this after 24 h)
        version = _text(doc.get("version"))
        return _paint("⬆ PA3 %swaits for its public virus scan (a day or more)" % ((version + " ") if version else ""),
                      YELLOW, colors)
    if want is None:
        # 3.29.2: the start hook's update check is under way (its note says checking, at most 2 minutes old)
        sc = _read_json(os.path.join(project, ".run", "mod", "start-check.json"), None)
        sat = sc.get("at") if isinstance(sc, dict) else None
        if (isinstance(sc, dict) and sc.get("state") == "checking" and isinstance(sat, (int, float))
                and time.time() - sat < 120):
            return _paint("⬆ checking for updates…", GREEN, colors)
        return ""
    version, kind = _text(doc.get("version")), _text(doc.get("kind")) or "hotfix"
    run = _read_json(os.path.join(project, ".run", "mod", "update.json"), None)
    at = run.get("at") if isinstance(run, dict) else None
    if _text(doc.get("state")) == "running" or (
            isinstance(run, dict) and run.get("state") == "running" and isinstance(at, (int, float))
            and time.time() - at < 20 * 60):
        return _paint("⬆ Project Architect %s %s installing · please wait" % (version, kind), GREEN, colors)
    if _text(doc.get("state")) == "loading":    # 3.35: installed; the mod reloads itself (/reload-plugins)
        return _paint("⬆ Project Architect %s %s installed · loading" % (version, kind), GREEN, colors)
    have = _installed_key()
    # 3.35.2: a release waiting for this project's clean stop (`install`) waits on, though another project's update
    # already put it on the machine (with 15-minute checks it often has): no restart line for it
    if have is not None and have >= want and _text(doc.get("state")) != "install":  # 3.28.2 T16: "(not /clear)" red
        return (_paint("⬆ Project Architect %s %s installed · /exit, then claude --continue " % (version, kind), GREEN, colors)
                + _paint("(not /clear)", RED, colors))
    text = ("⬆ Project Architect %s %s available · installs at your next restart" % (version, kind)
            if _text(doc.get("state")) == "later"
            else "⬆ Project Architect %s %s · installs at the next safe point" % (version, kind))
    return _paint(text, GREEN, colors)


def render(payload, cfg=None):
    """The statusline text: task block, model line, Pace, Session, Project, Account, alerts."""
    payload = payload if isinstance(payload, dict) else {}
    cfg = cfg if isinstance(cfg, dict) else {}
    sl = sl_config(cfg)
    now = time.time()
    ctx = _gather(payload, cfg)

    governed = isinstance(ctx["pa_json"], dict)
    lines = []

    # task block comes FIRST (T1.c1)
    if governed:
        task_lines = _task_block(payload, ctx, cfg, sl, now)
        lines.extend(task_lines)

    # 3.28.1 T14: the 2-hour check's release, green, directly above the model line
    release = _release_line(ctx["project"], sl["colors"])
    if release:
        lines.append(release)

    # model line (line 1)
    lines.append(_line1(payload, ctx, cfg, sl, now))
    if sl["lines"] <= 1:
        return "\n".join(l for l in lines if l)

    # Pace line
    if sl["lines"] >= 2:
        line = _line_pace(payload, ctx, cfg, sl, now)
        if line:
            lines.append(line)

    # Session → Project → Account → alerts
    if sl["lines"] >= 3 and sl["show"].get("session_line", True):
        line = _line_session(payload, ctx, cfg, sl, now)
        if line:
            lines.append(line)
    if governed and sl["lines"] >= 7:      # 3.3: external coders' tokens and cash, after Session
        line = _line_external(ctx.get("ext"), sl) if sl["show"].get("external_line", True) else ""
        if line:
            lines.append(line)
        if sl["show"].get("credits_line", True):
            lines.extend(_lines_credits(ctx, sl, now))
        line = _line_gateway(ctx, sl) if sl["show"].get("gateway_line", True) else ""   # 3.39.0
        if line:
            lines.append(line)
    if sl["lines"] >= 4 and sl["show"].get("project_line", True):
        line = _line_project(payload, ctx, cfg, sl, now)
        if line:
            lines.append(line)
    if sl["lines"] >= 5 and sl["show"].get("account_line", True):
        line = _line4(payload, ctx, cfg, sl, now)
        if line:
            lines.append(line)
    if governed and sl["lines"] >= 6:
        line = _line5(payload, ctx, cfg, sl, now)
        if line:
            lines.append(line)
    return "\n".join(l for l in lines if l)


def _fallback(payload):
    """Line 1 from the payload alone -- used when render() raises."""
    try:
        model = _text(_dig(payload, "model", "display_name")) or "claude"
        total = _num(_dig(payload, "context_window", "total_input_tokens"), None)
        size = _num(_dig(payload, "context_window", "context_window_size"), None)
        if total is not None and size:
            return "%s %s %s/%s" % (model, SEP.strip(), fmt_tokens(total), fmt_tokens(size))
        return model
    except Exception:
        return "claude"


# --------------------------------------------------------------------------- sampler

def _scoped_from_cache(usage_cache, cfg, now, account):
    """``model_scoped:*`` windows of the usage-API cache when it is this account's and fresh."""
    if not isinstance(usage_cache, dict):
        return {}
    # an unstamped account cannot prove the cache is its own: never merge on ""
    if not _account_key(account) or _account_key(usage_cache.get("account")) != _account_key(account):
        return {}
    ts = _num(usage_cache.get("ts"), None)
    max_age = 2 * 60 * _cfg_num(cfg, "usage_api.poll_min", 15)
    if ts is None or not (0 <= now - ts <= max_age):
        return {}
    windows = usage_cache.get("windows")
    if not isinstance(windows, dict):
        return {}
    out = {}
    for key, node in windows.items():
        if not str(key).startswith("model_scoped:") or not isinstance(node, dict):
            continue
        pct = _num(node.get("pct"), None)
        if pct is None:
            continue
        out[str(key)] = {"pct": pct, "resets_at": parse_epoch(node.get("resets_at"))}
    return out


def build_sample(payload, cfg=None, now=None, account=None, usage_cache=None):
    """Design §D step 1: the sample ``S`` written to ``spool/<sid>.jsonl``.

    When the payload carries no ``model_scoped`` window, the ``model_scoped:*``
    entries of the usage-API cache (``usage_cache``, already read by the caller)
    are merged in if the cache is this account's and fresh (T18).
    """
    payload = payload if isinstance(payload, dict) else {}
    now = time.time() if now is None else now
    cache = _dig(payload, "prompt_cache") or {}
    windows = windows_of(payload)
    if not any(key.startswith("model_scoped:") for key in windows):
        windows.update(_scoped_from_cache(usage_cache, cfg, now, account))
    return {
        "ts": utc_stamp(now),
        "epoch": round(now, 3),
        "session_id": _text(payload.get("session_id")) or None,
        "account": account,
        "machine": paths.machine_tag(),
        "model": _text(_dig(payload, "model", "id")) or None,
        "agent": _text(_dig(payload, "agent", "name")) or None,
        "effort": _text(_dig(payload, "effort", "level")) or None,
        "session_cost": _num(_dig(payload, "cost", "total_cost_usd"), None),
        "windows": windows,
        "prompt_cache": {
            "misses": _num(cache.get("misses"), None),
            "last_miss_at": cache.get("last_miss_at"),
            "last_miss_cause": cache.get("last_miss_cause"),
            "recache_tokens_if_cold": _num(cache.get("recache_tokens_if_cold"), None),
            "expires_at": cache.get("expires_at"),
            "warm": cache.get("warm"),
        },
        "source": "statusline",
    }


def _windows_changed(prev, cur):
    """True when any window's pct or resets_at moved (design §D step 2)."""
    old = prev.get("windows") if isinstance(prev, dict) else None
    old = old if isinstance(old, dict) else {}
    new = cur.get("windows") or {}
    for key, node in new.items():
        before = old.get(key)
        if not isinstance(before, dict):
            return True
        if _num(before.get("pct"), None) != _num(node.get("pct"), None):
            return True
        if parse_epoch(before.get("resets_at")) != parse_epoch(node.get("resets_at")):
            return True
    return False


def _reasons(prev, cur, state, now, heartbeat):
    if not isinstance(prev, dict):
        return ["first"]
    found = []
    if _windows_changed(prev, cur):
        found.append("change")
    if (cur.get("model") or None) != (prev.get("model") or None):
        found.append("model")
    old_miss = _num(_dig(prev, "prompt_cache", "misses"), None)
    new_miss = _num(_dig(cur, "prompt_cache", "misses"), None)
    if old_miss is not None and new_miss is not None and new_miss > old_miss:
        found.append("miss")
    last_written = _num(state.get("last_written_ts"), None) if isinstance(state, dict) else None
    if last_written is None or (now - last_written) >= heartbeat:
        found.append("heartbeat")
    return found


def _primary(reasons):
    for name in ("change", "model", "miss", "first", "heartbeat"):
        if name in reasons:
            return name
    return reasons[0] if reasons else "heartbeat"


def sample(payload, cfg=None):
    """Design §D steps 1-2 inline: spool every refresh worth keeping (the change brackets need
    every payload).  The slow paths (account refresh, sqlite on change, the session repair,
    the usage API poll, the liveness sweep) are queued for the detached single-flight child,
    :func:`run_background` (3.24 T9: Claude Code draws only after this process exits)."""
    payload = payload if isinstance(payload, dict) else {}
    cfg = cfg if isinstance(cfg, dict) else {}
    sid = _text(payload.get("session_id"))
    if not sid:
        return None
    now = time.time()
    ctx_summary = _read_json(paths.summary_path(), None)
    ctx_running = _read_json(paths.running_path(), None)
    account = (_dig(ctx_summary, "sessions", sid, "account")
               or _dig(ctx_running, "sessions", sid, "account"))
    # the account refresh after a mid-session switch runs in the child (3.24 T9); its re-stamp
    # reaches running.json, so the next refresh's rows carry the current account
    usage_cache = _read_json(os.path.join(paths.ledger_dir(), "usage_api.json"), None)
    cur = build_sample(payload, cfg, now=now, account=account, usage_cache=usage_cache)

    state_path = paths.session_state_path(sid)
    state = _read_json(state_path, None)
    state = state if isinstance(state, dict) else {}
    prev = state.get("sample") if isinstance(state.get("sample"), dict) else None
    heartbeat = _cfg_num(cfg, "sampling.heartbeat_s", HEARTBEAT_S)

    reasons = _reasons(prev, cur, state, now, heartbeat)
    written = []
    if reasons:
        primary = _primary(reasons)
        if "change" in reasons and prev is not None and not state.get("written"):
            bracket = dict(prev)
            bracket["reason"] = "prev"
            written.append(bracket)
        entry = dict(cur)
        entry["reason"] = primary
        if "miss" in reasons and primary != "miss":
            entry["also"] = "miss"
        mismatch = _mismatch(payload, cfg)
        if mismatch and primary in ("first", "model", "change"):
            entry["alert"] = mismatch
        written.append(entry)
        spool = paths.spool_path(sid)
        for line in written:
            try:
                fsutil.append_line(spool, json.dumps(line, ensure_ascii=False, default=str))
            except OSError as exc:
                _log("statusline.spool_failed", sid=sid, err=repr(exc))

    new_state = {
        "schema": 1,
        "sample": cur,
        "written": bool(written),
        "last_written_ts": now if written else state.get("last_written_ts"),
        "spool_offset": state.get("spool_offset") or 0,
        "disk_checked_ts": state.get("disk_checked_ts") or 0,
    }
    try:
        fsutil.atomic_write_json(state_path, new_state)
    except OSError as exc:
        _log("statusline.state_failed", sid=sid, err=repr(exc))
    # the child's job: the change pair, the repair, the poll (only when the payload has no
    # model_scoped, T1.c4); a quiet refresh queues a tick at most once per BACKGROUND_TICK_S
    try:
        rl = payload.get("rate_limits")
        job = {"sid": sid, "project": project_dir_of(payload),
               "poll": not (isinstance(rl, dict) and rl.get("model_scoped"))}
        if "change" in reasons:
            job["prev"], job["cur"] = prev, cur
        if _repair_due(sid, ctx_summary, cfg, now):
            job["repair"] = True
        if _work_due(payload, sid, now):    # 3.28.7 T20: per session, not the shared tick
            job["work"] = True
        tick = _tick_due(now)               # any queued job renews the tick
        if "change" in reasons or job.get("repair") or job.get("work") or tick:
            fsutil.append_line(_sampler_path("queue.jsonl"),
                               json.dumps(job, ensure_ascii=False, default=str))
            request_background()
    except Exception as exc:                # never break the statusline
        _log("statusline.queue_failed", sid=sid, err=repr(exc))
    return None


# --------------------------------------------------------------------------- background child

def _sampler_path(name):
    return paths.state_path("sampler", name)


def _tick_due(now):
    """True (and the stamp renewed) when the last tick is BACKGROUND_TICK_S old or missing."""
    stamp = _sampler_path("tick")
    try:
        if 0 <= now - os.path.getmtime(stamp) < BACKGROUND_TICK_S:
            return False
    except OSError:
        pass
    try:
        fsutil.atomic_write_text(stamp, "%.3f\n" % now)
    except OSError:
        pass
    return True


def background_command():
    """``(cmd, env)`` of the detached child (``python -m pa.statusline --background``)."""
    pkg = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    # -s -P, not -I: -I ignores PYTHONPATH, which is how the installed copy is found
    return ([sys.executable, "-s", "-P", "-X", "utf8", "-m", "pa.statusline", "--background"],
            {"PYTHONPATH": pkg})


def request_background():
    """Spawn the child unless one runs (single flight, ``summary.request_rebuild``'s lock).

    A held lock spawns nothing: the running child drains the queue until it is empty.
    True when a child was spawned.
    """
    try:
        from . import notify
        from . import summary as summary_mod   # the lock helpers; imported only on a request

        lock = _sampler_path("child.lock")
        fsutil.ensure_dir(lock)
        if not summary_mod._take_lock(lock):
            return False
        cmd, env = background_command()
        if notify.spawn_detached(cmd, env):
            return True
        try:
            os.remove(lock)
        except OSError:
            pass
    except Exception as exc:
        _log("statusline.background_request_failed", err=repr(exc))
    return False


def _take_jobs():
    """The queued jobs, oldest first; a ``.work`` file a dead child left is taken first."""
    queue = _sampler_path("queue.jsonl")
    work = queue + ".work"
    if not os.path.exists(work):
        try:
            os.replace(queue, work)
        except OSError:
            return []
    jobs = []
    try:
        with open(work, encoding="utf-8", errors="replace") as fh:
            for raw in fh:
                try:
                    job = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(job, dict) and _text(job.get("sid")):
                    jobs.append(job)
        os.remove(work)
    except OSError:
        return []                           # never loop on a work file that cannot be removed
    return jobs


def _drain_state(sid):
    """The child's own drain state (``spool_offset``, ``disk_checked_ts``), seeded once from
    the session state the inline sampler kept before 3.24 T9."""
    path = _sampler_path("%s.json" % sid)
    state = fsutil.read_json(path, None)    # uncached: the child rewrites it within a second
    if not isinstance(state, dict):
        old = _read_json(paths.session_state_path(sid), None)
        old = old if isinstance(old, dict) else {}
        state = {"spool_offset": old.get("spool_offset") or 0,
                 "disk_checked_ts": old.get("disk_checked_ts") or 0}
    return {"spool_offset": state.get("spool_offset") or 0,
            "disk_checked_ts": state.get("disk_checked_ts") or 0}


def _run_jobs(jobs, cfg):
    """Changes in queue order, then per session: account refresh, repair, poll, sweep."""
    sessions = {}
    touched, states = set(), {}
    last = max([i for i, job in enumerate(jobs) if isinstance(job.get("cur"), dict)] or [-1])
    for i, job in enumerate(jobs):
        sid = _text(job.get("sid"))
        if isinstance(job.get("cur"), dict):
            state = states.get(sid) or _drain_state(sid)
            states[sid] = state
            try:                            # one refit pass and one rebuild per batch
                _on_change(cfg, sid, job.get("prev"), job["cur"], state,
                           final=(i == last), touched=touched)
            except Exception as exc:
                _log("statusline.change_failed", sid=sid, err=repr(exc))
            try:
                fsutil.atomic_write_json(_sampler_path("%s.json" % sid), state)
            except OSError as exc:
                _log("statusline.state_failed", sid=sid, err=repr(exc))
        merged = sessions.setdefault(sid, {})
        merged["project"] = _text(job.get("project")) or merged.get("project")
        merged["repair"] = bool(merged.get("repair") or job.get("repair"))
        merged["work"] = bool(merged.get("work") or job.get("work"))
        merged["poll"] = job.get("poll", True)          # the latest payload decides
    for sid, job in sessions.items():
        now = time.time()
        summary = _read_json(paths.summary_path(), None)
        account = (_dig(summary, "sessions", sid, "account")
                   or _dig(_read_json(paths.running_path(), None), "sessions", sid, "account"))
        # a mid-session account switch with no Stop since: re-stamp (cheap when the
        # credentials key is unchanged; skipped when no stamp exists yet)
        if account:
            try:
                from . import accounts as _accts
                refreshed, _changed, _prev = _accts.refresh_account(sid, cfg)
                account = refreshed or account
            except Exception:
                pass
        if job["repair"]:
            _repair_session({"sid": sid, "summary": summary, "account": account,
                             "project": job.get("project") or os.getcwd()}, cfg, now)
        if job["work"]:
            _write_work(sid)
        try:
            if job.get("poll"):
                from . import usage_api
                usage_api.poll(cfg, account=account)
        except Exception:
            pass
        _write_credits(account)
        # finished agents that missed their SubagentStop (T1.c6, at most once per 60 s)
        try:
            from . import liveness
            liveness.sweep_if_due(sid, cfg)
        except Exception:
            pass


def _write_credits(account):
    """3.38.0: ``credits.json`` for the credits line; nothing is opened while the login has no credits on."""
    try:
        from . import db, limits
        if not (limits.credits() or {}).get("enabled") and not os.path.exists(limits._ledger(limits.SPENT)):
            return
        conn = db.connect()
        try:
            limits.write_spent(conn, account)
        finally:
            db.close(conn)
    except Exception as exc:
        _log("statusline.credits_failed", err=repr(exc))


def run_background():
    """The child: run the queued jobs until the queue is empty, then release the lock.

    3.33.1 (GitHub #19): the summary child's lock rules (3.32.10, GitHub #12). A batch past the 10 min stale age let
    the next request start a second child, and every child rewrote and removed the lock whoever held it. The lock is
    refreshed from a heartbeat thread while it names this process, a child that lost it stops after its batch and
    leaves it, a batch of SLOW_PASS_S or more is logged with its time, and a newer install hands the queue to a fresh
    child. Writes nothing to stdout; failures go to the hooks log.
    """
    import threading

    from . import config as config_mod
    from . import summary as summary_mod

    lock = _sampler_path("child.lock")
    stop = threading.Event()
    handover = False
    try:
        summary_mod._write_lock(lock, "background")
        threading.Thread(target=summary_mod._heartbeat, args=(lock, stop), daemon=True).start()
        cfg = config_mod.load()
        while True:
            jobs = _take_jobs()
            if not jobs:
                break
            t0 = time.time()
            _run_jobs(jobs, cfg)
            took = time.time() - t0
            if took >= summary_mod.SLOW_PASS_S:
                _log("statusline.background_slow", seconds=round(took, 1), jobs=len(jobs))
            if not summary_mod._owns(lock):
                break                                      # taken over: its owner drains the queue
            if os.path.exists(_sampler_path("queue.jsonl")) and summary_mod._newer_installed():
                handover = True
                break
    except Exception as exc:
        _log("statusline.background_failed", err=repr(exc))
    finally:
        stop.set()
        if summary_mod._owns(lock):
            try:
                os.remove(lock)
            except OSError:
                pass
    if handover:
        _log("statusline.background_handover")
        request_background()                               # the queue left in place goes to a fresh child


def _mismatch(payload, cfg):
    """Design §D step 4: the main thread ran on a model it was not pinned to."""
    agent = _text(_dig(payload, "agent", "name"))
    model = _text(_dig(payload, "model", "id"))
    if not agent or not model:
        return None
    pinned = _dig(cfg, "pinned_models", agent)
    pinned = _text(pinned)
    if not pinned or pinned == model:
        return None
    from . import prices                  # lazy: the hot path keeps module-level imports minimal
    if prices.normalize_model(pinned) == prices.normalize_model(model):
        lost_window = "[1m]" in pinned.lower() and "[1m]" not in model.lower()
        if not lost_window:                # same model; a gained [1m] is not a fallback
            return None
    return {"kind": "model_mismatch", "agent": agent, "expected": pinned, "seen": model}


# --------------------------------------------------------------------------- change path

def _account_key(account):
    """Ledger key for an account that SessionStart has not stamped yet.

    ``window_instances`` has a composite TEXT primary key and SQLite treats two
    NULLs as distinct, so a NULL account would insert a fresh instance row on
    every change.  ``""`` keeps the upsert idempotent and still joins against
    the ``utilization`` rows written from the same samples; ``pa-ledger recalc``
    remaps it once the account is known.
    """
    return _text(account) or ""


def _window_duration(cfg, window):
    key = "five_hour" if window == "five_hour" else "default"
    return _cfg_num(cfg, "fit.window_durations_s.%s" % key,
                    FIVE_HOUR_S if key == "five_hour" else DEFAULT_WINDOW_S)


def _drain_spool(conn, sid, state):
    """Append-only drain of ``spool/<sid>.jsonl`` into ``utilization``.

    The read starts at the byte offset recorded in ``<sid>.last.json`` and stops
    after the last complete line, so a hook draining the same file concurrently
    can neither lose nor duplicate a row (``utilization`` is INSERT OR IGNORE on
    ``UNIQUE(session_id, ts, window)`` anyway).
    """
    from . import db

    path = paths.spool_path(sid)
    size = fsutil.file_size(path)
    offset = int(_num(state.get("spool_offset"), 0) or 0)
    if size < offset:
        offset = 0
    if size <= offset:
        return 0
    try:
        with open(path, "rb") as handle:
            handle.seek(offset)
            blob = handle.read()
    except OSError:
        return 0
    end = blob.rfind(b"\n")
    if end < 0:
        return 0
    rows = 0
    for raw in blob[:end].split(b"\n"):
        raw = raw.strip()
        if not raw:
            continue
        try:
            entry = json.loads(raw.decode("utf-8", "replace"))
        except ValueError:
            continue
        if not isinstance(entry, dict):
            continue
        ts = entry.get("ts")
        windows = entry.get("windows")
        if not ts or not isinstance(windows, dict):
            continue
        for window, node in windows.items():
            if not isinstance(node, dict):
                continue
            resets = parse_epoch(node.get("resets_at"))
            db.insert_utilization(conn, {
                "ts": ts, "account": _account_key(entry.get("account")),
                "machine": entry.get("machine"),
                "session_id": sid, "window": window, "pct": _num(node.get("pct"), None),
                "resets_at": int(resets) if resets is not None else None,
                "session_cost": _num(entry.get("session_cost"), None),
                "model": entry.get("model"), "source": entry.get("source") or "statusline",
                "reason": entry.get("reason"),
            })
            rows += 1
        if entry.get("reason") == "miss" or entry.get("also") == "miss":
            cache = entry.get("prompt_cache") or {}
            db.insert_event(conn, "cache_miss", detail={
                "misses": cache.get("misses"), "cause": cache.get("last_miss_cause"),
                "at": cache.get("last_miss_at"),
                "recache_tokens_if_cold": cache.get("recache_tokens_if_cold"),
            }, session_id=sid, account=entry.get("account"), ts=ts)
        alert = entry.get("alert")
        if isinstance(alert, dict):
            db.insert_event(conn, "model_mismatch", detail=alert, session_id=sid,
                            account=entry.get("account"), ts=ts)
    state["spool_offset"] = offset + end + 1
    return rows


def _instances(conn, cfg, sid, prev, cur, account):
    """Design §E.3/§E.4 bookkeeping: one ``window_instances`` row per instance.

    This milestone *stores* instances; the fit itself (``pa.fit``) lands later,
    so ``pct_per_dollar``/``fit_*`` stay NULL.
    """
    from . import db

    drop_pct = _cfg_num(cfg, "fit.drop_reset_pct", DROP_RESET_PCT)
    old = (prev or {}).get("windows") or {}
    stamp = cur.get("ts") or utc_stamp()
    account = _account_key(account)
    made = 0
    for window, node in (cur.get("windows") or {}).items():
        resets = parse_epoch(node.get("resets_at"))
        if resets is None:
            continue
        resets = int(resets)
        before = old.get(window) if isinstance(old, dict) else None
        old_resets = parse_epoch(before.get("resets_at")) if isinstance(before, dict) else None
        reset_source = None
        started_at = int(resets - _window_duration(cfg, window))
        if old_resets is None or int(old_resets) != resets:
            reset_source = "resets_at"
        else:
            old_pct = _num(before.get("pct"), None)
            new_pct = _num(node.get("pct"), None)
            if old_pct is not None and new_pct is not None and (old_pct - new_pct) >= drop_pct:
                reset_source = "drop"
                started_at = int(parse_epoch(cur.get("epoch")) or time.time())
                db.insert_event(conn, "reset", detail={
                    "window": window, "resets_at": resets, "pct_from": old_pct,
                    "pct_to": new_pct, "source": "drop",
                }, session_id=sid, account=account, ts=stamp)
        existing = None
        try:
            existing = conn.execute(
                "SELECT first_seen, reset_source FROM window_instances "
                "WHERE account IS ? AND window=? AND resets_at=?",
                (account, window, resets)).fetchone()
        except Exception:
            existing = None
        row = {"account": account, "window": window, "resets_at": resets,
               "last_seen": stamp}
        if existing is None:
            row["first_seen"] = stamp
            row["started_at"] = started_at
            row["reset_source"] = reset_source or "resets_at"
            made += 1
        elif reset_source == "drop":
            row["started_at"] = started_at
            row["reset_source"] = "drop"
        db.upsert_window_instance(conn, row)
    return made


def _check_disk(cfg, state):
    """Refresh the ``state/disk_low`` marker line 4 reads.

    Change path only, and at most once per heartbeat: ``disk_free_mb`` imports
    ``shutil`` (~17 ms on this box), which has no business on a refresh that is
    only meant to touch small JSON files.
    """
    now = time.time()
    last = _num(state.get("disk_checked_ts"), 0) or 0
    if last and (now - last) < _cfg_num(cfg, "sampling.heartbeat_s", HEARTBEAT_S):
        return
    minimum = _cfg_num(cfg, "ledger.disk_min_free_mb", DISK_MIN_FREE_MB)
    marker = paths.state_path("disk_low")
    free = fsutil.disk_free_mb(paths.ledger_dir())
    state["disk_checked_ts"] = now
    try:
        if free and free < minimum:
            fsutil.atomic_write_text(marker, "%.1f\n" % free)
        elif os.path.exists(marker):
            os.remove(marker)
    except OSError:
        pass


def _on_change(cfg, sid, prev, cur, state, final=True, touched=None):
    """The rare path: sqlite, spool drain, instance detection, summary rebuild.

    The child batches (3.24 T9): ``final=False`` drains and records instances only, adding
    cur's ``(account, window, resets_at)`` to ``touched``; the batch's last change
    (``final=True``) refits every touched instance and rebuilds the summary once.
    """
    from . import db

    touched = set() if touched is None else touched
    account = _account_key(cur.get("account"))
    for window, node in (cur.get("windows") or {}).items():
        resets = parse_epoch(node.get("resets_at"))
        if resets is not None:
            touched.add((account, window, int(resets)))
    readers = None
    conn = db.connect()
    try:
        if db.schema_version(conn) != db.SCHEMA_VERSION:
            db.migrate(conn)
        rows = _drain_spool(conn, sid, state)
        made = _instances(conn, cfg, sid, prev, cur, cur.get("account"))
        try:
            conn.commit()
        except Exception:
            pass
        if not final:
            _log("statusline.change", sid=sid, util_rows=rows, instances=made, batched=True)
            return
        # Build union readers once per change (copy mode; a failure → local only)
        try:
            from . import config as _config
            extra = _config.extra_root_entries(cfg)
            if extra:
                readers = db.union_readers(extra, include_local=False)
        except Exception:
            readers = None
        # refit touched instances (lazy import; hot path and module-level imports untouched)
        for account, window, resets in sorted(touched):
            try:
                from . import fit as _fit
                f = _fit.refit_instance(conn, cfg, account, window, resets,
                                        readers=readers)
                try:
                    conn.commit()
                except Exception:
                    pass
                _log("statusline.refit", window=window,
                     method=f.get("method"), quality=f.get("quality"))
            except Exception:
                pass
        try:                                     # 3.30.8: the pool rebuilds once each week closes
            from . import fit as _fit
            if _fit.build_pool_if_stale(conn, cfg, readers=readers):
                _log("statusline.pool_rebuilt")
        except Exception:
            pass
        _rebuild_summary(conn, cfg, readers=readers)
        _log("statusline.change", sid=sid, util_rows=rows, instances=made)
    finally:
        # close union reader connections
        for rd in (readers or []):
            try:
                rc = rd.get("conn")
                if rc is not None:
                    db.close(rc)
            except Exception:
                pass
        db.close(conn)
    if final:
        _check_disk(cfg, state)


def _rebuild_summary(conn, cfg, readers=None):
    """``pa.summary.rebuild(conn, cfg, windows_only=True)`` when it exists yet."""
    try:
        from . import summary as summary_mod
    except Exception as exc:
        _log("statusline.summary_absent", err=repr(exc))
        return False
    rebuild = getattr(summary_mod, "rebuild", None)
    if rebuild is None:
        _log("statusline.summary_absent", err="no rebuild()")
        return False
    try:
        rebuild(conn, cfg, windows_only=True, readers=readers)
        return True
    except TypeError:
        try:
            rebuild(conn, cfg)
            return True
        except Exception as exc:
            _log("statusline.summary_failed", err=repr(exc))
    except Exception as exc:
        _log("statusline.summary_failed", err=repr(exc))
    return False


# --------------------------------------------------------------------------- entry

def read_payload(stream=None):
    """Parse the statusline JSON from stdin; ``{}`` when it is unusable."""
    try:
        handle = stream if stream is not None else getattr(sys.stdin, "buffer", sys.stdin)
        raw = handle.read()
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", "replace")
        data = json.loads(raw) if raw and raw.strip() else {}
        _dump_input(raw, data)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _dump_input(raw, data):
    """Probe for T14 (which fields the harness sends): when ``<project>/.run/statusline-dump``
    exists (created by hand), write ``raw`` verbatim to ``.run/statusline-input-<n>.json``,
    n = lowest free of 1..20; past 20 write nothing. Never raises."""
    try:
        run = os.path.join(project_dir_of(data if isinstance(data, dict) else {}), ".run")
        if not os.path.exists(os.path.join(run, "statusline-dump")):
            return
        for n in range(1, 21):
            path = os.path.join(run, "statusline-input-%d.json" % n)
            if not os.path.exists(path):
                with open(path, "x", encoding="utf-8", newline="") as fh:
                    fh.write(raw)
                return
    except Exception:
        pass


def _emit(text):
    try:
        sys.stdout.write((text or "") + "\n")
        sys.stdout.flush()
    except Exception:
        try:
            sys.stdout.buffer.write(((text or "") + "\n").encode("utf-8", "replace"))
            sys.stdout.buffer.flush()
        except Exception:
            pass


def main(argv=None):
    """Print first, sample second (design §D); always return 0.  ``sample`` only spools and
    queues: the slow paths run in the detached child, so the process exits in milliseconds."""
    try:                                  # UTF-8 + LF whatever the console default is
        sys.stdout.reconfigure(encoding="utf-8", errors="replace", newline="\n")
    except Exception:
        pass
    payload = read_payload()
    try:
        from . import config as config_mod

        cfg = config_mod.load()
        live = config_mod.enabled(cfg)
    except Exception as exc:
        _log("statusline.config_failed", err=repr(exc))
        cfg, live = {}, True
    try:
        if live:
            text = render(payload, cfg)
        else:
            sl = sl_config(cfg)
            text = _line1(payload, None, cfg, sl, time.time())
    except Exception as exc:
        _log("statusline.render_failed", err=repr(exc))
        text = None
    if not text:                          # always print at least a line 1
        text = _fallback(payload)
    _emit(text)
    if live:
        try:
            sample(payload, cfg)
        except Exception as exc:
            _log("statusline.sample_failed", err=repr(exc))
    return 0


if __name__ == "__main__":
    if "--background" in sys.argv[1:]:
        run_background()
        raise SystemExit(0)
    raise SystemExit(main())
