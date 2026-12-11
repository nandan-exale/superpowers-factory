import tempfile
import unittest

from factory_project import FactoryProject, plan_body

INTAKE = "DECISION: ACCEPT\nRISK: medium\nSURFACES: ui, security\nRESCOPED: yes\n{kind}\n## Summary\n- test\n"


class IntakeKindTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.project = FactoryProject(self.tmp.name)
        self.project.set_issue("Build the widget.", labels=("factory",))
        self.job = self.project.load_job()
        self.job_id = self.project.create_job(self.job)
        self.d = self.job.job_dir(self.job_id)

    def tearDown(self):
        self.tmp.cleanup()

    def intake(self, kind_line=""):
        (self.d / "intake.md").write_text(INTAKE.format(kind=kind_line))
        return self.job.sync(self.job.load(self.job_id))["intake"]

    def test_bug_header_gives_bug(self):
        self.assertEqual(self.intake("KIND: bug\n")["kind"], "bug")

    def test_feature_header_gives_feature(self):
        self.assertEqual(self.intake("KIND: feature\n")["kind"], "feature")

    def test_unknown_kind_gives_feature(self):
        self.assertEqual(self.intake("KIND: chore\n")["kind"], "feature")

    def test_missing_kind_gives_feature_and_leaves_other_fields_alone(self):
        with_line = self.intake("KIND: bug\n")
        without = self.intake()
        self.assertEqual(without["kind"], "feature")
        for key in ("decision", "risk", "surfaces", "rescoped"):
            self.assertEqual(without[key], with_line[key])
        self.assertEqual(without["surfaces"], ["ui", "security"])
        self.assertTrue(without["rescoped"])

    def test_planned_job_gives_feature(self):
        self.project.set_issue(plan_body(self.project.sha))
        self.job.cmd_planned(self.job.sync(self.job.load(self.job_id)))
        intake = self.job.sync(self.job.load(self.job_id))["intake"]
        self.assertEqual(intake["kind"], "feature")
        self.assertNotIn("KIND", (self.d / "intake.md").read_text())


if __name__ == "__main__":
    unittest.main()
