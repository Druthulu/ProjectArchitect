"""3.33.2 (GitHub #22): PA3 runs in a terminal only. A Claude desktop app session
(``CLAUDE_CODE_ENTRYPOINT=claude-desktop``) only records at its start: no update check, install, ladder
or project work (the mod answers its messages).  Uses test_hooks' temp ledger and fake home.
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from test_hooks import LedgerCase  # noqa: E402

from pa import accounts, hooks  # noqa: E402

SID = "desktop-0001"


class DesktopAppTest(LedgerCase):

    def setUp(self):
        super().setUp()
        accounts.auth_status = self._auth
        self._old = os.environ.get("CLAUDE_CODE_ENTRYPOINT")
        os.environ["CLAUDE_CODE_ENTRYPOINT"] = "claude-desktop"
        with open(os.path.join(self.root, ".claude", "pa.json"), "w", encoding="utf-8") as fh:
            json.dump({"pa_version": "3.0.0", "project": "hooks-test", "mod": "on"}, fh)

    def tearDown(self):
        if self._old is None:
            os.environ.pop("CLAUDE_CODE_ENTRYPOINT", None)
        else:
            os.environ["CLAUDE_CODE_ENTRYPOINT"] = self._old
        super().tearDown()

    def test_detects_only_the_desktop_app(self):
        self.assertTrue(hooks.desktop_app())
        for value in ("cli", "claude-vscode", "sdk-cli", ""):
            os.environ["CLAUDE_CODE_ENTRYPOINT"] = value
            self.assertFalse(hooks.desktop_app(), value)

    def test_session_start_only_records(self):
        from pa.hooks import session_start

        inp = {"session_id": SID, "cwd": self.root, "source": "startup",
               "transcript_path": os.path.join(self.projects, "slug", SID + ".jsonl")}
        self.assertIsNone(session_start.run(inp, self.cfg))
        mod = os.path.join(self.root, ".run", "mod")
        self.assertFalse(os.path.exists(os.path.join(mod, "hook.json")))
        self.assertFalse(os.path.exists(os.path.join(mod, "start-check.json")))
        self.assertEqual(self.rows("SELECT COUNT(*) FROM sessions WHERE session_id=?", (SID,)), [(1,)])
        self.assertEqual(self.toasts, [])


if __name__ == "__main__":
    unittest.main()
