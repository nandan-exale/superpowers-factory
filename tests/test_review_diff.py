import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from factory_project import FactoryProject, git  # noqa: E402

HELPER = Path(__file__).resolve().parents[1] / "plugin" / "tools" / "factory-review-diff"
REAL_GIT = shutil.which("git")

PR_DIFF = (
    "diff --git a/src/app.py b/src/app.py\n--- a/src/app.py\n+++ b/src/app.py\n@@ -1 +1,2 @@\n x = 1\n+y = 2\n"
)
PR_JSON = {"number": 5, "url": "https://github.com/o/r/pull/5", "title": "Add y", "body": "Sets y.",
           "baseRefName": "main"}

# Answers by env var: FAKE_PR_EXIT, FAKE_PR_JSON, FAKE_PR_DIFF. Logs every call.
FAKE_GH = r'''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_RECORD"], "a") as f:
    f.write(json.dumps(["gh", *args]) + "\n")
if args[:2] == ["pr", "view"]:
    if os.environ.get("FAKE_PR_EXIT"):
        sys.exit("no pull requests found")
    print(os.environ["FAKE_PR_JSON"])
elif args[:2] == ["pr", "diff"]:
    sys.stdout.write(os.environ["FAKE_PR_DIFF"])
else:
    sys.exit("fake gh: unexpected " + " ".join(args))
'''

# Records git's argv, then runs the real git.
FAKE_GIT = f'''#!/usr/bin/env python3
import json, os, sys
with open(os.environ["FAKE_RECORD"], "a") as f:
    f.write(json.dumps(["git", *sys.argv[1:]]) + "\\n")
os.execv({REAL_GIT!r}, ["git", *sys.argv[1:]])
'''

WRITE_WORDS = {"checkout", "switch", "stash", "reset", "commit", "push", "branch", "tag", "worktree", "merge"}
GH_WRITE_WORDS = {"comment", "review", "edit", "label", "merge", "close", "-X", "--method", "-f", "-F",
                  "--field", "--raw-field", "--input"}


class ReviewDiffTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.project = FactoryProject(self.tmp / "proj")
        self.repo = self.project.repo
        self.home_env = self.project.place_home(self.tmp / "homes")
        bindir = self.tmp / "fakebin"
        bindir.mkdir()
        for name, text in (("gh", FAKE_GH), ("git", FAKE_GIT)):
            (bindir / name).write_text(text)
            (bindir / name).chmod(0o755)
        self.record = self.tmp / "calls.jsonl"
        self.tempdir = self.tmp / "tmpdir"
        self.tempdir.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "FAKE_"))}
        self.env.update(**self.home_env, PATH=f"{bindir}{os.pathsep}{os.environ['PATH']}", FAKE_RECORD=str(self.record),
                        FAKE_PR_JSON=json.dumps(PR_JSON), FAKE_PR_DIFF=PR_DIFF, TMPDIR=str(self.tempdir),
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")

    def calls(self, tool=None):
        if not self.record.exists():
            return []
        calls = [json.loads(line) for line in self.record.read_text().splitlines()]
        return [c for c in calls if tool is None or c[0] == tool]

    def run_helper(self, *args, **env):
        res = subprocess.run([sys.executable, str(HELPER), *args], cwd=self.repo, capture_output=True,
                             text=True, env={**self.env, **env})
        facts = {}
        for line in res.stdout.splitlines():
            key, _, value = line.partition(": ")
            facts.setdefault(key, []).append(value)
        return res, facts

    def leftovers(self):
        return list(self.tempdir.glob("factory-review-*"))

    def make_branch(self, name="feature", push=False, keep_local=True):
        git(self.repo, "checkout", "-q", "-b", name)
        (self.repo / "feature.txt").write_text("feature\n")
        git(self.repo, "add", "feature.txt")
        git(self.repo, "commit", "-q", "-m", "Add the feature file")
        if push:
            git(self.repo, "push", "-q", "-u", "origin", name)
        git(self.repo, "checkout", "-q", "main")
        if not keep_local:
            git(self.repo, "branch", "-q", "-D", name)

    def assert_fails(self, res, facts, code=1):
        self.assertEqual(res.returncode, code, res.stdout + res.stderr)
        self.assertEqual(len(res.stderr.strip().splitlines()), 1, res.stderr)
        self.assertNotIn("dir", facts)
        self.assertEqual(self.leftovers(), [])

    def test_pr_forms_print_the_facts_and_save_the_files(self):
        for arg in ("5", "#5", "https://github.com/o/r/pull/5"):
            with self.subTest(arg=arg):
                res, facts = self.run_helper(arg)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(facts["kind"], ["pr"])
                self.assertEqual(facts["target"], ["https://github.com/o/r/pull/5"])
                self.assertEqual(facts["base"], ["main"])
                self.assertEqual(facts["ui-lenses"], ["ux ui"])
                self.assertEqual(facts["file"], ["src/app.py"])
                folder = Path(facts["dir"][0])
                self.assertEqual((folder / "diff.patch").read_text(), PR_DIFF)
                about = (folder / "about.md").read_text()
                self.assertIn("Add y", about)
                self.assertIn("Sets y.", about)
                self.assertEqual(sorted(p.name for p in folder.iterdir()), ["about.md", "diff.patch"])

    def test_pr_base_comes_from_the_pr(self):
        pr = {**PR_JSON, "baseRefName": "release"}
        res, facts = self.run_helper("5", FAKE_PR_JSON=json.dumps(pr))
        self.assertEqual(facts["base"], ["release"])

    def test_pr_with_several_files_lists_each_once(self):
        diff = PR_DIFF + "diff --git a/old.py b/new.py\nsimilarity index 90%\n" \
            + 'diff --git "a/sp ace.py" "b/sp ace.py"\n'
        res, facts = self.run_helper("5", FAKE_PR_DIFF=diff)
        self.assertEqual(facts["file"], ["src/app.py", "new.py", "sp ace.py"])

    def test_branch_local_prints_the_facts_and_commit_message(self):
        self.make_branch()
        res, facts = self.run_helper("feature")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(facts["kind"], ["branch"])
        self.assertEqual(facts["target"], ["feature"])
        self.assertEqual(facts["base"], ["main"])
        self.assertEqual(facts["file"], ["feature.txt"])
        folder = Path(facts["dir"][0])
        self.assertIn("+feature", (folder / "diff.patch").read_text())
        self.assertIn("Add the feature file", (folder / "about.md").read_text())

    def test_branch_only_on_origin(self):
        self.make_branch(push=True, keep_local=False)
        res, facts = self.run_helper("feature")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(facts["file"], ["feature.txt"])
        self.assertIn("Add the feature file", (Path(facts["dir"][0]) / "about.md").read_text())

    def test_branch_run_makes_no_gh_call(self):
        self.make_branch()
        self.run_helper("feature")
        self.assertEqual(self.calls("gh"), [])

    def test_gh_calls_are_reads_only(self):
        self.run_helper("5")
        gh = self.calls("gh")
        self.assertEqual([c[1:3] for c in gh], [["pr", "view"], ["pr", "diff"]])
        for call in gh:
            self.assertFalse(GH_WRITE_WORDS & set(call), call)

    def snapshot(self):
        return [git(self.repo, *cmd) for cmd in (
            ("branch", "--show-current"), ("rev-parse", "HEAD"), ("status", "--porcelain"),
            ("for-each-ref", "refs/heads", "refs/tags"))]

    def test_branch_and_working_tree_are_unchanged(self):
        self.make_branch()
        (self.project.factory / "config.json").write_text(
            (self.project.factory / "config.json").read_text() + "\n")
        (self.repo / "untracked.txt").write_text("mine\n")
        before = self.snapshot()
        self.assertIn("untracked.txt", before[2])
        for arg in ("5", "feature"):
            res, _ = self.run_helper(arg)
            self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual((self.repo / "untracked.txt").read_text(), "mine\n")
        used = {c[1] for c in self.calls("git")}
        self.assertFalse(WRITE_WORDS & used, used)
        self.assertLessEqual(used, {"check-ref-format", "fetch", "rev-parse", "show-ref", "diff", "log"})

    def test_unknown_pr(self):
        res, facts = self.run_helper("5", FAKE_PR_EXIT="1")
        self.assert_fails(res, facts)
        self.assertIn("5", res.stderr)

    def test_unreadable_pr_answer(self):
        res, facts = self.run_helper("5", FAKE_PR_JSON="not json")
        self.assert_fails(res, facts)

    def test_unknown_branch(self):
        res, facts = self.run_helper("nope")
        self.assert_fails(res, facts)
        self.assertIn("nope", res.stderr)

    def test_failed_fetch(self):
        git(self.repo, "remote", "set-url", "origin", str(self.tmp / "missing.git"))
        res, facts = self.run_helper("feature")
        self.assert_fails(res, facts)
        self.assertIn("fetch", res.stderr)

    def test_branch_without_commits_beyond_base(self):
        git(self.repo, "branch", "same")
        res, facts = self.run_helper("same")
        self.assert_fails(res, facts)
        self.assertIn("no changes against main", res.stderr)

    def test_base_that_is_a_refspec_is_refused_before_fetching(self):
        config = self.project.factory / "config.json"
        data = json.loads(config.read_text())
        data["base_branch"] = "main:refs/heads/x"
        config.write_text(json.dumps(data))
        res, facts = self.run_helper("feature")
        self.assert_fails(res, facts)
        self.assertIn("base_branch", res.stderr)
        self.assertEqual([c for c in self.calls("git") if c[1] == "fetch"], [])

    def test_files_are_listed_when_git_is_configured_without_prefixes(self):
        self.make_branch()
        git(self.repo, "config", "diff.noprefix", "true")
        res, facts = self.run_helper("feature")
        self.assertEqual(facts["file"], ["feature.txt"])

    def test_pr_with_empty_diff(self):
        res, facts = self.run_helper("5", FAKE_PR_DIFF="")
        self.assert_fails(res, facts)
        self.assertIn("no changes against main", res.stderr)

    def test_missing_home_says_install(self):
        res, facts = self.run_helper("5", FACTORY_HOME_ROOT=str(self.tmp / "nowhere"))
        self.assert_fails(res, facts)
        self.assertIn("run /factory-install", res.stderr)

    def test_missing_or_unusable_config(self):
        config = self.project.factory / "config.json"
        for text in (None, "{not json", "[]", "{}", '{"base_branch": ""}', '{"base_branch": "-x"}'):
            with self.subTest(config=text):
                if text is None:
                    config.unlink()
                else:
                    config.write_text(text)
                res, facts = self.run_helper("5")
                self.assert_fails(res, facts)
                self.assertIn("/factory-install", res.stderr)

    def test_unsafe_arguments_are_usage_errors(self):
        for args in (["--help"], ["-x"], ["--repo=evil/x"], [], ["5", "6"], [""], ["a..b"], ["x;rm -rf ~"]):
            with self.subTest(args=args):
                res, facts = self.run_helper(*args)
                self.assertEqual(res.returncode, 2, res.stdout)
                self.assertNotIn("dir", facts)
                self.assertEqual(self.leftovers(), [])
        # leading-dash arguments never reach gh or git
        self.record.unlink(missing_ok=True)
        for arg in ("--help", "-x", "--repo=evil/x"):
            self.run_helper(arg)
        self.assertEqual(self.calls(), [])

    def test_issue_url_is_neither_pr_nor_branch(self):
        res, facts = self.run_helper("https://github.com/o/r/issues/5")
        self.assertEqual(res.returncode, 2)
        self.assertEqual(self.calls("gh"), [])

    def test_no_shell_is_used(self):
        self.assertNotIn("shell=True", HELPER.read_text())

    def test_ui_lenses_follow_config(self):
        config = self.project.factory / "config.json"
        data = json.loads(config.read_text())
        data["surface_reviewers"]["ui"] = {"ux": data["surface_reviewers"]["ui"]["ux"]}
        config.write_text(json.dumps(data))
        res, facts = self.run_helper("5")
        self.assertEqual(facts["ui-lenses"], ["ux"])
        del data["surface_reviewers"]["ui"]
        config.write_text(json.dumps(data))
        res, facts = self.run_helper("5")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(facts["ui-lenses"], [""])
        self.assertIn("ui-lenses: \n", res.stdout)


if __name__ == "__main__":
    unittest.main()
