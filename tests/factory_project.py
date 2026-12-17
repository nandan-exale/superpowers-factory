"""A throwaway project with a bare origin and the vendored factory scripts."""

import atexit
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "plugin"
VENDOR = PLUGIN / "vendor" / "factory"
SPEC_PATH = "docs/superpowers/specs/2026-11-12-widget-design.md"
PLAN_PATH = "docs/superpowers/plans/2026-11-12-widget.md"
SPEC_TEXT = "# Widget design\n\nThe widget spins.\n"
PLAN_TEXT = "# Widget plan\n\n### Task 1: Spin\n"

# A job loaded in this process finds `runtimes` already imported from the plugin's copy, not from its
# project's factory/lib: Python caches the package once, and a project's folder is deleted with its test.
sys.path.insert(0, str(VENDOR / "factory" / "lib"))
import runtimes  # noqa: E402,F401


def git(cwd, *args):
    res = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True)
    return res.stdout.strip()


_TEMPLATES = {}


def _template(home):
    if home not in _TEMPLATES:
        tmp = tempfile.TemporaryDirectory(prefix="factory-project-template-")
        atexit.register(tmp.cleanup)
        root = Path(tmp.name).resolve()
        project = FactoryProject.__new__(FactoryProject)
        project.origin, project.repo = root / "origin.git", root / "project"
        project.home = root / "home" if home else project.repo
        project._build(root)
        _TEMPLATES[home] = project
    return _TEMPLATES[home]


def plan_body(commit, spec=SPEC_PATH, plan=PLAN_PATH, risk="medium", surfaces="[ui]"):
    return (
        "Build the widget.\n\n"
        "```factory-plan\n"
        f"spec: {spec}\nplan: {plan}\ncommit: {commit}\nrisk: {risk}\nsurfaces: {surfaces}\n"
        "```\n"
    )


class FactoryProject:
    def __init__(self, root, home=True):
        """`home=True` installs the factory in root/home, outside the repo, as /factory-install leaves it;
        `home=False` builds the old in-repo install, where home is the repo."""
        root = Path(root).resolve()
        self.origin = root / "origin.git"
        self.repo = root / "project"
        template = _template(home)
        shutil.copytree(template.origin, self.origin, symlinks=True)
        shutil.copytree(template.repo, self.repo, symlinks=True)
        config = self.repo / ".git" / "config"
        config.write_text(config.read_text().replace(str(template.origin), str(self.origin)))
        self.sha = template.sha
        self.gh_calls = []
        self.issue = None
        self.rejections = []
        self.home = self.repo
        if home:
            self.home = root / "home"
            shutil.copytree(template.home, self.home, symlinks=True)
            (self.home / "repo.json").write_text(json.dumps({"repo": str(self.repo)}))
        self.factory = self.home / "factory"

    def place_home(self, homes_root):
        """Move this project's home to where factory-home looks under homes_root; return the env."""
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin" / "tools"))
        import factory_home
        homes_root = Path(homes_root)
        homes_root.mkdir(parents=True, exist_ok=True)
        target = homes_root / factory_home.key(self.repo)
        self.home.rename(target)
        self.home, self.factory = target, target / "factory"
        (target / "repo.json").write_text(json.dumps({"repo": str(self.repo)}))
        return {"FACTORY_HOME_ROOT": str(homes_root)}

    def _build(self, root):
        """The ~10 git calls a project costs; done once per process, then copied."""
        git(root, "init", "-q", "--bare", "-b", "main", str(self.origin))
        git(self.origin, "config", "receive.autogc", "false")
        git(root, "clone", "-q", str(self.origin), str(self.repo))
        git(self.repo, "config", "user.email", "test@example.com")
        git(self.repo, "config", "user.name", "Test")
        factory = self.home / "factory"
        (factory / "bin").mkdir(parents=True)
        for script in ("job", "route"):
            shutil.copy(VENDOR / "factory" / "bin" / script, factory / "bin" / script)
        # job imports the runtime adapters for their CAPS.
        shutil.copytree(VENDOR / "factory" / "lib", factory / "lib",
                        ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(VENDOR / "factory" / "config.json", factory / "config.json")
        for path, text in ((SPEC_PATH, SPEC_TEXT), (PLAN_PATH, PLAN_TEXT)):
            target = self.repo / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "init")
        git(self.repo, "push", "-q", "-u", "origin", "main")
        self.sha = git(self.repo, "rev-parse", "HEAD")

    def unpushed_commit(self):
        """A commit that exists locally but not on origin/main."""
        git(self.repo, "checkout", "-q", "-b", "local-only")
        (self.repo / "local.txt").write_text("local\n")
        git(self.repo, "add", "local.txt")
        git(self.repo, "commit", "-q", "-m", "local only")
        sha = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "checkout", "-q", "main")
        return sha

    def set_issue(self, body, labels=("factory", "factory:planned"), number=7):
        self.issue = {
            "number": number, "title": "Build the widget", "body": body,
            "author": {"login": "operator"}, "labels": [{"name": n} for n in labels],
            "state": "OPEN", "url": f"https://github.com/o/r/issues/{number}", "comments": [],
        }

    def load_job(self):
        """Import this project's bin/job as a module with gh faked out."""
        path = self.factory / "bin" / "job"
        loader = importlib.machinery.SourceFileLoader(f"factory_job_{id(self)}", str(path))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        mod.NET_WAITS = (0, 0, 0)  # a failing network call in a test must not sleep

        def fake_gh(*args):
            self.gh_calls.append(args)
            return ""

        mod.gh = fake_gh
        mod.fetch_issue = lambda number: self.issue
        mod.fetch_rejections = lambda: self.rejections
        mod.operator = lambda: "operator"
        return mod

    def create_job(self, mod):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            mod.cmd_create(str(self.issue["number"]))
        return out.getvalue().strip()
