// Web-controlled alarm clock for the Arduino UNO R4 WiFi.
//
// The board is deliberately simple: it keeps time (NTP), draws the time on the
// LED matrix, checks in with the server every few minutes, and plays whatever
// alarms the server says are coming up. Schedules, overrides, time zones, DST
// and song choice all live on the website (see ../../backend).
//
// Nothing in loop() blocks for long, except the network calls (TLS sync and
// NTP), each a second or two and spaced out.

#include "bootlog.h"
#include "bootstatus.h"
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
BootLog bootLog;

// Epoch of the last alarm we rang, also kept in EEPROM (bootLog) so a reboot
// neither rings it again nor skips one that came due while the board was down
// (see checkAlarms).
uint32_t lastFiredAt = 0;
bool lastFiredInitialized = false;

unsigned long lastSyncAttempt = 0;
bool syncedOnce = false;
bool lastSyncOk = false;
bool syncEverOk = false;
bool syncSoon = true;
unsigned long retryMs = RETRY_MIN_MS;
uint16_t syncFails = 0;
int16_t lastSyncError = 0;
bool bootLogSent = false;
bool wasPlaying = false;
unsigned long buttonLowSince = 0;

// Watchdogs (see checkBootWatchdog / checkStaleSync).
bool bootKicked = false;
unsigned long lastSyncOkAt = 0;  // millis() of the last good check-in (0 = boot)
bool staleKicked = false;
unsigned long staleKickAt = 0;

void setup() {
#if DEBUG
  Serial.begin(9600);
  while (!Serial);
#endif
  display.begin();
  display.showBoot(bootStatus());  // logo right away; the dots fill in from loop()
  bootLog.begin();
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
  // With no time yet, the server check-in goes first: it has worked on every
  // boot, while the first NTP try right after boot has hung ~11 s and failed
  // on every boot (boot log, Dec 2026). NTP still runs as soon as the
  // check-in has been tried once, as a backup if it failed and to keep the
  // time accurate after.
  bool ntpAllowed = timekeeper.isSet() || syncedOnce;
  timekeeper.tick(net.connected() && !playing && ntpAllowed);
  trackBoot();
  checkBootWatchdog();
  checkStaleSync();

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
  } else if (timekeeper.isSet() && bootScreenHeld()) {
    display.showTime(timekeeper.nowLocal(), !net.connected() || !lastSyncOk);
  } else {
    display.showBoot(bootStatus());
  }
}

// True once the boot screen has stayed up for the hold time (Settings on the
// site, else BOOT_SCREEN_HOLD_MS) past the moment the clock got the time. The
// check-in that brings the setting usually lands within that first moment.
// Only the display waits: alarms work from the moment the time is set.
bool bootScreenHeld() {
  static unsigned long timeSetAt = 0;
  static bool held = false;
  if (held) return true;
  if (!timeSetAt) timeSetAt = max(millis(), 1UL);
  held = millis() - timeSetAt >= schedule.bootHoldMs();
  return held;
}

Stage syncStage() {
  if (syncEverOk) return STAGE_DONE;
  if (syncedOnce) return STAGE_RETRYING;
  return net.connected() ? STAGE_TRYING : STAGE_IDLE;
}

BootStatus bootStatus() {
  BootStatus s;
  s.modem = net.modemStage();
  s.wifi = net.wifiStage();
  s.ntp = timekeeper.ntpStage();
  s.sync = syncStage();
  // Rounded up: all four lit means the last quarter, i.e. a reboot is near.
  unsigned long up = millis();
  s.rebootQuarters = up >= BOOT_TIME_TIMEOUT_MS ? 4 : (up * 4 + BOOT_TIME_TIMEOUT_MS - 1) / BOOT_TIME_TIMEOUT_MS;
  return s;
}

// Record when this boot first reached each step (a no-op once it has), using
// when it happened rather than now.
void trackBoot() {
  bootLog.setCounts(timekeeper.ntpFails(), syncFails, lastSyncError);
  if (net.modemOkAt()) bootLog.milestone(MS_MODEM, net.modemOkAt());
  if (net.firstConnectedAt()) bootLog.milestone(MS_WIFI, net.firstConnectedAt());
  if (timekeeper.ntpFirstOkAt()) bootLog.milestone(MS_NTP, timekeeper.ntpFirstOkAt());
  if (timekeeper.firstSetAt()) bootLog.milestone(MS_TIME, timekeeper.firstSetAt());
}

void rebootNow(ResetReason reason) {
  LOG("Rebooting, reason ");
  LOGLN((int)reason);
  bootLog.setCounts(timekeeper.ntpFails(), syncFails, lastSyncError);
  bootLog.prepareReset(reason);
  // The module isn't reset with the board, so reset it too. (It also gets a
  // soft reset on the first command after boot, but don't rely on that alone.)
  net.resetModule();
  delay(500);
  NVIC_SystemReset();
}

// No time yet, however long it's been: the logo stays up and no alarm can
// ring. That happens even with Wi-Fi joined (the module wedges, NTP and the
// check-in both fail), so Wi-Fi state doesn't matter here. First rejoin Wi-Fi
// and reopen NTP; then reboot the module and the board. A reboot from
// here is cheap: without the time there are no alarms to lose.
void checkBootWatchdog() {
  if (timekeeper.isSet()) return;
  unsigned long up = millis();
  if (!bootKicked && up >= BOOT_KICK_MS && net.connected() && timekeeper.ntpFails() > 0 && syncFails > 0) {
    LOGLN("WiFi up but no time: rejoining");
    bootKicked = true;
    net.reconnect();
    timekeeper.resetNtp();
    syncSoon = true;
  }
  if (up >= BOOT_TIME_TIMEOUT_MS) rebootNow(RESET_NO_TIME);
}

// Running, but no good check-in for a long time: snoozes (which only exist on
// the server) and schedule changes can't arrive. Rejoin Wi-Fi first. Only
// reboot if it still fails and the module looks wedged: Wi-Fi joined but NTP
// failing too. Not when Wi-Fi can't join (router down) or NTP works (the
// server or AWS is down): a reboot loses the time and the cached 36 h of
// alarms, so it would turn an outage into missed alarms. Never while ringing.
void checkStaleSync() {
  if (!timekeeper.isSet() || player.isPlaying()) return;
  unsigned long staleMs = max(3 * schedule.pollMs(), STALE_SYNC_MIN_MS);
  unsigned long now = millis();
  if (now - lastSyncOkAt < staleMs) return;
  if (staleKicked && now - staleKickAt < staleMs) return;
  if (staleKicked && net.connected() && !timekeeper.ntpHealthy()) rebootNow(RESET_STALE_SYNC);
  LOGLN("No check-in for too long: rejoining WiFi");
  staleKicked = true;
  staleKickAt = now;
  net.reconnect();
  timekeeper.resetNtp();
  syncSoon = true;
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
    // Until the clock has the time, keep trying every RETRY_MIN_MS: the
    // check-in may be the only way to get it.
    unsigned long interval = !timekeeper.isSet() ? RETRY_MIN_MS : lastSyncOk ? schedule.pollMs() : retryMs;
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
  // Send the boot log until a check-in has carried this boot's own record
  // with its check-in milestone in it (so normally the first two).
  bool sendLog = !bootLogSent && !player.isPlaying();
  bool logHasSync = bootLog.currentHasSync();
  SyncResult r = schedule.sync(ringingId, sendLog ? &bootLog : nullptr);
  lastSyncOk = r.ok;
  if (!r.ok) {
    syncFails++;
    lastSyncError = r.error;
    // Back off only once the clock is running; until then retry quickly.
    if (timekeeper.isSet()) retryMs = min(retryMs * 2, RETRY_MAX_MS);
    return;
  }
  syncEverOk = true;
  lastSyncOkAt = millis();
  staleKicked = false;
  if (sendLog && logHasSync) bootLogSent = true;
  bootLog.milestone(MS_SYNC, millis());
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
    // Catch up on an alarm (or snooze) that came due in the last few minutes,
    // e.g. while the board was rebooting, unless it's the one that last rang.
    // Nothing stored (first boot on this firmware): ring nothing from before
    // now, as before.
    uint32_t stored = bootLog.lastFiredAt();
    lastFiredAt = (stored && stored <= now) ? max(stored, (uint32_t)(now - BOOT_CATCHUP_S)) : now;
    lastFiredInitialized = true;
  }
  // A test play gets interrupted by a real alarm; a real alarm doesn't.
  if (player.isPlaying() && player.alarmId()[0]) return;

  const Alarm* due = schedule.due(now, lastFiredAt);
  if (!due) return;
  // Copy it: the check-in below replaces the schedule it points into.
  Alarm alarm = *due;
  lastFiredAt = alarm.at;
  bootLog.setLastFiredAt(alarm.at);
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
