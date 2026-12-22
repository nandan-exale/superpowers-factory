"""Fakes for tests that run `job merge` without a real worktree: git, and a merge gate that passes."""

import types

HEAD = "a" * 40


def fake_git(calls=None):
    """A `job.git` that succeeds at everything, answers `rev-parse HEAD` with HEAD and records into `calls`."""
    def git(job, *args, check=True):
        if calls is not None:
            calls.append(args)
        out = f"{HEAD}\n" if args == ("rev-parse", "HEAD") else ""
        return types.SimpleNamespace(returncode=0, stdout=out, stderr="")
    return git


def passing_gate(job_folder, commit=HEAD):
    """A stand-in for the `subprocess` module in bin/job: `gate <job> --merge` passes, having checked `commit`."""
    def run(argv, **kwargs):
        newest = max(job_folder.glob("round-*"), key=lambda p: int(p.name.removeprefix("round-")))
        (newest / "merge-checks.md").write_text(f"GATE: PASS\nCOMMIT: {commit}\n")
        return types.SimpleNamespace(returncode=0, stdout="", stderr="")
    return types.SimpleNamespace(run=run)
