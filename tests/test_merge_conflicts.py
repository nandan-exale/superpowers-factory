import unittest

from budget_case import BudgetCase


class MergeConflictBackToBuildTest(BudgetCase):
    def merging(self, **fields):
        job = self.job.load(self.job_id)
        job.update({"stage": "merging", "round": 1, "round_limit": 3, **fields})
        self.job.save(job)

    def test_an_unprotected_conflict_goes_back_to_build_for_a_new_round(self):
        self.merging(merge_conflicts=["app.txt"])
        job = self.advance("build")
        self.assertEqual((job["stage"], job["round"]), ("build", 2))
        self.assertNotIn("merge_conflicts", job)

    def test_merging_goes_back_to_build_only_with_recorded_conflicts(self):
        self.merging()
        with self.assertRaisesRegex(self.job.Refused, "only a merge that conflicts"):
            self.job.advance(self.current(), "build")

    def test_no_round_left_means_no_return_to_build(self):
        self.merging(round=3, merge_conflicts=["app.txt"])
        with self.assertRaisesRegex(self.job.Refused, "no round left"):
            self.job.advance(self.current(), "build")

    def test_a_failed_pr_check_goes_back_to_build_and_keeps_ci_failed_for_the_builder(self):
        self.merging(ci_failed="round-1/ci-failures.md")
        job = self.advance("build")
        self.assertEqual((job["stage"], job["round"]), ("build", 2))
        self.assertEqual(job["ci_failed"], "round-1/ci-failures.md")

    def test_a_failed_pr_check_needs_a_round_left(self):
        self.merging(round=3, ci_failed="round-3/ci-failures.md")
        with self.assertRaisesRegex(self.job.Refused, "no round left"):
            self.job.advance(self.current(), "build")

    def test_leaving_build_clears_ci_failed(self):
        self.merging(stage="build", round=2, ci_failed="round-1/ci-failures.md")
        (self.d / "build.md").write_text("STATUS: BLOCKED\n\n## Blocked\nnope\n")
        self.assertNotIn("ci_failed", self.job.advance(self.current(), "needs-human"))

    def test_a_conflict_in_a_protected_file_is_not_a_build_round(self):
        self.job.CONFIG["protected_paths"] = ["factory/config.json"]
        self.assertEqual(self.job.protected_conflicts(self.current(), ["factory/config.json", "app.txt"]),
                         ["factory/config.json"])
        self.assertEqual(self.job.protected_conflicts(self.current(), ["app.txt"]), [])


if __name__ == "__main__":
    unittest.main()
