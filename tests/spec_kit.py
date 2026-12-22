"""The sample Spec Kit feature in tests/fixtures/spec-kit, committed to a throwaway project."""

import shutil
from pathlib import Path

from factory_project import git

FEATURE = "specs/001-csv-export"
SPEC, TASKS = f"{FEATURE}/spec.md", f"{FEATURE}/tasks.md"
SOURCE = Path(__file__).resolve().parent / "fixtures" / "spec-kit" / FEATURE
TASKS_TEXT = (SOURCE / "tasks.md").read_text()


def push(repo, message="change"):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    git(repo, "push", "-q", "origin", "HEAD")
    return git(repo, "rev-parse", "HEAD")


def add_feature(repo):
    """Commit and push the feature; the commit's sha."""
    shutil.copytree(SOURCE, repo / FEATURE)
    return push(repo, "add the CSV export feature")
