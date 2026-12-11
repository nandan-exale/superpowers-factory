import contextlib
import io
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


ISSUE_URL = "https://github.com/o/r/issues/99"


class RescopedWorkTest(BudgetCase):
    comment_error = False
    create_error = False
    create_output = ISSUE_URL

    def fake_gh(self, recorder, *args):
        recorder(*args)
        if args[:2] == ("issue", "comment") and self.comment_error:
            raise self.job.Refused("comment failed")
        if args[:2] == ("issue", "create"):
            if self.create_error:
                raise self.job.Refused("create failed")
            return self.create_output
        return super().fake_gh(lambda *a: "", *args)

    def rescoped(self, intake=INTAKE, pr=12):
        (self.d / "intake.md").write_text(intake)
        job = self.current()
        job["pr"] = pr
        self.job.save(job)
        return self.current()

    def publish(self, job):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.job.publish_evidence(job)
        self.job.save(job)
        return err.getvalue()

    def body(self, *prefix):
        (call,) = self.gh_calls(*prefix)
        return call[call.index("--body") + 1]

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

    def test_first_publish_comments_once_on_the_issue(self):
        self.publish(self.rescoped())
        body = self.body("issue", "comment", "7")
        self.assertIn(f"<!-- factory:rescope-left-out job={self.job_id} -->", body)
        self.assertIn("the freshness check", body)
        self.assertIn("#12", body)

    def test_first_publish_files_an_unlabeled_follow_up(self):
        job = self.rescoped()
        self.publish(job)
        (call,) = self.gh_calls("issue", "create")
        body = self.body("issue", "create")
        self.assertIn(f"<!-- factory:rescope-left-out job={self.job_id} -->", body)
        self.assertIn("the freshness check", body)
        self.assertIn("#7", body)
        self.assertIn("#12", body)
        self.assertNotIn("--label", call)
        self.assertNotIn("factory", [a for a in call if a != call[call.index("--body") + 1]])
        self.assertIn("#7", call[call.index("--title") + 1])
        self.assertEqual(self.job.load(self.job_id)["left_out_posted"]["issue"], 99)

    def test_a_second_publish_posts_nothing_more(self):
        job = self.rescoped()
        self.publish(job)
        self.publish(self.current())
        self.run_main("evidence", self.job_id)
        self.assertEqual(len(self.gh_calls("issue", "comment")), 1)
        self.assertEqual(len(self.gh_calls("issue", "create")), 1)

    def test_jobs_that_were_not_rescoped_post_nothing(self):
        for intake in (INTAKE.replace("RESCOPED: yes", "RESCOPED: no"),
                       INTAKE.replace("the freshness check, which the author still wants.", "")):
            self.publish(self.rescoped(intake))
        self.publish(self.rescoped(pr=None))
        self.assertEqual(self.gh_calls("issue", "comment"), [])
        self.assertEqual(self.gh_calls("issue", "create"), [])

    def test_a_failed_comment_is_retried_alone(self):
        self.comment_error = True
        err = self.publish(self.rescoped())
        self.assertIn("job: ", err)
        self.assertNotIn("comment", self.current()["left_out_posted"])
        self.comment_error = False
        self.publish(self.current())
        self.assertEqual(len(self.gh_calls("issue", "comment")), 2)
        self.assertEqual(len(self.gh_calls("issue", "create")), 1)

    def test_a_failed_follow_up_is_retried_alone(self):
        for failure in ("create_error", "create_output"):
            with self.subTest(failure):
                self.setUp()
                if failure == "create_error":
                    self.create_error = True
                else:
                    self.create_output = "created something"
                err = self.publish(self.rescoped())
                self.assertIn("job: ", err)
                self.assertNotIn("issue", self.current()["left_out_posted"])
                self.create_error, self.create_output = False, ISSUE_URL
                self.publish(self.current())
                self.assertEqual(len(self.gh_calls("issue", "comment")), 1)
                self.assertEqual(len(self.gh_calls("issue", "create")), 2)
                self.assertEqual(self.current()["left_out_posted"]["issue"], 99)

    def test_failed_posts_do_not_block_the_transition(self):
        self.comment_error = self.create_error = True
        (self.d / "intake.md").write_text(INTAKE)
        self.in_review()
        with contextlib.redirect_stderr(io.StringIO()):
            job = self.advance("approve")
        self.assertEqual(job["stage"], "approve")
        self.assertEqual(len(self.gh_calls("issue", "comment")), 1)

    def test_left_out_text_is_defused(self):
        intake = INTAKE.replace("the freshness check, which the author still wants.",
                                "Closes #5 and ping @someone <!-- x -->")
        self.publish(self.rescoped(intake))
        for prefix in (("issue", "comment"), ("issue", "create")):
            body = self.body(*prefix)
            self.assertIn("`Closes #5`", body)
            self.assertIn("@\u200bsomeone", body)
            self.assertIn("&lt;!-- x -->", body)
            raw = [line for line in body.splitlines() if "<!--" in line]
            self.assertTrue(all(line in ("<!-- factory -->", f"<!-- factory:rescope-left-out job={self.job_id} -->")
                                for line in raw), raw)


if __name__ == "__main__":
    unittest.main()
