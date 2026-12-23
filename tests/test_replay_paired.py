"""Compare every dashboard paired CSV with the event-level Python calculation."""

import csv
import json
import shutil
import subprocess
import unittest
from datetime import date, timedelta
from io import StringIO
from itertools import product
from pathlib import Path

from cohortgrid.cohorts import build
from cohortgrid.intervals import paired_interval
from cohortgrid.period_changes import paired_csv
from cohortgrid.sample import SAMPLE_END, sample_events


REPLAY = """
const { pairedCsv } = require('./replay.js');
global.window = {};
require('./data.js');
const cases = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(cases.map(args => pairedCsv(window.COHORT_DATA, ...args))));
"""


@unittest.skipUnless(shutil.which("node"), "Replay parity requires Node.js")
class PairedReplayTests(unittest.TestCase):
    def test_switches_in_both_directions_and_at_the_boundaries(self):
        script = """
const { pairedChange } = require('./replay.js');
const cases = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const results = cases.map(([n, lost, gained]) => {
    const cells = [lost, gained].map(retained => ({
        retained, status: 'complete', overlap: [0], eligible: n, rate: retained / n
    }));
    return pairedChange({rows: [{size: n, cells}], totals: cells}, 0, 1);
});
process.stdout.write(JSON.stringify(results));
"""
        cases = [(1, 0, 0), (1, 1, 0), (1, 0, 1), (5, 0, 1), (40, 20, 20), (94, 7, 13)]
        result = subprocess.run(
            ["node", "-e", script], cwd=Path(__file__).resolve().parents[1] / "docs",
            input=json.dumps(cases), stdout=subprocess.PIPE, encoding="utf-8", check=True, timeout=30,
        )
        for counts, row in zip(cases, json.loads(result.stdout), strict=True):
            n, lost, gained = counts
            expected = paired_interval(lost, gained, n)
            self.assertEqual(row["within_change"], expected.within_change)
            self.assertAlmostEqual(row["lower_95"], expected.lower, delta=1e-12)
            self.assertAlmostEqual(row["upper_95"], expected.upper, delta=1e-12)

    def test_every_cutoff_grain_and_segment(self):
        start = date(2026, 1, 5)
        days = [start + timedelta(days=i) for i in range((SAMPLE_END - start).days + 1)]
        widths = {"weekly": 6, "monthly": 2}
        cases = list(product(widths, ("all", "free", "pro"), days))
        result = subprocess.run(
            ["node", "-e", REPLAY],
            cwd=Path(__file__).resolve().parents[1] / "docs",
            input=json.dumps(cases, default=date.isoformat),
            stdout=subprocess.PIPE, encoding="utf-8", check=True, timeout=30,
        )
        events = sample_events()
        for (grain, segment, day), output in zip(cases, json.loads(result.stdout), strict=True):
            with self.subTest(grain=grain, segment=segment, cutoff=day):
                selected = [e for e in events if segment == "all" or e.segment == segment]
                report = build(selected, grain=grain, observation_end=day,
                               max_periods=widths[grain], transitions=True)
                expected = csv.reader(StringIO(paired_csv(report)))
                actual = csv.reader(StringIO(output))
                self.assertEqual(next(actual), next(expected))
                # Each completed target contributes one row per earlier period.
                rows = list(actual)
                self.assertEqual(len(rows), sum({c.period_index for c in report.cells if c.mature}))
                for row, reference in zip(rows, expected, strict=True):
                    self.assertEqual(row[:-3], reference[:-3])
                    for value, target in zip(row[-3:], reference[-3:], strict=True):
                        self.assertAlmostEqual(float(value), float(target), delta=1e-12)
