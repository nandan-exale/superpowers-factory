"""The hash of factory-state's code that the Actions workflow pins.

factory-state has no review or branch protection, so the workflow (on the protected default branch) carries
code_hash of the code `runner workflow` published, and its bootstrap step (VERIFY_SCRIPT) refuses to run a
branch whose code hashes differently. jobs/ is state, written by every tick, and isn't hashed.

The hash: one line `<sha256 hex of content>  <path>\\n` per file (sha256sum's format), paths as UTF-8 bytes
relative to factory/, sorted bytewise, newline and NUL refused; the SHA-256 hex of those lines joined.
"""

import hashlib
import re
from pathlib import Path

MAX_BYTES = 1_000_000  # factory-state holds no file bigger than this
JOBS_PREFIX = "jobs/"
PIN_VAR = "FACTORY_CODE_SHA256"
_PIN = re.compile(rf"^\s*{PIN_VAR}:\s*([0-9a-f]{{64}})\s*$", re.MULTILINE)


def code_hash(files: dict) -> str:
    """The pinned hash of {path: bytes}; paths under jobs/ are left out."""
    lines = []
    for path, data in files.items():
        if path.startswith(JOBS_PREFIX):
            continue
        raw = path.encode("utf-8", "surrogateescape")
        if b"\n" in raw or b"\0" in raw:
            raise ValueError(f"path with a newline or NUL can't be hashed: {path!r}")
        lines.append((raw, hashlib.sha256(data).hexdigest().encode()))
    digest = hashlib.sha256()
    for raw, content in sorted(lines):
        digest.update(content + b"  " + raw + b"\n")
    return digest.hexdigest()


def code_tree(factory: Path) -> dict:
    """{path: bytes} that publishing writes from a home's factory/: everything but jobs/, __pycache__, lock
    files, symlinks and files over MAX_BYTES."""
    tree = {}
    for p in sorted(factory.rglob("*")):
        rel = p.relative_to(factory)
        if (not p.is_file() or p.is_symlink() or p.name.endswith(".lock") or "__pycache__" in rel.parts
                or rel.parts[0] == "jobs"):
            continue
        data = p.read_bytes()
        if len(data) <= MAX_BYTES:
            tree[rel.as_posix()] = data
    return tree


def pinned_hash(workflow_text: str):
    """The hash a factory-runner.yml pins, or None."""
    match = _PIN.search(workflow_text)
    return match.group(1) if match else None


# The workflow's bootstrap step runs this as `python3 -I -c '<script>' <ref> <dest>` from the checkout of the
# default branch, before anything from factory-state runs. It reads blobs straight from git (no archive, so
# no attributes or filters), refuses anything outside jobs/ that isn't a regular file, hashes as code_hash
# does, and writes the files into dest only when the hash is the pinned one. No single quotes: the shell
# quotes it with them.
VERIFY_SCRIPT = r"""
import hashlib, os, subprocess, sys
ref, dest, want = sys.argv[1], sys.argv[2], os.environ["FACTORY_CODE_SHA256"]

def git(*args):
    return subprocess.run(["git", *args], check=True, stdout=subprocess.PIPE).stdout

def refuse(message):
    print("::error::" + message)
    sys.exit(1)

files = {}
for entry in git("ls-tree", "-r", "-z", "--full-tree", ref).split(b"\0"):
    if not entry:
        continue
    meta, path = entry.split(b"\t", 1)
    mode, kind, oid = meta.split()
    if path.startswith(b"jobs/"):
        continue
    if (kind != b"blob" or mode not in (b"100644", b"100755") or b"\n" in path or path.startswith(b"/")
            or any(part in (b"", b".", b"..") for part in path.split(b"/"))):
        refuse("factory-state holds %r, which is not a regular file; refusing to run it" % path)
    files[path] = git("cat-file", "blob", oid.decode())
digest = hashlib.sha256()
for path in sorted(files):
    digest.update(hashlib.sha256(files[path]).hexdigest().encode() + b"  " + path + b"\n")
if digest.hexdigest() != want:
    refuse(
        "factory-state code does not match the hash this workflow pins (FACTORY_CODE_SHA256). If you changed "
        "the factory, run <factory home>/factory/bin/runner workflow --cli-version X.Y.Z and merge the new "
        "workflow through a pull request. Otherwise someone pushed code to factory-state: check its history.")
for path, data in files.items():
    target = os.path.join(dest, os.fsdecode(path))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
"""
