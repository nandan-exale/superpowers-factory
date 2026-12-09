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

    def test_a_conflict_in_a_protected_file_is_not_a_build_round(self):
        self.assertEqual(self.job.protected_conflicts(self.current(), ["factory/config.json", "app.txt"]),
                         ["factory/config.json"])
        self.assertEqual(self.job.protected_conflicts(self.current(), ["app.txt"]), [])


if __name__ == "__main__":
    unittest.main()
