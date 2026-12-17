import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from installed_project import InstalledProject

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"


class FactoryStopHookTest(unittest.TestCase):
    def run_hook(self, cwd, env):
        env = {k: v for k, v in env.items() if k != "FACTORY_RUNNER"}
        return subprocess.run([sys.executable, str(PLUGIN / "hooks" / "factory-stop.py")], input="{}",
                              capture_output=True, text=True, cwd=cwd, env={**env, "CLAUDE_PROJECT_DIR": str(cwd)})

    def test_no_home_does_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = InstalledProject(tmp)
            env = {**p.env(), "FACTORY_HOME_ROOT": str(Path(tmp) / "empty")}
            (p.root / "x.txt").write_text("x")
            res = self.run_hook(p.root, env)
            self.assertEqual((res.returncode, res.stdout, res.stderr), (0, "", ""))
            self.assertEqual(p.checks_runs(), 0)

    def test_not_a_repo_does_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            plain = Path(tmp) / "plain"
            plain.mkdir()
            env = {**InstalledProject(Path(tmp) / "p").env(), "FACTORY_HOME_ROOT": str(Path(tmp) / "homes")}
            res = self.run_hook(plain, env)
            self.assertEqual((res.returncode, res.stdout, res.stderr), (0, "", ""))

    def test_without_git_it_does_nothing_quietly(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = InstalledProject(tmp)
            env = {**p.env(), **p.place_home(Path(tmp) / "homes"), "PATH": str(p.toolbin)}
            (p.root / "x.txt").write_text("x")
            res = self.run_hook(p.root, env)
            self.assertEqual((res.returncode, res.stdout, res.stderr), (0, "", ""))
            self.assertEqual(p.checks_runs(), 0)

    def test_a_missing_project_dir_does_nothing_quietly(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = InstalledProject(tmp)
            env = {**p.env(), **p.place_home(Path(tmp) / "homes")}
            gone = Path(tmp) / "gone"
            res = subprocess.run([sys.executable, str(PLUGIN / "hooks" / "factory-stop.py")], input="{}",
                                 capture_output=True, text=True, cwd=p.root,
                                 env={**env, "CLAUDE_PROJECT_DIR": str(gone)})
            self.assertEqual((res.returncode, res.stdout, res.stderr), (0, "", ""))
            self.assertEqual(p.checks_runs(), 0)

    def test_runner_session_does_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = InstalledProject(tmp)
            env = {**p.env(), **p.place_home(Path(tmp) / "homes"), "FACTORY_RUNNER": "1"}
            (p.root / "x.txt").write_text("x")
            res = subprocess.run([sys.executable, str(PLUGIN / "hooks" / "factory-stop.py")], input="{}",
                                 capture_output=True, text=True, cwd=p.root,
                                 env={**env, "CLAUDE_PROJECT_DIR": str(p.root)})
            self.assertEqual((res.returncode, res.stdout), (0, ""))
            self.assertEqual(p.checks_runs(), 0)

    def test_home_runs_its_stop_hook_on_the_session_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = InstalledProject(tmp)
            env = {**p.env(), **p.place_home(Path(tmp) / "homes")}
            (p.root / "x.txt").write_text("x")
            p.set_checks_result(3)
            res = self.run_hook(p.root, env)
            self.assertEqual(p.checks_runs(), 1)
            self.assertEqual(res.returncode, 2)
            self.assertIn("factory/checks.sh failed (exit 3)", res.stderr)


if __name__ == "__main__":
    unittest.main()
