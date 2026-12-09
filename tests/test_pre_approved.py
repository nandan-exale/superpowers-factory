import unittest

from budget_case import BudgetCase

BODY = "Add the parser.\n\n## Pre-approved\n- Cargo.toml\n- .github/workflows/*.yml\n\n## Notes\nnone\n"


class PreApprovedTest(BudgetCase):
    def setUp(self):
        super().setUp()
        self.job.operator = lambda: "owner"

    def issue(self, login, body=BODY):
        return {"author": {"login": login}, "body": body}

    def test_the_operators_list_counts(self):
        self.assertEqual(self.job.pre_approved(self.issue("owner")), ["Cargo.toml", ".github/workflows/*.yml"])

    def test_a_stranger_cannot_pre_approve(self):
        self.assertEqual(self.job.pre_approved(self.issue("stranger")), [])

    def test_an_issue_without_the_section_approves_nothing(self):
        self.assertEqual(self.job.pre_approved(self.issue("owner", "Just a body.\n")), [])

    def test_a_pre_approved_risky_path_no_longer_stops_the_merge(self):
        approved = ["Cargo.toml", ".github/workflows/*.yml"]
        self.assertEqual(self.job.unapproved_risky(["Cargo.toml", ".github/workflows/ci.yml"], approved), [])
        self.assertEqual(self.job.unapproved_risky(["Cargo.toml", "Dockerfile"], approved), ["Dockerfile"])

    def test_the_issue_md_lists_the_approvals_for_the_approver(self):
        self.project.set_issue(BODY, labels=("factory",))
        self.project.issue["author"] = {"login": "owner"}
        job = self.job.load(self.job_id)
        self.job.write_issue_md(job)
        text = (self.d / "issue.md").read_text()
        self.assertIn("## Pre-approved by the author\n\n- Cargo.toml", text)


if __name__ == "__main__":
    unittest.main()
