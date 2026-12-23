"""Interval bounds, censoring and the public report formats."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path

from cohortgrid.cli import main
from cohortgrid.cohorts import build
from cohortgrid.export import to_html, to_json, to_markdown
from cohortgrid.intervals import wilson
from cohortgrid.models import Event


class IntervalTests(unittest.TestCase):
    def test_sharp_drop_uses_the_same_counts_as_the_table(self):
        # 13/52 is exactly 25 percentage points. Rounding 2/52 twice
        # makes the alert describe a 24.9-point drop instead.
        for counts, expected in [
            ([52, 15, 2], "28.8% in P1 to 3.8% in P2"),
            ([21, 4], "100.0% in P0 to 19.0% in P1"),
        ]:
            with self.subTest(counts=counts):
                events = [
                    Event(str(user), date(2026, 1, 5 + 7 * week))
                    for week, count in enumerate(counts)
                    for user in range(count)
                ]
                end = date(2026, 1, 4 + 7 * len(counts))
                report = build(events, observation_end=end, intervals=True)
                self.assertIn("retention fell from " + expected, to_html(report))

    def test_score_limits_at_small_counts(self):
        for k, lower, upper in [
            (0, 0.0, 0.27753280), (5, 0.23659309, 0.76340691), (10, 0.72246720, 1.0),
        ]:
            point = wilson(k, 10)
            self.assertAlmostEqual(point.lower, lower)
            self.assertAlmostEqual(point.upper, upper)
        self.assertEqual(wilson(0, 1).lower, 0.0)
        self.assertEqual(wilson(1, 1).upper, 1.0)
        for pair in [(0, 0), (-1, 2), (3, 2), (0.5, 2), (False, 1)]:
            with self.subTest(pair=pair), self.assertRaises(ValueError):
                wilson(*pair)

    def test_open_week_is_absent_but_zero_returns_have_an_interval(self):
        events = [Event("first", date(2026, 1, 5)), Event("second", date(2026, 1, 12))]
        before = build(events, observation_end=date(2026, 1, 17), intervals=True)
        self.assertNotIn(1, before.intervals.weighted)
        after = build(events, observation_end=date(2026, 1, 18), intervals=True)
        self.assertEqual(after.intervals.weighted[1], wilson(0, 1))
        self.assertEqual(after.intervals.segments["all"][1], wilson(0, 1))
        self.assertNotIn(1, after.intervals.cohorts["2026-01-12"])

    def test_no_estimate_before_the_first_complete_period(self):
        events = [Event("a", date(2026, 1, 5))]
        for day in (4, 6):
            r = build(events, observation_end=date(2026, 1, day), intervals=True)
            self.assertEqual(json.loads(to_json(r))["intervals"]["weighted"], {})
            for render in (to_html, to_markdown):
                self.assertIn("No events" if day == 4 else "No completed periods", render(r))

    def test_demo_uses_eligible_counts_and_preserves_default_json(self):
        def demo(*options):
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(main(["demo", "--format", "json", *options]), 0)
            return json.loads(output.getvalue())

        data = demo("--intervals")
        details = data.pop("intervals")
        self.assertEqual(data, demo())
        week = details["weighted"]["1"]
        self.assertEqual((week["retained"], week["eligible"]), (87, 112))
        self.assertAlmostEqual(week["lower"], 0.6912259683)
        self.assertAlmostEqual(week["upper"], 0.8439882860)
        self.assertEqual(details["segments"]["pro"]["1"]["eligible"], 48)
        self.assertEqual(details["segments"]["free"]["1"]["retained"], 45)

    def test_analyze_with_store_keeps_receipt_separate_and_escapes_labels(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "events.json"
            source.write_text(json.dumps([{
                "user_id": "private-name", "segment": "<img>|x\ny", "date": "2026-01-05",
            }]), encoding="utf-8")
            reports = {}
            for fmt in ("json", "markdown", "html"):
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    status = main([
                        "analyze", str(source), "--grain", "monthly", "--intervals",
                        "--observation-end", "2026-01-31", "--store", ":memory:", "--format", fmt,
                    ])
                self.assertEqual(status, 0)
                self.assertIn("run_hash=", err.getvalue())
                self.assertNotIn("run_hash=", out.getvalue())
                self.assertNotIn("private-name", out.getvalue())
                reports[fmt] = out.getvalue()
            self.assertIn("2026-01", json.loads(reports["json"])["intervals"]["cohorts"])
            for fmt in ("markdown", "html"):
                self.assertNotIn("<img>", reports[fmt])
                self.assertIn("95% Wilson intervals", reports[fmt])
                self.assertIn("20.7%", reports[fmt])
            self.assertIn("&#124;x y", reports["markdown"])
            self.assertIn("&lt;img&gt;", reports["html"])
