from collections import defaultdict
from datetime import date, timedelta
from .models import Cell, Report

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

def build(events,duplicates=0,grain="weekly",observation_end=None,max_periods=12,signup_event="signup"):
    # Establish the observation window before assigning users, even when
    # a later signup would otherwise override their first activity.
    events = sorted(
        (e for e in events if observation_end is None or e.day <= observation_end),
        key=lambda e: e.day,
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
    cohorts = defaultdict(set)
    for user, day in first.items():
        cohorts[period_start(day, grain)].add(user)
    active=defaultdict(set)
    for e in events:
        s=period_start(first[e.user_id],grain); idx=period_index(s,e.day,grain)
        if 0<=idx<max_periods: active[(s,idx)].add(e.user_id)
    cells=[]; sizes={}
    for s in sorted(cohorts):
        size=len(cohorts[s]); sizes[label(s,grain)]=size
        for idx in range(max_periods):
            period_end=add_periods(s,idx+1,grain)-timedelta(days=1)
            mature=period_end<=obs
            if add_periods(s,idx,grain)>obs: break
            retained=len(active.get((s,idx),set()) & cohorts[s]) if mature else None
            cells.append(Cell(label(s,grain),s,size,idx,retained,(retained/size if mature and size else None),mature))
    weighted={}
    for idx in range(max_periods):
        rows=[c for c in cells if c.period_index==idx and c.mature]
        if rows: weighted[idx]=sum(c.retained for c in rows)/sum(c.size for c in rows)
    segments={}
    for seg in sorted(set(segment_of.values())):
        users={u for u,v in segment_of.items() if v==seg}
        # Reuse matrix logic without recursion into segments by direct weighted calc.
        seg_cells=[]
        seg_cohorts=defaultdict(set)
        for u in users:
            s=period_start(first[u],grain); seg_cohorts[s].add(u)
        for s, members in seg_cohorts.items():
            for idx in range(max_periods):
                if add_periods(s,idx+1,grain)-timedelta(days=1)<=obs:
                    seg_cells.append((idx,len(active.get((s,idx),set())&members),len(members)))
        segments[seg]={idx:sum(r for i,r,_ in seg_cells if i==idx)/sum(n for i,_,n in seg_cells if i==idx) for idx in range(max_periods) if any(i==idx for i,_,_ in seg_cells)}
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
    return Report(grain,obs,len(first),len(events),duplicates,cells,weighted,segments,flags,sizes)
