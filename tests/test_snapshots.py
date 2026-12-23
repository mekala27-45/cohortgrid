"""Regression tests for historical cohorts and machine-readable exports."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, timedelta
from pathlib import Path

from cohortgrid.cli import main
from cohortgrid.cohorts import build
from cohortgrid.export import to_html, to_markdown
from cohortgrid.models import Event
from cohortgrid.store import RunStore, input_hash


class SnapshotTests(unittest.TestCase):
    def test_last_calendar_month_closes_but_last_week_is_partial(self):
        # 9999-12-31 is a Friday. Its Sunday lies outside date's range.
        events = [Event("a", date.max)]
        week = build(events, grain="weekly")
        self.assertEqual(week.cohort_sizes, {"9999-12-27": 1})
        self.assertEqual([c.rate for c in week.cells], [None])
        month = build(events, grain="monthly")
        self.assertEqual(month.weighted, {0: 1.0})

    def test_only_the_cutoff_period_can_be_immature(self):
        for grain, start, last_day in [
            ("weekly", date.min, date(1, 1, 14)),
            ("monthly", date(2024, 1, 31), date(2024, 2, 29)),
            ("monthly", date(9999, 11, 30), date.max),
        ]:
            with self.subTest(grain=grain, start=start):
                events = [Event("a", start), Event("a", last_day)]
                before = build(events, grain=grain, observation_end=last_day - timedelta(days=1))
                self.assertEqual([c.rate for c in before.cells], [1.0, None])
                self.assertEqual(build(events, grain=grain).weighted, {0: 1.0, 1: 1.0})

    def test_later_signups_cannot_rewrite_a_snapshot(self):
        observed = [
            Event("a", date(2026, 1, 6), segment="free"),
            Event("a", date(2026, 1, 15), segment="pro"),
        ]
        future = [
            Event("a", date(2026, 2, 2), "signup", "pro"),
            Event("b", date(2026, 2, 3), "signup", "enterprise"),
        ]
        cutoff = date(2026, 1, 31)
        for grain in ("weekly", "monthly"):
            with self.subTest(grain=grain):
                report = build(reversed(observed + future), grain=grain, observation_end=cutoff)
                self.assertEqual(report, build(observed, grain=grain, observation_end=cutoff))
                self.assertEqual((report.users, report.events), (1, 2))
                self.assertEqual(list(report.segments), ["free"])
                self.assertEqual(report.weighted[0], 1.0)

    def test_cutoff_includes_its_day_and_excludes_the_next(self):
        cutoff = date(2026, 1, 11)
        events = [Event("a", cutoff), Event("b", date(2026, 1, 12))]
        report = build(events, observation_end=cutoff)
        self.assertEqual(report.cohort_sizes, {"2026-01-05": 1})
        self.assertEqual(report.weighted, {0: 1.0})
        empty = build(events, observation_end=date(2026, 1, 10))
        self.assertEqual((empty.users, empty.events), (0, 0))
        self.assertEqual(empty.cells, [])
        self.assertEqual(empty.segments, {})

    def test_empty_exports_explain_the_cutoff_without_tables(self):
        report = build([Event("a", date(2026, 1, 5))], observation_end=date(2026, 1, 4))
        for render, table in ((to_markdown, "| Cohort |"), (to_html, "<table")):
            with self.subTest(format=render.__name__):
                output = render(report)
                self.assertIn("No events on or before 2026-01-04.", output)
                self.assertNotIn(table, output)

    def test_html_dates_a_snapshot_with_only_an_immature_week(self):
        report = build([Event("a", date(2026, 1, 5))], observation_end=date(2026, 1, 6))
        output = to_html(report)
        self.assertIn("2026-01-06", output)
        self.assertIn("<table", output)
        self.assertIn("immature", output)

    def test_same_input_hash_keeps_distinct_snapshot_dates(self):
        events = [Event("a", date(2026, 1, 5))]
        cutoffs = [date(2026, 1, 4), date(2026, 1, 11)]
        store = RunStore(":memory:")
        self.addCleanup(store.close)
        for cutoff in cutoffs:
            store.record(events, build(events, observation_end=cutoff))
        rows = store.con.execute("SELECT run_hash, summary FROM runs").fetchall()
        self.assertEqual({digest for digest, _ in rows}, {input_hash(events)})
        self.assertCountEqual(
            [json.loads(summary)["observation_end"] for _, summary in rows],
            [cutoff.isoformat() for cutoff in cutoffs],
        )

    def test_store_keeps_json_parseable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "events.csv"
            source.write_text("user_id,date\na,2026-01-05\nb,2026-02-02\n", encoding="utf-8")
            stdout, stderr = io.StringIO(), io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                status = main([
                    "analyze", str(source), "--observation-end", "2026-01-11",
                    "--format", "json", "--store", str(root / "runs.db"),
                ])
            self.assertEqual(status, 0)
            self.assertEqual(json.loads(stdout.getvalue())["users"], 1)
            self.assertIn("run_hash=", stderr.getvalue())
