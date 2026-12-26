"""SessionStart: stamp the account, open the session and its main run.

Input (verified, recon V5): ``session_id, transcript_path, cwd, source,
agent_type?, model?, session_title?`` plus ``seconds_since_last_response`` and
``context_tokens`` on a resume.

``source`` decides what happens: ``startup``/``clear``/``fork`` open a row,
``resume`` re-stamps the account (and records ``events:account_change`` when the
developer switched accounts between runs), ``compact`` only logs -- the session
row already exists and its cost keeps accumulating.

Budget <= 600 ms, timeout 15 s: this is the one hook that may run
``claude auth status`` (~210 ms, cached on the credentials mtime).
Returns nothing -- SessionStart output would be injected into the model's
context, and D38 keeps ledger data out of it.

3.24 T6: in a ``mod: on`` project the main session's start runs the mod's health check and its
healing (pa/health.py) and, under ``upgrade: auto``, starts the offered update itself
(``tools/pa3_update.py`` detached, after the I48 checks); the lines say what broke and what was done.

3.3: an external coder's own process (``PA_EXT`` set, :func:`pa.hooks.ext_child`) only records:
the session (kind ``ext``, account ``ext:<config>``) and its run under the parent session; no
accounts row, no toast and none of the main session's duties. 3.33.2 (GitHub #22): a Claude desktop
app session (:func:`pa.hooks.desktop_app`) only records too.
"""

import os

from .. import accounts, log, paths, running, summary
from . import (agent_of, close_db, desktop_app, disk_ok, effort_of, ext_child, ext_parent, find_project_root,
               governed, now_iso, open_db, pinned_for, project_config, role_of,
               session_kind, sid_of, spool_event, status_patch, status_read,
               toast)


def run(inp, cfg):
    inp = inp or {}
    sid = sid_of(inp)
    source = str(inp.get("source") or "startup").lower()
    paths.ensure_ledger_tree()

    status = accounts.auth_status(cfg)
    email = status.get("email")
    if email:
        accounts.stamp_session(sid, email, source=status.get("source") or "auth")

    if not disk_ok(cfg):
        log.log("disk_low", session=sid, hook="session_start")

    # 3.3: an external coder only records, then nothing else runs; 3.33.2 (GitHub #22): so does a desktop-app
    # session (PA3 runs in a terminal only: no update, install, ladder or project work from it)
    if ext_child() or desktop_app():
        conn = open_db()
        try:
            _record(conn, inp, cfg, sid, source, status, email)
        finally:
            close_db(conn)
        return None

    conn = open_db()
    try:
        _record(conn, inp, cfg, sid, source, status, email)
        if source == "compact":
            # 3.29.9: the mod compacts at each task done; a compaction's start only logs (design C)
            return None
        if email:
            # the plan tier from .credentials.json: one file read, no subprocess, never raises
            accounts.restamp_tier(conn, email)
        try:
            _reconcile_ladder(inp, conn, email)
        except Exception as exc:       # fail soft: a stale model line costs a fallback, never the session
            log.log("ladder_reconcile_failed", session_id=sid, error=str(exc)[:200])
        try:
            # 3.15 T12: versioned ledger repairs, once per package version (detached, single flight)
            from .. import __version__, db
            if db.get_meta(conn, "repairs_version") != __version__:
                from .. import repairs
                repairs.request(cfg)
        except Exception as exc:       # fail soft: a repair waits for the next start
            log.log("repairs_request_failed", session_id=sid, error=str(exc)[:200])
        try:
            # 3.37.0: a usage promotion Claude Code shows on its usage bar is recorded once (pa.promo)
            from .. import promo
            promo.observe()
        except Exception as exc:
            log.log("promo_observe_failed", session_id=sid, error=str(exc)[:200])
        try:
            # 3.37.0: once a day, the models priced by no row of their own get one (detached, single flight)
            from .. import price_learn
            price_learn.request(cfg)
        except Exception as exc:
            log.log("prices_check_request_failed", session_id=sid, error=str(exc)[:200])
    finally:
        close_db(conn)

    # memory link repair: governed main session only (never a subagent)
    if not agent_of(inp):
        try:
            _ensure_memory_link(inp, cfg, sid)
        except Exception as exc:       # fail soft: the link is a convenience, the session is not
            log.log("memory_link_failed", session_id=sid, error=str(exc)[:200])

    # clear stoppedByUser on in-flight runs: governed main session resume only
    if source == "resume" and not agent_of(inp):
        try:
            _unstop_runs(inp, sid)
        except Exception as exc:
            log.log("unstop_runs_failed", session_id=sid, error=str(exc)[:200])

    # progress digest from a killed run: governed main session resume only
    if source == "resume" and not agent_of(inp):
        try:
            _progress_from_kill(inp, sid)
        except Exception as exc:
            log.log("progress_from_kill_failed", session_id=sid, error=str(exc)[:200])

    # install offer and update check
    lines = []
    user_lines = []
    try:
        parts = _offer_parts(inp, cfg)                  # one git probe feeds both lines
        offer = _offer_model_line(parts)
        if offer:
            lines.append(offer)
        user_offer = _offer_user_line(parts)            # 3.11 T7: the user's `!` line, once per repository
        if user_offer:
            user_lines.append(user_offer)
    except Exception as exc:
        log.log("offer_install_failed", session_id=sid, error=str(exc)[:200])
    mod_root = None
    if not agent_of(inp):
        try:
            from .. import health
            mod_root = find_project_root(inp.get("cwd"))
            if health.mod_on(mod_root):
                healed = health.session_start(mod_root, sid, source)
                if healed:
                    lines.append(healed)
            else:
                mod_root = None
        except Exception as exc:       # fail soft: a missed check waits for the first prompt or the next start
            mod_root = None
            log.log("health_check_failed", session_id=sid, error=str(exc)[:200])
    if mod_root:
        try:   # 3.29.2: the statusline's "checking for updates" line until the note below says it answered
            _start_checked(mod_root, sid, False, state="checking")
        except Exception as exc:
            log.log("start_check_failed", session_id=sid, error=str(exc)[:200])
    update = None
    try:
        update = _update_check(inp, cfg)
        if update:
            lines.append(_auto_run(mod_root, sid, update))
    except Exception as exc:
        log.log("update_check_failed", session_id=sid, error=str(exc)[:200])
    if not update:
        # T15: project files behind the installed PA3 (not gated by the update.json stamp)
        try:
            behind = _record_behind(inp, cfg)
            if behind:
                lines.append(_auto_run(mod_root, sid, behind))
        except Exception as exc:
            log.log("record_behind_failed", session_id=sid, error=str(exc)[:200])
    if mod_root:
        # 3.29.1 T8: the mod starts no work at a session start until this note says the check has answered
        # 3.30.2: `offline` when its fetch got no answer: still an answer, and the mod tells Claude once
        try:
            from .. import health
            _start_checked(mod_root, sid, health.run_running(mod_root), state="offline" if _CHECK["offline"] else "done",
                           refused=_CHECK.get("refused") or "", scan=_CHECK.get("refused_scan") is True)
        except Exception as exc:
            log.log("start_check_failed", session_id=sid, error=str(exc)[:200])
    if source == "startup" and not agent_of(inp):
        try:
            missing = _agent_not_loaded(inp)
            if missing:
                lines.append(missing)
        except Exception as exc:
            log.log("agent_check_failed", session_id=sid, error=str(exc)[:200])

    # 3.11 T9: an account without a renewal day is asked, once per session (never guessed)
    if email and source in ("startup", "resume") and not agent_of(inp) and not inp.get("pa_probe"):
        try:
            from .. import renewal
            if renewal.due(cfg, sid, email):
                user_line, model_line = renewal.prompt(email)
                user_lines.append(user_line)
                lines.append(model_line)
                renewal.mark(sid, email)
        except Exception as exc:
            log.log("renewal_prompt_failed", session_id=sid, error=str(exc)[:200])

    # 3.15 T12: a finished repair's notice, shown to the user once (main session only)
    if not agent_of(inp):
        try:
            from .. import repairs
            user_lines.extend(repairs.pop_notice())
        except Exception as exc:
            log.log("repairs_notice_failed", session_id=sid, error=str(exc)[:200])
        try:
            from .. import price_learn       # 3.37.0: a learned price, or a model still without one
            user_lines.extend(price_learn.pop_notice())
        except Exception as exc:
            log.log("prices_notice_failed", session_id=sid, error=str(exc)[:200])

    out = {}
    if lines:
        out["hookSpecificOutput"] = {"hookEventName": "SessionStart", "additionalContext": "\n".join(lines)}
    if user_lines:
        out["systemMessage"] = "\n".join(user_lines)     # shown to the user, not the model
    return out or None


def _record(conn, inp, cfg, sid, source, status, email):
    from .. import db

    cwd = inp.get("cwd") or ""
    agent_type = inp.get("agent_type")
    child = ext_child()
    kind = "ext" if child else session_kind(agent_type, cfg, governed(inp))
    role = role_of(inp, cfg)
    machine = paths.machine_tag()
    now = now_iso()

    first_sight = False
    if email and not child:            # 3.3: an external coder's ext:<config> is no account
        seen = conn.execute("SELECT email FROM accounts WHERE email=?", (email,)).fetchone()
        first_sight = seen is None
        row = accounts.account_row(status, now)
        if not first_sight:
            row.pop("first_seen", None)
        db.upsert_account(conn, row)

    prior = conn.execute("SELECT account, started, end_reason FROM sessions WHERE session_id=?",
                         (sid,)).fetchone()
    if source == "compact" and prior:
        log.log("session_compact", session=sid)       # design C: log only, no row
        return

    if prior and prior["account"] and email and prior["account"] != email:
        db.insert_event(conn, "account_change",
                        {"from": prior["account"], "to": email, "source": source,
                         "account_source": accounts.account_source_of(status)},
                        session_id=sid, account=email)

    if source == "resume":
        # T7.1: a killed run's session resumes -- the session is no longer ended (explicit
        # UPDATE: db.upsert_session's merge only sets columns present in the row).
        prev_reason = prior["end_reason"] if prior else None
        conn.execute("UPDATE sessions SET ended=NULL, end_reason=NULL WHERE session_id=?", (sid,))
        db.insert_event(conn, "resumed", {"end_reason": prev_reason}, session_id=sid, account=email)

    # phase tag: the phase on the router_session, ``beside <phase>`` elsewhere (T28)
    phase_id = None
    root = governed(inp)
    if root:
        from .. import phases as _phases
        phase_id = _phases.session_phase(root, sid, status_read(root))

    session_row = {
        "session_id": sid, "account": email,
        "account_source": status.get("source") or "unknown",
        "machine": machine, "project": (inp.get("cwd") or None), "cwd": cwd,
        "transcript_path": inp.get("transcript_path"), "kind": kind,
        "agent_name": agent_type, "model_launch": inp.get("model") or _launch_field(governed(inp), "model"),
        "effort_launch": effort_of(inp) or _launch_field(governed(inp), "effort"), "version": inp.get("version"),
        "phase": phase_id,
    }
    if not prior or source in ("startup", "clear", "fork"):
        session_row["started"] = (prior["started"] if prior and prior["started"] else now)
    db.upsert_session(conn, session_row)

    db.upsert_agent_run(conn, {
        "run_id": sid, "session_id": sid, "parent_run_id": (ext_parent() or None) if child else None,
        "parent_source": "ext" if child else "main",
        "kind": role if child else kind, "agent_type": agent_type, "spawn_depth": 0,
        "model_pinned": pinned_for(inp, cfg), "model_seen": inp.get("model"),
        "effort": effort_of(inp), "started": now, "status": "running",
        "transcript_path": inp.get("transcript_path"),
    })
    log.log("session_start", session=sid, source=source, kind=kind, account=email)

    summary.patch_session(sid, {"account": email, "kind": kind, "project": cwd,
                                "started": now, "cost_usd": 0.0})

    running.prune(48)
    running.ensure_session(sid, account=email, kind=kind, project=cwd,
                           started=now, touched=now)

    if first_sight and email:
        toast(cfg, "PA3 · new account", "%s registered in the usage ledger" % email,
              kind="new_account", session_id=sid,
              project_cfg=project_config(_root_of(inp)), cause="account", run_id=sid)
    if agent_of(inp):
        log.log("session_start_in_subagent", session=sid, role=role)


def _root_of(inp):
    from . import find_project_root

    return find_project_root((inp or {}).get("cwd"))


_ABSENT = {"absent": "tier", "base": None, "sha": None, "user": None}


def _reconcile_ladder(inp, conn, email):
    """3.10.6 T3: the managed agents follow the account's plan tier.

    Main session, ``mod: on`` governed root with ``.claude/pa3-managed.json`` only (3.24 T17d: a
    ``mod: off`` or pre-mod project, 3.15.3 layout, gets no agent, record or pa.json write). A start with no
    mismatch and ``pa.json`` ``preset`` in step reads pa.json, the six agents and the db row
    and writes nothing; a mismatch re-renders the installed text (body edits kept), installs
    or removes an agent absent at the tier (was expert-fable; 3.25 T6a: none, the variant rows have no file)
    and updates the managed record.
    A ``pa_probe`` payload (doctor's latency run on a fixture) returns at once: a probe never mutates the project."""
    if agent_of(inp) or (inp or {}).get("pa_probe"):
        return
    root = governed(inp)
    if not root or not os.path.isfile(os.path.join(root, ".claude", "pa3-managed.json")):
        return
    from .. import health
    if not health.mod_on(root):    # 3.24 T17d: the gate the heal and update paths use (T3.1 had dropped it)
        return
    import json as _json
    from ..install import ladder

    pa_path = os.path.join(root, ".claude", "pa.json")
    try:
        with open(pa_path, "r", encoding="utf-8", newline="") as fh:
            pa_text = fh.read()
        pa = _json.loads(pa_text)
    except (OSError, ValueError):
        return
    if not isinstance(pa, dict):
        return
    preset = accounts.tier_for(conn, email, pa)
    agents_dir = os.path.join(root, ".claude", "agents")
    # 3.37.5: the tier is filed first (a change is told once, pa/tiers.py), and a ladder written without a tier gets one
    try:
        from .. import tiers
        tiers.check(root, *tiers.live_tier(pa))
        ladders, dropped = ladder.tidy(pa.get("ladder"), preset)
        if isinstance(pa.get("ladder"), dict) and ladders != pa["ladder"] and [k for k in pa["ladder"] if not ladder.tier_of(k)]:
            tiers.write_pa(root, dict(tiers.read_pa(root), ladder=ladders))
            tiers.add_note(root, "back", tiers.filed_text(ladders, dropped, preset))
        elif isinstance(pa.get("ladder"), dict) and dropped:
            # 3.39.0: what sets nothing (a retriever's `inherit`, a misspelled effort) is cleared and named once
            kept = {k: v for k, v in tiers.read_pa(root).items() if k != "ladder"}
            tiers.write_pa(root, dict(kept, ladder=ladders) if ladders else kept)
            tiers.add_note(root, "back", tiers.filed_text({}, dropped, preset))
        with open(pa_path, "r", encoding="utf-8", newline="") as fh:
            pa_text = fh.read()
        pa = _json.loads(pa_text)
    except Exception as exc:
        log.log("tier_check_failed", error=("%s: %s" % (type(exc).__name__, exc))[:200])
    own = ladder.own(pa.get("ladder"), preset)
    todo = ladder.mismatches(agents_dir, preset, own)   # 3.24 T3.1: mod= arg left; T17d gates above
    if todo:
        _ladder_apply(root, agents_dir, todo, preset, own)
    if pa.get("preset") != preset:
        _write_preset(pa_path, pa_text, pa, preset)


def _pkg_agent(agent):
    """The packaged agent text from the installed root (``<pa3>/agents/``), else None.
    3.24 T4: was the package clone, which may hold unreleased code (I48)."""
    path = os.path.join(paths.install_dir(), "agents", agent + ".md")
    try:
        with open(path, "r", encoding="utf-8", newline="") as fh:
            return fh.read()
    except (OSError, ValueError):
        return None


def _ladder_apply(root, agents_dir, todo, preset, override=None):
    """Re-render, install or remove each mismatched agent; read-modify-write the record's ``files``."""
    from ..install import ladder, managed

    rec_path, rec, files = managed._files(root)
    changed = False
    for agent in todo:
        rel = ".claude/agents/%s.md" % agent
        dst = os.path.join(agents_dir, agent + ".md")
        ent = files.get(rel) if isinstance(files.get(rel), dict) else {}
        cur = None
        if os.path.isfile(dst):
            with open(dst, "rb") as fh:
                cur = fh.read()
        if ladder.row(agent, preset, override) is None:          # absent at this tier
            if cur is None:
                if files.get(rel) != _ABSENT:
                    files[rel] = dict(_ABSENT)
                    changed = True
                continue
            s = managed.sha(cur)
            pkg = _pkg_agent(agent)
            renders = set()
            for p in (ladder.PRESETS if pkg is not None else ()):
                r = ladder.render(agent, pkg, p)
                if r is not None:
                    renders.add(managed.sha(r.encode("utf-8")))
            if s == ent.get("sha") or s in renders:
                os.remove(dst)
                files[rel] = dict(_ABSENT)
                changed = True
                log.log("ladder_reconcile_removed", agent=agent, preset=preset)
            else:
                log.log("ladder_reconcile_kept", agent=agent, preset=preset)
            continue
        if cur is not None:
            src = cur.decode("utf-8")
        else:
            src = _pkg_agent(agent)
            if src is None:
                log.log("ladder_reconcile_no_package", agent=agent, preset=preset)
                continue
            src = src.replace("\r\n", "\n")                      # agents install LF-only (fix-1)
        text = ladder.render(agent, src, preset, override)
        with open(dst, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        new_sha = managed.sha(text.encode("utf-8"))
        if (cur is None or managed.sha(cur) == ent.get("sha")
                or (ent.get("absent") and not ent.get("sha"))):
            files[rel] = {"base": managed.base_of(text), "sha": new_sha, "user": None}
        elif ent:                                                # user-edited: keep base/sha
            ent = {k: ent.get(k) for k in ("base", "sha", "user")}
            if isinstance(ent.get("user"), dict):
                ent["user"] = dict(ent["user"], sha=new_sha)
            files[rel] = ent
        changed = True
        log.log("ladder_reconcile_rendered", agent=agent, preset=preset)
    if changed:
        rec = dict(rec)
        rec["files"] = files
        managed._write(rec_path, rec)


def _write_preset(path, text, doc, preset):
    """Set ``pa.json`` ``preset``, keeping every other key and the file's formatting where practical."""
    import json as _json
    import re
    from .. import fsutil

    val = _json.dumps(preset)
    want = dict(doc, preset=preset)
    nl = "\r\n" if "\r\n" in text else "\n"
    new, n = re.subn(r'("preset"\s*:\s*)(?:"[^"]*"|null)', lambda m: m.group(1) + val, text, count=1)
    if not n:
        new, n = re.subn(r'("tier"\s*:\s*"[^"]*")',
                         lambda m: m.group(1) + "," + nl + '  "preset": ' + val, text, count=1)
    try:
        ok = bool(n) and _json.loads(new) == want
    except ValueError:
        ok = False
    if not ok:
        new = _json.dumps(want, indent=2).replace("\n", nl) + nl
    fsutil.atomic_write_text(path, new)


def _launch_field(root, key):
    """``.run/launch.json`` ``model``/``effort`` for a session the launcher started (the hook's own
    input carries neither on a /clear-started or resumed session, observed 2026-09-20)."""
    if not root:
        return None
    from .. import fsutil

    doc = fsutil.read_json(os.path.join(root, ".run", "launch.json"), {}) or {}
    val = doc.get(key)
    return str(val) if val else None


def _ensure_memory_link(inp, cfg, sid):
    """Create the memory junction/symlink when a governed session needs it."""
    root = governed(inp)
    if not root:
        return
    import stat
    import sys as _sys

    repo_mem = os.path.join(root, ".claude-state", "memory")
    if not os.path.isdir(repo_mem):
        return

    slug = paths.project_slug(root.replace("\\", "/"))
    proj_mem = os.path.join(paths.projects_dir(), slug, "memory")

    # already linked?
    try:
        st = os.lstat(proj_mem)
        if stat.S_ISLNK(st.st_mode):
            return
        if (_sys.platform.startswith("win") or os.name == "nt"):
            if getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                return
    except OSError:
        pass

    # if it is a real directory, move its files into the repo dir
    if os.path.isdir(proj_mem):
        machine = paths.machine_tag()
        for name in sorted(os.listdir(proj_mem)):
            src = os.path.join(proj_mem, name)
            if not os.path.isfile(src):
                continue
            dst = os.path.join(repo_mem, name)
            if os.path.exists(dst):
                stem, ext = os.path.splitext(name)
                dst = os.path.join(repo_mem, "%s.%s%s" % (stem, machine, ext))
            import shutil
            shutil.move(src, dst)      # copies across drives; os.replace cannot
        try:
            os.rmdir(proj_mem)          # only an empty directory goes; anything left stays put
        except OSError:
            log.log("memory_link_skipped", session_id=sid, path=proj_mem,
                    reason="old memory dir not empty after the move")
            return

    # create the link
    os.makedirs(os.path.dirname(proj_mem), exist_ok=True)
    if _sys.platform.startswith("win") or os.name == "nt":
        import subprocess
        subprocess.run(["cmd", "/c", "mklink", "/J", proj_mem, repo_mem],
                       capture_output=True, check=True)
    else:
        os.symlink(repo_mem, proj_mem, target_is_directory=True)

    pcfg = project_config(root)
    toast(cfg, "PA3 . memory linked", "restart the session to load the memory index",
          kind="memory_linked", session_id=sid, project_cfg=pcfg, cause="memory", run_id=sid)
    spool_event(sid, "memory_linked", detail={"repo_mem": repo_mem, "proj_mem": proj_mem})


# --------------------------------------------------------------------------- unstop in-flight runs

UNSTOP_KNOWN_VERSIONS = ("2.1.278",)


def _unstop_runs(inp, sid):
    """Clear ``stoppedByUser`` on in-flight runs before the digest is written."""
    root = governed(inp)
    if not root:
        return
    from .. import config as _config

    cfg = _config.load()
    if not _config.get(cfg, "resume.unstop", True):
        return

    # version gate: only known CLI versions
    version = (inp or {}).get("version")
    if not version or str(version) not in UNSTOP_KNOWN_VERSIONS:
        log.log("unstop_skipped", session_id=sid, reason="unknown version %s" % version)
        return

    st = status_read(root)
    run_id = st.get("run_id")
    if not run_id:
        return

    # locate the meta file
    tp = (inp or {}).get("transcript_path") or ""
    sub_dir = paths.subagents_dir(tp)
    if not sub_dir:
        return
    meta_path = os.path.join(sub_dir, "agent-%s.meta.json" % run_id)
    if not os.path.isfile(meta_path):
        return

    import json as _json
    import time as _time

    try:
        with open(meta_path, "rb") as fh:
            raw = fh.read()
        doc = _json.loads(raw.decode("utf-8", "replace"))
    except (OSError, ValueError):
        return

    if not isinstance(doc, dict) or not doc.get("stoppedByUser"):
        return

    # backup
    stamp = _time.strftime("%Y%m%d-%H%M%S")
    bak_path = "%s.bak-%s" % (meta_path, stamp)
    try:
        with open(bak_path, "wb") as fh:
            fh.write(raw)
    except OSError:
        return

    # rewrite with stoppedByUser cleared
    iso_now = _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime())
    doc["stoppedByUser"] = False
    doc["pa3_cleared_stoppedByUser"] = iso_now
    try:
        with open(meta_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(_json.dumps(doc, separators=(",", ":")))
    except OSError:
        # restore the original
        try:
            with open(meta_path, "wb") as fh:
                fh.write(raw)
        except OSError:
            pass
        return

    # record the event and mark the status for the seed line
    conn = open_db()
    try:
        from .. import db
        db.insert_event(conn, "unstop",
                        {"run_id": run_id, "backup": bak_path},
                        session_id=sid)
    finally:
        close_db(conn)

    status_patch(root, {"unstop_cleared": run_id})
    log.log("unstop_cleared", session_id=sid, run_id=run_id, backup=bak_path)


# --------------------------------------------------------------------------- progress from kill

_TAIL_BYTES = 256 * 1024


def _progress_from_kill(inp, sid):
    """Write TASK_PROGRESS.md from a killed run's transcript on resume."""
    root = governed(inp)
    if not root:
        return
    from . import status_read

    st = status_read(root)
    run_id = st.get("run_id")
    task = st.get("task")
    killed_at = st.get("killed_at")
    if not (run_id and task and killed_at):
        return

    # locate the killed run's transcript inside this session's subagents dir
    tp = (inp or {}).get("transcript_path") or ""
    sub_dir = paths.subagents_dir(tp)
    if not sub_dir:
        return
    transcript = os.path.join(sub_dir, "agent-%s.jsonl" % run_id)
    if not os.path.isfile(transcript):
        log.log("progress_from_kill", run_id=run_id, note="transcript not found")
        return

    # an existing progress file (an expert's own handoff, or a digest of an earlier kill) is never
    # replaced: the digest is appended to it, once per killed run (the marker below)
    pp = paths.project_paths(root)
    progress_path = pp["task_progress"]
    existing = ""
    if os.path.exists(progress_path):
        try:
            with open(progress_path, "r", encoding="utf-8") as fh:
                existing = fh.read()
        except OSError:
            existing = ""
        if ("Run: %s" % run_id) in existing:
            return                                  # this kill is already digested

    # read the tail of the transcript
    try:
        size = os.path.getsize(transcript)
        start = max(0, size - _TAIL_BYTES)
        with open(transcript, "rb") as fh:
            if start > 0:
                fh.seek(start)
            data = fh.read()
    except OSError:
        log.log("progress_from_kill", run_id=run_id, note="transcript read failed")
        return

    lines = data.split(b"\n")
    if start > 0 and lines:
        lines = lines[1:]       # drop the partial first line

    # parse assistant records
    import json as _json

    tool_calls = []      # (tool_name, key_input)
    text_blocks = []     # raw text strings
    coder_runs = []      # (description,)

    for raw in lines:
        raw = raw.strip()
        if not raw:
            continue
        try:
            rec = _json.loads(raw)
        except ValueError:
            continue
        if not isinstance(rec, dict) or rec.get("type") != "assistant":
            continue
        msg = rec.get("message")
        if not isinstance(msg, dict):
            continue
        content = msg.get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                name = block.get("name") or "?"
                inp_data = block.get("input") or {}
                key = _tool_key(name, inp_data)
                tool_calls.append((name, key))
                # track coder spawns
                if name == "Agent":
                    sat = str(inp_data.get("subagent_type") or "")
                    if "coder" in sat.lower():
                        desc = str(inp_data.get("description") or "")[:80]
                        coder_runs.append(desc)
            elif block.get("type") == "text":
                txt = block.get("text") or ""
                if txt.strip():
                    text_blocks.append(txt)

    # git context (2-second timeout, fail-soft)
    git_log = "(git unavailable)"
    git_status = "(git unavailable)"
    try:
        import subprocess
        git_log = subprocess.run(
            ["git", "log", "--oneline", "-6"],
            cwd=root, capture_output=True, text=True, timeout=2
        ).stdout.strip() or "(empty)"
        raw_status = subprocess.run(
            ["git", "status", "--short"],
            cwd=root, capture_output=True, text=True, timeout=2
        ).stdout.strip()
        status_lines = raw_status.split("\n") if raw_status else []
        if len(status_lines) > 12:
            status_lines = status_lines[:12] + ["..."]
        git_status = "\n".join(status_lines) or "(clean)"
    except Exception:
        pass

    # git HEAD short
    git_head = "unknown"
    try:
        import subprocess
        git_head = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=root, capture_output=True, text=True, timeout=2
        ).stdout.strip() or "unknown"
    except Exception:
        pass

    attempt = st.get("attempt") or 1
    task_title = st.get("task_title") or ""
    agent_type = st.get("expert_agent_type") or "?"

    # build the digest
    last_tools = tool_calls[-12:]
    last_texts = text_blocks[-3:]
    out = []
    out.append("# TASK_PROGRESS -- %s attempt %s" % (task, attempt))
    out.append("")
    out.append("Task: %s %s" % (task, task_title))
    out.append("Attempt: %s   Agent: %s   Killed at: %s   Run: %s   Commit: %s"
               % (attempt, agent_type, killed_at, run_id, git_head))
    out.append("")
    out.append("## Done so far")
    for tname, tkey in last_tools:
        out.append("- %s -- %s" % (tname, tkey))
    out.append("- coder runs spawned: %d" % len(coder_runs))
    for desc in coder_runs:
        out.append("  - %s" % desc)
    out.append("- git log: %s" % git_log)
    out.append("- git status: %s" % git_status)
    out.append("")
    out.append("## In flight")
    for txt in last_texts:
        collapsed = " ".join(txt.split())[:400]
        out.append("- %s" % collapsed)
    out.append("")
    out.append("## Hypotheses rejected")
    out.append("- (not recorded: this digest was written by the resume hook from the transcript)")
    out.append("")
    out.append("## Current hypothesis")
    out.append("The killed run's last words are above; the tree must be verified before continuing.")
    out.append("")
    out.append("## Next 5 steps")
    out.append("1. Read logs/%s.c*.md and the coder commits" % task)
    out.append("2. Re-run the task's verify command")
    out.append("3. Continue from the last unfinished step")
    out.append("4. Archive this file as logs/%s.progress%s.md" % (task, attempt))
    out.append("5. Return the contract")
    out.append("")

    if existing:
        # keep the expert's own words; add this kill's digest below them
        cut = out.index("## Hypotheses rejected")
        section = ["", "## Resume digest (killed at %s, run %s, attempt %s)" % (killed_at, run_id, attempt),
                   "Run: %s" % run_id] + out[5:cut]
        body = "\n".join(section) + "\n"
        mode = "a"
    else:
        body = "\n".join(out) + "\n"
        mode = "w"
    os.makedirs(os.path.dirname(progress_path), exist_ok=True)
    with open(progress_path, mode, encoding="utf-8", newline="\n") as fh:
        fh.write(body)

    line_count = len(out)
    log.log("progress_from_kill", run_id=run_id, lines=line_count)


def _tool_key(name, inp_data):
    """One-line summary of a tool call's key input."""
    if name in ("Read", "Edit", "Write"):
        return str(inp_data.get("file_path") or "")[:80]
    if name == "Bash":
        # the call's description says what it did; the command text is often a PY=... prefix
        return str(inp_data.get("description") or inp_data.get("command") or "")[:80]
    if name == "Agent":
        sat = str(inp_data.get("subagent_type") or "")
        desc = str(inp_data.get("description") or "")
        return ("%s %s" % (sat, desc)).strip()[:80]
    if name == "SendMessage":
        msg = str(inp_data.get("message") or inp_data.get("prompt") or "")
        return msg[:80]
    if name == "Grep":
        return str(inp_data.get("pattern") or "")[:80]
    if name == "Glob":
        return str(inp_data.get("pattern") or "")[:80]
    # fallback: first 80 chars of the whole input
    return str(inp_data)[:80]


# --------------------------------------------------------------------------- install offer

def _offer_install(inp, cfg):
    """Offer to govern an ungoverned git work tree (startup, main session only): the model-facing line."""
    return _offer_model_line(_offer_parts(inp, cfg))


def _offer_model_line(parts):
    """The model-facing offer (3.7); None when there is nothing to offer or the repository is ignored."""
    if not parts:
        return None
    top_fwd, clone_fwd, py = parts
    from .. import setup_offer
    if setup_offer.state(top_fwd).get("never"):
        return None
    return ("PA3: this repository is not governed. Say `install pa3` to set it up "
            "with defaults; the session runs `%s %s --project %s --yes` and then says: exit and run claude again."
            % (_word(py), _word(clone_fwd + "/project-architect-3.0/pa_install.py"), _word(top_fwd)))


def _offer_user_line(parts):
    """3.11 T7: the user's copy-ready `!` line (a `!` command needs no permission prompt), at every
    startup (T7.1, developer: was once per repository) and never after `pa_install.py --ignore <repo>`
    or with ``setup_offer: off`` (``_offer_parts``); None otherwise."""
    if not parts:
        return None
    top_fwd, clone_fwd, py = parts
    from .. import setup_offer
    if setup_offer.state(top_fwd).get("never"):
        return None
    pyq = '"%s"' % py if " " in py else py
    installer = '"%s/project-architect-3.0/pa_install.py"' % clone_fwd
    return ("PA3: this repository is not set up for Project Architect yet. To set it up, type:\n"
            '  ! %s %s --project "%s" --yes\n'
            "then restart Claude Code (/exit, then claude). Not for this repository? Type:\n"
            '  ! %s %s --ignore "%s"' % (pyq, installer, top_fwd, pyq, installer, top_fwd))


def _offer_parts(inp, cfg):
    """``(repo, clone, python)`` (forward slashes) for an ungoverned git work tree at a main-session
    startup, else None (also with the machine's ``setup_offer: off``, 3.11 T7.1)."""
    from .. import config as _config
    if str(_config.get(cfg, "setup_offer", "on")).strip().lower() in ("off", "false", "no", "0"):
        return None
    source = str((inp or {}).get("source") or "startup").lower()
    if source != "startup":
        return None
    if agent_of(inp):
        return None
    if find_project_root((inp or {}).get("cwd")):
        return None

    version_path = os.path.join(paths.install_dir(), "VERSION")
    if not os.path.isfile(version_path):
        return None

    cwd = (inp or {}).get("cwd") or ""
    if not cwd:
        return None

    import subprocess
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=cwd, capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    top = result.stdout.strip()
    if not top:
        return None

    from pa.install.project import git_checks
    import types
    opts = types.SimpleNamespace(dry_run=True, yes=False)
    if git_checks(top, opts):
        return None

    clone = paths.package_clone_dir()
    if not os.path.isdir(clone):
        # fall back to VERSION source: line
        try:
            with open(version_path, "r", encoding="utf-8") as fh:
                for line in fh:
                    if line.startswith("source:"):
                        clone = line.split(":", 1)[1].strip()
                        break
        except OSError:
            return None
    if not clone or not os.path.isdir(clone):
        return None

    import sys as _sys
    py = _sys.executable.replace("\\", "/")
    top_fwd = top.replace("\\", "/")
    clone_fwd = clone.replace("\\", "/")
    return top_fwd, clone_fwd, py


# --------------------------------------------------------------------------- update check

def _check_due(inp):
    """3.28 T5: the release check runs at every startup, and at a resume in a ``mod: on`` project
    (the mod makes sessions endless); main session only, never on clear or compact."""
    if agent_of(inp):
        return False
    source = str((inp or {}).get("source") or "startup").lower()
    if source == "startup":
        return True
    if source != "resume":
        return False
    from .. import health
    return bool(health.mod_on(find_project_root((inp or {}).get("cwd"))))


_CHECK = {"offline": False}  # 3.30.2: this start's fetch got no answer (the start-check note says so; the mod tells Claude)

# 3.32.5: how long a check waits for the package clone's fetch. Claude Code ends this hook at 15 s (the SessionStart
# timeout in settings), so a start cannot wait much longer; the fetch itself is never cut off (_fetch_clone).
FETCH_WAIT_S = 8
# 3.35.2: the mod's release check runs every 15 minutes in each open project (RELEASE_CHECK_MS); one fetch serves the
# machine: a check skips its fetch when any project's fetched (or started fetching) within this long, and reads the
# shared clone as it is. Two fetches of one clone at once fail on git's lock, and a failed fetch reads as offline.
MOD_FETCH_FRESH_S = 14 * 60
# 3.36.15: a start's stamp says `fetching` (its fetch outlived the start's wait and runs on): a later start within this
# long reads the clone as it is instead of fetching again, which fails on the running fetch's lock and read as offline.
FETCH_BUSY_S = 5 * 60


def _fetch_clone(clone, wait_s):
    """``git fetch`` of the package clone, never killed: True when it finished within ``wait_s`` and worked, False
    when it failed, None while it still runs. It runs detached, like the update run (health.start_run), so the
    hook's end does not stop it, and the next check reads what it fetched.

    3.32.5: the fetch was killed at 8 s and its download thrown away, so a clone that fetches slowly never caught
    up: WSL's, fetching over ``/mnt/z``, sat on 3.30.7 from 2026-10-30, every start "offline"."""
    import subprocess
    from .. import release
    ok, why = release.origin_ok(clone)     # 3.36: the clone fetches only from PA3's source
    if not ok:
        _CHECK["refused"] = why
        return False
    kwargs = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
              "close_fds": True}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    else:
        kwargs["start_new_session"] = True
    try:   # 3.36: the release tags (public main also carries unsigned bench commits)
        proc = subprocess.Popen(["git", "-C", clone, "fetch", "--quiet", "--prune", "--prune-tags", "--tags", "--force",
                                 "origin"],
                                **kwargs)   # noqa: S603 - fixed argv
    except OSError:
        return False
    try:
        return proc.wait(timeout=wait_s) == 0
    except subprocess.TimeoutExpired:
        return None


def _update_check(inp, cfg, fresh_s=0):
    """Check for PA3 updates from the package clone (main session; see ``_check_due``).

    Every check fetches the clone and rewrites the update.json stamp (the doctor row reads it).
    3.28 T5: the once-a-day freshness gate is gone. 3.35.2: ``fresh_s`` (the mod's check): no fetch when the stamp
    says a fetch ended or began less than ``fresh_s`` ago; the clone is read as it is, the stamp keeps its time, and
    a stamp that says offline stays offline (the mod says so once until a fetch works again).
    """
    _CHECK["offline"] = False
    _CHECK["refused"] = ""      # 3.36: the source or its newest release failed its check (why)
    _CHECK["refused_scan"] = False  # 3.36.10: that refusal is the public scan's (a release that passes fixes it)
    _CHECK["waiting"] = None    # 3.36.10: {tag, why, since}: the newest release waits for its public scan
    _CHECK["target"] = ""       # 3.36: the newest checked release's commit
    if not _check_due(inp):
        return None

    pa3_dir = paths.install_dir()
    clone = paths.package_clone_dir()
    if not os.path.isdir(clone):
        return None

    stamp_path = os.path.join(pa3_dir, "update.json")

    import time as _time

    now = _time.time()

    import subprocess
    from .. import fsutil
    last = fsutil.read_json(stamp_path, None)
    last_at = last.get("checked_at") if isinstance(last, dict) else None
    age = now - last_at if isinstance(last_at, (int, float)) else -1
    if 0 <= age < FETCH_BUSY_S and last.get("status") == "fetching" and not fresh_s:
        # 3.36.15: an earlier start's fetch may still run (never killed; WSL's over /mnt/z is slow). A second fetch of
        # the clone fails on git's lock and read as offline (bfm: two starts 13 s apart): read the clone as it is.
        now = last_at
        fetched = True
    elif fresh_s and 0 <= age < fresh_s:
        if last.get("status") == "offline":
            _CHECK["offline"] = True
            return None
        if last.get("status") == "refused":
            _CHECK["refused"] = str(last.get("why") or "PA3's update source failed its check")
            _CHECK["refused_scan"] = last.get("scan") is True
            return None
        now = last_at    # the stamp below keeps the last fetch's time
        fetched = True
    else:
        fetched = _fetch_clone(clone, FETCH_WAIT_S)
    if fetched is None:
        # 3.32.5: still fetching, in the background: no answer yet, which is not offline; the next check reads it
        _write_stamp(stamp_path, {"checked_at": now, "status": "fetching"})
        return None
    if not fetched and _CHECK["refused"]:
        _write_stamp(stamp_path, {"checked_at": now, "status": "refused", "why": _CHECK["refused"]})
        return None
    if not fetched:
        _write_stamp(stamp_path, {"checked_at": now, "status": "offline"})
        _CHECK["offline"] = True
        return None
    # 3.36: the newest release tag, signed by a pinned key, or nothing (never main's tip, never an older tag)
    from .. import release
    rel = release.newest(clone)
    if rel.get("refused"):
        _CHECK["refused"] = rel["refused"]
        _CHECK["refused_scan"] = rel.get("scan") is True
        _write_stamp(stamp_path, dict({"checked_at": now, "status": "refused", "why": rel["refused"]},
                                      **({"scan": True} if _CHECK["refused_scan"] else {})))
        return None
    if rel.get("waiting"):
        # 3.36.10: the newest release waits for its public scan: nothing to take yet; since when, kept across checks
        tag = str(rel.get("tag") or "")
        prev = fsutil.read_json(stamp_path, None)
        since = now
        if isinstance(prev, dict) and prev.get("waiting_tag") == tag and isinstance(prev.get("waiting_since"), (int, float)):
            since = prev["waiting_since"]
        _CHECK["waiting"] = {"tag": tag, "why": rel["waiting"], "since": since}
        _write_stamp(stamp_path, {"checked_at": now, "status": "ok", "remote_version": "", "waiting_tag": tag,
                                  "waiting_since": since})
        return None
    target = rel.get("commit") or ""
    if not target:
        _write_stamp(stamp_path, {"checked_at": now, "status": "ok", "remote_version": ""})
        return None
    _CHECK["target"] = target

    # installed hash, package tree and version from VERSION git:/tree:/version: lines
    version_path = os.path.join(pa3_dir, "VERSION")
    installed = ""
    tree = ""
    inst_version = ""
    try:
        with open(version_path, "r", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("version:") and not inst_version:
                    inst_version = line.split(":", 1)[1].strip()
                elif line.startswith("git:") and not installed:
                    installed = line.split(":", 1)[1].strip()
                elif line.startswith("tree:") and not tree:
                    tree = line.split(":", 1)[1].strip()
    except OSError:
        pass

    # remote package tree (only when VERSION carries tree:; legacy keeps the whole-repo rule)
    remote_tree = ""
    if tree:
        try:
            r = subprocess.run(
                ["git", "-C", clone, "rev-parse", "%s:project-architect-3.0" % target],
                capture_output=True, text=True, timeout=5)
            remote_tree = r.stdout.strip() if r.returncode == 0 else ""
        except (OSError, subprocess.SubprocessError):
            remote_tree = ""
    # remote package version (I11): the release's project-architect-3.0/VERSION where the tree id comes from
    # (3.24 T4 / I48: read with or without tree:, since it alone decides the offer)
    remote_version = ""
    try:
        r = subprocess.run(
            ["git", "-C", clone, "show", "%s:project-architect-3.0/VERSION" % target],
            capture_output=True, text=True, timeout=5)
        if r.returncode == 0:
            from .. import parse_version
            remote_version = parse_version(r.stdout)
    except (OSError, subprocess.SubprocessError):
        remote_version = ""
    scope = ["--", "project-architect-3.0"] if tree else []

    # behind count
    try:
        r = subprocess.run(
            ["git", "-C", clone, "rev-list", "--count", "HEAD..%s" % target] + scope,
            capture_output=True, text=True, timeout=5)
        behind = int(r.stdout.strip()) if r.returncode == 0 else 0
    except (OSError, subprocess.SubprocessError, ValueError):
        behind = 0

    # first three subject lines of the remote commits
    try:
        r = subprocess.run(
            ["git", "-C", clone, "log", "--format=%s", "-3", "HEAD..%s" % target] + scope,
            capture_output=True, text=True, timeout=5)
        subjects = [s.strip() for s in r.stdout.strip().split("\n")
                    if s.strip()][:3]
    except (OSError, subprocess.SubprocessError):
        subjects = []

    # clone HEAD
    try:
        r = subprocess.run(
            ["git", "-C", clone, "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=5)
        clone_head = r.stdout.strip() if r.returncode == 0 else "unknown"
    except (OSError, subprocess.SubprocessError):
        clone_head = "unknown"

    # remote HEAD
    try:
        r = subprocess.run(
            ["git", "-C", clone, "rev-parse", "--short", target],
            capture_output=True, text=True, timeout=5)
        remote_head = r.stdout.strip() if r.returncode == 0 else "unknown"
    except (OSError, subprocess.SubprocessError):
        remote_head = "unknown"

    doc = {"checked_at": now, "clone_head": clone_head, "remote_head": remote_head,
           "behind": behind, "installed": installed, "subjects": subjects, "status": "ok",
           "remote_version": remote_version}    # 3.28.1 T14: the statusline's "available" line reads it
    if tree:
        doc["tree"] = tree
        doc["remote_tree"] = remote_tree
    _write_stamp(stamp_path, doc)

    root = find_project_root((inp or {}).get("cwd"))
    steps = _update_steps(clone, root, _upgrade_mode(root))

    # I48 (3.24 T4): a root takes only released code. The newest signed release's package VERSION above the
    # installed version: offers; a changed tree alone (a release candidate, an unreleased package
    # commit, bench results) or a clone below the root never offers. Was: tree or version changed.
    if not _version_above(remote_version, inst_version):
        return None
    why = " (version %s -> %s)" % (inst_version or "unknown", remote_version)
    if behind == 0:
        return ("PA3: the installed copy (%s) is behind the clone (%s)%s. %s"
                % (installed or tree[:7] or "unknown", clone_head, why, steps))
    subj_str = "; ".join(subjects)
    return ("PA3: update available: %d commits (%s)%s. %s" % (behind, subj_str, why, steps))


def check_main(argv):
    """3.28.1 T14: ``pa_ledger.py update-check <project>``, the mod's release check (3.35.2: every 15 minutes, one
    fetch per machine: ``MOD_FETCH_FRESH_S``): the same check as a session start (``_update_check``: the clone's
    fetch, the I48 version comparison). Prints ``{"mode",
    "version", "kind", "title"}`` (3.28.6 T19: the facts only, never the hook's line and its steps) when a newer release is out (mode: the project's ``upgrade``; kind and title: ``release_kind``,
    3.32.11 T11: a jump across a feature release is a ``feature update`` titled by the feature releases crossed), else nothing; exit 0. The mod installs it
    at its next clean stop (no task running)."""
    import json as _json
    import re as _re
    import subprocess
    from .. import config as _config, fsutil, health
    now_flag = "--now" in argv    # 3.35.2: the developer's `update pa3` always fetches
    rest = [a for a in argv if a != "--now"]
    root = os.path.abspath(rest[0]) if rest else os.getcwd()
    line = _update_check({"source": "startup", "cwd": root}, _config.load(),
                         fresh_s=0 if now_flag else MOD_FETCH_FRESH_S)
    if not line:
        if _CHECK.get("refused"):   # 3.36: the source or its newest release failed its check: never installed
            from .. import release
            print(_json.dumps(dict({"refused": _CHECK["refused"], "reinstall": release.REINSTALL},
                                   **({"scan": True} if _CHECK.get("refused_scan") else {}))))
        elif _CHECK.get("waiting"):   # 3.36.10: the newest release waits for its public scan (since: s)
            print(_json.dumps(_CHECK["waiting"]))
        elif _CHECK["offline"]:   # 3.32.5: the source did not answer: the mod says so, with the manual update's command
            print(_json.dumps({"offline": True}))
        return 0
    stamp = fsutil.read_json(os.path.join(paths.install_dir(), "update.json"), None)
    version = str(stamp.get("remote_version") or "") if isinstance(stamp, dict) else ""
    if not version:
        return 0
    changes = ""
    try:
        r = subprocess.run(["git", "-C", paths.package_clone_dir(), "show",
                            "%s:project-architect-3.0/CHANGES.md" % (_CHECK.get("target") or "HEAD")],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5)
        changes = r.stdout or ""
    except (OSError, subprocess.SubprocessError):
        changes = ""
    m = _re.search(r"\(version (\S+) -> ", line)
    kind, title = release_kind(m.group(1) if m else "", version, changes)
    print(_json.dumps({"mode": health.upgrade_mode(root), "version": version, "kind": kind,
                       "title": title}))
    return 0


def release_kind(installed, new, changes=""):
    """3.32.11 T11: ``(kind, title)`` of the update from ``installed`` to ``new``. A jump across a feature release
    (the first two numbers differ) is a ``feature update`` titled by the CHANGES.md headings ``## X.Y — <title>``
    with installed < X.Y <= new, oldest first, joined with "; "; else a ``hotfix`` titled by the new version's own
    heading. An unknown installed version keeps the old rule: three numbers make a hotfix."""
    import re as _re
    to_key = _version_key(new)
    from_key = _version_key(installed)
    heads = []
    for m in _re.finditer(r"^## ([0-9][0-9.]*[0-9]|[0-9])\s+\S+\s+(.+)$", changes or "", _re.M):
        heads.append((_version_key(m.group(1)), m.group(1), m.group(2).strip()))
    if from_key and to_key and from_key[:2] != to_key[:2]:
        crossed = sorted((k, t) for k, v, t in heads if len(k) == 2 and from_key < k <= to_key)
        return "feature update", "; ".join(t for k, t in crossed)
    own = next((t for k, v, t in heads if v == new), "")
    if from_key and to_key:
        return "hotfix", own
    return ("hotfix" if len((new or "").split(".")) >= 3 else "feature update"), own


def _auto_run(root, sid, line):
    """3.24 T6: under ``upgrade: auto`` in a ``mod: on`` project, start the offered run
    (``tools/pa3_update.py`` detached, single flight) and say so in place of ``line``; else ``line``."""
    if not root:
        return line
    try:
        import re as _re
        from .. import health
        if health.upgrade_mode(root) != "auto":
            return line
        m = _re.search(r"\(version [^)]*\)", line)
        what = ("the update to the newer release %s" % m.group(0) if m
                else "the project step (this project's files are behind the installed PA3)")
        if health.run_running(root):
            return ("PA3: updating: a run is already going (.run/mod/update.log); the mod starts no task until "
                    "it finishes and then says what changed.")
        if not health.start_run(root, False, line):
            return line
        health.mark_ran(root, sid)
        # 3.29.2: the release this run installs, as the mod's own install records it (.run/mod/release.json): the
        # statusline's "installing · please wait", then "installed · /exit, then claude --continue"
        v = _re.search(r"\(version (?:[^)]*-> )?([0-9][0-9.]*[0-9])\)", line)
        if v:
            f = _re.search(r"\(version (\S+) -> ", line)
            kind = release_kind(f.group(1) if f else "", v.group(1))[0]
            _write_mod_json(root, "release.json", {"version": v.group(1), "kind": kind, "state": "running"})
    except Exception as exc:           # fail soft: the offer line stands
        log.log("auto_update_failed", session_id=sid, error=str(exc)[:200])
        return line
    return ("PA3: updating: the session-start hook started %s in the background (tools/pa3_update.py, log "
            ".run/mod/update.log). The mod starts no task until it finishes, then says what changed; %s."
            % (what, health.RELOAD))


def _start_checked(root, sid, update_running, state="done", refused="", scan=False):
    """3.29.1 T8: ``.run/mod/start-check.json``: this session start's update check has answered, and whether an
    update run is going (``{"session", "at" (s), "update", "state"}``). The mod holds every piece of work until it
    reads this for its own start (or its wait ends), then none while an update runs or until the restart loads it.
    3.29.2: ``state: "checking"`` is written as the check begins (the statusline says so; the mod still waits).
    3.36: ``refused`` (why) when the source or its newest release failed the signature check (the mod says so)."""
    import time as _time
    doc = {"session": sid, "at": _time.time(), "update": bool(update_running), "state": state}
    if refused:
        doc["refused"] = refused
        if scan:
            doc["scan"] = True      # 3.36.10: the public scan's refusal (a release that passes fixes it)
    _write_mod_json(root, "start-check.json", doc)


def _write_mod_json(root, name, doc):
    """One ``.run/mod/<name>`` JSON file, written whole (a temp file, then a rename)."""
    import json as _json
    path = os.path.join(root, ".run", "mod", name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(_json.dumps(doc) + "\n")
    os.replace(tmp, path)


def _version_key(text):
    """``(3, 24, 0)`` from a version's leading dotted numbers, else None."""
    import re as _re
    m = _re.match(r"^\s*(\d+(?:\.\d+)*)", text or "")
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def _version_above(remote, installed):
    """I48: True when ``remote`` is a readable version above ``installed`` (an unreadable installed
    version counts as below any readable remote one)."""
    want = _version_key(remote)
    if want is None:
        return False
    have = _version_key(installed)
    return have is None or want > have


def _upgrade_mode(root):
    """T15: ``.claude/pa.json`` ``upgrade``: "ask" -> ask, anything else/absent -> auto; ungoverned -> ask."""
    if not root:
        return "ask"
    import json as _json
    try:
        with open(os.path.join(root, ".claude", "pa.json"), "r", encoding="utf-8") as fh:
            doc = _json.load(fh)
    except (OSError, ValueError):
        return "auto"
    return "ask" if isinstance(doc, dict) and doc.get("upgrade") == "ask" else "auto"


def _word(path):
    """A path as one shell word: double-quoted when it holds a space (3.33.4, GitHub #23: a profile folder like
    ``C:/Users/Jean Dupont``), else as it is, so every other user's command reads as before (the user's offer line)."""
    return '"%s"' % path if any(c.isspace() for c in path) else path


def _installer(clone):
    """``<py> <clone>/project-architect-3.0/pa_install.py`` with forward slashes, each a shell word."""
    import sys as _sys
    py = _sys.executable.replace("\\", "/")
    return "%s %s" % (_word(py), _word("%s/project-architect-3.0/pa_install.py" % clone.replace("\\", "/")))


def _wrapper_cmd(root):
    """T20: ``<py> tools/pa3_update.py`` when ``<root>/tools/pa3_update.py`` exists, else None.

    ``<py>`` is ``.claude/pa.json`` ``python`` (fallback sys.executable), forward slashes."""
    if not root or not os.path.isfile(os.path.join(root, "tools", "pa3_update.py")):
        return None
    import json as _json
    import sys as _sys
    py = ""
    try:
        with open(os.path.join(root, ".claude", "pa.json"), "r", encoding="utf-8") as fh:
            doc = _json.load(fh)
        if isinstance(doc, dict):
            py = str(doc.get("python") or "")
    except (OSError, ValueError):
        pass
    return "%s tools/pa3_update.py" % _word((py or _sys.executable).replace("\\", "/"))


def _project_steps(clone, root, mode):
    """T20: the project refresh text for a governed root: the wrapper, or the pre-T20 installer."""
    clone_fwd = clone.replace("\\", "/")
    wrap = _wrapper_cmd(root)
    if wrap:
        if mode == "auto":
            return ("Upgrade: auto: before the first task run `%s` (one command, never chained); "
                    "then announce from %s/project-architect-3.0/CHANGES.md." % (wrap, clone_fwd))
        return "Say `update pa3` to run `%s`, then restart." % wrap
    cmd = "%s --project %s --yes" % (_installer(clone), _word(str(root).replace("\\", "/")))
    if mode == "auto":
        return ("Upgrade: auto: before the first task run `%s` once (this project predates "
                "tools/pa3_update.py); then announce from %s/project-architect-3.0/CHANGES.md."
                % (cmd, clone_fwd))
    return ("Say `update pa3` to run `%s` once (this project predates tools/pa3_update.py), "
            "then restart." % cmd)


def _update_steps(clone, root, mode):
    """The `update pa3` command text: the project wrapper when governed, else pull + root refresh.

    T15: mode "auto" (governed root) names the steps the session runs before the first task.
    T20: governed roots name ``tools/pa3_update.py`` (or the installer once, pre-T20 projects)."""
    if root:
        return _project_steps(clone, root, mode)
    clone_fwd = clone.replace("\\", "/")
    inst = _installer(clone)
    import sys as _sys
    py = _sys.executable.replace("\\", "/")
    ledger = "%s/pa_ledger.py" % paths.install_dir().replace("\\", "/")
    # 3.36: the installed copy checks the signed release first (was `git pull --ff-only`)
    return ("Say `update pa3` to run `%s %s release move %s` and `%s --root --yes`, "
            "then restart." % (_word(py), _word(ledger), _word(clone_fwd), inst))


def _record_behind(inp, cfg):
    """T15: the project's managed record (``git``) is behind the installed PA3 (VERSION ``git:``).

    When ``_check_due`` (startup; resume in a ``mod: on`` project), main session, governed root
    with ``.claude/pa3-managed.json`` only. Behind: no record hash, or the record is an ancestor of it.
    I48 (3.24 T4): offered only when the installed VERSION ``tree:`` equals the newest signed release's package
    tree (a released root; 3.36: was the clone's ``@{u}``); a release candidate or a clone below the root is silent."""
    if not _check_due(inp):
        return None
    root = find_project_root((inp or {}).get("cwd"))
    if not root:
        return None
    import json as _json
    try:
        with open(os.path.join(root, ".claude", "pa3-managed.json"), "r", encoding="utf-8") as fh:
            rec_doc = _json.load(fh)
    except (OSError, ValueError):
        return None
    rec = str(rec_doc.get("git") or "").strip() if isinstance(rec_doc, dict) else ""
    inst = ""
    tree = ""
    try:
        with open(os.path.join(paths.install_dir(), "VERSION"), "r", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("git:") and not inst:
                    inst = line.split(":", 1)[1].strip()
                elif line.startswith("tree:") and not tree:
                    tree = line.split(":", 1)[1].strip()
    except OSError:
        return None
    clone = paths.package_clone_dir()
    if not inst or not tree or not os.path.isdir(clone):
        return None
    import subprocess
    from .. import release
    rel = release.newest(clone)
    if not rel.get("commit"):
        return None
    try:
        r = subprocess.run(["git", "-C", clone, "rev-parse", "%s:project-architect-3.0" % rel["commit"]],
                           capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0 or r.stdout.strip() != tree:          # not a released root
        return None
    if rec:
        if rec.startswith(inst) or inst.startswith(rec):     # same commit, short or full hash
            return None
        try:
            r = subprocess.run(["git", "-C", clone, "merge-base", "--is-ancestor", rec, inst],
                               capture_output=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            return None
        if r.returncode != 0:
            return None
    cmd = "%s --project %s --yes" % (_installer(clone), _word(str(root).replace("\\", "/")))
    if _wrapper_cmd(root):                                  # T20: the wrapper texts
        steps = _project_steps(clone, root, _upgrade_mode(root))
    elif _upgrade_mode(root) == "auto":
        steps = ("Upgrade: auto: before the first task run `%s`; then announce from "
                 "%s/project-architect-3.0/CHANGES.md." % (cmd, clone.replace("\\", "/")))
    else:
        steps = "Say `update pa3` to run `%s`, then restart." % cmd
    return ("PA3: this project's files (record %s) are behind the installed PA3 (%s). %s"
            % (rec or "none", inst, steps))


def _agent_not_loaded(inp):
    """fix-1: settings name a main-thread agent but the payload carries no ``agent_type``."""
    import json as _json
    root = governed(inp)
    if not root or (inp or {}).get("agent_type"):
        return None
    try:
        with open(os.path.join(root, ".claude", "settings.json"), "r", encoding="utf-8") as fh:
            name = (_json.load(fh) or {}).get("agent")
    except (OSError, ValueError):
        return None
    if not name or not isinstance(name, str):
        return None
    line = "PA3: .claude/settings.json names agent %s but Claude Code did not load it" % name
    try:
        with open(os.path.join(root, ".claude", "agents", name + ".md"), "rb") as fh:
            crlf = b"\r\n" in fh.read()
    except OSError:
        crlf = False
    if crlf:
        import sys as _sys
        py = _sys.executable.replace("\\", "/")
        clone = paths.package_clone_dir().replace("\\", "/")
        line += (" (the file has CRLF line endings); run %s %s --project %s --yes, then restart."
                 % (_word(py), _word(clone + "/project-architect-3.0/pa_install.py"),
                    _word(str(root).replace("\\", "/"))))
    return line


def _write_stamp(path, doc):
    """Write update.json."""
    import json as _json
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(_json.dumps(doc, indent=2))
    except OSError:
        pass
