"""Self-contained HTML for reports built with intervals=True."""

from html import escape
from itertools import groupby

from .models import Report
from .segment_labels import labeled_segments


def _groups(report: Report):
    for name, curve in labeled_segments(report.intervals.segments):
        yield f"Segment · {name}", curve
    for cohort, cells in groupby(report.cells, key=lambda c: c.cohort):
        size = report.cohort_sizes[cohort]
        unit = "user" if size == 1 else "users"
        estimates = report.intervals.cohorts.get(cohort, {})
        # Retain open periods in the matrix without inventing an estimate.
        yield f"Cohort · {cohort} · {size} {unit}", {
            cell.period_index: estimates.get(cell.period_index) for cell in cells
        }


# The report is a single offline document. The only dynamic style values are
# numeric percentages derived from aggregate counts.
_STYLE = """
*{box-sizing:border-box}
body{max-width:960px;margin:auto;padding:3rem 4%;color:#241e30;background:#fffefa;
 font:16px/1.5 system-ui,sans-serif;font-variant-numeric:tabular-nums}
header{border-top:4px solid #452375;padding-top:1rem;color:#552c8a;font-weight:650}
h1{font:normal clamp(2rem,5vw,3.4rem)/1.15 Georgia,serif;letter-spacing:-.04em;margin:.4em 0}
h2,summary{font-size:1.1rem;font-weight:650}
h2{margin:2rem 0 .75rem}
p{font-size:.94rem;color:#5d5768}
.lead{padding:.8rem 1rem;color:#352456;background:#f4effa;border-left:3px solid #764eaa}
.lead strong{font-size:1.2rem}
table{width:100%;border-collapse:collapse;text-align:right}
th,td{padding:.7rem .4rem;border-bottom:1px solid #e3dfe6}
thead{font-size:.8rem;color:#5e566d;background:#f2eff8}
th:first-child{text-align:left}
th:last-child{width:30%}
summary{cursor:pointer;padding:.85rem 0;overflow-wrap:anywhere}
summary:hover,summary:focus-visible{color:#653ba0}
details{border-top:1px solid #e3dfe6}
details[open]{padding-bottom:1.5rem}
.track{position:relative;height:4px;margin:0 7px;border-radius:2px;background:#e7e1ec}
.track i,.track b{position:absolute;display:block;top:-1px;border-radius:4px}
.track i{height:6px;background:#9574c3}
.track b{height:12px;width:12px;top:-4px;transform:translateX(-50%);border-radius:50%;
 background:#4c2b80;box-shadow:0 0 0 2px #fff}
footer{border-top:1px solid #d8d3de;margin-top:2rem}
@media(max-width:620px){
 body{padding:1.25rem 3%}table{font-size:.8rem}thead{font-size:.74rem}
 th,td{padding:.65rem .2rem;overflow-wrap:anywhere}th:last-child,td:last-child,.guide{display:none}
 summary{font-size:.97rem}
}
@media print{body{padding:0}summary,h2{break-after:avoid}tr{break-inside:avoid}}
"""


def _table(title, curve):
    if not curve:
        return "<p>No completed periods yet.</p>"
    rows = [
        f'<table aria-label="{escape(title)}"><thead><tr><th>Period</th>'
        "<th>Active / eligible</th><th>Retention</th><th>95% Wilson interval</th>"
        '<th aria-hidden="true">0% to 100%</th></tr></thead><tbody>'
    ]
    for i, c in sorted(curve.items()):
        if c is None:
            rows.append(f'<tr><th scope="row">P{i}</th><td></td><td>immature</td><td></td><td></td></tr>')
            continue
        rate = c.retained / c.eligible
        lo, hi = c.lower, c.upper
        rows.append(
            f'<tr><th scope="row">P{i}</th><td>{c.retained} / {c.eligible}</td>'
            f"<td><strong>{rate:.1%}</strong></td><td>{lo:.1%} to {hi:.1%}</td>"
            '<td aria-hidden="true"><div class="track">'
            f'<i style="left:{lo:.3%};width:{hi - lo:.3%}"></i>'
            f'<b style="left:{rate:.3%}"></b></div></td></tr>'
        )
    return "\n".join(rows + ["</tbody></table>"])


def _first_return(report):
    value = report.intervals.weighted.get(1)
    if value is None:
        return ""
    when = "week 1" if report.grain == "weekly" else "month 1"
    excluded = report.users - value.eligible
    note = ""
    if excluded:
        who = "1 user has" if excluded == 1 else f"{excluded:,} users have"
        note = f" {who} yet to complete that period."
    return (
        f'<p class="lead"><strong>{value.retained / value.eligible:.1%}</strong> '
        f"retention in {when}. {value.retained:,} of {value.eligible:,} eligible "
        f"{'user' if value.eligible == 1 else 'users'} "
        f"returned.{note}</p>"
    )


def _flag_text(flag, cohorts):
    cohort = flag["cohort"]
    i = flag["period_index"]
    # Stored flag rates are rounded. Use the same counts as the table.
    value = cohorts[cohort][i]
    rate = f"{value.retained / value.eligible:.1%}"
    if flag["kind"] == "sharp_drop":
        previous = cohorts[cohort][i - 1]
        return (
            f"{cohort} retention fell from {previous.retained / previous.eligible:.1%} "
            f"in P{i - 1} to {rate} in P{i}."
        )
    if rate == "15.0%":
        return (
            f"In the {cohort} cohort, {value.retained:,} of {value.eligible:,} users returned in P{i}. "
            "Retention was below 15% before rounding."
        )
    return f"{cohort} retention was {rate} in P{i}, below the 15% threshold."


def render_intervals(report: Report):
    day = report.observation_end.isoformat()
    lines = [
        '<!doctype html><html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        f"<title>Cohort retention through {day}</title><style>{_STYLE}</style></head><body>",
        f"<header>CohortGrid · {escape(report.grain.capitalize())} report</header>",
        f"<main><h1>Retention through {day}</h1>",
    ]
    if not report.events:
        lines.append(f"<p>No events on or before {day}.</p>")
    else:
        totals = [(report.users, "user"), (report.events, "event"), (len(report.cohort_sizes), "cohort")]
        counts = " · ".join(f"{n:,} {name}{'' if n == 1 else 's'}" for n, name in totals)
        lines.append(f"<p>{counts}</p>")
        lines.extend([
            _first_return(report),
            "<h2>Weighted retention with 95% Wilson intervals</h2>",
            "<p>P0 covers signup or first activity. Only completed periods contribute to aggregate rates. "
            '<span class="guide">Each bar spans the interval and the dot marks the observed rate.</span></p>',
            _table("Weighted retention", report.intervals.weighted),
            "<h2>Segments and cohorts</h2>",
        ])
        for title, curve in _groups(report):
            lines.extend([f"<details><summary>{escape(title)}</summary>",
                          _table(title, curve), "</details>"])
        lines.extend(["<h2>Flags</h2>", "<ul>"])
        for flag in report.flags:
            lines.append(f"<li>{escape(_flag_text(flag, report.intervals.cohorts))}</li>")
        if not report.flags:
            lines.append("<li>None</li>")
        lines.extend([
            "</ul>",
            "<footer><p>Each 95% Wilson interval assumes independent users with a common "
            "probability of activity. The eligible population can change between periods. "
            "These ranges do not test differences between groups.</p></footer>",
        ])
    return "\n".join(lines + ["</main></body></html>\n"])
