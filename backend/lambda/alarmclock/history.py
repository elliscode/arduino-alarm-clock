"""Alarm history: an audit trail of the last HISTORY_LIMIT alarms, plus one
CloudWatch line per alarm event.

The server only learns what the clock did from /device/sync, so history is
built there:

- An alarm whose time passed since the clock's previous check-in is recorded
  as "due". The clock rings from its own cached schedule, so it can ring
  while offline; "clock_offline" flags that the server couldn't watch it.
- When the clock reports an alarm id in "ringing", that entry becomes
  "ringing", with rang_at the first check-in that saw it.
- When the clock stops reporting it, the entry ends with how it ended:
  stopped_site (Stop on the site), snoozed, rang_out (hit max ring length)
  or stopped_clock (the button, or anything else on the clock itself).

An entry still "due" after its ring time means the clock never said it was
ringing: it was stopped in the first ~10 s (the clock's first report waits
for a song loop), or it didn't ring at all.

Every event is also printed as one JSON line with "log_type": "alarm", so
CloudWatch can filter them with { $.log_type = "alarm" }.
"""

import json
import time

from .utils import delete_item, get_item, public, put_item, query_items

HISTORY_KEY = "alarm_history"
HISTORY_LIMIT = 100
# The clock reports "not ringing" on its next loop after stopping, so a ring
# that hit max_ring is seen a little after at + max_ring, never well before.
RANG_OUT_SLACK_SECONDS = 30
# A stop/snooze from the site only explains an end that follows it this soon
# (matches the device command TTL).
END_REQUEST_TTL_SECONDS = 10 * 60
STATUSES = ("due", "ringing", "stopped_site", "snoozed", "rang_out", "stopped_clock")


def log_alarm(event_name, **fields):
    """One structured CloudWatch line per alarm event."""
    print(json.dumps({"log_type": "alarm", "event": event_name, **fields}, default=str, sort_keys=True))


def _entry_from_alarm(alarm, songs_by_id, now):
    song_id = alarm.get("song_id", "")
    return {
        "key1": HISTORY_KEY,
        "key2": alarm["id"],
        "id": alarm["id"],
        "at": alarm["at"],
        "date": alarm.get("date", ""),
        "time": alarm.get("time", ""),
        "source": alarm.get("source", ""),
        "label": alarm.get("label", ""),
        "song_id": song_id,
        "song_name": songs_by_id.get(song_id, {}).get("name", ""),
        "status": "due",
        "recorded": now,
    }


def _minimal_entry(alarm_id, now):
    """For an alarm the clock reports but the server has no record of."""
    return {
        "key1": HISTORY_KEY,
        "key2": alarm_id,
        "id": alarm_id,
        "at": now,
        "date": alarm_id.rpartition("@")[2] if "@" in alarm_id else "",
        "time": "",
        "source": "snooze" if alarm_id.startswith("z_") else "",
        "label": "",
        "song_id": "",
        "song_name": "",
        "status": "due",
        "recorded": now,
    }


def _log_fields(entry):
    return {k: v for k, v in public(entry).items() if k not in ("recorded",)}


def list_history():
    return sorted((public(i) for i in query_items(HISTORY_KEY)), key=lambda e: e["at"], reverse=True)


def _trim():
    entries = sorted(query_items(HISTORY_KEY), key=lambda e: e["at"], reverse=True)
    for old in entries[HISTORY_LIMIT:]:
        delete_item(HISTORY_KEY, old["key2"])


def record_due(due_alarms, songs_by_id, clock_offline, now):
    """Record each alarm whose time passed since the last check-in (once)."""
    added = False
    for alarm in due_alarms:
        if get_item(HISTORY_KEY, alarm["id"]) is not None:
            continue
        entry = _entry_from_alarm(alarm, songs_by_id, now)
        entry["clock_offline"] = clock_offline
        put_item(entry)
        log_alarm("alarm_due", **_log_fields(entry))
        added = True
    if added:
        _trim()


def record_ringing_change(previous_id, ringing_id, now, max_ring_seconds, alarms=(), songs_by_id=None):
    """Called on every sync with what the clock reported last time and now."""
    if previous_id == ringing_id:
        return
    if previous_id:
        _end(previous_id, now, max_ring_seconds)
    if ringing_id:
        _start(ringing_id, now, alarms, songs_by_id or {})


def _start(alarm_id, now, alarms, songs_by_id):
    entry = get_item(HISTORY_KEY, alarm_id)
    added = entry is None
    if added:
        alarm = next((a for a in alarms if a["id"] == alarm_id), None)
        entry = _entry_from_alarm(alarm, songs_by_id, now) if alarm else _minimal_entry(alarm_id, now)
    entry["status"] = "ringing"
    entry.setdefault("rang_at", now)
    put_item(entry)
    log_alarm("alarm_ringing", **_log_fields(entry))
    if added:
        _trim()


def _end(alarm_id, now, max_ring_seconds):
    entry = get_item(HISTORY_KEY, alarm_id) or _minimal_entry(alarm_id, now)
    request = entry.pop("end_request", None)
    if request and now - request["at"] <= END_REQUEST_TTL_SECONDS:
        status = request["reason"]
    elif now - entry["at"] >= max_ring_seconds - RANG_OUT_SLACK_SECONDS:
        status = "rang_out"
    else:
        status = "stopped_clock"
    entry["status"] = status
    entry["ended_at"] = now
    entry["rang_seconds"] = max(0, now - entry.get("rang_at", entry["at"]))
    put_item(entry)
    log_alarm("alarm_ended", **_log_fields(entry))


def request_end(alarm_id, reason, now, **details):
    """The site asked a ringing alarm to stop. Remembered so the end that
    follows is attributed to it, not to the clock's button."""
    log_alarm("alarm_end_requested", id=alarm_id, reason=reason, requested_at=now, **details)
    entry = get_item(HISTORY_KEY, alarm_id)
    if entry is None:
        return
    entry["end_request"] = {"reason": reason, "at": now, **details}
    put_item(entry)
