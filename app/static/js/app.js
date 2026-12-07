import {$, localDate, notice} from './core.js?v=20261207-1';
import {initAuth, openAuth, refreshMe} from './auth.js?v=20261207-1';
import {initLanding} from './landing.js?v=20261207-1';
import {initHomemadeMeals} from './homemade.js?v=20261207-1';
import {initMenu} from './menu.js?v=20261207-1';
import {initBuilder, loadIngredients} from './builder.js?v=20261207-1';
import {initMealScanner} from './scan-meal.js?v=20261207-1';
import {initMealCoach} from './meal-coach.js?v=20261207-2';
import {initPlan} from './plan.js?v=20261207-1';
import {initHistory} from './history.js?v=20261207-1';
import {initProfile} from './profile.js?v=20261207-1';
import {initPartner, initPartnerProfile} from './partner.js?v=20261207-1';
import {initAdmin} from './admin.js?v=20261207-1';
import {initNavigation} from './navigation.js?v=20261207-1';

const components = [
  ['topbar-mount', 'topbar.html'],
  ['auth-panel-mount', 'auth-panel.html'],
  ['guest-home-mount', 'guest-home.html'],
  ['app-tabs-mount', 'app-tabs.html'],
  ['restaurants-view-mount', 'restaurants-view.html'],
  ['builder-view-mount', 'builder-view.html'],
  ['scan-meal-view-mount', 'scan-meal-view.html'],
  ['meal-coach-view-mount', 'meal-coach-view.html'],
  ['daily-plan-view-mount', 'daily-plan-view.html'],
  ['history-view-mount', 'history-view.html'],
  ['profile-view-mount', 'profile-view.html'],
  ['partner-view-mount', 'partner-view.html'],
  ['partner-profile-view-mount', 'partner-profile-view.html'],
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
    const response = await fetch('/static/components/' + filename + '?v=20261207-2');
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
    initHomemadeMeals();
    initMenu();
    initBuilder();
    initMealScanner();
    initMealCoach();
    initPlan();
    initHistory();
    initProfile();
    initPartner();
    initPartnerProfile();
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
