import html
import json
import re
from dataclasses import asdict


def to_dict(r):
    data = {
        "grain": r.grain,
        "observation_end": r.observation_end.isoformat(),
        "users": r.users,
        "events": r.events,
        "duplicates_removed": r.duplicates_removed,
        "cohort_sizes": r.cohort_sizes,
        "weighted_retention": {str(k): round(v, 4) for k, v in r.weighted.items()},
        "segments": {
            s: {str(k): round(v, 4) for k, v in vals.items()} for s, vals in r.segments.items()
        },
        "flags": r.flags,
        "cells": [{**asdict(c), "cohort_start": c.cohort_start.isoformat()} for c in r.cells],
    }
    if r.intervals is not None:
        data["intervals"] = asdict(r.intervals)
    return data


def to_json(r): return json.dumps(to_dict(r),indent=2,sort_keys=True)
def pct(v): return "immature" if v is None else f"{v:.1%}"


_COLUMNS = ("Group", "Period", "Returned", "Eligible", "Retention", "Lower", "Upper")
_NOTE = "Completed periods only. Each interval assumes independent users with a common chance of activity."


def _interval_rows(estimates):
    groups = [("Weighted", estimates.weighted)]
    groups.extend((f"Cohort {name}", periods) for name, periods in estimates.cohorts.items())
    groups.extend((f"Segment {name}", periods) for name, periods in estimates.segments.items())
    for group, periods in groups:
        for period, value in sorted(periods.items()):
            yield (
                group, f"P{period}", str(value.retained), str(value.eligible),
                pct(value.retained / value.eligible), pct(value.lower), pct(value.upper),
            )


def _markdown_cell(text):
    # Keep segment names literal even when they contain links or table delimiters.
    return re.sub(r"[^\w .-]", lambda m: f"&#{ord(m[0])};", " ".join(text.splitlines()))


def to_markdown(r):
    if not r.events:
        return f"# Cohort retention ({r.grain})\n\nNo events on or before {r.observation_end}.\n"
    periods=sorted({c.period_index for c in r.cells}); cohorts=sorted({c.cohort for c in r.cells})
    lines=[f"# Cohort retention ({r.grain})","",f"Users: {r.users}. Events: {r.events}. Observation end: {r.observation_end}.","","| Cohort | Size | "+" | ".join(f"P{p}" for p in periods)+" |","|---|---:|"+"---:|"*len(periods)]
    lookup={(c.cohort,c.period_index):c for c in r.cells}
    for cohort in cohorts:
        size=r.cohort_sizes[cohort]; vals=[pct(lookup[(cohort,p)].rate) if (cohort,p) in lookup else "" for p in periods]
        lines.append(f"| {cohort} | {size} | "+" | ".join(vals)+" |")
    lines += ["","## Weighted retention",""]+[f"- Period {k}: {v:.1%}" for k,v in sorted(r.weighted.items())]
    if r.intervals is not None:
        lines += ["", "## 95% Wilson intervals", ""]
        if r.intervals.weighted:
            lines += [_NOTE, "", "| " + " | ".join(_COLUMNS) + " |", "|---|" + "---:|" * 6]
            for label, *values in _interval_rows(r.intervals):
                lines.append("| " + " | ".join([_markdown_cell(label), *values]) + " |")
        else:
            lines.append("No completed periods yet.")
    lines += ["","## Flags",""]+([f"- {f['cohort']} period {f['period_index']}: {f['kind']}" for f in r.flags] or ["- None"])
    return "\n".join(lines)+"\n"


def _interval_html(estimates):
    if estimates is None:
        return ""
    heading = "<h2>95% Wilson intervals</h2>"
    if not estimates.weighted:
        return heading + "<p>No completed periods yet.</p>"
    columns = "".join(f"<th scope='col'>{label}</th>" for label in _COLUMNS)
    rows = "".join(
        "<tr>" + "".join(f"<td>{html.escape(value)}</td>" for value in row) + "</tr>"
        for row in _interval_rows(estimates)
    )
    return (f"{heading}<p>{_NOTE}</p><table><thead><tr>{columns}</tr></thead>"
            f"<tbody>{rows}</tbody></table>")


def to_html(r):
    header = (
        "<!doctype html><html><head><meta charset='utf-8'><title>Cohort retention</title>"
        f"</head><body><h1>Cohort retention ({html.escape(r.grain)})</h1>"
    )
    if not r.events:
        return f"{header}<p>No events on or before {r.observation_end}.</p></body></html>\n"
    rows=""
    for c in r.cells:
        rows+=f"<tr><td>{html.escape(c.cohort)}</td><td>{c.size}</td><td>{c.period_index}</td><td>{pct(c.rate)}</td><td>{'mature' if c.mature else 'immature'}</td></tr>"
    return (
        f"{header}<p>Users: {r.users}. Events: {r.events}. Observation end: {r.observation_end}.</p>"
        "<table><thead><tr><th>Cohort</th><th>Size</th><th>Period</th><th>Retention</th>"
        f"<th>State</th></tr></thead><tbody>{rows}</tbody></table>"
        f"{_interval_html(r.intervals)}</body></html>\n"
    )
