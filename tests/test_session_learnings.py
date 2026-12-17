import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from installed_project import InstalledProject, clean_env, git

REPO = Path(__file__).resolve().parents[1]
HOOK = REPO / "plugin/hooks/factory-learn.py"
FIXTURES = REPO / "tests/fixtures/transcripts"
LIB = REPO / "plugin/vendor/factory/factory/lib"
PENDING = "factory/jobs/session-learnings/pending.md"

sys.path.insert(0, str(LIB))
import session_learnings as sl  # noqa: E402

CORRECTIONS = ["Never use var in the scripts.", "Always write tests first.", "Don't commit generated files.",
               "Avoid mocking the database in integration tests.", "Do not run the formatter on whole files."]
OVER_CAP = ["Never commit directly to main.", "Always run the linter before pushing.",
            "Don't add new dependencies without asking.", "Avoid wildcard imports in modules.",
            "Stop adding trailing whitespace to files."]


def hook_env():
    """The test's environment minus FACTORY_*: a factory builder runs these tests with FACTORY_RUNNER set."""
    return {k: v for k, v in clean_env().items() if not k.startswith(("FACTORY_", "CLAUDE_"))}


def fixture_lines(name):
    return (FIXTURES / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()


def user_line(text):
    return json.dumps({"type": "user", "message": {"role": "user", "content": text}})


class ExtractTest(unittest.TestCase):
    def test_corrections_fixture(self):
        self.assertEqual(sl.extract(fixture_lines("corrections")), CORRECTIONS)

    def test_chatter_fixture(self):
        self.assertEqual(sl.extract(fixture_lines("chatter")), [])

    def test_over_cap_fixture_extracts_every_correction(self):
        self.assertEqual(sl.extract(fixture_lines("over-cap")), OVER_CAP)

    def test_duplicates_collapse_by_key(self):
        lines = [user_line("Never use var."), user_line("never   use VAR!")]
        self.assertEqual(sl.extract(lines), ["Never use var."])

    def test_convention_forms_are_rewritten(self):
        lines = [user_line("In this repo, we never push to main."), user_line("We don't edit vendored files."),
                 user_line("Here, we do not squash merges.")]
        self.assertEqual(sl.extract(lines), ["Never push to main.", "Don't edit vendored files.",
                                             "Don't squash merges."])

    def test_long_message_and_long_bullet_are_dropped(self):
        self.assertEqual(sl.extract([user_line("Never " + "x " * 1100)]), [])
        self.assertEqual(sl.extract([user_line("Never " + "word " * 50)]), [])

    def test_unexpected_shapes_are_skipped(self):
        lines = ["[]", "7", '{"type":"user","message":"Never do this thing"}',
                 '{"type":"user","message":{"role":"user","content":5}}']
        self.assertEqual(sl.extract(lines), [])

    def test_token_format_secret_is_dropped(self):
        token = "ghp_" + "a" * 36
        self.assertEqual(sl.extract([user_line(f"Never commit {token} to the repo.")]), [])


class HookCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.project = InstalledProject(self.tmp)
        self.home_env = self.project.place_home(self.tmp / "homes")
        self.root = self.project.root
        self.state = self.project.factory / "jobs/session-learnings"

    def transcript(self, lines, name="t.jsonl"):
        path = self.tmp / name
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def hook(self, event=None, stdin=None, root=None, env=None):
        if stdin is None:
            stdin = json.dumps(event)
        res = subprocess.run([sys.executable, str(HOOK)], input=stdin, capture_output=True, text=True,
                             env={**hook_env(), **self.home_env, "CLAUDE_PROJECT_DIR": str(root or self.root),
                                  **(env or {})})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout, "")
        return res

    def run_hook(self, lines, session="s1", **kw):
        path = self.transcript(lines)
        return self.hook({"session_id": session, "transcript_path": str(path)}, **kw)

    def pending(self):
        path = self.project.home / PENDING
        return [l for l in path.read_text().splitlines() if l.startswith("- ")] if path.exists() else []

    def bullets(self):
        return [l[2:].rsplit(" (session ", 1)[0] for l in self.pending()]

    def job(self, *args):
        return self.project.run("job", "learnings", *args)

    def seed(self, *bullets, session="s0"):
        sl.propose(sl.Where(self.root, self.project.factory), session, list(bullets))


class HookTest(HookCase):
    def test_over_cap_writes_the_first_three(self):
        self.run_hook(fixture_lines("over-cap"))
        self.assertEqual(self.bullets(), OVER_CAP[:3])
        self.assertRegex(self.pending()[0], r"^- Never commit directly to main\. \(session s1, \d{4}-\d{2}-\d{2}\)$")
        self.assertTrue((self.project.home / PENDING).read_text().startswith("# Pending learnings\n"))
        self.assertFalse((self.root / "factory").exists())

    def test_rerun_adds_nothing_and_the_cap_survives_new_corrections(self):
        lines = fixture_lines("over-cap")[:2]
        self.run_hook(lines)
        self.run_hook(lines)
        self.assertEqual(self.bullets(), OVER_CAP[:2])
        self.run_hook(fixture_lines("over-cap"))
        self.assertEqual(self.bullets(), OVER_CAP[:3])
        self.job("accept", "1")
        self.job("reject", "1")
        self.run_hook(fixture_lines("over-cap") + [user_line("Never print debug output.")])
        self.assertEqual(self.bullets(), OVER_CAP[2:3])

    def test_bullet_already_in_the_agent_file_is_not_proposed(self):
        self.project.write("AGENTS.md", "# Agents\n\n- never commit directly to main\n")
        self.run_hook(fixture_lines("over-cap")[:1])
        self.assertFalse((self.project.home / PENDING).exists())

    def test_bullet_pending_from_another_session_is_not_proposed(self):
        self.seed("Never commit directly to main.")
        self.run_hook(fixture_lines("over-cap")[:1], session="s2")
        self.assertEqual(self.bullets(), ["Never commit directly to main."])

    def test_secret_is_dropped(self):
        token = "ghp_" + "a" * 36
        self.run_hook([user_line(f"Never commit {token} to the repo.")])
        self.assertFalse((self.project.home / PENDING).exists())

    def test_git_status_stays_clean(self):
        before = git(self.root, "status", "--porcelain", "--untracked-files=all")
        self.run_hook(fixture_lines("over-cap"))
        self.assertEqual(len(self.pending()), 3)
        self.assertEqual(git(self.root, "status", "--porcelain", "--untracked-files=all"), before)

    def test_project_code_is_never_loaded(self):
        marker = self.tmp / "marker"
        self.project.write_home("factory/lib/session_learnings.py", f"open({str(marker)!r}, 'w').close()\n")
        self.run_hook(fixture_lines("over-cap"))
        self.assertFalse(marker.exists())
        self.assertEqual(len(self.pending()), 3)


class HookSilenceTest(HookCase):
    def test_bad_input_exits_quietly_and_writes_nothing(self):
        garbage = self.transcript(["\x00\x01 not json", "{{{"], "garbage.jsonl")
        cases = {
            "invalid json": dict(stdin="{nope"),
            "array": dict(stdin="[]"),
            "no transcript_path": dict(event={"session_id": "s1"}),
            "missing transcript": dict(event={"session_id": "s1", "transcript_path": str(self.tmp / "nope")}),
            "garbage transcript": dict(event={"session_id": "s1", "transcript_path": str(garbage)}),
        }
        for name, kw in cases.items():
            with self.subTest(name):
                self.hook(**kw)
                self.assertFalse(self.state.exists())

    def test_read_only_jobs_folder_writes_nothing(self):
        jobs = self.project.factory / "jobs"
        jobs.mkdir(parents=True, exist_ok=True)
        jobs.chmod(stat.S_IRUSR | stat.S_IXUSR)
        self.addCleanup(jobs.chmod, stat.S_IRWXU)
        if os.access(jobs, os.W_OK):
            self.skipTest("directory permissions don't apply to this user")
        self.run_hook(fixture_lines("over-cap"))
        self.assertEqual(list(jobs.iterdir()), [])

    def test_places_it_does_not_belong(self):
        lines = fixture_lines("over-cap")
        with self.subTest("FACTORY_RUNNER"):
            self.run_hook(lines, env={"FACTORY_RUNNER": "1"})
            self.assertFalse(self.state.exists())
        with self.subTest("session id"):
            self.run_hook(lines, session="../x")
            self.assertFalse(self.state.exists())
            self.assertFalse((self.project.factory / "jobs/x.json").exists())
        with self.subTest("not a git repo"):
            plain = self.tmp / "plain"
            shutil.copytree(self.root, plain)
            shutil.rmtree(plain / ".git")
            self.run_hook(lines, root=plain)
            self.assertFalse((plain / "factory").exists())
            self.assertFalse(self.state.exists())

    def test_repo_without_the_factory(self):
        bare = self.tmp / "bare"
        bare.mkdir()
        git(bare, "init", "-q")
        (bare / ".gitignore").write_text("/factory/jobs/\n")
        self.run_hook(fixture_lines("over-cap"), root=bare)
        self.assertFalse((bare / "factory").exists())
        self.assertEqual(sorted(p.name for p in (self.tmp / "homes").iterdir()), [self.project.home.name])

    def test_in_repo_install_without_a_home(self):
        legacy = InstalledProject(self.tmp / "legacy", legacy=True)
        self.run_hook(fixture_lines("over-cap"), root=legacy.root)
        self.assertFalse((legacy.root / PENDING).exists())


class ReviewTest(HookCase):
    def setUp(self):
        super().setUp()
        self.seed("Never commit directly to main.", "Always run the linter before pushing.")
        self.agents = self.root / "AGENTS.md"

    def test_listing(self):
        out = self.job().stdout.splitlines()
        self.assertEqual(len(out), 2)
        self.assertRegex(out[0], r"^1\. Never commit directly to main\. \(session s0, \d{4}-\d{2}-\d{2}\)$")
        self.assertTrue(out[1].startswith("2. Always run the linter"))

    def test_listing_none(self):
        self.job("reject", "1", "2")
        self.assertEqual(self.job().stdout.strip(), "LEARNINGS: none pending")

    def test_accept_creates_one_section_and_reuses_it(self):
        res = self.job("accept", "1")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout, "ACCEPTED: Never commit directly to main.\n")
        self.assertEqual(self.agents.read_text(),
                         "# Agents\n\n## Learned from sessions\n\n- Never commit directly to main.\n")
        self.assertEqual(self.bullets(), ["Always run the linter before pushing."])
        self.job("accept", "1")
        text = self.agents.read_text()
        self.assertEqual(text.count("## Learned from sessions"), 1)
        self.assertTrue(text.endswith("- Never commit directly to main.\n- Always run the linter before pushing.\n"))

    def test_accept_goes_before_the_next_heading(self):
        self.agents.write_text("# Agents\n\n## Learned from sessions\n\n- Old rule.\n\n## Other\n\nText\n")
        self.job("accept", "1")
        self.assertEqual(self.agents.read_text(), "# Agents\n\n## Learned from sessions\n\n- Old rule.\n"
                         "- Never commit directly to main.\n\n## Other\n\nText\n")

    def test_accept_skips_a_bullet_the_file_already_has(self):
        self.agents.write_text("# Agents\n\n- never commit directly to main\n")
        before = self.agents.read_text()
        res = self.job("accept", "1")
        self.assertEqual(res.stdout, "ACCEPTED: Never commit directly to main.\n")
        self.assertEqual(self.agents.read_text(), before)
        self.assertEqual(len(self.bullets()), 1)

    def test_accept_writes_claude_md_when_it_is_the_only_agent_file(self):
        self.agents.unlink()
        self.project.write("CLAUDE.md", "# Claude\n")
        self.job("accept", "2")
        self.assertFalse(self.agents.exists())
        self.assertIn("- Always run the linter before pushing.", (self.root / "CLAUDE.md").read_text())

    def test_reject_moves_to_rejected_and_never_proposes_again(self):
        before = self.agents.read_bytes()
        res = self.job("reject", "1")
        self.assertEqual(res.stdout, "REJECTED: Never commit directly to main.\n")
        self.assertEqual(self.agents.read_bytes(), before)
        self.assertEqual((self.state / "rejected.md").read_text(),
                         "- Never commit directly to main.\n")
        self.assertEqual(self.bullets(), ["Always run the linter before pushing."])
        self.run_hook(fixture_lines("over-cap")[:1], session="s9")
        self.assertEqual(self.bullets(), ["Always run the linter before pushing."])

    def test_bad_numbers_change_nothing(self):
        pending = (self.project.home / PENDING).read_bytes()
        agents = self.agents.read_bytes()
        for args in (["accept", "9"], ["accept", "1", "1"], ["reject", "0"], ["reject", "1", "3"], ["accept"],
                     ["accept", "x"], ["bogus", "1"]):
            with self.subTest(args):
                res = self.job(*args)
                self.assertNotEqual(res.returncode, 0)
                self.assertEqual((self.project.home / PENDING).read_bytes(), pending)
                self.assertEqual(self.agents.read_bytes(), agents)


class SymlinkTest(HookCase):
    """Symlinks in the home's session-learnings state are never followed, and a repo's own files can't place any."""

    def setUp(self):
        super().setUp()
        self.outside = self.tmp / "outside"
        self.outside.mkdir()
        self.victim = self.outside / "victim"
        self.victim.write_text("keep\n")
        self.folder = self.state

    def link(self, name, target):
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / name).symlink_to(target)

    def untouched(self):
        self.assertEqual(self.victim.read_text(), "keep\n")
        self.assertEqual(sorted(p.name for p in self.outside.iterdir()), ["victim"])

    def test_symlinks_committed_in_the_repo_are_not_the_state(self):
        repo_folder = self.root / "factory/jobs/session-learnings"
        repo_folder.mkdir(parents=True)
        (repo_folder / "pending.md.tmp").symlink_to(self.victim)
        git(self.root, "add", "-f", "factory/jobs")
        self.project.commit("hostile")
        self.run_hook(fixture_lines("over-cap"))
        self.untouched()
        self.assertEqual(len(self.pending()), 3)

    def test_untracked_symlinks_are_refused_by_the_hook(self):
        for name, target in (("pending.md.tmp", self.victim), (".lock", self.outside / "lockvictim"),
                             ("sessions", self.outside), ("rejected.md", self.victim)):
            with self.subTest(name):
                self.link(name, target)
                self.run_hook(fixture_lines("over-cap"))
                self.untouched()
                (self.folder / name).unlink()

    def test_symlinks_are_refused_by_job_learnings(self):
        self.seed("Never commit directly to main.")
        pending = (self.folder / "pending.md").read_bytes()
        for name, target in (("rejected.md.tmp", self.victim), ("rejected.md", self.victim),
                             (".lock", self.outside / "lockvictim"), ("sessions", self.outside)):
            with self.subTest(name):
                path = self.folder / name
                if path.is_dir():
                    shutil.rmtree(path)
                else:
                    path.unlink(missing_ok=True)
                self.link(name, target)
                for args in (["reject", "1"], ["accept", "1"], []):
                    res = self.job(*args)
                    self.assertNotEqual(res.returncode, 0)
                    self.assertRegex(res.stderr, r"^job: .*symlink")
                    self.assertNotIn("Traceback", res.stderr)
                self.untouched()
                self.assertEqual((self.folder / "pending.md").read_bytes(), pending)
                path.unlink()

    def test_jobs_folder_symlink_is_refused(self):
        shutil.rmtree(self.project.factory / "jobs", ignore_errors=True)
        (self.project.factory / "jobs").symlink_to(self.outside)
        self.run_hook(fixture_lines("over-cap"))
        self.untouched()


class WordingTest(unittest.TestCase):
    def test_docs_name_the_feature(self):
        skill = (REPO / "plugin/skills/factory/SKILL.md").read_text()
        for text in ("bin/job learnings", "learnings accept", "learnings reject"):
            self.assertIn(text, skill)
        readme = (REPO / "plugin/README.md").read_text()
        learning = readme.split("## The learning loop")[1].split("\n---\n")[0]
        runs = readme.split("## What the plugin runs, writes and sends")[1]
        self.assertIn("session-learnings/pending.md", learning)
        self.assertIn("factory-learn.py", runs)

    def test_hook_is_registered(self):
        hooks = json.loads((REPO / "plugin/hooks/hooks.json").read_text())["hooks"]
        self.assertEqual(sorted(hooks), ["SessionStart", "Stop"])
        self.assertEqual(hooks["Stop"][0]["hooks"][0]["command"],
                         'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/factory-learn.py"')
        self.assertEqual(hooks["Stop"][0]["hooks"][0]["timeout"], 10)
        self.assertEqual(hooks["Stop"][1]["hooks"][0]["command"],
                         'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/factory-stop.py"')
        self.assertEqual(hooks["Stop"][1]["hooks"][0]["timeout"], 600)

    def test_fixtures_hold_no_token_format_secret(self):
        res = subprocess.run(["git", "grep", "-nE", r"gh[pousr]_[A-Za-z0-9]{36}|AKIA[0-9A-Z]{16}|sk-ant-", "--",
                              "tests/fixtures/transcripts"], cwd=REPO, capture_output=True, text=True)
        self.assertEqual(res.stdout, "")


class WhereTest(unittest.TestCase):
    def test_state_lives_in_the_factory_dir_and_accept_edits_the_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, factory = Path(tmp) / "repo", Path(tmp) / "home" / "factory"
            repo.mkdir()
            factory.mkdir(parents=True)
            where = sl.Where(repo, factory)
            sl.propose(where, "s1", ["Run scripts/check before saying work is done."])
            self.assertTrue((factory / "jobs" / "session-learnings" / "pending.md").is_file())
            self.assertFalse((repo / "factory").exists())
            sl.accept(where, [1])
            self.assertIn("scripts/check", (repo / "AGENTS.md").read_text())


if __name__ == "__main__":
    unittest.main()
