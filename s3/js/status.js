// Top bar: is the clock online, what's next, and a Stop button.
let statusTimer = null;

function relativeTime(seconds) {
  if (seconds < 60) return 'just now';
  if (seconds < 3600) return `${Math.round(seconds / 60)} min ago`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)} h ago`;
  return `${Math.round(seconds / 86400)} days ago`;
}

async function refreshStatus() {
  const result = await api('/status');
  if (!result.ok) return;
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

  const nextEl = document.getElementById('next-alarm');
  if (next) {
    const [y, m, d] = next.date.split('-').map(Number);
    const day = new Date(y, m - 1, d).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' });
    nextEl.textContent = `Next: ${day} ${formatTime(next.time)} · ${next.song_name}`;
  } else {
    nextEl.textContent = 'No alarms in the next week';
  }
}

function startStatusPolling() {
  clearInterval(statusTimer);
  refreshStatus();
  statusTimer = setInterval(() => { if (!document.hidden) refreshStatus(); }, 15000);
}

document.getElementById('stop-button').addEventListener('click', async () => {
  const result = await api('/device/command', { command: 'stop' });
  showMessage(result.body.message, !result.ok);
});
