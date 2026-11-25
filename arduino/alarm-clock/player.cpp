#include "player.h"

#include <string.h>

#include "config.h"
#include "log.h"
#include "pitches.h"

// What NOTE_RANDOM picks from (the old RANDOM_ARRAY).
static const int16_t RANDOM_PITCHES[] = {NOTE_C4,  NOTE_CS4, NOTE_D4, NOTE_DS4, NOTE_E4,  NOTE_F4, NOTE_FS4, NOTE_G4,
                                         NOTE_GS4, NOTE_A4,  NOTE_AS4, NOTE_B4, NOTE_C5,  NOTE_CS5, NOTE_D5, NOTE_DS5,
                                         NOTE_E5,  NOTE_F5,  NOTE_FS5, NOTE_G5, NOTE_GS5, NOTE_A5,  NOTE_AS5, NOTE_B5};
static const int RANDOM_PITCH_COUNT = sizeof(RANDOM_PITCHES) / sizeof(RANDOM_PITCHES[0]);

void Player::begin() {
  pinMode(SPEAKER_PIN, OUTPUT);
  randomSeed(analogRead(A0) ^ micros());
}

void Player::start(const Song& song, unsigned long maxMs, const char* alarmId) {
  if (song.count == 0) return;
  memcpy(&song_, &song, sizeof(Song));
  copyString(alarmId_, alarmId ? alarmId : "", sizeof(alarmId_));
  once_ = maxMs == 0;
  maxMs_ = maxMs;
  index_ = 0;
  atLoopBoundary_ = false;
  startedAt_ = millis();
  playing_ = true;
  LOG("Playing ");
  LOG(song_.id);
  LOG(" for alarm ");
  LOGLN(alarmId_);
  playNote();
}

void Player::stop() {
  if (!playing_) return;
  noTone(SPEAKER_PIN);
  playing_ = false;
  alarmId_[0] = '\0';
  LOGLN("Stopped");
}

void Player::tick() {
  if (!playing_) return;
  unsigned long now = millis();
  if (!once_ && now - startedAt_ >= maxMs_) {
    stop();
    return;
  }
  if (atLoopBoundary_) {
    // The main loop had its chance to do slow work (a check-in); start the
    // next pass now, with fresh timing so nothing gets rushed.
    atLoopBoundary_ = false;
    index_ = 0;
    playNote();
    return;
  }
  if (now - noteStartedAt_ < song_.ms[index_]) return;
  index_++;
  if (index_ >= song_.count) {
    if (once_) {
      stop();
      return;
    }
    // Pause here for one loop() iteration instead of wrapping straight
    // around, so a blocking network call lands between passes of the song
    // rather than in the middle of a phrase.
    atLoopBoundary_ = true;
    return;
  }
  playNote();
}

void Player::playNote() {
  noteStartedAt_ = millis();
  int freq = song_.freq[index_];
  if (freq == NOTE_RANDOM) freq = RANDOM_PITCHES[random(RANDOM_PITCH_COUNT)];
  if (freq > 0) {
    // tone()'s duration argument stops the note on its own, so a blocking
    // network call mid-note can't leave it droning.
    tone(SPEAKER_PIN, freq, (unsigned long)song_.ms[index_] * NOTE_HOLD_PERCENT / 100);
  } else {
    noTone(SPEAKER_PIN);
  }
}
