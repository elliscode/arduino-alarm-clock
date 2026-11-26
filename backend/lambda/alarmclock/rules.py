"""Weekly / daily alarm rules. "Daily" is just a rule with all seven days."""

import time

from .resolver import RANDOM_SONG_ID, parse_hhmm
from .songs import get_song
from .utils import authenticate, create_id, delete_item, format_response, get_item, public, put_item, query_items

MAX_RULES = 50


def list_rules():
    return sorted(query_items("rule"), key=lambda r: (r.get("time", ""), r.get("name", "")))


def validate_alarm_fields(time_value, song_id):
    """Shared by rules and overrides. Returns an error string or None."""
    try:
        parse_hhmm(str(time_value))
    except ValueError, AttributeError:
        return "Time must be HH:MM (24 hour)"
    if song_id and song_id != RANDOM_SONG_ID and get_song(song_id) is None:
        return "Unknown song"
    return None


@authenticate
def list_rules_route(event, phone, body):
    return format_response(event=event, http_code=200, body={"rules": [public(r) for r in list_rules()]})


@authenticate
def save_rule_route(event, phone, body):
    rule_id = body.get("id")
    if rule_id and get_item("rule", rule_id) is None:
        return format_response(event=event, http_code=404, body="Rule not found")
    if not rule_id and len(list_rules()) >= MAX_RULES:
        return format_response(event=event, http_code=400, body=f"Max {MAX_RULES} rules")

    name = str(body.get("name", "")).strip()[:60]
    days = body.get("days")
    if not isinstance(days, list) or not days or not all(isinstance(d, int) and 0 <= d <= 6 for d in days):
        return format_response(event=event, http_code=400, body="Pick at least one day")
    song_id = body.get("song_id") or None
    error = validate_alarm_fields(body.get("time"), song_id)
    if error:
        return format_response(event=event, http_code=400, body=error)

    rule_id = rule_id or f"r_{create_id(8)}"
    item = {
        "key1": "rule",
        "key2": rule_id,
        "id": rule_id,
        "name": name,
        "days": sorted(set(days)),
        "time": parse_hhmm(body["time"]).strftime("%H:%M"),
        "song_id": song_id,
        "enabled": bool(body.get("enabled", True)),
        "updated": int(time.time()),
    }
    put_item(item)
    return format_response(event=event, http_code=200, body={"rule": public(item)})


@authenticate
def delete_rule_route(event, phone, body):
    delete_item("rule", str(body.get("id", "")))
    return format_response(event=event, http_code=200, body="Deleted")
