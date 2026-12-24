"""``pa_install.py --project`` -- the per-repo install (design B J.2, P1..P10).

Public:
    install_project(opts)       run the steps; returns a process exit code
    detect_project(opts)        P1: layout, interpreter, inventory  (-> :class:`Proj`)
    bootstrap(env)              P2: .run/, phase-ends/, pa.json, .gitignore
    copy_files(env)             P3: agents, skill, commands, tools, templates,
                                    rules/, cookbook/, docs/project-architect.md
    copy_agents(env, up)        agents through ladder.render at the run's preset (3.10.6 T2)
    claude_and_settings(env)    P7: CLAUDE.md, .claude/settings.json, MEMORY.md, HOW_WE_WORK.md
    close(env)                  P10: manifest, explicit-path commit, the Next line
    Manifest                    what was created / skipped / left alone / retired

Only two of design B's five layouts run here: **fresh** (the whole tree) and
**pa3** (refresh the packaged files only -- agents, project-architect skill, commands,
tools, templates -- and never touch plans, rules, cookbook, or the project's own lines of
HOW_WE_WORK and CLAUDE.md: 3.33 C1 refreshes their PA3 lines).  The three migration layouts (``stock20``, ``onex``, ``overlay``)
are detected and refused: they need the P4..P9 moves, splits and memory sort
that M6 implements, and a half-install over a 2.0 tree is worse than none.

Discipline is ``--root``'s (SETUP.md section 0), carried over verbatim: every step is
``check -> SKIP | do -> verify``; every copy is byte-compared after it is written
and byte-compared before it is written (identical -> SKIP), so a second run is a
no-op; a packaged file the project has edited is listed and left alone unless
``--force``; nothing is ever deleted (a pre-PA3 ``CLAUDE.md`` is ``git mv``'d to
``docs/retired/``); the commit names its paths explicitly, carries no trailer and
is never pushed.  ``--dry-run`` prints the same lines and writes nothing at all.
"""

import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

from .. import __version__ as PA_VERSION
from .. import fsutil
from .. import paths
from .. import tiers
from . import ask, is_tty, note, same_bytes, step
from . import detect as detect_mod
from . import settings_merge as sm
from . import ladder
from . import managed
from . import memory_sort
from .root import clone_warning, detect_interpreter, package_root

COMMIT_MSG = "chore: install Project Architect 3.0"
CLAUDE_MARKER = "Project Architect 3.0"
RETIRED_CLAUDE = "docs/retired/CLAUDE.pre-pa3.md"
GITIGNORE_MARKER = "# Project Architect 3.0"
# 3.32.9: the journal's live day folders stay out of git; their rolled day files, the index and TOPICS.md are committed
JOURNAL_IGNORE = ".claude-state/journal/[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]/"
GITIGNORE_BLOCK = GITIGNORE_MARKER + "\n.run/\n__pycache__/\n" + JOURNAL_IGNORE + "\n"
DEFAULT_TAGLINE = "<one line: what this project is -- edit me>"
FAILSAFES = ("never push", "the milestone gate is the arbiter")
NO_PROJECT_RULES = "(none yet -- add headlines with tools/rules_add.py promote)"
CURRENT_SUBDIRS = ("tasks", "logs", "research", "discussions")
REFRESHED = ("agents", "project-architect skill", "commands", "tools", "templates", "docs/project-architect.md")

DISCUSSIONS_INDEX = (
    "<!-- Discussion records for one phase. One line per record: "
    "D<n> | <topic> | <date> | discussions/D<n>.md -->\n"
)
TASK_INDEX = ("# Tasks -- cumulative\n"
              "# phase | id | status | title | tags | summary | log | research\n")
RESEARCH_INDEX = ("# Research -- cumulative\n"
                  "# phase | id | task | title | tags | agent | date | lines | path\n")
LEGACY_INDEX = ("# Legacy PhaseEnds (pre-PA3)\n"
                "# phase | title | milestone | date | path\n")

RETIRED_AGENTS = ("coder-opus46.md", "coder-sonnet.md", "expert-fable-high.md", "partner.md",  # 3.25 T6a: + the five per-model role agents (pa-expert, pa-coder, pa-thinker replace them)
                  "expert-opus55.md", "expert-fable.md", "coder-opus55.md", "thinker.md", "deep-thinker.md")  # partner.md: renamed claude.md (3.22 T8f), pa-claude.md (T8g); was ("coder-opus46.md", "coder-sonnet.md") (3.9.5 T15); was ("coder-opus46.md",) (3.9.5 T9); coder-opus46 was also the hard-tier expert's agent file (3.9 T1: back as the hard tier)
RETIRED_GEN3 = tuple([".claude/agents/%s.md" % a for a in (     # 3.24 T5: the Gen 3 loop (T3.1); pruned
    "pa-session", "critic", "review", "discuss", "discuss-high", "discuss-max", "planner-gen",
    "planner-phase", "expert-opus55-5m", "expert-fable-5m", "plain")]  # recorded or not (bfm: untracked)
    + [".claude/commands/%s.md" % c for c in ("discuss", "plangen", "planphase", "proceed", "thoughts")]
    + ["tools/expert_ttl.py", "templates/discussion.template.md"])

# --------------------------------------------------------------------------- state

class Proj(object):
    """The P1 facts, passed to every later step."""

    def __init__(self, **kw):
        self.__dict__.update(kw)

    def __repr__(self):                                            # pragma: no cover
        return "Proj(%s)" % ", ".join("%s=%r" % kv for kv in sorted(self.__dict__.items()))

    def path(self, rel):
        return os.path.join(self.repo, rel.replace("/", os.sep))


class _Written(list):
    """A written-path bucket: a path already written this run is not marked again.

    ``created``, ``updated`` and ``forced`` share one ``seen`` set, so a path created
    and then appended to stays one "created", and a path updated twice is one "updated".
    """

    def __init__(self, seen):
        list.__init__(self)
        self._seen = seen

    def append(self, rel):
        if rel in self._seen:
            return
        self._seen.add(rel)
        list.append(self, rel)


class Manifest(object):
    """Every file the run touched, by what happened to it."""

    def __init__(self):
        seen = set()            # every path written this run (first bucket wins)
        self.created = _Written(seen)   # written for the first time
        self.updated = _Written(seen)   # merged/appended in place (settings.json, .gitignore)
        self.forced = _Written(seen)    # project-edited, overwritten because of --force
        self.skipped = []       # already byte-identical
        self.edited = []        # project-edited, left alone (no --force)
        self.retired = []       # (source, destination) moved out of the load order
        self.removed = []       # pruned by the refresh; ``git add`` stages the deletion

    def mark(self):
        return (len(self.created), len(self.updated), len(self.forced),
                len(self.skipped), len(self.edited), len(self.retired), len(self.removed))

    def since(self, mark):
        m = mark
        return {"created": self.created[m[0]:], "updated": self.updated[m[1]:],
                "forced": self.forced[m[2]:], "skipped": self.skipped[m[3]:],
                "edited": self.edited[m[4]:], "retired": self.retired[m[5]:],
                "removed": self.removed[m[6]:]}

    @staticmethod
    def changed(d):
        return (len(d["created"]) + len(d["updated"]) + len(d["forced"]) + len(d["retired"])
                + len(d["removed"]))

    @property
    def commit_paths(self):
        """Everything worth naming in ``git add`` (``.run/`` is gitignored)."""
        out = []
        for rel in self.created + self.updated + self.forced + self.removed:
            if rel.startswith(".run/") or rel in out:
                continue
            out.append(rel)
        for src, dst in self.retired:
            for rel in (src, dst):
                if rel not in out:
                    out.append(rel)
        return out


# --------------------------------------------------------------------------- files

def _read(path):
    with open(path, "rb") as fh:
        return fh.read()


def _lf_only(rel):
    """A managed agent, command or skill markdown file: installed with LF line endings."""
    return rel.endswith(".md") and rel.startswith(
        (".claude/agents/", ".claude/commands/", ".claude/skills/"))


def _fill(text, mapping):
    """Replace every ``{{KEY}}`` present in ``mapping``; the rest stay as prompts."""
    for key, value in mapping.items():
        text = text.replace("{{%s}}" % key, value)
    return text


def _ensure_dir(env, path):
    if not env.dry_run:
        os.makedirs(path, exist_ok=True)


def place(env, rel, text=None, src=None, upgrade=None):
    """Create ``<repo>/<rel>``; byte-compare first and after.

    Returns ``"created"``, ``"same"`` (identical already), ``"edited"`` (differs and
    kept), ``"forced"`` (differs and overwritten) or ``"planned"`` (``--dry-run``).
    With ``upgrade`` (a :class:`managed.Refresh`, T8) a differing file is classified
    against the prior record: upstream-only is overwritten (``"updated"``), a
    CRLF-only difference is ``"same"``, the rest stay ``"edited"``. Agent, command and
    skill ``.md`` files are written LF-only; a CRLF copy with the same content is rewritten.
    T15: a clean three-way merge is written (``"merged"``); a tool, command or template
    without base or with overlap gets the upstream bytes, the user's kept as ``.yours``
    (``"replaced"``).
    """
    data = text.encode("utf-8") if text is not None else _read(src)
    lf_only = _lf_only(rel)
    if lf_only:     # fix-1: CRLF in agent frontmatter makes Claude Code drop the agent
        data = data.replace(b"\r\n", b"\n")
    dst = env.path(rel)
    exists = os.path.isfile(dst)

    if exists and same_bytes(dst, data):
        env.man.skipped.append(rel)
        return "same"
    upstream = False
    if exists and not env.force:
        cur = _read(dst)
        kind = upgrade.classify(rel, cur, data) if upgrade is not None else "conflict"
        if kind == "same" and lf_only and b"\r\n" in cur and not env.dry_run:
            with open(dst, "wb") as fh:             # heal: same content, CRLF bytes -> LF-only
                fh.write(data)
            env.man.updated.append(rel)
            note("~ %s rewritten LF-only (CRLF line endings)" % rel)
            return "same"
        if kind == "same":
            env.man.skipped.append(rel)
            return "same"
        if kind not in ("updated", "merged", "replaced"):
            env.man.edited.append(rel)
            return "edited"
        upstream = kind
        if kind == "merged":
            data = upgrade.merged[rel][1]
        elif kind == "replaced":
            data = data.replace(b"\r\n", b"\n")

    bucket = env.man.updated if upstream else env.man.forced if exists else env.man.created
    # D4: a later write supersedes an earlier "edited" mark
    if rel in env.man.edited:
        env.man.edited.remove(rel)
    bucket.append(rel)
    if env.dry_run:
        return "planned"

    _ensure_dir(env, os.path.dirname(dst))
    tmp = dst + ".pa3tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, dst)
    if not same_bytes(dst, data):                                  # pragma: no cover
        raise OSError("byte compare failed for %s" % rel)
    if upstream == "replaced":
        upgrade.save_yours(rel)
    return upstream or ("forced" if exists else "created")


def write_changed(env, rel, text, backup=True):
    """Write a file we own the content of (settings.json): back it up, then replace."""
    data = text.encode("utf-8")
    dst = env.path(rel)
    exists = os.path.isfile(dst)
    if exists and same_bytes(dst, data):
        env.man.skipped.append(rel)
        return "same", None

    if env.dry_run:
        (env.man.updated if exists else env.man.created).append(rel)
        return "planned", None

    saved = None
    if exists and backup:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        # D3: backups go under .run/backups/ (gitignored) with a flattened name
        bak_dir = env.path(".run/backups")
        os.makedirs(bak_dir, exist_ok=True)
        flat = rel.replace("/", "--").replace("\\", "--")
        saved = os.path.join(bak_dir, "%s.bak-%s" % (flat, stamp))
        n = 1
        while os.path.exists(saved):
            saved = os.path.join(bak_dir, "%s.bak-%s.%d" % (flat, stamp, n))
            n += 1
        shutil.copyfile(dst, saved)
    _ensure_dir(env, os.path.dirname(dst))
    fsutil.atomic_write_text(dst, text)
    # D4: a later write supersedes an earlier "edited" mark
    if rel in env.man.edited:
        env.man.edited.remove(rel)
    (env.man.updated if exists else env.man.created).append(rel)
    return ("updated" if exists else "created"), saved


def copy_dir(env, src_dir, dst_rel, transform=None, recurse=False, only=None, upgrade=None):
    """Copy a packaged directory into the project; returns the per-file results."""
    out = []
    if not os.path.isdir(src_dir):
        return out
    for name in sorted(os.listdir(src_dir)):
        if name == "__pycache__" or name.endswith(".pyc"):
            continue
        src = os.path.join(src_dir, name)
        rel = "%s/%s" % (dst_rel, name)
        if os.path.isdir(src):
            if recurse:
                out.extend(copy_dir(env, src, rel, transform=transform, recurse=True,
                                    only=only, upgrade=upgrade))
            continue
        if only and not name.endswith(only):
            continue
        if transform is None:
            out.append((rel, place(env, rel, src=src, upgrade=upgrade)))
        else:
            with open(src, "r", encoding="utf-8", newline="") as fh:
                text = transform(fh.read())
            out.append((rel, place(env, rel, text=text, upgrade=upgrade)))
    return out


def _raw_pa_json(env):
    """The raw ``.claude/pa.json`` dict (C0084: the file, not the merged config), else ``{}``."""
    try:
        with open(env.path(".claude/pa.json"), "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _bash_path():
    """3.23 T2: pa.json ``bash`` under mod on. Windows: ``CLAUDE_CODE_GIT_BASH_PATH``, else
    ``<git install>/bin/bash.exe`` beside ``shutil.which("git")`` (…/Git/cmd/git.exe) when it
    exists (found by walking up from git), else empty so the mod derives it; elsewhere ``bash``."""
    if os.name != "nt":
        return "bash"
    env_path = os.environ.get("CLAUDE_CODE_GIT_BASH_PATH")
    if env_path:
        return env_path
    git = shutil.which("git")
    if git:
        # 3.23 T10: git can be …/Git/cmd/git.exe (Windows PATH) or …/Git/mingw64/bin/git.exe (a Git Bash
        # shell's PATH), so walk up to the install root holding bin/bash.exe
        d = os.path.dirname(git)
        for _ in range(4):
            cand = os.path.join(d, "bin", "bash.exe")
            if os.path.isfile(cand):
                return cand.replace("\\", "/")
            d = os.path.dirname(d)
    return ""  # never a bare "bash" on Windows (it can be WSL's); the mod derives Git Bash itself


def _preset(env):
    """The ladder preset, once per run (3.10.6 T2): ``env.preset`` when set > the ledger's
    ``override`` row for the cached email > the credentials tier > ``accounts.tier_for``."""
    forced = getattr(env, "preset", None)
    if forced in ladder.PRESETS:
        return forced
    from .. import accounts
    email, conn = None, None
    try:
        email = accounts._cache_read().get("email")
    except Exception:
        pass
    try:
        from .. import db
        if os.path.exists(paths.db_path()):
            conn = db.connect(paths.db_path(), readonly=True)
    except Exception:
        conn = None
    try:
        if conn is not None and email:
            try:
                got = conn.execute("SELECT tier, tier_source FROM accounts WHERE email=?",
                                   (email,)).fetchone()
                if got is not None and got[1] == "override" and got[0] in ladder.PRESETS:
                    return got[0]
            except Exception:
                pass
        try:
            tier = accounts.login_tier()
            if tier in ladder.PRESETS:
                return tier
        except Exception:
            pass
        try:
            tier = accounts.tier_for(conn, email, _raw_pa_json(env))
            return tier if tier in ladder.PRESETS else "max5"
        except Exception:
            return "max5"
    finally:
        if conn is not None:
            try:
                from .. import db
                db.close(conn)
            except Exception:
                pass


def _absent_agent(env, up, rel):
    """An agent the preset leaves out (3.10.6 T2): never written; an unedited copy is deleted,
    an edited one kept and staged as a conflict (C0053). Records ``absent: "tier"``."""
    ent = up.prior.get(rel) if isinstance(up.prior.get(rel), dict) else None
    keep = {k: (ent or {}).get(k) for k in ("base", "sha", "user")}
    gone = {"absent": "tier", "base": None, "sha": None, "user": None}
    dst = env.path(rel)
    if not os.path.isfile(dst):
        up.absent[rel] = gone
        return
    cur = _read(dst)
    s = managed.sha(cur)
    user = keep["user"] if isinstance(keep["user"], dict) else None
    if user and user.get("sha") == s:           # the user's recorded copy: keep it quietly
        up.absent[rel] = dict(keep, absent="tier")
        env.man.edited.append(rel)
        return
    with open(os.path.join(env.pkg, "agents", rel.rsplit("/", 1)[1]), "rb") as fh:
        pkg = fh.read()
    if env.force or s in (keep["sha"], managed.sha(pkg)) or s in up._history(rel):
        up.absent[rel] = gone
        if env.dry_run:
            step("P3", "files", "SKIP", "would remove %s (not in this plan tier)" % rel)
            return
        up._drop(rel)
        up.dropped.append(rel)
        return
    up.absent[rel] = dict(keep, absent="tier")
    up.kinds[rel] = "conflict"
    up.conflicts.append((rel, cur, b"", ent))
    env.man.edited.append(rel)


def copy_agents(env, up):
    """``.claude/agents/*.md`` through :func:`ladder.render` at the run's preset (3.10.6 T2):
    the only route that writes agents. Returns the per-file results (absent agents omitted).
    3.24 T3.1: every packaged agent; was pa-claude, thinker and deep-thinker only under mod on."""
    out = []
    src_dir = os.path.join(env.pkg, "agents")
    if not os.path.isdir(src_dir):
        return out
    for name in sorted(os.listdir(src_dir)):
        src = os.path.join(src_dir, name)
        if not name.endswith(".md") or not os.path.isfile(src):
            continue
        rel = ".claude/agents/" + name
        with open(src, "r", encoding="utf-8", newline="") as fh:
            text = ladder.render(name[:-3], fh.read(), env.ladder_preset, env.ladder_override)
        if text is None:
            _absent_agent(env, up, rel)
            continue
        out.append((rel, place(env, rel, text=text, upgrade=up)))
    return out


# --------------------------------------------------------------------------- git

def _git(repo, *args, **kw):
    """Run git in ``repo``; returns ``(returncode, output)``.  Never raises."""
    exe = shutil.which("git")
    if not exe:
        return 127, "git not found on PATH"
    try:
        proc = subprocess.run((exe, "-C", repo) + tuple(args), stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=kw.get("timeout", 60))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return 1, str(exc)
    return proc.returncode, (proc.stdout or b"").decode("utf-8", "replace")


GIT_LOCK_TRIES = 10       # 3.36.7: a git call that meets another process's index.lock is tried again
GIT_LOCK_WAIT_S = 1.0


def _git_retry(repo, *args):
    """``_git`` that waits out another process's ``index.lock`` (3.36.7: an update installed while a task's shell or
    agent runs git), up to :data:`GIT_LOCK_TRIES` tries :data:`GIT_LOCK_WAIT_S` apart."""
    rc, out = _git(repo, *args)
    tries = 1
    while rc != 0 and "index.lock" in out and tries < GIT_LOCK_TRIES:
        time.sleep(GIT_LOCK_WAIT_S)
        rc, out = _git(repo, *args)
        tries += 1
    return rc, out


def _commit_only(repo, message, rels):
    """One commit of exactly ``rels`` (relative to ``repo``, taken literally, read from a file so no command line
    overflows), anything else staged left staged; ``index.lock`` waited out (3.36.7)."""
    import tempfile

    fd, spec = tempfile.mkstemp(prefix="pa3-commit-", suffix=".txt")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write("\0".join(rels).encode("utf-8"))
        return _git_retry(repo, "--literal-pathspecs", "commit", "-m", message,
                          "--pathspec-from-file=%s" % spec, "--pathspec-file-nul")
    finally:
        try:
            os.remove(spec)
        except OSError:
            pass


def git_toplevel(repo):
    """The work tree holding ``repo``, or ``None`` when it is not a git repository."""
    rc, out = _git(repo, "rev-parse", "--show-toplevel")
    if rc != 0:
        return None
    line = out.strip().splitlines()[0].strip() if out.strip() else ""
    return sm.abs_fwd(line) if line else None


def git_tracked(repo, rel):
    rc, _out = _git(repo, "ls-files", "--error-unmatch", "--", rel)
    return rc == 0


# --------------------------------------------------------------------------- P1

def _pa3_version(pa3_dir):
    text = fsutil.read_text(os.path.join(pa3_dir, "VERSION"), "")
    for line in text.splitlines():
        if line.startswith("version:"):
            return line.split(":", 1)[1].strip()
    return None


_REFUSE_PATTERNS = None


def _refuse_set():
    """Paths that should never be governed (expanded at call time)."""
    global _REFUSE_PATTERNS
    if _REFUSE_PATTERNS is None:
        h = os.path.expanduser("~")
        _REFUSE_PATTERNS = {os.path.normcase(os.path.abspath(p)) for p in [
            h, os.path.join(h, "Downloads")]}
    return _REFUSE_PATTERNS


def _is_drive_root(path):
    """True for ``/``, ``C:/``, ``D:\\``, ``/mnt/<x>``."""
    norm = os.path.normcase(os.path.abspath(path)).replace("\\", "/").rstrip("/")
    if not norm or norm == "/":
        return True
    # Windows drive root: "c:" (after rstrip /)
    if len(norm) == 2 and norm[1] == ":":
        return True
    # /mnt/<letter>
    import re as _re
    if _re.match(r"^/mnt/[a-z]$", norm):
        return True
    return False


def git_checks(repo, opts):
    """Pre-flight git checks before detect_project.

    Returns an error message string when the repo is not suitable, or ``None``
    when everything is fine (the repo may have been initialised as a side effect).
    """
    # git on PATH
    exe = shutil.which("git")
    if not exe:
        return "git is not on PATH: install git first"

    # refuse dangerous targets
    norm = os.path.normcase(os.path.abspath(repo))
    if norm in _refuse_set() or _is_drive_root(repo):
        return "refusing to govern %s: pick the project's folder" % sm.abs_fwd(repo)

    # empty folder without .git: offer to initialise
    if not os.path.isdir(os.path.join(repo, ".git")) and git_toplevel(repo) is None:
        if getattr(opts, "dry_run", False):
            note("would initialise a git repository in %s" % sm.abs_fwd(repo))
            return None
        if getattr(opts, "yes", False):
            do_init = True
        else:
            from . import is_tty as _is_tty
            if _is_tty():
                answer = ask("initialise a git repository here? [y/N]", "n", opts)
                do_init = answer.strip().lower().startswith("y")
            else:
                do_init = False
        if do_init:
            try:
                subprocess.run([exe, "init", "-q", repo],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=30, check=True)
                note("initialised git repository in %s" % sm.abs_fwd(repo))
            except (OSError, subprocess.SubprocessError) as exc:
                return "git init failed: %s" % exc

    # core.safecrlf: set to false when unset (never on a dry run: the session-start hook probes with dry_run)
    if getattr(opts, "dry_run", False):
        return None
    top = git_toplevel(repo)
    if top:
        rc, out = _git(top, "config", "core.safecrlf")
        if rc != 0 or not out.strip():
            _git(top, "config", "core.safecrlf", "false")
            note("set core.safecrlf false in %s" % sm.abs_fwd(top))

    return None


def _complete_package(path):
    """True when ``path`` holds the skill template, ``templates/`` and ``agents/``."""
    return (os.path.isfile(os.path.join(path, "skills", "project-architect",
                                        "SKILL.template.md"))
            and os.path.isdir(os.path.join(path, "templates"))
            and os.path.isdir(os.path.join(path, "agents")))


def _version_source(pa3_dir):
    """The ``source:`` line of ``<pa3_dir>/VERSION`` (the machine clone), or None."""
    text = fsutil.read_text(os.path.join(pa3_dir, "VERSION"), "")
    for line in text.splitlines():
        if line.startswith("source:"):
            return line.split(":", 1)[1].strip() or None
    return None


def resolve_package(pa3_dir, script_root=None):
    """The package dir: the script's own when complete, else the VERSION source clone.

    The installed root (``~/.claude/pa3/``) holds only ``pa/`` and the entry scripts, so
    ``--project`` run from there reads skills, templates and agents from the clone it was
    installed from (``<source>/project-architect-3.0`` or ``<source>``). None when neither.
    """
    here = script_root or package_root()
    if _complete_package(here):
        return here
    source = _version_source(pa3_dir)
    if source:
        for cand in (os.path.join(source, "project-architect-3.0"), source):
            if _complete_package(cand):
                return cand
    return None


def detect_project(opts):
    """P1: git check, layout, interpreter, the root install, the inventory table."""
    raw = opts.project if opts.project not in (None, "") else "."
    repo = os.path.abspath(os.path.expanduser(raw))
    if not os.path.isdir(repo):
        step("P1", "detect", "FAIL", "no such directory: %s" % repo)
        return None

    # Pre-flight git checks
    err = git_checks(repo, opts)
    if err:
        step("P1", "detect", "FAIL", err)
        return None

    # When running from a clone source, ensure_clone first
    source = getattr(opts, "source", None)
    no_clone = getattr(opts, "no_clone", False)
    clone_behind = 0
    if getattr(opts, "dry_run", False):
        no_clone = True                                           # a dry run writes nothing
    if not no_clone and source:
        from .root import ensure_clone, Env as _Env
        cfg_dir = getattr(opts, "config_dir", None) or paths.config_dir()
        _env = _Env(config_dir=sm.abs_fwd(cfg_dir))
        clone_info = ensure_clone(_env, source)
        clone_behind = clone_info.get("behind", 0)
        warning = clone_warning(clone_info)
        if warning:
            note(warning)
        elif clone_behind:
            note("WARN clone behind by %d" % clone_behind)
    elif not no_clone:
        # Check whether we're running from a clone (VERSION source: names it)
        pa3_dir = getattr(opts, "pa3_dir", None) or paths.install_dir()
        ver_path = os.path.join(pa3_dir, "VERSION")
        ver_text = fsutil.read_text(ver_path, "")
        clone_source = None
        for line in ver_text.splitlines():
            if line.startswith("source:"):
                clone_source = line.split(":", 1)[1].strip()
                break
        if clone_source and os.path.isdir(os.path.join(clone_source, ".git")):
            from .root import ensure_clone, Env as _Env
            # maintain the clone VERSION names, not <config-dir>/pa3-src (a clone of the clone)
            named = os.path.normpath(os.path.abspath(clone_source))
            _env = _Env(config_dir=sm.abs_fwd(os.path.dirname(named)),
                        _clone_dir_name=os.path.basename(named))
            clone_info = ensure_clone(_env, clone_source)
            clone_behind = clone_info.get("behind", 0)
            warning = clone_warning(clone_info)
            if warning:
                note(warning)
            elif clone_behind:
                note("WARN clone behind by %d" % clone_behind)

    layout, sig, rows = detect_mod.inventory(repo)
    top = git_toplevel(repo)
    if top is None and not opts.force:
        step("P1", "detect", "FAIL",
             "not a git repository: %s (run `git init` first, or --force)" % sm.abs_fwd(repo))
        return None

    py_exe, py_how = detect_interpreter(getattr(opts, "python", None))
    pa3_dir = sm.abs_fwd(getattr(opts, "pa3_dir", None) or paths.install_dir())
    pa3_version = _pa3_version(pa3_dir)
    script_root = package_root()
    pkg = resolve_package(pa3_dir, script_root)
    if pkg is None:
        step("P1", "detect", "FAIL",
             "package not found beside %s or under VERSION source (%s): reinstall the root "
             "with `pa_install.py --root --source <repo>`"
             % (sm.abs_fwd(script_root), _version_source(pa3_dir) or "none"))
        return None
    pkg = sm.abs_fwd(pkg)
    name = (opts.name or os.path.basename(repo.rstrip(os.sep)) or "project").strip()
    env = Proj(
        repo=repo,
        repo_fwd=sm.abs_fwd(repo),
        name=name,
        tagline=(opts.tagline or "").strip(),
        layout=layout,
        signals=sig,
        py_exe=py_exe,
        py_how=py_how,
        pkg=pkg,
        pa3_dir=pa3_dir,
        pa3_version=pa3_version,
        git_top=top,
        dry_run=bool(opts.dry_run),
        force=bool(opts.force),
        no_commit=bool(getattr(opts, "no_commit", False)),
        interphase=getattr(opts, "interphase", None),
        yes=bool(getattr(opts, "yes", False)),
        man=Manifest(),
        warnings=[],
    )

    if env.layout == "fresh" and not env.tagline:
        # T10 (3.11): the constitution's own line is the default, at a prompt and under --yes
        # (the ! line), so CLAUDE.md and the card never keep "edit me" when it names one
        from . import howwework
        known = howwework._tagline_from_constitution(
            fsutil.read_text(os.path.join(repo, "PROJECT_CONTEXT.md"), "") or "")
        env.tagline = ask("one line: what this project is", known or DEFAULT_TAGLINE, opts)

    if top is None:
        env.warnings.append("not a git repository -- --force: nothing will be committed")
    elif os.path.normcase(top) != os.path.normcase(env.repo_fwd):
        env.warnings.append("installing into a subdirectory of the repository at %s" % top)
    if pa3_version is None:
        env.warnings.append("no %s/VERSION -- run `pa_install.py --root` first "
                            "(the hooks, the statusline and the ledger are per machine)"
                            % pa3_dir)
    step("P1", "detect", "DONE", "%s -- %s"
         % (detect_mod.LABEL[layout], env.repo_fwd))
    note("project     %s" % env.name)
    note("python      %s (%s)" % (env.py_exe, env.py_how))
    note("package     %s" % env.pkg)
    note("pa3 root    %s (%s)" % (env.pa3_dir, "VERSION %s" % pa3_version
                                  if pa3_version else "not installed"))
    for label, value in rows:
        note("%-11s %s" % (label, value))
    note("plan        %s" % _plan_line(env))
    for warn in env.warnings:
        note("warn: %s" % warn)
    return env


def _plan_line(env):
    if env.layout == "pa3":
        return "refresh %s (byte-for-byte) and the PA3 lines of HOW_WE_WORK.md and CLAUDE.md; " \
               "plans, rules, cookbook and the project's own lines are left alone" % ", ".join(REFRESHED)
    return ("bootstrap .run/ + phase-ends/current/, .claude/{agents,skills,commands,"
            "pa.json,settings.json}, tools/, templates/, rules/, cookbook/, docs/, "
            "CLAUDE.md, HOW_WE_WORK.md")


def confirm(env, opts):
    """One confirmation for the whole install; ``--yes``/no TTY/dry run skip it."""
    if opts.dry_run or opts.yes or not is_tty():
        return True
    answer = ask("install Project Architect 3.0 into %s? (y/n)" % env.repo_fwd, "y", opts)
    if answer.strip().lower().startswith("y"):
        return True
    print("aborted -- nothing was written")
    return False


# --------------------------------------------------------------------------- P2

def _template(env, name):
    return os.path.join(env.pkg, "templates", name)


def _template_text(env, name):
    with open(_template(env, name), "r", encoding="utf-8", newline="") as fh:
        return fh.read()


def _now_iso_utc():
    """UTC ISO-8601 with a trailing ``Z`` (matches ``pa.transcript.iso()``, T10.1)."""
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + "Z"


def _mod_keys(existing):
    """3.24 T5: pa.json ``mod`` (always on), ``upgrade`` (kept, else auto; decision 6) and ``bash``
    (kept, else found, per machine), in write order."""
    return (("mod", "on"), ("upgrade", existing.get("upgrade") or "auto"),
            ("bash", existing.get("bash") or _bash_path()))                 # 3.23 T2


def _put_json_key(text, key, value):
    """3.24 T5: ``text`` (a JSON object) with top-level ``key`` set to ``value``: a string value
    replaced in place, an absent key inserted after the opening brace; the rest kept byte for byte."""
    pat = re.compile(r'^(\s*"%s"\s*:\s*)"(?:[^"\\]|\\.)*"' % re.escape(key), re.M)
    if pat.search(text):
        return pat.sub(lambda m: m.group(1) + json.dumps(value), text, count=1)
    if re.search(r'^\s*"%s"\s*:' % re.escape(key), text, re.M):
        data = json.loads(text)                     # a non-string value: rewrite the document
        data[key] = value
        return json.dumps(data, indent=2) + "\n"
    return re.sub(r"^\{", lambda m: '{\n  "%s": %s,' % (key, json.dumps(value)), text, count=1)


def _drop_json_key(text, key):
    """3.32.1: ``text`` (a JSON object) without top-level ``key``: a string-valued line followed by
    another key removed in place, the rest kept byte for byte; otherwise the document rewritten."""
    pat = re.compile(r'^[ \t]*"%s"\s*:\s*"(?:[^"\\]|\\.)*"\s*,[ \t]*\r?\n' % re.escape(key), re.M)
    new = pat.sub("", text, count=1)
    try:
        if key not in json.loads(new):
            return new
    except ValueError:
        pass
    data = json.loads(text)
    data.pop(key, None)
    return json.dumps(data, indent=2) + "\n"


def _drop_install_source(text):
    """3.36: ``text`` (pa.json) without ``install.source`` (the update source is PA3's constant, pa.release): the
    ``"source": "...",`` entry removed in place, else the document rewritten."""
    pat = re.compile(r'("install"\s*:\s*\{\s*)"source"\s*:\s*"(?:[^"\\]|\\.)*"\s*,\s*')
    new = pat.sub(lambda m: m.group(1), text, count=1)
    try:
        inst = json.loads(new).get("install")
        if not (isinstance(inst, dict) and "source" in inst):
            return new
    except (ValueError, AttributeError):
        pass
    data = json.loads(text)
    if isinstance(data.get("install"), dict):
        data["install"].pop("source", None)
    return json.dumps(data, indent=2) + "\n"


def pa_json_mod(env):
    """3.24 T5: a pa3 upgrade's pa.json takes :func:`_mod_keys` (its other keys kept); a mode change
    marks ``restart: needed``. Returns the changed keys ``[(key, old, new)]``."""
    rel = ".claude/pa.json"
    if not os.path.isfile(env.path(rel)):
        place(env, rel, text=pa_json_text(env))
        return [("pa.json", None, "written")]
    text = fsutil.read_text(env.path(rel), "")
    try:
        existing = json.loads(text)
    except ValueError:
        env.warnings.append(".claude/pa.json does not parse: mod, upgrade and bash not written")
        return []
    existing = existing if isinstance(existing, dict) else {}
    changed, new = [], text
    for key, value in _mod_keys(existing):
        if existing.get(key) != value:
            changed.append((key, existing.get(key), value))
            new = _put_json_key(new, key, value)
    # 3.32.1: the retired ``rhythm`` becomes ``drive: autopilot`` where no ``drive`` is set; beside one it just goes
    if "rhythm" in existing:
        if "drive" not in existing:
            changed.append(("drive", None, "autopilot"))
            new = _put_json_key(new, "drive", "autopilot")
        changed.append(("rhythm", existing["rhythm"], None))
        new = _drop_json_key(new, "rhythm")
    # 3.37.5 (developer 2026-12-24): once per project: what 3.37.0 archived as ``ladder.old`` is the project's ``ladder``
    # again, cleaned of what sets nothing (``pa-expert@high``) and filed under the Claude subscription tier in use; a
    # ``ladder`` written since wins and is filed the same way. The mod shows one line (pa/tiers.py NOTE)
    was = "ladder" if "ladder" in existing else LADDER_OLD if LADDER_OLD in existing else None
    if was:
        tier = _preset(env)
        ladders, dropped = ladder.tidy(existing[was], tier)
        if was == LADDER_OLD or ladders != existing[was]:
            changed.append((was, existing[was], {"ladder": ladders}))
            data = {k: v for k, v in json.loads(new).items() if k not in ("ladder", LADDER_OLD)}
            if ladders:
                data["ladder"] = ladders
            new = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
            _note_ladder(env, tiers.filed_text(ladders, dropped, tier, back=was == LADDER_OLD))
    # 3.36: the update source is PA3's constant (pa.release); pa.json's ``install.source`` goes
    inst = existing.get("install")
    if isinstance(inst, dict) and "source" in inst:
        changed.append(("install.source", inst["source"], None))
        new = _drop_install_source(new)
    if not changed:
        env.man.skipped.append(rel)
        return []
    json.loads(new)                                      # refuse to write broken JSON
    if any(k == "mod" for k, _o, _n in changed):
        env.restart = True
    write_changed(env, rel, new, backup=False)
    return changed


def _pa_json_preset(env):
    """3.24 T12e: write the run's resolved ``env.ladder_preset`` to pa.json ``preset`` (other keys
    kept), so pa.json never disagrees with the agents this run renders. No pa.json, a pa.json that
    does not parse, a dry run or an equal value: nothing written."""
    rel = ".claude/pa.json"
    preset = getattr(env, "ladder_preset", None)
    if env.dry_run or preset not in ladder.PRESETS or not os.path.isfile(env.path(rel)):
        return
    text = fsutil.read_text(env.path(rel), "")
    try:
        existing = json.loads(text)
    except ValueError:
        return
    if not isinstance(existing, dict) or existing.get("preset") == preset:
        return
    new = _put_json_key(text, "preset", preset)
    json.loads(new)                                      # refuse to write broken JSON
    with open(env.path(rel), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(new)
    if rel not in env.man.created and rel not in env.man.updated:
        env.man.updated.append(rel)


def _pa_json_version(env):
    """3.32.15: pa.json ``pa_version`` follows the install that refreshes the project (other keys kept). It was
    stamped only when pa.json was first written, so it lagged every update (bfm-decomp said 3.11 on 3.32.14, and
    /pa-bugreport printed it). No pa.json, a pa.json that does not parse, a dry run or an equal value: nothing written."""
    rel = ".claude/pa.json"
    if env.dry_run or not PA_VERSION or not os.path.isfile(env.path(rel)):
        return
    text = fsutil.read_text(env.path(rel), "")
    try:
        existing = json.loads(text)
    except ValueError:
        return
    if not isinstance(existing, dict) or existing.get("pa_version") == PA_VERSION:
        return
    new = _put_json_key(text, "pa_version", PA_VERSION)
    json.loads(new)                                      # refuse to write broken JSON
    with open(env.path(rel), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(new)
    if rel not in env.man.created and rel not in env.man.updated:
        env.man.updated.append(rel)


LADDER_OLD = "ladder.old"     # 3.37.0 archived pa.json's ``ladder`` under it; 3.37.5 brings it back


def _note_ladder(env, text):
    """3.37.5: the one line the mod shows after the update. Never fails an install."""
    if env.dry_run or not text:
        return
    try:
        tiers.add_note(env.path("."), "back", text)
    except Exception:
        pass


def pa_json_text(env):
    """``pa.json.template`` with the project name, the interpreter, the version and
    ``installed_at`` (T10.1): stamped once, carried forward unchanged from an existing
    ``.claude/pa.json`` on every later run so a re-install never moves the cutoff."""
    text = _fill(_template_text(env, "pa.json.template"),
                 {"PROJECT_NAME": env.name, "PY": env.py_exe})
    text = re.sub(r'("pa_version"\s*:\s*)"[^"]*"',
                  lambda m: m.group(1) + json.dumps(PA_VERSION), text, count=1)
    existing = fsutil.read_json(env.path(".claude/pa.json"), {}) or {}
    stamp = existing.get("installed_at") or _now_iso_utc()
    text = re.sub(r'("installed_at"\s*:\s*)null',
                  lambda m: m.group(1) + json.dumps(stamp), text, count=1)
    # the plan tier: the existing pa.json value > the interview answer > "max5"
    tier = existing.get("tier")
    if tier not in _TIERS:
        tier = (_interview(env) or {}).get("tier")
    if tier not in _TIERS:
        tier = "max5"
    text = re.sub(r'("tier"\s*:\s*)"[^"]*"',
                  lambda m: m.group(1) + json.dumps(tier), text, count=1)
    # 3.10.6 T3: the reconciled ``preset`` and the developer's ``ladder`` survive a forced rewrite (place keeps a
    # differing pa.json unless --force); 3.3 T6: and the project's ``external`` block
    for key in ("ladder", "preset", "external"):
        if key in existing and ('"%s"' % key) not in text:
            text = re.sub(r'("tier"\s*:\s*"[^"]*")',
                          lambda m, k=key: m.group(1) + ',\n  "%s": %s' % (k, json.dumps(existing[k])),
                          text, count=1)
    # 3.22: pa.json ``mod``; 3.24 T3.1: every install writes mod on, upgrade (kept, else ask) and
    # bash (kept, else found); was ``--mod on`` only (also setting warmer off), ``--mod off`` wrote mod off
    # 3.24 T5: resolved once (:func:`_mod_keys`), replacing the template's values; upgrade defaults to auto
    for key, value in _mod_keys(existing):
        text = _put_json_key(text, key, value)
    ped =getattr(env, "phase_ends_dir", "phase-ends")
    if ped != "phase-ends":
        text = re.sub(r'("phase_ends_dir"\s*:\s*)"[^"]*"',
                      lambda m: m.group(1) + json.dumps(ped), text, count=1)
    json.loads(text)                                     # refuse to write broken JSON
    return text


def gitignore_text(current):
    """``current`` plus the PA3 block, appended once (returns ``None`` when nothing changes). 3.32.9: a block written
    before gets the journal's day folders line after its marker, in the file's own line ending."""
    if GITIGNORE_MARKER in current:
        if JOURNAL_IGNORE in current:
            return None
        eol = current.find("\n", current.index(GITIGNORE_MARKER))
        nl = "\r\n" if "\r\n" in current else "\n"
        if eol < 0:
            return current + nl + JOURNAL_IGNORE + nl
        return current[:eol + 1] + JOURNAL_IGNORE + nl + current[eol + 1:]
    if not current:
        return GITIGNORE_BLOCK
    sep = "" if current.endswith("\n\n") else ("\n" if current.endswith("\n") else "\n\n")
    return current + sep + GITIGNORE_BLOCK


def bootstrap(env, skip=None):
    """P2: ``.run/``, ``phase-ends/`` (+ the open phase), ``pa.json``, ``.gitignore``.

    *skip* is a set of relative paths that a later mapping row will generate;
    bootstrap must not pre-place them (D1: the stub would make ``_check_done``
    skip the real generation).
    """
    if env.layout == "pa3":
        changed = pa_json_mod(env)                       # 3.24 T5: mod on, upgrade, bash
        gi = gitignore_text(fsutil.read_text(env.path(".gitignore"), ""))   # 3.32.9: the journal's day folders
        if gi is not None:
            write_changed(env, ".gitignore", gi, backup=False)
        if not changed and gi is None:
            step("P2", "bootstrap", "SKIP", "pa3 upgrade: the project tree is already bootstrapped")
            return "SKIP"
        what = ([".claude/pa.json %s" % ", ".join(k for k, _o, _n in changed)] if changed else []) + \
            ([".gitignore: the journal's live day folders"] if gi is not None else [])
        step("P2", "bootstrap", "SKIP" if env.dry_run else "DONE", "pa3 upgrade: %s" % "; ".join(what))
        for key, old, new in changed:
            note("~ pa.json   %s: %s -> %s" % (key, json.dumps(old), json.dumps(new)))
        return "SKIP" if env.dry_run else "DONE"
    mark = env.man.mark()
    ped = getattr(env, "phase_ends_dir", "phase-ends")
    skip = skip or set()
    fresh_run = not os.path.isdir(env.path(".run"))      # 3.35: no .run/ yet: no earlier work to catch up with

    for rel in (".run", ".run/logs", ped, ped + "/current",
                "docs", "cookbook", "rules"):
        _ensure_dir(env, env.path(rel))
    if fresh_run:
        # 3.35 (the 2026-12-03 reload test: a brand-new project got the one-time .run/ catch-up question): the
        # catch-up's marker (mod/pa/hooks/loop.ts RUN_REVIEW_MARKER, CATCH_UP_V) says nothing was due.
        place(env, ".run/mod/run-review.json", text=json.dumps({"asked": "", "v": "3.33"}) + "\n")
    for sub in CURRENT_SUBDIRS:
        _ensure_dir(env, env.path(ped + "/current/" + sub))

    if ped + "/README.md" not in skip:
        place(env, ped + "/README.md", text=_template_text(env, "phase-ends-README.md"))
    if ped + "/TASK_INDEX.md" not in skip:
        place(env, ped + "/TASK_INDEX.md", text=TASK_INDEX)
    if ped + "/RESEARCH_INDEX.md" not in skip:
        place(env, ped + "/RESEARCH_INDEX.md", text=RESEARCH_INDEX)
    if ped + "/LEGACY_INDEX.md" not in skip:
        place(env, ped + "/LEGACY_INDEX.md", text=LEGACY_INDEX)
    place(env, ped + "/current/tasks/INDEX.md",
          text=_template_text(env, "INDEX.tasks.md"))
    place(env, ped + "/current/research/INDEX.md",
          text=_template_text(env, "INDEX.research.md"))
    place(env, ped + "/current/discussions/INDEX.md", text=DISCUSSIONS_INDEX)
    place(env, ".claude/pa.json", text=pa_json_text(env))

    want = gitignore_text(fsutil.read_text(env.path(".gitignore"), ""))
    if want is None:
        env.man.skipped.append(".gitignore")
    else:
        write_changed(env, ".gitignore", want, backup=False)

    done = env.man.since(mark)
    status = "SKIP" if (env.dry_run or not Manifest.changed(done)) else "DONE"
    step("P2", "bootstrap", status, _reason(env, done,
         "%s/current/{%s}, .claude/pa.json, .gitignore"
         % (ped, ",".join(CURRENT_SUBDIRS))))
    _detail(env, done)
    return status


# --------------------------------------------------------------------------- P3

# the skill name in project-owned files (templates/CLAUDE.template.md, rules-seed/P10.md)
SKILL_REFS = (("CLAUDE.md", re.compile(r"(Rules:\s+the\s+`)([a-z0-9-]+)(`\s+skill)")),
              ("rules/P10.md", re.compile(r"(live\s+in\s+the\s+`)([a-z0-9-]+)(`\s+skill)")))


def _rules_section(text):
    """The body of the ``## 11.`` section (to the next heading of its level or EOF), or ``None``."""
    lines = text.splitlines()
    start = level = None
    for i, raw in enumerate(lines):
        m = re.match(r"(#+)\s*11\.\s", raw)
        if m:
            start, level = i, len(m.group(1))
            break
    if start is None:
        return None
    end = len(lines)
    for j in range(start + 1, len(lines)):
        m = re.match(r"(#+)\s", lines[j])
        if m and len(m.group(1)) <= level:
            end = j
            break
    body = lines[start + 1:end]
    while body and not body[0].strip():
        body.pop(0)
    while body and not body[-1].strip():
        body.pop()
    body = "\n".join(body)
    if not body.strip() or body.strip() == NO_PROJECT_RULES:
        return None
    return body


def project_rules(env):
    """Section 11 of the installed skill (else of a legacy PA3 skill), or ``NO_PROJECT_RULES``."""
    for name in [detect_mod.SKILL_NAME] + detect_mod.legacy_skills(env.repo):
        text = fsutil.read_text(env.path(".claude/skills/%s/SKILL.md" % name), None)
        body = _rules_section(text) if text else None
        if body:
            return body
    return NO_PROJECT_RULES


def skill_text(env, rules=None, text=None):
    """``skills/project-architect/SKILL.template.md`` (or template ``text``, a past version)
    with the interpreter and section 11."""
    if text is None:
        src = os.path.join(env.pkg, "skills", "project-architect", "SKILL.template.md")
        with open(src, "r", encoding="utf-8", newline="") as fh:
            text = fh.read()
    if rules is None:
        rules = project_rules(env)
    return _fill(text, {"PY": sm.shell_word(env.py_exe), "PROJECT_RULES": rules})   # 3.33.4: a command's first word


def _pruned_files(env, rel):
    """Repo-relative files at/under ``rel`` to name in ``git add`` once pruned."""
    if env.git_top:
        rc, out = _git(env.repo, "ls-files", "-z", "--", rel)
        return [f for f in out.split("\0") if f] if rc == 0 else []
    full = env.path(rel)
    if os.path.isfile(full):
        return [rel]
    out = []
    for dirpath, _dirs, files in os.walk(full):
        for name in sorted(files):
            out.append(os.path.relpath(os.path.join(dirpath, name), env.repo).replace(os.sep, "/"))
    return out


def _stage_earlier_prunes(env):
    """Deletions an earlier refresh left unstaged: retired agents, vanished skill dirs."""
    if not env.git_top:
        return
    rc, out = _git(env.repo, "ls-files", "--deleted", "-z", "--",
                   ".claude/agents", ".claude/skills")
    if rc != 0:
        return
    for rel in [f for f in out.split("\0") if f]:
        parts = rel.split("/")
        if rel.startswith(".claude/agents/"):
            hit = len(parts) == 3 and parts[2] in RETIRED_AGENTS
        else:
            hit = (len(parts) > 3 and parts[2] != detect_mod.SKILL_NAME
                   and not os.path.isdir(env.path("/".join(parts[:3]))))
        if not hit or rel in env.man.removed:
            continue
        env.man.removed.append(rel)
        if env.dry_run:
            step("P3", "files", "SKIP", "would stage earlier prune of %s" % rel)
        else:
            step("P3", "files", "DONE", "staged earlier prune of %s" % rel)


def rename_skill_refs(env):
    """``--force`` pa3 refresh: the skill named in CLAUDE.md and rules/P10.md follows SKILL_NAME."""
    if not (env.layout == "pa3" and env.force):
        return
    for rel, pat in SKILL_REFS:
        path = env.path(rel)
        if not os.path.isfile(path):
            continue
        text = _read(path).decode("utf-8")
        new = pat.sub(lambda m: m.group(1) + detect_mod.SKILL_NAME + m.group(3), text)
        if new == text:
            continue
        write_changed(env, rel, new, backup=False)
        if env.dry_run:
            step("P3", "files", "SKIP", "would rename the skill in %s" % rel)
        else:
            step("P3", "files", "DONE", "renamed the skill in %s" % rel)


def copy_files(env):
    """P3: agents, skill, commands, tools, templates, rules, cookbook, docs."""
    mark = env.man.mark()
    pkg = env.pkg
    # 3.33.4 (GitHub #23): `{{PY}}` starts a command (`!` lines, allowed-tools rules): one shell word
    fill_py = lambda text: _fill(text, {"PY": sm.shell_word(env.py_exe)})               # noqa: E731
    rules = project_rules(env)              # section 11, read before the legacy prune below
    up = managed.Refresh(env)               # the prior record, loaded once (T8)
    up.rules = rules                        # past skill versions are filled with it (T15)
    env.ladder_preset = _preset(env)        # the model ladder, resolved once (3.10.6 T2)
    env.ladder_override = ladder.own(_raw_pa_json(env).get("ladder"), env.ladder_preset)
    _pa_json_preset(env)                    # 3.24 T12e: pa.json agrees with the rendered agents

    pairs = copy_agents(env, up)
    # 3.24 T5: retired agents are pruned with every other file no longer shipped (up.prune below),
    # so an edited one is staged; was removed here unconditionally
    # prune a PA3 skill a previous install placed under an older name (found by description)
    for stale in detect_mod.legacy_skills(env.repo):
        env.man.removed.extend(_pruned_files(env, ".claude/skills/" + stale))
        if env.dry_run:
            step("P3", "files", "SKIP", "would remove legacy PA3 skill %s" % stale)
            continue
        shutil.rmtree(env.path(os.path.join(".claude", "skills", stale)))
        step("P3", "files", "DONE", "removed legacy PA3 skill %s" % stale)
    _stage_earlier_prunes(env)
    skill = ".claude/skills/project-architect/SKILL.md"
    pairs.append((skill, place(env, skill, text=skill_text(env, rules), upgrade=up)))
    planning = os.path.join(pkg, "skills", "pa-planning", "SKILL.template.md")   # 3.23 T2; was mod on only
    with open(planning, "r", encoding="utf-8", newline="") as fh:
        ptext = fill_py(fh.read())
    prel = ".claude/skills/pa-planning/SKILL.md"
    pairs.append((prel, place(env, prel, text=ptext, upgrade=up)))
    external = os.path.join(pkg, "skills", "pa-external-agents", "SKILL.template.md")   # 3.3 T9: external coders
    with open(external, "r", encoding="utf-8", newline="") as fh:
        etext = fill_py(fh.read())
    erel = ".claude/skills/pa-external-agents/SKILL.md"
    pairs.append((erel, place(env, erel, text=etext, upgrade=up)))
    pairs += copy_dir(env, os.path.join(pkg, "commands"), ".claude/commands",
                      transform=fill_py, only=".md", upgrade=up)
    pairs += copy_dir(env, os.path.join(pkg, "tools"), "tools", recurse=True, upgrade=up)
    pairs += copy_dir(env, os.path.join(pkg, "templates"), "templates", upgrade=up)

    if env.layout != "pa3":
        migration = env.layout in detect_mod.MIGRATION
        if not migration:
            # fresh install: seed rules from the packaged rules-seed directory
            seed = os.path.join(pkg, "rules-seed")
            for name in sorted(os.listdir(seed)):
                if not name.endswith(".md"):
                    continue
                rel = "rules/INDEX.md" if name == "INDEX.seed.md" else "rules/" + name
                place(env, rel, src=os.path.join(seed, name))
        place(env, "cookbook/INDEX.md", text=_template_text(env, "INDEX.cookbook.md"))
    if env.layout not in detect_mod.MIGRATION:
        # the methodology is a packaged file: fresh installs and pa3 upgrades refresh it
        # (a migration places it after its mapping rows retire the 2.0 one); 3.11 T25: a
        # managed file, so an untouched old copy updates and an edited one is kept or replaced
        master = os.path.join(pkg, "project-architect-3.0.md")
        if not os.path.isfile(master):
            step("P3", "files", "FAIL", "package incomplete: project-architect-3.0.md missing")
            return "FAIL"
        pairs.append((managed.DOC, place(env, managed.DOC, src=master, upgrade=up)))
    rename_skill_refs(env)
    # 3.24 T5: the general prune: recorded files the package no longer ships, and the retired agents
    up.prune([rel for rel, _r in pairs], [".claude/agents/" + a for a in RETIRED_AGENTS] + list(RETIRED_GEN3),
             never_keep=RETIRED_GEN3)          # T5c: an edited Gen 3 file goes too, its copy kept
    if not env.dry_run:
        up.apply()                     # UPGRADE.md `| resolve:` verdicts, before record (T20)
        managed.record(env, pairs, up)  # .claude/pa3-managed.json: the five groups and the doc (T25)
        up.stage()                      # .claude/pa3-upgrade/: conflicts kept, upstream staged (T8)
    if env.layout == "pa3":
        up.report(pairs)                # one class line per changed managed file, then counts (T10)
        env.restart = getattr(env, "restart", False) or up.restart       # 3.24 T5: close prints it

    done = env.man.since(mark)
    status = "SKIP" if (env.dry_run or not Manifest.changed(done)) else "DONE"
    what = ("agents, project-architect skill, commands, tools/, templates/, docs/project-architect.md"
            if env.layout == "pa3" else
            "agents, project-architect skill, commands, tools/, templates/, rules/, "
            "cookbook/")
    step("P3", "files", status, _reason(env, done, what))
    _detail(env, done)
    return status


# --------------------------------------------------------------------------- P7

CLAUDE_PED = ("phase-ends/current/PHASE_PLAN.md", "phase-ends/*/logs/")     # 3.32 B3: CLAUDE.md's phase_ends_dir paths


def _ped(env):
    """The project's ``phase_ends_dir``: pa.json's, else the migration's, else the default."""
    return _raw_pa_json(env).get("phase_ends_dir") or getattr(env, "phase_ends_dir", "phase-ends")


def _claude_ped(env, text):
    """``text`` with CLAUDE.md's ``phase-ends`` paths naming the project's ``phase_ends_dir`` (3.32 B3)."""
    ped = _ped(env)
    for path in CLAUDE_PED:
        text = text.replace("`%s`" % path, "`%s`" % path.replace("phase-ends", ped, 1))
    return text


def _tagline(env):
    """The project's one line: ``--tagline``, else the constitution's, else ``""``, never the prompt (3.32 B3)."""
    if env.tagline and env.tagline != DEFAULT_TAGLINE:
        return env.tagline
    from . import howwework
    return howwework._tagline_from_constitution(fsutil.read_text(env.path("PROJECT_CONTEXT.md"), "") or "")


def _no_placeholder(text, tagline):
    """``text`` with the prompt line filled, or gone when the project has no line."""
    line = DEFAULT_TAGLINE + "\n"
    return text.replace(line, tagline + "\n" if tagline else "", 1)


def claude_md_text(env):
    return _claude_ped(env, _no_placeholder(_fill(_template_text(env, "CLAUDE.template.md"), {
        "PROJECT_NAME": env.name,
        "PROJECT_TAGLINE": DEFAULT_TAGLINE,
        "FAILSAFE_1": FAILSAFES[0],
        "FAILSAFE_2": FAILSAFES[1],
    }), _tagline(env)))


_INTERVIEW_PROMPTS = (
    ("name", "Developer name"),
    ("experience", "Experience level (e.g. advanced, intermediate)"),
    ("domain", "Primary domain"),
    ("autonomy", "Autonomy posture"),
    ("notify", "Notification channel (e.g. toast, discord)"),
    ("tier", "Plan tier (max20, max5 or pro)"),
)

_TIERS = ("max20", "max5", "pro")

def _interview_default(field, env):
    """The ``tools/card.py interview --defaults`` default for one field (T3.c1)."""
    if field == "name":
        rc, out = _git(env.repo, "config", "user.name")
        return out.strip() if rc == 0 and out.strip() else ""
    if field == "domain":
        return os.path.basename(os.path.abspath(env.repo))
    if field == "experience":
        return "advanced"
    if field == "autonomy":
        return "full inside an approved plan; stop only at the two gates"
    if field == "notify":
        return "toast"
    if field == "tier":
        return "max5"
    return ""


def _interview(env):
    """One ``input()`` prompt per field, TTY only; ``None`` when skipped.

    Skipped entirely on ``--yes`` or a non-TTY stdin (``sys.stdin.isatty()``):
    :func:`how_we_work_text` then writes the defaults (T10, 3.11).

    The answers are cached on ``env`` (``_interview_answers``) so one interview
    feeds both :func:`how_we_work_text` and :func:`pa_json_text`, whichever runs first.
    """
    if hasattr(env, "_interview_answers"):
        return env._interview_answers
    answers = None
    if not env.yes and sys.stdin.isatty():
        answers = {}
        for field, prompt_text in _INTERVIEW_PROMPTS:
            default = _interview_default(field, env)
            try:
                answer = input("%s [%s]: " % (prompt_text, default))
            except (EOFError, KeyboardInterrupt):
                answer = ""
            answers[field] = answer.strip() or default
        if answers.get("tier") not in _TIERS:
            answers["tier"] = _interview_default("tier", env)
    env._interview_answers = answers
    return answers


def how_we_work_text(env):
    """Delegates to ``howwework.write()`` (T3.c1): environment fills, the
    constitution's tagline and paths when ``PROJECT_CONTEXT.md`` is present,
    and a TTY interview for the ``## Developer`` fields.

    ``write()`` turns every placeholder it cannot fill into a TODO comment
    (T3.c1). When the interview is skipped (``--yes``, the ``!`` line, no terminal)
    the card takes the interview's defaults (T10, 3.11: was T3.c2's put-back of the
    ``{{DEVELOPER_*}}`` placeholders for the first planner session, which no agent
    filled, so ``tools/card.py check`` failed and the first archive refused).
    """
    from . import howwework
    constitution = fsutil.read_text(env.path("PROJECT_CONTEXT.md"), "") or None
    interview = _interview(env)
    if interview is None:
        interview = {field: _interview_default(field, env) for field, _p in _INTERVIEW_PROMPTS}
    text = howwework.write(env, {}, interview=interview, constitution=constitution)
    fixed = text

    # write()'s own PROJECT_TAGLINE fill is always present in its fill map (even
    # empty), so its setdefault() for the constitution's tagline never fires;
    # apply it here when the CLI never asked the developer for a real one.
    if constitution and env.tagline == DEFAULT_TAGLINE:
        found_tagline = howwework._tagline_from_constitution(constitution)
        if found_tagline:
            fixed = fixed.replace(DEFAULT_TAGLINE, found_tagline, 1)

    # write() already placed ``text`` via ``place()``; a second ``place()`` call
    # here would see the file it just created and treat it as developer-edited
    # (left alone). Rewrite the bytes directly instead (T3.c2).
    if fixed != text and not env.dry_run:
        fsutil.atomic_write_text(env.path("HOW_WE_WORK.md"), fixed)
    return fixed


def retire_claude_md(env):
    """Move a pre-PA3 ``CLAUDE.md`` to ``docs/retired/`` (``git mv`` when tracked)."""
    src = env.path("CLAUDE.md")
    if not os.path.isfile(src):
        return None
    first = fsutil.read_text(src, "").split("\n", 1)[0]
    if CLAUDE_MARKER in first:
        return None
    if env.dry_run:
        env.man.retired.append(("CLAUDE.md", RETIRED_CLAUDE))
        return RETIRED_CLAUDE

    _ensure_dir(env, os.path.dirname(env.path(RETIRED_CLAUDE)))
    dst = env.path(RETIRED_CLAUDE)
    if os.path.exists(dst):
        stamp = time.strftime("%Y%m%d-%H%M%S")
        rel = RETIRED_CLAUDE.replace(".md", "-%s.md" % stamp)
    else:
        rel = RETIRED_CLAUDE
    moved = False
    if env.git_top and git_tracked(env.repo, "CLAUDE.md"):
        rc, _out = _git_retry(env.repo, "mv", "CLAUDE.md", rel)
        moved = rc == 0
    if not moved:
        os.replace(src, env.path(rel))
    env.man.retired.append(("CLAUDE.md", rel))
    return rel


# 3.12 T1: the pa-session's shipped pin moved Sonnet 5 -> Sonnet 5.5; an untouched old default migrates
_OLD_MODEL, _NEW_MODEL = "claude-sonnet-5[1m]", "claude-sonnet-5-5[1m]"
_OLD_KEY, _NEW_KEY = "claude-sonnet-5", "claude-sonnet-5-5"
_OLD_EFFORT = {"effortLevel": "medium"}


# 3.24 T5 (decision 4): every pin PA3 shipped (the snippet's history), PA3's to remove
SHIPPED_PINS = {"agent": ("pa-session",), "model": (_OLD_MODEL, _NEW_MODEL)}
SHIPPED_EFFORT_KEYS = (_OLD_KEY, _NEW_KEY, "claude-fable-5-1")


def migrate_model_defaults(settings, keep=None):
    """Remove the pins PA3 shipped from ``settings`` (in place; 3.24 T5, decision 4): ``agent``
    pa-session, ``model`` Sonnet 5 / 5.5 [1m], ``modelSettings`` entries equal to the shipped
    ``{effortLevel: medium}`` (an emptied ``modelSettings`` goes). Was (3.12 T1): swap Sonnet 5
    for Sonnet 5.5. 3.27 T11: a ``model`` equal to ``keep`` (this tier's partner pin) stays.

    Any other value is the developer's and is kept. Returns ``[(key, old, new), ...]`` in the
    merge report's ``changed`` shape."""
    changed = []
    for key, values in sorted(SHIPPED_PINS.items()):
        if settings.get(key) in values and not (key == "model" and settings[key] == keep):
            changed.append((key, settings.pop(key), "<removed>"))
    ms = settings.get("modelSettings")
    if isinstance(ms, dict):
        for key in SHIPPED_EFFORT_KEYS:
            if ms.get(key) == _OLD_EFFORT:
                del ms[key]
                changed.append(("modelSettings." + key, dict(_OLD_EFFORT), "<removed>"))
        if not ms and changed:
            del settings["modelSettings"]
    return changed


def foreign_pins(settings, rel):
    """3.24 T5: one line per ``agent``/``model``/``modelSettings`` value in ``settings`` that PA3
    did not ship: the developer's, kept and reported."""
    out = []
    for key in ("agent", "model"):
        if key in settings and settings[key] not in SHIPPED_PINS[key] + _MOD_PIN_VALUES.get(key, ()):
            out.append("%s %s: %s (yours, kept)" % (rel, key, json.dumps(settings[key])))
    ms = settings.get("modelSettings")
    if isinstance(ms, dict) and ms:
        out.append("%s modelSettings: %s (yours, kept)" % (rel, ", ".join(sorted(ms))))
    return out


# 3.22 T2d: defaults a pa3 upgrade adds when absent; a value the project has is kept
# 3.32.22 (GitHub #17): disableAgentView, no PA3 session moves to the background
PA3_ADD_DEFAULTS = (("promptSuggestionEnabled", False), ("idleCompaction", False),
                    ("disableAgentView", True))


def add_pa3_defaults(settings):
    """Add each :data:`PA3_ADD_DEFAULTS` key absent from ``settings`` (in place).

    Returns ``[(key, None, value), ...]`` in the merge report's ``changed`` shape."""
    added = []
    for key, value in PA3_ADD_DEFAULTS:
        if key not in settings:
            settings[key] = value
            added.append((key, None, value))
    return added


_DEAD_TOOLS_RULE = re.compile(r"^Bash\((.+ tools/\*):\*\)$")   # 3.24 T12h: old PA's tools/*:*


def fix_dead_tool_rules(settings):
    """3.24 T12h: turn each old PA ``Bash(<x> tools/*:*)`` in ``permissions.allow`` (a ``*`` before
    ``:*`` is literal to Claude Code, so it matches nothing) into ``Bash(<x> tools/*)`` in place, in
    order; dropped when that twin is already there. Every other entry is the user's and stays.
    Returns ``[(key, old, new), ...]`` in the merge report's ``changed`` shape."""
    perms = settings.get("permissions")
    allow = perms.get("allow") if isinstance(perms, dict) else None
    if not isinstance(allow, list):
        return []
    out, changed = [], []
    for rule in allow:
        m = _DEAD_TOOLS_RULE.match(rule) if isinstance(rule, str) else None
        if not m:
            out.append(rule)
            continue
        twin = "Bash(%s)" % m.group(1)
        if twin in allow or twin in out:
            changed.append(("permissions.allow", rule, "<removed>"))
        else:
            out.append(twin)
            changed.append(("permissions.allow", rule, twin))
    if changed:
        perms["allow"] = out
    return changed


def migrate_pa3_settings(env):
    """P7 on a pa3 upgrade: remove the shipped pins from ``.claude/settings.json``, fix old PA's
    dead ``tools/*:*`` allow rules (3.24 T12h) and add :data:`PA3_ADD_DEFAULTS`,
    :data:`MOD_PINS` and :data:`MOD_ADD` when absent (3.24 T5)."""
    rel = ".claude/settings.json"
    path = env.path(rel)
    current = fsutil.read_json(path, None) if os.path.isfile(path) else None
    if not isinstance(current, dict):
        return []
    migrated = json.loads(json.dumps(current))
    pins = mod_pins(_tier(env))                                  # 3.27 T11: the tier's pins
    moved = (migrate_model_defaults(migrated, dict(pins)["model"]) + fix_dead_tool_rules(migrated)
             + add_pa3_defaults(migrated) + retier_mod_pins(migrated, pins))
    for key, value in pins + MOD_ADD:                            # 3.23 T13d.c8; was mod on only
        if key not in migrated:                                  # 3.24 T5: and MOD_ADD
            migrated[key] = value
            moved.append((key, None, value))
    if any(k.split(".")[0] in ("agent", "model", "modelSettings", "effortLevel")
           for k, _o, _n in moved):
        env.restart = True                                       # 3.24 T5: a pin changed
    if not moved:
        env.man.skipped.append(rel)
        return []
    text = sm.render(migrated)
    try:
        json.loads(text)
    except ValueError as exc:                                    # pragma: no cover
        raise sm.MergeError("migrated settings do not parse: %s" % exc)
    write_changed(env, rel, text)
    _note_model_switch(env, current.get("model"), migrated.get("model"))
    return moved


MOD_ADD = (("showThinkingSummaries", True), ("precomputeCompactionEnabled", False),
           ("autoContinueAtUsageLimit", True))                  # 3.23 T2
# 3.23 T13d.c8: the partner's (pa-claude, model: inherit) starting model and effort; added only
# where absent; /model and /effort in a session still change it for that session
# 3.37.0 (developer 2026-12-22, the 3.37 benches): 5.6; an earlier version's own pin (PAST_PINS) moves with the update
MOD_PINS = (("model", "claude-opus-5-6[1m]"), ("effortLevel", "medium"))
PAST_PINS = {"model": ("claude-opus-5-5[1m]", "claude-sonnet-5-5[1m]")}
# 3.27 T11 (developer 2026-10-13, the 3.27 benches): Pro's partner starts on Sonnet at medium;
# every other tier takes MOD_PINS
TIER_MOD_PINS = {"pro": (("model", "claude-sonnet-5-6[1m]"), ("effortLevel", "medium"))}
_MOD_PIN_VALUES = {k: tuple(sorted({dict(p)[k] for p in (MOD_PINS,) + tuple(TIER_MOD_PINS.values())}
                                    | set(PAST_PINS.get(k, ()))))
                   for k, _v in MOD_PINS}                        # every tier's shipped value per key


def mod_pins(tier):
    """3.27 T11: the partner's shipped pins for ``tier``."""
    return TIER_MOD_PINS.get(tier, MOD_PINS)


def _tier(env):
    """The run's ladder tier: resolved at P3, else now."""
    return getattr(env, "ladder_preset", None) or _preset(env)


def retier_mod_pins(settings, pins):
    """3.27 T11: a pin exactly another tier's shipped value (3.37.0: or an earlier version's) takes ``pins``' value (in place); any other
    value is the developer's and stays. Returns ``[(key, old, new), ...]``."""
    changed = []
    for key, value in pins:
        if settings.get(key) != value and settings.get(key) in _MOD_PIN_VALUES.get(key, ()):
            changed.append((key, settings[key], value))
            settings[key] = value
    return changed


def mod_snippet(snippet, pins=MOD_PINS):
    """3.22: the project snippet with ``pins`` (Claude's starting model and effort; 3.27 T11: the
    tier's, :data:`MOD_PINS` by default) and :data:`MOD_ADD` added; every other key as shipped.
    3.24 T3.1: the only form; the strip of the shipped pa-session ``agent``/``model``/``modelSettings``
    pins (MOD_DROP) left with them."""
    out = dict(snippet)
    out.update(pins)
    out.update(MOD_ADD)
    return out


def merge_project_settings(env):
    """Merge ``settings/project.snippet.json`` into ``.claude/settings.json``."""
    rel = ".claude/settings.json"
    path = env.path(rel)
    # empty or 1-byte file counts as absent (P7 writes it fresh)
    if os.path.isfile(path) and os.path.getsize(path) <= 1:
        current = {}
    else:
        current = fsutil.read_json(path, {}) or {}
    snippet = sm.fill(sm.load_snippet(name="project"), env.py_exe, env.pa3_dir)
    pins = mod_pins(_tier(env))                                  # 3.27 T11: the tier's pins
    snippet = mod_snippet(snippet, pins)
    migrated = json.loads(json.dumps(current))
    moved = migrate_model_defaults(migrated, dict(pins)["model"]) + retier_mod_pins(migrated, pins)
    merged, report = sm.merge(migrated, snippet, scope="project")
    report["changed"][:0] = moved
    if merged == current:
        env.man.skipped.append(rel)
        return "same", report, None
    result, backup = write_changed(env, rel, sm.render(merged))
    return result, report, backup


MODEL_SWITCH = ".run/mod/model-switch.json"      # read by the mod (loop.ts MODEL_SWITCH)


def _note_model_switch(env, old, new):
    """3.37.1 (developer 2026-12-22: "force run the model command on an update such as this"): PA3's own earlier starting
    model moved: an open session, and one resumed later, keeps the old one, so the mod runs ``/model`` once."""
    if env.dry_run or old not in PAST_PINS["model"] or not new or new == old:
        return
    path = env.path(MODEL_SWITCH)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fsutil.atomic_write_text(path, json.dumps({"from": old, "to": new}) + "\n")


def _absent(env, rel, make):
    """Write ``rel`` from ``make(env)`` only when it does not exist (developer-owned)."""
    if os.path.isfile(env.path(rel)):
        env.man.skipped.append(rel)
        return "same"
    return place(env, rel, text=make(env))


def _report_pins(env):
    """3.24 T5: the developer's own pins, one line each, never touched: ``agent``/``model``/
    ``modelSettings`` PA3 did not ship in ``.claude/settings.json``, any ``agent``/``model`` in
    ``.claude/settings.local.json``."""
    st = fsutil.read_json(env.path(".claude/settings.json"), {}) or {}
    for line in foreign_pins(st if isinstance(st, dict) else {}, ".claude/settings.json"):
        note("pin: %s" % line)
    local = fsutil.read_json(env.path(".claude/settings.local.json"), {}) or {}
    for key in ("agent", "model"):
        if isinstance(local, dict) and key in local:
            note("pin: .claude/settings.local.json %s: %s (yours, kept)" % (key, json.dumps(local[key])))


# 3.24 T5: the Gen 3 template's Roles line and memory clause, as every past CLAUDE.template.md shipped
# them (git history of templates/CLAUDE.template.md); a project line equal to one takes the current one
_PAST_ROLES = (
    "Roles: planner · router · expert · coder · retriever · critic. "
    "Rules: the `house-rules` skill.",
    "Roles: planner · router · expert · coder · retriever · critic. "
    "Rules: the `project-architect` skill.",
    "Roles: Claude (the partner) · expert · coder · retriever; under `mod: off` also "
    "planner · router · critic. Rules: the `project-architect` skill.",
)
_PAST_MEMORY = (
    "Every agent, always: never push; no AI trailers; never write memories; never `/compact`, "
    "`/model`, `/effort`;",
    "Every agent, always: never push; no AI trailers; never write memories (under `mod: on`, Claude "
    "keeps the project\nmemory); never `/compact`, `/model`, `/effort`;",
    "Every agent, always: never push; no AI trailers; never write memories (Claude keeps the project's memory);"
    "\nnever `/compact`, `/model`, `/effort`;",
)
_MEMORY_RE = re.compile(r"^Every agent, always:.*?`/effort`;$", re.M | re.S)


def _swap_block(text, old, new):
    """``text`` with the whole-line block ``old`` replaced once by ``new``, else ``text``."""
    pos = ("\n" + text + "\n").find("\n" + old + "\n")
    return text if pos < 0 else text[:pos] + new + text[pos + len(old):]


def _raw_text(env, rel):
    """``<repo>/<rel>`` as written (CRLF kept), else ``""``."""
    path = env.path(rel)
    return _read(path).decode("utf-8", "replace") if os.path.isfile(path) else ""


def _curate(env):
    """The package's ``tools/curate.py``, loaded in-process once per run (3.33 C1: its ``refresh_text``)."""
    if getattr(env, "_curate_mod", None) is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("_pa3_curate", os.path.join(env.pkg, "tools", "curate.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        env._curate_mod = mod
    return env._curate_mod


def _pa3_refresh(env, tmpl_name, text, tmpl=None, skip=()):
    """3.33 C1: ``curate.py``'s refresh of ``text``: each block equal to a past template block (the package's
    ``templates/HISTORY.json``, after the project's fills) takes the current one, anywhere in the file.
    -> ``(new_text, refreshed_lines, missing)``: ``missing`` the current template lines the file still lacks."""
    hist = fsutil.read_json(_template(env, "HISTORY.json"), {})
    pairs = hist.get(tmpl_name, []) if isinstance(hist, dict) else []
    got = _curate(env).refresh_text(text, tmpl if tmpl is not None else _template_text(env, tmpl_name),
                                    pairs, None, skip)
    n = sum(1 for _at, old, _new in got["replaced"] for ln in old if ln.strip())
    return got["text"], n, got["missing"]


def refresh_claude_md(env, merge=None):
    """3.24 T5: CLAUDE.md's Roles line and "Every agent, always" memory clause take the current
    template's where they equal a past shipped one byte for byte; any other is left for the curator
    (``curate.py claude-md --refresh``). 3.33 C1: then the general refresh (:func:`_pa3_refresh`, the
    template with the project's ``phase_ends_dir``); the template lines still missing go to
    ``merge["claude_md"]``, but not the "Older documents" block while the file has no pointer
    (:func:`claude_md_pointer` adds it whole with the docs index).
    Returns the note lines."""
    rel = "CLAUDE.md"
    raw = _raw_text(env, rel)                     # 3.33 C1: as written, so a CRLF file stays CRLF
    tmpl = _claude_ped(env, _template_text(env, "CLAUDE.template.md").replace("\r\n", "\n"))
    roles = [ln for ln in tmpl.split("\n") if ln.startswith("Roles:")]
    mem = _MEMORY_RE.search(tmpl)
    if not raw:
        return []
    crlf = "\r\n" in raw
    text = new = raw.replace("\r\n", "\n")
    out = []
    for what, past, cur in (("Roles line", _PAST_ROLES, roles[0] if roles else None),
                            ("memory clause", _PAST_MEMORY, mem.group(0) if mem else None)):
        if cur is None:
            continue
        for old in past:
            got = _swap_block(new, old, cur)
            if got != new:
                new = got
                out.append("~ CLAUDE.md %s: the 3.2 template's" % what)
                break
        else:
            have = ([ln for ln in new.split("\n") if ln.startswith("Roles:")] if what == "Roles line"
                    else [m.group(0) for m in _MEMORY_RE.finditer(new)])
            if have and cur not in have:
                out.append("CLAUDE.md %s: yours, left for the curator (curate.py claude-md --refresh)"
                           % what)
    older = _OLDER_DOCS_RE.search(tmpl)               # the pointer's block: it adds it with the docs index
    skip = older.group(0).split("\n") if older and DOCS_INDEX_REL not in new else ()
    new, n, missing = _pa3_refresh(env, "CLAUDE.template.md", new, tmpl, skip)
    if n:
        out.append("~ CLAUDE.md: %d PA3 lines refreshed" % n)
    if merge is not None:
        merge["claude_md"] = missing
    if new != text:
        write_changed(env, rel, new.replace("\n", "\r\n") if crlf else new, backup=False)
    return out


CARD_MERGE_REL = ".run/mod/card-merge.json"       # 3.33 C1: the mod reads it after the restart


def refresh_card(env, merge=None):
    """3.33 C1, at every update: HOW_WE_WORK.md's PA3 lines take the current template's (:func:`_pa3_refresh`:
    any block equal to a past template block, anywhere on the card; Rhythm goes). Never refused for the cap:
    only PA3 lines change. The template lines still missing go to ``merge["card"]``. Returns the note lines."""
    rel = "HOW_WE_WORK.md"
    raw = _raw_text(env, rel)
    if not raw:
        return []
    new, n, missing = _pa3_refresh(env, "HOW_WE_WORK.template.md", raw)
    if merge is not None:
        merge["card"] = missing
    if new == raw:
        return []
    write_changed(env, rel, new, backup=False)
    return ["~ HOW_WE_WORK.md: %d PA3 lines refreshed" % n]


def card_merge(env, merge):
    """3.33 C1: the PA3 lines the refresh could not place (the project edited them), for Claude to merge with
    judgment after the restart: :data:`CARD_MERGE_REL` ``{version, card, claude_md, at}`` when there are any, a
    stale one deleted when there are none. A dry run writes nothing. Returns the note lines."""
    card, claude = merge.get("card") or [], merge.get("claude_md") or []
    out = ["%s: %d PA3 lines for Claude to merge after the restart" % (rel, len(got))
           for rel, got in (("HOW_WE_WORK.md", card), ("CLAUDE.md", claude)) if got]
    if env.dry_run:
        return out
    path = env.path(CARD_MERGE_REL)
    if card or claude:
        fsutil.atomic_write_json(path, {"version": PA_VERSION, "card": card, "claude_md": claude,
                                        "at": time.time()})
    elif os.path.isfile(path):
        os.remove(path)
    return out


def refresh_pa3_lines(env):
    """3.33 C1: P7's update refresh of the project's own files: CLAUDE.md (:func:`refresh_claude_md`), the card
    (:func:`refresh_card`) and :func:`card_merge`. A refresh that fails is a warning: the install goes on and a
    card-merge file stays as it was. Returns the note lines."""
    out, merge = [], {}
    try:
        out += refresh_claude_md(env, merge)
        out += refresh_card(env, merge)
        out += card_merge(env, merge)
    except Exception as exc:                        # a broken curate.py must not fail the update
        why = "card and CLAUDE.md refresh stopped: %s: %s" % (type(exc).__name__, exc)
        env.warnings.append(why)
        out.append("warn: %s" % why)
    return out


SEED_REFRESH = ("P3", "P5", "P8", "P10", "H8", "P4", "H7", "X4", "M1")  # 3.24 T5: the seed rules 3.2 rewrote; 3.25 T7b: + P4, H7, X4, M1
SEED_RETIRED = ("P7",)      # 3.25 T7b: seed rules the package no longer ships


def refresh_seed_rules(env):
    """3.24 T5: ``rules/<id>.md`` for :data:`SEED_REFRESH` takes the current ``rules-seed/<id>.md``
    when it equals a past version (:mod:`seed_history`); any other copy is left for the curator
    (``curate.py rules --reseed``). Seed rules stay out of the managed record. 3.25 T7b: a
    :data:`SEED_RETIRED` copy equal to a past version is removed with its ``rules/INDEX.md`` line;
    an edited one is kept and reported. Returns note lines."""
    from . import seed_history
    out = []
    for rid in SEED_RETIRED:
        rel = "rules/%s.md" % rid
        if not os.path.isfile(env.path(rel)):
            continue
        if managed.sha(_read(env.path(rel))) not in seed_history.past(rid, env.pkg):
            out.append("%s: yours, kept (no longer a seed rule)" % rel)
            continue
        if not env.dry_run:
            os.remove(env.path(rel))
            idx = env.path("rules/INDEX.md")
            if os.path.isfile(idx):
                raw = _read(idx).decode("utf-8")
                keep = [ln for ln in raw.splitlines(True) if not ln.startswith(rid + " |")]
                if len(keep) != len(raw.splitlines(True)):
                    write_changed(env, "rules/INDEX.md", "".join(keep), backup=False)
        env.man.removed.append(rel)
        out.append("~ %s: removed (no longer a seed rule)" % rel)
    for rid in SEED_REFRESH:
        rel, src = "rules/%s.md" % rid, os.path.join(env.pkg, "rules-seed", rid + ".md")
        if not (os.path.isfile(env.path(rel)) and os.path.isfile(src)):
            continue
        cur, new = _read(env.path(rel)), _read(src)
        if managed.sha(cur) == managed.sha(new):
            continue
        if managed.sha(cur) in seed_history.past(rid, env.pkg):
            write_changed(env, rel, new.decode("utf-8"), backup=False)
            out.append("~ %s: the 3.2 seed text" % rel)
        else:
            out.append("%s: yours, left for the curator (curate.py rules --reseed)" % rel)
    return out


def claude_and_settings(env):
    """P7: CLAUDE.md (+ retire), project settings, HOW_WE_WORK.md."""
    if env.layout == "pa3":
        # 3.12 T1: CLAUDE.md, HOW_WE_WORK.md and every other setting stay; old model defaults migrate
        # 3.22 T2d: and PA3_ADD_DEFAULTS are added when absent
        # 3.24 T5: the shipped pins go; CLAUDE.md's Gen 3 lines and past seed rules take the 3.2 text
        # 3.33 C1: and the card's and CLAUDE.md's PA3 lines at every update; the rest go to Claude to merge
        mark = env.man.mark()
        moved = migrate_pa3_settings(env)
        lines = refresh_pa3_lines(env) + refresh_seed_rules(env)
        if not moved and not [ln for ln in lines if ln.startswith("~")]:
            step("P7", "claude + settings", "SKIP",
                 "pa3 upgrade: CLAUDE.md, settings.json, HOW_WE_WORK.md left alone")
            for line in lines:
                note(line)
            _report_pins(env)
            return "SKIP"
        done = env.man.since(mark)
        status = "SKIP" if (env.dry_run or not Manifest.changed(done)) else "DONE"
        step("P7", "claude + settings", status,
             _reason(env, done, ".claude/settings.json, CLAUDE.md, HOW_WE_WORK.md, rules/ (PA3 refresh)"))
        for key, old, new in moved:
            note("~ settings  %s: %s -> %s"
                 % (key, json.dumps(old, default=str), json.dumps(new, default=str)))
        for line in lines:
            note(line)
        _report_pins(env)
        return status
    mark = env.man.mark()

    retired = retire_claude_md(env)
    _absent(env, "CLAUDE.md", claude_md_text)

    _settings, report, backup = merge_project_settings(env)

    # memory stub moved to P6 (memory_sort.link)

    _absent(env, "HOW_WE_WORK.md", how_we_work_text)

    done = env.man.since(mark)
    status = "SKIP" if (env.dry_run or not Manifest.changed(done)) else "DONE"
    step("P7", "claude + settings", status,
         _reason(env, done, "CLAUDE.md, .claude/settings.json, HOW_WE_WORK.md"))
    if retired:
        note("retired     CLAUDE.md -> %s" % retired)
    for key in report["added"]:
        note("+ settings  %s" % key)
    for key, old, new in report["changed"]:
        note("~ settings  %s: %s -> %s"
             % (key, json.dumps(old, default=str), json.dumps(new, default=str)))
    for text in report["notes"]:
        note("note: %s" % text)
    if backup:
        note("backup      %s" % sm.abs_fwd(backup))
    _detail(env, done)
    return status


# --------------------------------------------------------------------------- P9

def _import_ledger_slices(env):
    """P9: import ``<repo>/.claude-state/ledger/*.jsonl.gz`` into the local ledger
    (T8.c2).  The ledger is per-machine, not per-project: any failure here is a
    note, never a reason to fail the install."""
    files = sorted(glob.glob(env.path(".claude-state/ledger/*.jsonl.gz")))
    if not files:
        step("P9", "ledger slices", "SKIP", "no slices")
        return "SKIP"
    if env.dry_run:
        note("would import %d slice(s)" % len(files))
        step("P9", "ledger slices", "SKIP", "dry-run")
        return "SKIP"
    try:
        from .. import ledger_cli, config
        conn = ledger_cli.open_db()
        try:
            res = ledger_cli.import_slices(conn, env.repo, config.load())
        finally:
            conn.close()
    except Exception as exc:                                     # noqa: BLE001
        note("note: ledger import skipped: %s: %s" % (type(exc).__name__, exc))
        step("P9", "ledger slices", "SKIP", "ledger import failed")
        return "SKIP"

    total = sum(sum(info["inserted"].values()) for info in res.values())
    if not total:
        step("P9", "ledger slices", "SKIP", "nothing new")
        return "SKIP"
    parts = []
    for path in sorted(res):
        ins = res[path]["inserted"]
        n = sum(ins.values())
        if n:
            detail = ", ".join("%s %d" % (t, c) for t, c in sorted(ins.items()) if c)
            parts.append("%s: %s" % (os.path.basename(path), detail))
    step("P9", "ledger slices", "DONE", "; ".join(parts))
    return "DONE"


# --------------------------------------------------------------------------- P10

def commit(env):
    """P10: ``git add`` the manifest by explicit path, one commit, no trailer."""
    paths_rel = env.man.commit_paths
    if not paths_rel:
        return "SKIP", "nothing to commit"
    if env.dry_run:
        return "SKIP", "dry-run: would commit %d path(s) as %r" % (len(paths_rel), COMMIT_MSG)
    if env.no_commit:
        return "SKIP", "--no-commit: %d path(s) left unstaged" % len(paths_rel)
    if not env.git_top:
        return "SKIP", "not a git repository: nothing committed"

    failed = []
    for i in range(0, len(paths_rel), 60):
        chunk = paths_rel[i:i + 60]
        rc, _out = _git_retry(env.repo, "add", "--", *chunk)
        if rc != 0:
            for rel in chunk:
                if _git_retry(env.repo, "add", "--", rel)[0] != 0:
                    failed.append(rel)
    # 3.36.7: an update may install while a task runs, so the commit takes this install's own paths only: what an agent
    # at work has staged stays staged, out of PA3's commit
    rc, out = _git(env.repo, "diff", "--cached", "--name-only", "--relative", "--no-renames", "-z")
    mine = set(p.replace("\\", "/") for p in paths_rel)
    staged = [n for n in out.split("\0") if n and n in mine] if rc == 0 else []
    if not staged:
        return "SKIP", "nothing staged (already committed?)"
    rc, out = _commit_only(env.repo, COMMIT_MSG, staged)
    if rc != 0:
        last = (out.strip().splitlines() or ["git commit failed"])[-1]
        return "FAIL", "git commit refused: %s" % last.strip()
    _rc, head = _git(env.repo, "log", "-1", "--format=%h %s")
    if failed:
        note("warn: not staged (ignored by .gitignore?): %s" % ", ".join(failed[:6]))
    return "DONE", head.strip() or COMMIT_MSG


def close(env):
    """P10: the manifest, the commit and the relaunch line."""
    # 3.32.15: pa.json names the version that refreshed the project. 3.35: last, so a session reading it mid-run
    # does not take a refresh still under way for done (TerrainDiffusion, 2026-12-03: "3.35.0, the latest" at 15:24,
    # the run ended 15:27)
    _pa_json_version(env)
    man = env.man
    counts = "%d created, %d updated, %d already current, %d left alone" % (
        len(man.created), len(man.updated) + len(man.forced), len(man.skipped),
        len(man.edited))
    status, reason = commit(env)
    step("P10", "close", "SKIP" if env.dry_run else status,
         "dry-run: %s" % counts if env.dry_run else "%s; %s" % (counts, reason))

    if not env.dry_run:                       # the steps already printed the plan
        for rel in man.created[:12]:
            note("+ %s" % rel)
        if len(man.created) > 12:
            note("... %d more created" % (len(man.created) - 12))
        for rel in man.updated + man.forced:
            note("~ %s" % rel)
        for rel in man.removed:
            note("- %s" % rel)
    for src, dst in man.retired:
        note("> %s -> %s" % (src, dst))
    if man.edited:
        note("kept (project-edited; --force overwrites): %s"
             % ", ".join(man.edited[:8]) + (" ..." if len(man.edited) > 8 else ""))
    for warn in env.warnings:
        note("warn: %s" % warn)
    if env.layout == "pa3":     # 3.24 T5: managed agent/skill/command files, pins or the mode changed
        note("restart: needed" if getattr(env, "restart", False) else "restart: not needed")
    note("Next: open `claude` in the repo (Claude takes it from there)")
    return status if status != "SKIP" else "SKIP"


# --------------------------------------------------------------------------- driver

def _reason(env, done, what):
    if env.dry_run:
        n = Manifest.changed(done)
        return "dry-run: would write %d file(s) -- %s" % (n, what)
    n = Manifest.changed(done)
    if not n:
        return "%d file(s) already current -- %s" % (len(done["skipped"]), what)
    return "%d file(s) written, %d already current -- %s" % (n, len(done["skipped"]), what)


def _detail(env, done):
    for rel in done["edited"]:
        note("= %s (project-edited, kept; --force overwrites)" % rel)
    if env.dry_run:
        for rel in (done["created"] + done["forced"])[:12]:
            note("+ %s" % rel)
        extra = len(done["created"]) + len(done["forced"]) - 12
        if extra > 0:
            note("... %d more" % extra)


def _memory_link(env):
    """P6: ensure .claude-state/memory/ and the projects-dir link."""
    return memory_sort.link(env)


FIRST_RUN = "first_run"     # 3.24 T5: the pa.json key the curator's first-run sort (T7b) reads
FIRST_RUN_DONE = ("migrated", "3.2")     # written by the curator when the sort is done


def _has_memories(env):
    """A memory file (not the index or the inventory) anywhere under ``.claude-state/memory``."""
    for _dirpath, _dirs, files in os.walk(env.path(memory_sort.MEMORY_REL.replace(os.sep, "/"))):
        if [n for n in files if n.lower().endswith(".md") and n not in ("MEMORY.md", "INVENTORY.md")]:
            return True
    return False


def first_run_marker(env, origin):
    """3.24 T5: pa.json ``first_run: {"from": origin, "at": <version>}`` (origin ``gen3`` | ``pa2`` |
    ``vanilla``) when the project has memories for the curator's first-run sort: written once, never
    after the curator's ``migrated: "3.2"``, an existing marker kept. Returns the marker or None."""
    rel = ".claude/pa.json"
    has = getattr(env, "memories_moved", 0) if origin == "vanilla" else _has_memories(env)
    if env.dry_run or not has or not os.path.isfile(env.path(rel)):
        return None
    text = fsutil.read_text(env.path(rel), "") or ""
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict) or FIRST_RUN in data or data.get(FIRST_RUN_DONE[0]) == FIRST_RUN_DONE[1]:
        return None
    marker = {"from": origin, "at": PA_VERSION}
    write_changed(env, rel, _put_json_key(text, FIRST_RUN, marker), backup=False)
    note("first run: the curator sorts the project's memories at the next session (%s)" % origin)
    return marker


DOCS_INDEX = "pre_pa3_index"        # 3.32 B2: the pa.json key that says the docs index has run
DOCS_INDEX_REL = "docs/PRE_PA3_INDEX.md"
DOCS_INDEX_MSG = "chore: PA3 docs index"
PHASE_HISTORY_REL = "docs/PHASE_HISTORY.md"
INTAKE = "intake"                   # 3.32 B9: the pa.json key: `pending` from here, `done` or `incomplete` from the mod
_OLD_CARD_CAP_RE = re.compile(r'("max_chars"\s*:\s*)7000\b')     # 3.32 B7: the template's old value; a changed one stays
_OLDER_DOCS_RE = re.compile(r"^Older documents:.*?(?=\n\n|\Z)", re.M | re.S)


def claude_md_pointer(env):
    """3.32 B3, once on update: an older CLAUDE.md takes the template's "Older documents" lines after its Roadmap line,
    the project's ``phase_ends_dir`` and no prompt line. A line of the developer's stays. True when it changed."""
    raw = fsutil.read_text(env.path("CLAUDE.md"), "") or ""
    block = _OLDER_DOCS_RE.search(_template_text(env, "CLAUDE.template.md").replace("\r\n", "\n"))
    if not raw or not block:
        return False
    crlf = "\r\n" in raw
    text = new = raw.replace("\r\n", "\n")
    if DOCS_INDEX_REL not in new:
        lines = new.split("\n")
        at = [i for i, ln in enumerate(lines) if ln.startswith("Roadmap:")]
        if at:
            lines[at[0] + 1:at[0] + 1] = block.group(0).split("\n")
            new = "\n".join(lines)
        else:
            new = new.rstrip("\n") + "\n\n" + block.group(0) + "\n"
    new = _no_placeholder(_claude_ped(env, new), _tagline(env))
    if new == text:
        return False
    write_changed(env, "CLAUDE.md", new.replace("\n", "\r\n") if crlf else new, backup=False)
    return True


def phase_history(env):
    """3.32 B5: ``tools/phaseend_index.py history`` with the docs index: no model, nothing for a project with no PhaseEnd.
    A failure is a warning: the next close writes the file."""
    tool = os.path.join(env.pkg, "tools", "phaseend_index.py")
    try:
        r = subprocess.run([sys.executable, "-X", "utf8", tool, "history"], cwd=env.repo, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=300, env=dict(os.environ, PA_PROJECT_ROOT=env.repo))
        why = "" if r.returncode == 0 else (r.stdout.strip().splitlines() or ["phaseend_index.py failed"])[-1]
    except (OSError, subprocess.SubprocessError) as exc:
        why = str(exc)
    if why:
        env.warnings.append("phase history not written: %s" % why)
        note("warn: phase history not written: %s" % why)


def _has_past(env):
    """3.32 B6: the project had a life before PA3: a PA2 layout (every layout but ``fresh`` and ``pa3``) or PhaseEnds."""
    if env.layout != "fresh":
        return env.layout != "pa3"
    dirs = (env.repo, env.path("docs"), env.path(getattr(env, "phase_ends_dir", "phase-ends")))
    return any(glob.glob(os.path.join(d, "PhaseEnd*.md")) for d in dirs)


def job_markers(env, text):
    """3.32 B9: pa.json ``text`` with the mod's one-time intake marked ``pending``, once: on a first run, on a project with
    a past, and on one already on PA3. A project with no past and no first run has nothing to read. The old card cap moves
    up with it."""
    raw = _raw_pa_json(env)
    if INTAKE not in raw and (FIRST_RUN in raw or _has_past(env) or env.layout == "pa3"):
        text = _put_json_key(text, INTAKE, "pending")
        note("PA3 intake: one agent reads the project once, in the background, at the next session")
    return _OLD_CARD_CAP_RE.sub(lambda m: m.group(1) + "10000", text)


def docs_index(env):
    """3.32 B2: ``tools/history.py index`` once, at install or at the first update that has it: no model, its own commit.
    It runs after P10 because the index dates a moved doc through the install commit. A failure is a warning and leaves
    the marker unset, so the next update runs it again. Returns True when it ran."""
    rel = ".claude/pa.json"
    if _raw_pa_json(env).get(DOCS_INDEX):
        return False
    if env.dry_run:
        note("docs index: would write %s" % DOCS_INDEX_REL)
        return False
    if env.no_commit or not env.git_top:
        return False
    tool = os.path.join(env.pkg, "tools", "history.py")
    try:
        r = subprocess.run([sys.executable, "-X", "utf8", tool, "--root", env.repo, "index"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=900)
    except (OSError, subprocess.SubprocessError) as exc:
        env.warnings.append("docs index not written: %s" % exc)
        note("warn: docs index not written: %s" % exc)
        return False
    if r.returncode != 0:
        why = (r.stderr.strip().splitlines() or ["history.py failed"])[-1]
        env.warnings.append("docs index not written: %s" % why)
        note("warn: docs index not written: %s" % why)
        return False
    text = fsutil.read_text(env.path(rel), "") or ""
    if text:
        write_changed(env, rel, _put_json_key(job_markers(env, text), DOCS_INDEX, PA_VERSION), backup=False)
    claude_md_pointer(env)
    phase_history(env)
    staged = [p for p in (DOCS_INDEX_REL, PHASE_HISTORY_REL, rel, "CLAUDE.md") if _git_retry(env.repo, "add", "--", p)[0] == 0]
    if staged:
        _git_retry(env.repo, "commit", "-m", DOCS_INDEX_MSG, "--", *staged)
    note((r.stdout.strip().splitlines() or ["index written"])[-1])
    return True


def _floor_stop(opts):
    """3.24 T5 (decision 3): below the mod's Claude Code floor, the one plain line; else None.
    Runs before anything is written (``root.floor_check``)."""
    from . import root as _root
    pa3_dir = sm.abs_fwd(getattr(opts, "pa3_dir", None) or paths.install_dir())
    ok, why = _root.floor_check(resolve_package(pa3_dir, package_root()))
    return None if ok else why


def _sandbox_leftovers(env):
    """3.36.14: what Claude Code's Linux sandbox left where external coders ran, removed once
    (pa/install/sandbox_leftovers.py); nothing in a dry run."""
    if env.dry_run:
        return
    from . import sandbox_leftovers
    gone = sandbox_leftovers.clean(env.repo)
    if gone:
        note("removed what Claude Code's sandbox left from external coders: %s" % ", ".join(gone))


def install_project(opts):
    """Run P1..P3, P6 (memory link), P7, P10 for a fresh or already-PA3 repository."""
    print("Project Architect 3.0 -- per-repo install (--project)%s"
          % ("  [dry run]" if opts.dry_run else ""))
    why = _floor_stop(opts)
    if why:
        print(why)
        return 1
    env = detect_project(opts)
    if env is None:
        print("FAIL (P1)")
        return 1

    if env.layout in detect_mod.MIGRATION:
        if not confirm(env, opts):
            return 1
        from . import migrate
        import importlib
        try:                                    # pa/install/<layout>.py with mapping(env)
            layout_mod = importlib.import_module("." + env.layout, __package__)
        except ImportError:
            print("detected %s: migration not implemented for this layout yet" % env.layout)
            note("nothing was written. %s" % detect_mod.evidence(env.signals, env.layout))
            return 1
        return migrate.run(env, layout_mod)
    if not confirm(env, opts):
        return 1

    results = {}
    try:
        results["P2"] = bootstrap(env)
        results["P3"] = copy_files(env)
        results["P6"] = _memory_link(env)
        results["P7"] = claude_and_settings(env)
        first_run_marker(env, "gen3" if env.layout == "pa3" else "vanilla")      # 3.24 T5
        results["P9"] = _import_ledger_slices(env)
        _sandbox_leftovers(env)                                                 # 3.36.14
    except (OSError, ValueError, sm.MergeError) as exc:
        step("P10", "close", "FAIL", "%s: %s" % (type(exc).__name__, exc))
        note("partial install: re-run the same command once the cause is fixed "
             "(every step is idempotent)")
        return 1
    results["P10"] = close(env)
    if results["P10"] != "FAIL":
        docs_index(env)

    if "FAIL" in results.values():
        print("FAIL (%s)" % ", ".join(k for k, v in sorted(results.items()) if v == "FAIL"))
        return 1
    print("OK%s" % (" (dry run -- nothing was written)" if env.dry_run else ""))
    return 0
