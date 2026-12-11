import contextlib
import io
import json
import unittest

from budget_case import BudgetCase

BODY = ("Part.\n\n```factory-plan\nspec: docs/superpowers/specs/2026-11-12-widget-design.md\n"
        "plan: docs/superpowers/plans/2026-11-12-widget.md\ncommit: {sha}\nrisk: medium\nsurfaces: []\n"
        "part: 2/2\ntasks: 1-1\ndepends: #7\n```\n")


class QueueDependsTest(BudgetCase):
    def setUp(self):
        super().setUp()
        self.dep_state = "OPEN"
        base = self.fake_gh_json

        def gh_json(*args):
            if args[:2] == ("issue", "view"):
                if isinstance(self.dep_state, Exception):
                    raise self.dep_state
                return {"state": self.dep_state}
            return base(*args)

        self.job.gh_json = gh_json
        self.issues = [{"number": 9, "title": "Widget (part 2/2)", "body": BODY.format(sha=self.project.sha),
                        "labels": [{"name": "factory"}, {"name": "factory:planned"}]}]

    def queue(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.job.cmd_queue()
        return [l.split("\t") for l in out.getvalue().splitlines()]

    def row(self, n):
        return next(r for r in self.queue() if r[1] == str(n))

    def test_waits_while_part_one_is_open(self):
        row = self.row(9)
        self.assertEqual((row[0], row[-1]), ("wait", "depends #7"))

    def test_starts_once_part_one_merged(self):
        job = self.job.load(self.job_id)
        job.update(stage="merged")
        self.job.save(job)
        self.dep_state = "CLOSED"
        self.assertEqual(self.row(9)[0], "new")

    def test_a_failed_dependency_starts_so_planned_can_refuse_it(self):
        job = self.job.load(self.job_id)
        job.update(stage="rejected")
        self.job.save(job)
        self.assertEqual(self.job.dependency_state(7, {7: job}), "failed")
        self.assertEqual(self.row(9)[0], "new")

    def test_closed_without_a_merged_job_is_failed(self):
        self.dep_state = "CLOSED"
        self.assertEqual(self.job.dependency_state(7, {}), "failed")

    def test_a_missing_dependency_issue_is_failed_and_the_queue_goes_on(self):
        self.dep_state = self.job.Refused(
            "`gh issue view 7 --json state` failed after 3 attempts: GraphQL: Could not resolve to an issue "
            "or pull request with the number of 7. (repository.issue)")
        self.assertEqual(self.job.dependency_state(7, {}), "failed")
        self.assertEqual(self.row(9)[0], "new")

    def test_a_pull_request_number_is_failed(self):
        self.dep_state = "MERGED"
        self.assertEqual(self.job.dependency_state(7, {}), "failed")

    def test_other_lookup_errors_propagate(self):
        self.dep_state = self.job.Refused("`gh issue view 7 --json state` failed after 3 attempts: timed out")
        with self.assertRaises(self.job.Refused):
            self.job.dependency_state(7, {})

    def part(self, n, depends):
        body = BODY.format(sha=self.project.sha).replace("depends: #7\n", depends)
        return {"number": n, "title": f"Widget #{n}", "body": body,
                "labels": [{"name": "factory"}, {"name": "factory:planned"}]}

    def test_parts_that_share_a_merged_dependency_start_together(self):
        job = self.job.load(self.job_id)
        job.update(stage="merged")
        self.job.save(job)
        self.job.CONCURRENCY = 2
        self.issues = [self.part(9, "depends: #7\n"), self.part(10, "depends: #7\n")]
        rows = {r[1]: r[0] for r in self.queue()}
        self.assertEqual((rows["9"], rows["10"]), ("new", "new"))

    def test_waits_while_any_dependency_is_pending_and_lists_only_those(self):
        states = {5: "merged", 7: "pending"}
        self.job.dependency_state = lambda issue, jobs: states[issue]
        self.issues = [self.part(9, "depends: #5, #7\n")]
        row = self.row(9)
        self.assertEqual((row[0], row[-1]), ("wait", "depends #7"))
        states[5] = "pending"
        row = self.row(9)
        self.assertEqual((row[0], row[-1]), ("wait", "depends #5, #7"))

    def test_starts_once_every_dependency_merged(self):
        self.job.dependency_state = lambda issue, jobs: "merged"
        self.issues = [self.part(9, "depends: #5, #7\n")]
        self.assertEqual(self.row(9)[0], "new")

    def test_a_part_with_no_dependencies_starts(self):
        self.issues = [self.part(9, "")]
        self.assertEqual(self.row(9)[0], "new")

    def test_a_dependency_at_or_above_the_part_counts_as_failed_without_asking_github(self):
        views = []
        base = self.job.gh_json
        self.job.gh_json = lambda *args: (views.append(args) if args[:2] == ("issue", "view") else None,
                                          base(*args))[1]
        self.issues = [self.part(9, "depends: #12\n")]
        self.assertEqual(self.row(9)[0], "new")
        self.assertEqual(self.job.dependency_states(9, [12, 9], {}), {12: "failed", 9: "failed"})
        self.assertEqual(views, [])


PLAN = ("# Widget plan\n\n**Goal:** spin widgets.\n\n---\n\n"
        "### Task 1: Spin\n\nSpin it.\n\n### Task 2: Stop\n\nStop it.\n\n### Task 3: Wobble\n\nWobble it.\n")


class PlannedPartTest(BudgetCase):
    def setUp(self):
        super().setUp()
        repo = self.project.repo
        (repo / "docs/superpowers/plans/2026-11-12-widget.md").write_text(PLAN)
        from factory_project import git
        git(repo, "commit", "-qam", "three tasks")
        git(repo, "push", "-q", "origin", "main")
        self.sha = git(repo, "rev-parse", "HEAD")
        self.dep = {"stage": "merged"}
        self.job.dependency_state = lambda issue, jobs: self.dep["stage"]

    def planned(self, extra):
        body = BODY.format(sha=self.sha).replace("part: 2/2\ntasks: 1-1\ndepends: #7\n", extra)
        self.project.set_issue(body, labels=("factory", "factory:planned"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.job.cmd_planned(self.job.sync(self.job.load(self.job_id)))
        return out.getvalue(), json.loads((self.d / "job.json").read_text())

    def test_records_the_range(self):
        out, job = self.planned("part: 2/2\ntasks: 2-3\ndepends: #5\n")
        self.assertIn("PLANNED:", out)
        self.assertEqual((job["part"], job["tasks"], job["plan_tasks"]), ("2/2", "2-3", 3))
        self.assertIn("build only tasks 2-3 of 3", (self.d / "intake.md").read_text())

    def test_range_past_the_plan_is_refused(self):
        out, job = self.planned("part: 1/2\ntasks: 1-4\n")
        self.assertIn("PLANNED: REFUSED tasks 1-4 is past the plan's 3 tasks", out)
        self.assertEqual(job["stage"], "needs-human")

    def test_failed_dependency_is_refused(self):
        self.dep["stage"] = "failed"
        out, job = self.planned("part: 2/2\ntasks: 2-3\ndepends: #5\n")
        self.assertIn("part 1 (#5) didn't merge; re-plan or remove the dependency", out)
        self.assertEqual(job["stage"], "needs-human")

    def test_pending_dependency_is_refused(self):
        self.dep["stage"] = "pending"
        out, job = self.planned("part: 2/2\ntasks: 2-3\ndepends: #5\n")
        self.assertIn("PLANNED: REFUSED part 1 (#5) hasn't merged yet", out)
        self.assertEqual(job["stage"], "needs-human")

    def plan_md(self):
        return (self.d / "plan.md").read_text()

    def test_a_part_gets_the_header_and_only_its_tasks(self):
        # Parts 1-3 of one 1,785-line plan each carried all 17 tasks to build 5 or 6 of them.
        self.planned("part: 2/2\ntasks: 2-3\ndepends: #5\n")
        plan = self.plan_md()
        for kept in ("# Widget plan", "**Goal:** spin widgets.", "### Task 2: Stop", "Stop it.",
                     "### Task 3: Wobble", "Wobble it."):
            self.assertIn(kept, plan)
        self.assertNotIn("### Task 1", plan)
        self.assertNotIn("Spin it.", plan)

    def test_a_part_plan_says_what_was_left_out_and_where_the_rest_is(self):
        self.planned("part: 1/2\ntasks: 1-1\n")
        plan = self.plan_md()
        self.assertIn("### Task 1: Spin", plan)
        self.assertNotIn("### Task 2", plan)
        self.assertIn("only tasks 1-1 of 3", plan)
        self.assertIn(f"`docs/superpowers/plans/2026-11-12-widget.md` at {self.sha[:12]}", plan)

    def test_a_whole_plan_job_gets_the_plan_unchanged(self):
        self.planned("")
        self.assertEqual(self.plan_md(), PLAN)

    def stub_states(self, states):
        self.job.dependency_state = lambda issue, jobs: states[issue]

    def test_a_failed_dependency_among_several_is_refused(self):
        self.stub_states({4: "merged", 5: "failed"})
        out, job = self.planned("part: 2/2\ntasks: 2-3\ndepends: #4, #5\n")
        self.assertIn("PLANNED: REFUSED dependency #5 didn't merge; re-plan or remove the dependency", out)
        self.assertEqual(job["stage"], "needs-human")

    def test_a_pending_dependency_among_several_is_refused(self):
        self.stub_states({4: "merged", 5: "pending"})
        out, job = self.planned("part: 2/2\ntasks: 2-3\ndepends: #4, #5\n")
        self.assertIn("PLANNED: REFUSED dependency #5 hasn't merged yet", out)
        self.assertNotIn("#4", out)
        self.assertEqual(job["stage"], "needs-human")

    def test_every_unmerged_dependency_is_named_in_block_order(self):
        self.stub_states({5: "failed", 4: "pending", 6: "merged"})
        out, job = self.planned("part: 2/2\ntasks: 2-3\ndepends: #5, #4, #6\n")
        self.assertIn("PLANNED: REFUSED dependency #5 didn't merge, dependency #4 hasn't merged yet; "
                      "re-plan or remove the dependency\n", out)
        self.assertEqual(job["stage"], "needs-human")

    def test_several_merged_dependencies_build(self):
        self.stub_states({4: "merged", 5: "merged"})
        out, job = self.planned("part: 2/2\ntasks: 2-3\ndepends: #4, #5\n")
        self.assertIn(f"PLANNED: {self.job_id} → build", out)
        self.assertEqual(job["stage"], "build")
        self.assertIn("the parts it depends on (#4, #5) are already on the base branch.", self.plan_md())

    def test_a_dependency_at_or_above_the_part_is_refused_as_failed(self):
        out, job = self.planned("part: 2/2\ntasks: 2-3\ndepends: #7\n")
        self.assertIn("PLANNED: REFUSED part 1 (#7) didn't merge; re-plan or remove the dependency", out)
        self.assertEqual(job["stage"], "needs-human")

    def test_an_independent_part_claims_nothing_about_earlier_tasks(self):
        self.planned("part: 2/2\ntasks: 2-3\n")
        plan, intake = self.plan_md(), (self.d / "intake.md").read_text()
        self.assertIn(f"only tasks 2-3 of 3. The full plan is `docs/superpowers/plans/2026-11-12-widget.md` "
                      f"at {self.sha[:12]}.\n", plan)
        self.assertNotIn("earlier tasks", plan.lower())
        self.assertIn("build only tasks 2-3 of 3. Other parts build the rest of the plan.", intake)
        self.assertNotIn("earlier tasks", intake.lower())

    def test_a_dependent_part_names_what_is_on_the_base_branch(self):
        self.planned("part: 2/2\ntasks: 2-3\ndepends: #5\n")
        plan, intake = self.plan_md(), (self.d / "intake.md").read_text()
        self.assertIn("; the parts it depends on (#5) are already on the base branch.\n", plan)
        self.assertNotIn("earlier tasks", plan.lower())
        self.assertIn("build only tasks 2-3 of 3. The parts it depends on (#5) are already merged on the base "
                      "branch; other parts build the rest of the plan.", intake)
        self.assertNotIn("earlier tasks", intake.lower())


if __name__ == "__main__":
    unittest.main()
