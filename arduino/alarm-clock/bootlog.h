#pragma once
#include <Arduino.h>
#include <ArduinoJson.h>
#include "config.h"

// A record of the last BOOT_LOG_SIZE boots, kept in the R4's emulated EEPROM
// (data flash), so it survives resets and power loss and can be uploaded once
// a check-in works again. That matters because the failure it's for is the
// check-in itself: a boot that never got online is only seen from the next one.
//
// Flash wears out, so it's written only at milestones (a handful per boot),
// just before a deliberate reboot, and when an alarm rings. Never per loop.

enum ResetReason : uint8_t {
  RESET_UNKNOWN = 0,   // reset button, power, or a crash: anything not ours
  RESET_NO_TIME = 1,   // boot watchdog: no time BOOT_TIME_TIMEOUT_MS after boot
  RESET_STALE_SYNC = 2,  // running, but no check-in for too long and module looks wedged
};

enum Milestone : uint8_t { MS_MODEM, MS_WIFI, MS_NTP, MS_SYNC, MS_TIME, MS_COUNT };

struct BootRecord {
  uint32_t bootCount;  // 0 = empty slot
  uint8_t resetReason;  // why this boot happened (ResetReason)
  uint8_t pad;
  uint16_t ntpFails;
  uint16_t syncFails;
  int16_t lastSyncError;  // HttpClient error (<0) or HTTP status; 0 = none
  uint32_t ms[MS_COUNT];  // millis() at each Milestone, 0 = never reached
};

class BootLog {
 public:
  // Reads (or formats) the log and starts a record for this boot.
  void begin();
  // Record that this boot first reached `which` at millis() `at` (if it hasn't
  // already); saves. Pass the time it actually happened, which may be earlier
  // than now: a blocking call can delay when the loop gets to record it.
  void milestone(Milestone which, unsigned long at);
  // Failure counts for this boot. RAM only, saved with the next write.
  void setCounts(uint16_t ntpFails, uint16_t syncFails, int16_t lastSyncError);
  // Save this boot's record and the reason, right before NVIC_SystemReset().
  void prepareReset(ResetReason reason);

  uint32_t bootCount() const { return header_.bootCount; }
  // Epoch of the last alarm that rang (0 = unknown), so a reboot neither
  // rings it again nor skips one that came due while the board was down.
  uint32_t lastFiredAt() const { return header_.lastFiredAt; }
  void setLastFiredAt(uint32_t epoch);

  // Appends the stored records, oldest first, as JSON objects.
  void toJson(JsonArray out) const;
  // This boot reached its server check-in milestone (its record is worth sending).
  bool currentHasSync() const { return current_.ms[MS_SYNC] != 0; }

 private:
  struct Header {
    uint32_t magic;
    uint16_t version;
    uint8_t next;           // slot the next boot writes
    uint8_t pendingReason;  // set just before our own reboots
    uint32_t bootCount;
    uint32_t lastFiredAt;
  };
  void saveHeader();
  void saveCurrent();
  int slotAddress(uint8_t slot) const;
  Header header_;
  BootRecord current_;
  uint8_t slot_ = 0;
};
