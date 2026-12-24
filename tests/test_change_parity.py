"""Check every downloadable change against the event-based Python report."""

import csv
import json
import shutil
import subprocess
import unittest
from datetime import date, timedelta
from fractions import Fraction
from io import StringIO
from itertools import product
from pathlib import Path

from cohortgrid.period_changes import changes_csv, transitions_csv
from cohortgrid.cohorts import build
from cohortgrid.sample import sample_events


SCRIPT = """
const assert = require("node:assert/strict");
const { changesCsv, comparePeriods, periodTransitions, snapshot, transitionsCsv } = require("./replay.js");
global.window = {};
require("./data.js");
const data = window.COHORT_DATA;
const end = snapshot(data, "weekly", "all", data.end);
for (const pair of [[0,0], [2,1], [-1,1], [0,"2"], [0.5,2]]) {
    assert.throws(() => comparePeriods(end, ...pair), RangeError);
}
assert.equal(comparePeriods(end, 1, 5), null);
assert.equal(periodTransitions(end, 1, 5), null);
assert.deepEqual(periodTransitions(end, 1, 2), {
    baseline: 1, target: 2, matched_eligible: 94, both: 58, earlier_only: 13, later_only: 0, neither: 23
});
const altered = structuredClone(end);
altered.rows[0].cells[2].overlap[1] -= 1;
assert.equal(periodTransitions(altered, 1, 2).later_only, 1);
for (const invalid of [-1, 0, 999, undefined]) {
    altered.rows[0].cells[2].overlap[1] = invalid;
    assert.throws(() => periodTransitions(altered, 1, 2), /Invalid activity overlap/);
}
assert.throws(() => changesCsv(data, "weekly", "invalid", data.end), RangeError);
const cases = JSON.parse(require("fs").readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(cases.map(args => [changesCsv(data, ...args), transitionsCsv(data, ...args)])));
"""


@unittest.skipUnless(shutil.which("node"), "CSV parity requires Node.js")
class ChangeParityTests(unittest.TestCase):
    def test_all_dashboard_exports(self):
        days = [date(2026, 1, 5) + timedelta(days=i) for i in range(39)]
        cases = list(product(("weekly", "monthly"), ("all", "free", "pro"), days))
        result = subprocess.run(
            ["node", "-e", SCRIPT], cwd=Path(__file__).resolve().parents[1] / "docs",
            input=json.dumps(cases, default=date.isoformat), stdout=subprocess.PIPE,
            encoding="utf-8", check=True, timeout=30,
        )
        events = sample_events()
        for (grain, segment, cutoff), downloads in zip(cases, json.loads(result.stdout), strict=True):
            with self.subTest(grain=grain, segment=segment, cutoff=cutoff):
                rows = [e for e in events if segment == "all" or e.segment == segment]
                report = build(rows, grain=grain, observation_end=cutoff, transitions=True)
                download, transitions = downloads
                self.assertEqual(transitions.splitlines(), transitions_csv(report).splitlines())
                expected = csv.DictReader(StringIO(changes_csv(report)))
                actual = csv.DictReader(StringIO(download))
                self.assertEqual(actual.fieldnames, expected.fieldnames)
                for left, right in zip(expected, actual, strict=True):
                    before = int(left["baseline_eligible"])
                    after = int(left["matched_eligible"])
                    baseline = Fraction(int(left["baseline_retained"]), before)
                    matched = Fraction(int(left["matched_baseline_retained"]), after)
                    target = Fraction(int(left["target_retained"]), after)
                    changes = {
                        "weighted_change": target - baseline,
                        "mix_change": matched - baseline,
                        "within_change": target - matched,
                    }
                    for field, value in left.items():
                        if field in changes:
                            self.assertEqual(float(value), float(changes[field]))
                            self.assertEqual(float(right[field]), float(changes[field]))
                        else:
                            self.assertEqual(value, right[field])
