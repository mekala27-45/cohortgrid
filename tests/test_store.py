"""Run history must survive changes in column order and installed drivers."""

import io
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import Mock, patch

from cohortgrid.cli import main
from cohortgrid.ingest import load
from cohortgrid.store import input_hash


class StoreTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / "events.csv"
        self.source.write_text(
            "user_id,date\nprivate-id,2026-01-05\nprivate-id,2026-01-12\n", encoding="utf-8"
        )
        self.path = self.root / "runs.duckdb"

    def analyze(self, path, *, fails=False):
        stdout, stderr = io.StringIO(), io.StringIO()
        args = ["analyze", str(self.source), "--format", "json", "--store", str(path)]
        with redirect_stdout(stdout), redirect_stderr(stderr):
            if fails:
                with self.assertRaises(SystemExit) as error:
                    main(args)
                self.assertEqual(error.exception.code, 2)
            else:
                self.assertEqual(main(args), 0)
        message = stderr.getvalue()
        if fails:
            self.assertEqual(stdout.getvalue(), "")
            self.assertIn("run store", message)
            for token in ("Traceback", "run_hash=", "private-id", str(path)):
                self.assertNotIn(token, message)
        else:
            self.assertEqual(json.loads(stdout.getvalue())["users"], 1)
        return message

    def check_reordered_table(self, driver, backend):
        with closing(driver.connect(str(self.path))) as con:
            con.execute(
                "CREATE TABLE runs (grain TEXT, run_hash TEXT, events INTEGER, users INTEGER, "
                "summary TEXT, origin TEXT DEFAULT 'local')"
            )
            con.execute("INSERT INTO runs (run_hash) VALUES ('previous')")
            con.commit()
        digest = input_hash(load(self.source)[0])
        self.assertIn(f"run_hash={digest} backend={backend}", self.analyze(self.path))
        with closing(driver.connect(str(self.path))) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM runs").fetchone(), (2,))
            row = con.execute(
                "SELECT run_hash, grain, users, events, origin, summary FROM runs "
                "WHERE run_hash <> 'previous'"
            ).fetchone()
        self.assertEqual(row[:5], (digest, "weekly", 1, 2, "local"))
        self.assertNotIn("private-id", row[5])
        self.assertEqual(json.loads(row[5])["observation_end"], "2026-01-12")

    def test_sqlite_uses_column_names_even_with_a_duckdb_suffix(self):
        self.check_reordered_table(sqlite3, "sqlite")

    @unittest.skipUnless(find_spec("duckdb"), "requires DuckDB")
    def test_duckdb_uses_column_names_and_requires_its_driver_to_reopen(self):
        import duckdb

        self.check_reordered_table(duckdb, "duckdb")
        before = self.path.read_bytes()
        with patch.dict(sys.modules, {"duckdb": None}):
            self.assertIn("DuckDB is unavailable", self.analyze(self.path, fails=True))
        self.assertEqual(self.path.read_bytes(), before)

    def test_missing_driver_creates_reusable_sqlite_history(self):
        with patch.dict(sys.modules, {"duckdb": None}):
            self.assertIn("backend=sqlite", self.analyze(self.path))
        self.assertIn("backend=sqlite", self.analyze(self.path))
        with closing(sqlite3.connect(self.path)) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM runs").fetchone(), (2,))

    def test_no_write_to_an_unrelated_five_column_table(self):
        with closing(sqlite3.connect(self.path)) as con:
            con.execute("CREATE TABLE runs (a TEXT, b TEXT, c INTEGER, d INTEGER, e TEXT)")
        self.analyze(self.path, fails=True)
        with closing(sqlite3.connect(self.path)) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM runs").fetchone(), (0,))

    def test_sqlite_conflict_policies_cannot_discard_snapshots_silently(self):
        for policy in ("REPLACE", "IGNORE"):
            with self.subTest(policy=policy):
                path = self.root / f"{policy}.db"
                with closing(sqlite3.connect(path)) as con:
                    con.execute(
                        f"CREATE TABLE runs (run_hash TEXT UNIQUE ON CONFLICT {policy}, "
                        "grain TEXT, users INTEGER, events INTEGER, summary TEXT)"
                    )
                    con.execute(
                        "INSERT INTO runs (run_hash, summary) VALUES (?, 'earlier')",
                        (input_hash(load(self.source)[0]),),
                    )
                    con.commit()
                self.analyze(path, fails=True)
                with closing(sqlite3.connect(path)) as con:
                    self.assertEqual(con.execute("SELECT summary FROM runs").fetchall(), [("earlier",)])

    def test_sqlite_skipped_insert_has_no_receipt_and_rolls_back(self):
        with closing(sqlite3.connect(self.path)) as con:
            con.executescript("""
                CREATE TABLE runs (run_hash TEXT, grain TEXT, users INTEGER, events INTEGER, summary TEXT);
                CREATE TABLE attempts (grain TEXT);
                CREATE TRIGGER skip_run BEFORE INSERT ON runs BEGIN
                    INSERT INTO attempts VALUES (NEW.grain);
                    SELECT RAISE(IGNORE);
                END;
            """)
        self.analyze(self.path, fails=True)
        with closing(sqlite3.connect(self.path)) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM attempts").fetchone(), (0,))

    def test_directory_and_invalid_file_fail_without_clobbering_data(self):
        self.analyze(self.root, fails=True)
        data = b"private-id,not a database\n"
        self.path.write_bytes(data)
        self.analyze(self.path, fails=True)
        self.assertEqual(self.path.read_bytes(), data)

    def test_duckdb_connection_error_does_not_create_a_sqlite_file(self):
        driver = Mock(Error=OSError)
        driver.connect.side_effect = OSError("private-id")
        with patch.dict(sys.modules, {"duckdb": driver}), patch.object(sqlite3, "connect") as fallback:
            self.analyze(self.path, fails=True)
            driver.connect.assert_called_once()
            fallback.assert_not_called()
        self.assertFalse(self.path.exists())
