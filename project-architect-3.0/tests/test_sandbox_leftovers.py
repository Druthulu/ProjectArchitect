"""pa/install/sandbox_leftovers.py (3.36.14): what Claude Code's Linux sandbox left where external coders ran goes once.

Each test builds a scratch git repository with Claude Code's list in .git/info/exclude, as bfm's and a fresh
repository's were after external coders ran with the subprocess scrub on.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_PA3 = os.path.dirname(_HERE)
if _PA3 not in sys.path:
    sys.path.insert(0, _PA3)

from pa.install import sandbox_leftovers as sl  # noqa: E402

HEAD = "# claude-code scrub-mode stubs\n"
LIST = HEAD + "".join("/%s\n" % n for n in ("bunfig.toml", "package.json", ".npmrc", ".gitmodules", "yarn.lock",
                                            ".env", ".env.local"))
TOP = "# git ls-files --others --exclude-from=.git/info/exclude\n# claude-code-runtime\n**/.claude/worktrees/\n"


class _Repo(unittest.TestCase):
    def setUp(self):
        self.proj = os.path.realpath(tempfile.mkdtemp(prefix="pa3-leftovers-"))
        subprocess.run(["git", "init", "-q"], cwd=self.proj, check=True)
        self.exclude = os.path.join(self.proj, ".git", "info", "exclude")

    def tearDown(self):
        shutil.rmtree(self.proj, ignore_errors=True)

    def w(self, rel, text=""):
        path = os.path.join(self.proj, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:        # bytes as given: no newline translation on Windows
            fh.write(text.encode("utf-8"))

    def read_exclude(self):
        with open(self.exclude, "rb") as fh:
            return fh.read()

    def there(self, rel):
        return os.path.lexists(os.path.join(self.proj, rel))


class CleanTest(_Repo):
    def test_the_placeholders_folders_and_lists_go_the_rest_stays(self):
        self.w(".git/info/exclude", TOP + "\n" + LIST + "\n" + LIST + "/my-notes.txt\n")
        for n in ("bunfig.toml", "package.json", "yarn.lock", ".env.local", ".npmrc"):
            self.w(n)                                   # Claude Code's empty placeholders
        self.w(".env", "KEY=1\n")                       # the project's own file of a listed name
        self.w("my-notes.txt")                          # the developer's own empty file, listed by the developer
        # a tracked empty file (-f: the list hides it from git, the trap a real package.json fell into)
        subprocess.run(["git", "add", "-f", ".npmrc"], cwd=self.proj, check=True)
        for d in ("node_modules/.bin", ".claude/.cc-writes"):
            os.makedirs(os.path.join(self.proj, d))
        self.w(".claude/commands/x.md", "x\n")          # never touched: a PA3 project's own folder
        gone = sl.clean(self.proj)
        self.assertEqual(gone, ["bunfig.toml", "package.json", "yarn.lock", ".env.local", "node_modules/.bin/",
                                "node_modules/", ".claude/.cc-writes/"])
        for kept in (".env", ".npmrc", "my-notes.txt", ".claude/commands/x.md"):
            self.assertTrue(self.there(kept), kept)
        self.assertEqual(self.read_exclude(), (TOP + "/my-notes.txt\n").encode())
        self.assertEqual(sl.clean(self.proj), [])       # once: the list is gone, nothing more to do

    def test_node_modules_holding_files_stays(self):
        self.w(".git/info/exclude", TOP + "\n" + LIST)
        os.makedirs(os.path.join(self.proj, "node_modules", ".bin"))
        self.w("node_modules/left-pad/index.js", "x\n")
        self.assertEqual(sl.clean(self.proj), ["node_modules/.bin/"])
        self.assertTrue(self.there("node_modules/left-pad/index.js"))
        self.assertEqual(self.read_exclude(), TOP.encode())

    def test_a_developers_line_right_under_the_list_ends_it(self):
        self.w(".git/info/exclude", TOP + "\n" + LIST + "/scratch.log\n")
        self.w("scratch.log")
        self.w("package.json")
        self.assertEqual(sl.clean(self.proj), ["package.json"])
        self.assertTrue(self.there("scratch.log"))
        self.assertEqual(self.read_exclude(), (TOP + "/scratch.log\n").encode())

    def test_crlf_lines_and_a_list_ending_the_file(self):
        self.w(".git/info/exclude", (TOP + "\n" + LIST).replace("\n", "\r\n"))
        self.w("package.json")
        self.assertEqual(sl.clean(self.proj), ["package.json"])
        self.assertEqual(self.read_exclude(), TOP.replace("\n", "\r\n").encode())

    def test_nothing_while_an_external_coder_runs(self):
        self.w(".git/info/exclude", TOP + "\n" + LIST)
        self.w("package.json")
        self.w(".run/mod/ext/T1.c1.json", json.dumps({"status": "running", "pid": os.getpid()}))
        before = self.read_exclude()
        self.assertEqual(sl.clean(self.proj), [])
        self.assertTrue(self.there("package.json"))
        self.assertEqual(self.read_exclude(), before)
        self.w(".run/mod/ext/T1.c1.json", json.dumps({"status": "done", "pid": os.getpid()}))
        self.assertEqual(sl.clean(self.proj), ["package.json"])

    def test_no_list_changes_nothing(self):
        self.w(".git/info/exclude", TOP)
        self.w("package.json")
        os.makedirs(os.path.join(self.proj, "node_modules", ".bin"))
        self.assertEqual(sl.clean(self.proj), [])
        self.assertTrue(self.there("package.json"))
        self.assertTrue(self.there("node_modules/.bin"))

    def test_no_repository_of_its_own(self):
        shutil.rmtree(os.path.join(self.proj, ".git"))
        self.w("package.json")
        self.assertEqual(sl.clean(self.proj), [])
        self.assertTrue(self.there("package.json"))


class SplitTest(unittest.TestCase):
    def test_names_once_each_in_order(self):
        names, rest = sl.split_lists((TOP + "\n" + LIST + "\n" + LIST).encode())
        self.assertEqual(names, ["bunfig.toml", "package.json", ".npmrc", ".gitmodules", "yarn.lock", ".env",
                                 ".env.local"])
        self.assertEqual(rest, TOP.encode())

    def test_no_list(self):
        self.assertEqual(sl.split_lists(TOP.encode()), ([], TOP.encode()))


if __name__ == "__main__":
    unittest.main()
