import time
import unittest
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import fakes
from fakes import call, login


class AuthTest(unittest.TestCase):
    def setUp(self):
        fakes.install()

    def test_unknown_phone_rejected(self):
        status, _, _ = call("/otp", {"phone": "5555550199"})
        self.assertEqual(status, 401)

    def test_bad_origin_rejected(self):
        status, _, _ = call("/test", origin="https://evil.example.com")
        self.assertEqual(status, 403)

    def test_login_and_logged_in_check(self):
        cookie, csrf = login()
        status, _, _ = call("/logged-in-check", {"csrf": csrf}, cookie=cookie)
        self.assertEqual(status, 200)

    def test_wrong_csrf_kills_session(self):
        cookie, csrf = login()
        self.assertEqual(call("/logged-in-check", {"csrf": "nope"}, cookie=cookie)[0], 403)
        self.assertEqual(call("/logged-in-check", {"csrf": csrf}, cookie=cookie)[0], 403)

    def test_logout(self):
        cookie, csrf = login()
        self.assertEqual(call("/logout", {"csrf": csrf}, cookie=cookie)[0], 200)
        self.assertEqual(call("/logged-in-check", {"csrf": csrf}, cookie=cookie)[0], 403)

    def test_refresh_reissues_same_cookie(self):
        cookie, csrf = login()
        status, _, headers = call("/refresh", {"csrf": csrf}, cookie=cookie)
        self.assertEqual(status, 200)
        self.assertEqual(headers["Set-Cookie"].split(";")[0], cookie)
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        self.assertEqual(call("/refresh", {"csrf": csrf})[0], 403)

    def test_wrong_otp_then_lockout(self):
        call("/otp", {"phone": "5555550100"})
        self.assertEqual(call("/login", {"phone": "5555550100", "otp": "000000x"})[0], 403)
        status, body, _ = call("/login", {"phone": "5555550100", "otp": "000000x"})
        self.assertIn("wait", body["message"])


class ScheduleRoutesTest(unittest.TestCase):
    def setUp(self):
        fakes.install()
        self.cookie, self.csrf = login()

    def post(self, path, body=None):
        return call(path, {"csrf": self.csrf, **(body or {})}, cookie=self.cookie)

    def test_rule_validation(self):
        self.assertEqual(self.post("/rules/save", {"days": [], "time": "05:45"})[0], 400)
        self.assertEqual(self.post("/rules/save", {"days": [0], "time": "25:00"})[0], 400)
        self.assertEqual(self.post("/rules/save", {"days": [0], "time": "05:45", "song_id": "nope"})[0], 400)

    def test_song_crud_and_seed(self):
        status, body, _ = self.post("/songs/list")
        self.assertEqual([s["id"] for s in body["songs"]], ["s_animalcrossing"])
        status, body, _ = self.post("/songs/save", {"name": "Beep", "rtttl": "beep:d=4,o=5,b=120:c,p,c"})
        self.assertEqual(status, 200)
        self.assertEqual(self.post("/songs/save", {"name": "Bad", "rtttl": "nope"})[0], 400)
        # any song can go, as long as one is left
        self.assertEqual(self.post("/songs/delete", {"id": "s_animalcrossing"})[0], 200)
        self.assertEqual(self.post("/songs/delete", {"id": body["song"]["id"]})[0], 400)

    def test_song_save_url_decodes(self):
        status, body, _ = self.post("/songs/save", {"name": "Sharp%20One", "rtttl": "s:d=4,o=5,b=120:c%23,d%23"})
        self.assertEqual(status, 200)
        self.assertEqual(body["song"]["name"], "Sharp One")
        self.assertEqual(body["song"]["rtttl"], "s:d=4,o=5,b=120:c#,d#")
        self.assertEqual(self.post("/songs/compile", {"rtttl": "s:d=4,o=5,b=120:c%23"})[0], 200)

    def test_override_listing_by_range(self):
        self.post("/overrides/save", {"date": "2026-12-01", "mode": "skip"})
        self.post("/overrides/save", {"date": "2026-12-20", "mode": "add", "alarms": [{"time": "09:00"}]})
        _, body, _ = self.post("/overrides/list", {"from": "2026-12-01", "to": "2026-12-10"})
        self.assertEqual([o["date"] for o in body["overrides"]], ["2026-12-01"])

    def test_override_needs_alarms_unless_skip(self):
        self.assertEqual(self.post("/overrides/save", {"date": "2026-12-01", "mode": "add", "alarms": []})[0], 400)

    def test_preview(self):
        self.post("/rules/save", {"name": "Work", "days": [0, 1, 2, 3, 4], "time": "05:45"})
        self.post("/overrides/save", {"date": "2026-12-02", "mode": "skip"})
        _, body, _ = self.post("/preview", {"from": "2026-11-30", "to": "2026-12-02"})
        self.assertEqual(
            {d: [a["time"] for a in v] for d, v in body["days"].items()},
            {"2026-11-30": ["05:45"], "2026-12-01": ["05:45"], "2026-12-02": []},
        )
        self.assertIn("2026-12-02", body["overrides"])


class DeviceSyncTest(unittest.TestCase):
    def setUp(self):
        fakes.install()
        self.cookie, self.csrf = login()

    def post(self, path, body=None):
        return call(path, {"csrf": self.csrf, **(body or {})}, cookie=self.cookie)

    def sync(self, **extra):
        # The board sends no Origin header.
        return call("/device/sync", {"device_key": "test-device-key", "firmware": "2.0.0", **extra}, origin=None)

    def test_play_seed_song_on_fresh_table(self):
        status, _, _ = self.post("/device/command", {"command": "play", "song_id": "s_animalcrossing"})
        self.assertEqual(status, 200)

    def test_note_length_reaches_device(self):
        _, song, _ = self.post("/songs/save", {"name": "Short", "rtttl": "s:d=4,o=5,b=60:a4", "note_length": 50})
        self.assertEqual(song["song"]["note_length"], 50)
        self.post("/device/command", {"command": "play", "song_id": song["song"]["id"]})
        _, body, _ = self.sync()
        self.assertEqual(body["songs"][song["song"]["id"]], "440,500,0,500")

    def test_random_rule_sends_a_real_song(self):
        _, song, _ = self.post("/songs/save", {"name": "Beep", "rtttl": "beep:d=4,o=5,b=120:c"})
        status, rule, _ = self.post("/rules/save", {"days": list(range(7)), "time": "07:00", "song_id": "random"})
        self.assertEqual(status, 200)
        self.assertEqual(rule["rule"]["song_id"], "random")
        _, body, _ = self.sync()
        alarm = body["alarms"][0]
        self.assertIn(alarm["song"], ("s_animalcrossing", song["song"]["id"]))
        self.assertIn(alarm["song"], body["songs"])

    def test_no_default_song_setting(self):
        _, body, _ = self.post("/settings/get")
        self.assertNotIn("default_song_id", body["settings"])
        _, body, _ = self.sync()
        self.assertNotIn("default_song", body)

    def test_boot_screen_seconds_setting(self):
        _, body, _ = self.post("/settings/get")
        self.assertEqual(body["settings"]["boot_screen_seconds"], 3)
        self.assertEqual(self.sync()[1]["boot_hold"], 3)
        for bad in (0, 61, "soon"):
            self.assertEqual(self.post("/settings/save", {"settings": {"boot_screen_seconds": bad}})[0], 400)
        status, body, _ = self.post("/settings/save", {"settings": {"boot_screen_seconds": 10}})
        self.assertEqual(status, 200)
        self.assertEqual(body["settings"]["boot_screen_seconds"], 10)
        self.assertEqual(self.sync()[1]["boot_hold"], 10)

    def test_bad_key(self):
        self.assertEqual(call("/device/sync", {"device_key": "wrong"}, origin=None)[0], 403)

    def test_daily_rule_shows_up(self):
        self.post("/rules/save", {"name": "Daily", "days": list(range(7)), "time": "07:00"})
        status, body, _ = self.sync()
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(body["alarms"]), 1)
        alarm = body["alarms"][0]
        self.assertEqual(alarm["song"], "s_animalcrossing")
        self.assertEqual(alarm["max_ring"], 20 * 60)
        self.assertTrue(body["songs"]["s_animalcrossing"].startswith("392,261,"))
        self.assertIn(body["utc_offset"], (-4 * 3600, -5 * 3600))

    def test_commands_delivered_once(self):
        _, song, _ = self.post("/songs/save", {"name": "Beep", "rtttl": "beep:d=4,o=5,b=120:c"})
        self.post("/device/command", {"command": "play", "song_id": song["song"]["id"]})
        _, body, _ = self.sync()
        self.assertEqual(body["command"], {"type": "play", "song": song["song"]["id"]})
        self.assertIn(song["song"]["id"], body["songs"])
        _, body, _ = self.sync()
        self.assertIsNone(body["command"])

    def test_status_reports_ringing(self):
        self.sync(ringing="r_x@2026-11-24")
        _, body, _ = self.post("/status")
        self.assertTrue(body["online"])
        self.assertEqual(body["device"]["ringing"], "r_x@2026-11-24")

    def test_status_drops_ringing_once_clock_goes_quiet(self):
        # Board said it was ringing, then crashed/rebooted and never checked in again.
        self.sync(ringing="r_x@2026-11-24")
        later = time.time() + 120
        with patch("time.time", return_value=later):
            _, body, _ = self.post("/status")
        self.assertIsNone(body["device"]["ringing"])
        self.assertEqual(body["device"]["last_reported_ringing"], "r_x@2026-11-24")


class SnoozeTest(unittest.TestCase):
    def setUp(self):
        fakes.install()
        self.cookie, self.csrf = login()

    def post(self, path, body=None):
        return call(path, {"csrf": self.csrf, **(body or {})}, cookie=self.cookie)

    def sync(self, **extra):
        return call("/device/sync", {"device_key": "test-device-key", "firmware": "2.0.0", **extra}, origin=None)

    def snoozes(self, body):
        return [a for a in body["alarms"] if a["id"].startswith("z_")]

    def test_bad_minutes(self):
        self.assertEqual(self.post("/snooze", {"minutes": 7})[0], 400)
        self.assertEqual(self.post("/snooze", {"minutes": "5"})[0], 400)

    def test_snooze_while_idle_adds_alarm_without_stop(self):
        now = int(time.time())
        status, body, _ = self.post("/snooze", {"minutes": 10})
        self.assertEqual(status, 200)
        self.assertFalse(body["stopped"])
        self.assertAlmostEqual(body["at"], now + 600, delta=5)
        _, synced, _ = self.sync()
        self.assertIsNone(synced["command"])
        [alarm] = self.snoozes(synced)
        self.assertEqual(alarm["at"], body["at"])
        self.assertEqual(alarm["song"], "s_animalcrossing")

    def test_snooze_while_ringing_stops_it(self):
        self.sync(ringing="r_x@2026-11-24")
        _, body, _ = self.post("/snooze", {"minutes": 5})
        self.assertTrue(body["stopped"])
        _, synced, _ = self.sync()
        self.assertEqual(synced["command"], {"type": "stop"})
        self.assertEqual(len(self.snoozes(synced)), 1)

    def test_snooze_keeps_ringing_alarms_song(self):
        _, song, _ = self.post("/songs/save", {"name": "Beep", "rtttl": "beep:d=4,o=5,b=120:c"})
        song_id = song["song"]["id"]
        # A one-off for "now" in the clock's time zone, so it's what's ringing.
        _, status, _ = self.post("/status")
        local = datetime.fromtimestamp(status["now"], ZoneInfo(status["settings"]["timezone"]))
        _, saved, _ = self.post(
            "/overrides/save",
            {"date": local.date().isoformat(), "mode": "add", "alarms": [{"time": local.strftime("%H:%M"), "song_id": song_id}]},
        )
        ringing_id = f'{saved["override"]["id"]}.0@{local.date().isoformat()}'
        self.sync(ringing=ringing_id)
        self.post("/snooze", {"minutes": 5})
        _, synced, _ = self.sync()
        self.assertEqual(self.snoozes(synced)[0]["song"], song_id)

    def test_snooze_again_replaces_and_cancel_clears(self):
        self.post("/snooze", {"minutes": 5})
        _, second, _ = self.post("/snooze", {"minutes": 30})
        _, synced, _ = self.sync()
        self.assertEqual([a["at"] for a in self.snoozes(synced)], [second["at"]])
        _, status, _ = self.post("/status")
        self.assertEqual(status["snooze"]["at"], second["at"])
        self.assertEqual(status["next_alarm"]["source"], "snooze")
        self.assertNotIn("pending_command", status["device"])
        self.assertEqual(self.post("/snooze/cancel")[0], 200)
        _, synced, _ = self.sync()
        self.assertEqual(self.snoozes(synced), [])
        _, status, _ = self.post("/status")
        self.assertIsNone(status["snooze"])


if __name__ == "__main__":
    unittest.main()


class BootLogTest(unittest.TestCase):
    def setUp(self):
        fakes.install()
        self.cookie, self.csrf = login()

    def sync(self, **extra):
        return call("/device/sync", {"device_key": "test-device-key", "firmware": "2.1.1", **extra}, origin=None)

    def status(self):
        return call("/status", {"csrf": self.csrf}, cookie=self.cookie)[1]["device"]

    def test_boot_log_stored_and_shown(self):
        record = {
            "boot": 7,
            "reason": "no_time",
            "modem_ms": 120,
            "wifi_ms": 4100,
            "ntp_ms": 0,
            "sync_ms": 5200,
            "time_ms": 5200,
            "ntp_fails": 3,
            "sync_fails": 0,
            "sync_error": -3,
        }
        status, _, _ = self.sync(boot_count=7, boot_log=[record])
        self.assertEqual(status, 200)
        device = self.status()
        self.assertEqual(device["boot_count"], 7)
        self.assertEqual(device["boot_log"], [record])
        self.assertIn("boot_log_at", device)

    def test_missing_boot_log_keeps_the_last_one(self):
        self.sync(boot_count=2, boot_log=[{"boot": 2, "reason": "unknown"}])
        self.sync()
        self.assertEqual(self.status()["boot_log"][0]["boot"], 2)

    def test_malformed_boot_log_is_cleaned(self):
        status, _, _ = self.sync(
            boot_count="lots",
            boot_log=[
                "junk",
                {"boot": 0},
                {"boot": 3, "reason": "<script>", "wifi_ms": "soon", "ntp_fails": True, "extra": 1},
            ],
        )
        self.assertEqual(status, 200)
        device = self.status()
        self.assertIsNone(device["boot_count"])
        [entry] = device["boot_log"]
        self.assertEqual(entry["boot"], 3)
        self.assertEqual(entry["reason"], "unknown")
        self.assertEqual(entry["wifi_ms"], 0)
        self.assertEqual(entry["ntp_fails"], 0)
        self.assertNotIn("extra", entry)

    def test_boot_log_not_a_list_is_ignored(self):
        status, _, _ = self.sync(boot_log={"boot": 1})
        self.assertEqual(status, 200)
        self.assertNotIn("boot_log", self.status())
