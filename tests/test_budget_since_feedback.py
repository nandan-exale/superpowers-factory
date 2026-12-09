import unittest

from budget_case import BudgetCase


class BudgetSinceFeedbackTest(BudgetCase):
    def test_summary_cost_counts_only_what_the_job_spent_since_its_allowance(self):
        job = self.job.load(self.job_id)
        job.update({"cost_usd": 11.98, "budget_base_usd": 8.0})
        self.job.save(job)
        limit = self.job.budgets()["job_usd"]
        self.assertEqual(self.job.cost_cell(self.current()), f"$3.98/${limit:.2f}")

    def test_a_raised_max_rounds_reaches_a_job_in_flight_at_its_next_round(self):
        self.job.CONFIG["max_rounds"] = 4
        job = self.job.load(self.job_id)
        job.update({"stage": "gate", "round": 1, "round_limit": 3})
        self.job.next_round(job)
        self.assertEqual(job["round_limit"], 4)

    def test_without_a_raise_the_limit_stays_put_round_after_round(self):
        job = self.job.load(self.job_id)
        job.update({"stage": "gate", "round": 1, "round_limit": 3})
        self.job.next_round(job)
        self.job.next_round(job)
        self.assertEqual(job["round_limit"], 3)


if __name__ == "__main__":
    unittest.main()
