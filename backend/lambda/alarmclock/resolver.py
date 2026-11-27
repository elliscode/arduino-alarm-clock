"""Turns rules + overrides + a time zone into concrete alarm instants.

Pure functions only (no DynamoDB) so they're easy to unit test.

Rules:    {"id", "name", "days": [0..6, Mon=0], "time": "HH:MM", "song_id", "enabled"}
          song_id may be RANDOM_SONG_ID (or empty): each day's alarm gets its own song
          from the bank. A song_id that no longer exists (deleted song) is random too.
Override: {"id", "date": "YYYY-MM-DD", "mode": "skip"|"replace"|"add", "alarms": [{"time", "song_id"}]}

Per local date:
  - start with every enabled rule whose days include that weekday
  - any "skip" or "replace" override on that date drops all rule alarms
  - "replace" and "add" overrides then contribute their own alarms
So "skip" is just "replace with nothing", kept separate so the calendar can
show it plainly.
"""

import hashlib
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
# Stored as a rule/override alarm's song_id to mean "any song, a new one each time".
# It's also what any alarm without a valid song gets: there is no default song.
RANDOM_SONG_ID = "random"


def parse_hhmm(value):
    hh, mm = value.split(":")
    hh, mm = int(hh), int(mm)
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        raise ValueError(f"Bad time {value}")
    return time(hh, mm)


def random_song(alarm_id, valid_song_ids):
    """A song picked from alarm_id, so every sync, the status page, the calendar
    and snooze all agree on the same song for one ring. The id includes the date,
    so the pick changes from day to day. hashlib, not hash(): Python salts
    hash() per process, and each Lambda container would pick differently."""
    ids = sorted(valid_song_ids)
    if not ids:
        return ""
    digest = hashlib.sha256(alarm_id.encode()).digest()
    return ids[int.from_bytes(digest[:8], "big") % len(ids)]


def is_random(song_id, valid_song_ids):
    """Random, unset, and deleted songs all mean "pick one at random"."""
    return song_id not in valid_song_ids


def pick_song(song_id, valid_song_ids, alarm_id=""):
    if is_random(song_id, valid_song_ids):
        return random_song(alarm_id, valid_song_ids)
    return song_id


def alarms_for_date(d, rules, overrides, valid_song_ids):
    """Alarms on one local date: [{"id", "date", "time", "song_id", "random", "source", "label"}], sorted by time.

    song_id is always a real song; "random" says it was picked at random."""
    day_overrides = [o for o in overrides if o.get("date") == d.isoformat()]
    drop_rules = any(o.get("mode") in ("skip", "replace") for o in day_overrides)
    alarms = []
    if not drop_rules:
        for rule in rules:
            if rule.get("enabled", True) and d.weekday() in rule.get("days", []):
                alarm_id = f"{rule['id']}@{d.isoformat()}"
                alarms.append(
                    {
                        "id": alarm_id,
                        "time": rule["time"],
                        "song_id": pick_song(rule.get("song_id"), valid_song_ids, alarm_id),
                        "random": is_random(rule.get("song_id"), valid_song_ids),
                        "source": "rule",
                        "label": rule.get("name", ""),
                    }
                )
    for o in day_overrides:
        if o.get("mode") not in ("replace", "add"):
            continue
        for i, a in enumerate(o.get("alarms", [])):
            alarm_id = f"{o['id']}.{i}@{d.isoformat()}"
            alarms.append(
                {
                    "id": alarm_id,
                    "time": a["time"],
                    "song_id": pick_song(a.get("song_id"), valid_song_ids, alarm_id),
                    "random": is_random(a.get("song_id"), valid_song_ids),
                    "source": o["mode"],
                    "label": o.get("note", ""),
                }
            )
    for a in alarms:
        a["date"] = d.isoformat()
    return sorted(alarms, key=lambda a: a["time"])


def local_to_epoch(d, hhmm, tz):
    # fold=0: on the fall-back day a 1:30 alarm fires on the *first* 1:30. On
    # the spring-forward day a nonexistent 2:30 resolves to 3:30 local (zoneinfo
    # applies the pre-transition offset), so the alarm still rings, an hour late
    # in wall-clock terms but never skipped.
    local = datetime.combine(d, parse_hhmm(hhmm), tzinfo=tz)
    return int(local.astimezone(timezone.utc).timestamp())


def resolve_window(start_epoch, end_epoch, tz_name, rules, overrides, valid_song_ids):
    """Every alarm with start_epoch <= at < end_epoch, each with an "at" epoch, sorted."""
    tz = ZoneInfo(tz_name)
    first = datetime.fromtimestamp(start_epoch, tz).date() - timedelta(days=1)
    last = datetime.fromtimestamp(end_epoch, tz).date() + timedelta(days=1)
    out = []
    d = first
    while d <= last:
        for a in alarms_for_date(d, rules, overrides, valid_song_ids):
            at = local_to_epoch(d, a["time"], tz)
            if start_epoch <= at < end_epoch:
                out.append({**a, "at": at})
        d += timedelta(days=1)
    return sorted(out, key=lambda a: a["at"])


def resolve_dates(from_date, to_date, rules, overrides, valid_song_ids):
    """{"YYYY-MM-DD": [alarms]} for every local date in [from_date, to_date] — for the calendar."""
    out = {}
    d = from_date
    while d <= to_date:
        out[d.isoformat()] = alarms_for_date(d, rules, overrides, valid_song_ids)
        d += timedelta(days=1)
    return out


def utc_offset_seconds(epoch, tz_name):
    return int(datetime.fromtimestamp(epoch, ZoneInfo(tz_name)).utcoffset().total_seconds())


def parse_date(value):
    return date.fromisoformat(value)
