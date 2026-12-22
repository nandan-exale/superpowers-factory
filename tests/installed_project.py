"""A throwaway project with the vendored factory installed as /factory-install leaves it."""

import atexit
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"
VENDOR = PLUGIN / "vendor" / "factory"
sys.path.insert(0, str(PLUGIN / "tools"))

from factory_files import AGENTS, LIB  # noqa: E402

# A script loaded in this process finds `runtimes` already imported from the plugin's copy, not from its
# project's factory/lib: Python caches the package once, and a project's folder is deleted with its test.
sys.path.insert(0, str(VENDOR / "factory" / "lib"))
import runtimes  # noqa: E402,F401

# The launcher skill a legacy (in-repo) install has; the vendor no longer ships it, so the harness writes a stand-in.
LEGACY_SKILL = ".claude/skills/factory/SKILL.md"
COPIED = (
    *(f"factory/agents/{name}.md" for name in AGENTS),
    *LIB,
    "factory/bin/orchestrate",
    "factory/config.json",
    "factory/bin/job",
    "factory/bin/gate",
    "factory/bin/route",
    "factory/bin/stop-hook",
    "factory/bin/doctor",
    "factory/bin/runner",
    "factory/runner-settings.json",
    "factory/dashboard.html",
)
LABELS = ("factory", "factory:needs-info", "factory:needs-human", "factory:planned",
          "factory:learning", "factory:digest", "factory:revert", "factory:risk-ok",
          "factory:rejected")
SETTINGS = {"hooks": {"Stop": [{"hooks": [{
    "type": "command",
    "command": "\"$CLAUDE_PROJECT_DIR\"/factory/bin/stop-hook",
    "timeout": 600,
}]}]}}

# Counts its runs and exits with the code in .git/checks-result (default 0).
# Both files live in .git so they never change the tree the hook hashes.
CHECKS_SH = """#!/usr/bin/env bash
set -u
git_dir="$(git rev-parse --git-dir)"
echo run >> "$git_dir/checks-runs"
echo "checks output line"
exit "$(cat "$git_dir/checks-result" 2>/dev/null || echo 0)"
"""

# `gh api .../rules/branches/...` answers $FAKE_GH_RULES_OUT (default none) and exits $FAKE_GH_RULES_EXIT;
# other `gh api ...` answers $FAKE_GH_API_OUT (default: a protected branch) and exits $FAKE_GH_API_EXIT;
# every other call prints the labels file.
FAKE_GH = """#!{python}
import os, sys
if sys.argv[1:2] == ["api"] and "rules/branches" in sys.argv[2]:
    sys.stderr.write(os.environ.get("FAKE_GH_RULES_ERR", ""))
    sys.stdout.write(os.environ.get("FAKE_GH_RULES_OUT", "[]"))
    sys.exit(int(os.environ.get("FAKE_GH_RULES_EXIT", "0")))
if sys.argv[1:2] == ["api"]:
    sys.stderr.write(os.environ.get("FAKE_GH_API_ERR", ""))
    sys.stdout.write(os.environ.get("FAKE_GH_API_OUT",
        '{{"allow_force_pushes": {{"enabled": false}}, "allow_deletions": {{"enabled": false}}}}'))
    sys.exit(int(os.environ.get("FAKE_GH_API_EXIT", "0")))
sys.stdout.write(open(os.environ["FAKE_GH_LABELS"]).read())
"""

# The host tools the runner and doctor call, faked so no test reaches the real Keychain, launchd
# or systemd, and so the platform the tests run on doesn't decide what the scripts find.
HOST_TOOLS = ("security", "launchctl", "secret-tool", "loginctl", "systemctl", "bwrap", "socat")
# A healthy Linux host: secret-tool has the token, linger is on, the timer is active.
HEALTHY_LINUX = {"FAKE_SECRET_TOOL_OUT": "tok-123\n", "FAKE_LOGINCTL_OUT": "Linger=yes\n",
                 "FAKE_SYSTEMCTL_OUT": "active\n"}

# Records argv to $FAKE_RECORD (one JSON line per call) when set; exits $FAKE_<NAME>_EXIT (default 0);
# prints $FAKE_<NAME>_OUT when set. <NAME> is the tool's name in capitals with - as _.
FAKE_TOOL = """#!{python}
import json, os, sys
tool = os.path.basename(sys.argv[0])
name = tool.upper().replace("-", "_")
record = os.environ.get("FAKE_RECORD")
if record:
    with open(record, "a") as f:
        f.write(json.dumps({{"tool": tool, "argv": sys.argv[1:]}}) + "\\n")
sys.stdout.write(os.environ.get(f"FAKE_{{name}}_OUT", ""))
sys.exit(int(os.environ.get(f"FAKE_{{name}}_EXIT", "0")))
"""


def installed_script(case, script, name):
    """A factory/bin script loaded from a built project. Scripts find their repo through layout, so they
    can't load from the vendor folder."""
    tmp = tempfile.TemporaryDirectory()
    case.addCleanup(tmp.cleanup)
    return load_script(name, InstalledProject(tmp.name).factory / "bin" / script)


def load_script(name, path):
    """Import an extensionless script such as factory/bin/runner as a module."""
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    # No factory/bin/__pycache__: it would make the project's tree dirty, and the runner skips dirty trees.
    dont_write, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = dont_write
    return module


def clean_env():
    """Inherited environment minus GIT_*, with the user's git config switched off."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    # No background gc or maintenance: a detached git still writing would race the tempdir cleanup.
    env.update(GIT_CONFIG_COUNT="2", GIT_CONFIG_KEY_0="gc.auto", GIT_CONFIG_VALUE_0="0",
               GIT_CONFIG_KEY_1="maintenance.auto", GIT_CONFIG_VALUE_1="false")
    return env


def git(cwd, *args):
    res = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True,
                         env=clean_env())
    return res.stdout


_TEMPLATES = {}


def _write(path, text, executable=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if executable:
        path.chmod(0o755)


def _template(key):
    """A built project to copy: nothing in it names its own path (repo.json is written after the copy),
    so a copy works anywhere. `key` is (commit, legacy)."""
    if key not in _TEMPLATES:
        tmp = tempfile.TemporaryDirectory(prefix="installed-project-template-")
        atexit.register(tmp.cleanup)
        root = Path(tmp.name).resolve()
        project = InstalledProject.__new__(InstalledProject)
        project._paths(root, legacy=key[1])
        project._build(*key)
        _TEMPLATES[key] = root
    return _TEMPLATES[key]


class InstalledProject:
    """`tmp` is an empty directory; the project is tmp/project, its factory install is in tmp/home (HOME),
    helpers live beside them. `legacy=True` builds the old in-repo install instead: home is the repo."""

    def __init__(self, tmp, commit=True, legacy=False):
        tmp = Path(tmp).resolve()
        self._paths(tmp, legacy)
        shutil.copytree(_template((commit, legacy)), tmp, symlinks=True, dirs_exist_ok=True)
        if not legacy:
            (self.home / "repo.json").write_text(json.dumps({"repo": str(self.root)}))

    def _paths(self, tmp, legacy=False):
        self.root = tmp / "project"
        self.home = self.root if legacy else tmp / "home"
        self.factory = self.home / "factory"
        self.fakebin = tmp / "fakebin"
        self.toolbin = tmp / "toolbin"
        self.labels_file = tmp / "labels.json"
        self.claude_config = tmp / "claude-config"

    def _build(self, commit, legacy=False):
        """The install, manifest and git calls a project costs; done once per process, then copied."""
        self.root.mkdir()
        self.home.mkdir(exist_ok=True)
        self.fakebin.mkdir()
        self.toolbin.mkdir()
        if legacy:
            skill = self.home / LEGACY_SKILL
            skill.parent.mkdir(parents=True, exist_ok=True)
            skill.write_text("---\nname: factory\ndescription: legacy launcher\n---\n")
        for rel in COPIED:
            target = self.home / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(VENDOR / rel, target)
        subprocess.run([sys.executable, str(PLUGIN / "tools" / "factory-manifest"), str(self.home)],
                       check=True, capture_output=True)
        self.write_home("factory/checks.sh", CHECKS_SH, executable=True)
        if legacy:
            self.write(".gitignore", "/factory/jobs/\n/.worktrees/\n")
            self.write(".claude/settings.json", json.dumps(SETTINGS, indent=2) + "\n")
        self.write("AGENTS.md", "# Agents\n")
        self.write("CLAUDE.md", "@AGENTS.md\n")
        gh = self.fakebin / "gh"
        gh.write_text(FAKE_GH.format(python=sys.executable))
        gh.chmod(0o755)
        for tool in HOST_TOOLS:
            path = self.toolbin / tool
            path.write_text(FAKE_TOOL.format(python=sys.executable))
            path.chmod(0o755)
        _write(self.claude_config / "settings.json",
               json.dumps({"enabledPlugins": {"superpowers@superpowers-marketplace": True}}))
        self.set_labels(LABELS)
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        if commit:
            self.commit("install")

    def place_home(self, homes_root):
        """Move this project's home to where factory-home looks under homes_root; return the env var."""
        import factory_home
        homes_root = Path(homes_root)
        homes_root.mkdir(parents=True, exist_ok=True)
        target = homes_root / factory_home.key(self.root)
        self.home.rename(target)
        self.home, self.factory = target, target / "factory"
        (target / "repo.json").write_text(json.dumps({"repo": str(self.root)}))
        return {"FACTORY_HOME_ROOT": str(homes_root)}

    @property
    def git_dir(self):
        return self.root / ".git"

    def write(self, rel, text, executable=False):
        _write(self.root / rel, text, executable)

    def write_home(self, rel, text, executable=False):
        _write(self.home / rel, text, executable)

    def commit(self, message):
        git(self.root, "-c", "user.email=test@example.com", "-c", "user.name=test",
            "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null",
            "commit", "-q", "-m", message)

    def commit_all(self, message):
        git(self.root, "add", "-A")
        self.commit(message)

    def set_checks_script(self, text):
        _write(self.factory / "checks.sh", text, executable=True)

    def set_checks_result(self, code):
        (self.git_dir / "checks-result").write_text(f"{code}\n")

    def checks_runs(self):
        path = self.git_dir / "checks-runs"
        return len(path.read_text().splitlines()) if path.exists() else 0

    def set_labels(self, names):
        self.labels_file.write_text(json.dumps([{"name": name} for name in names]))

    def env(self, gh=True):
        """Environment for running a factory script: no inherited GIT_*, fake host tools, fake gh or none."""
        env = clean_env()
        env["FAKE_GH_LABELS"] = str(self.labels_file)
        env["CLAUDE_CONFIG_DIR"] = str(self.claude_config)  # never the real user's plugins
        env.update(HEALTHY_LINUX)
        if gh:
            env["PATH"] = os.pathsep.join((str(self.fakebin), str(self.toolbin), os.environ.get("PATH", "")))
        else:
            env["PATH"] = os.pathsep.join((str(self.toolbin), "/usr/bin", "/bin"))
        return env

    def run(self, script, *args, stdin="", gh=True, env=None):
        return subprocess.run(
            [sys.executable, str(self.factory / "bin" / script), *args],
            input=stdin, capture_output=True, text=True, cwd=self.root,
            env={**self.env(gh), **(env or {})},
        )
