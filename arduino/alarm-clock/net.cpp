#include "net.h"

#include <WiFiS3.h>

#include "arduino_secrets.h"
#include "config.h"
#include "log.h"

void Net::begin() {
  if (WiFi.status() == WL_NO_MODULE) {
    LOGLN("Communication with WiFi module failed!");
    return;  // tick() keeps trying; the display shows the offline dot
  }
  if (WiFi.firmwareVersion() < WIFI_FIRMWARE_LATEST_VERSION) {
    LOGLN("Please upgrade the WiFi firmware");
  }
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
  LOG("Connecting to ");
  LOGLN(SECRET_SSID);
  WiFi.begin(SECRET_SSID, SECRET_PASS);
  connected_ = WiFi.status() == WL_CONNECTED;
}
