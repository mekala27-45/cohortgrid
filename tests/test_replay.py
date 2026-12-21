"""Check every dashboard replay against the Python cohort engine."""

import json
import shutil
import subprocess
import unittest
from datetime import date, timedelta
from itertools import product
from pathlib import Path

from cohortgrid.cohorts import build
from cohortgrid.sample import sample_events


REPLAY = """
const { snapshot } = require('./replay.js');
global.window = {};
require('./data.js');
const cases = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const results = cases.map(args => {
    const { rows, totals } = snapshot(window.COHORT_DATA, ...args);
    return { rows, totals };
});
process.stdout.write(JSON.stringify(results));
"""


class ReplayTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Replay parity requires Node.js")
    def test_every_cutoff_grain_and_segment(self):
        widths = {"weekly": 6, "monthly": 2}
        start, end = date(2026, 1, 5), date(2026, 2, 12)
        days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
        cases = list(product(widths, ("all", "free", "pro"), days))
        result = subprocess.run(
            ["node", "-e", REPLAY],
            cwd=Path(__file__).resolve().parents[1] / "docs",
            input=json.dumps(cases, default=date.isoformat),
            stdout=subprocess.PIPE,
            encoding="utf-8",
            check=True,
            timeout=30,
        )
        events = sample_events()
        for (grain, segment, day), actual in zip(cases, json.loads(result.stdout), strict=True):
            with self.subTest(grain=grain, segment=segment, cutoff=day):
                selected = [e for e in events if segment == "all" or e.segment == segment]
                width = widths[grain]
                report = build(selected, grain=grain, observation_end=day, max_periods=width)

                # The dashboard pads periods the engine omits because they haven't begun.
                rows = []
                totals = [[0, 0] for _ in range(width)]
                for cell in report.cells:
                    i = cell.period_index
                    if i == 0:
                        cells = [("future", None)] * width
                        rows.append((cell.cohort_start.isoformat(), cell.size, cells))
                    cells[i] = ("complete" if cell.mature else "open", cell.retained)
                    if cell.mature:
                        totals[i][0] += cell.retained
                        totals[i][1] += cell.size

                actual_rows = []
                for row in actual["rows"]:
                    values = [(c["status"], c["retained"]) for c in row["cells"]]
                    actual_rows.append((row["start"], row["size"], values))
                actual_totals = [[t["retained"], t["eligible"]] for t in actual["totals"]]
                self.assertEqual(actual_rows, rows)
                self.assertEqual(actual_totals, totals)
