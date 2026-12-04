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
        rf.sign(self.up, "3.41.0", msg=rf.message("3.41.0", "override: one engine's heuristic, checked by hand"))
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

    def test_sources_compare_loosely(self):
        self.assertTrue(release.same_source("https://github.com/Druthulu/ProjectArchitect.git",
                                            "https://GitHub.com/Druthulu/ProjectArchitect/"))
        self.assertTrue(release.same_source(self.up + "/", self.up.replace("\\", "/")))
        self.assertFalse(release.same_source("https://github.com/someone/ProjectArchitect.git", release.UPDATE_URL))
        if os.name == "nt":
            self.assertTrue(release.same_source("Z:/Storage/git/X", "z:\\storage\\git\\X"))


if __name__ == "__main__":
    unittest.main()
