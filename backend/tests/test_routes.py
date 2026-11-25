import unittest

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
        # can't delete the default
        self.assertEqual(self.post("/songs/delete", {"id": "s_animalcrossing"})[0], 400)
        self.assertEqual(self.post("/songs/delete", {"id": body["song"]["id"]})[0], 200)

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
        self.post("/settings/save", {"settings": {"default_song_id": song["song"]["id"]}})
        _, body, _ = self.sync()
        self.assertEqual(body["songs"][song["song"]["id"]], "440,500,0,500")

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


if __name__ == "__main__":
    unittest.main()
