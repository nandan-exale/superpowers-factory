import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"


class UpdateSkillHomeTest(unittest.TestCase):
    def test_update_moves_old_installs_then_updates_the_home(self):
        text = (PLUGIN / "skills/factory-update/SKILL.md").read_text()
        for needle in ('"$BIN/factory-migrate"', 'HOME_DIR="$("$BIN/factory-home")"',
                       '"$BIN/factory-update-plan" "$HOME_DIR"', '"$HOME_DIR/factory/bin/doctor" --fast',
                       "publish-state"):
            self.assertIn(needle, text)

    def test_update_says_publish_state_alone_makes_ci_refuse(self):
        text = (PLUGIN / "skills/factory-update/SKILL.md").read_text()
        for needle in ("merge the new workflow", "refuse to run"):
            self.assertIn(needle, text)

    def test_readme_explains_the_pinned_hash(self):
        text = (PLUGIN / "README.md").read_text()
        for needle in ("FACTORY_CODE_SHA256", "refuses to run"):
            self.assertIn(needle, text)

    def test_update_carries_the_projects_edits_through_the_move(self):
        text = (PLUGIN / "skills/factory-update/SKILL.md").read_text()
        for needle in ('"$BIN/factory-update-plan" . --edited', 'cp "$SAVED/$f" "$HOME_DIR/$f"'):
            self.assertIn(needle, text)

    def test_update_lets_the_user_pick_a_copy_when_both_exist(self):
        text = (PLUGIN / "skills/factory-update/SKILL.md").read_text()
        for needle in ('"$BIN/factory-migrate" --keep-home', '"$BIN/factory-migrate" --keep-repo',
                       "jobs-archive/from-repo", "factory-set-aside"):
            self.assertIn(needle, text)
        self.assertNotIn("rm -rf", text)

    def test_update_stops_the_old_runner_before_the_move_and_offers_the_homes_after(self):
        text = (PLUGIN / "skills/factory-update/SKILL.md").read_text()
        uninstall = text.index("factory/bin/runner uninstall")
        self.assertLess(uninstall, text.index('Run `"$BIN/factory-migrate"`'))
        self.assertIn('"$HOME_DIR/factory/bin/runner" install', text)

    def test_uninstall_removes_the_home_and_keeps_history(self):
        text = (PLUGIN / "skills/factory-uninstall/SKILL.md").read_text()
        for needle in ('"$HOME_DIR/jobs-archive"', "git worktree remove", "git worktree prune"):
            self.assertIn(needle, text)
        self.assertNotIn("Keep `/factory/jobs/` and `/.worktrees/`", text)


if __name__ == "__main__":
    unittest.main()
