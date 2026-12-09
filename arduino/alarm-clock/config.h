#pragma once

// ---- Server ---------------------------------------------------------------
// Host of the API Gateway custom domain (see DEPLOYMENT_STEPS.md step 6).
#define API_HOST "api.alarm.elliscode.com"
#define API_PORT 443
// If you call the raw execute-api URL instead of a custom domain, the stage
// goes in front: "/prod/device/sync".
#define API_SYNC_PATH "/device/sync"
#define FIRMWARE_VERSION "2.1.0"

// ---- Hardware -------------------------------------------------------------
#define SPEAKER_PIN 3
// Optional dismiss button: wire a momentary switch between this pin and GND.
#define USE_BUTTON 0  // 1 = wired
#define BUTTON_PIN 2

// ---- Timing (ms) ----------------------------------------------------------
#define NTP_REFRESH_MS (30UL * 60UL * 1000UL)  // the R4's clock drifts, re-sync often
#define NTP_RETRY_MS (30UL * 1000UL)
#define WIFI_RETRY_MS (15UL * 1000UL)
// If Wi-Fi hasn't connected this long after boot (and the clock has never
// had the time), reboot: the Wi-Fi module sometimes wedges after a reset.
#define BOOT_WIFI_TIMEOUT_MS (90UL * 1000UL)
#define DEFAULT_POLL_MS (5UL * 60UL * 1000UL)  // replaced by the server's "poll"
// While ringing, check in (for "stop" from the site) at the end of a pass of
// the song once at least this long has passed...
#define RINGING_POLL_MS (10UL * 1000UL)
// ...or after this long regardless, for songs with very long passes.
#define RINGING_MAX_GAP_MS (60UL * 1000UL)
#define RETRY_MIN_MS (15UL * 1000UL)           // failed sync backoff: 15s, 30s, ... 5min
#define RETRY_MAX_MS (5UL * 60UL * 1000UL)
#define HTTP_TIMEOUT_MS 8000

// Used until the first successful sync tells us the real offset (DST and all).
#define DEFAULT_UTC_OFFSET_S (-5L * 3600L)
// Used only if an alarm somehow arrives without a max_ring.
#define FALLBACK_MAX_RING_S (20UL * 60UL)
// Each played note is held for this fraction of its slot (a little gap between
// notes so repeated pitches don't blur together, as the old 0.95 did).
#define NOTE_HOLD_PERCENT 95

// ---- Capacity -------------------------------------------------------------
// Must match DEVICE_MAX_ALARMS / DEVICE_MAX_SONGS / MAX_NOTES in the backend.
#define MAX_ALARMS 16
#define MAX_SONGS 4
#define MAX_NOTES 200
#define ID_LEN 48

// ---- Debug ----------------------------------------------------------------
// 1 = print to Serial (and wait for the Serial monitor at boot), 0 = silent.
#define DEBUG 0
