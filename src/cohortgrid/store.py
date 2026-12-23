import hashlib
import json
import sqlite3

from .models import event_order


class StoreError(Exception):
    """A run receipt could not be stored."""


def _driver(path):
    # SQLite history can predate the installation of DuckDB. The filename
    # alone cannot identify the engine that created it.
    header = None
    if path != ":memory:":
        try:
            with open(path, "rb") as stream:
                header = stream.read(16)
        except FileNotFoundError:
            pass
        except OSError as exc:
            raise StoreError("cannot read run store") from exc
        if header in (b"", b"SQLite format 3\x00"):
            return sqlite3

    try:
        import duckdb
    except ImportError as exc:
        if isinstance(exc, ModuleNotFoundError) and exc.name == "duckdb":
            if header is None:
                return sqlite3
            raise StoreError("existing run store is not SQLite and DuckDB is unavailable") from exc
        raise StoreError("cannot load DuckDB for the run store") from exc
    return duckdb


def input_hash(events):
    # The receipt identifies the source independently of the reporting options.
    payload = "\n".join(
        f"{e.user_id}|{e.day}|{e.event_type}|{e.segment}"
        for e in sorted(events, key=event_order)
    )
    return hashlib.sha256(payload.encode()).hexdigest()


class RunStore:
    """Stores run hashes and aggregate metrics only. Raw user ids never persist."""

    def __init__(self, path):
        self.path = str(path)
        if not self.path.strip():
            raise StoreError("run store path cannot be blank")
        driver = _driver(self.path)
        self.backend = "sqlite" if driver is sqlite3 else "duckdb"
        self._errors = (driver.Error, OSError)
        try:
            self.con = driver.connect(self.path)
        except self._errors as exc:
            raise StoreError(f"cannot open {self.backend} run store") from exc
        try:
            self.con.execute(
                "CREATE TABLE IF NOT EXISTS runs (run_hash VARCHAR, grain VARCHAR, "
                "users INTEGER, events INTEGER, summary VARCHAR)"
            )
        except self._errors as exc:
            self.close()
            raise StoreError("cannot initialize runs table in run store") from exc

    def record(self, events, report):
        h = input_hash(events)
        summary = json.dumps({
            "observation_end": report.observation_end.isoformat(),
            "weighted": report.weighted,
            "flags": report.flags,
            "cohort_sizes": report.cohort_sizes,
        }, sort_keys=True)
        target = "INTO runs (run_hash, grain, users, events, summary) VALUES (?, ?, ?, ?, ?)"
        values = (h, report.grain, report.users, report.events, summary)
        try:
            if self.backend == "sqlite":
                # Override table-level REPLACE/IGNORE. A failed or skipped append
                # must roll back instead of producing a receipt for a lost run.
                with self.con:
                    cursor = self.con.execute("INSERT OR ABORT " + target, values)
                    if cursor.rowcount != 1:
                        raise StoreError("run store did not append a row")
            else:
                self.con.execute("INSERT " + target, values)
                self.con.commit()
        except self._errors as exc:
            raise StoreError("cannot write run store. Check the runs table and write access") from exc
        return h

    def count(self):
        return self.con.execute("SELECT COUNT(*) FROM runs").fetchone()[0]

    def close(self):
        try:
            self.con.close()
        except self._errors as exc:
            raise StoreError("cannot close run store") from exc
