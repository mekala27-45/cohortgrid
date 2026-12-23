"""Invalid settings must not yield a successful but incomplete analysis."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path
from unittest.mock import patch

from cohortgrid.cli import main
from cohortgrid.cohorts import build
from cohortgrid.compare import compare
from cohortgrid.models import Event
from cohortgrid.store import RunStore, StoreError


class AnalysisOptionsTests(unittest.TestCase):
    def test_invalid_options_are_rejected_before_reading_events(self):
        before, after = date(2026, 1, 4), date(2026, 1, 11)
        event = Event("one", after)
        for options in (
            {"grain": "daily"}, {"max_periods": 0}, {"max_periods": -1},
            {"max_periods": False}, {"max_periods": True}, {"max_periods": 1.5},
            {"max_periods": "2"}, {"max_periods": None},
        ):
            with self.subTest(options=options):
                field = next(iter(options))
                for source in ([], [event]):
                    with self.assertRaisesRegex(ValueError, field):
                        build(source, observation_end=before, **options)
                for analyze in (build, lambda rows, **kw: compare(rows, before, after, **kw)):
                    events = iter([event])
                    with self.assertRaisesRegex(ValueError, field):
                        analyze(events, **options)
                    self.assertEqual(list(events), [event])

    def test_one_period_keeps_signup_and_valid_empty_cutoffs(self):
        event = Event("one", date(2026, 1, 5))
        for grain in ("weekly", "monthly"):
            with self.subTest(grain=grain):
                report = build([event], grain=grain, max_periods=1, observation_end=date(2026, 3, 31))
                self.assertEqual(report.weighted, {0: 1.0})
                self.assertEqual(len(report.cells), 1)
                empty = build([event], grain=grain, max_periods=1, observation_end=date(2026, 1, 1))
                self.assertEqual(empty.cells, [])

    def test_blank_store_path_never_opens_a_database(self):
        with patch("cohortgrid.store._driver", side_effect=AssertionError) as driver:
            for path in ("", " \t "):
                with self.subTest(path=path), self.assertRaisesRegex(StoreError, "path"):
                    RunStore(path)
            driver.assert_not_called()

    def test_cli_distinguishes_blank_omitted_and_explicit_memory_store(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "events.csv"
            source.write_text("user_id,date\nprivate-user,2026-01-05\n", encoding="utf-8")
            args = ["analyze", str(source), "--format", "json"]
            for path in ("", "  "):
                stdout, stderr = io.StringIO(), io.StringIO()
                with self.subTest(path=path), redirect_stdout(stdout), redirect_stderr(stderr):
                    with self.assertRaises(SystemExit) as error:
                        main([*args, "--store", path])
                    self.assertEqual(error.exception.code, 2)
                    self.assertEqual(stdout.getvalue(), "")
                    self.assertIn("path", stderr.getvalue())
                    for token in ("run_hash=", "private-user", "Traceback"):
                        self.assertNotIn(token, stderr.getvalue())
            for extra in ([], ["--store", ":memory:"], ["--store", str(source.with_name("my runs.db"))]):
                stdout, stderr = io.StringIO(), io.StringIO()
                with self.subTest(extra=extra), redirect_stdout(stdout), redirect_stderr(stderr):
                    self.assertEqual(main(args + extra), 0)
                    self.assertEqual(json.loads(stdout.getvalue())["users"], 1)
                    self.assertEqual("run_hash=" in stderr.getvalue(), bool(extra))
            self.assertTrue(source.with_name("my runs.db").is_file())
