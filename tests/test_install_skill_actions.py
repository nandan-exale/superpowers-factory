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

    def test_keeps_the_secrets_in_an_environment_only_the_default_branch_deploys(self):
        text = SKILL.read_text()
        for needle in ('gh api -X PUT "repos/{owner}/{repo}/environments/factory"',
                       "deployment_branch_policy[custom_branch_policies]=true",
                       "deployment_branch_policy[protected_branches]=false",
                       "environments/factory/deployment-branch-policies",
                       "defaultBranchRef", "gh secret set FACTORY_CLAUDE_TOKEN --env factory",
                       "gh secret delete", "without the Workflows", "`workflow` scope"):
            self.assertIn(needle, text)
        self.assertNotIn("repository secrets themselves", text)


class UpdateActionsTest(unittest.TestCase):
    def test_update_moves_the_secrets_into_the_environment(self):
        text = (SKILL.parents[1] / "factory-update/SKILL.md").read_text()
        for needle in ("environment: factory", "factory-install/SKILL.md", "--env factory",
                       "gh secret delete", "without the Workflows", "bin/doctor\" --ci"):
            self.assertIn(needle, text)


class ReadmeActionsTest(unittest.TestCase):
    def test_readme_explains_the_environment(self):
        text = " ".join((SKILL.parents[2] / "README.md").read_text().split())
        for needle in ("GitHub Environment named `factory`", "only workflows on that branch get the secrets",
                       "--env factory", "without the Workflows permission", "doctor --ci"):
            self.assertIn(needle, text)

