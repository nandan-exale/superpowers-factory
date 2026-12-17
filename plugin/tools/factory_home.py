"""Where a project's factory home is: ~/.superpowers-factory/<repo-basename>-<hash8>/ (FACTORY_HOME_ROOT
overrides the root). The key is the main checkout's real path, so linked worktrees share their clone's home
and two clones get two homes."""

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]


class NotARepo(Exception):
    pass


def root():
    return Path(os.environ.get("FACTORY_HOME_ROOT") or Path.home() / ".superpowers-factory")


def main_checkout(start):
    """The main checkout of the clone `start` is in (from a linked worktree too)."""
    res = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                         cwd=start, capture_output=True, text=True)
    if res.returncode != 0:
        raise NotARepo(f"{start} is not inside a git repository")
    common = Path(res.stdout.strip())
    if common.name == ".git":
        return common.parent.resolve()
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=start, capture_output=True, text=True)
    return Path(top.stdout.strip()).resolve()


def key(top):
    top = Path(top).resolve()
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", top.name).strip("-") or "repo"
    return f"{name}-{hashlib.sha256(str(top).encode()).hexdigest()[:8]}"


def path_for(start):
    return root() / key(main_checkout(start))


def find(start):
    """The installed home for `start`'s repo, or None."""
    home = path_for(start)
    return home if (home / "factory" / "bin" / "job").is_file() else None


def plugin_version():
    try:
        return json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())["version"]
    except (OSError, ValueError, KeyError):
        return "unknown"


def create(start):
    top = main_checkout(start)
    home = root() / key(top)
    home.mkdir(parents=True, exist_ok=True)
    (home / "repo.json").write_text(json.dumps({"repo": str(top), "installed_from": plugin_version()}, indent=2) + "\n")
    return home
