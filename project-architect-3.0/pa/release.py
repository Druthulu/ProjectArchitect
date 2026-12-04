"""3.36: PA3 installs only signed release tags.

The developer's design (2026-12-03/04, docs/pa3-build/3.3/3.35-self-reloading-updates.md, "3.36.0 scope" and
"3.36.0 build"): public ``main`` also carries unsigned bench commits, so an install follows the newest ``vX.Y.Z``
tag, never ``main``'s tip. That tag must carry a good SSH signature by one of the two pinned keys and the release
line VirusTotal gave it; a newest tag that fails is refused loudly, never passed over for an older one. The clone
fetches only from :data:`UPDATE_URL`; its ``origin`` is checked before every fetch.

The one exception is the developer's own machines: ``<config dir>/pa3-developer.json`` (a user-level file, never a
project's) may name another ``source`` (his dev repo, where he signs a release before he pushes it). It changes the
source only: the signature is checked all the same. Tests may add ``signers`` there (a throwaway key).

CLI (the installed copy runs it, so the code that checks a fetched release is the code already trusted):
``python -m pa.release move <clone>``: fetch, verify, check out the release; one JSON line, exit 0 when on it.
"""

import json
import os
import re
import subprocess
import sys
import tempfile

from . import fsutil, paths

UPDATE_URL = "https://github.com/Druthulu/ProjectArchitect.git"

# The two release signing keys (ssh-keygen -l: SHA256:yPjVJsj4..., the everyday key; SHA256:l+X31UMz..., the offline
# backup, kept only in the developer's encrypted archive). A release signed by either verifies.
SIGNERS = (
    ("pa3-release", "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIPvk09HXeggKOeXKVN0gj/I6G0K6t+RCD+yXCg9pAR/0"),
    ("pa3-release-backup", "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAILQUZW22ekIosSu6959vYhJ4BfhK9Vah53xxML0pe292"),
)

DEV_FILE = "pa3-developer.json"
TAG_RE = re.compile(r"^v(\d+(?:\.\d+)*)$")
# The tag message's release lines (publish/sign_tag.sh writes them from VirusTotal's answer)
SHA_LINE = re.compile(r"^archive-sha256: ([0-9a-f]{64})$", re.M)
VT_LINE = re.compile(r"^virustotal: https://www\.virustotal\.com/gui/file/([0-9a-f]{64}) "
                     r"(clean(?: \(\d+/\d+\))?|override: \S.*)$", re.M)
REINSTALL = ("download PA3 again from https://github.com/Druthulu/ProjectArchitect (Code, then Download ZIP) and run "
             "install.cmd (Windows) or ./install.sh from its project-architect-3.0 folder")
GIT_TIMEOUT_S = 30


def _git(clone, *args, timeout=GIT_TIMEOUT_S):
    """``(returncode, stdout, stderr)``; a git that cannot run is (127, '', why)."""
    try:
        r = subprocess.run(["git", "-C", clone] + list(args), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, "", str(exc) or exc.__class__.__name__
    return r.returncode, r.stdout, r.stderr


def _last_line(text, fallback):
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return lines[-1] if lines else fallback


def version_key(text):
    m = re.match(r"^\s*v?(\d+(?:\.\d+)*)", text or "")
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


# --------------------------------------------------------------------------- the source

def developer(config_dir=None):
    """The developer file's ``{source, signers}`` (user-level only), else ``{}``."""
    doc = fsutil.read_json(os.path.join(config_dir or paths.config_dir(), DEV_FILE), None)
    return doc if isinstance(doc, dict) else {}


def expected_source(config_dir=None):
    """Where the clone may fetch from: the developer file's ``source``, else :data:`UPDATE_URL`."""
    src = developer(config_dir).get("source")
    return src if isinstance(src, str) and src.strip() else UPDATE_URL


def _norm(source):
    """A URL or path, compared loosely: no trailing ``/`` or ``.git``, a URL's case folded, a path made absolute
    with forward slashes (case folded on Windows)."""
    s = (source or "").strip().rstrip("/\\")
    if s.endswith(".git"):
        s = s[:-4]
    if re.match(r"^[a-z][a-z0-9+.-]*://", s, re.I) or re.match(r"^[^/\\:]+@[^/\\:]+:", s):
        return s.lower()
    s = os.path.abspath(s).replace("\\", "/")
    return s.lower() if os.name == "nt" else s


def same_source(a, b):
    return bool(a) and bool(b) and _norm(a) == _norm(b)


def origin(clone):
    rc, out, _ = _git(clone, "remote", "get-url", "origin")
    return out.strip() if rc == 0 else ""


def origin_ok(clone, config_dir=None):
    """``(True, '')`` when the clone's origin is PA3's source, else ``(False, why)``."""
    have, want = origin(clone), expected_source(config_dir)
    if same_source(have, want):
        return True, ""
    return False, "the PA3 clone's origin is %s, not PA3's source %s" % (have or "(none)", want)


def reset_origin(clone, config_dir=None):
    """The installer's repair (deliberately run code): point the clone's origin at PA3's source."""
    rc, _, err = _git(clone, "remote", "set-url", "origin", expected_source(config_dir))
    return rc == 0


# --------------------------------------------------------------------------- the release

def allowed_signers(config_dir=None):
    """The allowed-signers text: the pinned keys, plus a test's ``signers`` from the developer file."""
    lines = ['%s namespaces="git" %s' % (name, key) for name, key in SIGNERS]
    extra = developer(config_dir).get("signers")
    if isinstance(extra, list):
        lines += [str(x).strip() for x in extra if isinstance(x, str) and x.strip()]
    return "\n".join(lines) + "\n"


def release_tags(clone):
    """``[(version key, tag)]`` of the clone's ``vX.Y.Z`` tags, newest first."""
    rc, out, _ = _git(clone, "tag", "--list", "v*")
    if rc != 0:
        return []
    tags = []
    for t in out.split():
        m = TAG_RE.match(t)
        if m:
            tags.append((tuple(int(x) for x in m.group(1).split(".")), t))
    return sorted(tags, reverse=True)


def verify(clone, tag, config_dir=None):
    """``(True, '')`` when ``tag`` is a signed PA3 release, else ``(False, why)``: a good signature by a pinned key,
    the tag message's ``archive-sha256:`` and ``virustotal:`` lines (the same hash), and the VERSION in the tag's
    tree equal to the tag's version."""
    fd, signers = tempfile.mkstemp(prefix="pa3-signers-", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(allowed_signers(config_dir))
        rc, _, err = _git(clone, "-c", "gpg.format=ssh", "-c", "gpg.ssh.allowedSignersFile=%s"
                          % signers.replace("\\", "/"), "verify-tag", tag)
    finally:
        try:
            os.remove(signers)
        except OSError:
            pass
    if rc != 0:
        why = _last_line(err, "exit %d" % rc)
        if "no signature found" in why:
            why = "it is not signed"
        return False, "%s did not verify as a PA3 release (%s)" % (tag, why)
    rc, msg, _ = _git(clone, "cat-file", "tag", tag)
    sha, vt = SHA_LINE.search(msg or ""), VT_LINE.search(msg or "")
    if rc != 0 or not sha or not vt or sha.group(1) != vt.group(1):
        return False, "%s is signed but carries no VirusTotal release line" % tag
    rc, text, _ = _git(clone, "show", "%s:project-architect-3.0/VERSION" % tag)
    have = version_key(_version_line(text))
    if rc != 0 or have != version_key(tag):
        return False, "%s's VERSION does not match its name" % tag
    return True, ""


def _version_line(text):
    for n, line in enumerate((text or "").lstrip("﻿").splitlines()):
        if line.startswith("version:"):
            return line.split(":", 1)[1].strip()
        if n == 0 and line.strip() and ":" not in line:
            return line.strip()
    return ""


def newest(clone, config_dir=None):
    """The newest release tag, checked: ``{tag, version, commit}``; ``{refused: why}`` when it does not verify
    (never an older one instead); ``{}`` when the clone holds no release tag."""
    tags = release_tags(clone)
    if not tags:
        return {}
    key, tag = tags[0]
    ok, why = verify(clone, tag, config_dir)
    if not ok:
        return {"refused": why}
    rc, commit, _ = _git(clone, "rev-parse", "%s^{commit}" % tag)
    return {"tag": tag, "version": ".".join(map(str, key)), "commit": commit.strip()}


def fetch(clone, config_dir=None, timeout=None):
    """Check the origin, then ``git fetch --tags``: ``(True, '')``, ``(False, 'refused: why')`` for a wrong origin,
    or ``(False, why)`` when the fetch failed."""
    ok, why = origin_ok(clone, config_dir)
    if not ok:
        return False, "refused: " + why
    # the clone mirrors the source's tags: a tag gone there (a withdrawn release) goes here too
    rc, _, err = _git(clone, "fetch", "--quiet", "--prune", "--prune-tags", "--tags", "--force", "origin",
                      timeout=timeout or 600)
    if rc != 0:
        return False, _last_line(err, "git fetch exited %d" % rc)
    return True, ""


def head(clone):
    rc, out, _ = _git(clone, "rev-parse", "HEAD")
    return out.strip() if rc == 0 else ""


def _follows(clone, tag):
    """True when the clone's branch ``main`` is checked out and follows ``tag`` (see :func:`move`)."""
    rc, branch, _ = _git(clone, "symbolic-ref", "--quiet", "--short", "HEAD")
    rc2, merge, _ = _git(clone, "config", "--get", "branch.main.merge")
    return rc == 0 and branch.strip() == "main" and rc2 == 0 and merge.strip() == "refs/tags/%s" % tag


def move(clone, config_dir=None, fetch_first=True):
    """Fetch, check the newest release and check it out. ``{status, tag, version, commit, why}``: status ``moved`` |
    ``current`` | ``offline`` (the fetch failed) | ``refused`` (a wrong origin or a release that does not verify:
    nothing changed) | ``none`` (no release tag).

    The clone's branch ``main`` is put on the release and follows its tag (``branch.main.merge refs/tags/<tag>``),
    not ``origin/main``: a project still on an older PA3 updates with ``git pull --ff-only`` on this clone (its own
    ``tools/pa3_update.py``), which on a detached HEAD failed ("manual update required"); on this branch that pull is a
    no-op, and its next step, the clone's installer, comes back here."""
    if fetch_first:
        ok, why = fetch(clone, config_dir)
        if not ok:
            refused = why.startswith("refused: ")
            return {"status": "refused" if refused else "offline", "why": why[len("refused: "):] if refused else why}
    rel = newest(clone, config_dir)
    if not rel:
        return {"status": "none", "why": "the PA3 source holds no release tag"}
    if "refused" in rel:
        return {"status": "refused", "why": rel["refused"]}
    there = head(clone) == rel["commit"]
    if there and _follows(clone, rel["tag"]):
        return dict(rel, status="current")
    rc, _, err = _git(clone, "checkout", "--quiet", "--force", "-B", "main", rel["tag"])
    if rc != 0:
        return dict(rel, status="offline", why=_last_line(err, "git checkout exited %d" % rc))
    _git(clone, "config", "branch.main.remote", "origin")
    _git(clone, "config", "branch.main.merge", "refs/tags/%s" % rel["tag"])
    return dict(rel, status="current" if there else "moved")


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2 or args[0] != "move":
        sys.stderr.write("usage: python -m pa.release move <clone>\n")
        return 2
    out = move(args[1])
    print(json.dumps(out, sort_keys=True))
    return 0 if out.get("status") in ("moved", "current") else 1


if __name__ == "__main__":
    sys.exit(main())
