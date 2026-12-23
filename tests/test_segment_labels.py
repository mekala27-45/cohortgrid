"""Segment identities in human-readable interval reports."""

import html
import io
import json
import re
import unittest
from datetime import date

from cohortgrid.cohorts import build
from cohortgrid.export import to_html, to_json, to_markdown
from cohortgrid.ingest import _csv_rows, validate
from cohortgrid.models import Event
from cohortgrid.period_changes import changes_csv, paired_csv, transitions_csv


def visible(text):
    return " ".join(html.unescape(text).split())


class SegmentLabelTests(unittest.TestCase):
    def test_quoted_csv_newline_keeps_the_return_with_the_right_segment(self):
        source = io.StringIO(
            'user_id,date,event_type,segment\n'
            'a,2026-01-05,signup,"Team\nNorth"\n'
            'b,2026-01-05,signup,Team North\n'
            'a,2026-01-12,active,\n'
        )
        events, _ = validate(_csv_rows(source))
        report = build(events, observation_end=date(2026, 1, 18), intervals=True)
        rows = [visible(row) for row in to_markdown(report).splitlines()
                if row.startswith("| Segment ") and "| P1 |" in row]
        self.assertEqual(len(rows), 2)
        self.assertIn(r'| Segment "Team\nNorth" | P1 | 1 | 1 | 100.0% |', rows[0])
        self.assertIn('| Segment "Team North" | P1 | 0 | 1 | 0.0% |', rows[1])
        sections = re.findall(r"<summary>Segment · (.*?)</details>", to_html(report), re.S)
        self.assertEqual(len(sections), 2)
        self.assertTrue(visible(sections[0]).startswith(r'"Team\nNorth"</summary>'))
        self.assertIn('>P1</th><td>1 / 1</td>', sections[0])
        self.assertTrue(visible(sections[1]).startswith('"Team North"</summary>'))
        self.assertIn('>P1</th><td>0 / 1</td>', sections[1])

    def test_labels_survive_whitespace_collapse_and_literal_escapes(self):
        quoted = [
            '<img>|A B', '<img>|A  B', '<img>|A\tB', '<img>|A\nB', '<img>|A\r\nB',
            '<img>|A\u00a0B', '<img>|A\u2028B', r'"<img>|A\nB"',
        ]
        names = quoted + [r'<img>|A\nB', 'East']
        events = [Event(str(i), date(2026, 1, 5), segment=name) for i, name in enumerate(names)]
        report = build(events, observation_end=date(2026, 1, 18), intervals=True, transitions=True)
        exports = (to_json, changes_csv, transitions_csv, paired_csv)
        before = [export(report) for export in exports]
        page, markdown = to_html(report), to_markdown(report)
        for output in (page, markdown):
            self.assertNotIn("<img>", output)
        summaries = re.findall(r"<summary>Segment · (.*?)</summary>", page, re.S)
        tables = re.findall(r'<table aria-label="Segment · (.*?)">', page, re.S)
        cells = [row.split("|")[1].strip().removeprefix("Segment ")
                 for row in markdown.splitlines() if row.startswith("| Segment ") and "| P1 |" in row]
        labels = [visible(s) for s in summaries]
        self.assertEqual(labels, [visible(t) for t in tables])
        self.assertEqual(labels, [visible(c) for c in cells])
        self.assertEqual(len(set(labels)), len(names))
        self.assertIn("East", labels)
        self.assertIn(r'<img>|A\nB', labels)
        self.assertEqual({json.loads(s) for s in labels if s.startswith('"')}, set(quoted))
        self.assertEqual(set(json.loads(before[0])["intervals"]["segments"]), set(names))
        self.assertEqual([export(report) for export in exports], before)
