"""3.36.14: removes, once, what Claude Code's Linux sandbox left in a project where external coders ran.

Before 3.36.14 every external coder ran with CLAUDE_CODE_SUBPROCESS_ENV_SCRUB, which on Linux and WSL runs its commands
in Claude Code's sandbox. To protect a file the project lacks, the sandbox writes an empty placeholder at its path,
lists every name it protects under STUBS_HEAD in the repository's .git/info/exclude (one more copy of the list at every
start), and makes a few empty folders. A coder that ended left them all: bfm (15 empty files and 75 copies of the list
since its first run) and a fresh repository on Claude Code 2.1.337 and 2.1.352 (17 files, FOLDERS, one list per run).
An empty package.json stops Node starting a script in the project, and the list hides a real package.json or lock file
made later from git. External coders no longer use the sandbox (tools/pa_ext.py: apiKeyHelper), so nothing new appears.

`clean(proj)`, only where the project's own .git/info/exclude holds Claude Code's list and no external coder runs in
the project (a running one may still use its placeholders):
- each name on the list (NAMES) that is an empty regular file at the project root and that git does not track;
- the FOLDERS, each only while empty;
- then every copy of the list, with the blank line Claude Code put before each; every other byte of the file stays.
Nothing at all when git cannot say what it tracks; the list stays while a placeholder could not be removed. Called by
the project install (every update) and before each external coder run. Returns what it removed; never raises.
"""

import glob
import os
import stat
import subprocess

from .. import fsutil

STUBS_HEAD = b"# claude-code scrub-mode stubs"
# The names Claude Code's list held, in bfm and in the fresh repository alike; a line under the head that names any
# other is the developer's and ends the list (it stays, and so does a file of that name).
NAMES = frozenset(("bunfig.toml", "package.json", ".npmrc", ".yarnrc", ".yarnrc.yml", ".gitmodules",
                   "package-lock.json", "yarn.lock", "pnpm-lock.yaml", ".env", ".env.local", ".env.development",
                   ".env.development.local", ".env.test", ".env.test.local", ".env.production",
                   ".env.production.local"))
# The empty folders it made beside them. (It also made empty .claude/agents and .claude/commands in a repository
# without them; a PA3 project has both, full.)
FOLDERS = ("node_modules/.bin", "node_modules", ".claude/.cc-writes")


def _exclude_path(proj):
    """The project's own .git/info/exclude, or None (no .git folder: a linked worktree, a submodule, no repository)."""
    git_dir = os.path.join(proj, ".git")
    path = os.path.join(git_dir, "info", "exclude")
    return path if os.path.isdir(git_dir) and os.path.isfile(path) else None


def split_lists(data):
    """(names, the bytes without Claude Code's lists): each STUBS_HEAD line, the `/<name>` lines right under it (NAMES
    only) and the blank line just before it go; `names` holds the names those lists gave, in order, once each."""
    lines = data.split(b"\n")
    keep, names, i = [], [], 0
    while i < len(lines):
        if lines[i].rstrip(b"\r") != STUBS_HEAD:
            keep.append(lines[i])
            i += 1
            continue
        if keep and keep[-1].rstrip(b"\r") == b"":
            keep.pop()
        i += 1
        while i < len(lines):
            entry = lines[i].rstrip(b"\r")
            name = entry[1:].decode("utf-8", "replace")
            if not entry.startswith(b"/") or name not in NAMES:
                break
            if name not in names:
                names.append(name)
            i += 1
    return names, b"\n".join(keep)


def _coder_running(proj):
    """An external coder's record in this project says it runs and its launcher lives."""
    for f in glob.glob(os.path.join(proj, ".run", "mod", "ext", "*.json")):
        rec = fsutil.read_json(f)
        if isinstance(rec, dict) and rec.get("status") == "running" and fsutil.pid_alive(rec.get("pid")):
            return True
    return False


def _tracked(proj, names):
    """The names git tracks at the project root, as a set; None when git cannot say."""
    try:
        r = subprocess.run(["git", "ls-files", "-z", "--"] + [":(literal)" + n for n in names], cwd=proj,
                           capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return set(x for x in r.stdout.decode("utf-8", "replace").split("\0") if x)


def _empty_file(path):
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISREG(st.st_mode) and st.st_size == 0


def clean(proj):
    removed = []
    try:
        path = _exclude_path(proj)
        if path is None:
            return removed
        with open(path, "rb") as fh:
            data = fh.read()
        names, rest = split_lists(data)
        if rest == data or _coder_running(proj):
            return removed
        tracked = _tracked(proj, names) if names else set()
        if tracked is None:
            return removed
        stuck = False
        for name in names:
            full = os.path.join(proj, name)
            if name in tracked or not _empty_file(full):
                continue
            try:
                os.remove(full)
                removed.append(name)
            except OSError:
                stuck = True
        for rel in FOLDERS:
            try:
                os.rmdir(os.path.join(proj, rel.replace("/", os.sep)))
                removed.append(rel + "/")
            except OSError:
                pass
        if not stuck:
            tmp = "%s.tmp.%d" % (path, os.getpid())
            with open(tmp, "wb") as fh:
                fh.write(rest)
            try:
                os.chmod(tmp, stat.S_IMODE(os.stat(path).st_mode))
            except OSError:
                pass
            os.replace(tmp, path)
    except Exception:       # a tidy-up never stops an install or a run
        pass
    return removed
