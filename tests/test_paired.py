"""Check paired change bounds against independent reference values and real exports."""

import csv
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from cohortgrid.cli import main
from cohortgrid.cohorts import build
from cohortgrid.intervals import paired_interval
from cohortgrid.models import Event
from cohortgrid.period_changes import changes_csv, paired_csv, transitions_csv


def rows(output):
    return list(csv.DictReader(StringIO(output)))


class PairedIntervalTests(unittest.TestCase):
    def test_reference_values_and_time_reversal(self):
        # Independent high-precision roots of the binomial likelihood ratio.
        for n, lost, gained, lower, upper in [
            (94, 13, 0, -0.2642464077068374, -0.01033111372769049),
            (94, 7, 7, -0.1609894398594066, 0.1609894398594066),
            (94, 1, 0, -0.07590789828165235, 0.04549799920555320),
            (4, 1, 1, -0.8845038806862057, 0.8845038806862057),
            (1, 0, 0, -0.9875, 0.9875),
            (1, 1, 0, -1.0, 0.975),
        ]:
            with self.subTest(n=n, lost=lost, gained=gained):
                result = paired_interval(lost, gained, n)
                self.assertEqual(result.within_change, (gained - lost) / n)
                self.assertAlmostEqual(result.lower, lower, places=13)
                self.assertAlmostEqual(result.upper, upper, places=13)
                reverse = paired_interval(gained, lost, n)
                self.assertEqual(reverse.lower, -result.upper)
                self.assertEqual(reverse.upper, -result.lower)

    def test_invalid_or_inconsistent_counts(self):
        for args in [(0, 0, 0), (-1, 0, 1), (0, -1, 1), (1, 2, 2),
                     (True, 0, 2), (0, 1.0, 2), (0, 0, False)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                paired_interval(*args)

    def test_overlap_matters_even_when_the_rates_are_equal(self):
        start = date(2026, 1, 5)
        def report(second):
            events = [Event(user, start, "signup") for user in "abcd"]
            events += [Event(user, start + timedelta(weeks=1)) for user in "ab"]
            events += [Event(user, start + timedelta(weeks=2)) for user in second]
            events += [Event("newer", start + timedelta(weeks=1), "signup")]
            return build(reversed(events), observation_end=date(2026, 1, 25), transitions=True)

        stable, switched = report("ab"), report("bcc")
        self.assertEqual(changes_csv(stable), changes_csv(switched))
        first, last = [rows(paired_csv(r))[-1] for r in (stable, switched)]
        self.assertEqual(first["matched_eligible"], "4")
        self.assertEqual(last["later_only"], "1")
        self.assertEqual(first["within_change"], last["within_change"])
        self.assertLess(float(first["upper_95"]), float(last["upper_95"]))
        self.assertGreater(float(first["upper_95"]), 0)
        self.assertNotIn("newer", paired_csv(switched))
        self.assertEqual([list(r.values())[:9] for r in rows(paired_csv(switched))],
                         [list(r.values()) for r in rows(transitions_csv(switched))])

    def test_requires_joint_counts_and_omits_immature_pairs(self):
        events = [Event("x", date(2024, 1, 31))]
        with self.assertRaisesRegex(ValueError, "transitions=True"):
            paired_csv(build(events))
        for day, count in [(28, 0), (29, 1)]:
            report = build(events, grain="monthly", observation_end=date(2024, 2, day),
                           transitions=True)
            self.assertEqual(len(rows(paired_csv(report))), count)

    def test_demo_and_file_input(self):
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["demo", "--format", "paired-csv"]), 0)
        pair = rows(output.getvalue())[2]
        self.assertEqual((pair["baseline"], pair["target"], pair["matched_eligible"]), ("1", "2", "94"))
        self.assertAlmostEqual(float(pair["within_change"]), -13 / 94)
        self.assertAlmostEqual(float(pair["upper_95"]), -0.01033111372769049)

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.csv"
            path.write_text("user_id,date\nprivate-user,2026-01-05\n", encoding="utf-8")
            args = ["analyze", str(path), "--format", "paired-csv", "--observation-end", "2026-01-18"]
            output = StringIO()
            with redirect_stdout(output):
                self.assertEqual(main(args), 0)
            self.assertEqual(float(rows(output.getvalue())[0]["within_change"]), -1)
            self.assertNotIn("private-user", output.getvalue())
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc:
                main([*args, "--intervals"])
            self.assertEqual(exc.exception.code, 2)
