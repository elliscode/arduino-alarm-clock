#pragma once
#include <Arduino.h>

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

 private:
  void setEpoch(uint32_t epoch);
  bool set_ = false;
  bool fromNtp_ = false;
  uint32_t epochAtSync_ = 0;
  unsigned long millisAtSync_ = 0;
  unsigned long lastNtpAttempt_ = 0;
  bool ntpAttempted_ = false;
  int32_t utcOffset_ = 0;
};
