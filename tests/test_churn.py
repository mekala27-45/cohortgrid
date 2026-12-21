"""The thresholds apply to counts in complete periods, before display rounding."""

import unittest
from datetime import date, timedelta

from cohortgrid.cohorts import build
from cohortgrid.models import Event


def weekly_report(counts, last_day=21):
    start = date(2026, 1, 5)
    events = [
        Event(str(user), start + timedelta(weeks=period))
        for period, count in enumerate(counts)
        for user in range(count)
    ]
    return build(events, observation_end=start + timedelta(days=last_day - 1))


class ChurnTests(unittest.TestCase):
    def test_exact_quarter_drop_is_inclusive(self):
        # 8/12 - 5/12 rounds just below 0.25 in binary floating point.
        report = weekly_report([12, 8, 5])
        self.assertEqual(report.flags[-1], {
            "cohort": "2026-01-05", "period_index": 2, "kind": "sharp_drop",
            "from_rate": 0.6667, "to_rate": 0.4167,
        })

    def test_drop_threshold_and_minimum_size(self):
        for size, before, after, expected in [
            (20, 7, 3, False), (20, 7, 2, True), (20, 7, 1, True),
            (4, 4, 0, False), (5, 5, 3, True),
        ]:
            with self.subTest(size=size, retained=after):
                flags = weekly_report([size, before, after]).flags
                self.assertEqual(any(f["period_index"] == 2 and f["kind"] == "sharp_drop"
                                     for f in flags), expected)

    def test_low_retention_is_strict_and_uses_the_last_mature_week(self):
        for retained, last_day, expected in [(3, 21, False), (2, 21, True), (2, 20, False)]:
            with self.subTest(retained=retained, last_day=last_day):
                flags = weekly_report([20, 10, retained], last_day).flags
                self.assertEqual(any(f["kind"] == "low_retention" for f in flags), expected)
