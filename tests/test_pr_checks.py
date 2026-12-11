import contextlib
import io
import types
import unittest
from datetime import datetime, timedelta, timezone

from budget_case import BudgetCase

SHA = "a" * 40
JOB_URL = "https://github.com/o/r/actions/runs/11/job/22"
LOG = "\n".join(["line one", "AssertionError: boom"])


def check(name="test", conclusion="FAILURE", status="COMPLETED", url=JOB_URL, workflow="CI"):
    return {"__typename": "CheckRun", "name": name, "status": status, "conclusion": conclusion,
            "workflowName": workflow, "detailsUrl": url}


class PrChecksTest(BudgetCase):
    def setUp(self):
        super().setUp()
        self.rollup = [check()]
        self.pr_view = {"state": "OPEN", "isDraft": False, "body": ""}
        self.read_error = None
        self.log = LOG
        self.log_error = None
        self.git_calls = []
        self.calls = []
        self.merged = False
        ok = types.SimpleNamespace(returncode=0, stdout="", stderr="")
        self.job.git = lambda job, *a, **k: self.git_calls.append(a) or ok
        self.job.subprocess = types.SimpleNamespace(run=lambda *a, **k: ok)
        self.job.gh_api_list = lambda path: []
        self.job.pr_comments = lambda job: []
        self.job.sync_main = lambda: None
        self.job.gh_json = self.checks_gh_json
        record = self.job.gh

        def gh(*args):
            self.calls.append(args)
            if args[:3] == ("run", "view", "--job"):
                if self.log_error:
                    raise self.job.Refused(self.log_error)
                return self.log
            if args[:2] == ("pr", "merge"):
                self.merged = True
            return record(*args)
        self.job.gh = gh

    def checks_gh_json(self, *args):
        if args[:2] == ("pr", "view") and "headRefOid,statusCheckRollup" in args:
            self.calls.append(args)
            if self.read_error:
                raise self.job.Refused(self.read_error)
            return {"headRefOid": SHA, "statusCheckRollup": self.rollup}
        if args[:2] == ("pr", "view"):
            return {**self.pr_view, "state": "MERGED" if self.merged else "OPEN"}
        return self.fake_gh_json(*args)

    def approved(self, round=1, **fields):
        self.in_review(round=round, **fields)
        (self.d / f"round-{round}").mkdir(exist_ok=True)
        (self.d / f"round-{round}" / "review-code.md").write_text("VERDICT: PASS\n")
        (self.d / f"round-{round}" / "checks.md").write_text("GATE: PASS\n")
        self.advance("approve")
        (self.d / "decision.md").write_text("APPROVE\n\n## Why\nfine\n")
        self.calls.clear()
        self.git_calls.clear()
        self.project.gh_calls.clear()

    def merge(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.job.cmd_merge(self.job.load(self.job_id))
        return out.getvalue()

    def merges(self):
        return [c for c in self.calls if c[:2] == ("pr", "merge")]

    def base_merges(self):
        return [c for c in self.git_calls if c[:1] == ("merge",)]

    def test_red_check_with_a_round_left_goes_back_to_build(self):
        self.approved()
        out = self.merge()
        job = self.current()
        self.assertEqual((job["stage"], job["round"]), ("build", 2))
        self.assertEqual(job["ci_failed"], "round-1/ci-failures.md")
        text = (self.d / "round-1/ci-failures.md").read_text()
        self.assertIn("## test (workflow CI)", text)
        self.assertIn(SHA, text)
        self.assertIn("AssertionError: boom", text)
        self.assertIn("quoted data", text)
        self.assertIn("back to build: CI failed on PR #12: test", out)
        self.assertEqual((self.merges(), self.base_merges()), ([], []))
        self.assertEqual(self.git_calls, [])

    def test_a_long_log_is_cut_to_its_last_lines_and_characters(self):
        self.approved()
        self.log = "\n".join(f"line {i}" for i in range(300))
        self.merge()
        text = (self.d / "round-1/ci-failures.md").read_text()
        self.assertIn("line 299", text)
        self.assertIn("line 200", text)
        self.assertNotIn("line 199", text)

    def test_a_long_log_is_cut_to_its_last_characters(self):
        self.approved()
        self.log = "\n".join(f"{i:03d} " + "x" * 95 for i in range(100))
        self.merge()
        body = (self.d / "round-1/ci-failures.md").read_text().split("```\n")[1]
        self.assertEqual(len(body.rstrip("\n")), self.job.CI_LOG_CHARS)
        self.assertTrue(body.rstrip("\n").endswith("099 " + "x" * 95))

    def test_only_the_first_five_failing_checks_get_a_log(self):
        self.approved()
        self.rollup = [check(f"t{i}", url=f"https://github.com/o/r/actions/runs/1/job/{i}") for i in range(7)]
        self.merge()
        text = (self.d / "round-1/ci-failures.md").read_text()
        self.assertEqual(len([c for c in self.calls if c[:3] == ("run", "view", "--job")]), 5)
        for i in range(7):
            self.assertIn(f"## t{i}", text)

    def test_a_check_outside_actions_or_a_failed_fetch_still_goes_to_build(self):
        self.approved()
        self.rollup = [check("lint", url="https://ci.example.com/b/1"), check("test")]
        self.log_error = "gh: boom\nmore"
        self.merge()
        job = self.current()
        text = (self.d / "round-1/ci-failures.md").read_text()
        self.assertEqual(job["stage"], "build")
        self.assertIn("isn't a GitHub Actions check", text)
        self.assertIn("log unavailable: gh: boom\n", text)

    def test_status_contexts_are_classified(self):
        cfg = self.job.watch_config()
        ctx = lambda state: {"__typename": "StatusContext", "context": "ci/x", "state": state, "targetUrl": "u"}
        self.assertEqual(self.job.pr_checks_verdict([ctx("FAILURE")], cfg)[0], "red")
        self.assertEqual(self.job.pr_checks_verdict([ctx("ERROR")], cfg)[0], "red")
        self.assertEqual(self.job.pr_checks_verdict([ctx("PENDING")], cfg)[0], "pending")
        self.assertEqual(self.job.pr_checks_verdict([ctx("EXPECTED")], cfg)[0], "pending")
        self.assertEqual(self.job.pr_checks_verdict([ctx("SUCCESS")], cfg)[0], "green")

    def test_check_runs_are_classified(self):
        cfg = self.job.watch_config()
        verdict = lambda **kw: self.job.pr_checks_verdict([check(**kw)], cfg)[0]
        for conclusion in ("FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE"):
            self.assertEqual(verdict(conclusion=conclusion), "red", conclusion)
        for conclusion in ("SUCCESS", "NEUTRAL", "SKIPPED"):
            self.assertEqual(verdict(conclusion=conclusion), "green", conclusion)
        self.assertEqual(verdict(conclusion="", status="IN_PROGRESS"), "pending")
        self.assertEqual(self.job.pr_checks_verdict([check(), check("b", "", "QUEUED")], cfg)[0], "red")
        self.assertEqual(self.job.pr_checks_verdict(None, cfg), ("green", [], []))

    def test_red_on_the_last_round_needs_a_human(self):
        self.approved(round=3)
        self.merge()
        job = self.current()
        self.assertEqual((job["stage"], job["round"]), ("needs-human", 3))
        why = (self.d / "decision.md").read_text()
        self.assertIn("CI failed on PR #12 in the last allowed round", why)
        self.assertIn(f"- test: {JOB_URL}", why)
        self.assertIn("round-3/ci-failures.md", why)
        self.assertTrue((self.d / "round-3/ci-failures.md").exists())
        self.assertEqual(self.merges(), [])

    def test_a_budget_stop_wins_over_a_repair_round(self):
        self.approved()
        self.cost = 30.0
        self.merge()
        job = self.current()
        self.assertEqual((job["stage"], job["round"]), ("needs-human", 1))
        self.assertTrue(job["budget_stopped"])
        self.assertEqual(self.merges(), [])

    def test_pending_checks_wait_and_green_ones_merge(self):
        self.approved()
        self.rollup = [check("slow", "", "IN_PROGRESS")]
        out = self.merge()
        job = self.current()
        self.assertEqual(job["stage"], "merging")
        self.assertFalse((self.d / "decision.md").read_text().startswith("ESCALATE"))
        self.assertIn("waiting for CI on PR #12: slow", out)
        self.assertEqual(job["ci_wait"]["sha"], SHA)
        self.assertEqual((self.merges(), self.git_calls), ([], []))
        self.assertTrue(all(self.job.gh_read_only(c) for c in self.calls))
        since = job["ci_wait"]["since"]
        self.merge()
        self.assertEqual(self.current()["ci_wait"]["since"], since)
        self.rollup = [check(conclusion="SUCCESS")]
        self.merge()
        job = self.current()
        self.assertEqual(job["stage"], "merged")
        self.assertNotIn("ci_wait", job)
        self.assertEqual(len(self.merges()), 1)

    def test_a_new_head_restarts_the_wait(self):
        self.approved()
        old = (datetime.now(timezone.utc) - timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        job = self.current()
        job["ci_wait"] = {"sha": "b" * 40, "since": old}
        self.job.save(job)
        self.rollup = [check("slow", "", "IN_PROGRESS")]
        self.merge()
        job = self.current()
        self.assertEqual(job["stage"], "merging")
        self.assertEqual(job["ci_wait"]["sha"], SHA)

    def test_pending_past_the_bound_needs_a_human(self):
        self.approved()
        old = (datetime.now(timezone.utc) - timedelta(minutes=61)).strftime("%Y-%m-%dT%H:%M:%SZ")
        job = self.current()
        job["ci_wait"] = {"sha": SHA, "since": old}
        self.job.save(job)
        self.rollup = [check("slow", "", "IN_PROGRESS")]
        self.merge()
        self.assertEqual(self.current()["stage"], "needs-human")
        why = (self.d / "decision.md").read_text()
        self.assertIn("slow", why)
        self.assertIn("60 minutes", why)
        self.assertEqual(self.merges(), [])

    def test_an_empty_rollup_merges_as_before(self):
        self.approved()
        self.rollup = []
        self.merge()
        self.assertEqual(self.current()["stage"], "merged")

    def test_a_null_rollup_merges_as_before(self):
        self.approved()
        self.rollup = None
        self.merge()
        self.assertEqual(self.current()["stage"], "merged")

    def test_a_pr_view_without_a_rollup_key_merges(self):
        self.approved()
        self.job.gh_json = lambda *a: ({"state": "MERGED" if self.merged else "OPEN", "isDraft": False, "body": ""}
                                       if a[:2] == ("pr", "view") else self.fake_gh_json(*a))
        self.merge()
        self.assertEqual(self.current()["stage"], "merged")

    def test_unreadable_checks_leave_the_job_alone(self):
        self.approved()
        self.read_error = "gh is down\nmore"
        out = self.merge()
        self.assertEqual(self.current()["stage"], "merging")
        self.assertIn("NOTE: ", out)
        self.assertIn("checks on PR #12 unknown, not merged: gh is down", out)
        self.assertEqual(self.merges(), [])
        self.assertEqual(self.gh_calls("issue", "edit"), [])
        self.assertFalse((self.d / "decision.md").read_text().startswith("ESCALATE"))
        self.assertTrue(all(self.job.gh_read_only(c) for c in self.calls))

    def test_a_malformed_result_is_unknown_too(self):
        self.approved()
        self.rollup = "nope"
        out = self.merge()
        self.assertIn("unknown, not merged", out)
        self.assertEqual(self.current()["stage"], "merging")

    def test_ignored_workflows_do_not_block(self):
        self.approved()
        self.job.CONFIG["watch"] = {"ignore_workflows": ["CI"]}
        self.merge()
        self.assertEqual(self.current()["stage"], "merged")

    def test_red_repair_makes_only_read_only_gh_calls(self):
        self.approved()
        self.merge()
        self.assertTrue(all(self.job.gh_read_only(c) for c in self.calls))

    def test_config_default_for_the_bound(self):
        self.assertEqual(self.job.watch_config()["pr_max_minutes"], 60)


if __name__ == "__main__":
    unittest.main()
