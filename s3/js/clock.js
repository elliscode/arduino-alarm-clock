// Clock tab: the clock's own local time (server time + the clock's UTC
// offset, so it matches the LED matrix even if this phone is set differently),
// whether it's ringing, and snooze buttons.
let clockTimer = null;

// Seconds since epoch, corrected for this device's clock being off.
function serverNow() {
  if (!lastStatus) return Date.now() / 1000;
  return lastStatus.now + (Date.now() - lastStatus.receivedAt) / 1000;
}

function renderClockFace() {
  if (!lastStatus) return;
  const local = new Date((serverNow() + lastStatus.utc_offset) * 1000);  // read with getUTC*
  const h = local.getUTCHours();
  document.getElementById('clock-time').textContent = `${h % 12 || 12}:${String(local.getUTCMinutes()).padStart(2, '0')}`;
  document.getElementById('clock-ampm').textContent = h < 12 ? 'AM' : 'PM';
  document.getElementById('clock-date').textContent =
    local.toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric', timeZone: 'UTC' });

  const snooze = lastStatus.snooze;
  if (snooze) {
    const left = Math.max(0, Math.round(snooze.at - serverNow()));
    document.getElementById('snooze-countdown').textContent =
      `in ${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`;
  }
}

function renderClockStatus() {
  if (!lastStatus) return;
  const { device, online, next_alarm: next, snooze } = lastStatus;
  const ringing = Boolean(device.ringing);
  const state = document.getElementById('clock-state');
  state.className = 'card clock-state' + (ringing ? ' ringing' : '');
  state.innerHTML = '';
  if (ringing) {
    state.append(el('strong', {}, 'Ringing now!'));
  } else if (snooze) {
    state.append(el('strong', {}, `Snoozed until ${formatTime(snooze.time)} `),
      el('span', { id: 'snooze-countdown', class: 'hint' }));
  } else if (next) {
    state.append(el('strong', {}, `Next: ${describeAlarmDay(next)} ${formatTime(next.time)}`),
      el('span', { class: 'hint' }, alarmSongName(next.song_name, next)));
  } else {
    state.append(el('strong', {}, 'No alarms in the next week'));
  }
  if (!device.last_seen) state.append(el('span', { class: 'hint error' }, 'Clock has never checked in'));
  else if (!online) state.append(el('span', { class: 'hint error' }, `Clock offline since ${relativeTime(lastStatus.now - device.last_seen)}`));

  document.getElementById('clock-stop').classList.toggle('hidden', !ringing);
  document.getElementById('snooze-cancel').classList.toggle('hidden', !snooze);
  document.getElementById('snooze-heading').textContent = ringing ? 'Snooze' : 'Ring me in…';
  renderClockFace();
}

async function snooze(minutes) {
  const result = await api('/snooze', { minutes });
  if (!result.ok) return showMessage(result.body.message);
  const at = new Date((result.body.at + lastStatus.utc_offset) * 1000);
  const hhmm = `${String(at.getUTCHours()).padStart(2, '0')}:${String(at.getUTCMinutes()).padStart(2, '0')}`;
  showMessage(`${result.body.stopped ? 'Stopping. ' : ''}Rings again at ${formatTime(hhmm)}`, false);
  refreshStatus();
}

function startClock() {
  clearInterval(clockTimer);
  clockTimer = setInterval(renderClockFace, 1000);
}

document.querySelectorAll('[data-snooze]').forEach(b =>
  b.addEventListener('click', () => snooze(Number(b.dataset.snooze))));
document.getElementById('clock-stop').addEventListener('click', stopRinging);
document.getElementById('snooze-cancel').addEventListener('click', async () => {
  const result = await api('/snooze/cancel');
  showMessage(result.body.message, !result.ok);
  refreshStatus();
});
