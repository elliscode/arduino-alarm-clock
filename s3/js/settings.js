function renderSettings() {
  const s = shared.settings;
  const tz = document.getElementById('timezone');
  if (!tz.options.length) {
    const zones = Intl.supportedValuesOf ? Intl.supportedValuesOf('timeZone') : [s.timezone];
    for (const zone of zones) tz.append(new Option(zone.replace(/_/g, ' '), zone));
  }
  if (![...tz.options].some(o => o.value === s.timezone)) tz.append(new Option(s.timezone, s.timezone));
  tz.value = s.timezone;
  fillSongSelect(document.getElementById('default-song'), s.default_song_id, false);
  document.getElementById('max-ring').value = s.max_ring_minutes;
  document.getElementById('poll').value = s.poll_seconds;
}

document.getElementById('settings-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const result = await api('/settings/save', {
    settings: {
      timezone: document.getElementById('timezone').value,
      default_song_id: document.getElementById('default-song').value,
      max_ring_minutes: Number(document.getElementById('max-ring').value),
      poll_seconds: Number(document.getElementById('poll').value),
    },
  });
  if (!result.ok) return showMessage(result.body.message);
  shared.settings = result.body.settings;
  showMessage('Saved', false);
  refreshAfterSongChange();
});
