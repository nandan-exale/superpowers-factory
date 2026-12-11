import unittest
from pathlib import Path

AGENTS = Path(__file__).resolve().parents[1] / "plugin/vendor/factory/factory/agents"


def words(name):
    return " ".join((AGENTS / name).read_text().split())


class ReproductionWordingTest(unittest.TestCase):
    """Bug issues are reproduced by a failing test before they are fixed."""

    def test_intake_marks_the_kind_of_issue(self):
        text = words("intake.md")
        self.assertIn("KIND: bug | feature", text)
        self.assertIn("five header lines", text)
        self.assertNotIn("four header lines", text)

    def test_spec_writer_adds_a_reproduction_section_for_bugs(self):
        text = words("spec-writer.md")
        self.assertIn("KIND: bug", text)
        self.assertIn("## Reproduction", text)
        self.assertIn("an automated test reproduces the bug", text)
        self.assertIn("Feature specs (any other `KIND`, or none) don't get the section", text)

    def test_builder_reproduces_before_fixing(self):
        text = words("builder.md")
        self.assertIn("## Reproduction", text)
        self.assertIn("The first commit of round 1 adds only a test that reproduces the bug, before any fix", text)
        self.assertIn("That test fails on the code before the fix and passes after it", text)
        self.assertIn("don't invent a test harness", text)


if __name__ == "__main__":
    unittest.main()
