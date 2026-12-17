import json
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from installed_project import InstalledProject, git

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"
sys.path.insert(0, str(PLUGIN / "tools"))

import factory_home  # noqa: E402


class MigrateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.p = InstalledProject(self.tmp, legacy=True)
        self.homes = self.tmp / "homes"
        self.env = {**self.p.env(), "FACTORY_HOME_ROOT": str(self.homes)}
        patch = mock.patch.dict("os.environ", {"FACTORY_HOME_ROOT": str(self.homes)})
        patch.start()
        self.addCleanup(patch.stop)

    def migrate(self):
        return subprocess.run([sys.executable, str(PLUGIN / "tools" / "factory-migrate")], cwd=self.p.root,
                              capture_output=True, text=True, env=self.env)

    def add_job(self, factory, job_id):
        (factory / "jobs" / job_id).mkdir(parents=True)
        (factory / "jobs" / job_id / "job.json").write_text(json.dumps(
            {"id": job_id, "worktree": str(self.p.root / ".worktrees" / job_id), "stage": "done",
             "round": 1, "cost_usd": 0.0, "cost_known": True}))

    def target(self):
        return self.homes / factory_home.key(self.p.root)

    def test_moves_adapted_files_and_jobs_and_stages_the_removal(self):
        self.p.set_checks_script("#!/usr/bin/env bash\necho mine\n")
        self.add_job(self.p.root / "factory", "001-a")
        res = self.migrate()
        self.assertEqual(res.returncode, 0, res.stderr)
        home = Path(res.stdout.strip().splitlines()[-1].split(": ", 1)[1])
        self.assertEqual(home, self.target())
        self.assertIn("echo mine", (home / "factory/checks.sh").read_text())
        self.assertTrue((home / "factory/bin/job").is_file())
        self.assertEqual(json.loads((home / "repo.json").read_text())["repo"], str(self.p.root))
        job = json.loads((home / "factory/jobs/001-a/job.json").read_text())
        self.assertEqual(job["worktree"], str(home / "worktrees/001-a"))
        self.assertFalse((self.p.root / "factory").exists())
        self.assertFalse((self.p.root / ".claude/skills/factory").exists())
        staged = git(self.p.root, "diff", "--cached", "--name-only").split()
        self.assertIn("factory/bin/job", staged)
        self.assertIn(".claude/skills/factory/SKILL.md", staged)
        self.assertIn(".claude/settings.json", staged)
        self.assertIn(".gitignore", staged)
        self.assertNotIn("factory/bin/stop-hook", (self.p.root / ".claude/settings.json").read_text())
        self.assertNotIn(".worktrees", (self.p.root / ".gitignore").read_text())
        self.assertEqual(git(self.p.root, "log", "--oneline").count("\n"), 1, "never commits")

    def test_refuses_while_a_job_worktree_exists(self):
        (self.p.root / ".worktrees/001-a").mkdir(parents=True)
        res = self.migrate()
        self.assertNotEqual(res.returncode, 0)
        self.assertIn(".worktrees/001-a", res.stderr)
        self.assertTrue((self.p.root / "factory/bin/job").is_file())
        self.assertFalse(self.homes.exists())

    def test_refuses_while_a_factory_file_has_uncommitted_edits(self):
        (self.p.root / "factory/bin/gate").write_text("# my gate, not committed\n")
        res = self.migrate()
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("factory/bin/gate", res.stderr)
        self.assertIn("my gate", (self.p.root / "factory/bin/gate").read_text())
        self.assertFalse(self.homes.exists())

    def test_refuses_when_a_home_already_exists(self):
        self.assertEqual(self.migrate().returncode, 0)
        git(self.p.root, "reset", "-q", "--hard")
        res = self.migrate()
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("already has a factory home", res.stderr)

    def test_legacy_copy_and_a_partial_home_are_both_left_untouched(self):
        # What the session hook's "finish the move" notice sees: a home with its own job, and the old copy
        # in the repo with another. Neither side may be overwritten or deleted.
        self.add_job(self.p.root / "factory", "001-old")
        home = factory_home.create(self.p.root)
        self.add_job(home / "factory", "002-new")
        before = (home / "factory/jobs/002-new/job.json").read_text()
        res = self.migrate()
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("already has a factory home", res.stderr)
        self.assertIn("001-old", res.stderr)
        self.assertIn("002-new", res.stderr)
        self.assertEqual((home / "factory/jobs/002-new/job.json").read_text(), before)
        self.assertFalse((home / "factory/jobs/001-old").exists())
        self.assertFalse((home / "factory/bin").exists())
        self.assertTrue((self.p.root / "factory/jobs/001-old/job.json").is_file())
        self.assertTrue((self.p.root / "factory/bin/job").is_file())
        self.assertEqual(git(self.p.root, "status", "--porcelain"), "")

    def test_home_left_by_an_uninstall_is_reused_and_keeps_its_archive(self):
        home = factory_home.create(self.p.root)
        (home / "jobs-archive/000-x").mkdir(parents=True)
        res = self.migrate()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((home / "factory/bin/job").is_file())
        self.assertTrue((home / "jobs-archive/000-x").is_dir())

    def test_untracked_files_other_than_jobs_stay_in_the_repo_and_are_reported(self):
        (self.p.root / "factory/scratch.log").write_text("untracked\n")
        res = self.migrate()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((self.p.root / "factory/scratch.log").is_file())
        self.assertIn("factory/scratch.log", res.stdout)
        self.assertFalse((self.p.root / "factory/bin").exists())


if __name__ == "__main__":
    unittest.main()
