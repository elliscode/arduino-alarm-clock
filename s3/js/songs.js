// Song list + RTTTL editor. Compiling is done by the server (/songs/compile)
// so the in-browser preview plays exactly what the clock will.
let editingSong = null;
let previewStop = null;

// Same pool the board uses for the "r" random note (player.cpp RANDOM_PITCHES).
const RANDOM_PITCHES = [262, 277, 294, 311, 330, 349, 370, 392, 415, 440, 466, 494,
  523, 554, 587, 622, 659, 698, 740, 784, 831, 880, 932, 988];

// iPadOS sometimes puts copied text on the clipboard URL-encoded (%23 for #).
// RTTTL never has a real %, so decode any %XX runs. A few passes covers
// double encoding (%2523); a malformed run is left as is.
function urlDecode(text) {
  for (let i = 0; i < 3 && /%[0-9a-f]{2}/i.test(text); i++) {
    text = text.replace(/(%[0-9a-f]{2})+/gi, run => {
      try { return decodeURIComponent(run); } catch (e) { return run; }
    });
  }
  return text;
}

// Decode a field in place (on paste or typing), only touching it if needed.
function decodeField(input) {
  const decoded = urlDecode(input.value);
  if (decoded !== input.value) input.value = decoded;
}

function renderSongs() {
  const list = document.getElementById('songs-list');
  list.innerHTML = '';
  for (const song of shared.songs) {
    const isDefault = song.id === shared.settings.default_song_id;
    const actions = el('div', { class: 'button-row' },
      el('button', { type: 'button', class: 'small secondary', onclick: (e) => { e.stopPropagation(); previewRtttl(song.rtttl, song.note_length); } }, '▶'),
      el('button', { type: 'button', class: 'small secondary', onclick: (e) => { e.stopPropagation(); playOnClock(song.id); } }, '🔔'));
    if (!isDefault) {
      actions.append(el('button', { type: 'button', class: 'small secondary', onclick: (e) => { e.stopPropagation(); makeDefault(song.id); } }, 'Make default'));
    }
    list.append(el('div', { class: 'card song', onclick: () => openSong(song) },
      el('div', { class: 'rule-info' },
        el('strong', {}, song.name),
        el('span', { class: 'hint' }, isDefault ? 'Default song' : '')),
      actions));
  }
}

function openSong(song) {
  editingSong = song;
  document.getElementById('song-name').value = song ? song.name : '';
  document.getElementById('song-rtttl').value = song ? song.rtttl : 'New song:d=4,o=5,b=120:c,e,g,2c6';
  document.getElementById('song-check').textContent = '';
  document.getElementById('song-note-length').value = song && song.note_length ? song.note_length : 100;
  syncSlidersFromText();
  document.getElementById('song-delete').classList.toggle('hidden', !song);
  document.getElementById('song-play-clock').disabled = !song;
  document.getElementById('song-play-clock').title = song ? '' : 'Save the song first';
  openDialog('song-dialog');
}

async function compileRtttl(rtttl, noteLength = currentNoteLength()) {
  const result = await api('/songs/compile', { rtttl, note_length: noteLength });
  const check = document.getElementById('song-check');
  if (!result.ok) {
    check.textContent = result.body.message;
    check.classList.add('error');
    return null;
  }
  const notes = result.body.notes;
  const seconds = notes.reduce((sum, [, ms]) => sum + ms, 0) / 1000;
  const sounding = notes.filter(([f]) => f !== 0).length;
  check.textContent = `${sounding} notes, ${seconds.toFixed(1)} s per loop`;
  check.classList.remove('error');
  return notes;
}

// Square wave through Web Audio, close to the clock's piezo/speaker sound.
async function previewRtttl(rtttl, noteLength) {
  stopPreview();
  const notes = await compileRtttl(rtttl, noteLength);
  if (!notes) return;
  const ctx = new AudioContext();
  const gain = ctx.createGain();
  gain.gain.value = 0.08;
  gain.connect(ctx.destination);
  let t = ctx.currentTime + 0.05;
  for (const [freq, ms] of notes) {
    const f = freq === -1 ? RANDOM_PITCHES[Math.floor(Math.random() * RANDOM_PITCHES.length)] : freq;
    if (f > 0) {
      const osc = ctx.createOscillator();
      osc.type = 'square';
      osc.frequency.value = f;
      osc.connect(gain);
      osc.start(t);
      osc.stop(t + (ms * 0.95) / 1000);
    }
    t += ms / 1000;
  }
  const timer = setTimeout(stopPreview, (t - ctx.currentTime) * 1000 + 100);
  previewStop = () => { clearTimeout(timer); ctx.close(); };
}

function stopPreview() {
  if (previewStop) previewStop();
  previewStop = null;
}

async function playOnClock(songId) {
  const result = await api('/device/command', { command: 'play', song_id: songId });
  showMessage(result.body.message, !result.ok);
}

async function makeDefault(songId) {
  const result = await api('/settings/save', { settings: { default_song_id: songId } });
  if (!result.ok) return showMessage(result.body.message);
  shared.settings = result.body.settings;
  refreshAfterSongChange();
}

function refreshAfterSongChange() {
  renderSongs();
  renderRules();
  renderSettings();
  loadCalendar();
  refreshStatus();
}

// --- Tempo + note length sliders ------------------------------------------
// Tempo lives in the RTTTL text itself (b=...), so the slider just rewrites
// that number; the text stays the one source of truth.
const TEMPO_RE = /(:[^:]*?\bb\s*=\s*)(\d+)/i;

function currentNoteLength() {
  return Number(document.getElementById('song-note-length').value);
}

function readTempo(text) {
  const m = text.match(TEMPO_RE);
  return m ? Number(m[2]) : 63; // RTTTL's default when b= is missing
}

function writeTempo(text, bpm) {
  if (TEMPO_RE.test(text)) return text.replace(TEMPO_RE, `$1${bpm}`);
  // No b= yet: add it to the defaults section (between the first two colons).
  const parts = text.split(':');
  if (parts.length !== 3) return text;
  parts[1] = parts[1].trim() ? `${parts[1].trim()},b=${bpm}` : `b=${bpm}`;
  return parts.join(':');
}

function syncSlidersFromText() {
  const tempo = Math.min(300, Math.max(40, readTempo(document.getElementById('song-rtttl').value)));
  document.getElementById('song-tempo').value = tempo;
  document.getElementById('song-tempo-value').textContent = `${readTempo(document.getElementById('song-rtttl').value)} BPM`;
  document.getElementById('song-note-length-value').textContent = `${currentNoteLength()}%`;
}

function scheduleCompile() {
  clearTimeout(compileTimer);
  compileTimer = setTimeout(() => compileRtttl(document.getElementById('song-rtttl').value), 400);
}

document.getElementById('song-tempo').addEventListener('input', (e) => {
  const textarea = document.getElementById('song-rtttl');
  textarea.value = writeTempo(textarea.value, e.target.value);
  syncSlidersFromText();
  scheduleCompile();
});
document.getElementById('song-note-length').addEventListener('input', () => {
  syncSlidersFromText();
  scheduleCompile();
});

// The KaiOS Back key closes the fallback dialog via history; stop audio too.
window.addEventListener('popstate', stopPreview);
document.getElementById('new-song').addEventListener('click', () => openSong(null));
document.getElementById('song-cancel').addEventListener('click', () => {
  stopPreview();
  closeDialog('song-dialog');
});
document.getElementById('song-preview').addEventListener('click', () =>
  previewRtttl(document.getElementById('song-rtttl').value, currentNoteLength()));
document.getElementById('song-play-clock').addEventListener('click', () => editingSong && playOnClock(editingSong.id));

let compileTimer = null;
document.getElementById('song-name').addEventListener('input', (e) => decodeField(e.target));
document.getElementById('song-rtttl').addEventListener('input', (e) => {
  decodeField(e.target);
  syncSlidersFromText();
  scheduleCompile();
});

document.getElementById('song-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const result = await api('/songs/save', {
    id: editingSong ? editingSong.id : undefined,
    name: document.getElementById('song-name').value,
    rtttl: document.getElementById('song-rtttl').value,
    note_length: currentNoteLength(),
  });
  if (!result.ok) {
    document.getElementById('song-check').textContent = result.body.message;
    document.getElementById('song-check').classList.add('error');
    return;
  }
  stopPreview();
  closeDialog('song-dialog');
  await loadShared();
  refreshAfterSongChange();
});

document.getElementById('song-delete').addEventListener('click', async () => {
  if (!editingSong || !confirm(`Delete "${editingSong.name}"? Alarms using it will play the default song.`)) return;
  const result = await api('/songs/delete', { id: editingSong.id });
  if (!result.ok) return showMessage(result.body.message);
  stopPreview();
  closeDialog('song-dialog');
  await loadShared();
  refreshAfterSongChange();
});
