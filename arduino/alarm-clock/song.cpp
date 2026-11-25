#include "song.h"

#include <stdlib.h>
#include <string.h>

#include "pitches.h"

bool parseSong(const char* id, const char* notes, Song& song) {
  copyString(song.id, id ? id : "", sizeof(song.id));
  song.count = 0;
  if (!notes) return false;
  const char* p = notes;
  while (*p && song.count < MAX_NOTES) {
    char* end;
    long freq = strtol(p, &end, 10);
    if (end == p || *end != ',') return song.count = 0, false;
    p = end + 1;
    long ms = strtol(p, &end, 10);
    if (end == p || ms < 0 || ms > 60000) return song.count = 0, false;
    song.freq[song.count] = (int16_t)freq;
    song.ms[song.count] = (uint16_t)ms;
    song.count++;
    p = end;
    if (*p == ',') p++;
  }
  return song.count > 0;
}

void loadFallbackSong(Song& song) {
  // 65ms units of 4/8/12, as in the old songs.h
  static const int16_t f[] = {NOTE_G4, NOTE_E5, NOTE_G4, NOTE_F4, NOTE_D5, NOTE_B4,
                              NOTE_C5, NOTE_REST, NOTE_RANDOM, NOTE_REST, NOTE_C4, NOTE_REST};
  static const uint16_t units[] = {4, 8, 4, 4, 8, 4, 4, 4, 4, 4, 4, 12};
  copyString(song.id, "fallback", sizeof(song.id));
  song.count = sizeof(f) / sizeof(f[0]);
  for (uint16_t i = 0; i < song.count; i++) {
    song.freq[i] = f[i];
    song.ms[i] = units[i] * 65;
  }
}
