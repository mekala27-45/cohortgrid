"""Regression checks for the standalone HTML retention report."""

import io
import unittest
from contextlib import redirect_stdout
from datetime import date

from cohortgrid.cli import main
from cohortgrid.cohorts import build
from cohortgrid.export import to_html
from cohortgrid.models import Event
from cohortgrid.sample import sample_events
from scripts.build_demo import REPORT, render_report


class OfflineReportTests(unittest.TestCase):
    def test_published_report_matches_demo_and_omits_raw_events(self):
        report = REPORT.read_text(encoding="utf-8")
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["demo", "--format", "html", "--intervals"]), 0)
        self.assertEqual(report, render_report())
        self.assertEqual(report, output.getvalue())
        self.assertIn("87 / 112", report)
        self.assertIn("24 users have yet to complete", report)
        self.assertIn("69.1% to 84.4%", report)
        self.assertIn("fell from 100.0% in P0 to 72.5% in P1", report)
        for token in ("<script", "src=", "href=", "url(", "@import"):
            self.assertNotIn(token, report.lower())
        for user in {e.user_id for e in sample_events()}:
            self.assertNotIn(user, report)

    def test_monthly_zero_rate_and_immature_month_stay_distinct(self):
        events = [Event("x", date(2024, 1, 1)), Event("y", date(2024, 2, 12))]
        before = build(events, grain="monthly", observation_end=date(2024, 2, 28), intervals=True)
        after = build(events, grain="monthly", observation_end=date(2024, 2, 29), intervals=True)
        early = to_html(before)
        self.assertNotIn("retention in month 1", early)
        self.assertIn("immature", early)
        self.assertNotIn("0 / 1", early)
        complete = to_html(after)
        self.assertIn("retention in month 1", complete)
        self.assertIn("0 / 1", complete)
        self.assertIn("0.0% to 79.3%", complete)
        self.assertIn("1 user has yet to complete", complete)

    def test_segment_names_stay_inside_summary_and_table_label(self):
        segment = 'Trial "</summary><img src=x> & More'
        row = Event("never-published", date(2026, 1, 5), segment=segment)
        report = build([row], observation_end=date(2026, 1, 11), intervals=True)
        html = to_html(report)
        self.assertNotIn("<img", html)
        self.assertNotIn("never-published", html)
        self.assertIn("&quot;&lt;/summary&gt;&lt;img src=x&gt; &amp; More", html)
        self.assertEqual(html.count("</summary>"), 2)
        self.assertIn("1 user · 1 event · 1 cohort", html)

    def test_low_retention_flag_uses_latest_mature_period(self):
        events = [Event(str(i), date(2026, 1, 5)) for i in range(5)]
        report = build(events, observation_end=date(2026, 1, 26), intervals=True)
        html = to_html(report)
        self.assertIn("0.0% in P2, below the 15% threshold", html)
        self.assertNotIn("in P3, below", html)
        self.assertIn("immature", html)

    def test_low_retention_near_threshold_shows_exact_counts(self):
        # One rate rounds to 15% in the table, the other even in the stored flag.
        for returned, size in [(19, 127), (151, 1007)]:
            with self.subTest(returned=returned, size=size):
                events = [Event(str(i), date(2026, 1, 5)) for i in range(size)]
                events += [Event(str(i), date(2026, 1, 19)) for i in range(returned)]
                report = build(events, observation_end=date(2026, 1, 25), intervals=True)
                flags = to_html(report).split("<h2>Flags</h2>")[1]
                self.assertIn(f"{returned} of {size:,} users returned in P2", flags)
                self.assertIn("below 15% before rounding", flags)
                self.assertNotIn("15.0% in P2, below", flags)

    def test_exactly_fifteen_percent_is_not_low_retention(self):
        events = [Event(str(i), date(2026, 1, 5)) for i in range(20)]
        events += [Event(str(i), date(2026, 1, 19)) for i in range(3)]
        report = build(events, observation_end=date(2026, 1, 25), intervals=True)
        self.assertFalse(any(flag["kind"] == "low_retention" for flag in report.flags))
        self.assertNotIn("below", to_html(report))

    def test_unrequested_intervals_preserve_plain_html(self):
        html = to_html(build(sample_events(), observation_end=date(2026, 2, 12)))
        self.assertIn("<table>", html)
        self.assertNotIn("<details>", html)
        self.assertNotIn("Wilson", html)
