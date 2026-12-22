# Hand off Spec Kit plans

Date: 2026-12-22. Status: draft.

## Why

The README says the factory builds plans from Spec Kit. It accepts them, but
three things go wrong:

1. **The wrong file.** Our example names `specs/001-csv-export/plan.md`. In Spec
   Kit that file holds the technical approach. The tasks are in `tasks.md`.
2. **Lost design documents.** `tasks.md` is written to be read beside `plan.md`,
   `data-model.md` and `contracts/`. The block names two files, so nobody tells
   the builder or reviewers that the rest exist, and nothing stops a job editing
   them.
3. **No splitting.** Tasks are counted by `### Task N` headings. Spec Kit writes
   `- [ ] T001 …`, so every plan counts as 0 tasks, and the split is never
   offered.

The third matters most, because these plans are large. I measured `tasks.md`
files from 79 public repos that use Spec Kit:

| | Median | Largest |
|---|---|---|
| Tasks | 35 | 149 |
| Phases | 7 | 14 |
| Tasks per phase | 5 | 30 |
| Files in the feature's folder | 8 | 27 |

## Approaches

1. **Teach the factory the checklist format (chosen).** One parser, one optional
   block key. The plan is built from the files the human approved.
2. **Convert to our format at handoff.** No factory change, but the converted
   plan is a new file nobody approved, and it must be committed before filing.
3. **Fix the README only.** Cures the wrong file, but not the other two.

## Design

### Reading tasks

A new pure module, `factory/lib/plan_tasks.py`, replaces the `TASK_HEADING`
patterns in `bin/job` and `factory-handoff-check`. It recognises two formats:

- **Headings:** `### Task N`, exactly as today. If a plan has any, this format
  wins.
- **Checklist:** lines like `- [ ] T012 …` or `- [x] T012 …`, outside fenced
  code. Each belongs to the `## Phase …` section above it.

Any other format still counts 0 tasks and builds as one job, as now.

### Splitting a checklist plan

`tasks: 15-34` in the block means T015 to T034. The numbers in the block, in
`Tasks: N-M of T.` and in `tasks.md` therefore always agree. `T` is the plan's
last task number.

Parts split only between phases, because Spec Kit makes each phase a testable
step. `job planned` refuses a range that doesn't start at a phase's first task
and end at a phase's last. A plan can be split when its task numbers strictly
increase and every task is in a phase. 71 of the 79 plans qualify. The rest
build as one job, and the handoff says why.

A part's `plan.md` holds everything before the first phase, its own phases, and
the sections after the last phase, such as `## Dependencies & Execution Order`.

**The cap.** `max_tasks_per_part` (8) is too low here: it would split 78 of the 79
plans, half of them into five or more parts. Spec Kit tasks are smaller, usually
one file each, where a task in this repo's plans names about two. So checklist
plans get their own setting:

```json
"handoff": { "max_tasks_per_part": 8, "max_checklist_tasks_per_part": 20 }
```

At 20, the median plan becomes two parts and 14 plans stay whole. The number is a
judgement, not a measured limit. It is also the built-in default. A single phase
over the cap becomes its own part.

### Design documents

The block gets one optional key, a folder:

```
spec: specs/001-csv-export/spec.md
plan: specs/001-csv-export/tasks.md
design: specs/001-csv-export
```

`job planned` then:

- copies every file in that folder, at the pinned commit, to
  `<job folder>/design/`, keeping subfolders and file types;
- adds `<folder>/*` to `plan_paths`, so the gate fails a job that changes or
  deletes one, as it does for the spec and plan.

The folder follows the same path rules as `spec` and `plan`, must exist at the
commit, and must hold at most 50 files and 2 MB. Symlinks and submodules are
refused. Without the key, nothing changes.

It isn't specific to Spec Kit. Kiro keeps `design.md` beside `tasks.md`, so its
plans gain the same thing, though their tasks still aren't counted.

### What agents are told

For a job with checklist tasks or a `design` folder, `job planned` puts a note at
the top of the job's `plan.md`. The builder, code reviewer and approver already
read that file in full, so no agent prompt changes. It says, where each applies:

- The design documents are in `design/`. Read them with the plan. They are fixed,
  and these copies win over the ones in the worktree.
- Don't tick tasks in the repo's file. Record them in build.md, as for any plan.
- A task already ticked here was done before this job. Check it, don't redo it.
- The acceptance criteria are the spec's acceptance scenarios, functional
  requirements and success criteria. For a part, only those its phases deliver.
- A success criterion that can only be measured after release isn't one. List it
  under `## Deviations` as `For the human: …`.

The last point avoids a trap: Spec Kit asks for outcomes such as user
satisfaction, and the approver must otherwise find evidence that each is met.

### Handoff

`factory-handoff-check <spec> <plan>` keeps its arguments and adds:

- **`FAIL task-list`** when the plan has no tasks but a `tasks.md` beside it does.
  The message gives the path to use.
- **`FAIL work-left`** when every checklist task is already ticked.
- **`FAIL factory-version`** when the plan needs this feature and the installed
  factory lacks `lib/plan_tasks.py`. The fix is `/factory-update`.
- **`design:`** the folder, when the spec and plan share one that holds other
  committed files. The clean check then covers the whole folder.
- **`ticked: N`** and one **`phase: T015-T034 <title>`** line per phase.
- **`unsplittable: <why>`** when a plan over the cap can't be split.
- **`unchecked: N <file>`** for each file in `checklists/` with open items.

`max_tasks_per_part:` prints the cap that fits the plan's format.

The skill shows the design folder and asks for confirmation with the paths. It
proposes splits along the `phase:` lines. When a checklist has open items or some
tasks are ticked, it says so and asks whether to go on. Spec Kit's own implement
step also stops on open checklists, and an unattended builder can't ask.

## Code

- `lib/plan_tasks.py` (new): format, tasks, phases, ranges and slicing.
- `bin/job`: the `design` key, copying, protection, the note, and the shared
  parser in `part_plan_text` and `check_part`.
- `bin/doctor`, `config.json`: the new cap, a positive integer.
- `plugin/tools/factory-handoff-check`, `plugin/skills/factory-handoff/SKILL.md`.
- `plugin/README.md`: correct the example, and describe `design` and splitting.
- `AGENTS.md`: a map entry for the new module.

## Acceptance

- Plans with `### Task N` headings count, split and copy byte for byte as before,
  including one that contains checklist lines.
- A checklist plan's tasks are counted, and those in fenced code are not.
- A part gets its phases, the opening and the closing sections, and no other
  phase. A range that cuts a phase, or a plan with repeated or unordered numbers,
  is refused with the reason.
- With `design`, every file, including a `.yaml` contract in a subfolder, is
  copied from the pinned commit even if the base has since changed.
- The gate fails a job that edits a design document, and not one that adds an
  unrelated file.
- Refused: a design path with `..`, a missing folder, a symlink, 51 files.
- Each new handoff line appears for a sample Spec Kit feature, and passing
  `plan.md` instead of `tasks.md` fails with the right path.
- A block without `design` and a config without the new cap both still work.
- The sample is generated from Spec Kit's templates and stored in
  `tests/fixtures/`, with its MIT notice.
- `scripts/check` passes, vendored edits have their own commits, and
  `scripts/known-hashes` is refreshed.

Before release, hand off one real Spec Kit feature on a sandbox repo. The tests
can't show whether agents follow the note.

## Limits

- An older installed factory refuses a block with `design`. The `factory-version`
  check catches this before filing.
- The builder still makes one commit per task, so these jobs have more commits.
- If the format changes, tasks count as 0 again and the plan builds as one job.

## Non-goals

- Running Spec Kit commands, or installing it.
- Reading `.specify/memory/constitution.md`. Its rules bind every job, not just
  these, so the README will suggest linking it from the project's AGENTS.md.
- Building `[P]` tasks in parallel within a job.
- Spec Kitty's work packages.
- Checking finished code against the whole spec, as Spec Kit's `converge` does.
  That changes the approver for every job and needs its own design.
