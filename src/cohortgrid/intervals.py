"""Pointwise intervals from integer counts in completed periods."""

from dataclasses import dataclass
from math import expm1, log, log1p, sqrt
from statistics import NormalDist


LEVEL = 0.95
Z = NormalDist().inv_cdf((1 + LEVEL) / 2)


@dataclass(frozen=True)
class Estimate:
    retained: int
    eligible: int
    lower: float
    upper: float


def wilson(retained: int, eligible: int) -> Estimate:
    """An unavailable period has no estimate and must be omitted by the caller."""
    if type(retained) is not int or type(eligible) is not int:
        raise ValueError("counts must be integers")
    if eligible <= 0 or not 0 <= retained <= eligible:
        raise ValueError("expected 0 <= retained <= eligible and eligible > 0")
    p = retained / eligible
    center = retained + Z * Z / 2
    half = Z * sqrt(eligible * p * (1 - p) + Z * Z / 4)
    denominator = eligible + Z * Z
    lower = 0.0 if retained == 0 else (center - half) / denominator
    upper = 1.0 if retained == eligible else (center + half) / denominator
    return Estimate(retained, eligible, lower, upper)


@dataclass
class Intervals:
    weighted: dict[int, Estimate]
    cohorts: dict[str, dict[int, Estimate]]
    segments: dict[str, dict[int, Estimate]]
    method: str = "wilson"
    confidence_level: float = LEVEL


def estimate_curves(cells, retained, eligible, counts, sizes):
    # Only completed cells enter eligible and sizes. A zero numerator is
    # meaningful, whereas a missing denominator means no observation yet.
    cohorts = {}
    for cell in cells:
        if cell.mature:
            cohorts.setdefault(cell.cohort, {})[cell.period_index] = wilson(cell.retained, cell.size)
    return Intervals(
        weighted={i: wilson(retained[i], n) for i, n in eligible.items()},
        cohorts=cohorts,
        segments={
            name: {i: wilson(counts[name][i], n) for i, n in totals.items()}
            for name, totals in sizes.items()
        },
    )


@dataclass(frozen=True)
class PairedInterval:
    within_change: float
    lower: float
    upper: float


def _change_bounds(count: int, n: int) -> tuple[float, float]:
    """Invert each binomial Chernoff tail at (1 - LEVEL) / 4."""
    budget = log(4 / (1 - LEVEL)) / n
    if count == 0:
        return 0.0, -expm1(-budget)
    if count == n:
        return 1 + expm1(-budget), 1.0

    p = count / n

    def endpoint(outside):
        # KL(p || q) increases monotonically away from p on either side.
        # Return the outer bracket to avoid rounding the interval inward.
        inside = p
        for _ in range(60):
            q = (inside + outside) / 2
            if q == inside or q == outside:
                break
            divergence = (p * log1p((p - q) / q)
                          + (1 - p) * log1p((q - p) / (1 - q)))
            if divergence > budget:
                outside = q
            else:
                inside = q
        return outside

    return endpoint(0.0), endpoint(1.0)


def paired_interval(earlier_only: int, later_only: int, matched_eligible: int) -> PairedInterval:
    """Conservative pointwise 95% bounds for the change on the same users.

    Each user's contribution is -1, +1 or 0. Both and neither contribute
    zero but stay in the denominator. With independent, identically
    distributed user pairs, each direction has a binomial marginal.
    A union bound over four tails allows dependence between directions.
    """
    if any(type(x) is not int for x in (earlier_only, later_only, matched_eligible)):
        raise ValueError("counts must be integers")
    if (matched_eligible <= 0 or min(earlier_only, later_only) < 0
            or earlier_only + later_only > matched_eligible):
        raise ValueError("expected disjoint counts within a positive matched population")
    lost_low, lost_high = _change_bounds(earlier_only, matched_eligible)
    gained_low, gained_high = _change_bounds(later_only, matched_eligible)
    return PairedInterval(
        (later_only - earlier_only) / matched_eligible,
        gained_low - lost_high,
        gained_high - lost_low,
    )
