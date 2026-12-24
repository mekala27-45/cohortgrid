"""Comparison receipts must preserve the report and the original run history."""

import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from datetime import datetime, timedelta
from importlib.util import find_spec
from pathlib import Path

from cohortgrid.cli import main
from cohortgrid.ingest import load
from cohortgrid.store import input_hash


DATES = ["--before", "2026-01-11", "--after", "2026-01-18"]


class ComparisonHistoryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "history.duckdb"
        self.source = self.root / "private-source.csv"
        self.source.write_text(
            "user_id,date,segment\nprivate-id,2026-01-05,private-plan\n"
            "private-id,2026-01-12,private-plan\nprivate-later,2026-02-01,private-plan\n",
            encoding="utf-8",
        )

    def invoke(self, *args, fails=False):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            if fails:
                with self.assertRaises(SystemExit) as error:
                    main(list(args))
                self.assertEqual(error.exception.code, 2)
                self.assertEqual(out.getvalue(), "")
                self.assertNotIn("run_hash=", err.getvalue())
            else:
                self.assertEqual(main(list(args)), 0)
        self.assertNotIn("private-", err.getvalue())
        return out.getvalue(), err.getvalue()

    def check_history(self, driver, backend):
        with closing(driver.connect(str(self.path))) as con:
            con.execute(
                "CREATE TABLE comparisons (summary TEXT, origin TEXT DEFAULT 'local', "
                "after_date TEXT, recorded_at TEXT, before_date TEXT, grain TEXT, run_hash TEXT)"
            )
            con.commit()
        store = ["--store", str(self.path)]
        args = ["compare", str(self.source), *DATES, "--format", "json"]
        expected, _ = self.invoke(*args)
        digest = input_hash(load(self.source)[0])
        receipt = f"run_hash={digest} backend={backend}"
        relative = ["compare", str(self.source), "--lookback-days", "7",
                    "--after", "2026-01-18", "--format", "json"]
        for command in (args, relative):
            output, message = self.invoke(*command, *store)
            self.assertEqual(output, expected)
            self.assertEqual(message.strip(), receipt)
        self.assertEqual(self.invoke("analyze", str(self.source), *store)[1].strip(), receipt)
        with closing(driver.connect(str(self.path))) as con:
            self.assertEqual(con.execute("SELECT run_hash FROM runs").fetchall(), [(digest,)])
            rows = con.execute(
                "SELECT run_hash, grain, before_date, after_date, origin, recorded_at, summary "
                "FROM comparisons"
            ).fetchall()
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(row[:5], (digest, "weekly", "2026-01-11", "2026-01-18", "local"))
            self.assertEqual(datetime.fromisoformat(row[5]).utcoffset(), timedelta(0))
            self.assertNotIn("private-", row[6])
            self.assertEqual(json.loads(row[6]), json.loads(expected))

    def test_sqlite_keeps_comparisons_separate_from_runs(self):
        self.check_history(sqlite3, "sqlite")

    @unittest.skipUnless(find_spec("duckdb"), "requires DuckDB")
    def test_duckdb_keeps_comparisons_separate_from_runs(self):
        import duckdb

        self.check_history(duckdb, "duckdb")

    def test_demo_saves_json_even_for_an_empty_monthly_html_report(self):
        self.path.touch()
        args = ["compare", "--demo", *DATES, "--grain", "monthly"]
        html, _ = self.invoke(*args, "--format", "html", "--store", str(self.path))
        self.assertEqual(html, self.invoke(*args, "--format", "html")[0])
        with closing(sqlite3.connect(self.path)) as con:
            summary, = con.execute("SELECT summary FROM comparisons").fetchone()
        self.assertEqual(json.loads(summary), json.loads(self.invoke(*args, "--format", "json")[0]))
        self.assertEqual(json.loads(summary)["periods"], [])

    def test_invalid_input_never_creates_the_store(self):
        self.source.write_text("user_id,date\nprivate-id,bad-date\n", encoding="utf-8")
        _, err = self.invoke("compare", str(self.source), *DATES, "--store", str(self.path), fails=True)
        self.assertIn("invalid date", err)
        self.assertFalse(self.path.exists())

    def test_sqlite_conflict_cannot_overwrite_or_silently_skip_a_comparison(self):
        for policy in ("REPLACE", "IGNORE"):
            with self.subTest(policy=policy):
                path = self.root / f"{policy}.db"
                with closing(sqlite3.connect(path)) as con:
                    con.execute(
                        f"CREATE TABLE comparisons (run_hash TEXT UNIQUE ON CONFLICT {policy}, "
                        "grain TEXT, before_date TEXT, after_date TEXT, recorded_at TEXT, summary TEXT)"
                    )
                    con.execute("INSERT INTO comparisons (run_hash, summary) VALUES (?, 'earlier')",
                                (input_hash(load(self.source)[0]),))
                    con.commit()
                _, err = self.invoke("compare", str(self.source), *DATES,
                                     "--store", str(path), fails=True)
                self.assertIn("--store:", err)
                with closing(sqlite3.connect(path)) as con:
                    rows = con.execute("SELECT summary FROM comparisons").fetchall()
                self.assertEqual(rows, [("earlier",)])
