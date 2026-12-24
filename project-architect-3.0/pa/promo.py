"""3.37.0 (the developer, 2026-12-22): usage promotions, read from Claude Code's own notice and kept in the ledger.

A promotion counts usage at a fraction of its rate against the five-hour and weekly limits (Holiday 2026: "Up to 2x
usage until Jan 3, 4pm PT", from 2026-12-21). The usage API says nothing of it; Claude Code shows it on its usage
bar from a cached feature flag in ``.claude.json`` (``cachedGrowthBookFeatures.tengu_rate_limit_promo_notices``,
undocumented: when it moves, :func:`observe` finds nothing and the fit falls back to a window's own early reading).

:func:`observe` (session start) records each promotion once in ``<ledger>/promotions.json``: its text, multiplier,
start (when first seen; the Holiday 2026 one is seeded with 2026-12-21 08:00 UTC, midnight PT) and end. The fit pools
promotion windows only with each other (:func:`status_at`).
"""

import datetime as dt
import json
import os
import re
import time

from . import paths

FLAG = "tengu_rate_limit_promo_notices"
FILE = "promotions.json"
_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                       "dec"), 1)}
_TEXT_RE = re.compile(r"(?P<mult>\d+(?:\.\d+)?)\s*x\b.*?\buntil\s+(?P<mon>[A-Za-z]{3})[a-z]*\.?\s+(?P<day>\d{1,2})"
                      r"(?:,?\s*(?P<hour>\d{1,2})(?::(?P<min>\d{2}))?\s*(?P<ampm>am|pm))?(?:\s*(?P<tz>PT|PST|PDT|UTC))?",
                      re.I)
# One-time seeds: a promotion whose start the notice cannot give (it was first seen after it began).
SEEDS = {"Up to 2x usage until Jan 3, 4pm PT": "2026-12-21T08:00:00Z"}
_WINDOW_S = {"five_hour": 5 * 3600, "seven_day": 7 * 86400}
_CACHE = {"path": None, "mtime": None, "rows": ()}


def path():
    return os.path.join(paths.ledger_dir(), FILE)


def _pt_offset_h(year, month, day):
    """US Pacific's UTC offset on that date: -7 in daylight time (2nd Sunday of March to 1st Sunday of November)."""
    def nth_sunday(m, n):
        d = dt.date(year, m, 1)
        d += dt.timedelta(days=(6 - d.weekday()) % 7)
        return d + dt.timedelta(weeks=n - 1)
    d = dt.date(year, month, day)
    return -7 if nth_sunday(3, 2) <= d < nth_sunday(11, 1) else -8


def parse(text, now=None):
    """``{multiplier, end}`` (end: epoch seconds) from a notice like ``Up to 2x usage until Jan 3, 4pm PT``, else
    None. The year is the next one in which that date is still ahead of ``now``; no time of day means its end."""
    m = _TEXT_RE.search(str(text or ""))
    if not m or m.group("mon")[:3].lower() not in _MONTHS:
        return None
    now = now if now is not None else time.time()
    month, day = _MONTHS[m.group("mon")[:3].lower()], int(m.group("day"))
    hour, minute = 23, 59
    if m.group("hour"):
        hour, minute = int(m.group("hour")) % 12 + (12 if m.group("ampm").lower() == "pm" else 0), int(m.group("min") or 0)
    tz = (m.group("tz") or "PT").upper()
    year = dt.datetime.fromtimestamp(now, dt.timezone.utc).year
    for y in (year, year + 1):
        try:
            off = 0 if tz == "UTC" else (-8 if tz == "PST" else -7 if tz == "PDT" else _pt_offset_h(y, month, day))
            end = dt.datetime(y, month, day, hour, minute, tzinfo=dt.timezone(dt.timedelta(hours=off))).timestamp()
        except ValueError:
            return None
        if end > now - 86400:
            return {"multiplier": float(m.group("mult")), "end": end}
    return None


def notices(claude_json=None):
    """The rate-limit promotion notices Claude Code has cached (``[{bar, text, variant}]``), or []."""
    if claude_json is None:
        from . import accounts
        claude_json = accounts.claude_json_path()
    try:
        with open(claude_json, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    out = []
    for block in ("cachedGrowthBookFeatures", "cachedFeatureFlags"):
        v = (data.get(block) or {}).get(FLAG) if isinstance(data.get(block), dict) else None
        for n in v if isinstance(v, list) else []:
            if isinstance(n, dict) and isinstance(n.get("text"), str) and n not in out:
                out.append(n)
    return out


def recorded():
    """The recorded promotions ``[{text, multiplier, start, end, bar, first_seen}]`` (start/end epoch seconds)."""
    try:
        p = path()
        mtime = os.path.getmtime(p) if os.path.isfile(p) else None
    except OSError:
        p, mtime = "", None
    if p == _CACHE["path"] and mtime == _CACHE["mtime"]:
        return list(_CACHE["rows"])
    rows = []
    if mtime is not None:
        try:
            with open(p, encoding="utf-8") as fh:
                data = json.load(fh)
            rows = [r for r in (data.get("promotions") or []) if isinstance(r, dict)
                    and isinstance(r.get("start"), (int, float)) and isinstance(r.get("end"), (int, float))]
        except (OSError, ValueError, AttributeError):
            rows = []
    _CACHE.update(path=p, mtime=mtime, rows=tuple(rows))
    return rows


def observe(now=None, claude_json=None):
    """Record each promotion Claude Code shows that the ledger does not hold yet; returns the new rows."""
    now = now if now is not None else time.time()
    have = {r.get("text") for r in recorded()}
    new = []
    for n in notices(claude_json):
        text = n["text"].strip()
        if text in have:
            continue
        got = parse(text, now)
        if not got or got["end"] <= now:
            continue
        seed = SEEDS.get(text.split(" \u00b7 ")[0].strip())
        start = dt.datetime.fromisoformat(seed.replace("Z", "+00:00")).timestamp() if seed else now
        new.append({"text": text, "multiplier": got["multiplier"], "start": min(start, now), "end": got["end"],
                    "bar": n.get("bar"), "first_seen": now, "source": "Claude Code's usage-bar notice"})
    if new:
        from . import fsutil
        os.makedirs(os.path.dirname(path()), exist_ok=True)
        fsutil.locked_update(path(), lambda d: dict(d if isinstance(d, dict) else {},
                                                    promotions=list((d or {}).get("promotions") or []) + new),
                             default={})
        _CACHE["path"] = None
    return new


def active(at=None):
    """The recorded promotion running at ``at`` (epoch; default now), or None."""
    at = at if at is not None else time.time()
    for r in recorded():
        if r["start"] <= at < r["end"]:
            return r
    return None


def status_at(window, resets_at):
    """The promotion text a window of kind ``window`` ending at ``resets_at`` ran under (judged at its middle), or
    None: windows with equal status are pooled together, and only those."""
    try:
        end = float(resets_at)
    except (TypeError, ValueError):
        try:
            end = dt.datetime.fromisoformat(str(resets_at).replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    r = active(end - _WINDOW_S.get(window, 5 * 3600) / 2.0)
    return r["text"] if r else None
