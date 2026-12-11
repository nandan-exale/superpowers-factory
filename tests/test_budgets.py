import contextlib
import io
import json
import unittest

from budget_case import AGENTS, BudgetCase


class LogTest(BudgetCase):
    def test_log_records_only_stage_or_cost_changes(self):
        self.cost = 1.5
        job = self.current()
        self.job.save(job)
        self.job.save(job)
        self.cost = 2.0
        self.job.save(self.current())
        lines = self.log()
        self.assertEqual(len(lines), 3)  # create, 1.5, 2.0
        self.assertAlmostEqual(sum(e["delta_usd"] for e in lines), 2.0)
        self.assertEqual(lines[-1]["cost_usd"], 2.0)
        self.assertEqual(set(lines[-1]), {"t", "event", "stage", "round", "cost_usd", "delta_usd"})

    def test_stage_change_logged_without_cost_change(self):
        job = self.current()
        job["stage"] = "spec"
        self.job.save(job)
        self.assertEqual([e["stage"] for e in self.log()], ["intake", "spec"])

    def test_daily_spend_counts_last_24_hours(self):
        self.spend_elsewhere(10.0, hours_ago=1)
        self.spend_elsewhere(50.0, hours_ago=30)
        self.assertAlmostEqual(self.job.daily_spend(), 10.0)

    def test_bad_log_line_is_skipped_with_a_warning(self):
        self.spend_elsewhere(10.0)
        other = self.job.JOBS / "099-other" / "log.jsonl"
        with other.open("a") as f:
            f.write("not json\n" + '{"t": "2026-01-01T00:00:00Z"}\n')
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertAlmostEqual(self.job.daily_spend(), 10.0)
        self.assertIn(f"job: {other}: skipping bad line 2", err.getvalue())
        self.assertIn(f"job: {other}: skipping bad line 3", err.getvalue())

    def test_partial_last_line_is_skipped_silently_and_appends_recover(self):
        self.spend_elsewhere(10.0)
        other = self.job.JOBS / "099-other" / "log.jsonl"
        with other.open("a") as f:
            f.write('{"t": "2026-11-1')
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertAlmostEqual(self.job.daily_spend(), 10.0)
        self.assertEqual(err.getvalue(), "")
        with (self.d / "log.jsonl").open("a") as f:
            f.write('{"t": "2026-11-1')
        self.cost = 1.0
        self.job.save(self.current())
        with contextlib.redirect_stderr(io.StringIO()):
            entries = self.job.read_log(self.d / "log.jsonl")
        self.assertEqual(entries[-1]["cost_usd"], 1.0)

    def test_cost_never_decreases(self):
        self.cost = 5.0
        self.job.save(self.current())
        self.cost = 2.0
        job = self.current()
        self.assertEqual(job["cost_usd"], 5.0)
        self.job.save(job)
        self.assertTrue(all(e["delta_usd"] >= 0 for e in self.log()))
        self.assertAlmostEqual(self.job.daily_spend(), 5.0)


class BudgetConfigTest(BudgetCase):
    def test_invalid_value_dies(self):
        self.job.CONFIG["budgets"]["job_usd"] = "lots"
        with self.assertRaises(SystemExit):
            self.job.budgets()

    def test_missing_budgets_dies(self):
        del self.job.CONFIG["budgets"]
        with self.assertRaises(SystemExit):
            self.job.budgets()

    def test_null_and_numbers_accepted(self):
        self.job.CONFIG["budgets"].update(job_usd=None, job_hours=0.5, daily_usd=100)
        self.assertEqual(self.job.budgets()["job_hours"], 0.5)


class EnforcementTest(BudgetCase):
    def test_over_job_cost_escalates_instead_of_advancing(self):
        self.in_review()
        self.cost = 30.0
        job = self.advance("approve")
        self.assertEqual(job["stage"], "needs-human")
        decision = (self.d / "decision.md").read_text()
        self.assertTrue(decision.startswith("ESCALATE"))
        self.assertIn("budget: $30.00 of $25.00 used", decision)
        bodies = [c[-1] for c in self.gh_calls("pr", "comment")]
        self.assertTrue(any("budget: $30.00 of $25.00 used" in b for b in bodies))

    def test_over_job_time_escalates(self):
        self.in_review(started="2026-01-01T00:00:00Z")
        job = self.advance("approve")
        self.assertEqual(job["stage"], "needs-human")
        self.assertIn("h of 6 h used", (self.d / "decision.md").read_text())

    def test_advance_command_prints_budget_line(self):
        self.in_review()
        self.cost = 30.0
        out = self.run_main("advance", self.job_id, "approve")
        self.assertIn(f"BUDGET: {self.job_id} → needs-human (budget: $30.00 of $25.00 used)", out)

    def test_null_limit_disables_it(self):
        self.job.CONFIG["budgets"]["job_usd"] = None
        self.in_review()
        self.cost = 30.0
        self.assertEqual(self.advance("approve")["stage"], "approve")

    def test_feedback_gives_fresh_allowance(self):
        self.in_review()
        self.cost = 30.0
        self.advance("approve")
        self.job.cmd_feedback(self.job.load(self.job_id), "carry on")
        job = self.current()
        self.assertEqual(job["stage"], "build")
        self.assertEqual(job["budget_base_usd"], 30.0)
        self.assertIsNone(self.job.budget_problem(job))
        self.assertNotIn("budget_stopped", job)

    def test_after_feedback_the_job_can_advance_again_at_the_same_cost(self):
        self.in_review()
        self.cost = 30.0
        self.advance("approve")
        self.job.cmd_feedback(self.job.load(self.job_id), "carry on")
        job = self.job.load(self.job_id)
        job["stage"] = "review"
        self.job.save(job)
        (self.d / f"round-{job['round']}" / "review-code.md").write_text("VERDICT: PASS\n")
        job = self.advance("approve")
        self.assertEqual(job["stage"], "approve")
        self.assertEqual(job["cost_usd"], 30.0)

    def test_time_budget_starts_at_build(self):
        job = self.job.load(self.job_id)
        job.update({"stage": "spec", "agents": AGENTS, "started": "2026-01-01T00:00:00Z"})
        self.job.save(job)
        (self.d / "spec.md").write_text("spec\n")
        job = self.advance("build")
        self.assertEqual(job["stage"], "build")
        self.assertIsNone(self.job.budget_problem(job))

    def test_budget_stop_at_build_finds_the_pr_first(self):
        self.in_review(stage="build", pr=None, pr_url=None)
        self.cost = 30.0
        self.prs = [{"number": 13, "url": "https://github.com/o/r/pull/13"}]
        job = self.advance("gate")
        self.assertEqual(job["stage"], "needs-human")
        self.assertEqual(job["pr"], 13)
        self.assertEqual(len(self.gh_calls("pr", "comment", "13")), 1)
        self.assertEqual(self.gh_calls("issue", "comment"), [])
        self.assertEqual(len(self.gh_calls("pr", "edit", "13")), 1)

    def test_daily_cap_refuses_and_keeps_stage(self):
        self.in_review()
        self.spend_elsewhere(150.0)
        with self.assertRaises(self.job.Refused) as cm:
            self.job.advance(self.current(), "approve")
        self.assertIn("daily budget: $150.00 of $100.00 in the last 24 h", str(cm.exception))
        self.assertEqual(self.job.load(self.job_id)["stage"], "review")

    def test_spend_older_than_a_day_does_not_count(self):
        self.in_review()
        self.spend_elsewhere(150.0, hours_ago=30)
        self.assertEqual(self.advance("approve")["stage"], "approve")

    def test_queue_waits_when_daily_cap_reached(self):
        self.in_review()
        self.issues = [{"number": 7, "title": "Build the widget"}, {"number": 8, "title": "Other"}]
        self.spend_elsewhere(150.0)
        out = self.run_main("queue")
        rows = [line.split("\t") for line in out.splitlines()]
        actions = {row[1]: (row[0], row[4]) for row in rows}
        self.assertEqual(actions["7"][0], "wait")
        self.assertEqual(actions["8"][0], "wait")
        self.assertIn("daily budget", actions["8"][1])


class AdvisorCostTest(BudgetCase):
    def setUp(self):
        super().setUp()
        self.job.cost_usd = self.project.load_job().cost_usd   # the real one, reading runs/

    def advisor_run(self, usd):
        (self.d / "runs").mkdir(exist_ok=True)
        (self.d / "runs" / "001-advisor.json").write_text(
            json.dumps({"role": "advisor", "cost_usd": usd, "cost_by_model": {"claude-opus-5-5": usd}}))

    def test_advisor_run_counts_toward_the_job_cost(self):
        self.advisor_run(3.5)
        self.assertEqual(self.current()["cost_usd"], 3.5)

    def test_advisor_run_over_the_budget_stops_the_next_advance(self):
        self.in_review()
        self.advisor_run(30.0)
        job = self.advance("approve")
        self.assertEqual(job["stage"], "needs-human")
        self.assertIn("budget: $30.00 of $25.00 used", (self.d / "decision.md").read_text())


class SummaryTest(BudgetCase):
    def test_summary_shows_cost_against_limit(self):
        self.cost = 3.0
        self.assertIn("$3.00/$25.00", self.run_main("summary"))

    def test_sync_records_limit_for_dashboard(self):
        self.assertEqual(self.current()["job_usd"], 25)


if __name__ == "__main__":
    unittest.main()
