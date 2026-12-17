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
        self.assertTrue(self.runner.save_state(self.url))
        self.assertTrue(self.runner.publish_state(self.url))
        (self.runner.JOBS / "a.txt").unlink()
        self.assertTrue(self.runner.restore_state(self.url))
        self.assertEqual((self.runner.JOBS / "a.txt").read_text(), "a")
        self.assertFalse((self.runner.JOBS / "bin").exists())

    def test_restore_of_a_branch_with_no_jobs_yet_restores_nothing(self):
        self.assertTrue(self.runner.publish_state(self.url))
        self.assertNotIn("jobs/", " ".join(self.tree()))
        self.assertTrue(self.runner.restore_state(self.url))
        self.assertFalse(self.runner.JOBS.exists() and any(self.runner.JOBS.iterdir()))

    def test_a_branch_a_tick_saved_before_any_publish_is_not_legacy(self):
        self.runner.JOBS.mkdir(parents=True, exist_ok=True)
        (self.runner.JOBS / "a.txt").write_text("a")
        self.assertTrue(self.runner.save_state(self.url))
        self.assertTrue(self.runner.publish_state(self.url))
        self.assertIn("jobs/a.txt", self.tree())
        self.assertNotIn("jobs/jobs/a.txt", self.tree())


if __name__ == "__main__":
    unittest.main()
