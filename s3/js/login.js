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
