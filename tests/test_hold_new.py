import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from factory_project import FactoryProject  # noqa: E402


class HoldNewTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.job = FactoryProject(tmp.name).load_job()

    def test_new_jobs_are_held_with_the_issue_they_wait_for(self):
        rows = [("new", 12, "-", "-", "Add a thing")]
        self.assertEqual(self.job.hold_new(rows, 9),
                         [("hold", 12, "-", "-", "waiting for a human on #9")])

    def test_no_new_jobs_means_nothing_to_hold(self):
        self.assertEqual(self.job.hold_new([], 9), [])


if __name__ == "__main__":
    unittest.main()
