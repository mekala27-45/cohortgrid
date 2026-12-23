"""Matched activity is a joint count, not a difference of two totals."""

import csv
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from cohortgrid.cli import main
from cohortgrid.cohorts import build
from cohortgrid.export import to_json
from cohortgrid.models import Event
from cohortgrid.period_changes import changes_csv, transitions_csv


START = date(2026, 1, 5)
END = date(2026, 1, 25)


def sample(second):
    users = ["private-" + name for name in "abcd"]
    rows = [Event(u, START, "signup") for u in users]
    for week, indices in [(1, [0, 1]), (2, second)]:
        rows.extend(Event(users[i], START + timedelta(weeks=week)) for i in indices)
    return rows


class TransitionTests(unittest.TestCase):
    def test_equal_rates_can_hide_users_moving_in_both_directions(self):
        stable = build(sample([0, 1]), observation_end=END, transitions=True)
        swapped = build(sample([1, 2]), observation_end=END, transitions=True)
        self.assertEqual(changes_csv(stable), changes_csv(swapped))
        self.assertEqual(to_json(stable), to_json(swapped))
        self.assertEqual(transitions_csv(stable).splitlines()[-1], "2026-01-25,weekly,1,2,4,2,0,0,2")
        self.assertEqual(transitions_csv(swapped).splitlines()[-1], "2026-01-25,weekly,1,2,4,1,1,1,1")
        self.assertNotIn("private-", repr(swapped) + transitions_csv(swapped))
        with self.assertRaisesRegex(ValueError, "transitions=True"):
            transitions_csv(build(sample([1, 2]), observation_end=END))

    def test_match_only_completed_cohorts_and_count_users_once(self):
        rows = sample([1, 2])
        rows.extend([rows[-1], Event("recent", START + timedelta(weeks=1), "signup")])
        report = build(reversed(rows), observation_end=END, transitions=True)
        pairs = list(csv.DictReader(StringIO(transitions_csv(report))))
        self.assertEqual([row["matched_eligible"] for row in pairs], ["5", "4", "4"])
        self.assertEqual([row["both"] for row in pairs], ["2", "2", "1"])
        earlier = build(rows, observation_end=END - timedelta(days=1), transitions=True)
        self.assertEqual(len(transitions_csv(earlier).splitlines()), 2)

    def test_monthly_empty_and_zero_cells_are_different(self):
        rows = [Event("a", date(2024, 1, 31), "signup")]
        empty = build(rows, grain="monthly", observation_end=date(2024, 2, 28), transitions=True)
        self.assertEqual(len(transitions_csv(empty).splitlines()), 1)
        complete = build(rows, grain="monthly", observation_end=date(2024, 3, 31), transitions=True)
        self.assertEqual(transitions_csv(complete).splitlines()[-1], "2024-03-31,monthly,1,2,1,0,0,0,1")

    def test_cli_and_store(self):
        with TemporaryDirectory() as tmp:
            path, db = Path(tmp) / "events.csv", Path(tmp) / "runs.db"
            path.write_text("user_id,date\nprivate-user,2026-01-05\n", encoding="utf-8")
            args = ["analyze", str(path), "--format", "transitions-csv",
                    "--observation-end", "2026-01-18", "--store", str(db)]
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc:
                main([*args, "--intervals"])
            self.assertEqual(exc.exception.code, 2)
            self.assertFalse(db.exists())
            out = StringIO()
            with redirect_stdout(out), redirect_stderr(StringIO()):
                self.assertEqual(main(args), 0)
            self.assertTrue(db.exists())
            self.assertEqual(out.getvalue().splitlines(), [
                "cutoff,grain,baseline,target,matched_eligible,both,earlier_only,later_only,neither",
                "2026-01-18,weekly,0,1,1,0,1,0,0",
            ])
