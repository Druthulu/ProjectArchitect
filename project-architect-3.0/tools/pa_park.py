#!/usr/bin/env python
"""pa_park.py -- wait at a safe point while a PA3 update installs and reloads, then say to go on (3.36.7).

    PY tools/pa_park.py [--root <project>] [--max-wait 110] [--poll 1]

The mod asks an agent in a turn (Claude, an expert, a coder) to reach a safe point and run this when a found PA3
release is ready to install; the agent's turn never ends, so no report is spent and nothing has to resume it. It reads
`.run/mod/park.json` (the mod writes it: `{version, state, at, why?}`, state asked|installing|done|off) every --poll
seconds and prints one line:
  done        "The PA3 update is in (<version>). Go on with your work where you left it."
  off         "The PA3 update was put off (<why>). Go on with your work where you left it."
  no file     "No PA3 update is waiting. Go on with your work."
  stale       an asked or installing file older than 30 minutes is taken as put off (the mod went away).
After --max-wait seconds (default 110, under Claude Code's 2-minute Bash default) still asked or installing:
"PA3 is still installing. Run the same command again now." Always exit 0. The project root: --root, else the nearest
folder up from here holding `.claude/pa.json`, else here. Stdlib only.
"""

import argparse
import json
import os
import sys
import time

PARK_FILE = os.path.join(".run", "mod", "park.json")
STALE_S = 30 * 60
WAITING = ("asked", "installing")


def find_root(start):
    d = os.path.abspath(start)
    while True:
        if os.path.isfile(os.path.join(d, ".claude", "pa.json")):
            return d
        up = os.path.dirname(d)
        if up == d:
            return os.path.abspath(start)
        d = up


def read_park(root):
    """The park file's fields, or None when it is missing or unreadable."""
    try:
        with open(os.path.join(root, PARK_FILE), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def verdict(doc, now_ms):
    """The line to print for this read, or None to keep waiting."""
    if doc is None:
        return "No PA3 update is waiting. Go on with your work."
    state = str(doc.get("state") or "")
    version = str(doc.get("version") or "")
    at = doc.get("at")
    if state in WAITING and isinstance(at, (int, float)) and now_ms - at > STALE_S * 1000:
        state, why = "off", "PA3 stopped answering"
    else:
        why = str(doc.get("why") or "")
    if state == "done":
        return "The PA3 update is in%s. Go on with your work where you left it." % (" (%s)" % version if version else "")
    if state in WAITING:
        return None
    return "The PA3 update was put off%s. Go on with your work where you left it." % (" (%s)" % why if why else "")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pa_park.py", description=__doc__.split("\n", 1)[0])
    ap.add_argument("--root", default="")
    ap.add_argument("--max-wait", type=float, default=110.0)
    ap.add_argument("--poll", type=float, default=1.0)
    a = ap.parse_args(argv)
    root = os.path.abspath(a.root) if a.root else find_root(os.getcwd())
    end = time.time() + max(0.0, a.max_wait)
    while True:
        line = verdict(read_park(root), time.time() * 1000)
        if line is not None:
            print(line)
            return 0
        if time.time() >= end:
            print("PA3 is still installing. Run the same command again now.")
            return 0
        time.sleep(max(0.05, a.poll))


if __name__ == "__main__":
    sys.exit(main())
