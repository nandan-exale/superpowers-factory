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
