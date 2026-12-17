import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "plugin/skills/factory-install/SKILL.md"


class InstallActionsTest(unittest.TestCase):
    def test_offers_the_workflow_off_by_default_with_secrets_and_a_public_repo_warning(self):
        text = SKILL.read_text()
        for needle in ("factory/bin/runner\" workflow --cli-version", ".github/workflows/factory-runner.yml",
                       "FACTORY_CLAUDE_TOKEN", "FACTORY_GH_TOKEN", "gh repo view --json visibility",
                       "never ask for", "off by default", "factory/bin/doctor\" --ci"):
            self.assertIn(needle, text)

    def test_says_config_changes_need_a_new_workflow_merged(self):
        text = SKILL.read_text()
        for needle in ("re-run `runner workflow`", "merge the new workflow", "refuse to run"):
            self.assertIn(needle, text)

    def test_install_targets_the_factory_home(self):
        text = SKILL.read_text()
        for needle in ('FACTORY_HOME="$("$BIN/factory-home" --create)"', 'cp "$VENDOR/$f" "$FACTORY_HOME/$f"',
                       '"$BIN/factory-manifest" "$FACTORY_HOME"', "runner\" publish-state"):
            self.assertIn(needle, text)
        for gone in (".claude/skills/factory/SKILL.md", "\"$CLAUDE_PROJECT_DIR\"/factory/bin/stop-hook",
                     "/factory/jobs/", "bash factory/checks.sh"):
            self.assertNotIn(gone, text)
