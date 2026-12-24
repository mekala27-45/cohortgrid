"""Separate a weighted retention change into cohort mix and within-cohort changes."""

import csv
from dataclasses import astuple, dataclass, fields
from io import StringIO

from .intervals import paired_interval
from .models import Report


@dataclass(frozen=True)
class PeriodChange:
    """Aggregate counts and signed rate differences in fractional units."""

    baseline: int
    target: int
    baseline_eligible: int
    baseline_retained: int
    matched_eligible: int
    matched_baseline_retained: int
    target_retained: int
    matched_cohorts: int
    weighted_change: float
    mix_change: float
    within_change: float


def _completed(report):
    by_period = {}
    for cell in report.cells:
        if cell.mature:
            by_period.setdefault(cell.period_index, {})[cell.cohort_start] = cell
    return by_period


def _compare(completed, baseline, target):
    later = completed[target]
    earlier = completed[baseline]
    # Every cohort that finished the target also finished the earlier period.
    # Keep the same users in the denominator even if nobody returned.
    baseline_eligible = sum(cell.size for cell in earlier.values())
    baseline_retained = sum(cell.retained for cell in earlier.values())
    matched_eligible = sum(cell.size for cell in later.values())
    matched_retained = sum(earlier[start].retained for start in later)
    target_retained = sum(cell.retained for cell in later.values())

    def change_from_baseline(retained):
        # Subtract counts on a common denominator before rounding. Subtracting
        # the rates 5/12 and 8/12 would miss an exact 25 percentage point drop.
        numerator = retained * baseline_eligible - baseline_retained * matched_eligible
        return numerator / (matched_eligible * baseline_eligible)

    return PeriodChange(
        baseline=baseline,
        target=target,
        baseline_eligible=baseline_eligible,
        baseline_retained=baseline_retained,
        matched_eligible=matched_eligible,
        matched_baseline_retained=matched_retained,
        target_retained=target_retained,
        matched_cohorts=len(later),
        weighted_change=change_from_baseline(target_retained),
        mix_change=change_from_baseline(matched_retained),
        within_change=(target_retained - matched_retained) / matched_eligible,
    )


def compare_periods(report: Report, baseline: int, target: int) -> PeriodChange | None:
    """Compare two cohort ages. Return None until at least one cohort finishes both."""
    if type(baseline) is not int or type(target) is not int or not 0 <= baseline < target:
        raise ValueError("period indices must be integers with 0 <= baseline < target")
    completed = _completed(report)
    if target not in completed:
        return None
    return _compare(completed, baseline, target)


def _pair_csv(report, columns, row):
    output = StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["cutoff", "grain", *columns])
    completed = _completed(report)
    for target in sorted(completed):
        for baseline in range(target):
            change = _compare(completed, baseline, target)
            writer.writerow([report.observation_end.isoformat(), report.grain,
                             *row(change, completed[target])])
    return output.getvalue()


def changes_csv(report: Report) -> str:
    """Export every available pair by target period, then baseline period."""
    return _pair_csv(report, [f.name for f in fields(PeriodChange)], lambda c, _: astuple(c))


def _transition_rows(report: Report, *, bounds: bool) -> str:
    if report.overlaps is None:
        raise ValueError("build the report with transitions=True to measure joint activity")

    def counts(change, matched):
        a, b = change.baseline, change.target
        both = sum(report.overlaps[start, b][a] for start in matched)
        earlier_only = change.matched_baseline_retained - both
        later_only = change.target_retained - both
        neither = change.matched_eligible - both - earlier_only - later_only
        row = a, b, change.matched_eligible, both, earlier_only, later_only, neither
        if not bounds:
            return row
        interval = paired_interval(earlier_only, later_only, change.matched_eligible)
        return (*row, interval.within_change, interval.lower, interval.upper)

    columns = ["baseline", "target", "matched_eligible", "both", "earlier_only",
               "later_only", "neither"]
    if bounds:
        columns += ["within_change", "lower_95", "upper_95"]
    return _pair_csv(report, columns, counts)


def transitions_csv(report: Report) -> str:
    """Count mutually exclusive activity states across matched, completed periods."""
    return _transition_rows(report, bounds=False)


def paired_csv(report: Report) -> str:
    """Add a signed change and pointwise bounds to each completed pair."""
    return _transition_rows(report, bounds=True)
