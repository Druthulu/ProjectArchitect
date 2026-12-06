"""3.36: PA3 installs only signed release tags.

The developer's design (2026-12-03/04, docs/pa3-build/3.3/3.35-self-reloading-updates.md, "3.36.0 scope" and
"3.36.0 build"): public ``main`` also carries unsigned bench commits, so an install follows the newest ``vX.Y.Z``
tag, never ``main``'s tip. That tag must carry a good SSH signature by one of the two pinned keys and the release
line VirusTotal gave it; a newest tag that fails is refused loudly, never passed over for an older one. The clone
fetches only from :data:`UPDATE_URL`; its ``origin`` is checked before every fetch.

The one exception is the developer's own machines: ``<config dir>/pa3-developer.json`` (a user-level file, never a
project's) may name another ``source`` (his dev repo, where he signs a release before he pushes it). It changes the
source only: the signature is checked all the same. Tests may add ``signers`` there (a throwaway key).

3.36.8 (his word, 2026-12-05): the tag's release archive (the uncompressed zip, :func:`archive_sha256`) is rebuilt
and must have the signed hash, and an update takes a release only once the public repository's own workflow has
looked its archive up on VirusTotal and passed (:func:`scan_state`); see "the public scan" below.

CLI (the installed copy runs it, so the code that checks a fetched release is the code already trusted):
``python -m pa.release move <clone>``: fetch, verify, check out the release; one JSON line, exit 0 when on it (or
waiting for its public scan). ``ci-scan <clone> <tag>`` and ``archive-check <clone> <tag>`` (the public workflow).
"""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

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


def _archive_cmd(clone, rev, version, attrs):
    """3.36.8: the release archive's one command: the uncompressed zip (`-0`: no compression library's bytes in it) of
    ``rev`` under ``ProjectArchitect-<version>/``, line endings and attributes pinned (only the tree's own
    ``.gitattributes`` apply), so a client, CI and the developer's scan build the same bytes."""
    return ["git", "-C", clone, "-c", "core.autocrlf=false", "-c", "core.eol=lf", "-c", "tar.umask=0002",
            "-c", "core.attributesFile=%s" % attrs.replace("\\", "/"), "archive", "--format=zip", "-0",
            "--prefix=ProjectArchitect-%s/" % version, rev]


def _archive_run(clone, rev, version, sink):
    """Stream the release archive of ``rev`` into ``sink(chunk)``; True when git succeeded."""
    fd, attrs = tempfile.mkstemp(prefix="pa3-noattrs-")
    os.close(fd)
    # 3.36.9: TZ pinned to UTC. A zip's DOS timestamps are git's localtime of the commit time, so the bytes followed
    # the machine's time zone (3.36.8: signed in Mountain time, rebuilt in UTC on GitHub's runners and elsewhere in
    # each user's zone: every check refused). "UTC0" reads the same to glibc, macOS and Windows' C runtime.
    env = dict(os.environ, GIT_ATTR_NOSYSTEM="1", TZ="UTC0")
    try:
        p = subprocess.Popen(_archive_cmd(clone, rev, version, attrs), stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, env=env)
    except OSError:
        os.remove(attrs)
        return False
    try:
        for chunk in iter(lambda: p.stdout.read(1 << 16), b""):
            sink(chunk)
        p.stdout.close()
        return p.wait(timeout=GIT_TIMEOUT_S * 4) == 0
    except (OSError, subprocess.SubprocessError):
        p.kill()
        return False
    finally:
        try:
            os.remove(attrs)
        except OSError:
            pass


def archive_sha256(clone, rev, version):
    """3.36.8: the SHA-256 of ``rev``'s release archive (:func:`_archive_cmd`), '' when git fails."""
    h = hashlib.sha256()
    return h.hexdigest() if _archive_run(clone, rev, version, h.update) else ""


def archive_bytes(clone, rev, version):
    """3.36.8: ``rev``'s release archive itself (the developer's scan uploads it), ``b''`` when git fails."""
    parts = []
    return b"".join(parts) if _archive_run(clone, rev, version, parts.append) else b""


def _verify(clone, tag, config_dir=None, archive=True):
    """``(ok, why, archive sha256)``; see :func:`verify`."""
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
        return False, "%s did not verify as a PA3 release (%s)" % (tag, why), ""
    rc, msg, _ = _git(clone, "cat-file", "tag", tag)
    sha, vt = SHA_LINE.search(msg or ""), VT_LINE.search(msg or "")
    if rc != 0 or not sha or not vt or sha.group(1) != vt.group(1):
        return False, "%s is signed but carries no VirusTotal release line" % tag, ""
    rc, text, _ = _git(clone, "show", "%s:project-architect-3.0/VERSION" % tag)
    have = version_key(_version_line(text))
    if rc != 0 or have != version_key(tag):
        return False, "%s's VERSION does not match its name" % tag, ""
    # 3.36.8 (his word, 2026-12-05: "make sure signing matches file hash"): the archive the scan names is this code
    signed = sha.group(1)
    built = archive_sha256(clone, tag, tag[1:]) if archive else signed
    if built != signed:
        return False, "%s's archive does not match its signed hash (rebuilt %s, signed %s)" % (
            tag, built[:12] or "none", signed[:12]), ""
    return True, "", signed


def verify(clone, tag, config_dir=None, archive=True):
    """``(True, '')`` when ``tag`` is a signed PA3 release, else ``(False, why)``: a good signature by a pinned key,
    the tag message's ``archive-sha256:`` and ``virustotal:`` lines (the same hash), the VERSION in the tag's tree
    equal to the tag's version, and (3.36.8) the tag's release archive, rebuilt here, of exactly that hash.
    ``archive=False`` (the wiki's release table only: releases before 3.36.8 were scanned as a compressed zip) skips
    the rebuild; an install or update never does."""
    ok, why, _sha = _verify(clone, tag, config_dir, archive)
    return ok, why


# --------------------------------------------------------------------------- the public scan (3.36.8)
#
# His word (2026-12-05): "i want the clients self updater to verify our claims with a trusted authority and not just
# take our word for it". The release's archive is looked up on VirusTotal by the public repository's own workflow
# (tests.yml, the job SCAN_JOB) on the tag push, with the key in a repository secret; an update takes a release only
# once GitHub's public record shows that job passed for the tag's commit. With a user's own VirusTotal key
# (VT_KEY_ENV) the updater also reads the report itself. The developer's machines (a developer file naming a source:
# his dev repo, where a release is signed before it is pushed) skip only the wait for the public job.

GITHUB_API = "https://api.github.com/repos/Druthulu/ProjectArchitect"
SCAN_WORKFLOW = "tests.yml"      # 3.36.10: never renamed (every installed PA3 looks the job up by these two names;
SCAN_JOB = "release scan"         # a renamed one leaves every update waiting; the statusline says so after a day)
VT_API = "https://www.virustotal.com/api/v3/files/%s"
VT_GUI = "https://www.virustotal.com/gui/file/%s"
VT_KEY_ENV = "PA3_VIRUSTOTAL_API_KEY"
HTTP_TIMEOUT_S = 15
SCANNED_FILE = "pa3-scanned.json"    # in the clone's git dir: commits whose public scan passed (asked once)


def _http_json(url, headers=None, timeout=HTTP_TIMEOUT_S):
    """``(HTTP status, parsed JSON or None, why)``; status 0 when there was no answer."""
    h = {"User-Agent": "pa3-updater", "Accept": "application/json"}
    h.update(headers or {})
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8") or "null"), ""
    except urllib.error.HTTPError as exc:
        return exc.code, None, "HTTP %d" % exc.code
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return 0, None, str(exc) or exc.__class__.__name__


def vt_verdict(stats, override=""):
    """``(state, text)`` for VirusTotal's ``last_analysis_stats``: ``passed`` with no malicious or suspicious engine
    (or a signed override, said as such), ``waiting`` when no engine has answered yet, else ``failed``."""
    stats = stats if isinstance(stats, dict) else {}
    bad = sum(int(stats.get(k) or 0) for k in ("malicious", "suspicious"))
    seen = bad + sum(int(stats.get(k) or 0) for k in ("undetected", "harmless"))
    if seen == 0:
        return "waiting", "VirusTotal has no finished analysis yet"
    if bad == 0:
        return "passed", "clean (0/%d)" % seen
    if override:
        return "passed", "override: %s (%d/%d flagged)" % (override, bad, seen)
    return "failed", "%d/%d engines flagged it" % (bad, seen)


def vt_report(sha, key, override=""):
    """``(state, text, stats)``: VirusTotal's report on the archive ``sha``, read with ``key``."""
    st, doc, why = _http_json(VT_API % sha, {"x-apikey": key})
    if st == 404:
        return "failed", "VirusTotal has no report on the archive %s" % sha[:12], {}
    if st != 200 or not isinstance(doc, dict):
        return "waiting", "VirusTotal did not answer (%s)" % (why or st), {}
    stats = ((doc.get("data") or {}).get("attributes") or {}).get("last_analysis_stats") or {}
    state, text = vt_verdict(stats, override)
    return state, text, stats


def public_scan(tag, commit):
    """``(state, why)``: the public repository's SCAN_JOB on the push of ``tag`` at ``commit``, from GitHub's API:
    ``passed``, ``failed`` (it ran and did not pass), or ``waiting`` (not run or not finished yet, or no answer)."""
    st, doc, why = _http_json("%s/actions/workflows/%s/runs?head_sha=%s&event=push&per_page=20"
                              % (GITHUB_API, SCAN_WORKFLOW, commit), {"Accept": "application/vnd.github+json"})
    if st != 200 or not isinstance(doc, dict):
        return "waiting", "GitHub did not answer (%s)" % (why or st)
    runs = [r for r in doc.get("workflow_runs") or []
            if isinstance(r, dict) and r.get("head_sha") == commit and r.get("head_branch") == tag]
    pending = failed = ""
    for run in sorted(runs, key=lambda r: str(r.get("created_at") or ""), reverse=True):
        st, jobs, why = _http_json("%s/actions/runs/%s/jobs" % (GITHUB_API, run.get("id")),
                                   {"Accept": "application/vnd.github+json"})
        if st != 200 or not isinstance(jobs, dict):
            return "waiting", "GitHub did not answer (%s)" % (why or st)
        scan = [j for j in jobs.get("jobs") or [] if isinstance(j, dict) and j.get("name") == SCAN_JOB]
        link = (scan[0].get("html_url") if scan else "") or run.get("html_url") or ""
        if scan and scan[0].get("status") == "completed":
            if scan[0].get("conclusion") == "success":
                return "passed", link
            failed = failed or link
        elif run.get("status") != "completed" or scan:
            pending = pending or link
    if pending:
        return "waiting", "its public release scan is still running (%s)" % pending
    if failed:
        return "failed", "its public release scan did not pass (%s)" % failed
    return "waiting", "its public release scan has not run yet"


def _scanned_path(clone):
    rc, out, _ = _git(clone, "rev-parse", "--absolute-git-dir")
    d = out.strip() if rc == 0 else ""
    return os.path.join(d, SCANNED_FILE) if d else ""


def scan_state(clone, tag, commit, sha, config_dir=None, override=""):
    """``(state, why)`` for an update to ``tag``: ``passed`` once the public scan passed (remembered per commit),
    and with the user's own key (VT_KEY_ENV) VirusTotal's report says clean too; the developer's own machines skip
    the public scan's wait (his release is signed there before it is pushed)."""
    if developer(config_dir).get("source"):
        return "passed", "the developer's machine"
    path = _scanned_path(clone)
    seen = fsutil.read_json(path, {}) if path else {}
    seen = seen if isinstance(seen, dict) else {}
    if seen.get(commit) != "passed":
        state, why = public_scan(tag, commit)
        if state != "passed":
            return state, why
        if path:
            seen[commit] = "passed"
            try:
                with open(path, "w", encoding="utf-8", newline="\n") as fh:
                    json.dump(seen, fh)
            except OSError:
                pass
    key = os.environ.get(VT_KEY_ENV, "").strip()
    if key:
        state, text, _stats = vt_report(sha, key, override)
        if state != "passed":
            return state, "VirusTotal, read with your own key: %s" % text
    return "passed", ""


def _override(clone, tag):
    """The signed tag's override reason ('' when its verdict is clean)."""
    rc, msg, _ = _git(clone, "cat-file", "tag", tag)
    m = VT_LINE.search(msg or "") if rc == 0 else None
    v = m.group(2) if m else ""
    return v[len("override: "):].strip() if v.startswith("override: ") else ""


def _version_line(text):
    for n, line in enumerate((text or "").lstrip("﻿").splitlines()):
        if line.startswith("version:"):
            return line.split(":", 1)[1].strip()
        if n == 0 and line.strip() and ":" not in line:
            return line.strip()
    return ""


def newest(clone, config_dir=None, scan=True):
    """The newest release tag, checked: ``{tag, version, commit}``; ``{refused: why}`` when it does not verify or its
    public scan did not pass (never an older one instead); ``{waiting: why, tag}`` (no commit: nothing to take yet)
    while its public scan has not passed (3.36.8); ``{}`` when the clone holds no release tag. ``scan=False``: the
    signature and the archive only (the developer's own checks before a push)."""
    tags = release_tags(clone)
    if not tags:
        return {}
    key, tag = tags[0]
    ok, why, sha = _verify(clone, tag, config_dir)
    if not ok:
        return {"refused": why}
    rc, commit, _ = _git(clone, "rev-parse", "%s^{commit}" % tag)
    commit = commit.strip()
    if scan:
        state, why = scan_state(clone, tag, commit, sha, config_dir, _override(clone, tag))
        if state == "failed":     # 3.36.10: `scan`: a scan said no; waiting for a release that passes is the fix
            return {"refused": "%s: %s" % (tag, why), "scan": True}
        if state != "passed":
            return {"waiting": "%s waits: %s" % (tag, why), "tag": tag}
    return {"tag": tag, "version": ".".join(map(str, key)), "commit": commit}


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


def follows_release(clone):
    """3.36.8: the clone's branch ``main`` is checked out and follows a release tag (a :func:`move` put it there)."""
    rc, branch, _ = _git(clone, "symbolic-ref", "--quiet", "--short", "HEAD")
    rc2, merge, _ = _git(clone, "config", "--get", "branch.main.merge")
    return rc == 0 and branch.strip() == "main" and rc2 == 0 and bool(TAG_RE.match(merge.strip()[len("refs/tags/"):]))


def _follows(clone, tag):
    """True when the clone's branch ``main`` is checked out and follows ``tag`` (see :func:`move`)."""
    rc, branch, _ = _git(clone, "symbolic-ref", "--quiet", "--short", "HEAD")
    rc2, merge, _ = _git(clone, "config", "--get", "branch.main.merge")
    return rc == 0 and branch.strip() == "main" and rc2 == 0 and merge.strip() == "refs/tags/%s" % tag


def move(clone, config_dir=None, fetch_first=True):
    """Fetch, check the newest release and check it out. ``{status, tag, version, commit, why}``: status ``moved`` |
    ``current`` | ``offline`` (the fetch failed) | ``refused`` (a wrong origin or a release that does not verify:
    nothing changed) | ``none`` (no release tag) | ``waiting`` (3.36.8: the newest release's public scan has not
    passed yet; nothing changed, the next check looks again).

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
    if "waiting" in rel:
        return {"status": "waiting", "why": rel["waiting"], "tag": rel.get("tag", "")}
    there = head(clone) == rel["commit"]
    if there and _follows(clone, rel["tag"]):
        return dict(rel, status="current")
    rc, _, err = _git(clone, "checkout", "--quiet", "--force", "-B", "main", rel["tag"])
    if rc != 0:
        return dict(rel, status="offline", why=_last_line(err, "git checkout exited %d" % rc))
    _git(clone, "config", "branch.main.remote", "origin")
    _git(clone, "config", "branch.main.merge", "refs/tags/%s" % rel["tag"])
    return dict(rel, status="current" if there else "moved")


def archive_check(clone, tag):
    """3.36.8 (CI, each OS): ``(ok, doc)``: ``tag``'s release archive rebuilt here has its signed hash."""
    rc, msg, _ = _git(clone, "cat-file", "tag", tag)
    m = SHA_LINE.search(msg or "") if rc == 0 else None
    signed = m.group(1) if m else ""
    built = archive_sha256(clone, tag, tag[1:])
    return bool(signed) and built == signed, {"tag": tag, "signed": signed, "rebuilt": built}


def ci_scan(clone, tag, key, tries=4, wait_s=20):
    """3.36.8 (the public workflow's SCAN_JOB): ``(ok, doc)``: ``tag`` verifies against the pinned keys alone (the
    signature, the release lines, the VERSION, the rebuilt archive's hash), and VirusTotal's report on that archive,
    read with ``key``, is clean (or carries the signed tag's override, said as such)."""
    empty = tempfile.mkdtemp(prefix="pa3-nodev-")         # no developer file: the pinned keys alone
    try:
        ok, why, sha = _verify(clone, tag, empty)
    finally:
        os.rmdir(empty)
    doc = {"tag": tag, "sha256": sha, "link": VT_GUI % sha if sha else "", "verified": ok, "why": why}
    if not ok:
        return False, doc
    if not key:
        doc.update(state="failed", verdict="no VirusTotal key (the repository secret VIRUSTOTAL_API_KEY)")
        return False, doc
    state, text, stats = "waiting", "", {}
    for n in range(max(1, tries)):
        state, text, stats = vt_report(sha, key, _override(clone, tag))
        if state != "waiting":
            break
        if n + 1 < tries:
            time.sleep(wait_s)
    doc.update(state=state, verdict=text, stats=stats)
    return state == "passed", doc


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) == 2 and args[0] == "move":
        out = move(args[1])
        print(json.dumps(out, sort_keys=True))
        # 3.36.8: waiting moved nothing and is no failure (the next check looks again)
        return 0 if out.get("status") in ("moved", "current", "waiting") else 1
    if len(args) in (3, 5) and args[0] in ("ci-scan", "archive-check") and (len(args) == 3 or args[3] == "--out"):
        if args[0] == "archive-check":
            ok, doc = archive_check(args[1], args[2])
        else:
            ok, doc = ci_scan(args[1], args[2], os.environ.get("VIRUSTOTAL_API_KEY", "").strip())
        if len(args) == 5:
            with open(args[4], "w", encoding="utf-8", newline="\n") as fh:
                json.dump(dict(doc, ok=ok), fh, indent=1)
        print(json.dumps(dict(doc, ok=ok), sort_keys=True))
        return 0 if ok else 1
    sys.stderr.write("usage: python -m pa.release move <clone>\n"
                     "       python -m pa.release ci-scan <clone> <tag> [--out <file>]   (key: $VIRUSTOTAL_API_KEY)\n"
                     "       python -m pa.release archive-check <clone> <tag> [--out <file>]\n")
    return 2


if __name__ == "__main__":
    sys.exit(main())
