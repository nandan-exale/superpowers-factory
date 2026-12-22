# Reproduction Gate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** For a bug job, the gate itself proves that the builder's test fails on the code before the fix and passes on the branch.

**Spec:** `docs/superpowers/specs/2026-12-22-reproduction-gate-design.md`

**Architecture:** A new `factory/lib/reproduction.py` parses the declaration in `build.md`, checks the declared paths against git, and runs the project's own `factory/reproduce.sh` in two throwaway worktrees. `bin/gate` calls it last, only when everything else passed, and writes the verdict to `checks.md`. `bin/job` copies that verdict into the PR evidence.

**Tech Stack:** Python 3.10+ standard library, git worktrees, bash, `unittest`.

## Rules for every task (from AGENTS.md)

- Standard library only. No new dependencies.
- Edit `plugin/vendor/factory/`, never the installed copy in this repo's
  factory home.
- Vendored edits (anything under `plugin/vendor/factory/`) get their own
  commits. Tests and plugin-side files go in the next commit, together with
  `plugin/vendor/known-hashes.json`.
- Run `scripts/known-hashes` after a vendored edit and before
  `scripts/check --fast`.
- Commit messages are one conventional line with no trailers.
- Tests are written first and run first, but committed right after the
  vendored change they cover. The suite is green at the end of each task.
- Commit before running `tests/test_check.py`: it copies only tracked files,
  so it fails while `lib/reproduction.py` is untracked.

Diffs are against `main` at `a6f6bc3` plus the earlier tasks. To apply one, save
the block to a file and run `git apply <file>`, or make the edit by hand.

## Decisions the spec leaves open

- **A failed branch run ends the check.** The base run can't change the
  verdict, so it is skipped, and `reproduction.log` holds only the runs that
  happened.
- **When the gate had already failed**, `## Reproduction` says
  `Not run: the gate had already failed.` instead of being absent.
- **Paths must be plain.** Besides the spec's cases, `./x`, `a//b` and a path
  starting with `-` are refused. The last would reach `reproduce.sh` as an
  option, which would let the builder change how it is judged.
- **Declared files are copied with `git checkout <commit> -- <paths>`**, not
  with file writes, so a symlinked folder on the base can't redirect them.
- **Output goes to a file, not a pipe.** A process the test leaves running
  would hold a pipe open past the limit.
- **The evidence line appears only when `checks.md` has the section**, so
  installs without `reproduce.sh` keep the PR body they have today.
- **`factory-migrate` carries `reproduce.sh`.** The spec doesn't mention moving
  an old in-repo install. Without this the script would be deleted.
- `/factory-update` needs no change: it only touches files on its own list.
  The Actions runner needs none either: its published code and its pinned hash
  both cover every file in `factory/` outside `jobs/`.

## File map

**Vendored (`plugin/vendor/factory/`)**

- Create `factory/lib/reproduction.py`: declaration, path rules, the two runs,
  the verdict and its text.
- Modify `factory/bin/gate`: decide whether the check applies, call it, write
  the results.
- Modify `factory/bin/job`: the `### Reproduction` evidence line.
- Modify `factory/agents/builder.md`, `reviewer-code.md`, `approver.md`.
- Modify `factory/runner-settings.json`: agents can't edit `reproduce.sh`.
- Modify `factory/bin/doctor`: WARN when `reproduce.sh` is missing.
- Modify `INSTALL.md`: file list, how to write `reproduce.sh`, how to verify it.

**Plugin side**

- Modify `plugin/tools/factory_files.py`: the new library file is installed.
- Modify `plugin/tools/factory-migrate`: carry `reproduce.sh`.
- Modify `plugin/skills/factory-install/SKILL.md`,
  `plugin/skills/factory-uninstall/SKILL.md`, `plugin/skills/factory/SKILL.md`,
  `plugin/README.md`, `AGENTS.md`.

**Tests**

- Create `tests/test_reproduction.py`: the declaration.
- Create `tests/test_gate_reproduction.py`: the whole gate on a real git
  project.
- Extend `tests/test_evidence.py`, `test_reproduction_wording.py`,
  `test_runner.py`, `test_doctor.py`, `test_factory_migrate.py`,
  `test_factory_uninstall_skill.py`.

---

### Task 1: The declaration

**Files:**
- Create: `plugin/vendor/factory/factory/lib/reproduction.py`
- Modify: `plugin/vendor/factory/INSTALL.md`, `plugin/tools/factory_files.py`,
  `plugin/skills/factory-install/SKILL.md`, `AGENTS.md`
- Test: `tests/test_reproduction.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_reproduction.py`:

````python
"""The declaration in build.md's `## Reproduction`: what the builder may write there."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin/vendor/factory/factory/lib"))

import reproduction  # noqa: E402
from reproduction import Declaration  # noqa: E402


def build_md(*lines):
    return "\n".join(["STATUS: READY", "", "## Summary", "- fixed", "", "## Reproduction", *lines, "",
                      "## Validation", "Test: not/this/one.py", ""])


class ParseTest(unittest.TestCase):
    def refused(self, *lines):
        with self.assertRaises(reproduction.Invalid) as ctx:
            reproduction.parse(build_md(*lines))
        return str(ctx.exception)

    def test_reads_every_declaration_line_and_ignores_the_prose_after_them(self):
        declared = reproduction.parse(build_md(
            "Test: tests/a.py", "Test: tests/b.py", "Support: tests/data.json",
            "Fails with: AssertionError: 'a--b' != 'a-b'", "", "I ran it before the fix.", "Test: tests/c.py"))
        self.assertEqual(declared, Declaration(tests=("tests/a.py", "tests/b.py"), support=("tests/data.json",),
                                               fails_with="AssertionError: 'a--b' != 'a-b'"))

    def test_no_test_takes_a_reason(self):
        self.assertEqual(reproduction.parse(build_md("No test: the installer has no test runner")),
                         Declaration(no_test="the installer has no test runner"))

    def test_a_section_without_a_declaration_is_refused(self):
        for text in ("STATUS: READY\n", build_md(), build_md("I ran the test.", "Test: tests/a.py")):
            with self.assertRaisesRegex(reproduction.Invalid, "must start with `Test:`"):
                reproduction.parse(text)

    def test_each_mistake_names_its_line(self):
        self.assertIn("no `Test:` line", self.refused("Fails with: x"))
        self.assertIn("exactly one `Fails with:` line, not 0", self.refused("Test: tests/a.py"))
        self.assertIn("exactly one `Fails with:` line, not 2",
                      self.refused("Test: tests/a.py", "Fails with: x", "Fails with: y"))
        self.assertIn("`No test:` in build.md's `## Reproduction` is empty", self.refused("No test:"))
        self.assertIn("`Fails with:` in build.md's `## Reproduction` is empty",
                      self.refused("Test: tests/a.py", "Fails with:"))
        self.assertIn("must be the only declaration line", self.refused("No test: none", "Test: tests/a.py"))


if __name__ == "__main__":
    unittest.main()
````

- [ ] **Step 2: Run it to make sure it fails**

Run: `cd tests && python3 -m unittest test_reproduction`

Expected: `ModuleNotFoundError: No module named 'reproduction'`

- [ ] **Step 3: Write the parser**

Create `plugin/vendor/factory/factory/lib/reproduction.py`:

````python
"""Proves a bug job's reproduction test: it passes on the branch and fails on the code before the fix.

build.md's `## Reproduction` starts with the declaration: `Test:` paths, optional `Support:` paths and one
`Fails with:` text, or `No test: <reason>`. The project's factory/reproduce.sh runs the test files, once per
version of the code, each in its own throwaway worktree: build output left from the fixed code could make the
old code look fixed.
"""

import re
from typing import NamedTuple

KEYS = ("Test", "Support", "Fails with", "No test")
LINE = re.compile(rf"({'|'.join(KEYS)}):(.*)")


class Invalid(Exception):
    """The builder's declaration can't be used; the message names the line or path to fix."""


class Declaration(NamedTuple):
    tests: tuple = ()
    support: tuple = ()
    fails_with: str = ""
    no_test: str = ""


# ---- The declaration --------------------------------------------------------


def declared_lines(build_md):
    """[(key, value)] from the start of `## Reproduction`, up to the first line that isn't a declaration."""
    match = re.search(r"^## Reproduction[ \t]*\n(.*?)(?=^## |\Z)", build_md, re.M | re.S)
    found = []
    for line in match.group(1).splitlines() if match else ():
        entry = LINE.fullmatch(line.strip())
        if entry:
            found.append((entry.group(1), entry.group(2).strip()))
        elif line.strip():
            break
    return found


def parse(build_md):
    lines = declared_lines(build_md)
    if not lines:
        raise Invalid("build.md's `## Reproduction` must start with `Test:` and `Fails with:` lines, "
                      "or `No test: <reason>`")
    values = {key: tuple(value for k, value in lines if k == key) for key in KEYS}
    for key, value in lines:
        if not value:
            raise Invalid(f"`{key}:` in build.md's `## Reproduction` is empty")
    if values["No test"]:
        if len(lines) > 1:
            raise Invalid("`No test:` in build.md's `## Reproduction` must be the only declaration line")
        return Declaration(no_test=values["No test"][0])
    if not values["Test"]:
        raise Invalid("build.md's `## Reproduction` has no `Test:` line")
    if len(values["Fails with"]) != 1:
        raise Invalid(f"build.md's `## Reproduction` needs exactly one `Fails with:` line, "
                      f"not {len(values['Fails with'])}")
    return Declaration(values["Test"], values["Support"], values["Fails with"][0])
````

- [ ] **Step 4: Install the new file**

The gate will import this library, so every list of installed files names it.

````diff
diff --git a/AGENTS.md b/AGENTS.md
index 8170478..b1784bd 100644
--- a/AGENTS.md
+++ b/AGENTS.md
@@ -32,6 +32,7 @@ Add new entries as a single-line bullet, in alphabetical order by the bullet's f
 - `plugin/vendor/factory/factory/config.json`: holds models, efforts and routing.
 - `plugin/vendor/factory/factory/lib/layout.py`: an install's repo and worktrees (`repo.json`, or the legacy in-repo layout); the single path resolver.
 - `plugin/vendor/factory/factory/lib/reporting.py`: the report and digest, which `plugin/vendor/factory/factory/bin/job` calls with its helpers passed in.
+- `plugin/vendor/factory/factory/lib/reproduction.py`: proves a bug job's test for `plugin/vendor/factory/factory/bin/gate`: parses build.md's declaration and runs the project's own reproduce script on the branch and on the code before the fix, in throwaway worktrees.
 - `plugin/vendor/factory/factory/lib/review_page.py`: renders the escalated-job review page (`review.html`), pure, from data `plugin/vendor/factory/factory/bin/job` gathers.
 - `plugin/vendor/factory/factory/lib/runtimes/`: holds the agent CLI adapters (`claude`, `codex`, `opencode`, `copilot`, `cursor`).
 - `plugin/vendor/factory/factory/lib/secretscan.py`: holds the secret rules and scanner.
diff --git a/plugin/skills/factory-install/SKILL.md b/plugin/skills/factory-install/SKILL.md
index 4061e74..5863f30 100644
--- a/plugin/skills/factory-install/SKILL.md
+++ b/plugin/skills/factory-install/SKILL.md
@@ -75,7 +75,7 @@ Read `$VENDOR/INSTALL.md` and follow it, with these changes:
     factory/lib/orchestrator/jobcli.py factory/lib/orchestrator/prompts.py \
     factory/lib/orchestrator/readonly.py factory/lib/orchestrator/pipeline.py \
     factory/lib/orchestrator/loop.py factory/lib/secretscan.py factory/lib/reporting.py \
-    factory/lib/review_page.py \
+    factory/lib/review_page.py factory/lib/reproduction.py \
     factory/lib/session_learnings.py factory/lib/layout.py factory/lib/state_hash.py \
     factory/bin/orchestrate \
     factory/config.json factory/checks.sh factory/bin/job factory/bin/gate factory/bin/route \
diff --git a/plugin/tools/factory_files.py b/plugin/tools/factory_files.py
index bfd1a28..0369173 100644
--- a/plugin/tools/factory_files.py
+++ b/plugin/tools/factory_files.py
@@ -20,7 +20,7 @@ LIB = ("factory/lib/runtimes/__init__.py", "factory/lib/runtimes/claude.py",
        "factory/lib/orchestrator/jobcli.py", "factory/lib/orchestrator/prompts.py",
        "factory/lib/orchestrator/readonly.py", "factory/lib/orchestrator/pipeline.py",
        "factory/lib/orchestrator/loop.py", "factory/lib/secretscan.py", "factory/lib/reporting.py",
-       "factory/lib/review_page.py",
+       "factory/lib/review_page.py", "factory/lib/reproduction.py",
        "factory/lib/session_learnings.py", "factory/lib/layout.py", "factory/lib/state_hash.py")
 FILES = (
     *(f"factory/agents/{name}.md" for name in AGENTS),
diff --git a/plugin/vendor/factory/INSTALL.md b/plugin/vendor/factory/INSTALL.md
index c4eedb6..ce441e7 100644
--- a/plugin/vendor/factory/INSTALL.md
+++ b/plugin/vendor/factory/INSTALL.md
@@ -66,6 +66,7 @@ factory/lib/layout.py
 factory/lib/secretscan.py
 factory/lib/reporting.py
 factory/lib/review_page.py
+factory/lib/reproduction.py
 factory/lib/session_learnings.py
 factory/lib/state_hash.py
 factory/dashboard.html
````

- [ ] **Step 5: Run the test again**

Run: `cd tests && python3 -m unittest test_reproduction`

Expected: `Ran 4 tests`, `OK`

- [ ] **Step 6: Commit**

```bash
scripts/known-hashes
scripts/check --fast
git add plugin/vendor/factory/factory/lib/reproduction.py plugin/vendor/factory/INSTALL.md
git commit -m "feat(vendor): read the reproduction test a builder declares"
git add tests/test_reproduction.py plugin/tools/factory_files.py plugin/skills/factory-install/SKILL.md AGENTS.md plugin/vendor/known-hashes.json
git commit -m "feat: install the reproduction library, refresh known hashes"
```

Expected: `scripts/check --fast` prints only `PASS` lines, and there are two new
commits.

---

### Task 2: The gate runs the test on both versions

**Files:**
- Modify: `plugin/vendor/factory/factory/lib/reproduction.py`, `plugin/vendor/factory/factory/bin/gate`
- Test: `tests/test_gate_reproduction.py`

- [ ] **Step 1: Write the failing tests**

They run the real gate on a throwaway project with real git. The project's
`slug.txt` holds `a--b` on the base and `a-b` on the branch, and the test is a
short shell script, so each run is fast.

Create `tests/test_gate_reproduction.py`:

````python
"""The gate proves a bug job's test: it passes on the branch and fails on the code before the fix."""

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from factory_project import VENDOR, FactoryProject, git

TEST = "tests/slug_test.sh"
TEST_SH = 'got="$(cat slug.txt)"\n[ "$got" = a-b ] || { echo "slug: got $got, want a-b"; exit 1; }\n'
DECLARED = f"Test: {TEST}\nFails with: slug: got a--b, want a-b\n"
REPRODUCE_SH = 'set -euo pipefail\nfor t in "$@"; do bash "$t"; done\n'


class GateReproductionCase(unittest.TestCase):
    """A bug job in round 1 whose branch adds a test and fixes slug.txt, a--b on the base."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = FactoryProject(tmp.name)
        self.factory = self.project.factory
        self.commit(self.project.repo, {"slug.txt": "a--b\n", "old_test.sh": "exit 0\n"})
        git(self.project.repo, "push", "-q", "origin", "main")
        self.project.set_issue("Double dashes in slugs.", labels=("factory",))
        module = self.project.load_job()
        self.job_id = self.project.create_job(module)
        self.dir = module.job_dir(self.job_id)
        self.worktrees = self.project.home / "worktrees"
        self.wt = self.worktrees / self.job_id
        git(self.project.repo, "worktree", "add", "-q", "-b", "job", str(self.wt), "origin/main")
        self.set_job(round=1, intake={"kind": "bug"})
        self.write_script("checks.sh", "echo checks ran\n")
        self.write_script("reproduce.sh", REPRODUCE_SH)
        self.commit(self.wt, {TEST: TEST_SH, "slug.txt": "a-b\n"})
        self.declare(DECLARED)
        self.gate = self.load_gate()

    def load_gate(self):
        target = self.factory / "bin/gate"
        target.write_bytes((VENDOR / "factory/bin/gate").read_bytes())
        loader = importlib.machinery.SourceFileLoader(f"gate_{id(self)}", str(target))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        return module

    def commit(self, tree, files):
        for rel, text in files.items():
            (tree / rel).parent.mkdir(parents=True, exist_ok=True)
            (tree / rel).write_text(text)
        git(tree, "add", "-A")
        git(tree, "commit", "-q", "-m", "x")

    def set_job(self, **fields):
        path = self.dir / "job.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), **fields}))
        (self.dir / f"round-{fields.get('round', 1)}").mkdir(exist_ok=True)

    def write_script(self, name, text):
        (self.factory / name).write_text(text)

    def declare(self, lines):
        (self.dir / "build.md").write_text(f"STATUS: READY\n\n## Reproduction\n{lines}\n## Validation\nran it\n")

    def run_gate(self, *args):
        """(exit code, stdout, stderr) of `gate <job-id> *args`; the job's worktree must come out unchanged."""
        before = git(self.wt, "rev-parse", "HEAD"), git(self.wt, "status", "--porcelain")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as ctx:
            self.gate.main([self.job_id, *args])
        self.assertEqual((git(self.wt, "rev-parse", "HEAD"), git(self.wt, "status", "--porcelain")), before)
        return ctx.exception.code, out.getvalue(), err.getvalue()

    def checks_md(self, round_=1):
        return (self.dir / f"round-{round_}" / "checks.md").read_text()

    def assert_no_checkouts(self):
        self.assertEqual([p.name for p in self.worktrees.iterdir()], [self.job_id])
        self.assertNotIn(".repro-", git(self.project.repo, "worktree", "list"))

    def assert_fails(self, reason):
        code, out, _ = self.run_gate()
        self.assertEqual(code, 1, out)
        self.assertIn(reason, out)
        text = self.checks_md()
        self.assertTrue(text.startswith("GATE: FAIL\n"))
        self.assertIn(f"## Reproduction\nFAILED: {reason}", text)
        self.assert_no_checkouts()
        return text


class VerdictTest(GateReproductionCase):
    def test_a_test_that_catches_the_bug_is_proven(self):
        code, out, _ = self.run_gate()
        self.assertEqual(code, 0, out)
        text = self.checks_md()
        self.assertTrue(text.startswith("GATE: PASS\n"))
        self.assertIn("- Reproduction: proven\n", text)
        self.assertIn("## Reproduction\nproven\n\nBranch run: exit 0.", text)
        self.assertIn("slug: got a--b, want a-b", text)
        self.assertLess(text.index("## Reproduction"), text.index("## checks.sh"))
        log = (self.dir / "round-1/reproduction.log").read_text()
        self.assertIn("== Branch run: exit 0 ==", log)
        self.assertIn("== Base run: exit 1 ==\nslug: got a--b, want a-b\n", log)
        self.assert_no_checkouts()

    def test_support_files_reach_the_base_run(self):
        self.commit(self.wt, {TEST: 'want="$(cat tests/want.txt)"\n' + TEST_SH.replace("a-b", "$want"),
                              "tests/want.txt": "a-b\n"})
        self.assert_fails("on the code before the fix the test failed for another reason")
        self.declare(DECLARED + "Support: tests/want.txt\n")
        self.assertEqual(self.run_gate()[0], 0)

    def test_a_branch_run_that_fails_is_a_failure(self):
        self.commit(self.wt, {"slug.txt": "a---b\n"})
        text = self.assert_fails("the test doesn't pass in a fresh checkout of the branch")
        self.assertNotIn("Base run", text)

    def test_a_test_that_passes_before_the_fix_is_a_failure(self):
        self.commit(self.wt, {TEST: "exit 0\n"})
        self.assert_fails("the test doesn't catch the bug")

    def test_listing_the_fix_as_support_is_a_failure(self):
        self.declare(DECLARED + "Support: slug.txt\n")
        self.assert_fails("the test doesn't catch the bug")

    def test_another_failure_before_the_fix_is_a_failure(self):
        self.declare(f"Test: {TEST}\nFails with: slug: got nothing\n")
        self.assert_fails("on the code before the fix the test failed for another reason: its output doesn't "
                          "contain `slug: got nothing`")

    def test_no_test_with_a_reason_passes_as_not_proven(self):
        self.declare("No test: the installer has no test runner\n")
        code, out, _ = self.run_gate()
        self.assertEqual(code, 0, out)
        self.assertIn("## Reproduction\nnot proven: the installer has no test runner\n", self.checks_md())

    def test_a_missing_or_empty_declaration_is_a_failure(self):
        self.declare("No test:\n")
        self.assert_fails("`No test:` in build.md's `## Reproduction` is empty")
        (self.dir / "build.md").unlink()
        self.assert_fails("build.md's `## Reproduction` must start with")

    def test_a_test_corrected_in_round_2_is_judged_as_corrected(self):
        self.commit(self.wt, {TEST: "exit 0\n"})
        self.assert_fails("the test doesn't catch the bug")
        self.commit(self.wt, {TEST: TEST_SH})
        self.set_job(round=2)
        self.assertEqual(self.run_gate()[0], 0)
        self.assertIn("- Reproduction: proven\n", self.checks_md(2))


class PathTest(GateReproductionCase):
    def test_only_files_the_branch_added_or_changed_are_accepted(self):
        (self.wt / "tests/link.sh").symlink_to("slug_test.sh")
        self.commit(self.wt, {"-x.sh": "exit 0\n"})
        plain, regular = "isn't a plain path relative to the repo root", "isn't a regular file committed on the branch"
        for path, why in ((str(self.wt / TEST), plain), ("../x.sh", plain), (f"./{TEST}", plain), ("-x.sh", plain),
                          ("tests/link.sh", regular), ("tests", regular), ("tests/none.sh", regular),
                          ("tests/*.sh", regular), ("old_test.sh", "isn't added or modified by the branch")):
            with self.subTest(path=path):
                self.declare(f"Test: {path}\nFails with: x\n")
                self.assert_fails(f"`{path}` in build.md's `## Reproduction` {why}")

    def test_support_paths_are_checked_too(self):
        self.declare(f"{DECLARED}Support: old_test.sh\n")
        self.assert_fails("`old_test.sh` in build.md's `## Reproduction` isn't added or modified by the branch")


class RunTest(GateReproductionCase):
    def test_a_run_over_the_limit_is_killed_with_its_children(self):
        pid_file = self.project.home / "child.pid"
        self.write_script("reproduce.sh", f"sleep 60 &\necho $! > '{pid_file}'\necho started\nwait\n")
        with mock.patch.object(self.gate.reproduction, "LIMIT_SECONDS", 1):
            text = self.assert_fails("the branch run timed out after")
        self.assertIn("Branch run: killed at the time limit.", text)
        self.assertIn("started", text)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pid_file.read_text()), 0)

    def test_a_base_run_over_the_limit_is_a_failure(self):
        self.commit(self.wt, {TEST: '[ "$(cat slug.txt)" = a-b ] || sleep 60\n'})
        with mock.patch.object(self.gate.reproduction, "LIMIT_SECONDS", 2):
            self.assert_fails("the base run timed out after")

    def test_a_background_process_does_not_hold_the_gate(self):
        self.write_script("reproduce.sh", "sleep 60 &\n" + REPRODUCE_SH)
        self.assertEqual(self.run_gate()[0], 0)

    def test_neither_run_sees_agent_credentials_or_stop_hook_variables(self):
        self.write_script("reproduce.sh", 'echo "env: ${CLAUDE_CODE_OAUTH_TOKEN-unset} ${OPENAI_API_KEY-unset} '
                                          '${FACTORY_CHANGED_PATHS-unset}"\n' + REPRODUCE_SH)
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_OAUTH_TOKEN": "t", "OPENAI_API_KEY": "k",
                                          "FACTORY_CHANGED_PATHS": "x"}):
            self.assertEqual(self.run_gate()[0], 0)
        log = (self.dir / "round-1/reproduction.log").read_text()
        self.assertEqual(log.count("env: unset unset unset"), 2)

    def test_leftovers_of_a_killed_run_are_replaced(self):
        git(self.project.repo, "worktree", "add", "-q", "--detach",
            str(self.worktrees / f"{self.job_id}.repro-head"), "origin/main")
        (self.worktrees / f"{self.job_id}.repro-base").mkdir()
        (self.worktrees / f"{self.job_id}.repro-base" / "slug.txt").write_text("a-b\n")
        self.assertEqual(self.run_gate()[0], 0)
        self.assert_no_checkouts()

    def test_a_git_failure_stops_the_gate_without_a_verdict(self):
        real = self.gate.reproduction.git

        def broken(cwd, *args):
            if args[:2] == ("worktree", "add"):
                raise self.gate.reproduction.GitError("`git worktree add` failed: disk full")
            return real(cwd, *args)

        with mock.patch.object(self.gate.reproduction, "git", broken):
            code, _, err = self.run_gate()
        self.assertEqual(code, 2)
        self.assertIn("gate: the reproduction check couldn't run: `git worktree add` failed: disk full", err)
        self.assertFalse((self.dir / "round-1/checks.md").exists())


class WhichJobsTest(GateReproductionCase):
    def assert_not_checked(self, *args, name="checks.md"):
        with mock.patch.object(self.gate.reproduction, "prove", side_effect=AssertionError("proved")):
            code, out, _ = self.run_gate(*args)
        self.assertEqual(code, 0, out)
        self.assertNotIn("eproduction", out + (self.dir / "round-1" / name).read_text())

    def test_features_planned_jobs_and_merges_are_not_checked(self):
        self.assert_not_checked("--merge", name="merge-checks.md")
        self.set_job(planned=True)
        self.assert_not_checked()
        self.set_job(planned=False, intake={"kind": "feature"})
        self.assert_not_checked()
        self.set_job(intake=None)
        self.assert_not_checked()

    def test_an_install_without_the_script_is_not_checked(self):
        (self.factory / "reproduce.sh").unlink()
        self.assert_not_checked()

    def test_a_gate_that_already_failed_does_not_run_it(self):
        self.write_script("checks.sh", "exit 3\n")
        with mock.patch.object(self.gate.reproduction, "prove", side_effect=AssertionError("proved")):
            code, _, _ = self.run_gate()
        self.assertEqual(code, 1)
        self.assertIn("## Reproduction\nNot run: the gate had already failed.\n", self.checks_md())


if __name__ == "__main__":
    unittest.main()
````

- [ ] **Step 2: Run them to make sure they fail**

Run: `cd tests && python3 -m unittest test_gate_reproduction`

Expected: `FAILED`, with `AttributeError: module 'gate_…' has no attribute
'reproduction'` and verdict tests that got `GATE: PASS`.

- [ ] **Step 3: Add the path rules and the two runs to the library**

````diff
diff --git a/plugin/vendor/factory/factory/lib/reproduction.py b/plugin/vendor/factory/factory/lib/reproduction.py
index 33c99bb..b83ffee 100644
--- a/plugin/vendor/factory/factory/lib/reproduction.py
+++ b/plugin/vendor/factory/factory/lib/reproduction.py
@@ -6,17 +6,30 @@ version of the code, each in its own throwaway worktree: build output left from
 old code look fixed.
 """
 
+import os
 import re
+import shutil
+import signal
+import subprocess
+import tempfile
+from pathlib import Path, PurePosixPath
 from typing import NamedTuple
 
+LIMIT_SECONDS = 600  # per run
+TAIL = 40
 KEYS = ("Test", "Support", "Fails with", "No test")
 LINE = re.compile(rf"({'|'.join(KEYS)}):(.*)")
+FILE_MODES = ("100644", "100755")  # git's modes for regular files, not symlinks or submodules
 
 
 class Invalid(Exception):
     """The builder's declaration can't be used; the message names the line or path to fix."""
 
 
+class GitError(Exception):
+    """git or the disk failed: the factory's problem, not the builder's."""
+
+
 class Declaration(NamedTuple):
     tests: tuple = ()
     support: tuple = ()
@@ -24,6 +37,25 @@ class Declaration(NamedTuple):
     no_test: str = ""
 
 
+class Run(NamedTuple):
+    title: str
+    code: object  # the exit code, or None when the run was killed at LIMIT_SECONDS
+    output: str
+
+
+class Result(NamedTuple):
+    passed: bool
+    verdict: str
+    runs: tuple = ()
+
+
+def git(cwd, *args):
+    res = subprocess.run(["git", "--literal-pathspecs", *args], cwd=cwd, capture_output=True, text=True)
+    if res.returncode != 0:
+        raise GitError(f"`git {' '.join(args)}` failed: {res.stderr.strip()}")
+    return res.stdout
+
+
 # ---- The declaration --------------------------------------------------------
 
 
@@ -59,3 +91,128 @@ def parse(build_md):
         raise Invalid(f"build.md's `## Reproduction` needs exactly one `Fails with:` line, "
                       f"not {len(values['Fails with'])}")
     return Declaration(values["Test"], values["Support"], values["Fails with"][0])
+
+
+def check_path(worktree, base, commit, path):
+    """Refuse anything but a regular file the branch added or modified. A leading `-` would reach
+    reproduce.sh as an option."""
+    plain = PurePosixPath(path)
+    if plain.is_absolute() or ".." in plain.parts or str(plain) != path or path.startswith("-"):
+        raise Invalid(f"`{path}` in build.md's `## Reproduction` isn't a plain path relative to the repo root")
+    entry = git(worktree, "ls-tree", "-z", commit, "--", path)
+    if entry.split(" ", 1)[0] not in FILE_MODES:
+        raise Invalid(f"`{path}` in build.md's `## Reproduction` isn't a regular file committed on the branch")
+    if not git(worktree, "diff", "--name-only", "--no-renames", base, commit, "--", path):
+        raise Invalid(f"`{path}` in build.md's `## Reproduction` isn't added or modified by the branch")
+
+
+# ---- The two runs -----------------------------------------------------------
+
+
+def remove_checkout(repo, path):
+    """Delete a throwaway worktree, whole or half-made; nothing to do when there is none."""
+    try:
+        if path.exists():
+            shutil.rmtree(path)
+    except OSError as exc:
+        raise GitError(f"can't remove {path}: {exc}")
+    if f"worktree {path}" in git(repo, "worktree", "list", "--porcelain").splitlines():
+        git(repo, "worktree", "remove", "--force", str(path))
+
+
+def kill_group(proc):
+    try:
+        os.killpg(proc.pid, signal.SIGKILL)
+    except (ProcessLookupError, PermissionError):  # nothing left; macOS says EPERM for one already exiting
+        pass
+
+
+def run_script(script, tests, cwd, env):
+    """(exit code or None on timeout, output). Output goes to a file: a process the test left behind would
+    hold a pipe open past the limit. Whatever the script started is killed before its checkout is removed."""
+    with tempfile.TemporaryFile() as out:
+        proc = subprocess.Popen(["bash", str(script), *tests], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
+                                stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
+        try:
+            code = proc.wait(timeout=LIMIT_SECONDS)
+        except subprocess.TimeoutExpired:
+            code = None
+        finally:
+            kill_group(proc)
+            proc.wait()
+        out.seek(0)
+        return code, out.read().decode("utf-8", "replace")
+
+
+def run_at(repo, path, commit, declared, script, env, files_from=None):
+    """reproduce.sh on `commit` in a throwaway worktree at `path`, with the declared files taken from
+    `files_from` when given."""
+    remove_checkout(repo, path)
+    try:
+        git(repo, "worktree", "add", "-q", "--detach", str(path), commit)
+        if files_from:
+            git(path, "checkout", "-q", files_from, "--", *declared.tests, *declared.support)
+        return run_script(script, declared.tests, path, env)
+    finally:
+        remove_checkout(repo, path)
+
+
+def timed_out(title):
+    return Result(False, f"the {title} timed out after {LIMIT_SECONDS // 60} minutes")
+
+
+def prove(worktree, commit, base_ref, build_md, checkouts, script, env):
+    """The Result for the job whose branch is at `commit` in `worktree`. `checkouts` is the path prefix of the
+    two throwaway worktrees. Raises GitError when the check itself couldn't run."""
+    base = git(worktree, "merge-base", base_ref, commit).strip()
+    try:
+        declared = parse(build_md)
+        for path in (*declared.tests, *declared.support):
+            check_path(worktree, base, commit, path)
+    except Invalid as exc:
+        return Result(False, str(exc))
+    if declared.no_test:
+        return Result(True, f"not proven: {declared.no_test}")
+
+    checkouts = Path(checkouts).resolve()
+    head_path, base_path = (checkouts.with_name(f"{checkouts.name}.repro-{side}") for side in ("head", "base"))
+
+    code, output = run_at(worktree, head_path, commit, declared, script, env)
+    runs = (Run("Branch run", code, output),)
+    if code is None:
+        return timed_out("branch run")._replace(runs=runs)
+    if code != 0:
+        return Result(False, "the test doesn't pass in a fresh checkout of the branch", runs)
+
+    code, output = run_at(worktree, base_path, base, declared, script, env, files_from=commit)
+    runs += (Run("Base run", code, output),)
+    if code is None:
+        return timed_out("base run")._replace(runs=runs)
+    if code == 0:
+        return Result(False, "the test doesn't catch the bug: it passes on the code before the fix", runs)
+    if declared.fails_with not in output:
+        return Result(False, "on the code before the fix the test failed for another reason: its output "
+                             f"doesn't contain `{declared.fails_with}`", runs)
+    return Result(True, "proven", runs)
+
+
+# ---- What the gate writes ---------------------------------------------------
+
+
+def run_text(run, tail=None):
+    how = "killed at the time limit" if run.code is None else f"exit {run.code}"
+    lines = run.output.rstrip().splitlines()
+    return f"{run.title}: {how}", "\n".join(lines[-tail:] if tail else lines)
+
+
+def section_md(result):
+    """The body of checks.md's `## Reproduction`: the verdict on the first line, then each run's tail."""
+    parts = [result.verdict if result.passed else f"FAILED: {result.verdict}"]
+    for run in result.runs:
+        head, text = run_text(run, TAIL)
+        parts.append(f"{head}. Last {TAIL} lines of reproduction.log's part:\n\n```\n{text}\n```")
+    return "\n\n".join(parts)
+
+
+def log_text(result):
+    return "\n".join("== {} ==\n{}\n".format(*run_text(run)) for run in result.runs)
````

- [ ] **Step 4: Call it from the gate**

`project_env` is the filter `run_checks` already had, now shared by both
scripts. `die` exits 2, which is not a gate verdict, so a git failure never
counts against the builder.

````diff
diff --git a/plugin/vendor/factory/factory/bin/gate b/plugin/vendor/factory/factory/bin/gate
index 21251a0..cc8a61b 100755
--- a/plugin/vendor/factory/factory/bin/gate
+++ b/plugin/vendor/factory/factory/bin/gate
@@ -13,6 +13,11 @@ branch modifies or deletes a file matching config.json `protected_paths`
 (fnmatch patterns, where `*` also matches `/`). Adding new files is fine.
 For a planned job it also fails when the branch modifies the spec or plan the
 job was planned from (`plan_paths` in job.json).
+
+For a bug job, `gate <job-id>` also proves the reproduction test named in
+build.md, once everything else passed: factory/reproduce.sh must pass on the
+branch and fail on the code before the fix (lib/reproduction.py). Without that
+script, and for planned jobs, nothing is proven.
 """
 
 import fnmatch
@@ -29,11 +34,13 @@ sys.path.insert(0, str(FACTORY / "lib"))
 sys.dont_write_bytecode = True  # __pycache__ in factory/lib would make the checkout dirty
 
 import layout  # noqa: E402
+import reproduction  # noqa: E402
 import runtimes  # noqa: E402
 
 REPO = layout.repo_of(HOME)
 CONFIG = json.loads((FACTORY / "config.json").read_text())
 CHECKS = FACTORY / "checks.sh"
+REPRODUCE = FACTORY / "reproduce.sh"
 TAIL = 80
 # Checks run project code, so they never see any agent CLI's credentials.
 SECRET_ENV = runtimes.credential_vars(CONFIG)
@@ -99,13 +106,33 @@ def secret_scan(job_id):
     return hits
 
 
+def project_env():
+    """The environment for the project's scripts, checks.sh and reproduce.sh."""
+    return {k: v for k, v in os.environ.items() if k not in SECRET_ENV and k not in HOOK_ONLY_ENV}
+
+
 def run_checks(worktree):
     start = time.monotonic()
-    env = {k: v for k, v in os.environ.items() if k not in SECRET_ENV and k not in HOOK_ONLY_ENV}
-    res = subprocess.run(["bash", str(CHECKS)], cwd=worktree, capture_output=True, text=True, env=env)
+    res = subprocess.run(["bash", str(CHECKS)], cwd=worktree, capture_output=True, text=True, env=project_env())
     return res.returncode, res.stdout + res.stderr, int(time.monotonic() - start)
 
 
+def needs_reproduction(job, merge):
+    """A bug job's test is proven in every round, but not again at the merge: the base may hold the fix by then."""
+    is_bug = (job.get("intake") or {}).get("kind") == "bug"
+    return is_bug and not job.get("planned") and not merge and REPRODUCE.is_file()
+
+
+def reproduce(job, commit):
+    build = FACTORY / "jobs" / job["id"] / "build.md"
+    try:
+        return reproduction.prove(job["worktree"], commit, f"origin/{CONFIG['base_branch']}",
+                                  build.read_text() if build.exists() else "",
+                                  layout.worktrees_of(HOME) / job["id"], REPRODUCE, project_env())
+    except reproduction.GitError as exc:
+        die(f"the reproduction check couldn't run: {exc}")
+
+
 def gate(job_id, merge):
     job = json.loads((FACTORY / "jobs" / job_id / "job.json").read_text())
     worktree = job["worktree"]
@@ -117,7 +144,16 @@ def gate(job_id, merge):
     risky = risky_changes(worktree, CONFIG.get("risky_paths", []))
     secrets = secret_scan(job_id)
     code, log, seconds = run_checks(worktree)
-    verdict = "PASS" if code == 0 and not protected and not secrets else "FAIL"
+    passed = code == 0 and not protected and not secrets
+    proof, proof_md = None, ""
+    if needs_reproduction(job, merge):
+        proof_md = "Not run: the gate had already failed."
+        if passed:
+            proof = reproduce(job, commit)
+            passed = proof.passed
+            proof_md = reproduction.section_md(proof)
+            (round_dir / "reproduction.log").write_text(reproduction.log_text(proof))
+    verdict = "PASS" if passed else "FAIL"
     name = "merge-checks" if merge else "checks"
     (round_dir / f"{name}.log").write_text(log)
     tail = "\n".join(log.rstrip().splitlines()[-TAIL:])
@@ -126,6 +162,7 @@ def gate(job_id, merge):
         f"Protected paths: {'changed: ' + ', '.join(protected) if protected else 'none changed'}",
         f"Risky changes: {', '.join(risky) if risky else 'none'}",
         f"Secrets: {len(secrets)} found" if secrets else "Secrets: none found",
+        *([f"Reproduction: {proof_md.splitlines()[0]}"] if proof_md else []),
         f"Commit {commit[:7]}" + (", synced with the latest main before merging" if merge else ""),
     ]
     (round_dir / f"{name}.md").write_text(
@@ -137,10 +174,12 @@ def gate(job_id, merge):
         + ("\n".join(f"- {r}" for r in risky) if risky else "None.")
         + "\n\n## Secrets\n"
         + ("\n".join(f"- {s}" for s in secrets) if secrets else "None found.")
+        + (f"\n\n## Reproduction\n{proof_md}" if proof_md else "")
         + f"\n\n## checks.sh\nExit {code} in {seconds}s. Last {TAIL} lines of {name}.log:\n\n```\n{tail}\n```\n"
     )
     print(f"GATE: {verdict} ({job_id} round {job['round']}, checks.sh exit {code} in {seconds}s"
-          + (f", protected paths changed: {', '.join(protected)}" if protected else "") + ")")
+          + (f", protected paths changed: {', '.join(protected)}" if protected else "")
+          + (f", reproduction: {proof.verdict}" if proof else "") + ")")
     sys.exit(0 if verdict == "PASS" else 1)
 
 
````

- [ ] **Step 5: Run the tests again**

Run: `cd tests && python3 -m unittest test_gate_reproduction test_gate_env test_gate_plan_paths`

Expected: `OK` in about 25 seconds.

- [ ] **Step 6: Commit**

```bash
scripts/known-hashes
scripts/check --fast
git add plugin/vendor/factory/factory/lib/reproduction.py plugin/vendor/factory/factory/bin/gate
git commit -m "feat(vendor): prove bug tests in the gate"
git add tests/test_gate_reproduction.py plugin/vendor/known-hashes.json
git commit -m "test: cover the reproduction gate, refresh known hashes"
```

Expected: `scripts/check --fast` prints only `PASS` lines, and there are two new
commits.

---

### Task 3: The verdict in the PR evidence

**Files:**
- Modify: `plugin/vendor/factory/factory/bin/job` (`evidence_md`)
- Test: `tests/test_evidence.py`

- [ ] **Step 1: Write the failing test**

````diff
diff --git a/tests/test_evidence.py b/tests/test_evidence.py
index dc25b68..e9bd0ec 100644
--- a/tests/test_evidence.py
+++ b/tests/test_evidence.py
@@ -42,6 +42,17 @@ class EvidenceTest(BudgetCase):
         self.assertIn("of $25.00", text)
         self.assertIn("Closes #7", text)
 
+    def test_a_bug_job_shows_whether_its_test_was_proven(self):
+        self.in_review()
+        (self.d / "intake.md").write_text("DECISION: ACCEPT\nKIND: bug\nRISK: low\nSURFACES: none\n")
+        checks = self.d / "round-1" / "checks.md"
+        checks.write_text("GATE: PASS\nCOMMIT: abc\n\n## Reproduction\nnot proven: no runner, ask @ops\n\n"
+                          "## checks.sh\nok 1\n")
+        self.assertIn("### Reproduction\nnot proven: no runner, ask @\u200bops\n\n### Acceptance criteria",
+                      self.job.evidence_md(self.current()))
+        checks.write_text("GATE: PASS\nCOMMIT: abc\n\n## checks.sh\nok 1\n")
+        self.assertNotIn("### Reproduction", self.job.evidence_md(self.current()))
+
     def test_missing_files_give_explicit_lines(self):
         text = self.job.evidence_md(self.current())
         self.assertIn("### Files changed\nnone", text)
````

- [ ] **Step 2: Run it to make sure it fails**

Run: `cd tests && python3 -m unittest test_evidence`

Expected: one failure, `test_a_bug_job_shows_whether_its_test_was_proven`.

- [ ] **Step 3: Add the line**

The reason after `not proven:` is the builder's text, so it goes through
`defuse` like other agent text in the PR body.

````diff
diff --git a/plugin/vendor/factory/factory/bin/job b/plugin/vendor/factory/factory/bin/job
index 73c9b08..6516a91 100755
--- a/plugin/vendor/factory/factory/bin/job
+++ b/plugin/vendor/factory/factory/bin/job
@@ -1653,6 +1653,11 @@ def evidence_md(job, full=False, closes=True):
         lines = (round_dir(job) / "checks.md").read_text().splitlines()
         tail = clip(defuse("\n".join(lines[-EVIDENCE_TAIL:])))
         checks = "\n".join([defuse(lines[0]) if lines else "", "", fenced(tail)])
+    reproduction = []
+    if (job.get("intake") or {}).get("kind") == "bug" and checks != "not run":
+        # Only the gate writes this section, and only when the install can prove a bug's test.
+        proof = section(round_dir(job) / "checks.md", "Reproduction")
+        reproduction = ["", "### Reproduction", clip(defuse(proof.splitlines()[0]))] if proof else []
     planned = (f"{build_section('Plan tasks')}\n\nDeviations:\n{build_section('Deviations')}"
                if job.get("planned") else "not a planned job")
     reviews = "\n".join(f"- {r} — {v}" for r, v in sorted((job.get("reviews") or {}).items()))
@@ -1663,6 +1668,7 @@ def evidence_md(job, full=False, closes=True):
     sections = [
         "", "### Files changed", files or "none",
         "", "### Checks", checks,
+        *reproduction,
         "", "### Acceptance criteria", build_section("Acceptance criteria"),
         "", "### Plan tasks and deviations", planned,
         "", "### Reviews", reviews or "none",
````

- [ ] **Step 4: Run the tests again**

Run: `cd tests && python3 -m unittest test_evidence`

Expected: `OK`

- [ ] **Step 5: Commit**

```bash
scripts/known-hashes
scripts/check --fast
git add plugin/vendor/factory/factory/bin/job
git commit -m "feat(vendor): show the reproduction verdict in the PR evidence"
git add tests/test_evidence.py plugin/vendor/known-hashes.json
git commit -m "test: cover the reproduction evidence line, refresh known hashes"
```

Expected: `scripts/check --fast` prints only `PASS` lines, and there are two new
commits.

---

### Task 4: The prompts

**Files:**
- Modify: `plugin/vendor/factory/factory/agents/builder.md`, `plugin/vendor/factory/factory/agents/reviewer-code.md`,
  `plugin/vendor/factory/factory/agents/approver.md`
- Test: `tests/test_reproduction_wording.py`

- [ ] **Step 1: Write the failing tests**

````diff
diff --git a/tests/test_reproduction_wording.py b/tests/test_reproduction_wording.py
index f76de0e..f49a60a 100644
--- a/tests/test_reproduction_wording.py
+++ b/tests/test_reproduction_wording.py
@@ -31,6 +31,22 @@ class ReproductionWordingTest(unittest.TestCase):
         self.assertIn("That test fails on the code before the fix and passes after it", text)
         self.assertIn("don't invent a test harness", text)
 
+    def test_builder_declares_what_the_gate_runs(self):
+        text = words("builder.md")
+        for line in ("- `Test:` a test file to run", "- `Support:` a file the test needs",
+                     "- `Fails with:` one line of literal text", "- `No test: <reason>` alone"):
+            self.assertIn(line, text)
+        self.assertIn("Update the lines in every round that changes the test", text)
+        self.assertIn("## Reproduction Test: <path of the test file>", text)
+
+    def test_reviewer_and_approver_judge_what_the_gate_cannot(self):
+        code = words("reviewer-code.md")
+        self.assertIn("must describe the bug the issue reports, not text any failure prints", code)
+        self.assertIn("`No test:` reason must be true. Either problem is a CHANGES finding tagged `missing-test`",
+                      code)
+        self.assertIn("When `checks.md` says `not proven` under `## Reproduction`, the reason there is one you'd "
+                      "accept yourself", words("approver.md"))
+
 
 if __name__ == "__main__":
     unittest.main()
````

- [ ] **Step 2: Run them to make sure they fail**

Run: `cd tests && python3 -m unittest test_reproduction_wording`

Expected: two failures, the two new tests.

- [ ] **Step 3: Edit the prompts**

The approver needs no separate ESCALATE rule: it already escalates when any
line of its APPROVE list fails.

````diff
diff --git a/plugin/vendor/factory/factory/agents/approver.md b/plugin/vendor/factory/factory/agents/approver.md
index 4f5e5be..326cfb0 100644
--- a/plugin/vendor/factory/factory/agents/approver.md
+++ b/plugin/vendor/factory/factory/agents/approver.md
@@ -40,6 +40,8 @@ APPROVE only if all of these hold:
   you find convincing. Spot-check at least one criterion yourself.
 - The final round's `checks.md` says `GATE: PASS`, every review in it is
   `VERDICT: PASS`, and no Note in them describes a real problem.
+- When `checks.md` says `not proven` under `## Reproduction`, the reason there
+  is one you'd accept yourself.
 - The change stays inside intake's Scope.
 - When `plan.md` exists: every plan task is ticked in build.md's
   `## Plan tasks`, and every entry under `## Deviations` has a reason you'd
diff --git a/plugin/vendor/factory/factory/agents/builder.md b/plugin/vendor/factory/factory/agents/builder.md
index 90f8529..6fd018a 100644
--- a/plugin/vendor/factory/factory/agents/builder.md
+++ b/plugin/vendor/factory/factory/agents/builder.md
@@ -141,6 +141,25 @@ job fixes a bug, and you reproduce it before you fix it.
 - When the repo has no runnable test for that area, say so under
   `## Reproduction` and don't invent a test harness.
 
+Start that section with the lines the gate reads. It runs your test on the
+branch and again on the code before the fix, and fails the round unless the
+test passes on the first and fails on the second with the text you give:
+
+- `Test:` a test file to run, one line per file.
+- `Support:` a file the test needs that the code before the fix doesn't have,
+  such as a fixture, one line per file. Leave it out when there is none, and
+  never list the fix.
+- `Fails with:` one line of literal text from the failure before the fix that
+  shows the bug itself, such as the assertion message. Not text any failure
+  prints, such as `FAILED`.
+- `No test: <reason>` alone, instead of all three, when the area has no
+  runnable test.
+
+Write the paths bare, relative to the repo root. Each must be a file you
+committed on this branch, not a symlink. Give a test for a hang its own short
+timeout, so it fails with text. Update the lines in every round that changes
+the test.
+
 ## Test
 
 While you work, run only the tests that cover what you changed: the test files
@@ -225,9 +244,13 @@ The files changed and what each change does.
 2. [x] ...
 
 ## Reproduction
-Jobs whose spec.md has `## Reproduction` and no plan.md only: the reproduction
-test, the command you ran and its failing result before the fix. When the repo
-has no runnable test for that area, say so here.
+Test: <path of the test file>
+Support: <path of a file it needs, if any>
+Fails with: <text from the failure before the fix>
+
+Jobs whose spec.md has `## Reproduction` and no plan.md only: the lines above
+(or `No test: <reason>` alone), then the command you ran and its failing
+result before the fix.
 
 ## Plan tasks
 Planned jobs only: every task in plan.md, ticked when its commit is in.
diff --git a/plugin/vendor/factory/factory/agents/reviewer-code.md b/plugin/vendor/factory/factory/agents/reviewer-code.md
index f3c6efc..1e224fa 100644
--- a/plugin/vendor/factory/factory/agents/reviewer-code.md
+++ b/plugin/vendor/factory/factory/agents/reviewer-code.md
@@ -67,6 +67,12 @@ rewrites files, such as `--fix`.
   from the code it tests, or it only checks a mock. When the change relies on
   it and a fake of an outside tool behaves in a way nothing shows the real one
   does (no recording, docs or run), ask for that evidence in a finding.
+- **Reproduction** (only when `checks.md` has a `## Reproduction` section): the
+  gate already ran the test before and after the fix, so don't run it again.
+  Judge what it can't. `Fails with:` in build.md must describe the bug the
+  issue reports, not text any failure prints, such as `FAILED`, and a
+  `No test:` reason must be true. Either problem is a CHANGES finding tagged
+  `missing-test`.
 - **Plan** (only when `plan.md` exists): every task in it is done, each entry
   under build.md's `## Deviations` has a reason that keeps the task's intent,
   and the behaviour each task adds has a test. A missing task, an unexplained
````

- [ ] **Step 4: Run the tests again**

Run: `cd tests && python3 -m unittest test_reproduction_wording`

Expected: `Ran 5 tests`, `OK`

- [ ] **Step 5: Commit**

```bash
scripts/known-hashes
scripts/check --fast
git add plugin/vendor/factory/factory/agents
git commit -m "feat(vendor): tell the builder, reviewer and approver about the reproduction gate"
git add tests/test_reproduction_wording.py plugin/vendor/known-hashes.json
git commit -m "test: cover the reproduction prompts, refresh known hashes"
```

Expected: `scripts/check --fast` prints only `PASS` lines, and there are two new
commits.

---

### Task 5: Protect the script, and warn when it is missing

**Files:**
- Modify: `plugin/vendor/factory/factory/runner-settings.json`, `plugin/vendor/factory/factory/bin/doctor`
- Test: `tests/test_runner.py`, `tests/test_doctor.py`

- [ ] **Step 1: Write the failing tests**

````diff
diff --git a/tests/test_doctor.py b/tests/test_doctor.py
index 3ea28b6..cc89f03 100644
--- a/tests/test_doctor.py
+++ b/tests/test_doctor.py
@@ -567,6 +567,11 @@ class DoctorHomeTest(unittest.TestCase):
         self.assertIn("WARN", out)
         self.assertIn("factory-checks.yml doesn't run: python3 -m unittest", out)
 
+    def test_a_missing_reproduce_script_is_a_warning(self):
+        self.assertIn("WARN reproduce: no factory/reproduce.sh, so the gate doesn't prove", self.doctor().stdout)
+        (self.home / "factory/reproduce.sh").write_text("exit 0\n")
+        self.assertIn("PASS reproduce", self.doctor().stdout)
+
     def test_legacy_copy_left_in_the_repo_is_a_warning(self):
         (self.p.root / "factory/bin").mkdir(parents=True)
         (self.p.root / "factory/bin/job").write_text("")
diff --git a/tests/test_runner.py b/tests/test_runner.py
index cc9823a..35dcca4 100644
--- a/tests/test_runner.py
+++ b/tests/test_runner.py
@@ -460,7 +460,7 @@ class SecurityTest(RunnerCase):
         for tool in ("Edit", "Write"):
             for path in ("./.git/**", "./factory/bin/**", "./factory/lib/**", "./factory/agents/**",
                          "./factory/jobs/*/job.json", "./factory/runner-settings.json",
-                         "./factory/config.json", "./factory/checks.sh", "./.claude/**",
+                         "./factory/config.json", "./factory/checks.sh", "./factory/reproduce.sh", "./.claude/**",
                          "~/.ssh/**", "~/.claude/**", "~/Library/LaunchAgents/**",
                          "~/.config/systemd/user/**", "~/.config/factory/**"):
                 self.assertIn(f"{tool}({path})", deny)
````

- [ ] **Step 2: Run them to make sure they fail**

Run: `cd tests && python3 -m unittest test_runner.SecurityTest test_doctor.DoctorHomeTest`

Expected: two failures,
`test_settings_deny_edits_to_git_and_the_runner_s_own_files` and
`test_a_missing_reproduce_script_is_a_warning`.

- [ ] **Step 3: Add the deny rules and the doctor check**

````diff
diff --git a/plugin/vendor/factory/factory/bin/doctor b/plugin/vendor/factory/factory/bin/doctor
index f087bfa..1cb5967 100755
--- a/plugin/vendor/factory/factory/bin/doctor
+++ b/plugin/vendor/factory/factory/bin/doctor
@@ -573,6 +573,13 @@ def check_checks():
     return [fail(f"factory/checks.sh exited {res.returncode}; last lines:")] + [fail(line) for line in tail]
 
 
+def check_reproduce():
+    if (FACTORY / "reproduce.sh").is_file():
+        return []
+    return [warn("no factory/reproduce.sh, so the gate doesn't prove that a bug's test fails before the fix; "
+                 "INSTALL.md in the plugin's vendor/factory says how to write one")]
+
+
 def check_legacy_copy():
     if IS_HOME and (REPO / "factory" / "bin" / "job").exists():
         return [warn("an old factory/ is still in the repo; run /factory-update to finish the move")]
@@ -630,6 +637,7 @@ CHECKS = [
     ("agents-md", check_agents_md),
     ("labels", check_labels),
     ("paused", check_paused),
+    ("reproduce", check_reproduce),
     ("legacy-copy", check_legacy_copy),
     ("ci-drift", check_ci_drift),
     ("runner-pin", check_runner_pin),
diff --git a/plugin/vendor/factory/factory/runner-settings.json b/plugin/vendor/factory/factory/runner-settings.json
index d4bd4a8..4f8e38f 100644
--- a/plugin/vendor/factory/factory/runner-settings.json
+++ b/plugin/vendor/factory/factory/runner-settings.json
@@ -33,6 +33,8 @@
       "Write(./factory/config.json)",
       "Edit(./factory/checks.sh)",
       "Write(./factory/checks.sh)",
+      "Edit(./factory/reproduce.sh)",
+      "Write(./factory/reproduce.sh)",
       "Edit(./.claude/**)",
       "Write(./.claude/**)",
       "Edit(~/.ssh/**)",
````

- [ ] **Step 4: Run the tests again**

Run: `cd tests && python3 -m unittest test_runner.SecurityTest test_doctor.DoctorHomeTest`

Expected: `OK`

- [ ] **Step 5: Commit**

```bash
scripts/known-hashes
scripts/check --fast
git add plugin/vendor/factory/factory/runner-settings.json plugin/vendor/factory/factory/bin/doctor
git commit -m "feat(vendor): protect reproduce.sh and warn when it is missing"
git add tests/test_runner.py tests/test_doctor.py plugin/vendor/known-hashes.json
git commit -m "test: cover the reproduce.sh rules, refresh known hashes"
```

Expected: `scripts/check --fast` prints only `PASS` lines, and there are two new
commits.

---

### Task 6: Install, move, uninstall and docs

**Files:**
- Modify: `plugin/vendor/factory/INSTALL.md`, `plugin/tools/factory-migrate`,
  `plugin/skills/factory-install/SKILL.md`,
  `plugin/skills/factory-uninstall/SKILL.md`, `plugin/skills/factory/SKILL.md`,
  `plugin/README.md`
- Test: `tests/test_factory_migrate.py`, `tests/test_factory_uninstall_skill.py`

- [ ] **Step 1: Write the failing tests**

````diff
diff --git a/tests/test_factory_migrate.py b/tests/test_factory_migrate.py
index c257bde..5a8b673 100644
--- a/tests/test_factory_migrate.py
+++ b/tests/test_factory_migrate.py
@@ -70,6 +70,13 @@ class MigrateTest(MigrateBase):
         self.assertNotIn(".worktrees", (self.p.root / ".gitignore").read_text())
         self.assertEqual(git(self.p.root, "log", "--oneline").count("\n"), 1, "never commits")
 
+    def test_the_project_s_reproduce_script_moves_too(self):
+        self.p.write("factory/reproduce.sh", "exit 0  # ours\n")
+        self.p.commit_all("add reproduce.sh")
+        res = self.migrate()
+        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
+        self.assertEqual((self.target() / "factory/reproduce.sh").read_text(), "exit 0  # ours\n")
+
     def test_refuses_while_a_job_worktree_exists(self):
         (self.p.root / ".worktrees/001-a").mkdir(parents=True)
         res = self.migrate()
diff --git a/tests/test_factory_uninstall_skill.py b/tests/test_factory_uninstall_skill.py
index 7e59a12..4bcd739 100644
--- a/tests/test_factory_uninstall_skill.py
+++ b/tests/test_factory_uninstall_skill.py
@@ -38,6 +38,7 @@ class HomeStepsTest(unittest.TestCase):
         history = step(5)
         archive = history.index('mv "$HOME_DIR/factory/jobs"/* "$HOME_DIR/jobs-archive"/')
         self.assertLess(history.index('"$HOME_DIR/jobs-archive/checks.sh"'), archive)
+        self.assertLess(history.index('"$HOME_DIR/jobs-archive/reproduce.sh"'), archive)
         self.assertLess(archive, history.index('delete `"$HOME_DIR/factory"`'))
         self.assertIn("still holds anything", history)
         self.assertIn("nothing else in `$HOME_DIR`", " ".join(history.split()))
````

- [ ] **Step 2: Run them to make sure they fail**

Run: `cd tests && python3 -m unittest test_factory_migrate test_factory_uninstall_skill`

Expected: two errors, the new migration test (`FileNotFoundError`) and
`test_archives_the_jobs_before_deleting_the_home_copy`.

- [ ] **Step 3: Carry the script when an old install moves**

````diff
diff --git a/plugin/tools/factory-migrate b/plugin/tools/factory-migrate
index 4e744a5..a2d3089 100755
--- a/plugin/tools/factory-migrate
+++ b/plugin/tools/factory-migrate
@@ -39,7 +39,8 @@ sys.path.insert(0, str(TOOLS))
 import factory_home  # noqa: E402
 from factory_files import FILES, vendor_dir  # noqa: E402
 
-CARRIED = ("factory/config.json", "factory/checks.sh", "factory/runner-settings.json", "factory/manifest.json")
+CARRIED = ("factory/config.json", "factory/checks.sh", "factory/reproduce.sh", "factory/runner-settings.json",
+           "factory/manifest.json")
 ARCHIVE = Path("jobs-archive") / "from-repo"
 SET_ASIDE = "factory-set-aside"
 IGNORED = ("/factory/jobs/", "/.worktrees/", "factory/jobs/", ".worktrees/")
````

- [ ] **Step 4: Tell installers how to write it**

`INSTALL.md` is vendored; the skill refers to its steps.

````diff
diff --git a/plugin/skills/factory-install/SKILL.md b/plugin/skills/factory-install/SKILL.md
index 5863f30..08c732e 100644
--- a/plugin/skills/factory-install/SKILL.md
+++ b/plugin/skills/factory-install/SKILL.md
@@ -94,8 +94,8 @@ Read `$VENDOR/INSTALL.md` and follow it, with these changes:
   home and isn't committed), so `/factory-update` can tell your adaptations
   from upstream changes later.
 
-- **Every later step that edits `factory/config.json`, `factory/checks.sh` or
-  `factory/runner-settings.json`:** edit `"$FACTORY_HOME/factory/<file>"`.
+- **Every later step that edits `factory/config.json`, `factory/checks.sh`,
+  `factory/reproduce.sh` or `factory/runner-settings.json`:** edit `"$FACTORY_HOME/factory/<file>"`.
 
 - **Step 2 (Adapt), labels:** also create the planned, learning, digest,
   revert, risk-ok and rejected labels:
@@ -242,7 +242,9 @@ Read `$VENDOR/INSTALL.md` and follow it, with these changes:
   It must exit 0. It checks the config, agent frontmatter (the builder's
   `tools` includes `Skill`, which is expected), files and permissions,
   the plugin's Stop hook, `CLAUDE.md`, the labels and
-  `checks.sh`. Report any `WARN` lines to your human partner.
+  `checks.sh`. Report any `WARN` lines to your human partner. If you wrote
+  `reproduce.sh`, also run it on one existing test file, as upstream's list
+  says.
 - **Step 4 (Hand over):** don't commit. Show `git status`: only `AGENTS.md`,
   `CLAUDE.md` and the CI workflow should appear. Show the diff, suggest the message
   `chore: install software factory`, and let them commit and push. Print the
diff --git a/plugin/vendor/factory/INSTALL.md b/plugin/vendor/factory/INSTALL.md
index ce441e7..95385b7 100644
--- a/plugin/vendor/factory/INSTALL.md
+++ b/plugin/vendor/factory/INSTALL.md
@@ -102,6 +102,24 @@ paths one per line. An empty or unset `FACTORY_CHANGED_PATHS` means "run
 everything" (a deletion, an odd path or an earlier failure empties it). A
 `checks.sh` that ignores both variables behaves exactly as before.
 
+**`<factory home>/factory/reproduce.sh`.** Write it when the project has a test
+runner that accepts file paths; otherwise skip it and say so. For a bug, the
+gate calls it with the paths of the builder's test files, once on the branch
+and once on the code before the fix, and fails the round unless the test
+passes on the first and fails on the second. Each run is a fresh checkout and
+its working directory, so the script installs what the checkout needs, then
+runs only the files in `"$@"`. It must be non-interactive, exit non-zero when
+a test fails, and finish in 10 minutes. For Python's `unittest`:
+
+```bash
+#!/usr/bin/env bash
+set -euo pipefail
+python3 -m unittest "$@"
+```
+
+A Node project would run `npm ci --prefer-offline` first, then its runner,
+such as `npx vitest run "$@"`. `/factory-update` never touches this file.
+
 **`<factory home>/factory/config.json`.**
 
 - `base_branch`: the default branch.
@@ -179,12 +197,14 @@ gh label create factory:rejected --color BFD4F2 --description "The factory rejec
 1. In the project root, on the current branch, `bash "$FACTORY_HOME/factory/checks.sh"` exits 0.
    If it fails there, the factory can never pass a job: fix the
    script (not the project) or tell the user what's broken.
-2. `"$FACTORY_HOME/factory/bin/job" queue` runs without an error.
-3. Each file in `$FACTORY_HOME/factory/agents/` has only these frontmatter
+2. If you wrote `reproduce.sh`: `bash "$FACTORY_HOME/factory/reproduce.sh" <one existing test file>`
+   in the project root exits 0.
+3. `"$FACTORY_HOME/factory/bin/job" queue` runs without an error.
+4. Each file in `$FACTORY_HOME/factory/agents/` has only these frontmatter
    keys: `name`, `description` and `access` (`read` or `write`). No agent sets
    `model`: `factory/config.json` does, at spawn time.
-4. `python3 -m json.tool "$FACTORY_HOME/factory/config.json"` succeeds.
-5. `git status --porcelain --untracked-files=all` in the project lists only
+5. `python3 -m json.tool "$FACTORY_HOME/factory/config.json"` succeeds.
+6. `git status --porcelain --untracked-files=all` in the project lists only
    the AGENTS.md section (and `CLAUDE.md`, CI workflow) you added, nothing
    from the factory home.
 
````

- [ ] **Step 5: Archive it on uninstall**

Old in-repo installs need nothing: that path deletes only files on the
installed list, and `reproduce.sh` isn't on it.

````diff
diff --git a/plugin/skills/factory-uninstall/SKILL.md b/plugin/skills/factory-uninstall/SKILL.md
index a41d50b..f4d687c 100644
--- a/plugin/skills/factory-uninstall/SKILL.md
+++ b/plugin/skills/factory-uninstall/SKILL.md
@@ -45,7 +45,10 @@ in Claude Code. Don't download it yourself.
    and `$HOME_DIR/repo.json`; the jobs are kept. If
    `"$HOME_DIR/factory/checks.sh"` differs from
    `"$VENDOR/factory/checks.sh"`, it holds the project's own checks: copy it
-   to `"$HOME_DIR/jobs-archive/checks.sh"` first and say so. Then:
+   to `"$HOME_DIR/jobs-archive/checks.sh"` first and say so. Copy
+   `"$HOME_DIR/factory/reproduce.sh"`, when there is one, to
+   `"$HOME_DIR/jobs-archive/reproduce.sh"` too: it is always the project's
+   own. Then:
 
    ```bash
    mkdir -p "$HOME_DIR/jobs-archive" && mv "$HOME_DIR/factory/jobs"/* "$HOME_DIR/jobs-archive"/ 2>/dev/null || true
````

- [ ] **Step 6: Update the user docs**

````diff
diff --git a/plugin/README.md b/plugin/README.md
index bc0a930..ef67a53 100644
--- a/plugin/README.md
+++ b/plugin/README.md
@@ -108,7 +108,7 @@ agents.
    | intake | `intake` agent | Decides whether the issue is worth building and how risky it is, and marks whether it reports a bug. If the work would add a dependency or change a `risky_paths` or `protected_paths` file, and the issue's `## Pre-approved by the author` list doesn't cover it, intake asks one numbered question per trigger before any build. Planned issues skip this; their plan is used as written. |
    | spec | `spec-writer` agent | Turns the issue into testable acceptance criteria; bug specs include how to reproduce the bug (skipped for planned issues). |
    | build | `builder` agent | Implements the work in its own git worktree, test-first, and opens a draft PR. For a bug, the first commit is a test that reproduces it. |
-   | gate | `$FACTORY/bin/gate` | Runs your `$FACTORY/checks.sh` (tests, lint, build). Code, not a model, decides pass or fail. |
+   | gate | `$FACTORY/bin/gate` | Runs your `$FACTORY/checks.sh` (tests, lint, build). For a bug, with a `$FACTORY/reproduce.sh`, it also runs the new test on the code before the fix, where it must fail. Code, not a model, decides pass or fail. |
    | review | reviewer agents | A code reviewer always; UX, UI and security reviewers when the change touches those areas. |
    | approve | `approver` agent | Merges what it would merge itself, or escalates the PR to you. |
 
@@ -392,7 +392,7 @@ strip from `$FACTORY/jobs/report.json`.
 When the plugin is newer than a project's factory, Claude offers
 `/factory-update` at the start of a session. It copies files you haven't
 changed in the factory home, adds new config keys while keeping your values,
-never touches `$FACTORY/checks.sh`, and asks you about any file both you and
+never touches `$FACTORY/checks.sh` or `$FACTORY/reproduce.sh`, and asks you about any file both you and
 the plugin changed.
 
 ### Moving an older install
@@ -540,6 +540,7 @@ Keychain item holding its token. See below.
 | File | What it is |
 |---|---|
 | `$FACTORY/checks.sh` | Your project's checks. Must exit non-zero on any failure. |
+| `$FACTORY/reproduce.sh` | Optional. Runs the test files it is given, in a fresh checkout. With it, the gate proves that a bug's test fails before the fix; without it, that check is skipped. |
 | `$FACTORY/runner-settings.json` | Sandbox and permission rules for every agent the factory starts. Add your package registries to `sandbox.network.allowedDomains`. |
 | `$FACTORY/agents/reviewer-*.md` | Reviewer checklists, tailored at install. |
 | `AGENTS.md` | Setup and validation commands every agent reads. |
diff --git a/plugin/skills/factory/SKILL.md b/plugin/skills/factory/SKILL.md
index 67d1310..82e26fd 100644
--- a/plugin/skills/factory/SKILL.md
+++ b/plugin/skills/factory/SKILL.md
@@ -46,6 +46,7 @@ worktree           → factory/<job-id> from origin/<base>, in <home>/worktrees/
 spec-writer        → spec.md
 builder            → commits; the first push opens a draft PR "Closes #<n>"
 gate (script)      → checks.sh; FAIL → builder gets the log, no reviewers spawned
+                     a bug's test must also fail on the code before the fix (needs reproduce.sh)
                      FAIL, once per job when failed gates reach advisor.gate_failures:
                      the advisor writes advice.md before the builder's next round
 reviewers (routed) → parallel, all finish first; CHANGES → builder → gate → reviewers
@@ -69,6 +70,7 @@ through the scripts. `<home>` is the factory home found above (`$HOME_DIR`);
 ```
 <home>/factory/config.json                     concurrency, rounds, labels, routing, prices
 <home>/factory/checks.sh                       the repo's checks; the gate runs it
+<home>/factory/reproduce.sh                    optional; runs given test files, so the gate can prove a bug's test
 <home>/factory/bin/job                         the only writer of job.json
 <home>/factory/bin/gate                        runs checks.sh in a worktree → round-N/checks.md
 <home>/factory/bin/route                       risk + surfaces → every agent's model and effort
@@ -81,6 +83,7 @@ through the scripts. `<home>` is the factory home found above (`$HOME_DIR`);
 <home>/factory/jobs/<job-id>/spec.md
 <home>/factory/jobs/<job-id>/build.md
 <home>/factory/jobs/<job-id>/round-<N>/checks.md        the gate's verdict for round N
+<home>/factory/jobs/<job-id>/round-<N>/reproduction.log  a bug job's test runs, on the branch and before the fix
 <home>/factory/jobs/<job-id>/round-<N>/review-<r>.md    one per routed reviewer
 <home>/factory/jobs/<job-id>/advice.md                  the advisor's critique, once per job after repeated gate failures or change requests
 <home>/factory/jobs/<job-id>/decision.md                APPROVE or ESCALATE
````

- [ ] **Step 7: Run the tests again**

Run: `cd tests && python3 -m unittest test_factory_migrate test_factory_uninstall_skill`

Expected: `OK`

- [ ] **Step 8: Commit**

```bash
scripts/known-hashes
scripts/check --fast
git add plugin/vendor/factory/INSTALL.md
git commit -m "docs(vendor): say how to write reproduce.sh"
git add plugin/tools/factory-migrate plugin/skills plugin/README.md tests/test_factory_migrate.py tests/test_factory_uninstall_skill.py
git commit -m "feat: carry reproduce.sh through install, move and uninstall"
```

Expected: only `PASS` lines. `known-hashes.json` doesn't change here, since
`INSTALL.md` isn't an installed file.

---

### Task 7: Final check

- [ ] **Step 1: Run everything on the committed tree**

Run: `scripts/check`

Expected: every line is `PASS`, including the unit tests. This takes several
minutes.

- [ ] **Step 2: Check that nothing is left behind**

Run: `git status --porcelain && git worktree list`

Expected: no changes from this plan and no `.repro-` worktrees.

- [ ] **Step 3: Write the PR notes**

The PR description must say:

- whether `scripts/eval` was run for the three prompt changes (it costs money,
  so ask first);
- that existing installs keep today's behaviour until they add
  `reproduce.sh`, and that `doctor` now warns about it;
- that installs using the Actions runner must publish a new workflow after
  adding the script, because it changes the pinned code hash.

## After the merge (a human does this)

This repo's own factory gets the check only after `/factory-update` and a new
`factory/reproduce.sh` in its factory home:

```bash
#!/usr/bin/env bash
set -euo pipefail
PYTHONPATH=tests python3 -m unittest "$@"
```

Try it from the repo root with `tests/test_reproduction_wording.py` as the
argument.
