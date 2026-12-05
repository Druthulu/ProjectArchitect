"""tools/pa3_update.py: the allow-listed `update pa3` wrapper (3.10 T20).

Temp root and temp CLAUDE_CONFIG_DIR; nothing runs, nothing touches ``~/.claude``.
"""

import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from pa import paths  # noqa: E402

_spec = importlib.util.spec_from_file_location("pa3_update", os.path.join(HERE, "tools", "pa3_update.py"))
upd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(upd)


def fwd(p):
    return p.replace("\\", "/")


class Pa3UpdateTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="pa3-update-")
        self.root = os.path.join(self.dir, "proj")
        self.cfg = os.path.join(self.dir, "cfg")
        os.makedirs(os.path.join(self.root, ".claude"))
        os.makedirs(os.path.join(self.cfg, "pa3-src"))
        with open(os.path.join(self.root, ".claude", "pa.json"), "w", encoding="utf-8") as fh:
            json.dump({"python": "/x/py"}, fh)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def run_main(self, *argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = upd.main(list(argv), root=self.root, config_dir=self.cfg)
        return rc, buf.getvalue()

    def test_steps_exact(self):
        clone = fwd(os.path.join(self.cfg, "pa3-src"))
        inst = "%s/project-architect-3.0/pa_install.py" % clone
        self.assertEqual(upd.steps(self.root, self.cfg, "/p/pa3"), [
            ["/x/py", "/p/pa3/pa_ledger.py", "release", "move", clone],   # 3.36: the installed copy's release check
            ["/x/py", inst, "--root", "--yes"],
            ["/x/py", inst, "--project", fwd(self.root), "--yes"]])

    def test_record_names_the_installed_version(self):
        """3.36.2 (bfm): "from X to Y" is the installed package's version, not the changelog heading (3.36 under
        3.36.1); a record with no installed version keeps its phase."""
        rec = os.path.join(self.root, ".claude", "pa3-managed.json")
        with open(rec, "w", encoding="utf-8") as fh:
            json.dump({"phase": "3.36", "upstream_version": "3.36.1", "git": "22ebc6d6"}, fh)
        self.assertEqual(upd._record(self.root), {"phase": "3.36.1", "git": "22ebc6d6"})
        with open(rec, "w", encoding="utf-8") as fh:
            json.dump({"phase": "3.35.3", "git": "2af5af06"}, fh)
        self.assertEqual(upd._record(self.root)["phase"], "3.35.3")

    def test_dry_run_prints_three_steps(self):
        rc, out = self.run_main("--dry-run")
        self.assertEqual(rc, 0, out)
        lines = out.splitlines()
        self.assertTrue(lines[0].startswith("pa3_update: dry-run (root %s, clone " % fwd(self.root)), out)
        self.assertEqual([ln.split(": ")[1] for ln in lines[1:]], ["1/3", "2/3", "3/3"], out)
        self.assertIn("pa_ledger.py release move", lines[1])         # 3.36: was git pull --ff-only
        self.assertTrue(lines[3].endswith("--project %s --yes" % fwd(self.root)), out)

    def test_no_pa_json_exits_2(self):
        os.remove(os.path.join(self.root, ".claude", "pa.json"))
        rc, out = self.run_main("--dry-run")
        self.assertEqual(rc, 2)
        self.assertIn("is not a PA3 project (no .claude/pa.json)", out)

    def test_no_clone_exits_2(self):
        shutil.rmtree(os.path.join(self.cfg, "pa3-src"))
        rc, out = self.run_main("--dry-run")
        self.assertEqual(rc, 2)
        self.assertIn("no package clone at ", out)

    def _write(self, rel, text):
        path = os.path.join(self.dir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def test_refusals_i48(self):
        """3.24 T4: step 2 refuses a clone below the installed root; step 3 one below the record."""
        clone = os.path.join(self.cfg, "pa3-src")
        pa3 = os.path.join(self.dir, "pa3")
        self._write("cfg/pa3-src/project-architect-3.0/VERSION", "3.23\n")
        self._write("pa3/VERSION", "version: 3.24\ngit: abc\n")
        why = upd.refusal(2, self.root, clone, pa3)
        self.assertEqual(why, "pa3_update: refused: the clone holds PA3 3.23, below the installed PA3 (%s) at "
                              "3.24; PA3 never installs older code" % fwd(pa3))
        self._write("pa3/VERSION", "version: 3.23\ngit: abc\n")          # equal versions are fine
        self.assertIsNone(upd.refusal(2, self.root, clone, pa3))
        self._write("proj/.claude/pa3-managed.json", json.dumps({"upstream_version": "3.23.1"}))
        self.assertIn("below this project's record at 3.23.1", upd.refusal(3, self.root, clone, pa3))
        self._write("proj/.claude/pa3-managed.json", json.dumps({"upstream_version": "3.22"}))
        self.assertIsNone(upd.refusal(3, self.root, clone, pa3))

    def test_main_stops_before_the_root_step(self):
        """The refusal runs after the pull and before step 2; nothing after it runs."""
        from unittest import mock
        self._write("cfg/pa3-src/project-architect-3.0/VERSION", "3.23\n")
        self._write("pa3/VERSION", "version: 3.24\n")
        ran = []
        with mock.patch.object(upd.subprocess, "run",
                               lambda cmd, cwd=None, **kw: ran.append(cmd) or mock.Mock(returncode=0, stdout="",
                                                                                        stderr="")):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = upd.main([], root=self.root, config_dir=self.cfg, pa3_dir=os.path.join(self.dir, "pa3"))
        self.assertEqual(rc, 2, buf.getvalue())
        self.assertEqual([c[2:4] for c in ran], [["release", "move"]])   # 3.36: step 1 is the release check
        self.assertIn("pa3_update: refused:", buf.getvalue())

    def test_detach(self):
        """3.24 T7b: --detach writes the running marker, starts the same run detached, exits 0; 3 while locked."""
        started = []
        upd._SPAWNER = lambda argv, cwd: started.append((argv, cwd))
        try:
            rc, out = self.run_main("--detach")
            self.assertEqual(rc, 0, out)
            self.assertEqual(started, [([sys.executable, os.path.abspath(upd.__file__)], self.root)])
            with open(os.path.join(self.root, ".run", "mod", "update.json"), encoding="utf-8") as fh:
                m = json.load(fh)
            self.assertEqual((m["state"], m["mode"], m["by"]), ("running", "update", "detach"))
            self._write("proj/.run/mod/update.lock", "1\n")
            rc, out = self.run_main("--detach")
            self.assertEqual(rc, 3, out)
            self.assertIn("another update is running", out)
            self.assertEqual(len(started), 1)
        finally:
            upd._SPAWNER = None

    def test_steps_and_detached_run_in_utf8_mode(self):
        """3.33.4 (GitHub #23): every step and the detached run get PYTHONUTF8=1; a run that breaks off ends its
        marker with rc 1, never "done rc 0"."""
        from unittest import mock
        envs = []

        def fake_run(cmd, cwd=None, **kw):
            envs.append(kw.get("env") or {})
            if len(envs) == 2:
                raise UnicodeEncodeError("charmap", "\ufffd", 0, 1, "character maps to <undefined>")
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch.object(upd.subprocess, "run", fake_run):
            with self.assertRaises(UnicodeEncodeError):
                self.run_main()
        self.assertEqual([e.get("PYTHONUTF8") for e in envs], ["1", "1"])
        with open(os.path.join(self.root, ".run", "mod", "update.json"), encoding="utf-8") as fh:
            m = json.load(fh)
        self.assertEqual((m["state"], m["rc"]), ("done", 1))
        self.assertFalse(os.path.exists(os.path.join(self.root, ".run", "mod", "update.lock")))
        started = []
        with mock.patch.object(upd.subprocess, "Popen", lambda argv, **kw: started.append(kw)):
            rc, out = self.run_main("--detach")
        self.assertEqual(rc, 0, out)
        self.assertEqual(started[0]["env"].get("PYTHONUTF8"), "1")

    def test_utf8_env_makes_a_childs_piped_output_utf8(self):
        """3.33.4: a child Python under utf8_env() writes a path outside cp1252 to a pipe as UTF-8 (on Windows the
        default is the ANSI code page, strict: the installer broke on such a path)."""
        import subprocess
        path = "C:/Users/\u0141ukasz D\u00e9 Dupont/.claude/pa3"
        r = subprocess.run([sys.executable, "-c", "import sys; print(sys.argv[1])", path], capture_output=True,
                           encoding="utf-8", errors="strict", env=upd.utf8_env())
        self.assertEqual((r.returncode, r.stdout.strip()), (0, path), r.stderr)

    def test_repair_step_reads_a_clone_source(self):
        """3.32.19: VERSION ``source:`` names the clone (every install from it) or the package; both reinstall."""
        pa3 = os.path.join(self.dir, "pa3")
        clone = fwd(os.path.join(self.cfg, "pa3-src"))
        self._write("cfg/pa3-src/project-architect-3.0/pa_install.py", "")
        self._write("cfg/pa3-src/project-architect-3.0/VERSION", "3.32.19\n")
        for source in (clone, clone + "/project-architect-3.0"):
            self._write("pa3/VERSION", "version: 3.32.19\ngit: abc\nsource: %s\n" % source)
            cmd, why = upd.repair_step(self.root, pa3)
            self.assertIsNone(why, source)
            self.assertEqual(cmd, ["/x/py", clone + "/project-architect-3.0/pa_install.py", "--root", "--no-clone",
                                   "--yes"])
        self._write("pa3/VERSION", "version: 3.32.19\nsource: %s\n" % fwd(os.path.join(self.dir, "nowhere")))
        self.assertIn("no installed release to reinstall", upd.repair_step(self.root, pa3)[1])

    def test_refused_run_ends_a_running_marker_only(self):
        """3.32.19: a refused run behind a running marker writes it done (exit 2) and the reason to update.log; with
        no running marker, a held lock, --dry-run or --detach, the marker is left as it is."""
        pa3 = os.path.join(self.dir, "pa3")
        self._write("pa3/VERSION", "version: 3.32.19\nsource: %s\n" % fwd(os.path.join(self.dir, "nowhere")))
        marker = os.path.join(self.root, ".run", "mod", "update.json")
        running = json.dumps({"state": "running", "mode": "repair", "at": 1.0, "by": "hook"})

        def run(*argv):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                return upd.main(list(argv), root=self.root, config_dir=self.cfg, pa3_dir=pa3)

        def state():
            with open(marker, encoding="utf-8") as fh:
                return json.load(fh)

        for argv in (["--repair", "--dry-run"], ["--repair", "--detach"]):
            self._write("proj/.run/mod/update.json", running)
            self.assertEqual(run(*argv), 2)
            self.assertEqual(state()["state"], "running", argv)
        self._write("proj/.run/mod/update.lock", "1\n")         # another run holds it: its marker
        self.assertEqual(run("--repair"), 2)
        self.assertEqual(state()["state"], "running")
        os.remove(os.path.join(self.root, ".run", "mod", "update.lock"))
        self.assertEqual(run("--repair"), 2)
        m = state()
        self.assertEqual((m["state"], m["mode"], m["rc"], m["log"]), ("done", "repair", 2, ".run/mod/update.log"))
        with open(os.path.join(self.root, ".run", "mod", "update.log"), encoding="utf-8") as fh:
            self.assertIn("pa3_update: --repair: no installed release to reinstall", fh.read())
        done = json.dumps({"state": "done", "mode": "update", "rc": 0, "at": 2.0})
        self._write("proj/.run/mod/update.json", done)         # nobody waits: a refused run by hand leaves it
        self.assertEqual(run("--repair"), 2)
        self.assertEqual(state(), json.loads(done))
        shutil.rmtree(os.path.join(self.cfg, "pa3-src"))       # the update's own refusal (no clone) too
        self._write("proj/.run/mod/update.json", running)
        self.assertEqual(run(), 2)
        self.assertEqual((state()["state"], state()["mode"], state()["rc"]), ("done", "update", 2))

    def test_marker_write_retries_the_replace_then_writes_in_place(self):
        """3.36.4 (SB, 2026-12-04): a replace that fails while a reader holds the marker is retried; when every try
        fails the marker is written in place, so a finished run never stays ``running``."""
        from unittest import mock
        marker = os.path.join(self.root, "update.json")
        self._write("proj/update.json", '{"state": "running"}')
        real, calls = os.replace, []

        def flaky(src, dst):
            calls.append(dst)
            if len(calls) < 4:
                raise PermissionError(13, "in use")
            real(src, dst)

        with mock.patch.object(upd.os, "replace", flaky), mock.patch.object(upd.time, "sleep"):
            upd._write_marker(marker, {"state": "done", "rc": 0})
        self.assertEqual(len(calls), 4)
        with open(marker, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["state"], "done")
        self.assertFalse(os.path.exists(marker + ".tmp"))

        def never(src, dst):
            raise PermissionError(13, "in use")

        with mock.patch.object(upd.os, "replace", never), mock.patch.object(upd.time, "sleep") as slept:
            upd._write_marker(marker, {"state": "done", "rc": 2})
        self.assertEqual(slept.call_count, upd.REPLACE_TRIES - 1)
        with open(marker, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["rc"], 2)
        self.assertFalse(os.path.exists(marker + ".tmp"))

    @unittest.skipUnless(os.name == "nt", "Windows: a replace over a file another handle holds open")
    def test_marker_write_outlasts_a_reader_on_windows(self):
        import threading
        marker = os.path.join(self.root, "update.json")
        self._write("proj/update.json", '{"state": "running"}')
        fh = open(marker, encoding="utf-8")       # Python's open shares no delete: the statusline's read
        threading.Timer(0.4, fh.close).start()
        upd._write_marker(marker, {"state": "done", "rc": 0})
        with open(marker, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["state"], "done")

    def test_clone_matches_package_clone_dir(self):
        old = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = self.cfg
        try:
            self.assertEqual(upd.clone_dir(), paths.package_clone_dir())
        finally:
            if old is None:
                os.environ.pop("CLAUDE_CONFIG_DIR", None)
            else:
                os.environ["CLAUDE_CONFIG_DIR"] = old


if __name__ == "__main__":
    unittest.main()
