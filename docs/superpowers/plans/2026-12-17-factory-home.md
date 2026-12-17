# Factory home Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `/factory-install` copies the factory into a per-project HOME
(`~/.superpowers-factory/<repo>-<hash8>/`) instead of the repo, so the repo
keeps only the AGENTS.md section, `CLAUDE.md` and the CI checks workflow.

**Spec:** `docs/superpowers/specs/2026-12-17-factory-home-design.md`. Read it first.

**Architecture:** Every factory script still finds its install by its own
location (`HOME = Path(__file__).parents[2]`), but reads the repo it builds
from `HOME/repo.json` through one module, `factory/lib/layout.py`. To keep the
test suite green between tasks, `layout` has a **legacy fallback**: with no
`repo.json` and a `.git` in HOME, HOME *is* the repo (today's in-repo install,
where `parents[2]` is the repo) and worktrees stay in `<repo>/.worktrees`. So
each script can switch over on its own, and old installs keep working until
`/factory-update` migrates them. The plugin finds a project's HOME with a new
helper, `plugin/tools/factory_home.py`.

**Tech Stack:** Python 3.10+ standard library, `unittest`, git, the `gh` CLI
(faked in tests). No new dependencies.

**Rules for every task** (from AGENTS.md):
- Edits under `plugin/vendor/` go in their own commits, never mixed with
  plugin-side or doc edits. After each vendored commit, run
  `scripts/known-hashes` and commit `plugin/vendor/known-hashes.json` alone
  with the message `chore: refresh known hashes`.
- Run `scripts/check --fast` before every commit, and the focused tests shown
  in the task. Full `scripts/check` runs in Task 18.
- Commit messages: conventional (`feat:`, `fix:`, `test:`, `docs:`, `chore:`),
  imperative, no attribution trailer.
- Run tests with `python3 -m unittest <module>` from `tests/`, for example
  `cd tests && python3 -m unittest test_layout -v`.

---

## File map

**Vendored factory (`plugin/vendor/factory/`)**
- Create `factory/lib/layout.py`: `repo_of(home)`, `worktrees_of(home)`, `is_home(home)`.
- Modify `factory/bin/job`: REPO/WORKTREES from `layout`; new `relocate-worktrees` command.
- Modify `factory/bin/gate`, `factory/bin/stop-hook` (`--repo`), `factory/bin/orchestrate`,
  `factory/bin/doctor`, `factory/bin/runner`: use `layout`.
- Modify `factory/lib/orchestrator/{jobcli,agents,prompts,pipeline,loop}.py`: take the factory dir explicitly.
- Modify `factory/lib/runtimes/claude.py`: absolute HOME rules, gate hook path.
- Modify `factory/lib/session_learnings.py`: `Where(repo, factory)` instead of `top`.
- Modify `factory/agents/*.md`, `factory/config.json` (`protected_paths: []`), `INSTALL.md`.
- Delete `.claude/skills/factory/SKILL.md` (moves into the plugin).

**Plugin (`plugin/`)**
- Create `tools/factory_home.py`, `tools/factory-home`, `tools/factory-migrate`.
- Create `hooks/factory-stop.py`; modify `hooks/hooks.json`, `hooks/factory-session.py`, `hooks/factory-learn.py`.
- Create `skills/factory/SKILL.md` (moved and rewritten launcher).
- Modify `tools/factory_files.py`, `tools/factory-handoff-check`, `tools/factory-review-diff`,
  `tools/factory-update-plan` (root argument is HOME).
- Rewrite `skills/factory-install/SKILL.md`, `skills/factory-update/SKILL.md`, `skills/factory-uninstall/SKILL.md`;
  touch `skills/factory-handoff/SKILL.md`, `skills/factory-review/SKILL.md` where they say `factory/...`.

**Tests (`tests/`)**
- Create `test_layout.py`, `test_factory_home.py`, `test_factory_stop_hook.py`, `test_factory_migrate.py`,
  `test_runner_state_split.py`, `test_untouched_repo.py`.
- Modify `factory_project.py`, `installed_project.py` (install into a temp HOME), and every test that
  builds paths as `root / "factory/..."` (Task 8 sweep).

**Docs and repo:** `README.md`, `AGENTS.md`, `scripts/check`.

---

# Part A: vendored factory

### Task 1: `layout.py`, the one place that resolves paths

**Files:**
- Create: `plugin/vendor/factory/factory/lib/layout.py`
- Modify: `plugin/tools/factory_files.py` (`LIB` tuple: add `"factory/lib/layout.py"`)
- Test: `tests/test_layout.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_layout.py
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin" / "vendor" / "factory" / "factory" / "lib"))
import layout  # noqa: E402


class LayoutTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.home = self.tmp / "home"
        (self.home / "factory").mkdir(parents=True)

    def write_repo_json(self, data):
        (self.home / "repo.json").write_text(json.dumps(data))

    def test_home_layout_reads_repo_json(self):
        self.write_repo_json({"repo": str(self.repo)})
        self.assertEqual(layout.repo_of(self.home), self.repo)
        self.assertEqual(layout.worktrees_of(self.home), self.home / "worktrees")
        self.assertTrue(layout.is_home(self.home))

    def test_legacy_layout_is_the_repo_itself(self):
        self.assertEqual(layout.repo_of(self.repo), self.repo)
        self.assertEqual(layout.worktrees_of(self.repo), self.repo / ".worktrees")
        self.assertFalse(layout.is_home(self.repo))

    def test_missing_repo_folder_names_it(self):
        self.write_repo_json({"repo": str(self.tmp / "gone")})
        with self.assertRaises(SystemExit) as cm:
            layout.repo_of(self.home)
        self.assertIn("repo moved or deleted", str(cm.exception))
        self.assertIn(str(self.tmp / "gone"), str(cm.exception))

    def test_folder_that_is_not_git_is_refused(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        self.write_repo_json({"repo": str(plain)})
        with self.assertRaises(SystemExit) as cm:
            layout.repo_of(self.home)
        self.assertIn("repo moved or deleted", str(cm.exception))

    def test_unreadable_repo_json_says_reinstall(self):
        (self.home / "repo.json").write_text("{not json")
        with self.assertRaises(SystemExit) as cm:
            layout.repo_of(self.home)
        self.assertIn("run /factory-install", str(cm.exception))

    def test_no_repo_json_and_no_git_says_reinstall(self):
        with self.assertRaises(SystemExit) as cm:
            layout.repo_of(self.home)
        self.assertIn("run /factory-install", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run it to make sure it fails**

Run: `cd tests && python3 -m unittest test_layout -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'layout'`

- [ ] **Step 3: Write `layout.py`**

```python
# plugin/vendor/factory/factory/lib/layout.py
"""Where an install's repo and worktrees are. `home` is the folder holding factory/ (Path(__file__).parents[2]
in every script). A HOME install has home/repo.json and keeps worktrees in home/worktrees. A legacy install
lives in the repo itself: no repo.json, home is the repo, worktrees are in .worktrees."""

import json
from pathlib import Path

REPO_FILE = "repo.json"


def is_home(home):
    return (Path(home) / REPO_FILE).is_file()


def repo_of(home):
    """The repo this install builds; SystemExit with what to do when it can't be found."""
    home = Path(home)
    if not is_home(home):
        if (home / ".git").exists():
            return home
        raise SystemExit(f"factory: no {home / REPO_FILE}; run /factory-install in the project")
    try:
        repo = Path(json.loads((home / REPO_FILE).read_text(encoding="utf-8"))["repo"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f"factory: {home / REPO_FILE} is unreadable ({exc}); run /factory-install in the project")
    if not (repo / ".git").exists():
        raise SystemExit(f"factory: repo moved or deleted: {repo}; run /factory-install in its new location")
    return repo


def worktrees_of(home):
    home = Path(home)
    return home / "worktrees" if is_home(home) else home / ".worktrees"
```

Add `"factory/lib/layout.py",` to `LIB` in `plugin/tools/factory_files.py`
(after `"factory/lib/session_learnings.py"`), so installs copy it. That line
is plugin-side: commit it separately in Step 5.

- [ ] **Step 4: Run the tests**

Run: `cd tests && python3 -m unittest test_layout -v`
Expected: 6 tests, OK

- [ ] **Step 5: Commit (vendored, then plugin, then hashes)**

```bash
git add plugin/vendor/factory/factory/lib/layout.py tests/test_layout.py
git commit -m "feat: add layout module that finds an install's repo and worktrees"
git add plugin/tools/factory_files.py
git commit -m "feat: install layout.py with the factory"
scripts/known-hashes && git add plugin/vendor/known-hashes.json && git commit -m "chore: refresh known hashes"
scripts/check --fast
```

---

### Task 2: `bin/job` uses `layout`, and gains `relocate-worktrees`

**Files:**
- Modify: `plugin/vendor/factory/factory/bin/job:68-77` (path setup), `:662` (revert worktree), `:2210` (new job worktree), usage text and dispatcher (near `:2784`)
- Modify: `tests/factory_project.py` (optional HOME layout)
- Test: `tests/test_job_home_layout.py`

- [ ] **Step 1: Let `FactoryProject` build a HOME layout**

In `tests/factory_project.py`, give `FactoryProject.__init__` a `home=False`
keyword and add a `factory` attribute that tests use instead of
`self.repo / "factory"`:

```python
    def __init__(self, root, home=False):
        root = Path(root).resolve()
        self.origin = root / "origin.git"
        self.repo = root / "project"
        template = _template()
        shutil.copytree(template.origin, self.origin, symlinks=True)
        shutil.copytree(template.repo, self.repo, symlinks=True)
        config = self.repo / ".git" / "config"
        config.write_text(config.read_text().replace(str(template.origin), str(self.origin)))
        self.sha = template.sha
        self.gh_calls = []
        self.issue = None
        self.rejections = []
        self.home = self.repo
        if home:
            # Move the install out of the repo, as /factory-install now leaves it.
            self.home = root / "home"
            self.home.mkdir()
            shutil.move(str(self.repo / "factory"), str(self.home / "factory"))
            (self.home / "repo.json").write_text(json.dumps({"repo": str(self.repo)}))
            git(self.repo, "rm", "-rq", "--cached", "factory")
            git(self.repo, "commit", "-qm", "move factory out")
            git(self.repo, "push", "-q", "origin", "main")
            self.sha = git(self.repo, "rev-parse", "HEAD")
        self.factory = self.home / "factory"
```

Add `import json` at the top. In `load_job`, change
`path = self.repo / "factory" / "bin" / "job"` to
`path = self.factory / "bin" / "job"`. Leave every other line alone.
Task 8 makes HOME the default.

- [ ] **Step 2: Write the failing test**

```python
# tests/test_job_home_layout.py
import json
import tempfile
import unittest
from pathlib import Path

from factory_project import FactoryProject, plan_body


class JobHomeLayoutTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()

    def test_home_install_reads_repo_from_repo_json(self):
        p = FactoryProject(self.tmp, home=True)
        mod = p.load_job()
        self.assertEqual(mod.REPO, p.repo)
        self.assertEqual(mod.FACTORY, p.home / "factory")
        self.assertEqual(mod.WORKTREES, p.home / "worktrees")

    def test_new_job_worktree_is_under_home(self):
        p = FactoryProject(self.tmp, home=True)
        p.set_issue(plan_body(p.sha))
        mod = p.load_job()
        job = p.create_job(mod)
        self.assertEqual(Path(job["worktree"]), p.home / "worktrees" / job["id"])

    def test_legacy_install_keeps_dot_worktrees(self):
        p = FactoryProject(self.tmp)
        p.set_issue(plan_body(p.sha))
        mod = p.load_job()
        job = p.create_job(mod)
        self.assertEqual(Path(job["worktree"]), p.repo / ".worktrees" / job["id"])

    def test_relocate_worktrees_points_jobs_at_home(self):
        p = FactoryProject(self.tmp, home=True)
        p.set_issue(plan_body(p.sha))
        mod = p.load_job()
        job = p.create_job(mod)
        path = p.factory / "jobs" / job["id"] / "job.json"
        data = json.loads(path.read_text())
        data["worktree"] = str(p.repo / ".worktrees" / job["id"])
        path.write_text(json.dumps(data))
        mod.cmd_relocate_worktrees()
        self.assertEqual(json.loads(path.read_text())["worktree"], str(p.home / "worktrees" / job["id"]))

    def test_relocate_worktrees_refuses_while_an_old_worktree_exists(self):
        p = FactoryProject(self.tmp, home=True)
        p.set_issue(plan_body(p.sha))
        mod = p.load_job()
        job = p.create_job(mod)
        old = p.repo / ".worktrees" / job["id"]
        old.mkdir(parents=True)
        path = p.factory / "jobs" / job["id"] / "job.json"
        data = json.loads(path.read_text())
        data["worktree"] = str(old)
        path.write_text(json.dumps(data))
        with self.assertRaises(SystemExit):
            mod.cmd_relocate_worktrees()
        self.assertEqual(json.loads(path.read_text())["worktree"], str(old))


if __name__ == "__main__":
    unittest.main()
```

Before writing it, read `create_job` in `tests/factory_project.py` to confirm
it returns the job dict. If it returns the id, load the dict from
`p.factory / "jobs" / <id> / "job.json"` instead. Don't change `create_job`.

- [ ] **Step 3: Run it to make sure it fails**

Run: `cd tests && python3 -m unittest test_job_home_layout -v`
Expected: FAIL. `mod.REPO` is `home/..`, and `WORKTREES` / `cmd_relocate_worktrees` don't exist yet.

- [ ] **Step 4: Change `bin/job`'s path setup**

Replace lines 68-77:

```python
REPO = Path(__file__).resolve().parents[2]
FACTORY = REPO / "factory"
JOBS = FACTORY / "jobs"
BIN = FACTORY / "bin"
CONFIG = json.loads((FACTORY / "config.json").read_text())
LABELS = CONFIG["labels"]
BASE = CONFIG["base_branch"]
MARKER = "<!-- factory -->"

sys.path.insert(0, str(FACTORY / "lib"))
```

with:

```python
HOME = Path(__file__).resolve().parents[2]
FACTORY = HOME / "factory"
sys.path.insert(0, str(FACTORY / "lib"))
import layout  # noqa: E402  (factory/lib/layout.py: the repo and worktrees of this install)

REPO = layout.repo_of(HOME)
WORKTREES = layout.worktrees_of(HOME)
JOBS = FACTORY / "jobs"
BIN = FACTORY / "bin"
CONFIG = json.loads((FACTORY / "config.json").read_text())
LABELS = CONFIG["labels"]
BASE = CONFIG["base_branch"]
MARKER = "<!-- factory -->"
```

Line 662: `path = REPO / ".worktrees" / f"revert-{job['id']}"` → `path = WORKTREES / f"revert-{job['id']}"`.
Line 2210: `"worktree": str(REPO / ".worktrees" / job_id),` → `"worktree": str(WORKTREES / job_id),`.

- [ ] **Step 5: Add `relocate-worktrees`**

Add next to `cmd_ensure_worktree`:

```python
def cmd_relocate_worktrees():
    """Point every job's recorded worktree at WORKTREES/<id>, after /factory-update moves an install out of
    the repo. Refuses while any old worktree still exists: its job would lose track of its work."""
    jobs = [json.loads(p.read_text()) for p in sorted(JOBS.glob("*/job.json"))]
    live = [j["worktree"] for j in jobs if j.get("worktree") and Path(j["worktree"]) != WORKTREES / j["id"]
            and Path(j["worktree"]).exists()]
    if live:
        die("finish or remove these worktrees first: " + ", ".join(live))
    moved = 0
    for job in jobs:
        target = str(WORKTREES / job["id"])
        if job.get("worktree") and job["worktree"] != target:
            with locked(job["id"]):
                save({**load(job["id"]), "worktree": target})
            moved += 1
    print(f"RELOCATED: {moved} job(s) now use {WORKTREES}")
```

Before writing it, check the helper names in `bin/job`: `die`, the per-job
lock, and the functions that read and write `job.json` (search for
`def die`, `def locked`, `def save`, `def load`). Use the ones that exist. If
the lock or write helper has another name, use that name in the snippet
above. `bin/job` must stay the only writer of `job.json`.

Add to the usage docstring, after the `ensure-worktree` line:

```
  job relocate-worktrees         point every job's worktree at this install's worktrees folder (after a move)
```

Add to the dispatcher, before the `ensure-worktree` branch:

```python
        elif cmd == "relocate-worktrees" and not args:
            cmd_relocate_worktrees()
```

- [ ] **Step 6: Run the tests, including every existing `bin/job` test**

Run: `cd tests && python3 -m unittest test_job_home_layout test_job_planned test_ensure_worktree test_revert -v`
Expected: OK. The existing tests use the legacy layout, which the fallback still serves.

- [ ] **Step 7: Commit**

```bash
git add plugin/vendor/factory/factory/bin/job
git commit -m "feat: job reads its repo from layout and keeps worktrees in the install"
git add tests/factory_project.py tests/test_job_home_layout.py
git commit -m "test: build job projects with the factory outside the repo"
scripts/known-hashes && git add plugin/vendor/known-hashes.json && git commit -m "chore: refresh known hashes"
scripts/check --fast
```

---

### Task 3: gate, stop-hook, orchestrate and the orchestrator take the factory dir explicitly

**Files:**
- Modify: `factory/bin/gate:26-34`, `factory/bin/stop-hook:29-30` (+ `--repo`), `factory/bin/orchestrate:32-34,73,80,126`
- Modify: `factory/lib/orchestrator/jobcli.py`, `agents.py`, `prompts.py`, `pipeline.py:62-77,179,438-439`, `loop.py:55,61,114,162`
- Test: `tests/test_orchestrator_home.py`; update the callers in `tests/test_orchestrator_helpers.py`, `test_pipeline.py`, `test_loop.py`

All paths below are under `plugin/vendor/factory/`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_orchestrator_home.py
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin" / "vendor" / "factory" / "factory" / "lib"))
from orchestrator import agents, prompts  # noqa: E402
from orchestrator.jobcli import JobCli  # noqa: E402

VENDOR_FACTORY = Path(__file__).resolve().parents[1] / "plugin" / "vendor" / "factory" / "factory"
JOB = {"id": "001-x", "worktree": "/w/001-x", "branch": "factory/001-x", "issue": 1}


class OrchestratorHomeTest(unittest.TestCase):
    def test_jobcli_finds_bin_jobs_and_config_in_the_factory_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            cli = JobCli("/some/repo", Path(tmp) / "factory")
            self.assertEqual(cli.repo, Path("/some/repo"))
            self.assertEqual(cli.bin, Path(tmp) / "factory" / "bin")

    def test_agents_load_from_the_factory_dir(self):
        self.assertIn(agents.load(VENDOR_FACTORY, "builder")["access"], ("read", "write"))

    def test_header_names_job_folder_main_checkout_and_home(self):
        line = prompts.header(Path("/r"), Path("/h/factory"), JOB, "main")
        self.assertIn("Job folder: /h/factory/jobs/001-x/.", line)
        self.assertIn("Main checkout: /r.", line)
        self.assertIn("Factory home: /h.", line)

    def test_learner_prompt_uses_the_factory_dir(self):
        self.assertTrue(prompts.learner(Path("/h/factory"), "t", "TAG").startswith("Job folder: /h/factory/jobs/learning/t/."))


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run it to make sure it fails**

Run: `cd tests && python3 -m unittest test_orchestrator_home -v`
Expected: FAIL. `JobCli()` takes 2 positional arguments, and `header` has the old signature.

- [ ] **Step 3: `jobcli.py`**

```python
class JobCli:
    def __init__(self, repo, factory):
        self.repo = Path(repo)
        self.factory = Path(factory)
        self.bin = self.factory / "bin"
```

and in `state` / `config`:

```python
    def state(self, job_id):
        return json.loads((self.factory / "jobs" / job_id / "job.json").read_text())

    def config(self):
        return json.loads((self.factory / "config.json").read_text())
```

- [ ] **Step 4: `agents.py`**

```python
def load(factory, role):
    """{"access": "read" | "write", "body": prompt text}; ValueError for a malformed file."""
    path = Path(factory) / "agents" / f"{role}.md"
```

(the rest unchanged; also change the module docstring's
`factory/agents/<role>.md` to `<factory>/agents/<role>.md`).

- [ ] **Step 5: `prompts.py`**

```python
def header(repo, factory, job, base, worktree=True):
    where = (f"Worktree: {job['worktree']}." if worktree
             else "Worktree: none, it doesn't exist yet. Work in the main checkout.")
    line = (f"Job: {job['id']}. Job folder: {factory}/jobs/{job['id']}/. Main checkout: {repo}. "
            f"Factory home: {Path(factory).parent}. "
            f"{where} Branch: {job['branch']}. Base: origin/{base}. Issue: #{job['issue']}.")
```

```python
def learner(factory, tag_dir, tag):
    return f"Job folder: {factory}/jobs/learning/{tag_dir}/. {tag}"
```

Add `from pathlib import Path` at the top of `prompts.py`.

- [ ] **Step 6: `pipeline.py` and `loop.py`**

`pipeline.py`:
- Next to `self.repo = cli.repo` (line 62), add `self.factory = cli.factory`.
- Line 74 becomes `return self.factory / "jobs" / job_id`.
- Line 77 becomes `return prompts.header(self.repo, self.factory, job, self.base, worktree)`.
- Line 438 becomes `folder = self.factory / "jobs" / "learning" / tag_dir`.
- Line 439: `prompts.learner(self.repo, tag_dir, tag)` → `prompts.learner(self.factory, tag_dir, tag)`.
- Keep the `LEARN:` regex on line 434. `bin/job` still prints the relative `factory/jobs/learning/...`.

`loop.py`: where the loop stores `self.repo` from the CLI, also store
`self.factory = cli.factory`. Then:
- Line 55 and line 162: `agents.load(self.repo, ...)` → `agents.load(self.factory, ...)`.
- Line 61: add `"factory": self.factory,` to the `run` dict, right after `"repo": self.repo,`.
- Line 114: `return self.factory / "jobs" / "limited.json"`.

- [ ] **Step 7: `bin/orchestrate`, `bin/gate`, `bin/stop-hook`**

`bin/orchestrate`, replace lines 32-33:

```python
HOME = Path(__file__).resolve().parents[2]
FACTORY = HOME / "factory"
sys.path.insert(0, str(FACTORY / "lib"))
```

After the other `lib` imports, add `import layout` and `REPO = layout.repo_of(HOME)`.
Then:
- Line 73 becomes `until = json.loads((FACTORY / "jobs" / "limited.json").read_text())["until"]`.
- Lines 80 and 126: `JobCli(REPO)` → `JobCli(REPO, FACTORY)`.

`bin/gate`, replace lines 26-27 and 32:

```python
HOME = Path(__file__).resolve().parents[2]
FACTORY = HOME / "factory"
sys.path.insert(0, str(FACTORY / "lib"))
```

After the `lib` imports, add `import layout` and `REPO = layout.repo_of(HOME)`.
Delete the old `FACTORY = REPO / "factory"` line.

`bin/stop-hook`: the plugin hook passes the session's tree, because an
interactive session in a linked worktree must check that tree, not the main
checkout. Replace lines 29-30:

```python
HOME = Path(__file__).resolve().parents[2]
CHECKS = HOME / "factory" / "checks.sh"
sys.path.insert(0, str(HOME / "factory" / "lib"))
import layout  # noqa: E402


def repo_from(argv):
    """--repo <dir> (the plugin's Stop hook passes the session's tree), else this install's repo."""
    if len(argv) >= 2 and argv[0] == "--repo":
        return Path(argv[1]).resolve()
    return layout.repo_of(HOME)


REPO = repo_from(sys.argv[1:])
```

Check that `sys` is imported before this block, and move `import sys` up if
it isn't.

- [ ] **Step 8: Update the existing callers in tests**

Run `grep -n "JobCli(\|prompts.header(\|prompts.learner(\|agents.load(" tests/*.py`.
For each hit:
- `JobCli(x)` → `JobCli(x, Path(x) / "factory")`
- `prompts.header(repo, job, ...)` → `prompts.header(repo, Path(repo) / "factory", job, ...)`
- `prompts.learner(repo, ...)` → `prompts.learner(Path(repo) / "factory", ...)`
- `agents.load(repo, role)` → `agents.load(Path(repo) / "factory", role)`

Add `from pathlib import Path` where a file lacks it. Header assertions that
compare whole strings now need the `Factory home: <repo>.` sentence
(legacy: HOME is the repo). Update those expected strings, and don't loosen
them to `assertIn`.

- [ ] **Step 9: Add a stop-hook `--repo` test**

Append to `tests/test_stop_hook.py`. Copy the existing test's way of running
the hook with failing checks, then:

```python
    def test_repo_argument_checks_that_tree(self):
        other = self.tmp / "other"
        subprocess.run(["git", "clone", "-q", str(self.p.root), str(other)], check=True)
        (other / "new.txt").write_text("x\n")
        self.p.set_checks_result(0)
        res = self.p.run("stop-hook", "--repo", str(other), stdin="{}")
        self.assertEqual(res.returncode, 0)
        self.assertEqual(self.p.checks_runs(), 0)  # main checkout's checks-runs untouched: it ran in `other`
```

If the test class names its temp dir or project differently, use those
names. The point is that `--repo` makes the hook run in `other`, so the
counter in the main checkout's `.git` stays at 0.

- [ ] **Step 10: Run the tests**

Run: `cd tests && python3 -m unittest test_orchestrator_home test_orchestrator_helpers test_pipeline test_loop test_stop_hook test_gate_env test_gate_plan_paths test_orchestrate_dry_run -v`
Expected: OK

- [ ] **Step 11: Commit**

```bash
git add plugin/vendor/factory/factory/bin/gate plugin/vendor/factory/factory/bin/stop-hook \
  plugin/vendor/factory/factory/bin/orchestrate plugin/vendor/factory/factory/lib/orchestrator
git commit -m "feat: orchestrator, gate and stop hook take the factory dir from layout"
git add tests/test_orchestrator_home.py tests/test_orchestrator_helpers.py tests/test_pipeline.py tests/test_loop.py tests/test_stop_hook.py
git commit -m "test: orchestrator and stop hook with an explicit factory dir"
scripts/known-hashes && git add plugin/vendor/known-hashes.json && git commit -m "chore: refresh known hashes"
scripts/check --fast
```

---

### Task 4: claude runtime writes absolute HOME rules

**Files:**
- Modify: `plugin/vendor/factory/factory/lib/runtimes/claude.py:43-57`
- Test: `tests/test_runtime_claude.py`

- [ ] **Step 1: Write the failing tests** (append to the class that tests `settings`)

```python
    def test_relative_factory_rules_become_absolute_home_rules(self):
        from runtimes import claude
        with tempfile.TemporaryDirectory() as tmp:
            factory = Path(tmp).resolve() / "home" / "factory"
            factory.mkdir(parents=True)
            shutil.copy(VENDOR_SETTINGS, factory / "runner-settings.json")
            data = claude.settings(factory, "builder")
            home = factory.parent
            deny, allow = data["permissions"]["deny"], data["permissions"]["allow"]
            self.assertIn(f"Edit(/{home}/factory/bin/**)", deny)
            self.assertIn(f"Write(/{home}/factory/checks.sh)", deny)
            self.assertIn(f"Bash({home}/factory/bin/job *)", allow)
            self.assertIn(f"Bash(bash {home}/factory/checks.sh)", allow)
            self.assertFalse([r for r in deny + allow if "./factory/" in r or "(factory/" in r])
            hook = data["hooks"]["Stop"][-1]["hooks"][0]["command"]
            self.assertEqual(hook, f'"{factory}/bin/gate" --hook')
```

Define `VENDOR_SETTINGS` at module level as
`Path(__file__).resolve().parents[1] / "plugin/vendor/factory/factory/runner-settings.json"`,
and import `shutil`, `tempfile` and `Path` if the file doesn't already. Then
update the file's existing `settings(...)` and `build(...)` callers: they
pass a repo today. Pass `repo / "factory"` to `settings`, and add
`"factory": repo / "factory"` to the `run` dicts given to `build`.

- [ ] **Step 2: Run it to make sure it fails**

Run: `cd tests && python3 -m unittest test_runtime_claude -v`
Expected: FAIL. `settings` reads `factory/factory/runner-settings.json`, and the rules are still relative.

- [ ] **Step 3: Implement**

Replace `settings` and the `build` line that calls it:

```python
def absolute_rules(data, factory):
    """runner-settings names the factory's files relative to the repo (`Bash(factory/bin/job *)`,
    `Edit(./factory/bin/**)`). They live in HOME, so each agent gets them as absolute rules; `//` starts
    an absolute path in a Claude Code permission rule."""
    home = Path(factory).parent

    def fix(rule):
        return (rule.replace("(./factory/", f"(/{home}/factory/")
                    .replace("Bash(bash factory/", f"Bash(bash {home}/factory/")
                    .replace("Bash(factory/", f"Bash({home}/factory/"))

    perms = dict(data.get("permissions") or {})
    for key in ("allow", "deny", "ask"):
        if key in perms:
            perms[key] = [fix(r) for r in perms[key]]
    return {**data, "permissions": perms}


def settings(factory, role, dirs=()):
    """runner-settings.json for every agent, with the factory's rules made absolute and `dirs` writable by
    its sandboxed commands; the builder also gets the gate's Stop hook, which sends it back to work while
    checks.sh fails."""
    factory = Path(factory)
    data = json.loads((factory / "runner-settings.json").read_text())
    data = sandbox_writes(absolute_rules(data, factory), dirs)
    if role != "builder":
        return data
    hook = {"type": "command", "command": f'"{factory}/bin/gate" --hook'}
    hooks = dict(data.get("hooks") or {})
    hooks["Stop"] = [*hooks.get("Stop", []), {"hooks": [hook]}]
    return {**data, "hooks": hooks}
```

In `build`:

```python
    path.write_text(json.dumps(settings(run["factory"], run["role"], writable_dirs(run)), indent=2) + "\n")
```

Make sure `from pathlib import Path` is imported in `claude.py`.

- [ ] **Step 4: Check the other runtimes**

Run `grep -n '"repo"\]' plugin/vendor/factory/factory/lib/runtimes/*.py`.
Only `writable_dirs` in `__init__.py` should use `run["repo"]` (for
`.git`), and that stays. If another adapter reads `run["repo"] / "factory"`,
change it to `run["factory"]` and add the same `"factory"` key to its tests'
`run` dicts.

- [ ] **Step 5: Run the runtime tests**

Run: `cd tests && python3 -m unittest test_runtime_claude test_runtime_codex test_runtime_opencode test_runtime_copilot test_runtime_cursor test_loop -v`
Expected: OK

- [ ] **Step 6: Commit**

```bash
git add plugin/vendor/factory/factory/lib/runtimes
git commit -m "feat: claude agents get absolute rules for the factory's files"
git add tests/test_runtime_claude.py
git commit -m "test: absolute factory rules in agent settings"
scripts/known-hashes && git add plugin/vendor/known-hashes.json && git commit -m "chore: refresh known hashes"
scripts/check --fast
```

---

### Task 5: session learnings take `Where(repo, factory)`

**Files:**
- Modify: `plugin/vendor/factory/factory/lib/session_learnings.py:120-283`
- Modify: `plugin/vendor/factory/factory/bin/job:924` (and every other `session_learnings.*(REPO...)` call in it)
- Test: `tests/test_session_learnings.py`

- [ ] **Step 1: Write the failing test** (append)

```python
    def test_state_lives_in_the_factory_dir_and_accept_edits_the_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, factory = Path(tmp) / "repo", Path(tmp) / "home" / "factory"
            repo.mkdir()
            factory.mkdir(parents=True)
            where = session_learnings.Where(repo, factory)
            session_learnings.propose(where, "s1", ["Run scripts/check before saying work is done."])
            self.assertTrue((factory / "jobs" / "session-learnings" / "pending.md").is_file())
            self.assertFalse((repo / "factory").exists())
            session_learnings.accept(where, [1])
            self.assertIn("scripts/check", (repo / "AGENTS.md").read_text())
```

Match `accept`'s real argument shape. Read its signature, and if it takes a
string like `"1"`, pass that.

- [ ] **Step 2: Run it to make sure it fails**

Run: `cd tests && python3 -m unittest test_session_learnings -v`
Expected: FAIL with `AttributeError: module 'session_learnings' has no attribute 'Where'`

- [ ] **Step 3: Implement**

At the top of `session_learnings.py`:

```python
from collections import namedtuple

# repo: where AGENTS.md is; factory: the install's factory/ folder, which holds jobs/session-learnings.
Where = namedtuple("Where", "repo factory")
```

Replace `state_dir`:

```python
def state_dir(where):
    """The folder holding the state files. A symlink on the way to it or inside it is refused: writes would
    land somewhere else."""
    factory = Path(where.factory)
    folder = factory / "jobs" / "session-learnings"
    for path in (factory, factory / "jobs", folder, *folder.rglob("*")):
        if path.is_symlink():
            raise LearningsError(f"{path} is a symlink; refusing to read or write session learnings through it")
    return folder
```

Rename the first parameter `top` to `where` in `locked`, `read_pending`,
`write_pending`, `session_keys`, `fresh`, `propose`, `listing`, `accept` and
`reject`, without changing their bodies except as follows. Inside `accept`,
the AGENTS.md lookup `agent_file(top)` becomes `agent_file(where.repo)`.
Every `state_dir(top)` becomes `state_dir(where)`. Update the module
docstring's "gitignored factory/jobs/session-learnings/" to "the install's
factory/jobs/session-learnings/".

In `bin/job`, replace each `session_learnings.<fn>(REPO` with
`session_learnings.<fn>(session_learnings.Where(REPO, FACTORY)`.

In the existing tests in `tests/test_session_learnings.py`, replace each
call's `top`/`repo` first argument with `session_learnings.Where(<that path>, <that path> / "factory")`.
The legacy shape is the same paths as before.

- [ ] **Step 4: Run the tests**

Run: `cd tests && python3 -m unittest test_session_learnings test_learning -v`
Expected: OK

- [ ] **Step 5: Commit**

```bash
git add plugin/vendor/factory/factory/lib/session_learnings.py plugin/vendor/factory/factory/bin/job
git commit -m "feat: session learnings keep state in the install, edit AGENTS.md in the repo"
git add tests/test_session_learnings.py
git commit -m "test: session learnings with separate repo and factory dirs"
scripts/known-hashes && git add plugin/vendor/known-hashes.json && git commit -m "chore: refresh known hashes"
scripts/check --fast
```

The plugin's `hooks/factory-learn.py` calls `propose(top, ...)` and breaks
here. It is fixed in Task 12. Until then, `tests/test_factory_learn*.py` (if
any) may fail. Run `cd tests && python3 -m unittest discover -p 'test_*learn*'`,
and if it fails, do Task 12 Step 4 now and commit it plugin-side before moving on.

---

### Task 6: doctor knows both layouts

**Files:**
- Modify: `plugin/vendor/factory/factory/bin/doctor:22-24` and the checks at `:31-33`, `:240-276`
- Test: `tests/test_doctor.py` (new cases)

- [ ] **Step 1: Write the failing tests**

Add a test class that builds a HOME install. Use `InstalledProject(tmp, home=True)`,
which Task 8 adds. Until then, build it in the test: create `tmp/home`, move
`p.root / "factory"` there, write `repo.json`, and remove `factory` from the
repo index. The `_to_home(p)` helper below does exactly that, and Task 8
deletes it in favour of `home=True`.

```python
def _to_home(p, tmp):
    home = Path(tmp) / "home"
    home.mkdir()
    shutil.move(str(p.root / "factory"), str(home / "factory"))
    (home / "repo.json").write_text(json.dumps({"repo": str(p.root)}))
    return home


class DoctorHomeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.p = InstalledProject(self.tmp)
        self.home = _to_home(self.p, self.tmp)

    def doctor(self, *args):
        return subprocess.run([sys.executable, str(self.home / "factory/bin/doctor"), "--fast", *args],
                              capture_output=True, text=True, cwd=self.p.root, env=self.p.env())

    def test_home_install_needs_no_skill_gitignore_or_settings_hook(self):
        out = self.doctor().stdout
        for needle in (".claude/skills/factory/SKILL.md missing", "factory/jobs/", "no Stop hook in .claude/settings.json"):
            self.assertNotIn(needle, out)

    def test_ci_workflow_drift_from_checks_sh_is_a_warning(self):
        (self.home / "factory/checks.sh").write_text("#!/usr/bin/env bash\nset -e\npython3 -m unittest\n")
        wf = self.p.root / ".github/workflows/factory-checks.yml"
        wf.parent.mkdir(parents=True)
        wf.write_text("jobs:\n  checks:\n    steps:\n      - run: npm test\n")
        self.assertIn("WARN", self.doctor().stdout)
        self.assertIn("factory-checks.yml doesn't run: python3 -m unittest", self.doctor().stdout)

    def test_legacy_copy_left_in_the_repo_is_a_warning(self):
        (self.p.root / "factory/bin").mkdir(parents=True)
        (self.p.root / "factory/bin/job").write_text("")
        self.assertIn("an old factory/ is still in the repo; run /factory-update to finish the move", self.doctor().stdout)

    def test_other_homes_whose_repo_is_gone_are_listed(self):
        orphan = self.tmp / "gone-1234abcd"
        orphan.mkdir()
        (orphan / "repo.json").write_text(json.dumps({"repo": str(self.tmp / "gone")}))
        self.assertIn(f"{orphan}: its repo {self.tmp / 'gone'} no longer exists", self.doctor().stdout)
```

Import `json`, `shutil`, `subprocess`, `sys`, `tempfile` and `Path` as needed.

- [ ] **Step 2: Run them to make sure they fail**

Run: `cd tests && python3 -m unittest test_doctor.DoctorHomeTest -v`
Expected: FAIL. Doctor reports the missing skill and Stop hook, and has no drift, legacy or orphan checks.

- [ ] **Step 3: Implement in `bin/doctor`**

Replace lines 22-23:

```python
HOME = Path(__file__).resolve().parents[2]
FACTORY = HOME / "factory"
sys.path.insert(0, str(FACTORY / "lib"))
import layout  # noqa: E402

REPO = layout.repo_of(HOME)
IS_HOME = layout.is_home(HOME)
```

Replace every `REPO / "factory"` in doctor with `FACTORY`. Where doctor
reads an install file by its `factory/...` relative path (`EXECUTABLES`,
`rel = f"factory/agents/{name}.md"`), resolve it against `HOME`, not `REPO`
(`path = HOME / rel`). In the legacy layout HOME is the repo, so nothing
changes there.

Guard the three repo-install checks so they run only for legacy installs:
the `.claude/skills/factory/SKILL.md` check (line 240), the `git check-ignore`
loop over `factory/jobs/` and `.worktrees/` (line 255), and the
`.claude/settings.json` Stop-hook check (lines 268-276). Wrap each in
`if not IS_HOME:`, or return `[]` early from its function when `IS_HOME`.

Add three checks and register them with the other `--fast` checks. Follow
how existing check functions return lists of `fail(...)`/`warn(...)` and
how they're listed in the main sequence:

```python
def check_legacy_copy():
    if IS_HOME and (REPO / "factory" / "bin" / "job").exists():
        return [warn("an old factory/ is still in the repo; run /factory-update to finish the move")]
    return []


def check_ci_drift():
    """Each command line in checks.sh must appear in factory-checks.yml, which CI runs instead of checks.sh."""
    workflow = REPO / ".github" / "workflows" / "factory-checks.yml"
    if not IS_HOME or not workflow.is_file() or not (FACTORY / "checks.sh").is_file():
        return []
    text = workflow.read_text(encoding="utf-8", errors="replace")
    commands = [line.strip() for line in (FACTORY / "checks.sh").read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.lstrip().startswith(("#", "set ")) and not line.startswith("#!")]
    missing = [c for c in commands if c not in text]
    return [warn(f"factory-checks.yml doesn't run: {c}") for c in missing]


def check_orphan_homes():
    if not IS_HOME:
        return []
    problems = []
    for other in sorted(HOME.parent.iterdir()):
        if other == HOME or not (other / "repo.json").is_file():
            continue
        try:
            repo = Path(json.loads((other / "repo.json").read_text(encoding="utf-8"))["repo"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if not (repo / ".git").exists():
            problems.append(warn(f"{other}: its repo {repo} no longer exists; delete the folder or reinstall there"))
    return problems
```

- [ ] **Step 4: Run all doctor tests**

Run: `cd tests && python3 -m unittest test_doctor -v`
Expected: OK, for both the old legacy cases and the new HOME cases.

- [ ] **Step 5: Commit**

```bash
git add plugin/vendor/factory/factory/bin/doctor
git commit -m "feat: doctor checks a home install, CI drift and orphaned homes"
git add tests/test_doctor.py
git commit -m "test: doctor on a home install"
scripts/known-hashes && git add plugin/vendor/known-hashes.json && git commit -m "chore: refresh known hashes"
scripts/check --fast
```

---

### Task 7: runner uses HOME, splits `factory-state`, and gains `publish-state`

**Files:**
- Modify: `plugin/vendor/factory/factory/bin/runner:42-54` (paths), `:420-511` (state), `:513-546` (`cmd_tick`), `:621-670` (units), `:781-831` (`WORKFLOW`), `:120-135` (dispatcher), usage docstring
- Test: `tests/test_runner_state_split.py`; update `tests/test_runner_ci.py`

**Branch layout after this task:** the `factory-state` tree is HOME's
`factory/` folder, so it holds `bin/`, `lib/`, `agents/`, `config.json`,
`checks.sh` and so on, plus `jobs/...`. The old layout had job folders at
the root and no `bin/job`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_runner_state_split.py
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from installed_project import InstalledProject, clean_env, git, load_script


class StateSplitTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.p = InstalledProject(self.tmp)
        self.origin = self.tmp / "origin.git"
        git(self.tmp, "init", "-q", "--bare", "-b", "main", str(self.origin))
        git(self.p.root, "branch", "-M", "main")
        git(self.p.root, "remote", "add", "origin", str(self.origin))
        git(self.p.root, "push", "-q", "-u", "origin", "main")
        env = mock.patch.dict(os.environ, clean_env(), clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.runner = load_script(f"runner_split_{id(self)}", self.p.root / "factory/bin/runner")
        self.url = str(self.origin)

    def tree(self):
        return set(git(self.origin, "ls-tree", "-r", "--name-only", "factory-state").split())

    def test_publish_writes_code_and_config_and_keeps_jobs(self):
        self.runner.JOBS.mkdir(parents=True, exist_ok=True)
        (self.runner.JOBS / "001-a").mkdir()
        (self.runner.JOBS / "001-a" / "job.json").write_text("{}")
        self.assertTrue(self.runner.save_state(self.url))
        self.assertTrue(self.runner.publish_state(self.url))
        names = self.tree()
        self.assertIn("bin/job", names)
        self.assertIn("config.json", names)
        self.assertIn("jobs/001-a/job.json", names)

    def test_tick_save_keeps_published_code(self):
        self.assertTrue(self.runner.publish_state(self.url))
        (self.runner.FACTORY / "config.json").write_text('{"changed": true}')
        self.runner.JOBS.mkdir(parents=True, exist_ok=True)
        (self.runner.JOBS / "x.txt").write_text("x")
        self.assertTrue(self.runner.save_state(self.url))
        published = git(self.origin, "show", "factory-state:config.json")
        self.assertNotIn('"changed"', published)
        self.assertIn("jobs/x.txt", self.tree())

    def push_legacy_branch(self):
        """factory-state as an old runner left it: job files at the root, no bin/job."""
        work = self.tmp / "legacy"
        git(self.tmp, "init", "-q", str(work))
        (work / "old.txt").write_text("old")
        git(work, "add", "old.txt")
        git(work, "-c", "user.email=t@e", "-c", "user.name=t", "commit", "-qm", "old")
        git(work, "push", "-q", self.url, "HEAD:refs/heads/factory-state")

    def test_old_layout_branch_is_read_as_jobs_and_moved_on_publish(self):
        self.push_legacy_branch()
        self.assertTrue(self.runner.restore_state(self.url))
        self.assertEqual((self.runner.JOBS / "old.txt").read_text(), "old")
        self.assertTrue(self.runner.publish_state(self.url))
        self.assertIn("jobs/old.txt", self.tree())
        self.assertNotIn("old.txt", self.tree())

    def test_restore_brings_back_jobs_only(self):
        self.runner.JOBS.mkdir(parents=True, exist_ok=True)
        (self.runner.JOBS / "a.txt").write_text("a")
        self.assertTrue(self.runner.publish_state(self.url))
        (self.runner.JOBS / "a.txt").unlink()
        self.assertTrue(self.runner.restore_state(self.url))
        self.assertEqual((self.runner.JOBS / "a.txt").read_text(), "a")
        self.assertFalse((self.runner.JOBS / "bin").exists())


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run it to make sure it fails**

Run: `cd tests && python3 -m unittest test_runner_state_split -v`
Expected: FAIL. `publish_state` doesn't exist, and saves write jobs at the root.

- [ ] **Step 3: Paths**

Replace runner lines 42-44:

```python
HOME = Path(__file__).resolve().parents[2]
FACTORY = HOME / "factory"
sys.path.insert(0, str(FACTORY / "lib"))
import layout  # noqa: E402

REPO = layout.repo_of(HOME)
```

In `save_state`, change the symlink guard to compare against HOME:
`if JOBS.resolve() != HOME.resolve() / "factory" / "jobs":`.

Launchd plist (`plist_bytes`) and systemd units (`systemd_units`): their
`ProgramArguments`/`ExecStart` already use `FACTORY / "bin" / "runner"`, and
`WorkingDirectory` uses `REPO`, so they now point at HOME's runner with the
repo as cwd. Confirm by reading them, and change nothing else.

- [ ] **Step 4: Split save and restore, add `publish_state`**

Add below `state_files`:

```python
JOBS_PREFIX = "jobs/"


def code_files():
    """HOME's factory/ paths to publish: everything but jobs/, __pycache__ and lock files."""
    return [p.relative_to(FACTORY).as_posix() for p in sorted(FACTORY.rglob("*"))
            if p.is_file() and not p.is_symlink() and not p.name.endswith(".lock")
            and "__pycache__" not in p.parts and p.relative_to(FACTORY).parts[0] != "jobs"]


def branch_files(g, ref):
    """{path: bytes} of a fetched factory-state commit."""
    names = g("ls-tree", "-r", "-z", "--name-only", ref).stdout.decode("utf-8", "surrogateescape").split("\0")
    return {n: g("cat-file", "blob", f"{ref}:{n}").stdout for n in names if n}


def is_legacy(files):
    """An old branch: job folders at the root, no bin/job."""
    return bool(files) and "bin/job" not in files


def push_state(url, build):
    """Commit build(parent files) on top of origin's factory-state and push it; one retry after a rejection."""
    try:
        with state_repo(url) as g:
            for attempt in range(2):
                parent = fetch_state(g, url)
                contents = build(branch_files(g, parent) if parent else {})
                ref = f"refs/factory/save-{attempt}"
                g("fast-import", "--quiet", stdin=state_stream(ref, contents, parent))
                if g("push", "-q", url, f"{ref}:refs/heads/{STATE_BRANCH}", check=False).returncode == 0:
                    return True
    except RuntimeError as exc:
        log(f"error: saving {STATE_BRANCH}: {exc}")
    return False


def local_jobs():
    contents = {}
    for rel in state_files():
        data = read_state_file(rel)
        if data is not None:
            contents[JOBS_PREFIX + rel] = data
    return contents
```

Replace `save_state` with:

```python
def save_state(url):
    """A tick's save: this run's jobs/, and the code and config the branch already has (never this run's
    copy, so code published while the tick ran survives)."""
    if JOBS.resolve() != HOME.resolve() / "factory" / "jobs":
        log(f"error: factory/jobs is a symlink; not saving {STATE_BRANCH}")
        return False
    jobs = local_jobs()

    def build(parent):
        code = {} if is_legacy(parent) else {k: v for k, v in parent.items() if not k.startswith(JOBS_PREFIX)}
        return {**code, **jobs}
    return push_state(url, build)


def publish_state(url):
    """Install, update and `runner workflow`: this HOME's code and config, and the branch's jobs/ (moved
    under jobs/ when the branch has the old layout)."""
    code = {}
    for rel in code_files():
        data = (FACTORY / rel).read_bytes()
        if len(data) <= STATE_MAX_BYTES:
            code[rel] = data

    def build(parent):
        if is_legacy(parent):
            jobs = {JOBS_PREFIX + k: v for k, v in parent.items()}
        else:
            jobs = {k: v for k, v in parent.items() if k.startswith(JOBS_PREFIX)}
        return {**jobs, **code}
    return push_state(url, build)
```

Replace `restore_state`'s body after fetching:

```python
def restore_state(url):
    """Copy origin's factory-state jobs/ into factory/jobs (all of it, for an old-layout branch). True when
    restored or when there's nothing to restore."""
    try:
        with state_repo(url) as g:
            parent = fetch_state(g, url)
            if not parent:
                return True
            legacy = is_legacy(branch_files(g, parent))
            path = [] if legacy else ["jobs"]
            archive = g("archive", "--format=tar", f"refs/heads/{STATE_BRANCH}", *path).stdout
    except RuntimeError as exc:
        log(f"error: restoring {STATE_BRANCH}: {exc}")
        return False
    if legacy:
        extract_state(archive, JOBS)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            extract_state(archive, Path(tmp))
            if (Path(tmp) / "jobs").is_dir():
                shutil.copytree(Path(tmp) / "jobs", JOBS, dirs_exist_ok=True)
    return True
```

The `ls-tree` + `cat-file` per blob in `branch_files` is fine at this size
(`STATE_MAX_BYTES` caps each file, and the job count is small). Don't
optimise it.

- [ ] **Step 5: `publish-state` command and the workflow bootstrap**

Usage docstring, add:

```
  runner publish-state         write this install's code and config to origin's factory-state (Actions mode)
```

Dispatcher, next to `tick --ci`:

```python
        if argv == ["publish-state"]:
            url = origin_url()
            if not url:
                die(f"no origin remote; {STATE_BRANCH} can't be published")
            return 0 if publish_state(url) else 1
```

`cmd_workflow`: after rendering the workflow text, publish the state so the
first Actions run finds the code:

```python
    url = origin_url()
    if not url or not publish_state(url):
        die(f"couldn't publish this install to {STATE_BRANCH}; the workflow would find no factory")
```

Put this before `sys.stdout.write(...)`, so a failed publish prints no workflow.

`WORKFLOW`: replace the `Factory tick` step and the artifact path:

```yaml
      - name: Factory home from factory-state
        run: |
          home="$RUNNER_TEMP/factory-home"
          mkdir -p "$home/factory"
          git fetch -q origin factory-state
          git archive FETCH_HEAD | tar -x -C "$home/factory"
          python3 -c 'import json, os, sys; json.dump({{"repo": os.environ["GITHUB_WORKSPACE"]}}, open(sys.argv[1], "w"))' "$home/repo.json"
      - name: Factory tick
        run: python3 "$RUNNER_TEMP/factory-home/factory/bin/runner" tick --ci
        env:
{credential_line}          GH_TOKEN: ${{{{ secrets.FACTORY_GH_TOKEN }}}}
      - name: Keep job state that couldn't be pushed
        if: failure()
        uses: actions/upload-artifact@v4
        with:
          name: factory-jobs-${{{{ github.run_id }}}}
          path: ${{{{ runner.temp }}}}/factory-home/factory/jobs
```

The doubled braces are because `WORKFLOW` is a `str.format` template; keep
the existing ones as they are.

- [ ] **Step 6: Update `tests/test_runner_ci.py`**

- `test_renders_schedule_permissions_steps_and_timeout`: replace the needle
  `"factory/bin/runner tick --ci"` with
  `'"$RUNNER_TEMP/factory-home/factory/bin/runner" tick --ci'` and add
  `"git archive FETCH_HEAD"`. `cmd_workflow` now publishes, so call
  `self.p.root`'s origin setup first. `CiCase.setUp` already pushes to a bare
  origin, so publishing works.
- Save and restore tests that list the branch's tree expect paths at the
  root. Prefix the expected job paths with `jobs/`. For each failing test,
  read its assertion and change only the expected paths.

- [ ] **Step 7: Run the runner tests**

Run: `cd tests && python3 -m unittest test_runner_state_split test_runner_ci test_runner test_runner_linux -v`
Expected: OK

- [ ] **Step 8: Commit**

```bash
git add plugin/vendor/factory/factory/bin/runner
git commit -m "feat: runner keeps code and config on factory-state and adds publish-state"
git add tests/test_runner_state_split.py tests/test_runner_ci.py
git commit -m "test: factory-state split between code and jobs"
scripts/known-hashes && git add plugin/vendor/known-hashes.json && git commit -m "chore: refresh known hashes"
scripts/check --fast
```

---

### Task 8: the test harness installs into HOME by default

**Files:**
- Modify: `tests/installed_project.py`, `tests/factory_project.py`
- Modify: every test hit by the sweep below
- Delete: the `_to_home` helper in `tests/test_doctor.py`
- Test: `tests/test_untouched_repo.py`

- [ ] **Step 1: `InstalledProject` installs into `tmp/home`**

In `_paths` add `self.home = tmp / "home"` and `self.factory = self.home / "factory"`.
In `_build`:
- Copy `COPIED` files whose path starts with `factory/` into `self.home`, not `self.root`. Drop `.claude/skills/factory/SKILL.md` from `COPIED`, since Task 9 deletes it from the vendor.
- Run `factory-manifest` on `self.home`.
- Write `checks.sh` into `self.factory`.
- Stop writing `.gitignore` and `.claude/settings.json`.
- Keep `AGENTS.md` and `CLAUDE.md`.
- Write `self.home / "repo.json"`.

Because the template is copied to a new temp dir per test, rewrite
`repo.json` in `__init__` after the copy:

```python
    def __init__(self, tmp, commit=True, legacy=False):
        tmp = Path(tmp).resolve()
        self._paths(tmp)
        shutil.copytree(_template((commit, legacy)), tmp, symlinks=True, dirs_exist_ok=True)
        if not legacy:
            (self.home / "repo.json").write_text(json.dumps({"repo": str(self.root)}))
```

Keep a `legacy=True` mode that builds today's in-repo layout. That's the
`_build` branch that copies into `self.root` and writes `.gitignore` and
`settings.json` as before, and it's what the migration tests need. In legacy
mode set `self.home = self.root`. Key `_TEMPLATES` by `(commit, legacy)`.

Change helpers to use the install folder:

```python
    def set_checks_script(self, text):
        path = self.factory / "checks.sh"
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)

    def run(self, script, *args, stdin="", gh=True, env=None):
        return subprocess.run(
            [sys.executable, str(self.factory / "bin" / script), *args],
            input=stdin, capture_output=True, text=True, cwd=self.root,
            env={**self.env(gh), **(env or {})},
        )
```

Add `write_home(rel, text, executable=False)`, the same as `write` but
relative to `self.home`.

- [ ] **Step 2: `FactoryProject` defaults to HOME**

Change `def __init__(self, root, home=False)` to `home=True`. Tests that
need the old layout pass `home=False`.

- [ ] **Step 3: Write the untouched-repo test**

```python
# tests/test_untouched_repo.py
import tempfile
import unittest
from pathlib import Path

from installed_project import InstalledProject, git


class UntouchedRepoTest(unittest.TestCase):
    def test_a_home_install_puts_no_factory_files_in_the_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = InstalledProject(tmp)
            tracked = set(git(p.root, "ls-files").split())
            self.assertEqual(tracked, {"AGENTS.md", "CLAUDE.md"})
            self.assertFalse((p.root / "factory").exists())
            self.assertFalse((p.root / ".claude").exists())
            self.assertTrue((p.home / "factory" / "bin" / "job").is_file())


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 4: Sweep the tests**

Run the suite, then fix each failure by pointing install paths at HOME:

```bash
cd tests && python3 -m unittest discover -p 'test_*.py' 2>&1 | grep -E '^(FAIL|ERROR):' | sort -u
```

Mechanical rules, one file at a time:
- `self.p.root / "factory/...` and `p.root / "factory" / ...` → `self.p.factory / ...` (drop the leading `factory/`).
- `load_script(..., p.root / "factory/bin/<x>")` → `load_script(..., p.factory / "bin/<x>")`.
- `self.repo / "factory"` in `FactoryProject` tests → `p.factory`.
- `p.write("factory/<x>", ...)` → `p.write_home("factory/<x>", ...)`.
- A test about the old layout on purpose (`test_factory_update*.py`, `test_factory_uninstall*.py`, `test_install_skill_actions.py`, the `settings.json` stop-hook checks in `test_doctor.py`) builds with `legacy=True` / `home=False` instead of being rewritten. Task 14 revisits the update tests.
- In `test_doctor.py`, replace `_to_home(self.p, self.tmp)` with `InstalledProject(self.tmp)` and `self.home = self.p.home`, and delete `_to_home`.

Don't change any assertion's meaning. If a test fails for a reason that
isn't a path, stop and look: it's a real regression from Tasks 1-7. Fix the
vendored code in its own commit.

- [ ] **Step 5: Run everything**

Run: `cd tests && python3 -m unittest discover -p 'test_*.py'`
Expected: OK (same count as before plus the new tests)

- [ ] **Step 6: Commit**

```bash
git add tests
git commit -m "test: install test projects into a home outside the repo"
scripts/check --fast
```

---

### Task 9: agent prompts, config, INSTALL.md, and the `/factory` skill leave the repo

**Files:**
- Modify: `plugin/vendor/factory/factory/agents/*.md`, `plugin/vendor/factory/factory/config.json:83-86`, `plugin/vendor/factory/INSTALL.md`
- Delete: `plugin/vendor/factory/.claude/skills/factory/SKILL.md`
- Test: `tests/test_home_wording.py`; update wording tests that name the old paths

- [ ] **Step 1: Write the failing wording test**

```python
# tests/test_home_wording.py
import json
import re
import unittest
from pathlib import Path

VENDOR = Path(__file__).resolve().parents[1] / "plugin" / "vendor" / "factory"
AGENTS = sorted((VENDOR / "factory" / "agents").glob("*.md"))


class HomeWordingTest(unittest.TestCase):
    def test_no_agent_runs_factory_scripts_from_the_main_checkout(self):
        for path in AGENTS:
            text = path.read_text()
            self.assertNotIn("cd <main checkout> && factory/bin/", text, path.name)
            self.assertIsNone(re.search(r"(?<![\w>/])factory/bin/job ", text), path.name)

    def test_agents_name_factory_files_by_factory_home(self):
        builder = (VENDOR / "factory/agents/builder.md").read_text()
        self.assertIn("<factory home>/factory/bin/job push", builder)
        self.assertIn("<factory home>/factory/checks.sh", builder)

    def test_protected_paths_default_is_empty(self):
        self.assertEqual(json.loads((VENDOR / "factory/config.json").read_text())["protected_paths"], [])

    def test_factory_skill_is_not_vendored(self):
        self.assertFalse((VENDOR / ".claude/skills/factory/SKILL.md").exists())

    def test_install_md_copies_to_the_factory_home(self):
        text = (VENDOR / "INSTALL.md").read_text()
        self.assertIn("~/.superpowers-factory", text)
        self.assertNotIn(".claude/skills/factory/SKILL.md", text)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run it to make sure it fails**

Run: `cd tests && python3 -m unittest test_home_wording -v`
Expected: 5 failures

- [ ] **Step 3: Rewrite the agent prompts**

In every `factory/agents/*.md`:
- `cd <main checkout> && factory/bin/job <x>` → `<factory home>/factory/bin/job <x>`
- `factory/bin/job <x>` on its own → `<factory home>/factory/bin/job <x>`
- `` `factory/checks.sh` `` → `` `<factory home>/factory/checks.sh` ``
- `` `factory/config.json` `` → `` `<factory home>/factory/config.json` ``
- Leave the branch name `factory/<job-id>` alone. It's a git branch, not a path.

Find them with `grep -n "factory/" plugin/vendor/factory/factory/agents/*.md`.
Where a sentence explains that checks.sh or config.json are protected
because they're in the repo (for example builder.md around line 55, "the
gate fails the branch if you do"), rewrite it to: "they live in the factory
home, outside the repo, and your settings deny editing them". In the first
paragraph of each agent that runs scripts, add one sentence:
"`<factory home>` is the `Factory home:` folder in your prompt."

- [ ] **Step 4: Config, INSTALL.md, the vendored skill**

`factory/config.json` lines 83-86:

```json
  "protected_paths": [],
```

`INSTALL.md` step 1 (Copy): change the target to
`~/.superpowers-factory/<repo-basename>-<hash8>/`, and drop the skill file
and the `.gitignore` lines. Read the step, keep its structure, and replace
the copy loop's destination with `"$FACTORY_HOME/$f"`, where `FACTORY_HOME`
is printed by the plugin's `factory-home --create`. Also update the
dashboard command to `cd "$FACTORY_HOME/factory" && python3 -m http.server`.

`git rm plugin/vendor/factory/.claude/skills/factory/SKILL.md`. Task 11
moves its content into the plugin, reading it back from git history.

- [ ] **Step 5: Update wording tests that pinned old text**

Run `cd tests && python3 -m unittest discover -p 'test_*wording*.py'`. For
each failure, change the expected string to the new path wording. Don't
delete an assertion.

- [ ] **Step 6: Run the tests**

Run: `cd tests && python3 -m unittest discover -p 'test_*.py'`
Expected: OK, apart from `scripts/check` frontmatter's glob for the deleted
skill, which Task 17 fixes. If `test_check.py` fails on it, note it and move on.

- [ ] **Step 7: Commit**

```bash
git add -A plugin/vendor/factory
git commit -m "feat: agents run the factory from its home; protected_paths empty; skill leaves the vendor"
git add tests
git commit -m "test: agent and install wording for the factory home"
scripts/known-hashes && git add plugin/vendor/known-hashes.json && git commit -m "chore: refresh known hashes"
```

Record in the PR that agent prompts changed and whether `scripts/eval` was run.

---

### Task 10: reporting and the remaining relative paths

**Files:**
- Modify: `plugin/vendor/factory/factory/lib/reporting.py:84`, `plugin/vendor/factory/factory/dashboard.html` (only if it links `factory/jobs/`)
- Test: `tests/test_report.py`, `tests/test_dashboard.py`

- [ ] **Step 1: Check what `review_page` paths are relative to**

Run `grep -n "review_page\|factory/jobs" plugin/vendor/factory/factory/dashboard.html plugin/vendor/factory/factory/lib/reporting.py`.
The dashboard is served from `<HOME>/factory`, so a link to a job file must
be `jobs/<id>/review.html`. If `reporting.py:84` feeds the dashboard, change
`f"factory/jobs/{j['id']}/review.html"` to `f"jobs/{j['id']}/review.html"`,
and update the matching expectation in `tests/test_report.py`. If it feeds
only the text report, leave it.

- [ ] **Step 2: Grep for any leftover repo-relative factory path in code**

```bash
grep -rn 'REPO / "factory"\|repo / "factory"\|\.worktrees' plugin/vendor/factory/factory/bin plugin/vendor/factory/factory/lib
```

Expected: only `PLAN_PATH_EXCLUDED = ("factory/", ".worktrees/")` in
`bin/job`, kept on purpose for old-layout repos. Fix anything else the same
way as Tasks 2-7.

- [ ] **Step 3: Run the tests and commit**

Run: `cd tests && python3 -m unittest test_report test_dashboard test_review_page -v`
Expected: OK

```bash
git add plugin/vendor/factory tests/test_report.py
git commit -m "fix: dashboard links job files relative to the factory home"
scripts/known-hashes && git add plugin/vendor/known-hashes.json && git commit -m "chore: refresh known hashes"
scripts/check --fast
```

Skip the commit if Step 1 and Step 2 found nothing to change.

---

# Part B: plugin

### Task 11: `factory_home.py`, `factory-home`, and the `/factory` skill in the plugin

**Files:**
- Create: `plugin/tools/factory_home.py`, `plugin/tools/factory-home` (executable)
- Create: `plugin/skills/factory/SKILL.md`
- Modify: `scripts/check` (`check_external_binaries` list at lines 92-95: add the two new tools)
- Test: `tests/test_factory_home.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_factory_home.py
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"
sys.path.insert(0, str(PLUGIN / "tools"))
import factory_home  # noqa: E402

from installed_project import clean_env  # noqa: E402


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          env=clean_env()).stdout.strip()


class FactoryHomeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.root = self.tmp / "homes"
        self.repo = self.tmp / "My App"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        git(self.repo, "-c", "user.email=t@e", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "i")
        self.env = {**clean_env(), "FACTORY_HOME_ROOT": str(self.root)}

    def cli(self, *args, cwd=None):
        return subprocess.run([sys.executable, str(PLUGIN / "tools" / "factory-home"), *args],
                              cwd=cwd or self.repo, capture_output=True, text=True, env=self.env)

    def test_key_is_basename_and_path_hash(self):
        key = factory_home.key(self.repo)
        self.assertRegex(key, r"^My-App-[0-9a-f]{8}$")

    def test_two_clones_get_different_homes(self):
        other = self.tmp / "clone"
        git(self.tmp, "clone", "-q", str(self.repo), str(other))
        self.assertNotEqual(factory_home.key(self.repo), factory_home.key(other))

    def test_create_writes_repo_json(self):
        res = self.cli("--create")
        self.assertEqual(res.returncode, 0, res.stderr)
        home = Path(res.stdout.strip())
        self.assertEqual(home.parent, self.root)
        self.assertEqual(json.loads((home / "repo.json").read_text())["repo"], str(self.repo))

    def test_without_an_install_it_fails_and_path_still_prints(self):
        res = self.cli()
        self.assertEqual(res.returncode, 1)
        self.assertIn("run /factory-install", res.stderr)
        self.assertEqual(self.cli("--path").stdout.strip(), str(self.root / factory_home.key(self.repo)))

    def test_found_from_main_checkout_and_from_a_linked_worktree(self):
        home = Path(self.cli("--create").stdout.strip())
        (home / "factory" / "bin").mkdir(parents=True)
        (home / "factory" / "bin" / "job").write_text("")
        wt = home / "worktrees" / "001-x"
        git(self.repo, "worktree", "add", "-q", str(wt))
        self.assertEqual(self.cli().stdout.strip(), str(home))
        self.assertEqual(self.cli(cwd=wt).stdout.strip(), str(home))

    def test_outside_a_repo_it_fails(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        res = self.cli(cwd=plain)
        self.assertEqual(res.returncode, 1)
        self.assertIn("not inside a git repository", res.stderr)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run it to make sure it fails**

Run: `cd tests && python3 -m unittest test_factory_home -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'factory_home'`

- [ ] **Step 3: Write `factory_home.py`**

```python
# plugin/tools/factory_home.py
"""Where a project's factory home is: ~/.superpowers-factory/<repo-basename>-<hash8>/ (FACTORY_HOME_ROOT
overrides the root). The key is the main checkout's real path, so linked worktrees share their clone's home
and two clones get two homes."""

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]


class NotARepo(Exception):
    pass


def root():
    return Path(os.environ.get("FACTORY_HOME_ROOT") or Path.home() / ".superpowers-factory")


def main_checkout(start):
    """The main checkout of the clone `start` is in (from a linked worktree too)."""
    res = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                         cwd=start, capture_output=True, text=True)
    if res.returncode != 0:
        raise NotARepo(f"{start} is not inside a git repository")
    common = Path(res.stdout.strip())
    if common.name == ".git":
        return common.parent.resolve()
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=start, capture_output=True, text=True)
    return Path(top.stdout.strip()).resolve()


def key(top):
    top = Path(top).resolve()
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", top.name).strip("-") or "repo"
    return f"{name}-{hashlib.sha256(str(top).encode()).hexdigest()[:8]}"


def path_for(start):
    return root() / key(main_checkout(start))


def find(start):
    """The installed home for `start`'s repo, or None."""
    home = path_for(start)
    return home if (home / "factory" / "bin" / "job").is_file() else None


def plugin_version():
    try:
        return json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())["version"]
    except (OSError, ValueError, KeyError):
        return "unknown"


def create(start):
    top = main_checkout(start)
    home = root() / key(top)
    home.mkdir(parents=True, exist_ok=True)
    (home / "repo.json").write_text(json.dumps({"repo": str(top), "installed_from": plugin_version()}, indent=2) + "\n")
    return home
```

- [ ] **Step 4: Write `factory-home`**

```python
#!/usr/bin/env python3
"""Print this project's factory home.

Usage (inside the project or one of its worktrees):
  factory-home            the installed home; exit 1 when the factory isn't installed
  factory-home --path     where the home is or would be
  factory-home --create   create it and write repo.json, then print it
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import factory_home  # noqa: E402


def main(argv):
    try:
        if argv == ["--create"]:
            print(factory_home.create("."))
            return 0
        if argv == ["--path"]:
            print(factory_home.path_for("."))
            return 0
        if argv:
            print(__doc__.strip(), file=sys.stderr)
            return 2
        home = factory_home.find(".")
    except factory_home.NotARepo:
        print("factory-home: not inside a git repository", file=sys.stderr)
        return 1
    if home is None:
        print("factory-home: the factory isn't installed for this project; run /factory-install", file=sys.stderr)
        return 1
    print(home)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
```

`chmod +x plugin/tools/factory-home`. Add `"plugin/tools/factory_home.py", "plugin/tools/factory-home",`
to the tuple at `scripts/check` lines 92-95.

- [ ] **Step 5: Move the `/factory` skill into the plugin**

Create `plugin/skills/factory/SKILL.md` from the file Task 9 deleted:

```bash
gone=$(git log --diff-filter=D -1 --format=%H -- plugin/vendor/factory/.claude/skills/factory/SKILL.md)
mkdir -p plugin/skills/factory
git show "$gone^:plugin/vendor/factory/.claude/skills/factory/SKILL.md" > plugin/skills/factory/SKILL.md
```

Then make these changes:
- Frontmatter: keep `name: factory` and the description, but replace "It starts factory/bin/orchestrate" with "It starts the project's factory home's bin/orchestrate".
- A new first section:

  ```markdown
  ## Find the factory home

  The plugin's tools are two levels above this skill's base directory:

  ```bash
  HOME_DIR="$("<skill base>/../../tools/factory-home")" || exit 1
  F="$HOME_DIR/factory"
  ```

  If `factory-home` fails, show its message and stop: the factory isn't
  installed for this project (`/factory-install`).
  ```

- Everywhere else, `factory/bin/<x>` → `"$F/bin/<x>"`. In the file table,
  `<repo>/factory/...` → `<home>/factory/...`, and the worktree row becomes
  `<home>/worktrees/<job-id> from origin/<base>`. Change the line saying
  `factory/jobs/` is gitignored runtime state to "`$F/jobs/` is runtime
  state outside the repo".

- [ ] **Step 6: Run the tests**

Run: `cd tests && python3 -m unittest test_factory_home -v && cd .. && scripts/check --fast`
Expected: OK. The frontmatter check now sees `plugin/skills/factory/SKILL.md`.
If `check_frontmatter` still globs the deleted vendored skill, Task 17
handles it. If it errors on a missing glob now, fix line 40's glob in
`scripts/check` here.

- [ ] **Step 7: Commit**

```bash
git add plugin/tools/factory_home.py plugin/tools/factory-home plugin/skills/factory scripts/check tests/test_factory_home.py
git commit -m "feat: factory-home finds a project's factory home; /factory skill ships in the plugin"
```

---

### Task 12: plugin hooks use the home

**Files:**
- Create: `plugin/hooks/factory-stop.py`
- Modify: `plugin/hooks/hooks.json`, `plugin/hooks/factory-session.py:49-66`, `plugin/hooks/factory-learn.py:25-48`
- Modify: `scripts/check` lines 92-95 (add `plugin/hooks/factory-stop.py`)
- Test: `tests/test_factory_stop_hook.py`; update `tests/test_factory_session.py` and the learn hook's tests

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_factory_stop_hook.py
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from installed_project import InstalledProject

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"
sys.path.insert(0, str(PLUGIN / "tools"))
import factory_home  # noqa: E402


class FactoryStopHookTest(unittest.TestCase):
    def run_hook(self, cwd, env):
        return subprocess.run([sys.executable, str(PLUGIN / "hooks" / "factory-stop.py")], input="{}",
                              capture_output=True, text=True, cwd=cwd, env={**env, "CLAUDE_PROJECT_DIR": str(cwd)})

    def test_no_home_does_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = InstalledProject(tmp)
            env = {**p.env(), "FACTORY_HOME_ROOT": str(Path(tmp) / "empty")}
            (p.root / "x.txt").write_text("x")
            res = self.run_hook(p.root, env)
            self.assertEqual((res.returncode, res.stdout), (0, ""))
            self.assertEqual(p.checks_runs(), 0)

    def test_home_runs_its_stop_hook_on_the_session_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = InstalledProject(tmp)
            # put the test project's home where factory-home looks for it
            root = Path(tmp) / "homes"
            root.mkdir()
            target = root / factory_home.key(p.root)
            p.home.rename(target)
            (target / "repo.json").write_text(json.dumps({"repo": str(p.root)}))
            env = {**p.env(), "FACTORY_HOME_ROOT": str(root)}
            (p.root / "x.txt").write_text("x")
            p.set_checks_result(3)
            res = self.run_hook(p.root, env)
            self.assertEqual(p.checks_runs(), 1)
            self.assertIn("factory/checks.sh failed (exit 3)", res.stderr + res.stdout)


if __name__ == "__main__":
    unittest.main()
```

`p.set_checks_result` and `p.checks_runs` write and read the repo's `.git`,
and the fake `checks.sh` (in HOME) reads `git rev-parse --git-dir` from its
cwd, which is the repo. So moving HOME doesn't break the counters.

- [ ] **Step 2: Run it to make sure it fails**

Run: `cd tests && python3 -m unittest test_factory_stop_hook -v`
Expected: FAIL. `factory-stop.py` doesn't exist.

- [ ] **Step 3: Write `factory-stop.py` and register it**

```python
# plugin/hooks/factory-stop.py
"""Claude Code Stop hook: in a project with a factory home, run that home's bin/stop-hook on this
session's tree. Does nothing elsewhere. The home's hook decides whether to block the stop; its exit code
and output pass straight through."""

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import factory_home  # noqa: E402


def main():
    event = sys.stdin.read()
    if os.environ.get("FACTORY_RUNNER"):  # unattended runner sessions run the gate instead
        return 0
    start = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    try:
        home = factory_home.find(start)
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=start,
                             capture_output=True, text=True).stdout.strip()
    except factory_home.NotARepo:
        return 0
    if home is None or not top:
        return 0
    res = subprocess.run([sys.executable, str(home / "factory" / "bin" / "stop-hook"), "--repo", top],
                         input=event, capture_output=True, text=True)
    sys.stdout.write(res.stdout)
    sys.stderr.write(res.stderr)
    return res.returncode


if __name__ == "__main__":
    sys.exit(main())
```

Don't wrap this in a catch-all. If the home's hook crashes, the user should
see it, as they do with today's in-repo hook.

In `plugin/hooks/hooks.json`, add a second entry to the `Stop` list:

```json
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/hooks/factory-stop.py\"",
            "timeout": 600
          }
        ]
      }
```

Add `"plugin/hooks/factory-stop.py",` to the `scripts/check` tuple.

- [ ] **Step 4: `factory-learn.py` writes into the home**

Replace lines 33-48 (from `top = Path(...)` to the `propose` call) with:

```python
    top = Path(git(start, "rev-parse", "--show-toplevel").stdout.strip())
    sys.path.insert(0, str(PLUGIN / "tools"))
    import factory_home

    home = factory_home.find(start)
    if home is None:
        return
    session_id = event.get("session_id")
    if not isinstance(session_id, str) or not SESSION_ID.fullmatch(session_id):
        return
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(PLUGIN / "vendor" / "factory" / "factory" / "lib"))
    import session_learnings

    transcript = Path(event["transcript_path"]).read_text(encoding="utf-8", errors="replace")
    where = session_learnings.Where(top, home / "factory")
    session_learnings.propose(where, session_id, session_learnings.extract(transcript.splitlines()))
```

The gitignore and tracked-file checks protected state inside the repo. The
state is now outside it, and `state_dir` still refuses symlinks. Update the
module docstring: "Writes only under the project's factory home
(factory/jobs/session-learnings/), never AGENTS.md". Change `PENDING`, if
it's still used elsewhere in the file, to a comment-free relative constant
`"factory/jobs/session-learnings/pending.md"` under the home. Otherwise
delete it.

- [ ] **Step 5: `factory-session.py` reads the home**

Replace the body of `context` after the GitHub-origin check:

```python
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import factory_home

    home = factory_home.find(top)
    legacy = (top / "factory" / "bin" / "job").is_file()
    if home is None and not legacy:
        common = top / git(top, "rev-parse", "--git-common-dir").stdout.strip()
        return None if (common / "factory-declined").exists() else INSTALL
    if home is None:
        return f"{MOVE}\n\n{HANDOFF}"
    try:
        installed = json.loads((home / MANIFEST).read_text(encoding="utf-8")).get("vendor_hash")
    except (OSError, ValueError, AttributeError):
        installed = None
    return HANDOFF if installed == vendor_hash() else f"{UPDATE}\n\n{HANDOFF}"
```

Define `MOVE` next to `UPDATE`:

```python
MOVE = ("superpowers-factory: this project has the software factory inside the repo (factory/). The plugin "
        "now keeps it in a factory home outside the repo. Once in this session, offer to run /factory-update, "
        "which moves it (it shows every change and never commits).")
```

In `HANDOFF`, change "factory/bin/doctor checks the install" to "the factory
home's bin/doctor checks the install (`factory-home` prints the home)".

- [ ] **Step 6: Update the hook tests**

`tests/test_factory_session.py`: projects with an install now need a home.
Use the same "move `p.home` under a `FACTORY_HOME_ROOT`" setup as
`test_home_runs_its_stop_hook_on_the_session_tree`, factored into a helper
in `installed_project.py`:

```python
    def place_home(self, homes_root):
        """Move this project's home to where factory-home looks under homes_root; return the env var."""
        sys.path.insert(0, str(PLUGIN / "tools"))
        import factory_home
        homes_root = Path(homes_root)
        homes_root.mkdir(parents=True, exist_ok=True)
        target = homes_root / factory_home.key(self.root)
        self.home.rename(target)
        self.home, self.factory = target, target / "factory"
        (target / "repo.json").write_text(json.dumps({"repo": str(self.root)}))
        return {"FACTORY_HOME_ROOT": str(homes_root)}
```

Use it in `test_factory_stop_hook.py` too, in place of the inline moving
code. Add a session test: a legacy project (`InstalledProject(tmp, legacy=True)`)
gets the `MOVE` text. Update the learn hook's tests the same way, and
assert that `pending.md` lands in `<home>/factory/jobs/session-learnings/`.

- [ ] **Step 7: Run the tests**

Run: `cd tests && python3 -m unittest test_factory_stop_hook test_factory_session test_session_learnings -v && python3 -m unittest discover -p 'test_*learn*.py'`
Expected: OK

- [ ] **Step 8: Commit**

```bash
git add plugin/hooks scripts/check tests
git commit -m "feat: plugin hooks run the factory home's stop hook and keep learnings there"
scripts/check --fast
```

---

### Task 13: handoff-check, review-diff and factory_files find the home

**Files:**
- Modify: `plugin/tools/factory-handoff-check:20,75-77,123` and its config read
- Modify: `plugin/tools/factory-review-diff` (config read, messages)
- Modify: `plugin/tools/factory_files.py` (`FILES`, `RETIRED`)
- Test: `tests/test_handoff_check.py`, `tests/test_review_diff.py`

- [ ] **Step 1: Write the failing tests**

In `tests/test_handoff_check.py`, change the project fixture to a home
install placed under a temp `FACTORY_HOME_ROOT` (`p.place_home(...)` from
Task 12) and pass that env to the tool. Then add:

```python
    def test_missing_home_says_install(self):
        res = self.run_check(env={"FACTORY_HOME_ROOT": str(self.tmp / "nowhere")})
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("run /factory-install in this project", res.stdout + res.stderr)
```

Use the test file's existing helper for running the tool. If it's named
differently from `run_check`, use that name, and pass `env` through the same
way the file does elsewhere. Do the same in `tests/test_review_diff.py`:
config comes from the home, and a missing home says `run /factory-install`.

- [ ] **Step 2: Run them to make sure they fail**

Run: `cd tests && python3 -m unittest test_handoff_check test_review_diff -v`
Expected: FAIL. The tools read `factory/config.json` from the cwd.

- [ ] **Step 3: Implement**

Both tools: near the top,

```python
sys.path.insert(0, str(Path(__file__).resolve().parent))
import factory_home  # noqa: E402


def factory_dir():
    try:
        home = factory_home.find(".")
    except factory_home.NotARepo:
        return None
    return home / "factory" if home else None
```

`factory-handoff-check`:
- `check_factory_installed()` becomes:

  ```python
  def check_factory_installed():
      f = factory_dir()
      if f and os.access(f / "bin" / "job", os.X_OK):
          return None
      return "the factory isn't installed for this project; run /factory-install in this project"
  ```

- Wherever it opens `factory/config.json`, open `factory_dir() / "config.json"` instead.
- Keep `EXCLUDED_DIRS = ("factory/", ".worktrees/")` for old-layout repos.

`factory-review-diff`: the same for its config read. Its message on failure
becomes `"factory-review-diff: the factory home's config.json is missing or has no base_branch; run /factory-install"`.

`factory_files.py`:
- Remove `".claude/skills/factory/SKILL.md",` from `FILES`.
- Add `".claude/skills/factory/SKILL.md"` to `RETIRED`:
  `RETIRED = (*(f".claude/agents/{name}.md" for name in AGENTS if name != "advisor"), ".claude/skills/factory/SKILL.md")`.

- [ ] **Step 4: Run the tests**

Run: `cd tests && python3 -m unittest test_handoff_check test_review_diff test_factory_manifest test_retired_agents test_known_hashes -v`
Expected: OK. If `test_known_hashes` complains, run `scripts/known-hashes`.

- [ ] **Step 5: Commit**

```bash
git add plugin/tools tests plugin/vendor/known-hashes.json
git commit -m "feat: handoff check and review diff read config from the factory home"
scripts/check --fast
```

---

### Task 14: `factory-migrate` and the update tool work on the home

**Files:**
- Create: `plugin/tools/factory-migrate` (executable)
- Modify: `plugin/tools/factory-update-plan` (its `project` argument is now the home; owned and config paths are unchanged because they're relative `factory/...`)
- Modify: `scripts/check` lines 92-95 (add `plugin/tools/factory-migrate`)
- Test: `tests/test_factory_migrate.py`; `tests/test_factory_update*.py` pass the home

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_factory_migrate.py
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from installed_project import InstalledProject, git

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"


class MigrateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.p = InstalledProject(self.tmp, legacy=True)
        self.homes = self.tmp / "homes"
        self.env = {**self.p.env(), "FACTORY_HOME_ROOT": str(self.homes)}

    def migrate(self):
        return subprocess.run([sys.executable, str(PLUGIN / "tools" / "factory-migrate")], cwd=self.p.root,
                              capture_output=True, text=True, env=self.env)

    def test_moves_adapted_files_and_jobs_and_stages_the_removal(self):
        self.p.set_checks_script("#!/usr/bin/env bash\necho mine\n")
        (self.p.root / "factory/jobs/001-a").mkdir(parents=True)
        (self.p.root / "factory/jobs/001-a/job.json").write_text(json.dumps(
            {"id": "001-a", "worktree": str(self.p.root / ".worktrees/001-a"), "stage": "done"}))
        res = self.migrate()
        self.assertEqual(res.returncode, 0, res.stderr)
        home = Path(res.stdout.strip().splitlines()[-1].split(": ", 1)[1])
        self.assertIn("echo mine", (home / "factory/checks.sh").read_text())
        self.assertTrue((home / "factory/bin/job").is_file())
        job = json.loads((home / "factory/jobs/001-a/job.json").read_text())
        self.assertEqual(job["worktree"], str(home / "worktrees/001-a"))
        self.assertFalse((self.p.root / "factory").exists())
        staged = git(self.p.root, "diff", "--cached", "--name-only").split()
        self.assertIn("factory/bin/job", staged)
        self.assertIn(".claude/settings.json", staged)
        self.assertNotIn("factory/bin/stop-hook", (self.p.root / ".claude/settings.json").read_text())

    def test_refuses_while_a_job_worktree_exists(self):
        (self.p.root / ".worktrees/001-a").mkdir(parents=True)
        res = self.migrate()
        self.assertNotEqual(res.returncode, 0)
        self.assertIn(".worktrees/001-a", res.stderr)
        self.assertTrue((self.p.root / "factory/bin/job").is_file())
        self.assertFalse(self.homes.exists())

    def test_refuses_when_a_home_already_exists(self):
        self.assertEqual(self.migrate().returncode, 0)
        git(self.p.root, "reset", "-q", "--hard")
        res = self.migrate()
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("already has a factory home", res.stderr)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run them to make sure they fail**

Run: `cd tests && python3 -m unittest test_factory_migrate -v`
Expected: FAIL. `factory-migrate` doesn't exist.

- [ ] **Step 3: Write `factory-migrate`**

```python
#!/usr/bin/env python3
"""Move an in-repo factory install (factory/, .claude/skills/factory/) into the project's factory home.

Usage (from the project root): factory-migrate

Copies the plugin's current factory into the home, then this project's adapted config.json, checks.sh,
runner-settings.json, manifest.json and jobs/. Points every job's worktree at the home (through the home's
bin/job), removes the in-repo copy with `git rm`, the Stop hook from .claude/settings.json and the two
.gitignore lines, and leaves it all staged. Refuses while a job worktree exists. Never commits.
"""

import shutil
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import factory_home  # noqa: E402
from factory_files import FILES, vendor_dir  # noqa: E402

CARRIED = ("factory/config.json", "factory/checks.sh", "factory/runner-settings.json", "factory/manifest.json")
IGNORED = ("/factory/jobs/", "/.worktrees/", "factory/jobs/", ".worktrees/")


def die(message):
    print(f"factory-migrate: {message}", file=sys.stderr)
    sys.exit(1)


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def main(argv):
    if argv:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    top = factory_home.main_checkout(".")
    if not (top / "factory" / "bin" / "job").is_file():
        die("no factory/ in this repo; nothing to move")
    live = sorted(str(p.relative_to(top)) for p in (top / ".worktrees").glob("*")) if (top / ".worktrees").is_dir() else []
    if live:
        die("finish or remove these job worktrees first: " + ", ".join(live))
    target = factory_home.path_for(top)
    if (target / "factory").exists():
        die(f"{top} already has a factory home at {target}; remove it or finish that install")
    home = factory_home.create(top)
    vendor = vendor_dir()
    for rel in FILES:
        if rel.startswith("factory/") and (vendor / rel).is_file():
            (home / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(vendor / rel, home / rel)
    for rel in CARRIED:
        if (top / rel).is_file():
            shutil.copy2(top / rel, home / rel)
    if (top / "factory" / "jobs").is_dir():
        shutil.copytree(top / "factory" / "jobs", home / "factory" / "jobs", dirs_exist_ok=True)
    subprocess.run([sys.executable, str(home / "factory" / "bin" / "job"), "relocate-worktrees"], check=True)
    git("rm", "-rq", "--ignore-unmatch", "factory", ".claude/skills/factory")
    shutil.rmtree(top / "factory", ignore_errors=True)
    subprocess.run([sys.executable, str(TOOLS / "factory-uninstall-settings"), "."], check=True)
    if (top / ".claude" / "settings.json").exists():
        git("add", ".claude/settings.json")
    gitignore = top / ".gitignore"
    if gitignore.is_file():
        lines = gitignore.read_text().splitlines(keepends=True)
        kept = [l for l in lines if l.strip() not in IGNORED]
        if kept != lines:
            gitignore.write_text("".join(kept))
            git("add", ".gitignore")
    print(f"moved: {home}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
```

Check `factory-uninstall-settings`'s exit codes (read its docstring). If it
exits non-zero when there's no factory hook, call it with `check=False` and
treat "nothing to remove" as fine. Also check that it removes the file when
it ends up empty. If it does, `git add` must not run on a missing file: use
`git add -A .claude/settings.json`.

`chmod +x plugin/tools/factory-migrate`. Add it to the `scripts/check` tuple.

- [ ] **Step 4: `factory-update-plan` takes the home**

The tool's paths are already relative (`factory/config.json`,
`factory/checks.sh`, `factory/manifest.json`), so pointing it at the home
needs no code change beyond its docstring:
"Usage: factory-update-plan <factory home> [--apply-safe | --resolved <path>]".
Update `tests/test_factory_update*.py` to pass `p.home` where they pass
`p.root`. For legacy projects, `p.home` is `p.root`, so tests built with
`legacy=True` keep working unchanged. Run them to confirm.

- [ ] **Step 5: Run the tests**

Run: `cd tests && python3 -m unittest test_factory_migrate test_factory_update test_factory_update_known test_factory_update_migrate test_factory_uninstall_settings -v`
Expected: OK

- [ ] **Step 6: Commit**

```bash
git add plugin/tools scripts/check tests
git commit -m "feat: factory-migrate moves an in-repo install into the factory home"
scripts/check --fast
```

---

### Task 15: `/factory-install` installs into the home

**Files:**
- Modify: `plugin/skills/factory-install/SKILL.md`
- Test: `tests/test_install_skill_actions.py`

- [ ] **Step 1: Write the failing assertions** (add to `tests/test_install_skill_actions.py`)

```python
    def test_install_targets_the_factory_home(self):
        text = (PLUGIN / "skills/factory-install/SKILL.md").read_text()
        for needle in ('FACTORY_HOME="$("$BIN/factory-home" --create)"', 'cp "$VENDOR/$f" "$FACTORY_HOME/$f"',
                       '"$BIN/factory-manifest" "$FACTORY_HOME"', "runner publish-state"):
            self.assertIn(needle, text)
        for gone in (".claude/skills/factory/SKILL.md", "\"$CLAUDE_PROJECT_DIR\"/factory/bin/stop-hook",
                     "/factory/jobs/", "bash factory/checks.sh"):
            self.assertNotIn(gone, text)
```

Use the file's existing `PLUGIN` constant, or define it the way
neighbouring tests do.

- [ ] **Step 2: Run it to make sure it fails**

Run: `cd tests && python3 -m unittest test_install_skill_actions -v`
Expected: FAIL

- [ ] **Step 3: Rewrite the skill's install steps**

Keep sections "Find the plugin", "0. Choose the runtime" and "1.
Superpowers must be installed" as they are. In "2. Follow the upstream
installer, with these overrides":

- **Step 1 (Copy):** replace with:

  ````markdown
  - **Step 1 (Copy):** if `"$BIN/factory-home"` prints a home, the factory is
    already installed: offer `/factory-update` and stop. If `factory/bin/job`
    exists in the repo, it's an old in-repo install: offer `/factory-update`
    (which moves it) and stop. Otherwise create the home and copy into it:

    ```bash
    FACTORY_HOME="$("$BIN/factory-home" --create)"
    for f in factory/agents/intake.md factory/agents/spec-writer.md factory/agents/builder.md \
      factory/agents/reviewer-code.md factory/agents/reviewer-security.md \
      factory/agents/reviewer-ux.md factory/agents/reviewer-ui.md factory/agents/approver.md factory/agents/learner.md \
      factory/agents/advisor.md \
      factory/lib/layout.py \
      factory/lib/runtimes/__init__.py factory/lib/runtimes/claude.py \
      factory/lib/runtimes/codex.py factory/lib/runtimes/opencode.py \
      factory/lib/runtimes/copilot.py factory/lib/runtimes/cursor.py \
      factory/lib/orchestrator/__init__.py factory/lib/orchestrator/agents.py \
      factory/lib/orchestrator/jobcli.py factory/lib/orchestrator/prompts.py \
      factory/lib/orchestrator/readonly.py factory/lib/orchestrator/pipeline.py \
      factory/lib/orchestrator/loop.py factory/lib/secretscan.py factory/lib/reporting.py \
      factory/lib/review_page.py \
      factory/lib/session_learnings.py \
      factory/bin/orchestrate \
      factory/config.json factory/checks.sh factory/bin/job factory/bin/gate factory/bin/route \
      factory/bin/stop-hook factory/bin/doctor factory/bin/runner factory/runner-settings.json \
      factory/dashboard.html
    do mkdir -p "$(dirname "$FACTORY_HOME/$f")" && cp "$VENDOR/$f" "$FACTORY_HOME/$f"; done
    chmod +x "$FACTORY_HOME"/factory/checks.sh "$FACTORY_HOME"/factory/bin/*
    ```

    Nothing is written to the repo in this step. Tell your human partner
    where the home is.
  ````

- **Step 1 (Copy), manifest:** `"$BIN/factory-manifest" "$FACTORY_HOME"`. The manifest stays in the home and isn't committed.
- **Every later step that edits `factory/config.json`, `factory/checks.sh` or `factory/runner-settings.json`:** edit `"$FACTORY_HOME/factory/<file>"`.
- **Step 2 (Adapt), AGENTS.md:** the paragraph to add becomes:

  ```markdown
  The software factory is installed outside this repo, in its factory home
  (`factory-home` from the superpowers-factory plugin prints it). `/factory run`
  builds every open issue labeled `factory`, one PR per issue. Issues labeled
  `factory:planned` carry a spec and plan approved before filing, usually
  filed with `/factory-handoff`; they skip intake and the spec writer. The
  checks the factory runs are the home's `factory/checks.sh`; CI runs the same
  commands from `.github/workflows/factory-checks.yml`.
  ```

- **Step 2 (Adapt), CLAUDE.md:** unchanged.
- **Step 2 (Adapt), Stop hook:** replace with "Nothing to register: the plugin's own Stop hook runs the home's `bin/stop-hook`. Don't edit `.claude/settings.json`."
- **Step 2 (Adapt), CI:** keep the "existing CI already runs these" check. Otherwise the workflow's last step runs the commands of `"$FACTORY_HOME/factory/checks.sh"` inline (one `run:` line each, in order, skipping the shebang, comments and `set` lines), not `bash factory/checks.sh`. CI can't see the home.
- **`.gitignore`:** remove any instruction to add `/factory/jobs/` or `/.worktrees/`.
- **Hands-off running:** unchanged, except the file is `"$FACTORY_HOME/factory/runner-settings.json"` and the runner commands are `"$FACTORY_HOME/factory/bin/runner" install` and so on. For Actions mode, after writing the workflow with `runner workflow`, which publishes the home to `factory-state` itself, say that `"$FACTORY_HOME/factory/bin/runner" publish-state` must be re-run after every change to the home's config or checks.
- **Last step:** run `"$FACTORY_HOME/factory/bin/doctor" --fast`. Show `git status` (only AGENTS.md, CLAUDE.md and the CI workflow should appear), suggest `chore: install software factory`, and don't commit. Print the dashboard command `cd "$FACTORY_HOME/factory" && python3 -m http.server`.

Read the whole current skill before editing, and change every remaining
`factory/...` path to its `"$FACTORY_HOME/factory/..."` form, except the
branch name `factory/<job-id>`.

- [ ] **Step 4: Run the tests and commit**

Run: `cd tests && python3 -m unittest test_install_skill_actions -v`
Expected: OK

```bash
git add plugin/skills/factory-install tests/test_install_skill_actions.py
git commit -m "feat: /factory-install installs into the factory home"
scripts/check --fast
```

---

### Task 16: `/factory-update` and `/factory-uninstall` work on the home

**Files:**
- Modify: `plugin/skills/factory-update/SKILL.md`, `plugin/skills/factory-uninstall/SKILL.md`
- Test: `tests/test_factory_uninstall_skill.py`; add `tests/test_update_skill_home.py`

- [ ] **Step 1: Write the failing assertions**

```python
# tests/test_update_skill_home.py
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"


class UpdateSkillHomeTest(unittest.TestCase):
    def test_update_moves_old_installs_then_updates_the_home(self):
        text = (PLUGIN / "skills/factory-update/SKILL.md").read_text()
        for needle in ('"$BIN/factory-migrate"', 'HOME_DIR="$("$BIN/factory-home")"',
                       '"$BIN/factory-update-plan" "$HOME_DIR"', '"$HOME_DIR/factory/bin/doctor" --fast',
                       "publish-state"):
            self.assertIn(needle, text)

    def test_uninstall_removes_the_home_and_keeps_history(self):
        text = (PLUGIN / "skills/factory-uninstall/SKILL.md").read_text()
        for needle in ('"$HOME_DIR/jobs-archive"', "git worktree remove", "git worktree prune"):
            self.assertIn(needle, text)
        self.assertNotIn("Keep `/factory/jobs/` and `/.worktrees/`", text)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run it to make sure it fails**

Run: `cd tests && python3 -m unittest test_update_skill_home -v`
Expected: FAIL

- [ ] **Step 3: Rewrite `/factory-update`**

Insert, before step 1:

````markdown
0. **Old in-repo install?** If `factory/bin/job` exists in the repo, the
   factory still lives inside it. Say so, and that the plugin now keeps it in
   a factory home outside the repo. Ask to move it. On yes run
   `"$BIN/factory-migrate"`. If it refuses (a job worktree exists, or a home
   already exists), show its message and stop. Otherwise go on with the home
   it printed. On no, stop.

```bash
HOME_DIR="$("$BIN/factory-home")"
```

If `factory-home` fails and there's no in-repo install, the factory isn't
installed here: say so and stop.
````

Then in steps 1-3, every `"$BIN/factory-update-plan" .` becomes
`"$BIN/factory-update-plan" "$HOME_DIR"`, and file paths shown to the user
are under `$HOME_DIR`. `diff -u` compares `"$HOME_DIR/<path>"` with
`"$VENDOR/<path>"`.

Add a step after step 3: **Repo side.** Refresh the AGENTS.md "Software
factory" section to the text `/factory-install` writes. If
`.github/workflows/factory-checks.yml` runs `bash factory/checks.sh`,
rewrite its last step to the home's `checks.sh` commands inline, as install
does. If `.github/workflows/factory-runner.yml` exists (Actions mode), run
`"$HOME_DIR/factory/bin/runner" workflow --cli-version <the version in the
current file>`, show the diff to the current workflow, write it on yes
(the command also publishes the home to `factory-state`), and otherwise run
`"$HOME_DIR/factory/bin/runner" publish-state`.

Step 5: `"$HOME_DIR/factory/bin/doctor" --fast`. Step 6: unchanged (show
`git status`, suggest `chore: update software factory`, don't commit). After
a move, the suggested message is `chore: move software factory out of the repo`.

- [ ] **Step 4: Rewrite `/factory-uninstall`**

Steps, in order:
1. **Installed?** `HOME_DIR="$("$BIN/factory-home")"`. If it fails and `factory/bin/job` exists in the repo, it's an old in-repo install: follow the previous version of these steps. Keep them as a section "Old in-repo install", copied from the current file unchanged. Otherwise say it isn't installed and stop.
2. **No jobs in flight.** `git worktree list`. If any worktree is under `$HOME_DIR/worktrees/`, list them and stop, as today.
3. **Runner.** `"$HOME_DIR/factory/bin/runner" status`, then `uninstall` if installed.
4. **Worktrees.** `git worktree prune`. For any leftover registered worktree under `$HOME_DIR/worktrees/`, run `git worktree remove --force <path>` only after showing the list and getting a yes.
5. **History.** `mkdir -p "$HOME_DIR/jobs-archive" && mv "$HOME_DIR/factory/jobs"/* "$HOME_DIR/jobs-archive"/ 2>/dev/null || true`, then delete `"$HOME_DIR/factory"`, `"$HOME_DIR/worktrees"` and `"$HOME_DIR/repo.json"`. If `$HOME_DIR/factory/checks.sh` differs from the vendored one, copy it to `"$HOME_DIR/jobs-archive/checks.sh"` first and say so.
6. **AGENTS.md.** Unchanged (remove the section).
7. **CI.** If `.github/workflows/factory-checks.yml` exists and runs only the home's check commands after setup, delete it. Otherwise show it and ask. Same for `factory-runner.yml`.
8. **Stop the offer.** Unchanged (`factory-state decline`).
9. **Hand over.** Show `git status`, suggest `chore: uninstall software factory`, don't commit. Say the history is in `$HOME_DIR/jobs-archive` and `rm -rf "$HOME_DIR"` removes it. Keep the label-deletion commands block as it is.

Update the skill's description: "Removes the factory's home, runner,
AGENTS.md section and CI workflow; keeps job history and GitHub labels;
never commits."

- [ ] **Step 5: Update `tests/test_factory_uninstall_skill.py`**

Its assertions pin the old steps. Change them to the new steps' key strings.
The old-install section still contains the old strings, so assertions that
check those still pass. Don't delete assertions about safety: keep the
"never delete a manifest key outside FILES" check, which now lives in the
old-install section.

- [ ] **Step 6: Run the tests and commit**

Run: `cd tests && python3 -m unittest test_update_skill_home test_factory_uninstall_skill -v`
Expected: OK

```bash
git add plugin/skills/factory-update plugin/skills/factory-uninstall tests
git commit -m "feat: update moves in-repo installs; update and uninstall work on the factory home"
scripts/check --fast
```

---

# Part C: docs, this repo, verification

### Task 17: README, AGENTS.md, handoff and review skills, `scripts/check`

**Files:**
- Modify: `README.md`, `AGENTS.md`, `plugin/skills/factory-handoff/SKILL.md`, `plugin/skills/factory-review/SKILL.md`, `scripts/check:140` (frontmatter glob)
- Test: `tests/test_check.py`, `tests/test_handoff_skill.py`, `tests/test_review_skill.py`, `tests/test_dogfood_wording.py`

- [ ] **Step 1: `scripts/check` frontmatter glob**

Line 140 (`"plugin/vendor/factory/.claude/skills/*/SKILL.md",`): delete it.
`plugin/skills/*/SKILL.md` already covers the moved skill. Check that the
glob list has that pattern, and add it if not. Run
`cd tests && python3 -m unittest test_check -v`.

- [ ] **Step 2: Handoff and review skills**

`grep -n "factory/" plugin/skills/factory-handoff/SKILL.md plugin/skills/factory-review/SKILL.md`.
Change paths to the factory home's files (`"$("$BIN/factory-home")"/factory/...`)
wherever a skill reads `factory/config.json` or runs `factory/bin/...`. Leave
the branch name `factory/<job-id>` alone. Run
`cd tests && python3 -m unittest test_handoff_skill test_review_skill -v`
and update pinned strings that name the old paths.

- [ ] **Step 3: README**

Find every place that describes what install adds to a project
(`grep -n "factory/\|\.worktrees\|settings.json" README.md`). Rewrite it to:
the factory lives in `~/.superpowers-factory/<repo>-<hash>/` (or
`$FACTORY_HOME_ROOT`), and the repo gets only the AGENTS.md section,
`CLAUDE.md` and the CI checks workflow. Add a short "Moving an older
install" paragraph: run `/factory-update`. Fix the dashboard command.

- [ ] **Step 4: AGENTS.md (this repo)**

- Map: replace the bullet for `factory/`, `factory/agents/`, `.claude/skills/factory/` with:
  `- plugin/skills/factory: the /factory skill (launches the factory home's bin/orchestrate).`
  Add `- plugin/tools/factory-home (with plugin/tools/factory_home.py): finds a project's factory home; plugin/tools/factory-migrate moves an in-repo install there.`
  Add `- plugin/vendor/factory/factory/lib/layout.py: an install's repo and worktrees (repo.json, or the legacy in-repo layout).`
  Add `- plugin/hooks/factory-stop.py: the plugin's Stop hook; runs the factory home's bin/stop-hook on the session's tree.`
  Keep the bullets in alphabetical order by first path.
- The `scripts/check` bullet: "The Stop hook is the installed factory's `factory/bin/stop-hook`" → "The Stop hook is the plugin's `hooks/factory-stop.py`, which runs the factory home's `bin/stop-hook`".
- "Software factory" section:
  - State is in `<home>/factory/jobs/`. Checks are `<home>/factory/checks.sh`. The dashboard command uses the home.
  - Worktrees are `<home>/worktrees/<job-id>`. Drop the paragraph about tools seeing `.worktrees/` copies.
  - "This repo is the factory's own source" paragraph: "A job that changes the factory edits `plugin/vendor/factory/`. The installed copy lives in this repo's factory home, outside the repo; only `/factory-update` changes it."

- [ ] **Step 5: Dogfood wording test**

`cd tests && python3 -m unittest test_dogfood_wording -v`. Update pinned
strings to the new AGENTS.md wording.

- [ ] **Step 6: Commit**

```bash
git add README.md AGENTS.md plugin/skills/factory-handoff plugin/skills/factory-review scripts/check tests
git commit -m "docs: the factory lives in a home outside the repo"
```

---

### Task 18: full verification

- [ ] **Step 1: Full checks**

Run: `scripts/check`
Expected: every check PASS, including the unit tests.

- [ ] **Step 2: End-to-end dry run on a scratch project**

In the session scratchpad (not the repo):

```bash
cd "$SCRATCH" && git init -q demo && cd demo && git commit -q --allow-empty -m init
FACTORY_HOME_ROOT="$SCRATCH/homes" /Users/nandanthakur/projects/superpowers-factory/plugin/tools/factory-home --create
```

Copy the vendored `factory/` into the printed home, as the install skill's
copy loop does, and run `factory-manifest` on it. Then run:

```bash
"$HOME_DIR/factory/bin/doctor" --fast
"$HOME_DIR/factory/bin/orchestrate" run --dry-run
git status --porcelain
```

Expected: doctor reports only what an unconfigured demo lacks (labels, gh).
The dry run starts nothing. `git status` is empty.

- [ ] **Step 3: Note what this plan did not run**

`scripts/e2e` and `scripts/eval` spend real money and are run by hand. List
them in the PR as not run, unless the human runs them. This repo's own
migration (`/factory-update` here) is done by a human after the release, as
the spec says.

- [ ] **Step 4: Finish the branch**

Use superpowers:finishing-a-development-branch.

---

## Self-review notes (kept for the reviewer)

- Spec coverage: layout and HOME root (Tasks 1, 11); resolution with error messages (1, 6); entry points (11, 12); agents and checks, absolute rules, `protected_paths` (4, 9); what the repo keeps and CI drift (6, 15); lifecycle (14-16); unattended runs and `factory-state` (7, 15, 16); migration and `relocate-worktrees` (2, 14, 16); this repo's docs (17); errors (1, 6, 11, 12); acceptance and testing (8, 18).
- The legacy fallback in `layout` is an implementation detail: it lets old installs keep working until migrated, and lets each task land with a green suite. Scripts never read both layouts for one install.
