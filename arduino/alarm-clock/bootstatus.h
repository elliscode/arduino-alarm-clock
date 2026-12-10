#pragma once
#include <Arduino.h>

// How far one step of getting online has got, for the dots under the boot
// logo (see Display::showBoot).
enum Stage : uint8_t {
  STAGE_IDLE,      // not started: dot off
  STAGE_TRYING,    // first attempt pending: slow blink
  STAGE_RETRYING,  // last attempt failed: fast blink
  STAGE_DONE,      // worked: solid
};

struct BootStatus {
  Stage modem;  // Wi-Fi module answering
  Stage wifi;   // joined the network
  Stage ntp;    // time from NTP
  Stage sync;   // checked in with the server (the other time source)
  uint8_t rebootQuarters;  // 0-4 quarters of BOOT_TIME_TIMEOUT_MS gone
};
