import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from factory_project import FactoryProject
from script_loader import load_script

REPO = Path(__file__).resolve().parents[1]
PLUGIN = REPO / "plugin"


class ShippedScenariosTest(unittest.TestCase):
    def test_every_shipped_scenario_is_valid(self):
        e2e = load_script(REPO / "scripts" / "e2e", "e2e_shipped")
        names = [n for n, _ in e2e.load_scenarios(REPO / "tests" / "e2e")]
        self.assertEqual(names, ["budget-stop", "happy-path", "learning", "needs-info", "report",
                                 "risky-change", "runner-tick", "tagged-finding"])


class LearningSeedTest(unittest.TestCase):
    def test_seeded_jobs_make_job_learn_fire_and_old_learning_state_is_cleared(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = FactoryProject(tmp, home=False)  # the e2e sandbox is still an in-repo install
            stale = project.factory / "jobs" / "learning" / "state.json"
            stale.parent.mkdir(parents=True)
            stale.write_text(json.dumps({"convention": {"filed": "2099-01-01T00:00:00Z"}}))
            setup = REPO / "tests" / "e2e" / "learning" / "setup.py"
            subprocess.run([sys.executable, str(setup), str(project.repo)], check=True)
            self.assertFalse(stale.exists())
            res = subprocess.run([sys.executable, "factory/bin/job", "learn"], cwd=project.repo,
                                 capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("LEARN: convention (3 jobs)", res.stdout)
