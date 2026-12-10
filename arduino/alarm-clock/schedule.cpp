#include "schedule.h"

#include <ArduinoHttpClient.h>
#include <ArduinoJson.h>
#include <WiFiS3.h>
#include <string.h>

#include "arduino_secrets.h"
#include "log.h"

#ifndef SECRET_DEVICE_KEY
#error "Add SECRET_DEVICE_KEY to arduino_secrets.h (see arduino_secrets.h.example)"
#endif

static WiFiSSLClient tls;

void Schedule::begin() { loadFallbackSong(fallback_); }

SyncResult Schedule::sync(const char* ringingId, const BootLog* bootLog) {
  SyncResult result;

  JsonDocument request;
  request["device_key"] = SECRET_DEVICE_KEY;
  request["firmware"] = FIRMWARE_VERSION;
  if (ringingId && ringingId[0]) {
    request["ringing"] = ringingId;
  } else {
    request["ringing"] = nullptr;
  }
  if (bootLog) {
    request["boot_count"] = bootLog->bootCount();
    bootLog->toJson(request["boot_log"].to<JsonArray>());
  }
  String body;
  serializeJson(request, body);

  HttpClient http(tls, API_HOST, API_PORT);
  http.setTimeout(HTTP_TIMEOUT_MS);
  http.setHttpResponseTimeout(HTTP_TIMEOUT_MS);
  int err = http.post(API_SYNC_PATH, "application/json", body);
  if (err != 0) {
    LOG("Sync connect failed: ");
    LOGLN(err);
    http.stop();
    result.error = err;
    return result;
  }
  int status = http.responseStatusCode();
  if (status != 200) {
    LOG("Sync HTTP status ");
    LOGLN(status);
    http.stop();
    result.error = status;
    return result;
  }
  // responseBody() de-chunks if API Gateway sends chunked encoding. The body
  // is a few KB (songs are compact strings), fine for the R4's 32KB.
  String response = http.responseBody();
  http.stop();

  JsonDocument doc;
  DeserializationError jsonErr = deserializeJson(doc, response);
  response = String();  // free it before we fill the arrays
  if (jsonErr) {
    LOG("Sync JSON error: ");
    LOGLN(jsonErr.c_str());
    result.error = SYNC_ERR_JSON;
    return result;
  }

  // Parsed OK; only now replace what we had.
  songCount_ = 0;
  for (JsonPair kv : doc["songs"].as<JsonObject>()) {
    if (songCount_ >= MAX_SONGS) break;
    if (parseSong(kv.key().c_str(), kv.value().as<const char*>(), songs_[songCount_])) songCount_++;
  }

  alarmCount_ = 0;
  for (JsonObject a : doc["alarms"].as<JsonArray>()) {
    if (alarmCount_ >= MAX_ALARMS) break;
    Alarm& alarm = alarms_[alarmCount_++];
    copyString(alarm.id, a["id"] | "", sizeof(alarm.id));
    alarm.at = a["at"] | 0UL;
    alarm.song = findSong(a["song"] | "");
    alarm.maxRingS = a["max_ring"] | FALLBACK_MAX_RING_S;
  }

  pollMs_ = (unsigned long)(doc["poll"] | (DEFAULT_POLL_MS / 1000UL)) * 1000UL;
  unsigned long holdS = doc["boot_hold"] | (BOOT_SCREEN_HOLD_MS / 1000UL);
  bootHoldMs_ = constrain(holdS, 1UL, 60UL) * 1000UL;
  hasData_ = true;

  result.ok = true;
  result.serverNow = doc["now"] | 0UL;
  result.utcOffset = doc["utc_offset"] | DEFAULT_UTC_OFFSET_S;
  JsonObject command = doc["command"].as<JsonObject>();
  if (!command.isNull()) {
    const char* type = command["type"] | "";
    if (strcmp(type, "stop") == 0) result.command = CMD_STOP;
    if (strcmp(type, "play") == 0) {
      result.command = CMD_PLAY;
      result.commandSong = findSong(command["song"] | "");
    }
  }

  LOG("Synced: ");
  LOG(alarmCount_);
  LOG(" alarms, ");
  LOG(songCount_);
  LOG(" songs, offset ");
  LOGLN(result.utcOffset);
  return result;
}

const Alarm* Schedule::due(uint32_t nowUtc, uint32_t lastFiredAt) const {
  const Alarm* best = nullptr;
  for (uint8_t i = 0; i < alarmCount_; i++) {
    const Alarm& a = alarms_[i];
    if (a.at > nowUtc || a.at <= lastFiredAt) continue;
    if (nowUtc - a.at >= a.maxRingS) continue;
    if (!best || a.at < best->at) best = &a;
  }
  return best;
}

const Alarm* Schedule::find(const char* id) const {
  for (uint8_t i = 0; i < alarmCount_; i++) {
    if (strcmp(alarms_[i].id, id) == 0) return &alarms_[i];
  }
  return nullptr;
}

const Song& Schedule::songFor(int8_t index) const {
  if (index >= 0 && index < songCount_) return songs_[index];
  return fallback_;
}

int8_t Schedule::findSong(const char* id) const {
  if (!id || !id[0]) return -1;
  for (uint8_t i = 0; i < songCount_; i++) {
    if (strcmp(songs_[i].id, id) == 0) return i;
  }
  return -1;
}
