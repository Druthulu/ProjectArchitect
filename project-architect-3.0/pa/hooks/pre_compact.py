"""PreCompact: no compaction in a PA3 project (3.36.6, GitHub #28).

The mod refuses every compaction itself (its ``session.compact`` hook) and answers its own display trim through
pa-watch, so a compaction never reaches Claude Code's own compaction, where this settings hook runs: on a personal
plan the hook stays idle. Claude Code's built-in guard (``cc-plugin-sec-default``: a Team or Enterprise login, a
computer with managed settings) passes over those mod hooks when PA3's mods are installed as the user's, not the
organization's. Then ``/compact``, auto-compact, or a display trim nobody answered reach Claude Code's compaction,
which runs on a model and can keep the whole main session (#28: 2.9M tokens kept, then "Prompt is too long" at every
message). This hook refuses those too.

It refuses where the mod would be active: a project whose ``.claude/pa.json`` says ``mod: on``, PA_MOD_OFF unset (as
``health.mod_on``). Input: ``trigger`` (manual | auto), ``custom_instructions``, ``cwd``, ``session_id``, and
``agent_id`` in a subagent (the mod refuses agents' compactions as well).
"""

import os

from .. import log
from . import governed, project_config, sid_of

REASON = ("PA3 replaces compaction with its journal: a fresh session picks up where this one left off "
          "(/exit, then claude).")


def refuses(inp):
    """True when the call is in a PA3 project with the mod on and PA_MOD_OFF unset."""
    root = governed(inp)
    if not root or os.environ.get("PA_MOD_OFF", "") not in ("", "0"):
        return False
    return project_config(root).get("mod") == "on"


def run(inp, cfg):
    inp = inp or {}
    if not refuses(inp):
        return None
    log.log("pre_compact_block", session=sid_of(inp), trigger=inp.get("trigger"), agent=inp.get("agent_id"))
    return {"decision": "block", "reason": REASON}
