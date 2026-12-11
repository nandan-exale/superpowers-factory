# Agent instructions for superpowers-factory

A Claude Code plugin: Superpowers designs a feature, and a vendored software
factory builds each approved plan as one PR. See `README.md` for what users do.

## Map

Add new entries as a single-line bullet, in alphabetical order by the bullet's first path.

- `docs/superpowers/specs`, `docs/superpowers/plans`: approved designs and plans.
- `factory/`, `factory/agents/`, `.claude/skills/factory/`: the factory **installed** in this repo to build it (see "Software factory" below). Not the source: change `plugin/vendor/factory/` instead. The installed copy changes only through `/factory-update`, by a human.
- `plugin/`: everything users install, and the folder submitted to Anthropic's directory. Development files (`tests/`, `scripts/`, `docs/`) stay outside it; `scripts/check`'s `plugin-folder` check enforces that.
- `plugin/.cursor-plugin/plugin.json`: the Cursor manifest (skills only, no hook). Its name, version and license must equal the Claude manifest's; `scripts/check`'s `cursor-manifest` validates it against `scripts/schemas/cursor/plugin.schema.json` (Cursor's schema, vendored unmodified; `SOURCE` beside it) using `scripts/jsonschema_lite.py`.
- `plugin/agents/factory-review-lens.md`: the read-only subagent (Read, Grep, Glob) that runs one reviewer lens on the diff `plugin/tools/factory-review-diff` saves.
- `plugin/hooks/factory-learn.py`: the Stop hook that proposes AGENTS.md bullets from interactive sessions into `factory/jobs/session-learnings/pending.md`. It loads the plugin's own copy of `plugin/vendor/factory/factory/lib/session_learnings.py` (extraction, pending files, accept and reject, also behind `factory/bin/job learnings`), never project code.
- `plugin/skills/factory-handoff`: one of this plugin's skills.
- `plugin/skills/factory-install`: one of this plugin's skills.
- `plugin/skills/factory-review`: one of this plugin's skills.
- `plugin/tools/factory-handoff-check`: the handoff skill's read-only pre-filing checks (`<spec> <plan>`); tested by `tests/test_handoff_check.py`.
- `plugin/tools/factory-review-diff`: the `/factory-review` skill's read-only helper (`<pr|branch>`): saves the diff and description to a temp folder; tested by `tests/test_review_diff.py`.
- `plugin/tools/factory-uninstall-settings`: removes only the factory's Stop hook from a project's `.claude/settings.json`; `plugin/skills/factory-uninstall/` is the `/factory-uninstall` skill that uses it.
- `plugin/vendor/factory/`: the vendored factory, with edits.
- `plugin/vendor/factory/factory/agents/`: the vendored factory's agents.
- `plugin/vendor/factory/factory/bin/job`: the job state machine.
- `plugin/vendor/factory/factory/bin/orchestrate` (with `plugin/vendor/factory/factory/lib/orchestrator/`): the orchestrator; `plugin/vendor/factory/.claude/skills/factory` is its entry point.
- `plugin/vendor/factory/factory/config.json`: holds models, efforts and routing.
- `plugin/vendor/factory/factory/lib/reporting.py`: the report and digest, which `plugin/vendor/factory/factory/bin/job` calls with its helpers passed in.
- `plugin/vendor/factory/factory/lib/review_page.py`: renders the escalated-job review page (`review.html`), pure, from data `plugin/vendor/factory/factory/bin/job` gathers.
- `plugin/vendor/factory/factory/lib/runtimes/`: holds the agent CLI adapters (`claude`, `codex`, `opencode`, `copilot`, `cursor`).
- `plugin/vendor/factory/factory/lib/secretscan.py`: holds the secret rules and scanner.
- `scripts/check`: every repo rule. The Stop hook is the installed factory's `factory/bin/stop-hook`, which runs `factory/checks.sh` (= `scripts/check`). `scripts/check` skips the unit tests for docs-only Stop-hook runs (the hook sets `FACTORY_CHECKS_CONTEXT` and `FACTORY_CHANGED_PATHS`); the gate never does.
- `scripts/e2e`, `scripts/eval`: maintainer tools that spend real money, run by hand and never in CI. `scripts/e2e` runs the scenarios in `tests/e2e/` on a sandbox repo; `scripts/eval` runs agent prompts against `tests/evals/` and compares with `tests/evals/baseline.json`. Their unit tests fake `claude` and `gh`.
- `scripts/known-hashes`: writes `plugin/vendor/known-hashes.json`, every hash each vendored file has had, so `/factory-update` recognises unedited old copies. `--check` (run by `scripts/check`) fails when a current version is missing.
- `scripts/release`: bumps the version, writes `CHANGELOG.md`, commits and tags.
- `tests/`: stdlib `unittest`. `tests/factory_project.py` builds a throwaway project with a bare origin.
- `tests/fixtures/runtimes/`: each CLI's output, recorded by hand from the real CLI (6b plan, Task 1); the adapter tests replay it.

## Invariants

- `factory/bin/job` is the only writer of `job.json`.
- Factory code and scripts use the Python standard library only. Ask before
  adding any dependency.
- No agent or skill frontmatter sets `model`. Models and efforts come from
  `factory/config.json` (`model_aliases`, `effort_levels`, `agents`,
  `routing`, `surface_reviewers`).
- Keep `LICENSE` (GPLv3, copied to `plugin/LICENSE`) and
  `plugin/vendor/factory/NOTICE`. Every commit after the
  unmodified import counts as a modification, so make vendored edits in their
  own commits.
- No upstream branding anywhere; `scripts/check` enforces it.
- Superpowers core is never modified; this plugin only uses its skills.

## Workflow

- Set up a fresh checkout: nothing to install; Python 3.10+ and git are enough.
- Run `scripts/check` before saying work is done. `scripts/check --fast`
  skips the unit tests. The Stop hook runs it for you when the tree has changes.
- New features: `superpowers:brainstorming` → spec in `docs/superpowers/specs`,
  `superpowers:writing-plans` → plan in `docs/superpowers/plans`, then TDD.
- Bug fixes get a regression test in `tests/`.
- Interactive sessions: don't commit or push unless asked. Factory jobs (in a
  `.worktrees/<job-id>` worktree) commit and push their job branch as their
  agent instructions say. Nobody force-pushes without a human's confirmation.
- Edited a vendored file? Run `scripts/known-hashes` and commit
  `plugin/vendor/known-hashes.json` with your plugin-side changes (`scripts/check`
  fails until you do).
- Changed an agent prompt? Say in the PR whether you ran `scripts/eval`, and
  commit a baseline change only with the run that produced it.
- Releasing: `scripts/release X.Y.Z` on a clean `main`. It bumps all three
  manifests (Claude, Cursor, marketplace), refreshes the known hashes, adds a CHANGELOG section from the
  commit subjects since the last `v*` tag, runs `scripts/check`, commits and
  tags. It never pushes; it prints the push command.

## Software factory

`/factory run` builds every open GitHub issue labeled `factory` through
intake → spec → build → gate → review → approve, one PR per issue. State is in
`factory/jobs/` (gitignored); `factory/bin/job` is its only writer. Checks:
`factory/checks.sh`. Dashboard: `cd factory && python3 -m http.server`, then
open http://localhost:8000/dashboard.html.

Each job works in its own git worktree, a full checkout of the repo at
`.worktrees/<job-id>` (gitignored). A tool run from the repo root that doesn't
read `.gitignore` sees those copies too; exclude `.worktrees/` in its config.

Issues labeled `factory:planned` carry a spec and plan approved before
filing (with Superpowers or any other planning tool), usually filed with
`/factory-handoff`. The spec and plan may live at any repo-relative `.md`
path outside `factory/` and `.worktrees/`. They skip intake and the spec writer: the factory
copies the committed spec and plan, and the builder carries out the plan.

This repo is the factory's own source. A job that changes the factory edits
`plugin/vendor/factory/`; the installed copy in `factory/` and `.claude/` is
protected (`protected_paths`) and only `/factory-update` changes it.
