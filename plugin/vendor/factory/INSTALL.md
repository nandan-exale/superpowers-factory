# Install the software factory

You are a coding agent installing this factory into the user's project. Copy
what's generic, adapt what's repo-specific, verify it, and report. Work in the
project's root. Don't clone this repository.

The source is the folder the user pointed you at.

## 0. Check the project

Stop and tell the user if any of these fail:

- It's a git repo with an `origin` on GitHub, and `gh auth status` shows a user
  who can push to it and manage its labels.
- Its default branch (`gh repo view --json defaultBranchRef`) exists on
  `origin`.
- `claude --version` is 2.1.257 or later.
- `python3 --version` is 3.10 or later. The scripts use only the standard
  library.
- The factory home (step 1) has no factory files yet. If it does, show the
  user the clash and ask before overwriting.

## 1. Copy

The factory lives in a per-project home folder outside the repo,
`~/.superpowers-factory/<repo-basename>-<hash8>/`, not in the project. Create
it and print its path with the plugin's `factory-home --create`.

Copy these files to the same paths under the factory home, unchanged:

```
factory/agents/intake.md
factory/agents/spec-writer.md
factory/agents/builder.md
factory/agents/reviewer-code.md
factory/agents/reviewer-security.md
factory/agents/reviewer-ux.md
factory/agents/reviewer-ui.md
factory/agents/approver.md
factory/agents/learner.md
factory/agents/advisor.md
factory/config.json
factory/checks.sh
factory/bin/job
factory/bin/gate
factory/bin/route
factory/bin/orchestrate
factory/bin/stop-hook
factory/bin/doctor
factory/bin/runner
factory/runner-settings.json
factory/lib/runtimes/__init__.py
factory/lib/runtimes/claude.py
factory/lib/runtimes/codex.py
factory/lib/runtimes/opencode.py
factory/lib/runtimes/copilot.py
factory/lib/runtimes/cursor.py
factory/lib/orchestrator/__init__.py
factory/lib/orchestrator/agents.py
factory/lib/orchestrator/jobcli.py
factory/lib/orchestrator/prompts.py
factory/lib/orchestrator/readonly.py
factory/lib/orchestrator/pipeline.py
factory/lib/orchestrator/loop.py
factory/lib/layout.py
factory/lib/plan_tasks.py
factory/lib/secretscan.py
factory/lib/reporting.py
factory/lib/review_page.py
factory/lib/reproduction.py
factory/lib/session_learnings.py
factory/lib/state_hash.py
factory/dashboard.html
```

```bash
SRC=<the folder the user pointed you at>
FACTORY_HOME=$(factory-home --create)
for f in <the paths above>; do
  mkdir -p "$(dirname "$FACTORY_HOME/$f")" && cp "$SRC/$f" "$FACTORY_HOME/$f"
done
cd "$FACTORY_HOME" && chmod +x factory/checks.sh factory/bin/job factory/bin/gate factory/bin/route factory/bin/orchestrate factory/bin/stop-hook factory/bin/doctor factory/bin/runner
```

The `/factory` skill ships with the plugin, so it isn't copied.

Don't copy `README.md`, `DESIGN.md`, `INSTALL.md`, `LICENSE`, `examples/` or
`docs/`. They describe the reference, not the user's project.

## 2. Adapt

**`<factory home>/factory/checks.sh`.** Replace the placeholder with the project's real
checks: install dependencies if a fresh worktree needs them, then lint,
typecheck, tests and build, whichever the project has. Find them in
`AGENTS.md`, `CLAUDE.md`, `package.json` scripts, `Makefile`, `pyproject.toml`
and CI config. The script runs with a job's worktree as its working directory.
It must be non-interactive, must not rewrite files (no `--fix`, no
`--update-snapshots`), and must exit non-zero on any failure. Keep
`set -euo pipefail`. Optionally, let it skip slow checks when only docs
changed: the Stop hook (and only the Stop hook, never the gate) sets
`FACTORY_CHECKS_CONTEXT=stop-hook` and `FACTORY_CHANGED_PATHS`, the changed
paths one per line. An empty or unset `FACTORY_CHANGED_PATHS` means "run
everything" (a deletion, an odd path or an earlier failure empties it). A
`checks.sh` that ignores both variables behaves exactly as before.

**`<factory home>/factory/reproduce.sh`.** Write it when the project has a test
runner that accepts file paths; otherwise skip it and say so. For a bug, the
gate calls it with the paths of the builder's test files, once on the branch
and once on the code before the fix, and fails the round unless the test
passes on the first and fails on the second. Each run is a fresh checkout and
its working directory, so the script installs what the checkout needs, then
runs only the files in `"$@"`. It must be non-interactive, exit non-zero when
a test fails, and finish in 10 minutes. For Python's `unittest`:

```bash
#!/usr/bin/env bash
set -euo pipefail
python3 -m unittest "$@"
```

A Node project would run `npm ci --prefer-offline` first, then its runner,
such as `npx vitest run "$@"`. `/factory-update` never touches this file.

**`<factory home>/factory/config.json`.**

- `base_branch`: the default branch.
- `merge_method`: `merge`, `squash` or `rebase`, one the repo allows
  (`gh repo view --json mergeCommitAllowed,squashMergeAllowed,rebaseMergeAllowed`).
- `protected_paths`: empty by default, because the factory's own files live
  outside the repo. Don't add the project's tests. Features legitimately change existing tests (a new required field
  changes every fixture), and a protected test blocks the job with no way
  through. The code reviewer catches weakened or special-cased tests instead.
  Add a path only when no job should ever change it. They are fnmatch
  patterns, so `*` also matches `/`.
- `ports`: move `base` if the project already uses ports 5100–5199.
- `runtime`: the agent CLI that runs the factory's agents, one of `claude`,
  `codex`, `opencode`, `copilot` or `cursor` (its CLI on `PATH` and logged
  in). For anything but `claude`, set the model id for each tier routing uses
  (`fast`, `balanced`, `strong`, `frontier`) in `runtimes.<runtime>.tiers`;
  for codex, prices in `runtimes.codex.prices_usd_per_mtok` (without them its
  cost shows as n/a). Copilot and cursor report no cost: set
  `budgets.job_runs` and `budgets.daily_runs`.
- Leave `concurrency`, `max_rounds`, `agents`, `routing`,
  `surface_reviewers` and the rest of `runtimes` as they are unless the user
  asks. Every agent's tier and effort is set there, never in
  `factory/agents/`.

**Agents.** The checklists are general on purpose. Tailor them to the stack
without changing their structure, file names, first-line formats or one-line
replies:

- `reviewer-security.md`: this project's hot spots (its auth, its data access
  rules, its payment and webhook code, where user input meets queries or HTML).
- `reviewer-ui.md`: where the design tokens, theme and shared components live.
- `reviewer-ux.md`: the kinds of users the app has.
- `approver.md`: what a human must always see in this project, added to the
  ESCALATE list.
- `intake.md`: one line under **Decide** saying what the project is for, so
  intake can tell what belongs.

**`AGENTS.md`** (or `CLAUDE.md`, whichever the project uses; create `AGENTS.md`
if neither exists). Every agent reads it. Make sure it says:

- how to set up a fresh checkout (install dependencies, env files to copy);
- how to start the dev server on a given port, if the project has one;
- the validation commands, matching `factory/checks.sh`.

Then add a short section:

```markdown
## Software factory

`/factory run` builds every open GitHub issue labeled `factory` through
intake → spec → build → gate → review → approve, one PR per issue. State is in
`<factory home>/factory/jobs/`; `<factory home>/factory/bin/job` is its only
writer. Checks: `<factory home>/factory/checks.sh`. Dashboard:
`cd "$FACTORY_HOME/factory" && python3 -m http.server`, then open
http://localhost:8000/dashboard.html.

Each job works in its own git worktree, a full checkout of the repo at
`<factory home>/worktrees/<job-id>`, outside the repo.
```

The factory home holds the factory, its job state and its worktrees, so the
project's `.gitignore` needs no entries and nothing from step 1 is committed.

**Labels.** Create them on GitHub:

```bash
gh label create factory --color 5319E7 --description "Build this with the software factory"
gh label create factory:needs-info --color FBCA04 --description "The factory asked the author a question"
gh label create factory:needs-human --color D93F0B --description "The factory needs a human decision on the PR"
gh label create factory:rejected --color BFD4F2 --description "The factory rejected this request; later intakes check new issues against it"
```

## 3. Verify

1. In the project root, on the current branch, `bash "$FACTORY_HOME/factory/checks.sh"` exits 0.
   If it fails there, the factory can never pass a job: fix the
   script (not the project) or tell the user what's broken.
2. If you wrote `reproduce.sh`: `bash "$FACTORY_HOME/factory/reproduce.sh" <one existing test file>`
   in the project root exits 0.
3. `"$FACTORY_HOME/factory/bin/job" queue` runs without an error.
4. Each file in `$FACTORY_HOME/factory/agents/` has only these frontmatter
   keys: `name`, `description` and `access` (`read` or `write`). No agent sets
   `model`: `factory/config.json` does, at spawn time.
5. `python3 -m json.tool "$FACTORY_HOME/factory/config.json"` succeeds.
6. `git status --porcelain --untracked-files=all` in the project lists only
   the AGENTS.md section (and `CLAUDE.md`, CI workflow) you added, nothing
   from the factory home.

## 4. Hand over

Stay on the branch the user is on: don't create or check out another branch.
Commit the repo-side changes there with a one-line message and show the user the diff.
Ask before pushing: the factory branches every job from `origin/<base_branch>`,
so the install must be on that branch there before the first run.

Then tell the user, in a few lines:

- Label one or two small issues `factory`, then run `/factory run` in your
  agent, or `"$FACTORY_HOME/factory/bin/orchestrate" run` in a terminal, from the project root.
- Every job ends as a PR. The approver merges what it approves; the rest wait
  labeled `factory:needs-human`. Approve one by merging it on GitHub, or tell
  the factory what to change with `/factory <anything>`.
- Each agent runs on the model and effort `<factory home>/factory/config.json` sets for it:
  intake in `agents`, the rest per risk in `routing` and `surface_reviewers`.
  Depending on their plan, some models bill to usage credits rather than the
  plan's included usage.
- To start carefully, set `concurrency` to 1 in `<factory home>/factory/config.json` and read
  every PR until they trust it.
