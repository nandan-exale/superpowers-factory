import re
import subprocess
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"
SKILL = PLUGIN / "skills/factory-uninstall/SKILL.md"


def section(old):
    text = SKILL.read_text()
    split = text.index("\n## Old in-repo install")
    return text[split:] if old else text[:split]


def step(n, old=False):
    text = section(old)
    return text[text.index(f"\n{n}. "):text.index(f"\n{n + 1}. ")]


class HomeStepsTest(unittest.TestCase):
    def test_finds_the_home_and_falls_back_to_the_old_steps(self):
        installed = step(1)
        self.assertIn('HOME_DIR="$("$BIN/factory-home")"', installed)
        self.assertIn("Old in-repo install", installed)

    def test_stops_while_a_job_worktree_is_in_the_home(self):
        self.assertIn("`$HOME_DIR/worktrees/`", step(2))
        self.assertIn("stop", step(2))

    def test_removes_leftover_worktrees_only_after_a_yes(self):
        worktrees = " ".join(step(4).split())
        self.assertIn("git worktree prune", worktrees)
        self.assertIn("only after a yes, run `git worktree remove --force <path>`", worktrees)

    def test_archives_the_jobs_before_deleting_the_home_copy(self):
        history = step(5)
        archive = history.index('mv "$HOME_DIR/factory/jobs"/* "$HOME_DIR/jobs-archive"/')
        self.assertLess(history.index('"$HOME_DIR/jobs-archive/checks.sh"'), archive)
        self.assertLess(history.index('"$HOME_DIR/jobs-archive/reproduce.sh"'), archive)
        self.assertLess(archive, history.index('delete `"$HOME_DIR/factory"`'))
        self.assertIn("still holds anything", history)
        self.assertIn("nothing else in `$HOME_DIR`", " ".join(history.split()))

    def test_settings_tool_is_only_for_old_installs(self):
        self.assertNotIn("factory-uninstall-settings", section(old=False))
        self.assertIn("factory-uninstall-settings", section(old=True))

    def test_never_commits_and_says_where_the_history_is(self):
        handover = " ".join(section(old=False)[section(old=False).index("\n9. "):].split())
        self.assertIn("let them commit", handover)
        self.assertIn('`rm -rf "$HOME_DIR"` removes it', handover)


class FilesStepTest(unittest.TestCase):
    def test_only_manifest_keys_in_files_are_deleted(self):
        files = step(4, old=True)
        self.assertIn("`FILES`", files)
        self.assertIn("only", files)
        for refused in ("absolute", "`..`", "isn't in `FILES`", "never delete"):
            self.assertIn(refused, " ".join(files.split()))

    def test_empty_directory_cleanup_keeps_job_history(self):
        command = re.search(r"`(find factory \.claude [^`]*)`", step(4, old=True)).group(1)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel in ("factory/jobs/001/round-2", "factory/bin", ".claude/agents", ".claude/skills/factory"):
                (root / rel).mkdir(parents=True)
            subprocess.run(command, shell=True, cwd=root, check=True)
            self.assertTrue((root / "factory/jobs/001/round-2").is_dir())
            for gone in ("factory/bin", ".claude"):
                self.assertFalse((root / gone).exists(), gone)

    def test_empty_job_history_folder_is_kept(self):
        command = re.search(r"`(find factory \.claude [^`]*)`", step(4, old=True)).group(1)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel in ("factory/jobs", ".claude"):
                (root / rel).mkdir(parents=True)
            subprocess.run(command, shell=True, cwd=root, check=True)
            self.assertTrue((root / "factory/jobs").is_dir())


class DigestLabelTest(unittest.TestCase):
    def test_deletes_the_digest_label(self):
        text = (PLUGIN / "skills" / "factory-uninstall" / "SKILL.md").read_text()
        self.assertIn("gh label delete factory:digest --yes", text)

    def test_install_creates_the_digest_label(self):
        text = (PLUGIN / "skills" / "factory-install" / "SKILL.md").read_text()
        self.assertIn("gh label create factory:digest", text)


if __name__ == "__main__":
    unittest.main()
