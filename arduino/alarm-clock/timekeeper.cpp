#include "timekeeper.h"

#include <NTPClient.h>
#include <WiFiS3.h>
#include <WiFiUdp.h>

#include "config.h"
#include "log.h"

static WiFiUDP udp;
static NTPClient ntp(udp);

void Timekeeper::begin() {
  utcOffset_ = DEFAULT_UTC_OFFSET_S;
  ntp.begin();
}

void Timekeeper::tick(bool allowNetwork) {
  if (!allowNetwork) return;
  unsigned long now = millis();
  unsigned long wait = fromNtp_ ? NTP_REFRESH_MS : NTP_RETRY_MS;
  if (ntpAttempted_ && now - lastNtpAttempt_ < wait) return;
  ntpAttempted_ = true;
  lastNtpAttempt_ = now;

  if (ntp.forceUpdate() && ntp.getEpochTime() > 1700000000UL) {
    uint32_t epoch = ntp.getEpochTime();
    if (set_) {
      LOG("NTP drift correction (s): ");
      LOGLN((long)epoch - (long)nowUtc());
    }
    setEpoch(epoch);
    fromNtp_ = true;
  } else {
    LOGLN("NTP update failed");
    // Retry sooner than the full refresh interval.
    fromNtp_ = false;
  }
}

uint32_t Timekeeper::nowUtc() const {
  // Unsigned subtraction survives millis() wrapping (every ~49 days), and
  // NTP re-syncs far more often than that.
  return epochAtSync_ + (millis() - millisAtSync_) / 1000UL;
}

void Timekeeper::setFromServer(uint32_t epoch) {
  if (fromNtp_ || epoch < 1700000000UL) return;
  setEpoch(epoch);
}

void Timekeeper::setEpoch(uint32_t epoch) {
  epochAtSync_ = epoch;
  millisAtSync_ = millis();
  set_ = true;
}
