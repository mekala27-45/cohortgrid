"""Explain changes in completed-period retention between two event dates."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import date

from .cohorts import build
from .models import Event


def _completed(events, cutoff, grain, max_periods):
    report = build(events, grain=grain, observation_end=cutoff, max_periods=max_periods)
    periods = defaultdict(dict)
    for cell in report.cells:
        if cell.mature:
            periods[cell.period_index][cell.cohort] = (cell.retained, cell.size)
    return periods


def _totals(cells):
    retained = sum(k for k, _ in cells.values())
    eligible = sum(n for _, n in cells.values())
    return _measure(retained, eligible)


def _measure(retained, eligible):
    return {
        "retained": retained,
        "eligible": eligible,
        "rate": retained / eligible if eligible else None,
    }


def _period(index, old, new):
    before, after = _totals(old), _totals(new)
    n0, n1 = before["eligible"], after["eligible"]
    k0, k1 = before["retained"], after["retained"]

    def points(dk, dn):
        # Difference of pooled rates with a common denominator. Integer
        # numerators keep exactly offsetting changes visible even at zero net.
        return 100 * (dk * n0 - k0 * dn) / (n0 * n1) if n0 and n1 else None

    # Count changes at the cohort level before pooling. Two newly complete
    # cohorts can move the rate in opposite directions and cancel out.
    changes = []
    for name in sorted(old.keys() | new.keys()):
        if old.get(name) == new.get(name):
            continue
        old_k, old_n = old.get(name, (0, 0))
        new_k, new_n = new.get(name, (0, 0))
        changes.append({
            "cohort": name,
            "kind": "new" if not old_n else "removed" if not new_n else "revised",
            "before": _measure(old_k, old_n),
            "after": _measure(new_k, new_n),
            "contribution_pp": points(new_k - old_k, new_n - old_n),
        })

    def contribution(rows):
        dk = sum(r["after"]["retained"] - r["before"]["retained"] for r in rows)
        dn = sum(r["after"]["eligible"] - r["before"]["eligible"] for r in rows)
        return {
            "retained_delta": dk,
            "eligible_delta": dn,
            "contribution_pp": points(dk, dn),
            "cohorts": [r["cohort"] for r in rows],
        }

    # An observed signup can move a previously active user to a later cohort.
    # Include the old cohort even if it has no members left at the second date.
    return {
        "period_index": index,
        "before": before,
        "after": after,
        "change_pp": points(k1 - k0, n1 - n0),
        "newly_mature": contribution([r for r in changes if r["kind"] == "new"]),
        "revised": contribution([r for r in changes if r["kind"] != "new"]),
        "cohort_changes": changes,
    }


def compare(events: Iterable[Event], before: date, after: date, *,
            grain: str = "weekly", max_periods: int = 12) -> dict:
    """Rebuild both snapshots independently from one source, including cutoff days."""
    if before >= after:
        raise ValueError("the first observation date must precede the second")
    if grain not in ("weekly", "monthly"):
        raise ValueError("grain must be weekly or monthly")
    if type(max_periods) is not int or max_periods < 1:
        raise ValueError("max_periods must be a positive integer")
    source = [event for event in events if event.day <= after]
    old = _completed(source, before, grain, max_periods)
    new = _completed(source, after, grain, max_periods)
    return {
        "grain": grain,
        "before": before.isoformat(),
        "after": after.isoformat(),
        "periods": [
            _period(i, old.get(i, {}), new.get(i, {}))
            for i in sorted(old.keys() | new.keys())
        ],
    }
