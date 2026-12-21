"""Check dashboard interval bounds, CSV semantics and input validation."""

import csv
import io
import json
import shutil
import subprocess
import unittest
from pathlib import Path


SETUP = """
const { interval, csv } = require('./replay.js');
global.window = {};
require('./data.js');
const data = window.COHORT_DATA;
"""


@unittest.skipUnless(shutil.which("node"), "Replay exports require Node.js")
class ReplayExportTests(unittest.TestCase):
    def run_js(self, script):
        return subprocess.run(
            ["node", "-e", SETUP + script],
            cwd=Path(__file__).resolve().parents[1] / "docs",
            stdout=subprocess.PIPE, encoding="utf-8", check=True, timeout=10,
        ).stdout

    def test_wilson_intervals(self):
        bounds = json.loads(self.run_js("""
            console.log(JSON.stringify([interval(0, 0), interval(0, 10),
                                        interval(5, 10), interval(10, 10)]));
        """))
        self.assertIsNone(bounds[0])
        expected = [(0, 0.27753280), (0.23659309, 0.76340691), (0.72246720, 1)]
        for (lo, hi), (lower, upper) in zip(bounds[1:], expected, strict=True):
            self.assertAlmostEqual(lo, lower)
            self.assertAlmostEqual(hi, upper)

    def test_csv_preserves_missing_values_and_weighted_denominators(self):
        output = self.run_js("process.stdout.write(csv(data, 'weekly', 'all', '2026-01-26'));")
        rows = list(csv.DictReader(io.StringIO(output)))
        self.assertEqual(len(rows), 30)  # Four cohorts and one weighted row per period.
        cells = {(r["cohort"], r["period"]): r for r in rows}
        week = cells["2026-01-05", "1"]
        self.assertEqual((week["from"], week["to"], week["retained"]), ("2026-01-12", "2026-01-18", "29"))
        for period, status in (("3", "open"), ("4", "future")):
            row = cells["2026-01-05", period]
            self.assertEqual(row["status"], status)
            self.assertEqual((row["retained"], row["eligible"], row["rate"]), ("", "", ""))
        total = cells["weighted", "1"]
        self.assertEqual((total["retained"], total["eligible"]), ("55", "70"))
        self.assertAlmostEqual(float(total["rate"]), (29 + 26) / (40 + 30))
        pending = cells["weighted", "3"]
        self.assertEqual((pending["status"], pending["eligible"], pending["rate"]), ("unavailable", "0", ""))

    def test_csv_rejects_invalid_views_dates_and_counts(self):
        self.run_js("""
            const assert = require('node:assert/strict');
            for (const date of ['2026-01-04', '2026-01-32', '2026-02-13']) {
                assert.throws(() => csv(data, 'weekly', 'all', date), RangeError);
            }
            assert.throws(() => csv(data, 'daily', 'all', data.end), RangeError);
            assert.throws(() => csv(data, 'weekly', '=1+1', data.end), RangeError);
            data.grids.weekly.all[0].counts[0] = 41;
            assert.throws(() => csv(data, 'weekly', 'all', data.end), /Invalid aggregate/);
        """)
