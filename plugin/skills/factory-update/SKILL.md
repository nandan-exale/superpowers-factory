---
name: factory-update
description: Use when the user wants to update the software factory installed in the current project to the plugin's current version, or when the session says the installed factory is older than the plugin or still inside the repo. Moves an old in-repo install into the factory home, shows every change, keeps the project's adaptations, never commits.
---

# Factory update

Update the factory in the current project from this plugin. The factory lives
in the project's factory home, outside the repo, `$HOME_DIR` below. The
scripts are in the plugin's `tools/`, `$BIN`, found below. Work from the
project root.

Announce: "I'm using factory-update to update the software factory here."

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

0. **Old in-repo install?** If `factory/bin/job` exists in the repo, the
   factory still lives inside it. Say so, and that the plugin now keeps it in
   a factory home outside the repo. Ask to move it. On no, stop. On yes:

   a. **List the project's edits.** The move installs the plugin's current
      code and agents into the home and carries over only `config.json`,
      `checks.sh`, `runner-settings.json`, `manifest.json` and `jobs/`. Find
      the files this project changed, so they aren't lost:

      ```bash
      "$BIN/factory-update-plan" . --edited
      ```

      Each `edited<TAB><path>` line is a file that matches no version the
      plugin ever shipped (it checks `vendor/known-hashes.json`). Show the
      list. If there is any, save them before the move:

      ```bash
      SAVED="$(mktemp -d)"
      for f in <the edited paths>; do mkdir -p "$(dirname "$SAVED/$f")" && cp "$f" "$SAVED/$f"; done
      ```

   b. **Stop the old runner.** A project that ran the factory on a schedule
      on this machine has a LaunchAgent (macOS) or systemd user timer
      running `factory/bin/runner tick` from the repo, which the move
      deletes. Check, and remember whether it was there:

      ```bash
      factory/bin/runner status
      ```

      If it says `<label>: loaded` (macOS) or lists the timer (Linux), run
      `factory/bin/runner uninstall` now (`factory-migrate` refuses while it
      is scheduled, and while a factory run is in progress).

   c. **Move.** Run `"$BIN/factory-migrate"`. If it refuses because of a
      job worktree, uncommitted changes, a run in progress or the old
      runner, show its message and stop. If it
      says the project already has a factory home, go to **Two copies**
      below. Otherwise it prints `moved: <home>`; go on. If you uninstalled
      the old runner in b, offer to schedule the home's in its place
      (local mode) once the update is done:
      `"$HOME_DIR/factory/bin/runner" install`.

   d. **Put the edits back** into the home, then let steps 1-3 treat them as
      they treat any adaptation:

      ```bash
      HOME_DIR="$("$BIN/factory-home")"
      for f in <the saved paths under factory/>; do cp "$SAVED/$f" "$HOME_DIR/$f"; done
      ```

      The carried-over manifest records what the project installed, so a
      file upstream hasn't changed since then shows as `unchanged` (the
      project's version stays), and one upstream changed too shows as
      `merge`, settled in step 3. Tell your human partner that the
      project's copies of `factory/bin/*` and `factory/lib/*` predate the
      factory home: for those, recommend "merge both" (the project's change
      carried into upstream's file), because keeping the old version as it
      is would break the factory.

      Saved paths under `.claude/` can't go back as they were:
      `.claude/skills/factory/SKILL.md` is the old `/factory` launcher,
      which the plugin now ships itself: show the project's change against
      `$PLUGIN/skills/factory/SKILL.md` and say it isn't carried over. For
      `.claude/agents/<name>.md` (installs before 0.5.0), carry the change
      into `"$HOME_DIR/factory/agents/<name>.md"` and show the result. Then
      list any of the factory's old `.claude/agents/<name>.md` files still in
      the repo (nothing reads them now) and offer to `git rm` them.

   **Two copies.** `factory-migrate` refuses when the project already has a
   factory home: the move started before, or the factory was installed
   again. The factory uses the home and ignores the repo copy. Nothing was
   changed. Its message lists the jobs on each side; for each job's stage
   and PR, run `factory/bin/job summary` (the repo copy) and, if the home
   has a `factory/bin/job`, `"$("$BIN/factory-home" --path)/factory/bin/job" summary`.
   Show both lists and the edited files from step a, and ask which copy to
   keep:

   - **The home** (usual: it's the one the factory has been using). Run
     `"$BIN/factory-migrate" --keep-home`. It moves the repo's jobs to
     `<home>/jobs-archive/from-repo/` and removes the repo copy as a move
     does. The repo copy's edits aren't carried: for each saved file under
     `factory/`, show `diff -u "$HOME_DIR/<path>" "$SAVED/<path>"` and ask
     whether to carry the change into the home's copy (`$HOME_DIR` as in d).
   - **The repo copy**. Run `"$BIN/factory-migrate" --keep-repo`. It moves
     the home's `factory/`, jobs included, aside to
     `<home>/factory-set-aside/`, then moves the repo copy in. Go on with d.

   Either may refuse (a job worktree, uncommitted changes, an earlier
   archive or set-aside in the way): show its message and stop. Never
   delete either side's jobs yourself: the archive and the set-aside folder
   stay until your human partner removes them. Tell them where they are. To
   resume one of those jobs, they can move its folder into
   `"$HOME_DIR/factory/jobs/"` and run
   `"$HOME_DIR/factory/bin/job" relocate-worktrees`.

Then, with or without a move:

```bash
HOME_DIR="$("$BIN/factory-home")"
```

If `factory-home` fails and there's no in-repo install, the factory isn't
installed here: say so and stop.

1. Run `"$BIN/factory-update-plan" "$HOME_DIR"` and show the result grouped
   (paths are under `$HOME_DIR`):
   - `new`, `safe`: will be copied from the plugin;
   - `config`: new keys in `factory/config.json` will be added, existing
     values kept;
   - `settings`: `factory/runner-settings.json` will be replaced with the
     plugin's, keeping the network domains this project added (upstream's own
     domains always follow upstream; one removed here comes back) (if the project
     changed it beyond domains and upstream changed it too, it is a `merge`);
   - `merge`: changed both here and upstream, decided one by one below;
   - `owned`, `unchanged`: left alone.
   - `retired`: files earlier versions installed and this one no longer uses
     (the old `.claude/agents/`), unedited here, so they will be deleted;
   - `retired-edited`: the same, but edited in this project: show the diff
     against `"$HOME_DIR/factory/agents/<name>.md"` and carry the project's
     changes into that file (the new copy is the one the factory reads), then
     delete the old file.
2. Ask your human partner to go ahead. On yes, run
   `"$BIN/factory-update-plan" "$HOME_DIR" --apply-safe`.
3. For each `merge` file: show `diff -u "$HOME_DIR/<path>" "$VENDOR/<path>"`,
   say in one line what upstream changed and what the project changed, and
   ask: keep the project's version, take upstream's, or merge both. For
   "merge both", edit `"$HOME_DIR/<path>"` to carry upstream's change into
   the project's version, then show the result. Once the file is settled
   (any of the three answers), run
   `"$BIN/factory-update-plan" "$HOME_DIR" --resolved <path>` so the update
   stops being offered for it. Don't skip this: until every merge is
   resolved, the next session offers the update again.
4. **Repo side.** The repo keeps only these; show each change before making
   it.
   - **AGENTS.md:** bring the `## Software factory` section to the text
     `/factory-install` writes (the paragraph in "Step 2 (Adapt),
     AGENTS.md" of `$PLUGIN/skills/factory-install/SKILL.md`), replacing
     sentences that place the factory, its jobs or `.worktrees/` inside the
     repo.
   - **CI checks:** if `.github/workflows/factory-checks.yml` runs
     `bash factory/checks.sh`, rewrite that step to the commands of
     `"$HOME_DIR/factory/checks.sh"` inline (one `run:` line each, in order,
     skipping the shebang, comments and `set` lines), as install does: CI
     can't see the home.
   - **Actions runner:** if `.github/workflows/factory-runner.yml` exists,
     regenerate it pinned to the CLI version the current file installs (the
     `X.Y.Z` in its `npm install -g <package>@X.Y.Z` line):

     ```bash
     NEW="$(mktemp)"
     "$HOME_DIR/factory/bin/runner" workflow --cli-version X.Y.Z > "$NEW"
     diff -u .github/workflows/factory-runner.yml "$NEW"
     ```

     Show the diff and, on yes, `cp "$NEW" .github/workflows/factory-runner.yml`.
     After a move, say the old workflow can't run the factory (it looks for
     `factory/` in the repo). The command also publishes the home's code and
     config to the `factory-state` branch and pins a hash of that code in
     the new workflow. If it fails, show the error; once it's fixed, run the
     `workflow` command again. Tell them to commit and
     merge the new workflow through a PR: until it's merged, CI will refuse to run,
     because the branch's code no longer matches the hash the old workflow
     pins. The code is already published, so if they say no, say CI will
     refuse to run until a workflow with the new hash is merged. Never
     offer `"$HOME_DIR/factory/bin/runner" publish-state` as a substitute:
     alone it makes CI refuse to run too.

     The new workflow's job runs in the `factory` environment, whose secrets
     only the default branch can use; repository secrets reach a workflow on
     any branch. If the current file has no `environment: factory` line,
     or `"$HOME_DIR/factory/bin/doctor" --ci` warns about the environment
     or repo secrets, set it up as `$PLUGIN/skills/factory-install/SKILL.md`
     (Step 2, GitHub Actions runner, items 3 and 4) says: show the `gh api`
     commands that create the environment and restrict it to the default
     branch, run them on yes, and tell them to add `FACTORY_GH_TOKEN` and
     the runtime's `FACTORY_<RUNTIME>_TOKEN` as environment secrets with
     `gh secret set <name> --env factory`. The job still reads repository
     secrets of the same name, so it keeps running meanwhile; once the
     environment has its own, they delete the repository copies with
     `gh secret delete <name>`. Never ask for or set the values yourself.
     Remind them to keep `FACTORY_GH_TOKEN` without the Workflows
     permission (`workflow` scope on a classic token).
5. Create the label that rejection memory needs. `--force` makes this safe when
   it already exists:

   ```bash
   gh label create factory:rejected --color BFD4F2 --force --description "The factory rejected this request; later intakes check new issues against it"
   ```

   If `gh` is missing or the command fails, say so and give the user this
   command to run themselves.
6. Run `"$HOME_DIR/factory/bin/doctor" --fast` and report any FAIL or WARN.
7. Show `git status` and `git diff --stat`, suggest the message
   `chore: update software factory` (after a move:
   `chore: move software factory out of the repo`), and stop. Don't commit
   or push. The home's files aren't in git; say which ones changed.
