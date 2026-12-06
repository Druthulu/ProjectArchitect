"""3.36: pa/release.py, the signed-release check: the newest ``vX.Y.Z`` tag must carry a good signature by a pinned
key (here the fixture key the developer file adds), the VirusTotal release line and a matching VERSION; never an
older tag instead; the clone fetches only from PA3's source."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from pa import release  # noqa: E402
import release_fixture as rf  # noqa: E402


def git(cwd, *args):
    return subprocess.run(["git", "-C", cwd] + list(args), capture_output=True, text=True, check=True).stdout


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pa3-release-")
        self.up = os.path.join(self.tmp, "upstream")
        self.cfg = os.path.join(self.tmp, "home", ".claude")
        os.makedirs(os.path.join(self.up, "project-architect-3.0"))
        git(self.tmp, "init", "-q", self.up)
        self.commit("3.40.0")
        rf.sign(self.up, "3.40.0")
        self.clone = os.path.join(self.cfg, "pa3-src")
        os.makedirs(self.cfg)
        subprocess.run(["git", "clone", "-q", self.up, self.clone], check=True, capture_output=True)
        rf.trust(self.cfg, self.up)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def commit(self, version):
        with open(os.path.join(self.up, "project-architect-3.0", "VERSION"), "w") as fh:
            fh.write(version + "\n")
        git(self.up, "add", "-A")
        git(self.up, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "release " + version)

    def test_pinned_keys_and_the_constant_source(self):
        text = release.allowed_signers(os.path.join(self.tmp, "nobody"))
        self.assertEqual(text.count('namespaces="git" ssh-ed25519 '), 2)
        self.assertEqual(release.expected_source(os.path.join(self.tmp, "nobody")), release.UPDATE_URL)
        self.assertEqual(release.expected_source(self.cfg), self.up.replace("\\", "/"))

    def test_the_newest_signed_release_verifies_and_move_checks_it_out(self):
        out = release.move(self.clone, self.cfg)     # the fresh clone already sits on the release's commit
        self.assertEqual((out["status"], out["tag"], out["version"]), ("current", "v3.40.0", "3.40.0"))
        self.assertEqual(release.head(self.clone), git(self.up, "rev-parse", "v3.40.0^{commit}").strip())
        self.commit("3.40.1")                       # a new release upstream
        rf.sign(self.up, "3.40.1")
        out = release.move(self.clone, self.cfg)
        self.assertEqual((out["status"], out["version"]), ("moved", "3.40.1"))

    def test_an_older_pa3s_pull_still_works_on_the_clone(self):
        """A project on PA3 3.35 or older updates with `git pull --ff-only` on this clone: after a move the branch
        `main` follows the release tag, so that pull is a no-op (it failed on a detached HEAD), even with the source's
        main elsewhere and a newer release out."""
        self.commit("3.40.1")                       # the source's main moves on (a bench commit, the work branch)
        self.commit("3.41.0")
        rf.sign(self.up, "3.41.0")
        out = release.move(self.clone, self.cfg)
        self.assertEqual(out["status"], "moved")
        self.assertEqual(git(self.clone, "symbolic-ref", "--short", "HEAD").strip(), "main")
        self.commit("3.41.1")                       # main moves past the release
        r = subprocess.run(["git", "-C", self.clone, "pull", "--ff-only"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(release.head(self.clone), out["commit"])
        self.assertEqual(release.move(self.clone, self.cfg)["status"], "current")

    def test_main_tip_alone_is_never_taken(self):
        self.commit("3.40.1")                       # a commit on main with no release tag (a bench commit)
        out = release.move(self.clone, self.cfg)
        self.assertEqual(out["version"], "3.40.0")
        self.assertNotEqual(release.head(self.clone), git(self.up, "rev-parse", "HEAD").strip())

    def test_an_unsigned_newest_tag_is_refused_never_an_older_one(self):
        self.commit("3.41.0")
        rf.unsigned(self.up, "3.41.0")
        before = release.head(self.clone)
        out = release.move(self.clone, self.cfg)
        self.assertEqual(out["status"], "refused")
        self.assertIn("v3.41.0 did not verify as a PA3 release (it is not signed)", out["why"])
        self.assertEqual(release.head(self.clone), before)      # nothing changed

    def test_a_withdrawn_tag_leaves_the_clone_too(self):
        """The clone mirrors the source's tags (--prune-tags): a bad tag deleted there stops blocking."""
        self.commit("3.41.0")
        rf.unsigned(self.up, "3.41.0")
        self.assertEqual(release.move(self.clone, self.cfg)["status"], "refused")
        git(self.up, "tag", "-d", "v3.41.0")
        out = release.move(self.clone, self.cfg)
        self.assertEqual((out["status"], out["version"]), ("current", "3.40.0"))
        self.assertEqual(git(self.clone, "tag", "--list", "v3.41.0").strip(), "")

    def test_a_tag_signed_by_another_key_is_refused(self):
        os.remove(os.path.join(self.cfg, "pa3-developer.json"))
        with open(os.path.join(self.cfg, "pa3-developer.json"), "w") as fh:
            json.dump({"source": self.up}, fh)                  # the source, but not the fixture key
        out = release.move(self.clone, self.cfg)
        self.assertEqual(out["status"], "refused")
        self.assertIn("did not verify as a PA3 release", out["why"])

    def test_no_virustotal_line_or_a_wrong_version_is_refused(self):
        self.commit("3.41.0")
        rf.sign(self.up, "3.41.0", msg="Project Architect 3.0, version 3.41.0\n")
        out = release.move(self.clone, self.cfg)
        self.assertEqual(out["why"], "v3.41.0 is signed but carries no VirusTotal release line")
        rf.sign(self.up, "3.42.0")                              # the tree's VERSION says 3.41.0
        out = release.move(self.clone, self.cfg)
        self.assertEqual(out["why"], "v3.42.0's VERSION does not match its name")

    def test_an_override_verdict_is_a_release_line(self):
        self.commit("3.41.0")
        rf.sign(self.up, "3.41.0", msg=rf.message("3.41.0", "override: one engine's heuristic, checked by hand",
                                                  rf.archive(self.up, "3.41.0")))
        self.assertEqual(release.move(self.clone, self.cfg)["status"], "moved")

    def test_a_wrong_origin_is_refused_before_any_fetch(self):
        git(self.clone, "remote", "set-url", "origin", os.path.join(self.tmp, "elsewhere"))
        out = release.move(self.clone, self.cfg)
        self.assertEqual(out["status"], "refused")
        self.assertIn("the PA3 clone's origin is", out["why"])
        self.assertTrue(release.reset_origin(self.clone, self.cfg))
        self.assertEqual(release.move(self.clone, self.cfg)["status"], "current")

    def test_an_unreachable_source_is_offline(self):
        gone = os.path.join(self.tmp, "gone")
        git(self.clone, "remote", "set-url", "origin", gone)
        with open(os.path.join(self.cfg, "pa3-developer.json"), "w") as fh:
            json.dump({"source": gone, "signers": [rf.key()[1]]}, fh)
        self.assertEqual(release.move(self.clone, self.cfg)["status"], "offline")

    # ------------------------------------------------------------------ 3.36.8: the archive and the public scan

    def test_a_signed_hash_that_is_not_the_archive_is_refused(self):
        self.commit("3.41.0")
        rf.sign(self.up, "3.41.0", msg=rf.message("3.41.0"))   # signed, but the hash of no archive
        out = release.move(self.clone, self.cfg)
        self.assertEqual(out["status"], "refused")
        self.assertIn("v3.41.0's archive does not match its signed hash", out["why"])
        ok, doc = release.archive_check(self.up, "v3.41.0")
        self.assertFalse(ok)
        # the wiki's release table alone skips the rebuild (releases before 3.36.8 were scanned compressed)
        self.assertEqual(release.verify(self.up, "v3.41.0", self.cfg, archive=False), (True, ""))
        self.assertEqual(doc["rebuilt"], rf.archive(self.up, "3.41.0"))

    def test_the_archive_is_the_uncompressed_zip_and_the_same_on_every_call(self):
        a = release.archive_sha256(self.up, "v3.40.0", "3.40.0")
        self.assertRegex(a, r"^[0-9a-f]{64}$")
        self.assertEqual(release.archive_sha256(self.up, "v3.40.0", "3.40.0"), a)
        data = release.archive_bytes(self.up, "v3.40.0", "3.40.0")
        self.assertEqual(data[:2], b"PK")
        self.assertIn(b"ProjectArchitect-3.40.0/project-architect-3.0/VERSION", data)
        self.assertIn(b"3.40.0\n", data)                        # stored, not compressed
        self.assertTrue(release.archive_check(self.up, "v3.40.0")[0])
        self.assertEqual(release.archive_sha256(self.up, "v9.9.9", "9.9.9"), "")

    def test_the_archive_is_the_same_in_every_time_zone(self):
        """3.36.9: zip timestamps are git's localtime: the archive pins UTC, so any zone rebuilds one hash (3.36.8
        was signed in Mountain time and refused everywhere else, GitHub's runners included)."""
        before = os.environ.get("TZ")
        hashes = set()
        try:
            for tz in ("MST7MDT", "JST-9", "UTC0", "NZST-12", "HST10"):
                os.environ["TZ"] = tz
                hashes.add(release.archive_sha256(self.up, "v3.40.0", "3.40.0"))
        finally:
            if before is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = before
        self.assertEqual(len(hashes), 1, hashes)
        self.assertNotIn("", hashes)

    def user_machine(self):
        """A user's machine: no developer source (the fixture key only), so the public scan counts."""
        with open(os.path.join(self.cfg, "pa3-developer.json"), "w") as fh:
            json.dump({"signers": [rf.key()[1]]}, fh)
        git(self.clone, "remote", "set-url", "origin", release.UPDATE_URL)

    def fake_github(self, jobs, head_branch="v3.40.0", calls=None):
        """``release._http_json`` answering the workflow runs and the run's jobs."""
        commit = git(self.up, "rev-parse", "v3.40.0^{commit}").strip()

        def http(url, headers=None, timeout=None):
            if calls is not None:
                calls.append(url)
            if "/actions/workflows/" in url:
                return 200, {"workflow_runs": [{"id": 7, "head_sha": commit, "head_branch": head_branch,
                                                "status": "completed", "html_url": "run7"}]}, ""
            if url.endswith("/actions/runs/7/jobs"):
                return 200, {"jobs": jobs}, ""
            return 404, None, "HTTP 404"
        return http

    def test_a_user_takes_a_release_only_once_its_public_scan_passed(self):
        self.user_machine()
        orig = release._http_json
        try:
            release._http_json = self.fake_github([{"name": "release scan", "status": "in_progress"}])
            rel = release.newest(self.clone, self.cfg)
            self.assertEqual(set(rel), {"waiting", "tag"})       # no commit: nothing to take yet
            self.assertIn("its public release scan is still running", rel["waiting"])
            self.assertEqual(release.move(self.clone, self.cfg, fetch_first=False)["status"], "waiting")
            release._http_json = self.fake_github([{"name": "release scan", "status": "completed",
                                                    "conclusion": "failure", "html_url": "job9"}])
            rel = release.newest(self.clone, self.cfg)
            self.assertEqual(rel["refused"], "v3.40.0: its public release scan did not pass (job9)")
            self.assertIs(rel["scan"], True)                    # 3.36.10: a release that passes fixes it
            calls = []
            release._http_json = self.fake_github([{"name": "release scan", "status": "completed",
                                                    "conclusion": "success"}], calls=calls)
            self.assertEqual(release.newest(self.clone, self.cfg)["version"], "3.40.0")
            self.assertEqual(len(calls), 2)
            self.assertEqual(release.newest(self.clone, self.cfg)["version"], "3.40.0")
            self.assertEqual(len(calls), 2)                     # remembered for this commit: asked once
        finally:
            release._http_json = orig

    def test_a_run_for_another_ref_or_without_the_scan_job_counts_for_nothing(self):
        self.user_machine()
        orig = release._http_json
        try:
            release._http_json = self.fake_github([{"name": "release scan", "status": "completed",
                                                    "conclusion": "success"}], head_branch="main")
            self.assertIn("has not run yet", release.newest(self.clone, self.cfg)["waiting"])
            release._http_json = self.fake_github([{"name": "python", "status": "completed", "conclusion": "success"}])
            self.assertIn("has not run yet", release.newest(self.clone, self.cfg)["waiting"])
            release._http_json = lambda url, headers=None, timeout=None: (0, None, "no network")
            self.assertIn("GitHub did not answer (no network)", release.newest(self.clone, self.cfg)["waiting"])
        finally:
            release._http_json = orig

    def test_the_developers_machine_skips_only_the_public_scan(self):
        orig = release._http_json
        try:
            release._http_json = lambda url, headers=None, timeout=None: self.fail("no lookup on his machine")
            self.assertEqual(release.newest(self.clone, self.cfg)["version"], "3.40.0")
        finally:
            release._http_json = orig

    def test_a_users_own_virustotal_key_reads_the_report_too(self):
        self.user_machine()
        sha = rf.archive(self.up, "3.40.0", "v3.40.0")
        orig, env = release._http_json, os.environ.get(release.VT_KEY_ENV)
        github = self.fake_github([{"name": "release scan", "status": "completed", "conclusion": "success"}])
        seen = {}

        def vt(stats):
            def http(url, headers=None, timeout=None):
                if url.startswith("https://www.virustotal.com/"):
                    seen.update(url=url, key=(headers or {}).get("x-apikey"))
                    return 200, {"data": {"attributes": {"last_analysis_stats": stats}}}, ""
                return github(url, headers, timeout)
            return http
        try:
            os.environ[release.VT_KEY_ENV] = "user-key"
            release._http_json = vt({"malicious": 2, "undetected": 60})
            self.assertEqual(release.newest(self.clone, self.cfg)["refused"],
                             "v3.40.0: VirusTotal, read with your own key: 2/62 engines flagged it")
            self.assertEqual(seen, {"url": release.VT_API % sha, "key": "user-key"})
            release._http_json = vt({"malicious": 0, "undetected": 63, "harmless": 1})
            self.assertEqual(release.newest(self.clone, self.cfg)["version"], "3.40.0")
        finally:
            release._http_json = orig
            if env is None:
                os.environ.pop(release.VT_KEY_ENV, None)
            else:
                os.environ[release.VT_KEY_ENV] = env

    def test_ci_scan_verifies_against_the_pinned_keys_and_reads_virustotal(self):
        sha = rf.archive(self.up, "3.40.0", "v3.40.0")
        orig = release._http_json
        try:
            ok, doc = release.ci_scan(self.up, "v3.40.0", "ci-key", tries=1)
            self.assertFalse(ok)                                # the fixture key is no pinned key
            self.assertIn("did not verify as a PA3 release", doc["why"])
            with unittest.mock.patch.object(release, "SIGNERS", release.SIGNERS + (("pa3-test", rf.key()[1].split(" ", 2)[2]),)):
                release._http_json = lambda url, headers=None, timeout=None: (
                    200, {"data": {"attributes": {"last_analysis_stats": {"undetected": 64}}}}, "")
                ok, doc = release.ci_scan(self.up, "v3.40.0", "ci-key", tries=1)
                self.assertTrue(ok, doc)
                self.assertEqual((doc["sha256"], doc["verdict"], doc["link"]),
                                 (sha, "clean (0/64)", release.VT_GUI % sha))
                ok, doc = release.ci_scan(self.up, "v3.40.0", "", tries=1)
                self.assertFalse(ok)
                self.assertIn("no VirusTotal key", doc["verdict"])
                release._http_json = lambda url, headers=None, timeout=None: (404, None, "HTTP 404")
                ok, doc = release.ci_scan(self.up, "v3.40.0", "ci-key", tries=1)
                self.assertEqual((ok, doc["verdict"]), (False, "VirusTotal has no report on the archive %s" % sha[:12]))
        finally:
            release._http_json = orig

    def test_a_signed_override_passes_said_as_such(self):
        self.assertEqual(release.vt_verdict({"malicious": 1, "undetected": 63}, "checked by hand"),
                         ("passed", "override: checked by hand (1/64 flagged)"))
        self.assertEqual(release.vt_verdict({"suspicious": 1, "undetected": 63})[0], "failed")
        self.assertEqual(release.vt_verdict({})[0], "waiting")

    def test_waiting_moves_nothing_and_is_no_failure_for_the_update(self):
        self.assertEqual(release.move(self.clone, self.cfg)["status"], "current")   # on v3.40.0, following it
        self.assertTrue(release.follows_release(self.clone))
        self.commit("3.40.1")
        rf.sign(self.up, "3.40.1")
        git(self.clone, "fetch", "-q", "--tags", "origin")
        self.user_machine()
        before = release.head(self.clone)
        orig = release._http_json
        try:
            release._http_json = lambda url, headers=None, timeout=None: (200, {"workflow_runs": []}, "")
            out = release.move(self.clone, self.cfg, fetch_first=False)
            self.assertEqual((out["status"], out["tag"]), ("waiting", "v3.40.1"))
            self.assertEqual(release.head(self.clone), before)            # still on v3.40.0
            self.assertTrue(release.follows_release(self.clone))           # so the installer stays on it
            with unittest.mock.patch.object(release, "move", return_value=out):
                with unittest.mock.patch("sys.stdout"):
                    self.assertEqual(release.main(["move", self.clone]), 0)
        finally:
            release._http_json = orig
        self.assertEqual(release.main(["bogus"]), 2)

    def test_sources_compare_loosely(self):
        self.assertTrue(release.same_source("https://github.com/Druthulu/ProjectArchitect.git",
                                            "https://GitHub.com/Druthulu/ProjectArchitect/"))
        self.assertTrue(release.same_source(self.up + "/", self.up.replace("\\", "/")))
        self.assertFalse(release.same_source("https://github.com/someone/ProjectArchitect.git", release.UPDATE_URL))
        if os.name == "nt":
            self.assertTrue(release.same_source("Z:/Storage/git/X", "z:\\storage\\git\\X"))


if __name__ == "__main__":
    unittest.main()
