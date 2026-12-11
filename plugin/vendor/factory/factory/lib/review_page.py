"""The offline review page for an escalated job: the branch diff grouped by importance, with each
reviewer finding linked to its hunk.

Pure: no file, git or network I/O. bin/job gathers the diff, reason and findings and passes them in.
The page has no script, no external resource and a restrictive CSP, and every string is escaped."""

import fnmatch
import html
import posixpath
import re

GROUPS = ("Behaviour change", "Tests", "Config", "Mechanical")

TEST_DIRS = {"test", "tests", "__tests__", "spec"}
TEST_NAMES = ("test_*", "*_test.*", "*.test.*", "*.spec.*")
MECHANICAL_EXTS = {".md", ".rst", ".txt", ".lock"}
MECHANICAL_PREFIXES = ("license", "changelog", "notice")
MECHANICAL_NAMES = {"package-lock.json", "pnpm-lock.yaml", "yarn.lock", "poetry.lock", "cargo.lock",
                    "go.sum", "known-hashes.json"}
CONFIG_EXTS = {".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf"}

HUNK_HEADER = re.compile(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
LOCATION = re.compile(r"(.+?):(\d+)(?:-\d+|:\d+)?")
CSP = "default-src 'none'; style-src 'unsafe-inline'"


def esc(value):
    return html.escape(str(value), quote=True)


def group_of(path):
    """The group a file belongs to; the first matching rule wins."""
    *dirs, base = path.lower().split("/")
    ext = posixpath.splitext(base)[1]
    if TEST_DIRS & set(dirs) or any(fnmatch.fnmatchcase(base, p) for p in TEST_NAMES):
        return "Tests"
    if ("docs" in dirs or ext in MECHANICAL_EXTS or base.startswith(MECHANICAL_PREFIXES)
            or base in MECHANICAL_NAMES):
        return "Mechanical"
    if ext in CONFIG_EXTS or base.startswith("."):
        return "Config"
    return "Behaviour change"


def parse_diff(text):
    """`git diff` output → [{"path", "binary", "hunks"}]. A hunk is {"header", "start", "end", "lines"},
    its range the new-side lines it covers and each line (kind, new line number or None, text)."""
    files = []
    hunk, new_line = None, 0
    lines = text.split("\n")  # splitlines() would also cut at form feeds, U+2028 and a lone \r
    if lines[-1] == "":
        lines.pop()
    for line in lines:
        if line.startswith("diff --git "):
            rest = line[len("diff --git a/"):]
            # With --no-renames both sides name the same path: "<path> b/<path>".
            files.append({"path": rest[:(len(rest) - 3) // 2], "binary": False, "hunks": []})
            hunk = None
        elif not files:
            continue
        elif line.startswith("@@"):
            m = HUNK_HEADER.match(line)
            if not m:
                hunk = None
                continue
            start = int(m.group(1))
            count = 1 if m.group(2) is None else int(m.group(2))
            hunk = {"header": line, "start": start, "end": start + max(count, 1) - 1, "lines": []}
            files[-1]["hunks"].append(hunk)
            new_line = start
        elif hunk is not None and line[:1] in ("+", "-", " ", "\\", ""):
            kind = {"+": "add", "-": "del", "\\": "note"}.get(line[:1], "ctx")
            number = new_line if kind in ("add", "ctx") else None
            if number is not None:
                new_line += 1
            hunk["lines"].append((kind, number, line[1:] if kind != "note" else line))
        elif line.startswith("Binary files ") or line.startswith("GIT binary patch"):
            files[-1]["binary"] = True
    return files


def location(text):
    """(path, line) from a finding's first token, or None."""
    words = text.split()
    if not words:
        return None
    m = LOCATION.fullmatch(words[0].lstrip("`<>").rstrip("`<>,.;:)"))
    if not m:
        return None
    path = m.group(1)
    return (path[2:] if path.startswith("./") else path), int(m.group(2))


def target(finding, files):
    """The anchor a finding links to, or None when it belongs under Other findings."""
    loc = location(finding["text"])
    if not loc or loc[0] not in files:
        return None
    f = files[loc[0]]
    for hunk in f["hunks"]:
        if hunk["start"] <= loc[1] <= hunk["end"]:
            return f"file-{f['n']}-hunk-{hunk['n']}"
    return f"file-{f['n']}"


def finding_html(finding, link=None):
    tag = finding["tag"] or "untagged"
    text = f"<span class=\"reviewer\">{esc(finding['reviewer'])}</span> <span class=\"tag\">{esc(tag)}</span> "
    if link:
        text += f"<a href=\"#{link[0]}\">{esc(link[1])}</a> "
    return text + f"<span class=\"text\">{esc(finding['text'])}</span>"


def hunk_html(f, hunk, inline):
    rows = []
    for kind, number, text in hunk["lines"]:
        mark = {"add": "+", "del": "-", "ctx": " ", "note": ""}[kind]
        rows.append(f"<div class=\"line {kind}\"><span class=\"no\">{'' if number is None else number}</span>"
                    f"<span class=\"code\">{esc(mark + text)}</span></div>")
    label = esc(f"Hunk {hunk['n']} of {f['path']}")
    notes = "".join(f"<p class=\"finding\">{finding_html(x)}</p>" for x in inline)
    return ((f"<div class=\"inline\">{notes}</div>" if inline else "")
            + f"<div class=\"hunk\" id=\"file-{f['n']}-hunk-{hunk['n']}\" tabindex=\"0\" role=\"region\" "
            + f"aria-label=\"{label}\">"
            + f"<div class=\"hunk-head\">{esc(hunk['header'])}</div>" + "".join(rows) + "</div>")


def file_html(f, inline_by_anchor):
    anchor = f"file-{f['n']}"
    out = [f"<section class=\"file\"><h3 id=\"{anchor}\">{esc(f['path'])}</h3>"]
    out += [f"<p class=\"finding\">{finding_html(x)}</p>" for x in inline_by_anchor.get(anchor, [])]
    if f["binary"]:
        out.append("<p class=\"note\">binary file</p>")
    elif not f["hunks"]:
        out.append("<p class=\"note\">no line changes</p>")
    for hunk in f["hunks"]:
        out.append(hunk_html(f, hunk, inline_by_anchor.get(f"{anchor}-hunk-{hunk['n']}", [])))
    out.append("</section>")
    return "".join(out)


STYLE = """
:root { --bg: #14151b; --panel: #1a1c24; --card: #20222c; --line: #2b2e3b; --text: #e4e5ea;
  --muted: #868ba0; --active: #8be9fd; --pass: #50fa7b; --changes: #ffb86c;
  --human: #ff5555; --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
* { box-sizing: border-box; }
body { margin: 0 auto; max-width: 1100px; padding: 24px 32px; background: var(--bg); color: var(--text);
  font: 14px/1.5 -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", sans-serif; }
h1 { font-size: 20px; margin: 0 0 4px; font-family: var(--mono); overflow-wrap: anywhere; }
h2 { font-size: 15px; margin: 32px 0 8px; padding-bottom: 4px; border-bottom: 1px solid var(--line); }
h3 { font: 13px var(--mono); margin: 0 0 8px; color: var(--active); overflow-wrap: anywhere; }
a { color: var(--active); }
.meta { color: var(--muted); font-family: var(--mono); font-size: 12px; overflow-wrap: anywhere; }
.reason { background: var(--panel); border: 1px solid var(--human); border-radius: 8px; padding: 12px 16px;
  white-space: pre-wrap; overflow-wrap: anywhere; margin-top: 16px; }
.reason h2 { margin: 0 0 6px; border: 0; color: var(--human); }
ol.findings { padding-left: 20px; }
.finding { margin: 6px 0; overflow-wrap: anywhere; }
.inline .finding { background: var(--card); border-left: 3px solid var(--changes); padding: 6px 10px;
  border-radius: 4px; }
.reviewer, .tag { font-family: var(--mono); font-size: 11px; color: var(--muted); border: 1px solid var(--line);
  border-radius: 4px; padding: 0 5px; }
.tag { color: var(--changes); }
.file { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 12px 16px;
  margin: 12px 0; }
.note { color: var(--muted); font-family: var(--mono); font-size: 12px; margin: 0; }
.hunk { font-family: var(--mono); font-size: 12px; border: 1px solid var(--line); border-radius: 4px;
  margin: 8px 0; overflow-x: auto; }
.hunk-head { color: var(--muted); background: var(--card); padding: 2px 8px; }
.line { display: flex; white-space: pre; }
.no { flex: 0 0 56px; text-align: right; padding-right: 10px; color: var(--muted); user-select: none; }
.add { background: rgba(80, 250, 123, 0.12); }
.del { background: rgba(255, 85, 85, 0.12); }
.del .no { color: transparent; }
.line.note .code { color: var(--muted); }
.hunk:focus { outline: 2px solid var(--active); outline-offset: 2px; }
@media (max-width: 600px) { body { padding: 16px; } }
"""


def render_page(job_id, issue, title, pr, reason, diff, findings):
    """The page as one HTML string. `findings` is a list of {"reviewer", "tag", "text"} (tag None when untagged)."""
    parsed = parse_diff(diff)
    for f in parsed:
        f["group"] = group_of(f["path"])
    ordered = [f for g in GROUPS for f in parsed if f["group"] == g]
    for i, f in enumerate(ordered, 1):
        f["n"] = i
        for j, hunk in enumerate(f["hunks"], 1):
            hunk["n"] = j
    files = {f["path"]: f for f in ordered}

    linked, other, inline = [], [], {}
    for x in findings:
        anchor = target(x, files)
        if anchor is None:
            other.append(x)
            continue
        f = files[location(x["text"])[0]]
        label = f["path"] + (f" · hunk {anchor.rsplit('-', 1)[1]}" if "-hunk-" in anchor else "")
        linked.append((x, anchor, label))
        inline.setdefault(anchor, []).append(x)

    meta = [f"Issue #{esc(issue)} {esc(title)}"] + ([f"PR #{esc(pr)}"] if pr else [])
    body = [f"<h1>{esc(job_id)}</h1>", f"<p class=\"meta\">{' · '.join(meta)}</p>",
            f"<section class=\"reason\"><h2>Why this needs you</h2>{esc(reason or '(no reason recorded)')}</section>"]
    if linked:
        body.append("<h2>Findings</h2><ol class=\"findings\">")
        body += [f"<li class=\"finding\">{finding_html(x, (a, label))}</li>" for x, a, label in linked]
        body.append("</ol>")
    if other:
        body.append("<h2>Other findings</h2><ol class=\"findings\">")
        body += [f"<li class=\"finding\">{finding_html(x)}</li>" for x in other]
        body.append("</ol>")
    for g in GROUPS:
        members = [f for f in ordered if f["group"] == g]
        if members:
            body.append(f"<h2>{g}</h2>")
            body += [file_html(f, inline) for f in members]
    return ("<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            f"<meta http-equiv=\"Content-Security-Policy\" content=\"{CSP}\">"
            f"<title>{esc(job_id)}: review page</title><style>{STYLE}</style></head>"
            f"<body>{''.join(body)}</body></html>\n")
