"""Per-date overrides: skip a day, replace its alarms, or add one-offs.

Stored with key2 = "YYYY-MM-DD#<id>" so a date range is a single
BETWEEN query.
"""

import time
from datetime import date, timedelta

from .resolver import parse_hhmm
from .rules import validate_alarm_fields
from .utils import authenticate, create_id, delete_item, format_response, public, put_item, query_items

MODES = ("skip", "replace", "add")
MAX_ALARMS_PER_OVERRIDE = 10


def list_overrides(from_date, to_date):
    return query_items("override", f"{from_date.isoformat()}#", f"{to_date.isoformat()}#~")


def prune_old_overrides(today):
    """Overrides more than 30 days in the past are just clutter."""
    cutoff = today - timedelta(days=30)
    for o in list_overrides(date(2000, 1, 1), cutoff):
        delete_item("override", o["key2"])


def _date_range(body):
    try:
        from_date = date.fromisoformat(str(body.get("from")))
        to_date = date.fromisoformat(str(body.get("to")))
    except ValueError:
        return None, None
    if to_date < from_date or (to_date - from_date).days > 400:
        return None, None
    return from_date, to_date


@authenticate
def list_overrides_route(event, phone, body):
    from_date, to_date = _date_range(body)
    if from_date is None:
        return format_response(event=event, http_code=400, body="Bad date range")
    overrides = [public(o) for o in list_overrides(from_date, to_date)]
    return format_response(event=event, http_code=200, body={"overrides": overrides})


@authenticate
def save_override_route(event, phone, body):
    try:
        on_date = date.fromisoformat(str(body.get("date")))
    except ValueError:
        return format_response(event=event, http_code=400, body="Bad date")
    mode = body.get("mode")
    if mode not in MODES:
        return format_response(event=event, http_code=400, body="Mode must be skip, replace or add")

    alarms = []
    if mode != "skip":
        raw_alarms = body.get("alarms") or []
        if not isinstance(raw_alarms, list) or not raw_alarms:
            return format_response(event=event, http_code=400, body="Add at least one alarm time")
        if len(raw_alarms) > MAX_ALARMS_PER_OVERRIDE:
            return format_response(event=event, http_code=400, body=f"Max {MAX_ALARMS_PER_OVERRIDE} alarms")
        for a in raw_alarms:
            song_id = (a or {}).get("song_id") or None
            error = validate_alarm_fields((a or {}).get("time"), song_id)
            if error:
                return format_response(event=event, http_code=400, body=error)
            alarms.append({"time": parse_hhmm(a["time"]).strftime("%H:%M"), "song_id": song_id})

    # Editing an override's date means moving it: drop the old record first.
    override_id = body.get("id") or f"o_{create_id(8)}"
    old_date = body.get("old_date")
    if body.get("id") and old_date and old_date != on_date.isoformat():
        delete_item("override", f"{old_date}#{override_id}")

    item = {
        "key1": "override",
        "key2": f"{on_date.isoformat()}#{override_id}",
        "id": override_id,
        "date": on_date.isoformat(),
        "mode": mode,
        "alarms": alarms,
        "note": str(body.get("note", "")).strip()[:100],
        "updated": int(time.time()),
    }
    put_item(item)
    prune_old_overrides(date.today())
    return format_response(event=event, http_code=200, body={"override": public(item)})


@authenticate
def delete_override_route(event, phone, body):
    delete_item("override", f"{body.get('date')}#{body.get('id')}")
    return format_response(event=event, http_code=200, body="Deleted")
