# Arduino WiFi Alarm Clock

An alarm clock built on an Arduino® UNO R4 WiFi. You set its alarms from a small website, which is behind an SMS login. The site has:
- a weekly/daily schedule
- a calendar for skipping days, changing a day's alarms, or adding one-offs
- per-alarm songs that you can change at any time

The board gets the time from NTP and shows it on its LED matrix. Every few minutes it asks the server what's coming up, then plays those alarms through a speaker.

## Repo layout

| Folder | What |
|---|---|
| [`arduino/alarm-clock/`](arduino/alarm-clock) | Firmware. Open `alarm-clock.ino` in the Arduino IDE. |
| [`backend/`](backend) | Python Lambda: API, schedule resolver, SMS login. See [`backend/README.md`](backend/README.md). |
| [`s3/`](s3) | The website. Plain HTML/JS, no build step. |
| [`DEPLOYMENT_STEPS.md`](DEPLOYMENT_STEPS.md) | AWS setup checklist and release steps |

## How it fits together

```
 phone/browser ──HTTPS──► CloudFront ──► S3 (s3/ site)
       │
       └──POST + cookie──► API Gateway ──► Lambda ──► DynamoDB
                                             │  └──► SQS ──► Twilio Lambda ──► SMS login code
 Arduino ──HTTPS POST /device/sync (device key)─┘
```

The server does all the scheduling work. It combines your rules and overrides with the time zone, handles DST, and sends the board a list of UTC times for the next 36 hours. Each song arrives already converted to frequency/duration pairs. The board's only jobs are keeping time, drawing the display, playing notes and checking in.

## Features

- **Schedule**: weekly rules ("Weekdays 5:45", "Every day 7:00"), each with its own song, and each can be switched on or off.
- **Calendar**: a month view of what will actually ring. Tap a day to skip it, replace its alarms, or add a one-off.
- **Songs**: written in [RTTTL](https://en.wikipedia.org/wiki/Ring_Tone_Text_Transfer_Language) (the old Nokia ringtone format; you can find almost anything by searching "<song> RTTTL"). You can preview a song in the browser and play it on the clock with one button. An extra `r` note plays a random pitch. Alarms default to **🎲 Random**, which plays a different song from the bank each day (the pick is fixed per ring, so the calendar shows what it will be and snooze replays the same one). You can also pin an alarm to one song. If that song is deleted, the alarm goes back to Random.
- **Stop ringing** from the website. While ringing, the clock checks in between passes of the song (about every 10 s). You can also wire an optional button to D2.
- **Status**: when the clock last checked in, whether it's ringing, and the next alarm.
- **DST and time zones** are handled automatically.
- **Limits and fallbacks**: alarms stop after a maximum ring time (default 20 minutes). If the clock was offline at alarm time, it rings for whatever is left of the window once it notices.

## Boot screen

While the clock is starting up, it shows the logo with a column of status dots down the left edge. Once it has the time, the clock face replaces them. If it still has no time after 2 minutes, it reboots itself. Every boot is recorded and shown on the site under **Settings → Recent boots**.

![Boot screen status dots: Wi-Fi module, Wi-Fi, NTP time, server check-in, and the reboot countdown](docs/boot-status.svg)

## Hardware

- Arduino UNO R4 WiFi
- An 8 Ω speaker between GND and pin 3
- Optional: a momentary button between D2 and GND for dismissing alarms. Set `USE_BUTTON 1` in `config.h` if you add one.

## Libraries

From the Arduino Library Manager:
- [NTPClient](https://github.com/arduino-libraries/NTPClient)
- [ArduinoJson](https://arduinojson.org/) 7.x
- [ArduinoHttpClient](https://github.com/arduino-libraries/ArduinoHttpClient)

WiFiS3 and Arduino_LED_Matrix come with the UNO R4 board package.

## Limitations

- The schedule is held in RAM only. If the power goes out *and* the internet is down when the board comes back, it has no alarms until it can reach the server.
- Each check-in over HTTPS takes a second or two. While ringing, check-ins happen only between passes of the song, so each one shows up as a slightly longer gap before the song repeats instead of a stall mid-tune.
- A change made on the site reaches the clock on its next check-in. That's every 5 minutes by default, and you can change the interval in Settings.
