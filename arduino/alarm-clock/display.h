#pragma once
#include <Arduino.h>
#include "Arduino_LED_Matrix.h"
#include "bootstatus.h"

class Display {
 public:
  void begin();
  // The logo with a status bar on row 7 (see display.cpp). Call every loop
  // until the clock has the time: the dots blink.
  void showBoot(const BootStatus& status);
  // localEpoch = seconds since 1970 in local time. offline lights a single
  // corner pixel (row 7, col 11 — never used by the digits).
  void showTime(uint32_t localEpoch, bool offline);
  // Expanding-squares animation while an alarm plays.
  void showRinging();

 private:
  void load(const uint32_t frame[3]);
  ArduinoLEDMatrix matrix_;
  uint32_t current_[3] = {0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF};
  uint32_t ringFrames_[4][3];
};
