import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"
sys.path.insert(0, str(PLUGIN / "vendor" / "factory" / "factory" / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from orchestrator import loop as loop_mod  # noqa: E402
from orchestrator.jobcli import Out  # noqa: E402
from orchestrator.pipeline import Spawn  # noqa: E402
from installed_project import InstalledProject  # noqa: E402
from test_pipeline import FakeCli  # noqa: E402

AGENT = """import json, os, sys, time
prompt = sys.stdin.read()
role = os.environ["FAKE_ROLE"]
own = os.environ.get("FAKE_OWN")
if own:
    os.makedirs(os.path.dirname(own), exist_ok=True)
    open(own, "w").write("VERDICT: PASS\\n")
stray = os.environ.get("FAKE_STRAY")
if stray:
    open(stray, "w").write("x")
time.sleep(float(os.environ.get("FAKE_SLEEP", "0")))
code = int(os.environ.get("FAKE_EXIT_" + role.replace("-", "_"), "0"))
if code:
    sys.exit(code)
limit = os.environ.get("FAKE_LIMIT_" + role.replace("-", "_"))
print(json.dumps({"session_id": "sess-" + role, "cost": 0.5, "resumed": "--resume" in sys.argv,
                  **({"limit": limit} if limit is not None else {})}))
"""


def fake_runtime(script, own_for, env):
    """own_for: {role: file relative to the job folder the fake agent writes}; env: extra FAKE_* settings."""
    def build(run):
        folder = run["repo"] / "factory" / "jobs" / run["job_id"]
        own = str(folder / own_for[run["role"]]) if run["role"] in own_for else ""
        return ([sys.executable, str(script)] + (["--resume", run["resume"]] if run["resume"] else []),
                {"FAKE_ROLE": run["role"], "FAKE_OWN": own, **env})

    def parse(stdout):
        data = json.loads(stdout)
        limit = None
        if "limit" in data:  # FAKE_LIMIT_<role>: an ISO time, or "" for a limit with no readable reset time
            until = datetime.fromisoformat(data["limit"].replace("Z", "+00:00")) if data["limit"] else None
            limit = {"message": "You've hit your limit", "until": until}
        return {"session_id": data["session_id"], "model": "m", "usage": None, "cost_usd": data["cost"],
                "cost_source": "cli", "cost_by_model": {"m": data["cost"]}, "error": limit is not None,
                "limit": limit}

    return types.SimpleNamespace(NAME="fake", build=build, parse=parse)


class FakePipeline:
    def __init__(self, first):
        self.first, self.daily, self.learn_files, self.finished = first, False, [], []
        self.begun = []

    def begin(self, row):
        self.begun.append(row[3])
        return row[2], self.first.pop(row[2], [])

    def after(self, job_id, dones):
        self.finished.append((job_id, dones))
        return []

    def learn(self):
        return []


class LoopCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        agents = self.repo / "factory" / "agents"
        agents.mkdir(parents=True)
        for role, access in (("builder", "write"), ("reviewer-code", "read"), ("reviewer-ux", "read")):
            (agents / f"{role}.md").write_text(f"---\nname: {role}\naccess: {access}\n---\nBody of {role}.\n")
        self.script = self.repo / "agent.py"
        self.script.write_text(AGENT)
        self.folder = self.repo / "factory" / "jobs" / "004-x"
        self.folder.mkdir(parents=True)
        self.tree = self.repo / "wt"
        self.tree.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.tree, check=True)
        self.cli = FakeCli(self.repo)
        self.cli.answer("job", "queue", out="resume\t12\t004-x\tbuild\tround 1\n")
        self.cli.answer("job", "watch", out="WATCH: off\n")
        self.lines = []
        self.env = {}

    def spawn(self, role, own=(), **kw):
        return Spawn("004-x", role, "PROMPT", self.tree, self.folder, own, "m", "high", **kw)

    own_for = {}

    def loop(self, spawns):
        self.pipe = FakePipeline({"004-x": spawns})
        rt = fake_runtime(self.script, self.own_for, self.env)
        return loop_mod.Loop(self.cli, self.pipe, rt, say=self.lines.append, poll=0.05)

    def recorded(self):
        return [json.loads(stdin) for args, stdin in self.cli.calls if args[:2] == ("job", "record-run")]


class LoopTest(LoopCase):
    def test_runs_a_batch_records_it_and_hands_it_to_the_pipeline(self):
        self.own_for = {"reviewer-code": "round-1/review-code.md", "reviewer-ux": "round-1/review-ux.md"}
        lp = self.loop([self.spawn("reviewer-code", ("round-1/review-code.md",)),
                        self.spawn("reviewer-ux", ("round-1/review-ux.md",))])
        self.assertEqual(lp.run(), 0)
        (job_id, dones), = self.pipe.finished
        self.assertEqual([d.ok for d in dones], [True, True])
        self.assertEqual([d.session_id for d in dones], ["sess-reviewer-code", "sess-reviewer-ux"])
        runs = self.recorded()
        self.assertEqual(sorted(r["role"] for r in runs), ["reviewer-code", "reviewer-ux"])
        self.assertEqual({r["cost_usd"] for r in runs}, {0.5})
        self.assertIn("SPENT: $1.00", self.lines)
        self.assertEqual(len(self.cli.called("job", "sync", "004-x")), 2)
        prompt_files = list((self.folder / "runs").glob("*-reviewer-code.prompt.md"))
        self.assertEqual(prompt_files[0].read_text(), "PROMPT")

    def test_an_adapter_may_rewrite_the_prompt_file_before_it_is_read(self):
        lp = self.loop([self.spawn("builder")])
        build = lp.rt.build

        def rewriting(run):
            run["prompt_path"].write_text("SYSTEM\n\n" + run["prompt_path"].read_text())
            return build(run)

        lp.rt.build = rewriting
        lp.run()
        prompt, = (self.folder / "runs").glob("*-builder.prompt.md")
        self.assertEqual(prompt.read_text(), "SYSTEM\n\nPROMPT")

    def test_watch_comes_first_and_the_run_ends_with_report_and_digest(self):
        # Was the skill's /factory run steps 1 and 6.
        self.cli.answer("job", "watch", out="WATCH: 003-y red\n")
        self.cli.answer("job", "digest", out="DIGEST: posted\n")
        self.loop([]).run()
        jobs = [a for a, _ in self.cli.calls if a[0] == "job"]
        self.assertEqual(jobs[0], ("job", "watch"))
        self.assertIn("WATCH: 003-y red", self.lines)
        self.assertLess(jobs.index(("job", "report", "--write")), jobs.index(("job", "digest")))
        self.assertIn("DIGEST: posted", self.lines)

    def test_a_failing_agent_is_retried_once_then_reported(self):
        self.env = {"FAKE_EXIT_builder": "1"}
        lp = self.loop([self.spawn("builder")])
        lp.run()
        (_, (done,)), = self.pipe.finished
        self.assertFalse(done.ok)
        self.assertIn("twice", done.note)
        self.assertEqual(len(self.recorded()), 2)

    def test_failed_resume_falls_back_to_a_fresh_agent(self):
        self.env = {"FAKE_EXIT_builder": "1"}
        lp = self.loop([self.spawn("builder", resume="old", fresh_prompt="FRESH")])
        lp.run()
        self.assertEqual(len(self.recorded()), 3)   # resume, then a fresh agent twice
        prompts = sorted(p.read_text() for p in (self.folder / "runs").glob("*-builder.prompt.md"))
        self.assertIn("FRESH", prompts)

    def test_read_only_violation_fails_the_batch_and_quarantines(self):
        self.own_for = {"reviewer-code": "round-1/review-code.md"}
        self.env = {"FAKE_STRAY": str(self.folder / "spec.md")}
        lp = self.loop([self.spawn("reviewer-code", ("round-1/review-code.md",))])
        lp.run()
        (_, (done,)), = self.pipe.finished
        self.assertFalse(done.ok)
        self.assertIn("wrote files it doesn't own: spec.md", done.note)
        self.assertTrue((self.folder / "runs" / "round-1--review-code.md.rejected").exists())

    def test_paused_queue_starts_nothing(self):
        self.cli.answer("job", "queue", out="PAUSED: main is red (since t; …)\nwait\t12\t004-x\tbuild\tpaused\n")
        lp = self.loop([self.spawn("builder")])
        lp.run()
        self.assertEqual(self.pipe.finished, [])
        self.assertIn("PAUSED: main is red (since t; …)", self.lines)

    def test_a_job_that_becomes_runnable_during_the_run_is_begun_again(self):
        self.cli.answer("job", "queue", out="resume\t12\t004-x\tneeds-human\tPR feedback\n")
        lp = self.loop([self.spawn("builder")])
        lp.fill(None)
        lp.drain()
        self.cli.answer("job", "queue", out="resume\t12\t004-x\tbuild\tPR feedback\n")
        lp.fill(None)
        self.assertEqual(self.pipe.begun, ["needs-human", "build"])

    def test_a_job_that_stopped_in_the_same_state_is_not_begun_again(self):
        self.cli.answer("job", "queue", out="resume\t12\t004-x\tbuild\tround 1\n")
        lp = self.loop([self.spawn("builder")])
        lp.fill(None)
        lp.drain()
        lp.fill(None)
        self.assertEqual(self.pipe.begun, ["build"])

    def test_no_job_starts_while_every_slot_holds_a_live_batch(self):
        self.cli.answer("job", "queue", out="resume\t13\t005-y\tbuild\tround 1\n")
        lp = self.loop([self.spawn("builder")])
        lp.concurrency = 1
        lp.batches["004-x"] = {"spawns": [], "runs": {}, "done": {}, "snap": None}
        lp.fill(None)
        self.assertEqual(self.pipe.begun, [])

    def test_run_one_issue_ignores_others(self):
        lp = self.loop([self.spawn("builder")])
        lp.run(only=99)
        self.assertEqual(self.pipe.finished, [])

    def test_stop_kills_running_agents(self):
        self.env = {"FAKE_SLEEP": "30"}
        lp = self.loop([self.spawn("builder")])
        lp.fill(None)
        procs = [r["proc"] for b in lp.batches.values() for r in b["runs"].values()]
        lp.stop()
        for p in procs:
            self.assertIsNotNone(p.wait(timeout=5))


class OrchestrateScriptTest(unittest.TestCase):
    def test_usage_on_bad_arguments(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = InstalledProject(tmp).root / "factory" / "bin" / "orchestrate"
            res = subprocess.run([sys.executable, str(script), "nonsense"], capture_output=True, text=True)
            self.assertEqual(res.returncode, 2)
            self.assertIn("orchestrate run", res.stderr)
            self.assertTrue(os.access(script, os.X_OK))

    FAKE_JOB = """import json, os, sys
with open(os.environ["FAKE_RECORD"], "a") as f:
    f.write(json.dumps({"tool": "job", "args": sys.argv[1:],
                        "token": "CLAUDE_CODE_OAUTH_TOKEN" in os.environ}) + "\\n")
answers = {"watch": "WATCH: off", "queue": "resume\\t12\\t004-x\\tspec\\tround 0",
           "ensure-worktree": "WORKTREE: 004-x present", "agent": "model=haiku effort=low",
           "advance": "BUDGET: 004-x → needs-human (test)"}
if sys.argv[1] in answers:
    print(answers[sys.argv[1]])
"""
    FAKE_CLAUDE = """import json, os, sys
with open(os.environ["FAKE_RECORD"], "a") as f:
    f.write(json.dumps({"tool": "claude", "token": os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")}) + "\\n")
print(json.dumps({"type": "result", "session_id": "s", "is_error": False, "total_cost_usd": 0.01}))
"""

    def project(self, root):
        """A project with the vendored orchestrate, lib, agents and settings, a fake job and one spec job."""
        vendor = PLUGIN / "vendor" / "factory" / "factory"
        (root / "factory" / "bin").mkdir(parents=True)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)  # orchestrate takes its lock in the git dir
        shutil.copy2(vendor / "bin" / "orchestrate", root / "factory" / "bin" / "orchestrate")
        for name in ("lib", "agents"):
            shutil.copytree(vendor / name, root / "factory" / name, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(vendor / "runner-settings.json", root / "factory" / "runner-settings.json")
        (root / "factory" / "config.json").write_text(json.dumps({"base_branch": "main"}))
        (root / "factory" / "bin" / "job").write_text(self.FAKE_JOB)
        worktree = root / ".worktrees" / "004-x"
        worktree.mkdir(parents=True)
        subprocess.run(["git", "init", "-q"], cwd=worktree, check=True)
        folder = root / "factory" / "jobs" / "004-x"
        folder.mkdir(parents=True)
        (folder / "job.json").write_text(json.dumps({"id": "004-x", "issue": 12, "stage": "spec", "round": 0,
                                                     "worktree": str(worktree), "branch": "factory/004-x"}))
        fakebin = root / "fakebin"
        fakebin.mkdir()
        (fakebin / "claude").write_text(f"#!{sys.executable}\n{self.FAKE_CLAUDE}")
        (fakebin / "claude").chmod(0o755)
        return fakebin

    def orchestrate(self, root, path):
        record = root / "record.jsonl"
        env = {**os.environ, "PATH": path, "FAKE_RECORD": str(record), "CLAUDE_CODE_OAUTH_TOKEN": "tok",
               "ANTHROPIC_API_KEY": "key"}
        res = subprocess.run([sys.executable, str(root / "factory" / "bin" / "orchestrate"), "run", "12"],
                             capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL, timeout=60)
        calls = [json.loads(line) for line in record.read_text().splitlines()] if record.exists() else []
        return res, calls

    def test_only_agents_get_the_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fakebin = self.project(root)
            res, calls = self.orchestrate(root, os.pathsep.join((str(fakebin), "/usr/bin", "/bin")))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual([c["token"] for c in calls if c["tool"] == "claude"], ["tok"])
        jobs = [c for c in calls if c["tool"] == "job"]
        self.assertIn(["record-run", "004-x", "spec-writer"], [c["args"] for c in jobs])
        self.assertEqual([c["args"] for c in jobs if c["token"]], [])

    def test_refuses_before_any_job_when_the_cli_is_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.project(root)
            res, calls = self.orchestrate(root, os.pathsep.join(("/usr/bin", "/bin")))
        self.assertEqual(res.returncode, 1)
        self.assertIn("claude not found on PATH", res.stderr)
        self.assertEqual(calls, [])

    def test_leaves_no_bytecode_in_the_project(self):
        """The runner skips a dirty tree, so importing factory/lib must not write __pycache__ there."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vendor = PLUGIN / "vendor" / "factory" / "factory"
            (root / "factory" / "bin").mkdir(parents=True)
            shutil.copy2(vendor / "bin" / "orchestrate", root / "factory" / "bin" / "orchestrate")
            shutil.copytree(vendor / "lib", root / "factory" / "lib",
                            ignore=shutil.ignore_patterns("__pycache__"))
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)  # a legacy install: home is the repo
            res = subprocess.run([sys.executable, str(root / "factory" / "bin" / "orchestrate"), "nonsense"],
                                 capture_output=True, text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": ""})
            self.assertEqual(res.returncode, 2, res.stderr)
            self.assertEqual(list(root.rglob("__pycache__")), [])


class LimitTest(LoopCase):
    """A usage limit stops the run without retrying or escalating; the next run waits for the reset."""

    def limited_file(self):
        return self.repo / "factory" / "jobs" / "limited.json"

    def test_a_limit_is_neither_retried_nor_escalated(self):
        self.env = {"FAKE_LIMIT_builder": "2099-01-01T00:00:00Z"}
        lp = self.loop([self.spawn("builder")])
        self.assertEqual(lp.run(), 0)
        self.assertEqual(self.pipe.finished, [])
        self.assertEqual(len(self.recorded()), 1)
        self.assertIn("LIMITED: until 2099-01-01T00:00:00Z", self.lines)
        self.assertEqual(json.loads(self.limited_file().read_text())["until"], "2099-01-01T00:00:00Z")

    def test_a_limit_starts_nothing_else(self):
        self.env = {"FAKE_LIMIT_builder": "2099-01-01T00:00:00Z"}
        self.loop([self.spawn("builder")]).run()
        self.assertEqual(len(self.cli.called("job", "queue")), 1)

    def test_a_limit_with_no_reset_time_waits_an_hour(self):
        self.env = {"FAKE_LIMIT_builder": ""}
        before = datetime.now(timezone.utc)
        self.loop([self.spawn("builder")]).run()
        until = datetime.fromisoformat(json.loads(self.limited_file().read_text())["until"].replace("Z", "+00:00"))
        self.assertGreaterEqual(until, before + timedelta(minutes=59))
        self.assertLessEqual(until, before + timedelta(minutes=61))

    def test_a_run_during_a_limit_starts_nothing(self):
        self.limited_file().write_text(json.dumps({"until": "2099-01-01T00:00:00Z"}))
        lp = self.loop([self.spawn("builder")])
        self.assertEqual(lp.run(), 0)
        self.assertEqual(self.cli.called("job", "queue"), [])
        self.assertEqual(self.recorded(), [])
        self.assertIn("LIMITED: until 2099-01-01T00:00:00Z", self.lines)

    def test_an_expired_limit_is_cleared_and_the_run_goes_ahead(self):
        self.limited_file().write_text(json.dumps({"until": "2000-01-01T00:00:00Z"}))
        lp = self.loop([self.spawn("builder")])
        self.assertEqual(lp.run(), 0)
        self.assertFalse(self.limited_file().exists())
        self.assertEqual(len(self.pipe.finished), 1)


if __name__ == "__main__":
    unittest.main()
