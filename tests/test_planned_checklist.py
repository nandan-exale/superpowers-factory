"""`job planned` with a Spec Kit feature: its tasks.md as the plan, its folder as the design documents."""

import contextlib
import io
import os
import unittest
from unittest import mock

from budget_case import BudgetCase
from factory_project import PLAN_TEXT, git, plan_body
from spec_kit import FEATURE, SOURCE, SPEC, TASKS, TASKS_TEXT, add_feature, push


class PlannedChecklistTest(BudgetCase):
    def setUp(self):
        super().setUp()
        self.repo = self.project.repo
        self.sha = add_feature(self.repo)

    def planned(self, extra=f"design: {FEATURE}\n", spec=SPEC, plan=TASKS):
        body = plan_body(self.sha, spec, plan, surfaces="[]").replace("surfaces: []\n", f"surfaces: []\n{extra}")
        self.project.set_issue(body)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.job.cmd_planned(self.job.sync(self.job.load(self.job_id)))
        return out.getvalue(), self.job.load(self.job_id)

    def plan_md(self):
        return (self.d / "plan.md").read_text()

    def assertRefused(self, why, extra):
        out, job = self.planned(extra)
        self.assertIn("PLANNED: REFUSED", out)
        self.assertIn(why, out)
        self.assertEqual(job["stage"], "needs-human")
        self.assertFalse((self.d / "design").exists())

    def test_the_whole_plan_under_a_note(self):
        _, job = self.planned()
        self.assertEqual(job["stage"], "build")
        note, _, rest = self.plan_md().partition("\n\n")
        self.assertEqual(rest, TASKS_TEXT)
        for line in ("The design documents are in `design/`", "Don't tick tasks", "already ticked here",
                     "The acceptance criteria are", "measured after release"):
            self.assertIn(line, note)
        self.assertTrue(all(line.startswith(">") for line in note.splitlines()))

    def test_every_design_document_is_copied_from_the_pinned_commit(self):
        contract = self.repo / FEATURE / "contracts/export.yaml"
        contract.write_text("changed: later\n")
        push(self.repo)
        self.planned()
        copied = {str(p.relative_to(self.d / "design")): p.read_bytes()
                  for p in (self.d / "design").rglob("*") if p.is_file()}
        self.assertEqual(copied, {str(p.relative_to(SOURCE)): p.read_bytes() for p in SOURCE.rglob("*") if p.is_file()})
        self.assertIn(f"Design documents: `{FEATURE}`", (self.d / "intake.md").read_text())

    def test_the_design_folder_is_protected(self):
        _, job = self.planned()
        self.assertEqual(job["plan_paths"], [SPEC, TASKS, f"{FEATURE}/*"])

    def test_a_part_gets_its_phases(self):
        _, job = self.planned(f"design: {FEATURE}\npart: 1/2\ntasks: 1-4\n")
        self.assertEqual((job["tasks"], job["plan_tasks"]), ("1-4", 5))
        plan = self.plan_md()
        self.assertTrue(plan.startswith("> This part's copy of the plan: only tasks 1-4 of 5."))
        self.assertIn("T004", plan)
        self.assertNotIn("T005", plan)
        self.assertIn("## Dependencies & Execution Order", plan)

    def test_without_design_nothing_is_copied_or_mentioned(self):
        _, job = self.planned("")
        self.assertEqual(job["plan_paths"], [SPEC, TASKS])
        self.assertFalse((self.d / "design").exists())
        self.assertNotIn("`design/`", self.plan_md())
        self.assertIn("Don't tick tasks", self.plan_md())

    def test_a_headings_plan_with_design_gets_only_the_design_note(self):
        (self.repo / FEATURE / "plan.md").write_text(PLAN_TEXT)
        self.sha = push(self.repo)
        self.planned(plan=f"{FEATURE}/plan.md")
        self.assertTrue(self.plan_md().endswith(f"\n\n{PLAN_TEXT}"))
        self.assertIn("The design documents are in `design/`", self.plan_md())
        self.assertNotIn("Don't tick tasks", self.plan_md())

    def test_a_range_that_cuts_a_phase_is_refused(self):
        self.assertRefused("tasks 1-3 cuts a phase", "part: 1/2\ntasks: 1-3\n")

    def test_a_missing_design_folder_is_refused(self):
        self.assertRefused("design: specs/002-none has no committed files", "design: specs/002-none\n")

    def test_a_symlink_in_the_design_folder_is_refused(self):
        os.symlink("/etc/hosts", self.repo / FEATURE / "hosts")
        self.sha = push(self.repo)
        self.assertRefused("hosts is a symlink", f"design: {FEATURE}\n")

    def test_a_design_document_that_would_land_outside_design_is_refused(self):
        real = self.job.plan_tasks.design_files

        def with_escape(listing):
            files = real(listing)
            return [*files, files[0]._replace(path=f"{FEATURE}/../../escape.md")]

        with mock.patch.object(self.job.plan_tasks, "design_files", with_escape):
            self.assertRefused("escape.md would be copied outside the job's design/ folder", f"design: {FEATURE}\n")
        self.assertFalse((self.d.parent / "escape.md").exists())

    def test_bad_design_paths_are_refused(self):
        for path in ("../x", "/etc", "specs/../x", ".", "specs/", "factory", "factory/jobs", ".worktrees", ""):
            with self.subTest(path), self.assertRaisesRegex(self.job.Refused, "design must be a relative folder"):
                self.job.parse_plan_block(plan_body(self.sha).replace("risk:", f"design: {path}\nrisk:"))


if __name__ == "__main__":
    unittest.main()
