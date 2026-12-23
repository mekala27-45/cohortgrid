from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date, timedelta
from .intervals import estimate_curves
from .models import Cell, Report, event_order

def period_start(day,grain):
    if grain=="weekly": return day-timedelta(days=day.weekday())
    if grain=="monthly": return day.replace(day=1)
    raise ValueError("grain must be weekly or monthly")

def add_periods(start,n,grain):
    if grain=="weekly": return start+timedelta(days=7*n)
    month=start.month-1+n; return date(start.year+month//12,month%12+1,1)

def period_index(start,day,grain):
    p=period_start(day,grain)
    if grain=="weekly": return (p-start).days//7
    return (p.year-start.year)*12+p.month-start.month

def label(start,grain): return start.isoformat() if grain=="weekly" else start.strftime("%Y-%m")


def _curves(cells, members, active, segment_of, intervals):
    """Accumulate both curves from the same mature cells as the matrix."""
    eligible = Counter()
    retained = Counter()
    # Keep a segment even if its first cohort has not matured yet.
    sizes = {seg: Counter() for seg in sorted(set(segment_of.values()))}
    counts = {seg: Counter() for seg in sizes}
    for cell in cells:
        if not cell.mature:
            continue
        start, period = cell.cohort_start, cell.period_index
        eligible[period] += cell.size
        retained[period] += cell.retained
        for segment, size in members[start].items():
            sizes[segment][period] += size
        for user in active.get((start, period), ()):
            counts[segment_of[user]][period] += 1

    weighted = {period: retained[period] / size for period, size in eligible.items()}
    segments = {
        segment: {period: counts[segment][period] / size for period, size in totals.items()}
        for segment, totals in sizes.items()
    }
    estimates = estimate_curves(cells, retained, eligible, counts, sizes) if intervals else None
    return weighted, segments, estimates


def validate_periods(grain, max_periods):
    if grain not in ("weekly", "monthly"):
        raise ValueError("grain must be weekly or monthly")
    if type(max_periods) is not int or max_periods < 1:
        raise ValueError("max_periods must be a positive integer")


def build(events, duplicates=0, grain="weekly", observation_end=None, max_periods=12,
          signup_event="signup", *, intervals=False, transitions=False):
    validate_periods(grain, max_periods)
    # Establish the observation window before assigning users, even when
    # a later signup would otherwise override their first activity.
    events = sorted(
        (e for e in events if observation_end is None or e.day <= observation_end),
        key=lambda e: event_order(e, signup_event),
    )
    if not events and observation_end is None:
        raise ValueError("no events")
    obs = observation_end or events[-1].day
    first_activity = {}
    signups = {}
    segment_of = {}
    for event in events:
        first_activity.setdefault(event.user_id, event.day)
        segment_of.setdefault(event.user_id, event.segment)
        if event.event_type == signup_event:
            signups.setdefault(event.user_id, event.day)
    first = first_activity | signups
    starts = {user: period_start(day, grain) for user, day in first.items()}
    members = defaultdict(Counter)
    for user, start in starts.items():
        members[start][segment_of[user]] += 1

    active = defaultdict(set)
    for event in events:
        start = starts[event.user_id]
        idx = period_index(start, event.day, grain)
        if 0 <= idx < max_periods:
            active[start, idx].add(event.user_id)

    cells = []
    sizes = {}
    overlaps = {} if transitions else None
    # Test the cutoff itself. The next period can start beyond date.max.
    closes_period = (obs.weekday() == 6 if grain == "weekly"
                     else obs.day == monthrange(obs.year, obs.month)[1])
    for start in sorted(members):
        cohort = label(start, grain)
        size = sum(members[start].values())
        sizes[cohort] = size
        cutoff = period_index(start, obs, grain)
        for idx in range(min(max_periods, cutoff + 1)):
            mature = idx < cutoff or closes_period
            retained = len(active.get((start, idx), ())) if mature else None
            rate = retained / size if mature else None
            cells.append(Cell(cohort, start, size, idx, retained, rate, mature))
            if overlaps is not None and mature and idx:
                # Intersect while we still know who was active. Marginal counts
                # cannot distinguish the same two users from two replacements.
                later = active.get((start, idx), set())
                overlaps[start, idx] = tuple(
                    len(later.intersection(active.get((start, earlier), ())))
                    for earlier in range(idx)
                )
    weighted, segments, estimates = _curves(cells, members, active, segment_of, intervals)
    flags=[]
    by_cohort=defaultdict(list)
    for c in cells:
        if c.mature: by_cohort[c.cohort].append(c)
    for cohort,rows in by_cohort.items():
        rows.sort(key=lambda c:c.period_index)
        # Mature cells for a cohort share the same denominator. Compare
        # counts so a drop of exactly 25 percentage points always qualifies.
        last = rows[-1]
        if last.size < 5:
            continue
        for a,b in zip(rows,rows[1:]):
            if 100 * (a.retained - b.retained) >= 25 * b.size:
                flags.append({
                    "cohort": cohort, "period_index": b.period_index, "kind": "sharp_drop",
                    "from_rate": round(a.rate, 4), "to_rate": round(b.rate, 4),
                })
        if last.period_index >= 2 and 100 * last.retained < 15 * last.size:
            flags.append({
                "cohort": cohort, "period_index": last.period_index,
                "kind": "low_retention", "rate": round(last.rate, 4),
            })
    return Report(grain, obs, len(first), len(events), duplicates, cells, weighted,
                  segments, flags, sizes, intervals=estimates, overlaps=overlaps)
