import {$, localDate, notice} from './core.js';
import {initAuth, openAuth, refreshMe} from './auth.js';
import {initLanding} from './landing.js';
import {initMenu} from './menu.js';
import {initBuilder, loadIngredients} from './builder.js';
import {initPlan} from './plan.js';
import {initHistory} from './history.js';
import {initProfile} from './profile.js';
import {initPartner} from './partner.js';
import {initAdmin} from './admin.js';
import {initNavigation} from './navigation.js';

const components = [
  ['topbar-mount', 'topbar.html'],
  ['auth-panel-mount', 'auth-panel.html'],
  ['guest-home-mount', 'guest-home.html'],
  ['app-tabs-mount', 'app-tabs.html'],
  ['restaurants-view-mount', 'restaurants-view.html'],
  ['builder-view-mount', 'builder-view.html'],
  ['daily-plan-view-mount', 'daily-plan-view.html'],
  ['history-view-mount', 'history-view.html'],
  ['profile-view-mount', 'profile-view.html'],
  ['partner-view-mount', 'partner-view.html'],
  ['admin-view-mount', 'admin-view.html'],
  ['app-footer-mount', 'app-footer.html']
];
const landingComponents = [
  ['carousel-mount', 'carousel.html'],
  ['restaurant-meals-mount', 'restaurant-meals.html'],
  ['homemade-meals-mount', 'homemade-meals.html'],
  ['landing-footer-mount', 'landing-footer.html']
];

async function mountComponents(items) {
  await Promise.all(items.map(async ([mountId, filename]) => {
    const response = await fetch('/static/components/' + filename);
    if (!response.ok) throw new Error('Could not load page component: ' + filename);
    document.getElementById(mountId).innerHTML = await response.text();
  }));
}

async function startApp() {
  try {
    await mountComponents(components);
    await mountComponents(landingComponents);
    initAuth();
    initLanding();
    initMenu();
    initBuilder();
    initPlan();
    initHistory();
    initProfile();
    initPartner();
    initAdmin();
    initNavigation();
    $('#plan-date').value = localDate(new Date());
    await refreshMe();
    await loadIngredients();
    const authMode = new URLSearchParams(window.location.search).get('auth');
    if (authMode === 'login' || authMode === 'signup') openAuth(authMode);
  } catch (error) {
    notice(error.message);
  }
}

startApp();
