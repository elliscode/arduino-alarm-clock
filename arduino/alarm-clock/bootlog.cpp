#include "bootlog.h"

#include <EEPROM.h>
#include <string.h>

#include "log.h"

static const uint32_t MAGIC = 0x424F4F54;  // "BOOT"
// Bump when Header or BootRecord changes: an old layout is then wiped.
static const uint16_t VERSION = 1;
static const int HEADER_ADDRESS = 0;

static const char* reasonName(uint8_t reason) {
  switch (reason) {
    case RESET_NO_TIME: return "no_time";
    case RESET_STALE_SYNC: return "stale_sync";
    default: return "unknown";
  }
}

int BootLog::slotAddress(uint8_t slot) const {
  return HEADER_ADDRESS + sizeof(Header) + slot * sizeof(BootRecord);
}

void BootLog::begin() {
  EEPROM.get(HEADER_ADDRESS, header_);
  if (header_.magic != MAGIC || header_.version != VERSION || header_.next >= BOOT_LOG_SIZE) {
    LOGLN("Boot log blank or old layout, formatting");
    memset(&header_, 0, sizeof(header_));
    header_.magic = MAGIC;
    header_.version = VERSION;
    BootRecord empty;
    memset(&empty, 0, sizeof(empty));
    for (uint8_t i = 0; i < BOOT_LOG_SIZE; i++) EEPROM.put(slotAddress(i), empty);
  }

  memset(&current_, 0, sizeof(current_));
  current_.bootCount = ++header_.bootCount;
  current_.resetReason = header_.pendingReason;
  slot_ = header_.next;
  header_.next = (header_.next + 1) % BOOT_LOG_SIZE;
  header_.pendingReason = RESET_UNKNOWN;  // anything but our own reboot is "unknown"
  saveHeader();
  saveCurrent();
  LOG("Boot #");
  LOG(header_.bootCount);
  LOG(", reason ");
  LOGLN(reasonName(current_.resetReason));
}

void BootLog::milestone(Milestone which, unsigned long at) {
  if (current_.ms[which]) return;
  current_.ms[which] = max(at, 1UL);  // 0 means "never"
  saveCurrent();
}

void BootLog::setCounts(uint16_t ntpFails, uint16_t syncFails, int16_t lastSyncError) {
  current_.ntpFails = ntpFails;
  current_.syncFails = syncFails;
  current_.lastSyncError = lastSyncError;
}

void BootLog::prepareReset(ResetReason reason) {
  saveCurrent();
  header_.pendingReason = reason;
  saveHeader();
}

void BootLog::setLastFiredAt(uint32_t epoch) {
  header_.lastFiredAt = epoch;
  saveHeader();
}

void BootLog::toJson(JsonArray out) const {
  for (uint8_t i = 0; i < BOOT_LOG_SIZE; i++) {
    uint8_t slot = (header_.next + i) % BOOT_LOG_SIZE;  // oldest first
    BootRecord r;
    if (slot == slot_) {
      r = current_;  // RAM copy is newer than what's saved
    } else {
      EEPROM.get(slotAddress(slot), r);
    }
    if (!r.bootCount) continue;
    JsonObject o = out.add<JsonObject>();
    o["boot"] = r.bootCount;
    o["reason"] = reasonName(r.resetReason);
    o["modem_ms"] = r.ms[MS_MODEM];
    o["wifi_ms"] = r.ms[MS_WIFI];
    o["ntp_ms"] = r.ms[MS_NTP];
    o["sync_ms"] = r.ms[MS_SYNC];
    o["time_ms"] = r.ms[MS_TIME];
    o["ntp_fails"] = r.ntpFails;
    o["sync_fails"] = r.syncFails;
    o["sync_error"] = r.lastSyncError;
  }
}

void BootLog::saveHeader() { EEPROM.put(HEADER_ADDRESS, header_); }

void BootLog::saveCurrent() { EEPROM.put(slotAddress(slot_), current_); }
