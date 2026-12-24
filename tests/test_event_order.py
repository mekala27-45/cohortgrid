"""A file reorder must not change which segment gets credit for a return."""

import hashlib
import unittest
from datetime import date
from itertools import permutations

from cohortgrid.cohorts import build
from cohortgrid.ingest import validate
from cohortgrid.intervals import wilson
from cohortgrid.models import Event
from cohortgrid.store import RunStore, input_hash


class EventOrderTests(unittest.TestCase):
    def test_every_order_gives_the_same_segment_rates_and_receipt(self):
        rows = [
            {"user_id": "a", "date": "2026-01-05", "event_type": "signup", "segment": "trial"},
            {"user_id": "a", "date": "2026-01-05", "segment": "paid"},
            {"user_id": "a", "date": "2026-01-12", "segment": "paid"},
            {"user_id": "b", "date": "2026-01-05", "segment": "trial"},
            {"user_id": "c", "date": "2026-01-05", "segment": "paid"},
        ]
        expected, _ = validate(rows)
        digest = input_hash(expected)
        for order in permutations(rows):
            events, duplicates = validate([*order, order[0]])
            report = build(events, observation_end=date(2026, 1, 18), intervals=True)
            self.assertEqual(duplicates, 1)
            self.assertEqual(report.weighted[1], 1 / 3)
            self.assertEqual(report.segments["trial"][1], 1 / 2)
            self.assertEqual(report.segments["paid"][1], 0)
            self.assertEqual(report.intervals.segments["trial"][1], wilson(1, 2))
            self.assertEqual(report.intervals.segments["paid"][1], wilson(0, 1))
            self.assertEqual(input_hash(events), digest)

    def test_direct_calls_resolve_ties_with_and_without_custom_signups(self):
        day = date(2026, 1, 5)
        events = [
            Event("a", day, "active", "alpha"),
            Event("a", day, "enroll", "zeta"),
            Event("a", day, "enroll", "beta"),
        ]
        for order in permutations(events):
            for signup, expected in (("enroll", "beta"), ("signup", "alpha")):
                report = build(iter(order), signup_event=signup, observation_end=date(2026, 1, 31))
                self.assertEqual(list(report.segments), [expected])

    def test_store_sorts_direct_inputs_without_rewriting_existing_ordered_hashes(self):
        events = [
            Event("a", date(2026, 1, 5), "signup", "free"),
            Event("a", date(2026, 1, 12), "active", "paid"),
        ]
        original = b"a|2026-01-05|signup|free\na|2026-01-12|active|paid"
        digest = hashlib.sha256(original).hexdigest()
        store = RunStore(":memory:")
        self.addCleanup(store.close)
        report = build(events)
        self.assertEqual(store.record(events, report), digest)
        self.assertEqual(store.record(reversed(events), report), digest)
        self.assertEqual(store.count(), 2)

    def test_field_separators_cannot_move_a_signup_between_cohorts_unnoticed(self):
        def history(kind, segment):
            return validate([
                {"user_id": "u1", "date": "2026-01-05"},
                {"user_id": "u1", "date": "2026-01-12", "event_type": kind, "segment": segment},
            ])[0]

        signup = history("signup", "trial|west")
        activity = history("signup|trial", "west")
        store = RunStore(":memory:")
        self.addCleanup(store.close)
        self.assertNotEqual(build(signup).cohort_sizes, build(activity).cohort_sizes)
        first = store.record(signup, build(signup))
        second = store.record(activity, build(activity))
        self.assertNotEqual(first, second)
        self.assertEqual(first, input_hash(reversed(signup)))
        self.assertEqual(store.count(), 2)

    def test_multiline_fields_cannot_turn_one_event_into_two(self):
        day = date(2026, 1, 5)
        separate = [Event("a", day, segment="free"), Event("b", day)]
        multiline = [Event("a", day, segment="free\nb|2026-01-05|active|all")]
        self.assertNotEqual(input_hash(multiline), input_hash(separate))
        self.assertNotEqual(input_hash(multiline), input_hash([
            Event("a", day, segment="free\\nb|2026-01-05|active|all")
        ]))
