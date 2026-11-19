import {$, api, esc, localDate, notice, post} from './core.js?v=20261119-10';

const nutrients = [
  ['calories', 'Calories', 'kcal', 0], ['protein_g', 'Protein', 'g', 1],
  ['carbohydrates_g', 'Carbohydrates', 'g', 1], ['fat_g', 'Fat', 'g', 1],
  ['sugar_g', 'Sugar', 'g', 1], ['sodium_mg', 'Sodium', 'mg', 0]
];

function nutrientRows(values) {
  return nutrients.map(([key, label, unit, precision]) => '<div class="detail-nutrient"><span>' + label + '</span><b>' +
    Number(values[key] || 0).toFixed(precision) + ' ' + unit + '</b></div>').join('');
}

function renderMeal(meal, user) {
  const image = meal.image_url
    ? '<img class="detail-food-image" src="' + esc(meal.image_url) + '" alt="Photo of ' + esc(meal.name) + '">'
    : '<div class="detail-food-placeholder">Food photo not provided</div>';
  const rating = meal.rating || {};
  const factors = (rating.factors || []).concat(rating.warnings || []);
  const factorContent = factors.length ? '<ul>' + factors.map(value => '<li>' + esc(value) + '</li>').join('') + '</ul>'
    : '<p>Based on the meal’s recorded ingredients and nutrition values.</p>';
  const author = meal.author || {};
  const planning = user?.role === 'diner'
    ? '<section class="detail-action"><h2>Add to your daily plan</h2><form id="home-detail-plan" class="detail-plan-form">' +
      '<label>Day<input name="planned_for" type="date" required></label><label>Meal type<select name="meal_type"><option>breakfast</option><option>lunch</option><option>dinner</option><option>snack</option></select></label>' +
      '<label>Servings<input name="consumed_servings" type="number" min="0.1" max="20" step="0.1" value="1" required></label><button>Add to daily plan</button></form></section>'
    : user ? '<p class="detail-signin-note">Daily plans are available to diner accounts.</p>'
    : '<p class="detail-signin-note"><a href="/?auth=login">Sign in as a diner</a> to add this meal to your daily plan.</p>';
  return '<div class="meal-detail-left"><a class="back-link" href="/#guest-homemade">← Back to meals</a>' + image +
    '<section class="partner-detail creator-detail"><p class="eyebrow">ABOUT ME</p><h2>' + esc(author.name || 'Diner') + '</h2><p>' +
    esc(author.about || 'This diner has not added an About me yet.') + '</p></section></div>' +
    '<div class="meal-detail-copy"><p class="eyebrow">HOMEMADE MEAL</p><h1>' + esc(meal.name) + '</h1>' +
    '<p class="detail-restaurant">Shared by ' + esc(author.name || 'a diner') + ' · ' + meal.servings + ' serving' + (meal.servings === 1 ? '' : 's') + '</p>' +
    '<div class="detail-rating"><span class="detail-grade">' + esc(rating.grade || '—') + '</span><div><b>Score ' + esc(rating.score || '—') + '/10</b><p>Nutrition quality estimate</p></div></div>' +
    '<div class="detail-meta"><span>' + (meal.vegetarian ? 'Vegetarian' : 'Contains meat') + '</span><span>Source: ' + esc(meal.data_source || 'Ingredient database') + '</span></div>' +
    (meal.description ? '<section class="detail-section"><h2>Meal information</h2><p>' + esc(meal.description) + '</p></section>' : '') +
    '<section class="detail-section"><h2>Ingredients</h2><p>' + esc(meal.ingredients_text || 'Ingredients were not provided.') + '</p></section>' +
    '<section class="detail-section"><h2>Nutrition per serving</h2><div class="detail-nutrients">' + nutrientRows(meal.nutrition?.per_serving || {}) + '</div></section>' +
    '<section class="detail-section"><h2>How this score was estimated</h2>' + factorContent + '</section>' + planning +
    '<p class="detail-disclaimer">Nutrition values and scores are estimates, not medical advice.</p></div>';
}

async function loadChrome() {
  const [head, foot, account] = await Promise.all([
    fetch('/static/components/topbar.html?v=20261119-10').then(response => response.text()),
    fetch('/static/components/landing-footer.html?v=20261119-10').then(response => response.text()),
    api('/api/me').catch(() => ({user: null}))
  ]);
  $('#topbar-mount').innerHTML = head;
  $('#landing-footer-mount').innerHTML = foot;
  $('#account').textContent = account.user?.display_name || '';
  $('#account').classList.toggle('hidden', !account.user);
  $('#nav-login').classList.toggle('hidden', !!account.user);
  $('#nav-signup').classList.toggle('hidden', !!account.user);
  $('#logout').classList.toggle('hidden', !account.user);
  $('#nav-login').addEventListener('click', () => { location.href = '/?auth=login'; });
  $('#nav-signup').addEventListener('click', () => { location.href = '/?auth=signup'; });
  $('#logout').addEventListener('click', async () => {
    try { await api('/api/auth/logout', {method: 'POST'}); location.href = '/'; }
    catch (error) { notice(error.message); }
  });
  document.querySelectorAll('[data-open-auth="signup"]').forEach(button => button.addEventListener('click', () => { location.href = '/?auth=signup'; }));
  $('#newsletter-form').addEventListener('submit', event => { event.preventDefault(); event.currentTarget.reset(); notice('Thanks! Newsletter sign-up is a demo and your email was not saved.'); });
}

async function start() {
  await loadChrome();
  const id = Number(location.pathname.split('/').filter(Boolean).pop());
  if (!Number.isInteger(id) || id < 1) throw new Error('This meal link is not valid.');
  const [meal, account] = await Promise.all([api('/api/recipes/' + id), api('/api/me').catch(() => ({user: null}))]);
  const content = $('#home-meal-detail-content');
  content.innerHTML = renderMeal(meal, account.user);
  $('#detail-loading').classList.add('hidden');
  content.classList.remove('hidden');
  document.title = meal.name + ' — NutriScore';
  const form = $('#home-detail-plan');
  if (form) {
    form.elements.planned_for.value = localDate(new Date());
    form.addEventListener('submit', async event => {
      event.preventDefault();
      const values = new FormData(event.currentTarget);
      try {
        await api('/api/logged-meals', post({
          source_type: 'home-cooked', title: meal.name, servings: meal.servings,
          ingredients: meal.ingredients.map(item => ({ingredient_id: item.ingredient_id, grams: item.grams})),
          planned_for: values.get('planned_for'), meal_type: values.get('meal_type'),
          consumed_servings: Number(values.get('consumed_servings')), repeat_daily: false
        }));
        notice('Meal added to your daily plan.');
      } catch (error) { notice(error.message); }
    });
  }
}

start().catch(error => { $('#detail-loading').textContent = error.message; });
