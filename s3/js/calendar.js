// Month view of what will actually ring each day (rules + overrides), from
// /preview, so it uses the same resolver the clock does.
let calendarMonth = new Date();
calendarMonth.setDate(1);
let calendarData = { days: {}, overrides: {} };
let editingDate = null;

function calendarRange() {
  // Grid starts on the Monday on/before the 1st, runs 6 weeks.
  const first = new Date(calendarMonth.getFullYear(), calendarMonth.getMonth(), 1);
  const start = new Date(first);
  start.setDate(first.getDate() - ((first.getDay() + 6) % 7));
  const end = new Date(start);
  end.setDate(start.getDate() + 41);
  return [start, end];
}

async function loadCalendar() {
  const [start, end] = calendarRange();
  const result = await api('/preview', { from: isoDate(start), to: isoDate(end) });
  if (!result.ok) return showMessage(result.body.message);
  calendarData = result.body;
  renderCalendar();
}

function renderCalendar() {
  const [start] = calendarRange();
  document.getElementById('month-label').textContent =
    calendarMonth.toLocaleDateString(undefined, { month: 'long', year: 'numeric' });

  const weekdays = document.getElementById('calendar-weekdays');
  weekdays.innerHTML = '';
  for (const name of WEEKDAYS) weekdays.append(el('div', { class: 'weekday' }, name));

  const grid = document.getElementById('calendar-grid');
  grid.innerHTML = '';
  const today = isoDate(new Date());
  for (let i = 0; i < 42; i++) {
    const day = new Date(start);
    day.setDate(start.getDate() + i);
    const key = isoDate(day);
    const alarms = calendarData.days[key] || [];
    const overrides = calendarData.overrides[key] || [];
    const classes = ['day'];
    if (day.getMonth() !== calendarMonth.getMonth()) classes.push('other-month');
    if (key === today) classes.push('today');
    if (key < today) classes.push('past');
    if (overrides.length) classes.push('overridden');

    const cell = el('button', { class: classes.join(' '), onclick: () => openDay(key) },
      el('span', { class: 'day-number' }, String(day.getDate())));
    if (overrides.some(o => o.mode === 'skip') && !alarms.length) {
      cell.append(el('span', { class: 'pill skip' }, 'Skip'));
    }
    for (const alarm of alarms) {
      cell.append(el('span', { class: `pill ${alarm.source}` }, formatTime(alarm.time).replace(':00 ', ' ')));
    }
    grid.append(cell);
  }
}

function openDay(key, message = '') {
  editingDate = key;
  document.getElementById('day-message').textContent = message;
  const [y, m, d] = key.split('-').map(Number);
  document.getElementById('day-title').textContent =
    new Date(y, m - 1, d).toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' });

  const alarms = calendarData.days[key] || [];
  const list = document.getElementById('day-alarms');
  list.innerHTML = '';
  list.append(el('h4', {}, 'Rings at'));
  if (!alarms.length) list.append(el('p', { class: 'hint' }, 'Nothing.'));
  for (const a of alarms) {
    const from = a.source === 'rule' ? (a.label || 'weekly schedule') : a.source === 'add' ? 'one-off' : 'replaced';
    list.append(el('p', {}, `${formatTime(a.time)} · ${calendarData.songs[a.song_id] || ''} `, el('span', { class: 'hint' }, `(${from})`)));
  }

  const overrides = calendarData.overrides[key] || [];
  const overridesEl = document.getElementById('day-overrides');
  overridesEl.innerHTML = '';
  if (overrides.length) overridesEl.append(el('h4', {}, 'Changes on this day'));
  for (const o of overrides) {
    const desc = o.mode === 'skip' ? 'Skip all scheduled alarms'
      : `${o.mode === 'replace' ? 'Replace with' : 'Add'} ${o.alarms.map(a => formatTime(a.time)).join(', ')}`;
    overridesEl.append(el('div', { class: 'override-row' },
      el('span', {}, desc + (o.note ? ` · ${o.note}` : '')),
      el('button', { type: 'button', class: 'small danger', onclick: () => deleteOverride(o) }, 'Remove')));
  }

  // Nothing preselected: Save only ever adds a change you picked on purpose.
  document.querySelectorAll('#day-form input[name=mode]').forEach(r => { r.checked = false; });
  document.getElementById('override-note').value = '';
  document.getElementById('override-alarms').innerHTML = '';
  addOverrideAlarmRow();
  updateOverrideMode();
  document.getElementById('day-dialog').showModal();
}

function addOverrideAlarmRow(time = '07:00', songId = '') {
  const select = el('select', { class: 'override-song' });
  fillSongSelect(select, songId);
  const row = el('div', { class: 'alarm-row' },
    el('input', { type: 'time', class: 'override-time', value: time, required: '' }),
    select,
    el('button', { type: 'button', class: 'small secondary', onclick: () => row.remove() }, '✕'));
  document.getElementById('override-alarms').append(row);
}

function selectedMode() {
  const checked = document.querySelector('#day-form input[name=mode]:checked');
  return checked ? checked.value : null;
}

function updateOverrideMode() {
  const mode = selectedMode();
  const showTimes = mode === 'replace' || mode === 'add';
  document.getElementById('override-alarms').classList.toggle('hidden', !showTimes);
  document.getElementById('add-override-alarm').classList.toggle('hidden', !showTimes);
  document.getElementById('day-save').disabled = !mode;
}

async function saveOverride() {
  const mode = selectedMode();
  if (!mode) return;
  const alarms = [...document.querySelectorAll('#override-alarms .alarm-row')].map(row => ({
    time: row.querySelector('.override-time').value,
    song_id: row.querySelector('.override-song').value || null,
  }));
  const result = await api('/overrides/save', {
    date: editingDate, mode, alarms: mode === 'skip' ? [] : alarms,
    note: document.getElementById('override-note').value,
  });
  if (!result.ok) return showMessage(result.body.message);
  document.getElementById('day-dialog').close();
  await loadCalendar();
  refreshStatus();
}

async function deleteOverride(o) {
  const result = await api('/overrides/delete', { id: o.id, date: o.date });
  if (!result.ok) return showMessage(result.body.message);
  await loadCalendar();
  // Removing takes effect immediately; say so, since Save sits right there.
  openDay(o.date, 'Removed. No need to press Save.');
  refreshStatus();
}

document.getElementById('prev-month').addEventListener('click', () => {
  calendarMonth.setMonth(calendarMonth.getMonth() - 1);
  loadCalendar();
});
document.getElementById('next-month').addEventListener('click', () => {
  calendarMonth.setMonth(calendarMonth.getMonth() + 1);
  loadCalendar();
});
document.getElementById('today-button').addEventListener('click', () => {
  calendarMonth = new Date();
  calendarMonth.setDate(1);
  loadCalendar();
});
document.querySelectorAll('#day-form input[name=mode]').forEach(r => r.addEventListener('change', updateOverrideMode));
document.getElementById('add-override-alarm').addEventListener('click', () => addOverrideAlarmRow());
document.getElementById('day-save').addEventListener('click', saveOverride);
document.getElementById('day-cancel').addEventListener('click', () => document.getElementById('day-dialog').close());
