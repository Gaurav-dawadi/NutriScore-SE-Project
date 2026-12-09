import {$, api, esc, localDate, notice, post} from './core.js?v=20261208-7';

const fields = [
  ['calories', 'Calories', 'kcal', 0],
  ['protein_g', 'Protein', 'g', 1],
  ['carbohydrates_g', 'Carbohydrates', 'g', 1],
  ['fat_g', 'Fat', 'g', 1],
  ['sugar_g', 'Sugar', 'g', 1],
  ['sodium_mg', 'Sodium', 'mg', 0]
];

function nutrientRows(nutrition) {
  return fields.map(([key, label, unit, precision]) =>
    '<div class="detail-nutrient"><span>' + label + '</span><b>' +
    Number(nutrition[key] || 0).toFixed(precision) + ' ' + unit + '</b></div>'
  ).join('');
}

function mapSection(location, restaurantName) {
  const searchText = location || restaurantName;
  if (!searchText) return '<div class="map-placeholder">No restaurant location is available.</div>';
  const query = encodeURIComponent(searchText);
  const mapUrl = 'https://maps.google.com/maps?q=' + query + '&output=embed';
  const directionsUrl = 'https://www.google.com/maps/search/?api=1&query=' + query;
  const locationNote = location ? '' : '<p class="map-note">This map searches the restaurant name because no verified address is available yet.</p>';
  return locationNote + '<iframe class="restaurant-map" title="Map showing the restaurant location" loading="lazy" ' +
    'referrerpolicy="no-referrer-when-downgrade" src="' + mapUrl + '"></iframe>' +
    '<a class="directions-link" href="' + directionsUrl + '" target="_blank" rel="noopener noreferrer">Open directions in Google Maps ↗</a>';
}

function renderPartner(partner, restaurantName) {
  const location = partner?.location || '';
  return '<section class="partner-detail"><p class="eyebrow">ABOUT THE RESTAURANT</p><h2>' +
    esc(restaurantName) + '</h2><p>' + esc(partner?.about || 'Restaurant information has not been added yet.') +
    '</p><h3>Location</h3><p>' + esc(location || 'Restaurant location has not been added yet.') +
    '</p>' + mapSection(location, restaurantName) + '</section>';
}

function renderMeal(meal, user) {
  const partner = meal.partner;
  const nutrition = meal.nutrition?.per_serving || {};
  const rating = meal.rating || {};
  const image = meal.image_url
    ? '<img class="detail-food-image" src="' + esc(meal.image_url) + '" alt="' +
      (meal.image_illustrative ? 'Representative food photo for ' : 'Photo of ') + esc(meal.name) + '">' +
      (meal.image_illustrative ? '<p class="image-caption">Representative food photo; not an official image of this menu item.</p>' : '')
    : '<div class="detail-food-placeholder">Food photo not provided</div>';
  const factors = (rating.factors || []).concat(rating.warnings || []);
  const factorContent = factors.length
    ? '<ul>' + factors.map(factor => '<li>' + esc(factor) + '</li>').join('') + '</ul>'
    : '<p>Based on the meal’s recorded nutrition values.</p>';
  const canPlan = user && user.role === 'diner';
  const planning = canPlan
    ? '<section class="detail-action"><h2>Add to your daily plan</h2>' +
      '<form id="detail-plan-form" class="detail-plan-form"><label>Day<input name="planned_for" type="date" required></label>' +
      '<label>Meal type<select name="meal_type"><option>breakfast</option><option>lunch</option><option>dinner</option><option>snack</option></select></label>' +
      '<label>Servings<input name="consumed_servings" type="number" min="0.1" max="20" step="0.1" value="1" required></label>' +
      '<button>Add to daily plan</button></form></section>'
    : user
      ? '<p class="detail-signin-note">Daily plans are available to diner accounts.</p>'
      : '<p class="detail-signin-note"><a href="/?auth=login">Sign in as a diner</a> to add this meal to your daily plan.</p>';

  const restaurantName = partner?.name || meal.restaurant_name || 'Restaurant';
  return '<div class="meal-detail-left"><a class="back-link" href="/">← Back to meals</a>' + image +
    renderPartner(partner, restaurantName) + '</div>' +
    '<div class="meal-detail-copy"><p class="eyebrow">RESTAURANT MEAL</p><h1>' + esc(meal.name) + '</h1>' +
    '<p class="detail-restaurant">' + esc(restaurantName) + ' · ' + esc(meal.category || 'Menu item') + '</p>' +
    '<div class="detail-rating"><span class="detail-grade">' + esc(rating.grade || '—') + '</span>' +
    '<div><b>Score ' + esc(rating.score || '—') + '/10</b><p>Nutrition quality estimate</p></div></div>' +
    '<div class="detail-meta"><span>Portion: ' + esc(meal.portion_grams) + ' g</span><span>' +
    (meal.vegetarian ? 'Vegetarian' : 'Contains meat') + '</span><span>Source: ' + esc(meal.data_source || 'Not provided') + '</span></div>' +
    (meal.description ? '<section class="detail-section"><h2>Meal information</h2><p>' + esc(meal.description) + '</p></section>' : '') +
    '<section class="detail-section"><h2>Ingredients</h2><p>' + esc(meal.ingredients || 'Ingredients were not provided.') + '</p></section>' +
    '<section class="detail-section"><h2>Nutrition per serving</h2><div class="detail-nutrients">' + nutrientRows(nutrition) + '</div></section>' +
    '<section class="detail-section"><h2>How this score was estimated</h2>' + factorContent + '</section>' +
    planning +
    '<p class="detail-disclaimer">Nutrition values and scores are estimates, not medical advice.</p></div>';
}

async function loadSharedChrome() {
  const [headerResponse, footerResponse] = await Promise.all([
    fetch('/static/components/topbar.html?v=20261208-7'),
    fetch('/static/components/landing-footer.html?v=20261208-7')
  ]);
  if (!headerResponse.ok || !footerResponse.ok) throw new Error('Could not load the page header or footer.');
  $('#topbar-mount').innerHTML = await headerResponse.text();
  $('#landing-footer-mount').innerHTML = await footerResponse.text();

  const account = await api('/api/me').catch(() => ({user: null}));
  $('#account').textContent = account.user?.display_name || '';
  $('#account').classList.toggle('hidden', !account.user);
  $('#nav-login').classList.toggle('hidden', !!account.user);
  $('#nav-signup').classList.toggle('hidden', !!account.user);
  $('#logout').classList.toggle('hidden', !account.user);
  $('#nav-login').addEventListener('click', () => { window.location.href = '/?auth=login'; });
  $('#nav-signup').addEventListener('click', () => { window.location.href = '/?auth=signup'; });
  $('#logout').addEventListener('click', async () => {
    try {
      await api('/api/auth/logout', {method: 'POST'});
      window.location.reload();
    } catch (error) { notice(error.message); }
  });
  document.querySelectorAll('[data-open-auth="signup"]').forEach(button => {
    button.addEventListener('click', () => { window.location.href = '/?auth=signup'; });
  });
  $('#newsletter-form').addEventListener('submit', event => {
    event.preventDefault();
    event.currentTarget.reset();
    notice('Thanks! Newsletter sign-up is a demo and your email was not saved.');
  });
}

async function initMealDetail() {
  await loadSharedChrome();
  const id = Number(window.location.pathname.split('/').filter(Boolean).pop());
  if (!Number.isInteger(id) || id < 1) throw new Error('This meal link is not valid.');
  const [meal, account] = await Promise.all([
    api('/api/menu-items/' + id),
    api('/api/me').catch(() => ({user: null}))
  ]);
  const content = document.querySelector('#meal-detail-content');
  content.innerHTML = renderMeal(meal, account.user);
  document.querySelector('#detail-loading').classList.add('hidden');
  content.classList.remove('hidden');
  document.title = meal.name + ' — NutriScore';

  const form = document.querySelector('#detail-plan-form');
  if (form) {
    form.elements.planned_for.value = localDate(new Date());
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const values = new FormData(event.currentTarget);
      try {
        await api('/api/logged-meals', post({
          source_type: 'restaurant', title: meal.name, menu_item_id: meal.id,
          planned_for: values.get('planned_for'), meal_type: values.get('meal_type'),
          consumed_servings: Number(values.get('consumed_servings')), repeat_daily: false
        }));
        notice('Meal added to your daily plan.');
      } catch (error) { notice(error.message); }
    });
  }
}

initMealDetail().catch(error => {
  document.querySelector('#detail-loading').textContent = error.message;
});
