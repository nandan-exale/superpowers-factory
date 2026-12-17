import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from budget_case import BudgetCase
from factory_project import FactoryProject
from installed_project import InstalledProject


class JsonCliTest(BudgetCase):
    def out(self, fn, *args, **kwargs):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            fn(*args, **kwargs)
        return buf.getvalue()

    def test_summary_json_parses_with_the_job_args_in_any_place(self):
        for args in (["--json"], [self.job_id, "--json"], ["--json", self.job_id]):
            data = json.loads(self.out(self.job.cmd_summary, args))
            self.assertEqual(set(data), {"paused", "jobs", "total_usd"})
            self.assertEqual([j["id"] for j in data["jobs"]], [self.job_id])

    def test_summary_json_carries_the_tables_facts(self):
        self.cost = 1.25
        job = json.loads(self.out(self.job.cmd_summary, ["--json"]))["jobs"][0]
        self.assertEqual((job["issue"], job["stage"], job["round"], job["pr"]), (7, "intake", 0, None))
        self.assertEqual((job["cost_usd"], job["cost_known"]), (1.25, True))
        self.assertIsInstance(job["elapsed_minutes"], int)

    def test_summary_json_total_is_null_exactly_when_the_text_says_n_a(self):
        for known, total in ((True, 0.0), (False, None)):
            self.job.counts_runs = lambda: not known
            data = json.loads(self.out(self.job.cmd_summary, ["--json"]))
            self.assertEqual(data["total_usd"], total)
            self.assertEqual("total n/a" in self.out(self.job.cmd_summary, []), total is None)

    def test_summary_json_while_paused(self):
        self.job.pause("main is red")
        out = self.out(self.job.cmd_summary, ["--json"])
        self.assertEqual(json.loads(out)["paused"], "main is red")
        self.assertNotIn("PAUSED:", out)

    def test_summary_json_is_null_paused_when_running(self):
        self.assertIsNone(json.loads(self.out(self.job.cmd_summary, ["--json"]))["paused"])

    def queue_both(self):
        self.issues = [{"number": 7, "title": "Build the widget"}, {"number": 8, "title": "Another"},
                       {"number": 9, "title": "A third"}]
        text = self.out(self.job.cmd_queue)
        data = json.loads(self.out(self.job.cmd_queue, as_json=True))
        return text, data

    def text_rows(self, text):
        return [line.split("\t") for line in text.splitlines() if not line.startswith("PAUSED:")]

    def test_queue_json_rows_match_the_text_rows(self):
        text, data = self.queue_both()
        self.assertIsNone(data["paused"])
        expected = [{"action": a, "issue": int(i), "job": None if j == "-" else j,
                     "stage": None if s == "-" else s, "note": n} for a, i, j, s, n in self.text_rows(text)]
        self.assertEqual(data["rows"], expected)
        self.assertTrue(any(r["job"] is None for r in data["rows"]))
        self.assertTrue(any(r["job"] for r in data["rows"]))

    def test_queue_json_while_paused(self):
        self.job.pause("main is red")
        text, data = self.queue_both()
        self.assertEqual(data["paused"], "main is red")
        self.assertTrue(text.startswith("PAUSED: main is red"))
        self.assertEqual([r["note"] for r in data["rows"] if r["issue"] == 8], ["paused"])
        self.assertEqual(len(data["rows"]), len(self.text_rows(text)))

    def test_queue_json_sends_sync_main_notes_to_stderr(self):
        self.job.sync_main = lambda: print("NOTE: not pulled")
        self.job.pr_state = lambda job: "MERGED"
        self.job.save({**self.job.load(self.job_id), "pr": 12, "stage": "review"})
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            out = self.out(self.job.cmd_queue, as_json=True)
        json.loads(out)
        self.assertEqual(err.getvalue(), "NOTE: not pulled\n")

    def test_queue_text_keeps_sync_main_notes_on_stdout(self):
        self.job.sync_main = lambda: print("NOTE: not pulled")
        self.job.pr_state = lambda job: "MERGED"
        self.job.save({**self.job.load(self.job_id), "pr": 12, "stage": "review"})
        self.assertTrue(self.out(self.job.cmd_queue).startswith("NOTE: not pulled\n"))

    def test_queue_json_goes_through_main(self):
        self.assertEqual(set(json.loads(self.run_main("queue", "--json"))), {"paused", "rows"})


class UsageTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # job finds its repo from its install, so it runs from a built project, not the vendor folder.
        self.project_bin = FactoryProject(tmp.name).factory / "bin"
        # So do gate and orchestrate.
        self.installed_bin = InstalledProject(Path(tmp.name) / "installed").root / "factory" / "bin"

    def run_script(self, script, *args):
        bin_dir = self.project_bin if script == "job" else self.installed_bin
        return subprocess.run([sys.executable, str(bin_dir / script), *args], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=60)

    def test_queue_rejects_other_arguments(self):
        for args in (["--bogus"], ["--json", "--json"], ["--json", "x"]):
            res = self.run_script("job", "queue", *args)
            self.assertNotEqual(res.returncode, 0, args)
            self.assertIn("job queue", res.stderr)
            self.assertEqual(res.stdout, "")

    def test_job_help_has_an_example(self):
        for flag in ("--help", "-h"):
            res = self.run_script("job", flag)
            self.assertEqual(res.returncode, 0)
            for text in ("Example:", "job summary --json", "job queue --json"):
                self.assertIn(text, res.stdout)

    def test_orchestrate_help_has_an_example(self):
        for flag in ("--help", "-h"):
            res = self.run_script("orchestrate", flag)
            self.assertEqual(res.returncode, 0)
            self.assertIn("Example:", res.stdout)
            self.assertIn("run --dry-run", res.stdout)
            self.assertEqual(res.stderr, "")


if __name__ == "__main__":
    unittest.main()
