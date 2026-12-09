import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from factory_project import FactoryProject  # noqa: E402


class FitSlotsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.job = FactoryProject(tmp.name).load_job()

    def test_rows_within_the_limit_keep_their_action(self):
        rows = [("resume", 1, "001-a", "build", "round 1"), ("new", 2, "-", "-", "title")]
        self.assertEqual(self.job.fit_slots(rows, 2), rows)

    def test_running_jobs_beyond_the_limit_are_held_not_resumed(self):
        rows = [("resume", 1, "001-a", "build", "round 1"), ("resume", 2, "002-b", "build", "round 1"),
                ("resume", 3, "003-c", "build", "round 1")]
        self.assertEqual(self.job.fit_slots(rows, 2), rows[:2] + [
            ("hold", 3, "003-c", "build", "concurrency 2 reached")])

    def test_a_resumed_job_waits_when_the_running_ones_fill_the_slots(self):
        rows = [("resume", 1, "001-a", "build", "round 1"), ("resume", 9, "009-z", "needs-human", "PR feedback")]
        fitted = self.job.fit_slots(rows, 1)
        self.assertEqual(fitted[1][0], "hold")


if __name__ == "__main__":
    unittest.main()
