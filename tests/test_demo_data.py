"""Check the public demo against the sample and the Python report."""

import json
import unittest
from collections import Counter
from datetime import date, timedelta

from cohortgrid.cohorts import build, period_start
from cohortgrid.sample import sample_events
from scripts.build_demo import OUTPUT, render


class DemoDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = OUTPUT.read_text(encoding="utf-8")
        cls.data = json.loads(cls.source.removeprefix("window.COHORT_DATA = ").removesuffix(";\n"))
        cls.events = sample_events()

    def test_regeneration_is_deterministic(self):
        generated = render()
        self.assertEqual(generated, self.source)
        self.assertEqual(render(), generated)

    def test_no_user_identifiers(self):
        self.assertNotIn("user_id", self.source)
        for user in {event.user_id for event in self.events}:
            self.assertNotIn(user, self.source)

    def test_reports_and_daily_signup_totals(self):
        self.assertEqual((self.data["start"], self.data["end"]), ("2026-01-05", "2026-02-12"))
        start = date.fromisoformat(self.data["start"])
        end = date.fromisoformat(self.data["end"])
        for grain, periods in (("weekly", 6), ("monthly", 2)):
            for segment in ("all", "free", "pro"):
                events = [e for e in self.events if segment == "all" or e.segment == segment]
                rows = self.data["grids"][grain][segment]
                report = build(events, grain=grain, observation_end=end, max_periods=periods)
                with self.subTest(grain=grain, segment=segment):
                    self.assertEqual(
                        [(row["start"], row["size"], index, count)
                         for row in rows for index, count in enumerate(row["counts"])],
                        [(c.cohort_start.isoformat(), c.size, c.period_index, c.retained)
                         for c in report.cells],
                    )
                # Replaying a partial month must exclude users who sign up later.
                for offset in range((end - start).days + 1):
                    cutoff = start + timedelta(days=offset)
                    sizes = Counter()
                    for signup in self.data["signups"]:
                        day = date.fromisoformat(signup["day"])
                        if day <= cutoff and segment in ("all", signup["segment"]):
                            sizes[period_start(day, grain)] += signup["users"]
                    snapshot = build(events, grain=grain, observation_end=cutoff, max_periods=periods)
                    with self.subTest(grain=grain, segment=segment, cutoff=cutoff):
                        self.assertEqual(dict(sizes), {c.cohort_start: c.size for c in snapshot.cells})
