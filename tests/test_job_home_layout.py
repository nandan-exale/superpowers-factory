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

    def make_job(self, p):
        p.set_issue(plan_body(p.sha))
        mod = p.load_job()
        job_id = p.create_job(mod)
        path = p.factory / "jobs" / job_id / "job.json"
        return mod, job_id, path

    def test_home_install_reads_repo_from_repo_json(self):
        p = FactoryProject(self.tmp, home=True)
        mod = p.load_job()
        self.assertEqual(mod.REPO, p.repo)
        self.assertEqual(mod.FACTORY, p.home / "factory")
        self.assertEqual(mod.WORKTREES, p.home / "worktrees")

    def test_new_job_worktree_is_under_home(self):
        p = FactoryProject(self.tmp, home=True)
        _, job_id, path = self.make_job(p)
        self.assertEqual(Path(json.loads(path.read_text())["worktree"]), p.home / "worktrees" / job_id)

    def test_legacy_install_keeps_dot_worktrees(self):
        p = FactoryProject(self.tmp)
        _, job_id, path = self.make_job(p)
        self.assertEqual(Path(json.loads(path.read_text())["worktree"]), p.repo / ".worktrees" / job_id)

    def test_relocate_worktrees_points_jobs_at_home(self):
        p = FactoryProject(self.tmp, home=True)
        mod, job_id, path = self.make_job(p)
        data = json.loads(path.read_text())
        data["worktree"] = str(p.repo / ".worktrees" / job_id)
        path.write_text(json.dumps(data))
        mod.cmd_relocate_worktrees()
        self.assertEqual(json.loads(path.read_text())["worktree"], str(p.home / "worktrees" / job_id))

    def test_relocate_worktrees_refuses_while_an_old_worktree_exists(self):
        p = FactoryProject(self.tmp, home=True)
        mod, job_id, path = self.make_job(p)
        old = p.repo / ".worktrees" / job_id
        old.mkdir(parents=True)
        data = json.loads(path.read_text())
        data["worktree"] = str(old)
        path.write_text(json.dumps(data))
        with self.assertRaises(SystemExit):
            mod.cmd_relocate_worktrees()
        self.assertEqual(json.loads(path.read_text())["worktree"], str(old))


if __name__ == "__main__":
    unittest.main()
