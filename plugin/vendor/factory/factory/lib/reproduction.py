"""Proves a bug job's reproduction test: it passes on the branch and fails on the code before the fix.

build.md's `## Reproduction` starts with the declaration: `Test:` paths, optional `Support:` paths and one
`Fails with:` text, or `No test: <reason>`. The project's factory/reproduce.sh runs the test files, once per
version of the code, each in its own throwaway worktree: build output left from the fixed code could make the
old code look fixed.
"""

import os
import re
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from typing import NamedTuple

LIMIT_SECONDS = 600  # per run
TAIL = 40
KEYS = ("Test", "Support", "Fails with", "No test")
LINE = re.compile(rf"({'|'.join(KEYS)}):(.*)")
FILE_MODES = ("100644", "100755")  # git's modes for regular files, not symlinks or submodules


class Invalid(Exception):
    """The builder's declaration can't be used; the message names the line or path to fix."""


class GitError(Exception):
    """git or the disk failed: the factory's problem, not the builder's."""


class Declaration(NamedTuple):
    tests: tuple = ()
    support: tuple = ()
    fails_with: str = ""
    no_test: str = ""


class Run(NamedTuple):
    title: str
    code: object  # the exit code, or None when the run was killed at LIMIT_SECONDS
    output: str


class Result(NamedTuple):
    passed: bool
    verdict: str
    runs: tuple = ()


def git(cwd, *args):
    res = subprocess.run(["git", "--literal-pathspecs", *args], cwd=cwd, capture_output=True, text=True)
    if res.returncode != 0:
        raise GitError(f"`git {' '.join(args)}` failed: {res.stderr.strip()}")
    return res.stdout


# ---- The declaration --------------------------------------------------------


def declared_lines(build_md):
    """[(key, value)] from the start of `## Reproduction`, up to the first line that isn't a declaration."""
    match = re.search(r"^## Reproduction[ \t]*\n(.*?)(?=^## |\Z)", build_md, re.M | re.S)
    found = []
    for line in match.group(1).splitlines() if match else ():
        entry = LINE.fullmatch(line.strip())
        if entry:
            found.append((entry.group(1), entry.group(2).strip()))
        elif line.strip():
            break
    return found


def parse(build_md):
    lines = declared_lines(build_md)
    if not lines:
        raise Invalid("build.md's `## Reproduction` must start with `Test:` and `Fails with:` lines, "
                      "or `No test: <reason>`")
    values = {key: tuple(value for k, value in lines if k == key) for key in KEYS}
    for key, value in lines:
        if not value:
            raise Invalid(f"`{key}:` in build.md's `## Reproduction` is empty")
    if values["No test"]:
        if len(lines) > 1:
            raise Invalid("`No test:` in build.md's `## Reproduction` must be the only declaration line")
        return Declaration(no_test=values["No test"][0])
    if not values["Test"]:
        raise Invalid("build.md's `## Reproduction` has no `Test:` line")
    if len(values["Fails with"]) != 1:
        raise Invalid(f"build.md's `## Reproduction` needs exactly one `Fails with:` line, "
                      f"not {len(values['Fails with'])}")
    return Declaration(values["Test"], values["Support"], values["Fails with"][0])


def check_path(worktree, base, commit, path):
    """Refuse anything but a regular file the branch added or modified. A leading `-` would reach
    reproduce.sh as an option."""
    plain = PurePosixPath(path)
    if plain.is_absolute() or ".." in plain.parts or str(plain) != path or path.startswith("-"):
        raise Invalid(f"`{path}` in build.md's `## Reproduction` isn't a plain path relative to the repo root")
    entry = git(worktree, "ls-tree", "-z", commit, "--", path)
    if entry.split(" ", 1)[0] not in FILE_MODES:
        raise Invalid(f"`{path}` in build.md's `## Reproduction` isn't a regular file committed on the branch")
    if not git(worktree, "diff", "--name-only", "--no-renames", base, commit, "--", path):
        raise Invalid(f"`{path}` in build.md's `## Reproduction` isn't added or modified by the branch")


# ---- The two runs -----------------------------------------------------------


def remove_checkout(repo, path):
    """Delete a throwaway worktree, whole or half-made; nothing to do when there is none."""
    try:
        if path.exists():
            shutil.rmtree(path)
    except OSError as exc:
        raise GitError(f"can't remove {path}: {exc}")
    if f"worktree {path}" in git(repo, "worktree", "list", "--porcelain").splitlines():
        git(repo, "worktree", "remove", "--force", str(path))


def kill_group(proc):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):  # nothing left; macOS says EPERM for one already exiting
        pass


def run_script(script, tests, cwd, env):
    """(exit code or None on timeout, output). Output goes to a file: a process the test left behind would
    hold a pipe open past the limit. Whatever the script started is killed before its checkout is removed."""
    with tempfile.TemporaryFile() as out:
        proc = subprocess.Popen(["bash", str(script), *tests], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            code = proc.wait(timeout=LIMIT_SECONDS)
        except subprocess.TimeoutExpired:
            code = None
        finally:
            kill_group(proc)
            proc.wait()
        out.seek(0)
        return code, out.read().decode("utf-8", "replace")


def run_at(repo, path, commit, declared, script, env, files_from=None):
    """reproduce.sh on `commit` in a throwaway worktree at `path`, with the declared files taken from
    `files_from` when given."""
    remove_checkout(repo, path)
    try:
        git(repo, "worktree", "add", "-q", "--detach", str(path), commit)
        if files_from:
            git(path, "checkout", "-q", files_from, "--", *declared.tests, *declared.support)
        return run_script(script, declared.tests, path, env)
    finally:
        remove_checkout(repo, path)


def timed_out(title):
    return Result(False, f"the {title} timed out after {LIMIT_SECONDS // 60} minutes")


def prove(worktree, commit, base_ref, build_md, checkouts, script, env):
    """The Result for the job whose branch is at `commit` in `worktree`. `checkouts` is the path prefix of the
    two throwaway worktrees. Raises GitError when the check itself couldn't run."""
    base = git(worktree, "merge-base", base_ref, commit).strip()
    try:
        declared = parse(build_md)
        for path in (*declared.tests, *declared.support):
            check_path(worktree, base, commit, path)
    except Invalid as exc:
        return Result(False, str(exc))
    if declared.no_test:
        return Result(True, f"not proven: {declared.no_test}")

    checkouts = Path(checkouts).resolve()
    head_path, base_path = (checkouts.with_name(f"{checkouts.name}.repro-{side}") for side in ("head", "base"))

    code, output = run_at(worktree, head_path, commit, declared, script, env)
    runs = (Run("Branch run", code, output),)
    if code is None:
        return timed_out("branch run")._replace(runs=runs)
    if code != 0:
        return Result(False, "the test doesn't pass in a fresh checkout of the branch", runs)

    code, output = run_at(worktree, base_path, base, declared, script, env, files_from=commit)
    runs += (Run("Base run", code, output),)
    if code is None:
        return timed_out("base run")._replace(runs=runs)
    if code == 0:
        return Result(False, "the test doesn't catch the bug: it passes on the code before the fix", runs)
    if declared.fails_with not in output:
        return Result(False, "on the code before the fix the test failed for another reason: its output "
                             f"doesn't contain `{declared.fails_with}`", runs)
    return Result(True, "proven", runs)


# ---- What the gate writes ---------------------------------------------------


def run_text(run, tail=None):
    how = "killed at the time limit" if run.code is None else f"exit {run.code}"
    lines = run.output.rstrip().splitlines()
    return f"{run.title}: {how}", "\n".join(lines[-tail:] if tail else lines)


def section_md(result):
    """The body of checks.md's `## Reproduction`: the verdict on the first line, then each run's tail."""
    parts = [result.verdict if result.passed else f"FAILED: {result.verdict}"]
    for run in result.runs:
        head, text = run_text(run, TAIL)
        parts.append(f"{head}. Last {TAIL} lines of reproduction.log's part:\n\n```\n{text}\n```")
    return "\n\n".join(parts)


def log_text(result):
    return "\n".join("== {} ==\n{}\n".format(*run_text(run)) for run in result.runs)
