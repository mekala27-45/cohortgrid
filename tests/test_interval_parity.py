"""Compare CLI interval exports with the dashboard at every sample cutoff."""

import json
import shutil
import subprocess
import unittest
from datetime import date, timedelta
from itertools import product
from pathlib import Path

from cohortgrid.cohorts import build
from cohortgrid.export import to_json
from cohortgrid.sample import sample_events


REPLAY = """
const { snapshot, interval } = require('./replay.js');
global.window = {};
require('./data.js');
const cases = JSON.parse(require('fs').readFileSync(0, 'utf8'));
function curve(cells, size) {
    const result = {};
    for (const cell of cells) {
        if (cell.rate === null) continue;
        const n = size ?? cell.eligible;
        result[cell.index] = [cell.retained, n, ...interval(cell.retained, n)];
    }
    return result;
}
const results = cases.map(([grain, day]) => {
    const view = segment => snapshot(window.COHORT_DATA, grain, segment, day);
    const { rows, totals } = view('all');
    const cohorts = {};
    for (const row of rows) {
        const label = grain === 'weekly' ? row.start : row.start.slice(0, 7);
        cohorts[label] = curve(row.cells, row.size);
    }
    const segments = { free: curve(view('free').totals), pro: curve(view('pro').totals) };
    return { cohorts, weighted: curve(totals), segments };
});
process.stdout.write(JSON.stringify(results));
"""


class IntervalParityTests(unittest.TestCase):
    def assert_curve(self, actual, expected):
        self.assertEqual(actual.keys(), expected.keys())
        for period, (k, n, lower, upper) in expected.items():
            point = actual[period]
            self.assertEqual((point["retained"], point["eligible"]), (k, n))
            self.assertAlmostEqual(point["lower"], lower, places=12)
            self.assertAlmostEqual(point["upper"], upper, places=12)

    @unittest.skipUnless(shutil.which("node"), "Interval parity requires Node.js")
    def test_all_cutoffs_and_plans(self):
        widths = {"weekly": 6, "monthly": 2}
        days = [date(2026, 1, 5) + timedelta(days=i) for i in range(39)]
        cases = list(product(widths, days))
        replay = subprocess.run(
            ["node", "-e", REPLAY], cwd=Path(__file__).resolve().parents[1] / "docs",
            input=json.dumps(cases, default=date.isoformat), stdout=subprocess.PIPE,
            encoding="utf-8", check=True, timeout=30,
        )
        events = sample_events()
        for (grain, cutoff), expected in zip(cases, json.loads(replay.stdout), strict=True):
            with self.subTest(grain=grain, cutoff=cutoff):
                report = build(events, grain=grain, observation_end=cutoff,
                               max_periods=widths[grain], intervals=True)
                actual = json.loads(to_json(report))["intervals"]
                self.assertEqual((actual["method"], actual["confidence_level"]), ("wilson", 0.95))
                self.assert_curve(actual["weighted"], expected["weighted"])
                for group in ("cohorts", "segments"):
                    self.assertLessEqual(actual[group].keys(), expected[group].keys())
                    for name, curve in expected[group].items():
                        self.assert_curve(actual[group].get(name, {}), curve)
