"""The Claude subscription tier in use, and the project's ladder for it (3.37.5; developer 2026-12-24).

    pa_ledger.py ladder show  [--project DIR]
    pa_ledger.py ladder set   AGENT [--model NAME] [--effort LEVEL] [--tier pro|max|ultra] [--project DIR]
    pa_ledger.py ladder clear [AGENT] [--tier pro|max|ultra] [--project DIR]
    pa_ledger.py ladder keep  [--project DIR]        the recommended models are fine: no reminder

pa.json's ``ladder`` holds the developer's own models and efforts, one ladder per tier (pa/install/ladder.py ``tidy``).  Only the
ladder of the tier in use counts; the others wait.  :func:`check` runs at a session start and at every agent's start (``ladder-row``):
when the tier is another than last time it files the change (``.run/mod/tier.json``), renders the agent files for it and leaves
one note for the mod (``.run/mod/ladder-note.json``).  A tier that can't be read is never a change.
"""

import argparse
import json
import os
import sys
import time

STATE = ".run/mod/tier.json"            # {tier, at, remind_until?}: per machine; the statusline reads it
NOTE = ".run/mod/ladder-note.json"      # {notes: [{kind: back | tier, text}]}: the mod shows each once (feed.ts LADDER_NOTE)
REMIND_S = 86400                        # the statusline's yellow line after a change to a tier without a ladder
SHORT = {"expert": "pa-expert", "coder": "pa-coder", "thinker": "pa-thinker", "deep-thinker": "pa-thinker@deep",
         "deepthinker": "pa-thinker@deep", "planner": "pa-planner", "curator": "memory-curator"}


def _ladder():
    from .install import ladder
    return ladder


def _pa_path(root):
    return os.path.join(root, ".claude", "pa.json")


def read_pa(root):
    from . import fsutil
    doc = fsutil.read_json(_pa_path(root), None)
    return doc if isinstance(doc, dict) else {}


def write_pa(root, doc):
    """pa.json with ``doc``, its line ends kept."""
    from . import fsutil
    path = _pa_path(root)
    with open(path, "rb") as fh:
        crlf = b"\r\n" in fh.read()
    text = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
    fsutil.atomic_write_text(path, text.replace("\n", "\r\n") if crlf else text)


def live_tier(pa=None, cdir=None):
    """``(tier, source)``: set by hand for the login (``override``), else its credentials (``credentials``), else what the
    project last ran on (``preset``), else ``(None, None)``.  Only the first two are certain."""
    from . import accounts
    presets = _ladder().PRESETS
    tier = accounts.override_tier()
    if tier in presets:
        return tier, "override"
    try:
        tier = accounts.login_tier(cdir)
        if tier in presets:
            return tier, "credentials"
    except Exception:
        pass
    tier = pa.get("preset") if isinstance(pa, dict) else None
    return (tier, "preset") if tier in presets else (None, None)


def add_note(root, kind, text):
    """One more line for the mod to show; an unread one stays before it."""
    from . import fsutil
    path = os.path.join(root, NOTE)
    old = fsutil.read_json(path, None)
    notes = old.get("notes") if isinstance(old, dict) and isinstance(old.get("notes"), list) else []
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fsutil.atomic_write_json(path, {"notes": notes + [{"kind": kind, "text": text}]}, indent=1)


def apply(root, tier, pa=None):
    """The agent files and pa.json ``preset`` as ``tier`` and its ladder say (the session start's own writer)."""
    from .hooks import session_start
    ladder = _ladder()
    if not os.path.isfile(os.path.join(root, ".claude", "pa3-managed.json")):
        return
    pa = read_pa(root) if pa is None else pa
    own = ladder.own(pa.get("ladder"), tier)
    agents = os.path.join(root, ".claude", "agents")
    todo = ladder.mismatches(agents, tier, own)
    if todo:
        session_start._ladder_apply(root, agents, todo, tier, own)
    if pa.get("preset") != tier:
        write_pa(root, dict(pa, preset=tier))


def change_text(old, new, ladders):
    """What the developer is told when the tier went from ``old`` to ``new``; ``ladders``: pa.json's, tidy."""
    ladder = _ladder()
    title = ladder.TITLES[new]
    others = [ladder.TITLES[p] for p, n in ladder.NAMES.items() if p != new and ladders.get(n)]
    kept = " Your %s ladder%s kept." % (" and ".join(others), " is" if len(others) == 1 else "s are") if others else ""
    head = "Claude subscription tier changed: %s \u2192 %s." % (ladder.TITLES[old], title)
    if ladders.get(ladder.NAMES[new]):
        return "%s Your %s ladder is in use now.%s" % (head, title, kept)
    if others:
        return ("%s You have no ladder for %s yet, so every agent runs on our recommended models.%s To set one up for %s, "
                "just tell me." % (head, title, kept, title))
    return "%s Every agent now runs on the models we recommend for %s." % (head, title)


def filed_text(ladders, dropped, tier, back=False):
    """What the developer is told when a ladder from before 3.37.5 was cleaned and filed under the tier in use."""
    ladder = _ladder()
    mine = ladders.get(ladder.NAMES[tier], {})
    text = ""
    if mine:
        text = "Your own models and efforts are %s: %s. They count for the Claude subscription tier %s; another tier gets its own ladder." % (
            "back" if back else "filed", ladder.describe(mine), ladder.TITLES[tier])
    if dropped:
        text += "%sLeft out of your ladder, because it sets nothing: %s." % (" " if text else "", ", ".join(dropped))
    return text


def check(root, tier, source, now=None):
    """Files the tier in use; on a change, everything that follows from it.  Returns the text for the developer, or None."""
    from . import fsutil
    ladder = _ladder()
    if tier not in ladder.PRESETS or source not in ("override", "credentials") or not os.path.isfile(_pa_path(root)):
        return None
    path = os.path.join(root, STATE)
    state = fsutil.read_json(path, None)
    old = state.get("tier") if isinstance(state, dict) else None
    if old == tier:
        return None
    now = time.time() if now is None else now
    os.makedirs(os.path.dirname(path), exist_ok=True)
    lock = path + ".lock"
    try:
        os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
    except OSError:                                         # another agent's start is at it; a lock left behind goes
        try:
            if time.time() - os.path.getmtime(lock) > 30:
                os.remove(lock)
        except OSError:
            pass
        return None
    try:
        pa = read_pa(root)
        # an entry without a tier was written for the tier in use until now
        ladders, _dropped = ladder.tidy(pa.get("ladder"), old if old in ladder.PRESETS else tier)
        if isinstance(pa.get("ladder"), dict) and pa["ladder"] != ladders:
            pa["ladder"] = ladders
            write_pa(root, pa)
        new, text = {"tier": tier, "at": int(now)}, None
        if old in ladder.PRESETS:
            text = change_text(old, tier, ladders)
            if ladders and not ladders.get(ladder.NAMES[tier]):
                new["remind_until"] = int(now) + REMIND_S
        fsutil.atomic_write_json(path, new, indent=1)
        if text:
            add_note(root, "tier", text)
            apply(root, tier, pa)
        return text
    finally:
        try:
            os.remove(lock)
        except OSError:
            pass


def remind(root, now=None):
    """The statusline's reminder: the tier's name while the day after a change to a tier without a ladder lasts, else ''."""
    from . import fsutil
    ladder = _ladder()
    state = fsutil.read_json(os.path.join(root, STATE), None)
    if not isinstance(state, dict) or state.get("tier") not in ladder.PRESETS or not isinstance(state.get("remind_until"), (int, float)):
        return ""
    if (time.time() if now is None else now) >= state["remind_until"] or ladder.own(read_pa(root).get("ladder"), state["tier"]):
        return ""
    return ladder.TITLES[state["tier"]]


def _stop_reminding(root):
    from . import fsutil
    path = os.path.join(root, STATE)
    state = fsutil.read_json(path, None)
    if isinstance(state, dict) and state.pop("remind_until", None) is not None:
        fsutil.atomic_write_json(path, state, indent=1)


# --- the command ------------------------------------------------------------------------------------------------

def _model(word):
    """A model as the developer may say it (``opus``, ``Fable 5.2``, an id) as the id an agent starts on."""
    import re
    ladder = _ladder()
    w = word.strip()
    short = {"opus": ladder._OPUS, "sonnet": ladder._SONNET, "fable": ladder._FABLE, "haiku": ladder._RETRIEVER_ROW["model"]}
    low = re.sub(r"\s+", "-", w.lower().replace("claude ", "").replace(".", "-"))
    if low in short:
        return short[low]
    m = re.match(r"^(?:claude-)?(opus|sonnet|fable|haiku)-(\d+(?:-\d{1,2})?)(\[1m\])?$", low)
    return "claude-%s-%s[1m]" % (m.group(1), m.group(2)) if m else w


def table(root, tier, source):
    """The lines of ``show``."""
    ladder = _ladder()
    pa = read_pa(root)
    ladders, dropped = ladder.tidy(pa.get("ladder"), tier)
    own = ladders.get(ladder.NAMES[tier], {})
    where = {"override": "set by hand", "credentials": "from your login"}.get(source, "not readable just now; the last one known")
    out = ["Claude subscription tier: %s (%s)" % (ladder.TITLES[tier], where), "",
           "%-18s %-22s %-8s %s" % ("Agent", "Model", "Effort", "Chosen by")]
    for agent in ladder.SLOTS:
        kind = agent.split("@", 1)[0]
        row = ladder.row(agent, tier, own) or ladder.row(kind, tier, own) or (ladder._RETRIEVER_ROW if agent in ladder.RETRIEVERS else {})
        out.append("%-18s %-22s %-8s %s" % (agent, ladder.model_name(row.get("model")), row.get("effort") or "",
                                            "you" if ladder.setting(agent, own) else "Project Architect"))
    from . import limits
    until = limits.fable_spent(pa)                          # 3.38.0: what runs while the Fable limit is used up
    if until and any("Fable" in line for line in out):
        at = time.localtime(until)
        out += ["", "The Fable limit is used up: agents on Fable start on %s at the same effort until %s %d, %s." % (
            ladder.model_name(ladder._OPUS), time.strftime("%b", at), at.tm_mday, time.strftime("%H:%M", at))]
    if not own:
        out += ["", "No ladder for %s: every agent runs on the recommended models." % ladder.TITLES[tier]]
    for preset, name in ladder.NAMES.items():
        if preset != tier and ladders.get(name):
            out += ["", "Kept for %s, not in use: %s" % (ladder.TITLES[preset], ladder.describe(ladders[name]))]
    if dropped:
        out += ["", "Set nothing (check the spelling): %s" % ", ".join(dropped)]
    return out


def main(argv=None):
    from .hooks import find_project_root
    ladder = _ladder()
    ap = argparse.ArgumentParser(prog="pa-ledger ladder", description="The developer's own models and efforts, one ladder per "
                                 "Claude subscription tier (pa.json).")
    sub = ap.add_subparsers(dest="do", required=True)
    for name, text in (("show", "every agent's model and effort, and who chose them"), ("set", "one agent's model, effort or both"),
                       ("clear", "one agent's entry, or the whole ladder of the tier"), ("keep", "stay on the recommended models: no reminder")):
        p = sub.add_parser(name, help=text, description=text)
        p.add_argument("--project", default=None, help="the project's folder (default: this one)")
        if name in ("set", "clear"):
            p.add_argument("agent", nargs=None if name == "set" else "?", help="one of: %s; `retrievers` for the three" % ", ".join(ladder.SLOTS))
            p.add_argument("--tier", default=None, help="pro, max or ultra (default: the tier in use)")
        if name == "set":
            p.add_argument("--model", default=None, help="opus, sonnet, fable, haiku, a name (Fable 5.2) or an id")
            p.add_argument("--effort", default=None, help=", ".join(ladder.EFFORTS))
    a = ap.parse_args(argv)
    root = find_project_root(a.project or os.getcwd())
    if not root or not read_pa(root):
        sys.stderr.write("ladder: no Project Architect project here (.claude/pa.json)\n")
        return 2
    pa = read_pa(root)
    live, source = live_tier(pa)
    live = live or "max5"
    if a.do == "show":
        print("\n".join(table(root, live, source)))
        return 0
    if a.do == "keep":
        _stop_reminding(root)
        print("OK: the recommended models stay; no more reminder.")
        return 0
    tier = ladder.tier_of(a.tier) if a.tier else live
    if tier is None:
        sys.stderr.write("ladder: --tier is pro, max or ultra\n")
        return 2
    agent = (a.agent or "").strip().lower()
    agents = list(ladder.RETRIEVERS) if agent in ("retriever", "retrievers") else [SHORT.get(agent, agent)] if agent else []
    if [x for x in agents if x not in ladder.SLOTS]:
        sys.stderr.write("ladder: no such agent: %s. One of: %s\n" % (a.agent, ", ".join(ladder.SLOTS)))
        return 2
    if a.do == "set" and ladder.inherits(a.model) and [x for x in agents if x in ladder.RETRIEVERS]:   # 3.39.0
        sys.stderr.write("ladder: retrievers don't inherit the session's model; they run on Haiku. Nothing changed.\n")
        return 2
    ladders, _dropped = ladder.tidy(pa.get("ladder"), live)
    mine = ladders.setdefault(ladder.NAMES[tier], {})
    if a.do == "set":
        effort = a.effort.strip().lower() if a.effort else None
        if effort is not None and effort not in ladder.EFFORTS:
            sys.stderr.write("ladder: no such effort: %s. One of: %s\n" % (a.effort, ", ".join(ladder.EFFORTS)))
            return 2
        if not effort and not (a.model or "").strip():
            sys.stderr.write("ladder: give --model, --effort or both\n")
            return 2
        for x in agents:
            entry = dict(mine.get(x) or {})
            if a.model and a.model.strip():
                entry["model"] = _model(a.model)
            if effort:
                entry["effort"] = effort
            mine[x] = entry
    else:
        for x in agents or list(mine):
            mine.pop(x, None)
    pa["ladder"] = {n: ladders[n] for n in ladder.NAMES.values() if ladders.get(n)}
    if not pa["ladder"]:
        del pa["ladder"]
    write_pa(root, pa)
    if tier == live:
        apply(root, live)
        if a.do == "set":
            _stop_reminding(root)
    left = pa.get("ladder", {}).get(ladder.NAMES[tier], {})
    print("OK: the %s ladder: %s.%s" % (ladder.TITLES[tier], ladder.describe(left) or "empty, the recommended models",
                                       " It counts from the next agent on." if tier == live else " It counts when you are on %s." % ladder.TITLES[tier]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
