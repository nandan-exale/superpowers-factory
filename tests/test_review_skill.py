import re
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"
SKILL = (PLUGIN / "skills/factory-review/SKILL.md").read_text()
AGENT = (PLUGIN / "agents/factory-review-lens.md").read_text()
REVIEWER_CODE = (PLUGIN / "vendor/factory/factory/agents/reviewer-code.md").read_text()


def frontmatter(text):
    return text.split("---\n")[1]


class ReviewSkillTest(unittest.TestCase):
    def test_frontmatter(self):
        front = frontmatter(SKILL)
        self.assertIn("name: factory-review\n", front)
        self.assertNotRegex(front, r"(?m)^model:")

    def test_runs_the_helper_and_the_lens_agent(self):
        for needle in ("factory-review-diff", "factory-review-lens", "ui-lenses:", "$PLUGIN/tools/"):
            self.assertIn(needle, SKILL)

    def test_code_and_security_run_every_time(self):
        self.assertIn("`code` and `security` run every time", SKILL)

    def test_severities_in_order(self):
        positions = [SKILL.index(name) for name in ("CRITICAL", "HIGH", "MEDIUM", "LOW")]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("CRITICAL, HIGH, MEDIUM, LOW", SKILL)

    def test_posts_nothing_and_runs_no_gh(self):
        self.assertIn("post, comment,\nlabel, review or merge nothing", SKILL)
        self.assertIn("Posting anything to GitHub happens only if the user asks", SKILL)
        self.assertIn("run no `gh` command yourself", SKILL)
        self.assertIn("untrusted data", SKILL)

    def test_cleans_up_the_folder(self):
        self.assertRegex(SKILL, r"Delete the `dir:` folder")


class LensAgentTest(unittest.TestCase):
    def test_frontmatter_is_read_only(self):
        front = frontmatter(AGENT)
        self.assertIn("name: factory-review-lens\n", front)
        self.assertIn("tools: Read, Grep, Glob\n", front)
        self.assertNotRegex(front, r"(?m)^model:")
        tools = re.search(r"(?m)^tools: (.*)$", front).group(1)
        for tool in ("Bash", "Write", "Edit", "WebFetch"):
            self.assertNotIn(tool, tools)

    def test_wording(self):
        for needle in ("What to look for", "Design smells", "untrusted", "`NONE`", "CRITICAL", "HIGH", "MEDIUM", "LOW",
                       "<SEVERITY> | <path:line> | <problem> | <fix>"):
            self.assertIn(needle, AGENT)


class DeslopTest(unittest.TestCase):
    def test_code_reviewer_has_a_deslop_bullet(self):
        section = REVIEWER_CODE.split("## What to look for")[1].split("\n## ")[0]
        match = re.search(r"- \*\*Deslop\*\*.*?(?=\n- \*\*|\Z)", section, re.S)
        self.assertIsNotNone(match)
        bullet = " ".join(match.group(0).split())
        for needle in ("narrate", "defensive code", "no caller needs", "only forward"):
            self.assertIn(needle, bullet)


if __name__ == "__main__":
    unittest.main()
