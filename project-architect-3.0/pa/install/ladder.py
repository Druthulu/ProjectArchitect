"""The model ladder: which model and effort each managed agent runs at, per plan tier (3.10.6 T2).

The installer writes ``.claude/agents/*.md`` only through :func:`render`, so a max5 or pro
account never carries rows its plan cannot serve.  ``max20`` is the shipped frontmatter
byte for byte, except ``pa-planner`` (3.24 T17), whose file carries the safe default (Opus 5.6 at
high) that every resolver fallback lands on.  3.37.0: experts and coders run at medium at most (Pro's expert
at low), with no per-task level.  3.37.5 (developer 2026-12-24): a project's pa.json ``ladder`` is read again, the one
place where a developer picks other models and efforts, the retrievers' too.  Hot path (T3's SessionStart reconcile calls :func:`mismatches`): module-level
imports stay json, os, sys, time.

Public:
    PRESETS                             ``{tier: {agent: {"model", "effort"} | None}}``; None = not installed;
                                        3.25 T6a: a ``<type>@<level>`` key is a variant row (a hinted spawn);
                                        3.37.0: only ``pa-thinker@deep`` is left
    MANAGED                             the agents the ladder owns; every other agent passes through
                                        (3.24 T3.1: MOD_MANAGED folded in, MOD_AGENTS and ``mod=`` gone)
    NAMES, TITLES, tier_of(word)        a tier's key in pa.json's ``ladder`` (pro, max, ultra), its name, its preset
    tidy(raw, preset)                   pa.json's ``ladder`` in its present shape, and what was dropped from it
    own(raw, preset)                    the ladder of one tier: the ``override`` every function below takes
    setting(agent, override)            what that ladder sets for the agent (a retriever's ``inherit`` nothing, 3.39.0)
    inherits(model)                     whether a model is Claude Code's ``inherit``
    managed(agent, override=None)       whether the ladder gives the agent a row
    row(agent, preset, override=None)   the agent's row, None when absent or unmanaged;
                                        ``agent`` may be ``<type>@<level>`` (managed when its type is)
    render(agent, pkg_text, preset, override=None)
                                        the packaged text with its frontmatter ``model:``/``effort:``
                                        lines rewritten; None = absent at this tier
    mismatches(agents_dir, preset, override=None)
                                        managed agents whose installed copy differs from the row
"""

import json     # noqa: F401  (hot-path import budget: json, os, sys, time)
import os
import sys      # noqa: F401
import time     # noqa: F401

# 3.24 T3.1: was ("expert-fable", "expert-fable-5m", "critic", "review", "auditor", "memory-curator", "plain")
# plus MOD_MANAGED ("deep-thinker",) under mod on; the Gen 3 agents left
# 3.25 T6a: one agent per role (pa-expert, pa-coder, pa-thinker); was ("expert-fable", "auditor",
# "memory-curator", "deep-thinker", "pa-planner") (3.24 T17: + pa-planner)
MANAGED = ("pa-expert", "pa-coder", "pa-thinker", "auditor", "memory-curator", "pa-planner")
# 3.37.5: the retrievers run as their files say; a project's ``ladder`` may give one a row, which the mod uses when it
# starts one (its file is not rewritten)
RETRIEVERS = ("retriever-code", "retriever-digest", "retriever-web")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
_JUDGES = ("auditor",)  # was ("auditor", "memory-curator"); before 3.24, + "critic", "review"
# 3.24 T17e: the memory curator runs Opus 5.5 at medium on every tier (developer 2026-10-12: "curator is
# opus55medium for all tiers"); it left the judges' Fable row
# 3.32.16 (developer 2026-11-12): Fable 5.2 (was claude-fable-5-1[1m]); the deep-thinker at xhigh (was max:
# Anthropic keeps max for measuring the ceiling, xhigh for the hardest work)
_FABLE = "claude-fable-5-2[1m]"
# 3.37.0 (developer 2026-12-22, the 3.37 benches): Opus 5.6 and Sonnet 5.6; were claude-opus-5-5[1m], claude-sonnet-5-5[1m]
_OPUS = "claude-opus-5-6[1m]"
_SONNET = "claude-sonnet-5-6[1m]"  # 3.27 T11: Pro's coder


def _r(model, effort):
    return {"model": model, "effort": effort}


# 3.24 T17f: the planner's effort per tier (developer 2026-10-12): Max 20x max, Max 5x high, Pro medium;
# 3.32.11 (developer 2026-11-08): Max 5x plans at max too
# 3.33.2 (developer 2026-11-28): planners xhigh on Ultra and Max (were max), high on Pro (was medium)
# 3.25 T6a: the role rows carry the old agents' values: pa-thinker was thinker, pa-thinker@deep was deep-thinker
# 3.37.0 (developer 2026-12-22): pa-expert@high (Fable medium on Ultra, Opus high elsewhere) and @xhigh left:
# medium for every expert and coder, no Fable among them (wiki Effort)
def _roles(thinker_deep):
    return [("pa-expert", _r(_OPUS, "medium")),
            ("pa-coder", _r(_OPUS, "medium")),
            ("pa-thinker", _r(_OPUS, "max")), ("pa-thinker@deep", thinker_deep)]


PRESETS = {
    # 3.37.0 (developer 2026-12-22): Ultra's auditor runs Opus at medium too (was Fable 5.2 medium)
    "max20": dict(_roles(_r(_FABLE, "xhigh"))
                  + [(a, _r(_OPUS, "medium")) for a in _JUDGES]
                  + [("memory-curator", _r(_OPUS, "medium"))]
                  + [("pa-planner", _r(_OPUS, "xhigh"))]),
    # 3.32 (developer 2026-10-30): no Fable on Max 5x: the auditor runs Opus 5.5 medium; the deep-thinker stays, asked for by name only
    "max5": dict(_roles(_r(_FABLE, "xhigh"))
                 + [(a, _r(_OPUS, "medium")) for a in _JUDGES]
                 + [("memory-curator", _r(_OPUS, "medium"))]
                 + [("pa-planner", _r(_OPUS, "xhigh"))]),
    # 3.27 T11 (developer 2026-10-13, the 3.27 benches): Pro runs pa-expert Opus low, pa-coder Sonnet medium,
    # pa-thinker Opus medium; were Opus medium, Opus medium, Opus max (the base rows)
    "pro": dict(_roles(None)
                + [("pa-expert", _r(_OPUS, "low")), ("pa-coder", _r(_SONNET, "medium")),
                   ("pa-thinker", _r(_OPUS, "medium"))]
                + [(a, _r(_OPUS, "medium")) for a in _JUDGES]
                + [("memory-curator", _r(_OPUS, "medium"))]
                + [("pa-planner", _r(_OPUS, "high"))]),
}


_RETRIEVER_ROW = _r("claude-haiku-5-5[1m]", "medium")     # as their files say (tests/test_ladder.py holds them equal)


# 3.37.5 (developer 2026-12-24): a project keeps one ladder per Claude subscription tier, so what was chosen on Pro is never
# used on Max, and is there again on the way back: ``"ladder": {"pro": {agent: {model?, effort?}}, "max": {...}}``
NAMES = {"pro": "pro", "max5": "max", "max20": "ultra"}
TITLES = {"pro": "Pro", "max5": "Max", "max20": "Ultra"}
SLOTS = MANAGED + RETRIEVERS + ("pa-thinker@deep",)       # what a ladder can set; ``pa-expert@high`` and its kind serve nobody


def tier_of(word):
    """The preset a tier's name means (``max``, ``Ultra``, ``max20``, ``Max 5x``), or None."""
    import re
    w = re.sub(r"[^a-z0-9]", "", str(word or "").lower())
    return {"pro": "pro", "max": "max5", "max5": "max5", "max5x": "max5", "ultra": "max20", "max20": "max20",
            "max20x": "max20"}.get(w)


def tidy(raw, preset):
    """``(ladder, dropped)``: pa.json's ``ladder`` as ``{tier name: {agent: {model?, effort?}}}`` with only what sets
    something.  An entry with no tier (the shape before 3.37.5) is filed under ``preset``'s; one that sets nothing
    (no such agent, ``pa-expert@high``, a misspelled effort) is dropped and named."""
    out, dropped = {}, []
    raw = raw if isinstance(raw, dict) else {}
    tiers = [(tier_of(k), v) for k, v in raw.items() if tier_of(k)]
    loose = {k: v for k, v in raw.items() if not tier_of(k)}
    for tier, entries in tiers + ([(preset, loose)] if loose else []):
        for agent, val in (entries.items() if isinstance(entries, dict) else ()):
            good = setting(agent, {agent: val}) if agent in SLOTS else {}
            if not good:
                dropped.append(agent)
                continue
            dropped.extend("%s %s" % (agent, k) for k in val if k not in good)
            if tier in NAMES:
                out.setdefault(NAMES[tier], {}).setdefault(agent, good)
    return {n: out[n] for n in NAMES.values() if n in out}, dropped


def own(raw, preset):
    """The project's ladder for ``preset``'s tier, ``{agent: {model?, effort?}}``; empty when that tier has none."""
    return tidy(raw, preset)[0].get(NAMES.get(preset), {})


def model_name(model):
    """A model id as the developer reads it: ``claude-fable-5-2[1m]`` is ``Fable 5.2``; anything else as given."""
    import re
    m = re.match(r"^claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?:-\d{8})?(?:\[[^\]]*\])?$", str(model or "").strip())
    return "%s %s%s" % (m.group(1).capitalize(), m.group(2), "." + m.group(3) if m.group(3) else "") if m else str(model or "").strip()


def describe(entries):
    """``pa-planner on Fable 5.2 at xhigh, auditor on Opus 5.5`` for one tier's ladder."""
    return ", ".join(agent + (" on " + model_name(v["model"]) if v.get("model") else "") + (" at " + v["effort"] if v.get("effort") else "")
                     for agent, v in entries.items())


def inherits(model):
    """Whether ``model`` is Claude Code's ``inherit`` (the parent's model)."""
    return isinstance(model, str) and model.strip().lower() == "inherit"


def setting(agent, override):
    """The ``{"model"?, "effort"?}`` that ``override``, one tier's ladder (:func:`own`), sets for ``agent``: a model is
    any name, an effort one of EFFORTS; anything else sets nothing. 3.39.0: a retriever's ``inherit`` sets nothing, so
    :func:`tidy` drops it and names it (a retriever is small on purpose; ``ladder set`` refuses it)."""
    own = override.get(agent) if isinstance(override, dict) else None
    out = {}
    if isinstance(own, dict):
        model, effort = own.get("model"), own.get("effort")
        if isinstance(model, str) and model.strip() and not (inherits(model) and agent.split("@", 1)[0] in RETRIEVERS):
            out["model"] = model.strip()
        if isinstance(effort, str) and effort.strip().lower() in EFFORTS:
            out["effort"] = effort.strip().lower()
    return out


def managed(agent, override=None):
    """Whether ``agent`` (a type or ``<type>@<level>``) has rows: a MANAGED type, or a retriever ``override`` (one tier's
    ladder) sets."""
    kind = agent.split("@", 1)[0]
    return kind in MANAGED or (kind in RETRIEVERS and bool(setting(kind, override)))


def row(agent, preset, override=None):
    """``{"model", "effort"}`` for ``agent`` at ``preset``; None when absent or not managed.

    3.25 T6a: ``agent`` may be a variant ``<type>@<level>``, managed when ``<type>`` is; a variant the
    table lacks is None unless ``override`` names it (then on top of the type's row).  ``override`` (3.10.6 to
    3.36, again since 3.37.5) is the project's own choice on top of the preset's row, or of Ultra's where the
    preset has none (naming the agent installs it)."""
    if not managed(agent, override):
        return None
    kind = agent.split("@", 1)[0]
    base = _RETRIEVER_ROW if kind in RETRIEVERS else PRESETS.get(preset, PRESETS["max5"]).get(agent)
    own = setting(agent, override)
    if not own:
        return dict(base) if base else None
    out = dict(base or PRESETS["max20"].get(agent) or row(kind, preset, override) or {})
    out.update(own)
    return out if out.get("model") and out.get("effort") else None


def _front(lines):
    """Index of the closing ``---`` of a leading frontmatter block, else None."""
    if not lines or lines[0].strip() != "---":
        return None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return i
    return None


def render(agent, pkg_text, preset, override=None):
    """``pkg_text`` with only the frontmatter ``model:``/``effort:`` lines set from the row;
    unmanaged agents unchanged; None = the agent is absent at this tier."""
    if agent not in MANAGED:
        return pkg_text
    r = row(agent, preset, override)
    if r is None:
        return None
    lines = pkg_text.splitlines(True)
    end = _front(lines)
    if end is None:
        return pkg_text
    for i in range(1, end):
        for key in ("model", "effort"):
            if lines[i].startswith(key + ":"):
                body = lines[i].rstrip("\r\n")
                lines[i] = "%s: %s%s" % (key, r[key], lines[i][len(body):])
    return "".join(lines)


def _installed(path):
    """``{"model", "effort"}`` from an installed agent's frontmatter, else None when missing."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except (OSError, ValueError):
        return None
    out = {"model": None, "effort": None}
    end = _front(lines) or 0
    for line in lines[1:end]:
        for key in out:
            if line.startswith(key + ":"):
                out[key] = line.split(":", 1)[1].strip()
    return out


def mismatches(agents_dir, preset, override=None):
    """Managed agents whose installed ``model``/``effort`` differ from the row, or that are
    present at a tier where they are absent, or absent where they are present."""
    out = []
    for agent in MANAGED:
        want = row(agent, preset, override)
        have = _installed(os.path.join(agents_dir, agent + ".md"))
        if (want is None) != (have is None) or (want is not None and have != want):
            out.append(agent)
    return out
