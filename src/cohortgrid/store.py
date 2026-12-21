import hashlib
import json
import sqlite3

from .models import event_order


def input_hash(events):
    # The receipt identifies the source independently of the reporting options.
    payload = "\n".join(
        f"{e.user_id}|{e.day}|{e.event_type}|{e.segment}"
        for e in sorted(events, key=event_order)
    )
    return hashlib.sha256(payload.encode()).hexdigest()

class RunStore:
    """Stores run hashes and aggregate metrics only. Raw user ids never persist."""
    def __init__(self,path):
        self.path=str(path); self.backend="sqlite"
        try:
            import duckdb
            self.con=duckdb.connect(self.path); self.backend="duckdb"
        except Exception:
            self.con=sqlite3.connect(self.path)
        self.con.execute("CREATE TABLE IF NOT EXISTS runs (run_hash VARCHAR, grain VARCHAR, users INTEGER, events INTEGER, summary VARCHAR)")
    def record(self,events,report):
        h = input_hash(events)
        summary = json.dumps({
            "observation_end": report.observation_end.isoformat(),
            "weighted": report.weighted,
            "flags": report.flags,
            "cohort_sizes": report.cohort_sizes,
        }, sort_keys=True)
        self.con.execute("INSERT INTO runs VALUES (?,?,?,?,?)",(h,report.grain,report.users,report.events,summary))
        if hasattr(self.con,"commit"): self.con.commit()
        return h
    def count(self): return self.con.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
    def close(self): self.con.close()
