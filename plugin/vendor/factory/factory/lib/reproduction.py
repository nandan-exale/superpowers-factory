"""Proves a bug job's reproduction test: it passes on the branch and fails on the code before the fix.

build.md's `## Reproduction` starts with the declaration: `Test:` paths, optional `Support:` paths and one
`Fails with:` text, or `No test: <reason>`. The project's factory/reproduce.sh runs the test files, once per
version of the code, each in its own throwaway worktree: build output left from the fixed code could make the
old code look fixed.
"""

import re
from typing import NamedTuple

KEYS = ("Test", "Support", "Fails with", "No test")
LINE = re.compile(rf"({'|'.join(KEYS)}):(.*)")


class Invalid(Exception):
    """The builder's declaration can't be used; the message names the line or path to fix."""


class Declaration(NamedTuple):
    tests: tuple = ()
    support: tuple = ()
    fails_with: str = ""
    no_test: str = ""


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
