"""Tests for tests/ci_features.py -- the suite by feature for CI (3.36.10): every test file in one feature, the
feature x OS summary from JUnit files."""

import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import ci_features as cf  # noqa: E402


class FeaturesTest(unittest.TestCase):
    def test_every_test_file_belongs_to_exactly_one_feature(self):
        missing, twice, unknown = cf.check()
        self.assertEqual((missing, twice, unknown), ([], [], []),
                         "tests/features.json: add a new test file to one feature")

    def test_feature_of_a_module(self):
        self.assertEqual(cf.feature_of("test_release"), "Install, updates and releases")
        self.assertEqual(cf.feature_of("statusline"), "Statusline and display")
        self.assertEqual(cf.feature_of("test_nothing_here"), "")

    def test_the_summary_table_by_feature_and_os(self):
        d = tempfile.mkdtemp(prefix="pa3-cifeat-")
        try:
            def junit(name, cases):
                with open(os.path.join(d, name), "w", encoding="utf-8") as fh:
                    fh.write('<testsuites><testsuite name="pytest">%s</testsuite></testsuites>' % cases)
            junit("junit-Linux-install.xml", '<testcase name="a" time="1.4"/><testcase name="b" time="0.7"/>'
                                             '<testcase name="c" time="0.1"><skipped/></testcase>')
            junit("junit-Windows-install.xml", '<testcase name="a" time="3"/><testcase name="b" time="2">'
                                               '<failure message="x"/></testcase>')
            junit("junit-mod.xml", '<testcase name="m"/>')                 # not a feature file: ignored
            table = cf.summary(d)
        finally:
            shutil.rmtree(d, ignore_errors=True)
        self.assertIn("| Feature | Linux | Windows | macOS |", table)
        self.assertIn("| Install, updates and releases | ✅ 2 passed · 2s | ❌ 1 passed, 1 failed · 5s | – |", table)
        self.assertIn("| Bench | – | – | – |", table)


if __name__ == "__main__":
    unittest.main()
