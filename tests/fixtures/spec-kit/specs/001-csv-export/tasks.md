# Tasks: CSV export

**Input**: Design documents from `/specs/001-csv-export/`

## Format: `[ID] [P?] [Story] Description`

```text
- [ ] T099 [P] [US1] An example of the format, not a task
```

## Phase 1: Setup

- [x] T001 Create the package in src/export/__init__.py
- [ ] T002 [P] Configure linting in pyproject.toml

## Phase 2: User Story 1 - Export a report (Priority: P1)

**Goal**: Download a report as CSV

- [ ] T003 [P] [US1] Test the export in tests/test_export.py
- [ ] T004 [US1] Write rows in src/export/writer.py

**Checkpoint**: A report exports

## Phase 3: User Story 2 - Choose columns (Priority: P2)

- [ ] T005 [US2] Filter columns in src/export/columns.py (`Column.name` in data-model.md)

## Dependencies & Execution Order

- Phase 2 before Phase 3
