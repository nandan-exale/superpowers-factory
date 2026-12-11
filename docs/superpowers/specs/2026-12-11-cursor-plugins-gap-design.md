# Closing gaps found in the cursor/plugins survey

Date: 2026-12-11. Status: draft for review.

## Why

[cursor/plugins](https://github.com/cursor/plugins) is Cursor's marketplace of
official plugins. Its manifests, validation, and several plugins (`advisor`,
`continual-learning`, `thermos`, `orchestrate`, `cursor-team-kit`,
`agent-compatibility`, `pr-review-canvas`, `pstack`) cover ground this plugin
touches. Comparing them with superpowers-factory turned up ten gaps, grouped
here into three phases. Each item is independent unless noted.

We keep what we already do better: five runtimes (Claude, Codex, OpenCode,
Copilot, Cursor) against one harness in the Cursor repo, budgets enforced in
code, protected paths, the human-gated learning loop, and a runner whose
credentials stay away from agent commands. None of the items below replaces
those.

We do not copy `ralph-loop` (`max_rounds` and the runner already loop), the
SaaS connectors (Gmail, HubSpot, and similar, out of scope for a development
factory), `teaching`, `cursor-sdk`, or `origin-apps`.

## Current state, verified

- `plugin/` has only `.claude-plugin/`. No `.cursor-plugin/` manifest exists.
- `plugin/hooks/hooks.json` has only a SessionStart hook.
- `bin/job` checks CI only on the base branch after a merge (the
  `watch` logic around `bin/job:530`). Nothing reads checks on a job's own PR.
  Found by reading and grepping, not by running a job. Verify before item 6.
- Intake (`factory/agents/intake.md`) has no reproduction step.
- Large plans become a linear chain of parts (plugin README, "Large plans").
- `factory/bin/job` has `--json` on `report` only. `orchestrate run` has no
  `--dry-run`.

## Phase 1: close the cheap, high-value gaps

### 1. Cursor packaging and manifest validation

Problem: Cursor users cannot install the Superpowers handoff skills, because
there is no `.cursor-plugin/plugin.json`. Our manifest is also missing
`displayName`, `keywords`, and `logo`, and the new `icon.jpg` is untracked.

Design:
- Add `plugin/.cursor-plugin/plugin.json` with the same name, version, and
  license as `.claude-plugin`. Add `displayName`, `keywords`, `logo`, and
  `minClientVersions` where they apply.
- Vendor `plugin.schema.json` and `marketplace.schema.json` under `scripts/`
  (not `plugin/`, which is submitted as-is). `scripts/check` validates both
  manifests.
- Port the session hook to Cursor's hook format (`version: 1`, camelCase
  events, `${CURSOR_PLUGIN_ROOT}`). Confirm which Cursor event replaces
  SessionStart. The advisor plugin's `hooks.json` shows no SessionStart entry,
  so the port may need another event or may drop the hook.

Acceptance:
- `scripts/check` fails when a required manifest field is removed.
- Both manifests validate against the vendored schemas.
- `plugin/` still contains no development files (`plugin-folder` check passes).

Size: S–M. Risk: the Cursor hook event may not match. Ship the manifest first
and leave the hook as a follow-up if no equivalent exists.

### 2. Review any PR with the factory's reviewers

Problem: reviewers run only inside factory jobs. A human PR gets no
second-opinion review from the same lenses, and nothing applies the harsh
rubric from `thermos` (security and correctness, code quality, a "deslop" pass).

Design:
- New skill `plugin/skills/factory-review/`. `/factory review <pr|branch>` runs
  `reviewer-code`, `reviewer-security`, and `reviewer-ui` or `reviewer-ux`
  (chosen by `surface_reviewers`) as read-only subagents over the PR diff.
- Add a deslop check to `reviewer-code`'s checklist: comments that narrate,
  defensive code with no caller, needless wrappers.
- Output to the terminal, grouped by severity (CRITICAL, HIGH, MEDIUM, LOW,
  matching `code-review.md`). Writes nothing to GitHub unless the user asks.

Acceptance:
- An eval fixture with a planted bug is caught.
- The run makes no `gh` write calls (no comment, label, or merge). A test
  checks this with a fake `gh`.

Size: S–M.

### 3. Docs-reality check in `doctor`

Problem: `doctor` checks that the install is present. It does not check that the
commands in AGENTS.md run, or that the paths it names exist.

Design:
- `doctor` extracts the commands in AGENTS.md's setup and validation sections.
- It checks each referenced path exists. For commands, it runs a dry form when
  one is documented, and otherwise checks that the executable is on PATH.
- Reports stale commands and missing paths as warnings, not failures.
- `factory/bin/doctor` is vendored. Make this change in its own commit, then run
  `scripts/known-hashes`.

Acceptance:
- A fixture AGENTS.md naming a missing path is reported.
- A fixture with a valid setup passes.

Size: S.

### 4. Continual learning from interactive sessions

Problem: the learning loop sees only reviewer findings from factory jobs. Things
a developer corrects in an ordinary Claude session never reach AGENTS.md.

Design:
- A Stop hook in `plugin/hooks/` reads the session transcript and extracts
  high-signal bullets: corrections the user made, and conventions the agent
  had to be told. It caps output at a few bullets per session and drops chatter.
- Bullets go to `factory/learnings/pending.md`. The hook never edits AGENTS.md.
- `/factory` lists pending bullets. The user accepts or rejects each, and
  accepted ones are appended to AGENTS.md. This keeps the existing rule:
  nothing changes until the user decides.
- The hook must never block the session. A failure logs and exits 0.

Acceptance:
- Fixture transcripts produce the expected bullets and nothing else.
- A rejected bullet never reaches AGENTS.md.
- A hook failure does not stop the session.

Size: M. Risk: noisy AGENTS.md. Mitigated by the cap and the human accept step.

## Phase 2: change how jobs run

### 5. Advisor escalation for stuck builders

Problem: a builder on the `balanced` tier that fails the gate repeatedly never
gets a second opinion. Only `high` effort routes to `strong`.

Design:
- New agent `factory/agents/advisor.md`. Routing in `factory/config.json`:
  `advisor: {"trigger": "gate_failures>=2", "tier": "strong"}`. The model comes
  from the tier, never from frontmatter.
- On trigger, run one advisor consult. It reads the spec, the failing gate
  output, and the builder's notes, and returns a critique and a revised
  approach. The next builder round gets that text in its prompt.
- Count the consult's cost against `budgets.job_usd`. The consult runs at most
  once per job.

Acceptance:
- The trigger fires once per job, and not on the first failure.
- Budget accounting includes the consult.
- With `advisor` unset, behaviour is unchanged.

Size: M.

### 6. Repair loop for a job PR's own CI

Problem: when the project's own CI fails on a job's draft PR, nothing reacts.
The gate runs `checks.sh` locally, which can pass while CI fails.

Design:
- Verify first: add a fixture where `checks.sh` passes and a workflow fails.
- After the draft PR opens, watch its checks (`gh pr checks`). On failure, fetch
  the failing log's tail and start a builder round with it.
- Bounded by `max_rounds` and the budgets. After the limit, the job goes to
  `needs-human` with the log linked.

Acceptance:
- The fixture's CI failure starts a builder round with the log in its prompt.
- The round count and budget limits hold.

Size: M. Depends on verifying the gap; if CI is already handled, close this
item.

### 7. Reproduce bug issues before fixing

Problem: intake never asks for or records a reproduction. The builder writes
tests from acceptance criteria, but a bug report's repro steps are often lost.

Design:
- Intake marks an issue `bug` when its body describes broken behaviour (the
  existing `factory` label is still required).
- The spec-writer records the repro steps in `spec.md` under a `## Reproduction`
  section.
- The builder writes a failing test for the repro before the fix. The existing
  TDD instruction covers the mechanics. This item adds only the required
  reproduction test.

Acceptance:
- A bug-labeled fixture produces a spec with a Reproduction section.
- The builder's first commit contains a test that fails before the fix.

Size: S–M.

## Phase 3: bigger changes

### 8. Plan parts as a dependency graph

Problem: large plans split into a linear chain of parts, so independent parts
wait for each other.

Design:
- Replace the linear `wait … depends #N` chain with a dependency graph. The
  planner marks each part's dependencies in the handoff.
- Parts with no unmet dependency run at `concurrency`.
- A part whose dependency is rejected or closed unmerged stops at `needs-human`,
  as the linear chain does today.
- `bin/job` is the only writer of `job.json`. All state changes go through it.
  Land the state machine change first, with fixture graphs, before any
  orchestration change.

Acceptance:
- Fixture graphs with independent parts run them concurrently.
- A rejected dependency stops its dependents.
- A linear plan behaves exactly as before.

Size: L. Risk: state-machine regressions. Keep it in its own change.

### 9. Review canvas for escalated PRs

Problem: a human reviewing an escalated PR reads a flat diff. The
`pr-review-canvas` plugin groups changes by importance.

Design:
- Build a static HTML page per escalated job: the diff grouped by importance
  (behaviour change, test, config, mechanical), with the reviewers' findings
  inline.
- Link it from the digest and the dashboard.
- Generate from data the job already has. Add no network calls.

Acceptance:
- An escalated fixture job produces the page with every finding linked to its
  hunk.
- The page renders without network access.

Size: M.

### 10. Agent-friendly factory CLIs

Problem: the factory's own tools are used by agents, but the output is hard for
them to parse, and `orchestrate run` has no preview.

Design:
- Add `--json` to `job summary` and `job queue`, matching `job report`.
- Add `--dry-run` to `orchestrate run`: print what would start, start nothing.
- Add a worked example to each `--help`.
- A conformance test checks each command's `--help` has an example and that
  `--json` output parses.

Acceptance:
- `job summary --json` and `job queue --json` parse with `json.loads`.
- `orchestrate run --dry-run` starts no agent.
- Each command's `--help` contains an example.

Size: S–M. Touches the vendored `bin/` tools, so use a separate commit and run
`scripts/known-hashes`.

## Ordering

- Phase 1 items 1, 2, and 3 are independent and can run in parallel.
  Item 4 is independent too.
- Item 6 starts with its verification fixture. If the gap is not real, close it.
- Phase 2 items 5 and 7 are independent. Item 6 can run alongside them.
- Item 8 waits for the rest. It changes the state machine, so it lands alone.
- Items 9 and 10 can run any time after Phase 2.

## Non-goals

- No new runtime dependencies. Factory code and scripts stay on the Python
  standard library.
- No changes to Superpowers core.
- No model names in agent or skill frontmatter.
- No automatic AGENTS.md edits. Learning always goes through a human accept step.

## Open questions

- Which Cursor hook event replaces SessionStart (item 1).
- Whether the project's CI already reacts to job PR failures (item 6). This
  spec assumes it does not, pending the fixture.
