// Web-controlled alarm clock for the Arduino UNO R4 WiFi.
//
// The board is deliberately simple: it keeps time (NTP), draws the time on the
// LED matrix, checks in with the server every few minutes, and plays whatever
// alarms the server says are coming up. Schedules, overrides, time zones, DST
// and song choice all live on the website (see ../../backend).
//
// Nothing in loop() blocks for long, except the network calls (TLS sync and
// NTP), each a second or two and spaced out.

#include "config.h"
#include "display.h"
#include "log.h"
#include "net.h"
#include "player.h"
#include "schedule.h"
#include "timekeeper.h"

Net net;
Timekeeper timekeeper;
Display display;
Schedule schedule;
Player player;

// Epoch of the last alarm we rang. Starts at boot time so nothing from before
// power-up rings.
uint32_t lastFiredAt = 0;
bool lastFiredInitialized = false;

unsigned long lastSyncAttempt = 0;
bool syncedOnce = false;
bool lastSyncOk = false;
bool syncSoon = true;
unsigned long retryMs = RETRY_MIN_MS;
bool wasPlaying = false;
unsigned long buttonLowSince = 0;

void setup() {
#if DEBUG
  Serial.begin(9600);
  while (!Serial);
#endif
  display.begin();
  display.showBoot();
  player.begin();
  schedule.begin();
#if USE_BUTTON
  pinMode(BUTTON_PIN, INPUT_PULLUP);
#endif
  net.begin();
  timekeeper.begin();
  LOGLN("Booted firmware " FIRMWARE_VERSION);
}

void loop() {
  bool playing = player.isPlaying();
  // Reconnecting Wi-Fi and NTP both block, so skip them while ringing.
  net.tick(!playing);
  timekeeper.tick(net.connected() && !playing);
  checkBootWatchdog();

  checkAlarms();
  checkButton();
  player.tick();
  // After player.tick(), so that while ringing a check-in can run exactly at
  // the song's loop boundary (see syncIfDue).
  syncIfDue();

  // Report "no longer ringing" to the site right away.
  if (wasPlaying && !player.isPlaying()) syncSoon = true;
  wasPlaying = player.isPlaying();

  if (player.isPlaying()) {
    display.showRinging();
  } else if (timekeeper.isSet()) {
    display.showTime(timekeeper.nowLocal(), !net.connected() || !lastSyncOk);
  }
}

// Stuck on the boot logo with no Wi-Fi for too long: reboot and try again.
// Only before the clock has ever had the time, so a Wi-Fi outage later on
// just shows the offline dot instead of rebooting.
void checkBootWatchdog() {
  if (timekeeper.isSet() || net.connected()) return;
  if (millis() < BOOT_WIFI_TIMEOUT_MS) return;
  LOGLN("No Wi-Fi since boot, restarting");
  delay(100);
  NVIC_SystemReset();
}

void syncIfDue() {
  if (!net.connected()) return;
  unsigned long since = millis() - lastSyncAttempt;
  if (player.isPlaying()) {
    // A check-in blocks for 1-3s (TLS handshake), which is an audible stall
    // if it lands mid-song. So while ringing, only check in between passes of
    // the song, unless the song is so long that Stop would take ages.
    bool atBreak = player.atLoopBoundary() && since >= RINGING_POLL_MS;
    if (!atBreak && since < RINGING_MAX_GAP_MS) return;
  } else {
    unsigned long interval = lastSyncOk ? schedule.pollMs() : retryMs;
    if (!syncSoon && syncedOnce && since < interval) return;
  }

  syncNow(player.isPlaying() ? player.alarmId() : "");
}

// One check-in, telling the site which alarm is ringing ("" for none), then
// acting on what comes back. Blocks for the TLS round trip (1-3s usually).
void syncNow(const char* ringingId) {
  syncSoon = false;
  syncedOnce = true;
  lastSyncAttempt = millis();
  SyncResult r = schedule.sync(ringingId);
  lastSyncOk = r.ok;
  if (!r.ok) {
    retryMs = min(retryMs * 2, RETRY_MAX_MS);
    return;
  }
  retryMs = RETRY_MIN_MS;
  timekeeper.setFromServer(r.serverNow);
  timekeeper.setUtcOffset(r.utcOffset);

  if (r.command == CMD_STOP) {
    player.stop();
  } else if (r.command == CMD_PLAY && !player.isPlaying()) {
    // "Play on clock" from the site: once through, not reported as an alarm.
    player.start(schedule.songFor(r.commandSong), 0, "");
  }
}

void checkAlarms() {
  if (!timekeeper.isSet()) return;
  uint32_t now = timekeeper.nowUtc();
  if (!lastFiredInitialized) {
    lastFiredAt = now;
    lastFiredInitialized = true;
  }
  // A test play gets interrupted by a real alarm; a real alarm doesn't.
  if (player.isPlaying() && player.alarmId()[0]) return;

  const Alarm* due = schedule.due(now, lastFiredAt);
  if (!due) return;
  // Copy it: the check-in below replaces the schedule it points into.
  Alarm alarm = *due;
  lastFiredAt = alarm.at;
  player.stop();

  // Tell the site it's ringing *before* the first note, so even an alarm
  // stopped within a few seconds shows up in the history. This delays the
  // first note by the check-in (1-3s, up to HTTP_TIMEOUT_MS if the network is
  // bad); doing it mid-song instead would be an audible stall. It also soaks
  // up any stale "stop" left over from the site so it can't cut this alarm off.
  if (net.connected()) {
    syncNow(alarm.id);
    player.stop();  // in case the check-in delivered a test "play"
    // Song indexes may have moved in the new copy. If the alarm is gone from
    // it, ring anyway: a missed alarm is worse than an unwanted one.
    const Alarm* fresh = schedule.find(alarm.id);
    if (fresh) alarm.song = fresh->song;
    now = timekeeper.nowUtc();
  }

  // If we noticed late (e.g. Wi-Fi was down), ring for whatever's left.
  // (The check-in may have nudged the clock back a little: not late at all.)
  uint32_t late = now > alarm.at ? now - alarm.at : 0;
  if (late >= alarm.maxRingS) return;
  player.start(schedule.songFor(alarm.song), (alarm.maxRingS - late) * 1000UL, alarm.id);
  // Restart the check-in clock so the ringing rules in syncIfDue count from
  // the first note.
  lastSyncAttempt = millis();
}

void checkButton() {
#if USE_BUTTON
  if (digitalRead(BUTTON_PIN) == HIGH) {
    buttonLowSince = 0;
    return;
  }
  if (buttonLowSince == 0) buttonLowSince = millis();
  if (millis() - buttonLowSince > 50) player.stop();  // 50ms debounce
#endif
}
