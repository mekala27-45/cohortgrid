"""Regenerate the static sample with PYTHONPATH=src python scripts/build_demo.py."""

import json
from collections import Counter
from datetime import date
from pathlib import Path

from cohortgrid.cohorts import build
from cohortgrid.compare import compare
from cohortgrid.comparison_report import render_comparison
from cohortgrid.export import to_html
from cohortgrid.sample import SAMPLE_END, sample_events


OUTPUT = Path(__file__).resolve().parents[1] / "docs" / "data.js"
REPORT = OUTPUT.with_name("report.html")
CHANGES = OUTPUT.with_name("changes.html")
END = SAMPLE_END


def grid(events, grain, periods):
    report = build(events, grain=grain, observation_end=END, max_periods=periods, transitions=True)
    rows = []
    for cell in report.cells:
        if cell.period_index == 0:
            rows.append({"start": cell.cohort_start.isoformat(), "size": cell.size,
                         "counts": [], "overlaps": {}})
        # build omits future cells and returns None for an unfinished period.
        rows[-1]["counts"].append(cell.retained)
        if cell.period_index and cell.mature:
            rows[-1]["overlaps"][cell.period_index] = report.overlaps[cell.cohort_start, cell.period_index]
    return rows


def render():
    events = sample_events()
    # Sample users sign up once and keep the same plan. Daily totals let the
    # page reconstruct partial months without publishing individual events.
    signups = Counter(
        (event.day, event.segment) for event in events
        if event.event_type == "signup" and event.day <= END
    )
    segments = {"all": events}
    for segment in ("free", "pro"):
        segments[segment] = [event for event in events if event.segment == segment]
    data = {
        "start": min(signups)[0].isoformat(),
        "end": END.isoformat(),
        "signups": [
            {"day": day.isoformat(), "segment": segment, "users": users}
            for (day, segment), users in sorted(signups.items())
        ],
        "grids": {
            grain: {name: grid(group, grain, periods) for name, group in segments.items()}
            for grain, periods in (("weekly", 6), ("monthly", 2))
        },
    }
    return "window.COHORT_DATA = " + json.dumps(data, indent=2) + ";\n"


def render_report():
    report = build(sample_events(), grain="weekly", observation_end=END, max_periods=6, intervals=True)
    return to_html(report)


def render_changes():
    snapshots = compare(sample_events(), date(2026, 2, 1), END)
    return render_comparison(snapshots, "html")


if __name__ == "__main__":
    OUTPUT.write_text(render(), encoding="utf-8", newline="\n")
    REPORT.write_text(render_report(), encoding="utf-8", newline="\n")
    CHANGES.write_text(render_changes(), encoding="utf-8", newline="\n")
