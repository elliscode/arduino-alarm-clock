import base64
import traceback

from alarmclock.device import (
    command_route,
    history_route,
    preview_route,
    snooze_cancel_route,
    snooze_route,
    status_route,
    sync_route,
)
from alarmclock.logger import log
from alarmclock.overrides import delete_override_route, list_overrides_route, save_override_route
from alarmclock.rules import delete_rule_route, list_rules_route, save_rule_route
from alarmclock.settings import get_settings_route, save_settings_route
from alarmclock.songs import compile_song_route, delete_song_route, list_songs_route, save_song_route
from alarmclock.utils import (
    cookie_refresh_route,
    device_response,
    format_response,
    get_request_metadata,
    has_invalid_domain,
    logged_in_check_route,
    login_route,
    logout_route,
    otp_route,
    path_equals,
)

# Logged-in site routes. All POST so the browser never sends a CORS preflight
# (same rationale as foursure / kaios-calorie-counter).
SITE_ROUTES = {
    "/otp": otp_route,
    "/login": login_route,
    "/logged-in-check": logged_in_check_route,
    "/logout": logout_route,
    "/refresh": cookie_refresh_route,
    "/rules/list": list_rules_route,
    "/rules/save": save_rule_route,
    "/rules/delete": delete_rule_route,
    "/overrides/list": list_overrides_route,
    "/overrides/save": save_override_route,
    "/overrides/delete": delete_override_route,
    "/songs/list": list_songs_route,
    "/songs/save": save_song_route,
    "/songs/delete": delete_song_route,
    "/songs/compile": compile_song_route,
    "/settings/get": get_settings_route,
    "/settings/save": save_settings_route,
    "/preview": preview_route,
    "/status": status_route,
    "/device/command": command_route,
    "/snooze": snooze_route,
    "/snooze/cancel": snooze_cancel_route,
    "/alarms/history": history_route,
}


def lambda_handler(event, context):
    event.setdefault("headers", {})
    # REST API (v1) keeps header case, HTTP API (v2) lowercases — normalize.
    event["headers"] = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    if event.get("isBase64Encoded") and event.get("body"):
        event["body"] = base64.b64decode(event["body"]).decode("utf-8")
        event["isBase64Encoded"] = False
    try:
        log(get_request_metadata(event))
        return route(event)
    except Exception:
        traceback.print_exc()
        if path_equals(event=event, method="POST", path="/device/sync"):
            return device_response(event, 500, "Internal server error")
        return format_response(event=event, http_code=500, body="Internal server error")


def route(event):
    # The Arduino sends no Origin header, so its route has to come before the
    # browser origin check. It authenticates with DEVICE_KEY instead.
    if path_equals(event=event, method="POST", path="/device/sync"):
        return sync_route(event)

    if has_invalid_domain(event=event):
        return format_response(event=event, http_code=403, body={"message": "Forbidden"})

    for path, handler in SITE_ROUTES.items():
        if path_equals(event=event, method="POST", path=path):
            return handler(event)

    if path_equals(event=event, method="POST", path="/test"):
        return format_response(event=event, http_code=200, body={"status": "up"})

    return format_response(event=event, http_code=403, body={"message": "Forbidden"})
