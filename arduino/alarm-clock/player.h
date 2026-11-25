#pragma once
#include <Arduino.h>
#include "song.h"

// Plays a song without blocking: tick() starts the next note when the current
// one's slot is over. Call it every loop.
class Player {
 public:
  void begin();
  // Copies the song (so a schedule sync mid-ring can't change it underneath).
  // maxMs = 0 plays it once; otherwise it loops until maxMs has passed.
  void start(const Song& song, unsigned long maxMs, const char* alarmId);
  void stop();
  void tick();
  bool isPlaying() const { return playing_; }
  // The alarm id being played ("" for a test play from the site).
  const char* alarmId() const { return alarmId_; }
  // True for one loop() iteration each time the song finishes a pass and is
  // about to start over: the moment where a slow network call won't be heard.
  bool atLoopBoundary() const { return playing_ && atLoopBoundary_; }

 private:
  void playNote();
  Song song_;
  char alarmId_[ID_LEN] = "";
  bool playing_ = false;
  bool once_ = false;
  bool atLoopBoundary_ = false;
  uint16_t index_ = 0;
  unsigned long startedAt_ = 0;
  unsigned long maxMs_ = 0;
  unsigned long noteStartedAt_ = 0;
};
