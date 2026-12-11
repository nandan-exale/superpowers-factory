import contextlib
import io
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

from budget_case import BudgetCase
from factory_project import VENDOR, git

sys.path.insert(0, str(VENDOR / "factory" / "lib"))
import review_page  # noqa: E402

XSS = "<script>alert(1)</script>"
ESCAPED = "&lt;script&gt;alert(1)&lt;/script&gt;"

DIFF = """\
diff --git a/src/app.py b/src/app.py
index 1111111..2222222 100644
--- a/src/app.py
+++ b/src/app.py
@@ -1,3 +1,4 @@
 import os
+import sys
 
 def run():
@@ -20,2 +21,3 @@ def other():
     a = 1
-    b = 2
+    b = 3
+    c = 4
diff --git a/tests/test_app.py b/tests/test_app.py
new file mode 100644
index 0000000..3333333
--- /dev/null
+++ b/tests/test_app.py
@@ -0,0 +1,2 @@
+def test_run():
+    pass
diff --git a/config/settings.json b/config/settings.json
index 4444444..5555555 100644
--- a/config/settings.json
+++ b/config/settings.json
@@ -1 +1 @@
-{"a": 1}
+{"a": 2}
diff --git a/docs/guide.md b/docs/guide.md
deleted file mode 100644
index 6666666..0000000
--- a/docs/guide.md
+++ /dev/null
@@ -1,2 +0,0 @@
-# Guide
-text
"""


class Page(HTMLParser):
    """Ids, hrefs and the text of the page's `finding` list items."""

    def __init__(self, text):
        super().__init__()
        self.ids, self.hrefs, self.tags, self.headings = set(), [], [], []
        self.findings = []
        self._li = self._h = None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append(tag)
        if "id" in attrs:
            self.ids.add(attrs["id"])
        if "href" in attrs:
            self.hrefs.append(attrs["href"])
        if tag == "li" and attrs.get("class") == "finding":
            self._li = {"hrefs": [], "text": ""}
        if tag == "a" and self._li is not None:
            self._li["hrefs"].append(attrs["href"])
        if tag in ("h2", "h3"):
            self._h = ""

    def handle_endtag(self, tag):
        if tag == "li" and self._li is not None:
            self.findings.append(self._li)
            self._li = None
        if tag in ("h2", "h3") and self._h is not None:
            self.headings.append(self._h)
            self._h = None

    def handle_data(self, data):
        if self._li is not None:
            self._li["text"] += data
        if self._h is not None:
            self._h += data


def finding(text, tag="missing-test", reviewer="code"):
    return {"reviewer": reviewer, "tag": tag, "text": text}


def render(diff=DIFF, findings=(), reason="Rounds ran out.", title="Build it", pr=12):
    return review_page.render_page("007-build-it", 7, title, pr, reason, diff, list(findings))


class GroupTest(unittest.TestCase):
    def test_rule_order_and_cases(self):
        group = review_page.group_of
        self.assertEqual(group("src/app.py"), "Behaviour change")
        self.assertEqual(group("tests/test_app.py"), "Tests")
        self.assertEqual(group("tests/fixtures/x.json"), "Tests")
        self.assertEqual(group("src/widget.test.ts"), "Tests")
        self.assertEqual(group("src/Widget_Test.go"), "Tests")
        self.assertEqual(group("config/settings.json"), "Config")
        self.assertEqual(group(".gitignore"), "Config")
        self.assertEqual(group("pyproject.toml"), "Config")
        self.assertEqual(group("docs/guide.md"), "Mechanical")
        self.assertEqual(group("docs/schema.json"), "Mechanical")
        self.assertEqual(group("README.md"), "Mechanical")
        self.assertEqual(group("package-lock.json"), "Mechanical")
        self.assertEqual(group("plugin/vendor/known-hashes.json"), "Mechanical")
        self.assertEqual(group("LICENSE"), "Mechanical")
        self.assertEqual(group("CHANGELOG"), "Mechanical")
        self.assertEqual(group("Cargo.lock"), "Mechanical")

    def test_headings_in_order_with_files_under_them(self):
        page = Page(render())
        self.assertEqual(page.headings, [
            "Why this needs you", "Behaviour change", "src/app.py", "Tests", "tests/test_app.py", "Config",
            "config/settings.json", "Mechanical", "docs/guide.md"])

    def test_empty_groups_are_omitted(self):
        page = Page(render(DIFF.split("diff --git a/tests")[0]))
        self.assertIn("Behaviour change", page.headings)
        for gone in ("Tests", "Config", "Mechanical", "Other findings"):
            self.assertNotIn(gone, page.headings)


class ParseTest(unittest.TestCase):
    def test_hunk_ranges_use_the_new_side(self):
        files = {f["path"]: f for f in review_page.parse_diff(DIFF)}
        self.assertEqual([(h["start"], h["end"]) for h in files["src/app.py"]["hunks"]], [(1, 4), (21, 23)])
        self.assertEqual([(h["start"], h["end"]) for h in files["config/settings.json"]["hunks"]], [(1, 1)])

    def test_deleted_file_keeps_its_path_and_a_zero_length_range_is_one_line(self):
        deleted = review_page.parse_diff(DIFF)[3]
        self.assertEqual(deleted["path"], "docs/guide.md")
        self.assertEqual((deleted["hunks"][0]["start"], deleted["hunks"][0]["end"]), (0, 0))

    def test_line_numbers_skip_removed_lines(self):
        hunk = review_page.parse_diff(DIFF)[0]["hunks"][1]
        self.assertEqual([(k, n) for k, n, _ in hunk["lines"]],
                         [("ctx", 21), ("del", None), ("add", 22), ("add", 23)])

    def test_binary_and_mode_only_files_have_no_hunks(self):
        diff = ("diff --git a/img/a.png b/img/a.png\nindex 1..2 100644\n"
                "Binary files a/img/a.png and b/img/a.png differ\n"
                "diff --git a/bin/run b/bin/run\nold mode 100644\nnew mode 100755\n")
        files = review_page.parse_diff(diff)
        self.assertEqual([(f["path"], f["binary"], f["hunks"]) for f in files],
                         [("img/a.png", True, []), ("bin/run", False, [])])
        text = render(diff)
        self.assertIn("binary file", text)
        self.assertIn("img/a.png", text)

    def test_form_feed_and_line_separator_stay_inside_their_line(self):
        diff = ("diff --git a/src/a.py b/src/a.py\n--- a/src/a.py\n+++ b/src/a.py\n@@ -1,2 +1,4 @@\n"
                " keep\n+a\x0c+b\n+c\u2028 d\n+e\n")
        [hunk] = review_page.parse_diff(diff)[0]["hunks"]
        self.assertEqual(hunk["lines"], [("ctx", 1, "keep"), ("add", 2, "a\x0c+b"), ("add", 3, "c\u2028 d"),
                                         ("add", 4, "e")])

    def test_the_final_newline_is_not_a_context_line(self):
        diff = "diff --git a/a b/a\n--- a/a\n+++ b/a\n@@ -1 +1 @@\n-x\n+y\n"
        [hunk] = review_page.parse_diff(diff)[0]["hunks"]
        self.assertEqual([k for k, _, _ in hunk["lines"]], ["del", "add"])

    def test_path_with_a_space(self):
        diff = "diff --git a/my dir/a.py b/my dir/a.py\n--- a/my dir/a.py\n+++ b/my dir/a.py\n@@ -1 +1 @@\n-a\n+b\n"
        self.assertEqual(review_page.parse_diff(diff)[0]["path"], "my dir/a.py")

    def test_location_forms(self):
        loc = review_page.location
        self.assertEqual(loc("src/app.py:12 text"), ("src/app.py", 12))
        self.assertEqual(loc("`src/app.py:12-20`, text"), ("src/app.py", 12))
        self.assertEqual(loc("<src/app.py:12:5>. text"), ("src/app.py", 12))
        self.assertEqual(loc("./src/app.py:12) text"), ("src/app.py", 12))
        self.assertIsNone(loc("rename this"))
        self.assertIsNone(loc("src/app.py text"))
        self.assertIsNone(loc(""))


class FindingsTest(unittest.TestCase):
    def setUp(self):
        self.findings = [
            finding("src/app.py:2 add a test"),
            finding("`src/app.py:22` wrong value"),
            finding("tests/test_app.py:1-2 weak"),
            finding("src/app.py:10 between hunks"),
            finding("src/gone.py:3 not in the diff"),
            finding("rename this", tag="other:naming", reviewer="design"),
            finding("no tag at all", tag=None),
        ]
        self.text = render(findings=self.findings)
        self.page = Page(self.text)

    def test_every_finding_is_listed_once(self):
        self.assertEqual(len(self.page.findings), len(self.findings))

    def test_linked_findings_point_at_existing_anchors_covering_the_line(self):
        def hrefs(text):
            [hit] = [f for f in self.page.findings if text in f["text"]]
            return hit["hrefs"]

        self.assertEqual(hrefs("add a test"), ["#file-1-hunk-1"])
        self.assertEqual(hrefs("wrong value"), ["#file-1-hunk-2"])
        self.assertEqual(hrefs("weak"), ["#file-2-hunk-1"])
        for f in self.page.findings:
            for href in f["hrefs"]:
                self.assertIn(href[1:], self.page.ids)

    def test_a_line_outside_every_hunk_links_to_the_file(self):
        [hit] = [f for f in self.page.findings if "between hunks" in f["text"]]
        self.assertEqual(hit["hrefs"], ["#file-1"])
        self.assertIn("file-1", self.page.ids)

    def test_unlocated_findings_go_under_other_without_links(self):
        other = self.text.split("<h2>Other findings</h2>")[1].split("<h2>")[0]
        for text in ("src/gone.py:3", "rename this", "no tag at all"):
            self.assertIn(text, other)
        self.assertNotIn("<a ", other)
        self.assertIn("untagged", other)
        self.assertIn("other:naming", other)

    def test_targeted_findings_are_shown_before_their_hunk(self):
        before = self.text.split('id="file-1-hunk-1"')[0]
        self.assertIn("add a test", before.rsplit("<h3", 1)[1])
        self.assertIn("between hunks", self.text.split('id="file-1-hunk-1"')[0].rsplit("<h3", 1)[1])

    def test_reviewer_and_tag_are_shown(self):
        self.assertIn('<span class="reviewer">design</span> <span class="tag">other:naming</span>', self.text)


class IsolationTest(unittest.TestCase):
    def test_no_external_resources(self):
        text = render(findings=[finding("src/app.py:2 x"), finding("nothing")])
        for banned in ("<script", "<link", "src=", "http://", "https://"):
            self.assertNotIn(banned, text)
        self.assertTrue(all(h.startswith("#") for h in Page(text).hrefs))
        self.assertIn('<meta charset="utf-8">', text)
        self.assertIn("<meta http-equiv=\"Content-Security-Policy\" "
                      "content=\"default-src 'none'; style-src 'unsafe-inline'\">", text)

    def test_every_untrusted_string_is_escaped(self):
        diff = ("diff --git a/src/a.py b/src/a.py\n--- a/src/a.py\n+++ b/src/a.py\n@@ -1 +1 @@\n"
                f"-old\n+{XSS}\n")
        text = review_page.render_page(f"007-{XSS}", 7, XSS, 12, XSS, diff, [finding(f"src/a.py:1 {XSS}", tag=XSS)])
        self.assertNotIn("<script", text)
        self.assertGreaterEqual(text.count(ESCAPED), 6)

    def test_page_is_phone_friendly_and_hunks_are_keyboard_reachable(self):
        text = render()
        self.assertIn("h1 { font-size: 20px; margin: 0 0 4px; font-family: var(--mono); overflow-wrap: anywhere; }", text)
        self.assertIn('<meta name="viewport" content="width=device-width, initial-scale=1">', text)
        self.assertIn('id="file-1-hunk-1" tabindex="0" role="region" aria-label="Hunk 1 of src/app.py"', text)

    def test_header_and_missing_reason(self):
        text = render(reason=None)
        self.assertIn("007-build-it", text)
        self.assertIn("Issue #7 Build it", text)
        self.assertIn("PR #12", text)
        self.assertIn("(no reason recorded)", text)
        self.assertNotIn("PR #", render(pr=None))


class EscalationCase(BudgetCase):
    """A job with a real worktree on a branch two commits over origin/main."""

    def make_worktree(self):
        job = self.job.load(self.job_id)
        wt = Path(job["worktree"])
        git(self.project.repo, "worktree", "add", "-q", "-b", job["branch"], str(wt), "origin/main")
        git(wt, "config", "user.email", "t@example.com")
        git(wt, "config", "user.name", "T")
        (wt / "src").mkdir()
        (wt / "src" / "app.py").write_text("import os\n\n\ndef run():\n    pass\n")
        git(wt, "add", "src")
        git(wt, "commit", "-q", "-m", "add app")
        (wt / "docs").mkdir(exist_ok=True)
        (wt / "docs" / "guide.md").write_text("# Guide\n")
        git(wt, "add", "docs")
        git(wt, "commit", "-q", "-m", "add docs")
        return wt

    def last_round(self):
        """In review on the last round, with the code review asking for changes."""
        self.in_review(round=3)
        rd = self.d / "round-3"
        rd.mkdir()
        (rd / "review-code.md").write_text("VERDICT: CHANGES\n\n## Findings\n1. [missing-test] src/app.py:4 x\n")

    def escalated_review(self):
        self.make_worktree()
        self.in_review(round=3)
        rd = self.d / "round-3"
        rd.mkdir()
        (rd / "review-code.md").write_text(
            "VERDICT: CHANGES\n\n## Findings\n1. [missing-test] src/app.py:4 no test for run\n2. [other:naming] nothing located\n")
        (self.d / "decision.md").write_text("ESCALATE\n\n## Why\nReview rounds exhausted.\n")

    def page_path(self):
        return self.d / "review.html"


class WriteReviewPageTest(EscalationCase):
    def check_page(self):
        saved = self.job.load(self.job_id)
        self.assertEqual(saved["stage"], "needs-human")
        self.assertEqual(saved["review_page"], f"factory/jobs/{self.job_id}/review.html")
        self.assertNotIn("review_page_error", saved)
        text = self.page_path().read_text()
        page = Page(text)
        self.assertIn(self.job_id, text)
        self.assertIn("Issue #7", text)
        self.assertIn("Review rounds exhausted.", text)
        self.assertIn("src/app.py", page.headings)
        self.assertIn("docs/guide.md", page.headings)
        hit = [f for f in page.findings if "no test for run" in f["text"]]
        self.assertEqual(hit[0]["hrefs"], ["#file-1-hunk-1"])
        self.assertEqual(len(page.findings), 2)
        self.assertIn("code", hit[0]["text"])

    def test_advance_to_needs_human_writes_the_page(self):
        self.escalated_review()
        self.assertEqual(self.advance("needs-human")["stage"], "needs-human")
        self.check_page()

    def test_job_escalate_writes_the_page(self):
        self.escalated_review()
        (self.d / "decision.md").unlink()
        with mock.patch("sys.stdin", io.StringIO("Review rounds exhausted.")):
            self.run_main("escalate", self.job_id)
        self.check_page()

    def test_budget_stop_writes_the_page(self):
        self.escalated_review()
        self.cost = 30.0
        self.advance("approve")
        saved = self.job.load(self.job_id)
        self.assertEqual(saved["stage"], "needs-human")
        self.assertEqual(saved["review_page"], f"factory/jobs/{self.job_id}/review.html")
        self.assertTrue(self.page_path().exists())

    def test_round_zero_has_no_findings(self):
        self.make_worktree()
        self.in_review(round=0)
        self.job.write_review_page(job := self.current())
        self.assertEqual(Page(self.page_path().read_text()).findings, [])
        self.assertEqual(job["review_page"], f"factory/jobs/{self.job_id}/review.html")
        self.assertIn("(no reason recorded)", self.page_path().read_text())

    def test_invalid_utf8_in_the_diff_is_replaced(self):
        wt = self.make_worktree()
        (wt / "src" / "bin.py").write_bytes(b"x = '\xff\xfe'\n")
        git(wt, "add", "src")
        git(wt, "commit", "-q", "-m", "bad bytes")
        self.in_review(round=0)
        job = self.current()
        self.job.secret_hits = lambda worktree: []  # the scan decodes git's output strictly
        self.job.write_review_page(job)
        self.assertIn("�", self.page_path().read_text())
        self.assertNotIn("review_page_error", job)

    def test_no_worktree_is_a_silent_skip(self):
        self.last_round()
        Path(self.job.load(self.job_id)["worktree"]).rmdir()
        (self.d / "review.html").write_text("stale")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.advance("needs-human")
        saved = self.job.load(self.job_id)
        self.assertEqual(saved["stage"], "needs-human")
        self.assertNotIn("review_page", saved)
        self.assertNotIn("review_page_error", saved)
        self.assertFalse(self.page_path().exists())
        self.assertEqual(err.getvalue(), "")

    def test_a_plain_directory_is_recorded_and_does_not_block(self):
        self.last_round()
        (self.d / "review.html").write_text("stale")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.advance("needs-human")
        saved = self.job.load(self.job_id)
        self.assertEqual(saved["stage"], "needs-human")
        self.assertIn("review_page_error", saved)
        self.assertNotIn("review_page", saved)
        self.assertIn("job: review page not written:", err.getvalue())
        self.assertFalse(self.page_path().exists())

    def test_a_failing_git_diff_is_recorded(self):
        self.make_worktree()
        self.last_round()
        git(self.project.repo, "update-ref", "-d", "refs/remotes/origin/main")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.advance("needs-human")
        saved = self.job.load(self.job_id)
        self.assertEqual(saved["stage"], "needs-human")
        self.assertIn("diff", saved["review_page_error"])
        self.assertIn("job: review page not written:", err.getvalue())

    def test_a_secret_in_the_diff_removes_the_page_and_writes_none(self):
        self.escalated_review()
        (self.d / "review.html").write_text("stale")
        self.job.secret_hits = lambda worktree: ["src/app.py:1 aws-key: AKIA****"]
        self.advance("needs-human")
        saved = self.job.load(self.job_id)
        self.assertEqual(saved["stage"], "needs-human")
        self.assertIn("possible secret", saved["review_page_error"])
        self.assertNotIn("review_page", saved)
        self.assertFalse(self.page_path().exists())

    def test_a_later_success_replaces_the_page_and_clears_the_error(self):
        self.escalated_review()
        self.job.secret_hits = lambda worktree: ["x"]
        job = self.current()
        self.job.write_review_page(job)
        self.assertIn("review_page_error", job)
        self.job.secret_hits = lambda worktree: []
        self.job.write_review_page(job)
        self.assertNotIn("review_page_error", job)
        self.assertTrue(self.page_path().exists())


if __name__ == "__main__":
    unittest.main()
