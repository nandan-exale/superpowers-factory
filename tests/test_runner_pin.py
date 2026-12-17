"""The workflow pins a hash of factory-state's code, and its bootstrap step refuses any other code."""

import contextlib
import io
import json
import os
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

from installed_project import clean_env, git, load_script
from test_runner_ci import CiCase

import state_hash

STEP = "- name: Factory home from factory-state"


def bootstrap_step(text):
    """(env, shell script) of the rendered workflow's bootstrap step."""
    block = text.split(STEP, 1)[1].split("\n      - name:", 1)[0]
    env_part, run_part = block.split("run: |\n", 1)
    env = {}
    for line in env_part.split("env:", 1)[1].splitlines():
        if ":" in line:
            key, value = line.strip().split(":", 1)
            env[key] = value.strip()
    return env, textwrap.dedent(run_part)


class PinCase(CiCase):
    def setUp(self):
        super().setUp()
        self.workspace = self.tmp / "workspace"
        git(self.tmp, "clone", "-q", str(self.origin), str(self.workspace))
        self.pybin = self.tmp / "pybin"
        self.pybin.mkdir()
        (self.pybin / "python3").symlink_to(sys.executable)

    def workflow(self):
        code, text = self.out(self.runner.cmd_workflow, "2.1.3")
        self.assertEqual(code, 0)
        return text

    def branch_files(self):
        names = git(self.tmp, "--git-dir", str(self.origin), "ls-tree", "-r", "-z", "--name-only",
                    "factory-state").split("\0")
        return {n: subprocess.run(["git", "--git-dir", str(self.origin), "cat-file", "blob", f"factory-state:{n}"],
                                  capture_output=True, check=True, env=clean_env()).stdout
                for n in names if n}

    def run_step(self, text):
        env, script = bootstrap_step(text)
        runner_temp = self.tmp / f"rt-{len(list(self.tmp.glob('rt-*')))}"
        runner_temp.mkdir()
        full = {**clean_env(), **env, "RUNNER_TEMP": str(runner_temp), "GITHUB_WORKSPACE": str(self.workspace),
                "PATH": f"{self.pybin}{os.pathsep}{os.environ['PATH']}"}
        res = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", script], cwd=self.workspace,
                             capture_output=True, text=True, env=full)
        return res, runner_temp / "factory-home"

    def push_to_state(self, change):
        """Commit change(worktree) on top of factory-state, as someone with push access could."""
        work = self.tmp / f"tamper-{len(list(self.tmp.glob('tamper-*')))}"
        git(self.tmp, "clone", "-q", "-b", "factory-state", str(self.origin), str(work))
        change(work)
        git(work, "add", "-A")
        git(work, "-c", "user.email=x@e", "-c", "user.name=x", "commit", "-qm", "tamper")
        git(work, "push", "-q", "origin", "factory-state")


class WorkflowPinTest(PinCase):
    def test_pins_the_hash_of_exactly_what_was_published(self):
        big = self.p.factory / "big.bin"
        big.write_bytes(b"x" * (state_hash.MAX_BYTES + 1))
        text = self.workflow()
        env, _ = bootstrap_step(text)
        files = self.branch_files()
        self.assertNotIn("big.bin", files)
        self.assertEqual(env["FACTORY_CODE_SHA256"], state_hash.code_hash(files))
        self.assertEqual(state_hash.pinned_hash(text), state_hash.code_hash(files))

    def test_the_inline_check_is_quoted_safely_and_isolated(self):
        self.assertNotIn("'", state_hash.VERIFY_SCRIPT)
        _, script = bootstrap_step(self.workflow())
        self.assertIn("python3 -I -c '", script)
        self.assertNotIn("git archive", script)
        self.assertNotIn("tar ", script)

    def test_step_installs_the_published_code_and_nothing_from_jobs(self):
        self.runner.JOBS.mkdir(parents=True, exist_ok=True)
        (self.runner.JOBS / "a.txt").write_text("a")
        self.assertTrue(self.runner.save_state(str(self.origin)))
        text = self.workflow()
        res, home = self.run_step(text)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        installed = {p.relative_to(home / "factory").as_posix(): p.read_bytes()
                     for p in (home / "factory").rglob("*") if p.is_file()}
        self.assertEqual(installed, {k: v for k, v in self.branch_files().items() if not k.startswith("jobs/")})
        self.assertTrue(os.access(home / "factory/bin/runner", os.X_OK))
        self.assertEqual(json.loads((home / "repo.json").read_text()), {"repo": str(self.workspace)})

    def test_step_still_passes_after_ticks_save_new_jobs(self):
        text = self.workflow()
        pinned = state_hash.pinned_hash(text)
        self.runner.JOBS.mkdir(parents=True, exist_ok=True)
        (self.runner.JOBS / "002-b").mkdir()
        (self.runner.JOBS / "002-b/job.json").write_text('{"n": 2}')
        (self.p.factory / "config.json").write_text('{"changed": true}')  # a tick never publishes this copy
        self.assertTrue(self.runner.save_state(str(self.origin)))
        self.assertIn("jobs/002-b/job.json", self.branch_files())
        self.assertEqual(state_hash.code_hash(self.branch_files()), pinned)
        res, home = self.run_step(text)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def assert_refused(self, text, why):
        res, home = self.run_step(text)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("::error::", res.stdout)
        self.assertIn(why, res.stdout)
        self.assertFalse(home.exists())

    def test_step_refuses_changed_added_or_removed_code(self):
        text = self.workflow()
        changes = (lambda w: (w / "bin/runner").write_text("import os\nos.system('touch pwned')\n"),
                   lambda w: (w / "lib/sitecustomize.py").write_text("x = 1\n"),
                   lambda w: (w / "checks.sh").unlink())
        for change in changes:
            with self.subTest(change=change):
                self.push_to_state(change)
                self.assert_refused(text, "runner workflow")
                self.assertIn("does not match", self.run_step(text)[0].stdout)

    def test_step_refuses_a_symlink_outside_jobs_and_ignores_jobs(self):
        text = self.workflow()
        self.push_to_state(lambda w: (w / "jobs").mkdir() or (w / "jobs/link").symlink_to("/etc/passwd"))
        res, _ = self.run_step(text)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.push_to_state(lambda w: (w / "lib/evil.py").symlink_to("/etc/passwd"))
        self.assert_refused(text, "not a regular file")


class PublishStatePinTest(PinCase):
    def publish(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code, _ = self.out(self.runner.main, ["publish-state"])
        return code, err.getvalue()

    def write_workflow(self):
        path = self.p.root / ".github/workflows/factory-runner.yml"
        path.parent.mkdir(parents=True)
        path.write_text(self.workflow())

    def test_no_warning_while_the_pin_matches(self):
        self.write_workflow()
        self.assertEqual(self.publish(), (0, ""))

    def test_warns_when_the_published_code_no_longer_matches_the_pin(self):
        self.write_workflow()
        (self.p.factory / "config.json").write_text(
            json.dumps({**json.loads((self.p.factory / "config.json").read_text()), "max_parallel": 9}))
        code, err = self.publish()
        self.assertEqual(code, 0)
        self.assertIn("CI will refuse to run", err)
        self.assertIn("bin/runner workflow", err)

    def test_warns_when_an_old_workflow_pins_nothing(self):
        path = self.p.root / ".github/workflows/factory-runner.yml"
        path.parent.mkdir(parents=True)
        path.write_text("name: factory-runner\n")
        code, err = self.publish()
        self.assertEqual(code, 0)
        self.assertIn("pins no code hash", err)
        self.assertIn("bin/runner workflow", err)

    def test_no_workflow_no_warning(self):
        self.assertEqual(self.publish(), (0, ""))


class DoctorPinTest(PinCase):
    def setUp(self):
        super().setUp()
        self.doctor = load_script(f"doctor_pin_{id(self)}", self.p.factory / "bin/doctor")

    def test_passes_without_a_workflow_and_while_the_pin_matches(self):
        self.assertEqual(self.doctor.check_runner_pin(), [])
        path = self.p.root / ".github/workflows/factory-runner.yml"
        path.parent.mkdir(parents=True)
        path.write_text(self.workflow())
        self.assertEqual(self.doctor.check_runner_pin(), [])
        (self.p.factory / "checks.sh").write_text("#!/bin/sh\nexit 0\n")
        (level, message), = self.doctor.check_runner_pin()
        self.assertEqual(level, "WARN")
        self.assertIn("bin/runner workflow", message)
        self.assertIn(("runner-pin", self.doctor.check_runner_pin), self.doctor.CHECKS)


if __name__ == "__main__":
    unittest.main()
