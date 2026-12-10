# Future: SD card logging

Not built. This is the next step if the EEPROM boot log (`arduino/alarm-clock/bootlog.cpp`, shown under **Settings → Recent boots**) isn't enough to explain a boot hang. The main case is a record that shows **Wi-Fi joined** but every NTP and check-in attempt failing. That points at the Wi-Fi module itself, and to see why we'd need the raw traffic between the board and the module, which is far too much for EEPROM.

## Hardware

- A cheap microSD **SPI breakout with a 5 V regulator and level shifting**. The UNO R4 uses 5 V logic, and bare 3.3 V card sockets can be damaged by it.
- Wiring: CS → D10, MOSI → D11, MISO → D12, SCK → D13 (or use the ICSP header). This doesn't clash with the speaker (D3) or the optional button (D2).
- Alternative: an OpenLog-style serial logger on `Serial1` TX (D1). It needs no SPI or filesystem code in the sketch; the logger writes whatever it receives to its own card.

## Firmware

- Give `log.h` a second backend: with `LOG_SD 1` in `config.h`, `LOG` / `LOGLN` write to the SD card as well as (or instead of) `Serial`. With `LOG_SD 0` the SD code isn't compiled in.
- Turn on the WiFiS3 modem trace (`modem.debug(...)`) and send it to the same file. That captures the AT command exchange with the module: which command failed and what it answered, if anything.

## Write strategy

- Buffer lines in RAM. Flush on milestones (module answering, Wi-Fi joined, NTP OK, check-in OK), on errors, and every N seconds.
- **Never flush while an alarm is playing.** SD writes can stall for tens of milliseconds, the same audible-stall problem as network calls during a song.
- One file per boot, named from the EEPROM boot count (`BOOT0042.TXT`), so a log can be matched to its row in Recent boots. Delete the oldest files past a cap.

## Caveats

- The last lines can be lost or corrupted on power loss. Flush right before every deliberate reboot (`rebootNow()` in `alarm-clock.ino`).
- RAM: the SD library plus a line buffer on top of ArduinoJson, the song arrays and the TLS client. Check the "Global variables use…" line in the build output and leave several KB free.
- Reading the logs means taking the card out of the clock.

## When to build it

Only if the boot log shows a failure it can't explain, most likely "Wi-Fi joined, NTP and check-in both failing, fixed by a reboot". Until then the boot log plus the status dots under the logo should be enough.
