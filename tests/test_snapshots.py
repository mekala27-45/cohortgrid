"""Regression tests for historical cohorts and machine-readable exports."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path

from cohortgrid.cli import main
from cohortgrid.cohorts import build
from cohortgrid.models import Event


class SnapshotTests(unittest.TestCase):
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
