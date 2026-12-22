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
