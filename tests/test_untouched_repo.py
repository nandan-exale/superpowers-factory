import tempfile
import unittest

from installed_project import InstalledProject, git


class UntouchedRepoTest(unittest.TestCase):
    def test_a_home_install_puts_no_factory_files_in_the_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = InstalledProject(tmp)
            tracked = set(git(p.root, "ls-files").split())
            self.assertEqual(tracked, {"AGENTS.md", "CLAUDE.md"})
            self.assertFalse((p.root / "factory").exists())
            self.assertFalse((p.root / ".claude").exists())
            self.assertTrue((p.home / "factory" / "bin" / "job").is_file())


if __name__ == "__main__":
    unittest.main()
