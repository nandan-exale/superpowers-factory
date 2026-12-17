#!/usr/bin/env python3
"""SessionStart hook: tell Claude whether to offer the factory, an update, or the factory handoff.

Prints one hook JSON object with additionalContext, or nothing. Never writes files.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "tools"))

STATE = PLUGIN / "tools" / "factory-state"
INSTALL = (
    "superpowers-factory: this GitHub project doesn't have the software factory installed. "
    "Once, early in this session and only if you haven't asked already, ask the user whether to run "
    "/factory-install (it sets up an unattended build pipeline for GitHub issues). If they decline, run "
    f'"{STATE}" decline so you stop asking in this clone.'
)
UPDATE = (
    "superpowers-factory: the software factory installed in this project is older than the plugin. "
    "Once in this session, offer to run /factory-update (it shows every change and never commits)."
)
MOVE = ("superpowers-factory: this project has the software factory inside the repo (factory/). The plugin "
        "now keeps it in a factory home outside the repo. Once in this session, offer to run /factory-update, "
        "which moves it (it shows every change and never commits).")
BOTH = ("superpowers-factory: this project has a factory home and also an old copy of the factory inside the "
        "repo (factory/). The factory uses its home and ignores the in-repo copy. Once in this session, tell the "
        "user and offer to run /factory-update: it shows the jobs each copy holds and lets them choose which copy "
        "to keep (it never deletes a job and never commits).")
HANDOFF = (
    "superpowers-factory: this project has the software factory. When superpowers:writing-plans "
    "offers its execution choice, add a third option: \"3. Factory — file this plan as a "
    "factory:planned issue and let the factory build it unattended (/factory-handoff)\". If the user "
    "picks it, invoke the factory-handoff skill. The factory home's bin/doctor checks the install "
    "(`factory-home` prints the home); "
    "/factory-uninstall removes it."
)


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def github_host(url):
    """Host of a git remote URL (https, ssh:// or scp-style), lowercased; None for a local path."""
    if "://" in url:
        return urlparse(url).hostname
    if ":" in url:
        return url.split(":", 1)[0].rsplit("@", 1)[-1].lower()
    return None


def context(start):
    from factory_files import MANIFEST, vendor_hash

    if git(start, "rev-parse", "--is-inside-work-tree").stdout.strip() != "true":
        return None
    top = Path(git(start, "rev-parse", "--show-toplevel").stdout.strip())
    if github_host(git(top, "remote", "get-url", "origin").stdout.strip()) != "github.com":
        return None
    import factory_home

    home = factory_home.find(top)
    legacy = (top / "factory" / "bin" / "job").is_file()
    if home is None and not legacy:
        common = top / git(top, "rev-parse", "--git-common-dir").stdout.strip()
        return None if (common / "factory-declined").exists() else INSTALL
    if home is None:
        return f"{MOVE}\n\n{HANDOFF}"
    try:
        installed = json.loads((home / MANIFEST).read_text(encoding="utf-8")).get("vendor_hash")
    except (OSError, ValueError, AttributeError):
        installed = None
    notices = [BOTH] if legacy else []
    if installed != vendor_hash():
        notices.append(UPDATE)
    return "\n\n".join([*notices, HANDOFF])


def main():
    sys.stdin.read()
    if os.environ.get("FACTORY_RUNNER"):  # unattended runner sessions never get offers
        return 0
    try:
        text = context(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    except Exception:  # a broken plugin hook must never disturb the user's session
        return 0
    if text:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                                 "additionalContext": text}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
