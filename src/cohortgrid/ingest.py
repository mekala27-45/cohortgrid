import csv
import json
import math
import re
from collections.abc import Iterable, Mapping
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .models import Event, event_order


class IngestError(ValueError):
    pass


_OFFSET = re.compile(r"[+-]\d{2}:?(\d{2})(?::?(\d{2}))?(?:[.,]\d+)?$")


def parse_day(value):
    # Validate the whole timestamp before keeping the date in its original offset.
    try:
        text = str(value).strip()
        stamp = datetime.fromisoformat(text)
        # datetime normalizes offsets such as +00:90 to +01:30.
        offset = _OFFSET.search(text) if stamp.tzinfo else None
        if offset and any(int(part) >= 60 for part in offset.groups("0")):
            raise ValueError
        return stamp.date()
    except ValueError:
        raise IngestError("invalid date: expected an ISO date or timestamp") from None


def _label(value, field, default=None):
    # These strings are used in reports or encoded for the run receipt.
    # Never turn an embedded record into a segment label.
    if value is None:
        value = ""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise IngestError(f"invalid {field}")
    if isinstance(value, float) and not math.isfinite(value):
        raise IngestError(f"invalid {field}")
    label = str(value).strip()
    try:
        label.encode("utf-8")
    except UnicodeEncodeError:
        raise IngestError(f"invalid {field}") from None
    if not label and default is None:
        raise IngestError(f"missing {field}")
    return label or default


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
            user = _label(row.get("user_id"), "user_id")
            raw = row.get("date") or row.get("timestamp") or row.get("day")
            if raw is None:
                raise IngestError("missing date")
            ev = Event(
                user,
                parse_day(raw),
                _label(row.get("event_type"), "event_type", "active"),
                _label(row.get("segment"), "segment", "all"),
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
    return sorted(events, key=event_order), dup


def _csv_rows(stream):
    # An unclosed quoted segment can otherwise absorb later rows, including
    # their user IDs, and turn them into a label in the aggregate report.
    reader = csv.reader(stream, strict=True)
    try:
        header = next(reader, [])
        if len(set(header)) != len(header):
            raise IngestError("duplicate CSV column name")
        for fields in reader:
            if not fields:
                continue
            if len(fields) > len(header):
                raise IngestError(f"extra CSV fields on line {reader.line_num}")
            # Omitted trailing optional fields keep their usual defaults.
            yield dict(zip(header, fields))
    except csv.Error as exc:
        raise IngestError(f"invalid CSV near line {reader.line_num}: {exc}") from exc


def _unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise IngestError("duplicate JSON key")
    return obj


def _json_decimal(token):
    # Keep the existing spelling whenever converting to float preserves the label.
    # Otherwise distinct users could collapse into one before duplicate removal.
    number = float(token)
    if not math.isfinite(number):
        return number  # rejected by _label with the row and field
    exact = Decimal(token)
    if Decimal(str(number)) == exact:
        return number
    # Mirror the fixed/scientific notation boundary used by str(float).
    # Never expand an arbitrary exponent into a string of zeros.
    if -4 <= exact.adjusted() < 16:
        whole, _, fraction = format(exact, "f").partition(".")
        return whole + "." + (fraction.rstrip("0") or "0")
    mantissa, exponent = format(exact, "e").split("e")
    return mantissa.rstrip("0").rstrip(".") + f"e{int(exponent):+03d}"


def load(path):
    p = Path(path)
    if p.suffix.lower() == ".json":
        try:
            data = json.loads(p.read_text(encoding="utf-8"), object_pairs_hook=_unique_object,
                              parse_float=_json_decimal)
        except IngestError:
            raise
        except json.JSONDecodeError as exc:
            raise IngestError(f"invalid JSON: {exc}") from exc
        except (ValueError, RecursionError, InvalidOperation):
            raise IngestError("invalid JSON: check encoding, number size and nesting") from None
        rows = data.get("events") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            raise IngestError("expected a JSON list or an object with an events list")
        return validate(rows)
    with p.open(newline="", encoding="utf-8-sig") as f:
        return validate(_csv_rows(f))
