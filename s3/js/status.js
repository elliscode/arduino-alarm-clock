// Top bar: is the clock online, what's next, and a Stop button. The Clock tab
// (clock.js) renders from the same /status result.
let statusTimer = null;
let lastStatus = null;

function relativeTime(seconds) {
  if (seconds < 60) return 'just now';
  if (seconds < 3600) return `${Math.round(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)} h ago`;
  return `${Math.round(seconds / 86400)} days ago`;
}

function describeAlarmDay(alarm) {
  const [y, m, d] = alarm.date.split('-').map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' });
}

async function refreshStatus() {
  const result = await api('/status');
  if (!result.ok) return;
  lastStatus = result.body;
  lastStatus.receivedAt = Date.now();
  const { now, device, online, next_alarm: next } = result.body;
  const dot = document.getElementById('status-dot');
  const text = document.getElementById('status-text');
  const stop = document.getElementById('stop-button');

  dot.className = 'dot ' + (device.ringing ? 'ringing' : online ? 'online' : 'offline');
  if (!device.last_seen) {
    text.textContent = 'Clock has never checked in';
  } else if (device.ringing) {
    text.textContent = 'Ringing now!';
  } else {
    text.textContent = `${online ? 'Online' : 'Offline'} · checked in ${relativeTime(now - device.last_seen)}`;
  }
  stop.classList.toggle('active', Boolean(device.ringing));
  document.getElementById('device-info').textContent =
    device.firmware ? `Clock firmware ${device.firmware}` : 'Clock firmware: not reported yet';
  renderBootLog(device.boot_log);

  const nextEl = document.getElementById('next-alarm');
  if (next) {
    nextEl.textContent = `Next: ${describeAlarmDay(next)} ${formatTime(next.time)} · ${alarmSongName(next.song_name, next)}`;
  } else {
    nextEl.textContent = 'No alarms in the next week';
  }
  renderClockStatus();
}

function bootSeconds(ms) {
  return ms ? `${(ms / 1000).toFixed(1)} s` : 'never';
}

// One row per boot, newest first (the board sends them oldest first).
function renderBootLog(log) {
  const box = document.getElementById('boot-log');
  box.innerHTML = '';
  if (!log || !log.length) {
    box.append(el('p', { class: 'hint' }, 'No boot records yet (needs firmware 2.1.1).'));
    return;
  }
  const head = el('tr', {}, ...['Boot', 'Reason', 'Wi-Fi', 'Clock set', 'NTP', 'NTP fails', 'Check-in fails'].map(t => el('th', {}, t)));
  const rows = log.slice().reverse().map(b => el('tr', {},
    el('td', {}, `#${b.boot}`),
    el('td', {}, b.reason),
    el('td', {}, bootSeconds(b.wifi_ms)),
    el('td', { class: b.time_ms ? '' : 'error' }, bootSeconds(b.time_ms)),
    el('td', {}, b.ntp_ms ? bootSeconds(b.ntp_ms) : '–'),
    el('td', {}, String(b.ntp_fails)),
    el('td', {}, b.sync_fails ? `${b.sync_fails} (last error ${b.sync_error})` : '0')));
  box.append(el('table', {}, el('thead', {}, head), el('tbody', {}, ...rows)));
}

function startStatusPolling() {
  clearInterval(statusTimer);
  refreshStatus();
  statusTimer = setInterval(() => { if (!document.hidden) refreshStatus(); }, 10000);
}

async function stopRinging() {
  const result = await api('/device/command', { command: 'stop' });
  showMessage(result.body.message, !result.ok);
}

document.getElementById('stop-button').addEventListener('click', stopRinging);
