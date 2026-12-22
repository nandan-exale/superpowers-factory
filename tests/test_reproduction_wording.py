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

    def test_builder_declares_what_the_gate_runs(self):
        text = words("builder.md")
        for line in ("- `Test:` a test file to run", "- `Support:` a file the test needs",
                     "- `Fails with:` one line of literal text", "- `No test: <reason>` alone"):
            self.assertIn(line, text)
        self.assertIn("Update the lines in every round that changes the test", text)
        self.assertIn("## Reproduction Test: <path of the test file>", text)

    def test_reviewer_and_approver_judge_what_the_gate_cannot(self):
        code = words("reviewer-code.md")
        self.assertIn("must describe the bug the issue reports, not text any failure prints", code)
        self.assertIn("`No test:` reason must be true. Either problem is a CHANGES finding tagged `missing-test`",
                      code)
        self.assertIn("When `checks.md` says `not proven` under `## Reproduction`, the reason there is one you'd "
                      "accept yourself", words("approver.md"))


if __name__ == "__main__":
    unittest.main()
