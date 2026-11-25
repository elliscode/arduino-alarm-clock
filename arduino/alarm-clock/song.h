#pragma once
#include <Arduino.h>
#include "config.h"

// strlcpy() isn't declared by the UNO R4's C library: copy at most size-1
// chars and always null-terminate.
inline void copyString(char* dest, const char* src, size_t size) {
  if (size == 0) return;
  size_t i = 0;
  if (src) {
    for (; i < size - 1 && src[i]; i++) dest[i] = src[i];
  }
  dest[i] = '\0';
}

// freq 0 = rest, freq -1 = a random pitch each time it's played.
#define NOTE_REST 0
#define NOTE_RANDOM -1

struct Song {
  char id[ID_LEN];
  int16_t freq[MAX_NOTES];
  uint16_t ms[MAX_NOTES];
  uint16_t count;
};

// Parses the server's "freq,ms,freq,ms,..." string into song. Returns false
// (and leaves count 0) if it's malformed or empty.
bool parseSong(const char* id, const char* notes, Song& song);

// Built into flash: plays if there's no song from the server at all.
// The original songs.h tune.
void loadFallbackSong(Song& song);
