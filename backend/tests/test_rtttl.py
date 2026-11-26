import unittest

import fakes  # noqa: F401  (sets env + sys.path)
from alarmclock.songs import RANDOM, REST, SEED_SONG, RtttlError, compile_rtttl, compile_song, to_device_string, url_decode


class CompileRtttlTest(unittest.TestCase):
    def test_seed_song_matches_old_songs_h(self):
        notes = compile_rtttl(SEED_SONG["rtttl"])
        # Same pitches as pitches.h: G4 E5 G4 F4 D5 B4 C5 rest RANDOM rest C4 rest
        self.assertEqual([f for f, _ in notes], [392, 659, 392, 349, 587, 494, 523, REST, RANDOM, REST, 262, REST])
        # 65ms units of 4 / 8 / 12 in the original ≈ 261 / 522 / 783 here
        self.assertEqual([ms for _, ms in notes][:3], [261, 522, 261])
        self.assertEqual(notes[-1][1], 783)

    def test_defaults_and_overrides(self):
        notes = compile_rtttl("x:d=4,o=5,b=60:a4,8a,2a#6,a.")
        self.assertEqual(notes[0], (440, 1000))
        self.assertEqual(notes[1], (880, 500))
        self.assertEqual(notes[2], (1865, 2000))
        self.assertEqual(notes[3], (880, 1500))

    def test_trailing_dot_after_octave(self):
        self.assertEqual(compile_rtttl("x:d=4,o=5,b=60:c6.")[0], (1047, 1500))

    def test_case_and_whitespace(self):
        self.assertEqual(compile_rtttl(" x : d=4, o=5, b=60 : A4 , P ")[0], (440, 1000))

    def test_url_decode(self):
        self.assertEqual(url_decode("Song:d=4,o=5,b=120:c%23,4d%236"), "Song:d=4,o=5,b=120:c#,4d#6")
        self.assertEqual(url_decode("a%2523"), "a#")  # double encoded
        self.assertEqual(url_decode("Jingle%20Bells"), "Jingle Bells")
        self.assertEqual(url_decode("plain:d=4:c#"), "plain:d=4:c#")
        self.assertEqual(url_decode("100%"), "100%")  # lone % left alone

    def test_errors(self):
        for bad in ["", "no colons", "x:d=3:c", "x:d=4,o=5,b=60:zz", "x:d=4,o=5,b=60:c9", "x:b=10:c", "x:d=4:"]:
            with self.subTest(bad=bad), self.assertRaises(RtttlError):
                compile_rtttl(bad)

    def test_too_many_notes(self):
        with self.assertRaises(RtttlError):
            compile_rtttl("x:d=4,o=5,b=60:" + ",".join(["c"] * 201))

    def test_note_length_keeps_timing(self):
        notes = compile_song("x:d=4,o=5,b=60:a4,p,a4", 50)
        self.assertEqual(notes, [(440, 500), (REST, 500), (REST, 1000), (440, 500), (REST, 500)])
        self.assertEqual(sum(ms for _, ms in notes), 3000)

    def test_note_length_100_is_unchanged(self):
        self.assertEqual(compile_song("x:d=4,o=5,b=60:a4", 100), [(440, 1000)])
        self.assertEqual(compile_song("x:d=4,o=5,b=60:a4", None), [(440, 1000)])

    def test_note_length_limits(self):
        for bad in (10, 101, "abc"):
            with self.subTest(bad=bad), self.assertRaises(RtttlError):
                compile_song("x:d=4,o=5,b=60:a4", bad)
        # 150 notes doubles past the 200 cap once rests are added
        with self.assertRaises(RtttlError):
            compile_song("x:d=4,o=5,b=60:" + ",".join(["c"] * 150), 50)

    def test_device_string(self):
        self.assertEqual(to_device_string([(440, 250), (0, 100), (-1, 50)]), "440,250,0,100,-1,50")


if __name__ == "__main__":
    unittest.main()
