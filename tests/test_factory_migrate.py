import fcntl
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from installed_project import InstalledProject, git, installed_script, load_script

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"
sys.path.insert(0, str(PLUGIN / "tools"))

import factory_home  # noqa: E402


class MigrateBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.p = InstalledProject(self.tmp, legacy=True)
        self.homes = self.tmp / "homes"
        # HOME is a temp folder (where the old runner's plist or systemd units would be), and launchctl and
        # systemctl are the fakes p.env() puts on PATH: no test looks at the real scheduler.
        self.user_home = self.tmp / "user-home"
        self.user_home.mkdir()
        self.env = {**self.p.env(), "FACTORY_HOME_ROOT": str(self.homes), "HOME": str(self.user_home)}
        patch = mock.patch.dict("os.environ", {"FACTORY_HOME_ROOT": str(self.homes)})
        patch.start()
        self.addCleanup(patch.stop)

    def migrate(self, *args):
        return subprocess.run([sys.executable, str(PLUGIN / "tools" / "factory-migrate"), *args], cwd=self.p.root,
                              capture_output=True, text=True, env=self.env)

    def add_job(self, factory, job_id):
        (factory / "jobs" / job_id).mkdir(parents=True)
        (factory / "jobs" / job_id / "job.json").write_text(json.dumps(
            {"id": job_id, "worktree": str(self.p.root / ".worktrees" / job_id), "stage": "done",
             "round": 1, "cost_usd": 0.0, "cost_known": True}))

    def target(self):
        return self.homes / factory_home.key(self.p.root)


class MigrateTest(MigrateBase):
    def test_moves_adapted_files_and_jobs_and_stages_the_removal(self):
        self.p.set_checks_script("#!/usr/bin/env bash\necho mine\n")
        self.add_job(self.p.root / "factory", "001-a")
        res = self.migrate()
        self.assertEqual(res.returncode, 0, res.stderr)
        home = Path(res.stdout.strip().splitlines()[-1].split(": ", 1)[1])
        self.assertEqual(home, self.target())
        self.assertIn("echo mine", (home / "factory/checks.sh").read_text())
        self.assertTrue((home / "factory/bin/job").is_file())
        self.assertEqual(json.loads((home / "repo.json").read_text())["repo"], str(self.p.root))
        job = json.loads((home / "factory/jobs/001-a/job.json").read_text())
        self.assertEqual(job["worktree"], str(home / "worktrees/001-a"))
        self.assertFalse((self.p.root / "factory").exists())
        self.assertFalse((self.p.root / ".claude/skills/factory").exists())
        staged = git(self.p.root, "diff", "--cached", "--name-only").split()
        self.assertIn("factory/bin/job", staged)
        self.assertIn(".claude/skills/factory/SKILL.md", staged)
        self.assertIn(".claude/settings.json", staged)
        self.assertIn(".gitignore", staged)
        self.assertNotIn("factory/bin/stop-hook", (self.p.root / ".claude/settings.json").read_text())
        self.assertNotIn(".worktrees", (self.p.root / ".gitignore").read_text())
        self.assertEqual(git(self.p.root, "log", "--oneline").count("\n"), 1, "never commits")

    def test_the_project_s_reproduce_script_moves_too(self):
        self.p.write("factory/reproduce.sh", "exit 0  # ours\n")
        self.p.commit_all("add reproduce.sh")
        res = self.migrate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual((self.target() / "factory/reproduce.sh").read_text(), "exit 0  # ours\n")

    def test_refuses_while_a_job_worktree_exists(self):
        (self.p.root / ".worktrees/001-a").mkdir(parents=True)
        res = self.migrate()
        self.assertNotEqual(res.returncode, 0)
        self.assertIn(".worktrees/001-a", res.stderr)
        self.assertTrue((self.p.root / "factory/bin/job").is_file())
        self.assertFalse(self.homes.exists())

    def test_refuses_while_a_factory_file_has_uncommitted_edits(self):
        (self.p.root / "factory/bin/gate").write_text("# my gate, not committed\n")
        res = self.migrate()
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("factory/bin/gate", res.stderr)
        self.assertIn("my gate", (self.p.root / "factory/bin/gate").read_text())
        self.assertFalse(self.homes.exists())

    def test_uncommitted_edits_are_listed_by_their_real_paths(self):
        odd = self.p.root / "factory" / "notes ü.md"
        odd.write_text("v1\n")
        self.p.commit_all("notes")
        odd.write_text("v2\n")
        git(self.p.root, "mv", "factory/bin/gate", "factory/bin/gate-old")
        res = self.migrate()
        self.assertNotEqual(res.returncode, 0)
        listed = res.stderr.split(": ", 2)[-1].strip().split(", ")
        self.assertEqual(sorted(listed), ["factory/bin/gate", "factory/bin/gate-old", "factory/notes ü.md"])
        self.assertFalse(self.homes.exists())

    def test_refuses_when_a_home_already_exists(self):
        self.assertEqual(self.migrate().returncode, 0)
        git(self.p.root, "reset", "-q", "--hard")
        res = self.migrate()
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("already has a factory home", res.stderr)

    def test_legacy_copy_and_a_partial_home_are_both_left_untouched(self):
        # What the session hook's two-copies notice sees: a home with its own job, and the old copy
        # in the repo with another. Neither side may be overwritten or deleted.
        self.add_job(self.p.root / "factory", "001-old")
        home = factory_home.create(self.p.root)
        self.add_job(home / "factory", "002-new")
        before = (home / "factory/jobs/002-new/job.json").read_text()
        res = self.migrate()
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("already has a factory home", res.stderr)
        self.assertIn("001-old", res.stderr)
        self.assertIn("002-new", res.stderr)
        self.assertEqual((home / "factory/jobs/002-new/job.json").read_text(), before)
        self.assertFalse((home / "factory/jobs/001-old").exists())
        self.assertFalse((home / "factory/bin").exists())
        self.assertTrue((self.p.root / "factory/jobs/001-old/job.json").is_file())
        self.assertTrue((self.p.root / "factory/bin/job").is_file())
        self.assertEqual(git(self.p.root, "status", "--porcelain"), "")

    def test_home_left_by_an_uninstall_is_reused_and_keeps_its_archive(self):
        home = factory_home.create(self.p.root)
        (home / "jobs-archive/000-x").mkdir(parents=True)
        res = self.migrate()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((home / "factory/bin/job").is_file())
        self.assertTrue((home / "jobs-archive/000-x").is_dir())

    def test_untracked_files_other_than_jobs_stay_in_the_repo_and_are_reported(self):
        (self.p.root / "factory/scratch.log").write_text("untracked\n")
        res = self.migrate()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((self.p.root / "factory/scratch.log").is_file())
        self.assertIn("factory/scratch.log", res.stdout)
        self.assertFalse((self.p.root / "factory/bin").exists())


    def test_edits_saved_before_the_move_come_back_through_update_plan(self):
        # What /factory-update does: list the edits with --edited, move, put the saved copies in the home,
        # then run the usual update there.
        gate = "factory/bin/gate"
        (self.p.root / gate).write_text("# my gate\n")
        self.p.commit_all("edit gate")
        plan = [sys.executable, str(PLUGIN / "tools" / "factory-update-plan")]
        res = subprocess.run([*plan, str(self.p.root), "--edited"], capture_output=True, text=True, env=self.env)
        self.assertIn(f"edited\t{gate}\n", res.stdout, res.stderr)
        res = self.migrate()
        self.assertEqual(res.returncode, 0, res.stderr)
        home = self.target()
        (home / gate).write_text("# my gate\n")
        res = subprocess.run([*plan, str(home)], capture_output=True, text=True, env=self.env)
        self.assertIn(f"unchanged\t{gate}", res.stdout, "upstream didn't change it: the project's copy stays")
        manifest = json.loads((home / "factory/manifest.json").read_text())
        manifest["files"][gate] = "0" * 64  # installed from an older upstream copy
        (home / "factory/manifest.json").write_text(json.dumps(manifest))
        res = subprocess.run([*plan, str(home)], capture_output=True, text=True, env=self.env)
        self.assertIn(f"merge\t{gate}", res.stdout, "both changed: offered as a merge")


MIGRATE = load_script("factory_migrate", PLUGIN / "tools" / "factory-migrate")


class OldRunnerTest(MigrateBase):
    """A tick of the old in-repo runner during the move could write job state the move then deletes, and
    after it the scheduler would run a deleted script. Migrate refuses while either can happen."""

    def runner_path(self):
        return str(self.p.root / "factory" / "bin" / "runner")

    def schedule_old_runner(self, runner_path):
        """What `runner install` leaves: a plist on macOS, systemd units on Linux (both written here, so
        the test means the same on either)."""
        agents = self.user_home / "Library" / "LaunchAgents"
        agents.mkdir(parents=True)
        (agents / f"{MIGRATE.launchd_label(self.p.root)}.plist").write_text(
            f"<plist><array><string>{runner_path}</string><string>tick</string></array></plist>\n")
        units = self.user_home / ".config" / "systemd" / "user"
        units.mkdir(parents=True)
        unit = MIGRATE.systemd_unit(self.p.root)
        (units / f"{unit}.service").write_text(f"[Service]\nExecStart=/usr/bin/python3 {runner_path} tick\n")
        (units / f"{unit}.timer").write_text("[Timer]\nOnUnitActiveSec=10min\n")

    def assert_untouched(self, res):
        self.assertNotEqual(res.returncode, 0)
        self.assertTrue((self.p.root / "factory/bin/job").is_file())
        self.assertFalse((self.target() / "factory").exists())
        self.assertEqual(git(self.p.root, "status", "--porcelain"), "")

    def test_names_match_the_runners(self):
        runner = installed_script(self, "runner", "runner_for_migrate")
        self.assertEqual(MIGRATE.launchd_label(runner.REPO), runner.label())
        self.assertEqual(MIGRATE.systemd_unit(runner.REPO), runner.unit_name())

    def test_refuses_while_the_old_runner_is_installed(self):
        self.schedule_old_runner(self.runner_path())
        res = self.migrate()
        self.assert_untouched(res)
        self.assertIn(f"{self.runner_path()} uninstall", res.stderr)

    def test_refuses_while_the_old_runner_is_loaded_without_its_file(self):
        env = {"FAKE_LAUNCHCTL_OUT": f"arguments = {{ python3 {self.runner_path()} tick }}\n",
               "FAKE_SYSTEMCTL_OUT": f"ExecStart=python3 {self.runner_path()} tick\n"}
        res = subprocess.run([sys.executable, str(PLUGIN / "tools" / "factory-migrate")], cwd=self.p.root,
                             capture_output=True, text=True, env={**self.env, **env})
        self.assert_untouched(res)
        self.assertIn("runner uninstall", res.stderr)

    def test_a_runner_installed_from_the_home_is_not_the_old_one(self):
        self.schedule_old_runner(str(self.target() / "factory" / "bin" / "runner"))
        res = self.migrate()
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_keep_flags_refuse_while_the_old_runner_is_installed(self):
        self.assertEqual(self.migrate().returncode, 0)
        git(self.p.root, "reset", "-q", "--hard")
        self.schedule_old_runner(self.runner_path())
        for flag in ("--keep-home", "--keep-repo"):
            res = self.migrate(flag)
            self.assertNotEqual(res.returncode, 0, flag)
            self.assertIn("runner uninstall", res.stderr)
            self.assertTrue((self.p.root / "factory/bin/job").is_file())
            self.assertFalse((self.target() / "factory-set-aside").exists())

    def hold_run_lock(self):
        lock = open(self.p.root / ".git" / "factory-orchestrate.lock", "w")
        self.addCleanup(lock.close)
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_refuses_while_a_factory_run_holds_the_lock(self):
        self.hold_run_lock()
        res = self.migrate()
        self.assert_untouched(res)
        self.assertIn("factory run is in progress", res.stderr)

    def test_keep_flags_refuse_while_a_factory_run_holds_the_lock(self):
        self.assertEqual(self.migrate().returncode, 0)
        git(self.p.root, "reset", "-q", "--hard")
        self.hold_run_lock()
        for flag in ("--keep-home", "--keep-repo"):
            res = self.migrate(flag)
            self.assertNotEqual(res.returncode, 0, flag)
            self.assertIn("factory run is in progress", res.stderr)
            self.assertTrue((self.p.root / "factory/bin/job").is_file())

    def test_the_lock_is_held_for_the_whole_move(self):
        top = self.p.root
        with MIGRATE.run_locks(top, self.target()):
            with open(top / ".git" / "factory-orchestrate.lock", "w") as other:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with open(top / ".git" / "factory-orchestrate.lock", "w") as other:
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)


class TwoCopiesTest(MigrateBase):
    """A home and an old in-repo copy: --keep-home or --keep-repo picks one; no job is deleted."""

    def setUp(self):
        super().setUp()
        self.add_job(self.p.root / "factory", "001-old")
        self.assertEqual(self.migrate().returncode, 0)
        git(self.p.root, "reset", "-q", "--hard")  # the in-repo copy is back; its job went with the move
        self.add_job(self.p.root / "factory", "003-repo")
        self.home = self.target()
        self.add_job(self.home / "factory", "002-home")


    def test_keep_home_archives_the_repo_jobs_and_removes_the_repo_copy(self):
        res = self.migrate("--keep-home")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((self.home / "factory/jobs/002-home/job.json").is_file())
        self.assertTrue((self.home / "jobs-archive/from-repo/003-repo/job.json").is_file())
        self.assertFalse((self.p.root / "factory").exists())
        self.assertIn("factory/bin/job", git(self.p.root, "diff", "--cached", "--name-only").split())
        self.assertNotIn(".worktrees", (self.p.root / ".gitignore").read_text())
        self.assertIn(str(self.home / "jobs-archive/from-repo"), res.stdout)

    def test_keep_home_refuses_when_an_archived_job_has_the_same_id(self):
        (self.home / "jobs-archive/from-repo/003-repo").mkdir(parents=True)
        res = self.migrate("--keep-home")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("003-repo", res.stderr)
        self.assertTrue((self.p.root / "factory/jobs/003-repo/job.json").is_file())
        self.assertTrue((self.p.root / "factory/bin/job").is_file())

    def test_keep_home_refuses_uncommitted_edits_to_any_repo_factory_file(self):
        (self.p.root / "factory/checks.sh").write_text("echo not committed\n")
        res = self.migrate("--keep-home")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("factory/checks.sh", res.stderr)
        self.assertTrue((self.p.root / "factory/bin/job").is_file())

    def test_keep_home_refuses_a_home_without_a_factory(self):
        shutil.rmtree(self.home / "factory/bin")
        res = self.migrate("--keep-home")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("--keep-repo", res.stderr)
        self.assertTrue((self.p.root / "factory/bin/job").is_file())

    def test_keep_repo_sets_the_home_copy_aside_and_moves_the_repo_copy_in(self):
        self.p.set_checks_script("#!/usr/bin/env bash\necho repo\n")
        self.p.commit_all("repo checks")
        res = self.migrate("--keep-repo")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((self.home / "factory-set-aside/jobs/002-home/job.json").is_file())
        self.assertTrue((self.home / "factory/jobs/003-repo/job.json").is_file())
        self.assertFalse((self.home / "factory/jobs/002-home").exists())
        self.assertIn("echo repo", (self.home / "factory/checks.sh").read_text())
        self.assertFalse((self.p.root / "factory").exists())
        self.assertIn(str(self.home / "factory-set-aside"), res.stdout)

    def test_keep_repo_refuses_while_a_home_worktree_exists(self):
        (self.home / "worktrees/002-home").mkdir(parents=True)
        res = self.migrate("--keep-repo")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("002-home", res.stderr)
        self.assertTrue((self.home / "factory/jobs/002-home/job.json").is_file())
        self.assertFalse((self.home / "factory-set-aside").exists())

    def test_keep_repo_refuses_when_a_set_aside_copy_exists(self):
        (self.home / "factory-set-aside").mkdir()
        res = self.migrate("--keep-repo")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("factory-set-aside", res.stderr)
        self.assertTrue((self.home / "factory/jobs/002-home/job.json").is_file())

    def test_a_flag_without_two_copies_is_refused(self):
        shutil.rmtree(self.home / "factory")
        for flag in ("--keep-home", "--keep-repo"):
            res = self.migrate(flag)
            self.assertNotEqual(res.returncode, 0, flag)
            self.assertIn("no factory home", res.stderr)
        self.assertTrue((self.p.root / "factory/bin/job").is_file())


if __name__ == "__main__":
    unittest.main()
