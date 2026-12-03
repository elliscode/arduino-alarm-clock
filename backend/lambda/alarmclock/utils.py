import hmac
import json
import os
import re
import secrets
import time
from decimal import Decimal
from urllib.parse import parse_qsl

import boto3
from boto3.dynamodb.types import TypeDeserializer, TypeSerializer

from .logger import log

DOMAIN_NAMES = os.environ.get("DOMAIN_NAMES", "").split(",")
TABLE_NAME = os.environ.get("DYNAMODB_TABLE_NAME")
# Phone OTP login — ported near-verbatim from foursure/backend/lambda/fourplay/
# utils.py (which itself came from kaios-calorie-counter). SMS goes through the
# same already-deployed, project-agnostic SQS-triggered Twilio Lambda those
# projects use — SMS_SQS_QUEUE_URL points at that existing queue.
ADMIN_PHONES = [p for p in os.environ.get("ADMIN_PHONES", "").split(",") if p]
SMS_SQS_QUEUE_URL = os.environ.get("SMS_SQS_QUEUE_URL")
ADMIN_COOKIE_NAME = "alarm-clock-token"
ADMIN_COOKIE_DOMAIN = os.environ.get("ADMIN_COOKIE_DOMAIN")
# Shared secret the Arduino sends in its /device/sync body. The device can't
# do the SMS login, so it gets its own static key instead.
DEVICE_KEY = os.environ.get("DEVICE_KEY", "")

digits = "0123456789"
lowercase_letters = "abcdefghijklmnopqrstuvwxyz"
uppercase_letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"

dynamo = boto3.client("dynamodb")
sqs = boto3.client("sqs")


def has_invalid_domain(event):
    headers = event.get("headers") or {}
    return "origin" not in headers or headers["origin"].rstrip("/") not in DOMAIN_NAMES


def get_event_path(event):
    req_ctx = event.get("requestContext") or {}
    event_path = event.get("path")
    if not event_path:
        http_ctx = req_ctx.get("http") or {}
        event_path = http_ctx.get("path", "")
        stage = req_ctx.get("stage", "")
        event_path = event_path.removeprefix(f"/{stage}")
    return event_path


def get_request_metadata(event):
    try:
        req_ctx = event.get("requestContext") or {}
        http_ctx = req_ctx.get("http") or {}
        identity = req_ctx.get("identity") or {}
        return {
            "path": get_event_path(event),
            "origin": (event.get("headers") or {}).get("origin"),
            "sourceIp": identity.get("sourceIp") or http_ctx.get("sourceIp"),
            "userAgent": identity.get("userAgent") or http_ctx.get("userAgent"),
        }
    except Exception:
        return {}


def get_source_ip(event):
    return get_request_metadata(event).get("sourceIp")


def format_response(event, http_code, body, headers=None, log_this=True):
    metadata = get_request_metadata(event)
    if isinstance(body, str):
        body = {"message": body}
    request_headers = event.get("headers") or {}
    if "origin" in request_headers and request_headers["origin"].rstrip("/") in DOMAIN_NAMES:
        domain_name = request_headers["origin"]
    else:
        log(metadata, f'Invalid origin {request_headers.get("origin")}')
        http_code = 403
        body = {"message": "Forbidden"}
        domain_name = "*"
    all_headers = {
        "Access-Control-Allow-Headers": "Content-Type",
        "Access-Control-Allow-Origin": domain_name,
        "Access-Control-Allow-Methods": "POST",
        "Access-Control-Allow-Credentials": "true",
        # Without this, the site's fetch() can't read the x-csrf-token header
        # off the login response.
        "Access-Control-Expose-Headers": "x-csrf-token",
    }
    if headers is not None:
        all_headers.update(headers)
    if log_this:
        log(metadata, http_code, body)
    else:
        log(metadata, http_code)
    return {
        "statusCode": http_code,
        "body": json.dumps(body),
        "headers": all_headers,
    }


# The Arduino isn't a browser — no Origin header, no CORS — so it can't go
# through format_response (which 403s anything without an allowed origin).
def device_response(event, http_code, body):
    if isinstance(body, str):
        body = {"message": body}
    log(get_request_metadata(event), http_code, "device response")
    return {
        "statusCode": http_code,
        "body": json.dumps(body, separators=(",", ":")),
        "headers": {"Content-Type": "application/json"},
    }


def device_key_valid(submitted):
    if not DEVICE_KEY or not isinstance(submitted, str):
        return False
    return hmac.compare_digest(submitted.encode(), DEVICE_KEY.encode())


def parse_body(body):
    if body is None:
        return {}
    if isinstance(body, dict):
        return body
    if body.startswith("{"):
        return json.loads(body)
    return dict(parse_qsl(body))


def path_equals(event, method, path):
    event_path = get_event_path(event)
    event_method = event.get("httpMethod", event.get("requestContext", {}).get("http", {}).get("method"))
    return event_method == method and (event_path == path or event_path == path + "/" or path == "*")


def dynamo_obj_to_python_obj(dynamo_obj: dict) -> dict:
    deserializer = TypeDeserializer()
    return {k: deserializer.deserialize(v) for k, v in dynamo_obj.items()}


def python_obj_to_dynamo_obj(python_obj: dict) -> dict:
    serializer = TypeSerializer()
    return {k: serializer.serialize(v) for k, v in python_obj.items()}


# dynamo_obj_to_python_obj deserializes every DynamoDB Number as Decimal,
# which json.dumps can't encode — convert back to a plain int/float.
def decimal_to_number(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, list):
        return [decimal_to_number(v) for v in value]
    if isinstance(value, dict):
        return {k: decimal_to_number(v) for k, v in value.items()}
    return value


def create_id(length):
    return "".join(secrets.choice(digits + lowercase_letters + uppercase_letters) for i in range(length))


# --- Small single-table helpers ----------------------------------------------
# Every record is key1 = record type, key2 = id (foursure convention).
def get_item(key1, key2):
    result = dynamo.get_item(
        Key=python_obj_to_dynamo_obj({"key1": key1, "key2": key2}),
        TableName=TABLE_NAME,
    )
    if "Item" not in result:
        return None
    return decimal_to_number(dynamo_obj_to_python_obj(result["Item"]))


def put_item(item):
    dynamo.put_item(TableName=TABLE_NAME, Item=python_obj_to_dynamo_obj(item))
    return item


def delete_item(key1, key2):
    dynamo.delete_item(
        Key=python_obj_to_dynamo_obj({"key1": key1, "key2": key2}),
        TableName=TABLE_NAME,
    )


def query_items(key1, key2_from=None, key2_to=None):
    """All items with this key1, optionally with key2 BETWEEN key2_from AND key2_to."""
    if key2_from is not None:
        condition = "key1 = :k1 AND key2 BETWEEN :a AND :b"
        values = {":k1": key1, ":a": key2_from, ":b": key2_to}
    else:
        condition = "key1 = :k1"
        values = {":k1": key1}
    items = []
    kwargs = {
        "TableName": TABLE_NAME,
        "KeyConditionExpression": condition,
        "ExpressionAttributeValues": python_obj_to_dynamo_obj(values),
    }
    while True:
        result = dynamo.query(**kwargs)
        items.extend(decimal_to_number(dynamo_obj_to_python_obj(i)) for i in result.get("Items", []))
        if "LastEvaluatedKey" not in result:
            return items
        kwargs["ExclusiveStartKey"] = result["LastEvaluatedKey"]


# Strips the key1/key2 bookkeeping before an item goes out to the frontend.
def public(item):
    if item is None:
        return None
    return {k: v for k, v in item.items() if k not in ("key1", "key2")}


# --- Login (phone OTP + cookie session) --------------------------------------
def get_admin_identity(phone):
    return phone if phone in ADMIN_PHONES else None


def get_cookies(event):
    # HTTP API (v2) puts cookies in a native top-level array; REST API (v1)
    # doesn't, and the Cookie header has to be split by hand instead.
    if "cookies" in event:
        return event["cookies"]
    header = (event.get("headers") or {}).get("cookie") or (event.get("headers") or {}).get("Cookie")
    if not header:
        return []
    return [c.strip() for c in header.split(";")]


def find_cookie(cookies):
    for cookie in cookies:
        parts = cookie.split("=")
        cookie_name = parts[0].strip(" ;")
        if cookie_name == ADMIN_COOKIE_NAME and len(parts) > 1:
            return parts[1].strip(" ;")
    return None


def create_otp(phone, otp_value):
    python_data = {
        "key1": "otp",
        "key2": phone,
        "otp": otp_value,
        "expiration": int(time.time()) + (5 * 60),
        "last_failure": 0,
    }
    return put_item(python_data)


def get_otp(phone):
    return get_item("otp", phone)


def delete_otp(phone):
    delete_item("otp", phone)


SESSION_SECONDS = 4 * 30 * 24 * 60 * 60  # ~4 months


def session_cookie(token_data):
    expires = time.strftime("%a, %d %b %Y %H:%M:%S GMT", time.gmtime(float(token_data["expiration"])))
    return (
        f"{ADMIN_COOKIE_NAME}={token_data['key2']}; Domain={ADMIN_COOKIE_DOMAIN}; Path=/; "
        f"Expires={expires}; Secure; HttpOnly"
    )


def create_token(phone):
    python_data = {
        "key1": "token",
        "key2": create_id(32),
        "csrf": create_id(32),
        "user": phone,
        "expiration": int(time.time()) + SESSION_SECONDS,
    }
    return put_item(python_data)


def get_token(token_string):
    return get_item("token", token_string)


def delete_token(token_id):
    delete_item("token", token_id)


def get_active_tokens(phone):
    active_tokens = get_item("active_tokens", phone)
    if active_tokens is not None:
        active_tokens["tokens"] = {k: v for k, v in active_tokens["tokens"].items() if v > int(time.time())}
    else:
        active_tokens = {"key1": "active_tokens", "key2": phone, "tokens": {}}
    return active_tokens


def track_token(token_data):
    active_tokens = get_active_tokens(token_data["user"])
    active_tokens["tokens"][token_data["key2"]] = token_data["expiration"]
    put_item(active_tokens)


def untrack_token(token_data):
    active_tokens = get_active_tokens(token_data["user"])
    active_tokens["tokens"].pop(token_data["key2"], None)
    put_item(active_tokens)


# Wraps a logged-in-only route: validates the session cookie + CSRF token
# before calling through. The wrapped function receives (event, phone, body).
def authenticate(func):
    def wrapper_func(*args, **kwargs):
        event = args[0]
        cookie = find_cookie(get_cookies(event))
        body = parse_body(event.get("body"))
        csrf_token = body.get("csrf")
        token_data = get_token(cookie) if cookie else None
        if token_data is None or token_data["expiration"] < int(time.time()):
            return format_response(event=event, http_code=403, body="Your session has expired, please log in")
        active_tokens = get_active_tokens(token_data["user"])
        if token_data["key2"] not in active_tokens["tokens"]:
            return format_response(event=event, http_code=403, body="Your session has expired, please log in")
        if csrf_token is None or token_data["csrf"] != csrf_token:
            delete_token(token_data["key2"])
            return format_response(event=event, http_code=403, body="Your CSRF token is invalid, please log in again")
        return func(event, token_data["user"], body)

    return wrapper_func


def otp_route(event):
    body = parse_body(event.get("body"))
    phone = str(body.get("phone", ""))
    if not re.match(r"^\d{10}$", phone):
        return format_response(event=event, http_code=400, body="Invalid phone number, must be a 10 digit US number")

    if get_admin_identity(phone) is None:
        return format_response(event=event, http_code=401, body="You are not permitted to log in")

    otp_data = get_otp(phone)
    if otp_data is None or otp_data["expiration"] < int(time.time()):
        otp_value = "".join(secrets.choice(digits) for _ in range(6))
        otp_data = create_otp(phone, otp_value)
        message = {
            "phone": f"+1{phone}",
            "message": f"{otp_data['otp']} is your alarm clock one-time passcode",
        }
        sqs.send_message(QueueUrl=SMS_SQS_QUEUE_URL, MessageBody=json.dumps(message))
        return format_response(event=event, http_code=200, body="OTP sent")
    return format_response(event=event, http_code=200, body="OTP already sent, please check your messages")


def login_route(event):
    body = parse_body(event.get("body"))
    phone = str(body.get("phone", ""))
    submitted_otp = body.get("otp")

    if get_admin_identity(phone) is None:
        return format_response(event=event, http_code=401, body="You are not permitted to log in")

    otp_data = get_otp(phone)
    if otp_data is None or otp_data["expiration"] < int(time.time()):
        return format_response(event=event, http_code=400, body="OTP expired, please try again")
    diff = otp_data["last_failure"] + 30 - int(time.time())
    if diff > 0:
        return format_response(event=event, http_code=403, body=f"Please wait {diff} seconds before trying again")
    if submitted_otp != otp_data["otp"]:
        otp_data["last_failure"] = int(time.time())
        put_item(otp_data)
        return format_response(event=event, http_code=403, body="Incorrect OTP, please try again")

    delete_otp(phone)
    token_data = create_token(phone)
    track_token(token_data)
    return format_response(
        event=event,
        http_code=200,
        body="successfully logged in",
        headers={"x-csrf-token": token_data["csrf"], "Set-Cookie": session_cookie(token_data)},
    )


@authenticate
def logged_in_check_route(event, phone, body):
    return format_response(event=event, http_code=200, body="You are logged in")


# iOS Safari (ITP) caps cookies a page touches via fetch() at 7 days, so the
# site calls this daily to re-issue the same cookie. Expiration is the
# token's original one; the session is not extended.
@authenticate
def cookie_refresh_route(event, phone, body):
    token_data = get_token(find_cookie(get_cookies(event)))
    return format_response(
        event=event,
        http_code=200,
        body="successfully refreshed cookie",
        headers={"Set-Cookie": session_cookie(token_data)},
    )


@authenticate
def logout_route(event, phone, body):
    token_data = get_token(find_cookie(get_cookies(event)))
    if token_data is not None:
        untrack_token(token_data)
        delete_token(token_data["key2"])
    return format_response(
        event=event,
        http_code=200,
        body="Logged out",
        headers={
            "Set-Cookie": f"{ADMIN_COOKIE_NAME}=; Domain={ADMIN_COOKIE_DOMAIN}; Path=/; "
            "Expires=Thu, 01 Jan 1970 00:00:00 GMT; Secure; HttpOnly",
        },
    )
