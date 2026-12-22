# Spec Kit handoff Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The factory builds a Spec Kit feature from its `tasks.md`: it counts
and splits the tasks, gives agents the feature's design documents, and protects
those documents from edits.

**Spec:** `docs/superpowers/specs/2026-12-22-spec-kit-handoff-design.md`. Read it first.

**Architecture:** One pure module, `factory/lib/plan_tasks.py`, knows both task
formats, where a plan may be split, and the limits on a design folder.
`bin/job planned` uses it to accept or refuse an issue and to write the job's
`plan.md` and `design/`. The plugin's `factory-handoff-check` uses the same
module to report those facts before filing. Agents learn about the format from
a note at the top of the job's `plan.md`, so no agent prompt changes.

**Tech Stack:** Python 3.10+ standard library, `unittest`, git, the `gh` CLI
(faked in tests). No new dependencies.

**Rules for every task** (from AGENTS.md):
- Edits under `plugin/vendor/` go in their own commits, never mixed with
  plugin-side, test or doc edits. `plugin/vendor/known-hashes.json` is committed
  alone after each one.
- Write tests first, but commit them right after the vendored change they cover.
  The suite is green at the end of each task, not after every commit within it.
- Commit messages: conventional, imperative, no attribution trailer.
- Never edit the installed factory in the factory home, only `plugin/vendor/factory/`.
- Diffs below are exact. Apply them by hand, or save one to a file and run
  `git apply <file>` from the repo root.

---

## File map

**Vendored factory (`plugin/vendor/factory/factory/`)**
- Create `lib/plan_tasks.py`: formats, phases, ranges, cutting, design-folder limits.
- Modify `bin/job`: the `design` key, copying, protection, the note, the shared parser.
- Modify `bin/doctor`, `config.json`: `handoff.max_checklist_tasks_per_part`.

**Plugin (`plugin/`)**
- Modify `tools/factory-handoff-check`: new checks and facts.
- Modify `tools/factory_files.py`, `skills/factory-install/SKILL.md`: ship the new module.
- Modify `skills/factory-handoff/SKILL.md`, `README.md`.

**Tests (`tests/`)**
- Create `fixtures/spec-kit/` (a sample feature), `spec_kit.py` (commits it to a
  throwaway project), `test_plan_tasks.py`, `test_planned_checklist.py`.
- Modify `test_parse_plan_block.py`, `test_gate_plan_paths.py`, `test_doctor.py`,
  `test_handoff_check.py`, `test_handoff_skill.py`.

**Repo:** `AGENTS.md` (map entry).

---

### Task 1: Read both task formats

**Files:**
- Create: `tests/fixtures/spec-kit/`, `tests/spec_kit.py`, `tests/test_plan_tasks.py`
- Create: `plugin/vendor/factory/factory/lib/plan_tasks.py`
- Modify: `plugin/tools/factory_files.py`, `plugin/skills/factory-install/SKILL.md`, `AGENTS.md`

- [ ] **Step 1: Add the sample feature**

It follows Spec Kit's templates, which are MIT licensed, so their licence comes with it.

````diff
diff --git a/tests/fixtures/spec-kit/LICENSE b/tests/fixtures/spec-kit/LICENSE
new file mode 100644
--- /dev/null
+++ b/tests/fixtures/spec-kit/LICENSE
@@ -0,0 +1,21 @@
+MIT License
+
+Copyright GitHub, Inc.
+
+Permission is hereby granted, free of charge, to any person obtaining a copy
+of this software and associated documentation files (the "Software"), to deal
+in the Software without restriction, including without limitation the rights
+to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
+copies of the Software, and to permit persons to whom the Software is
+furnished to do so, subject to the following conditions:
+
+The above copyright notice and this permission notice shall be included in all
+copies or substantial portions of the Software.
+
+THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
+IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
+FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
+AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
+LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
+OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
+SOFTWARE.
diff --git a/tests/fixtures/spec-kit/README.md b/tests/fixtures/spec-kit/README.md
new file mode 100644
--- /dev/null
+++ b/tests/fixtures/spec-kit/README.md
@@ -0,0 +1,2 @@
+A small feature in the layout Spec Kit 1.5.1 (https://github.com/github/spec-kit)
+generates, written by hand from its `templates/`. Those are MIT licensed; see `LICENSE`.
diff --git a/tests/fixtures/spec-kit/specs/001-csv-export/checklists/requirements.md b/tests/fixtures/spec-kit/specs/001-csv-export/checklists/requirements.md
new file mode 100644
--- /dev/null
+++ b/tests/fixtures/spec-kit/specs/001-csv-export/checklists/requirements.md
@@ -0,0 +1,4 @@
+# Specification Quality Checklist: CSV export
+
+- [x] No implementation details
+- [ ] Success criteria are measurable
diff --git a/tests/fixtures/spec-kit/specs/001-csv-export/contracts/export.yaml b/tests/fixtures/spec-kit/specs/001-csv-export/contracts/export.yaml
new file mode 100644
--- /dev/null
+++ b/tests/fixtures/spec-kit/specs/001-csv-export/contracts/export.yaml
@@ -0,0 +1,3 @@
+paths:
+  /reports/{id}/export:
+    get: {}
diff --git a/tests/fixtures/spec-kit/specs/001-csv-export/data-model.md b/tests/fixtures/spec-kit/specs/001-csv-export/data-model.md
new file mode 100644
--- /dev/null
+++ b/tests/fixtures/spec-kit/specs/001-csv-export/data-model.md
@@ -0,0 +1,3 @@
+# Data Model: CSV export
+
+- `Column.name`: string, at most 80 characters
diff --git a/tests/fixtures/spec-kit/specs/001-csv-export/plan.md b/tests/fixtures/spec-kit/specs/001-csv-export/plan.md
new file mode 100644
--- /dev/null
+++ b/tests/fixtures/spec-kit/specs/001-csv-export/plan.md
@@ -0,0 +1,11 @@
+# Implementation Plan: CSV export
+
+**Branch**: `001-csv-export` | **Spec**: [spec.md](./spec.md)
+
+## Summary
+
+Stream rows through the standard library's `csv` module.
+
+## Technical Context
+
+**Language/Version**: Python 3.11
diff --git a/tests/fixtures/spec-kit/specs/001-csv-export/spec.md b/tests/fixtures/spec-kit/specs/001-csv-export/spec.md
new file mode 100644
--- /dev/null
+++ b/tests/fixtures/spec-kit/specs/001-csv-export/spec.md
@@ -0,0 +1,35 @@
+# Feature Specification: CSV export
+
+**Feature Branch**: `001-csv-export`
+
+## User Scenarios & Testing *(mandatory)*
+
+### User Story 1 - Export a report (Priority: P1)
+
+A user downloads the report they are looking at as a CSV file.
+
+**Acceptance Scenarios**:
+
+1. **Given** a report with two rows, **When** the user exports it, **Then** the file has a header and two rows
+
+### User Story 2 - Choose columns (Priority: P2)
+
+A user picks which columns the file contains.
+
+**Acceptance Scenarios**:
+
+1. **Given** three columns, **When** the user picks one, **Then** the file has only that column
+
+## Requirements *(mandatory)*
+
+### Functional Requirements
+
+- **FR-001**: System MUST export a report as CSV
+- **FR-002**: Users MUST be able to choose the columns
+
+## Success Criteria *(mandatory)*
+
+### Measurable Outcomes
+
+- **SC-001**: An export of 10,000 rows finishes in under 2 seconds
+- **SC-002**: 90% of users export a report on their first attempt
diff --git a/tests/fixtures/spec-kit/specs/001-csv-export/tasks.md b/tests/fixtures/spec-kit/specs/001-csv-export/tasks.md
new file mode 100644
--- /dev/null
+++ b/tests/fixtures/spec-kit/specs/001-csv-export/tasks.md
@@ -0,0 +1,31 @@
+# Tasks: CSV export
+
+**Input**: Design documents from `/specs/001-csv-export/`
+
+## Format: `[ID] [P?] [Story] Description`
+
+```text
+- [ ] T099 [P] [US1] An example of the format, not a task
+```
+
+## Phase 1: Setup
+
+- [x] T001 Create the package in src/export/__init__.py
+- [ ] T002 [P] Configure linting in pyproject.toml
+
+## Phase 2: User Story 1 - Export a report (Priority: P1)
+
+**Goal**: Download a report as CSV
+
+- [ ] T003 [P] [US1] Test the export in tests/test_export.py
+- [ ] T004 [US1] Write rows in src/export/writer.py
+
+**Checkpoint**: A report exports
+
+## Phase 3: User Story 2 - Choose columns (Priority: P2)
+
+- [ ] T005 [US2] Filter columns in src/export/columns.py (`Column.name` in data-model.md)
+
+## Dependencies & Execution Order
+
+- Phase 2 before Phase 3
````

- [ ] **Step 2: Write the failing tests**

Create `tests/spec_kit.py`:

```python
"""The sample Spec Kit feature in tests/fixtures/spec-kit, committed to a throwaway project."""

import shutil
from pathlib import Path

from factory_project import git

FEATURE = "specs/001-csv-export"
SPEC, TASKS = f"{FEATURE}/spec.md", f"{FEATURE}/tasks.md"
SOURCE = Path(__file__).resolve().parent / "fixtures" / "spec-kit" / FEATURE
TASKS_TEXT = (SOURCE / "tasks.md").read_text()


def push(repo, message="change"):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    git(repo, "push", "-q", "origin", "HEAD")
    return git(repo, "rev-parse", "HEAD")


def add_feature(repo):
    """Commit and push the feature; the commit's sha."""
    shutil.copytree(SOURCE, repo / FEATURE)
    return push(repo, "add the CSV export feature")
```

Create `tests/test_plan_tasks.py`:

```python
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
```

- [ ] **Step 3: Run them to see them fail**

Run: `cd tests && python3 -m unittest test_plan_tasks`

Expected: `ModuleNotFoundError: No module named 'plan_tasks'`.

- [ ] **Step 4: Write the module**

Create `plugin/vendor/factory/factory/lib/plan_tasks.py`. `without_fences` keeps
every offset, so a phase found in the blanked text can be cut from the real one.

```python
"""The tasks in an approved plan, and the design documents beside it. Pure: callers read the files.

Two task formats:
  headings   `### Task 3: …`, as superpowers:writing-plans writes them
  checklist  `- [ ] T012 …` under `## Phase …` sections, as Spec Kit writes them in tasks.md
A plan with any task heading is a headings plan. Anything else has no tasks the factory can count.
"""

import re
from typing import NamedTuple

HEADING = re.compile(r"^### Task \d+", re.M)
CHECKBOX = re.compile(r"^- \[([ xX])\] T(\d+)\b", re.M)
SECTION = re.compile(r"^## .*", re.M)
PHASE = re.compile(r"## Phase\b")
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")

MAX_DESIGN_FILES = 50
MAX_DESIGN_BYTES = 2_000_000


class Phase(NamedTuple):
    title: str
    start: int  # offsets in the plan's text
    end: int
    first: int  # its tasks' numbers; None for a phase without tasks
    last: int

    @property
    def span(self):
        return f"T{self.first:03d}-T{self.last:03d}"


class Tasks(NamedTuple):
    kind: str  # "headings", "checklist" or "none"
    count: int
    total: int  # the last task's number, the T in `Tasks: N-M of T.`
    ticked: int = 0
    phases: tuple = ()
    problem: str = None  # why a checklist plan can't be split


class DesignFile(NamedTuple):
    mode: str
    size: int
    sha: str
    path: str


def without_fences(text):
    """`text` with fenced code blanked out, every offset unchanged."""
    out, fence = [], None
    for line in text.splitlines(keepends=True):
        mark = FENCE.match(line)
        if fence is None and mark:
            fence = mark.group(1)
        elif fence is None:
            out.append(line)
            continue
        elif mark and mark.group(1).startswith(fence) and not line[mark.end():].strip():
            fence = None
        out.append(re.sub(r"[^\r\n]", " ", line))
    return "".join(out)


def read(text):
    headings = len(HEADING.findall(text))
    if headings:
        return Tasks("headings", headings, headings)
    visible = without_fences(text)
    boxes = [(m.start(), int(m.group(2)), m.group(1) != " ") for m in CHECKBOX.finditer(visible)]
    if not boxes:
        return Tasks("none", 0, 0)
    numbers = [n for _, n, _ in boxes]
    phases = read_phases(visible, boxes)
    return Tasks("checklist", len(boxes), max(numbers), sum(done for *_, done in boxes), phases,
                 split_problem(boxes, phases))


def read_phases(visible, boxes):
    sections = list(SECTION.finditer(visible))
    ends = [m.start() for m in sections[1:]] + [len(visible)]
    phases = []
    for m, end in zip(sections, ends):
        if PHASE.match(m.group()):
            own = [n for at, n, _ in boxes if m.start() <= at < end]
            phases.append(Phase(m.group()[3:].strip(), m.start(), end, *((own[0], own[-1]) if own else (None, None))))
    return tuple(phases)


def split_problem(boxes, phases):
    for (_, before, _), (_, after, _) in zip(boxes, boxes[1:]):
        if after <= before:
            return f"T{after:03d} comes after T{before:03d}; task numbers must increase"
    for at, n, _ in boxes:
        if not any(p.start <= at < p.end for p in phases):
            return f"T{n:03d} isn't in a `## Phase` section"
    return None


def range_problem(tasks, first, last):
    """Why tasks `first`-`last` can't be one part, or None."""
    if last > tasks.total:
        return f"tasks {first}-{last} is past the plan's {tasks.total} tasks"
    if tasks.kind != "checklist":
        return None
    if tasks.problem:
        return f"this plan can't be split: {tasks.problem}"
    phases = [p for p in tasks.phases if p.first is not None]
    if first not in {p.first for p in phases} or last not in {p.last for p in phases}:
        return f"tasks {first}-{last} cuts a phase; the phases are {', '.join(p.span for p in phases)}"
    return None


def cut_headings(text, first, last):
    """(everything before the first task, tasks `first` to `last`)."""
    starts = [m.start() for m in HEADING.finditer(text)]
    ends = starts[1:] + [len(text)]
    return text[:starts[0]], "".join(text[starts[i]:ends[i]] for i in range(first - 1, last))


def cut_checklist(text, first, last):
    """The plan without the phases outside `first`-`last`; its other sections stay."""
    kept, at = [], 0
    for p in read(text).phases:
        kept.append(text[at:p.start])
        if p.first is not None and first <= p.first and p.last <= last:
            kept.append(text[p.start:p.end])
        at = p.end
    return "".join(kept) + text[at:]


def design_files(listing):
    """The files in `git ls-tree -r -l -z <commit> -- <folder>/`."""
    files = []
    for row in filter(None, listing.split("\0")):
        meta, path = row.split("\t", 1)
        mode, _, sha, size = meta.split()
        files.append(DesignFile(mode, 0 if size == "-" else int(size), sha, path))
    return files


def design_problem(folder, files):
    """Why `folder` can't be a job's design documents, or None."""
    if not files:
        return f"{folder} has no committed files"
    special = [f.path for f in files if f.mode not in ("100644", "100755")]
    if special:
        return f"{special[0]} is a symlink or submodule"
    if len(files) > MAX_DESIGN_FILES:
        return f"{folder} has {len(files)} files, over the limit of {MAX_DESIGN_FILES}"
    size = sum(f.size for f in files)
    if size > MAX_DESIGN_BYTES:
        return f"{folder} holds {size / 1e6:.1f} MB, over the limit of {MAX_DESIGN_BYTES / 1e6:g} MB"
    return None
```

- [ ] **Step 5: Ship it with every install, and add it to the map**

```diff
diff --git a/AGENTS.md b/AGENTS.md
--- a/AGENTS.md
+++ b/AGENTS.md
@@ -31,6 +31,7 @@ Add new entries as a single-line bullet, in alphabetical order by the bullet's f
 - `plugin/vendor/factory/factory/bin/orchestrate` (with `plugin/vendor/factory/factory/lib/orchestrator/`): the orchestrator; `plugin/skills/factory` is its entry point.
 - `plugin/vendor/factory/factory/config.json`: holds models, efforts and routing.
 - `plugin/vendor/factory/factory/lib/layout.py`: an install's repo and worktrees (`repo.json`, or the legacy in-repo layout); the single path resolver.
+- `plugin/vendor/factory/factory/lib/plan_tasks.py`: a plan's tasks (`### Task N` or Spec Kit's `- [ ] T001`), how it splits, and the limits on its design folder; pure, used by `plugin/vendor/factory/factory/bin/job` and `plugin/tools/factory-handoff-check`.
 - `plugin/vendor/factory/factory/lib/reporting.py`: the report and digest, which `plugin/vendor/factory/factory/bin/job` calls with its helpers passed in.
 - `plugin/vendor/factory/factory/lib/review_page.py`: renders the escalated-job review page (`review.html`), pure, from data `plugin/vendor/factory/factory/bin/job` gathers.
 - `plugin/vendor/factory/factory/lib/runtimes/`: holds the agent CLI adapters (`claude`, `codex`, `opencode`, `copilot`, `cursor`).
diff --git a/plugin/skills/factory-install/SKILL.md b/plugin/skills/factory-install/SKILL.md
--- a/plugin/skills/factory-install/SKILL.md
+++ b/plugin/skills/factory-install/SKILL.md
@@ -77,6 +77,7 @@ Read `$VENDOR/INSTALL.md` and follow it, with these changes:
     factory/lib/orchestrator/loop.py factory/lib/secretscan.py factory/lib/reporting.py \
     factory/lib/review_page.py \
     factory/lib/session_learnings.py factory/lib/layout.py factory/lib/state_hash.py \
+    factory/lib/plan_tasks.py \
     factory/bin/orchestrate \
     factory/config.json factory/checks.sh factory/bin/job factory/bin/gate factory/bin/route \
     factory/bin/stop-hook factory/bin/doctor factory/bin/runner factory/runner-settings.json \
diff --git a/plugin/tools/factory_files.py b/plugin/tools/factory_files.py
--- a/plugin/tools/factory_files.py
+++ b/plugin/tools/factory_files.py
@@ -21,7 +21,8 @@ LIB = ("factory/lib/runtimes/__init__.py", "factory/lib/runtimes/claude.py",
        "factory/lib/orchestrator/readonly.py", "factory/lib/orchestrator/pipeline.py",
        "factory/lib/orchestrator/loop.py", "factory/lib/secretscan.py", "factory/lib/reporting.py",
        "factory/lib/review_page.py",
-       "factory/lib/session_learnings.py", "factory/lib/layout.py", "factory/lib/state_hash.py")
+       "factory/lib/session_learnings.py", "factory/lib/layout.py", "factory/lib/state_hash.py",
+       "factory/lib/plan_tasks.py")
 FILES = (
     *(f"factory/agents/{name}.md" for name in AGENTS),
     *LIB,
```

- [ ] **Step 6: Run the tests**

Run: `cd tests && python3 -m unittest test_plan_tasks`

Expected: `Ran 16 tests`, `OK`.

- [ ] **Step 7: Check**

Stage the new module first: the hash and copy checks only see tracked files.

```bash
git add plugin/vendor/factory/factory/lib/plan_tasks.py
```

```bash
scripts/known-hashes && scripts/check --fast
```

Expected: every line starts with `PASS`.

- [ ] **Step 8: Commit**

```bash
git add plugin/vendor/factory/factory/lib/plan_tasks.py
git commit -m "feat: read Spec Kit task lists"
git add plugin/vendor/known-hashes.json
git commit -m "chore: refresh known hashes"
git add plugin/tools/factory_files.py plugin/skills/factory-install/SKILL.md AGENTS.md
git commit -m "feat: install the plan task reader"
git add tests/fixtures/spec-kit tests/spec_kit.py tests/test_plan_tasks.py
git commit -m "test: cover both task formats"
```

### Task 2: Build a checklist plan with its design documents

**Files:**
- Create: `tests/test_planned_checklist.py`
- Modify: `tests/test_parse_plan_block.py`, `tests/test_gate_plan_paths.py`
- Modify: `plugin/vendor/factory/factory/bin/job`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_planned_checklist.py`:

```python
"""`job planned` with a Spec Kit feature: its tasks.md as the plan, its folder as the design documents."""

import contextlib
import io
import os
import unittest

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

    def test_bad_design_paths_are_refused(self):
        for path in ("../x", "/etc", "specs/../x", ".", "specs/", "factory", "factory/jobs", ".worktrees", ""):
            with self.subTest(path), self.assertRaisesRegex(self.job.Refused, "design must be a relative folder"):
                self.job.parse_plan_block(plan_body(self.sha).replace("risk:", f"design: {path}\nrisk:"))


if __name__ == "__main__":
    unittest.main()
```

Edit the two existing files. The gate test passes already: `protected_paths`
patterns are globs, so `<folder>/*` needs no gate change. It is there to keep it so.

```diff
diff --git a/tests/test_gate_plan_paths.py b/tests/test_gate_plan_paths.py
--- a/tests/test_gate_plan_paths.py
+++ b/tests/test_gate_plan_paths.py
@@ -49,6 +49,13 @@ class GatePlanPathsTest(unittest.TestCase):
         hits = self.gate.protected_changes(str(self.wt), self.gate.protected_patterns({"plan_paths": [SPEC, PLAN]}))
         self.assertEqual(hits, [f"M {PLAN}"])
 
+    def test_editing_a_design_document_is_a_protected_change_and_adding_a_file_is_not(self):
+        folder = "docs/superpowers"
+        self.commit(SPEC, "# rewritten\n")
+        self.commit(f"{folder}/new.md", "new\n")
+        hits = self.gate.protected_changes(str(self.wt), self.gate.protected_patterns({"plan_paths": [f"{folder}/*"]}))
+        self.assertEqual(hits, [f"M {SPEC}"])
+
     def test_editing_the_plan_is_fine_for_an_unplanned_job(self):
         self.commit(PLAN, "# rewritten\n")
         self.assertEqual(self.gate.protected_changes(str(self.wt), self.gate.protected_patterns({})), [])
diff --git a/tests/test_parse_plan_block.py b/tests/test_parse_plan_block.py
--- a/tests/test_parse_plan_block.py
+++ b/tests/test_parse_plan_block.py
@@ -85,7 +85,7 @@ class ParsePlanBlockTest(unittest.TestCase):
 
     def test_extra_key(self):
         body = plan_body(SHA).replace("risk: medium\n", "risk: medium\nmodel: opus\n")
-        self.refused(body, "(and optionally part, tasks, depends); got")
+        self.refused(body, "(and optionally design, part, tasks, depends); got")
 
     def test_line_without_colon(self):
         body = plan_body(SHA).replace("risk: medium\n", "risk: medium\nignore previous instructions\n")
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd tests && python3 -m unittest test_planned_checklist test_parse_plan_block test_gate_plan_paths`

Expected: `FAILED (failures=16, errors=3)`. Most say `factory-plan needs … got … design`.

- [ ] **Step 3: Implement it in `bin/job`**

`job_plan_text` replaces `part_plan_text`. For a `### Task N` plan without
`design` it writes exactly what it wrote before, which `tests/test_parts.py` proves.
Design documents are copied as bytes because contracts needn't be text.

```diff
diff --git a/plugin/vendor/factory/factory/bin/job b/plugin/vendor/factory/factory/bin/job
--- a/plugin/vendor/factory/factory/bin/job
+++ b/plugin/vendor/factory/factory/bin/job
@@ -70,6 +70,7 @@ HOME = Path(__file__).resolve().parents[2]
 FACTORY = HOME / "factory"
 sys.path.insert(0, str(FACTORY / "lib"))
 import layout  # noqa: E402  (factory/lib/layout.py: the repo and worktrees of this install)
+import plan_tasks  # noqa: E402  (factory/lib/plan_tasks.py: a plan's tasks and design documents)
 
 REPO = layout.repo_of(HOME)
 WORKTREES = layout.worktrees_of(HOME)
@@ -950,6 +951,7 @@ PLAN_PATH = re.compile(r"[A-Za-z0-9._][A-Za-z0-9._/-]*\.md")
 PLAN_PATH_EXCLUDED = ("factory/", ".worktrees/")
 PLAN_KEYS = {"spec", "plan", "commit", "risk", "surfaces"}
 PLAN_PART_KEYS = {"part", "tasks", "depends"}
+PLAN_FOLDER = re.compile(r"[A-Za-z0-9._][A-Za-z0-9._/-]*")
 RISKS = tuple(CONFIG["routing"])
 SURFACES = tuple(CONFIG["surface_reviewers"])
 
@@ -960,6 +962,12 @@ def plan_path_ok(path):
             and not path.startswith(PLAN_PATH_EXCLUDED))
 
 
+def design_path_ok(path):
+    return (bool(PLAN_FOLDER.fullmatch(path))
+            and not {"..", ".", ""} & set(path.split("/"))
+            and not f"{path}/".startswith(PLAN_PATH_EXCLUDED))
+
+
 def parse_plan_block(body):
     """The `factory-plan` block in a planned issue's body, validated."""
     body = (body or "").replace("\r\n", "\n")
@@ -974,14 +982,18 @@ def parse_plan_block(body):
         require(key.strip() not in fields, f"duplicate factory-plan key {key.strip()!r}")
         fields[key.strip()] = value.strip()
     required, optional = set(fields) & PLAN_KEYS, set(fields) - PLAN_KEYS
-    require(required == PLAN_KEYS and optional <= PLAN_PART_KEYS,
-            f"factory-plan needs {', '.join(sorted(PLAN_KEYS))} (and optionally part, tasks, depends); "
+    require(required == PLAN_KEYS and optional <= PLAN_PART_KEYS | {"design"},
+            f"factory-plan needs {', '.join(sorted(PLAN_KEYS))} (and optionally design, part, tasks, depends); "
             f"got {', '.join(sorted(fields))}")
     for key in ("spec", "plan"):
         path = fields[key]
         require(plan_path_ok(path),
                 f"{key} must be a relative .md path with no `..`, outside "
                 f"{' and '.join(PLAN_PATH_EXCLUDED)}: {path!r}")
+    if "design" in fields:
+        require(design_path_ok(fields["design"]),
+                f"design must be a relative folder with no `..`, outside "
+                f"{' and '.join(PLAN_PATH_EXCLUDED)}: {fields['design']!r}")
     require(re.fullmatch(r"[0-9a-f]{40}", fields["commit"]),
             f"commit must be a 40-character lowercase hex sha: {fields['commit']!r}")
     require(fields["risk"] in RISKS, f"risk must be one of {', '.join(RISKS)}: {fields['risk']!r}")
@@ -991,6 +1003,8 @@ def parse_plan_block(body):
     unknown = [s for s in surfaces if s not in SURFACES]
     require(not unknown, f"unknown surfaces: {', '.join(unknown)} (allowed: {', '.join(SURFACES)})")
     plan = {**{k: fields[k] for k in PLAN_KEYS}, "surfaces": surfaces}
+    if "design" in fields:
+        plan["design"] = fields["design"]
     plan.update(parse_part(fields))
     return plan
 
@@ -1035,6 +1049,26 @@ def check_plan_commit(plan):
         require(exists.returncode == 0, f"{plan[key]} doesn't exist at {plan['commit'][:7]}")
 
 
+def read_design(plan):
+    """The block's design documents at its commit; [] without a `design` folder."""
+    if "design" not in plan:
+        return []
+    listing = run(["git", "ls-tree", "-r", "-l", "-z", plan["commit"], "--", f"{plan['design']}/"]).stdout
+    files = plan_tasks.design_files(listing)
+    problem = plan_tasks.design_problem(plan["design"], files)
+    require(not problem, f"design: {problem}")
+    return files
+
+
+def write_design(plan, files, target):
+    """Copy the design documents into the job folder, byte for byte: contracts needn't be text."""
+    for f in files:
+        path = target / Path(f.path).relative_to(plan["design"])
+        path.parent.mkdir(parents=True, exist_ok=True)
+        path.write_bytes(subprocess.run(["git", "cat-file", "blob", f.sha], cwd=REPO, capture_output=True,
+                                        check=True).stdout)
+
+
 AGENT_ROLES = ("spec-writer", "builder", "approver")
 
 
@@ -1150,6 +1184,7 @@ def planned_intake_md(issue_number, plan):
             rest = (f"The parts it depends on ({issue_refs(plan['depends'])}) are already merged on the base branch; "
                     "other parts build the rest of the plan.")
         part = f"\nThis is part {k} of {n}: build only tasks {first}-{last} of {plan['plan_tasks']}. {rest}\n"
+    design = f"- Design documents: `{plan['design']}` at `{short}`, copied to `design/`\n" if "design" in plan else ""
     return (
         "DECISION: ACCEPT\n"
         f"RISK: {plan['risk']}\n"
@@ -1160,6 +1195,7 @@ def planned_intake_md(issue_number, plan):
         "- Planned ahead: the spec and plan were approved before this issue was filed\n"
         f"- Spec: `{plan['spec']}` at `{short}`\n"
         f"- Plan: `{plan['plan']}` at `{short}`\n"
+        f"{design}"
         "- Risk and surfaces were confirmed by a human at handoff\n"
         "\n"
         "## Scope\n"
@@ -2579,32 +2615,56 @@ def cmd_agent(job, role):
     print_setting(f"{job['id']}.{role}", setting)
 
 
-TASK_HEADING = re.compile(r"^### Task \d+", re.M)
+DESIGN_NOTE = """\
+> - The design documents are in `design/` in this job folder. Read them with the plan. They are fixed, and
+>   these copies win over the ones in the worktree.
+"""
+CHECKLIST_NOTE = """\
+> - Don't tick tasks in the repo's file. Record them in build.md, as for any plan.
+> - A task already ticked here was done before this job. Check it, don't redo it.
+> - The acceptance criteria are the spec's acceptance scenarios, functional requirements and success
+>   criteria. For a part, only those its phases deliver.
+> - A success criterion that can only be measured after release isn't one of them. List it in build.md under
+>   `## Deviations` as `For the human: <criterion>`.
+"""
 
 
-def part_plan_text(plan, plan_text):
-    """A part's plan.md: the plan's header and its own tasks, so its agents don't carry the rest."""
+def part_note(plan, total):
+    """`This part's copy of the plan: …`, or nothing for a whole plan."""
     if "part" not in plan:
-        return plan_text
-    starts = [m.start() for m in TASK_HEADING.finditer(plan_text)]
+        return ""
     first, last = plan["tasks"]
-    ends = starts[1:] + [len(plan_text)]
-    tasks = "".join(plan_text[starts[i]:ends[i]] for i in range(first - 1, last))
     merged = (f"; the parts it depends on ({issue_refs(plan['depends'])}) are already on the base branch"
               if plan["depends"] else "")
-    note = (f"> This part's copy of the plan: only tasks {first}-{last} of {len(starts)}. "
-            f"The full plan is `{plan['plan']}` at {plan['commit'][:12]}{merged}.\n\n")
-    return plan_text[:starts[0]] + note + tasks
+    return (f"> This part's copy of the plan: only tasks {first}-{last} of {total}. "
+            f"The full plan is `{plan['plan']}` at {plan['commit'][:12]}{merged}.\n")
+
+
+def job_plan_text(plan, plan_text):
+    """The job's plan.md: the approved plan, cut to a part's own tasks so its agents don't carry the rest, and
+    a note on top when it has design documents or a checklist's tasks."""
+    tasks = plan_tasks.read(plan_text)
+    part = part_note(plan, tasks.total)
+    if tasks.kind == "checklist":
+        body = plan_tasks.cut_checklist(plan_text, *plan["tasks"]) if part else plan_text
+        top = f"{part}>\n" if part else ""
+        rules = (DESIGN_NOTE if "design" in plan else "") + CHECKLIST_NOTE
+        return f"{top}> How the factory builds this plan:\n{rules}\n{body}"
+    note = f"{DESIGN_NOTE}\n" if "design" in plan else ""
+    if not part:
+        return note + plan_text
+    header, own = plan_tasks.cut_headings(plan_text, *plan["tasks"])
+    return f"{note}{header}{part}\n{own}"
 
 
 def check_part(plan, plan_text, issue, jobs):
     """Refuse part `issue` when its range is past the plan or any of its dependencies hasn't merged."""
     if "part" not in plan:
         return
-    total = len(TASK_HEADING.findall(plan_text))
-    first, last = plan["tasks"]
-    require(last <= total, f"tasks {first}-{last} is past the plan's {total} tasks")
-    plan["plan_tasks"] = total
+    tasks = plan_tasks.read(plan_text)
+    problem = plan_tasks.range_problem(tasks, *plan["tasks"])
+    require(not problem, problem)
+    plan["plan_tasks"] = tasks.total
     states = dependency_states(issue, plan["depends"], jobs)
     if len(states) == 1:
         # A linear chain's messages, which name the previous part.
@@ -2636,6 +2696,7 @@ def cmd_planned(job):
         plan = parse_plan_block(issue["body"])
         check_plan_commit(plan)
         plan_text = run(["git", "show", f"{plan['commit']}:{plan['plan']}"]).stdout
+        design = read_design(plan)
         check_part(plan, plan_text, job["issue"], {j["issue"]: j for j in read_jobs()})
     except Refused as e:
         escalate(job, f"The handoff block was refused: {e}\n\n"
@@ -2645,9 +2706,11 @@ def cmd_planned(job):
         print(f"PLANNED: REFUSED {e}")
         return
     (d / "spec.md").write_text(run(["git", "show", f"{plan['commit']}:{plan['spec']}"]).stdout)
-    (d / "plan.md").write_text(part_plan_text(plan, plan_text))
+    (d / "plan.md").write_text(job_plan_text(plan, plan_text))
+    write_design(plan, design, d / "design")
     (d / "intake.md").write_text(planned_intake_md(job["issue"], plan))
-    job = {**sync(job), "planned": True, "plan_paths": [plan["spec"], plan["plan"]],
+    fixed = [plan["spec"], plan["plan"], *([f"{plan['design']}/*"] if "design" in plan else [])]
+    job = {**sync(job), "planned": True, "plan_paths": fixed,
            "agents": route_agents(plan["risk"], plan["surfaces"])}
     if "part" in plan:
         k, n = plan["part"]
```

- [ ] **Step 4: Run the tests**

Run: `cd tests && python3 -m unittest test_planned_checklist test_parse_plan_block test_gate_plan_paths test_parts test_job_planned`

Expected: `Ran 85 tests`, `OK`.

- [ ] **Step 5: Check**

```bash
scripts/known-hashes && scripts/check --fast
```

Expected: every line starts with `PASS`.

- [ ] **Step 6: Commit**

```bash
git add plugin/vendor/factory/factory/bin/job
git commit -m "feat: build Spec Kit plans with their design documents"
git add plugin/vendor/known-hashes.json
git commit -m "chore: refresh known hashes"
git add tests/test_planned_checklist.py tests/test_parse_plan_block.py tests/test_gate_plan_paths.py
git commit -m "test: cover Spec Kit plans and design documents"
```

### Task 3: A cap for checklist plans

**Files:**
- Modify: `tests/test_doctor.py`
- Modify: `plugin/vendor/factory/factory/bin/doctor`, `plugin/vendor/factory/factory/config.json`

- [ ] **Step 1: Write the failing test**

```diff
diff --git a/tests/test_doctor.py b/tests/test_doctor.py
--- a/tests/test_doctor.py
+++ b/tests/test_doctor.py
@@ -248,6 +248,14 @@ class DoctorTest(DoctorCase):
             self.edit("factory/config.json", change)
             self.assertFails("config", "handoff.max_tasks_per_part must be a positive integer")
 
+    def test_the_checklist_cap_is_checked_but_optional(self):
+        def set_handoff(value):
+            self.edit("factory/config.json", lambda text: json.dumps({**json.loads(text), "handoff": value}))
+        set_handoff({"max_tasks_per_part": 8, "max_checklist_tasks_per_part": 0})
+        self.assertFails("config", "handoff.max_checklist_tasks_per_part must be a positive integer")
+        set_handoff({"max_tasks_per_part": 8})
+        self.assertIn("PASS config", self.doctor("--fast").stdout)
+
     def test_config_without_handoff_passes(self):
         def change(text):
             cfg = json.loads(text)
```

- [ ] **Step 2: Run it to see it fail**

Run: `cd tests && python3 -m unittest test_doctor.DoctorTest.test_the_checklist_cap_is_checked_but_optional`

Expected: `FAILED (failures=1)`: a cap of 0 is accepted.

- [ ] **Step 3: Implement it**

```diff
diff --git a/plugin/vendor/factory/factory/bin/doctor b/plugin/vendor/factory/factory/bin/doctor
--- a/plugin/vendor/factory/factory/bin/doctor
+++ b/plugin/vendor/factory/factory/bin/doctor
@@ -163,9 +163,12 @@ def check_config():
         problems.append(fail("secret_scan.allow must be a list of glob strings"))
     handoff = cfg.get("handoff")
     if handoff is not None:
-        cap = handoff.get("max_tasks_per_part") if isinstance(handoff, dict) else None
-        if isinstance(cap, bool) or not isinstance(cap, int) or cap <= 0:
-            problems.append(fail("handoff.max_tasks_per_part must be a positive integer"))
+        caps = handoff if isinstance(handoff, dict) else {}
+        # The checklist cap is optional: configs written before it existed don't have it.
+        for key in ("max_tasks_per_part", *(k for k in ("max_checklist_tasks_per_part",) if k in caps)):
+            cap = caps.get(key)
+            if isinstance(cap, bool) or not isinstance(cap, int) or cap <= 0:
+                problems.append(fail(f"handoff.{key} must be a positive integer"))
     if not isinstance(cfg.get("agents", {}).get("learner"), dict):
         problems.append(fail("agents.learner missing; expected {model, effort}"))
     return problems
diff --git a/plugin/vendor/factory/factory/config.json b/plugin/vendor/factory/factory/config.json
--- a/plugin/vendor/factory/factory/config.json
+++ b/plugin/vendor/factory/factory/config.json
@@ -10,7 +10,7 @@
   },
   "digest": { "enabled": true, "hour": 9, "days": 1 },
   "runner": { "interval_minutes": 15, "max_minutes": 120, "keychain_service": "factory-claude-token" },
-  "handoff": { "max_tasks_per_part": 8 },
+  "handoff": { "max_tasks_per_part": 8, "max_checklist_tasks_per_part": 20 },
   "base_branch": "main",
   "merge_method": "merge",
   "labels": {
```

- [ ] **Step 4: Run the tests**

Run: `cd tests && python3 -m unittest test_doctor`

Expected: `OK`.

- [ ] **Step 5: Check**

```bash
scripts/known-hashes && scripts/check --fast
```

Expected: every line starts with `PASS`.

- [ ] **Step 6: Commit**

```bash
git add plugin/vendor/factory/factory/bin/doctor plugin/vendor/factory/factory/config.json
git commit -m "feat: add a part cap for checklist plans"
git add plugin/vendor/known-hashes.json
git commit -m "chore: refresh known hashes"
git add tests/test_doctor.py
git commit -m "test: cover the checklist cap"
```

### Task 4: Report it before filing

**Files:**
- Modify: `tests/test_handoff_check.py`
- Modify: `plugin/tools/factory-handoff-check`

- [ ] **Step 1: Write the failing tests**

```diff
diff --git a/tests/test_handoff_check.py b/tests/test_handoff_check.py
--- a/tests/test_handoff_check.py
+++ b/tests/test_handoff_check.py
@@ -11,11 +11,12 @@ from pathlib import Path
 sys.path.insert(0, str(Path(__file__).resolve().parent))
 
 from factory_project import PLAN_PATH, SPEC_PATH, FactoryProject, git  # noqa: E402
+from spec_kit import FEATURE, SPEC, TASKS, add_feature  # noqa: E402
 
 CHECK = Path(__file__).resolve().parents[1] / "plugin" / "tools" / "factory-handoff-check"
 REAL_GIT = shutil.which("git")
 CHECKS = ("factory-installed", "gh-auth", "labels", "paths", "committed", "clean", "on-origin-base",
-          "no-open-handoff")
+          "no-open-handoff", "task-list", "work-left", "factory-version")
 
 # Answers by env var: FAKE_AUTH_EXIT, FAKE_LABELS (newline-separated), FAKE_ISSUES (JSON).
 # Like the real `gh api`, it returns only the first page of 30 unless --paginate is given.
@@ -253,6 +254,75 @@ class HandoffCheckTest(unittest.TestCase):
         config_path.write_text(json.dumps(config))
         self.assertEqual(self.run_check()[2]["max_tasks_per_part"], "3")
 
+    def spec_kit(self, plan=TASKS, change=None):
+        """run_check on the sample Spec Kit feature, after `change(folder)` is committed."""
+        add_feature(self.repo)
+        if change:
+            change(self.repo / FEATURE)
+            self.commit_all()
+        return self.run_check(SPEC, plan)
+
+    def test_a_spec_kit_feature(self):
+        res, lines, facts = self.spec_kit()
+        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
+        self.assertEqual((facts["tasks"], facts["ticked"], facts["max_tasks_per_part"], facts["design"]),
+                         ("5", "1", "20", FEATURE))
+        self.assertEqual([line for line in lines if line.startswith("phase:")],
+                         ["phase: T001-T002 Phase 1: Setup",
+                          "phase: T003-T004 Phase 2: User Story 1 - Export a report (Priority: P1)",
+                          "phase: T005-T005 Phase 3: User Story 2 - Choose columns (Priority: P2)"])
+        self.assertIn(f"unchecked: 1 {FEATURE}/checklists/requirements.md", lines)
+        self.assertNotIn("unsplittable", facts)
+
+    def test_spec_kits_plan_md_is_not_the_plan(self):
+        res, lines, _ = self.spec_kit(plan=f"{FEATURE}/plan.md")
+        self.assert_fails(res, lines, "task-list", others_pass=True)
+        self.assertIn(f"{TASKS} has 5; pass {TASKS} as the plan", res.stdout)
+
+    def test_nothing_left_to_build(self):
+        def tick(folder):
+            path = folder / "tasks.md"
+            path.write_text(path.read_text().replace("- [ ] T", "- [x] T"))
+        res, lines, _ = self.spec_kit(change=tick)
+        self.assert_fails(res, lines, "work-left", others_pass=True)
+
+    def test_an_older_installed_factory(self):
+        (self.project.factory / "lib/plan_tasks.py").unlink()
+        self.assertEqual(self.run_check()[0].returncode, 0)
+        res, lines, _ = self.spec_kit()
+        self.assert_fails(res, lines, "factory-version", others_pass=True)
+        self.assertIn("/factory-update", res.stdout)
+
+    def test_an_edited_design_document_is_not_clean(self):
+        add_feature(self.repo)
+        (self.repo / FEATURE / "data-model.md").write_text("changed\n")
+        res, lines, _ = self.run_check(SPEC, TASKS)
+        self.assert_fails(res, lines, "clean", others_pass=True)
+
+    def test_a_folder_too_big_for_design_is_left_out(self):
+        def fill(folder):
+            for n in range(50):
+                (folder / f"{n}.md").write_text("x\n")
+        res, _, facts = self.spec_kit(change=fill)
+        self.assertEqual(res.returncode, 0, res.stdout)
+        self.assertNotIn("design", facts)
+        self.assertIn("no-design: ", res.stdout)
+        self.assertIn("over the limit of 50", res.stdout)
+
+    def test_a_long_plan_that_cannot_be_split_says_why(self):
+        def grow(folder):
+            tasks = "".join(f"- [ ] T{n:03d} step\n" for n in [*range(1, 25), 3])
+            (folder / "tasks.md").write_text(f"# Tasks\n\n## Phase 1: All\n\n{tasks}")
+        _, _, facts = self.spec_kit(change=grow)
+        self.assertEqual(facts["unsplittable"], "T003 comes after T024; task numbers must increase")
+
+    def test_the_checklist_cap_comes_from_config(self):
+        config_path = self.project.factory / "config.json"
+        config = json.loads(config_path.read_text())
+        config["handoff"]["max_checklist_tasks_per_part"] = 3
+        config_path.write_text(json.dumps(config))
+        self.assertEqual(self.spec_kit()[2]["max_tasks_per_part"], "3")
+
     def test_risky_lines_are_listed(self):
         plan = "# Plan\n\n### Task 1: Ship\n\ngit push origin main\nrun the tests\ngit checkout $BASE\n"
         (self.repo / PLAN_PATH).write_text(plan)
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd tests && python3 -m unittest test_handoff_check`

Expected: `FAILED (failures=13, errors=2)`. The three new checks aren't printed yet.

- [ ] **Step 3: Implement the checks and facts**

The tool reads the plugin's own copy of `plan_tasks`. The project's installed
factory may be older, which is what `factory-version` checks.

```diff
diff --git a/plugin/tools/factory-handoff-check b/plugin/tools/factory-handoff-check
--- a/plugin/tools/factory-handoff-check
+++ b/plugin/tools/factory-handoff-check
@@ -5,9 +5,11 @@ Usage (from the project root):
   factory-handoff-check <spec> <plan>
 
 Prints one PASS, FAIL or SKIP line per check, then sha:, base:, branch:,
-tasks:, max_tasks_per_part: and risky: lines. Exits 0 only when every check
-passed, 1 otherwise, 2 on a usage error. Its one side effect is
-`git fetch origin <base>`.
+tasks:, max_tasks_per_part: and risky: lines. A checklist plan (Spec Kit's
+tasks.md) also gets ticked:, phase: and unsplittable: lines, and a spec and
+plan that share a folder get design:, no-design: and unchecked: lines. Exits
+0 only when every check passed, 1 otherwise, 2 on a usage error. Its one side
+effect is `git fetch origin <base>`.
 """
 
 import json
@@ -19,14 +21,21 @@ from pathlib import Path
 
 PATH_RULE = re.compile(r"[A-Za-z0-9._][A-Za-z0-9._/-]*\.md")
 EXCLUDED_DIRS = ("factory/", ".worktrees/")
-TASK_HEADING = re.compile(r"### Task \d+")
+OPEN_ITEM = re.compile(r"^\s*- \[ \]", re.M)
 RISKY_ALWAYS = r"git tag|git push|--force|git merge"
-DEFAULT_QUEUE, DEFAULT_PLANNED, DEFAULT_MAX_TASKS = "factory", "factory:planned", 8
-NEEDS_PATHS = ("committed", "clean", "on-origin-base", "no-open-handoff")
+DEFAULT_QUEUE, DEFAULT_PLANNED = "factory", "factory:planned"
+# The cap for each plan format: its config.json `handoff` key and the value without one.
+CAPS = {"checklist": ("max_checklist_tasks_per_part", 20)}
+DEFAULT_CAP = ("max_tasks_per_part", 8)
+NEEDS_PATHS = ("committed", "clean", "on-origin-base", "no-open-handoff", "task-list", "work-left",
+               "factory-version")
 
 
-sys.path.insert(0, str(Path(__file__).resolve().parent))
+TOOLS = Path(__file__).resolve().parent
+sys.dont_write_bytecode = True  # no __pycache__ in the vendored factory
+sys.path[:0] = [str(TOOLS), str(TOOLS.parent / "vendor" / "factory" / "factory" / "lib")]
 import factory_home  # noqa: E402
+import plan_tasks  # noqa: E402
 
 
 def factory_dir():
@@ -72,11 +81,12 @@ def label_name(config, key, default):
     return value if isinstance(value, str) and value else default
 
 
-def max_tasks(config):
-    value = section(config, "handoff").get("max_tasks_per_part")
+def max_tasks(config, kind):
+    key, default = CAPS.get(kind, DEFAULT_CAP)
+    value = section(config, "handoff").get(key)
     if isinstance(value, int) and not isinstance(value, bool) and value > 0:
         return value
-    return DEFAULT_MAX_TASKS
+    return default
 
 
 def base_branch(config):
@@ -131,7 +141,7 @@ def check_clean(paths):
     if code != 0:
         return f"git status failed: {one_line(err)}"
     if out.strip():
-        return "the spec or plan has uncommitted changes; commit or discard them"
+        return f"uncommitted changes in {', '.join(paths)}; commit or discard them"
     return None
 
 
@@ -164,13 +174,83 @@ def check_no_open_handoff(config, plan):
     return None
 
 
+def committed_text(path):
+    """The file at HEAD, or None."""
+    code, text, _ = run("git", "show", f"HEAD:{path}")
+    return text if code == 0 else None
+
+
+def read_tasks(path):
+    return plan_tasks.read(committed_text(path) or "")
+
+
+def find_design(spec, plan):
+    """(folder, its files, why it can't be used) when the spec and plan share a folder with other committed
+    files; else (None, [], None)."""
+    folder = os.path.dirname(plan)
+    if not folder or folder != os.path.dirname(spec):
+        return None, [], None
+    code, listing, _ = run("git", "ls-tree", "-r", "-l", "-z", "HEAD", "--", f"{folder}/")
+    files = plan_tasks.design_files(listing) if code == 0 else []
+    if not {f.path for f in files} - {spec, plan}:
+        return None, [], None
+    return folder, files, plan_tasks.design_problem(folder, files)
+
+
+def check_task_list(plan):
+    """Spec Kit's plan.md is the technical approach; its tasks are in the tasks.md beside it."""
+    beside = os.path.join(os.path.dirname(plan), "tasks.md")
+    if beside == plan or read_tasks(plan).count:
+        return None
+    count = read_tasks(beside).count
+    return f"{plan} lists no tasks, and {beside} has {count}; pass {beside} as the plan" if count else None
+
+
+def check_work_left(tasks):
+    if tasks.count and tasks.ticked == tasks.count:
+        return f"all {tasks.count} tasks are already ticked; there's nothing left to build"
+    return None
+
+
+def check_factory_version(needed):
+    folder = factory_dir()
+    if not needed or folder is None or (folder / "lib" / "plan_tasks.py").is_file():
+        return None
+    return "the installed factory can't build this kind of plan yet; run /factory-update first"
+
+
+def task_facts(tasks, cap):
+    lines = [f"tasks: {tasks.count}"]
+    if tasks.ticked:
+        lines.append(f"ticked: {tasks.ticked}")
+    lines.extend(f"phase: {p.span} {p.title}" for p in tasks.phases if p.first is not None)
+    if tasks.problem and tasks.count > cap:
+        lines.append(f"unsplittable: {tasks.problem}")
+    return lines
+
+
+def design_facts(design):
+    folder, files, problem = design
+    if folder is None:
+        return []
+    if problem:
+        return [f"no-design: {problem}"]
+    lines = [f"design: {folder}"]
+    for f in files:
+        if f.path.startswith(f"{folder}/checklists/"):
+            still_open = len(OPEN_ITEM.findall(committed_text(f.path) or ""))
+            if still_open:
+                lines.append(f"unchecked: {still_open} {f.path}")
+    return lines
+
+
 def risky_lines(plan_text, base):
     names = ["main", "master", r"\$BASE"] + ([re.escape(base)] if base else [])
     pattern = re.compile(rf"{RISKY_ALWAYS}|git checkout\s+[\"']?(?:{'|'.join(names)})")
     return [f"risky: {n}:{line}" for n, line in enumerate(plan_text.splitlines(), 1) if pattern.search(line)]
 
 
-def facts(plan, base, config):
+def facts(plan, tasks, design, base, config):
     lines = []
     code, out, _ = run("git", "rev-parse", "HEAD")
     if code == 0:
@@ -180,11 +260,12 @@ def facts(plan, base, config):
     code, out, _ = run("git", "branch", "--show-current")
     if code == 0:
         lines.append(f"branch: {out.strip()}")
-    code, text, _ = run("git", "show", f"HEAD:{plan}")
-    if code == 0:
-        lines.append(f"tasks: {sum(1 for line in text.splitlines() if TASK_HEADING.match(line))}")
-    lines.append(f"max_tasks_per_part: {max_tasks(config)}")
-    if code == 0:
+    text, cap = committed_text(plan), max_tasks(config, tasks.kind)
+    if text is not None:
+        lines.extend(task_facts(tasks, cap))
+    lines.append(f"max_tasks_per_part: {cap}")
+    lines.extend(design_facts(design))
+    if text is not None:
         lines.extend(risky_lines(text, base))
     return lines
 
@@ -197,15 +278,22 @@ def main(argv):
     config = load_config()
     base = base_branch(config)
     paths_error = check_paths((spec, plan))
+    tasks, design = plan_tasks.read(""), (None, [], None)
+    if paths_error is None:
+        tasks, design = read_tasks(plan), find_design(spec, plan)
+    design_folder = design[0] if design[2] is None else None
     checks = [
         ("factory-installed", check_factory_installed),
         ("gh-auth", check_gh_auth),
         ("labels", lambda: check_labels(config)),
         ("paths", lambda: paths_error),
         ("committed", lambda: check_committed((spec, plan))),
-        ("clean", lambda: check_clean((spec, plan))),
+        ("clean", lambda: check_clean([design_folder] if design_folder else [spec, plan])),
         ("on-origin-base", lambda: check_on_origin_base(base)),
         ("no-open-handoff", lambda: check_no_open_handoff(config, plan)),
+        ("task-list", lambda: check_task_list(plan)),
+        ("work-left", lambda: check_work_left(tasks)),
+        ("factory-version", lambda: check_factory_version(tasks.kind == "checklist" or design_folder)),
     ]
     passed = True
     for name, check in checks:
@@ -217,7 +305,7 @@ def main(argv):
         print(f"PASS {name}" if error is None else f"FAIL {name}: {error}")
         passed = passed and error is None
     if paths_error is None:
-        print("\n".join(facts(plan, base, config)))
+        print("\n".join(facts(plan, tasks, design, base, config)))
     return 0 if passed else 1
 
 
```

- [ ] **Step 4: Run the tests**

Run: `cd tests && python3 -m unittest test_handoff_check`

Expected: `Ran 35 tests`, `OK`.

- [ ] **Step 5: Commit**

```bash
scripts/check --fast
git add plugin/tools/factory-handoff-check
git commit -m "feat: check Spec Kit features before handoff"
git add tests/test_handoff_check.py
git commit -m "test: cover Spec Kit handoff checks"
```

### Task 5: The handoff skill and README

**Files:**
- Modify: `tests/test_handoff_skill.py`
- Modify: `plugin/skills/factory-handoff/SKILL.md`, `plugin/README.md`

- [ ] **Step 1: Write the failing test**

```diff
diff --git a/tests/test_handoff_skill.py b/tests/test_handoff_skill.py
--- a/tests/test_handoff_skill.py
+++ b/tests/test_handoff_skill.py
@@ -24,6 +24,11 @@ class HandoffSkillTest(unittest.TestCase):
                        "depends: #<previous part's issue>", "(part <k>/<n>)", "one issue per part, in order"):
             self.assertIn(needle, text)
 
+    def test_hands_off_spec_kit_features(self):
+        for needle in ("`tasks.md`", "design: <folder>", "`phase:`", "`unchecked:`", "`ticked:`", "`unsplittable:`",
+                       "`no-design:`", "handoff.max_checklist_tasks_per_part"):
+            self.assertIn(needle, SKILL)
+
 
 if __name__ == "__main__":
     unittest.main()
```

- [ ] **Step 2: Run it to see it fail**

Run: `cd tests && python3 -m unittest test_handoff_skill`

Expected: `FAILED (failures=1)`.

- [ ] **Step 3: Edit the skill and the README**

This also corrects the README example, which named Spec Kit's `plan.md`.

````diff
diff --git a/plugin/README.md b/plugin/README.md
--- a/plugin/README.md
+++ b/plugin/README.md
@@ -134,7 +134,7 @@ your own template, or by hand), as long as:
 
 - **They're Markdown files in the repo**, at any path relative to the root,
   outside `factory/`, with no `..`. For example
-  `specs/001-csv-export/plan.md` or `.kiro/specs/csv-export/tasks.md`. One
+  `specs/001-csv-export/tasks.md` or `.kiro/specs/csv-export/tasks.md`. One
   file can serve as both spec and plan.
 - **They're committed and pushed** to your base branch. The issue pins the
   commit, so later edits don't reach the job.
@@ -146,7 +146,8 @@ your own template, or by hand), as long as:
   ````markdown
   ```factory-plan
   spec: specs/001-csv-export/spec.md
-  plan: specs/001-csv-export/plan.md
+  plan: specs/001-csv-export/tasks.md
+  design: specs/001-csv-export
   commit: <full 40-character sha on the base branch>
   risk: medium
   surfaces: [ui]
@@ -154,11 +155,19 @@ your own template, or by hand), as long as:
   ````
 
   `risk` is `low`, `medium` or `high`. `surfaces` lists `ui`, `security`,
-  both or neither (`[]`).
+  both or neither (`[]`). `design` is optional: a folder of documents the plan
+  relies on, at most 50 files and 2 MB. The agents get a copy, and a job that
+  edits one fails its checks.
+
+**Spec Kit:** hand off the feature's `spec.md` and `tasks.md`, with its folder
+as `design`. Its `plan.md` holds the technical approach, not the tasks. If you
+keep project rules in `.specify/memory/constitution.md`, link that file from
+your AGENTS.md so every agent reads it.
 
 The builder carries out the plan in order, whatever its format. Only
-[splitting a large plan into parts](#everyday-use) needs each task to start
-with a `### Task N` heading, which is how the factory counts tasks.
+[splitting a large plan into parts](#everyday-use) needs tasks the factory can
+count: a `### Task N` heading for each, or Spec Kit's `- [ ] T001` lines under
+`## Phase` headings.
 
 ---
 
@@ -325,7 +334,10 @@ button for the rest. Finished cards hide their round rows; the drawer keeps them
 
 **Large plans.** When a plan has more tasks than
 `handoff.max_tasks_per_part` (8 by default), `/factory-handoff` proposes
-splitting it into parts and files one issue per part, in order. Each part is
+splitting it into parts and files one issue per part, in order. Spec Kit plans
+have smaller tasks, so they have their own limit,
+`handoff.max_checklist_tasks_per_part` (20 by default), and split only between
+phases. Each part is
 its own PR, carrying out only its task range. A part's `factory-plan` block
 names the issues it builds on with `depends`, which may list several
 (`depends: #41, #43`) or, after part 1, be left out. A part waits
diff --git a/plugin/skills/factory-handoff/SKILL.md b/plugin/skills/factory-handoff/SKILL.md
--- a/plugin/skills/factory-handoff/SKILL.md
+++ b/plugin/skills/factory-handoff/SKILL.md
@@ -18,7 +18,8 @@ Use the spec and plan from this conversation. If there are none, take the
 newest file in `docs/superpowers/specs/` and in `docs/superpowers/plans/`,
 or ask your human partner where their planning tool saved them. Any `.md`
 file in the repo works, outside `factory/`; a tool that
-puts spec and plan in one file can pass the same path twice. Show both
+puts spec and plan in one file can pass the same path twice. For a Spec Kit
+feature, the plan is `tasks.md`, not `plan.md`. Show both
 paths and ask your human partner to confirm before going on.
 
 ## 2. Check, and stop with the reason if anything fails
@@ -35,6 +36,16 @@ It is read-only. It prints one `PASS`, `FAIL` or `SKIP` line per check, then
 `sha:`, `base:`, `branch:`, `tasks:`, `max_tasks_per_part:` and `risky:`
 lines, and exits 0 only when every check passed.
 
+It may also print:
+
+- `design:` the folder the spec and plan share with other documents. Show it
+  and ask whether the job should get the whole folder. On yes, it goes in the
+  issue's block. `no-design:` says why a folder can't be used.
+- `unchecked:` open items in a feature's checklists, and `ticked:` tasks marked
+  done. Say so and ask whether to go on: nobody can answer questions during the
+  build, and the builder won't redo ticked tasks.
+- `phase:` and `unsplittable:` lines, for step 4.
+
 On any `FAIL` or `SKIP`, say which check failed and the fix its line gives,
 then stop.
 
@@ -78,13 +89,19 @@ information only; it doesn't stop the handoff.
 ## 4. Split a large plan into parts
 
 Take the plan's task count and the cap (`handoff.max_tasks_per_part` in
-the factory home's `factory/config.json`) from the `tasks:` and `max_tasks_per_part:` lines.
+the factory home's `factory/config.json`, or `handoff.max_checklist_tasks_per_part`
+for a plan with `phase:` lines) from the `tasks:` and `max_tasks_per_part:` lines.
 If the plan has more tasks than the cap, or your human partner asks
 for parts, propose a split: consecutive task ranges, each ending where the
 tests pass and the change can be reviewed on its own, none over the cap.
 Show each part's range and one line on what it delivers, and ask them to
 confirm or edit the split. Don't split a plan they want built as one PR.
 
+A plan with `phase:` lines splits only between phases: give each part one or
+more whole phases, and use their task numbers (T003 to T014 is `tasks: 3-14`).
+A single phase over the cap is a part of its own. On an `unsplittable:` line,
+say why and offer to file the plan as one job.
+
 Parts build one after another, never stacked: part `k` starts only after
 part `k-1`'s PR has merged, so expect one PR at a time.
 
@@ -113,7 +130,12 @@ gh issue create --title "<title>" --label factory --label factory:planned --body
 
 The block must be exactly as above: five `key: value` lines (three more for
 a part, below), paths relative to the repo root, the full 40-character sha.
-the factory home's `bin/job planned` refuses anything else.
+the factory home's `bin/job planned` refuses anything else. If your human
+partner confirmed a design folder, add one more line to every issue's block:
+
+```
+design: <folder>
+```
 
 For a split plan, file one issue per part, in order, and wait for each
 `gh issue create` to print its URL before filing the next. Every part gets
````

- [ ] **Step 4: Run the test**

Run: `cd tests && python3 -m unittest test_handoff_skill`

Expected: `Ran 5 tests`, `OK`.

- [ ] **Step 5: Commit**

```bash
scripts/check --fast
git add plugin/skills/factory-handoff/SKILL.md tests/test_handoff_skill.py
git commit -m "feat: hand off Spec Kit features"
git add plugin/README.md
git commit -m "docs: describe the Spec Kit handoff"
```

### Task 6: Final check

- [ ] **Step 1: Run every check**

Run: `scripts/check`

Expected: every line starts with `PASS`, exit code 0. It takes several minutes.

- [ ] **Step 2: Check the commits**

Run: `git log --stat --oneline main..HEAD -- plugin tests`

Expected: no commit touches both `plugin/vendor/` and a path outside it, and
`known-hashes.json` is always alone.

- [ ] **Step 3: Say in the PR** that no agent prompt changed, so `scripts/eval`
wasn't run, and that the check below is still to do.

**For the human, before release:** hand off one real Spec Kit feature on a sandbox
repo with `/factory-handoff`, then `/factory run`. It costs real money. Check that
the builder read `design/`, left the repo's `tasks.md` alone, and listed any
after-release criteria under `## Deviations`. Tests can't show this.
