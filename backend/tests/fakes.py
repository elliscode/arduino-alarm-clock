"""In-memory stand-ins for the boto3 DynamoDB/SQS clients (dumbphone-apps pattern).

Import this module before anything under alarmclock/ — it sets the env vars
the modules read at import time.
"""

import json
import os
import sys

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("DYNAMODB_TABLE_NAME", "test-table")
os.environ.setdefault("DOMAIN_NAMES", "https://alarm.example.com")
os.environ.setdefault("ADMIN_PHONES", "5555550100")
os.environ.setdefault("SMS_SQS_QUEUE_URL", "https://sqs.example/queue")
os.environ.setdefault("ADMIN_COOKIE_DOMAIN", ".alarm.example.com")
os.environ.setdefault("DEVICE_KEY", "test-device-key")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambda"))

ORIGIN = "https://alarm.example.com"


class FakeDynamo:
    def __init__(self):
        self.items = {}

    @staticmethod
    def _key(key):
        return key["key1"]["S"], key["key2"]["S"]

    def put_item(self, TableName, Item):
        self.items[self._key(Item)] = Item

    def get_item(self, TableName, Key):
        item = self.items.get(self._key(Key))
        return {"Item": item} if item else {}

    def delete_item(self, TableName, Key):
        self.items.pop(self._key(Key), None)

    def query(self, TableName, KeyConditionExpression, ExpressionAttributeValues, **kwargs):
        k1 = ExpressionAttributeValues[":k1"]["S"]
        lo = ExpressionAttributeValues.get(":a", {}).get("S")
        hi = ExpressionAttributeValues.get(":b", {}).get("S")
        out = []
        for (a, b), item in sorted(self.items.items()):
            if a != k1:
                continue
            if lo is not None and not (lo <= b <= hi):
                continue
            out.append(item)
        return {"Items": out}


class FakeSqs:
    def __init__(self):
        self.sent = []

    def send_message(self, QueueUrl, MessageBody):
        self.sent.append(json.loads(MessageBody))


def install():
    """Swap fresh fakes into alarmclock.utils; returns (dynamo, sqs)."""
    from alarmclock import utils

    utils.dynamo = FakeDynamo()
    utils.sqs = FakeSqs()
    return utils.dynamo, utils.sqs


def event(path, body=None, cookie=None, origin=ORIGIN):
    headers = {}
    if origin:
        headers["Origin"] = origin
    if cookie:
        headers["Cookie"] = cookie
    return {
        "httpMethod": "POST",
        "path": path,
        "headers": headers,
        "body": json.dumps(body or {}),
        "requestContext": {"identity": {"sourceIp": "203.0.113.5"}},
    }


def call(path, body=None, cookie=None, origin=ORIGIN):
    from lambda_function import lambda_handler

    response = lambda_handler(event(path, body, cookie, origin), None)
    return response["statusCode"], json.loads(response["body"]), response["headers"]


def login():
    """Runs the real OTP flow against the fakes; returns (cookie, csrf)."""
    from alarmclock import utils

    call("/otp", {"phone": "5555550100"})
    code = utils.sqs.sent[-1]["message"].split()[0]
    status, body, headers = call("/login", {"phone": "5555550100", "otp": code})
    assert status == 200, body
    cookie = headers["Set-Cookie"].split(";")[0]
    return cookie, headers["x-csrf-token"]
