# Intake asks before the build when a policy decision is visible

Date: 2026-12-11. Status: draft. Remaining part of #80.

## Why

#88 let an issue author pre-approve policy items with a `## Pre-approved`
list, so the approver stops escalating for things the author already asked
for. The other half of #80 is still open: when the spec the issue leads to
will trigger a policy escalation (a new dependency, a change to CI or
dependency files, a protected path), the factory only finds out after the
build, when the approver escalates. The human then decides once, after the
work is done.

If intake can see the trigger before the build, it should ask once, up front.

## Design

- Intake reads `factory/config.json`: `risky_paths` and `protected_paths`
  name the files that cause a policy escalation.
- Intake reads the issue's `## Pre-approved` list, if present, and treats any
  item it covers as decided.
- When the issue, read with the code, will change a risky or protected path,
  or add a dependency, and the pre-approved list doesn't cover it, intake
  returns NEEDS-INFO before the build. The questions are numbered, one per
  trigger, each answerable in a line: "This will add `serde_json` to
  Cargo.toml. Approve it, or name another way?"
- Intake does not ask about triggers it cannot see from the issue and the code.
  The approver still handles those after the build.
- The change is in `plugin/vendor/factory/factory/agents/intake.md` only. No
  code path changes.

## Acceptance

- An issue whose spec needs a new dependency, without pre-approval, gets
  NEEDS-INFO with a question naming the dependency.
- The same issue with a pre-approved dependency gets ACCEPT.
- An issue that touches no risky or protected path gets the same decision as
  before.
- `scripts/eval` gets two intake cases covering the first two bullets.
- `scripts/check` passes, and the vendored edit has its own commit with
  `scripts/known-hashes` run.

## Non-goals

- No change to the approver's escalation rules.
- No new config keys.
