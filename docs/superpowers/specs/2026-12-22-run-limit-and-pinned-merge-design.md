# Limit each agent run, and merge only the checked commit

Date: 2026-12-22. Status: draft. Two independent parts, one commit series each.

## Why

**Runs have no limit.** The orchestrator polls an agent until it exits
(`lib/orchestrator/loop.py`, `reap`). Job and daily budgets are checked only when
a job changes stage, so a looping agent passes them unnoticed. A manual
`/factory run` waits for it forever. The scheduled runner kills the whole tick
after `runner.max_minutes` (120), which also kills healthy jobs. The next tick
resumes the same stage, so the same agent can loop again, and the killed run's
cost is never recorded.

**The merge isn't pinned.** `cmd_merge` syncs the branch, runs the gate, pushes,
then calls `gh pr merge` with no commit. If someone pushes to the PR branch in
the seconds between, GitHub merges a commit that no gate or reviewer saw.

## Part 1: a time limit per run

### Config

```json
"run_minutes": { "builder": 90, "default": 45 }
```

- A role uses its own entry, else `default`. `null` means no limit.
- The values above are also built in, so a config without the key, or without
  one of these two entries, gets them.
- Values are positive integers. `doctor` fails on anything else, and on a key
  that is neither `default` nor an agent role. It warns when a limit is `null`
  or at least `runner.max_minutes`, because the runner would then stop the tick
  first.

The defaults come from 417 recorded runs on this machine:

| Role | Runs | Median | 95th percentile | Longest |
|---|---|---|---|---|
| builder | 108 | 5.5 min | 29.3 min | 53.3 min |
| intake | 54 | 0.8 min | 3.8 min | 34.1 min |
| approver | 61 | 0.5 min | 7.7 min | 31.9 min |
| reviewer-code | 98 | 1.4 min | 10.5 min | 28.4 min |

No recorded run of any role would have been stopped.

### Stopping a run

`launch` stores a monotonic start time, so time the machine spends asleep isn't
counted where the platform's clock pauses. On each poll, `reap`:

1. handles an agent that has already exited as it does now;
2. sends SIGTERM to the process group of one that is past its limit, and marks
   the run as timed out;
3. sends SIGKILL if it is still running 10 seconds later.

This happens inside the poll loop, without blocking, so other jobs carry on.
Each launch has its own clock: a retry or a resumed session starts from zero.

### After a timeout

- **No retry.** An ordinary failure runs once more, and a failed resume starts
  fresh. A timeout does neither, since that would double the spend. It counts as
  a timeout even if the agent exits cleanly after SIGTERM. The one exception is
  output that reports a usage limit, which keeps its existing handling.
- **The job goes to `needs-human`** through the existing failed-agent path, with
  this reason plus the last log lines:
  `builder: stopped after 90 minutes (run_minutes.builder)`.
- **Work is kept.** Commits and uncommitted changes stay in the worktree.
  `job feedback` sends the job back to a builder with a fresh allowance.
- **Reviewers in the same batch finish first.** Then the job escalates.
- **The learner** follows its existing failure path.

`record-run` gets a new `timed_out: true` field. Cost is recorded if the CLI
printed a result before it exited, and is otherwise unknown. In that case the
reason adds: `This run's cost is unknown and isn't in the job's total.`

## Part 2: a pinned merge

In `cmd_merge`, after the merge gate passes:

1. Read `COMMIT` from `round-N/merge-checks.md`. That is the commit the gate
   checked. Refuse if it isn't the worktree's `HEAD`.
2. Push the branch, as now.
3. Read the PR's `headRefOid` until it equals that commit, for up to 30 seconds.
   GitHub can take a moment to show a push, and pinning too early would refuse a
   good merge.
4. Mark the PR ready and check for late comments, as now.
5. Merge with `gh pr merge <pr> --<method> --match-head-commit <commit>`.

If the head never matches, or GitHub refuses the merge, the job goes to
`needs-human` through the existing `fail` path. When the head differs, the reason
names both commits:
`PR head is abc1234, not the checked commit def5678; review the new commits.`

Nothing falls back to an unpinned merge.

## Code

- `lib/orchestrator/loop.py`: start time, limit check, and a timed-out branch at
  the top of `finish`. Limits are passed in, as `concurrency` is.
- `bin/orchestrate`: reads `run_minutes` and applies the defaults.
- `bin/doctor`, `config.json`: validation, warnings and the new key.
- `bin/job`: the `cmd_merge` steps above.
- `plugin/README.md`: the `run_minutes` setting, and the merge guarantee.

No agent prompt changes, so no `scripts/eval` run is needed.

## Acceptance

Part 1, with fake agents and limits passed to `Loop` in seconds:

- An agent past its limit is stopped, and so are its child processes, including
  when it ignores SIGTERM.
- It isn't relaunched, whether it was a fresh or a resumed run. The job is in
  `needs-human` with the role, limit and config key in the reason.
- Another job running at the same time finishes normally.
- An agent that exits before the limit is unaffected, and `null` never stops one.
- The run file has `timed_out: true`. Its cost is kept when the CLI printed one,
  and reported as unknown when it didn't.
- A config without `run_minutes` uses 90 and 45. `doctor` reports a bad value, an
  unknown role and a limit the runner would reach first.

Part 2, with the fake `gh`:

- The merge call carries `--match-head-commit` with the commit in
  `merge-checks.md`.
- A PR head that shows the old commit first and the right one later still merges.
- A PR head with someone else's commit is never merged; the job escalates and
  names both commits.
- A refused merge escalates and is not retried without the pin.

Both: `scripts/check` passes, vendored edits have their own commits, and
`scripts/known-hashes` is refreshed.

## Limits

- This bounds time, not money. A fast loop can still spend a lot in 45 minutes.
- A killed agent can leave a git lock file or uncommitted changes. The reason
  shown to the human is the prompt to look at the worktree before resuming.
- A job stopped by the runner's own tick limit still resumes on the next tick.
  With run limits below `runner.max_minutes`, one agent can no longer use a whole
  tick by itself.

## Non-goals

- Detecting repeated actions. It needs each CLI's live event stream, and the
  Claude adapter reads one JSON result at the end.
- A dollar cap per run. Claude Code has `--max-budget-usd`, which could be set
  from the job's remaining budget. It covers only that runtime and needs a
  recorded sample of how the CLI reports hitting the cap, so it is the natural
  next step rather than part of this one.
- Changing how job and daily budgets are counted.
