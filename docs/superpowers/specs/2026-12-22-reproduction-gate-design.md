# Prove bug tests in the gate

Date: 2026-12-22. Status: draft.

## Why

A bug job must start with a test that fails before the fix and passes after it.
Today that is only an instruction. The builder runs the test, writes the result
in `build.md` under `## Reproduction`, and nothing checks the claim. The gate
runs `checks.sh` on the fixed branch only, so a test that would also pass on the
broken code goes through. The approver can then merge it with no human looking.

The gate should run the test on both versions of the code and decide for itself.

## Approaches

1. **The gate runs the test on both versions (chosen).** It is deterministic,
   costs no tokens, and the branch can't change how it is judged.
2. **The code reviewer runs it.** Smaller, but it is one more claim from an
   agent, and reviewers are read-only.
3. **The gate checks out the branch's first commit.** That commit should hold
   only the test, but later rounds may correct the test, and then the first
   commit proves something about a test that no longer exists.

## Design

### Which jobs

The check applies when `intake.kind` is `bug`, the job isn't planned, and
`<home>/factory/reproduce.sh` exists. Planned jobs have no `KIND` and follow
their approved plan. Without the script the gate behaves as it does now, so
existing installs don't change until they add one.

### `reproduce.sh`

A project-owned script beside `checks.sh`. The gate calls it with the test paths
as arguments, in a fresh checkout. It does any setup the checkout needs, then
runs only those tests, and exits non-zero when one fails. For this repo:

```bash
#!/usr/bin/env bash
set -euo pipefail
PYTHONPATH=tests python3 -m unittest "$@"
```

A Node project would run `npm ci --prefer-offline` first. The builder names test
files, never a command, so it can't choose how it is judged.

### What the builder declares

`build.md`'s `## Reproduction` section starts with these lines:

```markdown
Test: tests/test_slug.py
Support: tests/fixtures/slug.json
Fails with: AssertionError: 'a--b' != 'a-b'
```

- `Test:` is a test file to run. At least one; repeatable.
- `Support:` is a file the test needs that the base doesn't have. Optional;
  repeatable.
- `Fails with:` is literal text from the failure before the fix. Exactly one.
- `No test: <reason>` replaces all three when the area has no runnable test.

Each path must be repo-relative, a regular file at `HEAD` (no symlinks), and
added or modified by the branch. Anything else fails the check.

### The check

It runs after `checks.sh`, in `gate <job-id>`, and only when everything else in
the gate passed. Each run gets its own temporary detached worktree, because
build output left from the fixed code could make the base look fixed.

1. **Branch run.** Check out `HEAD` and run `reproduce.sh`. It must exit 0. This
   also proves the script works in a fresh checkout.
2. **Base run.** Check out `git merge-base origin/<base> HEAD`, copy in the
   `Test:` and `Support:` files from `HEAD`, and run `reproduce.sh`. It must exit
   non-zero, and its output must contain the `Fails with:` text.

The text match is what separates the bug from an unrelated failure, such as a
missing import or a failed install. Listing the fix itself as `Support:` gains
nothing: the base run then passes, and the check fails.

| Result | Gate |
|---|---|
| Branch passes, base fails with the text | PASS, `proven` |
| Branch run fails | FAIL: the test doesn't pass in a fresh checkout |
| Base run passes | FAIL: the test doesn't catch the bug |
| Base run fails without the text | FAIL: it failed for another reason |
| Either run exceeds 10 minutes | FAIL: timed out; the process group is killed |
| Declaration missing or invalid | FAIL: names the line or path to fix |
| `No test:` with a reason | PASS, `not proven: <reason>` |

A bug that hangs needs its own short timeout inside the test, so that the base
run fails with text instead of reaching the limit.

The scripts run with the same filtered environment as `checks.sh`. Worktrees go
in the install's worktrees folder as `<job-id>.repro-head` and
`<job-id>.repro-base`. They are removed when the run ends, and a leftover from a
killed run is removed before the next one. If git can't create or remove one, the
gate stops with an error, as it does for other git failures, and doesn't count it
against the builder.

The check runs on every round's gate, since any round can change the test. It
doesn't run for `gate --merge`: by then the base may hold an equivalent fix, and
the proof from the final round still stands.

### Where the result shows

- `round-N/checks.md`: a Summary line, plus a `## Reproduction` section placed
  before `## checks.sh`, with the verdict and the last 40 lines of each run that
  bears on it. A failure sends the builder back through the existing path.
- `round-N/reproduction.log`: the full output of both runs.
- The PR evidence block: a `### Reproduction` line for bug jobs.

### Prompts

- **builder**: write the declaration lines; keep them current in every round.
- **reviewer-code**: don't re-prove the test. Judge what the gate can't: that
  `Fails with:` describes the reported bug rather than generic text such as
  `FAILED`, and that a `No test:` reason is true. Either problem is a CHANGES
  finding tagged `missing-test`.
- **approver**: a bug job marked `not proven` needs a reason it would accept
  itself; otherwise ESCALATE.

### Install and lifecycle

`reproduce.sh` is written per project, not vendored, so `/factory-update` never
touches it.

- `/factory-install` and `INSTALL.md` write it when the project has a test
  runner that accepts file paths, and try it on one existing test.
- `runner-settings.json` denies agents Edit and Write on it, like `checks.sh`.
- `/factory-uninstall` archives it with `checks.sh`.
- `doctor` prints a WARN when it is missing, saying bug tests aren't proven.

## Code

The logic goes in a new `factory/lib/reproduction.py`: parse the declaration,
validate paths, run both checkouts, return a verdict and text. `bin/gate` calls
it and writes the files. `bin/job` only adds the evidence line. All of it is
standard library.

## Acceptance

- A bug job whose test fails on the base with the declared text and passes on
  the branch gets `GATE: PASS` and `proven`.
- Each FAIL row in the table gives `GATE: FAIL` with its own reason.
- `No test:` with a reason passes as `not proven`; with no reason it fails.
- An absolute path, a `..` path, a symlink and an unchanged file are refused.
- A test corrected in round 2 is judged in its round 2 form.
- Feature jobs, planned jobs and installs without `reproduce.sh` behave exactly
  as before, and `gate --merge` never runs the check.
- Neither run sees agent CLI credentials. No temporary worktree remains after a
  pass, a failure or a timeout, and the job's own worktree is never changed.
- Tests use a throwaway project from `tests/factory_project.py` and real git.
- `scripts/check` passes. Vendored edits have their own commits, and
  `scripts/known-hashes` is refreshed.
- The PR says whether `scripts/eval` was run for the three prompt changes.

## Costs and limits

- Each bug round that passes `checks.sh` adds two setups and two short test runs.
- An intermittent bug may not fail in one base run. Such a job needs a
  deterministic test or `No test:`.
- The check proves the test detects the change. It can't prove the test matches
  the issue; that stays with the reviewer.

## Non-goals

- Planned jobs. They could opt in later through the issue's plan block.
- Running this in the builder's Stop hook or `gate --check`. If bug jobs often
  lose a round to it, add it there next.
- Mutation testing, or proving tests for features.
