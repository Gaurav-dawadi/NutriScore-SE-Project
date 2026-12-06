import {$, api, notice, post, showView, state} from './core.js?v=20261206-2';
import {loadMenu} from './menu.js?v=20261206-2';
import {loadPlan} from './plan.js?v=20261206-2';
import {loadProfile} from './profile.js?v=20261206-2';
import {startCarousel} from './landing.js?v=20261206-2';
import {loadPartnerProfile} from './partner.js?v=20261206-2';

export async function refreshMe() {
  const data = await api('/api/me');
  const wasSignedIn = !!state.me;
  state.me = data.user;
  let partnerProfileComplete = true;
  if (state.me && state.me.role === 'partner') {
    partnerProfileComplete = await loadPartnerProfile();
  }
  $('#account').textContent = state.me ? state.me.display_name : '';
  $('#account').classList.toggle('hidden', !state.me);
  $('#nav-login').classList.toggle('hidden', !!state.me);
  $('#nav-signup').classList.toggle('hidden', !!state.me);
  $('#logout').classList.toggle('hidden', !state.me);
  if (state.me) closeAuth(false);
  $('#guest-home').classList.toggle('hidden', !!state.me);
  $('#app-tabs').classList.toggle('hidden', !state.me);
  $('#app-footer').classList.toggle('hidden', !state.me);

  document.querySelectorAll('.requires-login').forEach(element => {
    element.classList.toggle('auth-hidden', !state.me);
  });
  document.querySelectorAll('.role-tab').forEach(tab => {
    tab.classList.toggle('hidden', !state.me ||
      ((tab.dataset.view === 'partner' || tab.dataset.view === 'partner-profile') && state.me.role !== 'partner') ||
      (tab.dataset.view === 'admin' && state.me.role !== 'admin'));
  });
  document.querySelectorAll('.diner-only').forEach(element => {
    element.classList.toggle('role-hidden', !!state.me && state.me.role !== 'diner');
  });
  document.querySelectorAll('.partner-only').forEach(element => {
    element.classList.toggle('role-hidden', !state.me || state.me.role !== 'partner');
  });

  if (!state.me) {
    document.querySelectorAll('.view').forEach(view => view.classList.add('hidden'));
    startCarousel();
  } else {
    if (!wasSignedIn) {
      if (state.carouselTimer) clearInterval(state.carouselTimer);
      state.carouselTimer = null;
    }
    if (state.me.role === 'partner' && !partnerProfileComplete) {
      showView('partner-profile');
    } else if (!wasSignedIn) {
      showView('restaurants');
    }
  }

  if (state.me && state.me.role === 'diner') {
    await loadProfile();
    await loadPlan();
  }
  await loadMenu();
}

let authReturnFocus = null;
let currentAuthRole = 'diner';

function closeAuth(restoreFocus = true) {
  const dialog = $('#auth-panel');
  state.authPanelOpen = false;
  if (dialog.open) dialog.close();
  if (restoreFocus && authReturnFocus?.isConnected) authReturnFocus.focus({preventScroll: true});
  authReturnFocus = null;
}

function setAuthRole(role) {
  currentAuthRole = role === 'partner' ? 'partner' : 'diner';
  $('#register-form').classList.toggle('hidden', currentAuthRole !== 'diner');
  $('#partner-register-form').classList.toggle('hidden', currentAuthRole !== 'partner');
  document.querySelectorAll('[data-auth-role]').forEach(button => {
    const selected = button.dataset.authRole === currentAuthRole;
    button.classList.toggle('active', selected);
    button.setAttribute('aria-pressed', String(selected));
  });
}

function setAuthMode(mode) {
  const signup = mode === 'signup';
  $('#login-form').classList.toggle('hidden', signup);
  $('#signup-options').classList.toggle('hidden', !signup);
  $('#auth-demo').classList.toggle('hidden', signup);
  $('#auth-title').textContent = signup ? 'Create your account' : 'Welcome back';
  $('#auth-description').textContent = signup
    ? 'Join NutriScore to share meals and make informed food choices.'
    : 'Sign in to save meals, track your week, and set nutrition goals.';
  document.querySelectorAll('[data-auth-mode]').forEach(button => {
    const selected = button.dataset.authMode === (signup ? 'signup' : 'login');
    button.classList.toggle('active', selected);
    button.setAttribute('aria-selected', String(selected));
  });
  return signup
    ? currentAuthRole === 'partner' ? '#partner-register-form input[name=display_name]' : '#register-form input[name=display_name]'
    : '#login-form input[name=email]';
}

export function openAuth(mode) {
  const dialog = $('#auth-panel');
  if (state.me) return;
  if (!dialog.open) {
    authReturnFocus = document.activeElement instanceof HTMLElement && document.activeElement !== document.body
      ? document.activeElement
      : null;
    dialog.showModal();
  }
  state.authPanelOpen = true;
  const target = setAuthMode(mode);
  requestAnimationFrame(() => $(target).focus({preventScroll: true}));
}

export function initAuth() {
  $('#nav-login').addEventListener('click', () => openAuth('login'));
  $('#nav-signup').addEventListener('click', () => openAuth('signup'));
  document.querySelectorAll('[data-auth-mode]').forEach(button => {
    button.addEventListener('click', () => {
      const target = setAuthMode(button.dataset.authMode);
      $(target).focus({preventScroll: true});
    });
  });
  document.querySelectorAll('[data-auth-role]').forEach(button => {
    button.addEventListener('click', () => {
      setAuthRole(button.dataset.authRole);
      const firstField = currentAuthRole === 'partner'
        ? '#partner-register-form input[name=display_name]'
        : '#register-form input[name=display_name]';
      $(firstField).focus({preventScroll: true});
    });
  });
  setAuthRole('diner');
  $('#auth-close').addEventListener('click', () => closeAuth());
  $('#auth-panel').addEventListener('click', event => {
    if (event.target === event.currentTarget) closeAuth();
  });
  $('#auth-panel').addEventListener('cancel', event => {
    event.preventDefault();
    closeAuth();
  });
  document.querySelectorAll('[data-open-auth]').forEach(button => {
    button.addEventListener('click', () => openAuth(button.dataset.openAuth));
  });

  $('#login-form').addEventListener('submit', async event => {
    event.preventDefault();
    try {
      await api('/api/auth/login', post(Object.fromEntries(new FormData(event.currentTarget))));
      closeAuth(false);
      await refreshMe();
      notice('Signed in.');
    } catch (error) { notice(error.message); }
  });

  $('#register-form').addEventListener('submit', async event => {
    event.preventDefault();
    try {
      await api('/api/auth/register', post(Object.fromEntries(new FormData(event.currentTarget))));
      closeAuth(false);
      await refreshMe();
      if (state.me?.role === 'diner') {
        showView('profile');
        notice('Account created. Add an About me to your profile if you plan to share homemade meals.');
      } else notice('Account created.');
    } catch (error) { notice(error.message); }
  });

  $('#partner-register-form').addEventListener('submit', async event => {
    event.preventDefault();
    try {
      await api('/api/auth/register-partner', post(Object.fromEntries(new FormData(event.currentTarget))));
      closeAuth(false);
      await refreshMe();
      showView('partner-profile');
      notice('Account created. Complete your restaurant profile before submitting menu items.');
    } catch (error) { notice(error.message); }
  });

  $('#logout').addEventListener('click', async () => {
    try {
      await api('/api/auth/logout', {method: 'POST'});
      closeAuth(false);
      await refreshMe();
      notice('Signed out.');
    } catch (error) { notice(error.message); }
  });
}
