import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"
sys.path.insert(0, str(PLUGIN / "vendor" / "factory" / "factory" / "lib"))

from orchestrator import pipeline  # noqa: E402
from orchestrator.jobcli import Out  # noqa: E402
from orchestrator.pipeline import Done, Pipeline  # noqa: E402

CONFIG = {"base_branch": "main", "labels": {"planned": "factory:planned"},
          "ports": {"base": 5100, "step": 10}}


class FakeCli:
    """job/gate/route/gh answered from `answers` ({args tuple prefix: Out}); job.json from `jobs`."""

    def __init__(self, repo):
        self.repo = repo
        self.factory = Path(repo) / "factory"
        self.calls = []
        self.answers = {}
        self.jobs = {}

    def answer(self, *prefix, code=0, out="", err=""):
        self.answers[prefix] = Out(code, out, err)

    def _reply(self, args, stdin=None):
        self.calls.append((args, stdin))
        for n in range(len(args), 0, -1):
            if args[:n] in self.answers:
                return self.answers[args[:n]]
        if args[:2] == ("job", "agent"):
            return Out(0, "model=opus effort=high\n", "")
        return Out(0, "", "")

    def job(self, *args, stdin=None):
        return self._reply(("job", *map(str, args)), stdin)

    def gate(self, *args):
        return self._reply(("gate", *args))

    def route(self, job_id):
        return self._reply(("route", job_id))

    def gh(self, *args):
        return self._reply(("gh", *map(str, args)))

    def state(self, job_id):
        return self.jobs[job_id]

    def config(self):
        return CONFIG

    def called(self, *prefix):
        return [a for a, _ in self.calls if a[:len(prefix)] == prefix]


class PipelineCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.folder = self.repo / "factory" / "jobs" / "004-x"
        (self.folder / "round-1").mkdir(parents=True)
        self.cli = FakeCli(self.repo)
        self.lines = []
        self.p = Pipeline(self.cli, say=self.lines.append, caps={"stop_hook": True})
        self.cli.jobs["004-x"] = {"id": "004-x", "issue": 12, "stage": "intake", "round": 0,
                                  "worktree": str(self.repo / ".worktrees/004-x"), "branch": "factory/004-x",
                                  "pr": None, "agents": None, "reviews": {}}
        self.cli.answer("job", "ensure-worktree", "004-x", out="WORKTREE: 004-x present\n")
        self.cli.answer("job", "update-branch", "004-x", out="UPDATE-BRANCH: 004-x up to date\n")

    def set(self, **fields):
        self.cli.jobs["004-x"] = {**self.cli.jobs["004-x"], **fields}

    def write(self, rel, text):
        (self.folder / rel).write_text(text)

    def done(self, spawn, ok=True, session=None, note=""):
        return Done(spawn, ok, session, note)

    def only(self, spawns):
        self.assertEqual(len(spawns), 1, spawns)
        return spawns[0]


class NudgeTest(PipelineCase):
    def builder_spawn(self):
        return pipeline.Spawn("004-x", "builder", "P", self.repo, self.folder, ())

    def test_runtime_without_stop_hook_gets_one_checks_nudge(self):
        self.p = Pipeline(self.cli, say=self.lines.append, caps={"stop_hook": False})
        self.write("build.md", "STATUS: READY\n")
        self.cli.answer("gate", "--check", "004-x", code=1, out="factory/checks.sh fails in your worktree (exit 1).\nboom\n")
        again = self.only(self.p.after("004-x", [self.done(self.builder_spawn())]))
        self.assertEqual(again.role, "builder")
        self.assertIn("boom", again.prompt)
        self.assertEqual(self.cli.called("job", "advance", "004-x", "gate"), [])
        self.cli.answer("gate", "004-x", out="GATE: FAIL\n")
        self.p.after("004-x", [self.done(again)])
        self.assertEqual(len(self.cli.called("gate", "--check", "004-x")), 1)   # once per round
        self.assertEqual(self.cli.called("job", "advance", "004-x", "gate"), [("job", "advance", "004-x", "gate")])

    def test_claude_is_not_nudged(self):
        self.write("build.md", "STATUS: READY\n")
        self.cli.answer("gate", "004-x", out="GATE: PASS\n")
        self.set(agents={"reviewers": {"code": {}}})
        self.p.after("004-x", [self.done(self.builder_spawn())])
        self.assertEqual(self.cli.called("gate", "--check"), [])

    def test_runtime_that_hides_lost_sessions_gets_the_resuming_prompt(self):
        self.p = Pipeline(self.cli, say=self.lines.append, caps={"stop_hook": False, "silent_new_session": True})
        self.set(stage="build", round=2, sessions={"builder": "ses_1"})
        s = self.only(self.p.builder("004-x", "Fix it."))
        self.assertEqual(s.resume, "ses_1")
        self.assertIn(pipeline.prompts.RESUMING, s.prompt)

    def test_make_reports_note_lines(self):
        self.cli.answer("job", "agent", "004-x", "spec-writer",
                        out="model=m effort=high\nNOTE: effort max → high (codex supports low, medium, high)\n")
        s = self.p.make("004-x", "spec-writer", "P", self.repo, ("spec.md",))
        self.assertEqual((s.model, s.effort), ("m", "high"))
        self.assertIn("004-x spec-writer: NOTE: effort max → high (codex supports low, medium, high)", self.lines)


class StartTest(PipelineCase):
    def test_new_issue_goes_to_intake_in_the_main_checkout(self):
        self.cli.answer("job", "create", "12", out="004-x\n")
        self.cli.answer("gh", "issue", "view", out="factory\n")
        job_id, spawns = self.p.begin(("new", "12", "-", "-", "Title"))
        s = self.only(spawns)
        self.assertEqual((job_id, s.role, s.cwd, s.own), ("004-x", "intake", self.repo, ("intake.md",)))
        self.assertIn("Worktree: none, it doesn't exist yet.", s.prompt)
        self.assertEqual((s.model, s.effort), ("opus", "high"))

    def test_planned_issue_skips_intake_and_builds(self):
        self.cli.answer("gh", "issue", "view", out="factory\nfactory:planned\n")
        self.cli.answer("job", "planned", "004-x", out="PLANNED: 004-x → build (code)\n")
        self.set(stage="build", round=1)
        _, spawns = self.p.begin(("resume", "12", "004-x", "intake", "round 0"))
        s = self.only(spawns)
        self.assertEqual(s.role, "builder")
        self.assertTrue(s.prompt.endswith("Build round 1. Port: 5140."))
        self.assertIsNone(s.resume)

    def test_refused_plan_finishes_the_job(self):
        self.cli.answer("gh", "issue", "view", out="factory:planned\n")
        self.cli.answer("job", "planned", "004-x", out="PLANNED: REFUSED bad block\n")
        self.assertEqual(self.p.begin(("resume", "12", "004-x", "intake", ""))[1], [])
        self.assertIn("PLANNED: REFUSED bad block", self.lines)

    def test_resume_build_resumes_the_stored_session(self):
        self.set(stage="build", round=2, sessions={"builder": "sess-1"})
        s = self.only(self.p.begin(("resume", "12", "004-x", "build", "round 2"))[1])
        self.assertEqual(s.resume, "sess-1")
        self.assertIn(pipeline.prompts.RESUMING, s.prompt)
        self.assertIn(pipeline.prompts.RESUMING, s.fresh_prompt)

    def test_resume_build_names_feedback_newer_than_build_md(self):
        # `/factory` feedback moves the job to build; the resumed builder must be told to read it.
        self.set(stage="build", round=2)
        for rel, age in (("feedback-1.md", 300), ("build.md", 200), ("feedback-2.md", 0)):
            self.write(rel, "x\n")
            when = time.time() - age
            os.utime(self.folder / rel, (when, when))
        s = self.only(self.p.begin(("resume", "12", "004-x", "build", "round 2"))[1])
        self.assertIn(pipeline.prompts.feedback(["feedback-2.md"], 2), s.prompt)
        self.assertNotIn("feedback-1.md", s.prompt)

    def test_resume_review_spawns_only_missing_reviewers(self):
        self.set(stage="review", round=1, agents={"reviewers": {"code": {}, "ux": {}}})
        self.write("round-1/review-code.md", "VERDICT: PASS\n")
        s = self.only(self.p.begin(("resume", "12", "004-x", "review", ""))[1])
        self.assertEqual((s.role, s.own), ("reviewer-ux", ("round-1/review-ux.md",)))
        self.assertTrue(s.prompt.endswith("Review round 1. Port: 5141."))

    def test_worktree_is_ensured_before_the_first_spawn(self):
        # Was the skill's "run factory/bin/job ensure-worktree <id>" before the first spawn.
        self.set(stage="spec")
        self.p.begin(("resume", "12", "004-x", "spec", ""))
        jobs = self.cli.called("job")
        self.assertLess(jobs.index(("job", "ensure-worktree", "004-x")),
                        jobs.index(("job", "agent", "004-x", "spec-writer")))

    def test_spec_writer_works_in_the_worktree_with_the_full_header(self):
        # Was the skill's intake and spec wording: only intake is told the worktree doesn't exist yet.
        self.set(stage="spec")
        s = self.only(self.p.begin(("resume", "12", "004-x", "spec", ""))[1])
        self.assertEqual(s.cwd, self.repo / ".worktrees/004-x")
        self.assertIn(f"Worktree: {self.repo / '.worktrees/004-x'}. ", s.prompt)
        self.assertIn("Base: origin/main.", s.prompt)  # base_branch from config.json

    def test_risk_ok_resume_goes_back_to_merging(self):
        # Was the skill's "A needs-human job with the note `factory:risk-ok added`".
        self.set(stage="needs-human")
        self.assertEqual(self.p.begin(("resume", "12", "004-x", "needs-human", "factory:risk-ok added"))[1], [])
        jobs = self.cli.called("job")
        self.assertLess(jobs.index(("job", "advance", "004-x", "merging")), jobs.index(("job", "merge", "004-x")))

    def test_lost_worktree_finishes_the_job(self):
        self.set(stage="spec")
        self.cli.answer("job", "ensure-worktree", "004-x", out="004-x: needs-human: worktree gone\n")
        self.assertEqual(self.p.begin(("resume", "12", "004-x", "spec", ""))[1], [])


class AfterTest(PipelineCase):
    def spawn(self, role, own=("x",), prompt="P"):
        return pipeline.Spawn("004-x", role, prompt, self.repo, self.folder, own)

    def test_intake_accept_routes_and_spawns_the_spec_writer(self):
        self.write("intake.md", "DECISION: ACCEPT\nRISK: low\n\nbody\n")
        self.cli.answer("job", "advance", "004-x", "spec", out="004-x: spec (round 0)\n")
        s = self.only(self.p.after("004-x", [self.done(self.spawn("intake"))]))
        self.assertEqual((s.role, s.own), ("spec-writer", ("spec.md",)))
        self.assertEqual(self.cli.called("route"), [("route", "004-x")])

    def test_intake_with_a_bad_decision_is_asked_once_then_escalated(self):
        self.write("intake.md", "DECISION: MAYBE\n")
        again = self.only(self.p.after("004-x", [self.done(self.spawn("intake", ("intake.md",)))]))
        self.assertIn("The factory refused your result", again.prompt)
        self.assertEqual(self.p.after("004-x", [self.done(again)]), [])
        self.assertEqual(len(self.cli.called("job", "escalate", "004-x")), 1)

    def test_builder_ready_gate_pass_spawns_reviewers_with_ports(self):
        self.write("build.md", "STATUS: READY\n")
        self.set(stage="build", round=1, agents={"reviewers": {"code": {}, "ui": {}}})
        self.cli.answer("gate", "004-x", out="GATE: PASS (004-x round 1, …)\n")
        spawns = self.p.after("004-x", [self.done(self.spawn("builder"), session="sess-9")])
        self.assertEqual([s.role for s in spawns], ["reviewer-code", "reviewer-ui"])
        self.assertTrue(spawns[1].prompt.endswith("Port: 5142."))
        self.assertIn(("job", "set-session", "004-x", "builder", "sess-9"), self.cli.called("job"))
        self.assertIn(("job", "advance", "004-x", "gate"), self.cli.called("job"))
        self.assertIn(("job", "advance", "004-x", "review"), self.cli.called("job"))

    def test_gate_fail_sends_the_builder_back_with_pr_comments(self):
        self.write("build.md", "STATUS: READY\n")
        self.set(stage="build", round=1, sessions={"builder": "sess-9"})
        self.cli.answer("gate", "004-x", code=1, out="GATE: FAIL (004-x round 1)\n")
        self.cli.answer("job", "pr-feedback", "004-x", out="PR-FEEDBACK: feedback-1.md (1 new comments)\n")
        s = self.only(self.p.after("004-x", [self.done(self.spawn("builder"))]))
        self.assertEqual(s.resume, "sess-9")
        self.assertIn(pipeline.prompts.gate_failed(1), s.prompt)
        self.assertIn("Also address PR comments in feedback-1.md.", s.prompt)

    def test_gate_fail_in_the_last_round_goes_to_needs_human(self):
        self.write("build.md", "STATUS: READY\n")
        self.set(stage="build", round=3)
        self.cli.answer("gate", "004-x", code=1, out="GATE: FAIL\n")
        self.cli.answer("job", "advance", "004-x", "build", code=1, err="job: round 3 of 3: go to needs-human")
        self.assertEqual(self.p.after("004-x", [self.done(self.spawn("builder"))]), [])
        self.assertIn(("job", "advance", "004-x", "needs-human"), self.cli.called("job"))

    def test_builder_blocked_goes_to_needs_human(self):
        self.write("build.md", "STATUS: BLOCKED\n")
        self.assertEqual(self.p.after("004-x", [self.done(self.spawn("builder"))]), [])
        self.assertIn(("job", "advance", "004-x", "needs-human"), self.cli.called("job"))

    def test_reviews_all_pass_spawn_the_approver(self):
        self.set(stage="review", round=2, pr=30, reviews={"code": "PASS"})
        s = self.only(self.p.after("004-x", [self.done(self.spawn("reviewer-code"))]))
        self.assertEqual((s.role, s.own), ("approver", ("decision.md",)))
        self.assertTrue(s.prompt.endswith("PR: #30. Final round: 2."))

    def test_review_changes_send_the_builder_back(self):
        self.set(stage="review", round=1, reviews={"code": "CHANGES"})
        s = self.only(self.p.after("004-x", [self.done(self.spawn("reviewer-code"))]))
        self.assertEqual(s.role, "builder")
        self.assertIn(pipeline.prompts.changes(1, 2), s.prompt)

    def test_invalid_review_is_redone_once_then_escalated(self):
        self.set(stage="review", round=1, reviews={"code": "invalid"})
        self.cli.answer("job", "advance", "004-x", code=1, err="job: review-code.md has no VERDICT line")
        again = self.only(self.p.after("004-x", [self.done(self.spawn("reviewer-code"))]))
        self.assertEqual(again.role, "reviewer-code")
        self.assertIn("no VERDICT line", again.prompt)
        self.assertEqual(self.p.after("004-x", [self.done(again)]), [])
        self.assertEqual(len(self.cli.called("job", "escalate", "004-x")), 1)

    def test_approve_merges_and_escalate_goes_to_needs_human(self):
        self.write("decision.md", "APPROVE\n")
        self.assertEqual(self.p.after("004-x", [self.done(self.spawn("approver"))]), [])
        self.assertEqual(self.cli.called("job", "merge"), [("job", "merge", "004-x")])
        self.write("decision.md", "ESCALATE\n")
        self.p.after("004-x", [self.done(self.spawn("approver"))])
        self.assertIn(("job", "advance", "004-x", "needs-human"), self.cli.called("job"))

    def test_failed_agent_escalates_with_its_note(self):
        self.assertEqual(self.p.after("004-x", [self.done(self.spawn("spec-writer"), ok=False,
                                                          note="exit 1 twice")]), [])
        (args, stdin), = [(a, s) for a, s in self.cli.calls if a[:2] == ("job", "escalate")]
        self.assertIn("spec-writer: exit 1 twice", stdin)

    def test_budget_stop_ends_the_job(self):
        self.write("build.md", "STATUS: READY\n")
        self.cli.answer("job", "advance", "004-x", "gate", out="BUDGET: 004-x → needs-human (budget: $30 of $25)\n")
        self.assertEqual(self.p.after("004-x", [self.done(self.spawn("builder"))]), [])
        self.assertIn("BUDGET: 004-x → needs-human (budget: $30 of $25)", self.lines)

    def test_daily_budget_stops_the_job_and_flags_the_run(self):
        self.write("spec.md", "spec")
        self.cli.answer("job", "advance", "004-x", "build", code=1, err="job: daily budget: $100 of $100")
        with self.assertRaises(pipeline.Stop):
            self.p.after("004-x", [self.done(self.spawn("spec-writer"))])
        self.assertTrue(self.p.daily)


class AdvisorTest(PipelineCase):
    ADVISOR = {"tier": "strong", "effort": "high", "gate_failures": 2}

    def setUp(self):
        super().setUp()
        self.cli.config = lambda: {**CONFIG, "advisor": self.ADVISOR}
        self.p = Pipeline(self.cli, say=self.lines.append, caps={"stop_hook": True})
        self.write("build.md", "STATUS: READY\n")
        self.cli.answer("gate", "004-x", code=1, out="GATE: FAIL (004-x round 2)\n")

    def checks(self, *verdicts):
        for n, verdict in enumerate(verdicts, 1):
            (self.folder / f"round-{n}").mkdir(exist_ok=True)
            self.write(f"round-{n}/checks.md", f"GATE: {verdict}\nCOMMIT: abc\n\nlog\n")

    def builder_done(self, rnd):
        self.set(stage="build", round=rnd, sessions={"builder": "sess-9"})
        spawn = pipeline.Spawn("004-x", "builder", "P", self.repo, self.folder, ())
        return self.p.after("004-x", [self.done(spawn)])

    def advisor_done(self, ok=True):
        spawn = pipeline.Spawn("004-x", "advisor", "P", self.repo, self.folder, ("advice.md",))
        return self.p.after("004-x", [self.done(spawn, ok=ok)])

    def advisor_calls(self):
        return self.cli.called("job", "agent", "004-x", "advisor")

    def test_first_failure_goes_straight_to_the_builder(self):
        self.checks("FAIL")
        s = self.only(self.builder_done(1))
        self.assertEqual(s.role, "builder")
        self.assertEqual(self.advisor_calls(), [])

    def test_second_failure_spawns_the_advisor_first(self):
        self.checks("FAIL", "FAIL")
        s = self.only(self.builder_done(2))
        self.assertEqual((s.role, s.own), ("advisor", ("advice.md",)))
        self.assertEqual(s.cwd, self.repo / ".worktrees/004-x")
        self.assertIn("rounds 1, 2", s.prompt)
        self.assertEqual(len(self.advisor_calls()), 1)

    def test_only_build_gates_count_not_passes_or_merge_checks(self):
        self.checks("FAIL", "PASS")
        self.write("round-2/merge-checks.md", "GATE: FAIL\n")
        self.assertEqual(self.p.failed_rounds("004-x"), [1])
        self.assertEqual(self.only(self.builder_done(2)).role, "builder")

    def test_the_advice_reaches_the_builder(self):
        self.checks("FAIL", "FAIL")
        self.builder_done(2)
        self.write("advice.md", "Stop patching the symptom; fix the parser.\n")
        s = self.only(self.advisor_done())
        self.assertEqual(s.role, "builder")
        for prompt in (s.prompt, s.fresh_prompt):
            self.assertIn("Stop patching the symptom; fix the parser.", prompt)
            self.assertIn(pipeline.prompts.gate_failed(2), prompt)
        self.assertEqual(s.resume, "sess-9")

    def test_the_advice_reaches_a_builder_after_a_restart(self):
        self.checks("FAIL", "FAIL")
        self.set(stage="build", round=3)
        self.write("advice.md", "Rewrite the parser.\n")
        s = self.only(self.advisor_done())
        self.assertIn(pipeline.prompts.gate_failed(2), s.prompt)
        self.assertIn("Rewrite the parser.", s.prompt)

    def test_no_second_consult(self):
        self.checks("FAIL", "FAIL", "FAIL")
        self.write("advice.md", "Earlier advice.\n")
        self.p = Pipeline(self.cli, say=self.lines.append, caps={"stop_hook": True})   # an orchestrator restart
        s = self.only(self.builder_done(3))
        self.assertEqual(s.role, "builder")
        self.assertEqual(self.advisor_calls(), [])

    def test_last_round_goes_to_needs_human_without_the_advisor(self):
        self.checks("FAIL", "FAIL", "FAIL")
        self.cli.answer("job", "advance", "004-x", "build", code=1, err="job: round 3 of 3: go to needs-human")
        self.assertEqual(self.builder_done(3), [])
        self.assertIn(("job", "advance", "004-x", "needs-human"), self.cli.called("job"))
        self.assertEqual(self.advisor_calls(), [])

    def test_missing_advice_is_asked_for_once_then_escalated(self):
        self.checks("FAIL", "FAIL")
        self.builder_done(2)
        again = self.only(self.advisor_done())
        self.assertEqual(again.role, "advisor")
        self.assertIn("advice.md is missing or empty", again.prompt)
        self.write("advice.md", "  \n")
        self.assertEqual(self.advisor_done(), [])
        self.assertEqual(len(self.cli.called("job", "escalate", "004-x")), 1)

    def test_a_failed_advisor_run_escalates(self):
        self.checks("FAIL", "FAIL")
        self.builder_done(2)
        self.assertEqual(self.advisor_done(ok=False), [])
        self.assertEqual(len(self.cli.called("job", "escalate", "004-x")), 1)

    def test_pr_comments_survive_the_advisor(self):
        self.checks("FAIL", "FAIL")
        self.cli.answer("job", "pr-feedback", "004-x", out="PR-FEEDBACK: feedback-1.md (1 new comments)\n")
        self.builder_done(2)
        self.write("advice.md", "Do X.\n")
        s = self.only(self.advisor_done())
        self.assertIn("Also address PR comments in feedback-1.md.", s.prompt)

    def test_unset_config_is_unchanged(self):
        self.cli.config = lambda: CONFIG
        self.p = Pipeline(self.cli, say=self.lines.append, caps={"stop_hook": True})
        self.checks("FAIL", "FAIL", "FAIL")
        s = self.only(self.builder_done(2))
        job = self.cli.state("004-x")
        why = pipeline.prompts.gate_failed(2)
        self.assertEqual(s.prompt, pipeline.prompts.build(self.p.head(job), 2, 5140, why))
        self.assertEqual(s.fresh_prompt, pipeline.prompts.build(self.p.head(job), 2, 5140,
                                                                f"{why} {pipeline.prompts.RESUMING}"))
        self.assertEqual(self.advisor_calls(), [])
        self.assertFalse((self.folder / "advice.md").exists())


class AdvisorAfterReviewsTest(PipelineCase):
    """Job 028: the code reviewer asked for changes three rounds running and every gate passed."""
    ADVISOR = {"tier": "strong", "effort": "high", "gate_failures": 2, "review_repeats": 2}

    def setUp(self):
        super().setUp()
        self.use(self.ADVISOR)

    def use(self, advisor):
        self.cli.config = lambda: {**CONFIG, "advisor": advisor}
        self.p = Pipeline(self.cli, say=self.lines.append, caps={"stop_hook": True})

    def reviews(self, **verdicts):
        """code="CP" writes round-1/review-code.md as CHANGES and round-2's as PASS; "-" writes none."""
        for r, letters in verdicts.items():
            for n, letter in enumerate(letters, 1):
                (self.folder / f"round-{n}").mkdir(exist_ok=True)
                if letter != "-":
                    self.write(f"round-{n}/review-{r}.md",
                               f"VERDICT: {'CHANGES' if letter == 'C' else 'PASS'}\n\n## Summary\n")

    def reviewed(self, rnd, **last):
        """The batch of reviewers of round `rnd` finishes; the job moves on to the next round."""
        self.set(stage="review", round=rnd, reviews=last or {"code": "CHANGES"}, sessions={"builder": "sess-9"})
        job, advance = self.cli.jobs["004-x"], self.cli.job

        def moving(*args, stdin=None):
            out = advance(*args, stdin=stdin)
            if args[:3] == ("advance", "004-x", "build") and out.ok:
                job["round"] = rnd + 1
            return out
        self.cli.job = moving
        self.addCleanup(setattr, self.cli, "job", advance)
        spawn = pipeline.Spawn("004-x", "reviewer-code", "P", self.repo, self.folder, ())
        return self.p.after("004-x", [self.done(spawn)])

    def advisor_done(self):
        spawn = pipeline.Spawn("004-x", "advisor", "P", self.repo, self.folder, ("advice.md",))
        return self.p.after("004-x", [self.done(spawn)])

    def test_first_changes_go_straight_to_the_builder(self):
        self.reviews(code="C")
        self.assertEqual(self.only(self.reviewed(1)).role, "builder")

    def test_same_reviewer_twice_running_calls_the_advisor(self):
        self.reviews(code="CC", security="CP")
        s = self.only(self.reviewed(2))
        self.assertEqual((s.role, s.own), ("advisor", ("advice.md",)))
        self.assertIn("reviewer-code (rounds 1, 2)", s.prompt)
        self.assertNotIn("reviewer-security", s.prompt)

    def test_different_reviewers_do_not_call_it(self):
        self.reviews(code="PC", security="CP")
        self.assertEqual(self.only(self.reviewed(2)).role, "builder")

    def test_a_pass_in_between_starts_the_count_again(self):
        self.reviews(code="CPC")
        self.assertEqual(self.only(self.reviewed(3)).role, "builder")

    def test_a_round_without_reviews_does_not_reset_the_count(self):
        self.reviews(code="C-C")
        s = self.only(self.reviewed(3))
        self.assertEqual(s.role, "advisor")
        self.assertIn("reviewer-code (rounds 1, 3)", s.prompt)

    def test_the_advice_and_the_reviews_reach_the_builder(self):
        self.reviews(code="CC")
        self.reviewed(2)
        self.write("advice.md", "Parse the spans once.\n")
        s = self.only(self.advisor_done())
        self.assertEqual((s.role, s.resume), ("builder", "sess-9"))
        for prompt in (s.prompt, s.fresh_prompt):
            self.assertIn("Parse the spans once.", prompt)
            self.assertIn(pipeline.prompts.changes(2, 3), prompt)

    def test_after_a_restart_the_builder_is_still_sent_to_the_reviews(self):
        self.reviews(code="CC")
        self.write("round-2/checks.md", "GATE: PASS\nCOMMIT: abc\n")
        self.set(stage="build", round=3)
        self.write("advice.md", "Parse the spans once.\n")
        self.assertIn(pipeline.prompts.changes(2, 3), self.only(self.advisor_done()).prompt)

    def test_one_consult_per_job_whatever_called_it(self):
        self.reviews(code="CC")
        self.write("advice.md", "Earlier advice.\n")
        self.assertEqual(self.only(self.reviewed(2)).role, "builder")

    def test_last_round_goes_to_needs_human_without_the_advisor(self):
        self.reviews(code="CCC")
        self.cli.answer("job", "advance", "004-x", "build", code=1, err="job: round 3 of 3: go to needs-human")
        self.assertEqual(self.reviewed(3), [])
        self.assertIn(("job", "advance", "004-x", "needs-human"), self.cli.called("job"))

    def test_without_the_setting_reviews_never_call_it(self):
        self.use({"tier": "strong", "effort": "high", "gate_failures": 2})
        self.reviews(code="CC")
        self.assertEqual(self.only(self.reviewed(2)).role, "builder")


class SyncBaseTest(PipelineCase):
    """Builders after round 1 start from a branch the factory synced with the base, outside the sandbox."""

    def resume_build(self, out, **fields):
        self.set(stage="build", round=2, **fields)
        self.cli.answer("job", "update-branch", "004-x", out=out)
        return self.p.begin(("resume", "12", "004-x", "build", "round 2"))[1]

    def test_sync_runs_before_the_builder_is_set_up(self):
        self.resume_build("UPDATE-BRANCH: 004-x up to date\n")
        jobs = self.cli.called("job")
        self.assertLess(jobs.index(("job", "update-branch", "004-x")),
                        jobs.index(("job", "agent", "004-x", "builder")))

    def test_up_to_date_adds_nothing_to_the_prompt(self):
        s = self.only(self.resume_build("UPDATE-BRANCH: 004-x up to date\n"))
        self.assertNotIn("origin/main into the branch", s.prompt)

    def test_clean_merge_is_pushed_with_the_rounds_work(self):
        s = self.only(self.resume_build("UPDATE-BRANCH: 004-x merged origin/main (abc1234)\n",
                                        sessions={"builder": "sess-1"}))
        self.assertIn(pipeline.prompts.merged_base("main"), s.prompt)
        self.assertIn(pipeline.prompts.merged_base("main"), s.fresh_prompt)

    def test_conflicts_are_handed_to_the_builder(self):
        s = self.only(self.resume_build("UPDATE-BRANCH: 004-x conflicts: app.txt lib/x.py\n"))
        self.assertIn(pipeline.prompts.finish_merge("main", ["app.txt", "lib/x.py"]), s.prompt)
        self.assertIn("git commit --no-edit", s.prompt)

    def test_a_merge_in_progress_is_handed_to_the_builder(self):
        s = self.only(self.resume_build("UPDATE-BRANCH: 004-x merge in progress\n"))
        self.assertIn(pipeline.prompts.finish_merge("main", []), s.prompt)

    def test_a_failed_pr_check_is_handed_to_the_builder(self):
        self.set(stage="build", round=2, sessions={"builder": "sess-1"}, ci_failed="round-1/ci-failures.md")
        self.write("round-1/ci-failures.md", "## test\n\n```\nAssertionError: boom\n```\n")
        s = self.only(self.p.builder("004-x", resuming=True))
        for prompt in (s.prompt, s.fresh_prompt):
            self.assertIn("CI failed", prompt)
            self.assertIn("## test", prompt)
            self.assertIn("AssertionError: boom", prompt)

    def test_a_missing_ci_failures_file_adds_nothing(self):
        self.set(stage="build", round=2, ci_failed="round-1/ci-failures.md")
        s = self.only(self.p.builder("004-x", resuming=True))
        self.assertNotIn("CI failed", s.prompt)

    def test_needs_human_spawns_no_builder(self):
        out = "004-x: needs-human: The job branch couldn't be synced with main:\n"
        self.assertEqual(self.resume_build(out), [])
        self.assertIn(out.strip(), self.lines)

    def test_round_one_is_not_synced(self):
        self.set(stage="build", round=1)
        self.p.begin(("resume", "12", "004-x", "build", "round 1"))
        self.assertEqual(self.cli.called("job", "update-branch"), [])


class LearnTest(PipelineCase):
    def test_learn_spawns_a_learner_per_tag(self):
        self.cli.answer("job", "learn", out="LEARN: other:x (3 jobs) factory/jobs/learning/tag-other--x/evidence.md\n")
        s = self.only(self.p.learn())
        self.assertEqual((s.job_id, s.role, s.own), ("other:x", "learner", ("proposal.md",)))
        self.assertEqual(s.folder, self.repo / "factory" / "jobs" / "learning" / "tag-other--x")
        self.assertEqual(s.prompt, f"Job folder: {self.repo}/factory/jobs/learning/tag-other--x/. other:x")
        self.assertIn(("job", "agent", "other:x", "learner"), self.cli.called("job"))

    def test_learn_uses_the_folder_job_learn_printed(self):
        self.cli.answer("job", "learn", out="LEARN: secrets (3 jobs) factory/jobs/learning/some-dir/evidence.md\n")
        s = self.only(self.p.learn())
        self.assertEqual(s.folder, self.repo / "factory" / "jobs" / "learning" / "some-dir")

    def test_after_learner_files_the_proposal(self):
        self.cli.answer("job", "learn-file", "other:x", out="LEARN-FILE: other:x #42\n")
        s = pipeline.Spawn("other:x", "learner", "P", self.repo, self.folder, ("proposal.md",))
        self.assertEqual(self.p.after("other:x", [Done(s, True)]), [])
        self.assertEqual(self.p.learn_files, ["LEARN-FILE: other:x #42"])


if __name__ == "__main__":
    unittest.main()
