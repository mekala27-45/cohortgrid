"""Check CSV boundaries before events reach a report or its run store."""

import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path

from cohortgrid.cli import main
from cohortgrid.cohorts import build
from cohortgrid.ingest import IngestError, load


class CsvStructureTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = Path(directory.name) / "events.csv"

    def write_csv(self, text):
        self.source.write_bytes(text.encode("utf-8"))

    def test_unclosed_quote_cannot_absorb_user_ids_into_a_segment(self):
        self.write_csv(
            "user_id,date,event_type,segment\n"
            "a,2026-01-05,signup,pro\n"
            'b,2026-01-05,signup,"free\n'
            "private-user-id,2026-01-05,signup,pro\n"
            "a,2026-01-12,active,pro\n"
        )
        for fmt in ("json", "markdown", "html"):
            with self.subTest(fmt=fmt):
                store = self.source.with_suffix("." + fmt + ".db")
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as exc:
                    main([
                        "analyze", str(self.source), "--format", fmt, "--intervals",
                        "--observation-end", "2026-01-18", "--store", str(store),
                    ])
                self.assertEqual(exc.exception.code, 2)
                self.assertEqual(out.getvalue(), "")
                self.assertIn("invalid CSV near line 5", err.getvalue())
                self.assertNotIn("private-user-id", err.getvalue())
                self.assertNotIn("Traceback", err.getvalue())
                self.assertFalse(store.exists())

    def test_duplicate_headers_cannot_merge_users(self):
        self.write_csv(
            "user_id,date,user_id\n"
            "a,2026-01-05,company\n"
            "b,2026-01-05,company\n"
            "a,2026-01-12,company\n"
        )
        with self.assertRaisesRegex(IngestError, "duplicate CSV column"):
            load(self.source)

    def test_surplus_fields_are_not_discarded(self):
        self.write_csv("user_id,date\na,2026-01-05\nb,2026-01-05,extra\n")
        with self.assertRaisesRegex(IngestError, "extra CSV fields on line 3"):
            load(self.source)

    def test_malformed_closing_quote_does_not_become_a_label(self):
        self.write_csv('user_id,date,segment\na,2026-01-05,"trial"junk\n')
        with self.assertRaisesRegex(IngestError, "invalid CSV near line 2"):
            load(self.source)

    def test_quoted_commas_quotes_and_newlines_stay_in_one_field(self):
        self.write_csv(
            "user_id,date,event_type,segment\n"
            'a,2026-01-05,signup,"Team, ""North""\nEast"\n'
            "b,2026-01-05,signup,free\n"
            "a,2026-01-12,active,pro\n"
        )
        events, duplicates = load(self.source)
        self.assertEqual((len(events), duplicates), (3, 0))
        report = build(events, observation_end=date(2026, 1, 18))
        self.assertEqual(report.users, 2)
        self.assertEqual(report.weighted[1], 0.5)
        self.assertEqual(report.segments['Team, "North"\nEast'][1], 1.0)

    def test_two_columns_with_and_without_a_utf8_byte_order_mark(self):
        for prefix in ("", "\ufeff"):
            with self.subTest(bom=bool(prefix)):
                self.write_csv(prefix + "user_id,date\r\na,2026-01-05\r\nb,2026-01-05\r\n")
                events, duplicates = load(self.source)
                self.assertEqual(duplicates, 0)
                self.assertEqual([event.user_id for event in events], ["a", "b"])
                for event in events:
                    self.assertEqual((event.event_type, event.segment), ("active", "all"))
