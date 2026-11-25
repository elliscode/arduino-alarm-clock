#pragma once
#include <Arduino.h>

// Keeps Wi-Fi up. WiFi.begin() on the UNO R4 blocks for a few seconds, so
// tick() only (re)connects when the caller says blocking is OK (i.e. not while
// an alarm is playing).
class Net {
 public:
  void begin();
  void tick(bool allowBlocking);
  bool connected() const { return connected_; }

 private:
  bool connected_ = false;
  unsigned long lastStatusCheck_ = 0;
  unsigned long lastAttempt_ = 0;
  bool attempted_ = false;
};
