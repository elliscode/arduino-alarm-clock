#include "timekeeper.h"

#include <NTPClient.h>
#include <WiFiS3.h>
#include <WiFiUdp.h>

#include "config.h"
#include "log.h"

static WiFiUDP udp;
static NTPClient ntp(udp);

// The UDP socket isn't opened in begin(): that runs before Wi-Fi is up and
// right as the module is being reset, and if opening fails then, NTPClient's
// forceUpdate() never retries it. So it's opened on the first tick with the
// network up, and reopened after a few failures in a row.
void Timekeeper::begin() { utcOffset_ = DEFAULT_UTC_OFFSET_S; }

Stage Timekeeper::ntpStage() const {
  if (fromNtp_) return STAGE_DONE;
  if (ntpFailsInARow_ > 0) return STAGE_RETRYING;
  return udpOpen_ ? STAGE_TRYING : STAGE_IDLE;
}

void Timekeeper::resetNtp() {
  if (udpOpen_) ntp.end();
  udpOpen_ = false;
  ntpAttempted_ = false;  // retry on the next tick
  ntpFailsInARow_ = 0;
}

void Timekeeper::tick(bool allowNetwork) {
  if (!allowNetwork) return;
  unsigned long now = millis();
  unsigned long wait = fromNtp_ ? NTP_REFRESH_MS : NTP_RETRY_MS;
  if (ntpAttempted_ && now - lastNtpAttempt_ < wait) return;
  ntpAttempted_ = true;
  lastNtpAttempt_ = now;

  if (ntpFailsInARow_ >= NTP_REOPEN_AFTER_FAILS) {
    LOGLN("Reopening NTP socket");
    ntp.end();
    udpOpen_ = false;
    ntpFailsInARow_ = 0;
  }
  if (!udpOpen_) {
    ntp.begin();
    udpOpen_ = true;
  }

  if (ntp.forceUpdate() && ntp.getEpochTime() > 1700000000UL) {
    uint32_t epoch = ntp.getEpochTime();
    if (set_) {
      LOG("NTP drift correction (s): ");
      LOGLN((long)epoch - (long)nowUtc());
    }
    setEpoch(epoch);
    fromNtp_ = true;
    if (!ntpEverOk_) ntpFirstOkAt_ = max(millis(), 1UL);
    ntpEverOk_ = true;
    ntpFailsInARow_ = 0;
  } else {
    LOGLN("NTP update failed");
    ntpFailsInARow_++;
    ntpTotalFails_++;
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
  if (!set_) firstSetAt_ = max(millis(), 1UL);
  set_ = true;
}
