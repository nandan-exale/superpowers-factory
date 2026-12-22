"""An agent past its time limit is stopped once, never retried, and reported to a human."""

import json
import os
import signal
import time
import unittest
from unittest import mock

from test_loop import LoopCase, loop_mod
from orchestrator.pipeline import Spawn

# Starts a child, writes both pids, then hangs for 12 s, longer than the limits that should stop it.
# FAKE_ON_TERM: "ignore" SIGTERM, or print a "result" and exit 0.
STUCK = """import json, os, signal, subprocess, sys, time
mode = os.environ.get("FAKE_ON_TERM")
if mode == "ignore":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
if mode == "result":
    def result(signum, frame):
        print(json.dumps({"session_id": "s", "cost": 0.5}), flush=True)
        os._exit(0)
    signal.signal(signal.SIGTERM, result)
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(12)"])
open(os.environ["FAKE_PIDS"], "w").write(json.dumps([os.getpid(), child.pid]))
print("working on it", file=sys.stderr, flush=True)
time.sleep(12)
"""


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class RunLimitTest(LoopCase):
    def stuck(self, on_term=""):
        self.script.write_text(STUCK)
        self.pids = self.repo / "pids.json"
        self.env = {"FAKE_PIDS": str(self.pids), "FAKE_ON_TERM": on_term}
        self.addCleanup(self.kill_leftovers)

    def kill_leftovers(self):
        for pid in json.loads(self.pids.read_text()) if self.pids.exists() else []:
            if alive(pid):
                os.kill(pid, signal.SIGKILL)

    def run_limited(self, spawn, **limits):
        lp = self.loop([spawn])
        lp.limits = limits
        lp.run()
        (_, (done,)), = self.pipe.finished
        return done

    def assertAllStopped(self):
        deadline = time.monotonic() + 5
        pids = json.loads(self.pids.read_text())
        while any(alive(p) for p in pids) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertEqual([p for p in pids if alive(p)], [])

    def test_a_stuck_agent_and_its_children_are_stopped_without_a_retry(self):
        self.stuck()
        done = self.run_limited(self.spawn("builder"), builder=1.5)
        self.assertFalse(done.ok)
        self.assertIn("stopped after 0.025 minutes (run_minutes.builder).", done.note)
        self.assertIn("cost is unknown", done.note)
        self.assertIn("working on it", done.note)
        run, = self.recorded()
        self.assertTrue(run["timed_out"])
        self.assertIsNone(run["cost_usd"])
        self.assertAllStopped()

    def test_an_agent_that_ignores_sigterm_is_killed(self):
        self.stuck("ignore")
        with mock.patch.object(loop_mod, "STOP_SECONDS", 0.3):
            done = self.run_limited(self.spawn("builder"), builder=1.5)
        self.assertFalse(done.ok)
        self.assertAllStopped()

    def test_a_clean_exit_after_sigterm_is_still_a_timeout_and_keeps_its_cost(self):
        self.stuck("result")
        done = self.run_limited(self.spawn("builder"), builder=1.5)
        self.assertFalse(done.ok)
        self.assertNotIn("cost is unknown", done.note)
        run, = self.recorded()
        self.assertEqual((run["cost_usd"], run["timed_out"]), (0.5, True))

    def test_a_resumed_agent_does_not_start_fresh(self):
        self.stuck()
        done = self.run_limited(self.spawn("builder", resume="old", fresh_prompt="FRESH"), builder=1.5)
        self.assertFalse(done.ok)
        self.assertEqual(len(self.recorded()), 1)

    def test_a_role_without_its_own_limit_uses_the_default(self):
        self.stuck()
        done = self.run_limited(self.spawn("reviewer-code"), builder=60, default=1.5)
        self.assertIn("(run_minutes.default)", done.note)

    def test_an_agent_inside_its_limit_or_without_one_is_left_alone(self):
        self.env = {"FAKE_SLEEP": "0.5"}
        for limits in ({"builder": 30}, {"builder": None, "default": 0.1}, {}):
            with self.subTest(limits):
                self.cli.calls.clear()
                self.assertTrue(self.run_limited(self.spawn("builder"), **limits).ok)
                self.assertFalse(self.recorded()[0]["timed_out"])

    def test_another_job_finishes_normally(self):
        self.env = {"FAKE_SLEEP": "3"}
        self.cli.answer("job", "queue", out="resume\t12\t004-x\tbuild\tround 1\nresume\t13\t005-y\treview\tround 1\n")
        other = self.repo / "factory" / "jobs" / "005-y"
        other.mkdir()
        lp = self.loop([self.spawn("builder")])
        self.pipe.first["005-y"] = [Spawn("005-y", "reviewer-code", "PROMPT", self.tree, other, (), "m", "high")]
        lp.concurrency, lp.limits = 2, {"builder": 1, "default": 30}
        lp.run()
        self.assertEqual({job: dones[0].ok for job, dones in self.pipe.finished}, {"004-x": False, "005-y": True})


class RunMinutesConfigTest(unittest.TestCase):
    ROLES = ("builder", "approver")

    def test_the_built_in_limits_fill_what_config_leaves_out(self):
        self.assertEqual(loop_mod.run_minutes({}), {"builder": 90, "default": 45})
        self.assertEqual(loop_mod.run_minutes({"run_minutes": {"default": None}}), {"builder": 90, "default": None})

    def test_problems(self):
        def problems(value):
            return loop_mod.run_minutes_problems({"run_minutes": value}, self.ROLES)
        self.assertEqual(loop_mod.run_minutes_problems({}, self.ROLES), [])
        self.assertEqual(problems({"builder": 5, "approver": None, "default": 1}), [])
        self.assertIn("must be an object", problems(45)[0])
        self.assertIn("run_minutes.bilder isn't an agent role", problems({"bilder": 5})[0])
        for bad in (0, -1, 1.5, True, "45"):
            self.assertIn("run_minutes.builder must be a positive integer or null", problems({"builder": bad})[0])


if __name__ == "__main__":
    unittest.main()
