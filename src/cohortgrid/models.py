from dataclasses import dataclass, field
from datetime import date
from .intervals import Intervals

@dataclass(frozen=True)
class Event:
    user_id: str
    day: date
    event_type: str = "active"
    segment: str = "all"


def event_order(event: Event, signup_event: str = "signup"):
    """Break same-day ties without relying on the order of the source rows."""
    return (
        event.day,
        event.user_id,
        event.event_type != signup_event,
        event.segment,
        event.event_type,
    )


@dataclass
class Cell:
    cohort: str
    cohort_start: date
    size: int
    period_index: int
    retained: int | None
    rate: float | None
    mature: bool

@dataclass
class Report:
    grain: str
    observation_end: date
    users: int
    events: int
    duplicates_removed: int
    cells: list[Cell]
    weighted: dict[int, float]
    segments: dict[str, dict[int, float]]
    flags: list[dict]
    cohort_sizes: dict[str, int] = field(default_factory=dict)
    intervals: Intervals | None = None
    # (cohort start, completed target) -> counts active in both periods,
    # indexed by the earlier period. No user identifiers leave build().
    overlaps: dict[tuple[date, int], tuple[int, ...]] | None = None
