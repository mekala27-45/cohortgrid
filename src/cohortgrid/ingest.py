import csv
import json
import math
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path

from .models import Event


class IngestError(ValueError):
    pass


def parse_day(value):
    # Validate the whole timestamp before keeping the date in its original offset.
    try:
        return datetime.fromisoformat(str(value).strip()).date()
    except ValueError as exc:
        raise IngestError(f"invalid date: {value}") from exc


def _user_id(value):
    if value is None:
        raise IngestError("missing user_id")
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise IngestError("invalid user_id")
    if isinstance(value, float) and not math.isfinite(value):
        raise IngestError("invalid user_id")
    user = str(value).strip()
    if not user:
        raise IngestError("missing user_id")
    return user


def validate(rows):
    if isinstance(rows, (str, bytes, Mapping)) or not isinstance(rows, Iterable):
        raise IngestError("expected a sequence of events")
    events = []
    seen = set()
    dup = 0
    errors = []
    for i, row in enumerate(rows, 1):
        try:
            if not isinstance(row, Mapping):
                raise IngestError("expected an event object")
            user = _user_id(row.get("user_id"))
            raw = row.get("date") or row.get("timestamp") or row.get("day")
            if raw is None:
                raise IngestError("missing date")
            ev = Event(
                user,
                parse_day(raw),
                str(row.get("event_type") or "active").strip() or "active",
                str(row.get("segment") or "all").strip() or "all",
            )
        except IngestError as exc:
            if len(errors) < 10:
                errors.append(f"row {i}: {exc}")
            continue
        if ev in seen:
            dup += 1
            continue
        seen.add(ev)
        events.append(ev)
    if errors:
        raise IngestError("; ".join(errors))
    if not events:
        raise IngestError("no events")
    return sorted(events, key=lambda e: (e.day, e.user_id)), dup


def load(path):
    p = Path(path)
    if p.suffix.lower() == ".json":
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise IngestError(f"invalid JSON: {exc}") from exc
        rows = data.get("events") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            raise IngestError("expected a JSON list or an object with an events list")
        return validate(rows)
    with p.open(newline="", encoding="utf-8") as f:
        return validate(csv.DictReader(f))
