#pragma once
#include <Arduino.h>
#include "bootstatus.h"

// Keeps Wi-Fi up. WiFi.begin() on the UNO R4 blocks for a few seconds, so
// tick() only (re)connects when the caller says blocking is OK (i.e. not while
// an alarm is playing).
class Net {
 public:
  void begin();
  void tick(bool allowBlocking);
  bool connected() const { return connected_; }
  // Drop Wi-Fi and rejoin on the next tick that may block.
  void reconnect();
  // Soft-reset the Wi-Fi module (before rebooting the board).
  void resetModule();

  bool modemOk() const { return modemOk_; }
  // millis() when the module first answered / Wi-Fi first joined; 0 = not yet.
  unsigned long modemOkAt() const { return modemOkAt_; }
  unsigned long firstConnectedAt() const { return firstConnectedAt_; }
  Stage modemStage() const { return modemOk_ ? STAGE_DONE : modemProbed_ ? STAGE_RETRYING : STAGE_TRYING; }
  Stage wifiStage() const;

 private:
  bool probeModem();
  bool connected_ = false;
  bool modemOk_ = false;
  bool modemProbed_ = false;
  unsigned long modemOkAt_ = 0;
  unsigned long firstConnectedAt_ = 0;
  void noteConnected();
  unsigned long lastStatusCheck_ = 0;
  unsigned long lastAttempt_ = 0;
  bool attempted_ = false;
};
