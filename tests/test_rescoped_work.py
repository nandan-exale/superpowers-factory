import unittest

from budget_case import BudgetCase

INTAKE = """DECISION: ACCEPT
RISK: low
SURFACES: none
RESCOPED: yes

## Summary
- Took the parser half.

## Scope
**Current behaviour:** no parser.

**Desired behaviour:** a parser.

**Acceptance criteria:**
- [ ] it parses

**Out of scope:** the freshness check, which the author still wants.
"""


class RescopedWorkTest(BudgetCase):
    def test_a_rescoped_job_links_its_pr_as_part_of_the_issue(self):
        (self.d / "intake.md").write_text(INTAKE)
        job = self.current()
        self.assertEqual(self.job.left_out(job), "the freshness check, which the author still wants.")
        body = self.job.evidence_md(job)
        self.assertIn("Part of #7: left out of this change: the freshness check", body)
        self.assertNotIn("Closes #7", body)

    def test_an_accepted_job_in_full_still_closes_its_issue(self):
        (self.d / "intake.md").write_text(INTAKE.replace("RESCOPED: yes", "RESCOPED: no"))
        job = self.current()
        self.assertEqual(self.job.left_out(job), "")
        self.assertIn("Closes #7", self.job.evidence_md(job))


if __name__ == "__main__":
    unittest.main()
