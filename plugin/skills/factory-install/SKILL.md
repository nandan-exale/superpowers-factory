---
name: factory-install
description: Use when the user wants to set up the software factory (with Superpowers handoff support) in the current project. Copies the vendored factory from this plugin and adapts it to the project.
---

# Factory install

Install the factory from this plugin into the project in the current working
directory. The source is the plugin's `vendor/factory/`, `$VENDOR`, found
below.

Announce: "I'm using factory-install to set up the software factory here."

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

## 0. Choose the runtime

Ask which agent CLI runs the factory's agents:
claude, codex, opencode, copilot or cursor. One runtime per project; changing
it later is one key in the home's `factory/config.json`. Check its CLI is installed (`claude`, `codex`,
`opencode`, `copilot` or `cursor-agent` on `PATH`) and logged in.

For anything but claude, ask for the model id for each tier the routing uses:
`fast`, `balanced`, `strong`, `frontier` (two or more tiers may share a
model). Write them to `runtimes.<runtime>.tiers` after the copy, and set
`runtime`. For codex, also ask whether to add prices for those models to
`runtimes.codex.prices_usd_per_mtok` (without them its cost shows as n/a).
For opencode, ask which environment variable holds its model provider's key
(for example `OPENROUTER_API_KEY`) and write it to
`runtimes.opencode.credential_env`. For copilot and cursor, which report no
cost, set `budgets.job_runs` (suggest 40) and `budgets.daily_runs` (suggest
150) and say why: the dollar budgets can't see their spend.

## 1. Superpowers must be installed

Your available skills must include `superpowers:test-driven-development`,
`superpowers:systematic-debugging` and
`superpowers:verification-before-completion`. The factory's builder loads them
for planned jobs. If any is missing, tell your human partner to install
Superpowers and stop.

## 2. Follow the upstream installer, with these overrides

Read `$VENDOR/INSTALL.md` and follow it, with these changes:

- **Step 1 (Copy):** if `"$BIN/factory-home"` prints a home, the factory is
  already installed: offer `/factory-update` and stop. If `factory/bin/job`
  exists in the repo, it's an old in-repo install: offer `/factory-update`
  (which moves it) and stop. Otherwise create the home and copy into it,
  from `$VENDOR`, not from GitHub:

  ```bash
  FACTORY_HOME="$("$BIN/factory-home" --create)"
  for f in factory/agents/intake.md factory/agents/spec-writer.md factory/agents/builder.md \
    factory/agents/reviewer-code.md factory/agents/reviewer-security.md \
    factory/agents/reviewer-ux.md factory/agents/reviewer-ui.md factory/agents/approver.md factory/agents/learner.md \
    factory/agents/advisor.md \
    factory/lib/runtimes/__init__.py factory/lib/runtimes/claude.py \
    factory/lib/runtimes/codex.py factory/lib/runtimes/opencode.py \
    factory/lib/runtimes/copilot.py factory/lib/runtimes/cursor.py \
    factory/lib/orchestrator/__init__.py factory/lib/orchestrator/agents.py \
    factory/lib/orchestrator/jobcli.py factory/lib/orchestrator/prompts.py \
    factory/lib/orchestrator/readonly.py factory/lib/orchestrator/pipeline.py \
    factory/lib/orchestrator/loop.py factory/lib/secretscan.py factory/lib/reporting.py \
    factory/lib/review_page.py factory/lib/reproduction.py \
    factory/lib/session_learnings.py factory/lib/layout.py factory/lib/state_hash.py \
    factory/lib/plan_tasks.py \
    factory/bin/orchestrate \
    factory/config.json factory/checks.sh factory/bin/job factory/bin/gate factory/bin/route \
    factory/bin/stop-hook factory/bin/doctor factory/bin/runner factory/runner-settings.json \
    factory/dashboard.html
  do mkdir -p "$(dirname "$FACTORY_HOME/$f")" && cp "$VENDOR/$f" "$FACTORY_HOME/$f"; done
  chmod +x "$FACTORY_HOME"/factory/checks.sh "$FACTORY_HOME"/factory/bin/*
  ```

  Nothing is written to the repo in this step. Tell your human partner where
  the home is. The `/factory` skill ships in the plugin, so it isn't copied.

- **Step 1 (Copy), manifest:** right after copying, before adapting any file,
  run `"$BIN/factory-manifest" "$FACTORY_HOME"`. It records each copied
  file's pristine hash in the home's `factory/manifest.json` (it stays in the
  home and isn't committed), so `/factory-update` can tell your adaptations
  from upstream changes later.

- **Every later step that edits `factory/config.json`, `factory/checks.sh`,
  `factory/reproduce.sh` or `factory/runner-settings.json`:** edit `"$FACTORY_HOME/factory/<file>"`.

- **Step 2 (Adapt), labels:** also create the planned, learning, digest,
  revert, risk-ok and rejected labels:

  ```bash
  gh label create factory:planned --color 0E8A16 --description "Spec and plan approved before filing; the factory builds the plan as written"
  gh label create factory:learning --color C5DEF5 --description "Factory-proposed check or rule; add 'factory' to build it"
  gh label create factory:digest --color 0E8A16 --description "Daily factory digest"
  gh label create factory:revert --color B60205 --description "Reverts a factory merge that broke the base branch"
  gh label create factory:risk-ok --color FBCA04 --description "A human reviewed this issue's risky changes; the factory may merge them"
  gh label create factory:rejected --color BFD4F2 --description "The factory rejected this request; later intakes check new issues against it"
  ```

- **Step 2 (Adapt), AGENTS.md:** add this paragraph to the Software factory
  section:

  ```markdown
  The software factory is installed outside this repo, in its factory home
  (`factory-home` from the superpowers-factory plugin prints it). `/factory run`
  builds every open issue labeled `factory`, one PR per issue. Issues labeled
  `factory:planned` carry a spec and plan approved before filing, usually
  filed with `/factory-handoff`; they skip intake and the spec writer. The
  checks the factory runs are the home's `factory/checks.sh`; CI runs the same
  commands from `.github/workflows/factory-checks.yml`.
  ```

- **Step 2 (Adapt), CLAUDE.md:** if the project has `AGENTS.md` and no
  `CLAUDE.md`, create `CLAUDE.md` containing the single line `@AGENTS.md`.
  If it has both and `CLAUDE.md` has no `@AGENTS.md` line, append one. If it
  uses only `CLAUDE.md`, change nothing. If `CLAUDE.md` is a symlink to
  `AGENTS.md`, change nothing. For other runtimes the section goes in
  `AGENTS.md`, which they all read; don't create `CLAUDE.md`.

- **Step 2 (Adapt), Stop hook:** nothing to register. The plugin's own Stop
  hook runs the home's `factory/bin/stop-hook` (for the `claude` runtime;
  other agents don't run Claude Code's hooks, and the gate runs `checks.sh`
  for every runtime). Don't edit `.claude/settings.json`, and don't add
  `.gitignore` lines: the home holds the jobs and worktrees.

- **Step 2 (Adapt), CI:** if the project's existing CI already runs the
  commands in `"$FACTORY_HOME/factory/checks.sh"` on pull requests, add
  nothing and say so. Otherwise create `.github/workflows/factory-checks.yml`:
  on `pull_request` and on `push` to the base branch, check out the code, run
  the toolchain setup steps copied from the project's existing workflows
  (or the stack's standard `actions/setup-*` action if it has none), then the
  commands of `"$FACTORY_HOME/factory/checks.sh"` inline (one `run:` line
  each, in order, skipping the shebang, comments and `set` lines). CI can't
  see the home, so don't run `checks.sh` itself. If
  `.github/workflows/factory-checks.yml` already exists, show your human
  partner the difference and ask before changing it.

- **Step 2 (Adapt), hands-off running:** in `"$FACTORY_HOME/factory/runner-settings.json"`,
  add the package hosts the project's checks need to
  `sandbox.network.allowedDomains` (for example `registry.npmjs.org`,
  `pypi.org` and `files.pythonhosted.org`), found from the lockfiles and
  `"$FACTORY_HOME/factory/checks.sh"`. List them for your human partner. Don't loosen
  anything else in that file. Dev servers can bind to localhost
  (`allowLocalBinding` is already on), but a tool that needs a Unix socket,
  such as agent-browser, may not work inside the sandbox
  (`sandbox.network.allowUnixSockets` exists but isn't set); say so as a
  known limitation instead of widening it. The runner also needs branch
  protection on the base branch (no force pushes, no deletion): `doctor`
  warns when it's missing, so tell them to enable it on GitHub. Changes to
  the home's `factory/bin/**` and `factory/runner-settings.json` take effect
  as soon as they're made (the home isn't a branch); if Python or `PATH`
  changes, run `"$FACTORY_HOME/factory/bin/runner" install` again. Then tell them the runner needs three steps
  they do themselves: (1) make a separate clone of the project for the
  runner, so it never works in the checkout they edit (the runner's
  working directory); (2) run
  `claude setup-token`, then
  `security add-generic-password -s factory-claude-token -a "$USER" -w`
  and paste the token at its prompt (another runtime's credential, the
  value of its `credential_env`, goes in `factory-<runtime>-token` instead;
  copilot needs none, it uses gh's login); (3) in that clone, run
  `"$FACTORY_HOME/factory/bin/runner" install`. Never ask for, read or store the token.

- **Step 2 (Adapt), GitHub Actions runner (optional, off by default):** ask
  whether to run the factory on a schedule in GitHub Actions. Skip this unless
  they say yes.
  1. `gh repo view --json visibility --jq .visibility`. If it's `PUBLIC`,
     warn: "Scheduled workflows run with the factory's secrets. Forks and
     other branches can't reach them, but anyone who can push to the default
     branch can change the workflow; protect that branch." Go on only if
     they confirm.
  2. Write the workflow, pinned to the installed agent CLI (`<cli>` is
     `claude`, `codex`, `opencode` or `copilot`; cursor can't run on
     Actions, so the runner refuses it):

     ```bash
     mkdir -p .github/workflows
     "$FACTORY_HOME/factory/bin/runner" workflow --cli-version "$(<cli> --version | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1)" \
       > .github/workflows/factory-runner.yml
     ```

  3. The workflow's job runs in the `factory` environment. Its secrets go
     there, not in the repository: repository secrets reach a workflow on any
     branch, so anyone with write access could push a branch whose workflow
     prints them. Show these commands and run them on yes; they create the
     environment and let only the default branch deploy to it:

     ```bash
     BRANCH="$(gh repo view --json defaultBranchRef --jq .defaultBranchRef.name)"
     gh api -X PUT "repos/{owner}/{repo}/environments/factory" \
       -F "deployment_branch_policy[protected_branches]=false" \
       -F "deployment_branch_policy[custom_branch_policies]=true"
     gh api -X POST "repos/{owner}/{repo}/environments/factory/deployment-branch-policies" \
       -f name="$BRANCH" -f type=branch
     ```

     The second command fails if that branch is already listed; that's fine.
     If the first fails for a private repository, say environment branch
     rules need GitHub Pro, Team or Enterprise there (or a public repo);
     without them the secrets reach every branch's workflows, so ask
     whether to go on.
  4. Tell them to create the environment secrets themselves (never ask for
     their values, and never run `gh secret set` with a value yourself):
     - `FACTORY_CLAUDE_TOKEN`: the output of `claude setup-token` (for
       another runtime, `FACTORY_<RUNTIME>_TOKEN` with its credential;
       copilot needs none);
     - `FACTORY_GH_TOKEN`: a fine-grained personal access token (or GitHub
       App token) for this repo only, with Contents, Issues and Pull
       requests read/write and Actions read. Keep it without the Workflows
       permission (a classic token: without the `workflow` scope), so
       nothing the factory pushes can add or change a workflow.
       `GITHUB_TOKEN` isn't enough: pushes and PRs it makes don't trigger
       the project's CI.

     `gh secret set FACTORY_CLAUDE_TOKEN --env factory` prompts for the
     value, so they can paste it there. If either secret already exists as
     a repository secret, they delete that copy (`gh secret delete
     FACTORY_CLAUDE_TOKEN`) once the environment has its own.
  5. `runner workflow` publishes the home's code and config to the
     `factory-state` branch, which the workflow bootstraps the home from,
     and pins a hash of that code in the workflow (`FACTORY_CODE_SHA256`).
     Say that after every change to the home's config or checks they must
     re-run `runner workflow` (as in step 2), then commit and
     merge the new workflow through a PR. `"$FACTORY_HOME/factory/bin/runner" publish-state`
     alone makes CI refuse to run: the branch's code no longer matches the
     pinned hash.
  6. Run `"$FACTORY_HOME/factory/bin/doctor" --ci` and report any FAIL or WARN.
     The branch keeps job state too; don't protect it.

- **Step 3 (Verify):** instead of upstream's list, run `"$FACTORY_HOME/factory/bin/doctor" --fast`.
  It must exit 0. It checks the config, agent frontmatter (the builder's
  `tools` includes `Skill`, which is expected), files and permissions,
  the plugin's Stop hook, `CLAUDE.md`, the labels and
  `checks.sh`. Report any `WARN` lines to your human partner. If you wrote
  `reproduce.sh`, also run it on one existing test file, as upstream's list
  says.
- **Step 4 (Hand over):** don't commit. Show `git status`: only `AGENTS.md`,
  `CLAUDE.md` and the CI workflow should appear. Show the diff, suggest the message
  `chore: install software factory`, and let them commit and push. Print the
  dashboard command `cd "$FACTORY_HOME/factory" && python3 -m http.server`.

## 3. Tell them how to use it

- Design with `superpowers:brainstorming`, plan with `superpowers:writing-plans`,
  then run `/factory-handoff` instead of executing the plan here.
- Run `/factory run` in your agent, or `"$FACTORY_HOME/factory/bin/orchestrate" run` in a
  terminal from the project root.
- Ordinary `factory` issues still work as upstream, through intake.
- `"$FACTORY_HOME/factory/bin/doctor"` checks the install at any time; `--fast` skips the
  project's checks.
