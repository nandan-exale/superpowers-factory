"""Where an install's repo and worktrees are. `home` is the folder holding factory/ (Path(__file__).parents[2]
in every script). A HOME install has home/repo.json and keeps worktrees in home/worktrees. A legacy install
lives in the repo itself: no repo.json, home is the repo, worktrees are in .worktrees."""

import json
from pathlib import Path

REPO_FILE = "repo.json"


def is_home(home):
    return (Path(home) / REPO_FILE).is_file()


def repo_of(home):
    """The repo this install builds; SystemExit with what to do when it can't be found."""
    home = Path(home)
    if not is_home(home):
        if (home / ".git").exists():
            return home
        raise SystemExit(f"factory: no {home / REPO_FILE}; run /factory-install in the project")
    try:
        repo = Path(json.loads((home / REPO_FILE).read_text(encoding="utf-8"))["repo"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f"factory: {home / REPO_FILE} is unreadable ({exc}); run /factory-install in the project")
    if not (repo / ".git").exists():
        raise SystemExit(f"factory: repo moved or deleted: {repo}; run /factory-install in its new location")
    return repo


def command(home, args):
    """A factory command as a user on this machine runs it, e.g. command(HOME, "bin/job resume"): absolute in a
    HOME install (the repo has no factory/), relative to the repo in a legacy one."""
    return f"{Path(home) / 'factory'}/{args}" if is_home(home) else f"factory/{args}"


def shared_command(home, args):
    """The same, for text others read (issue and PR comments): a path on this machine would mean nothing to
    them, so a HOME install names the command relative to the factory home."""
    return f"`factory/{args}` in the factory home" if is_home(home) else f"`factory/{args}`"


def worktrees_of(home):
    home = Path(home)
    return home / "worktrees" if is_home(home) else home / ".worktrees"
