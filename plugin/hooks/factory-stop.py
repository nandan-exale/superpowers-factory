#!/usr/bin/env python3
"""Claude Code Stop hook: in a project with a factory home, run that home's bin/stop-hook on this
session's tree. Does nothing elsewhere. The home's hook decides whether to block the stop; its exit code
and output pass straight through."""

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import factory_home  # noqa: E402


def main():
    event = sys.stdin.read()
    if os.environ.get("FACTORY_RUNNER"):  # unattended runner sessions run the gate instead
        return 0
    start = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    try:
        home = factory_home.find(start)
    except factory_home.NotARepo:
        return 0
    if home is None:
        return 0
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=start,
                         capture_output=True, text=True).stdout.strip()
    if not top:
        return 0
    res = subprocess.run([sys.executable, str(home / "factory" / "bin" / "stop-hook"), "--repo", top],
                         input=event, capture_output=True, text=True)
    sys.stdout.write(res.stdout)
    sys.stderr.write(res.stderr)
    return res.returncode


if __name__ == "__main__":
    sys.exit(main())
