"""Rule-shaped user corrections from a session transcript, kept as pending AGENTS.md bullets.

The plugin's Stop hook proposes bullets with `propose`; `job learnings` lists, accepts and rejects them.
Nothing here calls a model or the network. State lives in the install's factory/jobs/session-learnings/.
"""

import fcntl
import json
import os
import re
import tempfile
from collections import namedtuple
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from secretscan import SECRET_RULES

SESSION_CAP = 3
MIN_WORDS = 3
MAX_BULLET_CHARS = 200
MAX_MESSAGE_CHARS = 2000
SECTION = "## Learned from sessions"
AGENT_FILES = ("AGENTS.md", "CLAUDE.md")

PREFACE = re.compile(r"^(?:(?:no|nope|actually|wrong|remember|note|please|ok|okay)(?:[,:!.]+\s*|\s+|$))+", re.I)
RULE = re.compile(r"(?:always|never|don't|do not|avoid|stop)\b", re.I)
CONVENTION = re.compile(r"(?:(?:here|in this (?:repo|project)),\s+)?we\s+(always|never|don't|do not)\s+(.+)", re.I | re.S)
CHATTER = re.compile(r"(?:never mind|don't worry|don't bother|stop here|stop there)\b", re.I)
TEMPORARY = re.compile(r"\b(?:for now|this time|right now|yet)\b", re.I)
LIST_MARKER = re.compile(r"^\s*(?:[-*]|\d+\.)\s+")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
ENTRY = re.compile(r"^- (?P<bullet>.+) \(session (?P<session>[A-Za-z0-9_-]+), (?P<date>\d{4}-\d{2}-\d{2})\)$")
PENDING_HEADER = ("# Pending learnings\n\n"
                  "Proposals from your sessions, reviewed with `/factory`. "
                  "They reach the agent file only when you accept them.\n\n")

Entry = namedtuple("Entry", "bullet session date")
# repo: where AGENTS.md is; factory: the install's factory/ folder, which holds jobs/session-learnings.
Where = namedtuple("Where", "repo factory")


class LearningsError(Exception):
    pass


def key(text):
    """What dedupe compares: lowercase, single spaces, no list marker or trailing .!"""
    text = " ".join(text.lower().split())
    if text.startswith("- "):
        text = text[2:]
    return text.rstrip(".!")


def user_texts(lines):
    """The text of each message the user typed, skipping tool results, meta, subagents and pasted output."""
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict) or entry.get("type") != "user":
            continue
        if any(entry.get(flag) for flag in ("isMeta", "isSidechain", "isCompactSummary", "isVisibleInTranscriptOnly")):
            continue
        message = entry.get("message")
        if not isinstance(message, dict) or message.get("role") != "user":
            continue
        content = message.get("content")
        if isinstance(content, list):
            content = "\n".join(b["text"] for b in content
                                if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str))
        if not isinstance(content, str):
            continue
        text = content.strip()
        if text and not text.startswith("<") and len(text) <= MAX_MESSAGE_CHARS:
            yield text


def sentences(text):
    fenced = False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            fenced = not fenced
            continue
        if fenced:
            continue
        line = LIST_MARKER.sub("", line.replace("’", "'").replace("‘", "'"))
        yield from (s.strip() for s in SENTENCE_END.split(line))


def candidate(sentence):
    """The bullet a sentence proposes, or None."""
    if not sentence or sentence.endswith("?") or any(rule.search(sentence) for _, rule in SECRET_RULES):
        return None
    body = PREFACE.sub("", sentence)
    convention = CONVENTION.fullmatch(body)
    if convention:
        lead = convention.group(1).lower()
        body = {"always": "Always ", "never": "Never "}.get(lead, "Don't ") + convention.group(2)
    elif not RULE.match(body):
        return None
    body = " ".join(body.split())
    if CHATTER.match(body) or TEMPORARY.search(body) or len(body.split()) < MIN_WORDS:
        return None
    bullet = body[0].upper() + body[1:]
    bullet = bullet.rstrip(".!") + "."
    return bullet if len(bullet) <= MAX_BULLET_CHARS else None


def extract(lines):
    """The bullets a transcript (its JSONL lines) proposes, in order, without duplicates and without the cap."""
    found = {}
    for text in user_texts(lines):
        for sentence in sentences(text):
            bullet = candidate(sentence)
            if bullet:
                found.setdefault(key(bullet), bullet)
    return list(found.values())


def agent_file(top):
    """AGENTS.md, else CLAUDE.md, else AGENTS.md (created on the first accept)."""
    top = Path(top)
    for name in AGENT_FILES:
        if (top / name).exists():
            return top / name
    return top / AGENT_FILES[0]


def state_dir(where):
    """The folder holding the state files. A symlink on the way to it or inside it is refused: writes would
    land somewhere else."""
    factory = Path(where.factory)
    folder = factory / "jobs" / "session-learnings"
    for path in (factory, factory / "jobs", folder, *folder.rglob("*")):
        if path.is_symlink():
            raise LearningsError(f"{path} is a symlink; refusing to read or write session learnings through it")
    return folder


@contextmanager
def locked(where):
    folder = state_dir(where)
    folder.mkdir(parents=True, exist_ok=True)
    fd = os.open(folder / ".lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def write_atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")  # never opens an existing path
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def read_lines(path):
    return path.read_text(encoding="utf-8").splitlines() if path.is_file() else []


def read_pending(where):
    entries = []
    for line in read_lines(state_dir(where) / "pending.md"):
        m = ENTRY.match(line)
        if m:
            entries.append(Entry(m["bullet"], m["session"], m["date"]))
    return entries


def render(entry):
    return f"{entry.bullet} (session {entry.session}, {entry.date})"


def write_pending(where, entries):
    text = PENDING_HEADER + "".join(f"- {render(e)}\n" for e in entries)
    write_atomic(state_dir(where) / "pending.md", text)


def session_keys(where, session_id):
    path = state_dir(where) / "sessions" / f"{session_id}.json"
    return json.loads(path.read_text(encoding="utf-8"))["keys"] if path.exists() else []


def fresh(where, session_id, bullets):
    """The bullets to propose now: not seen in this session, pending, rejected or in the agent file,
    and only as many as the session's cap still allows."""
    proposed = session_keys(where, session_id)
    seen = set(proposed)
    seen.update(key(e.bullet) for e in read_pending(where))
    seen.update(key(line) for line in read_lines(state_dir(where) / "rejected.md"))
    seen.update(key(line) for line in read_lines(agent_file(where.repo)))
    chosen = []
    for bullet in bullets:
        if bullet and key(bullet) not in seen and len(proposed) + len(chosen) < SESSION_CAP:
            seen.add(key(bullet))
            chosen.append(bullet)
    return chosen


def propose(where, session_id, bullets):
    """Append the new bullets to pending.md; returns them. Writes nothing when there are none."""
    if not fresh(where, session_id, bullets):
        return []
    with locked(where):
        chosen = fresh(where, session_id, bullets)
        if chosen:
            date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            write_pending(where, read_pending(where) + [Entry(b, session_id, date) for b in chosen])
            keys = session_keys(where, session_id) + [key(b) for b in chosen]
            write_atomic(state_dir(where) / "sessions" / f"{session_id}.json", json.dumps({"keys": keys}) + "\n")
        return chosen


def listing(where):
    return [f"{n}. {render(e)}" for n, e in enumerate(read_pending(where), 1)]


def pick(entries, numbers):
    """The entries a command names, or LearningsError when a number is out of range or repeated."""
    for n in numbers:
        if not 1 <= n <= len(entries):
            raise LearningsError(f"no pending learning {n} (there are {len(entries)})")
    if len(set(numbers)) != len(numbers):
        raise LearningsError("a number is repeated")
    return [entries[n - 1] for n in numbers]


def add_bullets(text, bullets):
    """text with the bullets at the end of the SECTION, which is created at the end of the file if missing."""
    lines = [f"- {b}" for b in bullets]
    existing = text.splitlines()
    if SECTION not in (line.rstrip() for line in existing):
        head = text if not text or text.endswith("\n") else text + "\n"
        return head + ("\n" if head else "") + "\n".join([SECTION, "", *lines]) + "\n"
    start = [line.rstrip() for line in existing].index(SECTION)
    end = next((i for i in range(start + 1, len(existing)) if existing[i].startswith("## ")), len(existing))
    pos = end
    while pos > start + 1 and not existing[pos - 1].strip():
        pos -= 1
    if pos == start + 1:
        lines.insert(0, "")
    return "\n".join(existing[:pos] + lines + existing[pos:]) + "\n"


def accept(where, numbers):
    """Append the named pending bullets to the agent file and drop them from pending; returns the bullets."""
    with locked(where):
        entries = read_pending(where)
        chosen = pick(entries, numbers)
        path = agent_file(where.repo)
        if path.exists() and not path.is_file():
            raise LearningsError(f"{path.name} is not a regular file")
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        seen = {key(line) for line in text.splitlines()}
        new = []
        for entry in chosen:
            if key(entry.bullet) not in seen:
                seen.add(key(entry.bullet))
                new.append(entry.bullet)
        if new:
            path.write_text(add_bullets(text, new), encoding="utf-8")
        write_pending(where, [e for e in entries if e not in chosen])
        return [e.bullet for e in chosen]


def reject(where, numbers):
    """Move the named pending bullets to rejected.md; returns the bullets. The agent file is never opened."""
    with locked(where):
        entries = read_pending(where)
        chosen = pick(entries, numbers)
        path = state_dir(where) / "rejected.md"
        write_atomic(path, "".join(f"{line}\n" for line in read_lines(path))
                     + "".join(f"- {e.bullet}\n" for e in chosen))
        write_pending(where, [e for e in entries if e not in chosen])
        return [e.bullet for e in chosen]
