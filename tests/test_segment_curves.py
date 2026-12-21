"""Segment curves count distinct returning users across complete periods."""

import unittest
from datetime import date

from cohortgrid.cohorts import build
from cohortgrid.models import Event


class SegmentCurveTests(unittest.TestCase):
    def test_weekly_curves_weight_users_and_count_each_return_once(self):
        events = [
            *(Event(user, date(2026, 1, 5), "signup", "free") for user in "abc"),
            Event("p", date(2026, 1, 5), "signup", "pro"),
            Event("a", date(2026, 1, 12), segment="pro"),
            Event("a", date(2026, 1, 13), segment="pro"),
            Event("d", date(2026, 1, 12), "signup", "free"),
            Event("d", date(2026, 1, 19), segment="free"),
            Event("p", date(2026, 1, 19), segment="pro"),
        ]
        report = build(reversed(events), observation_end=date(2026, 1, 25))
        # Free users returned at 1/3 and 1/1 in the two cohorts. Only the
        # first cohort has a complete third week.
        self.assertEqual(report.segments, {
            "free": {0: 1, 1: 2 / 4, 2: 0},
            "pro": {0: 1, 1: 0, 2: 1},
        })
        self.assertEqual(report.weighted, {0: 1, 1: 2 / 5, 2: 1 / 4})

    def test_monthly_signup_sets_the_clock_but_first_activity_sets_the_segment(self):
        events = [
            Event("a", date(2025, 12, 30), segment="trial"),
            Event("a", date(2026, 1, 1), "signup", "paid"),
            Event("a", date(2026, 2, 1), segment="paid"),
            Event("b", date(2026, 2, 14), "signup", "paid"),
            Event("c", date(2026, 3, 1), segment="future"),
        ]
        partial = build(events, grain="monthly", observation_end=date(2026, 2, 27))
        self.assertEqual(partial.segments, {"trial": {0: 1}, "paid": {}})
        self.assertEqual(partial.weighted, {0: 1})

        complete = build(events, grain="monthly", observation_end=date(2026, 2, 28))
        self.assertEqual(complete.segments, {"trial": {0: 1, 1: 1}, "paid": {0: 1}})
        self.assertEqual(complete.weighted, {0: 1, 1: 1})
