# Alarm Clock: Deployment Steps

This is a manual runbook for getting the alarm clock running on AWS. Nothing is scripted: you create every resource yourself in the console (or with the AWS CLI), the same way foursure and kaios-calorie-counter are set up. For the full list of routes and environment variables, see `backend/README.md`.

The steps come in four parts:
- **Part 1**: one-time AWS setup
- **Part 2**: first run (set the time zone, create your alarms, flash the board)
- **Part 3**: shipping a change, which is what you'll do every other time
- **Part 4**: sanity checks

The domain names below are placeholders: `alarm.elliscode.com` for the site and `api.alarm.elliscode.com` for the API. If you use different ones, step 7 lists every place in the code that needs changing.

---

## Part 1: One-time AWS setup

### 1. DynamoDB table

- [ ] Table name: `arduino-alarm-clock`. It must match `DYNAMODB_TABLE_NAME` in step 5.
- [ ] Partition key: `key1` (String). Sort key: `key2` (String).
- [ ] Capacity: on-demand. The table sees a few hundred requests a day at most.
- [ ] Turn on **TTL** with attribute name `expiration`. Only `otp` and `token` records have that attribute, so nothing else ever expires.

These are the record types the code writes. You don't need to create them; they appear on their own.

| key1 | key2 | What |
|---|---|---|
| `rule` | `r_…` | Weekly/daily alarm |
| `override` | `YYYY-MM-DD#o_…` | Skip, replace or add alarms on one date |
| `song` | `s_…` | RTTTL song. `s_animalcrossing` is created automatically the first time it's needed |
| `settings` | `settings` | Time zone, default song, ring length, poll interval |
| `device` | `state` | Last check-in, what's ringing, any queued Stop/Play command |
| `otp` / `token` / `active_tokens` | phone / id | SMS login (same as foursure) |

### 2. S3 bucket for the site

- [ ] Create a bucket, e.g. `alarm-clock-elliscode-com`. The `BUCKET` variable in `s3/release.sh` must use the same name.
- [ ] Keep it **private** (block all public access). CloudFront in step 3 is the only way in.
- [ ] No CORS configuration is needed. The site only calls the API, never the bucket directly.

### 3. CloudFront distribution

- [ ] Request an ACM certificate for `alarm.elliscode.com` **in `us-east-1`**. CloudFront only accepts certificates from that region. Use DNS validation.
- [ ] Create a distribution:
  - Origin: the bucket from step 2, connected through **Origin Access Control (OAC)**. Let CloudFront update the bucket policy for you.
  - Default root object: `index.html`
  - Alternate domain name: `alarm.elliscode.com`, using the certificate above
  - Cache policy: **`Managed-CachingDisabled`**. Traffic is tiny, and with caching off a deploy is never stuck behind a stale edge copy.
- [ ] In Route53, add an `alarm.elliscode.com` ALIAS record pointing at the distribution.

### 4. Lambda function

- [ ] Create `arduino-alarm-clock-api`: **Python 3.15** (3.14+ works), handler `lambda_function.lambda_handler`, architecture of your choice (the code is pure Python).
- [ ] Timeout: raise it from 3 s to **10 s**.
- [ ] Don't upload code yet. Part 3 does that.
- [ ] Give the execution role these permissions:
  - `dynamodb:GetItem`, `PutItem`, `DeleteItem` and `Query` on the step 1 table
  - `sqs:SendMessage` on the **existing** shared SMS queue. This is the queue the Twilio-forwarding Lambda (`aws-lambda-twilio`) already reads; foursure, kaios-calorie-counter and kaios-t9-wizard all send to it.
  - The usual CloudWatch Logs permissions (`AWSLambdaBasicExecutionRole`)

### 5. Lambda environment variables

| Variable | Value |
|---|---|
| `DOMAIN_NAMES` | `https://alarm.elliscode.com`. This is the browser origin allowlist (comma-separated). |
| `DYNAMODB_TABLE_NAME` | `arduino-alarm-clock` |
| `ADMIN_PHONES` | Comma-separated 10-digit numbers that are allowed to log in |
| `SMS_SQS_QUEUE_URL` | URL of the existing shared SMS queue (same value as in foursure) |
| `ADMIN_COOKIE_DOMAIN` | `.alarm.elliscode.com` (keep the leading dot) |
| `DEVICE_KEY` | A long random secret. Generate one with `openssl rand -hex 24`, then copy the same value into `arduino_secrets.h` as `SECRET_DEVICE_KEY`. |

### 6. API Gateway

- [ ] Create an **HTTP API** (a REST API works too, since the code accepts both event shapes). Give it an `ANY /{proxy+}` route that targets the step 4 Lambda.
- [ ] Use the `$default` stage with auto-deploy.
- [ ] Add a custom domain `api.alarm.elliscode.com`:
  - It needs an ACM certificate **in the API's region**.
  - Map it to the API and stage.
  - Add a Route53 ALIAS record pointing at the domain's API Gateway target.
- [ ] **No CORS settings on the gateway.** The Lambda adds its own CORS headers, and every browser call is a simple POST, so there's never a preflight.
- [ ] Don't put a WAF or anything else in front of it that requires an `Origin` header. The Arduino doesn't send one; it authenticates `/device/sync` with `DEVICE_KEY` instead.

> If you skip the custom domain and call the raw `execute-api` URL with a named stage, the stage name becomes part of the path. In that case, set `API_SYNC_PATH` in `arduino/alarm-clock/config.h` to `"/<stage>/device/sync"`.

### 7. Point the code at your real names

If you used the placeholder names above, skip this step.

| File | Constant |
|---|---|
| `s3/js/api.js` | `API_BASE` |
| `s3/release.sh` | `BUCKET` |
| `backend/release.sh` | `--function-name=` |
| `arduino/alarm-clock/config.h` | `API_HOST` (and `API_SYNC_PATH`, see the note in step 6) |

---

## Part 2: First run

1. [ ] Deploy the backend and the site once (Part 3, steps 1 and 2).
2. [ ] Open `https://alarm.elliscode.com` and log in with a number from `ADMIN_PHONES`. The code arrives by text.
3. [ ] **Settings**: pick your time zone. The default is `America/New_York`.
4. [ ] **Songs**: the Animal Crossing riff from the old `songs.h` is already there. Press ▶ to hear it in the browser.
5. [ ] **Schedule**: re-create the old hardcoded alarms:
   - Weekdays at 5:45 AM
   - Weekends at 7:00 AM
6. [ ] Flash the board (Part 3, step 3).
7. [ ] Within about a minute, the status bar should change to **Online · checked in just now**.
8. [ ] Test it: on the Calendar, tap today, choose **Add a one-off alarm**, set it 2 minutes from now and save. The clock picks it up on its next check-in, which is every 5 minutes. To test faster, set Settings → "checks in every" to 30 s for a while, or power-cycle the board, which syncs immediately at boot. When it rings, press **Stop ringing** on the site. It should go quiet within about 10 s.

---

## Part 3: Shipping a change

### 1. Backend

```bash
cd backend && sh release.sh
```

`release.sh` zips `backend/lambda/` and runs `aws lambda update-function-code`. There's no build step, because the code only uses the standard library plus boto3, which the runtime already includes.

### 2. Site

```bash
cd s3 && sh release.sh
```

This is an `aws s3 sync --delete` of the `s3/` folder. With caching disabled there's nothing to invalidate. If you ever turn caching on, run `aws cloudfront create-invalidation --distribution-id <ID> --paths "/*"` after each deploy. Bump the `?v=` query strings in `index.html` when you change JS or CSS, so phones with a cached copy pick up the new files.

### 3. Arduino

One-time IDE setup:
- [ ] **Boards Manager**: install "Arduino UNO R4 Boards" (the `renesas_uno` core). It includes WiFiS3 and Arduino_LED_Matrix.
- [ ] **Library Manager**: install these three:
  - `NTPClient` by Fabrice Weinberg
  - `ArduinoJson` by Benoit Blanchon, **version 7.x**
  - `ArduinoHttpClient` by Arduino
- [ ] `cp arduino/alarm-clock/arduino_secrets.h.example arduino/alarm-clock/arduino_secrets.h`, then fill in your Wi-Fi details and `SECRET_DEVICE_KEY` (the same value as the Lambda's `DEVICE_KEY`). The file is gitignored.
- [ ] Optional: update the board's Wi-Fi module firmware (Tools → Firmware Updater) so that HTTPS root certificates are current.

Every time:
- [ ] Open `arduino/alarm-clock/alarm-clock.ino`, select the UNO R4 WiFi board and port, then click Upload.
- [ ] To watch the logs, set `DEBUG 1` in `config.h` and open the Serial Monitor at 9600 baud. With `DEBUG 1` the board **waits for the Serial Monitor to open before it starts**, so set it back to 0 before leaving the board on its own.

You can also do all of this from the command line with `arduino-cli`:

```bash
arduino-cli core install arduino:renesas_uno
arduino-cli lib install NTPClient ArduinoJson ArduinoHttpClient
arduino-cli compile --fqbn arduino:renesas_uno:unor4wifi arduino/alarm-clock
arduino-cli upload  --fqbn arduino:renesas_uno:unor4wifi -p /dev/cu.usbmodem* arduino/alarm-clock
```

---

## Part 4: Sanity checks

```bash
# API is up (needs an allowed Origin)
curl -s -X POST https://api.alarm.elliscode.com/test -H "Origin: https://alarm.elliscode.com"
# -> {"status": "up"}

# What the board will receive
curl -s -X POST https://api.alarm.elliscode.com/device/sync \
  -H "Content-Type: application/json" \
  -d '{"device_key":"<DEVICE_KEY>","firmware":"curl"}'
# -> {"now":…,"utc_offset":-18000,"alarms":[…],"songs":{…},"command":null,"poll":300}
```

Calling `/device/sync` with curl updates the "last checked in" time on the site, so the status bar will briefly show the clock as online. That's expected.

- [ ] An SMS login code arrives when you request one.
- [ ] A calendar change appears in the next `/device/sync` response.
- [ ] **Play on clock** (on the Songs tab) plays the song on the board within one check-in.

## Troubleshooting

- **The board's corner dot (row 7, col 11) stays lit.** That dot means the board is offline or its last sync failed. Set `DEBUG 1` to see which:
  - "Sync connect failed": DNS, TLS or Wi-Fi trouble. Updating the Wi-Fi firmware fixes most TLS failures.
  - "HTTP status 403": `SECRET_DEVICE_KEY` doesn't match `DEVICE_KEY`.
  - "HTTP status 404": wrong `API_SYNC_PATH`, usually a missing stage prefix.
- **The site shows "Forbidden" on everything.** The page's origin isn't listed in `DOMAIN_NAMES`. Values must match exactly, with no trailing slash.
- **Login works, but the next request says "session expired".** The cookie isn't being sent. Check that `ADMIN_COOKIE_DOMAIN` is `.alarm.elliscode.com` and that the API really is on a subdomain of it.
- **The time is an hour off.** The time zone in Settings is wrong. The board takes its UTC offset from the server on every check-in.
