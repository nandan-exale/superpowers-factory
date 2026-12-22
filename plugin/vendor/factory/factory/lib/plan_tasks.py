"""The tasks in an approved plan, and the design documents beside it. Pure: callers read the files.

Two task formats:
  headings   `### Task 3: …`, as superpowers:writing-plans writes them
  checklist  `- [ ] T012 …` under `## Phase …` sections, as Spec Kit writes them in tasks.md
A plan with any task heading is a headings plan. Anything else has no tasks the factory can count.
"""

import re
from typing import NamedTuple

HEADING = re.compile(r"^### Task \d+", re.M)
CHECKBOX = re.compile(r"^- \[([ xX])\] T(\d+)\b", re.M)
SECTION = re.compile(r"^## .*", re.M)
PHASE = re.compile(r"## Phase\b")
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")

MAX_DESIGN_FILES = 50
MAX_DESIGN_BYTES = 2_000_000


class Phase(NamedTuple):
    title: str
    start: int  # offsets in the plan's text
    end: int
    first: int  # its tasks' numbers; None for a phase without tasks
    last: int

    @property
    def span(self):
        return f"T{self.first:03d}-T{self.last:03d}"


class Tasks(NamedTuple):
    kind: str  # "headings", "checklist" or "none"
    count: int
    total: int  # the last task's number, the T in `Tasks: N-M of T.`
    ticked: int = 0
    phases: tuple = ()
    problem: str = None  # why a checklist plan can't be split


class DesignFile(NamedTuple):
    mode: str
    size: int
    sha: str
    path: str


def without_fences(text):
    """`text` with fenced code blanked out, every offset unchanged."""
    out, fence = [], None
    for line in text.splitlines(keepends=True):
        mark = FENCE.match(line)
        if fence is None and mark:
            fence = mark.group(1)
        elif fence is None:
            out.append(line)
            continue
        elif mark and mark.group(1).startswith(fence) and not line[mark.end():].strip():
            fence = None
        out.append(re.sub(r"[^\r\n]", " ", line))
    return "".join(out)


def read(text):
    headings = len(HEADING.findall(text))
    if headings:
        return Tasks("headings", headings, headings)
    visible = without_fences(text)
    boxes = [(m.start(), int(m.group(2)), m.group(1) != " ") for m in CHECKBOX.finditer(visible)]
    if not boxes:
        return Tasks("none", 0, 0)
    numbers = [n for _, n, _ in boxes]
    phases = read_phases(visible, boxes)
    return Tasks("checklist", len(boxes), max(numbers), sum(done for *_, done in boxes), phases,
                 split_problem(boxes, phases))


def read_phases(visible, boxes):
    sections = list(SECTION.finditer(visible))
    ends = [m.start() for m in sections[1:]] + [len(visible)]
    phases = []
    for m, end in zip(sections, ends):
        if PHASE.match(m.group()):
            own = [n for at, n, _ in boxes if m.start() <= at < end]
            phases.append(Phase(m.group()[3:].strip(), m.start(), end, *((own[0], own[-1]) if own else (None, None))))
    return tuple(phases)


def split_problem(boxes, phases):
    for (_, before, _), (_, after, _) in zip(boxes, boxes[1:]):
        if after <= before:
            return f"T{after:03d} comes after T{before:03d}; task numbers must increase"
    for at, n, _ in boxes:
        if not any(p.start <= at < p.end for p in phases):
            return f"T{n:03d} isn't in a `## Phase` section"
    return None


def range_problem(tasks, first, last):
    """Why tasks `first`-`last` can't be one part, or None."""
    if last > tasks.total:
        return f"tasks {first}-{last} is past the plan's {tasks.total} tasks"
    if tasks.kind != "checklist":
        return None
    if tasks.problem:
        return f"this plan can't be split: {tasks.problem}"
    phases = [p for p in tasks.phases if p.first is not None]
    if first not in {p.first for p in phases} or last not in {p.last for p in phases}:
        return f"tasks {first}-{last} cuts a phase; the phases are {', '.join(p.span for p in phases)}"
    return None


def cut_headings(text, first, last):
    """(everything before the first task, tasks `first` to `last`)."""
    starts = [m.start() for m in HEADING.finditer(text)]
    ends = starts[1:] + [len(text)]
    return text[:starts[0]], "".join(text[starts[i]:ends[i]] for i in range(first - 1, last))


def cut_checklist(text, first, last):
    """The plan without the phases outside `first`-`last`; its other sections stay."""
    kept, at = [], 0
    for p in read(text).phases:
        kept.append(text[at:p.start])
        if p.first is not None and first <= p.first and p.last <= last:
            kept.append(text[p.start:p.end])
        at = p.end
    return "".join(kept) + text[at:]


def design_files(listing):
    """The files in `git ls-tree -r -l -z <commit> -- <folder>/`."""
    files = []
    for row in filter(None, listing.split("\0")):
        meta, path = row.split("\t", 1)
        mode, _, sha, size = meta.split()
        files.append(DesignFile(mode, 0 if size == "-" else int(size), sha, path))
    return files


def design_problem(folder, files):
    """Why `folder` can't be a job's design documents, or None."""
    if not files:
        return f"{folder} has no committed files"
    special = [f.path for f in files if f.mode not in ("100644", "100755")]
    if special:
        return f"{special[0]} is a symlink or submodule"
    if len(files) > MAX_DESIGN_FILES:
        return f"{folder} has {len(files)} files, over the limit of {MAX_DESIGN_FILES}"
    size = sum(f.size for f in files)
    if size > MAX_DESIGN_BYTES:
        return f"{folder} holds {size / 1e6:.1f} MB, over the limit of {MAX_DESIGN_BYTES / 1e6:g} MB"
    return None
