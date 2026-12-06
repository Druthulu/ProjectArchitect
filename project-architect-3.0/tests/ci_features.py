#!/usr/bin/env python
"""ci_features.py -- the test suite by feature, for CI (3.36.10). Stdlib only.

    python tests/ci_features.py check            every tests/test_*.py belongs to exactly one feature (exit 1 if not)
    python tests/ci_features.py run <key>        that feature's tests under pytest (under coverage on Linux, with the
                                                 job's rc file), JUnit to $RUNNER_TEMP/results/junit-<OS>-<key>.xml
                                                 and Allure results to $RUNNER_TEMP/results/allure; pytest's exit code
    python tests/ci_features.py summary <dir>    the feature x OS table (Markdown) from <dir>/junit-<OS>-<key>.xml

The features: tests/features.json. Run from project-architect-3.0 (the package root).
"""

import glob
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
OSES = ("Linux", "Windows", "macOS")
JUNIT_RE = re.compile(r"^junit-(Linux|Windows|macOS)-([a-z]+)\.xml$")


def features():
    """``[{key, name, modules}]`` from features.json, in its order."""
    with open(os.path.join(HERE, "features.json"), encoding="utf-8") as fh:
        return json.load(fh)["features"]


def modules():
    """The test modules on disk: ``test_<name>.py`` -> ``<name>``."""
    return sorted(os.path.basename(p)[len("test_"):-len(".py")] for p in glob.glob(os.path.join(HERE, "test_*.py")))


def check():
    """``(missing, twice, unknown)``: modules with no feature, modules in two, mapped names with no file."""
    seen = {}
    for f in features():
        for m in f["modules"]:
            seen.setdefault(m, []).append(f["key"])
    on_disk = set(modules())
    missing = sorted(on_disk - set(seen))
    twice = sorted(m for m, keys in seen.items() if len(keys) > 1)
    unknown = sorted(set(seen) - on_disk)
    return missing, twice, unknown


def feature_of(module):
    """The feature name of a test module (``test_release`` or ``release``), '' when it has none."""
    m = module[len("test_"):] if module.startswith("test_") else module
    for f in features():
        if m in f["modules"]:
            return f["name"]
    return ""


def run(key):
    """Run one feature's tests; pytest's exit code."""
    f = next((x for x in features() if x["key"] == key), None)
    if f is None:
        sys.stderr.write("no feature %r\n" % key)
        return 2
    files = [os.path.join("tests", "test_%s.py" % m) for m in f["modules"]]
    out = os.path.join(os.environ.get("RUNNER_TEMP", "."), "results")
    osname = os.environ.get("RUNNER_OS", "local")
    cmd = [sys.executable, "-m", "pytest"]
    rc = os.path.join(os.environ.get("RUNNER_TEMP", "."), "coveragerc")
    if osname == "Linux" and os.path.isfile(rc):
        cmd = [sys.executable, "-m", "coverage", "run", "--rcfile=%s" % rc, "-m", "pytest"]
    cmd += files + ["-p", "no:cacheprovider", "-q", "-rs", "--junitxml=%s" % os.path.join(out, "junit-%s-%s.xml" % (osname, key)),
                    "-o", "junit_suite_name=%s (%s)" % (f["name"], osname),   # the run summary's table: by feature
                    "--alluredir=%s" % os.path.join(out, "allure")]
    print("%s: %d test files" % (f["name"], len(files)), flush=True)
    return subprocess.call(cmd)


def counts(path):
    """``(passed, failed, skipped, seconds)`` of one JUnit file, by its ``<testcase>`` elements."""
    root = ET.parse(path).getroot()
    cases = list(root.iter("testcase"))
    bad = sum(c.find("failure") is not None or c.find("error") is not None for c in cases)
    skipped = sum(c.find("skipped") is not None for c in cases)
    secs = sum(float(c.get("time") or 0) for c in cases)
    return len(cases) - bad - skipped, bad, skipped, secs


def summary(results):
    """The feature x OS table, Markdown: each cell passed (failed) and time, or a dash when that OS ran none."""
    cells = {}
    for path in glob.glob(os.path.join(results, "junit-*.xml")):
        m = JUNIT_RE.match(os.path.basename(path))
        if m:
            cells[(m.group(2), m.group(1))] = counts(path)
    lines = ["### Tests by feature", "", "| Feature | " + " | ".join(OSES) + " |", "|---|" + "---|" * len(OSES)]
    for f in features():
        row = []
        for osname in OSES:
            c = cells.get((f["key"], osname))
            if c is None:
                row.append("–")
            else:
                passed, failed, _skipped, secs = c
                mark = "✅" if failed == 0 else "❌"
                row.append("%s %d passed%s · %ds" % (mark, passed, "" if failed == 0 else ", %d failed" % failed, round(secs)))
        lines.append("| %s | %s |" % (f["name"], " | ".join(row)))
    return "\n".join(lines) + "\n"


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["check"]:
        missing, twice, unknown = check()
        for label, names in (("no feature", missing), ("in two features", twice), ("mapped but no file", unknown)):
            if names:
                print("%s: %s" % (label, ", ".join(names)))
        if missing or twice or unknown:
            print("fix tests/features.json")
            return 1
        print("every test file belongs to one of %d features" % len(features()))
        return 0
    if len(args) == 2 and args[0] == "run":
        return run(args[1])
    if len(args) == 2 and args[0] == "summary":
        sys.stdout.write(summary(args[1]))
        return 0
    sys.stderr.write(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
