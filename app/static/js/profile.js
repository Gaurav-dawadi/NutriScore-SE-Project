import {$, api, needLogin, notice, state} from './core.js?v=20261119-10';

export async function loadProfile() {
  const data = await api('/api/profile');
  $('#profile-form [name=display_name]').value = data.user.display_name;
  $('#profile-form [name=about_me]').value = data.user.about_me || '';
  document.querySelectorAll('#profile-form input[type=checkbox]').forEach(input => {
    input.checked = data.user.goals.includes(input.value);
  });
}

export function initProfile() {
  $('#profile-form').addEventListener('submit', async event => {
    event.preventDefault();
    if (!needLogin()) return;
    const goals = [...document.querySelectorAll('#profile-form input[type=checkbox]:checked')]
      .map(input => input.value);
    try {
      await api('/api/profile', {
        method: 'PUT', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          display_name: $('#profile-form [name=display_name]').value,
          about_me: $('#profile-form [name=about_me]').value,
          goals
        })
      });
      state.me.display_name = $('#profile-form [name=display_name]').value;
      $('#account').textContent = state.me.display_name;
      notice('Profile and goals saved.');
    } catch (error) { notice(error.message); }
  });
}
