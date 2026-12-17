import json
import re
import unittest
from pathlib import Path

VENDOR = Path(__file__).resolve().parents[1] / "plugin" / "vendor" / "factory"
AGENTS = sorted((VENDOR / "factory" / "agents").glob("*.md"))


class HomeWordingTest(unittest.TestCase):
    def test_no_agent_runs_factory_scripts_from_the_main_checkout(self):
        for path in AGENTS:
            text = path.read_text()
            self.assertNotIn("cd <main checkout> && factory/bin/", text, path.name)
            self.assertIsNone(re.search(r"(?<![\w>/])factory/bin/job ", text), path.name)

    def test_agents_name_factory_files_by_factory_home(self):
        builder = (VENDOR / "factory/agents/builder.md").read_text()
        self.assertIn("<factory home>/factory/bin/job push", builder)
        self.assertIn("<factory home>/factory/checks.sh", builder)

    def test_protected_paths_default_is_empty(self):
        self.assertEqual(json.loads((VENDOR / "factory/config.json").read_text())["protected_paths"], [])

    def test_factory_skill_is_not_vendored(self):
        self.assertFalse((VENDOR / ".claude/skills/factory/SKILL.md").exists())

    def test_install_md_copies_to_the_factory_home(self):
        text = (VENDOR / "INSTALL.md").read_text()
        self.assertIn("~/.superpowers-factory", text)
        self.assertNotIn(".claude/skills/factory/SKILL.md", text)


if __name__ == "__main__":
    unittest.main()
