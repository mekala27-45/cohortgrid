"""A rate can stand still even when its eligible population changes."""

import unittest
from datetime import date, timedelta

from cohortgrid.cohorts import build
from cohortgrid.compare import compare
from cohortgrid.models import Event
from cohortgrid.sample import sample_events


def jan(day):
    return date(2026, 1, day)


class ComparisonTests(unittest.TestCase):
    def test_later_signup_and_newly_mature_cohort_cancel_out(self):
        events = [
            Event("a", jan(5)), Event("a", jan(12)), Event("a", jan(19), "signup"),
            Event("b", jan(5), "signup"),
            Event("c", jan(12), "signup"), Event("c", jan(19)),
        ]
        report = compare(iter(events), jan(18), jan(25))
        week = report["periods"][1]
        self.assertEqual(week["before"], {"retained": 1, "eligible": 2, "rate": 0.5})
        self.assertEqual(week["after"], week["before"])
        self.assertEqual(week["change_pp"], 0)
        self.assertEqual(week["revised"], {
            "cohorts": ["2026-01-05"], "retained_delta": -1,
            "eligible_delta": -1, "contribution_pp": -25,
        })
        self.assertEqual(week["newly_mature"], {
            "cohorts": ["2026-01-12"], "retained_delta": 1,
            "eligible_delta": 1, "contribution_pp": 25,
        })
        first, second = week["cohort_changes"]
        self.assertEqual((first["kind"], first["contribution_pp"]), ("revised", -25))
        self.assertEqual(first["before"]["eligible"], 2)
        self.assertEqual(first["after"], {"retained": 0, "eligible": 1, "rate": 0})
        self.assertEqual((second["kind"], second["contribution_pp"]), ("new", 25))
        extra = [events[1], Event("b", jan(26), "signup")]
        self.assertEqual(report, compare(reversed(events + extra), jan(18), jan(25)))

    def test_last_eligible_cohort_can_disappear(self):
        events = [Event("a", jan(5)), Event("a", jan(12)), Event("a", jan(19), "signup")]
        week = compare(events, jan(18), jan(25))["periods"][1]
        self.assertEqual(week["before"]["rate"], 1)
        self.assertEqual(week["after"], {"retained": 0, "eligible": 0, "rate": None})
        self.assertEqual(week["revised"]["eligible_delta"], -1)
        self.assertEqual(week["revised"]["retained_delta"], -1)
        removed, = week["cohort_changes"]
        self.assertEqual(removed["kind"], "removed")
        self.assertIsNone(removed["after"]["rate"])
        self.assertIsNone(removed["contribution_pp"])
        self.assertIsNone(week["change_pp"])
        for key in ("revised", "newly_mature"):
            self.assertIsNone(week[key]["contribution_pp"])

    def test_two_new_cohorts_can_offset_within_one_group(self):
        # Week 1 begins at 1/2. The next two cohorts add 1/1 and 0/1.
        events = [
            Event("a", jan(5)), Event("a", jan(12)), Event("b", jan(5)),
            Event("c", jan(12)), Event("c", jan(19)), Event("d", jan(19)),
        ]
        report = compare(events, jan(18), date(2026, 2, 1))
        week = report["periods"][1]
        self.assertEqual(week["change_pp"], 0)
        self.assertEqual(week["newly_mature"]["contribution_pp"], 0)
        rows = week["cohort_changes"]
        self.assertEqual([r["cohort"] for r in rows], ["2026-01-12", "2026-01-19"])
        self.assertEqual([r["contribution_pp"] for r in rows], [12.5, -12.5])
        self.assertEqual([r["after"]["rate"] for r in rows], [1, 0])
        self.assertTrue(all(r["before"]["rate"] is None for r in rows))
        self.assertEqual(compare(reversed(events), jan(18), date(2026, 2, 1)), report)

    def test_pool_users_across_cohorts_of_different_sizes(self):
        events = [Event("a", jan(5)), Event("a", jan(12))]
        events.extend(Event(user, jan(12)) for user in ("b", "c", "d"))
        report = compare(events, jan(18), jan(25), max_periods=2)
        self.assertEqual([p["period_index"] for p in report["periods"]], [0, 1])
        week = report["periods"][1]
        self.assertEqual(week["after"], {"retained": 1, "eligible": 4, "rate": 0.25})
        self.assertEqual(week["change_pp"], -75)
        self.assertEqual(week["newly_mature"]["contribution_pp"], -75)
        self.assertEqual(week["revised"]["cohorts"], [])

    def test_leap_day_turns_an_unfinished_month_into_a_zero(self):
        report = compare([Event("a", date(2024, 1, 31))], date(2024, 2, 28),
                         date(2024, 2, 29), grain="monthly")
        self.assertEqual(report["grain"], "monthly")
        self.assertEqual((report["before"], report["after"]), ("2024-02-28", "2024-02-29"))
        month = report["periods"][1]
        self.assertIsNone(month["before"]["rate"])
        self.assertEqual(month["after"], {"retained": 0, "eligible": 1, "rate": 0})
        self.assertEqual(month["newly_mature"]["cohorts"], ["2024-01"])
        self.assertIsNone(month["change_pp"])
        self.assertIsNone(month["newly_mature"]["contribution_pp"])

    def test_empty_window_and_invalid_cutoffs(self):
        events = [Event("a", jan(5))]
        self.assertEqual(compare(events, jan(1), jan(10))["periods"], [])
        for after in (jan(1), jan(2)):
            with self.assertRaises(ValueError):
                compare(events, jan(2), after)

    def test_sample_components_reconcile_with_independent_snapshots(self):
        events = sample_events()
        for grain in ("weekly", "monthly"):
            for offset in range(39):
                before = jan(4) + timedelta(days=offset)
                after = before + timedelta(days=10)
                with self.subTest(grain=grain, before=before):
                    old, new = [build(events, grain=grain, observation_end=d).weighted
                                for d in (before, after)]
                    rows = compare(events, before, after, grain=grain)["periods"]
                    self.assertEqual([p["period_index"] for p in rows], sorted(old.keys() | new.keys()))
                    for row in rows:
                        i = row["period_index"]
                        self.assertEqual(row["before"]["rate"], old.get(i))
                        self.assertEqual(row["after"]["rate"], new.get(i))
                        parts = row["newly_mature"], row["revised"]
                        changes = row["cohort_changes"]
                        for name in ("eligible", "retained"):
                            delta = row["after"][name] - row["before"][name]
                            self.assertEqual(sum(p[name + "_delta"] for p in parts), delta)
                            self.assertEqual(sum(c["after"][name] - c["before"][name]
                                                 for c in changes), delta)
                        if i in old and i in new:
                            self.assertAlmostEqual(sum(c["contribution_pp"] for c in changes),
                                                   row["change_pp"])
                            self.assertAlmostEqual(row["change_pp"], 100 * (new[i] - old[i]))
                            self.assertAlmostEqual(sum(p["contribution_pp"] for p in parts),
                                                   row["change_pp"])
