"""Reviewers raise everything blocking in one round.

In jobs 004 and 008 reviewers handed out findings one round at a time (a new route to the same
sandbox escape each round, a phone-width problem their own fix caused), and the UI reviewer blocked
on overflow that was already on main. Each extra round costs a rebuild, a gate and a review.
"""

import unittest
from pathlib import Path

AGENTS = Path(__file__).resolve().parents[1] / "plugin/vendor/factory/factory/agents"
REVIEWERS = ("reviewer-code", "reviewer-security", "reviewer-ui", "reviewer-ux")


def text(name):
    return " ".join((AGENTS / f"{name}.md").read_text().split())


class ReviewerRoundsWordingTest(unittest.TestCase):
    def test_every_reviewer_raises_blocking_findings_now(self):
        for name in REVIEWERS:
            if name == "reviewer-code":
                continue
            self.assertIn("Raise every blocking finding in this round", text(name), name)

    def test_code_review_blocks_on_everything_in_round_one_only(self):
        t = text("reviewer-code")
        self.assertIn("Round 1: raise every blocking finding in this round", t)
        self.assertIn("Round 2 on: CHANGES only for a previous finding that wasn't fixed", t)
        self.assertIn("Any other new finding goes under Notes", t)

    def test_security_looks_for_every_route_and_a_fix_for_the_kind(self):
        t = text("reviewer-security")
        self.assertIn("look for every other route of the same kind", t)
        self.assertIn("a fix that closes the whole kind", t)

    def test_security_checks_fixes_close_the_kind(self):
        self.assertIn("closes the problem, not only the example you gave", text("reviewer-security"))

    def test_ui_does_not_block_on_what_the_base_already_has(self):
        self.assertIn("Don't block on problems the base branch already has", text("reviewer-ui"))

    def test_ui_checks_both_widths_every_round(self):
        self.assertIn("In every round, check desktop and phone widths", text("reviewer-ui"))
        self.assertIn("holds at both widths", text("reviewer-ui"))

    def test_every_reviewer_answers_a_disputed_finding(self):
        # Job 004: the builder showed the overflow came from the screenshot, not the page. The UI
        # reviewer repeated the finding without answering, and the job escalated on its last round.
        for name in REVIEWERS:
            self.assertIn("Drop the finding if the evidence holds; otherwise keep it", text(name), name)
            self.assertIn("Never repeat a finding without answering it", text(name), name)

    def test_every_reviewer_looks_for_the_same_kind_before_writing(self):
        # Job 028's code reviews found one unhandled input shape per round, for three rounds.
        for name in ("reviewer-code", "reviewer-ui", "reviewer-ux"):
            self.assertIn("When you find a problem, look for the same kind", text(name), name)

    def test_builder_checks_findings_and_fixes_the_whole_kind(self):
        t = text("builder")
        self.assertIn("Check each finding against the code before you change anything", t)
        self.assertIn("fix the cause everywhere it occurs", t)
        self.assertIn("give the evidence that shows it's wrong", t)

    def test_builder_and_code_reviewer_use_the_plans_review_focus(self):
        for name in ("builder", "reviewer-code"):
            self.assertIn("`## Review Focus`", text(name), name)
            self.assertIn("`## Global Constraints`", text(name), name)

    def test_advisor_tests_its_diagnosis_and_says_how_to_verify(self):
        t = text("advisor")
        self.assertIn("Don't take build.md's explanation as given", t)
        self.assertIn("Check your pick against the code or the log", t)
        self.assertIn("**How to verify:**", t)

    def test_advisor_judges_repeated_review_findings(self):
        t = text("advisor")
        self.assertIn("round-<k>/review-<r>.md`", t)
        self.assertIn("whether the finding is right", t)

    def test_fakes_must_behave_like_the_real_tool(self):
        # Fakes of the claude CLI hid a refused push, refused tool calls and a running-total cost
        # until real jobs hit them (cfe6555, 09cd77d, 67acb95).
        self.assertIn("A fake or mock of an outside tool must behave as the real one does", text("builder"))
        self.assertIn("a fake of an outside tool behaves in a way nothing shows the real one does",
                      text("reviewer-code"))

    def test_advisor_predicts_before_it_picks_a_cause(self):
        self.assertIn("say what you would see if it were the cause", text("advisor"))

    def test_approver_tells_the_human_what_a_merge_risks(self):
        self.assertIn("whether the merge can be undone, and what it could break", text("approver"))


if __name__ == "__main__":
    unittest.main()
