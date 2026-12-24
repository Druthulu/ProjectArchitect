"""The agents' and skills' texts (3.37.2): no one-time job and no version tag in what every start loads, one long-run
recipe in two files, every cited section there.

    python -m unittest discover -s project-architect-3.0/tests -p test_agent_texts.py
"""

import re
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
AGENTS = sorted((PKG / "agents").glob("*.md"))
SKILLS = sorted((PKG / "skills").rglob("*.md"))
SKILL = PKG / "skills" / "project-architect" / "SKILL.template.md"
RECIPE = re.compile(r"\*\*The long-run recipe\.\*\*.*?past its longest wait\.", re.S)
JOB = re.compile(r"\bone[- ]time (?!fetch\b)|\bonce per project\b|\(3\.\d+|\bPA3 3\.\d+", re.I)


def text(p):
    return p.read_text(encoding="utf-8")


class AgentTexts(unittest.TestCase):
    def test_no_one_time_job_and_no_version_tag(self):
        """A job that runs once is told by its own message; the curator only ever starts for such work."""
        for p in AGENTS + SKILLS:
            if p.name == "memory-curator.md":
                continue
            hits = [f"{p.name}:{n}: {m.group(0)}" for n, line in enumerate(text(p).splitlines(), 1)
                    for m in JOB.finditer(line)]
            self.assertEqual(hits, [])

    def test_the_check_sees_what_it_is_for(self):
        for bad in ("**The one-time catch-up (3.33).**", "the one-time banking task", "(PA3 3.30, x)", "External review (3.30)"):
            self.assertRegex(bad, JOB)
        self.assertNotRegex("A one-time fetch is a fetch, in a PA 3.2 project", JOB)

    def test_the_long_run_recipe_is_the_same_in_both(self):
        expert, coder = (RECIPE.findall(text(PKG / "agents" / f)) for f in ("pa-expert.md", "pa-coder.md"))
        self.assertEqual((len(expert), len(coder)), (1, 1))
        self.assertEqual(expert, coder)
        self.assertEqual(RECIPE.findall(text(SKILL)), [])

    def test_cited_sections_exist(self):
        have = set(re.findall(r"^## (\d+)\. ", text(SKILL), re.M))
        self.assertEqual(have, {str(n) for n in range(12)})
        for p in AGENTS:
            for n in re.findall(r"project-architect \u00a7(\d+)", text(p)):
                self.assertIn(n, have, p.name)

    def test_the_cleanup_steps_are_packaged_and_named(self):
        steps = text(PKG / "templates" / "RUN_CLEANUP.md")
        for part in ("## The cleanup", "## The catch-up", ".run/mod/cleanup.json", "run_cleanup.py --cites"):
            self.assertIn(part, steps)
        for rel in ("agents/pa-claude.md", "mod/pa-watch/hooks/tools.ts", "mod/pa/hooks/loop.ts"):
            self.assertIn("templates/RUN_CLEANUP.md", text(PKG / rel), rel)


if __name__ == "__main__":
    unittest.main()
