#include "net.h"

#include <WiFiS3.h>
#include <string.h>

#include "arduino_secrets.h"
#include "config.h"
#include "log.h"

// The module answering at all. (WiFi.status() can't tell: it returns 0, i.e.
// WL_IDLE_STATUS, when the module doesn't reply, never WL_NO_MODULE.)
// firmwareVersion() returns "99.99.99" when the module doesn't reply.
bool Net::probeModem() {
  modemProbed_ = true;
  const char* version = WiFi.firmwareVersion();
  modemOk_ = strcmp(version, "99.99.99") != 0;
  if (modemOk_ && !modemOkAt_) modemOkAt_ = max(millis(), 1UL);
  if (!modemOk_) {
    LOGLN("WiFi module not answering");
  } else if (strcmp(version, WIFI_FIRMWARE_LATEST_VERSION) < 0) {
    LOGLN("Please upgrade the WiFi firmware");
  }
  return modemOk_;
}

void Net::begin() { probeModem(); }

Stage Net::wifiStage() const {
  if (connected_) return STAGE_DONE;
  if (attempted_) return STAGE_RETRYING;
  return modemOk_ ? STAGE_TRYING : STAGE_IDLE;
}

void Net::noteConnected() {
  if (connected_ && !firstConnectedAt_) firstConnectedAt_ = max(millis(), 1UL);
}

void Net::reconnect() {
  LOGLN("Rejoining WiFi");
  WiFi.disconnect();
  connected_ = false;
  attempted_ = false;  // so the next tick that may block rejoins right away
  lastStatusCheck_ = millis();
}

void Net::resetModule() {
  WiFi.end();  // sends the module a soft reset
  connected_ = false;
}

void Net::tick(bool allowBlocking) {
  // WiFi.status() is a round trip to the ESP32 co-processor (enough to nudge
  // note timing), so don't ask at all while a song plays (allowBlocking is
  // false then), and otherwise at most once a second.
  if (!allowBlocking && attempted_) return;
  unsigned long now = millis();
  if (now - lastStatusCheck_ < 1000 && attempted_) return;
  lastStatusCheck_ = now;

  bool isUp = WiFi.status() == WL_CONNECTED;
  if (isUp != connected_) {
    connected_ = isUp;
    noteConnected();
    if (isUp) {
      LOG("Connected to ");
      LOG(WiFi.SSID());
      LOG(", IP ");
      LOG(WiFi.localIP());
      LOG(", RSSI ");
      LOGLN(WiFi.RSSI());
    } else {
      LOGLN("WiFi lost");
    }
  }
  if (connected_ || !allowBlocking) return;
  if (attempted_ && now - lastAttempt_ < WIFI_RETRY_MS) return;

  attempted_ = true;
  lastAttempt_ = now;
  if (!modemOk_ && !probeModem()) return;  // try again in WIFI_RETRY_MS
  LOG("Connecting to ");
  LOGLN(SECRET_SSID);
  WiFi.begin(SECRET_SSID, SECRET_PASS);
  connected_ = WiFi.status() == WL_CONNECTED;
  noteConnected();
}
