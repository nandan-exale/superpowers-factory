"""`job merge` merges only the commit its gate checked."""

import contextlib
import io
import unittest
from unittest import mock

from budget_case import BudgetCase
from merge_fakes import HEAD, fake_git, passing_gate

OTHER = "b" * 40


class MergePinTest(BudgetCase):
    def setUp(self):
        super().setUp()
        self.git_calls = []
        self.heads = [HEAD]  # what GitHub says the PR head is, one per read; the last repeats
        self.merged = False
        self.merge_error = None
        self.job.git = fake_git(self.git_calls)
        self.job.subprocess = passing_gate(self.d)
        self.job.gh_api_list = lambda path: []
        self.job.pr_comments = lambda job: []
        self.job.sync_main = lambda: None
        self.job.gh_json = self.pin_gh_json
        self.sleeps = []
        clock = [0.0]

        def sleep(seconds):
            self.sleeps.append(seconds)
            clock[0] += seconds
        for name, value in (("sleep", sleep), ("monotonic", lambda: clock[0])):
            patch = mock.patch.object(self.job.time, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        record = self.job.gh

        def gh(*args):
            out = record(*args)
            if args[:2] == ("pr", "merge"):
                if self.merge_error:
                    raise self.job.Refused(self.merge_error)
                self.merged = True
            return out
        self.job.gh = gh
        self.in_review()
        self.advance("approve")
        (self.d / "decision.md").write_text("APPROVE\n\n## Why\nfine\n")

    def pin_gh_json(self, *args):
        if args[:2] == ("pr", "view") and args[-1] == "headRefOid":
            return {"headRefOid": self.heads.pop(0) if len(self.heads) > 1 else self.heads[0]}
        if args[:2] == ("pr", "view"):
            return {"state": "MERGED" if self.merged else "OPEN", "isDraft": False, "body": self.pr_body}
        return self.fake_gh_json(*args)

    def merge(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.job.cmd_merge(self.job.load(self.job_id))
        return self.job.load(self.job_id)["stage"]

    def why(self):
        return (self.d / "decision.md").read_text()

    def test_the_merge_names_the_checked_commit(self):
        self.assertEqual(self.merge(), "merged")
        self.assertEqual(self.gh_calls("pr", "merge"),
                         [("pr", "merge", "12", "--merge", "--match-head-commit", HEAD)])

    def test_a_head_github_shows_late_still_merges(self):
        self.heads = [OTHER, OTHER, HEAD]
        self.assertEqual(self.merge(), "merged")
        self.assertEqual(len(self.sleeps), 2)

    def test_someone_elses_commit_is_never_merged(self):
        self.heads = [OTHER]
        self.assertEqual(self.merge(), "needs-human")
        self.assertEqual(self.gh_calls("pr", "merge"), [])
        self.assertIn("PR head is bbbbbbb, not the checked commit aaaaaaa", self.why())
        self.assertEqual(sum(self.sleeps), self.job.HEAD_WAIT_SECONDS)

    def test_a_refused_merge_is_not_tried_again_without_the_pin(self):
        self.merge_error = "Head branch was modified"
        self.assertEqual(self.merge(), "needs-human")
        self.assertEqual(len(self.gh_calls("pr", "merge")), 1)
        self.assertIn("Head branch was modified", self.why())

    def test_a_gate_that_checked_another_commit_stops_before_the_push(self):
        self.job.subprocess = passing_gate(self.d, commit=OTHER)
        self.assertEqual(self.merge(), "needs-human")
        self.assertEqual([c for c in self.git_calls if c[0] == "push"], [])
        self.assertIn("The merge gate checked bbbbbbb, but the worktree is at aaaaaaa", self.why())


if __name__ == "__main__":
    unittest.main()
