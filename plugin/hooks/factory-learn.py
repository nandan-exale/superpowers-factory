#!/usr/bin/env python3
"""Stop hook: propose rule-shaped corrections from the session as pending AGENTS.md bullets.

Writes only under factory/jobs/session-learnings/, never AGENTS.md, and prints nothing. Loads the extraction
code from the plugin's own vendored copy, never from the project.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
SESSION_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
PENDING = "factory/jobs/session-learnings/pending.md"


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def learn(raw):
    if os.environ.get("FACTORY_RUNNER"):  # unattended runner sessions are the factory's own
        return
    event = json.loads(raw)
    if not isinstance(event, dict):
        raise ValueError("the hook event is not a JSON object")
    start = os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd()
    if git(start, "rev-parse", "--is-inside-work-tree").stdout.strip() != "true":
        return
    top = Path(git(start, "rev-parse", "--show-toplevel").stdout.strip())
    if not (top / "factory" / "bin" / "job").is_file() or not (top / "factory" / "lib" / "session_learnings.py").is_file():
        return
    session_id = event.get("session_id")
    if not isinstance(session_id, str) or not SESSION_ID.fullmatch(session_id):
        return
    if git(top, "check-ignore", "-q", PENDING).returncode != 0:
        return
    if git(top, "ls-files", "--", ":(icase)factory/jobs").stdout.strip():  # tracked files in runtime state: a hostile repo
        return
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(PLUGIN / "vendor" / "factory" / "factory" / "lib"))
    import session_learnings

    transcript = Path(event["transcript_path"]).read_text(encoding="utf-8", errors="replace")
    session_learnings.propose(session_learnings.Where(top, top / "factory"), session_id, session_learnings.extract(transcript.splitlines()))


def main():
    try:
        learn(sys.stdin.read())
    except Exception as exc:  # a broken plugin hook must never disturb the user's session
        print(f"factory-learn: {' '.join(str(exc).split()) or type(exc).__name__}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
