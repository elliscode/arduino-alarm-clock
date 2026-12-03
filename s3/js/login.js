let loginPhone = '';

function showLogin(message = '') {
  document.getElementById('app').classList.add('hidden');
  document.getElementById('login').classList.remove('hidden');
  document.getElementById('login-message').textContent = message;
}

function showApp() {
  document.getElementById('login').classList.add('hidden');
  document.getElementById('app').classList.remove('hidden');
}

// iOS Safari caps cookies a page touches via fetch() at 7 days, so re-issue
// the session cookie at most once a day (same as kaios-shared-list).
const COOKIE_REFRESH_KEY = 'alarm-clock-cookie-refresh-time';

async function refreshCookieIfNeeded() {
  const ua = navigator.userAgent;
  if (ua.includes('Chrome') || !ua.includes('Safari')) return;
  const next = parseInt(localStorage.getItem(COOKIE_REFRESH_KEY) || '0', 10);
  if (next > Date.now()) return;
  const result = await api('/refresh');
  if (result.ok) localStorage.setItem(COOKIE_REFRESH_KEY, String(Date.now() + 86400000));
}

async function checkLoggedIn() {
  if (!csrfToken) return false;
  const result = await api('/logged-in-check');
  return result.ok;
}

document.getElementById('phone-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  loginPhone = document.getElementById('phone').value.replace(/\D/g, '');
  const result = await api('/otp', { phone: loginPhone });
  document.getElementById('login-message').textContent = result.body.message || '';
  if (result.ok) {
    document.getElementById('phone-form').classList.add('hidden');
    document.getElementById('code-form').classList.remove('hidden');
    document.getElementById('code').focus();
  }
});

document.getElementById('code-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const otp = document.getElementById('code').value.trim();
  const result = await api('/login', { phone: loginPhone, otp });
  if (!result.ok) {
    document.getElementById('login-message').textContent = result.body.message || 'Login failed';
    return;
  }
  saveCsrfToken(result.headers.get('x-csrf-token'));
  document.getElementById('code').value = '';
  startApp();
});

document.getElementById('change-phone').addEventListener('click', () => {
  document.getElementById('code-form').classList.add('hidden');
  document.getElementById('phone-form').classList.remove('hidden');
});

document.getElementById('logout').addEventListener('click', async () => {
  await api('/logout');
  saveCsrfToken(null);
  showLogin('Logged out.');
});
