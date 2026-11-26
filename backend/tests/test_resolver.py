import unittest
from datetime import date, datetime
from zoneinfo import ZoneInfo

import fakes  # noqa: F401  (sets env + sys.path)
from alarmclock.resolver import alarms_for_date, resolve_dates, resolve_window, utc_offset_seconds

NY = "America/New_York"
WEEKDAYS = {"id": "r_wk", "name": "Work", "days": [0, 1, 2, 3, 4], "time": "05:45", "song_id": "s_a", "enabled": True}
WEEKENDS = {"id": "r_we", "name": "Weekend", "days": [5, 6], "time": "07:00", "song_id": None, "enabled": True}
SONGS = {"s_a", "s_default"}


def epoch(y, m, d, hh, mm, tz=NY):
    return int(datetime(y, m, d, hh, mm, tzinfo=ZoneInfo(tz)).timestamp())


class AlarmsForDateTest(unittest.TestCase):
    def test_weekly_rules(self):
        mon = alarms_for_date(date(2026, 11, 23), [WEEKDAYS, WEEKENDS], [], SONGS, "s_default")
        self.assertEqual([(a["time"], a["song_id"]) for a in mon], [("05:45", "s_a")])
        sat = alarms_for_date(date(2026, 11, 28), [WEEKDAYS, WEEKENDS], [], SONGS, "s_default")
        self.assertEqual([(a["time"], a["song_id"]) for a in sat], [("07:00", "s_default")])

    def test_disabled_rule(self):
        rule = {**WEEKDAYS, "enabled": False}
        self.assertEqual(alarms_for_date(date(2026, 11, 23), [rule], [], SONGS, "s_default"), [])

    def test_missing_song_falls_back_to_default(self):
        rule = {**WEEKDAYS, "song_id": "s_deleted"}
        self.assertEqual(alarms_for_date(date(2026, 11, 23), [rule], [], SONGS, "s_default")[0]["song_id"], "s_default")

    def test_skip(self):
        o = {"id": "o1", "date": "2026-11-26", "mode": "skip", "alarms": []}
        self.assertEqual(alarms_for_date(date(2026, 11, 26), [WEEKDAYS], [o], SONGS, "s_default"), [])

    def test_replace(self):
        o = {"id": "o1", "date": "2026-11-26", "mode": "replace", "alarms": [{"time": "09:00", "song_id": None}]}
        out = alarms_for_date(date(2026, 11, 26), [WEEKDAYS], [o], SONGS, "s_default")
        self.assertEqual([(a["time"], a["source"]) for a in out], [("09:00", "replace")])

    def test_add_keeps_rules_and_sorts(self):
        o = {"id": "o1", "date": "2026-11-26", "mode": "add", "alarms": [{"time": "05:00", "song_id": "s_a"}]}
        out = alarms_for_date(date(2026, 11, 26), [WEEKDAYS], [o], SONGS, "s_default")
        self.assertEqual([a["time"] for a in out], ["05:00", "05:45"])

    def test_skip_plus_add_is_only_the_add(self):
        skip = {"id": "o1", "date": "2026-11-26", "mode": "skip", "alarms": []}
        add = {"id": "o2", "date": "2026-11-26", "mode": "add", "alarms": [{"time": "10:00", "song_id": None}]}
        out = alarms_for_date(date(2026, 11, 26), [WEEKDAYS], [skip, add], SONGS, "s_default")
        self.assertEqual([a["time"] for a in out], ["10:00"])

    def test_ids_are_stable_per_date(self):
        out = alarms_for_date(date(2026, 11, 23), [WEEKDAYS], [], SONGS, "s_default")
        self.assertEqual(out[0]["id"], "r_wk@2026-11-23")

    def test_random_song_is_a_real_song_and_stable(self):
        rule = {**WEEKDAYS, "song_id": "random"}
        songs = {"s_a", "s_b", "s_c", "s_default"}
        first = alarms_for_date(date(2026, 11, 23), [rule], [], songs, "s_default")[0]
        again = alarms_for_date(date(2026, 11, 23), [rule], [], songs, "s_default")[0]
        self.assertIn(first["song_id"], songs)
        self.assertTrue(first["random"])
        self.assertEqual(first["song_id"], again["song_id"])

    def test_random_song_varies_by_day(self):
        rule = {**WEEKDAYS, "days": list(range(7)), "song_id": "random"}
        songs = {"s_a", "s_b", "s_c", "s_default"}
        days = resolve_dates(date(2026, 11, 1), date(2026, 11, 30), [rule], [], songs, "s_default")
        picked = {alarms[0]["song_id"] for alarms in days.values()}
        self.assertGreater(len(picked), 1)
        self.assertTrue(picked <= songs)

    def test_random_override_alarm(self):
        o = {"id": "o1", "date": "2026-11-26", "mode": "add", "alarms": [{"time": "05:00", "song_id": "random"}]}
        out = alarms_for_date(date(2026, 11, 26), [], [o], SONGS, "s_default")
        self.assertIn(out[0]["song_id"], SONGS)
        self.assertTrue(out[0]["random"])

    def test_non_random_alarm_not_flagged(self):
        self.assertFalse(alarms_for_date(date(2026, 11, 23), [WEEKDAYS], [], SONGS, "s_default")[0]["random"])

    def test_resolve_dates(self):
        days = resolve_dates(date(2026, 11, 27), date(2026, 11, 29), [WEEKDAYS, WEEKENDS], [], SONGS, "s_default")
        self.assertEqual(
            {k: [a["time"] for a in v] for k, v in days.items()},
            {"2026-11-27": ["05:45"], "2026-11-28": ["07:00"], "2026-11-29": ["07:00"]},
        )


class ResolveWindowTest(unittest.TestCase):
    def test_window_crosses_midnight(self):
        start = epoch(2026, 11, 24, 22, 0)  # Tue 10pm
        out = resolve_window(start, start + 24 * 3600, NY, [WEEKDAYS], [], SONGS, "s_default")
        self.assertEqual([a["at"] for a in out], [epoch(2026, 11, 25, 5, 45)])

    def test_window_excludes_past(self):
        start = epoch(2026, 11, 25, 6, 0)
        out = resolve_window(start, start + 3600, NY, [WEEKDAYS], [], SONGS, "s_default")
        self.assertEqual(out, [])

    def test_utc_epochs_are_right(self):
        # 05:45 EST = 10:45 UTC
        out = resolve_window(epoch(2026, 11, 25, 0, 0), epoch(2026, 11, 26, 0, 0), NY, [WEEKDAYS], [], SONGS, "x")
        self.assertEqual(datetime.utcfromtimestamp(out[0]["at"]).strftime("%H:%M"), "10:45")

    def test_dst_spring_forward_nonexistent_time_still_rings(self):
        rule = {**WEEKENDS, "time": "02:30", "days": [6]}  # 2:30 doesn't exist on 2027-03-14
        start = epoch(2027, 3, 13, 12, 0)
        out = resolve_window(start, start + 36 * 3600, NY, [rule], [], SONGS, "s_default")
        self.assertEqual(len(out), 1)
        self.assertEqual(datetime.fromtimestamp(out[0]["at"], ZoneInfo(NY)).strftime("%H:%M"), "03:30")

    def test_dst_fall_back_rings_once(self):
        rule = {**WEEKENDS, "time": "01:30", "days": [6]}  # 1:30 happens twice on 2026-11-01
        start = epoch(2026, 10, 31, 12, 0)
        out = resolve_window(start, start + 36 * 3600, NY, [rule], [], SONGS, "s_default")
        self.assertEqual(len(out), 1)

    def test_offset_changes_with_dst(self):
        self.assertEqual(utc_offset_seconds(epoch(2026, 7, 1, 12, 0), NY), -4 * 3600)
        self.assertEqual(utc_offset_seconds(epoch(2026, 12, 1, 12, 0), NY), -5 * 3600)


if __name__ == "__main__":
    unittest.main()
