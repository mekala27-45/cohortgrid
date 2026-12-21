import csv, json
from datetime import date, datetime
from pathlib import Path
from .models import Event

class IngestError(ValueError): pass

def parse_day(value):
    text=str(value).strip()
    try: return date.fromisoformat(text[:10])
    except ValueError:
        try: return datetime.fromisoformat(text.replace("Z","+00:00")).date()
        except ValueError as e: raise IngestError(f"invalid date: {value}") from e

def validate(rows):
    events=[]; seen=set(); dup=0; errors=[]
    for i,row in enumerate(rows,1):
        try:
            user=str(row.get("user_id","")).strip()
            if not user: raise IngestError("missing user_id")
            raw=row.get("date") or row.get("timestamp") or row.get("day")
            if raw is None: raise IngestError("missing date")
            ev=Event(user,parse_day(raw),str(row.get("event_type") or "active").strip() or "active",str(row.get("segment") or "all").strip() or "all")
        except IngestError as e:
            errors.append(f"row {i}: {e}"); continue
        key=(ev.user_id,ev.day,ev.event_type,ev.segment)
        if key in seen: dup+=1; continue
        seen.add(key); events.append(ev)
    if errors: raise IngestError("; ".join(errors[:10]))
    if not events: raise IngestError("no events")
    return sorted(events,key=lambda e:(e.day,e.user_id)),dup

def load(path):
    p=Path(path)
    if p.suffix.lower()==".json":
        data=json.loads(p.read_text())
        rows=data["events"] if isinstance(data,dict) else data
        return validate(rows)
    with p.open(newline="") as f: return validate(list(csv.DictReader(f)))
