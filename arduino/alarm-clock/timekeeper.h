#pragma once
#include <Arduino.h>
#include "bootstatus.h"

// Wall-clock time. Keeps UTC as "epoch at last sync + millis() since", and
// re-syncs from NTP every NTP_REFRESH_MS. The UNO R4's onboard RTC drifts too
// much to be worth using (see the old git history), so it isn't.
//
// Local time = UTC + the offset the server sends on every sync, which is how
// DST happens without the board knowing anything about time zones.
class Timekeeper {
 public:
  void begin();
  // Only does network I/O (a ~1s blocking NTP request) when allowNetwork.
  void tick(bool allowNetwork);
  bool isSet() const { return set_; }
  uint32_t nowUtc() const;
  uint32_t nowLocal() const { return nowUtc() + utcOffset_; }
  void setUtcOffset(int32_t seconds) { utcOffset_ = seconds; }
  // Backup time source: the server's "now", used only until NTP works.
  void setFromServer(uint32_t epoch);
  // Close the NTP socket; it's reopened (and NTP retried) on the next tick.
  void resetNtp();
  // The last NTP attempt worked: the network itself is fine.
  bool ntpHealthy() const { return fromNtp_; }
  bool ntpEverOk() const { return ntpEverOk_; }
  // millis() when NTP first worked / the time was first set; 0 = not yet.
  unsigned long ntpFirstOkAt() const { return ntpFirstOkAt_; }
  unsigned long firstSetAt() const { return firstSetAt_; }
  uint16_t ntpFails() const { return ntpTotalFails_; }
  Stage ntpStage() const;

 private:
  void setEpoch(uint32_t epoch);
  bool set_ = false;
  bool fromNtp_ = false;
  uint32_t epochAtSync_ = 0;
  unsigned long millisAtSync_ = 0;
  unsigned long lastNtpAttempt_ = 0;
  bool ntpAttempted_ = false;
  bool ntpEverOk_ = false;
  unsigned long ntpFirstOkAt_ = 0;
  unsigned long firstSetAt_ = 0;
  bool udpOpen_ = false;
  uint8_t ntpFailsInARow_ = 0;
  uint16_t ntpTotalFails_ = 0;
  int32_t utcOffset_ = 0;
};
