"""Keep ambiguous JSON rows and nested data out of reports and receipts."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path

from cohortgrid.cli import main
from cohortgrid.cohorts import build
from cohortgrid.ingest import IngestError, load, validate


class JsonStructureTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = Path(directory.name) / "events.json"

    def test_duplicate_keys_cannot_replace_a_user_or_an_entire_batch(self):
        event = '{"user_id":"a","date":"2026-01-05"}'
        for payload in (
            r'[{"user_id":"a","user\u005fid":"b","date":"2026-01-05"}]',
            '{"events":[],"events":[' + event + ']}',
            '[{"user_id":"a","date":"2026-01-05","date":"2026-01-06"}]',
        ):
            self.source.write_text(payload, encoding="utf-8")
            with self.subTest(payload=payload), self.assertRaisesRegex(IngestError, "duplicate JSON"):
                load(self.source)

    def test_zero_is_a_label_but_blank_or_null_still_uses_defaults(self):
        base = {"user_id": 1, "date": "2026-01-05"}
        rows = [
            {**base, "segment": 0, "event_type": 0},
            {**base, "segment": "0", "event_type": "0"},
            {**base, "segment": None, "event_type": " "},
            base,
        ]
        self.source.write_text(json.dumps({"events": rows}), encoding="utf-8")
        events, duplicates = load(self.source)
        self.assertEqual(duplicates, 2)
        self.assertEqual({(e.segment, e.event_type) for e in events}, {("0", "0"), ("all", "active")})

    def test_adjacent_decimal_ids_do_not_merge_before_retention_is_measured(self):
        # These two IDs would compare equal after conversion to binary floats.
        self.source.write_text("""[
            {"user_id":9007199254740992.0,"date":"2026-01-05"},
            {"user_id":9007199254740993.0,"date":"2026-01-05"},
            {"user_id":9007199254740993.00,"date":"2026-01-05"},
            {"user_id":"9007199254740993.0","date":"2026-01-12"}
        ]""", encoding="utf-8")
        events, duplicates = load(self.source)
        report = build(events, duplicates, observation_end=date(2026, 1, 18))
        self.assertEqual((report.users, duplicates, report.weighted[1]), (2, 1, 0.5))

    def test_high_precision_labels_and_equivalent_exponents(self):
        self.source.write_text("""{"events":[
            {"user_id":1e-400,"date":"2026-01-05","segment":0.10000000000000001,"event_type":1.50},
            {"user_id":10e-401,"date":"2026-01-05","segment":0.10000000000000001,"event_type":1.5},
            {"user_id":0.0,"date":"2026-01-05","segment":0.1,"event_type":1e2}
        ]}""", encoding="utf-8")
        events, duplicates = load(self.source)
        self.assertEqual(duplicates, 1)
        self.assertEqual({(e.user_id, e.segment, e.event_type) for e in events}, {
            ("1e-400", "0.10000000000000001", "1.5"), ("0.0", "0.1", "100.0"),
        })

    def test_extreme_exponents_do_not_expand_or_escape_as_tracebacks(self):
        for token in ("1e9999999999999999999999", "1e-9999999999999999999999", "1e400"):
            text = '[{"user_id":' + token + ',"date":"2026-01-05"}]'
            self.source.write_text(text, encoding="utf-8")
            with self.subTest(token=token), self.assertRaises(IngestError):
                load(self.source)

    def test_invalid_labels_are_reported_by_row_and_field(self):
        base = {"user_id": "a", "date": "2026-01-05"}
        for bad in (True, False, [], {}, ["private"], float("inf"), float("nan"), "\ud800"):
            with self.subTest(bad=bad), self.assertRaisesRegex(
                IngestError, "row 1: invalid segment.*row 2: invalid event_type"
            ):
                validate([{**base, "segment": bad}, {**base, "event_type": bad}])
        with self.assertRaisesRegex(IngestError, "invalid user_id"):
            validate([{**base, "user_id": "\udfff"}])

    def test_invalid_rows_never_become_output_or_create_a_receipt(self):
        store = self.source.with_suffix(".db")
        for field in ("segment", "event_type", "date"):
            event = {"user_id": "a", "date": "2026-01-05", field: {"id": "private-user"}}
            self.source.write_text(json.dumps([event]), encoding="utf-8")
            for command in (
                ["analyze", str(self.source), "--store", str(store), "--format", "html"],
                ["compare", str(self.source), "--before", "2026-01-11", "--after", "2026-01-18"],
            ):
                out, err = io.StringIO(), io.StringIO()
                with self.subTest(field=field, command=command[0]):
                    with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as exc:
                        main(command)
                    self.assertEqual(exc.exception.code, 2)
                    self.assertEqual(out.getvalue(), "")
                    self.assertIn("row 1: invalid " + field, err.getvalue())
                    self.assertNotIn("private-user", err.getvalue())
                    self.assertFalse(store.exists())

    def test_excessive_nesting_gives_an_import_error(self):
        self.source.write_text("[" * 5000 + "]" * 5000, encoding="utf-8")
        # Some Python versions decode this depth and reject the first row.
        # Others hit the decoder's recursion limit. Both must be import errors.
        with self.assertRaises(IngestError):
            load(self.source)
