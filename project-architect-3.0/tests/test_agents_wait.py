"""3.40.0: the wait limit covers every agent whose cache lives 5 minutes and who has Bash."""
import glob
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ShortCacheTest(unittest.TestCase):
    def test_the_list_matches_the_agents(self):
        want = set()
        for path in glob.glob(os.path.join(ROOT, "agents", "*.md")):
            with open(path, encoding="utf-8") as fh:
                head = fh.read().split("\n---", 1)[0]
            if re.search(r"^\s*cacheTtl:\s*5m\b", head, re.M) and re.search(r"^tools:.*\bBash\b", head, re.M):
                want.add(re.search(r"^name:\s*(\S+)", head, re.M).group(1))
        with open(os.path.join(ROOT, "mod", "pa-watch", "hooks", "wait.ts"), encoding="utf-8") as fh:
            row = re.search(r"SHORT_CACHE: readonly string\[\] = \[(.*?)\]", fh.read()).group(1)
        self.assertEqual(set(re.findall(r"'([^']+)'", row)), want)


if __name__ == "__main__":
    unittest.main()
