"""Pointwise Wilson intervals from integer counts in completed periods."""

from dataclasses import dataclass
from math import sqrt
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
