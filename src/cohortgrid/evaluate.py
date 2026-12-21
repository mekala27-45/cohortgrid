from datetime import date
from .cohorts import build
from .ingest import validate
from .sample import sample_events

def run_evaluation():
    rows=[]
    # Cohort A: 4 users Jan 5 week, retained 4,3,2. Cohort B: 2 users Jan 12, retained 2,1, immature P2 at Jan 25.
    for u in range(4): rows.append({"user_id":f"a{u}","date":"2026-01-05","event_type":"signup","segment":"free"})
    for u in range(3): rows.append({"user_id":f"a{u}","date":"2026-01-13","segment":"free"})
    for u in range(2): rows.append({"user_id":f"a{u}","date":"2026-01-20","segment":"free"})
    for u in range(2): rows.append({"user_id":f"b{u}","date":"2026-01-12","event_type":"signup","segment":"pro"})
    rows.append({"user_id":"b0","date":"2026-01-20","segment":"pro"})
    rows.append(rows[0].copy())
    events,dup=validate(rows); r=build(events,dup,"weekly",date(2026,1,28),4)
    lookup={(c.cohort,c.period_index):c for c in r.cells}
    checks={
      "exact_matrix": lookup[("2026-01-05",1)].rate==0.75 and lookup[("2026-01-05",2)].rate==0.5 and lookup[("2026-01-12",1)].rate==0.5,
      "censoring": lookup[("2026-01-12",2)].mature is False and lookup[("2026-01-12",2)].rate is None,
      "dedupe": dup==1,
      "weighted": abs(r.weighted[1]-(4/6))<1e-9,
      "segment": r.segments["free"][2]==0.5 and r.segments["pro"][1]==0.5,
      "sample_runs": build(sample_events(),0,"weekly",date(2026,2,12),6).users==136,
    }
    return {"checks":checks,"passed":all(checks.values()),"cases":len(checks)}
