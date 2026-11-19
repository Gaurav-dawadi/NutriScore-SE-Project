export const $ = (selector) => document.querySelector(selector);

export const fields = {
  calories: 'Calories',
  protein_g: 'Protein (g)',
  carbohydrates_g: 'Carbs (g)',
  fat_g: 'Fat (g)',
  sugar_g: 'Sugar (g)',
  sodium_mg: 'Sodium (mg)'
};

export const state = {
  me: null,
  ingredients: [],
  picked: [],
  authPanelOpen: false,
  activeSlide: 0,
  carouselTimer: null,
  partnerImagePreviewUrl: null
};

export async function api(path, options = {}) {
  const response = await fetch(path, {credentials: 'same-origin', ...options});
  const isJson = (response.headers.get('content-type') || '').includes('json');
  const data = isJson ? await response.json() : await response.text();
  if (!response.ok) throw new Error(data.detail || data.message || 'Request failed.');
  return data;
}

export function post(body) {
  return {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)};
}

export function esc(value) {
  return String(value == null ? '' : value).replace(/[&<>"']/g, character => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[character]));
}

export function notice(message) {
  const element = $('#notice');
  element.textContent = message;
  element.classList.add('show');
  setTimeout(() => element.classList.remove('show'), 3200);
}

export function card(item, title, subtitle) {
  const nutrition = (item.nutrition && item.nutrition.per_serving) || item;
  const rating = item.rating || item;
  const isPartner = state.me && state.me.role === 'partner';
  const status = isPartner && item.status
    ? '<div class="status-pill status-' + esc(item.status) + '">' + esc(item.status) + '</div>'
    : '';
  const planButton = item.id && state.me && state.me.role === 'diner'
    ? '<button class="log-restaurant" data-id="' + item.id + '" data-name="' + esc(item.name) + '">Add to daily plan</button>'
    : '';

  const stats = Object.keys(fields).map(key => '<span>' + fields[key] + '<br><b>' +
    Number(nutrition[key] || 0).toFixed(key === 'calories' || key === 'sodium_mg' ? 0 : 1) +
    '</b></span>').join('');
  const reasons = (rating.factors || []).concat(rating.warnings || []).map(esc).join('<br>');
  const photo = item.image_url
    ? '<div class="card-photo-slot"><img class="menu-photo" src="' + esc(item.image_url) + '" alt="Photo of ' + esc(item.name || title || 'food') + '" loading="lazy"></div>'
    : '<div class="card-photo-slot card-photo-empty" aria-label="Food photo not provided">Food photo not provided</div>';
  const ingredientText = item.ingredients
    ? '<p class="ingredients"><b>Ingredients:</b> ' + esc(item.ingredients) + '</p>'
    : '';
  const mealLink = item.id
    ? ' meal-card" data-meal-id="' + item.id + '" role="link" tabindex="0" aria-label="View details for ' +
      esc(title || item.name) + ' at ' + esc(subtitle || item.restaurant_name || 'restaurant') + '"'
    : '"';

  return '<article class="card' + mealLink + '>' + photo + '<div class="card-heading"><div class="card-heading-copy"><h3>' +
    esc(title || item.name) + '</h3><div class="muted">' + esc(subtitle || item.restaurant_name || 'Home-cooked meal') + ' · Estimate</div></div><b class="grade">' +
    esc(rating.grade || '—') + '</b></div>' + status +
    '<p class="score">Score: <b>' + esc(rating.score || '—') + '/10</b></p>' +
    '<div class="nutrients">' + stats + '</div>' + ingredientText + '<div class="factors">' +
    (reasons || 'Based on recorded nutrition values.') + '</div>' + planButton + '</article>';
}

export function mealSummaryCard(item, {href = '', subtitle = ''} = {}) {
  const rating = item.rating || item;
  const name = item.name || 'Meal';
  const source = subtitle || item.restaurant_name || item.author?.name || 'Homemade meal';
  const photo = item.image_url
    ? '<div class="card-photo-slot"><img class="menu-photo" src="' + esc(item.image_url) + '" alt="Photo of ' + esc(name) + '" loading="lazy"></div>'
    : '<div class="card-photo-slot card-photo-empty" aria-label="Food photo not provided">Food photo not provided</div>';
  const status = state.me?.role === 'partner' && item.status
    ? '<div class="status-pill status-' + esc(item.status) + '">' + esc(item.status) + '</div>'
    : '';
  const tag = href ? 'a' : 'article';
  const target = href
    ? ' href="' + esc(href) + '"'
    : ' data-meal-id="' + esc(item.id) + '" role="link" tabindex="0" aria-label="View details for ' + esc(name) + ' at ' + esc(source) + '"';
  return '<' + tag + ' class="card meal-card meal-summary-card"' + target + '>' + photo +
    '<div class="card-heading"><div class="card-heading-copy"><h3>' + esc(name) + '</h3><div class="muted">' +
    esc(source) + ' · Estimate</div></div><b class="grade">' + esc(rating.grade || '—') + '</b></div>' + status +
    '<p class="score">Score: <b>' + esc(rating.score || '—') + '/10</b></p></' + tag + '>';
}

export function needLogin() {
  if (!state.me) {
    notice('Sign in to use this feature.');
    return false;
  }
  return true;
}

export function needDiner() {
  if (!state.me) {
    notice('Sign in with a diner account to add meals to your daily plan.');
    return false;
  }
  if (state.me.role !== 'diner') {
    notice('Only diner accounts can add meals to a daily plan.');
    return false;
  }
  return true;
}

export function showView(viewName) {
  const selectedTab = document.querySelector('.tab[data-view="' + viewName + '"]');
  if (!selectedTab) return;
  document.querySelectorAll('.tab').forEach(tab => tab.classList.toggle('active', tab === selectedTab));
  document.querySelectorAll('.view').forEach(view => view.classList.toggle('hidden', view.id !== viewName));
}

export function localDate(date) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return year + '-' + month + '-' + day;
}

export function selectedPlanDate() {
  return $('#plan-date').value || localDate(new Date());
}

export function nutritionTotals(meals) {
  return meals.filter(meal => meal.status === 'eaten').reduce((totals, meal) => {
    const serving = meal.nutrition.per_serving || {};
    const count = Number(meal.consumed_servings || 1);
    Object.keys(fields).forEach(key => { totals[key] += Number(serving[key] || 0) * count; });
    return totals;
  }, Object.fromEntries(Object.keys(fields).map(key => [key, 0])));
}
