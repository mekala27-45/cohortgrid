import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path

from cohortgrid.cli import main
from cohortgrid.ingest import IngestError, load, validate


class IngestTests(unittest.TestCase):
    def test_invalid_ids_cannot_merge_with_literal_user_names(self):
        real = {"user_id": "None", "date": "2026-02-08"}
        for value in (None, True, False, [], {}, float("nan"), float("inf")):
            with self.subTest(value=value), self.assertRaisesRegex(IngestError, "row 2: .*user_id"):
                validate([real, {**real, "user_id": value}])

    def test_full_timestamp_is_checked_before_taking_its_local_date(self):
        for suffix in (
            "garbage", "T25:00", "T10:09:00+24:00", "T12:00Zextra",
            "T10:09+00:90", "T10:09-0360", "T10:09+10:00:60.5", "T1009-053099",
        ):
            with self.subTest(suffix=suffix), self.assertRaisesRegex(IngestError, "row 1: invalid date"):
                validate([{"user_id": 0, "timestamp": "2026-02-08" + suffix}])

        events, duplicates = validate(iter([
            {"user_id": 0, "timestamp": "2026-02-08T00:30:00+09:00"},
            {"user_id": 0, "timestamp": "2026-02-08T00:30:00+0959"},
            {"user_id": 0, "timestamp": "2026-02-08T00:30:00-03:59:59.5"},
            {"user_id": "0", "date": "2026-02-08T23:59:59.900-05:00"},
            {"user_id": "None", "day": "2026-02-08T10:00Z"},
        ]))
        self.assertEqual(duplicates, 3)
        self.assertEqual([e.user_id for e in events], ["0", "None"])
        self.assertEqual({e.day for e in events}, {date(2026, 2, 8)})

    def test_json_requires_an_event_list_and_reports_bad_rows_together(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "events.json"
            for payload in (None, 4, {}, {"events": {}}, {"events": "x"}):
                source.write_text(json.dumps(payload), encoding="utf-8")
                with self.subTest(payload=payload), self.assertRaises(IngestError):
                    load(source)
            source.write_text('{"events":[null, 42, []]}', encoding="utf-8")
            with self.assertRaisesRegex(IngestError, "row 1: .*row 2: .*row 3: "):
                load(source)

    def test_csv_rejects_a_valid_date_prefix_with_a_broken_time(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "events.csv"
            source.write_text("user_id,date\na,2026-02-08\nb,2026-02-09T19:60\n", encoding="utf-8")
            with self.assertRaisesRegex(IngestError, "row 2: invalid date"):
                load(source)

    def test_invalid_input_cannot_write_a_report_or_run_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "events.json"
            ledger = Path(directory) / "runs.db"
            for user, cutoff, message in [
                (None, "2026-02-08", "row 1: missing user_id"),
                ("a", "2026-02-30", "--observation-end must be a valid ISO date"),
            ]:
                source.write_text(json.dumps([{"user_id": user, "date": "2026-02-08"}]))
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as exit_:
                    main(["analyze", str(source), "--store", str(ledger),
                          "--format", "json", "--observation-end", cutoff])
                self.assertEqual(exit_.exception.code, 2)
                self.assertEqual(out.getvalue(), "")
                self.assertIn(message, err.getvalue())
                self.assertNotIn("Traceback", err.getvalue())
                self.assertFalse(ledger.exists())
