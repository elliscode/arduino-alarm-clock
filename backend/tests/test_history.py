import contextlib
import io
import json
import unittest
from datetime import datetime, timezone
from unittest import mock

import fakes
from fakes import call, login

# 07:00 in America/New_York (the default time zone) on 2026-12-10.
ALARM_AT = int(datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc).timestamp())


class HistoryTest(unittest.TestCase):
    def setUp(self):
        fakes.install()
        self.cookie, self.csrf = login()
        _, rule, _ = self.post("/rules/save", {"name": "Daily", "days": list(range(7)), "time": "07:00"})
        self.alarm_id = f'{rule["rule"]["id"]}@2026-12-10'

    def post(self, path, body=None, at=None):
        with mock.patch("time.time", return_value=at or ALARM_AT):
            return call(path, {"csrf": self.csrf, **(body or {})}, cookie=self.cookie)

    def sync(self, offset, ringing=None):
        body = {"device_key": "test-device-key", "firmware": "2.0.0", "ringing": ringing}
        with mock.patch("time.time", return_value=ALARM_AT + offset):
            return call("/device/sync", body, origin=None)

    def history(self):
        _, body, _ = self.post("/alarms/history")
        return {a["id"]: a for a in body["alarms"]}

    def ring(self, start=15):
        self.sync(-60)
        self.sync(5)
        self.sync(start, ringing=self.alarm_id)

    def test_due_then_ringing_then_stopped_on_clock(self):
        self.sync(-60)
        self.assertEqual(self.history(), {})
        self.sync(5)
        entry = self.history()[self.alarm_id]
        self.assertEqual((entry["status"], entry["at"], entry["time"]), ("due", ALARM_AT, "07:00"))
        self.assertEqual(entry["song_name"], "Animal Crossing riff")
        self.assertFalse(entry["clock_offline"])
        self.sync(15, ringing=self.alarm_id)
        self.assertEqual(self.history()[self.alarm_id]["status"], "ringing")
        self.sync(25, ringing=self.alarm_id)
        self.sync(40)
        entry = self.history()[self.alarm_id]
        self.assertEqual(entry["status"], "stopped_clock")
        self.assertEqual(
            (entry["rang_at"], entry["ended_at"], entry["rang_seconds"]), (ALARM_AT + 15, ALARM_AT + 40, 25)
        )

    def test_rang_out(self):
        self.ring()
        self.sync(20 * 60 + 5)
        self.assertEqual(self.history()[self.alarm_id]["status"], "rang_out")

    def test_stopped_from_site(self):
        self.ring()
        self.post("/device/command", {"command": "stop"}, at=ALARM_AT + 20)
        self.sync(30)
        entry = self.history()[self.alarm_id]
        self.assertEqual(entry["status"], "stopped_site")
        self.assertNotIn("end_request", entry)

    def test_snoozed(self):
        self.ring()
        self.post("/snooze", {"minutes": 5}, at=ALARM_AT + 20)
        self.sync(30)
        self.assertEqual(self.history()[self.alarm_id]["status"], "snoozed")
        # The snooze itself is logged when it comes due.
        self.sync(5 * 60 + 25)
        snoozes = [a for a in self.history().values() if a["source"] == "snooze"]
        self.assertEqual([s["status"] for s in snoozes], ["due"])

    def test_due_while_clock_offline(self):
        self.sync(-2 * 3600)
        _, body, _ = self.sync(3600)
        entry = self.history()[self.alarm_id]
        self.assertTrue(entry["clock_offline"])
        self.assertEqual(entry["status"], "due")
        # The long lookback is only for history: the board still gets just upcoming alarms.
        self.assertTrue(all(a["at"] >= ALARM_AT + 3600 - 120 for a in body["alarms"]))

    def test_first_ever_sync_records_nothing_old(self):
        self.sync(3600)
        self.assertEqual(self.history(), {})

    def test_unknown_ringing_id_still_recorded(self):
        self.sync(-60)
        self.sync(10, ringing="z_gone")
        self.sync(20)
        entry = self.history()["z_gone"]
        self.assertEqual((entry["status"], entry["source"]), ("stopped_clock", "snooze"))

    def test_keeps_only_last_100(self):
        from alarmclock import history

        alarms = [{"id": f"r_t@{i}", "at": 1_000_000 + i, "song_id": ""} for i in range(105)]
        history.record_due(alarms, {}, clock_offline=False, now=2_000_000)
        ids = [a["id"] for a in history.list_history()]
        self.assertEqual(len(ids), 100)
        self.assertEqual(ids[0], "r_t@104")
        self.assertNotIn("r_t@4", ids)

    def test_cloudwatch_lines(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.ring()
            self.sync(40)
        events = [json.loads(line) for line in out.getvalue().splitlines() if line.startswith('{"')]
        alarm_events = [e for e in events if e.get("log_type") == "alarm"]
        self.assertEqual([e["event"] for e in alarm_events], ["alarm_due", "alarm_ringing", "alarm_ended"])
        self.assertEqual(alarm_events[-1]["status"], "stopped_clock")
        self.assertEqual(alarm_events[-1]["id"], self.alarm_id)

    def test_history_needs_login(self):
        self.assertEqual(call("/alarms/history", {})[0], 403)


if __name__ == "__main__":
    unittest.main()
