import json
import shutil
import subprocess
import unittest
from pathlib import Path

DASHBOARD = Path(__file__).resolve().parents[1] / "plugin/vendor/factory/factory/dashboard.html"


class DashboardTest(unittest.TestCase):
    def setUp(self):
        self.html = DASHBOARD.read_text()

    def test_summary_strip_reads_report_json_and_hides_without_it(self):
        self.assertIn('id="strip"', self.html)
        self.assertIn("jobs/report.json", self.html)
        self.assertIn("$('strip').hidden = true", self.html)

    def test_strip_says_day_for_a_one_day_report(self):
        self.assertIn("day${r.days === 1 ? '' : 's'}", self.html)

    def test_strip_lines_up_with_the_board_and_uses_the_line_token(self):
        self.assertIn(".page-head, .strip, #banner, main, footer {\n    width: min(1080px, 100% - 2 * var(--gutter));",
                      self.html)
        rule = self.html[self.html.index("  .strip {"):]
        rule = rule[:rule.index("}")]
        self.assertIn("var(--line)", rule)

    def test_phones_use_a_narrower_gutter(self):
        phone = self.html[self.html.index("@media (max-width: 640px)"):]
        phone = phone[:phone.index("\n  }\n")]
        self.assertIn("--gutter: 16px;", phone)

    def test_pause_toggle(self):
        self.assertIn('id="pause"', self.html)
        self.assertIn("if (paused) return", self.html)

    def test_unknown_cost_shows_the_run_count(self):
        self.assertIn("cost_known === false", self.html)
        self.assertIn("n/a (${job.runs} runs)", self.html)

    def test_needs_human_jobs_link_to_their_review_page(self):
        self.assertIn("job.stage === 'needs-human' && job.review_page", self.html)
        self.assertIn('<a href="jobs/${esc(job.id)}/review.html" target="_blank" rel="noopener">review page</a>',
                      self.html)

    def test_folders_without_job_json_are_skipped(self):
        self.assertIn(".filter(Boolean)", self.html)


@unittest.skipUnless(shutil.which("node"), "needs node to run the page's script")
class DashboardLoadingTest(unittest.TestCase):
    """Jobs whose request the web server dropped used to vanish until the next poll, so the page flickered."""

    @classmethod
    def setUpClass(cls):
        script = Path(__file__).with_name("dashboard_loading.js")
        out = subprocess.run(["node", str(script), str(DASHBOARD)], capture_output=True, text=True, check=True)
        cls.loaded = json.loads(out.stdout)

    def test_a_dropped_request_keeps_the_job_on_the_page(self):
        self.assertEqual(self.loaded["first"], 30)
        self.assertEqual(self.loaded["dropped"], 30)

    def test_an_unreachable_server_is_an_error_not_an_empty_page(self):
        self.assertEqual(self.loaded["down"], "error")

    def test_requests_stay_under_the_servers_listen_backlog(self):
        self.assertLessEqual(self.loaded["peak"], 4)
