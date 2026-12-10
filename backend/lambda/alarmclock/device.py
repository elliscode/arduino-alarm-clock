"""The Arduino's check-in endpoint plus the site routes that talk about the device.

/device/sync is the only route the board ever calls. It authenticates with a
static DEVICE_KEY (the board can't do SMS login) and gets back everything it
needs for the next 36 hours, already resolved to UTC epochs, so the firmware
never has to know about time zones, DST, rules or overrides.
"""

import json
import time
import traceback
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from . import history
from .overrides import list_overrides
from .resolver import RANDOM_SONG_ID, random_song, resolve_dates, resolve_window, utc_offset_seconds
from .rules import list_rules
from .settings import get_settings
from .snooze import SNOOZE_MINUTES, clear_snoozes, create_snooze, list_snoozes, snooze_alarms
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
# Include alarms that just passed, so one added at the last second, a sync that
# lands a moment late, or one that came due while the board was rebooting still
# rings. The board remembers (in EEPROM) the last alarm it rang, so this can't
# make one ring twice. Must match BOOT_CATCHUP_S in arduino/alarm-clock/config.h.
GRACE_SECONDS = 10 * 60
# Must match MAX_ALARMS / MAX_SONGS in arduino/alarm-clock/config.h.
DEVICE_MAX_ALARMS = 16
DEVICE_MAX_SONGS = 4
COMMAND_TTL_SECONDS = 10 * 60
# While ringing the board checks in at least every 60 s (RINGING_MAX_GAP_MS in
# config.h, plus an 8 s HTTP timeout). A "ringing" report older than this means
# the board went quiet (crashed, rebooted, lost Wi-Fi), so it can't be trusted.
RINGING_STALE_SECONDS = 90
# How far back a check-in looks for alarms that came due since the previous
# one, for the history. The clock caches 36 h, so it can't ring older ones.
MAX_DUE_LOOKBACK_SECONDS = WINDOW_SECONDS


# The board's boot records (arduino/alarm-clock/bootlog.cpp), sent with the
# first check-ins after each boot.
BOOT_LOG_INT_FIELDS = (
    "boot",
    "modem_ms",
    "wifi_ms",
    "ntp_ms",
    "sync_ms",
    "time_ms",
    "ntp_fails",
    "sync_fails",
    "sync_error",
)
BOOT_REASONS = ("unknown", "no_time", "stale_sync")
BOOT_LOG_MAX = 16


def clean_boot_log(raw):
    """The boot_log the board sent, reduced to known fields; None if it sent none."""
    if not isinstance(raw, list):
        return None
    out = []
    for record in raw[:BOOT_LOG_MAX]:
        if not isinstance(record, dict):
            continue
        entry = {}
        for field in BOOT_LOG_INT_FIELDS:
            value = record.get(field)
            entry[field] = value if isinstance(value, int) and not isinstance(value, bool) else 0
        if entry["boot"] <= 0:
            continue
        entry["reason"] = record.get("reason") if record.get("reason") in BOOT_REASONS else "unknown"
        out.append(entry)
    return out


def get_device_state():
    return get_item("device", "state") or {"key1": "device", "key2": "state"}


def _local_today(settings, now):
    return datetime.fromtimestamp(now, ZoneInfo(settings["timezone"])).date()


def _load_schedule(settings, from_date, to_date):
    songs = list_songs()
    valid_song_ids = {s["id"] for s in songs}
    return list_rules(), list_overrides(from_date, to_date), songs, valid_song_ids


def upcoming_alarms(settings, now, window_seconds, lookback_seconds=GRACE_SECONDS):
    """Schedule + snooze alarms with now - lookback <= at < now + window, sorted."""
    today = _local_today(settings, now)
    days = window_seconds // 86400 + 2
    back = lookback_seconds // 86400 + 1
    rules, overrides, songs, valid_ids = _load_schedule(
        settings, today - timedelta(days=back), today + timedelta(days=days)
    )
    start, end = now - lookback_seconds, now + window_seconds
    alarms = resolve_window(start, end, settings["timezone"], rules, overrides, valid_ids)
    alarms += snooze_alarms(start, end, settings["timezone"], valid_ids)
    alarms.sort(key=lambda a: a["at"])
    return alarms, {s["id"]: s for s in songs}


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
    state = get_device_state()
    previous_seen = state.get("last_seen")
    previous_ringing = state.get("ringing")
    clock_was_online = _is_online(state, settings, now)

    # Look back to the previous check-in too, so the history catches every
    # alarm that came due in between. The board only gets the usual window.
    lookback = GRACE_SECONDS
    if previous_seen:
        lookback = max(GRACE_SECONDS, min(now - previous_seen, MAX_DUE_LOOKBACK_SECONDS))
    all_alarms, songs_by_id = upcoming_alarms(settings, now, WINDOW_SECONDS, lookback_seconds=lookback)
    due = [a for a in all_alarms if previous_seen and previous_seen < a["at"] <= now]
    alarms = [a for a in all_alarms if a["at"] >= now - GRACE_SECONDS][:DEVICE_MAX_ALARMS]

    command = _take_pending_command(state, now)

    # Pick which songs to send: a play command's song first, then songs in
    # alarm order, up to what the board has room for. An alarm whose song
    # didn't make the cut gets a random one of the songs that did.
    wanted = [a["song_id"] for a in alarms]
    if command and command.get("type") == "play":
        wanted.insert(0, command["song_id"])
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

    def song_for(song_id, alarm_id=""):
        return song_id if song_id in device_songs else random_song(alarm_id, device_songs)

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
    boot_log = clean_boot_log(body.get("boot_log"))
    if boot_log is not None:
        boot_count = body.get("boot_count")
        state["boot_count"] = boot_count if isinstance(boot_count, int) and not isinstance(boot_count, bool) else None
        state["boot_log"] = boot_log
        state["boot_log_at"] = now
        print(json.dumps({"log_type": "boot", "boot_count": state["boot_count"], "boot_log": boot_log}))
    put_item(state)

    try:
        history.record_due(due, songs_by_id, clock_offline=not clock_was_online, now=now)
        history.record_ringing_change(previous_ringing, state["ringing"], now, max_ring, all_alarms, songs_by_id)
    except Exception:
        # History is an audit trail; never let it stop the clock syncing.
        traceback.print_exc()

    return device_response(
        event,
        200,
        {
            "now": now,
            "utc_offset": utc_offset_seconds(now, settings["timezone"]),
            "alarms": [
                {"id": a["id"], "at": a["at"], "song": song_for(a["song_id"], a["id"]), "max_ring": max_ring}
                for a in alarms
            ],
            "songs": device_songs,
            "command": out_command,
            "poll": settings["poll_seconds"],
            "boot_hold": settings["boot_screen_seconds"],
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
    if command == "stop" and state.get("ringing"):
        history.request_end(state["ringing"], "stopped_site", now)
    elif command == "stop":
        history.log_alarm("stop_requested", requested_at=now, ringing=None)
    else:
        history.log_alarm("test_play_requested", requested_at=now, song_id=pending["song_id"])
    return format_response(event=event, http_code=200, body="Sent, the clock picks it up on its next check-in")


def _confirmed_ringing(state, now):
    """The alarm the board says is ringing, if it said so recently enough to believe."""
    last_seen = state.get("last_seen")
    if state.get("ringing") and last_seen and now - last_seen <= RINGING_STALE_SECONDS:
        return state["ringing"]
    return None


def _is_online(state, settings, now):
    # While ringing the board checks in every few seconds; otherwise every
    # poll_seconds. Three missed polls = call it offline.
    last_seen = state.get("last_seen")
    return bool(last_seen) and now - last_seen < settings["poll_seconds"] * 3 + 30


@authenticate
def status_route(event, phone, body):
    now = int(time.time())
    settings = get_settings()
    state = public(get_device_state())
    state.pop("pending_command", None)
    # Last thing the board reported, even if it has since gone silent; the
    # site shows "ringing" only from the confirmed value.
    state["last_reported_ringing"] = state.get("ringing")
    state["ringing"] = _confirmed_ringing(state, now)
    alarms, songs_by_id = upcoming_alarms(settings, now, 8 * 86400)

    def with_song_name(alarm):
        return alarm and {**alarm, "song_name": songs_by_id.get(alarm["song_id"], {}).get("name", "")}

    next_alarm = with_song_name(next((a for a in alarms if a["at"] > now), None))
    snooze = with_song_name(next((a for a in alarms if a["source"] == "snooze" and a["at"] > now), None))
    return format_response(
        event=event,
        http_code=200,
        body={
            "now": now,
            "device": state,
            "online": _is_online(state, settings, now),
            "next_alarm": next_alarm,
            "snooze": snooze,
            "utc_offset": utc_offset_seconds(now, settings["timezone"]),
            "settings": settings,
        },
    )


@authenticate
def snooze_route(event, phone, body):
    """Stop the ringing alarm (if any) and ring again in N minutes, same song."""
    minutes = body.get("minutes")
    if minutes not in SNOOZE_MINUTES:
        return format_response(event=event, http_code=400, body="Snooze must be 5, 10, 15 or 30 minutes")
    now = int(time.time())
    settings = get_settings()
    state = get_device_state()
    ringing_id = _confirmed_ringing(state, now)

    # Reuse the song of whatever is ringing (it may have started up to
    # max_ring minutes ago, so look back that far). Nothing ringing: random.
    lookback = settings["max_ring_minutes"] * 60 + 300
    alarms, _ = upcoming_alarms(settings, now, 300, lookback_seconds=lookback)
    ringing = next((a for a in alarms if a["id"] == ringing_id), None)
    song_id = ringing["song_id"] if ringing else RANDOM_SONG_ID

    # Only send stop if it's actually ringing: a stale stop delivered on the
    # next idle poll could otherwise land just as the snooze starts ringing.
    if ringing_id:
        state["pending_command"] = {"type": "stop", "created": now}
        put_item(state)
    snooze = create_snooze(minutes, song_id, now)
    if ringing_id:
        history.request_end(ringing_id, "snoozed", now, snooze_id=snooze["id"], snooze_at=snooze["at"])
    history.log_alarm(
        "snooze_set", id=snooze["id"], at=snooze["at"], minutes=minutes, song_id=song_id, snoozed=ringing_id
    )
    return format_response(
        event=event,
        http_code=200,
        body={"message": f"Snoozed {minutes} min", "at": snooze["at"], "stopped": bool(ringing_id)},
    )


@authenticate
def snooze_cancel_route(event, phone, body):
    snoozes = list_snoozes()
    clear_snoozes()
    had = bool(snoozes)
    for s in snoozes:
        history.log_alarm("snooze_cancelled", id=s["id"], at=s["at"], cancelled_at=int(time.time()))
    return format_response(event=event, http_code=200, body="Snooze cancelled" if had else "No snooze to cancel")


@authenticate
def history_route(event, phone, body):
    return format_response(
        event=event,
        http_code=200,
        body={"alarms": history.list_history(), "limit": history.HISTORY_LIMIT, "now": int(time.time())},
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
    rules, overrides, songs, valid_ids = _load_schedule(settings, from_date, to_date)
    days = resolve_dates(from_date, to_date, rules, overrides, valid_ids)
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
        },
    )
