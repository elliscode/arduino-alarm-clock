// Weekly rules. "Daily" = all seven days checked.
let rules = [];
let editingRule = null;

async function loadRules() {
  const result = await api('/rules/list');
  if (!result.ok) return showMessage(result.body.message);
  rules = result.body.rules;
  renderRules();
}

function describeDays(days) {
  const key = days.join(',');
  if (key === '0,1,2,3,4,5,6') return 'Every day';
  if (key === '0,1,2,3,4') return 'Weekdays';
  if (key === '5,6') return 'Weekends';
  return days.map(d => WEEKDAYS[d]).join(', ');
}

function renderRules() {
  const list = document.getElementById('rules-list');
  list.innerHTML = '';
  if (!rules.length) list.append(el('p', { class: 'hint' }, 'No alarms yet. Add one.'));
  for (const rule of rules) {
    const toggle = el('input', { type: 'checkbox', 'aria-label': 'Enabled' });
    toggle.checked = rule.enabled;
    toggle.addEventListener('click', e => e.stopPropagation());
    toggle.addEventListener('change', () => saveRule({ ...rule, enabled: toggle.checked }));
    list.append(el('div', { class: `card rule ${rule.enabled ? '' : 'disabled'}`, onclick: () => openRule(rule) },
      el('div', { class: 'rule-time' }, formatTime(rule.time)),
      el('div', { class: 'rule-info' },
        el('strong', {}, rule.name || describeDays(rule.days)),
        el('span', { class: 'hint' }, `${describeDays(rule.days)} · ${songName(rule.song_id)}`)),
      toggle));
  }
}

function setRuleDays(days) {
  document.querySelectorAll('#rule-days input').forEach(box => { box.checked = days.includes(Number(box.value)); });
}

function openRule(rule) {
  editingRule = rule;
  document.getElementById('rule-title').textContent = rule ? 'Edit alarm' : 'New alarm';
  document.getElementById('rule-name').value = rule ? rule.name : '';
  document.getElementById('rule-time').value = rule ? rule.time : '07:00';
  setRuleDays(rule ? rule.days : [0, 1, 2, 3, 4]);
  fillSongSelect(document.getElementById('rule-song'), rule ? rule.song_id : '');
  document.getElementById('rule-enabled').checked = rule ? rule.enabled : true;
  document.getElementById('rule-delete').classList.toggle('hidden', !rule);
  document.getElementById('rule-dialog').showModal();
}

async function saveRule(rule) {
  const result = await api('/rules/save', rule);
  if (!result.ok) {
    showMessage(result.body.message);
    return false;
  }
  await loadRules();
  loadCalendar();
  refreshStatus();
  return true;
}

// Day checkboxes, Mon..Sun.
const daysEl = document.getElementById('rule-days');
WEEKDAYS.forEach((name, i) => {
  daysEl.append(el('label', { class: 'day-check' }, el('input', { type: 'checkbox', value: String(i) }), name));
});
document.querySelectorAll('.quick-days button').forEach(b =>
  b.addEventListener('click', () => setRuleDays(b.dataset.days.split(',').map(Number))));

document.getElementById('new-rule').addEventListener('click', () => openRule(null));
document.getElementById('rule-cancel').addEventListener('click', () => document.getElementById('rule-dialog').close());
document.getElementById('rule-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const days = [...document.querySelectorAll('#rule-days input:checked')].map(b => Number(b.value));
  const ok = await saveRule({
    id: editingRule ? editingRule.id : undefined,
    name: document.getElementById('rule-name').value,
    time: document.getElementById('rule-time').value,
    days,
    song_id: document.getElementById('rule-song').value || null,
    enabled: document.getElementById('rule-enabled').checked,
  });
  if (ok) document.getElementById('rule-dialog').close();
});
document.getElementById('rule-delete').addEventListener('click', async () => {
  if (!editingRule || !confirm('Delete this alarm?')) return;
  const result = await api('/rules/delete', { id: editingRule.id });
  if (!result.ok) return showMessage(result.body.message);
  document.getElementById('rule-dialog').close();
  await loadRules();
  loadCalendar();
  refreshStatus();
});
