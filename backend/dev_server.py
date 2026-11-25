"""Local dev server: the site + the real Lambda code over an in-memory "DynamoDB".

    uv run --no-project --python 3.14 --with boto3 python backend/dev_server.py
    open http://localhost:8000

Serves s3/ at / and the API at /api/* (s3/js/api.js switches to that
automatically on localhost). Nothing touches AWS: DynamoDB and SQS are the test
fakes, so data is gone when you stop it. The SMS login code is printed to this
terminal instead of texted. Log in with phone 5555550100.

The firmware only speaks HTTPS, so the board itself needs the real deployment.
"""

import json
import os
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("PORT", "8000"))
os.environ["DOMAIN_NAMES"] = f"http://localhost:{PORT}"
sys.path.insert(0, os.path.join(HERE, "tests"))

import fakes  # noqa: E402  (sets the rest of the env + sys.path)

dynamo, sqs = fakes.install()
from lambda_function import lambda_handler  # noqa: E402


class PrintingSqs(fakes.FakeSqs):
    def send_message(self, QueueUrl, MessageBody):
        print(f"\n*** SMS to {json.loads(MessageBody)['phone']}: {json.loads(MessageBody)['message']} ***\n")


from alarmclock import utils  # noqa: E402

utils.sqs = PrintingSqs()


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=os.path.join(HERE, "..", "s3"), **kwargs)

    def do_POST(self):
        if not self.path.startswith("/api/"):
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length") or 0)
        event = {
            "httpMethod": "POST",
            "path": self.path[len("/api") :],
            "headers": dict(self.headers.items()),
            "body": self.rfile.read(length).decode("utf-8"),
            "requestContext": {"identity": {"sourceIp": self.client_address[0]}},
        }
        response = lambda_handler(event, None)
        self.send_response(response["statusCode"])
        for k, v in response["headers"].items():
            if k == "Set-Cookie":
                # No Domain= on localhost, and plain http, so drop those attributes.
                v = "; ".join(p for p in v.split("; ") if not p.startswith("Domain=") and p != "Secure")
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(response["body"].encode("utf-8"))


if __name__ == "__main__":
    print(f"http://localhost:{PORT}  (log in with 5555550100; the code prints here)")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
