"""The Arduino's check-in endpoint plus the site routes that talk about the device.

/device/sync is the only route the board ever calls. It authenticates with a
static DEVICE_KEY (the board can't do SMS login) and gets back everything it
needs for the next 36 hours, already resolved to UTC epochs, so the firmware
never has to know about time zones, DST, rules or overrides.
"""

import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .overrides import list_overrides
from .resolver import resolve_dates, resolve_window, utc_offset_seconds
from .rules import list_rules
from .settings import get_settings
from .songs import compile_song, get_song, list_songs, RtttlError, to_device_string
from .utils import (
    authenticate,
    device_key_valid,
    device_response,
    format_response,
    get_item,
    get_source_ip,
    parse_body,
    public,
    put_item,
)

WINDOW_SECONDS = 36 * 60 * 60
# Include alarms that just passed, so one added at the last second (or a sync
# that lands a moment late) still rings. The board never rings anything older
# than its own boot time, so this can't cause a ring on power-up.
GRACE_SECONDS = 120
# Must match MAX_ALARMS / MAX_SONGS in arduino/alarm-clock/config.h.
DEVICE_MAX_ALARMS = 16
DEVICE_MAX_SONGS = 4
COMMAND_TTL_SECONDS = 10 * 60


def get_device_state():
    return get_item("device", "state") or {"key1": "device", "key2": "state"}


def _local_today(settings, now):
    return datetime.fromtimestamp(now, ZoneInfo(settings["timezone"])).date()


def _load_schedule(settings, from_date, to_date):
    songs = list_songs()
    valid_song_ids = {s["id"] for s in songs}
    default_song_id = settings["default_song_id"]
    if default_song_id not in valid_song_ids:
        default_song_id = songs[0]["id"]
    return list_rules(), list_overrides(from_date, to_date), songs, valid_song_ids, default_song_id


def upcoming_alarms(settings, now, window_seconds):
    today = _local_today(settings, now)
    days = window_seconds // 86400 + 2
    rules, overrides, songs, valid_ids, default_id = _load_schedule(
        settings, today - timedelta(days=1), today + timedelta(days=days)
    )
    alarms = resolve_window(
        now - GRACE_SECONDS, now + window_seconds, settings["timezone"], rules, overrides, valid_ids, default_id
    )
    return alarms, {s["id"]: s for s in songs}, default_id


def _take_pending_command(state, now):
    command = state.pop("pending_command", None)
    if not command or command.get("created", 0) + COMMAND_TTL_SECONDS < now:
        return None
    return command


def sync_route(event):
    body = parse_body(event.get("body"))
    if not device_key_valid(body.get("device_key")):
        return device_response(event, 403, "Bad device key")

    now = int(time.time())
    settings = get_settings()
    alarms, songs_by_id, default_id = upcoming_alarms(settings, now, WINDOW_SECONDS)
    alarms = alarms[:DEVICE_MAX_ALARMS]

    state = get_device_state()
    command = _take_pending_command(state, now)

    # Pick which songs to send. The default goes first (it's the board's
    # fallback for anything it doesn't have), then songs in alarm order, up to
    # what the board has room for. An alarm whose song didn't make the cut
    # plays the default instead.
    wanted = [default_id] + [a["song_id"] for a in alarms]
    if command and command.get("type") == "play":
        wanted.insert(1, command["song_id"])
    chosen = []
    for song_id in wanted:
        if song_id not in chosen and song_id in songs_by_id and len(chosen) < DEVICE_MAX_SONGS:
            chosen.append(song_id)
    device_songs = {}
    for song_id in chosen:
        try:
            song = songs_by_id[song_id]
            device_songs[song_id] = to_device_string(compile_song(song["rtttl"], song.get("note_length")))
        except RtttlError:
            pass  # saved songs are validated on save; this is belt and braces
    if default_id not in device_songs:
        default_id = next(iter(device_songs), "")

    def song_for(song_id):
        return song_id if song_id in device_songs else default_id

    max_ring = settings["max_ring_minutes"] * 60
    out_command = None
    if command and command.get("type") == "stop":
        out_command = {"type": "stop"}
    elif command and command.get("type") == "play":
        out_command = {"type": "play", "song": song_for(command["song_id"])}

    state.update(
        {
            "last_seen": now,
            "firmware": str(body.get("firmware", ""))[:40],
            "ip": get_source_ip(event),
            "ringing": str(body.get("ringing") or "")[:80] or None,
            "next_alarm_at": next((a["at"] for a in alarms if a["at"] > now), None),
        }
    )
    put_item(state)

    return device_response(
        event,
        200,
        {
            "now": now,
            "utc_offset": utc_offset_seconds(now, settings["timezone"]),
            "alarms": [
                {"id": a["id"], "at": a["at"], "song": song_for(a["song_id"]), "max_ring": max_ring} for a in alarms
            ],
            "default_song": default_id,
            "songs": device_songs,
            "command": out_command,
            "poll": settings["poll_seconds"],
        },
    )


@authenticate
def command_route(event, phone, body):
    command = body.get("command")
    now = int(time.time())
    if command == "stop":
        pending = {"type": "stop", "created": now}
    elif command == "play":
        song_id = body.get("song_id")
        if get_song(song_id) is None:
            return format_response(event=event, http_code=400, body="Unknown song")
        pending = {"type": "play", "song_id": song_id, "created": now}
    else:
        return format_response(event=event, http_code=400, body="Command must be stop or play")
    state = get_device_state()
    state["pending_command"] = pending
    put_item(state)
    return format_response(event=event, http_code=200, body="Sent, the clock picks it up on its next check-in")


@authenticate
def status_route(event, phone, body):
    now = int(time.time())
    settings = get_settings()
    state = public(get_device_state())
    alarms, songs_by_id, _ = upcoming_alarms(settings, now, 8 * 86400)
    next_alarm = next((a for a in alarms if a["at"] > now), None)
    if next_alarm:
        next_alarm = {**next_alarm, "song_name": songs_by_id.get(next_alarm["song_id"], {}).get("name", "")}
    last_seen = state.get("last_seen")
    # While ringing the board checks in every few seconds; otherwise every
    # poll_seconds. Three missed polls = call it offline.
    online = bool(last_seen) and now - last_seen < settings["poll_seconds"] * 3 + 30
    return format_response(
        event=event,
        http_code=200,
        body={"now": now, "device": state, "online": online, "next_alarm": next_alarm, "settings": settings},
    )


@authenticate
def preview_route(event, phone, body):
    try:
        from_date = date.fromisoformat(str(body.get("from")))
        to_date = date.fromisoformat(str(body.get("to")))
    except ValueError:
        return format_response(event=event, http_code=400, body="Bad date range")
    if to_date < from_date or (to_date - from_date).days > 62:
        return format_response(event=event, http_code=400, body="Bad date range")
    settings = get_settings()
    rules, overrides, songs, valid_ids, default_id = _load_schedule(settings, from_date, to_date)
    days = resolve_dates(from_date, to_date, rules, overrides, valid_ids, default_id)
    overrides_by_date = {}
    for o in overrides:
        overrides_by_date.setdefault(o["date"], []).append(public(o))
    return format_response(
        event=event,
        http_code=200,
        body={
            "days": days,
            "overrides": overrides_by_date,
            "songs": {s["id"]: s["name"] for s in songs},
            "default_song_id": default_id,
        },
    )
