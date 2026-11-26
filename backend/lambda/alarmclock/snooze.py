"""Snooze: stop what's ringing and ring again in N minutes.

A snooze is just a one-off alarm at an exact UTC epoch, stored as its own
record (key1 "snooze") and merged into what /device/sync sends. The firmware
needs nothing new: it already rings any alarm whose "at" is later than the
last one it fired. Only one snooze exists at a time; snoozing again replaces it.
"""

import time
from datetime import datetime
from zoneinfo import ZoneInfo

from .utils import create_id, delete_item, put_item, query_items

SNOOZE_MINUTES = (5, 10, 15, 30)
# Keep the record a while after it rang, then let DynamoDB TTL clean it up.
SNOOZE_TTL_SECONDS = 2 * 86400


def list_snoozes():
    return sorted(query_items("snooze"), key=lambda s: s["at"])


def clear_snoozes():
    for s in list_snoozes():
        delete_item("snooze", s["key2"])


def create_snooze(minutes, song_id, now=None):
    now = int(now or time.time())
    clear_snoozes()
    snooze_id = f"z_{create_id(8)}"
    item = {
        "key1": "snooze",
        "key2": snooze_id,
        "id": snooze_id,
        "at": now + minutes * 60,
        "minutes": minutes,
        "song_id": song_id,
        "created": now,
        "expiration": now + minutes * 60 + SNOOZE_TTL_SECONDS,
    }
    put_item(item)
    return item


def snooze_alarms(start_epoch, end_epoch, tz_name, valid_song_ids, default_song_id):
    """Snoozes in [start, end) shaped like resolver alarms, so they merge in."""
    tz = ZoneInfo(tz_name)
    out = []
    for s in list_snoozes():
        if not start_epoch <= s["at"] < end_epoch:
            continue
        local = datetime.fromtimestamp(s["at"], tz)
        out.append(
            {
                "id": s["id"],
                "date": local.date().isoformat(),
                "time": local.strftime("%H:%M"),
                "song_id": s.get("song_id") if s.get("song_id") in valid_song_ids else default_song_id,
                "source": "snooze",
                "label": f"Snooze {s.get('minutes', '')} min",
                "at": s["at"],
            }
        )
    return out
