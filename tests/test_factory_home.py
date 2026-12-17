import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"
sys.path.insert(0, str(PLUGIN / "tools"))
import factory_home  # noqa: E402

from installed_project import clean_env  # noqa: E402


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          env=clean_env()).stdout.strip()


class FactoryHomeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.root = self.tmp / "homes"
        self.repo = self.tmp / "My App"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        git(self.repo, "-c", "user.email=t@e", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "i")
        self.env = {**clean_env(), "FACTORY_HOME_ROOT": str(self.root)}
        # factory_home reads FACTORY_HOME_ROOT from os.environ.
        patch = unittest.mock.patch.dict("os.environ", {"FACTORY_HOME_ROOT": str(self.root)})
        patch.start()
        self.addCleanup(patch.stop)

    def cli(self, *args, cwd=None):
        return subprocess.run([sys.executable, str(PLUGIN / "tools" / "factory-home"), *args],
                              cwd=cwd or self.repo, capture_output=True, text=True, env=self.env)

    def test_key_is_basename_and_path_hash(self):
        key = factory_home.key(self.repo)
        self.assertRegex(key, r"^My-App-[0-9a-f]{8}$")

    def test_two_clones_get_different_homes(self):
        other = self.tmp / "clone"
        git(self.tmp, "clone", "-q", str(self.repo), str(other))
        self.assertNotEqual(factory_home.key(self.repo), factory_home.key(other))

    def test_create_writes_repo_json(self):
        res = self.cli("--create")
        self.assertEqual(res.returncode, 0, res.stderr)
        home = Path(res.stdout.strip())
        self.assertEqual(home.parent, self.root)
        self.assertEqual(json.loads((home / "repo.json").read_text())["repo"], str(self.repo))

    def test_without_an_install_it_fails_and_path_still_prints(self):
        res = self.cli()
        self.assertEqual(res.returncode, 1)
        self.assertIn("run /factory-install", res.stderr)
        self.assertEqual(self.cli("--path").stdout.strip(), str(self.root / factory_home.key(self.repo)))

    def test_found_from_main_checkout_and_from_a_linked_worktree(self):
        home = Path(self.cli("--create").stdout.strip())
        (home / "factory" / "bin").mkdir(parents=True)
        (home / "factory" / "bin" / "job").write_text("")
        wt = home / "worktrees" / "001-x"
        git(self.repo, "worktree", "add", "-q", str(wt))
        self.assertEqual(self.cli().stdout.strip(), str(home))
        self.assertEqual(self.cli(cwd=wt).stdout.strip(), str(home))

    def test_outside_a_repo_it_fails(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        res = self.cli(cwd=plain)
        self.assertEqual(res.returncode, 1)
        self.assertIn("not inside a git repository", res.stderr)

    def test_a_relative_root_is_made_absolute(self):
        with unittest.mock.patch.dict("os.environ", {"FACTORY_HOME_ROOT": "rel-homes"}):
            here = os.getcwd()
            self.addCleanup(os.chdir, here)
            os.chdir(self.tmp)
            self.assertEqual(factory_home.root(), self.tmp / "rel-homes")
            self.assertTrue(factory_home.root().is_absolute())

    def test_a_root_under_the_home_folder_is_expanded(self):
        with unittest.mock.patch.dict("os.environ", {"FACTORY_HOME_ROOT": "~/homes", "HOME": str(self.tmp)}):
            self.assertEqual(factory_home.root(), self.tmp / "homes")

    def old_git(self, script):
        """A git on PATH that behaves like git before 2.31 for --path-format, and like the real git otherwise."""
        fakebin = self.tmp / "oldgit"
        fakebin.mkdir()
        real = shutil.which("git")
        (fakebin / "git").write_text(
            f"#!{sys.executable}\nimport os, subprocess, sys\nargs = sys.argv[1:]\n{script}\n"
            f"sys.exit(subprocess.run([{real!r}, *args]).returncode)\n")
        (fakebin / "git").chmod(0o755)
        path = os.pathsep.join((str(fakebin), os.environ.get("PATH", "")))
        patch = unittest.mock.patch.dict("os.environ", {"PATH": path})
        patch.start()
        self.addCleanup(patch.stop)

    def test_git_that_echoes_an_unknown_path_format_flag(self):
        # rev-parse before 2.31 prints an option it doesn't know and goes on.
        self.old_git('if "--path-format=absolute" in args:\n'
                     '    print("--path-format=absolute", flush=True)\n'
                     '    args.remove("--path-format=absolute")')
        sub = self.repo / "sub"
        sub.mkdir()
        self.assertEqual(factory_home.main_checkout(sub), self.repo)
        wt = self.tmp / "wt"
        git(self.repo, "worktree", "add", "-q", str(wt))
        self.assertEqual(factory_home.main_checkout(wt), self.repo)

    def test_git_that_refuses_the_path_format_flag(self):
        self.old_git('if "--path-format=absolute" in args:\n'
                     '    sys.exit("fatal: unknown option --path-format=absolute")')
        sub = self.repo / "sub"
        sub.mkdir()
        self.assertEqual(factory_home.main_checkout(sub), self.repo)
        plain = self.tmp / "plain"
        plain.mkdir()
        with self.assertRaises(factory_home.NotARepo):
            factory_home.main_checkout(plain)

    def test_separate_git_dir_from_its_main_checkout(self):
        main = self.tmp / "sep"
        git(self.tmp, "init", "-q", "--separate-git-dir", str(self.tmp / "store.git"), str(main))
        sub = main / "sub"
        sub.mkdir()
        self.assertEqual(factory_home.main_checkout(sub), main)


if __name__ == "__main__":
    unittest.main()
