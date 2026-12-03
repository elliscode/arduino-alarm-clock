// History tab: the last 100 alarms and how each one ended (backend/lambda/alarmclock/history.py).
const HISTORY_STATUS = {
  due: { label: 'Not reported', hint: 'The clock never said it was ringing: stopped within ~10 s, or it didn\'t ring.' },
  ringing: { label: 'Ringing', hint: '' },
  stopped_site: { label: 'Stopped from site', hint: '' },
  snoozed: { label: 'Snoozed', hint: '' },
  rang_out: { label: 'Rang full time', hint: 'Nobody stopped it; it hit the ring limit.' },
  stopped_clock: { label: 'Stopped on clock', hint: '' },
};

function historyClock(epoch, utcOffset) {
  const local = new Date((epoch + utcOffset) * 1000);  // read with getUTC*
  const hhmm = `${String(local.getUTCHours()).padStart(2, '0')}:${String(local.getUTCMinutes()).padStart(2, '0')}`;
  return formatTime(hhmm);
}

function historyDay(epoch, utcOffset) {
  return new Date((epoch + utcOffset) * 1000)
    .toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric', timeZone: 'UTC' });
}

function duration(seconds) {
  if (seconds < 60) return `${seconds} s`;
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return s ? `${m} min ${s} s` : `${m} min`;
}

function historyRow(entry, utcOffset) {
  const status = HISTORY_STATUS[entry.status] || { label: entry.status, hint: '' };
  const name = entry.label || (entry.source === 'snooze' ? 'Snooze' : 'Alarm');
  const details = [];
  if (entry.song_name) details.push(entry.song_name);
  if (entry.rang_at) details.push(`heard ringing ${historyClock(entry.rang_at, utcOffset)}`);
  if (entry.ended_at) details.push(`stopped ${historyClock(entry.ended_at, utcOffset)} (${duration(entry.rang_seconds || 0)})`);
  if (entry.clock_offline) details.push('clock was offline');

  return el('div', { class: 'card history-row' },
    el('div', { class: 'history-when' },
      el('strong', {}, historyClock(entry.at, utcOffset)),
      el('span', { class: 'hint' }, historyDay(entry.at, utcOffset))),
    el('div', { class: 'rule-info' },
      el('span', {}, name),
      el('span', { class: 'hint' }, details.join(' · '))),
    el('span', { class: `history-status status-${entry.status}`, title: status.hint }, status.label));
}

async function loadHistory() {
  const list = document.getElementById('history-list');
  const result = await api('/alarms/history');
  if (!result.ok) return showMessage(result.body.message);
  // Show times in the clock's time zone, like the rest of the site.
  const utcOffset = lastStatus ? lastStatus.utc_offset : -new Date().getTimezoneOffset() * 60;
  list.innerHTML = '';
  if (!result.body.alarms.length) {
    list.append(el('p', { class: 'hint' }, 'No alarms yet. Each one shows up here once its time passes.'));
    return;
  }
  result.body.alarms.forEach(entry => list.append(historyRow(entry, utcOffset)));
  document.getElementById('history-count').textContent =
    `${result.body.alarms.length} of the last ${result.body.limit} kept`;
}

document.getElementById('history-refresh').addEventListener('click', loadHistory);
