import {$, api, notice, post, showView, state} from './core.js';
import {loadMenu} from './menu.js';
import {loadPlan} from './plan.js';
import {loadProfile} from './profile.js';
import {startCarousel} from './landing.js';
import {loadPartnerProfile} from './partner.js';

export async function refreshMe() {
  const data = await api('/api/me');
  const wasSignedIn = !!state.me;
  state.me = data.user;
  $('#account').textContent = state.me ? state.me.display_name : '';
  $('#account').classList.toggle('hidden', !state.me);
  $('#nav-login').classList.toggle('hidden', !!state.me);
  $('#nav-signup').classList.toggle('hidden', !!state.me);
  $('#logout').classList.toggle('hidden', !state.me);
  $('#auth-panel').classList.toggle('hidden', !!state.me || !state.authPanelOpen);
  $('#guest-home').classList.toggle('hidden', !!state.me);
  $('#app-tabs').classList.toggle('hidden', !state.me);
  $('#app-footer').classList.toggle('hidden', !state.me);

  document.querySelectorAll('.requires-login').forEach(element => {
    element.classList.toggle('auth-hidden', !state.me);
  });
  document.querySelectorAll('.role-tab').forEach(tab => {
    tab.classList.toggle('hidden', !state.me ||
      (tab.dataset.view === 'partner' && state.me.role !== 'partner') ||
      (tab.dataset.view === 'admin' && state.me.role !== 'admin'));
  });
  document.querySelectorAll('.diner-only').forEach(element => {
    element.classList.toggle('role-hidden', !!state.me && state.me.role !== 'diner');
  });

  if (!state.me) {
    document.querySelectorAll('.view').forEach(view => view.classList.add('hidden'));
    startCarousel();
  } else if (!wasSignedIn) {
    if (state.carouselTimer) clearInterval(state.carouselTimer);
    state.carouselTimer = null;
    showView('restaurants');
  }

  if (state.me && state.me.role === 'diner') {
    await loadProfile();
    await loadPlan();
  }
  if (state.me && state.me.role === 'partner') await loadPartnerProfile();
  await loadMenu();
}

export function openAuth(mode) {
  state.authPanelOpen = true;
  $('#auth-panel').classList.remove('hidden');
  $('#diner-signup').open = mode === 'signup';
  $('#partner-signup').open = false;
  $('#auth-panel').scrollIntoView({behavior: 'smooth', block: 'start'});
  const target = mode === 'signup' ? '#register-form input[name=display_name]' : '#login-form input[name=email]';
  setTimeout(() => $(target).focus({preventScroll: true}), 180);
}

export function initAuth() {
  $('#nav-login').addEventListener('click', () => openAuth('login'));
  $('#nav-signup').addEventListener('click', () => openAuth('signup'));
  $('#auth-close').addEventListener('click', () => {
    state.authPanelOpen = false;
    $('#auth-panel').classList.add('hidden');
  });
  document.querySelectorAll('[data-open-auth]').forEach(button => {
    button.addEventListener('click', () => openAuth(button.dataset.openAuth));
  });

  $('#login-form').addEventListener('submit', async event => {
    event.preventDefault();
    try {
      await api('/api/auth/login', post(Object.fromEntries(new FormData(event.currentTarget))));
      state.authPanelOpen = false;
      await refreshMe();
      notice('Signed in.');
    } catch (error) { notice(error.message); }
  });

  $('#register-form').addEventListener('submit', async event => {
    event.preventDefault();
    try {
      await api('/api/auth/register', post(Object.fromEntries(new FormData(event.currentTarget))));
      state.authPanelOpen = false;
      await refreshMe();
      notice('Account created.');
    } catch (error) { notice(error.message); }
  });

  $('#partner-register-form').addEventListener('submit', async event => {
    event.preventDefault();
    try {
      await api('/api/auth/register-partner', post(Object.fromEntries(new FormData(event.currentTarget))));
      state.authPanelOpen = false;
      await refreshMe();
      notice('Partner account created.');
    } catch (error) { notice(error.message); }
  });

  $('#logout').addEventListener('click', async () => {
    try {
      await api('/api/auth/logout', {method: 'POST'});
      state.authPanelOpen = false;
      await refreshMe();
      notice('Signed out.');
    } catch (error) { notice(error.message); }
  });
}
