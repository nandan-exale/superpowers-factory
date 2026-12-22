"""factory/lib/plan_tasks.py: counting, splitting and design-folder rules."""

import unittest

import factory_project  # noqa: F401  (puts the vendored factory/lib on sys.path)
import plan_tasks
from spec_kit import TASKS_TEXT

HEADINGS = "# Plan\n\n### Task 1: Spin\n\n- [ ] T009 not counted\n\n### Task 2: Stop\n\nStop it.\n"


class ReadTest(unittest.TestCase):
    def test_headings_win_over_checklist_lines(self):
        tasks = plan_tasks.read(HEADINGS)
        self.assertEqual((tasks.kind, tasks.count, tasks.total, tasks.ticked), ("headings", 2, 2, 0))

    def test_a_checklist_plan(self):
        tasks = plan_tasks.read(TASKS_TEXT)
        self.assertEqual((tasks.kind, tasks.count, tasks.total, tasks.ticked, tasks.problem),
                         ("checklist", 5, 5, 1, None))
        self.assertEqual([(p.span, p.title) for p in tasks.phases],
                         [("T001-T002", "Phase 1: Setup"),
                          ("T003-T004", "Phase 2: User Story 1 - Export a report (Priority: P1)"),
                          ("T005-T005", "Phase 3: User Story 2 - Choose columns (Priority: P2)")])

    def test_other_formats_have_no_tasks(self):
        self.assertEqual(plan_tasks.read("- [ ] 1. Create it\n  - [ ] 1.1 Test it\n").count, 0)

    def test_fenced_tasks_are_ignored_until_the_fence_really_closes(self):
        text = "## Phase 1\n````md\n- [ ] T001 a\n```\n- [ ] T002 b\n````\n- [ ] T003 c\n~~~\n- [ ] T004 d\n"
        self.assertEqual((plan_tasks.read(text).count, plan_tasks.read(text).total), (1, 3))

    def test_gaps_and_suffixed_ids_can_still_be_split(self):
        tasks = plan_tasks.read("## Phase 1\n- [ ] T001 a\n- [ ] T001a b\n- [ ] T005 c\n")
        self.assertEqual((tasks.count, tasks.total, tasks.problem), (2, 5, None))

    def test_why_a_plan_cannot_be_split(self):
        for text, why in (("## Phase 1\n- [ ] T002 a\n- [ ] T001 b\n", "T001 comes after T002"),
                          ("## Phase 1\n- [ ] T001 a\n- [ ] T001 b\n", "T001 comes after T001"),
                          ("## Phase 1\n- [ ] T001 a\n## Extras\n- [ ] T002 b\n", "T002 isn't in a `## Phase` section")):
            with self.subTest(why):
                self.assertIn(why, plan_tasks.read(text).problem)


class RangeTest(unittest.TestCase):
    def problem(self, first, last, text=TASKS_TEXT):
        return plan_tasks.range_problem(plan_tasks.read(text), first, last)

    def test_whole_phases_are_fine(self):
        for first, last in ((1, 2), (3, 5), (1, 5)):
            self.assertIsNone(self.problem(first, last))

    def test_a_range_that_cuts_a_phase(self):
        for first, last in ((1, 3), (2, 4), (4, 5)):
            self.assertIn("cuts a phase; the phases are T001-T002, T003-T004, T005-T005", self.problem(first, last))

    def test_past_the_plan(self):
        self.assertEqual(self.problem(3, 9), "tasks 3-9 is past the plan's 5 tasks")
        self.assertEqual(self.problem(1, 3, HEADINGS), "tasks 1-3 is past the plan's 2 tasks")

    def test_a_plan_that_cannot_be_split(self):
        self.assertIn("can't be split: T001 comes after T002",
                      self.problem(1, 2, "## Phase 1\n- [ ] T002 a\n- [ ] T001 b\n"))


class CutTest(unittest.TestCase):
    def test_a_checklist_part_keeps_its_phases_and_every_other_section(self):
        cut = plan_tasks.cut_checklist(TASKS_TEXT, 3, 4)
        for kept in ("# Tasks: CSV export", "## Format", "T003", "T004", "**Checkpoint**: A report exports",
                     "## Dependencies & Execution Order"):
            self.assertIn(kept, cut)
        for dropped in ("T001", "T002", "## Phase 1", "T005", "## Phase 3"):
            self.assertNotIn(dropped, cut)

    def test_the_whole_range_changes_nothing(self):
        self.assertEqual(plan_tasks.cut_checklist(TASKS_TEXT, 1, 5), TASKS_TEXT)

    def test_headings(self):
        self.assertEqual(plan_tasks.cut_headings(HEADINGS, 2, 2), ("# Plan\n\n", "### Task 2: Stop\n\nStop it.\n"))


class DesignTest(unittest.TestCase):
    def problem(self, *rows):
        listing = "".join(f"{mode} blob {'a' * 40} {size:>7}\tspecs/x/{name}\0" for mode, size, name in rows)
        return plan_tasks.design_problem("specs/x", plan_tasks.design_files(listing))

    def test_files_within_the_limits(self):
        self.assertIsNone(self.problem(("100644", 10, "a b.md"), ("100755", 10, "contracts/x.yaml")))

    def test_problems(self):
        self.assertEqual(self.problem(), "specs/x has no committed files")
        self.assertEqual(self.problem(("120000", 10, "link")), "specs/x/link is a symlink or submodule")
        self.assertIn("51 files, over the limit of 50", self.problem(*[("100644", 1, f"{n}.md") for n in range(51)]))
        self.assertIn("2.5 MB, over the limit of 2 MB", self.problem(("100644", 2_500_000, "a.md")))

    def test_a_submodule_has_no_size(self):
        files = plan_tasks.design_files(f"160000 commit {'a' * 40}       -\tspecs/x/sub\0")
        self.assertIn("submodule", plan_tasks.design_problem("specs/x", files))


if __name__ == "__main__":
    unittest.main()
