// Point this at your API Gateway custom domain (DEPLOYMENT_STEPS.md step 6).
// On localhost it uses backend/dev_server.py instead.
const API_BASE = location.hostname === 'localhost'
  ? `${location.origin}/api`
  : 'https://api.alarm.elliscode.com';
const CSRF_KEY = 'alarm-clock-csrf-token';
const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
// Must match RANDOM_SONG_ID in backend/lambda/alarmclock/resolver.py.
const RANDOM_SONG_ID = 'random';
const RANDOM_SONG_LABEL = '🎲 Random';

let csrfToken = loadCsrfToken();

// Shared data the tabs all use, refreshed by loadShared().
const shared = { songs: [], settings: {} };

function loadCsrfToken() {
  const value = localStorage.getItem(CSRF_KEY);
  return /^[a-zA-Z0-9]{32}$/.test(value || '') ? value : null;
}

function saveCsrfToken(value) {
  csrfToken = value;
  if (value) localStorage.setItem(CSRF_KEY, value);
  else localStorage.removeItem(CSRF_KEY);
}

// Every call is a POST with no Content-Type header, so browsers never send a
// CORS preflight (same convention as foursure). Never rejects; always resolves
// to {ok, status, body, headers}.
async function api(path, body = {}) {
  try {
    const response = await fetch(API_BASE + path, {
      method: 'POST',
      credentials: 'include',
      body: JSON.stringify({ csrf: csrfToken, ...body }),
    });
    let data = {};
    try { data = await response.json(); } catch (e) { /* empty body */ }
    if (response.status === 403 && /session|CSRF/i.test(data.message || '')) {
      showLogin('Please log in again.');
    }
    return { ok: response.ok, status: response.status, body: data, headers: response.headers };
  } catch (e) {
    return { ok: false, status: 0, body: { message: 'Network error, try again.' }, headers: new Headers() };
  }
}

async function loadShared() {
  const [songs, settings] = await Promise.all([api('/songs/list'), api('/settings/get')]);
  if (songs.ok) shared.songs = songs.body.songs;
  if (settings.ok) shared.settings = settings.body.settings;
}

function songName(id) {
  if (!id) return defaultSongLabel();
  if (id === RANDOM_SONG_ID) return RANDOM_SONG_LABEL;
  const song = shared.songs.find(s => s.id === id);
  return song ? song.name : defaultSongLabel();
}

function defaultSongLabel() {
  const song = shared.songs.find(s => s.id === shared.settings.default_song_id);
  return `Default (${song ? song.name : '—'})`;
}

// <select> of songs; "" means use the default song, RANDOM_SONG_ID a
// different song from the bank each time it rings. Both are only offered for
// alarms (includeDefault), not for picking the default song itself.
function fillSongSelect(select, selectedId, includeDefault = true) {
  select.innerHTML = '';
  if (includeDefault) {
    select.append(new Option(defaultSongLabel(), ''));
    if (shared.songs.length > 1) select.append(new Option(RANDOM_SONG_LABEL, RANDOM_SONG_ID));
  }
  for (const song of shared.songs) select.append(new Option(song.name, song.id));
  select.value = selectedId || '';
  // Random saved back when there were more songs: keep it selectable.
  if (selectedId === RANDOM_SONG_ID && select.value !== RANDOM_SONG_ID) {
    select.append(new Option(RANDOM_SONG_LABEL, RANDOM_SONG_ID));
    select.value = RANDOM_SONG_ID;
  }
}

// A resolved alarm's song, marked when it was a random pick.
function alarmSongName(name, alarm) {
  return alarm && alarm.random ? `🎲 ${name}` : name;
}

function formatTime(hhmm) {
  const [h, m] = hhmm.split(':').map(Number);
  const suffix = h < 12 ? 'AM' : 'PM';
  return `${h % 12 || 12}:${String(m).padStart(2, '0')} ${suffix}`;
}

function isoDate(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function showMessage(text, isError = true) {
  const el = document.getElementById('app-message');
  el.textContent = text || '';
  el.classList.toggle('error', isError);
  if (text) setTimeout(() => { if (el.textContent === text) el.textContent = ''; }, 5000);
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') node.className = v;
    else if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v);
  }
  node.append(...children);
  return node;
}

// <dialog>/showModal() only arrived in Gecko 98, so KaiOS (Gecko 84) gets a
// fallback: the dialog is shown in normal page flow with the app hidden
// behind it (KaiOS only scrolls reliably at the document level, so no fixed
// overlay). A history entry is pushed so the phone's Back key closes it
// instead of leaving the site.
const nativeDialogs = typeof HTMLDialogElement === 'function' && 'showModal' in HTMLDialogElement.prototype;
let fallbackDialog = null;

function openDialog(id) {
  const dialog = document.getElementById(id);
  if (nativeDialogs) {
    if (!dialog.open) dialog.showModal();
    return;
  }
  if (fallbackDialog === dialog) return;
  if (fallbackDialog) hideFallbackDialog();
  fallbackDialog = dialog;
  dialog.setAttribute('open', '');
  document.body.classList.add('dialog-open');
  window.scrollTo(0, 0);
  history.pushState({ dialog: id }, '');
}

function closeDialog(id) {
  const dialog = document.getElementById(id);
  if (nativeDialogs) {
    if (dialog.open) dialog.close();
    return;
  }
  if (fallbackDialog !== dialog) return;
  hideFallbackDialog();
  if (history.state && history.state.dialog === id) history.back();
}

function hideFallbackDialog() {
  if (!fallbackDialog) return;
  fallbackDialog.removeAttribute('open');
  fallbackDialog = null;
  document.body.classList.remove('dialog-open');
}

window.addEventListener('popstate', hideFallbackDialog);
