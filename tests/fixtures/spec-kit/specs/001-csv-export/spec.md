# Feature Specification: CSV export

**Feature Branch**: `001-csv-export`

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Export a report (Priority: P1)

A user downloads the report they are looking at as a CSV file.

**Acceptance Scenarios**:

1. **Given** a report with two rows, **When** the user exports it, **Then** the file has a header and two rows

### User Story 2 - Choose columns (Priority: P2)

A user picks which columns the file contains.

**Acceptance Scenarios**:

1. **Given** three columns, **When** the user picks one, **Then** the file has only that column

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST export a report as CSV
- **FR-002**: Users MUST be able to choose the columns

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: An export of 10,000 rows finishes in under 2 seconds
- **SC-002**: 90% of users export a report on their first attempt
