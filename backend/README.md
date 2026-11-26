# Backend

One Python 3.15 Lambda behind API Gateway, using a single DynamoDB table. It has no dependencies beyond boto3, which the Lambda runtime already provides. The layout and the login code follow foursure; `alarmclock/utils.py` is a near-verbatim copy of `fourplay/utils.py`.

```
lambda/
  lambda_function.py      handler + route table
  alarmclock/
    utils.py              responses, CORS/origin check, DynamoDB helpers, SMS OTP login
    resolver.py           rules + overrides + time zone → concrete alarm times (pure functions)
    rules.py              weekly/daily rules
    overrides.py          per-date skip / replace / add
    songs.py              RTTTL songs and the RTTTL → [freq, ms] compiler
    settings.py           time zone, default song, ring length, poll interval
    device.py             /device/sync (the Arduino), device commands, status, calendar preview
tests/                    unittest with in-memory DynamoDB/SQS fakes
dev_server.py             runs the site + this code locally, no AWS
release.sh                zip + update-function-code
```

## Routes

Every route is `POST`, so browsers never send a CORS preflight. Each browser request must have an `Origin` header that appears in `DOMAIN_NAMES`, or it gets a 403. Logged-in routes also need the session cookie, plus `csrf` in the JSON body (the value comes from the `x-csrf-token` response header after login).

| Route | Auth | Purpose |
|---|---|---|
| `/device/sync` | `device_key` in body | **The Arduino's only call.** Returns the next 36 h of alarms (UTC epochs), the songs they use, the current UTC offset and any queued command. No `Origin` header is needed. |
| `/otp` | none | `{phone}` → texts a 6-digit code through the shared SQS → Twilio queue |
| `/login` | none | `{phone, otp}` → sets the session cookie and returns `x-csrf-token` |
| `/logged-in-check` | session | 200 if logged in |
| `/logout` | session | Ends the session |
| `/rules/list` `/rules/save` `/rules/delete` | session | Weekly rules: `{id?, name, days:[0-6 Mon=0], time:"HH:MM", song_id?, enabled}` |
| `/overrides/list` | session | `{from, to}` dates → overrides in that range |
| `/overrides/save` `/overrides/delete` | session | `{id?, date, mode: skip\|replace\|add, alarms:[{time, song_id?}], note}` |
| `/songs/list` `/songs/save` `/songs/delete` | session | `{id?, name, rtttl}` |
| `/songs/compile` | session | `{rtttl}` → `{notes: [[freq, ms]…]}` or 400 with a readable error. Used for live validation and browser preview. |
| `/settings/get` `/settings/save` | session | `{settings: {timezone, default_song_id, max_ring_minutes, poll_seconds}}` |
| `/preview` | session | `{from, to}` (max 62 days) → resolved alarms per date, plus overrides. Feeds the calendar. |
| `/status` | session | Last check-in, online/offline, what's ringing, next alarm |
| `/device/command` | session | `{command: "stop"}` or `{command: "play", song_id}`. Queued and delivered once, on the board's next check-in; expires after 10 min. |
| `/snooze` | session | `{minutes: 5\|10\|15\|30}`. Queues a stop if the clock is ringing, and adds a one-off alarm (key1 `snooze`) at now + minutes with the ringing alarm's song. Replaces any earlier snooze. |
| `/snooze/cancel` | session | Deletes the pending snooze. |
| `/test` | origin only | `{"status": "up"}` |

### How a day is resolved (`resolver.py`)

1. Start with every enabled rule whose `days` include that weekday. A "daily" rule is just one with all seven days.
2. If the date has any `skip` or `replace` override, drop all of the rule alarms.
3. Add the alarms from any `replace` and `add` overrides.

Times are local wall-clock times in the configured time zone, and `zoneinfo` converts them to UTC. On the spring-forward day, a nonexistent 2:30 rings at 3:30. On the fall-back day, a 1:30 alarm rings once, at the first 1:30.

### What the board receives

```json
{"now": 1795562066, "utc_offset": -18000,
 "alarms": [{"id": "r_ab12@2026-11-25", "at": 1795603500, "song": "s_animalcrossing", "max_ring": 1200}],
 "default_song": "s_animalcrossing",
 "songs": {"s_animalcrossing": "392,261,659,522,…"},
 "command": null, "poll": 300}
```

- Each song is a flat `freq,ms,freq,ms` string: `0` is a rest and `-1` is a random note. A single string costs the R4's 32 KB of RAM far less than nested JSON arrays would.
- A response holds at most 16 alarms and 4 songs. These limits must match `MAX_ALARMS` / `MAX_SONGS` in `arduino/alarm-clock/config.h`.
- The default song is always included. An alarm whose song didn't fit in the response plays the default instead.

## Environment variables

| Variable | Example | Description |
|---|---|---|
| `DOMAIN_NAMES` | `https://alarm.elliscode.com` | Allowed browser origins, comma-separated |
| `DYNAMODB_TABLE_NAME` | `arduino-alarm-clock` | The single table |
| `ADMIN_PHONES` | `5555550100` | Who can log in, comma-separated 10-digit numbers |
| `SMS_SQS_QUEUE_URL` | `https://sqs.us-east-1.amazonaws.com/…/sms` | The existing shared queue that the Twilio Lambda reads |
| `ADMIN_COOKIE_DOMAIN` | `.alarm.elliscode.com` | Session cookie domain |
| `DEVICE_KEY` | `openssl rand -hex 24` | Shared secret with the Arduino (`SECRET_DEVICE_KEY`) |

## Developing

```bash
# tests
uv run --no-project --python 3.14 --with boto3 python -m unittest discover backend/tests -v

# local site + API, no AWS. The login code prints in the terminal; phone 5555550100
uv run --no-project --python 3.14 --with boto3 python backend/dev_server.py
open http://localhost:8000

# format (line length 120 is set in pyproject.toml)
uv run --no-project --python 3.14 --with black black backend
```

Python 3.14 is required, because `black` on 3.14 writes the new `except A, B:` syntax.

## Releasing

```bash
cd backend && sh release.sh
```

For first-time AWS setup, see `../DEPLOYMENT_STEPS.md`.
