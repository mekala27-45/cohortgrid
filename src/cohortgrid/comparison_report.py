"""Aggregate-only reports for the compare command."""

import json
from html import escape


_NOTES = (
    "Counts show returning users / eligible users. Only completed periods count. "
    "A change in percentage points (pp) needs eligible users on both dates.",
    "Newly completed periods add cohorts to the calculation. Earlier cohorts can "
    "also change when a later signup replaces a user's first activity date. "
    "Each contribution is the cohort's effect on the pooled rate, in percentage "
    "points. These contributions add to the total change before rounding.",
)


def _name(report, row):
    unit = "Week" if report["grain"] == "weekly" else "Month"
    return f"{unit} {row['period_index']}"


def _rate(point):
    return "No eligible users" if point["rate"] is None else f"{point['rate']:.1%}"


def _counts(point):
    return f"{point['retained']} / {point['eligible']}"


def _points(value):
    if value is None:
        return "No comparison"
    if 0 < abs(value) < 0.005:
        return f"{value:+.2g} pp"
    return "0.00 pp" if value == 0 else f"{value:+.2f} pp"


def _breakdown(row):
    labels = {"new": "Newly complete", "revised": "Revised", "removed": "Removed"}
    for change in row["cohort_changes"]:
        yield (
            change["cohort"], labels[change["kind"]],
            _counts(change["before"]) if change["before"]["eligible"] else "Not eligible",
            _counts(change["after"]) if change["after"]["eligible"] else "Removed",
            _points(change["contribution_pp"]),
        )


def _details(row):
    for key, title in (("newly_mature", "Newly completed"), ("revised", "Earlier cohorts revised")):
        part = row[key]
        if part["cohorts"]:
            yield (
                f"{title} ({len(part['cohorts'])}). "
                f"{part['retained_delta']:+d} returning, {part['eligible_delta']:+d} eligible. "
                f"{_points(part['contribution_pp'])}."
            )


def _markdown(report):
    lines = [
        f"# Retention change ({report['grain']})", "",
        f"Compare {report['before']} with {report['after']}.", "", *_NOTES, "",
    ]
    if not report["periods"]:
        return "\n".join(lines + ["No completed periods on either date.\n"])
    lines.extend(["| Period | Before | After | Change |", "|---|---:|---:|---:|"])
    details = []
    for row in report["periods"]:
        name = _name(report, row)
        cells = [f"{_rate(p)} ({_counts(p)})" for p in (row["before"], row["after"])]
        lines.append("| " + " | ".join([name, *cells, _points(row["change_pp"])]) + " |")
        details.extend(f"- {name}. {part}" for part in _details(row))
    if details:
        lines.extend(["", "## Changes by cohort", "", *details, "",
                      "| Period | Cohort | Status | Before | After | Contribution |",
                      "|---|---|---|---:|---:|---:|"])
        for row in report["periods"]:
            for cells in _breakdown(row):
                lines.append("| " + " | ".join((_name(report, row), *cells)) + " |")
    return "\n".join(lines) + "\n"


_STYLE = """
*{box-sizing:border-box}
body{margin:0 auto;padding:3rem 5%;max-width:1040px;background:#fffefa;color:#231c31;
 font:16px/1.5 system-ui,sans-serif;font-variant-numeric:tabular-nums}
header{border-top:5px solid #4d2885;padding-top:1rem}
header b{font-size:.8rem;letter-spacing:.12em;color:#562f92;text-transform:uppercase}
h1{font:normal clamp(2.3rem,5vw,4rem)/1.05 Georgia,serif;letter-spacing:-.04em;margin:.4em 0}
header p,footer p,li{color:#5c5369;max-width:78ch}
article{border-top:1px solid #dcd6e4;padding:1.3rem 0}
.row{display:grid;grid-template-columns:1fr 2fr 2fr 1.55fr;align-items:center;gap:1.4rem}
h2{font:normal 1.55rem Georgia,serif;margin:0}
small{display:block;font-size:.82rem;color:#5c5369}
strong{font-size:1.22rem} .change{text-align:right;color:#482175}
.track{height:6px;border-radius:1rem;margin:.4rem 0;background:#eeeaf4}
.track i{display:block;height:100%;border-radius:1rem;background:#896fb1}
.after i{background:#4c2587}
details{margin-top:.8rem;padding:.55rem .8rem;background:#f4f0fa;border-left:3px solid #dd692b}
summary{cursor:pointer;font-size:.93rem;color:#452375;font-weight:600}
ul{padding-left:1.3rem;font-size:.93rem;margin:.55rem 0}
table{border-collapse:collapse;width:100%;font-size:.9rem;text-align:right}
td,th{padding:.5rem .25rem;border-top:1px solid #dcd6e4}
th:first-child{text-align:left}
th small{font-weight:400}
@media(max-width:540px){
 table{font-size:.8rem;table-layout:fixed;overflow-wrap:anywhere}
 th:first-child{width:33%}th:last-child{width:28%}th small{font-size:.75rem}
 td,th{padding:.45rem .12rem}
}
footer{border-top:1px solid #dcd6e4;font-size:.92rem}
@media(max-width:690px){
 body{padding:1.5rem 5%}.row{grid-template-columns:1fr 1fr;gap:1rem}
 .change{grid-column:2;grid-row:1}strong{font-size:1rem}h2{font-size:1.35rem}
}
@media print{article{break-inside:avoid}body{padding:0}}
"""


def _point(day, point, key):
    bar = ""
    if point["rate"] is not None:
        bar = (f'<div aria-hidden="true" class="track">'
               f'<i style="width:{point["rate"]:.5%}"></i></div>')
    return (
        f'<div class="{key}"><small>{escape(day)}</small>'
        f'<strong>{_rate(point)}</strong>{bar}<small>{_counts(point)}</small></div>'
    )


def _table(row):
    rows = []
    for cohort, status, before, after, effect in _breakdown(row):
        rows.append(
            f'<tr><th scope="row">{escape(cohort)}<small>{status}</small></th>'
            f'<td>{before}</td><td>{after}</td><td>{effect}</td></tr>'
        )
    return (
        '<table><thead><tr><th scope="col">Cohort</th><th scope="col">Before</th>'
        '<th scope="col">After</th><th scope="col">Effect</th></tr></thead>'
        '<tbody>' + "".join(rows) + '</tbody></table>'
    )


def _html(report):
    parts = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        f"<title>Retention change · CohortGrid</title><style>{_STYLE}</style></head><body>",
        f"<header><b>CohortGrid · {escape(report['grain'])}</b><h1>What changed in retention?</h1>",
        f"<p>{escape(report['before'])} to {escape(report['after'])}</p><p>{_NOTES[0]}</p></header><main>",
    ]
    if not report["periods"]:
        parts.append("<p>No completed periods on either date.</p>")
    for row in report["periods"]:
        parts.append(f'<article><div class="row"><h2>{escape(_name(report, row))}</h2>')
        for key in ("before", "after"):
            parts.append(_point(report[key], row[key], key))
        parts.append(
            '<div class="change"><small>Change</small>'
            f'<strong>{_points(row["change_pp"])}</strong></div></div>'
        )
        items = "".join(f"<li>{escape(line)}</li>" for line in _details(row))
        if items:
            opened = " open" if row["period_index"] == 1 else ""
            parts.append(f"<details{opened}><summary>Which cohorts changed?</summary>"
                         f"<ul>{items}</ul>{_table(row)}</details>")
        parts.append("</article>")
    parts.append(f"</main><footer><p>{_NOTES[1]}</p></footer></body></html>")
    return "\n".join(parts) + "\n"


def render_comparison(report, fmt):
    if fmt == "json":
        return json.dumps(report, indent=2, allow_nan=False) + "\n"
    if fmt == "html":
        return _html(report)
    if fmt == "markdown":
        return _markdown(report)
    raise ValueError("expected markdown, html or json")
