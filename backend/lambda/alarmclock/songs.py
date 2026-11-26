"""Songs: stored as RTTTL text, compiled to flat [freq, ms] pairs for the Arduino.

RTTTL ("Ring Tone Text Transfer Language", the old Nokia format) looks like
    Animal Crossing:d=8,o=5,b=115:g4,4e,g4,f4,4d,b4,c,p,r,p,c4,4.p
    <name>:<defaults>:<comma-separated notes>
Each note is [duration][letter][#][.][octave][.], letter p = rest. Pitches use
scientific octaves (a4 = 440 Hz, same as pitches.h's NOTE_A4).

One extension: letter "r" = a random pitch, picked on the board each time it's
played (keeps what the old songs.h RANDOM marker was for).

What the device gets is a flat comma-separated string "freq,ms,freq,ms,..."
with freq 0 = rest and freq -1 = random. A string instead of a JSON array of
arrays because ArduinoJson spends ~16 bytes of RAM per array element and the
UNO R4 only has 32KB — one string is far cheaper to hold and parse.
"""

import re
import time
from urllib.parse import unquote

from .utils import create_id, delete_item, format_response, get_item, public, put_item, query_items, authenticate

MAX_NOTES = 200
MAX_RTTTL_LENGTH = 2000
MAX_NAME_LENGTH = 60
REST = 0
RANDOM = -1
# "Note length": what % of each note's time slot actually sounds; the rest of
# the slot becomes a rest. 100 = legato (the board still leaves its own tiny
# 5% gap), lower = more detached / staccato. Timing never changes.
DEFAULT_NOTE_LENGTH = 100
MIN_NOTE_LENGTH = 20

SEMITONES = {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}
VALID_DURATIONS = {1, 2, 4, 8, 16, 32}
NOTE_RE = re.compile(r"^(\d{1,2})?([a-gpr])(#?)(\.?)(\d)?(\.?)$")

SEED_SONG_ID = "s_animalcrossing"
SEED_SONG = {
    "key1": "song",
    "key2": SEED_SONG_ID,
    "id": SEED_SONG_ID,
    "name": "Animal Crossing riff",
    # The original songs.h tune: 65ms units of 4/8/12 → eighth/quarter/dotted
    # quarter at b=115 (a quarter is 522ms ≈ 8 × 65ms).
    "rtttl": "Animal Crossing:d=8,o=5,b=115:g4,4e,g4,f4,4d,b4,c,p,r,p,c4,4p.",
}


class RtttlError(ValueError):
    pass


def url_decode(text):
    """Undo URL-encoding (%23 -> #). iPadOS sometimes puts RTTTL on the clipboard
    percent-encoded. RTTTL never contains a real %, so this is always safe. A
    few passes in case it was encoded twice (%2523)."""
    text = str(text)
    for _ in range(3):
        decoded = unquote(text)
        if decoded == text:
            break
        text = decoded
    return text


def compile_rtttl(text):
    """Return a list of (freq_hz, duration_ms) tuples. Raises RtttlError."""
    if not isinstance(text, str) or not text.strip():
        raise RtttlError("Song is empty")
    if len(text) > MAX_RTTTL_LENGTH:
        raise RtttlError(f"Song is too long (max {MAX_RTTTL_LENGTH} characters)")
    parts = text.strip().split(":")
    if len(parts) != 3:
        raise RtttlError('Expected "name:d=4,o=5,b=120:notes" (three sections separated by colons)')
    _, defaults_text, notes_text = parts

    defaults = {"d": 4, "o": 6, "b": 63}
    for setting in filter(None, (s.strip().lower() for s in defaults_text.split(","))):
        if "=" not in setting:
            raise RtttlError(f'Bad default "{setting}", expected like d=4')
        k, v = (x.strip() for x in setting.split("=", 1))
        if k not in defaults or not v.isdigit():
            raise RtttlError(f'Bad default "{setting}"')
        defaults[k] = int(v)
    if defaults["d"] not in VALID_DURATIONS:
        raise RtttlError("Default duration d must be 1, 2, 4, 8, 16 or 32")
    if not 3 <= defaults["o"] <= 8:
        raise RtttlError("Default octave o must be 3-8")
    if not 25 <= defaults["b"] <= 900:
        raise RtttlError("Tempo b must be 25-900")

    beat_ms = 60000 / defaults["b"]  # one quarter note
    notes = []
    for raw in notes_text.split(","):
        token = raw.strip().lower()
        if not token:
            continue
        m = NOTE_RE.match(token)
        if not m:
            raise RtttlError(f'Can\'t read note "{raw.strip()}"')
        dur_s, letter, sharp, dot1, octave_s, dot2 = m.groups()
        duration = int(dur_s) if dur_s else defaults["d"]
        if duration not in VALID_DURATIONS:
            raise RtttlError(f'Bad duration in "{raw.strip()}" (use 1, 2, 4, 8, 16 or 32)')
        ms = beat_ms * 4 / duration
        if dot1 or dot2:
            ms *= 1.5
        ms = int(round(ms))

        if letter == "p":
            freq = REST
        elif letter == "r":
            freq = RANDOM
        else:
            octave = int(octave_s) if octave_s else defaults["o"]
            if not 3 <= octave <= 8:
                raise RtttlError(f'Octave out of range in "{raw.strip()}" (use 3-8)')
            midi = (octave + 1) * 12 + SEMITONES[letter] + (1 if sharp else 0)
            freq = int(round(440 * 2 ** ((midi - 69) / 12)))
        notes.append((freq, ms))

    if not notes:
        raise RtttlError("Song has no notes")
    if len(notes) > MAX_NOTES:
        raise RtttlError(f"Song has {len(notes)} notes, max is {MAX_NOTES}")
    return notes


def parse_note_length(value):
    """Returns an int percent, or raises RtttlError."""
    if value is None or value == "":
        return DEFAULT_NOTE_LENGTH
    try:
        percent = int(value)
    except (TypeError, ValueError):
        raise RtttlError("Note length must be a number")
    if not MIN_NOTE_LENGTH <= percent <= 100:
        raise RtttlError(f"Note length must be {MIN_NOTE_LENGTH}-100%")
    return percent


def apply_note_length(notes, percent):
    """Shortens every sounding note to percent of its slot, padding with a rest."""
    if percent >= 100:
        return list(notes)
    out = []
    for freq, ms in notes:
        if freq == REST:
            out.append((freq, ms))
            continue
        on = max(1, int(round(ms * percent / 100)))
        out.append((freq, on))
        if ms - on > 0:
            out.append((REST, ms - on))
    return out


def compile_song(rtttl, note_length=DEFAULT_NOTE_LENGTH):
    """RTTTL + note length → what the board actually plays. Raises RtttlError."""
    notes = apply_note_length(compile_rtttl(rtttl), parse_note_length(note_length))
    if len(notes) > MAX_NOTES:
        raise RtttlError(
            f"With that note length the song becomes {len(notes)} notes (rests count), max is {MAX_NOTES}. "
            "Shorten the song or use 100%."
        )
    return notes


def to_device_string(notes):
    return ",".join(f"{f},{ms}" for f, ms in notes)


def list_songs():
    songs = query_items("song")
    if not songs:
        put_item(dict(SEED_SONG, updated=int(time.time())))
        songs = [SEED_SONG]
    return sorted(songs, key=lambda s: s.get("name", "").lower())


def get_song(song_id):
    if not song_id:
        return None
    song = get_item("song", song_id)
    if song is None and song_id == SEED_SONG_ID and not query_items("song"):
        # Brand-new table: the seed song is created lazily, so make sure it
        # exists for whoever asks first (settings defaults, a play command...).
        song = list_songs()[0]
    return song


@authenticate
def list_songs_route(event, phone, body):
    return format_response(event=event, http_code=200, body={"songs": [public(s) for s in list_songs()]})


@authenticate
def save_song_route(event, phone, body):
    name = url_decode(body.get("name", "")).strip()
    rtttl = url_decode(body.get("rtttl", "")).strip()
    song_id = body.get("id") or f"s_{create_id(10)}"
    if not name or len(name) > MAX_NAME_LENGTH:
        return format_response(event=event, http_code=400, body=f"Name is required (max {MAX_NAME_LENGTH} chars)")
    if body.get("id") and get_song(song_id) is None:
        return format_response(event=event, http_code=404, body="Song not found")
    try:
        note_length = parse_note_length(body.get("note_length"))
        notes = compile_song(rtttl, note_length)
    except RtttlError as e:
        return format_response(event=event, http_code=400, body=str(e))
    item = {
        "key1": "song",
        "key2": song_id,
        "id": song_id,
        "name": name,
        "rtttl": rtttl,
        "note_length": note_length,
        "updated": int(time.time()),
    }
    put_item(item)
    return format_response(event=event, http_code=200, body={"song": public(item), "notes": len(notes)})


@authenticate
def delete_song_route(event, phone, body):
    from .settings import get_settings  # avoid circular import

    song_id = body.get("id")
    if get_settings().get("default_song_id") == song_id:
        return format_response(
            event=event, http_code=400, body="That's the default song, pick a different default first"
        )
    if len(list_songs()) <= 1:
        return format_response(event=event, http_code=400, body="You need at least one song")
    delete_item("song", song_id)
    # Rules/overrides still pointing at it fall back to the default song at
    # resolve time (resolver.pick_song), so nothing else needs cleaning up.
    return format_response(event=event, http_code=200, body="Deleted")


# Lets the site validate as you type without saving anything.
@authenticate
def compile_song_route(event, phone, body):
    try:
        notes = compile_song(url_decode(body.get("rtttl", "")), body.get("note_length"))
    except RtttlError as e:
        return format_response(event=event, http_code=400, body=str(e))
    return format_response(event=event, http_code=200, body={"notes": [list(n) for n in notes]})
