"""Where a project's factory home is: ~/.superpowers-factory/<repo-basename>-<hash8>/ (FACTORY_HOME_ROOT
overrides the root). The key is the main checkout's real path, so linked worktrees share their clone's home
and two clones get two homes.

A clone whose git dir is separate (`git init --separate-git-dir`, submodules) is found from its main
checkout, but a linked worktree of it keys on its own top level: git keeps no record of where such a
clone's main checkout is (`git worktree list` names the git dir itself)."""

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
    # Absolute, so a relative FACTORY_HOME_ROOT means the same folder from every cwd a script runs in.
    return Path(os.environ.get("FACTORY_HOME_ROOT") or Path.home() / ".superpowers-factory").expanduser().resolve()


def common_dir(start):
    """The absolute git common dir for `start`. git before 2.31 has no --path-format: it either refuses the
    flag or prints it back, and then the relative answer is resolved against `start`."""
    res = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                         cwd=start, capture_output=True, text=True)
    lines = res.stdout.splitlines()
    if res.returncode == 0 and len(lines) == 1 and Path(lines[0]).is_absolute():
        return Path(lines[0])
    res = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=start, capture_output=True, text=True)
    if res.returncode != 0:
        raise NotARepo(f"{start} is not inside a git repository")
    return Path(start).resolve() / res.stdout.strip()


def main_checkout(start):
    """The main checkout of the clone `start` is in (from a linked worktree too)."""
    common = common_dir(start)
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
