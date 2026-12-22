# Run limit and pinned merge Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stop any agent that runs past a per-role time limit and hand its job
to a human, and merge a PR only at the exact commit the merge gate checked.

**Spec:** `docs/superpowers/specs/2026-12-22-run-limit-and-pinned-merge-design.md`. Read it first.

**Architecture:** `Loop` already polls every running agent, so the limit check
lives in that poll: SIGTERM at the limit, SIGKILL 10 seconds later, then one
"timed out" branch in `finish` that skips the retry and the fresh start. The
job reaches `needs-human` through the existing failed-agent path
(`Pipeline.after`). Limits come from `config.json` through one function that
`bin/orchestrate` and `bin/doctor` share. `cmd_merge` reads the commit the gate
wrote to `merge-checks.md`, waits for GitHub to show it as the PR head, and
passes it to `gh pr merge --match-head-commit`.

**Tech Stack:** Python 3.10+ standard library, `unittest`, git, the `gh` CLI
(faked in tests). No new dependencies.

**Rules for every task** (from AGENTS.md):
- Edits under `plugin/vendor/` go in their own commits, never mixed with test or
  doc edits. `plugin/vendor/known-hashes.json` is committed alone after each one.
  Run `scripts/known-hashes` *before* `scripts/check --fast`, which fails on
  unlisted versions.
- Write tests first, but commit them right after the vendored change they cover.
  The suite is green at the end of each task, not after every commit within it.
- Commit messages: conventional, imperative, no attribution trailer.
- Never edit the installed factory in the factory home, only `plugin/vendor/factory/`.
- Diffs below are exact. Apply them by hand, or save one to a file and run
  `git apply <file>` from the repo root.

---

## File map

**Vendored factory (`plugin/vendor/factory/factory/`)**
- Modify `lib/orchestrator/loop.py`: limit check, timed-out result, `run_minutes()`, `run_minutes_problems()`.
- Modify `bin/orchestrate`: validate `run_minutes`, pass limits in seconds to `Loop`.
- Modify `bin/doctor`: `run_minutes_checks()`.
- Modify `config.json`: the `run_minutes` key.
- Modify `bin/job`: `wait_for_head()` and the pinned merge in `cmd_merge`.

**Tests (`tests/`)**
- Create `test_run_limit.py`, `merge_fakes.py` (shared fakes), `test_merge_pin.py`.
- Modify `test_doctor.py`, `test_orchestrate_env.py`, `test_orchestrate_lock.py` (Part 1);
  `test_pr_checks.py`, `test_run_fixes.py`, `test_pr_feedback.py` (Part 2).

**Docs:** `plugin/README.md`.

Tasks 1 and 2 are Part 1, Task 3 is Part 2. The parts are independent: either
can ship alone.

---

# Part 1: a time limit per run

### Task 1: Stop an agent past its limit

**Files:**
- Create: `tests/test_run_limit.py`
- Modify: `plugin/vendor/factory/factory/lib/orchestrator/loop.py`

`Loop` gets a `limits` argument: seconds per role, `default` for the other
roles, `None` or absent for no limit. Nothing passes it yet, so behaviour is
unchanged until Task 2.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_run_limit.py`. `LoopCase` and `loop_mod` come from `tests/test_loop.py`.

```python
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


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run two of them to see them fail**

Without the limit, each stuck agent hangs for its full 12 seconds and is then
retried, so don't run the whole module yet.

Run: `cd tests && python3 -m unittest test_run_limit.RunLimitTest.test_a_stuck_agent_and_its_children_are_stopped_without_a_retry test_run_limit.RunLimitTest.test_an_agent_inside_its_limit_or_without_one_is_left_alone`

Expected: about 30 seconds, then FAILED. The first test's note isn't
`stopped after …`; the second raises `KeyError: 'timed_out'`.

- [ ] **Step 3: Implement the limit in `loop.py`**

The branch in `finish` sits after the usage-limit branch, which keeps its
handling, and before the resume and retry branches, which a timeout must skip.
`log_tail` is the existing "failed twice" text, moved so both messages share it.

```diff
diff --git a/plugin/vendor/factory/factory/lib/orchestrator/loop.py b/plugin/vendor/factory/factory/lib/orchestrator/loop.py
--- a/plugin/vendor/factory/factory/lib/orchestrator/loop.py
+++ b/plugin/vendor/factory/factory/lib/orchestrator/loop.py
@@ -18,23 +18,26 @@ REFILL_SECONDS = 60  # how often a running batch lets the queue look again for r
 LOG_TAIL = 40
 LIMIT_WAIT = timedelta(hours=1)  # when a usage limit names no reset time
 UTC_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
+STOP_SECONDS = 10  # between SIGTERM and SIGKILL for an agent past its time limit
 
 
 def utc(fmt=UTC_FORMAT):
     return datetime.now(timezone.utc).strftime(fmt)
 
 
-def kill_group(proc):
+def kill_group(proc, sig=signal.SIGKILL):
     try:
-        os.killpg(proc.pid, signal.SIGKILL)
+        os.killpg(proc.pid, sig)
     except (ProcessLookupError, PermissionError):
         pass  # the group already exited
 
 
 class Loop:
-    def __init__(self, cli, pipeline, runtime, say=print, poll=POLL_SECONDS, agent_env=None, concurrency=1):
+    def __init__(self, cli, pipeline, runtime, say=print, poll=POLL_SECONDS, agent_env=None, concurrency=1,
+                 limits=None):
         self.cli, self.pipe, self.rt, self.say, self.poll = cli, pipeline, runtime, say, poll
         self.concurrency = concurrency
+        self.limits = dict(limits or {})  # seconds per role, `default` for the rest; None or absent: no limit
         self.agent_env = dict(agent_env or {})  # credentials only agents get
         self.repo = cli.repo
         self.factory = cli.factory
@@ -64,7 +67,8 @@ class Loop:
                "prompt_path": runs / f"{stem}.prompt.md", "settings_dir": runs, "stem": stem, "resume": spawn.resume,
                "session_id": None if spawn.resume else str(uuid.uuid4())}
         argv, env = self.rt.build(run)
-        record = {"spawn": spawn, "stem": stem, "runs": runs, "started": utc(), "proc": None}
+        record = {"spawn": spawn, "stem": stem, "runs": runs, "started": utc(), "proc": None,
+                  "clock": time.monotonic(), "stopped": None}  # stopped: when its time limit ended it
         try:
             with (runs / f"{stem}.prompt.md").open() as stdin, (runs / f"{stem}.out").open("w") as out, \
                     (runs / f"{stem}.log").open("w") as err:
@@ -75,6 +79,34 @@ class Loop:
             return
         batch["runs"][i] = record
 
+    def limit_key(self, role):
+        return role if role in self.limits else "default"
+
+    def enforce_limit(self, record):
+        """SIGTERM a running agent that is past its time limit, and SIGKILL it if that doesn't end it."""
+        now, role = time.monotonic(), record["spawn"].role
+        if record["stopped"] is not None:
+            if now - record["stopped"] >= STOP_SECONDS:
+                kill_group(record["proc"])
+            return
+        limit = self.limits.get(self.limit_key(role))
+        if limit is not None and now - record["clock"] >= limit:
+            record["stopped"] = now
+            self.say(f"{record['spawn'].job_id}: {role} reached its time limit; stopping it")
+            kill_group(record["proc"], signal.SIGTERM)
+
+    def timeout_note(self, record, parsed):
+        key = self.limit_key(record["spawn"].role)
+        note = f"stopped after {self.limits[key] / 60:g} minutes (run_minutes.{key})."
+        if (parsed or {}).get("cost_usd") is None:
+            note += " This run's cost is unknown and isn't in the job's total."
+        return f"{note} {self.log_tail(record)}"
+
+    def log_tail(self, record):
+        log = record["runs"] / f"{record['stem']}.log"
+        tail = "\n".join(log.read_text(errors="replace").splitlines()[-LOG_TAIL:])
+        return f"Last lines of runs/{log.name}:\n\n```\n{tail}\n```"
+
     def finish(self, key, i, record, code):
         batch, spawn = self.batches[key], record["spawn"]
         text = (record["runs"] / f"{record['stem']}.out").read_text()
@@ -90,6 +122,10 @@ class Loop:
             batch["done"][i] = Done(spawn, False, parsed.get("session_id"), "usage limit")
             batch["limited"] = True
             return
+        if record["stopped"] is not None:
+            # No retry and no fresh start: either would spend the same again.
+            batch["done"][i] = Done(spawn, False, None, self.timeout_note(record, parsed))
+            return
         if problem and spawn.resume:
             fresh = replace(spawn, resume=None, prompt=spawn.fresh_prompt or spawn.prompt, fresh_prompt=None)
             self.say(f"{spawn.job_id}: {spawn.role} couldn't resume ({problem}); starting a fresh one")
@@ -102,10 +138,7 @@ class Loop:
                 self.say(f"{spawn.job_id}: {spawn.role} failed ({problem}); trying once more")
                 self.launch(key, i, spawn)
                 return
-            log = record["runs"] / f"{record['stem']}.log"
-            tail = "\n".join(log.read_text(errors="replace").splitlines()[-LOG_TAIL:])
-            batch["done"][i] = Done(spawn, False, None,
-                                    f"failed twice ({problem}). Last lines of runs/{log.name}:\n\n```\n{tail}\n```")
+            batch["done"][i] = Done(spawn, False, None, f"failed twice ({problem}). {self.log_tail(record)}")
             return
         batch["done"][i] = Done(spawn, True, parsed.get("session_id"))
         if spawn.role.startswith("reviewer-"):
@@ -141,7 +174,8 @@ class Loop:
                 "effort": spawn.effort, "session_id": p.get("session_id"), "started": record["started"],
                 "ended": utc(), "exit": code, "usage": p.get("usage"), "cost_usd": p.get("cost_usd"),
                 "cost_source": p.get("cost_source"), "cost_by_model": p.get("cost_by_model") or {},
-                "cost_cumulative": bool(p.get("cost_cumulative")), "log": f"runs/{record['stem']}.log"}
+                "cost_cumulative": bool(p.get("cost_cumulative")), "log": f"runs/{record['stem']}.log",
+                "timed_out": record["stopped"] is not None}
         out = self.cli.job("record-run", spawn.job_id, spawn.role, stdin=json.dumps(data))
         if not out.ok:
             self.say(f"{spawn.job_id}: record-run failed: {out.text}")
@@ -195,6 +229,7 @@ class Loop:
             for i, record in list(batch["runs"].items()):
                 code = record["proc"].poll()
                 if code is None:
+                    self.enforce_limit(record)
                     continue
                 kill_group(record["proc"])  # on purpose: stops dev servers the agent left behind
                 del batch["runs"][i]
```

- [ ] **Step 4: Run the tests**

Run: `cd tests && python3 -m unittest test_run_limit test_loop`

Expected: `Ran 28 tests`, `OK`.

- [ ] **Step 5: Commit**

```bash
scripts/known-hashes && scripts/check --fast
git add plugin/vendor/factory/factory/lib/orchestrator/loop.py
git commit -m "feat: stop an agent that runs past its time limit"
git add plugin/vendor/known-hashes.json
git commit -m "chore: refresh known hashes"
git add tests/test_run_limit.py
git commit -m "test: cover the agent time limit"
```

### Task 2: Configure the limits

**Files:**
- Modify: `plugin/vendor/factory/factory/lib/orchestrator/loop.py`, `bin/orchestrate`, `bin/doctor`, `config.json` (the last three also under `plugin/vendor/factory/factory/`)
- Modify: `tests/test_run_limit.py`, `tests/test_doctor.py`, `tests/test_orchestrate_env.py`, `tests/test_orchestrate_lock.py`
- Modify: `plugin/README.md`

Installs whose `config.json` has no `run_minutes` get the built-in 90 and 45.

- [ ] **Step 1: Write the failing tests**

The two fake loops need the new `limits` argument because `orchestrate` will pass it.

```diff
diff --git a/tests/test_doctor.py b/tests/test_doctor.py
--- a/tests/test_doctor.py
+++ b/tests/test_doctor.py
@@ -84,6 +84,27 @@ class DoctorTest(DoctorCase):
         (self.p.factory / "manifest.json").unlink()
         self.assertFails("files", "factory/manifest.json missing")
 
+    def run_minutes(self, value):
+        def change(text):
+            return json.dumps({**json.loads(text), "run_minutes": value})
+        self.edit("factory/config.json", change)
+        return self.doctor("--fast").stdout
+
+    def test_a_bad_run_limit_fails(self):
+        out = self.run_minutes({"builder": 0, "bilder": 5})
+        self.assertIn("FAIL config: ", out)
+        self.assertIn("run_minutes.builder must be a positive integer or null, not 0", out)
+        self.assertIn("run_minutes.bilder isn't an agent role or default", out)
+
+    def test_a_run_limit_that_cannot_help_warns(self):
+        out = self.run_minutes({"builder": 120, "default": None})
+        self.assertIn("run_minutes.builder (120) isn't below runner.max_minutes (120)", out)
+        self.assertIn("run_minutes.default is null: a stuck agent is never stopped", out)
+        self.assertNotIn("FAIL config", out)
+
+    def test_the_default_run_limits_are_fine(self):
+        self.assertNotIn("run_minutes", self.doctor("--fast").stdout)
+
     def test_missing_budgets_fails(self):
         def change(text):
             cfg = json.loads(text)
diff --git a/tests/test_orchestrate_env.py b/tests/test_orchestrate_env.py
--- a/tests/test_orchestrate_env.py
+++ b/tests/test_orchestrate_env.py
@@ -1,3 +1,4 @@
+import io
 import os
 import signal
 import tempfile
@@ -23,8 +24,10 @@ class OrchestrateEnvTest(unittest.TestCase):
         seen = self.seen
 
         class RecordingLoop:
-            def __init__(self, cli, pipeline, runtime, say=print, agent_env=None, concurrency=1):
+            def __init__(self, cli, pipeline, runtime, say=print, agent_env=None, concurrency=1,
+                         limits=None):
                 seen["agent_env"] = dict(agent_env or {})
+                seen["limits"] = limits
 
             def run(self, issue):
                 seen["environ"] = dict(os.environ)
@@ -51,6 +54,18 @@ class OrchestrateEnvTest(unittest.TestCase):
                      "OPENAI_API_KEY", "CODEX_API_KEY", "CURSOR_API_KEY"):
             os.environ.pop(name, None)
 
+    def test_the_loop_gets_the_run_limits_in_seconds(self):
+        with mock.patch.dict(CONFIG, {"run_minutes": {"builder": None, "default": 2}}):
+            self.assertEqual(self.orch.main(["run"]), 0)
+        self.assertEqual(self.seen["limits"], {"builder": None, "default": 120})
+
+    def test_a_bad_run_limit_starts_nothing(self):
+        with mock.patch.dict(CONFIG, {"run_minutes": {"builder": "90"}}), \
+                mock.patch("sys.stderr", new_callable=io.StringIO) as err:
+            self.assertEqual(self.orch.main(["run"]), 1)
+        self.assertIn("run_minutes.builder must be a positive integer or null", err.getvalue())
+        self.assertNotIn("limits", self.seen)
+
     def test_agents_get_only_the_runtime_s_own_credential(self):
         env = {"OPENAI_API_KEY": "sk-test", "ANTHROPIC_API_KEY": "leak", "ANTHROPIC_PROVIDER_KEY": "leak"}
         with mock.patch.dict(os.environ, env):
diff --git a/tests/test_orchestrate_lock.py b/tests/test_orchestrate_lock.py
--- a/tests/test_orchestrate_lock.py
+++ b/tests/test_orchestrate_lock.py
@@ -40,7 +40,8 @@ class OrchestrateLockTest(unittest.TestCase):
         test = self
 
         class FakeLoop:
-            def __init__(self, cli, pipeline, runtime, say=print, agent_env=None, concurrency=1):
+            def __init__(self, cli, pipeline, runtime, say=print, agent_env=None, concurrency=1,
+                         limits=None):
                 test.constructed.append(self)
 
             def run(self, issue):
diff --git a/tests/test_run_limit.py b/tests/test_run_limit.py
--- a/tests/test_run_limit.py
+++ b/tests/test_run_limit.py
@@ -119,5 +119,23 @@ class RunLimitTest(LoopCase):
         self.assertEqual({job: dones[0].ok for job, dones in self.pipe.finished}, {"004-x": False, "005-y": True})
 
 
+class RunMinutesConfigTest(unittest.TestCase):
+    ROLES = ("builder", "approver")
+
+    def test_the_built_in_limits_fill_what_config_leaves_out(self):
+        self.assertEqual(loop_mod.run_minutes({}), {"builder": 90, "default": 45})
+        self.assertEqual(loop_mod.run_minutes({"run_minutes": {"default": None}}), {"builder": 90, "default": None})
+
+    def test_problems(self):
+        def problems(value):
+            return loop_mod.run_minutes_problems({"run_minutes": value}, self.ROLES)
+        self.assertEqual(loop_mod.run_minutes_problems({}, self.ROLES), [])
+        self.assertEqual(problems({"builder": 5, "approver": None, "default": 1}), [])
+        self.assertIn("must be an object", problems(45)[0])
+        self.assertIn("run_minutes.bilder isn't an agent role", problems({"bilder": 5})[0])
+        for bad in (0, -1, 1.5, True, "45"):
+            self.assertIn("run_minutes.builder must be a positive integer or null", problems({"builder": bad})[0])
+
+
 if __name__ == "__main__":
     unittest.main()
```

- [ ] **Step 2: Run them to see them fail**

Run: `cd tests && python3 -m unittest test_run_limit.RunMinutesConfigTest test_orchestrate_env test_doctor.DoctorTest.test_a_bad_run_limit_fails test_doctor.DoctorTest.test_a_run_limit_that_cannot_help_warns`

Expected: `FAILED (failures=4, errors=2)`. The errors say `loop` has no
attribute `run_minutes` or `run_minutes_problems`.

- [ ] **Step 3: Implement the setting**

```diff
diff --git a/plugin/vendor/factory/factory/bin/doctor b/plugin/vendor/factory/factory/bin/doctor
--- a/plugin/vendor/factory/factory/bin/doctor
+++ b/plugin/vendor/factory/factory/bin/doctor
@@ -27,6 +27,7 @@ sys.dont_write_bytecode = True  # __pycache__ in factory/lib would make the chec
 import layout  # noqa: E402
 import runtimes  # noqa: E402
 import state_hash  # noqa: E402
+from orchestrator.loop import run_minutes, run_minutes_problems  # noqa: E402
 
 REPO = layout.repo_of(HOME)
 IS_HOME = layout.is_home(HOME)
@@ -71,6 +72,21 @@ def model_entries(cfg):
             yield f"surface_reviewers.{surface}.{role}", entry
 
 
+def run_minutes_checks(cfg):
+    bad = run_minutes_problems(cfg, AGENTS)
+    if bad:
+        return [fail(text) for text in bad]
+    tick = (cfg.get("runner") or {}).get("max_minutes")
+    problems = []
+    for role, minutes in run_minutes(cfg).items():
+        if minutes is None:
+            problems.append(warn(f"run_minutes.{role} is null: a stuck agent is never stopped"))
+        elif isinstance(tick, int) and minutes >= tick:
+            problems.append(warn(f"run_minutes.{role} ({minutes}) isn't below runner.max_minutes ({tick}): "
+                                 "the runner would stop the whole run first"))
+    return problems
+
+
 def check_config():
     cfg = json.loads((FACTORY / "config.json").read_text(encoding="utf-8"))
     problems = []
@@ -107,6 +123,7 @@ def check_config():
             v = budget.get(key)
             if v is not None and (isinstance(v, bool) or not isinstance(v, int) or v <= 0):
                 problems.append(fail(f"budgets.{key} must be a positive integer or null, not {v!r}"))
+    problems += run_minutes_checks(cfg)
     learning = cfg.get("learning")
     if not isinstance(learning, dict):
         problems.append(fail("learning missing; expected threshold, window_days and tags"))
diff --git a/plugin/vendor/factory/factory/bin/orchestrate b/plugin/vendor/factory/factory/bin/orchestrate
--- a/plugin/vendor/factory/factory/bin/orchestrate
+++ b/plugin/vendor/factory/factory/bin/orchestrate
@@ -37,7 +37,7 @@ sys.dont_write_bytecode = True  # __pycache__ in factory/lib would make the chec
 import layout  # noqa: E402
 import runtimes  # noqa: E402
 from orchestrator.jobcli import JobCli  # noqa: E402
-from orchestrator.loop import Loop  # noqa: E402
+from orchestrator.loop import Loop, run_minutes, run_minutes_problems  # noqa: E402
 from orchestrator.pipeline import Pipeline  # noqa: E402
 
 REPO = layout.repo_of(HOME)
@@ -129,6 +129,11 @@ def main(argv):
     # `lock` stays open, and locked, until the process ends: the OS releases it even on SIGKILL.
     cli = JobCli(REPO, FACTORY)
     cfg = cli.config()
+    problems = run_minutes_problems(cfg, {p.stem for p in (FACTORY / "agents").glob("*.md")})
+    if problems:
+        print(f"orchestrate: factory/config.json: {'; '.join(problems)}", file=sys.stderr)
+        return 1
+    limits = {role: minutes and minutes * 60 for role, minutes in run_minutes(cfg).items()}
     name = cfg.get("runtime", "claude")
     # Agents get their runtime's credential back in their own environment; job, gate, gh, git and their
     # hooks never see any of them, and other runtimes' keys are dropped.
@@ -139,7 +144,7 @@ def main(argv):
         print(f"orchestrate: {runtime.BINARY} not found on PATH; install it, then run again", file=sys.stderr)
         return 1
     loop = Loop(cli, Pipeline(cli, say=say, caps=runtime.CAPS), runtime, say=say, agent_env=agent_env,
-                concurrency=cfg.get("concurrency", 1))
+                concurrency=cfg.get("concurrency", 1), limits=limits)
 
     def on_sigterm(signum, frame):
         loop.stop()
diff --git a/plugin/vendor/factory/factory/config.json b/plugin/vendor/factory/factory/config.json
--- a/plugin/vendor/factory/factory/config.json
+++ b/plugin/vendor/factory/factory/config.json
@@ -2,6 +2,7 @@
   "concurrency": 3,
   "max_rounds": 3,
   "budgets": { "job_usd": 25, "job_hours": 6, "daily_usd": 100, "job_runs": null, "daily_runs": null },
+  "run_minutes": { "builder": 90, "default": 45 },
   "learning": {
     "threshold": 3,
     "window_days": 30,
diff --git a/plugin/vendor/factory/factory/lib/orchestrator/loop.py b/plugin/vendor/factory/factory/lib/orchestrator/loop.py
--- a/plugin/vendor/factory/factory/lib/orchestrator/loop.py
+++ b/plugin/vendor/factory/factory/lib/orchestrator/loop.py
@@ -19,6 +19,24 @@ LOG_TAIL = 40
 LIMIT_WAIT = timedelta(hours=1)  # when a usage limit names no reset time
 UTC_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
 STOP_SECONDS = 10  # between SIGTERM and SIGKILL for an agent past its time limit
+RUN_MINUTES = {"builder": 90, "default": 45}  # used for whatever config.json `run_minutes` leaves out
+
+
+def run_minutes(cfg):
+    """config.json `run_minutes` over the built-in limits: minutes per role, `default` for the rest, None for no limit."""
+    return {**RUN_MINUTES, **cfg.get("run_minutes", {})}
+
+
+def run_minutes_problems(cfg, roles):
+    """What's wrong with config.json `run_minutes`; `roles` are the installed agents."""
+    conf = cfg.get("run_minutes", {})
+    if not isinstance(conf, dict):
+        return ["run_minutes must be an object of minutes per agent role, plus default"]
+    problems = [f"run_minutes.{key} isn't an agent role or default" for key in conf
+                if key != "default" and key not in roles]
+    problems += [f"run_minutes.{key} must be a positive integer or null, not {v!r}" for key, v in conf.items()
+                 if v is not None and (isinstance(v, bool) or not isinstance(v, int) or v <= 0)]
+    return problems
 
 
 def utc(fmt=UTC_FORMAT):
```

- [ ] **Step 4: Run the tests**

These don't depend on each other, so run them at the same time in two shells.

Run: `cd tests && python3 -m unittest test_run_limit test_loop test_orchestrate_env test_orchestrate_lock test_orchestrate_dry_run`

Run: `cd tests && python3 -m unittest test_doctor`

Expected: `OK` from both.

- [ ] **Step 5: Document the setting in `plugin/README.md`**

```diff
diff --git a/plugin/README.md b/plugin/README.md
--- a/plugin/README.md
+++ b/plugin/README.md
@@ -489,6 +489,18 @@ Set any of them to `null` to turn that limit off. Your feedback on an escalated
 job gives it a fresh allowance. Costs are API-equivalent estimates from the
 agents' token usage (`prices_usd_per_mtok`).
 
+### Run limits
+
+```json
+"run_minutes": { "builder": 90, "default": 45 }
+```
+
+The longest one agent may run, in minutes. Name any agent role; `default`
+covers the rest. An agent past its limit is stopped, not retried, and the job
+comes to you with its work still in the worktree; `job feedback` sends it on.
+`null` turns a limit off. Keep limits below `runner.max_minutes`, or the
+scheduled runner stops the whole run first. This limits time, not money.
+
 ### PR comments
 
 ```json
```

- [ ] **Step 6: Commit**

```bash
scripts/known-hashes && scripts/check --fast
git add plugin/vendor/factory/factory/lib/orchestrator/loop.py plugin/vendor/factory/factory/bin/orchestrate plugin/vendor/factory/factory/bin/doctor plugin/vendor/factory/factory/config.json
git commit -m "feat: add run_minutes limits to the config"
git add plugin/vendor/known-hashes.json
git commit -m "chore: refresh known hashes"
git add tests/test_run_limit.py tests/test_doctor.py tests/test_orchestrate_env.py tests/test_orchestrate_lock.py
git commit -m "test: cover the run_minutes setting"
```

```bash
git add plugin/README.md
git commit -m "docs: describe the run limits"
```

---

# Part 2: a pinned merge

### Task 3: Merge only the checked commit

**Files:**
- Create: `tests/merge_fakes.py`, `tests/test_merge_pin.py`
- Modify: `tests/test_pr_checks.py`, `tests/test_run_fixes.py`, `tests/test_pr_feedback.py`
- Modify: `plugin/vendor/factory/factory/bin/job` (`cmd_merge`)
- Modify: `plugin/README.md`

- [ ] **Step 1: Write the shared fakes**

`cmd_merge` will read `COMMIT` from the gate's `merge-checks.md`, the worktree's
`HEAD` and the PR's `headRefOid`. Existing tests fake none of these, so they
need fakes that agree on one commit. Create `tests/merge_fakes.py`:

```python
"""Fakes for tests that run `job merge` without a real worktree: git, and a merge gate that passes."""

import types

HEAD = "a" * 40


def fake_git(calls=None):
    """A `job.git` that succeeds at everything, answers `rev-parse HEAD` with HEAD and records into `calls`."""
    def git(job, *args, check=True):
        if calls is not None:
            calls.append(args)
        out = f"{HEAD}\n" if args == ("rev-parse", "HEAD") else ""
        return types.SimpleNamespace(returncode=0, stdout=out, stderr="")
    return git


def passing_gate(job_folder, commit=HEAD):
    """A stand-in for the `subprocess` module in bin/job: `gate <job> --merge` passes, having checked `commit`."""
    def run(argv, **kwargs):
        newest = max(job_folder.glob("round-*"), key=lambda p: int(p.name.removeprefix("round-")))
        (newest / "merge-checks.md").write_text(f"GATE: PASS\nCOMMIT: {commit}\n")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")
    return types.SimpleNamespace(run=run)
```

- [ ] **Step 2: Write the failing tests**

Create `tests/test_merge_pin.py`. It fakes the clock, so the 30-second wait takes no time:

```python
"""`job merge` merges only the commit its gate checked."""

import contextlib
import io
import unittest
from unittest import mock

from budget_case import BudgetCase
from merge_fakes import HEAD, fake_git, passing_gate

OTHER = "b" * 40


class MergePinTest(BudgetCase):
    def setUp(self):
        super().setUp()
        self.git_calls = []
        self.heads = [HEAD]  # what GitHub says the PR head is, one per read; the last repeats
        self.merged = False
        self.merge_error = None
        self.job.git = fake_git(self.git_calls)
        self.job.subprocess = passing_gate(self.d)
        self.job.gh_api_list = lambda path: []
        self.job.pr_comments = lambda job: []
        self.job.sync_main = lambda: None
        self.job.gh_json = self.pin_gh_json
        self.sleeps = []
        clock = [0.0]

        def sleep(seconds):
            self.sleeps.append(seconds)
            clock[0] += seconds
        for name, value in (("sleep", sleep), ("monotonic", lambda: clock[0])):
            patch = mock.patch.object(self.job.time, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        record = self.job.gh

        def gh(*args):
            out = record(*args)
            if args[:2] == ("pr", "merge"):
                if self.merge_error:
                    raise self.job.Refused(self.merge_error)
                self.merged = True
            return out
        self.job.gh = gh
        self.in_review()
        self.advance("approve")
        (self.d / "decision.md").write_text("APPROVE\n\n## Why\nfine\n")

    def pin_gh_json(self, *args):
        if args[:2] == ("pr", "view") and args[-1] == "headRefOid":
            return {"headRefOid": self.heads.pop(0) if len(self.heads) > 1 else self.heads[0]}
        if args[:2] == ("pr", "view"):
            return {"state": "MERGED" if self.merged else "OPEN", "isDraft": False, "body": self.pr_body}
        return self.fake_gh_json(*args)

    def merge(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.job.cmd_merge(self.job.load(self.job_id))
        return self.job.load(self.job_id)["stage"]

    def why(self):
        return (self.d / "decision.md").read_text()

    def test_the_merge_names_the_checked_commit(self):
        self.assertEqual(self.merge(), "merged")
        self.assertEqual(self.gh_calls("pr", "merge"),
                         [("pr", "merge", "12", "--merge", "--match-head-commit", HEAD)])

    def test_a_head_github_shows_late_still_merges(self):
        self.heads = [OTHER, OTHER, HEAD]
        self.assertEqual(self.merge(), "merged")
        self.assertEqual(len(self.sleeps), 2)

    def test_someone_elses_commit_is_never_merged(self):
        self.heads = [OTHER]
        self.assertEqual(self.merge(), "needs-human")
        self.assertEqual(self.gh_calls("pr", "merge"), [])
        self.assertIn("PR head is bbbbbbb, not the checked commit aaaaaaa", self.why())
        self.assertEqual(sum(self.sleeps), self.job.HEAD_WAIT_SECONDS)

    def test_a_refused_merge_is_not_tried_again_without_the_pin(self):
        self.merge_error = "Head branch was modified"
        self.assertEqual(self.merge(), "needs-human")
        self.assertEqual(len(self.gh_calls("pr", "merge")), 1)
        self.assertIn("Head branch was modified", self.why())

    def test_a_gate_that_checked_another_commit_stops_before_the_push(self):
        self.job.subprocess = passing_gate(self.d, commit=OTHER)
        self.assertEqual(self.merge(), "needs-human")
        self.assertEqual([c for c in self.git_calls if c[0] == "push"], [])
        self.assertIn("The merge gate checked bbbbbbb, but the worktree is at aaaaaaa", self.why())


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 3: Run them to see them fail**

Run: `cd tests && python3 -m unittest test_merge_pin`

Expected: `FAILED (failures=4)`. The merge call has no `--match-head-commit`, and someone
else's commit gets merged.

- [ ] **Step 4: Move the existing merge tests to the shared fakes**

```diff
diff --git a/tests/test_pr_checks.py b/tests/test_pr_checks.py
--- a/tests/test_pr_checks.py
+++ b/tests/test_pr_checks.py
@@ -1,12 +1,12 @@
 import contextlib
 import io
-import types
 import unittest
 from datetime import datetime, timedelta, timezone
 
 from budget_case import BudgetCase
+from merge_fakes import HEAD, fake_git, passing_gate
 
-SHA = "a" * 40
+SHA = HEAD
 JOB_URL = "https://github.com/o/r/actions/runs/11/job/22"
 LOG = "\n".join(["line one", "AssertionError: boom"])
 
@@ -20,16 +20,15 @@ class PrChecksTest(BudgetCase):
     def setUp(self):
         super().setUp()
         self.rollup = [check()]
-        self.pr_view = {"state": "OPEN", "isDraft": False, "body": ""}
+        self.pr_view = {"state": "OPEN", "isDraft": False, "body": "", "headRefOid": HEAD}
         self.read_error = None
         self.log = LOG
         self.log_error = None
         self.git_calls = []
         self.calls = []
         self.merged = False
-        ok = types.SimpleNamespace(returncode=0, stdout="", stderr="")
-        self.job.git = lambda job, *a, **k: self.git_calls.append(a) or ok
-        self.job.subprocess = types.SimpleNamespace(run=lambda *a, **k: ok)
+        self.job.git = fake_git(self.git_calls)
+        self.job.subprocess = passing_gate(self.d)
         self.job.gh_api_list = lambda path: []
         self.job.pr_comments = lambda job: []
         self.job.sync_main = lambda: None
@@ -234,7 +233,8 @@ class PrChecksTest(BudgetCase):
 
     def test_a_pr_view_without_a_rollup_key_merges(self):
         self.approved()
-        self.job.gh_json = lambda *a: ({"state": "MERGED" if self.merged else "OPEN", "isDraft": False, "body": ""}
+        self.job.gh_json = lambda *a: ({"state": "MERGED" if self.merged else "OPEN", "isDraft": False, "body": "",
+                                        "headRefOid": HEAD}
                                        if a[:2] == ("pr", "view") else self.fake_gh_json(*a))
         self.merge()
         self.assertEqual(self.current()["stage"], "merged")
diff --git a/tests/test_pr_feedback.py b/tests/test_pr_feedback.py
--- a/tests/test_pr_feedback.py
+++ b/tests/test_pr_feedback.py
@@ -1,12 +1,11 @@
 import contextlib
 import io
-import subprocess
 import tempfile
-import types
 import unittest
 from pathlib import Path
 
 from factory_project import FactoryProject, git
+from merge_fakes import HEAD, fake_git, passing_gate
 
 AGENTS = {
     "spec-writer": {"model": "opus", "effort": "high"},
@@ -49,7 +48,7 @@ class PrFeedbackTestCase(unittest.TestCase):
                 login = (editors or {}).get(node)
                 return {"data": {"node": {"editor": {"login": login} if login else None}}}
             if args[:2] == ("pr", "view"):
-                return {"state": "OPEN", "isDraft": False}
+                return {"state": "OPEN", "isDraft": False, "headRefOid": HEAD}
             if args[:2] == ("issue", "list"):
                 return list(issues)
             raise AssertionError(f"unexpected gh_json{args}")
@@ -291,9 +290,8 @@ class FlowTest(PrFeedbackTestCase):
 
     def test_merge_rechecks_comments_just_before_merging(self):
         self.set_state(stage="approve", round=1)
-        ok = subprocess.CompletedProcess([], 0, "", "")
-        self.job.git = lambda job, *args, check=True: ok
-        self.job.subprocess = types.SimpleNamespace(run=lambda *args, **kwargs: ok)
+        self.job.git = fake_git()
+        self.job.subprocess = passing_gate(self.d)
         reads = []
 
         def gh_api_list(path):
diff --git a/tests/test_run_fixes.py b/tests/test_run_fixes.py
--- a/tests/test_run_fixes.py
+++ b/tests/test_run_fixes.py
@@ -9,6 +9,7 @@ import unittest
 from unittest import mock
 
 from budget_case import BudgetCase
+from merge_fakes import HEAD, fake_git, passing_gate
 
 GATE_MD = """GATE: PASS
 COMMIT: 6c404148
@@ -106,16 +107,16 @@ class MergeTest(BudgetCase):
         self.advance("approve")
 
     def merge(self):
-        ok = types.SimpleNamespace(returncode=0, stdout="", stderr="")
-        self.job.git = lambda job, *a, **k: ok
-        self.job.subprocess = types.SimpleNamespace(run=lambda *a, **k: ok)
+        self.job.git = fake_git()
+        self.job.subprocess = passing_gate(self.d)
         self.job.gh_api_list = lambda path: []
         self.job.pr_comments = lambda job: []
         merged = []
 
         def gh_json(*args):
             if args[:2] == ("pr", "view"):
-                return {"state": "MERGED" if merged else "OPEN", "isDraft": False, "body": self.pr_body}
+                return {"state": "MERGED" if merged else "OPEN", "isDraft": False, "body": self.pr_body,
+                        "headRefOid": HEAD}
             return self.fake_gh_json(*args)
         self.job.gh_json = gh_json
         record = self.job.gh
```

Run: `cd tests && python3 -m unittest test_pr_checks test_run_fixes test_pr_feedback`

Expected: `OK`. The fakes also fit the code as it is now.

- [ ] **Step 5: Implement the pin in `bin/job`**

`fail`, `header`, `round_dir`, `git`, `gh` and `gh_json` already exist. `fail`
sends the job to `needs-human`.

```diff
diff --git a/plugin/vendor/factory/factory/bin/job b/plugin/vendor/factory/factory/bin/job
--- a/plugin/vendor/factory/factory/bin/job
+++ b/plugin/vendor/factory/factory/bin/job
@@ -2388,6 +2388,20 @@ def sync_main():
         print(f"NOTE: main checkout not pulled: {e}")
 
 
+HEAD_WAIT_SECONDS = 30  # GitHub can take a moment to show a push on the PR
+HEAD_POLL_SECONDS = 2
+
+
+def wait_for_head(job, commit):
+    """The PR's head once it is `commit`, or whatever it still is after HEAD_WAIT_SECONDS."""
+    deadline = time.monotonic() + HEAD_WAIT_SECONDS
+    while True:
+        head = gh_json("pr", "view", str(job["pr"]), "--json", "headRefOid")["headRefOid"]
+        if head == commit or time.monotonic() >= deadline:
+            return head
+        time.sleep(HEAD_POLL_SECONDS)
+
+
 def cmd_merge(job):
     p = paused()
     require(not p, f"the queue is paused: {p['reason'] if p else ''}; run {layout.command(HOME, 'bin/job resume')} first")
@@ -2471,15 +2485,22 @@ def cmd_merge(job):
     if gate.returncode != 0:
         return fail(f"The gate failed after syncing with {BASE}. "
                     f"See round-{job['round']}/merge-checks.md.\n\n{gate.stdout.strip()}")
+    commit = header(round_dir(job) / "merge-checks.md").get("COMMIT")
+    head = git(job, "rev-parse", "HEAD").stdout.strip()
+    if not commit or commit != head:
+        return fail(f"The merge gate checked {(commit or 'unknown')[:7]}, but the worktree is at {head[:7]}.")
     try:
         git(job, "push", "origin", job["branch"])
+        head = wait_for_head(job, commit)
+        if head != commit:
+            return fail(f"PR head is {head[:7]}, not the checked commit {commit[:7]}; review the new commits.")
         if gh_json("pr", "view", str(job["pr"]), "--json", "isDraft")["isDraft"]:
             gh("pr", "ready", str(job["pr"]))
         # Syncing and the gate take minutes; a comment may have landed meanwhile.
         late = pr_comments(job)
         if not late:
             publish_evidence(job)  # the approver's cost wasn't in the first one
-            gh("pr", "merge", str(job["pr"]), f"--{CONFIG['merge_method']}")
+            gh("pr", "merge", str(job["pr"]), f"--{CONFIG['merge_method']}", "--match-head-commit", commit)
     except Refused as e:
         return fail(f"The merge failed:\n\n```\n{e}\n```")
     if late:
```

- [ ] **Step 6: Run the tests**

Run: `cd tests && python3 -m unittest test_merge_pin test_pr_checks test_run_fixes test_pr_feedback test_merge_conflicts`

Expected: `OK`.

- [ ] **Step 7: State the guarantee in `plugin/README.md`**

```diff
diff --git a/plugin/README.md b/plugin/README.md
--- a/plugin/README.md
+++ b/plugin/README.md
@@ -706,7 +706,9 @@ Rejected bullets are never proposed again.
 
 ## Safety: what stays with you
 
-- **Merging.** Only the approver or you merge, and only after the checks pass
+- **Merging.** The factory merges only the exact commit its last checks ran on.
+  If anyone pushes to the PR in between, the job comes to you instead.
+  Only the approver or you merge, and only after the checks pass
   and the reviewers agree. Merging an escalated PR on GitHub is your approval.
 - **Spending.** Per-job and daily budgets are enforced in code, not left to the
   model.
```

- [ ] **Step 8: Commit**

```bash
scripts/known-hashes && scripts/check --fast
git add plugin/vendor/factory/factory/bin/job
git commit -m "feat: merge only the commit the gate checked"
git add plugin/vendor/known-hashes.json
git commit -m "chore: refresh known hashes"
git add tests/merge_fakes.py tests/test_merge_pin.py tests/test_pr_checks.py tests/test_run_fixes.py tests/test_pr_feedback.py
git commit -m "test: cover the pinned merge"
```

```bash
git add plugin/README.md
git commit -m "docs: say which commit the factory merges"
```

---

### Task 4: Final check

- [ ] **Step 1: Run every check**

Run: `scripts/check`

Expected: every line starts with `PASS`, exit code 0. It takes several minutes.

- [ ] **Step 2: Check the commits**

Run: `git log --stat --oneline main..HEAD -- plugin tests`

Expected: no commit touches both `plugin/vendor/` and a path outside it, and
`known-hashes.json` is always alone.

- [ ] **Step 3: Say in the PR** that no agent prompt changed, so `scripts/eval` wasn't run.

The factory that builds this repo keeps its installed version until a human runs
`/factory-update`.
