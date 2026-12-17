import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin" / "vendor" / "factory" / "factory" / "lib"))
import layout  # noqa: E402


class LayoutTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.home = self.tmp / "home"
        (self.home / "factory").mkdir(parents=True)

    def write_repo_json(self, data):
        (self.home / "repo.json").write_text(json.dumps(data))

    def test_home_layout_reads_repo_json(self):
        self.write_repo_json({"repo": str(self.repo)})
        self.assertEqual(layout.repo_of(self.home), self.repo)
        self.assertEqual(layout.worktrees_of(self.home), self.home / "worktrees")
        self.assertTrue(layout.is_home(self.home))

    def test_commands_are_absolute_in_a_home_and_repo_relative_in_legacy(self):
        self.write_repo_json({"repo": str(self.repo)})
        self.assertEqual(layout.command(self.home, "bin/job resume"), f"{self.home}/factory/bin/job resume")
        self.assertEqual(layout.command(self.repo, "bin/job resume"), "factory/bin/job resume")

    def test_shared_commands_name_no_machine_path(self):
        self.write_repo_json({"repo": str(self.repo)})
        self.assertEqual(layout.shared_command(self.home, "bin/job resume"),
                         "`factory/bin/job resume` in the factory home")
        self.assertEqual(layout.shared_command(self.repo, "bin/job resume"), "`factory/bin/job resume`")

    def test_legacy_layout_is_the_repo_itself(self):
        self.assertEqual(layout.repo_of(self.repo), self.repo)
        self.assertEqual(layout.worktrees_of(self.repo), self.repo / ".worktrees")
        self.assertFalse(layout.is_home(self.repo))

    def test_missing_repo_folder_names_it(self):
        self.write_repo_json({"repo": str(self.tmp / "gone")})
        with self.assertRaises(SystemExit) as cm:
            layout.repo_of(self.home)
        self.assertIn("repo moved or deleted", str(cm.exception))
        self.assertIn(str(self.tmp / "gone"), str(cm.exception))

    def test_folder_that_is_not_git_is_refused(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        self.write_repo_json({"repo": str(plain)})
        with self.assertRaises(SystemExit) as cm:
            layout.repo_of(self.home)
        self.assertIn("repo moved or deleted", str(cm.exception))

    def test_unreadable_repo_json_says_reinstall(self):
        (self.home / "repo.json").write_text("{not json")
        with self.assertRaises(SystemExit) as cm:
            layout.repo_of(self.home)
        self.assertIn("run /factory-install", str(cm.exception))

    def test_no_repo_json_and_no_git_says_reinstall(self):
        with self.assertRaises(SystemExit) as cm:
            layout.repo_of(self.home)
        self.assertIn("run /factory-install", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
