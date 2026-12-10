import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .utils import authenticate, format_response, get_item, public, put_item

DEFAULTS = {
    "timezone": "America/New_York",
    "max_ring_minutes": 20,
    "poll_seconds": 300,
    # How long the clock keeps its boot status screen up after getting the time.
    "boot_screen_seconds": 3,
}


def get_settings():
    stored = public(get_item("settings", "settings") or {})
    stored.pop("default_song_id", None)  # gone: alarms without a song play a random one
    return {**DEFAULTS, **stored}


@authenticate
def get_settings_route(event, phone, body):
    return format_response(event=event, http_code=200, body={"settings": get_settings()})


@authenticate
def save_settings_route(event, phone, body):
    settings = get_settings()
    incoming = body.get("settings") or {}

    if "timezone" in incoming:
        try:
            ZoneInfo(str(incoming["timezone"]))
        except ZoneInfoNotFoundError, ValueError:
            return format_response(event=event, http_code=400, body="Unknown time zone")
        settings["timezone"] = str(incoming["timezone"])

    for field, low, high in (
        ("max_ring_minutes", 1, 60),
        ("poll_seconds", 30, 3600),
        ("boot_screen_seconds", 1, 60),
    ):
        if field in incoming:
            try:
                value = int(incoming[field])
            except TypeError, ValueError:
                return format_response(event=event, http_code=400, body=f"{field} must be a number")
            if not low <= value <= high:
                return format_response(event=event, http_code=400, body=f"{field} must be {low}-{high}")
            settings[field] = value

    put_item({"key1": "settings", "key2": "settings", **settings, "updated": int(time.time())})
    return format_response(event=event, http_code=200, body={"settings": settings})
