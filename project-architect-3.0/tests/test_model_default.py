"""3.37.1: pa.model_default: the user settings' ``model`` read and put back around the mod's own ``/model``."""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from pa import model_default  # noqa: E402


class ModelDefaultTest(unittest.TestCase):

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="pa3-model-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.file = os.path.join(self.dir, "settings.json")
        p = mock.patch.object(model_default.paths, "config_dir", return_value=self.dir)
        p.start()
        self.addCleanup(p.stop)

    def put(self, text):
        with open(self.file, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)

    def text(self):
        with open(self.file, encoding="utf-8", newline="") as fh:
            return fh.read()

    def run_it(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = model_default.main(list(args))
        return rc, out.getvalue().strip()

    def test_round_trip_keeps_every_other_key(self):
        doc = {"model": "opus", "effortLevel": "xhigh", "hooks": {"Stop": []}, "name": "é"}
        self.put(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        before = self.text()
        self.assertEqual(self.run_it("get"), (0, '{"model": "opus"}'))
        self.put(before.replace('"opus"', '"claude-opus-5-6[1m]"'))                 # what /model saves
        self.assertEqual(self.run_it("set", '"opus"'), (0, "OK"))
        self.assertEqual(self.text(), before)

    def test_none_before_is_none_after(self):
        self.assertEqual(self.run_it("get"), (0, '{"model": null}'))                 # no settings file
        self.put('{"model": "claude-opus-5-6[1m]", "a": 1}')
        self.assertEqual(self.run_it("set", "null"), (0, "OK"))
        self.assertEqual(json.loads(self.text()), {"a": 1})

    def test_an_equal_value_writes_nothing(self):
        self.put('{"model":"opus"}')                                               # not PA3's formatting
        self.assertEqual(self.run_it("set", '"opus"'), (0, "OK"))
        self.assertEqual(self.text(), '{"model":"opus"}')

    def test_a_broken_file_is_left_alone(self):
        for bad in ("{not json", "[1]"):
            self.put(bad)
            self.assertEqual(self.run_it("get")[0], 1)
            self.assertEqual(self.run_it("set", '"opus"')[0], 1)
            self.assertEqual(self.text(), bad)
        self.put("{}")
        self.assertEqual(self.run_it("set", "7")[0], 1)
        self.assertEqual(self.run_it("what")[0], 2)


if __name__ == "__main__":
    unittest.main()
