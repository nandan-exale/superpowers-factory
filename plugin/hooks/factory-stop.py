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
    # No git, or a project folder that's gone: not ours to report on; a hook never prints a traceback.
    try:
        start = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
        home = factory_home.find(start)
        if home is None:
            return 0
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=start,
                             capture_output=True, text=True).stdout.strip()
        if not top:
            return 0
        res = subprocess.run([sys.executable, str(home / "factory" / "bin" / "stop-hook"), "--repo", top],
                             input=event, capture_output=True, text=True)
    except (factory_home.NotARepo, OSError):
        return 0
    sys.stdout.write(res.stdout)
    sys.stderr.write(res.stderr)
    return res.returncode


if __name__ == "__main__":
    sys.exit(main())
