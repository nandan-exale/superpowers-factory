# Install the factory into a per-project home outside the repo

Date: 2026-12-17. Status: draft.

## Why

`/factory-install` copies about forty files (scripts, agents, config,
dashboard, the `/factory` skill) into the target project's `factory/` and
`.claude/skills/factory/`, registers a Stop hook in `.claude/settings.json`,
and puts job worktrees in `.worktrees/`. The project ends up carrying a copy
of a plugin's internals that it doesn't own. The factory is a tool working on
the project, not part of it.

## Goal

The factory's code and state live in a per-project home (HOME) outside the
repo. The repo keeps only what humans and CI need to know about the factory:
the AGENTS.md "Software factory" section, `CLAUDE.md` → `@AGENTS.md`, and the
CI workflow.

Chosen over running the code straight from the plugin: each project keeps a
pinned copy of the factory, so a plugin update never changes the code under a
running job, and the copy-adapt-update model (manifest, pristine hashes,
`/factory-update`) stays as it is.

## Design

### Layout

HOME is `${FACTORY_HOME_ROOT:-~/.superpowers-factory}/<repo-basename>-<hash8>/`,
where `hash8` is the first 8 hex characters of sha256 of the repo's real
top-level path. Keying on the path, not the origin URL, gives two clones of
one repo separate state; worktrees belong to one clone.

Not under `~/.claude/` or `~/.config/factory/`: every agent's settings deny
`Write(~/.claude/**)` and `Read(~/.config/factory/**)`, and agents write their
reports into the job folder with the Write tool.

```
<HOME>/
  repo.json            {"repo": "<absolute repo path>", "installed_from": "<plugin version>"}
  factory/             copy of plugin/vendor/factory/factory/, same tree as today
    agents/ bin/ lib/ config.json checks.sh dashboard.html
    runner-settings.json manifest.json
    jobs/              job state (was <repo>/factory/jobs/)
  worktrees/<job-id>/  job worktrees (was <repo>/.worktrees/)
```

Nothing in HOME is under git.

### Path resolution

A new module, `factory/lib/paths.py`, is the one place that resolves paths:

- `HOME = Path(__file__).parents[2]` (the scripts find their own install by
  their location, as today).
- `FACTORY = HOME / "factory"`, `WORKTREES = HOME / "worktrees"`.
- `REPO` comes from `HOME / "repo.json"`. If the file is missing, or its folder
  doesn't exist or isn't a git repo, the caller exits non-zero with
  `repo moved or deleted: <path>; run /factory-install in its new location`.

Every `REPO = Path(__file__).parents[2]` and `repo / "factory" / ...` in
`bin/job`, `bin/gate`, `bin/orchestrate`, `bin/runner`, `bin/stop-hook`,
`bin/doctor`, `lib/orchestrator/*`, `lib/reporting.py` and
`lib/session_learnings.py` switches to these names. `jobcli`, `pipeline`,
`agents` and `loop` get them passed in rather than working them out again.
Job worktrees are created at `WORKTREES / <job-id>` (including revert
worktrees).

A new plugin tool, `plugin/tools/factory-home [--create]`, prints the HOME
for the current folder's repo. Inside a job worktree it resolves the main
clone through `git rev-parse --git-common-dir`. Outside a git repo it exits
non-zero. `--create` creates HOME and writes `repo.json`. Plugin skills and
hooks use this tool. The factory's own scripts never need it.

### Entry points

- **`/factory`**: moves into the plugin as `plugin/skills/factory/SKILL.md`,
  a thin launcher. It runs `factory-home`, stops with "run /factory-install"
  when there is no HOME, and otherwise runs `<HOME>/factory/bin/orchestrate`
  and talks to it as the current skill does. No per-project copy of the skill
  is made.
- **Stop hook**: the plugin's `hooks/hooks.json` gets a second Stop entry,
  `plugin/hooks/factory-stop.py`. With no HOME it does nothing. Otherwise it
  runs `<HOME>/factory/bin/stop-hook`. The project's `.claude/settings.json`
  is not touched. `plugin/tools/factory-uninstall-settings` stays, to clean up
  old installs.
- **Dashboard**: `cd <HOME>/factory && python3 -m http.server`. Install and
  doctor print the exact command.

### Agents and checks

- `lib/orchestrator/prompts.py` adds a `Factory home: <HOME>` line next to
  `Main checkout`. Job folders are already passed as absolute paths, now under
  HOME.
- Agent prompts (`factory/agents/*.md`) and the vendored `/factory` skill text
  replace `cd <main checkout> && factory/bin/job ...` with
  `<factory home>/factory/bin/job ...`, and mentions of `factory/checks.sh` and
  `factory/config.json` with their HOME paths.
- Runtime adapters (`lib/runtimes/*.py`) point `--add-dir`, the gate hook and
  any other named path at HOME, not `<repo>/factory`.
- `bin/gate` and `bin/stop-hook` run `<HOME>/factory/checks.sh` with the
  worktree or repo as cwd.
- `runner-settings.json` keeps its relative rules (`Bash(factory/bin/job *)`,
  `Edit(./factory/bin/**)`, ...). The claude runtime rewrites them to absolute
  HOME rules (`Bash(<HOME>/factory/bin/job *)`, `Edit(//<HOME>/factory/bin/**)`)
  in each agent's generated settings, so agents still can't edit the factory's
  code, config or checks.
- Because `checks.sh` and `config.json` are outside the repo, no PR can change
  them. The default `protected_paths` becomes `[]`. The setting stays for a
  project's own files.
- `PLAN_PATH_EXCLUDED` keeps `factory/` and `.worktrees/` to stay safe with
  old-layout repos.

### What the repo keeps

- The AGENTS.md "Software factory" section, rewritten to say where HOME is and
  which plugin commands drive the factory (`/factory`, `/factory-handoff`,
  `/factory-update`, `/factory-uninstall`, `factory/bin/doctor` in HOME).
- `CLAUDE.md` → `@AGENTS.md`, under today's rules.
- `.github/workflows/factory-checks.yml`. It inlines the commands from
  `checks.sh`, because CI can't see HOME. Install writes them, and doctor warns
  when `checks.sh` and the workflow drift apart.

Install no longer adds `factory/jobs/` or `.worktrees/` to `.gitignore`.

### Lifecycle

- **`/factory-install`**: runs `factory-home --create`, copies
  `$VENDOR/factory/**` to `<HOME>/factory/`, runs `factory-manifest <HOME>`
  (the manifest stays in HOME, uncommitted), adapts `config.json`, `checks.sh`
  and `runner-settings.json` in HOME, creates the labels, and makes the three
  repo edits above. `plugin/vendor/factory/INSTALL.md` step 1 changes to match.
  If HOME already exists, install offers `/factory-update` and overwrites
  nothing.
- **`/factory-update`**: same three-way logic (pristine hash, adapted,
  upstream) applied to `<HOME>/factory/`. It also refreshes the AGENTS.md
  section and the CI workflow's commands. It never commits. The only files
  left to commit are the repo edits.
- **`/factory-uninstall`**: lists what it will remove, then runs
  `git worktree remove` and `git worktree prune` for HOME's worktrees,
  removes `<HOME>/factory/` except `jobs/`, and moves `jobs/` to
  `<HOME>/jobs-archive/`. It removes the AGENTS.md section and the CI workflow
  and keeps the labels. It never commits.
- **Plugin hooks and tools**: `hooks/factory-session.py` reads
  `<HOME>/factory/manifest.json` (`vendor_hash`) for the "older than the
  plugin" notice, and offers the move for an in-repo install. `hooks/factory-learn.py` writes to
  `<HOME>/factory/jobs/session-learnings/`. `tools/factory-handoff-check` and
  `tools/factory-review-diff` find factory config through `factory-home`.

### Unattended runs

- launchd and systemd units run `<HOME>/factory/bin/runner tick` with the repo
  as working directory.
- GitHub Actions (`runner tick --ci`) can't see a local HOME, so the
  `factory-state` branch carries it. Its tree becomes HOME's `factory/` folder:
  code, config, `checks.sh` and `jobs/`.
  - `runner publish-state` writes HOME's code and config to the branch and
    keeps the branch's `jobs/`. Install and update (when the project uses
    Actions mode) and `runner workflow` run it.
  - A tick restores HOME from the branch, and saves back only `jobs/`, keeping
    the branch's code and config. A tick can't overwrite code published while
    it ran.
  - A branch in the old layout (job folders at the root, no `bin/job`) is read
    as jobs only. The next `publish-state` moves them under `jobs/`.
  - The workflow bootstraps HOME before the tick:
    `git fetch origin factory-state` then
    `git archive FETCH_HEAD | tar -x -C "$RUNNER_TEMP/factory-home/factory"`,
    writes `repo.json` for `$GITHUB_WORKSPACE`, and runs
    `python3 "$RUNNER_TEMP/factory-home/factory/bin/runner" tick --ci`. Its
    failure artifact is `$RUNNER_TEMP/factory-home/factory/jobs`.

### Migrating an in-repo install

`/factory-update` detects a legacy `<repo>/factory/bin/job` and offers a
one-time move:

1. Refuse while any job is running or any worktree exists under `.worktrees/`,
   and say which.
2. Create HOME. Copy the current vendored factory into it as a fresh install
   would, then carry over the adapted `config.json`, `checks.sh` and
   `runner-settings.json`, `factory/jobs/` and `manifest.json`.
3. `git rm` the in-repo `factory/` and `.claude/skills/factory/`. Remove the
   factory's Stop hook from `.claude/settings.json` with
   `factory-uninstall-settings`. Drop the `factory/jobs/` and `.worktrees/`
   lines from `.gitignore`. Run `job relocate-worktrees`, the `bin/job`
   command that points each job's recorded `worktree` at `<HOME>/worktrees/<id>`
   (`bin/job` stays the only writer of `job.json`).
4. Rewrite the AGENTS.md section and the CI workflow as install would.
5. Leave everything staged for the human to commit.

This repo migrates the same way after the change ships, by a human running
`/factory-update`. In the same change, AGENTS.md drops its Map entry for the
installed copy, the "installed copy is protected" rule becomes "the installed
factory lives in HOME, outside the repo", and `scripts/check` rules that look
at the installed copy are updated or removed.

## Errors

- No HOME for this repo: plugin skills say "run /factory-install". The Stop
  and session hooks do nothing.
- `repo.json` missing, or its folder gone or not a git repo: every `bin/*`
  script exits non-zero with the message above. Doctor reports it and lists
  HOMEs under the HOME root whose repo no longer exists.
- Legacy in-repo install and a HOME both present: doctor and the session hook
  warn and point at the `/factory-update` migration. Scripts never read both.
- HOME on a different filesystem from the repo is allowed.

## Acceptance

- After `/factory-install`, `git status` in the project shows only AGENTS.md,
  CLAUDE.md and `.github/workflows/factory-checks.yml` changed. No `factory/`,
  `.claude/skills/factory/`, `.worktrees/` or `.claude/settings.json` change.
- `/factory run` builds a job end to end with code, state and the worktree in
  HOME, and the PR's diff touches only the issue's files.
- The Stop hook runs `<HOME>/factory/checks.sh` for interactive sessions in a
  project with a HOME, and does nothing in a project without one.
- `factory-home` gives the same HOME from the main checkout and from a job
  worktree, and different HOMEs for two clones of one repo.
- A moved or deleted repo gives the clear error from every `bin/*` script and
  a doctor finding.
- `/factory-update` migrates a legacy install, carrying over the adapted files
  and job history, and refuses while a job runs.
- `/factory-uninstall` leaves no `<HOME>/factory/` and keeps history in
  `<HOME>/jobs-archive/`.
- Doctor warns when the CI workflow's commands differ from `checks.sh`.
- An Actions tick restores HOME from `factory-state`, runs, and pushes back
  only `jobs/`. `runner publish-state` updates code and config and keeps
  `jobs/`. An old-layout branch is read as jobs.
- Agent settings deny editing `<HOME>/factory/bin/**`, `config.json`,
  `checks.sh` and `runner-settings.json`.

## Testing

Stdlib `unittest`, test first for each task.

- `tests/factory_project.py` and `tests/installed_project.py` install into a
  temporary `FACTORY_HOME_ROOT`, so every existing test that builds a project
  runs against the new layout.
- New tests: `lib/paths.py` (good, missing and broken `repo.json`),
  `tools/factory-home` (main checkout, job worktree, non-repo, `--create`,
  hash key), `hooks/factory-stop.py` (no HOME, HOME), the migration (happy
  path, refusal with a running job), uninstall's archive, doctor's drift
  warning, and the untouched-repo check above.
- Wording tests update for the agent prompts and the install, update,
  uninstall, handoff and `/factory` skills.
- `scripts/known-hashes` is rerun. The PR says whether `scripts/eval` was run,
  since agent prompts change. `scripts/check` passes.

## Phases

1. `lib/paths.py` and `tools/factory-home`. Switch the scripts over, using the
   test harness.
2. The plugin `/factory` skill and `hooks/factory-stop.py`.
3. Agent prompts and runtime adapters.
4. Install, update (with migration), uninstall and doctor.
5. Docs: `INSTALL.md`, README, AGENTS.md.

Vendored edits go in their own commits, as the license requires.

## Non-goals

- Running the factory straight from the plugin without a per-project copy.
- Sharing config between machines or teammates. Each machine installs its own
  HOME.
- Moving HOME automatically when a repo is moved. Reinstalling, or editing
  `repo.json`, does that.
