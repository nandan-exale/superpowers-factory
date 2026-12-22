---
name: factory-uninstall
description: Use when the user wants to remove the software factory from a project. Removes the factory's home, runner, AGENTS.md section and CI workflow; keeps job history and GitHub labels; never commits.
---

# Uninstall the software factory

`$PLUGIN` is the plugin's folder, found below. Work from the project root.
Commit nothing. Ask before anything this list doesn't cover.

## Find the plugin

The plugin's files are two levels above this skill's base directory:

```bash
PLUGIN="<skill base>/../.."
VENDOR="$PLUGIN/vendor/factory"; BIN="$PLUGIN/tools"
```

If `$VENDOR` doesn't exist, this agent has the skill folders without the rest
of the plugin. Stop, and tell your human partner to install the whole plugin:
`npx plugins add nandan-exale/superpowers-factory` for Codex, Cursor or
GitHub Copilot CLI, or `/plugin install superpowers-factory@superpowers-factory`
in Claude Code. Don't download it yourself.

## Steps

1. **Installed?** Run `HOME_DIR="$("$BIN/factory-home")"`. If it fails and
   `factory/bin/job` exists in the repo, it's an old in-repo install: follow
   "Old in-repo install" below instead. If it fails otherwise, say the
   factory isn't installed here and stop. If it succeeds and
   `factory/bin/job` also exists in the repo, say there are two copies and
   offer `/factory-update` (which lets them pick one) before uninstalling;
   stop.
2. **No jobs in flight.** Run `git worktree list`. If any worktree path is
   under `$HOME_DIR/worktrees/`, list them, say each job must be finished or
   rejected (`"$HOME_DIR/factory/bin/job" summary` shows them) before
   uninstalling, and stop.
3. **Runner.** If `"$HOME_DIR/factory/bin/runner" status` reports the
   scheduler installed, run `"$HOME_DIR/factory/bin/runner" uninstall`.
4. **Worktrees.** Run `git worktree prune`. If `git worktree list` still
   shows a worktree under `$HOME_DIR/worktrees/`, show the list and, only
   after a yes, run `git worktree remove --force <path>` for each.
5. **History.** Show what goes: `$HOME_DIR/factory`, `$HOME_DIR/worktrees`
   and `$HOME_DIR/repo.json`; the jobs are kept. If
   `"$HOME_DIR/factory/checks.sh"` differs from
   `"$VENDOR/factory/checks.sh"`, it holds the project's own checks: copy it
   to `"$HOME_DIR/jobs-archive/checks.sh"` first and say so. Copy
   `"$HOME_DIR/factory/reproduce.sh"`, when there is one, to
   `"$HOME_DIR/jobs-archive/reproduce.sh"` too: it is always the project's
   own. Then:

   ```bash
   mkdir -p "$HOME_DIR/jobs-archive" && mv "$HOME_DIR/factory/jobs"/* "$HOME_DIR/jobs-archive"/ 2>/dev/null || true
   ```

   If `"$HOME_DIR/factory/jobs"` still holds anything (a job id already in
   the archive), stop and show it. Otherwise delete `"$HOME_DIR/factory"`,
   `"$HOME_DIR/worktrees"` and `"$HOME_DIR/repo.json"`, and nothing else in
   `$HOME_DIR`.
6. **AGENTS.md.** Remove the `## Software factory` section: from that
   heading up to (not including) the next `## ` heading or the end of the
   file. Leave `CLAUDE.md` unchanged.
7. **CI.** If `.github/workflows/factory-checks.yml` exists and its only job
   runs the commands of the home's `checks.sh` after setup steps, delete it.
   If it does more, show it and ask. Do the same for
   `.github/workflows/factory-runner.yml` (the Actions runner): delete it if
   it is the file `runner workflow` wrote, otherwise show it and ask. Its
   `factory-state` branch stays on GitHub; say so, and that
   `git push origin --delete factory-state` removes it.
8. **Stop the offer.** Run `"$BIN/factory-state" decline`, so new sessions
   don't offer `/factory-install` again.
9. **Hand over.** Show `git status` and `git diff --stat`, suggest the
   message `chore: uninstall software factory`, and let them commit. Then
   tell them what was kept and how to remove it themselves: the job history
   is in `$HOME_DIR/jobs-archive`, and `rm -rf "$HOME_DIR"` removes it.

   ```bash
   gh label delete factory --yes
   gh label delete factory:needs-info --yes
   gh label delete factory:needs-human --yes
   gh label delete factory:planned --yes
   gh label delete factory:learning --yes
   gh label delete factory:digest --yes
   gh label delete factory:revert --yes
   gh label delete factory:risk-ok --yes
   gh label delete factory:rejected --yes
   ```

   `/factory-install` (or `"$PLUGIN/tools/factory-state" reset` to get the
   offer back) reinstalls later.

## Old in-repo install

Installs before the factory home kept the factory inside the repo
(`factory/bin/job` in the repo, no home).

1. **Installed?** If `factory/bin/job` doesn't exist, say the factory isn't
   installed here and stop.
2. **No jobs in flight.** Run `git worktree list`. If any worktree path is
   under `.worktrees/`, list them, say each job must be finished or rejected
   (`factory/bin/job summary` shows them) before uninstalling, and stop.
3. **Runner.** If `factory/bin/runner status` reports the launchd agent
   installed, run `factory/bin/runner uninstall`.
4. **Files.** The file list is the keys of `files` in `factory/manifest.json`
   that are also in `FILES` from `$PLUGIN/tools/factory_files.py` (the agents
   in `factory/agents`, the orchestrator in `factory/lib`, and the rest), or in
   its `RETIRED` (`.claude/agents`, if present: installs before 0.5.0); delete only
   those. A key that is absolute, has a `..` segment, or isn't in `FILES` or
   `RETIRED`: never delete it, and list it for the human. Without a manifest,
   use `FILES` and `RETIRED`. Delete each listed file that exists, except `factory/checks.sh`
   when it differs from `$PLUGIN/vendor/factory/factory/checks.sh` (it holds
   the project's own checks: keep it and say so). Delete
   `factory/manifest.json`. Then remove directories left empty under
   `factory/` and `.claude/`, never `factory/jobs/` or anything in it:
   `find factory .claude -type d -empty -not -path factory/jobs -not -path 'factory/jobs/*' -delete`.
5. **Stop hook.** Run `"$PLUGIN/tools/factory-uninstall-settings" .`. If it
   exits 1, show its message and stop; don't edit the file by hand.
6. **AGENTS.md.** Remove the `## Software factory` section: from that
   heading up to (not including) the next `## ` heading or the end of the
   file. Leave `CLAUDE.md` unchanged.
7. **CI.** If `.github/workflows/factory-checks.yml` exists and its only job
   runs `bash factory/checks.sh` after setup steps, delete it. If it does
   more, show it and ask.
8. **`.gitignore`.** Leave the `/factory/jobs/` and `/.worktrees/` lines:
   the job history stays on disk and must stay out of git.
9. **Stop the offer.** Run `"$PLUGIN/tools/factory-state" decline`, so new
   sessions don't offer `/factory-install` again.
10. **Hand over.** Show `git status` and `git diff --stat`, suggest the
    message `chore: uninstall software factory`, and let them commit. Then
    tell them what was kept and how to remove it themselves: `rm -rf factory/jobs`,
    and the label commands above.
