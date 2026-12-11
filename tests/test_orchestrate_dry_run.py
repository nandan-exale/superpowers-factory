import fcntl
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

VENDOR = Path(__file__).resolve().parents[1] / "plugin" / "vendor" / "factory" / "factory"
USAGE = "orchestrate run"
ROWS = [
    {"action": "resume", "issue": 12, "job": "004-x", "stage": "build", "note": "round 1"},
    {"action": "new", "issue": 13, "job": None, "stage": None, "note": "Add the thing"},
]
FAKE_JOB = """import json, os, sys
with open(os.environ["FAKE_RECORD"], "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
if sys.argv[1:] == ["queue", "--json"]:
    if os.environ.get("FAKE_QUEUE_FAILS"):
        print("gh is down", file=sys.stderr)
        sys.exit(1)
    print(os.environ["FAKE_QUEUE"])
"""
FAKE_RUNTIME = """import os
with open(os.environ["FAKE_RECORD"], "a") as f:
    f.write("RUNTIME\\n")
"""


class DryRunTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / "factory" / "bin").mkdir(parents=True)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        shutil.copy2(VENDOR / "bin" / "orchestrate", self.root / "factory" / "bin" / "orchestrate")
        shutil.copytree(VENDOR / "lib", self.root / "factory" / "lib", ignore=shutil.ignore_patterns("__pycache__"))
        (self.root / "factory" / "config.json").write_text(json.dumps({"base_branch": "main"}))
        (self.root / "factory" / "bin" / "job").write_text(FAKE_JOB)
        self.fakebin = self.root / "fakebin"
        self.fakebin.mkdir()
        (self.fakebin / "claude").write_text(f"#!{sys.executable}\n{FAKE_RUNTIME}")
        (self.fakebin / "claude").chmod(0o755)
        self.record = self.root / "record.jsonl"
        self.queue = {"paused": None, "rows": ROWS}
        self.path = str(self.fakebin)

    def run_orchestrate(self, *args, **env):
        env = {**os.environ, "PATH": self.path, "FAKE_RECORD": str(self.record),
               "FAKE_QUEUE": json.dumps(self.queue), **env}
        res = subprocess.run([sys.executable, str(self.root / "factory" / "bin" / "orchestrate"), *args],
                             capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL, timeout=60)
        calls = [line for line in self.record.read_text().splitlines()] if self.record.exists() else []
        return res, calls

    def test_starts_nothing_and_lists_the_rows(self):
        res, calls = self.run_orchestrate("run", "--dry-run")
        self.assertEqual(res.returncode, 0, res.stderr)
        lines = res.stdout.splitlines()
        self.assertEqual(lines[0], "DRY RUN: nothing is started")
        self.assertEqual(lines[1:], ["would start #12 004-x build: round 1", "would start #13 new -: Add the thing"])
        self.assertEqual(calls, [json.dumps(["queue", "--json"])])

    def test_both_argument_orders_take_an_issue(self):
        for args in (["run", "12", "--dry-run"], ["run", "--dry-run", "12"]):
            res, _ = self.run_orchestrate(*args)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("would start #12", res.stdout)
            self.assertNotIn("#13", res.stdout)

    def test_needs_no_runtime_cli(self):
        (self.fakebin / "claude").unlink()
        res, _ = self.run_orchestrate("run", "--dry-run")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("would start #12", res.stdout)

    def test_does_not_take_the_run_lock(self):
        with open(self.root / ".git" / "factory-orchestrate.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            res, _ = self.run_orchestrate("run", "--dry-run")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("would start #12", res.stdout)

    def test_a_paused_queue_starts_nothing(self):
        self.queue = {"paused": "x", "rows": ROWS}
        res, _ = self.run_orchestrate("run", "--dry-run")
        self.assertEqual(res.returncode, 0)
        self.assertEqual(res.stdout.splitlines()[1:], ["PAUSED: x", "nothing would start"])

    def test_a_daily_budget_row_ends_the_list(self):
        budget = {"action": "wait", "issue": 12, "job": None, "stage": None, "note": "daily budget $5 reached"}
        self.queue = {"paused": None, "rows": [budget, *ROWS]}
        res, _ = self.run_orchestrate("run", "--dry-run")
        self.assertEqual(res.returncode, 0)
        self.assertIn("daily budget $5 reached: starting nothing else", res.stdout)
        self.assertNotIn("would start #", res.stdout)

    def test_rows_before_a_daily_budget_row_are_listed(self):
        budget = {"action": "wait", "issue": 14, "job": None, "stage": None, "note": "daily budget $5 reached"}
        self.queue = {"paused": None, "rows": [ROWS[0], budget, ROWS[1]]}
        res, _ = self.run_orchestrate("run", "--dry-run")
        self.assertIn("would start #12", res.stdout)
        self.assertNotIn("#13", res.stdout)

    def test_nothing_to_start(self):
        self.queue = {"paused": None, "rows": [{"action": "wait", "issue": 5, "job": None, "stage": None,
                                                 "note": "depends #4"}]}
        res, _ = self.run_orchestrate("run", "--dry-run")
        self.assertEqual(res.stdout.splitlines()[1:], ["nothing would start"])

    def test_a_usage_limit_is_reported_without_calling_job(self):
        limited = self.root / "factory" / "jobs" / "limited.json"
        limited.parent.mkdir()
        until = (datetime.now(timezone.utc) + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        limited.write_text(json.dumps({"until": until, "message": "limit"}))
        res, calls = self.run_orchestrate("run", "--dry-run")
        self.assertEqual(res.returncode, 0)
        self.assertEqual(res.stdout.splitlines()[1:], [f"LIMITED: until {until}"])
        self.assertEqual(calls, [])
        self.assertTrue(limited.exists())

    def test_an_expired_limit_is_ignored_and_kept(self):
        limited = self.root / "factory" / "jobs" / "limited.json"
        limited.parent.mkdir()
        limited.write_text(json.dumps({"until": "2000-01-01T00:00:00Z"}))
        res, _ = self.run_orchestrate("run", "--dry-run")
        self.assertIn("would start #12", res.stdout)
        self.assertTrue(limited.exists())

    def test_a_failing_queue_exits_1(self):
        res, _ = self.run_orchestrate("run", "--dry-run", FAKE_QUEUE_FAILS="1")
        self.assertEqual(res.returncode, 1)
        self.assertIn("queue: gh is down", res.stdout)

    def test_bad_arguments_still_print_usage(self):
        for args in (["run", "--dry-run", "--dry-run"], ["run", "abc", "--dry-run"], ["nonsense"],
                     ["run", "1", "2", "--dry-run"], ["--dry-run"]):
            res, calls = self.run_orchestrate(*args)
            self.assertEqual(res.returncode, 2, args)
            self.assertIn(USAGE, res.stderr)
            self.assertEqual(res.stdout, "")
            self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
