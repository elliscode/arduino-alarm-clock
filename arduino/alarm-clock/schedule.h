#pragma once
#include <Arduino.h>
#include "config.h"
#include "song.h"

struct Alarm {
  char id[ID_LEN];
  uint32_t at;        // UTC epoch seconds
  int8_t song;        // index into songs, -1 = built-in fallback
  uint32_t maxRingS;
};

enum CommandType { CMD_NONE, CMD_STOP, CMD_PLAY };

struct SyncResult {
  bool ok = false;
  uint32_t serverNow = 0;
  int32_t utcOffset = 0;
  CommandType command = CMD_NONE;
  int8_t commandSong = -1;
};

// The board's copy of the next ~36h of alarms, plus the songs they use. Held
// in RAM only: a failed sync keeps the last good copy.
class Schedule {
 public:
  void begin();
  // POSTs to /device/sync. ringingId = alarm currently playing, or "".
  SyncResult sync(const char* ringingId);
  // Earliest alarm that's due: at <= now, at > lastFiredAt, and still inside
  // its ring window (so one noticed late still rings for what's left).
  const Alarm* due(uint32_t nowUtc, uint32_t lastFiredAt) const;
  // The alarm with this id in the current copy, or nullptr.
  const Alarm* find(const char* id) const;
  const Song& songFor(int8_t index) const;
  unsigned long pollMs() const { return pollMs_; }
  bool hasData() const { return hasData_; }

 private:
  int8_t findSong(const char* id) const;
  Alarm alarms_[MAX_ALARMS];
  uint8_t alarmCount_ = 0;
  Song songs_[MAX_SONGS];
  uint8_t songCount_ = 0;
  Song fallback_;
  unsigned long pollMs_ = DEFAULT_POLL_MS;
  bool hasData_ = false;
};
