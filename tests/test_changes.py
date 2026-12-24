import csv
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from cohortgrid.period_changes import changes_csv, compare_periods, paired_csv
from cohortgrid.cli import main
from cohortgrid.cohorts import build
from cohortgrid.models import Event


HEADER = (
    "cutoff,grain,baseline,target,baseline_eligible,baseline_retained,matched_eligible,"
    "matched_baseline_retained,target_retained,matched_cohorts,weighted_change,mix_change,"
    "within_change\n"
)
START = date(2026, 1, 5)


def cohort(week, size, returns):
    start = START + timedelta(weeks=week)
    users = [f"{week}-{i}" for i in range(size)]
    events = [Event(user, start, "signup") for user in users]
    for age, count in returns.items():
        events.extend(Event(user, start + timedelta(weeks=age)) for user in users[:count])
    return events


class PeriodChangeTests(unittest.TestCase):
    def test_exact_drop_agrees_with_paired_counts_and_flag(self):
        report = build(cohort(0, 12, {1: 8, 2: 5}), observation_end=date(2026, 1, 25),
                       transitions=True)
        change = compare_periods(report, 1, 2)
        self.assertIn(2, [f["period_index"] for f in report.flags if f["kind"] == "sharp_drop"])
        self.assertEqual(change.weighted_change, -0.25)
        self.assertEqual(change.within_change, -0.25)
        for export in (changes_csv, paired_csv):
            row = next(r for r in csv.DictReader(StringIO(export(report)))
                       if (r["baseline"], r["target"]) == ("1", "2"))
            self.assertEqual(float(row["within_change"]), -0.25)

    def test_exact_drop_due_to_mix_alone(self):
        # P1 is 7/20 overall and 1/10 for the only cohort that finished P2.
        events = cohort(0, 10, {1: 1, 2: 1}) + cohort(1, 10, {1: 6})
        change = compare_periods(build(events, observation_end=date(2026, 1, 25)), 1, 2)
        self.assertEqual(change.mix_change, -0.25)
        self.assertEqual(change.weighted_change, -0.25)
        self.assertEqual(change.within_change, 0)

    def test_flat_weighted_rate_can_hide_a_drop(self):
        events = cohort(0, 4, {1: 3, 2: 2}) + cohort(1, 2, {})
        report = build(events, observation_end=date(2026, 1, 25))
        result = compare_periods(report, 1, 2)
        self.assertEqual((result.baseline_retained, result.baseline_eligible), (3, 6))
        self.assertEqual((result.matched_baseline_retained, result.matched_eligible), (3, 4))
        self.assertEqual((result.target_retained, result.matched_cohorts), (2, 1))
        self.assertEqual(result.weighted_change, 0)
        self.assertEqual(result.mix_change, 0.25)
        self.assertEqual(result.within_change, -0.25)

    def test_nonadjacent_ages_pool_counts_across_matched_cohorts(self):
        events = cohort(0, 4, {1: 2, 3: 1}) + cohort(1, 1, {1: 1, 3: 1}) + cohort(2, 2, {})
        report = build(events, observation_end=date(2026, 2, 8))
        report.cells.reverse()
        result = compare_periods(report, 1, 3)
        self.assertEqual(result.matched_cohorts, 2)
        self.assertAlmostEqual(result.weighted_change, 2 / 5 - 3 / 7)
        self.assertAlmostEqual(result.mix_change, 3 / 5 - 3 / 7)
        self.assertAlmostEqual(result.within_change, 2 / 5 - 3 / 5)
        self.assertAlmostEqual(result.weighted_change, result.mix_change + result.within_change)

    def test_open_or_missing_target_is_not_zero(self):
        for cutoff in (date(2026, 1, 4), START, date(2026, 1, 17)):
            report = build(cohort(0, 1, {1: 1}), observation_end=cutoff)
            self.assertIsNone(compare_periods(report, 0, 1))
            self.assertEqual(changes_csv(report), HEADER)

    def test_completed_months_with_no_activity_still_count(self):
        report = build(cohort(0, 2, {}), grain="monthly", observation_end=date(2026, 3, 31))
        result = compare_periods(report, 1, 2)
        self.assertEqual(result.matched_eligible, 2)
        self.assertEqual((result.weighted_change, result.mix_change, result.within_change), (0, 0, 0))
        self.assertIsNone(compare_periods(report, 1, 3))

    def test_invalid_indices(self):
        report = build(cohort(0, 1, {}))
        for pair in [(-1, 0), (1, 1), (2, 1), (False, 1), (0, True), (1.0, 2), (0, "1")]:
            with self.subTest(pair=pair), self.assertRaises(ValueError):
                compare_periods(report, *pair)


class ChangesCsvTests(unittest.TestCase):
    def test_demo_includes_all_completed_pairs_in_order(self):
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["demo", "--format", "changes-csv"]), 0)
        self.assertTrue(output.getvalue().startswith(HEADER))
        rows = list(csv.DictReader(StringIO(output.getvalue())))
        self.assertEqual(
            [(int(row["baseline"]), int(row["target"])) for row in rows],
            [(a, b) for b in range(1, 5) for a in range(b)],
        )
        week = rows[2]
        self.assertEqual((week["cutoff"], week["grain"]), ("2026-02-12", "weekly"))
        self.assertEqual((week["baseline_eligible"], week["matched_eligible"]), ("112", "94"))
        self.assertAlmostEqual(float(week["weighted_change"]), 58 / 94 - 87 / 112)
        self.assertAlmostEqual(float(week["within_change"]), 58 / 94 - 71 / 94)

    def test_analyze_respects_month_end_and_omits_identifiers(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.csv"
            path.write_text("user_id,date\nprivate-user,2026-01-31\n", encoding="utf-8")
            output = StringIO()
            with redirect_stdout(output):
                main(["analyze", str(path), "--grain", "monthly", "--format", "changes-csv",
                      "--observation-end", "2026-02-28"])
            self.assertNotIn("private-user", output.getvalue())
            row, = csv.DictReader(StringIO(output.getvalue()))
            self.assertEqual((row["cutoff"], row["grain"]), ("2026-02-28", "monthly"))
            self.assertEqual(float(row["within_change"]), -1)

    def test_intervals_rejected_before_analysis_or_storage(self):
        with TemporaryDirectory() as tmp:
            db = Path(tmp) / "runs.duckdb"
            for command in (["demo"], ["analyze", "missing.csv", "--store", str(db)]):
                errors = StringIO()
                with redirect_stderr(errors), self.assertRaises(SystemExit) as raised:
                    main(command + ["--format", "changes-csv", "--intervals"])
                self.assertEqual(raised.exception.code, 2)
                self.assertIn("--intervals cannot be combined", errors.getvalue())
                self.assertFalse(db.exists())
