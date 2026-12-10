#include "display.h"

#include "glyphs.h"

static const int ROWS = 8;
static const int COLS = 12;
static const uint32_t OFFLINE_PIXEL[3] = {0, 0, 0x1};  // row 7, col 11

static void setPixel(uint32_t frame[3], int row, int col) {
  int i = row * COLS + col;
  frame[i / 32] |= 1UL << (31 - (i % 32));
}

// Square outline centered on the matrix, `ring` 0 (2x2) .. 3 (8x8). Symmetric,
// so it looks right however the board is mounted.
static void drawSquare(uint32_t frame[3], int ring) {
  int top = 3 - ring, bottom = 4 + ring;
  int left = 5 - ring, right = 6 + ring;
  for (int c = left; c <= right; c++) {
    setPixel(frame, top, c);
    setPixel(frame, bottom, c);
  }
  for (int r = top; r <= bottom; r++) {
    setPixel(frame, r, left);
    setPixel(frame, r, right);
  }
}

void Display::begin() {
  matrix_.begin();
  for (int f = 0; f < 4; f++) {
    ringFrames_[f][0] = ringFrames_[f][1] = ringFrames_[f][2] = 0;
    drawSquare(ringFrames_[f], f);
  }
}

// Row 7 under the logo, while booting:
//   col 0 module answering, col 2 Wi-Fi joined, col 4 NTP time, col 6 server
//   check-in: off = not started, slow blink = trying, fast blink = last try
//   failed, solid = done. The check-in is tried first; NTP starts after it as
//   a backup, so NTP is often still off or blinking when the time is set.
//   cols 8-11: countdown to the automatic reboot, one dot per quarter.
// WiFi.begin() and the network calls block for seconds, which freezes the
// blinking: a dot stuck mid-blink means the board is inside one of those.
static bool stageLit(Stage stage) {
  switch (stage) {
    case STAGE_TRYING: return (millis() / 500) % 2 == 0;    // ~1 Hz
    case STAGE_RETRYING: return (millis() / 125) % 2 == 0;  // ~4 Hz
    case STAGE_DONE: return true;
    default: return false;
  }
}

void Display::showBoot(const BootStatus& status) {
  uint32_t frame[3] = {boot_screen[0], boot_screen[1], boot_screen[2]};
  const Stage stages[4] = {status.modem, status.wifi, status.ntp, status.sync};
  for (int i = 0; i < 4; i++) {
    if (stageLit(stages[i])) setPixel(frame, 7, i * 2);
  }
  for (int i = 0; i < status.rebootQuarters && i < 4; i++) setPixel(frame, 7, 8 + i);
  load(frame);
}

void Display::showTime(uint32_t localEpoch, bool offline) {
  uint32_t secondsToday = localEpoch % 86400UL;
  int hour = secondsToday / 3600;
  int minute = (secondsToday % 3600) / 60;
  bool colonOn = (secondsToday % 2) == 0;

  // 12 hour clock, no leading zero
  int hr = hour % 12;
  if (hr == 0) hr = 12;

  uint32_t frame[3];
  for (int i = 0; i < 3; i++) {
    frame[i] = hour_ones[hr % 10][i] | minute_tens[minute / 10][i] | minute_ones[minute % 10][i];
    if (hr >= 10) frame[i] |= hour_tens[i];
    if (colonOn) frame[i] |= colon[i];
    if (offline) frame[i] |= OFFLINE_PIXEL[i];
  }
  load(frame);
}

void Display::showRinging() {
  load(ringFrames_[(millis() / 250) % 4]);
}

// Only push to the matrix when the picture actually changes.
void Display::load(const uint32_t frame[3]) {
  if (frame[0] == current_[0] && frame[1] == current_[1] && frame[2] == current_[2]) return;
  for (int i = 0; i < 3; i++) current_[i] = frame[i];
  matrix_.loadFrame(current_);
}
