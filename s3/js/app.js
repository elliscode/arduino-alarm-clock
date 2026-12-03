function showTab(name) {
  document.querySelectorAll('.tabs button').forEach(b => b.classList.toggle('active', b.dataset.tab === name));
  document.querySelectorAll('.tab').forEach(t => t.classList.toggle('hidden', t.id !== `tab-${name}`));
  if (name === 'history') loadHistory();
}

document.querySelectorAll('.tabs button').forEach(b => b.addEventListener('click', () => showTab(b.dataset.tab)));

async function startApp() {
  showApp();
  refreshCookieIfNeeded();
  await loadShared();
  renderSongs();
  renderSettings();
  await loadRules();
  loadCalendar();
  startStatusPolling();
  startClock();
}

(async () => {
  if (await checkLoggedIn()) startApp();
  else showLogin();
})();
