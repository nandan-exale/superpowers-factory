# Record what intake rescoped out, on the issue and as a follow-up

Date: 2026-12-11. Status: draft. Remaining part of #82.

## Why

#90 made a rescoped job's PR say "Part of #N: left out of this change: …"
instead of "Closes #N", so the issue stays open after the merge. The left-out
text is still only in the PR body and in `intake.md`. Nothing tells the author
on the issue, and nothing files the omitted work anywhere a human will see it.

## Design

- When a job is rescoped (`intake.rescoped` is true and `left_out(job)` is
  non-empty), the job posts one issue comment, once, listing what was left
  out. A marker line in the comment (`<!-- factory:rescope-left-out job=<id> -->`)
  makes repeated runs skip it.
- The same job files one follow-up issue with the left-out text as its body,
  linked back to the original issue. It does not get the `factory` label, so a
  human decides whether to build it. The follow-up's body carries the same
  marker, so a second run finds it instead of filing a copy.
- Both steps run from `bin/job` where the PR is opened, next to the existing
  `left_out` call. Each step checks for its marker first.
- Failure of either `gh` call logs a warning and does not block the job.
  The comment and follow-up are retried on the next run because the marker
  is written only after success.
- Accepted-in-full jobs do nothing new.

## Acceptance

- A rescoped job with left-out text posts exactly one comment on its issue,
  and files exactly one follow-up issue without the `factory` label.
- A second run of the same job posts and files nothing new.
- An accepted-in-full job posts nothing and files nothing.
- With `gh` failing, the job continues and the next run retries.
- Tests use a fake `gh` and assert on the calls made.
- `scripts/check` passes, and the vendored `bin/job` edit has its own commit
  with `scripts/known-hashes` run.

## Non-goals

- No change to the PR body wording from #90.
- No change to `job report` or the digest. Surfacing follow-ups there is a
  later step.
